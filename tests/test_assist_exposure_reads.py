"""Single-entity reads honor the pass-through Assist-exposure filter.

A pass-through access key with use_assist_exposure reads only entities exposed to
Assist. Every tool that names one entity must refuse an unexposed one with the
reply it gives for an entity that does not exist, so no read is an existence
oracle. Each tool is checked three ways: an exposed entity is read, the same
unexposed entity is read once the filter is off (so the refusal is the filter and
not a broken fixture), and the filtered refusal is wire-identical to a ghost's.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.components.camera import Camera
from homeassistant.components.image import ImageEntity
from homeassistant.components.homeassistant.exposed_entities import (
    DATA_EXPOSED_ENTITIES,
    async_expose_entity,
)
from homeassistant.core import State
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.tools import logs as logs_tools
from custom_components.phoenix_mcp.tools import system as system_tools
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.policy_engine import Permission, resolve_read
from tests.runtime_fixtures import EXPOSURE_HIDDEN as HIDDEN, EXPOSURE_SHOWN as SHOWN, expose_to_assist as _expose, exposure_body as _body, exposure_data as _data, exposure_key as _key

GHOST = "light.ghost"


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


async def _add_entities(hass, domain: str, entities: list) -> None:
    """Set up a real entity component and add the given entities to it."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, domain, {})
    # Each entity component keeps itself under its domain (its DATA_COMPONENT key).
    await hass.data[domain].async_add_entities(entities)


async def _assert_gated(hass, tool, args_for, data, *, shown=SHOWN, hidden=HIDDEN, ghost=GHOST) -> None:
    """Exposed is read, unfiltered hidden is read, filtered hidden replies exactly as a ghost."""
    allowed = await _call_tool(tool, args_for(shown), _key(), hass, data)
    assert allowed[1] == "allowed", allowed
    unfiltered = await _call_tool(tool, args_for(hidden), _key(filtered=False), hass, data)
    assert unfiltered[1] == "allowed", unfiltered
    refused = await _call_tool(tool, args_for(hidden), _key(), hass, data)
    absent = await _call_tool(tool, args_for(ghost), _key(), hass, data)
    assert refused[0].get("isError") is True, refused
    # Identical apart from echoing the caller's own id back.
    assert json.dumps(refused[0]).replace(hidden, "<id>") == json.dumps(absent[0]).replace(ghost, "<id>")


async def test_resolve_read_canonicalizes_and_never_records_a_ghost(home):
    exposed = home.data[DATA_EXPOSED_ENTITIES]
    # With new entities exposed by default, an uncanonical spelling of a hidden
    # light would read as a new, default-exposed light if it reached HA as typed.
    exposed.async_set_expose_new_entities("conversation", True)
    entry = er.async_get(home).async_get_or_create("light", "test", "hall", suggested_object_id="hall")
    home.states.async_set(entry.entity_id, "on")
    async_expose_entity(home, "conversation", entry.entity_id, False)
    key = _key()
    assert resolve_read(entry.entity_id.upper(), key, home) == Permission.NO_ACCESS
    assert resolve_read(HIDDEN.upper(), key, home) == Permission.NO_ACCESS
    assert resolve_read(SHOWN.upper(), key, home) == Permission.WRITE
    assert resolve_read(GHOST, key, home) == Permission.NOT_FOUND
    assert not {GHOST, HIDDEN.upper(), entry.entity_id.upper()} & set(exposed.entities)


async def test_get_history(recorder_mock, home):
    from pytest_homeassistant.components.recorder.common import async_wait_recording_done

    for entity_id in (SHOWN, HIDDEN):
        home.states.async_set(entity_id, "off")
    await async_wait_recording_done(home)
    await _assert_gated(home, "get_history", lambda eid: {"entity_id": eid}, _data())


async def test_get_statistics(recorder_mock, home):
    await _assert_gated(home, "get_statistics", lambda eid: {"entity_id": eid}, _data())


class _Calendar(CalendarEntity):
    """A read-only calendar holding one event."""

    def __init__(self, entity_id: str) -> None:
        self.entity_id = entity_id
        start = dt_util.now()
        self.events = [CalendarEvent(start=start, end=start + timedelta(hours=1), summary="Dentist", uid="u1")]

    @property
    def event(self):
        return self.events[0]

    async def async_get_events(self, hass, start_date, end_date):
        return self.events


@pytest.fixture
async def calendars(home):
    shown, hidden = "calendar.family", "calendar.private"
    await _add_entities(home, "calendar", [_Calendar(eid) for eid in (shown, hidden)])
    _expose(home, shown, hidden)
    yield shown, hidden
    # Removing the entities cancels the timer each calendar keeps for its event's end.
    for eid in (shown, hidden):
        await home.data["calendar"].async_remove_entity(eid)


async def test_get_calendar_events(home, calendars):
    shown, hidden = calendars
    await _assert_gated(home, "get_calendar_events", lambda eid: {"entity_id": eid}, _data(),
                        shown=shown, hidden=hidden, ghost="calendar.ghost")


async def test_get_calendar_write(home, calendars):
    shown, hidden = calendars
    await _assert_gated(home, "get_calendar_write", lambda eid: {"entity_id": eid}, _data(),
                        shown=shown, hidden=hidden, ghost="calendar.ghost")


class _Camera(Camera):
    """A camera whose snapshot is a fixed JPEG."""

    def __init__(self, entity_id: str) -> None:
        super().__init__()
        self.entity_id = entity_id

    async def async_camera_image(self, width=None, height=None) -> bytes:
        return b"\xff\xd8jpeg"


class _Image(ImageEntity):
    """An image entity whose picture is a fixed PNG."""

    _attr_content_type = "image/png"

    def __init__(self, hass, entity_id: str) -> None:
        super().__init__(hass)
        self.entity_id = entity_id
        self._attr_image_last_updated = utcnow()

    async def async_image(self) -> bytes:
        return b"\x89PNG\r\n\x1a\npng"


async def test_get_entity_image(home):
    await _add_entities(home, "camera", [_Camera(eid) for eid in ("camera.front", "camera.side")])
    _expose(home, "camera.front", "camera.side")
    await _assert_gated(home, "get_entity_image", lambda eid: {"entity_id": eid}, _data(),
                        shown="camera.front", hidden="camera.side", ghost="camera.ghost")


async def test_get_entity_image_on_an_image_entity(home):
    await _add_entities(home, "image", [_Image(home, eid) for eid in ("image.vacuum_map", "image.doorbell")])
    _expose(home, "image.vacuum_map", "image.doorbell")
    await _assert_gated(home, "get_entity_image", lambda eid: {"entity_id": eid}, _data(),
                        shown="image.vacuum_map", hidden="image.doorbell", ghost="image.ghost")


async def test_find_available_actions(home):
    await _assert_gated(home, "find_available_actions", lambda eid: {"entity_id": eid}, _data())


async def test_describe_entity(home):
    await _assert_gated(home, "describe_entity", lambda eid: {"entity_id": eid}, _data())


async def test_describe_entity_registry_only_entity(home):
    registry = er.async_get(home)
    shown = registry.async_get_or_create("light", "test", "attic", suggested_object_id="attic").entity_id
    hidden = registry.async_get_or_create("light", "test", "cellar", suggested_object_id="cellar").entity_id
    _expose(home, shown, hidden)
    await _assert_gated(home, "describe_entity", lambda eid: {"entity_id": eid}, _data(),
                        shown=shown, hidden=hidden)


async def test_whatif(home):
    await _assert_gated(home, "whatif", lambda eid: {"entity_id": eid, "hypothetical_state": "off"}, _data())


async def test_compare_entities_either_side(home):
    home.states.async_set("light.hall", "on", {"brightness": 20})
    async_expose_entity(home, "conversation", "light.hall", True)
    await _assert_gated(home, "compare_entities", lambda eid: {"entity_id": eid, "compare_to": "light.hall"}, _data())
    await _assert_gated(home, "compare_entities", lambda eid: {"entity_id": "light.hall", "compare_to": eid}, _data())


async def test_compare_states_drops_an_unexposed_entity_like_a_missing_one(home):
    seen: list[list[str]] = []

    async def at(_hass, _when, entity_ids):
        seen.append(list(entity_ids))
        return {eid: [State(eid, "on")] for eid in entity_ids}

    args = {"entity_ids": [SHOWN, HIDDEN, GHOST], "t1": (utcnow() - timedelta(hours=1)).isoformat()}
    with patch("custom_components.phoenix_mcp.tools.discovery._history_states_at", side_effect=at):
        filtered = await _call_tool("compare_states", args, _key(), home, _data())
        unfiltered = await _call_tool("compare_states", args, _key(filtered=False), home, _data())
    assert [row["entity_id"] for row in _body(filtered)["comparisons"]] == [SHOWN]
    assert [row["entity_id"] for row in _body(unfiltered)["comparisons"]] == [SHOWN, HIDDEN]
    assert seen[:2] == [[SHOWN], [SHOWN]]
    # Named, not silently dropped: hidden and missing alike, as on get_state's list.
    assert _body(filtered)["not_found"] == [HIDDEN, GHOST]
    assert _body(unfiltered)["not_found"] == [GHOST]


async def test_watch_entity(home):
    await _assert_gated(home, "watch_entity", lambda eid: {"entity_id": eid, "until_state": "on", "timeout": 1}, _data())


async def test_watch_entity_refuses_before_subscribing(home):
    """A ghost refuses at once, so waiting out the timeout on a hidden entity would time an oracle."""
    real_track = system_tools.async_track_state_change_event
    with patch.object(system_tools, "async_track_state_change_event", wraps=real_track) as track:
        result, outcome, _ = await asyncio.wait_for(_call_tool(
            "watch_entity", {"entity_id": HIDDEN, "until_state": "off", "timeout": 5}, _key(), home, _data()), timeout=2)
    assert outcome == "not_found"
    assert result["content"][0]["text"] == "Entity not found."
    track.assert_not_called()


async def test_watch_entity_rechecks_exposure_after_the_wait(home):
    ready = asyncio.Event()
    real_track = system_tools.async_track_state_change_event

    def tracked(hass, entity_ids, action):
        unsub = real_track(hass, entity_ids, action)
        ready.set()
        return unsub

    with patch.object(system_tools, "async_track_state_change_event", side_effect=tracked):
        task = asyncio.create_task(_call_tool(
            "watch_entity", {"entity_id": SHOWN, "until_state": "off", "timeout": 5}, _key(), home, _data()))
        await asyncio.wait_for(ready.wait(), timeout=2)
        async_expose_entity(home, "conversation", SHOWN, False)
        home.states.async_set(SHOWN, "off")
        result, outcome, _ = await task
    assert outcome == "not_found"
    assert result["content"][0]["text"] == "Entity not found."


async def test_get_relationships_entity_selector(home, related):
    _, _, shown, hidden = related
    await _assert_gated(home, "get_relationships", lambda eid: {"scope": {"kind": "entity", "id": eid}}, _data(),
                        shown=shown, hidden=hidden)


async def test_get_relationships_area_scope_and_forward_references(home, related):
    area, automation, shown, hidden = related
    by_area = {"scope": {"kind": "area", "id": area.id}}
    assert _body(await _call_tool("get_relationships", by_area, _key(), home, _data()))["scope"]["entity_ids"] == [shown]
    assert _body(await _call_tool("get_relationships", by_area, _key(filtered=False), home, _data()))["scope"]["entity_ids"] == [shown, hidden]
    by_entity = {"scope": {"kind": "entity", "id": automation}}
    assert _body(await _call_tool("get_relationships", by_entity, _key(), home, _data()))["references"] == [shown]
    assert _body(await _call_tool("get_relationships", by_entity, _key(filtered=False), home, _data()))["references"] == [shown, hidden]


async def test_get_logbook_requested_entity_and_home_wide_rows(home):
    rows = [{"entity_id": eid, "when": float(i), "state": "on", "message": "turned on"}
            for i, eid in enumerate((SHOWN, HIDDEN))]
    with patch.object(logs_tools, "async_ws_command", new=AsyncMock(return_value=rows)):
        await _assert_gated(
            home, "get_logbook", lambda eid: {"target": {"kind": "resources", "entity_ids": [eid]}}, _data())
        filtered = await _call_tool("get_logbook", {}, _key(), home, _data())
        unfiltered = await _call_tool("get_logbook", {}, _key(filtered=False), home, _data())
    assert [row["entity_id"] for row in _body(filtered)["entries"]] == [SHOWN]
    assert [row["entity_id"] for row in _body(unfiltered)["entries"]] == [SHOWN, HIDDEN]


_SCRIPT = {"sequence": [{"action": "light.turn_on", "target": {"entity_id": [SHOWN, HIDDEN, GHOST]}}]}


async def test_validate_automation_or_script_reports_unexposed_like_a_typo(home):
    async def refs(key):
        result = await _call_tool("validate_automation_or_script", {"type": "script", "config": _SCRIPT}, key, home, _data())
        return {row["entity_id"]: (row["exists"], row["accessible"]) for row in _body(result)["referenced_entities"]}

    filtered, unfiltered = await refs(_key()), await refs(_key(filtered=False))
    assert filtered == {SHOWN: (True, True), HIDDEN: (False, False), GHOST: (False, False)}
    assert unfiltered[HIDDEN] == (True, True)


async def test_saved_config_warnings_name_an_unexposed_reference(home):
    from custom_components.phoenix_mcp.tools.discovery import reference_warnings

    [filtered] = reference_warnings(home, _key(), "script", _SCRIPT)
    [unfiltered] = reference_warnings(home, _key(filtered=False), "script", _SCRIPT)
    assert filtered.endswith(f": {GHOST}, {HIDDEN}.") and SHOWN not in filtered
    assert unfiltered.endswith(f": {GHOST}.")


def _selector_home(hass) -> tuple[dict[str, str], dict[str, str]]:
    """A floor, area, label and device reaching an exposed lamp, an unexposed safe and a Phoenix sensor."""
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import floor_registry as fr
    from homeassistant.helpers import label_registry as lr
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.phoenix_mcp.const import DOMAIN

    floor = fr.async_get(hass).async_create("Basement")
    area = ar.async_get(hass).async_create("Den", floor_id=floor.floor_id)
    label = lr.async_get(hass).async_create("Night")
    source = MockConfigEntry(domain="demo", entry_id="den_source")
    source.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=source.entry_id, identifiers={("demo", "den")})
    dr.async_get(hass).async_update_device(device.id, area_id=area.id, labels={label.label_id})
    phoenix = MockConfigEntry(domain=DOMAIN, entry_id="den_phoenix")
    phoenix.add_to_hass(hass)
    registry = er.async_get(hass)
    ids = {}
    for role, domain, platform, entry in (
        ("lamp", "light", "demo", source), ("safe", "lock", "demo", source), ("internal", "sensor", DOMAIN, phoenix),
    ):
        created = registry.async_get_or_create(
            domain, platform, f"den_{role}", config_entry=entry, device_id=device.id, suggested_object_id=f"den_{role}")
        registry.async_update_entity(created.entity_id, labels={label.label_id})
        hass.states.async_set(created.entity_id, "on")
        ids[role] = created.entity_id
    _expose(hass, ids["lamp"], ids["safe"])
    selectors = {"area_id": area.id, "device_id": device.id, "floor_id": floor.floor_id, "label_id": label.label_id}
    return ids, selectors


def _automation_through(selector: str, value: str) -> dict:
    return {
        "alias": "Probe",
        "triggers": [{"trigger": "state", "entity_id": SHOWN}],
        "actions": [{"action": "light.turn_off", "target": {selector: value}}],
    }


@pytest.mark.parametrize("selector", ["area_id", "device_id", "floor_id", "label_id"])
async def test_validate_expands_an_indirect_target_only_to_readable_entities(home, selector):
    """A device, area, floor or label target never names an entity the key cannot read.

    The unfiltered key sees the unexposed safe through the same selector, so the filter is what
    hides it; the Phoenix sensor stays out for both.
    """
    ids, selectors = _selector_home(home)
    config = _automation_through(selector, selectors[selector])

    async def refs(key):
        result = await _call_tool(
            "validate_automation_or_script", {"type": "automation", "config": config}, key, home, _data())
        assert result[1] == "allowed", result
        return {row["entity_id"] for row in _body(result)["referenced_entities"]}

    filtered, unfiltered = await refs(_key()), await refs(_key(filtered=False))
    assert filtered == {SHOWN, ids["lamp"]}
    assert unfiltered == {SHOWN, ids["lamp"], ids["safe"]}


async def test_validate_expands_an_indirect_target_without_red_entities(home):
    """A scoped key's RED entity behind an area target stays out of the referenced entities."""
    from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
    from custom_components.phoenix_mcp.const import PERSONA_READ_ONLY
    from custom_components.phoenix_mcp.personas import PERSONA_DEFINITIONS

    ids, selectors = _selector_home(home)
    scoped = AccessKeyRecord(
        id="scoped", name="scoped", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(entities={
            SHOWN: PermissionNode(state="GREEN"), ids["lamp"]: PermissionNode(state="GREEN"),
            ids["safe"]: PermissionNode(state="RED"),
        }),
        **PERSONA_DEFINITIONS[PERSONA_READ_ONLY],
    )
    result = await _call_tool(
        "validate_automation_or_script",
        {"type": "automation", "config": _automation_through("area_id", selectors["area_id"])}, scoped, home, _data())
    assert {row["entity_id"] for row in _body(result)["referenced_entities"]} == {SHOWN, ids["lamp"]}


async def test_saved_config_warnings_never_name_an_entity_reached_only_by_a_selector(home):
    """The saved-config warning names only references the config spelled out itself."""
    from custom_components.phoenix_mcp.tools.discovery import async_config_warnings

    ids, selectors = _selector_home(home)
    through_area = _automation_through("area_id", selectors["area_id"])
    assert not " ".join(await async_config_warnings(home, _key(), "automation", through_area)).count(ids["safe"])
    named = {**through_area, "actions": [{"action": "light.turn_off", "target": {"entity_id": ids["safe"]}}]}
    assert ids["safe"] in " ".join(await async_config_warnings(home, _key(), "automation", named))


@pytest.mark.parametrize("tool", ["mesa_get_profile", "mesa_explain_profile"])
async def test_mesa_entity_tools(home, tool):
    from custom_components.phoenix_mcp.mesa import async_setup_mesa
    from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
    from custom_components.phoenix_mcp.mesa_tools import _not_found_envelope

    runtime = await async_setup_mesa(home, "advisory")
    for entity_id in (SHOWN, HIDDEN):
        runtime.store.set(entity_id, SemanticProfile.from_dict(
            entity_id, {"semantic_profile": {"semantic_tags": ["lighting.ambient"]}},
            default_origin=MetadataOrigin.USER))
    data = _data(mesa=runtime)
    # mesa-core resolves in a worker thread; an exposed entity's profile must still be found.
    shown = await _call_tool(tool, {"entity_id": SHOWN}, _key(), home, data)
    assert shown[1] == "allowed" and _body(shown)["entity_id"] == SHOWN and "error" not in _body(shown)
    unfiltered = await _call_tool(tool, {"entity_id": HIDDEN}, _key(filtered=False), home, data)
    assert unfiltered[1] == "allowed" and "error" not in _body(unfiltered)
    refused = await _call_tool(tool, {"entity_id": HIDDEN}, _key(), home, data)
    assert refused[1] == "not_found"
    assert _body(refused) == _not_found_envelope(HIDDEN)


async def test_mesa_query_lists_the_exposed_profiles(home):
    from custom_components.phoenix_mcp.mesa import async_setup_mesa
    from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile

    runtime = await async_setup_mesa(home, "advisory")
    for entity_id in (SHOWN, HIDDEN):
        runtime.store.set(entity_id, SemanticProfile.from_dict(
            entity_id, {"semantic_profile": {"semantic_tags": ["lighting.ambient"]}},
            default_origin=MetadataOrigin.USER))
    data = _data(mesa=runtime)
    listed = {}
    for filtered in (True, False):
        result = await _call_tool("mesa_query_profiles", {}, _key(filtered=filtered), home, data)
        assert result[1] == "allowed", result
        listed[filtered] = {row["entity_id"] for row in _body(result)["results"]}
    assert listed[True] == {SHOWN} and listed[False] >= {SHOWN, HIDDEN}
