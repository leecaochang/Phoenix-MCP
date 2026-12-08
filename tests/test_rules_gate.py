"""The guardrails gate on service calls: Read-only and Hide refuse, Confirm queues one approval.

The gate (rules_gate.async_apply_rules_to_call) runs against real rules and Home Assistant's real
entity, device and area registries. The call_service cases drive the tool, its pass-through
variant, the native path and the approved replay with a real service registration, so each
asserts that the service did not fire rather than that a mock was not called.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components import persistent_notification
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_capture_events, async_mock_service

from custom_components.phoenix_mcp import rules_gate
from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.approval_targets import bind_targets
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import (
    APPROVAL_TARGETS_KEY, DOMAIN, RULE_APPROVED_EXECUTOR, RULE_CONFIRM_CAP,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.request_authority import (
    AuthorityChangedError, RequestAuthority, _approved_exec_ctx, request_authority,
)
from custom_components.phoenix_mcp.rules_gate import (
    async_apply_rules_to_call, build_rules_service_diff, evaluate_service_call, fire_rule_blocked_event,
)
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools import service as service_tools
from custom_components.phoenix_mcp.tools.native import _build_diff_hass_turn, _tool_intent_action
from custom_components.phoenix_mcp.tools.service import _build_diff_call_service, _execute_call_service


def _access_key(*, pass_through: bool = False, **caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id="tok", name="t", access_key_hash="x", created_at=utcnow(), created_by="admin", persona="power_user",
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}), pass_through=pass_through,
        **caps,
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(spec=RateLimiter), audit=MagicMock(spec=AuditLog), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _register(hass: HomeAssistant, *entity_ids: str) -> None:
    """Registry entries and states: an approval binds registry identities."""
    registry = er.async_get(hass)
    for entity_id in entity_ids:
        domain, object_id = entity_id.split(".", 1)
        registry.async_get_or_create(domain, "demo", object_id, suggested_object_id=object_id)
        hass.states.async_set(entity_id, "off")


def _notifications(hass: HomeAssistant) -> dict:
    """The persistent notifications Core currently shows."""
    return dict(persistent_notification._async_get_or_create_notifications(hass))


async def _apply(hass: HomeAssistant, data: PhoenixData, entities: list[str], key=None, **kw):
    return await async_apply_rules_to_call(
        hass, data, key or _access_key(), domain="light", service="turn_on", service_data={},
        entities=entities, request_id="rid", client_ip=None, **kw,
    )


# --- the gate itself ----------------------------------------------------------


async def test_no_rule_allows_every_entity(hass: HomeAssistant):
    """With no rule anywhere the gate passes the list through unchanged."""
    data = _data(hass)
    outcome = await _apply(hass, data, ["light.a", "light.b"])
    assert (outcome.decision, outcome.entities, outcome.blocked) == ("allow", ["light.a", "light.b"], [])


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_refused_entity_alone_denies(hass: HomeAssistant, mode):
    """Read-only and Hide refuse a write, and a call left with nothing is denied."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.a", mode)
    outcome = await _apply(hass, data, ["light.a"])
    assert outcome.decision == "deny"
    assert outcome.blocked[0][:2] == ("light.a", f"rule:{mode}")


async def test_mixed_entities_split_by_their_rules(hass: HomeAssistant):
    """Each entity is sorted by its own rule: allowed, needing approval, or refused."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    await data.rules.async_set(hass, "entities", "light.no", "read_only")
    verdict = evaluate_service_call(hass, _access_key(), ["light.ok", "light.gate", "light.no"])
    assert verdict.allowed == ["light.ok"]
    assert verdict.confirm == ["light.gate"]
    assert [b[0] for b in verdict.blocked] == ["light.no"]


async def test_an_approval_satisfies_confirm_but_never_a_refusal(hass: HomeAssistant):
    """Under an approved replay Confirm folds into allowed; Read-only stays refused."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    await data.rules.async_set(hass, "entities", "light.no", "read_only")
    outcome = await _apply(hass, data, ["light.gate", "light.no"], confirm_approved=True)
    assert outcome.decision == "allow"
    assert outcome.entities == ["light.gate"]
    assert [b[0] for b in outcome.blocked] == ["light.no"]


async def test_confirm_creates_one_pending_approval_for_the_exact_targets(hass: HomeAssistant):
    """The approval carries the rule capability, the rules executor and the explicit entity list."""
    _register(hass, "light.gate", "light.ok")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")

    outcome = await _apply(hass, data, ["light.gate", "light.ok"])

    assert outcome.decision == "pending"
    approval = outcome.approval
    assert approval.cap_name == RULE_CONFIRM_CAP
    assert approval.tool_name == RULE_APPROVED_EXECUTOR
    assert approval.args["entity_id"] == ["light.gate", "light.ok"]
    assert approval.args["domain"] == "light"
    assert approval.args[APPROVAL_TARGETS_KEY]["entity_ids"] == ["light.gate", "light.ok"]
    assert approval.diff["preview"]["rules"] == {
        "confirm_entities": ["light.gate"], "allowed_entities": ["light.ok"], "blocked": []}
    assert len(data.store.get_pending_approvals()) == 1
    assert _notifications(hass), "the pending approval is announced"


async def test_confirm_on_an_entity_with_no_registry_entry_is_refused(hass: HomeAssistant):
    """An approval binds registry identities, so a Confirm entity with none cannot be approved and is refused."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    outcome = await _apply(hass, data, ["light.unregistered"])
    assert outcome.decision == "deny"
    assert outcome.blocked[0][:2] == ("light.unregistered", "rule:confirm_unbound")
    assert data.store.get_pending_approvals() == []


async def test_confirm_refuses_when_authority_changed_before_queuing(hass: HomeAssistant):
    """A request whose key or runtime changed while it waited queues no approval."""
    _register(hass, "light.gate")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    # The request was admitted for another runtime than the one hass now holds.
    token = request_authority.set(RequestAuthority(hass, _data(hass), "tok", "x"))
    hass.data[DOMAIN] = data
    try:
        with pytest.raises(AuthorityChangedError):
            await _apply(hass, data, ["light.gate"])
    finally:
        request_authority.reset(token)
    assert data.store.get_pending_approvals() == []
    assert _notifications(hass) == {}


async def test_one_approval_keeps_every_entity_specific_value(hass: HomeAssistant):
    """A per-entity plan keeps each entity's own value in the saved args and the diff."""
    _register(hass, "media_player.one", "media_player.two")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "media_player.one", "confirm")
    plan = {"target_levels": [{"entity_id": "media_player.one", "volume_level": 0.45},
                              {"entity_id": "media_player.two", "volume_level": 1.0}], "volume_step": 25}
    mapping = {"media_player.one": {"volume_level": 0.45}, "media_player.two": {"volume_level": 1.0}}
    outcome = await async_apply_rules_to_call(
        hass, data, _access_key(), domain="media_player", service="volume_set", service_data={},
        service_data_by_entity=mapping, entities=["media_player.one", "media_player.two"], request_id="rid",
        client_ip=None, approval_tool_name="HassSetVolumeRelative", approval_args=plan, require_all=True,
    )
    assert outcome.decision == "pending"
    approval = outcome.approval
    assert approval.tool_name == "HassSetVolumeRelative"
    assert {key: value for key, value in approval.args.items() if key != APPROVAL_TARGETS_KEY} == plan
    assert approval.args[APPROVAL_TARGETS_KEY]["entity_ids"] == ["media_player.one", "media_player.two"]
    assert approval.diff["preview"]["service_data_by_entity"] == mapping
    assert approval.diff["preview"]["rules"] == {
        "confirm_entities": ["media_player.one"], "allowed_entities": ["media_player.two"], "blocked": []}


async def test_a_custom_approval_keeps_the_tools_args_and_diff(hass: HomeAssistant):
    """A tool's own args and diff are saved as given, with the rules block added to the preview."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    outcome = await async_apply_rules_to_call(
        hass, data, _access_key(), domain="zigbee", service="set_property",
        service_data={"property": "led_mode", "value": "on"}, entities=["light.gate"], request_id="rid",
        client_ip="1.2.3.4", approval_tool_name="set_zigbee_device_property",
        approval_args={"device_id": "dev", "property": "led_mode"},
        approval_diff=lambda: {"kind": "config_diff", "preview": {"property": "led_mode"}}, require_all=True,
    )
    assert outcome.decision == "pending"
    approval = outcome.approval
    assert approval.tool_name == "set_zigbee_device_property"
    assert approval.args == {"device_id": "dev", "property": "led_mode"}
    assert approval.diff["kind"] == "config_diff"
    assert approval.diff["preview"]["property"] == "led_mode"
    assert approval.diff["preview"]["rules"]["confirm_entities"] == ["light.gate"]


async def test_require_all_denies_a_mix_of_allowed_and_refused(hass: HomeAssistant):
    """An all-or-nothing action with one refused entity is denied and queues nothing."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.no", "read_only")
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    outcome = await _apply(hass, data, ["light.ok", "light.gate", "light.no"], require_all=True)
    assert outcome.decision == "deny"
    assert [item[0] for item in outcome.blocked] == ["light.no"]
    assert data.store.get_pending_approvals() == []


async def test_a_refusal_names_no_entity_the_key_cannot_read_and_the_diff_keeps_it(hass: HomeAssistant):
    """The key reads only lights, so the reason naming a switch reaches it redacted; the
    administrator's approval diff names the switch."""
    hass.states.async_set("switch.pump", "off")
    hass.states.async_set("switch.valve", "off")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "switch.pump", "confirm")
    await data.rules.async_set(hass, "entities", "switch.valve", "read_only")
    verdict = evaluate_service_call(hass, _access_key(), ["switch.pump", "switch.valve"])
    assert verdict.confirm == ["switch.pump"]
    assert "switch.valve" not in verdict.blocked[0][2]
    assert "switch.valve" in verdict.admin_blocked[0][2]
    blocked = build_rules_service_diff("switch", "turn_on", {}, verdict)["preview"]["rules"]["blocked"]
    assert blocked == [{"entity_id": "switch.valve", "rule": "rule:read_only",
                        "reason": verdict.admin_blocked[0][2]}]


async def test_the_diff_lists_what_asks_and_what_runs(hass: HomeAssistant):
    """The service preview of a rules approval names the Confirm entities and every target."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    verdict = evaluate_service_call(hass, _access_key(), ["light.gate", "light.ok"])
    diff = build_rules_service_diff("light", "turn_on", {"brightness_pct": 50}, verdict)
    assert diff["kind"] == "service_preview"
    assert diff["preview"]["rules"]["confirm_entities"] == ["light.gate"]
    assert diff["preview"]["resolved_entity_ids"] == ["light.gate", "light.ok"]


async def test_a_refusal_fires_the_blocked_event_for_automations(hass: HomeAssistant):
    """Each refused entity fires phoenix_mcp_rule_blocked with the key and the rule."""
    events = async_capture_events(hass, f"{DOMAIN}_rule_blocked")
    key = _access_key()
    fire_rule_blocked_event(hass, key, [("lock.front", "rule:read_only", "reason")])
    await hass.async_block_till_done()
    assert [(e.data["entity_id"], e.data["rule_applied"], e.data["access_key_id"]) for e in events] == [
        ("lock.front", "rule:read_only", key.id)]


# --- group look-through -------------------------------------------------------


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_refused_member_refuses_its_group_without_naming_it(hass: HomeAssistant, mode):
    """A group actuates its members, so a Read-only or hidden member refuses the group, which is what is named."""
    hass.states.async_set("light.group", "on", {"entity_id": ["light.a", "light.secret"]})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.secret", mode)
    verdict = evaluate_service_call(hass, _access_key(), ["light.group"])
    assert verdict.allowed == [] and verdict.confirm == []
    assert [entity for entity, _rule, _reason in verdict.blocked] == ["light.group"]
    assert "light.secret" not in json.dumps(verdict.blocked)


async def test_a_confirm_member_makes_its_group_ask(hass: HomeAssistant):
    """A Confirm member puts the whole group behind an approval."""
    hass.states.async_set("light.group", "on", {"entity_id": ["light.a", "light.gate"]})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    verdict = evaluate_service_call(hass, _access_key(), ["light.group"])
    assert (verdict.allowed, verdict.confirm, verdict.blocked) == ([], ["light.group"], [])


async def test_a_group_whose_members_cannot_be_read_is_refused(hass: HomeAssistant):
    """Unreadable membership is a refusal, never a pass."""
    hass.states.async_set("group.broken", "on", {})
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    verdict = evaluate_service_call(hass, _access_key(), ["group.broken"])
    assert [entity for entity, _rule, _reason in verdict.blocked] == ["group.broken"]


async def test_a_read_only_member_refuses_the_group_through_call_service(hass: HomeAssistant):
    """The service on the group never fires when one member is Read-only."""
    _register(hass, "light.a", "light.b")
    hass.states.async_set("light.group", "on", {"entity_id": ["light.a", "light.b"]})
    er.async_get(hass).async_get_or_create("light", "group", "grp", suggested_object_id="group")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.b", "read_only")
    calls = async_mock_service(hass, "light", "turn_on")
    _result, outcome, _ = await _call_tool(
        "call_service", {"domain": "light", "service": "turn_on", "entity_id": "light.group"},
        _access_key(pass_through=True), hass, data, request_id="rid")
    assert outcome == "denied"
    assert calls == []


# --- every execution path of a service call ----------------------------------


@pytest.fixture
async def lamp(hass: HomeAssistant):
    """A light on a device in an area, from an integration, as real registries hold it."""
    entry = MockConfigEntry(domain="demo")
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Den")
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("demo", "lamp")}, name="Lamp")
    devices.async_update_device(device.id, area_id=area.id)
    entity = er.async_get(hass).async_get_or_create(
        "light", "demo", "lamp", config_entry=entry, device_id=device.id, suggested_object_id="lamp")
    hass.states.async_set(entity.entity_id, "off")
    return SimpleNamespace(entity_id=entity.entity_id, keys={
        "entities": entity.entity_id, "devices": device.id, "areas": area.id, "integrations": "demo",
        "domains": "light"})


async def _run_ingress(ingress: str, hass: HomeAssistant, data: PhoenixData, entity_id: str):
    args = {"domain": "light", "service": "turn_on", "entity_id": entity_id}
    if ingress == "approved":
        return await async_execute_approved_tool(
            "call_service", bind_targets(args, [entity_id], hass), _access_key(pass_through=True), hass, data)
    if ingress == "rule_approved":
        return await async_execute_approved_tool(
            RULE_APPROVED_EXECUTOR, bind_targets({**args, "entity_id": [entity_id]}, [entity_id], hass),
            _access_key(pass_through=True), hass, data)
    if ingress == "native":
        return await _tool_intent_action(
            "HassTurnOn", "light", "turn_on", {}, [entity_id], hass, _access_key(pass_through=True))
    key = _access_key(pass_through=ingress == "pass_through")
    return await _call_tool("call_service", args, key, hass, data, request_id="rid")


@pytest.mark.parametrize("ingress", ["service", "pass_through", "native", "approved", "rule_approved"])
@pytest.mark.parametrize("level", ["entities", "devices", "areas", "integrations", "domains"])
@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_read_only_and_hide_refuse_on_every_execution_path(hass: HomeAssistant, lamp, ingress, level, mode):
    """A rule at any level refuses the write on the tool, a pass-through key, the native path and both replays."""
    data = _data(hass)
    await data.rules.async_set(hass, level, lamp.keys[level], mode)
    calls = async_mock_service(hass, "light", "turn_on")
    _result, outcome, _ = await _run_ingress(ingress, hass, data, lamp.entity_id)
    assert outcome in {"denied", "not_found", "invalid_request"}, (outcome, _result)
    assert calls == []
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize("ingress", ["service", "pass_through", "native", "approved"])
async def test_an_allow_rule_below_a_stricter_one_lets_the_call_through(hass: HomeAssistant, lamp, ingress):
    """Allow on the entity exempts it from a Read-only rule on its domain."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "read_only")
    await data.rules.async_set(hass, "entities", lamp.entity_id, "allow")
    calls = async_mock_service(hass, "light", "turn_on")
    _result, outcome, _ = await _run_ingress(ingress, hass, data, lamp.entity_id)
    assert outcome == "allowed", _result
    assert len(calls) == 1


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("approved", [False, True])
async def test_a_registry_id_cannot_bypass_an_entity_rule(hass: HomeAssistant, mode, approved):
    """Naming the target by its registry id reaches the same rule as its entity id."""
    data = _data(hass)
    entry = er.async_get(hass).async_get_or_create("light", "test", "uuid-target", suggested_object_id="target")
    hass.states.async_set(entry.entity_id, "off")
    await data.rules.async_set(hass, "entities", entry.entity_id, mode)
    calls = async_mock_service(hass, "light", "turn_on")
    args = {"domain": "light", "service": "turn_on", "entity_id": entry.id}
    key = _access_key(pass_through=True)
    if approved:
        _, outcome, _ = await async_execute_approved_tool("call_service", args, key, hass, data)
    else:
        _, outcome, _ = await _execute_call_service(args, key, hass, data)
    assert outcome in {"denied", "not_found", "invalid_request"}
    assert not calls
    assert data.store.get_pending_approvals() == []


async def test_a_registry_id_dispatches_one_canonical_target(hass: HomeAssistant):
    """A registry id and its entity id are one target, sent once under its entity id."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    entry = er.async_get(hass).async_get_or_create("light", "test", "uuid-allowed", suggested_object_id="allowed")
    hass.states.async_set(entry.entity_id, "off")
    calls = async_mock_service(hass, "light", "turn_on")
    _, outcome, _ = await _execute_call_service(
        {"domain": "light", "service": "turn_on", "entity_id": [entry.id, entry.entity_id]},
        _access_key(pass_through=True), hass, data,
    )
    assert outcome == "allowed"
    assert [call.data["entity_id"] for call in calls] == [[entry.entity_id]]


async def test_a_mixed_call_reaches_only_the_entities_the_rules_kept(hass: HomeAssistant):
    """The Read-only light of two is left out and the other is turned on."""
    _register(hass, "light.keep", "light.block")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.block", "read_only")
    calls = async_mock_service(hass, "light", "turn_on")
    result, outcome, _ = await _execute_call_service(
        {"domain": "light", "service": "turn_on", "entity_id": ["light.keep", "light.block"]},
        _access_key(), hass, data)
    assert outcome == "allowed", result
    assert [call.data["entity_id"] for call in calls] == [["light.keep"]]


async def test_an_approved_mixed_call_with_a_newly_refused_target_dispatches_nothing(hass: HomeAssistant):
    """An approval binds its exact targets, so one refused since then stops the whole call."""
    _register(hass, "light.keep", "light.block")
    data = _data(hass)
    calls = async_mock_service(hass, "light", "turn_on")
    entities = ["light.keep", "light.block"]
    args = bind_targets({"domain": "light", "service": "turn_on", "entity_id": entities}, entities, hass)
    await data.rules.async_set(hass, "entities", "light.block", "read_only")
    token = _approved_exec_ctx.set(True)
    try:
        result, outcome, _ = await _execute_call_service(args, _access_key(), hass, data)
    finally:
        _approved_exec_ctx.reset(token)
    assert outcome == "denied", result
    assert calls == []


async def test_authority_lost_during_the_gate_stops_dispatch(hass: HomeAssistant):
    """A key or runtime change while the gate ran stops the call before it is sent."""
    _register(hass, "light.keep", "light.block")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.block", "read_only")
    calls = async_mock_service(hass, "light", "turn_on")
    real_gate = rules_gate.async_apply_rules_to_call
    lost: list[bool] = []

    async def gate_then_lose_authority(*args, **kwargs):
        outcome = await real_gate(*args, **kwargs)
        lost.append(True)
        return outcome

    def check():
        if lost:
            raise AuthorityChangedError("key changed")

    with (patch.object(service_tools, "async_apply_rules_to_call", gate_then_lose_authority),
          patch.object(service_tools, "check_request_authority", check),
          pytest.raises(AuthorityChangedError)):
        await _execute_call_service(
            {"domain": "light", "service": "turn_on", "entity_id": ["light.keep", "light.block"]},
            _access_key(), hass, data)
    assert calls == []


# --- Confirm and the capability approval --------------------------------------


async def test_a_capability_approval_satisfies_a_confirm_rule_in_one_step(hass: HomeAssistant):
    """Approving the call runs it; no second approval is queued, and the approved context does not leak."""
    _register(hass, "light.gate")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    calls = async_mock_service(hass, "light", "turn_on")
    key = _access_key(pass_through=True)
    args = {"domain": "light", "service": "turn_on", "entity_id": "light.gate"}

    _result, outcome, _ = await _execute_call_service(args, key, hass, data)
    assert outcome == "pending_approval"
    assert not calls
    pending = data.store.get_pending_approvals()
    assert len(pending) == 1

    _result, outcome, _ = await async_execute_approved_tool("call_service", pending[-1]["args"], key, hass, data)
    assert outcome == "allowed"
    assert len(calls) == 1
    assert len(data.store.get_pending_approvals()) == 1

    _result, outcome, _ = await _execute_call_service(args, key, hass, data)
    assert outcome == "pending_approval"
    assert len(calls) == 1


async def test_a_confirm_capability_and_a_confirm_rule_ask_once(hass: HomeAssistant):
    """When both a Confirm capability and a Confirm rule apply, the tool queues one approval that names the rule."""
    _register(hass, "light.gate")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    calls = async_mock_service(hass, "light", "turn_on")
    key = _access_key(pass_through=True, cap_physical_control="confirm")
    key.permissions = PermissionTree(domains={"light": PermissionNode(state="YELLOW")})
    _result, outcome, _ = await _call_tool(
        "call_service", {"domain": "light", "service": "turn_on", "entity_id": "light.gate"}, key, hass, data,
        request_id="rid")
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert approval["diff"]["preview"]["rules"]["confirm_entities"] == ["light.gate"]
    _result, outcome, _ = await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    assert outcome == "allowed"
    assert len(calls) == 1
    assert len(data.store.get_pending_approvals()) == 1


async def test_the_capability_diff_says_the_approval_covers_a_confirm_rule(hass: HomeAssistant):
    """The record the administrator reviews is the only place the rule's part shows, so it carries it."""
    _register(hass, "lock.front")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "confirm")
    key = _access_key(pass_through=True)

    diff = _build_diff_call_service({"domain": "lock", "service": "unlock", "entity_id": "lock.front"}, key, hass)
    assert diff["preview"]["rules"]["confirm_entities"] == ["lock.front"]
    assert diff["preview"]["rules"]["warnings"]

    # The native turn_on diff is judged per the actuating domain service (lock.lock for turn_on).
    diff = _build_diff_hass_turn("turn_on", ["lock.front"], {}, key, hass)
    assert diff["preview"]["rules"]["confirm_entities"] == ["lock.front"]


async def test_the_capability_diff_has_no_rules_block_without_a_confirm_rule(hass: HomeAssistant):
    """No rules block when no target is on Confirm."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "switch", "confirm")
    _register(hass, "lock.front")
    diff = _build_diff_call_service(
        {"domain": "lock", "service": "unlock", "entity_id": "lock.front"}, _access_key(pass_through=True), hass)
    assert "rules" not in diff["preview"]


@pytest.mark.parametrize(("change", "outcome"), [
    (None, "allowed"), ("read_only", "denied"), ("hide", "denied"), ("allow", "allowed"),
])
async def test_an_approved_replay_rechecks_the_current_rule(hass: HomeAssistant, change, outcome):
    """An entity made Read-only or hidden while its approval waited is refused at replay."""
    _register(hass, "light.gate")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.gate", "confirm")
    calls = async_mock_service(hass, "light", "turn_on")
    key = _access_key()
    _result, pending, _ = await _execute_call_service(
        {"domain": "light", "service": "turn_on", "entity_id": "light.gate"}, key, hass, data)
    assert pending == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    if change is not None:
        await data.rules.async_set(hass, "entities", "light.gate", change)
    _result, result, _ = await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    assert (result if result != "not_found" else "denied") == outcome
    assert len(calls) == (1 if outcome == "allowed" else 0)
