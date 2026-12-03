"""Matter for agents: the radio tools over Home Assistant's own Matter commands.

Home Assistant's real Matter integration runs over a mocked Matter client, as Core's own Matter tests
do, with node dumps from Core's fixtures and the client's own result classes. get_radio_device and
get_radio_network show a device's network, role, links and the ecosystems sharing it, and the mesh
with weak links and the routers others depend on. scan_radio_network refreshes the map and
reinterview_radio_device reads a node again; both are gated, run from an approval, and a bridged
device is read through its bridge. Devices a key cannot read are left out without a count;
addresses, fabric and node ids never appear. A server without a network map says so. Health's radio
section judges the map the Matter server keeps: routers others depend on, weak links, devices the
server cannot reach, and no map or a stale one, whose fix is the one map refresh the grant may run.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncGenerator
import dataclasses
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from matter_server.client.models.node import MatterNode, NodeDiagnostics, NodeType, NetworkType
from matter_server.common.helpers.util import dataclass_from_dict
from matter_server.common.models import MatterNodeData, ServerInfoMessage
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import matter_radio
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.const import (
    HEALTH_EXECUTION_MARGINS, HEALTH_GRANT_EXECUTION_MARGIN_SECONDS, MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import mesh
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import HEALTH_TOOLS, health_call_refusal
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.policy_engine import device_registry_entries
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from tests.runtime_fixtures import mesa_off_store

try:
    from matter_server.common.models import (
        NetworkTopology, NetworkTopologyConnection, NetworkTopologyNode, TopologyDirectionInfo,
    )
except ImportError:  # Home Assistant 2026.7's Matter client has no network map
    NetworkTopology = None
HAS_MAP = NetworkTopology is not None
needs_map = pytest.mark.skipif(not HAS_MAP, reason="This Home Assistant's Matter client has no network map.")

FIXTURES = Path(__file__).parent / "fixtures" / "matter"
PLUG, CONTACT, LIGHT, BRIDGE = 61, 9, 30, 1
COLLECTED = 1_795_400_000


def _node(name: str) -> MatterNode:
    data = json.loads((FIXTURES / f"{name}.json").read_text())
    data["attributes"]["0/40/15"] = f"serial_{data['node_id']}"
    known = {field.name for field in dataclasses.fields(MatterNodeData)}
    return MatterNode(dataclass_from_dict(MatterNodeData, {key: value for key, value in data.items() if key in known}))


def _server_info(schema: int) -> ServerInfoMessage:
    values = {"fabric_id": 12341234, "compressed_fabric_id": 1234, "schema_version": schema,
              "min_supported_schema_version": 11, "sdk_version": "2026.11", "wifi_credentials_set": False,
              "thread_credentials_set": True, "bluetooth_enabled": False, "wifi_ssid": None, "ble_proxy_enabled": False}
    known = {field.name for field in dataclasses.fields(ServerInfoMessage)}
    return ServerInfoMessage(**{key: value for key, value in values.items() if key in known})


def _diagnostics(node_id: int) -> NodeDiagnostics:
    thread = node_id != BRIDGE
    return NodeDiagnostics(
        node_id=node_id, network_type=NetworkType.THREAD if thread else NetworkType.WIFI,
        node_type=NodeType.ROUTING_END_DEVICE if node_id in (PLUG, LIGHT) else (
            NodeType.SLEEPY_END_DEVICE if node_id == CONTACT else NodeType.END_DEVICE),
        network_name="Garden Mesh" if thread else "GardenWiFi",
        ip_adresses=[f"fd7a:1:2:3::{node_id}", "192.168.7.77"], mac_address="ca:6b:4a:23:f6:f8:bb:ee",
        available=True, active_fabrics=[
            {"fabric_id": 4242, "vendor_id": 4939, "fabric_index": 1, "fabric_label": "Home Assistant"},
            {"fabric_id": 9191, "vendor_id": 4937, "fabric_index": 2, "fabric_label": None, "vendor_name": "Apple"},
            {"fabric_id": 7373, "vendor_id": 24582, "fabric_index": 3, "fabric_label": "Kitchen hub"},
        ], active_fabric_index=1)


def _link(source: str, target: str, network: str, strength: str, lqi: int | None, rssi: int):
    side = TopologyDirectionInfo(strength=strength, lqi=lqi, rssi=rssi)
    return NetworkTopologyConnection(source=source, target=target, network=network, strength=strength,
                                     source_to_target=side, target_to_source=side, via_route_table=network == "thread")


def _map_node(**values):
    """A network-map node built from only the fields this Matter client defines.

    Clients before 1.5 (Home Assistant 2026.9 and 2026.10) have the map but no host name, SSID or BSSID.
    """
    known = {field.name for field in dataclasses.fields(NetworkTopologyNode)}
    return NetworkTopologyNode(**{key: value for key, value in values.items() if key in known})


def _topology():
    mesh = {"network_type": "thread", "ext_pan_id": "9a7e5c3d2b1f0e03", "network_name": "Garden Mesh",
            "ext_address": "aa:bb:cc:dd:ee:ff:00:11", "rloc16": 0x6C00}
    return NetworkTopology(collected_at=COLLECTED, nodes=[
        _map_node(id="br:1", kind="border_router", role="leader", available=True,
                  vendor_name="Nabu Casa", model_name="Home Assistant Connect ZBT-2",
                  host_name="core-openthread-border-router", **mesh),
        _map_node(id=f"node:{PLUG}", kind="matter", node_id=PLUG, role="router", available=True, **mesh),
        _map_node(id=f"node:{LIGHT}", kind="matter", node_id=LIGHT, role="router", available=True, **mesh),
        _map_node(id=f"node:{CONTACT}", kind="matter", node_id=CONTACT, role="sleepy_end_device",
                  available=True, last_seen=COLLECTED - 600, **mesh),
        _map_node(id="ap:1", kind="wifi_ap", network_type="wifi", ssid="GardenWiFi",
                  bssid="12:34:56:78:9a:bc", available=True),
        _map_node(id=f"node:{BRIDGE}", kind="matter", node_id=BRIDGE, network_type="wifi", is_bridge=True,
                  available=True, ssid="GardenWiFi", bssid="12:34:56:78:9a:bc", last_seen=COLLECTED - 30),
    ], connections=[
        _link("br:1", f"node:{PLUG}", "thread", "strong", 200, -55),
        _link(f"node:{PLUG}", f"node:{LIGHT}", "thread", "weak", 20, -88),
        _link(f"node:{LIGHT}", f"node:{CONTACT}", "thread", "medium", 120, -72),
        _link("ap:1", f"node:{BRIDGE}", "wifi", "strong", None, -50),
    ])


@pytest.fixture
async def matter_home(hass: HomeAssistant, hass_admin_user) -> AsyncGenerator[MagicMock]:
    """Home Assistant's Matter integration over a mocked client with four nodes, as in Core's tests."""
    nodes = [_node(name) for name in ("eve_energy_plug", "eve_contact_sensor", "mock_onoff_light", "fritz_bridge")]
    with patch("homeassistant.components.matter.MatterClient", autospec=True) as client_class:
        client = client_class.return_value

        async def listen(init_ready: asyncio.Event | None) -> None:
            if init_ready is not None:
                init_ready.set()
            await asyncio.Event().wait()

        client.connect = AsyncMock()
        client.check_node_update = AsyncMock(return_value=None)
        client.start_listening = AsyncMock(side_effect=listen)
        client.server_info = _server_info(13)
        client.get_nodes.return_value = nodes
        client.get_node.side_effect = lambda node_id: next(node for node in nodes if node.node_id == node_id)
        client.node_diagnostics = AsyncMock(side_effect=_diagnostics)
        client.ping_node = AsyncMock(return_value={"fd7a:1:2:3::61": True, "192.168.7.77": False})
        client.interview_node = AsyncMock(return_value=None)
        if HAS_MAP:
            client.get_network_topology = AsyncMock(return_value=_topology())
        entry = MockConfigEntry(domain="matter", data={"url": "ws://localhost:5580/ws"})
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        yield client
        await hass.config_entries.async_unload(entry.entry_id)


def _device(hass: HomeAssistant, node_id: int, suffix: str = "MatterNodeDevice") -> str:
    wanted = ("matter", f"deviceid_00000000000004D2-{node_id:016X}-{suffix}")
    (device,) = [device for device in device_registry_entries(dr.async_get(hass)) if wanted in device.identifiers]
    return device.id


def _key(*domains: str, **caps) -> AccessKeyRecord:
    tree = PermissionTree(domains={domain: PermissionNode(state="GREEN") for domain in domains})
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
                           created_by="u", permissions=tree, **{"cap_diagnostics": "allow", **caps})


# Every domain the garden's Matter devices carry: a radio write needs write on all a device can operate.
EVERYTHING = ("switch", "light", "binary_sensor", "sensor", "select", "button", "number")


def _data() -> PhoenixData:
    return PhoenixData(store=mesa_off_store(), rate_limiter=MagicMock(), audit=MagicMock(), mesa=None)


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
        return SimpleNamespace(mesa_mode="off", notify_on_approval=True)


def _approval_data() -> tuple[PhoenixData, _Approvals]:
    store = _Approvals()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), mesa=None), store


async def _call(hass: HomeAssistant, tool: str, args: dict, key: AccessKeyRecord,
                data: PhoenixData | None = None) -> tuple[dict, str]:
    result, outcome, _ = await _call_tool(tool, args, key, hass, data or _data())
    text = result["content"][0]["text"]
    return (json.loads(text) if outcome == "allowed" else {"error": text}), outcome


def _no_secrets(body: dict) -> None:
    """Addresses, fabric and node ids, Thread addresses and the Wi-Fi BSSID never reach an agent."""
    text = json.dumps(body)
    for leak in ("fd7a:", "192.168.7.77", "ca:6b:4a", "4242", "9191", "7373", "fabric_id", "node_id",
                 "aa:bb:cc:dd", "rloc16", "ext_address", "12:34:56:78", "9a7e5c3d", "deviceid_", "ip_ad"):
        assert leak not in text, leak


@needs_map
async def test_a_thread_router_shows_its_links_what_depends_on_it_and_who_shares_it(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    body, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)}, _key(*EVERYTHING))
    assert outcome == "allowed"
    assert (body["protocol"], body["network_type"], body["node_type"], body["network_name"], body["role"]) == (
        "matter", "thread", "routing_end_device", "Garden Mesh", "router")
    assert body["ecosystems"] == {"count": 3, "others": ["Apple", "Kitchen hub"]}
    assert body["links"] == [
        {"border_router": "Nabu Casa Home Assistant Connect ZBT-2", "network": "thread", "strength": "strong",
         "lqi": 200, "rssi": -55},
        {"device_id": _device(hass, LIGHT), "name": "Mock OnOff Light", "network": "thread", "strength": "weak",
         "lqi": 20, "rssi": -88},
    ]
    assert body["cut_off_without_it"] == ["Eve Door", "Mock OnOff Light"]
    assert body["map_taken"].startswith("2026-11-23")
    assert "ping" not in body
    matter_home.ping_node.assert_not_awaited()
    # A read never asks the devices again.
    matter_home.get_network_topology.assert_awaited_with(refresh=False)
    _no_secrets(body)


async def test_ping_reports_how_many_addresses_answered_never_which(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    body, _ = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG), "ping": True},
                          _key(*EVERYTHING))
    assert body["ping"] == {"reachable": True, "addresses_tried": 2, "addresses_answered": 1}
    matter_home.ping_node.assert_awaited_once_with(node_id=PLUG)
    _no_secrets(body)
    for args, message in (({"ping": "yes"}, "ping must be true or false."),
                          ({"property": "state"}, "property applies to Zigbee2MQTT devices only.")):
        refused, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG), **args},
                                       _key(*EVERYTHING))
        assert (refused, outcome) == ({"error": message}, "invalid_request")


@needs_map
async def test_a_bridged_device_is_shown_through_its_bridge(hass: HomeAssistant, matter_home: MagicMock) -> None:
    bridged = _device(hass, BRIDGE, "42")
    body, outcome = await _call(hass, "get_radio_device", {"device_id": bridged}, _key(*EVERYTHING))
    assert outcome == "allowed"
    assert body["through_bridge"] == {"device_id": _device(hass, BRIDGE), "name": "FRITZ!Smart Gateway"}
    # The Wi-Fi network's name is the household's own, kept home like a host name.
    assert body["network_type"] == "wifi" and "network_name" not in body
    assert body["links"] == [{"wifi_access_point": "Wi-Fi access point", "network": "wifi", "strength": "strong",
                              "rssi": -50}]
    assert "GardenWiFi" not in json.dumps(body)
    matter_home.node_diagnostics.assert_awaited_with(node_id=BRIDGE)
    _no_secrets(body)


@needs_map
async def test_the_network_shows_weak_links_and_the_routers_others_depend_on(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    body, outcome = await _call(hass, "get_radio_network", {}, _key(*EVERYTHING))
    assert outcome == "allowed"
    (matter,) = [network for network in body["networks"] if network["protocol"] == "matter"]
    assert body["absent"] == ["zigbee", "thread", "zwave"]
    assert [(row["name"], row["network"], row.get("role"), row.get("bridge")) for row in matter["devices"]] == [
        ("Eve Door", "thread", "sleepy_end_device", None), ("Eve Energy Plug", "thread", "router", None),
        ("Mock OnOff Light", "thread", "router", None), ("FRITZ!Smart Gateway", "wifi", None, True)]
    assert matter["weak_links"] == [{"between": [
        {"device_id": _device(hass, PLUG), "name": "Eve Energy Plug"},
        {"device_id": _device(hass, LIGHT), "name": "Mock OnOff Light"}],
        "network": "thread", "strength": "weak", "lqi": 20, "rssi": -88}]
    assert matter["routers_others_depend_on"] == [
        {"device_id": _device(hass, PLUG), "name": "Eve Energy Plug",
         "cut_off_without_it": ["Eve Door", "Mock OnOff Light"]},
        {"device_id": _device(hass, LIGHT), "name": "Mock OnOff Light", "cut_off_without_it": ["Eve Door"]}]
    assert matter["border_routers"] == ["Nabu Casa Home Assistant Connect ZBT-2"]
    assert matter["thread_networks"] == ["Garden Mesh"]
    assert matter["partial"] is False
    _no_secrets(body)


_LAN_TOPOLOGY = {
    "nodes": [
        {"id": "1", "kind": "matter", "ha_device_id": "dev1", "network_type": "wifi", "network_name": "SmithFamily-5G",
         "role": None, "available": True},
        {"id": "2", "kind": "border_router", "host_name": "livingroom-hub-7f3a.local", "vendor_name": None,
         "model_name": None},
        {"id": "3", "kind": "wifi_ap", "ssid": "SmithFamily-5G", "bssid": "aa:bb:cc:dd:ee:ff"},
    ],
    "connections": [
        {"source": "1", "target": "3", "strength": "weak", "network": "wifi"},
        {"source": "1", "target": "2", "strength": "weak", "network": "thread"},
    ],
}


def test_the_matter_map_names_no_host_and_no_wi_fi_network():
    """A border router's host name and the household's Wi-Fi name are LAN identity, kept home."""
    network = matter_radio.project_network(_LAN_TOPOLOGY, {"dev1": "Hall Plug"})
    device = matter_radio.project_device({"network_type": "wifi", "network_name": "SmithFamily-5G"},
                                         _LAN_TOPOLOGY, ["dev1"], {"dev1": "Hall Plug"})
    for text in (json.dumps(network), json.dumps(device)):
        assert "livingroom-hub" not in text and "SmithFamily" not in text, text
    assert network["border_routers"] == ["Thread border router"]
    assert {"wifi_access_point": "Wi-Fi access point"}.items() <= device["links"][0].items()


@needs_map
async def test_devices_a_key_cannot_read_are_left_out_without_a_count(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    key = _key("light")
    body, _ = await _call(hass, "get_radio_network", {}, key)
    (matter,) = [network for network in body["networks"] if network["protocol"] == "matter"]
    assert [row["name"] for row in matter["devices"]] == ["Mock OnOff Light"]
    # The weak link names the hidden plug, so it goes; the light cuts off only the hidden contact sensor.
    assert (matter["weak_links"], matter["routers_others_depend_on"], matter["partial"]) == ([], [], True)
    text = json.dumps(body)
    assert "Eve" not in text and "FRITZ" not in text and "my_device" not in text
    light, _ = await _call(hass, "get_radio_device", {"device_id": _device(hass, LIGHT)}, key)
    assert light["links"] == [] and "cut_off_without_it" not in light
    hidden, hidden_outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)}, key)
    ghost, ghost_outcome = await _call(hass, "get_radio_device", {"device_id": "0" * 32}, key)
    assert (hidden, hidden_outcome) == (ghost, ghost_outcome) == ({"error": "Device not found."}, "not_found")
    matter_home.node_diagnostics.assert_awaited_once_with(node_id=LIGHT)


async def test_a_server_without_a_map_says_so(hass: HomeAssistant, matter_home: MagicMock) -> None:
    # Home Assistant 2026.7 has no map command at all; a newer one asks the server's schema.
    matter_home.server_info = _server_info(11)
    body, outcome = await _call(hass, "get_radio_network", {}, _key(*EVERYTHING))
    assert outcome == "allowed"
    (matter,) = [network for network in body["networks"] if network["protocol"] == "matter"]
    assert matter["map"] == "unsupported" and "schema 13" in matter["note"]
    device, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)}, _key(*EVERYTHING))
    assert outcome == "allowed" and device["map"] == "unavailable" and device["network_type"] == "thread"
    assert "links" not in device
    if HAS_MAP:
        matter_home.get_network_topology.assert_not_awaited()


async def test_a_failed_read_is_a_clean_error(hass: HomeAssistant, matter_home: MagicMock) -> None:
    matter_home.node_diagnostics.side_effect = RuntimeError("boom at fd7a:1:2:3::61")
    body, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)}, _key(*EVERYTHING))
    assert outcome == "invalid_request" and body["error"].startswith("Failed to read Matter device")
    if not HAS_MAP:
        return
    matter_home.get_network_topology.side_effect = RuntimeError("down")
    network, outcome = await _call(hass, "get_radio_network", {}, _key(*EVERYTHING))
    (matter,) = [row for row in network["networks"] if row["protocol"] == "matter"]
    assert outcome == "allowed" and matter == {"protocol": "matter", "error": "The Matter network map could not be read."}


async def test_a_lost_connection_to_the_matter_server_is_named_on_every_path(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    """While Home Assistant retries the server, nothing claims the server is too old to map the network.

    The entry goes back to retrying when the server drops; Home Assistant registers the map command only
    once an entry connects, so after a restart with the server down the command is missing altogether.
    """
    entry = hass.config_entries.async_entries("matter")[0]
    lost = matter_radio.NOT_CONNECTED_MESSAGE
    entry.mock_state(hass, ConfigEntryState.SETUP_RETRY)
    try:
        network, outcome = await _call(hass, "get_radio_network", {}, _key(*EVERYTHING))
        (matter,) = [row for row in network["networks"] if row["protocol"] == "matter"]
        assert outcome == "allowed" and matter == {"protocol": "matter", "error": lost}
        data, store = _approval_data()
        body, outcome = await _call(hass, "scan_radio_network", {"network": "matter"},
                                    _key(*EVERYTHING, cap_radio_write="confirm"), data)
        assert (body, outcome) == ({"error": lost}, "invalid_request") and store.pending == []
        device, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)}, _key(*EVERYTHING))
        assert outcome == "invalid_request" and lost in device["error"]
        body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                                    _key(*EVERYTHING, **WRITER))
        assert (body, outcome) == ({"error": lost}, "invalid_request")
        # A Confirm key is refused too, before anything is queued; an approved one names the cause when it runs.
        body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                                    _key(*EVERYTHING, cap_radio_write="confirm"), data)
        assert (body, outcome) == ({"error": lost}, "invalid_request") and store.pending == []
        out = await async_execute_approved_tool("reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                                                _key(*EVERYTHING, **WRITER), hass, data)
        assert (out[0]["content"][0]["text"], out[1]) == (lost, "invalid_request")
        # Health judges nothing it cannot read: no "never mapped" finding for a server it cannot reach.
        assert await mesh.matter(_health_ctx(hass)) == []
    finally:
        entry.mock_state(hass, ConfigEntryState.LOADED)
    matter_home.node_diagnostics.assert_not_awaited()
    matter_home.interview_node.assert_not_awaited()
    if HAS_MAP:
        matter_home.get_network_topology.assert_not_awaited()


async def test_diagnostics_deny_and_zigbee_tools_refuse_matter_devices(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    denied, outcome = await _call(hass, "get_radio_device", {"device_id": _device(hass, PLUG)},
                                  _key(*EVERYTHING, cap_diagnostics="deny"))
    assert outcome == "denied"
    _, outcome = await _call(hass, "get_radio_network", {}, _key(*EVERYTHING, cap_diagnostics="deny"))
    assert outcome == "denied"
    refused, outcome = await _call(hass, "remove_zigbee_device", {"device_id": _device(hass, PLUG)},
                                   _key(*EVERYTHING, cap_radio_write="allow"))
    assert (refused, outcome) == ({"error": "Not a radio-managed device."}, "invalid_request")
    matter_home.node_diagnostics.assert_not_awaited()


def test_a_router_is_depended_on_only_when_nothing_else_reaches_the_border_router() -> None:
    def node(node_id: str, kind: str = "matter", role: str | None = "router") -> dict:
        return {"id": node_id, "kind": kind, "role": role, "network_type": "thread"}

    def link(a: str, b: str, strength: str = "strong") -> dict:
        return {"source": a, "target": b, "strength": strength}

    nodes = [node("br", "border_router", "leader"), node("a"), node("b"), node("sleepy", role="sleepy_end_device"),
             node("end", role="end_device")]
    # b also reaches the border router itself, so a cuts nothing off; the end device hears a and b.
    meshed = {"nodes": nodes, "connections": [link("br", "a"), link("br", "b"), link("a", "b"),
                                              link("a", "end"), link("b", "end"), link("b", "sleepy")]}
    assert matter_radio.analyze(meshed) == {"b": ["sleepy"]}
    # A link of strength none carries nothing.
    silent = {"nodes": nodes, "connections": [link("br", "a"), link("br", "b", "none"), link("a", "b"),
                                              link("b", "sleepy")]}
    assert matter_radio.analyze(silent) == {"a": ["b", "sleepy"], "b": ["sleepy"]}
    # Without a border router nothing is reachable, so nothing is depended on.
    assert matter_radio.analyze({"nodes": nodes[1:], "connections": [link("a", "b")]}) == {}


WRITER = {"cap_radio_write": "allow"}


@needs_map
async def test_a_scan_refreshes_the_map_and_shows_only_what_the_key_sees(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    body, outcome = await _call(hass, "scan_radio_network", {"network": "matter"}, _key(*EVERYTHING, **WRITER))
    assert outcome == "allowed" and body["success"] is True
    assert matter_home.get_network_topology.await_args_list[-1].kwargs == {"refresh": True}
    assert [row["name"] for row in body["routers_others_depend_on"]] == ["Eve Energy Plug", "Mock OnOff Light"]
    _no_secrets(body)
    lights, _ = await _call(hass, "scan_radio_network", {"network": "matter"}, _key("light", **WRITER))
    assert [row["name"] for row in lights["devices"]] == ["Mock OnOff Light"] and lights["partial"] is True
    assert "Eve" not in json.dumps(lights)


@needs_map
async def test_a_confirm_key_queues_one_scan_that_runs_from_its_approval(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    data, store = _approval_data()
    key = _key(*EVERYTHING, cap_radio_write="confirm")
    result, outcome, _ = await _call_tool("scan_radio_network", {"network": "matter"}, key, hass, data, "rid", "1.2.3.4")
    assert outcome == "pending_approval"
    (approval,) = store.pending
    assert approval["diff"]["summary_key"] == "diff.matter_topology"
    assert approval["diff"]["preview"]["visible_device_count"] == 5
    assert all(call.kwargs == {"refresh": False} for call in matter_home.get_network_topology.await_args_list)
    out = await async_execute_approved_tool("scan_radio_network", approval["args"], key, hass, data)
    assert out[1] == "allowed" and json.loads(out[0]["content"][0]["text"])["success"] is True
    assert matter_home.get_network_topology.await_args_list[-1].kwargs == {"refresh": True}


async def test_a_scan_is_refused_before_any_approval_when_there_is_nothing_to_map(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    data, store = _approval_data()
    key = _key(*EVERYTHING, cap_radio_write="confirm")
    matter_home.server_info = _server_info(11)
    body, outcome = await _call(hass, "scan_radio_network", {"network": "matter"}, key, data)
    assert outcome == "invalid_request" and "schema 13" in body["error"] and store.pending == []
    body, outcome = await _call(hass, "scan_radio_network", {"network": "matter"}, _key("climate", cap_radio_write="confirm"), data)
    assert (body, outcome) == ({"error": "No Matter devices are accessible to this access key."}, "invalid_request")
    for caps in ({"cap_radio_write": "deny"}, {"cap_diagnostics": "deny", "cap_radio_write": "allow"}):
        _, outcome = await _call(hass, "scan_radio_network", {"network": "matter"}, _key(*EVERYTHING, **caps), data)
        assert outcome == "denied"
    assert store.pending == []


@needs_map
async def test_a_slow_scan_says_it_is_still_running(hass: HomeAssistant, matter_home: MagicMock) -> None:
    topology = _topology()

    async def slow(refresh: bool = False):
        if refresh:
            await asyncio.sleep(5)
        return topology

    matter_home.get_network_topology.side_effect = slow
    with patch("custom_components.phoenix_mcp.tools.radio.MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS", 0.05):
        body, outcome = await _call(hass, "scan_radio_network", {"network": "matter"}, _key(*EVERYTHING, **WRITER))
    assert outcome == "invalid_request" and "did not finish" in body["error"] and "Do not retry" in body["error"]


async def test_a_reinterview_reads_the_node_again(hass: HomeAssistant, matter_home: MagicMock) -> None:
    body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                                _key(*EVERYTHING, **WRITER))
    assert (outcome, body["success"]) == ("allowed", True) and "bridge" not in body
    matter_home.interview_node.assert_awaited_once_with(node_id=PLUG)


async def test_a_bridged_device_is_reinterviewed_through_its_bridge(hass: HomeAssistant, matter_home: MagicMock) -> None:
    data, store = _approval_data()
    key = _key(*EVERYTHING, cap_radio_write="confirm")
    # The bridge's own entities are all disabled, so writing to it takes a grant on the device.
    key.permissions.devices[_device(hass, BRIDGE)] = PermissionNode(state="GREEN")
    bridged = _device(hass, BRIDGE, "42")
    _, outcome, _ = await _call_tool("reinterview_radio_device", {"device_id": bridged}, key, hass, data)
    assert outcome == "pending_approval"
    (approval,) = store.pending
    diff = approval["diff"]
    assert (diff["summary_key"], diff["summary_params"]) == ("diff.matter_reinterview.device", {"label": "my_device"})
    assert diff["preview"]["bridge"] == "FRITZ!Smart Gateway" and "every device on it" in diff["preview"]["note"]
    matter_home.interview_node.assert_not_awaited()
    out = await async_execute_approved_tool("reinterview_radio_device", approval["args"], key, hass, data)
    assert out[1] == "allowed"
    assert json.loads(out[0]["content"][0]["text"])["bridge"] == "FRITZ!Smart Gateway"
    matter_home.interview_node.assert_awaited_once_with(node_id=BRIDGE)


async def test_a_reinterview_needs_write_on_the_device_and_its_bridge(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    read_only = AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={"switch": PermissionNode(state="YELLOW")}), cap_radio_write="allow")
    body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)}, read_only)
    assert outcome == "denied" and "Read-only" in body["error"]
    # The bridged device's own switch is writable, but the bridge itself is outside this key.
    body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, BRIDGE, "42")},
                                _key("switch", **WRITER))
    assert outcome == "denied"
    hidden, hidden_outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                                         _key("light", **WRITER))
    assert (hidden, hidden_outcome) == ({"error": "Device not found."}, "not_found")
    _, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, PLUG)},
                             _key(*EVERYTHING, cap_radio_write="deny"))
    assert outcome == "denied"
    matter_home.interview_node.assert_not_awaited()


async def test_a_slow_or_failed_reinterview_is_reported(hass: HomeAssistant, matter_home: MagicMock) -> None:
    async def slow(node_id: int) -> None:
        await asyncio.sleep(5)

    matter_home.interview_node.side_effect = slow
    with patch("custom_components.phoenix_mcp.tools.radio.MATTER_INTERVIEW_TIMEOUT_SECONDS", 0.05):
        body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, CONTACT)},
                                    _key(*EVERYTHING, **WRITER))
    assert outcome == "allowed" and body["partial"] is True and "still running" in body["message"]
    matter_home.interview_node.side_effect = RuntimeError("node 9 at fd7a:1:2:3::9 unreachable")
    body, outcome = await _call(hass, "reinterview_radio_device", {"device_id": _device(hass, CONTACT)},
                                _key(*EVERYTHING, **WRITER))
    assert (body, outcome) == ({"error": "The Matter server could not interview the device."}, "invalid_request")



# Health ----------------------------------------------------------------------------------------

def _health_ctx(hass: HomeAssistant, excluded: frozenset[str] = frozenset()) -> SimpleNamespace:
    """The parts of a scan context the radio section reads, over every live state."""
    covers: dict[str, Coverage] = {}
    entities, devices = er.async_get(hass), dr.async_get(hass)

    def device_of(entity_id: str):
        row = entities.async_get(entity_id)
        return devices.async_get(row.device_id) if row is not None and row.device_id else None

    return SimpleNamespace(
        hass=hass, now=utcnow(), device_of=device_of, excluded_integration=lambda domain: domain in excluded,
        states=lambda: iter(hass.states.async_all()), device_name=lambda device: device.name_by_user or device.name,
        cover=lambda name: covers.setdefault(name, Coverage()), covers=covers)


def _reshaped(**changes):
    """The test map with some links' strengths or some nodes' availability changed."""
    topology = _topology()
    for link in topology.connections:
        strength = changes.get(f"{link.source}|{link.target}")
        if strength:
            side = TopologyDirectionInfo(strength=strength, lqi=15, rssi=-91)
            link.strength, link.source_to_target, link.target_to_source = strength, side, side
    for node in topology.nodes:
        if node.id in changes.get("unavailable", ()):
            node.available = False
    return topology


@needs_map
async def test_health_names_routers_others_depend_on_and_weak_links(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    found = await mesh.matter(_health_ctx(hass))
    assert [(f.problem, f.name, f.severity, f.params) for f in found] == [
        ("matter_single_point", "Eve Energy Plug", "medium", {"count": 2})]
    assert found[0].affects == ["Eve Door", "Mock OnOff Light"] and found[0].manual == "device_visit"
    assert found[0].evidence["map_taken"].startswith("2026-11-23")
    # Every link of the light and of the door sensor weak: both are on weak links, the light as a router.
    matter_home.get_network_topology.return_value = _reshaped(**{f"node:{LIGHT}|node:{CONTACT}": "weak"})
    weak = {f.name: f for f in await mesh.matter(_health_ctx(hass)) if f.problem == "matter_weak_link"}
    assert {name: finding.severity for name, finding in weak.items()} == {"Eve Door": "low", "Mock OnOff Light": "medium"}
    assert weak["Eve Door"].evidence["lqi"] == 15 and weak["Eve Door"].evidence["rssi"] == -91
    assert "strength" not in weak["Eve Door"].evidence


@needs_map
async def test_health_reports_a_device_the_server_cannot_reach_while_it_shows_values(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    matter_home.get_network_topology.return_value = _reshaped(unavailable=(f"node:{CONTACT}",))
    found = {f.problem: f for f in await mesh.matter(_health_ctx(hass))}
    assert found["matter_unreachable"].name == "Eve Door" and found["matter_unreachable"].severity == "medium"
    # When Home Assistant already shows it unavailable, the Devices section reports it instead.
    for state in hass.states.async_all():
        entry = er.async_get(hass).async_get(state.entity_id)
        if entry is not None and entry.device_id == _device(hass, CONTACT):
            hass.states.async_set(state.entity_id, "unavailable")
    assert "matter_unreachable" not in {f.problem for f in await mesh.matter(_health_ctx(hass))}


@needs_map
async def test_no_map_or_a_month_old_one_offers_one_map_refresh(hass: HomeAssistant, matter_home: MagicMock) -> None:
    matter_home.get_network_topology.return_value = NetworkTopology(collected_at=0, nodes=[], connections=[])
    (finding,) = await mesh.matter(_health_ctx(hass))
    assert (finding.problem, finding.severity, finding.params) == ("matter_mesh_unmapped", "low", {"days": None})
    assert finding.fix == {"kind": "matter_map", "tool": "scan_radio_network", "target": "matter"}
    old = _topology()
    old.collected_at = int(utcnow().timestamp()) - 40 * 86400
    matter_home.get_network_topology.return_value = old
    (finding,) = await mesh.matter(_health_ctx(hass))
    assert finding.params == {"days": 40}
    # Reading the map never asks the devices again.
    assert all(call.kwargs == {"refresh": False} for call in matter_home.get_network_topology.await_args_list)


async def test_matter_alone_keeps_the_radio_section_and_an_exclusion_skips_it(
        hass: HomeAssistant, matter_home: MagicMock) -> None:
    ctx = _health_ctx(hass)
    found = await mesh.mesh(ctx, {})
    # The gateway shows nothing live (its entities are disabled), so four devices are checked.
    assert ctx.covers["radio"].status == "scanned" and ctx.covers["radio"].checked == 4
    assert {f.problem for f in found} <= {"matter_single_point", "matter_mesh_unmapped"}
    excluded = _health_ctx(hass, frozenset({"matter"}))
    assert await mesh.mesh(excluded, {}) == [] and excluded.covers["radio"].reason == "no_radio"
    # A Matter server without a map: nothing to judge, and no finding about it.
    matter_home.server_info = _server_info(11)
    assert await mesh.matter(_health_ctx(hass)) == []


def test_the_grant_may_refresh_the_matter_map_its_finding_names_and_nothing_else() -> None:
    assert "scan_radio_network" in HEALTH_TOOLS
    # The shared re-interview is a Health tool for Z-Wave findings only: no binding, no call.
    assert health_call_refusal(build_scope([], frozenset(), object()), "reinterview_radio_device", {"device_id": "d"})
    # One tool maps either network, so its margin covers the longer scan.
    assert HEALTH_EXECUTION_MARGINS["scan_radio_network"] >= (
        MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS)
    fix = {"kind": "matter_map", "tool": "scan_radio_network", "target": "matter"}
    scope = build_scope([{"ref": "hf_matter", "name": "Matter", "fix": fix}], frozenset(), object())
    assert health_call_refusal(scope, "scan_radio_network", {"network": "matter"}) is None
    assert health_call_refusal(build_scope([], frozenset(), object()), "scan_radio_network", {"network": "matter"})
    assert scope.write_entities == scope.write_devices == scope.write_entries == frozenset()
