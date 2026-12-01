"""A Health grant reads the whole home, writes only what an open finding's fix names, and is never a key.

Built on a real key store, Core registries and the real dispatcher, so the refusals tested are
the ones every ingress meets.
"""

from __future__ import annotations

from datetime import timedelta
import json
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import HealthGrantKey, is_health
from custom_components.phoenix_mcp.approvals import (
    REASON_HEALTH_DISABLED, REASON_HEALTH_GRANT_ENDED, HealthFixUnboundError, async_create_pending_approval,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.capability import access_key_has_write_scope
from custom_components.phoenix_mcp.const import HEALTH_FINDING_TOOL
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.fixes import HEALTH_FINDING_ARG, HEALTH_TOOLS, health_call_refusal
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager, grant_id
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.policy_engine import (
    Permission, resolve, resolve_config_entry_registry_access, resolve_config_entry_registry_write,
    resolve_device_registry_access, resolve_device_registry_write,
)
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_catalog import build_mcp_tool_list
from custom_components.phoenix_mcp.tool_dispatch import _announced_tools, _call_tool
from tests.runtime_fixtures import with_expected_hash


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
