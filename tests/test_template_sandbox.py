"""The access key template sandbox exposes only permission-filtered entity state.

A render over an access key's permitted snapshot must not leak state through
helper functions, Jinja2 filters or enumeration helpers.
"""

from __future__ import annotations

import pytest
from jinja2.exceptions import TemplateAssertionError
from homeassistant.helpers.template import Template
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.template_sandbox import (
    ScrubbedState, build_permitted_states, render_template_snapshot,
)
from custom_components.phoenix_mcp.access_key_store import (
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
)


def _core_has_timedelta_string() -> bool:
    """Whether this Home Assistant's templates know timedelta_string (absent on the oldest supported releases)."""
    from importlib.util import find_spec

    spec = find_spec("homeassistant.helpers.template.extensions.datetime")
    return spec is not None and spec.origin is not None and "timedelta_string" in open(spec.origin, encoding="utf-8").read()


_NEEDS_TIMEDELTA_STRING = pytest.mark.skipif(
    not _core_has_timedelta_string(), reason="this Home Assistant has no timedelta_string")


def _scoped_access_key() -> AccessKeyRecord:
    """An access key that can READ sensor.allowed but has no grant for sensor.secret."""
    return AccessKeyRecord(
        id="t1",
        name="scoped",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="admin",
        cap_template_render="allow",
        permissions=PermissionTree(
            domains={},
            devices={},
            entities={"sensor.allowed": PermissionNode(state="YELLOW")},
        ),
    )


def _render(template: str, access_key: AccessKeyRecord, hass) -> str:
    """Render as the worker does: over a detached snapshot of the permitted state."""
    return render_template_snapshot(template, build_permitted_states(access_key, hass))


@pytest.fixture
def two_states(hass):
    hass.states.async_set("sensor.allowed", "42")
    hass.states.async_set("sensor.secret", "topsecret")
    return hass


@pytest.mark.parametrize("attributes", [{"unit_of_measurement": "%"}, {}, {"unit_of_measurement": ""}])
async def test_state_with_unit_matches_core_outside_sensor_rounding(hass, attributes):
    """Core rounds a sensor to its display precision; elsewhere the two agree exactly."""
    hass.states.async_set("input_number.level", "42.0", attributes)
    expected = Template("{{ states.input_number.level.state_with_unit }}", hass).async_render(parse_result=False)
    access_key = AccessKeyRecord(
        id="t2", name="unit", access_key_hash="x", created_at=utcnow(), created_by="admin",
        permissions=PermissionTree(entities={"input_number.level": PermissionNode(state="YELLOW")}),
    )
    permitted = build_permitted_states(access_key, hass)
    detached = {entity_id: ScrubbedState.from_dict(state.as_dict()) for entity_id, state in permitted.items()}
    for snapshot in (permitted, detached):
        assert render_template_snapshot("{{ states.input_number.level.state_with_unit }}", snapshot) == expected
        assert render_template_snapshot(
            "{% for s in states.input_number %}{{ s.state_with_unit }}{% endfor %}", snapshot) == expected


@pytest.mark.parametrize("template", [
    "{{ states('input_number.level', with_unit=True) }}",
    "{{ states('input_number.level', rounded=True) }}",
    "{{ states('input_number.level', rounded=False, with_unit=True) }}",
    "{{ states('input_number.level', False, True) }}",
    "{{ states('input_number.level', True) }}",
    "{{ states('input_number.missing', True, True) }}",
])
@pytest.mark.parametrize("attributes", [{"unit_of_measurement": "°C"}, {}])
async def test_the_states_function_takes_cores_arguments(hass, template, attributes):
    """Outside a sensor's display rounding, states() with rounded and with_unit answers as Core does."""
    hass.states.async_set("input_number.level", "21.456", attributes)
    expected = Template(template, hass).async_render(parse_result=False)
    access_key = AccessKeyRecord(
        id="t3", name="unit", access_key_hash="x", created_at=utcnow(), created_by="admin",
        permissions=PermissionTree(entities={"input_number.level": PermissionNode(state="YELLOW")}),
    )
    snapshot = {entity_id: ScrubbedState.from_dict(state.as_dict())
                for entity_id, state in build_permitted_states(access_key, hass).items()}
    assert render_template_snapshot(template, snapshot) == expected


def test_permitted_entity_renders(two_states):
    access_key = _scoped_access_key()
    assert _render("{{ states('sensor.allowed') }}", access_key, two_states) == "42"


def test_out_of_scope_state_function_returns_unknown(two_states):
    access_key = _scoped_access_key()
    assert _render("{{ states('sensor.secret') }}", access_key, two_states) == "unknown"


@pytest.mark.parametrize(
    ("template", "expected"),
    [
        ("{{ state_attr('sensor.secret', 'friendly_name') }}", "None"),
        ("{{ is_state('sensor.secret', 'topsecret') }}", "False"),
        ("{{ has_value('sensor.secret') }}", "False"),
    ],
)
def test_state_helpers_as_functions_do_not_leak(two_states, template, expected):
    """The permission-restricted helper functions answer as if the entity is absent."""
    access_key = _scoped_access_key()
    out = _render(template, access_key, two_states)
    assert out == expected
    assert "topsecret" not in out


@pytest.mark.parametrize(
    "template",
    [
        "{{ 'sensor.secret' | states }}",
        "{{ 'sensor.secret' | state_attr('friendly_name') }}",
        "{{ 'sensor.secret' | has_value }}",
        "{{ ['sensor.secret'] | expand | map(attribute='entity_id') | list }}",
    ],
)
def test_state_helpers_as_filters_do_not_leak(two_states, template):
    """State helpers used as filters must not expose real state."""
    access_key = _scoped_access_key()
    with pytest.raises(TemplateAssertionError, match="No filter named") as exc:
        _render(template, access_key, two_states)
    assert "topsecret" not in str(exc.value)


@pytest.mark.parametrize(
    "template",
    [
        "{{ area_entities('Kitchen') }}",
        "{{ integration_entities('hue') }}",
        "{{ states.sensor | map(attribute='entity_id') | list }}",
    ],
)
def test_enumeration_helpers_blocked(two_states, template):
    """Enumeration helpers return empty (blocklist stubs) or raise; none reveals sensor.secret."""
    access_key = _scoped_access_key()
    # Control render first: shows the sandbox renderer works in this code path, so
    # a wholesale rendering failure fails loudly instead of passing as "did not leak".
    assert _render("{{ states('sensor.allowed') }}", access_key, two_states) == "42"
    try:
        out = _render(template, access_key, two_states)
    except Exception as exc:
        # A controlled block (raise) is acceptable, but the exception text must not
        # leak either.
        assert "sensor.secret" not in str(exc) and "topsecret" not in str(exc)
        return
    assert "sensor.secret" not in out
    assert "topsecret" not in out


def test_time_helpers_available(two_states):
    """now()/utcnow()/today_at() work although the hass-less environment omits them by default."""
    access_key = _scoped_access_key()
    out = _render("{{ now().year }}", access_key, two_states)
    assert int(out) >= 2024
    out = _render("{{ utcnow().year }}", access_key, two_states)
    assert int(out) >= 2024
    # today_at returns a datetime; just confirm it renders without error.
    _render("{{ today_at('00:00') }}", access_key, two_states)


@pytest.mark.parametrize(
    "template",
    [
        "{{ is_state('sensor.allowed', ['41', '42']) }}",
        "{{ is_state('sensor.allowed', ['41']) }}",
        "{{ '12:00' | today_at }}",
        "{{ as_datetime('2020-01-01T00:00:00+00:00') | relative_time }}",
        "{{ as_datetime('2020-01-01T00:00:00+00:00') | time_since(2) }}",
        "{{ as_datetime('2020-01-01T00:00:00+00:00') | time_until }}",
        "{{ as_datetime('2999-01-01T00:00:00+00:00') | time_until }}",
        pytest.param("{{ timedelta(hours=26, minutes=5) | timedelta_string(2) }}", marks=_NEEDS_TIMEDELTA_STRING),
        pytest.param("{{ timedelta_string(timedelta(minutes=90)) }}", marks=_NEEDS_TIMEDELTA_STRING),
        pytest.param("{{ 'text' | timedelta_string }}", marks=_NEEDS_TIMEDELTA_STRING),
    ],
)
def test_state_and_time_helpers_answer_as_core_does(two_states, template):
    """The sandbox's own state and time helpers take the arguments and filter forms Core takes."""
    expected = Template(template, two_states).async_render(parse_result=False)
    assert _render(template, _scoped_access_key(), two_states) == str(expected).strip()


def test_safe_math_filters_available(two_states):
    access_key = _scoped_access_key()
    assert _render("{{ [3,1,2] | sort | first }}", access_key, two_states) == "1"
    assert _render("{{ 10 | int + 5 }}", access_key, two_states) == "15"


def test_sandbox_audit_reports_no_unrecognized_names(caplog):
    """The runtime audit emits no warning for the installed HA version.

    Every name in the render environment is blocked, overridden, or known-safe.
    """
    import logging

    from custom_components.phoenix_mcp import _audit_template_sandbox

    with caplog.at_level(logging.WARNING, logger="custom_components.phoenix_mcp"):
        _audit_template_sandbox()
    sandbox_warnings = [
        r for r in caplog.records if "template sandbox" in r.getMessage()
    ]
    assert not sandbox_warnings, [r.getMessage() for r in sandbox_warnings]
