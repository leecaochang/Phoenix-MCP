"""A helper that drives another device is judged by what it drives, as a script is by its steps.

A template entity, a generic thermostat, a light over a switch, a universal media player and a device behind
an infrared or radio transmitter command other entities as Home Assistant, past every check, so a guardrail on
those would otherwise be open through the helper. Real helpers, registries and the real dispatcher.
"""

from __future__ import annotations

import json
import sys
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.core_config import DATA_CUSTOMIZE
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.helpers.entity_values import EntityValues
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import APPROVAL_TARGETS_KEY, DOMAIN, RULE_ALLOW, RULE_CONFIRM, RULE_HIDE, RULE_READ_ONLY
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.rules_gate import authored_guardrails
from custom_components.phoenix_mcp.stored_steps import async_items_reach
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from tests.runtime_fixtures import make_mcp_access_key

REAL = "switch.real"
TURN = {"turn_on": [{"action": "switch.turn_on", "target": {"entity_id": REAL}}],
        "turn_off": [{"action": "switch.turn_off", "target": {"entity_id": REAL}}]}
STATE = "{{ is_state('switch.real', 'on') }}"
# Each helper, the entity it makes, and a command that makes it drive the real switch.
HELPERS = {
    "template switch": ("template", {"template_type": "switch", "value_template": STATE, **TURN},
                        "switch.helper", "switch", "turn_on", {}),
    "template fan": ("template", {"template_type": "fan", "state": STATE, **TURN}, "fan.helper", "fan", "turn_on", {}),
    "template light": ("template", {"template_type": "light", "state": STATE, **TURN},
                       "light.helper", "homeassistant", "turn_on", {}),
    "template button": ("template", {"template_type": "button", "press": TURN["turn_on"]},
                        "button.helper", "button", "press", {}),
    "generic_thermostat": ("generic_thermostat", {
        "heater": REAL, "target_sensor": "sensor.t", "ac_mode": False, "cold_tolerance": 0.3, "hot_tolerance": 0.3},
        "climate.helper", "climate", "set_hvac_mode", {"hvac_mode": "heat"}),
    "generic_hygrostat": ("generic_hygrostat", {
        "humidifier": REAL, "target_sensor": "sensor.h", "device_class": "humidifier", "dry_tolerance": 3, "wet_tolerance": 3},
        "humidifier.helper", "humidifier", "turn_on", {}),
}


@pytest.fixture
async def home(hass: HomeAssistant, access_key_store):
    """A home with one real switch, every other piece the helpers need, and a pass-through key."""
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    hass.data[DOMAIN] = data
    for component in ("homeassistant", "light", "switch", "fan", "button"):
        await async_setup_component(hass, component, {})
    registry = er.async_get(hass)
    for name in ("real", "other"):
        registry.async_get_or_create("switch", "demo", name, suggested_object_id=name)
        hass.states.async_set(f"switch.{name}", "off")
    hass.states.async_set("sensor.t", "10")
    hass.states.async_set("sensor.h", "20")
    key, _raw = make_mcp_access_key(pass_through=True)

    async def helper(name: str) -> tuple[str, str, str, dict]:
        domain, options, made, service_domain, service, service_data = HELPERS[name]
        entry = MockConfigEntry(domain=domain, title="Helper", options={"name": "Helper", **options})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert hass.states.get(made) is not None
        return made, service_domain, service, service_data

    async def call(domain: str, service: str, entity_id, service_data=None, *, tool: str = "call_service") -> tuple[str, dict | str]:
        result, outcome, _ = await _call_tool(tool, {
            "domain": domain, "service": service, "entity_id": entity_id,
            **({"service_data": service_data} if service_data else {})}, key, hass, data)
        await hass.async_block_till_done()
        text = result["content"][0]["text"]
        return outcome, json.loads(text) if text.startswith("{") else text

    yield SimpleNamespace(data=data, rules=data.rules, key=key, helper=helper, call=call)


@pytest.mark.parametrize("name", HELPERS)
async def test_a_helper_is_held_to_the_guardrail_of_what_it_drives(hass, home, name):
    made, domain, service, service_data = await home.helper(name)
    assert (await home.call(domain, service, made, service_data))[0] == "allowed"
    for mode, outcome in ((RULE_HIDE, "denied"), (RULE_READ_ONLY, "denied"), (RULE_CONFIRM, "pending_approval")):
        await home.rules.async_set(hass, "entities", REAL, mode)
        assert (await home.call(domain, service, made, service_data))[0] == outcome, mode
        _outcome, preview = await home.call(domain, service, made, service_data, tool="dry_run_service")
        assert preview["predicted_outcome"] == outcome, mode


async def test_an_allow_on_the_helper_itself_is_the_exception(hass, home):
    made, domain, service, service_data = await home.helper("template fan")
    await home.rules.async_set(hass, "entities", REAL, RULE_HIDE)
    # An Allow on a less specific level says nothing about this helper.
    await home.rules.async_set(hass, "domains", "fan", RULE_ALLOW)
    assert (await home.call(domain, service, made, service_data))[0] == "denied"
    await home.rules.async_set(hass, "entities", made, RULE_ALLOW)
    assert (await home.call(domain, service, made, service_data))[0] == "allowed"


async def test_one_refused_helper_leaves_the_other_targets_to_run(hass, home):
    """Turning off several lights where one is a template light on a hidden switch turns off the rest."""
    made, *_ = await home.helper("template light")
    er.async_get(hass).async_get_or_create("light", "demo", "lamp", suggested_object_id="lamp")
    hass.states.async_set("light.lamp", "on")
    ran: list = []

    async def record(call: ServiceCall) -> None:
        ran.append(call.data["entity_id"])

    hass.services.async_register("light", "turn_off", record)
    await home.rules.async_set(hass, "entities", REAL, RULE_READ_ONLY)
    outcome, _body = await home.call("light", "turn_off", [made, "light.lamp"])
    assert outcome == "allowed" and ran in (["light.lamp"], [["light.lamp"]])


@pytest.mark.parametrize("native", [False, True], ids=["call_service", "HassTurnOn"])
async def test_an_approval_covers_what_the_helper_drives_and_then_runs(hass, home, native):
    """The approval binds the switch too: it runs as reviewed, and not once the switch is hidden."""
    made, domain, service, service_data = await home.helper("template fan")
    ran: list = []
    hass.services.async_register("switch", "turn_on", lambda call: ran.append(call.data["entity_id"]))
    await home.rules.async_set(hass, "entities", REAL, RULE_CONFIRM)
    if native:
        result, outcome, _ = await _call_tool("HassTurnOn", {"name": "Helper"}, home.key, hass, home.data)
    else:
        outcome, _body = await home.call(domain, service, made, service_data)
    assert (outcome, ran) == ("pending_approval", [])
    [approval] = [item for item in home.data.store.get_pending_approvals() if item["status"] == "pending"]
    assert set(approval["args"][APPROVAL_TARGETS_KEY]["entity_ids"]) == {made, REAL}

    async def approve() -> str:
        _result, done, _ = await async_execute_approved_tool(approval["tool_name"], approval["args"], home.key, hass, home.data)
        await hass.async_block_till_done()
        return done

    await home.rules.async_set(hass, "entities", REAL, RULE_HIDE)
    assert (await approve(), ran) == ("denied", [])
    await home.rules.async_set(hass, "entities", REAL, RULE_CONFIRM)
    assert await approve() == "allowed" and ran == [[REAL]]


async def test_a_generic_command_that_moves_nothing_is_not_held(hass, home):
    made, *_ = await home.helper("generic_thermostat")
    await home.rules.async_set(hass, "entities", REAL, RULE_HIDE)
    assert (await home.call("homeassistant", "update_entity", made))[0] == "allowed"


async def test_a_saved_script_is_judged_through_a_helper_it_commands(hass, home):
    made, *_ = await home.helper("template fan")
    await home.rules.async_set(hass, "entities", REAL, RULE_HIDE)
    step = {"sequence": [{"action": "fan.turn_on", "target": {"entity_id": made}}]}
    refusal, _held = await authored_guardrails(hass, home.key, [("script", step)])
    assert refusal and "do not allow" in refusal


async def test_yaml_templates_and_what_their_actions_start_are_followed(hass, home):
    """A YAML template with templated data, which starts a script and drives a second template entity."""
    assert await async_setup_component(hass, "script", {"script": {
        "run_real": {"sequence": [{"action": "switch.turn_on", "target": {"entity_id": REAL}}]}}})
    assert await async_setup_component(hass, "template", {"template": [{
        "fan": [{"name": "Inner", "unique_id": "inner", "state": "{{ true }}",
                 "turn_on": [{"action": "script.run_real"}], "turn_off": [{"delay": "00:00:01"}]}],
        "button": [{"name": "Outer", "unique_id": "outer", "press": [
            {"if": "{{ is_state('sensor.t', '10') }}", "then": [
                {"action": "fan.turn_on", "target": {"entity_id": "fan.inner"}, "data": {"percentage": "{{ 30 + 3 }}"}}]}]}],
    }]})
    await hass.async_block_till_done()
    reach = await async_items_reach(hass, ["button.outer"])
    assert {"fan.inner", "script.run_real", REAL} <= set(reach.entities) and not reach.unread
    await home.rules.async_set(hass, "entities", REAL, RULE_READ_ONLY)
    assert (await home.call("button", "press", "button.outer"))[0] == "denied"


async def test_a_universal_media_player_reaches_its_children_and_commands(hass, home):
    er.async_get(hass).async_get_or_create("media_player", "demo", "tv", suggested_object_id="tv")
    hass.states.async_set("media_player.tv", "off")
    assert await async_setup_component(hass, "media_player", {"media_player": [{
        "platform": "universal", "name": "Den", "children": ["media_player.tv"],
        "commands": {"turn_on": {"action": "switch.turn_on", "target": {"entity_id": REAL}}}}]})
    await hass.async_block_till_done()
    reach = await async_items_reach(hass, ["media_player.den"])
    assert set(reach.entities) == {"media_player.tv", REAL} and not reach.unread


async def test_a_thermostat_set_up_in_yaml_is_read_too(hass, home):
    assert await async_setup_component(hass, "climate", {"climate": [{
        "platform": "generic_thermostat", "name": "Loft", "heater": REAL, "target_sensor": "sensor.t"}]})
    await hass.async_block_till_done()
    assert list((await async_items_reach(hass, ["climate.loft"])).entities) == [REAL]


# Platforms set up in YAML: the entity each makes, what it drives, and a command for it.
YAML_WRAPPERS = {
    "light over a switch": ({"light": {"platform": "switch", "name": "Wrapper", "entity_id": REAL}},
                            "light.wrapper", REAL, "light"),
    "flux": ({"switch": {"platform": "flux", "name": "Wrapper", "unique_id": "flux", "lights": ["light.lamp"]}},
             "switch.wrapper", "light.lamp", "switch"),
    "wake on lan off action": ({"switch": {
        "platform": "wake_on_lan", "name": "Wrapper", "mac": "00-01-02-03-04-05", "turn_off": TURN["turn_off"]}},
        "switch.wrapper", REAL, "switch"),
}


async def _yaml_wrapper(hass, monkeypatch, name: str) -> tuple[str, str, str]:
    config, made, driven, domain = YAML_WRAPPERS[name]
    # The packet library is not in the test stack; nothing here sends a packet.
    monkeypatch.setitem(sys.modules, "wakeonlan", SimpleNamespace(send_magic_packet=lambda *args, **kwargs: None))
    er.async_get(hass).async_get_or_create("light", "demo", "lamp", suggested_object_id="lamp")
    hass.states.async_set("light.lamp", "on")
    await hass.data[DATA_INSTANCES][domain].async_setup({key: [item] for key, item in config.items()})
    await hass.async_block_till_done()
    assert hass.states.get(made) is not None
    return made, driven, domain


@pytest.mark.parametrize("name", YAML_WRAPPERS)
async def test_a_yaml_entity_is_held_to_what_it_drives(hass, home, monkeypatch, name):
    made, driven, domain = await _yaml_wrapper(hass, monkeypatch, name)
    assert list((await async_items_reach(hass, [made])).entities) == [driven]
    assert (await home.call(domain, "turn_off", made))[0] == "allowed"
    for mode, outcome in ((RULE_HIDE, "denied"), (RULE_READ_ONLY, "denied"), (RULE_CONFIRM, "pending_approval")):
        await home.rules.async_set(hass, "entities", driven, mode)
        assert (await home.call(domain, "turn_off", made))[0] == outcome, mode


async def test_a_wake_on_lan_switch_with_no_off_action_drives_nothing(hass, home, monkeypatch):
    monkeypatch.setitem(YAML_WRAPPERS, "plain", ({"switch": {
        "platform": "wake_on_lan", "name": "Wrapper", "mac": "00-01-02-03-04-05"}}, "switch.wrapper", "", "switch"))
    made, _driven, domain = await _yaml_wrapper(hass, monkeypatch, "plain")
    reach = await async_items_reach(hass, [made])
    assert not reach.entities and not reach.unread
    await home.rules.async_set(hass, "entities", REAL, RULE_HIDE)
    assert (await home.call(domain, "turn_off", made))[0] == "allowed"


async def test_a_device_behind_a_transmitter_is_held_to_the_transmitter(hass, home):
    """Core's base entity for a radio device, through an integration that uses it."""
    blaster = er.async_get(hass).async_get_or_create(
        "radio_frequency", "demo", "blaster", suggested_object_id="blaster").entity_id
    hass.states.async_set(blaster, "unknown")
    entry = MockConfigEntry(domain="honeywell_string_lights", title="String", version=1, minor_version=2,
                            data={"transmitter": blaster})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    [light] = [item.entity_id for item in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)]
    assert list((await async_items_reach(hass, [light])).entities) == [blaster]
    await home.rules.async_set(hass, "entities", blaster, RULE_READ_ONLY)
    assert (await home.call("light", "turn_on", light))[0] == "denied"


async def test_a_scene_is_read_from_the_scene_and_not_from_a_customized_state(hass, home):
    """homeassistant.customize can overwrite the member list a scene shows."""
    hass.data[DATA_CUSTOMIZE] = EntityValues({"scene.den": {"entity_id": ["switch.other"]}})
    assert await async_setup_component(hass, "scene", {"scene": [{"name": "Den", "entities": {REAL: "on"}}]})
    await hass.async_block_till_done()
    assert hass.states.get("scene.den").attributes["entity_id"] == ["switch.other"]
    await home.rules.async_set(hass, "entities", REAL, RULE_READ_ONLY)
    assert (await home.call("scene", "turn_on", "scene.den"))[0] == "denied"


async def test_a_helper_that_no_longer_says_what_it_drives_needs_a_person(hass, home, monkeypatch):
    """Should Home Assistant rename what Phoenix reads, commands wait for approval instead of passing."""
    from custom_components.phoenix_mcp import stored_steps

    made, domain, service, service_data = await home.helper("generic_thermostat")
    monkeypatch.setitem(stored_steps._HELPER_DRIVES, "generic_thermostat", "gone")
    await home.rules.async_set(hass, "domains", "lock", RULE_CONFIRM)
    assert (await home.call(domain, service, made, service_data))[0] == "pending_approval"
