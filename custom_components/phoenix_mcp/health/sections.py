"""The scan's sections: each reads the home once and returns ranked findings.

Sections run in a fixed order because two of them feed later ones: failed integrations and
offline hubs absorb the devices behind them, so one cause is one finding. Every threshold
comes from the shared Health settings; ``unknown`` and ``unavailable`` readings are "can't
tell", never proof of a fault, except where unavailability itself is the finding.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import json
import logging
import math
import os
import re
from types import MappingProxyType
from typing import Any

from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntryState
from homeassistant.const import STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN, __version__ as HA_VERSION
from homeassistant.core import CoreState, HomeAssistant, State
from homeassistant.helpers.entity import entity_sources
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.device_registry import DeviceEntryType
from homeassistant.helpers import issue_registry as ir, system_state
from homeassistant.helpers.hassio import is_hassio
from homeassistant.loader import IntegrationNotFound, async_get_integration, async_get_loaded_integration
from homeassistant.setup import async_get_domain_setup_times, async_get_setup_timings
from homeassistant.util import dt as dt_util

from ..const import (
    DOMAIN, HEALTH_DATABASE_USAGE_SECONDS, HEALTH_SECOND_HAND_DOMAINS, HEALTH_HEAVY_ENTITY_MAX, HEALTH_HEAVY_ENTITY_MEDIUM_PERCENT,
    HEALTH_HEAVY_ENTITY_MEGABYTES, HEALTH_HEAVY_ENTITY_PERCENT, HEALTH_SLOW_START_MAX,
    HEALTH_SLOW_START_MEDIUM_SECONDS, HEALTH_SLOW_START_SECONDS,
)
from ..fault_log import read_fault_snapshot
from ..helpers import log_fail_open
from ..log_read import raw_log_messages
from ..device_semantics import device_entry_value
from ..rules_gate import unresolved_context_refused
from ..policy_engine import device_config_entry_ids
from ..recorder_queries import (
    count_state_rows, oldest_stored_state, read_all_statistic_issues, read_statistic_metadata,
)
from ..time_text import parse_datetime
from ..tools.authoring import (
    _read_config_entry, _restore_saved_traces, _scene_physical_members, _trace_overview, failed_in,
)
from ..tools.backup import _backup_to_summary
from ..tools.discovery import _domain_entries, _repair_ref, _safe_repair_text
from ..tools.statistics_repair import CLEARABLE_ISSUES, RELABEL_ISSUE
from ..web_links import web_link
from ..ws_dispatch import (
    WsCommandNotDispatchedError, WsDispatchError, async_get_lovelace_config, async_ws_command, lovelace_yaml_file,
)
from .battery import BatteryPoint, estimate_battery
from .context import ScanContext, writable_by_grant
from .dashboard_checks import card_location, dashboard_path
from .control import control_map
from .findings import SEVERITY_ORDER, Finding
from . import outside as outside_lookups
from ..repair_text import async_exception_strings, async_issue_strings, exception_text, issue_text, repair_actions
from . import apps as app_checks, core_changes as core_change_checks, frontend_code, host as host_checks, notices as notice_checks, security
from .dependents import weigh_offline
from .mesh import mesh as find_mesh_problems
from . import theme
from .unused import unused as find_unused
from .voice_names import shared_names
from .plausible import impossible_reading, stuck_reading
from .tidy import tidy as find_tidy_ups
from .template_checks import templates as find_template_mistakes
from .reference_checks import more_references as find_more_references
from .energy_checks import energy_findings as find_energy_gaps, home_battery_devices
from .setting_references import HELPER_DOMAINS, HELPER_SOURCES
from .custom_code import tidy_findings as find_unused_code
from .silence import drop_outs, reporting_rhythm, silence

_LOGGER = logging.getLogger(__name__)

# Entities whose being unavailable says nothing about a device: never-pressed buttons, events,
# scenes, presence trackers and the like.
_EXPECTED_OFFLINE_DOMAINS = frozenset({
    "button", "event", "scene", "device_tracker", "person", "input_button", "zone", "update",
})
# Integrations whose entities follow a phone or person, not a device on the network.
_EXPECTED_OFFLINE_PLATFORMS = frozenset({"mobile_app", "ping"})
# Domains whose unavailable entity is Home Assistant's own configuration error, which has its own repair.
_CONFIGURED_DOMAINS = frozenset({"automation", "script"})
# With no device to say what failed, only an entity unavailable this long is worth a look.
_DEAD_ENTITY_AGE = timedelta(days=7)
# Integrations that compute from other entities, so one is unavailable because its source is.
_DERIVED_PLATFORMS = frozenset({*HELPER_DOMAINS, *(platform for _domain, platform in HELPER_SOURCES)})
# The maker Home Assistant Cloud's service devices name, its own or another integration's mirror of it.
_CLOUD_MAKER = "Nabu Casa"
_FAILED_ENTRY_STATES = {
    ConfigEntryState.SETUP_ERROR: "setup_error",
    ConfigEntryState.SETUP_RETRY: "setup_retry",
    ConfigEntryState.MIGRATION_ERROR: "migration_error",
    ConfigEntryState.FAILED_UNLOAD: "failed_unload",
}
_STATISTICS_REPAIR_ISSUES = frozenset({"state_class_removed", "units_changed", "mean_type_changed"})
_HISTORY_DAYS = 14
# A run that began this close to where the history read starts began before it: the read hands the state
# at its start with the start's own time.
_HISTORY_EDGE = timedelta(seconds=1)
# An entity made this close before its first recorded row is as old as that row.
_HISTORY_NEW_ENTITY = timedelta(hours=1)
# The newest log problems a reviewer is told about, with their times.
_LOG_EVENTS = 15
# Remote backup locations (a NAS, the cloud) answer over the network; a slow one must not hold the scan.
_BACKUP_LIST_SECONDS = 15
_SILENCE_BUDGET = 300
_BATTERY_DAYS = 90
_NOISE_PER_DAY = 1000
_DAY = timedelta(days=1)
_WEEK = timedelta(days=7)
# The crashing thread's frames, most recent first, up to the line that closes the thread's block.
_CRASH_THREAD = re.compile(r"(?m)^Current thread [^\n]*\n((?:[ \t]+[^\n]*\n?)+)")
_CRASH_FRAMES = 20
# A crash dump starts with its error line, as the fault log writes it.
_DUMP_HEADER = re.compile(r"(?m)^(?:Fatal Python error: [^\n]+|Timeout \([^\n]+\)!)$")
# The log buckets the logs section reads, newest first.
_LOG_LIMIT = 50
# Other readings of a device that reports a problem: what the report itself cannot say.
_PROBLEM_READINGS = 12


def _hours(delta: timedelta) -> float:
    """How long, in hours to three decimals: the panel says a part hour in minutes, never "one minute" for 40."""
    return max(0.0, round(delta.total_seconds() / 3600, 3))


def _history_start(ctx: ScanContext) -> datetime:
    """Where every history read of a scan starts."""
    return ctx.now - timedelta(days=_HISTORY_DAYS)


def _reaches_back(ctx: ScanContext, entity_id: str, rows: list[tuple[datetime, str]], since: datetime) -> bool:
    """Whether a run began at the entity's oldest recorded row while the entity is older than that row:
    the Recorder keeps 10 days by default, so the rows saying when it really began were purged. An entity
    made since then started at its first row, which is exact."""
    if not rows or since > rows[0][0]:
        return False
    entry = ctx.entry(entity_id)
    created = getattr(entry, "created_at", None)
    return not isinstance(created, datetime) or created < rows[0][0] - _HISTORY_NEW_ENTITY


def _aged(ctx: ScanContext, since: datetime, reaches_back: bool = False) -> dict[str, Any]:
    """How long since ``since``, in hours, with ``at_least`` when the run reaches back to where the history
    read starts, or to the oldest history kept: it began earlier than the history shows, so the count is
    only the least it can be."""
    params: dict[str, Any] = {"hours": _hours(ctx.now - since)}
    if reaches_back or since <= _history_start(ctx) + _HISTORY_EDGE:
        params["at_least"] = True
    return params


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
            state = ctx.shown_state(entry.entity_id)
            if state is not None and (level := _float(state.state)) is not None:
                return level
    return None


# Failed integrations -----------------------------------------------------------------------

async def integrations(ctx: ScanContext) -> list[Finding]:
    """Config entries that failed to start, sorted into sign-in problem, glitch and broken."""
    findings: list[Finding] = []
    failed: dict[str, Finding] = {}
    store = ctx.data.health_store
    # Before start-up ends an entry may still be waiting its turn.
    started = ctx.hass.state is CoreState.running
    for entry in ctx.hass.config_entries.async_entries():
        if entry.domain == DOMAIN or entry.disabled_by is not None:
            continue
        if ctx.excluded_integration(entry.domain):
            ctx.cover("integrations").excluded += 1
            continue
        ctx.cover("integrations").checked += 1
        state = _FAILED_ENTRY_STATES.get(entry.state)
        found = True
        if state is None and started and _never_loaded(ctx.hass, entry):
            # Home Assistant could not load the integration itself, so the entry never tried to start
            # and no error state, repair or log line says so.
            state = "not_set_up"
            found = await _integration_found(ctx.hass, entry.domain)
        if state is None:
            continue
        seen_key = f"entry|{entry.entry_id}|{state}"
        first = parse_datetime(store.first_seen.setdefault(seen_key, ctx.now.isoformat())) or ctx.now
        age = ctx.now - first
        grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
        if state == "not_set_up" and found and age < grace:
            # Home Assistant runs once start-up passes its wait, while a slow integration may still be setting up.
            continue
        reauth = any(flow.get("context", {}).get("source") == "reauth"
                     and flow.get("context", {}).get("entry_id") == entry.entry_id
                     for flow in ctx.hass.config_entries.flow.async_progress_by_handler(entry.domain))
        if reauth:
            kind, severity = "sign_in", "high"
            _claim_repair(ctx, "homeassistant", f"config_entry_reauth_{entry.domain}_{entry.entry_id}")
        elif state == "setup_retry" and age < grace:
            kind, severity = "glitch", "low"
        else:
            kind = "broken"
            severity = "high" if state != "setup_retry" or age > _DAY else "medium"
        params = {"state": state, "domain": entry.domain, "hours": _hours(age)}
        reason = _safe_repair_text(entry.reason, ctx.key, ctx.hass) if entry.reason else None
        if state == "not_set_up":
            reason = _NOT_FOUND_REASON if not found else _NOT_SET_UP_REASON
        # A translated reason (Core 2026.12 gives one for a coordinator's timeouts and connection
        # errors) is shown in the reader's language; the English text is stored.
        reason_key = getattr(entry, "error_reason_translation_key", None)
        if isinstance(reason_key, str) and reason_key:
            reason_domain = getattr(entry, "error_reason_translation_domain", None) or entry.domain
            placeholders = {key: _safe_repair_text(value, ctx.key, ctx.hass)
                            for key, value in (getattr(entry, "error_reason_translation_placeholders", None) or {}).items()}
            params.update(reason_domain=reason_domain, reason_key=reason_key, reason_placeholders=placeholders)
            english = exception_text(await async_exception_strings(ctx.hass, "en", [reason_domain]),
                                     reason_domain, reason_key, placeholders)
            reason = english or reason
        finding = Finding(
            "integrations", f"integration_{kind}", severity, "entry", entry.entry_id,
            entry.title or entry.domain, params=params, since=first.isoformat(), evidence={"reason": reason},
            agent_hidden=ctx.hidden_entry(entry.entry_id),
        )
        if not found:
            # Its files are missing or unreadable: starting it again cannot help.
            finding.manual = "reinstall_integration"
        elif kind != "sign_in" and state != "migration_error":
            finding.fix = {"kind": "reload_integration", "tool": "reload_integration", "target": entry.entry_id}
        else:
            finding.manual = "sign_in" if kind == "sign_in" else "open_in_ha"
        failed[entry.entry_id] = finding
        findings.append(finding)
    ctx.shared["failed_entries"] = failed
    findings += _failed_yaml_setups(ctx, {entry.domain for entry in ctx.hass.config_entries.async_entries()})
    findings += _slow_starts(ctx)
    return findings


_NOT_FOUND_REASON = "Home Assistant can't find or read this integration's files."
_NOT_SET_UP_REASON = "Home Assistant didn't set up this integration. Its log may say why."
# Where Home Assistant's setup lists what could not be set up for its "Invalid config" notice:
# a domain, or "platform.domain" for a platform set up from YAML.
_SETUP_ERRORS_KEY = "bootstrap_persistent_errors"


def _never_loaded(hass: HomeAssistant, entry: Any) -> bool:
    """An entry left not loaded because its integration never loaded; an ignored discovery is not one."""
    return (entry.state is ConfigEntryState.NOT_LOADED and entry.source != SOURCE_IGNORE
            and entry.domain not in hass.config.components)


async def _integration_found(hass: HomeAssistant, domain: str) -> bool:
    """Whether Home Assistant can find and read an integration's files (its manifest)."""
    try:
        await async_get_integration(hass, domain)
    except IntegrationNotFound:
        return False
    except Exception:  # noqa: BLE001 - another failure is the integration's own; say only that it did not start
        return True
    return True


def _failed_yaml_setups(ctx: ScanContext, entry_domains: set[str]) -> list[Finding]:
    """Integrations and platforms set up from YAML that failed, by integration, until they load.

    An integration with a config entry is the entry check's; a name that has since loaded (fixed, then
    reloaded) is not reported.
    """
    errors = ctx.hass.data.get(_SETUP_ERRORS_KEY)
    if not isinstance(errors, dict):
        return []
    failed: dict[str, list[str]] = {}
    for name in errors:
        if not isinstance(name, str) or not name or name in ctx.hass.config.components:
            continue
        domain = name.split(".", 1)[0]
        if domain == DOMAIN or domain in entry_domains:
            continue
        if ctx.excluded_integration(domain):
            ctx.cover("integrations").excluded += 1
            continue
        failed.setdefault(domain, []).append(name)
    store = ctx.data.health_store
    findings = []
    for domain, names in sorted(failed.items()):
        ctx.cover("integrations").checked += 1
        first = parse_datetime(store.first_seen.setdefault(f"yaml_setup|{domain}", ctx.now.isoformat())) or ctx.now
        findings.append(Finding(
            "integrations", "integration_broken", "high", "integration", domain, domain,
            params={"state": "yaml_setup_error", "domain": domain, "hours": _hours(ctx.now - first)},
            since=first.isoformat(), evidence={"failed": sorted(names)}, manual="open_in_ha",
        ))
    return findings


# Devices ------------------------------------------------------------------------------------

def _slow_starts(ctx: ScanContext) -> list[Finding]:
    """Integrations whose own setup took long while Home Assistant started, slowest first.

    Core times each integration only during the start, without the time it spent waiting for other
    integrations or for imports, and shows the same figures as its integration startup times. A
    custom integration names its version, and the config entry that took longest is named, since a
    reader acts on that one. The log check adds the integration's own log lines for the reviewer.
    """
    timings = async_get_setup_timings(ctx.hass)
    slow = sorted(((domain, seconds) for domain, seconds in timings.items()
                   if seconds >= HEALTH_SLOW_START_SECONDS and not ctx.excluded_integration(domain)),
                  key=lambda item: -item[1])
    findings: list[Finding] = []
    shared: dict[str, Finding] = ctx.shared.setdefault("slow_starts", {})
    for domain, seconds in slow[:HEALTH_SLOW_START_MAX]:
        name, evidence = domain, {}
        params: dict[str, Any] = {"domain": domain, "seconds": round(seconds)}
        try:
            integration = async_get_loaded_integration(ctx.hass, domain)
        except Exception:  # timed but not loaded: the domain stands in for its name
            integration = None
        if integration is not None:
            name = integration.name or domain
            params["custom"] = not integration.is_built_in
            if not integration.is_built_in and integration.version:
                evidence["version"] = str(integration.version)
        groups = {group: sum(phases.values()) for group, phases in async_get_domain_setup_times(ctx.hass, domain).items()
                  if group is not None}
        if groups:
            entry = ctx.hass.config_entries.async_get_entry(max(groups, key=lambda group: groups[group]))
            if entry is not None and (len(groups) > 1 or entry.title != name):
                evidence["entry"] = _safe_repair_text(entry.title or entry.domain, ctx.key, ctx.hass)
        finding = Finding("integrations", "integration_slow_start",
                          "medium" if seconds >= HEALTH_SLOW_START_MEDIUM_SECONDS else "low", "integration", domain,
                          name, params=params, evidence=evidence, manual="open_in_ha")
        shared[domain] = finding
        findings.append(finding)
    return findings


def _cloud_signed_out(hass: HomeAssistant) -> bool:
    """Whether Home Assistant Cloud is not signed in, so nothing that mirrors it can be available."""
    if "cloud" not in hass.config.components:
        return True
    try:
        # Local: optional component, imported only when it is loaded.
        from homeassistant.components import cloud
        return not cloud.async_is_logged_in(hass)
    except (ImportError, AttributeError):
        return False


def _cloud_mirror(device: Any) -> bool:
    """A service device made by Home Assistant Cloud's maker: an account mirror, not a device on the network."""
    maker = device_entry_value(device, "manufacturer")
    return (device_entry_value(device, "entry_type") == DeviceEntryType.SERVICE
            and isinstance(maker, str) and maker.startswith(_CLOUD_MAKER))


async def devices(ctx: ScanContext) -> list[Finding]:
    """Devices whose every entity is unavailable, grouped under a down hub or integration."""
    by_device: dict[str, list[State]] = {}
    restored: list[tuple[State, Any]] = []
    found: dict[str, bool] = {}
    for state in ctx.states():
        entry = ctx.entry(state.entity_id)
        if entry is None or entry.disabled_by is not None:
            continue
        if state.attributes.get("restored") is True:
            if not _owner_not_loaded(ctx, entry):
                restored.append((state, entry))
            elif not entry.config_entry_id:
                # Set up from YAML by an integration Home Assistant can no longer find at all (a custom
                # integration removed from disk): nothing will bring it back, so the entity is left over.
                if entry.platform not in found:
                    found[entry.platform] = await _integration_found(ctx.hass, entry.platform)
                if not found[entry.platform]:
                    restored.append((state, entry))
            continue
        if (state.domain in _EXPECTED_OFFLINE_DOMAINS or entry.platform in _EXPECTED_OFFLINE_PLATFORMS
                or entry.device_id is None):
            continue
        by_device.setdefault(entry.device_id, []).append(state)
    grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
    candidates: dict[str, list[State]] = {}
    for device_id, states in by_device.items():
        ctx.cover("devices").checked += 1
        if any(item.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN) for item in states):
            continue
        down = [item for item in states if item.state == STATE_UNAVAILABLE]
        if down:  # all unknown: can't tell
            candidates[device_id] = down
    # A restart resets last_changed, so a device down for days would read as down since the restart, and its
    # grace would start again. The recorder knows when the unbroken offline run began.
    history = await _significant_history(
        ctx, [item.entity_id for down in candidates.values() for item in down], _history_start(ctx))
    offline: dict[str, tuple[Any, datetime, list[State]]] = {}
    # Devices whose offline run reaches back to the oldest history kept: their age is a least.
    capped: set[str] = set()
    # Signed out of Home Assistant Cloud, its mirrors are unavailable by design; signed in, they report.
    cloud_off = _cloud_signed_out(ctx.hass)
    for device_id, down in candidates.items():
        runs = []
        for item in down:
            rows = _history_rows(history.get(item.entity_id, []))
            began = _state_since(rows, STATE_UNAVAILABLE, item.last_changed)
            runs.append((began, _reaches_back(ctx, item.entity_id, rows, began)))
        since, reaches = min(runs, key=lambda run: run[0])
        limit = grace * 4 if _device_has_battery(ctx, device_id) else grace
        device = ctx.devices.async_get(device_id)
        if device is None or ctx.now - since < limit or (cloud_off and _cloud_mirror(device)):
            continue
        offline[device_id] = (device, since, down)
        if reaches:
            capped.add(device_id)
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
        ordered = sorted(members, key=lambda member: ctx.device_name(offline[member][0]))
        names = [ctx.device_name(offline[member][0]) for member in ordered]
        if entry_id in failed:
            failed[entry_id].affects.extend(names)
            failed[entry_id].affects_ids.extend(ordered)
            grouped.update(members)
            continue
        # Local: always loaded with Core's registries.
        from homeassistant.helpers import device_registry as dr
        total = dr.async_entries_for_config_entry(ctx.devices, entry_id)
        if len(members) >= 2 and len(members) == len(total):
            first = min(members, key=lambda member: offline[member][1])
            since = offline[first][1]
            finding = Finding(
                "devices", "integration_devices_offline", "high" if ctx.now - since > _DAY else "medium",
                "entry", entry_id, config_entry.title or config_entry.domain,
                params={"count": len(members), **_aged(ctx, since, first in capped), "domain": config_entry.domain},
                since=since.isoformat(), affects=names, affects_ids=ordered,
                fix={"kind": "reload_integration", "tool": "reload_integration", "target": entry_id},
            )
            findings.append(finding)
            grouped.update(members)
    # The public field: reading via_device_id on a child device is a deprecated shim.
    hubs = {device_id: device_entry_value(item[0], "via_device_id") for device_id, item in offline.items()}
    for device_id, (device, since, down) in offline.items():
        if device_id in grouped or hubs[device_id] in offline:
            continue
        behind = sorted((other for other in offline if hubs[other] == device_id and other not in grouped),
                        key=lambda other: ctx.device_name(offline[other][0]))
        children = [ctx.device_name(offline[other][0]) for other in behind]
        age = ctx.now - since
        findings.append(Finding(
            "devices", "device_offline", "high" if age > _DAY else "medium", "device", device_id,
            ctx.device_name(device), params={**_aged(ctx, since, device_id in capped), "entities": len(down)},
            area=ctx.area_name(down[0].entity_id), since=since.isoformat(),
            evidence={"entities": [item.entity_id for item in down[:10]]},
            manual="device_visit", affects=children, affects_ids=behind,
        ))
    # What breaks with each offline device decides how much its outage weighs.
    await weigh_offline(ctx, findings)
    findings += await _dead_entities(ctx)
    return findings + await _left_over(ctx, restored) + await _left_in_registry(ctx, restored, found)


def _is_helper(hass: HomeAssistant, platform: str) -> bool:
    if platform in _DERIVED_PLATFORMS:
        return True
    try:
        return async_get_loaded_integration(hass, platform).integration_type == "helper"
    except Exception:  # not loaded under that name: judged like any other integration
        return False


async def _dead_entities(ctx: ScanContext) -> list[Finding]:
    """Entities on no device that have been unavailable for a week, such as a REST or command line sensor.

    Left out: helpers, whose source is what failed; entities hidden in Home Assistant; restored ones, which are
    left over; those of an integration that is not running; and any that nothing provides, such as a state set
    through the API."""
    sources = entity_sources(ctx.hass)
    down: list[tuple[State, str, Any]] = []
    for state in ctx.states():
        entry, source = ctx.entry(state.entity_id), sources.get(state.entity_id)
        if (source is None or state.state != STATE_UNAVAILABLE or state.attributes.get("restored") is True
                or state.domain in _EXPECTED_OFFLINE_DOMAINS | _CONFIGURED_DOMAINS
                or source["domain"] in _EXPECTED_OFFLINE_PLATFORMS or ctx.excluded_integration(source["domain"])
                or entry is not None and (entry.device_id is not None or entry.hidden_by is not None)):
            continue
        owner_id = source.get("config_entry")
        owner = ctx.hass.config_entries.async_get_entry(owner_id) if owner_id else None
        if (owner is not None and owner.state is not ConfigEntryState.LOADED) or _is_helper(ctx.hass, source["domain"]):
            continue
        ctx.cover("devices").checked += 1
        down.append((state, source["domain"], owner))
    history = await _significant_history(ctx, [state.entity_id for state, _platform, _owner in down], _history_start(ctx))
    findings = []
    for state, platform, owner in down:
        rows = _history_rows(history.get(state.entity_id, []))
        since = _state_since(rows, STATE_UNAVAILABLE, state.last_changed)
        if ctx.now - since < _DEAD_ENTITY_AGE:
            continue
        findings.append(Finding(
            "devices", "entity_unavailable", "low", "entity", state.entity_id, state.name,
            params={**_aged(ctx, since, _reaches_back(ctx, state.entity_id, rows, since)), "integration": platform},
            area=ctx.area_name(state.entity_id), since=since.isoformat(),
            evidence={"entry": owner.title or owner.domain} if owner is not None else {}, manual="check_entity_source"))
    return findings


def _owner_not_loaded(ctx: ScanContext, entry: Any) -> bool:
    """The entity's config entry exists but is not running: in setup retry, failed, or unloaded.

    At start Home Assistant writes a restored unavailable state for every enabled entity that has no
    state yet, so each entity of an integration that failed to start looks left over. Removing them
    would lose their settings and history; the integration's own finding is the thing to fix. An
    entity with no config entry (set up from YAML) counts as not loaded when neither its integration
    nor its platform loaded, or when its platform is on Home Assistant's setup error list; devices()
    still counts it as left over when Home Assistant cannot find its integration at all.
    """
    if not entry.config_entry_id:
        components = ctx.hass.config.components
        path = f"{entry.platform}.{entry.domain}"
        if path in components:
            return False
        errors = ctx.hass.data.get(_SETUP_ERRORS_KEY)
        return entry.platform not in components or (isinstance(errors, dict) and path in errors)
    owner = ctx.hass.config_entries.async_get_entry(entry.config_entry_id)
    return owner is not None and owner.state is not ConfigEntryState.LOADED


async def _left_over(ctx: ScanContext, restored: list[tuple[State, Any]]) -> list[Finding]:
    """Entities their integration no longer provides, kept only as restored registry rows.

    A restored state changes at every restart, so the Recorder says how long each has been unavailable.
    """
    history = await _significant_history(
        ctx, [state.entity_id for state, _entry in restored], _history_start(ctx))
    findings = []
    for state, entry in restored:
        owner = ctx.hass.config_entries.async_get_entry(entry.config_entry_id) if entry.config_entry_id else None
        since = _state_since(_history_rows(history.get(state.entity_id, [])), STATE_UNAVAILABLE, state.last_changed)
        findings.append(Finding(
            "devices", "entity_left_over", "low", "entity", state.entity_id, state.name,
            params={"integration": entry.platform, "integration_present": owner is not None},
            area=ctx.area_name(state.entity_id), since=since.isoformat(),
            fix={"kind": "entity_remove", "tool": "delete_entity", "target": state.entity_id},
        ))
    return findings


async def _left_in_registry(ctx: ScanContext, restored: list[tuple[State, Any]], found: dict[str, bool]) -> list[Finding]:
    """Registry entries with no state, disabled ones included, set up from YAML by an integration Home
    Assistant cannot find at all: nothing will bring them back, and no restored state shows them."""
    listed = {state.entity_id for state, _entry in restored}
    findings = []
    for entry in list(ctx.entities.entities.values()):
        entity_id = entry.entity_id
        if entry.config_entry_id or entity_id in listed or ctx.hass.states.get(entity_id) is not None \
                or entity_id in ctx.prohibited or ctx.excluded_entity(entity_id):
            continue
        if entry.platform not in found:
            found[entry.platform] = await _integration_found(ctx.hass, entry.platform)
        if found[entry.platform]:
            continue
        ctx.cover("devices").checked += 1
        findings.append(Finding(
            "devices", "entity_left_over", "low", "entity", entity_id,
            str(entry.name or entry.original_name or entity_id),
            params={"integration": entry.platform, "integration_present": False,
                    **({"disabled": True} if entry.disabled_by is not None else {})},
            area=ctx.area_name(entity_id),
            fix={"kind": "entity_remove", "tool": "delete_entity", "target": entity_id},
        ))
    return findings


# Silent and unreliable devices -------------------------------------------------------------

_SILENCE_CLASSES = ("battery", "signal_strength", "temperature", "humidity", "voltage", "power",
                    "illuminance", "pressure", "carbon_dioxide", "pm25", "energy", "ph")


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


def _held_since(rows: list[tuple[datetime, str]], value: float, fallback: datetime) -> datetime:
    """When the sensor began reading this value, walking back through its history; a spell it could not be read,
    such as a restart, does not end the run. Without history it is the live state's own time."""
    since = fallback
    for when, raw in sorted(rows, key=lambda row: row[0], reverse=True):
        if raw in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            continue
        if _float(raw) != value:
            break
        since = min(since, when)
    return since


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
    history = await _significant_history(ctx, ids, _history_start(ctx))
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
                name, params={"hours": _hours(quiet.quiet_for), "usual_minutes": max(1, int(quiet.usual.total_seconds() // 60))},
                area=area, since=state.last_reported.isoformat(), manual="device_visit",
                evidence={"entity_id": entity_id, "value": state.state},
            ))
            continue
        spells = drop_outs(rows, now=ctx.now)
        if spells is not None:
            findings.append(Finding(
                "silent", "device_drop_outs", "medium", "device", object_id, name,
                params={"count": len(spells.spells)}, area=area, manual="device_visit",
                # When the spells were counted, so the chart can mark the same ones in its longer, later window.
                evidence={"entity_id": entity_id, "spells": [[a.isoformat(), b.isoformat()] for a, b in spells.spells[:10]],
                          "counted_at": ctx.now.isoformat()},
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
            # Ovens, probes and nozzles also report temperature, so this stays Low and ignorable. How long
            # the value has held tells the review an oven in use from a probe stuck or left on for days; it is
            # read from the recorded history, since a restart resets last_changed.
            held = _held_since(rows, value, state.last_changed)
            findings.append(Finding(
                "silent", "reading_impossible", "low", "entity", entity_id, state.name,
                params={"value": state.state, "unit": state.attributes.get("unit_of_measurement"),
                        "device_class": device_class, **_aged(ctx, held, _reaches_back(ctx, entity_id, rows, held))},
                area=area, since=held.isoformat(), manual="device_visit",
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
            state = ctx.shown_state(entry.entity_id)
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


async def _home_batteries(ctx: ScanContext) -> Callable[[str], bool]:
    """Whether an entity belongs to a battery that stores energy for the home (home_battery_devices)."""
    devices, entities = await home_battery_devices(ctx)

    def is_home_battery(entity_id: str) -> bool:
        entry = ctx.entry(entity_id)
        return entity_id in entities or (entry is not None and entry.device_id in devices)

    return is_home_battery


async def batteries(ctx: ScanContext) -> list[Finding]:
    """Batteries ranked by projected days to empty, not by percentage.

    A device's battery-low switch is reported only when the device has no battery level to read: the
    level says the same and more, so one battery never shows as two findings ranked differently.
    A battery that stores energy for the home runs down every night and is never reported.
    """
    home_batteries = await _home_batteries(ctx)
    sensors: dict[str, State] = {}
    findings: list[Finding] = []
    low_switches: list[State] = []
    for state in ctx.states():
        if state.attributes.get("device_class") != "battery" or home_batteries(state.entity_id):
            continue
        if state.domain == "binary_sensor":
            ctx.cover("batteries").checked += 1
            if state.state == STATE_ON:
                low_switches.append(state)
        elif state.domain == "sensor" and _float(state.state) is not None:
            sensors[state.entity_id] = state
    with_level = {entry.device_id for entity_id in sensors if (entry := ctx.entry(entity_id)) is not None and entry.device_id}
    for state in low_switches:
        entry = ctx.entry(state.entity_id)
        if entry is None or not entry.device_id or entry.device_id not in with_level:
            findings.append(_battery_finding(ctx, state, "battery_low_reported", "medium", {}))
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
            findings.append(_battery_finding(ctx, state, "battery_empty_soon", "high", _empty_in(days), evidence))
        elif estimate.status == "estimate" and days is not None and days <= settings.battery_medium_days:
            findings.append(_battery_finding(ctx, state, "battery_empty_soon", "medium", _empty_in(days), evidence))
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
        area=ctx.area_name(state.entity_id), evidence=evidence, manual=_battery_step(evidence),
    )


def _battery_step(evidence: dict[str, Any]) -> str:
    """Charge a battery seen charging or typed rechargeable; replace one seen swapped or typed as a cell
    (Battery Notes' "CR2032"); with neither known, the panel says charge or replace."""
    battery_type = str(evidence.get("battery_type") or "").lower()
    if evidence.get("reason") == "rechargeable" or "recharge" in battery_type:
        return "charge_battery"
    if evidence.get("replacements") or battery_type:
        return "replace_battery"
    return "charge_or_replace_battery"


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

# Binary sensor classes whose "on" is an alarm: the finding, its severity and the step.
_ALARM_CLASSES: MappingProxyType[str, tuple[str, str, str]] = MappingProxyType({
    # Smoke may mean a fire; carbon monoxide can be neither seen nor smelled: each has its own safety step.
    "smoke": ("smoke_detected", "high", "check_for_smoke"),
    "carbon_monoxide": ("co_detected", "high", "check_for_gas"),
    "gas": ("gas_detected", "high", "check_for_gas"),
    "moisture": ("water_detected", "high", "check_for_alarm"),
    "safety": ("unsafe_reported", "high", "check_for_alarm"),
    "tamper": ("tamper_detected", "medium", "check_tamper"),
})
# States Home Assistant defines as a fault or an alarm, whatever the home: the finding, its severity and the step.
_FAULT_STATES: MappingProxyType[tuple[str, str], tuple[str, str, str]] = MappingProxyType({
    ("lock", "jammed"): ("lock_jammed", "high", "clear_jam"),
    ("alarm_control_panel", "triggered"): ("alarm_triggered", "high", "check_alarm_panel"),
    ("siren", STATE_ON): ("siren_on", "medium", "turn_off_siren"),
    ("vacuum", "error"): ("device_error", "medium", "clear_device_error"),
    ("lawn_mower", "error"): ("device_error", "medium", "clear_device_error"),
})
# States a device passes through in seconds or minutes. Held past _STUCK_AFTER, the change stopped partway:
# power or connection lost mid-move, or a stalled motor. A lock stuck locking may be unlocked, so it ranks high.
_PASSING_STATES: MappingProxyType[str, frozenset[str]] = MappingProxyType({
    "lock": frozenset({"locking", "unlocking", "opening"}),
    "cover": frozenset({"opening", "closing"}),
    "valve": frozenset({"opening", "closing"}),
    "alarm_control_panel": frozenset({"arming", "disarming", "pending"}),
    "vacuum": frozenset({"returning"}),
    "lawn_mower": frozenset({"returning"}),
})
_STUCK_AFTER = timedelta(hours=1)
# Attribute values that say a part of what a status sensor watches is failing. A security or system
# status sensor (a NAS's, a router's) lists its checks as attributes: Synology DSM's reads
# {"Malware": "safe", "UserInfo": "risk"}. Whole values only, so a name or a sentence never matches.
_FAILING_VALUES = frozenset({
    "risk", "at_risk", "unsafe", "danger", "dangerous", "warning", "warn", "fail", "failed", "failure",
    "error", "critical", "alert", "problem", "bad", "outdated", "vulnerable",
})
# Attributes Home Assistant itself sets on a state, never one of the sensor's checks.
_OWN_ATTRIBUTES = frozenset({
    "friendly_name", "attribution", "device_class", "icon", "entity_picture", "unit_of_measurement",
    "restored", "supported_features", "assumed_state",
})
_FAILING_PARTS = 12
# Sensor classes whose step becomes "check the parts it names" when it names any: a status report from
# a device's own software. Smoke, gas, water and tamper alarms keep their safety steps whatever they list.
_PARTS_STEP_CLASSES = frozenset({"safety", "problem"})
_REPORTING_DOMAINS = ("binary_sensor", "lock", "alarm_control_panel", "siren", "vacuum", "lawn_mower", "cover", "valve")


def _watched(state: State) -> bool:
    """Whether this section reads the state at all: a problem or alarm sensor, or a device of a watched domain."""
    if state.domain != "binary_sensor":
        return state.domain in _REPORTING_DOMAINS
    device_class = state.attributes.get("device_class")
    return device_class == "problem" or device_class in _ALARM_CLASSES


def _reported(state: State) -> tuple[str, str, str] | None:
    """What a state says is wrong with its device, as (problem, severity, step), or None.

    A problem sensor's severity is left empty: it follows how long the sensor has been on.
    """
    if state.domain == "binary_sensor":
        if state.state != STATE_ON:
            return None
        device_class = state.attributes.get("device_class")
        if device_class == "problem":
            return ("problem_reported", "", "open_in_ha")
        return _ALARM_CLASSES.get(str(device_class))
    found = _FAULT_STATES.get((state.domain, state.state))
    if found is not None:
        return found
    if state.state in _PASSING_STATES.get(state.domain, ()):
        return ("state_stuck", "high", "clear_jam") if state.domain == "lock" else ("state_stuck", "medium", "device_visit")
    return None


async def problems(ctx: ScanContext) -> list[Finding]:
    """What devices report about themselves: faults, alarms, jams, errors and changes stuck partway.

    Devices hidden by a guardrail are read too, so the administrator hears of a jammed lock or a smoke alarm
    the agent may not see; their findings are kept from the agent.
    """
    reporting: list[tuple[State, tuple[str, str, str], bool]] = []
    for domain in _REPORTING_DOMAINS:
        for state in ctx.states(domain):
            if _watched(state):
                ctx.cover("problems").checked += 1
                if (found := _reported(state)) is not None:
                    reporting.append((state, found, False))
    for state in ctx.prohibited_states():
        if _watched(state) and (found := _reported(state)) is not None:
            reporting.append((state, found, True))
    # A restart resets last_changed, so how long a state has held comes from the recorder.
    history = await _significant_history(ctx, [state.entity_id for state, _, _ in reporting], _history_start(ctx))
    findings = []
    for state, (problem, severity, manual), hidden in reporting:
        rows = _history_rows(history.get(state.entity_id, []))
        first = _state_since(rows, state.state, state.last_changed)
        age = ctx.now - first
        if problem == "state_stuck" and age < _STUCK_AFTER:
            continue
        if problem == "problem_reported":
            severity = "high" if age > _DAY else "medium"
        params: dict[str, Any] = _aged(ctx, first, _reaches_back(ctx, state.entity_id, rows, first))
        if problem == "state_stuck":
            params["state"] = state.state
        evidence = _problem_context(ctx, state)
        if state.domain == "binary_sensor" and (parts := failing_parts(state)):
            evidence["failing_parts"] = parts
            if state.attributes.get("device_class") in _PARTS_STEP_CLASSES:
                manual = "check_reported_parts"
        findings.append(Finding(
            "problems", problem, severity, "entity", state.entity_id, state.name, params=params,
            area=ctx.area_name(state.entity_id), since=first.isoformat(), evidence=evidence,
            manual=manual, agent_hidden=hidden,
        ))
    return findings


def failing_parts(state: State) -> list[str]:
    """The checks a status sensor lists as failing, as "name: value", in the order it lists them.

    A problem or safety sensor that is on says only that something is wrong; one that lists its checks
    as attributes says which. Only text values from the failing set count.
    """
    parts = []
    for name, value in state.attributes.items():
        if name in _OWN_ATTRIBUTES or not isinstance(value, str):
            continue
        if value.strip().lower().replace(" ", "_") in _FAILING_VALUES:
            parts.append(f"{_excerpt(str(name), 60)}: {_excerpt(value.strip(), 40)}")
            if len(parts) == _FAILING_PARTS:
                break
    return parts


def _state_since(rows: list[tuple[datetime, str]], value: str, fallback: datetime) -> datetime:
    """When the newest unbroken run of ``value`` began; a restart's unavailable or unknown rows do not break it."""
    first = fallback
    for when, row in reversed(rows):
        if row == value:
            first = min(first, when)
        elif row not in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            break
    return first


def _problem_context(ctx: ScanContext, state: State) -> dict[str, Any]:
    """The integration and the device's other readings, since a problem sensor rarely says what is wrong."""
    entry = ctx.entry(state.entity_id)
    if entry is None:
        return {}
    owner = ctx.hass.config_entries.async_get_entry(entry.config_entry_id) if entry.config_entry_id else None
    evidence: dict[str, Any] = {"entry": owner.title or owner.domain} if owner is not None else {}
    if entry.device_id is None:
        return evidence
    readings = []
    for sibling in ctx.entities.entities.get_entries_for_device_id(entry.device_id):
        if sibling.entity_id == state.entity_id or sibling.domain not in ("sensor", "binary_sensor"):
            continue
        # The same scope as every reading the scan reports: never a Prohibited, excluded or unreadable entity.
        if (sibling.entity_id in ctx.prohibited or ctx.excluded_entity(sibling.entity_id)
                or not ctx.readable(sibling.entity_id)):
            continue
        other = ctx.hass.states.get(sibling.entity_id)
        if other is None or other.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            continue
        # A binary sensor counts only when it is another problem report, which reads as Problem or OK.
        if sibling.domain == "binary_sensor" and other.attributes.get("device_class") != "problem":
            continue
        readings.append({"entity_id": sibling.entity_id, "state": _excerpt(other.state, 80),
                         "unit": other.attributes.get("unit_of_measurement"), "domain": sibling.domain,
                         "device_class": other.attributes.get("device_class")})
        if len(readings) == _PROBLEM_READINGS:
            break
    if readings:
        evidence["readings"] = readings
    return evidence


def _empty_in(days: float) -> dict[str, Any]:
    """When a battery runs out, in whole days and exact hours: under a day reads in hours, not "0 days"."""
    return {"days": round(days), "hours": round(max(days, 0.0) * 24, 3)}


# Updates ------------------------------------------------------------------------------------

# Months a Core release may lag the newest before it is reported, and before it is High (Home
# Assistant supports a release for about six months).
CORE_BEHIND_MONTHS = 4
CORE_BEHIND_HIGH_MONTHS = 6


def _months_between(older: Any, newer: Any) -> int | None:
    first, second = outside_lookups.series(older), outside_lookups.series(newer)
    if first is None or second is None:
        return None
    return (second[0] * 12 + second[1]) - (first[0] * 12 + first[1])


def _core_behind_severity(months: int | None) -> str | None:
    if months is None or months < CORE_BEHIND_MONTHS:
        return None
    return "high" if months >= CORE_BEHIND_HIGH_MONTHS else "medium"


def _core_behind_by_calendar(ctx: ScanContext) -> Finding | None:
    """Core months behind the calendar, where no update entity offers Core's own update. A release
    comes out in the first week of its month, so a month counts from its eighth day."""
    installed = HA_VERSION
    now = ctx.now
    index = now.year * 12 + now.month - 1 - (1 if now.day < 8 else 0)
    months = _months_between(installed, f"{index // 12}.{index % 12 + 1}")
    ctx.cover("updates").checked += 1
    if (severity := _core_behind_severity(months)) is None:
        return None
    return Finding("updates", "core_behind", severity, "system", "core", "Home Assistant",
                   params={"months": months, "installed": installed}, manual="update_core")


async def updates(ctx: ScanContext) -> list[Finding]:
    """Pending updates, aged from when Phoenix first saw each version offered; Core's own months
    behind the newest release raise it, and without an update entity Core is aged by the calendar."""
    findings = []
    store = ctx.data.health_store
    core_offered = any(outside_lookups.is_core_update(ctx, state.entity_id) for state in ctx.hass.states.async_all("update"))
    if not core_offered and (behind := _core_behind_by_calendar(ctx)) is not None:
        findings.append(behind)
    for state in ctx.states("update"):
        ctx.cover("updates").checked += 1
        if state.state != STATE_ON:
            continue
        latest = str(state.attributes.get("latest_version") or "")
        first = parse_datetime(store.first_seen.setdefault(f"{state.entity_id}|{latest}", ctx.now.isoformat())) or ctx.now
        age_days = (ctx.now - first).days
        # The exact age too, so a version offered today reads in hours or minutes, not "0 days".
        age_hours = round((ctx.now - first).total_seconds() / 3600, 3)
        entry = ctx.entry(state.entity_id)
        device = ctx.devices.async_get(entry.device_id) if entry and entry.device_id else None
        firmware = (entry is not None and entry.platform == "esphome") or state.attributes.get("device_class") == "firmware"
        severity = "medium" if age_days > 90 else "low"
        months = None
        if outside_lookups.is_core_update(ctx, state.entity_id):
            months = _months_between(state.attributes.get("installed_version"), latest)
            if (lag := _core_behind_severity(months)) is not None:
                severity = min(severity, lag, key=SEVERITY_ORDER.__getitem__)
        finding = Finding(
            "updates", "firmware_pending" if firmware else "update_pending", severity,
            "entity", state.entity_id, str(state.attributes.get("title") or state.name),
            params={"installed": state.attributes.get("installed_version"), "latest": latest, "days": age_days,
                    "hours": age_hours},
            since=first.isoformat(), area=ctx.area_name(state.entity_id),
            evidence={"release_url": web_link(state.attributes.get("release_url"), schemes=("https", "http")),
                      "device": device.id if device else None,
                      **({"months_behind": months} if months is not None and months >= CORE_BEHIND_MONTHS else {})},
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

# The Supervisor's reboot request as a repair, which Core raises up to 2026.12. The host's waiting
# reboot is read from Core's system state instead (``_waiting_reboot``); the repair only dates it.
_REBOOT_REPAIR = ("hassio", "issue_system_reboot_required")
# Repairs that say Home Assistant waits for a restart: a store's restart after an install or update.
_RESTART_REPAIR_DOMAINS = frozenset({"marketplace", "hacs"})
# Where the Health store remembers when the host first waited for a reboot.
_REBOOT_SEEN = "host_reboot"


_CLAIMED = "claimed_repairs"


def _claim_repair(ctx: ScanContext, domain: str, issue_id: str) -> None:
    """A repair a section already reported from Home Assistant's own data (Core's issue names): the
    repairs section, which runs later, leaves it out so one problem is one finding."""
    ctx.shared.setdefault(_CLAIMED, set()).add((domain, issue_id))


def _waits_for_restart(issue: Any) -> bool:
    return issue.domain in _RESTART_REPAIR_DOMAINS and str(issue.translation_key) == "restart_required"


def _waiting_reboot(ctx: ScanContext, issues: list[Any]) -> Finding | None:
    """The host waiting for a reboot the Supervisor asked for, from Core's system state.

    Core mirrors the Supervisor's request into ``host_reboot_required`` from 2026.11 and stops raising
    a repair for it in 2027.1. The repair, while there is one, dates the wait; otherwise the Health
    store does, from the first scan that saw it. One an administrator put off in Home Assistant is
    left alone, like a dismissed repair. News today, a problem once a day has gone by.
    """
    store = ctx.data.health_store
    state = system_state.async_get(ctx.hass)
    if not state.host_reboot_required:
        store.first_seen.pop(_REBOOT_SEEN, None)
        return None
    ctx.cover("repairs").checked += 1
    if state.host_reboot_dismissed:
        return None
    dated = [issue.created for issue in issues if (issue.domain, issue.translation_key) == _REBOOT_REPAIR and issue.created]
    since = min(dated) if dated else parse_datetime(store.first_seen.setdefault(_REBOOT_SEEN, ctx.now.isoformat())) or ctx.now
    waited = ctx.now - since
    return Finding("repairs", "host_reboot_waiting", "medium" if waited > _DAY else "low", "system", "host_reboot",
                   "Home Assistant", params={"hours": _hours(waited)}, since=since.isoformat(), manual="reboot_host")


async def repairs(ctx: ScanContext) -> list[Finding]:
    """Active Home Assistant repair issues; statistics ones are left to the statistics section, and
    other health scanners' repairs are never reported (HEALTH_SECOND_HAND_DOMAINS)."""
    registry = ir.async_get(ctx.hass)
    hidden = registry.async_is_hidden
    findings = []
    # Home Assistant's own English title and description; the report shows them in the reader's language.
    strings = await async_issue_strings(ctx.hass, "en", (issue.domain for issue in registry.issues.values()))
    # Store removals and alerts are the Security Checkup's notices while that section runs; else they stay here.
    notices_run = ctx.settings.security_enabled and ctx.settings.sections.get("notices", True)
    if (reboot := _waiting_reboot(ctx, list(registry.issues.values()))) is not None:
        findings.append(reboot)
    for issue in registry.issues.values():
        if not issue.active or issue.dismissed_version is not None or hidden(issue):
            continue
        # The host's waiting reboot is its own finding, read from Core's system state.
        if (issue.domain, issue.translation_key) == _REBOOT_REPAIR:
            continue
        if issue.domain in HEALTH_SECOND_HAND_DOMAINS or (issue.domain, issue.issue_id) in ctx.shared.get(_CLAIMED, ()):
            continue
        if notices_run and notice_checks.notice_kind(issue) is not None:
            continue
        if issue.domain == "sensor" and issue.translation_key in _STATISTICS_REPAIR_ISSUES:
            continue
        # Many integrations name the issue's config entry from 2026.12; others leave it None.
        entry_id = issue.config_entry_id
        owner = ctx.hass.config_entries.async_get_entry(entry_id) if isinstance(entry_id, str) else None
        if ctx.excluded_integration(issue.domain) or (owner is not None and ctx.excluded_integration(owner.domain)):
            ctx.cover("repairs").excluded += 1
            continue
        ctx.cover("repairs").checked += 1
        severity = {"critical": "high", "error": "high", "warning": "medium"}.get(str(issue.severity), "low")
        if _waits_for_restart(issue):
            # A restart or reboot left waiting: news today, a problem once a day has gone by.
            waited = ctx.now - issue.created if issue.created else timedelta(0)
            severity = "medium" if waited > _DAY else "low"
        placeholders = {key: _safe_repair_text(value, ctx.key, ctx.hass)
                        for key, value in (issue.translation_placeholders or {}).items()}
        title, description = issue_text(strings, issue.domain, issue.translation_key, placeholders)
        whole_title, whole_description = issue_text(strings, issue.domain, issue.translation_key,
                                                    issue.translation_placeholders or {}, bounded=False)
        finding = Finding(
            "repairs", "repair_open", severity, "repair", f"{issue.domain}.{issue.issue_id}",
            title or f"{issue.domain}: {issue.translation_key or issue.issue_id}",
            params={"domain": issue.domain, "translation_key": issue.translation_key, "placeholders": placeholders},
            evidence={"description": description} if description else {},
            since=issue.created.isoformat() if issue.created else None,
            agent_hidden=ctx.hidden_integration(issue.domain) or (owner is not None and ctx.hidden_entry(owner.entry_id)),
            panel={key: value for key, value in (("name", whole_title), ("description", whole_description),
                                                 ("actions", repair_actions(issue.translation_placeholders))) if value},
        )
        if issue.created:
            finding.params["hours"] = _hours(ctx.now - issue.created)
        if owner is not None:
            # The integration entry the issue is about, so the report groups it there.
            finding.params["entry_id"] = owner.entry_id
            finding.evidence["entry"] = _safe_repair_text(owner.title or owner.domain, ctx.key, ctx.hass)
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
    """Statistics Home Assistant's own check reports, with the repair each one takes, then energy use the
    Energy dashboard does not show (health/energy_checks.py)."""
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
    return findings + await find_energy_gaps(ctx)


# Automations --------------------------------------------------------------------------------

# A trigger sensor counts as still reporting when it, or another entity of its device, reported this recently.
TRIGGER_REPORTING_DAYS = 7
# Triggers fired by a sensor's own changes: an automation on these waits for the sensor, not for the clock.
_SENSOR_TRIGGERS = frozenset({"state", "numeric_state", "device"})
# Triggers that fire on their own every day; a time trigger only when every time it names is fixed.
_SCHEDULE_TRIGGERS = frozenset({"sun", "time_pattern"})
_FIXED_TIME = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")


def _scheduled(trigger: dict[str, Any]) -> bool:
    """Whether a trigger fires on a schedule of its own: sunrise or sunset, a time pattern, or fixed times."""
    kind = str(trigger.get("trigger", trigger.get("platform")))
    if kind in _SCHEDULE_TRIGGERS:
        return True
    at = trigger.get("at")
    times = [at] if isinstance(at, str) else at if isinstance(at, list) else []
    return kind == "time" and bool(times) and all(isinstance(item, str) and _FIXED_TIME.match(item) for item in times)


def _trigger_entities(ctx: ScanContext, trigger: dict[str, Any]) -> list[str] | None:
    """The entities one sensor trigger watches, or None for a trigger with no sensor to check."""
    if str(trigger.get("trigger", trigger.get("platform"))) not in _SENSOR_TRIGGERS:
        return None
    raw = trigger.get("entity_id")
    ids = [raw] if isinstance(raw, str) else [item for item in raw if isinstance(item, str)] if isinstance(raw, list) else []
    # Device triggers may name the entity by its registry id rather than its entity ID.
    resolved = [er.async_resolve_entity_id(ctx.entities, item) or item for item in ids]
    if not resolved and isinstance(trigger.get("device_id"), str):
        resolved = [entry.entity_id for entry in er.async_entries_for_device(ctx.entities, trigger["device_id"])]
    return resolved or None


def _reporting(ctx: ScanContext, entity_id: str) -> bool:
    """Whether this entity, or any entity of its device, reported within TRIGGER_REPORTING_DAYS: a door
    contact that never changes still sends its battery or link quality."""
    since = ctx.now - timedelta(days=TRIGGER_REPORTING_DAYS)
    entry = ctx.entry(entity_id)
    family = [row.entity_id for row in er.async_entries_for_device(ctx.entities, entry.device_id)] \
        if entry is not None and entry.device_id else [entity_id]
    return any((state := ctx.hass.states.get(item)) is not None and state.last_reported >= since for item in family)


def _idle_triggers(ctx: ScanContext, cfg: dict[str, Any] | None) -> tuple[str, list[str]]:
    """What an idle automation's triggers say: ("waiting", []) when every one is a sensor that is up and
    still reporting, or a schedule held back by the automation's conditions, so it waits for a rare event;
    ("down", sensors) when a trigger sensor is unavailable, so it cannot run; ("unknown", []) otherwise,
    when the trigger is a template, an event, a time read from an entity, a schedule with no condition to
    hold it, or a sensor the grant cannot read or no longer exists (broken references report those).

    Home Assistant marks an automation triggered only once its conditions pass, so one that fires each
    sunset and finds the door shut looks idle while it works."""
    raw = (cfg or {}).get("triggers", (cfg or {}).get("trigger"))
    triggers = [raw] if isinstance(raw, dict) else [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    if not triggers:
        return "unknown", []
    conditions = (cfg or {}).get("conditions", (cfg or {}).get("condition"))
    watched: list[str] = []
    for trigger in triggers:
        if _scheduled(trigger):
            if not conditions:
                return "unknown", []
            continue
        entities = _trigger_entities(ctx, trigger)
        if entities is None:
            return "unknown", []
        watched.extend(entities)
    down: list[str] = []
    for entity_id in dict.fromkeys(watched):
        state = ctx.hass.states.get(entity_id)
        if state is None or entity_id in ctx.prohibited or not ctx.readable(entity_id):
            return "unknown", []
        if state.state in (STATE_UNAVAILABLE, STATE_UNKNOWN):
            down.append(entity_id)
        elif not _reporting(ctx, entity_id):
            return "unknown", []
    return ("down", down) if down else ("waiting", [])


async def automations(ctx: ScanContext) -> list[Finding]:
    """Automations and scripts that fail, never ran, or have gone idle.

    An idle automation whose every trigger is a sensor that is up and still reporting, or a schedule its
    conditions hold back, is waiting for something rare (a door that seldom opens, or is seldom left open
    at sunset) and is not reported. One whose trigger sensor is
    unavailable cannot run, and that sensor is named instead.
    """
    findings: list[Finding] = []
    await _restore_saved_traces(ctx.hass)
    result, _outcome, _resource = _trace_overview(ctx.key, ctx.hass)
    try:
        overview = json.loads(result["content"][0]["text"])
    except (KeyError, IndexError, TypeError, ValueError):
        ctx.could_not_check("automations")
        overview = {}
    failing: dict[str, dict[str, Any]] = {}
    week = ctx.now - timedelta(days=7)
    for row in overview.get("items", []):
        errors = row.get("errors") or []
        # Only errors since the last run that finished cleanly: one it got over is no failure now.
        last_ok = parse_datetime(str(row.get("last_ok") or ""))
        recent = [error for error in errors
                  if (started := parse_datetime(str(error.get("start") or "")) or ctx.now) >= week
                  and (last_ok is None or started > last_ok)]
        if recent:
            failing[row["entity_id"]] = {"count": len(recent), "last": recent[0]}
    idle_days = ctx.settings.automation_idle_days
    configs: dict[str, dict[str, Any]] | None = None
    for state in [*ctx.states("automation"), *ctx.states("script")]:
        ctx.cover("automations").checked += 1
        is_automation = state.domain == "automation"
        tool = "edit_automation" if is_automation else "edit_script"
        target = state.attributes.get("id") if is_automation else state.object_id
        fix = {"kind": tool, "tool": tool, "target": str(target)} if target else None
        if state.entity_id in failing:
            info = failing[state.entity_id]
            evidence = {"last_error": info["last"]}
            script = failed_in(ctx.hass, state.entity_id, str(info["last"].get("run_id")),
                               lambda entity_id: ctx.shown_state(entity_id) is not None)
            if script is not None:
                # The fault is in that script, which has its own finding and fix.
                evidence["failed_in"] = script
            findings.append(Finding(
                "automations", "automation_failing", "high" if is_automation else "medium", state.domain,
                state.entity_id, state.name, params={"count": info["count"]},
                evidence=evidence, fix=fix, manual=None if fix else "open_in_ha",
            ))
            continue
        if not is_automation or state.state != STATE_ON:
            continue
        entry = ctx.entry(state.entity_id)
        created = entry.created_at if entry is not None else None
        last = parse_datetime(str(state.attributes.get("last_triggered") or ""))
        if last is None and created is not None and ctx.now - created > timedelta(days=30):
            # Entities older than the registry's creation dates carry the Unix epoch instead: their age is unknown
            # (HA-COUPLING POINT: the date the entity registry's 1.15 migration gives existing entries).
            known_age = created.timestamp() > 0
            findings.append(Finding(
                "automations", "automation_never_triggered", "medium", "automation", state.entity_id,
                state.name, params={"days": (ctx.now - created).days} if known_age else {}, manual="open_in_ha",
            ))
        elif last is not None and idle_days and ctx.now - last > timedelta(days=idle_days):
            if configs is None:
                # Read once, and only when an automation has gone idle: it reads the YAML, off the loop.
                entries, _gaps = await ctx.hass.async_add_executor_job(_domain_entries, ctx.hass, "automation")
                configs = {str(cfg["id"]): cfg for cfg in entries if isinstance(cfg, dict) and cfg.get("id")}
            verdict, down = _idle_triggers(ctx, configs.get(str(state.attributes.get("id"))))
            if verdict == "waiting":
                continue
            if verdict == "down":
                names = [sensor.name for eid in down if (sensor := ctx.hass.states.get(eid)) is not None]
                # The sensor needs the fix, not the automation.
                findings.append(Finding(
                    "automations", "automation_trigger_down", "medium", "automation", state.entity_id, state.name,
                    params={"trigger": names[0] if names else down[0]}, since=last.isoformat(),
                    # By entity ID, so the panel links each one and shows its name.
                    evidence={"triggers_down": down}, manual="device_visit",
                ))
                continue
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


# Words a renamed or re-paired entity gains without becoming a different thing: the radio or integration
# it moved to, a number, new or old. Any other added word (power, child_lock) names another entity of the
# device, so that candidate is less likely.
_VARIANT_WORDS = frozenset({
    "zb", "z2m", "zigbee", "zha", "zwave", "zw", "matter", "thread", "wifi", "wlan", "tuya", "esp",
    "esphome", "ble", "bt", "new", "old",
})
_MAX_LIKELY = 3
_MAX_LESS_LIKELY = 5
# Domains that can stand in for one another: a switch re-paired as a light, a reading become a binary sensor.
# Any other domain stands only for itself, so a switch is never offered an update, a button or an automation.
_COMPATIBLE_DOMAINS = (
    frozenset({"switch", "light", "fan", "input_boolean", "siren"}),
    frozenset({"sensor", "binary_sensor"}),
    frozenset({"script", "scene"}),
    frozenset({"cover", "valve"}),
    frozenset({"input_number", "number"}),
    frozenset({"input_select", "select"}),
    frozenset({"input_button", "button"}),
    frozenset({"input_text", "text"}),
)


def _compatible(domain: str) -> frozenset[str]:
    return next((group for group in _COMPATIBLE_DOMAINS if domain in group), frozenset({domain}))


def _variant(word: str, domain: str) -> bool:
    return word in _VARIANT_WORDS or word.isdigit() or word == domain or (word[:1] == "v" and word[1:].isdigit())


def _added_words(words: list[str], wanted: list[str]) -> list[str] | None:
    """The words a candidate id adds to the wanted ones, or None when it lacks one of them."""
    extra = list(words)
    for word in wanted:
        if word not in extra:
            return None
        extra.remove(word)
    return extra


def _replacement_pool(ctx: ScanContext) -> list[tuple[str, str, list[str]]]:
    """Every readable live entity no exclusion covers, as (entity ID, domain, the words of its object
    id), read once a scan: a candidate travels to the review model."""
    return [(state.entity_id, state.domain, [word for word in state.object_id.split("_") if word])
            for state in ctx.hass.states.async_all()
            if state.entity_id not in ctx.prohibited and not ctx.excluded_entity(state.entity_id)
            and ctx.readable(state.entity_id)]


def _replacements(pool: list[tuple[str, str, list[str]]], missing: str) -> dict[str, list[str]]:
    """Live entities that may stand in for a missing one, by the words of their ids, fewest feature words first.

    Likely: the same domain, every missing word, only variant words added (switch.garden_pump_zb). Less likely:
    a feature word added, a compatible domain, or for a reading the device's leading words. No shared word, no match.
    """
    domain, _, object_id = missing.partition(".")
    words_of_missing = [word for word in object_id.split("_") if word]
    # A variant word of the missing id itself (light.porch_old) need not carry over either.
    wanted = [word for word in words_of_missing if not _variant(word, domain)] or words_of_missing
    # The device's own words: the leading ones, at least two and at least half of the id.
    stems = [wanted[:size] for size in range(len(wanted) - 1, max(2, (len(wanted) + 1) // 2) - 1, -1)]
    likely: list[tuple[int, str]] = []
    full: list[tuple[int, bool, int, str]] = []
    stem: list[tuple[int, bool, int, str]] = []
    compatible = _compatible(domain)
    for entity_id, candidate_domain, words in pool:
        if entity_id == missing or candidate_domain not in compatible:
            continue
        extra = _added_words(words, wanted)
        if extra is None:
            if candidate_domain == domain and "".join(words) == "".join(words_of_missing):
                likely.append((0, entity_id))
            elif (extra := next((found for prefix in stems if (found := _added_words(words, prefix)) is not None),
                                None)) is not None:
                features = sum(not _variant(word, candidate_domain) for word in extra)
                stem.append((features, candidate_domain != domain, len(extra), entity_id))
            continue
        features = sum(not _variant(word, domain) for word in extra)
        if candidate_domain == domain and not features:
            likely.append((len(extra), entity_id))
        else:
            full.append((features, candidate_domain != domain, len(extra), entity_id))
    # Every word kept outranks the device's words alone.
    less = sorted(full) + sorted(stem)
    return {"likely": [entity_id for _, entity_id in sorted(likely)[:_MAX_LIKELY]],
            "less_likely": [item[-1] for item in less[:_MAX_LESS_LIKELY]]}


async def references(ctx: ScanContext, call: Callable[[str, dict], Awaitable[dict]]) -> list[Finding]:
    """Automations, scripts, scenes, groups, helpers and dashboards that point at entities that are gone,
    then the other references health/reference_checks.py finds.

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
    pool = _replacement_pool(ctx) if holders else []
    matched: dict[str, dict[str, list[str]]] = {}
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
        # When Home Assistant removed each, where it kept a record: a light removed today likely wants a new
        # one, one removed two years ago is a left-over.
        if removed := {gone: when for gone in missing[:_MAX_REFERENCE_LIST] if (when := ctx.removed_at(gone))}:
            evidence["removed"] = removed
        replacements = []
        for gone in missing[:_MAX_REFERENCE_LIST]:
            found = matched.setdefault(gone, _replacements(pool, gone))
            if found["likely"] or found["less_likely"]:
                replacements.append({"missing": gone, **found})
        if replacements:
            evidence["replacements"] = replacements
        fix: dict[str, Any] | None = None
        manual: str | None = None
        if kind == "dashboard":
            if item["all_paths"] and item["custom_paths"] == item["all_paths"]:
                problem = "references_possibly_broken"
            evidence["card_paths"] = [dashboard_path(path) for path in item["paths"][:_MAX_REFERENCE_LIST]]
            try:
                config = await async_get_lovelace_config(ctx.hass, None if ident == "lovelace" else ident)
            except WsDispatchError:
                config = None
            if locations := [place for path in item["paths"][:_MAX_REFERENCE_LIST]
                             if (place := card_location(config, ident, path)) is not None]:
                evidence["card_locations"] = locations
            yaml_mode, yaml_file = lovelace_yaml_file(ctx.hass, None if ident == "lovelace" else ident)
            if yaml_mode:
                # patch_dashboard writes only stored dashboards: this one is its YAML file's to change.
                manual = "yaml_edit"
                if yaml_file:
                    evidence["file"] = yaml_file
            elif item["paths"]:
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
            elif stored is not None and await writable_by_grant(ctx, kind, ident):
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
    return findings + await find_more_references(ctx)


async def templates(ctx: ScanContext) -> list[Finding]:
    """Template mistakes Home Assistant accepts silently (health/template_checks.py)."""
    return await find_template_mistakes(ctx)


# Logs ---------------------------------------------------------------------------------------

def _excerpt(text: str, chars: int) -> str:
    """The start of a log message, cut at a space so an address is never cut in half, which would keep
    part of it out of reach of the masking a model outside the home reads it with."""
    if len(text) <= chars:
        return text
    cut = text[:chars]
    return cut.rsplit(" ", 1)[0] if " " in cut else cut


# Home Assistant's own setup, loader and blocking call lines name the integration they are about in the message.
_SETUP_SUBJECT = re.compile(
    r"Setup failed for (?:custom integration )?'(?P<a>[a-z0-9_]+)"
    r"|Unable to set up dependencies of '(?P<b>[a-z0-9_]+)'"
    r"|Unable to prepare setup for platform '(?P<c>[a-z0-9_]+)\."
    r"|Error during setup of component (?P<d>[a-z0-9_]+)"
    r"|Error setting up entry .* for (?P<e>[a-z0-9_]+)$"
    r"|custom_components/(?P<f>[a-z0-9_]+)/manifest\.json"
    r"|Detected that (?:custom )?integration '(?P<g>[a-z0-9_]+)'"
    r"|Integration '(?P<h>[a-z0-9_]+)' not found"
    r"|inside the event loop by (?:custom )?integration '(?P<i>[a-z0-9_]+)'"
    r"|Detected blocking call to .*?custom_components/(?P<j>[a-z0-9_]+)/")
_SETUP_LOGGERS = ("homeassistant.setup", "homeassistant.loader", "homeassistant.config_entries",
                  "homeassistant.helpers.frame", "homeassistant.helpers.translation", "homeassistant.util.loop")


def _integration_of(logger: str, message: str = "") -> str:
    """The integration a log line is about: its logger's, or the one a setup line names."""
    if logger in _SETUP_LOGGERS and (match := _SETUP_SUBJECT.search(message)):
        return next(value for value in match.groupdict().values() if value)
    for prefix in ("homeassistant.components.", "custom_components."):
        if logger.startswith(prefix):
            return logger[len(prefix):].split(".", 1)[0]
    return logger.split(".", 1)[0] or "unknown"


def _bucket_parts(bucket: dict[str, Any]) -> list[tuple[str, list[str]]]:
    """A log bucket's messages by the integration each names, in the bucket's order.

    Home Assistant merges lines with the same logger, source line and root cause into one bucket, so
    one bucket of setup failures can hold the lines of several integrations.
    """
    logger = str(bucket.get("logger") or "")
    messages = bucket.get("messages") or bucket.get("message") or []
    messages = [str(message) for message in messages] if isinstance(messages, list) else [str(messages)]
    parts: dict[str, list[str]] = {}
    for message in messages or [""]:
        parts.setdefault(_integration_of(logger, message), []).append(message)
    return list(parts.items())


async def logs(ctx: ScanContext, call: Callable[[str, dict], Awaitable[dict]]) -> list[Finding]:
    """Log hotspots grouped by integration, plus a recorded crash.

    A bucket whose lines name several integrations counts toward each; each is credited with its own
    distinct lines, a lower bound, since the bucket's count is not kept per line.
    """
    body = await call("get_logs", {"limit": _LOG_LIMIT})
    grouped: dict[str, dict[str, Any]] = {}
    events: list[dict[str, Any]] = []
    for bucket in body.get("entries", body.get("items", [])) or []:
        if not isinstance(bucket, dict):
            continue
        parts = _bucket_parts(bucket)
        total = int(bucket.get("occurrences") or 1)
        for index, (integration, messages) in enumerate(parts):
            # An excluded integration's lines reach neither a finding nor the reviewer's home events.
            if ctx.excluded_integration(integration):
                continue
            count = total if len(parts) == 1 else len(messages)
            if len(events) < _LOG_EVENTS:
                # When each problem happened, so a reviewer can line an outage up with it.
                events.append({key: bucket.get(key) for key in ("logger", "level", "first_occurred", "latest_occurred")}
                              | {"occurrences": count, "message": _excerpt(messages[0], 200)})
            group = grouped.setdefault(integration, {"errors": 0, "warnings": 0, "samples": [], "paired": True})
            group["errors" if str(bucket.get("level")).upper() in ("ERROR", "CRITICAL") else "warnings"] += count
            if len(group["samples"]) < 3:
                group["samples"].append(_excerpt(messages[0], 300))
                # The unscrubbed copy holds each bucket's first line only, so a later part cannot pair with it.
                group["paired"] = group["paired"] and index == 0
    findings = []
    for integration, group in grouped.items():
        ctx.cover("logs").checked += 1
        if group["errors"]:
            severity = "high" if group["errors"] >= 100 else "medium"
            problem = "log_errors"
        elif group["warnings"]:
            severity, problem = "low", "log_warnings"
        else:
            continue
        findings.append(Finding(
            "logs", problem, severity, "logger", integration, integration,
            params={"errors": group["errors"], "warnings": group["warnings"]},
            evidence={"samples": group["samples"]}, manual="open_in_ha",
        ))
    ctx.shared["log_events"] = events
    # The same lines unscrubbed, for the administrator's panel only: paired with the scrubbed samples one for one,
    # and kept only where they pair up, so a line never shows beside another's place.
    whole = _whole_samples(ctx.hass, _LOG_LIMIT)
    for finding in findings:
        if grouped[finding.object_id]["paired"]:
            _keep_whole(finding, "samples", whole.get(finding.object_id))
    # An integration that started slowly carries its own log lines, for the reviewer to say why.
    for integration, slow in ctx.shared.get("slow_starts", {}).items():
        if (logged := grouped.get(integration)) is not None and logged["samples"]:
            slow.evidence["samples"] = logged["samples"]
            if logged["paired"]:
                _keep_whole(slow, "samples", whole.get(integration))
    fault = await call("get_logs", {"source": "fault_log", "limit": 1})
    if fault.get("crash_recorded"):
        crash = _crash(ctx, fault)
        snapshot = await ctx.hass.async_add_executor_job(read_fault_snapshot, ctx.hass.config.config_dir)
        _keep_whole(crash, "frames", _crash_frames(_newest_dump(snapshot.text)))
        findings.append(crash)
    return findings


def _whole_samples(hass: HomeAssistant, limit: int) -> dict[str, list[str]]:
    """Each integration's first log lines unscrubbed, grouped as the logs section groups the scrubbed ones."""
    out: dict[str, list[str]] = {}
    for logger, message in raw_log_messages(hass, limit):
        samples = out.setdefault(_integration_of(logger, message), [])
        if len(samples) < 3:
            samples.append(_excerpt(message, 300))
    return out


def _keep_whole(finding: Finding, key: str, whole: list[str] | None) -> None:
    """Keep an evidence list's unscrubbed lines in the finding's panel copy, when they pair with the stored ones."""
    stored = finding.evidence.get(key)
    if not whole or not isinstance(stored, list) or len(whole) != len(stored) or whole == stored:
        return
    finding.panel.setdefault("evidence", {})[key] = whole


def _newest_dump(text: str) -> str:
    """The last crash dump in the fault log, where the newest is written."""
    starts = [match.start() for match in _DUMP_HEADER.finditer(text)]
    return text[starts[-1]:] if starts else ""


def _crash_frames(dump: str) -> list[str]:
    """The crashing thread's frames, as ``_crash`` takes them from the scrubbed dump."""
    current = _CRASH_THREAD.search(dump)
    return [line.strip() for line in (current.group(1).splitlines() if current else []) if line.strip()][:_CRASH_FRAMES]


def _crash(ctx: ScanContext, fault: dict[str, Any]) -> Finding:
    """The newest crash dump: what went wrong, when, and where the crashing thread was."""
    entries = fault.get("entries") or []
    text = str(entries[0].get("text") or "") if entries and isinstance(entries[0], dict) else ""
    header = text.split("\n", 1)[0].strip()
    error = header.removeprefix("Fatal Python error:").strip() if header.startswith("Fatal Python error:") else header
    frames = _crash_frames(text)
    params: dict[str, Any] = {"error": _excerpt(error, 120) if error else None, "count": int(fault.get("total") or 1)}
    written = parse_datetime(str((fault.get("source") or {}).get("written") or ""))
    if written is not None:
        params["written"] = written.isoformat()
    # Home Assistant keeps every dump until the file is deleted, so an old crash stays a finding: Medium once a week old.
    severity = "medium" if written is not None and ctx.now - written > _WEEK else "high"
    return Finding("logs", "crash_recorded", severity, "system", "fault_log", "Home Assistant", params=params,
                   evidence={"frames": frames} if frames else {}, manual="delete_crash_log")


# Control paths ------------------------------------------------------------------------------

async def control(ctx: ScanContext) -> list[Finding]:
    """Map which automations drive each device; the Health model judges the shared ones after the scan."""
    ctx.shared["control"] = await control_map(ctx)
    return []


# Tidy-ups --------------------------------------------------------------------------------

async def tidy(ctx: ScanContext) -> list[Finding]:
    """Devices with no area, sensors with a unit but no device class, unused helpers and scripts, a
    default theme that no longer exists, custom integrations and blueprints nothing uses, and entities
    Assist cannot tell apart by name."""
    return (_runnable_removals(ctx, await find_tidy_ups(ctx)) + await find_unused(ctx) + await theme.themes(ctx)
            + await find_unused_code(ctx) + await shared_names(ctx))


def _runnable_removals(ctx: ScanContext, findings: list[Finding]) -> list[Finding]:
    """Leave a device removal to Home Assistant where the guardrails refuse it: a device with no
    entity is judged by its own guardrail, and remove_device applies the same test."""
    data = ctx.data
    for finding in findings:
        if (finding.fix and finding.fix.get("kind") == "device_remove"
                and unresolved_context_refused(data, finding.object_id)):
            finding.fix, finding.manual = None, "remove_in_ha"
    return findings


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
    """Known vulnerabilities in custom integrations' packages, asked of OSV, and custom integrations
    installed by hand that the HACS removed list names; Core release posts are read by the update
    review while this section is on."""
    return [*await outside_lookups.vulnerable_packages(ctx, security.reachable_from_outside(ctx.hass)),
            *await notice_checks.removed_integrations(ctx)]


async def notices(ctx: ScanContext) -> list[Finding]:
    """Security Checkup: integrations the store removed, and Home Assistant's alerts about integrations."""
    return await notice_checks.notices(ctx)


async def apps(ctx: ScanContext) -> list[Finding]:
    """Security Checkup: what each installed app is allowed to do."""
    return await app_checks.apps(ctx)


async def core_changes(ctx: ScanContext) -> list[Finding]:
    """Security Checkup: custom integrations that replace parts of Home Assistant, and code its pages
    load from another site."""
    return [*await core_change_checks.core_changes(ctx, security.reachable_from_outside(ctx.hass)),
            *await frontend_code.remote_code(ctx)]


async def phoenix(ctx: ScanContext) -> list[Finding]:
    """Idle Phoenix keys and OAuth sign-ins, and pass-through keys that never expire."""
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
    chatty: dict[str, Finding] = {}
    for entity_id, count in busy:
        ctx.cover("database").checked += 1
        per_day = int(count / days)
        state = ctx.hass.states.get(entity_id)
        chatty[entity_id] = Finding(
            "database", "entity_chatty", "medium" if per_day >= 10 * _NOISE_PER_DAY else "low", "entity",
            entity_id, state.name if state else entity_id,
            params={"per_day": per_day, "keeps_statistics": entity_id in metadata},
            area=ctx.area_name(entity_id), manual="yaml_edit",
        )
        findings.append(chatty[entity_id])
    findings += _heavy_entities(ctx, await _database_usage(ctx), chatty)
    return findings


async def _database_usage(ctx: ScanContext) -> dict[str, Any] | None:
    """Core's database usage report: the last one if Core still keeps it, else one it computes now.

    Core 2026.12 keeps a report for an hour. Computing one reads the whole database, so the scan
    waits a bounded time; a report still running when that ends is kept by Core for the next scan.
    Older Core has no report, which is not a check missed; one that times out or is refused during a
    migration is.
    """
    try:
        usage = await async_ws_command(ctx.hass, "recorder/database_usage", {})
        if usage is None:
            async with asyncio.timeout(HEALTH_DATABASE_USAGE_SECONDS):
                usage = await async_ws_command(ctx.hass, "recorder/database_usage", {"refresh": True})
    except WsCommandNotDispatchedError:  # no such command on this Core
        return None
    except (TimeoutError, WsDispatchError):
        ctx.could_not_check("database")
        return None
    return usage if isinstance(usage, dict) else None


def _heavy_entities(ctx: ScanContext, usage: dict[str, Any] | None, chatty: dict[str, Finding]) -> list[Finding]:
    """Entities whose states and attributes take a large share of the database, largest first.

    Only entities the grant reads are named; the rest of the database is the share no finding
    names. A chatty entity carries its size on its own finding instead of a second one. Byte
    figures are approximate on MySQL and MariaDB and missing on an engine that cannot report
    table sizes, where nothing is reported.
    """
    total = (usage or {}).get("total_bytes") or 0
    if not usage or total <= 0:
        return []
    sized = []
    for row in usage.get("entities") or []:
        entity_id = row.get("entity_id")
        states_bytes, attributes_bytes = row.get("states_bytes"), row.get("attributes_bytes")
        if not isinstance(entity_id, str) or states_bytes is None or attributes_bytes is None:
            continue
        if entity_id in ctx.prohibited or ctx.excluded_entity(entity_id):
            continue
        if ctx.hass.states.get(entity_id) is not None and not ctx.readable(entity_id):
            continue
        size = states_bytes + attributes_bytes
        sized.append((entity_id, size, row))
    sized.sort(key=lambda item: -item[1])
    findings: list[Finding] = []
    for entity_id, size, row in sized[:HEALTH_HEAVY_ENTITY_MAX]:
        megabytes, percent = size / 1024**2, size / total * 100
        if megabytes < HEALTH_HEAVY_ENTITY_MEGABYTES or percent < HEALTH_HEAVY_ENTITY_PERCENT:
            break
        params = {"megabytes": round(megabytes), "percent": round(percent)}
        evidence = {"states": row.get("states"),
                    "attributes_megabytes": round(row["attributes_bytes"] / 1024**2, 1)}
        if (finding := chatty.get(entity_id)) is not None:
            finding.params |= params
            finding.evidence |= evidence
            continue
        state = ctx.hass.states.get(entity_id)
        findings.append(Finding(
            "database", "entity_heavy", "medium" if percent >= HEALTH_HEAVY_ENTITY_MEDIUM_PERCENT else "low",
            "entity", entity_id, state.name if state else entity_id, params=params, evidence=evidence,
            area=ctx.area_name(entity_id), manual="yaml_edit",
        ))
    return findings


# System -------------------------------------------------------------------------------------

# A listed backup this much older than the recorded automatic one is not that backup.
_BACKUP_LIST_SLACK = timedelta(hours=1)
# Backup locations on the Home Assistant server itself: with the Supervisor, and without it.
_ON_SERVER_BACKUP_LOCATIONS = frozenset({"hassio.local", "backup.local"})
# The step for an old or missing backup, by how automatic backups are set up.
_BACKUP_STEPS = {"not_set_up": "backup_set_up", "off": "backup_turn_on", "scheduled": "backup_check_schedule"}


async def system(ctx: ScanContext) -> list[Finding]:
    """Disk space and wear, database size, under-voltage, backup age, memory, processor and heat."""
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
    size = await _database_megabytes(ctx)
    backups = await _newest_backup(hass)
    forecast = await host_checks.disk_forecast(ctx, free)
    if severity:
        # What takes the space, so the advice can be concrete, and when it fills at today's rate.
        taken: dict[str, Any] = {} if size is None else {"database_megabytes": round(size)}
        if backups is not None and backups[2]:
            taken["local_backups_megabytes"] = round(backups[2] / 1024**2)
        if forecast is not None:
            taken["full_in_days"] = round(forecast[1])
        findings.append(Finding("system", "disk_low", severity, "system", "disk", "Disk",
                                params={"free_gb": round(free_gb, 1), "free_percent": round(free_pct, 1)},
                                evidence=taken, manual="free_space"))
    elif forecast is not None and forecast[1] <= host_checks.FILLING_DAYS:
        findings.append(Finding("system", "disk_filling", "medium" if forecast[1] <= host_checks.FILLING_SOON_DAYS else "low",
                                "system", "disk", "Disk", params={"days": round(forecast[1])},
                                evidence={"entity_id": forecast[0], "free_gb": round(free_gb, 1)}, manual="free_space"))
    if size is not None:
        limit = 1000 + 2.5 * len(hass.states.async_entity_ids())
        if size > limit:
            findings.append(Finding(
                "system", "database_large", "high" if size > 2.5 * limit else "medium", "system", "database",
                "Database", params={"megabytes": round(size), "limit": round(limit)},
                evidence=_recorder_retention(hass), manual="yaml_edit"))
    for entry in ctx.entities.entities.values():
        if entry.platform == "rpi_power" and entry.domain == "binary_sensor":
            state = hass.states.get(entry.entity_id)
            if state is not None and state.state == STATE_ON:
                _claim_repair(ctx, "rpi_power", "under_voltage_detected")
                findings.append(Finding("system", "under_voltage", "high", "entity", entry.entity_id,
                                        state.name, manual="device_visit",
                                        agent_hidden=ctx.shown_state(entry.entity_id) is None))
    if backups is not None:
        newest, unreadable, _local = backups
        # A backup is written on this disk first, wherever it goes after: one as large as the newest
        # that does not fit fails.
        needed = (newest or {}).get("size")
        if isinstance(needed, (int, float)) and not isinstance(needed, bool) and needed > free:
            findings.append(Finding(
                "system", "backup_no_room", "high", "system", "backup", "Backups",
                params={"backup_megabytes": round(needed / 1024**2), "free_megabytes": round(free / 1024**2)},
                evidence={"backup_name": newest.get("name")} if newest else {}, manual="free_space"))
        completed, attempted, destinations, schedule = _automatic_backup_record(hass)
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
            _claim_repair(ctx, "backup", "automatic_backup_failed")
            findings.append(Finding(
                "system", "backup_failed", "high", "system", "backup", "Backups",
                params={"days": age_days}, evidence=evidence | {"last_attempt": attempted.isoformat()},
                manual="backup_see_failure"))
        elif age_days is None or age_days > 7:
            # Why none were made lately, as Home Assistant's backup settings say: never set up, turned
            # off, or scheduled but not running.
            params: dict[str, Any] = {"days": age_days}
            if schedule is not None:
                params["schedule"] = schedule
            # With somewhere for backups to go, one can be made now, as Home Assistant's settings say.
            ready = bool(destinations) and schedule != "not_set_up"
            findings.append(Finding(
                "system", "backup_old" if age_days is not None else "backup_none",
                "high" if age_days is None or age_days > 14 else "medium", "system", "backup", "Backups",
                params=params, evidence=evidence,
                fix={"kind": "backup_create", "tool": "create_backup", "target": "backup"} if ready else None,
                manual=_BACKUP_STEPS.get(schedule or "", "check_backups")))
        elif completed is not None and (listed is None or completed - listed > _BACKUP_LIST_SLACK):
            # Backups are still made, but no location lists the newest one: where it went is
            # unreachable now, so it could not be restored from there today.
            findings.append(Finding(
                "system", "backup_unreachable", "medium", "system", "backup", "Backups",
                params={"days": age_days}, evidence=evidence, manual="backup_location_offline"))
        # Every backup kept on the Home Assistant server itself is lost with it. Where automatic backups go
        # says it; with none set up, where the newest backup is.
        stored = destinations or [str(agent) for agent in (newest or {}).get("agents") or []]
        if stored and set(stored) <= _ON_SERVER_BACKUP_LOCATIONS:
            findings.append(Finding(
                "system", "backup_on_server", "low", "system", "backup_storage", "Backup storage",
                evidence={"backup_locations": sorted(stored)}, manual="backup_store_elsewhere"))
        if schedule == "scheduled":
            findings += [Finding("system", problem, "low", "system", "backup", "Backups",
                                 manual="backup_include") for problem in _left_out_of_backups(hass)]
    findings += await host_checks.host_findings(ctx)
    return findings


def _automatic_backup_record(
    hass: HomeAssistant,
) -> tuple[datetime | None, datetime | None, list[str], str | None]:
    """When Home Assistant's last automatic backup finished, when it last tried one, where automatic
    backups go, and how they are set up: ``not_set_up``, ``off`` (the schedule says never), ``scheduled``,
    or None when the record cannot say.

    Read from the backup manager's own record, which knows of a backup on a location that is
    offline now. Only these fields are read: the same record holds the backup encryption key.
    """
    if "backup" not in hass.config.components:
        return None, None, [], None
    try:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.backup.const import DATA_MANAGER

        config = getattr(hass.data.get(DATA_MANAGER), "config", None)
        data = getattr(config, "data", None)
        completed = getattr(data, "last_completed_automatic_backup", None)
        attempted = getattr(data, "last_attempted_automatic_backup", None)
        agent_ids = getattr(getattr(data, "create_backup", None), "agent_ids", None)
        configured = getattr(data, "automatic_backups_configured", None)
        recurrence = getattr(getattr(data, "schedule", None), "recurrence", None)
    except Exception as exc:  # an older or newer backup integration: fall back to the listed backups
        log_fail_open(_LOGGER, "the backup manager's automatic backup record could not be read", exc)
        return None, None, [], None
    destinations = sorted(str(agent) for agent in agent_ids) if isinstance(agent_ids, (list, tuple)) else []
    recurrence = getattr(recurrence, "value", recurrence)
    # HA-COUPLING POINT: Home Assistant runs a schedule whatever automatic_backups_configured says, which
    # only its own settings page reads; so a schedule that repeats is scheduled, and the flag decides only
    # between never set up and turned off.
    if isinstance(recurrence, str) and recurrence != "never":
        schedule: str | None = "scheduled"
    elif configured is False:
        schedule = "not_set_up"
    else:
        schedule = "off" if recurrence == "never" else None
    return (completed if isinstance(completed, datetime) else None,
            attempted if isinstance(attempted, datetime) else None, destinations, schedule)


def _left_out_of_backups(hass: HomeAssistant) -> list[str]:
    """What automatic backups leave out that a restore would miss: the history database, and every app.

    A database on a server of its own is never in a Home Assistant backup, so it is not missed. Some apps
    chosen and others not is a choice someone made.
    """
    if "backup" not in hass.config.components:
        return []
    # Local: optional component, loaded (checked above).
    from homeassistant.components.backup.const import DATA_MANAGER

    data = getattr(getattr(hass.data.get(DATA_MANAGER), "config", None), "data", None)
    contents = getattr(data, "create_backup", None)
    left_out = []
    if getattr(contents, "include_database", None) is False and _database_is_a_file(hass):
        left_out.append("backup_no_database")
    if is_hassio(hass) and getattr(contents, "include_all_addons", None) is False \
            and not getattr(contents, "include_addons", None):
        left_out.append("backup_no_apps")
    return left_out


def _database_is_a_file(hass: HomeAssistant) -> bool:
    """Whether the Recorder writes to SQLite, the file a backup can hold."""
    if "recorder" not in hass.config.components:
        return False
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    return str(getattr(get_instance(hass), "dialect_name", None)) == "sqlite"


def _holds_home_assistant(backup: Any) -> bool:
    """Whether a backup can restore Home Assistant itself: one an app update makes holds only that app."""
    included = backup.get("homeassistant_included") if isinstance(backup, dict) else getattr(
        backup, "homeassistant_included", None)
    return included is not False


async def _newest_backup(hass: HomeAssistant) -> tuple[dict[str, Any] | None, list[str], int] | None:
    """Home Assistant's newest backup that holds Home Assistant itself, automatic or not, from every
    backup location. A backup of apps alone, such as the one an app update makes, restores no home.

    Returns the backup's summary (or None when there is none), the locations that could not be read
    and the bytes every backup kept on this server takes, or None when the backup integration is not
    loaded or does not answer in time. Backups made outside Home Assistant are invisible here, which
    the finding's text says.
    """
    if "backup" not in hass.config.components:
        return None
    try:
        async with asyncio.timeout(_BACKUP_LIST_SECONDS):
            info = await async_ws_command(hass, "backup/info", {})
    except (WsDispatchError, TimeoutError):
        return None
    raw = info.get("backups") if isinstance(info, dict) else None
    whole = [backup for backup in (raw if isinstance(raw, list) else []) if _holds_home_assistant(backup)]
    dated = [(when, summary) for summary in map(_backup_to_summary, whole)
             if (when := parse_datetime(str(summary.get("date") or ""))) is not None]
    errors = info.get("agent_errors") if isinstance(info, dict) else None
    unreadable = sorted(map(str, errors)) if isinstance(errors, dict) else []
    local = sum(int(size) for summary in map(_backup_to_summary, raw if isinstance(raw, list) else [])
                if set(summary["agents"]) & _ON_SERVER_BACKUP_LOCATIONS
                and isinstance(size := summary.get("size"), (int, float)) and not isinstance(size, bool))
    return (max(dated, key=lambda pair: pair[0])[1] if dated else None), unreadable, local


def _recorder_retention(hass: HomeAssistant) -> dict[str, Any]:
    """How many days of state history the Recorder keeps, which a large database often comes from."""
    if "recorder" not in hass.config.components:
        return {}
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    keep_days = getattr(get_instance(hass), "keep_days", None)
    return {"history_days": keep_days} if isinstance(keep_days, int) and not isinstance(keep_days, bool) else {}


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


# Hidden by a guardrail ----------------------------------------------------------------------

async def prohibited(ctx: ScanContext) -> list[Finding]:
    """Offline and battery problems of Prohibited entities, never handed to the agent."""
    findings = []
    grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
    states = list(ctx.prohibited_states())
    down = [state.entity_id for state in states if state.state == STATE_UNAVAILABLE]
    history = await _significant_history(ctx, down, _history_start(ctx))
    home_batteries = await _home_batteries(ctx)
    for state in states:
        rows = _history_rows(history.get(state.entity_id, [])) if state.state == STATE_UNAVAILABLE else []
        since = _state_since(rows, STATE_UNAVAILABLE, state.last_changed) if rows else state.last_changed
        entry = ctx.entry(state.entity_id)
        # A device with a battery reports seldom, so it gets the same longer wait as any other (devices).
        limit = grace * 4 if entry is not None and entry.device_id and _device_has_battery(ctx, entry.device_id) else grace
        # A hidden button, event or phone is offline by design as much as any other (devices).
        expected = state.domain in _EXPECTED_OFFLINE_DOMAINS or (
            entry is not None and entry.platform in _EXPECTED_OFFLINE_PLATFORMS)
        if state.state == STATE_UNAVAILABLE and not expected and ctx.now - since > limit:
            findings.append(Finding(
                "devices", "protected_offline", "high", "entity", state.entity_id, state.name,
                params=_aged(ctx, since, _reaches_back(ctx, state.entity_id, rows, since)), area=ctx.area_name(state.entity_id),
                since=since.isoformat(), manual="device_visit", agent_hidden=True))
        elif state.attributes.get("device_class") == "battery" and not home_batteries(state.entity_id):
            level = _float(state.state)
            low = (state.domain == "binary_sensor" and state.state == STATE_ON) or (level is not None and level <= 20)
            if low:
                findings.append(Finding(
                    "batteries", "protected_battery_low", "high", "entity", state.entity_id, state.name,
                    params={"level": level}, area=ctx.area_name(state.entity_id), manual=_battery_step({}),
                    agent_hidden=True))
    return findings
