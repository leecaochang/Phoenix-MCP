"""Backup (list/create) and Lovelace dashboard CRUD MCP tools.

The tools dispatch through ws_dispatch.async_ws_command, which is patched here so
the checks cover Phoenix MCP's wiring: the gates, the command names and payloads,
defaults, and validation. create_backup drives HA's backup manager directly and is
covered against the real one in test_backup_creation.py. There is deliberately no
restore_backup tool.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import tool_defs
from custom_components.phoenix_mcp.tools import backup as backup_tools
from custom_components.phoenix_mcp.tools import lovelace as lovelace_tools
from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery
from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError, async_ws_command
from tests.runtime_fixtures import patch_readers


def _access_key(**caps) -> AccessKeyRecord:
    base = {"cap_backup": "allow", "cap_lovelace_write": "allow"}
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x",
        created_at=utcnow(), created_by="u", permissions=PermissionTree(), **base,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _call(name, args, access_key, hass):
    data = MagicMock()
    data.config_recovery = ConfigurationRecovery()
    return await _call_tool(name, args, access_key, hass, data)


def _patch_ws(return_value):
    return patch.object(backup_tools, "async_ws_command", new=AsyncMock(return_value=return_value))


def _patch_ws_map(mapping, default=None):
    """Patch async_ws_command to return per-command values."""
    async def _fn(_hass, command, payload=None, **_kw):
        return mapping.get(command, default)
    return patch.object(backup_tools, "async_ws_command", new=AsyncMock(side_effect=_fn))


def _patch_lovelace_ws(return_value):
    """Patch the dashboard tools' own async_ws_command.

    The dashboard handlers live in tools/lovelace.py, so patching another module's
    binding would hit a name they never read and the mock would silently go unused.
    """
    rows = [] if isinstance(return_value, dict) and "url_path" in return_value else [
        {"id": "d1", "url_path": "dashboard-d1", "title": "Old"}
    ]
    async def _command(_hass, command, payload=None, **_kw):
        if command == "lovelace/dashboards/list":
            return [dict(row) for row in rows]
        if command == "lovelace/dashboards/create":
            item = dict(return_value or {})
            if not item:
                item = {"id": payload.get("url_path"), **payload}
            rows.append(item)
            return item
        if command == "lovelace/dashboards/update":
            row = next((row for row in rows if row.get("id") == payload.get("dashboard_id")), None)
            if row is not None:
                row.update({k: v for k, v in payload.items() if k != "dashboard_id"})
                return dict(row)
            return return_value
        if command == "lovelace/dashboards/delete":
            rows[:] = [row for row in rows if row.get("id") != payload.get("dashboard_id")]
            return return_value
        return return_value
    return patch.object(lovelace_tools, "async_ws_command", new=AsyncMock(side_effect=_command))


class TestRestoreRemoved:
    def test_no_restore_backup_tool(self):
        names = {d["name"] for d in tool_defs._SYSTEM_TOOL_DEFS}
        assert "restore_backup" not in names
        assert "restore_backup" not in _EXECUTOR_REGISTRY

    def test_backup_dashboard_executors_registered(self):
        for name in ("create_backup", "create_dashboard", "edit_dashboard", "delete_dashboard"):
            assert name in _EXECUTOR_REGISTRY


class TestBackup:
    async def test_list_deny(self, hass):
        _, outcome, _ = await _call("list_backups", {}, _access_key(cap_backup="deny"), hass)
        assert outcome == "denied"

    async def test_list_projects_and_sorts(self, hass):
        # Backup lists use compact dicts, newest first.
        mapping = {
            "backup/info": {"backups": [
                {"backup_id": "b1", "name": "Old", "date": "2025-01-01T00:00:00+00:00",
                 "database_included": True, "homeassistant_version": "2026.1.0",
                 "agents": {"hassio.local": {"protected": False, "size": 100}}},
                {"backup_id": "b2", "name": "New", "date": "2026-06-01T00:00:00+00:00",
                 "database_included": False, "homeassistant_version": None,
                 "agents": {"hassio.local": {"protected": False, "size": 200}}},
            ]},
            "backup/agents/info": {"agents": [{"agent_id": "hassio.local"}]},
        }
        with _patch_ws_map(mapping) as m:
            content, outcome, _ = await _call("list_backups", {}, _access_key(), hass)
        assert outcome == "allowed"
        assert "backup/info" in [c.args[1] for c in m.await_args_list]
        body = _json(content)
        assert body["total"] == 2
        assert body["backups"][0]["backup_id"] == "b2"  # newest first
        assert body["backups"][0]["size"] == 200
        assert isinstance(body["backups"][0], dict)  # not a repr string
        assert body["available_agents"] == ["hassio.local"]

    async def test_list_limit(self, hass):
        # Large backup lists are capped.
        backs = [{"backup_id": f"b{i}", "name": str(i), "date": f"2026-01-{i:02d}T00:00:00+00:00", "agents": {}}
                 for i in range(1, 6)]
        mapping = {"backup/info": {"backups": backs}, "backup/agents/info": {"agents": []}}
        with _patch_ws_map(mapping):
            content, outcome, _ = await _call("list_backups", {"limit": 2}, _access_key(), hass)
        body = _json(content)
        assert body["total"] == 5
        assert body["returned"] == 2
        assert len(body["backups"]) == 2

    async def test_create_deny(self, hass):
        _, outcome, _ = await _call("create_backup", {}, _access_key(cap_backup="deny"), hass)
        assert outcome == "denied"


class TestBackupAgentReadFailure:
    """A failed backup/agents/info must not read as "this install has no agents"."""

    def _patch_agents_fail(self):
        async def _fn(_hass, command, payload=None, **_kw):
            if command == "backup/agents/info":
                raise WsDispatchError("socket gone")
            if command == "backup/info":
                return {"backups": []}
            return {"backup_job_id": "x"}
        return patch.object(backup_tools, "async_ws_command", new=AsyncMock(side_effect=_fn))

    async def test_list_backups_warns_and_still_succeeds(self, hass):
        with self._patch_agents_fail():
            content, outcome, _ = await _call("list_backups", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["available_agents"] == []
        assert any("backup agents" in w for w in body["warnings"])

    async def test_list_backups_clean_read_has_no_warnings_key(self, hass):
        mapping = {
            "backup/info": {"backups": []},
            "backup/agents/info": {"agents": [{"agent_id": "backup.local"}]},
        }
        with _patch_ws_map(mapping):
            content, outcome, _ = await _call("list_backups", {}, _access_key(), hass)
        assert outcome == "allowed"
        assert "warnings" not in _json(content)


class TestDashboard:
    async def test_list(self, hass):
        with _patch_lovelace_ws([{"url_path": "lovelace-x", "title": "X"}]) as m:
            content, outcome, _ = await _call("list_dashboards", {}, _access_key(), hass)
        assert outcome == "allowed"
        assert "lovelace/dashboards/list" in [call.args[1] for call in m.await_args_list]

    async def test_create(self, hass):
        with _patch_lovelace_ws({"id": "d1", "url_path": "lovelace-new", "title": "New"}) as m:
            content, outcome, _ = await _call(
                "create_dashboard", {"config": {"url_path": "lovelace-new", "title": "New"}}, _access_key(), hass)
        assert outcome == "allowed"
        calls = [call.args for call in m.await_args_list]
        create = next(call for call in calls if call[1] == "lovelace/dashboards/create")
        assert create[2]["url_path"] == "lovelace-new"

    async def test_create_empty_config(self, hass):
        _, outcome, _ = await _call("create_dashboard", {"config": {}}, _access_key(), hass)
        assert outcome == "invalid_request"

    async def test_edit(self, hass):
        with _patch_lovelace_ws({"id": "d1", "title": "Renamed"}) as m:
            content, outcome, _ = await _call(
                "edit_dashboard", {"dashboard_id": "d1", "config": {"title": "Renamed"}}, _access_key(), hass)
        assert outcome == "allowed"
        calls = [call.args for call in m.await_args_list]
        update = next(call for call in calls if call[1] == "lovelace/dashboards/update")
        assert update[2] == {"dashboard_id": "d1", "title": "Renamed"}

    async def test_edit_existing_hyphenless_dashboard(self, hass, hass_admin_user):
        """An existing single-word dashboard remains updateable."""
        assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
        seeded = await async_ws_command(
            hass,
            "lovelace/dashboards/create",
            {"url_path": "map", "title": "Map", "allow_single_word": True},
        )
        assert seeded["url_path"] == "map"

        content, outcome, _ = await _call(
            "edit_dashboard",
            {"dashboard_id": seeded["id"], "config": {"title": "Updated map"}},
            _access_key(),
            hass,
        )

        assert outcome == "allowed"
        assert "Updated map" in content["content"][0]["text"]
        dashboards = await async_ws_command(hass, "lovelace/dashboards/list", {})
        updated = next(item for item in dashboards if item["url_path"] == "map")
        assert updated["title"] == "Updated map"

    async def test_edit_missing_id(self, hass):
        _, outcome, _ = await _call("edit_dashboard", {"dashboard_id": "", "config": {"title": "x"}}, _access_key(), hass)
        assert outcome == "invalid_request"

    async def test_delete(self, hass):
        # An auto-generated dashboard has no stored layout to retain.
        with _patch_lovelace_ws(None) as m, patch_readers(
            "custom_components.phoenix_mcp.tools.lovelace.async_get_lovelace_config", AsyncMock(return_value=None),
        ):
            content, outcome, _ = await _call("delete_dashboard", {"dashboard_id": "d1"}, _access_key(), hass)
        assert outcome == "allowed"
        calls = [call.args for call in m.await_args_list]
        delete = next(call for call in calls if call[1] == "lovelace/dashboards/delete")
        assert delete[2] == {"dashboard_id": "d1"}

    async def test_deny(self, hass):
        _, outcome, _ = await _call("create_dashboard", {"config": {"url_path": "x"}}, _access_key(cap_lovelace_write="deny"), hass)
        assert outcome == "denied"
