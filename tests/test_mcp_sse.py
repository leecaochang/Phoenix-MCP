"""Tests for the MCP endpoint's SSE response framing and progress notifications.

The single JSON-RPC response is delivered as a plain JSON body or one SSE `message`
event, chosen by the Accept header. The SSE path also writes a keepalive frame every
MCP_SSE_KEEPALIVE_SECONDS while the request is in flight, so a response held for
minutes by a confirm gate does not look like a dead connection, and carries
notifications/progress when the client asked for them.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.phoenix_mcp import mcp_transport, tool_common, tool_dispatch
from custom_components.phoenix_mcp.mcp_transport import _progress_token
from custom_components.phoenix_mcp.request_authority import AuthorityChangedError, request_authority

from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass
from tests.runtime_fixtures import FakeStream as _FakeStream, make_sse_request as _make_request, sse_view as _view, stream_patch as _stream_patch


async def _env(hass):
    """An access key, its raw token and Phoenix's data on a real hass."""
    access_key, raw = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    await prepare_mcp_hass(hass, data)
    return access_key, raw, data, hass


_PING = {"jsonrpc": "2.0", "id": 1, "method": "ping"}


class TestAcceptNegotiation:
    async def test_json_only_client_is_unchanged(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        resp = await _view(hass).post(_make_request(_PING, "application/json", raw))
        assert resp.content_type == "application/json"
        assert json.loads(resp.text)["id"] == 1

    async def test_sse_client_gets_one_message_event(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(
                _make_request(_PING, "application/json, text/event-stream", raw))
        assert stream.prepared and stream.eof
        assert stream.headers["Content-Type"] == "text/event-stream"
        assert stream.text.startswith("event: message\n")
        assert stream.messages() == [json.loads(
            json.dumps((await _dispatch_plain(hass, raw))))]

    async def test_sse_payload_is_identical_to_the_json_payload(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        plain = await _view(hass).post(_make_request(_PING, "application/json", raw))
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(_make_request(_PING, "text/event-stream", raw))
        assert stream.messages() == [json.loads(plain.text)]

    async def test_request_id_and_rate_limit_headers_ride_the_stream(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(_make_request(_PING, "text/event-stream", raw))
        assert stream.headers["X-Phoenix-Request-ID"]
        assert stream.headers["X-RateLimit-Limit"] == "60"
        assert "X-RateLimit-Remaining" in stream.headers

    async def test_notification_stays_a_bare_202_even_with_sse_accept(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            "text/event-stream", raw))
        assert resp.status == 202

    async def test_parse_error_stays_plain_json(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        req = _make_request({}, "text/event-stream", raw)
        chunks = [b"{not json", b""]
        req.content.read = AsyncMock(side_effect=lambda *_a: chunks.pop(0) if chunks else b"")
        req.content.at_eof = lambda: not chunks
        resp = await _view(hass).post(req)
        assert resp.content_type == "application/json"
        assert json.loads(resp.text)["error"]["code"] == -32700

    async def test_invalid_envelope_stays_plain_json(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 1, "method": 7}, "text/event-stream", raw))
        assert resp.content_type == "application/json"
        assert json.loads(resp.text)["error"]["code"] == -32600


async def _dispatch_plain(hass, raw):
    resp = await _view(hass).post(_make_request(_PING, "application/json", raw))
    return json.loads(resp.text)


class TestBatchOverSse:
    _BATCH = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
    ]

    async def test_batch_returns_one_frame_with_every_entry(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(_make_request(self._BATCH, "text/event-stream", raw))
        [payload] = stream.messages()
        assert [item["id"] for item in payload] == [1, 2]

    async def test_batch_matches_the_json_path(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        plain = await _view(hass).post(_make_request(self._BATCH, "application/json", raw))
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(_make_request(self._BATCH, "text/event-stream", raw))
        assert stream.messages() == [json.loads(plain.text)]

    async def test_all_notification_batch_stays_202(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        resp = await _view(hass).post(_make_request(
            [{"jsonrpc": "2.0", "method": "notifications/initialized"}],
            "text/event-stream", raw))
        assert resp.status == 202

    async def test_per_item_errors_survive_the_framing(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream):
            await _view(hass).post(_make_request(
                [{"jsonrpc": "2.0", "id": 1, "method": "ping"}, "garbage"],
                "text/event-stream", raw))
        [payload] = stream.messages()
        assert payload[1]["error"]["code"] == -32600


class TestBatchReplies:
    """The dispatcher replies to requests and malformed items, never to notifications."""

    @pytest.mark.parametrize(
        ("items", "expected"),
        [
            ([{"jsonrpc": "2.0", "id": 1, "method": "ping"}], True),
            ([{"jsonrpc": "2.0", "method": "notifications/initialized"}], False),
            ([{"jsonrpc": "2.0", "method": 7}], True),  # malformed no-id: -32600
            ([{"jsonrpc": "2.0", "method": "ping", "params": []}], False),  # positional notification
            ([{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": []}], True),
            (["garbage"], True),
            ([{"jsonrpc": "2.0", "id": 1, "result": {}}], False),  # a response object
            ([{"jsonrpc": "2.0", "method": "notifications/initialized"},
              {"jsonrpc": "2.0", "id": 2, "method": "ping"}], True),
        ],
    )
    async def test_the_dispatcher_replies_only_where_one_is_due(self, items, expected, hass):
        access_key, _raw, data, hass = await _env(hass)
        actual = await mcp_transport._dispatch_streamable_batch(
            items, access_key, hass, data, "127.0.0.1", base_url="http://h")
        assert bool(actual) is expected


class TestProgressToken:
    @pytest.mark.parametrize(
        ("params", "expected"),
        [
            ({"_meta": {"progressToken": "abc"}}, "abc"),
            ({"_meta": {"progressToken": 7}}, 7),
            ({"_meta": {"progressToken": True}}, None),  # bool is not an int here
            ({"_meta": {"progressToken": {"nested": 1}}}, None),
            ({"_meta": {"progressToken": ""}}, None),
            ({"_meta": "not-a-dict"}, None),
            ({}, None),
        ],
    )
    def test_extraction_is_tolerant(self, params, expected):
        assert _progress_token("tools/call", params) == expected

    def test_only_tool_calls_carry_progress(self):
        assert _progress_token("ping", {"_meta": {"progressToken": "abc"}}) is None


class TestKeepaliveAndProgress:
    """A slow dispatch must produce frames before the response frame."""

    def _slow_call(self, hass, seconds: float = 0.05):
        async def _slow(*_a, **_kw):
            tool_common._set_progress_status("Waiting for operator approval: call_service", total=99.0)
            await asyncio.sleep(seconds)
            return {"content": [{"type": "text", "text": "done"}]}, "allowed", "x"
        return patch.object(tool_dispatch, "_call_tool", side_effect=_slow)

    def _tool_call(self, meta: dict | None = None) -> dict:
        params: dict = {"name": "get_config", "arguments": {}}
        if meta is not None:
            params["_meta"] = meta
        return {"jsonrpc": "2.0", "id": 9, "method": "tools/call", "params": params}

    async def test_keepalive_comments_when_no_progress_token(self, monkeypatch, hass):
        monkeypatch.setattr(mcp_transport, "MCP_SSE_KEEPALIVE_SECONDS", 0.01)
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream), self._slow_call(hass):
            await _view(hass).post(_make_request(self._tool_call(), "text/event-stream", raw))
        assert stream.keepalives() >= 1
        assert not [m for m in stream.messages() if m.get("method") == "notifications/progress"]
        assert stream.messages()[-1]["id"] == 9

    async def test_progress_notifications_when_access_key_supplied(self, monkeypatch, hass):
        monkeypatch.setattr(mcp_transport, "MCP_SSE_KEEPALIVE_SECONDS", 0.01)
        _access_key, raw, _data, hass = await _env(hass)
        stream = _FakeStream()
        with _stream_patch(stream), self._slow_call(hass):
            await _view(hass).post(_make_request(
                self._tool_call({"progressToken": "p1"}), "text/event-stream", raw))
        progress = [m for m in stream.messages() if m.get("method") == "notifications/progress"]
        assert progress, "expected at least one progress notification"
        assert stream.keepalives() == 0  # a real frame keeps the connection warm
        first = progress[0]["params"]
        assert first["progressToken"] == "p1"
        assert first["total"] == 99.0
        assert "Waiting for operator approval" in first["message"]
        # Progress must increase for a given progress token, per the MCP spec.
        values = [m["params"]["progress"] for m in progress]
        assert values == sorted(values)
        # Notifications carry no id and never enter the response.
        assert all("id" not in m for m in progress)
        assert stream.messages()[-1]["id"] == 9

    async def test_json_client_with_a_progress_token_gets_no_frames(self, hass):
        _access_key, raw, _data, hass = await _env(hass)
        with self._slow_call(hass, seconds=0.0):
            resp = await _view(hass).post(_make_request(
                self._tool_call({"progressToken": "p1"}), "application/json", raw))
        assert resp.content_type == "application/json"
        assert json.loads(resp.text)["id"] == 9

    async def test_modern_dispatch_is_cancelled_after_client_disconnect(self, monkeypatch, hass):
        """A modern-protocol dispatch is cancelled when its per-request stream drops."""
        monkeypatch.setattr(mcp_transport, "MCP_SSE_KEEPALIVE_SECONDS", 0.01)
        _access_key, raw, data, hass = await _env(hass)
        data.mcp_sessions.clear()
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def _slow(*_a, **_kw):
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        stream = _FakeStream(fail_writes=True)
        body = self._tool_call({
            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "test-client", "version": "1.0"},
            "io.modelcontextprotocol/clientCapabilities": {},
        })
        headers = {
            "MCP-Protocol-Version": "2026-07-28",
            "Mcp-Method": "tools/call",
            "Mcp-Name": "get_config",
        }
        with _stream_patch(stream), patch.object(tool_dispatch, "_call_tool", side_effect=_slow):
            await _view(hass).post(_make_request(body, "text/event-stream", raw, headers))
        assert started.is_set()
        assert cancelled.is_set()
        assert stream.frames == []  # nothing could be written

    async def test_legacy_dispatch_continues_after_client_disconnect(self, monkeypatch, hass):
        """A legacy-protocol dispatch keeps running after a client disconnect."""
        monkeypatch.setattr(mcp_transport, "MCP_SSE_KEEPALIVE_SECONDS", 0.01)
        _access_key, raw, data, hass = await _env(hass)
        data.mcp_sessions.clear()
        init = {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "legacy-client", "version": "1.0"},
            },
        }
        init_response = await _view(hass).post(_make_request(init, "application/json", raw))
        session_headers = {"Mcp-Session-Id": init_response.headers["Mcp-Session-Id"]}
        await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}},
            "application/json",
            raw,
            session_headers,
        ))
        finished = asyncio.Event()

        async def _slow(*_a, **_kw):
            await asyncio.sleep(0.05)
            finished.set()
            return {"content": [{"type": "text", "text": "done"}]}, "allowed", "x"

        stream = _FakeStream(fail_writes=True)
        with _stream_patch(stream), patch.object(tool_dispatch, "_call_tool", side_effect=_slow):
            await _view(hass).post(_make_request(
                self._tool_call(), "text/event-stream", raw, session_headers,
            ))
        assert finished.is_set()

    async def test_handler_cancellation_propagates_to_modern_dispatch(self, hass):
        """HA cancels the outer aiohttp handler directly on connection loss."""
        _access_key, _raw, _data, hass = await _env(hass)
        started = asyncio.Event()
        cancelled = asyncio.Event()

        async def dispatch():
            started.set()
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                cancelled.set()
                raise

        stream = _FakeStream()
        with _stream_patch(stream):
            outer = asyncio.create_task(mcp_transport._mcp_sse_response(
                MagicMock(), hass, "rid", {}, tool_common._ProgressBus(), dispatch(),
                cancel_on_disconnect=True,
            ))
            await started.wait()
            outer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await outer

        assert cancelled.is_set()

    async def test_handler_cancellation_leaves_legacy_dispatch_running(self, hass):
        """Outer cancellation does not cancel a legacy-protocol dispatch."""
        _access_key, _raw, _data, hass = await _env(hass)
        started = asyncio.Event()
        finished = asyncio.Event()

        async def dispatch():
            started.set()
            await asyncio.sleep(0.01)
            finished.set()
            return {"jsonrpc": "2.0", "id": 1, "result": {}}

        stream = _FakeStream()
        with _stream_patch(stream):
            outer = asyncio.create_task(mcp_transport._mcp_sse_response(
                MagicMock(), hass, "rid", {}, tool_common._ProgressBus(), dispatch(),
                cancel_on_disconnect=False,
            ))
            await started.wait()
            outer.cancel()
            with pytest.raises(asyncio.CancelledError):
                await outer
            await asyncio.wait_for(finished.wait(), timeout=1)

        assert finished.is_set()

    async def test_authority_loss_still_writes_the_withheld_reply_when_dispatch_fails_unwinding(self, monkeypatch, hass):
        """A dispatch that raises while it is cancelled cannot cost the client its withheld-result reply."""
        monkeypatch.setattr(mcp_transport, "MCP_SSE_KEEPALIVE_SECONDS", 0.01)
        _access_key, _raw, _data, hass = await _env(hass)
        authority = MagicMock()
        authority.current_access_key.side_effect = AuthorityChangedError("revoked")

        async def dispatch():
            try:
                await asyncio.sleep(60)
            except asyncio.CancelledError:
                raise RuntimeError("cleanup failed while cancelled") from None

        stream = _FakeStream()
        token = request_authority.set(authority)
        try:
            with _stream_patch(stream):
                resp = await mcp_transport._mcp_sse_response(
                    MagicMock(), hass, "rid", {}, tool_common._ProgressBus(), dispatch(),
                    cancel_on_disconnect=True, msg_id=1,
                )
        finally:
            request_authority.reset(token)

        assert resp is stream
        payload = b"".join(stream.frames).decode()
        reply = json.loads(payload.split("data: ", 1)[1])
        assert reply["id"] == 1
        assert reply["error"]["message"].startswith("Request authority changed.")
        assert stream.eof
