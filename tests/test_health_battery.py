"""Battery life estimates from daily statistics: the fitted line and every refusal reason.

Series are built from a level function sampled at midday, which is what the daily mean
of a linear drain equals, so a clean line is recovered exactly.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.phoenix_mcp.health.battery import (
    NO_ESTIMATE_REASONS,
    REPLACEMENT_JUMP,
    BatteryEstimate,
    BatteryPoint,
    estimate_battery,
)

BASE = datetime(2026, 1, 1, tzinfo=UTC)


def _day(index: int) -> datetime:
    return BASE + timedelta(days=index)


def _flat(index: int, mean: float | None) -> BatteryPoint:
    return BatteryPoint(_day(index), mean, mean, mean)


def _series(days: int, level: Callable[[float], float], *, first: int = 0) -> list[BatteryPoint]:
    """Daily points whose mean is the level at midday and whose min and max bracket the day."""
    points = []
    for index in range(first, first + days):
        start, end = level(index), level(index + 1)
        points.append(BatteryPoint(_day(index), level(index + 0.5), min(start, end), max(start, end)))
    return points


def _estimate(points: list[BatteryPoint], now_day: float, **kwargs: Any) -> BatteryEstimate:
    return estimate_battery(points, now=BASE + timedelta(days=now_day), **kwargs)


def test_steady_drain_projects_the_expected_days():
    result = _estimate(_series(40, lambda t: 90 - 0.5 * t), 40)
    assert result.status == "estimate" and result.reason is None
    assert result.rate_per_day == pytest.approx(-0.5)
    # Fitted level at day 40 is 70; 60 points above empty at 0.5 per day.
    assert result.days_to_empty == pytest.approx(120)
    assert result.level == pytest.approx(70.25)
    assert result.confidence == "high"
    assert result.segment_start == BASE and result.replacements == ()



def test_a_drain_that_sped_up_is_projected_from_its_recent_days():
    """Flat for twenty days, then 3 a day: empty in about ten days, not in the months a single line says."""
    result = _estimate(_series(30, lambda t: 70.0 if t < 20 else 70.0 - 3.0 * (t - 20)), 30)
    assert result.status == "estimate"
    assert result.rate_per_day == pytest.approx(-3.0, abs=0.6)
    assert result.days_to_empty == pytest.approx(10, abs=1)
    assert (result.projection[0][0], result.confidence) == (_day(23), "low")


def test_noise_over_a_steady_drain_does_not_look_like_a_speed_up():
    """A wobble in the recent days is not a faster drain: the whole line stays."""
    points = [_flat(index, 90 - 0.5 * (index + 0.5) + (4 if index % 2 else -4)) for index in range(40)]
    result = _estimate(points, 40)
    assert result.rate_per_day == pytest.approx(-0.5, abs=0.05)
    assert result.projection[0][0] == BASE

def test_empty_level_moves_the_projection():
    result = _estimate(_series(40, lambda t: 90 - 0.5 * t), 40, empty_level=30)
    assert result.days_to_empty == pytest.approx(80)


def test_already_below_empty_gives_zero_days():
    result = _estimate(_series(30, lambda t: 20 - 0.5 * t), 30)
    assert result.status == "estimate"
    assert result.days_to_empty == 0
    now = BASE + timedelta(days=30)
    assert result.projection[1][0] == now
    assert result.projection[1][1] == pytest.approx(5)


def test_projection_runs_from_the_segment_start_to_the_empty_date():
    result = _estimate(_series(40, lambda t: 90 - 0.5 * t), 40)
    (first_at, first_level), (end_at, end_level) = result.projection
    assert first_at == BASE and first_level == pytest.approx(90)
    assert end_at == BASE + timedelta(days=160)
    assert end_level == pytest.approx(10)


def test_projection_stops_at_the_horizon_but_the_days_do_not():
    result = _estimate(_series(40, lambda t: 100 - 0.05 * t), 40)
    assert result.status == "estimate"
    assert result.days_to_empty == pytest.approx(1760)
    end_at, end_level = result.projection[1]
    assert end_at == BASE + timedelta(days=40 + 365)
    assert end_level == pytest.approx(100 - 0.05 * 405)
    shorter = _estimate(_series(40, lambda t: 100 - 0.05 * t), 40, horizon_days=30)
    assert shorter.projection[1][0] == BASE + timedelta(days=70)
    assert shorter.days_to_empty == pytest.approx(1760)


def test_replacement_restarts_the_fit_and_is_listed():
    old = _series(30, lambda t: 60 - 1.0 * t)
    new = _series(20, lambda t: 100 - 0.5 * (t - 30), first=30)
    result = _estimate(old + new, 50)
    assert result.status == "estimate"
    assert result.replacements == (_day(30),)
    assert result.segment_start == _day(30)
    assert result.rate_per_day == pytest.approx(-0.5)
    assert result.days_to_empty == pytest.approx((90 - 10) / 0.5)
    assert result.projection[0] == (_day(30), pytest.approx(100))


def test_a_mid_day_swap_counts_once_and_the_fit_starts_on_the_first_whole_day():
    old = [_flat(index, 40 - index) for index in range(30)]
    swap = BatteryPoint(_day(30), 55.0, 10.0, 100.0)
    new = [_flat(index, 100 - 0.5 * (index - 31)) for index in range(31, 61)]
    result = _estimate(old + [swap] + new, 61)
    assert result.replacements == (_day(30),)
    assert result.segment_start == _day(31)
    assert result.status == "estimate"
    assert result.rate_per_day == pytest.approx(-0.5)


def test_a_rise_below_the_replacement_jump_is_not_a_replacement():
    points = _series(20, lambda t: 80 - 0.5 * t) + _series(20, lambda t: 80 - 0.5 * t + 15, first=20)
    before, after = points[19].mean, points[20].mean
    assert before is not None and after is not None and 10 < after - before < REPLACEMENT_JUMP
    assert _estimate(points, 40).replacements == ()


def test_replacement_leaving_a_short_segment_is_insufficient_history():
    old = _series(40, lambda t: 70 - 1.0 * t)
    new = _series(5, lambda t: 100 - 0.5 * (t - 40), first=40)
    result = _estimate(old + new, 45)
    assert result.status == "no_estimate" and result.reason == "insufficient_history"
    assert result.replacements == (_day(40),)
    assert result.segment_start == _day(40)
    assert result.level == pytest.approx(new[-1].mean)
    assert result.days_to_empty is None and result.projection == ()


def test_two_replacements_months_apart_are_not_rechargeable():
    first = _series(120, lambda t: 100 - 0.7 * t)
    second = _series(120, lambda t: 100 - 0.7 * (t - 120), first=120)
    third = _series(40, lambda t: 100 - 0.7 * (t - 240), first=240)
    result = _estimate(first + second + third, 280)
    assert result.status == "estimate"
    assert result.replacements == (_day(120), _day(240))
    assert result.segment_start == _day(240)
    assert result.rate_per_day == pytest.approx(-0.7)


def test_sawtooth_over_days_is_rechargeable():
    points = []
    for cycle in range(4):
        points += [_flat(cycle * 12 + day, 100 - 5 * day) for day in range(12)]
    result = _estimate(points, 48)
    assert result.status == "no_estimate" and result.reason == "rechargeable"
    assert result.level == 45
    assert result.days_to_empty is None and result.replacements == () and result.projection == ()


def test_daily_charging_is_rechargeable_from_the_daily_swing():
    points = [BatteryPoint(_day(index), 60.0 + (index % 3), 20.0, 100.0) for index in range(30)]
    assert _estimate(points, 30).reason == "rechargeable"


def test_a_falling_day_with_a_wide_swing_is_not_a_charge():
    points = [_flat(index, 100.0) for index in range(20)]
    points += [BatteryPoint(_day(20), 75.0, 50.0, 100.0)] + [_flat(index, 50.0) for index in range(21, 50)]
    points += [BatteryPoint(_day(50), 25.0, 0.0, 50.0)] + [_flat(index, 0.0) for index in range(51, 60)]
    result = _estimate(points, 60)
    assert result.status == "estimate" and result.confidence == "low"


def test_coarse_steps_without_a_clear_decline_are_stepped():
    points = [_flat(index, 100.0 if index < 20 else 90.0) for index in range(40)]
    result = _estimate(points, 40)
    assert result.status == "no_estimate" and result.reason == "stepped"
    assert result.level == 90
    assert result.rate_per_day is not None and result.rate_per_day < 0
    assert result.days_to_empty is None and result.confidence is None


def test_a_device_flapping_between_two_steps_is_stepped_not_rechargeable():
    points = [_flat(index, 90.0) for index in range(10)]
    points += [_flat(index, 80.0 if index % 2 else 90.0) for index in range(10, 40)]
    assert _estimate(points, 40).reason == "stepped"


def test_many_ten_point_steps_with_a_rise_are_stepped():
    levels = [100, 90, 80, 90, 70, 60]
    points = [_flat(index, float(levels[index // 7])) for index in range(42)]
    assert _estimate(points, 42).reason == "stepped"


def test_steps_declining_over_min_days_give_a_low_confidence_estimate():
    levels = [100, 90, 80, 70]
    points = [_flat(index, float(levels[index // 20])) for index in range(80)]
    result = _estimate(points, 80)
    assert result.status == "estimate" and result.confidence == "low"
    assert result.rate_per_day == pytest.approx(-0.5, abs=0.05)


def test_step_days_with_a_blurred_mean_still_read_as_steps():
    points = []
    for index in range(60):
        level = 100.0 if index < 20 else 90.0 if index < 40 else 80.0
        points.append(_flat(index, level))
    points[20] = BatteryPoint(_day(20), 95.0, 90.0, 100.0)
    points[40] = BatteryPoint(_day(40), 85.0, 80.0, 90.0)
    result = _estimate(points, 60)
    assert result.status == "estimate" and result.confidence == "low"
    early = [replace(point, max=None) for point in points[:30]]
    assert _estimate(early, 30).reason == "stepped"


def test_short_history_is_insufficient():
    result = _estimate(_series(13, lambda t: 90 - 1.0 * t), 13)
    assert result.status == "no_estimate" and result.reason == "insufficient_history"
    assert result.level == pytest.approx(77.5)
    assert result.rate_per_day is None and result.segment_start == BASE
    assert _estimate(_series(14, lambda t: 90 - 1.0 * t), 14).status == "estimate"
    assert _estimate(_series(13, lambda t: 90 - 1.0 * t), 13, min_days=10).status == "estimate"


def test_flat_or_rising_levels_are_not_draining():
    flat = _estimate(_series(40, lambda t: 80.0), 40)
    assert flat.status == "no_estimate" and flat.reason == "not_draining"
    assert flat.level == 80 and flat.rate_per_day == pytest.approx(0)
    rising = _estimate(_series(40, lambda t: 50 + 0.3 * t), 40)
    assert rising.reason == "not_draining" and rising.rate_per_day == pytest.approx(0.3)
    barely = _estimate(_series(40, lambda t: 80 - 0.005 * t), 40)
    assert barely.reason == "not_draining"
    assert barely.days_to_empty is None and barely.projection == () and barely.confidence is None


def test_missing_means_are_skipped():
    clean = _series(40, lambda t: 90 - 0.5 * t)
    gaps = [replace(point, mean=None) if index % 5 == 2 else point for index, point in enumerate(clean)]
    gaps.append(BatteryPoint(_day(40), None, None, None))
    gaps.append(BatteryPoint(_day(41), float("nan"), None, None))
    result = _estimate(gaps, 40)
    assert result.status == "estimate"
    assert result.days_to_empty == pytest.approx(120)
    assert result.level == pytest.approx(clean[-1].mean)


def test_no_usable_points_is_no_data():
    for points in ([], [BatteryPoint(BASE, None, 10.0, 20.0)], [_flat(0, float("inf"))]):
        result = _estimate(points, 1)
        assert result.status == "no_estimate" and result.reason == "no_data"
        assert result.level is None and result.replacements == () and result.projection == ()


def test_input_order_does_not_matter():
    points = _series(30, lambda t: 60 - 1.0 * t) + _series(30, lambda t: 100 - 0.5 * (t - 30), first=30)
    expected = _estimate(points, 60)
    shuffled = points[1::2] + list(reversed(points[0::2]))
    assert _estimate(shuffled, 60) == expected
    assert _estimate(list(reversed(points)), 60) == expected


def test_noise_lowers_confidence():
    def noisy(amplitude: float, days: int) -> list[BatteryPoint]:
        return [_flat(index, 90 - 0.5 * (index + 0.5) + (amplitude if index % 2 else -amplitude))
                for index in range(days)]

    assert _estimate(noisy(0, 40), 40).confidence == "high"
    medium = _estimate(noisy(4, 40), 40)
    assert medium.status == "estimate" and medium.confidence == "medium"
    assert medium.rate_per_day == pytest.approx(-0.5, abs=0.05)
    assert _estimate(noisy(0, 18), 18).confidence == "medium"
    low = _estimate(noisy(7, 18), 18)
    assert low.status == "estimate" and low.confidence == "low"
    assert _estimate(noisy(7, 25), 25).confidence == "medium"


def test_every_refusal_names_a_known_reason():
    cases = [
        [],
        [_flat(index, 100 - 5 * (index % 12)) for index in range(48)],
        [_flat(index, 100.0 if index < 20 else 90.0) for index in range(40)],
        _series(5, lambda t: 90 - t),
        _series(40, lambda t: 80.0),
    ]
    reasons = {_estimate(points, 50).reason for points in cases}
    assert reasons == NO_ESTIMATE_REASONS


def test_invalid_parameters_are_refused():
    points = _series(40, lambda t: 90 - 0.5 * t)
    with pytest.raises(ValueError):
        _estimate(points, 40, min_days=1)
    with pytest.raises(ValueError):
        _estimate(points, 40, horizon_days=0)
