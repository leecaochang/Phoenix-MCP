"""References that break silently, beyond missing entities: part of the ``references`` section.

In automations, scripts, Template helpers and YAML ``template:`` entries: devices, areas, floors and
labels that no longer exist, device ids
Home Assistant split into one device per integration (Core keeps the old id working only until
it drops that lookup, planned for 2027.8, except in an event trigger's ``event_data``, which
never matches again), user accounts an event trigger waits for that are gone,
actions Core has not registered, config entries an action names that are gone, entity targets an action, trigger or condition does not apply
to, and ``condition: trigger`` ids no trigger of the automation has. In the rest of the home:
Assist pipelines naming a missing engine, the Energy dashboard naming missing sensors or
forecasts, dashboard resources whose file is gone or that load one card twice, and people
following a tracker that is gone. Everything is read as written; nothing runs.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
import os
from typing import Any
from urllib.parse import unquote

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import area_registry as ar, entity_registry as er, floor_registry as fr, label_registry as lr

from ..authoring_validation import async_entry_references, async_target_issues
from ..component_guard import ComponentNotLoaded, imported_module
from ..device_semantics import device_entry_value
from ..tools.dashboard_resources import _same_file
from ..tools.discovery import _domain_entries
from ..ws_dispatch import async_lovelace_resources
from .context import ScanContext, writable_by_grant
from .dashboard_checks import dashboard_findings
from .setting_references import setting_findings
from .value_checks import value_findings
from .findings import Finding

SECTION = "references"
MISSING_IDS = "references_missing_ids"
BROKEN = "references_broken"
ENTRY_MISSING = "references_missing_entries"
SPLIT_DEVICE = "references_split_device"
EVENT_SPLIT = "event_trigger_split_device"
USER_MISSING = "references_missing_users"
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
_ENTITY_KEYS = {"entity_id": "entity"}
_SKIPPED_KEYS = frozenset({"variables", "trigger_variables", "response_variable", "event_data"})
_MAX_DEPTH = 24
# A resource file name too common to tell two cards apart by.
_GENERIC_FILES = frozenset({"index.js", "main.js", "bundle.js", "card.js", "dist.js", "module.js"})
_PIPELINE_ENGINES = {"conversation_engine": "conversation", "stt_engine": "stt", "tts_engine": "tts",
                     "wake_word_entity": "wake_word"}
_SEVERITY = {MISSING_IDS: "high", ACTION_UNKNOWN: "high", TARGET_WRONG: "medium", TRIGGER_ID: "medium",
             SPLIT_DEVICE: "low", EVENT_SPLIT: "high", USER_MISSING: "high", ENTRY_MISSING: "high"}


def _templated(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def id_references(config: Any, path: str = "config", depth: int = 0,
                  keys: Mapping[str, str] = _ID_KEYS) -> Iterator[tuple[str, str, str]]:
    """(path, kind, id) for each literal device, area, floor or label id in a config, or for those of ``keys``."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(config, dict):
        if config.get("enabled", True) is False:
            return
        if config.get("trigger", config.get("platform")) == "event":
            yield from _event_trigger_ids(config, path)
        for key, value in config.items():
            if key in _SKIPPED_KEYS:
                continue
            shown = key if isinstance(key, str) and key.isidentifier() else "[field]"
            if key in keys:
                values = value if isinstance(value, list) else [value]
                for index, item in enumerate(values):
                    if isinstance(item, str) and item and not _templated(item) and item not in ("all", "none"):
                        yield (f"{path}.{shown}" + (f"[{index}]" if isinstance(value, list) else ""),
                               keys[key], item)
            else:
                yield from id_references(value, f"{path}.{shown}", depth + 1, keys)
    elif isinstance(config, list):
        for index, item in enumerate(config):
            yield from id_references(item, f"{path}[{index}]", depth + 1, keys)


def entity_references(config: Any) -> Iterator[tuple[str, str, str]]:
    """(path, "entity", id) for each literal entity id under an ``entity_id`` key of a config."""
    return (found for found in id_references(config, keys=_ENTITY_KEYS) if found[1] == "entity")


def _literal_ids(value: Any) -> Iterator[tuple[str, str]]:
    """(index suffix, id) for a literal id or each literal id of a list."""
    for index, item in enumerate(value if isinstance(value, list) else [value]):
        if isinstance(item, str) and item and not _templated(item):
            yield (f"[{index}]" if isinstance(value, list) else ""), item


def _event_trigger_ids(trigger: dict[str, Any], path: str) -> Iterator[tuple[str, str, str]]:
    """An event trigger's ``event_data.device_id`` (``event_device``) and ``context.user_id`` (``user``):
    values the event must carry for the trigger to fire, so a gone one means it never fires."""
    data, context = trigger.get("event_data"), trigger.get("context")
    if isinstance(data, dict):
        for suffix, ident in _literal_ids(data.get("device_id")):
            yield f"{path}.event_data.device_id{suffix}", "event_device", ident
    if isinstance(context, dict):
        for suffix, ident in _literal_ids(context.get("user_id")):
            yield f"{path}.context.user_id{suffix}", "user", ident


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
        # Every account, system ones included: an automation may wait for the Supervisor's own user.
        self.user_ids: set[str] = set()
        for device in self.devices.devices:
            self.device_ids.add(device.id)
            composite = device_entry_value(device, "composite_device_id")
            if isinstance(composite, str) and composite:
                self.split.setdefault(composite, []).append(device.id)

    async def async_read_users(self, hass: HomeAssistant) -> None:
        self.user_ids = {user.id for user in await hass.auth.async_get_users()}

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
        if id_kind == "event_device":
            # Only a split id is judged: any other value may be what a script fires in its own event.
            if ident in registries.split and ident not in registries.device_ids:
                spots.setdefault(EVENT_SPLIT, []).append({"path": path, "id": ident, "devices": registries.split[ident]})
        elif id_kind == "user":
            if ident not in registries.user_ids:
                spots.setdefault(USER_MISSING, []).append({"path": path, "kind": "user", "id": ident})
        elif id_kind == "device" and ident in registries.split and ident not in registries.device_ids:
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
    for path, entry_id in await async_entry_references(ctx.hass, config):
        if ctx.hass.config_entries.async_get_entry(entry_id) is None:
            spots.setdefault(ENTRY_MISSING, []).append({"path": path, "kind": "entry", "id": entry_id})
    if kind == "automation" and (unknown := unknown_trigger_ids(config)):
        spots[TRIGGER_ID] = unknown
    return spots


def _read_holders(hass: HomeAssistant) -> tuple[list[Any], dict[str, Any], list[Any]]:
    automations, _gaps = _domain_entries(hass, "automation")
    scripts, _more = _domain_entries(hass, "script")
    templates, _rest = _domain_entries(hass, "template") if "template" in hass.config.components else ([], [])
    return (automations if isinstance(automations, list) else [], scripts if isinstance(scripts, dict) else {},
            templates if isinstance(templates, list) else [])


# The entity lists of a YAML ``template:`` entry, each a list of entities with an optional unique id.
_TEMPLATE_PLATFORMS = ("sensor", "binary_sensor", "button", "number", "select", "switch", "image", "weather",
                       "light", "cover", "fan", "lock", "vacuum", "alarm_control_panel", "event", "update")


def _template_entity(ctx: ScanContext, config: dict[str, Any]) -> str | None:
    """The first entity a YAML ``template:`` entry makes that the registry knows by its unique id."""
    prefix = config.get("unique_id") if isinstance(config.get("unique_id"), str) else None
    for platform in _TEMPLATE_PLATFORMS:
        for item in items if isinstance(items := config.get(platform), list) else []:
            if isinstance(item, dict) and isinstance(unique := item.get("unique_id"), str) and unique:
                key = f"{prefix}-{unique}" if prefix else unique
                if (entity_id := ctx.entities.async_get_entity_id(platform, "template", key)) is not None:
                    return entity_id
    return None


def _gone_entities(ctx: ScanContext, config: Any) -> list[str]:
    """The entities a config names that are gone, less any a guardrail hides."""
    named = {ident.lower() for _path, _kind, ident in entity_references(config)}
    return [item for item in sorted(named) if valid_entity_id(item) and item not in ctx.prohibited
            and _entity_gone(ctx, item)][:MAX_SPOTS]


def template_helper_fix(ctx: ScanContext, entity_id: str | None) -> dict[str, Any] | None:
    """The fix a Template helper's finding carries: its options edited by its domain and unique id."""
    entry = ctx.entities.async_get(entity_id) if entity_id else None
    if entry is None or entry.platform != "template" or not entry.unique_id:
        return None
    return {"kind": "edit_template_helper", "tool": "edit_helper", "target": entry.unique_id,
            "choices": [entry.domain], "entity": entry.entity_id}


def template_holders(ctx: ScanContext, written: list[Any]) -> list[tuple[str, str, Any, str | None, str, str]]:
    """(kind, ident, config, entity, name, manual) for each Template helper and YAML ``template:`` entry."""
    holders: list[tuple[str, str, Any, str | None, str, str]] = []
    for entry in ctx.hass.config_entries.async_entries("template"):
        if entry.disabled_by is not None:
            continue
        entity = next(iter(er.async_entries_for_config_entry(ctx.entities, entry.entry_id)), None)
        entity_id = entity.entity_id if entity is not None else None
        holders.append(("helper", entity_id or entry.entry_id, dict(entry.options), entity_id,
                        entry.title or entity_id or entry.entry_id, "open_in_ha"))
    for index, config in enumerate(written):
        if not isinstance(config, dict):
            continue
        entity_id = _template_entity(ctx, config)
        state = ctx.hass.states.get(entity_id) if entity_id else None
        holders.append(("template", entity_id or f"template:{index}", config, entity_id,
                        state.name if state is not None else f"template [{index}]", "yaml_edit"))
    return holders


async def config_findings(ctx: ScanContext, registries: _Registries | None = None) -> list[Finding]:
    """Broken references in automations and scripts other than missing entities."""
    automations, scripts, templates = await ctx.hass.async_add_executor_job(_read_holders, ctx.hass)
    states = {str(state.attributes.get("id")): state for state in ctx.hass.states.async_all("automation")
              if state.attributes.get("id")}
    holders = [("automation", str(config.get("id") or ""), config, states.get(str(config.get("id") or "")))
               for config in automations if isinstance(config, dict)]
    holders += [("script", key, config, ctx.hass.states.get(f"script.{key}"))
                for key, config in scripts.items() if isinstance(config, dict)]
    if registries is None:
        registries = _Registries(ctx)
        await registries.async_read_users(ctx.hass)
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
        fix = {"kind": f"edit_{kind}", "tool": f"edit_{kind}", "target": ident} if writable else None
        findings += _holder_findings(ctx, kind, ident or name, name, spots, entity_id, fix, "yaml_edit")
    if ctx.excluded_integration("template"):
        return findings
    for kind, ident, config, entity_id, name, manual in template_holders(ctx, templates):
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        ctx.cover(SECTION).checked += 1
        if kind == "template" and (gone := _gone_entities(ctx, config)):
            # get_relationships reads a Template helper's entities, never those of a YAML entry.
            removed = {item: when for item in gone if (when := ctx.removed_at(item))}
            findings.append(Finding(
                SECTION, BROKEN, "medium", kind, ident, name, params={"count": len(gone)},
                evidence={"missing_entities": gone, **({"removed": removed} if removed else {})}, manual=manual,
                agent_hidden=entity_id is not None and entity_id in ctx.prohibited))
        if spots := await holder_spots(ctx, kind, config, registries, offered, budget):
            fix = template_helper_fix(ctx, entity_id) if kind == "helper" else None
            findings += _holder_findings(ctx, kind, ident, name, spots, entity_id, fix, manual)
    return findings


def _holder_findings(ctx: ScanContext, kind: str, ident: str, name: str, spots: dict[str, list[dict[str, Any]]],
                     entity_id: str | None, fix: dict[str, Any] | None, manual: str) -> list[Finding]:
    """One finding per problem of one holder. Only an automation's problems rank high."""
    findings = []
    for problem, found in sorted(spots.items()):
        severity = _SEVERITY[problem]
        if kind != "automation" and severity == "high":
            severity = "medium"
        findings.append(Finding(
            SECTION, problem, severity, kind, ident, name, params={"count": len(found)},
            evidence={"refs": found[:MAX_SPOTS]}, fix=fix, manual=None if fix else manual,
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
    """Dashboard resources whose file is gone, and cards loaded twice under different URLs. The same URL
    listed twice loads once: a browser runs a module it already has only the first time."""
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
        same_card = by_file.setdefault(resource_key(url), [])
        if url not in same_card:
            same_card.append(url)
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
    """Every check of this module, dashboard_checks.py, setting_references.py and value_checks.py, in one
    list for the references section."""
    registries = _Registries(ctx)
    await registries.async_read_users(ctx.hass)
    return [*await config_findings(ctx, registries), *await dashboard_findings(ctx, registries),
            *await pipeline_findings(ctx), *await energy_findings(ctx), *await resource_findings(ctx),
            *await person_findings(ctx), *await setting_findings(ctx), *await value_findings(ctx)]
