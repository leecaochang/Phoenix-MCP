"""A malformed filter or target is refused; it never silently becomes a broader one."""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_mock_service

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tool_catalog import _tool_is_announced
from tests.runtime_fixtures import mesa_off_store
from tests.runtime_fixtures import patch_readers


def _key(**fields) -> AccessKeyRecord:
    fields.setdefault("permissions", PermissionTree(domains={"light": PermissionNode(state="GREEN")}))
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x",
                           created_at=utcnow(), created_by="u", **fields)


def _data() -> PhoenixData:
    return PhoenixData(store=mesa_off_store(), rate_limiter=MagicMock(), audit=MagicMock())


@pytest.mark.parametrize("tool,args,cap", [
    ("get_dashboard_config", {"url_path": False}, "cap_lovelace_write"),
    ("set_dashboard_config", {"url_path": 0, "config": {"views": []}}, "cap_lovelace_write"),
    ("add_dashboard_card", {"url_path": [], "view_index": 0, "card": {"type": "markdown"}}, "cap_lovelace_write"),
    ("create_backup", {"agent_ids": "hassio.local"}, "cap_backup"),
    ("create_backup", {"agent_ids": []}, "cap_backup"),
    ("search_entities", {"domain": {"item": "light"}}, "cap_search"),
    ("get_logs", {"integration": ["hue"]}, "cap_log_read"),
    ("get_logs", {"search": 3}, "cap_log_read"),
    ("get_logbook", {"target": {"kind": "resources", "entity_ids": []}}, "cap_log_read"),
])
async def test_malformed_selector_is_refused_before_any_effect(hass, tool, args, cap):
    with patch_readers("custom_components.phoenix_mcp.tools.lovelace.async_get_lovelace_config", AsyncMock()) as read:
        result, outcome, _ = await _call_tool(tool, args, _key(**{cap: "allow"}), hass, _data())
    assert outcome == "invalid_request", result
    read.assert_not_called()


def test_call_service_is_announced_for_capability_only_services(hass):
    from custom_components.phoenix_mcp.tool_defs import _ENTITY_TOOL_DEFS
    definition = next(d for d in _ENTITY_TOOL_DEFS if d["name"] == "call_service")
    no_scope = PermissionTree()
    assert not _tool_is_announced(definition, _key(permissions=no_scope), False, hass)
    assert _tool_is_announced(definition, _key(permissions=no_scope, cap_restart="allow"), False, hass)
    assert _tool_is_announced(definition, _key(permissions=no_scope, cap_yaml_edit="confirm"), False, hass)


async def test_restart_through_call_service_leaves_the_restart_receipt(hass):
    data = _data()
    # A real restart would stop the test's Home Assistant, so the service only records the call.
    restarts = async_mock_service(hass, "homeassistant", "restart")
    result, outcome, _ = await _call_tool(
        "call_service", {"service": {"domain": "homeassistant", "name": "restart"}},
        _key(permissions=PermissionTree(), cap_restart="allow"), hass, data)
    assert outcome == "allowed", result
    body = json.loads(result["content"][0]["text"])
    assert body["status"] == "dispatched" and body["retry_safe"] is False
    assert data.config_recovery.get(body["recovery_id"])["before"]["snapshot_type"] == "restart_receipt"
    await hass.async_block_till_done()
    assert len(restarts) == 1
