"""Tests for the MCP protocol layer: discovery, version negotiation, unknown methods.

These cover what a client learns before anything about Home Assistant: which
protocol revisions the transport claims, who the server says it is, and what
happens to a method it does not implement. The version list is a compliance
CLAIM (a client may assume every MUST of a listed revision is honored), so the
pins assert what is deliberately ABSENT as well as what is present.
"""

from __future__ import annotations

import ast
import hashlib
import inspect
import json
import re
import textwrap
from unittest.mock import patch

import pytest
import yaml
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp import const, mcp_transport, skill_view, skills, tool_dispatch
from custom_components.phoenix_mcp.const import (
    DOMAIN,
    MCP_DISCOVER_TTL_MS,
    MCP_LEGACY_PROTOCOL_VERSION_PREFERRED,
    MCP_LEGACY_PROTOCOL_VERSIONS,
    MCP_PROTOCOL_VERSIONS,
)
from custom_components.phoenix_mcp.tool_dispatch import _MCP_METHODS, _dispatch_mcp

from tests.runtime_fixtures import FakeStream as _FakeStream, make_sse_request as _make_request, stream_patch as _stream_patch, sse_view as _view
from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

_BASE_URL = "http://homeassistant.local"
# The running test's Home Assistant, set by the _core fixture.
_CORE: dict[str, HomeAssistant] = {}


@pytest.fixture(autouse=True)
async def _core(hass: HomeAssistant):
    """Real Core for every test here, with the components the MCP tools need set up."""
    await prepare_mcp_hass(hass, _make_data())
    _CORE["hass"] = hass
    yield
    _CORE.clear()


def _env(**access_key_kwargs):
    access_key, raw = _make_access_key(**access_key_kwargs)
    data = _make_data(access_key)
    hass = _CORE["hass"]
    hass.data[DOMAIN] = data
    return access_key, raw, data, hass


def _strict_env(**access_key_kwargs):
    access_key, raw, data, hass = _env(**access_key_kwargs)
    data.mcp_sessions.clear()
    return access_key, raw, data, hass


def _delete_request(raw_access_key: str, session_id: str | None = None):
    headers = {"Mcp-Session-Id": session_id} if session_id is not None else None
    request = _make_request({}, "application/json", raw_access_key, headers)
    request.method = "DELETE"
    return request


def _modern_body(method: str, *, msg_id=1, params: dict | None = None) -> dict:
    modern_params = dict(params or {})
    modern_params["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "test-client", "version": "1.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    return {"jsonrpc": "2.0", "id": msg_id, "method": method, "params": modern_params}


def _modern_headers(method: str, name: str | None = None) -> dict[str, str]:
    headers = {
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": method,
    }
    if name is not None:
        headers["Mcp-Name"] = name
    return headers


async def _dispatch(method: str, params: dict | None = None, msg_id=1, **access_key_kwargs):
    access_key, _raw, data, hass = _env(**access_key_kwargs)
    return await _dispatch_mcp(
        method, msg_id, params or {}, access_key, hass, data, "127.0.0.1",
        base_url=_BASE_URL,
    )


# --- server/discover ---------------------------------------------------------


class TestServerDiscover:
    async def test_returns_versions_capabilities_and_identity(self):
        resp, method, resource, outcome = await _dispatch("server/discover")

        result = resp["result"]
        assert result["supportedVersions"] == list(MCP_PROTOCOL_VERSIONS)
        assert result["capabilities"] == tool_dispatch._SERVER_CAPABILITIES
        assert result["resultType"] == "complete"
        assert result["ttlMs"] == MCP_DISCOVER_TTL_MS
        server_info = result["_meta"]["io.modelcontextprotocol/serverInfo"]
        assert server_info["name"] == "Phoenix MCP"
        assert server_info["version"]
        assert (method, resource, outcome) == (
            "server/discover", "/api/phoenix-mcp", "allowed")

    async def test_initialize_and_discover_name_the_same_server_with_its_icon(self):
        discovered, *_ = await _dispatch("server/discover")
        initialized, *_ = await _dispatch("initialize", {"protocolVersion": "2025-03-26"})
        server_info = discovered["result"]["_meta"]["io.modelcontextprotocol/serverInfo"]
        assert server_info == initialized["result"]["serverInfo"]
        assert server_info["icons"] == [
            {"src": f"{_BASE_URL}/local/phoenix-mcp/icon.png", "mimeType": "image/png", "sizes": ["256x256"]},
            {"src": f"{_BASE_URL}/local/phoenix-mcp/icon@2x.png", "mimeType": "image/png", "sizes": ["512x512"]},
        ]

    async def test_cache_scope_is_private_never_public(self):
        # The instructions name THIS access key's confirm-gated capabilities. A
        # "public" scope invites a shared intermediary to hand one access key's
        # answer to the next access key reaching it through the same proxy.
        resp, _m, _r, _o = await _dispatch("server/discover")
        assert resp["result"]["cacheScope"] == "private"

    async def test_instructions_are_access_key_aware(self):
        # discover carries instructions because a client on a revision with no
        # initialize would otherwise never learn which capabilities are
        # approval-gated.
        resp, _m, _r, _o = await _dispatch(
            "server/discover", cap_automation_write="confirm")
        instructions = resp["result"]["instructions"]
        assert "cap_automation_write" in instructions
        assert "GetDateTime" in instructions
        assert "timestamps may be returned in UTC" in instructions
        assert "Present the local date and time directly" in instructions

    async def test_capabilities_are_the_same_claim_as_initialize(self):
        # One definition, so a client reading only one of the two never learns
        # something different from a client reading the other.
        discover, _m, _r, _o = await _dispatch("server/discover")
        initialize, _m2, _r2, _o2 = await _dispatch("initialize")
        assert discover["result"]["capabilities"] == initialize["result"]["capabilities"]

    async def test_advertises_no_push_capability(self):
        # Stateless transport: nothing is held open to push a list-changed down,
        # and saying otherwise would have clients wait for a signal that never
        # arrives instead of re-listing.
        caps = tool_dispatch._SERVER_CAPABILITIES
        assert caps["tools"]["listChanged"] is False
        assert caps["resources"]["subscribe"] is False

    async def test_is_audited(self):
        access_key, _raw, data, hass = _env()
        with patch.object(tool_dispatch, "_log") as logged:
            await _dispatch_mcp(
                "server/discover", 1, {}, access_key, hass, data, "127.0.0.1",
                base_url=_BASE_URL)
        assert logged.call_count == 1
        assert logged.call_args.kwargs["method"] == "server/discover"
        assert logged.call_args.kwargs["outcome"] == "allowed"

    async def test_requires_a_access_key(self):
        # The spec presents discover as a pre-flight call, which makes
        # "it can be unauthenticated" an easy assumption. It carries this
        # access key's own capability primer, so it is behind the access key like
        # everything else on this endpoint.
        _access_key, raw, data, hass = _env()
        data.store.get_access_key_by_hash.return_value = None
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 1, "method": "server/discover"},
            "application/json", raw))
        assert resp.status == 401

    async def test_no_handshake_required(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            _modern_body("server/discover", msg_id=9),
            "application/json", raw, _modern_headers("server/discover")))
        assert resp.status == 200
        assert json.loads(resp.text)["result"]["supportedVersions"]


# --- protocol version negotiation --------------------------------------------


class TestProtocolVersions:
    async def test_initialize_echoes_a_supported_version(self):
        resp, _m, _r, _o = await _dispatch(
            "initialize", {"protocolVersion": MCP_LEGACY_PROTOCOL_VERSION_PREFERRED})
        assert resp["result"]["protocolVersion"] == MCP_LEGACY_PROTOCOL_VERSION_PREFERRED

    async def test_initialize_echoes_a_non_preferred_supported_version(self):
        # The assertion above is vacuous while the list holds one entry: echoing
        # the request and always answering with the preferred version give the
        # same string. Pin the behaviour against a two-version server. Patched
        # on mcp_transport (the reader), not const; patching the definition module
        # would not reach the already-imported name.
        with patch.object(tool_dispatch, "MCP_LEGACY_PROTOCOL_VERSIONS", ("2025-11-25", "2025-03-26")), \
             patch.object(tool_dispatch, "MCP_LEGACY_PROTOCOL_VERSION_PREFERRED", "2025-11-25"):
            resp, _m, _r, _o = await _dispatch(
                "initialize", {"protocolVersion": "2025-03-26"})
        assert resp["result"]["protocolVersion"] == "2025-03-26"

    async def test_discover_reports_every_supported_version(self):
        with patch.object(tool_dispatch, "MCP_PROTOCOL_VERSIONS", ("2026-01-01", "2025-03-26")):
            resp, _m, _r, _o = await _dispatch("server/discover")
        assert resp["result"]["supportedVersions"] == ["2026-01-01", "2025-03-26"]

    async def test_initialize_names_its_preferred_version_for_an_unknown_one(self):
        resp, _m, _r, _o = await _dispatch(
            "initialize", {"protocolVersion": "1900-01-01"})
        assert resp["result"]["protocolVersion"] == MCP_LEGACY_PROTOCOL_VERSION_PREFERRED

    async def test_initialize_without_a_requested_version(self):
        resp, _m, _r, _o = await _dispatch("initialize", {})
        assert resp["result"]["protocolVersion"] == MCP_LEGACY_PROTOCOL_VERSION_PREFERRED

    @pytest.mark.parametrize(
        "bogus", [None, 42, ["2025-03-26"], {"v": "2025-03-26"}, True])
    async def test_initialize_survives_a_wrong_shaped_version(self, bogus):
        # A model (or a malformed client) does not always send what the schema
        # declares. Tuple membership compares rather than hashes, so an
        # unhashable value degrades to the preferred version instead of raising.
        resp, _m, _r, _o = await _dispatch(
            "initialize", {"protocolVersion": bogus})
        assert resp["result"]["protocolVersion"] == MCP_LEGACY_PROTOCOL_VERSION_PREFERRED

    def test_versions_claim_only_the_two_implemented_eras(self):
        assert "2025-06-18" not in MCP_PROTOCOL_VERSIONS
        assert MCP_PROTOCOL_VERSIONS == ("2026-07-28", "2025-03-26")
        assert MCP_LEGACY_PROTOCOL_VERSIONS == ("2025-03-26",)

    def test_version_list_is_ordered_newest_first(self):
        assert list(MCP_PROTOCOL_VERSIONS) == sorted(MCP_PROTOCOL_VERSIONS, reverse=True)


class TestModernProtocolEra:
    @pytest.mark.parametrize(
        "body,headers",
        [
            (
                {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}},
                {
                    "MCP-Protocol-Version": "2026-07-28",
                    "Mcp-Method": "tools/call",
                    "Mcp-Name": "ping",
                },
            ),
            (
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "result": {"ok": True},
                    "params": {
                        "_meta": {
                            "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                        },
                    },
                },
                {},
            ),
        ],
    )
    async def test_client_response_object_is_rejected_before_modern_header_validation(
        self, body, headers
    ):
        """A client response cannot bypass required modern metadata mirrors."""
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            body, "application/json", raw, headers))
        assert resp.status == 400
        assert json.loads(resp.text)["error"]["code"] == -32600

    async def test_modern_result_has_discriminator_identity_and_private_cache_hints(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            _modern_body("tools/list"),
            "application/json",
            raw,
            _modern_headers("tools/list"),
        ))
        result = json.loads(resp.text)["result"]
        assert result["resultType"] == "complete"
        assert result["ttlMs"] == 0
        assert result["cacheScope"] == "private"
        assert result["_meta"]["io.modelcontextprotocol/serverInfo"]["name"] == "Phoenix MCP"

    async def test_ping_is_not_a_modern_method(self):
        """2026-07-28 removed ping; the legacy era still answers it."""
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            _modern_body("ping"), "application/json", raw, _modern_headers("ping")))
        assert resp.status == 404
        assert json.loads(resp.text)["error"]["code"] == -32601

    async def test_header_body_version_mismatch_is_a_recognized_modern_error(self):
        _access_key, raw, _data, hass = _strict_env()
        headers = _modern_headers("ping")
        headers["MCP-Protocol-Version"] = "1900-01-01"
        resp = await _view(hass).post(_make_request(
            _modern_body("ping"), "application/json", raw, headers))
        assert resp.status == 400
        assert json.loads(resp.text)["error"]["code"] == -32020

    async def test_unsupported_version_lists_both_supported_eras(self):
        _access_key, raw, _data, hass = _strict_env()
        body = _modern_body("ping")
        body["params"]["_meta"][
            "io.modelcontextprotocol/protocolVersion"
        ] = "1900-01-01"
        headers = _modern_headers("ping")
        headers["MCP-Protocol-Version"] = "1900-01-01"
        resp = await _view(hass).post(_make_request(
            body, "application/json", raw, headers))
        error = json.loads(resp.text)["error"]
        assert resp.status == 400
        assert error["code"] == -32022
        assert error["data"] == {
            "supported": list(MCP_PROTOCOL_VERSIONS),
            "requested": "1900-01-01",
        }

    async def test_method_and_name_headers_are_validated(self):
        _access_key, raw, _data, hass = _strict_env()
        body = _modern_body("tools/call", params={"name": "ping", "arguments": {}})
        for headers in (
            _modern_headers("tools/list", "ping"),
            _modern_headers("tools/call", "another-tool"),
        ):
            resp = await _view(hass).post(_make_request(
                body, "application/json", raw, headers))
            assert resp.status == 400
            assert json.loads(resp.text)["error"]["code"] == -32020

    async def test_modern_batch_is_rejected_before_dispatch(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            [_modern_body("ping")],
            "application/json",
            raw,
            _modern_headers("ping"),
        ))
        assert resp.status == 400
        assert json.loads(resp.text)["error"]["code"] == -32600

    async def test_modern_initialize_is_not_a_supported_method(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            _modern_body("initialize"),
            "application/json",
            raw,
            _modern_headers("initialize"),
        ))
        assert resp.status == 404
        assert json.loads(resp.text)["error"]["code"] == -32601


class TestRequestCorrelation:
    @pytest.mark.parametrize(
        ("body", "headers", "status", "code"),
        [
            (
                {"jsonrpc": "2.0", "id": 1, "method": []},
                {},
                200,
                -32600,
            ),
            (
                {"jsonrpc": "2.0", "id": 1, "result": {"ok": True}},
                {"MCP-Protocol-Version": "2026-07-28"},
                400,
                -32600,
            ),
            (
                _modern_body("ping"),
                {"MCP-Protocol-Version": "1900-01-01", "Mcp-Method": "ping"},
                400,
                -32020,
            ),
            (
                {
                    **_modern_body("ping"),
                    "params": {
                        "_meta": {
                            "io.modelcontextprotocol/protocolVersion": "1900-01-01",
                            "io.modelcontextprotocol/clientCapabilities": {},
                        },
                    },
                },
                {"MCP-Protocol-Version": "1900-01-01", "Mcp-Method": "ping"},
                400,
                -32022,
            ),
            (
                {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
                {},
                400,
                -32000,
            ),
        ],
    )
    async def test_authenticated_protocol_failures_are_audited_with_response_id(
        self, body, headers, status, code,
    ):
        _access_key, raw, _data, hass = _strict_env()
        with patch.object(mcp_transport, "_log") as logged:
            resp = await _view(hass).post(_make_request(
                body, "application/json", raw, headers))
        assert resp.status == status
        assert json.loads(resp.text)["error"]["code"] == code
        logged.assert_called_once()
        assert logged.call_args.kwargs["request_id"] == resp.headers[
            "X-Phoenix-Request-ID"
        ]
        assert logged.call_args.kwargs["outcome"] == "invalid_request"

    async def test_json_audit_row_uses_the_http_request_id(self):
        _access_key, raw, _data, hass = _env()
        with patch.object(tool_dispatch, "_log") as logged:
            resp = await _view(hass).post(_make_request(
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                "application/json",
                raw,
            ))
        request_id = resp.headers["X-Phoenix-Request-ID"]
        assert [call.kwargs["request_id"] for call in logged.call_args_list] == [
            request_id
        ]

    async def test_sse_audit_row_uses_the_http_request_id(self):
        _access_key, raw, _data, hass = _env()
        stream = _FakeStream()
        with _stream_patch(stream), patch.object(tool_dispatch, "_log") as logged:
            await _view(hass).post(_make_request(
                {"jsonrpc": "2.0", "id": 1, "method": "ping"},
                "text/event-stream",
                raw,
            ))
        request_id = stream.headers["X-Phoenix-Request-ID"]
        assert [call.kwargs["request_id"] for call in logged.call_args_list] == [
            request_id
        ]

    async def test_notification_audit_row_uses_the_http_request_id(self):
        _access_key, raw, _data, hass = _env()
        with patch.object(tool_dispatch, "_log") as logged:
            resp = await _view(hass).post(_make_request(
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                "application/json",
                raw,
            ))
        request_id = resp.headers["X-Phoenix-Request-ID"]
        assert resp.status == 202
        assert [call.kwargs["request_id"] for call in logged.call_args_list] == [
            request_id
        ]

    async def test_era_rejected_method_audit_row_uses_the_http_request_id(self):
        _access_key, raw, _data, hass = _strict_env()
        with patch.object(mcp_transport, "_log") as logged:
            resp = await _view(hass).post(_make_request(
                _modern_body("initialize"),
                "application/json",
                raw,
                _modern_headers("initialize"),
            ))
        request_id = resp.headers["X-Phoenix-Request-ID"]
        assert resp.status == 404
        assert [call.kwargs["request_id"] for call in logged.call_args_list] == [
            request_id
        ]

    async def test_legacy_batch_audit_rows_share_the_parent_http_request_id(self):
        _access_key, raw, _data, hass = _env()
        body = [
            {"jsonrpc": "2.0", "id": 1, "method": "ping"},
            {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        ]
        with patch.object(tool_dispatch, "_log") as logged:
            resp = await _view(hass).post(_make_request(
                body, "application/json", raw))
        request_id = resp.headers["X-Phoenix-Request-ID"]
        assert [call.kwargs["request_id"] for call in logged.call_args_list] == [
            request_id,
            request_id,
        ]


class TestLegacyProtocolEra:
    @staticmethod
    def _initialize_body() -> dict:
        return {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "legacy-client", "version": "1.0"},
            },
        }

    async def test_initialize_session_then_initialized_notification_enables_operations(self):
        _access_key, raw, _data, hass = _strict_env()
        init = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        session_id = init.headers["Mcp-Session-Id"]
        init_result = json.loads(init.text)["result"]
        assert init_result["protocolVersion"] == "2025-03-26"
        assert "resultType" not in init_result

        session_headers = {"Mcp-Session-Id": session_id}
        premature = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            "application/json", raw, session_headers))
        assert premature.status == 400

        initialized = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            "application/json", raw, session_headers))
        assert initialized.status == 202

        tools = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
            "application/json", raw, session_headers))
        assert tools.status == 200
        assert "resultType" not in json.loads(tools.text)["result"]

    async def test_operation_without_initialize_is_refused(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            "application/json", raw))
        assert resp.status == 400
        assert json.loads(resp.text)["error"]["code"] == -32000

    async def test_unknown_supplied_session_returns_recovery_404(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            "application/json",
            raw,
            {"Mcp-Session-Id": "unknown-session"},
        ))
        assert resp.status == 404
        assert json.loads(resp.text)["error"]["code"] == -32000

    async def test_expired_supplied_session_returns_recovery_404(self):
        _access_key, raw, data, hass = _strict_env()
        init = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        session_id = init.headers["Mcp-Session-Id"]
        data.mcp_sessions[session_id]["last_seen"] -= 3601

        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            "application/json",
            raw,
            {"Mcp-Session-Id": session_id},
        ))
        assert resp.status == 404

    async def test_delete_releases_session_and_reclaims_per_access_key_quota(self):
        _access_key, raw, data, hass = _strict_env()
        session_ids = []
        for _ in range(mcp_transport._MCP_LEGACY_SESSION_ACCESS_KEY_LIMIT):
            init = await _view(hass).post(_make_request(
                self._initialize_body(), "application/json", raw))
            assert init.status == 200
            session_ids.append(init.headers["Mcp-Session-Id"])
        for session_id in session_ids:
            data.mcp_sessions[session_id]["in_use"] = 1

        exhausted = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        assert exhausted.status == 429

        closed = await _view(hass).delete(_delete_request(raw, session_ids[0]))
        assert closed.status == 204
        assert session_ids[0] not in data.mcp_sessions

        retried = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        assert retried.status == 200
        assert retried.headers["Mcp-Session-Id"] not in session_ids
        assert len(data.mcp_sessions) == mcp_transport._MCP_LEGACY_SESSION_ACCESS_KEY_LIMIT

    async def test_delete_releases_global_legacy_session_slot(self):
        access_key, raw, data, hass = _strict_env()
        session_id = "owned-session"
        now = mcp_transport.time.monotonic()
        data.mcp_sessions[session_id] = {"access_key_id": access_key.id, "last_seen": now, "in_use": 1}
        for index in range(mcp_transport._MCP_LEGACY_SESSION_LIMIT - 1):
            data.mcp_sessions[f"other-{index}"] = {
                "access_key_id": f"other-access-key-{index}",
                "last_seen": now,
            }

        exhausted = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        assert exhausted.status == 429

        closed = await _view(hass).delete(_delete_request(raw, session_id))
        assert closed.status == 204
        assert session_id not in data.mcp_sessions

        retried = await _view(hass).post(_make_request(
            self._initialize_body(), "application/json", raw))
        assert retried.status == 200
        assert len(data.mcp_sessions) == mcp_transport._MCP_LEGACY_SESSION_LIMIT

    async def test_delete_requires_auth_and_preserves_another_access_keys_session(self):
        _access_key, raw, data, hass = _strict_env()
        session_id = "foreign-session"
        data.mcp_sessions[session_id] = {
            "access_key_id": "another-access-key",
            "last_seen": mcp_transport.time.monotonic(),
        }

        data.store.get_access_key_by_hash.return_value = None
        unauthorized = await _view(hass).delete(_delete_request(raw, session_id))
        assert unauthorized.status == 401
        assert session_id in data.mcp_sessions

        data.store.get_access_key_by_hash.return_value = _access_key
        foreign = await _view(hass).delete(_delete_request(raw, session_id))
        assert foreign.status == 404
        assert json.loads(foreign.text)["error"] == "not_found"
        assert session_id in data.mcp_sessions

    async def test_delete_requires_a_session_id(self):
        _access_key, raw, _data, hass = _strict_env()
        response = await _view(hass).delete(_delete_request(raw))
        assert response.status == 400
        assert json.loads(response.text)["error"] == "invalid_request"

    async def test_initialize_must_not_be_batched(self):
        _access_key, raw, _data, hass = _strict_env()
        resp = await _view(hass).post(_make_request(
            [self._initialize_body()], "application/json", raw))
        assert resp.status == 400
        assert json.loads(resp.text)["error"]["code"] == -32600


# --- Skills extension --------------------------------------------------------


class TestSkillsExtension:
    """The Phoenix skill over MCP: one skill, trimmed to the key's tools, whose manifest matches the bytes served."""

    _SKILL = "skill://phoenix/SKILL.md"

    async def _modern(self, method: str, params: dict | None = None, *, access_key_setup=None):
        access_key, raw, data, hass = _strict_env()
        if access_key_setup is not None:
            access_key_setup(access_key)
        name = (params or {}).get("uri") if method == "resources/read" else None
        resp = await _view(hass).post(_make_request(
            _modern_body(method, params=params), "application/json", raw,
            _modern_headers(method, name)))
        return resp, json.loads(resp.text)

    async def test_discover_declares_the_extension_and_resources(self):
        resp, *_ = await _dispatch("server/discover")
        capabilities = resp["result"]["capabilities"]
        assert capabilities["extensions"] == {"io.modelcontextprotocol/skills": {}}
        assert "resources" in capabilities
        # directoryRead is not claimed: Phoenix has no resources/directory/read.
        assert "resources/directory/read" not in _MCP_METHODS

    async def test_initialize_declares_the_extension_too(self):
        # Claude Code connects with initialize and reads the extension from its
        # capabilities; it never calls server/discover.
        resp, *_ = await _dispatch("initialize", {"protocolVersion": "2025-03-26"})
        assert resp["result"]["capabilities"]["extensions"] == {"io.modelcontextprotocol/skills": {}}

    async def test_list_entry_carries_frontmatter_and_a_manifest_of_the_served_bytes(self):
        resp, body = await self._modern("skills/list")
        assert resp.status == 200
        result = body["result"]
        assert result["resultType"] == "complete"
        assert result["ttlMs"] == const.MCP_SKILL_TTL_MS
        assert result["cacheScope"] == "private"
        assert "nextCursor" not in result
        [skill] = result["skills"]
        assert skill["uri"] == self._SKILL
        frontmatter = skill["frontmatter"]
        assert set(frontmatter) == {"name", "description"}
        assert frontmatter["name"] == "phoenix"
        # The SKILL.md parent directory must equal the skill's name.
        assert skill["uri"].split("/")[-2] == frontmatter["name"]
        assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", frontmatter["name"])
        assert 1 <= len(frontmatter["description"]) <= 1024
        assert frontmatter["description"].startswith("Use when controlling, inspecting, or configuring")

        _read_resp, read = await self._modern("resources/read", {"uri": self._SKILL})
        [content] = read["result"]["contents"]
        served = content["text"].encode("utf-8")
        [manifest] = skill["resources"]
        assert manifest == {
            "uri": self._SKILL,
            "digest": "sha256:" + hashlib.sha256(served).hexdigest(),
            "size": len(served),
        }
        assert re.fullmatch(r"sha256:[0-9a-f]{64}", manifest["digest"])

    async def test_frontmatter_is_the_files_own_frontmatter(self):
        _resp, body = await self._modern("skills/list")
        text = skill_view.PHOENIX_SKILL_MARKDOWN
        head = text.split("---\n", 2)[1]
        assert body["result"]["skills"][0]["frontmatter"] == yaml.safe_load(head)

    async def test_read_serves_the_guide_trimmed_to_the_tools_this_key_lists(self):
        _resp, listed = await self._modern("tools/list")
        tools = frozenset(tool["name"] for tool in listed["result"]["tools"])
        resp, body = await self._modern("resources/read", {"uri": self._SKILL})
        assert resp.status == 200
        result = body["result"]
        assert result["contents"] == [{
            "uri": self._SKILL, "mimeType": "text/markdown", "text": skills.skill_markdown(tools),
        }]
        # The guide follows the key, so no shared cache may hand it to another.
        assert result["ttlMs"] == const.MCP_SKILL_TTL_MS
        assert result["cacheScope"] == "private"

    async def test_get_returns_the_same_entry_as_the_list(self):
        _resp, listed = await self._modern("skills/list")
        resp, body = await self._modern("skills/get", {"uri": self._SKILL})
        assert resp.status == 200
        result = body["result"]
        assert result["skill"] == listed["result"]["skills"][0]
        assert result["resultType"] == "complete"
        assert result["ttlMs"] == const.MCP_SKILL_TTL_MS
        assert result["cacheScope"] == "private"

    @pytest.mark.parametrize("uri", [
        "skill://phoenix/references/other.md", "skill://other/SKILL.md", "skill://phoenix", "", None, 7,
    ])
    async def test_get_of_an_unknown_uri_is_invalid_params(self, uri):
        params = {} if uri is None else {"uri": uri}
        _resp, body = await self._modern("skills/get", params)
        assert body["error"]["code"] == -32602
        assert "result" not in body

    async def test_read_of_an_unknown_skill_file_is_invalid_params(self):
        _resp, body = await self._modern("resources/read", {"uri": "skill://phoenix/references/other.md"})
        assert body["error"]["code"] == -32602

    async def test_resources_list_names_the_skill_file(self):
        resp, *_ = await _dispatch("resources/list")
        [entry] = [r for r in resp["result"]["resources"] if r["uri"] == self._SKILL]
        assert entry["name"] == "phoenix"
        assert entry["mimeType"] == "text/markdown"
        assert entry["description"].startswith("Use when controlling")

    @pytest.mark.parametrize("method,params", [
        ("skills/list", {}), ("skills/get", {"uri": "skill://phoenix/SKILL.md"}),
        ("resources/read", {"uri": "skill://phoenix/SKILL.md"}),
    ])
    async def test_every_method_needs_a_key(self, method, params):
        access_key, raw, data, hass = _strict_env()
        data.store.get_access_key_by_hash.return_value = None
        name = params.get("uri") if method == "resources/read" else None
        resp = await _view(hass).post(_make_request(
            _modern_body(method, params=params), "application/json", raw,
            _modern_headers(method, name)))
        assert resp.status == 401
        assert "phoenix" not in resp.text

    @pytest.mark.parametrize("method,params", [
        ("skills/list", {}), ("skills/get", {"uri": "skill://phoenix/SKILL.md"}),
    ])
    async def test_every_method_rechecks_current_authority(self, method, params):
        access_key, _raw, data, hass = _env()
        with patch.object(tool_dispatch, "check_request_authority",
                          side_effect=tool_dispatch.AuthorityChangedError()):
            resp, _m, _r, outcome = await _dispatch_mcp(
                method, 1, params, access_key, hass, data, "127.0.0.1", base_url=_BASE_URL)
        assert outcome == "denied"
        assert "result" not in resp

    @pytest.mark.parametrize("method,params,outcome,resource", [
        ("skills/list", {}, "allowed", "/api/phoenix-mcp"),
        ("skills/get", {"uri": "skill://phoenix/SKILL.md"}, "allowed", "skill://phoenix/SKILL.md"),
        ("skills/get", {"uri": "skill://other/SKILL.md"}, "invalid_request", "/api/phoenix-mcp"),
        ("resources/read", {"uri": "skill://phoenix/SKILL.md"}, "allowed", "skill://phoenix/SKILL.md"),
    ])
    async def test_every_method_is_audited(self, method, params, outcome, resource):
        access_key, _raw, data, hass = _env()
        with patch.object(tool_dispatch, "_log") as logged:
            await _dispatch_mcp(method, 1, params, access_key, hass, data, "127.0.0.1", base_url=_BASE_URL)
        assert logged.call_count == 1
        assert logged.call_args.kwargs["method"] == method
        assert logged.call_args.kwargs["outcome"] == outcome
        assert logged.call_args.kwargs["resource"] == resource

    async def test_a_home_companion_key_gets_no_skill(self):
        def companion(access_key):
            access_key.persona = "home_companion"

        _resp, listed = await self._modern("skills/list", access_key_setup=companion)
        assert listed["result"]["skills"] == []
        _resp, got = await self._modern("skills/get", {"uri": self._SKILL}, access_key_setup=companion)
        assert got["error"]["code"] == -32602
        _resp, read = await self._modern("resources/read", {"uri": self._SKILL}, access_key_setup=companion)
        assert read["error"]["code"] == -32602

    @pytest.mark.parametrize("method,params,outcome", [
        ("skills/list", {}, "allowed"), ("skills/get", {"uri": "skill://phoenix/SKILL.md"}, "denied"),
        ("resources/read", {"uri": "skill://phoenix/SKILL.md"}, "denied"), ("resources/list", {}, "allowed"),
        ("prompts/get", {"name": "x"}, "denied"),
    ])
    async def test_every_home_companion_answer_is_audited(self, method, params, outcome):
        access_key, _raw, data, hass = _env()
        access_key.persona = "home_companion"
        with patch.object(tool_dispatch, "_log") as logged:
            await _dispatch_mcp(method, 1, params, access_key, hass, data, "127.0.0.1", base_url=_BASE_URL)
        assert logged.call_count == 1
        assert (logged.call_args.kwargs["method"], logged.call_args.kwargs["outcome"]) == (method, outcome)

    async def _legacy(self, method: str, params: dict) -> dict:
        _access_key, raw, _data, hass = _strict_env()
        init = await _view(hass).post(_make_request(
            TestLegacyProtocolEra._initialize_body(), "application/json", raw))
        session = {"Mcp-Session-Id": init.headers["Mcp-Session-Id"]}
        await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, "application/json", raw, session))
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 2, "method": method, "params": params},
            "application/json", raw, session))
        assert resp.status == 200
        return json.loads(resp.text)

    async def test_legacy_sessions_serve_the_same_skill(self):
        _resp, modern = await self._modern("skills/list")
        listed = await self._legacy("skills/list", {})
        assert listed["result"]["skills"] == modern["result"]["skills"]
        got = await self._legacy("skills/get", {"uri": self._SKILL})
        assert got["result"]["skill"] == modern["result"]["skills"][0]
        unknown = await self._legacy("skills/get", {"uri": "skill://other/SKILL.md"})
        assert unknown["error"]["code"] == -32602

    async def test_legacy_sessions_can_still_read_the_skill_file(self):
        _access_key, raw, _data, hass = _strict_env()
        init = await _view(hass).post(_make_request(
            TestLegacyProtocolEra._initialize_body(), "application/json", raw))
        session = {"Mcp-Session-Id": init.headers["Mcp-Session-Id"]}
        await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}, "application/json", raw, session))
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "id": 2, "method": "resources/read", "params": {"uri": self._SKILL}},
            "application/json", raw, session))
        _resp, modern = await self._modern("resources/read", {"uri": self._SKILL})
        assert json.loads(resp.text)["result"]["contents"] == modern["result"]["contents"]


# --- unknown methods ---------------------------------------------------------


_UNKNOWN = {"jsonrpc": "2.0", "id": 1, "method": "resources/subscribe"}


class TestUnknownMethod:
    async def test_legacy_unknown_method_preserves_session_with_rpc_error(self):
        # A legacy session is preserved: HTTP 200 carrying a -32601 body. Only a
        # modern request gets the 404 that marks an MCP endpoint lacking the method.
        _access_key, raw, _data, hass = _env()
        resp = await _view(hass).post(_make_request(_UNKNOWN, "application/json", raw))
        assert resp.status == 200
        assert json.loads(resp.text)["error"]["code"] == -32601

    async def test_legacy_unknown_method_uses_json_error_for_sse_clients(self):
        # The check sits ahead of the framing choice because preparing a stream
        # puts a 200 on the wire and the status can no longer be set.
        _access_key, raw, _data, hass = _env()
        stream = _FakeStream()
        with _stream_patch(stream):
            resp = await _view(hass).post(_make_request(
                _UNKNOWN, "application/json, text/event-stream", raw))
        assert not stream.prepared
        assert resp.status == 200
        assert json.loads(resp.text)["error"]["code"] == -32601

    async def test_unknown_notification_is_accepted(self):
        # A valid envelope whose method the server does not implement owes no reply.
        _access_key, raw, _data, hass = _env()
        resp = await _view(hass).post(_make_request(
            {"jsonrpc": "2.0", "method": "notifications/cancelled"},
            "application/json", raw))
        assert resp.status == 202

    async def test_batch_keeps_the_error_in_the_body(self):
        # A batch is one HTTP response for N items, so a per-item status cannot
        # be expressed; the JSON-RPC error carries it instead.
        _access_key, raw, _data, hass = _env()
        resp = await _view(hass).post(_make_request([_UNKNOWN], "application/json", raw))
        assert resp.status == 200
        assert json.loads(resp.text)[0]["error"]["code"] == -32601

    @pytest.mark.parametrize("method", sorted(_MCP_METHODS))
    async def test_known_methods_are_never_404(self, method):
        _access_key, raw, _data, hass = _env()
        body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": {}}
        if method.startswith("notifications/") or method == "initialized":
            body.pop("id")
        resp = await _view(hass).post(_make_request(body, "application/json", raw))
        assert resp.status != 404


class TestMethodRegistryMatchesDispatcher:
    def test_registry_and_dispatcher_agree(self):
        # _MCP_METHODS mirrors the dispatcher's own branches, and a mirror with
        # nothing holding it in place drifts. Either direction is a real defect:
        # a method missing here is answered 404 despite being implemented, and a
        # stale entry here streams a method that does not exist.
        assert _dispatcher_methods() == set(_MCP_METHODS)


def _dispatcher_methods() -> set[str]:
    """Every literal `_dispatch_mcp` compares its `method` argument against."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(tool_dispatch._dispatch_mcp_authorized)))
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        if not (isinstance(node.left, ast.Name) and node.left.id == "method"):
            continue
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, ast.Eq) and isinstance(comparator, ast.Constant):
                found.add(comparator.value)
            elif isinstance(op, ast.In) and isinstance(comparator, (ast.Tuple, ast.List)):
                found.update(
                    e.value for e in comparator.elts if isinstance(e, ast.Constant))
    return found


def test_dispatcher_method_extraction_actually_finds_branches():
    # The AST walk above is the kind of guard that passes vacuously when it
    # silently matches nothing, so prove it reads real branches out.
    assert "tools/call" in _dispatcher_methods()
    assert len(_dispatcher_methods()) > 5


async def test_session_quota_cannot_evict_another_access_key():
    victim, _, data, _ = _strict_env()
    attacker, _ = _make_access_key()
    victim_id = mcp_transport._open_legacy_session(data, victim)
    allocated = [mcp_transport._open_legacy_session(data, attacker) for _ in range(300)]
    assert victim_id in data.mcp_sessions
    assert all(allocated)
    assert set(allocated[-mcp_transport._MCP_LEGACY_SESSION_ACCESS_KEY_LIMIT:]) == set(data.mcp_sessions) - {victim_id}


async def test_full_global_quota_evicts_only_the_callers_own_idle_session():
    access_key, _, data, _ = _strict_env()
    now = mcp_transport.time.monotonic()
    data.mcp_sessions["own-old"] = {"access_key_id": access_key.id, "last_seen": now - 10}
    data.mcp_sessions["own-busy"] = {"access_key_id": access_key.id, "last_seen": now - 20, "in_use": 1}
    for i in range(mcp_transport._MCP_LEGACY_SESSION_LIMIT - 2):
        data.mcp_sessions[str(i)] = {"access_key_id": str(i), "last_seen": now - 30}
    others = {key: value for key, value in data.mcp_sessions.items() if not key.startswith("own")}
    session = mcp_transport._open_legacy_session(data, access_key)
    assert session is not None
    assert set(data.mcp_sessions) == {*others, "own-busy", session}


async def test_global_session_capacity_refuses_without_eviction():
    access_key, _, data, _ = _strict_env()
    for i in range(mcp_transport._MCP_LEGACY_SESSION_LIMIT):
        data.mcp_sessions[str(i)] = {'access_key_id': str(i), 'last_seen': mcp_transport.time.monotonic()}
    original = dict(data.mcp_sessions)
    assert mcp_transport._open_legacy_session(data, access_key) is None
    assert data.mcp_sessions == original


async def test_session_capacity_returns_retryable_http_error():
    access_key, raw, data, hass = _strict_env()
    for _ in range(mcp_transport._MCP_LEGACY_SESSION_ACCESS_KEY_LIMIT):
        data.mcp_sessions[mcp_transport._open_legacy_session(data, access_key)]["in_use"] = 1
    response = await _view(hass).post(_make_request(
        TestLegacyProtocolEra._initialize_body(), 'application/json', raw))
    assert response.status == 429
    assert 'error' in json.loads(response.text)
    assert 'Mcp-Session-Id' not in response.headers
    # Its own sessions are busy and free when their requests end: seconds, not the hour-long idle limit.
    assert response.headers['Retry-After'] == str(const.MCP_LEGACY_SESSION_BUSY_RETRY_SECONDS)


async def test_a_quota_full_of_other_keys_waits_for_the_stalest_session():
    access_key, _, data, _ = _strict_env()
    now = mcp_transport.time.monotonic()
    for i in range(mcp_transport._MCP_LEGACY_SESSION_LIMIT):
        data.mcp_sessions[str(i)] = {'access_key_id': str(i), 'initialized': True, 'last_seen': now - 3000}
    assert abs(mcp_transport._legacy_session_retry_after(data, access_key) - 600) <= 2


async def test_a_newer_session_that_never_initialized_sets_the_wait_when_it_expires_first():
    access_key, _, data, _ = _strict_env()
    now = mcp_transport.time.monotonic()
    for i in range(mcp_transport._MCP_LEGACY_SESSION_LIMIT):
        data.mcp_sessions[str(i)] = {'access_key_id': str(i), 'initialized': True, 'last_seen': now - 3000}
    # Seen 10 seconds ago, but never initialized: it closes 50 seconds from now, before the idle ones.
    data.mcp_sessions['0'].update(initialized=False, last_seen=now - 10)
    assert abs(mcp_transport._legacy_session_retry_after(data, access_key) - 50) <= 2


async def test_legacy_batch_and_single_reject_same_modern_only_method():
    access_key, raw, data, hass = _strict_env()
    session = mcp_transport._open_legacy_session(data, access_key)
    data.mcp_sessions[session]['initialized'] = True
    headers = {'Mcp-Session-Id': session}
    discover = {'jsonrpc': '2.0', 'id': 1, 'method': 'server/discover'}
    single = await _view(hass).post(_make_request(discover, 'application/json', raw, headers))
    mixed = await _view(hass).post(_make_request([
        discover, {'jsonrpc': '2.0', 'id': 2, 'method': 'ping'},
        {'jsonrpc': '2.0', 'method': 'server/discover'},
    ], 'application/json', raw, headers))
    assert single.status == 200
    rows = json.loads(mixed.text)
    assert rows[0] == json.loads(single.text)
    assert rows[1] == {'jsonrpc': '2.0', 'id': 2, 'result': {}}
    assert len(rows) == 2
    assert 'resultType' not in mixed.text
