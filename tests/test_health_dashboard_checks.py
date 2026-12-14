"""Dashboards pointing at things that are gone, beyond missing entities, in a Health scan's references section.

Real Core throughout: the lovelace component stores the dashboards, the frontend loads the themes, and
the registries and auth hold the areas, devices, floors, labels and users the cards name.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, floor_registry as fr
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.health import dashboard_checks, reference_checks
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings
from custom_components.phoenix_mcp.tools.discovery import _relationship_dashboards
from custom_components.phoenix_mcp.ws_dispatch import async_save_lovelace_config


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    return ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, utcnow())


async def _findings(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> dict[str, object]:
    ctx = _ctx(hass, prohibited)
    registries = reference_checks._Registries(ctx)
    await registries.async_read_users(hass)
    return {f.problem: f for f in await dashboard_checks.dashboard_findings(ctx, registries)}


@pytest.fixture
async def home(hass: HomeAssistant, hass_storage) -> HomeAssistant:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "frontend", {"frontend": {"themes": {"Nord": {"primary-color": "#000"}}}})
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"porch": {}}})
    await hass.async_block_till_done()
    return hass


async def test_each_kind_of_gone_reference_on_a_dashboard_is_its_own_finding(home: HomeAssistant, hass_admin_user):
    hass = home
    kitchen = ar.async_get(hass).async_create("Kitchen")
    ground = fr.async_get(hass).async_create("Ground")
    layout = {"views": [
        {"title": "Home", "path": "home", "theme": "Nord", "visible": [{"user": hass_admin_user.id}, {"user": "0" * 32}],
         "cards": [
             {"type": "area", "area": kitchen.id, "navigation_path": "/lovelace/garden"},
             {"type": "area", "area": "old_porch", "navigation_path": "/lovelace/home"},
             {"type": "tile", "entity": "input_boolean.Porch", "theme": "Solarized",
              "tap_action": {"action": "perform-action", "perform_action": "sprinkler.water_lawn",
                             "target": {"floor_id": [ground.floor_id, "attic"], "label_id": "{{ label }}"}},
              "hold_action": {"action": "navigate", "navigation_path": "/lovelace/1?edit=1"}},
             {"type": "conditional", "conditions": [{"condition": "user", "users": ["f" * 32]}],
              "card": {"type": "button", "tap_action": {"action": "call-service", "service": "input_boolean.toggle"}}},
             {"type": "custom:mushroom-card", "area_id": "not_an_area", "theme": "Anything",
              "tap_action": {"action": "navigate", "navigation_path": "/lovelace/basement"}},
             {"type": "button", "tap_action": {"action": "navigate", "navigation_path": "/config/areas"}},
             {"type": "button", "tap_action": {"action": "navigate", "navigation_path": "#popup"}},
         ]},
        {"title": "Lights", "cards": []}]}
    await async_save_lovelace_config(hass, None, layout)
    found = await _findings(hass)
    assert sorted(found) == ["action_unknown", "dashboard_theme_missing", "dashboard_view_missing",
                             "references_missing_ids", "references_missing_users", "references_wrong_case"]
    assert found["references_missing_ids"].evidence["refs"] == [
        {"path": "views[0].cards[1].area", "kind": "area", "id": "old_porch"},
        {"path": "views[0].cards[2].tap_action.target.floor_id[1]", "kind": "floor", "id": "attic"}]
    # A custom card's own fields are not read; its actions are.
    assert found["dashboard_view_missing"].evidence["refs"] == [
        {"path": "views[0].cards[0].navigation_path", "kind": "view", "id": "/lovelace/garden"},
        {"path": "views[0].cards[4].tap_action.navigation_path", "kind": "view", "id": "/lovelace/basement"}]
    assert found["dashboard_theme_missing"].evidence["refs"] == [
        {"path": "views[0].cards[2].theme", "kind": "theme", "id": "Solarized"}]
    assert found["action_unknown"].evidence["refs"] == [
        {"path": "views[0].cards[2].tap_action.perform_action", "action": "sprinkler.water_lawn"}]
    assert found["references_missing_users"].evidence["refs"] == [
        {"path": "views[0].visible[1].user", "kind": "user", "id": "0" * 32},
        {"path": "views[0].cards[3].conditions[0].users[0]", "kind": "user", "id": "f" * 32}]
    assert found["references_wrong_case"].evidence["refs"] == [
        {"path": "views[0].cards[2].entity", "kind": "case", "id": "input_boolean.Porch", "entity": "input_boolean.porch"}]
    finding = found["references_missing_ids"]
    assert (finding.object_kind, finding.object_id, finding.severity, finding.manual) == ("dashboard", "lovelace", "low", None)
    # The fix may change only the listed spots.
    assert finding.fix == {"kind": "patch_dashboard", "tool": "patch_dashboard", "target": "lovelace", "paths": [
        '["views", 0, "cards", 1, "area"]', '["views", 0, "cards", 2, "tap_action", "target", "floor_id", 1]']}
    assert finding.evidence["card_locations"][0] == {
        "view": "Home", "view_index": 0, "view_url": "/lovelace/home", "card_index": 1, "card_type": "area", "card": None}


async def test_a_clean_dashboard_and_a_strategy_dashboard_give_no_finding(home: HomeAssistant):
    hass = home
    await async_save_lovelace_config(hass, None, {"views": [
        {"path": "home", "cards": [{"type": "button", "tap_action": {"action": "navigate", "navigation_path": "/lovelace/0"}},
                                   {"type": "entities", "entities": ["input_boolean.porch", "light.Gone"]}]}]})
    assert await _findings(hass) == {}
    # A strategy draws its own views, so a link into it cannot be judged.
    await async_save_lovelace_config(hass, None, {"strategy": {"type": "original-states"}})
    assert await _findings(hass) == {}


async def test_a_hidden_entity_written_with_capitals_is_not_named(home: HomeAssistant):
    hass = home
    await async_save_lovelace_config(hass, None, {"views": [{"cards": [{"type": "tile", "entity": "input_boolean.PORCH"}]}]})
    assert await _findings(hass, frozenset({"input_boolean.porch"})) == {}
    assert "references_wrong_case" in await _findings(hass)


def test_a_navigation_path_is_judged_only_inside_a_known_dashboard():
    views = {"lovelace": {"0", "home"}}
    assert dashboard_checks.view_known("/lovelace/home", views) is True
    assert dashboard_checks.view_known("/lovelace/0#top", views) is True
    assert dashboard_checks.view_known("/lovelace/garden?x=1", views) is False
    assert dashboard_checks.view_known("/lovelace", views) is None
    assert dashboard_checks.view_known("/energy/overview", views) is None
    assert dashboard_checks.view_known("garden", views) is None
    assert dashboard_checks.view_known("/lovelace/{{ view }}", views) is None


async def test_an_mdi_icon_the_installed_frontend_does_not_draw(home: HomeAssistant):
    """The list comes from the installed frontend package; another prefix, a template, the frontend's
    own logos and a name with a second colon are never reported."""
    hass = home
    await async_save_lovelace_config(hass, None, {"views": [{"icon": "mdi:home", "cards": [
        {"type": "tile", "entity": "input_boolean.porch", "icon": "mdi:lightbulb-gone-for-good"},
        {"type": "button", "icon": "mdi:lightbulb:old"},
        {"type": "button", "icon": "phu:kitchen-hood"},
        {"type": "button", "icon": "mdi:home-assistant"},
        {"type": "button", "icon": "mdi:{{ x }}"},
        {"type": "custom:button-card", "icon": "mdi:not-read-in-a-custom-card"}]}]})
    found = await _findings(hass)
    assert sorted(found) == ["icon_missing"]
    assert found["icon_missing"].evidence["refs"] == [
        {"path": "views[0].cards[0].icon", "kind": "icon", "id": "mdi:lightbulb-gone-for-good"}]


async def test_a_yaml_mode_dashboard_names_its_file_and_offers_no_dashboard_patch(hass: HomeAssistant, tmp_path,
                                                                                hass_admin_user):
    """A dashboard configuration.yaml adds in YAML mode is checked like a stored one; patch_dashboard writes only
    stored dashboards, so its findings are a hand edit of its file."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "garden-dash.yaml").write_text(
        "views:\n  - path: garden\n    cards:\n      - type: area\n        area: old_porch\n"
        "      - type: entities\n        entities: [light.gone_lamp]\n", encoding="utf-8")
    # Set up first: another component setting lovelace up as a dependency would take it without these dashboards.
    assert await async_setup_component(hass, "lovelace", {"lovelace": {"dashboards": {"garden-dash": {
        "mode": "yaml", "filename": "garden-dash.yaml", "title": "Garden", "show_in_sidebar": False}}}})
    assert await async_setup_component(hass, "homeassistant", {})
    await hass.async_block_till_done()
    # Read like a stored dashboard, though the list command names only stored ones.
    read, skipped = await _relationship_dashboards(hass)
    assert [(url_path, title) for url_path, title, _config in read] == [("garden-dash", "Garden")] and skipped == []
    found = await _findings(hass)
    spot = found["references_missing_ids"]
    assert (spot.fix, spot.manual, spot.evidence["file"]) == (None, "yaml_edit", "garden-dash.yaml")
