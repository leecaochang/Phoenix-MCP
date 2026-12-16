"""Template mistakes in a Health scan: parsed from the config as written, never rendered.

A state compared with or used as a number, a template condition that can never render exactly
``true`` (all Core counts as true), and a function Core's limited environment does not allow in
``trigger_variables`` or a limited trigger field. One finding per holder and kind, its template
text for the administrator alone.
"""

from __future__ import annotations

import os
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.condition import async_template
from homeassistant.helpers.template import Template
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry
import yaml

from custom_components.phoenix_mcp.health import sections, template_checks
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import SECTIONS, HealthSettings
from custom_components.phoenix_mcp.health.scan import SECTION_ORDER


def _write(hass: HomeAssistant, name: str, data) -> None:
    with open(os.path.join(hass.config.config_dir, name), "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)


def _ctx(hass: HomeAssistant, excluded: dict | None = None, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), excluded or {}, prohibited, utcnow())
    ctx.readable = lambda entity_id: entity_id != "sensor.vault"  # type: ignore[method-assign]
    return ctx


def _uses(text: str) -> list[tuple[str, str]]:
    tree = template_checks._parse(text)
    assert tree is not None
    return template_checks.state_number_uses(tree)


@pytest.mark.parametrize(("text", "uses"), [
    ("{{ states('sensor.temp') == 20 }}", [("compare", "sensor.temp")]),
    ("{{ 20 != states('sensor.temp') }}", [("compare", "sensor.temp")]),
    ("{{ is_state('sensor.temp', 20) }}", [("compare", "sensor.temp")]),
    ("{{ states.sensor.temp.state > 3 }}", [("order", "sensor.temp")]),
    ("{{ 18 < states('sensor.temp') < 25 }}", [("order", "sensor.temp"), ("order", "sensor.temp")]),
    ("{{ trigger.to_state.state != 0 }}", [("compare", "trigger")]),
    ("{{ states('sensor.temp') * 2 }}", [("math", "sensor.temp")]),
    # A filter makes it a number; text compared with text is fine.
    ("{{ states('sensor.temp') | float(0) > 20 }}", []),
    ("{{ states('sensor.temp') | int == 20 }}", []),
    ("{{ states('sensor.temp') == '20' }}", []),
    ("{{ is_state('sensor.temp', '20') }}", []),
    ("{{ state_attr('climate.hall', 'temperature') > 20 }}", []),
    ("{{ true == 1 }}", []),
])
def test_a_state_compared_with_or_used_as_a_number(text, uses):
    assert _uses(text) == uses


@pytest.mark.parametrize(("text", "never"), [
    ("states('light.hall') == 'on'", True),  # no braces: plain text
    ("\"{{ is_state('light.hall', 'on') }}\"", True),  # quoted inside a block scalar
    ("{{ 'on' if is_state('light.hall', 'on') else 'off' }}", True),
    ("{{ 'yes' }}", True),
    ("{{ is_state('light.hall', 'on') }}", False),
    ("{{ 'true' if is_state('light.hall', 'on') else 'false' }}", False),
    ("{% if is_state('light.hall', 'on') %}true{% endif %}", False),
    ("true", False),
    ("  {{ is_state('light.hall', 'on') }}  ", False),
])
def test_a_condition_that_can_never_be_true(text, never):
    assert template_checks.never_true(text) is never


@pytest.mark.parametrize("text", [
    "states('light.hall') == 'on'", "\"{{ is_state('light.hall', 'on') }}\"",
    "{{ 'on' if is_state('light.hall', 'on') else 'off' }}",
])
async def test_core_agrees_those_conditions_are_never_true(hass: HomeAssistant, text):
    """Core's own template condition, with the light on, says false for every form the check flags."""
    hass.states.async_set("light.hall", "on")
    assert async_template(hass, Template(text, hass)) is False
    assert async_template(hass, Template("{{ is_state('light.hall', 'on') }}", hass)) is True


async def test_the_limited_list_comes_from_core(hass: HomeAssistant):
    """Core's limited environment replaces states, now and their kind; plain filters stay allowed."""
    unsupported = template_checks.limited_unsupported(hass)
    assert {"states", "is_state", "now", "area_name"} <= unsupported
    assert not {"int", "float", "lower", "trigger"} & unsupported
    tree = template_checks._parse("{{ states('input_text.topic') ~ now().hour | string }}")
    assert template_checks.limited_calls(tree, unsupported) == ["now", "states"]


async def test_the_section_reports_each_holder_once_per_kind(hass: HomeAssistant):
    _write(hass, "automations.yaml", [
        {"id": "a1", "alias": "Heating", "triggers": [{"trigger": "state", "entity_id": "sensor.temp"}],
         "conditions": [{"condition": "template", "value_template": "{{ states('sensor.temp') == 20 }}"},
                        "{{ 'on' if is_state('light.hall', 'on') else 'off' }}"],
         "actions": [{"wait_template": "is_state('light.hall', 'on')"},
                     {"action": "light.turn_on", "data": {"brightness": "{{ states('sensor.vault') * 2 }}"}}]},
        {"id": "a2", "alias": "Doorbell", "trigger_variables": {"topic": "{{ states('input_text.topic') }}"},
         "triggers": [{"trigger": "event", "event_type": "{{ now().hour }}"}], "actions": []},
        {"id": "a3", "alias": "Off on purpose", "triggers": [],
         "conditions": [{"condition": "template", "value_template": "nope"}], "actions": []},
        {"id": "a4", "alias": "Fine", "triggers": [],
         "conditions": [{"condition": "template", "value_template": "{{ states('sensor.temp') | float > 20 }}"}],
         "actions": []},
    ])
    _write(hass, "scripts.yaml", {"greet": {"alias": "Greet", "sequence": [
        {"if": [{"condition": "template", "value_template": "\"{{ is_state('light.hall', 'on') }}\""}], "then": []}]}})
    for entity_id, ident in (("automation.heating", "a1"), ("automation.doorbell", "a2"), ("automation.fine", "a4")):
        hass.states.async_set(entity_id, "on", {"id": ident})
    hass.states.async_set("automation.off_on_purpose", "off", {"id": "a3"})
    hass.states.async_set("script.greet", "off")
    ctx = _ctx(hass)
    found = {(finding.name, finding.problem): finding for finding in await sections.templates(ctx)}
    assert sorted(found) == [
        ("Doorbell", "template_limited_call"),
        ("Greet", "template_never_true"),
        ("Heating", "template_never_true"),
        ("Heating", "template_state_number"),
    ]
    numbers = found[("Heating", "template_state_number")]
    assert numbers.params == {"count": 2, "how": ["compare", "math"]}
    # The hidden entity is not named; the template text is for the administrator's panel alone. Spots
    # follow the file, which safe_dump writes with sorted keys.
    assert numbers.evidence == {"spots": [
        {"path": "config.actions[1].data.brightness", "how": "math"},
        {"path": "config.conditions[0].value_template", "how": "compare", "entity": "sensor.temp"}]}
    assert numbers.panel == {"evidence": {"templates": ["{{ states('sensor.vault') * 2 }}",
                                                        "{{ states('sensor.temp') == 20 }}"]}}
    assert numbers.fix == {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"}
    assert numbers.object_kind == "automation" and numbers.object_id == "a1" and numbers.severity == "medium"
    never = found[("Heating", "template_never_true")]
    assert [spot["path"] for spot in never.evidence["spots"]] == ["config.actions[0].wait_template", "config.conditions[1]"]
    limited = found[("Doorbell", "template_limited_call")]
    assert limited.evidence["spots"] == [{"path": "config.trigger_variables.topic", "functions": ["states"]},
                                         {"path": "config.triggers[0].event_type", "functions": ["now"]}]
    assert found[("Greet", "template_never_true")].fix == {"kind": "edit_script", "tool": "edit_script", "target": "greet"}
    assert ctx.cover("templates").checked == 4


async def test_excluded_hidden_and_unwritable_holders(hass: HomeAssistant):
    """An excluded automation is skipped, one a guardrail hides is the administrator's alone, and one
    without an id cannot be edited, so its step is by hand."""
    bad = [{"condition": "template", "value_template": "{{ states('sensor.temp') == 20 }}"}]
    _write(hass, "automations.yaml", [{"id": "a1", "alias": "Excluded", "triggers": [], "conditions": bad, "actions": []},
                                      {"id": "a2", "alias": "Hidden", "triggers": [], "conditions": bad, "actions": []},
                                      {"alias": "No id", "triggers": [], "conditions": bad, "actions": []}])
    hass.states.async_set("automation.excluded", "on", {"id": "a1"})
    hass.states.async_set("automation.hidden", "on", {"id": "a2"})
    ctx = _ctx(hass, {"entities": ["automation.excluded"]}, frozenset({"automation.hidden"}))
    found = {finding.name: finding for finding in await sections.templates(ctx)}
    assert sorted(found) == ["Hidden", "No id"]
    assert found["Hidden"].agent_hidden and found["Hidden"].fix is not None
    assert found["No id"].fix is None and found["No id"].manual == "yaml_edit"
    assert ctx.cover("_excluded").excluded == 1


async def test_a_template_helper_is_checked_by_its_entity(hass: HomeAssistant):
    entry = MockConfigEntry(domain="template", title="Too warm", options={
        "template_type": "binary_sensor", "state": "{{ states('sensor.temp') > 25 }}"})
    entry.add_to_hass(hass)
    entity = er.async_get(hass).async_get_or_create("binary_sensor", "template", entry.entry_id, config_entry=entry)
    [finding] = await sections.templates(_ctx(hass))
    assert (finding.problem, finding.object_kind, finding.object_id, finding.name) == (
        "template_state_number", "helper", entity.entity_id, "Too warm")
    assert finding.evidence == {"spots": [{"path": "config.state", "how": "order", "entity": "sensor.temp"}]}
    # Edited through the helper's own settings, by its domain and unique id, never by another entity.
    assert finding.fix == {"kind": "edit_template_helper", "tool": "edit_helper", "target": entry.entry_id,
                           "choices": ["binary_sensor"], "entity": entity.entity_id}
    assert finding.manual is None


def test_the_section_is_listed_and_switchable():
    assert "templates" in SECTIONS and "templates" in SECTION_ORDER
    assert HealthSettings().sections.get("templates", True) is True


async def test_functions_no_template_has_and_names_nothing_gives_a_value(hass):
    """Core's own environment says which functions exist; a run's own names, the config's variables,
    guarded names and switched-off steps are never reported, and a blueprint automation is not read for names."""
    from custom_components.phoenix_mcp.health import template_checks

    known = template_checks.template_globals(hass)
    automation = {
        "id": "a1", "variables": {"limit": 20},
        "triggers": [{"trigger": "template", "value_template": "{{ is_state('sun.sun', above_horizon) }}"}],
        "conditions": [{"condition": "template", "value_template": "{{ states('light.porch') != off }}"},
                       {"condition": "template", "value_template": "{{ trigger.id == 'x' and repeat is defined }}"}],
        "actions": [{"action": "notify.phone", "data": {"message": "{{ state('sensor.x') }} {{ limit }} {{ answer.v }}"},
                     "response_variable": "answer"},
                    {"action": "notify.phone", "enabled": False, "data": {"message": "{{ gone_too() }}"}},
                    {"action": "notify.phone", "data": {"message": "{% set n = 1 %}{{ n }}{{ who | default('x') }}"}}]}
    spots = template_checks.holder_spots(automation, "automation", frozenset(), lambda _e: True, known)
    assert [(s["path"], s["names"]) for s in spots["template_unknown_function"]] == [
        ("config.actions[0].data.message", ["state"])]
    # The trigger's bare name is a trigger's own to render, so only the condition is reported.
    assert [(s["path"], s["names"]) for s in spots["template_unknown_variable"]] == [
        ("config.conditions[0].value_template", ["off"])]
    blueprint = {**automation, "use_blueprint": {"path": "x.yaml", "input": {}}}
    assert "template_unknown_variable" not in template_checks.holder_spots(
        blueprint, "automation", frozenset(), lambda _e: True, known)
    # A script may be handed any variable, so only its functions are judged.
    script = {"sequence": [{"action": "notify.phone", "data": {"message": "{{ who }} {{ stats() }}"}}]}
    script_spots = template_checks.holder_spots(script, "script", frozenset(), lambda _e: True, known)
    assert sorted(script_spots) == ["template_unknown_function"]


@pytest.mark.parametrize(("text", "sources"), [
    ("{{ states('sensor.meter') | float(0) }}", ["sensor.meter"]),
    ("{{ states('sensor.meter') | int(default=0) }}", ["sensor.meter"]),
    ("{{ float(states('sensor.meter'), 0) * 1000 }}", ["sensor.meter"]),
    ("{{ ['sensor.a', 'sensor.b'] | map('states') | map('float', 0) | sum }}", [None]),
    ("{{ [states('sensor.a'), states('sensor.b')] | map('float', 0) | sum }}", [None]),
    ("{% set a = states('sensor.meter') %}{{ a | float(0) }}", [None]),
    # It fails instead, or falls back to something that is not a smaller total.
    ("{{ states('sensor.meter') | float }}", []),
    ("{{ states('sensor.meter') | float(none) }}", []),
    ("{{ states('sensor.meter') | float(5) }}", []),
    # It checks its source, or keeps its own last value.
    ("{{ states('sensor.meter') | float(0) if has_value('sensor.meter') else none }}", []),
    ("{{ none if states('sensor.meter') in ['unavailable', 'unknown'] else states('sensor.meter') | float(0) }}", []),
    ("{{ states('sensor.meter') | float(this.state | float(0)) }}", []),
    ("{{ '3' | float(0) }}", []),
])
def test_a_missing_source_counted_as_zero(text, sources):
    tree = template_checks._parse(text)
    assert tree is not None
    assert template_checks.zero_fallbacks(tree) == sources


async def test_a_running_total_that_falls_to_zero_without_an_availability_template(hass: HomeAssistant):
    """Only a total_increasing sensor counts: Core takes its fall for a new meter. An availability template,
    stored flat or in the settings page's section, makes it unavailable instead."""
    state = "{{ states('sensor.meter') | float(0) }}"
    base = {"template_type": "sensor", "state": state}
    for title, options in (("Total", {"state_class": "total_increasing"}), ("Power", {"state_class": "measurement"}),
                           ("Flat", {"state_class": "total_increasing", "availability": "{{ has_value('sensor.meter') }}"}),
                           ("Section", {"state_class": "total_increasing",
                                        "additional_options": {"availability": "{{ has_value('sensor.meter') }}"}})):
        entry = MockConfigEntry(domain="template", title=title, options={**base, "name": title, **options})
        entry.add_to_hass(hass)
        er.async_get(hass).async_get_or_create("sensor", "template", entry.entry_id, config_entry=entry,
                                               suggested_object_id=title.lower())
    hass.config.components.add("template")
    _write(hass, "configuration.yaml", {"template": [{"sensor": [
        {"name": "Fine", "unique_id": "fine", "state_class": "total", "state": state},
        {"name": "Water", "unique_id": "water", "state_class": "total_increasing", "state": state}]}]})
    found = [f for f in await template_checks.templates(_ctx(hass)) if f.problem == "template_zero_total"]
    helper, written = sorted(found, key=lambda f: f.object_kind)
    assert helper.object_id == "sensor.total" and helper.severity == "medium"
    assert helper.fix is not None and helper.fix["kind"] == "edit_template_helper"
    assert helper.evidence["spots"] == [{"path": "config.state", "how": "zero", "entity": "sensor.meter"}]
    assert written.object_kind == "template" and written.manual == "yaml_edit"
    assert [spot["path"] for spot in written.evidence["spots"]] == ["config.sensor[1].state"]
