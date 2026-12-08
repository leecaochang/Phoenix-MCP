"""The guardrails on entity and device registry changes: rename, delete, enable, disable, area moves.

Every case runs on Home Assistant's real entity, device and area registries with a real approval
queue, and checks the registry itself afterwards. Read-only and Hide refuse before any approval
is queued; Confirm queues one registry approval whose fingerprint pins the rule it previewed, so
a rule tightened or moved while it waited refuses the replay. An area move is judged under the
entity's current rule only when the move would loosen it.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree, snapshot_preset,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rules_gate import evaluate_registry_action, gated_area_moves
from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.registry import _REGISTRY_RULE_FINGERPRINT, _entity_identity_references


def _access_key(*, cap: str = "allow", state: str = "GREEN") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="registry-test", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_registry_write=cap, permissions=PermissionTree(domains={"light": PermissionNode(state=state)}),
    )


def _device_key(device_id: str, **caps) -> AccessKeyRecord:
    key = _access_key(**caps)
    key.permissions = PermissionTree(
        devices={device_id: PermissionNode(state="GREEN")}, domains={"light": PermissionNode(state="GREEN")},
    )
    return key


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def registry_entity(hass: HomeAssistant) -> tuple[str, str]:
    config_entry = MockConfigEntry(domain="test_integration", entry_id="registry-rules")
    config_entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={("test_integration", "registry-device")},
    )
    entry = er.async_get(hass).async_get_or_create(
        "light", "test_integration", "registry-light", config_entry=config_entry, device_id=device.id,
        suggested_object_id="registry_light",
    )
    hass.states.async_set(entry.entity_id, "off")
    return entry.entity_id, device.id


@pytest.fixture
def areas(hass: HomeAssistant) -> tuple[str, str]:
    registry = ar.async_get(hass)
    return registry.async_create("Vault").id, registry.async_create("Hall").id


def _place(hass: HomeAssistant, entity_id: str, area_id: str) -> None:
    """Give an entity its own area, which Home Assistant allows only with its own name."""
    er.async_get(hass).async_update_entity(entity_id, name="Registry light", area_id=area_id)


async def _approve(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord, approval: dict):
    """Run an approval as the administrator's Approve does: marked in progress, so it is not its own blocker."""
    data.approvals_in_progress.add(approval["id"])
    try:
        return await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    finally:
        data.approvals_in_progress.discard(approval["id"])


def _rule_key(level: str, entity_id: str, device_id: str) -> str:
    return {"entities": entity_id, "devices": device_id, "domains": "light",
            "integrations": "test_integration"}[level]


_IDENTITY_ACTIONS = [
    ("set_entity", lambda entity_id: {"entity_id": entity_id, "changes": {"new_entity_id": "light.renamed"}}),
    ("delete_entity", lambda entity_id: {"entity_id": entity_id}),
    ("set_entity", lambda entity_id: {"entity_id": entity_id, "changes": {"enabled": False}}),
]


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("level", ["entities", "devices", "domains", "integrations"])
@pytest.mark.parametrize(("tool", "args"), _IDENTITY_ACTIONS, ids=["rename", "delete", "disable"])
async def test_read_only_and_hide_refuse_registry_identity_actions_before_any_approval(
    hass: HomeAssistant, registry_entity, level, mode, tool, args,
):
    """A rule at any level refuses rename, delete and disable, and asks no administrator first."""
    entity_id, device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, level, _rule_key(level, entity_id, device_id), mode)

    _content, outcome, _ = await _call_tool(tool, args(entity_id), _access_key(cap="confirm"), hass, data)

    assert outcome in {"denied", "not_found"}
    entry = er.async_get(hass).async_get(entity_id)
    assert entry is not None and entry.disabled_by is None
    assert er.async_get(hass).async_get("light.renamed") is None
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize(("tool", "args"), _IDENTITY_ACTIONS[:2], ids=["rename", "delete"])
async def test_confirm_queues_one_registry_approval_that_pins_the_rule(hass: HomeAssistant, registry_entity, tool, args):
    """A Confirm domain asks once; the approval carries the rule's fingerprint and names where it is set."""
    entity_id, _device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")

    _content, outcome, _ = await _call_tool(tool, args(entity_id), _access_key(), hass, data)

    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert isinstance(approval["args"][_REGISTRY_RULE_FINGERPRINT], str)
    rules = approval["diff"]["preview"]["rules"]
    assert rules["decision"] == "confirm"
    assert (rules["effective_rule"]["level"], rules["effective_rule"]["key"]) == ("domains", "light")
    assert approval["diff"]["preview"]["approval_reason"] == "A guardrail requires approval for this action."
    assert er.async_get(hass).async_get(entity_id) is not None


async def test_a_capability_approval_already_satisfies_a_confirm_rule(hass: HomeAssistant, registry_entity):
    """A Confirm capability and a Confirm rule queue one approval, which carries the rule's fingerprint."""
    entity_id, _device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    key = _access_key(cap="confirm")

    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"new_entity_id": "light.one_approval"}}, key, hass, data)

    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert isinstance(approval["args"][_REGISTRY_RULE_FINGERPRINT], str)
    content, outcome, _ = await _approve(hass, data, key, approval)
    assert outcome == "allowed", (content, approval)
    assert er.async_get(hass).async_get("light.one_approval") is not None
    assert len(data.store.get_pending_approvals()) == 1


@pytest.mark.parametrize(("change", "outcome"), [
    ("unchanged", "allowed"),
    ("read_only", "denied"),
    ("hide", "denied"),
    ("moved", "denied"),
    ("permission", "denied"),
])
async def test_an_approved_rename_is_judged_again_and_does_not_outlive_its_rule(
    hass: HomeAssistant, registry_entity, change, outcome,
):
    """The replay re-reads the key and the rule; a rule tightened, or set at another level, refuses it."""
    entity_id, _device_id = registry_entity
    data = _data(hass)
    key = _access_key()
    await data.rules.async_set(hass, "domains", "light", "confirm")
    await _call_tool("set_entity", {"entity_id": entity_id, "changes": {"new_entity_id": "light.pending"}},
                     key, hass, data)
    [approval] = data.store.get_pending_approvals()
    if change in ("read_only", "hide"):
        await data.rules.async_set(hass, "domains", "light", change)
    elif change == "moved":
        # Still Confirm, but now from the entity's own rule: not the rule the administrator saw.
        await data.rules.async_set(hass, "entities", entity_id, "confirm")
    elif change == "permission":
        key.permissions.domains["light"] = PermissionNode(state="RED")

    content, result, _ = await _approve(hass, data, key, approval)

    assert (result if result != "not_found" else "denied") == outcome, (content, approval)
    assert (er.async_get(hass).async_get("light.pending") is not None) is (outcome == "allowed")


async def test_an_allow_on_the_entity_exempts_it_from_its_devices_read_only(hass: HomeAssistant, registry_entity):
    """The most specific rule wins: Allow on the entity lifts its device's Read-only for that entity."""
    entity_id, device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, "devices", device_id, "read_only")
    await data.rules.async_set(hass, "entities", entity_id, "allow")
    decision = evaluate_registry_action(data, _access_key(), entity_id, action="delete")
    assert decision.decision == "allow"
    assert (decision.effective_rule["level"], decision.effective_rule["rule"]) == ("entities", "allow")


async def test_no_rule_anywhere_allows_without_a_fingerprint(hass: HomeAssistant, registry_entity):
    """With no rule there is nothing to look up and nothing an approval must pin."""
    entity_id, _device_id = registry_entity
    decision = evaluate_registry_action(_data(hass), _access_key(), entity_id, action="rename")
    assert decision.decision == "allow"
    assert decision.profile_fingerprint is None


@pytest.mark.parametrize("mode", ["read_only", "confirm"])
async def test_a_decision_names_no_entity_the_key_cannot_read_and_the_approval_diff_does(hass: HomeAssistant, mode):
    """The key reads lights only, so a reason naming a switch reaches it redacted; the admin text keeps it."""
    hass.states.async_set("switch.pump", "off")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "switch.pump", mode)
    decision = evaluate_registry_action(data, _access_key(), "switch.pump", action="delete")
    assert "switch.pump" not in decision.reason
    assert "switch.pump" in decision.admin_reason


async def test_rename_blockers_cover_identity_keyed_phoenix_configuration(hass: HomeAssistant, registry_entity):
    """Configuration keyed to the old ID blocks a rename; a rule is not among them, as it follows the entity."""
    entity_id, device_id = registry_entity
    data = _data(hass)
    configured = _access_key()
    configured.permissions.entities[entity_id] = PermissionNode(state="GREEN")
    configured.presets.append(snapshot_preset(configured, "Entity preset"))
    data.store.list_access_keys.return_value = [configured]
    data.store.get_entity_hints.return_value = {entity_id: {"hint": "Keep identity"}}
    data.store.set_pending_approvals([
        {"id": "approval-other", "status": "pending", "tool_name": "call_service", "args": {"entity_id": entity_id}},
    ])
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    await data.rules.async_set(hass, "devices", device_id, "confirm")

    references = _entity_identity_references(data, entity_id)
    assert {item["kind"] for item in references} == {
        "access_key_permission", "preset_permission", "global_hint", "pending_approval",
    }
    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"new_entity_id": "light.blocked_by_config"}},
        _access_key(cap="confirm"), hass, data,
    )
    assert outcome == "invalid_request"
    assert {item["kind"] for item in _body(content)["blockers"]} == {item["kind"] for item in references}
    assert len(data.store.get_pending_approvals()) == 1


@pytest.mark.parametrize(("new_entity_id", "message"), [
    ("switch.other_domain", "stay in the light domain"),
    ("not-an-entity-id", "valid entity ID"),
    ("light.occupied", "already occupied"),
])
async def test_invalid_or_occupied_rename_is_rejected_before_approval(
    hass: HomeAssistant, registry_entity, new_entity_id, message,
):
    """A rename that cannot succeed is refused before any approval, with no barrier for the agent."""
    entity_id, _device_id = registry_entity
    er.async_get(hass).async_get_or_create("light", "test_integration", "occupied", suggested_object_id="occupied")
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"new_entity_id": new_entity_id}},
        _access_key(cap="confirm"), hass, data,
    )
    assert outcome == "invalid_request"
    assert message in content["content"][0]["text"]
    assert data.store.get_pending_approvals() == []
    assert isinstance(content, RefusedBeforeWrite)


async def test_a_failure_after_the_registry_write_starts_is_not_typed_as_refused(hass: HomeAssistant, registry_entity):
    """A registry write that raised may have changed something, so it is not reported as nothing written."""
    entity_id, _device_id = registry_entity
    data = _data(hass)
    with patch.object(er.EntityRegistry, "async_update_entity", autospec=True, side_effect=RuntimeError("boom")):  # Core cannot: a registry write that raises on demand
        content, _outcome, _ = await _call_tool(
            "set_entity", {"entity_id": entity_id, "changes": {"name": "Renamed"}}, _access_key(), hass, data,
        )
    assert "Failed to update entity" in content["content"][0]["text"]
    assert not isinstance(content, RefusedBeforeWrite)


@pytest.mark.parametrize(("enabled", "initially_disabled"), [(False, False), (True, True)])
async def test_entity_enable_and_disable_are_gated(hass: HomeAssistant, registry_entity, enabled, initially_disabled):
    """Enable and disable are registry actions a Confirm rule holds for approval."""
    entity_id, _device_id = registry_entity
    registry = er.async_get(hass)
    if initially_disabled:
        registry.async_update_entity(entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")

    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"enabled": enabled}}, _access_key(), hass, data,
    )

    assert outcome == "pending_approval"
    assert (registry.async_get(entity_id).disabled_by is not None) is initially_disabled


async def test_an_enable_that_changes_nothing_has_no_action_to_gate(hass: HomeAssistant, registry_entity):
    """Enabling an enabled entity is no action, so a Confirm rule asks nothing."""
    entity_id, _device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"enabled": True}}, _access_key(), hass, data,
    )
    assert outcome == "allowed"
    assert data.store.get_pending_approvals() == []


# --- area moves -------------------------------------------------------------------


async def test_a_move_out_of_a_confirm_area_is_judged_under_the_current_rule(hass: HomeAssistant, registry_entity, areas):
    """Leaving a Confirm area loosens the rule, so the move asks, and the approval it queues runs it once."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, vault)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")
    key = _access_key()

    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": hall}}, key, hass, data)

    assert outcome == "pending_approval"
    assert er.async_get(hass).async_get(entity_id).area_id == vault
    [approval] = data.store.get_pending_approvals()
    assert approval["args"][_REGISTRY_RULE_FINGERPRINT]
    _content, outcome, _ = await _approve(hass, data, key, approval)
    assert outcome == "allowed"
    assert er.async_get(hass).async_get(entity_id).area_id == hall


async def test_clearing_an_entity_area_is_a_move_out_of_it(hass: HomeAssistant, registry_entity, areas):
    """Removing the area loosens a Confirm area's rule as much as a move to another room."""
    entity_id, _device_id = registry_entity
    vault, _hall = areas
    _place(hass, entity_id, vault)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": None}}, _access_key(), hass, data,
    )
    assert outcome == "pending_approval"
    assert er.async_get(hass).async_get(entity_id).area_id == vault


@pytest.mark.parametrize("mode", ["confirm", "read_only"])
async def test_a_move_into_a_stricter_area_only_tightens_and_is_free(hass: HomeAssistant, registry_entity, areas, mode):
    """Moving into a Confirm or Read-only area tightens the rule, so nothing asks or refuses."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, hall)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, mode)
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": vault}}, _access_key(), hass, data,
    )
    assert outcome == "allowed"
    assert er.async_get(hass).async_get(entity_id).area_id == vault
    assert data.store.get_pending_approvals() == []


async def test_a_move_into_an_area_that_lifts_a_confirm_domain_needs_approval(hass: HomeAssistant, registry_entity, areas):
    """An Allow area outranks a Confirm domain, so entering it loosens the rule and is judged as Confirm."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, hall)
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    await data.rules.async_set(hass, "areas", vault, "allow")
    key = _access_key()

    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": vault}}, key, hass, data)

    assert outcome == "pending_approval"
    assert er.async_get(hass).async_get(entity_id).area_id == hall


async def test_a_move_that_an_entity_rule_overrides_is_not_gated(hass: HomeAssistant, registry_entity, areas):
    """An entity's own rule outranks any area, so moving it loosens nothing."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, vault)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")
    await data.rules.async_set(hass, "entities", entity_id, "allow")
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": hall}}, _access_key(), hass, data,
    )
    assert outcome == "allowed"
    assert er.async_get(hass).async_get(entity_id).area_id == hall


async def test_a_room_change_without_area_rules_ignores_the_rules(hass: HomeAssistant, registry_entity, areas):
    """A Confirm domain says nothing about which room an entity is in."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, vault)
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": hall}}, _access_key(), hass, data,
    )
    assert outcome == "allowed"


async def test_gated_area_moves_lists_only_the_moves_that_loosen(hass: HomeAssistant, areas):
    """Each entity's move is compared under its rule now and in the new area."""
    vault, hall = areas
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "read_only")
    await data.rules.async_set(hass, "areas", hall, "confirm")
    for name, area in (("leaving", vault), ("entering", hall)):
        er.async_get(hass).async_get_or_create("light", "demo", name, suggested_object_id=name)
        er.async_get(hass).async_update_entity(f"light.{name}", name=name, area_id=area)
    assert gated_area_moves(data, {"light.leaving": hall, "light.entering": vault}) == ["light.leaving"]


async def test_the_strictest_action_in_one_edit_decides(hass: HomeAssistant, registry_entity, areas):
    """A disable and a move out of a Confirm area in one edit ask once, under the area's rule."""
    entity_id, _device_id = registry_entity
    vault, hall = areas
    _place(hass, entity_id, vault)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")
    _content, outcome, _ = await _call_tool(
        "set_entity", {"entity_id": entity_id, "changes": {"area_id": hall, "enabled": False}}, _access_key(), hass, data,
    )
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    rules = approval["diff"]["preview"]["rules"]
    assert rules["decision"] == "confirm"
    assert (rules["effective_rule"]["level"], rules["effective_rule"]["key"]) == ("areas", vault)
    assert er.async_get(hass).async_get(entity_id).area_id == vault


# --- devices ----------------------------------------------------------------------


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("level", ["devices", "entities"])
@pytest.mark.parametrize(("tool", "args"), [
    ("set_device", lambda device_id: {"device_id": device_id, "changes": {"name": "Renamed"}}),
    ("remove_device", lambda device_id: {"device_id": device_id}),
], ids=["edit", "remove"])
async def test_read_only_and_hide_refuse_device_edits_and_removal(
    hass: HomeAssistant, registry_entity, level, mode, tool, args,
):
    """A rule on the device, or on any entity it holds, refuses an edit or removal of the whole device."""
    entity_id, device_id = registry_entity
    data = _data(hass)
    await data.rules.async_set(hass, level, device_id if level == "devices" else entity_id, mode)

    _content, outcome, _ = await _call_tool(tool, args(device_id), _device_key(device_id), hass, data)

    assert outcome in {"denied", "not_found"}, _content
    device = dr.async_get(hass).async_get(device_id)
    assert device is not None and device.name_by_user is None
    assert data.store.get_pending_approvals() == []


async def test_a_confirm_area_routes_a_device_move_to_an_approval(hass: HomeAssistant, registry_entity, areas):
    """Moving a device out of a Confirm area asks, and the approval moves it once approved."""
    _entity_id, device_id = registry_entity
    vault, hall = areas
    devices = dr.async_get(hass)
    devices.async_update_device(device_id, area_id=vault)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")
    key = _device_key(device_id)

    _content, outcome, _ = await _call_tool("set_device", {"device_id": device_id, "area_id": hall}, key, hass, data)

    assert outcome == "pending_approval"
    assert devices.async_get(device_id).area_id == vault
    [approval] = data.store.get_pending_approvals()
    _content, outcome, _ = await _approve(hass, data, key, approval)
    assert outcome == "allowed"
    assert devices.async_get(device_id).area_id == hall


async def test_a_device_move_gates_only_the_entities_that_leave(hass: HomeAssistant, registry_entity, areas):
    """An entity with an area of its own stays put, so the device's old area does not judge the move."""
    entity_id, device_id = registry_entity
    vault, hall = areas
    devices = dr.async_get(hass)
    devices.async_update_device(device_id, area_id=vault)
    _place(hass, entity_id, hall)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", vault, "confirm")

    _content, outcome, _ = await _call_tool(
        "set_device", {"device_id": device_id, "area_id": hall}, _device_key(device_id), hass, data,
    )

    assert outcome == "allowed"
    assert devices.async_get(device_id).area_id == hall


@pytest.mark.parametrize(("mode", "outcome"), [(None, "allowed"), ("read_only", "denied"), ("confirm", "denied")])
async def test_a_device_with_no_entity_answers_to_its_own_rule(hass: HomeAssistant, mode, outcome):
    """With no entity to judge, the device's own rule decides, and anything but Allow refuses."""
    entry = MockConfigEntry(domain="test_integration", entry_id="bare-device")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "bare")}, name="Bare",
    )
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    if mode is not None:
        await data.rules.async_set(hass, "devices", device.id, mode)

    _content, result, _ = await _call_tool(
        "set_device", {"device_id": device.id, "changes": {"name": "Renamed"}}, _device_key(device.id), hass, data,
    )

    assert result == outcome, _content
    assert (dr.async_get(hass).async_get(device.id).name_by_user == "Renamed") is (outcome == "allowed")
    assert data.store.get_pending_approvals() == []


# --- what a device rule reaches -------------------------------------------------------


async def test_one_device_rule_governs_every_entity_the_device_owns(hass: HomeAssistant):
    """A rule set once on a device covers each of its entities, and no entity of another device."""
    entry = MockConfigEntry(domain="demo")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("demo", "front")})
    registry = er.async_get(hass)
    owned = [registry.async_get_or_create(domain, "demo", f"uid_{domain}", device_id=device.id,
                                          suggested_object_id="front").entity_id
             for domain in ("lock", "sensor", "binary_sensor")]
    other = registry.async_get_or_create("light", "demo", "uid_elsewhere", suggested_object_id="hall").entity_id
    data = _data(hass)
    await data.rules.async_set(hass, "devices", device.id, "read_only")
    for entity_id in owned:
        assert evaluate_registry_action(data, _access_key(), entity_id, action="delete").decision == "deny", entity_id
    assert evaluate_registry_action(data, _access_key(), other, action="delete").decision == "allow"


async def test_a_child_devices_entity_takes_its_parents_area_rule(hass: HomeAssistant):
    """A sub-device with no area of its own sits in its parent's area, and that area's rule reaches its entities."""
    config_entry = MockConfigEntry(domain="test_integration", entry_id="rules-child")
    config_entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Rules child area")
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id, identifiers={(config_entry.domain, "rules-parent")})
    registry.async_update_device(parent.id, area_id=area.id)
    child = registry.async_get_or_create_child(
        config_entry_id=config_entry.entry_id, identifiers={(config_entry.domain, "rules-child")},
        parent_device_id=parent.id,
    )
    entity = er.async_get(hass).async_get_or_create(
        "switch", config_entry.domain, "rules-child-switch", config_entry=config_entry, device_id=child.id)
    data = _data(hass)
    await data.rules.async_set(hass, "areas", area.id, "confirm")
    decision = evaluate_registry_action(data, _access_key(), entity.entity_id, action="rename")
    assert decision.decision == "confirm"
    assert (decision.effective_rule["level"], decision.effective_rule["key"]) == ("areas", area.id)
