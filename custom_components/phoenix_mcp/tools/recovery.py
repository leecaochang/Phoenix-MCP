"""Access-key-scoped MCP restoration for qualified configuration records."""

from __future__ import annotations

import json
import logging
from typing import Any

from homeassistant.components.blueprint.errors import BlueprintInUse
from homeassistant.helpers import entity_registry as er
from homeassistant.core import HomeAssistant

from ..edition import EDITION, RECOVERY_ADAPTERS
from ..config_recovery import ConfigurationRecoveryError, recovery_resolution
from ..helpers import content_hash, log_internal_failure
from ..catalog_text import diff_summary_fields as _summary
from ..capability import effective_cap
from ..policy_engine import filter_service_response
from ..request_authority import AuthorityChangedError, check_request_authority, write_boundary
from ..template_recovery import restore_template, validate_restore_scope
from ..template_snapshots import async_import_template_flow, validate_snapshot, TEMPLATE_RECOVERY_ADAPTERS, template_snapshot
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE, _check_authority_before_dispatch, _gate, _noting_reviewed_actions, _recovery_failure, _restore_ctx,
    _tool_error, _tool_refused_before_write, _tool_success, _tool_uncertain, _record_version, _version_content_payload,
)
from .blueprint import (
    _blueprint_consumers, _blueprint_denied, _named_consumers, _blueprint_recovery_snapshot, _canonical_blueprint_source,
    _read_blueprint_source, _resolve_blueprint_path, _blueprint_gate_cap, _blueprint_save_name_error,
)
from .dashboard_resources import (
    execute_restore, _valid_snapshot, restore_receipt_diff, restore_refusal, restore_target,
)
from .energy import (
    energy_recovery_target, restore_energy_configuration, validate_energy_recovery_scope,
    validate_energy_recovery_snapshot, energy_recovery_diff,
)
from .helper import (
    _HELPER_RULE_FINGERPRINT,
    _enforce_helper_rule_context,
    _helper_rule_approval_gate,
    _helper_rule_context,
    _unwritable_option_entities,
)
from ..ws_dispatch import (
    WsDashboardNotFoundError, async_get_lovelace_config, WsDispatchError, async_ws_command,
)
from .lovelace import (
    _active_content, _dashboard_layout_snapshot, _dashboard_template_refusal, _recoverable_dashboard_save,
    capturing_layout_delete, dashboard_registry_refused,
    _dashboard_registry_snapshot,
)


def _may_restore_record(record: dict | None, access_key) -> bool:
    """Agent records are owner-only; HA admin restoration uses a bound context."""
    if record is None:
        return False
    context = _restore_ctx.get()
    return record.get("access_key_id") == access_key.id or (
        context is not None and access_key.id == f"__restore__:{context['user_id']}"
    )


def _template_record_target(record: dict[str, Any], side: str, hass: HomeAssistant) -> dict[str, Any]:

    source = record.get(side)
    if not isinstance(source, dict) or source.get("snapshot_type") != "template_helper":
        raise ConfigurationRecoveryError("This recovery side is not an available Template snapshot.")
    entry_id = source.get("entry_id")
    entity = source.get("entities", [{}])[0]
    entity_id = entity.get("entity_id") if isinstance(entity, dict) else None
    if not isinstance(entry_id, str) or not isinstance(entity_id, str):
        raise ConfigurationRecoveryError("The Template recovery target is incomplete.")
    entry = hass.config_entries.async_get_entry(entry_id)
    current = None
    if entry is not None:
        if entry.domain != "template":
            raise ConfigurationRecoveryError("The saved Template target is occupied by another integration.")
        current = template_snapshot(hass, entry)
    registry_entry = er.async_get(hass).async_get(entity_id)
    registry = None
    if registry_entry is not None:
        registry = {
            "entity_id": registry_entry.entity_id,
            "unique_id": registry_entry.unique_id,
            "platform": registry_entry.platform,
            "config_entry_id": registry_entry.config_entry_id,
        }
    return {
        "entry": current,
        "registry": registry,
        "state_present": hass.states.get(entity_id) is not None,
    }


def _selected_template_snapshot(record: dict[str, Any], side: str) -> dict[str, Any]:
    selected = record.get(side)
    if not isinstance(selected, dict) or selected.get("snapshot_type") != "template_helper":
        raise ConfigurationRecoveryError("The selected recovery side is unavailable for Template restoration.")
    return selected


def _restore_diff(record: dict[str, Any], side: str, current: dict[str, Any]) -> dict[str, Any]:
    selected = _selected_template_snapshot(record, side)
    before = current["entry"]
    return {
        "kind": "config_diff",
        **_summary("restore.template_helper"),
        "target": {
            "type": "config_entry",
            "id": selected["entry_id"],
            "label": selected["title"],
        },
        "before": json.dumps(before, indent=2, sort_keys=True, default=str)
        if isinstance(before, dict) else None,
        "after": json.dumps(selected, indent=2, sort_keys=True, default=str),
        "preview": {"helper_type": selected["options"]["template_type"], "side": side},
    }


def _restores_to_absent(snapshot: dict[str, Any], target: dict[str, Any]) -> bool:
    """Whether restoring this registry snapshot deletes the dashboard that exists now."""
    return snapshot.get("exists") is False and bool(target.get("exists"))


async def _dashboard_registry_restore_diff(
    snapshot: dict[str, Any], target: dict[str, Any], hass: HomeAssistant,
) -> dict[str, Any]:
    """The review of a registry restore; one that deletes the dashboard says so, with its views."""
    if not _restores_to_absent(snapshot, target):
        return {
            "kind": "config_diff", **_summary("restore.dashboard_registry", label=snapshot["resource_id"]),
            "target": {"type": "dashboard", "id": snapshot["resource_id"]},
            "before": json.dumps(target, default=str),
            "after": json.dumps(snapshot, default=str),
        }
    row = target.get("dashboard") or {}
    label = row.get("title") or row.get("url_path") or snapshot["resource_id"]
    views = None
    try:
        layout = await async_get_lovelace_config(hass, row.get("url_path"), storage_only=True)
        views = len(layout["views"]) if isinstance(layout, dict) and isinstance(layout.get("views"), list) else 0
    except WsDashboardNotFoundError:
        views = 0
    except Exception:  # the count is advisory; the delete captures the layout itself
        views = None
    return {
        "kind": "system_action", **_summary("dashboard.delete", label=label),
        "target": {"type": "dashboard", "id": snapshot["resource_id"], "label": label},
        "before": json.dumps(target, default=str),
        "preview": {
            "warning": ("The selected snapshot is from before this dashboard existed, so restoring it deletes "
                        "the dashboard with all its views and cards. Phoenix keeps a recovery copy of the "
                        "layout first."),
            "views": views,
        },
    }


def _dashboard_registry_lookup_key(record: dict[str, Any], side: str, snapshot: dict[str, Any]) -> str:
    """Prefer stable url_path over HA's generated registry ID when available."""
    candidates = [snapshot, record.get("source" if side == "before" else "before")]
    for candidate in candidates:
        row = candidate.get("dashboard") if isinstance(candidate, dict) else None
        if isinstance(row, dict) and isinstance(row.get("url_path"), str) and row["url_path"]:
            return row["url_path"]
    return str(snapshot["resource_id"])


_LOGGER = logging.getLogger(__name__)
_RECEIPT_FIELDS = ("snapshot_digest", "target_fingerprint")
_FILE_RECORD_REFUSED = (
    "This recovery record holds configuration file text, which Phoenix does not write "
    "back. Copy the content from the record and apply it by hand."
)


def _adapter_denied(adapter: Any, access_key) -> bool:
    """Whether the key holds none of the capabilities an edition's recovery adapter declares.

    Checked here, before the adapter runs, so an adapter that omits its own check still refuses.
    """
    return all(effective_cap(access_key, cap) == "deny" for cap in adapter.caps)


async def _tool_restore_configuration(
    args: dict,
    access_key,
    hass: HomeAssistant,
    data,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Restore a recovery record in two steps, dispatching on its snapshot type.

    Without `snapshot_digest` and `target_fingerprint` it returns a receipt. A call echoing both is
    approval-gated, and execution revalidates both against the live target.
    """
    tool = "restore_configuration"
    if all(effective_cap(access_key, cap) == "deny" for cap in (
        "cap_helper_write", "cap_energy_write",
        "cap_blueprint_write", "cap_lovelace_write", "cap_dashboard_resources",
        *EDITION.recovery_caps,
    )):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    rid = args.get("recovery_id")
    side = args.get("side")
    if not isinstance(rid, str) or not rid or side not in ("before", "source"):
        return _tool_error("recovery_id and side ('before' or 'source') are required."), "invalid_request", tool
    # An empty receipt field is a placeholder, not a stale receipt; one value
    # without the other is neither a receipt request nor a confirmation.
    args = {key: value for key, value in args.items() if not (key in _RECEIPT_FIELDS and value == "")}
    if sum(args.get(key) is not None for key in _RECEIPT_FIELDS) == 1:
        return _tool_error(
            "Send both snapshot_digest and target_fingerprint from the receipt to restore, "
            "or neither to get a receipt."
        ), "invalid_request", tool
    record = data.config_recovery.get(rid)
    if not _may_restore_record(record, access_key):
        return _tool_error("Configuration recovery record not found."), "not_found", tool
    assert record is not None
    if not data.config_recovery.inactive(rid) or (record.get("phase") in ("prepared", "dispatching", "partial", "unknown")
            and recovery_resolution.get() != rid):
        return _tool_error("Resolve the recovery request in Approvals before restoring this record."), "invalid_request", tool
    selected = record.get(side)
    if isinstance(selected, dict) and selected.get("snapshot_type") == "energy_preferences":
        return await _tool_restore_energy_configuration(
            args, record, side, access_key, hass, data, request_id, client_ip,
        )
    if isinstance(selected, dict) and (adapter := RECOVERY_ADAPTERS.get(str(selected.get("snapshot_type")))):
        if _adapter_denied(adapter, access_key):
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
        return await adapter.request(args, record, side, access_key, hass, data, request_id, client_ip)
    if isinstance(selected, dict) and selected.get("snapshot_type") in ("authored_file", "yaml_file"):
        return _tool_error(_FILE_RECORD_REFUSED), "invalid_request", tool
    if isinstance(selected, dict) and selected.get("snapshot_type") in ("statistic_rows", "statistic_state"):
        return _tool_error(
            "Statistics repairs are restored by an administrator from Changes, not with this tool."
        ), "invalid_request", tool
    if isinstance(selected, dict) and selected.get("snapshot_type") == "blueprint_source":
        return await _tool_restore_blueprint_configuration(
            args, record, side, access_key, hass, data, request_id, client_ip,
        )
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_layout":
        return await _tool_restore_dashboard_layout(
            args, record, side, access_key, hass, data, request_id, client_ip,
        )
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_registry":
        return await _tool_restore_dashboard_registry(
            args, record, side, access_key, hass, data, request_id, client_ip,
        )
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_resource":
        return await _tool_restore_dashboard_resource(
            args, record, side, access_key, hass, data, request_id, client_ip,
        )
    if effective_cap(access_key, "cap_helper_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    try:

        selected = _selected_template_snapshot(record, side)
        await async_import_template_flow(hass)
        validate_snapshot(selected)
        validate_restore_scope(selected, access_key, hass)
        digest = content_hash(selected)
        target = _template_record_target(record, side, hass)
        fingerprint = content_hash(target)
    except PermissionError:
        return _tool_error("Forbidden."), "denied", tool
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    except Exception:  # malformed persisted values must not disclose internals
        return _tool_error("Configuration recovery record is not usable."), "invalid_request", tool
    options = selected["options"]
    entity_id = selected["entities"][0]["entity_id"]
    current_entry = hass.config_entries.async_get_entry(selected["entry_id"])
    action = "settings" if current_entry is not None else "create"
    if _unwritable_option_entities(options, access_key, hass, template_type=options["template_type"]):
        return _tool_error("The Template snapshot references entities outside this access key's current write scope."), "denied", tool
    context = _helper_rule_context(
        data, access_key, [entity_id], action=action,
    )
    if isinstance(context, tuple):
        return context
    supplied_digest = args.get("snapshot_digest")
    supplied_fingerprint = args.get("target_fingerprint")
    if supplied_digest is None and supplied_fingerprint is None:
        return _tool_success(json.dumps({
            "status": "needs_confirmation",
            "recovery_id": rid,
            "side": side,
            "snapshot_digest": digest,
            "target_fingerprint": fingerprint,
            "diff": _restore_diff(record, side, target),
            "adapter": {
                "type": options["template_type"],
                "action_capable": TEMPLATE_RECOVERY_ADAPTERS[options["template_type"]].action_capable,
            },
        }, default=str)), "allowed", tool
    if supplied_digest != digest or supplied_fingerprint != fingerprint:
        return _tool_error("The selected snapshot or current Template target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {
        "recovery_id": rid,
        "side": side,
        "snapshot_digest": digest,
        "target_fingerprint": fingerprint,
    }
    approval_args, blocked = await _helper_rule_approval_gate(
        bound, access_key, hass, data, context=context,
        tool_name=tool, request_id=request_id, client_ip=client_ip,
        diff_builder=lambda: _restore_diff(record, side, target),
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(approval_args, access_key, hass, data)


_BLUEPRINT_RERENDERED_NOTE = (
    "Home Assistant re-renders a blueprint when it saves one, so this restores its content without the "
    "snapshot's comments or formatting. The original text stays in this recovery record."
)


def _blueprint_restored_text(domain: str, snapshot: dict) -> str | None:
    """The text a restore leaves on disk, so a review shows that and not the snapshot.

    Source Home Assistant would refuse is shown as it stands; the executor refuses it.
    """

    content = snapshot.get("content")
    if not isinstance(content, str):
        return None
    try:
        return _canonical_blueprint_source(domain, content)
    except Exception:  # preview only; the executor applies the real refusal
        return content


def _blueprint_target_snapshot(domain: str, path: str, content: str | None) -> dict:
    return _blueprint_recovery_snapshot(domain, path, content)


async def _tool_restore_blueprint_configuration(
    args: dict, record: dict[str, Any], side: str, access_key, hass: HomeAssistant, data,
    request_id: str, client_ip: str | None,
) -> tuple[dict, str, str]:
    """Preflight one blueprint source restore under its dual gate.

    The gate is cap_blueprint_write plus the blueprint domain's own write cap;
    Confirm on either one requires approval.
    """

    tool = "restore_configuration"
    snapshot = record.get(side)
    if not isinstance(snapshot, dict):
        return _tool_error("The selected blueprint snapshot is unavailable."), "invalid_request", tool
    domain, path = snapshot.get("domain"), snapshot.get("path")
    if (snapshot.get("schema") != 1 or domain not in ("automation", "script")
            or not isinstance(path, str) or not path
            or type(snapshot.get("exists")) is not bool
            or snapshot.get("exists") != isinstance(snapshot.get("content"), str)):
        return _tool_error("The selected blueprint snapshot is incomplete."), "invalid_request", tool
    denied = _blueprint_denied(access_key, {"domain": domain}, tool)
    if denied is not None:
        return denied
    resolved = await hass.async_add_executor_job(_resolve_blueprint_path, hass, domain, path)
    if resolved is None:
        return _tool_error("The blueprint target is outside its current write jail."), "invalid_request", tool
    target_path, canonical = resolved
    if canonical != path:
        return _tool_error("The blueprint path is no longer canonical."), "invalid_request", tool
    if snapshot["exists"] and (name_error := _blueprint_save_name_error(path)) is not None:
        return _tool_error(name_error), "invalid_request", tool
    try:
        current = await _read_blueprint_source(hass, target_path)
        target_snapshot = _blueprint_target_snapshot(domain, path, current)
        digest, fingerprint = content_hash(snapshot), content_hash(target_snapshot)
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    if not snapshot["exists"] and current is not None and (
            consumers := await hass.async_add_executor_job(_blueprint_consumers, hass, domain, path)):
        return _tool_refused_before_write(
            f"Restoring this snapshot would delete the blueprint, which is used by "
            f"{_named_consumers(consumers, domain, access_key, hass)}. Home Assistant refuses to delete a blueprint in "
            "use, so nothing was changed. Remove or change those first."), "invalid_request", tool
    restored = await hass.async_add_executor_job(_blueprint_restored_text, domain, snapshot)
    if args.get("snapshot_digest") is None and args.get("target_fingerprint") is None:
        diff = {
            "kind": "yaml_diff", **_summary("restore.blueprint", label=path),
            "target": {"type": "blueprint", "id": f"{domain}/{path}", "label": path},
            "before": current, "after": restored,
        }
        return _tool_success(json.dumps({
            "status": "needs_confirmation", "recovery_id": record["id"], "side": side,
            "snapshot_digest": digest, "target_fingerprint": fingerprint, "diff": diff,
            **({"note": _BLUEPRINT_RERENDERED_NOTE} if restored != snapshot.get("content") else {}),
        })), "allowed", tool
    if args.get("snapshot_digest") != digest or args.get("target_fingerprint") != fingerprint:
        return _tool_error("The selected blueprint snapshot or target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {"recovery_id": record["id"], "side": side,
             "snapshot_digest": digest, "target_fingerprint": fingerprint}
    blocked = await _gate(
        _blueprint_gate_cap(access_key, domain), access_key, hass, data, tool_name=tool, args=bound,
        request_id=request_id, client_ip=client_ip,
        diff=lambda: {"kind": "yaml_diff", **_summary("restore.blueprint", label=path),
                      "target": {"type": "blueprint", "id": f"{domain}/{path}", "label": path},
                      "before": current, "after": restored},
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(bound, access_key, hass, data)


async def _tool_restore_dashboard_layout(
    args: dict, record: dict[str, Any], side: str, access_key, hass: HomeAssistant, data,
    request_id: str, client_ip: str | None,
) -> tuple[dict, str, str]:
    """Preflight a dashboard layout restore under cap_lovelace_write."""

    tool = "restore_configuration"
    snapshot = record.get(side)
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != 1
            or snapshot.get("exists") is not True or not isinstance(snapshot.get("config"), dict)):
        return _tool_error("This dashboard layout snapshot has no restorable layout."), "invalid_request", tool
    if effective_cap(access_key, "cap_lovelace_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    url_path = snapshot.get("url_path")
    if url_path is not None and not isinstance(url_path, str):
        return _tool_error("The dashboard layout target is invalid."), "invalid_request", tool
    try:
        current = await async_get_lovelace_config(hass, url_path, storage_only=True)
    except WsDashboardNotFoundError:
        current = None
    except Exception:  # unreadable target is not absence
        return _tool_error("Could not read the current dashboard layout."), "invalid_request", tool
    try:
        target = _dashboard_layout_snapshot(url_path, current)
        digest, fingerprint = content_hash(snapshot), content_hash(target)
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    # A snapshot can hold an active card a person has since removed: putting it back is the same
    # reach as writing it, so it needs the same review set_dashboard_config gives it under Allow.
    active = _active_content(snapshot["config"], current)
    # An administrator's restore is its own review and creates no approval to preview.
    if _restore_ctx.get() is None and (
            refusal := await _dashboard_template_refusal(snapshot["config"], current, hass, data, tool)):
        return refusal

    def diff() -> dict:
        return {"kind": "yaml_diff", **_summary("restore.dashboard_layout", label=url_path or "(default dashboard)"),
                "target": {"type": "dashboard", "id": snapshot["resource_id"], "label": url_path or "(default dashboard)"},
                "before": json.dumps(filter_service_response(current, access_key, hass), default=str) if current else None,
                "after": json.dumps(filter_service_response(snapshot["config"], access_key, hass), default=str)}
    if args.get("snapshot_digest") is None and args.get("target_fingerprint") is None:
        return _tool_success(json.dumps({
            "status": "needs_confirmation", "recovery_id": record["id"], "side": side,
            "snapshot_digest": digest, "target_fingerprint": fingerprint,
            "diff": {**diff(), "reviewed_actions": active} if active else diff(),
        }, default=str)), "allowed", tool
    if args.get("snapshot_digest") != digest or args.get("target_fingerprint") != fingerprint:
        return _tool_error("The selected dashboard snapshot or target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {"recovery_id": record["id"], "side": side,
             "snapshot_digest": digest, "target_fingerprint": fingerprint}
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data, tool_name=tool, args=bound,
        request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(diff, active), review=bool(active),
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(bound, access_key, hass, data)


async def _tool_restore_dashboard_registry(
    args: dict, record: dict[str, Any], side: str, access_key, hass: HomeAssistant, data,
    request_id: str, client_ip: str | None,
) -> tuple[dict, str, str]:
    """Preflight dashboard registry metadata restoration under cap_lovelace_write."""

    tool = "restore_configuration"
    snapshot = record.get(side)
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != 1
            or not isinstance(snapshot.get("resource_id"), str)
            or not isinstance(snapshot.get("exists"), bool)):
        return _tool_error("This dashboard registry snapshot is invalid."), "invalid_request", tool
    if effective_cap(access_key, "cap_lovelace_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    try:
        lookup_key = _dashboard_registry_lookup_key(record, side, snapshot)
        target = await _dashboard_registry_snapshot(hass, lookup_key)
        digest, fingerprint = content_hash(snapshot), content_hash(target)
    except Exception:  # incomplete registry read is not absence
        return _tool_error("Could not read the current dashboard registry."), "invalid_request", tool
    diff = await _dashboard_registry_restore_diff(snapshot, target, hass)
    if args.get("snapshot_digest") is None and args.get("target_fingerprint") is None:
        return _tool_success(json.dumps({
            "status": "needs_confirmation", "recovery_id": record["id"], "side": side,
            "snapshot_digest": digest, "target_fingerprint": fingerprint,
            "diff": diff,
        }, default=str)), "allowed", tool
    if args.get("snapshot_digest") != digest or args.get("target_fingerprint") != fingerprint:
        return _tool_error("The selected dashboard registry snapshot or target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {"recovery_id": record["id"], "side": side,
             "snapshot_digest": digest, "target_fingerprint": fingerprint}
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data, tool_name=tool, args=bound,
        request_id=request_id, client_ip=client_ip, diff=lambda: diff,
        # As an edit does: showing an administrator-only dashboard to everyone is a person's decision.
        review=bool((target.get("dashboard") or {}).get("require_admin")
                    and snapshot.get("exists") and not (snapshot.get("dashboard") or {}).get("require_admin")),
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(bound, access_key, hass, data)


async def _execute_restore_dashboard_registry(args, record, side, snapshot, access_key, hass: HomeAssistant, data):
    """Revalidate and restore one dashboard registry row, recording the inverse."""

    tool = "restore_configuration"
    if effective_cap(access_key, "cap_lovelace_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    if (snapshot.get("schema") != 1 or not isinstance(snapshot.get("resource_id"), str)
            or not isinstance(snapshot.get("exists"), bool)):
        return _tool_error("This dashboard registry snapshot is invalid."), "invalid_request", tool
    key = _dashboard_registry_lookup_key(record, side, snapshot)
    if content_hash(snapshot) != args.get("snapshot_digest"):
        return _tool_error("The selected dashboard registry snapshot changed after approval."), "invalid_request", tool
    try:
        target = await _dashboard_registry_snapshot(hass, key)
    except Exception:  # an unreadable registry is not absence; nothing was dispatched
        return _tool_error("Could not read the current dashboard registry."), "invalid_request", tool
    if content_hash(target) != args.get("target_fingerprint"):
        return _tool_error("The dashboard registry changed after approval."), "invalid_request", tool
    check_request_authority()
    if target == snapshot:
        return _tool_success(json.dumps({"status": "verified", "already_applied": True})), "allowed", tool
    if _restores_to_absent(snapshot, target):
        # Core deletes the stored layout with the row, so the layout gets its own recovery
        # copy first, as delete_dashboard does.
        return await capturing_layout_delete(
            (target.get("dashboard") or {}).get("url_path"),
            lambda: _restore_dashboard_registry_row(record, side, snapshot, key, target, access_key, hass, data),
            access_key=access_key, hass=hass, data=data, tool_name=tool,
        )
    return await _restore_dashboard_registry_row(record, side, snapshot, key, target, access_key, hass, data)


async def _restore_dashboard_registry_row(record, side, snapshot, key, target, access_key, hass: HomeAssistant, data):
    """Restore one registry row under its recovery record, after the caller's target check."""
    tool = "restore_configuration"
    sent = None
    try:
        recovery = data.config_recovery
        resource = f"dashboard_registry:{key}"
        async with recovery.resource(resource):
            rid = await recovery.begin(resource, "dashboard_registry_restore", access_key.id, target, expected=snapshot)
            try:
                await recovery.mark(rid, "dispatching")
                current = await _dashboard_registry_snapshot(hass, key)
                if current != target:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("The dashboard registry changed before restore dispatch."), "invalid_request", tool
                await _check_authority_before_dispatch(recovery, rid)
                if snapshot["exists"]:
                    dashboard = snapshot.get("dashboard")
                    if not isinstance(dashboard, dict):
                        await recovery.mark(rid, "not_applied")
                        return _tool_error("The dashboard snapshot has no registry row."), "invalid_request", tool
                    current_row = target.get("dashboard")
                    metadata = {k: v for k, v in dashboard.items() if k != "id"}
                    if current_row is None:
                        # The stored row already passed Core's url_path rule once, and a
                        # single-word path such as "map" needs this flag to be created again.
                        command, payload = "lovelace/dashboards/create", {**metadata, "allow_single_word": True}
                    else:
                        # Local: optional component, imported only when this path runs.
                        from homeassistant.components.lovelace.const import STORAGE_DASHBOARD_UPDATE_FIELDS
                        fields = {getattr(field, "schema", field) for field in STORAGE_DASHBOARD_UPDATE_FIELDS}
                        command = "lovelace/dashboards/update"
                        payload = {"dashboard_id": current_row["id"], **{k: v for k, v in metadata.items() if k in fields}}
                elif target.get("exists"):
                    row = target.get("dashboard")
                    if not isinstance(row, dict) or not isinstance(row.get("id"), str):
                        await recovery.mark(rid, "not_applied")
                        return _tool_error("The current dashboard identity is incomplete; it was not deleted."), "invalid_request", tool
                    command, payload = "lovelace/dashboards/delete", {"dashboard_id": row["id"]}
                else:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("No dashboard registry change is needed."), "invalid_request", tool
                sent = rid
                try:
                    result = await async_ws_command(hass, command, payload)
                except WsDispatchError as exc:
                    if dashboard_registry_refused(exc):
                        await recovery.mark(rid, "not_applied", error="command_rejected")
                        return _tool_error(f"Home Assistant refused the dashboard restore; nothing was changed: {exc}"), "invalid_request", tool
                    await recovery.mark(rid, "unknown", error="command_rejected")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": "Dashboard registry restore outcome is uncertain; inspect configuration recovery before retrying.",
                    }), "invalid_request", tool
                observed = await _dashboard_registry_snapshot(hass, key)
                same = (observed.get("exists") == snapshot["exists"] and
                        (not snapshot["exists"] or all(
                            observed.get("dashboard", {}).get(field) == snapshot["dashboard"].get(field)
                            for field in ("url_path", "title", "icon", "show_in_sidebar", "require_admin")
                            if field in snapshot["dashboard"]
                        )))
                if not same:
                    await recovery.mark(rid, "partial", observed=observed)
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Dashboard registry readback differs; do not retry automatically.",
                    }), "invalid_request", tool
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed))
                await recovery.set_source(rid, observed)
                return _tool_success(json.dumps({
                    "status": "verified", "recovery_id": rid, "dashboard": result,
                }, default=str)), "allowed", tool
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # keep uncertain outcome in the recovery store
        return _recovery_failure(
            exc, sent, lost="Dashboard registry restore outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", tool


async def _tool_restore_dashboard_resource(
    args: dict, record: dict[str, Any], side: str, access_key, hass: HomeAssistant, data,
    request_id: str, client_ip: str | None,
) -> tuple[dict, str, str]:
    """Preflight a dashboard resource restore under cap_dashboard_resources."""

    tool = "restore_configuration"
    if effective_cap(access_key, "cap_dashboard_resources") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    snapshot = record.get(side)
    if not _valid_snapshot(snapshot):
        return _tool_error("This dashboard resource snapshot is invalid."), "invalid_request", tool
    assert isinstance(snapshot, dict)
    try:
        target = await restore_target(hass, record, side, snapshot)
        digest, fingerprint = content_hash(snapshot), content_hash(target)
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    except Exception:  # an incomplete resource read is not absence
        return _tool_error("Could not read the current dashboard resources."), "invalid_request", tool
    if (refusal := restore_refusal(data, target, snapshot)) is not None:
        return _tool_error(refusal), "denied", tool
    if args.get("snapshot_digest") is None and args.get("target_fingerprint") is None:
        return _tool_success(json.dumps({
            "status": "needs_confirmation", "recovery_id": record["id"], "side": side,
            "snapshot_digest": digest, "target_fingerprint": fingerprint,
            "diff": restore_receipt_diff(target, snapshot),
        }, default=str)), "allowed", tool
    if args.get("snapshot_digest") != digest or args.get("target_fingerprint") != fingerprint:
        return _tool_error("The selected dashboard resource snapshot or target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {"recovery_id": record["id"], "side": side,
             "snapshot_digest": digest, "target_fingerprint": fingerprint}
    blocked = await _gate(
        "cap_dashboard_resources", access_key, hass, data, tool_name=tool, args=bound,
        request_id=request_id, client_ip=client_ip, diff=lambda: restore_receipt_diff(target, snapshot),
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(bound, access_key, hass, data)


async def _tool_restore_energy_configuration(
    args: dict, record: dict[str, Any], side: str, access_key, hass: HomeAssistant, data,
    request_id: str, client_ip: str | None,
) -> tuple[dict, str, str]:
    """Preflight an Energy restore and bind its live target into Phoenix approval."""

    tool = "restore_configuration"
    if effective_cap(access_key, "cap_energy_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    selected = record.get(side)
    if not isinstance(selected, dict):
        return _tool_error("The selected Energy recovery side is unavailable."), "invalid_request", tool
    try:
        validate_energy_recovery_snapshot(selected)
        validate_energy_recovery_scope(selected, access_key, hass)
        target = await energy_recovery_target(hass)
        digest = content_hash(selected)
        fingerprint = content_hash(target)
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    except Exception:  # malformed persisted snapshots fail closed
        return _tool_error("Energy recovery target is not usable."), "invalid_request", tool
    if args.get("snapshot_digest") is None and args.get("target_fingerprint") is None:
        return _tool_success(json.dumps({
            "status": "needs_confirmation", "recovery_id": record["id"], "side": side,
            "snapshot_digest": digest, "target_fingerprint": fingerprint,
            "diff": energy_recovery_diff(
                target, selected, side, access_key, hass,
            ),
        }, default=str)), "allowed", tool
    if args.get("snapshot_digest") != digest or args.get("target_fingerprint") != fingerprint:
        return _tool_error("The selected Energy snapshot or target changed; request a fresh restore receipt."), "invalid_request", tool
    bound = {
        "recovery_id": record["id"], "side": side,
        "snapshot_digest": digest, "target_fingerprint": fingerprint,
    }
    blocked = await _gate(
        "cap_energy_write", access_key, hass, data,
        tool_name=tool, args=bound, request_id=request_id, client_ip=client_ip,
        diff=lambda: energy_recovery_diff(
            target, selected, side, access_key, hass,
        ),
    )
    if blocked is not None:
        return blocked
    return await _execute_restore_configuration(bound, access_key, hass, data)


@write_boundary
async def _execute_restore_configuration(
    args: dict, access_key, hass: HomeAssistant, data
) -> tuple[dict, str, str]:
    """Revalidate owner, snapshot digest and target fingerprint after approval.

    Then run the adapter for the snapshot type (Energy, blueprint, dashboard
    layout, registry or resource, Template).
    """
    tool = "restore_configuration"
    record = data.config_recovery.get(str(args.get("recovery_id") or ""))
    if not _may_restore_record(record, access_key):
        return _tool_error("Configuration recovery record not found."), "not_found", tool
    assert record is not None
    if record.get("phase") in ("prepared", "dispatching", "partial", "unknown") and recovery_resolution.get() != record["id"]:
        return _tool_error("Resolve the recovery request in Approvals before restoring this record."), "invalid_request", tool
    side = args.get("side")
    if side not in ("before", "source"):
        return _tool_error("side must be 'before' or 'source'."), "invalid_request", tool
    selected = record.get(side)
    if isinstance(selected, dict) and selected.get("snapshot_type") == "energy_preferences":

        if effective_cap(access_key, "cap_energy_write") == "deny":
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
        started = False
        try:
            validate_energy_recovery_snapshot(selected)
            validate_energy_recovery_scope(selected, access_key, hass)
            if content_hash(selected) != args.get("snapshot_digest"):
                return _tool_error("The selected Energy recovery snapshot changed after approval."), "invalid_request", tool
            if content_hash(await energy_recovery_target(hass)) != args.get("target_fingerprint"):
                return _tool_error("The Energy target changed after approval."), "invalid_request", tool
            check_request_authority()
            started = True
            return await restore_energy_configuration(selected, access_key, hass, data)
        except ConfigurationRecoveryError as exc:
            return _tool_error(str(exc)), "invalid_request", tool
        except Exception as exc:  # family adapter owns the recovery outcome
            return _restore_failed("Energy restoration failed", started, exc), "invalid_request", tool
    if isinstance(selected, dict) and (adapter := RECOVERY_ADAPTERS.get(str(selected.get("snapshot_type")))):
        if _adapter_denied(adapter, access_key):
            return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
        return await adapter.execute(args, record, side, selected, access_key, hass, data)
    if isinstance(selected, dict) and selected.get("snapshot_type") in ("authored_file", "yaml_file"):
        return _tool_error(_FILE_RECORD_REFUSED), "invalid_request", tool
    if isinstance(selected, dict) and selected.get("snapshot_type") in ("statistic_rows", "statistic_state"):
        return _tool_error(
            "Statistics repairs are restored by an administrator from Changes, not with this tool."
        ), "invalid_request", tool
    if isinstance(selected, dict) and selected.get("snapshot_type") == "blueprint_source":
        return await _execute_restore_blueprint_configuration(args, record, side, selected, access_key, hass, data)
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_layout":
        return await _execute_restore_dashboard_layout(args, record, side, selected, access_key, hass, data)
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_registry":
        return await _execute_restore_dashboard_registry(args, record, side, selected, access_key, hass, data)
    if isinstance(selected, dict) and selected.get("snapshot_type") == "dashboard_resource":
        return await execute_restore(
            record, side, selected, snapshot_digest=args.get("snapshot_digest"),
            target_fingerprint=args.get("target_fingerprint"), access_key=access_key, hass=hass, data=data,
        )
    if effective_cap(access_key, "cap_helper_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    started = False
    try:

        selected = _selected_template_snapshot(record, side)
        await async_import_template_flow(hass)
        validate_snapshot(selected)
        validate_restore_scope(selected, access_key, hass)
        if content_hash(selected) != args.get("snapshot_digest"):
            return _tool_error("The selected recovery snapshot changed after approval."), "invalid_request", tool
        if content_hash(_template_record_target(record, side, hass)) != args.get("target_fingerprint"):
            return _tool_error("The Template target changed after approval."), "invalid_request", tool
        current_entry = hass.config_entries.async_get_entry(selected["entry_id"])
        action = "settings" if current_entry is not None else "create"
        context = _enforce_helper_rule_context(
            args, access_key, hass, data, [selected["entities"][0]["entity_id"]],
            action=action,
        )
        if isinstance(context, tuple):
            return context
        check_request_authority()
        started = True
        return await restore_template(
            selected, access_key, hass, data, rule_fingerprint=args.get(_HELPER_RULE_FINGERPRINT),
        )
    except PermissionError:
        return _tool_error("Forbidden."), "denied", tool
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    except Exception as exc:  # restoration adapter owns the detailed recovery receipt
        return _restore_failed("Template restoration failed", started, exc), "invalid_request", tool


def _restore_failed(summary: str, started: bool, exc: Exception) -> dict:
    """A restore that raised: uncertain once its adapter was entered, as it may have written.

    The cause is logged without its text, as the agent is told only ``summary``.
    """
    log_internal_failure(_LOGGER, "restore_configuration", exc)
    message = f"{summary}; inspect Home Assistant and configuration recovery before retrying."
    return _tool_uncertain({"status": "unknown", "retry_safe": False, "message": message}) if started else _tool_error(message)


async def _execute_restore_blueprint_configuration(args, record, side, snapshot, access_key, hass: HomeAssistant, data):
    """Restore blueprint source only through HA's validated blueprint commands."""

    tool = "restore_configuration"
    domain, path = snapshot.get("domain"), snapshot.get("path")
    denied = _blueprint_denied(access_key, {"domain": domain}, tool)
    if denied is not None:
        return denied
    if (snapshot.get("schema") != 1 or domain not in ("automation", "script")
            or not isinstance(path, str) or type(snapshot.get("exists")) is not bool
            or snapshot.get("exists") != isinstance(snapshot.get("content"), str)):
        return _tool_error("The selected blueprint snapshot is incomplete."), "invalid_request", tool
    resolved = await hass.async_add_executor_job(_resolve_blueprint_path, hass, domain, path)
    if resolved is None or resolved[1] != path:
        return _tool_error("The blueprint target is outside its current write jail."), "invalid_request", tool
    if snapshot["exists"] and (name_error := _blueprint_save_name_error(path)) is not None:
        return _tool_error(name_error), "invalid_request", tool
    target_path = resolved[0]
    recovery = data.config_recovery
    resource = f"blueprint:{domain}/{path}"
    sent = None
    try:
        if content_hash(snapshot) != args.get("snapshot_digest"):
            return _tool_error("The selected blueprint snapshot changed after approval."), "invalid_request", tool
        expected_source = await hass.async_add_executor_job(_canonical_blueprint_source, domain, snapshot["content"]) if snapshot["exists"] else None
        async with recovery.resource(resource):
            before_text = await _read_blueprint_source(hass, target_path)
            before = _blueprint_recovery_snapshot(domain, path, before_text)
            if content_hash(before) != args.get("target_fingerprint"):
                return _tool_error("The blueprint target changed after approval."), "invalid_request", tool
            rid = await recovery.begin(resource, tool, access_key.id, before, source=snapshot, expected=snapshot)
            try:
                await recovery.mark(rid, "dispatching")
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                if snapshot["exists"]:
                    await async_ws_command(hass, "blueprint/save", {
                        "domain": domain, "path": path, "yaml": snapshot["content"],
                        "allow_override": before_text is not None,
                    })
                elif before_text is not None:
                    await async_ws_command(hass, "blueprint/delete", {"domain": domain, "path": path})
                observed = await _read_blueprint_source(hass, target_path)
                if observed != expected_source:
                    await recovery.mark(rid, "partial", observed_hash=content_hash(observed or ""))
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Blueprint restore was submitted but readback differs; do not retry automatically.",
                    }), "invalid_request", tool
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed or ""))
                await recovery.set_source(rid, _blueprint_recovery_snapshot(domain, path, observed))
                await _record_version(
                    data, access_key, resource_type="blueprint", resource_id=f"{domain}/{path}",
                    action="edit" if observed is not None else "delete",
                    before=_version_content_payload(before_text) if before_text is not None else None,
                    after=_version_content_payload(observed) if observed is not None else None,
                    alias=path,
                )
                return _tool_success(json.dumps({
                    "status": "verified", "recovery_id": rid,
                    **({"note": _BLUEPRINT_RERENDERED_NOTE} if expected_source != snapshot.get("content") else {}),
                })), "allowed", tool
            except WsDispatchError as exc:
                if isinstance(exc.__cause__, BlueprintInUse):
                    # Core checks use before it removes the file, so nothing was deleted.
                    await recovery.mark(rid, "not_applied", error="blueprint_in_use")
                    return _tool_refused_before_write(
                        "The blueprint is in use, so Home Assistant refused to delete it and nothing was changed."
                    ), "invalid_request", tool
                await recovery.mark(rid, "unknown", outcome="blueprint_ws_failed")
                return _tool_uncertain({
                    "status": "unknown", "recovery_id": rid,
                    "message": "Blueprint restore outcome is unknown; inspect before any retry.",
                }), "invalid_request", tool
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # records remain unresolved if verification fails
        return _recovery_failure(
            exc, sent, lost="Blueprint restoration failed; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", tool


async def _execute_restore_dashboard_layout(args, record, side, snapshot, access_key, hass: HomeAssistant, data):
    """Recheck the live dashboard and delegate to its locked layout adapter."""

    tool = "restore_configuration"
    if effective_cap(access_key, "cap_lovelace_write") == "deny":
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    if (snapshot.get("schema") != 1 or snapshot.get("exists") is not True
            or not isinstance(snapshot.get("config"), dict)):
        return _tool_error("This dashboard layout snapshot has no restorable layout."), "invalid_request", tool
    url_path = snapshot.get("url_path")
    if url_path is not None and not isinstance(url_path, str):
        return _tool_error("The dashboard layout target is invalid."), "invalid_request", tool
    started = False
    try:
        if content_hash(snapshot) != args.get("snapshot_digest"):
            return _tool_error("The selected dashboard snapshot changed after approval."), "invalid_request", tool
        try:
            before = await async_get_lovelace_config(hass, url_path, storage_only=True)
        except WsDashboardNotFoundError:
            before = None
        target = _dashboard_layout_snapshot(url_path, before)
        if content_hash(target) != args.get("target_fingerprint"):
            return _tool_error("The dashboard layout changed after approval."), "invalid_request", tool
        check_request_authority()
        started = True
        result = await _recoverable_dashboard_save(
            url_path=url_path, before=before, after=snapshot["config"],
            access_key=access_key, hass=hass, data=data, return_result=True,
        )
        if result is None or result[1] != "allowed":
            return result or (_tool_error("Dashboard layout restore was not applied."), "invalid_request", tool)
        if json.loads(result[0]["content"][0]["text"]).get("status") != "verified":
            return result
        await _record_version(
            data, access_key, resource_type="dashboard", resource_id=snapshot["resource_id"],
            action="edit", before=before, after=snapshot["config"],
            alias=url_path or "(default)",
        )
        return result
    except ConfigurationRecoveryError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    except Exception as exc:  # owning adapter keeps uncertain status in recovery
        return _restore_failed("Dashboard layout restore failed", started, exc), "invalid_request", tool
