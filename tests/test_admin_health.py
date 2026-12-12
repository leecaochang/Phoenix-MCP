"""The Health admin views: administrators only, refused while Health is off, the report always readable.

Settings and exclusions are clamped and shared; an ignore needs a finding of the current report.
The usual sign-in places are listed per user and forgotten one address, one user or all at a time.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from custom_components.phoenix_mcp.admin import health as admin_health
from custom_components.phoenix_mcp.admin.health import (
    PhoenixAdminHealthExclusionsView, PhoenixAdminHealthGrantView, PhoenixAdminHealthIgnoreView,
    PhoenixAdminHealthPlacesView, PhoenixAdminHealthReportView, PhoenixAdminHealthScanView, PhoenixAdminHealthSettingsView,
    PhoenixAdminHealthVerdictView,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from tests.runtime_fixtures import make_admin_request


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()
    if data.sensor_flush_cancel is not None:
        data.sensor_flush_cancel()


def _view(cls, hass):
    view = cls()
    view.hass = hass
    return view


def _body(response) -> dict:
    return json.loads(response.text)


async def test_non_administrators_are_refused(hass, health):
    response = await _view(PhoenixAdminHealthReportView, hass).get(make_admin_request(is_admin=False))
    assert response.status == 403


async def test_turned_off_refuses_everything_but_the_report(hass, health):
    await health.store.async_patch_settings(health_enabled=False)
    for view, method in ((PhoenixAdminHealthGrantView, "post"), (PhoenixAdminHealthScanView, "post"),
                         (PhoenixAdminHealthGrantView, "get")):
        response = await getattr(_view(view, hass), method)(make_admin_request(body=b"{}"))
        assert response.status == 409 and "healthDisabled" in response.text
    report = await _view(PhoenixAdminHealthReportView, hass).get(make_admin_request())
    assert report.status == 200 and _body(report)["scan"] is None


async def test_scanning_needs_health_access(hass, health):
    response = await _view(PhoenixAdminHealthScanView, hass).post(make_admin_request(body=b"{}"))
    assert response.status == 409 and "healthNoGrant" in response.text


async def test_settings_are_clamped_and_shared(hass, health):
    body = json.dumps({"battery_empty_level": 99, "database_window_days": 3, "sections": {"logs": False}}).encode()
    response = await _view(PhoenixAdminHealthSettingsView, hass).put(make_admin_request(body=body))
    settings = _body(response)
    assert settings["battery_empty_level"] == 10 and settings["database_window_days"] == 1
    assert settings["sections"]["logs"] is False and settings["sections"]["devices"] is True
    assert health.health_store.settings.sections["logs"] is False
    assert (settings["instance_id"], settings["model"]) == ("", "")  # empty: the Agent Chat account and model


async def test_the_health_model_is_kept_and_a_partial_update_leaves_it(hass, health):
    view = _view(PhoenixAdminHealthSettingsView, hass)
    await view.put(make_admin_request(body=json.dumps({"instance_id": " acct1 ", "model": "claude-sonnet-5-5"}).encode()))
    settings = _body(await view.put(make_admin_request(body=b'{"battery_high_days": 7}')))
    assert (settings["instance_id"], settings["model"], settings["battery_high_days"]) == ("acct1", "claude-sonnet-5-5", 7)
    cleared = _body(await view.put(make_admin_request(body=json.dumps({"instance_id": None, "model": 5}).encode())))
    assert (cleared["instance_id"], cleared["model"]) == ("", "")


async def test_a_partial_section_map_changes_only_the_sections_it_names(hass, health):
    view = _view(PhoenixAdminHealthSettingsView, hass)
    await view.put(make_admin_request(body=b'{"sections": {"logs": false}}'))
    settings = _body(await view.put(make_admin_request(body=b'{"sections": {"outside": true}}')))
    assert settings["sections"]["outside"] is True
    assert settings["sections"]["logs"] is False
    assert settings["sections"]["batteries"] is True


async def test_exclusions_keep_only_known_kinds(hass, health):
    body = json.dumps({"areas": ["garage", 7], "labels": ["test"], "other": ["x"]}).encode()
    response = await _view(PhoenixAdminHealthExclusionsView, hass).put(make_admin_request(body=body))
    assert _body(response) == {"areas": ["garage"], "labels": ["test"], "integrations": [], "devices": [], "entities": [],
                               "patterns": []}


async def test_an_ignore_needs_a_current_finding_and_a_known_mode(hass, health):
    health.health_store.add_scan({"findings": [{"ref": "hf_a", "fingerprint": "fp", "section": "logs"}]})
    view = _view(PhoenixAdminHealthIgnoreView, hass)
    bad_mode = await view.put(make_admin_request(body=b'{"mode": "forever"}'), ref="hf_a")
    assert bad_mode.status == 400 and "healthIgnoreModeInvalid" in bad_mode.text
    missing = await view.put(make_admin_request(body=b'{"mode": "always"}'), ref="hf_missing")
    assert missing.status == 404
    ok = await view.put(make_admin_request(body=b'{"mode": "seven_days"}'), ref="hf_a")
    assert ok.status == 200 and health.health_store.ignores["hf_a"]["until"]
    gone = await view.delete(make_admin_request(), ref="hf_a")
    assert _body(gone)["removed"] is True and "hf_a" not in health.health_store.ignores


async def test_turning_health_off_under_the_settings_lock_ends_grants_without_waiting_on_itself(hass, health):
    """The settings handler applies side effects while holding its lock; ending a grant takes that lock."""
    import asyncio

    from custom_components.phoenix_mcp.admin.settings import _apply_settings_side_effects

    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await health.health.async_start(admin.id)
    updated = await health.store.async_patch_settings(health_enabled=False)
    async with health.settings_update_lock:
        async with asyncio.timeout(5):
            await _apply_settings_side_effects(hass, health, {"health_enabled"}, updated, False)
    await hass.async_block_till_done()
    assert health.store.list_internal_keys() == []


async def test_clearing_results_forgets_every_scan_and_verdict_but_keeps_ignores(hass, health):
    store = health.health_store
    store.add_scan({"findings": [{"ref": "hf_a", "fingerprint": "fp", "section": "logs"}]})
    store.verdicts["hf_a"] = {"ref": "hf_a", "verdict": "real"}
    store.ignores["hf_a"] = {"ref": "hf_a", "mode": "always"}
    view = _view(PhoenixAdminHealthReportView, hass)
    assert (await view.delete(make_admin_request(is_admin=False))).status == 403
    health.health.scan_running = lambda: True
    busy = await view.delete(make_admin_request())
    assert busy.status == 409 and "healthScanRunning" in busy.text and store.scans
    health.health.scan_running = lambda: False
    done = await view.delete(make_admin_request())
    assert done.status == 200 and store.scans == [] and store.verdicts == {} and "hf_a" in store.ignores
    assert _body(await view.get(make_admin_request()))["scan"] is None


async def test_usual_sign_in_places_are_listed_and_forgotten(hass, health):
    ann = await hass.auth.async_create_user("Ann")
    store = health.health_store
    store.signin_places = {ann.id: {"81.2.69.160": "2026-11-20T08:00:00+00:00", "81.2.69.192": "2026-11-21T08:00:00+00:00"},
                           "gone": {"81.2.69.10": "2026-11-22T08:00:00+00:00"}}
    store.signin_learned = True
    view = _view(PhoenixAdminHealthPlacesView, hass)
    listed = _body(await view.get(make_admin_request()))
    assert listed["learned"] is True
    # A user Home Assistant no longer has is listed without a name, so their places can still be forgotten.
    assert {user["user_id"]: (user["name"], [place["address"] for place in user["places"]]) for user in listed["users"]} == {
        ann.id: ("Ann", ["81.2.69.160", "81.2.69.192"]), "gone": ("?", ["81.2.69.10"])}
    one = _body(await view.post(make_admin_request(body=json.dumps({"user_id": ann.id, "address": "81.2.69.192"}).encode())))
    assert one["forgotten"] == 1 and set(store.signin_places[ann.id]) == {"81.2.69.160"} and store.signin_learned
    user = _body(await view.post(make_admin_request(body=json.dumps({"user_id": ann.id}).encode())))
    assert user["forgotten"] == 1 and ann.id not in store.signin_places and store.signin_learned
    everyone = _body(await view.post(make_admin_request(body=b"{}")))
    assert everyone == {"users": [], "learned": False, "forgotten": 1}  # the departed user's one address
    assert store.signin_places == {} and store.signin_learned is False


async def test_usual_sign_in_places_name_where_they_are_only_while_outside_lookups_are_on(hass, health):
    ann = await hass.auth.async_create_user("Ann")
    store = health.health_store
    store.signin_places = {ann.id: {"81.2.69.160": "2026-11-20T08:00:00+00:00"}}
    found = AsyncMock(return_value={"81.2.69.160": {"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712}})
    view = _view(PhoenixAdminHealthPlacesView, hass)
    with patch.object(admin_health, "locate", found):
        off = _body(await view.get(make_admin_request()))
        assert "location" not in off["users"][0]["places"][0] and not found.called
        store.settings.sections["outside"] = True
        on = _body(await view.get(make_admin_request()))
    assert on["users"][0]["places"][0]["location"] == {"country": "GB", "network": "Andrews & Arnold Ltd", "asn": 20712}
    assert found.call_args.args[3] == ["81.2.69.160"]
    # With the Security Checkup off nothing is looked up or downloaded; locations that cannot be had show none.
    found.reset_mock()
    store.settings.security_enabled = False
    with patch.object(admin_health, "locate", found):
        assert "location" not in _body(await view.get(make_admin_request()))["users"][0]["places"][0]
    assert not found.called
    store.settings.security_enabled = True
    with patch.object(admin_health, "locate", AsyncMock(return_value=None)):
        assert "location" not in _body(await view.get(make_admin_request()))["users"][0]["places"][0]


async def test_forgetting_places_needs_a_user_for_an_address_and_health_on(hass, health):
    view = _view(PhoenixAdminHealthPlacesView, hass)
    for body in ({"address": "81.2.69.10"}, {"user_id": 5}, {"user_id": "u", "address": 7}):
        response = await view.post(make_admin_request(body=json.dumps(body).encode()))
        assert response.status == 400 and "healthPlacesInvalid" in response.text
    assert (await view.get(make_admin_request(is_admin=False))).status == 403
    await health.store.async_patch_settings(health_enabled=False)
    assert (await view.post(make_admin_request(body=b"{}"))).status == 409


async def test_cancelling_ends_access_only_when_it_stops_a_running_scan(hass, health):
    manager = health.health
    # The last scan's progress stays after it ends: its starter's access must not end with a late cancel.
    manager.scan_progress = {"started_by": "other-admin", "status": "done"}
    view = _view(PhoenixAdminHealthScanView, hass)
    with patch.object(manager, "async_end", AsyncMock()) as ended:
        response = await view.delete(make_admin_request())
        assert _body(response)["cancelled"] is False and not ended.called
        with patch.object(manager, "scan_running", return_value=True), patch.object(manager, "cancel_scan", return_value=True):
            response = await view.delete(make_admin_request())
        assert _body(response)["cancelled"] is True
        assert [call.args[0] for call in ended.await_args_list] == ["other-admin", "admin-user-id"]


async def test_removing_an_ignore_or_a_verdict_and_cancelling_a_scan_are_audited(hass, health):
    """Each DELETE that changes something writes an admin audit row; one that finds nothing writes none."""
    store, manager = health.health_store, health.health
    store.add_scan({"findings": [{"ref": "hf_a", "fingerprint": "fp", "section": "logs"}]})
    store.ignores["hf_a"] = {"mode": "always"}
    store.verdicts["hf_a"] = {"verdict": "expected"}

    def recorded() -> list[str]:
        return [call.kwargs["resource"] for call in health.audit.record.call_args_list]

    await _view(PhoenixAdminHealthIgnoreView, hass).delete(make_admin_request(), ref="hf_a")
    await _view(PhoenixAdminHealthVerdictView, hass).delete(make_admin_request(), ref="hf_a")
    await _view(PhoenixAdminHealthIgnoreView, hass).delete(make_admin_request(), ref="hf_a")
    await _view(PhoenixAdminHealthScanView, hass).delete(make_admin_request())
    assert recorded() == ["health/ignore/remove", "health/verdict/remove"]
    with patch.object(manager, "scan_running", return_value=True), patch.object(manager, "cancel_scan", return_value=True), \
            patch.object(manager, "async_end", AsyncMock()):
        await _view(PhoenixAdminHealthScanView, hass).delete(make_admin_request())
    assert recorded()[-1] == "health/scan/cancel"


async def test_the_control_review_runs_alongside_the_findings_review_and_joins_after_it(hass, health):
    """The control review does not wait for the findings review; its findings join only after that review has
    read the scan, so it never judges them. The scan keeps the language the panel asked in."""
    import asyncio

    manager = health.health
    started = asyncio.Event()
    seen_by_review: list[list[str]] = []

    async def triage(_hass, _data, _key, _instance, _model, scan, _ended):
        # Finishes only once the control review has started: run one after the other, this would time out.
        await asyncio.wait_for(started.wait(), 5)
        seen_by_review.append([f["ref"] for f in scan["findings"]])

    async def judge_control(_hass, _data, _key, _instance, _model, scan):
        started.set()
        scan.pop("control_candidates", None)
        scan["findings"].append({"ref": "hf_control"})
        scan["control_review"] = {"model": "m", "judged": 1}

    judges = []

    async def async_scan(_user_id, judge):
        judges.append(judge)
        return {"status": "running"}

    with patch.object(manager, "grant_for", return_value=object()), \
            patch.object(manager, "async_scan", async_scan), \
            patch.object(admin_health, "health_model", AsyncMock(return_value=("acct", None))), \
            patch.object(admin_health, "first_review_seconds", AsyncMock(return_value=60)), \
            patch.object(admin_health, "triage", triage), \
            patch.object(admin_health, "judge_control", judge_control), \
            patch.object(admin_health, "summarize", AsyncMock(return_value=None)):
        response = await _view(PhoenixAdminHealthScanView, hass).post(
            make_admin_request(body=json.dumps({"language": "zh-Hans"}).encode()))
        assert response.status == 200
        scan = {"findings": [{"ref": "hf_a"}], "control_candidates": [{"x": 1}], "coverage": {}}
        await judges[0](scan)
    assert seen_by_review == [["hf_a"]]
    assert [f["ref"] for f in scan["findings"]] == ["hf_a", "hf_control"]
    assert scan["control_review"] == {"model": "m", "judged": 1} and "control_candidates" not in scan
    assert scan["language"] == "zh-Hans"


async def test_on_a_local_server_the_control_review_waits_for_the_findings_review(hass, health):
    """A local server answers one request at a time, so the two reviews take turns instead of competing."""
    manager = health.health
    order: list[str] = []

    async def triage(_hass, _data, _key, _instance, _model, scan, _ended):
        order.append("triage start")
        await asyncio.sleep(0.02)
        order.append("triage end")

    async def judge_control(_hass, _data, _key, _instance, _model, scan):
        order.append("control")
        scan.pop("control_candidates", None)
        scan["findings"].append({"ref": "hf_control"})

    judges = []

    async def async_scan(_user_id, judge):
        judges.append(judge)
        return {"status": "running"}

    with patch.object(manager, "grant_for", return_value=object()), \
            patch.object(manager, "async_scan", async_scan), \
            patch.object(admin_health, "health_model", AsyncMock(return_value=("acct", None))), \
            patch.object(admin_health, "first_review_seconds", AsyncMock(return_value=60)), \
            patch.object(admin_health, "serves_one_at_a_time", AsyncMock(return_value=True)), \
            patch.object(admin_health, "triage", triage), \
            patch.object(admin_health, "judge_control", judge_control), \
            patch.object(admin_health, "summarize", AsyncMock(return_value=None)):
        response = await _view(PhoenixAdminHealthScanView, hass).post(make_admin_request(body=b"{}"))
        assert response.status == 200
        scan = {"findings": [{"ref": "hf_a"}], "control_candidates": [{"x": 1}], "coverage": {}}
        await judges[0](scan)
    assert order == ["triage start", "triage end", "control"]
    assert [f["ref"] for f in scan["findings"]] == ["hf_a", "hf_control"]


async def test_a_group_fix_naming_an_unknown_finding_queues_nothing(hass, health):
    """A stale or unknown ref refuses the whole group rather than shrinking it out of sight."""
    left = {"section": "tidy", "problem": "entity_left_over", "severity": "low", "status": "open",
            "fix": {"kind": "entity_remove", "tool": "delete_entity"}}
    health.health_store.add_scan({"id": "s1", "coverage": {}, "findings": [
        {**left, "ref": "hf_a", "fix": {**left["fix"], "target": "sensor.a"}},
        {**left, "ref": "hf_b", "fix": {**left["fix"], "target": "sensor.b"}}]})
    queue = AsyncMock(return_value=[{"outcome": "pending_approval", "approval_id": "ap", "count": 1}])
    view = _view(admin_health.PhoenixAdminHealthGroupFixView, hass)
    with patch.object(health.health, "async_queue_group_fix", queue):
        stale = await view.post(make_admin_request(body=json.dumps({"refs": ["hf_a", "hf_gone"]}).encode()))
        assert stale.status == 404 and _body(stale)["message_key"] == "adminError.healthFindingNotFound"
        queue.assert_not_called()
        known = await view.post(make_admin_request(body=json.dumps({"refs": ["hf_a", "hf_b"]}).encode()))
    assert known.status == 200
    queue.assert_awaited_once_with("admin-user-id", ["hf_a", "hf_b"])


# ---- audit rows ----

@pytest.fixture
def audited(health):
    """The Health views over a real audit log, so a test reads back the row a write records."""
    health.audit = AuditLog()
    return health


def _row(data: PhoenixData) -> dict:
    rows = data.audit.query(limit=1)
    assert rows, "no audit row"
    return json.loads(rows[0].payload)


async def _admin_request_as(hass: HomeAssistant, body: bytes = b"{}"):
    """An administrator's request from a real Home Assistant administrator, as Health access needs."""
    from homeassistant.components.http.const import KEY_HASS_USER

    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    request = make_admin_request(body=body)
    request.get(KEY_HASS_USER).id = admin.id
    return request, admin.id


async def test_access_scan_and_report_writes_record_their_action(hass, audited):
    manager = audited.health
    request, _ = await _admin_request_as(hass)
    grant = _view(PhoenixAdminHealthGrantView, hass)
    assert (await grant.post(request)).status == 200
    assert _row(audited) == {"action": "start_access"}
    request.content.read = AsyncMock(return_value=b'{"action": "extend"}')
    assert (await grant.patch(request)).status == 200
    assert _row(audited) == {"action": "extend_access"}

    request.content.read = AsyncMock(return_value=json.dumps({"instance_id": "acct1", "model": "m-1"}).encode())
    with patch.object(manager, "async_scan", AsyncMock(return_value={"status": "running"})), \
            patch.object(admin_health, "health_model", AsyncMock(return_value=("acct1", "m-1"))):
        assert (await _view(PhoenixAdminHealthScanView, hass).post(request)).status == 200
    assert _row(audited) == {"action": "start_scan", "provider": "acct1", "model": "m-1"}

    manager.scan_progress = {"started_by": "other-admin", "status": "running"}
    with patch.object(manager, "scan_running", return_value=True), patch.object(manager, "cancel_scan", return_value=True), \
            patch.object(manager, "async_end", AsyncMock()):
        await _view(PhoenixAdminHealthScanView, hass).delete(make_admin_request())
    assert _row(audited) == {"action": "cancel_scan", "started_by": "other-admin"}

    manager.scan_progress = None
    assert (await _view(PhoenixAdminHealthReportView, hass).delete(make_admin_request())).status == 200
    assert _row(audited) == {"action": "clear_results"}

    request.content.read = AsyncMock(return_value=b'{"action": "end"}')
    assert (await grant.patch(request)).status == 200
    assert _row(audited) == {"action": "end_access"}


async def test_translating_the_report_records_the_language_and_model(hass, audited):
    request, user_id = await _admin_request_as(hass, json.dumps({"language": "de"}).encode())
    await audited.health.async_start(user_id)
    audited.health_store.add_scan({"findings": [{"ref": "hf_a", "triage": {"reason": "It stopped."}}], "language": "en"})
    with patch.object(admin_health, "health_model", AsyncMock(return_value=("acct1", "m-1"))), \
            patch.object(admin_health, "translate_scan", AsyncMock(return_value={"summary": "Zusammenfassung"})):
        response = await _view(admin_health.PhoenixAdminHealthTranslateView, hass).post(request)
    assert response.status == 200, response.text
    assert _row(audited) == {"action": "translate", "language": "de", "provider": "acct1", "model": "m-1"}


async def test_a_scan_the_model_wrote_nothing_for_says_so_rather_than_that_no_model_is_set_up(hass, audited):
    request, user_id = await _admin_request_as(hass, json.dumps({"language": "de"}).encode())
    await audited.health.async_start(user_id)
    audited.health_store.add_scan({"findings": [{"ref": "hf_a"}], "language": "en"})
    with patch.object(admin_health, "health_model", AsyncMock(return_value=("acct1", "m-1"))):
        response = await _view(admin_health.PhoenixAdminHealthTranslateView, hass).post(request)
    assert (response.status, json.loads(response.text)["message_key"]) == (409, "adminError.healthNoTextToTranslate")


@pytest.mark.parametrize(("finding", "key"), [
    ({"fix": {"kind": "webhook_local_only", "target": "door"}, "agent_hidden": True}, "healthFixHidden"),
    ({"fix": {"kind": "edit_automation", "target": "door"}}, "healthFixNeedsAgent"),
    ({}, "healthFixNeedsAgent"),
    ({"fix": {"kind": "webhook_local_only", "target": "door"}}, "healthFixChanged"),
])
async def test_a_fix_phoenix_cannot_queue_names_the_cause(hass, audited, finding, key):
    """The automation a webhook fix names does not exist here, so its call cannot be built."""
    request, user_id = await _admin_request_as(hass, b"")
    await audited.health.async_start(user_id)
    audited.health_store.add_scan({"findings": [{"ref": "hf_a", **finding}]})
    response = await _view(admin_health.PhoenixAdminHealthFixView, hass).post(request, ref="hf_a")
    assert (response.status, json.loads(response.text)["message_key"]) == (409, f"adminError.{key}")


@pytest.mark.parametrize(("limit", "key"), [(0, "healthFixQueueFull"), (100, "healthFixRefused")])
async def test_a_refused_fix_names_a_full_approval_queue(hass, audited, limit, key):
    request, user_id = await _admin_request_as(hass, b"")
    await audited.health.async_start(user_id)
    audited.health_store.add_scan({"findings": [{"ref": "hf_a"}]})
    with patch.object(audited.health, "async_queue_fix", AsyncMock(return_value=("denied", None))), \
            patch.object(admin_health, "MAX_PENDING_APPROVALS_PER_ACCESS_KEY", limit):
        response = await _view(admin_health.PhoenixAdminHealthFixView, hass).post(request, ref="hf_a")
    assert (response.status, json.loads(response.text)["message_key"]) == (409, f"adminError.{key}")


@pytest.mark.parametrize(("view_cls", "field", "first", "second"), [
    (PhoenixAdminHealthIgnoreView, "mode", "seven_days", "always"),
    (PhoenixAdminHealthVerdictView, "verdict", "expected", "real"),
])
async def test_ignores_and_verdicts_record_the_finding_and_the_changed_choice(hass, audited, view_cls, field, first, second):
    audited.health_store.add_scan({"findings": [
        {"ref": "hf_a", "fingerprint": "fp", "section": "logs", "panel": {"name": "Kitchen sensor"}}]})
    view = _view(view_cls, hass)
    target = {"ref": "hf_a", "section": "logs", "name": "Kitchen sensor"}
    for old, new in ((None, first), (first, second)):
        response = await view.put(make_admin_request(body=json.dumps({field: new}).encode()), ref="hf_a")
        assert response.status == 200, response.text
        assert _row(audited) == {"target": target, "changed": {field: {"from": old, "to": new}}}
    assert (await view.delete(make_admin_request(), ref="hf_a")).status == 200
    assert _row(audited) == {"target": target, "changed": {field: {"from": second, "to": None}}}


async def test_settings_and_exclusions_record_what_changed(hass, audited):
    settings = _view(PhoenixAdminHealthSettingsView, hass)
    days = audited.health_store.settings.to_dict()["battery_high_days"]
    assert days != 7
    await settings.put(make_admin_request(body=b'{"battery_high_days": 7, "sections": {"logs": false}}'))
    assert _row(audited) == {"changed": {"battery_high_days": {"from": days, "to": 7},
                                         "sections": {"logs": {"from": True, "to": False}}}}
    # Sent again unchanged: nothing to record but the row itself.
    await settings.put(make_admin_request(body=b'{"battery_high_days": 7}'))
    assert _row(audited) == {"changed": {}}

    exclusions = _view(PhoenixAdminHealthExclusionsView, hass)
    await exclusions.put(make_admin_request(body=json.dumps({"areas": ["attic", "garage"]}).encode()))
    assert _row(audited) == {"changed": {"areas": {"added": ["attic", "garage"], "removed": []}}}
    await exclusions.put(make_admin_request(body=json.dumps({"areas": ["garage", "shed"], "labels": ["test"]}).encode()))
    assert _row(audited) == {"changed": {"areas": {"added": ["shed"], "removed": ["attic"]},
                                         "labels": {"added": ["test"], "removed": []}}}


async def test_forgetting_places_records_whose_and_how_many(hass, audited):
    audited.health_store.signin_places = {"u1": {"81.2.69.160": "2026-11-20T08:00:00+00:00"}}
    body = json.dumps({"user_id": "u1", "address": "81.2.69.160"}).encode()
    assert (await _view(PhoenixAdminHealthPlacesView, hass).post(make_admin_request(body=body))).status == 200
    assert _row(audited) == {"action": "forget_places", "user_id": "u1", "address": "81.2.69.160", "forgotten": 1}


async def test_a_group_fix_that_waits_is_not_queued_again(hass: HomeAssistant, health):
    """The second request answers with the waiting approval and queues only what is new."""
    from custom_components.phoenix_mcp.approvals import list_approvals
    from custom_components.phoenix_mcp.health.manager import waiting_fix_approvals

    registry, sealed = er.async_get(hass), []
    for name in ("a", "b", "c"):
        entity = registry.async_get_or_create("sensor", "gone_hub", name, suggested_object_id=f"gone_{name}")
        hass.states.async_set(entity.entity_id, "unavailable", {"restored": True})
        sealed.append(Finding("devices", "entity_left_over", "low", "entity", entity.entity_id, name, params={},
                              fix={"kind": "entity_remove", "tool": "delete_entity", "target": entity.entity_id}).seal().to_dict())
    health.health_store.add_scan({"id": "s1", "findings": sealed, "coverage": {}, "prohibited": []})
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await health.health.async_start(user.id)
    refs = [item["ref"] for item in sealed]
    [first] = await health.health.async_queue_group_fix(user.id, refs[:2])
    assert waiting_fix_approvals(health.store, sealed) == dict.fromkeys(refs[:2], first["approval_id"])
    kept, added = await health.health.async_queue_group_fix(user.id, refs)
    assert kept == {"outcome": "pending_approval", "approval_id": first["approval_id"], "count": 2}
    assert added["count"] == 1 and added["approval_id"] != first["approval_id"]
    assert len([item for item in list_approvals(health.store, status="pending") if item.tool_name == "delete_entity"]) == 2
