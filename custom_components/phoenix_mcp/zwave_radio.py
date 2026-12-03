"""Z-Wave through Home Assistant's Z-Wave JS integration: node status, statistics, routes, and the writes.

Reads come from the node and controller objects the integration already holds, found through its
own `async_get_node_from_device_id`; they are what Z-Wave JS keeps from normal traffic (commands sent
and received, drops, timeouts, round-trip time, RSSI, the last working route and the one before), so
reading them sends nothing to a device. Only a ping, a re-interview, a route rebuild, the removal of a
failed node and the neighbor read make the network work, and their tools gate them. The neighbor read
goes through Home Assistant's own `zwave_js/network_neighbors`, which switches the radio off while it
reads and turns it back on. Home IDs, DSKs, security keys and anything a pairing needs never leave
this module; devices outside a key's scope are left out without a count, as for Zigbee and Matter.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr

from .const import (
    ZWAVE_CONTROLLER_DROP_SHARE, ZWAVE_CONTROLLER_MIN_MESSAGES, ZWAVE_FAILING_MIN_COMMANDS, ZWAVE_FAILING_SHARE,
    ZWAVE_NEIGHBORS_TIMEOUT_SECONDS, ZWAVE_WEAK_RSSI_DBM,
)
from .policy_engine import devices_by_identifier
from .ws_dispatch import WsCommandNotDispatchedError, WsCommandTimedOutError, WsDispatchError, async_ws_command

DOMAIN = "zwave_js"
STATUS = {0: "unknown", 1: "asleep", 2: "awake", 3: "dead", 4: "alive"}
DEAD = "dead"
_SPEEDS = {1: "9.6 kbit/s", 2: "40 kbit/s", 3: "100 kbit/s", 4: "Long Range 100 kbit/s"}
MAX_NODES = 256


class ZwaveReadError(Exception):
    """Home Assistant's Z-Wave JS integration could not answer for this device."""


class NeighborsUnsupported(ZwaveReadError):
    """This Home Assistant has no neighbor read (it arrived in 2026.10)."""


class StillRunning(ZwaveReadError):
    """The neighbour read outlasted its wait; Home Assistant goes on reading with the radio off."""


class NotConnected(ZwaveReadError):
    """Z-Wave JS is set up, but Home Assistant has no connection to its server now."""


NOT_CONNECTED_MESSAGE = ("Home Assistant is not connected to the Z-Wave JS server right now and keeps retrying. "
                         "Check that the Z-Wave JS server is running.")


def zwave_connected(hass: HomeAssistant) -> bool:
    """Whether a Z-Wave JS entry is loaded, which it is only while connected to its server."""
    return bool(hass.config_entries.async_loaded_entries(DOMAIN))


def zwave_present(hass: HomeAssistant) -> bool:
    """Whether Home Assistant's Z-Wave JS integration is loaded."""
    return DOMAIN in hass.config.components


def is_zwave_device(device: Any) -> bool:
    """Whether a device registry entry belongs to Home Assistant's Z-Wave JS integration."""
    return any(isinstance(ident, (list, tuple)) and len(ident) >= 2 and ident[0] == DOMAIN
               for ident in getattr(device, "identifiers", ()) or ())


def node_for_device(hass: HomeAssistant, device_id: str) -> Any:
    """The Z-Wave JS node behind a device, from the integration's own lookup."""
    if "zwave_js" not in hass.config.components:
        raise ZwaveReadError("Home Assistant's Z-Wave JS integration is not loaded.")
    if not zwave_connected(hass):
        raise NotConnected(NOT_CONNECTED_MESSAGE)
    # Local: the integration's helpers import its client library, loaded only with the integration.
    from homeassistant.components.zwave_js.helpers import async_get_node_from_device_id
    try:
        return async_get_node_from_device_id(hass, device_id)
    except Exception as exc:  # a device the integration no longer knows, or an entry not loaded
        raise ZwaveReadError(str(exc)) from exc


def device_id_of(hass: HomeAssistant, node: Any) -> str | None:
    """The Home Assistant device id of a node, or None when it has no device."""
    if "zwave_js" not in hass.config.components:
        return None
    # Local: as above, the helpers exist only with the integration.
    from homeassistant.components.zwave_js.helpers import get_device_id
    try:
        identifier = get_device_id(node.client.driver, node)
    except Exception:  # a node without a driver, such as one being removed
        return None
    devices = devices_by_identifier(dr.async_get(hass), identifier)
    return devices[0].id if devices else None


def status(node: Any) -> str:
    value = getattr(node, "status", None)
    return STATUS.get(int(getattr(value, "value", value)), "unknown") if value is not None else "unknown"


def _when(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def _route(hass: HomeAssistant, route: Any, names: Mapping[str, str]) -> tuple[dict[str, Any] | None, bool]:
    """A route the key may see, and whether a hop was left out because it may not."""
    if route is None:
        return None, False
    hidden = False
    repeaters = []
    for repeater in getattr(route, "repeaters", None) or []:
        device_id = device_id_of(hass, repeater)
        if device_id is not None and device_id in names:
            repeaters.append({"device_id": device_id, "name": names[device_id]})
        else:
            hidden = True
    shown: dict[str, Any] = {"repeaters": repeaters, "direct": not repeaters and not hidden}
    speed = getattr(getattr(route, "protocol_data_rate", None), "value", getattr(route, "protocol_data_rate", None))
    if speed in _SPEEDS:
        shown["speed"] = _SPEEDS[speed]
    if isinstance(rssi := getattr(route, "rssi", None), int):
        shown["rssi"] = rssi
    failed = getattr(route, "route_failed_between", None)
    if failed:
        ends = [device_id_of(hass, node) for node in failed]
        if all(end in names for end in ends):
            shown["failed_between"] = [names[end] for end in ends if end]
        else:
            hidden = True
    return shown, hidden


def failing(node: Any) -> dict[str, Any] | None:
    """Why a node's link is weak or failing, from its statistics; None when it is not."""
    stats = getattr(node, "statistics", None)
    if stats is None:
        return None
    reasons: dict[str, Any] = {}
    rssi = getattr(stats, "rssi", None)
    if isinstance(rssi, int) and rssi <= ZWAVE_WEAK_RSSI_DBM:
        reasons["rssi"] = rssi
    sent = stats.commands_tx or 0
    lost = (stats.commands_dropped_tx or 0) + (stats.timeout_response or 0)
    if sent >= ZWAVE_FAILING_MIN_COMMANDS and lost / sent >= ZWAVE_FAILING_SHARE:
        reasons["lost_share"] = round(lost / sent, 2)
    # A failed hop on the route in use, or on the one Z-Wave JS left because of it.
    if any(getattr(getattr(stats, key, None), "route_failed_between", None) for key in ("lwr", "nlwr")):
        reasons["route_failed"] = True
    return reasons or None


def project_device(hass: HomeAssistant, node: Any, names: Mapping[str, str]) -> dict[str, Any]:
    """get_radio_device for a Z-Wave device: its status, interview, security and what Z-Wave JS measured."""
    result: dict[str, Any] = {"protocol": "zwave", "status": status(node), "ready": bool(node.ready),
                              "routing": bool(node.is_routing),
                              "battery": not node.is_listening and not getattr(node, "is_frequent_listening", False)}
    security = getattr(node, "highest_security_class", None)
    if security is not None:
        result["security"] = str(getattr(security, "name", security)).lower()
    if not node.ready:
        result["interview"] = str(getattr(node, "interview_stage", None) or "unfinished")
    stats = node.statistics
    if stats is not None:
        result["statistics"] = {key: value for key, value in (
            ("commands_sent", stats.commands_tx), ("commands_received", stats.commands_rx),
            ("dropped_sent", stats.commands_dropped_tx), ("dropped_received", stats.commands_dropped_rx),
            ("timeouts", stats.timeout_response), ("round_trip_ms", stats.rtt),
            ("rssi", getattr(stats, "rssi", None)), ("last_seen", _when(stats.last_seen))) if value is not None}
        partial = False
        for key, route in (("last_working_route", stats.lwr), ("route_before_it", stats.nlwr)):
            shown, hidden = _route(hass, route, names)
            partial = partial or hidden
            if shown is not None:
                result[key] = shown
        if partial:
            result["partial"] = True
    if (reasons := failing(node)) is not None:
        result["link_problems"] = reasons
    return result


def _repeaters_used(hass: HomeAssistant, nodes: Iterable[Any]) -> dict[str, list[str]]:
    """Repeater device id to the device ids whose last working route goes through it."""
    used: dict[str, list[str]] = {}
    for node in nodes:
        stats = getattr(node, "statistics", None)
        route = getattr(stats, "lwr", None) if stats is not None else None
        own = device_id_of(hass, node)
        for repeater in getattr(route, "repeaters", None) or []:
            repeater_id = device_id_of(hass, repeater)
            if repeater_id and own:
                used.setdefault(repeater_id, []).append(own)
    return used


def network_nodes(hass: HomeAssistant, device_ids: Iterable[str]) -> list[Any]:
    """The nodes behind the given Z-Wave devices, skipping any the integration cannot resolve."""
    nodes = []
    for device_id in device_ids:
        try:
            node = node_for_device(hass, device_id)
        except ZwaveReadError:
            continue
        if not getattr(node, "is_controller_node", False):
            nodes.append(node)
    return nodes


def controller_of(nodes: Iterable[Any]) -> Any | None:
    for node in nodes:
        try:
            return node.client.driver.controller
        except AttributeError:
            continue
    return None


def controller_problem(controller: Any) -> dict[str, Any] | None:
    """The controller's own drops and timeouts, when they are a share of what it sent."""
    stats = getattr(controller, "statistics", None)
    if stats is None or (stats.messages_tx or 0) < ZWAVE_CONTROLLER_MIN_MESSAGES:
        return None
    lost = sum(getattr(stats, key) or 0 for key in ("messages_dropped_tx", "nak", "can", "timeout_ack"))
    share = lost / stats.messages_tx
    if share < ZWAVE_CONTROLLER_DROP_SHARE:
        return None
    return {"messages_sent": stats.messages_tx, "dropped": stats.messages_dropped_tx, "nak": stats.nak,
            "can": stats.can, "ack_timeouts": stats.timeout_ack, "lost_share": round(share, 2)}


def project_network(hass: HomeAssistant, device_ids: Iterable[str], names: Mapping[str, str]) -> dict[str, Any]:
    """The Z-Wave section of get_radio_network: devices, repeaters others route through, weak links."""
    nodes = network_nodes(hass, device_ids)
    devices, weak, partial = [], [], False
    for node in nodes:
        device_id = device_id_of(hass, node)
        if device_id is None or device_id not in names:
            partial = True
            continue
        devices.append({"device_id": device_id, "name": names[device_id], "status": status(node),
                        "routing": bool(node.is_routing), "ready": bool(node.ready)})
        if (reasons := failing(node)) is not None:
            weak.append({"device_id": device_id, "name": names[device_id], **reasons})
    devices.sort(key=lambda row: str(row["name"]))
    depended = []
    for repeater, routed in _repeaters_used(hass, nodes).items():
        shown = sorted(names[device_id] for device_id in routed if device_id in names)
        if repeater not in names:
            partial = True
            continue
        if shown:
            depended.append({"device_id": repeater, "name": names[repeater], "routed_through_it": shown})
    depended.sort(key=lambda row: (-len(row["routed_through_it"]), str(row["name"])))
    controller = controller_of(nodes)
    section: dict[str, Any] = {"protocol": "zwave", "devices": devices[:MAX_NODES], "weak_links": weak,
                               "repeaters_others_route_through": depended, "partial": partial or len(devices) > MAX_NODES}
    if controller is not None:
        section["controller"] = {key: value for key, value in (
            ("type", getattr(getattr(controller, "controller_type", None), "name", None)),
            ("sdk_version", getattr(controller, "sdk_version", None))) if value is not None}
        if (problem := controller_problem(controller)) is not None:
            section["controller"]["dropping_messages"] = problem
    return section


async def async_neighbors(hass: HomeAssistant, entry_id: str) -> dict[int, list[int]]:
    """Every node's neighbor list, read by Home Assistant with the radio off while it reads."""
    try:
        raw = await async_ws_command(hass, "zwave_js/network_neighbors", {"entry_id": entry_id},
                                    timeout=ZWAVE_NEIGHBORS_TIMEOUT_SECONDS)
    except WsCommandNotDispatchedError as exc:
        raise NeighborsUnsupported(str(exc)) from exc
    except WsCommandTimedOutError as exc:
        raise StillRunning(str(exc)) from exc
    except WsDispatchError as exc:
        raise ZwaveReadError(str(exc)) from exc
    return {int(key): list(value) for key, value in (raw or {}).items()} if isinstance(raw, dict) else {}


def project_neighbors(hass: HomeAssistant, neighbors: Mapping[int, list[int]], device_ids: Iterable[str],
                      names: Mapping[str, str]) -> dict[str, Any]:
    """The neighbour map: each visible device's visible neighbours, and the routing devices others hang on.

    A routing device is depended on when, without it, other devices lose every path to the controller
    through routing devices; devices outside the key's scope are left out without a count.
    """
    nodes = {node.node_id: node for node in network_nodes(hass, device_ids)}
    controller = controller_of(nodes.values())
    root = getattr(controller, "own_node_id", None)
    ids = {node_id: device_id_of(hass, node) for node_id, node in nodes.items()}
    graph: dict[int, set[int]] = {}
    for node_id, heard in neighbors.items():
        for other in heard:
            graph.setdefault(node_id, set()).add(other)
            graph.setdefault(other, set()).add(node_id)
    relays = {node_id for node_id, node in nodes.items() if node.is_routing} | ({root} if root is not None else set())

    def reachable(without: int | None) -> set[int]:
        if root is None:
            return set()
        seen, todo = {root}, [root]
        while todo:
            current = todo.pop()
            for other in graph.get(current, ()):
                if other == without or other in seen:
                    continue
                seen.add(other)
                if other in relays:
                    todo.append(other)
        return seen

    whole = reachable(None)
    # The name of each node the key may see, by node id.
    visible = {node_id: names[device_id] for node_id, device_id in ids.items()
               if device_id is not None and device_id in names}
    partial = False
    devices = []
    for node_id, device_id in ids.items():
        if node_id not in visible:
            partial = True
            continue
        neighbours = sorted(visible[other] for other in graph.get(node_id, ()) if other in visible)
        devices.append({"device_id": device_id, "name": visible[node_id], "neighbours": neighbours,
                        "reaches_controller": node_id in whole})
    depended: list[dict[str, Any]] = []
    for relay in sorted(relays & whole - {root}):
        cut = sorted(visible[other] for other in whole - reachable(relay) - {relay} if other in visible)
        if cut and relay in visible:
            depended.append({"device_id": ids[relay], "name": visible[relay], "cut_off_without_it": cut})
    devices.sort(key=lambda row: str(row["name"]))
    depended.sort(key=lambda row: (-len(row["cut_off_without_it"]), str(row["name"])))
    return {"protocol": "zwave", "devices": devices[:MAX_NODES], "repeaters_others_depend_on": depended,
            "partial": partial or len(devices) > MAX_NODES}
