"""The device a request speaks for settles duplicate names and names the area, only when readable.

Core's MCP server reads a Home-Assistant-Device-Id header and an io.home-assistant/device_id
metadata key into LLMContext.device_id; its intent tools then prefer that device's area for a
duplicate name and its prompt says which area generic commands target. Phoenix takes the same
hint but scopes it first: an unknown, hidden or malformed device must read exactly as no
device, and a readable one can only choose among targets the key could already write.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import homeassistant
import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord,
    AccessKeyStore,
    GlobalSettings,
    PermissionNode,
    PermissionTree,
)
from custom_components.phoenix_mcp.approval_targets import TARGETS_CHANGED, bind_targets
from custom_components.phoenix_mcp.const import (
    DOMAIN,
    INTENT_PREFERENCE_KEY,
    MCP_DEVICE_ID_HEADER,
    MCP_DEVICE_ID_META,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.device_hint import (
    DeviceArea,
    area_prompt_line,
    device_area,
    message_device_id,
    shaped_device_id,
    speaking_for,
    stored_intent_preference,
)
from custom_components.phoenix_mcp.policy_engine import resolve_intent_entities
from custom_components.phoenix_mcp.request_authority import intent_preferences, requested_device
from custom_components.phoenix_mcp.tool_dispatch import _build_instructions, _call_tool, async_execute_approved_tool


@pytest.fixture
def house(hass):
    """Two lights named Lamp in two areas, a readable speaker in one and a hidden device."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    ground = fr.async_get(hass).async_create("Ground")
    kitchen = ar.async_get(hass).async_create("Kitchen")
    ar.async_get(hass).async_update(kitchen.id, floor_id=ground.floor_id)
    bedroom = ar.async_get(hass).async_create("Bedroom")
    devices, entities = dr.async_get(hass), er.async_get(hass)

    def device(name: str, area_id: str) -> str:
        made = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", name)}, name=name)
        devices.async_update_device(made.id, area_id=area_id)
        return made.id

    lamps = {}
    for room in (kitchen, bedroom):
        light = entities.async_get_or_create("light", "test", room.id, suggested_object_id=f"{room.id}_lamp")
        entities.async_update_entity(light.entity_id, area_id=room.id, name="Lamp")
        hass.states.async_set(light.entity_id, "off", {"friendly_name": "Lamp"})
        lamps[room.id] = light.entity_id
    speaker, hidden = device("Speaker", kitchen.id), device("Hidden", bedroom.id)
    for name, device_id in (("speaker", speaker), ("hidden", hidden)):
        made = entities.async_get_or_create(
            "media_player", "test", name, suggested_object_id=name, config_entry=entry, device_id=device_id)
        hass.states.async_set(made.entity_id, "idle")
    key = AccessKeyRecord(
        id="k", name="K", access_key_hash="x", created_at=utcnow(), created_by="a",
        permissions=PermissionTree(entities={
            **{entity_id: PermissionNode(state="GREEN") for entity_id in lamps.values()},
            "media_player.speaker": PermissionNode(state="YELLOW"),
        }),
    )
    return {"key": key, "lamps": lamps, "speaker": speaker, "hidden": hidden,
            "kitchen": kitchen.id, "ground": ground.floor_id}


def _data(hass) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_pending_approvals.return_value = []
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.get_entity_hints.return_value = {}
    data = PhoenixData(store=store, audit=MagicMock(), rate_limiter=MagicMock(), mesa=None)
    hass.data[DOMAIN] = data
    return data


def test_the_hint_names_match_core_mcp_server():
    # Read from source: the server module imports MCP packages the test stack does not install.
    source = (Path(homeassistant.__file__).parent / "components" / "mcp_server" / "server.py").read_text()
    if "META_DEVICE_ID" not in source:
        pytest.skip("this Core's MCP server reads no device ID")
    assert f'META_DEVICE_ID = "{MCP_DEVICE_ID_META}"' in source
    assert MCP_DEVICE_ID_HEADER == "Home-Assistant-Device-Id"


@pytest.mark.parametrize("value", [None, "", "a" * 65, "bad id", "id\n", 7, ["abc"], {"id": "abc"}])
def test_a_malformed_device_id_is_no_device(value):
    assert shaped_device_id(value) is None


def test_request_metadata_overrides_the_header_even_with_null():
    token = requested_device.set("fromheader")
    try:
        assert message_device_id({"name": "x"}) == "fromheader"
        assert message_device_id(None) == "fromheader"
        assert message_device_id({"_meta": {MCP_DEVICE_ID_META: "frommeta"}}) == "frommeta"
        assert message_device_id({"_meta": {MCP_DEVICE_ID_META: None}}) is None
        assert message_device_id({"_meta": {MCP_DEVICE_ID_META: 12}}) is None
        assert message_device_id({"_meta": {"other": 1}}) == "fromheader"
    finally:
        requested_device.reset(token)


def test_a_readable_device_gives_its_area_and_floor(hass, house):
    area = device_area(hass, house["key"], house["speaker"])
    assert area == DeviceArea(house["kitchen"], "Kitchen", house["ground"], "Ground")
    assert area_prompt_line(area) == (
        "You are in area Kitchen (floor Ground) and all generic commands like "
        "'turn on the lights' should target this area.")


@pytest.mark.parametrize("which", ["hidden", "unknown", "malformed"])
def test_a_hidden_unknown_or_malformed_device_reads_as_none(hass, house, which):
    device_id = {"hidden": house["hidden"], "unknown": "0" * 32, "malformed": "not a device"}[which]
    assert device_area(hass, house["key"], device_id) is None
    assert area_prompt_line(device_area(hass, house["key"], device_id)) is None


def test_the_area_settles_a_duplicate_name_and_nothing_else(hass, house):
    key, lamps = house["key"], house["lamps"]
    assert resolve_intent_entities(hass, key, name="Lamp") == []
    token = intent_preferences.set((house["kitchen"], house["ground"]))
    try:
        assert resolve_intent_entities(hass, key, name="Lamp") == [lamps[house["kitchen"]]]
        # An explicit area still wins, and an area match is not narrowed.
        assert resolve_intent_entities(hass, key, name="Lamp", area="Bedroom") == [lamps["bedroom"]]
        assert sorted(resolve_intent_entities(hass, key, domains=["light"])) == sorted(lamps.values())
    finally:
        intent_preferences.reset(token)


@pytest.mark.parametrize(("device", "expected"), [("speaker", "kitchen"), ("hidden", None), ("none", None)])
async def test_a_native_call_uses_only_a_readable_device(hass, house, device, expected):
    calls = async_mock_service(hass, "homeassistant", "turn_on")
    data = _data(hass)
    token = requested_device.set(house.get(device))
    try:
        response, outcome, _ = await _call_tool("intent__HassTurnOn", {"name": "Lamp"}, house["key"], hass, data)
    finally:
        requested_device.reset(token)
    if expected is None:
        assert outcome == "denied"
        assert calls == []
    else:
        assert outcome == "allowed", response
        assert [call.data["entity_id"] for call in calls] == [[house["lamps"][house[expected]]]]


async def test_a_client_cannot_supply_the_server_owned_preference(hass, house):
    calls = async_mock_service(hass, "homeassistant", "turn_on")
    response, outcome, _ = await _call_tool(
        "intent__HassTurnOn",
        {"name": "Lamp", INTENT_PREFERENCE_KEY: {"area_id": "bedroom", "floor_id": None}},
        house["key"], hass, _data(hass))
    assert outcome == "invalid_request"
    assert "server-owned" in response["content"][0]["text"]
    assert calls == []


async def test_an_approved_call_reruns_with_its_bound_preference(hass, house):
    calls = async_mock_service(hass, "homeassistant", "turn_on")
    data = _data(hass)
    kitchen_lamp = house["lamps"][house["kitchen"]]
    preference = {"area_id": house["kitchen"], "floor_id": house["ground"]}
    args = bind_targets({"name": "Lamp", INTENT_PREFERENCE_KEY: preference}, [kitchen_lamp], hass)
    assert stored_intent_preference(args) == (house["kitchen"], house["ground"])
    response, outcome, _ = await async_execute_approved_tool("HassTurnOn", args, house["key"], hass, data)
    assert outcome == "allowed", response
    assert [call.data["entity_id"] for call in calls] == [[kitchen_lamp]]
    # Without the preference the same reviewed name no longer resolves to the reviewed lamp.
    unbound = {key: value for key, value in args.items() if key != INTENT_PREFERENCE_KEY}
    response, outcome, _ = await async_execute_approved_tool("HassTurnOn", unbound, house["key"], hass, data)
    assert outcome == "denied"
    assert TARGETS_CHANGED in response["content"][0]["text"]
    assert len(calls) == 1


@pytest.mark.parametrize("bound", [None, "kitchen", {"area_id": 3}, {"area_id": "", "floor_id": None},
                                   {"area_id": "kitchen", "floor_id": 4}])
def test_a_wrong_shaped_bound_preference_is_none(bound):
    assert stored_intent_preference({INTENT_PREFERENCE_KEY: bound}) is None


@pytest.mark.parametrize(("device", "shown"), [("speaker", True), ("hidden", False), ("none", False)])
def test_the_instructions_name_the_area_only_for_a_readable_device(hass, house, device, shown):
    data = _data(hass)
    with speaking_for(house.get(device)):
        text = _build_instructions(house["key"], data, "http://ha", hass)
    assert ("You are in area Kitchen (floor Ground)" in text) is shown
    assert "Bedroom" not in text
    assert requested_device.get() is None
