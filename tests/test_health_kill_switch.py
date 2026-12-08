"""The kill switch stops Health work as turning Health off does, and nothing goes outside the home.

Turning it on cancels a running scan, which leaves the report as it was, and ends every grant,
closing its waiting approvals. While it is on, nothing starts, extends, checks, fixes or looks
places up, no outside request or download starts, and no update note is read or sent to the
decision account, including by work already under way. An administrator can still read the report,
ignore and judge findings, change settings and exclusions, clear results, cancel a scan and end
access. A restart with it on brings no grant back.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.update import UpdateEntity
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.admin import health as admin_health
from custom_components.phoenix_mcp.admin.settings import _apply_settings_side_effects
from custom_components.phoenix_mcp.approvals import REASON_KILL_SWITCH, async_create_pending_approval, get_approval
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import geo, manager as manager_module, outside, triage, update_review
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.fixes import HEALTH_FINDING_ARG
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager
from custom_components.phoenix_mcp.health.scan import SectionCheck
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from tests.runtime_fixtures import make_admin_request

NOW = datetime(2026, 11, 29, 9, 0, tzinfo=timezone.utc)
REPORT = {"id": "kept", "finished_at": "2026-11-28T09:00:00+00:00", "coverage": {},
          "findings": [{"ref": "hf_a", "fingerprint": "fp", "section": "logs"}]}


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


@pytest.fixture
async def admin(hass: HomeAssistant):
    return await hass.auth.async_create_user("Admin", group_ids=["system-admin"])


async def _kill(data) -> None:
    await data.store.async_patch_settings(kill_switch=True)


def _view(cls, hass):
    view = cls()
    view.hass = hass
    return view


def _request(body: dict | None = None):
    return make_admin_request(body=json.dumps(body or {}).encode())


async def test_turning_it_on_cancels_the_scan_keeps_the_report_and_ends_every_grant(hass, health, admin):
    health.health_store.add_scan(dict(REPORT))
    key = await health.health.async_start(admin.id)
    key.health_scope = HealthScope(
        write_entities=frozenset({"update.hub"}),
        bindings=(FixBinding("hf_u", "update_install", "call_service", "update.hub", title="Hub update"),))
    async with health.store.async_lock:
        approval = await async_create_pending_approval(
            health.store, access_key_id=key.id, access_key_name=key.name, tool_name="call_service",
            cap_name="cap_physical_control", diff={}, request_id="rid",
            args={"service": "update.install", "entity_id": "update.hub", HEALTH_FINDING_ARG: ["hf_u"]})
    running = asyncio.Event()

    async def scan(*_args):
        running.set()
        await asyncio.Event().wait()

    with patch.object(manager_module, "run_scan", scan):
        await health.health.async_scan(admin.id)
        async with asyncio.timeout(5):
            await running.wait()
        updated = await health.store.async_patch_settings(kill_switch=True)
        # The settings handler applies side effects while holding the lock that ending a grant takes.
        async with health.settings_update_lock:
            async with asyncio.timeout(5):
                await _apply_settings_side_effects(hass, health, {"kill_switch": True}, updated, False)
        async with asyncio.timeout(5):
            await asyncio.wait([health.health.scan_task])
            await hass.async_block_till_done(wait_background_tasks=True)
    assert health.store.list_internal_keys() == [] and health.health_store.grants == []
    assert health.health_store.last_scan["id"] == "kept"
    assert health.health_store.failure["reason"] == "access_ended"
    assert get_approval(health.store, approval.id).closure_reason == REASON_KILL_SWITCH


async def test_a_scan_that_finishes_as_the_switch_is_thrown_does_not_replace_the_report(hass, health, admin):
    health.health_store.add_scan(dict(REPORT))
    await health.health.async_start(admin.id)

    async def scan(*_args):
        await _kill(health)
        return {**REPORT, "id": "new", "cancelled": False, "findings": []}

    with patch.object(manager_module, "run_scan", scan):
        await health.health.async_scan(admin.id)
        await health.health.scan_task
    assert health.health_store.last_scan["id"] == "kept"
    assert health.health.scan_progress["status"] == "failed" and health.health.grant_for(admin.id) is None


async def test_the_manager_starts_nothing_while_it_is_on(hass, health, admin):
    manager = health.health
    await manager.async_start(admin.id)
    await _kill(health)
    health.health_store.add_scan(dict(REPORT))
    for call in (manager.async_start(admin.id), manager.async_extend(admin.id), manager.async_scan(admin.id),
                 manager.async_queue_fix(admin.id, "hf_a"), manager.async_queue_group_fix(admin.id, ["hf_a"])):
        with pytest.raises(HealthGrantError) as refused:
            await call
        assert refused.value.key == "serviceDisabled"
    assert (await manager.async_check("hf_a", admin.id) is None
            and await manager.async_check_many(["hf_a"], admin.id) == {})
    assert manager.scan_task is None and "status" not in health.health_store.last_scan["findings"][0]


async def test_a_grant_whose_consent_was_under_way_when_it_was_turned_on_is_not_installed(hass, health, admin):
    real = manager_module._active_admin

    async def while_checking(hass_, user_id):
        await _kill(health)
        return await real(hass_, user_id)

    with patch.object(manager_module, "_active_admin", while_checking), pytest.raises(HealthGrantError):
        await health.health.async_start(admin.id)
    assert health.store.list_internal_keys() == [] and health.health_store.grants == []


@pytest.mark.parametrize("batch", [False, True])
async def test_a_check_under_way_when_it_is_turned_on_marks_nothing_fixed(hass, health, admin, batch):
    """Reads refused mid-check find nothing, which must not read as the problem being gone."""
    await health.health.async_start(admin.id)
    health.health_store.add_scan({"findings": [{"ref": "hf_a", "section": "logs"}]})

    async def check(*_args):
        await _kill(health)
        return SectionCheck(frozenset(), True)

    with patch.object(manager_module, "check_section", check):
        if batch:
            assert await health.health.async_check_many(["hf_a"], admin.id) == {}
        else:
            assert await health.health.async_check("hf_a", admin.id) is None
    assert "status" not in health.health_store.last_scan["findings"][0]


@pytest.mark.parametrize(("view", "method", "body", "extra"), [
    (admin_health.PhoenixAdminHealthGrantView, "post", None, {}),
    (admin_health.PhoenixAdminHealthGrantView, "patch", {"action": "extend"}, {}),
    (admin_health.PhoenixAdminHealthScanView, "post", None, {}),
    (admin_health.PhoenixAdminHealthCheckView, "post", None, {"ref": "hf_a"}),
    (admin_health.PhoenixAdminHealthFixView, "post", None, {"ref": "hf_a"}),
    (admin_health.PhoenixAdminHealthGroupFixView, "post", {"refs": ["hf_a"]}, {}),
    (admin_health.PhoenixAdminHealthRestartView, "post", None, {}),
    (admin_health.PhoenixAdminHealthNotesView, "get", None, {"ref": "hf_a"}),
])
async def test_what_starts_work_answers_service_disabled(hass, health, view, method, body, extra):
    health.health_store.add_scan(dict(REPORT))
    health.health_store.settings.sections["outside"] = True
    await _kill(health)
    # With access still held, as in the moment before it is ended.
    with patch.object(admin_health, "update_reviews", AsyncMock()) as notes, \
            patch.object(health.health, "grant_for", return_value=object()):
        response = await getattr(_view(view, hass), method)(_request(body), **extra)
    assert response.status == 503 and json.loads(response.text)["message_key"] == "adminError.serviceDisabled"
    # A refused scan keeps no failure and looks up no model; no update notes are read.
    assert health.health_store.failure is None and not notes.called


async def test_an_administrator_can_still_look_and_clean_up(hass, health):
    store = health.health_store
    store.add_scan(dict(REPORT))
    store.verdicts["hf_a"] = {"ref": "hf_a", "verdict": "real"}
    await _kill(health)
    calls = [
        (admin_health.PhoenixAdminHealthGrantView, "get", None, {}),
        (admin_health.PhoenixAdminHealthGrantView, "patch", {"action": "end"}, {}),
        (admin_health.PhoenixAdminHealthScanView, "get", None, {}),
        (admin_health.PhoenixAdminHealthScanView, "delete", None, {}),
        (admin_health.PhoenixAdminHealthReportView, "get", None, {}),
        (admin_health.PhoenixAdminHealthIgnoreView, "put", {"mode": "always"}, {"ref": "hf_a"}),
        (admin_health.PhoenixAdminHealthIgnoreView, "delete", None, {"ref": "hf_a"}),
        (admin_health.PhoenixAdminHealthVerdictView, "delete", None, {"ref": "hf_a"}),
        (admin_health.PhoenixAdminHealthSettingsView, "get", None, {}),
        (admin_health.PhoenixAdminHealthSettingsView, "put", {"battery_high_days": 7}, {}),
        (admin_health.PhoenixAdminHealthExclusionsView, "put", {"areas": ["garage"]}, {}),
        (admin_health.PhoenixAdminHealthPlacesView, "get", None, {}),
        (admin_health.PhoenixAdminHealthPlacesView, "post", {}, {}),
        (admin_health.PhoenixAdminHealthReportView, "delete", None, {}),
    ]
    for view, method, body, extra in calls:
        response = await getattr(_view(view, hass), method)(_request(body), **extra)
        assert response.status == 200, (view.__name__, method, response.text)
    assert store.scans == [] and store.exclusions["areas"] == ["garage"]


async def test_a_restart_with_it_on_brings_no_grant_back_and_still_watches_users(hass, health, admin):
    await health.health.async_start(admin.id)
    await _kill(health)
    fresh = HealthManager(hass, health, health.health_store)
    health.health.async_unload()
    health.store.pop_internal_key(manager_module.grant_id(admin.id))
    health.health = fresh
    await fresh.async_restore()
    assert health.store.list_internal_keys() == [] and health.health_store.grants == []
    await health.store.async_patch_settings(kill_switch=False)
    # The first user is the owner, who stays an administrator whatever their groups.
    second = await hass.auth.async_create_user("Second", group_ids=["system-admin"])
    await fresh.async_start(second.id)
    await hass.auth.async_update_user(second, group_ids=["system-users"])
    await hass.async_block_till_done(wait_background_tasks=True)
    assert fresh.grant_for(second.id) is None


async def test_no_outside_request_or_database_download_starts(hass, health):
    await _kill(health)
    with patch.object(outside, "async_get_clientsession") as session:
        with pytest.raises(outside.OutsideError):
            await outside.fetch(hass, f"https://{outside.OSV_HOST}/v1/query", max_bytes=10, body={})
    session.assert_not_called()
    store = HealthStore()
    with patch.object(geo, "fetch", AsyncMock()) as download:
        assert await geo.ensure_databases(hass, store, NOW) is False
    # No attempt is counted, so the first lookup afterwards downloads straight away.
    assert not download.called and "tried" not in store.geo


class _Notes(UpdateEntity):
    def __init__(self, notes: str, then=None) -> None:
        self._notes, self._then, self.read = notes, then, 0

    async def async_release_notes(self) -> str | None:
        self.read += 1
        if self._then is not None:
            await self._then()
        return self._notes


async def _account(hass, data, monkeypatch) -> None:
    store = llm_accounts.AgentCliStore(AsyncMock())
    hass.data["_phoenix_agentcli_store"] = store
    account = await store.add("typesafe", {"api_key": "wire-secret", "model": "jev-latest"})
    await data.store.async_patch_settings(decision_provider_id=account)


def _pending(hass, entity) -> Finding:
    hass.data.setdefault("entity_components", {})["update"] = SimpleNamespace(get_entity=lambda _id: entity)
    hass.states.async_set("update.addon", "on", {})
    return Finding("updates", "update_pending", "low", "entity", "update.addon", "Addon",
                   params={"installed": "1.0", "latest": "2.0"})


@pytest.mark.parametrize("when", ["before", "while the notes are read", "after the budget slot"])
async def test_no_update_review_reaches_the_decision_account(hass, health, decision_wire, monkeypatch, when):
    """The switch may be thrown while a scan reviews updates; the request is never sent."""
    await _account(hass, health, monkeypatch)
    health.decision_budget = decision_wire.budget_gate()

    async def kill():
        await _kill(health)

    entity = _Notes("Removed: the legacy API.", kill if when == "while the notes are read" else None)
    finding = _pending(hass, entity)
    if when == "before":
        await _kill(health)
    elif when == "after the budget slot":
        decision_wire.before_send[1] = kill
    await update_review.review_updates(hass, health, [finding])
    assert decision_wire.posts == [] and health.health_store.update_reviews == {}
    assert "review" not in finding.params and entity.read == (0 if when == "before" else 1)


async def test_the_update_review_asks_the_decision_account_while_it_is_off(hass, health, decision_wire, monkeypatch):
    """Positive control for the refusals above: the same home sends one request."""
    await _account(hass, health, monkeypatch)
    health.decision_budget = decision_wire.budget_gate()
    await update_review.review_updates(hass, health, [_pending(hass, _Notes("Removed: the legacy API."))])
    assert len(decision_wire.posts) == 1


@pytest.mark.parametrize("killed", [False, True])
async def test_the_decision_account_judges_findings_only_while_it_is_off(hass, health, decision_wire, monkeypatch, killed):
    await _account(hass, health, monkeypatch)
    health.decision_budget = decision_wire.budget_gate()
    if killed:
        await _kill(health)
    scan = {"findings": [{"ref": "hf_a", "section": "logs", "problem": "log_errors", "severity": "low",
                          "object_kind": "system", "object_id": "x", "name": "X", "params": {}, "evidence": {}}]}
    await triage.triage_with_decision(hass, health, scan)
    assert bool(decision_wire.posts) is not killed


async def test_the_decision_account_is_not_asked_once_it_is_turned_on_mid_review(hass, health, decision_wire,
                                                                                monkeypatch):
    await _account(hass, health, monkeypatch)
    health.decision_budget = decision_wire.budget_gate()

    async def kill():
        await _kill(health)

    decision_wire.before_send[2] = kill
    findings = [{"ref": ref, "section": "logs", "problem": "log_errors", "severity": "low", "object_kind": "system",
                 "object_id": ref, "name": ref, "params": {}, "evidence": {}} for ref in ("hf_a", "hf_b", "hf_c")]
    await triage.triage_with_decision(hass, health, {"findings": findings})
    assert len(decision_wire.posts) == 1


@pytest.mark.parametrize(("outcome", "status"), [("denied", 409), ("invalid_request", 409), ("pending_approval", 200)])
async def test_a_refused_fix_is_said_not_answered_as_queued(hass, health, outcome, status):
    """A fix refused on the way (a guardrail, its own check) answers with a reason, so the button seems to do something."""
    health.health_store.add_scan(dict(REPORT))
    queued = (outcome, "appr_1" if outcome == "pending_approval" else None)
    with patch.object(health.health, "async_queue_fix", AsyncMock(return_value=queued)):
        response = await _view(admin_health.PhoenixAdminHealthFixView, hass).post(_request(None), ref="hf_a")
    assert response.status == status
    if status == 409:
        assert json.loads(response.text)["message_key"] == "adminError.healthFixRefused"
