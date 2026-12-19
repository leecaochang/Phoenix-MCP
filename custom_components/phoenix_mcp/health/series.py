"""The history behind a finding, for the chart in Finding Details: what the recorder kept, read on request.

Three kinds besides a battery's daily levels (``admin/health.py``):

- ``reading``: a stuck or impossible sensor's values, or the free space of a disk filling, over ``READING_DAYS``, as recorded, or as hourly
  mean, minimum and maximum when there are more than ``MAX_POINTS``. An impossible reading carries the
  physical range of its device class in the sensor's own unit.
- ``availability``: when a device's entity was offline over ``AVAILABILITY_DAYS``, for drop-outs and an
  offline device, as spells from going unavailable to the next real state. For drop-outs, each spell the
  scan counted is marked ``counted``: the same rule (``silence.drop_outs``) at the moment the scan counted,
  so the chart's longer window and later end never change the number the finding states.
- ``rate``: how many state rows an entity wrote in each hour of the last ``RATE_DAYS``, for a chatty
  entity, counted by the database one hour at a time.

Nothing is stored and nothing leaves the home; a home without the recorder gets no points.
"""

from __future__ import annotations

from datetime import datetime, timedelta
import math
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State

from ..recorder_queries import state_rows_by_hour
from .plausible import PLAUSIBLE_RANGES
from .silence import drop_outs

# An entity made this close before its first recorded row is as old as that row.
NEW_ENTITY_SLACK = timedelta(hours=1)

READING_DAYS = 14
AVAILABILITY_DAYS = 14
RATE_DAYS = 7
MAX_POINTS = 400
READING_PROBLEMS = frozenset({"reading_stuck", "reading_impossible", "disk_filling"})
AVAILABILITY_PROBLEMS = frozenset({"device_drop_outs", "device_offline"})
RATE_PROBLEMS = frozenset({"entity_chatty", "entity_heavy"})
_HOUR = timedelta(hours=1)


def series_kind(finding: dict[str, Any]) -> str | None:
    """Which history a finding has to chart: battery, reading, availability, rate, or None."""
    problem = finding.get("problem")
    if finding.get("section") == "batteries":
        return "battery"
    if problem in READING_PROBLEMS:
        return "reading"
    if problem in AVAILABILITY_PROBLEMS:
        return "availability"
    if problem in RATE_PROBLEMS:
        return "rate"
    return None


def series_entity(finding: dict[str, Any]) -> str | None:
    """The entity whose history the chart shows: the finding's own, or the device entity its evidence names."""
    evidence = finding.get("evidence") or {}
    if finding.get("object_kind") == "entity":
        return str(finding.get("object_id"))
    if isinstance(evidence.get("entity_id"), str):
        return evidence["entity_id"]
    entities = evidence.get("entities")
    return entities[0] if isinstance(entities, list) and entities and isinstance(entities[0], str) else None


def _number(value: str) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _history(hass: HomeAssistant, entity_id: str, start: datetime, end: datetime) -> list[State]:
    """Every recorded state of one entity in the window, the one in force at its start included. Executor."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import history

    rows = history.state_changes_during_period(hass, start, end, entity_id, no_attributes=True,
                                               include_start_time_state=True)
    return sorted(rows.get(entity_id, []), key=lambda state: state.last_changed)


def reading_points(states: list[State], now: datetime, start: datetime) -> list[dict[str, Any]]:
    """The values as recorded, a gap where the sensor gave none, carried to now; hourly buckets when many."""
    raw: list[tuple[datetime, float | None]] = [
        (max(state.last_changed, start), _number(state.state)) for state in states]
    if raw and raw[-1][1] is not None:
        raw.append((now, raw[-1][1]))
    if len(raw) <= MAX_POINTS:
        return [{"t": when.isoformat(), "value": value} for when, value in raw]
    buckets: dict[datetime, list[float]] = {}
    for when, value in raw:
        hour = when.replace(minute=0, second=0, microsecond=0)
        bucket = buckets.setdefault(hour, [])
        if value is not None:
            bucket.append(value)
    return [{"t": hour.isoformat(), "value": sum(values) / len(values) if values else None,
             "min": min(values) if values else None, "max": max(values) if values else None}
            for hour, values in sorted(buckets.items())]


def plausible_limits(device_class: Any, unit: Any) -> dict[str, float] | None:
    """The physical range of a device class in the sensor's own unit; the open ends left out."""
    bounds = PLAUSIBLE_RANGES.get(device_class) if isinstance(device_class, str) else None
    if bounds is None or unit not in bounds.units:
        return None
    out = {}
    for key, value in (("low", bounds.low), ("high", bounds.high)):
        if not math.isfinite(value):
            continue
        if unit != bounds.base_unit and bounds.converter is not None:
            value = bounds.converter.convert(value, bounds.base_unit, unit)
        out[key] = value
    return out or None


def offline_spells(states: list[State], start: datetime) -> list[dict[str, Any]]:
    """Each spell the entity was unavailable, from going unavailable to its next real state; a spell
    still open has ``end`` None."""
    spells: list[dict[str, Any]] = []
    began: datetime | None = None
    for state in states:
        if state.state == STATE_UNAVAILABLE:
            if began is None:
                began = max(state.last_changed, start)
        elif state.state != STATE_UNKNOWN and began is not None:
            spells.append({"start": began.isoformat(), "end": state.last_changed.isoformat()})
            began = None
    if began is not None:
        spells.append({"start": began.isoformat(), "end": None})
    return spells


def counted_spells(states: list[State], finding: dict[str, Any]) -> set[tuple[datetime, datetime]]:
    """The spells a drop-out finding counted, as (went offline, came back); none for a scan before they were timed."""
    stamp = (finding.get("evidence") or {}).get("counted_at")
    try:
        counted_at = datetime.fromisoformat(stamp) if isinstance(stamp, str) else None
    except ValueError:
        counted_at = None
    if finding.get("problem") != "device_drop_outs" or counted_at is None:
        return set()
    found = drop_outs([(state.last_changed, state.state) for state in states], now=counted_at)
    return set(found.spells) if found is not None else set()


def hour_starts(now: datetime, days: int) -> list[datetime]:
    """The start of each whole hour in the window, oldest first, the current partial hour last."""
    current = now.replace(minute=0, second=0, microsecond=0)
    return [current - _HOUR * index for index in range(days * 24, -1, -1)]


async def finding_series(hass: HomeAssistant, finding: dict[str, Any], now: datetime) -> dict[str, Any] | None:
    """The chart data of a reading, availability or rate finding; None for any other kind."""
    kind = series_kind(finding)
    entity_id = series_entity(finding)
    if kind not in ("reading", "availability", "rate") or entity_id is None:
        return None
    if "recorder" not in hass.config.components:
        return {"kind": kind, "points": []}
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    instance = get_instance(hass)
    if kind == "rate":
        hours = hour_starts(now, RATE_DAYS)
        counts = await instance.async_add_executor_job(state_rows_by_hour, hass, entity_id, hours, now)
        return {"kind": kind, "entity_id": entity_id,
                "points": [{"t": hour.isoformat(), "count": count} for hour, count in zip(hours, counts)]}
    days = READING_DAYS if kind == "reading" else AVAILABILITY_DAYS
    start = now - timedelta(days=days)
    states = await instance.async_add_executor_job(_history, hass, entity_id, start, now)
    if kind == "availability":
        # The Recorder keeps 10 days by default: the chart starts where this entity's history does, so days
        # it holds nothing for are not drawn as online.
        new = False
        if states and states[0].last_changed > start:
            start = states[0].last_changed
            # Local: always loaded with Core.
            from homeassistant.helpers import entity_registry as er

            # An entity made then began there: its first spell is exact, not cut off by the history.
            created = getattr(er.async_get(hass).async_get(entity_id), "created_at", None)
            new = isinstance(created, datetime) and created >= start - NEW_ENTITY_SLACK
        spells = offline_spells(states, start)
        counted = counted_spells(states, finding)
        for spell in spells:
            if spell["end"] is not None and (datetime.fromisoformat(spell["start"]), datetime.fromisoformat(spell["end"])) in counted:
                spell["counted"] = True
        return {"kind": kind, "entity_id": entity_id, "start": start.isoformat(), "end": now.isoformat(),
                "spells": spells, "points": [{"t": start.isoformat()}], **({"new": True} if new else {})}
    current = hass.states.get(entity_id)
    attributes = current.attributes if current is not None else {}
    unit = attributes.get("unit_of_measurement")
    out: dict[str, Any] = {"kind": kind, "entity_id": entity_id, "unit": unit,
                           "points": reading_points(states, now, start)}
    if finding.get("problem") == "reading_impossible" and (
            limits := plausible_limits(attributes.get("device_class"), unit)) is not None:
        out["limits"] = limits
    return out
