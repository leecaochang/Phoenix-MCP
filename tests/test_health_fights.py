"""Automations that undo each other, counted from what Home Assistant recorded.

The read runs on the real recorder and logbook, which credit a state change to the automation whose
run made it. The Health model then says whether a fight is a conflict, meant, or an ordinary pair.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from unittest.mock import AsyncMock, patch

from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.health import control, fights, scan as scan_module
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

NOW = 1_800_000_000.0
A, B = "automation.motion", "automation.alert"


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


def _rounds(count: int, *, entity: str = "light.hall", gap: float = 30, first: str | None = A, then: str | None = B,
            end: float = NOW - 3600, between: list[tuple[float, str]] | None = None):
    """``count`` times: one turns the light on, the other turns it back off ``gap`` seconds later."""
    rows = [(end - count * 3600 - 10, entity, "off", None)]
    for index in range(count):
        start = end - index * 3600 - gap
        rows += [(start, entity, "on", first), (start + gap, entity, "off", then)]
        rows += [(start + offset, entity, state, None) for offset, state in between or []]
    return rows


def test_a_change_another_automation_soon_puts_back_is_counted():
    [fight] = fights.find_fights(_rounds(12), NOW)
    assert (fight.entity_id, fight.times, fight.seconds, fight.automations) == ("light.hall", 12, 30, {A, B})
    assert fight.put_back == (((A, B), 12),)


@pytest.mark.parametrize("rows", [
    _rounds(9),  # too seldom
    _rounds(12, gap=700),  # too late to be an undoing
    _rounds(12, then=A),  # it undoes its own
    _rounds(12, then=None),  # a person, or something Home Assistant cannot credit
    _rounds(12, first=None),
    _rounds(12, end=NOW - 4 * 86400),  # it is over
])
def test_what_is_not_a_fight(rows):
    assert fights.find_fights(rows, NOW) == []


def test_a_third_state_is_no_undoing_but_a_dropout_is_skipped():
    # One sets heat, the other then sets cool: a new state, not the one before.
    modes = ["off", "heat", "cool"]
    rows = [(NOW - 3600 + index * 30, "climate.hall", modes[index % 3], (None, A, B)[index % 3]) for index in range(45)]
    assert fights.find_fights(rows, NOW) == []
    [fight] = fights.find_fights(_rounds(12, between=[(5, "unavailable"), (9, "on")]), NOW)
    assert fight.times == 12


def test_both_directions_count_and_the_entity_fought_over_most_comes_first():
    both = _rounds(6) + _rounds(6, first=B, then=A, end=NOW - 5400)
    found = fights.find_fights(both + _rounds(15, entity="switch.hall"), NOW)
    assert [(fight.entity_id, fight.times) for fight in found] == [("switch.hall", 15), ("light.hall", 12)]
    assert dict(found[1].put_back) == {(A, B): 6, (B, A): 6}


async def test_the_logbook_credits_each_change_to_the_automation_that_made_it(
        recorder_mock, hass: HomeAssistant, hass_admin_user):
    # The automation integration tells the logbook which automation a run belongs to.
    assert await async_setup_component(hass, "automation", {}) and await async_setup_component(hass, "logbook", {})
    await hass.async_block_till_done()
    hass.states.async_set("light.hall", "off")
    for _ in range(fights.FIGHT_MIN):
        for entity_id, state in ((A, "on"), (B, "off")):
            run = Context()
            hass.bus.async_fire("automation_triggered", {"name": entity_id, "entity_id": entity_id}, context=run)
            # A run starts measurably before what it changes; the logbook reads the two in that order.
            await asyncio.sleep(0.002)
            hass.states.async_set("light.hall", state, context=run)
            hass.states.async_set("light.other", state)
    await async_wait_recording_done(hass)
    now = dt_util.utcnow() + timedelta(seconds=1)
    [fight] = await fights.read_fights(hass, ["light.hall", "light.other"], now)
    assert fight.entity_id == "light.hall" and fight.automations == {A, B} and fight.times >= fights.FIGHT_MIN
    assert await fights.read_fights(hass, [], now) == []


@pytest.mark.fail_open("the logbook read fails")
async def test_without_a_readable_logbook_the_review_goes_on(hass: HomeAssistant):
    assert await fights.read_fights(hass, ["light.hall"], dt_util.utcnow()) == []  # neither is loaded
    hass.config.components.update({"logbook", "recorder"})
    with patch.object(fights, "async_ws_command", AsyncMock(side_effect=WsDispatchError("timed out"))):
        assert await fights.read_fights(hass, ["light.hall"], dt_util.utcnow()) == []


class _Ctx:
    """The scan context a control map reads."""

    def __init__(self, hass: HomeAssistant, unreadable: frozenset[str] = frozenset()) -> None:
        self.hass, self.prohibited, self.shared, self.now = hass, frozenset[str](), {}, dt_util.utcnow()
        self.entities, self._unreadable, self._cover = er.async_get(hass), unreadable, Coverage()

    def readable(self, entity_id: str) -> bool:
        return entity_id not in self._unreadable

    def excluded_entity(self, _entity_id: str) -> bool:
        return False

    def area_name(self, _entity_id: str) -> None:
        return None

    def cover(self, _name: str) -> Coverage:
        return self._cover


CONFIGS = {"automation": [
    {"id": "a1", "alias": "Hall Motion", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.hall", "to": "on"}],
     "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.hall", "switch.hall"]}}]},
    # It restores the light through a scene it made as it ran, which the steps do not show.
    {"id": "a2", "alias": "Door Alert", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.door"}],
     "actions": [{"action": "scene.turn_on", "target": {"entity_id": "scene.before_alert"}}]},
], "script": {}, "scene": []}


async def _map(hass: HomeAssistant, found: list[fights.Fight], unreadable: frozenset[str] = frozenset()) -> list[dict]:
    for entity_id, config_id in ((A, "a1"), (B, "a2")):
        hass.states.async_set(entity_id, "on", {"id": config_id, "friendly_name": entity_id})
    hass.states.async_set("light.hall", "on", {"friendly_name": "Hall Light"})
    hass.states.async_set("switch.hall", "on")
    read = AsyncMock(return_value=found)
    with patch.object(control, "_domain_entries", lambda _hass, domain: (CONFIGS[domain], [])), \
            patch.object(control, "read_fights", read):
        candidates = await control.control_map(_Ctx(hass, unreadable))  # type: ignore[arg-type]
    assert set(read.await_args.args[1]) == {"light.hall", "switch.hall"} - unreadable
    return candidates


def _fight(entity_id: str, times: int) -> fights.Fight:
    return fights.Fight(entity_id, (((A, B), times),), 40)


async def test_a_fight_makes_one_candidate_with_both_automations_and_its_history(hass: HomeAssistant):
    """The lamp and the switch behind it are one problem, and the automation whose steps do not name the
    lamp is still named, with when it runs."""
    [candidate] = await _map(hass, [_fight("light.hall", 70), _fight("switch.hall", 69)])
    assert candidate["fight"] == {"put_back": [{"first": "Hall Motion", "then": "Door Alert", "times": 70}],
                                  "times": 70, "seconds": 40, "also": ["switch.hall"]}
    assert [row["by"] for row in candidate["drivers"]] == ["Hall Motion", "Door Alert"]
    payload, _ids = control.control_payload([candidate])
    assert payload["items"][0]["history"] == {"days": 10, "usually_undone_after_seconds": 40, "undone": [
        {"changed_by": "Hall Motion", "put_back_by": "Door Alert", "times": 70}]}
    assert payload["items"][0]["drivers"][1]["when"] and "action" not in payload["items"][0]["drivers"][1]


async def test_a_fight_with_an_automation_the_review_may_not_read_is_left_out(hass: HomeAssistant):
    assert await _map(hass, [_fight("light.hall", 70)], frozenset({B})) == []
    assert await _map(hass, [], frozenset({"switch.hall"})) == []


def _answer(kind: str, by: list[str]) -> str:
    return json.dumps({"problems": [{"id": "c1", "kind": kind, "by": by, "severity": "high", "reason": "Both switch it."}]})


async def test_the_review_says_whether_a_fight_is_a_conflict_or_meant(hass: HomeAssistant):
    [candidate] = await _map(hass, [_fight("light.hall", 70)])
    ids, both = {"c1": candidate}, ["Hall Motion", "Door Alert"]
    [finding] = control.parse_control(_answer("conflict", both), ids) or []
    assert (finding.problem, finding.severity, finding.params) == ("control_fight", "high", {"times": 70, "days": 10})
    assert [row["holder"] for row in finding.evidence["drivers"]] == ["automation:a1", "automation:a2"]
    [meant] = control.parse_control(_answer("deliberate", both), ids) or []
    assert (meant.problem, meant.severity) == ("control_fight", "low")
    assert control.parse_control('{"problems": []}', ids) == []  # an ordinary pair
    # Only what the history shows can be called meant.
    del candidate["fight"]
    assert control.parse_control(_answer("deliberate", both), ids) == []
    [plain] = control.parse_control(_answer("conflict", both), ids) or []
    assert plain.problem == "control_conflict"


def test_a_new_count_is_no_change_for_an_ignored_fight():
    def sealed(times: int) -> Finding:
        return Finding("control", "control_fight", "medium", "entity", "light.hall", "Hall", params={"times": times, "days": 10}).seal()

    assert sealed(70).fingerprint == sealed(81).fingerprint


@pytest.mark.parametrize("fought", [True, False])
async def test_checking_again_keeps_a_fight_while_the_history_shows_it(hass: HomeAssistant, fought: bool):
    from unittest.mock import MagicMock

    candidate = {"entity_id": "light.hall", "drivers": [], **({"fight": {}} if fought else {})}
    ref = Finding("control", "control_fight", "medium", "entity", "light.hall", "").seal().ref
    with patch.object(scan_module, "prohibited_entities", AsyncMock(return_value=frozenset())), \
            patch.object(scan_module, "ScanContext", MagicMock()), \
            patch.object(scan_module, "control_map", AsyncMock(return_value=[candidate])):
        assert (ref in (await scan_module.check_section(hass, MagicMock(), MagicMock(), "control")).found) is fought
