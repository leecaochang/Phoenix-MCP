"""Native action tools keep argument-shape refusals distinct from access refusals.

`resolve_intent_entities` returns an empty list for three unrelated reasons: the
caller gave nothing usable to select on, the selectors matched nothing, and the
access key may not touch what matched. Collapsing all three into "No accessible
entities matched your request." makes an agent that sent a malformed argument
read its own mistake as a permission decision and retry it unchanged.

Only the FIRST is separated, because it is decided entirely from the caller's own
arguments before anything is resolved, so it can never become an oracle. The other
two stay byte-identical, and the test that pins that must never be relaxed.

The second half covers the mixed-target drop: a call resolving a light and a lock
under cap_physical_control deny actuates the light, so the dropped lock is named;
otherwise the caller cannot tell it from a room with no lock in it.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import CAP_ALLOW, CAP_DENY
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.policy_engine import Permission, normalize_intent_selectors
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.tools.native import (
    _ALL_TARGET_SELECTORS,
    _selector_refusal_message,
    _validate_integer_range,
    _validate_number_range,
    _validate_string_enum,
    _with_declined_targets,
    _tool_hass_climate_set_temperature,
    _tool_hass_fan_set_speed,
    _tool_hass_light_set,
    _tool_hass_media_next,
    _tool_hass_media_pause,
    _tool_hass_media_player_mute,
    _tool_hass_media_player_unmute,
    _tool_hass_media_previous,
    _tool_hass_media_search_and_play,
    _tool_hass_media_unpause,
    _tool_hass_set_position,
    _tool_hass_set_volume,
    _tool_hass_set_volume_relative,
    _tool_hass_stop_moving,
    _tool_hass_turn_off,
    _tool_hass_turn_on,
    _tool_hass_vacuum_return_to_base,
    _tool_hass_vacuum_start,
)

NATIVE = "custom_components.phoenix_mcp.tools.native"
COLLAPSED = "No accessible entities matched your request."


def _access_key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u", permissions=PermissionTree(), **caps,
    )


def _text(response: dict) -> str:
    return response["content"][0]["text"]


_TARGETED_NATIVE_ACTIONS = (
    (_tool_hass_light_set, {"brightness": 50}, False),
    (_tool_hass_fan_set_speed, {"percentage": 50}, False),
    (_tool_hass_climate_set_temperature, {"temperature": 21}, False),
    (_tool_hass_set_position, {"position": 50}, True),
    (_tool_hass_set_volume, {"volume_level": 50}, False),
    (_tool_hass_set_volume_relative, {"volume_step": "up"}, True),
    (_tool_hass_media_pause, {}, False),
    (_tool_hass_media_unpause, {}, False),
    (_tool_hass_media_next, {}, False),
    (_tool_hass_media_previous, {}, False),
    (_tool_hass_media_search_and_play, {"search_query": "News"}, False),
    (_tool_hass_media_player_mute, {}, False),
    (_tool_hass_media_player_unmute, {}, False),
    (_tool_hass_vacuum_start, {}, False),
    (_tool_hass_vacuum_return_to_base, {}, False),
    (_tool_hass_stop_moving, {}, True),
)


async def _call_targeted_action(handler, args: dict, needs_data: bool):
    call_args = (args, _access_key(), MagicMock())
    if needs_data:
        call_args += (MagicMock(),)
    return await handler(*call_args)


# ---------------------------------------------------------------------------
# The shared normaliser
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"name": ["Front Door Lock", "Rear door lock"]},  # a list where a string belongs
        {"name": True, "area": 3, "floor": {"a": 1}},
        {"domain": "not-an-array"},
        {"domain": ["light", 7]},
    ],
)
def test_normalizer_reports_whether_anything_usable_survived(args):
    selectors = normalize_intent_selectors(
        name=args.get("name"), area=args.get("area"), floor=args.get("floor"),
        domains=args.get("domain"), device_classes=args.get("device_class"),
    )
    assert selectors.none_usable


def test_normalizer_never_stringifies_a_wrong_shape():
    # str(["a"]) would invent an argument nobody sent, which then has to be
    # refused with a message about a value nobody typed.
    selectors = normalize_intent_selectors(name=["Front Door Lock"], area=7)
    assert selectors.name is None
    assert selectors.area is None


# ---------------------------------------------------------------------------
# A refused value names its field
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("validate,args,expected", [
    (_validate_integer_range, ("brightness", 500, 0, 100), "brightness: 500 is greater than the maximum of 100"),
    (_validate_integer_range, ("brightness", -1, 0, 100), "brightness: -1 is less than the minimum of 0"),
    (_validate_integer_range, ("position", "high", 0, 100), "position: 'high' is not of type 'integer'"),
    (_validate_number_range, ("temperature", "warm"), "temperature: 'warm' is not of type 'number'"),
    (_validate_number_range, ("temperature", float("inf")), "temperature: 'inf' is not a finite number"),
    (_validate_number_range, ("temperature", 9.5, 10.0), "temperature: 9.5 is less than the minimum of 10.0"),
    (_validate_number_range, ("temperature", 31.5, None, 30.0), "temperature: 31.5 is greater than the maximum of 30.0"),
    (_validate_string_enum, ("volume_step", 3, ["up", "down"]), "volume_step: '3' is not of type 'string'"),
    (_validate_string_enum, ("volume_step", "left", ["up", "down"]), "volume_step: 'left' is not one of ['up', 'down']"),
])
def test_a_refused_value_names_its_field(validate, args, expected):
    assert validate(*args) == f"Input validation error: {expected}"


async def test_a_tool_refusal_names_the_field_the_caller_got_wrong():
    response, outcome, _resource = await _tool_hass_light_set(
        {"name": "Lamp", "brightness": 500}, _access_key(), MagicMock(),
    )
    assert outcome == "invalid_request"
    assert _text(response) == "Input validation error: brightness: 500 is greater than the maximum of 100"


# ---------------------------------------------------------------------------
# The caller-argument case is separated
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("handler", [_tool_hass_turn_on, _tool_hass_turn_off])
@pytest.mark.parametrize(
    "args",
    [
        {},
        {"name": ["Front Door Lock", "Rear door lock"]},
        {"entity_id": "light.kitchen"},  # a parameter these tools do not accept
    ],
)
async def test_no_usable_selector_is_reported_as_a_bad_argument(handler, args):
    response, outcome, _resource = await handler(args, _access_key(), MagicMock(), MagicMock())
    assert outcome == "invalid_request"
    # A malformed selector is named; an absent one gets the generic message.
    assert _text(response) == _selector_refusal_message(_ALL_TARGET_SELECTORS) if "name" not in args else _text(response).startswith(
        "No usable targeting parameter was given: name has an unusable shape")
    # It must name the parameters and their shapes: the commonest way to land
    # here is a shape error, and "give me a selector" does not fix that.
    for param in ("name", "area", "floor", "domain", "device_class"):
        assert param in _text(response)


@pytest.mark.parametrize("handler", [_tool_hass_turn_on, _tool_hass_turn_off])
async def test_a_real_selector_that_matches_nothing_stays_collapsed(handler):
    """The leak boundary. Never relax this.

    Matched-nothing and denied must remain byte-identical to each other, and
    must NOT borrow the argument-shaped message: that would turn the pair into
    an oracle for what this access key can see.
    """
    with patch(f"{NATIVE}.resolve_intent_entities", MagicMock(return_value=[])):
        response, outcome, _resource = await handler(
            {"area": "Kitchen"}, _access_key(), MagicMock(), MagicMock())
    assert outcome == "denied"
    assert _text(response) == COLLAPSED
    assert _selector_refusal_message(_ALL_TARGET_SELECTORS) not in _text(response)


@pytest.mark.parametrize("handler", [_tool_hass_turn_on, _tool_hass_turn_off])
async def test_one_real_selector_is_enough_to_proceed(handler):
    action = AsyncMock(return_value=({}, "allowed", "x"))
    with patch(f"{NATIVE}.resolve_intent_entities", MagicMock(return_value=["light.k"])), \
            patch(f"{NATIVE}._tool_intent_action", action):
        await handler({"domain": ["light"]}, _access_key(), MagicMock(), MagicMock())
    assert action.await_count == 1


@pytest.mark.parametrize(("handler", "operation", "needs_data"), _TARGETED_NATIVE_ACTIONS)
@pytest.mark.parametrize(
    "bad_selector",
    [
        {},
        {"name": ["Kitchen", "Hall"]},
        {"entity_id": "light.kitchen"},
        {"domain": "light"},
        {"domain": ["light", 7]},
    ],
)
async def test_every_targeted_native_action_refuses_an_unusable_selector(
    handler, operation, needs_data, bad_selector,
):
    resolver = MagicMock(return_value=["light.kitchen"])
    action = AsyncMock(return_value=({}, "allowed", "x"))
    gate = AsyncMock(return_value=None)
    with patch(f"{NATIVE}.resolve_intent_entities", resolver), \
            patch(f"{NATIVE}._tool_intent_action", action), \
            patch(f"{NATIVE}._gate", gate):
        response, outcome, _resource = await _call_targeted_action(
            handler, {**operation, **bad_selector}, needs_data,
        )
    assert outcome == "invalid_request"
    assert "No usable targeting parameter" in _text(response)
    resolver.assert_not_called()
    action.assert_not_awaited()
    gate.assert_not_awaited()


@pytest.mark.parametrize(
    ("tool_name", "operation"),
    [
        ("fan__HassFanSetSpeed", {"percentage": 50}),
        ("media_player__HassSetVolume", {"volume_level": 50}),
        ("media_player__HassMediaPause", {}),
        ("media_player__HassMediaUnpause", {}),
        ("media_player__HassMediaNext", {}),
        ("media_player__HassMediaPrevious", {}),
        ("media_player__HassMediaPlayerMute", {}),
        ("media_player__HassMediaPlayerUnmute", {}),
        ("vacuum__HassVacuumStart", {}),
        ("vacuum__HassVacuumReturnToBase", {}),
    ],
)
async def test_public_dispatcher_rejects_wrong_fixed_domain_before_resolution(
    tool_name, operation,
):
    resolver = MagicMock(return_value=["fan.one", "fan.two"])
    action = AsyncMock(return_value=({}, "allowed", tool_name))
    with patch(f"{NATIVE}.resolve_intent_entities", resolver), \
            patch(f"{NATIVE}._tool_intent_action", action):
        response, outcome, _resource = await _call_tool(
            tool_name,
            {"domain": ["light"], **operation},
            _access_key(),
            MagicMock(),
            MagicMock(),
        )
    assert outcome == "invalid_request"
    assert "domain must contain only" in _text(response)
    resolver.assert_not_called()
    action.assert_not_awaited()


@pytest.mark.parametrize(
    ("handler", "args", "needs_data", "argument"),
    [
        (_tool_hass_light_set, {"name": "Lamp"}, False, "brightness, color or temperature"),
        (_tool_hass_fan_set_speed, {"name": "Fan"}, False, "percentage"),
        (_tool_hass_climate_set_temperature, {"name": "Thermostat"}, False, "temperature"),
        (_tool_hass_set_position, {"name": "Blind"}, True, "position"),
        (_tool_hass_set_volume, {"name": "Speaker"}, False, "volume_level"),
        (_tool_hass_set_volume_relative, {"name": "Speaker"}, True, "volume_step"),
        (_tool_hass_media_search_and_play, {"name": "Speaker"}, False, "search_query"),
    ],
)
async def test_required_operation_arguments_are_checked_before_dispatch(
    handler, args, needs_data, argument,
):
    resolver = MagicMock(return_value=["light.kitchen"])
    action = AsyncMock(return_value=({}, "allowed", "x"))
    gate = AsyncMock(return_value=None)
    with patch(f"{NATIVE}.resolve_intent_entities", resolver), \
            patch(f"{NATIVE}._tool_intent_action", action), \
            patch(f"{NATIVE}._gate", gate):
        response, outcome, _resource = await _call_targeted_action(handler, args, needs_data)
    assert outcome == "invalid_request"
    assert argument in _text(response)
    resolver.assert_not_called()
    action.assert_not_awaited()
    gate.assert_not_awaited()


@pytest.mark.parametrize("position", [None, -1, 101, True, "50"])
async def test_invalid_position_is_refused_before_the_confirmation_gate(position):
    args = {"name": "Blind"}
    if position is not None:
        args["position"] = position
    gate = AsyncMock(return_value=None)
    with patch(f"{NATIVE}._gate", gate):
        response, outcome, _resource = await _tool_hass_set_position(
            args, _access_key(), MagicMock(), MagicMock(),
        )
    assert outcome == "invalid_request"
    assert _text(response)
    gate.assert_not_awaited()


@pytest.mark.parametrize(
    ("step", "expected"),
    [
        (25, [(0.45, ["media_player.one"]), (1.0, ["media_player.two"])]),
        (-25, [(0.0, ["media_player.one"]), (0.65, ["media_player.two"])]),
        (0, [(0.2, ["media_player.one"]), (0.9, ["media_player.two"])]),
    ],
)
async def test_numeric_relative_volume_preserves_magnitude_and_clamps(hass, step, expected):
    from homeassistant.const import EVENT_CALL_SERVICE
    from homeassistant.core import callback
    from homeassistant.setup import async_setup_component

    entities = ["media_player.one", "media_player.two"]
    levels = {"media_player.one": 0.2, "media_player.two": 0.9}
    for entity_id, level in levels.items():
        hass.states.async_set(entity_id, "playing", {"volume_level": level})
    assert await async_setup_component(hass, "media_player", {})
    calls: list[dict] = []

    @callback
    def _record(event) -> None:
        calls.append(dict(event.data))

    hass.bus.async_listen(EVENT_CALL_SERVICE, _record)
    data = SimpleNamespace(mesa=None, mesa_setup_failed=False,
        store=SimpleNamespace(get_settings=lambda: SimpleNamespace(mesa_mode="off")))
    with patch(f"{NATIVE}.resolve_intent_entities", return_value=entities), \
            patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        _response, outcome, _resource = await _tool_hass_set_volume_relative(
            {"name": "Speakers", "volume_step": step}, _access_key(), hass, data,
        )
    assert outcome == "allowed"
    assert [
        (call["service_data"]["volume_level"], call["service_data"]["entity_id"]) for call in calls
    ] == expected
    assert {(call["domain"], call["service"]) for call in calls} == {("media_player", "volume_set")}


# ---------------------------------------------------------------------------
# A capability-dropped target is named
# ---------------------------------------------------------------------------


def _action_result(entity_ids: list[str]):
    payload = {
        "speech": {},
        "response_type": "action_done",
        "data": {"success": [{"name": e, "type": "entity", "id": e} for e in entity_ids], "failed": []},
    }
    return ({"content": [{"type": "text", "text": json.dumps(payload)}]}, "allowed", "HassTurnOff")


async def _turn_off_mixed(hass, access_key: AccessKeyRecord) -> dict:
    resolved = ["light.hall", "lock.front_door"]
    with patch(f"{NATIVE}.resolve_intent_entities", MagicMock(return_value=resolved)), \
            patch(f"{NATIVE}._tool_intent_action",
                  AsyncMock(return_value=_action_result(["light.hall"]))):
        response, outcome, _resource = await _tool_hass_turn_off(
            {"area": "Hall"}, access_key, hass, MagicMock())
    assert outcome == "allowed"
    return json.loads(_text(response))


async def test_a_dropped_physical_target_is_named_with_its_reason(hass):
    payload = await _turn_off_mixed(hass, _access_key(cap_physical_control=CAP_DENY))
    assert [e["id"] for e in payload["data"]["success"]] == ["light.hall"]
    assert payload["not_permitted"] == [
        {"name": "lock.front_door", "type": "entity", "id": "lock.front_door",
         "reason": "cap_physical_control"},
    ]


async def test_nothing_is_added_when_the_capability_permits(hass):
    # The field is conditional, the mesa_advisory convention: a caller must not
    # have to distinguish an empty list from an absent one.
    payload = await _turn_off_mixed(hass, _access_key(cap_physical_control=CAP_ALLOW))
    assert "not_permitted" not in payload


async def test_the_declined_list_never_rides_on_a_refusal(hass):
    """A denied call must stay exactly as opaque as it was.

    Everything resolved is physical and the capability is deny, so nothing
    survives and the tool refuses. Naming the dropped entities on THAT response
    would disclose the very targets the refusal exists to say nothing about.
    """
    with patch(f"{NATIVE}.resolve_intent_entities", MagicMock(return_value=["lock.front_door"])):
        response, outcome, _resource = await _tool_hass_turn_off(
            {"area": "Hall"}, _access_key(cap_physical_control=CAP_DENY), hass, MagicMock())
    assert outcome == "denied"
    assert _text(response) == COLLAPSED
    assert "lock.front_door" not in _text(response)


def test_declined_targets_are_never_added_to_a_non_allowed_result():
    """Pins the outcome check itself, not the JSON guard standing behind it.

    A refusal body is plain text, so a mistakenly annotated refusal would fail to
    parse and be left alone by accident. That accident is not the guarantee: only an
    ALLOWED action names what it dropped, and that must hold for a non-allowed
    result that parses perfectly well.
    """
    parseable = (
        {"content": [{"type": "text", "text": json.dumps({"speech": {}})}]},
        "denied",
        "HassTurnOff",
    )
    assert _with_declined_targets(parseable, ["lock.front_door"], MagicMock()) is parseable


@pytest.mark.parametrize("domain", [None, [], ["light"]])
async def test_light_set_empty_domain_preserves_explicit_name_selection(domain):
    resolver = MagicMock(return_value=["light.fixture"])
    action = AsyncMock(return_value=({}, "allowed", "HassLightSet"))
    with patch(f"{NATIVE}.resolve_intent_entities", resolver), patch(f"{NATIVE}._tool_intent_action", action):
        _, outcome, _ = await _call_tool(
            "light__HassLightSet", {"domain": domain, "name": "Fixture", "brightness": 50},
            _access_key(), MagicMock(), MagicMock(),
        )
    assert outcome == "allowed"
    assert resolver.call_args.kwargs["name"] == "Fixture"
    assert resolver.call_args.kwargs["domains"] == ["light"]
    action.assert_awaited_once()


@pytest.mark.parametrize("domain", [[], "", ["fan"], "fan"])
async def test_light_set_empty_or_wrong_domain_cannot_expand_implicit_selection(domain):
    with patch(f"{NATIVE}.resolve_intent_entities") as resolver:
        response, outcome, _ = await _call_tool(
            "light__HassLightSet", {"domain": domain, "brightness": 50},
            _access_key(), MagicMock(), MagicMock(),
        )
    assert outcome == "invalid_request"
    assert response["isError"]
    resolver.assert_not_called()


@pytest.mark.parametrize("args", [
    {"name": ["Kitchen Light"], "domain": ["light"]},
    {"name": {"item": "Kitchen Light"}, "domain": ["light"]},
    {"name": "Kitchen Light", "domain": "light"},
    {"area": ["Kitchen"], "domain": ["light"]},
    {"name": "Kitchen Light", "device_class": [3]},
])
async def test_one_malformed_selector_never_lets_the_others_widen_the_target(hass, args):
    """A malformed selector beside a valid one must refuse, not fall back to the valid one."""
    for eid, name in (("light.kitchen", "Kitchen Light"), ("light.hall", "Hall Light")):
        hass.states.async_set(eid, "on", {"friendly_name": name})
    action = AsyncMock(return_value=({}, "allowed", "x"))
    with patch(f"{NATIVE}._tool_intent_action", action):
        response, outcome, _ = await _tool_hass_turn_off(args, _access_key(), hass, MagicMock())
    assert outcome == "invalid_request"
    assert "has an unusable shape" in _text(response)
    action.assert_not_awaited()


async def test_cancel_all_timers_refuses_a_malformed_area(hass, service_calls):
    from homeassistant.setup import async_setup_component
    from custom_components.phoenix_mcp.tools.native import _tool_hass_cancel_all_timers
    assert await async_setup_component(hass, "timer", {})
    hass.states.async_set("timer.kitchen", "active", {})
    _, outcome, _ = await _tool_hass_cancel_all_timers({"area": ["Kitchen"]}, _access_key(), hass)
    assert outcome == "invalid_request"
    assert service_calls == []


# ---------------------------------------------------------------------------
# Rules lowered for Anthropic-format providers stay enforced at dispatch
# ---------------------------------------------------------------------------

_SAMPLE_OPERATION = {"percentage": 50, "temperature": 21, "position": 50, "volume_level": 50,
                     "volume_step": "up", "search_query": "News"}


def _tools_with_top_level_combinators() -> list[str]:
    from custom_components.phoenix_mcp.tool_defs import _NATIVE_TOOL_DEFS
    return [tool["name"] for tool in _NATIVE_TOOL_DEFS
            if any(key in tool["inputSchema"] for key in ("anyOf", "oneOf", "allOf"))]


@pytest.mark.parametrize("tool_name", _tools_with_top_level_combinators())
async def test_a_selector_rule_lowered_to_prose_is_still_refused_at_dispatch(tool_name):
    """Several providers refuse top-level combinators, so every provider adapter
    receives these rules as description text instead
    (llm.base._lowered_input_schema). That is only safe while the handler itself
    refuses what the combinator forbade. A new tool with a top-level combinator
    must keep this true."""
    from custom_components.phoenix_mcp.tool_defs import _NATIVE_TOOL_DEFS
    schema = next(tool["inputSchema"] for tool in _NATIVE_TOOL_DEFS if tool["name"] == tool_name)
    operation = {name: _SAMPLE_OPERATION[name] for name in schema.get("required", [])}
    if tool_name == "light__HassLightSet":
        operation["brightness"] = 50  # isolate the selector rule
    resolver = MagicMock(return_value=["light.kitchen"])
    action = AsyncMock(return_value=({}, "allowed", tool_name))
    with patch(f"{NATIVE}.resolve_intent_entities", resolver), \
            patch(f"{NATIVE}._tool_intent_action", action):
        response, outcome, _resource = await _call_tool(
            tool_name, operation, _access_key(cap_physical_control="allow"), MagicMock(), MagicMock())
    assert outcome == "invalid_request"
    assert "No usable targeting parameter" in _text(response)
    resolver.assert_not_called()
    action.assert_not_awaited()


@pytest.mark.parametrize(("tool", "args", "selector", "expected"), [
    ("intent__HassTurnOn", {"domain": "light"}, "domains", ["light"]),
    ("intent__HassTurnOff", {"device_class": "outlet"}, "device_classes", ["outlet"]),
    ("light__HassLightSet", {"domain": "light", "brightness": "40"}, "domains", ["light"]),
])
async def test_one_string_is_a_one_item_list_as_in_home_assistant(tool, args, selector, expected):
    """HA's intent slots use cv.ensure_list: a string never means "not provided"."""
    resolver = MagicMock(return_value=[])
    with patch(f"{NATIVE}.resolve_intent_entities", resolver):
        await _call_tool(tool, args, _access_key(), MagicMock(), MagicMock())
    assert resolver.call_args.kwargs[selector] == expected


@pytest.mark.parametrize(("tool", "field", "text", "value"), [
    ("light__HassLightSet", "brightness", "40", 40),
    ("fan__HassFanSetSpeed", "percentage", " 75 ", 75),
    ("intent__HassSetPosition", "position", "30", 30),
    ("media_player__HassSetVolume", "volume_level", "20", 20),
    ("climate__HassClimateSetTemperature", "temperature", "21.5", 21.5),
])
def test_numeric_text_is_coerced_as_home_assistant_does(tool, field, text, value):
    from custom_components.phoenix_mcp.tool_input import scalar_arguments
    arguments, error = scalar_arguments(tool, {"name": "Fixture", field: text})
    assert error is None and arguments[field] == value


@pytest.mark.parametrize(("tool", "field", "text"), [
    ("light__HassLightSet", "brightness", "40.5"),
    ("light__HassLightSet", "brightness", "bright"),
    ("light__HassLightSet", "brightness", "140"),
    ("climate__HassClimateSetTemperature", "temperature", "warm"),
])
def test_text_that_is_not_the_number_stays_refused(tool, field, text):
    from custom_components.phoenix_mcp.tool_input import scalar_arguments
    _, error = scalar_arguments(tool, {"name": "Fixture", field: text})
    assert error is not None and field in error


@pytest.mark.parametrize(("tool", "field"), [
    ("climate__HassClimateSetTemperature", "temperature"),
    ("light__HassLightSet", "brightness"),
])
@pytest.mark.parametrize("digits", [400, 5000])
def test_oversized_numeric_text_is_refused_by_name(tool, field, digits):
    """It must not become infinity, or reach Python's digit limit as an internal error."""
    from custom_components.phoenix_mcp.tool_input import scalar_arguments
    _, error = scalar_arguments(tool, {"name": "Fixture", field: "9" * digits})
    assert error is not None and field in error


@pytest.mark.parametrize("read_only", [True, False])
@pytest.mark.parametrize("digits", [400, 5000])
def test_oversized_integer_text_on_a_phoenix_tool_is_refused_by_name(digits, read_only):
    from custom_components.phoenix_mcp.tool_input import scalar_arguments
    _, error = scalar_arguments("get_history", {"limit": "9" * digits}, read_only=read_only)
    assert error is not None and "limit" in error


def test_numeric_text_is_read_on_reads_and_natives_but_refused_on_writes():
    from custom_components.phoenix_mcp.tool_input import scalar_arguments
    assert scalar_arguments("get_history", {"limit": "10"}, read_only=True) == ({"limit": 10}, None)
    _, error = scalar_arguments("compile_esphome_firmware", {"file": "a.yaml", "force_local": "true"}, read_only=False)
    assert error == "force_local must be true or false."


async def test_an_empty_string_selector_beside_a_name_stays_a_placeholder():
    resolver = MagicMock(return_value=[])
    with patch(f"{NATIVE}.resolve_intent_entities", resolver):
        _, outcome, _ = await _call_tool(
            "intent__HassTurnOn", {"name": "Fixture", "domain": ""}, _access_key(), MagicMock(), MagicMock())
    assert resolver.call_args.kwargs["name"] == "Fixture"
    assert resolver.call_args.kwargs["domains"] == ""
