"""Battery life estimates from daily Recorder statistics.

A straight line fitted to the daily mean level since the last battery replacement gives
the drain rate and the days left until the level reaches the empty threshold. Series that
a line cannot describe honestly (rechargeable, coarsely reported, too short or not
draining) return a reason instead of a number. Pure and deterministic: no Home Assistant
imports and no I/O.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
import math

DAY_SECONDS = 86400.0

# A day-to-day rise of the daily mean this large is a fresh battery: no primary cell
# recovers 20 points on its own, and a voltage-based percentage drifts far less with
# temperature.
REPLACEMENT_JUMP = 20.0

# A charge event is a rise of at least RECHARGE_JUMP after the daily mean fell at least
# RECHARGE_DROP from its highest value since the previous event, or a day whose maximum
# sits RECHARGE_SWING above its minimum and RECHARGE_JUMP above the previous day's mean
# (charged within the day, as a phone is). The drop requirement keeps a coarse device
# flapping between two adjacent levels out.
RECHARGE_JUMP = 10.0
RECHARGE_DROP = 20.0
RECHARGE_SWING = 40.0
# Two charge events this far apart make the series rechargeable. Events on neighbouring
# days are one battery swap seen through a mixed daily mean; events months apart are
# primary batteries replaced on schedule.
RECHARGE_MIN_GAP_DAYS = 3
RECHARGE_MAX_GAP_DAYS = 60

# Coarse reporting: at most MAX_STEPPED_LEVELS distinct levels (to a tenth of a point),
# or every change a nonzero whole number of STEP_SIZE steps. Least squares over such a
# staircase describes when the device rounds, not the drain.
STEP_SIZE = 10.0
STEP_TOLERANCE = 0.5
MAX_STEPPED_LEVELS = 3

# A slope at or above this, in percent per day, is noise around a flat line: 0.01 per
# day is more than 27 years from full to empty.
NOT_DRAINING_SLOPE = -0.01

# Confidence from the days in the fitted segment and the residual standard deviation.
HIGH_CONFIDENCE_DAYS = 30
HIGH_CONFIDENCE_SD = 3.0
MEDIUM_CONFIDENCE_DAYS = 21
MEDIUM_CONFIDENCE_SD = 6.0

# A drain that has sped up is projected from its recent days, since batteries often hold level
# for weeks and then fall fast: the recent line wins when it is this much steeper than the whole
# segment's and its drop over the window stands clear of the day-to-day noise.
SPEED_UP_DAYS = 7
SPEED_UP_RATIO = 1.5
SPEED_UP_NOISE_FACTOR = 2.0
NO_ESTIMATE_REASONS = frozenset({"insufficient_history", "rechargeable", "stepped", "not_draining", "no_data"})


@dataclass(frozen=True)
class BatteryPoint:
    """One day of battery statistics, percent 0 to 100, starting at an aware UTC time."""

    start: datetime
    mean: float | None
    min: float | None
    max: float | None


@dataclass(frozen=True)
class BatteryEstimate:
    """The projected life of one battery, or the reason none is given."""

    status: str
    reason: str | None
    level: float | None
    days_to_empty: float | None
    rate_per_day: float | None
    confidence: str | None
    segment_start: datetime | None
    replacements: tuple[datetime, ...]
    projection: tuple[tuple[datetime, float], ...]


@dataclass(frozen=True)
class _Day:
    start: datetime
    mean: float
    low: float | None
    high: float | None


@dataclass(frozen=True)
class _Fit:
    intercept: float
    slope: float
    residual_sd: float

    def at(self, origin: datetime, when: datetime) -> float:
        return self.intercept + self.slope * _days_between(origin, when)


def _days_between(earlier: datetime, later: datetime) -> float:
    return (later - earlier).total_seconds() / DAY_SECONDS


def _finite(value: float | None) -> float | None:
    return value if value is not None and math.isfinite(value) else None


def _is_rechargeable(days: Sequence[_Day]) -> bool:
    """True when two charge events lie a plausible charging cycle apart."""
    events: list[datetime] = []
    peak = days[0].mean
    for previous, day in zip(days, days[1:]):
        rose_after_drop = day.mean - previous.mean >= RECHARGE_JUMP and peak - previous.mean >= RECHARGE_DROP
        charged_in_day = (day.high is not None and day.low is not None
                          and day.high - day.low >= RECHARGE_SWING and day.high - previous.mean >= RECHARGE_JUMP)
        if rose_after_drop or charged_in_day:
            events.append(day.start)
            peak = day.mean
        else:
            peak = max(peak, day.mean)
    return any(
        RECHARGE_MIN_GAP_DAYS <= _days_between(earlier, later) <= RECHARGE_MAX_GAP_DAYS
        for index, earlier in enumerate(events) for later in events[index + 1:]
    )


def _replacement_indexes(days: Sequence[_Day]) -> list[int]:
    """Indexes of days that follow a rise of at least REPLACEMENT_JUMP."""
    return [index for index in range(1, len(days)) if days[index].mean - days[index - 1].mean >= REPLACEMENT_JUMP]


def _fit(days: Sequence[_Day], origin: datetime) -> _Fit | None:
    """Least-squares line over days since origin, or None when the days do not spread."""
    # A daily mean of a linear drain equals the level at midday, so each point sits there.
    xs = [_days_between(origin, day.start) + 0.5 for day in days]
    ys = [day.mean for day in days]
    count = len(xs)
    mean_x, mean_y = sum(xs) / count, sum(ys) / count
    sxx = sum((x - mean_x) ** 2 for x in xs)
    if sxx <= 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys)) / sxx
    intercept = mean_y - slope * mean_x
    squares = sum((y - intercept - slope * x) ** 2 for x, y in zip(xs, ys))
    return _Fit(intercept, slope, math.sqrt(squares / max(count - 2, 1)))


def _sped_up(recent: Sequence[_Day], whole: _Fit) -> tuple[_Fit, datetime] | None:
    """The recent days' line and origin when the drain clearly sped up, else None."""
    origin = recent[0].start
    fit = _fit(recent, origin)
    if fit is None or fit.slope >= whole.slope * SPEED_UP_RATIO:
        return None
    if -fit.slope * len(recent) <= SPEED_UP_NOISE_FACTOR * fit.residual_sd:
        return None
    return fit, origin


def _step_levels(days: Sequence[_Day]) -> list[float]:
    # The daily maximum is a value the device reported; the mean blurs the day a step happens.
    return [day.mean if day.high is None else day.high for day in days]


def _is_coarse(levels: Sequence[float]) -> bool:
    if len({round(level, 1) for level in levels}) <= MAX_STEPPED_LEVELS:
        return True
    changes = [after - before for before, after in zip(levels, levels[1:]) if abs(after - before) >= STEP_TOLERANCE]
    return bool(changes) and all(
        round(change / STEP_SIZE) != 0 and abs(change - STEP_SIZE * round(change / STEP_SIZE)) <= STEP_TOLERANCE
        for change in changes
    )


def _steps_decline(days: Sequence[_Day], levels: Sequence[float], min_days: int) -> bool:
    """True when the levels only fall, in two or more steps at least min_days apart."""
    steps = [
        (days[index].start, levels[index] - levels[index - 1]) for index in range(1, len(levels))
        if abs(levels[index] - levels[index - 1]) >= STEP_TOLERANCE
    ]
    if len(steps) < 2 or any(change > 0 for _, change in steps):
        return False
    return _days_between(steps[0][0], steps[-1][0]) >= min_days


def _confidence(days: int, residual_sd: float) -> str:
    if days >= HIGH_CONFIDENCE_DAYS and residual_sd <= HIGH_CONFIDENCE_SD:
        return "high"
    if days >= MEDIUM_CONFIDENCE_DAYS or residual_sd <= MEDIUM_CONFIDENCE_SD:
        return "medium"
    return "low"


def _no_estimate(reason: str, level: float | None, *, rate: float | None = None,
                 segment_start: datetime | None = None,
                 replacements: tuple[datetime, ...] = ()) -> BatteryEstimate:
    return BatteryEstimate("no_estimate", reason, level, None, rate, None, segment_start, replacements, ())


def estimate_battery(points: Sequence[BatteryPoint], *, now: datetime, empty_level: float = 10.0,
                     min_days: int = 14, horizon_days: int = 365) -> BatteryEstimate:
    """Project when the battery reaches empty_level, fitted after its last replacement.

    Days without a finite mean are skipped and input order does not matter. Refuses with
    a reason from NO_ESTIMATE_REASONS when no honest line exists. days_to_empty is 0 once
    the fitted level at now is at or below empty_level; the projection never runs past
    now plus horizon_days. Raises ValueError when min_days < 2 or horizon_days < 1.
    """
    if min_days < 2 or horizon_days < 1:
        raise ValueError("min_days must be at least 2 and horizon_days at least 1")
    usable = sorted(
        (_Day(point.start, mean, _finite(point.min), _finite(point.max))
         for point in points if (mean := _finite(point.mean)) is not None),
        key=lambda day: day.start,
    )
    if not usable:
        return _no_estimate("no_data", None)
    level = usable[-1].mean
    if _is_rechargeable(usable):
        return _no_estimate("rechargeable", level)

    jumps = _replacement_indexes(usable)
    # A battery swapped mid-day rises over two days; the run counts once, at its first day,
    # and the fit starts after its last day, the first whole day on the new battery.
    replacements = tuple(usable[index].start for index in jumps if index - 1 not in jumps)
    segment = usable[jumps[-1]:] if jumps else usable
    origin = segment[0].start
    if len(segment) < min_days:
        return _no_estimate("insufficient_history", level, segment_start=origin, replacements=replacements)
    fit = _fit(segment, origin)
    if fit is None:
        return _no_estimate("insufficient_history", level, segment_start=origin, replacements=replacements)
    if fit.slope >= NOT_DRAINING_SLOPE:
        return _no_estimate("not_draining", level, rate=fit.slope, segment_start=origin, replacements=replacements)

    confidence = _confidence(len(segment), fit.residual_sd)
    levels = _step_levels(segment)
    if _is_coarse(levels):
        if not _steps_decline(segment, levels, min_days):
            return _no_estimate("stepped", level, rate=fit.slope, segment_start=origin, replacements=replacements)
        confidence = "low"

    if len(segment) > min_days and (recent := _sped_up(segment[-SPEED_UP_DAYS:], fit)) is not None:
        fit, origin = recent
        confidence = "low"  # a week of days, however clean, is a short line
    days_to_empty = max(0.0, (fit.at(origin, now) - empty_level) / -fit.slope)
    end = now + timedelta(days=min(days_to_empty, float(horizon_days)))
    projection = ((origin, fit.at(origin, origin)), (end, fit.at(origin, end)))
    return BatteryEstimate("estimate", None, level, days_to_empty, fit.slope, confidence, origin,
                           replacements, projection)
