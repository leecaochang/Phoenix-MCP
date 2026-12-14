"""Admin views of the Health checkup: grant, scan, report, re-checks, ignores, settings, exclusions.

Every view needs an HA administrator. Scanning, re-checking and chart data act as the calling
administrator's own grant; the report, ignores and settings are shared by all administrators.
Under the kill switch nothing starts, extends, checks or fixes, and no update notes are read (503).
"""

from __future__ import annotations

import asyncio
import copy
from collections.abc import Mapping
from datetime import timedelta
import logging
from typing import Any

from aiohttp import web
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.util.dt import utcnow

from ..locales import canonical_language
from ..repair_text import async_panel_repair_text, valid_language
from ..approvals import STATUS_PENDING, list_approvals
from ..const import DOMAIN, MAX_PENDING_APPROVALS_PER_ACCESS_KEY
from ..data import PhoenixData
from ..health.battery import estimate_battery
from ..health.control import judge_control
from ..health.fixes import FIX_KINDS
from ..health.geo import locate
from ..health.manager import HealthGrantError, HealthManager, waiting_fix_approvals
from ..health.model import HealthModelError, chat_accounts, first_review_seconds, health_model, serves_one_at_a_time
from ..health.language import drop_other_language, scan_language
from ..health.report import build_report
from ..health.sections import _statistic_points
from ..health.series import finding_series
from ..health.store import IGNORE_MODES, HealthSettings
from ..health.summary import summarize
from ..tools.service import update_reviews
from ..health.translate import translate_scan, written_texts
from ..health.triage import OVERRIDE_VERDICTS, triage
from ..view_base import PhoenixView, _err
from .audit_payload import action as action_row, changes
from .common import _audit_admin, _ok, _read_body, require_admin

_LOGGER = logging.getLogger(__name__)

_SERIES_DAYS = 90
# Where a scan's review stands, in percent, once the findings' review and then the control review end.
REVIEW_TRIAGE = 70
REVIEW_CONTROL = 80


def _manager(view: PhoenixView, rid: str) -> tuple[PhoenixData, HealthManager] | web.Response:
    data: PhoenixData = view.hass.data[DOMAIN]
    if data.health is None:
        return _err("service_unavailable", "Health checkup is not available.", 503, rid, key="healthUnavailable")
    if not data.store.get_settings().health_enabled:
        return _err("conflict", "Health Checkup is disabled in Settings.", 409, rid, key="healthDisabled")
    return data, data.health


def _grant_body(manager: HealthManager, user_id: str) -> dict[str, Any]:
    key = manager.grant_for(user_id)
    # The id lets this administrator's Agent Chat speak as the grant; no one else's chat may use it.
    return {"active": key is not None, "id": key.id if key is not None else None,
            "expires_at": key.expires_at.isoformat() if key is not None and key.expires_at else None,
            "scan": manager.scan_progress if manager.scan_running() else None}


def _service_disabled(rid: str) -> web.Response:
    return _err("service_unavailable", "Phoenix MCP is disabled (kill switch).", 503, rid, key="serviceDisabled")


def _kill_switch_refusal(data: PhoenixData, rid: str) -> web.Response | None:
    """503 while the kill switch is on, for what would start Health work or go outside the home.

    Reading the report, ignores, verdicts, exclusions, settings, clearing results, forgetting
    sign-in places, cancelling a scan and ending access stay open, so an administrator can still
    look and clean up.
    """
    return _service_disabled(rid) if data.store.get_settings().kill_switch else None


def _refused(error: HealthGrantError, rid: str) -> web.Response:
    if error.key == "serviceDisabled":
        return _service_disabled(rid)
    if error.key == "healthDisabled":
        return _err("conflict", "Health Checkup is disabled in Settings.", 409, rid, key="healthDisabled")
    if error.key == "healthAdminOnly":
        return _err("forbidden", "Only an administrator can start a Health checkup.", 403, rid, key="healthAdminOnly")
    if error.key == "healthChoiceInvalid":
        return _err("invalid_request", str(error), 400, rid, key="healthChoiceInvalid")
    return _err("conflict", "Start Health access first.", 409, rid, key="healthNoGrant")


class PhoenixAdminHealthGrantView(PhoenixView):
    """GET, POST (consent) and PATCH (extend or end) the calling administrator's Health access."""

    url = "/api/phoenix-mcp/admin/health/grant"
    name = "api:phoenix-mcp:admin:health:grant"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        return _ok(_grant_body(found[1], request[KEY_HASS_USER].id), request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        user_id = request[KEY_HASS_USER].id
        try:
            await found[1].async_start(user_id)
        except HealthGrantError as error:
            return _refused(error, rid)
        _audit_admin(self.hass, request, rid, "health/grant", action_row("start_access"))
        return _ok(_grant_body(found[1], user_id), request_id=rid)

    @require_admin
    async def patch(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        user_id = request[KEY_HASS_USER].id
        action = body.get("action")
        try:
            if action == "extend":
                await found[1].async_extend(user_id)
            elif action == "end":
                await found[1].async_end(user_id)
            else:
                return _err("invalid_request", "action must be extend or end.", 400, rid, key="healthActionInvalid")
        except HealthGrantError as error:
            return _refused(error, rid)
        _audit_admin(self.hass, request, rid, f"health/grant/{action}", action_row(f"{action}_access"))
        return _ok(_grant_body(found[1], user_id), request_id=rid)


class PhoenixAdminHealthScanView(PhoenixView):
    """GET progress, POST start (as the caller's grant), DELETE cancel the one running scan."""

    url = "/api/phoenix-mcp/admin/health/scan"
    name = "api:phoenix-mcp:admin:health:scan"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        return _ok({"running": found[1].scan_running(), "progress": found[1].scan_progress}, request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        data, manager = found
        # Before the no-model refusal below, which keeps a failure and ends access.
        if (refusal := _kill_switch_refusal(data, rid)) is not None:
            return refusal
        user_id = request[KEY_HASS_USER].id
        # Agent Chat's account and model, used when the Health Settings choice is gone.
        chat_instance = str(body.get("instance_id") or "")
        chat_model = body.get("model") if isinstance(body.get("model"), str) else None
        # The review models write in the language of the panel that started the scan.
        language = canonical_language(valid_language(body.get("language")) or "en")
        hass = self.hass

        async def chosen() -> tuple[Any, str, str | None]:
            """The grant and the model for the next review call, read again before each one."""
            key = manager.grant_for(user_id)
            if key is None:
                raise HealthModelError("access_ended")
            found_model = await health_model(hass, data, chat_instance, chat_model)
            if found_model is None:
                raise HealthModelError("no_model")
            return key, *found_model

        async def judge(scan: dict[str, Any]) -> None:
            # How far the review is, in percent, for the panel: the findings' review is most of the
            # wait, then the control review, then the summary.
            progress = manager.scan_progress
            ended = 0

            def review(percent: int) -> None:
                if progress is not None:
                    progress["review"] = percent

            def call_ended(calls: int) -> None:
                nonlocal ended
                ended += 1
                review(min(REVIEW_TRIAGE, REVIEW_TRIAGE * ended // max(calls, 1)))

            review(0)
            scan["language"] = language
            drop_other_language(scan)
            key, instance_id, model = await chosen()
            if progress is not None:
                # How long this account and model took last time, so the panel paces its estimate by it.
                progress["review_model"] = f"{instance_id}|{model or ''}"
                kept = data.health_store.review_seconds.get(progress["review_model"])
                progress["review_expected"] = kept or await first_review_seconds(hass, instance_id)

            async def control() -> dict[str, Any]:
                # Alongside the findings review, which it does not need: on its own view of the scan, so
                # its findings join only once that review has read the scan's findings.
                view = {**scan, "findings": []}
                try:
                    await judge_control(hass, data, key, instance_id, model, view)
                except HealthModelError:
                    raise
                except Exception:  # the rules' report stands without the control review
                    _LOGGER.warning("Health control review failed", exc_info=True)
                return view

            if await serves_one_at_a_time(hass, instance_id):
                # A local server answers one request at a time, so the control review waits its turn.
                await triage(hass, data, key, instance_id, model, scan, call_ended)
                review(REVIEW_TRIAGE)
                view = await control()
            else:
                controlled = asyncio.ensure_future(control())
                try:
                    await triage(hass, data, key, instance_id, model, scan, call_ended)
                except BaseException:
                    controlled.cancel()
                    raise
                review(REVIEW_TRIAGE)
                view = await controlled
            scan.pop("control_candidates", None)
            scan.setdefault("findings", []).extend(view["findings"])
            if "control_review" in view:
                scan["control_review"] = view["control_review"]
            review(REVIEW_CONTROL)
            key, instance_id, model = await chosen()
            scan["summary"] = await summarize(hass, data, key, instance_id, model, scan)
            review(100)

        if (manager.enabled and not manager.scan_running() and manager.grant_for(user_id) is not None
                and await health_model(hass, data, chat_instance, chat_model) is None):
            # Never a scan without a model to review it: say why, and end the access it would have used.
            await manager.async_refuse_scan(user_id, "no_model")
            return _err("conflict", "No AI model is available for the Health checkup.", 409, rid, key="healthNoModel")
        try:
            progress = await manager.async_scan(user_id, judge=judge)
        except HealthGrantError as error:
            return _refused(error, rid)
        _audit_admin(self.hass, request, rid, "health/scan", action_row(
            "start_scan", provider=chat_instance or None, model=chat_model))
        return _ok({"running": True, "progress": progress}, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        manager = found[1]
        # The scan's starter only while it runs: the last scan's progress stays after it ends.
        owner = (manager.scan_progress or {}).get("started_by") if manager.scan_running() else None
        cancelled = manager.cancel_scan()
        # Cancelling a running scan also ends Health access: the scan's own grant and the caller's.
        # With no scan to cancel, nobody's access ends.
        if cancelled:
            for user_id in dict.fromkeys(item for item in (owner, request[KEY_HASS_USER].id) if isinstance(item, str)):
                await manager.async_end(user_id)
            _audit_admin(self.hass, request, rid, "health/scan/cancel", action_row("cancel_scan", started_by=owner))
        return _ok({"cancelled": cancelled}, request_id=rid)


class PhoenixAdminHealthReportView(PhoenixView):
    """GET the shared report, readable without a grant and while Health is turned off; DELETE clears
    every scan result for all administrators (ignored findings and settings stay)."""

    url = "/api/phoenix-mcp/admin/health/report"
    name = "api:phoenix-mcp:admin:health:report"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        report = build_report(data.health_store, utcnow())
        # Without a chat provider account no scan can be reviewed, so none can start.
        report["providers"] = await chat_accounts(self.hass)
        # Repair and setup-failure text as Home Assistant shows it, whole and in the reader's language;
        # the stored findings that agents and the review model read keep their scrubbed copy.
        language = valid_language(request.query.get("language")) or "en"
        for key in ("findings", "resolved"):
            if isinstance(report.get(key), list):
                report[key] = await async_panel_repair_text(self.hass, report[key], language)
        # Which findings' fixes wait for a decision, whichever browser queued them.
        if isinstance(report.get("findings"), list):
            waiting = waiting_fix_approvals(data.store, report["findings"])
            for finding in report["findings"]:
                if (approval_id := waiting.get(str(finding.get("ref")))) is not None:
                    finding["queued_approval"] = approval_id
        # The model text in the reader's language, when someone had it translated.
        scan = data.health_store.last_scan or {}
        report["translation"] = (scan.get("translations") or {}).get(canonical_language(language))
        return _ok(report, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        _data, manager = found
        if not await manager.async_clear_results():
            return _err("conflict", "Wait for the scan to finish first.", 409, rid, key="healthScanRunning")
        _audit_admin(self.hass, request, rid, "health/clear", action_row("clear_results"))
        return _ok({"cleared": True}, request_id=rid)


def _finding_target(finding: dict[str, Any] | None, ref: str | None = None) -> dict[str, Any]:
    """The finding an audit row is about: its ref, section and the name the panel shows."""
    finding = finding or {}
    return {"ref": finding.get("ref", ref), "section": finding.get("section"),
            "name": (finding.get("panel") or {}).get("name") or finding.get("name")}


def _finding(data: PhoenixData, ref: str) -> dict[str, Any] | None:
    return next((item for item in (data.health_store.last_scan or {}).get("findings", [])
                 if item.get("ref") == ref), None)


async def _rescope_grants(data: PhoenixData) -> None:
    """Make every live grant's reach follow the report after an ignore changed; none without Health."""
    if data.health is not None:
        await data.health.async_rescope()


class PhoenixAdminHealthCheckView(PhoenixView):
    """POST a re-check of one finding, as the caller's grant."""

    url = "/api/phoenix-mcp/admin/health/findings/{ref}/check"
    name = "api:phoenix-mcp:admin:health:check"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        if (refusal := _kill_switch_refusal(found[0], rid)) is not None:
            return refusal
        if found[1].grant_for(request[KEY_HASS_USER].id) is None:
            return _err("conflict", "Start Health access first.", 409, rid, key="healthNoGrant")
        if _finding(found[0], ref) is None:
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        status = await found[1].async_check(ref, request[KEY_HASS_USER].id)
        return _ok({"ref": ref, "status": status}, request_id=rid)


def _no_direct_fix(finding: dict[str, Any] | None, rid: str) -> web.Response:
    """Why Phoenix queued nothing itself: the finding is hidden, has no such fix, or no longer matches the home."""
    finding = finding or {}
    if finding.get("agent_hidden"):
        return _err("conflict", "A guardrail hides this finding's device or entity, so Phoenix can't fix it.", 409, rid,
                    key="healthFixHidden")
    fix = finding.get("fix") or {}
    kind = FIX_KINDS.get(str(fix.get("kind")))
    if kind is None or not fix.get("target") or (kind.direct is None and not kind.built):
        return _err("conflict", "Phoenix can't queue a fix for this finding without the Health agent.", 409, rid,
                    key="healthFixNeedsAgent")
    return _err("conflict", "Phoenix couldn't prepare this fix. The problem might have changed since the scan.", 409, rid,
                key="healthFixChanged")


def _fix_refused(data: PhoenixData, manager: HealthManager, user_id: str, rid: str) -> web.Response:
    """The answer for a fix the dispatch refused, naming a full approval queue when that is in the way."""
    key = manager.grant_for(user_id)
    if key is not None and len(list_approvals(data.store, status=STATUS_PENDING, access_key_id=key.id)
                               ) >= MAX_PENDING_APPROVALS_PER_ACCESS_KEY:
        return _err("conflict", "Too many requests from your Health access are waiting in Approvals, "
                    "so Phoenix didn't queue this fix.", 409, rid, key="healthFixQueueFull",
                    params={"max": MAX_PENDING_APPROVALS_PER_ACCESS_KEY})
    return _err("conflict", "Phoenix didn't queue this fix, so nothing was changed. A guardrail or the finding's "
                "current state might be the cause.", 409, rid, key="healthFixRefused")


class PhoenixAdminHealthFixView(PhoenixView):
    """POST: queue a finding's fix that has nothing to choose (mapping the Zigbee mesh) for approval, or one whose
    replacement the administrator picks from the finding's choices (``choice`` in the body)."""

    url = "/api/phoenix-mcp/admin/health/findings/{ref}/fix"
    name = "api:phoenix-mcp:admin:health:fix"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        if _finding(found[0], ref) is None:
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        choice = body.get("choice")
        if choice is not None and not isinstance(choice, str):
            return _err("invalid_request", "choice must be one of the finding's choices.", 400, rid,
                        key="healthChoiceInvalid")
        try:
            queued = await found[1].async_queue_fix(request[KEY_HASS_USER].id, ref, choice)
        except HealthGrantError as error:
            return _refused(error, rid)
        if queued is None:
            return _no_direct_fix(_finding(found[0], ref), rid)
        outcome, approval_id = queued
        # Refused on the way (a guardrail, the fix's own check): said, so the button does not seem to do nothing.
        if outcome not in ("pending_approval", "allowed"):
            return _fix_refused(*found, request[KEY_HASS_USER].id, rid)
        return _ok({"ref": ref, "outcome": outcome, "approval_id": approval_id}, request_id=rid)


class PhoenixAdminHealthRestartView(PhoenixView):
    """POST: queue the restart an approved fix left pending (a reinstalled integration), for approval."""

    url = "/api/phoenix-mcp/admin/health/restart"
    name = "api:phoenix-mcp:admin:health:restart"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        try:
            queued = await found[1].async_queue_restart(request[KEY_HASS_USER].id)
        except HealthGrantError as error:
            return _refused(error, rid)
        if queued is None:
            return _err("conflict", "No fix is waiting for a restart.", 409, rid, key="healthNoRestartPending")
        outcome, approval_id = queued
        if outcome not in ("pending_approval", "allowed"):
            return _fix_refused(*found, request[KEY_HASS_USER].id, rid)
        return _ok({"outcome": outcome, "approval_id": approval_id}, request_id=rid)


class PhoenixAdminHealthGroupFixView(PhoenixView):
    """POST {refs}: queue one group of findings' shared fix (removing left-over entities) for approval."""

    url = "/api/phoenix-mcp/admin/health/fixes"
    name = "api:phoenix-mcp:admin:health:fixes"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        refs = body.get("refs") if isinstance(body, dict) else None
        if not isinstance(refs, list) or not refs or not all(isinstance(ref, str) for ref in refs):
            return _err("invalid_request", "refs must be a list of finding refs.", 400, rid, key="healthRefsInvalid")
        # A ref the current report no longer holds would silently shrink the group the panel showed.
        if any(_finding(found[0], ref) is None for ref in refs):
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        try:
            queued = await found[1].async_queue_group_fix(request[KEY_HASS_USER].id, refs)
        except HealthGrantError as error:
            return _refused(error, rid)
        if queued is None:
            return _err("conflict", "These findings have no shared fix.", 409, rid, key="healthGroupNoFix")
        return _ok({"queued": queued}, request_id=rid)


class PhoenixAdminHealthSeriesView(PhoenixView):
    """GET the history behind a finding, for the panel's chart: a battery's daily levels and projection,
    a sensor's readings, a device's offline spells, or an entity's state rows per hour."""

    url = "/api/phoenix-mcp/admin/health/findings/{ref}/series"
    name = "api:phoenix-mcp:admin:health:series"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        finding = _finding(data, ref)
        if finding is None:
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        hass = self.hass
        if (other := await finding_series(hass, finding, utcnow())) is not None:
            return _ok({"ref": ref, "projection": [], **other}, request_id=rid)
        if finding.get("section") != "batteries" or "recorder" not in hass.config.components:
            return _ok({"ref": ref, "points": [], "projection": []}, request_id=rid)
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.recorder import get_instance
        from homeassistant.components.recorder import statistics as recorder_stats

        entity_id = str(finding.get("object_id"))
        now = utcnow()

        def read() -> list[dict[str, Any]]:
            rows = recorder_stats.statistics_during_period(
                self.hass, now - timedelta(days=_SERIES_DAYS), now, {entity_id}, "day", None, {"mean", "min", "max"})
            return [dict(row) for row in rows.get(entity_id, [])]

        points = _statistic_points(await get_instance(self.hass).async_add_executor_job(read))
        settings = data.health_store.settings
        estimate = estimate_battery(points, now=now, empty_level=float(settings.battery_empty_level))
        return _ok({
            "ref": ref, "kind": "battery", "empty_level": settings.battery_empty_level,
            "points": [{"t": point.start.isoformat(), "mean": point.mean, "min": point.min, "max": point.max}
                       for point in points],
            "projection": [{"t": when.isoformat(), "level": level} for when, level in estimate.projection],
            "replacements": [item.isoformat() for item in estimate.replacements],
            "days_to_empty": estimate.days_to_empty, "status": estimate.status, "reason": estimate.reason,
        }, request_id=rid)


class PhoenixAdminHealthIgnoreView(PhoenixView):
    """PUT (with a mode) or DELETE one shared ignore."""

    url = "/api/phoenix-mcp/admin/health/ignores/{ref}"
    name = "api:phoenix-mcp:admin:health:ignore"
    requires_auth = True

    @require_admin
    async def put(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        mode = body.get("mode")
        if mode not in IGNORE_MODES:
            return _err("invalid_request", "Unknown ignore mode.", 400, rid, key="healthIgnoreModeInvalid")
        store = data.health_store
        finding = next((item for item in (store.last_scan or {}).get("findings", []) if item.get("ref") == ref), None)
        if finding is None:
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        now = utcnow()
        async with store.lock:
            prior = store.ignores.get(ref)
            store.ignores[ref] = {
                "ref": ref, "mode": mode, "fingerprint": finding.get("fingerprint"),
                "by": request[KEY_HASS_USER].id, "at": now.isoformat(),
                "until": (now + timedelta(days=7)).isoformat() if mode == "seven_days" else None,
            }
            await store.async_save()
        # The finding binds no fix while ignored; every live grant's reach follows at once.
        await _rescope_grants(data)
        _audit_admin(self.hass, request, rid, "health/ignore", changes(
            {"mode": (prior or {}).get("mode")}, {"mode": mode}, target=_finding_target(finding)))
        return _ok({"ref": ref, "mode": mode}, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        store = data.health_store
        async with store.lock:
            prior = store.ignores.pop(ref, None)
            removed = prior is not None
            if removed:
                await store.async_save()
        if removed:
            await _rescope_grants(data)
            _audit_admin(self.hass, request, rid, "health/ignore/remove", changes(
                {"mode": (prior or {}).get("mode")}, {"mode": None}, target=_finding_target(_finding(data, ref), ref)))
        return _ok({"ref": ref, "removed": removed}, request_id=rid)


class PhoenixAdminHealthVerdictView(PhoenixView):
    """PUT an administrator's verdict over the model's (expected or real), or DELETE it."""

    url = "/api/phoenix-mcp/admin/health/verdicts/{ref}"
    name = "api:phoenix-mcp:admin:health:verdict"
    requires_auth = True

    @require_admin
    async def put(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        verdict = body.get("verdict")
        if verdict not in OVERRIDE_VERDICTS:
            return _err("invalid_request", "Unknown verdict.", 400, rid, key="healthVerdictInvalid")
        store = data.health_store
        finding = next((item for item in (store.last_scan or {}).get("findings", []) if item.get("ref") == ref), None)
        if finding is None or finding.get("agent_hidden"):
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        async with store.lock:
            prior = store.verdicts.get(ref)
            store.verdicts[ref] = {"ref": ref, "verdict": verdict, "by": request[KEY_HASS_USER].id,
                                   "at": utcnow().isoformat()}
            await store.async_save()
        _audit_admin(self.hass, request, rid, "health/verdict", changes(
            {"verdict": (prior or {}).get("verdict")}, {"verdict": verdict}, target=_finding_target(finding)))
        return _ok({"ref": ref, "verdict": verdict}, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        store = data.health_store
        async with store.lock:
            prior = store.verdicts.pop(ref, None)
            removed = prior is not None
            if removed:
                await store.async_save()
        if removed:
            _audit_admin(self.hass, request, rid, "health/verdict/remove", changes(
                {"verdict": (prior or {}).get("verdict")}, {"verdict": None}, target=_finding_target(_finding(data, ref), ref)))
        return _ok({"ref": ref, "removed": removed}, request_id=rid)


class PhoenixAdminHealthSettingsView(PhoenixView):
    """GET and PUT the shared Health thresholds and section switches."""

    url = "/api/phoenix-mcp/admin/health/settings"
    name = "api:phoenix-mcp:admin:health:settings"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        return _ok(self.hass.data[DOMAIN].health_store.settings.to_dict(), request_id=rid)

    @require_admin
    async def put(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        store = self.hass.data[DOMAIN].health_store
        async with store.lock:
            current = store.settings.to_dict()
            merged = {**current, **body}
            # A partial section map changes only the sections it names; the rest keep their switch.
            if isinstance(body.get("sections"), Mapping) and isinstance(current.get("sections"), Mapping):
                merged["sections"] = {**current["sections"], **body["sections"]}
            store.settings = HealthSettings.from_dict(merged)
            await store.async_save()
        _audit_admin(self.hass, request, rid, "health/settings", changes(current, store.settings.to_dict()))
        return _ok(store.settings.to_dict(), request_id=rid)


class PhoenixAdminHealthExclusionsView(PhoenixView):
    """GET and PUT the exclusion rules by area, label, integration, device and entity."""

    url = "/api/phoenix-mcp/admin/health/exclusions"
    name = "api:phoenix-mcp:admin:health:exclusions"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        return _ok(self.hass.data[DOMAIN].health_store.exclusions, request_id=rid)

    @require_admin
    async def put(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        store = self.hass.data[DOMAIN].health_store
        async with store.lock:
            before = copy.deepcopy(store.exclusions)
            store.set_exclusions(body)
            await store.async_save()
        _audit_admin(self.hass, request, rid, "health/exclusions", changes(before, store.exclusions))
        return _ok(store.exclusions, request_id=rid)


class PhoenixAdminHealthPlacesView(PhoenixView):
    """GET the usual sign-in places remembered per user; POST {user_id?, address?} to forget some.

    Only Phoenix's own record changes, so an administrator forgets without an approval, under
    the kill switch too. Locations come from the kept databases; ``geo`` downloads none then.
    """

    url = "/api/phoenix-mcp/admin/health/places"
    name = "api:phoenix-mcp:admin:health:places"
    requires_auth = True

    async def _body(self, store: Any) -> dict[str, Any]:
        # Where each address is, read at home from DB-IP's databases, only while the outside lookups
        # and the Security Checkup are on (they keep the databases current); an address never leaves
        # the home.
        found: dict[str, dict[str, Any]] = {}
        if store.settings.sections.get("outside") is True and store.settings.security_enabled:
            addresses = sorted({address for places in store.signin_places.values() for address in places})
            found = await locate(self.hass, store, utcnow(), addresses) or {}
        users = []
        for user_id, places in sorted(store.signin_places.items()):
            if not places:
                continue
            user = await self.hass.auth.async_get_user(user_id)
            users.append({"user_id": user_id, "name": (user.name if user is not None else None) or "?",
                          "places": [{"address": address, "seen": seen,
                                      **({"location": found[address]} if address in found else {})}
                                     for address, seen in sorted(places.items())]})
        return {"users": users, "learned": store.signin_learned}

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        return _ok(await self._body(found[0].health_store), request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        user_id, address = (body or {}).get("user_id"), (body or {}).get("address")
        if (user_id is not None and not isinstance(user_id, str)) or (address is not None and (
                not isinstance(address, str) or user_id is None)):
            return _err("invalid_request", "Name a user, or a user and one of their addresses.", 400, rid,
                        key="healthPlacesInvalid")
        store = found[0].health_store
        async with store.lock:
            forgotten = store.forget_places(user_id, address)
            await store.async_save()
        _audit_admin(self.hass, request, rid, "health/places", action_row(
            "forget_places", user_id=user_id, address=address, forgotten=forgotten))
        return _ok({**await self._body(store), "forgotten": forgotten}, request_id=rid)


class PhoenixAdminHealthNotesView(PhoenixView):
    """GET what a pending update's finding shows before it installs: its release notes, release link
    and the integration's own steps, read live as Home Assistant's update dialog reads them.

    For the administrator's panel only. The notes are outside text, so they never enter the stored
    finding that agents read; the update review reads them on its own, scrubbed and capped. The
    kill switch refuses it, because an integration may fetch the notes from the internet.
    """

    url = "/api/phoenix-mcp/admin/health/findings/{ref}/notes"
    name = "api:phoenix-mcp:admin:health:notes"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request, ref: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        if (refusal := _kill_switch_refusal(data, rid)) is not None:
            return refusal
        finding = _finding(data, ref)
        if finding is None:
            return _err("not_found", "No such finding.", 404, rid, key="healthFindingNotFound")
        rows = await update_reviews(self.hass, [str(finding.get("object_id"))]) \
            if finding.get("section") == "updates" else []
        return _ok({"ref": ref, **(rows[0] if rows else {})}, request_id=rid)


class PhoenixAdminHealthTranslateView(PhoenixView):
    """POST {language}: translate the last scan's model-written text into one panel language, once.

    Needs the administrator's Health access, as every model call does. A language already translated,
    or the one the scan was written in, answers at once without a call.
    """

    url = "/api/phoenix-mcp/admin/health/translate"
    name = "api:phoenix-mcp:admin:health:translate"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        found = _manager(self, rid)
        if isinstance(found, web.Response):
            return found
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        data, manager = found
        if (refusal := _kill_switch_refusal(data, rid)) is not None:
            return refusal
        user_id = request[KEY_HASS_USER].id
        key = manager.grant_for(user_id)
        if key is None:
            return _err("conflict", "Start Health access first.", 409, rid, key="healthNoGrant")
        if manager.scan_running():
            return _err("conflict", "Wait for the scan to finish first.", 409, rid, key="healthScanRunning")
        scan = data.health_store.last_scan
        if scan is None:
            return _err("not_found", "There is no scan to translate.", 404, rid, key="healthNothingToTranslate")
        language = canonical_language(valid_language(body.get("language")) or "en")
        kept = (scan.get("translations") or {}).get(language)
        if language == scan_language(scan) or kept is not None:
            return _ok({"language": language, "translation": kept}, request_id=rid)
        if not written_texts(scan):
            return _err("conflict", "The last scan has no text to translate.", 409, rid, key="healthNoTextToTranslate")
        chat_model = body.get("model") if isinstance(body.get("model"), str) else None
        found_model = await health_model(self.hass, data, str(body.get("instance_id") or ""), chat_model)
        if found_model is None:
            return _err("conflict", "No AI model is available for the Health checkup.", 409, rid, key="healthNoModel")
        try:
            result = await translate_scan(self.hass, data, key, *found_model, scan, language)
        except HealthModelError as error:
            _LOGGER.info("Health translation failed: %s %s", error.reason, error.detail)
            return _err("service_unavailable", "The AI model did not finish the translation.", 503, rid,
                        key="healthTranslateFailed")
        if result is None:
            return _err("conflict", "No AI model is available for the Health checkup.", 409, rid, key="healthNoModel")
        async with data.health_store.lock:
            # A scan that started meanwhile replaced this one; its text is not what was translated.
            if data.health_store.last_scan is scan:
                scan.setdefault("translations", {})[language] = result
                await data.health_store.async_save()
        _audit_admin(self.hass, request, rid, "health/translate", action_row(
            "translate", language=language, provider=found_model[0], model=found_model[1]))
        return _ok({"language": language, "translation": result}, request_id=rid)


HEALTH_VIEWS = [
    PhoenixAdminHealthGrantView, PhoenixAdminHealthScanView, PhoenixAdminHealthReportView,
    PhoenixAdminHealthCheckView, PhoenixAdminHealthFixView, PhoenixAdminHealthGroupFixView, PhoenixAdminHealthRestartView,
    PhoenixAdminHealthSeriesView, PhoenixAdminHealthIgnoreView, PhoenixAdminHealthVerdictView,
    PhoenixAdminHealthSettingsView, PhoenixAdminHealthExclusionsView, PhoenixAdminHealthPlacesView,
    PhoenixAdminHealthNotesView, PhoenixAdminHealthTranslateView,
]
