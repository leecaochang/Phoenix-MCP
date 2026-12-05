"""A default theme that no longer exists, and the repair that stores Home Assistant's own instead.

Home Assistant's real frontend component sets up its themes from YAML and the themes it stored;
the check reads what is stored and what is loaded, and the repair calls frontend.set_theme.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from homeassistant.components.frontend import DATA_DEFAULT_DARK_THEME, DATA_DEFAULT_THEME
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
from custom_components.phoenix_mcp.health import security_fix, theme
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings
from tests.runtime_fixtures import make_admin_data

THEMES = {"Midnight": {"primary-color": "#000"}, "Daylight": {"primary-color": "#fff"}}


async def _setup(hass: HomeAssistant, hass_storage, light: str | None, dark: str | None) -> None:
    """The frontend with two YAML themes, starting from what it stored."""
    hass_storage["frontend_theme"] = {"version": 1, "key": "frontend_theme",
                                      "data": {DATA_DEFAULT_THEME: light, DATA_DEFAULT_DARK_THEME: dark}}
    assert await async_setup_component(hass, "frontend", {"frontend": {"themes": THEMES}})
    await hass.async_block_till_done()


def _ctx(hass: HomeAssistant) -> ScanContext:
    return ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())


@pytest.mark.parametrize(("light", "dark", "expected"), [
    ("Gone", None, {"light": "Gone"}),
    ("Midnight", "Gone dark", {"dark": "Gone dark"}),
    ("Gone", "Also gone", {"light": "Gone", "dark": "Also gone"}),
    ("Midnight", "Daylight", {}),
    ("default", None, {}),
    ("default", "none", {}),
], ids=["light_gone", "dark_gone", "both_gone", "both_exist", "home_assistant_default", "no_dark_theme"])
async def test_a_stored_theme_that_no_longer_exists_is_found(hass, hass_storage, light, dark, expected):
    await _setup(hass, hass_storage, light, dark)
    assert await theme.missing_themes(hass) == expected
    findings = await theme.themes(_ctx(hass))
    assert {f.params["mode"]: f.params["theme"] for f in findings} == expected
    for finding in findings:
        assert finding.problem == "theme_missing" and finding.section == "tidy"
        assert finding.fix == {"kind": "security_theme_reset", "tool": "fix_security_finding",
                               "target": f"theme_reset:{finding.params['mode']}"}


@pytest.mark.parametrize(("light", "dark", "mode"), [("Gone", None, "light"), ("Midnight", "Gone dark", "dark")])
async def test_the_reset_stores_home_assistants_own_theme(hass, hass_storage, light, dark, mode):
    await _setup(hass, hass_storage, light, dark)
    subject, refusal = await security_fix._current("theme_reset", mode, hass, MagicMock())
    assert refusal is None and subject[0] == mode
    diff = security_fix._diff("theme_reset", subject)
    assert diff["summary_key"] == f"diff.security_fix.theme_reset.{mode}"
    grant = HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(),
                           created_by="admin", expires_at=utcnow() + timedelta(hours=1))
    grant.health_scope = HealthScope()
    result, outcome, _ = await security_fix.execute_security_fix(
        {"action": "theme_reset", "target": mode}, grant, hass, make_admin_data([]))
    assert outcome == "allowed", result
    assert await theme.missing_themes(hass) == {}
    assert hass.data[DATA_DEFAULT_THEME] == ("default" if mode == "light" else "Midnight")
    _subject, refusal = await security_fix._current("theme_reset", mode, hass, MagicMock())
    assert refusal is not None


async def test_without_the_frontend_store_nothing_is_found(hass):
    assert await theme.missing_themes(hass) == {}
