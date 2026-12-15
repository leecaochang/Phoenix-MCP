"""Tests for the approvals module (PendingApproval CRUD, lifecycle, expiry)."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from pathlib import Path
import re
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from homeassistant.components import persistent_notification
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant, callback
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.approvals import (
    PendingApproval,
    PendingApprovalCapacityError,
    STATUS_APPROVED,
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_REJECTED,
    async_cancel_approvals_for_access_key,
    collect_pending_approvals_for_wipe,
    async_create_pending_approval,
    async_expire_overdue_approval_records,
    get_approval,
    fire_approval_requested_event,
    list_approvals,
    REASON_EXECUTION_INTERRUPTED,
    REASON_RESTARTED,
    async_cancel_queued_approvals_at_startup,
    async_mark_execution_started,
    async_reconcile_interrupted_approvals,
    async_update_approval_status,
)
from custom_components.phoenix_mcp.approvals import create_approval_notification, notification_id_for_approval
from custom_components.phoenix_mcp.const import (
    CONFIG_RECOVERY_APPROVAL_ACCESS_KEY, DOMAIN, MAX_PENDING_APPROVALS_PER_ACCESS_KEY,
)
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from tests.runtime_fixtures import patch_readers


class _FakeStore:
    """Minimal store-like object for tests."""

    def __init__(self) -> None:
        self._pending: list[dict] = []
        self.async_save = AsyncMock()
        self.async_lock = asyncio.Lock()
        self._settings = GlobalSettings()

    def get_pending_approvals(self) -> list[dict]:
        return self._pending

    def set_pending_approvals(self, approvals: list[dict]) -> None:
        self._pending = approvals

    def get_settings(self) -> GlobalSettings:
        return self._settings

    async def async_patch_settings(self, **kwargs) -> GlobalSettings:
        self._settings = GlobalSettings.from_dict({**self._settings.to_dict(), **kwargs})
        return self._settings


@pytest.fixture
def store() -> _FakeStore:
    return _FakeStore()


def _notifications(hass: HomeAssistant) -> dict:
    """The persistent notifications Home Assistant holds now."""
    return persistent_notification._async_get_or_create_notifications(hass)


def _phoenix_events(hass: HomeAssistant) -> list[tuple[str, dict]]:
    """Phoenix's events on the real bus from now on, as (type, data)."""
    fired: list[tuple[str, dict]] = []

    @callback
    def _record(event) -> None:
        if event.event_type.startswith(DOMAIN):
            fired.append((event.event_type, dict(event.data)))

    hass.bus.async_listen(MATCH_ALL, _record)
    return fired


# --- async_create_pending_approval --------------------------------------------------


class TestCreate:
    @pytest.mark.asyncio
    async def test_returns_record_with_pending_status(self, store):
        record = await async_create_pending_approval(
            store,
            access_key_id="t1",
            access_key_name="alice",
            tool_name="restart_ha",
            cap_name="cap_restart",
            args={},
            diff={"kind": "system_action", "summary": "Restart"},
            request_id="rid-1",
        )
        assert record.status == STATUS_PENDING
        assert record.access_key_id == "t1"
        assert record.tool_name == "restart_ha"
        assert record.id.startswith("appr_")

    @pytest.mark.asyncio
    async def test_persists_to_storage(self, store):
        await async_create_pending_approval(
            store,
            access_key_id="t1", access_key_name="alice", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="rid",
        )
        assert len(store.get_pending_approvals()) == 1
        store.async_save.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_expires_at_in_future(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        assert record.expires_at > utcnow()
        delta = record.expires_at - record.created_at
        assert 55 <= delta.total_seconds() <= 65

    @pytest.mark.asyncio
    async def test_per_access_key_capacity_enforced(self, store):
        for i in range(MAX_PENDING_APPROVALS_PER_ACCESS_KEY):
            await async_create_pending_approval(
                store, access_key_id="t1", access_key_name="a", tool_name="x",
                cap_name="cap_restart", args={"i": i}, diff={}, request_id=f"r{i}",
            )
        with pytest.raises(PendingApprovalCapacityError):
            await async_create_pending_approval(
                store, access_key_id="t1", access_key_name="a", tool_name="x",
                cap_name="cap_restart", args={}, diff={}, request_id="overflow",
            )

    @pytest.mark.asyncio
    async def test_capacity_is_per_access_key(self, store):
        # Fill t1 to capacity, then verify t2 can still create.
        for i in range(MAX_PENDING_APPROVALS_PER_ACCESS_KEY):
            await async_create_pending_approval(
                store, access_key_id="t1", access_key_name="a", tool_name="x",
                cap_name="cap_restart", args={}, diff={}, request_id=f"r{i}",
            )
        record = await async_create_pending_approval(
            store, access_key_id="t2", access_key_name="b", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r-other",
        )
        assert record.access_key_id == "t2"


class TestCreateRechecksAuthorityUnderTheLock:
    """A key revoked while a gated call waits for the store lock queues nothing."""

    @staticmethod
    def _setup(hass: HomeAssistant, store):
        from types import SimpleNamespace

        from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionTree

        key = AccessKeyRecord(
            id="t1", name="alice", access_key_hash="h1", created_at=utcnow(),
            created_by="admin", permissions=PermissionTree(), cap_restart="confirm",
        )
        store.get_access_key_by_hash = lambda digest: key if digest == key.access_key_hash else None
        data = SimpleNamespace(store=store, ready=True, shutting_down=False)
        hass.data[DOMAIN] = data
        return key, data, hass

    async def _evaluate(self, key, data, hass, review=False):
        from custom_components.phoenix_mcp.approvals import async_evaluate_capability
        from custom_components.phoenix_mcp.request_authority import RequestAuthority, request_authority

        token = request_authority.set(RequestAuthority(hass, data, key.id, key.access_key_hash))
        try:
            return await async_evaluate_capability(
                "cap_restart", key, hass, data, tool_name="restart_ha", args={}, request_id="rid", review=review,
            )
        finally:
            request_authority.reset(token)

    @pytest.mark.asyncio
    async def test_revoked_during_the_lock_wait(self, hass: HomeAssistant, store):
        from custom_components.phoenix_mcp.request_authority import AuthorityChangedError

        key, data, hass = self._setup(hass, store)
        with patch("custom_components.phoenix_mcp.approvals.create_approval_notification") as notify, \
                patch("custom_components.phoenix_mcp.approvals.fire_approval_requested_event") as fire:
            async with store.async_lock:
                waiting = asyncio.ensure_future(self._evaluate(key, data, hass))
                await asyncio.sleep(0)
                assert not waiting.done()
                key.revoked = True
            with pytest.raises(AuthorityChangedError):
                await waiting
        assert store.get_pending_approvals() == []
        store.async_save.assert_not_awaited()
        notify.assert_not_called()
        fire.assert_not_called()

    @pytest.mark.asyncio
    async def test_a_valid_key_still_queues(self, hass: HomeAssistant, store):
        key, data, hass = self._setup(hass, store)
        with patch("custom_components.phoenix_mcp.approvals.create_approval_notification"), \
                patch("custom_components.phoenix_mcp.approvals.fire_approval_requested_event"):
            result = await self._evaluate(key, data, hass)
        assert result.approval is not None
        assert [entry["id"] for entry in store.get_pending_approvals()] == [result.approval.id]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(("mode", "reason"), [
        ("confirm", "This access key's cap_restart capability is set to Confirm."),
        ("allow", "An administrator must always review this action, whatever this access key's capability is set to."),
    ])
    async def test_the_agent_is_told_what_really_asked_for_the_review(self, hass: HomeAssistant, store, mode, reason):
        """An action reviewed for its content says so; the capability is blamed only when it is on Confirm."""
        from custom_components.phoenix_mcp.tool_common import _review_outline

        key, data, hass = self._setup(hass, store)
        key.cap_restart = mode
        with patch_readers("custom_components.phoenix_mcp.approvals.create_approval_notification"), \
                patch_readers("custom_components.phoenix_mcp.approvals.fire_approval_requested_event"):
            result = await self._evaluate(key, data, hass, review=True)
        assert _review_outline(result.approval)["why_approval"] == reason


# --- get / list ---------------------------------------------------------------


class TestGetAndList:
    @pytest.mark.asyncio
    async def test_get_returns_record(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
        )
        fetched = get_approval(store, record.id)
        assert fetched is not None
        assert fetched.id == record.id

    def test_get_returns_none_for_missing(self, store):
        assert get_approval(store, "appr_does_not_exist") is None

    @pytest.mark.asyncio
    async def test_list_filters_by_status(self, store):
        a = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        b = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        async with store.async_lock:
            await async_update_approval_status(store, b.id, status=STATUS_APPROVED)
        pending = list_approvals(store, status=STATUS_PENDING)
        approved = list_approvals(store, status=STATUS_APPROVED)
        assert [r.id for r in pending] == [a.id]
        assert [r.id for r in approved] == [b.id]

    @pytest.mark.asyncio
    async def test_list_filters_by_access_key(self, store):
        a = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        await async_create_pending_approval(
            store, access_key_id="t2", access_key_name="b", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        result = list_approvals(store, access_key_id="t1")
        assert [r.id for r in result] == [a.id]


# --- async_update_approval_status ---------------------------------------------------


class TestUpdateStatus:
    @pytest.mark.asyncio
    async def test_approves_pending(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
        )
        async with store.async_lock:
            updated = await async_update_approval_status(
                store, record.id,
                status=STATUS_APPROVED,
                approved_by_user_id="user1",
                result={"ok": True},
            )
        assert updated.status == STATUS_APPROVED
        assert updated.approved_by_user_id == "user1"
        assert updated.result == {"ok": True}
        assert updated.resolved_at is not None

    @pytest.mark.asyncio
    async def test_idempotent_on_terminal(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
        )
        async with store.async_lock:
            await async_update_approval_status(store, record.id, status=STATUS_APPROVED)
            second = await async_update_approval_status(
                store, record.id, status=STATUS_REJECTED,
                closure_reason="too_late",
            )
        # Second call observes the existing terminal state without overwriting.
        assert second.status == STATUS_APPROVED
        assert second.closure_reason is None

    @pytest.mark.asyncio
    async def test_returns_none_for_missing(self, store):
        async with store.async_lock:
            result = await async_update_approval_status(store, "appr_missing", status=STATUS_REJECTED)
        assert result is None


# --- async_cancel_queued_approvals_at_startup ------------------------------------------


class TestCancelQueuedAtStartup:
    """A restart drops the requests nobody is waiting for any more."""

    @pytest.mark.asyncio
    async def test_cancels_every_queued_request_and_leaves_decided_ones(self, store):
        queued = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        other = await async_create_pending_approval(
            store, access_key_id="t2", access_key_name="b", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        decided = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="r3",
        )
        async with store.async_lock:
            await async_update_approval_status(store, decided.id, status=STATUS_APPROVED)
            cancelled = await async_cancel_queued_approvals_at_startup(store)

        assert sorted(c.id for c in cancelled) == sorted([queued.id, other.id])
        for approval_id in (queued.id, other.id):
            record = get_approval(store, approval_id)
            assert record.status == STATUS_CANCELLED
            assert record.closure_reason == REASON_RESTARTED
            assert record.resolved_at is not None
        assert get_approval(store, decided.id).status == STATUS_APPROVED

    @pytest.mark.asyncio
    async def test_nothing_queued_saves_nothing(self, store):
        async with store.async_lock:
            assert await async_cancel_queued_approvals_at_startup(store) == []

    @pytest.mark.asyncio
    async def test_an_interrupted_execution_keeps_its_own_outcome(self, store):
        """Reconciliation runs first; a claim that may have applied stays failed."""
        running = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        async with store.async_lock:
            await async_mark_execution_started(store, running.id, approved_by_user_id="admin-1")
            await async_reconcile_interrupted_approvals(store)
            await async_cancel_queued_approvals_at_startup(store)
        record = get_approval(store, running.id)
        assert record.status == STATUS_FAILED
        assert record.closure_reason == REASON_EXECUTION_INTERRUPTED


    @pytest.mark.asyncio
    @pytest.mark.parametrize(("tool", "restarted", "status"), [
        ("restart_ha", True, STATUS_APPROVED), ("restart_ha", False, STATUS_FAILED), ("reload_integration", True, STATUS_FAILED),
    ], ids=["restart-at-startup", "restart-in-a-sweep", "other-tool-at-startup"])
    async def test_a_restart_that_stopped_its_own_run_is_approved_at_startup(self, store, caplog, tool, restarted, status):
        """The restart is why the process stopped, so its outcome is known and not warned about; nothing else's is."""
        running = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name=tool,
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        async with store.async_lock:
            await async_mark_execution_started(store, running.id, approved_by_user_id="admin-1")
            changed = await async_reconcile_interrupted_approvals(store, restarted=restarted)
        record = get_approval(store, running.id)
        assert [item.id for item in changed] == [running.id] and record.status == status
        assert record.closure_reason == (None if status == STATUS_APPROVED else REASON_EXECUTION_INTERRUPTED)
        assert ("never reported an outcome" in caplog.text) is (status == STATUS_FAILED)


# --- async_cancel_approvals_for_access_key ----------------------------------------------


class TestCancelForAccessKey:
    @pytest.mark.asyncio
    async def test_cancels_only_pending(self, store):
        a = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        b = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        async with store.async_lock:
            await async_update_approval_status(store, a.id, status=STATUS_APPROVED)
        cancelled = await async_cancel_approvals_for_access_key(store, "t1", "access_key_revoked")
        assert [c.id for c in cancelled] == [b.id]
        assert cancelled[0].status == STATUS_CANCELLED
        assert get_approval(store, b.id).status == STATUS_CANCELLED
        assert get_approval(store, a.id).status == STATUS_APPROVED

    @pytest.mark.asyncio
    async def test_does_not_touch_other_access_keys(self, store):
        await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        b = await async_create_pending_approval(
            store, access_key_id="t2", access_key_name="b", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        await async_cancel_approvals_for_access_key(store, "t1", "access_key_revoked")
        assert get_approval(store, b.id).status == STATUS_PENDING

    @pytest.mark.asyncio
    async def test_skips_in_progress_ids(self, store):
        # An approval whose saved action is mid-execution must not be flipped
        # out from under the executor, matching the expiry sweep's protection.
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        cancelled = await async_cancel_approvals_for_access_key(
            store, "t1", "access_key_revoked", skip_ids={record.id},
        )
        assert cancelled == []
        assert get_approval(store, record.id).status == STATUS_PENDING

    @pytest.mark.asyncio
    async def test_access_key_cleanup_surfaces_a_stale_execution_as_interrupted(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        async with store.async_lock:
            assert await async_mark_execution_started(
                store, record.id, approved_by_user_id="admin",
            )

        async with store.async_lock:
            changed = await async_cancel_approvals_for_access_key(
                store, "t1", "access_key_revoked",
            )

        assert [item.id for item in changed] == [record.id]
        assert changed[0].status == STATUS_FAILED
        assert changed[0].closure_reason == REASON_EXECUTION_INTERRUPTED
        assert "execution_started_at" not in store.get_pending_approvals()[0]


# --- collect_pending_approvals_for_wipe ---------------------------------------


class TestCollectForWipe:
    @pytest.mark.asyncio
    async def test_returns_cancelled_records_for_every_pending(self, store):
        a = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r1",
        )
        b = await async_create_pending_approval(
            store, access_key_id="t2", access_key_name="b", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r2",
        )
        async with store.async_lock:
            await async_update_approval_status(store, b.id, status=STATUS_APPROVED)

        collected = collect_pending_approvals_for_wipe(store, "phoenix_mcp_data_wiped")

        # Only the still-pending record; spans all access keys (no per-access-key filter).
        assert [c.id for c in collected] == [a.id]
        assert collected[0].status == STATUS_CANCELLED
        assert collected[0].closure_reason == "phoenix_mcp_data_wiped"

    def test_read_only_does_not_mutate_store(self, store):
        # It must not persist or flip statuses: async_wipe clears the queue.
        store.set_pending_approvals([
            {"id": "ap1", "access_key_id": "gone", "tool_name": "x",
             "status": STATUS_PENDING, "created_at": "2026-07-10T00:00:00+00:00",
             "expires_at": "2026-07-10T01:00:00+00:00"},
        ])
        collect_pending_approvals_for_wipe(store, "phoenix_mcp_data_wiped")
        assert store.get_pending_approvals()[0]["status"] == STATUS_PENDING
        store.async_save.assert_not_called()


# --- async_expire_overdue_approval_records ------------------------------------------


class TestExpire:
    @pytest.mark.asyncio
    async def test_expires_overdue(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        # Backdate the record so it appears overdue.
        raw = store.get_pending_approvals()
        raw[0]["expires_at"] = (utcnow() - timedelta(minutes=5)).isoformat()
        store.set_pending_approvals(raw)
        expired = await async_expire_overdue_approval_records(store)
        assert len(expired) == 1
        assert get_approval(store, record.id).status == STATUS_EXPIRED

    @pytest.mark.asyncio
    async def test_expires_at_exactly_the_deadline_and_not_before(self, store, freezer):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        raw = store.get_pending_approvals()
        raw[0]["expires_at"] = (utcnow() + timedelta(microseconds=1)).isoformat()
        store.set_pending_approvals(raw)
        assert await async_expire_overdue_approval_records(store) == []
        assert get_approval(store, record.id).status == STATUS_PENDING
        freezer.tick(timedelta(microseconds=1))
        assert [e.id for e in await async_expire_overdue_approval_records(store)] == [record.id]
        assert get_approval(store, record.id).status == STATUS_EXPIRED

    @pytest.mark.asyncio
    async def test_does_not_expire_in_window(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        expired = await async_expire_overdue_approval_records(store)
        assert expired == []
        assert get_approval(store, record.id).status == STATUS_PENDING

    @pytest.mark.asyncio
    async def test_does_not_re_expire_terminal(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        async with store.async_lock:
            await async_update_approval_status(store, record.id, status=STATUS_APPROVED)
        # Backdate again; this must not flip approved to expired.
        raw = store.get_pending_approvals()
        raw[0]["expires_at"] = (utcnow() - timedelta(minutes=5)).isoformat()
        store.set_pending_approvals(raw)
        expired = await async_expire_overdue_approval_records(store)
        assert expired == []
        assert get_approval(store, record.id).status == STATUS_APPROVED

    @pytest.mark.asyncio
    async def test_skips_in_progress_ids(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        raw = store.get_pending_approvals()
        raw[0]["expires_at"] = (utcnow() - timedelta(minutes=5)).isoformat()
        store.set_pending_approvals(raw)

        expired = await async_expire_overdue_approval_records(store, skip_ids={record.id})

        assert expired == []
        assert get_approval(store, record.id).status == STATUS_PENDING

    @pytest.mark.asyncio
    async def test_returns_expired_records(self, store):
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="a", tool_name="x",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
            ttl_seconds=60,
        )
        raw = store.get_pending_approvals()
        raw[0]["expires_at"] = (utcnow() - timedelta(minutes=5)).isoformat()
        store.set_pending_approvals(raw)

        expired = await async_expire_overdue_approval_records(store)

        assert [approval.id for approval in expired] == [record.id]
        assert expired[0].status == STATUS_EXPIRED


# --- expiry archival cancels queued approvals ---------------------------------


class TestExpiredAccessKeyCancelsApprovals:
    @pytest.mark.asyncio
    async def test_archive_expired_access_key_rechecks_current_expiry_under_lock(self, hass: HomeAssistant, store):
        """A concurrent expiry extension wins over an older timer snapshot."""
        from custom_components.phoenix_mcp.access_key_auth import async_archive_expired_access_key

        stale = MagicMock(id="tok-exp", name="alice")
        stale.expires_at = utcnow() - timedelta(seconds=1)
        current = MagicMock(id="tok-exp", name="alice")
        current.expires_at = utcnow() + timedelta(hours=1)
        store.get_access_key_by_id = MagicMock(return_value=current)
        store.async_archive_access_key = AsyncMock()
        data = MagicMock(
            store=store,
            approvals_in_progress=set(),
            expiry_timers={},
        )
        data.settings_update_lock = asyncio.Lock()
        fired = _phoenix_events(hass)

        await async_archive_expired_access_key(hass, data, stale)
        await hass.async_block_till_done()

        store.async_archive_access_key.assert_not_awaited()
        assert fired == []

    @pytest.mark.asyncio
    async def test_archive_expired_access_key_cancels_and_notifies(self, hass: HomeAssistant, store):
        """Access key expiry runs the same approval-queue hygiene as revoke: pending
        approvals flip to cancelled (reason access_key_expired), notifications are
        dismissed, and phoenix_mcp_approval_resolved fires for each."""
        from unittest.mock import MagicMock, patch

        from custom_components.phoenix_mcp.access_key_auth import async_archive_expired_access_key

        record = await async_create_pending_approval(
            store, access_key_id="tok-exp", access_key_name="a", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="r",
        )
        store.async_archive_access_key = AsyncMock(return_value=MagicMock())

        data = MagicMock()
        data.store = store
        data.approvals_in_progress = set()
        data.expiry_timers = {}
        data.settings_update_lock = asyncio.Lock()
        data.async_on_access_key_archived = None
        access_key = MagicMock()
        access_key.id = "tok-exp"
        access_key.name = "alice"
        access_key.expires_at = utcnow() - timedelta(seconds=1)
        store.get_access_key_by_id = MagicMock(return_value=access_key)
        fired = _phoenix_events(hass)

        with patch(
            "custom_components.phoenix_mcp.access_key_auth.dismiss_approval_notification"
        ) as dismiss:
            await async_archive_expired_access_key(hass, data, access_key)
        await hass.async_block_till_done()

        assert get_approval(store, record.id).status == STATUS_CANCELLED
        assert get_approval(store, record.id).closure_reason == "access_key_expired"
        dismiss.assert_called_once_with(hass, record.id)
        row = data.audit.record.call_args_list[0].kwargs
        assert (row["method"], row["request_id"], row["access_key_id"]) == ("approval/cancelled", "r", "tok-exp")
        assert row["payload"] == {"approval_id": record.id, "reason": "access_key_expired"}
        resolved = [data for event_type, data in fired if event_type == "phoenix_mcp_approval_resolved"]
        assert [p["approval_id"] for p in resolved] == [record.id]

    async def test_archive_expired_access_key_clears_assist_binding(self, hass: HomeAssistant, store):
        """Expiry clears the Assist binding + voice-agent access key if they pointed at
        the expiring access key, and re-syncs the voice agent."""
        from unittest.mock import MagicMock, patch

        from custom_components.phoenix_mcp.access_key_auth import async_archive_expired_access_key

        await store.async_patch_settings(assist_bound_access_key_id="tok-exp", voice_agent_access_key_id="tok-exp")
        store.async_archive_access_key = AsyncMock(return_value=MagicMock())

        data = MagicMock()
        data.store = store
        data.approvals_in_progress = set()
        data.expiry_timers = {}
        data.settings_update_lock = asyncio.Lock()
        data.async_on_access_key_archived = None
        data.async_sync_voice_agent = MagicMock()
        access_key = MagicMock()
        access_key.id = "tok-exp"
        access_key.name = "alice"
        access_key.expires_at = utcnow() - timedelta(seconds=1)
        store.get_access_key_by_id = MagicMock(return_value=access_key)

        with patch("custom_components.phoenix_mcp.access_key_auth.dismiss_approval_notification"):
            await async_archive_expired_access_key(hass, data, access_key)

        assert store.get_settings().assist_bound_access_key_id is None
        assert store.get_settings().voice_agent_access_key_id is None
        data.async_sync_voice_agent.assert_called_once()


# --- to_dict / from_dict round trip -----------------------------------------


class TestRecordSerialization:
    def test_round_trip(self):
        original = PendingApproval(
            id="appr_test",
            access_key_id="t1",
            access_key_name="alice",
            tool_name="restart_ha",
            cap_name="cap_restart",
            args={"k": "v"},
            diff={"kind": "system_action", "summary": "Restart"},
            status=STATUS_PENDING,
            created_at=utcnow(),
            expires_at=utcnow() + timedelta(seconds=60),
            request_id="rid",
        )
        roundtrip = PendingApproval.from_dict(original.to_dict())
        assert roundtrip.id == original.id
        assert roundtrip.tool_name == original.tool_name
        assert roundtrip.args == original.args
        assert roundtrip.diff == original.diff

    def test_is_terminal(self):
        for status in (
            STATUS_APPROVED,
            STATUS_REJECTED,
            STATUS_FAILED,
            STATUS_EXPIRED,
            STATUS_CANCELLED,
        ):
            r = PendingApproval(
                id="x", access_key_id="t", access_key_name="n", tool_name="x",
                cap_name="c", args={}, diff={}, status=status,
                created_at=utcnow(), expires_at=utcnow(), request_id="r",
            )
            assert r.is_terminal() is True
        r = PendingApproval(
            id="x", access_key_id="t", access_key_name="n", tool_name="x",
            cap_name="c", args={}, diff={}, status=STATUS_PENDING,
            created_at=utcnow(), expires_at=utcnow(), request_id="r",
        )
        assert r.is_terminal() is False


class TestNotificationGating:
    """create_approval_notification honours the notify_on_approval setting."""

    def _approval(self) -> PendingApproval:
        return PendingApproval(
            id="appr_x", access_key_id="t", access_key_name="codex", tool_name="call_service",
            cap_name="cap_physical_control", args={}, diff={}, status=STATUS_PENDING,
            created_at=utcnow(), expires_at=utcnow(), request_id="r",
        )

    def _data(self, *, notify: bool) -> MagicMock:
        data = MagicMock()
        data.store.get_settings = MagicMock(return_value=GlobalSettings(notify_on_approval=notify))
        return data

    def test_suppressed_when_disabled(self, hass):
        hass.data[DOMAIN] = self._data(notify=False)
        create_approval_notification(hass, self._approval())
        assert _notifications(hass) == {}

    def test_fired_when_enabled(self, hass):
        hass.data[DOMAIN] = self._data(notify=True)
        create_approval_notification(hass, self._approval())
        shown = _notifications(hass)
        assert list(shown) == [notification_id_for_approval("appr_x")]
        assert "/phoenix-mcp/approvals/appr_x" in shown[notification_id_for_approval("appr_x")]["message"]

    def test_configuration_recovery_is_named_not_an_access_key(self, hass):
        """Recovery approvals belong to no access key, so the text names the recovery."""
        hass.data[DOMAIN] = self._data(notify=True)
        approval = self._approval()
        approval.access_key_id = CONFIG_RECOVERY_APPROVAL_ACCESS_KEY
        approval.access_key_name = "Phoenix MCP"
        create_approval_notification(hass, approval)
        message = _notifications(hass)[notification_id_for_approval("appr_x")]["message"]
        assert message.startswith("Configuration recovery needs review")
        assert "Access key" not in message
        assert "/phoenix-mcp/approvals/appr_x" in message


@pytest.mark.parametrize("notify", [False, True])
async def test_requested_event_has_bound_review_link_without_configuration(hass, store, notify):
    data = MagicMock()
    data.store.get_settings.return_value = GlobalSettings(notify_on_approval=notify)
    hass.data[DOMAIN] = data
    secret = "sensitive-configuration-" + "x" * 100_000
    approval = await async_create_pending_approval(
        store, access_key_id="t1", access_key_name="Notification test", tool_name="edit_blueprint",
        cap_name="cap_blueprint_write",
        args={"content": secret, "review_url": "https://untrusted.example/approve"},
        diff={"before": secret, "after": secret, "targets": ["sensor.hidden"]},
        request_id="private-request", client_ip="192.0.2.1",
    )
    events = []

    @callback
    def capture(event):
        events.append(event.data)

    unsubscribe = hass.bus.async_listen(f"{DOMAIN}_approval_requested", capture)
    try:
        create_approval_notification(hass, approval)
        fire_approval_requested_event(hass, approval)
        await hass.async_block_till_done()
        assert len(_notifications(hass)) == int(notify)
        assert len(events) == 1
        event = events[0]
        assert event["approval_id"] == approval.id
        assert event["review_url"] == f"/phoenix-mcp/approvals/{approval.id}"
        assert set(event) == {
            "approval_id", "access_key_id", "access_key_name", "tool_name", "cap_name",
            "review_url", "expires_at", "timestamp",
        }
        encoded = json.dumps(event)
        assert len(encoded) < 1_024
        assert "sensitive-configuration" not in encoded
        assert "sensor.hidden" not in encoded and "untrusted.example" not in encoded
        assert get_approval(store, approval.id).status == STATUS_PENDING
    finally:
        unsubscribe()


async def test_requested_events_keep_identical_requests_separate(hass, store):
    approvals = [await async_create_pending_approval(
        store, access_key_id="t1", access_key_name="Notification test", tool_name="restart_ha",
        cap_name="cap_restart", args={}, diff={}, request_id=f"request-{number}",
    ) for number in range(2)]
    events = []

    @callback
    def capture(event):
        events.append(event.data)

    unsubscribe = hass.bus.async_listen(f"{DOMAIN}_approval_requested", capture)
    try:
        for approval in approvals:
            fire_approval_requested_event(hass, approval)
        await hass.async_block_till_done()
        assert [event["approval_id"] for event in events] == [approval.id for approval in approvals]
        assert len({event["review_url"] for event in events}) == 2
        assert all(event["review_url"].endswith(event["approval_id"]) for event in events)
        assert all(get_approval(store, approval.id).status == STATUS_PENDING for approval in approvals)
    finally:
        unsubscribe()


async def test_documented_notification_automation_only_opens_bound_review(hass, store):
    page = (Path(__file__).resolve().parents[1] / "frontend_src/guide/topics/en/topic.running.md").read_text()
    example = re.search(r"```yaml\n(.*?event_type: phoenix_mcp_approval_requested.*?)```", page, re.DOTALL)
    assert example is not None
    config = yaml.safe_load(example.group(1))
    notifications = []

    @callback
    def notify(call):
        notifications.append(call.data)

    hass.services.async_register("notify", "mobile_app_your_device", notify)
    assert await async_setup_component(hass, "automation", {"automation": [config]})
    approvals = [await async_create_pending_approval(
        store, access_key_id="t1", access_key_name="Notification test", tool_name="restart_ha",
        cap_name="cap_restart", args={}, diff={}, request_id=f"request-{number}",
    ) for number in range(2)]
    for approval in approvals:
        fire_approval_requested_event(hass, approval)
    await hass.async_block_till_done()
    assert len(notifications) == 2
    for notification, approval in zip(notifications, approvals, strict=True):
        data = notification["data"]
        assert data["url"] == data["clickAction"] == f"/phoenix-mcp/approvals/{approval.id}"
        assert data["tag"] == f"phoenix_approval_{approval.id}"
        assert get_approval(store, approval.id).status == STATUS_PENDING
    for wrong_url in ("https://untrusted.example/approve", f"/phoenix-mcp/approvals/{approvals[1].id}"):
        hass.bus.async_fire(f"{DOMAIN}_approval_requested", {
            "approval_id": approvals[0].id, "review_url": wrong_url,
        })
    await hass.async_block_till_done()
    assert len(notifications) == 2
    assert all(get_approval(store, approval.id).status == STATUS_PENDING for approval in approvals)


class TestArgsRedaction:
    """Approval args are redacted in the admin-facing serialisation but kept raw
    on the persistence path so the approved-action executor can re-run them."""

    def _approval(self) -> PendingApproval:
        now = utcnow()
        return PendingApproval(
            id="a1", access_key_id="t", access_key_name="n", tool_name="edit_blueprint",
            cap_name="cap_blueprint_write",
            args={"domain": "automation", "path": "author/secrets.yaml", "content": "api_key: abc123secret"},
            diff={}, status=STATUS_PENDING,
            created_at=now, expires_at=now, request_id="r",
        )

    def test_the_admin_view_shows_args_as_sent_but_masks_what_signs_in(self):
        approval = self._approval()
        approval.args["note"] = "use phx_" + "d" * 64
        approval.args["wifi"] = "password: hunter2hunter2"
        d = approval.to_dict()
        assert d["args"]["content"] == "api_key: <redacted>"
        assert d["args"]["wifi"] == "password: hunter2hunter2"
        assert d["args"]["path"] == "author/secrets.yaml"
        assert "phx_" + "d" * 64 not in d["args"]["note"]

    def test_persistence_to_dict_keeps_raw_args(self):
        d = self._approval().to_dict(redact_args=False)
        assert d["args"]["content"] == "api_key: abc123secret"

    def test_executor_only_approval_bindings_are_never_projected(self):
        approval = self._approval()
        approval.args["_config_entry_private_identity_fingerprint"] = "private-hash"
        assert approval.to_dict()["args"][
            "_config_entry_private_identity_fingerprint"
        ] == "<redacted>"
        assert approval.to_dict(redact_args=False)["args"][
            "_config_entry_private_identity_fingerprint"
        ] == "private-hash"

    @pytest.mark.asyncio
    async def test_created_approval_persists_raw_args(self, store):
        await async_create_pending_approval(
            store, access_key_id="t", access_key_name="n", tool_name="edit_blueprint",
            cap_name="cap_blueprint_write",
            args={"content": "api_key: abc123secret"}, diff={}, request_id="r",
        )
        stored = store.get_pending_approvals()[0]
        assert stored["args"]["content"] == "api_key: abc123secret"


# --- interrupted execution ----------------------------------------------------


class TestInterruptedExecution:
    """A crash between the side effect and its recorded outcome.

    The in-memory claim in data.approvals_in_progress guards a double-click but dies
    with the process. The executor runs outside the store lock and the terminal
    status is written afterwards, so a stop in that window must leave a durable
    marker rather than an untouched pending record whose action may already have
    applied (approving it again would apply it twice).
    """

    async def _pending(self, store) -> str:
        approval = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="tok", tool_name="call_service",
            cap_name="cap_physical_control", args={}, diff={}, request_id="r",
        )
        return approval.id

    @pytest.mark.asyncio
    async def test_marker_is_written_before_the_executor_runs(self, store):
        approval_id = await self._pending(store)

        await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        )

        entry = store.get_pending_approvals()[0]
        # Still pending: the marker records that it MIGHT have applied, and the
        # record only becomes terminal once the executor actually reports.
        assert entry["status"] == STATUS_PENDING
        assert entry["approved_by_user_id"] == "admin"
        assert entry["approved_at"] == entry["execution_started_at"]
        assert entry["execution_started_at"] is not None

    @pytest.mark.asyncio
    async def test_a_restart_mid_execution_resolves_rather_than_re_offering(self, store):
        approval_id = await self._pending(store)
        await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        )

        # A new process reads the store back and reconciles.
        changed = await async_reconcile_interrupted_approvals(store)

        assert [a.id for a in changed] == [approval_id]
        entry = store.get_pending_approvals()[0]
        assert entry["status"] == STATUS_FAILED
        assert entry["closure_reason"] == REASON_EXECUTION_INTERRUPTED
        # Approving it again is the one unrecoverable outcome, so the record must
        # not be pending any more.
        assert get_approval(store, approval_id).status != STATUS_PENDING

    @pytest.mark.asyncio
    async def test_reconciliation_skips_a_still_live_execution_claim(self, store):
        approval_id = await self._pending(store)
        await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        )

        changed = await async_reconcile_interrupted_approvals(
            store,
            skip_ids={approval_id},
        )

        assert changed == []
        entry = store.get_pending_approvals()[0]
        assert entry["status"] == STATUS_PENDING
        assert entry["execution_started_at"]

    @pytest.mark.asyncio
    async def test_an_untouched_pending_approval_is_left_alone(self, store):
        # The whole point is telling "nobody acted on this" apart from "someone started
        # acting and the answer was lost". Resolving both would throw away every
        # approval waiting in the queue at a restart.
        approval_id = await self._pending(store)

        changed = await async_reconcile_interrupted_approvals(store)

        assert changed == []
        assert get_approval(store, approval_id).status == STATUS_PENDING

    @pytest.mark.asyncio
    async def test_a_completed_execution_clears_the_marker(self, store):
        approval_id = await self._pending(store)
        await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        )

        await async_update_approval_status(
            store, approval_id, status=STATUS_APPROVED, approved_by_user_id="admin",
        )

        entry = store.get_pending_approvals()[0]
        assert "execution_started_at" not in entry
        # And a later startup has nothing to reconcile.
        assert await async_reconcile_interrupted_approvals(store) == []

    @pytest.mark.asyncio
    async def test_an_unwritable_store_refuses_rather_than_running_unmarked(self, store):
        """Fail closed: an unwritable store refuses the approval instead of running unmarked.

        The same store persists the terminal status afterwards, so a disk that cannot
        take the marker cannot record the outcome either. Executing anyway leaves a
        pending record whose action has run with no trace saying so, which is the
        replay the marker exists to prevent.
        """
        approval_id = await self._pending(store)
        store.async_save = AsyncMock(side_effect=OSError("disk full"))

        assert await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        ) is False
        # Still pending and still approvable once the disk is writable, with no
        # half-written marker left to be reconciled away at the next startup.
        assert get_approval(store, approval_id).status == STATUS_PENDING
        assert "execution_started_at" not in store.get_pending_approvals()[0]

    @pytest.mark.asyncio
    async def test_a_durable_marker_reports_success(self, store):
        approval_id = await self._pending(store)
        assert await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        ) is True

    @pytest.mark.asyncio
    async def test_an_already_resolved_approval_reports_failure(self, store):
        # Nothing to mark, so nothing may run: the caller treats False as "do not
        # execute", and a terminal record must never be executed again.
        approval_id = await self._pending(store)
        await async_update_approval_status(
            store, approval_id, status=STATUS_APPROVED, approved_by_user_id="admin")

        assert await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        ) is False

    @pytest.mark.asyncio
    async def test_the_marker_survives_a_store_round_trip(self, store):
        # It is only worth anything if it is still there in the NEXT process.
        approval_id = await self._pending(store)
        await async_mark_execution_started(
            store, approval_id, approved_by_user_id="admin",
        )

        reloaded = PendingApproval.from_dict(store.get_pending_approvals()[0])

        assert reloaded.execution_started_at is not None
        assert PendingApproval.from_dict(
            reloaded.to_dict(redact_args=False)
        ).execution_started_at == reloaded.execution_started_at


async def test_terminal_retention_bounds_history_but_preserves_uncertain_and_pending(store):
    from custom_components.phoenix_mcp.approvals import async_prune_terminal_approvals
    from custom_components.phoenix_mcp.const import APPROVAL_HISTORY_LIMIT
    now = utcnow()
    old = (now - timedelta(hours=2)).isoformat()
    rows = [{"id": str(i), "status": STATUS_APPROVED, "resolved_at": old,
             "args": {"content": "private"}, "diff": {"before": "private"}, "result": "private"}
            for i in range(APPROVAL_HISTORY_LIMIT + 30)]
    protected = [
        {"id": "pending", "status": STATUS_PENDING, "args": {"content": "retain"}},
        {"id": "interrupted", "status": STATUS_FAILED, "closure_reason": REASON_EXECUTION_INTERRUPTED, "args": {"content": "retain"}},
        {"id": "marker", "status": STATUS_APPROVED, "execution_started_at": old},
        {"id": "claimed", "status": STATUS_APPROVED, "resolved_at": old},
        {"id": "corrupt-time", "status": STATUS_APPROVED, "resolved_at": 123},
    ]
    rows += protected + [{"id": "too-old", "status": STATUS_REJECTED,
                          "resolved_at": (now - timedelta(days=8)).isoformat()}]
    store.set_pending_approvals(rows)
    await async_prune_terminal_approvals(store, skip_ids={"claimed"})
    retained = store.get_pending_approvals()
    assert len(retained) == APPROVAL_HISTORY_LIMIT + len(protected)
    assert retained[:len(protected)] == protected
    assert all(row["args"] == {} and row["diff"] == {} and row["result"] is None for row in retained[len(protected):])
    assert not any(row["id"] == "too-old" for row in retained)
    store.async_save.reset_mock()
    await async_prune_terminal_approvals(store, skip_ids={"claimed"})
    store.async_save.assert_not_awaited()


async def test_interrupted_approvals_stay_but_drop_their_payload_after_the_history_window(store):
    """An interrupted approval is kept as the record of an outcome nobody saw.

    Its raw arguments were kept for good; now they
    go once the history window passes, as the operator has had that long to check.
    """
    from custom_components.phoenix_mcp.approvals import async_prune_terminal_approvals
    from custom_components.phoenix_mcp.const import APPROVAL_HISTORY_DAYS
    now = utcnow()
    payload = {"args": {"code": "private"}, "diff": {"before": "private"}, "result": "private"}
    recent = {"id": "recent", "status": STATUS_FAILED, "closure_reason": REASON_EXECUTION_INTERRUPTED,
              "resolved_at": (now - timedelta(days=APPROVAL_HISTORY_DAYS - 1)).isoformat(), **payload}
    old = {"id": "old", "status": STATUS_FAILED, "closure_reason": REASON_EXECUTION_INTERRUPTED,
           "resolved_at": (now - timedelta(days=APPROVAL_HISTORY_DAYS + 1)).isoformat(), **payload}
    store.set_pending_approvals([recent, old])
    await async_prune_terminal_approvals(store)
    kept = {row["id"]: row for row in store.get_pending_approvals()}
    assert kept["recent"] == recent
    assert kept["old"]["status"] == STATUS_FAILED and kept["old"]["closure_reason"] == REASON_EXECUTION_INTERRUPTED
    assert kept["old"]["args"] == {} and kept["old"]["diff"] == {} and kept["old"]["result"] is None


async def test_device_codes_reach_the_reviewer_and_the_executor(store):
    """A disarm code reaches the reviewing administrator: no agent or model reads the view or the diff.

    The executor re-runs the saved args, so they keep the code too.
    """
    from custom_components.phoenix_mcp.approvals import async_create_pending_approval
    args = {"domain": "alarm_control_panel", "service": "alarm_disarm",
            "entity_id": "alarm_control_panel.home", "service_data": {"code": "4321"}}
    diff = {"domain": "alarm_control_panel", "service": "alarm_disarm", "service_data": {"code": "4321"},
            "requested_entity_ids": ["alarm_control_panel.home"]}
    async with store.async_lock:
        record = await async_create_pending_approval(
            store, access_key_id="t1", access_key_name="alice", tool_name="call_service",
            cap_name="cap_physical_control", args=args, diff=diff, request_id="rid-code",
        )
    public = record.to_dict()
    assert public["args"]["service_data"]["code"] == "4321"
    assert public["diff"]["service_data"]["code"] == "4321"
    assert public["args"]["entity_id"] == "alarm_control_panel.home"
    assert record.to_dict(redact_args=False)["args"]["service_data"]["code"] == "4321"


async def test_failed_retention_persistence_restores_original_payloads(store):
    from custom_components.phoenix_mcp.approvals import async_prune_terminal_approvals
    original = [{"id": "old", "status": STATUS_APPROVED, "args": {"content": "retain"},
                 "resolved_at": (utcnow() - timedelta(hours=2)).isoformat()}]
    store.set_pending_approvals(original)
    store.async_save.side_effect = OSError("unwritable")
    with pytest.raises(OSError):
        await async_prune_terminal_approvals(store)
    assert store.get_pending_approvals() == original
