"""The guardrails on the dedicated write tools that act on one entity: calendars, notifications, to-do lists.

Each tool runs against a real Home Assistant service or entity with real rules: Read-only and
Hide leave the entity untouched, Confirm queues one approval that runs once approved.
"""

from __future__ import annotations

import asyncio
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
