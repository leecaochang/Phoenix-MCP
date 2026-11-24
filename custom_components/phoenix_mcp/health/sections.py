"""The scan's sections: each reads the home once and returns ranked findings.

Sections run in a fixed order because two of them feed later ones: failed integrations and
offline hubs absorb the devices behind them, so one cause is one finding. Every threshold
comes from the shared Health settings; ``unknown`` and ``unavailable`` readings are "can't
tell", never proof of a fault, except where unavailability itself is the finding.
"""

from __future__ import annotations

import asyncio
import difflib
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import json
import math
import os
from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import issue_registry as ir
from homeassistant.util import dt as dt_util

from ..const import DOMAIN
from ..policy_engine import device_config_entry_ids
from ..recorder_queries import (
    count_state_rows, oldest_stored_state, read_all_statistic_issues, read_statistic_metadata,
)
from ..time_text import parse_datetime
from ..tools.authoring import _read_config_entry, _restore_saved_traces, _scene_physical_members, _trace_overview
from ..tools.backup import _backup_to_summary
from ..tools.discovery import _repair_ref, _safe_repair_text
from ..tools.statistics_repair import CLEARABLE_ISSUES, RELABEL_ISSUE
from ..ws_dispatch import WsDispatchError, async_ws_command
from .battery import BatteryPoint, estimate_battery
from .context import ScanContext
from .control import control_map
from .findings import Finding
from . import outside as outside_lookups
from ..repair_text import async_issue_strings, issue_text
from . import apps as app_checks, core_changes as core_change_checks, security
from .mesh import mesh as find_mesh_problems
from .unused import unused as find_unused
from .plausible import impossible_reading, stuck_reading
from .tidy import tidy as find_tidy_ups
from .silence import drop_outs, reporting_rhythm, silence

# Entities whose being unavailable says nothing about a device: never-pressed buttons, events,
# scenes, presence trackers and the like.
_EXPECTED_OFFLINE_DOMAINS = frozenset({
    "button", "event", "scene", "device_tracker", "person", "input_button", "zone", "update",
})
# Integrations whose entities follow a phone or person, not a device on the network.
_EXPECTED_OFFLINE_PLATFORMS = frozenset({"mobile_app", "ping"})
_FAILED_ENTRY_STATES = {
    ConfigEntryState.SETUP_ERROR: "setup_error",
    ConfigEntryState.SETUP_RETRY: "setup_retry",
    ConfigEntryState.MIGRATION_ERROR: "migration_error",
    ConfigEntryState.FAILED_UNLOAD: "failed_unload",
}
_STATISTICS_REPAIR_ISSUES = frozenset({"state_class_removed", "units_changed", "mean_type_changed"})
_HISTORY_DAYS = 14
# The newest log problems a reviewer is told about, with their times.
_LOG_EVENTS = 15
# Remote backup locations (a NAS, the cloud) answer over the network; a slow one must not hold the scan.
_BACKUP_LIST_SECONDS = 15
_SILENCE_BUDGET = 300
_BATTERY_DAYS = 90
_NOISE_PER_DAY = 1000
_DAY = timedelta(days=1)


def _hours(delta: timedelta) -> int:
    return max(0, int(delta.total_seconds() // 3600))


def _float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _device_has_battery(ctx: ScanContext, device_id: str) -> bool:
    return any(entry.device_class == "battery" or entry.original_device_class == "battery"
               for entry in ctx.entities.entities.get_entries_for_device_id(device_id, include_disabled_entities=True))


def _device_battery_level(ctx: ScanContext, device_id: str) -> float | None:
    for entry in ctx.entities.entities.get_entries_for_device_id(device_id):
        if entry.domain == "sensor" and (entry.device_class or entry.original_device_class) == "battery":
            state = ctx.hass.states.get(entry.entity_id)
            if state is not None and (level := _float(state.state)) is not None:
                return level
    return None


# Failed integrations -----------------------------------------------------------------------

async def integrations(ctx: ScanContext) -> list[Finding]:
    """Config entries that failed to start, sorted into sign-in problem, glitch and broken."""
    findings: list[Finding] = []
    failed: dict[str, Finding] = {}
    store = ctx.data.health_store
    for entry in ctx.hass.config_entries.async_entries():
        if entry.domain == DOMAIN or entry.disabled_by is not None:
            continue
        if ctx.excluded_integration(entry.domain):
            ctx.cover("integrations").excluded += 1
            continue
        ctx.cover("integrations").checked += 1
        state = _FAILED_ENTRY_STATES.get(entry.state)
        if state is None:
            continue
        seen_key = f"entry|{entry.entry_id}|{state}"
        first = parse_datetime(store.first_seen.setdefault(seen_key, ctx.now.isoformat())) or ctx.now
        age = ctx.now - first
        reauth = any(flow.get("context", {}).get("source") == "reauth"
                     and flow.get("context", {}).get("entry_id") == entry.entry_id
                     for flow in ctx.hass.config_entries.flow.async_progress_by_handler(entry.domain))
        grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
        if reauth:
            kind, severity = "sign_in", "high"
        elif state == "setup_retry" and age < grace:
            kind, severity = "glitch", "low"
        else:
            kind = "broken"
            severity = "high" if state != "setup_retry" or age > _DAY else "medium"
        finding = Finding(
            "integrations", f"integration_{kind}", severity, "entry", entry.entry_id,
            entry.title or entry.domain, params={"state": state, "domain": entry.domain, "hours": _hours(age)},
            since=first.isoformat(),
            evidence={"reason": _safe_repair_text(entry.reason, ctx.key, ctx.hass) if entry.reason else None},
        )
        if kind != "sign_in" and state != "migration_error":
            finding.fix = {"kind": "reload_integration", "tool": "reload_integration", "target": entry.entry_id}
        else:
            finding.manual = "sign_in" if kind == "sign_in" else "open_in_ha"
        failed[entry.entry_id] = finding
        findings.append(finding)
    ctx.shared["failed_entries"] = failed
    return findings


# Devices ------------------------------------------------------------------------------------

async def devices(ctx: ScanContext) -> list[Finding]:
    """Devices whose every entity is unavailable, grouped under a down hub or integration."""
    by_device: dict[str, list[State]] = {}
    left_over: list[Finding] = []
    for state in ctx.states():
        entry = ctx.entry(state.entity_id)
        if entry is None or entry.disabled_by is not None:
            continue
        if state.attributes.get("restored") is True:
            left_over.append(_left_over(ctx, state, entry))
            continue
        if (state.domain in _EXPECTED_OFFLINE_DOMAINS or entry.platform in _EXPECTED_OFFLINE_PLATFORMS
                or entry.device_id is None):
            continue
        by_device.setdefault(entry.device_id, []).append(state)
    grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
    offline: dict[str, tuple[Any, datetime, list[State]]] = {}
    for device_id, states in by_device.items():
        ctx.cover("devices").checked += 1
        if any(item.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN) for item in states):
            continue
        down = [item for item in states if item.state == STATE_UNAVAILABLE]
        if not down:
            continue  # all unknown: can't tell
        since = min(item.last_changed for item in down)
        limit = grace * 4 if _device_has_battery(ctx, device_id) else grace
        device = ctx.devices.async_get(device_id)
        if device is None or ctx.now - since < limit:
            continue
        offline[device_id] = (device, since, down)
    ctx.shared["offline_devices"] = offline

    failed: dict[str, Finding] = ctx.shared.get("failed_entries", {})
    findings: list[Finding] = []
    # A whole integration down: every device of an entry with two or more devices.
    owners: dict[str, list[str]] = {}
    for device_id, (device, _since, _states) in offline.items():
        for entry_id in device_config_entry_ids(device):
            owners.setdefault(entry_id, []).append(device_id)
    grouped: set[str] = set()
    for entry_id, members in owners.items():
        config_entry = ctx.hass.config_entries.async_get_entry(entry_id)
        if config_entry is None:
            continue
        names = sorted(ctx.device_name(offline[member][0]) for member in members)
        if entry_id in failed:
            failed[entry_id].affects.extend(names)
            grouped.update(members)
            continue
        # Local: always loaded with Core's registries.
        from homeassistant.helpers import device_registry as dr
        total = dr.async_entries_for_config_entry(ctx.devices, entry_id)
        if len(members) >= 2 and len(members) == len(total):
            since = min(offline[member][1] for member in members)
            finding = Finding(
                "devices", "integration_devices_offline", "high" if ctx.now - since > _DAY else "medium",
                "entry", entry_id, config_entry.title or config_entry.domain,
                params={"count": len(members), "hours": _hours(ctx.now - since), "domain": config_entry.domain},
                since=since.isoformat(), affects=names,
                fix={"kind": "reload_integration", "tool": "reload_integration", "target": entry_id},
            )
            findings.append(finding)
            grouped.update(members)
    for device_id, (device, since, down) in offline.items():
        if device_id in grouped or (device.via_device_id in offline):
            continue
        children = sorted(ctx.device_name(item[0]) for other, item in offline.items()
                          if item[0].via_device_id == device_id and other not in grouped)
        age = ctx.now - since
        findings.append(Finding(
            "devices", "device_offline", "high" if age > _DAY else "medium", "device", device_id,
            ctx.device_name(device), params={"hours": _hours(age), "entities": len(down)},
            area=ctx.area_name(down[0].entity_id), since=since.isoformat(),
            evidence={"entities": [item.entity_id for item in down[:10]]},
            manual="device_visit", affects=children,
        ))
    return findings + left_over


def _left_over(ctx: ScanContext, state: State, entry: Any) -> Finding:
    """An entity its integration no longer provides, kept only as a restored registry row."""
    owner = ctx.hass.config_entries.async_get_entry(entry.config_entry_id) if entry.config_entry_id else None
    return Finding(
        "devices", "entity_left_over", "low", "entity", state.entity_id, state.name,
        params={"integration": entry.platform, "integration_present": owner is not None},
        area=ctx.area_name(state.entity_id), since=state.last_changed.isoformat(),
        fix={"kind": "entity_remove", "tool": "delete_entity", "target": state.entity_id},
    )


# Silent and unreliable devices -------------------------------------------------------------

_SILENCE_CLASSES = ("battery", "signal_strength", "temperature", "humidity", "voltage", "power",
                    "illuminance", "pressure", "carbon_dioxide", "pm25", "energy")


def _silence_candidates(ctx: ScanContext) -> dict[str, State]:
    """One periodic-looking sensor per device, preferring the ones devices report on a schedule."""
    chosen: dict[str, tuple[int, State]] = {}
    for state in ctx.states("sensor"):
        entry = ctx.entry(state.entity_id)
        if entry is None or entry.device_id is None or entry.disabled_by is not None:
            continue
        device_class = entry.device_class or entry.original_device_class or state.attributes.get("device_class")
        if device_class not in _SILENCE_CLASSES or _float(state.state) is None:
            continue
        rank = _SILENCE_CLASSES.index(device_class)
        if entry.device_id not in chosen or rank < chosen[entry.device_id][0]:
            chosen[entry.device_id] = (rank, state)
    offline = ctx.shared.get("offline_devices", {})
    return {state.entity_id: state for device_id, (_rank, state) in chosen.items() if device_id not in offline}


def _history_rows(rows: list[Any]) -> list[tuple[datetime, str]]:
    out: list[tuple[datetime, str]] = []
    for row in rows:
        if isinstance(row, State):
            out.append((row.last_changed, row.state))
        elif isinstance(row, dict):
            stamp = row.get("last_changed")
            when = parse_datetime(stamp) if isinstance(stamp, str) else (
                dt_util.utc_from_timestamp(stamp) if isinstance(stamp, (int, float)) else None)
            if when is not None:
                out.append((when, str(row.get("state"))))
    return sorted(out)


async def silent(ctx: ScanContext) -> list[Finding]:
    """Devices quiet far beyond their own rhythm, dropping out repeatedly, stuck or impossible."""
    candidates = _silence_candidates(ctx)
    cover = ctx.cover("silent")
    ids = sorted(candidates)[:_SILENCE_BUDGET]
    cover.not_checked = max(0, len(candidates) - len(ids))
    history = await _significant_history(ctx, ids, ctx.now - timedelta(days=_HISTORY_DAYS))
    findings: list[Finding] = []
    for entity_id in ids:
        state = candidates[entity_id]
        rows = _history_rows(history.get(entity_id, []))
        cover.checked += 1
        changes = [when for when, value in rows if value not in (STATE_UNAVAILABLE, STATE_UNKNOWN)]
        entry = ctx.entry(entity_id)
        device = ctx.devices.async_get(entry.device_id) if entry and entry.device_id else None
        name = ctx.device_name(device) if device is not None else state.name
        object_id = device.id if device is not None else entity_id
        area = ctx.area_name(entity_id)
        rhythm = reporting_rhythm(changes)
        quiet = silence(state.last_reported, rhythm, now=ctx.now)
        if quiet is not None:
            findings.append(Finding(
                "silent", "device_silent", "high" if quiet.quiet_for > _DAY else "medium", "device", object_id,
                name, params={"hours": _hours(quiet.quiet_for), "usual_minutes": int(quiet.usual.total_seconds() // 60)},
                area=area, since=state.last_reported.isoformat(), manual="device_visit",
                evidence={"entity_id": entity_id, "value": state.state},
            ))
            continue
        spells = drop_outs(rows, now=ctx.now)
        if spells is not None:
            findings.append(Finding(
                "silent", "device_drop_outs", "medium", "device", object_id, name,
                params={"count": len(spells.spells)}, area=area, manual="device_visit",
                evidence={"entity_id": entity_id, "spells": [[a.isoformat(), b.isoformat()] for a, b in spells.spells[:10]]},
            ))
            continue
        recent = state.last_reported >= ctx.now - timedelta(hours=6)
        stuck = stuck_reading(changes, state.last_changed, now=ctx.now) if recent else None
        if stuck is not None:
            findings.append(Finding(
                "silent", "reading_stuck", "medium", "entity", entity_id, state.name,
                params={"hours": _hours(stuck), "value": state.state}, area=area, manual="device_visit",
            ))
            continue
        value = _float(state.state)
        device_class = state.attributes.get("device_class")
        if value is not None and impossible_reading(device_class, value, state.attributes.get("unit_of_measurement")):
            # Ovens, probes and nozzles also report temperature, so this stays Low and ignorable.
            findings.append(Finding(
                "silent", "reading_impossible", "low", "entity", entity_id, state.name,
                params={"value": state.state, "unit": state.attributes.get("unit_of_measurement"),
                        "device_class": device_class}, area=area, manual="device_visit",
            ))
    return findings


async def _significant_history(ctx: ScanContext, entity_ids: list[str], start: datetime) -> dict[str, list[Any]]:
    hass = ctx.hass
    if not entity_ids or "recorder" not in hass.config.components:
        return {}
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance, history

    def read() -> dict[str, list[Any]]:
        return dict(history.get_significant_states(
            ctx.hass, start, ctx.now, entity_ids, None, True, False, True, True))

    return await get_instance(ctx.hass).async_add_executor_job(read)


# Batteries ----------------------------------------------------------------------------------

def _battery_type(ctx: ScanContext, device_id: str | None) -> str | None:
    if device_id is None:
        return None
    for entry in ctx.entities.entities.get_entries_for_device_id(device_id):
        if entry.platform == "battery_notes" and "type" in f"{entry.translation_key or ''}{entry.unique_id}":
            state = ctx.hass.states.get(entry.entity_id)
            if state is not None and state.state not in (STATE_UNKNOWN, STATE_UNAVAILABLE):
                return state.state
    return None


def _statistic_points(rows: list[dict[str, Any]]) -> list[BatteryPoint]:
    points = []
    for row in rows:
        start = row.get("start")
        when = start if isinstance(start, datetime) else (
            dt_util.utc_from_timestamp(start) if isinstance(start, (int, float)) else None)
        if when is not None:
            points.append(BatteryPoint(when, _float(row.get("mean")), _float(row.get("min")), _float(row.get("max"))))
    return points


async def batteries(ctx: ScanContext) -> list[Finding]:
    """Batteries ranked by projected days to empty, not by percentage."""
    sensors: dict[str, State] = {}
    findings: list[Finding] = []
    for state in ctx.states():
        if state.attributes.get("device_class") != "battery":
            continue
        if state.domain == "binary_sensor":
            ctx.cover("batteries").checked += 1
            if state.state == STATE_ON:
                findings.append(_battery_finding(ctx, state, "battery_low_reported", "medium", {}))
        elif state.domain == "sensor" and _float(state.state) is not None:
            sensors[state.entity_id] = state
    daily = await _daily_statistics(ctx, sorted(sensors), ctx.now - timedelta(days=_BATTERY_DAYS))
    settings = ctx.settings
    for entity_id, state in sensors.items():
        ctx.cover("batteries").checked += 1
        level = _float(state.state)
        estimate = estimate_battery(_statistic_points(daily.get(entity_id, [])), now=ctx.now,
                                    empty_level=float(settings.battery_empty_level))
        evidence: dict[str, Any] = {"level": level, "status": estimate.status, "reason": estimate.reason,
                                    "days_to_empty": estimate.days_to_empty, "rate_per_day": estimate.rate_per_day,
                                    "confidence": estimate.confidence,
                                    "replacements": [item.isoformat() for item in estimate.replacements]}
        days = estimate.days_to_empty
        if estimate.status == "estimate" and days is not None and days <= settings.battery_high_days:
            findings.append(_battery_finding(ctx, state, "battery_empty_soon", "high", {"days": round(days)}, evidence))
        elif estimate.status == "estimate" and days is not None and days <= settings.battery_medium_days:
            findings.append(_battery_finding(ctx, state, "battery_empty_soon", "medium", {"days": round(days)}, evidence))
        elif level is not None and level <= settings.battery_empty_level:
            findings.append(_battery_finding(ctx, state, "battery_low", "high", {"level": level}, evidence))
        elif level is not None and level <= 20:
            findings.append(_battery_finding(ctx, state, "battery_low_steady", "low", {"level": level}, evidence))
    return findings


def _battery_finding(ctx: ScanContext, state: State, problem: str, severity: str,
                     params: dict[str, Any], evidence: dict[str, Any] | None = None) -> Finding:
    entry = ctx.entry(state.entity_id)
    device = ctx.devices.async_get(entry.device_id) if entry and entry.device_id else None
    evidence = dict(evidence or {})
    if (battery_type := _battery_type(ctx, device.id if device else None)) is not None:
        evidence["battery_type"] = battery_type
    return Finding(
        "batteries", problem, severity, "entity", state.entity_id,
        ctx.device_name(device) if device is not None else state.name, params=params,
        area=ctx.area_name(state.entity_id), evidence=evidence, manual="replace_battery",
    )


async def _daily_statistics(ctx: ScanContext, statistic_ids: list[str], start: datetime) -> dict[str, list[dict[str, Any]]]:
    hass = ctx.hass
    if not statistic_ids or "recorder" not in hass.config.components:
        return {}
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder import statistics as recorder_stats

    def read() -> dict[str, list[dict[str, Any]]]:
        rows = recorder_stats.statistics_during_period(
            ctx.hass, start, ctx.now, set(statistic_ids), "day", None, {"mean", "min", "max"})
        return {key: [dict(row) for row in value] for key, value in rows.items()}

    return await get_instance(ctx.hass).async_add_executor_job(read)


# Reported problems --------------------------------------------------------------------------

async def problems(ctx: ScanContext) -> list[Finding]:
    """Integrations' own fault reports: problem-class binary sensors that are on."""
    findings = []
    for state in ctx.states("binary_sensor"):
        if state.attributes.get("device_class") != "problem":
            continue
        ctx.cover("problems").checked += 1
        if state.state != STATE_ON:
            continue
        age = ctx.now - state.last_changed
        findings.append(Finding(
            "problems", "problem_reported", "high" if age > _DAY else "medium", "entity", state.entity_id,
            state.name, params={"hours": _hours(age)}, area=ctx.area_name(state.entity_id),
            since=state.last_changed.isoformat(), manual="open_in_ha",
        ))
    return findings


# Updates ------------------------------------------------------------------------------------

async def updates(ctx: ScanContext) -> list[Finding]:
    """Pending updates, aged from when Phoenix first saw each version offered."""
    findings = []
    store = ctx.data.health_store
    for state in ctx.states("update"):
        ctx.cover("updates").checked += 1
        if state.state != STATE_ON:
            continue
        latest = str(state.attributes.get("latest_version") or "")
        first = parse_datetime(store.first_seen.setdefault(f"{state.entity_id}|{latest}", ctx.now.isoformat())) or ctx.now
        age_days = (ctx.now - first).days
        entry = ctx.entry(state.entity_id)
        device = ctx.devices.async_get(entry.device_id) if entry and entry.device_id else None
        firmware = (entry is not None and entry.platform == "esphome") or state.attributes.get("device_class") == "firmware"
        finding = Finding(
            "updates", "firmware_pending" if firmware else "update_pending", "medium" if age_days > 90 else "low",
            "entity", state.entity_id, str(state.attributes.get("title") or state.name),
            params={"installed": state.attributes.get("installed_version"), "latest": latest, "days": age_days},
            since=first.isoformat(), area=ctx.area_name(state.entity_id),
            evidence={"release_url": state.attributes.get("release_url"), "device": device.id if device else None},
        )
        level = _device_battery_level(ctx, device.id) if (firmware and device is not None) else None
        if level is not None and level < 30:
            finding.manual = "battery_too_low_for_firmware"
            finding.params["battery"] = level
        else:
            finding.fix = {"kind": "firmware_install" if firmware else "update_install", "tool": "call_service",
                           "target": state.entity_id, "device": device.id if device else None}
        findings.append(finding)
    return findings


# Repairs ------------------------------------------------------------------------------------

async def repairs(ctx: ScanContext) -> list[Finding]:
    """Active Home Assistant repair issues; statistics ones are left to the statistics section."""
    registry = ir.async_get(ctx.hass)
    hidden = getattr(registry, "async_is_hidden", lambda _issue: False)
    findings = []
    # Home Assistant's own English title and description; the report shows them in the reader's language.
    strings = await async_issue_strings(ctx.hass, "en", (issue.domain for issue in registry.issues.values()))
    for issue in registry.issues.values():
        if not issue.active or issue.dismissed_version is not None or hidden(issue):
            continue
        if issue.domain == "sensor" and issue.translation_key in _STATISTICS_REPAIR_ISSUES:
            continue
        if ctx.excluded_integration(issue.domain):
            ctx.cover("repairs").excluded += 1
            continue
        ctx.cover("repairs").checked += 1
        severity = {"critical": "high", "error": "high", "warning": "medium"}.get(str(issue.severity), "low")
        placeholders = {key: _safe_repair_text(value, ctx.key, ctx.hass)
                        for key, value in (issue.translation_placeholders or {}).items()}
        title, description = issue_text(strings, issue.domain, issue.translation_key, placeholders)
        finding = Finding(
            "repairs", "repair_open", severity, "repair", f"{issue.domain}.{issue.issue_id}",
            title or f"{issue.domain}: {issue.translation_key or issue.issue_id}",
            params={"domain": issue.domain, "translation_key": issue.translation_key, "placeholders": placeholders},
            evidence={"description": description} if description else {},
            since=issue.created.isoformat() if issue.created else None,
        )
        domains = {issue.domain} | ({issue.issue_domain} if isinstance(issue.issue_domain, str) else set())
        entries = [entry.entry_id for domain in domains for entry in ctx.hass.config_entries.async_entries(domain)]
        if issue.is_fixable and DOMAIN not in domains and entries and all(
                ctx.hass.config_entries.async_entries(domain) for domain in domains):
            finding.fix = {"kind": "fix_repair", "tool": "fix_repair",
                           "target": _repair_ref(ctx.key, issue.domain, issue.issue_id), "entries": entries}
        else:
            finding.manual = "open_in_ha"
        findings.append(finding)
    return findings


# Statistics ---------------------------------------------------------------------------------

async def statistics(ctx: ScanContext) -> list[Finding]:
    """Statistics Home Assistant's own check reports, with the repair each one takes."""
    hass = ctx.hass
    if "recorder" not in hass.config.components:
        ctx.cover("statistics").status, ctx.cover("statistics").reason = "skipped", "no_recorder"
        return []
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    issues = await get_instance(ctx.hass).async_add_executor_job(read_all_statistic_issues, ctx.hass)
    findings = []
    for statistic_id, items in issues.items():
        if statistic_id in ctx.prohibited or ctx.excluded_entity(statistic_id):
            continue
        orphan = ctx.hass.states.get(statistic_id) is None and ctx.entry(statistic_id) is None
        if not orphan and not ctx.readable(statistic_id):
            continue
        ctx.cover("statistics").checked += 1
        for item in items:
            kind = str(item.get("type") or "")
            finding = Finding(
                "statistics", f"statistic_{kind}", "medium", "statistic", statistic_id, statistic_id,
                params={"issue": kind, "orphan": orphan}, evidence={"data": item.get("data")},
            )
            if kind in CLEARABLE_ISSUES:
                finding.fix = {"kind": "repair_statistic", "tool": "repair_statistic", "target": statistic_id,
                               "operation": "set_unit" if kind == RELABEL_ISSUE else "clear", "orphan": orphan}
            else:
                finding.manual = "open_in_ha"
            findings.append(finding)
    return findings


# Automations --------------------------------------------------------------------------------

async def automations(ctx: ScanContext) -> list[Finding]:
    """Automations and scripts that fail, never ran, or have gone idle."""
    findings: list[Finding] = []
    await _restore_saved_traces(ctx.hass)
    result, _outcome, _resource = _trace_overview(ctx.key, ctx.hass)
    try:
        overview = json.loads(result["content"][0]["text"])
    except (KeyError, IndexError, TypeError, ValueError):
        overview = {}
    failing: dict[str, dict[str, Any]] = {}
    week = ctx.now - timedelta(days=7)
    for row in overview.get("items", []):
        errors = row.get("errors") or []
        recent = [error for error in errors if (parse_datetime(str(error.get("start") or "")) or ctx.now) >= week]
        if recent:
            failing[row["entity_id"]] = {"count": len(recent), "last": recent[0]}
    idle_days = ctx.settings.automation_idle_days
    for state in [*ctx.states("automation"), *ctx.states("script")]:
        ctx.cover("automations").checked += 1
        is_automation = state.domain == "automation"
        tool = "edit_automation" if is_automation else "edit_script"
        target = state.attributes.get("id") if is_automation else state.object_id
        fix = {"kind": tool, "tool": tool, "target": str(target)} if target else None
        if state.entity_id in failing:
            info = failing[state.entity_id]
            findings.append(Finding(
                "automations", "automation_failing", "high" if is_automation else "medium", state.domain,
                state.entity_id, state.name, params={"count": info["count"]},
                evidence={"last_error": info["last"]}, fix=fix, manual=None if fix else "open_in_ha",
            ))
            continue
        if not is_automation or state.state != STATE_ON:
            continue
        entry = ctx.entry(state.entity_id)
        created = entry.created_at if entry is not None else None
        last = parse_datetime(str(state.attributes.get("last_triggered") or ""))
        if last is None and created is not None and ctx.now - created > timedelta(days=30):
            findings.append(Finding(
                "automations", "automation_never_triggered", "medium", "automation", state.entity_id,
                state.name, params={"days": (ctx.now - created).days}, manual="open_in_ha",
            ))
        elif last is not None and idle_days and ctx.now - last > timedelta(days=idle_days):
            findings.append(Finding(
                "automations", "automation_idle", "low", "automation", state.entity_id, state.name,
                params={"days": (ctx.now - last).days}, since=last.isoformat(), manual="open_in_ha",
            ))
    return findings


# Broken references ---------------------------------------------------------------------------

_REFERENCE_SEVERITY = {"automation": "high", "script": "medium", "scene": "medium", "group": "medium",
                       "config_entry": "medium", "dashboard": "low"}
_EDITORS = {"automation": "edit_automation", "script": "edit_script", "scene": "edit_scene"}
_MAX_REFERENCE_LIST = 20


def _holder_entities(ctx: ScanContext, domain: str) -> dict[str, State]:
    """Automation and scene entities by their config id, scripts by object id."""
    out: dict[str, State] = {}
    for state in ctx.hass.states.async_all(domain):
        key = state.object_id if domain == "script" else state.attributes.get("id")
        if isinstance(key, str) and key:
            out[key] = state
    return out


def _similar(ctx: ScanContext, missing: str) -> list[str]:
    """Readable live entities of the same domain whose ids look like the missing one."""
    domain = missing.split(".", 1)[0]
    candidates = [state.entity_id for state in ctx.hass.states.async_all(domain)
                  if state.entity_id not in ctx.prohibited and ctx.readable(state.entity_id)]
    return difflib.get_close_matches(missing, candidates, n=3, cutoff=0.6)


def _dashboard_path(path: list[Any]) -> str:
    return "".join(f"[{step}]" if isinstance(step, int) else (f".{step}" if index else str(step))
                   for index, step in enumerate(path))


async def references(ctx: ScanContext, call: Callable[[str, dict], Awaitable[dict]]) -> list[Finding]:
    """Automations, scripts, scenes, groups, helpers and dashboards that point at entities that are gone.

    One finding per holder, listing what it points at. A switched-off automation is left out, a
    holder Phoenix cannot edit gets a manual reason, and a dashboard reference inside a custom card
    is only possibly broken, since such a card's fields need not be entity ids.
    """
    body = await call("get_relationships", {"scope": {"kind": "home", "id": "all"}})
    holders: dict[tuple[str, str], dict[str, Any]] = {}
    for dangling in body.get("dangling_references", []):
        dead = str(dangling.get("entity_id") or "")
        for holder in dangling.get("referenced_by", []):
            kind, ident = str(holder.get("kind") or ""), str(holder.get("id") or "")
            item = holders.setdefault((kind, ident), {"name": holder.get("name") or ident, "missing": [],
                                                       "paths": [], "custom_paths": 0, "all_paths": 0})
            item["missing"].append(dead)
            item["paths"].extend(holder.get("paths") or [])
            item["custom_paths"] += int(holder.get("custom_card_paths") or 0)
            item["all_paths"] += int(holder.get("path_count") or 0)
    entities = {domain: _holder_entities(ctx, domain) for domain in ("automation", "script", "scene")}
    findings: list[Finding] = []
    for (kind, ident), item in sorted(holders.items()):
        ctx.cover("references").checked += 1
        state = entities.get(kind, {}).get(ident)
        entity_id = state.entity_id if state is not None else (f"group.{ident}" if kind == "group" else None)
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        if kind == "config_entry" and (entry := ctx.hass.config_entries.async_get_entry(ident)) is not None \
                and ctx.excluded_integration(entry.domain):
            ctx.skip_excluded(f"config_entry:{ident}")
            continue
        if kind == "automation" and state is not None and state.state != STATE_ON:
            continue  # switched off on purpose; nothing runs it
        missing = sorted(set(item["missing"]))
        severity = _REFERENCE_SEVERITY.get(kind, "medium")
        if kind == "automation" and state is None:
            severity = "medium"  # no id, so nothing says whether it is on
        problem = "references_broken"
        evidence: dict[str, Any] = {"missing_entities": missing[:_MAX_REFERENCE_LIST]}
        if similar := [f"{gone}: {', '.join(close)}" for gone in missing[:_MAX_REFERENCE_LIST]
                       if (close := _similar(ctx, gone))]:
            evidence["similar_entities"] = similar
        fix: dict[str, Any] | None = None
        manual: str | None = None
        if kind == "dashboard":
            if item["all_paths"] and item["custom_paths"] == item["all_paths"]:
                problem = "references_possibly_broken"
            evidence["card_paths"] = [_dashboard_path(path) for path in item["paths"][:_MAX_REFERENCE_LIST]]
            if item["paths"]:
                fix = {"kind": "patch_dashboard", "tool": "patch_dashboard", "target": ident,
                       "paths": [json.dumps(path) for path in item["paths"]]}
            else:
                manual = "open_in_ha"
        elif kind in _EDITORS:
            stored = await _read_config_entry(ctx.hass, kind, ident) if ident else None
            if kind == "scene" and stored is not None and _scene_physical_members(stored, ctx.hass):
                # Editing a scene that drives locks or covers needs physical control, which the
                # grant never holds, so such a fix could only be refused.
                manual = "open_in_ha"
            elif stored is not None:
                fix = {"kind": _EDITORS[kind], "tool": _EDITORS[kind], "target": ident}
                if kind == "scene":
                    members = stored.get("entities") if isinstance(stored, dict) else None
                    fix["entities"] = sorted({*missing, *(members if isinstance(members, dict) else {})})
            else:
                manual = "yaml_edit"
        else:
            manual = "yaml_edit" if kind == "group" else "open_in_ha"
        findings.append(Finding(
            "references", problem, severity, kind, ident or str(item["name"]), str(item["name"]),
            params={"count": len(missing)}, evidence=evidence, fix=fix, manual=manual,
            agent_hidden=entity_id is not None and entity_id in ctx.prohibited,
        ))
    return findings


# Logs ---------------------------------------------------------------------------------------

def _integration_of(logger: str) -> str:
    for prefix in ("homeassistant.components.", "custom_components."):
        if logger.startswith(prefix):
            return logger[len(prefix):].split(".", 1)[0]
    return logger.split(".", 1)[0] or "unknown"


async def logs(ctx: ScanContext, call: Callable[[str, dict], Awaitable[dict]]) -> list[Finding]:
    """Log hotspots grouped by integration, plus a recorded crash."""
    body = await call("get_logs", {"limit": 50})
    grouped: dict[str, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    for bucket in body.get("entries", body.get("items", [])) or []:
        if not isinstance(bucket, dict):
            continue
        if len(events) < _LOG_EVENTS:
            # When each problem happened, so a reviewer can line an outage up with it.
            messages = bucket.get("messages") or bucket.get("message") or []
            events.append({key: bucket.get(key) for key in ("logger", "level", "first_occurred", "latest_occurred", "occurrences")}
                          | {"message": str(messages[0] if isinstance(messages, list) and messages else messages)[:200]})
        integration = _integration_of(str(bucket.get("logger") or ""))
        if ctx.excluded_integration(integration):
            continue
        group = grouped.setdefault(integration, {"errors": 0, "warnings": 0, "samples": []})
        count = int(bucket.get("occurrences") or 1)
        group["errors" if str(bucket.get("level")).upper() in ("ERROR", "CRITICAL") else "warnings"] += count
        if len(group["samples"]) < 3:
            messages = bucket.get("messages") or bucket.get("message") or []
            group["samples"].append((messages[0] if isinstance(messages, list) and messages else str(messages))[:300])
    findings = []
    for integration, group in grouped.items():
        ctx.cover("logs").checked += 1
        if group["errors"]:
            severity = "high" if group["errors"] >= 100 else "medium"
            problem = "log_errors"
        elif group["warnings"] >= 10:
            severity, problem = "low", "log_warnings"
        else:
            continue
        findings.append(Finding(
            "logs", problem, severity, "logger", integration, integration,
            params={"errors": group["errors"], "warnings": group["warnings"]},
            evidence={"samples": group["samples"]}, manual="open_in_ha",
        ))
    ctx.shared["log_events"] = events
    fault = await call("get_logs", {"source": "fault_log", "limit": 1})
    if fault.get("crash_recorded"):
        findings.append(Finding("logs", "crash_recorded", "high", "system", "fault_log", "Home Assistant",
                                manual="open_in_ha"))
    return findings


# Control paths ------------------------------------------------------------------------------

async def control(ctx: ScanContext) -> list[Finding]:
    """Map which automations drive each device; the Health model judges the shared ones after the scan."""
    ctx.shared["control"] = await control_map(ctx)
    return []


# Tidy-ups --------------------------------------------------------------------------------

async def tidy(ctx: ScanContext) -> list[Finding]:
    """Devices with no area, sensors with a unit but no device class, and unused helpers and scripts."""
    return await find_tidy_ups(ctx) + await find_unused(ctx)


async def radio(ctx: ScanContext) -> list[Finding]:
    """The Zigbee mesh (the bridge, devices that keep leaving, what its map shows) and Thread."""
    return await find_mesh_problems(ctx, ctx.data.health_store.mesh_maps)


# Security Checkup ---------------------------------------------------------------------------

async def signin(ctx: ScanContext) -> list[Finding]:
    """Failed sign-ins, bans switched off, administrators without a second factor, new sign-in places."""
    return await security.signin(ctx)


async def access(ctx: ScanContext) -> list[Finding]:
    """Long-lived tokens, users and administrators added, integrations added lately, restarts."""
    return await security.access(ctx)


async def exposure(ctx: ScanContext) -> list[Finding]:
    """Trusted networks, wide proxy ranges, open webhooks, plain HTTP outside, no uptime monitor."""
    return await security.exposure(ctx)


async def secrets(ctx: ScanContext) -> list[Finding]:
    """Credentials written into YAML files instead of secrets.yaml."""
    return await security.secrets(ctx)


async def outside(ctx: ScanContext) -> list[Finding]:
    """Known vulnerabilities in custom integrations' packages, asked of OSV; Core release posts are read
    by the update review while this section is on."""
    return await outside_lookups.vulnerable_packages(ctx)


async def apps(ctx: ScanContext) -> list[Finding]:
    """Security Checkup: what each installed app is allowed to do."""
    return await app_checks.apps(ctx)


async def core_changes(ctx: ScanContext) -> list[Finding]:
    """Security Checkup: custom integrations that replace parts of Home Assistant."""
    return await core_change_checks.core_changes(ctx)


async def phoenix(ctx: ScanContext) -> list[Finding]:
    """Idle Phoenix keys and OAuth sign-ins, pass-through keys that never expire, MESA off."""
    return await security.phoenix(ctx)


# Database noise -----------------------------------------------------------------------------

async def database(ctx: ScanContext) -> list[Finding]:
    """Entities writing at least a thousand state rows a day, with whether they keep statistics."""
    hass = ctx.hass
    if "recorder" not in hass.config.components:
        ctx.cover("database").status, ctx.cover("database").reason = "skipped", "no_recorder"
        return []
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    window = timedelta(days=ctx.settings.database_window_days)
    instance = get_instance(ctx.hass)
    rows = await instance.async_add_executor_job(count_state_rows, ctx.hass, ctx.now - window, 50)
    oldest = await oldest_stored_state(instance, ctx.hass)
    span = min(window, ctx.now - oldest) if oldest is not None else window
    days = max(span.total_seconds() / 86400, 1 / 24)
    busy = [(entity_id, count) for entity_id, count in rows if count / days >= _NOISE_PER_DAY
            and entity_id not in ctx.prohibited and not ctx.excluded_entity(entity_id)
            and (ctx.hass.states.get(entity_id) is None or ctx.readable(entity_id))][:20]
    metadata = await instance.async_add_executor_job(read_statistic_metadata, ctx.hass, {item for item, _ in busy})
    findings = []
    for entity_id, count in busy:
        ctx.cover("database").checked += 1
        per_day = int(count / days)
        state = ctx.hass.states.get(entity_id)
        findings.append(Finding(
            "database", "entity_chatty", "medium" if per_day >= 10 * _NOISE_PER_DAY else "low", "entity",
            entity_id, state.name if state else entity_id,
            params={"per_day": per_day, "keeps_statistics": entity_id in metadata},
            area=ctx.area_name(entity_id), manual="yaml_edit",
        ))
    return findings


# System -------------------------------------------------------------------------------------

# A listed backup this much older than the recorded automatic one is not that backup.
_BACKUP_LIST_SLACK = timedelta(hours=1)


async def system(ctx: ScanContext) -> list[Finding]:
    """Disk space, database size, under-voltage and backup age."""
    hass = ctx.hass
    findings: list[Finding] = []
    stats = await hass.async_add_executor_job(os.statvfs, hass.config.config_dir)
    free = stats.f_bavail * stats.f_frsize
    total = stats.f_blocks * stats.f_frsize
    free_gb = free / 1024**3
    free_pct = free / total * 100 if total else 100.0
    ctx.cover("system").checked += 1
    if free_pct < 5 or free_gb < 2:
        severity: str | None = "high"
    elif free_pct < 10 or free_gb < 5:
        severity = "medium"
    else:
        severity = None
    if severity:
        findings.append(Finding("system", "disk_low", severity, "system", "disk", "Disk",
                                params={"free_gb": round(free_gb, 1), "free_percent": round(free_pct, 1)},
                                manual="free_space"))
    if (size := await _database_megabytes(ctx)) is not None:
        limit = 1000 + 2.5 * len(hass.states.async_entity_ids())
        if size > limit:
            findings.append(Finding(
                "system", "database_large", "high" if size > 2.5 * limit else "medium", "system", "database",
                "Database", params={"megabytes": round(size), "limit": round(limit)}, manual="yaml_edit"))
    for entry in ctx.entities.entities.values():
        if entry.platform == "rpi_power" and entry.domain == "binary_sensor":
            state = hass.states.get(entry.entity_id)
            if state is not None and state.state == STATE_ON:
                findings.append(Finding("system", "under_voltage", "high", "entity", entry.entity_id,
                                        state.name, manual="device_visit"))
    if (backups := await _newest_backup(hass)) is not None:
        newest, unreadable = backups
        completed, attempted, destinations = _automatic_backup_record(hass)
        listed = parse_datetime(str(newest.get("date") or "")) if newest else None
        # A location that is offline (a NAS during a power cut) hides its backups from the list, but
        # Home Assistant still knows when its last automatic backup finished.
        last = max((when for when in (listed, completed) if when is not None), default=None)
        age_days = (ctx.now - last).days if last is not None else None
        evidence: dict[str, Any] = {"unreadable_locations": unreadable}
        if completed is not None:
            evidence["last_automatic_backup"] = completed.isoformat()
        if destinations:
            evidence["backup_destinations"] = destinations
        if newest:
            evidence |= {"backup_name": newest.get("name"), "backup_locations": newest.get("agents")}
        if attempted is not None and (completed is None or attempted > completed) and ctx.now - attempted < timedelta(days=2):
            findings.append(Finding(
                "system", "backup_failed", "high", "system", "backup", "Backups",
                params={"days": age_days}, evidence=evidence | {"last_attempt": attempted.isoformat()}, manual="check_backups"))
        elif age_days is None or age_days > 7:
            findings.append(Finding(
                "system", "backup_old" if age_days is not None else "backup_none",
                "high" if age_days is None or age_days > 14 else "medium", "system", "backup", "Backups",
                params={"days": age_days}, evidence=evidence, manual="check_backups"))
        elif completed is not None and (listed is None or completed - listed > _BACKUP_LIST_SLACK):
            # Backups are still made, but no location lists the newest one: where it went is
            # unreachable now, so it could not be restored from there today.
            findings.append(Finding(
                "system", "backup_unreachable", "medium", "system", "backup", "Backups",
                params={"days": age_days}, evidence=evidence, manual="check_backups"))
    return findings


def _automatic_backup_record(hass: HomeAssistant) -> tuple[datetime | None, datetime | None, list[str]]:
    """When Home Assistant's last automatic backup finished, when it last tried one, and where
    automatic backups go.

    Read from the backup manager's own record, which knows of a backup on a location that is
    offline now. Only these fields are read: the same record holds the backup encryption key.
    """
    if "backup" not in hass.config.components:
        return None, None, []
    try:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.backup.const import DATA_MANAGER

        config = getattr(hass.data.get(DATA_MANAGER), "config", None)
        data = getattr(config, "data", None)
        completed = getattr(data, "last_completed_automatic_backup", None)
        attempted = getattr(data, "last_attempted_automatic_backup", None)
        agent_ids = getattr(getattr(data, "create_backup", None), "agent_ids", None)
    except Exception:  # an older or newer backup integration: fall back to the listed backups
        return None, None, []
    destinations = sorted(str(agent) for agent in agent_ids) if isinstance(agent_ids, (list, tuple)) else []
    return (completed if isinstance(completed, datetime) else None,
            attempted if isinstance(attempted, datetime) else None, destinations)


async def _newest_backup(hass: HomeAssistant) -> tuple[dict[str, Any] | None, list[str]] | None:
    """Home Assistant's newest backup of any kind, automatic or not, from every backup location.

    Returns the backup's summary (or None when there is none) and the locations that could not be
    read, or None when the backup integration is not loaded or does not answer in time. Backups
    made outside Home Assistant are invisible here, which the finding's text says.
    """
    if "backup" not in hass.config.components:
        return None
    try:
        async with asyncio.timeout(_BACKUP_LIST_SECONDS):
            info = await async_ws_command(hass, "backup/info", {})
    except (WsDispatchError, TimeoutError):
        return None
    raw = info.get("backups") if isinstance(info, dict) else None
    dated = [(when, summary) for summary in map(_backup_to_summary, raw if isinstance(raw, list) else [])
             if (when := parse_datetime(str(summary.get("date") or ""))) is not None]
    errors = info.get("agent_errors") if isinstance(info, dict) else None
    unreadable = sorted(map(str, errors)) if isinstance(errors, dict) else []
    return (max(dated, key=lambda pair: pair[0])[1] if dated else None), unreadable


async def _database_megabytes(ctx: ScanContext) -> float | None:
    hass = ctx.hass
    if "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    url = str(getattr(get_instance(ctx.hass), "db_url", "") or "")
    if not url.startswith("sqlite:///"):
        return None
    path = url[len("sqlite:///"):]
    try:
        size = await ctx.hass.async_add_executor_job(os.path.getsize, path)
    except OSError:
        return None
    return size / 1024**2


# MESA Prohibited ----------------------------------------------------------------------------

async def prohibited(ctx: ScanContext) -> list[Finding]:
    """Offline and battery problems of Prohibited entities, never handed to the agent."""
    findings = []
    grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
    for state in ctx.prohibited_states():
        if state.state == STATE_UNAVAILABLE and ctx.now - state.last_changed > grace:
            findings.append(Finding(
                "devices", "protected_offline", "high", "entity", state.entity_id, state.name,
                params={"hours": _hours(ctx.now - state.last_changed)}, area=ctx.area_name(state.entity_id),
                since=state.last_changed.isoformat(), manual="device_visit", agent_hidden=True))
        elif state.attributes.get("device_class") == "battery":
            level = _float(state.state)
            low = (state.domain == "binary_sensor" and state.state == STATE_ON) or (level is not None and level <= 20)
            if low:
                findings.append(Finding(
                    "batteries", "protected_battery_low", "high", "entity", state.entity_id, state.name,
                    params={"level": level}, area=ctx.area_name(state.entity_id), manual="replace_battery",
                    agent_hidden=True))
    return findings
