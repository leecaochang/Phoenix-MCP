"""One Health scan: the sections in order, each under a time budget, then the grant's new reach.

The scan reads as the administrator's grant. Its fixable findings become the grant's write
reach, built against that grant's own key, so a repair reference is always the one the agent
will present. A cancelled scan keeps what finished and carries the rest from the last one.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import timedelta
import json
import logging
from typing import Any, NamedTuple
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from ..edition import HEALTH_FINDING_FIXERS
from ..access_key_store import HealthGrantKey
from ..agent_turn import dispatch_tool_result
from ..audit import generate_request_id
from ..const import HEALTH_CLIENT_IP, RULE_HIDE
from ..helpers import log_fail_open
from ..helpers import log_request
from ..rules_gate import entity_rule
from ..recorder_queries import read_recorder_runs
from ..tool_dispatch import _dispatch_mcp
from ..tools.discovery import _repair_ref
from . import sections
from .control import FIGHT as CONTROL_FIGHT, PROBLEMS as CONTROL_PROBLEMS, control_map
from .context import ScanContext, hidden_now
from .findings import Finding
from .fixes import FIX_KINDS
from .language import scan_language
from .scope import FixBinding, HealthScope
from .security import SEEN_KEY
from .store import section_on
from .update_review import review_updates

_LOGGER = logging.getLogger(__name__)

# Sections that read through tools as the grant, not only through registries and states.
_CALLING_SECTIONS = frozenset({"logs", "references"})
SECTION_ORDER = (
    "integrations", "devices", "silent", "system", "problems", "batteries", "updates",
    "repairs", "statistics", "automations", "references", "templates", "control", "tidy", "radio", "logs", "database",
    "signin", "access", "exposure", "secrets", "phoenix", "apps", "core_changes", "notices", "outside",
)
SECTION_SECONDS = 90
# How far back, and how many, Home Assistant starts the review is told about.
HOME_EVENT_DAYS = 14
HOME_EVENT_STARTS = 40
_PROHIBITED_YIELD_EVERY = 200


async def prohibited_entities(hass: HomeAssistant, data: Any, key: HealthGrantKey) -> frozenset[str]:
    """Entities a guardrail hides, read once per scan."""
    if not data.rules.restricts():
        return frozenset()
    found: set[str] = set()
    for index, entity_id in enumerate(hass.states.async_entity_ids()):
        if entity_rule(hass, entity_id) == RULE_HIDE:
            found.add(entity_id)
        if index % _PROHIBITED_YIELD_EVERY == _PROHIBITED_YIELD_EVERY - 1:
            await asyncio.sleep(0)
    return frozenset(found)


def build_scope(findings: list[dict[str, Any]], prohibited: frozenset[str], key: HealthGrantKey) -> HealthScope:
    """The grant's reach from a scan's open fixable findings, with repair refs under this key."""
    bindings: list[FixBinding] = []
    entities: set[str] = set()
    devices: set[str] = set()
    entries: set[str] = set()
    orphans: set[str] = set()
    for finding in findings:
        fix = finding.get("fix")
        if not isinstance(fix, dict) or finding.get("agent_hidden") or fix.get("kind") not in FIX_KINDS:
            continue
        kind = FIX_KINDS[fix["kind"]]
        target = str(fix.get("target") or "")
        if fix["kind"] == "fix_repair":
            domain, _, issue_id = str(finding.get("object_id") or "").partition(".")
            target = _repair_ref(key, domain, issue_id)
            entries.update(item for item in fix.get("entries") or [] if isinstance(item, str))
        elif fix["kind"] in ("update_install", "firmware_install"):
            target = target.lower()
            entities.add(target)
            if isinstance(fix.get("device"), str):
                devices.add(fix["device"])
        elif fix["kind"] == "reload_integration":
            entries.add(target)
        elif fix["kind"] == "repair_statistic":
            (orphans if fix.get("orphan") else entities).add(target)
        elif fix["kind"] == "edit_scene":
            # A scene edit needs every member writable, the old ones and the missing ones, which
            # are this scene's own content; members hidden by a guardrail stay out, so the edit refuses.
            entities.update(item for item in fix.get("entities") or []
                            if isinstance(item, str) and item not in prohibited)
        elif fix["kind"] in ("device_area", "zwave_routes", "zwave_reinterview", "zwave_remove_failed", "device_remove"):
            devices.add(target)
        elif fix["kind"] in ("entity_device_class", "entity_remove", "entity_icon"):
            entities.add(target)
        elif fix["kind"] in ("unused_helper", "unused_script", "edit_template_helper") and isinstance(fix.get("entity"), str):
            entities.add(fix["entity"])
        # zigbee_map and matter_map write nothing: the scan reads only what the grant reads, after an approval.
        paths = tuple(item for item in fix.get("paths") or fix.get("choices") or [] if isinstance(item, str))
        if fix["kind"] == "repair_statistic":
            # The one operation the finding names: a unit fix never adjusts a sum.
            paths = (fix["operation"],) if isinstance(fix.get("operation"), str) else ()
        if target:
            bindings.append(FixBinding(str(finding.get("ref")), kind.name, kind.tool, target,
                                       title=str(finding.get("name") or ""), paths=paths))
    return HealthScope(prohibited, frozenset(entities), frozenset(devices), frozenset(entries),
                       frozenset(orphans), tuple(bindings))


def _caller(ctx: ScanContext, section: str) -> Callable[[str, dict], Awaitable[dict]]:
    """Read one tool in-process as the grant, audited as the scanner.

    A refused or unreadable answer reads as empty and counts as not checked in ``section``.
    """
    async def call(name: str, arguments: dict) -> dict:
        request_id = generate_request_id()
        response, _method, _resource, _outcome = await _dispatch_mcp(
            "tools/call", request_id, {"name": name, "arguments": arguments}, ctx.key, ctx.hass, ctx.data,
            HEALTH_CLIENT_IP, "", request_id=request_id)
        result = dispatch_tool_result(response)
        body: Any = None
        if not result.get("isError"):
            try:
                body = json.loads(result["content"][0]["text"])
            except (KeyError, IndexError, TypeError, ValueError):
                body = None
        if not isinstance(body, dict):
            ctx.could_not_check(section)
            return {}
        return body

    return call


def _audit_reads(ctx: ScanContext, method: str, request_id: str, coverage: dict[str, dict[str, Any]],
                 findings: int, cancelled: bool = False) -> None:
    """One audit row for the reads a scan or a re-check made directly, outside tool calls.

    Sections that call tools leave a row per call; the rest walk the registries, states and the
    Recorder as the grant, and this row says which sections ran, how many objects each checked
    and how many findings came of it. It names no entity.
    """
    log_request(
        ctx.data, ctx.key, request_id=request_id, method=method,
        resource="health:" + ("scan" if method == "health/scan" else ",".join(sorted(coverage))),
        outcome="allowed", client_ip=HEALTH_CLIENT_IP,
        payload={"sections": {name: {key: value for key, value in cover.items() if key in ("status", "reason", "checked")}
                              for name, cover in coverage.items()},
                 "findings": findings, **({"cancelled": True} if cancelled else {})},
    )


async def _offer_edition_repairs(hass: HomeAssistant, data: Any, findings: list[Finding]) -> None:
    """Let the edition give the findings it can repair a fix; a fixer that fails leaves them manual.

    The step by hand a fix replaces stays beside it, for an edition that cannot run that fix.
    """
    steps = [finding.manual for finding in findings]
    for fixer in HEALTH_FINDING_FIXERS:
        try:
            async with asyncio.timeout(SECTION_SECONDS):
                await fixer(hass, data, findings)
        except Exception:  # the scan stands without the offer
            _LOGGER.exception("Health repair offer %s failed", getattr(fixer, "__name__", fixer))
    for finding, step in zip(findings, steps, strict=True):
        if finding.fix is not None and finding.manual is None and step is not None:
            finding.fix = {**finding.fix, "manual": step}


async def run_scan(hass: HomeAssistant, data: Any, key: HealthGrantKey,
                   progress: dict[str, Any]) -> dict[str, Any]:
    """Run every switched-on section and return the scan record, the scope included."""
    store = data.health_store
    ctx = ScanContext(hass, data, key, store.settings, store.exclusions,
                      await prohibited_entities(hass, data, key), utcnow())
    def runner(name: str) -> Awaitable[list[Finding]]:
        return (getattr(sections, name)(ctx, _caller(ctx, name)) if name in _CALLING_SECTIONS
                else getattr(sections, name)(ctx))

    findings: list[Finding] = []
    cancelled = False
    for name in SECTION_ORDER:
        if not section_on(store.settings, name):
            ctx.cover(name).status = "off"
            progress["sections"][name] = "off"
            continue
        if cancelled:
            ctx.cover(name).status = "cancelled"
            progress["sections"][name] = "cancelled"
            continue
        progress["sections"][name] = "running"
        # What a section saw is kept only with its findings: one that does not finish leaves
        # the sign-in places and users as they were, so its new ones are reported next time.
        seen_before: dict[str, Any] | None = dict(ctx.shared.get(SEEN_KEY, {}))
        try:
            async with asyncio.timeout(SECTION_SECONDS):
                found = await runner(name)
            findings.extend(found)
            progress["sections"][name] = "done"
            seen_before = None
        except TimeoutError:
            ctx.cover(name).status = "timed_out"
            progress["sections"][name] = "timed_out"
        except asyncio.CancelledError:
            ctx.cover(name).status = "cancelled"
            progress["sections"][name] = "cancelled"
            cancelled = True
        except Exception:  # one broken section must not lose the others
            _LOGGER.exception("Health scan section %s failed", name)
            ctx.cover(name).status, ctx.cover(name).reason = "failed", "internal_error"
            progress["sections"][name] = "failed"
        if seen_before is not None:
            ctx.shared[SEEN_KEY] = seen_before
    if not cancelled:
        findings.extend(finding for finding in await sections.prohibited(ctx)
                        if section_on(store.settings, finding.section))
        if progress["sections"].get("updates") == "done":
            try:
                async with asyncio.timeout(SECTION_SECONDS):
                    await review_updates(hass, data, findings, ctx.key)
            except TimeoutError:
                _LOGGER.info("Health update review ran out of time; unscored updates stay unscored")
    await _offer_edition_repairs(hass, data, findings)
    sealed = [finding.seal().to_dict() for finding in findings]
    coverage = {name: ctx.cover(name).to_dict() for name in SECTION_ORDER}
    _audit_reads(ctx, "health/scan", str(progress["id"]), coverage, len(sealed), cancelled)
    return {
        "id": progress["id"],
        "started_at": ctx.now.isoformat(),
        "finished_at": utcnow().isoformat(),
        "started_by": key.created_by,
        "cancelled": cancelled,
        "findings": sealed,
        "coverage": coverage,
        "excluded": ctx.cover("_excluded").excluded,
        "prohibited": sorted(ctx.prohibited),
        # Entities several automations drive, for the model to judge before the scan is stored.
        "control_candidates": ctx.shared.get("control", []),
        # What happened in the home, for the model to tie outages to; dropped once it has judged.
        "home_events": await _home_events(ctx),
        # Sign-in places and users the Security Checkup saw, recorded only when this scan is stored.
        SEEN_KEY: ctx.shared.get(SEEN_KEY, {}),
    }


async def _home_events(ctx: ScanContext) -> dict[str, Any]:
    """Home Assistant's starts (and crashes) over two weeks, automations that restart or reload part
    of the system, and the newest log problems, each with its time."""
    events: dict[str, Any] = {"system_automations": ctx.shared.get("system_automations", []),
                              "log_events": ctx.shared.get("log_events", [])}
    hass = ctx.hass
    if "recorder" in hass.config.components:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.recorder import get_instance

        try:
            runs = await get_instance(hass).async_add_executor_job(
                read_recorder_runs, hass, ctx.now - timedelta(days=HOME_EVENT_DAYS))
        except Exception as exc:  # the review stands without them
            log_fail_open(_LOGGER, "the Health review has no Home Assistant starts because Recorder runs could not be read", exc)
            runs = []
        events["home_assistant_starts"] = [
            {"started": run["start"].isoformat(), **({"previous_run_crashed": True} if index and runs[index - 1]["crashed"] else {})}
            for index, run in enumerate(runs)][-HOME_EVENT_STARTS:]
    return events


class SectionCheck(NamedTuple):
    """A re-check of one section: the refs it still finds, and whether it read everything it covers.

    A ref it no longer finds is gone only when ``complete`` and the section still looks at its object, which
    ``leaves_out`` denies for one excluded or hidden since; otherwise the section could not tell.
    """

    found: frozenset[str]
    complete: bool
    leaves_out: Callable[[dict[str, Any]], bool] = lambda _finding: False


async def check_section(hass: HomeAssistant, data: Any, key: HealthGrantKey, section: str) -> SectionCheck:
    """Re-run one section as the grant. A section switched off, unknown or failing reads as incomplete."""
    store = data.health_store
    if section not in SECTION_ORDER or not section_on(store.settings, section):
        return SectionCheck(frozenset(), False)
    ctx = ScanContext(hass, data, key, store.settings, store.exclusions,
                      await prohibited_entities(hass, data, key), utcnow())
    try:
        if section == "control":
            # The model found these; checking again asks only whether the automations still share the device,
            # and whether the history still shows two of them undoing each other.
            found_refs = frozenset(Finding("control", problem, "medium", "entity", candidate["entity_id"], "").seal().ref
                                   for candidate in await control_map(ctx)
                                   for problem in (*CONTROL_PROBLEMS.values(), *([CONTROL_FIGHT] if "fight" in candidate else [])))
            _audit_reads(ctx, "health/check", generate_request_id(), {section: ctx.cover(section).to_dict()}, len(found_refs))
        else:
            found = await (getattr(sections, section)(ctx, _caller(ctx, section)) if section in _CALLING_SECTIONS
                           else getattr(sections, section)(ctx))
            # What a guardrail hides is judged apart, for the administrator alone.
            found = [*found, *(finding for finding in await sections.prohibited(ctx) if finding.section == section)]
            _audit_reads(ctx, "health/check", generate_request_id(), {section: ctx.cover(section).to_dict()}, len(found))
            found_refs = frozenset(finding.seal().ref for finding in found)
    except Exception:  # a broken section cannot tell what is gone
        _LOGGER.exception("Health re-check of section %s failed", section)
        return SectionCheck(frozenset(), False)
    # Items a section never covers (budget caps, lookups it cannot make) do not count: only a section
    # that ran and a tool read this re-check could not make leave the answer open.
    def leaves_out(finding: dict[str, Any]) -> bool:
        if str(finding.get("problem")).startswith("protected_"):
            return str(finding.get("object_id")) not in ctx.prohibited
        return hidden_now(finding, key, hass) or (
            finding.get("object_kind") == "entity" and ctx.excluded_entity(str(finding.get("object_id"))))

    return SectionCheck(found_refs, ctx.read_everything(section), leaves_out)


def merge_partial(scan: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """Carry the previous scan's results for sections this one did not finish (`not_scanned`)."""
    if previous is None:
        return scan
    unfinished = {name for name, cover in scan["coverage"].items() if cover.get("status") in ("cancelled", "timed_out")}
    if not unfinished:
        return scan
    carried = [{**finding, "not_scanned": True, **_carried_triage(finding, previous)}
               for finding in previous.get("findings", []) if finding.get("section") in unfinished]
    return {**scan, "findings": scan["findings"] + carried}


def _carried_triage(finding: dict[str, Any], previous: dict[str, Any]) -> dict[str, Any]:
    """A carried finding's verdict and reason, marked with the language the reason was written in.

    Its shared cause is left behind: the number points into the previous scan's causes, not this one's.
    """
    triage = finding.get("triage")
    if not isinstance(triage, dict):
        return {}
    kept = {key: value for key, value in triage.items() if key != "cause"}
    # A finding carried before keeps the language its reason was first written in.
    return {"triage": {**kept, "language": triage.get("language") or scan_language(previous)}}


def new_progress(key: HealthGrantKey) -> dict[str, Any]:
    return {"id": uuid.uuid4().hex, "grant_id": key.id, "started_by": key.created_by,
            "started_at": utcnow().isoformat(), "sections": {name: "waiting" for name in SECTION_ORDER}}


