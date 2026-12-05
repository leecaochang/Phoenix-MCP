"""Permission, narrowing, redaction, and truncation contracts for get_logbook."""

from __future__ import annotations

import inspect
import json
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.logbook.websocket_api import ws_get_events

from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
from custom_components.phoenix_mcp.policy_engine import Permission
from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

_CONTEXT_ID = "01ARZ3NDEKTSV4RRFFQ69G5FAV"
_RUNTIME: dict = {}


@pytest.fixture(autouse=True)
def _real_hass(hass):
    """Each test runs get_logbook against the test's real Home Assistant."""
    _RUNTIME["hass"] = hass
    yield
    _RUNTIME.clear()


async def _call(args: dict, *, access_key=None, hass=None, data=None):
    if access_key is None:
        access_key, _ = _make_access_key(cap_log_read="allow")
    if data is None:
        data = _make_data(access_key)
    if hass is None:
        hass = await prepare_mcp_hass(_RUNTIME["hass"], data)
    args = dict(args)
    if "context_id" in args and not {"entity_ids", "device_ids"} & set(args):
        args["target"] = {"kind": "context", "id": args.pop("context_id")}
    elif {"entity_ids", "device_ids"} & set(args):
        target = {"kind": "resources"}
        for key in ("entity_ids", "device_ids"):
            if key in args:
                target[key] = args.pop(key)
        args["target"] = target
    response, _method, _resource, outcome = await _dispatch_mcp(
        "tools/call",
        3,
        {"name": "get_logbook", "arguments": args},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    text = response["result"]["content"][0]["text"]
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = text
    return body, response["result"], outcome


def test_installed_logbook_command_keeps_the_filters_phoenix_relies_on():
    """Pin the private HA command shape instead of hand-writing an assumed schema."""
    schema = ws_get_events._ws_schema.schema
    keys = {
        key.schema if hasattr(key, "schema") else key
        for key in schema
    }
    assert {"entity_ids", "device_ids", "context_id"} <= keys
    source = inspect.getsource(ws_get_events.__wrapped__)
    assert "EventProcessor(" in source
    assert "timestamp=True" in source
    assert 'msg.get("entity_ids")' in source
    assert 'msg.get("device_ids")' in source
    assert 'msg.get("context_id")' in source


@pytest.mark.asyncio
async def test_capability_denial_runs_before_hostile_argument_validation():
    access_key, _ = _make_access_key(cap_log_read="deny")
    body, result, outcome = await _call(
        {
            "target": {
                "kind": "resources",
                "entity_ids": ["marker.secret"],
                "device_ids": ["marker-device"],
            },
        },
        access_key=access_key,
    )
    assert outcome == "denied"
    assert result["isError"] is True
    assert body.startswith("Forbidden")
    assert "marker" not in body


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"entity_ids": "light.one"}, "target.entity_ids must be array"),
        ({"entity_ids": ["light.one", 7]}, "target.entity_ids[1] must be string"),
        ({"device_ids": [""]}, "device_ids must be an array"),
        ({"context_id": ["bad"]}, "target.id must be string"),
        ({"context_id": "not-a-ulid"}, "Invalid context_id"),
        ({"search": ["not", "text"]}, "search must be a string"),
        ({"search": "x" * 513}, "search must be at most"),
        ({"limit": True}, "limit must be an integer"),
        ({"limit": 0}, "limit must be at least 1"),
    ],
)
async def test_malformed_filters_never_dispatch_to_home_assistant(args, message):
    with patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(),
    ) as command:
        body, result, outcome = await _call(args)
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert message in body
    command.assert_not_awaited()


@pytest.mark.asyncio
async def test_resource_lists_are_deduplicated_and_capped_at_100_unique_values():
    entries = [{"entity_id": "light.one", "when": 1.0, "state": "on"}]
    command = AsyncMock(return_value=entries)
    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        return_value=Permission.READ,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.filter_service_response",
        side_effect=lambda value, _access_key, _hass: value,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=command,
    ):
        body, _result, outcome = await _call(
            {"entity_ids": ["light.one", "light.one"]}
        )
    assert outcome == "allowed"
    assert body["filters"]["entity_ids"] == ["light.one"]
    assert command.await_args.args[2]["entity_ids"] == ["light.one"]

    too_many = [f"light.entity_{index}" for index in range(101)]
    body, result, outcome = await _call({"entity_ids": too_many})
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert "at most 100 unique" in body


@pytest.mark.asyncio
async def test_context_cannot_be_combined_with_entity_or_device_narrowing():
    for args in (
        {"context_id": _CONTEXT_ID, "entity_ids": ["light.one"]},
        {"context_id": _CONTEXT_ID, "device_ids": ["device-one"]},
    ):
        with patch(
            "custom_components.phoenix_mcp.tools.logs.async_ws_command",
            new=AsyncMock(),
        ) as command:
            body, _result, outcome = await _call(args)
        assert outcome == "invalid_request"
        assert "no longer accepts" in body
        command.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args",
    [
        {
            "start_time": "2026-01-02T00:00:00Z",
            "end_time": "2026-01-01T00:00:00Z",
        },
        {
            "start_time": "2026-01-01T00:00:00Z",
            "end_time": "2026-01-09T00:00:00Z",
        },
        {
            "start_time": "2026-01-01T00:00:00Z",
            "end_time": "2026-01-09T00:00:00Z",
            "search": "narrow text",
        },
        {
            "start_time": "2026-01-01T00:00:00Z",
            "end_time": "2026-02-02T00:00:00Z",
            "entity_ids": ["light.one"],
        },
    ],
)
async def test_invalid_or_oversized_ranges_are_rejected_before_ha(args):
    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        return_value=Permission.READ,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(),
    ) as command:
        body, result, outcome = await _call(args)
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert isinstance(body, str)
    command.assert_not_awaited()


@pytest.mark.asyncio
async def test_narrowed_31_day_window_and_combined_resource_payload_are_allowed():
    command = AsyncMock(return_value=[])
    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        return_value=Permission.READ,
    ) as entity_resolve, patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_device_registry_access",
        return_value=Permission.READ,
    ) as device_resolve, patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=command,
    ):
        body, _result, outcome = await _call(
            {
                "start_time": "2026-01-01T00:00:00Z",
                "end_time": "2026-02-01T00:00:00Z",
                "entity_ids": ["light.one"],
                "device_ids": ["device-one"],
            }
        )
    assert outcome == "allowed"
    assert body["total"] == 0
    assert command.await_args.args[2] == {
        "start_time": "2026-01-01T00:00:00+00:00",
        "end_time": "2026-02-01T00:00:00+00:00",
        "entity_ids": ["light.one"],
        "device_ids": ["device-one"],
    }
    entity_resolve.assert_called_once()
    device_resolve.assert_called_once()


@pytest.mark.asyncio
async def test_inaccessible_and_missing_requested_resources_are_wire_identical():
    responses = []
    for permission in (Permission.NOT_FOUND, Permission.NO_ACCESS, Permission.DENY):
        with patch(
            "custom_components.phoenix_mcp.tools.logs.resolve_read",
            return_value=permission,
        ), patch(
            "custom_components.phoenix_mcp.tools.logs.async_ws_command",
            new=AsyncMock(),
        ) as command:
            body, result, outcome = await _call(
                {"entity_ids": ["light.hidden"]}
            )
        responses.append((body, result["content"], result["isError"], outcome))
        command.assert_not_awaited()
    assert responses[0] == responses[1] == responses[2]
    assert responses[0][0] == 'Requested resource not found: "light.hidden".'
    assert responses[0][3] == "not_found"


@pytest.mark.asyncio
async def test_inaccessible_and_missing_requested_devices_are_identical():
    responses = []
    for permission in (Permission.NOT_FOUND, Permission.NO_ACCESS, Permission.DENY):
        with patch(
            "custom_components.phoenix_mcp.tools.logs.resolve_device_registry_access",
            return_value=permission,
        ), patch(
            "custom_components.phoenix_mcp.tools.logs.async_ws_command",
            new=AsyncMock(),
        ) as command:
            body, result, outcome = await _call(
                {"device_ids": ["device-hidden"]}
            )
        responses.append((body, result["content"], result["isError"], outcome))
        command.assert_not_awaited()
    assert responses[0] == responses[1] == responses[2]
    assert responses[0][0] == 'Requested resource not found: "device-hidden".'
    assert responses[0][3] == "not_found"


@pytest.mark.asyncio
async def test_an_inaccessible_resource_is_named_and_the_rest_is_read():
    def entity_permission(entity_id, _access_key, _hass):
        return Permission.READ if entity_id == "light.ok" else Permission.NO_ACCESS

    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        side_effect=entity_permission,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_device_registry_access",
        return_value=Permission.READ,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(return_value=[]),
    ) as command:
        body, _result, outcome = await _call(
            {
                "entity_ids": ["light.ok", "light.hidden"],
                "device_ids": ["device-ok"],
            }
        )
    # Hidden and missing are named alike; narrowing to the readable rest widens nothing.
    assert outcome == "allowed"
    assert body["not_found"] == ["light.hidden"]
    sent = command.await_args.args[2]
    assert sent["entity_ids"] == ["light.ok"] and sent["device_ids"] == ["device-ok"]


@pytest.mark.asyncio
async def test_entity_permission_takes_precedence_and_device_only_rows_use_device_access():
    entries = [
        {
            "entity_id": "light.ok",
            "device_id": "device-hidden",
            "message": "entity wins",
            "when": 1.0,
        },
        {
            "entity_id": "light.hidden",
            "device_id": "device-ok",
            "message": "device cannot override entity",
            "when": 2.0,
        },
        {"device_id": "device-ok", "message": "device only", "when": 3.0},
        {"device_id": "device-hidden", "message": "hidden device", "when": 4.0},
        {"name": "unscoped", "message": "no resource", "when": 5.0},
    ]

    def entity_permission(entity_id, _access_key, _hass):
        return Permission.READ if entity_id == "light.ok" else Permission.NO_ACCESS

    def device_permission(device_id, _access_key, _hass):
        return Permission.READ if device_id == "device-ok" else Permission.NO_ACCESS

    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        side_effect=entity_permission,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_device_registry_access",
        side_effect=device_permission,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.filter_service_response",
        side_effect=lambda value, _access_key, _hass: value,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(return_value=entries),
    ):
        body, _result, outcome = await _call({})
    assert outcome == "allowed"
    assert [entry["message"] for entry in body["entries"]] == [
        "entity wins",
        "device only",
    ]


@pytest.mark.asyncio
async def test_redaction_precedes_search_and_only_safe_fields_are_searchable():
    entries = [
        {
            "entity_id": "light.ok",
            "message": "raw secret",
            "context_message": "unsafe needle",
            "when": 1.0,
        }
    ]

    def redact(value, _access_key, _hass):
        value[0]["message"] = "<redacted>"
        return value

    async def run(search):
        with patch(
            "custom_components.phoenix_mcp.tools.logs.resolve_read",
            return_value=Permission.READ,
        ), patch(
            "custom_components.phoenix_mcp.tools.logs.filter_service_response",
            side_effect=redact,
        ), patch(
            "custom_components.phoenix_mcp.tools.logs.async_ws_command",
            new=AsyncMock(return_value=[dict(entries[0])]),
        ):
            return await _call({"search": search})

    raw, _result, _outcome = await run("raw secret")
    safe, _result, _outcome = await run("<redacted>")
    unsafe_field, _result, _outcome = await run("unsafe needle")
    assert raw["total"] == 0
    assert safe["total"] == 1
    assert unsafe_field["total"] == 0


@pytest.mark.asyncio
async def test_total_and_truncated_are_computed_before_most_recent_limit():
    entries = [
        {"entity_id": "light.ok", "message": "third", "when": 3.0},
        {"entity_id": "light.ok", "message": "first", "when": 1.0},
        {"entity_id": "light.ok", "message": "second", "when": 2.0},
    ]
    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        return_value=Permission.READ,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.filter_service_response",
        side_effect=lambda value, _access_key, _hass: value,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(return_value=entries),
    ):
        body, _result, outcome = await _call({"limit": 2})
    assert outcome == "allowed"
    assert body["count"] == 2
    assert body["total"] == 3
    assert body["truncated"] is True
    assert [entry["message"] for entry in body["entries"]] == ["second", "third"]


@pytest.mark.asyncio
async def test_context_filter_is_forwarded_and_echoed_without_resource_filters():
    command = AsyncMock(return_value=[])
    with patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=command,
    ):
        body, _result, outcome = await _call({"context_id": _CONTEXT_ID})
    assert outcome == "allowed"
    assert command.await_args.args[2]["context_id"] == _CONTEXT_ID
    assert "entity_ids" not in command.await_args.args[2]
    assert "device_ids" not in command.await_args.args[2]
    assert body["filters"]["context_id"] == _CONTEXT_ID
    assert body["filters"]["limit"] == 100


def test_published_resource_lists_describe_the_normalized_bound():
    from custom_components.phoenix_mcp.tool_defs import _SYSTEM_TOOL_DEFS

    definition = next(
        item for item in _SYSTEM_TOOL_DEFS if item["name"] == "get_logbook"
    )
    properties = definition["inputSchema"]["properties"]["target"]["properties"]
    for key in ("entity_ids", "device_ids"):
        assert "100 unique values" in properties[key]["description"]
        assert "duplicates normalized" in properties[key]["description"]
        assert "uniqueItems" not in properties[key]


@pytest.mark.asyncio
async def test_visible_entry_shape_drift_is_an_error_not_false_chronology():
    with patch(
        "custom_components.phoenix_mcp.tools.logs.resolve_read",
        return_value=Permission.READ,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.filter_service_response",
        side_effect=lambda value, _access_key, _hass: value,
    ), patch(
        "custom_components.phoenix_mcp.tools.logs.async_ws_command",
        new=AsyncMock(
            return_value=[{"entity_id": "light.ok", "when": "changed-shape"}]
        ),
    ):
        body, result, outcome = await _call({})
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert body == "Unexpected logbook entry shape from Home Assistant."


_HIDDEN_TRIGGER = "binary_sensor.bedroom_door"
# Rows as Home Assistant builds them: the automation's row says what triggered it, and a row
# that run caused copies the trigger into context_source.
_TRIGGERED_ROWS = [
    {"name": "Bedroom light on door open", "message": f"triggered by state of {_HIDDEN_TRIGGER}",
     "source": f"state of {_HIDDEN_TRIGGER}", "entity_id": "automation.bedroom_light", "when": 1.0},
    {"entity_id": "light.bedroom", "state": "on", "when": 1.1, "context_event_type": "automation_triggered",
     "context_domain": "automation", "context_name": "Bedroom light on door open",
     "context_entity_id": "automation.bedroom_light", "context_source": f"state of {_HIDDEN_TRIGGER}",
     "context_message": f"triggered by state of {_HIDDEN_TRIGGER}"},
    {"name": "Hall", "message": "triggered by state of light.hall", "entity_id": "automation.hall", "when": 1.2},
]


def _automation_and_light_only(entity_id, _key, _hass):
    if not isinstance(entity_id, str):
        return Permission.NOT_FOUND
    return Permission.READ if entity_id.split(".")[0] in ("automation", "light") else Permission.NO_ACCESS


async def _home_hass():
    """A real hass holding the home's entities, every one on."""
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(_RUNTIME["hass"], data)
    for entity_id in (_HIDDEN_TRIGGER, "automation.bedroom_light", "light.bedroom",
                      "light.hall", "automation.hall", "sensor.wan_host"):
        hass.states.async_set(entity_id, "on")
    return access_key, data, hass


@pytest.mark.asyncio
async def test_a_readable_row_names_no_hidden_trigger_in_its_text():
    access_key, data, hass = await _home_hass()
    with patch("custom_components.phoenix_mcp.policy_engine._resolve_access_key_access",
               side_effect=_automation_and_light_only), \
         patch("custom_components.phoenix_mcp.tools.logs.async_ws_command",
               new=AsyncMock(return_value=[dict(row) for row in _TRIGGERED_ROWS])):
        body, _result, outcome = await _call({}, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed"
    assert _HIDDEN_TRIGGER not in json.dumps(body)
    rows = {entry["entity_id"]: entry for entry in body["entries"]}
    assert rows["automation.bedroom_light"]["message"] == "triggered by state of <redacted-entity>"
    assert rows["light.bedroom"]["context_source"] == "state of <redacted-entity>"
    # A readable trigger stays named, and so does the row's own entity.
    assert rows["automation.hall"]["message"] == "triggered by state of light.hall"


@pytest.mark.asyncio
async def test_a_dotted_word_in_no_entity_domain_stays_in_a_logbook_row():
    access_key, data, hass = await _home_hass()
    rows = [
        {"entity_id": "light.hall", "state": "router.local", "when": 1.0},
        {"entity_id": "light.hall", "state": "6.3b2", "when": 1.1},
        {"entity_id": "light.hall", "name": "Backup", "message": "saved backup.tar to nas.lan, not binary_sensor.made_up",
         "when": 1.2},
    ]
    with patch("custom_components.phoenix_mcp.policy_engine._resolve_access_key_access",
               side_effect=_automation_and_light_only), \
         patch("custom_components.phoenix_mcp.tools.logs.async_ws_command", new=AsyncMock(return_value=rows)):
        body, _result, outcome = await _call({}, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed"
    shown = sorted(entry.get("state") or entry.get("message") for entry in body["entries"])
    # binary_sensor is an entity domain here, so a hidden or missing one is redacted alike.
    assert shown == ["6.3b2", "router.local", "saved backup.tar to nas.lan, not <redacted-entity>"]
