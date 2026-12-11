"""A Health grant reads the whole home, writes only what an open finding's fix names, and is never a key.

Built on a real key store, Core registries and the real dispatcher, so the refusals tested are
the ones every ingress meets.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import HealthGrantKey, is_health
from custom_components.phoenix_mcp.approvals import (
    REASON_HEALTH_DISABLED, REASON_HEALTH_GRANT_ENDED, HealthFixUnboundError, async_create_pending_approval,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.capability import access_key_has_write_scope
from custom_components.phoenix_mcp.admin.health import PhoenixAdminHealthCheckView, PhoenixAdminHealthIgnoreView
from custom_components.phoenix_mcp.const import DOMAIN, HEALTH_FINDING_TOOL
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import agent as agent_module, manager as manager_module, scan as scan_module
from custom_components.phoenix_mcp.health.fixes import HEALTH_FINDING_ARG, HEALTH_TOOLS, health_call_refusal, security_fix
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager, grant_id
from custom_components.phoenix_mcp.health.scan import SectionCheck
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.policy_engine import (
    Permission, resolve, resolve_config_entry_registry_access, resolve_config_entry_registry_write,
    resolve_device_registry_access, resolve_device_registry_write,
)
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_catalog import build_mcp_tool_list
from custom_components.phoenix_mcp.tool_dispatch import _announced_tools, _call_tool
from tests.runtime_fixtures import make_admin_request, with_expected_hash


@pytest.fixture
async def admin(hass: HomeAssistant):
    return await hass.auth.async_create_user("Admin", group_ids=["system-admin"])


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    yield data
    data.health.async_unload()


@pytest.fixture
def world(hass: HomeAssistant):
    """A device with a light and a pending update, a config entry, and a lone sensor."""
    entry = MockConfigEntry(domain="test", title="Test hub")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "dev1")},
                                                    name="Hall sensor")
    registry = er.async_get(hass)
    light = registry.async_get_or_create("light", "test", "l1", device_id=device.id, config_entry=entry)
    update = registry.async_get_or_create("update", "test", "u1", device_id=device.id, config_entry=entry)
    sensor = registry.async_get_or_create("sensor", "test", "s1")
    for entity_id, state in ((light.entity_id, "on"), (update.entity_id, "on"), (sensor.entity_id, "20")):
        hass.states.async_set(entity_id, state)
    return {"entry": entry, "device": device, "light": light.entity_id, "update": update.entity_id,
            "sensor": sensor.entity_id}


def _scope(world: dict, **extra) -> HealthScope:
    binding = FixBinding("hf_update", "update_install", "call_service", world["update"], title="Hub update")
    return HealthScope(write_entities=frozenset({world["update"]}), write_devices=frozenset({world["device"].id}),
                       bindings=(binding,), **extra)


async def test_a_grant_is_held_in_memory_and_never_listed(hass, health, admin):
    key = await health.health.async_start(admin.id)
    store = health.store
    assert is_health(key) and key.id == grant_id(admin.id) and key.created_by == admin.id
    assert key not in store.list_access_keys()
    assert store.get_access_key_by_id(key.id) is None
    assert store.get_access_key_by_hash(key.access_key_hash) is None
    assert store.get_access_key_by_id(key.id, include_internal=True) is key
    assert store.get_access_key_by_hash(key.access_key_hash, include_internal=True) is key
    assert all(item["id"] != key.id for item in store._payload()["access_keys"])
    assert key.expires_at is not None and timedelta(minutes=59) < key.expires_at - utcnow() <= timedelta(hours=1)


async def test_only_an_active_administrator_starts_a_grant(hass, health, admin):
    # The first user Core creates is its owner, an administrator; the admin fixture is that one.
    user = await hass.auth.async_create_user("Guest", group_ids=["system-users"])
    with pytest.raises(HealthGrantError):
        await health.health.async_start(user.id)
    assert health.store.list_internal_keys() == []


async def test_turned_off_health_refuses_a_grant(hass, health, admin):
    await health.store.async_patch_settings(health_enabled=False)
    with pytest.raises(HealthGrantError):
        await health.health.async_start(admin.id)


async def test_extend_is_capped_from_consent(hass, health, admin):
    key = await health.health.async_start(admin.id)
    for _ in range(20):
        await health.health.async_extend(admin.id)
    assert key.expires_at - key.created_at <= timedelta(hours=8)


async def test_the_grant_reads_everything_and_writes_only_its_fixes(hass, health, admin, world):
    key = await health.health.async_start(admin.id)
    key.health_scope = _scope(world, prohibited=frozenset({world["sensor"]}))
    # The update installs on the whole device, so its other entities are within the fix's reach;
    # the tool allowlist still keeps them from anything but that install.
    assert resolve(world["light"], key, hass) == Permission.WRITE
    assert resolve(world["update"], key, hass) == Permission.WRITE
    hass.states.async_set("sensor.unrelated", "1")
    assert resolve("sensor.unrelated", key, hass) == Permission.READ
    assert resolve(world["sensor"], key, hass) == Permission.DENY
    assert resolve_device_registry_access(world["device"].id, key, hass) == Permission.WRITE
    assert resolve_device_registry_write(world["device"].id, key, hass) == Permission.WRITE
    assert resolve_config_entry_registry_access(world["entry"].entry_id, key, hass) == Permission.READ
    assert resolve_config_entry_registry_write(world["entry"].entry_id, key, hass) == Permission.READ
    assert access_key_has_write_scope(key)
    key.health_scope = HealthScope()
    assert resolve(world["update"], key, hass) == Permission.READ
    assert not access_key_has_write_scope(key)


async def test_a_failed_entry_with_no_resources_is_readable(hass, health, admin):
    entry = MockConfigEntry(domain="lonely", title="Nothing here")
    entry.add_to_hass(hass)
    key = await health.health.async_start(admin.id)
    assert resolve_config_entry_registry_access(entry.entry_id, key, hass) == Permission.READ


def test_only_allowed_tools_and_bound_fixes_pass():
    scope = HealthScope(bindings=(FixBinding("hf_u", "update_install", "call_service", "update.hub"),))
    assert health_call_refusal(scope, "get_overview", {}) is None
    assert health_call_refusal(scope, "delete_automation", {"automation_id": "x"})
    assert health_call_refusal(scope, "call_service", {"service": "light.turn_on", "entity_id": "light.x"})
    assert health_call_refusal(scope, "call_service", {"service": "update.install", "entity_id": "update.other"})
    assert health_call_refusal(scope, "call_service", {"service": "update.install", "entity_id": "update.hub"}) is None
    assert health_call_refusal(scope, "call_service", {
        "service": {"domain": "update", "name": "install", "data": {"version": "1.0"}},
        "target": {"entity_id": "update.hub"}})
    assert health_call_refusal(scope, "call_service", {
        "service": "update.install", "entity_id": "update.hub", "device_id": "abc"})
    assert health_call_refusal(scope, "get_overview", {HEALTH_FINDING_ARG: ["hf_u"]})
    assert health_call_refusal(scope, "restart_ha", {})


async def test_dispatch_refuses_unbound_and_disallowed_calls(hass, health, admin, world):
    key = await health.health.async_start(admin.id)
    key.health_scope = _scope(world)
    result, outcome, _ = await _call_tool(
        "call_service", {"service": "light.turn_off", "entity_id": world["light"]}, key, hass, health)
    assert outcome == "denied" and hass.states.get(world["light"]).state == "on"
    result, outcome, _ = await _call_tool("create_backup", {}, key, hass, health)
    assert outcome == "denied"


async def test_the_finding_tool_is_health_only(hass, health, admin, world, access_key_store):
    from tests.runtime_fixtures import make_mcp_access_key

    health.health_store.add_scan({"findings": [
        {"ref": "hf_one", "section": "updates", "name": "Hub update", "fix": None, "agent_hidden": False},
        {"ref": "hf_hidden", "section": "devices", "name": "Smoke alarm", "agent_hidden": True},
    ]})
    other, _raw = make_mcp_access_key(pass_through=True)
    _result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": "hf_one"}, other, hass, health)
    assert outcome == "denied"
    key = await health.health.async_start(admin.id)
    result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": "hf_one"}, key, hass, health)
    assert outcome == "allowed" and json.loads(result["content"][0]["text"])["name"] == "Hub update"
    _result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": "hf_hidden"}, key, hass, health)
    assert outcome == "not_found"


async def test_the_finding_read_passes_the_real_dispatcher(hass, health, admin):
    """The outer dispatcher refuses names outside the shared registry; the finding read is exempt for a grant only."""
    from custom_components.phoenix_mcp.agent_turn import dispatch_tool_result
    from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
    from tests.runtime_fixtures import make_mcp_access_key

    from custom_components.phoenix_mcp.const import DOMAIN

    health.ready = True
    hass.data[DOMAIN] = health
    health.health_store.add_scan({"findings": [{"ref": "hf_one", "section": "logs", "name": "Logs", "fix": None}]})
    key = await health.health.async_start(admin.id)
    params = {"name": HEALTH_FINDING_TOOL, "arguments": {"ref": "hf_one"}}
    response, *_rest, outcome = await _dispatch_mcp("tools/call", 1, params, key, hass, health, "agentcli", "", request_id="r1")
    assert outcome == "allowed" and json.loads(dispatch_tool_result(response)["content"][0]["text"])["ref"] == "hf_one"
    rows = [c.kwargs for c in health.audit.record.call_args_list if c.kwargs.get("request_id") == "r1"]
    assert rows and all((r["access_key_id"], r["ha_user_id"]) == (key.id, admin.id) for r in rows)  # names the administrator
    other, _raw = make_mcp_access_key(pass_through=True)
    health.store.get_access_key_by_hash = MagicMock(return_value=other)
    response, *_rest, outcome = await _dispatch_mcp("tools/call", 2, params, other, hass, health, "agentcli", "", request_id="r2")
    assert outcome != "allowed"
    if health.sensor_flush_cancel is not None:
        health.sensor_flush_cancel()


@pytest.mark.parametrize("at_home", [True, False])
@pytest.mark.parametrize(("over", "fix", "hidden"), [
    ({"section": "exposure", "problem": "exposure_webhook_open", "object_kind": "automation",
      "object_id": "marias_front_door_hook", "name": "Maria's front door"},
     {"kind": "webhook_local_only", "tool": "edit_automation", "target": "marias_front_door_hook"}, "marias_front_door_hook"),
    # Any repair's object: an edition's can be an address in the home.
    ({"section": "core_changes", "problem": "frontend_code_remote", "object_kind": "frontend_code",
      "object_id": "module:http://192.168.1.10/card.js", "name": "192.168.1.10/card.js",
      "evidence": {"url": "http://192.168.1.10/card.js", "host": "192.168.1.10"}},
     security_fix("revoke_key", "module:http://192.168.1.10/card.js"), "192.168.1.10"),
], ids=["webhook", "repair"])
async def test_a_findings_fix_names_nothing_the_masking_hid(hass, health, admin, at_home, over, fix, hidden):
    health.health_store.add_scan({"findings": [{
        "ref": "hf_one", "severity": "medium", "agent_hidden": False, "params": {}, "evidence": {}, **over, "fix": fix}]})
    key = await health.health.async_start(admin.id)
    with patch.object(agent_module, "_runs_at_home", return_value=at_home):
        result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": "hf_one"}, key, hass, health)
    text = result["content"][0]["text"]
    assert outcome == "allowed" and json.loads(text)["fix"]["open"] is True
    assert (hidden in text) is at_home, text
    assert hidden not in json.dumps(json.loads(text)["fix"])


async def test_a_repair_queued_for_the_panel_names_its_finding_not_its_object(hass, health, admin):
    """The agent on the same grant can read the approval, and the waiting fix is still recognized."""
    finding = {"ref": "hf_token", "section": "access", "problem": "token_unused", "object_kind": "token", "object_id": "t1",
               "name": "Ann's laptop", "agent_hidden": False, "params": {}, "evidence": {}, "fix": security_fix("delete_token", "t1")}
    health.health_store.add_scan({"findings": [finding]})
    key = await health.health.async_start(admin.id)
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:fix_security_finding:appr_1", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await health.health.async_queue_fix(admin.id, "hf_token") == ("pending_approval", "appr_1")
    call = dispatch.await_args.args[2]
    assert call == {"name": "fix_security_finding", "arguments": {"action": "delete_token", "target": "hf_token"}}
    approval = await async_create_pending_approval(
        health.store, access_key_id=key.id, access_key_name=key.name, tool_name=call["name"], cap_name="cap_security_repair",
        args=call["arguments"], diff={}, request_id="r1")
    assert approval.args[HEALTH_FINDING_ARG] == ["hf_token"]
    assert manager_module.waiting_fix_approvals(health.store, [finding]) == {"hf_token": approval.id}


async def test_catalogs(hass, health, admin):
    from tests.runtime_fixtures import make_mcp_access_key

    key = await health.health.async_start(admin.id)
    names = {tool["name"] for tool in build_mcp_tool_list(key, health)}
    assert HEALTH_FINDING_TOOL in names and names <= HEALTH_TOOLS | {HEALTH_FINDING_TOOL}
    assert _announced_tools(key, hass, health) == []
    other, _raw = make_mcp_access_key(pass_through=True)
    assert HEALTH_FINDING_TOOL not in {tool["name"] for tool in build_mcp_tool_list(other, health)}
    assert HEALTH_FINDING_TOOL not in {tool["name"] for tool in _announced_tools(other, hass, health)}


async def test_an_approval_must_name_an_open_finding(hass, health, admin, world):
    key = await health.health.async_start(admin.id)
    key.health_scope = _scope(world)
    with pytest.raises(HealthFixUnboundError):
        await async_create_pending_approval(
            health.store, access_key_id=key.id, access_key_name=key.name, tool_name="call_service",
            cap_name="cap_restart", args={"domain": "light", "service": "turn_on", "entity_id": [world["light"]]},
            diff={}, request_id="r1")
    approval = await async_create_pending_approval(
        health.store, access_key_id=key.id, access_key_name=key.name, tool_name="call_service",
        cap_name="cap_restart", args={"domain": "update", "service": "install", "entity_id": [world["update"]]},
        diff={}, request_id="r2")
    assert approval.args[HEALTH_FINDING_ARG] == ["hf_update"]
    assert approval.diff["health_finding"]["title"] == "Hub update"
    assert approval.ha_user_id == admin.id and not approval.household_request
    assert "<redacted>" in json.dumps(approval.to_dict()["args"]) or HEALTH_FINDING_ARG not in approval.to_dict()["args"]


async def test_ending_a_grant_closes_its_queued_approvals(hass, health, admin, world):
    key = await health.health.async_start(admin.id)
    key.health_scope = _scope(world)
    await async_create_pending_approval(
        health.store, access_key_id=key.id, access_key_name=key.name, tool_name="call_service",
        cap_name="cap_restart", args={"domain": "update", "service": "install", "entity_id": [world["update"]]},
        diff={}, request_id="r1")
    assert await health.health.async_end(admin.id)
    assert health.store.list_internal_keys() == []
    closed = health.store.get_pending_approvals()[0]
    assert closed["status"] == "cancelled" and closed["closure_reason"] == REASON_HEALTH_GRANT_ENDED
    assert health.health_store.grants == []


async def test_turning_health_off_ends_every_grant(hass, health, admin):
    await health.health.async_start(admin.id)
    other = await hass.auth.async_create_user("Second", group_ids=["system-admin"])
    await health.health.async_start(other.id)
    await health.health.async_disable()
    assert health.store.list_internal_keys() == []
    assert REASON_HEALTH_DISABLED == "health_disabled"


async def test_a_grant_survives_a_restart_but_not_a_demotion(hass, health, admin, access_key_store):
    await health.health.async_start(admin.id)
    records = list(health.health_store.grants)
    demoted = await hass.auth.async_create_user("Former", group_ids=["system-users"])
    records.append({**records[0], "id": grant_id(demoted.id), "created_by": demoted.id})
    access_key_store.pop_internal_key(grant_id(admin.id))
    fresh = HealthStore()
    fresh.grants = records
    health.health_store = fresh
    manager = HealthManager(hass, health, fresh)
    await manager.async_restore()
    restored = access_key_store.list_internal_keys()
    assert [key.created_by for key in restored] == [admin.id]
    assert isinstance(restored[0], HealthGrantKey) and restored[0].access_key_hash == records[0]["access_key_hash"]
    assert [item["created_by"] for item in fresh.grants] == [admin.id]
    manager.async_unload()


async def test_an_expired_grant_has_no_authority(hass, health, admin):
    key = await health.health.async_start(admin.id)
    key.expires_at = utcnow() - timedelta(seconds=1)
    assert not key.is_valid()
    assert health.health.grant_for(admin.id) is None


async def test_reference_fixes_queue_for_their_own_finding_only(hass, health, admin):
    """An automation or scene edit queues an approval naming its finding; another scene is refused."""
    import yaml

    from custom_components.phoenix_mcp.health.scan import build_scope

    with open(hass.config.path("automations.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump([{"id": "a1", "alias": "Morning", "triggers": [{"trigger": "state", "entity_id": "light.kitchen"}],
                         "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.gone"}}]}], handle)
    with open(hass.config.path("scenes.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump([{"id": "s1", "name": "Evening", "entities": {"light.kitchen": "on", "light.gone": "on"}},
                        {"id": "s2", "name": "Night", "entities": {"light.kitchen": "off"}}], handle)
    hass.states.async_set("light.kitchen", "on")
    hass.states.async_set("automation.morning", "on", {"id": "a1"})
    key = await health.health.async_start(admin.id)
    key.health_scope = build_scope([
        {"ref": "hf_auto", "name": "Morning", "fix": {"kind": "edit_automation", "target": "a1"}},
        {"ref": "hf_scene", "name": "Evening", "fix": {"kind": "edit_scene", "target": "s1",
                                                       "entities": ["light.gone", "light.kitchen"]}},
    ], frozenset(), key)
    from custom_components.phoenix_mcp.agent_recovery import _turn_id

    scene = {"scene_id": "s1", "config": {"name": "Evening", "entities": {"light.kitchen": "on"}}}
    automation = {"automation_id": "a1", "config": {
        "alias": "Morning", "triggers": [{"trigger": "state", "entity_id": "light.kitchen"}],
        "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.kitchen"}}]}}
    scene = await with_expected_hash(hass, "edit_scene", scene)
    automation = await with_expected_hash(hass, "edit_automation", automation)
    assert "expected_hash" in scene and "expected_hash" in automation
    token = _turn_id.set("0123456789abcdef0123")  # one agent turn proposes both fixes
    try:
        _result, outcome, _ = await _call_tool("edit_scene", scene, key, hass, health)
        assert outcome == "pending_approval", _result
        _result, outcome, _ = await _call_tool("edit_automation", automation, key, hass, health)
        assert outcome == "pending_approval", _result
    finally:
        _turn_id.reset(token)
    queued = {item["tool_name"]: item for item in health.store.get_pending_approvals()}
    assert {item["plan_id"] for item in queued.values()} == {"plan_0123456789abcdef"}
    assert {name: item["args"][HEALTH_FINDING_ARG] for name, item in queued.items()} == {
        "edit_scene": ["hf_scene"], "edit_automation": ["hf_auto"]}
    # Executing the approved scene edit needs the scene's own members, the missing one included.
    from custom_components.phoenix_mcp.tool_dispatch import async_execute_approved_tool
    result, _outcome, _ = await async_execute_approved_tool("edit_scene", queued["edit_scene"]["args"], key, hass, health)
    assert json.loads(result["content"][0]["text"])["write_success"] is True, result  # the reload needs Core's scene
    with open(hass.config.path("scenes.yaml"), encoding="utf-8") as handle:
        assert "light.gone" not in handle.read()
    other = await with_expected_hash(
        hass, "edit_scene", {"scene_id": "s2", "config": {"name": "Night", "entities": {"light.kitchen": "off"}}})
    _result, outcome, _ = await _call_tool("edit_scene", other, key, hass, health)
    assert outcome == "denied"


async def test_firmware_and_calls_outside_a_turn_never_join_a_plan(hass, health, admin, world):
    """A firmware install stays on its own; a fix queued outside an agent turn has no plan."""
    from custom_components.phoenix_mcp.agent_recovery import _turn_id

    key = await health.health.async_start(admin.id)
    firmware = FixBinding("hf_fw", "firmware_install", "call_service", world["update"], title="Hub firmware")
    key.health_scope = HealthScope(write_entities=frozenset({world["update"]}), write_devices=frozenset({world["device"].id}),
                                   bindings=(firmware,))
    call = {"service": {"domain": "update", "name": "install"}, "targets": [{"kind": "entity", "ids": [world["update"]]}]}
    token = _turn_id.set("fedcba9876543210fedc")
    try:
        _result, outcome, _ = await _call_tool("call_service", call, key, hass, health)
    finally:
        _turn_id.reset(token)
    assert outcome == "pending_approval", _result
    key.health_scope = _scope(world)
    _result, outcome, _ = await _call_tool("call_service", call, key, hass, health)
    assert outcome == "pending_approval", _result
    assert [item["plan_id"] for item in health.store.get_pending_approvals()] == [None, None]


# Re-checks and the grant's life across reloads ---------------------------------------------------

_LOG_FINDING = {"ref": "hf_logs_1", "section": "logs", "object_id": "x", "status": "open", "name": "Errors"}


async def _loaded(hass: HomeAssistant) -> tuple[MockConfigEntry, PhoenixData]:
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry, hass.data[DOMAIN]


async def test_a_failed_read_during_a_recheck_does_not_mark_the_finding_fixed(
        hass, enable_custom_integrations, admin, monkeypatch):
    """A refused or failed tool read is "could not check", never "found nothing"."""
    _entry, data = await _loaded(hass)
    await data.health.async_start(admin.id)
    async with data.health_store.lock:
        data.health_store.add_scan({"findings": [dict(_LOG_FINDING)], "coverage": {}, "id": "s1"})

    async def failing_read(*_args, **_kwargs):
        return {"isError": True, "content": [{"type": "text", "text": "Internal error."}]}, "tools/call", "", "error"

    monkeypatch.setattr(scan_module, "_dispatch_mcp", failing_read)
    monkeypatch.setattr(scan_module, "dispatch_tool_result", lambda response: response)
    assert await data.health.async_check_many(["hf_logs_1"], admin.id) == {}
    assert await data.health.async_check("hf_logs_1", admin.id) is None
    assert data.health_store.last_scan["findings"][0]["status"] == "open"


@pytest.mark.parametrize("how", ["reload", "unload"])
async def test_a_recheck_after_the_runtime_retired_marks_nothing_fixed(hass, enable_custom_integrations, admin, how):
    """A re-check still pending when the entry reloads or unloads is cancelled, and a retired
    manager's reads, refused, change no status."""
    entry, data = await _loaded(hass)
    manager = data.health
    await manager.async_start(admin.id)
    async with data.health_store.lock:
        data.health_store.add_scan({"findings": [dict(_LOG_FINDING)], "coverage": {}, "id": "s1"})
    pending = asyncio.Event()

    async def settle(_seconds):
        pending.set()
        await asyncio.Event().wait()

    record = MagicMock(tool_name="get_logs", access_key_id=grant_id(admin.id), args={HEALTH_FINDING_ARG: ["hf_logs_1"]})
    with patch.object(manager_module.asyncio, "sleep", settle):
        manager.after_fix(record)
        await pending.wait()
    task = next(iter(manager._tasks))
    if how == "reload":
        assert await hass.config_entries.async_reload(entry.entry_id)
    else:
        assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert task.cancelled()
    await manager.async_check_many(["hf_logs_1"], admin.id)
    assert data.health_store.last_scan["findings"][0]["status"] == "open"


async def test_a_reload_ends_the_live_grant_of_an_administrator_demoted_meanwhile(hass, enable_custom_integrations):
    await hass.auth.async_create_user("Owner", group_ids=["system-admin"])
    demoted = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    entry, data = await _loaded(hass)
    await data.health.async_start(demoted.id)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.auth.async_update_user(demoted, group_ids=["system-users"])
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    health = hass.data[DOMAIN].health
    assert health.grant_for(demoted.id) is None and not health.live_grants()
    assert hass.data[DOMAIN].store.list_internal_keys() == []


def _request_as(user) -> MagicMock:
    request = make_admin_request()
    request.__getitem__ = MagicMock(side_effect=lambda k: user if k == KEY_HASS_USER else "rid")
    return request


async def test_a_recheck_reads_as_the_asking_administrators_own_grant(hass, health):
    """Two administrators hold grants; each re-check, from the panel or after a fix, reads as the
    one who asked."""
    await hass.auth.async_create_user("Owner", group_ids=["system-admin"])
    first = await hass.auth.async_create_user("First", group_ids=["system-admin"])
    second = await hass.auth.async_create_user("Second", group_ids=["system-admin"])
    hass.data[DOMAIN] = health
    await health.health.async_start(first.id)
    await health.health.async_start(second.id)
    health.health_store.add_scan({"id": "s1", "findings": [{"ref": "hf_probe", "section": "integrations"}],
                                  "coverage": {}})
    seen = []

    async def fake_check(_hass, _data, grant, _section):
        seen.append(grant.created_by)
        return SectionCheck(frozenset({"hf_probe"}), True)

    view = PhoenixAdminHealthCheckView()
    view.hass = hass
    with patch.object(manager_module, "check_section", side_effect=fake_check):
        response = await view.post(_request_as(second), ref="hf_probe")
        record = MagicMock(tool_name="edit_automation", access_key_id=grant_id(first.id),
                           args={HEALTH_FINDING_ARG: ["hf_probe"]})
        with patch.object(manager_module.asyncio, "sleep", AsyncMock()):
            await health.health._after_fix(record)
    assert response.status == 200
    assert seen == [second.id, first.id]


async def test_a_finding_marked_fixed_stops_authorizing_its_fix(hass, health, admin):
    """The grant's reach follows the report: once a re-check marks a finding fixed, its fix binds no call."""
    finding = {"ref": "hf_auto", "section": "references", "problem": "references_broken", "severity": "high",
               "object_kind": "automation", "object_id": "a1", "name": "Broken", "status": "open",
               "fix": {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"}}
    health.health_store.add_scan({"id": "s1", "findings": [finding], "coverage": {}, "prohibited": []})
    key = await health.health.async_start(admin.id)
    call = {"automation_id": "a1", "config": {"alias": "x"}, "expected_hash": "h"}
    assert health_call_refusal(key.health_scope, "edit_automation", call) is None
    with patch.object(manager_module, "check_section", AsyncMock(return_value=SectionCheck(frozenset(), True))):
        assert await health.health.async_check_many(["hf_auto"], admin.id) == {"hf_auto": "fixed"}
    assert health_call_refusal(key.health_scope, "edit_automation", call) is not None


async def test_a_section_that_could_not_tell_or_an_event_never_becomes_fixed(hass, health, admin):
    findings = [{"ref": "hf_gone", "section": "integrations"}, {"ref": "hf_place", "section": "signin",
                                                               "problem": "signin_new_place"}]
    health.health_store.add_scan({"id": "s1", "findings": findings, "coverage": {}})
    await health.health.async_start(admin.id)
    with patch.object(manager_module, "check_section", AsyncMock(return_value=SectionCheck(frozenset(), False))):
        assert await health.health.async_check_many(["hf_gone", "hf_place"], admin.id) == {}
    with patch.object(manager_module, "check_section", AsyncMock(return_value=SectionCheck(frozenset(), True))):
        assert await health.health.async_check_many(["hf_gone", "hf_place"], admin.id) == {"hf_gone": "fixed"}


async def test_an_extend_racing_a_restart_of_the_grant_leaves_the_new_grant_alone(hass, health, admin):
    """Extend waits on the store lock; by then End and Start made a new grant under the same id,
    whose saved expiry and timer the old key must not overwrite."""
    manager = health.health
    await manager.async_start(admin.id)
    gate = asyncio.Event()
    real_save = manager._save_grant

    async def slow_save(key):
        await gate.wait()
        await real_save(key)

    manager._save_grant = slow_save
    extend = asyncio.create_task(manager.async_extend(admin.id))
    await asyncio.sleep(0)
    manager._save_grant = real_save
    await manager.async_end(admin.id)
    new = await manager.async_start(admin.id)
    timer = manager._timers[new.id]
    gate.set()
    await extend
    record = next(item for item in health.health_store.grants if item["id"] == new.id)
    assert record["expires_at"] == new.expires_at.isoformat() and manager._timers[new.id] is timer


_WEB_FINDING = {"ref": "hf_web", "fingerprint": "fp1", "section": "references", "problem": "references_broken",
                "severity": "high", "object_kind": "automation", "object_id": "a1", "name": "Broken", "status": "open",
                "fix": {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"}}
_WEB_CALL = {"automation_id": "a1", "config": {"alias": "x"}, "expected_hash": "h"}


@pytest.mark.parametrize(("ignore", "binds"), [
    (None, True),
    ({"mode": "always"}, False),
    ({"mode": "seven_days", "until": (utcnow() + timedelta(days=3)).isoformat()}, False),
    ({"mode": "seven_days", "until": (utcnow() - timedelta(days=1)).isoformat()}, True),
    ({"mode": "until_changed", "fingerprint": "fp1"}, False),
    ({"mode": "until_changed", "fingerprint": "other"}, True),
], ids=["no ignore", "always", "seven days running", "seven days ended", "until changed, same", "until changed, changed"])
async def test_an_ignored_finding_binds_no_fix(hass, health, admin, ignore, binds):
    """Ignoring says the finding is not a problem, so it authorizes no fix while the ignore holds."""
    health.health_store.add_scan({"id": "s1", "findings": [dict(_WEB_FINDING)], "coverage": {}, "prohibited": []})
    if ignore is not None:
        health.health_store.ignores["hf_web"] = {"ref": "hf_web", **ignore}
    key = await health.health.async_start(admin.id)
    refusal = health_call_refusal(key.health_scope, "edit_automation", _WEB_CALL)
    assert (refusal is None) is binds


async def test_setting_and_removing_an_ignore_moves_every_live_grants_reach(hass, health, admin):
    """The panel's ignore and its removal change what a grant already running may fix, at once."""
    hass.data[DOMAIN] = health
    health.health_store.add_scan({"id": "s1", "findings": [dict(_WEB_FINDING)], "coverage": {}, "prohibited": []})
    key = await health.health.async_start(admin.id)
    view = PhoenixAdminHealthIgnoreView()
    view.hass = hass

    def request(body: bytes | None = None) -> MagicMock:
        asked = make_admin_request(body=body) if body is not None else make_admin_request()
        asked.__getitem__ = MagicMock(side_effect=lambda k: admin if k == KEY_HASS_USER else "rid")
        return asked

    assert health_call_refusal(key.health_scope, "edit_automation", _WEB_CALL) is None
    assert (await view.put(request(b'{"mode": "always"}'), ref="hf_web")).status == 200
    assert health_call_refusal(key.health_scope, "edit_automation", _WEB_CALL) is not None
    assert (await view.delete(request(), ref="hf_web")).status == 200
    assert health_call_refusal(key.health_scope, "edit_automation", _WEB_CALL) is None

