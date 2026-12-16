"""Energy use the Energy dashboard does not show: part of the ``statistics`` section.

Two findings, both read from Home Assistant's own long-term statistics:

- Devices that measure their energy use but that the Energy dashboard does not count, ranked by how
  much they used over the last week. Only judged once the dashboard is in use, since a home that does
  not use it needs no reminder, and a device one of whose sensors the dashboard already counts is left
  out. Sensors that add up or reshape another sensor (utility meters, groups) are not devices of their own.
- Always-on power: what each device draws even at its quietest hour, as the middle of its lowest hourly
  averages over the last full days. Some devices must stay on; the finding lists the largest so the
  administrator can tell standby from need.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import statistics as stats
from typing import Any, Literal

from homeassistant.util import dt as dt_util

from ..component_guard import ComponentNotLoaded, imported_module
from ..const import HEALTH_ALWAYS_ON_DEVICE_WATTS, HEALTH_ENERGY_DAYS
from .context import ScanContext
from .findings import Finding
from .reference_checks import _energy_references

SECTION = "statistics"
UNTRACKED = "energy_devices_untracked"
ALWAYS_ON = "always_on_power"
MAX_LISTED = 15
# Candidates read per scan: each costs one statistics query.
MAX_CANDIDATES = 60
# Platforms whose sensor adds up, splits or reshapes another sensor rather than measuring a device.
_DERIVED_PLATFORMS = frozenset({"utility_meter", "group", "min_max", "statistics", "derivative", "filter",
                                "integration", "template", "energy", "powercalc"})
_ENERGY_UNITS = {"Wh": 0.001, "kWh": 1.0, "MWh": 1000.0}
_POWER_UNITS = {"W": 1.0, "kW": 1000.0}
# A day counts toward always-on power only with nearly every hour recorded.
_MIN_HOURS = 20
_MIN_DAYS = 3


async def _energy_preferences(ctx: ScanContext) -> dict[str, Any] | None:
    hass = ctx.hass
    if "energy" not in hass.config.components:
        return None
    try:
        async_get_manager = imported_module("homeassistant.components.energy.data").async_get_manager
    except ComponentNotLoaded:
        return None
    manager = await async_get_manager(hass)
    return dict(manager.data) if manager.data else None


async def home_battery_devices(ctx: ScanContext) -> tuple[set[str], set[str]]:
    """(devices, entities) of the batteries that store energy for the home, which run down by design.

    Those the Energy dashboard uses as a battery source, and any device that reports both a battery level
    and stored energy. A car reports both too, but its battery is worth a warning: it is told apart by
    its device tracker.
    """
    registry = ctx.entities.entities
    sources = ((await _energy_preferences(ctx)) or {}).get("energy_sources") or []
    entities = {ident for source in sources if isinstance(source, dict) and source.get("type") == "battery"
                for ident in _named_entities(source)}
    devices = {entry.device_id for ident in entities if (entry := ctx.entry(ident)) is not None and entry.device_id}
    stored = {entry.device_id for entry in registry.values()
              if entry.device_id and (entry.device_class or entry.original_device_class) == "energy_storage"}
    for device_id in stored - devices:
        if not any(entry.domain == "device_tracker" for entry in registry.get_entries_for_device_id(device_id)):
            devices.add(device_id)
    return devices, entities


def _named_entities(source: Any) -> set[str]:
    """Every statistic and entity one Energy source names, its nested power settings included."""
    if not isinstance(source, dict):
        return set()
    found = {value for key, value in source.items() if key.startswith(("stat_", "entity_")) and isinstance(value, str)}
    return found.union(*(_named_entities(value) for value in source.values()))


def _measured(ctx: ScanContext, device_class: str, units: dict[str, float],
              state_classes: frozenset[str]) -> dict[str, list[tuple[str, float]]]:
    """Each device's own sensors of a kind, with the factor to the base unit, by device id."""
    found: dict[str, list[tuple[str, float]]] = {}
    for state in ctx.states("sensor"):
        attributes = state.attributes
        if attributes.get("device_class") != device_class or attributes.get("state_class") not in state_classes:
            continue
        factor = units.get(str(attributes.get("unit_of_measurement")))
        entry = ctx.entry(state.entity_id)
        if factor is None or entry is None or entry.device_id is None or entry.platform in _DERIVED_PLATFORMS:
            continue
        if ctx.excluded_entity(state.entity_id) or not ctx.readable(state.entity_id):
            continue
        found.setdefault(entry.device_id, []).append((state.entity_id, factor))
    return found


async def _read(ctx: ScanContext, statistic_ids: set[str], start: datetime, end: datetime,
                period: Literal["day", "hour"], types: set[Literal["change", "last_reset", "max", "mean", "min", "state", "sum"]]) -> dict[str, list[dict[str, Any]]]:
    hass = ctx.hass
    if not statistic_ids or "recorder" not in hass.config.components:
        return {}
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder import statistics as recorder_stats

    def read() -> dict[str, list[dict[str, Any]]]:
        rows = recorder_stats.statistics_during_period(hass, start, end, statistic_ids, period, None, types)
        return {key: [dict(row) for row in value] for key, value in rows.items()}

    return await get_instance(hass).async_add_executor_job(read)


def _device_name(ctx: ScanContext, device_id: str) -> str:
    device = ctx.devices.async_get(device_id)
    return ctx.device_name(device) if device is not None else device_id


async def untracked_findings(ctx: ScanContext, preferences: dict[str, Any]) -> list[Finding]:
    """Devices with an energy meter of their own that the Energy dashboard does not count."""
    counted = {ident for _path, kind, ident in _energy_references(preferences, "") if kind == "statistic"}
    counted_devices = {entry.device_id for ident in counted if (entry := ctx.entry(ident)) is not None and entry.device_id}
    meters = {device_id: sensors for device_id, sensors in _measured(
        ctx, "energy", _ENERGY_UNITS, frozenset({"total", "total_increasing"})).items()
        if device_id not in counted_devices
        and not ((device := ctx.devices.async_get(device_id)) is not None and ctx.excluded_device(device))}
    ctx.cover(SECTION).checked += len(meters)
    if not meters:
        return []
    chosen = sorted(meters)[:MAX_CANDIDATES]
    end = ctx.now
    rows = await _read(ctx, {entity_id for device_id in chosen for entity_id, _f in meters[device_id]},
                       end - timedelta(days=HEALTH_ENERGY_DAYS), end, "day", {"change"})
    listed: list[dict[str, Any]] = []
    for device_id in chosen:
        used = max((sum(row.get("change") or 0.0 for row in rows.get(entity_id, [])) * factor
                    for entity_id, factor in meters[device_id]), default=0.0)
        entity_id = meters[device_id][0][0]
        listed.append({"device": _device_name(ctx, device_id), "device_id": device_id, "entity": entity_id,
                       "kwh": round(used, 2)})
    # A meter that used nothing all week (a spare plug) is no gap in the dashboard.
    listed = sorted((item for item in listed if item["kwh"] > 0), key=lambda item: -item["kwh"])
    if not listed:
        return []
    shown = listed[:MAX_LISTED]
    # Added as individual devices, one listed meter per call; a solar or battery meter is a source,
    # which the administrator sets in the energy settings.
    return [Finding(SECTION, UNTRACKED, "low", "system", "energy_devices", "Energy dashboard",
                    params={"count": len(listed), "days": HEALTH_ENERGY_DAYS}, evidence={"devices": shown},
                    fix={"kind": "energy_add_device", "tool": "edit_energy_config", "target": "energy",
                         "choices": [item["entity"] for item in shown]})]


def baseline(rows: list[dict[str, Any]], factor: float) -> float | None:
    """The middle of a sensor's lowest hourly average per local day, in watts, or None with too few
    complete days to tell."""
    by_day: dict[Any, list[float]] = {}
    for row in rows:
        start, mean = row.get("start"), row.get("mean")
        if mean is None or start is None:
            continue
        when = dt_util.utc_from_timestamp(start) if isinstance(start, (int, float)) else start
        by_day.setdefault(dt_util.as_local(when).date(), []).append(float(mean) * factor)
    lows = [min(values) for values in by_day.values() if len(values) >= _MIN_HOURS]
    return stats.median(lows) if len(lows) >= _MIN_DAYS else None


async def always_on_findings(ctx: ScanContext) -> list[Finding]:
    """Devices that never draw less than a few watts, largest first, in one finding."""
    sensors = _measured(ctx, "power", _POWER_UNITS, frozenset({"measurement"}))
    chosen = sorted(sensors)[:MAX_CANDIDATES]
    if not chosen:
        return []
    today = dt_util.start_of_local_day(dt_util.as_local(ctx.now))
    rows = await _read(ctx, {entity_id for device_id in chosen for entity_id, _f in sensors[device_id]},
                       today - timedelta(days=HEALTH_ENERGY_DAYS), today, "hour", {"mean"})
    listed: list[dict[str, Any]] = []
    for device_id in chosen:
        ctx.cover(SECTION).checked += 1
        watts = [found for entity_id, factor in sensors[device_id]
                 if (found := baseline(rows.get(entity_id, []), factor)) is not None]
        if watts and max(watts) >= HEALTH_ALWAYS_ON_DEVICE_WATTS:
            listed.append({"device": _device_name(ctx, device_id), "device_id": device_id,
                           "entity": sensors[device_id][0][0], "watts": round(max(watts), 1)})
    if not listed:
        return []
    listed.sort(key=lambda item: -item["watts"])
    return [Finding(SECTION, ALWAYS_ON, "low", "system", "always_on_power", "Always-on power",
                    params={"count": len(listed), "days": HEALTH_ENERGY_DAYS},
                    evidence={"always_on": listed[:MAX_LISTED]}, manual="open_in_ha")]


async def energy_findings(ctx: ScanContext) -> list[Finding]:
    """Both energy findings; untracked devices only once the Energy dashboard is in use."""
    preferences = await _energy_preferences(ctx)
    findings = await untracked_findings(ctx, preferences) if preferences else []
    return findings + await always_on_findings(ctx)
