"""Broken references beyond missing entities, in a Health scan's references section.

Automations and scripts are read as written: missing devices, areas, floors and labels, split
device ids, actions Core has not registered, targets an action skips and unknown trigger ids. The
rest of the home: Assist pipelines, the Energy dashboard, dashboard resources and people.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, label_registry as lr
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry
import yaml

from custom_components.phoenix_mcp.health import reference_checks
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings
from custom_components.phoenix_mcp.ws_dispatch import LovelaceResources


def _write(hass: HomeAssistant, name: str, data) -> None:
    with open(os.path.join(hass.config.config_dir, name), "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, utcnow())
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return ctx


@pytest.fixture
async def home(hass: HomeAssistant) -> HomeAssistant:
    assert await async_setup_component(hass, "input_select", {"input_select": {
        "house_mode": {"options": ["Home", "Away"]}}})
    assert await async_setup_component(hass, "select", {})
    assert await async_setup_component(hass, "homeassistant", {})
    await hass.async_block_till_done()
    return hass


def test_ids_are_read_from_targets_triggers_and_steps_but_not_templates_or_variables():
    config = {"triggers": [{"trigger": "device", "device_id": "d1", "domain": "x", "type": "y"}],
              "actions": [{"action": "light.turn_on", "target": {"area_id": ["kitchen", "{{ area }}"], "label_id": "all"}},
                          {"variables": {"device_id": "nope"}},
                          {"action": "light.turn_on", "enabled": False, "target": {"floor_id": "attic"}}]}
    assert list(reference_checks.id_references(config)) == [
        ("config.triggers[0].device_id", "device", "d1"), ("config.actions[0].target.area_id[0]", "area", "kitchen")]


def test_trigger_ids_by_name_or_position():
    config = {"triggers": [{"trigger": "state", "entity_id": "x", "id": "arrived"}, {"trigger": "sun", "event": "sunset"}],
              "conditions": [{"condition": "trigger", "id": ["arrived", "1", "left"]}],
              "actions": [{"choose": [{"conditions": [{"condition": "trigger", "id": "gone"}], "sequence": []}]}]}
    assert reference_checks.unknown_trigger_ids(config) == [
        {"path": "config.conditions[0].id", "id": "left"},
        {"path": "config.actions[0].choose[0].conditions[0].id", "id": "gone"}]


async def test_an_automation_gets_one_finding_per_kind_of_break(home: HomeAssistant):
    hass = home
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("garden", "pump")})
    kitchen = ar.async_get(hass).async_create("Kitchen")
    seasonal = lr.async_get(hass).async_create("Seasonal")
    _write(hass, "automations.yaml", [{
        "id": "a1", "alias": "Morning",
        "triggers": [{"trigger": "state", "entity_id": "input_select.house_mode", "id": "mode"}],
        "conditions": [{"condition": "trigger", "id": "door"}],
        "actions": [
            {"action": "select.select_option", "target": {"entity_id": "input_select.house_mode"}, "data": {"option": "Away"}},
            {"action": "sprinkler.water_lawn"},
            {"action": "homeassistant.turn_on", "target": {"device_id": [device.id, "gone_device"],
                                                           "area_id": [kitchen.id, "old_porch"],
                                                           "label_id": [seasonal.label_id], "floor_id": "attic"}},
            {"action": "homeassistant.turn_on", "target": {"device_id": "composite_old"}}]}])
    hass.states.async_set("automation.morning", "on", {"id": "a1"})
    ctx = _ctx(hass)
    # The real registries; only the split map is planted, since Core makes split devices only in a migration.
    original = reference_checks._Registries.__init__

    def with_split(self, scan_ctx):
        original(self, scan_ctx)
        self.split["composite_old"] = [device.id]

    reference_checks._Registries.__init__ = with_split  # type: ignore[method-assign]
    try:
        found = {f.problem: f for f in await reference_checks.config_findings(ctx)}
    finally:
        reference_checks._Registries.__init__ = original  # type: ignore[method-assign]
    assert sorted(found) == ["action_unknown", "references_missing_ids", "references_split_device",
                             "target_wrong_domain", "trigger_id_unknown"]
    # In the file's order, which safe_dump sorts.
    assert found["references_missing_ids"].evidence["refs"] == [
        {"path": "config.actions[2].target.area_id[1]", "kind": "area", "id": "old_porch"},
        {"path": "config.actions[2].target.device_id[1]", "kind": "device", "id": "gone_device"},
        {"path": "config.actions[2].target.floor_id", "kind": "floor", "id": "attic"}]
    assert found["references_missing_ids"].severity == "high"
    assert found["action_unknown"].evidence["refs"] == [{"path": "config.actions[1].action", "action": "sprinkler.water_lawn"}]
    assert found["target_wrong_domain"].evidence["refs"] == [
        {"path": "config.actions[0].action", "action": "select.select_option", "entity": "input_select.house_mode"}]
    assert found["trigger_id_unknown"].evidence["refs"] == [{"path": "config.conditions[0].id", "id": "door"}]
    assert found["references_split_device"].evidence["refs"] == [
        {"path": "config.actions[3].target.device_id", "id": "composite_old", "devices": [device.id]}]
    assert found["references_split_device"].severity == "low"
    assert all(f.fix == {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"} for f in found.values())


async def test_an_entity_of_the_right_kind_that_lacks_the_feature_is_marked_unsupported(home: HomeAssistant):
    """A media player whose device cannot be turned on is offered no turn on: the domains match, but
    Home Assistant skips it, so the step does nothing to it. The mark tells that apart from a wrong domain."""
    assert await async_setup_component(home, "media_player", {"media_player": {"platform": "demo"}})
    await home.async_block_till_done()
    players = [state.entity_id for state in home.states.async_all("media_player")]
    assert "media_player.browse" in players and "media_player.living_room" in players
    _write(home, "automations.yaml", [{"id": "a1", "alias": "Evening", "triggers": [], "actions": [
        {"action": "media_player.turn_on", "target": {"entity_id": ["media_player.living_room", "media_player.browse"]}}]}])
    home.states.async_set("automation.evening", "on", {"id": "a1"})
    [finding] = await reference_checks.config_findings(_ctx(home))
    assert finding.problem == "target_wrong_domain" and finding.evidence["refs"] == [
        {"path": "config.actions[0].action", "action": "media_player.turn_on", "entity": "media_player.browse",
         "unsupported": True}]


async def test_an_action_of_an_integration_that_failed_is_left_to_the_integrations_section(home: HomeAssistant):
    MockConfigEntry(domain="garden").add_to_hass(home)
    _write(home, "automations.yaml", [{"id": "a1", "alias": "Morning", "triggers": [],
                                       "actions": [{"action": "garden.water_lawn"}]}])
    home.states.async_set("automation.morning", "on", {"id": "a1"})
    assert await reference_checks.config_findings(_ctx(home)) == []


async def test_a_pipeline_naming_a_gone_engine(hass: HomeAssistant):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    from homeassistant.components.assist_pipeline import async_create_default_pipeline, async_update_pipeline

    pipeline = await async_create_default_pipeline(hass, stt_engine_id=None, tts_engine_id=None, pipeline_name="Kitchen")
    await async_update_pipeline(hass, pipeline, tts_engine="tts.old_voice", tts_language="en", tts_voice=None,
                                stt_engine="stt.gone", stt_language="en", conversation_engine="conversation.home_assistant")
    hass.states.async_set("conversation.home_assistant", "unknown")
    [finding] = await reference_checks.pipeline_findings(_ctx(hass))
    assert (finding.problem, finding.object_kind, finding.name) == ("assist_pipeline_broken", "pipeline", "Kitchen")
    assert finding.evidence == {"missing_parts": [{"field": "stt_engine", "value": "stt.gone"},
                                                  {"field": "tts_engine", "value": "tts.old_voice"}]}


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


async def test_the_energy_dashboard_naming_gone_sensors_and_forecasts(recorder_mock, hass: HomeAssistant):
    assert await async_setup_component(hass, "energy", {})
    from homeassistant.components.energy.data import async_get_manager

    hass.states.async_set("sensor.grid_import", "1")
    manager = await async_get_manager(hass)
    await manager.async_update({"energy_sources": [
        {"type": "grid", "stat_energy_from": "sensor.grid_import", "stat_energy_to": "sensor.grid_export_old",
         "stat_cost": None, "stat_compensation": None, "entity_energy_price": None, "number_energy_price": None,
         "entity_energy_price_export": None, "number_energy_price_export": None, "cost_adjustment_day": 0},
        {"type": "solar", "stat_energy_from": "tibber:solar_total", "config_entry_solar_forecast": ["gone_entry"]}]})
    [finding] = await reference_checks.energy_findings(_ctx(hass))
    values = [part["value"] for part in finding.evidence["missing_parts"]]
    assert finding.problem == "energy_reference_missing" and values == ["sensor.grid_export_old", "gone_entry"]


async def test_resources_whose_file_is_gone_or_that_load_a_card_twice(hass: HomeAssistant, monkeypatch, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "www" / "community" / "button-card").mkdir(parents=True)
    (tmp_path / "www" / "community" / "button-card" / "button-card.js").write_text("x")
    (tmp_path / "www" / "button-card.js").write_text("x")
    items = [{"id": "r1", "url": "/hacsfiles/button-card/button-card.js?hacstag=1", "type": "module"},
             {"id": "r2", "url": "/local/button-card.js", "type": "module"},
             {"id": "r3", "url": "/local/old-card.js", "type": "module"},
             {"id": "r4", "url": "https://cdn.example/index.js", "type": "module"},
             {"id": "r5", "url": "/local/other/index.js?v=2", "type": "module"},
             {"id": "r6", "url": "/local/../secrets.yaml", "type": "module"},
             # The same address twice: a browser loads it once, so nothing breaks.
             {"id": "r7", "url": "https://cdn.example/twice-card.js", "type": "module"},
             {"id": "r8", "url": "https://cdn.example/twice-card.js", "type": "module"}]

    async def resources(_hass):
        return LovelaceResources("storage", items)

    monkeypatch.setattr(reference_checks, "async_lovelace_resources", resources)
    found = {(f.problem, f.name): f for f in await reference_checks.resource_findings(_ctx(hass))}
    assert sorted(found) == [("resource_duplicate", "button-card.js"), ("resource_missing", "/local/old-card.js"),
                             ("resource_missing", "/local/other/index.js?v=2")]
    assert found[("resource_duplicate", "button-card.js")].evidence["urls"] == [
        "/hacsfiles/button-card/button-card.js?hacstag=1", "/local/button-card.js"]
    assert all(f.manual == "remove_resource" for f in found.values())


async def test_a_person_following_a_gone_tracker(hass: HomeAssistant):
    hass.states.async_set("device_tracker.alex_phone", "home")
    hass.states.async_set("person.alex", "home", {"device_trackers": ["device_tracker.alex_phone", "device_tracker.alex_old_watch"],
                                                  "friendly_name": "Alex"})
    hass.states.async_set("person.sam", "home", {"device_trackers": [], "friendly_name": "Sam"})
    [finding] = await reference_checks.person_findings(_ctx(hass))
    assert (finding.problem, finding.object_id, finding.evidence) == (
        "person_tracker_missing", "person.alex", {"trackers": ["device_tracker.alex_old_watch"]})


async def test_an_event_trigger_waiting_for_a_split_device_or_a_gone_user(home: HomeAssistant, hass_admin_user):
    """Core warns that an event trigger filtering on a split device id can no longer fire, while the same
    id in a target still works; an event trigger waiting for a user that is gone never fires either."""
    hass = home
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("garden", "pump")})
    _write(hass, "automations.yaml", [{
        "id": "a1", "alias": "Doorbell",
        "triggers": [{"trigger": "event", "event_type": "zha_event", "event_data": {"device_id": "composite_old"},
                      "context": {"user_id": [hass_admin_user.id, "0" * 32]}},
                     {"trigger": "event", "event_type": "my_event", "event_data": {"device_id": "anything_a_script_fires"}},
                     {"trigger": "event", "event_type": "zha_event", "event_data": {"device_id": "{{ pump }}"}}],
        "actions": [{"event": "my_event", "event_data": {"device_id": "composite_old"}}]}])
    hass.states.async_set("automation.doorbell", "on", {"id": "a1"})
    original = reference_checks._Registries.__init__

    def with_split(self, scan_ctx):
        original(self, scan_ctx)
        self.split["composite_old"] = [device.id]

    reference_checks._Registries.__init__ = with_split  # type: ignore[method-assign]
    try:
        found = {f.problem: f for f in await reference_checks.config_findings(_ctx(hass))}
    finally:
        reference_checks._Registries.__init__ = original  # type: ignore[method-assign]
    assert sorted(found) == ["event_trigger_split_device", "references_missing_users"]
    assert found["event_trigger_split_device"].evidence["refs"] == [
        {"path": "config.triggers[0].event_data.device_id", "id": "composite_old", "devices": [device.id]}]
    assert found["event_trigger_split_device"].severity == "high"
    assert found["references_missing_users"].evidence["refs"] == [
        {"path": "config.triggers[0].context.user_id[1]", "kind": "user", "id": "0" * 32}]


async def test_template_helpers_and_yaml_template_entries_are_read_like_automations(home: HomeAssistant):
    hass = home
    kitchen = ar.async_get(hass).async_create("Kitchen")
    helper = MockConfigEntry(domain="template", title="Kitchen warmth", options={
        "template_type": "sensor", "name": "Kitchen warmth", "state": "{{ 21 }}", "device_id": "gone_device"})
    helper.add_to_hass(hass)
    _write(hass, "configuration.yaml", {"template": [
        {"triggers": [{"trigger": "state", "entity_id": "input_select.house_mode"}],
         "actions": [{"action": "sprinkler.water_lawn"},
                     {"action": "homeassistant.turn_on", "target": {"area_id": [kitchen.id, "old_porch"],
                                                                    "entity_id": ["light.old_porch", "{{ lamp }}"]}},
                     {"condition": "state", "entity_id": "sensor.old_door", "state": "on"},
                     {"action": "light.turn_on", "target": {"entity_id": "light.gone"}, "enabled": False}],
         "sensor": [{"name": "Mode changed", "state": "{{ now() }}"}]},
        {"sensor": [{"name": "Plain", "state": "{{ 1 }}"}]}]})
    hass.config.components.add("template")
    found = {(f.object_kind, f.problem): f for f in await reference_checks.config_findings(_ctx(hass))}
    assert sorted(found) == [("helper", "references_missing_ids"), ("template", "action_unknown"),
                             ("template", "references_broken"), ("template", "references_missing_ids")]
    assert found[("helper", "references_missing_ids")].evidence["refs"] == [
        {"path": "config.device_id", "kind": "device", "id": "gone_device"}]
    assert found[("template", "references_missing_ids")].evidence["refs"] == [
        {"path": "config.actions[1].target.area_id[1]", "kind": "area", "id": "old_porch"}]
    # Only an automation's problems rank high; a template has no editor fix.
    assert all(f.severity == "medium" and f.fix is None for f in found.values())
    assert found[("template", "action_unknown")].manual == "yaml_edit"
    # The entities of a YAML entry's triggers and actions are read too; a hidden one is not named.
    broken = found[("template", "references_broken")]
    assert (broken.evidence["missing_entities"], broken.manual) == (["light.old_porch", "sensor.old_door"], "yaml_edit")
    ctx = _ctx(hass)
    ctx.prohibited = frozenset({"light.old_porch"})
    [visible] = [f for f in await reference_checks.config_findings(ctx) if f.problem == "references_broken"]
    assert visible.evidence["missing_entities"] == ["sensor.old_door"]
    assert found[("helper", "references_missing_ids")].manual == "open_in_ha"


async def test_an_action_that_names_a_config_entry_that_is_gone(home: HomeAssistant):
    """Home Assistant's own description of an action says which of its fields hold a config entry."""
    hass = home
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    kept = MockConfigEntry(domain="garden")
    kept.add_to_hass(hass)
    reload = "homeassistant.reload_config_entry"
    _write(hass, "automations.yaml", [{
        "id": "a1", "alias": "Nightly reload", "triggers": [],
        "actions": [{"action": reload, "data": {"entry_id": kept.entry_id}},
                    {"if": [], "then": [{"action": reload, "data": {"entry_id": "01GONE"}}]},
                    {"action": reload, "enabled": False, "data": {"entry_id": "01OFF"}},
                    {"action": reload, "data": {"entry_id": "{{ entry }}"}},
                    {"action": "homeassistant.update_entity", "data": {"entity_id": "sensor.x", "entry_id": "01OTHER"}}]}])
    hass.states.async_set("automation.nightly_reload", "on", {"id": "a1"})
    [finding] = [f for f in await reference_checks.config_findings(_ctx(hass)) if f.problem == "references_missing_entries"]
    assert (finding.severity, finding.object_id) == ("high", "a1")
    assert finding.evidence["refs"] == [{"path": "config.actions[1].then[0].data.entry_id", "kind": "entry", "id": "01GONE"}]
