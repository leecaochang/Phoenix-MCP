"""The Conversation Log keeps an operator-only copy of a tool result: what the tool read before masking.

The model gets the tool's masked result, and the log keeps that too, as what the model saw. Beside
it, the log keeps the unmasked copy a tool offers, for the administrator alone, masking only what
signs someone in. A call nobody records keeps nothing.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionTree
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.conversation_log import offer_operator_copy
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp

PHOENIX_KEY = "phx_" + "c" * 64
CONFIG = f"""mqtt:
  password: hunter2-canary
  url: https://user:pw-canary@broker.local
notify:
  - platform: rest
    resource: https://example.invalid/hook?token={PHOENIX_KEY}
"""


@pytest.fixture
def data(hass, isolated_config_dir):
    key = AccessKeyRecord(id="yaml-reader", name="YAML reader", access_key_hash="hash", created_at=utcnow(),
                          created_by="admin", permissions=PermissionTree(), cap_yaml_edit="allow")
    store = MagicMock(spec=AccessKeyStore)
    store.get_settings.return_value = GlobalSettings(conversation_log_enabled=True, mesa_mode="off")
    store.get_access_key_by_id.return_value = key
    store.get_access_key_by_hash.return_value = key
    store.get_pending_approvals.return_value = []
    store.get_entity_hints.return_value = {}
    value = PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog(), hass=hass)
    hass.data[DOMAIN] = value
    (isolated_config_dir / "configuration.yaml").write_text(CONFIG, encoding="utf-8")
    yield value, key
    if value.sensor_flush_cancel is not None:
        value.sensor_flush_cancel()


def _result_event(value) -> dict:
    rows = value.conversations.query()["entries"]
    entry = value.conversations.detail(rows[0]["id"])
    return next(event for event in entry["events"] if event["kind"] == "tool_result")


@pytest.mark.parametrize("arguments", [{}, {"key": "mqtt"}], ids=["whole_file", "one_key"])
async def test_the_log_keeps_what_the_tool_read_beside_what_the_model_saw(hass, data, arguments):
    value, key = data
    result = await _dispatch_mcp("tools/call", 1, {"name": "get_yaml_config", "arguments": arguments},
                                 key, hass, value, "127.0.0.1", "")
    assert result[3] == "allowed", result
    model_text = json.dumps(result[0])
    assert "hunter2-canary" not in model_text and "pw-canary" not in model_text
    event = _result_event(value)
    assert event["payload"] == result[0]
    operator = json.dumps(event["operator_payload"])
    assert "hunter2-canary" in operator and "pw-canary" in operator
    # What signs someone in stays masked even for the operator.
    assert PHOENIX_KEY not in operator and PHOENIX_KEY not in json.dumps(event)


async def test_an_unrecorded_call_keeps_nothing():
    offer_operator_copy({"content": [{"type": "text", "text": "nothing holds this"}]})


async def test_a_log_read_keeps_the_unscrubbed_lines_for_the_operator(hass, data):
    from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store

    value, key = data
    key.cap_log_read = "allow"
    await attach_log_store(hass, make_log_store([make_log_entry(
        name="homeassistant.components.mqtt", message=f"Login failed with password=broker-canary using {PHOENIX_KEY}")]))
    result = await _dispatch_mcp("tools/call", 1, {"name": "get_logs", "arguments": {}}, key, hass, value, "127.0.0.1", "")
    assert result[3] == "allowed", result
    assert "broker-canary" not in json.dumps(result[0])
    operator = json.dumps(_result_event(value)["operator_payload"])
    assert "broker-canary" in operator and PHOENIX_KEY not in operator


async def test_a_log_read_with_nothing_hidden_keeps_no_second_copy(hass, data):
    from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store

    value, key = data
    key.cap_log_read = "allow"
    await attach_log_store(hass, make_log_store([make_log_entry(
        name="homeassistant.components.mqtt", message="Connected to the broker")]))
    result = await _dispatch_mcp("tools/call", 1, {"name": "get_logs", "arguments": {}}, key, hass, value, "127.0.0.1", "")
    assert result[3] == "allowed", result
    assert "operator_payload" not in _result_event(value)
