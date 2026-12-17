"""Z-Wave tools and Health checks on Home Assistant's real Z-Wave JS integration with a mocked client.

The Garden network is built from Core's own Z-Wave JS fixtures with the statistics Z-Wave JS keeps
from normal traffic: the Shed Plug, a mains repeater other devices' last working routes go through;
the Pergola Light, behind it on a weak, lossy link; the Gate Door, a battery device asleep; the Pond
Pump, dead for 30 days behind the plug; and the Path Sensor, whose interview did not finish. Reads
send nothing to the client. Writes queue under Confirm, run once approved, and reach exactly one
Z-Wave JS command; removal is refused for a device that is not dead. Health names dead devices
(grouped behind a dead repeater), repeaters others route through, failing links, unfinished
interviews and a controller dropping messages, each with its approved fix or advice.
"""

from __future__ import annotations

import asyncio
import copy
import uuid
from datetime import timedelta
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry
import pytest
from zwave_js_server.model.driver import Driver
from zwave_js_server.model.version import VersionInfo

from custom_components.phoenix_mcp import radio_entry, zwave_radio
from custom_components.phoenix_mcp.policy_engine import device_registry_entries
from custom_components.phoenix_mcp.health import mesh
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from tests.runtime_fixtures import settings_store, with_health_reads

FIXTURES = Path(__file__).parent / "fixtures" / "zwave"
CONTROLLER, PLUG, LIGHT, DOOR, PUMP, PATH = 1, 102, 2, 53, 32, 52
NODES = {
    "aeon_smart_switch_6_state.json": (PLUG, "Shed Plug"),
    "ge_in_wall_dimmer_switch_state.json": (LIGHT, "Pergola Light"),
    "ecolink_door_sensor_state.json": (DOOR, "Gate Door"),
    "hank_binary_switch_state.json": (PUMP, "Pond Pump"),
    "basic_cc_sensor_state.json": (PATH, "Path Sensor"),
}
EVERYTHING = {"cap_diagnostics": "allow", "cap_radio_write": "allow"}
# Every domain the garden's devices carry: a radio write needs write on all a device can operate.
DOMAINS = ("switch", "light", "binary_sensor", "sensor", "select", "number", "button")


def _ago(**delta: float) -> str:
    return (utcnow() - timedelta(**delta)).isoformat()


def _route(repeaters: list[int], rssi: int, failed: list[int] | None = None) -> dict[str, Any]:
    route: dict[str, Any] = {"protocolDataRate": 3, "repeaters": repeaters, "rssi": rssi, "repeaterRSSI": []}
    if failed:
        route["routeFailedBetween"] = failed
    return route


def _statistics(node_id: int) -> dict[str, Any]:
    base = {"commandsTX": 400, "commandsRX": 380, "commandsDroppedTX": 2, "commandsDroppedRX": 0,
            "timeoutResponse": 1, "rtt": 45.0, "rssi": -62, "lastSeen": _ago(minutes=3)}
    return base | {
        PLUG: {"lwr": _route([], -58)},
        LIGHT: {"commandsTX": 220, "commandsDroppedTX": 41, "timeoutResponse": 23, "rssi": -94,
                "lwr": _route([PLUG], -94), "nlwr": _route([PLUG], -96, failed=[PLUG, LIGHT])},
        DOOR: {"commandsTX": 30, "lwr": _route([PLUG], -70)},
        PUMP: {"commandsTX": 90, "commandsDroppedTX": 60, "lastSeen": _ago(days=30), "lwr": _route([PLUG], -88)},
        PATH: {"lwr": _route([], -66)},
    }.get(node_id, {})


def garden_state(*, plug_dead: bool = False, controller_drops: bool = False) -> dict[str, Any]:
    state = json.loads((FIXTURES / "controller_state.json").read_text())
    state["controller"]["statistics"] = {
        "messagesTX": 5000, "messagesRX": 5200, "messagesDroppedTX": 900 if controller_drops else 3,
        "messagesDroppedRX": 0, "NAK": 250 if controller_drops else 0, "CAN": 1, "timeoutACK": 0,
        "timeoutResponse": 2, "timeoutCallback": 0}
    state["nodes"] = [json.loads((FIXTURES / "controller_node_state.json").read_text())]
    for fixture, (node_id, name) in NODES.items():
        node = json.loads((FIXTURES / fixture).read_text())
        assert node["nodeId"] == node_id
        node |= {"name": name, "location": "", "statistics": _statistics(node_id)}
        node |= {PLUG: {"status": 3 if plug_dead else 4, "isRouting": True},
                 LIGHT: {"status": 4, "isRouting": True}, DOOR: {"status": 1, "isListening": False},
                 PUMP: {"status": 3}, PATH: {"status": 4, "ready": False, "isRouting": False}}[node_id]
        state["nodes"].append(node)
    return state


def _client(state: dict[str, Any]) -> AsyncMock:
    """A Z-Wave JS client holding the Garden, as Core's tests mock it."""
    listen_block = asyncio.Event()
    client = AsyncMock()

    async def listen(driver_ready: asyncio.Event) -> None:
        driver_ready.set()
        await listen_block.wait()

    async def disconnect() -> None:
        listen_block.set()
        client.connected = False

    client.connected = True
    client.listen = AsyncMock(side_effect=listen)
    client.disconnect = AsyncMock(side_effect=disconnect)
    client.disable_server_logging = lambda: None
    client.driver = Driver(client, copy.deepcopy(state), {"enabled": True, "level": "info", "logToFile": False,
                                                         "filename": "", "forceConsole": False})
    client.version = VersionInfo.from_message({"type": "version", "driverVersion": "15.0.0",
                                               "serverVersion": "3.0.0", "homeId": state["controller"]["homeId"]})
    client.ws_server_url = "ws://test:3000/zjs"
    client.async_send_command.return_value = {"result": {"success": True, "status": 255}}

    async def send(message: dict, require_schema: int | None = None) -> dict:
        if message["command"] == "node.has_device_config_changed":
            return {"changed": False}
        if message["command"] == "node.ping":
            return {"responded": message["nodeId"] not in (PUMP,)}
        if message["command"] in ("controller.rebuild_node_routes",):
            return {"success": True}
        return {}

    client.async_send_command.side_effect = send
    return client


async def _garden(hass: HomeAssistant, **flags: bool) -> AsyncMock:
    client = _client(garden_state(**flags))
    with patch("homeassistant.components.zwave_js.ZwaveClient", return_value=client):  # Core cannot: the client needs a Z-Wave JS server socket, an outside service
        entry = MockConfigEntry(domain="zwave_js", data={"url": "ws://test.org"},
                                unique_id=str(client.driver.controller.home_id))
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    client.async_send_command.reset_mock()
    client.async_send_command_no_wait.reset_mock()
    return client


@pytest.fixture
async def garden(hass: HomeAssistant) -> AsyncMock:
    client = await _garden(hass)
    yield client
    for entry in hass.config_entries.async_entries("zwave_js"):
        await hass.config_entries.async_unload(entry.entry_id)


def _device(hass: HomeAssistant, name: str) -> str:
    for device in device_registry_entries(dr.async_get(hass)):
        if (device.name_by_user or device.name) == name and zwave_radio.is_zwave_device(device):
            return device.id
    raise AssertionError(name)


def _key(domains: tuple[str, ...] = DOMAINS, **caps: str) -> AccessKeyRecord:
    tree = PermissionTree(domains={domain: PermissionNode(state="GREEN") for domain in domains})
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
                           created_by="u", permissions=tree, **caps)


class _Approvals:
    """Pending approvals kept in memory, as the access key store keeps them."""

    def __init__(self) -> None:
        self.pending: list = []
        self.async_lock = asyncio.Lock()
        self.async_save = AsyncMock()

    def get_pending_approvals(self) -> list:
        return self.pending

    def set_pending_approvals(self, value: list) -> None:
        self.pending = value

    def get_settings(self):
        return SimpleNamespace(notify_on_approval=True)


def _data() -> PhoenixData:
    return PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())


def _approval_data() -> PhoenixData:
    return PhoenixData(store=_Approvals(), rate_limiter=MagicMock(), audit=MagicMock())


async def _call(hass: HomeAssistant, tool: str, args: dict, key, data=None) -> tuple[Any, str]:
    result, outcome, _ = await _call_tool(tool, args, key, hass, data or _data(), "rid", "1.2.3.4")
    text = result["content"][0]["text"]
    try:
        return json.loads(text), outcome
    except ValueError:
        return {"error": text}, outcome


def _commands(client: AsyncMock) -> list[str]:
    """Every command sent to Z-Wave JS, waited on or not, in order."""
    sent = [*client.async_send_command.await_args_list, *client.async_send_command_no_wait.await_args_list]
    return [call.args[0]["command"] for call in sent]


# Reads ------------------------------------------------------------------------------------------

async def test_a_device_shows_its_status_route_and_failing_link_and_sends_nothing(hass: HomeAssistant, garden):
    body, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, "Pergola Light")},
                                _key(**EVERYTHING))
    assert outcome == "allowed" and body["protocol"] == "zwave"
    assert body["status"] == "alive" and body["routing"] is True and body["ready"] is True
    assert body["last_working_route"]["repeaters"] == [{"device_id": _device(hass, "Shed Plug"), "name": "Shed Plug"}]
    assert body["route_before_it"]["failed_between"] == ["Shed Plug", "Pergola Light"]
    assert body["statistics"]["rssi"] == -94 and body["statistics"]["dropped_sent"] == 41
    assert set(body["link_problems"]) == {"rssi", "lost_share", "route_failed"}
    assert _commands(garden) == []


async def test_a_ping_reaches_the_device_only_when_asked(hass: HomeAssistant, garden):
    body, _ = await _call(hass, "get_radio_device", {"device_id": _device(hass, "Pond Pump"), "ping": True},
                          _key(**EVERYTHING))
    assert body["status"] == "dead" and body["ping"] == {"responded": False}
    assert _commands(garden) == ["node.ping"]


async def test_the_network_shows_repeaters_others_route_through_and_weak_links(hass: HomeAssistant, garden):
    body, outcome = await _call(hass, "get_radio_network", {}, _key(**EVERYTHING))
    section = next(network for network in body["networks"] if network["protocol"] == "zwave")
    assert outcome == "allowed" and "zwave" not in body.get("absent", [])
    assert {row["name"]: row["status"] for row in section["devices"]}["Gate Door"] == "asleep"
    assert section["repeaters_others_route_through"][0] == {
        "device_id": _device(hass, "Shed Plug"), "name": "Shed Plug",
        "routed_through_it": ["Gate Door", "Pergola Light", "Pond Pump"]}
    assert {row["name"] for row in section["weak_links"]} == {"Pergola Light", "Pond Pump"}
    assert "dropping_messages" not in section.get("controller", {})
    assert _commands(garden) == []


async def test_a_key_without_the_repeater_sees_no_name_for_it(hass: HomeAssistant, garden):
    plug = _device(hass, "Shed Plug")
    key = _key(**EVERYTHING)
    with patch("custom_components.phoenix_mcp.tools.radio._zwave_names",
               lambda access_key, hass: {device_id: name for device_id, name in
                                         {_device(hass, n): n for n in ("Pergola Light", "Pond Pump")}.items()
                                         if device_id != plug}):
        body, _ = await _call(hass, "get_radio_device", {"device_id": _device(hass, "Pergola Light")}, key)
    assert body["last_working_route"]["repeaters"] == [] and body["partial"] is True
    assert "Shed Plug" not in json.dumps(body)


async def test_a_controller_dropping_messages_is_shown(hass: HomeAssistant):
    await _garden(hass, controller_drops=True)
    body, _ = await _call(hass, "get_radio_network", {}, _key(**EVERYTHING))
    section = next(network for network in body["networks"] if network["protocol"] == "zwave")
    assert section["controller"]["dropping_messages"]["lost_share"] >= 0.05


# Writes -----------------------------------------------------------------------------------------

@pytest.mark.parametrize(("tool", "name", "command"), [
    ("rebuild_zwave_routes", "Pergola Light", "controller.rebuild_node_routes"),
    ("reinterview_radio_device", "Path Sensor", "node.refresh_info"),
    ("remove_zwave_failed_node", "Pond Pump", "controller.remove_failed_node"),
])
async def test_each_write_queues_then_sends_one_command_once_approved(hass: HomeAssistant, garden, tool, name, command):
    key = _key(cap_diagnostics="allow", cap_radio_write="confirm")
    data = _approval_data()
    queued, outcome = await _call(hass, tool, {"device_id": _device(hass, name)}, key, data)
    assert outcome == "pending_approval", queued
    assert _commands(garden) == []
    approval = data.store.get_pending_approvals()[0]
    assert approval["tool_name"] == tool
    assert approval["diff"]["target"]["label"] == name
    allowed = await _call(hass, tool, {"device_id": _device(hass, name)}, _key(**EVERYTHING))
    assert allowed[1] == "allowed", allowed
    assert _commands(garden) == [command]


async def test_an_approved_write_runs_through_its_executor(hass: HomeAssistant, garden):
    key = _key(**EVERYTHING)
    data = _approval_data()
    out = await async_execute_approved_tool("rebuild_zwave_routes", {"device_id": _device(hass, "Pergola Light")},
                                            key, hass, data)
    assert out[1] == "allowed"
    assert _commands(garden) == ["controller.rebuild_node_routes"]


async def test_a_radio_write_needs_write_on_everything_the_device_can_operate(hass: HomeAssistant, garden):
    """Write on the plug's switch alone leaves its configuration selects and numbers ungranted: nothing is sent."""
    key = _key(("switch", "light", "binary_sensor", "sensor"), **EVERYTHING)
    body, outcome = await _call(hass, "rebuild_zwave_routes", {"device_id": _device(hass, "Shed Plug")}, key)
    assert outcome == "denied" and "everything the device can operate" in body["error"], body
    assert _commands(garden) == []


@pytest.mark.parametrize("name", ["Shed Plug", "Gate Door", "Path Sensor"])
async def test_only_a_dead_device_can_be_removed(hass: HomeAssistant, garden, name):
    body, outcome = await _call(hass, "remove_zwave_failed_node", {"device_id": _device(hass, name)}, _key(**EVERYTHING))
    assert outcome == "invalid_request" and "dead" in body["error"]
    assert _commands(garden) == []


async def test_the_controller_and_other_radios_are_refused(hass: HomeAssistant, garden):
    controller = next(device.id for device in device_registry_entries(dr.async_get(hass))
                      if zwave_radio.is_zwave_device(device) and "Controller" in (device.name or ""))
    body, outcome = await _call(hass, "rebuild_zwave_routes", {"device_id": controller}, _key(**EVERYTHING))
    assert outcome == "invalid_request" and "controller" in body["error"]
    ghost, ghost_outcome = await _call(hass, "rebuild_zwave_routes", {"device_id": "ghost"}, _key(**EVERYTHING))
    assert ghost_outcome == "not_found"
    assert _commands(garden) == []


async def test_the_neighbour_map_turns_the_radio_off_only_after_approval(hass: HomeAssistant, garden):
    key = _key(cap_diagnostics="allow", cap_radio_write="confirm")
    data = _approval_data()
    queued, outcome = await _call(hass, "scan_radio_network", {"network": "zwave"}, key, data)
    assert outcome == "pending_approval"
    approval = data.store.get_pending_approvals()[0]
    assert "radio off" in approval["diff"]["preview"]["warning"]
    neighbours = {CONTROLLER: [PLUG, PATH], PLUG: [CONTROLLER, LIGHT, DOOR, PUMP, PATH], LIGHT: [PLUG], DOOR: [PLUG],
                  PUMP: [PLUG], PATH: [CONTROLLER, PLUG]}
    with patch.object(zwave_radio, "async_ws_command", AsyncMock(return_value=neighbours)) as command:
        out = await async_execute_approved_tool("scan_radio_network", approval["args"], key, hass, data)
    assert command.await_args.args[1] == "zwave_js/network_neighbors"
    body = json.loads(out[0]["content"][0]["text"])
    plug = next(row for row in body["repeaters_others_depend_on"] if row["name"] == "Shed Plug")
    assert plug["cut_off_without_it"] == ["Gate Door", "Pergola Light", "Pond Pump"]


async def test_an_undispatched_neighbour_read_says_it_could_not_be_read(hass: HomeAssistant, garden):
    from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError
    with patch.object(zwave_radio, "async_ws_command", AsyncMock(side_effect=WsCommandNotDispatchedError("absent"))):
        body, outcome = await _call(hass, "scan_radio_network", {"network": "zwave"}, _key(**EVERYTHING))
    assert outcome == "invalid_request" and body["error"] == "The Z-Wave neighbours could not be read."


async def test_a_neighbour_read_that_outlasts_its_wait_says_it_is_still_running(hass: HomeAssistant, garden):
    """Core goes on reading with the radio off, so the answer warns against a retry that queues another read."""
    from custom_components.phoenix_mcp.ws_dispatch import WsCommandTimedOutError
    timed_out = WsCommandTimedOutError("WebSocket command zwave_js/network_neighbors did not finish within 120 seconds.")
    with patch.object(zwave_radio, "async_ws_command", AsyncMock(side_effect=timed_out)):
        body, outcome = await _call(hass, "scan_radio_network", {"network": "zwave"}, _key(**EVERYTHING))
    assert outcome == "invalid_request"
    assert "goes on reading with the radio off" in body["error"] and "Do not retry at once" in body["error"]


async def test_a_lost_connection_to_the_z_wave_js_server_is_named_on_every_path(hass: HomeAssistant, garden):
    """While Home Assistant retries the server, no path calls the network empty or the device unknown."""
    entry = hass.config_entries.async_entries("zwave_js")[0]
    pump = _device(hass, "Pond Pump")
    lost = radio_entry.RETRYING["zwave_js"]
    entry.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    try:
        network, outcome = await _call(hass, "get_radio_network", {}, _key(**EVERYTHING))
        (zwave,) = [row for row in network["networks"] if row["protocol"] == "zwave"]
        assert outcome == "allowed" and zwave == {"protocol": "zwave", "error": lost}
        device, outcome = await _call(hass, "get_radio_device", {"device_id": pump}, _key(**EVERYTHING))
        assert outcome == "invalid_request" and lost in device["error"]
        data = _approval_data()
        confirm = _key(cap_diagnostics="allow", cap_radio_write="confirm")
        for tool, args in (("remove_zwave_failed_node", {"device_id": pump}),
                           ("rebuild_zwave_routes", {"device_id": pump}),
                           ("scan_radio_network", {"network": "zwave"})):
            body, outcome = await _call(hass, tool, args, confirm, data)
            assert (body, outcome) == ({"error": lost}, "invalid_request"), tool
        assert data.store.get_pending_approvals() == []
        # Health judges nothing it cannot read: no dead or weak device for a server it cannot reach.
        ctx = _ctx(hass)
        assert mesh.zwave(ctx) == []
        assert ctx.covers["radio"].checked == 0 and ctx.covers["radio"].not_checked > 0
    finally:
        entry.mock_state(hass, ConfigEntryState.LOADED)
    assert _commands(garden) == []


# Health -----------------------------------------------------------------------------------------

def _ctx(hass: HomeAssistant, excluded: frozenset[str] = frozenset()) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    states = hass.states.async_all

    def device_of(entity_id: str):
        from homeassistant.helpers import entity_registry as er
        entry = er.async_get(hass).async_get(entity_id)
        return dr.async_get(hass).async_get(entry.device_id) if entry is not None and entry.device_id else None

    return with_health_reads(SimpleNamespace(
        hass=hass, now=utcnow(), cover=lambda name: covers.setdefault(name, Coverage()),
        covers=covers, states=lambda domain=None: states(domain), device_of=device_of,
        excluded_integration=lambda domain: domain in excluded,
        device_name=lambda device: device.name_by_user or device.name or device.id))


def _problems(findings) -> dict[str, tuple[str, str]]:
    return {(finding.problem, finding.name): finding for finding in findings}


async def test_health_names_each_problem_with_its_fix_or_advice(hass: HomeAssistant, garden):
    found = _problems(mesh.zwave(_ctx(hass)))
    pump = found[("zwave_dead_long", "Pond Pump")]
    assert pump.severity == "medium" and pump.params["days"] >= 29
    assert pump.fix == {"kind": "zwave_remove_failed", "tool": "remove_zwave_failed_node", "target": _device(hass, "Pond Pump")}
    plug = found[("zwave_single_point", "Shed Plug")]
    assert plug.severity == "medium" and plug.evidence["routed_through_it"] == ["Gate Door", "Pergola Light", "Pond Pump"]
    light = found[("zwave_weak_link", "Pergola Light")]
    assert light.severity == "medium" and light.fix["tool"] == "rebuild_zwave_routes"
    path = found[("zwave_interview_unfinished", "Path Sensor")]
    assert path.fix["tool"] == "reinterview_radio_device"
    assert ("zwave_weak_link", "Pond Pump") not in found  # a dead device is reported as dead, not weak
    assert not any(problem == "zwave_controller_drops" for problem, _ in found)


async def test_devices_behind_a_dead_repeater_are_one_finding(hass: HomeAssistant):
    await _garden(hass, plug_dead=True)
    found = _problems(mesh.zwave(_ctx(hass)))
    plug = next(finding for (problem, name), finding in found.items() if name == "Shed Plug" and problem.startswith("zwave_dead"))
    assert plug.evidence["behind_it"] == ["Pond Pump"]
    assert not any(name == "Pond Pump" for _problem, name in found)


async def test_a_controller_dropping_messages_is_a_finding_with_advice(hass: HomeAssistant):
    await _garden(hass, controller_drops=True)
    drops = [finding for finding in mesh.zwave(_ctx(hass)) if finding.problem == "zwave_controller_drops"]
    assert len(drops) == 1 and drops[0].manual == "zwave_usb"


async def test_an_excluded_z_wave_integration_is_skipped(hass: HomeAssistant, garden):
    assert mesh.zwave(_ctx(hass, frozenset({"zwave_js"}))) is None


async def test_the_grant_may_run_only_the_fix_its_finding_names(hass: HomeAssistant, garden):
    findings = [finding.seal().to_dict() for finding in mesh.zwave(_ctx(hass))]
    scope = build_scope(findings, frozenset(), object())
    light, door = _device(hass, "Pergola Light"), _device(hass, "Gate Door")
    assert health_call_refusal(scope, "rebuild_zwave_routes", {"device_id": light}) is None
    assert health_call_refusal(scope, "rebuild_zwave_routes", {"device_id": door})
    assert health_call_refusal(scope, "remove_zwave_failed_node", {"device_id": light})
    assert light in scope.write_devices and door not in scope.write_devices
