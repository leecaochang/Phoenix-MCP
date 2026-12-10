"""A switch Home Assistant converted into another type follows the converted entity's guardrail.

Home Assistant keeps the switch beside the light, fan, lock, cover, siren or valve made from it, and
both drive one device, so a guardrail on the new type would otherwise leave the switch as a way around
it. Real Switch as X entries, registries and the real dispatcher.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.phoenix_mcp.admin.permissions import _build_entity_tree
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN, RULE_ALLOW, RULE_CONFIRM, RULE_HIDE, RULE_READ_ONLY
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.scan import prohibited_entities
from custom_components.phoenix_mcp.policy_engine import Permission, resolve
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.rules import EffectiveRule
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from tests.runtime_fixtures import make_mcp_access_key

SWITCH = "switch.plug"
TYPES = ("cover", "fan", "light", "lock", "siren", "valve")


@pytest.fixture
async def home(hass: HomeAssistant, access_key_store):
    """A plug's switch on a device, with a converter for it and a pass-through key."""
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    hass.data[DOMAIN] = data
    await async_setup_component(hass, "homeassistant", {})
    owner = MockConfigEntry(domain="demo")
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=owner.entry_id, identifiers={("demo", "plug")}, name="Plug")
    switch = er.async_get(hass).async_get_or_create(
        "switch", "demo", "plug", config_entry=owner, device_id=device.id, suggested_object_id="plug")
    hass.states.async_set(SWITCH, "off", {"friendly_name": "Plug"})
    key, _raw = make_mcp_access_key(pass_through=True)
    key.cap_physical_control = "allow"

    async def convert(target: str, *, reference: str | None = None) -> tuple[str, MockConfigEntry]:
        entry = MockConfigEntry(domain="switch_as_x", title="Plug", version=1, minor_version=3,
                                options={"entity_id": reference or switch.id, "invert": False, "target_domain": target})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        [made] = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
        return made.entity_id, entry

    async def turn_on() -> tuple[str, int]:
        calls = async_mock_service(hass, "switch", "turn_on")
        _result, outcome, _ = await _call_tool(
            "call_service", {"domain": "switch", "service": "turn_on", "entity_id": SWITCH}, key, hass, data)
        return outcome, len(calls)

    yield SimpleNamespace(data=data, rules=data.rules, key=key, device=device, convert=convert, turn_on=turn_on)


@pytest.mark.parametrize("target", TYPES)
@pytest.mark.parametrize(("mode", "access", "outcome", "ran"), [
    (RULE_HIDE, Permission.NO_ACCESS, "denied", 0),
    (RULE_READ_ONLY, Permission.READ, "denied", 0),
    (RULE_CONFIRM, Permission.WRITE, "pending_approval", 0),
    (RULE_ALLOW, Permission.WRITE, "allowed", 1),
])
async def test_the_switch_follows_the_type_it_was_converted_to(hass, home, target, mode, access, outcome, ran):
    await home.convert(target)
    await home.rules.async_set(hass, "domains", target, mode)
    assert resolve(SWITCH, home.key, hass) is access
    assert await home.turn_on() == (outcome, ran)


async def test_a_hidden_types_switch_leaves_searches_and_health(hass, home):
    await home.convert("fan")
    await home.rules.async_set(hass, "domains", "fan", RULE_HIDE)
    result, outcome, _ = await _call_tool("search_entities", {"query": "plug"}, home.key, hass, home.data)
    assert outcome == "allowed" and SWITCH not in result["content"][0]["text"]
    assert SWITCH in await prohibited_entities(hass, home.data, home.key)


@pytest.mark.parametrize("level", ["entities", "integrations"])
async def test_a_guardrail_on_the_converted_entity_itself_reaches_the_switch(hass, home, level):
    made, _entry = await home.convert("light")
    where = made if level == "entities" else "switch_as_x"
    await home.rules.async_set(hass, level, where, RULE_HIDE)
    assert home.rules.effective(hass, SWITCH) == EffectiveRule(RULE_HIDE, level, where)


async def test_only_a_stricter_rule_is_followed_and_the_switchs_own_rule_wins(hass, home):
    made, _entry = await home.convert("lock")
    await home.rules.async_set(hass, "domains", "lock", RULE_CONFIRM)
    await home.rules.async_set(hass, "domains", "switch", RULE_READ_ONLY)
    assert home.rules.effective(hass, SWITCH).key == "switch"
    await home.rules.async_set(hass, "domains", "switch", None)
    # An Allow on the switch is the administrator's own exception, and is not inherited.
    await home.rules.async_set(hass, "entities", SWITCH, RULE_ALLOW)
    assert await home.turn_on() == ("allowed", 1)
    assert home.rules.effective(hass, SWITCH, inherited=True) == EffectiveRule(RULE_CONFIRM, "domains", "lock")
    # An Allow on the converted entity never loosens the switch.
    await home.rules.async_set(hass, "entities", SWITCH, None)
    await home.rules.async_set(hass, "entities", made, RULE_ALLOW)
    await home.rules.async_set(hass, "domains", "switch", RULE_HIDE)
    assert home.rules.effective(hass, SWITCH).mode == RULE_HIDE


async def test_the_strictest_of_several_conversions_decides(hass, home):
    await home.convert("light")
    await home.convert("lock", reference=SWITCH)
    await home.rules.async_set(hass, "domains", "light", RULE_HIDE)
    await home.rules.async_set(hass, "domains", "lock", RULE_CONFIRM)
    assert home.rules.effective(hass, SWITCH) == EffectiveRule(RULE_HIDE, "domains", "light")


async def test_disabling_the_conversion_keeps_the_rule_and_removing_it_lifts_it(hass, home):
    _made, entry = await home.convert("lock")
    await home.rules.async_set(hass, "domains", "lock", RULE_CONFIRM)
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    assert home.rules.effective(hass, SWITCH).mode == RULE_CONFIRM
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert home.rules.effective(hass, SWITCH).mode == RULE_ALLOW


async def test_a_renamed_switch_is_still_followed_and_other_switches_are_not(hass, home):
    await home.convert("light")
    await home.rules.async_set(hass, "domains", "light", RULE_HIDE)
    registry = er.async_get(hass)
    other = registry.async_get_or_create("switch", "demo", "other", suggested_object_id="other")
    renamed = registry.async_update_entity(SWITCH, new_entity_id="switch.renamed")
    await hass.async_block_till_done()
    assert home.rules.effective(hass, "switch.renamed").mode == RULE_HIDE
    assert home.rules.effective(hass, renamed.id).mode == RULE_HIDE
    assert home.rules.effective(hass, other.entity_id).mode == RULE_ALLOW


async def test_the_panels_tree_names_what_a_switch_was_converted_to(hass, home):
    """With all the panel needs to work out the same rule, also for a disabled conversion."""
    made, entry = await home.convert("fan")
    area = ar.async_get(hass).async_create("Den")
    dr.async_get(hass).async_update_device(home.device.id, area_id=area.id)
    expected = [{"entity_id": made, "device_id": home.device.id, "platform": "switch_as_x", "area_id": area.id}]
    assert _build_entity_tree(hass)["switch"]["entity_details"][SWITCH]["converted_to"] == expected
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    await hass.async_block_till_done()
    tree = _build_entity_tree(hass)
    assert made not in tree.get("fan", {}).get("entity_details", {})
    assert tree["switch"]["entity_details"][SWITCH]["converted_to"] == expected


# Physical control: the key's own setting, with no guardrail at all.

@pytest.mark.parametrize("target", TYPES)
@pytest.mark.parametrize(("cap", "outcome"), [("deny", "denied"), ("confirm", "pending_approval"), ("allow", "allowed")])
async def test_physical_control_follows_what_the_switch_was_converted_to(hass, home, target, cap, outcome):
    """A switch made into a lock, cover or valve needs it; one made into a light, fan or siren never does."""
    await home.convert(target)
    home.key.cap_physical_control = cap
    expected = outcome if target in ("cover", "lock", "valve") else "allowed"
    assert (await home.turn_on())[0] == expected
    for tool, args in (("call_service", {"domain": "homeassistant", "service": "turn_on", "entity_id": SWITCH}),
                       ("call_service", {"domain": "homeassistant", "service": "toggle", "entity_id": SWITCH}),
                       ("HassTurnOn", {"name": "Plug", "domain": ["switch"]})):
        calls = async_mock_service(hass, "homeassistant", args.get("service", "turn_on"))
        result, got, _ = await _call_tool(tool, args, home.key, hass, home.data)
        if tool == "HassTurnOn" and expected == "denied":
            # The native tool drops what it may not turn on, and has nothing left to do.
            assert not calls
        else:
            assert got == expected, (tool, args, result)
    _result, _outcome, _ = await _call_tool(
        "call_service", {"domain": "homeassistant", "service": "update_entity", "entity_id": SWITCH}, home.key, hass, home.data)
    assert _outcome == "allowed"


async def test_an_ordinary_switch_never_needs_physical_control(hass, home):
    home.key.cap_physical_control = "deny"
    assert await home.turn_on() == ("allowed", 1)


async def test_a_group_holding_a_converted_lock_needs_physical_control(hass, home):
    await home.convert("lock")
    group = MockConfigEntry(domain="group", title="Plugs", options={
        "group_type": "switch", "name": "Plugs", "entities": [SWITCH], "hide_members": False, "all": False})
    group.add_to_hass(hass)
    assert await hass.config_entries.async_setup(group.entry_id)
    await hass.async_block_till_done()
    home.key.cap_physical_control = "deny"
    for service in ("switch", "homeassistant"):
        _result, outcome, _ = await _call_tool(
            "call_service", {"domain": service, "service": "turn_on", "entity_id": "switch.plugs"}, home.key, hass, home.data)
        assert outcome == "denied"


async def test_a_scene_setting_a_converted_lock_needs_physical_control(hass, home):
    from custom_components.phoenix_mcp.tools.authoring import _scene_physical_members

    scene = {"name": "Night", "entities": {SWITCH: "on"}}
    assert _scene_physical_members(scene, hass) == []
    await home.convert("lock")
    assert _scene_physical_members(scene, hass) == [SWITCH]
