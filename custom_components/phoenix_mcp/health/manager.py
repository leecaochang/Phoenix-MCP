"""HealthManager: Health grants from consent to end, and the scan task each grant runs.

A grant is an in-memory key with a discarded secret; its record (never the secret) is kept in
the Health store so it outlives a restart until its hour is up. Ending a grant follows the
same lock order and cleanup as archiving any key, without archiving anything.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime, timedelta
from types import MappingProxyType
import hashlib
import json
import logging
import secrets
from typing import TYPE_CHECKING, Any
import uuid

from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.start import async_at_started
from homeassistant.util.dt import utcnow

from ..access_key_store import HealthGrantKey
from ..edition import EDITION
from ..approvals import (
    REASON_HEALTH_DISABLED, REASON_HEALTH_FINDING_CLOSED, REASON_HEALTH_GRANT_ENDED,
    async_cancel_approvals_for_access_key, audit_closed_approvals, dismiss_approval_notification,
    fire_approval_resolved_event, get_approval, list_approvals,
)
from ..audit import generate_request_id
from ..const import (
    HEALTH_CLIENT_IP, HEALTH_GRANT_EXTEND_SECONDS, HEALTH_GRANT_MAX_SECONDS, HEALTH_GRANT_SECONDS, HEALTH_KEY_NAME,
    HEALTH_KEY_PREFIX, HEALTH_SECURITY_FIX_TOOL, HEALTH_UPDATED_EVENT,
)
from ..time_text import parse_datetime
from ..tool_dispatch import _dispatch_mcp
from .fixes import FIX_KINDS, FixKind, HEALTH_CAPS, HEALTH_FINDING_ARG
from .mesh import late_mesh_map
from .model import REVIEW_EXPECTED_SECONDS, HealthModelError
from .report import is_ignored
from .scan import build_scope, check_section, merge_partial, new_progress, run_scan
from .scope import EMPTY_SCOPE, FixBinding, HealthScope
from .security import EVENT_PROBLEMS, SEEN_KEY, record_seen
from .webhook_fix import webhook_local_only_call
from .store import HealthStore

if TYPE_CHECKING:
    from ..data import PhoenixData

_LOGGER = logging.getLogger(__name__)
# Calls built from what the home holds now, for fix kinds marked ``built``.
_CALL_BUILDERS: Mapping[str, Callable[[HomeAssistant, Mapping[str, Any]], Awaitable[dict[str, Any] | None]]] = (
    MappingProxyType({"webhook_local_only": webhook_local_only_call}))
_SETTLE_SECONDS = 20
REVIEW_MODELS_KEPT = 20
_FIRMWARE_WATCH_SECONDS = 600
_FIRMWARE_POLL_SECONDS = 30
_GRANT_NAMESPACE = uuid.UUID("0d7c3a52-6b8e-4f43-9d0e-6f7d1b2a4e91")


class HealthGrantError(Exception):
    """A grant operation that cannot proceed; ``key`` names the panel's message."""

    def __init__(self, message: str, key: str) -> None:
        super().__init__(message)
        self.key = key


def _apply_caps(key: HealthGrantKey) -> None:
    for name, mode in HEALTH_CAPS.items():
        setattr(key, name, mode)
    # The edition's capabilities its Health fixes need, each at Confirm; the rest stay Deny.
    key.edition_caps = dict(EDITION.health_caps)


def _named_targets(kind: FixKind, args: dict[str, Any]) -> list[str | None]:
    """Each object a queued call of this kind changes: those of a batch, or its one target."""
    if kind.batch is not None and (parts := kind.batch(args)) is not None:
        return [target for target, _part in parts]
    return [kind.target(args)]


def waiting_fix_approvals(store: Any, findings: list[dict[str, Any]]) -> dict[str, str]:
    """The approval a Health access queued for each finding's fix that still waits, by finding ref.

    One fix waits at most once: queueing it again reuses this approval, and every administrator's panel
    reads from here which fixes wait, whichever browser queued them.
    """
    pending = [item for item in list_approvals(store, status="pending") if item.access_key_id.startswith(HEALTH_KEY_PREFIX)]
    if not pending:
        return {}
    waiting: dict[str, str] = {}
    for finding in findings:
        fix = finding.get("fix") or {}
        kind = FIX_KINDS.get(str(fix.get("kind")))
        if kind is None or not fix.get("target"):
            continue
        call = kind.direct(fix) if kind.direct is not None else None
        target = kind.target(call) if call is not None else fix.get("target")
        if not target:
            continue
        ref = str(finding.get("ref"))
        # Oldest first, so the approval queued first is the one kept. A repair is queued by its finding's ref.
        found = next((item.id for item in reversed(pending) if item.tool_name == kind.tool
                      and (target in _named_targets(kind, item.args or {})
                           or (kind.tool == HEALTH_SECURITY_FIX_TOOL and (item.args or {}).get("target") == ref))), None)
        if found is not None:
            waiting[ref] = found
    return waiting


def grant_id(user_id: str) -> str:
    """The one stable grant id of an administrator, so audit rows stay readable across grants."""
    return HEALTH_KEY_PREFIX + uuid.uuid5(_GRANT_NAMESPACE, user_id).hex


async def _active_admin(hass: HomeAssistant, user_id: str) -> bool:
    user = await hass.auth.async_get_user(user_id)
    return user is not None and user.is_active and user.is_admin


# Whether this process queued findings to re-check after a restart, which has not happened in it.
_rechecks_queued_here = False


class HealthManager:
    """Owns every live Health grant, its end timer, and the one running scan."""

    def __init__(self, hass: HomeAssistant, data: PhoenixData, store: HealthStore) -> None:
        self.hass = hass
        self.data = data
        self.store = store
        self._timers: dict[str, CALLBACK_TYPE] = {}
        self._unsubscribe: list[Callable[[], None]] = []
        # Re-checks after approved fixes (and firmware watches), cancelled when the manager unloads.
        self._tasks: set[asyncio.Task] = set()
        # One request at a time per fix, so two taps queue it once.
        # The replacement an administrator picked in the panel for a finding's fix, by finding ref. Only the
        # panel sets it, through the fix endpoint; an edition repair that needs one reads it from here, so the
        # agent can queue such a repair but never choose what it writes.
        self.fix_choices: dict[str, str] = {}
        self._queue_locks: dict[str, asyncio.Lock] = {}
        # Scope swaps waiting for an approval of the grant to finish executing.
        self._deferred_scopes: dict[str, HealthScope] = {}
        # A fix that needs Home Assistant restarted has run; the grant may then propose one restart.
        self.restart_pending = False
        self.scan_task: asyncio.Task | None = None
        self.scan_progress: dict[str, Any] | None = None
        # Why the running scan is being stopped, set by whoever stops it.
        self._stop_reason: str | None = None
        # The Health record's wipe count when the running scan started.
        self._scan_wipes = 0

    @property
    def enabled(self) -> bool:
        return bool(getattr(self.data.store.get_settings(), "health_enabled", True))

    @property
    def killed(self) -> bool:
        """Whether the kill switch is on."""
        return bool(self.data.store.get_settings().kill_switch)

    def _refuse_when_stopped(self) -> None:
        """Refuse new work while Health is turned off or the kill switch is on."""
        if not self.enabled:
            raise HealthGrantError("Health Checkup is disabled.", "healthDisabled")
        if self.killed:
            raise HealthGrantError("Phoenix MCP is disabled (kill switch).", "serviceDisabled")

    # Grants -----------------------------------------------------------------------------

    def grant_for(self, user_id: str) -> HealthGrantKey | None:
        """The administrator's live grant, or None."""
        key = self.data.store.get_access_key_by_id(grant_id(user_id), include_internal=True)
        return key if isinstance(key, HealthGrantKey) and key.is_valid() else None

    def live_grants(self) -> list[HealthGrantKey]:
        return [key for key in self.data.store.list_internal_keys() if key.is_valid()]

    async def async_start(self, user_id: str) -> HealthGrantKey:
        """Create the administrator's grant after consent, ending any earlier one first."""
        self._refuse_when_stopped()
        if not await _active_admin(self.hass, user_id):
            raise HealthGrantError("Only an administrator can start a Health checkup.", "healthAdminOnly")
        await self.async_end(user_id, REASON_HEALTH_GRANT_ENDED)
        now = utcnow()
        key = HealthGrantKey(
            id=grant_id(user_id),
            name=HEALTH_KEY_NAME,
            # The secret is thrown away here: no presented token can ever match this hash.
            access_key_hash=hashlib.sha256(secrets.token_bytes(32)).hexdigest(),
            created_at=now,
            created_by=user_id,
            expires_at=now + timedelta(seconds=HEALTH_GRANT_SECONDS),
            updated_at=now,
        )
        _apply_caps(key)
        key.health_scope = self._scope_from_last_scan(key)
        # Again after the waits above: either switch may have moved, and installing adds the key
        # before anything else can run.
        self._refuse_when_stopped()
        await self._install(key, consented_at=now)
        return key

    async def async_extend(self, user_id: str) -> HealthGrantKey:
        """Add an hour to a live grant, never past the cap measured from its consent."""
        self._refuse_when_stopped()
        key = self.grant_for(user_id)
        if key is None:
            raise HealthGrantError("There is no Health access to extend.", "healthNoGrant")
        record = next((item for item in self.store.grants if item["id"] == key.id), None)
        consented = parse_datetime(record["consented_at"]) if record else key.created_at
        limit = (consented or key.created_at) + timedelta(seconds=HEALTH_GRANT_MAX_SECONDS)
        current = key.expires_at or utcnow()
        key.expires_at = min(current + timedelta(seconds=HEALTH_GRANT_EXTEND_SECONDS), limit)
        await self._save_grant(key)
        self._schedule(key)
        return key

    async def _install(self, key: HealthGrantKey, *, consented_at: datetime) -> None:
        self.data.store.put_internal_key(key)
        async with self.store.lock:
            self.store.grants = [item for item in self.store.grants if item["id"] != key.id] + [{
                "id": key.id, "access_key_hash": key.access_key_hash, "created_by": key.created_by,
                "created_at": key.created_at.isoformat(), "consented_at": consented_at.isoformat(),
                "expires_at": (key.expires_at or utcnow()).isoformat(),
            }]
            await self.store.async_save()
        self._schedule(key)

    def _is_live_key(self, key: HealthGrantKey) -> bool:
        """Whether ``key`` is still the grant stored under its id, not one ended or started again since."""
        return self.data.store.get_access_key_by_id(key.id, include_internal=True) is key

    async def _save_grant(self, key: HealthGrantKey) -> None:
        async with self.store.lock:
            if not self._is_live_key(key):
                return
            for item in self.store.grants:
                if item["id"] == key.id:
                    item["expires_at"] = (key.expires_at or utcnow()).isoformat()
            await self.store.async_save()

    def _schedule(self, key: HealthGrantKey) -> None:
        if not self._is_live_key(key):
            return
        if (cancel := self._timers.pop(key.id, None)) is not None:
            cancel()
        delay = max(0.0, ((key.expires_at or utcnow()) - utcnow()).total_seconds())

        @callback
        def _expired(_now: Any = None) -> None:
            self._timers.pop(key.id, None)
            self.hass.async_create_background_task(
                self.async_end(key.created_by, REASON_HEALTH_GRANT_ENDED), f"phoenix_mcp_health_end_{key.id}")

        self._timers[key.id] = async_call_later(self.hass, delay, _expired)

    async def async_end(self, user_id: str, reason: str = REASON_HEALTH_GRANT_ENDED) -> bool:
        """End the administrator's grant, closing its queued approvals. False when none existed."""
        key_id = grant_id(user_id)
        if (cancel := self._timers.pop(key_id, None)) is not None:
            cancel()
        self._deferred_scopes.pop(key_id, None)
        data = self.data
        async with data.settings_update_lock:
            async with data.store.async_lock:
                removed = data.store.pop_internal_key(key_id)
                changed = await async_cancel_approvals_for_access_key(
                    data.store, key_id, reason, skip_ids=data.approvals_in_progress)
        async with self.store.lock:
            before = len(self.store.grants)
            self.store.grants = [item for item in self.store.grants if item["id"] != key_id]
            if len(self.store.grants) != before:
                await self.store.async_save()
        self._after_close(changed)
        data.rate_limiter.destroy(key_id)
        for table in (data.rate_limit_notified, data.access_key_counters, data.stale_tools_advised,
                      data.announced_tools):
            table.pop(key_id, None)
        if (self.scan_running() and self.scan_progress and self.scan_progress.get("grant_id") == key_id
                and self.scan_task is not asyncio.current_task()):
            self._stop("access_ended")
        return removed is not None

    async def async_end_all(self, reason: str) -> None:
        for key in self.data.store.list_internal_keys():
            await self.async_end(key.created_by, reason)

    async def async_disable(self, approval_reason: str = REASON_HEALTH_DISABLED,
                            scan_reason: str = "turned_off") -> None:
        """Stop the scan and end every grant: Health Checkup turned off, or the kill switch."""
        if self.scan_running():
            self._stop(scan_reason)
        await self.async_end_all(approval_reason)

    def _after_close(self, changed: list) -> None:
        for approval in changed:
            dismiss_approval_notification(self.hass, approval.id)
            fire_approval_resolved_event(self.hass, approval)
        if changed:
            audit_closed_approvals(self.data.audit, self.data.store.get_settings(), changed)

    # Scope ------------------------------------------------------------------------------

    def _scope_from_last_scan(self, key: HealthGrantKey) -> HealthScope:
        """The reach the stored report gives this grant; repair refs are computed under its key.

        A finding marked fixed or ignored binds no fix. An ignore that ends by date narrows nothing at that
        moment: the finding binds again at the next re-scope (a scan, a re-check or an ignore changing).
        """
        scan = self.store.last_scan
        if not scan:
            return EMPTY_SCOPE
        now = utcnow()
        open_findings = [item for item in scan.get("findings", [])
                         if not item.get("not_scanned") and item.get("status") != "fixed"
                         and not is_ignored(item, self.store.ignores.get(str(item.get("ref"))), now)]
        scope = build_scope(open_findings, frozenset(scan.get("prohibited") or ()), key)
        if self.restart_pending:
            restart = FixBinding("restart", "restart", "restart_ha", "homeassistant", title="Restart Home Assistant")
            scope = HealthScope(scope.prohibited, scope.write_entities, scope.write_devices, scope.write_entries,
                                scope.orphan_statistics, (*scope.bindings, restart), True)
        return scope

    async def async_restart_needed(self, key: Any, refs: list[str] | None = None) -> None:
        """An approved fix left changes Home Assistant loads only at a restart: the grant may now restart it.

        Set inside the fix's own approved run, so the panel can queue the restart as soon as the approval
        answers. A finished restart clears it (``_after_fix``). ``refs`` are the findings the fix answers:
        re-checked once Home Assistant has started again, since checking them now would find them unchanged.
        """
        global _rechecks_queued_here
        self.restart_pending = True
        if isinstance(key, HealthGrantKey):
            if refs:
                _rechecks_queued_here = True
                async with self.store.lock:
                    earlier = self.store.recheck_after_restart
                    kept = earlier.get("refs", []) if earlier.get("user_id") == key.created_by else []
                    self.store.recheck_after_restart = {"user_id": key.created_by, "refs": list(dict.fromkeys([*kept, *refs]))}
                    await self.store.async_save()
            await self.async_set_scope(key, self._scope_from_last_scan(key))

    async def _recheck_after_restart(self) -> None:
        """Re-check the findings a fix left for a restart, once Home Assistant has started and settled."""
        pending = self.store.recheck_after_restart
        if not pending:
            return
        await asyncio.sleep(_SETTLE_SECONDS)
        try:
            await self.async_check_many(list(pending.get("refs") or []), str(pending.get("user_id") or ""))
        finally:
            async with self.store.lock:
                self.store.recheck_after_restart = {}
                await self.store.async_save()

    async def async_queue_restart(self, user_id: str) -> tuple[str, str | None] | None:
        """Queue the restart a fix left pending, as the caller's grant, for approval; None when none is pending.

        A restart already waiting for a decision is reused, so a second request never queues a second one.
        """
        self._refuse_when_stopped()
        key = self.grant_for(user_id)
        if key is None:
            raise HealthGrantError("Start Health access first.", "healthNoGrant")
        if not self.restart_pending:
            return None
        async with self._queue_locks.setdefault("restart_ha", asyncio.Lock()):
            waiting = next((item.id for item in reversed(list_approvals(self.data.store, status="pending"))
                            if item.tool_name == "restart_ha" and item.access_key_id.startswith(HEALTH_KEY_PREFIX)), None)
            if waiting is not None:
                return "pending_approval", waiting
            request_id = generate_request_id()
            _response, _method, resource, outcome = await _dispatch_mcp(
                "tools/call", request_id, {"name": "restart_ha", "arguments": {}},
                key, self.hass, self.data, HEALTH_CLIENT_IP, "", request_id=request_id)
        approval_id = str(resource).rpartition(":")[2] if str(resource).startswith("approval:") else None
        return str(outcome), approval_id or None

    # Checks after a fix -----------------------------------------------------------------

    def after_fix(self, record: Any) -> None:
        """An approved Health fix finished: re-check its findings in the background, until this manager unloads."""
        task = self.hass.async_create_background_task(self._after_fix(record), "phoenix_mcp_health_after_fix")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _after_fix(self, record: Any) -> None:
        await self.async_apply_deferred()
        if getattr(record, "tool_name", "") == "restart_ha":
            self.restart_pending = False
            return
        refs = list((getattr(record, "args", None) or {}).get(HEALTH_FINDING_ARG) or [])
        findings = {item.get("ref"): item for item in (self.store.last_scan or {}).get("findings", [])}
        # The re-check reads as the grant that asked for the fix, never another administrator's.
        asked = self.data.store.get_access_key_by_id(getattr(record, "access_key_id", ""), include_internal=True)
        # Re-checked together after one settle: a batch removal can name hundreds of findings.
        plain: list[str] = []
        for ref in refs:
            finding = findings.get(ref)
            if finding is None:
                continue
            fix = finding.get("fix") or {}
            if fix.get("kind") == "zigbee_map":
                backend = str(fix.get("target") or "")
                if not await self._keep_mesh_map(record, backend) and backend == "z2m":
                    # A large mesh outlasts the scan's wait; Zigbee2MQTT still publishes the map.
                    entry = self.data.store.get_access_key_by_id(record.access_key_id, include_internal=True)
                    late = await late_mesh_map(self.hass, entry) if isinstance(entry, HealthGrantKey) else None
                    if late is None:
                        continue
                    async with self.store.lock:
                        if self.store.keep_mesh_map(backend, utcnow().isoformat(), late):
                            await self.store.async_save()
            if fix.get("kind") == "firmware_install":
                await self._watch_firmware(finding)
            else:
                plain.append(ref)
            entry = self.data.store.get_access_key_by_id(record.access_key_id, include_internal=True)
            if fix.get("kind") == "update_install" and self._needs_restart(finding):
                self.restart_pending = True
                if isinstance(entry, HealthGrantKey):
                    await self.async_set_scope(entry, self._scope_from_last_scan(entry))
        if plain and isinstance(asked, HealthGrantKey):
            await asyncio.sleep(_SETTLE_SECONDS)
            await self.async_check_many(plain, asked.created_by)

    async def _keep_mesh_map(self, record: Any, backend: str) -> bool:
        """Keep the map an approved Zigbee topology scan returned, for this and later scans."""
        stored = get_approval(self.data.store, str(getattr(record, "id", "")))
        result = getattr(stored, "result", None)
        tool_result = result.get("tool_result") if isinstance(result, dict) else None
        if not isinstance(tool_result, dict) or tool_result.get("isError"):
            return False
        try:
            topology = json.loads(tool_result["content"][0]["text"])
        except (KeyError, IndexError, TypeError, ValueError):
            return False
        if not isinstance(topology, dict) or topology.get("success") is not True or topology.get("backend") != backend:
            return False
        async with self.store.lock:
            kept = self.store.keep_mesh_map(backend, utcnow().isoformat(), topology)
            if kept:
                await self.store.async_save()
        return kept

    def _needs_restart(self, finding: dict[str, Any]) -> bool:
        """Custom integrations installed through Home Assistant's Marketplace, or HACS before it, take
        effect only after a restart."""
        # Local: always loaded with Core's registries.
        from homeassistant.helpers import entity_registry as er
        entry = er.async_get(self.hass).async_get(str(finding.get("object_id")))
        return entry is not None and entry.platform in ("marketplace", "hacs")

    async def _watch_firmware(self, finding: dict[str, Any]) -> None:
        """Wait for a device to come back on its new firmware; mark it fixed, or report it."""
        entity_id = str(finding.get("object_id"))
        latest = (finding.get("params") or {}).get("latest")
        deadline = utcnow() + timedelta(seconds=_FIRMWARE_WATCH_SECONDS)
        while utcnow() < deadline:
            await asyncio.sleep(_FIRMWARE_POLL_SECONDS)
            state = self.hass.states.get(entity_id)
            if state is not None and state.state == "off" and state.attributes.get("installed_version") == latest:
                await self._set_status(finding["ref"], "fixed")
                return
        await self._set_status(finding["ref"], "firmware_not_back")

    async def async_check(self, ref: str, user_id: str) -> str | None:
        """Re-check one finding with its section, as the administrator's own grant: fixed or remains.

        None, with the status unchanged, when the section could not tell, without that grant, or under
        the kill switch.
        """
        return (await self.async_check_many([ref], user_id)).get(ref)

    def _still_live(self, grant: HealthGrantKey) -> bool:
        """Whether a grant, and this manager's runtime, read as before a wait. A section whose reads
        were refused finds nothing, which must not read as fixed."""
        return not self.killed and not self.data.shutting_down and self._is_live_key(grant)

    async def async_check_many(self, refs: list[str], user_id: str) -> dict[str, str]:
        """Re-check findings as the administrator's own grant, running each section once.

        A finding still found remains; one gone is fixed. One its section could not check (switched
        off, a read refused or unfinished, an object excluded or hidden since, or an event a re-check
        cannot judge) keeps its status and is left out, as is every finding without that grant or under the kill switch.
        """
        findings = {item.get("ref"): item for item in (self.store.last_scan or {}).get("findings", [])}
        grant = self.grant_for(user_id)
        if grant is None or self.killed:
            return {}
        sections: dict[str, list[str]] = {}
        for ref in dict.fromkeys(refs):
            if ref in findings:
                sections.setdefault(str(findings[ref].get("section")), []).append(ref)
        statuses: dict[str, str] = {}
        for section, members in sections.items():
            check = await check_section(self.hass, self.data, grant, section)
            if not self._still_live(grant):
                break
            for ref in members:
                if ref in check.found:
                    statuses[ref] = "remains"
                elif (check.complete and findings[ref].get("problem") not in EVENT_PROBLEMS
                      and not check.leaves_out(findings[ref])):
                    statuses[ref] = "fixed"
        if not statuses:
            return statuses
        async with self.store.lock:
            for item in (self.store.last_scan or {}).get("findings", []):
                if item.get("ref") in statuses:
                    item["status"] = statuses[item["ref"]]
            await self.store.async_save()
        if "fixed" in statuses.values():
            await self._rescope()
        # A panel left open (on another page, or across a restart) shows the new status without a reload.
        self.hass.bus.async_fire(HEALTH_UPDATED_EVENT)
        return statuses

    async def async_queue_group_fix(self, user_id: str, refs: list[str]) -> list[dict[str, Any]] | None:
        """Queue one group of findings' shared fix as the caller's grant, in as few approvals as it takes.

        Every finding must carry the same fix kind with a group form, and none may be hidden from the
        agent. Returns each queued call's outcome, approval and size, or None when the group has no such fix.
        """
        self._refuse_when_stopped()
        key = self.grant_for(user_id)
        if key is None:
            raise HealthGrantError("Start Health access first.", "healthNoGrant")
        findings = {item.get("ref"): item for item in (self.store.last_scan or {}).get("findings", [])}
        chosen = [findings[ref] for ref in dict.fromkeys(refs) if ref in findings]
        kinds = {str((item.get("fix") or {}).get("kind")) for item in chosen}
        kind = FIX_KINDS.get(next(iter(kinds))) if len(kinds) == 1 else None
        if (not chosen or kind is None or kind.group is None
                or any(item.get("agent_hidden") or item.get("status") == "fixed" for item in chosen)):
            return None
        fixes = [item["fix"] for item in chosen if item["fix"].get("target") and kind.groupable(item["fix"])]
        if len(fixes) != len(chosen):
            return None
        # A fix that already waits keeps its approval, as queueing one finding's fix does.
        waiting = waiting_fix_approvals(self.data.store, chosen)
        queued: list[dict[str, Any]] = [
            {"outcome": "pending_approval", "approval_id": approval_id, "count": list(waiting.values()).count(approval_id)}
            for approval_id in dict.fromkeys(waiting.values())]
        fixes = [item["fix"] for item in chosen if str(item.get("ref")) not in waiting]
        for arguments in kind.group(fixes) if fixes else ():
            request_id = generate_request_id()
            _response, _method, resource, outcome = await _dispatch_mcp(
                "tools/call", request_id, {"name": kind.tool, "arguments": arguments},
                key, self.hass, self.data, HEALTH_CLIENT_IP, "", request_id=request_id)
            approval_id = str(resource).rpartition(":")[2] if str(resource).startswith("approval:") else None
            size = len(arguments.get("entity_ids") or arguments.get("devices") or []) or 1
            queued.append({"outcome": str(outcome), "approval_id": approval_id or None, "count": size})
        return queued

    async def async_queue_fix(self, user_id: str, ref: str, choice: str | None = None) -> tuple[str, str | None] | None:
        """Queue a finding's fix that has nothing to choose, as the caller's grant, for approval. A fix marked
        ``choose`` takes the administrator's ``choice``, one of the fix's ``choices``.

        Returns the dispatch outcome ("pending_approval" when it waits) and the approval's id, or
        None when the finding has no such fix. The call goes through every check an agent's call meets.
        """
        self._refuse_when_stopped()
        key = self.grant_for(user_id)
        if key is None:
            raise HealthGrantError("Start Health access first.", "healthNoGrant")
        finding = next((item for item in (self.store.last_scan or {}).get("findings", [])
                        if item.get("ref") == ref), None)
        fix = (finding or {}).get("fix") or {}
        kind = FIX_KINDS.get(str(fix.get("kind")))
        builder = _CALL_BUILDERS.get(kind.name) if kind is not None and kind.built else None
        if finding is None or finding.get("agent_hidden") or kind is None or not fix.get("target") or (
                kind.direct is None and builder is None):
            return None
        async with self._queue_locks.setdefault(ref, asyncio.Lock()):
            # A fix already waiting for a decision is not queued twice, whoever queued it.
            if (waiting := waiting_fix_approvals(self.data.store, [finding]).get(ref)) is not None:
                return "pending_approval", waiting
            if fix.get("choose"):
                if choice not in (fix.get("choices") or []):
                    raise HealthGrantError("Choose one of the finding's listed replacements.", "healthChoiceInvalid")
                self.fix_choices[ref] = str(choice)
            elif choice is not None:
                raise HealthGrantError("This fix has nothing to choose.", "healthChoiceInvalid")
            arguments = await builder(self.hass, fix) if builder is not None else kind.direct(fix) if kind.direct else None
            if arguments is None:
                return None
            if kind.tool == HEALTH_SECURITY_FIX_TOOL:
                # The agent on this grant can read the approval, so it names the ref, as the agent's own call does.
                arguments = {**arguments, "target": ref}
            request_id = generate_request_id()
            _response, _method, resource, outcome = await _dispatch_mcp(
                "tools/call", request_id, {"name": kind.tool, "arguments": arguments},
                key, self.hass, self.data, HEALTH_CLIENT_IP, "", request_id=request_id)
        # A queued call's resource is "approval:<tool>:<id>"; the panel opens that approval for review.
        approval_id = str(resource).rpartition(":")[2] if str(resource).startswith("approval:") else None
        return str(outcome), approval_id or None

    async def _set_status(self, ref: str, status: str) -> None:
        async with self.store.lock:
            for item in (self.store.last_scan or {}).get("findings", []):
                if item.get("ref") == ref:
                    item["status"] = status
            await self.store.async_save()
        if status == "fixed":
            await self._rescope()

    async def _rescope(self) -> None:
        """Rebuild every live grant's reach from the stored report; a finding marked fixed or ignored binds no fix."""
        for grant in self.live_grants():
            await self.async_set_scope(grant, self._scope_from_last_scan(grant))

    async def async_rescope(self) -> None:
        """Rebuild every live grant's reach after an ignore was set or removed."""
        await self._rescope()

    # Scans ------------------------------------------------------------------------------

    def scan_running(self) -> bool:
        return self.scan_task is not None and not self.scan_task.done()

    async def async_scan(self, user_id: str, *, judge: Callable[[dict[str, Any]], Any] | None = None) -> dict[str, Any]:
        """Start a scan as the administrator's grant, or return the one already running."""
        self._refuse_when_stopped()
        if self.scan_running() and self.scan_progress is not None:
            return self.scan_progress
        key = self.grant_for(user_id)
        if key is None:
            raise HealthGrantError("Start Health access before scanning.", "healthNoGrant")
        progress = new_progress(key)
        self.scan_progress = progress
        self.scan_task = self.hass.async_create_background_task(
            self._run(key, progress, judge), f"phoenix_mcp_health_scan_{progress['id']}")
        return progress

    async def async_clear_results(self) -> bool:
        """Forget every scan and verdict; False while a scan runs. Fixes waiting for approval are
        cancelled with their findings, as when a scan no longer finds them."""
        if self.scan_running():
            return False
        async with self.store.lock:
            self.store.scans, self.store.verdicts, self.store.failure = [], {}, None
            await self.store.async_save()
        await self._rescope()
        return True

    async def async_refuse_scan(self, user_id: str, reason: str) -> None:
        """A scan that cannot start: keep why, as a failed scan's reason is kept, and end the access."""
        async with self.store.lock:
            self.store.failure = {"reason": reason, "at": utcnow().isoformat()}
            await self.store.async_save()
        await self.async_end(user_id, REASON_HEALTH_GRANT_ENDED)

    def cancel_scan(self) -> bool:
        """Stop the running scan at the administrator's request; the grant is ended by the caller."""
        if not self.scan_running():
            return False
        self._stop("cancelled")
        return True

    def _stop(self, reason: str) -> None:
        """Cancel the running scan once; a second stop (cancelling ends access too) would cut short its cleanup."""
        if self._stop_reason is not None:
            return
        self._stop_reason = reason
        assert self.scan_task is not None
        self.scan_task.cancel()

    async def _failed(self, key: HealthGrantKey, progress: dict[str, Any], reason: str, detail: str = "") -> None:
        """A scan that did not finish: the last report stays, the reason is kept, and Health access ends."""
        progress["status"], progress["reason"] = ("cancelled" if reason == "cancelled" else "failed"), reason
        async with self.store.lock:
            # A record wiped since the scan started stays wiped.
            if self.store.wipes == self._scan_wipes:
                self.store.failure = {"reason": reason, "at": utcnow().isoformat(),
                                      **({"detail": detail[:300]} if detail else {})}
                if self.hass.is_stopping:
                    self.store.save_at_final_write()
                else:
                    await self.store.async_save()
        # Ending a grant writes barriers Home Assistant refuses while it stops; the grant then
        # ends at its stored expiry, and restore checks its creator again.
        if reason != "restarted" and not self.hass.is_stopping:
            await self.async_end(key.created_by, REASON_HEALTH_GRANT_ENDED)

    async def _run(self, key: HealthGrantKey, progress: dict[str, Any],
                   judge: Callable[[dict[str, Any]], Any] | None) -> None:
        progress["status"] = "running"
        task = asyncio.current_task()
        reviewed: float | None = None
        self._scan_wipes = self.store.wipes
        try:
            try:
                scan = await run_scan(self.hass, self.data, key, progress)
                # What the Security Checkup saw is recorded with the scan, and never reaches the model.
                seen = scan.pop(SEEN_KEY, None)
                if scan["cancelled"]:
                    raise asyncio.CancelledError
                scan = merge_partial(scan, self.store.last_scan)
                if judge is not None:
                    # The model judges the findings, then summarizes them. A provider failure stops the
                    # scan; any other failure leaves the rules' report standing without that review.
                    progress["status"] = "summarizing"
                    started = utcnow()
                    progress["review_started"] = started.isoformat()
                    progress["review_expected"] = REVIEW_EXPECTED_SECONDS
                    try:
                        await judge(scan)
                        reviewed = (utcnow() - started).total_seconds()
                    except HealthModelError:
                        raise
                    except Exception:
                        _LOGGER.warning("Health summary failed", exc_info=True)
                # A switch thrown as the scan ended can show here before its cancellation arrives.
                if self.killed or not self.enabled:
                    self._stop_reason = self._stop_reason or ("access_ended" if self.killed else "turned_off")
                    raise asyncio.CancelledError
            except asyncio.CancelledError:
                if task is not None:
                    while task.cancelling():
                        task.uncancel()
                # Home Assistant cancels background tasks as it stops: the grant stays recorded and
                # comes back at the next start, as after a reload.
                reason = "restarted" if self.hass.is_stopping else self._stop_reason or "cancelled"
                await self._failed(key, progress, reason)
                return
            except HealthModelError as error:
                _LOGGER.warning("Health scan stopped: the review model failed (%s): %s", error.reason, error.detail or "no detail")
                await self._failed(key, progress, error.reason, error.detail)
                return
            except Exception:  # a failed scan leaves the last report in place
                _LOGGER.exception("Health scan failed")
                await self._failed(key, progress, "internal_error")
                return
        finally:
            self._stop_reason = None
        scan.pop("control_candidates", None)
        scan.pop("home_events", None)
        async with self.store.lock:
            if self.store.wipes != self._scan_wipes:
                progress["status"], progress["reason"] = "cancelled", "cancelled"
                return
            self.store.add_scan(scan)
            record_seen(self.store, seen, utcnow())
            model_key = progress.get("review_model")
            if reviewed is not None and isinstance(model_key, str) and model_key:
                # Kept per account and model: a slower model would otherwise read as stuck near the end.
                self.store.review_seconds = {**{key: value for key, value in self.store.review_seconds.items()
                                                if key != model_key}, model_key: max(reviewed, 1.0)}
                while len(self.store.review_seconds) > REVIEW_MODELS_KEPT:
                    self.store.review_seconds.pop(next(iter(self.store.review_seconds)))
            await self.store.async_save()
        await self._rescope()
        progress["status"] = "done"

    async def async_set_scope(self, key: HealthGrantKey, scope: HealthScope) -> None:
        """Swap a grant's reach after a scan, deferred while one of its approvals executes.

        Widening keeps work admitted under the old reach; narrowing does not. Approvals whose
        findings are gone are closed.
        """
        if self._executing(key.id):
            self._deferred_scopes[key.id] = scope
            return
        old = key.health_scope
        widened = (old.write_entities <= scope.write_entities and old.write_devices <= scope.write_devices
                   and old.write_entries <= scope.write_entries and old.prohibited >= scope.prohibited)
        previous = key.settings_version
        key.health_scope = scope
        key.settings_version += 1
        if widened:
            key.capability_grant_base = previous if key.capability_grant_base is None else key.capability_grant_base
            key.capability_grant_version = key.settings_version
        else:
            key.capability_grant_base = key.capability_grant_version = None
        open_refs = {item.ref for item in scope.bindings}

        def gone(entry: dict) -> bool:
            refs = (entry.get("args") or {}).get(HEALTH_FINDING_ARG) or []
            return not any(ref in open_refs for ref in refs)

        async with self.data.store.async_lock:
            changed = await async_cancel_approvals_for_access_key(
                self.data.store, key.id, REASON_HEALTH_FINDING_CLOSED,
                skip_ids=self.data.approvals_in_progress, where=gone)
        self._after_close(changed)

    def _executing(self, key_id: str) -> bool:
        running = self.data.approvals_in_progress
        return any(entry.get("id") in running and entry.get("access_key_id") == key_id
                   for entry in self.data.store.get_pending_approvals())

    async def async_apply_deferred(self) -> None:
        """Apply scope swaps whose executing approvals have finished."""
        for key_id, scope in list(self._deferred_scopes.items()):
            key = self.data.store.get_access_key_by_id(key_id, include_internal=True)
            if not isinstance(key, HealthGrantKey):
                self._deferred_scopes.pop(key_id, None)
            elif not self._executing(key_id):
                self._deferred_scopes.pop(key_id, None)
                await self.async_set_scope(key, scope)

    # Lifecycle --------------------------------------------------------------------------

    async def async_restore(self) -> None:
        """Bring back unexpired grants after a restart, dropping any whose creator lost admin,
        and all of them while Health is turned off or the kill switch is on.

        A grant a previous load left in memory (a reload) and not brought back is ended.
        """
        # The findings a fix left for this restart are re-checked once Home Assistant has started.
        # Not in the process that queued them: a reload of Phoenix before that restart must leave them waiting.
        if self.store.recheck_after_restart and not _rechecks_queued_here:
            @callback
            def _started(_hass: HomeAssistant) -> None:
                task = self.hass.async_create_background_task(self._recheck_after_restart(), "phoenix_mcp_health_recheck")
                self._tasks.add(task)
                task.add_done_callback(self._tasks.discard)
            self._unsubscribe.append(async_at_started(self.hass, _started))
        # Listening either way: a grant started once the switches allow it is watched too.
        self._unsubscribe.append(self.hass.bus.async_listen("user_updated", self._user_changed))
        self._unsubscribe.append(self.hass.bus.async_listen("user_removed", self._user_changed))
        left = {key.id: key.created_by for key in self.data.store.list_internal_keys()}
        if not self.enabled or self.killed:
            await self._forget_all_records()
            await self._end_left(left, set())
            return
        now = utcnow()
        kept: list[dict[str, Any]] = []
        for record in self.store.grants:
            expires = parse_datetime(record["expires_at"])
            created = parse_datetime(record["created_at"])
            if (expires is None or created is None or expires <= now
                    or record["id"] != grant_id(record["created_by"])
                    or not await _active_admin(self.hass, record["created_by"])):
                continue
            key = HealthGrantKey(
                id=record["id"], name=HEALTH_KEY_NAME, access_key_hash=record["access_key_hash"],
                created_at=created, created_by=record["created_by"], expires_at=expires, updated_at=now,
            )
            _apply_caps(key)
            key.health_scope = self._scope_from_last_scan(key)
            self.data.store.put_internal_key(key)
            self._schedule(key)
            kept.append(record)
        if len(kept) != len(self.store.grants):
            async with self.store.lock:
                self.store.grants = kept
                await self.store.async_save()
        await self._end_left(left, {record["id"] for record in kept})

    async def _end_left(self, left: Mapping[str, str], kept: set[str]) -> None:
        """End each grant still in memory from before this load whose record was not brought back."""
        for key_id, user_id in left.items():
            if key_id not in kept:
                await self.async_end(user_id, REASON_HEALTH_GRANT_ENDED)

    async def _forget_all_records(self) -> None:
        if self.store.grants:
            async with self.store.lock:
                self.store.grants = []
                await self.store.async_save()

    @callback
    def _user_changed(self, event: Event) -> None:
        user_id = event.data.get("user_id")
        if isinstance(user_id, str) and self.data.store.get_access_key_by_id(grant_id(user_id), include_internal=True):
            self.hass.async_create_background_task(self._recheck_user(user_id), "phoenix_mcp_health_user")

    async def _recheck_user(self, user_id: str) -> None:
        if not await _active_admin(self.hass, user_id):
            await self.async_end(user_id, REASON_HEALTH_GRANT_ENDED)

    def async_unload(self) -> None:
        """Stop timers, listeners, re-checks and the scan; grants stay recorded for the next load."""
        for cancel in self._timers.values():
            cancel()
        self._timers.clear()
        for unsubscribe in self._unsubscribe:
            unsubscribe()
        self._unsubscribe.clear()
        for task in list(self._tasks):
            task.cancel()
        if self.scan_running():
            self._stop("restarted")
