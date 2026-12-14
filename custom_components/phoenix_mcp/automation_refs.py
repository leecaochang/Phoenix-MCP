"""What an automation refers to: entities by role, the entities a target selector covers, the
steps that act on something, and an entity's purpose-specific triggers and conditions.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
import json
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.condition import async_get_all_descriptions as async_get_all_condition_descriptions
from homeassistant.helpers.trigger import async_get_all_descriptions as async_get_all_trigger_descriptions
from jinja2 import TemplateSyntaxError, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment

from .device_semantics import device_registry_snapshot
from .helpers import log_fail_open
from .template_scope import is_template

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


# Nodes a template that always renders the same text may hold: fixed strings and their joins.
_FOLDABLE = (nodes.Const, nodes.Concat, nodes.Add)
_PARSER = ImmutableSandboxedEnvironment()
_FOLD_MAX_CHARS = 1000


def constant_template(value: Any) -> str | None:
    """The text a template always renders when it only joins fixed strings (``{{ 'light.' ~ 'lamp' }}``),
    else None: any name, call, filter or test depends on the run. Parsed, never rendered."""
    if not is_template(value) or len(value) > _FOLD_MAX_CHARS:
        return None
    try:
        tree = _PARSER.parse(value)
    except (TemplateSyntaxError, RecursionError):
        return None
    parts: list[str] = []
    for node in tree.body:
        if not isinstance(node, nodes.Output):
            return None
        for child in node.nodes:
            if isinstance(child, nodes.TemplateData):
                parts.append(child.data)
                continue
            if not isinstance(child, _FOLDABLE) or any(not isinstance(item, _FOLDABLE) for item in child.find_all(nodes.Node)):
                return None
            try:
                folded = child.as_const()
            except nodes.Impossible:
                return None
            if not isinstance(folded, str):
                return None
            parts.append(folded)
    return "".join(parts)


def entity_ids_in(value: Any) -> set[str]:
    """The entity IDs an ``entity_id`` value names: one ID, a comma-separated list or a list.

    A template names no entity until it runs, so a string holding one is left out whole, before a
    comma inside it could cut a piece that reads as an ID; one that only joins fixed strings always
    renders the same IDs, so it is read as them.
    """
    items = value if isinstance(value, list) else [value]
    kept = [constant_template(item) if is_template(item) else item for item in items]
    return _split_ids([item for item in kept if item is not None])


def _collect_references(
    node: Any, entities: set[str], targets: set[tuple[str, str]], *, templates: bool = False,
) -> None:
    # ``templates`` keeps every piece of a templated value, as the guardrail step reading has always
    # read a call; a reference report leaves templates out.
    split = _split_ids if templates else entity_ids_in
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
                entities.update(split(value))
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
_CALL_NAME_KEYS = ("action", "service", "service_template")
# A mapping with one of these as text is a trigger or a condition, which acts on nothing.
_NOT_A_STEP_KEYS = ("condition", "trigger", "platform")
_SELECTOR_KEYS = frozenset({"entity_id", *_TARGET_KEYS})
# Fields besides ``<something>_entity_id`` whose values Home Assistant reads as entities to act on.
_ENTITY_FIELDS = frozenset({"zone", "entities", "group_members", "snapshot_entities"})
_CALL_BODIES = ("target", "data", "data_template", "service_data")
# What a target decided while the steps run can be made of, beside the call itself.
_FEED_KEYS = frozenset({"variables", "trigger_variables", "for_each", "fields", "trigger", "triggers", "wait_for_trigger"})
_COSMETIC_KEYS = frozenset({"alias", "enabled", "metadata", "note", "continue_on_error"})
_TAG_TEXT = re.compile(r"^!(include|secret|env_var|input)")


@dataclass
class AuthoredSteps:
    """What one stored or authored configuration does: its service calls, device actions and scene steps.

    ``feeds`` holds the variables, loops and triggers a target decided at run time can be made of.
    ``unread`` is set when part of the configuration is kept elsewhere, such as an included file.
    """

    calls: list[dict[str, Any]] = field(default_factory=list)
    device_actions: list[dict[str, Any]] = field(default_factory=list)
    scenes: set[str] = field(default_factory=set)
    feeds: list[Any] = field(default_factory=list)
    unread: bool = False


def authored_steps(config: Any) -> AuthoredSteps:
    """Every step of an automation or script that acts on something, wherever it is nested.

    Triggers and conditions are not steps. Raises AutomationConfigError for a config that is cyclic or
    too large.
    """
    steps = AuthoredSteps()
    if not isinstance(config, dict | list):
        return steps
    _check_structure(config if isinstance(config, dict) else {"actions": config})
    pending = [config]
    visited: set[int] = set()
    while pending:
        current = pending.pop()
        if not isinstance(current, dict | list) or id(current) in visited:
            if isinstance(current, str) and current.startswith("!include"):
                steps.unread = True
            continue
        visited.add(id(current))
        if isinstance(current, list):
            pending.extend(current)
            continue
        if any(isinstance(current.get(key), str) for key in _CALL_NAME_KEYS):
            steps.calls.append(current)
            if "response_variable" in current:
                steps.feeds.append(current)
            continue
        steps.feeds.extend(value for key, value in current.items() if key in _FEED_KEYS)
        a_step = not any(isinstance(current.get(key), str) for key in _NOT_A_STEP_KEYS)
        if a_step and isinstance(current.get("device_id"), str) and isinstance(current.get("domain"), str):
            steps.device_actions.append(current)
            continue
        if isinstance(current.get("scene"), str) and current["scene"].strip().lower().startswith("scene."):
            steps.scenes.add(current["scene"].strip().lower())
        # The data of an event is what the event says, not something it acts on.
        an_event = isinstance(current.get("event"), str) or isinstance(current.get("event_type"), str)
        pending.extend(value for key, value in current.items() if not (an_event and key == "event_data"))
    return steps


def call_name(call: dict[str, Any]) -> str:
    """The service a call names, as Home Assistant reads it."""
    return next(str(call[key]).strip().lower() for key in _CALL_NAME_KEYS if isinstance(call.get(key), str))


def call_references(call: dict[str, Any]) -> tuple[set[str], set[tuple[str, str]], set[str]]:
    """(entities a call's target names, its other selectors, every other text in its data) of one call.

    The last holds what only its value can tell from an ordinary word: a script input, or a field a
    service reads as an entity under a name of its own.
    """
    entities: set[str] = set()
    targets: set[tuple[str, str]] = set()
    _collect_references(call, entities, targets, templates=True)
    values: set[str] = set()
    pending: list[Any] = [call.get(key) for key in _CALL_BODIES]
    while pending:
        current = pending.pop()
        if isinstance(current, str):
            values |= _split_ids(current)
        elif isinstance(current, list):
            pending.extend(current)
        elif isinstance(current, dict):
            pending.extend(key for key in current if isinstance(key, str))
            pending.extend(value for key, value in current.items()
                           if not (key == "exclude" and any(k in current for k in _EXCLUDE_SIBLINGS)))
    return entities, targets, values


def _names_entities(key: Any) -> bool:
    return isinstance(key, str) and (key in _SELECTOR_KEYS or key in _ENTITY_FIELDS or key.endswith("entity_id"))


def _selector_values(node: Any, under_selector: bool = False) -> list[str]:
    """Every text the entity, device, area, floor and label fields of a call hold, nested ones included."""
    if isinstance(node, str):
        return [node] if under_selector else []
    if isinstance(node, list):
        return [text for item in node for text in _selector_values(item, under_selector)]
    if isinstance(node, dict):
        if under_selector:  # an entities mapping: its keys name the entities, its values their states
            return [key for key in node if isinstance(key, str)]
        return [text for key, value in node.items() for text in _selector_values(value, _names_entities(key))]
    return []


def decided_at_run_time(call: dict[str, Any]) -> bool:
    """Whether no entity ID says what a call does or reaches: a template, ``all``, or a value kept elsewhere."""
    texts = [call_name(call), *(call[key] for key in _CALL_BODIES if isinstance(call.get(key), str)),
             *_selector_values(call)]
    return any("{{" in text or "{%" in text or text.strip().lower() == "all" or _TAG_TEXT.match(text.strip())
               for text in texts)


def run_time_call_key(call: dict[str, Any], feeds: list[Any]) -> str:
    """The content that decides what a run-time call reaches, to compare one configuration with another."""
    return json.dumps([{key: value for key, value in call.items() if key not in _COSMETIC_KEYS}, feeds],
                      sort_keys=True, default=str)


def build_expand_target(hass: HomeAssistant, *, strict: bool = False) -> Callable[[str, str], list[str]]:
    """Resolve device, area, floor and label selectors to the entities they cover. Event loop only.

    Inclusive, unlike service-target expansion: only disabled entries are left out, and the
    result is unscoped, so a caller showing it to an access key filters it first. A failure
    returns no entities, or with ``strict`` raises.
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
            if strict:
                raise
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
