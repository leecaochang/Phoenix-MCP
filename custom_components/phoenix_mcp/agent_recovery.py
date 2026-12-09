"""Durable dispatch barriers for Phoenix-owned provider loops.

Only dispatch metadata is retained. A missing result never authorizes replay;
Home Assistant approval records or explicit operator reconciliation clear it.
"""

from __future__ import annotations

import asyncio
from contextvars import ContextVar
import functools
import uuid
from typing import TYPE_CHECKING, Any, Callable

from homeassistant.helpers.storage import Store
from homeassistant.util.dt import utcnow
from homeassistant.helpers import issue_registry as ir

from .access_key_schema import normalize_access_key_fields
from .const import DOMAIN, TURN_DELIVERED_EVENT
from .durable_storage import save_through_cancellation
from .tool_defs import _TOOL_ANNOTATIONS, _NATIVE_TOOL_NAMES

# Approval outcomes that settle a dispatch claim; mirrors approvals.TERMINAL_STATUSES,
# named here so loading this module never pulls the approval machinery in.
TERMINAL_APPROVAL_STATUSES = frozenset({"approved", "rejected", "failed", "expired", "cancelled"})
# Terminal statuses that apply nothing, unless execution had already started.
_UNAPPLIED_APPROVAL_STATUSES = frozenset({"rejected", "expired", "cancelled"})

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from .access_key_store import AccessKeyStore

STORAGE_KEY = "phoenix_mcp_agent_recovery"
MAX_RECORDS = 200
_turn_id: ContextVar[str | None] = ContextVar("phoenix_recovery_turn", default=None)


class RecoveryRequired(RuntimeError):
    """A dispatch cannot safely start or its outcome cannot be established."""


class NotDispatched(RecoveryRequired):
    """The dispatch barrier refused before anything reached Home Assistant."""


def _journal_tool_name(tool: str) -> str:
    """Persist only server catalog names, never an unbounded caller label."""

    return tool if tool in _TOOL_ANNOTATIONS or tool in _NATIVE_TOOL_NAMES else "unknown_tool"


class AgentRecovery:
    """Serialize durable claims before dispatch, fail closed on storage failure."""

    def __init__(self, store: Store[dict] | None = None) -> None:
        self._store = store
        self._records: dict[str, dict] = {}
        self._active: set[str] = set()
        self._live_turns: set[str] = set()
        self._lock = asyncio.Lock()

    async def async_load(self) -> None:
        if self._store is None:
            return
        saved = await self._store.async_load()
        if saved is None:
            return
        if not isinstance(saved, dict) or not isinstance(saved.get("records"), dict):
            raise RecoveryRequired("Invalid agent recovery store")

        records = {rid: normalize_access_key_fields(row) if isinstance(row, dict) else row
                   for rid, row in saved["records"].items()}
        for rid, record in records.items():
            if (not isinstance(rid, str) or not isinstance(record, dict)
                    or not all(isinstance(record.get(k), str) for k in ("access_key_id", "tool", "started_at"))):
                raise RecoveryRequired("Invalid agent recovery record")
        self._records = records

    def records(self, access_key_id: str) -> list[dict]:
        return [
            {"request_id": rid, "tool": r["tool"], "started_at": r["started_at"],
             "status": ("dispatching" if rid in self._active else
                        "in_progress" if r.get("turn_id") in self._live_turns else "outcome_unknown"),
             "dispatch_result": r.get("dispatch_result", "unknown")}
            for rid, r in self._records.items() if r["access_key_id"] == access_key_id
        ]

    def _reported(self, record: dict) -> bool:
        """Return whether a live turn has its tool's answer for this record."""
        turn = record.get("turn_id")
        return (record.get("dispatch_result") == "received" and turn is not None
                and (turn == _turn_id.get() or turn in self._live_turns))

    def blocks(self, access_key_id: str, own_request: str | None = None) -> bool:
        """Whether a write must wait: an unknown outcome, or one still dispatching."""
        return any(
            r["access_key_id"] == access_key_id and rid != own_request and not self._reported(r)
            for rid, r in self._records.items()
        )

    def needs_attention(self, access_key_id: str) -> bool:
        """Whether an unresolved outcome holds this key, which is what stops a turn.

        A write dispatching in a live turn is not one yet. It keeps other writes
        out through blocks(), and a turn that only reads has nothing to wait for.
        """
        return any(
            r["access_key_id"] == access_key_id and not self._reported(r)
            and not (rid in self._active and r.get("turn_id") in self._live_turns)
            for rid, r in self._records.items()
        )

    async def received(self, rid: str) -> None:
        if _turn_id.get() is None:
            await self.finish(rid)
            return
        async with self._lock:
            self._records[rid]["dispatch_result"] = "received"
            await self._save()
            self._active.discard(rid)

    async def complete_turn(self, turn: str) -> None:
        async with self._lock:
            removed = {rid: r for rid, r in self._records.items() if r.get("turn_id") == turn}
            if not removed:
                return
            for rid in removed:
                del self._records[rid]
            try:
                await self._save()
            except Exception:
                self._records.update(removed)
                raise

    async def complete_received_turn(self, hass: HomeAssistant, turn: str) -> None:
        """Finalize only this turn's received receipts after a code-owned report."""

        async with self._lock:
            removed = {rid: r for rid, r in self._records.items()
                       if r.get("turn_id") == turn and r.get("dispatch_result") == "received"
                       and rid not in self._active and turn not in self._live_turns}
            if not removed:
                return
            for rid in removed:
                del self._records[rid]
            try:
                await self._save()
            except Exception:
                self._records.update(removed)
                raise
            for rid in removed:
                ir.async_delete_issue(hass, DOMAIN, f"agent_recovery_{rid}")

    async def release_unapplied(self, hass: HomeAssistant | None, store: AccessKeyStore, turn: str) -> None:
        """Drop this ended turn's claims an approval proves never ran; keep every other one.

        A rejected, cancelled or expired approval that never started executing applied
        nothing, so a failed turn has no outcome of it left to review.
        """
        unapplied = {
            (approval.get("request_id"), approval.get("access_key_id"))
            for approval in store.get_pending_approvals()
            if approval.get("status") in _UNAPPLIED_APPROVAL_STATUSES
            and not approval.get("execution_started_at")
        }
        async with self._lock:
            removed = {rid: r for rid, r in self._records.items()
                       if r.get("turn_id") == turn and (rid, r["access_key_id"]) in unapplied
                       and rid not in self._active}
            if not removed:
                return
            for rid in removed:
                del self._records[rid]
            try:
                await self._save()
            except Exception:
                self._records.update(removed)
                raise
        if hass is not None:
            for rid in removed:
                ir.async_delete_issue(hass, DOMAIN, f"agent_recovery_{rid}")

    async def _save(self) -> None:
        # A cancelled caller still finishes the write, so rollbacks catch Exception only.
        if self._store is not None:
            await save_through_cancellation(self._store.async_save({"records": self._records}))

    async def begin(self, access_key_id: str, tool: str, rid: str) -> None:
        async with self._lock:
            if self.needs_attention(access_key_id):
                raise NotDispatched("Reconcile the previous agent operation in the Needs Attention window of the Phoenix MCP panel before retrying; nothing was dispatched.")
            if self.blocks(access_key_id):
                raise NotDispatched("Another action on this access key is still running; nothing was dispatched. Try again when it finishes.")
            if len(self._records) >= MAX_RECORDS:
                raise NotDispatched("Too many agent operations await review in the Needs Attention window of the Phoenix MCP panel; nothing was dispatched.")
            tool = _journal_tool_name(tool)
            self._records[rid] = {"access_key_id": access_key_id, "tool": tool, "started_at": utcnow().isoformat(), "turn_id": _turn_id.get()}
            try:
                await self._save()
            except Exception:
                # Retain the barrier in memory too: a failed save may still
                # have committed, and continuing would make that ambiguous.
                raise NotDispatched("Could not persist the dispatch barrier; nothing was dispatched.") from None
            self._active.add(rid)

    def hold_unknown(self, access_key_id: str, tool: str, rid: str) -> None:
        """Block the key's later writes at once; retain_unknown persists it.

        Safe between a save's awaits, as storage serializes on the event loop.
        """
        if rid not in self._records:
            self._records[rid] = {
                "access_key_id": access_key_id, "tool": _journal_tool_name(tool),
                "started_at": utcnow().isoformat(), "turn_id": _turn_id.get(),
            }

    async def retain_unknown(self, access_key_id: str, tool: str, rid: str) -> None:
        """Retain a write whose outcome was lost after entering dispatch."""
        async with self._lock:
            self.hold_unknown(access_key_id, tool, rid)
            try:
                await self._save()
            finally:
                self._active.discard(rid)

    async def finish(self, rid: str) -> None:
        async with self._lock:
            record = self._records.pop(rid, None)
            if record is None:
                return
            try:
                await self._save()
            except Exception:
                self._records[rid] = record
                raise
            finally:
                self._active.discard(rid)

    def interrupted(self, rid: str) -> None:
        self._active.discard(rid)

    async def reconcile(self, store: AccessKeyStore, access_key_id: str) -> None:
        """Use an attributed HA approval receipt; never infer from device state."""
        for rid, record in list(self._records.items()):
            if record["access_key_id"] != access_key_id or rid in self._active or record.get("dispatch_result") == "received":
                continue
            for approval in store.get_pending_approvals():
                if approval.get("request_id") != rid or approval.get("access_key_id") != access_key_id:
                    continue
                status = approval.get("status")
                if status in ("approved", "rejected", "cancelled", "expired") or (
                    status == "pending" and not approval.get("execution_started_at")
                ):
                    # A pending queue entry proves dispatch reached the gate,
                    # not that the action ran. The existing approval owns it.
                    async with self._lock:
                        record["dispatch_result"] = "approval_" + status
                        await self._save()
                break

    async def settle_known_outcomes(self, store: AccessKeyStore) -> int:
        """Drop the claims whose outcome is on record at startup; return how many.

        Settled means HA answered the agent or the queue holds a terminal record. What remains
        blocks the key until the operator reviews it, as a retry could apply the change twice.
        """
        terminal = {
            approval.get("request_id")
            for approval in store.get_pending_approvals()
            if approval.get("status") in TERMINAL_APPROVAL_STATUSES
            and isinstance(approval.get("request_id"), str)
        }

        async with self._lock:
            settled = [
                rid for rid, record in self._records.items()
                if rid not in self._active
                and (record.get("dispatch_result") == "received" or rid in terminal)
            ]
            if not settled:
                return 0
            removed = {rid: self._records.pop(rid) for rid in settled}
            try:
                await self._save()
            except Exception:
                self._records.update(removed)
                raise
        return len(settled)

    async def reviewed(self, rid: str) -> bool:
        """Persist one explicit review while preserving active and failed claims."""
        async with self._lock:
            record = self._records.get(rid)
            if record is None or rid in self._active or record.get("turn_id") in self._live_turns:
                return False
            del self._records[rid]
            try:
                await self._save()
            except Exception:
                self._records[rid] = record
                raise
            return True

    async def async_wipe(self, hass: HomeAssistant | None = None) -> None:
        async with self._lock:
            old = self._records
            self._records = {}
            try:
                await self._save()
            except Exception:
                self._records = old
                raise
            if hass is not None:
                for rid in old:
                    ir.async_delete_issue(hass, DOMAIN, f"agent_recovery_{rid}")

    def admin_records(self) -> list[dict]:
        """Return bounded dispatch metadata for the authenticated admin panel."""
        return [dict(row, access_key_id=access_key_id)
                for access_key_id in dict.fromkeys(r["access_key_id"] for r in self._records.values())
                for row in self.records(access_key_id)
                if row["status"] == "outcome_unknown"]


def current_turn() -> str | None:
    """The provider turn running in this context, or None outside one."""
    return _turn_id.get()


def recovery_turn(run: Callable) -> Callable:
    """Retain dispatch receipts until the entire provider turn succeeds.
    A turn succeeds once TURN_DELIVERED_EVENT was written live. A later client exit still
    completes the receipts, shielded from the cancellation; an interrupted delivery keeps
    them.
    """
    @functools.wraps(run)
    async def guarded(*args: Any, **kwargs: Any) -> Any:
        data = kwargs["data"] if "data" in kwargs else args[1]
        turn = uuid.uuid4().hex
        ctx = _turn_id.set(turn)
        data.agent_recovery._live_turns.add(turn)
        failed = False
        delivered = False
        cancel = kwargs.get("cancel")
        emit = kwargs.get("emit")
        if emit is not None:
            async def observe(name: str, payload: dict) -> None:
                nonlocal failed, delivered
                if name == "error" or (name == "notice" and payload.get("code") == "max_tokens_stop"):
                    failed = True
                await emit(name, payload)
                delivered = delivered or (name == TURN_DELIVERED_EVENT and not (cancel is not None and cancel.is_set()))
            kwargs["emit"] = observe
        try:
            result = await run(*args, **kwargs)
            if hasattr(result, "recovery_turn_id"):
                result.recovery_turn_id = turn
            if (not failed and (delivered or not (cancel is not None and cancel.is_set()))
                    and getattr(result, "outcome", "ok") == "ok"):
                await data.agent_recovery.complete_turn(turn)
            elif (store := getattr(data, "store", None)) is not None:
                await data.agent_recovery.release_unapplied(getattr(data, "hass", None), store, turn)
            return result
        except asyncio.CancelledError:
            if delivered and not failed:
                await asyncio.shield(data.agent_recovery.complete_turn(turn))
            raise
        finally:
            data.agent_recovery._live_turns.discard(turn)
            _turn_id.reset(ctx)
    return guarded


def tool_is_read_only(name: str) -> bool:
    """Use the server-owned catalog, never model-provided annotations."""

    canonical = _NATIVE_TOOL_NAMES.get(name, name)
    return _TOOL_ANNOTATIONS.get(canonical, {}).get("readOnlyHint") is True



# Services that only return data about a player, so a call to one leaves nothing to reconcile.
_READ_ONLY_SERVICES = frozenset({("media_player", "browse_media"), ("media_player", "search_media")})


def call_is_read_only(name: str, arguments: Any) -> bool:
    """Whether this call changes nothing: a read-only tool, or call_service on a data-only service.

    Only the server's own list of services counts, read from either argument shape call_service takes.
    """
    if tool_is_read_only(name):
        return True
    if name != "call_service" or not isinstance(arguments, dict):
        return False
    service = arguments.get("service")
    if isinstance(service, dict):
        pair = (service.get("domain"), service.get("name"))
    else:
        pair = (arguments.get("domain"), service)
    return all(isinstance(part, str) for part in pair) and pair in _READ_ONLY_SERVICES
