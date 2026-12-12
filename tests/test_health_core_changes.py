"""Security Checkup, Changes to Home Assistant: custom integrations that replace parts of it.

The replacement code is compiled with a file name under the config folder's custom_components, so the
check reads the same fact it reads at run time: the file a function was written in. A custom
integration with a built-in's domain shows both manifests (High for a sign-in or web server domain,
Low otherwise); one answering Home Assistant's own websocket commands is Medium (High for auth/);
a middleware, a sign-in provider or a replaced method in the watched sign-in and permission code is
High. Home Assistant's own code, an integration's own namespaced commands and an excluded integration
give nothing, and an unreadable internal counts as not checked. A handler behind Home Assistant's own
decorators is still found, code in a folder without a manifest is reported by its folder, and an object
whose attribute reads raise ends nothing.
"""

from __future__ import annotations

import functools
import importlib
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

from homeassistant import loader
from homeassistant.auth import AuthManager
from homeassistant.components.http import ban
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.health import core_changes
from custom_components.phoenix_mcp.health.context import Coverage

_SOURCE = '''
import functools

def handler(hass, connection, msg):
    return None

async def middleware(request, handler):
    return await handler(request)

def patched(*args, **kwargs):
    return None

def wraps_original(original):
    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        return original(*args, **kwargs)
    return wrapper

class Provider:
    type = "header"
    id = None
'''


def _custom_module(hass: HomeAssistant, domain: str, monkeypatch: pytest.MonkeyPatch) -> ModuleType:
    """A module whose code was written under custom_components/<domain>/, as a custom integration's is."""
    path = Path(hass.config.config_dir, "custom_components", domain, "patch.py")
    module = ModuleType(f"custom_components.{domain}.patch")
    module.__file__ = str(path)
    exec(compile(_SOURCE, str(path), "exec"), module.__dict__)
    monkeypatch.setitem(sys.modules, module.__name__, module)
    module.Provider.__module__ = module.__name__
    return module


def _integration(domain: str, **manifest: Any) -> dict[str, Any]:
    """A custom integration's manifest; Home Assistant loads a custom integration only with a version."""
    return {"domain": domain, "name": domain.title(), "version": "1.0", **manifest}


class _CustomIntegrations:
    """Custom integrations written to the config folder, where Home Assistant's own loader finds them."""

    def __init__(self, hass: HomeAssistant, folder: Path) -> None:
        self._hass = hass
        self._folder = folder

    def __setitem__(self, domain: str, manifest: dict[str, Any]) -> None:
        """Install one custom integration and make the loader scan the folder again."""
        integration = self._folder / domain
        integration.mkdir(parents=True)
        (integration / "manifest.json").write_text(json.dumps(manifest))
        (integration / "__init__.py").write_text("")
        importlib.invalidate_caches()
        loader.async_clear_custom_components_cache(self._hass)


def _ctx(hass: HomeAssistant, excluded: frozenset[str] = frozenset()) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    skipped: list[str] = []
    return SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
                           excluded_integration=lambda domain: domain in excluded, skip_excluded=skipped.append,
                           skipped=skipped)


@pytest.fixture
def custom(hass: HomeAssistant, monkeypatch):
    """The config folder's custom_components on the import path; Phoenix itself is the only one until a test adds more."""
    folder = Path(hass.config.config_dir, "custom_components")
    folder.mkdir(parents=True, exist_ok=True)
    monkeypatch.syspath_prepend(hass.config.config_dir)
    importlib.invalidate_caches()
    loader.async_clear_custom_components_cache(hass)
    return _CustomIntegrations(hass, folder)


@pytest.fixture
async def clean(hass: HomeAssistant, monkeypatch):
    """Home Assistant's own web server and its middlewares; no websocket commands unless a test sets them."""
    assert await async_setup_component(hass, "http", {})
    monkeypatch.setitem(hass.data, "websocket_api", {})


async def _scan(hass: HomeAssistant, ctx: SimpleNamespace | None = None) -> tuple[list, SimpleNamespace]:
    ctx = ctx or _ctx(hass)
    return await core_changes.core_changes(ctx), ctx


def _by_problem(found: list) -> dict[str, tuple[str, str]]:
    return {finding.problem: (finding.object_id, finding.severity) for finding in found}


async def test_phoenix_alone_gives_nothing(hass: HomeAssistant, custom, clean):
    """Phoenix is itself a custom integration and the only one installed; it changes nothing."""
    found, ctx = await _scan(hass)
    assert found == [] and ctx.covers["core_changes"].checked == 1


async def test_an_override_of_a_built_in_shows_both_manifests_and_ranks_low(hass: HomeAssistant, custom, clean):
    custom["solarman"] = _integration("solarman", version="25.08.16", codeowners=["@someone"],
                                      documentation="https://github.com/someone/ha-solarman")
    MockConfigEntry(domain="solarman").add_to_hass(hass)
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_overrides_core": ("solarman", "low")}
    evidence = found[0].evidence
    assert evidence["version"] == "25.08.16" and evidence["codeowners"] == ["@someone"]
    assert evidence["documentation"] == "https://github.com/someone/ha-solarman" and evidence["config_entries"] == 1
    # The built-in's page to compare, and whether the same people keep both; not the built-in's own details.
    assert evidence["built_in"] == "https://www.home-assistant.io/integrations/solarman/"
    assert evidence["shares_code_owner"] is False
    assert "built_in_codeowners" not in evidence and "built_in_quality" not in evidence
    assert list(evidence)[0] == "documentation"
    assert found[0].manual == "review_integration_change"


@pytest.mark.parametrize("domain", sorted(core_changes.SECURITY_CORE_DOMAINS))
async def test_an_override_of_a_sign_in_or_web_domain_is_high(hass: HomeAssistant, custom, clean, domain):
    custom[domain] = _integration(domain)
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_overrides_core": (domain, "high")}


async def test_a_custom_integration_with_its_own_domain_is_no_override(hass: HomeAssistant, custom, clean):
    custom["garden_thing"] = _integration("garden_thing")
    found, ctx = await _scan(hass)
    # Phoenix and garden_thing.
    assert found == [] and ctx.covers["core_changes"].checked == 2


async def test_core_websocket_commands_answered_by_custom_code_are_reported(
        hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "shadow", monkeypatch)
    custom["shadow"] = _integration("shadow", version="1.0")
    hass.data["websocket_api"].update({
        "subscribe_entities": (module.handler, None),
        "lovelace/config": (functools.partial(module.handler), None),
        "shadow/own": (module.handler, None),
        "get_states": (lambda *_a: None, None),
    })
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_replaces_command": ("shadow", "medium")}
    assert found[0].evidence["commands"] == ["lovelace/config", "subscribe_entities"]


@pytest.mark.parametrize(("update", "manual", "waiting"), [
    (None, "review_integration_change", None),
    # Home Assistant's Marketplace names the integration in its picture; an update is waiting.
    (("on", "/api/brands/integration/shadow/icon.png", "1.1"), "review_integration_update", "1.1"),
    # HACS from the brands site; another integration's update says nothing about this one.
    (("on", "https://brands.home-assistant.io/_/other/icon.png", "2.0"), "review_integration_change", None),
    # Up to date: nothing to install.
    (("off", "/api/brands/integration/shadow/icon.png", "1.0"), "review_integration_change", None),
])
async def test_the_step_mentions_an_update_only_when_one_waits_for_that_integration(
        hass: HomeAssistant, custom, clean, monkeypatch, update, manual, waiting):
    module = _custom_module(hass, "shadow", monkeypatch)
    custom["shadow"] = _integration("shadow", version="1.0")
    hass.data["websocket_api"].update({"subscribe_entities": (module.handler, None)})
    if update:
        state, picture, latest = update
        hass.states.async_set("update.shadow_update", state, {"entity_picture": picture, "latest_version": latest, "installed_version": "1.0"})
    found, _ = await _scan(hass)
    assert found[0].manual == manual
    assert found[0].evidence.get("update_available") == waiting


async def test_an_auth_command_answered_by_custom_code_is_high(hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "shadow", monkeypatch)
    custom["shadow"] = _integration("shadow")
    hass.data["websocket_api"]["auth/current_user"] = (module.handler, None)
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_replaces_command": ("shadow", "high")}


async def test_a_custom_middleware_is_high(hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "proxyauth", monkeypatch)
    custom["proxyauth"] = _integration("proxyauth")
    hass.http.app.middlewares.extend([lambda request, handler: handler(request), module.middleware])
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_http_middleware": ("proxyauth", "high")}
    assert found[0].evidence["middlewares"] == 1


async def test_a_custom_sign_in_provider_is_high(hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "headerauth", monkeypatch)
    custom["headerauth"] = _integration("headerauth")
    # Added as such an integration adds one: into the running auth manager's providers.
    monkeypatch.setitem(hass.auth._providers, ("header", None), module.Provider())
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_auth_provider": ("headerauth", "high")}
    assert found[0].evidence["providers"] == ["header"]


async def test_a_patched_sign_in_method_is_high_even_behind_functools_wraps(
        hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "headerauth", monkeypatch)
    custom["headerauth"] = _integration("headerauth")
    monkeypatch.setattr(AuthManager, "async_validate_access_token",  # Core cannot: the case is custom code replacing this method
                        module.wraps_original(AuthManager.async_validate_access_token))
    monkeypatch.setattr(ban, "process_wrong_login", module.patched)  # Core cannot: the case is custom code replacing this function
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_patches_core": ("headerauth", "high")}
    assert found[0].evidence["patched"] == [
        "homeassistant.auth.AuthManager.async_validate_access_token",
        "homeassistant.components.http.ban.process_wrong_login"]


async def test_home_assistant_s_own_code_is_never_reported(hass: HomeAssistant, custom, clean, monkeypatch):
    custom["garden_thing"] = _integration("garden_thing")
    monkeypatch.setattr(AuthManager, "async_validate_access_token", lambda *_a: None)  # Core cannot: the case is a replacement written outside custom_components
    found, _ = await _scan(hass)
    assert found == []


async def test_an_excluded_integration_is_skipped_everywhere(hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "solarman", monkeypatch)
    custom["solarman"] = _integration("solarman")
    hass.data["websocket_api"]["subscribe_entities"] = (module.handler, None)
    found, ctx = await _scan(hass, _ctx(hass, frozenset({"solarman"})))
    assert found == [] and ctx.skipped == ["integration:solarman"]


@pytest.mark.parametrize("broken", ["table", "middlewares"])
async def test_an_unreadable_internal_counts_as_not_checked(hass: HomeAssistant, custom, clean, monkeypatch, broken):
    custom["garden_thing"] = _integration("garden_thing")
    if broken == "table":
        hass.data["websocket_api"] = "moved"
    else:
        monkeypatch.setattr(hass, "http", None)  # Core cannot: the case is an internal Home Assistant moved or removed
    found, ctx = await _scan(hass)
    # Without the web server, its routes are unreadable too.
    assert found == [] and ctx.covers["core_changes"].not_checked == (1 if broken == "table" else 2)


def test_every_watched_place_exists_in_the_running_home_assistant():
    import importlib
    for module_name, classes, _functions in core_changes.PATCH_WATCHED:
        module = importlib.import_module(module_name)
        assert all(hasattr(module, name) for name in classes), module_name


async def test_the_websocket_table_keeps_the_shape_the_check_reads(hass: HomeAssistant):
    from homeassistant.components import websocket_api
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "websocket_api", {})
    table = hass.data[websocket_api.DOMAIN]
    assert isinstance(table, dict) and "subscribe_entities" in table
    handler, _schema = table["subscribe_entities"]
    assert core_changes._code_file(handler).endswith("commands.py")


_DECORATED = '''
from homeassistant.components import websocket_api

@websocket_api.websocket_command({"type": "auth/current_user"})
@websocket_api.async_response
async def current_user(hass, connection, msg):
    return None

@websocket_api.websocket_command({"type": "config/auth/list"})
@websocket_api.require_admin
def list_users(hass, connection, msg):
    return None
'''


async def test_a_handler_behind_home_assistant_s_own_decorators_is_still_custom_code(
        hass: HomeAssistant, custom, clean):
    from homeassistant.components import websocket_api
    path = Path(hass.config.config_dir, "custom_components", "shadow", "commands.py")
    namespace: dict[str, Any] = {}
    exec(compile(_DECORATED, str(path), "exec"), namespace)
    custom["shadow"] = _integration("shadow")
    for handler in (namespace["current_user"], namespace["list_users"]):
        websocket_api.async_register_command(hass, handler)
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_replaces_command": ("shadow", "high")}
    assert found[0].evidence["commands"] == ["auth/current_user", "config/auth/list"]


async def test_custom_code_in_a_folder_without_a_manifest_is_reported_by_its_folder(
        hass: HomeAssistant, custom, clean, monkeypatch):
    module = _custom_module(hass, "shadow_lib", monkeypatch)
    custom["shadow"] = _integration("shadow")
    hass.data["websocket_api"]["auth/current_user"] = (module.handler, None)
    found, _ = await _scan(hass)
    assert _by_problem(found) == {"integration_replaces_command": ("shadow_lib", "high")}


async def test_an_object_whose_attribute_reads_raise_does_not_end_the_check(
        hass: HomeAssistant, custom, clean, monkeypatch):
    class Hostile:
        def __getattr__(self, name):
            raise ValueError(name)

    module = _custom_module(hass, "headerauth", monkeypatch)
    custom["headerauth"] = _integration("headerauth")
    monkeypatch.setattr(ban, "hostile_member", Hostile(), raising=False)  # Core cannot: no Core member raises on attribute reads
    monkeypatch.setattr(ban, "process_wrong_login", module.patched)  # Core cannot: the case is custom code replacing this function
    found, ctx = await _scan(hass)
    assert _by_problem(found) == {"integration_patches_core": ("headerauth", "high")}
    assert ctx.covers["core_changes"].not_checked == 0
