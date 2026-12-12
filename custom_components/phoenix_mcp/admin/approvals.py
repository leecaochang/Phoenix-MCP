"""Admin approval views: review, approval, rejection and execution of held actions."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import hmac
import json
import logging
from typing import TYPE_CHECKING, Any, NamedTuple

from aiohttp import web
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from ..approval_secret import (
    SECRET_VALUE_CONTROL, SECRET_VALUE_FIELD, SECRET_VALUE_MISSING, SECRET_VALUE_TOO_LONG, needs_secret_value,
    secret_value_error, supplied_secret_value,
)
from ..approvals import (
    REASON_ACCESS_KEY_INACTIVE, REASON_ACCESS_KEY_ROTATED, REASON_ADMIN_CANCELLED,
    REASON_CAPABILITY_DENIED, REASON_EXECUTION_INTERRUPTED, REASON_HEALTH_DISABLED, REASON_HEALTH_GRANT_ENDING,
    REASON_KILL_SWITCH,
    REASON_OAUTH_SIGN_IN_ENDED, STATUS_APPROVED, STATUS_CANCELLED, STATUS_EXPIRED, STATUS_FAILED, STATUS_PENDING,
    async_clear_execution_marker, async_mark_execution_started, audit_closed_approvals, credential_generation,
    async_update_approval_status, create_approval_notification, dismiss_approval_notification,
    fire_approval_claim_event, fire_approval_resolved_event, get_approval, list_approvals,
)
from ..agent_turn import agent_outcome_text
from ..audit import Outcome
from ..capability import effective_cap
from ..config_reconciliation import (
    acknowledge_recovery, execute_recovery_approval, is_recovery_approval,
)
from ..config_recovery import ConfigurationRecoveryError, recovery_error_key, recovery_error_params
from ..access_key_store import is_health
from ..const import (
    DOMAIN, HEALTH_EXECUTION_MARGINS, HEALTH_GRANT_EXECUTION_MARGIN_SECONDS, HEALTH_KEY_PREFIX, MAX_BATCH_APPROVALS,
    RULE_CONFIRM_CAP,
)
from ..data import PhoenixData
from ..durable_storage import DurableStorageError
from ..household_authority import household_scope
from ..mcp_transport import _log_dispatch_task_error
from ..request_authority import (
    AuthorityChangedError, RequestAuthority, check_request_authority, policy_version,
    request_authority,
)
from ..tool_common import RefusedBeforeWrite, UncertainOutcome, _tool_refused_before_write
from ..tool_dispatch import ExecutorNotRegistered, async_execute_approved_tool
from ..tools.restore import _restore_access_key
from ..view_base import PhoenixView, _err
from .common import _ok, _parse_pagination, _read_body, require_admin

if TYPE_CHECKING:
    from homeassistant.auth.models import User

    from ..access_key_store import AccessKeyRecord, GlobalSettings
    from ..approvals import PendingApproval

_LOGGER = logging.getLogger(__name__)


def _panel_row(row: dict, data: PhoenixData) -> dict:
    """An approval as the panel reads it, from its ``to_dict``.

    in_progress rides the row rather than only the claim EVENT, so a page loaded or reopened
    while an approve runs still renders it as non-actionable. A marker with no live claim
    counts too: Approve refuses it until recovery closes it.
    """
    return {**row, "in_progress": row["id"] in data.approvals_in_progress or bool(row["execution_started_at"])}


class PhoenixAdminApprovalsView(PhoenixView):
    """GET /api/phoenix-mcp/admin/approvals - list approvals, optionally filtered by status/access key."""

    url = "/api/phoenix-mcp/admin/approvals"
    name = "api:phoenix-mcp:admin:approvals"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:

        rid = request["phoenix_mcp_rid"]
        hass = self.hass
        data: PhoenixData = hass.data[DOMAIN]
        status = request.query.get("status")
        access_key_id = request.query.get("access_key_id")
        paged = _parse_pagination(request, rid, default_limit=50, max_limit=500)
        if isinstance(paged, web.Response):
            return paged
        limit, offset = paged
        records = list_approvals(data.store, status=status, access_key_id=access_key_id)
        total = len(records)
        # Approved and running (a Zigbee mesh scan takes minutes): still pending until its outcome
        # is saved, but nothing waits on the administrator, so the toolbar badge leaves it out.
        in_progress = sum(1 for record in records if record.status == STATUS_PENDING and (
            record.id in data.approvals_in_progress or record.execution_started_at is not None))
        records = records[offset:offset + limit]
        # Redaction reads every queued argument a key chose, for a whole page of rows.
        rows = await hass.async_add_executor_job(lambda: [r.to_dict() for r in records])
        return _ok({
            "approvals": [_panel_row(row, data) for row in rows],
            "total": total,
            "in_progress": in_progress,
            "limit": limit,
            "offset": offset,
        }, request_id=rid)


class PhoenixAdminApprovalView(PhoenixView):
    """GET / DELETE /api/phoenix-mcp/admin/approvals/{approval_id}.

    DELETE is an alias for reject with reason 'admin_cancelled'.
    """

    url = "/api/phoenix-mcp/admin/approvals/{approval_id}"
    name = "api:phoenix-mcp:admin:approval"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request, approval_id: str) -> web.Response:

        rid = request["phoenix_mcp_rid"]
        hass = self.hass
        data: PhoenixData = hass.data[DOMAIN]
        record = get_approval(data.store, approval_id)
        if record is None:
            return _err("not_found", "Approval not found.", 404, rid, key="approvalNotFound")
        body = _panel_row(record.to_dict(), data)
        if (outcome := agent_outcome_text(record)) is not None:
            # What the agent that asked hears once it is decided, word for word: Agent Chat passes it on
            # for a fix its turn did not wait for (a Health plan's).
            body["agent_outcome"] = outcome
        return _ok(body, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request, approval_id: str) -> web.Response:

        return await _resolve_approval(
            self.hass, request, approval_id,
            terminal_status="cancelled",
            auto_reason=REASON_ADMIN_CANCELLED,
        )


class PhoenixAdminApprovalApproveView(PhoenixView):
    """POST /api/phoenix-mcp/admin/approvals/{approval_id}/approve."""

    url = "/api/phoenix-mcp/admin/approvals/{approval_id}/approve"
    name = "api:phoenix-mcp:admin:approval_approve"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, approval_id: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        # Only a request that asks for a value takes one; it reaches the executor and nothing else.
        secret_value = body.get(SECRET_VALUE_FIELD) if isinstance(body, dict) else None
        return await _approve_approval(self.hass, request, approval_id, secret_value=secret_value)


class PhoenixAdminApprovalBatchApproveView(PhoenixView):
    """POST /api/phoenix-mcp/admin/approvals/batch/approve.

    Each id goes through ``_approve_approval``, equivalent to clicking Approve for each. Stops
    at the first failure, as HA writes are not transactional and likely failures are
    systematic; the rest stay pending and individually approvable. With ``continue_on_failure``
    (a Health plan, whose fixes are independent) every id is tried and ``failures`` lists each
    one that did not apply; ``failed`` is still the first of them.
    """

    url = "/api/phoenix-mcp/admin/approvals/batch/approve"
    name = "api:phoenix-mcp:admin:approval_batch_approve"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        ids = body.get("approval_ids") if isinstance(body, dict) else None
        if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
            return _err(
                "invalid_request", "approval_ids must be a non-empty array of strings.", 400, rid,
                key="approvalIdsNonEmpty",
            )
        if len(ids) != len(set(ids)):
            # The second attempt at a duplicate would hit the in-progress claim
            # or the already-terminal branch and be reported as a failure,
            # halting the batch on the caller's own typo.
            return _err(
                "invalid_request", "approval_ids must not repeat an id.", 400, rid,
                key="approvalIdsUnique",
            )
        carry_on = body.get("continue_on_failure", False)
        if not isinstance(carry_on, bool):
            return _err(
                "invalid_request", "continue_on_failure must be true or false.", 400, rid,
                key="approvalBatchContinueBoolean",
            )
        if len(ids) > MAX_BATCH_APPROVALS:
            return _err(
                "invalid_request",
                f"A batch may hold at most {MAX_BATCH_APPROVALS} approvals.",
                400, rid,
                key="approvalBatchMaximum", params={"max": MAX_BATCH_APPROVALS},
            )

        # Read before the approvals run: an unload meanwhile must not cost the batch's audit row.
        data: PhoenixData = self.hass.data[DOMAIN]
        applied: list[dict] = []
        failures: list[dict] = []
        remaining: list[str] = []
        for index, approval_id in enumerate(ids):
            response = await _approve_approval(self.hass, request, approval_id)
            try:
                parsed = json.loads(response.text or "{}")
            except ValueError:  # pragma: no cover - _ok/_err always emit JSON
                parsed = {}
            # A 200 is not sufficient: an executor that returned isError finalizes
            # the record as failed/execution_failed and still answers 200, and
            # treating that as applied would report a failed write as a success.
            if response.status == 200 and parsed.get("status") == "approved":
                applied.append({"approval_id": approval_id, "tool_name": parsed.get("tool_name")})
                continue
            failure: dict = {
                "approval_id": approval_id,
                "tool_name": parsed.get("tool_name"),
                "status": response.status,
                "error": parsed.get("error") or parsed.get("closure_reason") or "failed",
                "message": parsed.get("message"),
            }
            if parsed.get("message_key"):
                failure["message_key"] = parsed["message_key"]
                if parsed.get("message_params"):
                    failure["message_params"] = parsed["message_params"]
            failures.append(failure)
            if carry_on:
                continue
            # Everything from here on is untouched and still pending.
            remaining = ids[index + 1:]
            break
        first = failures[0] if failures else None

        user = request[KEY_HASS_USER]
        data.audit.record(
            request_id=rid,
            access_key_id="admin",
            access_key_name=f"admin:{user.id}",
            method="approval/batch_approve",
            resource=f"approvals:{len(ids)}",
            outcome="allowed" if first is None else "denied",
            client_ip="",
            settings=data.store.get_settings(),
            payload={
                "requested": len(ids),
                "applied": len(applied),
                "failed": len(failures),
                "stopped_at": first["approval_id"] if first and not carry_on else None,
            },
        )
        return _ok(
            {"applied": applied, "failed": first, "remaining": remaining,
             **({"failures": failures} if carry_on else {})},
            request_id=rid,
        )


class PhoenixAdminApprovalRejectView(PhoenixView):
    """POST /api/phoenix-mcp/admin/approvals/{approval_id}/reject."""

    url = "/api/phoenix-mcp/admin/approvals/{approval_id}/reject"
    name = "api:phoenix-mcp:admin:approval_reject"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, approval_id: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        reason = body.get("reason") if isinstance(body, dict) else None
        if reason is not None and not isinstance(reason, str):
            return _err(
                "invalid_request", "reason must be a string.", 400, rid,
                key="approvalReasonString",
            )
        return await _resolve_approval(
            self.hass, request, approval_id,
            terminal_status="rejected",
            # Spaces alone say nothing, so they reject plainly instead of asking for a modification.
            auto_reason=reason.strip() or None if reason else None,
        )


async def _resolve_approval(
    hass: HomeAssistant,
    request: web.Request,
    approval_id: str,
    *,
    terminal_status: str,
    auto_reason: str | None,
) -> web.Response:
    """Reject or cancel a pending approval. Idempotent on already-resolved records."""

    rid = request["phoenix_mcp_rid"]
    data: PhoenixData = hass.data[DOMAIN]
    user = request[KEY_HASS_USER]
    async with data.store.async_lock:
        record = get_approval(data.store, approval_id)
        if record is None:
            return _err("not_found", "Approval not found.", 404, rid, key="approvalNotFound")
        if record.is_terminal():
            return _ok(record.to_dict(), request_id=rid)
        if approval_id in data.approvals_in_progress:
            return _err(
                "conflict", "Approval is already being processed.", 409, rid,
                key="approvalProcessing",
            )
        if record.execution_started_at is not None:
            return _err(
                "conflict",
                "A previous attempt may already have applied. Check the result "
                "before changing or retrying this approval.",
                409, rid,
                key="approvalExecutionInterrupted",
            )
        # An overdue record has already timed out, as Approve and the sweep
        # treat it, so it closes as expired rather than as the operator's choice.
        if record.expires_at <= utcnow():
            terminal_status = STATUS_EXPIRED
            auto_reason = None
        if terminal_status == "rejected" and is_recovery_approval(record, data):
            try:
                await acknowledge_recovery(record, user.id, hass, data, rejected=True)
            except ConfigurationRecoveryError as exc:
                return _err("conflict", str(exc), 409, rid, key=recovery_error_key(str(exc)),
                            params=recovery_error_params(str(exc)))
        try:
            updated = await async_update_approval_status(
                data.store,
                approval_id,
                status=terminal_status,
                approved_by_user_id=None if terminal_status == STATUS_EXPIRED else user.id,
                closure_reason=auto_reason,
            )
        except DurableStorageError:
            _LOGGER.exception("Could not save the decision on approval %s", approval_id)
            return _err(
                "service_unavailable", "The decision could not be saved, so the request is still pending. Try again.",
                503, rid, key="approvalDecisionNotSaved",
            )
    if updated is None:
        return _err("not_found", "Approval not found.", 404, rid, key="approvalNotFound")
    dismiss_approval_notification(hass, approval_id)
    fire_approval_resolved_event(hass, updated)
    if terminal_status == STATUS_EXPIRED:
        # Timed out, not decided: the row joins the request that queued it.
        audit_closed_approvals(data.audit, data.store.get_settings(), [updated])
        return _ok(updated.to_dict(), request_id=rid)
    data.audit.record(
        request_id=rid,
        access_key_id="admin",
        access_key_name=f"admin:{user.id}",
        method=f"approval/{terminal_status}",
        resource=f"approval:{updated.tool_name}:{approval_id}",
        outcome="denied",
        client_ip="",
        settings=data.store.get_settings(),
        payload={"approval_id": approval_id},
    )
    return _ok(updated.to_dict(), request_id=rid)


class _ClosedApproval(NamedTuple):
    """A request closed under the lock, announced once the lock is released."""

    record: PendingApproval | None
    response: web.Response


@dataclass
class _ApprovalAttempt:
    """One approve request once its record has been read under the store lock.

    ``resolved`` is what the ``finally`` of ``_run_claimed_approval`` reads: while it is False
    the surfaces are told the claim was released and a pending record is offered again.
    """

    hass: HomeAssistant
    data: PhoenixData
    rid: str
    user: User
    approval_id: str
    record: PendingApproval
    settings: GlobalSettings
    recovery_request: bool
    resolved: bool = False
    # The value the approver typed for a request that asks for one; never stored or shown.
    secret_value: str | None = field(default=None, repr=False)

    def record_admin_lifecycle(
        self,
        method: str,
        *,
        outcome: Outcome,
        reason: str | None = None,
    ) -> None:
        self.data.audit.record(
            request_id=self.rid,
            access_key_id="admin",
            access_key_name=f"admin:{self.user.id}",
            method=method,
            resource=f"approval:{self.record.tool_name}:{self.approval_id}",
            outcome=outcome,
            client_ip="",
            settings=self.settings,
            payload={"approval_id": self.approval_id, **({"reason": reason} if reason else {})},
            ha_user_id=self.user.id,
        )

    def record_for_request(self, method: str, *, outcome: Outcome, payload: dict[str, Any]) -> None:
        """Audit what became of the approved action under the request that queued it.

        The approving administrator's request is named in the payload; its own row is
        ``approval/approved``.
        """
        record = self.record
        self.data.audit.record(
            request_id=record.request_id or self.rid,
            access_key_id=record.access_key_id,
            access_key_name=record.access_key_name,
            method=method,
            resource=f"approval:{record.tool_name}:{self.approval_id}",
            outcome=outcome,
            client_ip="",
            settings=self.settings,
            payload={"approval_id": self.approval_id, "admin_request_id": self.rid, **payload},
            ha_user_id=record.ha_user_id,
            oauth_app=record.oauth_app,
            provider_model=record.provider_model,
        )


def _refuse_unclaimable_record(attempt: _ApprovalAttempt) -> web.Response | None:
    """Answer a record this request cannot claim, or None. Caller holds ``store.async_lock``."""
    record, rid = attempt.record, attempt.rid
    if record.is_terminal():
        return _ok(record.to_dict(), request_id=rid)

    if attempt.approval_id in attempt.data.approvals_in_progress:
        return _err(
            "conflict", "Approval is already being processed.", 409, rid,
            key="approvalProcessing",
        )

    # Persist the claim under the lock before dispatch, and add the in-memory claim only
    # after it lands, so a stop or crash leaves a trace and an unwritable store fails
    # closed.
    #
    # A marker already on the record means an earlier attempt never reported back.
    # Refuse rather than overwrite that evidence; only recovery resolves these.
    if record.execution_started_at is not None:
        return _err(
            "conflict",
            "A previous attempt may already have applied. Check the result "
            "before changing or retrying this approval.",
            409, rid,
            key="approvalExecutionInterrupted",
        )
    return None


def _ended_credential(record: PendingApproval, access_key: AccessKeyRecord, data: PhoenixData) -> str | None:
    """The closure reason when the secret or OAuth sign-in that queued ``record`` has ended, else None.

    A record without these fields (queued by a raw key, or saved before they existed) is the key's own.
    """
    generation = record.credential_generation
    if generation is not None and not hmac.compare_digest(generation, credential_generation(access_key)):
        return REASON_ACCESS_KEY_ROTATED
    if record.sign_in_id is not None and not data.oauth_grants.is_live(record.sign_in_id, access_key):
        return REASON_OAUTH_SIGN_IN_ENDED
    return None


async def _close_overdue(attempt: _ApprovalAttempt) -> _ClosedApproval | None:
    """Close a request past its expiry, else None. Caller holds ``store.async_lock``."""
    if attempt.record.expires_at > utcnow():
        return None
    closed_record = await async_update_approval_status(attempt.data.store, attempt.approval_id, status=STATUS_EXPIRED)
    return _ClosedApproval(closed_record, _err(
        "conflict", "This request expired before it was approved, so nothing was run.", 409, attempt.rid,
        key="approvalExpired",
    ))


async def _close_without_authority(
    attempt: _ApprovalAttempt, access_key: AccessKeyRecord | None,
) -> _ClosedApproval | None:
    """Close a request its key, credential, sign-in, capability, the kill switch or Health turned off no
    longer allows, else None.

    Caller holds ``store.async_lock``.
    """
    data, approval_id, user = attempt.data, attempt.approval_id, attempt.user
    record, recovery_request, rid = attempt.record, attempt.recovery_request, attempt.rid
    if access_key is None or not access_key.is_valid():
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_CANCELLED,
            approved_by_user_id=user.id,
            closure_reason=REASON_ACCESS_KEY_INACTIVE,
        )
        return _ClosedApproval(closed_record, _err(
            "not_found", "Access key no longer active.", 404, rid,
            key="approvalAccessKeyInactive",
        ))
    if is_health(access_key) and access_key.expires_at is not None and (
            access_key.expires_at - utcnow()).total_seconds() < HEALTH_EXECUTION_MARGINS.get(
                record.tool_name, HEALTH_GRANT_EXECUTION_MARGIN_SECONDS):
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_CANCELLED,
            approved_by_user_id=user.id,
            closure_reason=REASON_HEALTH_GRANT_ENDING,
        )
        return _ClosedApproval(closed_record, _err(
            "conflict", "Health access ends too soon to start this safely, so nothing was run.", 409, rid,
            key="approvalHealthEnding",
        ))
    ended = None if recovery_request else _ended_credential(record, access_key, data)
    if ended is not None:
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_CANCELLED,
            approved_by_user_id=user.id,
            closure_reason=ended,
        )
        return _ClosedApproval(closed_record, _err(
            "not_found", "The credential that asked for this has ended, so nothing was run.", 404, rid,
            key="approvalCredentialEnded",
        ))
    if not recovery_request and record.cap_name != RULE_CONFIRM_CAP and effective_cap(access_key, record.cap_name) == "deny":
        # The Confirm guardrail's sentinel cap is re-evaluated by its executor instead.
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_FAILED,
            approved_by_user_id=user.id,
            closure_reason=REASON_CAPABILITY_DENIED,
        )
        return _ClosedApproval(closed_record, _err(
            "forbidden", "Capability is now denied for this access key.", 403, rid,
            key="approvalCapabilityDenied",
        ))
    if attempt.settings.kill_switch and not recovery_request:
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_CANCELLED,
            approved_by_user_id=user.id,
            closure_reason=REASON_KILL_SWITCH,
        )
        return _ClosedApproval(closed_record, _err(
            "service_unavailable", "Kill switch engaged.", 503, rid,
            key="killSwitchEngaged",
        ))
    if is_health(access_key) and not attempt.settings.health_enabled and not recovery_request:
        # Turning Health off ends its grants in the background; a fix approved meanwhile never runs.
        closed_record = await async_update_approval_status(
            data.store, approval_id,
            status=STATUS_CANCELLED,
            approved_by_user_id=user.id,
            closure_reason=REASON_HEALTH_DISABLED,
        )
        return _ClosedApproval(closed_record, _err(
            "conflict", "Health Checkup is disabled in Settings.", 409, rid,
            key="healthDisabled",
        ))
    return None


def _announce_closed_approval(attempt: _ApprovalAttempt, closed: _ClosedApproval) -> web.Response:
    """Tell the surfaces and the audit a request closed. Runs after the lock is released.

    Expiry or lost authority closed it, not the administrator, so its row joins the request that queued it.
    """
    hass, approval_id = attempt.hass, attempt.approval_id
    if closed.record is None:
        return _err("not_found", "Approval not found.", 404, attempt.rid, key="approvalNotFound")
    dismiss_approval_notification(hass, approval_id)
    fire_approval_resolved_event(hass, closed.record)
    audit_closed_approvals(attempt.data.audit, attempt.settings, [closed.record])
    return closed.response


def _announce_claim(attempt: _ApprovalAttempt) -> None:
    """Audit the durable claim and tell every surface, all before dispatch."""
    hass, approval_id = attempt.hass, attempt.approval_id
    # Persisting the execution marker also persisted approved_at and the approving
    # admin. Mirror that durable decision into the audit ring BEFORE dispatch, so the
    # audit never says consent happened after the side effect.
    try:
        attempt.record_admin_lifecycle("approval/approved", outcome="allowed")

        # Tell every surface the claim landed, BEFORE the execution rather than after
        # it: the resolved event cannot fire until the tool finishes, and until then
        # the panel, Agent Chat and the notification would all still offer Approve and
        # Reject on an approval that is already being acted on. Dismissing the
        # notification here is the same signal for the surface that has no UI state.
        fire_approval_claim_event(hass, approval_id, claimed=True)
        dismiss_approval_notification(hass, approval_id)
    except BaseException:
        # The durable marker still blocks a retry. Release only the local guard
        # because dispatch has not started.
        attempt.data.approvals_in_progress.discard(approval_id)
        raise


async def _execute_for_household(
    record: PendingApproval, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
) -> tuple[dict, str, str]:
    """Run a household request under its original requester's current authority."""
    async with household_scope(hass, user_id=record.ha_user_id):
        try:
            check_request_authority()
        except AuthorityChangedError:
            # This check precedes the executor. A removed or inactive requester
            # cannot have caused effects.
            tool_result = _tool_refused_before_write(
                "Requester authority changed. No action was dispatched.")
            outcome, _resource = "denied", record.tool_name
        else:
            tool_result, outcome, _resource = await async_execute_approved_tool(
                record.tool_name, record.args, access_key, hass, data,
            )
    return tool_result, outcome, _resource


async def _dispatch_approved_action(
    attempt: _ApprovalAttempt, access_key: AccessKeyRecord,
) -> tuple[dict, str, str]:
    """Run the saved action, leaving whatever it raises for the caller to classify."""
    hass, data, record = attempt.hass, attempt.data, attempt.record
    # Approved executors must retain the admitted access key and policy epoch
    # across their own waits, just like ordinary MCP dispatch.
    # The queuing sign-in rides along, so ending it stops the action at its next check.
    authority_ctx = request_authority.set(
        None if attempt.recovery_request else RequestAuthority(
            hass, data, access_key.id, access_key.access_key_hash, oauth_grant_id=record.sign_in_id,
        )
    )
    policy_ctx = policy_version.set(access_key.settings_version)
    try:
        with data.conversations.approval_scope(attempt.approval_id):
            if attempt.recovery_request:
                tool_result, outcome, _resource = await execute_recovery_approval(record, attempt.user, hass, data)
            elif record.household_request:
                tool_result, outcome, _resource = await _execute_for_household(record, access_key, hass, data)
            else:
                with supplied_secret_value(attempt.secret_value):
                    tool_result, outcome, _resource = await async_execute_approved_tool(
                        record.tool_name, record.args, access_key, hass, data,
                    )
    finally:
        policy_version.reset(policy_ctx)
        request_authority.reset(authority_ctx)
    return tool_result, outcome, _resource


def _outcome_not_saved(rid: str) -> web.Response:
    """The answer for an action that ran and whose approval could not take its result.

    Never that the approval is missing or already resolved, which reads as if nothing had run.
    """
    return _err(
        "internal_error",
        "The action finished, but its result could not be saved. Check its effect in "
        "Home Assistant; this approval will not be offered again.",
        500, rid, key="approvalOutcomeNotSaved",
    )


async def _finalize_execution(attempt: _ApprovalAttempt, tool_result: dict, outcome: str) -> web.Response:
    """Save what the executor returned, then announce and audit it.

    Runs inside the try of ``_run_claimed_approval``, whose ``finally`` reads
    ``attempt.resolved``.
    """
    hass, data, approval_id, rid = attempt.hass, attempt.data, attempt.approval_id, attempt.rid
    is_error = bool(tool_result.get("isError"))
    saved_result: dict[str, Any] = {"tool_result": tool_result, "outcome": outcome}
    if isinstance(tool_result, RefusedBeforeWrite):
        # Persisted because the type does not survive storage. Server-owned:
        # executor text cannot set a key at this level.
        saved_result["refused_before_write"] = True
    final_status = STATUS_FAILED if is_error else STATUS_APPROVED
    auto_reason = "execution_failed" if is_error else None
    if isinstance(tool_result, UncertainOutcome):
        auto_reason = REASON_EXECUTION_INTERRUPTED
    audit_outcome: Outcome = "allowed" if final_status == STATUS_APPROVED else "denied"

    def _announce_outcome(saved: PendingApproval) -> None:
        dismiss_approval_notification(hass, approval_id)
        attempt.resolved = True
        fire_approval_resolved_event(hass, saved)
        _record_execution_audit()

    def _record_execution_audit(payload: dict | None = None) -> None:
        attempt.record_for_request(
            "approval/failed" if is_error else "approval/executed", outcome=audit_outcome, payload=payload or {},
        )

    try:
        async with data.store.async_lock:
            updated = await async_update_approval_status(
                data.store, approval_id,
                status=final_status,
                approved_by_user_id=attempt.user.id,
                closure_reason=auto_reason,
                result=saved_result,
            )
    except asyncio.CancelledError:
        # A stopping Home Assistant, as a save finishes its write before it reports the
        # cancellation. A record still marked is left to recovery.
        stored = get_approval(data.store, approval_id)
        if stored is not None and stored.status == final_status:
            _announce_outcome(stored)
        else:
            _record_execution_audit({"finalization": "not_saved", "executor_outcome": outcome})
        raise
    except DurableStorageError:
        # The executor returned, so the outcome is known and only its write failed. The
        # store returned to its marked record, which recovery closes; the surfaces keep
        # their claim, as Approve is refused until then and the audit row holds the result.
        _LOGGER.exception("Could not save the outcome of approval %s", approval_id)
        _record_execution_audit({"finalization": "not_saved", "executor_outcome": outcome})
        return _outcome_not_saved(rid)
    if updated is None:
        _record_execution_audit({
            "finalization": "missing_after_execution",
            "executor_outcome": outcome,
        })
        return _outcome_not_saved(rid)
    if updated.status != final_status:
        _record_execution_audit({
            "finalization": "conflict",
            "stored_status": updated.status,
            "executor_outcome": outcome,
        })
        return _outcome_not_saved(rid)
    _announce_outcome(updated)
    return _ok(updated.to_dict(), request_id=rid)


def _release_claim(attempt: _ApprovalAttempt) -> None:
    """Drop the in-memory claim and put a retryable approval back on the surfaces."""
    hass, data, approval_id = attempt.hass, attempt.data, attempt.approval_id
    data.approvals_in_progress.discard(approval_id)
    if attempt.resolved:
        return
    current = get_approval(data.store, approval_id)
    pending = None if current is None or current.is_terminal() else current
    if pending is not None and pending.execution_started_at is not None:
        # The action may have run. Approve refuses a marked record, so the surfaces
        # keep the claim until recovery closes it and announces the result.
        return
    # A failure with no marker left the record genuinely retryable. The surfaces were
    # told to stop offering it, so they have to be told it is back; leaving them quiet
    # would hide a live approval until the next reload. The notification is recreated
    # for the same reason.
    fire_approval_claim_event(hass, approval_id, claimed=False)
    if pending is not None:
        create_approval_notification(hass, pending)


async def _run_claimed_approval(attempt: _ApprovalAttempt, access_key: AccessKeyRecord) -> web.Response:
    """Dispatch a claimed approval, save its outcome and release the claim, in that order."""
    hass, data, rid = attempt.hass, attempt.data, attempt.rid
    approval_id, user = attempt.approval_id, attempt.user

    # Runs outside the lock so the tool can use it freely. The claim is released in the
    # finally below; whether the approval is OFFERED AGAIN after a failure depends on
    # whether the executor could have applied anything, which is the distinction the two
    # excepts below draw.
    try:
        try:
            tool_result, outcome, _resource = await _dispatch_approved_action(attempt, access_key)
        except ExecutorNotRegistered:
            # The registry lookup raises before any executor is called, so this
            # also proves nothing was dispatched. It has its own exception type
            # because catching bare KeyError would be ambiguous: an executor that
            # raises KeyError internally (a dict lookup on a service response, a
            # missing config key) is indistinguishable from the lookup failing,
            # and a side effect that HAD begun would be re-offered as retryable.
            await async_clear_execution_marker(data.store, approval_id)
            attempt.record_admin_lifecycle(
                "approval/failed",
                outcome="denied",
                reason="executor_missing",
            )
            return _err(
                "invalid_request", "Phoenix MCP can't run this tool from an approval, so nothing was run.", 400, rid,
                key="approvalExecutorMissing",
            )
        except BaseException as exc:
            # BaseException, because a CancelledError would otherwise skip this handler and
            # re-offer a dispatched approval. Anything here may have raised after the side
            # effect applied, so the record resolves as recovery resolves an interrupted
            # one. If persisting that fails, the durable marker blocks a retry until the
            # sweep closes it.
            cancelled = isinstance(exc, asyncio.CancelledError)
            if cancelled:
                _LOGGER.warning(
                    "Approval %s was cancelled mid-execution; it may have applied",
                    approval_id,
                )
            else:
                _LOGGER.exception("Approval execution failed for %s", approval_id)
            # Best-effort during a cancellation: awaiting inside a cancelled task
            # can be interrupted again, and the marker left on disk is the
            # backstop either way (recovery reconciles it, and the marker check
            # refuses any retry before then). So a failure to resolve here
            # degrades to "resolved at the next recovery sweep", never to "offered
            # again".
            try:
                async with data.store.async_lock:
                    interrupted = await async_update_approval_status(
                        data.store, approval_id,
                        status=STATUS_FAILED,
                        approved_by_user_id=user.id,
                        closure_reason=REASON_EXECUTION_INTERRUPTED,
                    )
                attempt.resolved = True
                if interrupted is not None:
                    fire_approval_resolved_event(hass, interrupted)
                attempt.record_for_request(
                    "approval/failed", outcome="denied", payload={"reason": REASON_EXECUTION_INTERRUPTED},
                )
            except BaseException:  # the marker is the backstop
                _LOGGER.exception(
                    "Could not resolve approval %s after a failed execution; the "
                    "recovery will close it as interrupted", approval_id,
                )
            if cancelled:
                # Never swallow a cancellation: the event loop owns it, and
                # returning a response here would report a completed request for
                # a task Home Assistant is tearing down.
                raise
            return _err(
                "internal_error",
                "Execution failed and may have partly applied. This approval was "
                "closed rather than offered again; check the result before retrying.",
                500, rid,
                key="approvalExecutionUncertain",
            )

        return await _finalize_execution(attempt, tool_result, outcome)
    finally:
        _release_claim(attempt)
        if data.health is not None and str(attempt.record.access_key_id).startswith(HEALTH_KEY_PREFIX):
            data.health.after_fix(attempt.record)


def _secret_value_refusal(value: object, rid: str) -> web.Response | None:
    """The 400 for a value the approver supplied that cannot be used; it never echoes the value."""
    problem = secret_value_error(value)
    if problem == SECRET_VALUE_MISSING:
        return _err("invalid_request", "Enter the value this request asks for, then approve it.", 400, rid,
                    key="approvalSecretValueMissing")
    if problem == SECRET_VALUE_TOO_LONG:
        return _err("invalid_request", "The value is too long.", 400, rid, key="approvalSecretValueTooLong")
    if problem == SECRET_VALUE_CONTROL:
        return _err("invalid_request", "The value cannot contain line breaks or other control characters.", 400, rid,
                    key="approvalSecretValueControl")
    return None


async def _approve_approval(
    hass: HomeAssistant, request: web.Request, approval_id: str, *, secret_value: str | None = None,
) -> web.Response:
    """Claim, execute and finalize one pending approval.

    Validation and the durable execution marker run under ``store.async_lock``; the executor
    runs outside it, in ``_run_claimed_approval``, and its outcome is written back under the
    lock.
    """

    rid = request["phoenix_mcp_rid"]
    data: PhoenixData = hass.data[DOMAIN]
    user = request[KEY_HASS_USER]
    closed: _ClosedApproval | None = None
    async with data.store.async_lock:
        if data.core_wipe_in_progress:
            return _err(
                "conflict", "Approval execution is paused while core data is being wiped.",
                409, rid, key="approvalWipeInProgress",
            )
        record = get_approval(data.store, approval_id)
        if record is None:
            return _err("not_found", "Approval not found.", 404, rid, key="approvalNotFound")
        settings = data.store.get_settings()
        recovery_request = is_recovery_approval(record, data)
        attempt = _ApprovalAttempt(hass, data, rid, user, approval_id, record, settings, recovery_request)

        refusal = _refuse_unclaimable_record(attempt)
        if refusal is not None:
            return refusal
        # Checked before the claim, so a missing or unusable value leaves the request pending.
        if needs_secret_value(record.diff):
            if (refusal := _secret_value_refusal(secret_value, rid)) is not None:
                return refusal
            attempt.secret_value = secret_value
        elif secret_value is not None:
            return _err("invalid_request", "This request takes no value.", 400, rid, key="approvalTakesNoSecretValue")

        access_key = _restore_access_key(user.id) if recovery_request else (data.store.get_access_key_by_id(record.access_key_id, include_internal=True)
           if record.access_key_id.startswith(HEALTH_KEY_PREFIX) else data.store.get_access_key_by_id(record.access_key_id))
        try:
            closed = await _close_overdue(attempt) or await _close_without_authority(attempt, access_key)
            recorded = closed is not None or await async_mark_execution_started(
                data.store, approval_id, approved_by_user_id=user.id)
        except DurableStorageError:
            # The close was not saved either, so the request is still pending.
            _LOGGER.exception("Could not close approval %s, which can no longer run", approval_id)
            recorded = False
        if not recorded:
            return _err(
                "service_unavailable",
                "Could not record this approval before running it. Nothing was run; try again.",
                503, rid,
                key="approvalRecordFailed",
            )
        if closed is None:
            # Add the in-memory claim only after durable persistence succeeds.
            # Cancellation during the save leaves the marker as the backstop,
            # without stranding a process-local claim.
            data.approvals_in_progress.add(approval_id)

    if closed is not None:
        return _announce_closed_approval(attempt, closed)
    if access_key is None:
        return _err(
            "not_found", "Access key no longer active.", 404, rid,
            key="approvalAccessKeyInactive",
        )

    _announce_claim(attempt)

    # Home Assistant cancels a handler whose client left, and a page reload must not stop an
    # approved action partway, so the action has a task of its own and the client just sees a
    # dropped connection. Being a background task, it does not hold up a stopping Home
    # Assistant, which cancels it and leaves the handling below to close the record.
    task = hass.async_create_background_task(
        _run_claimed_approval(attempt, access_key), f"phoenix_mcp_approval_{approval_id}",
    )
    task.add_done_callback(_log_dispatch_task_error)
    return await asyncio.shield(task)
