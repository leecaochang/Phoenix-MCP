"""What an automation refers to: entities by role, the entities a target selector covers, the
entities its service calls act on, and an entity's purpose-specific triggers and conditions.
"""

from __future__ import annotations

from collections.abc import Callable
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.condition import async_get_all_descriptions as async_get_all_condition_descriptions
from homeassistant.helpers.trigger import async_get_all_descriptions as async_get_all_trigger_descriptions

from .device_semantics import device_registry_snapshot
from .helpers import log_fail_open

_LOGGER = logging.getLogger(__name__)

# Home Assistant configs use singular and plural section keys depending on age and editor.
_SECTION_KEYS = {
    "trigger": ("trigger", "triggers"),
    "condition": ("condition", "conditions"),
    "action": ("action", "actions"),
}
# Selector keys that reference entities indirectly: device triggers and conditions, and the target
# blocks of purpose-specific triggers. Only the registries can resolve them.
_TARGET_KEYS = ("area_id", "device_id", "floor_id", "label_id")
_EXCLUDE_SIBLINGS = ("entity_id", *_TARGET_KEYS)
# A walk stops at this depth or node count, so a hostile config cannot exhaust the loop.
_MAX_DEPTH = 100
_MAX_NODES = 100_000


class AutomationConfigError(ValueError):
    """An automation configuration that is not an object, is cyclic, or is too large to walk."""


def _check_structure(config: dict[str, Any]) -> None:
    """Refuse cycles (shared YAML aliases are fine) and configs past the depth or size bound."""
    active: set[int] = set()
    complete: set[int] = set()
    stack: list[tuple[Any, bool, int]] = [(config, False, 0)]
    visited = 0
    while stack:
        node, leaving, depth = stack.pop()
        if not isinstance(node, dict | list):
            continue
        identity = id(node)
        if leaving:
            active.discard(identity)
            complete.add(identity)
            continue
        visited += 1
        if identity in active:
            raise AutomationConfigError("cyclic automation configuration")
        if depth > _MAX_DEPTH or visited > _MAX_NODES:
            raise AutomationConfigError("automation configuration exceeds the depth or size limit")
        if identity in complete:
            continue
        active.add(identity)
        stack.append((node, True, depth))
        values = node.values() if isinstance(node, dict) else node
        stack.extend((value, False, depth + 1) for value in values)


def _split_ids(value: Any) -> set[str]:
    items = [value] if isinstance(value, str) else [v for v in value if isinstance(v, str)] if isinstance(value, list) else []
    return {part.strip().lower() for item in items for part in item.split(",") if part.strip()}


def _collect_references(node: Any, entities: set[str], targets: set[tuple[str, str]]) -> None:
    pending = [node]
    visited: set[int] = set()
    while pending:
        current = pending.pop()
        if not isinstance(current, dict | list) or id(current) in visited:
            continue
        visited.add(id(current))
        if isinstance(current, list):
            pending.extend(current)
            continue
        for key, value in current.items():
            if key in ("entity_id", "zone"):
                entities.update(_split_ids(value))
            elif key in _TARGET_KEYS:
                if isinstance(value, str):
                    targets.add((key, value))
                elif isinstance(value, list):
                    targets.update((key, v) for v in value if isinstance(v, str))
            elif key == "exclude" and any(k in current for k in _EXCLUDE_SIBLINGS):
                # A target's exclude block names what the automation does not reach.
                continue
            else:
                pending.append(value)


def entities_by_role(
    config: dict[str, Any], expand_target: Callable[[str, str], list[str]] | None = None,
) -> dict[str, set[str]]:
    """The entity IDs an automation references, keyed by trigger, condition and action.

    ``expand_target(kind, ref)`` resolves each area, device, floor or label selector to the
    entities it covers; without it those references are invisible. Raises
    AutomationConfigError for a config that is not an object, is cyclic or is too large.
    """
    if not isinstance(config, dict):
        raise AutomationConfigError("automation configuration must be an object")
    _check_structure(config)
    result: dict[str, set[str]] = {}
    for role, keys in _SECTION_KEYS.items():
        entities: set[str] = set()
        targets: set[tuple[str, str]] = set()
        for key in keys:
            if key in config:
                _collect_references(config[key], entities, targets)
        if expand_target is not None:
            for kind, ref in targets:
                entities.update(item.strip().lower() for item in expand_target(kind, ref))
        result[role] = entities
    return result


_ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_SELECTOR_KEYS = frozenset({"entity_id", "device_id", "area_id", "floor_id", "label_id"})


def _calls(config: Any) -> list[dict[str, Any]]:
    """Every service call in an automation or script: a mapping with an ``action`` or ``service`` name.

    Triggers and conditions are not calls. Raises AutomationConfigError for a config that is cyclic or
    too large.
    """
    if not isinstance(config, dict | list):
        return []
    _check_structure(config if isinstance(config, dict) else {"actions": config})
    found: list[dict[str, Any]] = []
    pending = [config]
    visited: set[int] = set()
    while pending:
        current = pending.pop()
        if not isinstance(current, dict | list) or id(current) in visited:
            continue
        visited.add(id(current))
        if isinstance(current, list):
            pending.extend(current)
        elif isinstance(current.get("action"), str) or isinstance(current.get("service"), str):
            found.append(current)
        else:
            pending.extend(current.values())
    return found


def called_entities(
    config: Any, expand_target: Callable[[str, str], list[str]] | None = None,
) -> set[str]:
    """The entity IDs the service calls of an automation or script act on, never its triggers or conditions.

    The entities are the ones a call's target and data name, and with ``expand_target`` the ones its
    area, device, floor and label selectors cover. Raises AutomationConfigError for a config that is
    cyclic or too large.
    """
    entities: set[str] = set()
    targets: set[tuple[str, str]] = set()
    for call in _calls(config):
        _collect_references(call, entities, targets)
    if expand_target is not None:
        for kind, ref in targets:
            entities.update(item.strip().lower() for item in expand_target(kind, ref))
    # A template or "all" names no entity; dynamic_call_count counts those.
    return {item for item in entities if _ENTITY_ID.fullmatch(item)}


def _selector_values(node: Any, under_selector: bool = False) -> list[str]:
    """Every text a call's entity, device, area, floor and label selectors hold, nested ones included."""
    if isinstance(node, str):
        return [node] if under_selector else []
    if isinstance(node, list):
        return [text for item in node for text in _selector_values(item, under_selector)]
    if isinstance(node, dict):
        return [text for key, value in node.items() for text in _selector_values(value, under_selector or key in _SELECTOR_KEYS)]
    return []


def dynamic_call_count(config: Any) -> int:
    """How many service calls act on a target no entity ID names: a template, or ``all``.

    What such a call reaches is decided when it runs, so it cannot be judged when it is saved.
    """
    return sum(
        1 for call in _calls(config)
        if any("{{" in text or "{%" in text or text.strip().lower() == "all" for text in _selector_values(call))
    )


def build_expand_target(hass: HomeAssistant) -> Callable[[str, str], list[str]]:
    """Resolve device, area, floor and label selectors to the entities they cover. Event loop only.

    Inclusive, unlike service-target expansion: only disabled entries are left out, and the
    result is unscoped, so a caller showing it to an access key filters it first. A failure
    returns no entities.
    """

    def _device_entities(ent_reg: Any, device_id: str) -> list[str]:
        # A targeted parent device reaches its child devices' entities too.
        return [
            e.entity_id
            for target_id in (device_id, *device_registry_snapshot(hass).part_ids(device_id))
            for e in er.async_entries_for_device(ent_reg, target_id)
            if e.disabled_by is None
        ]

    def _area_entities(ent_reg: Any, area_id: str) -> list[str]:
        out = [e.entity_id for e in er.async_entries_for_area(ent_reg, area_id) if e.disabled_by is None]
        for device in dr.async_entries_for_area(dr.async_get(hass), area_id):
            out.extend(e.entity_id for e in er.async_entries_for_device(ent_reg, device.id)
                       if e.disabled_by is None and e.area_id is None)
        return out

    def _expand_target(kind: str, ref: str) -> list[str]:
        try:
            ent_reg = er.async_get(hass)
            if kind == "device_id":
                return _device_entities(ent_reg, ref)
            if kind == "area_id":
                return _area_entities(ent_reg, ref)
            if kind == "floor_id":
                return [eid for area in ar.async_entries_for_floor(ar.async_get(hass), ref)
                        for eid in _area_entities(ent_reg, area.id)]
            if kind == "label_id":
                out = [e.entity_id for e in er.async_entries_for_label(ent_reg, ref) if e.disabled_by is None]
                for device in dr.async_entries_for_label(dr.async_get(hass), ref):
                    out.extend(_device_entities(ent_reg, device.id))
                return out
        except Exception as exc:  # an unreadable registry leaves the reference unexpanded
            log_fail_open(_LOGGER, "an automation target could not be expanded to its entities", exc)
        return []

    return _expand_target


def _numeric_threshold_example(nt_spec: dict[str, Any]) -> dict[str, Any]:
    """A numeric_threshold selector's config value, {type, value: {number, unit_of_measurement}}."""
    number = nt_spec.get("number") or {}
    lo, hi = number.get("min"), number.get("max")
    if isinstance(lo, (int, float)) and isinstance(hi, (int, float)):
        example_number: float = round((lo + hi) / 2)
    elif isinstance(lo, (int, float)):
        example_number = round(lo)
    else:
        example_number = 20
    value: dict[str, Any] = {"number": example_number}
    unit_list = nt_spec.get("unit_of_measurement")
    if isinstance(unit_list, list) and unit_list:
        value["unit_of_measurement"] = unit_list[0]
    elif isinstance(number.get("unit_of_measurement"), str):
        value["unit_of_measurement"] = number["unit_of_measurement"]
    return {"type": "above", "value": value}


def _moment_example_config(moment_id: str, kind: str, entity_id: str, schema: dict[str, Any]) -> dict[str, Any] | None:
    """A minimal valid config for a moment, or None where the selector's serialization is unknown."""
    options: dict[str, Any] = {}
    for field_name, field_spec in (schema.get("fields") or {}).items():
        selector = field_spec.get("selector") or {}
        if "numeric_threshold" in selector:
            options[field_name] = _numeric_threshold_example(selector["numeric_threshold"])
    if not options:
        return None
    key = "condition" if kind == "condition" else "trigger"
    return {key: moment_id, "target": {"entity_id": entity_id}, "options": options}


async def async_semantic_moments(hass: HomeAssistant, entity_id: str) -> list[dict[str, Any]] | None:
    """The purpose-specific triggers and conditions Home Assistant offers for one entity, or None.

    Each moment carries an ``example`` where its serialization is known, else its form
    ``schema``. Any failure, including a moved Home Assistant module, returns None.
    """
    try:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.websocket_api.automation import (
            async_get_conditions_for_target,
            async_get_triggers_for_target,
        )

        target = {"entity_id": entity_id}
        triggers = await async_get_triggers_for_target(hass, target, False)
        conditions = await async_get_conditions_for_target(hass, target, False)
    except Exception as exc:  # the field is left out, never the tool broken
        log_fail_open(_LOGGER, "an entity's semantic moments could not be read", exc)
        return None

    schemas: dict[str, dict[str, Any]] = {"trigger": {}, "condition": {}}
    for kind, describe in (("trigger", async_get_all_trigger_descriptions),
                           ("condition", async_get_all_condition_descriptions)):
        try:
            schemas[kind] = await describe(hass)
        except Exception as exc:  # schemas are best-effort; the ids still stand
            log_fail_open(_LOGGER, f"semantic moments have no {kind} schemas", exc)

    moments: list[dict[str, Any]] = []
    for kind, ids in (("trigger", triggers), ("condition", conditions)):
        for key in sorted(ids):
            entry: dict[str, Any] = {"id": key, "kind": kind}
            if schema := schemas[kind].get(key):
                # The schema is the frontend's form descriptor, not authorable config, so a
                # worked example replaces it where one can be made.
                if example := _moment_example_config(key, kind, entity_id, schema):
                    entry["example"] = example
                else:
                    entry["schema"] = schema
            moments.append(entry)
    return moments
