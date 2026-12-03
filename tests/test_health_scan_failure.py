"""A scan that does not finish never replaces the last report: it keeps why, and Health access ends.

Cancelling, ending access, a provider failure in a review call and a missing model each stop the
scan; the report stays the last finished one, the reason is kept for the panel, and the grant ends.
The review model is Health Settings' choice, else Agent Chat's, read again before each call.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.agent_turn import TURN_AUTHORITY_LOST, TURN_OK, TURN_PROVIDER_ERROR
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import manager as manager_module
from custom_components.phoenix_mcp.health import model as model_module
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.model import HealthModelError, health_model, stop_on_failure
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter

_PREVIOUS = {"id": "old", "started_at": "2026-11-24T10:00:00+00:00", "finished_at": "2026-11-24T10:05:00+00:00",
             "cancelled": False, "findings": [{"ref": "hf_old", "section": "devices"}],
             "coverage": {"devices": {"status": "scanned"}}, "summary": {"text": "Before."}}


@pytest.fixture
async def admin(hass: HomeAssistant):
    return await hass.auth.async_create_user("Admin", group_ids=["system-admin"])


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.health_store = HealthStore()
    data.health_store.scans = [dict(_PREVIOUS)]
    data.health = HealthManager(hass, data, data.health_store)
    yield data
    data.health.async_unload()


def _finished(progress: dict) -> dict:
    return {"id": progress["id"], "started_at": "2026-11-25T10:00:00+00:00", "finished_at": "2026-11-25T10:05:00+00:00",
            "cancelled": False, "findings": [{"ref": "hf_new", "section": "devices"}],
            "coverage": {"devices": {"status": "scanned"}}}


async def _wait(manager: HealthManager) -> None:
    assert manager.scan_task is not None
    await asyncio.wait_for(asyncio.shield(manager.scan_task), 5)


async def test_a_cancelled_scan_keeps_the_last_report_and_ends_access(hass, health, admin):
    started = asyncio.Event()

    async def slow(_hass, _data, _key, _progress):
        started.set()
        await asyncio.sleep(60)

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", slow):
        progress = await manager.async_scan(admin.id)
        await started.wait()
        assert manager.cancel_scan()
        await _wait(manager)
    assert health.health_store.last_scan["id"] == "old"
    assert health.health_store.failure["reason"] == "cancelled"
    assert progress["status"] == "cancelled" and progress["reason"] == "cancelled"
    assert manager.grant_for(admin.id) is None


async def test_a_restart_during_the_review_leaves_the_last_report_exactly_as_it_was(hass, health, admin):
    import copy
    from custom_components.phoenix_mcp.health.language import drop_other_language
    previous = {**_PREVIOUS, "language": "zh-Hans",
                "findings": [{"ref": "hf_old", "section": "devices",
                              "triage": {"verdict": "real", "reason": "离线。", "cause": 0}}],
                "triage": {"causes": [{"refs": ["hf_old"], "cause": "网关重启。"}]},
                "translations": {"en": {"model": "m", "texts": {"离线。": "Offline."}, "total": 1, "kept": 1}}}
    health.health_store.scans = [copy.deepcopy(previous)]
    reviewing = asyncio.Event()

    async def partial(_hass, _data, _key, progress):
        # Devices timed out, so the previous finding is carried into the new scan's review.
        return {**_finished(progress), "findings": [], "coverage": {"devices": {"status": "timed_out"}}}

    async def judge(scan):
        scan["language"] = "ja"
        drop_other_language(scan)
        scan["translations"] = {}
        reviewing.set()
        await asyncio.sleep(60)

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", partial):
        await manager.async_scan(admin.id, judge=judge)
        await reviewing.wait()
        manager.async_unload()
        await _wait(manager)
    assert health.health_store.scans == [previous]
    assert health.health_store.failure["reason"] == "restarted"


async def test_cancelling_and_ending_access_together_keep_the_reason(hass, health, admin):
    started = asyncio.Event()

    async def slow(_hass, _data, _key, _progress):
        started.set()
        await asyncio.sleep(60)

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", slow):
        await manager.async_scan(admin.id)
        await started.wait()
        # As the cancel endpoint does: stop the scan, then end the access, which must not stop it twice.
        manager.cancel_scan()
        await manager.async_end(admin.id)
        await _wait(manager)
    assert health.health_store.failure is not None and health.health_store.failure["reason"] == "cancelled"


async def test_a_scan_a_section_cancelled_is_not_kept(hass, health, admin):
    async def partial(_hass, _data, _key, progress):
        return {**_finished(progress), "cancelled": True}

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", partial):
        await manager.async_scan(admin.id)
        await _wait(manager)
    assert health.health_store.last_scan["id"] == "old"
    assert health.health_store.failure["reason"] == "cancelled"


async def test_ending_access_during_a_scan_is_its_reason(hass, health, admin):
    started = asyncio.Event()

    async def slow(_hass, _data, _key, _progress):
        started.set()
        await asyncio.sleep(60)

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", slow):
        await manager.async_scan(admin.id)
        await started.wait()
        await manager.async_end(admin.id)
        await _wait(manager)
    assert health.health_store.failure["reason"] == "access_ended"
    assert health.health_store.last_scan["id"] == "old"


async def test_a_provider_failure_stops_the_scan_and_ends_access(hass, health, admin):
    async def done(_hass, _data, _key, progress):
        return _finished(progress)

    async def judge(_scan):
        raise HealthModelError("rate_limit", "rate_limit Provider request failed (HTTP 429).")

    manager = health.health
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", done):
        progress = await manager.async_scan(admin.id, judge=judge)
        await _wait(manager)
    assert progress["status"] == "failed" and progress["reason"] == "rate_limit"
    assert health.health_store.last_scan["id"] == "old"
    assert health.health_store.failure["reason"] == "rate_limit"
    # The provider's own words are kept for an administrator, beside the reason.
    assert health.health_store.failure["detail"] == "rate_limit Provider request failed (HTTP 429)."
    assert manager.grant_for(admin.id) is None


async def test_any_other_review_failure_keeps_the_rules_report(hass, health, admin):
    async def done(_hass, _data, _key, progress):
        return _finished(progress)

    async def judge(_scan):
        raise ValueError("not a provider failure")

    manager = health.health
    health.health_store.failure = {"reason": "rate_limit", "at": "2026-11-25T09:00:00+00:00"}
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", done):
        progress = await manager.async_scan(admin.id, judge=judge)
        await _wait(manager)
    assert progress["status"] == "done"
    assert "review_started" in progress and progress["review_expected"] > 0
    # A finished scan replaces the report and forgets the last failure.
    assert health.health_store.last_scan["findings"][0]["ref"] == "hf_new"
    assert health.health_store.failure is None
    assert manager.grant_for(admin.id) is not None


async def test_a_finished_review_is_timed_for_the_next_scan(hass, health, admin):
    async def done(_hass, _data, _key, progress):
        return _finished(progress)

    manager = health.health

    async def judge(_scan):
        # As the scan view does: name the account and model the review uses.
        assert manager.scan_progress is not None
        manager.scan_progress["review_model"] = "acct|m1"

    health.health_store.review_seconds = {"other|m2": 300.0}
    await manager.async_start(admin.id)
    with patch.object(manager_module, "run_scan", done):
        progress = await manager.async_scan(admin.id, judge=judge)
        await _wait(manager)
    # A first review is measured against a first guess; the next of this account and model against this
    # one, and another model keeps its own.
    assert progress["review_expected"] == manager_module.REVIEW_EXPECTED_SECONDS
    assert health.health_store.review_seconds["acct|m1"] >= 1.0
    assert health.health_store.review_seconds["other|m2"] == 300.0


async def test_a_refused_scan_keeps_why_and_ends_access(hass, health, admin):
    manager = health.health
    await manager.async_start(admin.id)
    await manager.async_refuse_scan(admin.id, "no_model")
    assert health.health_store.failure["reason"] == "no_model"
    assert manager.grant_for(admin.id) is None
    assert health.health_store.last_scan["id"] == "old"


def test_provider_errors_stop_the_scan_with_a_reason():
    stop_on_failure(SimpleNamespace(outcome=TURN_OK, text="{}"))
    for code, reason in (("rate_limit", "rate_limit"), ("network", "network"), ("provider_slow", "network"),
                         ("auth", "auth"), ("billing_setup", "quota"), ("provider_context_limit", "too_large"),
                         ("something_new", "provider_error"), ("", "provider_error")):
        with pytest.raises(HealthModelError) as raised:
            stop_on_failure(SimpleNamespace(outcome=TURN_PROVIDER_ERROR, detail_code=code, detail="Said no."))
        assert raised.value.reason == reason
        assert raised.value.detail == " ".join(part for part in (code, "Said no.") if part)
    with pytest.raises(HealthModelError) as raised:
        stop_on_failure(SimpleNamespace(outcome=TURN_AUTHORITY_LOST))
    assert raised.value.reason == "access_ended"


async def test_the_health_model_falls_back_to_agent_chat(hass):
    accounts = {"gone": None, "chat": SimpleNamespace(model="m1"), "empty": SimpleNamespace(model="")}
    secrets = MagicMock()
    secrets.resolve.side_effect = lambda instance_id, _model: accounts.get(instance_id)
    data = SimpleNamespace(health_store=SimpleNamespace(settings=SimpleNamespace(instance_id="gone", model="x")))
    with patch.object(model_module, "_get_secret_store", AsyncMock(return_value=secrets)):
        assert await health_model(hass, data, "chat", "m2") == ("chat", "m2")
        data.health_store.settings.instance_id = "chat"
        assert await health_model(hass, data, "", None) == ("chat", "x")
        data.health_store.settings.instance_id = "empty"
        assert await health_model(hass, data, "gone", None) is None


async def test_a_review_call_that_failed_for_a_moment_is_tried_once_more():
    answers = iter([SimpleNamespace(outcome=TURN_PROVIDER_ERROR, detail_code="provider_incomplete", detail="cut short"),
                    SimpleNamespace(outcome=TURN_OK, text="{}")])
    call = AsyncMock(side_effect=lambda: next(answers))
    with patch.object(model_module, "REVIEW_RETRY_SECONDS", 0):
        turn = await model_module.review_turn(call)
    assert turn.outcome == TURN_OK and call.await_count == 2


async def test_a_refusal_or_a_call_that_ran_out_of_time_is_not_tried_again():
    for code in ("auth", "provider_rejected", "provider_slow", "quota"):
        call = AsyncMock(return_value=SimpleNamespace(outcome=TURN_PROVIDER_ERROR, detail_code=code, detail=""))
        with patch.object(model_module, "REVIEW_RETRY_SECONDS", 0):
            turn = await model_module.review_turn(call)
        assert turn.detail_code == code and call.await_count == 1
    # A second failure stops the scan as before, and reads as the provider being out of reach.
    with pytest.raises(HealthModelError) as raised:
        stop_on_failure(SimpleNamespace(outcome=TURN_PROVIDER_ERROR, detail_code="provider_incomplete", detail=""))
    assert raised.value.reason == "network"


async def test_stopping_home_assistant_mid_scan_keeps_the_grant_and_says_restarted(
        hass, hass_storage, enable_custom_integrations, admin, monkeypatch):
    """The scan ends cancelled, not raising; its reason reaches the final write and the grant stays recorded."""
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.phoenix_mcp.const import DOMAIN, HEALTH_STORAGE_KEY

    started = asyncio.Event()

    async def run_scan(_hass, _data, _key, _progress):
        started.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(manager_module, "run_scan", run_scan)
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    manager = hass.data[DOMAIN].health
    await manager.async_start(admin.id)
    await manager.async_scan(admin.id)
    await started.wait()
    task = manager.scan_task
    await hass.async_stop()
    assert task.done()
    assert task.cancelled() or task.exception() is None, repr(task.exception())
    stored = hass_storage[HEALTH_STORAGE_KEY]["data"]
    assert stored["failure"]["reason"] == "restarted"
    assert [grant["created_by"] for grant in stored["grants"]] == [admin.id]


async def test_a_local_model_server_is_expected_to_take_longer_at_first(hass):
    accounts = {"home": {"kind": "ollama"}, "cloud": {"kind": "claude"}}
    secrets = MagicMock()
    secrets.get.side_effect = accounts.get
    with patch.object(model_module, "_get_secret_store", AsyncMock(return_value=secrets)):
        assert await model_module.first_review_seconds(hass, "home") == model_module.REVIEW_EXPECTED_LOCAL_SECONDS
        assert await model_module.first_review_seconds(hass, "cloud") == model_module.REVIEW_EXPECTED_SECONDS
        assert await model_module.first_review_seconds(hass, "gone") == model_module.REVIEW_EXPECTED_SECONDS
