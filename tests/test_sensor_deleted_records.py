"""Removed access keys leave no deleted registry records behind.

Home Assistant keeps a deleted entity or device record for as long as its config entry exists, so
each removed key used to leave its six sensors and its device in the registry files for good; an
installation that made thousands of keys grew a 35 MB entity registry. Phoenix drops those records
when it removes a key's sensors, and once at setup for any left by earlier releases, touching only
records of keys that no longer exist.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.sensor import (
    _SENSOR_TYPES,
    _deleted_device_store,
    _forget_deleted_key_records,
    _unique_id,
    async_remove_access_key_sensors,
)


def _key_records(hass: HomeAssistant, entry: MockConfigEntry, key_id: str) -> tuple[str, list[str]]:
    """Register one key's device and sensors the way the platform does."""
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(DOMAIN, key_id)},
                                                    name=f"Phoenix MCP Access key: {key_id}")
    entity_ids = [er.async_get(hass).async_get_or_create(
        "sensor", DOMAIN, _unique_id(key_id, sensor_type), config_entry=entry, device_id=device.id).entity_id
        for sensor_type in _SENSOR_TYPES]
    return device.id, entity_ids


def _remove(hass: HomeAssistant, device_id: str, entity_ids: list[str]) -> None:
    for entity_id in entity_ids:
        er.async_get(hass).async_remove(entity_id)
    dr.async_get(hass).async_remove_device(device_id)


def _deleted(hass: HomeAssistant) -> tuple[set[str], set[str]]:
    store = _deleted_device_store(dr.async_get(hass))
    return ({uid for _domain, _platform, uid in er.async_get(hass).deleted_entities},
            {device.id for device in store.values()})


async def test_removing_a_keys_sensors_leaves_no_deleted_records(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device_id, entity_ids = _key_records(hass, entry, "gone-key")
    sensors = []
    for sensor_type in _SENSOR_TYPES:
        sensor = MagicMock()
        sensor.unique_id, sensor.access_key_id, sensor.async_remove = _unique_id("gone-key", sensor_type), "gone-key", AsyncMock()
        sensors.append(sensor)
    data = MagicMock()
    data.platform_entities = {"gone_key": sensors}
    data.access_key_id_sensors = {}
    hass.data[DOMAIN] = data

    await async_remove_access_key_sensors(hass, "gone_key")

    assert all(er.async_get(hass).async_get(entity_id) is None for entity_id in entity_ids)
    assert dr.async_get(hass).async_get(device_id) is None
    entities, devices = _deleted(hass)
    assert not entities & {_unique_id("gone-key", t) for t in _SENSOR_TYPES}
    assert device_id not in devices


async def test_setup_drops_records_of_removed_keys_only(hass: HomeAssistant):
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    other = MockConfigEntry(domain="other_integration")
    other.add_to_hass(hass)
    old_device, old_entities = _key_records(hass, entry, "old-key")
    kept_device, kept_entities = _key_records(hass, entry, "live-key")
    foreign_device = dr.async_get(hass).async_get_or_create(config_entry_id=other.entry_id, identifiers={("other_integration", "x")})
    foreign = er.async_get(hass).async_get_or_create("sensor", "other_integration", "x", config_entry=other,
                                                       device_id=foreign_device.id)
    _remove(hass, old_device, old_entities)
    # A live key's sensor the operator deleted by hand keeps its record, as Core keeps it.
    er.async_get(hass).async_remove(kept_entities[0])
    _remove(hass, foreign_device.id, [foreign.entity_id])
    entities, devices = _deleted(hass)
    assert {_unique_id("old-key", t) for t in _SENSOR_TYPES} <= entities and old_device in devices

    assert _forget_deleted_key_records(hass, {"live-key"}) == len(_SENSOR_TYPES) + 1

    entities, devices = _deleted(hass)
    assert not entities & {_unique_id("old-key", t) for t in _SENSOR_TYPES}
    assert old_device not in devices
    assert {_unique_id("live-key", _SENSOR_TYPES[0]), "x"} <= entities
    assert foreign_device.id in devices
    assert dr.async_get(hass).async_get(kept_device) is not None
    # Nothing left to drop: a second setup changes nothing.
    assert _forget_deleted_key_records(hass, {"live-key"}) == 0


async def test_platform_setup_runs_the_sweep(hass: HomeAssistant):
    from custom_components.phoenix_mcp.sensor import async_setup_entry

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    device_id, entity_ids = _key_records(hass, entry, "earlier-release-key")
    _remove(hass, device_id, entity_ids)
    data = MagicMock()
    data.store.list_access_keys.return_value = []
    data.platform_entities, data.access_key_id_sensors = {}, {}
    hass.data[DOMAIN] = data

    await async_setup_entry(hass, entry, MagicMock())

    entities, devices = _deleted(hass)
    assert not entities & {_unique_id("earlier-release-key", t) for t in _SENSOR_TYPES}
    assert device_id not in devices
