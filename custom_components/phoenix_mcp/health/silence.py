"""Reporting rhythm, silence and drop-out judgements over a device's own history.

Each device is judged against the rhythm it has shown, never a fixed timeout. A device
that reports only when used has no regular rhythm, so it is never called silent for
being quiet. An `unknown` or `unavailable` state means the value cannot be told; it
never counts as a fault by itself. Pure functions over timestamps, without I/O.
"""

from __future__ import annotations

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

# Interquartile range of the gaps divided by their median. A sensor on a timer with some
# jitter stays well below this; doors, lights and buttons report in bursts and far above.
PERIODIC_SPREAD = 0.5

# Home Assistant's state strings for "cannot tell", restated so this module stays free of
# Home Assistant imports.
_UNAVAILABLE = "unavailable"
_UNKNOWN = "unknown"
_CANNOT_TELL = frozenset({_UNAVAILABLE, _UNKNOWN})


@dataclass(frozen=True)
class Rhythm:
    """How often a device reports: the median gap and whether it is regular."""

    usual: timedelta
    samples: int
    periodic: bool


@dataclass(frozen=True)
class Silence:
    """How long a periodic device has been quiet, against its usual gap."""

    quiet_for: timedelta
    usual: timedelta
    ratio: float


@dataclass(frozen=True)
class DropOuts:
    """Short unavailable spells that recovered, oldest first."""

    spells: tuple[tuple[datetime, datetime], ...]


def reporting_rhythm(report_times: Sequence[datetime], *, min_samples: int = 8) -> Rhythm | None:
    """Return the rhythm of the report times, in any order, or None below min_samples gaps.

    Repeated timestamps add no gap, and at least two gaps are always needed. The rhythm is
    periodic when the interquartile range of the gaps is at most PERIODIC_SPREAD of the median.
    """
    ordered = sorted(report_times)
    gaps = [
        (later - earlier).total_seconds()
        for earlier, later in zip(ordered, ordered[1:])
        if later > earlier
    ]
    if len(gaps) < max(min_samples, 2):
        return None
    median = statistics.median(gaps)
    first, _, third = statistics.quantiles(gaps, n=4, method="inclusive")
    return Rhythm(
        usual=timedelta(seconds=median),
        samples=len(gaps),
        periodic=(third - first) <= PERIODIC_SPREAD * median,
    )


def silence(
    last_report: datetime | None,
    rhythm: Rhythm | None,
    *,
    now: datetime,
    factor: float = 3.0,
    floor: timedelta = timedelta(hours=2),
) -> Silence | None:
    """Return the silence of a periodic device quiet longer than max(factor * usual, floor).

    None when there is no last report, no rhythm, or the rhythm is not periodic.
    """
    if last_report is None or rhythm is None or not rhythm.periodic:
        return None
    quiet_for = now - last_report
    if quiet_for <= max(rhythm.usual * factor, floor):
        return None
    usual_seconds = rhythm.usual.total_seconds()
    ratio = quiet_for.total_seconds() / usual_seconds if usual_seconds > 0 else float("inf")
    return Silence(quiet_for=quiet_for, usual=rhythm.usual, ratio=ratio)


def drop_outs(
    transitions: Sequence[tuple[datetime, str]],
    *,
    now: datetime,
    window: timedelta = timedelta(days=7),
    max_spell: timedelta = timedelta(minutes=30),
    min_spells: int = 3,
) -> DropOuts | None:
    """Return the recovered unavailable spells of at most max_spell inside the window.

    A spell starts when the state becomes unavailable and ends at the next state that is
    neither unavailable nor unknown. It counts when it starts at or after now - window and
    ends at or before now. None below min_spells; an unfinished spell never counts.
    """
    start_of_window = now - window
    spells: list[tuple[datetime, datetime]] = []
    began: datetime | None = None
    for when, state in sorted(transitions, key=lambda item: item[0]):
        if state == _UNAVAILABLE:
            if began is None:
                began = when
        elif state not in _CANNOT_TELL and began is not None:
            if start_of_window <= began and when <= now and when - began <= max_spell:
                spells.append((began, when))
            began = None
    if len(spells) < min_spells:
        return None
    return DropOuts(spells=tuple(spells))
