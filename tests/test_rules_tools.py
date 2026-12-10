"""The guardrails on the dedicated write tools that act on one entity: calendars, notifications, to-do lists.

Each tool runs against a real Home Assistant service or entity with real rules: Read-only and
Hide leave the entity untouched, Confirm queues one approval that runs once approved.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.calendar import (
    DATA_COMPONENT, EVENT_END, EVENT_START, CalendarEntity, CalendarEntityFeature, CalendarEvent,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_mock_service

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="tools", access_key_hash="x", created_at=utcnow(), created_by="t",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN")
                                            for domain in ("calendar", "notify", "todo")}),
        **caps,
    )


async def _approve(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord):
    [approval] = data.store.get_pending_approvals()
    data.approvals_in_progress.add(approval["id"])
    return await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)


# --- calendar ------------------------------------------------------------------------


class _WritableCalendar(CalendarEntity):
    """A writable calendar entity that records every event it is asked to create."""

    _attr_supported_features = (
        CalendarEntityFeature.CREATE_EVENT | CalendarEntityFeature.UPDATE_EVENT | CalendarEntityFeature.DELETE_EVENT)

    def __init__(self) -> None:
        self.events: list[CalendarEvent] = []
        self.calls: list = []
        self.entity_id = "calendar.test"
        self._attr_unique_id = "calendar-test"

    @property
    def event(self):
        return self.events[0] if self.events else None

    async def async_get_events(self, hass: HomeAssistant, start_date, end_date):
        return [event for event in self.events
                if event.start_datetime_local < end_date and event.end_datetime_local > start_date]

    async def async_create_event(self, **kwargs):
        self.calls.append(("create", kwargs))
        self.events.append(CalendarEvent(**{
            ("start" if key == EVENT_START else "end" if key == EVENT_END else key): value
            for key, value in kwargs.items()}, uid=f"uid-{len(self.calls)}"))


_CREATE = {"entity_id": "calendar.test",
           "event": {"summary": "Appointment", "start": "2026-10-02", "end": "2026-10-03"}}


@pytest.fixture
async def calendar(hass: HomeAssistant) -> _WritableCalendar:
    entity = _WritableCalendar()
    assert await async_setup_component(hass, "calendar", {})
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    await hass.async_block_till_done()
    return entity


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_refused_calendar_gets_no_event(hass: HomeAssistant, calendar, mode):
    """A Read-only or hidden calendar is not written, and nothing waits for approval."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "calendar.test", mode)
    content, outcome, _ = await _call_tool("create_calendar_event", _CREATE, _key(cap_calendar_write="allow"), hass, data)
    assert outcome in {"denied", "not_found"}, content
    assert calendar.calls == []
    assert data.store.get_pending_approvals() == []


async def test_a_confirm_calendar_event_is_created_once_approved(hass: HomeAssistant, calendar):
    """A Confirm calendar holds the event for approval, and the approval creates it once."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "calendar.test", "confirm")
    key = _key(cap_calendar_write="allow")
    content, outcome, _ = await _call_tool("create_calendar_event", _CREATE, key, hass, data)
    assert outcome == "pending_approval", content
    assert calendar.calls == []
    content, outcome, _ = await _approve(hass, data, key)
    assert outcome == "allowed", content
    assert [call[0] for call in calendar.calls] == ["create"]


# --- notify ------------------------------------------------------------------------


@pytest.fixture
async def notify_entity(hass: HomeAssistant):
    calls = AsyncMock()
    hass.services.async_register("notify", "send_message", calls)
    er.async_get(hass).async_get_or_create("notify", "demo", "office", suggested_object_id="office_screen")
    hass.states.async_set("notify.office_screen", "unknown")
    return calls


@pytest.mark.parametrize("mode", [None, "read_only", "hide"])
async def test_a_refused_notify_entity_is_not_sent_to(hass: HomeAssistant, notify_entity, mode):
    """A notification to a Read-only or hidden notify entity is not sent; with no rule it is."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    if mode is not None:
        await data.rules.async_set(hass, "entities", "notify.office_screen", mode)
    content, outcome, _ = await _call_tool(
        "send_notification", {"target": "notify.office_screen", "message": "hi"}, _key(cap_notify="allow"), hass, data)
    assert (outcome == "allowed") is (mode is None), content
    assert notify_entity.await_count == (1 if mode is None else 0)
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize("mode", [None, "read_only", "hide"])
async def test_the_notify_domain_guardrail_also_holds_a_legacy_notify_service(hass: HomeAssistant, mode):
    """A legacy notify service has no entity, so the rule on the notify domain is the one that governs it."""
    data = _data(hass)
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    if mode is not None:
        await data.rules.async_set(hass, "domains", "notify", mode)
    content, outcome, _ = await _call_tool(
        "send_notification", {"target": "mobile_app_phone", "message": "hello"}, _key(cap_notify="allow"), hass, data)
    assert (len(calls), outcome == "allowed") == ((1, True) if mode is None else (0, False)), content
    assert data.store.get_pending_approvals() == []


async def test_a_confirm_notify_domain_has_a_person_review_the_phone_message(hass: HomeAssistant):
    data = _data(hass)
    calls = async_mock_service(hass, "notify", "mobile_app_phone")
    await data.rules.async_set(hass, "domains", "notify", "confirm")
    key = _key(cap_notify="allow")
    content, outcome, _ = await _call_tool(
        "send_notification", {"target": "mobile_app_phone", "message": "hello"}, key, hass, data)
    assert outcome == "pending_approval", content
    assert calls == []
    content, outcome, _ = await _approve(hass, data, key)
    assert outcome == "allowed", content
    assert len(calls) == 1


async def test_a_confirm_notify_entity_is_sent_to_once_approved(hass: HomeAssistant, notify_entity):
    """A Confirm notify entity holds the message for approval, and the approval sends it once."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "notify.office_screen", "confirm")
    key = _key(cap_notify="allow")
    content, outcome, _ = await _call_tool(
        "send_notification", {"target": "notify.office_screen", "message": "hi"}, key, hass, data)
    assert outcome == "pending_approval", content
    notify_entity.assert_not_awaited()
    content, outcome, _ = await _approve(hass, data, key)
    assert outcome == "allowed", content
    assert notify_entity.await_count == 1


# --- to-do lists through call_service ---------------------------------------------


@pytest.mark.parametrize("mode", [None, "read_only", "hide"])
@pytest.mark.parametrize("pass_through", [False, True])
async def test_a_refused_todo_list_takes_no_item_through_call_service(hass: HomeAssistant, mode, pass_through):
    """call_service on a Read-only or hidden list adds nothing, for a scoped and a pass-through key; with no rule it adds."""
    er.async_get(hass).async_get_or_create("todo", "demo", "shopping", suggested_object_id="shopping")
    hass.states.async_set("todo.shopping", "0")
    calls = async_mock_service(hass, "todo", "add_item")
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    if mode is not None:
        await data.rules.async_set(hass, "entities", "todo.shopping", mode)
    key = _key()
    key.pass_through = pass_through
    content, outcome, _ = await _call_tool(
        "call_service", {"domain": "todo", "service": "add_item", "entity_id": "todo.shopping",
                         "service_data": {"item": "Milk"}}, key, hass, data, request_id="rid")
    assert (outcome == "allowed") is (mode is None), content
    assert len(calls) == (1 if mode is None else 0)
    assert data.store.get_pending_approvals() == []


@pytest.mark.fail_open("a guardrail lookup that raises while the approval diff is annotated")
async def test_a_failed_guardrail_lookup_does_not_stop_the_approval_diff(hass: HomeAssistant, monkeypatch):
    """The Confirm annotation only informs the reviewer, so its failure never blocks the gated call."""
    from custom_components.phoenix_mcp import tool_common

    _data(hass)

    def broken(*_args, **_kwargs):
        raise RuntimeError("lookup failed")

    monkeypatch.setattr(tool_common, "confirm_preview", broken)
    assert tool_common._rule_confirm_annotation(_key(), hass, [("light", "turn_on", ["light.lamp"])]) is None


# --- scripts and automations are judged when they are written -------------------------------


_UNLOCK_SCRIPT = {"alias": "Open up", "sequence": [{"action": "lock.unlock", "target": {"entity_id": "lock.front"}}]}
_WATCHING_SCRIPT = {"alias": "Watch", "sequence": [
    {"condition": "state", "entity_id": "lock.front", "state": "locked"}, {"action": "light.turn_on",
                                                                          "target": {"entity_id": "light.hall"}}]}


@pytest.fixture
def authoring_home(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("script: !include scripts.yaml\nautomation: !include automations.yaml\n")
    (tmp_path / "scripts.yaml").write_text("{}\n")
    (tmp_path / "automations.yaml").write_text("[]\n")
    hass.services.async_register("script", "reload", lambda call: None)
    hass.services.async_register("automation", "reload", lambda call: None)
    for entity in ("lock.front", "light.hall"):
        er.async_get(hass).async_get_or_create(entity.split(".")[0], "hub", entity, suggested_object_id=entity.split(".")[1])
        hass.states.async_set(entity, "on")


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_script_cannot_be_written_to_call_an_entity_a_guardrail_refuses(hass: HomeAssistant, authoring_home, mode):
    """A saved script runs as Home Assistant, so the entities it calls are judged when it is written."""
    data = _data(hass)
    key = _key(cap_script_write="allow")
    await data.rules.async_set(hass, "entities", "lock.front", mode)
    content, outcome, _ = await _call_tool("create_script", {"script_id": "open_up", "config": _UNLOCK_SCRIPT}, key, hass, data)
    assert outcome == "denied", content
    assert "guardrails" in content["content"][0]["text"]
    assert data.store.get_pending_approvals() == []
    assert "open_up" not in (hass.config.path("scripts.yaml") and open(hass.config.path("scripts.yaml")).read())


async def test_a_script_calling_a_confirm_entity_waits_for_a_person_and_a_condition_is_not_a_call(hass: HomeAssistant, authoring_home):
    data = _data(hass)
    key = _key(cap_script_write="allow")
    await data.rules.async_set(hass, "entities", "lock.front", "confirm")
    content, outcome, _ = await _call_tool("create_script", {"script_id": "open_up", "config": _UNLOCK_SCRIPT}, key, hass, data)
    assert outcome == "pending_approval", content
    # Reading a Read-only lock in a condition reaches nothing, so it needs no review.
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    content, outcome, _ = await _call_tool("create_script", {"script_id": "watch", "config": _WATCHING_SCRIPT}, key, hass, data)
    assert outcome == "allowed", content


async def test_an_automation_and_an_edit_are_judged_the_same_way_and_an_existing_call_is_not_judged_again(
        hass: HomeAssistant, authoring_home):
    data = _data(hass)
    key = _key(cap_automation_write="allow", cap_script_write="allow")
    automation = {"alias": "Night", "triggers": [{"trigger": "time", "at": "23:00:00"}],
                  "actions": [{"action": "lock.lock", "target": {"entity_id": "lock.front"}}]}
    content, outcome, _ = await _call_tool("create_automation", {"config": automation}, key, hass, data)
    assert outcome == "allowed", content
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    content, outcome, _ = await _call_tool("create_automation", {"config": {**automation, "alias": "Night 2"}}, key, hass, data)
    assert outcome == "denied", content
    # A script already calling the entity may be edited around the call.
    from custom_components.phoenix_mcp.tools.authoring import _authored_guardrails

    edited = {**_UNLOCK_SCRIPT, "alias": "Renamed"}
    assert (await _authored_guardrails(hass, key, "script", None, edited, current=_UNLOCK_SCRIPT)) == (None, [])
    refusal, _held = await _authored_guardrails(hass, key, "script", None, edited, current=None)
    assert refusal and "guardrails" in refusal


@pytest.fixture
def stored_script(hass: HomeAssistant, authoring_home, tmp_path):
    """A script stored in scripts.yaml that unlocks a door, and the entity Home Assistant runs it as."""
    import yaml

    (tmp_path / "scripts.yaml").write_text(yaml.safe_dump({"open_up": _UNLOCK_SCRIPT}))
    er.async_get(hass).async_get_or_create("script", "script", "open_up", suggested_object_id="open_up")
    hass.states.async_set("script.open_up", "off", {"friendly_name": "Open up"})
    return async_mock_service(hass, "script", "turn_on")


_RUN_SCRIPT = {"service": {"domain": "script", "name": "turn_on"}, "targets": [{"kind": "entity", "ids": ["script.open_up"]}]}


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_an_agent_cannot_start_a_stored_script_whose_steps_call_an_entity_a_guardrail_refuses(
        hass: HomeAssistant, stored_script, mode):
    """The rules as they are now judge the steps of a script when it is started, not only when it was saved."""
    data = _data(hass)
    key = _key(pass_through=True)
    content, outcome, _ = await _call_tool("call_service", _RUN_SCRIPT, key, hass, data)
    assert outcome == "allowed", content
    assert len(stored_script) == 1
    await data.rules.async_set(hass, "entities", "lock.front", mode)
    content, outcome, _ = await _call_tool("call_service", _RUN_SCRIPT, key, hass, data)
    assert outcome == "denied", content
    assert len(stored_script) == 1


async def test_starting_a_stored_script_that_calls_a_confirm_entity_waits_for_a_person_and_runs_the_script_once(
        hass: HomeAssistant, stored_script):
    data = _data(hass)
    key = _key(pass_through=True)
    await data.rules.async_set(hass, "entities", "lock.front", "confirm")
    content, outcome, _ = await _call_tool("call_service", _RUN_SCRIPT, key, hass, data)
    assert outcome == "pending_approval", content
    assert stored_script == []
    content, outcome, _ = await _approve(hass, data, key)
    assert outcome == "allowed", content
    assert len(stored_script) == 1
    assert [entity for call in stored_script for entity in ([call.data["entity_id"]] if isinstance(call.data["entity_id"], str) else call.data["entity_id"])] == ["script.open_up"]


async def test_a_script_whose_target_is_decided_while_it_runs_needs_a_person_even_with_no_guardrail(
        hass: HomeAssistant, authoring_home):
    data = _data(hass)
    key = _key(cap_script_write="allow")
    dynamic = {"alias": "Any", "sequence": [{"action": "light.turn_on", "target": {"entity_id": "{{ target }}"}}]}
    content, outcome, _ = await _call_tool("create_script", {"script_id": "any_light", "config": dynamic}, key, hass, data)
    assert outcome == "pending_approval", content
    # "all" is decided at run time as well, and a call whose target is written out is not.
    every = {"alias": "Every", "sequence": [{"action": "light.turn_off", "target": {"entity_id": "all"}}]}
    content, outcome, _ = await _call_tool("create_script", {"script_id": "every_light", "config": every}, key, hass, data)
    assert outcome == "pending_approval", content
    # Editing around a call the script already holds asks for nothing new.
    from custom_components.phoenix_mcp.rules_gate import authored_guardrails

    assert await authored_guardrails(hass, key, [("script", {**dynamic, "alias": "Renamed"})], [("script", dynamic)]) == (None, [])
    literal = {"alias": "Hall", "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}]}
    content, outcome, _ = await _call_tool("create_script", {"script_id": "hall_light", "config": literal}, key, hass, data)
    assert outcome == "allowed", content


@pytest.mark.parametrize("tool", ["edit_script", "delete_script"])
@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_guardrail_on_a_script_stops_an_agent_changing_or_deleting_it(
        hass: HomeAssistant, stored_script, tool, mode):
    """Read-only means the agent cannot change it, which includes the script's own stored steps."""
    data = _data(hass)
    key = _key(cap_script_write="allow")
    read = await _call_tool("get_script", {"script_id": "open_up"}, key, hass, data)
    args = {"script_id": "open_up", "expected_hash": json.loads(read[0]["content"][0]["text"])["content_hash"],
            "config": {**_WATCHING_SCRIPT}} if tool == "edit_script" else {"script_id": "open_up"}
    await data.rules.async_set(hass, "entities", "script.open_up", mode)
    content, outcome, _ = await _call_tool(tool, args, key, hass, data)
    assert outcome == "denied", content
    assert "guardrails" in content["content"][0]["text"].lower()
    assert data.store.get_pending_approvals() == []


async def test_a_confirm_guardrail_on_a_script_has_a_person_approve_deleting_it(hass: HomeAssistant, stored_script):
    data = _data(hass)
    key = _key(cap_script_write="allow")
    await data.rules.async_set(hass, "entities", "script.open_up", "confirm")
    content, outcome, _ = await _call_tool("delete_script", {"script_id": "open_up"}, key, hass, data)
    assert outcome == "pending_approval", content
