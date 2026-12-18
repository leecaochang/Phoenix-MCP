"""The global rules gate on every write: Confirm queues an approval, Read-only and Hide refuse.

Access keys decide who may touch what; the global rules hold every key to the owner's limits.
Hide and Read-only already reach reads and writes through ``policy_engine.resolve``; this gate
refuses them again for what reaches past the resolved targets (group members, every entity of a
device) and turns Confirm into an approval. Targets are flattened and authorized before it runs.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import logging
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from .approval_targets import bind_targets, bound_preview, targets_bound
from .approvals import (
    async_create_pending_approval, create_approval_notification, fire_approval_requested_event,
)
from .catalog_text import diff_summary_fields, review_fields, review_text
from .const import (
    APPROVAL_TARGETS_KEY, DOMAIN, RULE_ALLOW, RULE_APPROVED_EXECUTOR, RULE_CONFIRM, RULE_CONFIRM_CAP,
    RULE_HIDE, RULE_READ_ONLY, RULE_STRICTNESS, SCRIPT_ENTITY_SERVICES,
)
from .household_authority import household_admin_access
from .policy_engine import (
    assist_expose_check, ConfigEntryRegistryContext, devices_only_rules_refuse, entities_only_rules_refuse,
    group_member_ids,
)
from .redaction import redact_inaccessible_entity_ids_in_text
from .request_authority import check_request_authority, dispatch_progress
from .rules import EffectiveRule, GlobalRules, rules_of
from .service_targets import todo_removal_review
from . import web_addresses
from .stored_steps import (
    StepReach, async_config_reach, async_items_reach, runs_steps, script_entity, starts_steps,
)

if TYPE_CHECKING:
    from .access_key_store import AccessKeyRecord
    from .approvals import PendingApproval
    from .data import PhoenixData

# Executors whose saved arguments name targets an approval binds to their registry identities.
_BOUND_EXECUTORS = frozenset({RULE_APPROVED_EXECUTOR, "HassSetVolumeRelative", "set_todo_item"})

_LOGGER = logging.getLogger(__name__)

DENIED_MESSAGE = "The owner's guardrails do not allow this. No action was dispatched."


def _rules(hass: HomeAssistant) -> GlobalRules:
    return rules_of(hass) or GlobalRules()


def _refusal(entity_id: str, rule: EffectiveRule) -> tuple[str, str, str]:
    """(entity, rule, reason) for an entity its rule refuses."""
    if rule.mode == RULE_HIDE:
        return entity_id, f"rule:{RULE_HIDE}", f"{entity_id} is not available."
    return entity_id, f"rule:{RULE_READ_ONLY}", f"{entity_id} is read-only: the owner's guardrails allow no changes to it."


@dataclass
class RuleVerdict:
    """Per-entity outcome for one flattened write.

    ``allowed`` may proceed; ``confirm`` needs an administrator's approval; ``blocked`` holds
    (entity, rule, reason) for refusals. Text names only entities the key can read;
    ``admin_blocked`` and ``admin_warnings`` keep it whole for an approval diff.
    """

    allowed: list[str] = field(default_factory=list)
    confirm: list[str] = field(default_factory=list)
    blocked: list[tuple[str, str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    admin_blocked: list[tuple[str, str, str]] = field(default_factory=list)
    admin_warnings: list[str] = field(default_factory=list)


def evaluate_service_entities(
    hass: HomeAssistant, access_key: AccessKeyRecord, entities: list[str], *, confirm_approved: bool = False,
) -> RuleVerdict:
    """Sort flattened entities by their rules. An approval satisfies Confirm, never a refusal."""
    rules = _rules(hass)
    verdict = RuleVerdict()
    for entity_id in entities:
        rule = rules.effective(hass, entity_id)
        if rule.mode in (RULE_HIDE, RULE_READ_ONLY):
            verdict.blocked.append(_refusal(entity_id, rule))
        elif rule.mode == RULE_CONFIRM and not confirm_approved:
            verdict.confirm.append(entity_id)
        else:
            verdict.allowed.append(entity_id)
    verdict.admin_blocked = list(verdict.blocked)
    verdict.blocked = [
        (entity_id, name, redact_inaccessible_entity_ids_in_text(reason, access_key, hass))
        for entity_id, name, reason in verdict.blocked
    ]
    return verdict


def evaluate_service_call(
    hass: HomeAssistant, access_key: AccessKeyRecord, entities: list[str], *, confirm_approved: bool = False,
) -> RuleVerdict:
    """Evaluate a write, looking through group helpers to the members it actuates.

    A refused or Confirm member governs the group. The verdict names the group, never the
    member, which the key may not be able to see.
    """
    verdict = evaluate_service_entities(hass, access_key, entities, confirm_approved=confirm_approved)
    for group in [*verdict.allowed, *verdict.confirm]:
        members = group_member_ids(group, hass)
        if members == frozenset():
            continue
        member_verdict = None if members is None else evaluate_service_entities(
            hass, access_key, sorted(members), confirm_approved=confirm_approved)
        if member_verdict is None or member_verdict.blocked:
            reason = (f"A member of {group} is read-only or hidden by the owner's guardrails." if member_verdict is not None
                      else f"The members of {group} cannot be read, so it is refused.")
            name = member_verdict.blocked[0][1] if member_verdict is not None else f"rule:{RULE_READ_ONLY}"
            verdict.allowed = [entity_id for entity_id in verdict.allowed if entity_id != group]
            verdict.confirm = [entity_id for entity_id in verdict.confirm if entity_id != group]
            verdict.blocked.append((group, name, reason))
            verdict.admin_blocked.append((group, name, reason))
        elif member_verdict.confirm and group in verdict.allowed:
            verdict.allowed.remove(group)
            verdict.confirm.append(group)
    return verdict


def _guardrails_active(rules: GlobalRules) -> bool:
    """Whether any guardrail could hold a call back: a Hide, Read-only or Confirm rule, or an unreadable file."""
    return rules.unreadable is not None or rules.restricts() or rules.has_rules(RULE_CONFIRM)


DYNAMIC_CALL_REVIEW = "a call whose target is decided when it runs"
UNREAD_STEPS_REVIEW = "steps Phoenix MCP cannot read"


async def authored_guardrails(
    hass: HomeAssistant, access_key: AccessKeyRecord, items: Iterable[tuple[str | None, Any]],
    current: Iterable[tuple[str | None, Any]] = (),
) -> tuple[str | None, list[str]]:
    """(refusal, what needs a person's review) for the steps a saved configuration adds.

    A saved script or automation runs as Home Assistant, past every check a call_service makes, so what
    its steps reach is judged when it is written, through any script, automation or scene they start: a
    hidden or Read-only entity refuses the save, and one on Confirm sends it to a person. So does a call
    whose target is decided while it runs, or a step that cannot be read, whether or not any guardrail
    exists. What ``current`` already reaches gives no new reach. Each item is its domain (automation,
    script, or None for any other configuration) and the configuration.
    """
    after = await async_config_reach(hass, items)
    before = await async_config_reach(hass, current)
    held: list[str] = []
    if added := sorted(after.entities.keys() - before.entities.keys()):
        verdict = evaluate_service_call(hass, access_key, added)
        if verdict.blocked:
            fire_rule_blocked_event(hass, access_key, verdict.blocked)
            reasons = " ".join(dict.fromkeys(reason for _entity, _rule, reason in verdict.blocked))
            return f"This change calls entities the owner's guardrails do not allow. {reasons}", []
        held.extend(verdict.confirm)
    if after.run_time - before.run_time:
        held.append(DYNAMIC_CALL_REVIEW)
    if after.unread - before.unread:
        held.append(UNREAD_STEPS_REVIEW)
    return None, held


def item_guardrail(hass: HomeAssistant, access_key: AccessKeyRecord, entity_id: str | None) -> tuple[str | None, list[str]]:
    """(refusal, entities on Confirm) for changing the stored configuration of a script, automation or scene.

    The item's own guardrail governs its configuration as it governs running it: Hide and Read-only refuse
    the change, Confirm sends it to a person. An item with no entity yet, such as one being created, has none.
    """
    if entity_id is None:
        return None, []
    verdict = evaluate_service_entities(hass, access_key, [entity_id])
    if verdict.blocked:
        fire_rule_blocked_event(hass, access_key, verdict.blocked)
        return f"The owner's guardrails do not allow changes to this item. {verdict.blocked[0][2]}", []
    return None, list(verdict.confirm)


@dataclass
class StoredBody:
    """What the stored scripts, automations, scenes and helpers a call starts reach, by the target that starts them.

    ``helpers`` holds the targets that start nothing but helpers (a template light, a generic thermostat),
    each of which is a device of its own to the caller: one refused leaves the rest of the call to run.
    """

    by_target: dict[str, StepReach] = field(default_factory=dict)
    helpers: frozenset[str] = frozenset()

    @property
    def entities(self) -> list[str]:
        """Every entity the started steps reach."""
        return list(dict.fromkeys(entity_id for reach in self.by_target.values() for entity_id in reach.entities))

    @property
    def item_entities(self) -> list[str]:
        """Every entity reached through a script, automation or scene, whose call runs whole or not at all."""
        return list(dict.fromkeys(entity_id for target, reach in self.by_target.items() if target not in self.helpers
                                  for entity_id in reach.entities))


async def stored_body(hass: HomeAssistant, domain: str, service: str, targets: list[str]) -> StoredBody:
    """What the stored script, automation or scene each target of a call runs reaches, as it runs now.

    The guardrails judge it beside the target, whichever service or intent starts it and whatever the rules
    were when it was saved. So is a helper entity that drives other devices. A group starts the ones among
    its members. Nothing is read while no guardrail exists.
    """
    if not _guardrails_active(_rules(hass)):
        return StoredBody()
    started: dict[str, list[str]] = {}
    for target in targets:
        if items := [item for item in (target, *sorted(group_member_ids(target, hass) or ()))
                     if starts_steps(hass, domain, service, item)]:
            started[target] = items
    if domain == "script" and service not in SCRIPT_ENTITY_SERVICES and service != "reload":
        named = script_entity(hass, service)
        started = {target: [named] for target in targets or [named]}
    registry = er.async_get(hass)
    body = StoredBody(helpers=frozenset(
        target for target, items in started.items() if not any(runs_steps(domain, service, item) for item in items)))
    for target, items in started.items():
        reach = await async_items_reach(hass, items)
        # A step naming an entity that is gone acts on nothing, and no approval could bind it.
        reach.entities = {entity_id: None for entity_id in reach.entities
                          if registry.async_get(entity_id) is not None or hass.states.get(entity_id) is not None}
        body.by_target[target] = reach
    return body


def judge_stored_body(
    hass: HomeAssistant, access_key: AccessKeyRecord, verdict: RuleVerdict, body: StoredBody, *,
    confirm_approved: bool = False,
) -> None:
    """Hold each target that starts stored steps to what they reach, as a group is held to its members.

    The verdict names the target, never the entity, which the key may not be able to see. Steps that cannot
    be read need a person, since no guardrail can judge them.
    """
    for target, reach in body.by_target.items():
        if target not in verdict.allowed and target not in verdict.confirm:
            continue
        steps = evaluate_service_call(hass, access_key, list(reach.entities), confirm_approved=confirm_approved)
        if steps.blocked:
            verdict.allowed = [entity_id for entity_id in verdict.allowed if entity_id != target]
            verdict.confirm = [entity_id for entity_id in verdict.confirm if entity_id != target]
            refused = (target, steps.blocked[0][1],
                       f"{target} controls an entity that is read-only or hidden by the owner's guardrails."
                       if target in body.helpers else
                       f"The steps of {target} reach an entity that is read-only or hidden by the owner's guardrails.")
            verdict.blocked.append(refused)
            verdict.admin_blocked.append(refused)
        elif (steps.confirm or (reach.unread and not confirm_approved)) and target in verdict.allowed:
            verdict.allowed.remove(target)
            verdict.confirm.append(target)


def entity_rule(hass: HomeAssistant, entity_id: str) -> str:
    """The rule an entity is held to: allow, confirm, read_only or hide. For display."""
    return _rules(hass).effective(hass, entity_id).mode


def confirm_preview(data: PhoenixData, access_key: AccessKeyRecord, entities: list[str]) -> list[str]:
    """The entities a Confirm rule would hold, for a capability-approval diff whose approval covers them."""
    if data.hass is None or not entities:
        return []
    return list(evaluate_service_call(data.hass, access_key, list(entities)).confirm)


def gated_area_moves(data: PhoenixData, moves: Mapping[str, str | None]) -> list[str]:
    """The entities whose rule an area change would loosen, which the move is then judged as.

    ``moves`` maps each affected entity to its effective area after the change. The move is
    judged under the entity's current, stricter rule; a move that tightens or keeps it is free.
    """
    hass = data.hass
    if hass is None:
        return sorted(moves)
    rules = _rules(hass)
    loosening = []
    for entity_id, after in moves.items():
        before = rules.effective(hass, entity_id)
        moved = rules.effective(hass, entity_id, area_id=after)
        if RULE_STRICTNESS[moved.mode] < RULE_STRICTNESS[before.mode]:
            loosening.append(entity_id)
    return sorted(loosening)


def unresolved_context_refused(
    data: PhoenixData, device_id: str | None = None, integration: str | None = None,
) -> bool:
    """Whether a write with no registry entity to judge is refused by the rules.

    It is judged by the device's own rule, or the integration's, and any rule but Allow
    refuses, since no entity carries a Confirm through to an approval.
    """
    hass = data.hass
    if hass is None:
        return True
    rules = _rules(hass)
    if rules.unreadable is not None:
        return True
    if device_id is not None:
        return rules.effective_for_device(hass, device_id).mode != RULE_ALLOW
    if integration is not None:
        return (rules.own_rule("integrations", integration) or RULE_ALLOW) != RULE_ALLOW
    return False


def integration_rule(data: PhoenixData, integration: str) -> str:
    """The guardrail set on an integration, for a write whose target is in no registry yet; hide when none can be read."""
    if data.hass is None:
        return RULE_HIDE
    rules = _rules(data.hass)
    return RULE_HIDE if rules.unreadable is not None else rules.own_rule("integrations", integration) or RULE_ALLOW


@dataclass
class RegistryDecision:
    """The rules' verdict for one registry action on one entity."""

    decision: str  # "allow" | "confirm" | "deny"
    rule: str
    reason: str
    warnings: list[str] = field(default_factory=list)
    effective_rule: dict[str, Any] | None = None
    profile_fingerprint: str | None = None
    raw_reason: str | None = None

    @property
    def admin_rule(self) -> dict[str, Any] | None:
        """``effective_rule`` for an approval diff; rules carry no text that needs redacting."""
        return self.effective_rule

    @property
    def admin_reason(self) -> str:
        """The reason an approval diff shows: every entity named, with its catalog key where it has one."""
        return self.reason if self.raw_reason is None else self.raw_reason

    @property
    def admin_warnings(self) -> list[str]:
        """``warnings`` for an approval diff."""
        return list(self.warnings)


def evaluate_registry_action(
    data: PhoenixData, access_key: AccessKeyRecord, entity_id: str, *, action: str,
    registry_domain: str = "entity_registry",
) -> RegistryDecision:
    """Judge a registry action (rename, delete, enable, disable, area move) on one entity.

    The fingerprint covers the rule and where it is set, so an approval satisfies only the
    rule it previewed. Reasons name only entities the key can read.
    """
    rules = data.rules
    if not rules.has_rules():
        # No rule anywhere: nothing to look up, and nothing a fingerprint must pin.
        return RegistryDecision(decision="allow", rule=f"rule:{RULE_ALLOW}", reason=f"{registry_domain} {action} is allowed.",
                                effective_rule={"action": f"{registry_domain}.{action}", "rule": RULE_ALLOW,
                                                "level": None, "key": None, "fingerprint": None},
                                raw_reason=review_text("guardrail.allowed"))
    hass = data.hass
    if hass is None:
        raise RuntimeError("guardrails cannot be judged without Home Assistant")
    rule = rules.effective(hass, entity_id)
    fingerprint = hashlib.sha256(json.dumps(
        {"entity": entity_id, "mode": rule.mode, "level": rule.level, "key": rule.key}, sort_keys=True,
    ).encode()).hexdigest()
    effective = {"action": f"{registry_domain}.{action}", "rule": rule.mode, "level": rule.level,
                 "key": rule.key, "fingerprint": fingerprint[:16]}
    if rule.mode in (RULE_HIDE, RULE_READ_ONLY):
        _entity, name, reason = _refusal(entity_id, rule)
        return RegistryDecision(
            decision="deny", rule=name, reason=redact_inaccessible_entity_ids_in_text(reason, access_key, hass),
            effective_rule=effective, profile_fingerprint=fingerprint, raw_reason=reason)
    if rule.mode == RULE_CONFIRM:
        reason = f"{registry_domain} {action} on {entity_id} needs approval under the owner's guardrails."
        return RegistryDecision(
            decision="confirm", rule=f"rule:{RULE_CONFIRM}",
            reason=redact_inaccessible_entity_ids_in_text(reason, access_key, hass),
            effective_rule=effective, profile_fingerprint=fingerprint,
            raw_reason=review_text("guardrail.confirm.entity", entity=entity_id))
    return RegistryDecision(decision="allow", rule=f"rule:{RULE_ALLOW}", reason=f"{registry_domain} {action} is allowed.",
                            effective_rule=effective, profile_fingerprint=fingerprint,
                            raw_reason=review_text("guardrail.allowed"))


def build_rules_service_diff(
    domain: str, service: str, service_data: dict[str, Any], verdict: RuleVerdict,
    service_data_by_entity: dict[str, dict[str, Any]] | None = None, todo_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The service_preview diff of an approval a Confirm rule asked for."""
    preview: dict[str, Any] = {
        "domain": domain,
        "service": service,
        "resolved_entity_ids": list(verdict.confirm + verdict.allowed),
        "service_data": dict(service_data),
        "rules": {
            "confirm_entities": list(verdict.confirm),
            "allowed_entities": list(verdict.allowed),
            "blocked": [{"entity_id": e, "rule": r, "reason": reason} for e, r, reason in verdict.admin_blocked],
        },
    }
    if service_data_by_entity is not None:
        preview["service_data_by_entity"] = {
            entity_id: dict(service_data_by_entity[entity_id]) for entity_id in verdict.confirm + verdict.allowed
        }
    preview.update(todo_review or {})
    return {
        "kind": "service_preview",
        **diff_summary_fields("rules_service", domain=domain, service=service),
        "target": {"type": "service", "id": f"{domain}.{service}", "label": f"{domain}.{service}"},
        "preview": preview,
    }


def web_address_review(hosts: Iterable[str]) -> dict[str, object]:
    """The preview fields telling a reviewer which outside hosts sent a call to them."""
    return review_fields(approval_reason=review_text("webAddress.outside", hosts=list(hosts)))


@dataclass
class GateOutcome:
    """Result of applying the rules to one write."""

    decision: str  # "allow" | "deny" | "pending"
    entities: list[str] = field(default_factory=list)
    approval: PendingApproval | None = None
    blocked: list[tuple[str, str, str]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


async def async_apply_rules_to_call(
    hass: HomeAssistant,
    data: PhoenixData,
    access_key: AccessKeyRecord,
    *,
    domain: str,
    service: str,
    service_data: dict[str, Any],
    entities: list[str],
    request_id: str,
    client_ip: str | None,
    confirm_approved: bool = False,
    approval_tool_name: str = RULE_APPROVED_EXECUTOR,
    approval_args: dict[str, Any] | None = None,
    approval_diff: dict[str, Any] | Callable[[], Any] | None = None,
    require_all: bool = False,
    service_data_by_entity: dict[str, dict[str, Any]] | None = None,
    body: StoredBody | None = None,
    outside_hosts: Iterable[str] | None = None,
) -> GateOutcome:
    """Apply the rules to an already-flattened, Phoenix-permitted entity list.

    A script, automation or scene among the targets is judged with what its stored steps reach; a
    caller that has read them passes ``body``. allow: proceed with ``outcome.entities``, a subset of
    the input. deny: nothing may run. pending: an approval was created. ``require_all`` makes it
    all-or-nothing, and ``approval_diff`` may be a zero-argument builder, read only when an approval
    is created. A call whose data holds a web address outside the home waits for a person whatever the
    guardrails say; a caller whose data is partly Home Assistant's own names the agent's ``outside_hosts``.
    """
    if body is None:
        body = await stored_body(hass, domain, service, entities)
    verdict = evaluate_service_call(hass, access_key, entities, confirm_approved=confirm_approved)
    judge_stored_body(hass, access_key, verdict, body, confirm_approved=confirm_approved)
    if require_all and verdict.blocked:
        return GateOutcome(decision="deny", blocked=verdict.blocked)
    if outside_hosts is None:
        outside_hosts = web_addresses.outside_hosts(service_data, web_addresses.home_hosts(hass))
    hosts = [] if confirm_approved else sorted(outside_hosts)
    if hosts:
        verdict.confirm, verdict.allowed = [*verdict.confirm, *verdict.allowed], []
    if verdict.confirm:
        rules_diff = build_rules_service_diff(
            domain, service, service_data, verdict, service_data_by_entity=service_data_by_entity,
            todo_review=todo_removal_review(hass, domain, service, service_data, verdict.confirm + verdict.allowed))
        supplied: Any = approval_diff() if callable(approval_diff) else approval_diff
        if inspect.isawaitable(supplied):
            supplied = await supplied
        if supplied is None:
            diff = rules_diff
        else:
            diff = dict(supplied)
            diff["preview"] = {**(diff.get("preview") or {}), "rules": rules_diff["preview"]["rules"]}
        if hosts:
            diff = {**diff, "preview": {**(diff.get("preview") or {}), **web_address_review(hosts)}}
        targets = verdict.confirm + verdict.allowed
        # The approval also binds what the started steps reach, as the executor judges both.
        started = {target: reach for target, reach in body.by_target.items() if target in targets}
        bound = list(dict.fromkeys([*targets, *StoredBody(started).entities]))
        saved_args = dict(approval_args) if approval_args is not None else {
            "domain": domain, "service": service, "service_data": dict(service_data), "entity_id": list(targets)}
        if approval_tool_name in _BOUND_EXECUTORS:
            if APPROVAL_TARGETS_KEY not in saved_args:
                saved_args = bind_targets(saved_args, bound, hass)
                if not targets_bound(saved_args):
                    registry = er.async_get(hass)
                    unbound = [(entity_id, "rule:confirm_unbound",
                                "Needs approval, but has no registry entry an approval can be bound to.")
                               for entity_id in bound if registry.async_get(entity_id) is None]
                    return GateOutcome(decision="deny", blocked=[*verdict.blocked, *unbound])
            diff = bound_preview(diff, saved_args)
        approval = await async_create_rule_approval(
            hass, data, access_key, args=saved_args, diff=diff, request_id=request_id, client_ip=client_ip,
            tool_name=approval_tool_name)
        return GateOutcome(decision="pending", approval=approval, blocked=verdict.blocked)
    if not verdict.allowed:
        return GateOutcome(decision="deny", blocked=verdict.blocked)
    return GateOutcome(decision="allow", entities=verdict.allowed, blocked=verdict.blocked)


async def async_create_rule_approval(
    hass: HomeAssistant, data: PhoenixData, access_key: AccessKeyRecord, *, args: dict[str, Any],
    diff: dict[str, Any], request_id: str, client_ip: str | None, tool_name: str = RULE_APPROVED_EXECUTOR,
) -> PendingApproval:
    """Queue the approval a Confirm rule asked for; its executor re-runs the exact saved action."""
    async with data.store.async_lock:
        # A request whose key, runtime or policy changed while it waited queues nothing.
        check_request_authority()
        approval = await async_create_pending_approval(
            data.store, access_key_id=access_key.id, access_key_name=access_key.name, tool_name=tool_name,
            cap_name=RULE_CONFIRM_CAP, args=args, diff=diff, request_id=request_id, client_ip=client_ip,
            access_key=access_key)
    create_approval_notification(hass, approval)
    fire_approval_requested_event(hass, approval)
    return approval


def fire_rule_blocked_event(hass: HomeAssistant, access_key: AccessKeyRecord, blocked: list[tuple[str, str, str]]) -> None:
    """Fire phoenix_mcp_rule_blocked for each entity a rule refused, for automations to follow.

    One event per entity and request, however many steps of the request met the refusal.
    """
    progress = dispatch_progress.get()
    reported = progress.rule_refusals if progress is not None else set()
    for entity_id, rule, _reason in blocked:
        if entity_id in reported:
            continue
        reported.add(entity_id)
        hass.bus.async_fire(f"{DOMAIN}_rule_blocked", {
            "access_key_id": access_key.id,
            "access_key_name": access_key.name,
            "entity_id": entity_id,
            "rule_applied": rule,
            "timestamp": dt_util.utcnow().isoformat(),
        })


def report_refused_entities(hass: HomeAssistant, access_key: AccessKeyRecord, entity_ids: Iterable[str]) -> None:
    """Fire the event for each of these entities that only its own Hide or Read-only rule refused.

    Resolution drops such an entity before the gate sees it. The event is the owner's: the answer to
    the agent stays what it is for an entity that does not exist.
    """
    rules = _rules(hass)
    fire_rule_blocked_event(hass, access_key, [
        _refusal(entity_id, rules.effective(hass, entity_id))
        for entity_id in entities_only_rules_refuse(entity_ids, access_key, hass)])


def report_refused_devices(hass: HomeAssistant, access_key: AccessKeyRecord, device_ids: Iterable[str]) -> None:
    """The same for a write to whole devices: their held entities, or the device when it has none."""
    entities, bare = devices_only_rules_refuse(device_ids, access_key, hass)
    report_refused_entities(hass, access_key, entities)
    fire_rule_blocked_event(hass, access_key, [(device_id, "rule:unresolved_device", "") for device_id in bare])


def report_refused_members(
    hass: HomeAssistant, access_key: AccessKeyRecord, entity_ids: Iterable[str], device_ids: Iterable[str],
) -> None:
    """The same for a write that needs everything in an area, a label or an integration."""
    report_refused_entities(hass, access_key, entity_ids)
    report_refused_devices(hass, access_key, device_ids)


def report_refused_entry(hass: HomeAssistant, access_key: AccessKeyRecord, context: ConfigEntryRegistryContext) -> None:
    """The same for a write to an integration: what it owns, or the entry when it owns nothing and its own rule holds it."""
    report_refused_members(hass, access_key, context.entity_ids, context.device_ids)
    if (not context.entity_ids and not context.device_ids and access_key.pass_through
            and household_admin_access() and assist_expose_check(access_key, hass) is None
            and _rules(hass).effective_for_integration(context.entry.domain).mode in (RULE_HIDE, RULE_READ_ONLY)):
        fire_rule_blocked_event(hass, access_key, [(context.entry.entry_id, "rule:unresolved_config_entry", "")])
