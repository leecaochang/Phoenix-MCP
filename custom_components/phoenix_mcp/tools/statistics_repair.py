"""Statistics repairs: adjust a sum, or apply Home Assistant's own fix for one statistics issue.

Only Recorder statistics of an entity ID change, and only through Core's own Recorder jobs. A
delete or relabel is offered only for an issue Core's statistics validation reports now. The
capability is cap_statistics_write; scope is WRITE on the entity, and a statistic whose entity is
gone is open to pass-through keys only. Every repair is a recoverable write under the
"statistic:<id>" recovery key and leaves a version record; a delete saves the long-term rows first,
and restoring that version from Changes imports them again while the statistic is absent.
"""

from __future__ import annotations

import asyncio
import time
import dataclasses
import functools
import json
import logging
import math
from datetime import datetime, timedelta
from typing import Any, Literal, cast

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from ..access_key_store import AccessKeyRecord
from ..capability import effective_cap
from ..catalog_text import diff_summary_fields, version_summary_fields
from ..component_guard import ComponentNotLoaded, require_component
from ..const import (
    CAP_CONFIRM, CAP_DENY, CONFIG_RECOVERY_MAX_BYTES, STATISTIC_REPAIR_BINDING,
    STATISTIC_REPAIR_CONFIRM_SECONDS, STATISTIC_REPAIR_CONFIRM_STEP_SECONDS, STATISTIC_REPAIR_MESA_FINGERPRINT,
    STATISTIC_REPAIR_WAIT_SECONDS,
)
from ..data import PhoenixData
from ..helpers import content_hash
from ..mesa import RegistryMesaDecision, evaluate_registry_action, fire_mesa_blocked_event
from ..policy_engine import Permission, full_pass_through, resolve_registry_access
from ..request_authority import AuthorityChangedError, _approved_exec_ctx, check_request_authority, write_boundary
from ..time_text import parse_datetime
from ..tool_contracts import handler_arguments
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE, _add_mesa_advisory, _check_authority_before_dispatch, _create_registry_mesa_approval,
    _gate, _record_version, _recovery_failure, _tool_error, _tool_refused_before_write, _tool_success,
    _tool_uncertain,
)

_LOGGER = logging.getLogger(__name__)

_CAP = "cap_statistics_write"
_TOOL = "repair_statistic"
OPERATIONS = ("adjust_sum", "clear", "set_unit")
# The Core statistics issues whose fix, in Home Assistant's own Statistics page, is deleting the
# statistic; units_changed is also fixed by relabelling the stored values with the new unit.
CLEARABLE_ISSUES = frozenset({
    "no_state", "entity_no_longer_recorded", "state_class_removed", "mean_type_changed", "units_changed",
})
RELABEL_ISSUE = "units_changed"
# Core's job names, so MESA judges each repair as recorder.<job> on the statistic's entity.
_MESA_ACTIONS = {
    "adjust_sum": "adjust_sum_statistics", "clear": "clear_statistics", "set_unit": "update_statistics_metadata",
    "import": "import_statistics",
}
_COLUMNS = ("start", "mean", "min", "max", "state", "sum", "last_reset")
_ROW_TYPES: set[Literal["change", "last_reset", "max", "mean", "min", "state", "sum"]] = {
    "mean", "min", "max", "state", "sum", "last_reset"}
_EPOCH = datetime(1970, 1, 1, tzinfo=dt_util.UTC)


class RepairRefusal(Exception):
    """A refusal before anything was dispatched."""

    def __init__(self, message: str, outcome: str = "invalid_request") -> None:
        super().__init__(message)
        self.outcome = outcome


@dataclasses.dataclass
class StatisticState:
    """What a repair reads from the Recorder: metadata, the reported issues, and the rows it needs."""

    metadata: dict[str, Any] | None
    issues: list[dict[str, Any]]
    anchor_sum: float | None = None
    rows: list[list[Any]] | None = None
    display_unit: str | None = None


@dataclasses.dataclass
class RepairPlan:
    """One checked repair, ready to review or dispatch."""

    statistic_id: str
    operation: str
    state: StatisticState
    before: dict[str, Any]
    after: dict[str, Any] | None
    binding: str
    mesa: RegistryMesaDecision | None
    issue: dict[str, Any] | None = None
    start: datetime | None = None
    adjustment: float | None = None
    unit: str | None = None
    new_unit: str | None = None
    new_unit_class: str | None = None


def _public_metadata(meta: dict[str, Any]) -> dict[str, Any]:
    """Metadata as JSON, enough to import the rows again."""
    mean_type = meta.get("mean_type")
    return {
        "source": meta.get("source"), "name": meta.get("name"), "has_sum": bool(meta.get("has_sum")),
        "mean_type": int(mean_type) if mean_type is not None else 0,
        "unit_class": meta.get("unit_class"), "unit_of_measurement": meta.get("unit_of_measurement"),
    }


def _unit_map(meta: dict[str, Any], unit: str | None) -> dict[str, str] | None:
    """The units argument that makes Core return values in `unit`, unconverted when it is the stored one."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    unit_class = meta.get("unit_class")
    if unit_class is None or unit_class not in recorder_stats.UNIT_CLASS_TO_UNIT_CONVERTER:
        return None
    return {unit_class: unit} if unit is not None else None


def read_statistic_state(
    hass: HomeAssistant, statistic_id: str, *, start: datetime | None = None, unit: str | None = None,
    rows: bool = False,
) -> StatisticState:
    """Read metadata, Core's issues and, when asked, the anchor sum or every hourly row. Recorder executor only."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    found = recorder_stats.get_metadata(hass, statistic_ids={statistic_id}).get(statistic_id)
    issues = [issue.as_dict() for issue in recorder_stats.validate_statistics(hass).get(statistic_id, [])]
    if found is None:
        return StatisticState(None, issues)
    meta: dict[str, Any] = dict(found[1])
    state = StatisticState(meta, issues, display_unit=recorder_stats.get_display_unit(
        hass, statistic_id, meta.get("unit_class"), meta.get("unit_of_measurement")))
    if start is not None:
        read = recorder_stats.statistics_during_period(
            hass, start, start + timedelta(hours=1), {statistic_id}, "hour", _unit_map(meta, unit), {"sum"})
        row = next((row for row in read.get(statistic_id, []) if row.get("start") == start.timestamp()), None)
        state.anchor_sum = row.get("sum") if row is not None else None
    if rows:
        # Values stay in the stored unit, which is what an import writes back.
        read = recorder_stats.statistics_during_period(
            hass, _EPOCH, None, {statistic_id}, "hour", _unit_map(meta, meta.get("unit_of_measurement")),
            _ROW_TYPES)
        state.rows = [[row.get(column) for column in _COLUMNS] for row in read.get(statistic_id, [])]
    return state


async def _read(hass: HomeAssistant, statistic_id: str, **kwargs: Any) -> StatisticState:
    """read_statistic_state on the Recorder's executor; refuses when the Recorder is not loaded."""
    try:
        require_component(hass, "recorder")
    except ComponentNotLoaded:
        raise RepairRefusal("Home Assistant's Recorder is not running, so there are no statistics to repair.") from None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    return await get_instance(hass).async_add_executor_job(
        functools.partial(read_statistic_state, hass, statistic_id, **kwargs))


def _scope(statistic_id: str, access_key: AccessKeyRecord, hass: HomeAssistant) -> None:
    """WRITE on the entity, or full pass-through for a statistic whose entity no longer exists."""
    permission = resolve_registry_access(statistic_id, access_key, hass)
    if permission == Permission.WRITE:
        return
    if permission == Permission.READ:
        raise RepairRefusal("Read-only access to this entity; repairing its statistics needs write access.", "denied")
    orphan = hass.states.get(statistic_id) is None and er.async_get(hass).async_get(statistic_id) is None
    if orphan and (full_pass_through(access_key, hass) or statistic_id in getattr(
            getattr(access_key, "health_scope", None), "orphan_statistics", ())):
        return
    raise RepairRefusal("Statistic not found.", "not_found")


def _mesa(data: PhoenixData, access_key: AccessKeyRecord, statistic_id: str, operation: str,
          service_data: dict[str, Any]) -> RegistryMesaDecision:
    """MESA's verdict on the repair, fail closed."""
    try:
        return evaluate_registry_action(
            data, access_key, statistic_id, action=_MESA_ACTIONS[operation], registry_domain="recorder",
            service_data=service_data, session_id=_TOOL)
    except Exception:  # a safety resolver failure must block
        _LOGGER.exception("MESA evaluation failed for a statistics repair of %s", statistic_id)
        raise RepairRefusal("MESA safety evaluation failed; nothing was changed.", "denied") from None


def _number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise RepairRefusal(f"{name} must be a finite number.")
    return float(value)


def _hour(value: Any) -> datetime:
    """A whole UTC hour, as get_statistics lists a row's start."""
    parsed = parse_datetime(value) if isinstance(value, str) else None
    if parsed is None:
        raise RepairRefusal("start_time must be an ISO date and time with an offset, such as a row's start from get_statistics.")
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.get_default_time_zone())
    parsed = dt_util.as_utc(parsed)
    if parsed.minute or parsed.second or parsed.microsecond:
        raise RepairRefusal("start_time must be the start of an hour, as get_statistics lists it.")
    return parsed


def _issue(state: StatisticState, kinds: frozenset[str] | set[str]) -> dict[str, Any] | None:
    return next((issue for issue in state.issues if issue.get("type") in kinds), None)


def _copy(statistic_id: str, state: StatisticState) -> dict[str, Any]:
    """The saved copy of a statistic before it is deleted."""
    assert state.metadata is not None and state.rows is not None
    return {"snapshot_type": "statistic_rows", "statistic_id": statistic_id,
            "metadata": _public_metadata(state.metadata), "columns": list(_COLUMNS), "rows": state.rows}


async def _prepare(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
) -> RepairPlan:
    """Check one repair against the statistic as it is now. Raises RepairRefusal."""
    statistic_id = args.get("statistic_id")
    if not isinstance(statistic_id, str) or not valid_entity_id(statistic_id.strip()):
        raise RepairRefusal("statistic_id must be an entity ID with Recorder statistics, such as sensor.energy_meter.")
    statistic_id = statistic_id.strip()
    operation = args.get("operation")
    if operation not in OPERATIONS:
        raise RepairRefusal("operation must be adjust_sum, clear or set_unit.")
    extra = [name for name in ("start_time", "adjustment", "unit") if name in args and operation != "adjust_sum"]
    if extra:
        raise RepairRefusal(f"{', '.join(extra)} applies only to adjust_sum.")
    _scope(statistic_id, access_key, hass)

    start = adjustment = unit = None
    if operation == "adjust_sum":
        if "start_time" not in args or "adjustment" not in args:
            raise RepairRefusal("adjust_sum needs start_time and adjustment.")
        start = _hour(args["start_time"])
        adjustment = _number(args["adjustment"], "adjustment")
        if adjustment == 0:
            raise RepairRefusal("adjustment must not be zero.")
        unit = args.get("unit")
        if unit is not None and not isinstance(unit, str):
            raise RepairRefusal("unit must be a string or null.")
    state = await _read(hass, statistic_id)
    if state.metadata is None:
        raise RepairRefusal("Home Assistant keeps no statistics under this ID.")
    meta = state.metadata
    if meta.get("source") != "recorder":
        raise RepairRefusal("Only statistics the Recorder compiles for an entity can be repaired here.")
    public = _public_metadata(meta)
    issue = new_unit = new_unit_class = None
    after: dict[str, Any] | None
    service_data: dict[str, Any]
    if operation == "adjust_sum":
        assert start is not None and adjustment is not None
        if not meta.get("has_sum"):
            raise RepairRefusal("This statistic keeps no sum, so there is nothing to adjust.")
        if unit is None:
            unit = state.display_unit
        _check_adjustment_unit(hass, meta, unit)
        state = await _read(hass, statistic_id, start=start, unit=unit)
        if state.anchor_sum is None:
            raise RepairRefusal("This statistic has no hourly row starting at start_time; use a start from get_statistics.")
        before = {"statistic_id": statistic_id, "unit": unit, "start": start.isoformat(), "sum": state.anchor_sum}
        after = {**before, "sum": state.anchor_sum + adjustment}
        service_data = {"start_time": start.isoformat(), "adjustment": adjustment, "unit": unit}
        binding_state: Any = before
    elif operation == "set_unit":
        issue = _issue(state, {RELABEL_ISSUE})
        if issue is None:
            raise RepairRefusal("Home Assistant reports no unit change for this statistic, so there is nothing to relabel.")
        issue_data = issue.get("data") or {}
        new_unit, new_unit_class = issue_data.get("state_unit"), issue_data.get("state_unit_class")
        before = {"statistic_id": statistic_id, "unit_of_measurement": public["unit_of_measurement"],
                  "unit_class": public["unit_class"]}
        after = {**before, "unit_of_measurement": new_unit, "unit_class": new_unit_class}
        service_data = {"unit_of_measurement": new_unit, "unit_class": new_unit_class}
        binding_state = {"metadata": public, "issue": issue}
    else:
        issue = _issue(state, CLEARABLE_ISSUES)
        if issue is None:
            raise RepairRefusal(
                "Home Assistant reports no issue for this statistic that deleting it fixes. "
                "Use adjust_sum to correct a reading.")
        state = await _read(hass, statistic_id, rows=True)
        if state.metadata is None or state.rows is None:
            raise RepairRefusal("The statistic changed while it was read; nothing was changed.")
        copy = _copy(statistic_id, state)
        if len(json.dumps(copy)) > CONFIG_RECOVERY_MAX_BYTES:
            raise RepairRefusal(
                f"This statistic holds {len(state.rows)} hourly rows, more than Phoenix can keep as a copy to "
                "restore, so it is not deleted here. Delete it in Home Assistant's Developer Tools > Statistics.")
        before = {"statistic_id": statistic_id, "metadata": public, "rows": len(state.rows)}
        after = None
        service_data = {}
        binding_state = {"metadata": public, "issue": issue, "rows": state.rows}
    mesa = _mesa(data, access_key, statistic_id, operation, service_data)
    if mesa.decision == "deny":
        fire_mesa_blocked_event(hass, access_key, [(statistic_id, mesa.rule, mesa.reason)])
        raise RepairRefusal(f"MESA blocked this statistics repair. {mesa.reason}", "denied")
    return RepairPlan(
        statistic_id, operation, state, before, after, content_hash(binding_state), mesa, issue,
        start, adjustment, unit, new_unit, new_unit_class)


def _check_adjustment_unit(hass: HomeAssistant, meta: dict[str, Any], unit: str | None) -> None:
    """Core's own rule for an adjustment's unit: the stored one, or one its converter knows."""
    require_component(hass, "recorder")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import statistics as recorder_stats

    stored = meta.get("unit_of_measurement")
    if unit == stored:
        return
    converter = recorder_stats.UNIT_CLASS_TO_UNIT_CONVERTER.get(meta.get("unit_class"))
    if converter is not None and stored in converter.VALID_UNITS and unit in converter.VALID_UNITS:
        return
    raise RepairRefusal(f"unit must be {stored} or a unit Home Assistant converts it to.")


def _preview(plan: RepairPlan, access_key: AccessKeyRecord) -> dict[str, Any]:
    """The approval page: what changes, and what Phoenix keeps to undo it."""
    preview: dict[str, Any] = {}
    if plan.mesa is not None and plan.mesa.decision == "confirm":
        preview["approval_reason"] = "MESA requires approval for this action."
    elif effective_cap(access_key, _CAP) == CAP_CONFIRM:
        preview["approval_reason"] = "This access key's Manage statistics capability is set to Confirm."
    if plan.issue is not None:
        preview["issue"] = plan.issue.get("type")
    if plan.operation == "adjust_sum":
        assert plan.after is not None
        preview["start_time"] = plan.before["start"]
        preview["sum"] = {"before": plan.before["sum"], "after": plan.after["sum"]}
        preview["unit"] = plan.unit
        preview["note"] = "Every later sum changes by the same amount."
    elif plan.operation == "set_unit":
        assert plan.after is not None
        preview["unit_of_measurement"] = {"before": plan.before["unit_of_measurement"],
                                          "after": plan.after["unit_of_measurement"]}
        preview["warning"] = ("The stored values keep their numbers and take the new unit; nothing is converted. "
                              "Restoring this change from Changes puts the old unit back.")
    else:
        preview["rows"] = plan.before["rows"]
        preview["warning"] = (
            "Deletes every stored statistic under this ID. Phoenix keeps a copy of the hourly rows; restoring "
            "this change from Changes imports them again while the statistic is absent. Five-minute statistics "
            "are not kept.")
    if plan.mesa is not None and (plan.mesa.decision == "confirm" or plan.mesa.warnings):
        preview["mesa"] = {"decision": plan.mesa.decision, "rule": plan.mesa.rule, "reason": plan.mesa.admin_reason,
                           "effective_rule": plan.mesa.admin_rule, "warnings": plan.mesa.admin_warnings}
    return {
        "kind": "system_action",
        **diff_summary_fields(f"statistic.{plan.operation}", statistic_id=plan.statistic_id),
        "target": {"type": "statistic", "id": plan.statistic_id, "label": plan.statistic_id},
        "preview": preview,
    }


async def _tool_repair_statistic(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: adjust a statistic's sum, or apply Core's fix for one of its issues."""
    if effective_cap(access_key, _CAP) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", _TOOL
    args, error = handler_arguments(_TOOL, args)
    if error:
        return _tool_refused_before_write(error), "invalid_request", _TOOL
    try:
        plan = await _prepare(args, access_key, hass, data)
    except RepairRefusal as exc:
        return _tool_refused_before_write(str(exc)), exc.outcome, _TOOL
    approval_args: dict[str, Any] = {key: args[key] for key in ("statistic_id", "operation", "start_time", "adjustment", "unit")
                     if key in args}
    approval_args.update({"statistic_id": plan.statistic_id, STATISTIC_REPAIR_BINDING: plan.binding})
    if plan.operation == "adjust_sum":
        approval_args["unit"] = plan.unit
    confirm = plan.mesa is not None and plan.mesa.decision == "confirm"
    if confirm:
        assert plan.mesa is not None
        approval_args[STATISTIC_REPAIR_MESA_FINGERPRINT] = plan.mesa.profile_fingerprint
    blocked = await _gate(_CAP, access_key, hass, data, tool_name=_TOOL, args=approval_args,
                          request_id=request_id, client_ip=client_ip, diff=lambda: _preview(plan, access_key))
    if blocked is not None:
        return blocked
    if confirm:
        return await _create_registry_mesa_approval(
            hass, data, access_key, tool_name=_TOOL, args=approval_args, diff=_preview(plan, access_key),
            request_id=request_id, client_ip=client_ip, cap_name=_CAP)
    return await _execute_repair_statistic(approval_args, access_key, hass, data)


@write_boundary
async def _execute_repair_statistic(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
) -> tuple[dict, str, str]:
    """Recheck the repair against the statistic as it is now, then dispatch it once, recoverably."""
    check_request_authority()
    approved = bool(_approved_exec_ctx.get())
    if effective_cap(access_key, _CAP) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", _TOOL
    try:
        plan = await _prepare(args, access_key, hass, data)
        if effective_cap(access_key, _CAP) == CAP_CONFIRM and not approved:
            raise RepairRefusal("This statistics repair requires approval.", "denied")
        if approved and args.get(STATISTIC_REPAIR_BINDING) != plan.binding:
            raise RepairRefusal("The statistic changed after this was reviewed; nothing was changed. "
                                "Read it again and request a new review.")
        if plan.mesa is not None and plan.mesa.decision == "confirm" and not (
                approved and args.get(STATISTIC_REPAIR_MESA_FINGERPRINT) == plan.mesa.profile_fingerprint):
            fire_mesa_blocked_event(hass, access_key, [(plan.statistic_id, plan.mesa.rule, plan.mesa.reason)])
            raise RepairRefusal("MESA requires approval for this statistics repair.", "denied")
    except RepairRefusal as exc:
        return _tool_error(str(exc)), exc.outcome, _TOOL
    return await _apply(plan, access_key, hass, data)


async def _dispatch(plan: RepairPlan, hass: HomeAssistant, copy: dict[str, Any] | None = None) -> None:
    """Queue Core's Recorder job for the plan and wait until the Recorder has run it."""
    require_component(hass, "recorder")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder import statistics as recorder_stats
    from homeassistant.components.recorder.models import StatisticMeanType

    instance = get_instance(hass)
    if plan.operation == "adjust_sum":
        assert plan.start is not None and plan.adjustment is not None
        # Core accepts None for a unitless statistic, as its WebSocket command does.
        instance.async_adjust_statistics(plan.statistic_id, plan.start, plan.adjustment, cast(str, plan.unit))
    elif plan.operation == "set_unit":
        instance.async_update_statistics_metadata(
            plan.statistic_id, new_unit_class=plan.new_unit_class, new_unit_of_measurement=plan.new_unit)
    elif plan.operation == "clear":
        instance.async_clear_statistics([plan.statistic_id])
    else:
        assert copy is not None
        meta = copy["metadata"]
        recorder_stats.async_import_statistics(hass, {
            "statistic_id": plan.statistic_id, "source": "recorder", "name": meta.get("name"),
            "has_sum": bool(meta.get("has_sum")), "mean_type": StatisticMeanType(meta.get("mean_type") or 0),
            "unit_class": meta.get("unit_class"), "unit_of_measurement": meta.get("unit_of_measurement"),
        }, cast(Any, [_row(dict(zip(copy["columns"], row))) for row in copy["rows"]]))
    async with asyncio.timeout(STATISTIC_REPAIR_WAIT_SECONDS):
        await instance.async_block_till_done()


def _row(row: dict[str, Any]) -> dict[str, Any]:
    """One saved row as Core's StatisticData."""
    out: dict[str, Any] = {"start": datetime.fromtimestamp(row["start"], tz=dt_util.UTC)}
    for key in ("mean", "min", "max", "state", "sum"):
        if row.get(key) is not None:
            out[key] = row[key]
    if row.get("last_reset") is not None:
        out["last_reset"] = datetime.fromtimestamp(row["last_reset"], tz=dt_util.UTC)
    return out


async def _observed(plan: RepairPlan, hass: HomeAssistant, copy: dict[str, Any] | None) -> tuple[bool, dict[str, Any]]:
    """Read the statistic back: whether it shows the intended result, and what it shows."""
    if plan.operation == "adjust_sum":
        state = await _read(hass, plan.statistic_id, start=plan.start, unit=plan.unit)
        assert plan.after is not None
        expected = plan.after["sum"]
        ok = state.anchor_sum is not None and math.isclose(state.anchor_sum, expected, rel_tol=1e-9, abs_tol=1e-6)
        return ok, {"sum": state.anchor_sum}
    state = await _read(hass, plan.statistic_id, rows=plan.operation == "import")
    if plan.operation == "set_unit":
        unit = state.metadata.get("unit_of_measurement") if state.metadata else None
        return state.metadata is not None and unit == plan.new_unit, {"unit_of_measurement": unit}
    if plan.operation == "clear":
        return state.metadata is None, {"exists": state.metadata is not None}
    assert copy is not None
    count = len(state.rows or [])
    return state.metadata is not None and count == len(copy["rows"]), {"rows": count}


async def _confirmed(plan: RepairPlan, hass: HomeAssistant, copy: dict[str, Any] | None) -> tuple[bool, dict[str, Any]]:
    """Read the statistic back until it shows the intended result or the confirm window ends.

    The Recorder's wait returns once its queue is empty, which it already is while its thread is
    still running the job it just took, so a first read can come too early.
    """
    deadline = time.monotonic() + STATISTIC_REPAIR_CONFIRM_SECONDS
    while True:
        ok, observed = await _observed(plan, hass, copy)
        if ok or time.monotonic() >= deadline:
            return ok, observed
        await asyncio.sleep(STATISTIC_REPAIR_CONFIRM_STEP_SECONDS)


async def _apply(
    plan: RepairPlan, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    copy: dict[str, Any] | None = None,
) -> tuple[dict, str, str]:
    """Save the recovery record, dispatch, read back, then record history."""
    recovery = data.config_recovery
    resource = f"statistic:{plan.statistic_id}"
    if plan.operation == "clear":
        copy = _copy(plan.statistic_id, plan.state)
    saved = copy if plan.operation == "clear" else {"snapshot_type": "statistic_state", **plan.before}
    sent = None
    try:
        async with recovery.resource(resource):
            rid = await recovery.begin(resource, f"statistic_{plan.operation}", access_key.id, saved,
                                       expected=plan.after)
            try:
                await recovery.mark(rid, "dispatching")
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                try:
                    await _dispatch(plan, hass, copy)
                except TimeoutError:
                    await recovery.mark(rid, "unknown", error="recorder_timeout")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": "The Recorder did not finish the repair in time; read the statistic before retrying.",
                    }), "invalid_request", resource
                ok, observed = await _confirmed(plan, hass, copy)
                if not ok:
                    await recovery.mark(rid, "partial", observed=observed)
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid, "observed": observed,
                        "message": "The statistic reads back differently; do not retry automatically.",
                    }), "invalid_request", resource
                await recovery.mark(rid, "verified", observed=observed)
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # retain unresolved state on persistence errors
        return _recovery_failure(
            exc, sent, lost="The statistics repair outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", _TOOL
    before = plan.before if plan.operation != "import" else None
    after = plan.after
    if plan.operation == "clear":
        before = {**plan.before, "copy": rid}
    await _record_version(data, access_key, resource_type="statistic", resource_id=plan.statistic_id,
                          action="delete" if plan.operation == "clear" else "create" if plan.operation == "import"
                          else "edit", before=before, after=after, alias=plan.statistic_id,
                          summary=_version_summary(plan, observed))
    check_request_authority()
    body: dict[str, Any] = {"status": "verified", "operation": plan.operation, "statistic_id": plan.statistic_id,
                            "recovery_id": rid}
    if plan.operation == "adjust_sum":
        assert plan.after is not None
        body.update({"start_time": plan.before["start"], "unit": plan.unit,
                     "sum": {"before": plan.before["sum"], "after": observed["sum"]}})
    elif plan.operation == "set_unit":
        body["unit_of_measurement"] = {"before": plan.before["unit_of_measurement"], "after": plan.new_unit}
    elif plan.operation == "clear":
        body["rows_saved"] = plan.before["rows"]
    else:
        body["rows_imported"] = observed["rows"]
    if plan.mesa is not None and plan.mesa.warnings:
        _add_mesa_advisory(body, plan.mesa.warnings)
    return _tool_success(json.dumps(body, default=str)), "allowed", resource


def _version_summary(plan: RepairPlan, observed: dict[str, Any]) -> dict[str, Any]:
    """The Changes list line for one repair."""
    if plan.operation == "adjust_sum":
        return version_summary_fields("statistic.adjusted", start=plan.before["start"])
    if plan.operation == "set_unit":
        return version_summary_fields("statistic.unit", unit=str(plan.new_unit),
                                      before=str(plan.before["unit_of_measurement"]))
    if plan.operation == "clear":
        return version_summary_fields("statistic.cleared", rows=plan.before["rows"])
    return version_summary_fields("statistic.imported", rows=observed.get("rows", 0))


# Restore from Changes. An administrator's restore is its own review: it skips the capability,
# scope and issue checks, keeps MESA's refusals, and makes the statistic match the chosen side.

async def async_restore_statistic(
    record: Any, target: dict[str, Any], side: str, access_key: AccessKeyRecord, hass: HomeAssistant,
    data: PhoenixData,
) -> tuple[dict, str, str]:
    """Make the statistic match one side of a version record."""
    statistic_id = record.resource_id
    try:
        state = await _read(hass, statistic_id)
        if "metadata" in target and "rows" in target:
            return await _restore_copy(statistic_id, target, state, access_key, hass, data)
        if state.metadata is None:
            raise RepairRefusal("Home Assistant keeps no statistics under this ID now, so this side cannot be restored.")
        if "sum" in target:
            plan = await _restore_sum_plan(statistic_id, target, state, access_key, hass, data)
        elif "unit_of_measurement" in target:
            plan = _restore_unit_plan(statistic_id, target, state, access_key, data)
        else:
            raise RepairRefusal("This statistics version holds nothing to restore.")
    except RepairRefusal as exc:
        return _tool_error(str(exc)), exc.outcome, "async_restore_version"
    if plan is None:
        return _tool_success(json.dumps({"status": "unchanged", "statistic_id": statistic_id})), "allowed", statistic_id
    return await _apply(plan, access_key, hass, data)


def _restore_mesa(data: PhoenixData, access_key: AccessKeyRecord, statistic_id: str, operation: str) -> RegistryMesaDecision:
    decision = _mesa(data, access_key, statistic_id, operation, {"restore": True})
    if decision.decision == "deny":
        raise RepairRefusal(f"MESA blocked this statistics restore. {decision.reason}", "denied")
    return decision


async def _restore_sum_plan(
    statistic_id: str, target: dict[str, Any], state: StatisticState, access_key: AccessKeyRecord,
    hass: HomeAssistant, data: PhoenixData,
) -> RepairPlan | None:
    start = _hour(target.get("start"))
    unit = target.get("unit")
    goal = _number(target.get("sum"), "sum")
    assert state.metadata is not None
    _check_adjustment_unit(hass, state.metadata, unit)
    current = await _read(hass, statistic_id, start=start, unit=unit)
    if current.anchor_sum is None:
        raise RepairRefusal("The hourly row this version adjusted no longer exists.")
    adjustment = goal - current.anchor_sum
    if math.isclose(adjustment, 0, abs_tol=1e-9):
        return None
    before = {"statistic_id": statistic_id, "unit": unit, "start": start.isoformat(), "sum": current.anchor_sum}
    return RepairPlan(statistic_id, "adjust_sum", current, before, {**before, "sum": goal}, "",
                      _restore_mesa(data, access_key, statistic_id, "adjust_sum"),
                      start=start, adjustment=adjustment, unit=unit)


def _restore_unit_plan(
    statistic_id: str, target: dict[str, Any], state: StatisticState, access_key: AccessKeyRecord, data: PhoenixData,
) -> RepairPlan | None:
    assert state.metadata is not None
    unit, unit_class = target.get("unit_of_measurement"), target.get("unit_class")
    if state.metadata.get("unit_of_measurement") == unit and state.metadata.get("unit_class") == unit_class:
        return None
    before = {"statistic_id": statistic_id, "unit_of_measurement": state.metadata.get("unit_of_measurement"),
              "unit_class": state.metadata.get("unit_class")}
    return RepairPlan(statistic_id, "set_unit", state, before,
                      {**before, "unit_of_measurement": unit, "unit_class": unit_class}, "",
                      _restore_mesa(data, access_key, statistic_id, "set_unit"), new_unit=unit, new_unit_class=unit_class)


async def _restore_copy(
    statistic_id: str, target: dict[str, Any], state: StatisticState, access_key: AccessKeyRecord,
    hass: HomeAssistant, data: PhoenixData,
) -> tuple[dict, str, str]:
    """Import a deleted statistic's saved rows while no statistic exists under its ID."""
    if state.metadata is not None:
        raise RepairRefusal("A statistic exists under this ID again, so the saved copy is not imported over it.")
    record = data.config_recovery.get(target["copy"]) if isinstance(target.get("copy"), str) else None
    copy = record.get("before") if record is not None else None
    if (not isinstance(copy, dict) or copy.get("snapshot_type") != "statistic_rows"
            or copy.get("statistic_id") != statistic_id or not isinstance(copy.get("rows"), list)):
        raise RepairRefusal("Phoenix no longer keeps the copy of this statistic, so it cannot be restored.")
    plan = RepairPlan(statistic_id, "import", state, {"statistic_id": statistic_id}, {
        "statistic_id": statistic_id, "metadata": copy["metadata"], "rows": len(copy["rows"]),
        "copy": target["copy"]}, "",
        _restore_mesa(data, access_key, statistic_id, "import"))
    return await _apply(plan, access_key, hass, data, copy)

