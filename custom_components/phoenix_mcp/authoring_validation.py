"""Bounded, value-free diagnostics for HA automation and script authoring."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from difflib import get_close_matches
from traceback import format_tb
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from jinja2 import nodes
from jinja2.exceptions import TemplateSyntaxError
from jinja2.sandbox import ImmutableSandboxedEnvironment
from homeassistant.components.automation.config import PLATFORM_SCHEMA
from homeassistant.components.script.config import SCRIPT_ENTITY_SCHEMA
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers.condition import async_get_all_descriptions as async_get_all_condition_descriptions
from homeassistant.helpers.entity import entity_sources
from homeassistant.helpers.service import async_get_all_descriptions as async_get_all_service_descriptions
from homeassistant.helpers.trigger import async_get_all_descriptions as async_get_all_trigger_descriptions
from homeassistant.loader import IntegrationNotFound, async_get_integration

from .const import (
    AUTHORING_MAX_ERRORS, AUTHORING_MAX_PATH_DEPTH, AUTHORING_NATIVE_TEMPLATE_MAX, AUTHORING_TARGET_CHECK_MAX,
    REFERENCE_WARNING_MAX,
)
from .template_render import TemplateRenderError, TemplateWorkerBusyError, async_check_caller_templates
from .helpers import log_fail_open
from .template_scope import caller_template_strings
from .yaml_includes import TAG_STRING_REFUSAL, contains_tag_strings

try:
    # Core 2026.12 collects every error of an automation or script config in one exception.
    from homeassistant.helpers.validation_errors import ValidationErrors, iter_validation_errors
except ImportError:
    ValidationErrors = None  # type: ignore[assignment,misc]
    iter_validation_errors = None  # type: ignore[assignment]
from probatio import VirtualPathComponent

if TYPE_CHECKING:
    from .data import PhoenixData

# What a Core config validator raises for the caller's config: the exception classes an
# authoring tool projects with validation_message.
CONFIG_ERRORS: tuple[type[Exception], ...] = (vol.Invalid,) + ((ValidationErrors,) if ValidationErrors is not None else ())

_LOGGER = logging.getLogger(__name__)

# Only schema vocabulary can be disclosed; dynamic field names and selector
# values may contain credentials or inaccessible resource identifiers.
_FIELDS = frozenset("alias description id trigger triggers condition conditions action actions sequence mode max max_exceeded initial_state enabled variables trigger_variables fields trace icon use_blueprint path input platform entity_id device_id area_id floor_id label_id service target data value_template template delay wait_template timeout continue_on_timeout repeat count while until choose default then else if for from to at above below event event_type event_data name required selector advanced example stored_traces entities metadata".split())
_ROOT_FIELDS = frozenset("alias description trigger triggers condition conditions action actions sequence mode max max_exceeded initial_state enabled variables trigger_variables fields trace icon use_blueprint".split())

# Names Core resolves without registering them as keys: undotted legacy trigger
# platforms it aliases, and condition platforms it handles itself. Both sets follow Core's alias tables.
_LEGACY_TRIGGER_KEYS = frozenset({"device", "event", "numeric_state", "state", "time", "time_pattern"})
_BUILTIN_CONDITION_KEYS = frozenset({"and", "device", "not", "numeric_state", "or", "state", "template", "time", "trigger"})

# Probatio's class for an undeclared key.
_EXTRA_KEY_CLASSES = frozenset({"ExtraKeysInvalid"})
# Only a key in Core's own key syntax is echoed back to the caller.
_ECHOABLE_KEY = re.compile(r"[a-z0-9_]{1,64}(\.[a-z0-9_]{1,64})?")
_MATCH_LIMIT = 3
# A key in the caller's own domain is the likely rename; a key from another
# domain is offered only when it is nearly identical, such as a domain typo.
_SAME_DOMAIN_CUTOFF = 0.6
_OTHER_DOMAIN_CUTOFF = 0.8


def expected_shape(domain: str) -> str:
    """Return a small native config example without imposing optional fields."""
    if domain == "automation":
        return 'Expected shape: config={"triggers": [{"trigger": "time", "at": "12:00:00"}], "actions": [{"delay": "00:00:01"}]}.'
    if domain == "scene":
        return 'Expected shape: config={"name": "My scene", "entities": {"light.example": "on"}}, plus optional icon and metadata.'
    return 'Expected shape: script_id="my_script", config={"sequence": [{"delay": "00:00:01"}]}.'


def _located_errors(error: Exception | None) -> list[tuple[Exception | None, list]]:
    """Each single error with its path from the config's root.

    A ValidationErrors record carries its own whole path; the path of its exception is not used.
    """
    if ValidationErrors is not None and isinstance(error, ValidationErrors):
        located: list[tuple[Exception | None, list]] = []
        for info in iter_validation_errors(error):
            path = list(info.path)
            # A trailing group is not a key of the config: the error is about its parent.
            if path and isinstance(path[-1], VirtualPathComponent):
                path.pop()
            located.append((info.exception, path))
        return located
    if isinstance(error, vol.MultipleInvalid):
        return [(item, list(item.path)) for item in error.errors]
    return [(error, list(error.path) if isinstance(error, vol.Invalid) else [])]


def validation_message(
    domain: str, error: Exception | None = None, extra: Iterable[str] = (), *, path_offset: int = 0,
) -> str:
    """Project error classes and paths, never validator text or input values.

    ``error`` is a vol.Invalid or, from Core 2026.12, a ValidationErrors; any other error, such
    as a HomeAssistantError record, is an invalid value. ``extra`` carries Phoenix's own findings;
    ``path_offset`` skips a wrapping schema's path parts.
    """
    findings = []
    errors = _located_errors(error)
    for item, item_path in errors[:AUTHORING_MAX_ERRORS]:
        path = "config"
        if item is not None:
            for part in item_path[path_offset:path_offset + AUTHORING_MAX_PATH_DEPTH]:
                if isinstance(part, vol.Marker):
                    part = part.schema
                if type(part) is int and 0 <= part <= 100000:
                    path += f"[{part}]"
                elif isinstance(part, str) and part in _FIELDS:
                    path += "." + part
                else:
                    path += ".[field]"
                    break
        reason = "has an invalid value or structure"
        if isinstance(item, vol.RequiredFieldInvalid):
            reason = "is required"
        elif type(item).__name__ in _EXTRA_KEY_CLASSES:
            reason = "is not supported at this location"
        elif isinstance(item, vol.TypeInvalid):
            reason = "has the wrong type"
        finding = f"{path} {reason}."
        if finding not in findings:
            findings.append(finding)
    findings.extend(extra)
    if len(errors) > AUTHORING_MAX_ERRORS:
        findings.append("Additional validation errors omitted; correct these fields and retry.")
    return f"{domain.capitalize()} config failed validation. " + " ".join(findings) + " " + expected_shape(domain)


async def async_validation_message(
    hass: HomeAssistant, domain: str, config: Any, error: Exception | None = None
) -> str:
    """Project a Core validation failure, naming every unregistered key."""
    return validation_message(domain, error, await async_unknown_key_findings(hass, config))


async def async_unknown_key_findings(hass: HomeAssistant, config: Any) -> list[str]:
    """Name each trigger or condition key the running Core has not registered.

    ``closest_matches`` searches the key's own domain first. A key is unknown only when its
    domain is loaded or no such integration exists. Failure to read keys gives no findings.
    """
    sites = [(path, kind, key) for path, kind, key, _item in _key_sites(config) if kind != "action"]
    if not sites:
        return []
    try:
        registered = {
            "trigger": set(await async_get_all_trigger_descriptions(hass)) | _LEGACY_TRIGGER_KEYS,
            "condition": set(await async_get_all_condition_descriptions(hass)) | _BUILTIN_CONDITION_KEYS,
        }
    except Exception as exc:
        # Degrade to the plain projection; never break the tool.
        log_fail_open(_LOGGER, "unknown trigger and condition keys were not checked", exc)
        return []
    findings: list[str] = []
    for path, kind, key in sites:
        if len(findings) >= AUTHORING_MAX_ERRORS:
            break
        if not await _is_unknown_key(hass, kind, key, registered[kind]):
            continue
        shown = f' "{key}"' if _ECHOABLE_KEY.fullmatch(key) else ""
        finding = f"{path}{shown} is not a {kind} key this Home Assistant has registered."
        if matches := _closest_keys(key, registered[kind]):
            finding += f" closest_matches: {json.dumps(matches)}."
        findings.append(finding)
    return findings


# The script domain's own services; any other script.<name> runs a script entity, whose existence
# a key may not be told.
_SCRIPT_VERBS = frozenset({"turn_on", "turn_off", "toggle", "reload"})
_OFFERED_SHOWN = 3
_NOT_CHECKED = "Service and target references were not checked, because a Home Assistant lookup failed."


@dataclass(frozen=True)
class TargetIssue:
    """One step whose service Core has not registered (``entity_id`` None), or one literal entity
    its service, trigger or condition does not apply to, with what Core does offer for it."""

    path: str
    kind: str
    key: str
    entity_id: str | None = None
    offered: frozenset[str] = frozenset()


async def async_target_issues(hass: HomeAssistant, config: Any, readable: Callable[[str], bool],
                              offered_cache: dict[tuple[str, str], set[str]] | None = None,
                              limit: int = AUTHORING_TARGET_CHECK_MAX) -> tuple[list[TargetIssue], str]:
    """The target issues in a config, and how far it was checked: ``complete``, ``limited`` (past
    ``limit`` entity checks) or ``failed`` (a lookup failed).

    Only entities ``readable`` admits are checked. Templated, disabled and named-script steps are
    skipped. ``offered_cache`` keeps Core's answer per (kind, entity) across calls. Never raises.
    """
    try:
        sites = [site for site in _key_sites(config)
                 if site[3].get("enabled", True) is not False and not _templated(site[2])]
    except Exception:
        _LOGGER.debug("target findings walk failed", exc_info=True)
        return [], "failed"
    if not sites:
        return [], "complete"
    issues: list[TargetIssue] = []
    cache = offered_cache if offered_cache is not None else {}
    try:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.websocket_api.automation import (
            async_get_conditions_for_target,
            async_get_services_for_target,
            async_get_triggers_for_target,
        )
        lookups = {"action": async_get_services_for_target, "trigger": async_get_triggers_for_target,
                   "condition": async_get_conditions_for_target}
        services = await async_get_all_service_descriptions(hass)
        descriptions = {"trigger": await async_get_all_trigger_descriptions(hass),
                        "condition": await async_get_all_condition_descriptions(hass)}
        sources = entity_sources(hass)
        checks = 0
        for path, kind, key, item in sites:
            if kind == "action":
                domain, _, name = key.lower().partition(".")
                if not name or (domain == "script" and name not in _SCRIPT_VERBS):
                    continue
                if not hass.services.has_service(domain, name):
                    issues.append(TargetIssue(path, kind, key))
                    continue
                description = (services.get(domain) or {}).get(name)
            else:
                description = descriptions[kind].get(key)
            if not isinstance(description, dict) or "target" not in description:
                continue
            for entity_id in _literal_entities(item, kind):
                if entity_id not in sources or not readable(entity_id):
                    continue
                checks += 1
                if checks > limit:
                    return issues, "limited"
                if (offered := cache.get((kind, entity_id))) is None:
                    offered = cache[(kind, entity_id)] = set(await lookups[kind](hass, {"entity_id": [entity_id]}, True))
                if key in offered:
                    continue
                issues.append(TargetIssue(path, kind, key, entity_id, frozenset(offered)))
    except Exception:
        _LOGGER.debug("target findings lookup failed", exc_info=True)
        return issues, "failed"
    return issues, "complete"


async def async_entry_references(hass: HomeAssistant, config: Any) -> list[tuple[str, str]]:
    """(path, id) of each config entry an action of a config names, in the fields Home Assistant's own
    description of that action says hold one. Templated values and disabled steps are skipped; a failed
    lookup gives none."""
    try:
        sites = [site for site in _key_sites(config) if site[1] == "action" and site[3].get("enabled", True) is not False]
        services = await async_get_all_service_descriptions(hass) if sites else {}
        found: list[tuple[str, str]] = []
        for path, _kind, key, item in sites:
            domain, _, name = key.lower().partition(".")
            data = item.get("data")
            if not isinstance(data, dict):
                continue
            for field in _entry_fields((services.get(domain) or {}).get(name)):
                value = data.get(field)
                here = f"{path.rpartition('.')[0]}.data.{field}"
                for index, entry_id in enumerate(value if isinstance(value, list) else [value]):
                    if isinstance(entry_id, str) and entry_id and not _templated(entry_id):
                        found.append((f"{here}[{index}]" if isinstance(value, list) else here, entry_id))
        return found
    except Exception:
        _LOGGER.debug("config entry reference lookup failed", exc_info=True)
        return []


def _entry_fields(description: Any) -> set[str]:
    """The fields of one action that choose a config entry, those inside a collapsed section included."""
    found: set[str] = set()
    fields = description.get("fields") if isinstance(description, dict) else None
    for name, field in fields.items() if isinstance(fields, dict) else ():
        if not isinstance(field, dict):
            continue
        if isinstance(selector := field.get("selector"), dict) and "config_entry" in selector:
            found.add(name)
        found |= _entry_fields(field)
    return found


async def async_target_findings(hass: HomeAssistant, config: Any, readable: Callable[[str], bool]) -> list[str]:
    """Name each action service Core has not registered and each literal entity target its
    service, trigger or condition does not apply to.

    Only entities ``readable`` admits are checked or named. Templated, disabled and named-script
    steps are skipped. A failed lookup adds one "not checked" finding. Never raises.
    """
    issues, reach = await async_target_issues(hass, config, readable)
    findings: list[str] = []
    for issue in issues:
        shown = f' "{issue.key}"' if _ECHOABLE_KEY.fullmatch(issue.key) else ""
        if issue.entity_id is None:
            findings.append(f"{issue.path}{shown} is not a service this Home Assistant has registered, "
                            "so the step fails when it runs.")
        else:
            findings.append(_mismatch(issue.path, shown, issue.kind, issue.key, issue.entity_id, set(issue.offered)))
    if reach == "limited":
        findings.append(f"Only the first {AUTHORING_TARGET_CHECK_MAX} entity targets were checked.")
    elif reach == "failed":
        findings.append(_NOT_CHECKED)
    return _capped(findings)


# Parses only: nothing is compiled or rendered, so no filter or global needs to exist.
_TEMPLATE_PARSER = ImmutableSandboxedEnvironment()
# A literal state, attribute or time is echoed only in this shape, so a finding never quotes
# free text from the config.
_ECHOABLE_LITERAL = re.compile(r"[A-Za-z0-9_ .:-]{1,64}")
_CLOCK = re.compile(r"([01][0-9]|2[0-3]):[0-5][0-9]")
_FLIPPED = {"gt": "lt", "lt": "gt", "eq": "eq"}


def native_form_findings(config: Any, readable: Callable[[str], bool]) -> list[str]:
    """Name each template trigger or condition that one native trigger or condition expresses.

    Only exact shapes are matched from the template's parsed form, one entity each: is_state,
    states() ==, states() | float > or <, is_state_attr, and a clock compare as a time trigger.
    A hidden entity, a disabled step and anything else are left alone. Warns only; never raises.
    """
    findings: list[str] = []
    try:
        for path, kind, key, item in _key_sites(config):
            if key != "template" or kind == "action" or item.get("enabled", True) is False:
                continue
            native = _native_form(item.get("value_template"), kind, readable)
            if native is None:
                continue
            noun = native.get("trigger") or native.get("condition")
            finding = (f"{path.rpartition('.')[0]} is a template {kind} that a native {noun} {kind} expresses: "
                       f"{json.dumps(native)}. The template works as written; a native {kind} is easier to read "
                       "and edit, and Home Assistant does not render it on every change.")
            if kind == "trigger" and "for" in item:
                finding += " Keep its for."
            findings.append(finding)
    except Exception as exc:
        log_fail_open(_LOGGER, "templates were not all checked for a native trigger or condition form", exc)
    return _capped(findings)


def _native_form(template: Any, kind: str, readable: Callable[[str], bool]) -> dict[str, Any] | None:
    """The native trigger or condition ``template`` is exactly equal to, or None."""
    if not isinstance(template, str) or len(template) > AUTHORING_NATIVE_TEMPLATE_MAX:
        return None
    try:
        parsed = _TEMPLATE_PARSER.parse(template)
    except TemplateSyntaxError:
        return None
    if len(parsed.body) != 1 or not isinstance(output := parsed.body[0], nodes.Output):
        return None
    parts = [node for node in output.nodes if not (isinstance(node, nodes.TemplateData) and not node.data.strip())]
    if len(parts) != 1:
        return None
    form = _expression_form(parts[0], kind)
    if form is None or ("entity_id" in form and not readable(form["entity_id"])):
        return None
    return {kind: form.pop("platform"), **form}


def _expression_form(expr: nodes.Node, kind: str) -> dict[str, Any] | None:
    state_key = "to" if kind == "trigger" else "state"
    if (args := _call_args(expr, "is_state", 2)) and _entity(args[0]) and _literal(args[1]):
        return {"platform": "state", "entity_id": args[0], state_key: args[1]}
    if (args := _call_args(expr, "is_state_attr", 3)) and _entity(args[0]) and _literal(args[1]) and _literal(args[2]):
        return {"platform": "state", "entity_id": args[0], "attribute": args[1], state_key: args[2]}
    if not isinstance(expr, nodes.Compare) or len(expr.ops) != 1:
        return None
    left, op, right = expr.expr, expr.ops[0].op, expr.ops[0].expr
    if op not in _FLIPPED:
        return None
    if _number(left) is not None or isinstance(left, nodes.Const):
        left, op, right = right, _FLIPPED[op], left
    if op == "eq":
        value = right.value if isinstance(right, nodes.Const) else None
        if (args := _call_args(left, "states", 1)) and _entity(args[0]) and isinstance(value, str) and _literal(value):
            if args[0] == "sensor.time" and kind == "trigger" and _CLOCK.fullmatch(value):
                return {"platform": "time", "at": f"{value}:00"}
            return {"platform": "state", "entity_id": args[0], state_key: value}
        if kind == "trigger" and _clock_now(left) and isinstance(value, str) and _CLOCK.fullmatch(value):
            return {"platform": "time", "at": f"{value}:00"}
        return None
    number = _number(right)
    if (number is None or not isinstance(left, nodes.Filter) or left.name != "float" or left.args or left.kwargs
            or left.dyn_args or left.dyn_kwargs):
        return None
    if (args := _call_args(left.node, "states", 1)) and _entity(args[0]):
        return {"platform": "numeric_state", "entity_id": args[0], "above" if op == "gt" else "below": number}
    return None


def _call_args(expr: Any, name: str, count: int) -> list[Any] | None:
    """The constant arguments of a plain call to the global ``name``, or None."""
    if not (isinstance(expr, nodes.Call) and isinstance(expr.node, nodes.Name) and expr.node.name == name
            and len(expr.args) == count and not expr.kwargs and expr.dyn_args is None and expr.dyn_kwargs is None):
        return None
    values = [arg.value for arg in expr.args if isinstance(arg, nodes.Const)]
    return values if len(values) == count else None


def _entity(value: Any) -> bool:
    return isinstance(value, str) and valid_entity_id(value)


def _literal(value: Any) -> bool:
    return isinstance(value, str) and bool(_ECHOABLE_LITERAL.fullmatch(value))


def _number(expr: Any) -> int | float | None:
    if isinstance(expr, nodes.Neg) and (inner := _number(expr.node)) is not None:
        return -inner
    if isinstance(expr, nodes.Const) and type(expr.value) in (int, float):
        return expr.value
    return None


def _clock_now(expr: Any) -> bool:
    """Whether ``expr`` is exactly now().strftime('%H:%M')."""
    return (isinstance(expr, nodes.Call) and isinstance(expr.node, nodes.Getattr) and expr.node.attr == "strftime"
            and _call_args(expr.node.node, "now", 0) == [] and len(expr.args) == 1 and not expr.kwargs
            and isinstance(expr.args[0], nodes.Const) and expr.args[0].value == "%H:%M")


def _templated(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value)


def _literal_entities(item: dict, kind: str) -> list[str]:
    """Literal entity ids a step targets; templated and non-entity values are left out."""
    holders = [item.get("target")]
    if kind == "action":
        holders += [item, item.get("data")]
    found: list[str] = []
    for holder in holders:
        value = holder.get("entity_id") if isinstance(holder, dict) else None
        values = value if isinstance(value, list) else [value]
        for raw in values:
            if not isinstance(raw, str) or _templated(raw):
                continue
            for part in raw.split(","):
                if valid_entity_id(entity_id := part.strip().lower()) and entity_id not in found:
                    found.append(entity_id)
    return found


def _mismatch(path: str, shown: str, kind: str, key: str, entity_id: str, offered: set[str]) -> str:
    """A target finding naming what Core does offer for the entity, its same verb first."""
    verb = key.rpartition(".")[2]
    ranked = sorted(offered, key=lambda name: (name.rpartition(".")[2] != verb, name))
    noun = "service" if kind == "action" else kind
    text = (f"{path}{shown} does not apply to {entity_id}, so Home Assistant ignores that entity there.")
    if not ranked:
        return text + f" No {noun} this Home Assistant has applies to it."
    more = f" and {len(ranked) - _OFFERED_SHOWN} more" if len(ranked) > _OFFERED_SHOWN else ""
    return text + f" {noun.capitalize()}s that apply to it include {json.dumps(ranked[:_OFFERED_SHOWN])}{more}."


def _capped(findings: list[str]) -> list[str]:
    if len(findings) <= REFERENCE_WARNING_MAX:
        return findings
    return [*findings[:REFERENCE_WARNING_MAX], f"{len(findings) - REFERENCE_WARNING_MAX} more service or target findings not listed."]


async def _is_unknown_key(hass: HomeAssistant, kind: str, key: str, registered: set[str]) -> bool:
    """Whether Core certainly has no such key, mirroring how it resolves one."""
    domain = key.split(".", 1)[0]
    if not domain or key in registered or (kind == "condition" and domain in _BUILTIN_CONDITION_KEYS):
        return False
    if domain in hass.config.components:
        return True
    try:
        await async_get_integration(hass, domain)
    except IntegrationNotFound:
        return True
    except Exception as exc:
        # An unreadable integration is not proof of a typo.
        log_fail_open(_LOGGER, f"a {kind} key was not checked because its integration could not be read", exc)
    return False


def _closest_keys(key: str, registered: set[str]) -> list[str]:
    """Registered keys close to ``key``, its own domain ranked first."""
    key = key.lower()
    domain = key.split(".", 1)[0]
    same = sorted(k for k in registered if k == domain or k.startswith(domain + "."))
    other = sorted(registered.difference(same))
    matches = get_close_matches(key, same, _MATCH_LIMIT, _SAME_DOMAIN_CUTOFF)
    matches += get_close_matches(key, other, _MATCH_LIMIT, _OTHER_DOMAIN_CUTOFF)
    return matches[:_MATCH_LIMIT]


def _key_sites(config: Any) -> list[tuple[str, str, str, dict]]:
    """List (path, kind, key, item) for every trigger, condition and action key in a raw config.

    Walks every nesting action, with legacy ``platform``, ``service`` and and/or/not shorthand.
    Data under a key (``event_data``, ``data``) is never walked. Paths use only schema
    vocabulary and list indexes.
    """
    sites: list[tuple[str, str, str, dict]] = []

    def items(value: Any, path: str) -> Iterable[tuple[str, Any]]:
        for index, item in enumerate(value if isinstance(value, list) else [value]):
            if isinstance(item, dict):
                yield f"{path}[{index}]", item

    def triggers(value: Any, path: str, depth: int) -> None:
        for here, item in items(value, path):
            if "triggers" in item and depth < AUTHORING_MAX_PATH_DEPTH:
                triggers(item["triggers"], here + ".triggers", depth + 1)
            for field in ("trigger", "platform"):
                if isinstance(item.get(field), str):
                    sites.append((f"{here}.{field}", "trigger", item[field], item))
                    break

    def condition(item: dict, here: str, depth: int) -> None:
        if isinstance(key := item.get("condition"), str):
            sites.append((here + ".condition", "condition", key, item))
        if depth >= AUTHORING_MAX_PATH_DEPTH:
            return
        for field in ("conditions", "and", "or", "not"):
            if field in item:
                conditions(item[field], f"{here}.{field}", depth + 1)

    def conditions(value: Any, path: str, depth: int) -> None:
        for here, item in items(value, path):
            condition(item, here, depth)

    def actions(value: Any, path: str, depth: int) -> None:
        if depth >= AUTHORING_MAX_PATH_DEPTH:
            return
        for here, item in items(value, path):
            if any(field in item for field in ("condition", "and", "or", "not")):
                condition(item, here, depth)
                continue
            for field in ("action", "service"):
                if isinstance(item.get(field), str):
                    sites.append((f"{here}.{field}", "action", item[field], item))
                    break
            conditions(item.get("if"), here + ".if", depth + 1)
            triggers(item.get("wait_for_trigger"), here + ".wait_for_trigger", depth + 1)
            for field in ("then", "else", "default", "sequence", "parallel"):
                actions(item.get(field), f"{here}.{field}", depth + 1)
            for option_path, option in items(item.get("choose"), here + ".choose"):
                conditions(option.get("conditions"), option_path + ".conditions", depth + 1)
                actions(option.get("sequence"), option_path + ".sequence", depth + 2)
            if isinstance(repeat := item.get("repeat"), dict):
                for field in ("while", "until"):
                    conditions(repeat.get(field), f"{here}.repeat.{field}", depth + 1)
                actions(repeat.get("sequence"), here + ".repeat.sequence", depth + 1)

    if isinstance(config, dict):
        for field in ("triggers", "trigger"):
            triggers(config.get(field), "config." + field, 1)
        for field in ("conditions", "condition"):
            conditions(config.get(field), "config." + field, 1)
        for field in ("actions", "action", "sequence"):
            actions(config.get(field), "config." + field, 1)
    return sites


async def async_template_refusal(
    value: Any, hass: HomeAssistant, data: PhoenixData, existing: Any = None,
) -> str | None:
    """Refuse caller templates before Home Assistant compiles them on its event loop.

    Each distinct template string in ``value`` that the stored ``existing`` entry does not already
    hold is compiled and trial-rendered in the template worker first. Returns the refusal text,
    a retry notice when the worker stayed busy, or None when Home Assistant may validate them.
    """
    stored = set(caller_template_strings(existing)) if existing is not None else set()
    added = [template for template in dict.fromkeys(caller_template_strings(value)) if template not in stored]
    try:
        await async_check_caller_templates(added, hass, data)
    except TemplateWorkerBusyError as err:
        return str(err)
    except TemplateRenderError as err:
        return f"Templates refused before Home Assistant validated them: {err}"
    return None


def authoring_input_error(args: dict, domain: str) -> str | None:
    """Combine independent nesting and installed-HA schema findings safely."""
    findings = [f"{field} belongs inside config as config.{field}."
                for field in sorted(_ROOT_FIELDS.intersection(args))[:AUTHORING_MAX_ERRORS]]
    config = args.get("config")
    if not isinstance(config, dict):
        findings.append("config must be an object containing one " + domain + "; do not wrap it in a domain or resource ID.")
        findings.append(expected_shape(domain))
    else:
        if contains_tag_strings(config):
            findings.append(TAG_STRING_REFUSAL)
        if "enabled" in config or "enabled" in args:
            advice = "Use config.initial_state for automation startup state; omit it to let HA restore the saved state. Runtime changes use call_service with automation.turn_on or automation.turn_off and normal authorization."
            if domain == "script":
                advice = "Scripts have no enabled config setting; use sequence for their actions."
            findings.append("enabled is not a root config setting. " + advice)
        if domain == "automation" and "sequence" in config:
            findings.append("config.sequence belongs to a script; automations use config.triggers and config.actions. For a script use create_script or edit_script.")
        if domain == "script" and any(field in config for field in ("trigger", "triggers", "action", "actions")):
            findings.append("Scripts use config.sequence; triggers belong to an automation. For an automation use create_automation or edit_automation.")
        if "automation" in config or "script" in config or "config" in config:
            findings.append("Pass one configuration directly inside config; remove the extra domain/config wrapper.")
        # Blueprint expansion belongs to the async HA validator. Do not validate
        # the wrapper as though it were an expanded native configuration.
        if "use_blueprint" not in config:
            try:
                (PLATFORM_SCHEMA if domain == "automation" else SCRIPT_ENTITY_SCHEMA)(config)
            except vol.Invalid as error:
                findings.append(validation_message(domain, error))
            except Exception as error:
                # Traceback frames retain the failing API location, without an
                # exception message that may quote caller secrets or resources.
                _LOGGER.error("Internal authoring schema failure:\n%s", "".join(format_tb(error.__traceback__)))
                return "Internal error validating this config."
    return " ".join(findings) if findings else None
