"""Impossible and stuck readings for the Health checkup.

Ranges are judged in a base unit through Home Assistant's converters, so the table is
checked against the installed Core: its device class names and the units it accepts.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

import pytest
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.components.sensor.const import DEVICE_CLASS_UNITS
from homeassistant.const import (
    UnitOfDensity,
    UnitOfRatio,
    CONCENTRATION_MILLIGRAMS_PER_CUBIC_METER,
    LIGHT_LUX,
    PERCENTAGE,
    UnitOfPressure,
    UnitOfTemperature,
)

from custom_components.phoenix_mcp.health.plausible import (
    PLAUSIBLE_RANGES,
    impossible_reading,
    stuck_reading,
)

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)
CELSIUS = UnitOfTemperature.CELSIUS
FAHRENHEIT = UnitOfTemperature.FAHRENHEIT
KELVIN = UnitOfTemperature.KELVIN


# The table against the installed Core


def test_every_device_class_in_the_table_is_a_sensor_device_class():
    known = {member.value for member in SensorDeviceClass}
    assert set(PLAUSIBLE_RANGES) <= known


def test_the_table_is_read_only():
    with pytest.raises(TypeError):
        PLAUSIBLE_RANGES["voltage"] = PLAUSIBLE_RANGES["battery"]  # type: ignore[index]


@pytest.mark.parametrize("device_class", sorted(PLAUSIBLE_RANGES))
def test_the_converters_accept_every_unit_the_table_relies_on(device_class):
    bounds = PLAUSIBLE_RANGES[device_class]
    assert bounds.base_unit in bounds.units
    assert bounds.low < bounds.high
    if bounds.converter is None:
        assert bounds.units == {bounds.base_unit}
        return
    assert bounds.units <= bounds.converter.VALID_UNITS
    for unit in bounds.units:
        assert math.isfinite(bounds.converter.convert(1.0, unit, bounds.base_unit))


@pytest.mark.parametrize("device_class", sorted(PLAUSIBLE_RANGES))
def test_every_unit_core_allows_for_the_class_is_judged(device_class):
    allowed = DEVICE_CLASS_UNITS[SensorDeviceClass(device_class)]
    assert allowed <= PLAUSIBLE_RANGES[device_class].units


# impossible_reading


@pytest.mark.parametrize(("value", "unit", "impossible"), [
    (21.5, CELSIUS, False),
    (300.0, CELSIUS, True),
    (572.0, FAHRENHEIT, True),
    (70.0, CELSIUS, False),
    (158.0, FAHRENHEIT, False),
    (70.1, CELSIUS, True),
    (159.0, FAHRENHEIT, True),
    (-90.0, CELSIUS, False),
    (-90.5, CELSIUS, True),
    (-131.0, FAHRENHEIT, True),
    (-40.0, FAHRENHEIT, False),
    (200.0, KELVIN, False),
    (100.0, KELVIN, True),
    (0.0, KELVIN, True),
])
def test_temperature_is_judged_in_celsius(value, unit, impossible):
    assert impossible_reading("temperature", value, unit) is impossible


@pytest.mark.parametrize("device_class", ["humidity", "battery", "moisture"])
@pytest.mark.parametrize(("value", "impossible"), [
    (0.0, False), (55.0, False), (100.0, False), (100.5, True), (120.0, True), (-1.0, True),
])
def test_percent_classes_stay_within_zero_and_a_hundred(device_class, value, impossible):
    assert impossible_reading(device_class, value, PERCENTAGE) is impossible


@pytest.mark.parametrize("device_class", ["humidity", "battery", "moisture"])
def test_percent_classes_in_another_unit_are_not_judged(device_class):
    assert impossible_reading(device_class, 120.0, None) is False
    assert impossible_reading(device_class, 120.0, "ratio") is False


def test_illuminance_is_never_negative():
    assert impossible_reading("illuminance", -1.0, LIGHT_LUX) is True
    assert impossible_reading("illuminance", 0.0, LIGHT_LUX) is False
    assert impossible_reading("illuminance", 120_000.0, LIGHT_LUX) is False
    assert impossible_reading("illuminance", -1.0, "fc") is False


@pytest.mark.parametrize(("value", "unit", "impossible"), [
    (1013.25, UnitOfPressure.HPA, False),
    (1013.25, UnitOfPressure.MBAR, False),
    (101.325, UnitOfPressure.KPA, False),
    (101325.0, UnitOfPressure.PA, False),
    (29.92, UnitOfPressure.INHG, False),
    (760.0, UnitOfPressure.MMHG, False),
    (14.7, UnitOfPressure.PSI, False),
    (850.0, UnitOfPressure.HPA, False),
    (1100.0, UnitOfPressure.HPA, False),
    (800.0, UnitOfPressure.HPA, True),
    (1200.0, UnitOfPressure.MBAR, True),
    (2.0, UnitOfPressure.BAR, True),
    (20.0, UnitOfPressure.INHG, True),
    (0.0, UnitOfPressure.HPA, True),
])
def test_atmospheric_pressure_is_judged_in_hectopascal(value, unit, impossible):
    assert impossible_reading("atmospheric_pressure", value, unit) is impossible


def test_carbon_dioxide():
    ppm, ppb = UnitOfRatio.PARTS_PER_MILLION, UnitOfRatio.PARTS_PER_BILLION
    assert impossible_reading("carbon_dioxide", 420.0, ppm) is False
    assert impossible_reading("carbon_dioxide", 100_000.0, ppm) is False
    assert impossible_reading("carbon_dioxide", 200_000.0, ppm) is True
    assert impossible_reading("carbon_dioxide", -1.0, ppm) is True
    assert impossible_reading("carbon_dioxide", 420_000.0, ppb) is False
    assert impossible_reading("carbon_dioxide", 200_000_000.0, ppb) is True
    assert impossible_reading("carbon_dioxide", 200_000.0, PERCENTAGE) is False


@pytest.mark.parametrize("device_class", ["pm25", "pm10"])
def test_particulate_matter(device_class):
    ug, mg = UnitOfDensity.MICROGRAMS_PER_CUBIC_METER, CONCENTRATION_MILLIGRAMS_PER_CUBIC_METER
    assert impossible_reading(device_class, 12.0, ug) is False
    assert impossible_reading(device_class, 2000.0, ug) is False
    assert impossible_reading(device_class, 2001.0, ug) is True
    assert impossible_reading(device_class, -3.0, ug) is True
    assert impossible_reading(device_class, 1.5, mg) is False
    assert impossible_reading(device_class, 2.5, mg) is True


@pytest.mark.parametrize(("value", "unit", "impossible"), [
    (0.95, None, False),
    (-1.0, None, False),
    (1.0, None, False),
    (1.5, None, True),
    (95.0, PERCENTAGE, False),
    (-100.0, PERCENTAGE, False),
    (100.0, PERCENTAGE, False),
    (150.0, PERCENTAGE, True),
    (-101.0, PERCENTAGE, True),
])
def test_power_factor_as_a_ratio_or_a_percentage(value, unit, impossible):
    assert impossible_reading("power_factor", value, unit) is impossible


def test_an_unknown_device_class_is_not_judged():
    assert impossible_reading(None, -1e9, None) is False
    assert impossible_reading("voltage", -1e9, "V") is False
    assert impossible_reading("signal_strength", 500.0, "dBm") is False
    assert impossible_reading("not_a_class", 1e12, CELSIUS) is False


def test_an_unknown_unit_is_not_judged():
    assert impossible_reading("temperature", 300.0, None) is False
    assert impossible_reading("temperature", 300.0, "degrees") is False


def test_not_a_number_cannot_be_told_but_infinity_is_impossible():
    assert impossible_reading("temperature", math.nan, CELSIUS) is False
    assert impossible_reading("temperature", math.inf, FAHRENHEIT) is True
    assert impossible_reading("temperature", -math.inf, CELSIUS) is True
    assert impossible_reading("illuminance", -math.inf, LIGHT_LUX) is True


# stuck_reading


def _every(count: int, interval: timedelta, end: datetime) -> list[datetime]:
    return [end - interval * index for index in range(count)][::-1]


def test_a_regular_sensor_unchanged_past_the_floor_is_stuck():
    last = NOW - timedelta(hours=6, seconds=1)
    changes = _every(30, timedelta(minutes=10), last)
    assert stuck_reading(changes, last, now=NOW) == timedelta(hours=6, seconds=1)
    assert stuck_reading(changes, last, now=NOW - timedelta(seconds=1)) is None
    assert stuck_reading(changes, last, now=NOW - timedelta(hours=1)) is None


def test_the_factor_rules_when_it_exceeds_the_floor():
    last = NOW - timedelta(hours=13)
    changes = _every(30, timedelta(hours=2), last)
    assert stuck_reading(changes, last, now=NOW) == timedelta(hours=13)
    assert stuck_reading(changes, last, now=NOW - timedelta(hours=1)) is None
    assert stuck_reading(changes, last, now=NOW, factor=7.0) is None


def test_the_floor_is_adjustable():
    last = NOW - timedelta(hours=2)
    changes = _every(30, timedelta(minutes=10), last)
    assert stuck_reading(changes, last, now=NOW) is None
    assert stuck_reading(changes, last, now=NOW, floor=timedelta(hours=1)) == timedelta(hours=2)


def test_an_irregular_sensor_is_never_stuck():
    last = NOW - timedelta(days=30)
    gaps = [60, 3 * 3600, 120, 10 * 3600, 30, 5 * 3600, 45 * 60, 86400, 180, 2 * 3600]
    changes = [last]
    for gap in gaps:
        changes.insert(0, changes[0] - timedelta(seconds=gap))
    assert stuck_reading(changes, last, now=NOW) is None


def test_too_few_changes_or_no_last_change_cannot_be_judged():
    last = NOW - timedelta(days=2)
    changes = _every(8, timedelta(minutes=10), last)
    assert stuck_reading(changes, last, now=NOW) is None
    assert stuck_reading(changes, last, now=NOW, min_samples=7) == timedelta(days=2)
    assert stuck_reading(_every(30, timedelta(minutes=10), last), None, now=NOW) is None
    assert stuck_reading([], last, now=NOW) is None


@pytest.mark.parametrize(("value", "impossible"), [(0.0, False), (7.2, False), (14.0, False), (-0.5, True), (15.3, True)])
def test_ph_stays_on_its_scale(value, impossible):
    assert impossible_reading("ph", value, None) is impossible
    # A unit Core does not allow for the class is not judged.
    assert impossible_reading("ph", 15.3, "pH") is False
