"""Integration-aware device removal, ownership races, and MESA safety."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tools.registry import (
    _REMOVE_DEVICE_CONTEXT_FINGERPRINT,
    _REMOVE_DEVICE_MESA_FINGERPRINT,
    _build_diff_remove_device,
    _device_mesa_decision,
    _execute_remove_device,
    _resolve_device_removal_context,
)
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.access_key_store import (
    GlobalSettings,
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
    AccessKeyStore,
)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _profile(key: str, mode: str) -> SemanticProfile:
    return SemanticProfile.from_dict(
        key,
        {"semantic_profile": {"operational_boundaries": {"control_mode": mode}}},
        default_origin=MetadataOrigin.USER,
    )


def _access_key(device_id: str, *, cap: str = "allow", state: str = "GREEN") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="device-remove-test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        cap_integration_write=cap,
        cap_registry_read="allow",
        permissions=PermissionTree(
            devices={device_id: PermissionNode(state=state)}
        ),
    )


async def _data(hass: HomeAssistant, mesa_mode: str = "off") -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode=mesa_mode)
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    data = PhoenixData(
        store=store,
        rate_limiter=MagicMock(),
        audit=MagicMock(),
        hass=hass,
        mesa=await async_setup_mesa(hass, mesa_mode),
    )
    hass.data[DOMAIN] = data
    return data


def _add_owner_entity(
    hass: HomeAssistant,
    owner: MockConfigEntry,
    device_id: str,
    unique_id: str,
) -> str:
    entry = er.async_get(hass).async_get_or_create(
        "sensor",
        owner.domain,
        unique_id,
        config_entry=owner,
        device_id=device_id,
        suggested_object_id=unique_id,
    )
    hass.states.async_set(entry.entity_id, "1")
    return entry.entity_id


def _make_legacy_shared_device(device: object, *entry_ids: str) -> None:
    """Emulate HA's pre-2026.9 composite ownership shape without deprecated APIs."""
    if not hasattr(device, "_pending_move"):
        object.__setattr__(device, "config_entries", set(entry_ids))
        object.__setattr__(device, "config_entries_subentries", {eid: {None} for eid in entry_ids})
        return
    object.__setattr__(device, "_pending_move", None)
    object.__setattr__(
        device,
        "_composite_subentries",
        {entry_id: {None} for entry_id in entry_ids},
    )


@pytest.fixture
def removal_env(hass: HomeAssistant) -> dict:
    owner = MockConfigEntry(
        domain="test_integration", entry_id="remove-owner", title="Remove owner"
    )
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={(owner.domain, "remove-device")},
        name="Removal test device",
    )
    entity_id = _add_owner_entity(hass, owner, device.id, "remove-owner-entity")
    return {"owner": owner, "device": device, "entity_id": entity_id}


async def test_unsupported_integration_is_refused_before_approval(
    hass: HomeAssistant, removal_env
):
    data = await _data(hass)
    gate = AsyncMock()
    with (
        patch(
            "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
            AsyncMock(return_value=None),
        ),
        patch("custom_components.phoenix_mcp.tools.registry._gate", gate),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device",
            {"device_id": removal_env["device"].id},
            _access_key(removal_env["device"].id, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "invalid_request"
    assert "does not support" in content["content"][0]["text"]
    gate.assert_not_awaited()


@pytest.mark.parametrize("failure", ["reject", "exception"])
async def test_hook_rejection_or_exception_leaves_registry_ownership(
    hass: HomeAssistant, removal_env, failure
):
    hook = (
        AsyncMock(return_value=False)
        if failure == "reject"
        else AsyncMock(side_effect=RuntimeError("hook failed"))
    )
    data = await _data(hass)
    device_id = removal_env["device"].id
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )
    assert outcome == "denied"
    assert "integration" in content["content"][0]["text"].lower()
    assert dr.async_get(hass).async_get(device_id) == removal_env["device"]
    assert data.versions.list_for("device", device_id) == []


async def test_integration_may_remove_device_itself(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id

    async def remove_in_hook(_hass, _entry, _device):
        dr.async_get(hass).async_remove_device(device_id)
        return True

    data = await _data(hass)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=remove_in_hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )
    assert outcome == "allowed"
    assert _body(content)["device_disappeared"] is True
    assert dr.async_get(hass).async_get(device_id) is None


async def test_child_device_removal_uses_child_ownership(
    hass: HomeAssistant, removal_env
):
    registry = dr.async_get(hass)
    child = registry.async_get_or_create_child(
        config_entry_id=removal_env["owner"].entry_id,
        identifiers={(removal_env["owner"].domain, "removable-child")},
        name="Removable child",
        parent_device_id=removal_env["device"].id,
    )
    hook = AsyncMock(return_value=True)
    data = await _data(hass)

    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": child.id}, _access_key(child.id), hass, data
        )

    assert outcome == "allowed"
    assert _body(content)["device_disappeared"] is True
    assert registry.async_get(child.id) is None
    hook.assert_awaited_once()


@pytest.fixture
def part_env(hass: HomeAssistant, removal_env) -> dict:
    """A child device of the removal device, with one entity of its own."""
    part = dr.async_get(hass).async_get_or_create_child(
        config_entry_id=removal_env["owner"].entry_id,
        identifiers={(removal_env["owner"].domain, "removal-part")},
        name="Removal part",
        parent_device_id=removal_env["device"].id,
    )
    part_entity = _add_owner_entity(
        hass, removal_env["owner"], part.id, "removal-part-entity"
    )
    return {**removal_env, "part": part, "part_entity": part_entity}


async def test_parent_removal_covers_child_devices(hass: HomeAssistant, part_env):
    device_id = part_env["device"].id
    data = await _data(hass)
    hook = AsyncMock(return_value=True)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        context = await _resolve_device_removal_context(
            {"device_id": device_id}, _access_key(device_id), hass
        )
        assert not isinstance(context, tuple)
        assert context.part_device_ids == [part_env["part"].id]
        assert context.child_device_ids == []
        assert context.affected_entity_ids == sorted(
            [part_env["entity_id"], part_env["part_entity"]]
        )
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )

    assert outcome == "allowed"
    assert dr.async_get(hass).async_get(part_env["part"].id) is None
    version = data.versions.list_for("device", device_id)[0]
    assert version.before["child_devices_removed_with_device"] == [part_env["part"].id]


async def test_parent_removal_refuses_unwritable_child_device(
    hass: HomeAssistant, part_env
):
    device_id = part_env["device"].id
    key = _access_key(device_id)
    key.permissions.devices[part_env["part"].id] = PermissionNode(state="RED")
    hook = AsyncMock(return_value=True)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, key, hass, await _data(hass)
        )

    assert outcome == "denied"
    assert "child devices" in content["content"][0]["text"]
    assert part_env["part"].id not in content["content"][0]["text"]
    hook.assert_not_awaited()
    assert dr.async_get(hass).async_get(part_env["part"].id) is not None


async def test_parent_removal_honours_child_entity_mesa(hass: HomeAssistant, part_env):
    device_id = part_env["device"].id
    data = await _data(hass, "enforced")
    data.mesa.store.set(
        part_env["part_entity"], _profile(part_env["part_entity"], "read_only")
    )
    hook = AsyncMock(return_value=True)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )

    assert outcome == "denied"
    assert "read_only" in content["content"][0]["text"]
    hook.assert_not_awaited()


async def test_multi_owner_requires_selection_and_removes_only_selected_owner(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id
    second = MockConfigEntry(
        domain="second_integration", entry_id="second-owner", title="Second owner"
    )
    second.add_to_hass(hass)
    second_entity = _add_owner_entity(hass, second, device_id, "second-owner-entity")
    data = await _data(hass)
    hook = AsyncMock(return_value=True)
    hook_resolver = AsyncMock(return_value=hook)
    registry = dr.async_get(hass)
    original_update = registry.async_update_device
    removed = False

    def legacy_owners(_device):
        return [second.entry_id] if removed else [removal_env["owner"].entry_id, second.entry_id]

    def legacy_update(target_id, **kwargs):
        nonlocal removed
        if kwargs.get("remove_config_entry_id") == removal_env["owner"].entry_id:
            removed = True
            return registry.async_get(target_id)
        return original_update(target_id, **kwargs)

    with (
        patch(
            "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
            hook_resolver,
        ),
        patch(
            "custom_components.phoenix_mcp.tools.registry.device_config_entry_ids",
            side_effect=legacy_owners,
        ),
        patch.object(registry, "async_update_device", side_effect=legacy_update),  # Core cannot: pre-2026.9 shared-owner removal; current Core keeps one owner and rejects remove_config_entry_id
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )
        assert outcome == "invalid_request"
        assert "multiple owners" in content["content"][0]["text"]

        content, outcome, _ = await _call_tool(
            "remove_device",
            {"device_id": device_id, "config_entry_id": removal_env["owner"].entry_id},
            _access_key(device_id),
            hass,
            data,
        )
    assert outcome == "allowed"
    body = _body(content)
    assert body["device_disappeared"] is False
    assert body["remaining_owners"][0]["entry_id"] == second.entry_id
    current = dr.async_get(hass).async_get(device_id)
    assert current is not None
    assert er.async_get(hass).async_get(second_entity) is not None

    version = data.versions.list_for("device", device_id)[0]
    assert version.action == "delete"
    assert version.before["restorable"] is False
    assert version.before["device_disappeared"] is False
    content, outcome, _ = await async_restore_version(
        version, "admin-remove", hass, data
    )
    assert outcome == "invalid_request"
    assert "cannot be restored" in content["content"][0]["text"]


async def test_preview_contains_exact_affected_relationships_and_safety_context(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id
    data = await _data(hass)
    data.store.list_access_keys.return_value = [_access_key(device_id)]
    hook = AsyncMock(return_value=True)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        context = await _resolve_device_removal_context(
            {"device_id": device_id}, _access_key(device_id), hass
        )
    assert not isinstance(context, tuple)
    mesa = _device_mesa_decision(
        data,
        _access_key(device_id),
        hass,
        context.device,
        actions=["remove"],
        service_data={},
        session_id="preview",
        entity_ids=context.affected_entity_ids,
    )
    assert not isinstance(mesa, tuple)
    relationships = {"consumers": [{"kind": "automation", "id": "consumer"}]}
    with patch(
        "custom_components.phoenix_mcp.tools.registry._registry_relationships_preview",
        AsyncMock(return_value=relationships),
    ):
        diff = await _build_diff_remove_device(
            context, _access_key(device_id), hass, data, mesa
        )
    preview = diff["preview"]
    assert preview["affected_entities"] == [removal_env["entity_id"]]
    assert preview["relationships"] == relationships
    assert preview["selected_owner"]["supports_remove_device"] is True
    assert preview["device_permission_references"]
    assert preview["device_mesa_profile"] is None


async def test_mesa_evaluates_exact_selected_owner_membership(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id
    second = MockConfigEntry(
        domain="second_integration", entry_id="mesa-second", title="MESA second"
    )
    second.add_to_hass(hass)
    _make_legacy_shared_device(
        dr.async_get(hass).async_get(device_id),
        removal_env["owner"].entry_id,
        second.entry_id,
    )
    unaffected = _add_owner_entity(hass, second, device_id, "mesa-unaffected")
    data = await _data(hass, "enforced")
    data.mesa.store.set(
        removal_env["entity_id"],
        _profile(removal_env["entity_id"], "autonomous"),
    )
    data.mesa.store.set(unaffected, _profile(unaffected, "read_only"))
    hook = AsyncMock(return_value=True)
    registry = dr.async_get(hass)

    def remove_legacy_owner(target_id: str, **kwargs):
        if kwargs.get("remove_config_entry_id") == removal_env["owner"].entry_id:
            _make_legacy_shared_device(registry.async_get(target_id), second.entry_id)
        return registry.async_get(target_id)

    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ), patch.object(registry, "async_update_device", side_effect=remove_legacy_owner):  # Core cannot: pre-2026.9 shared-owner removal; current Core keeps one owner and rejects remove_config_entry_id
        content, outcome, _ = await _call_tool(
            "remove_device",
            {
                "device_id": device_id,
                "config_entry_id": removal_env["owner"].entry_id,
            },
            _access_key(device_id),
            hass,
            data,
        )
    assert outcome == "allowed"
    assert _body(content)["remaining_owners"][0]["entry_id"] == second.entry_id


async def test_affected_read_only_and_empty_membership_fail_closed(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id
    data = await _data(hass, "enforced")
    data.mesa.store.set(
        removal_env["entity_id"], _profile(removal_env["entity_id"], "read_only")
    )
    hook = AsyncMock(return_value=True)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )
    assert outcome == "denied"
    assert "read_only" in content["content"][0]["text"]
    hook.assert_not_awaited()

    data.mesa.store.delete(removal_env["entity_id"])
    er.async_get(hass).async_remove(removal_env["entity_id"])
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device_id}, _access_key(device_id), hass, data
        )
    assert outcome == "denied"
    assert "unresolved_device_context" in content["content"][0]["text"]
    hook.assert_not_awaited()


async def test_approval_revalidates_membership_permission_capability_and_support(
    hass: HomeAssistant, removal_env
):
    device_id = removal_env["device"].id
    data = await _data(hass)
    hook = AsyncMock(return_value=True)
    gate = AsyncMock(return_value=({}, "pending_approval", "approval"))
    with (
        patch(
            "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
            AsyncMock(return_value=hook),
        ),
        patch("custom_components.phoenix_mcp.tools.registry._gate", gate),
    ):
        _content, outcome, _ = await _call_tool(
            "remove_device",
            {"device_id": device_id},
            _access_key(device_id, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    approved_args = gate.await_args.kwargs["args"]
    assert isinstance(approved_args[_REMOVE_DEVICE_CONTEXT_FINGERPRINT], str)
    assert isinstance(approved_args[_REMOVE_DEVICE_MESA_FINGERPRINT], str)

    _add_owner_entity(
        hass, removal_env["owner"], device_id, "joined-while-remove-pending"
    )
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=hook),
    ):
        content, outcome, _ = await async_execute_approved_tool(
            "remove_device", approved_args, _access_key(device_id), hass, data
        )
    assert outcome == "denied"
    assert "changed after approval" in content["content"][0]["text"]
    hook.assert_not_awaited()

    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=None),
    ):
        _content, outcome, _ = await _execute_remove_device(
            approved_args, _access_key(device_id), hass, data
        )
    assert outcome == "invalid_request"

    _content, outcome, _ = await _execute_remove_device(
        approved_args, _access_key(device_id, cap="deny"), hass, data
    )
    assert outcome == "denied"
    _content, outcome, _ = await _execute_remove_device(
        approved_args, _access_key(device_id, state="RED"), hass, data
    )
    assert outcome == "denied"


async def test_phoenix_owned_entry_is_never_removable(hass: HomeAssistant):
    owner = MockConfigEntry(domain=DOMAIN, entry_id="phoenix-owner")
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={(DOMAIN, "phoenix-device")},
    )
    data = await _data(hass)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._async_device_removal_hook",
        AsyncMock(return_value=AsyncMock(return_value=True)),
    ):
        content, outcome, _ = await _call_tool(
            "remove_device", {"device_id": device.id}, _access_key(device.id), hass, data
        )
    assert outcome in ("denied", "not_found")
    assert content.get("isError") is True


@pytest.mark.parametrize("phase", ["loading", "hook"])
@pytest.mark.parametrize("change", ["scope", "capability", "membership", "mesa"])
async def test_removal_revalidates_after_each_wait(hass, removal_env, phase, change):
    """A new target or lost grant during an await cannot authorize cleanup."""
    device_id = removal_env["device"].id
    access_key = _access_key(device_id)
    data = await _data(hass, "enforced" if change == "mesa" else "off")
    if change == "mesa":
        data.mesa.store.set(
            removal_env["entity_id"], _profile(removal_env["entity_id"], "autonomous")
        )
    entered, release = asyncio.Event(), asyncio.Event()

    async def hook(*args):
        if phase == "hook":
            entered.set()
            await release.wait()
        return True

    called_hook = AsyncMock(side_effect=hook)

    async def load(*args):
        if phase == "loading":
            entered.set()
            await release.wait()
        return called_hook

    with patch("custom_components.phoenix_mcp.tools.registry._async_device_removal_hook", side_effect=load):
        task = asyncio.create_task(_execute_remove_device(
            {"device_id": device_id}, access_key, hass, data
        ))
        try:
            await asyncio.wait_for(entered.wait(), 1)
            if change == "scope":
                access_key.permissions.devices[device_id].state = "RED"
            elif change == "capability":
                access_key.cap_integration_write = "deny"
            elif change == "membership":
                _add_owner_entity(hass, removal_env["owner"], device_id, "new-during-wait")
            else:
                data.mesa.store.set(
                    removal_env["entity_id"], _profile(removal_env["entity_id"], "read_only")
                )
        finally:
            release.set()
        content, outcome, _ = await task
    if phase == "loading" and change == "membership":
        # No prior approval: the fresh membership is what the hook receives.
        assert outcome == "allowed"
        called_hook.assert_awaited_once()
    else:
        assert outcome == "denied"
        assert dr.async_get(hass).async_get(device_id) is not None
        if phase == "hook":
            called_hook.assert_awaited_once()
            assert "effects may already have occurred" in content["content"][0]["text"]
        else:
            called_hook.assert_not_awaited()


@pytest.mark.parametrize("phase", ["loading", "hook"])
async def test_cancelled_removal_never_runs_later_cleanup(hass, removal_env, phase):
    device_id = removal_env["device"].id
    access_key = _access_key(device_id)
    data = await _data(hass)
    entered = asyncio.Event()

    async def hook(*args):
        if phase == "hook":
            entered.set()
            await asyncio.Event().wait()
        return True

    called_hook = AsyncMock(side_effect=hook)

    async def load(*args):
        if phase == "loading":
            entered.set()
            await asyncio.Event().wait()
        return called_hook

    with patch("custom_components.phoenix_mcp.tools.registry._async_device_removal_hook", side_effect=load):
        task = asyncio.create_task(_execute_remove_device(
            {"device_id": device_id}, access_key, hass, data
        ))
        await asyncio.wait_for(entered.wait(), 1)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert dr.async_get(hass).async_get(device_id) is not None
    assert called_hook.await_count == (1 if phase == "hook" else 0)


def test_owner_summary_title_gets_the_list_integrations_scrub():
    from custom_components.phoenix_mcp.tools.registry import _device_owner_summary

    owner = MockConfigEntry(domain="test_integration", entry_id="titled", title="NAS at http://10.0.0.5:5000")
    assert _device_owner_summary(owner)["title"] == "NAS at <redacted-url>"
