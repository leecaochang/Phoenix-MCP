"""Phoenix-owned recovery presentation preserves durable and admin boundaries."""
import json
from unittest.mock import AsyncMock

import pytest
from homeassistant.setup import async_setup_component
from homeassistant.helpers import issue_registry as ir

from custom_components.phoenix_mcp.admin.changes import (
    PhoenixAdminAttentionView, PhoenixAdminAttentionReviewView,
)
from custom_components.phoenix_mcp.agent_recovery import AgentRecovery
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
from custom_components.phoenix_mcp.tools.calendar import CalendarWriteJournal


@pytest.fixture
async def attention_env(hass, hass_client, access_key_store):
    assert await async_setup_component(hass, "http", {})
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=AuditLog())
    hass.data[DOMAIN] = data
    access_key, _ = await access_key_store.async_create_access_key("Review access key", "admin")
    for cls in (PhoenixAdminAttentionView, PhoenixAdminAttentionReviewView):
        view = cls()
        view.hass = hass
        hass.http.register_view(view)
    return await hass_client(), data, access_key


async def test_review_requires_confirmation_and_inactive_action(attention_env, hass):
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "call_service", "request")
    path = "/api/phoenix-mcp/admin/attention/agent/request"
    assert (await client.get("/api/phoenix-mcp/admin/attention")).status == 200
    for body in ({}, {"checked_outcome": "true"}, {"checked_outcome": 1}):
        assert (await client.post(path, json=body)).status == 400
    assert (await client.post(path, json={"checked_outcome": True})).status == 409
    data.agent_recovery.interrupted("request")
    assert data.agent_recovery.blocks(access_key.id)
    response = await client.get("/api/phoenix-mcp/admin/attention")
    items = (await response.json())["items"]
    assert items[0]["access_key_name"] == "Review access key"
    assert items[0]["tool"] == "call_service" and "arguments" not in json.dumps(items)
    assert not ir.async_get(hass).issues
    data.store.get_settings().kill_switch = True
    assert (await client.post(path, json={"checked_outcome": True})).status == 200
    assert not data.agent_recovery.blocks(access_key.id)
    assert await (await client.get("/api/phoenix-mcp/admin/attention")).json() == {"items": []}
    assert (await client.post(path, json={"checked_outcome": True})).status == 409


async def test_failed_review_preserves_barrier_and_hides_exception(attention_env):
    client, data, access_key = attention_env
    data.agent_recovery._store = AsyncMock()
    await data.agent_recovery.begin(access_key.id, "call_service", "request")
    data.agent_recovery.interrupted("request")
    data.agent_recovery._store.async_save.side_effect = OSError("private credential")
    response = await client.post("/api/phoenix-mcp/admin/attention/agent/request", json={"checked_outcome": True})
    assert response.status == 503
    assert "private credential" not in await response.text()
    assert data.agent_recovery.blocks(access_key.id)


async def test_an_unreadable_rules_file_needs_attention_until_it_is_repaired(attention_env, hass):
    """An unreadable rules file is listed, cannot be marked reviewed, and leaves once the file is rewritten."""
    client, data, _access_key = attention_env
    assert await (await client.get("/api/phoenix-mcp/admin/attention")).json() == {"items": []}
    data.rules.unreadable = "The rules file at /config/.storage/private is corrupt."
    item = {"id": "rules", "kind": "rules_unreadable"}
    result = await (await client.get("/api/phoenix-mcp/admin/attention")).json()
    assert result == {"items": [item]}
    assert "private" not in json.dumps(result)
    assert (await client.post("/api/phoenix-mcp/admin/attention/rules_unreadable/rules",
                              json={"checked_outcome": True})).status == 404
    await data.rules.async_reset()
    assert await (await client.get("/api/phoenix-mcp/admin/attention")).json() == {"items": []}


async def test_calendar_and_rules_items_do_not_expose_payloads(attention_env, hass):
    """Calendar and unreadable-rules items carry no payload, and only calendar items can be reviewed."""
    client, data, access_key = attention_env
    data.calendar_writes = CalendarWriteJournal(hass)
    data.calendar_writes.records = [{"receipt_id": "r", "entity_id": "calendar.test", "access_key_id": access_key.id,
                                    "operation": "create", "created_at": "2026-10-03T00:00:00Z",
                                    "status": "outcome_unknown", "requested": {"summary": "private event"}}]
    data.calendar_writes.save = AsyncMock()
    data.rules.unreadable = "The rules file is corrupt."
    result = await (await client.get("/api/phoenix-mcp/admin/attention")).json()
    assert {row["kind"] for row in result["items"]} == {"calendar", "rules_unreadable"}
    assert "private event" not in json.dumps(result)
    for kind in ("rules_unreadable", "bad"):
        assert (await client.post(f"/api/phoenix-mcp/admin/attention/{kind}/r", json={"checked_outcome": True})).status == 404
    data.calendar_writes.active.add("r")
    assert (await client.post("/api/phoenix-mcp/admin/attention/calendar/r", json={"checked_outcome": True})).status == 409
    data.calendar_writes.active.clear()
    assert (await client.post("/api/phoenix-mcp/admin/attention/calendar/r", json={"checked_outcome": True})).status == 200
    assert data.calendar_writes.records[0]["status"] == "reviewed"
    data.calendar_writes.save.assert_awaited_once()


async def test_an_interrupted_agent_calendar_write_is_listed_once(attention_env, hass):
    """The calendar item, which says what changed, stands for the agent row of the same call."""
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "create_calendar_event", "req-cal")
    data.agent_recovery.interrupted("req-cal")
    # An unresolved row blocks its key, so the unrelated call comes from another.
    other, _ = await data.store.async_create_access_key("Other access key", "admin")
    await data.agent_recovery.begin(other.id, "call_service", "req-other")
    data.agent_recovery.interrupted("req-other")
    data.calendar_writes = CalendarWriteJournal(hass)
    data.calendar_writes.records = [{"receipt_id": "r", "request_id": "req-cal", "entity_id": "calendar.test",
                                    "access_key_id": access_key.id, "operation": "create",
                                    "created_at": "2026-10-03T00:00:00Z", "status": "outcome_unknown", "requested": {}}]
    items = (await (await client.get("/api/phoenix-mcp/admin/attention")).json())["items"]
    assert [(row["kind"], row["id"]) for row in items] == [("agent", "req-other"), ("calendar", "r")]


async def test_reviewing_a_calendar_item_releases_the_same_calls_agent_row(attention_env, hass):
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "create_calendar_event", "req-cal")
    data.agent_recovery.interrupted("req-cal")
    data.calendar_writes = CalendarWriteJournal(hass)
    data.calendar_writes.records = [{"receipt_id": "r", "request_id": "req-cal", "entity_id": "calendar.test",
                                    "access_key_id": access_key.id, "operation": "create",
                                    "created_at": "2026-10-03T00:00:00Z", "status": "outcome_unknown", "requested": {}}]
    data.calendar_writes.save = AsyncMock()
    response = await client.post("/api/phoenix-mcp/admin/attention/calendar/r", json={"checked_outcome": True})
    assert response.status == 200
    assert not data.agent_recovery.blocks(access_key.id)
    assert await (await client.get("/api/phoenix-mcp/admin/attention")).json() == {"items": []}


@pytest.mark.parametrize("status", ["applied", "not_applied", "reviewed"])
async def test_an_agent_row_stays_listed_when_its_calendar_row_is_not(attention_env, hass, status):
    """A turn that failed after its calendar write must leave something to release."""
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "create_calendar_event", "req-cal")
    data.agent_recovery.interrupted("req-cal")
    data.calendar_writes = CalendarWriteJournal(hass)
    data.calendar_writes.records = [{"receipt_id": "r", "request_id": "req-cal", "entity_id": "calendar.test",
                                    "access_key_id": access_key.id, "operation": "create",
                                    "created_at": "2026-10-03T00:00:00Z", "status": status, "requested": {}}]
    items = (await (await client.get("/api/phoenix-mcp/admin/attention")).json())["items"]
    assert [(row["kind"], row["id"]) for row in items] == [("agent", "req-cal")]


async def test_unreadable_calendar_history_is_not_an_empty_list(attention_env, hass):
    client, data, _ = attention_env
    data.calendar_writes = CalendarWriteJournal(hass)
    data.calendar_writes.store.async_load = AsyncMock(side_effect=OSError("private storage"))
    result = await (await client.get("/api/phoenix-mcp/admin/attention")).json()
    assert result == {"items": [{"id": "calendar_storage", "kind": "calendar_storage"}]}


async def test_a_failed_audit_save_is_listed_until_a_save_works(attention_env):
    client, data, _ = attention_env
    data.audit.save_failed = True
    result = await (await client.get("/api/phoenix-mcp/admin/attention")).json()
    assert result == {"items": [{"id": "audit_storage", "kind": "audit_storage"}]}
    data.audit.save_failed = False
    assert await (await client.get("/api/phoenix-mcp/admin/attention")).json() == {"items": []}


async def test_unreadable_calendar_history_says_why_once_in_the_log(attention_env, hass, caplog):
    """The attention text points at the HA log, so the log must name the failing field."""
    client, data, _ = attention_env
    data.calendar_writes = CalendarWriteJournal(hass)
    record = {"receipt_id": "r1", "status": "applied", "entity_id": "calendar.home", "token_id": "old",
              "created_at": "2026-10-01T00:00:00+00:00", "recovery": "x", "operation": "create",
              "identity": {}, "requested": {}, "summary": "Dentist"}
    data.calendar_writes.store.async_load = AsyncMock(return_value={"records": [record]})
    for _ in range(2):
        await client.get("/api/phoenix-mcp/admin/attention")
    warnings = [r.getMessage() for r in caplog.records if "Calendar write history" in r.getMessage()]
    assert len(warnings) == 1 and "record 0 has no access_key_id" in warnings[0]
    assert "Dentist" not in warnings[0]


@pytest.mark.parametrize("admin", [False, True])
async def test_attention_is_ha_admin_only(hass, hass_client_no_auth, hass_access_token, hass_admin_user, admin):
    assert await async_setup_component(hass, "http", {})
    hass_admin_user.is_admin = admin
    store = await AccessKeyStore.async_create(hass)
    data = PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog())
    hass.data[DOMAIN] = data
    for cls in (PhoenixAdminAttentionView, PhoenixAdminAttentionReviewView):
        view = cls(); view.hass = hass; hass.http.register_view(view)
    client = await hass_client_no_auth()
    _, raw = await store.async_create_access_key("MCP", "admin")
    for path, method in (("/api/phoenix-mcp/admin/attention", "GET"), ("/api/phoenix-mcp/admin/attention/agent/r", "POST")):
        assert (await client.request(method, path, headers={"Authorization": f"Bearer {raw}"}, json={})).status == 401
        response = await client.request(method, path, headers={"Authorization": f"Bearer {hass_access_token}"}, json={})
        expected = (200 if method == "GET" else 400) if admin else 403
        assert response.status == expected


async def test_a_review_records_the_action_it_marked_reviewed(attention_env):
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "call_service", "request")
    data.agent_recovery.interrupted("request")
    response = await client.post("/api/phoenix-mcp/admin/attention/agent/request", json={"checked_outcome": True})
    assert response.status == 200
    row = data.audit.query(access_key_id="admin", limit=1)[0]
    assert json.loads(row.payload) == {"action": "mark_reviewed", "target": {"kind": "agent", "id": "request"}}

async def test_concurrent_reviews_only_acknowledge_once():
    import asyncio
    disk = AsyncMock()
    recovery = AgentRecovery(disk)
    await recovery.begin("access_key", "call_service", "r")
    recovery.interrupted("r")
    results = await asyncio.gather(recovery.reviewed("r"), recovery.reviewed("r"))
    assert sorted(results) == [False, True]


async def test_review_rechecks_admin_after_body_read(attention_env, hass_admin_user, monkeypatch):
    from custom_components.phoenix_mcp.admin import changes
    client, data, access_key = attention_env
    await data.agent_recovery.begin(access_key.id, "call_service", "request")
    data.agent_recovery.interrupted("request")
    async def changed_authority(*args):
        hass_admin_user.is_admin = False
        return {"checked_outcome": True}
    monkeypatch.setattr(changes, "_read_body", changed_authority)
    response = await client.post("/api/phoenix-mcp/admin/attention/agent/request", json={"checked_outcome": True})
    assert response.status == 403
    assert data.agent_recovery.blocks(access_key.id)
