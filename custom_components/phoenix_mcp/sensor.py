"""Sensor platform for Phoenix MCP per-access-key telemetry."""

from __future__ import annotations

import logging
import math
from collections.abc import Iterable
from datetime import datetime
from typing import TYPE_CHECKING, Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory, UnitOfTime
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import slugify
from homeassistant.util.dt import utcnow
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import device_registry as dr

from .const import DOMAIN
from .access_key_store import access_key_name_slug
from .policy_engine import devices_by_identifier

if TYPE_CHECKING:
    from .data import PhoenixData
    from .access_key_store import AccessKeyRecord

PARALLEL_UPDATES = 0
_LOGGER = logging.getLogger(__name__)

_SENSOR_TYPES = (
    "status",
    "request_count",
    "denied_count",
    "rate_limit_hits",
    "last_access",
    "expires_in",
)


def _unique_id(access_key_id: str, sensor_type: str) -> str:
    """Key sensor identity on the access key UUID so renames preserve entity IDs."""
    return f"phoenix_mcp_{access_key_id}_{sensor_type}"


def _device_name(access_key_name: str) -> str:
    """The device's display name. Sensors inherit it via has_entity_name."""
    return f"Phoenix MCP Access key: {access_key_name}"


def _deleted_entity_store(entity_reg: er.EntityRegistry) -> Any | None:
    """Core's mapping of deleted entities, or None before the registry loads or if Core moves it."""
    store = getattr(entity_reg, "deleted_entities", None)
    return store if isinstance(store, dict) else None


def _deleted_device_store(device_reg: dr.DeviceRegistry) -> Any | None:
    """Core's store of deleted devices, or None when this release keeps it elsewhere."""
    # No public API drops a deleted record. Core names the store deleted_devices up to 2026.10
    # and _deleted_devices from 2026.11; tests/test_core_behavior_copies.py checks both.
    for name in ("_deleted_devices", "deleted_devices"):
        store = getattr(device_reg, name, None)
        if store is not None and callable(getattr(store, "pop", None)) and callable(getattr(store, "values", None)):
            return store
    return None


@callback
def _forget_deleted_records(hass: HomeAssistant, unique_ids: Iterable[str], device_ids: Iterable[str]) -> int:
    """Drop the deleted registry records Core keeps for removed key sensors and devices.

    Core keeps a deleted record for as long as its config entry exists, so every removed key would
    leave seven records behind for good. A key's sensors never come back. Returns how many went.
    """
    entity_reg, device_reg = er.async_get(hass), dr.async_get(hass)
    deleted = _deleted_entity_store(entity_reg)
    entities = 0 if deleted is None else sum(deleted.pop(("sensor", DOMAIN, uid), None) is not None for uid in unique_ids)
    store = _deleted_device_store(device_reg)
    devices = 0 if store is None else sum(store.pop(device_id, None) is not None for device_id in device_ids)
    if entities:
        entity_reg.async_schedule_save()
    if devices:
        device_reg.async_schedule_save()
    return entities + devices


@callback
def _forget_deleted_key_records(hass: HomeAssistant, active_key_ids: set[str]) -> int:
    """Drop the deleted records of every key sensor and key device whose key no longer exists."""
    keep = {_unique_id(key_id, sensor_type) for key_id in active_key_ids for sensor_type in _SENSOR_TYPES}
    deleted = _deleted_entity_store(er.async_get(hass)) or {}
    unique_ids = [uid for domain, platform, uid in deleted
                  if domain == "sensor" and platform == DOMAIN and uid not in keep]
    store = _deleted_device_store(dr.async_get(hass))
    device_ids = [] if store is None else [
        device.id for device in store.values()
        if device.identifiers and all(ident[0] == DOMAIN for ident in device.identifiers)
        and not any(ident[1] in active_key_ids for ident in device.identifiers)]
    forgotten = _forget_deleted_records(hass, unique_ids, device_ids)
    if forgotten:
        _LOGGER.info("Dropped %d deleted registry records of removed access keys", forgotten)
    return forgotten


def _make_sensors(
    access_key: AccessKeyRecord,
    data: PhoenixData,
) -> list[PhoenixAccessKeySensor]:
    """Create the full set of sensor entities for one access key."""
    return [PhoenixAccessKeySensor(access_key, sensor_type, data) for sensor_type in _SENSOR_TYPES]


class PhoenixAccessKeySensor(SensorEntity):
    """HA sensor entity representing one telemetry dimension for a Phoenix MCP access key.

    One sensor is created per entry in _SENSOR_TYPES per active access key. Sensors
    are removed immediately when an access key is revoked or archived.
    """

    _attr_should_poll = False
    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    _NUMERIC_TYPES = frozenset({"request_count", "denied_count", "rate_limit_hits", "expires_in"})
    _COUNT_TYPES = frozenset({"request_count", "denied_count", "rate_limit_hits"})

    def __init__(
        self,
        access_key: AccessKeyRecord,
        sensor_type: str,
        data: PhoenixData,
    ) -> None:
        self._access_key = access_key
        self._sensor_type = sensor_type
        self._data = data
        if sensor_type == "last_access":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif sensor_type == "status":
            self._attr_device_class = SensorDeviceClass.ENUM
            self._attr_options = ["active", "expired", "revoked"]
        self._attr_unique_id = _unique_id(access_key.id, sensor_type)
        # Suggest access-key IDs for new sensors; HA retains registered IDs by UUID.
        # Slugified as HA does, since a name may repeat or end with a separator and
        # HA refuses a suggested ID with a double or edge underscore.
        self.entity_id = f"sensor.{slugify(f'phoenix_mcp_access_key_{access_key.name}_{sensor_type}')}"
        # HA resolves the display name from translations/<lang>.json's entity
        # section; the English entries are the sensor type names in sentence case.
        self._attr_translation_key = sensor_type
        self._device_info = self._build_device_info()

    def _build_device_info(self) -> DeviceInfo:
        return DeviceInfo(
            identifiers={(DOMAIN, self._access_key.id)},
            name=_device_name(self._access_key.name),
            manufacturer="Phoenix MCP",
            model="Access key telemetry",
        )

    @callback
    def async_follow_access_key_update(self, access_key: AccessKeyRecord) -> None:
        """Point this sensor at the key's current record in place, keeping entity identity."""
        self._access_key = access_key
        self._device_info = self._build_device_info()
        if self.hass is not None:
            self.async_write_ha_state()

    @property
    def state_class(self) -> SensorStateClass | None:
        if self._sensor_type in self._COUNT_TYPES:
            # Counters are monotonically increasing totals; TOTAL_INCREASING is the
            # correct state class for HA statistics semantics (not MEASUREMENT).
            return SensorStateClass.TOTAL_INCREASING
        if self._sensor_type == "expires_in":
            return SensorStateClass.MEASUREMENT
        return None

    @property
    def native_unit_of_measurement(self) -> str | None:
        # Unconditional: expires_in is always days. An access key with no expiry
        # reports None, which HA shows as unknown with the unit intact.
        if self._sensor_type == "expires_in":
            return UnitOfTime.DAYS
        return None

    @property
    def access_key_id(self) -> str:
        return self._access_key.id

    @property
    def device_info(self) -> DeviceInfo:
        return self._device_info

    @property
    def native_value(self) -> str | int | datetime | None:
        access_key = self._access_key
        sensor_type = self._sensor_type

        if sensor_type == "status":
            if access_key.revoked:
                return "revoked"
            if access_key.is_expired():
                return "expired"
            return "active"

        if sensor_type == "request_count":
            return self._data.access_key_counters.get(access_key.id, {}).get("request_count", 0)

        if sensor_type == "denied_count":
            return self._data.access_key_counters.get(access_key.id, {}).get("denied_count", 0)

        if sensor_type == "rate_limit_hits":
            return self._data.access_key_counters.get(access_key.id, {}).get("rate_limit_hits", 0)

        if sensor_type == "last_access":
            if access_key.last_used_at is None:
                return None
            return access_key.last_used_at.replace(second=0, microsecond=0)

        if sensor_type == "expires_in":
            # None, not a sentence, when the access key has no expiry. A string would
            # make one sensor alternate between a number with a unit and
            # untranslated prose, breaking its history and statistics and any
            # template comparing the value. None renders as HA's own "unknown" in
            # the viewer's language.
            if access_key.expires_at is None:
                return None
            delta = access_key.expires_at - utcnow()
            return max(0, math.ceil(delta.total_seconds() / 86400))

        return None


@callback
def _async_migrate_unique_ids(hass: HomeAssistant, access_keys: list[AccessKeyRecord]) -> None:
    """Move name-based sensor unique IDs to access-key-ID-based ones, keeping entity IDs."""

    registry = er.async_get(hass)
    for access_key in access_keys:
        for sensor_type in _SENSOR_TYPES:
            legacy = f"phoenix_mcp_{access_key_name_slug(access_key.name)}_{sensor_type}"
            current = _unique_id(access_key.id, sensor_type)
            try:
                entity_id = registry.async_get_entity_id("sensor", DOMAIN, legacy)
                if entity_id is not None and registry.async_get_entity_id("sensor", DOMAIN, current) is None:
                    registry.async_update_entity(entity_id, new_unique_id=current)
            except Exception:  # Independent telemetry rows must still initialize.
                _LOGGER.warning("Phoenix MCP: sensor identity migration failed for %s", sensor_type)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Initialize the sensor platform and create sensors for all existing access keys."""
    data: PhoenixData = hass.data[DOMAIN]
    data.async_add_entities_cb = async_add_entities

    access_keys = data.store.list_access_keys()
    _async_migrate_unique_ids(hass, access_keys)
    _forget_deleted_key_records(hass, {access_key.id for access_key in access_keys})

    sensors: list[PhoenixAccessKeySensor] = []
    for access_key in access_keys:
        slug = access_key_name_slug(access_key.name)
        access_key_sensors = _make_sensors(access_key, data)
        data.platform_entities[slug] = access_key_sensors
        data.access_key_id_sensors[access_key.id] = access_key_sensors
        sensors.extend(access_key_sensors)

    if sensors:
        async_add_entities(sensors)


async def async_rename_access_key_sensors(
    hass: HomeAssistant,
    old_name: str,
    access_key: AccessKeyRecord,
) -> None:
    """Follow an access key rename without touching entity identity.

    Only the device's display name and each sensor's record change, so entity_ids survive.
    """

    # Unloaded, the sensors went with the platform, and only the device's name changes.
    data: PhoenixData | None = hass.data.get(DOMAIN)
    if data is not None:
        # platform_entities stays keyed by name slug because that is the key the
        # revoke/archive path is given. Re-key it so a later removal still finds the
        # list; nothing about the entities themselves moves.
        sensors = data.platform_entities.pop(access_key_name_slug(old_name), None)
        if sensors is None:
            sensors = data.access_key_id_sensors.get(access_key.id, [])
        if sensors:
            data.platform_entities[access_key_name_slug(access_key.name)] = sensors
            data.access_key_id_sensors[access_key.id] = sensors
            for sensor in sensors:
                sensor.async_follow_access_key_update(access_key)

    device_registry = dr.async_get(hass)
    devices = devices_by_identifier(device_registry, (DOMAIN, access_key.id))
    if devices:
        device_registry.async_update_device(devices[0].id, name=_device_name(access_key.name))


async def async_create_access_key_sensors(
    hass: HomeAssistant,
    entry: ConfigEntry,
    access_key: AccessKeyRecord,
) -> None:
    """Create and register sensor entities for a newly created access key."""
    data: PhoenixData | None = hass.data.get(DOMAIN)
    if data is None or data.async_add_entities_cb is None:
        return
    slug = access_key_name_slug(access_key.name)
    access_key_sensors = _make_sensors(access_key, data)
    data.platform_entities[slug] = access_key_sensors
    data.access_key_id_sensors[access_key.id] = access_key_sensors
    data.async_add_entities_cb(access_key_sensors)


async def async_remove_access_key_sensors(
    hass: HomeAssistant,
    access_key_slug: str,
) -> None:
    """Remove an access key's sensor entities, registries, and Recorder statistics.

    Removing from the entity registry prevents 'unavailable' ghost entries after
    the access key is gone. The associated device is also removed from the device registry.
    """
    # Local: not part of the recorded Home Assistant import floor.
    from homeassistant.helpers.recorder import DATA_INSTANCE
    from homeassistant.helpers.recorder import get_instance
    data: PhoenixData | None = hass.data.get(DOMAIN)
    if data is None:  # unloaded: the sensors went with the platform
        return
    sensors = data.platform_entities.pop(access_key_slug, [])
    if sensors:
        data.access_key_id_sensors.pop(sensors[0].access_key_id, None)
    entity_reg = er.async_get(hass)
    device_reg = dr.async_get(hass)

    # Capture registered IDs before removal, including operator-renamed entities.
    # Statistics are keyed by entity_id, not the access key name or sensor unique_id.
    device_id = None
    statistic_ids = []
    for sensor in sensors:
        if sensor.unique_id:
            entity_id = entity_reg.async_get_entity_id("sensor", DOMAIN, sensor.unique_id)
            if entity_id:
                statistic_ids.append(entity_id)
                entry = entity_reg.async_get(entity_id)
                if entry and device_id is None:
                    device_id = entry.device_id

    for sensor in sensors:
        await sensor.async_remove()
        if sensor.unique_id:
            entity_id = entity_reg.async_get_entity_id("sensor", DOMAIN, sensor.unique_id)
            if entity_id:
                entity_reg.async_remove(entity_id)
    if device_id:
        device_reg.async_remove_device(device_id)
    _forget_deleted_records(hass, [sensor.unique_id for sensor in sensors if sensor.unique_id],
                            [device_id] if device_id else [])

    if statistic_ids and DATA_INSTANCE in hass.data:
        # Recorder owns the queued database work after the entities stop writing.
        # Include all sensors: expires_in can also have measurement statistics.
        get_instance(hass).async_clear_statistics(statistic_ids)
