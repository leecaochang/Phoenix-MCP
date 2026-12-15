"""What custom integrations add beyond their visible code, and custom code nothing uses.

Security Checkup (section ``core_changes``), from running objects and the files on disk:

- Web addresses a custom integration serves without Home Assistant's sign-in, or open to other
  sites' pages (CORS), read from the running web server's routes. Phoenix's own addresses are
  reported apart, grouped by what guards each one, so the finding names their real risks.
- Webhooks a custom integration registered that accept calls from outside the home network.
- Code that is not what its source shows: a compiled module outside ``__pycache__`` (Python runs
  it with no source), a cached one marked
  never to be checked against its source (PEP 552 unchecked hash), or a native module that loads in
  place of the source file of the same name. Only file names and the 16-byte header are read;
  nothing is imported or unmarshalled.
- Requirements installed from a git repository or a web address instead of the package index.

Tidy-ups (section ``tidy``): custom integration folders nothing sets up, loads or names in YAML,
blueprints no automation or script uses, and areas, floors and labels nothing is in or carries. Both wait ``UNUSED_DAYS`` after the folder or file changed.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime, timedelta
import importlib.util
import os
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.helpers import (
    area_registry as ar, device_registry as dr, entity_registry as er, floor_registry as fr, label_registry as lr,
)
from homeassistant.loader import Integration
from homeassistant.util.dt import utc_from_timestamp

from ..const import DOMAIN, OAUTH_ISSUER_PATH, OAUTH_RESOURCE_PATH
from ..tools.discovery import _domain_entries
from ..ws_dispatch import WsDispatchError, async_get_lovelace_config, async_ws_command
from .context import ScanContext
from .findings import Finding
from .fixes import security_fix
from .unused import location_ids_in, location_mentions, yaml_mentions

SECTION = "core_changes"
TIDY = "tidy"
OPEN_VIEW = "integration_open_view"
PHOENIX_OPEN_VIEW = "phoenix_open_view"
OPEN_WEBHOOK = "integration_open_webhook"
HIDDEN_CODE = "integration_hidden_code"
REQUIREMENT_URL = "integration_requirement_url"
UNUSED_INTEGRATION = "integration_unused"
UNUSED_BLUEPRINT = "blueprint_unused"
# A folder or file changed this recently may be waiting for a restart or for its first use.
UNUSED_DAYS = 14
# Files looked at per custom integration; past it, the rest count as not checked.
MAX_FILES = 5000
_SHOWN = 20
_PYC_MAGIC = importlib.util.MAGIC_NUMBER
_NATIVE = (".so", ".pyd")
# A requirement that installs from somewhere other than the package index, or passes pip an option.
_DIRECT = re.compile(r"(^\s*-)|(\b(git|hg|svn|bzr)\+)|(://)|(\s@\s)", re.I)
# Core's own example blueprints, installed with every home.
_CORE_BLUEPRINTS = "homeassistant"


def _view_of(handler: Any) -> HomeAssistantView | None:
    """The view a route handler serves, from the closure Core's request_handler_factory makes
    (HA-COUPLING POINT: that closure holds the view)."""
    for cell in getattr(handler, "__closure__", None) or ():
        try:
            value = cell.cell_contents
        except ValueError:
            continue
        if isinstance(value, HomeAssistantView):
            return value
    return None


def open_views(hass: HomeAssistant, owner_of: Any) -> dict[str, dict[str, Any]] | None:
    """Per custom integration, the paths it serves without sign-in and those open to other sites;
    None when the router cannot be read. ``owner_of`` maps a class to its custom integration."""
    app = getattr(getattr(hass, "http", None), "app", None)
    router = getattr(app, "router", None)
    if router is None:
        return None
    found: dict[str, dict[str, Any]] = {}
    for route in list(router.routes()):
        view = _view_of(route.handler)
        if view is None or (domain := owner_of(type(view))) is None:
            continue
        path = getattr(route.resource, "canonical", None) or str(view.url)
        entry = found.setdefault(domain, {"no_sign_in": set(), "cors": set()})
        if not view.requires_auth:
            entry["no_sign_in"].add(path)
        if view.cors_allowed:
            entry["cors"].add(path)
    return {domain: {key: sorted(paths)[:_SHOWN] for key, paths in entry.items()}
            for domain, entry in found.items() if entry["no_sign_in"] or entry["cors"]}


def phoenix_doors() -> dict[str, frozenset[str]]:
    """Phoenix's own addresses that skip Home Assistant's sign-in, by what guards each one.

    ``access_key``: every request needs a Phoenix access key (the MCP server and its context).
    ``app_sign_in``: an app's OAuth sign-in, which waits for an administrator's approval, and its
    token and revoke steps. ``public_info``: how to sign in and how to use Phoenix, with no home
    data. Named here rather than read from the views, which import far more than a scan needs; a
    test holds them to every open view Phoenix registers.
    """
    root, issuer = OAUTH_RESOURCE_PATH, OAUTH_ISSUER_PATH
    return {
        "access_key": frozenset({root, f"{root}/", f"{root}/context"}),
        "app_sign_in": frozenset({f"{issuer}/authorize", f"{issuer}/token", f"{issuer}/revoke"}),
        "public_info": frozenset({
            f"/.well-known/oauth-protected-resource{root}", f"/.well-known/oauth-authorization-server{issuer}",
            f"/.well-known/openid-configuration{issuer}", f"{issuer}/.well-known/openid-configuration",
            f"{root}/skill",
        }),
    }


def _phoenix_finding(domain: str, name: str, paths: dict[str, list[str]]) -> Finding | None:
    """Phoenix's own open addresses as one finding grouped by what guards them; None when any is not
    one Phoenix knows, which then reads as any integration's would."""
    served = set(paths["no_sign_in"]) | set(paths["cors"])
    doors = phoenix_doors()
    if not served <= set().union(*doors.values()):
        return None
    return Finding(SECTION, PHOENIX_OPEN_VIEW, "low", "integration", domain, name, params={"count": len(served)},
                   evidence={group: sorted(served & known) for group, known in doors.items() if served & known},
                   manual="phoenix_doors")


def open_webhooks(hass: HomeAssistant, custom: Iterable[str]) -> dict[str, int] | None:
    """Per custom integration, how many webhooks it registered that accept calls from outside the
    home network; None when the webhook table cannot be read. Ids are never returned."""
    if "webhook" not in hass.config.components:
        return {}
    handlers = hass.data.get("webhook")
    if not isinstance(handlers, dict):
        return None
    domains = set(custom)
    found: dict[str, int] = {}
    for item in list(handlers.values()):
        domain = getattr(item, "domain", None)
        if domain in domains and getattr(item, "local_only", True) is False:
            found[domain] = found.get(domain, 0) + 1
    return found


def hidden_code(folder: str) -> tuple[dict[str, list[str]], bool]:
    """In one integration folder: compiled modules with no source, unchecked-hash ones, and native
    modules standing in for a source file, by kind, as paths inside the folder; and whether every
    file was looked at. Executor only."""
    found: dict[str, list[str]] = {"sourceless": [], "unchecked": [], "native": []}
    seen = 0
    for root, dirs, files in os.walk(folder):
        dirs[:] = [name for name in dirs if not name.startswith(".")]
        cache = os.path.basename(root) == "__pycache__"
        source_dir = os.path.dirname(root) if cache else root
        for name in files:
            seen += 1
            if seen > MAX_FILES:
                return found, False
            path = os.path.join(root, name)
            shown = os.path.relpath(path, folder)
            if name.endswith(".pyc"):
                stem = name.split(".", 1)[0]
                has_source = os.path.exists(os.path.join(source_dir, stem + ".py"))
                # Python imports a cached module only beside its source (PEP 3147), so a leftover
                # in __pycache__ never runs; one outside it runs with no source at all.
                if not cache and not has_source:
                    found["sourceless"].append(shown)
                elif cache and has_source and _unchecked(path):
                    found["unchecked"].append(shown)
            elif name.endswith(_NATIVE):
                stem = name.split(".", 1)[0]
                if os.path.exists(os.path.join(root, stem + ".py")) or os.path.isdir(os.path.join(root, stem)):
                    found["native"].append(shown)
    return found, True


def _unchecked(path: str) -> bool:
    """Whether a compiled module of this Python says never to compare it with its source."""
    try:
        with open(path, "rb") as handle:
            header = handle.read(16)
    except OSError:
        return False
    if len(header) < 16 or header[:4] != _PYC_MAGIC:
        return False
    flags = int.from_bytes(header[4:8], "little")
    return flags & 0b01 == 1 and flags & 0b10 == 0


def direct_requirements(manifest: dict[str, Any]) -> list[str]:
    """The requirements a manifest installs from outside the package index, or with a pip option."""
    listed = manifest.get("requirements")
    return [item for item in listed if isinstance(item, str) and _DIRECT.search(item)] if isinstance(listed, list) else []


async def security_findings(ctx: ScanContext, custom: dict[str, Any], owner_of: Any, read: Any,
                            excluded: set[str], outside: bool) -> list[Finding]:
    """The Security Checkup's findings of this module, for the custom integrations ``custom`` holds.
    ``read`` runs one read of running objects and counts a failure as not checked; ``outside`` is
    whether Home Assistant is reachable from outside the home."""
    hass = ctx.hass
    findings: list[Finding] = []

    def name(domain: str) -> str:
        integration = custom.get(domain)
        return str(integration.manifest.get("name") or domain) if integration is not None else domain

    for domain, paths in sorted((read(lambda: open_views(hass, owner_of)) or {}).items()):
        if domain in excluded or domain not in custom:
            continue
        if domain == DOMAIN and (own := _phoenix_finding(domain, name(domain), paths)) is not None:
            findings.append(own)
            continue
        severity = ("medium" if outside else "low") if paths["no_sign_in"] else "low"
        findings.append(Finding(SECTION, OPEN_VIEW, severity, "integration", domain, name(domain),
                                params={"count": len(paths["no_sign_in"]) + len(paths["cors"])},
                                evidence={"no_sign_in": paths["no_sign_in"], "cors": paths["cors"]},
                                manual="review_integration_change"))
    for domain, count in sorted((read(lambda: open_webhooks(hass, custom)) or {}).items()):
        findings.append(Finding(SECTION, OPEN_WEBHOOK, "medium" if outside else "low", "integration", domain,
                                name(domain), params={"count": count}, manual="review_integration_change"))
    for domain, integration in sorted(custom.items()):
        if direct := direct_requirements(integration.manifest):
            findings.append(Finding(SECTION, REQUIREMENT_URL, "medium", "integration", domain, name(domain),
                                    evidence={"requirements": direct[:_SHOWN]}, manual="review_integration_change"))
        folder = str(integration.file_path)
        kinds, complete = await hass.async_add_executor_job(hidden_code, folder)
        if not complete:
            ctx.could_not_check(SECTION)
        if any(kinds.values()):
            severity = "high" if kinds["sourceless"] or kinds["native"] else "medium"
            findings.append(Finding(SECTION, HIDDEN_CODE, severity, "integration", domain, name(domain),
                                    evidence={key: files[:_SHOWN] for key, files in kinds.items() if files},
                                    manual="review_integration_change"))
    return findings


def _changed_at(path: str) -> float:
    """The newest change time of a folder or file, its files included. Executor only."""
    newest = os.stat(path).st_mtime
    if os.path.isdir(path):
        for root, _dirs, files in os.walk(path):
            for name in files:
                try:
                    newest = max(newest, os.stat(os.path.join(root, name)).st_mtime)
                except OSError:
                    continue
    return newest


def _bundled(folders: dict[str, str]) -> set[str]:
    """The domains whose folder is a link into another custom integration's folder: a part that
    integration installs with itself and puts back at each start, such as an optional helper. Executor only."""
    real = {domain: os.path.realpath(folder) for domain, folder in folders.items()}
    return {domain for domain, path in real.items()
            if any(other != domain and path.startswith(parent + os.sep) for other, parent in real.items())}


async def _idle_integrations(hass: HomeAssistant, custom: dict[str, Integration]) -> dict[str, Integration]:
    """The custom integrations on disk that are not loaded, have no config entry and are not a part another
    one links in. Home Assistant lists a folder deleted since it started until it starts again."""
    idle = {domain: integration for domain, integration in custom.items()
            if domain not in hass.config.components and not hass.config_entries.async_entries(domain)}
    if not idle:
        return {}

    def left_out() -> set[str]:
        return _bundled({domain: str(integration.file_path) for domain, integration in custom.items()}) | {
            domain for domain, integration in idle.items() if not os.path.isdir(integration.file_path)}

    skipped = await hass.async_add_executor_job(left_out)
    return {domain: integration for domain, integration in idle.items() if domain not in skipped}


async def _unchanged_days(hass: HomeAssistant, integration: Integration, now: datetime) -> int | None:
    """Whole days since the integration's folder changed, or None before ``UNUSED_DAYS``."""
    changed = utc_from_timestamp(await hass.async_add_executor_job(_changed_at, str(integration.file_path)))
    return (now - changed).days if now - changed >= timedelta(days=UNUSED_DAYS) else None


async def unused_integrations(ctx: ScanContext, custom: dict[str, Integration]) -> list[Finding]:
    """Custom integration folders that nothing sets up: no config entry, not loaded, not named in
    any YAML file, unchanged for ``UNUSED_DAYS``, and not a part another custom integration links in."""
    hass = ctx.hass
    idle = {domain: integration for domain, integration in (await _idle_integrations(hass, custom)).items()
            if not ctx.excluded_integration(domain)}
    if not idle:
        return []
    named = await hass.async_add_executor_job(yaml_mentions, hass.config.config_dir, list(idle))
    if named is None:
        ctx.could_not_check(TIDY, len(idle))
        return []
    findings: list[Finding] = []
    for domain, integration in sorted(idle.items()):
        ctx.cover(TIDY).checked += 1
        if domain in named or (days := await _unchanged_days(hass, integration, ctx.now)) is None:
            continue
        findings.append(Finding(TIDY, UNUSED_INTEGRATION, "low", "integration", domain,
                                str(integration.manifest.get("name") or domain),
                                params={"unchanged_days": days}, manual="remove_unused_integration"))
    return findings


async def async_unused_integration(hass: HomeAssistant, custom: dict[str, Integration], domain: str,
                                   now: datetime) -> Integration | None:
    """The custom integration if nothing sets it up or names it now, else None: what a removal checks again
    before it runs. None too when a YAML file could not be read."""
    if (integration := (await _idle_integrations(hass, custom)).get(domain)) is None:
        return None
    named = await hass.async_add_executor_job(yaml_mentions, hass.config.config_dir, [domain])
    if named is None or domain in named or await _unchanged_days(hass, integration, now) is None:
        return None
    return integration


def _blueprints(config_dir: str) -> list[tuple[str, str, float]]:
    """(domain, path under the domain's folder, change time) of each blueprint file. Executor only."""
    found: list[tuple[str, str, float]] = []
    for domain in ("automation", "script"):
        base = os.path.join(config_dir, "blueprints", domain)
        for root, dirs, files in os.walk(base):
            dirs[:] = [name for name in dirs if not name.startswith(".")]
            for name in files:
                if name.endswith((".yaml", ".yml")):
                    path = os.path.join(root, name)
                    found.append((domain, os.path.relpath(path, base).replace(os.sep, "/"), os.stat(path).st_mtime))
    return found


def _used_blueprints(hass: HomeAssistant) -> tuple[set[tuple[str, str]], bool]:
    """(domain, path) of every blueprint an automation or script uses, and whether all were read."""
    used: set[tuple[str, str]] = set()
    complete = True
    for domain in ("automation", "script"):
        entries, gaps = _domain_entries(hass, domain)
        complete = complete and not gaps
        configs = entries.values() if isinstance(entries, dict) else entries
        for config in configs:
            blueprint = config.get("use_blueprint") if isinstance(config, dict) else None
            if isinstance(blueprint, dict) and isinstance(blueprint.get("path"), str):
                used.add((domain, blueprint["path"]))
    return used, complete


async def unused_blueprints(ctx: ScanContext) -> list[Finding]:
    """Blueprints no automation or script uses, unchanged for ``UNUSED_DAYS``. Core's own examples
    are said to be examples."""
    hass = ctx.hass
    files = await hass.async_add_executor_job(_blueprints, hass.config.config_dir)
    if not files:
        return []
    used, complete = await hass.async_add_executor_job(_used_blueprints, hass)
    if not complete:
        ctx.could_not_check(TIDY, len(files))
        return []
    findings: list[Finding] = []
    for domain, path, changed in files:
        ctx.cover(TIDY).checked += 1
        age = ctx.now - utc_from_timestamp(changed)
        if (domain, path) in used or age < timedelta(days=UNUSED_DAYS):
            continue
        # Removed through delete_blueprint, which keeps a copy to restore and which Core refuses while in use.
        findings.append(Finding(TIDY, UNUSED_BLUEPRINT, "low", "blueprint", f"{domain}/{path}", path,
                                params={"domain": domain, "unchanged_days": age.days,
                                        **({"example": True} if path.startswith(f"{_CORE_BLUEPRINTS}/") else {})},
                                fix={"kind": "unused_blueprint", "tool": "delete_blueprint",
                                     "target": f"{domain}/{path}"}))
    return findings


async def tidy_findings(ctx: ScanContext) -> list[Finding]:
    """Custom integrations and blueprints nothing uses, for the tidy section."""
    # Local: read through the loader module, so its own custom integration cache answers.
    from homeassistant.loader import async_get_custom_components

    custom = await async_get_custom_components(ctx.hass)
    return [*await unused_integrations(ctx, dict(custom)), *await unused_blueprints(ctx), *await _unused_registry(ctx)]


# An area, floor or label made this recently may still be waiting for what goes in it.
REGISTRY_UNUSED_DAYS = 14


async def _stored_configs(hass: HomeAssistant) -> list[Any] | None:
    """Every stored dashboard and every integration's settings, or None when a dashboard could not be read.
    A dashboard Home Assistant draws by itself has nothing stored."""
    configs: list[Any] = [{**entry.data, **entry.options} for entry in hass.config_entries.async_entries()]
    if "lovelace" not in hass.config.components:
        return configs
    try:
        listed = await async_ws_command(hass, "lovelace/dashboards/list", {})
        paths = [None, *(item.get("url_path") for item in listed if isinstance(item, dict) and item.get("url_path"))]
        for url_path in paths:
            config = await async_get_lovelace_config(hass, url_path)
            if config is not None:
                configs.append(config)
    except WsDispatchError:
        return None
    return configs


async def async_mentioned(hass: HomeAssistant, idents: list[str]) -> set[str] | None:
    """The area, floor or label ids some YAML file, stored dashboard or integration's settings names
    (unused.location_ids_in), or None when any of them could not be read."""
    named = await hass.async_add_executor_job(location_mentions, hass.config.config_dir, idents)
    configs = await _stored_configs(hass) if named is not None else None
    if named is None or configs is None:
        return None
    used = set().union(*(location_ids_in(config) for config in configs)) if configs else set()
    return set(named) | {ident for ident in idents if ident.lower() in used}


def _used_registry_ids(hass: HomeAssistant) -> tuple[set[str], set[str], set[str]]:
    """The areas something is in, the floors an area is on, and the labels something carries."""
    used_areas: set[str] = set()
    used_labels: set[str] = set()
    for entry in er.async_get(hass).entities.values():
        if entry.area_id:
            used_areas.add(entry.area_id)
        used_labels |= set(entry.labels)
    devices = dr.async_get(hass)
    for device in devices.devices:
        if device.area_id:
            used_areas.add(device.area_id)
        used_labels |= set(device.labels)
    used_floors: set[str] = set()
    for area in ar.async_get(hass).async_list_areas():
        used_labels |= set(area.labels)
        if area.floor_id:
            used_floors.add(area.floor_id)
    return used_areas, used_floors, used_labels


async def async_registry_unused(hass: HomeAssistant, kind: str, ident: str) -> Any | None:
    """The area, floor or label if nothing is in it, carries it or names it now, else None: what a removal
    checks again before it runs."""
    registries = {"area": (ar.async_get(hass).async_get_area, 0), "floor": (fr.async_get(hass).async_get_floor, 1),
                  "label": (lr.async_get(hass).async_get_label, 2)}
    if kind not in registries:
        return None
    lookup, index = registries[kind]
    item = lookup(ident)
    if item is None or ident in _used_registry_ids(hass)[index]:
        return None
    named = await async_mentioned(hass, [ident])
    return item if named is not None and ident not in named else None


def _old_enough(ctx: ScanContext, item: Any) -> bool:
    created = getattr(item, "created_at", None)
    return created is None or ctx.now - created >= timedelta(days=REGISTRY_UNUSED_DAYS)


async def _unused_registry(ctx: ScanContext) -> list[Finding]:
    """Areas nothing is in, floors no area is on, and labels nothing carries, that no YAML file names
    (automations and scripts included) and that are older than ``REGISTRY_UNUSED_DAYS``. Excluded
    areas and labels are left alone; any unreadable YAML reports nothing."""
    hass = ctx.hass
    areas, floors, labels = ar.async_get(hass), fr.async_get(hass), lr.async_get(hass)
    used_areas, used_floors, used_labels = _used_registry_ids(hass)
    excluded_areas = set(ctx.exclusions.get("areas", ()))
    excluded_labels = set(ctx.exclusions.get("labels", ()))
    candidates: list[tuple[str, str, Any]] = [
        *(("area", area.id, area) for area in areas.async_list_areas()
          if area.id not in used_areas and area.id not in excluded_areas and _old_enough(ctx, area)),
        *(("floor", floor.floor_id, floor) for floor in floors.async_list_floors()
          if floor.floor_id not in used_floors and _old_enough(ctx, floor)),
        *(("label", label.label_id, label) for label in labels.async_list_labels()
          if label.label_id not in used_labels and label.label_id not in excluded_labels and _old_enough(ctx, label)),
    ]
    if not candidates:
        return []
    named = await async_mentioned(hass, [ident for _kind, ident, _item in candidates])
    if named is None:
        ctx.could_not_check("tidy", len(candidates))
        return []
    findings: list[Finding] = []
    for kind, ident, item in candidates:
        ctx.cover("tidy").checked += 1
        if ident in named:
            continue
        findings.append(Finding("tidy", f"{kind}_unused", "low", kind, ident, str(item.name),
                                fix=security_fix(f"{kind}_remove", ident)))
    return findings
