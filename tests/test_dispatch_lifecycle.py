"""Real HTTP and dispatcher regressions for abandoned reviews, authority loss after writes and unknown-outcome barriers."""
from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import TestClient, TestServer
import pytest

from tests.runtime_fixtures import patch_readers
from homeassistant.setup import async_setup_component
from homeassistant.helpers import entity_registry as er

from custom_components.phoenix_mcp import agent_turn, agent_chat_views, mcp_transport, service_targets, tool_catalog, tool_dispatch
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm import provider_claude as llm_provider_claude
from custom_components.phoenix_mcp.tools import service as service_tools
from custom_components.phoenix_mcp.admin.approvals import PhoenixAdminApprovalApproveView
from custom_components.phoenix_mcp.approvals import async_create_pending_approval, get_approval
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.request_authority import check_request_authority
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore


async def _environment(hass):
    store = AccessKeyStore(hass, AsyncMock())
    access_key, raw = await store.async_create_access_key("lifecycle", "admin", rate_limit_requests=0)
    access_key.pass_through = True
    access_key.cap_restart = "confirm"
    access_key.cap_physical_control = "allow"
    data = PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog())
    hass.data[DOMAIN] = data
    return data, access_key, raw


@pytest.mark.parametrize("claimed", [False, True])
async def test_actual_task_cancellation_resolves_only_unclaimed_review(hass, claimed):
    data, access_key, _ = await _environment(hass)
    record = await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
        tool_name="restart_ha", cap_name="cap_restart", args={}, diff={}, request_id="turn")
    if claimed:
        # A durable claim must survive even if no live claim remains in memory.
        pending = data.store.get_pending_approvals()
        pending[0]["execution_started_at"] = record.created_at.isoformat()
        data.store.set_pending_approvals(pending)
    task = asyncio.create_task(agent_turn._await_agent_approval(hass, data, record.id, asyncio.Event(), 60))
    await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert get_approval(data.store, record.id).status == ("pending" if claimed else "cancelled")


@pytest.mark.parametrize("handler_cancellation", [True, False])
async def test_real_chat_disconnect_cancels_approval(hass, hass_access_token, socket_enabled, handler_cancellation):
    assert await async_setup_component(hass, "http", {})
    data, access_key, _ = await _environment(hass)
    view = agent_chat_views.PhoenixAgentCliChatView()
    view.hass = hass
    hass.http.register_view(view)
    cfg = llm_accounts.ProviderConfig("claude", "fixture-model", "http://example.invalid", "fixture-key")
    store = MagicMock()
    store.resolve.return_value = cfg
    provider = llm_provider_claude.ClaudeProvider(cfg)
    async def stream(*args, **kwargs):
        yield {"type": llm_base.EV_TOOL, "id": "call", "name": "restart_ha", "input": {}}
        yield {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {
            "role": "assistant", "content": [{"type": "tool_use", "id": "call", "name": "restart_ha", "input": {}}]}}
    provider.stream_turn = stream
    server = TestServer(hass.http.app, handler_cancellation=handler_cancellation)
    client = TestClient(server, headers={"Authorization": f"Bearer {hass_access_token}"})
    await client.start_server()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch("custom_components.phoenix_mcp.agent_chat_views.AGENT_CHAT_HEARTBEAT_SECONDS", 0.02):
        try:
            response = await client.post(view.url, json={"access_key_id": access_key.id, "instance_id": "fixture", "user": "restart"})
            assert response.status == 200
            async with asyncio.timeout(3):
                buffer = ""
                async for chunk in response.content.iter_any():
                    buffer += chunk.decode()
                    if "event: approval_required" in buffer:
                        break
            assert "event: approval_required" in buffer
            record = data.store.get_pending_approvals()[0]
            response.close()
            async with asyncio.timeout(3):
                while get_approval(data.store, record["id"]).status == "pending":
                    await asyncio.sleep(0.01)
            assert get_approval(data.store, record["id"]).status == "cancelled"
        finally:
            await client.close()


@pytest.mark.parametrize("failing_frame", [b"event: tool_result", b"event: messages", b"event: done"])
async def test_interrupted_delivery_through_the_view_keeps_the_barrier(
    hass, hass_access_token, socket_enabled, failing_frame,
):
    """Until `done` is written the user may not have the result, so the write stays uncertain."""
    from aiohttp import web

    assert await async_setup_component(hass, "http", {})
    data, access_key, _ = await _environment(hass)
    view = agent_chat_views.PhoenixAgentCliChatView()
    view.hass = hass
    hass.http.register_view(view)
    cfg = llm_accounts.ProviderConfig("claude", "fixture-model", "http://example.invalid", "fixture-key")
    store = MagicMock()
    store.resolve.return_value = cfg
    provider = llm_provider_claude.ClaudeProvider(cfg)
    rounds = iter([
        [{"type": llm_base.EV_TOOL, "id": "call", "name": "call_service", "input": {}},
         {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {
             "role": "assistant", "content": [{"type": "tool_use", "id": "call", "name": "call_service", "input": {}}]}}],
        [{"type": llm_base.EV_TEXT, "text": "Done."},
         {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {"role": "assistant", "content": "Done."}}],
    ])

    async def stream(*args, **kwargs):
        for event in next(rounds):
            yield event
    provider.stream_turn = stream
    dispatch = AsyncMock(return_value=({"result": {"content": []}}, "call_service", "call_service", "allowed"))
    write = web.StreamResponse.write

    async def leaving_client(self, chunk):
        if chunk.startswith(failing_frame):
            raise ConnectionResetError
        return await write(self, chunk)
    server = TestServer(hass.http.app)
    client = TestClient(server, headers={"Authorization": f"Bearer {hass_access_token}"})
    await client.start_server()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch), \
         patch.object(web.StreamResponse, "write", leaving_client):
        try:
            response = await client.post(view.url, json={"access_key_id": access_key.id, "instance_id": "fixture", "user": "go"})
            assert response.status == 200
            async with asyncio.timeout(5):
                await response.read()
        finally:
            await client.close()
    dispatch.assert_awaited_once()
    assert data.agent_recovery.blocks(access_key.id)


@pytest.mark.parametrize("handler_cancellation", [True, False])
async def test_client_leaving_right_after_done_keeps_the_turn_finished(
    hass, hass_access_token, socket_enabled, handler_cancellation,
):
    """Home Assistant cancels the handler on disconnect; work after `done` must still settle."""
    assert await async_setup_component(hass, "http", {})
    data, access_key, _ = await _environment(hass)
    data.store.get_settings().conversation_log_enabled = True
    data.conversations.configure(data.store.get_settings())
    view = agent_chat_views.PhoenixAgentCliChatView()
    view.hass = hass
    hass.http.register_view(view)
    cfg = llm_accounts.ProviderConfig("claude", "fixture-model", "http://example.invalid", "fixture-key")
    store = MagicMock()
    store.resolve.return_value = cfg
    provider = llm_provider_claude.ClaudeProvider(cfg)
    rounds = iter([
        [{"type": llm_base.EV_TOOL, "id": "call", "name": "call_service", "input": {}},
         {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {
             "role": "assistant", "content": [{"type": "tool_use", "id": "call", "name": "call_service", "input": {}}]}}],
        [{"type": llm_base.EV_TEXT, "text": "Done."},
         {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {"role": "assistant", "content": "Done."}}],
    ])

    async def stream(*args, **kwargs):
        for event in next(rounds):
            yield event
    provider.stream_turn = stream
    dispatch = AsyncMock(return_value=({"result": {"content": []}}, "call_service", "call_service", "allowed"))
    release = data.agent_recovery.complete_turn

    async def slow_release(turn):
        # Holds the post-turn work open so the client's hang-up lands inside it.
        await asyncio.sleep(0.3)
        await release(turn)
    server = TestServer(hass.http.app, handler_cancellation=handler_cancellation)
    client = TestClient(server, headers={"Authorization": f"Bearer {hass_access_token}"})
    await client.start_server()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch), \
         patch.object(data.agent_recovery, "complete_turn", slow_release):
        try:
            response = await client.post(view.url, json={"access_key_id": access_key.id, "instance_id": "fixture", "user": "go"})
            assert response.status == 200
            buffer = ""
            async with asyncio.timeout(3):
                async for chunk in response.content.iter_any():
                    buffer += chunk.decode()
                    if "event: done\ndata:" in buffer and buffer.endswith("\n\n"):
                        break
            response.close()
            await asyncio.sleep(0.6)
        finally:
            await client.close()
    dispatch.assert_awaited_once()
    assert not data.agent_recovery.blocks(access_key.id)
    assert data.conversations.query()["entries"][0]["status"] == "completed"
    assert data.routing_statistics.surfaces["chat"]["outcomes"]["cancelled"] == 0


@pytest.fixture
async def lifecycle_http(hass, hass_client_no_auth):
    assert await async_setup_component(hass, "http", {})
    data, access_key, raw = await _environment(hass)
    er.async_get(hass).async_get_or_create("light", "test", "lifecycle", suggested_object_id="lifecycle")
    hass.states.async_set("light.lifecycle", "off")
    for cls in (*mcp_transport.ALL_MCP_VIEWS, PhoenixAdminApprovalApproveView):
        view = cls()
        view.hass = hass
        hass.http.register_view(view)
    client = await hass_client_no_auth()
    headers = {"Authorization": f"Bearer {raw}"}
    response = await client.post("/api/phoenix-mcp", headers=headers, json={
        "jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "fixture", "version": "1"}}})
    assert response.status == 200
    session = response.headers["Mcp-Session-Id"]
    headers["Mcp-Session-Id"] = session
    response = await client.post("/api/phoenix-mcp", headers=headers,
        json={"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert response.status == 202
    client.session.headers["Mcp-Session-Id"] = session
    return client, data, access_key, raw


@pytest.mark.parametrize("era,batch", [("legacy", False), ("legacy", True), ("modern", False)])
async def test_real_json_disconnect_preserves_only_legacy_dispatch(hass, socket_enabled, era, batch):
    """Closing the real HTTP connection detaches legacy work but cancels modern work."""
    assert await async_setup_component(hass, "http", {})
    data, _, raw = await _environment(hass)
    view = mcp_transport.PhoenixMcpView()
    view.hass = hass
    hass.http.register_view(view)
    client = TestClient(TestServer(hass.http.app, handler_cancellation=True))
    await client.start_server()
    headers = {"Authorization": f"Bearer {raw}", "Accept": "application/json"}
    entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    effects = []

    async def dispatch(method, msg_id, *args, **kwargs):
        entered.set()
        try:
            await release.wait()
            effects.append(method)
            return tool_dispatch._jsonrpc_result(msg_id, {}), method, "fixture", "allowed"
        finally:
            finished.set()

    try:
        if era == "legacy":
            response = await client.post(view.url, headers=headers, json={
                "jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {
                    "protocolVersion": "2025-03-26", "capabilities": {},
                    "clientInfo": {"name": "disconnect-test", "version": "1"}}})
            assert response.status == 200
            headers["Mcp-Session-Id"] = response.headers["Mcp-Session-Id"]
            await response.read()
            response = await client.post(view.url, headers=headers, json={
                "jsonrpc": "2.0", "method": "notifications/initialized"})
            assert response.status == 202
            await response.read()
        # 2026-07-28 has no ping, so the modern era probes with tools/list.
        method = "tools/list" if era == "modern" else "ping"
        body = {"jsonrpc": "2.0", "id": 7, "method": method, "params": {}}
        if era == "modern":
            headers.update({"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": method})
            body["params"] = {"_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            }}
        with patch.object(tool_dispatch, "_dispatch_mcp_authorized", side_effect=dispatch):
            pending = asyncio.create_task(client.post(view.url, headers=headers, json=[body] if batch else body))
            async with asyncio.timeout(3):
                await entered.wait()
            pending.cancel()
            with pytest.raises(asyncio.CancelledError):
                await pending
            if era == "modern":
                async with asyncio.timeout(3):
                    await finished.wait()
                assert effects == []
            else:
                # Let aiohttp observe the socket closure before permitting completion.
                await asyncio.sleep(0.05)
                assert not finished.is_set()
                release.set()
                async with asyncio.timeout(3):
                    await finished.wait()
                assert effects == ["ping"]
    finally:
        release.set()
        await client.close()


def _write(msg_id=1):
    return {"jsonrpc": "2.0", "id": msg_id, "method": "tools/call", "params": {
        "name": "call_service", "arguments": {"service": {"domain": "light", "name": "toggle"},
        "targets": [{"kind": "entity", "ids": ["light.lifecycle"]}]}}}


async def test_executed_write_receipt_survives_permission_change(lifecycle_http, hass):
    client, data, access_key, raw = lifecycle_http
    effects = []
    async def service(call):
        effects.append(call.data)
        access_key.settings_version += 1
    hass.services.async_register("light", "toggle", service)
    response = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write())
    body = await response.json()
    assert len(effects) == 1, body
    assert "Do not repeat" in json.dumps(body)
    assert "Retry with" not in json.dumps(body)
    assert "result" in body
    rows = data.audit.query()
    receipt = next(row for row in rows if row.method == "call_service")
    assert receipt.outcome == "allowed"
    assert json.loads(receipt.payload)["result_withheld"] is True
    assert not any(row.method == "tools/call" and row.outcome == "denied" for row in rows)


async def test_unknown_write_retains_barrier_and_refuses_repeat(lifecycle_http, hass):
    client, data, access_key, raw = lifecycle_http
    effects = []
    # The executor may lose authority before it can return its receipt.
    async def handler(*args, **kwargs):
        effects.append("effect")
        access_key.settings_version += 1
        check_request_authority()
    with patch.dict(tool_catalog._TOOL_HANDLERS, {"call_service": (handler, (), {})}):
        first = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write())
        body = await first.json()
        assert "may already" in json.dumps(body)
        assert "Do not repeat" in json.dumps(body)
        second = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write(2))
        assert "earlier agent action" in json.dumps(await second.json())
    assert effects == ["effect"]
    assert data.agent_recovery.blocks(access_key.id)
    assert any(row.method == "authority/changed" and row.outcome == "unknown" for row in data.audit.query())


@pytest.mark.parametrize("service_error", ["authority", "integration"])
async def test_real_service_uncertain_effect_retains_barrier(lifecycle_http, hass, service_error):
    from homeassistant.exceptions import HomeAssistantError

    client, data, access_key, raw = lifecycle_http
    effects = []

    async def service(call):
        effects.append(call.data)
        access_key.settings_version += 1
        if service_error == "authority":
            check_request_authority()
        raise HomeAssistantError("private-integration-failure")

    hass.services.async_register("light", "toggle", service)
    first = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write())
    body = await first.json()
    assert "may already" in json.dumps(body)
    assert "No action was executed" not in json.dumps(body)
    assert "private-integration-failure" not in json.dumps(body)
    assert data.agent_recovery.blocks(access_key.id)
    second = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write(2))
    assert "earlier agent action" in json.dumps(await second.json())
    assert len(effects) == 1


async def test_buffered_batch_write_keeps_receipt_when_later_read_loses_authority(lifecycle_http, hass):
    client, data, access_key, raw = lifecycle_http
    calls = AsyncMock()
    hass.services.async_register("light", "toggle", calls)
    async def delayed_read(*args, **kwargs):
        access_key.settings_version += 1
        return {"content": [{"type": "text", "text": "private-stale-result"}]}, "allowed", "sensor.lifecycle"
    batch = [_write(), {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "get_state", "arguments": {"entity_id": "light.lifecycle", "projection": {"kind": "compact"}}}}]
    with patch.dict(tool_catalog._TOOL_HANDLERS, {"get_state": (delayed_read, (), {})}):
        response = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=batch)
    result = await response.json()
    calls.assert_awaited_once()
    assert "Do not repeat" in json.dumps(result[0])
    assert "result" in result[0] and "error" in result[1]
    assert "private-stale-result" not in json.dumps(result)


async def test_inline_approved_effect_keeps_receipt_after_policy_edit(lifecycle_http, hass, hass_access_token):
    client, data, access_key, raw = lifecycle_http
    access_key.cap_physical_control = "confirm"
    access_key.confirm_inline_wait_seconds = 3
    er.async_get(hass).async_get_or_create("cover", "test", "lifecycle", suggested_object_id="lifecycle")
    hass.states.async_set("cover.lifecycle", "closed")
    sink = AsyncMock()
    hass.services.async_register("cover", "open_cover", sink)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
        "name": "call_service", "arguments": {"service": {"domain": "cover", "name": "open_cover"},
        "targets": [{"kind": "entity", "ids": ["cover.lifecycle"]}]}}}
    request = asyncio.create_task(client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=body))
    async with asyncio.timeout(2):
        while not data.store.get_pending_approvals():
            await asyncio.sleep(0.01)
    approval_id = data.store.get_pending_approvals()[0]["id"]
    access_key.cap_physical_control = "allow"
    access_key.settings_version += 1
    accepted = await client.post(f"/api/phoenix-mcp/admin/approvals/{approval_id}/approve",
        headers={"Authorization": f"Bearer {hass_access_token}"}, json={})
    assert accepted.status == 200, await accepted.text()
    response = await request
    result = await response.json()
    sink.assert_awaited_once()
    assert "Do not repeat" in json.dumps(result)
    assert "result" in result
    assert not data.agent_recovery.blocks(access_key.id)


async def test_an_approved_action_that_outlives_the_wait_is_approved_and_goes_on(lifecycle_http, hass, hass_access_token):
    """Approval records what it started, which then finishes in Home Assistant."""
    client, data, access_key, _ = lifecycle_http
    access_key.cap_physical_control = "confirm"
    er.async_get(hass).async_get_or_create("cover", "test", "lifecycle", suggested_object_id="lifecycle")
    hass.states.async_set("cover.lifecycle", "closed")
    finish, finished = asyncio.Event(), asyncio.Event()

    async def slow(_call):
        await finish.wait()
        finished.set()
    hass.services.async_register("cover", "open_cover", slow)
    _, outcome, _ = await tool_dispatch._call_tool(
        "call_service", {"service": {"domain": "cover", "name": "open_cover"},
                         "targets": [{"kind": "entity", "ids": ["cover.lifecycle"]}]}, access_key, hass, data)
    assert outcome == "pending_approval"
    approval_id = data.store.get_pending_approvals()[0]["id"]
    with patch.object(service_tools, "PROXY_TIMEOUT_SECONDS", 0.05):
        accepted = await client.post(f"/api/phoenix-mcp/admin/approvals/{approval_id}/approve",
            headers={"Authorization": f"Bearer {hass_access_token}"}, json={})
    assert accepted.status == 200 and "continues" in await accepted.text()
    assert get_approval(data.store, approval_id).status == "approved"
    finish.set()
    async with asyncio.timeout(3):
        await finished.wait()


async def test_cancel_before_approval_emission_cleans_saved_review(hass):
    data, access_key, _ = await _environment(hass)
    pending_created = asyncio.Event()
    async def dispatch(*args, request_id, **kwargs):
        await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="restart_ha", cap_name="cap_restart", args={}, diff={}, request_id=request_id)
        pending_created.set()
        await asyncio.Event().wait()
    with patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch):
        task = asyncio.create_task(agent_turn._run_tool_batch(
            [{"id": "call", "name": "restart_ha", "input": {}}], hass=hass, data=data,
            access_key_id=access_key.id, client_ip="agentcli", base_url="", emit=AsyncMock(), cancel=asyncio.Event()))
        await asyncio.wait_for(pending_created.wait(), 2)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert data.store.get_pending_approvals()[0]["status"] == "cancelled"


async def test_unknown_receipt_never_persists_caller_tool_text(hass):
    data, access_key, _ = await _environment(hass)
    await data.agent_recovery.retain_unknown(access_key.id, "private-caller-label" * 10000, "unknown")
    await data.agent_recovery.retain_unknown(access_key.id, "call_service", "known")
    rows = {row["request_id"]: row for row in data.agent_recovery.records(access_key.id)}
    assert rows["unknown"]["tool"] == "unknown_tool"
    assert rows["known"]["tool"] == "call_service"


@pytest.mark.parametrize("surface", ["http", "agent"])
async def test_service_authority_loss_before_dispatch_has_no_unknown_barrier(lifecycle_http, hass, monkeypatch, surface):
    from custom_components.phoenix_mcp.agent_dispatch import dispatch_agent_tool
    client, data, access_key, raw = lifecycle_http
    calls = AsyncMock()
    hass.services.async_register("light", "toggle", calls)
    original = service_targets.unsupported_secondary_targets
    checks = 0

    async def change(*args, **kwargs):
        nonlocal checks
        checks += 1
        if checks == 2:
            access_key.settings_version += 1
        return await original(*args, **kwargs)

    monkeypatch.setattr(service_tools, "unsupported_secondary_targets", change)
    if surface == "http":
        response = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write())
        assert response.status == 200
        body = await response.json()
    else:
        body, _, _, _ = await dispatch_agent_tool(tool_dispatch._dispatch_mcp, hass=hass, data=data, access_key=access_key,
            name="call_service", arguments=_write()["params"]["arguments"], tool_id=1, request_id="prepare",
            client_ip="agentcli", base_url="")
    assert checks == 2
    assert "No action was executed" in json.dumps(body)
    calls.assert_not_awaited()
    assert not data.agent_recovery.blocks(access_key.id)


@pytest.mark.parametrize("status", ["rejected", "cancelled"])
async def test_inline_refusal_after_authority_change_does_not_claim_dispatch(lifecycle_http, hass, status):
    client, data, access_key, raw = lifecycle_http
    access_key.cap_physical_control = "confirm"
    access_key.confirm_inline_wait_seconds = 3
    er.async_get(hass).async_get_or_create("cover", "test", "held", suggested_object_id="held")
    hass.states.async_set("cover.held", "closed")
    calls = AsyncMock()
    hass.services.async_register("cover", "open_cover", calls)
    body = _write()
    body["params"]["arguments"] = {"service": {"domain": "cover", "name": "open_cover"}, "targets": [{"kind": "entity", "ids": ["cover.held"]}]}
    request = asyncio.create_task(client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=body))
    async with asyncio.timeout(2):
        while not data.store.get_pending_approvals():
            await asyncio.sleep(0.01)
    records = data.store.get_pending_approvals()
    records[0]["status"] = status
    data.store.set_pending_approvals(records)
    access_key.settings_version += 1
    if status == "cancelled":
        data.store.get_settings().kill_switch = True
    hass.bus.async_fire(f"{DOMAIN}_approval_resolved", {"approval_id": records[0]["id"]})
    response = await request
    assert "No action was executed" in json.dumps(await response.json())
    calls.assert_not_awaited()
    assert not data.agent_recovery.blocks(access_key.id)


async def test_authority_recovery_double_fault_keeps_json_response_and_barrier(lifecycle_http, hass):
    client, data, access_key, raw = lifecycle_http
    effects = []
    async def handler(*args, **kwargs):
        effects.append("started")
        access_key.settings_version += 1
        check_request_authority()
    data.agent_recovery._store = AsyncMock()
    data.agent_recovery._store.async_save.side_effect = OSError("private-path-disk-full")
    with patch.dict(tool_catalog._TOOL_HANDLERS, {"call_service": (handler, (), {})}):
        response = await client.post("/api/phoenix-mcp", headers={"Authorization": f"Bearer {raw}"}, json=_write(72))
    assert response.status == 200
    body = await response.json()
    assert body["id"] == 72 and body["error"]["code"] == -32000
    assert "may already" in body["error"]["message"]
    assert "private-path" not in json.dumps(body) and "Traceback" not in json.dumps(body)
    assert effects == ["started"] and data.agent_recovery.blocks(access_key.id)


async def test_emit_failure_after_pending_review_still_closes_it(hass):
    data, access_key, _ = await _environment(hass)

    async def emit(event, payload):
        if event == "approval_required":
            raise ConnectionResetError("client gone")

    with pytest.raises(ConnectionResetError):
        await agent_turn._run_tool_batch(
            [{"id": "call", "name": "restart_ha", "input": {}}], hass=hass, data=data,
            access_key_id=access_key.id, client_ip="agentcli", base_url="", emit=emit, cancel=asyncio.Event())
    pending = data.store.get_pending_approvals()
    assert pending
    assert get_approval(data.store, pending[0]["id"]).status == "cancelled"


@pytest.mark.parametrize("refusal", ["stale_hash", "unknown_argument", "dispatcher_argument"])
async def test_agent_refusal_before_writing_leaves_no_barrier(hass, refusal):
    # A stale expected_hash refused pre-gate, an unknown argument refused by the
    # tool's own first check, and one refused by the dispatcher before any
    # handler runs. None could write, so the agent loop gets the error back with
    # no outcome to reconcile.
    from custom_components.phoenix_mcp.agent_dispatch import dispatch_agent_tool
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.ws_dispatch import async_get_lovelace_config, async_save_lovelace_config

    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    data, access_key, _ = await _environment(hass)
    access_key.cap_lovelace_write = "confirm"
    layout = {"views": [{"title": "V", "cards": [{"type": "markdown", "content": "a"}]}]}
    await async_save_lovelace_config(hass, None, layout)
    arguments = {"view_index": 0, "card_index": 0, "card": {"type": "markdown", "content": "b"},
                 # Read before someone else changed the dashboard.
                 "expected_hash": content_hash({"views": []})}
    if refusal == "unknown_argument":
        arguments.update(expected_hash=content_hash(layout), colour="red")
    name = "edit_dashboard_card"
    if refusal == "dispatcher_argument":
        name, arguments = "restart_ha", {"colour": "red"}
    body, _, _, outcome = await dispatch_agent_tool(
        tool_dispatch._dispatch_mcp, hass=hass, data=data, access_key=access_key, name=name,
        arguments=arguments, tool_id=1, request_id="refused", client_ip="agentcli", base_url="")
    assert outcome == "invalid_request"
    assert body["result"]["isError"] is True
    assert set(body["result"]) == {"content", "isError"}  # the marker adds nothing on the wire
    assert ("expected_hash no longer matches" in json.dumps(body)) is (refusal == "stale_hash")
    assert data.agent_recovery.records(access_key.id) == []
    assert not data.agent_recovery.blocks(access_key.id)
    assert not data.store.get_pending_approvals()
    assert await async_get_lovelace_config(hass, None) == layout


async def test_a_failure_home_assistant_reported_does_not_hold_the_key(hass):
    # An offline device must not stop a key until someone reconciles it.
    from custom_components.phoenix_mcp.agent_dispatch import dispatch_agent_tool
    from custom_components.phoenix_mcp.tool_common import _tool_reported_failure

    data, access_key, _ = await _environment(hass)

    async def handler(*args, **kwargs):
        return _tool_reported_failure("Home Assistant could not complete light.turn_on."), "invalid_request", "call_service"

    with patch.dict(tool_catalog._TOOL_HANDLERS, {"call_service": (handler, (), {})}):
        body, _, _, outcome = await dispatch_agent_tool(
            tool_dispatch._dispatch_mcp, hass=hass, data=data, access_key=access_key, name="call_service",
            arguments=_write()["params"]["arguments"], tool_id=1, request_id="reported",
            client_ip="agentcli", base_url="")
    assert outcome == "invalid_request"
    assert body["result"]["isError"] is True
    assert set(body["result"]) == {"content", "isError"}  # the marker adds nothing on the wire
    assert not data.agent_recovery.blocks(access_key.id)


@pytest.mark.parametrize("result", ["unmarked", "copied", "copied failure"])
async def test_agent_write_error_without_the_marker_keeps_the_barrier(hass, result):
    # A handler error after the handler ran may follow a partial write, and a
    # copy that drops the marker's type proves nothing either: both fail closed.
    from custom_components.phoenix_mcp.agent_dispatch import dispatch_agent_tool
    from custom_components.phoenix_mcp.agent_recovery import RecoveryRequired
    from custom_components.phoenix_mcp.tool_common import _tool_error, _tool_refused_before_write, _tool_reported_failure

    data, access_key, _ = await _environment(hass)
    text = "Failed to save dashboard config: connection lost."
    error = {"unmarked": _tool_error, "copied": _tool_refused_before_write, "copied failure": _tool_reported_failure}[result](text)
    error = dict(error)

    async def handler(*args, **kwargs):
        return error, "invalid_request", "call_service"

    with patch.dict(tool_catalog._TOOL_HANDLERS, {"call_service": (handler, (), {})}), \
            pytest.raises(RecoveryRequired):
        await dispatch_agent_tool(
            tool_dispatch._dispatch_mcp, hass=hass, data=data, access_key=access_key, name="call_service",
            arguments=_write()["params"]["arguments"], tool_id=1, request_id="uncertain",
            client_ip="agentcli", base_url="")
    assert data.agent_recovery.blocks(access_key.id)


async def test_a_write_that_may_have_run_keeps_its_audit_row_after_a_flood_of_junk(hass):
    """The request id of an uncertain write always finds its row, however much junk came first."""
    from custom_components.phoenix_mcp.audit import AUDIT_REFUSAL_ROWS_PER_WINDOW
    from custom_components.phoenix_mcp.tool_common import _tool_uncertain

    data, access_key, _ = await _environment(hass)
    for index in range(AUDIT_REFUSAL_ROWS_PER_WINDOW + 1):
        await tool_dispatch._dispatch_mcp("tools/call", index, {"name": "no_such_tool"}, access_key, hass, data,
                                          client_ip="203.0.113.1", base_url="", request_id=f"junk-{index}")

    async def handler(*args, **kwargs):
        return _tool_uncertain({"status": "partial", "retry_safe": False}), "invalid_request", "call_service"

    with patch.dict(tool_catalog._TOOL_HANDLERS, {"call_service": (handler, (), {})}):
        await tool_dispatch._dispatch_mcp("tools/call", 99, _write()["params"], access_key, hass, data,
                                          client_ip="203.0.113.1", base_url="", request_id="uncertain-write")
    (row,) = data.audit.query(request_id="uncertain-write")
    assert row.method == "call_service" and row.outcome == "invalid_request"
    assert "folded_refusals" not in (row.payload or "")
