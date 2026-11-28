"""A template trigger or condition that one native trigger or condition expresses is named, never changed.

Only exact shapes are matched, from the template's parsed form: a finding must name a native form
Home Assistant runs the same way, so anything with a second entity, a variable, a default, an
else path or arithmetic is left alone. A hidden entity turns the finding off instead of naming it.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.authoring_validation import native_form_findings
from custom_components.phoenix_mcp.const import REFERENCE_WARNING_MAX
from custom_components.phoenix_mcp.tools import discovery

HIDDEN = "light.hidden"


def _readable(entity_id: str) -> bool:
    return entity_id != HIDDEN


def _trigger(template: str, **extra) -> dict:
    return {"triggers": [{"trigger": "template", "value_template": template, **extra}], "actions": []}


def _condition(template: str, **extra) -> dict:
    return {"triggers": [{"trigger": "event", "event_type": "probe"}],
            "conditions": [{"condition": "template", "value_template": template, **extra}], "actions": []}


def _native(finding: str) -> dict:
    return json.loads(finding.split("expresses: ", 1)[1].split(". The template", 1)[0])


@pytest.mark.parametrize(("template", "expected"), [
    ("{{ is_state('light.porch', 'on') }}", {"trigger": "state", "entity_id": "light.porch", "to": "on"}),
    ("{{ states('light.porch') == 'on' }}", {"trigger": "state", "entity_id": "light.porch", "to": "on"}),
    ("{{ 'on' == states('light.porch') }}", {"trigger": "state", "entity_id": "light.porch", "to": "on"}),
    ("{{ states('sensor.temp') | float > 25 }}", {"trigger": "numeric_state", "entity_id": "sensor.temp", "above": 25}),
    ("{{ states('sensor.temp')|float < -3.5 }}", {"trigger": "numeric_state", "entity_id": "sensor.temp", "below": -3.5}),
    ("{{ 10 < states('sensor.temp') | float }}", {"trigger": "numeric_state", "entity_id": "sensor.temp", "above": 10}),
    ("{{ is_state_attr('climate.hall', 'hvac_action', 'heating') }}",
     {"trigger": "state", "entity_id": "climate.hall", "attribute": "hvac_action", "to": "heating"}),
    ("{{ now().strftime('%H:%M') == '07:30' }}", {"trigger": "time", "at": "07:30:00"}),
    ("{{ states('sensor.time') == '22:05' }}", {"trigger": "time", "at": "22:05:00"}),
    ("  {{ is_state('light.porch', 'on') }}\n", {"trigger": "state", "entity_id": "light.porch", "to": "on"}),
])
def test_a_template_trigger_names_its_native_form(template, expected):
    [finding] = native_form_findings(_trigger(template), _readable)
    assert finding.startswith(f"config.triggers[0] is a template trigger that a native {expected['trigger']} trigger")
    assert _native(finding) == expected


@pytest.mark.parametrize(("template", "expected"), [
    ("{{ is_state('light.porch', 'on') }}", {"condition": "state", "entity_id": "light.porch", "state": "on"}),
    ("{{ states('sensor.temp') | float > 25 }}", {"condition": "numeric_state", "entity_id": "sensor.temp", "above": 25}),
    ("{{ is_state_attr('climate.hall', 'hvac_action', 'idle') }}",
     {"condition": "state", "entity_id": "climate.hall", "attribute": "hvac_action", "state": "idle"}),
])
def test_a_template_condition_names_its_native_form(template, expected):
    [finding] = native_form_findings(_condition(template), _readable)
    assert finding.startswith("config.conditions[0] is a template condition")
    assert _native(finding) == expected


@pytest.mark.parametrize("template", [
    "{{ is_state('light.porch', 'on') and is_state('light.hall', 'on') }}",
    "{{ states('light.porch') == states('light.hall') }}",
    "{{ is_state(entity, 'on') }}",
    "{{ states('sensor.temp') | float(0) > 25 }}",
    "{{ states('sensor.temp') | int > 25 }}",
    "{{ states('sensor.temp') | float | round > 25 }}",
    "{{ states('sensor.temp') | float >= 25 }}",
    "{{ states('sensor.temp') | float > limit }}",
    "{{ (states('sensor.temp') | float + 2) > 25 }}",
    "{{ states('light.porch') != 'on' }}",
    "{{ 'on' if is_state('light.porch', 'on') else 'off' }}",
    "{% if is_state('light.porch', 'on') %}true{% endif %}",
    "{{ has_value('light.porch') and is_state('light.porch', 'on') }}",
    "{{ states('light.porch') not in ['unavailable', 'unknown'] }}",
    "{{ now().hour >= 7 }}",
    "{{ (now() - states.light.porch.last_changed).seconds > 60 }}",
    "{{ now().strftime('%H:%M:%S') == '07:30:00' }}",
    "{{ now().strftime('%H:%M') == '7:30' }}",
    "{{ is_state('light.porch', ['on', 'off']) }}",
    "{{ is_state('light.porch', 'a\"b') }}",
    "{{ is_state('Light.Porch', 'on') }}",
    "on {{ is_state('light.porch', 'on') }}",
    "{{ is_state('light.porch', 'on') }}{{ true }}",
    "{{ is_state('light.porch' 'on') ",
    "{{ " + "1 + " * 200 + "1 }}",
])
def test_anything_else_is_left_alone(template):
    assert native_form_findings(_trigger(template), _readable) == []
    assert native_form_findings(_condition(template), _readable) == []


def test_a_clock_compare_is_not_a_condition():
    assert native_form_findings(_condition("{{ now().strftime('%H:%M') == '07:30' }}"), _readable) == []


def test_a_hidden_entity_turns_the_finding_off():
    for config in (_trigger(f"{{{{ is_state('{HIDDEN}', 'on') }}}}"), _condition(f"{{{{ states('{HIDDEN}') == 'on' }}}}")):
        assert native_form_findings(config, _readable) == []
        # The same template is named for a key that can read the entity.
        assert HIDDEN in json.dumps(native_form_findings(config, lambda _entity_id: True))


def test_disabled_steps_and_blueprints_are_skipped():
    template = "{{ is_state('light.porch', 'on') }}"
    assert native_form_findings(_trigger(template, enabled=False), _readable) == []
    assert native_form_findings(_condition(template, enabled=False), _readable) == []
    assert native_form_findings({"use_blueprint": {"path": "x.yaml", "input": {"t": template}}}, _readable) == []
    assert native_form_findings(_trigger({"input": "t"}), _readable) == []


def test_nested_conditions_and_a_for_are_named():
    config = {"triggers": [{"trigger": "template", "value_template": "{{ is_state('light.porch', 'on') }}", "for": "00:05:00"}],
              "actions": [{"if": [{"condition": "template", "value_template": "{{ is_state('light.porch', 'off') }}"}],
                           "then": [{"delay": 1}]}]}
    trigger, condition = native_form_findings(config, _readable)
    assert trigger.endswith(" Keep its for.")
    assert condition.startswith("config.actions[0].if[0] is a template condition")


def test_many_findings_are_capped():
    config = {"triggers": [{"trigger": "template", "value_template": "{{ is_state('light.porch', 'on') }}"}] * (REFERENCE_WARNING_MAX + 3)}
    findings = native_form_findings(config, _readable)
    assert len(findings) == REFERENCE_WARNING_MAX + 1


@pytest.fixture
async def home(hass):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"guest": {}, "hidden": {}}})
    await hass.async_block_till_done()
    return hass


@pytest.mark.parametrize("entity_id", ["input_boolean.guest", "input_boolean.hidden"])
async def test_validate_names_the_native_form_only_for_a_readable_entity(home, entity_id):
    key = AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                          cap_diagnostics="allow",
                          permissions=PermissionTree(entities={"input_boolean.guest": PermissionNode(state="GREEN")}))
    config = {"triggers": [{"trigger": "template", "value_template": f"{{{{ is_state('{entity_id}', 'on') }}}}"}],
              "actions": [{"delay": 1}]}
    result, outcome, _ = await discovery._tool_validate_automation_or_script(
        {"type": "automation", "config": config}, key, home, MagicMock())
    body = json.loads(result["content"][0]["text"])
    assert outcome == "allowed" and body["valid"] is True
    if entity_id == "input_boolean.guest":
        [warning] = body["warnings"]
        assert _native(warning) == {"trigger": "state", "entity_id": entity_id, "to": "on"}
    else:
        assert "warnings" not in body
        assert "input_boolean.hidden" not in json.dumps(body.get("warnings", []))


async def test_a_saved_config_carries_the_finding_beside_its_other_warnings(home):
    key = AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                          permissions=PermissionTree(entities={"input_boolean.guest": PermissionNode(state="GREEN")}))
    config = {"triggers": [{"trigger": "template", "value_template": "{{ is_state('input_boolean.guest', 'on') }}"}],
              "actions": [{"action": "input_boolean.turn_on", "target": {"entity_id": "input_boolean.guest"}}]}
    [warning] = await discovery.async_config_warnings(home, key, "automation", config)
    assert _native(warning) == {"trigger": "state", "entity_id": "input_boolean.guest", "to": "on"}
