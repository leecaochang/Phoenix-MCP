"""The guardrails judge what a stored script, automation or scene reaches, in every form a step can take.

Real script, automation and scene components run the stored items; the actuated services are recording
mocks, so each case asserts that nothing was actuated as well as that the call was refused.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, AccessKeyStore, GlobalSettings
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rules_gate import DYNAMIC_CALL_REVIEW, UNREAD_STEPS_REVIEW, authored_guardrails, stored_body
from custom_components.phoenix_mcp.stored_steps import async_config_reach
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool

UNLOCK = {"action": "lock.unlock", "target": {"entity_id": "lock.front"}}
SCRIPTS = {
    "unlock_it": {"alias": "Unlock it", "sequence": [UNLOCK]},
    "by_name": {"alias": "By name", "sequence": [{"action": "script.unlock_it"}]},
    "by_entity": {"alias": "By entity", "sequence": [{"action": "script.turn_on", "target": {"entity_id": "script.unlock_it"}}]},
    "scene_step": {"alias": "Scene step", "sequence": [{"scene": "scene.open_up"}]},
    "scene_call": {"alias": "Scene call", "sequence": [{"action": "scene.turn_on", "target": {"entity_id": "scene.open_up"}}]},
    "nested": {"alias": "Nested", "sequence": [{"if": [{"condition": "state", "entity_id": "light.hall", "state": "on"}],
                                                "then": [{"parallel": [{"sequence": [UNLOCK]}]}]}]},
    "watch": {"alias": "Watch", "sequence": [{"condition": "state", "entity_id": "lock.front", "state": "locked"},
                                             {"action": "light.turn_on", "target": {"entity_id": "light.hall"}}]},
    "deep_1": {"sequence": [{"action": "script.deep_2"}]}, "deep_2": {"sequence": [{"action": "script.deep_3"}]},
    "deep_3": {"sequence": [{"action": "script.deep_4"}]}, "deep_4": {"sequence": [{"action": "script.deep_5"}]},
    "deep_5": {"sequence": [{"action": "script.deep_1"}, {"action": "script.unlock_it"}]},
}
REACHING = [name for name in SCRIPTS if name not in ("watch", "deep_2", "deep_3", "deep_4", "deep_5")]
# Steps that name their entity outside the target, with the entity each one acts on.
FIELD_STEPS = {
    "scene_apply": ({"action": "scene.apply", "data": {"entities": {"lock.front": "unlocked"}}}, "lock.front"),
    "tts_speak": ({"action": "tts.speak", "target": {"entity_id": "tts.engine"},
                   "data": {"media_player_entity_id": "media_player.hall", "message": "hi"}}, "media_player.hall"),
    "media_join": ({"action": "media_player.join", "target": {"entity_id": "media_player.den"},
                    "data": {"group_members": ["media_player.hall"]}}, "media_player.hall"),
    "script_input": ({"action": "script.unlock_it", "data": {"door": "media_player.hall"}}, "media_player.hall"),
}


def _data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="steps", access_key_hash="x", created_at=utcnow(), created_by="t",
                           pass_through=True, **caps)


def _call(domain: str, service: str, entity_id: str, data: dict | None = None) -> dict:
    return {"service": {"domain": domain, "name": service, **({"data": data} if data else {})},
            "targets": [{"kind": "entity", "ids": [entity_id]}]}


async def _run(hass: HomeAssistant, data: PhoenixData, tool: str, args: dict, **caps) -> tuple[str, str]:
    content, outcome, _ = await _call_tool(tool, args, _key(**caps), hass, data)
    await hass.async_block_till_done()
    return outcome, content["content"][0]["text"]


@pytest.fixture
async def home(hass: HomeAssistant, tmp_path):
    """Scripts and a scene Home Assistant runs, stored in files, and the recorded calls to the lock."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("script: !include scripts.yaml\nautomation: !include automations.yaml\n")
    (tmp_path / "scripts.yaml").write_text(yaml.safe_dump(SCRIPTS))
    (tmp_path / "automations.yaml").write_text("[]\n")
    registry = er.async_get(hass)
    for entity_id in ("lock.front", "light.hall", "light.other", "media_player.hall", "media_player.den", "tts.engine"):
        domain, name = entity_id.split(".")
        registry.async_get_or_create(domain, "hub", name, suggested_object_id=name)
        hass.states.async_set(entity_id, "locked" if domain == "lock" else "on")
    for domain, config in (("homeassistant", {}), ("script", SCRIPTS), ("automation", []),
                           ("scene", [{"id": "open_up", "name": "Open up", "entities": {"lock.front": "unlocked"}}])):
        assert await async_setup_component(hass, domain, {domain: config})
    await hass.async_block_till_done()
    async_mock_service(hass, "light", "turn_on")
    return async_mock_service(hass, "lock", "unlock")


# --- every way of starting a stored item ------------------------------------------------------


@pytest.mark.parametrize("mode", ["hide", "read_only"])
@pytest.mark.parametrize(("tool", "args"), [
    ("call_service", _call("script", "turn_on", "script.unlock_it")),
    ("call_service", _call("homeassistant", "turn_on", "script.unlock_it")),
    ("call_service", _call("homeassistant", "toggle", "script.unlock_it")),
    ("call_service", _call("homeassistant", "turn_on", "scene.open_up")),
    ("HassTurnOn", {"name": "Unlock it"}),
    ("HassTurnOn", {"name": "Open up"}),
])
async def test_every_start_of_a_stored_item_is_judged_by_its_steps(hass: HomeAssistant, home, tool, args, mode):
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", mode)
    outcome, text = await _run(hass, data, tool, args)
    assert (outcome, len(home)) == ("denied", 0), text


async def test_a_group_starts_the_scripts_among_its_members(hass: HomeAssistant, home):
    assert await async_setup_component(hass, "group", {"group": {"evening": {"entities": ["light.hall", "script.unlock_it"]}}})
    await hass.async_block_till_done()
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    outcome, text = await _run(hass, data, "call_service", _call("homeassistant", "turn_on", "group.evening"))
    assert (outcome, len(home)) == ("denied", 0), text


async def test_a_native_start_waits_for_a_person_under_confirm_and_then_runs_once(hass: HomeAssistant, home):
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "confirm")
    outcome, text = await _run(hass, data, "HassTurnOn", {"name": "Unlock it"})
    assert (outcome, len(home)) == ("pending_approval", 0), text
    [approval] = data.store.get_pending_approvals()
    assert "lock.front" in approval["diff"]["preview"]["resolved_entity_ids"]
    data.approvals_in_progress.add(approval["id"])
    content, outcome, _ = await async_execute_approved_tool(approval["tool_name"], approval["args"], _key(), hass, data)
    await hass.async_block_till_done()
    assert (outcome, len(home)) == ("allowed", 1), content


async def test_stopping_a_script_or_turning_an_automation_off_runs_nothing(hass: HomeAssistant, home):
    """A target that is not run is not judged by its steps."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "hide")
    outcome, text = await _run(hass, data, "call_service", _call("script", "turn_off", "script.unlock_it"))
    assert outcome == "allowed", text


async def test_the_dry_run_predicts_the_refusal(hass: HomeAssistant, home):
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "hide")
    _, text = await _run(hass, data, "dry_run_service", _call("script", "turn_on", "script.unlock_it"))
    body = json.loads(text)
    assert body["predicted_outcome"] == "denied"
    assert "lock.front" not in text


async def test_an_approved_run_with_a_physical_input_executes(hass: HomeAssistant, home):
    """A capability approval binds what the steps reach too, or it could never pass its own recheck."""
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.other", "hide")
    args = _call("script", "turn_on", "script.watch", {"variables": {"door": "lock.front"}})
    outcome, text = await _run(hass, data, "call_service", args, cap_physical_control="confirm")
    assert outcome == "pending_approval", text
    [approval] = data.store.get_pending_approvals()
    data.approvals_in_progress.add(approval["id"])
    content, outcome, _ = await async_execute_approved_tool(
        approval["tool_name"], approval["args"], _key(cap_physical_control="confirm"), hass, data)
    assert outcome == "allowed", content


# --- every form a step can take ---------------------------------------------------------------


@pytest.mark.parametrize("name", REACHING)
async def test_every_step_form_that_reaches_a_refused_entity_refuses_the_start(hass: HomeAssistant, home, name):
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "hide")
    outcome, text = await _run(hass, data, "call_service", _call("script", "turn_on", f"script.{name}"))
    assert (outcome, len(home)) == ("denied", 0), text


async def test_a_condition_on_a_refused_entity_is_not_a_step(hass: HomeAssistant, home):
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    outcome, text = await _run(hass, data, "call_service", _call("script", "turn_on", "script.watch"))
    assert outcome == "allowed", text


@pytest.mark.parametrize("mode", ["hide", "read_only"])
@pytest.mark.parametrize("kind", FIELD_STEPS)
async def test_saving_a_step_that_names_its_entity_in_another_field_is_refused(hass: HomeAssistant, home, kind, mode):
    step, guarded = FIELD_STEPS[kind]
    data = _data(hass)
    await data.rules.async_set(hass, "entities", guarded, mode)
    outcome, text = await _run(hass, data, "create_script", {"script_id": "probe", "config": {"alias": "x", "sequence": [step]}},
                               cap_script_write="allow")
    assert outcome == "denied", text


@pytest.fixture
def lock_device(hass: HomeAssistant, home) -> tuple[str, str]:
    """(device, registry ID of the lock) of a device that carries the lock."""
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("hub", "door")})
    registered = er.async_get(hass).async_update_entity("lock.front", device_id=device.id)
    return device.id, registered.id


async def test_device_actions_and_registry_ids_are_resolved(hass: HomeAssistant, lock_device):
    """The automation editor stores a device action, and a picked target, by registry ID."""
    device_id, registry_id = lock_device
    key, data = _key(), _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    for step in (
        {"domain": "lock", "type": "unlock", "device_id": device_id, "entity_id": registry_id},
        {"domain": "lock", "type": "unlock", "device_id": device_id, "entity_id": "lock.front"},
        {"domain": "lock", "type": "open_all", "device_id": device_id},
        {"action": "lock.unlock", "target": {"entity_id": registry_id}},
        {"action": "lock.unlock", "target": {"device_id": device_id}},
    ):
        refusal, _held = await authored_guardrails(hass, key, [("script", {"sequence": [step]})])
        assert refusal and "guardrails" in refusal, step
    # A device condition and a device trigger act on nothing.
    watching = {"sequence": [
        {"condition": "device", "domain": "lock", "type": "is_locked", "device_id": device_id, "entity_id": registry_id},
        {"wait_for_trigger": [{"trigger": "device", "domain": "lock", "type": "locked", "device_id": device_id, "entity_id": registry_id}]}]}
    assert await authored_guardrails(hass, key, [("script", watching)]) == (None, [])


async def test_a_call_or_target_decided_while_it_runs_needs_a_person(hass: HomeAssistant, home):
    key = _key()
    _data(hass)
    for step in (
        {"action": "{{ 'lock.unlock' }}", "target": {"entity_id": "lock.front"}},
        {"action": "lock.unlock", "target": "{{ {'entity_id': 'lock.front'} }}"},
        {"action": "lock.unlock", "data": "{{ {'entity_id': 'lock.front'} }}"},
        {"action": "media_player.join", "target": {"entity_id": "media_player.den"}, "data": {"group_members": ["{{ x }}"]}},
        {"service_template": "lock.{{ verb }}", "entity_id": "lock.front"},
        {"action": "lock.unlock", "target": {"entity_id": "!secret door"}},
    ):
        assert (await authored_guardrails(hass, key, [("script", {"sequence": [step]})]))[1] == [DYNAMIC_CALL_REVIEW], step
    # A template in a field that names no entity decides nothing about the reach.
    message = {"action": "light.turn_on", "target": {"entity_id": "light.hall"}, "data": {"brightness": "{{ level }}"}}
    assert await authored_guardrails(hass, key, [("script", {"sequence": [message]})]) == (None, [])


async def test_rewriting_a_run_time_call_needs_a_person_again(hass: HomeAssistant, home):
    """A call reviewed once covers only what was reviewed: its own text, and the variables it is made of."""
    key = _key()
    _data(hass)
    reviewed = {"alias": "Any", "variables": {"target": "light.hall"},
                "sequence": [{"action": "homeassistant.turn_on", "target": {"entity_id": "{{ target }}"}}]}
    retargeted = {**reviewed, "sequence": [{"action": "lock.unlock", "target": {"entity_id": "{{ states.lock | first }}"}}]}
    refed = {**reviewed, "variables": {"target": "lock.front"}}
    for changed in (retargeted, refed):
        assert (await authored_guardrails(hass, key, [("script", changed)], [("script", reviewed)]))[1] == [DYNAMIC_CALL_REVIEW]
    renamed = {**reviewed, "alias": "Renamed"}
    assert await authored_guardrails(hass, key, [("script", renamed)], [("script", reviewed)]) == (None, [])


# --- blueprints, and steps that cannot be read ------------------------------------------------


BLUEPRINT = """blueprint:
  name: Open a door
  domain: {domain}
  input:
    door:
{extra}{steps}:
  - action: lock.unlock
    target:
      entity_id: !input door
"""


@pytest.mark.parametrize("domain", ["automation", "script"])
async def test_the_steps_of_a_blueprint_are_read_with_its_inputs(hass: HomeAssistant, home, tmp_path, domain):
    folder = tmp_path / "blueprints" / domain / "x"
    folder.mkdir(parents=True)
    extra = "triggers:\n  - trigger: event\n    event_type: go\n" if domain == "automation" else ""
    (folder / "open.yaml").write_text(BLUEPRINT.format(
        domain=domain, extra=extra, steps="actions" if domain == "automation" else "sequence"))
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "hide")
    instance = {"alias": "Made", "use_blueprint": {"path": "x/open.yaml", "input": {"door": "lock.front"}}}
    refusal, _held = await authored_guardrails(hass, _key(), [(domain, instance)])
    assert refusal and "guardrails" in refusal
    missing = {"alias": "Made", "use_blueprint": {"path": "x/none.yaml", "input": {}}}
    assert await authored_guardrails(hass, _key(), [(domain, missing)]) == (None, [UNREAD_STEPS_REVIEW])
    assert await authored_guardrails(hass, _key(), [(domain, missing)], [(domain, missing)]) == (None, [])


async def test_a_script_home_assistant_loaded_from_elsewhere_is_judged_as_it_runs(hass: HomeAssistant, home, tmp_path):
    """The running configuration is read, so a script of a package, or one whose file broke since, is judged."""
    (tmp_path / "scripts.yaml").write_text("unlock_it:\n  sequence:\n    - action: light.turn_on\n      target: {entity_id: light.hall\n")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    outcome, text = await _run(hass, data, "call_service", _call("script", "turn_on", "script.unlock_it"))
    assert (outcome, len(home)) == ("denied", 0), text


async def test_steps_that_cannot_be_read_need_a_person(hass: HomeAssistant, home):
    """A script with no readable steps is never waved through while a guardrail exists."""
    er.async_get(hass).async_get_or_create("script", "script", "lost", suggested_object_id="lost")
    hass.states.async_set("script.lost", "off")
    data = _data(hass)
    body = await stored_body(hass, "script", "turn_on", ["script.lost"])
    assert body.by_target == {}
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    outcome, text = await _run(hass, data, "call_service", _call("script", "turn_on", "script.lost"))
    assert outcome == "pending_approval", text


async def test_an_included_part_is_reported_unread_and_a_loop_of_scripts_ends(hass: HomeAssistant, home):
    reach = await async_config_reach(hass, [("script", {"sequence": "!include steps.yaml"})])
    assert reach.unread
    reach = await async_config_reach(hass, [("script", {"sequence": [{"action": "script.deep_1"}]})])
    assert "lock.front" in reach.entities and not reach.unread
