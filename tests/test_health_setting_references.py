"""Settings outside automations, scripts and dashboards that name things that are gone.

Real Core sets up each holder: alerts and legacy notify groups from YAML, areas in the area registry
and ``customize:`` in the core configuration. The check reads what Core holds, or the YAML as written.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.core_config import async_process_ha_core_config
from homeassistant.helpers import area_registry as ar
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import yaml

from custom_components.phoenix_mcp.health import setting_references
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    return ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, utcnow())


async def test_an_alert_watching_a_gone_entity_or_naming_a_gone_notifier(hass: HomeAssistant):
    alerts = {
        "freezer_door": {"name": "Freezer door", "entity_id": "binary_sensor.freezer_door_old", "state": "on",
                         "repeat": 30, "notifiers": ["phone", "old_tablet"]},
        "garage": {"name": "Garage", "entity_id": "input_boolean.garage", "repeat": 30, "notifiers": ["phone"]},
    }
    with open(os.path.join(hass.config.config_dir, "configuration.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump({"alert": alerts}, handle)
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"garage": {}}})
    assert await async_setup_component(hass, "notify", {})
    hass.services.async_register("notify", "phone", lambda call: None)
    assert await async_setup_component(hass, "alert", {"alert": alerts})
    await hass.async_block_till_done()
    [finding] = await setting_references.alert_findings(_ctx(hass))
    assert (finding.problem, finding.object_id, finding.severity) == ("alert_reference_missing", "alert.freezer_door", "medium")
    assert finding.evidence == {"missing_parts": [
        {"field": "entity_id", "value": "binary_sensor.freezer_door_old"},
        {"field": "notifiers[1]", "value": "notify.old_tablet"}]}
    # A watched entity a guardrail hides is never named, even when it looks gone.
    assert [f.evidence for f in await setting_references.alert_findings(
        _ctx(hass, frozenset({"binary_sensor.freezer_door_old"})))] == [
        {"missing_parts": [{"field": "notifiers[1]", "value": "notify.old_tablet"}]}]


async def test_a_legacy_notify_group_naming_a_gone_action(hass: HomeAssistant):
    assert await async_setup_component(hass, "group", {})
    hass.services.async_register("notify", "phone", lambda call: None)
    assert await async_setup_component(hass, "notify", {"notify": [
        {"platform": "group", "name": "family", "services": [{"action": "phone"}, {"action": "old_tablet"}]}]})
    await hass.async_block_till_done()
    assert hass.services.has_service("notify", "family")
    [finding] = await setting_references.notify_group_findings(_ctx(hass))
    assert (finding.problem, finding.object_id) == ("notify_group_member_missing", "notify.family")
    assert finding.evidence == {"missing_parts": [{"field": "services[1].action", "value": "notify.old_tablet"}]}


async def test_an_area_whose_climate_sensor_is_gone(hass: HomeAssistant):
    hass.states.async_set("sensor.kitchen_temperature", "21", {"device_class": "temperature"})
    hass.states.async_set("sensor.kitchen_humidity_old", "40", {"device_class": "humidity"})
    areas = ar.async_get(hass)
    kitchen = areas.async_create("Kitchen")
    areas.async_update(kitchen.id, temperature_entity_id="sensor.kitchen_temperature",
                       humidity_entity_id="sensor.kitchen_humidity_old")
    areas.async_create("Hall")
    # Core follows a rename but keeps the setting when the sensor is removed.
    hass.states.async_remove("sensor.kitchen_humidity_old")
    [finding] = await setting_references.area_sensor_findings(_ctx(hass))
    assert (finding.problem, finding.object_kind, finding.object_id) == ("area_sensor_missing", "area", kitchen.id)
    assert finding.evidence == {"missing_parts": [{"field": "humidity_entity_id", "value": "sensor.kitchen_humidity_old"}]}


async def test_customize_entries_for_gone_entities(hass: HomeAssistant):
    hass.states.async_set("light.porch", "on")
    await async_process_ha_core_config(hass, {"customize": {
        "light.porch": {"friendly_name": "Porch"}, "light.old_lamp": {"icon": "mdi:lamp"}},
        "customize_domain": {"switch": {"icon": "mdi:power"}}, "customize_glob": {"sensor.*_gone": {"hidden": True}}})
    [finding] = await setting_references.customize_findings(_ctx(hass))
    assert (finding.problem, finding.evidence) == (
        "customize_entity_missing", {"missing_parts": [{"field": "customize", "value": "light.old_lamp"}]})


async def test_helpers_written_in_yaml_whose_source_is_gone(hass: HomeAssistant):
    """Read as written, through the includes, for the platforms Core set up; a sound helper and a
    platform that never loaded give nothing."""
    config = {
        "sensor": [
            {"platform": "min_max", "name": "Upstairs temperature", "entity_ids": ["sensor.bedroom", "sensor.attic_old"]},
            {"platform": "derivative", "name": "Rain rate", "source": "sensor.rain_total"},
            {"platform": "statistics", "name": "Never loaded", "entity_id": "sensor.gone_too"},
        ],
        "binary_sensor": [{"platform": "trend", "sensors": {"rising": {"entity_id": "sensor.pressure_old"}}}],
        "light": [{"platform": "group", "name": "Hall lights", "unique_id": "hall_lights",
                   "entities": ["light.hall_1", "light.hall_2_old"]}],
        "utility_meter": {"daily_water": {"source": "sensor.water_meter_old", "cycle": "daily"}},
    }
    with open(os.path.join(hass.config.config_dir, "configuration.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump(config, handle)
    for entity_id in ("sensor.bedroom", "sensor.rain_total", "light.hall_1"):
        hass.states.async_set(entity_id, "1")
    hass.states.async_set("sensor.daily_water", "3")
    hass.config.components.update({"min_max.sensor", "derivative.sensor", "trend.binary_sensor", "group.light",
                                   "utility_meter"})
    found = {f.name: f for f in await setting_references.helper_findings(_ctx(hass))}
    assert sorted(found) == ["Hall lights", "Upstairs temperature", "daily water", "rising"]
    assert found["Upstairs temperature"].evidence == {"missing_parts": [{"field": "entity_ids[1]", "value": "sensor.attic_old"}]}
    assert found["rising"].evidence == {"missing_parts": [
        {"field": "sensors.rising.entity_id", "value": "sensor.pressure_old"}]}
    assert found["Hall lights"].evidence == {"missing_parts": [{"field": "entities[1]", "value": "light.hall_2_old"}]}
    # A helper whose entity is found is the entity; a hidden one is kept from the agent.
    assert (found["daily water"].object_kind, found["daily water"].object_id) == ("entity", "sensor.daily_water")
    hidden = {f.name: f for f in await setting_references.helper_findings(_ctx(hass, frozenset({"sensor.daily_water"})))}
    assert hidden["daily water"].agent_hidden is True
    assert found["Upstairs temperature"].severity == "medium" and found["Upstairs temperature"].manual == "yaml_edit"


async def test_icons_set_on_entities_areas_and_labels_that_the_frontend_does_not_draw(hass: HomeAssistant):
    from homeassistant.helpers import entity_registry as er, label_registry as lr

    assert await async_setup_component(hass, "frontend", {})
    entities = er.async_get(hass)
    entry = entities.async_get_or_create("light", "garden", "porch")
    entities.async_update_entity(entry.entity_id, icon="mdi:lamp-gone")
    hidden = entities.async_get_or_create("light", "garden", "safe")
    entities.async_update_entity(hidden.entity_id, icon="mdi:also-gone")
    kitchen = ar.async_get(hass).async_create("Kitchen", icon="mdi:stove")
    lr.async_get(hass).async_create("Seasonal", icon="mdi:pumpkin-gone")
    entity, places = await setting_references.icon_findings(_ctx(hass, frozenset({hidden.entity_id})))
    # An entity's icon is its own finding with a fix the registry makes; the rest are changed in Home Assistant.
    assert (entity.problem, entity.object_id, entity.evidence) == (
        "icon_missing", entry.entity_id, {"missing_parts": [{"field": "icon", "value": "mdi:lamp-gone"}]})
    assert entity.fix == {"kind": "entity_icon", "tool": "set_entity", "target": entry.entity_id}
    assert (places.object_id, places.manual, places.evidence) == ("icons", "open_in_ha", {"missing_parts": [
        {"field": "label:seasonal", "value": "mdi:pumpkin-gone"}]})
    assert kitchen.icon == "mdi:stove"
