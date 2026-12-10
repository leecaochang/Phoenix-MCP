"""Left-over entities: one approval removes many, and only the ones the scan found.

An entity its integration no longer provides is a finding whose fix removes its registry entry.
A removal naming several entities is a Health fix only when every one of them is an open
left-over finding; the panel queues a whole group in as few approvals as the batch limit allows,
and never a finding hidden from the agent.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from custom_components.phoenix_mcp.const import DELETE_ENTITY_MAX_BATCH
from custom_components.phoenix_mcp.health import manager as manager_module
from custom_components.phoenix_mcp.health.fixes import HEALTH_TOOLS, health_call_refusal, matching_bindings
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager
from custom_components.phoenix_mcp.health.scan import SectionCheck, build_scope
from custom_components.phoenix_mcp.health.store import HealthStore
from tests.runtime_fixtures import settings_store


def _left_over(ref: str, entity_id: str, **extra) -> dict:
    return {"ref": ref, "section": "devices", "problem": "entity_left_over", "name": entity_id,
            "fix": {"kind": "entity_remove", "tool": "delete_entity", "target": entity_id}, **extra}


def test_a_removal_is_a_fix_only_for_entities_the_scan_found_left_over():
    assert "delete_entity" in HEALTH_TOOLS
    scope = build_scope([_left_over("hf_a", "sensor.old_a"), _left_over("hf_b", "sensor.old_b"),
                         _left_over("hf_hidden", "sensor.secret", agent_hidden=True)], frozenset(), object())
    assert scope.write_entities == frozenset({"sensor.old_a", "sensor.old_b"})
    assert health_call_refusal(scope, "delete_entity", {"entity_id": "sensor.old_a"}) is None
    both = matching_bindings(scope, "delete_entity", {"entity_ids": ["sensor.old_a", "sensor.old_b"]})
    assert sorted(item.ref for item in both) == ["hf_a", "hf_b"]
    for refused in ({"entity_ids": ["sensor.old_a", "sensor.living_room"]}, {"entity_ids": []},
                    {"entity_ids": ["sensor.old_a", "sensor.secret"]}, {"entity_id": "sensor.living_room"}):
        assert health_call_refusal(scope, "delete_entity", refused), refused


async def test_the_panel_queues_a_group_in_as_few_approvals_as_the_limit_allows():
    store = HealthStore()
    total = DELETE_ENTITY_MAX_BATCH + 3
    store.scans = [{"findings": [_left_over(f"hf_{index}", f"sensor.old_{index}") for index in range(total)]
                    + [{"ref": "hf_room", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev1"}},
                       _left_over("hf_hidden", "sensor.secret", agent_hidden=True)]}]
    grant = object()
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=settings_store()), _refuse_when_stopped=lambda: None, _queue_locks={},
                            grant_for=lambda user: grant if user == "admin" else None)
    dispatch = AsyncMock(side_effect=[({}, "tools/call", "approval:delete_entity:appr_1", "pending_approval"),
                                      ({}, "tools/call", "approval:delete_entity:appr_2", "pending_approval")])
    refs = [f"hf_{index}" for index in range(total)]
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        queued = await HealthManager.async_queue_group_fix(owner, "admin", refs)
        assert queued == [{"outcome": "pending_approval", "approval_id": "appr_1", "count": DELETE_ENTITY_MAX_BATCH},
                          {"outcome": "pending_approval", "approval_id": "appr_2", "count": 3}]
        first, second = (call.args[2] for call in dispatch.await_args_list)
        assert first["name"] == "delete_entity" and len(first["arguments"]["entity_ids"]) == DELETE_ENTITY_MAX_BATCH
        assert second["arguments"]["entity_ids"] == [f"sensor.old_{index}" for index in range(DELETE_ENTITY_MAX_BATCH, total)]
        assert all(call.args[3] is grant for call in dispatch.await_args_list)
        # A mixed group, a hidden finding, or nothing known has no shared fix; nothing is queued.
        for bad in (["hf_0", "hf_room"], ["hf_0", "hf_hidden"], ["hf_unknown"]):
            assert await HealthManager.async_queue_group_fix(owner, "admin", bad) is None
        assert dispatch.await_count == 2
        with pytest.raises(HealthGrantError):
            await HealthManager.async_queue_group_fix(owner, "someone", refs)


async def test_a_batch_is_checked_again_once_per_section(hass):
    store = HealthStore()
    store.scans = [{"findings": [_left_over("hf_a", "sensor.old_a"), _left_over("hf_b", "sensor.old_b"),
                                 {"ref": "hf_room", "section": "tidy"}]}]
    updated = []
    hass.bus.async_listen("phoenix_mcp_health_updated", updated.append)
    owner = SimpleNamespace(store=store, hass=hass, data=SimpleNamespace(store=settings_store()), grant_for=lambda _user: object(),
                            killed=False, _still_live=lambda _grant: True, _rescope=AsyncMock())
    sections = AsyncMock(side_effect=lambda _hass, _data, _grant, section: SectionCheck(
        frozenset({"hf_b"} if section == "devices" else ()), True))
    with patch.object(manager_module, "check_section", sections):
        statuses = await HealthManager.async_check_many(owner, ["hf_a", "hf_b", "hf_room", "hf_a"], "admin")
    assert statuses == {"hf_a": "fixed", "hf_b": "remains", "hf_room": "fixed"}
    assert sorted(call.args[3] for call in sections.await_args_list) == ["devices", "tidy"]
    assert [f.get("status") for f in store.scans[0]["findings"]] == ["fixed", "remains", "fixed"]
    # An open Health panel reads the report again.
    await hass.async_block_till_done()
    assert len(updated) == 1


def test_a_device_batch_is_a_fix_only_when_each_device_only_moves_into_an_area():
    scope = build_scope([
        {"ref": "hf_k", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev_k", "suggested": "kitchen"}},
        {"ref": "hf_h", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev_h"}},
    ], frozenset(), object())
    ok = {"devices": [{"device_id": "dev_k", "changes": {"area_id": "kitchen"}},
                      {"device_id": "dev_h", "changes": {"area_id": "hall"}}]}
    assert sorted(item.ref for item in matching_bindings(scope, "set_device", ok)) == ["hf_h", "hf_k"]
    for refused in (
        {"devices": [{"device_id": "dev_k", "changes": {"area_id": "kitchen"}}, {"device_id": "dev_x", "changes": {"area_id": "hall"}}]},
        {"devices": [{"device_id": "dev_k", "changes": {"area_id": "kitchen", "name": "Renamed"}}]},
        {"devices": [{"device_id": "dev_k", "changes": {"area_id": None}}]},
        {"devices": [{"device_id": "dev_k", "changes": {"enabled": False}}]},
        {"devices": []},
    ):
        assert health_call_refusal(scope, "set_device", refused), refused


async def test_suggested_areas_queue_one_approval_for_the_devices_with_one_clear_suggestion():
    store = HealthStore()
    store.scans = [{"findings": [
        {"ref": "hf_k", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev_k", "suggested": "kitchen"}},
        {"ref": "hf_g", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev_g", "suggested": "garage"}},
        {"ref": "hf_none", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev_n"}},
    ]}]
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=settings_store()), grant_for=lambda user: object(),
                            _refuse_when_stopped=lambda: None, _queue_locks={})
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:set_device:appr_5", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        queued = await HealthManager.async_queue_group_fix(owner, "admin", ["hf_k", "hf_g"])
        assert queued == [{"outcome": "pending_approval", "approval_id": "appr_5", "count": 2}]
        assert dispatch.await_args.args[2] == {"name": "set_device", "arguments": {"devices": [
            {"device_id": "dev_k", "changes": {"area_id": "kitchen"}},
            {"device_id": "dev_g", "changes": {"area_id": "garage"}}]}}
        # A device with no clear suggestion needs a choice, so a group holding one queues nothing.
        assert await HealthManager.async_queue_group_fix(owner, "admin", ["hf_k", "hf_none"]) is None
    assert dispatch.await_count == 1
