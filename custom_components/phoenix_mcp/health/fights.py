"""Automations that undo each other, proved by what Home Assistant recorded: part of ``control``.

The configuration shows which automations could work against each other; the logbook shows which did.
It credits each state change to the automation whose run made it, so one automation changing a device
and another putting it back soon after can be counted. A device that reports its change late, in a
message of its own, loses that credit, so the count is a least. Two automations can also do this on
purpose, such as a motion light with its own off automation, or an alert that flashes a lamp: the
Health model judges that, from what each automation does and when.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
import statistics
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant

from ..helpers import log_fail_open
from ..ws_dispatch import WsDispatchError, async_ws_command

_LOGGER = logging.getLogger(__name__)

# How far back the logbook is read: what Home Assistant's history keeps unless it is told otherwise.
FIGHT_DAYS = 10
# A change put back later than this is a new decision rather than an undoing.
PUT_BACK_SECONDS = 600
# Automations that share a device undo each other now and then; this often is a pattern.
FIGHT_MIN = 10
# One that has not happened for this long is over, such as after an automation was changed.
FIGHT_RECENT = timedelta(days=3)
_READ_SECONDS = 45


@dataclass(frozen=True, slots=True)
class Fight:
    """Two automations, by entity id, that put back each other's changes to one entity."""

    entity_id: str
    # (who changed it, who put it back) and how often, most often first.
    put_back: tuple[tuple[tuple[str, str], int], ...]
    # How soon it was put back, in seconds, in the middle of all the times.
    seconds: int

    @property
    def times(self) -> int:
        return sum(count for _pair, count in self.put_back)

    @property
    def automations(self) -> frozenset[str]:
        return frozenset(name for pair, _count in self.put_back for name in pair)


def find_fights(rows: Iterable[tuple[float, str, str, str | None]], now: float) -> list[Fight]:
    """The fights in (time, entity, state, automation or None) rows, in any order.

    A change counts as put back when the entity's next change returns it to the state before, within
    ``PUT_BACK_SECONDS``, and another automation made it. Spells of being unavailable are skipped.
    """
    by_entity: dict[str, list[tuple[float, str, str | None]]] = {}
    for when, entity_id, state, automation in sorted(rows, key=lambda row: row[0]):
        if state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            continue
        changes = by_entity.setdefault(entity_id, [])
        if not changes or changes[-1][1] != state:
            changes.append((when, state, automation))
    found: list[Fight] = []
    for entity_id, changes in by_entity.items():
        pairs: dict[frozenset[str], list[tuple[tuple[str, str], float, float]]] = {}
        for before, change, back in zip(changes, changes[1:], changes[2:]):
            first, then, gap = change[2], back[2], back[0] - change[0]
            if first and then and first != then and back[1] == before[1] and gap <= PUT_BACK_SECONDS:
                pairs.setdefault(frozenset((first, then)), []).append(((first, then), gap, back[0]))
        for times in pairs.values():
            if len(times) >= FIGHT_MIN and now - max(last for _pair, _gap, last in times) <= FIGHT_RECENT.total_seconds():
                found.append(Fight(entity_id, tuple(Counter(pair for pair, _gap, _last in times).most_common()),
                                   round(statistics.median(gap for _pair, gap, _last in times))))
    return sorted(found, key=lambda fight: (-fight.times, fight.entity_id))


async def read_fights(hass: HomeAssistant, entity_ids: Iterable[str], now: datetime) -> list[Fight]:
    """The fights over these entities in the past ``FIGHT_DAYS``; none when the logbook cannot be read,
    since the review still judges the automations' configuration without them."""
    wanted = sorted(entity_ids)
    if not wanted or "logbook" not in hass.config.components or "recorder" not in hass.config.components:
        return []
    try:
        events: Any = await async_ws_command(hass, "logbook/get_events", {
            "start_time": (now - timedelta(days=FIGHT_DAYS)).isoformat(), "end_time": now.isoformat(),
            "entity_ids": wanted}, timeout=_READ_SECONDS)
    except WsDispatchError as exc:
        log_fail_open(_LOGGER, "the Health control review has no history of automations undoing each other because "
                      "the logbook could not be read", exc)
        return []
    rows = [row for event in (events if isinstance(events, list) else []) if (row := _row(event)) is not None]
    return await hass.async_add_executor_job(find_fights, rows, now.timestamp())


def _row(event: Any) -> tuple[float, str, str, str | None] | None:
    if not isinstance(event, dict):
        return None
    when, entity_id, state = event.get("when"), event.get("entity_id"), event.get("state")
    if not isinstance(when, (int, float)) or not isinstance(entity_id, str) or not isinstance(state, str):
        return None
    cause = event.get("context_entity_id")
    return float(when), entity_id, state, cause if isinstance(cause, str) and cause.startswith("automation.") else None
