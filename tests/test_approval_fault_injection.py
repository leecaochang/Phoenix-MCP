"""Faults during an approval: cancellation at each stage of the claim, corrupt stored rows.

Runs over HA's real router against a real store. Home Assistant's server cancels a handler
when its client leaves, so the action has a task of its own that outlives the handler; the
disconnect tests use a real socket on a server configured the same way. Most faults here
cancel the task that is running the action, which is how a stopping Home Assistant reaches it.
"""

from homeassistant.core import callback
import asyncio
from contextlib import contextmanager, suppress
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import aiohttp
from aiohttp.test_utils import TestClient, TestServer, make_mocked_request
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry
import pytest

import custom_components.phoenix_mcp as phoenix
from custom_components.phoenix_mcp.admin import approvals as admin_approvals
from custom_components.phoenix_mcp.admin.approvals import _approve_approval
from custom_components.phoenix_mcp.approvals import (
    STATUS_CANCELLED,
    STATUS_EXPIRED,
    STATUS_FAILED,
    STATUS_PENDING,
    async_cancel_approvals_for_access_key,
    async_cancel_queued_approvals_at_startup,
    async_create_pending_approval,
    async_expire_overdue_approval_records,
    async_reconcile_interrupted_approvals,
    collect_pending_approvals_for_wipe,
    get_approval,
    list_approvals,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.durable_storage import DurableStorageError
from custom_components.phoenix_mcp.household_authority import household_authority
from custom_components.phoenix_mcp.request_authority import policy_version, request_authority
from custom_components.phoenix_mcp.tool_dispatch import ExecutorNotRegistered
from homeassistant.util.dt import utcnow

APPROVE = "/api/phoenix-mcp/admin/approvals/{}/approve"
APPROVALS = "/api/phoenix-mcp/admin/approvals"
REJECT = "/api/phoenix-mcp/admin/approvals/{}/reject"
LIST = "/api/phoenix-mcp/admin/approvals"
EXECUTOR = "custom_components.phoenix_mcp.admin.approvals.async_execute_approved_tool"
CLAIM_EVENT = "custom_components.phoenix_mcp.admin.approvals.fire_approval_claim_event"
RESOLVED_EVENT = "custom_components.phoenix_mcp.admin.approvals.fire_approval_resolved_event"
DISMISS = "custom_components.phoenix_mcp.admin.approvals.dismiss_approval_notification"
OFFER = "custom_components.phoenix_mcp.admin.approvals.create_approval_notification"
UPDATE = "custom_components.phoenix_mcp.admin.approvals.async_update_approval_status"
OK = ({"content": [{"type": "text", "text": "ok"}]}, "allowed", "restart_ha")


@pytest.fixture
async def home(hass, hass_storage, enable_custom_integrations, hass_client, hass_admin_user):
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    data = hass.data[DOMAIN]
    runner, _ = await data.store.async_create_access_key("runner", "admin")
    data.store.get_access_key_by_id(runner.id).cap_restart = "confirm"
    await data.store.async_save()
    return data, runner, await hass_client(), entry


@pytest.fixture
async def socket_home(hass, hass_storage, enable_custom_integrations, hass_access_token, socket_enabled):
    """The integration behind a real socket, on a server that cancels a handler on disconnect."""
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    data = hass.data[DOMAIN]
    runner, _ = await data.store.async_create_access_key("runner", "admin")
    data.store.get_access_key_by_id(runner.id).cap_restart = "confirm"
    await data.store.async_save()
    client = TestClient(TestServer(hass.http.app, handler_cancellation=True),
                        headers={"Authorization": f"Bearer {hass_access_token}"})
    await client.start_server()
    yield data, runner, client
    await client.close()


async def _approval(data, access_key, request_id="r1"):
    async with data.store.async_lock:
        return await async_create_pending_approval(
            data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="restart_ha", cap_name="cap_restart", args={},
            diff={"kind": "system_action", "summary": "x"}, request_id=request_id,
        )


async def _post_expecting_cancel(client, approval_id) -> None:
    """The server drops the connection when its handler is cancelled mid-request."""
    with pytest.raises((aiohttp.ClientError, asyncio.TimeoutError)):
        response = await client.post(APPROVE.format(approval_id), json={})
        pytest.fail(f"handler answered {response.status}")


async def test_cancel_during_the_durable_claim_takes_no_memory_claim(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    real_save = data.store.async_save

    async def cancelled_save():
        data.store.async_save = real_save
        asyncio.current_task().cancel()
        await asyncio.sleep(0)

    data.store.async_save = cancelled_save
    with patch(EXECUTOR, AsyncMock(return_value=OK)) as executor:
        await _post_expecting_cancel(client, record.id)
    executor.assert_not_awaited()
    assert record.id not in data.approvals_in_progress
    assert get_approval(data.store, record.id).execution_started_at is not None


async def test_cancel_after_the_claim_releases_it_and_the_marker_refuses_a_retry(hass, home):
    """The claim event precedes dispatch, so nothing ran, yet only recovery may settle it."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with (patch(CLAIM_EVENT, side_effect=asyncio.CancelledError),
          patch(EXECUTOR, AsyncMock(return_value=OK)) as executor):
        await _post_expecting_cancel(client, record.id)
    executor.assert_not_awaited()
    assert record.id not in data.approvals_in_progress
    assert get_approval(data.store, record.id).execution_started_at is not None

    with patch(EXECUTOR, AsyncMock(return_value=OK)) as executor:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 409
    assert (await response.json())["message_key"] == "adminError.approvalExecutionInterrupted"
    executor.assert_not_awaited()


async def test_cancel_during_dispatch_resolves_failed_and_is_never_offered_again(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    resolved = []
    hass.bus.async_listen(f"{DOMAIN}_approval_resolved", callback(lambda event: resolved.append(event)))

    async def cancelled(*_a, **_k):
        asyncio.current_task().cancel()
        await asyncio.sleep(0)

    with patch(EXECUTOR, side_effect=cancelled):
        await _post_expecting_cancel(client, record.id)
    await hass.async_block_till_done()
    assert record.id not in data.approvals_in_progress
    closed = get_approval(data.store, record.id)
    assert closed.status == STATUS_FAILED and closed.closure_reason == "execution_interrupted"
    assert [event.data["approval_id"] for event in resolved] == [record.id]

    with patch(EXECUTOR, AsyncMock(return_value=OK)) as executor:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 200
    assert (await response.json())["status"] == STATUS_FAILED
    executor.assert_not_awaited()


class _Disconnect:
    """Post an approve, drop the socket once ``reached`` is set and wait for the handler to end."""

    def __init__(self, client, url, body=None):
        self.client, self.url, self.body = client, url, {} if body is None else body
        self.reached, self.handler_gone = asyncio.Event(), asyncio.Event()

    @contextmanager
    def watching(self):
        real = admin_approvals._approve_approval

        async def watched(*args, **kwargs):
            try:
                return await real(*args, **kwargs)
            except asyncio.CancelledError:
                self.handler_gone.set()
                raise

        with patch.object(admin_approvals, "_approve_approval", watched):
            yield self

    async def leave(self):
        request = asyncio.create_task(self.client.post(self.url, json=self.body))
        async with asyncio.timeout(5):
            await self.reached.wait()
        request.cancel()
        with suppress(asyncio.CancelledError):
            await request
        async with asyncio.timeout(5):
            await self.handler_gone.wait()


async def _settled(data, record_id):
    async with asyncio.timeout(5):
        while record_id in data.approvals_in_progress:
            await asyncio.sleep(0.01)


def _audit_methods(data):
    return [row.method for row in data.audit._rows()]


async def test_a_disconnect_leaves_the_approved_action_running_to_its_end(hass, socket_home):
    data, runner, client = socket_home
    record = await _approval(data, runner)
    resolved = []
    hass.bus.async_listen(f"{DOMAIN}_approval_resolved", callback(lambda event: resolved.append(event)))
    steps, resume = [], asyncio.Event()
    leaving = _Disconnect(client, APPROVE.format(record.id))

    async def execute(*_):
        steps.append("first")
        leaving.reached.set()
        await resume.wait()
        steps.append("second")
        return OK

    with leaving.watching(), patch(EXECUTOR, execute):
        await leaving.leave()
        # The handler has gone and the action has not: Reject and a second Approve still lose.
        assert steps == ["first"] and record.id in data.approvals_in_progress
        assert (await client.post(REJECT.format(record.id), json={})).status == 409
        resume.set()
        await _settled(data, record.id)
    await hass.async_block_till_done()
    assert steps == ["first", "second"]
    closed = get_approval(data.store, record.id)
    assert closed.status == "approved" and closed.execution_started_at is None
    assert [event.data["approval_id"] for event in resolved] == [record.id]
    assert _audit_methods(data).count("approval/executed") == 1


async def test_a_disconnect_during_the_final_save_still_reports_the_outcome(hass, socket_home):
    data, runner, client = socket_home
    record = await _approval(data, runner)
    resolved = []
    hass.bus.async_listen(f"{DOMAIN}_approval_resolved", callback(lambda event: resolved.append(event)))
    resume = asyncio.Event()
    leaving = _Disconnect(client, APPROVE.format(record.id))
    real_save = data.store._store.async_save

    async def held_save(payload):
        leaving.reached.set()
        await resume.wait()
        await real_save(payload)

    async def execute(*_):
        data.store._store.async_save = held_save
        return OK

    with leaving.watching(), patch(EXECUTOR, execute):
        await leaving.leave()
        resume.set()
        await _settled(data, record.id)
    del data.store._store.async_save
    await hass.async_block_till_done()
    assert get_approval(data.store, record.id).status == "approved"
    assert [event.data["approval_id"] for event in resolved] == [record.id]
    assert _audit_methods(data).count("approval/executed") == 1


async def test_a_disconnect_finishes_the_batch_item_running_and_starts_no_other(hass, socket_home):
    data, runner, client = socket_home
    first, second = await _approval(data, runner), await _approval(data, runner, "r2")
    resume = asyncio.Event()
    leaving = _Disconnect(client, f"{APPROVALS}/batch/approve", {"approval_ids": [first.id, second.id]})
    ran = []

    async def execute(*_):
        ran.append("ran")
        leaving.reached.set()
        await resume.wait()
        return OK

    with leaving.watching(), patch(EXECUTOR, execute):
        await leaving.leave()
        resume.set()
        await _settled(data, first.id)
    assert ran == ["ran"]
    assert get_approval(data.store, first.id).status == "approved"
    untouched = get_approval(data.store, second.id)
    assert untouched.status == STATUS_PENDING and untouched.execution_started_at is None


async def test_the_task_of_an_action_reports_its_own_failure(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with patch.object(admin_approvals, "_log_dispatch_task_error") as logged, patch(EXECUTOR, AsyncMock(return_value=OK)):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 200
    logged.assert_called_once()
    assert logged.call_args.args[0].done()


@pytest.mark.parametrize("save", ["open", "refused"])
async def test_a_stopping_home_assistant_ends_the_action_and_it_closes_as_interrupted(hass, socket_home, save):
    """Stop waits for no action. A closure saved in the final write or recovery's closes it."""
    data, runner, client = socket_home
    record = await _approval(data, runner)
    steps, started = [], asyncio.Event()

    async def execute(*_):
        steps.append("first")
        if save == "refused":
            _refuse_saves(data)
        started.set()
        await asyncio.Event().wait()
        steps.append("second")

    with patch(EXECUTOR, execute):
        request = asyncio.create_task(client.post(APPROVE.format(record.id), json={}))
        async with asyncio.timeout(5):
            await started.wait()
        async with asyncio.timeout(10):
            await hass.async_stop(force=True)
        with suppress(aiohttp.ClientError, asyncio.TimeoutError):
            await request
    assert steps == ["first"]
    assert record.id not in data.approvals_in_progress
    if save == "refused":
        del data.store._store.async_save
        assert get_approval(data.store, record.id).execution_started_at is not None
    async with data.store.async_lock:
        await async_reconcile_interrupted_approvals(data.store)
    closed = get_approval(data.store, record.id)
    assert closed.status == STATUS_FAILED and closed.closure_reason == "execution_interrupted"


@pytest.mark.parametrize("written", [True, False], ids=["written", "refused"])
async def test_a_stop_during_the_final_save_reports_only_a_saved_outcome(hass, home, written):
    """The save finishes before it reports the cancellation, so its result decides."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    resolved = []
    hass.bus.async_listen(f"{DOMAIN}_approval_resolved", callback(lambda event: resolved.append(event)))
    real_save = data.store._store.async_save
    running = []

    async def cancelled_save(payload):
        running[0].cancel()
        await asyncio.sleep(0)
        if not written:
            raise DurableStorageError("no room")
        await real_save(payload)

    async def execute(*_):
        running.append(asyncio.current_task())
        data.store._store.async_save = cancelled_save
        return OK

    with patch(EXECUTOR, execute):
        await _post_expecting_cancel(client, record.id)
    del data.store._store.async_save
    await hass.async_block_till_done()
    stored = get_approval(data.store, record.id)
    assert record.id not in data.approvals_in_progress
    if written:
        assert stored.status == "approved" and len(resolved) == 1
        assert _audit_methods(data).count("approval/executed") == 1
    else:
        assert stored.status == STATUS_PENDING and stored.execution_started_at is not None
        assert not resolved
        assert [row.payload for row in data.audit._rows() if row.method == "approval/executed"] != []


@contextmanager
def _traced(data, record_id, execute):
    """Log every side effect of an approve in order; ``execute`` is the fake executor."""
    log: list[tuple] = []
    real_save, real_audit = data.store.async_save, data.audit.record

    async def save():
        row = next((r for r in data.store.get_pending_approvals() if r["id"] == record_id), None)
        log.append(("save", row and row["status"], bool(row and row.get("execution_started_at"))))
        await real_save()

    def audit(**row):
        log.append(("audit", row["method"], (row["payload"] or {}).get("finalization")))
        real_audit(**row)

    async def executor(*args):
        log.append(("execute",))
        return await execute(*args)

    data.store.async_save = save
    with (patch.object(data.audit, "record", audit), patch(EXECUTOR, executor),
          patch(CLAIM_EVENT, side_effect=lambda _h, _id, *, claimed: log.append(("claim", claimed))),
          patch(DISMISS, side_effect=lambda *_: log.append(("dismiss",))),
          patch(RESOLVED_EVENT, side_effect=lambda _h, row: log.append(("resolved", row.status))),
          patch(OFFER, side_effect=lambda _h, row: log.append(("offer", row.status)))):
        yield log
    data.store.async_save = real_save


def _refuse_saves(data):
    """Fail below the store, so its real rollback returns memory to the last durable state."""
    async def refused(_payload):
        raise DurableStorageError("no room")

    data.store._store.async_save = refused


def _forget(data, record_id):
    data.store.set_pending_approvals(
        [row for row in data.store.get_pending_approvals() if row["id"] != record_id])


CLAIMED = [("save", STATUS_PENDING, True), ("audit", "approval/approved", None), ("claim", True),
           ("dismiss",), ("execute",)]


async def test_a_successful_approve_acts_only_after_its_claim_is_durable_and_announced(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with _traced(data, record.id, AsyncMock(return_value=OK)) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 200
    assert log == [*CLAIMED, ("save", "approved", False), ("dismiss",), ("resolved", "approved"),
                   ("audit", "approval/executed", None)]


async def test_an_error_result_closes_as_failed_in_the_same_order(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    error = ({"isError": True, "content": []}, "invalid_request", "restart_ha")
    with _traced(data, record.id, AsyncMock(return_value=error)) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 200
    assert log == [*CLAIMED, ("save", STATUS_FAILED, False), ("dismiss",), ("resolved", STATUS_FAILED),
                   ("audit", "approval/failed", None)]


async def test_a_missing_executor_clears_the_marker_and_only_then_offers_again(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with _traced(data, record.id, AsyncMock(side_effect=ExecutorNotRegistered("none"))) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 400
    assert log == [*CLAIMED, ("save", STATUS_PENDING, False), ("audit", "approval/failed", None),
                   ("claim", False), ("offer", STATUS_PENDING)]
    assert get_approval(data.store, record.id).execution_started_at is None


async def test_a_raising_executor_closes_before_its_audit_and_is_not_offered_again(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with _traced(data, record.id, AsyncMock(side_effect=RuntimeError("boom"))) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    body = await response.json()
    assert (body["error"], body["message_key"]) == ("internal_error", "adminError.approvalExecutionUncertain")
    assert log == [*CLAIMED, ("save", STATUS_FAILED, False), ("resolved", STATUS_FAILED),
                   ("audit", "approval/failed", None)]


async def test_a_closed_request_saves_before_it_announces_and_never_claims(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    data.store.get_settings().kill_switch = True
    with _traced(data, record.id, AsyncMock(return_value=OK)) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 503
    assert log == [("save", STATUS_CANCELLED, False), ("dismiss",), ("resolved", STATUS_CANCELLED),
                   ("audit", "approval/cancelled", None)]


async def test_an_expired_request_saves_before_it_announces_and_never_claims(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    next(row for row in data.store.get_pending_approvals() if row["id"] == record.id)["expires_at"] = (
        (utcnow() - timedelta(seconds=1)).isoformat())
    with _traced(data, record.id, AsyncMock(return_value=OK)) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 409
    assert log == [("save", STATUS_EXPIRED, False), ("dismiss",), ("resolved", STATUS_EXPIRED),
                   ("audit", "approval/expired", None)]


@pytest.mark.parametrize("cause", ["expired", "denied"])
async def test_a_closure_that_cannot_be_saved_answers_and_leaves_the_request_pending(hass, home, cause):
    """Closing a request that can no longer run needs a save too; a full disk must not lose the answer."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    if cause == "expired":
        _expire(data, record)
    else:
        data.store.get_access_key_by_id(runner.id).cap_restart = "deny"
    await data.store.async_save()
    _refuse_saves(data)
    with patch(EXECUTOR, AsyncMock(return_value=OK)) as execute:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 503
    assert (await response.json())["message_key"] == "adminError.approvalRecordFailed"
    assert get_approval(data.store, record.id).status == STATUS_PENDING
    execute.assert_not_called()


async def test_a_batch_whose_second_closure_cannot_be_saved_still_reports_the_first(hass, home):
    data, runner, client, _ = home
    first, second = await _approval(data, runner), await _approval(data, runner, "r2")
    _expire(data, second)
    await data.store.async_save()
    real = admin_approvals.async_update_approval_status

    async def update(store, approval_id, **fields):
        if approval_id == second.id:
            raise DurableStorageError("no write")
        return await real(store, approval_id, **fields)

    with patch(EXECUTOR, AsyncMock(return_value=OK)), patch(UPDATE, side_effect=update):
        response = await client.post(f"{APPROVALS}/batch/approve", json={"approval_ids": [first.id, second.id]})
    body = await response.json()
    assert response.status == 200 and [row["approval_id"] for row in body["applied"]] == [first.id]
    assert body["failed"]["message_key"] == "adminError.approvalRecordFailed"
    assert "approval/batch_approve" in _audit_methods(data)


@pytest.mark.parametrize("call", ["reject", "cancel"])
async def test_a_decision_that_cannot_be_saved_says_so_and_leaves_the_request_pending(hass, home, call):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    _refuse_saves(data)
    response = (await client.post(REJECT.format(record.id), json={}) if call == "reject"
                else await client.delete(f"{APPROVALS}/{record.id}"))
    assert response.status == 503
    assert (await response.json())["message_key"] == "adminError.approvalDecisionNotSaved"
    assert get_approval(data.store, record.id).status == STATUS_PENDING


async def test_an_outcome_that_cannot_be_saved_keeps_the_claim_on_every_surface(hass, home):
    """The surfaces stay claimed: no dismissal, resolution, release or new offer."""
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _refuse_saves(data)
        return OK

    with _traced(data, record.id, execute) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    del data.store._store.async_save
    assert response.status == 500
    assert (await response.json())["message_key"] == "adminError.approvalOutcomeNotSaved"
    assert log == [*CLAIMED, ("save", "approved", False), ("audit", "approval/executed", "not_saved")]
    assert record.id not in data.approvals_in_progress
    kept = get_approval(data.store, record.id)
    assert kept.status == STATUS_PENDING and kept.execution_started_at is not None


async def test_a_closure_whose_record_is_gone_answers_not_found_and_announces_nothing(hass, home):
    """The store lock keeps the row in place, so only a replaced writer reports it missing."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    data.store.get_settings().kill_switch = True
    with _traced(data, record.id, AsyncMock(return_value=OK)) as log, patch(UPDATE, AsyncMock(return_value=None)):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 404
    assert (await response.json())["message_key"] == "adminError.approvalNotFound"
    assert log == []


async def test_a_record_removed_during_a_raising_executor_still_audits_the_failure(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _forget(data, record.id)
        raise RuntimeError("boom")

    with _traced(data, record.id, execute) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert log == [*CLAIMED, ("audit", "approval/failed", None)]
    assert record.id not in data.approvals_in_progress


async def test_a_record_removed_during_execution_is_audited_and_says_the_action_ran(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _forget(data, record.id)
        return OK

    with _traced(data, record.id, execute) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert (await response.json())["message_key"] == "adminError.approvalOutcomeNotSaved"
    assert log == [*CLAIMED, ("audit", "approval/executed", "missing_after_execution"), ("claim", False)]
    assert record.id not in data.approvals_in_progress


async def test_a_record_resolved_during_execution_releases_the_claim_without_an_offer(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        async with data.store.async_lock:
            await async_cancel_approvals_for_access_key(data.store, runner.id, reason="key_revoked")
        return OK

    with _traced(data, record.id, execute) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert (await response.json())["message_key"] == "adminError.approvalOutcomeNotSaved"
    assert log[-2:] == [("audit", "approval/executed", "conflict"), ("claim", False)]


async def test_a_failed_execution_whose_closure_cannot_be_saved_is_not_offered_again(hass, home, caplog):
    """The marker stays for recovery and an ordinary failure counts as settled."""
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _refuse_saves(data)
        raise RuntimeError("boom")

    with _traced(data, record.id, execute) as log:
        response = await client.post(APPROVE.format(record.id), json={})
    del data.store._store.async_save
    assert response.status == 500
    assert log == [*CLAIMED, ("save", STATUS_FAILED, False)]
    assert "Could not resolve approval" in caplog.text
    assert record.id not in data.approvals_in_progress
    assert get_approval(data.store, record.id).execution_started_at is not None

    with _traced(data, record.id, AsyncMock(return_value=OK)) as retry:
        again = await client.post(APPROVE.format(record.id), json={})
    assert again.status == 409
    assert (await again.json())["message_key"] == "adminError.approvalExecutionInterrupted"
    assert retry == []


async def test_a_cancelled_execution_whose_closure_cannot_be_saved_stays_marked(hass, home, caplog):
    """The marker stays, so the surfaces keep their claim, a fresh list agrees and a retry is refused."""
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _refuse_saves(data)
        raise asyncio.CancelledError

    with _traced(data, record.id, execute) as log:
        await _post_expecting_cancel(client, record.id)
        await hass.async_block_till_done()
    del data.store._store.async_save
    assert log == [*CLAIMED, ("save", STATUS_FAILED, False)]
    assert "Could not resolve approval" in caplog.text
    assert record.id not in data.approvals_in_progress
    assert get_approval(data.store, record.id).execution_started_at is not None
    listed = await (await client.get(APPROVALS)).json()
    assert [(row["id"], row["in_progress"]) for row in listed["approvals"]] == [(record.id, True)]

    with _traced(data, record.id, AsyncMock(return_value=OK)) as retry:
        again = await client.post(APPROVE.format(record.id), json={})
    assert again.status == 409
    assert retry == []


def _expire(data, record):
    next(row for row in data.store.get_pending_approvals() if row["id"] == record.id)["expires_at"] = (
        (utcnow() - timedelta(seconds=1)).isoformat())


CONDITIONS = {
    "expired": lambda data, runner, record: _expire(data, record),
    "revoked": lambda data, runner, record: setattr(runner, "revoked", True),
    "denied": lambda data, runner, record: setattr(runner, "cap_restart", "deny"),
    "kill": lambda data, runner, record: setattr(data.store.get_settings(), "kill_switch", True),
}
CLOSURES = {
    "expired": (409, "approvalExpired", STATUS_EXPIRED, None, "approval/expired"),
    "revoked": (404, "approvalAccessKeyInactive", STATUS_CANCELLED, "access_key_inactive", "approval/cancelled"),
    "denied": (403, "approvalCapabilityDenied", STATUS_FAILED, "capability_denied", "approval/failed"),
    "kill": (503, "killSwitchEngaged", STATUS_CANCELLED, "kill_switch", "approval/cancelled"),
}


@pytest.mark.parametrize("conditions", [
    ("expired",), ("revoked",), ("denied",), ("kill",),
    ("expired", "revoked"), ("expired", "denied"), ("expired", "kill"),
    ("revoked", "denied"), ("revoked", "kill"), ("denied", "kill"),
], ids="+".join)
async def test_the_first_failed_check_closes_the_request(hass, home, hass_admin_user, conditions):
    """Each listed condition holds, and the leftmost decides status, answer, stamp and audit.

    No administrator decided the closure, so its row names the request that queued it.
    """
    data, runner, client, _ = home
    record = await _approval(data, runner)
    for name in conditions:
        CONDITIONS[name](data, runner, record)
    status, key, stored, reason, method = CLOSURES[conditions[0]]
    with (patch.object(data.audit, "record", wraps=data.audit.record) as audit,
          patch(EXECUTOR, AsyncMock(return_value=OK)) as executor):
        response = await client.post(APPROVE.format(record.id), json={})
    executor.assert_not_awaited()
    assert response.status == status
    assert (await response.json())["message_key"] == f"adminError.{key}"
    closed = get_approval(data.store, record.id)
    assert (closed.status, closed.closure_reason) == (stored, reason)
    assert closed.approved_by_user_id == (None if conditions[0] == "expired" else hass_admin_user.id)
    row = audit.call_args.kwargs
    assert audit.call_count == 1
    assert (row["method"], row["outcome"]) == (method, "denied")
    assert row["payload"] == {"approval_id": record.id, "reason": reason}
    assert row["resource"] == f"approval:restart_ha:{record.id}"
    assert (row["request_id"], row["access_key_id"], row["access_key_name"], row["ha_user_id"]) == (
        record.request_id, record.access_key_id, record.access_key_name, record.ha_user_id)
    assert record.request_id and record.access_key_id != "admin"


@pytest.mark.parametrize(("claimed", "marked", "expected"), [
    (False, False, False), (True, False, True), (False, True, True), (True, True, True),
], ids=["open", "claimed", "marked", "both"])
async def test_the_list_and_the_single_read_agree_on_what_is_still_actionable(hass, home, claimed, marked, expected):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    if marked:
        next(row for row in data.store.get_pending_approvals() if row["id"] == record.id)[
            "execution_started_at"] = utcnow().isoformat()
    if claimed:
        data.approvals_in_progress.add(record.id)
    listed = await (await client.get(APPROVALS)).json()
    single = await (await client.get(f"{APPROVALS}/{record.id}")).json()
    data.approvals_in_progress.discard(record.id)
    assert listed["approvals"][0]["in_progress"] is expected
    assert single["in_progress"] is expected


async def test_a_wipe_refuses_before_any_record_is_read(hass, home):
    data, _, client, _ = home
    data.core_wipe_in_progress = True
    response = await client.post(APPROVE.format("appr_missing"), json={})
    data.core_wipe_in_progress = False
    assert response.status == 409
    assert (await response.json())["message_key"] == "adminError.approvalWipeInProgress"


async def test_a_resolved_record_answers_with_itself_even_while_its_claim_is_held(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    next(row for row in data.store.get_pending_approvals() if row["id"] == record.id)["status"] = "rejected"
    data.approvals_in_progress.add(record.id)
    response = await client.post(APPROVE.format(record.id), json={})
    data.approvals_in_progress.discard(record.id)
    assert response.status == 200
    assert (await response.json())["status"] == "rejected"


async def test_a_closure_is_announced_after_the_lock_is_released(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    data.store.get_settings().kill_switch = True
    locked = []
    held = lambda *_a, **_k: locked.append(data.store.async_lock.locked())
    with (patch(DISMISS, side_effect=held), patch(RESOLVED_EVENT, side_effect=held),
          patch.object(data.audit, "record", side_effect=held)):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 503
    assert locked == [False, False, False]


async def test_a_queued_reject_cannot_enter_between_the_checks_and_the_marker(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    lock = data.store.async_lock

    async def queued(count):
        while len(lock._waiters or ()) < count:
            await asyncio.sleep(0)

    with patch(EXECUTOR, AsyncMock(return_value=OK)) as executor:
        await lock.acquire()
        approve = asyncio.create_task(client.post(APPROVE.format(record.id), json={}))
        await queued(1)
        reject = asyncio.create_task(client.post(REJECT.format(record.id), json={}))
        await queued(2)
        lock.release()
        approved, rejected = await approve, await reject
    assert (approved.status, rejected.status) == (200, 409)
    executor.assert_awaited_once()
    assert get_approval(data.store, record.id).status == "approved"


async def test_the_lifecycle_audit_names_the_admin_and_the_execution_names_the_key(hass, home, hass_admin_user):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    next(row for row in data.store.get_pending_approvals() if row["id"] == record.id)["ha_user_id"] = "requester"
    with (patch.object(data.audit, "record", wraps=data.audit.record) as audit,
          patch(EXECUTOR, AsyncMock(return_value=OK))):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 200
    decision, execution = (call.kwargs for call in audit.call_args_list)
    assert (decision["method"], decision["outcome"], decision["payload"]) == (
        "approval/approved", "allowed", {"approval_id": record.id})
    assert (decision["access_key_id"], decision["ha_user_id"]) == ("admin", hass_admin_user.id)
    # The execution joins the queuing request; the decision keeps the administrator's.
    assert (execution["method"], execution["outcome"]) == ("approval/executed", "allowed")
    assert execution["payload"] == {"approval_id": record.id, "admin_request_id": decision["request_id"]}
    assert execution["request_id"] == record.request_id != decision["request_id"]
    assert (execution["access_key_id"], execution["access_key_name"]) == (runner.id, runner.name)
    assert execution["ha_user_id"] == "requester"
    assert decision["settings"] is execution["settings"] is data.store.get_settings()


async def test_a_failed_result_is_audited_as_denied(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    error = ({"isError": True, "content": []}, "invalid_request", "restart_ha")
    with (patch.object(data.audit, "record", wraps=data.audit.record) as audit,
          patch(EXECUTOR, AsyncMock(return_value=error))):
        await client.post(APPROVE.format(record.id), json={})
    row = audit.call_args.kwargs
    assert (row["method"], row["outcome"]) == ("approval/failed", "denied")


@pytest.mark.parametrize("outcome", ["returned", "raised", "unregistered"])
async def test_the_audit_after_dispatch_keeps_the_settings_read_under_the_lock(hass, home, outcome):
    """Logging settings replaced while an action runs do not rewrite how its decision is recorded."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    admitted = data.store.get_settings()

    async def execute(*_):
        data.store._settings = replace(admitted)
        if outcome == "raised":
            raise RuntimeError("boom")
        if outcome == "unregistered":
            raise ExecutorNotRegistered("none")
        return OK

    with (patch.object(data.audit, "record", wraps=data.audit.record) as audit, patch(EXECUTOR, execute)):
        await client.post(APPROVE.format(record.id), json={})
    data.store._settings = admitted
    assert [call.kwargs["settings"] is admitted for call in audit.call_args_list] == [True, True]


@pytest.mark.parametrize("fault", [None, RuntimeError("boom")], ids=["returned", "raised"])
async def test_the_outcome_is_saved_under_the_store_lock(hass, home, fault):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    real_save = data.store.async_save
    locked = []

    async def save():
        locked.append(data.store.async_lock.locked())
        await real_save()

    data.store.async_save = save
    with patch(EXECUTOR, AsyncMock(side_effect=fault, return_value=OK)):
        await client.post(APPROVE.format(record.id), json={})
    data.store.async_save = real_save
    assert locked == [True, True]


async def test_a_plain_request_runs_without_a_household_identity(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    seen = []

    async def execute(*_):
        seen.append(household_authority.get())
        return OK

    with patch(EXECUTOR, execute):
        await client.post(APPROVE.format(record.id), json={})
    assert seen == [None]


async def test_a_cancelled_dispatch_stays_cancelled_for_the_caller(hass, home, hass_admin_user):
    data, runner, _, _ = home
    record = await _approval(data, runner)
    request = make_mocked_request("POST", "/approve")
    request[KEY_HASS_USER] = hass_admin_user
    request["phoenix_mcp_rid"] = "rid"
    with patch(EXECUTOR, AsyncMock(side_effect=asyncio.CancelledError)), pytest.raises(asyncio.CancelledError):
        await _approve_approval(hass, request, record.id)
    assert get_approval(data.store, record.id).status == STATUS_FAILED


async def test_a_save_failure_that_is_not_a_storage_refusal_is_not_reported_as_one(hass, home):
    """Only the storage layer's refusal proves the store went back to its marked record."""
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        async def broken():
            data.store.async_save = real_save
            raise RuntimeError("boom")

        data.store.async_save = broken
        return OK

    with _traced(data, record.id, execute) as log:
        real_save = data.store.async_save
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert log[-1] == ("claim", False)
    assert not any(row[0] == "audit" and row[2] for row in log)


async def test_an_unsaved_outcome_records_what_the_executor_reported(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)

    async def execute(*_):
        _refuse_saves(data)
        return OK

    with (patch.object(data.audit, "record", wraps=data.audit.record) as audit, patch(EXECUTOR, execute)):
        await client.post(APPROVE.format(record.id), json={})
    del data.store._store.async_save
    assert audit.call_args.kwargs["payload"] == {
        "approval_id": record.id, "admin_request_id": audit.call_args_list[0].kwargs["request_id"],
        "finalization": "not_saved", "executor_outcome": "allowed"}


async def test_an_audit_failure_on_an_unsaved_outcome_still_keeps_the_claim(hass, home):
    """The marker stands whether or not the row landed, so nothing offers the action again."""
    data, runner, client, _ = home
    record = await _approval(data, runner)
    real_audit = data.audit.record

    def audit(**row):
        if (row["payload"] or {}).get("finalization"):
            raise RuntimeError("boom")
        real_audit(**row)

    async def execute(*_):
        _refuse_saves(data)
        return OK

    with _traced(data, record.id, execute) as log, patch.object(data.audit, "record", audit):
        response = await client.post(APPROVE.format(record.id), json={})
    del data.store._store.async_save
    assert response.status == 500
    assert not {"claim", "offer"} & {entry[0] for entry in log[len(CLAIMED):]}
    assert get_approval(data.store, record.id).execution_started_at is not None


async def test_a_notification_that_cannot_be_dismissed_decides_nothing(hass, home, caplog):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    resolved = []
    hass.bus.async_listen(f"{DOMAIN}_approval_resolved", callback(lambda event: resolved.append(event)))
    execute = AsyncMock(return_value=OK)

    with (patch("homeassistant.components.persistent_notification.async_dismiss", autospec=True, side_effect=RuntimeError("boom")),  # Core cannot: dismissing a notification never raises on demand
          patch(EXECUTOR, execute)):
        response = await client.post(APPROVE.format(record.id), json={})
        await hass.async_block_till_done()
    assert response.status == 200
    assert execute.await_count == 1
    assert get_approval(data.store, record.id).status == "approved"
    assert [event.data["approval_id"] for event in resolved] == [record.id]
    assert "Could not dismiss the notification" in caplog.text


async def test_a_failed_final_dismissal_still_releases_the_claim(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    dismissals = []

    def dismiss(*_):
        dismissals.append(1)
        if len(dismissals) == 2:
            raise RuntimeError("boom")

    with (patch(DISMISS, side_effect=dismiss), patch(CLAIM_EVENT) as claim,
          patch(EXECUTOR, AsyncMock(return_value=OK))):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert [call.kwargs["claimed"] for call in claim.call_args_list] == [True, False]
    assert get_approval(data.store, record.id).status == "approved"


async def test_a_failed_final_event_needs_no_release_because_dismissal_settled_it(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with (patch(RESOLVED_EVENT, side_effect=RuntimeError("boom")), patch(CLAIM_EVENT) as claim,
          patch(EXECUTOR, AsyncMock(return_value=OK))):
        response = await client.post(APPROVE.format(record.id), json={})
    assert response.status == 500
    assert [call.kwargs["claimed"] for call in claim.call_args_list] == [True]


@pytest.mark.parametrize("execute", [AsyncMock(return_value=OK), AsyncMock(side_effect=RuntimeError("boom"))],
                         ids=["returned", "raised"])
async def test_dispatch_leaves_no_authority_in_the_calling_context(hass, home, hass_admin_user, execute):
    data, runner, _, _ = home
    record = await _approval(data, runner)
    request = make_mocked_request("POST", "/approve")
    request[KEY_HASS_USER] = hass_admin_user
    request["phoenix_mcp_rid"] = "rid"
    # The closure runs in the task that ran the action, right after it.
    after = []
    seen = lambda *_a: after.append((request_authority.get(), policy_version.get()))
    with patch(EXECUTOR, execute), patch(RESOLVED_EVENT, side_effect=seen):
        await _approve_approval(hass, request, record.id)
    assert after == [(None, None)]


async def test_dispatch_runs_in_the_conversation_scope_of_its_own_approval(hass, home):
    data, runner, client, _ = home
    record = await _approval(data, runner)
    with (patch.object(data.conversations, "approval_scope", wraps=data.conversations.approval_scope) as scope,
          patch(EXECUTOR, AsyncMock(return_value=OK))):
        await client.post(APPROVE.format(record.id), json={})
    scope.assert_called_once_with(record.id)


def _corrupt(approval_id: str, **fields) -> dict:
    return {"id": approval_id, "status": STATUS_PENDING, **fields}


async def test_a_corrupt_row_hides_itself_and_no_sibling(hass, home):
    data, runner, client, _ = home
    good = await _approval(data, runner)
    data.store.get_pending_approvals().append(_corrupt("appr_bad", created_at="not a time"))

    assert get_approval(data.store, "appr_bad") is None
    assert [row.id for row in list_approvals(data.store)] == [good.id]
    response = await client.get(LIST)
    assert response.status == 200
    body = await response.json()
    assert [row["id"] for row in body["approvals"]] == [good.id]

    missing = await client.post(APPROVE.format("appr_bad"), json={})
    assert missing.status == 404
    assert (await missing.json())["message_key"] == "adminError.approvalNotFound"


async def test_a_corrupt_overdue_row_does_not_stop_the_expiry_sweep(hass, home):
    """One bad row must not leave every later overdue approval open for good."""
    data, runner, _, _ = home
    data.store.get_pending_approvals().append(_corrupt("appr_bad", expires_at="2000-01-01T00:00:00+00:00"))
    late = await _approval(data, runner)
    next(row for row in data.store.get_pending_approvals() if row["id"] == late.id)["expires_at"] = (
        "2000-01-01T00:00:00+00:00")
    async with data.store.async_lock:
        expired = await async_expire_overdue_approval_records(data.store)
    assert [row.id for row in expired] == [late.id]
    assert get_approval(data.store, late.id).status == STATUS_EXPIRED


async def test_a_corrupt_interrupted_row_does_not_stop_recovery(hass, home):
    data, runner, _, _ = home
    data.store.get_pending_approvals().append(_corrupt("appr_bad", execution_started_at=utcnow().isoformat()))
    interrupted = await _approval(data, runner)
    next(row for row in data.store.get_pending_approvals() if row["id"] == interrupted.id)[
        "execution_started_at"] = utcnow().isoformat()
    async with data.store.async_lock:
        closed = await async_reconcile_interrupted_approvals(data.store)
    assert [row.id for row in closed] == [interrupted.id]
    assert get_approval(data.store, interrupted.id).status == STATUS_FAILED


async def test_a_corrupt_row_does_not_stop_a_revocation_cancelling_the_key_queue(hass, home):
    data, runner, _, _ = home
    data.store.get_pending_approvals().append(_corrupt("appr_bad", access_key_id=runner.id))
    good = await _approval(data, runner)
    async with data.store.async_lock:
        closed = await async_cancel_approvals_for_access_key(data.store, runner.id, reason="key_revoked")
    assert [row.id for row in closed] == [good.id]
    assert get_approval(data.store, good.id).status == STATUS_CANCELLED


async def test_a_corrupt_row_does_not_stop_the_restart_or_wipe_cancellations(hass, home):
    data, runner, _, _ = home
    data.store.get_pending_approvals().append(_corrupt("appr_bad"))
    good = await _approval(data, runner)
    assert [row.id for row in collect_pending_approvals_for_wipe(data.store, "wiped")] == [good.id]
    async with data.store.async_lock:
        closed = await async_cancel_queued_approvals_at_startup(data.store)
    assert [row.id for row in closed] == [good.id]


@pytest.mark.parametrize("surface", [
    "custom_components.phoenix_mcp.assist_api.async_unregister_assist_api",
    "custom_components.phoenix_mcp.voice_agent.async_unregister_voice_agent",
    "custom_components.phoenix_mcp.debug_capture.async_detach_debug_capture",
])
async def test_setup_rollback_continues_past_a_surface_that_raises(hass, home, surface):
    data, _, _, entry = home
    data.forwarded_platforms = {"sensor"}
    loaded = {platform.domain for platform in async_get_platforms(hass, DOMAIN)}
    assert "sensor" in loaded
    with (patch(surface, side_effect=RuntimeError("boom")),
          patch.object(phoenix, "_remove_frontend") as frontend):
        await phoenix._rollback_failed_setup(hass, entry, data)
    frontend.assert_called_once_with(hass)
    # Core's real unload took exactly the forwarded sensor platform down.
    assert {platform.domain for platform in async_get_platforms(hass, DOMAIN)} == loaded - {"sensor"}
    assert data.shutting_down and not data.ready
    assert DOMAIN not in hass.data


async def test_setup_rollback_keeps_the_original_failure_when_unloading_platforms_fails(hass, home):
    data, _, _, entry = home
    data.forwarded_platforms = {"sensor"}
    with (patch.object(phoenix, "_remove_frontend"),
          patch.object(hass.config_entries, "async_unload_platforms", autospec=True, side_effect=RuntimeError("boom"))):  # Core cannot: unloading a platform never raises on demand
        await phoenix._rollback_failed_setup(hass, entry, data)
    assert DOMAIN not in hass.data
