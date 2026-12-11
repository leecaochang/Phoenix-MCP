"""Device registry metadata writes, approval revalidation, and guardrail safety."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tools.registry import (
    _DEVICE_RULE_FINGERPRINT,
    _build_diff_set_device,
    _execute_set_device,
)
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.access_key_store import (
    GlobalSettings,
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
    AccessKeyStore,
)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _access_key(
    device_id: str,
    *,
    cap: str = "allow",
    device_state: str = "GREEN",
    entities: dict[str, PermissionNode] | None = None,
) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="device-write-test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        cap_registry_write=cap,
        cap_registry_read="allow",
        permissions=PermissionTree(
            devices={device_id: PermissionNode(state=device_state)},
            entities=entities or {},
        ),
    )


async def _data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    data = PhoenixData(
        store=store,
        rate_limiter=MagicMock(),
        audit=MagicMock(),
        hass=hass,
    )
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def device_env(hass: HomeAssistant) -> dict:
    owner = MockConfigEntry(
        domain="test_integration", entry_id="device-owner", title="Device owner"
    )
    owner.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Device office")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={("test_integration", "device-write")},
        name="Original device",
    )
    entities: list[str] = []
    for domain, unique_id in (("light", "device-light"), ("sensor", "device-sensor")):
        entry = er.async_get(hass).async_get_or_create(
            domain,
            "test_integration",
            unique_id,
            config_entry=owner,
            device_id=device.id,
            suggested_object_id=unique_id,
        )
        hass.states.async_set(entry.entity_id, "off" if domain == "light" else "1")
        entities.append(entry.entity_id)
    return {
        "owner": owner,
        "area_id": area.id,
        "device_id": device.id,
        "entities": entities,
    }


async def test_whole_device_write_requires_explicit_device_green(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    inherited = AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="inherited-only",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        cap_registry_write="allow",
        permissions=PermissionTree(
            domains={"light": PermissionNode(state="GREEN")}
        ),
    )
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_device", {"device_id": device_id, "changes": {"add_labels": []}}, inherited, hass, data
    )
    assert outcome == "denied"
    assert "explicit WRITE" in content["content"][0]["text"]


async def test_child_device_update_uses_child_registry_api(
    hass: HomeAssistant, device_env
):
    registry = dr.async_get(hass)
    child = registry.async_get_or_create_child(
        config_entry_id=device_env["owner"].entry_id,
        identifiers={("test_integration", "writable-child")},
        name="Writable child",
        parent_device_id=device_env["device_id"],
    )
    data = await _data(hass)

    content, outcome, _ = await _execute_set_device(
        {
            "device_id": child.id,
            "name": "Renamed child",
            "area_id": device_env["area_id"],
        },
        _access_key(child.id),
        hass,
        data,
    )

    assert outcome == "allowed"
    assert _body(content)["updated"]["name_by_user"] == "Renamed child"
    updated = registry.async_get(child.id)
    assert updated.name_by_user == "Renamed child"
    assert updated.area_id == device_env["area_id"]


@pytest.mark.parametrize(
    "blocked_node",
    [
        {"entity": PermissionNode(state="YELLOW")},
        {"device": PermissionNode(state="RED")},
    ],
)
async def test_parent_disable_requires_write_on_child_devices(
    hass: HomeAssistant, device_env, blocked_node
):
    registry = dr.async_get(hass)
    part = registry.async_get_or_create_child(
        config_entry_id=device_env["owner"].entry_id,
        identifiers={("test_integration", "disable-part")},
        name="Disable part",
        parent_device_id=device_env["device_id"],
    )
    part_entity = er.async_get(hass).async_get_or_create(
        "switch", "test_integration", "disable-part-switch",
        config_entry=device_env["owner"],
        device_id=part.id,
    ).entity_id
    hass.states.async_set(part_entity, "on")
    data = await _data(hass)

    diff = await _build_diff_set_device(
        {"device_id": device_env["device_id"], "enabled": False},
        _access_key(device_env["device_id"]),
        hass,
    )
    assert part_entity in diff["preview"]["affected_entities"]

    key = _access_key(device_env["device_id"])
    if "entity" in blocked_node:
        key.permissions.entities[part_entity] = blocked_node["entity"]
    else:
        key.permissions.devices[part.id] = blocked_node["device"]
    content, outcome, _ = await _execute_set_device(
        {"device_id": device_env["device_id"], "enabled": False}, key, hass, data
    )

    assert outcome == "denied"
    assert "child devices" in content["content"][0]["text"]
    assert registry.async_get(device_env["device_id"]).disabled_by is None


async def test_nullable_fields_labels_and_version_restore(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    access_key = _access_key(device_id)
    data = await _data(hass)
    label = lr.async_get(hass).async_create("Device registry test")

    content, outcome, _ = await _call_tool(
        "set_device",
        {
            "device_id": device_id,
            "changes": {
                "name": "Disposable Ping",
                "area_id": device_env["area_id"],
                "add_labels": [label.label_id],
            },
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "allowed"
    assert _body(content)["labels_added"] == [label.label_id]
    desired = data.versions.list_for("device", device_id)[0]
    assert desired.after == {
        "device_id": device_id,
        "name": "Disposable Ping",
        "area_id": device_env["area_id"],
        "disabled_by": None,
        "labels": [label.label_id],
    }

    _content, outcome, _ = await _call_tool(
        "set_device",
        {
            "device_id": device_id,
            "changes": {
                "name": None,
                "area_id": None,
                "remove_labels": [label.label_id],
            },
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "allowed"
    current = dr.async_get(hass).async_get(device_id)
    assert current.name_by_user is None
    assert current.area_id is None
    assert current.labels == set()

    _content, outcome, _ = await async_restore_version(
        desired, "admin-device", hass, data, side="after"
    )
    assert outcome == "allowed"
    restored = dr.async_get(hass).async_get(device_id)
    assert restored.name_by_user == "Disposable Ping"
    assert restored.area_id == device_env["area_id"]
    assert restored.labels == {label.label_id}
    newest = data.versions.list_for("device", device_id)[0]
    assert newest.action == "rollback"


async def test_unknown_label_is_rejected_before_approval(
    hass: HomeAssistant, device_env
):
    data = await _data(hass)
    gate = AsyncMock()
    with patch("custom_components.phoenix_mcp.tools.registry._gate", gate):
        content, outcome, _ = await _call_tool(
            "set_device",
            {"device_id": device_env["device_id"], "changes": {"add_labels": ["missing"]}},
            _access_key(device_env["device_id"], cap="confirm"),
            hass,
            data,
        )
    assert outcome == "invalid_request"
    assert "Unknown label" in content["content"][0]["text"]
    gate.assert_not_awaited()


async def test_label_reference_is_revalidated_at_execution(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    data = await _data(hass)
    label_registry = lr.async_get(hass)
    label = label_registry.async_create("Approval window device label")
    args = {"device_id": device_id, "add_labels": [label.label_id]}
    label_registry.async_delete(label.label_id)
    content, outcome, _ = await _execute_set_device(
        args, _access_key(device_id), hass, data
    )
    assert outcome == "invalid_request"
    assert "Unknown label" in content["content"][0]["text"]


async def test_only_user_disabled_state_can_be_toggled(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    registry = dr.async_get(hass)
    registry.async_update_device(
        device_id, disabled_by=dr.DeviceEntryDisabler.INTEGRATION
    )
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_device",
        {"device_id": device_id, "changes": {"enabled": True}},
        _access_key(device_id),
        hass,
        data,
    )
    assert outcome == "invalid_request"
    assert "disabled by integration" in content["content"][0]["text"]
    assert registry.async_get(device_id).disabled_by == dr.DeviceEntryDisabler.INTEGRATION


async def test_enable_refuses_disabled_owner(hass: HomeAssistant):
    owner = MockConfigEntry(
        domain="test_integration",
        entry_id="disabled-owner",
        disabled_by=ConfigEntryDisabler.USER,
    )
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={("test_integration", "disabled-owner-device")},
        disabled_by=dr.DeviceEntryDisabler.CONFIG_ENTRY,
    )
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_device",
        {"device_id": device.id, "changes": {"enabled": True}},
        _access_key(device.id),
        hass,
        data,
    )
    assert outcome == "invalid_request"
    assert "owning config entry" in content["content"][0]["text"]


async def test_child_restriction_blocks_name_area_and_enabled_but_not_labels(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    blocked_entity = device_env["entities"][0]
    access_key = _access_key(
        device_id,
        entities={blocked_entity: PermissionNode(state="YELLOW")},
    )
    data = await _data(hass)
    label = lr.async_get(hass).async_create("Restriction-safe label")
    for update in (
        {"name": "Blocked"},
        {"area_id": device_env["area_id"]},
        {"enabled": False},
    ):
        content, outcome, _ = await _call_tool(
            "set_device", {"device_id": device_id, "changes": update}, access_key, hass, data
        )
        assert outcome == "denied"
        assert blocked_entity in _body(content)["blocked_entities"]

    _content, outcome, _ = await _call_tool(
        "set_device",
        {"device_id": device_id, "changes": {"add_labels": [label.label_id]}},
        access_key,
        hass,
        data,
    )
    assert outcome == "allowed"


async def test_disable_preview_includes_membership_and_relationships(
    hass: HomeAssistant, device_env
):
    expected = {"consumers": [{"kind": "automation", "id": "uses-device"}]}
    relationship_preview = AsyncMock(return_value=expected)
    with patch(
        "custom_components.phoenix_mcp.tools.registry._registry_relationships_preview",
        relationship_preview,
    ):
        diff = await _build_diff_set_device(
            {"device_id": device_env["device_id"], "enabled": False},
            _access_key(device_env["device_id"]),
            hass,
        )
    assert diff["preview"]["affected_entities"] == sorted(device_env["entities"])
    assert diff["preview"]["relationships"] == expected
    relationship_preview.assert_awaited_once_with(hass, sorted(device_env["entities"]))


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_device_rules_apply_to_name_and_disable(
    hass: HomeAssistant, device_env, mode
):
    """A Read-only or hidden device refuses a rename and a disable."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device_id, mode)
    for update in ({"name": "Guarded name"}, {"enabled": False}):
        _content, outcome, _ = await _call_tool(
            "set_device",
            {"device_id": device_id, "changes": update},
            _access_key(device_id),
            hass,
            data,
        )
        assert outcome == "denied"
    device = dr.async_get(hass).async_get(device_id)
    assert device.name_by_user is None and device.disabled_by is None


async def test_area_and_labels_have_no_rule_gate(
    hass: HomeAssistant, device_env
):
    """Under a Confirm device rule, an area or label change runs without an approval."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device_id, "confirm")
    label = lr.async_get(hass).async_create("No guardrail metadata")
    content, outcome, _ = await _call_tool(
        "set_device",
        {
            "device_id": device_id,
            "changes": {
                "area_id": device_env["area_id"],
                "add_labels": [label.label_id],
            },
        },
        _access_key(device_id),
        hass,
        data,
    )
    assert outcome == "allowed", content
    assert data.store.get_pending_approvals() == []
    assert label.label_id in dr.async_get(hass).async_get(device_id).labels


async def test_restrictive_device_rule_cannot_be_loosened_by_entity_rules(
    hass: HomeAssistant, device_env
):
    """Allow rules on every entity do not lift a Read-only rule on their device."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device_id, "read_only")
    for entity_id in device_env["entities"]:
        await data.rules.async_set(hass, "entities", entity_id, "allow")
    _content, outcome, _ = await _call_tool(
        "set_device",
        {"device_id": device_id, "changes": {"name": "Still blocked"}},
        _access_key(device_id),
        hass,
        data,
    )
    assert outcome == "denied"
    assert dr.async_get(hass).async_get(device_id).name_by_user is None


async def test_rule_confirm_joins_normal_approval_and_covers_membership(
    hass: HomeAssistant, device_env
):
    """With a Confirm device rule and a Confirm capability, one capability approval pins the rule context."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device_id, "confirm")
    gate = AsyncMock(return_value=({}, "pending_approval", "cap-approval"))
    create = AsyncMock()
    with (
        patch("custom_components.phoenix_mcp.tools.registry._gate", gate),
        patch(
            "custom_components.phoenix_mcp.tools.registry._create_registry_rule_approval",
            create,
        ),
    ):
        _content, outcome, _ = await _call_tool(
            "set_device",
            {"device_id": device_id, "changes": {"name": "Confirmed device"}},
            _access_key(device_id, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    assert isinstance(saved[_DEVICE_RULE_FINGERPRINT], str)
    create.assert_not_awaited()


async def test_capability_approval_pins_membership_with_no_rules(
    hass: HomeAssistant, device_env
):
    """A capability approval pins the device's membership even when no guardrail exists."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    gate = AsyncMock(return_value=({}, "pending_approval", "cap-approval"))
    with patch("custom_components.phoenix_mcp.tools.registry._gate", gate):
        _content, outcome, _ = await _call_tool(
            "set_device",
            {"device_id": device_id, "changes": {"name": "Pinned membership"}},
            _access_key(device_id, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    approved_args = gate.await_args.kwargs["args"]
    assert isinstance(approved_args[_DEVICE_RULE_FINGERPRINT], str)

    owner = device_env["owner"]
    joined = er.async_get(hass).async_get_or_create(
        "switch",
        "test_integration",
        "off-mode-joined",
        config_entry=owner,
        device_id=device_id,
        suggested_object_id="off_mode_joined",
    )
    hass.states.async_set(joined.entity_id, "off")
    _content, outcome, _ = await async_execute_approved_tool(
        "set_device", approved_args, _access_key(device_id), hass, data
    )
    assert outcome == "denied"
    assert dr.async_get(hass).async_get(device_id).name_by_user is None


async def test_membership_and_rule_changes_are_rechecked_for_approved_execution(
    hass: HomeAssistant, device_env
):
    """A Confirm-rule approval refuses once the device gains an entity or its rule tightens."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device_id, "confirm")
    create = AsyncMock(return_value=({}, "pending_approval", "rule-approval"))
    with patch(
        "custom_components.phoenix_mcp.tools.registry._create_registry_rule_approval",
        create,
    ):
        _content, outcome, _ = await _call_tool(
            "set_device",
            {"device_id": device_id, "changes": {"name": "Pending name"}},
            _access_key(device_id),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    approved_args = create.await_args.kwargs["args"]
    access_key = _access_key(device_id)

    owner = device_env["owner"]
    new_entity = er.async_get(hass).async_get_or_create(
        "binary_sensor",
        "test_integration",
        "joined-during-approval",
        config_entry=owner,
        device_id=device_id,
        suggested_object_id="joined_during_approval",
    )
    hass.states.async_set(new_entity.entity_id, "off")
    _content, outcome, _ = await async_execute_approved_tool(
        "set_device", approved_args, access_key, hass, data
    )
    assert outcome == "denied"
    assert dr.async_get(hass).async_get(device_id).name_by_user is None

    er.async_get(hass).async_remove(new_entity.entity_id)
    await data.rules.async_set(hass, "devices", device_id, "read_only")
    _content, outcome, _ = await async_execute_approved_tool(
        "set_device", approved_args, access_key, hass, data
    )
    assert outcome == "denied"
    assert dr.async_get(hass).async_get(device_id).name_by_user is None


async def test_permission_change_is_rechecked_for_approved_execution(
    hass: HomeAssistant, device_env
):
    device_id = device_env["device_id"]
    data = await _data(hass)
    access_key = _access_key(device_id)
    access_key.permissions.devices[device_id] = PermissionNode(state="RED")
    _content, outcome, _ = await async_execute_approved_tool(
        "set_device", {"device_id": device_id, "name": "Denied"}, access_key, hass, data
    )
    assert outcome == "denied"
    assert dr.async_get(hass).async_get(device_id).name_by_user is None


@pytest.mark.parametrize("level", ["devices", "entities"])
@pytest.mark.parametrize(("mode", "expected"), [
    ("allow", "allowed"), ("confirm", "allowed"), ("read_only", "denied"), ("hide", "denied")])
async def test_an_administrators_restore_passes_confirm_and_no_refusal(
    hass: HomeAssistant, device_env: dict, level, mode, expected
):
    """The restore is the confirmation, whether the guardrail sits on the device or on an entity of it."""
    device_id = device_env["device_id"]
    data = await _data(hass)
    _, outcome, _ = await _call_tool(
        "set_device", {"device_id": device_id, "changes": {"name": "Renamed"}}, _access_key(device_id), hass, data)
    assert outcome == "allowed"
    record = data.versions.list_for("device", device_id)[0]
    [first, *_] = er.async_entries_for_device(er.async_get(hass), device_id)
    await data.rules.async_set(hass, level, device_id if level == "devices" else first.entity_id, mode)
    content, outcome, _ = await async_restore_version(record, "admin", hass, data, side="before")
    assert outcome == expected, content["content"][0]["text"]
    assert (dr.async_get(hass).async_get(device_id).name_by_user == "Renamed") is (expected == "denied")


@pytest.mark.parametrize(("mode", "expected"), [("confirm", "allowed"), ("read_only", "denied"), ("hide", "denied")])
async def test_a_restore_of_a_device_with_no_entity_passes_confirm_and_no_refusal(hass: HomeAssistant, mode, expected):
    owner = MockConfigEntry(domain="test_integration", entry_id="entityless-owner")
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id, identifiers={("test_integration", "entityless-device")})
    data = await _data(hass)
    _, outcome, _ = await _call_tool(
        "set_device", {"device_id": device.id, "changes": {"name": "Renamed"}}, _access_key(device.id), hass, data)
    assert outcome == "allowed"
    record = data.versions.list_for("device", device.id)[0]
    await data.rules.async_set(hass, "devices", device.id, mode)
    content, outcome, _ = await async_restore_version(record, "admin", hass, data, side="before")
    assert outcome == expected, content["content"][0]["text"]


async def test_entityless_guarded_device_fails_closed_only_for_rule_actions(
    hass: HomeAssistant
):
    """A device with a rule and no entity refuses rename and disable, and still takes labels."""
    owner = MockConfigEntry(domain="test_integration", entry_id="entityless-owner")
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id,
        identifiers={("test_integration", "entityless-device")},
    )
    data = await _data(hass)
    await data.rules.async_set(hass, "devices", device.id, "confirm")
    access_key = _access_key(device.id)
    for update in ({"name": "Blocked"}, {"enabled": False}):
        content, outcome, _ = await _call_tool(
            "set_device", {"device_id": device.id, "changes": update}, access_key, hass, data
        )
        assert outcome == "denied"
        assert "unresolved_device" in content["content"][0]["text"]

    label = lr.async_get(hass).async_create("Entityless metadata")
    _content, outcome, _ = await _call_tool(
        "set_device",
        {"device_id": device.id, "changes": {"add_labels": [label.label_id]}},
        access_key,
        hass,
        data,
    )
    assert outcome == "allowed"
