"""References that break silently, beyond missing entities: part of the ``references`` section.

In automations and scripts: devices, areas, floors and labels that no longer exist, device ids
Home Assistant split into one device per integration (Core keeps the old id working only until
it drops that lookup, planned for 2027.8),
actions Core has not registered, entity targets an action, trigger or condition does not apply
to, and ``condition: trigger`` ids no trigger of the automation has. In the rest of the home:
Assist pipelines naming a missing engine, the Energy dashboard naming missing sensors or
forecasts, dashboard resources whose file is gone or that load one card twice, and people
following a tracker that is gone. Everything is read as written; nothing runs.
"""

from __future__ import annotations

from collections.abc import Iterator
import os
from typing import Any
from urllib.parse import unquote

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import area_registry as ar, floor_registry as fr, label_registry as lr

from ..authoring_validation import async_target_issues
from ..component_guard import ComponentNotLoaded, imported_module
from ..device_semantics import device_entry_value
from ..tools.dashboard_resources import _same_file
from ..tools.discovery import _domain_entries
from ..ws_dispatch import async_lovelace_resources
from .context import ScanContext, writable_by_grant
from .findings import Finding

SECTION = "references"
MISSING_IDS = "references_missing_ids"
SPLIT_DEVICE = "references_split_device"
ACTION_UNKNOWN = "action_unknown"
TARGET_WRONG = "target_wrong_domain"
TRIGGER_ID = "trigger_id_unknown"
PIPELINE = "assist_pipeline_broken"
ENERGY = "energy_reference_missing"
RESOURCE_MISSING = "resource_missing"
RESOURCE_DUPLICATE = "resource_duplicate"
PERSON_TRACKER = "person_tracker_missing"
MAX_SPOTS = 10
# Entity targets whose actions are checked per scan; Core's answer per entity is kept for the scan.
MAX_TARGET_CHECKS = 400
_ID_KEYS = {"device_id": "device", "area_id": "area", "floor_id": "floor", "label_id": "label"}
_SKIPPED_KEYS = frozenset({"variables", "trigger_variables", "response_variable", "event_data"})
_MAX_DEPTH = 24
# A resource file name too common to tell two cards apart by.
_GENERIC_FILES = frozenset({"index.js", "main.js", "bundle.js", "card.js", "dist.js", "module.js"})
_PIPELINE_ENGINES = {"conversation_engine": "conversation", "stt_engine": "stt", "tts_engine": "tts",
                     "wake_word_entity": "wake_word"}
_SEVERITY = {MISSING_IDS: "high", ACTION_UNKNOWN: "high", TARGET_WRONG: "medium", TRIGGER_ID: "medium",
             SPLIT_DEVICE: "low"}


def _templated(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def id_references(config: Any, path: str = "config", depth: int = 0) -> Iterator[tuple[str, str, str]]:
    """(path, kind, id) for each literal device, area, floor or label id in a config."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(config, dict):
        if config.get("enabled", True) is False:
            return
        for key, value in config.items():
            if key in _SKIPPED_KEYS:
                continue
            shown = key if isinstance(key, str) and key.isidentifier() else "[field]"
            if key in _ID_KEYS:
                values = value if isinstance(value, list) else [value]
                for index, item in enumerate(values):
                    if isinstance(item, str) and item and not _templated(item) and item not in ("all", "none"):
                        yield (f"{path}.{shown}" + (f"[{index}]" if isinstance(value, list) else ""),
                               _ID_KEYS[key], item)
            else:
                yield from id_references(value, f"{path}.{shown}", depth + 1)
    elif isinstance(config, list):
        for index, item in enumerate(config):
            yield from id_references(item, f"{path}[{index}]", depth + 1)


def unknown_trigger_ids(config: Any) -> list[dict[str, str]]:
    """``condition: trigger`` ids that no trigger of the automation has. A trigger without an id
    answers to its position, as Core numbers it."""
    if not isinstance(config, dict):
        return []
    triggers = config.get("triggers", config.get("trigger"))
    listed = triggers if isinstance(triggers, list) else [triggers] if triggers else []
    known = {str(index) for index in range(len(listed))}
    known |= {str(item["id"]) for item in listed if isinstance(item, dict) and item.get("id") is not None}
    found: list[dict[str, str]] = []

    def walk(value: Any, path: str, depth: int) -> None:
        if depth > _MAX_DEPTH:
            return
        if isinstance(value, dict):
            if value.get("enabled", True) is False:
                return
            if value.get("condition") == "trigger":
                ids = value.get("id")
                for item in ids if isinstance(ids, list) else [ids]:
                    if isinstance(item, (str, int)) and not _templated(item) and str(item) not in known:
                        found.append({"path": f"{path}.id", "id": str(item)})
            for key, item in value.items():
                if key not in ("triggers", "trigger", *_SKIPPED_KEYS):
                    walk(item, f"{path}.{key if isinstance(key, str) and key.isidentifier() else '[field]'}", depth + 1)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]", depth + 1)

    walk(config, "config", 0)
    return found


class _Registries:
    """What exists now, read once per scan."""

    def __init__(self, ctx: ScanContext) -> None:
        hass = ctx.hass
        self.devices = ctx.devices
        self.areas = ar.async_get(hass)
        self.floors = fr.async_get(hass)
        self.labels = lr.async_get(hass)
        self.split: dict[str, list[str]] = {}
        self.device_ids: set[str] = set()
        for device in self.devices.devices:
            self.device_ids.add(device.id)
            composite = device_entry_value(device, "composite_device_id")
            if isinstance(composite, str) and composite:
                self.split.setdefault(composite, []).append(device.id)

    def missing(self, kind: str, ident: str) -> bool:
        if kind == "device":
            return ident not in self.device_ids and ident not in self.split
        if kind == "area":
            return self.areas.async_get_area(ident) is None
        if kind == "floor":
            return self.floors.async_get_floor(ident) is None
        return self.labels.async_get_label(ident) is None


async def holder_spots(ctx: ScanContext, kind: str, config: Any, registries: _Registries,
                       offered: dict[tuple[str, str], set[str]], budget: list[int]) -> dict[str, list[dict[str, Any]]]:
    """The broken references in one automation or script, by problem."""
    spots: dict[str, list[dict[str, Any]]] = {}
    for path, id_kind, ident in id_references(config):
        if id_kind == "device" and ident in registries.split and ident not in registries.device_ids:
            spots.setdefault(SPLIT_DEVICE, []).append({"path": path, "id": ident, "devices": registries.split[ident]})
        elif registries.missing(id_kind, ident):
            spots.setdefault(MISSING_IDS, []).append({"path": path, "kind": id_kind, "id": ident})
    if budget[0] > 0:
        issues, reach = await async_target_issues(ctx.hass, config, ctx.readable, offered, budget[0])
        budget[0] = 0 if reach == "limited" else budget[0]
        if reach == "failed":
            ctx.could_not_check(SECTION)
        for issue in issues:
            domain = issue.key.partition(".")[0].lower()
            if issue.entity_id is None and domain not in ctx.hass.config.components \
                    and ctx.hass.config_entries.async_entries(domain):
                continue  # its integration failed to set up, which the integrations section reports
            if issue.entity_id is None:
                spots.setdefault(ACTION_UNKNOWN, []).append({"path": issue.path, "action": issue.key})
            elif issue.entity_id not in ctx.prohibited:
                spot: dict[str, Any] = {"path": issue.path, "action": issue.key, "entity": issue.entity_id}
                if issue.entity_id.partition(".")[0] == domain:
                    # The right kind of entity, whose device lacks the feature: a Samsung TV with no way to
                    # wake it is offered no turn on. Home Assistant skips it, so the step does nothing to it.
                    spot["unsupported"] = True
                spots.setdefault(TARGET_WRONG, []).append(spot)
    if kind == "automation" and (unknown := unknown_trigger_ids(config)):
        spots[TRIGGER_ID] = unknown
    return spots


def _read_holders(hass: HomeAssistant) -> tuple[list[Any], dict[str, Any]]:
    automations, _gaps = _domain_entries(hass, "automation")
    scripts, _more = _domain_entries(hass, "script")
    return (automations if isinstance(automations, list) else [], scripts if isinstance(scripts, dict) else {})


async def config_findings(ctx: ScanContext) -> list[Finding]:
    """Broken references in automations and scripts other than missing entities."""
    automations, scripts = await ctx.hass.async_add_executor_job(_read_holders, ctx.hass)
    states = {str(state.attributes.get("id")): state for state in ctx.hass.states.async_all("automation")
              if state.attributes.get("id")}
    holders = [("automation", str(config.get("id") or ""), config, states.get(str(config.get("id") or "")))
               for config in automations if isinstance(config, dict)]
    holders += [("script", key, config, ctx.hass.states.get(f"script.{key}"))
                for key, config in scripts.items() if isinstance(config, dict)]
    registries = _Registries(ctx)
    offered: dict[tuple[str, str], set[str]] = {}
    budget = [MAX_TARGET_CHECKS]
    findings: list[Finding] = []
    for kind, ident, config, state in holders:
        entity_id = state.entity_id if state is not None else None
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        if kind == "automation" and state is not None and state.state != "on":
            continue  # switched off on purpose; nothing runs it
        ctx.cover(SECTION).checked += 1
        spots = await holder_spots(ctx, kind, config, registries, offered, budget)
        if not spots:
            continue
        writable = bool(ident) and await writable_by_grant(ctx, kind, ident)
        name = str(config.get("alias") or (state.name if state is not None else ident) or kind)
        for problem, found in sorted(spots.items()):
            severity = _SEVERITY[problem]
            if kind == "script" and severity == "high":
                severity = "medium"
            findings.append(Finding(
                SECTION, problem, severity, kind, ident or name, name, params={"count": len(found)},
                evidence={"refs": found[:MAX_SPOTS]},
                fix={"kind": f"edit_{kind}", "tool": f"edit_{kind}", "target": ident} if writable else None,
                manual=None if writable else "yaml_edit",
                agent_hidden=entity_id is not None and entity_id in ctx.prohibited))
    return findings


def _entity_gone(ctx: ScanContext, entity_id: str) -> bool:
    return ctx.hass.states.get(entity_id) is None and ctx.entities.async_get(entity_id) is None


async def pipeline_findings(ctx: ScanContext) -> list[Finding]:
    """Assist pipelines naming a conversation, speech-to-text, text-to-speech or wake word engine
    that is gone. An engine named by a provider rather than an entity is left alone."""
    hass = ctx.hass
    if "assist_pipeline" not in hass.config.components:
        return []
    # Local: optional component, loaded (checked above).
    from homeassistant.components.assist_pipeline import async_get_pipelines

    findings: list[Finding] = []
    for pipeline in async_get_pipelines(ctx.hass):
        ctx.cover(SECTION).checked += 1
        missing = [{"field": field, "value": value} for field, domain in _PIPELINE_ENGINES.items()
                   if isinstance(value := getattr(pipeline, field, None), str) and value.startswith(f"{domain}.")
                   and valid_entity_id(value) and _entity_gone(ctx, value)]
        if missing:
            findings.append(Finding(SECTION, PIPELINE, "medium", "pipeline", pipeline.id, pipeline.name,
                                    params={"count": len(missing)}, evidence={"missing_parts": missing},
                                    manual="open_in_ha"))
    return findings


def _energy_references(value: Any, path: str, depth: int = 0) -> Iterator[tuple[str, str, str]]:
    """(path, kind, id) for each statistic and forecast entry the Energy preferences name."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and key.startswith("stat_") and isinstance(item, str) and item:
                yield here, "statistic", item
            elif key == "config_entry_solar_forecast" and isinstance(item, list):
                yield from ((f"{here}[{index}]", "forecast", entry) for index, entry in enumerate(item)
                            if isinstance(entry, str))
            else:
                yield from _energy_references(item, here, depth + 1)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _energy_references(item, f"{path}[{index}]", depth + 1)


async def energy_findings(ctx: ScanContext) -> list[Finding]:
    """The Energy dashboard naming sensors or forecast entries that are gone. A statistic another
    integration imports (``domain:name``) is not an entity and is left alone."""
    hass = ctx.hass
    if "energy" not in hass.config.components:
        return []
    # Loaded (checked above), so its module is imported; read by name, as tools/energy.py does, so Phoenix
    # declares no dependency on an optional integration.
    try:
        async_get_manager = imported_module("homeassistant.components.energy.data").async_get_manager
    except ComponentNotLoaded:
        return []
    manager = await async_get_manager(ctx.hass)
    if not manager.data:
        return []
    ctx.cover(SECTION).checked += 1
    missing = []
    for path, kind, ident in _energy_references(dict(manager.data), ""):
        if kind == "forecast":
            if ctx.hass.config_entries.async_get_entry(ident) is None:
                missing.append({"field": path, "value": ident})
        elif valid_entity_id(ident) and _entity_gone(ctx, ident) and ident not in ctx.prohibited:
            missing.append({"field": path, "value": ident})
    if not missing:
        return []
    return [Finding(SECTION, ENERGY, "medium", "system", "energy", "Energy dashboard",
                    params={"count": len(missing)}, evidence={"missing_parts": missing[:MAX_SPOTS * 2]},
                    manual="open_in_ha")]


def resource_key(url: str) -> str:
    """What two resource URLs share when they load one card: the file name, or the whole path for a
    file name too common to tell cards apart by."""
    name = _same_file(url).rsplit("/", 1)[-1].lower()
    return _same_file(url).lower() if name in _GENERIC_FILES or not name else name


def resource_file(config_dir: str, url: str) -> str | None:
    """The file a /local/ or /hacsfiles/ resource URL loads, or None for any other URL."""
    path = unquote(_same_file(url))
    for prefix, folder in (("/local/", "www"), ("/hacsfiles/", os.path.join("www", "community"))):
        if path.startswith(prefix):
            rest = path[len(prefix):]
            if ".." in rest.split("/"):
                return None
            return os.path.join(config_dir, folder, *rest.split("/"))
    return None


async def resource_findings(ctx: ScanContext) -> list[Finding]:
    """Dashboard resources whose file is gone, and cards loaded twice under different URLs."""
    resources = await async_lovelace_resources(ctx.hass)
    if resources is None:
        ctx.could_not_check(SECTION)
        return []
    items = [item for item in resources.items if isinstance(item.get("url"), str)]
    files = {str(item["url"]): resource_file(ctx.hass.config.config_dir, str(item["url"])) for item in items}
    exists = await ctx.hass.async_add_executor_job(
        lambda: {url: os.path.isfile(path) for url, path in files.items() if path is not None})
    manual = "remove_resource" if resources.mode == "storage" else "yaml_edit"
    findings: list[Finding] = []
    by_file: dict[str, list[str]] = {}
    for item in items:
        url = str(item["url"])
        ctx.cover(SECTION).checked += 1
        if exists.get(url) is False:
            findings.append(Finding(SECTION, RESOURCE_MISSING, "medium", "resource", str(item.get("id") or url), url,
                                    evidence={"url": url}, manual=manual))
        by_file.setdefault(resource_key(url), []).append(url)
    for key, urls in sorted(by_file.items()):
        if len(urls) > 1:
            findings.append(Finding(SECTION, RESOURCE_DUPLICATE, "medium", "resource", f"duplicate:{key}",
                                    key.rsplit("/", 1)[-1], params={"count": len(urls)}, evidence={"urls": urls},
                                    manual=manual))
    return findings


async def person_findings(ctx: ScanContext) -> list[Finding]:
    """People who follow a device tracker that is gone, so where they are is judged on less."""
    findings: list[Finding] = []
    for state in ctx.states("person"):
        trackers = state.attributes.get("device_trackers")
        if not isinstance(trackers, list):
            continue
        ctx.cover(SECTION).checked += 1
        gone = [tracker for tracker in trackers if isinstance(tracker, str) and valid_entity_id(tracker)
                and _entity_gone(ctx, tracker)]
        if gone:
            findings.append(Finding(SECTION, PERSON_TRACKER, "medium", "entity", state.entity_id, state.name,
                                    params={"count": len(gone)}, evidence={"trackers": gone},
                                    manual="open_in_ha"))
    return findings


async def more_references(ctx: ScanContext) -> list[Finding]:
    """Every check of this module, in one list for the references section."""
    return [*await config_findings(ctx), *await pipeline_findings(ctx), *await energy_findings(ctx),
            *await resource_findings(ctx), *await person_findings(ctx)]
