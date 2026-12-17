"""phoenix_mcp_rule_blocked tells the owner's automations that a guardrail refused an action.

An entity on Read-only or Hide is dropped while the targets are resolved, before the guardrails gate.
The event still names it, once for each request, and the agent's answer stays what it is for an
entity that does not exist.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from homeassistant.components.assist_satellite import AssistSatelliteEntityFeature
from homeassistant.components.media_player import MediaPlayerEntityFeature
from homeassistant.core import SupportsResponse
from homeassistant.helpers import (
    area_registry as ar, device_registry as dr, entity_registry as er, label_registry as lr,
)
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_capture_events

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, AccessKeyStore, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from tests.runtime_fixtures import esphome_device_info, esphome_entry, esphome_runtime, firmware_dash, load_radio

_ENTITIES = ("light.kitchen", "light.hall", "cover.gate", "cover.blind", "media_player.den", "assist_satellite.den",
             "notify.screen")
_FEATURES = {"assist_satellite": int(AssistSatelliteEntityFeature.ANNOUNCE),
             "media_player": int(MediaPlayerEntityFeature.PAUSE)}


def _key(state: str = "GREEN", **fields) -> AccessKeyRecord:
    domains = {entity_id.split(".")[0] for entity_id in _ENTITIES}
    caps = {"cap_physical_control": "allow", "cap_notify": "allow", "cap_broadcast": "allow", "cap_search": "allow",
            "cap_registry_write": "allow", "cap_automation_write": "allow"}
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="Agent", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={domain: PermissionNode(state=state) for domain in domains}), **{**caps, **fields})


@pytest.fixture
async def home(hass, tmp_path, access_key_store: AccessKeyStore):
    """Registered entities in one area, services that accept every call, and the events Phoenix fires."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("automation: !include automations.yaml\n")
    (tmp_path / "automations.yaml").write_text("[]\n")
    assert await async_setup_component(hass, "homeassistant", {})
    data = hass.data[DOMAIN] = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=AuditLog(), hass=hass)
    area = ar.async_get(hass).async_create("Ground floor")
    for entity_id in _ENTITIES:
        domain, name = entity_id.split(".")
        er.async_get(hass).async_get_or_create(domain, "test", name, suggested_object_id=name, original_name=name)
        er.async_get(hass).async_update_entity(entity_id, area_id=area.id)
        hass.states.async_set(entity_id, "playing" if domain == "media_player" else "off",
                              {"friendly_name": name.title(), "supported_features": _FEATURES.get(domain, 0)})
    ran: list[str] = []
    for name in ("light.turn_on", "cover.open_cover", "cover.close_cover", "media_player.media_pause",
                 "assist_satellite.announce", "notify.send_message", "homeassistant.turn_on"):
        hass.services.async_register(*name.split("."), lambda call: ran.extend(call.data["entity_id"]))
    return hass, data, ran, async_capture_events(hass, f"{DOMAIN}_rule_blocked")


async def _call(home, tool: str, args: dict, key=None):
    hass, data, _ran, _events = home
    result, outcome, _ = await _call_tool(tool, args, key or _key(), hass, data, request_id=uuid.uuid4().hex)
    await hass.async_block_till_done()
    return outcome, result["content"][0]["text"]


def _seen(home) -> list[tuple[str, str]]:
    return [(event.data["entity_id"], event.data["rule_applied"]) for event in home[3]]


def _light(*entity_ids: str) -> dict:
    return {"service": {"domain": "light", "name": "turn_on"}, "targets": [{"kind": "entity", "ids": list(entity_ids)}]}


_AUTOMATION = {"config": {"alias": "A", "triggers": [], "actions": [
    {"action": "light.turn_on", "target": {"entity_id": "light.kitchen"}}]}}


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("pass_through", [True, False])
@pytest.mark.parametrize(("entity_id", "tool", "args"), [
    ("light.kitchen", "call_service", _light("light.kitchen")),
    ("light.kitchen", "HassTurnOn", {"name": "Kitchen"}),
    ("light.kitchen", "HassLightSet", {"name": "Kitchen", "brightness": 20}),
    ("cover.gate", "HassSetPosition", {"name": "Gate", "position": 10}),
    ("media_player.den", "HassMediaPause", {"area": "Ground floor"}),
    ("assist_satellite.den", "HassBroadcast", {"message": "Dinner"}),
    ("notify.screen", "send_notification", {"target": "notify.screen", "message": "Hello"}),
    ("light.kitchen", "set_entity", {"entity_id": "light.kitchen", "name": "New name"}),
    ("light.kitchen", "create_automation", _AUTOMATION),
])
async def test_an_action_on_a_held_entity_fires_one_event(home, mode, pass_through, entity_id, tool, args):
    hass, data, ran, events = home
    await data.rules.async_set(hass, "entities", entity_id, mode)
    key = _key(pass_through=pass_through)
    outcome, text = await _call(home, tool, args, key)
    assert outcome != "allowed", text
    assert ran == [] and _seen(home) == [(entity_id, f"rule:{mode}")]
    assert events[0].data["access_key_id"] == key.id and events[0].data["access_key_name"] == "Agent"


@pytest.mark.parametrize(("tool", "args"), [
    ("call_service", _light("light.kitchen", "light.hall")),
    ("call_service", {"service": {"domain": "light", "name": "turn_on"}, "targets": [{"kind": "area", "ids": ["ground_floor"]}]}),
    ("HassTurnOn", {"area": "Ground floor", "domain": ["light"]}),
])
@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_the_other_targets_run_and_the_held_one_fires(home, mode, tool, args):
    hass, data, ran, _events = home
    await data.rules.async_set(hass, "entities", "light.kitchen", mode)
    outcome, text = await _call(home, tool, args)
    assert outcome == "allowed" and "light.kitchen" not in text
    assert ran == ["light.hall"] and _seen(home) == [("light.kitchen", f"rule:{mode}")]


@pytest.mark.parametrize(("tool", "args"), [
    ("call_service", lambda name: _light(f"light.{name}")),
    ("HassTurnOn", lambda name: {"name": name}),
    ("set_entity", lambda name: {"entity_id": f"light.{name}", "name": "New name"}),
])
async def test_the_agent_still_reads_a_hidden_entity_as_missing(home, tool, args):
    hass, data, _ran, _events = home
    await data.rules.async_set(hass, "entities", "light.kitchen", "hide")
    hidden = await _call(home, tool, args("kitchen"))
    missing = await _call(home, tool, args("nothing"))
    assert hidden[1].replace("kitchen", "x") == missing[1].replace("nothing", "x")
    assert _seen(home) == [("light.kitchen", "rule:hide")]


@pytest.mark.parametrize(("tool", "args", "key"), [
    ("dry_run_service", _light("light.kitchen"), _key()),
    ("get_state", {"entity_id": "light.kitchen"}, _key()),
    ("call_service", _light("light.kitchen"), _key("YELLOW")),
    ("call_service", _light("light.kitchen"), _key("GREY")),
    ("call_service", _light("light.nothing"), _key()),
    ("call_service", _light("light.hall"), _key()),
    ("HassTurnOn", {"name": "Hall"}, _key()),
])
async def test_a_read_a_preview_or_another_refusal_fires_nothing(home, tool, args, key):
    """The event says a guardrail refused an action, not that the key or the request did."""
    hass, data, _ran, _events = home
    await data.rules.async_set(hass, "entities", "light.kitchen", "read_only")
    await _call(home, tool, args, key)
    assert _seen(home) == []


@pytest.mark.parametrize("tool", ["call_service", "HassSetPosition"])
async def test_an_approval_reports_a_held_target_once(home, tool):
    """The request reports it; the approved run, which was never bound to it, doesn't again."""
    hass, data, ran, _events = home
    hass.services.async_register("cover", "set_cover_position", lambda call: ran.extend(call.data["entity_id"]))
    await data.rules.async_set(hass, "entities", "cover.gate", "hide")
    key = _key(cap_physical_control="confirm")
    args = {"area": "Ground floor", "domain": ["cover"], "position": 10} if tool == "HassSetPosition" else {
        "service": {"domain": "cover", "name": "open_cover"},
        "targets": [{"kind": "entity", "ids": ["cover.gate", "cover.blind"]}]}
    outcome, text = await _call(home, tool, args, key)
    assert outcome == "pending_approval", text
    assert _seen(home) == [("cover.gate", "rule:hide")]
    [approval] = data.store.get_pending_approvals()
    assert "cover.gate" not in json.dumps(approval["args"].get("_approval_targets", {}))
    await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    await hass.async_block_till_done()
    assert ran == ["cover.blind"] and len(_seen(home)) == 1


@pytest.mark.parametrize("tool", ["call_service", "HassSetPosition"])
async def test_a_target_held_while_its_approval_waited_fires(home, tool):
    hass, data, ran, _events = home
    key = _key(cap_physical_control="confirm")
    args = {"name": "Gate", "position": 10} if tool == "HassSetPosition" else {
        "service": {"domain": "cover", "name": "open_cover"}, "targets": [{"kind": "entity", "ids": ["cover.gate"]}]}
    outcome, text = await _call(home, tool, args, key)
    assert outcome == "pending_approval" and _seen(home) == [], text
    await data.rules.async_set(hass, "entities", "cover.gate", "read_only")
    [approval] = data.store.get_pending_approvals()
    _, outcome, _ = await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    await hass.async_block_till_done()
    assert outcome == "denied" and ran == []
    assert _seen(home) == [("cover.gate", "rule:read_only")]


# --- tools that write registries, configuration and devices -----------------

_WRITE_CAPS = {cap: "allow" for cap in (
    "cap_registry_write", "cap_integration_write", "cap_calendar_write", "cap_scene_write", "cap_helper_write",
    "cap_statistics_write", "cap_radio_write", "cap_esphome_yaml", "cap_esphome_flash", "cap_automation_write",
    "cap_script_write", "cap_notify", "cap_physical_control")}


@pytest.fixture
async def things(home, esphome_entries, monkeypatch):
    """A Zigbee device, an ESPHome device, a labeled area, stored items and entities of the domains tools write."""
    hass, data, _ran, _events = home
    for name, text in (("scenes", '- {id: evening, name: Evening, entities: {sensor.held: "on"}}\n'), ("scripts", "{}\n")):
        with open(hass.config.path(f"{name}.yaml"), "w") as handle:
            handle.write(text)
    with open(hass.config.path("configuration.yaml"), "a") as handle:
        handle.write("scene: !include scenes.yaml\nscript: !include scripts.yaml\n")
    for domain in ("input_boolean", "todo", "calendar", "scene"):
        assert await async_setup_component(hass, domain, {})
    async def items(call):
        return {entity_id: {"items": []} for entity_id in call.data["entity_id"]}
    hass.services.async_register("todo", "get_items", items, supports_response=SupportsResponse.ONLY)
    entry = MockConfigEntry(domain="zha", title="Zigbee")
    entry.add_to_hass(hass)
    load_radio(hass, "zha")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", "00:11:22:33:44:55:66:77")},
        connections={("zigbee", "00:11:22:33:44:55:66:77")}, name="Held")
    label = lr.async_get(hass).async_create("Important")
    area = ar.async_get(hass).async_create("Cellar")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    registry = er.async_get(hass)
    for entity_id in ("sensor.held", "todo.held", "calendar.held"):
        domain, name = entity_id.split(".")
        registry.async_get_or_create(domain, "zha", entity_id, suggested_object_id=name, device_id=device.id, config_entry=entry)
        registry.async_update_entity(entity_id, labels={label.label_id})
        hass.states.async_set(entity_id, "1")
    esphome_entry(hass, esphome_entries, entity_ids=("light.esp_held",),
                  runtime=esphome_runtime(esphome_device_info(name="kitchen")))
    (Path(hass.config.config_dir) / "esphome").mkdir()
    (Path(hass.config.config_dir) / "esphome" / "kitchen.yaml").write_text("esphome:\n  name: kitchen\n")
    monkeypatch.setattr("custom_components.phoenix_mcp.tools.esphome._esphome_dashboard", lambda *_args, **_kwargs: firmware_dash())
    return {"device_id": device.id, "entry_id": entry.entry_id, "label": label.label_id, "area": area.id}


def _scene(entity_id: str) -> dict:
    return {"name": "Evening", "entities": {entity_id: "on"}}


_WRITES = [
    ("sensor.held", "set_entity", lambda t: {"entity_id": "sensor.held", "name": "N"}),
    ("sensor.held", "set_entity", lambda t: {"entity_ids": ["sensor.held"], "changes": {"hidden": True}}),
    ("sensor.held", "delete_entity", lambda t: {"entity_id": "sensor.held"}),
    ("sensor.held", "set_device", lambda t: {"device_id": t["device_id"], "changes": {"name": "N"}}),
    ("sensor.held", "remove_device", lambda t: {"device_id": t["device_id"]}),
    ("sensor.held", "set_area_or_floor", lambda t: {"kind": "area", "operation": "update", "location_id": t["area"],
                                                    "changes": {"name": "N"}}),
    ("sensor.held", "set_label_or_category", lambda t: {"kind": "label", "operation": "delete", "id": t["label"]}),
    ("sensor.held", "set_integration_enabled", lambda t: {"entry_id": t["entry_id"], "enabled": False}),
    ("sensor.held", "reload_integration", lambda t: {"entry_id": t["entry_id"]}),
    ("sensor.held", "create_scene", lambda t: {"config": _scene("sensor.held")}),
    ("sensor.held", "delete_scene", lambda t: {"scene_id": "evening"}),
    ("sensor.held", "repair_statistic", lambda t: {"statistic_id": "sensor.held", "operation": "clear"}),
    ("sensor.held", "reinterview_radio_device", lambda t: {"device_id": t["device_id"]}),
    ("sensor.held", "create_helper", lambda t: {"helper_type": "min_max", "flow_steps": [
        {"step_id": "user", "data": {"name": "N", "entity_ids": ["sensor.held"], "type": "max", "round_digits": 2}}]}),
    ("todo.held", "set_todo_item", lambda t: {"entity_id": "todo.held", "action": "add", "summary": "Milk"}),
    ("calendar.held", "create_calendar_event", lambda t: {"entity_id": "calendar.held", "event": {
        "summary": "S", "start": "2030-01-01", "end": "2030-01-02"}}),
    ("light.esp_held", "compile_esphome_firmware", lambda t: {"file": "kitchen.yaml"}),
]


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize(("entity_id", "tool", "args"), _WRITES, ids=[f"{row[1]}-{index}" for index, row in enumerate(_WRITES)])
async def test_every_write_tool_reports_the_entity_its_guardrail_held(home, things, mode, entity_id, tool, args):
    hass, data, _ran, _events = home
    await data.rules.async_set(hass, "entities", entity_id, mode)
    outcome, text = await _call(home, tool, args(things), _key(pass_through=True, **_WRITE_CAPS))
    assert outcome not in ("allowed", "pending_approval"), text
    assert _seen(home) == [(entity_id, f"rule:{mode}")], text


async def test_a_device_without_entities_is_reported_itself(home, things):
    hass, data, _ran, _events = home
    bare = dr.async_get(hass).async_get_or_create(config_entry_id=things["entry_id"], identifiers={("zha", "bare")})
    await data.rules.async_set(hass, "devices", bare.id, "read_only")
    outcome, text = await _call(home, "set_device", {"device_id": bare.id, "changes": {"name": "N"}},
                                _key(pass_through=True, **_WRITE_CAPS))
    assert outcome == "denied", text
    assert _seen(home) == [(bare.id, "rule:unresolved_device")]


@pytest.mark.parametrize("held", [True, False])
async def test_an_integration_without_entities_is_reported_itself(home, things, held):
    """Only its own guardrail is reported: one elsewhere also ends what pass-through may reach, but refuses nothing here."""
    hass, data, _ran, _events = home
    bare = MockConfigEntry(domain="test", title="Bare")
    bare.add_to_hass(hass)
    await data.rules.async_set(hass, "integrations", "test" if held else "zha", "read_only")
    outcome, text = await _call(home, "reload_integration", {"entry_id": bare.entry_id}, _key(pass_through=True, **_WRITE_CAPS))
    assert outcome == "not_found", text
    assert _seen(home) == ([(bare.entry_id, "rule:unresolved_config_entry")] if held else [])


@pytest.mark.parametrize(("tool", "args"), [
    ("set_device", lambda t: {"device_id": t["device_id"], "changes": {"name": "N"}}),
    ("get_scene", lambda t: {"scene_id": "evening"}),
    ("list_integrations", lambda t: {}),
    ("get_device", lambda t: {"device_id": t["device_id"]}),
])
async def test_a_refusal_of_the_key_and_a_read_report_nothing(home, things, tool, args):
    """This key has write access to the entities, and no grant on the device that a device edit needs."""
    hass, data, _ran, _events = home
    await data.rules.async_set(hass, "entities", "sensor.held", "read_only")
    key = _key(cap_registry_read="allow", **_WRITE_CAPS)
    key.permissions.domains["sensor"] = PermissionNode(state="GREEN")
    await _call(home, tool, args(things), key)
    assert _seen(home) == []
