"""Home Assistant's schema engine, probatio, retains validation and authority checks."""

import pytest

from homeassistant.helpers import config_validation as cv
from homeassistant.exceptions import HomeAssistantError

from custom_components.phoenix_mcp import ai_task
from custom_components.phoenix_mcp.schema_compat import schema_engine
from custom_components.phoenix_mcp.template_scope import HelperScopeError, validate_template_selectors


@pytest.fixture
def engine():
    import probatio

    return probatio


def test_native_engine_comes_from_home_assistant_not_installed_packages(engine):
    schema = engine.Schema({})
    assert isinstance(cv.PLATFORM_SCHEMA, engine.Schema)
    assert schema_engine() is engine
    assert schema_engine(schema) is engine


def test_unknown_engine_is_not_silently_replaced(monkeypatch):
    monkeypatch.setattr(cv, "PLATFORM_SCHEMA", object())  # Core cannot: it ships only the one schema engine
    with pytest.raises(TypeError, match="Unsupported"):
        schema_engine()


def test_ai_task_preserves_native_and_legacy_structure_validation(engine):
    from homeassistant.helpers.selector import NumberSelector, TextSelector

    schema = engine.Schema({
        engine.Required("summary"): TextSelector({}),
        engine.Optional("priority"): NumberSelector({"min": 1, "max": 5}),
    }, extra=engine.PREVENT_EXTRA)
    advertised = ai_task._structure_to_json(schema)
    assert advertised["required"] == ["summary"]
    assert advertised["properties"]["priority"]["minimum"] == 1
    assert advertised["additionalProperties"] is False
    assert ai_task._parse_structured('{"summary":"ok","priority":2}', schema) == {
        "summary": "ok", "priority": 2,
    }
    for value in ['{}', '{"summary":7}', '{"summary":"ok","priority":9}',
                  '{"summary":"ok","other":true}']:
        with pytest.raises(HomeAssistantError):
            ai_task._parse_structured(value, schema)


@pytest.mark.parametrize("field", ["press", "device_id"])
@pytest.mark.parametrize("nested", [False, True])
def test_template_selectors_refuse_future_authority_on_both_engines(monkeypatch, engine, field, nested):
    from homeassistant.components.template import config_flow
    from homeassistant.data_entry_flow import section
    from homeassistant.helpers.selector import ActionSelector, DeviceSelector

    selector = ActionSelector({}) if field == "press" else DeviceSelector({})
    inner = engine.Schema({engine.Optional(field): selector})
    outer = engine.Schema({engine.Optional("options"): section(inner)})
    monkeypatch.setattr(config_flow, "config_schema", lambda _: outer)  # Core cannot: its Template schemas keep actions and devices outside their sections
    validate_template_selectors({"options": {field: []}}, "button")
    value = [{"action": "homeassistant.restart"}] if field == "press" else "device"
    options = {"options": {field: value}} if nested else {field: value}
    with pytest.raises(HelperScopeError, match="future authority"):
        validate_template_selectors(options, "button")


@pytest.mark.parametrize("field", ["press", "device_id"])
def test_template_selectors_refuse_future_authority_in_cores_own_schema(field):
    """Core's own button schema carries an action and a device field; a nonempty one is refused."""
    from homeassistant.components.template import config_flow

    assert field in {str(key) for key in config_flow.config_schema("button").schema}
    validate_template_selectors({field: []}, "button")
    value = [{"action": "homeassistant.restart"}] if field == "press" else "device"
    with pytest.raises(HelperScopeError, match="future authority"):
        validate_template_selectors({field: value}, "button")


def test_form_section_is_recognised_by_its_home_assistant_class_only(engine):
    """A Core section around a schema is a section; a nested schema alone or a lookalike class is not."""
    from homeassistant.data_entry_flow import section

    from custom_components.phoenix_mcp.tool_common import is_form_section

    lookalike = type("section", (), {"schema": engine.Schema({})})
    lookalike.__module__ = "homeassistant.data_entry_flow"
    assert is_form_section(section(engine.Schema({engine.Optional("timeout"): int})))
    assert not is_form_section(engine.Schema({}))
    assert not is_form_section(lookalike())
