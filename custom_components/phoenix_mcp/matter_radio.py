"""Matter through Home Assistant's Matter integration: diagnostics, ping, the network map, a re-interview.

Everything goes through Home Assistant's own Matter WebSocket commands; refreshing the map, pinging a
node and re-interviewing it are the only calls that make devices answer again, and their tools gate them. The projections keep what an
agent needs to judge a device and the mesh: network type, Thread role, availability, link strength,
which routers others depend on, and which ecosystems share a device. Fabric and node ids, IP and MAC
addresses, Thread addresses, host names, the Wi-Fi network's name and anything a pairing needs never
leave this module. Devices outside a
key's scope are left out of the map without saying how many there are, as for Zigbee.
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from homeassistant.core import HomeAssistant

from .ws_dispatch import WsCommandNotDispatchedError, WsCommandRefusedError, WsDispatchError, async_ws_command

DOMAIN = "matter"
# Thread roles that relay for other devices.
_RELAY_ROLES = frozenset({"leader", "router"})
# Link strengths the Matter server reports as poor: weak, or nothing heard in one direction.
WEAK_STRENGTHS = frozenset({"weak", "none"})
_STRENGTH_ORDER = {"strong": 0, "medium": 1, "weak": 2, "none": 3}
# Beyond a caller's own timeout, so Home Assistant's command never ends the wait first.
_TIMEOUT_SLACK_SECONDS = 5.0
# The map's size bounds, as for the Zigbee map.
MAX_NODES = 256
MAX_LINKS = 1024


class MatterReadError(Exception):
    """Home Assistant's Matter integration could not answer."""


class TopologyUnsupported(MatterReadError):
    """The Matter server, or this Home Assistant, cannot give a network map (Matter schema below 13)."""


class NotConnected(MatterReadError):
    """Matter is set up, but Home Assistant has no connection to the Matter server now."""


NOT_CONNECTED_MESSAGE = ("Home Assistant is not connected to the Matter server right now and keeps retrying. "
                         "Check that the Matter server is running.")


class StillRunning(MatterReadError):
    """The Matter server did not answer in time; the request may still finish."""


def matter_present(hass: HomeAssistant) -> bool:
    """Whether Home Assistant's Matter integration is loaded."""
    return DOMAIN in hass.config.components


def matter_connected(hass: HomeAssistant) -> bool:
    """Whether a Matter entry is loaded, which it is only while connected to the Matter server."""
    return bool(hass.config_entries.async_loaded_entries(DOMAIN))


def is_matter_device(device: Any) -> bool:
    """Whether a device registry entry belongs to Home Assistant's Matter integration."""
    return any(isinstance(ident, (list, tuple)) and len(ident) >= 2 and ident[0] == DOMAIN
               for ident in getattr(device, "identifiers", ()) or ())


async def _command(hass: HomeAssistant, command: str, payload: dict[str, Any], timeout: float | None = None) -> Any:
    # Checked first: until its entry connects, Home Assistant has not even registered the commands,
    # which would otherwise read as a server too old to map the network.
    if not matter_connected(hass):
        raise NotConnected(NOT_CONNECTED_MESSAGE)
    try:
        if timeout is None:
            return await async_ws_command(hass, command, payload)
        # The outer timeout ends the wait; Home Assistant's handler keeps running and is tracked.
        async with asyncio.timeout(timeout):
            return await async_ws_command(hass, command, payload, timeout=timeout + _TIMEOUT_SLACK_SECONDS)
    except TimeoutError as exc:
        raise StillRunning(f"{command} did not finish within {timeout:g} seconds") from exc
    except WsCommandRefusedError as exc:
        if exc.code == "not_supported":
            raise TopologyUnsupported(str(exc)) from exc
        raise MatterReadError(str(exc)) from exc
    except WsCommandNotDispatchedError as exc:
        if command == "matter/network_topology":
            # Absent before Home Assistant 2026.9.
            raise TopologyUnsupported(str(exc)) from exc
        raise MatterReadError(str(exc)) from exc
    except WsDispatchError as exc:
        raise MatterReadError(str(exc)) from exc


async def async_node_diagnostics(hass: HomeAssistant, device_id: str) -> dict[str, Any]:
    """Home Assistant's diagnostics of the Matter node behind a device (the bridge, for a bridged device)."""
    raw = await _command(hass, "matter/node_diagnostics", {"device_id": device_id})
    return raw if isinstance(raw, dict) else {}


async def async_ping(hass: HomeAssistant, device_id: str) -> dict[str, Any]:
    """Ping the node on each address it is known by; only how many answered comes back."""
    raw = await _command(hass, "matter/ping_node", {"device_id": device_id})
    results = list(raw.values()) if isinstance(raw, dict) else []
    return {"reachable": any(value is True for value in results), "addresses_tried": len(results),
            "addresses_answered": sum(1 for value in results if value is True)}


async def async_topology(hass: HomeAssistant, *, refresh: bool = False, timeout: float | None = None) -> dict[str, Any]:
    """The network map the Matter server keeps; ``refresh`` asks every device again.

    Raises TopologyUnsupported when the server or Home Assistant has no map to give, and
    StillRunning when ``timeout`` passes first.
    """
    raw = await _command(hass, "matter/network_topology", {"refresh": refresh}, timeout)
    return raw if isinstance(raw, dict) else {}


async def async_interview(hass: HomeAssistant, device_id: str, timeout: float) -> None:
    """Have the Matter server read every attribute of the node behind a device again."""
    await _command(hass, "matter/interview_node", {"device_id": device_id}, timeout)


# The map ---------------------------------------------------------------------------------------

def _nodes(topology: Mapping[str, Any]) -> dict[str, Mapping[str, Any]]:
    return {str(node["id"]): node for node in topology.get("nodes") or []
            if isinstance(node, Mapping) and node.get("id") is not None}


def _links(topology: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    return [link for link in topology.get("connections") or [] if isinstance(link, Mapping)
            and link.get("source") is not None and link.get("target") is not None]


def analyze(topology: Mapping[str, Any]) -> dict[str, list[str]]:
    """Thread routers others depend on: map node id to the Matter nodes cut off without it.

    A router is depended on when, without it, other routers lose every path to a border router; the
    end devices that hear only those routers go with them. Links of strength ``none`` carry nothing.
    """
    nodes = _nodes(topology)
    thread = {node_id for node_id, node in nodes.items() if node.get("network_type") == "thread"
              or node.get("kind") == "border_router"}
    borders = {node_id for node_id in thread if nodes[node_id].get("kind") == "border_router"}
    relays = borders | {node_id for node_id in thread if nodes[node_id].get("role") in _RELAY_ROLES}
    neighbors: dict[str, set[str]] = {node_id: set() for node_id in thread}
    for link in _links(topology):
        source, target = str(link["source"]), str(link["target"])
        if source in thread and target in thread and source != target and link.get("strength") != "none":
            neighbors[source].add(target)
            neighbors[target].add(source)

    def reachable(without: str | None) -> set[str]:
        seen = set(borders) - {without}
        todo = list(seen)
        while todo:
            for other in neighbors[todo.pop()]:
                if other in relays and other != without and other not in seen:
                    seen.add(other)
                    todo.append(other)
        return seen

    whole = reachable(None)
    result: dict[str, list[str]] = {}
    for router in sorted(relays & whole - borders):
        lost = whole - reachable(router) - {router}
        stranded = {node_id for node_id in thread - relays
                    if neighbors[node_id] and neighbors[node_id] & relays <= lost | {router}}
        cut = sorted(node_id for node_id in lost | stranded if nodes[node_id].get("kind") == "matter")
        if cut:
            result[router] = cut
    return result


def _device_id(node: Mapping[str, Any]) -> str:
    """The Home Assistant device id the map gives a node, or an empty string."""
    value = node.get("ha_device_id")
    return value if isinstance(value, str) else ""


def _value(value: Any) -> Any:
    """A client enum as its value; anything else as it is."""
    return value.value if isinstance(value, Enum) else value


def _when(value: Any) -> str | None:
    if isinstance(value, (int, float)) and not isinstance(value, bool) and value > 0:
        return datetime.fromtimestamp(value, UTC).isoformat()
    return None


def _label(node: Mapping[str, Any], names: Mapping[str, str]) -> dict[str, Any] | None:
    """How one end of a link is shown, or None when the key may not see it."""
    kind = node.get("kind")
    if kind == "matter":
        device_id = _device_id(node)
        return {"device_id": device_id, "name": names[device_id]} if device_id in names else None
    # A border router's host name and the Wi-Fi network's name are LAN identity, never shown.
    if kind == "border_router":
        name = " ".join(str(part) for part in (node.get("vendor_name"), node.get("model_name")) if part)
        return {"border_router": name or "Thread border router"}
    if kind == "wifi_ap":
        return {"wifi_access_point": "Wi-Fi access point"}
    return None


def link_signal(link: Mapping[str, Any]) -> dict[str, Any]:
    """The best LQI and RSSI either direction of one link reported."""
    best: dict[str, Any] = {}
    for side in (link.get("source_to_target"), link.get("target_to_source")):
        if not isinstance(side, Mapping):
            continue
        for key in ("lqi", "rssi"):
            value = side.get(key)
            if isinstance(value, int) and not isinstance(value, bool) and (key not in best or value > best[key]):
                best[key] = value
    return best


def project_network(topology: Mapping[str, Any], names: Mapping[str, str]) -> dict[str, Any]:
    """The Matter section of get_radio_network: visible devices, weak links, routers others depend on.

    ``names`` maps the Home Assistant device ids the key may see to their names.
    """
    nodes = _nodes(topology)
    partial = False
    devices = []
    for node in nodes.values():
        if node.get("kind") != "matter":
            continue
        device_id = _device_id(node)
        if device_id not in names:
            partial = True
            continue
        row = {"device_id": device_id, "name": names[device_id], "network": node.get("network_type"),
               "role": node.get("role"), "available": node.get("available"),
               "last_seen": _when(node.get("last_seen"))}
        if node.get("is_bridge"):
            row["bridge"] = True
        devices.append({key: value for key, value in row.items() if value is not None})
    devices.sort(key=lambda row: (str(row.get("network")), str(row["name"])))
    weak = []
    for link in _links(topology):
        if link.get("strength") not in WEAK_STRENGTHS:
            continue
        ends = [_label(nodes.get(str(link[end]), {}), names) for end in ("source", "target")]
        if None in ends:
            partial = True
            continue
        weak.append({"between": ends, "network": link.get("network"), "strength": link.get("strength"),
                     **link_signal(link)})
    depended = []
    for router, cut in analyze(topology).items():
        label = _label(nodes[router], names)
        shown = [names[device_id] for node_id in cut
                 if (device_id := _device_id(nodes[node_id])) in names]
        if label is None or not shown:
            continue
        depended.append({**label, "cut_off_without_it": sorted(shown)})
    depended.sort(key=lambda row: (-len(row["cut_off_without_it"]), str(row.get("name"))))
    borders = sorted({str(label["border_router"]) for node in nodes.values()
                      if node.get("kind") == "border_router" and (label := _label(node, names))})
    if len(devices) > MAX_NODES:
        devices, partial = devices[:MAX_NODES], True
    if len(weak) > MAX_LINKS:
        weak, partial = weak[:MAX_LINKS], True
    networks = sorted({str(name) for node in nodes.values()
                       if _value(node.get("network_type")) == "thread" and (name := node.get("network_name"))})
    return {"protocol": "matter", "thread_networks": networks, "border_routers": borders, "devices": devices,
            "weak_links": weak, "routers_others_depend_on": depended, "map_taken": _when(topology.get("collected_at")),
            "partial": partial}


# One device ------------------------------------------------------------------------------------

def _ecosystems(diagnostics: Mapping[str, Any]) -> dict[str, Any]:
    fabrics = [fabric for fabric in diagnostics.get("active_fabrics") or [] if isinstance(fabric, Mapping)]
    own = diagnostics.get("active_fabric_index")
    others = []
    for fabric in fabrics:
        if fabric.get("fabric_index") == own:
            continue
        name = fabric.get("vendor_name") or fabric.get("fabric_label")
        others.append(str(name) if name else f"vendor {fabric.get('vendor_id')}")
    return {"count": len(fabrics), "others": sorted(others)}


def project_device(diagnostics: Mapping[str, Any], topology: Mapping[str, Any] | None,
                   node_device_ids: Iterable[str], names: Mapping[str, str]) -> dict[str, Any]:
    """get_radio_device for a Matter device: its network, role, links and the ecosystems sharing it.

    ``node_device_ids`` are the device and, for a bridged device, its bridge: the map names nodes, not
    the devices a bridge carries. ``names`` maps the device ids the key may see to their names.
    """
    result: dict[str, Any] = {"protocol": "matter"}
    for key in ("network_type", "node_type", "network_name", "available"):
        if (value := diagnostics.get(key)) is not None:
            # In process the result still holds the client's enums; over the wire they are their values.
            result[key] = _value(value)
    if result.get("network_type") != "thread":
        # A Wi-Fi device's network name is the household's Wi-Fi name.
        result.pop("network_name", None)
    result["ecosystems"] = _ecosystems(diagnostics)
    if topology is None:
        return result
    nodes = _nodes(topology)
    wanted = list(node_device_ids)
    node_id = next((node_id for device_id in wanted for node_id, node in nodes.items()
                    if node.get("kind") == "matter" and node.get("ha_device_id") == device_id), None)
    if node_id is None:
        result["map"] = "not_in_map"
        return result
    node = nodes[node_id]
    for key, value in (("role", node.get("role")), ("last_seen", _when(node.get("last_seen")))):
        if value is not None:
            result[key] = value
    links = []
    for link in _links(topology):
        ends = (str(link["source"]), str(link["target"]))
        if node_id not in ends:
            continue
        other = ends[1] if ends[0] == node_id else ends[0]
        label = _label(nodes.get(other, {}), names)
        if label is not None:
            links.append({**label, "network": link.get("network"), "strength": link.get("strength"),
                          **link_signal(link)})
    links.sort(key=lambda row: _STRENGTH_ORDER.get(str(row.get("strength")), 9))
    result["links"] = links
    cut = analyze(topology).get(node_id, [])
    shown = sorted(names[device_id] for other in cut if (device_id := _device_id(nodes[other])) in names)
    if shown:
        result["cut_off_without_it"] = shown
    result["map_taken"] = _when(topology.get("collected_at"))
    return result
