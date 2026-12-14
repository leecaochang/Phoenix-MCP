"""Unused helpers and scripts: made by hand, used by nothing Home Assistant knows of, and quiet.

Only what people create is judged: storage helpers (toggles, numbers, selects, texts, dates,
buttons, counters, timers, schedules) and scripts. One is unused when nothing refers to it (no
automation, script, scene, group, dashboard card, integration entry, reference Home Assistant's
own search knows of, or mention in a YAML file under the configuration folder), it is not exposed
to Assist, it is over a month old, and it has not changed, or run, in the idle window. The window is
the automation idle setting, cut to the history the Recorder still keeps, and at least a week.

Whenever a source cannot be read the answer is "can't tell", and nothing is reported. Something
used from outside Home Assistant (Node-RED, an app, a phone shortcut) still looks unused here; the
model's review and Ignore are there for those.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
import logging
import os
import re
from typing import Any

from homeassistant.core import HomeAssistant

from ..helpers import log_fail_open
from ..policy_engine import entity_exposed_to_assist
from ..recorder_queries import count_distinct_states, oldest_stored_state
from ..time_text import parse_datetime
from ..tools.discovery import (
    _relationship_config_entries, _relationship_dashboards, _relationship_graph_hits, _scan_relationships,
)
from ..yaml_includes import YamlParseError, load_tagged_lenient
from .context import ScanContext
from .findings import Finding

_LOGGER = logging.getLogger(__name__)

SECTION = "tidy"
HELPER_DOMAINS = frozenset({
    "input_boolean", "input_number", "input_select", "input_text", "input_datetime", "input_button",
    "counter", "timer", "schedule",
})
# Younger than this, a helper or script may simply not be wired up yet.
MIN_AGE_DAYS = 30
# Less Recorder history than this says too little about quiet.
MIN_HISTORY_DAYS = 7
# Folders under the configuration folder that hold no configuration of the user's.
_SKIP_DIRS = frozenset({".storage", ".cloud", "deps", "custom_components", "www", "tts", "backups", "image", "media",
                        # Zigbee2MQTT's own files name its devices, never what Home Assistant has.
                        "zigbee2mqtt"})
_YAML_SUFFIXES = (".yaml", ".yml")
# Reading more than this of YAML is a home too large to search; the answer is then "can't tell".
_YAML_MAX_BYTES = 20_000_000


def mention_pattern(ident: str) -> re.Pattern[str]:
    """An id written on its own: never the start, middle or end of a longer id (``laundry`` is not named by
    ``light.outside_lights_laundry_zb``, nor ``input_number.target`` by ``input_number.target_temp``)."""
    return re.compile(rf"(?<![a-z0-9_]){re.escape(ident.lower())}(?![a-z0-9_])")


# Keys whose value names an area, floor or label by its id: Core's own (area_id, area, labels) and any other
# integration's named after them (HAGHS's ignore_labels, exclude_areas, area_ids). A template names one as a
# quoted literal.
_LOCATION_KEY = re.compile(r"(?:^|_)(?:area|floor|label)s?(?:_ids?)?(?:$|_)")
_QUOTED = re.compile(r"""['"]([a-z0-9_]+)['"]""")
_MAX_DEPTH = 40


def location_ids_in(value: Any, depth: int = 0) -> set[str]:
    """The ids a configuration names as an area, floor or label: under a key named after them, or quoted in a
    template. Names, descriptions and comments that only use the word name nothing."""
    found: set[str] = set()
    if depth > _MAX_DEPTH:
        return found
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and _LOCATION_KEY.search(key):
                found |= {str(entry).lower() for entry in (item if isinstance(item, list) else [item])
                          if isinstance(entry, str)}
            found |= location_ids_in(item, depth + 1)
    elif isinstance(value, list):
        for item in value:
            found |= location_ids_in(item, depth + 1)
    elif isinstance(value, str) and ("{{" in value or "{%" in value):
        found |= set(_QUOTED.findall(value.lower()))
    return found


def location_mentions(config_dir: str, idents: Iterable[str]) -> set[str] | None:
    """The area, floor or label ids some YAML file under the configuration folder names (location_ids_in), or
    None when the files could not all be read. A file that does not parse is searched as text, whole ids only.
    Executor only: it reads files."""
    wanted = {ident.lower() for ident in idents}
    found: set[str] = set()
    total = 0
    for root, dirs, files in os.walk(config_dir):
        dirs[:] = [name for name in dirs if name not in _SKIP_DIRS and not name.startswith(".")]
        for name in files:
            if not name.endswith(_YAML_SUFFIXES) or name == "secrets.yaml":
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as handle:
                    text = handle.read(_YAML_MAX_BYTES - total + 1)
            except OSError:
                return None
            total += len(text)
            if total > _YAML_MAX_BYTES:
                return None
            try:
                found |= wanted & location_ids_in(load_tagged_lenient(text))
            except YamlParseError:
                lowered = text.lower()
                found |= {ident for ident in wanted if mention_pattern(ident).search(lowered)}
            if found == wanted:
                return found
    return found


def yaml_mentions(config_dir: str, entity_ids: Iterable[str]) -> set[str] | None:
    """The entity ids some YAML file under the configuration folder names, or None when it could not
    all be read. Executor only: it reads files.

    Templates, alerts and other integrations' YAML refer to entities in ways no reference walk knows,
    so the text itself is searched.
    """
    wanted = set(entity_ids)
    patterns = {entity_id: mention_pattern(entity_id) for entity_id in wanted}
    found: set[str] = set()
    total = 0
    for root, dirs, files in os.walk(config_dir):
        dirs[:] = [name for name in dirs if name not in _SKIP_DIRS and not name.startswith(".")]
        for name in files:
            if not name.endswith(_YAML_SUFFIXES) or name == "secrets.yaml":
                continue
            try:
                with open(os.path.join(root, name), encoding="utf-8", errors="replace") as handle:
                    text = handle.read(_YAML_MAX_BYTES - total + 1)
            except OSError:
                return None
            total += len(text)
            if total > _YAML_MAX_BYTES:
                return None
            # Home Assistant lowers an ID before reading it, so Sensor.Tax names sensor.tax.
            lowered = text.lower()
            found |= {entity_id for entity_id in wanted - found
                      if entity_id.lower() in lowered and patterns[entity_id].search(lowered)}
            if found == wanted:
                return found
    return found


async def _quiet_since(ctx: ScanContext) -> tuple[Any, int, Any] | None:
    """The start of the idle window, its length in days and the Recorder, or None when there is too
    little history."""
    hass = ctx.hass
    idle = ctx.settings.automation_idle_days
    if not idle or "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    instance = get_instance(hass)
    oldest = await oldest_stored_state(instance, hass)
    start = max(ctx.now - timedelta(days=idle), oldest or ctx.now)
    days = (ctx.now - start).days
    return (start, days, instance) if days >= MIN_HISTORY_DAYS else None


def _candidates(ctx: ScanContext, start: Any) -> dict[str, tuple[Any, Any]]:
    """Storage helpers and scripts old enough, not excluded or exposed to Assist, and, for a script,
    not run in the window: each with its state and registry entry."""
    hass = ctx.hass
    found: dict[str, tuple[Any, Any]] = {}
    for state in ctx.states():
        domain = state.domain
        if domain not in HELPER_DOMAINS and domain != "script":
            continue
        entry = ctx.entry(state.entity_id)
        if entry is None or entry.disabled_by is not None or ctx.excluded_entity(state.entity_id):
            continue
        # A registry row whose script or helper is gone, which Home Assistant only restores as unavailable:
        # nothing is left to remove but the row, which the devices section reports as left over.
        if state.attributes.get("restored") is True:
            continue
        # A helper made in the UI belongs to its own domain; YAML and template helpers are not
        # what this judges.
        if domain != "script" and (entry.platform != domain or not entry.unique_id):
            continue
        if ctx.now - entry.created_at < timedelta(days=MIN_AGE_DAYS):
            continue
        if entity_exposed_to_assist(hass, state.entity_id):
            continue
        if domain == "script":
            last = parse_datetime(str(state.attributes.get("last_triggered") or ""))
            if last is not None and last >= start:
                continue
        found[state.entity_id] = (state, entry)
    return found


async def _referenced(hass: HomeAssistant, scope: set[str]) -> set[str] | None:
    """Which of these entities anything refers to, or None when some source could not be read."""
    dashboards, skipped = await _relationship_dashboards(hass)
    entries = _relationship_config_entries(hass)
    consumers, refs, unreadable = await hass.async_add_executor_job(
        _scan_relationships, hass, scope, dashboards, entries)
    if skipped or unreadable:
        return None
    hits, gaps, _read = await _relationship_graph_hits(hass, scope)
    if gaps:
        return None
    # An ID named only in a template is in a consumer but, kept out of dangling reports, not in refs.
    named = {item["entity_id"] for consumer in consumers for item in consumer["entities"]}
    used = (set(refs) | named | {hit[2] for hit in hits}) & scope
    mentioned = await hass.async_add_executor_job(yaml_mentions, hass.config.config_dir, scope - used)
    return None if mentioned is None else used | mentioned


async def unused(ctx: ScanContext) -> list[Finding]:
    """Storage helpers and scripts nothing uses and nobody has touched in the idle window."""
    window = await _quiet_since(ctx)
    if window is None:
        return []
    start, days, recorder = window
    candidates = _candidates(ctx, start)
    if not candidates:
        return []
    helpers = [entity_id for entity_id in candidates if not entity_id.startswith("script.")]
    if helpers:
        try:
            changed = await recorder.async_add_executor_job(
                count_distinct_states, ctx.hass, helpers, start)
        except Exception as exc:  # without history, quiet cannot be told
            log_fail_open(_LOGGER, "the unused helper check did not run because helper history could not be read", exc)
            ctx.could_not_check(SECTION, len(candidates))
            return []
        candidates = {entity_id: item for entity_id, item in candidates.items()
                      if entity_id.startswith("script.") or changed.get(entity_id, 0) <= 1}
    if not candidates:
        return []
    used = await _referenced(ctx.hass, set(candidates))
    if used is None:
        ctx.could_not_check(SECTION, len(candidates))
        return []
    ctx.cover(SECTION).checked += len(candidates)
    findings: list[Finding] = []
    for entity_id, (state, entry) in sorted(candidates.items()):
        if entity_id in used:
            continue
        if state.domain == "script":
            last = state.attributes.get("last_triggered")
            ran = parse_datetime(str(last or ""))
            # Its last run is a real date and outlives restarts. Without one, only the window checked is known,
            # which history caps, so the count is a least.
            params = {"days": (ctx.now - ran).days} if ran is not None else {"days": days, "at_least": True}
            findings.append(Finding(
                SECTION, "script_unused", "low", "script", entity_id, state.name, params=params,
                area=ctx.area_name(entity_id), evidence={"last_triggered": last} if last else {},
                since=ran.isoformat() if ran is not None else None,
                fix={"kind": "unused_script", "tool": "delete_script", "target": state.object_id, "entity": entity_id}))
        else:
            # A helper's last change resets at every restart, so only the window checked is known: a least.
            findings.append(Finding(
                SECTION, "helper_unused", "low", "entity", entity_id, state.name, params={"days": days, "at_least": True},
                area=ctx.area_name(entity_id),
                fix={"kind": "unused_helper", "tool": "delete_helper", "target": entry.unique_id,
                     "entity": entity_id, "choices": [state.domain]}))
    return findings
