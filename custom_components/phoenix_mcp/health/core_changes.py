"""Security Checkup: custom integrations that replace parts of Home Assistant.

Asks the running objects, not the files: a function records the file it was written in
(``__code__.co_filename``), even when ``functools.wraps`` copied another function's name and module,
so "written under custom_components/" is a fact. Four places are read, each where a change decides
who gets in or what a connection sees: the websocket command table, the web server's middlewares,
the sign-in providers and MFA modules, and a short fixed list of sign-in and permission code
(``PATCH_WATCHED``). A custom integration with a built-in integration's domain is read from Home
Assistant's loader (``Integration.overwrites_built_in``).

The websocket table and the middleware list are not public interfaces: they are only read, and an
unreadable one counts as not checked. A change anywhere else goes unseen; the list is short on
purpose. Phoenix is a custom integration too and is not exempt.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
import functools
import json
import logging
from pathlib import Path
import re
import sys
from typing import Any

from homeassistant.core import HomeAssistant

from ..web_links import web_link
from .context import ScanContext
from . import custom_code
from .findings import Finding

_LOGGER = logging.getLogger(__name__)

CORE_CHANGES = "core_changes"
# Built-in integrations whose replacement changes who can sign in or what a connection may do.
SECURITY_CORE_DOMAINS = frozenset({
    "http", "auth", "websocket_api", "api", "onboarding", "frontend", "person", "cloud", "hassio", "config",
})
# Sign-in and permission code: (module, classes whose own attributes are read, whether the module's
# own functions are read too). Only modules Home Assistant already imported are read.
PATCH_WATCHED: tuple[tuple[str, tuple[str, ...], bool], ...] = (
    ("homeassistant.auth", ("AuthManager", "AuthManagerFlowManager"), False),
    ("homeassistant.auth.auth_store", ("AuthStore",), False),
    ("homeassistant.auth.models", ("User",), False),
    ("homeassistant.auth.permissions", ("PolicyPermissions",), False),
    ("homeassistant.helpers.http", ("HomeAssistantView",), True),
    ("homeassistant.components.http.auth", (), True),
    ("homeassistant.components.http.ban", (), True),
    ("homeassistant.components.http.forwarded", (), True),
    ("homeassistant.components.auth", ("TokenView",), False),
    ("homeassistant.components.auth.login_flow", ("LoginFlowIndexView", "LoginFlowResourceView"), False),
    ("homeassistant.components.websocket_api.auth", ("AuthPhase",), False),
    ("homeassistant.components.websocket_api.connection", ("ActiveConnection",), False),
)
# Websocket commands under this prefix hand out or check sign-ins.
_AUTH_PREFIX = "auth"
_SHOWN = 20


# The most of a custom integration's manifest a finding carries: code owners, and characters of each text.
_MANIFEST_OWNERS = 20
_MANIFEST_TEXT = 120
# How far a callable is followed into the functions it wraps.
_LAYERS = 8


def _attribute(obj: Any, name: str) -> Any:
    """An attribute of a running object, or None; an object whose attribute reads raise is no callable."""
    try:
        return getattr(obj, name, None)
    except Exception:  # any object can sit in a module; its own __getattr__ decides what a read raises
        return None


def _unwrapped(obj: Any) -> Any:
    """The function behind bound methods, partials and descriptors."""
    for _ in range(5):
        if isinstance(obj, functools.partial):
            obj = obj.func
        elif isinstance(obj, (staticmethod, classmethod)):
            obj = obj.__func__
        elif isinstance(obj, property):
            obj = obj.fget
        elif (inner := _attribute(obj, "__func__")) is not None:
            obj = inner
        else:
            break
    return obj


def _code_files(obj: Any) -> list[str]:
    """The files a callable and the functions it wraps were written in, outermost first.

    A decorator such as Home Assistant's ``async_response`` or ``require_admin`` returns its own
    function around the handler: the handler is found through ``__wrapped__`` and through the
    functions the wrapper's closure holds.
    """
    files: list[str] = []
    seen: set[int] = set()
    layer = [obj]
    for _ in range(_LAYERS):
        following: list[Any] = []
        for item in layer:
            item = _unwrapped(item)
            if item is None or id(item) in seen:
                continue
            seen.add(id(item))
            filename = _attribute(_attribute(item, "__code__"), "co_filename")
            if isinstance(filename, str):
                files.append(filename)
            elif not isinstance(item, type) and (called := _attribute(type(item), "__call__")) is not None:
                # An object of a class that can be called: the class's own method answers.
                following.append(called)
            if (wrapped := _attribute(item, "__wrapped__")) is not None:
                following.append(wrapped)
            for cell in _attribute(item, "__closure__") or ():
                try:
                    content = cell.cell_contents
                except ValueError:  # an empty cell
                    continue
                if _attribute(content, "__code__") is not None or isinstance(content, functools.partial):
                    following.append(content)
        if not following:
            break
        layer = following
    return files


def _code_file(obj: Any) -> str | None:
    """The file a callable itself was written in, through bound methods, partials and descriptors."""
    files = _code_files(obj)
    return files[0] if files else None


class _CustomRoot:
    """Which custom integration, if any, a file belongs to."""

    def __init__(self, config_dir: str) -> None:
        self._roots = {str(Path(config_dir, "custom_components")), str(Path(config_dir, "custom_components").resolve())}

    def domain(self, filename: str | None) -> str | None:
        if not filename:
            return None
        for root in self._roots:
            if filename.startswith(root + "/"):
                return filename[len(root) + 1:].partition("/")[0] or None
        return None

    def of(self, obj: Any) -> str | None:
        """The custom integration whose code a callable is, or wraps at any layer."""
        for filename in _code_files(obj):
            if (domain := self.domain(filename)) is not None:
                return domain
        return None

    def of_class(self, cls: type) -> str | None:
        module = sys.modules.get(getattr(cls, "__module__", ""))
        return self.domain(getattr(module, "__file__", None))


def _builtin_components() -> tuple[Path, frozenset[str]]:
    """Home Assistant's own integration folder and the domains in it."""
    # Local: only the package's location is read, in the executor, once per scan.
    import homeassistant.components as components
    folder = Path(components.__file__).parent
    return folder, frozenset(path.parent.name for path in folder.glob("*/manifest.json"))


def _read_manifest(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return raw if isinstance(raw, dict) else {}


# An update entity's picture names the integration it installs: Home Assistant's Marketplace serves it as
# /api/brands/integration/<domain>/icon.png, HACS from the brands site as /_/<domain>/icon.png.
UPDATE_PICTURE = re.compile(r"/(?:api/brands/integration|_)/([a-z0-9_]+)/icon\.png")


def _waiting_update(hass: HomeAssistant, domain: str) -> str | None:
    """The version an update entity offers for this custom integration, when one is waiting; else None."""
    for state in hass.states.async_all("update"):
        found = UPDATE_PICTURE.search(str(state.attributes.get("entity_picture") or ""))
        if found and found.group(1) == domain and state.state == "on":
            return str(state.attributes.get("latest_version") or "") or None
    return None


def _review(hass: HomeAssistant, domain: str) -> tuple[str, dict[str, Any]]:
    """The step for a changed integration: check it can be trusted, and mention an update only when one waits."""
    latest = _waiting_update(hass, domain)
    return ("review_integration_update", {"update_available": latest}) if latest else ("review_integration_change", {})


def _docs_url(url: Any) -> str | None:
    """A manifest's documentation link, kept only when it is a plain https address (``web_link``)."""
    return web_link(url)


def _builtin_manifests(folder: Path, domains: Iterable[str]) -> dict[str, dict[str, Any]]:
    """The built-in manifest of each domain a custom integration also uses (executor)."""
    return {domain: _read_manifest(folder / domain / "manifest.json") for domain in domains
            if (folder / domain / "manifest.json").is_file()}


def _owners(manifest: dict[str, Any]) -> list[str]:
    """A manifest's code owners; a custom integration's can hold anything, and any other shape names none."""
    owners = manifest.get("codeowners")
    return [str(owner)[:_MANIFEST_TEXT] for owner in owners[:_MANIFEST_OWNERS]] if isinstance(owners, list) else []


def _overrides(ctx: ScanContext, custom: dict[str, Any], builtin: dict[str, dict[str, Any]]) -> list[Finding]:
    """Custom integrations with a built-in integration's domain, both manifests side by side."""
    findings = []
    for domain in sorted(builtin):
        theirs = builtin[domain]
        manifest = custom[domain].manifest
        manual, waiting = _review(ctx.hass, domain)
        owners = _owners(manifest)
        # Whether the same people keep both says whether it is one project; the built-in's page is there to compare.
        shared = {owner.lower() for owner in owners} & {owner.lower() for owner in _owners(theirs)}
        findings.append(Finding(
            CORE_CHANGES, "integration_overrides_core", "high" if domain in SECURITY_CORE_DOMAINS else "low",
            "integration", domain, str(manifest.get("name") or domain),
            evidence={"documentation": _docs_url(manifest.get("documentation")), "version": str(manifest.get("version") or "")[:_MANIFEST_TEXT] or None,
                      "codeowners": owners, "built_in": f"https://www.home-assistant.io/integrations/{domain}/",
                      "shares_code_owner": bool(shared),
                      "config_entries": len(ctx.hass.config_entries.async_entries(domain)), **waiting},
            manual=manual))
    return findings


def _commands(hass: HomeAssistant, root: _CustomRoot, builtins: frozenset[str]) -> dict[str, list[str]] | None:
    """Core websocket commands each custom integration now answers; None when the table is unreadable."""
    table = hass.data.get("websocket_api")
    if not isinstance(table, dict):
        return None
    found: dict[str, list[str]] = {}
    for command, entry in list(table.items()):
        handler = entry[0] if isinstance(entry, tuple) and entry else entry
        domain = root.of(handler)
        if domain is None or not isinstance(command, str):
            continue
        prefix, slash, _ = command.partition("/")
        if not slash or (prefix in builtins and prefix != domain):
            found.setdefault(domain, []).append(command)
    return found


def _middlewares(hass: HomeAssistant, root: _CustomRoot) -> dict[str, int] | None:
    """How many web server middlewares each custom integration added; None when unreadable."""
    app = getattr(getattr(hass, "http", None), "app", None)
    middlewares = getattr(app, "middlewares", None)
    if middlewares is None:
        return None
    found: dict[str, int] = {}
    for middleware in list(middlewares):
        if (domain := root.of(middleware)) is not None:
            found[domain] = found.get(domain, 0) + 1
    return found


def _sign_in(hass: HomeAssistant, root: _CustomRoot) -> dict[str, list[str]]:
    """Sign-in providers and MFA modules each custom integration supplies, by type."""
    found: dict[str, list[str]] = {}
    for module in [*hass.auth.auth_providers, *hass.auth.auth_mfa_modules]:
        if (domain := root.of_class(type(module))) is not None:
            found.setdefault(domain, []).append(str(getattr(module, "type", None) or getattr(module, "id", "?")))
    return found


def _members(owner: Any) -> Iterable[tuple[str, Any]]:
    try:
        return list(vars(owner).items())
    except TypeError:
        return []


def _patches(root: _CustomRoot) -> dict[str, list[str]]:
    """Watched sign-in and permission code each custom integration replaced, as ``module.Class.name``."""
    found: dict[str, list[str]] = {}
    for module_name, classes, functions in PATCH_WATCHED:
        module = sys.modules.get(module_name)
        if module is None:
            continue
        owners: list[tuple[str, Any]] = [(f"{module_name}.{name}", getattr(module, name, None)) for name in classes]
        if functions:
            owners.append((module_name, module))
        for label, owner in owners:
            if owner is None:
                continue
            for name, member in _members(owner):
                if (domain := root.of(member)) is not None:
                    found.setdefault(domain, []).append(f"{label}.{name}")
    return found


def _changed(ctx: ScanContext, problem: str, domain: str, custom: dict[str, Any], severity: str,
             evidence: dict[str, Any]) -> Finding:
    integration = custom.get(domain)
    name = str(integration.manifest.get("name") or domain) if integration is not None else domain
    version = integration.manifest.get("version") if integration is not None else None
    manual, waiting = _review(ctx.hass, domain)
    documentation = _docs_url(integration.manifest.get("documentation")) if integration is not None else None
    return Finding(CORE_CHANGES, problem, severity, "integration", domain, name,
                   evidence={"documentation": documentation, "version": version, **waiting, **evidence}, manual=manual)


def _read(cover: Any, read: Callable[[], Any]) -> Any:
    """One read of running objects; a failure counts as not checked, never as clean."""
    try:
        result = read()
    except Exception:  # internals moved: say so in coverage rather than report nothing
        _LOGGER.debug("A Home Assistant internal could not be read", exc_info=True)
        result = None
    if result is None:
        cover.not_checked += 1
    return result


async def core_changes(ctx: ScanContext, outside: bool = False) -> list[Finding]:
    """Custom integrations that override a built-in or replace sign-in, web or websocket code, and
    what else they add (health/custom_code.py); ``outside`` raises what the internet can reach."""
    hass = ctx.hass
    cover = ctx.cover(CORE_CHANGES)
    # Local: read through the loader module, so its own custom integration cache answers.
    from homeassistant.loader import async_get_custom_components
    custom: dict[str, Any] = {}
    excluded: set[str] = set()
    for domain, integration in (await async_get_custom_components(hass)).items():
        if ctx.excluded_integration(domain):
            ctx.skip_excluded(f"integration:{domain}")
            excluded.add(domain)
        else:
            custom[domain] = integration
    cover.checked += len(custom)
    if not custom:
        return []
    folder, builtins = await hass.async_add_executor_job(_builtin_components)
    root = await hass.async_add_executor_job(_CustomRoot, hass.config.config_dir)  # resolve() reads the disk
    findings = _overrides(ctx, custom, await hass.async_add_executor_job(_builtin_manifests, folder, list(custom)))
    for domain, commands in sorted((_read(cover, lambda: _commands(hass, root, builtins)) or {}).items()):
        auth = any(command.partition("/")[0] == _AUTH_PREFIX for command in commands)
        findings.append(_changed(ctx, "integration_replaces_command", domain, custom, "high" if auth else "medium",
                                 {"commands": sorted(commands)[:_SHOWN]}))
    for domain, count in sorted((_read(cover, lambda: _middlewares(hass, root)) or {}).items()):
        findings.append(_changed(ctx, "integration_http_middleware", domain, custom, "high", {"middlewares": count}))
    for domain, kinds in sorted((_read(cover, lambda: _sign_in(hass, root)) or {}).items()):
        findings.append(_changed(ctx, "integration_auth_provider", domain, custom, "high",
                                 {"providers": sorted(kinds)[:_SHOWN]}))
    for domain, patched in sorted((_read(cover, lambda: _patches(root)) or {}).items()):
        findings.append(_changed(ctx, "integration_patches_core", domain, custom, "high",
                                 {"patched": sorted(patched)[:_SHOWN]}))
    findings += await custom_code.security_findings(ctx, custom, root.of_class, lambda read: _read(cover, read), excluded,
                                                    outside)
    # An excluded integration's changes are skipped like the integration itself. Code in a folder
    # without a manifest (a library an integration keeps beside it) is reported by its folder.
    return [finding for finding in findings if finding.object_id not in excluded]
