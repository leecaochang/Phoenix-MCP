"""States and attributes an entity can never have, named in automations and scripts: part of the
``references`` section.

A state trigger or condition waits for a state the entity never takes (``to: "On"``, ``to: true``,
which Core reads as the text ``True``), or reads an attribute the entity does not have. Only what can
be proved is reported: a state only where the set is closed (a select's options, a climate entity's
modes, the on and off domains and the fixed states Core's own enums list for locks, covers, alarms,
valves, vacuums, lawn mowers and media players), and an attribute only when neither the entity now
nor its recorded history has it, and that history shows it in two states at least: some attributes
exist only in some states (a light's brightness while it is on). Attribute values are not judged.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
from typing import Any

from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant, State, valid_entity_id

from ..component_guard import ComponentNotLoaded, imported_module
from ..tools.discovery import _domain_entries
from .context import ScanContext, writable_by_grant
from .findings import Finding

SECTION = "references"
STATE_IMPOSSIBLE = "state_value_impossible"
ATTRIBUTE_UNKNOWN = "attribute_unknown"
MAX_SPOTS = 10
HISTORY_DAYS = 14
_MAX_DEPTH = 24
_ALWAYS = frozenset({STATE_UNAVAILABLE, STATE_UNKNOWN})
_ON_OFF_DOMAINS = frozenset({"binary_sensor", "switch", "input_boolean", "light", "fan", "siren", "remote",
                             "humidifier", "automation", "script", "update", "schedule"})
# Domains whose states Core lists in an enum of its own: (module, enum).
_STATE_ENUMS = {
    "lock": ("homeassistant.components.lock.const", "LockState"),
    "cover": ("homeassistant.components.cover.const", "CoverState"),
    "valve": ("homeassistant.components.valve", "ValveState"),
    "alarm_control_panel": ("homeassistant.components.alarm_control_panel.const", "AlarmControlPanelState"),
    "vacuum": ("homeassistant.components.vacuum.const", "VacuumActivity"),
    "lawn_mower": ("homeassistant.components.lawn_mower.const", "LawnMowerActivity"),
    "media_player": ("homeassistant.components.media_player.const", "MediaPlayerState"),
}
_STATE_KEYS = ("to", "from", "not_to", "not_from", "state")


def closed_states(state: State) -> frozenset[str] | None:
    """Every state an entity can take, or None when the set is open (a sensor, a person's zone)."""
    domain = state.domain
    if domain in ("select", "input_select"):
        options = state.attributes.get("options")
        return frozenset(map(str, options)) if isinstance(options, list) and options else None
    if domain == "climate":
        modes = state.attributes.get("hvac_modes")
        return frozenset(map(str, modes)) if isinstance(modes, list) and modes else None
    if domain in _ON_OFF_DOMAINS:
        return frozenset({STATE_ON, STATE_OFF})
    if domain in _STATE_ENUMS:
        module, name = _STATE_ENUMS[domain]
        try:
            return frozenset(str(item) for item in getattr(imported_module(module), name))
        except (ComponentNotLoaded, AttributeError):
            return None
    return None


def _listed(value: Any) -> list[Any]:
    return value if isinstance(value, list) else [value]


def _templated(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def state_spots(config: Any, path: str = "config", depth: int = 0) -> Iterator[tuple[str, str, str | None, str | None]]:
    """(path, entity, attribute, state) for each state trigger and condition: one row per entity and
    state named, ``state`` None when only an attribute is named. A boolean reads as Core reads it."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(config, list):
        for index, item in enumerate(config):
            yield from state_spots(item, f"{path}[{index}]", depth + 1)
        return
    if not isinstance(config, dict) or config.get("enabled", True) is False:
        return
    kind = config.get("trigger", config.get("platform", config.get("condition")))
    if kind in ("state", "numeric_state"):
        attribute = config.get("attribute") if isinstance(config.get("attribute"), str) else None
        entities = [item.lower() for item in _listed(config.get("entity_id")) if isinstance(item, str)
                    and not _templated(item)]
        for entity in entities:
            if attribute:
                yield f"{path}.attribute", entity, attribute, None
            elif kind == "state":
                for key in _STATE_KEYS:
                    for index, value in enumerate(_listed(config.get(key)) if key in config else []):
                        if isinstance(value, bool) or (isinstance(value, str) and not _templated(value)):
                            where = f"{path}.{key}" + (f"[{index}]" if isinstance(config.get(key), list) else "")
                            yield where, entity, None, str(value)
    for key, value in config.items():
        if key not in ("variables", "trigger_variables", "data", "event_data") and isinstance(value, (dict, list)):
            yield from state_spots(value, f"{path}.{key}", depth + 1)


def _read_holders(hass: HomeAssistant) -> list[tuple[str, str, dict[str, Any]]]:
    automations, _gaps = _domain_entries(hass, "automation")
    scripts, _more = _domain_entries(hass, "script")
    holders = [("automation", str(config.get("id") or ""), config) for config in
               (automations if isinstance(automations, list) else []) if isinstance(config, dict)]
    holders += [("script", key, config) for key, config in (scripts if isinstance(scripts, dict) else {}).items()
                if isinstance(config, dict)]
    return holders


async def _attributes_seen(ctx: ScanContext, entity_ids: list[str]) -> dict[str, set[str] | None] | None:
    """Every attribute each entity held over the history kept, None for one whose history shows fewer
    than two states, and None for all without a recorder to ask."""
    hass = ctx.hass
    if not entity_ids or "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance, history

    start = ctx.now - timedelta(days=HISTORY_DAYS)

    def read() -> dict[str, set[str] | None]:
        rows = history.get_significant_states(hass, start, ctx.now, entity_ids, None, False, False, False, False)
        out: dict[str, set[str] | None] = {}
        for entity_id, states in rows.items():
            held = [row for row in states if isinstance(row, State)]
            changed = len({row.state for row in held if row.state not in _ALWAYS}) >= 2
            out[entity_id] = {key for row in held for key in row.attributes} if changed else None
        return out

    return await get_instance(hass).async_add_executor_job(read)


async def value_findings(ctx: ScanContext) -> list[Finding]:
    """One finding per automation or script and problem. A switched-off automation, an entity a
    guardrail hides or one that is gone (references_broken's) is left alone."""
    hass = ctx.hass
    holders = await hass.async_add_executor_job(_read_holders, hass)
    automation_states = {str(state.attributes.get("id")): state for state in hass.states.async_all("automation")
                         if state.attributes.get("id")}
    found: list[tuple[str, str, dict[str, Any], State | None, dict[str, list[dict[str, Any]]]]] = []
    asked: set[str] = set()
    for kind, ident, config in holders:
        state = automation_states.get(ident) if kind == "automation" else hass.states.get(f"script.{ident}")
        if state is not None and ctx.excluded_entity(state.entity_id):
            ctx.skip_excluded(state.entity_id)
            continue
        if kind == "automation" and state is not None and state.state != STATE_ON:
            continue
        ctx.cover(SECTION).checked += 1
        spots: dict[str, list[dict[str, Any]]] = {}
        for path, entity, attribute, value in state_spots(config):
            target = hass.states.get(entity) if valid_entity_id(entity) else None
            if target is None or entity in ctx.prohibited or not ctx.readable(entity):
                continue
            if attribute is not None:
                if target.state not in _ALWAYS and attribute not in target.attributes:
                    spots.setdefault(ATTRIBUTE_UNKNOWN, []).append(
                        {"path": path, "kind": "attribute", "entity": entity, "id": attribute})
                    asked.add(entity)
            elif value not in _ALWAYS and (states := closed_states(target)) is not None and value not in states:
                spots.setdefault(STATE_IMPOSSIBLE, []).append(
                    {"path": path, "kind": "state", "entity": entity, "id": value})
        if spots:
            found.append((kind, ident, config, state, spots))
    seen = await _attributes_seen(ctx, sorted(asked))
    findings: list[Finding] = []
    for kind, ident, config, state, spots in found:
        if ATTRIBUTE_UNKNOWN in spots:
            # Proved only by a history that never held it; without a recorder nothing is said.
            kept = [spot for spot in spots[ATTRIBUTE_UNKNOWN] if seen is not None
                    and (held := seen.get(spot["entity"])) is not None and spot["id"] not in held]
            spots = {**spots, ATTRIBUTE_UNKNOWN: kept} if kept else {k: v for k, v in spots.items() if k != ATTRIBUTE_UNKNOWN}
        if not spots:
            continue
        name = str(config.get("alias") or (state.name if state is not None else ident) or kind)
        writable = bool(ident) and await writable_by_grant(ctx, kind, ident)
        for problem, listed in sorted(spots.items()):
            findings.append(Finding(
                SECTION, problem, "medium", kind, ident or name, name, params={"count": len(listed)},
                evidence={"refs": listed[:MAX_SPOTS]},
                fix={"kind": f"edit_{kind}", "tool": f"edit_{kind}", "target": ident} if writable else None,
                manual=None if writable else "yaml_edit",
                agent_hidden=state is not None and state.entity_id in ctx.prohibited))
    return findings
