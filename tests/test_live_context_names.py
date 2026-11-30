"""GetLiveContext lists the names the Hass* tools match an entity by.

The native control tools match through Home Assistant's async_match_targets, which compares the
entity ID and the registry's resolved aliases, not the friendly_name state attribute. Listing the
friendly name alone gave an agent names that matched nothing, so the listing follows the resolved
aliases and keeps a hidden main parent's name out of them.
"""

from __future__ import annotations

from types import SimpleNamespace
import uuid

from homeassistant.const import MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import intent
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tools.native import _build_live_context


def _key(permissions: PermissionTree | None = None) -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=permissions or PermissionTree(domains={
                               "switch": PermissionNode(state="GREEN"), "light": PermissionNode(state="GREEN"),
                               "sensor": PermissionNode(state="GREEN")}))


def _names(text: str) -> dict[str, str]:
    """Each listed entity's names line, keyed by the state that follows it."""
    lines = text.splitlines()
    return {lines[i + 2].split(": ", 1)[1].strip('"'): line.split(": ", 1)[1].strip('"')
            for i, line in enumerate(lines) if line.startswith("- names: ")}


def _matches(hass: HomeAssistant, name: str) -> list[str]:
    result = intent.async_match_targets(hass, intent.MatchTargetsConstraints(name=name, assistant=None))
    return [state.entity_id for state in result.states] if result.is_match else []


@pytest.fixture
def named(hass: HomeAssistant) -> SimpleNamespace:
    """An entity whose friendly name lacks its device's name, an alias in place of the computed
    name, an added alias, every name removed, and an entity with no registry entry."""
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    sun = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "sun")}, name="Sun")
    alarm = entities.async_get_or_create("switch", "test", "alarm", config_entry=entry, device_id=sun.id,
                                         original_name="Home Alarm", has_entity_name=True)
    desk = entities.async_get_or_create("light", "test", "desk", config_entry=entry, original_name="Office Light")
    entities.async_update_entity(desk.entity_id, aliases=["Desk Lamp"])
    reading = entities.async_get_or_create("light", "test", "reading", config_entry=entry, original_name="Reading")
    entities.async_update_entity(reading.entity_id, aliases=[er.COMPUTED_NAME, "Book Light"])
    bare = entities.async_get_or_create("sensor", "test", "bare", config_entry=entry, original_name="Bare")
    entities.async_update_entity(bare.entity_id, aliases=[])
    # A rename before 2026.11 left the friendly name without the device's name.
    hass.states.async_set(alarm.entity_id, "alarm_state", {"friendly_name": "Home Alarm"})
    hass.states.async_set(desk.entity_id, "desk_state", {"friendly_name": "Office Light"})
    hass.states.async_set(reading.entity_id, "reading_state", {"friendly_name": "Reading"})
    hass.states.async_set(bare.entity_id, "bare_state", {"friendly_name": "Bare"})
    hass.states.async_set("sensor.loose", "loose_state", {"friendly_name": "Loose Probe"})
    return SimpleNamespace(alarm=alarm.entity_id, desk=desk.entity_id, reading=reading.entity_id, bare=bare.entity_id)


async def test_every_listed_name_matches_the_entity_it_names(hass, named):
    listed = _names(_build_live_context(_key(), hass))
    assert listed["alarm_state"] == er.async_get_full_entity_name(hass, er.async_get(hass).async_get(named.alarm))
    assert listed["alarm_state"] != "Home Alarm"
    assert listed["desk_state"] == "Desk Lamp"
    assert listed["reading_state"] == "Reading, Book Light"
    assert listed["bare_state"] == named.bare
    assert listed["loose_state"] == "Loose Probe"
    expected = {"alarm_state": named.alarm, "desk_state": named.desk, "reading_state": named.reading,
                "bare_state": named.bare, "loose_state": "sensor.loose"}
    for state, names in listed.items():
        for name in names.split(", "):
            assert _matches(hass, name) == [expected[state]], name


async def test_the_friendly_names_it_used_to_list_match_nothing(hass, named):
    """The old listing: proof the fixture reaches the gap the change closes."""
    assert _matches(hass, "Home Alarm") == []
    assert _matches(hass, "Office Light") == []
    assert _matches(hass, "Bare") == []


async def test_a_hidden_main_parent_stays_out_of_the_names(hass: HomeAssistant):
    devices, entities = dr.async_get(hass), er.async_get(hass)
    if not hasattr(devices, "async_get_or_create_child"):
        pytest.skip("Child devices arrived in Home Assistant 2026.9.")
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    parent = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "p")}, name="Vault Hub")
    child = devices.async_get_or_create_child(config_entry_id=entry.entry_id, identifiers={("test", "c")},
                                              name="Plug", parent_device_id=parent.id)
    relay = entities.async_get_or_create("switch", "test", "relay", config_entry=entry, device_id=child.id,
                                         suggested_object_id="plug_relay", original_name="Relay", has_entity_name=True)
    entities.async_update_entity(relay.entity_id, aliases=[er.COMPUTED_NAME, "Boiler"])
    hass.states.async_set(relay.entity_id, "relay_state", {"friendly_name": "Plug Relay"})
    if (MAJOR_VERSION, MINOR_VERSION) < (2026, 10):
        pytest.skip("Home Assistant composes a child device's entity name with its parent from 2026.10.")
    assert er.async_get_full_entity_name(hass, entities.async_get(relay.entity_id)).startswith("Vault Hub")

    hidden = _key(PermissionTree(entities={relay.entity_id: PermissionNode(state="GREEN")}))
    text = _build_live_context(hidden, hass)
    assert _names(text)["relay_state"] == "Plug Relay, Boiler" and "Vault Hub" not in text

    granted = _key(PermissionTree(devices={parent.id: PermissionNode(state="GREEN")}))
    assert _names(_build_live_context(granted, hass))["relay_state"].startswith("Vault Hub")
