"""Settings outside automations, scripts and dashboards that name things that are gone: part of the
``references`` section.

Alerts written in YAML whose watched entity or notify action is gone (such an alert never fires or
never reaches anyone), helpers set up in YAML whose source entity is gone, legacy notify groups
naming notify actions that are gone, areas whose temperature or humidity sensor is gone,
``customize:`` entries for entities that are gone, and mdi icons the frontend does not draw, set on
entities, areas, floors, labels and scripts.
Everything is read as written or as Core holds it; nothing runs.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.core_config import DATA_CUSTOMIZE
from homeassistant.helpers import area_registry as ar, floor_registry as fr, label_registry as lr
from homeassistant.util import slugify

from ..component_guard import ComponentNotLoaded, imported_module
from ..tools.discovery import _domain_entries
from .context import ScanContext, writable_by_grant
from .findings import Finding
from .icons import async_mdi_names, unknown_icon

SECTION = "references"
ALERT = "alert_reference_missing"
NOTIFY_GROUP = "notify_group_member_missing"
AREA_SENSOR = "area_sensor_missing"
CUSTOMIZE = "customize_entity_missing"
HELPER_SOURCE = "helper_source_missing"
ICON_MISSING = "icon_missing"
MAX_PARTS = 20
_AREA_SENSORS = ("temperature_entity_id", "humidity_entity_id")


def _gone(ctx: ScanContext, entity_id: str) -> bool:
    """An entity id that names nothing now, and that a guardrail does not hide."""
    return (valid_entity_id(entity_id) and entity_id not in ctx.prohibited
            and ctx.hass.states.get(entity_id) is None and ctx.entities.async_get(entity_id) is None)


def _notify_gone(hass: HomeAssistant, name: Any) -> bool:
    return isinstance(name, str) and bool(name) and not hass.services.has_service("notify", name)


# The YAML keys holding the entities each helper reads, by (domain, platform), from each platform's
# documented schema. ``*`` steps into every value of a mapping, ``[]`` into every item of a list.
_GROUP_DOMAINS = ("binary_sensor", "cover", "event", "fan", "light", "lock", "media_player", "sensor", "switch", "valve")
HELPER_SOURCES: dict[tuple[str, str], tuple[str, ...]] = {
    ("sensor", "min_max"): ("entity_ids",),
    ("sensor", "derivative"): ("source",),
    ("sensor", "integration"): ("source",),
    ("sensor", "statistics"): ("entity_id",),
    ("sensor", "filter"): ("entity_id",),
    ("sensor", "history_stats"): ("entity_id",),
    ("sensor", "mold_indicator"): ("indoor_temp_sensor", "outdoor_temp_sensor", "indoor_humidity_sensor"),
    ("binary_sensor", "threshold"): ("entity_id",),
    ("binary_sensor", "trend"): ("sensors.*.entity_id",),
    ("binary_sensor", "bayesian"): ("observations[].entity_id",),
    ("climate", "generic_thermostat"): ("heater", "target_sensor"),
    **{(domain, "group"): ("entities",) for domain in _GROUP_DOMAINS},
}
# Helper domains set up under their own key rather than as a platform.
HELPER_DOMAINS: dict[str, tuple[str, ...]] = {
    "utility_meter": ("source",), "compensation": ("source",), "generic_hygrostat": ("humidifier", "target_sensor"),
}
HELPER_ENTITY_DOMAIN = {"utility_meter": "sensor", "compensation": "sensor", "generic_hygrostat": "humidifier"}


def source_spots(node: Any, source: str) -> list[tuple[tuple[str | int, ...], str]]:
    """(steps, value) for each string a helper holds at one of its HELPER_SOURCES keys, as written."""
    return _spots(node, source.split("."))


def _spots(node: Any, keys: list[str], at: tuple[str | int, ...] = ()) -> list[tuple[tuple[str | int, ...], str]]:
    if not keys:
        values: list[tuple[tuple[str | int, ...], Any]] = (
            [((*at, index), value) for index, value in enumerate(node)] if isinstance(node, list) else [(at, node)])
        return [(steps, value) for steps, value in values if isinstance(value, str) and value]
    key, rest = keys[0], keys[1:]
    if key == "*":
        return [found for name, value in (node.items() if isinstance(node, dict) else [])
                for found in _spots(value, rest, (*at, name))]
    if key.endswith("[]"):
        items = node.get(key[:-2]) if isinstance(node, dict) else None
        return [found for index, item in enumerate(items if isinstance(items, list) else [])
                for found in _spots(item, rest, (*at, key[:-2], index))]
    return _spots(node.get(key) if isinstance(node, dict) else None, rest, (*at, key))


def _spot_text(steps: tuple[str | int, ...]) -> str:
    text = ""
    for step in steps:
        text += f"[{step}]" if isinstance(step, int) else f".{step}" if text else str(step)
    return text


def _read_helpers(hass: HomeAssistant) -> tuple[list[tuple[str, str, int | str, dict[str, Any]]], bool]:
    """(domain, platform, index or key, entry) for each helper written in YAML, and whether a branch
    could not be read."""
    found: list[tuple[str, str, int | str, dict[str, Any]]] = []
    unread = False
    for domain in sorted({domain for domain, _platform in HELPER_SOURCES}):
        entries, gaps = _domain_entries(hass, domain)
        unread = unread or bool(gaps)
        for index, entry in enumerate(entries if isinstance(entries, list) else []):
            if isinstance(entry, dict) and (domain, entry.get("platform")) in HELPER_SOURCES:
                found.append((domain, str(entry["platform"]), index, entry))
    for domain in HELPER_DOMAINS:
        entries, gaps = _domain_entries(hass, domain)
        unread = unread or bool(gaps)
        items = entries.items() if isinstance(entries, dict) else enumerate(entries if isinstance(entries, list) else [])
        found.extend((domain, domain, key, entry) for key, entry in items if isinstance(entry, dict))
    return found, unread


def _helper_entity(ctx: ScanContext, domain: str, platform: str, key: int | str, entry: dict[str, Any]) -> str | None:
    """The entity a YAML helper made, by its unique id, else by the name Core derives its entity id from."""
    entity_domain = HELPER_ENTITY_DOMAIN.get(domain, domain)
    unique_id = entry.get("unique_id")
    if isinstance(unique_id, str) and unique_id:
        if (entity_id := ctx.entities.async_get_entity_id(entity_domain, platform, unique_id)) is not None:
            return entity_id
    name = entry.get("name") if isinstance(entry.get("name"), str) else (key if isinstance(key, str) else None)
    candidate = f"{entity_domain}.{slugify(name)}" if name else None
    return candidate if candidate and ctx.hass.states.get(candidate) is not None else None


async def helper_findings(ctx: ScanContext) -> list[Finding]:
    """Helpers written in YAML whose source entity is gone, so they report nothing or a wrong value.
    Only helpers whose platform Core set up are read: a failed one is the integrations section's."""
    hass = ctx.hass
    components = hass.config.components
    helpers, unread = await hass.async_add_executor_job(_read_helpers, hass)
    if unread:
        ctx.could_not_check(SECTION)
    findings: list[Finding] = []
    for domain, platform, key, entry in helpers:
        loaded = platform in components if domain in HELPER_DOMAINS else f"{platform}.{domain}" in components
        if not loaded:
            continue
        entity_id = _helper_entity(ctx, domain, platform, key, entry)
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        ctx.cover(SECTION).checked += 1
        paths = HELPER_SOURCES.get((domain, platform)) or HELPER_DOMAINS[domain]
        missing = [{"field": _spot_text(steps), "value": value} for path in paths
                   for steps, value in source_spots(entry, path)
                   if _gone(ctx, value.lower())]
        if not missing:
            continue
        sensors = entry.get("sensors")
        shown = str(entry.get("name") or (key if isinstance(key, str) else None)
                    or (", ".join(map(str, sensors)) if isinstance(sensors, dict) and sensors else platform))
        state = hass.states.get(entity_id) if entity_id else None
        findings.append(Finding(
            SECTION, HELPER_SOURCE, "medium", "entity" if entity_id else "yaml_helper",
            entity_id or f"{domain}.{platform}:{key}", state.name if state is not None else shown,
            params={"count": len(missing)}, evidence={"missing_parts": missing}, manual="yaml_edit",
            agent_hidden=entity_id is not None and entity_id in ctx.prohibited))
    return findings


def _read_alerts(hass: HomeAssistant) -> tuple[dict[str, Any], bool]:
    """The alert entries as written, by object id, and whether a branch could not be read."""
    entries, gaps = _domain_entries(hass, "alert")
    return (entries if isinstance(entries, dict) else {}), bool(gaps)


async def alert_findings(ctx: ScanContext) -> list[Finding]:
    """Alerts whose watched entity or notify action is gone. Only alerts Core set up are read."""
    hass = ctx.hass
    if "alert" not in hass.config.components:
        return []
    alerts, unread = await hass.async_add_executor_job(_read_alerts, hass)
    if unread:
        ctx.could_not_check(SECTION)
    findings: list[Finding] = []
    for object_id, settings in sorted(alerts.items()):
        entity_id = f"alert.{object_id}"
        if not isinstance(settings, dict) or hass.states.get(entity_id) is None:
            continue
        if ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        ctx.cover(SECTION).checked += 1
        missing = []
        watched = settings.get("entity_id")
        if isinstance(watched, str) and _gone(ctx, watched.lower()):
            missing.append({"field": "entity_id", "value": watched})
        notifiers = settings.get("notifiers")
        for index, name in enumerate(notifiers if isinstance(notifiers, list) else []):
            if _notify_gone(hass, name):
                missing.append({"field": f"notifiers[{index}]", "value": f"notify.{name}"})
        if missing:
            state = hass.states.get(entity_id)
            findings.append(Finding(SECTION, ALERT, "medium", "entity", entity_id, state.name if state else object_id,
                                    params={"count": len(missing)}, evidence={"missing_parts": missing},
                                    manual="yaml_edit", agent_hidden=entity_id in ctx.prohibited))
    return findings


async def notify_group_findings(ctx: ScanContext) -> list[Finding]:
    """Legacy notify groups (``notify:`` with ``platform: group``) naming notify actions that are gone."""
    hass = ctx.hass
    if "notify" not in hass.config.components or "group" not in hass.config.components:
        return []
    try:
        services = imported_module("homeassistant.components.notify.legacy").NOTIFY_SERVICES
        group_platform = imported_module("homeassistant.components.group.notify").GroupNotifyPlatform
    except ComponentNotLoaded:
        return []
    findings: list[Finding] = []
    for platforms in (hass.data.get(services) or {}).values():
        for service in platforms:
            if not isinstance(service, group_platform):
                continue
            # HA-COUPLING POINT: the action a legacy notify service answers to is held only privately.
            name = getattr(service, "_service_name", None)
            if not isinstance(name, str) or not name:
                continue
            ctx.cover(SECTION).checked += 1
            members = service.entities if isinstance(service.entities, list) else []
            missing = [{"field": f"services[{index}].action", "value": f"notify.{member['action']}"}
                       for index, member in enumerate(members)
                       if isinstance(member, dict) and _notify_gone(hass, member.get("action"))]
            if missing:
                findings.append(Finding(SECTION, NOTIFY_GROUP, "medium", "service", f"notify.{name}", f"notify.{name}",
                                        params={"count": len(missing)}, evidence={"missing_parts": missing},
                                        manual="yaml_edit"))
    return findings


async def area_sensor_findings(ctx: ScanContext) -> list[Finding]:
    """Areas whose temperature or humidity sensor is gone, so the area shows neither."""
    findings: list[Finding] = []
    for area in ar.async_get(ctx.hass).async_list_areas():
        named = [(field, value) for field in _AREA_SENSORS if isinstance(value := getattr(area, field, None), str) and value]
        if not named:
            continue
        ctx.cover(SECTION).checked += 1
        missing = [{"field": field, "value": value} for field, value in named if _gone(ctx, value)]
        if missing:
            findings.append(Finding(SECTION, AREA_SENSOR, "low", "area", area.id, area.name,
                                    params={"count": len(missing)}, evidence={"missing_parts": missing},
                                    manual="open_in_ha"))
    return findings


async def customize_findings(ctx: ScanContext) -> list[Finding]:
    """``customize:`` entries for exact entity ids that are gone, in one finding. Domain and glob
    entries are left alone: they name no one entity."""
    values = ctx.hass.data.get(DATA_CUSTOMIZE)
    # HA-COUPLING POINT: Core keeps the exact entries only privately; get() merges them with the others.
    exact = getattr(values, "_exact", None)
    if not isinstance(exact, dict) or not exact:
        return []
    ctx.cover(SECTION).checked += 1
    missing = [{"field": "customize", "value": entity_id} for entity_id in sorted(exact)
               if isinstance(entity_id, str) and _gone(ctx, entity_id)]
    if not missing:
        return []
    return [Finding(SECTION, CUSTOMIZE, "low", "system", "customize", "customize",
                    params={"count": len(missing)}, evidence={"missing_parts": missing[:MAX_PARTS]},
                    manual="yaml_edit")]


def _read_scripts(hass: HomeAssistant) -> dict[str, Any]:
    scripts, _gaps = _domain_entries(hass, "script")
    return scripts if isinstance(scripts, dict) else {}


async def icon_findings(ctx: ScanContext) -> list[Finding]:
    """mdi icons the frontend does not draw. An entity's and a script's are each a finding with a fix
    (cleared or replaced, through the registry or the script editor); areas', floors' and labels' are
    one finding to change in Home Assistant. An entity a guardrail hides is not named."""
    hass = ctx.hass
    if (names := await async_mdi_names(hass)) is None:
        return []
    ctx.cover(SECTION).checked += 1
    findings: list[Finding] = []
    for entry in ctx.entities.entities.values():
        if entry.icon and entry.entity_id not in ctx.prohibited and unknown_icon(entry.icon, names) \
                and not ctx.excluded_entity(entry.entity_id):
            state = hass.states.get(entry.entity_id)
            findings.append(Finding(SECTION, ICON_MISSING, "low", "entity", entry.entity_id,
                                    state.name if state is not None else entry.entity_id,
                                    evidence={"missing_parts": [{"field": "icon", "value": entry.icon}]},
                                    fix={"kind": "entity_icon", "tool": "set_entity", "target": entry.entity_id}))
    if "script" in hass.config.components:
        scripts = await hass.async_add_executor_job(_read_scripts, hass)
        for key, config in sorted(scripts.items()):
            if not isinstance(config, dict) or not unknown_icon(config.get("icon"), names) \
                    or f"script.{key}" in ctx.prohibited or ctx.excluded_entity(f"script.{key}"):
                continue
            writable = await writable_by_grant(ctx, "script", key)
            findings.append(Finding(SECTION, ICON_MISSING, "low", "script", key, str(config.get("alias") or key),
                                    evidence={"missing_parts": [{"field": "icon", "value": config["icon"]}]},
                                    fix={"kind": "edit_script", "tool": "edit_script", "target": key} if writable else None,
                                    manual=None if writable else "yaml_edit"))
    places: list[tuple[str, Any]] = [(f"area:{area.id}", area.icon) for area in ar.async_get(hass).async_list_areas()]
    places += [(f"floor:{floor.floor_id}", floor.icon) for floor in fr.async_get(hass).async_list_floors()]
    places += [(f"label:{label.label_id}", label.icon) for label in lr.async_get(hass).async_list_labels()]
    missing = [{"field": field, "value": icon} for field, icon in places if unknown_icon(icon, names)]
    if missing:
        findings.append(Finding(SECTION, ICON_MISSING, "low", "system", "icons", "Icons", params={"count": len(missing)},
                                evidence={"missing_parts": missing[:MAX_PARTS]}, manual="open_in_ha"))
    return findings


async def setting_findings(ctx: ScanContext) -> list[Finding]:
    """Every check of this module, in one list."""
    return [*await alert_findings(ctx), *await helper_findings(ctx), *await notify_group_findings(ctx),
            *await area_sensor_findings(ctx), *await customize_findings(ctx), *await icon_findings(ctx)]
