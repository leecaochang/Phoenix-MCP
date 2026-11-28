"""Impossible and stuck sensor readings.

A reading is impossible when it falls outside the physical range of its sensor device
class, judged in one base unit through Home Assistant's own unit converters. A reading is
stuck when a sensor that usually changes on a regular rhythm has stopped changing. A
device class or unit missing from the table is never judged.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from types import MappingProxyType

from homeassistant.const import (
    UnitOfDensity,
    UnitOfRatio,
    LIGHT_LUX,
    PERCENTAGE,
    UnitOfPressure,
    UnitOfTemperature,
)
from homeassistant.util.unit_conversion import (
    BaseUnitConverter,
    MassVolumeConcentrationConverter,
    PressureConverter,
    TemperatureConverter,
    UnitlessRatioConverter,
)

from .silence import reporting_rhythm, silence


@dataclass(frozen=True)
class PlausibleRange:
    """Inclusive bounds in base_unit; a reading in another accepted unit is converted first."""

    units: frozenset[str | None]
    base_unit: str | None
    low: float
    high: float
    converter: type[BaseUnitConverter] | None = None


_PERCENT = PlausibleRange(frozenset({PERCENTAGE}), PERCENTAGE, 0.0, 100.0)

# Keys are sensor device class values. Temperature is bounded by the range met on Earth
# outdoors and in homes (record low about -89 C, record high about 57 C, plus margin), so
# an oven, sauna or processor probe reading above 70 C is reported as outside the usual
# range, on purpose: the review judges whether that probe is in use or stuck.
# Atmospheric pressure spans the lowest hurricane and highest anticyclone readings.
PLAUSIBLE_RANGES: MappingProxyType[str, PlausibleRange] = MappingProxyType({
    "temperature": PlausibleRange(
        frozenset(TemperatureConverter.VALID_UNITS), UnitOfTemperature.CELSIUS,
        -90.0, 70.0, TemperatureConverter,
    ),
    "humidity": _PERCENT,
    "battery": _PERCENT,
    "moisture": _PERCENT,
    "illuminance": PlausibleRange(frozenset({LIGHT_LUX}), LIGHT_LUX, 0.0, math.inf),
    "atmospheric_pressure": PlausibleRange(
        frozenset(PressureConverter.VALID_UNITS), UnitOfPressure.HPA,
        850.0, 1100.0, PressureConverter,
    ),
    "carbon_dioxide": PlausibleRange(
        frozenset({UnitOfRatio.PARTS_PER_MILLION, UnitOfRatio.PARTS_PER_BILLION}),
        UnitOfRatio.PARTS_PER_MILLION, 0.0, 100_000.0, UnitlessRatioConverter,
    ),
    "pm25": PlausibleRange(
        frozenset(MassVolumeConcentrationConverter.VALID_UNITS),
        UnitOfDensity.MICROGRAMS_PER_CUBIC_METER, 0.0, 2000.0, MassVolumeConcentrationConverter,
    ),
    "pm10": PlausibleRange(
        frozenset(MassVolumeConcentrationConverter.VALID_UNITS),
        UnitOfDensity.MICROGRAMS_PER_CUBIC_METER, 0.0, 2000.0, MassVolumeConcentrationConverter,
    ),
    "power_factor": PlausibleRange(
        frozenset({PERCENTAGE, None}), None, -1.0, 1.0, UnitlessRatioConverter,
    ),
    # Home Assistant's pH class has no unit; a sensor that writes "pH" as one is not judged.
    "ph": PlausibleRange(frozenset({None}), None, 0.0, 14.0),
})


def impossible_reading(device_class: str | None, value: float, unit: str | None) -> bool:
    """Return whether the value lies outside the physical range of its device class.

    False for a device class or unit missing from PLAUSIBLE_RANGES and for NaN; an infinite
    value outside a bounded range is impossible.
    """
    if device_class is None or math.isnan(value):
        return False
    bounds = PLAUSIBLE_RANGES.get(device_class)
    if bounds is None or unit not in bounds.units:
        return False
    if unit != bounds.base_unit and bounds.converter is not None and math.isfinite(value):
        value = bounds.converter.convert(value, unit, bounds.base_unit)
    return not bounds.low <= value <= bounds.high


def stuck_reading(
    change_times: Sequence[datetime],
    last_change: datetime | None,
    *,
    now: datetime,
    factor: float = 6.0,
    floor: timedelta = timedelta(hours=6),
    min_samples: int = 8,
) -> timedelta | None:
    """Return how long the value has been unchanged, when that is stuck, else None.

    Stuck means the change times show a periodic rhythm and the value has been unchanged
    longer than max(factor * usual change interval, floor).
    """
    rhythm = reporting_rhythm(change_times, min_samples=min_samples)
    quiet = silence(last_change, rhythm, now=now, factor=factor, floor=floor)
    return None if quiet is None else quiet.quiet_for
