"""Reporting rhythm, silence and drop-out judgements for the Health checkup.

A device is judged against its own rhythm; one that reports only when used is never
silent, and `unknown` inside an unavailable spell keeps the spell open.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN

from custom_components.phoenix_mcp.health import silence as silence_module
from custom_components.phoenix_mcp.health.silence import (
    PERIODIC_SPREAD,
    DropOuts,
    Rhythm,
    Silence,
    drop_outs,
    reporting_rhythm,
    silence,
)

T0 = datetime(2026, 11, 1, tzinfo=UTC)
NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def _times(gaps_seconds: Sequence[float], start: datetime = T0) -> list[datetime]:
    times = [start]
    for gap in gaps_seconds:
        times.append(times[-1] + timedelta(seconds=gap))
    return times


def _every(count: int, interval: timedelta, start: datetime = T0) -> list[datetime]:
    return [start + interval * index for index in range(count)]


# reporting_rhythm


def test_a_timer_sensor_is_periodic_with_its_median_gap():
    rhythm = reporting_rhythm(_every(20, timedelta(minutes=5)))
    assert rhythm == Rhythm(usual=timedelta(minutes=5), samples=19, periodic=True)


def test_jitter_around_a_timer_stays_periodic():
    gaps = [300, 290, 310, 305, 295, 300, 320, 280, 300, 310]
    rhythm = reporting_rhythm(_times(gaps))
    assert rhythm is not None
    assert rhythm.periodic
    assert rhythm.usual == timedelta(seconds=300)
    assert rhythm.samples == 10


def test_an_event_driven_door_is_not_periodic():
    gaps = [60, 3 * 3600, 120, 10 * 3600, 30, 5 * 3600, 45 * 60, 86400, 180, 2 * 3600]
    rhythm = reporting_rhythm(_times(gaps))
    assert rhythm is not None
    assert not rhythm.periodic


def test_a_light_switched_in_bursts_is_not_periodic():
    gaps = [5, 8, 4 * 3600, 3, 6, 9 * 3600, 4, 7, 12 * 3600, 2]
    rhythm = reporting_rhythm(_times(gaps))
    assert rhythm is not None
    assert not rhythm.periodic


def test_too_few_gaps_give_no_rhythm():
    assert reporting_rhythm(_every(8, timedelta(minutes=5))) is None
    assert reporting_rhythm(_every(9, timedelta(minutes=5))) is not None
    assert reporting_rhythm([]) is None
    assert reporting_rhythm([T0]) is None


def test_min_samples_is_honoured_but_two_gaps_are_always_needed():
    assert reporting_rhythm(_every(4, timedelta(minutes=1)), min_samples=3) is not None
    assert reporting_rhythm(_every(4, timedelta(minutes=1)), min_samples=4) is None
    assert reporting_rhythm(_every(2, timedelta(minutes=1)), min_samples=1) is None
    assert reporting_rhythm(_every(3, timedelta(minutes=1)), min_samples=1) is not None


def test_unsorted_report_times_give_the_same_rhythm():
    ordered = _times([300, 290, 310, 305, 295, 300, 320, 280, 300, 310])
    shuffled = ordered[5:] + ordered[:5][::-1]
    assert reporting_rhythm(shuffled) == reporting_rhythm(ordered)


def test_repeated_timestamps_add_no_gap():
    times = _every(9, timedelta(minutes=5))
    assert reporting_rhythm(times + times[:4]) == reporting_rhythm(times)
    assert reporting_rhythm([T0] * 20) is None


def test_the_spread_limit_is_inclusive():
    assert PERIODIC_SPREAD == 0.5
    at_limit = reporting_rhythm(_times([40, 40, 40, 60, 60, 60, 70, 70, 70]))
    past_limit = reporting_rhythm(_times([40, 40, 40, 60, 60, 60, 71, 71, 71]))
    assert at_limit is not None and at_limit.periodic
    assert past_limit is not None and not past_limit.periodic


# silence

FIVE_MINUTES = Rhythm(usual=timedelta(minutes=5), samples=50, periodic=True)
HOURLY = Rhythm(usual=timedelta(hours=1), samples=50, periodic=True)


def test_the_floor_protects_a_fast_reporter_from_short_quiet():
    assert silence(NOW - timedelta(hours=1), FIVE_MINUTES, now=NOW) is None
    assert silence(NOW - timedelta(hours=2), FIVE_MINUTES, now=NOW) is None
    found = silence(NOW - timedelta(hours=2, seconds=1), FIVE_MINUTES, now=NOW)
    assert found is not None
    assert found.quiet_for == timedelta(hours=2, seconds=1)
    assert found.usual == timedelta(minutes=5)
    assert found.ratio == (7201 / 300)


def test_the_factor_rules_when_it_exceeds_the_floor():
    assert silence(NOW - timedelta(hours=2, minutes=30), HOURLY, now=NOW) is None
    assert silence(NOW - timedelta(hours=3), HOURLY, now=NOW) is None
    found = silence(NOW - timedelta(hours=3, seconds=1), HOURLY, now=NOW)
    assert found == Silence(
        quiet_for=timedelta(hours=3, seconds=1), usual=timedelta(hours=1), ratio=10801 / 3600,
    )


def test_factor_and_floor_are_adjustable():
    assert silence(NOW - timedelta(minutes=16), FIVE_MINUTES, now=NOW, floor=timedelta(0)) is not None
    assert silence(NOW - timedelta(minutes=15), FIVE_MINUTES, now=NOW, floor=timedelta(0)) is None
    assert silence(
        NOW - timedelta(hours=4), HOURLY, now=NOW, factor=5.0, floor=timedelta(0),
    ) is None


def test_no_last_report_or_no_rhythm_cannot_be_judged():
    assert silence(None, HOURLY, now=NOW) is None
    assert silence(NOW - timedelta(days=30), None, now=NOW) is None


def test_an_event_driven_device_is_never_silent():
    irregular = Rhythm(usual=timedelta(hours=1), samples=50, periodic=False)
    assert silence(NOW - timedelta(days=365), irregular, now=NOW) is None


def test_a_zero_usual_gap_gives_an_infinite_ratio():
    zero = Rhythm(usual=timedelta(0), samples=10, periodic=True)
    found = silence(NOW - timedelta(hours=3), zero, now=NOW)
    assert found is not None
    assert found.ratio == float("inf")


def test_rhythm_and_silence_compose_on_a_real_history():
    reports = _every(48, timedelta(minutes=30), start=NOW - timedelta(days=2))
    rhythm = reporting_rhythm(reports)
    assert rhythm is not None and rhythm.periodic
    last = reports[-1]
    assert silence(last, rhythm, now=last + timedelta(hours=2)) is None
    assert silence(last, rhythm, now=last + timedelta(hours=2, minutes=1)) is not None


# drop_outs


def _spell(start: datetime, minutes: float, recovered: str = "on") -> list[tuple[datetime, str]]:
    return [(start, "unavailable"), (start + timedelta(minutes=minutes), recovered)]


def test_three_short_spells_are_drop_outs():
    transitions = [
        *_spell(NOW - timedelta(days=3), 5),
        *_spell(NOW - timedelta(days=2), 10),
        *_spell(NOW - timedelta(days=1), 1),
    ]
    found = drop_outs(transitions, now=NOW)
    assert found == DropOuts(spells=(
        (NOW - timedelta(days=3), NOW - timedelta(days=3) + timedelta(minutes=5)),
        (NOW - timedelta(days=2), NOW - timedelta(days=2) + timedelta(minutes=10)),
        (NOW - timedelta(days=1), NOW - timedelta(days=1) + timedelta(minutes=1)),
    ))


def test_below_min_spells_is_none():
    transitions = [*_spell(NOW - timedelta(days=3), 5), *_spell(NOW - timedelta(days=2), 5)]
    assert drop_outs(transitions, now=NOW) is None
    found = drop_outs(transitions, now=NOW, min_spells=2)
    assert found is not None and len(found.spells) == 2
    assert drop_outs([], now=NOW) is None


def test_a_long_outage_is_not_a_drop_out():
    transitions = [
        *_spell(NOW - timedelta(days=4), 30),
        *_spell(NOW - timedelta(days=3), 31),
        *_spell(NOW - timedelta(days=2), 5),
        *_spell(NOW - timedelta(days=1), 5),
    ]
    found = drop_outs(transitions, now=NOW)
    assert found is not None
    assert [end - start for start, end in found.spells] == [
        timedelta(minutes=30), timedelta(minutes=5), timedelta(minutes=5),
    ]
    assert drop_outs(transitions, now=NOW, max_spell=timedelta(minutes=10)) is None


def test_unknown_inside_a_spell_keeps_it_open():
    start = NOW - timedelta(days=1)
    transitions = [
        (start, "unavailable"),
        (start + timedelta(minutes=2), "unknown"),
        (start + timedelta(minutes=3), "unavailable"),
        (start + timedelta(minutes=8), "unknown"),
        (start + timedelta(minutes=9), "21.5"),
    ]
    found = drop_outs(transitions, now=NOW, min_spells=1)
    assert found == DropOuts(spells=((start, start + timedelta(minutes=9)),))


def test_unknown_alone_is_not_a_drop_out():
    transitions = []
    for day in range(1, 6):
        when = NOW - timedelta(days=day)
        transitions += [(when, "unknown"), (when + timedelta(minutes=1), "on")]
    assert drop_outs(transitions, now=NOW, min_spells=1) is None


def test_unknown_before_unavailable_starts_the_spell_at_unavailable():
    when = NOW - timedelta(days=1)
    transitions = [
        (when, "unknown"),
        (when + timedelta(minutes=10), "unavailable"),
        (when + timedelta(minutes=12), "off"),
    ]
    found = drop_outs(transitions, now=NOW, min_spells=1)
    assert found is not None
    assert found.spells == ((when + timedelta(minutes=10), when + timedelta(minutes=12)),)


def test_a_spell_still_open_does_not_count():
    transitions = [
        *_spell(NOW - timedelta(days=3), 5),
        *_spell(NOW - timedelta(days=2), 5),
        (NOW - timedelta(minutes=5), "unavailable"),
    ]
    assert drop_outs(transitions, now=NOW) is None
    assert drop_outs(transitions, now=NOW, min_spells=2) is not None


def test_window_edges_are_inclusive_at_the_start():
    window = timedelta(days=7)
    at_edge = _spell(NOW - window, 5)
    before_edge = _spell(NOW - window - timedelta(seconds=1), 5)
    inside = [*_spell(NOW - timedelta(days=2), 5), *_spell(NOW - timedelta(days=1), 5)]
    assert drop_outs([*at_edge, *inside], now=NOW) is not None
    assert drop_outs([*before_edge, *inside], now=NOW) is None


def test_a_recovery_after_now_does_not_count():
    inside = [*_spell(NOW - timedelta(days=2), 5), *_spell(NOW - timedelta(days=1), 5)]
    ends_at_now = _spell(NOW - timedelta(minutes=5), 5)
    ends_after_now = _spell(NOW - timedelta(minutes=5), 6)
    assert drop_outs([*inside, *ends_at_now], now=NOW) is not None
    assert drop_outs([*inside, *ends_after_now], now=NOW) is None


def test_the_window_is_adjustable():
    transitions = [
        *_spell(NOW - timedelta(days=20), 5),
        *_spell(NOW - timedelta(days=10), 5),
        *_spell(NOW - timedelta(days=1), 5),
    ]
    assert drop_outs(transitions, now=NOW) is None
    found = drop_outs(transitions, now=NOW, window=timedelta(days=30))
    assert found is not None and len(found.spells) == 3


def test_unsorted_transitions_are_sorted_first():
    transitions = [
        *_spell(NOW - timedelta(days=3), 5),
        *_spell(NOW - timedelta(days=2), 5),
        *_spell(NOW - timedelta(days=1), 5),
    ]
    assert drop_outs(transitions[::-1], now=NOW) == drop_outs(transitions, now=NOW)
    assert drop_outs(transitions[3:] + transitions[:3], now=NOW) == drop_outs(transitions, now=NOW)


def test_repeated_unavailable_does_not_restart_a_spell():
    start = NOW - timedelta(days=1)
    transitions = [
        (start, "unavailable"),
        (start + timedelta(minutes=20), "unavailable"),
        (start + timedelta(minutes=40), "on"),
    ]
    assert drop_outs(transitions, now=NOW, min_spells=1) is None


def test_cannot_tell_states_match_home_assistant():
    assert silence_module._UNAVAILABLE == STATE_UNAVAILABLE
    assert silence_module._UNKNOWN == STATE_UNKNOWN
