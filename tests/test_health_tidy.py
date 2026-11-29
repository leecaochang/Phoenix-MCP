"""Tidy-ups: devices with no area and sensors with a unit but no device class, each with a confined fix.

A device is a finding when it belongs to a room but has none: service devices, disabled ones and
those already placed stay quiet. A sensor is a finding only when its unit names a device class
clearly; "%" fits too many to guess. The fix may change exactly one thing, the device's area or the
sensor's device class to one its unit allows, and the grant's registry writes wait for an
administrator like every other fix.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import CAP_CONFIRM
from custom_components.phoenix_mcp.health import tidy
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import HEALTH_CAPS, HEALTH_TOOLS, health_call_refusal, matching_bindings
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.policy_engine import Permission


def test_only_units_that_name_a_class_clearly_suggest_one():
    classes = tidy.unit_classes()
    assert classes["W"] == ["power"] and classes["kWh"] == ["energy", "energy_storage"]
    for shared in ("%", "ppm", "L"):
        assert shared not in classes


def _ctx(hass: HomeAssistant, prohibited=frozenset()):
    covers: dict[str, Coverage] = {}
    skipped: set[str] = set()
    entities, devices = er.async_get(hass), dr.async_get(hass)

    def states():
        for state in hass.states.async_all():
            if state.entity_id not in prohibited:
                yield state

    return SimpleNamespace(
        hass=hass, key=object(), prohibited=prohibited, entities=entities, devices=devices,
        entry=entities.async_get, states=states, excluded_device=lambda device: device.name == "Excluded",
        area_name=lambda entity_id: None, device_name=lambda device: device.name_by_user or device.name,
        cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
        skip_excluded=lambda ident: skipped.add(ident) or setattr(covers.setdefault("_excluded", Coverage()), "excluded", len(skipped)),
    )


async def test_rooms_and_device_classes_are_found_only_where_they_help(hass: HomeAssistant):
    entry = MockConfigEntry(domain="garden_hub")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    kitchen = ar.async_get(hass).async_get_or_create("Kitchen")

    def device(name: str, **extra):
        return devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("garden_hub", name)}, name=name, **extra)

    def sensor(dev, key: str, state: str, unit: str | None = None, **extra):
        row = entities.async_get_or_create("sensor", "garden_hub", key, device_id=dev.id, config_entry=entry, **extra)
        hass.states.async_set(row.entity_id, state, {"unit_of_measurement": unit} if unit else {})
        return row.entity_id

    plug = device("Kitchen Kettle Plug")
    energy = sensor(plug, "kettle_energy", "1.5", "kWh")
    sensor(plug, "kettle_duty", "40", "%")
    sensor(plug, "kettle_power", "1200", "W", original_device_class="power")
    sensor(plug, "kettle_status", "idle", "W")
    sensor(plug, "kettle_rssi", "-60", "dBm", entity_category=er.EntityCategory.DIAGNOSTIC)
    weather = sensor(device("Weather Service", entry_type=DeviceEntryType.SERVICE), "weather", "3", "W")
    placed = device("Placed Plug")
    devices.async_update_device(placed.id, area_id=kitchen.id)
    sensor(placed, "placed_power", "5", "W", original_device_class="power")
    sensor(device("Excluded"), "excluded_power", "5", "W", original_device_class="power")
    locked = device("Pool Gate")
    secret = sensor(locked, "pool_power", "5", "W", original_device_class="power")

    ctx = _ctx(hass, prohibited=frozenset({secret}))
    with patch.object(tidy, "resolve_device_registry_access", return_value=Permission.READ):
        found = await tidy.tidy(ctx)
    rooms = [f for f in found if f.problem == "device_no_area"]
    assert [f.name for f in rooms] == ["Kitchen Kettle Plug"]
    assert rooms[0].evidence["area_hints"] == ["Kitchen"]
    # One clear suggestion travels with the fix, so a whole group can accept its suggestions at once.
    assert rooms[0].fix == {"kind": "device_area", "tool": "set_device", "target": plug.id, "suggested": kitchen.id}
    classes = [f for f in found if f.problem == "sensor_no_device_class"]
    # A service device belongs to no room, but its sensor still deserves a device class.
    assert sorted(f.object_id for f in classes) == sorted([energy, weather])
    kettle = next(f for f in classes if f.object_id == energy)
    assert kettle.fix["choices"] == ["energy", "energy_storage"] and kettle.params == {"unit": "kWh"}

    with patch.object(tidy, "resolve_device_registry_access", return_value=Permission.DENY):
        assert [f for f in await tidy.tidy(_ctx(hass)) if f.problem == "device_no_area"] == []


def test_a_tidy_fix_changes_exactly_what_its_finding_names():
    scope = HealthScope(bindings=(
        FixBinding("hf_room", "device_area", "set_device", "dev1"),
        FixBinding("hf_class", "entity_device_class", "set_entity", "sensor.kettle_energy", paths=("energy", "energy_storage")),
    ))
    ok_room = {"device_id": "dev1", "changes": {"area_id": "kitchen"}}
    assert health_call_refusal(scope, "set_device", ok_room) is None
    for refused in ({"device_id": "dev1", "changes": {"area_id": None}},
                    {"device_id": "dev1", "changes": {"area_id": "kitchen", "name": "Renamed"}},
                    {"device_id": "dev1", "changes": {"enabled": False}},
                    {"device_id": "dev2", "changes": {"area_id": "kitchen"}}):
        assert health_call_refusal(scope, "set_device", refused), refused
    assert health_call_refusal(scope, "set_entity", {"entity_id": "sensor.kettle_energy", "changes": {"device_class": "energy"}}) is None
    for refused in ({"entity_id": "sensor.kettle_energy", "changes": {"device_class": "power"}},
                    {"entity_id": "sensor.kettle_energy", "changes": {"device_class": "energy", "hidden": True}},
                    {"entity_ids": ["sensor.kettle_energy"], "changes": {"hidden": True}},
                    {"entity_id": "sensor.other", "changes": {"device_class": "energy"}}):
        assert health_call_refusal(scope, "set_entity", refused), refused
    assert matching_bindings(scope, "set_device", ok_room)[0].ref == "hf_room"
    assert health_call_refusal(scope, "delete_entity", {"entity_id": "sensor.kettle_energy"})


def test_registry_writes_wait_for_an_administrator_and_reach_only_the_bound_objects():
    assert HEALTH_CAPS["cap_registry_write"] == CAP_CONFIRM
    assert {"set_device", "set_entity"} <= HEALTH_TOOLS
    scope = build_scope([
        {"ref": "hf_room", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev1"}},
        {"ref": "hf_class", "fix": {"kind": "entity_device_class", "tool": "set_entity", "target": "sensor.kettle_energy",
                                    "choices": ["energy", "energy_storage"]}},
        {"ref": "hf_hidden", "agent_hidden": True, "fix": {"kind": "device_area", "tool": "set_device", "target": "dev9"}},
    ], frozenset(), object())
    assert scope.write_devices == frozenset({"dev1"}) and scope.write_entities == frozenset({"sensor.kettle_energy"})
    assert scope.bindings_for("set_entity", "sensor.kettle_energy")[0].paths == ("energy", "energy_storage")


def test_an_approved_fix_still_matches_with_the_keys_its_approval_added():
    """The approved executor rechecks with target bindings and MESA fingerprints attached."""
    scope = HealthScope(bindings=(
        FixBinding("hf_u", "update_install", "call_service", "update.hub"),
        FixBinding("hf_room", "device_area", "set_device", "dev1"),
    ))
    assert health_call_refusal(scope, "call_service", {
        "domain": "update", "service": "install", "entity_id": ["update.hub"],
        "_phoenix_approval_targets": {"entity_ids": ["update.hub"]}}) is None
    assert health_call_refusal(scope, "set_device", {
        "device_id": "dev1", "area_id": "kitchen", "_device_mesa_fingerprint": "f"}) is None
    assert health_call_refusal(scope, "set_device", {"device_id": "dev1", "area_id": "kitchen", "_health_findings": ["hf_room"]})


@pytest.mark.usefixtures("requires_child_devices")
async def test_a_child_device_takes_its_parent_s_room_and_kind(hass: HomeAssistant, caplog):
    """A child sits in its parent's area and is a service when its parent is, read without a deprecation."""
    entry = MockConfigEntry(domain="garden_hub")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    kitchen = ar.async_get(hass).async_get_or_create("Kitchen")

    def main(name: str, **extra):
        return devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("garden_hub", name)},
                                           name=name, **extra)

    def child(name: str, parent):
        part = devices.async_get_or_create_child(config_entry_id=entry.entry_id, identifiers={("garden_hub", name)},
                                                 name=name, parent_device_id=parent.id)
        row = entities.async_get_or_create("sensor", "garden_hub", name, device_id=part.id, config_entry=entry,
                                           original_device_class="power")
        hass.states.async_set(row.entity_id, "5", {"unit_of_measurement": "W"})
        return part

    placed = main("Placed Strip")
    devices.async_update_device(placed.id, area_id=kitchen.id)
    child("Placed Outlet", placed)
    child("Service Outlet", main("Weather Service", entry_type=DeviceEntryType.SERVICE))
    loose = child("Loose Outlet", main("Loose Strip"))

    with patch.object(tidy, "resolve_device_registry_access", return_value=Permission.READ):
        found = await tidy.tidy(_ctx(hass))

    assert [f.object_id for f in found if f.problem == "device_no_area"] == [loose.id]
    assert "entry_type" not in caplog.text and "deprecated" not in caplog.text
