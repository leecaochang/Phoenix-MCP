"""Template mistakes Home Assistant accepts and never reports: the ``templates`` section.

Each template in an automation, a script or a Template helper is parsed, never rendered, so no
state is read and nothing runs. These mistakes are found:

- A state compared with, or used as, a number. A state is always text, so ``states('x') == 20``
  is never true and ``states('x') > 20`` or ``states('x') + 1`` stops the run with an error.
- A template condition or wait that can never be true. Core counts a condition as true only when
  it renders exactly ``true``, so plain text, a quoted template or one that renders ``on`` fails.
- A function Core does not allow in a limited template (``trigger_variables`` and the templated
  fields of event, MQTT and time triggers). Core's own limited environment says which.
- A function no template has (``state('x')`` for ``states('x')``), which stops the run with an error,
  and in an automation that is not made from a blueprint, a name nothing gives a value
  (``states('x') != off`` for ``'off'``), which renders empty so the comparison never changes. A name
  guarded by ``is defined`` or a ``default`` is never reported. Core's own environment says which
  functions exist.
- A ``total_increasing`` template sensor that counts a missing source as 0 (``| float(0)``) with no
  availability template. Core reads a fall of more than a tenth as a meter that was reset, so when the
  source returns, its whole total is added to the statistics again.

Template helpers and YAML ``template:`` entries are read too.

One finding per holder and kind, with the spots by schema path. The agent reads the paths and
readable entity ids; the template text itself stays in ``panel`` for the administrator.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.template import TemplateEnvironment, is_template_string, result_as_boolean
from jinja2 import TemplateSyntaxError, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment

from ..tools.discovery import _domain_entries
from .context import ScanContext, writable_by_grant
from .findings import Finding
from .reference_checks import template_helper_fix, template_holders

SECTION = "templates"
STATE_NUMBER = "template_state_number"
NEVER_TRUE = "template_never_true"
LIMITED_CALL = "template_limited_call"
UNKNOWN_FUNCTION = "template_unknown_function"
UNKNOWN_NAME = "template_unknown_variable"
ZERO_TOTAL = "template_zero_total"
# A longer template is not parsed: parsing is linear, but a scan reads every holder in the home.
TEMPLATE_MAX_CHARS = 4000
# Spots listed per finding; the count says how many there are.
MAX_SPOTS = 10
_MAX_DEPTH = 24
_PARSER = ImmutableSandboxedEnvironment()
# A config key shown in a path; any other key shows as [field], so a path never quotes free text.
_PATH_KEY = re.compile(r"[a-z_]{1,40}")
_ENTITY_ID = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
_ORDERS = frozenset({"gt", "gteq", "lt", "lteq"})
_MATH = (nodes.Add, nodes.Sub, nodes.Mul, nodes.Div, nodes.FloorDiv, nodes.Mod, nodes.Pow)
# Trigger fields Core renders as limited templates (automation/entity.py and the event, MQTT and
# time triggers); a trigger's other fields are full templates or none.
_LIMITED_TRIGGER_FIELDS = {"event": ("event_type", "event_data", "context"), "mqtt": ("topic", "payload"),
                           "time": ("at",)}
# Core replaces each function a limited template may not call with one of this name
# (HA-COUPLING POINT: the name of the stub template/extensions/base.py makes).
_UNSUPPORTED_NAME = "unsupported"


def limited_unsupported(hass: HomeAssistant) -> frozenset[str]:
    """The globals, filters and tests Core does not allow in a limited template, from its own environment."""
    env = TemplateEnvironment(hass, limited=True)
    return frozenset(name for table in (env.globals, env.filters, env.tests) for name, value in table.items()
                     if getattr(value, "__name__", None) == _UNSUPPORTED_NAME)


def template_globals(hass: HomeAssistant) -> frozenset[str]:
    """Every function and value a full template has, from Core's own environment."""
    return frozenset(TemplateEnvironment(hass).globals)


# Names a template gets from Jinja itself inside a loop, a macro or a block.
_JINJA_GIVEN = frozenset({"loop", "caller", "varargs", "kwargs", "self", "super"})
# Names an automation run hands its conditions and actions, beyond the variables its config defines:
# ``state`` is a numeric state condition's own entity.
_RUN_GIVEN = frozenset({"trigger", "this", "context", "repeat", "wait", "state"})
_GUARD_TESTS = frozenset({"defined", "undefined"})
_GUARD_FILTERS = frozenset({"default", "d"})


def _defined_in(tree: nodes.Template) -> set[str]:
    """Names the template gives a value itself: set, for, macro, import and call block names."""
    names = {name.name for name in tree.find_all(nodes.Name) if name.ctx in ("store", "param")}
    names |= {macro.name for macro in tree.find_all(nodes.Macro)}
    for node in tree.find_all(nodes.FromImport):
        names |= {item if isinstance(item, str) else item[1] for item in node.names}
    names |= {node.target for node in tree.find_all(nodes.Import)}
    return names


def unknown_calls(tree: nodes.Template, known: frozenset[str]) -> list[str]:
    """The functions a template calls that neither it nor Core's environment defines."""
    defined = _defined_in(tree) | _JINJA_GIVEN
    return sorted({call.node.name for call in tree.find_all(nodes.Call)
                   if isinstance(call.node, nodes.Name) and call.node.ctx == "load"
                   and call.node.name not in known and call.node.name not in defined})


def unknown_names(tree: nodes.Template, known: frozenset[str], given: frozenset[str]) -> list[str]:
    """The names a template reads that nothing gives a value: not the template, Core, the run or the
    config (``given``). A name called as a function is unknown_calls' to report; a guarded one is left alone."""
    guarded = {node.node.name for node in tree.find_all(nodes.Test)
               if node.name in _GUARD_TESTS and isinstance(node.node, nodes.Name)}
    guarded |= {node.node.name for node in tree.find_all(nodes.Filter)
                if node.name in _GUARD_FILTERS and isinstance(node.node, nodes.Name)}
    called = {id(call.node) for call in tree.find_all(nodes.Call)}
    skip = known | given | guarded | _defined_in(tree) | _JINJA_GIVEN | _RUN_GIVEN
    return sorted({name.name for name in tree.find_all(nodes.Name)
                   if name.ctx == "load" and id(name) not in called and name.name not in skip})


def config_given(config: Any, depth: int = 0) -> set[str]:
    """The variable names an automation's config defines anywhere: ``variables`` and
    ``trigger_variables`` keys and ``response_variable`` names."""
    found: set[str] = set()
    if depth > _MAX_DEPTH:
        return found
    if isinstance(config, dict):
        for key, value in config.items():
            if key in ("variables", "trigger_variables") and isinstance(value, dict):
                found |= {name for name in value if isinstance(name, str)}
            elif key == "response_variable" and isinstance(value, str):
                found.add(value)
            found |= config_given(value, depth + 1)
    elif isinstance(config, list):
        for item in config:
            found |= config_given(item, depth + 1)
    return found


def _run_strings(config: dict[str, Any]) -> Iterator[tuple[str, str]]:
    """The texts an automation run renders in full: its variables, conditions and actions, not its triggers."""
    for key in ("variables", "conditions", "condition", "actions", "action"):
        if key in config:
            yield from _strings(_enabled(config[key]), f"config.{key}")


def _enabled(value: Any) -> Any:
    """A config without its switched-off steps."""
    if isinstance(value, dict):
        return {} if value.get("enabled", True) is False else {key: _enabled(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_enabled(item) for item in value]
    return value


def _parse(text: str) -> nodes.Template | None:
    if len(text) > TEMPLATE_MAX_CHARS or not is_template_string(text):
        return None
    try:
        return _PARSER.parse(text)
    except (TemplateSyntaxError, RecursionError):
        return None


def _shown_key(key: Any) -> str:
    return key if isinstance(key, str) and _PATH_KEY.fullmatch(key) else "[field]"


def _strings(value: Any, path: str, depth: int = 0) -> Iterator[tuple[str, str]]:
    """Every string in a config with its path, keys shown only in schema shape."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(item, f"{path}.{_shown_key(key)}", depth + 1)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _strings(item, f"{path}[{index}]", depth + 1)


def _state_of(node: nodes.Node) -> str | None:
    """The entity id a node reads the state of as text, ``trigger`` for a trigger's state, else None."""
    if isinstance(node, nodes.Call) and isinstance(node.node, nodes.Name) and node.node.name == "states" \
            and len(node.args) == 1 and not node.kwargs and isinstance(arg := node.args[0], nodes.Const) \
            and isinstance(arg.value, str):
        return arg.value.lower()
    if isinstance(node, nodes.Getattr) and node.attr == "state":
        inner = node.node
        if isinstance(inner, nodes.Getattr) and isinstance(inner.node, nodes.Getattr) \
                and isinstance(inner.node.node, nodes.Name) and inner.node.node.name == "states":
            return f"{inner.node.attr}.{inner.attr}"
        if isinstance(inner, nodes.Getattr) and inner.attr in ("to_state", "from_state") \
                and isinstance(inner.node, nodes.Name) and inner.node.name == "trigger":
            return "trigger"
    return None


def _number(node: nodes.Node) -> bool:
    return isinstance(node, nodes.Const) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool)


def state_number_uses(tree: nodes.Template) -> list[tuple[str, str]]:
    """(how, entity) for each state compared with a number (``compare``: never equal; ``order``: an
    error) or used in arithmetic with one (``math``). A state passed through a filter is a number."""
    found: list[tuple[str, str]] = []
    for compare in tree.find_all(nodes.Compare):
        left = compare.expr
        for operand in compare.ops:
            right = operand.expr
            for state_side, other in ((left, right), (right, left)):
                if (entity := _state_of(state_side)) is not None and _number(other):
                    how = "order" if operand.op in _ORDERS else "compare" if operand.op in ("eq", "ne") else None
                    if how:
                        found.append((how, entity))
            left = right
    for call in tree.find_all(nodes.Call):
        if isinstance(call.node, nodes.Name) and call.node.name == "is_state" and len(call.args) == 2 \
                and isinstance(call.args[0], nodes.Const) and isinstance(call.args[0].value, str) \
                and _number(call.args[1]):
            found.append(("compare", call.args[0].value.lower()))
    for kind in _MATH:
        for math in tree.find_all(kind):
            for state_side, other in ((math.left, math.right), (math.right, math.left)):
                if (entity := _state_of(state_side)) is not None and _number(other):
                    found.append(("math", entity))
    return found


def never_true(text: str) -> bool:
    """Whether a template condition or wait can never render exactly ``true``, which is all Core counts.

    Plain text that is not ``true``, text around the expressions (a quoted template), or one
    expression whose every result is a fixed string other than ``true`` (``'on' if x else 'off'``).
    A template with statements is left alone.
    """
    stripped = text.strip()
    if not is_template_string(stripped):
        return stripped.lower() != "true" and not result_as_boolean(stripped) and stripped != ""
    tree = _parse(stripped)
    if tree is None or not all(isinstance(node, nodes.Output) for node in tree.body):
        return False
    parts = [part for output in tree.body if isinstance(output, nodes.Output) for part in output.nodes]
    expressions = [part for part in parts if not isinstance(part, nodes.TemplateData)]
    literal = "".join(part.data for part in parts if isinstance(part, nodes.TemplateData)).strip()
    if literal and expressions:
        return True
    if len(expressions) != 1:
        return False
    results = _fixed_results(expressions[0])
    return results is not None and all(str(value).lower() != "true" for value in results)


def _fixed_results(node: nodes.Node) -> list[Any] | None:
    if isinstance(node, nodes.Const) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, nodes.CondExpr) and node.expr2 is not None:
        first, second = _fixed_results(node.expr1), _fixed_results(node.expr2)
        return first + second if first is not None and second is not None else None
    return None


def limited_calls(tree: nodes.Template, unsupported: frozenset[str]) -> list[str]:
    """The names a limited template uses that Core replaces with an error."""
    found: set[str] = set()
    for name in tree.find_all(nodes.Name):
        if name.ctx == "load" and name.name in unsupported:
            found.add(name.name)
    for node in (*tree.find_all(nodes.Filter), *tree.find_all(nodes.Test)):
        if node.name in unsupported:
            found.add(node.name)
    return sorted(found)


def _condition_templates(config: Any, path: str, depth: int = 0) -> Iterator[tuple[str, str]]:
    """Template condition and wait texts in an automation or script, by path. Shorthand conditions
    (a bare template string in a condition list) count."""
    if depth > _MAX_DEPTH:
        return
    if isinstance(config, dict):
        if config.get("enabled", True) is False:
            return
        if config.get("condition") == "template" and isinstance(text := config.get("value_template"), str):
            yield f"{path}.value_template", text
        if isinstance(text := config.get("wait_template"), str):
            yield f"{path}.wait_template", text
        for key, item in config.items():
            if key in ("data", "event_data", "variables", "trigger_variables", "response_variable"):
                continue
            if key in ("conditions", "condition", "if", "while", "until", "and", "or", "not") and isinstance(item, list):
                for index, entry in enumerate(item):
                    if isinstance(entry, str):
                        yield f"{path}.{_shown_key(key)}[{index}]", entry
            yield from _condition_templates(item, f"{path}.{_shown_key(key)}", depth + 1)
    elif isinstance(config, list):
        for index, item in enumerate(config):
            yield from _condition_templates(item, f"{path}[{index}]", depth + 1)


def _limited_templates(config: Any) -> Iterator[tuple[str, str]]:
    """Texts Core renders as limited templates in an automation: its trigger_variables and the
    templated fields of its event, MQTT and time triggers."""
    if not isinstance(config, dict):
        return
    yield from _strings(config.get("trigger_variables"), "config.trigger_variables")
    for field in ("triggers", "trigger"):
        listed = config.get(field)
        for index, trigger in enumerate(listed if isinstance(listed, list) else [listed]):
            if not isinstance(trigger, dict) or trigger.get("enabled", True) is False:
                continue
            kind = trigger.get("trigger", trigger.get("platform"))
            for key in _LIMITED_TRIGGER_FIELDS.get(kind if isinstance(kind, str) else "", ()):
                yield from _strings(trigger.get(key), f"config.{field}[{index}].{key}")


# What a template asks or names when it handles a source that is not there itself.
_SOURCE_GUARDS = frozenset({"has_value", "is_number", "this"})
_MISSING_STATES = frozenset({"unavailable", "unknown"})
_NUMBER_FILTERS = frozenset({"float", "int"})


def _zero(args: list[nodes.Expr], kwargs: list[Any], position: int) -> bool:
    """Whether a conversion's default, at ``position`` or by name, is the number 0."""
    default = args[position] if len(args) > position else next((item.value for item in kwargs if item.key == "default"), None)
    return isinstance(default, nodes.Const) and _number(default) and default.value == 0


def zero_fallbacks(tree: nodes.Template) -> list[str | None]:
    """The entity (None when it is not named in place) of each state a template counts as 0 when it is
    not a number. Nothing when the template checks its sources itself."""
    names = {name.name for name in tree.find_all(nodes.Name)} | {item.name for item in tree.find_all(nodes.Filter)}
    names |= {test.name for test in tree.find_all(nodes.Test)}
    constants = {node.value for node in tree.find_all(nodes.Const) if isinstance(node.value, str)}
    if names & _SOURCE_GUARDS or constants & _MISSING_STATES \
            or not (names | constants) & {"states", "state_attr"}:
        return []
    found: list[str | None] = []
    for node in tree.find_all(nodes.Filter):
        if node.name in _NUMBER_FILTERS and node.node is not None and _zero(node.args, node.kwargs, 0):
            found.append(_state_of(node.node))
        elif node.name == "map" and node.args and isinstance(first := node.args[0], nodes.Const) \
                and first.value in _NUMBER_FILTERS and _zero(node.args, node.kwargs, 1):
            found.append(None)
    for call in tree.find_all(nodes.Call):
        if isinstance(call.node, nodes.Name) and call.node.name in _NUMBER_FILTERS and call.args \
                and _zero(call.args, call.kwargs, 1):
            found.append(_state_of(call.args[0]))
    return found


def _running_totals(config: Any, kind: str) -> Iterator[tuple[str, str]]:
    """(path, state template) of each ``total_increasing`` sensor with no availability template that a
    Template helper or a YAML ``template:`` entry makes."""
    if not isinstance(config, dict):
        return
    if kind == "helper":
        extra = config.get("additional_options")
        listed = [("config", {**config, **(extra if isinstance(extra, dict) else {})})] \
            if config.get("template_type") == "sensor" else []
    else:
        sensors = config.get("sensor")
        listed = [(f"config.sensor[{index}]", item) for index, item in enumerate(sensors) if isinstance(item, dict)] \
            if isinstance(sensors, list) else [("config.sensor", sensors)] if isinstance(sensors, dict) else []
    for path, item in listed:
        if item.get("state_class") == "total_increasing" and not item.get("availability") \
                and isinstance(text := item.get("state"), str):
            yield f"{path}.state", text


def holder_spots(config: Any, kind: str, unsupported: frozenset[str],
                 readable: Callable[[str], bool], known: frozenset[str] = frozenset()) -> dict[str, list[dict[str, Any]]]:
    """The mistakes in one holder's config, by problem: each a spot with its path and, for the panel,
    the template text. An entity the grant may not read is not named. Without ``known`` (Core's
    template globals) no function or name is judged."""
    spots: dict[str, list[dict[str, Any]]] = {}
    for path, text in _strings(_enabled(config), "config"):
        tree = _parse(text)
        if tree is None:
            continue
        for how, entity in dict.fromkeys(state_number_uses(tree)):
            spot: dict[str, Any] = {"path": path, "how": how, "template": text}
            if entity == "trigger" or (_ENTITY_ID.fullmatch(entity) and readable(entity)):
                spot["entity"] = entity
            spots.setdefault(STATE_NUMBER, []).append(spot)
        if known and (calls := unknown_calls(tree, known)):
            spots.setdefault(UNKNOWN_FUNCTION, []).append({"path": path, "how": "no_function", "names": calls,
                                                           "template": text})
    if known and kind == "automation" and isinstance(config, dict) and "use_blueprint" not in config:
        given = frozenset(config_given(config))
        for path, text in _run_strings(config):
            if (tree := _parse(text)) is not None and (names := unknown_names(tree, known, given)):
                spots.setdefault(UNKNOWN_NAME, []).append({"path": path, "how": "no_name", "names": names,
                                                       "template": text})
    if kind in ("automation", "script", "template"):
        for path, text in _condition_templates(config, "config"):
            if never_true(text):
                spots.setdefault(NEVER_TRUE, []).append({"path": path, "template": text})
    if kind in ("helper", "template"):
        for path, text in _running_totals(config, kind):
            tree = _parse(text)
            for source in dict.fromkeys(zero_fallbacks(tree) if tree is not None else []):
                spot = {"path": path, "how": "zero", "template": text}
                if source is not None and _ENTITY_ID.fullmatch(source) and readable(source):
                    spot["entity"] = source
                spots.setdefault(ZERO_TOTAL, []).append(spot)
    if kind == "automation":
        for path, text in _limited_templates(config):
            if (tree := _parse(text)) is not None and (names := limited_calls(tree, unsupported)):
                spots.setdefault(LIMITED_CALL, []).append({"path": path, "functions": names, "template": text})
    return spots


def _read_holders(hass: HomeAssistant) -> tuple[list[Any], dict[str, Any], list[Any], int]:
    """Automation, script and YAML ``template:`` configs as written, off the loop; the count of branches not read."""
    automations, gaps = _domain_entries(hass, "automation")
    scripts, more = _domain_entries(hass, "script")
    templates, rest = _domain_entries(hass, "template") if "template" in hass.config.components else ([], [])
    return (automations if isinstance(automations, list) else [], scripts if isinstance(scripts, dict) else {},
            templates if isinstance(templates, list) else [], len(gaps) + len(more) + len(rest))


_SEVERITY = {STATE_NUMBER: "medium", NEVER_TRUE: "medium", LIMITED_CALL: "medium", UNKNOWN_FUNCTION: "medium",
             UNKNOWN_NAME: "medium", ZERO_TOTAL: "medium"}


async def templates(ctx: ScanContext) -> list[Finding]:
    """Template mistakes in automations, scripts and Template helpers the grant reads."""
    unsupported = limited_unsupported(ctx.hass)
    known = template_globals(ctx.hass)
    automations, scripts, written, unread = await ctx.hass.async_add_executor_job(_read_holders, ctx.hass)
    if unread:
        ctx.could_not_check(SECTION, unread)
    automation_states = {str(state.attributes.get("id")): state for state in ctx.hass.states.async_all("automation")
                         if state.attributes.get("id")}
    holders: list[tuple[str, str, Any, Any]] = [
        ("automation", str(config.get("id") or ""), config, automation_states.get(str(config.get("id") or "")))
        for config in automations if isinstance(config, dict)]
    holders += [("script", key, config, ctx.hass.states.get(f"script.{key}"))
                for key, config in scripts.items() if isinstance(config, dict)]
    findings: list[Finding] = []
    for kind, ident, config, state in holders:
        entity_id = state.entity_id if state is not None else None
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        if kind == "automation" and state is not None and state.state != "on":
            continue  # switched off on purpose; nothing runs it
        ctx.cover(SECTION).checked += 1
        spots = holder_spots(config, kind, unsupported, ctx.readable, known)
        if not spots:
            continue
        writable = bool(ident) and await writable_by_grant(ctx, kind, ident)
        name = str(config.get("alias") or (state.name if state is not None else ident) or kind)
        findings += _findings(kind, ident or name, name, spots, entity_id, ctx,
                              fix={"kind": f"edit_{kind}", "tool": f"edit_{kind}", "target": ident} if writable else None)
    findings += _template_findings(ctx, written, unsupported, known)
    return findings


def _template_findings(ctx: ScanContext, written: list[Any], unsupported: frozenset[str],
                       known: frozenset[str]) -> list[Finding]:
    """Template helpers and YAML ``template:`` entries, by the entity each makes."""
    if ctx.excluded_integration("template"):
        for entry in ctx.hass.config_entries.async_entries("template"):
            ctx.skip_excluded(f"config_entry:{entry.entry_id}")
        return []
    findings: list[Finding] = []
    for kind, ident, config, entity_id, name, manual in template_holders(ctx, written):
        if entity_id is not None and ctx.excluded_entity(entity_id):
            ctx.skip_excluded(entity_id)
            continue
        ctx.cover(SECTION).checked += 1
        if spots := holder_spots(config, kind, unsupported, ctx.readable, known):
            fix = template_helper_fix(ctx, entity_id) if kind == "helper" else None
            findings += _findings(kind, ident, name, spots, entity_id, ctx, fix=fix, manual=manual)
    return findings


def _findings(kind: str, ident: str, name: str, spots: dict[str, list[dict[str, Any]]], entity_id: str | None,
              ctx: ScanContext, fix: dict[str, Any] | None, manual: str | None = None) -> list[Finding]:
    out: list[Finding] = []
    for problem, found in sorted(spots.items()):
        listed = found[:MAX_SPOTS]
        agent_spots = [{key: value for key, value in spot.items() if key != "template"} for spot in listed]
        params: dict[str, Any] = {"count": len(found)}
        if problem == STATE_NUMBER:
            params["how"] = sorted({spot["how"] for spot in found})
        out.append(Finding(
            SECTION, problem, _SEVERITY[problem], kind, ident, name, params=params,
            evidence={"spots": agent_spots}, fix=dict(fix) if fix else None,
            manual=None if fix else (manual or "yaml_edit"),
            agent_hidden=entity_id is not None and entity_id in ctx.prohibited,
            panel={"evidence": {"templates": [spot["template"][:500] for spot in listed]}},
        ))
    return out
