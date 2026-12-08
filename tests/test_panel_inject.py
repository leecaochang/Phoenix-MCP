"""Registration of the optional in-context injectors (panel.py).

async_sync_rule_buttons and async_sync_agentchat_inject add their extra ES-module URL
only when the matching setting is on AND the HA version meets the soft baseline, and
remove it when the setting is toggled off. The DOM injection itself is frontend code;
this file covers the registration gate, on Home Assistant's real frontend and its own
extra-module list.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL, UrlManager, add_extra_js_url
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp import panel as panel_mod
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.access_key_store import GlobalSettings

# Per injector: its sync and remove functions, its base URL, the hass.data key holding
# the URL it registered, and the setting that turns it on.
_KINDS = {
    "rules": (panel_mod.async_sync_rule_buttons, panel_mod.remove_rule_buttons,
             panel_mod._INJECT_JS_URL, panel_mod._INJECT_REGISTERED_URL_KEY, "rule_buttons_enabled"),
    "agentchat": (panel_mod.async_sync_agentchat_inject, panel_mod.remove_agentchat_inject,
                  panel_mod._AGENTCHAT_JS_URL, panel_mod._AGENTCHAT_REGISTERED_URL_KEY, "agentcli_global"),
}


@pytest.fixture
async def modules(hass: HomeAssistant) -> UrlManager:
    """Home Assistant's frontend, set up for real; its list of extra ES modules."""
    assert await async_setup_component(hass, "frontend", {})
    return hass.data[DATA_EXTRA_MODULE_URL]


def _settings(hass: HomeAssistant, kind: str, enabled: bool) -> MagicMock:
    """Phoenix's runtime data with the injector's setting on or off; returns its store."""
    store = MagicMock()
    store.get_settings.return_value = GlobalSettings(**{_KINDS[kind][4]: enabled})
    hass.data[DOMAIN] = SimpleNamespace(store=store)
    return store


def _ours(modules: UrlManager, base: str) -> set[str]:
    return {url for url in modules.urls if url == base or url.startswith(f"{base}?")}


@pytest.mark.parametrize("kind", _KINDS)
async def test_sync_sweeps_orphaned_urls(hass: HomeAssistant, modules: UrlManager, kind: str):
    sync, _remove, base, key, _setting = _KINDS[kind]
    unrelated = "/local/unrelated.js"
    for url in (base, base + "?v=old", unrelated):
        add_extra_js_url(hass, url)
    _settings(hass, kind, True)
    await sync(hass)
    assert modules.urls == {unrelated, hass.data[key]}


@pytest.mark.parametrize("kind", _KINDS)
async def test_sync_adds_module_when_enabled(hass: HomeAssistant, modules: UrlManager, kind: str):
    sync, _remove, base, key, _setting = _KINDS[kind]
    _settings(hass, kind, True)
    await sync(hass)
    url = hass.data[key]
    assert url.startswith(f"{base}?v=")
    assert _ours(modules, base) == {url}
    await sync(hass)
    assert _ours(modules, base) == {url}, "a second sync must not add a second copy"


@pytest.mark.parametrize("kind", _KINDS)
async def test_sync_does_nothing_when_disabled(hass: HomeAssistant, modules: UrlManager, kind: str):
    sync, _remove, base, key, _setting = _KINDS[kind]
    _settings(hass, kind, False)
    await sync(hass)
    assert _ours(modules, base) == set()
    assert key not in hass.data


@pytest.mark.parametrize("kind", _KINDS)
async def test_sync_skips_below_version_baseline(hass: HomeAssistant, modules: UrlManager, kind: str):
    """A floor above the running Home Assistant withholds the injector."""
    sync, _remove, base, key, _setting = _KINDS[kind]
    _settings(hass, kind, True)
    with patch.object(panel_mod, "RULE_BUTTONS_MIN_HA", "9999.1.0"):
        await sync(hass)
    assert _ours(modules, base) == set()
    assert key not in hass.data


@pytest.mark.parametrize("kind", _KINDS)
async def test_sync_removes_when_toggled_off(hass: HomeAssistant, modules: UrlManager, kind: str):
    sync, _remove, base, key, setting = _KINDS[kind]
    store = _settings(hass, kind, True)
    await sync(hass)
    assert _ours(modules, base)
    store.get_settings.return_value = GlobalSettings(**{setting: False})
    await sync(hass)
    assert _ours(modules, base) == set()
    assert key not in hass.data


@pytest.mark.parametrize("kind", _KINDS)
async def test_remove_clears_registration(hass: HomeAssistant, modules: UrlManager, kind: str):
    sync, remove, base, key, _setting = _KINDS[kind]
    _settings(hass, kind, True)
    await sync(hass)
    remove(hass)
    assert _ours(modules, base) == set()
    assert key not in hass.data


# --- the HA version baseline ------------------------------------------------


def test_version_gate_actually_compares():
    """The baseline must decide something, not merely be declared.

    The gate reads the package version constant (hass.config has no version attribute)
    and fails open on error, so a gate that raised internally would return True for
    every version. Raising the floor above the running version must flip it.
    """
    from custom_components.phoenix_mcp import panel as panel_mod

    assert panel_mod._inject_version_ok() is True

    with patch.object(panel_mod, "RULE_BUTTONS_MIN_HA", "9999.1.0"):
        assert panel_mod._inject_version_ok() is False


@pytest.mark.fail_open("an unparseable version baseline")
def test_version_gate_fails_open_on_an_unparseable_baseline():
    """A version that cannot be parsed leaves the feature enabled.

    The in-page feature detection self-disables on a DOM it does not recognise, so the
    worst case of a wrong answer here is a script that adds nothing; withholding it on a
    parse failure would disable a working feature instead.
    """
    from custom_components.phoenix_mcp import panel as panel_mod

    with patch.object(panel_mod, "RULE_BUTTONS_MIN_HA", "not-a-version"):
        assert panel_mod._inject_version_ok() is True


def test_the_baseline_is_below_the_home_assistant_under_test():
    """A floor above the pinned Home Assistant would turn every injector test into a
    test of the disabled branch.
    """
    from awesomeversion import AwesomeVersion
    from homeassistant.const import __version__ as ha_version

    from custom_components.phoenix_mcp.const import RULE_BUTTONS_MIN_HA

    assert AwesomeVersion(ha_version) >= AwesomeVersion(RULE_BUTTONS_MIN_HA)


def test_module_graph_revision_matches_entry_url(tmp_path):
    from custom_components.phoenix_mcp.panel import _module_url_with_cache_bust
    path = tmp_path / "module.js"
    path.write_text("example")
    version = tmp_path / "module.js.version"
    version.write_text("abc1234567")
    assert _module_url_with_cache_bust(path, "/module.js") == "/module.js?v=abc1234567"
    version.write_text("invalid revision")
    assert _module_url_with_cache_bust(path, "/module.js") == f"/module.js?v={int(path.stat().st_mtime)}"
