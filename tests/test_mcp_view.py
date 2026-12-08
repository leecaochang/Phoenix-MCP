"""The Phoenix MCP JSON-RPC endpoint: transport, tools, resources and gating."""

from __future__ import annotations

from types import SimpleNamespace

import hashlib
import json
import os
import secrets
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.network import is_hass_url
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.const import (
    DOMAIN,
    MAX_REQUEST_BODY_BYTES,
    ACCESS_KEY_LENGTH,
    ACCESS_KEY_PREFIX,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mcp_transport import PhoenixMcpContextView, PhoenixMcpView
from custom_components.phoenix_mcp.tool_dispatch import (
    _build_context_json,
    _build_context_plain,
    _dispatch_mcp,
)
from custom_components.phoenix_mcp.rate_limiter import RateLimiter, RateLimitResult
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store
from tests.runtime_fixtures import SessionMcpView, make_mcp_access_key as _make_access_key, make_mcp_data as _make_data, prepare_mcp_hass, raw_access_key as _raw_access_key



def _make_request(
    headers: dict | None = None,
    query: dict | None = None,
    method: str = "GET",
    remote: str = "127.0.0.1",
    body: bytes = b"",
) -> MagicMock:
    req = MagicMock()
    req.method = method
    req.remote = remote
    req.headers = MagicMock()
    req.headers.get = MagicMock(side_effect=lambda k, default="": (headers or {}).get(k, default))
    req.query = query or {}
    req.content_length = None
    req.read = AsyncMock(return_value=body)
    req.content = MagicMock()
    req.content.read = AsyncMock(return_value=body)
    return req


def _make_mcp_view(data: PhoenixData, hass: HomeAssistant) -> PhoenixMcpView:
    view = SessionMcpView()
    view.hass = hass
    return view


def _make_context_view(data: PhoenixData, hass: HomeAssistant) -> PhoenixMcpContextView:
    view = PhoenixMcpContextView()
    view.hass = hass
    return view


@pytest.mark.asyncio
async def test_streamable_batch_dispatches_sequentially_and_isolates_failures(hass: HomeAssistant):
    from custom_components.phoenix_mcp.mcp_transport import _handle_streamable_batch

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    rl = RateLimitResult(allowed=True, rate_limiting_enabled=True, limit=60, remaining=59, reset=9999999999)

    call_order: list = []

    async def fake_dispatch(method, msg_id, params, *a, **k):
        call_order.append(msg_id)
        if method == "tools/list":
            raise RuntimeError("explode")
        return ({"jsonrpc": "2.0", "id": msg_id, "result": {"m": method}}, None, None, None)

    items = [
        {"jsonrpc": "2.0", "id": 1, "method": "ping"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "prompts/list"},
    ]
    with patch("custom_components.phoenix_mcp.mcp_transport._dispatch_mcp", side_effect=fake_dispatch):
        resp = await _handle_streamable_batch(items, access_key, rl, hass, data, "rid", "127.0.0.1", "http://h")

    assert resp.status == 200
    body = json.loads(resp.text)
    # Sequential, in-order dispatch (no asyncio.gather concurrency).
    assert call_order == [1, 2, 3]
    assert [r["id"] for r in body] == [1, 2, 3]
    # One item's failure is isolated as a per-item internal error, not a batch failure.
    assert body[1]["error"]["code"] == -32603
    assert body[0]["result"]["m"] == "ping"
    assert body[2]["result"]["m"] == "prompts/list"


# --- access key validation on POST /api/phoenix-mcp (Streamable HTTP) ---

@pytest.mark.asyncio
async def test_mcp_401_missing_auth_header(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(method="POST", headers={})

    result = await view.post(request)

    from aiohttp import web
    assert isinstance(result, web.Response)
    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_401_access_key_missing_phx_prefix(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    bad = "xxxx_" + secrets.token_hex(32)
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {bad}"})

    result = await view.post(request)

    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_401_access_key_wrong_length_short(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    short = ACCESS_KEY_PREFIX + secrets.token_hex(32)[:-1]  # 67 chars total
    assert len(short) == ACCESS_KEY_LENGTH - 1
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {short}"})

    result = await view.post(request)

    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_401_access_key_wrong_length_long(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    long_tok = ACCESS_KEY_PREFIX + secrets.token_hex(32) + "a"  # 69 chars total
    assert len(long_tok) == ACCESS_KEY_LENGTH + 1
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {long_tok}"})

    result = await view.post(request)

    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_401_llat_jwt_format_rejected(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    llat = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.payload.signature"
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {llat}"})

    result = await view.post(request)

    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_401_access_key_in_query_param(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
        query={"token": raw},
    )

    result = await view.post(request)

    assert result.status == 401


@pytest.mark.asyncio
async def test_mcp_401_access_token_in_query_param(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
        query={"access_token": raw},
    )

    result = await view.post(request)

    assert result.status == 401


@pytest.mark.asyncio
@pytest.mark.parametrize("name", ["access_key", "key", "api_key", "auth", "phx", "Authorization"])
@pytest.mark.parametrize("shape", ["raw", "bearer", "upper", "oauth_access", "oauth_refresh", "as_name"])
async def test_mcp_401_any_phoenix_secret_in_the_query(name, shape, hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    value = {"raw": raw, "bearer": f"Bearer {raw}", "upper": raw.upper(), "oauth_access": "phxo_" + "0" * 64,
             "oauth_refresh": "phxr_" + "0" * 64, "as_name": ""}[shape]
    query = {raw: ""} if shape == "as_name" else {name: value}
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, query=query)

    result = await view.post(request)

    assert result.status == 401
    data.store.get_access_key_by_hash.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_ordinary_query_values_do_not_refuse_a_valid_key(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"},
                            query={"key": "graph_x", "phx": "phoenix"})

    result = await view.post(request)

    assert result.status != 401
    data.store.get_access_key_by_hash.assert_called()


# --- POST /api/phoenix-mcp (Streamable HTTP transport) ---

@pytest.mark.asyncio
async def test_mcp_post_413_body_too_large(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
    )
    request.content_length = MAX_REQUEST_BODY_BYTES + 1

    result = await view.post(request)

    assert result.status == 413


@pytest.mark.asyncio
async def test_mcp_post_413_body_too_large_streaming(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    big_body = b"x" * (MAX_REQUEST_BODY_BYTES + 1)
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
        body=big_body,
    )

    result = await view.post(request)

    assert result.status == 413


@pytest.mark.asyncio
async def test_mcp_post_initialize_returns_result_inline(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    data.mcp_sessions.clear()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "client", "version": "1"},
    }}).encode()
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
        body=body,
    )

    result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert payload["id"] == 1
    assert payload["result"]["protocolVersion"] == "2025-03-26"
    assert payload["result"]["serverInfo"]["name"] == "Phoenix MCP"
    assert "tools" in payload["result"]["capabilities"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("meta", "named"), [(None, "abc123"), ({"io.home-assistant/device_id": None}, None),
                                             ({"io.home-assistant/device_id": "def456"}, "def456")])
async def test_mcp_post_reads_the_device_header_under_request_metadata(meta, named, hass: HomeAssistant):
    from custom_components.phoenix_mcp.device_hint import DeviceArea

    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    data.mcp_sessions.clear()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    params = {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "client", "version": "1"}}
    if meta is not None:
        params["_meta"] = meta
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}", "Home-Assistant-Device-Id": "abc123"},
        body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": params}).encode(),
    )
    seen: list = []

    def area(_hass, _key, device_id):
        seen.append(device_id)
        return DeviceArea("kitchen", "Kitchen", None, None) if device_id else None

    with patch("custom_components.phoenix_mcp.tool_dispatch.device_area", area):
        result = await view.post(request)

    assert result.status == 200
    assert seen == [named]
    instructions = json.loads(result.text)["result"]["instructions"]
    assert ("You are in area Kitchen and all generic commands" in instructions) is (named is not None)


@pytest.mark.asyncio
async def test_mcp_post_body_drains_partial_stream(hass: HomeAssistant):
    """A tool-call body split across multiple reads (aiohttp's normal short-read
    behaviour) must still be fully assembled before parsing, not truncated."""
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps(
        {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"note": "x" * 300}}
    ).encode()

    class _ChunkedContent:
        def __init__(self, chunks: list[bytes]) -> None:
            self._chunks = chunks

        async def read(self, _limit: int) -> bytes:
            if not self._chunks:
                return b""
            return self._chunks.pop(0)

        def at_eof(self) -> bool:
            return not self._chunks

    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"})
    request.content_length = len(body)
    request.content = _ChunkedContent([body[:19], body[19:150], body[150:]])

    result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert payload["id"] == 1
    assert payload["result"] == {}


@pytest.mark.asyncio
async def test_mcp_post_notification_returns_202(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode()
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}"},
        body=body,
    )

    result = await view.post(request)

    assert result.status == 202


# --- malformed JSON-RPC envelope handling ---

@pytest.mark.asyncio
async def test_mcp_post_non_dict_params_is_invalid_params_not_500(hass: HomeAssistant):
    """A tools/call with a non-dict params (list/scalar) must return a clean
    JSON-RPC -32602, not escape post() as an AttributeError that aiohttp turns into
    a 500.
    """
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]}).encode()
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert payload["error"]["code"] == -32602
    assert payload["id"] == 1


@pytest.mark.asyncio
async def test_mcp_post_non_string_method_is_invalid_request(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 7, "method": ["bad"]}).encode()
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert payload["error"]["code"] == -32600
    assert payload["id"] == 7


@pytest.mark.asyncio
async def test_mcp_post_response_object_accepted_202(hass: HomeAssistant):
    """A JSON-RPC response object (no method, carries result) is accepted with no
    reply per the Streamable HTTP transport, not answered 'method not found'."""
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "result": {"ok": True}}).encode()
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)

    assert result.status == 202


@pytest.mark.asyncio
async def test_streamable_batch_bad_params_is_invalid_params_not_internal_error(hass: HomeAssistant):
    from custom_components.phoenix_mcp.mcp_transport import _handle_streamable_batch

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    rl = RateLimitResult(allowed=True, rate_limiting_enabled=True, limit=60, remaining=59, reset=9999999999)

    items = [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]},
        {"jsonrpc": "2.0", "id": 2, "method": ["bad"]},
    ]
    resp = await _handle_streamable_batch(items, access_key, rl, hass, data, "rid", "127.0.0.1", "http://h")

    body = json.loads(resp.text)
    assert body[0]["error"]["code"] == -32602  # invalid params, not -32603
    assert body[1]["error"]["code"] == -32600  # invalid request


# --- Origin validation (DNS-rebinding defense, MCP transport spec) ---

@pytest.mark.asyncio
async def test_mcp_post_rejects_untrusted_origin(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    data.mcp_sessions.clear()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "client", "version": "1"},
    }}).encode()
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}", "Origin": "https://evil.example"},
        body=body,
    )
    hass.config.external_url = "https://home.example"
    result = await view.post(request)

    assert result.status == 403


@pytest.mark.asyncio
async def test_mcp_post_allows_trusted_origin(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    data.mcp_sessions.clear()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "client", "version": "1"},
    }}).encode()
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}", "Origin": "https://home.example"},
        body=body,
    )
    # Core's own check matches the Origin against the configured external URL.
    hass.config.external_url = "https://home.example"
    result = await view.post(request)

    assert result.status == 200


@pytest.mark.asyncio
async def test_mcp_post_absent_origin_allowed(hass: HomeAssistant):
    """Real (non-browser) MCP clients send no Origin; that must never be blocked."""
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {}}).encode()
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)  # is_hass_url never consulted (Origin absent)

    assert result.status == 200


@pytest.mark.asyncio
async def test_mcp_post_malformed_origin_is_403_not_500(hass: HomeAssistant):
    # A malformed Origin (e.g. "http://[::1") makes HA's URL parser raise; it
    # must be a uniform 403, never an unauthenticated 500.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    data.mcp_sessions.clear()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-03-26", "capabilities": {},
        "clientInfo": {"name": "client", "version": "1"},
    }}).encode()
    request = _make_request(
        method="POST",
        headers={"Authorization": f"Bearer {raw}", "Origin": "http://[::1"},
        body=body,
    )
    hass.config.external_url = "https://home.example"
    # Core's own parser raises on this Origin.
    with pytest.raises(ValueError):
        is_hass_url(hass, "http://[::1")
    result = await view.post(request)

    assert result.status == 403


@pytest.mark.asyncio
async def test_mcp_post_rejects_non_finite_numbers(hass: HomeAssistant):
    # json.loads accepts NaN/Infinity by default; those defeat range checks and
    # can reach HA services, so the body parse must reject them.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = b'{"jsonrpc": "2.0", "id": 1, "method": "ping", "params": {"x": NaN}}'
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)
    result = await view.post(request)
    payload = json.loads(result.text)
    assert payload["error"]["code"] == -32700  # parse error


@pytest.mark.asyncio
async def test_mcp_notification_gets_no_response(hass: HomeAssistant):
    # A JSON-RPC notification omits `id` and must not dispatch a request method without an ID.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "method": "ping"}).encode()  # no id
    request = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)
    result = await view.post(request)
    assert result.status == 400
    assert not result.text

    # A request WITH id: null is not a notification, but MCP rejects that ID.
    body2 = json.dumps({"jsonrpc": "2.0", "id": None, "method": "ping"}).encode()
    request2 = _make_request(method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body2)
    result2 = await view.post(request2)
    assert result2.status == 200
    assert json.loads(result2.text)["error"]["code"] == -32600


@pytest.mark.asyncio
async def test_mcp_malformed_no_id_is_invalid_request_not_notification(hass: HomeAssistant):
    # A malformed object without `id` is NOT a valid notification; it must get an
    # Invalid Request error with id null, not be silently swallowed with 202, and
    # MCP asks for an HTTP error status when such a message is refused.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    for bad in ({"jsonrpc": "2.0", "method": 7}, {"jsonrpc": "2.0", "params": {}}):
        request = _make_request(
            method="POST", headers={"Authorization": f"Bearer {raw}"},
            body=json.dumps(bad).encode())
        result = await view.post(request)
        assert result.status == 400
        payload = json.loads(result.text)
        assert payload["error"]["code"] == -32600
        assert payload["id"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("bad_id", [{}, [], True, False, None, 2.5, {"a": 1}, [1, 2]])
async def test_mcp_invalid_id_is_refused_and_never_dispatched(bad_id, hass: HomeAssistant):
    """An id that is not an MCP String or Integer must not reach a tool.

    Coercing it to None and dispatching anyway would let a tools/call with `id: {}`
    run its side effect and answer with an id its sender cannot match to the
    request, the shape that makes a client retry a non-idempotent call. Booleans are
    included because bool subclasses int in Python, so `id: true` would pass every
    type check and be echoed back as `true`.
    """
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({
        "jsonrpc": "2.0", "id": bad_id, "method": "tools/call",
        "params": {"name": "get_state", "arguments": {"entity_id": "light.x"}},
    }).encode()
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    with patch("custom_components.phoenix_mcp.tool_dispatch._call_tool") as call_tool:
        result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert payload["error"]["code"] == -32600
    # The spec answers an Invalid Request with id null, never the bad value.
    assert payload["id"] is None
    call_tool.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("good_id", ["abc", 1, 0, -5])
async def test_mcp_valid_id_shapes_still_dispatch(good_id, hass: HomeAssistant):
    # The refusal above must not narrow what a conforming client may send.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps({"jsonrpc": "2.0", "id": good_id, "method": "ping"}).encode()
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)

    assert result.status == 200
    payload = json.loads(result.text)
    assert "error" not in payload
    assert payload["id"] == good_id


@pytest.mark.asyncio
async def test_mcp_invalid_id_in_a_batch_errors_only_that_item(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    body = json.dumps([
        {"jsonrpc": "2.0", "id": {}, "method": "ping"},
        {"jsonrpc": "2.0", "id": "ok", "method": "ping"},
    ]).encode()
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"}, body=body)

    result = await view.post(request)

    payload = json.loads(result.text)
    assert payload[0]["error"]["code"] == -32600
    assert payload[0]["id"] is None
    assert "error" not in payload[1]
    assert payload[1]["id"] == "ok"


@pytest.mark.asyncio
async def test_mcp_batch_spends_one_rate_limit_unit_per_item(hass: HomeAssistant):
    """A batch spends one rate-limit unit per item, not one per request.

    Pinned at the transport, not just on the limiter: charge_batch passing its own
    unit tests says nothing about the batch path calling it, and the request-level
    check alone charges a batch once.
    """
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(10)]
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(batch).encode())

    with patch.object(data.rate_limiter, "charge_batch",
                      wraps=data.rate_limiter.charge_batch) as charge:
        await view.post(request)

    charge.assert_called_once()
    # The request itself was already charged by the auth check, so the batch
    # adds the other nine.
    assert charge.call_args.args[3] == 9


@pytest.mark.asyncio
async def test_mcp_batch_over_the_rate_limit_is_refused_before_any_item_runs(hass: HomeAssistant):
    """The ceiling has to hold, not just be accounted for afterwards.

    Charging without refusing would let an access key limited to 10/min send a 50-item
    batch, execute all 50, and only then be throttled. Nothing is dispatched before
    this check, so refusing the whole batch leaves nothing half-applied.
    """
    access_key, raw = _make_access_key()
    access_key.rate_limit_requests = 10
    access_key.rate_limit_burst = 0
    data = _make_data(access_key)
    # A REAL limiter: the factory's MagicMock returns a truthy .allowed for every
    # call, so it would report the batch as admitted whatever the budget said.
    # The view does its own check() for the request itself; doing one here too
    # would double-charge and make the assertions describe the wrong window.
    data.rate_limiter = RateLimiter()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(50)]
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(batch).encode())

    with patch("custom_components.phoenix_mcp.tool_dispatch._call_tool") as call_tool:
        result = await view.post(request)

    assert result.status == 400
    assert not result.headers.get("Retry-After")
    call_tool.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_batch_over_the_burst_ceiling_is_refused(hass: HomeAssistant):
    # A batch lands in one instant, so its whole cost falls in one burst window.
    # Checking only the minute limit would let 60/min with burst 10/sec run 50
    # items.
    access_key, raw = _make_access_key()
    access_key.rate_limit_requests = 60
    access_key.rate_limit_burst = 10
    data = _make_data(access_key)
    data.rate_limiter = RateLimiter()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(50)]
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(batch).encode())

    with patch("custom_components.phoenix_mcp.tool_dispatch._call_tool") as call_tool:
        result = await view.post(request)

    assert result.status == 400
    call_tool.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_batch_response_headers_report_the_batch_spend(hass: HomeAssistant):
    """Headers must describe what the batch spent, not one request.

    A header built from the single-request result, computed before the other N-1
    items were charged, would answer X-RateLimit-Remaining: 59 after a 50-item
    batch.
    """
    access_key, raw = _make_access_key()
    access_key.rate_limit_requests = 60
    access_key.rate_limit_burst = 0
    data = _make_data(access_key)
    data.rate_limiter = RateLimiter()
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    batch = [{"jsonrpc": "2.0", "id": i, "method": "ping"} for i in range(50)]
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(batch).encode())

    result = await view.post(request)

    assert result.status == 200
    assert result.headers["X-RateLimit-Remaining"] == "10"


@pytest.mark.asyncio
async def test_mcp_single_request_charges_nothing_extra(hass: HomeAssistant):
    # A lone request is not a batch and must keep costing exactly one unit.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))
    request = _make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps({"jsonrpc": "2.0", "id": 1, "method": "ping"}).encode())

    with patch.object(data.rate_limiter, "charge_batch") as charge:
        await view.post(request)

    charge.assert_not_called()


@pytest.mark.asyncio
async def test_mcp_positional_params_notification_gets_no_response(hass: HomeAssistant):
    # JSON-RPC allows array (positional) params. A no-id request with array params
    # is a valid notification Phoenix MCP can't dispatch, so it must get NO response, but a
    # request (with id) still gets -32602 since Phoenix MCP only dispatches by-name.
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    view = _make_mcp_view(data, await prepare_mcp_hass(hass, data))

    notif = {"jsonrpc": "2.0", "method": "ping", "params": []}  # no id
    result = await view.post(_make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(notif).encode()))
    assert result.status == 202
    assert not result.text

    req = {"jsonrpc": "2.0", "id": 1, "method": "ping", "params": []}  # has id
    result = await view.post(_make_request(
        method="POST", headers={"Authorization": f"Bearer {raw}"},
        body=json.dumps(req).encode()))
    assert result.status == 200
    assert json.loads(result.text)["error"]["code"] == -32602


@pytest.mark.asyncio
async def test_streamable_batch_positional_params_notification_dropped(hass: HomeAssistant):
    from custom_components.phoenix_mcp.mcp_transport import _handle_streamable_batch

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    rl = RateLimitResult(allowed=True, rate_limiting_enabled=True, limit=60, remaining=59, reset=9999999999)

    items = [
        {"jsonrpc": "2.0", "method": "ping", "params": []},          # notification: dropped
        {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": []},  # request: -32602
    ]
    resp = await _handle_streamable_batch(items, access_key, rl, hass, data, "rid", "127.0.0.1", "http://h")
    body = json.loads(resp.text)
    assert len(body) == 1
    assert body[0]["id"] == 2 and body[0]["error"]["code"] == -32602


@pytest.mark.asyncio
async def test_streamable_batch_malformed_no_id_still_gets_error_entry(hass: HomeAssistant):
    from custom_components.phoenix_mcp.mcp_transport import _handle_streamable_batch

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    rl = RateLimitResult(allowed=True, rate_limiting_enabled=True, limit=60, remaining=59, reset=9999999999)

    items = [
        {"jsonrpc": "2.0", "method": 7},           # malformed, no id
        {"jsonrpc": "2.0", "method": "ping"},       # valid notification, no id
    ]
    resp = await _handle_streamable_batch(items, access_key, rl, hass, data, "rid", "127.0.0.1", "http://h")
    body = json.loads(resp.text)
    # The malformed item produces an Invalid Request (id null); the valid
    # notification produces no entry. So exactly one entry, and it is the error.
    assert len(body) == 1
    assert body[0]["error"]["code"] == -32600
    assert body[0]["id"] is None


def test_validate_number_range_rejects_nan_and_inf():
    from custom_components.phoenix_mcp.tools.native import _validate_number_range
    assert _validate_number_range("x", float("nan"), 0, 100) is not None
    assert _validate_number_range("x", float("inf"), 0, 100) is not None
    assert _validate_number_range("x", float("-inf"), 0, 100) is not None
    assert _validate_number_range("x", 50, 0, 100) is None


# --- tools/list filtering ---

@pytest.mark.asyncio
async def test_tools_list_includes_read_tools_always(hass: HomeAssistant):
    access_key, _ = _make_access_key()  # no write scope
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in (
        "get_state",
        "get_history",
        "get_statistics",
        "homeassistant__GetLiveContext",
        "llm__GetDateTime",
        "get_approval_status",
    ):
        assert name in tool_names


@pytest.mark.asyncio
async def test_initialize_includes_access_key_aware_instructions(hass: HomeAssistant):
    # Channel A: the MCP initialize result carries an access-key-aware primer that
    # names the access key's confirm-gated caps and links to the skill endpoint.
    access_key, _ = _make_access_key(cap_automation_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "initialize", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    instr = result["result"]["instructions"]
    assert "http://homeassistant.local/api/phoenix-mcp/skill" in instr
    assert "get_capability_summary" in instr
    assert "pending_approval" in instr
    assert "cap_automation_write" in instr  # confirm-gated cap is surfaced
    assert "llm__GetDateTime" in instr
    assert "timestamps may be returned in UTC" in instr
    assert "do not already know Home Assistant's local offset" in instr
    assert "Present the local date and time directly" in instr
    assert "Do not mention UTC, offsets, or conversion" in instr


@pytest.mark.asyncio
async def test_initialize_nudges_find_available_actions_when_authoring_and_search(hass: HomeAssistant):
    # The authoring-discoverability nudge appears for an access key that can author AND
    # search (find_available_actions is the entity-scoped, any-entity moments path).
    access_key, _ = _make_access_key(cap_automation_write="allow")
    access_key.cap_search = "allow"
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "initialize", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    instr = result["result"]["instructions"]
    assert "find_available_actions" in instr
    assert "Before authoring an automation" in instr


@pytest.mark.asyncio
async def test_initialize_omits_authoring_nudge_without_search(hass: HomeAssistant):
    # Without search, find_available_actions is unavailable, so there is no nudge
    # (this keeps the always-on primer clean for access keys the guidance does not apply
    # to).
    access_key, _ = _make_access_key(cap_automation_write="allow")  # cap_search defaults to deny
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "initialize", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    assert "Before authoring an automation" not in result["result"]["instructions"]


@pytest.mark.asyncio
async def test_skill_view_serves_markdown_unauthenticated(hass: HomeAssistant):
    from custom_components.phoenix_mcp.skill_view import PhoenixSkillView

    view = PhoenixSkillView()
    assert view.requires_auth is False
    data = MagicMock()
    data.shutting_down = False
    data.store.get_settings.return_value = MagicMock(kill_switch=False)
    hass.data[DOMAIN] = data
    view.hass = hass
    resp = await view.get(MagicMock())
    assert resp.status == 200
    assert resp.content_type == "text/markdown"
    assert "Phoenix MCP" in resp.text
    assert "get_approval_status" in resp.text


@pytest.mark.asyncio
async def test_tools_list_hides_control_tools_without_write_scope(hass: HomeAssistant):
    access_key, _ = _make_access_key()  # no GREEN grants, not pass_through
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in (
        "call_service",
        "intent__HassTurnOn",
        "intent__HassTurnOff",
        "light__HassLightSet",
        "intent__HassStopMoving",
    ):
        assert name not in tool_names


@pytest.mark.asyncio
async def test_tools_list_shows_control_tools_with_write_scope(hass: HomeAssistant):
    access_key, _ = _make_access_key(permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}))
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in ("call_service", "intent__HassTurnOn", "intent__HassTurnOff"):
        assert name in tool_names


@pytest.mark.asyncio
async def test_tools_list_pass_through_has_write_scope(hass: HomeAssistant):
    access_key, _ = _make_access_key(pass_through=True)
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    assert "call_service" in tool_names
    assert "intent__HassTurnOn" in tool_names


@pytest.mark.asyncio
async def test_tools_list_announce_all_overrides_gating(hass: HomeAssistant):
    # A read-only access key with announce_all_tools sees the full surface.
    access_key, _ = _make_access_key()
    access_key.announce_all_tools = True
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in (
        "call_service",
        "intent__HassTurnOn",
        "get_config",
        "create_automation",
        "restart_ha",
    ):
        assert name in tool_names


@pytest.mark.asyncio
async def test_tools_list_excludes_system_tools_when_flags_false(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in ("get_config", "render_template", "create_automation", "restart_ha"):
        assert name not in tool_names


@pytest.mark.asyncio
async def test_tools_list_includes_system_tools_when_flags_true(hass: HomeAssistant):
    access_key, _ = _make_access_key(
        cap_config_read="allow",
        cap_template_render="allow",
        cap_restart="allow",
        cap_automation_write="allow",
    )
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in ("get_config", "render_template", "create_automation", "restart_ha"):
        assert name in tool_names


@pytest.mark.asyncio
async def test_tools_list_pass_through_non_exempt_flags_auto_granted(hass: HomeAssistant):
    """Pass-through grants non-exempt flag tools automatically, but not exempt-flag tools."""
    access_key, _ = _make_access_key(pass_through=True)
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    # Non-exempt flags: pass-through grants these automatically
    for name in ("get_config", "render_template"):
        assert name in tool_names
    # Exempt flags: require explicit grant even for pass-through access keys
    for name in ("create_automation", "restart_ha"):
        assert name not in tool_names


@pytest.mark.asyncio
async def test_tools_list_pass_through_with_exempt_flags(hass: HomeAssistant):
    """Pass-through + explicit exempt flags yields all system tools."""
    access_key, _ = _make_access_key(
        pass_through=True,
        cap_restart="allow",
        cap_automation_write="allow",
        cap_script_write="allow",
    )
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    tool_names = [t["name"] for t in result["result"]["tools"]]
    for name in ("get_config", "render_template", "create_automation", "restart_ha"):
        assert name in tool_names


# --- tools/call: get_state ---

@pytest.mark.asyncio
async def test_tools_call_get_state_denied_entity_not_accessible(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    with patch("custom_components.phoenix_mcp.tools.history.resolve_read") as mock_resolve:
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.NO_ACCESS

        result, _m, _r, outcome = await _dispatch_mcp(
            "tools/call",
            3,
            {"name": "get_state", "arguments": {"entity_id": "light.kitchen", "projection": {"kind": "compact"}}},
            access_key,
            hass,
            data,
            "127.0.0.1",
            base_url="http://homeassistant.local"
        )

    assert outcome == "denied"
    content = result["result"]["content"][0]["text"]
    assert "not found" in content.lower()
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_get_state_success(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)

    hass = await prepare_mcp_hass(hass, data)
    hass.states.async_set("light.kitchen", "on", {"brightness": 255})

    with patch("custom_components.phoenix_mcp.tools.history.resolve_read") as mock_resolve:
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.WRITE

        with patch("custom_components.phoenix_mcp.tools.history.scrub_sensitive_attributes") as mock_scrub:
            mock_scrub.return_value = {"entity_id": "light.kitchen", "state": "on", "attributes": {}}

            result, _m, _r, outcome = await _dispatch_mcp(
                "tools/call",
                3,
                {"name": "get_state", "arguments": {"entity_id": "light.kitchen", "projection": {"kind": "compact"}}},
                access_key,
                hass,
                data,
                "127.0.0.1",
                base_url="http://homeassistant.local"
            )

    assert outcome == "allowed"
    content = result["result"]["content"][0]["text"]
    payload = json.loads(content)
    assert payload["entity_id"] == "light.kitchen"


@pytest.mark.asyncio
async def test_tools_call_unhandled_exception_returns_clean_error_not_hang(hass: HomeAssistant):
    # _call_tool is a bare dispatcher with no exception handling of its own, and
    # post() has none either, so the dispatch layer must catch an unhandled
    # exception in a tool handler (e.g. a type-confusion bug triggered by a model
    # sending an unexpected argument type). Left to reach aiohttp's default error
    # handling, it can hang an MCP client instead of failing fast. It must come back
    # as a normal, well-formed JSON-RPC result with a generic, non-leaking message
    # so the agent can react.
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    with patch(
        "custom_components.phoenix_mcp.tool_dispatch._call_tool",
        side_effect=AttributeError("'list' object has no attribute 'strip'"),
    ):
        result, _m, resource, outcome = await _dispatch_mcp(
            "tools/call",
            3,
            {"name": "HassTurnOn", "arguments": {"name": ["a", "b"]}},
            access_key,
            hass,
            data,
            "127.0.0.1",
            base_url="http://homeassistant.local",
        )

    assert outcome == "invalid_request"
    assert resource == "HassTurnOn"
    content = result["result"]["content"][0]["text"]
    assert result["result"].get("isError") is True
    # Never leak the raw exception text (could reveal internals) - generic only.
    assert "strip" not in content
    assert "AttributeError" not in content
    assert "internal error" in content.lower()


@pytest.mark.asyncio
async def test_tools_call_get_state_not_found_entity_same_response_as_denied(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    with patch("custom_components.phoenix_mcp.tools.history.resolve_read") as mock_resolve:
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.NOT_FOUND

        result_nf, _m, _r, outcome_nf = await _dispatch_mcp(
            "tools/call",
            3,
            {"name": "get_state", "arguments": {"entity_id": "light.ghost"}},
            access_key,
            hass,
            data,
            "127.0.0.1",
            base_url="http://homeassistant.local"
        )

    with patch("custom_components.phoenix_mcp.tools.history.resolve_read") as mock_resolve:
        mock_resolve.return_value = Permission.DENY

        result_denied, _m, _r, outcome_denied = await _dispatch_mcp(
            "tools/call",
            4,
            {"name": "get_state", "arguments": {"entity_id": "light.ghost"}},
            access_key,
            hass,
            data,
            "127.0.0.1",
            base_url="http://homeassistant.local"
        )

    nf_text = result_nf["result"]["content"][0]["text"]
    denied_text = result_denied["result"]["content"][0]["text"]
    assert nf_text == denied_text


# --- get_state field projection ---

from custom_components.phoenix_mcp.tool_common import (
    _normalize_fields,
    _select_state_fields,
    _lean_state,
    _project_state,
)
from tests.runtime_fixtures import patch_readers


def _full_light_dict():
    return {
        "entity_id": "light.kitchen",
        "state": "on",
        "attributes": {
            "friendly_name": "Kitchen",
            "brightness": 200,
            "color_temp_kelvin": 3000,
            "supported_features": 44,   # not domain-important: dropped in lean
            "icon": "mdi:lamp",         # not domain-important: dropped in lean
        },
        "last_changed": "2026-06-29T00:00:00+00:00",
        "last_updated": "2026-06-29T00:00:00+00:00",
        "context": {"id": "abc", "user_id": None, "parent_id": None},
    }


def test_normalize_fields_accepts_list_csv_and_rejects_garbage():
    assert _normalize_fields(["state", " attr.brightness "]) == ["state", "attr.brightness"]
    assert _normalize_fields("state, attr.brightness") == ["state", "attr.brightness"]
    assert _normalize_fields(None) == []
    assert _normalize_fields(123) == []
    assert _normalize_fields([]) == []


def test_lean_state_keeps_base_plus_domain_attrs_only():
    lean = _lean_state(_full_light_dict())
    assert lean["entity_id"] == "light.kitchen"
    assert lean["state"] == "on"
    assert lean["attributes"]["friendly_name"] == "Kitchen"
    assert lean["attributes"]["brightness"] == 200
    assert lean["attributes"]["color_temp_kelvin"] == 3000
    assert "supported_features" not in lean["attributes"]
    assert "icon" not in lean["attributes"]
    # heavy top-level fields dropped in lean
    assert "context" not in lean
    assert "last_updated" not in lean


def test_lean_state_unknown_domain_base_only():
    d = {"entity_id": "weird.thing", "state": "x", "attributes": {"friendly_name": "W", "foo": 1}}
    lean = _lean_state(d)
    assert lean["attributes"] == {"friendly_name": "W"}
    assert "foo" not in lean["attributes"]


@pytest.mark.parametrize(
    "entity_id, keep_attr, drop_attr",
    [
        # Additions to existing domains
        ("light.k", "color_mode", "supported_features"),
        ("media_player.tv", "is_volume_muted", "entity_id"),
        ("cover.garage", "device_class", "assumed_state"),
        ("number.setpoint", "mode", "editable"),
        # New domains
        ("update.router", "installed_version", "release_summary"),
        ("valve.water", "current_position", "assumed_state"),
        ("timer.pasta", "remaining", "editable"),
        ("sun.sun", "next_dawn", "azimuth"),          # azimuth intentionally omitted
        ("automation.morning", "last_triggered", "id"),
        ("script.bedtime", "last_action", "friendly_name_extra"),
        ("input_select.mode", "options", "editable"),
        ("calendar.work", "start_time", "description"),  # description intentionally omitted (long)
        ("remote.tv", "current_activity", "activity_list"),  # the value kept, the *_list dropped
    ],
)
def test_lean_state_domain_allowlist_keeps_primary_drops_junk(entity_id, keep_attr, drop_attr):
    d = {
        "entity_id": entity_id,
        "state": "x",
        "attributes": {"friendly_name": "N", keep_attr: "v", drop_attr: "junk"},
    }
    lean = _lean_state(d)
    assert lean["attributes"].get(keep_attr) == "v"
    assert drop_attr not in lean["attributes"]
    assert lean["attributes"]["friendly_name"] == "N"


def test_lean_state_counter_uses_minimum_maximum_not_min_max():
    # counter's HA attributes are minimum/maximum/step (NOT min/max like number), so
    # the allowlist must use those exact names.
    d = {
        "entity_id": "counter.visits",
        "state": "3",
        "attributes": {"friendly_name": "V", "minimum": 0, "maximum": 10, "step": 1, "min": 999},
    }
    lean = _lean_state(d)
    assert lean["attributes"]["minimum"] == 0
    assert lean["attributes"]["maximum"] == 10
    assert lean["attributes"]["step"] == 1
    assert "min" not in lean["attributes"]  # counter has no min/max, only minimum/maximum


def test_domain_important_attributes_are_string_tuples():
    from custom_components.phoenix_mcp.const import DOMAIN_IMPORTANT_ATTRIBUTES
    for domain, attrs in DOMAIN_IMPORTANT_ATTRIBUTES.items():
        assert isinstance(domain, str) and domain
        assert isinstance(attrs, tuple) and attrs
        assert all(isinstance(a, str) and a for a in attrs)
        assert len(set(attrs)) == len(attrs), f"{domain} has duplicate attrs"


def test_select_state_fields_topmost_attr_and_all():
    d = _full_light_dict()
    sel = _select_state_fields(d, ["state", "attr.brightness", "last_changed"])
    assert sel == {
        "entity_id": "light.kitchen",
        "state": "on",
        "last_changed": "2026-06-29T00:00:00+00:00",
        "attributes": {"brightness": 200},
    }
    sel_all = _select_state_fields(d, ["attributes"])
    assert sel_all["attributes"] == d["attributes"]
    sel_unknown = _select_state_fields(d, ["nope", "attr.nope"])
    assert sel_unknown == {"entity_id": "light.kitchen"}


def test_select_state_fields_cannot_resurrect_scrubbed_attr():
    # access_token is already scrubbed out before projection; requesting it returns nothing.
    d = {"entity_id": "camera.front", "state": "idle", "attributes": {"friendly_name": "Front"}}
    sel = _select_state_fields(d, ["attr.access_token"])
    assert sel == {"entity_id": "camera.front"}
    assert "attributes" not in sel


def test_project_state_modes():
    d = _full_light_dict()
    assert _project_state(d, None, True) is d  # detailed: full as-is
    assert _project_state(d, ["state"], False) == {"entity_id": "light.kitchen", "state": "on"}
    lean = _project_state(d, None, False)
    assert "supported_features" not in lean["attributes"]


@pytest.mark.asyncio
async def test_tools_call_get_state_lean_default_and_detailed(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    hass.states.async_set("light.kitchen", "on", {"friendly_name": "K", "brightness": 5, "icon": "mdi:x"})
    full = {
        "entity_id": "light.kitchen",
        "state": "on",
        "attributes": {"friendly_name": "K", "brightness": 5, "icon": "mdi:x"},
        "last_updated": "t",
        "context": {"id": "c"},
    }
    with patch("custom_components.phoenix_mcp.tools.history.resolve_read") as mock_resolve:
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.WRITE
        with patch("custom_components.phoenix_mcp.tools.history.scrub_sensitive_attributes", return_value=full):
            res_lean, _m, _r, out_lean = await _dispatch_mcp(
                "tools/call", 3,
                {"name": "get_state", "arguments": {"entity_id": "light.kitchen", "projection": {"kind": "compact"}}},
                access_key, hass, data, "127.0.0.1", base_url="http://h",
            )
            res_full, _m2, _r2, out_full = await _dispatch_mcp(
                "tools/call", 4,
                {"name": "get_state", "arguments": {"entity_id": "light.kitchen", "projection": {"kind": "full"}}},
                access_key, hass, data, "127.0.0.1", base_url="http://h",
            )
    assert out_lean == "allowed" and out_full == "allowed"
    lean = json.loads(res_lean["result"]["content"][0]["text"])
    assert lean["attributes"]["brightness"] == 5
    assert "icon" not in lean["attributes"]
    assert "context" not in lean
    full_out = json.loads(res_full["result"]["content"][0]["text"])
    assert full_out["attributes"]["icon"] == "mdi:x"
    assert "context" in full_out


# --- get_logbook / get_calendar_events ---

@pytest.mark.asyncio
async def test_get_logbook_forbidden_without_cap(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_log_read="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logbook", "arguments": {}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "denied"
    assert res["result"].get("isError") is True


@pytest.mark.asyncio
async def test_get_logbook_scopes_to_accessible_entities(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    from custom_components.phoenix_mcp.policy_engine import Permission

    def _res(eid, tok, h):
        return Permission.READ if eid == "light.ok" else Permission.NO_ACCESS

    entries = [
        {"entity_id": "light.ok", "message": "turned on", "when": 1.0},
        {"entity_id": "light.secret", "message": "turned off", "when": 2.0},
        {"name": "Some event", "message": "no entity id", "when": 3.0},
    ]
    # _logbook_entry_visible (tools.logs.resolve_read) does the scoping under test; the
    # extra filter_service_response redaction pass is tested elsewhere, so stub it
    # to identity here (it would otherwise hit a real entity registry on the mock).
    with patch("custom_components.phoenix_mcp.tools.logs.resolve_read", side_effect=_res), \
         patch("custom_components.phoenix_mcp.tools.logs.filter_service_response", side_effect=lambda d, t, h: d), \
         patch("custom_components.phoenix_mcp.tools.logs.async_ws_command", new=AsyncMock(return_value=entries)):
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3, {"name": "get_logbook", "arguments": {}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "allowed"
    payload = json.loads(res["result"]["content"][0]["text"])
    assert payload["count"] == 1
    assert payload["entries"][0]["entity_id"] == "light.ok"


@pytest.mark.asyncio
async def test_get_calendar_events_returns_events_for_accessible_calendar(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    from datetime import date
    from homeassistant.components.calendar import CalendarEntity, CalendarEvent, DATA_COMPONENT
    entity = MagicMock(spec=CalendarEntity)
    entity.async_get_events = AsyncMock(return_value=[CalendarEvent(start=date(2026, 10, 2), end=date(2026, 10, 3), summary="Dentist", uid="event-uid")])
    hass.data[DATA_COMPONENT] = MagicMock()
    hass.data[DATA_COMPONENT].get_entity.return_value = entity
    from custom_components.phoenix_mcp.policy_engine import Permission
    with patch("custom_components.phoenix_mcp.tools.calendar.resolve_read", return_value=Permission.READ), patch("custom_components.phoenix_mcp.redaction.resolve", return_value=Permission.READ):
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3,
            {"name": "get_calendar_events", "arguments": {"entity_id": "calendar.fam"}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "allowed"
    payload = json.loads(res["result"]["content"][0]["text"])
    assert payload["calendar_id"] == "calendar.fam"
    assert payload["events"][0]["summary"] == "Dentist"


@pytest.mark.asyncio
async def test_get_calendar_events_rejects_non_calendar_entity(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    from custom_components.phoenix_mcp.policy_engine import Permission
    with patch("custom_components.phoenix_mcp.tools.calendar.resolve_read", return_value=Permission.READ), patch("custom_components.phoenix_mcp.redaction.resolve", return_value=Permission.READ):
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3,
            {"name": "get_calendar_events", "arguments": {"entity_id": "light.kitchen"}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "invalid_request"


@pytest.mark.asyncio
async def test_get_calendar_events_not_found_when_inaccessible(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    from custom_components.phoenix_mcp.policy_engine import Permission
    with patch("custom_components.phoenix_mcp.tools.calendar.resolve_read", return_value=Permission.NO_ACCESS):
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3,
            {"name": "get_calendar_events", "arguments": {"entity_id": "calendar.fam"}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "denied"


# --- list_blueprints ---

@pytest.mark.asyncio
async def test_list_blueprints_forbidden_without_cap(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "list_blueprints", "arguments": {}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "denied"
    assert res["result"].get("isError") is True


@pytest.mark.asyncio
async def test_list_blueprints_lists_with_inputs(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path, body=_blueprint_yaml("motion"))
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "list_blueprints", "arguments": {"domain": "automation"}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "allowed"
    payload = json.loads(res["result"]["content"][0]["text"])
    # Core copies its own example blueprints into the folder when automation sets up.
    assert payload["count"] == len(payload["blueprints"]) == 3
    assert {r["path"] for r in payload["blueprints"]} - {"author/motion.yaml"} == _CORE_EXAMPLES
    (row,) = [r for r in payload["blueprints"] if r["path"] == "author/motion.yaml"]
    assert row["name"] == "Motion Light"
    assert row["domain"] == "automation"
    assert row["path"] == "author/motion.yaml"
    assert row["input"] == {"motion": {}}
    assert "warnings" not in payload  # clean read carries no warnings key


@pytest.mark.asyncio
async def test_list_blueprints_warns_when_a_domain_cannot_be_read(hass: HomeAssistant):
    """A domain that fails to read must not vanish, or a short list looks complete."""
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    with (patch("homeassistant.components.automation.async_get_blueprints", autospec=True, side_effect=RuntimeError("boom")),  # Core cannot: reading a blueprint domain never raises on demand
          patch("homeassistant.components.script.async_get_blueprints", autospec=True, side_effect=RuntimeError("boom"))):  # Core cannot: reading a blueprint domain never raises on demand
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3, {"name": "list_blueprints", "arguments": {}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "allowed"
    payload = json.loads(res["result"]["content"][0]["text"])
    assert payload["count"] == 0
    assert len(payload["warnings"]) == 2  # one per domain
    assert any("automation" in w for w in payload["warnings"])


@pytest.mark.asyncio
async def test_list_blueprints_warns_about_blueprints_that_failed_to_load(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path, body=_blueprint_yaml("sensor", name="Fine"), rel="a/ok.yaml")
    # HA stores a blueprint that failed to parse as its own exception.
    await _bp_env(hass, tmp_path, body="blueprint: [not, a, mapping\n", rel="a/broken.yaml")
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "list_blueprints", "arguments": {"domain": "automation"}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "allowed"
    payload = json.loads(res["result"]["content"][0]["text"])
    # Core's own example blueprints are listed beside the one that loaded; the broken one is not.
    assert payload["count"] == 3
    assert {r["path"] for r in payload["blueprints"]} == {"a/ok.yaml", *_CORE_EXAMPLES}
    assert payload["warnings"] == ["1 automation blueprint(s) failed to load and were omitted."]


# --- get_blueprint ---

def _blueprint_yaml(input_name: str, *, name: str = "Motion Light", padding: int = 0) -> str:
    """An automation blueprint Core loads, with one input; ``padding`` adds a comment of that many bytes."""
    return (f"blueprint:\n  name: {name}\n  description: d\n  domain: automation\n"
            f"  source_url: https://example.com/motion.yaml\n  input:\n    {input_name}: {{}}\n"
            f"triggers:\n  - trigger: state\n    entity_id: !input {input_name}\nactions: []\n"
            + (f"# {'x' * padding}\n" if padding else ""))


# The example blueprints Core's automation setup copies into an absent blueprints/automation folder.
_CORE_EXAMPLES = {"homeassistant/motion_light.yaml", "homeassistant/notify_leaving_zone.yaml"}


async def _bp_env(hass, tmp_path, body=None, rel="author/motion.yaml"):
    """A blueprint file in the config folder, which Core's blueprint loader enumerates for real.

    Setup's copy of Core's example blueprints settles first, so the folder always holds them too.
    """
    import os
    await hass.async_block_till_done()
    hass.config.config_dir = str(tmp_path)
    target = os.path.join(str(tmp_path), "blueprints", "automation", *rel.split("/"))
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(_blueprint_yaml("sensor") if body is None else body)


async def _get_blueprint(args, access_key, hass, data):
    """Call get_blueprint through MCP dispatch."""
    return await _dispatch_mcp(
        "tools/call", 3, {"name": "get_blueprint", "arguments": args},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )


@pytest.mark.asyncio
async def test_get_blueprint_forbidden_without_cap(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": "author/motion.yaml"}, access_key, hass, data)
    assert outcome == "denied"
    assert res["result"].get("isError") is True


@pytest.mark.asyncio
async def test_get_blueprint_returns_source_with_inputs(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": "author/motion.yaml"}, access_key, hass, data)
    assert outcome == "allowed"
    body = json.loads(res["result"]["content"][0]["text"])
    assert body["name"] == "Motion Light"
    assert body["input"] == {"sensor": {}}
    # Raw source: the !input placeholder survives verbatim, unlike bp.data.
    assert "!input sensor" in body["content"]


@pytest.mark.asyncio
async def test_get_blueprint_unknown_path_not_found(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": "author/nope.yaml"}, access_key, hass, data)
    assert outcome == "not_found"
    assert res["result"].get("isError") is True


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["../../secrets.yaml", "/etc/passwd", "author/../../../x.yaml"])
async def test_get_blueprint_traversal_is_not_expressible(tmp_path, path, hass: HomeAssistant):
    """The path must match a key HA enumerated, so traversal never reaches the disk."""
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    _res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": path}, access_key, hass, data)
    assert outcome == "not_found"


@pytest.mark.asyncio
async def test_get_blueprint_reports_a_blueprint_that_failed_to_load(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path, body="blueprint: [not, a, mapping\n", rel="a/bad.yaml")
    res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": "a/bad.yaml"}, access_key, hass, data)
    assert outcome == "invalid_request"
    assert "failed to load" in res["result"]["content"][0]["text"]


@pytest.mark.asyncio
async def test_get_blueprint_rejects_a_bad_domain(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    _res, _m, _r, outcome = await _get_blueprint(
        {"domain": "light", "path": "author/motion.yaml"}, access_key, hass, data)
    assert outcome == "invalid_request"


@pytest.mark.asyncio
async def test_get_blueprint_missing_path_argument(tmp_path, hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path)
    _res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation"}, access_key, hass, data)
    assert outcome == "invalid_request"


@pytest.mark.asyncio
async def test_get_blueprint_oversized_file_refused(tmp_path, hass: HomeAssistant):
    from custom_components.phoenix_mcp.const import MAX_FILE_BYTES

    access_key, _ = _make_access_key(cap_config_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _bp_env(hass, tmp_path, body=_blueprint_yaml("sensor", padding=MAX_FILE_BYTES))
    res, _m, _r, outcome = await _get_blueprint(
        {"domain": "automation", "path": "author/motion.yaml"}, access_key, hass, data)
    assert outcome == "invalid_request"
    assert "maximum readable size" in res["result"]["content"][0]["text"]


# --- get_logs: an unloaded system_log is not an empty log ---

@pytest.mark.asyncio
async def test_get_logs_errors_when_system_log_not_loaded(hass: HomeAssistant):
    """An unloaded system_log is an error, not [].

    An empty list would claim "no warnings or errors", the opposite of the truth.
    """
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    assert "system_log" not in hass.config.components
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": {}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "invalid_request"
    assert res["result"].get("isError") is True
    assert "system_log" in res["result"]["content"][0]["text"]


@pytest.mark.asyncio
async def test_get_logs_returns_entries_when_system_log_present(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await attach_log_store(hass, make_log_store([make_log_entry()]))
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": {}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "allowed"
    assert json.loads(res["result"]["content"][0]["text"])["count"] == 1


# --- get_logs: INFO is refused, never silently answered as WARNING ---

@pytest.mark.asyncio
async def test_get_logs_refuses_info_rather_than_answering_as_warning(hass: HomeAssistant):
    """HA attaches system_log at WARNING, so INFO records never enter the store.

    Coercing INFO to WARNING would hide the missing level: the caller would get
    warnings back with nothing saying INFO is not collected, so a quiet result would
    read as "nothing was logged" instead of "that level is unavailable".
    """
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    assert await async_setup_component(hass, "system_log", {})
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": {"level": "INFO"}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "invalid_request"
    assert res["result"].get("isError") is True
    assert "INFO" in res["result"]["content"][0]["text"]


@pytest.mark.asyncio
async def test_get_logs_denied_access_key_never_learns_about_its_own_level(hass: HomeAssistant):
    """A denied access key gets the uniform refusal, never a message about its argument.

    The cap check runs first.
    """
    access_key, _ = _make_access_key(cap_log_read="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    assert await async_setup_component(hass, "system_log", {})
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": {"level": "INFO"}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "denied"
    assert "INFO" not in res["result"]["content"][0]["text"]


@pytest.mark.asyncio
async def test_get_logs_wrong_shaped_level_is_refused_without_echo(hass: HomeAssistant):
    """A wrong SHAPE is refused by field name; the message never quotes the value."""
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    assert await async_setup_component(hass, "system_log", {})
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": {"level": ["INFO"]}},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "invalid_request"
    assert "level must be a string." in json.dumps(res) and "INFO" not in json.dumps(res)


def test_get_logs_schema_offers_only_the_collected_levels():
    """The published enum is the contract; offering a level HA never records is a
    promise the store cannot keep."""
    from custom_components.phoenix_mcp.const import LOG_LEVELS
    from custom_components.phoenix_mcp.tool_defs import _SYSTEM_TOOL_DEFS

    definition = next(d for d in _SYSTEM_TOOL_DEFS if d["name"] == "get_logs")
    assert definition["inputSchema"]["properties"]["level"]["enum"] == list(LOG_LEVELS)


# --- get_logbook: an unexpected shape is not an empty logbook ---

@pytest.mark.asyncio
async def test_get_logbook_errors_on_non_list_result(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    with patch("custom_components.phoenix_mcp.tools.logs.async_ws_command",
               new=AsyncMock(return_value={"unexpected": "shape"})):
        res, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 3, {"name": "get_logbook", "arguments": {}},
            access_key, hass, data, "127.0.0.1", base_url="http://h",
        )
    assert outcome == "invalid_request"
    assert res["result"].get("isError") is True


# --- tools/call: restart_ha dual-gate ---

@pytest.mark.asyncio
async def test_tools_call_restart_ha_denied_without_cap_restart(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_restart="deny", pass_through=False)
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        5,
        {"name": "restart_ha", "arguments": {}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "denied"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_restart_ha_denied_for_pass_through_without_cap_restart(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_restart="deny", pass_through=True)
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        6,
        {"name": "restart_ha", "arguments": {}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "denied"
    assert result["result"].get("isError") is True


# --- authoring: HA drift must not be reported as the caller's mistake ---

@pytest.mark.asyncio
async def test_authoring_validator_drift_is_not_reported_as_invalid_config(hass: HomeAssistant):
    """An unexpected HA validator exception is an internal error, not bad input.

    HA calls its automation validator with raise_on_errors=True, so vol.Invalid and
    HomeAssistantError are the caller's own bad config. Anything else (an
    AttributeError after an HA refactor, say) must not land in the same broad catch
    and answer "check trigger, condition, and action fields", which sends an agent
    into rewriting a config that was never the problem. The message must NOT be the
    domain guidance, and the failure must be logged.
    """
    from custom_components.phoenix_mcp.tools import authoring

    access_key, _ = _make_access_key(cap_automation_write="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    async def _boom(*_a, **_k):
        raise AttributeError("HA moved something")

    with patch.object(authoring, "_validate_automation_config", _boom):
        result, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 7,
            {"name": "create_automation", "arguments": {"config": {"alias": "x", "triggers": [], "actions": []}}},
            access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local",
        )

    assert outcome == "invalid_request"
    text = result["result"]["content"][0]["text"]
    assert "Internal error" in text
    assert "trigger, condition" not in text


@pytest.mark.asyncio
async def test_a_full_approval_queue_is_said_plainly_not_an_internal_error(hass: HomeAssistant):
    """The 101st pending approval for a key reached the agent as an internal error."""
    from custom_components.phoenix_mcp import tool_dispatch
    from custom_components.phoenix_mcp.approvals import PendingApprovalCapacityError

    access_key, _ = _make_access_key(cap_automation_write="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    async def _full(*_a, **_k):
        raise PendingApprovalCapacityError("full")

    with patch.object(tool_dispatch, "_call_tool", _full):
        result, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 7, {"name": "create_automation", "arguments": {}},
            access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local",
        )

    assert outcome == "denied"
    text = result["result"]["content"][0]["text"]
    assert "waiting for approval" in text and "Internal error" not in text


@pytest.mark.asyncio
async def test_authoring_invalid_config_still_gets_the_domain_guidance(hass: HomeAssistant):
    """The other half: a real vol.Invalid keeps the actionable message."""
    import voluptuous as vol

    from custom_components.phoenix_mcp.tools import authoring

    access_key, _ = _make_access_key(cap_automation_write="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    async def _invalid(*_a, **_k):
        raise vol.Invalid("required key not provided @ data['triggers']")

    with patch.object(authoring, "_validate_automation_config", _invalid):
        result, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 7,
            {"name": "create_automation", "arguments": {"config": {"alias": "x", "triggers": [], "actions": []}}},
            access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local",
        )

    assert outcome == "invalid_request"
    text = result["result"]["content"][0]["text"]
    assert "Automation config failed validation" in text
    assert "Expected shape" in text
    assert "Internal error" not in text


@pytest.mark.asyncio
async def test_authoring_write_failure_is_not_audited_as_denied(hass: HomeAssistant):
    """A failed write is an internal error, never outcome "denied".

    "denied" means Phoenix MCP's permission rules blocked the call, and the audit
    log is what an operator reads to see what policy stopped. A disk error or an
    HA service failure filed under that slug pollutes exactly that signal.
    """
    from custom_components.phoenix_mcp.tools import authoring

    access_key, _ = _make_access_key(cap_automation_write="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    async def _ok(*_a, **_k):
        return {"alias": "x"}

    # A directory where automations.yaml belongs: the real write fails with an OSError.
    os.mkdir(hass.config.path("automations.yaml"))

    with patch.object(authoring, "_validate_automation_config", _ok):
        result, _m, _r, outcome = await _dispatch_mcp(
            "tools/call", 7,
            {"name": "create_automation", "arguments": {"config": {"alias": "x", "triggers": [], "actions": []}}},
            access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local",
        )

    assert outcome == "invalid_request", "a write failure must not be audited as a policy denial"
    assert result["result"].get("isError") is True


# --- tools/call: automation stubs ---

@pytest.mark.asyncio
async def test_tools_call_create_automation_invalid_config_rejected(hass: HomeAssistant):
    """Empty config dict fails HA validation and returns invalid_request."""
    access_key, _ = _make_access_key(cap_automation_write="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "create_automation", "arguments": {"config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_create_automation_confirm_mode_invalid_config_rejected_before_pending(hass: HomeAssistant):
    """An invalid config must fail fast even under confirm mode, not sail through
    as a false pending_approval that can only fail once an admin approves it."""
    access_key, _ = _make_access_key(cap_automation_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "create_automation", "arguments": {"config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_edit_automation_confirm_mode_invalid_config_rejected_before_pending(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_automation_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "edit_automation", "arguments": {"automation_id": "abc", "config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_create_automation_denied_before_validation_no_leak(hass: HomeAssistant):
    """A cap=deny access key gets the uniform Forbidden message, never a validation
    detail about its own (invalid) config - deny must be checked before the
    precheck runs, not after."""
    access_key, _ = _make_access_key(cap_automation_write="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "create_automation", "arguments": {"config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "denied"
    text = result["result"]["content"][0]["text"]
    assert "not enabled for this access key" in text
    assert "validation" not in text.lower()


@pytest.mark.asyncio
async def test_tools_call_automation_denied_without_flag(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_automation_write="deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        8,
        {"name": "delete_automation", "arguments": {"automation_id": "abc"}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "denied"
    assert result["result"].get("isError") is True


# --- tools/call: script stubs ---

@pytest.mark.asyncio
async def test_tools_call_create_script_confirm_mode_invalid_config_rejected_before_pending(hass: HomeAssistant):
    """Same precheck as create_automation: an invalid script config must not
    become a pending approval that only fails after an admin approves it."""
    access_key, _ = _make_access_key(cap_script_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "create_script", "arguments": {"script_id": "s1", "config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_edit_script_confirm_mode_invalid_config_rejected_before_pending(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_script_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "edit_script", "arguments": {"script_id": "s1", "config": {}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_create_script_bad_id_confirm_mode_rejected_before_pending(hass: HomeAssistant):
    """The script_id format check is also structural, so it must fail fast too."""
    access_key, _ = _make_access_key(cap_script_write="confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": "create_script", "arguments": {"script_id": "Not Valid!", "config": {"sequence": []}}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["result"].get("isError") is True


@pytest.mark.asyncio
async def test_tools_call_garbled_tool_name_is_capped_before_dispatch_and_logging(hass: HomeAssistant):
    """A malformed client (e.g. a local model emitting garbled tool-call syntax -
    stray tag debris or special tokens leaking into what should be a bare tool
    name) must not be able to write an unbounded string into the audit log's
    method/resource fields. Every real tool name is short, so the cap never
    affects a legitimate call."""
    from custom_components.phoenix_mcp.const import MAX_TOOL_NAME_LENGTH

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    garbled = "search_entities" + "<_key>domain</arg_key><arg_value>x</arg_value>" * 20
    assert len(garbled) > MAX_TOOL_NAME_LENGTH

    result, _m, resource, outcome = await _dispatch_mcp(
        "tools/call",
        7,
        {"name": garbled, "arguments": {}},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"  # unknown tool uses a protocol error
    assert result["error"]["code"] == -32602
    assert len(resource) <= MAX_TOOL_NAME_LENGTH
    logged_method = data.audit.record.call_args.kwargs["method"]
    logged_resource = data.audit.record.call_args.kwargs["resource"]
    assert len(logged_method) <= MAX_TOOL_NAME_LENGTH
    assert len(logged_resource) <= MAX_TOOL_NAME_LENGTH


# --- resources ---

@pytest.mark.asyncio
async def test_resources_list_returns_server_info(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "resources/list", 9, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "allowed"
    resources = result["result"]["resources"]
    assert any(r["uri"] == "phx://server-info" for r in resources)


@pytest.mark.asyncio
async def test_resource_templates_list_returns_an_audited_empty_catalog(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, method, resource, outcome = await _dispatch_mcp(
        "resources/templates/list", 10, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert result == {
        "jsonrpc": "2.0",
        "id": 10,
        "result": {"resourceTemplates": []},
    }
    assert (method, resource, outcome) == (
        "resources/templates/list", "/api/phoenix-mcp", "allowed",
    )
    data.audit.record.assert_called_once()
    assert data.audit.record.call_args.kwargs["method"] == "resources/templates/list"
    assert data.audit.record.call_args.kwargs["outcome"] == "allowed"


@pytest.mark.asyncio
async def test_resources_read_server_info(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "resources/read", 10, {"uri": "phx://server-info"}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "allowed"
    contents = result["result"]["contents"]
    assert len(contents) == 1
    payload = json.loads(contents[0]["text"])
    assert payload["access_key_name"] == access_key.name
    assert "capability_flags" in payload


@pytest.mark.asyncio
async def test_resources_read_unknown_uri_returns_error(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "resources/read", 11, {"uri": "phx://nonexistent"}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "invalid_request"
    assert result["id"] == 11 and result["error"]["code"] == -32002


# --- unknown method ---

@pytest.mark.asyncio
async def test_unknown_method_with_id_returns_jsonrpc_error(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, outcome = await _dispatch_mcp(
        "nonexistent/method", 99, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert outcome == "not_implemented"
    assert result is not None
    assert "error" in result
    assert result["error"]["code"] == -32601


@pytest.mark.asyncio
async def test_notification_no_id_returns_no_response(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    result, _m, _r, _o = await _dispatch_mcp(
        "notifications/initialized", None, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local"
    )

    assert result is None


# --- context endpoint ---

def _make_access_key_with_permissions(entities: dict[str, PermissionNode]) -> tuple[AccessKeyRecord, str]:
    tree = PermissionTree(entities=entities)
    return _make_access_key(permissions=tree)


async def _with_states(hass: HomeAssistant, data: PhoenixData, entity_ids: list[str]) -> HomeAssistant:
    """Real Core holding a state for each entity."""
    await prepare_mcp_hass(hass, data)
    for entity_id in entity_ids:
        hass.states.async_set(entity_id, "on")
    return hass

@pytest.mark.asyncio
async def test_context_plain_entity_with_hint_appears(hass: HomeAssistant):
    access_key, raw = _make_access_key_with_permissions({
        "light.kitchen": PermissionNode(state="GREEN", hint="The main kitchen light")
    })
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve, \
         patch("custom_components.phoenix_mcp.tool_dispatch.entity_hint_for_agent", return_value="The main kitchen light"):
        from custom_components.phoenix_mcp.policy_engine import Permission

        def resolve_side_effect(eid, tok, hass):
            if eid == "light.kitchen":
                return Permission.WRITE
            return Permission.NO_ACCESS

        mock_resolve.side_effect = resolve_side_effect
        hass = await _with_states(hass, data, ["light.kitchen"])
        text = _build_context_plain(access_key, hass)

    assert "light.kitchen" in text
    assert "The main kitchen light" in text
    assert "READ/WRITE" in text


@pytest.mark.asyncio
async def test_context_plain_entity_without_hint_renders_normally(hass: HomeAssistant):
    access_key, raw = _make_access_key_with_permissions({
        "light.kitchen": PermissionNode(state="GREEN", hint=None)
    })
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve, \
         patch("custom_components.phoenix_mcp.tool_dispatch.entity_hint_for_agent", return_value=None):
        from custom_components.phoenix_mcp.policy_engine import Permission

        def resolve_side_effect(eid, tok, hass):
            if eid == "light.kitchen":
                return Permission.WRITE
            return Permission.NO_ACCESS

        mock_resolve.side_effect = resolve_side_effect
        hass = await _with_states(hass, data, ["light.kitchen"])
        text = _build_context_plain(access_key, hass)

    assert "light.kitchen" in text
    assert '"' not in text.split("light.kitchen")[1].split("\n")[0]


@pytest.mark.asyncio
async def test_context_plain_read_permission_shows_read_only(hass: HomeAssistant):
    access_key, _ = _make_access_key_with_permissions({
        "sensor.temp": PermissionNode(state="YELLOW")
    })
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve, \
         patch("custom_components.phoenix_mcp.tool_dispatch.entity_hint_for_agent", return_value=None):
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.READ
        hass = await _with_states(hass, data, ["sensor.temp"])
        text = _build_context_plain(access_key, hass)

    assert "sensor.temp (READ)" in text
    assert "READ/WRITE" not in text


@pytest.mark.asyncio
async def test_context_json_entity_with_hint(hass: HomeAssistant):
    access_key, _ = _make_access_key_with_permissions({
        "switch.relay_1": PermissionNode(state="GREEN", hint="Holiday lights power switch")
    })
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve, \
         patch("custom_components.phoenix_mcp.tool_dispatch.entity_hint_for_agent", return_value="Holiday lights power switch"):
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.WRITE

        hass = await _with_states(hass, data, ["switch.relay_1"])
        payload = _build_context_json(access_key, hass)

    entity_entry = next(e for e in payload["entities"] if e["entity_id"] == "switch.relay_1")
    assert entity_entry["hint"] == "Holiday lights power switch"
    assert entity_entry["permission"] == "READ/WRITE"


@pytest.mark.asyncio
async def test_context_json_entity_without_hint_has_no_hint_key(hass: HomeAssistant):
    access_key, _ = _make_access_key_with_permissions({
        "light.hall": PermissionNode(state="GREEN", hint=None)
    })
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve, \
         patch("custom_components.phoenix_mcp.tool_dispatch.entity_hint_for_agent", return_value=None):
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.WRITE

        hass = await _with_states(hass, data, ["light.hall"])
        payload = _build_context_json(access_key, hass)

    entity_entry = next(e for e in payload["entities"] if e["entity_id"] == "light.hall")
    assert "hint" not in entity_entry


@pytest.mark.asyncio
async def test_context_json_includes_capability_flags(hass: HomeAssistant):
    access_key, _ = _make_access_key(cap_config_read="allow", cap_restart="allow")
    data = _make_data(access_key)

    with patch("custom_components.phoenix_mcp.tool_dispatch.resolve") as mock_resolve:
        from custom_components.phoenix_mcp.policy_engine import Permission
        mock_resolve.return_value = Permission.NO_ACCESS

        hass = await _with_states(hass, data, [])
        payload = _build_context_json(access_key, hass)

    assert payload["capability_flags"]["cap_config_read"] == "allow"
    assert payload["capability_flags"]["cap_restart"] == "allow"
    assert payload["capability_flags"]["cap_template_render"] == "deny"


@pytest.mark.asyncio
async def test_context_endpoint_returns_plain_text_by_default(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    view = _make_context_view(data, hass)
    request = _make_request(headers={"Authorization": f"Bearer {raw}"})

    result = await view.get(request)

    assert result.status == 200
    assert "text/plain" in result.content_type


@pytest.mark.asyncio
async def test_context_endpoint_returns_json_with_format_param(hass: HomeAssistant):
    access_key, raw = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    view = _make_context_view(data, hass)
    request = _make_request(
        headers={"Authorization": f"Bearer {raw}"},
        query={"format": "json"},
    )

    result = await view.get(request)

    assert result.status == 200
    assert "application/json" in result.content_type
    payload = json.loads(result.text)
    assert "entities" in payload
    assert "capability_flags" in payload


@pytest.mark.asyncio
async def test_context_endpoint_401_without_auth(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    view = _make_context_view(data, hass)
    request = _make_request(headers={})

    result = await view.get(request)

    assert result.status == 401


# ---- HassTurnOn/Off physical-control gating ----------------------------------


def _make_physical_access_key(cap_physical_control: str) -> AccessKeyRecord:
    from homeassistant.util.dt import utcnow

    raw = _raw_access_key()
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="phys-access-key",
        access_key_hash=hashlib.sha256(raw.encode()).hexdigest(),
        created_at=utcnow(),
        created_by="user1",
        cap_physical_control=cap_physical_control,
        permissions=PermissionTree(),
    )


def _fake_action_done(calls):
    async def _fake_intent_action(tool, domain, service, sd, entities, h, access_key=None, args=None):
        calls.append((domain, service, tuple(entities)))
        body = json.dumps({
            "speech": {}, "response_type": "action_done",
            "data": {"success": [{"id": e, "type": "entity"} for e in entities], "failed": []},
        })
        return ({"content": [{"type": "text", "text": body}]}, "allowed", tool)
    return _fake_intent_action


@pytest.mark.asyncio
async def test_call_service_cover_toggle_denied_without_physical_control(hass):
    # End-to-end through _tool_call_service: cover.toggle (a service an exact-name
    # allowlist would miss) must hit the cap_physical_control gate for an access key that
    # has WRITE on the cover but physical control denied.
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _tool_call_service
    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    perms = PermissionTree(entities={"cover.g": PermissionNode(state="GREEN")})
    access_key, _ = _make_access_key(permissions=perms)
    access_key.cap_physical_control = "deny"
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _tool_call_service(
        {"service": {"domain": "cover", "name": "toggle"}, "targets": [{"kind": "entity", "ids": ["cover.g"]}]},
        access_key, hass, data, "rid", "1.2.3.4",
    )
    assert outcome == "denied"
    assert result.get("isError") is True


@pytest.mark.asyncio
async def test_turn_on_allow_includes_physical_entities(hass: HomeAssistant):
    from custom_components.phoenix_mcp.tools.native import _tool_hass_turn_on

    access_key = _make_physical_access_key("allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    calls: list = []

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["light.kitchen", "lock.front_door"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_action_done(calls)), \
         patch("custom_components.phoenix_mcp.tools.native._gate", new=AsyncMock(return_value=None)) as gate:
        result = await _tool_hass_turn_on({"area": "Kitchen"}, access_key, hass, data, "rid", None)

    # The light goes via homeassistant.turn_on; the lock must go via lock.lock,
    # because homeassistant.turn_on cannot operate a lock on current HA.
    assert ("homeassistant", "turn_on", ("light.kitchen",)) in calls
    assert ("lock", "lock", ("lock.front_door",)) in calls
    merged = json.loads(result[0]["content"][0]["text"])
    assert {e["id"] for e in merged["data"]["success"]} == {"light.kitchen", "lock.front_door"}
    gate.assert_not_called()


@pytest.mark.asyncio
async def test_turn_on_deny_strips_physical_entities(hass: HomeAssistant):
    from custom_components.phoenix_mcp.tools.native import _tool_hass_turn_on

    access_key = _make_physical_access_key("deny")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    captured = {}

    async def _fake_intent_action(tool, domain, service, sd, entities, h, access_key=None, args=None):
        captured["entities"] = entities
        return ({"content": []}, "allowed", tool)

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["light.kitchen", "lock.front_door"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_intent_action), \
         patch("custom_components.phoenix_mcp.tools.native._gate", new=AsyncMock(return_value=None)) as gate:
        await _tool_hass_turn_on({"area": "Kitchen"}, access_key, hass, data, "rid", None)

    assert captured["entities"] == ["light.kitchen"]
    gate.assert_not_called()


@pytest.mark.asyncio
async def test_turn_on_confirm_with_physical_creates_pending(hass: HomeAssistant):
    from custom_components.phoenix_mcp.tools.native import _tool_hass_turn_on

    access_key = _make_physical_access_key("confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    pending = ({"content": [], "_pending": True}, "pending_approval", "approval:HassTurnOn:x")
    intent = AsyncMock()

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["light.kitchen", "lock.front_door"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", new=intent), \
         patch("custom_components.phoenix_mcp.tools.native._gate", new=AsyncMock(return_value=pending)) as gate:
        result = await _tool_hass_turn_on({"area": "Kitchen"}, access_key, hass, data, "rid", None)

    assert result == pending
    gate.assert_awaited_once()
    # The action must NOT fire while the request is pending approval.
    intent.assert_not_awaited()


@pytest.mark.asyncio
async def test_turn_on_confirm_without_physical_fires_immediately(hass: HomeAssistant):
    from custom_components.phoenix_mcp.tools.native import _tool_hass_turn_on

    access_key = _make_physical_access_key("confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    captured = {}

    async def _fake_intent_action(tool, domain, service, sd, entities, h, access_key=None, args=None):
        captured["entities"] = entities
        return ({"content": []}, "allowed", tool)

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["light.kitchen", "switch.fan"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_intent_action), \
         patch("custom_components.phoenix_mcp.tools.native._gate", new=AsyncMock(return_value=None)) as gate:
        await _tool_hass_turn_on({"area": "Kitchen"}, access_key, hass, data, "rid", None)

    assert captured["entities"] == ["light.kitchen", "switch.fan"]
    gate.assert_not_called()


@pytest.mark.asyncio
async def test_execute_turn_on_includes_physical_under_confirm(hass: HomeAssistant):
    """Approved executors must actuate physical locks through lock.lock."""
    from custom_components.phoenix_mcp.tools.native import _execute_hass_turn_on

    access_key = _make_physical_access_key("confirm")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    calls: list = []

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["light.kitchen", "lock.front_door"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_action_done(calls)):
        await _execute_hass_turn_on({"area": "Kitchen"}, access_key, hass, data)

    assert ("lock", "lock", ("lock.front_door",)) in calls


def test_turn_service_groups_routes_lock_and_cover():
    """Lock and cover turn actions route through domain services."""
    from custom_components.phoenix_mcp.tools.native import _turn_service_groups

    on = {(d, s): e for d, s, e in _turn_service_groups("turn_on", ["light.k", "lock.f", "cover.g"])}
    assert on[("homeassistant", "turn_on")] == ["light.k"]
    assert on[("lock", "lock")] == ["lock.f"]
    assert on[("cover", "open_cover")] == ["cover.g"]

    off = {(d, s): e for d, s, e in _turn_service_groups("turn_off", ["lock.f", "cover.g"])}
    assert off[("lock", "unlock")] == ["lock.f"]
    assert off[("cover", "close_cover")] == ["cover.g"]


def test_turn_service_groups_routes_vacuum():
    # homeassistant.turn_on/off silently no-ops on vacuum entities (HA logs "does
    # not support entities vacuum.X"), as it does for lock/cover. "off" maps to stop
    # (halt in place), not return_to_base, matching the word "stop" rather than
    # "dock".
    from custom_components.phoenix_mcp.tools.native import _turn_service_groups

    on = {(d, s): e for d, s, e in _turn_service_groups("turn_on", ["vacuum.roomba"])}
    assert on[("vacuum", "start")] == ["vacuum.roomba"]

    off = {(d, s): e for d, s, e in _turn_service_groups("turn_off", ["vacuum.roomba"])}
    assert off[("vacuum", "stop")] == ["vacuum.roomba"]


def test_turn_service_groups_routes_valve():
    # Same silent no-op class as vacuum: the valve domain has open/close_valve, no
    # turn_on/off services, so homeassistant.turn_on/off cannot operate it. "Turn on
    # the water" opens the valve, mirroring HA's own intent handling.
    from custom_components.phoenix_mcp.tools.native import _turn_service_groups

    on = {(d, s): e for d, s, e in _turn_service_groups("turn_on", ["valve.irrigation"])}
    assert on[("valve", "open_valve")] == ["valve.irrigation"]

    off = {(d, s): e for d, s, e in _turn_service_groups("turn_off", ["valve.irrigation"])}
    assert off[("valve", "close_valve")] == ["valve.irrigation"]


@pytest.mark.asyncio
async def test_set_position_routes_cover_and_valve_by_domain(hass: HomeAssistant):
    """HassSetPosition dispatches cover vs valve position services per entity domain."""
    from custom_components.phoenix_mcp.tools.native import _execute_hass_set_position

    access_key = _make_physical_access_key("allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    calls: list = []

    async def _fake_intent_action(tool, domain, service, sd, entities, h, access_key=None, args=None):
        calls.append((domain, service, tuple(entities), dict(sd)))
        body = json.dumps({
            "speech": {}, "response_type": "action_done",
            "data": {"success": [{"id": e, "type": "entity"} for e in entities], "failed": []},
        })
        return ({"content": [{"type": "text", "text": body}]}, "allowed", tool)

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["valve.irrigation"]) as resolver, \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_intent_action):
        result = await _execute_hass_set_position({"name": "Irrigation Valve", "position": 50}, access_key, hass, data)

    # Default resolution spans both position-capable domains.
    assert resolver.call_args.kwargs["domains"] == ["cover", "valve"]
    assert calls == [("valve", "set_valve_position", ("valve.irrigation",), {"position": 50})]
    assert result[1] == "allowed"

    calls.clear()
    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["cover.garage"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_intent_action):
        await _execute_hass_set_position({"name": "Garage", "position": 30}, access_key, hass, data)
    assert calls == [("cover", "set_cover_position", ("cover.garage",), {"position": 30})]


@pytest.mark.asyncio
async def test_set_position_mixed_domains_merged(hass: HomeAssistant):
    """An area-wide set-position spanning covers and valves issues one call per
    domain service and merges the action_done responses."""
    from custom_components.phoenix_mcp.tools.native import _execute_hass_set_position

    access_key = _make_physical_access_key("allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    calls: list = []

    async def _fake_intent_action(tool, domain, service, sd, entities, h, access_key=None, args=None):
        calls.append((domain, service, tuple(entities), dict(sd)))
        body = json.dumps({
            "speech": {}, "response_type": "action_done",
            "data": {"success": [{"id": e, "type": "entity"} for e in entities], "failed": []},
        })
        return ({"content": [{"type": "text", "text": body}]}, "allowed", tool)

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities",
               return_value=["cover.patio_awning", "valve.irrigation"]), \
         patch("custom_components.phoenix_mcp.tools.native._tool_intent_action", side_effect=_fake_intent_action):
        result = await _execute_hass_set_position({"area": "Patio", "position": 50}, access_key, hass, data)

    assert ("cover", "set_cover_position", ("cover.patio_awning",), {"position": 50}) in calls
    assert ("valve", "set_valve_position", ("valve.irrigation",), {"position": 50}) in calls
    merged = json.loads(result[0]["content"][0]["text"])
    assert {e["id"] for e in merged["data"]["success"]} == {"cover.patio_awning", "valve.irrigation"}


@pytest.mark.asyncio
async def test_turn_on_off_registered_as_executors():
    from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY

    assert "HassTurnOn" in _EXECUTOR_REGISTRY
    assert "HassTurnOff" in _EXECUTOR_REGISTRY


@pytest.mark.asyncio
async def test_turn_on_confirm_creates_real_approval_then_executor_actuates(hass):
    """End-to-end native confirm path with the REAL _gate (not mocked).

    Sibling confirm tests mock _gate to a canned pending tuple; this one drives the
    real capability gate to verify what those cannot: a real PendingApproval is
    created carrying the saved args and the right cap, the lock is held (not
    actuated) while pending, and async_execute_approved_tool re-runs from those
    saved args and actuates lock.lock through the real _tool_intent_action. Intent
    resolution itself is stubbed.
    """
    import asyncio as _asyncio
    from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.const import APPROVAL_TARGETS_KEY
    from homeassistant.helpers import entity_registry as er

    class _ApprStore:
        def __init__(self) -> None:
            self._p: list = []
            self.async_lock = _asyncio.Lock()
            self.async_save = AsyncMock()

        def get_pending_approvals(self) -> list:
            return self._p

        def set_pending_approvals(self, v: list) -> None:
            self._p = v

        def get_settings(self):
            return SimpleNamespace(notify_on_approval=True)

    access_key = _make_physical_access_key("confirm")
    store = _ApprStore()
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    store.get_settings = lambda: GlobalSettings()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data

    er.async_get(hass).async_get_or_create("lock", "test", "front_door", suggested_object_id="front_door")
    hass.states.async_set("lock.front_door", "unlocked", {})
    lock_calls: list = []

    async def _lock_handler(call):
        eid = call.data.get("entity_id")
        lock_calls.append(eid if isinstance(eid, list) else [eid])

    hass.services.async_register("lock", "lock", _lock_handler)

    with patch("custom_components.phoenix_mcp.tools.native.resolve_intent_entities", return_value=["lock.front_door"]):
        result = await _call_tool(
            "intent__HassTurnOn",
            {"area": "Hall"},
            access_key,
            hass,
            data,
            "rid-1",
            "1.2.3.4",
        )
        # A real approval exists; the lock is held, not actuated.
        assert result[1] == "pending_approval"
        assert lock_calls == []
        assert len(store._p) == 1
        appr = store._p[0]
        assert appr["tool_name"] == "HassTurnOn"
        assert appr["cap_name"] == "cap_physical_control"
        assert appr["args"]["area"] == "Hall"
        assert appr["args"][APPROVAL_TARGETS_KEY]["entity_ids"] == ["lock.front_door"]
        assert isinstance(appr["args"][APPROVAL_TARGETS_KEY]["fingerprint"], str)

        # Approving re-runs from the SAVED args and actuates lock.lock for real.
        out = await async_execute_approved_tool("HassTurnOn", appr["args"], access_key, hass, data)
        await hass.async_block_till_done()

    assert out[1] == "allowed"
    assert lock_calls and "lock.front_door" in lock_calls[0]


# --- optional inline wait on a confirm gate (access key confirm_inline_wait_seconds) ---

def _inline_wait_data(pending_records: list) -> PhoenixData:
    store = MagicMock()
    store.get_pending_approvals.return_value = pending_records
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())


def _approval_record(status: str, *, result=None, closure_reason=None) -> dict:
    from homeassistant.util.dt import utcnow
    from datetime import timedelta
    return {
        "id": "appr-1", "access_key_id": "tid", "access_key_name": "t",
        "tool_name": "create_scene", "cap_name": "cap_scene_write",
        "args": {}, "diff": {}, "status": status,
        "created_at": utcnow().isoformat(),
        "expires_at": (utcnow() + timedelta(hours=1)).isoformat(),
        "request_id": "rid", "result": result, "closure_reason": closure_reason,
    }


@pytest.mark.asyncio
async def test_inline_confirm_returns_executed_result_on_approval(hass):
    """When an access key opts into the inline wait and its approval resolves approved
    inside the window, the agent gets the executed tool result directly (no poll),
    while the original request's audit outcome stays pending_approval."""
    import asyncio
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _await_inline_confirm

    record = _approval_record(
        "approved",
        result={"tool_result": {"content": [{"type": "text", "text": "done"}]}, "outcome": "allowed"},
    )
    data = _inline_wait_data([record])
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)

    task = asyncio.create_task(_await_inline_confirm(hass, data, access_key, approval))
    await asyncio.sleep(0.01)  # let the bus listener register
    hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "appr-1"})
    content, outcome, resource = await task

    # The executed result comes back first, with the operator-accepted note
    # appended so the agent treats the approved change as settled.
    assert content["content"][0] == {"type": "text", "text": "done"}
    assert "reviewed this exact change and approved it" in content["content"][1]["text"]
    assert not content.get("isError")
    assert outcome == "pending_approval"
    assert resource == "approval:create_scene:appr-1"
    # The stored approval record's result is never mutated by the append.
    assert record["result"]["tool_result"] == {"content": [{"type": "text", "text": "done"}]}


@pytest.mark.asyncio
async def test_inline_confirm_reports_rejection_without_retry(hass):
    """A rejection inside the window returns an isError result telling the agent
    the action did not apply, not a stale pending stub."""
    import asyncio
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _await_inline_confirm

    data = _inline_wait_data([_approval_record("rejected", closure_reason="admin_cancelled")])
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)

    task = asyncio.create_task(_await_inline_confirm(hass, data, access_key, approval))
    await asyncio.sleep(0.01)
    hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "appr-1"})
    content, outcome, _ = await task

    assert content.get("isError") is True
    body = json.loads(content["content"][0]["text"])
    assert body["status"] == "rejected"
    assert "admin_cancelled" in body["message"]
    assert outcome == "pending_approval"


@pytest.mark.asyncio
async def test_inline_confirm_sees_a_decision_made_before_it_subscribed(hass):
    """A decision whose event fired before the wait listened is read from the record at once."""
    import asyncio
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _await_inline_confirm

    data = _inline_wait_data([_approval_record("rejected", closure_reason="admin_cancelled")])
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)

    # No event fires: without the re-read the wait would hold for its whole minute.
    async with asyncio.timeout(2):
        content, outcome, _ = await _await_inline_confirm(hass, data, access_key, approval)

    assert content.get("isError") is True
    assert json.loads(content["content"][0]["text"])["status"] == "rejected"
    assert outcome == "pending_approval"


@pytest.mark.asyncio
async def test_inline_confirm_falls_back_to_pending_on_timeout(hass):
    """No decision inside the window falls back to the normal pending reply.

    The ADVICE is identical to an access key that never opted into the wait, because
    the agent cannot see the setting and the right next move does not depend on
    it. What it additionally gets is the fact that this call already held: an
    agent that immediately blocks on the same id is likely to spend the budget
    a second time for nothing.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _await_inline_confirm

    data = _inline_wait_data([])
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)

    with patch("custom_components.phoenix_mcp.tools.system.asyncio.wait_for", side_effect=TimeoutError):
        content, outcome, _ = await _await_inline_confirm(hass, data, access_key, approval)

    assert outcome == "pending_approval"
    body = json.loads(content["content"][0]["text"])
    assert body["status"] == "pending_approval"
    assert "already held for 60 seconds" in body["message"]


@pytest.mark.asyncio
async def test_gate_routes_to_inline_wait_only_when_opted_in(hass: HomeAssistant):
    """_gate calls the inline wait for a pending result iff the access key opted in;
    otherwise it returns the immediate pending reply.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _gate

    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)
    pending = SimpleNamespace(is_deny=False, is_pending=True, approval=approval)
    access_key = _make_physical_access_key("confirm")
    data = _inline_wait_data([])

    sentinel = ({"content": []}, "pending_approval", "approval:create_scene:appr-1")
    with patch("custom_components.phoenix_mcp.tool_common.async_evaluate_capability", new=AsyncMock(return_value=pending)), \
         patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm", new=AsyncMock(return_value=sentinel)) as inline:
        access_key.confirm_inline_wait_seconds = 0
        out_off = await _gate("cap_scene_write", access_key, hass, data,
                              tool_name="create_scene", args={}, request_id="r", client_ip=None, diff={})
        assert inline.await_count == 0
        assert out_off[1] == "pending_approval"

        access_key.confirm_inline_wait_seconds = 60
        out_on = await _gate("cap_scene_write", access_key, hass, data,
                             tool_name="create_scene", args={}, request_id="r", client_ip=None, diff={})
        assert inline.await_count == 1
        assert out_on is sentinel


@pytest.mark.asyncio
async def test_a_guardrail_confirm_honours_the_inline_wait_like_a_capability_confirm(hass: HomeAssistant):
    """The two kinds of confirm gate must hold the request the same way.

    A guardrail confirm honours `confirm_inline_wait_seconds` exactly like a capability
    confirm, because both go through the single `_pending_or_inline` definition.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _pending_or_inline

    approval = SimpleNamespace(id="appr-9", tool_name="call_service", expires_at=None)
    access_key = _make_physical_access_key("confirm")
    data = _inline_wait_data([])

    sentinel = ({"content": []}, "pending_approval", "approval:call_service:appr-9")
    with patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm",
               new=AsyncMock(return_value=sentinel)) as inline:
        access_key.confirm_inline_wait_seconds = 0
        out_off = await _pending_or_inline(hass, data, access_key, approval)
        assert inline.await_count == 0
        assert out_off[1] == "pending_approval"

        access_key.confirm_inline_wait_seconds = 60
        out_on = await _pending_or_inline(hass, data, access_key, approval)
        assert inline.await_count == 1
        assert out_on is sentinel


def _resolved_approval(status, *, tool_result=None):
    from types import SimpleNamespace
    return SimpleNamespace(
        id="appr-7", status=status, tool_name="call_service", access_key_id="key-7",
        created_at=None, expires_at=None, resolved_at=None,
        result={"tool_result": tool_result} if tool_result is not None else None,
        closure_reason=None,
    )


async def _poll_approval(hass, record):
    """get_approval_status for one of the polling key's own approvals."""
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tools.approvals import _tool_get_approval_status

    data = MagicMock()
    data.agent_recovery.reconcile = AsyncMock()
    with patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record):
        out, outcome, _ = await _tool_get_approval_status(
            {"approval_id": record.id}, SimpleNamespace(id="key-7"), hass, data)
    assert outcome == "allowed"
    return [c.get("text") for c in out["content"]]


async def test_polling_an_approved_action_carries_the_operator_accepted_note(hass):
    """The operator-accepted note must reach agents that POLL.

    Not just those that wait inline: every approval outliving the inline window
    resolves by polling, and those are the slow ones an agent is most likely to
    re-propose.
    """
    from custom_components.phoenix_mcp.tool_common import _OPERATOR_ACCEPTED_NOTE
    from custom_components.phoenix_mcp.approvals import STATUS_APPROVED

    texts = await _poll_approval(hass,
        _resolved_approval(STATUS_APPROVED, tool_result={"content": [{"type": "text", "text": "{}"}]}))

    assert _OPERATOR_ACCEPTED_NOTE in texts
    # The status body is still the first item, so existing readers are unaffected.
    body = json.loads(texts[0])
    assert body["status"] == STATUS_APPROVED and body["resolved"] is True


async def test_polling_a_rejection_carries_no_acceptance_note(hass):
    """Nothing was accepted, so saying otherwise would be a lie the agent acts on."""
    from custom_components.phoenix_mcp.tool_common import _OPERATOR_ACCEPTED_NOTE
    from custom_components.phoenix_mcp.approvals import STATUS_REJECTED

    assert _OPERATOR_ACCEPTED_NOTE not in await _poll_approval(hass, _resolved_approval(STATUS_REJECTED))


async def test_polling_an_approval_that_never_ran_carries_no_note(hass):
    """Approved but with no stored result: there is no landed change to accept."""
    from custom_components.phoenix_mcp.tool_common import _OPERATOR_ACCEPTED_NOTE
    from custom_components.phoenix_mcp.approvals import STATUS_APPROVED

    assert _OPERATOR_ACCEPTED_NOTE not in await _poll_approval(hass, _resolved_approval(STATUS_APPROVED))


async def test_polling_a_pending_approval_is_unresolved(hass):
    from custom_components.phoenix_mcp.approvals import STATUS_PENDING

    assert json.loads((await _poll_approval(hass, _resolved_approval(STATUS_PENDING)))[0])["resolved"] is False


# --- stale-tool-list advisory (soft tools/list_changed) ---

async def _dt_call(access_key, hass, data, msg_id=1):
    """One benign tools/call; returns the result content list."""
    result, _m, _r, _o = await _dispatch_mcp(
        "tools/call", msg_id, {"name": "llm__GetDateTime", "arguments": {}},
        access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local",
    )
    return result["result"]["content"]


@pytest.mark.asyncio
async def test_legacy_native_name_remains_callable_but_is_not_advertised(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    listed, _m, _r, _o = await _dispatch_mcp(
        "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    names = {tool["name"] for tool in listed["result"]["tools"]}
    assert "llm__GetDateTime" in names
    assert "GetDateTime" not in names

    called, method, resource, outcome = await _dispatch_mcp(
        "tools/call", 2, {"name": "GetDateTime", "arguments": {}},
        access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    assert called["result"].get("isError") is not True
    assert (method, resource, outcome) == ("GetDateTime", "GetDateTime", "allowed")


def _has_advisory(content) -> bool:
    return any(
        c.get("type") == "text" and "tool list" in c.get("text", "") and "changed" in c.get("text", "")
        for c in content
    )


@pytest.mark.asyncio
async def test_stale_advisory_fires_once_per_epoch_and_resets_on_list(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    # Fresh fetch of the tool list echoes the settings version.
    await _dispatch_mcp("tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
                        base_url="http://homeassistant.local")
    assert access_key.tools_list_version == access_key.settings_version
    assert not _has_advisory(await _dt_call(access_key, hass, data, 2))

    # Operator changes the access key's settings after the fetch: advise ONCE.
    access_key.settings_version += 1
    assert _has_advisory(await _dt_call(access_key, hass, data, 3))
    assert not _has_advisory(await _dt_call(access_key, hass, data, 4))

    # A further change starts a new staleness epoch: advise once more.
    access_key.settings_version += 1
    assert _has_advisory(await _dt_call(access_key, hass, data, 5))
    assert not _has_advisory(await _dt_call(access_key, hass, data, 6))

    # A fresh tools/list clears everything.
    await _dispatch_mcp("tools/list", 7, {}, access_key, hass, data, "127.0.0.1",
                        base_url="http://homeassistant.local")
    assert access_key.tools_list_version == access_key.settings_version
    assert access_key.id not in data.stale_tools_advised
    assert not _has_advisory(await _dt_call(access_key, hass, data, 8))


@pytest.mark.asyncio
async def test_a_change_that_keeps_the_tool_list_is_not_advised_as_a_reconnect(hass: HomeAssistant):
    """Allow to Confirm keeps the announced tools, as the panel says."""
    access_key, _ = _make_access_key(cap_restart="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _dispatch_mcp("tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
                        base_url="http://homeassistant.local")

    access_key.cap_restart = "confirm"
    access_key.settings_version += 1
    text = " ".join(c.get("text", "") for c in await _dt_call(access_key, hass, data, 2))
    assert "Your tools are the same" in text and "reconnect" not in text

    # Deny takes the tool away: that list is stale, so the reconnect is advised.
    access_key.cap_restart = "deny"
    access_key.settings_version += 1
    text = " ".join(c.get("text", "") for c in await _dt_call(access_key, hass, data, 3))
    assert "reconnect" in text


def _has_catalog_advisory(content) -> bool:
    return any(
        c.get("type") == "text" and "Phoenix MCP was updated" in c.get("text", "")
        for c in content
    )


@pytest.mark.asyncio
async def test_a_deploy_advises_that_tool_schemas_may_have_changed(hass: HomeAssistant):
    """The second staleness axis: the BUILD changed, not the access key.

    A client that cached a tool's schema before an argument was added cannot
    send that argument at all, because its own copy of the schema forbids it.
    settings_version never moves on a deploy, so nothing else would advise it,
    and the transport cannot push tools/list_changed.
    """
    from custom_components.phoenix_mcp import tool_catalog

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    await _dispatch_mcp("tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
                        base_url="http://homeassistant.local")
    assert access_key.tools_catalog_fingerprint == tool_catalog._TOOL_CATALOG_FINGERPRINT
    assert not _has_catalog_advisory(await _dt_call(access_key, hass, data, 2))

    # A deploy: what this client fetched differs from what the build serves.
    access_key.tools_catalog_fingerprint = "0000deadbeef0000"
    assert _has_catalog_advisory(await _dt_call(access_key, hass, data, 3))
    assert not _has_catalog_advisory(await _dt_call(access_key, hass, data, 4))

    # Reconnecting is the only fix, and it clears the notice.
    await _dispatch_mcp("tools/list", 5, {}, access_key, hass, data, "127.0.0.1",
                        base_url="http://homeassistant.local")
    assert not _has_catalog_advisory(await _dt_call(access_key, hass, data, 6))


@pytest.mark.asyncio
async def test_a_access_key_that_never_recorded_a_fingerprint_is_never_catalog_stale(hass: HomeAssistant):
    """Empty means no baseline, not staleness.

    access_key_store cannot import tool_catalog to learn the current fingerprint (the
    dependency runs the other way), so a record written before this field
    existed has nothing to compare against. Advising on empty would fire once
    for every access key on upgrade, for nothing.
    """
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    assert access_key.tools_catalog_fingerprint == ""
    assert not _has_catalog_advisory(await _dt_call(access_key, hass, data, 1))


def test_the_catalog_advisory_does_not_send_the_agent_to_the_capability_summary():
    """The two advisories prescribe DIFFERENT fixes, and that is the point.

    Permissions did not change on a deploy, so get_capability_summary reports
    the wrong thing and costs a call; only a reconnect replaces a schema the
    client already cached.
    """
    from custom_components.phoenix_mcp import tool_dispatch

    assert "get_capability_summary" in tool_dispatch._STALE_TOOLS_ADVISORY
    assert "get_capability_summary" not in tool_dispatch._STALE_CATALOG_ADVISORY
    assert "reconnect" in tool_dispatch._STALE_CATALOG_ADVISORY


def test_the_fingerprint_tracks_arguments_and_ignores_descriptions():
    """Argument changes force a reconnect; rewordings must not.

    A client enforces its cached schema before sending, so a new argument is
    unusable until it refetches. A reworded description costs it nothing, and
    treating prose edits as staleness would fire the notice constantly and train
    operators to ignore it.
    """
    from custom_components.phoenix_mcp import tool_catalog, tool_defs

    original = tool_catalog._catalog_fingerprint()
    target = next(
        d for d in tool_defs._SYSTEM_TOOL_DEFS if d["name"] == "get_esphome_job")

    old_desc = target["description"]
    target["description"] = old_desc + " Reworded guidance."
    try:
        assert tool_catalog._catalog_fingerprint() == original
    finally:
        target["description"] = old_desc

    old_schema = target["inputSchema"]
    target["inputSchema"] = {
        **old_schema,
        "properties": {**old_schema["properties"], "brand_new": {"type": "string"}},
    }
    try:
        assert tool_catalog._catalog_fingerprint() != original
    finally:
        target["inputSchema"] = old_schema

    assert tool_catalog._catalog_fingerprint() == original


@pytest.mark.asyncio
async def test_stale_advisory_suppressed_for_agentcli(hass: HomeAssistant):
    """agentCLI rebuilds the tool list every turn, so it never gets the advisory,
    and its call does not consume the staleness epoch for a real client."""
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_CLIENT_IP

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)

    access_key.settings_version += 1  # stale relative to tools_list_version (0)

    # An agentCLI-sentinel call gets no advisory and does not mark the epoch.
    res_ac, _m, _r, _o = await _dispatch_mcp(
        "tools/call", 1, {"name": "llm__GetDateTime", "arguments": {}},
        access_key, hass, data, AGENT_CHAT_CLIENT_IP, base_url="http://homeassistant.local",
    )
    assert not _has_advisory(res_ac["result"]["content"])
    assert access_key.id not in data.stale_tools_advised

    # A real external client on the same access key still gets advised once.
    assert _has_advisory(await _dt_call(access_key, hass, data, 2))


@pytest.mark.asyncio
async def test_stale_advisory_suppressed_for_assist(hass: HomeAssistant):
    """The Assist bridge rebuilds its tool set every turn, so like agentCLI it
    never gets the advisory and does not consume the staleness epoch."""
    from custom_components.phoenix_mcp.const import ASSIST_CLIENT_IP

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    access_key.settings_version += 1

    res, _m, _r, _o = await _dispatch_mcp(
        "tools/call", 1, {"name": "llm__GetDateTime", "arguments": {}},
        access_key, hass, data, ASSIST_CLIENT_IP, base_url="http://homeassistant.local",
    )
    assert not _has_advisory(res["result"]["content"])
    assert access_key.id not in data.stale_tools_advised
    assert _has_advisory(await _dt_call(access_key, hass, data, 2))


@pytest.mark.asyncio
async def test_stale_advisory_tagged_in_audit(hass: HomeAssistant):
    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    access_key.settings_version += 1  # never listed since the change

    await _dt_call(access_key, hass, data)
    kwargs = data.audit.record.call_args.kwargs
    assert kwargs["stale_tools_advisory"] is True

    await _dt_call(access_key, hass, data, 2)
    kwargs = data.audit.record.call_args.kwargs
    assert kwargs["stale_tools_advisory"] is False


@pytest.mark.asyncio
async def test_legacy_access_key_never_stale_on_upgrade(hass: HomeAssistant):
    # Records written before the counters existed load with
    # tools_list_version == settings_version, so no spurious advisory.
    access_key, _ = _make_access_key()
    raw = access_key.to_storage_dict()
    del raw["settings_version"]
    del raw["tools_list_version"]
    loaded = AccessKeyRecord.from_dict(raw)
    data = _make_data(loaded)
    hass = await prepare_mcp_hass(hass, data)
    assert not _has_advisory(await _dt_call(loaded, hass, data))


@pytest.mark.asyncio
async def test_call_service_surfaces_validation_error_as_invalid_request(hass):
    """A ServiceValidationError from HA is surfaced as invalid_request with its message.

    An out-of-range setpoint, say, is not masked as 'Forbidden.'. The access key already
    holds WRITE on the entity, so the argument-level message leaks nothing about
    hidden entities/services (it is not an oracle).
    """
    from homeassistant.exceptions import ServiceValidationError
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _execute_call_service

    reg = er.async_get(hass)
    entry = reg.async_get_or_create(
        "climate", "demo", "office_ac", suggested_object_id="office_ac"
    )
    hass.states.async_set(entry.entity_id, "cool", {})

    async def _raise(call):
        raise ServiceValidationError(
            "Provided temperature 22.0 is not valid. Accepted range is 45 to 95."
        )

    hass.services.async_register("climate", "set_temperature", _raise)

    access_key, _ = _make_access_key(pass_through=True)
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _execute_call_service(
        {
            "domain": "climate",
            "service": "set_temperature",
            "entity_id": entry.entity_id,
            "service_data": {"temperature": 22},
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "invalid_request"
    assert result.get("isError") is True
    text = result["content"][0]["text"]
    assert text.startswith("Invalid request:")
    assert "45 to 95" in text


@pytest.mark.asyncio
async def test_call_service_surfaces_schema_rejection_as_invalid_request(hass):
    """A service's own vol.Invalid is surfaced as invalid_request.

    hass.services.async_call validates service_data against the target service's OWN
    voluptuous schema and re-raises vol.Invalid/MultipleInvalid unwrapped (not as a
    HomeAssistantError). A service whose schema does not accept entity_id at all
    would otherwise fall through the ServiceValidationError/HomeAssistantError
    catches to the dispatch-level safety net as a bare 'Internal error', losing the
    actionable voluptuous detail. The typical trigger is a model leaving out a field
    the service requires.
    """
    import voluptuous as vol
    from homeassistant.helpers import config_validation as cv
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _execute_call_service

    reg = er.async_get(hass)
    entry = reg.async_get_or_create(
        "light", "demo", "kitchen", suggested_object_id="kitchen"
    )
    hass.states.async_set(entry.entity_id, "on", {})

    async def _handler(call):
        pass  # unreachable: schema validation rejects before this runs

    hass.services.async_register(
        "light", "strict_effect", _handler,
        schema=vol.Schema({vol.Required("message"): str, vol.Required("entity_id"): cv.entity_ids}),
    )

    access_key, _ = _make_access_key(pass_through=True)
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _execute_call_service(
        {
            "domain": "light",
            "service": "strict_effect",
            "entity_id": entry.entity_id,
            "service_data": {},
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "invalid_request"
    assert result.get("isError") is True
    text = result["content"][0]["text"]
    assert text.startswith("Invalid request:")
    assert "message" in text


@pytest.mark.asyncio
async def test_intent_action_surfaces_schema_rejection_as_invalid_request(hass):
    """The native Hass* path surfaces a service schema rejection too.

    _tool_intent_action has its own parallel set of ServiceNotFound,
    ServiceValidationError and HomeAssistantError catches.
    """
    import voluptuous as vol

    from custom_components.phoenix_mcp.tools.native import _tool_intent_action

    async def _handler(call):
        pass  # unreachable: schema validation rejects before this runs

    hass.services.async_register(
        "notify", "persistent_notification", _handler,
        schema=vol.Schema({vol.Required("message"): str}),
    )

    access_key, _ = _make_access_key(pass_through=True)
    hass.data[DOMAIN] = _make_data(access_key)

    result, outcome, _res = await _tool_intent_action(
        "HassBroadcast", "notify", "persistent_notification",
        {"message": "hi"}, ["light.kitchen"], hass, access_key,
    )
    assert outcome == "invalid_request"
    assert result.get("isError") is True
    text = result["content"][0]["text"]
    assert text.startswith("Invalid request:")
    assert "entity_id" in text


@pytest.mark.asyncio
async def test_call_service_service_not_found_stays_generic_forbidden(hass):
    """ServiceNotFound subclasses ServiceValidationError but must stay generic
    ('Forbidden.'/denied) so service existence is never confirmed (no oracle),
    for a domain NOT in DOMAIN_SERVICE_HINTS (light is deliberately excluded)."""
    from homeassistant.exceptions import ServiceNotFound
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers.service import async_set_service_schema

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _execute_call_service

    reg = er.async_get(hass)
    entry = reg.async_get_or_create(
        "light", "demo", "desk1", suggested_object_id="desk1"
    )
    hass.states.async_set(entry.entity_id, "off", {})

    async def _raise(call):
        raise ServiceNotFound("light", "make_bright")

    hass.services.async_register("light", "make_bright", _raise)
    async_set_service_schema(hass, "light", "make_bright", {"target": {"entity": {"domain": "light"}}})

    access_key, _ = _make_access_key(pass_through=True)
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _execute_call_service(
        {
            "domain": "light",
            "service": "make_bright",
            "entity_id": entry.entity_id,
            "service_data": {},
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "denied"
    assert result["content"][0]["text"] == "Forbidden."


@pytest.mark.asyncio
async def test_call_service_service_not_found_hints_verbs_for_core_domain(hass):
    """For a curated core actuator domain (DOMAIN_SERVICE_HINTS), a ServiceNotFound
    surfaces the valid core service verbs as invalid_request so the agent can
    self-correct a wrong-verb guess (valve.open instead of valve.open_valve).
    Leak-safe: post-authorization plus a hardcoded public verb list, no live
    services lookup.
    """
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _execute_call_service

    reg = er.async_get(hass)
    entry = reg.async_get_or_create(
        "valve", "demo", "irrigation", suggested_object_id="irrigation"
    )
    hass.states.async_set(entry.entity_id, "closed", {})

    access_key, _ = _make_access_key(pass_through=True)
    access_key.cap_physical_control = "allow"
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _execute_call_service(
        {
            "domain": "valve",
            "service": "open",
            "entity_id": entry.entity_id,
            "service_data": {},
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "invalid_request"
    assert result.get("isError") is True
    text = result["content"][0]["text"]
    assert "open_valve" in text
    assert "close_valve" in text


# --- call_service: no-target reload services (NO_TARGET_SERVICES) ---

@pytest.mark.asyncio
async def test_no_target_reload_executes_bare_without_entity_flattening(hass):
    """A no-target reload (automation.reload) skips entity flattening and
    calls HA with bare service_data. Without the NO_TARGET branch it would fan out
    to every automation.* entity and the service schema would reject the attached
    entity_id ('extra keys not allowed @ data['entity_id']')."""
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _execute_call_service

    # A live automation entity: entity flattening would attach it as a target.
    hass.states.async_set("automation.foo", "on", {})

    captured: dict = {}

    async def _reload_handler(call):
        captured["data"] = dict(call.data)

    hass.services.async_register("automation", "reload", _reload_handler)

    access_key, _ = _make_access_key()
    access_key.cap_yaml_edit = "allow"
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _execute_call_service(
        {"domain": "automation", "service": "reload"},
        access_key, hass, data,
    )
    assert outcome == "allowed"
    assert result.get("isError") is not True
    assert captured.get("data") == {}  # called with no entity_id target


@pytest.mark.asyncio
async def test_no_target_reload_denied_without_cap_yaml_edit(hass):
    """automation.reload gates on cap_yaml_edit; an access key without it is denied at
    the tool gate and the service is never called."""
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _tool_call_service

    called: list = []

    async def _reload_handler(call):
        called.append(1)

    hass.services.async_register("automation", "reload", _reload_handler)

    access_key, _ = _make_access_key()
    access_key.cap_yaml_edit = "deny"
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _tool_call_service(
        {"service": {"domain": "automation", "name": "reload"}},
        access_key, hass, data, "rid-nt", "1.2.3.4",
    )
    assert outcome == "denied"
    assert result.get("isError") is True
    assert called == []


@pytest.mark.asyncio
async def test_no_target_reload_pending_under_confirm(hass):
    """cap_yaml_edit=confirm routes automation.reload through the approval gate: a
    PendingApproval is created (cap_name cap_yaml_edit, tool_name call_service) and
    the service is held, not called."""
    import asyncio as _asyncio

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.service import _tool_call_service

    class _ApprStore:
        def __init__(self) -> None:
            self._p: list = []
            self.async_lock = _asyncio.Lock()
            self.async_save = AsyncMock()

        def get_pending_approvals(self) -> list:
            return self._p

        def set_pending_approvals(self, v: list) -> None:
            self._p = v

        def get_settings(self):
            return SimpleNamespace(notify_on_approval=True)

    called: list = []

    async def _reload_handler(call):
        called.append(1)

    hass.services.async_register("automation", "reload", _reload_handler)

    access_key, _ = _make_access_key()
    access_key.cap_yaml_edit = "confirm"
    store = _ApprStore()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _tool_call_service(
        {"service": {"domain": "automation", "name": "reload"}},
        access_key, hass, data, "rid-nt2", "1.2.3.4",
    )
    assert outcome == "pending_approval"
    assert called == []
    assert len(store._p) == 1
    assert store._p[0]["cap_name"] == "cap_yaml_edit"
    assert store._p[0]["tool_name"] == "call_service"


@pytest.mark.asyncio
async def test_dry_run_no_target_reload_predicts_cap_yaml_edit(hass):
    """dry_run_service predicts a no-target reload from cap_yaml_edit (not from
    entity flattening), reporting system_service with no resolved entities."""
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.tools.discovery import _tool_dry_run_service

    access_key, _ = _make_access_key()
    access_key.cap_search = "allow"
    access_key.cap_yaml_edit = "confirm"
    store = MagicMock()
    store.get_settings.return_value = MagicMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())

    result, outcome, _res = await _tool_dry_run_service(
        {"service": {"domain": "automation", "name": "reload"}}, access_key, hass, data,
    )
    assert outcome == "allowed"
    body = json.loads(result["content"][0]["text"])
    assert body["system_service"] is True
    assert body["resolved_entities"] == []
    assert body["predicted_outcome"] == "pending_approval"
    assert body["would_execute"] is False


def test_inline_resolved_reports_execution_failure_with_executor_error():
    """An admin APPROVED but the executor failed: the inline-wait result must
    read as approved-but-failed with the executor's error, never as a plain
    rejection, which an agent treats as a refusal and retries."""
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _tool_inline_resolved

    approval = SimpleNamespace(
        id="appr-1", status="failed", closure_reason="execution_failed",
        result={"tool_result": {"isError": True, "content": [{"type": "text", "text": (
            "This configuration changed since you last read it (expected_hash no "
            "longer matches). Re-read it and reapply your change."
        )}]}, "outcome": "invalid_request"},
    )
    out = _tool_inline_resolved(approval)
    assert out["isError"] is True
    body = json.loads(out["content"][0]["text"])
    assert body["status"] == "execution_failed"
    assert "APPROVED" in body["message"]
    assert "expected_hash no longer matches" in body["message"]

    # A real admin rejection (no stored result) keeps the plain rejected shape.
    plain = SimpleNamespace(id="appr-2", status="rejected", closure_reason="not now", result=None)
    body2 = json.loads(_tool_inline_resolved(plain)["content"][0]["text"])
    assert body2["status"] == "rejected"
    assert "not now" in body2["message"]


# ---------------------------------------------------------------------------
# prompts/list + prompts/get for pass-through access keys.
#
# Both call sites wrap _get_ha_assist_api in a bare `except Exception`, so a failure
# constructing LLMContext (HA removed LLMContext.user_prompt, which makes a stale
# construction raise TypeError) is swallowed and both endpoints silently report no
# prompts. These pin both halves: that the context is built against the LIVE
# dataclass, and that the endpoint actually returns a prompt.
# ---------------------------------------------------------------------------


async def _assist_api_set_up(hass: HomeAssistant) -> None:
    """Set up the components that register Core's Assist LLM API."""
    for domain in ("homeassistant", "llm", "intent"):
        assert await async_setup_component(hass, domain, {})
    await hass.async_block_till_done()


def _llm_context():
    """A minimal LLMContext for asking Core for its Assist API directly."""
    from homeassistant.helpers import llm as ha_llm

    return ha_llm.LLMContext(platform="phoenix_mcp", context=None, language="en",
                             assistant="conversation", device_id=None)


@pytest.mark.asyncio
async def test_get_ha_assist_api_builds_a_context_the_live_ha_accepts(hass: HomeAssistant):
    """Constructing LLMContext must not raise on the installed HA, and Core's Assist API accepts it."""
    import dataclasses

    from homeassistant.helpers import llm as ha_llm

    from custom_components.phoenix_mcp.tool_dispatch import _get_ha_assist_api

    await _assist_api_set_up(hass)
    instance = await _get_ha_assist_api(hass)
    assert instance.api.id == ha_llm.LLM_API_ASSIST

    ctx = instance.llm_context
    assert isinstance(ctx, ha_llm.LLMContext)
    # Every field it was given is one the live dataclass declares. A field HA
    # removed (user_prompt) must not be passed.
    declared = {f.name for f in dataclasses.fields(ha_llm.LLMContext)}
    assert "platform" in declared and ctx.platform == "phoenix_mcp"
    assert "user_prompt" not in declared or hasattr(ctx, "user_prompt")


@pytest.mark.asyncio
async def test_prompts_list_returns_the_assist_prompt_for_a_pass_through_access_key(hass: HomeAssistant):
    """prompts/list returns the Assist prompt for a pass-through access key, not []."""
    from homeassistant.helpers import llm as ha_llm

    access_key, _ = _make_access_key()
    access_key.pass_through = True
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _assist_api_set_up(hass)
    # Core names its Assist API for the panel ("Device control"), not "Assist".
    api_name = (await ha_llm.async_get_api(hass, ha_llm.LLM_API_ASSIST, _llm_context())).api.name

    res, _m, _r, _o = await _dispatch_mcp(
        "prompts/list", 1, {}, access_key, hass, data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )

    prompts = res["result"]["prompts"]
    assert prompts, "pass-through prompts/list returned nothing; the Assist lookup is failing again"
    assert prompts[0]["name"] == f"Default prompt for Home Assistant {api_name}"


@pytest.mark.asyncio
async def test_a_hidden_entity_is_not_named_in_the_prompt_a_pass_through_key_gets(hass: HomeAssistant):
    """Home Assistant's Assist prompt names every exposed entity, so guardrails switch it for Phoenix's own."""
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
    from homeassistant.helpers import area_registry as ar, entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    secret = "Zebra Vault Light"
    access_key, _ = _make_access_key()
    access_key.pass_through = True
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    await _assist_api_set_up(hass)
    entry = MockConfigEntry(domain="demo")
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Hidden Cellar")
    registry = er.async_get(hass)
    ent = registry.async_get_or_create("light", "demo", "vault", config_entry=entry,
                                       suggested_object_id="zebra_vault", original_name=secret)
    registry.async_update_entity(ent.entity_id, area_id=area.id, name=secret)
    hass.states.async_set(ent.entity_id, "off", {"friendly_name": secret})
    async_expose_entity(hass, "conversation", ent.entity_id, True)

    async def prompt_text() -> str:
        res, *_ = await _dispatch_mcp("prompts/list", 1, {}, access_key, hass, data, "127.0.0.1",
                                      base_url="http://homeassistant.local")
        name = res["result"]["prompts"][0]["name"]
        res, *_ = await _dispatch_mcp("prompts/get", 2, {"name": name}, access_key, hass, data, "127.0.0.1",
                                      base_url="http://homeassistant.local")
        return res["result"]["messages"][0]["content"]["text"]

    assert secret in await prompt_text()
    await data.rules.async_set(hass, "entities", ent.entity_id, "hide")
    assert secret not in await prompt_text()


# --- the inline wait steps aside once a backlog exists (batch approval) --------


def _pending_for(approval_id: str, access_key_id: str = "tid") -> dict:
    """A stored pending record, shaped like _approval_record but addressable."""
    rec = _approval_record("pending")
    rec["id"] = approval_id
    rec["access_key_id"] = access_key_id
    return rec


@pytest.mark.asyncio
async def test_inline_wait_is_skipped_when_the_access_key_already_has_one_pending(hass):
    """The inline wait steps aside once the access key already has a backlog.

    The hold blocks a whole request and tool calls arrive one at a time, so approval
    N+1 cannot be CREATED until approval N stops waiting: at a 60s wait, twenty
    writes would take about twenty minutes to fill a queue meant to be reviewed in
    one go.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _pending_or_inline

    approval = SimpleNamespace(id="appr-2", tool_name="create_scene", expires_at=None)
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    access_key.id = "tid"
    # Something else from this access key is already waiting on the operator.
    data = _inline_wait_data([_pending_for("appr-1")])

    with patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm",
               new=AsyncMock()) as inline:
        _content, outcome, _resource = await _pending_or_inline(hass, data, access_key, approval)

    assert inline.await_count == 0
    assert outcome == "pending_approval"


@pytest.mark.asyncio
async def test_the_first_confirm_still_waits(hass):
    """A lone confirm keeps the interactive feel; only a backlog suppresses it.

    Also covers the instant-approve workflow: there each approval resolves in
    seconds, so the queue is empty again by the next call and every call waits.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _pending_or_inline

    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    access_key.id = "tid"
    data = _inline_wait_data([])

    sentinel = ({"content": []}, "pending_approval", "approval:create_scene:appr-1")
    with patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm",
               new=AsyncMock(return_value=sentinel)) as inline:
        out = await _pending_or_inline(hass, data, access_key, approval)

    assert inline.await_count == 1
    assert out is sentinel


@pytest.mark.asyncio
async def test_the_calls_own_approval_does_not_count_as_a_backlog(hass):
    """async_evaluate_capability stores this approval BEFORE the backlog check runs.

    Counting it would make the queue never look empty, so no call would ever wait
    and the inline feature would be silently dead for every access key.
    """
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _pending_or_inline

    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    access_key.id = "tid"
    # The ONLY pending record is this call's own.
    data = _inline_wait_data([_pending_for("appr-1")])

    with patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm",
               new=AsyncMock(return_value=("x", "pending_approval", "r"))) as inline:
        await _pending_or_inline(hass, data, access_key, approval)

    assert inline.await_count == 1


@pytest.mark.asyncio
async def test_another_access_keys_backlog_does_not_suppress_this_access_keys_wait(hass):
    """The queue is per access key: one agent's backlog must not change another's."""
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.tool_common import _pending_or_inline

    approval = SimpleNamespace(id="appr-2", tool_name="create_scene", expires_at=None)
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    access_key.id = "tid"
    data = _inline_wait_data([_pending_for("appr-9", access_key_id="someone-else")])

    with patch("custom_components.phoenix_mcp.tool_common._await_inline_confirm",
               new=AsyncMock(return_value=("x", "pending_approval", "r"))) as inline:
        await _pending_or_inline(hass, data, access_key, approval)

    assert inline.await_count == 1


# --- wait_for_approval over several ids (the staged-approval companion) -------


@pytest.mark.asyncio
async def test_wait_for_many_returns_at_once_when_all_already_resolved(hass):
    """No listener, no block: the common case after a batch approve."""
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    a = _approval_record("approved", result={"tool_result": {"content": []}})
    a["id"] = "appr-1"
    b = _approval_record("rejected", closure_reason="nope")
    b["id"] = "appr-2"
    data = _inline_wait_data([a, b])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, outcome, resource = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1", "appr-2"]}, access_key, hass, data)

    body = json.loads(content["content"][0]["text"])
    assert outcome == "allowed" and resource == "approvals:2"
    assert body["resolved"] is True and body["pending"] == []
    assert [x["status"] for x in body["approvals"]] == ["approved", "rejected"]
    # One approved-with-result in the set is enough: those changes are final.
    assert any("operator reviewed" in c["text"] for c in content["content"])


@pytest.mark.asyncio
async def test_wait_for_many_reports_which_ones_are_still_outstanding(hass):
    """A timeout is partial information, not a failure.

    The caller learns exactly which landed, so it can wait again for the rest
    instead of re-waiting the whole set.
    """
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    done = _approval_record("approved", result={"tool_result": {"content": []}})
    done["id"] = "appr-1"
    still = _approval_record("pending")
    still["id"] = "appr-2"
    data = _inline_wait_data([done, still])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, outcome, _r = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1", "appr-2"], "timeout": 0}, access_key, hass, data)

    body = json.loads(content["content"][0]["text"])
    assert outcome == "allowed"
    assert body["resolved"] is False and body["pending"] == ["appr-2"]


@pytest.mark.asyncio
async def test_wait_for_many_refuses_another_access_keys_approval(hass):
    """Byte-identical to an unknown id, so it cannot enumerate another queue."""
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    other = _approval_record("pending")
    other["id"] = "appr-1"
    other["access_key_id"] = "someone-else"
    data = _inline_wait_data([other])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    theirs, outcome_theirs, _r1 = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1"]}, access_key, hass, data)
    ghost, outcome_ghost, _r2 = await _tool_wait_for_approval(
        {"approval_ids": ["appr-nope"]}, access_key, hass, data)

    assert outcome_theirs == outcome_ghost == "not_found"
    # Identical apart from echoing the caller's own id back.
    assert json.dumps(theirs).replace("appr-1", "<id>") == json.dumps(ghost).replace("appr-nope", "<id>")


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", [[], "appr-1", ["appr-1", ""], ["appr-1", 7]])
async def test_wait_for_many_rejects_a_malformed_list(hass, bad):
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    data = _inline_wait_data([])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"
    _content, outcome, _r = await _tool_wait_for_approval(
        {"approval_ids": bad}, access_key, hass, data)
    assert outcome == "invalid_request"


def _authoring_result(is_error: bool = False, text: str | None = None) -> dict:
    """An executor result shaped like a real authoring write.

    edit_automation echoes the config it wrote, which is what makes a batch of
    them large; the size is the point of the tests below, so this is generated
    rather than stubbed as an empty content list.
    """
    body = text if text is not None else json.dumps({
        "success": True,
        "automation_id": "1699999999999",
        "config": {
            "alias": "Bedroom climate control",
            "trigger": [{"platform": "state", "entity_id": f"sensor.temp_{i}"} for i in range(12)],
            "action": [{"service": "climate.set_temperature",
                        "target": {"entity_id": "climate.main_bedroom_a_c"},
                        "data": {"temperature": 24, "hvac_mode": "cool"}} for _ in range(6)],
        },
    })
    out: dict = {"content": [{"type": "text", "text": body}]}
    if is_error:
        out["isError"] = True
    return out


@pytest.mark.asyncio
async def test_wait_for_many_summarizes_results_so_a_batch_fits_in_one_reply(hass):
    """A batch of approved authoring writes fits in one reply.

    Each record echoes the config it wrote, which is right for ONE approval but
    makes a batch undeliverable (a dozen such writes run to tens of kilobytes). The
    caller asked which writes landed, and the size of the answer must not stop it
    from finding out.
    """
    from custom_components.phoenix_mcp.const import MAX_APPROVAL_RESULT_CHARS
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    records = []
    for i in range(12):
        rec = _approval_record("approved", result={"tool_result": _authoring_result()})
        rec["id"] = f"appr-{i}"
        rec["tool_name"] = "edit_automation"
        records.append(rec)
    data = _inline_wait_data(records)
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, outcome, _r = await _tool_wait_for_approval(
        {"approval_ids": [r["id"] for r in records]}, access_key, hass, data)

    raw = content["content"][0]["text"]
    body = json.loads(raw)
    assert outcome == "allowed"
    assert len(body["approvals"]) == 12
    # Every status still reaches the caller, which is what was asked for.
    assert all(a["status"] == "approved" for a in body["approvals"])
    # The full config does not. One record's own text is longer than the cap, so
    # this asserts the clip really engaged rather than that the fixture was small.
    assert all(a["result_truncated"] is True for a in body["approvals"])
    assert all(len(a["result_text"]) == MAX_APPROVAL_RESULT_CHARS for a in body["approvals"])
    assert "result" not in body["approvals"][0]
    # The whole point is the size: unsummarized records would be many times this.
    assert len(raw) < 12 * (MAX_APPROVAL_RESULT_CHARS + 600)
    assert "get_approval_status" in body["note"]


@pytest.mark.asyncio
async def test_wait_for_many_keeps_a_failed_execution_readable(hass):
    """The asymmetry that makes the summary safe.

    A success only has to say it succeeded, but an agent told "rejected" with the
    executor's reason buried retries the same doomed call in a loop. Error text is
    short, so it survives the clip intact.
    """
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    reason = "Content hash mismatch: automations.yaml changed since you read it. Re-read and retry."
    bad = _approval_record(
        "failed", result={"tool_result": _authoring_result(is_error=True, text=reason)},
        closure_reason="execution_failed")
    bad["id"] = "appr-1"
    good = _approval_record("approved", result={"tool_result": _authoring_result()})
    good["id"] = "appr-2"
    data = _inline_wait_data([bad, good])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, _o, _r = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1", "appr-2"]}, access_key, hass, data)

    first, second = json.loads(content["content"][0]["text"])["approvals"]
    assert first["result_is_error"] is True
    assert first["result_text"] == reason  # whole message, not a clipped head
    assert first["result_truncated"] is False
    assert first["closure_reason"] == "execution_failed"
    assert second["result_is_error"] is False


@pytest.mark.asyncio
async def test_single_id_wait_still_returns_the_full_result(hass):
    """The summary is the PLURAL form's rule only.

    A caller that wants everything about one approval has a way to ask, which is
    what the batch note points at; narrowing both forms would leave none.
    """
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    rec = _approval_record("approved", result={"tool_result": _authoring_result()})
    rec["id"] = "appr-1"
    data = _inline_wait_data([rec])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    # The retired single id is read as a one-item approval_ids list, the plural form.
    content, outcome, _r = await _tool_wait_for_approval({"approval_id": "appr-1"}, access_key, hass, data)
    assert outcome != "invalid_request" and not content.get("isError")


@pytest.mark.asyncio
async def test_wait_for_many_reports_a_pending_record_with_no_result_fields(hass):
    """A record that never ran has nothing to summarize, and an empty
    result_text would read as an executor that returned nothing."""
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    still = _approval_record("pending")
    still["id"] = "appr-1"
    data = _inline_wait_data([still])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, _o, _r = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1"], "timeout": 0}, access_key, hass, data)

    entry = json.loads(content["content"][0]["text"])["approvals"][0]
    assert entry["status"] == "pending"
    assert "result_text" not in entry and "result_is_error" not in entry


@pytest.mark.asyncio
async def test_wait_for_many_dedupes_repeated_ids(hass):
    """A repeated id would otherwise be reported twice and count against itself."""
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    rec = _approval_record("approved", result={"tool_result": {"content": []}})
    rec["id"] = "appr-1"
    data = _inline_wait_data([rec])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, _o, resource = await _tool_wait_for_approval(
        {"approval_ids": ["appr-1", "appr-1"]}, access_key, hass, data)

    body = json.loads(content["content"][0]["text"])
    assert len(body["approvals"]) == 1 and resource == "approvals:1"


@pytest.mark.asyncio
async def test_single_id_form_is_untouched(hass):
    """The plural form is additive; existing callers keep the object shape."""
    from custom_components.phoenix_mcp.tools.approvals import _tool_wait_for_approval

    rec = _approval_record("approved", result={"tool_result": {"content": []}})
    data = _inline_wait_data([rec])
    access_key = _make_physical_access_key("confirm")
    access_key.id = "tid"

    content, outcome, _r = await _tool_wait_for_approval(
        {"approval_id": "appr-1"}, access_key, hass, data)
    assert outcome != "invalid_request" and not content.get("isError")


@pytest.mark.parametrize("domain,service", [("notify", "persistent_notification"), ("persistent_notification", "create"), ("logbook", "log")])
async def test_untargeted_service_refusal_explains_unsupported_targetless_calls(hass, domain, service):
    from custom_components.phoenix_mcp.tools.service import (
        _tool_call_service,
        _execute_call_service,
    )

    access_key, _ = _make_access_key(pass_through=True)
    access_key.cap_notify = "allow"
    data = _make_data(access_key)
    hass.data[DOMAIN] = data
    for handler in (_tool_call_service, _execute_call_service):
        args = ({"service": {"domain": domain, "name": service, "data": {"message": "fixture"}}}
                if handler is _tool_call_service else
                {"domain": domain, "service": service, "service_data": {"message": "fixture"}})
        response, outcome, _ = await handler(args, access_key, hass, data)
        assert outcome == "invalid_request"
        assert "Targetless services outside the supported allowlist are unavailable" in response["content"][0]["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "started"), [("approved", True), ("rejected", False)])
async def test_an_approved_inline_result_counts_as_dispatched(hass, status, started):
    """The approved run may have written, so its result must not read as refused before write."""
    import asyncio
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.request_authority import DispatchProgress, dispatch_progress
    from custom_components.phoenix_mcp.tool_common import _await_inline_confirm

    record = _approval_record(status, result={"tool_result": {"content": [{"type": "text", "text": "failed after writing"}],
                                                             "isError": True}, "outcome": "invalid_request"}) \
        if status == "approved" else _approval_record(status, closure_reason="admin_cancelled")
    data = _inline_wait_data([record])
    access_key = _make_physical_access_key("confirm")
    access_key.confirm_inline_wait_seconds = 60
    approval = SimpleNamespace(id="appr-1", tool_name="create_scene", expires_at=None)
    progress = DispatchProgress(tracked=True)
    token = dispatch_progress.set(progress)
    try:
        task = asyncio.create_task(_await_inline_confirm(hass, data, access_key, approval))
        await asyncio.sleep(0.01)
        hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "appr-1"})
        await task
    finally:
        dispatch_progress.reset(token)
    assert progress.started is started


@pytest.mark.asyncio
@pytest.mark.parametrize("method", ["approval/executed", "approval/approved", "foo/bar"])
async def test_a_client_method_never_names_its_audit_row(method, hass: HomeAssistant):
    """The audit log picks the approval trail ring and its fold rule by method name."""
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    from custom_components.phoenix_mcp.audit import AuditLog

    access_key, _ = _make_access_key()
    data = _make_data(access_key)
    data.audit = AuditLog(maxlen=100)
    data.store.get_settings.return_value = GlobalSettings()
    hass = await prepare_mcp_hass(hass, data)
    for index in range(150):
        _result, logged, _r, outcome = await _dispatch_mcp(
            method, index, {}, access_key, hass, data, "127.0.0.1", base_url="http://homeassistant.local")
        assert (logged, outcome) == ("unknown", "not_implemented")
    rows = data.audit.query(limit=200)
    assert rows and {row.method for row in rows} == {"unknown"}
    # Folded like any other cheap refusal, and kept in the ordinary ring only.
    assert len(rows) < 150
