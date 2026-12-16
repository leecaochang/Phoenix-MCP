"""Energy use the Energy dashboard does not show: devices it does not count, and always-on power.

Real Core: the recorder holds imported long-term statistics, the energy integration holds the
dashboard's settings, and the registries tie each sensor to its device.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.health import energy_checks
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, dt_util.utcnow())
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return ctx


def _sensor(hass: HomeAssistant, entry: MockConfigEntry, name: str, kind: str, unit: str, platform: str = "garden") -> str:
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(platform, name)},
                                                    name=name.replace("_", " ").title())
    entity = er.async_get(hass).async_get_or_create("sensor", platform, f"{name}_{kind}", device_id=device.id,
                                                    config_entry=entry, suggested_object_id=f"{name}_{kind}")
    state_class = "total_increasing" if kind == "energy" else "measurement"
    hass.states.async_set(entity.entity_id, "1", {"device_class": kind, "state_class": state_class,
                                                  "unit_of_measurement": unit})
    return entity.entity_id


def _import(hass: HomeAssistant, entity_id: str, unit: str, rows: list[dict]) -> None:
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics

    energy = unit.endswith("Wh")
    async_import_statistics(hass, {
        "mean_type": StatisticMeanType.NONE if energy else StatisticMeanType.ARITHMETIC, "has_sum": energy,
        "name": None, "source": "recorder", "statistic_id": entity_id, "unit_class": None, "unit_of_measurement": unit,
    }, rows)


def _meter_rows(per_day: float, days: int = 7) -> list[dict]:
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(days=days)
    return [{"start": start + timedelta(hours=hour), "sum": per_day / 24 * (hour + 1), "state": per_day / 24 * (hour + 1)}
            for hour in range(days * 24)]


def _power_rows(quiet: float, busy: float, days: int = 6) -> list[dict]:
    today = dt_util.start_of_local_day()
    rows = []
    for day in range(days, 0, -1):
        for hour in range(24):
            mean = quiet if hour == 4 else busy
            rows.append({"start": today - timedelta(days=day) + timedelta(hours=hour), "mean": mean, "min": mean, "max": mean})
    return rows


async def test_devices_the_energy_dashboard_does_not_count_ranked_by_use(recorder_mock, hass: HomeAssistant):
    assert await async_setup_component(hass, "energy", {})
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    counted = _sensor(hass, entry, "kettle", "energy", "kWh")
    _sensor(hass, entry, "kettle_extra", "energy", "kWh")
    dryer = _sensor(hass, entry, "dryer", "energy", "kWh")
    heater = _sensor(hass, entry, "pool_heater", "energy", "Wh")
    spare = _sensor(hass, entry, "spare_plug", "energy", "kWh")
    _sensor(hass, entry, "daily_total", "energy", "kWh", platform="utility_meter")
    _import(hass, dryer, "kWh", _meter_rows(2.0))
    _import(hass, heater, "Wh", _meter_rows(7000.0))
    _import(hass, spare, "kWh", _meter_rows(0.0))
    await async_wait_recording_done(hass)
    from homeassistant.components.energy.data import async_get_manager

    manager = await async_get_manager(hass)
    await manager.async_update({"device_consumption": [{"stat_consumption": counted}]})
    [finding] = await energy_checks.untracked_findings(_ctx(hass), dict(manager.data))
    assert (finding.problem, finding.section, finding.severity) == ("energy_devices_untracked", "statistics", "low")
    # Watt-hours become kilowatt-hours; a plug that used nothing and a utility meter are no gap.
    # A week of 7 kWh and 2 kWh a day; the extra kettle plug recorded nothing, so it is no gap.
    assert [(item["device"], item["kwh"]) for item in finding.evidence["devices"]] == [("Pool Heater", 49.0), ("Dryer", 14.0)]
    assert {item["entity"] for item in finding.evidence["devices"]} == {heater, dryer}
    # Each listed meter, and only those, may be added as an individual device.
    assert finding.fix == {"kind": "energy_add_device", "tool": "edit_energy_config", "target": "energy",
                           "choices": [heater, dryer]}


async def test_batteries_that_store_energy_for_the_home_are_told_apart(recorder_mock, hass: HomeAssistant):
    """A battery the Energy dashboard uses, or one that reports stored energy, runs down by design. A car
    reports stored energy too, and a thermostat only its own battery: both still get a warning."""
    from homeassistant.components.energy.data import async_get_manager

    from custom_components.phoenix_mcp.health import sections

    assert await async_setup_component(hass, "energy", {})
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    levels = {}
    for name in ("wall", "barn", "car", "thermostat", "loose"):
        levels[name] = _sensor(hass, entry, name, "battery", "%")
        registry.async_update_entity(levels[name], device_class="battery")
        hass.states.async_set(levels[name], "8", {"device_class": "battery", "unit_of_measurement": "%"})
    out = _sensor(hass, entry, "wall", "energy", "kWh")
    for name in ("barn", "car"):
        registry.async_update_entity(_sensor(hass, entry, name, "stored", "kWh"), device_class="energy_storage")
    car = registry.async_get(levels["car"])
    assert car is not None
    registry.async_get_or_create("device_tracker", "garden", "car", device_id=car.device_id, config_entry=entry)
    manager = await async_get_manager(hass)
    await manager.async_update({"energy_sources": [
        {"type": "battery", "stat_energy_from": out, "stat_energy_to": "sensor.other", "stat_soc": levels["loose"]}]})
    found = {f.object_id for f in await sections.batteries(_ctx(hass)) if f.section == "batteries"}
    assert found == {levels["car"], levels["thermostat"]}
    # Hidden by a guardrail, the same rule holds.
    hidden = {f.object_id for f in await sections.prohibited(_ctx(hass, frozenset(levels.values())))}
    assert hidden == {levels["car"], levels["thermostat"]}


async def test_a_home_without_the_energy_dashboard_is_not_asked_to_use_it(recorder_mock, hass: HomeAssistant):
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    _sensor(hass, entry, "dryer", "energy", "kWh")
    assert [f.problem for f in await energy_checks.energy_findings(_ctx(hass))] == []


async def test_always_on_power_is_the_quietest_hour_of_each_day(recorder_mock, hass: HomeAssistant):
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    fridge = _sensor(hass, entry, "fridge", "power", "W")
    rack = _sensor(hass, entry, "network_rack", "power", "kW")
    lamp = _sensor(hass, entry, "desk_lamp", "power", "W")
    short = _sensor(hass, entry, "new_plug", "power", "W")
    _import(hass, fridge, "W", _power_rows(quiet=40.0, busy=120.0))
    _import(hass, rack, "kW", _power_rows(quiet=0.08, busy=0.09))
    _import(hass, lamp, "W", _power_rows(quiet=0.4, busy=30.0))
    _import(hass, short, "W", _power_rows(quiet=50.0, busy=60.0, days=2))
    await async_wait_recording_done(hass)
    [finding] = await energy_checks.always_on_findings(_ctx(hass))
    # Kilowatts become watts; a lamp that goes off and a plug with too few days are not listed.
    assert [(item["device"], item["watts"]) for item in finding.evidence["always_on"]] == [
        ("Network Rack", 80.0), ("Fridge", 40.0)]
    assert (finding.problem, finding.params["count"]) == ("always_on_power", 2)


async def test_a_hidden_sensor_is_never_read(recorder_mock, hass: HomeAssistant):
    entry = MockConfigEntry(domain="garden")
    entry.add_to_hass(hass)
    fridge = _sensor(hass, entry, "fridge", "power", "W")
    _import(hass, fridge, "W", _power_rows(quiet=40.0, busy=120.0))
    await async_wait_recording_done(hass)
    assert await energy_checks.always_on_findings(_ctx(hass, frozenset({fridge}))) == []


def test_a_day_with_missing_hours_does_not_count():
    start = dt_util.start_of_local_day() - timedelta(days=3)
    rows = [{"start": start + timedelta(hours=hour), "mean": 10.0} for hour in range(10)]
    assert energy_checks.baseline(rows, 1.0) is None
