"""What depends on an offline device, so an outage is weighed by what it breaks and not only by how long.

An offline device's finding gets ``used_by``: the enabled automations, scripts, scenes, groups,
dashboards and integration entries that refer to any of its entities, and whether Assist can reach one.
References come from the same sources ``get_relationships`` and the unused helper check read: the stored
automations, scripts, scenes and groups, every dashboard, integration entries, Home Assistant's own
reference graph and YAML files under the configuration folder. Only what the grant may read is counted.

A device nothing uses, with every source read, drops one severity step; a safety device (smoke, gas,
water, a lock, an alarm panel, a siren) never does. When a source cannot be read the answer is "can't
tell": ``used_by`` says ``unknown`` and the severity stays as the age made it.
"""

from __future__ import annotations

from typing import Any

from homeassistant.helpers import entity_registry as er

from ..policy_engine import entity_exposed_to_assist
from ..tools.discovery import (
    _relationship_config_entries, _relationship_dashboards, _relationship_graph_hits, _scan_relationships,
)
from .context import ScanContext
from .findings import SEVERITIES, Finding
from .unused import yaml_mentions

# Entities whose outage is a safety matter whatever refers to them.
SAFETY_DOMAINS = frozenset({"lock", "alarm_control_panel", "siren"})
SAFETY_SENSOR_CLASSES = frozenset({"smoke", "gas", "carbon_monoxide", "moisture", "safety"})
# More entities than this across the offline devices is a home too large to search in one scan: can't tell.
MAX_SCOPE = 200
# How each kind of reference is counted in ``used_by``.
_COUNTED = {"automation": "automations", "script": "scripts", "scene": "scenes", "group": "groups",
            "dashboard": "dashboards", "config_entry": "integrations"}


def _consumer_entity(registry: er.EntityRegistry, kind: str, consumer_id: str) -> str | None:
    """The entity a stored automation, script, scene or group runs as, so the walk and the graph agree."""
    if kind == "script":
        return f"script.{consumer_id}"
    if kind == "group":
        return f"group.{consumer_id}"
    if kind == "automation":
        return registry.async_get_entity_id("automation", "automation", consumer_id)
    if kind == "scene":
        return registry.async_get_entity_id("scene", "homeassistant", consumer_id)
    return None


async def references(ctx: ScanContext, scope: set[str]) -> dict[str, set[tuple[str, str]]] | None:
    """Each entity in scope's referrers as (kind, id): an entity id for what runs as an entity, a dashboard
    path or entry id otherwise, and ("yaml", "") for a mention in a file. None when a source cannot be read."""
    hass = ctx.hass
    dashboards, skipped = await _relationship_dashboards(hass)
    entries = _relationship_config_entries(hass)
    consumers, _refs, unreadable = await hass.async_add_executor_job(_scan_relationships, hass, scope, dashboards, entries)
    if skipped or unreadable:
        return None
    hits, gaps, _read = await _relationship_graph_hits(hass, scope)
    if gaps:
        return None
    registry = er.async_get(hass)
    found: dict[str, set[tuple[str, str]]] = {entity_id: set() for entity_id in scope}
    for consumer in consumers:
        kind = consumer["kind"]
        ident = _consumer_entity(registry, kind, str(consumer["id"])) or str(consumer["id"])
        for item in consumer["entities"]:
            found.setdefault(item["entity_id"], set()).add((kind, ident))
    for kind, consumer_entity, target in hits:
        found.setdefault(target, set()).add((kind, consumer_entity))
    quiet = {entity_id for entity_id, refs in found.items() if not refs}
    mentioned = await hass.async_add_executor_job(yaml_mentions, hass.config.config_dir, quiet) if quiet else set()
    if mentioned is None:
        return None
    for entity_id in mentioned:
        found[entity_id].add(("yaml", ""))
    return found


def _safety(ctx: ScanContext, entity_ids: list[str]) -> bool:
    for entity_id in entity_ids:
        state = ctx.hass.states.get(entity_id)
        device_class = state.attributes.get("device_class") if state is not None else None
        if entity_id.split(".", 1)[0] in SAFETY_DOMAINS or device_class in SAFETY_SENSOR_CLASSES:
            return True
    return False


def _used_by(ctx: ScanContext, refs: set[tuple[str, str]], exposed: bool) -> dict[str, Any]:
    """What refers to the device, counted by kind: only enabled automations, and only what the grant reads."""
    counts: dict[str, int] = {}
    seen: set[tuple[str, str]] = set()
    for kind, ident in refs:
        name = _COUNTED.get(kind)
        if name is None or (kind, ident) in seen:
            continue
        if "." in ident and kind in ("automation", "script", "scene", "group"):
            if not ctx.readable(ident):
                continue
            state = ctx.hass.states.get(ident)
            if kind == "automation" and state is not None and state.state == "off":
                continue
        seen.add((kind, ident))
        counts[name] = counts.get(name, 0) + 1
    if any(kind == "yaml" for kind, _ident in refs):
        counts["yaml"] = True
    if exposed:
        counts["assist"] = True
    return counts


async def weigh_offline(ctx: ScanContext, findings: list[Finding]) -> None:
    """Add ``used_by`` and ``safety`` to each offline device finding, and lower one nothing uses by a step."""
    offline = [finding for finding in findings if finding.problem == "device_offline"]
    if not offline:
        return
    members: dict[str, list[str]] = {}
    for finding in offline:
        entries = er.async_entries_for_device(ctx.entities, finding.object_id)
        members[finding.object_id] = [entry.entity_id for entry in entries if ctx.readable(entry.entity_id)]
    scope = {entity_id for ids in members.values() for entity_id in ids}
    refs = await references(ctx, scope) if 0 < len(scope) <= MAX_SCOPE else None
    for finding in offline:
        ids = members[finding.object_id]
        safety = _safety(ctx, ids)
        if safety:
            finding.evidence["safety"] = True
        if refs is None:
            finding.evidence["used_by"] = "unknown"
            continue
        used = _used_by(ctx, set().union(*(refs.get(entity_id, set()) for entity_id in ids)),
                        any(entity_exposed_to_assist(ctx.hass, entity_id) for entity_id in ids))
        finding.evidence["used_by"] = used
        if not used and not safety:
            finding.severity = SEVERITIES[min(SEVERITIES.index(finding.severity) + 1, len(SEVERITIES) - 1)]
