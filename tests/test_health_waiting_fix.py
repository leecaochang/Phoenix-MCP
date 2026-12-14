"""A Health finding's fix waits for a decision at most once, and every panel sees that it waits.

Queueing a fix that already waits reuses its approval instead of making a second, whichever
browser or administrator queued the first. The report names the waiting approval on its finding,
so a panel that did not queue it still knows, and the finding is free again once it is decided.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.approvals import PendingApproval
from custom_components.phoenix_mcp.health import manager as manager_module
from custom_components.phoenix_mcp.health.fixes import HEALTH_SECURITY_FIX_TOOL
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager, waiting_fix_approvals
from custom_components.phoenix_mcp.health.store import HealthStore

REINSTALL = {"ref": "hf_uix", "fix": {"kind": "security_theme_reset", "tool": HEALTH_SECURITY_FIX_TOOL,
                                      "target": "theme_reset:frontend"}}
MAP = {"ref": "hf_map", "fix": {"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}}


@pytest.fixture(autouse=True)
def _fresh_process(monkeypatch):
    monkeypatch.setattr(manager_module, "_rechecks_queued_here", False)


def _approval(approval_id: str, *, key: str = "health_abc", tool: str = HEALTH_SECURITY_FIX_TOOL,
              args: dict | None = None, status: str = "pending", age: int = 0) -> dict:
    return PendingApproval(
        id=approval_id, access_key_id=key, access_key_name="Health checkup", tool_name=tool, cap_name="cap_health_fix",
        args=args if args is not None else {"action": "theme_reset", "target": "frontend", "_phoenix_reviewed_hash": "x"},
        diff={"kind": "config_diff"}, status=status, created_at=utcnow() - timedelta(seconds=age),
        expires_at=utcnow() + timedelta(hours=1), request_id="rid",
    ).to_dict(redact_args=False)


def _store(*records: dict) -> SimpleNamespace:
    return SimpleNamespace(get_pending_approvals=lambda: list(records))


def test_a_waiting_health_approval_is_named_on_its_finding():
    store = _store(_approval("appr_new", age=0), _approval("appr_old", age=60),
                   _approval("appr_map", tool="scan_radio_network", args={"network": "zigbee", "backend": "z2m"}))
    # The first one queued is the one kept; a mesh map waits under its own finding.
    assert waiting_fix_approvals(store, [REINSTALL, MAP]) == {"hf_uix": "appr_old", "hf_map": "appr_map"}


def test_only_a_waiting_approval_from_a_health_access_for_the_same_fix_counts():
    store = _store(
        _approval("appr_done", status="rejected"),
        _approval("appr_agent", key="t1"),
        _approval("appr_other", args={"action": "theme_reset", "target": "other"}),
        _approval("appr_tool", tool="restart_ha"),
    )
    assert waiting_fix_approvals(store, [REINSTALL]) == {}
    assert waiting_fix_approvals(_store(), [REINSTALL, MAP, {"ref": "hf_none"}]) == {}


async def test_queueing_a_fix_that_waits_reuses_its_approval():
    store = HealthStore()
    store.scans = [{"findings": [REINSTALL]}]
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=_store(_approval("appr_old"))),
                            _refuse_when_stopped=lambda: None, _queue_locks={}, grant_for=lambda user: object())
    dispatch = AsyncMock(return_value=({}, "tools/call", f"approval:{HEALTH_SECURITY_FIX_TOOL}:appr_new", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_uix") == ("pending_approval", "appr_old")
    dispatch.assert_not_awaited()


async def test_a_decided_fix_can_be_queued_again():
    store = HealthStore()
    store.scans = [{"findings": [REINSTALL]}]
    owner = SimpleNamespace(store=store, hass=object(),
                            data=SimpleNamespace(store=_store(_approval("appr_old", status="rejected"))),
                            _refuse_when_stopped=lambda: None, _queue_locks={}, grant_for=lambda user: object())
    dispatch = AsyncMock(return_value=({}, "tools/call", f"approval:{HEALTH_SECURITY_FIX_TOOL}:appr_new", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_uix") == ("pending_approval", "appr_new")
    dispatch.assert_awaited_once()


def _restart_owner(*records: dict, pending: bool = True) -> SimpleNamespace:
    return SimpleNamespace(restart_pending=pending, hass=object(), data=SimpleNamespace(store=_store(*records)),
                           _refuse_when_stopped=lambda: None, _queue_locks={}, grant_for=lambda user: object() if user == "admin" else None)


async def test_a_restart_is_queued_only_while_a_fix_left_one_pending():
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:restart_ha:appr_restart", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_restart(_restart_owner(pending=False), "admin") is None
        assert await HealthManager.async_queue_restart(_restart_owner(), "admin") == ("pending_approval", "appr_restart")
    assert dispatch.await_count == 1
    assert dispatch.call_args.args[2] == {"name": "restart_ha", "arguments": {}}


async def test_a_restart_already_waiting_is_reused():
    waiting = _approval("appr_restart", tool="restart_ha", args={})
    dispatch = AsyncMock()
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_restart(_restart_owner(waiting), "admin") == ("pending_approval", "appr_restart")
    dispatch.assert_not_awaited()


async def test_a_restart_needs_health_access():
    import pytest
    from custom_components.phoenix_mcp.health.manager import HealthGrantError
    with pytest.raises(HealthGrantError):
        await HealthManager.async_queue_restart(_restart_owner(), "someone")


async def test_a_fix_that_needs_a_restart_lets_the_grant_restart():
    owner = SimpleNamespace(restart_pending=False, async_set_scope=AsyncMock(),
                            _scope_from_last_scan=lambda key: "scope")
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    key = HealthGrantKey.__new__(HealthGrantKey)
    await HealthManager.async_restart_needed(owner, key)
    assert owner.restart_pending is True
    owner.async_set_scope.assert_awaited_once_with(key, "scope")


async def test_a_reinstall_leaves_its_findings_to_recheck_after_the_restart():
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    store = HealthStore()
    store.async_save = AsyncMock()
    owner = SimpleNamespace(store=store, restart_pending=False, async_set_scope=AsyncMock(), _scope_from_last_scan=lambda key: "s")
    key = HealthGrantKey.__new__(HealthGrantKey)
    key.created_by = "admin"
    await HealthManager.async_restart_needed(owner, key, ["hf_uix"])
    await HealthManager.async_restart_needed(owner, key, ["hf_other", "hf_uix"])
    assert store.recheck_after_restart == {"user_id": "admin", "refs": ["hf_uix", "hf_other"]}
    # Saved with the record, and read back after the restart.
    again = HealthStore(SimpleNamespace(async_load=AsyncMock(return_value=store._payload())))
    await again.async_load()
    assert again.recheck_after_restart == store.recheck_after_restart


async def test_the_findings_are_rechecked_once_started_and_then_forgotten():
    store = HealthStore()
    store.async_save = AsyncMock()
    store.recheck_after_restart = {"user_id": "admin", "refs": ["hf_uix"]}
    owner = SimpleNamespace(store=store, async_check_many=AsyncMock(return_value={"hf_uix": "fixed"}))
    with patch.object(manager_module, "_SETTLE_SECONDS", 0):
        await HealthManager._recheck_after_restart(owner)
    owner.async_check_many.assert_awaited_once_with(["hf_uix"], "admin")
    assert store.recheck_after_restart == {}


async def test_two_requests_for_one_fix_at_once_queue_it_once():
    """The check for a waiting approval and the queueing are one step, so a second tap meets the first."""
    import asyncio

    store = HealthStore()
    store.scans = [{"findings": [REINSTALL]}]
    queued: list[dict] = []
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=SimpleNamespace(
        get_pending_approvals=lambda: list(queued))), _refuse_when_stopped=lambda: None, _queue_locks={},
        grant_for=lambda user: object())

    async def dispatch(*_args, **_kwargs):
        await asyncio.sleep(0)
        queued.append(_approval("appr_new"))
        return {}, "tools/call", f"approval:{HEALTH_SECURITY_FIX_TOOL}:appr_new", "pending_approval"

    with patch.object(manager_module, "_dispatch_mcp", AsyncMock(side_effect=dispatch)) as mocked:
        first, second = await asyncio.gather(HealthManager.async_queue_fix(owner, "admin", "hf_uix"),
                                             HealthManager.async_queue_fix(owner, "admin", "hf_uix"))
    assert first == second == ("pending_approval", "appr_new")
    assert mocked.await_count == 1


@pytest.mark.parametrize(("queued_here", "registered"), [(False, 1), (True, 0)])
async def test_findings_queued_in_this_process_wait_for_the_restart_not_for_a_reload(hass, monkeypatch, queued_here, registered):
    """After a restart the findings are re-checked once started; a reload before it must not use them up."""
    monkeypatch.setattr(manager_module, "_rechecks_queued_here", queued_here)
    store = HealthStore()
    store.recheck_after_restart = {"user_id": "admin", "refs": ["hf_uix"]}
    owner = SimpleNamespace(store=store, hass=hass, _tasks=set(), _unsubscribe=[], enabled=False, killed=False,
                            _forget_all_records=AsyncMock(), _end_left=AsyncMock(),
                            data=SimpleNamespace(store=SimpleNamespace(list_internal_keys=lambda: [])),
                            _user_changed=lambda event: None)
    with patch.object(manager_module, "async_at_started", MagicMock()) as at_started:
        await HealthManager.async_restore(owner)
    assert at_started.call_count == registered


_CHOOSE = {"ref": "hf_alert", "fix": {"kind": "security_area_remove", "tool": HEALTH_SECURITY_FIX_TOOL,
                                       "target": "area_remove:freezer", "choose": True,
                                       "choices": ["binary_sensor.door", "binary_sensor.gate"]}}


def _choose_owner() -> SimpleNamespace:
    store = HealthStore()
    store.scans = [{"findings": [_CHOOSE]}]
    return SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=_store()), fix_choices={},
                           _refuse_when_stopped=lambda: None, _queue_locks={}, grant_for=lambda user: object())


async def test_a_fix_that_takes_a_pick_records_a_listed_one_and_refuses_any_other():
    """Only the panel's queue records a pick, and only one the finding lists; a fix with nothing to choose takes none."""
    owner = _choose_owner()
    dispatch = AsyncMock(return_value=({}, "tools/call", f"approval:{HEALTH_SECURITY_FIX_TOOL}:appr_1", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        for refused in (None, "light.kitchen"):
            with pytest.raises(HealthGrantError):
                await HealthManager.async_queue_fix(owner, "admin", "hf_alert", refused)
        assert owner.fix_choices == {} and not dispatch.await_count
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_alert", "binary_sensor.gate") == ("pending_approval", "appr_1")
    assert owner.fix_choices == {"hf_alert": "binary_sensor.gate"}
    assert dispatch.await_args.args[2]["arguments"] == {"action": "area_remove", "target": "hf_alert"}
    plain = SimpleNamespace(**{**vars(_choose_owner())})
    plain.store.scans[0]["findings"] = [{**_CHOOSE, "fix": {**_CHOOSE["fix"], "choose": False}}]
    with pytest.raises(HealthGrantError), patch.object(manager_module, "_dispatch_mcp", dispatch):
        await HealthManager.async_queue_fix(plain, "admin", "hf_alert", "binary_sensor.gate")
