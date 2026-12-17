"""Radio network management: protocol and backend detection, projections, and ops.

Protocol-generic at the tool layer, backend-specific here. Zigbee has "z2m" (MQTT bridge
topics, through the _mqtt_subscribe and _mqtt_publish seams) and "zha" (ws_dispatch, the zha
services and a direct scoped zigpy topology scan).

Every read is an allowlist projection, never a blocklist strip: raw payloads can carry network
key material, and a field added upstream must not leak.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
import json
import logging
import math
import re
import time
import uuid
from decimal import Decimal, InvalidOperation
from collections.abc import Awaitable, Coroutine
from typing import Any, Callable

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ServiceNotFound
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from . import radio_entry
from .durable_storage import save_through_cancellation
from .redaction import scrub_error_text
from .const import (
    MQTT_SUBSCRIBE_WAIT_SECONDS,
    Z2M_BASE_TOPIC,
    Z2M_DEVICE_OPTIONS_RESPONSE_TIMEOUT_SECONDS,
    Z2M_REQUEST_TIMEOUT_SECONDS,
    Z2M_RETAINED_READ_TIMEOUT_SECONDS,
    ZIGBEE2MQTT_RESTART_WAIT_SECONDS,
    ZIGBEE_CONFIRM_SECONDS,
    ZIGBEE_PERMIT_END_TOLERANCE_SECONDS,
    ZIGBEE_TOPOLOGY_LATE_SECONDS,
    ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
)
from .device_semantics import device_entry_value, device_registry_snapshot
from .helpers import keyed_hash
from .ws_dispatch import (
    WsCommandTimedOutError,
    WsDispatchError,
    async_ws_command,
    async_zha_reconfigure_device,
)
from .policy_engine import device_registry_entries
from .component_guard import require_component

_LOGGER = logging.getLogger(__name__)

# HA-coupling points to re-verify on HA and Z2M upgrades: the ZHA WS command names
# and zha_device_info field names, the zha.permit/zha.remove service schemas,
# zigpy's ControllerApplication.topology/devices/_device fields, and the Z2M
# bridge topic API including networkmap (verified against Z2M 2.x).

BACKEND_Z2M = "z2m"
BACKEND_ZHA = "zha"
ZIGBEE_BACKENDS = (BACKEND_Z2M, BACKEND_ZHA)

_Z2M_DEVICE_ID_PREFIX = "zigbee2mqtt_0x"
_Z2M_BRIDGE_ID_PREFIX = "zigbee2mqtt_bridge_"

# Zigbee2MQTT converter definitions are third-party data and can be extended by
# local converters. Keep both the published projection and accepted option
# payloads bounded independently of the general MCP response limit.
_Z2M_EXPOSE_MAX_ITEMS = 64
_Z2M_EXPOSE_MAX_DEPTH = 4
_Z2M_EXPOSE_MAX_VALUES = 64
_Z2M_EXPOSE_MAX_STRING = 512
_Z2M_OPTION_MAX_CHANGES = 32
_Z2M_OPTION_MAX_CONTAINER_ITEMS = 64
_Z2M_OPTION_MAX_DEPTH = 4
_Z2M_OPTION_MAX_STRING = 1024
_Z2M_PROPERTY_MAX_NAME = 128
_Z2M_FRIENDLY_NAME_MAX_LENGTH = 256
_Z2M_RADIO_MAX_ENDPOINTS = 32
_Z2M_RADIO_MAX_CLUSTERS = 64
_Z2M_RADIO_MAX_BINDINGS = 128
_Z2M_RADIO_MAX_REPORTINGS = 128
_Z2M_RADIO_MAX_NAME = 128
_Z2M_RADIO_MAX_REQUEST_CLUSTERS = 16
# A maximum report interval of 0xFFFF turns an attribute's reporting off (ZCL Configure Reporting).
Z2M_REPORTING_OFF_INTERVAL = 0xFFFF
_ZIGBEE_GROUP_MAX_GROUPS = 256
_ZIGBEE_GROUP_MAX_MEMBERS = 256
_ZIGBEE_GROUP_MAX_SCENES = 256
_ZIGBEE_GROUP_NAME_MAX_LENGTH = 128
_ZIGBEE_GROUP_MAX_ENTITY_IDS = 64
_ZIGBEE_TOPOLOGY_MAX_NODES = 256
_ZIGBEE_TOPOLOGY_MAX_LINKS = 1024
_Z2M_DIRECT_PROPERTY_TYPES = frozenset(
    {"binary", "enum", "numeric", "text", "list", "composite"}
)


class RadioError(Exception):
    """A radio backend operation failed or the backend is unavailable.

    Its text can carry what a broker or library answered, and tools pass it on, so it is scrubbed here.
    """

    def __init__(self, message: object = "") -> None:
        super().__init__(scrub_error_text(message, 2000))


_ZHA_UNANSWERED = (
    "ZHA did not finish the change in time and may still complete it. Read the group or device before retrying.")


class RadioWriteUnknown(RadioError):
    """A radio write was sent and its end is unknown; it may still apply."""


class Z2MRequestUnanswered(TimeoutError):
    """A Zigbee2MQTT bridge request was sent and got no answer in time; it may still apply."""

    def __init__(self, path: str) -> None:
        super().__init__(f"Zigbee2MQTT did not answer the {path} request in time.")
        self.path = path


class Z2MOptionValidationError(ValueError):
    """A requested Zigbee2MQTT converter option does not match its definition."""


class Z2MPropertyValidationError(ValueError):
    """A direct Zigbee2MQTT exposed property is unsafe or invalid."""


class Z2MRadioConfigurationError(ValueError):
    """Zigbee2MQTT endpoint, binding, or reporting metadata is unsafe."""


class ZigbeeGroupConfigurationError(ValueError):
    """A Zigbee group payload or requested change is unsafe or malformed."""


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------


def zigbee_backend_for_device(device: Any) -> tuple[str, str] | None:
    """Return (backend, ieee) for a Zigbee device registry entry, else None.

    The Z2M bridge device does not match, so radio tools can never target the coordinator.
    """
    for ident in getattr(device, "identifiers", ()) or ():
        if not isinstance(ident, (list, tuple)) or len(ident) < 2:
            continue
        domain, value = ident[0], str(ident[1])
        if domain == "zha":
            return (BACKEND_ZHA, value)
        if domain == "mqtt" and value.startswith(_Z2M_DEVICE_ID_PREFIX):
            return (BACKEND_Z2M, value[len("zigbee2mqtt_"):])
    return None


def device_radio_types(device: Any) -> set[str]:
    """Return the const.SEARCH_RADIO_TYPES a device registry entry connects through.

    Read from what each integration records, never names. Matter is reported as a protocol,
    since the registry does not say Thread or Wi-Fi.
    """
    found = set()
    if zigbee_backend_for_device(device) is not None:
        found.add("zigbee")
    for ident in getattr(device, "identifiers", ()) or ():
        if isinstance(ident, (list, tuple)) and len(ident) >= 2:
            if ident[0] == "zwave_js":
                found.add("zwave")
            elif ident[0] == "matter":
                found.add("matter")
    # connections is a compatibility shim on a child device, which reports every
    # read; the public representation simply has none for a child.
    for connection in device_entry_value(device, "connections", ()) or ():
        if isinstance(connection, (list, tuple)) and len(connection) >= 2 and connection[0] == dr.CONNECTION_BLUETOOTH:
            found.add("bluetooth")
    return found


def z2m_present(hass: HomeAssistant) -> bool:
    """True when an mqtt entry is enabled and a Z2M bridge device exists."""
    if not radio_entry.present(hass, "mqtt"):
        return False
    registry = dr.async_get(hass)
    for device in device_registry_entries(registry):
        for ident in device.identifiers:
            if (
                isinstance(ident, (list, tuple))
                and len(ident) >= 2
                and ident[0] == "mqtt"
                and str(ident[1]).startswith(_Z2M_BRIDGE_ID_PREFIX)
            ):
                return True
    return False


def zha_present(hass: HomeAssistant) -> bool:
    """True when a zha entry is enabled."""
    return radio_entry.present(hass, "zha")


def backend_problem(hass: HomeAssistant, backend: str) -> str | None:
    """Why a device backend's radio cannot be read now, or None: its integration's entry decides.

    Takes the Zigbee backends and, as _resolve_radio_device names them, the matter and zwave_js domains.
    """
    return radio_entry.problem(hass, "mqtt" if backend == BACKEND_Z2M else backend)


def _require_backend(hass: HomeAssistant, backend: str) -> None:
    if (reason := backend_problem(hass, backend)) is not None:
        raise RadioError(reason)


def present_zigbee_backends(hass: HomeAssistant) -> list[str]:
    """The Zigbee backends currently present, in a stable order."""
    present = []
    if z2m_present(hass):
        present.append(BACKEND_Z2M)
    if zha_present(hass):
        present.append(BACKEND_ZHA)
    return present


def visible_zigbee_device_map(hass: HomeAssistant, accessible_entity_ids: set[str]) -> dict[str, str]:
    """Map ieee to device_id for every Zigbee device the access key can see.

    Visible means at least one entity is in the key's accessible set (the get_device rule).
    """

    ent_reg = er.async_get(hass)
    visible_device_ids: set[str] = set()
    for entity_id in accessible_entity_ids:
        entry = ent_reg.async_get(entity_id)
        if entry is not None and entry.device_id:
            visible_device_ids.add(entry.device_id)
    device_snapshot = device_registry_snapshot(hass)
    ieee_map: dict[str, str] = {}
    for device_id in visible_device_ids:
        device = device_snapshot.get(device_id)
        if device is None:
            continue
        detected = zigbee_backend_for_device(device)
        if detected is not None:
            ieee_map[detected[1]] = device_id
    return ieee_map


# ---------------------------------------------------------------------------
# Z2M MQTT plumbing. The two seams below are the module's only broker contact.
# ---------------------------------------------------------------------------


async def _mqtt_subscribe(hass: HomeAssistant, topic: str, msg_callback: Callable) -> Callable:
    """Subscribe to an MQTT topic via HA's public mqtt API and wait until the broker has it.

    Home Assistant batches new subscriptions and sends them a moment later, so a request
    published straight after subscribing could be answered before its reply topic is
    subscribed, and the reply lost. Returns unsubscribe.
    """
    require_component(hass, "mqtt")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components import mqtt

    done = asyncio.Event()
    stop_watching = mqtt.async_on_subscribe_done(hass, topic, 0, done.set)
    try:
        unsubscribe = await mqtt.async_subscribe(hass, topic, msg_callback)
        try:
            await asyncio.wait_for(done.wait(), MQTT_SUBSCRIBE_WAIT_SECONDS)
        except TimeoutError:
            # Not confirmed in time: carry on, as before; a reply may still arrive.
            _LOGGER.debug("MQTT subscription to %s not confirmed in time", topic)
        except BaseException:
            # Cancelled while waiting: the caller never gets the handle, so remove it here.
            unsubscribe()
            raise
    finally:
        stop_watching()
    return unsubscribe


async def _mqtt_publish(hass: HomeAssistant, topic: str, payload: str) -> None:
    """Publish an MQTT message via HA's public mqtt API."""
    require_component(hass, "mqtt")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components import mqtt

    await mqtt.async_publish(hass, topic, payload)


def _parse_json(raw: Any) -> Any:
    if isinstance(raw, (bytes, bytearray, str)):
        try:
            return json.loads(raw)
        except (ValueError, TypeError):
            return None
    return raw


async def async_z2m_request(
    hass: HomeAssistant,
    path: str,
    payload: dict[str, Any],
    *,
    timeout: float = Z2M_REQUEST_TIMEOUT_SECONDS,
    transaction: str | None = None,
) -> dict[str, Any]:
    """Run one Z2M bridge request and await its matched response.

    Subscribes before publishing and matches on a transaction id (``transaction``, or a fresh
    one). Raises RadioError on a Z2M error or unavailable broker, and TimeoutError for "no
    answer yet".
    """
    transaction = transaction or uuid.uuid4().hex[:12]
    future: asyncio.Future = hass.loop.create_future()

    @callback
    def _on_response(msg: Any) -> None:
        data = _parse_json(getattr(msg, "payload", None))
        if not isinstance(data, dict) or data.get("transaction") != transaction:
            return
        if not future.done():
            future.set_result(data)

    try:
        unsubscribe = await _mqtt_subscribe(
            hass, f"{Z2M_BASE_TOPIC}/bridge/response/{path}", _on_response
        )
    except Exception as exc:  # broker/integration unavailable
        raise RadioError(f"MQTT is not available: {exc}") from exc
    try:
        request = json.dumps({**payload, "transaction": transaction})
        try:
            await _mqtt_publish(hass, f"{Z2M_BASE_TOPIC}/bridge/request/{path}", request)
        except Exception as exc:  # broker/integration unavailable
            raise RadioError(f"MQTT publish failed: {exc}") from exc
        try:
            response = await asyncio.wait_for(future, timeout)
        except TimeoutError:
            raise Z2MRequestUnanswered(path) from None
    finally:
        unsubscribe()
    if response.get("status") != "ok":
        message = response.get("error") or "request failed"
        raise RadioError(f"Zigbee2MQTT rejected the {path} request: {message}")
    data = response.get("data")
    return data if isinstance(data, dict) else {}


async def async_z2m_retained(
    hass: HomeAssistant,
    topic_suffix: str,
    *,
    timeout: float = Z2M_RETAINED_READ_TIMEOUT_SECONDS,
) -> Any:
    """Read a retained Z2M bridge topic (<base>/<topic_suffix>); the first payload wins.

    Raises RadioError when nothing arrives.
    """
    future: asyncio.Future = hass.loop.create_future()

    @callback
    def _on_message(msg: Any) -> None:
        data = _parse_json(getattr(msg, "payload", None))
        if data is not None and not future.done():
            future.set_result(data)

    try:
        unsubscribe = await _mqtt_subscribe(hass, f"{Z2M_BASE_TOPIC}/{topic_suffix}", _on_message)
    except Exception as exc:
        raise RadioError(f"MQTT is not available: {exc}") from exc
    try:
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise RadioError(
                f"No data from Zigbee2MQTT on {topic_suffix}; is Zigbee2MQTT running?"
            ) from exc
    finally:
        unsubscribe()


# ---------------------------------------------------------------------------
# Projections. Allowlists only; _scalar() coerces backend-library types
# (zigpy EUI64 is a list-of-ints subclass that would JSON-render as a byte
# array) to plain strings.
# ---------------------------------------------------------------------------


def _scalar(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def _count(value: Any) -> Any:
    """A whole number ZHA may send as text (its neighbor LQI and depth); anything else as _scalar."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 6:
        return int(value)
    return _scalar(value)


def project_z2m_network(info: Any) -> dict[str, Any]:
    """Project a Z2M bridge/info payload to the safe network summary."""
    info = info if isinstance(info, dict) else {}
    coordinator = info.get("coordinator") or {}
    network = info.get("network") or {}
    projected = {
        "protocol": "zigbee",
        "backend": BACKEND_Z2M,
        "version": _scalar(info.get("version")),
        "coordinator": {
            "type": _scalar(coordinator.get("type")),
            "ieee": _scalar(coordinator.get("ieee_address")),
        },
        "channel": _scalar(network.get("channel")),
        "pan_id": _scalar(network.get("pan_id")),
        "extended_pan_id": _scalar(network.get("extended_pan_id")),
        "permit_join": _scalar(info.get("permit_join")),
    }
    if info.get("permit_join_end") is not None:
        projected["permit_join_end"] = _scalar(info.get("permit_join_end"))
    if info.get("restart_required"):
        projected["restart_required"] = True
    return projected


def project_zha_network(raw: Any) -> dict[str, Any]:
    """Project a zha/network/settings payload to the safe network summary.

    The source is a zigpy NetworkBackup, whose keys and stack secrets never appear here.
    """
    raw = raw if isinstance(raw, dict) else {}
    settings = raw.get("settings") or {}
    network_info = settings.get("network_info") or {}
    node_info = settings.get("node_info") or {}
    return {
        "protocol": "zigbee",
        "backend": BACKEND_ZHA,
        "radio_type": _scalar(raw.get("radio_type")),
        "channel": _scalar(network_info.get("channel")),
        "channel_mask": _scalar(network_info.get("channel_mask")),
        "pan_id": _scalar(network_info.get("pan_id")),
        "extended_pan_id": _scalar(network_info.get("extended_pan_id")),
        "nwk_update_id": _scalar(network_info.get("nwk_update_id")),
        "security_level": _scalar(network_info.get("security_level")),
        "coordinator": {
            "ieee": _scalar(node_info.get("ieee")),
            "nwk": _scalar(node_info.get("nwk")),
            "logical_type": _scalar(node_info.get("logical_type")),
        },
    }


def _topology_node_type(value: Any) -> str:
    """Normalize backend node types to Phoenix's three-value vocabulary."""
    compact = re.sub(r"[^a-z]", "", str(value).lower())
    if compact == "coordinator":
        return "coordinator"
    if compact == "router":
        return "router"
    return "end_device"


def _topology_relationship(value: Any) -> str | None:
    """Allowlist one Zigbee neighbor relationship without backend enum drift."""
    numeric = {0: "parent", 1: "child", 2: "sibling", 3: "other", 4: "previous_child"}
    if isinstance(value, int) and not isinstance(value, bool):
        return numeric.get(value)
    compact = re.sub(r"[^a-z]", "_", str(value).lower()).strip("_")
    aliases = {
        "parent": "parent",
        "child": "child",
        "sibling": "sibling",
        "none_of_the_above": "other",
        "other": "other",
        "previous_child": "previous_child",
    }
    return aliases.get(compact)


def project_zigbee_topology(
    backend: str,
    raw: Any,
    visible_ieee_map: dict[str, str],
) -> dict[str, Any]:
    """Project a raw topology to registry-scoped nodes and neighbor links.

    A caller sees only device registry ids in its entity scope plus one opaque coordinator
    node; other links are omitted. ``partial`` never says how many devices are hidden.
    """
    raw = raw if isinstance(raw, dict) else {}
    source_nodes = raw.get("nodes")
    source_links = raw.get("links")
    nodes = source_nodes if isinstance(source_nodes, list) else []
    links = source_links if isinstance(source_links, list) else []

    scoped = {str(ieee).lower(): device_id for ieee, device_id in visible_ieee_map.items()}
    refs: dict[str, str] = {}
    projected_nodes: list[dict[str, Any]] = []
    projected_device_ids: set[str] = set()
    partial = not isinstance(source_nodes, list) or not isinstance(source_links, list)
    coordinator_seen = False

    for item in nodes:
        if not isinstance(item, dict):
            partial = True
            continue
        ieee = item.get("ieeeAddr", item.get("ieee"))
        if not isinstance(ieee, str) or not ieee:
            partial = True
            continue
        ieee_key = ieee.lower()
        node_type = _topology_node_type(item.get("type", item.get("device_type")))
        if node_type == "coordinator":
            refs[ieee_key] = "coordinator"
            if not coordinator_seen:
                projected_nodes.append(
                    {"node_id": "coordinator", "kind": "coordinator", "type": "coordinator"}
                )
                coordinator_seen = True
            continue
        device_id = scoped.get(ieee_key)
        if device_id is None:
            partial = True
            continue
        refs[ieee_key] = device_id
        if device_id in projected_device_ids:
            partial = True
            continue
        projected_device_ids.add(device_id)
        projected_nodes.append(
            {"node_id": device_id, "kind": "device", "device_id": device_id, "type": node_type}
        )

    projected_nodes.sort(key=lambda item: (item["kind"] != "coordinator", item["node_id"]))
    if len(projected_nodes) > _ZIGBEE_TOPOLOGY_MAX_NODES:
        projected_nodes = projected_nodes[:_ZIGBEE_TOPOLOGY_MAX_NODES]
        partial = True
    allowed_refs = {item["node_id"] for item in projected_nodes}

    projected_links: list[dict[str, Any]] = []
    seen_links: set[tuple[str, str, int | None, str | None]] = set()
    for item in links:
        if not isinstance(item, dict):
            partial = True
            continue
        source_raw = item.get("source")
        target_raw = item.get("target")
        source_ieee = (
            source_raw.get("ieeeAddr") if isinstance(source_raw, dict)
            else item.get("sourceIeeeAddr", item.get("source_ieee"))
        )
        target_ieee = (
            target_raw.get("ieeeAddr") if isinstance(target_raw, dict)
            else item.get("targetIeeeAddr", item.get("target_ieee"))
        )
        if not isinstance(source_ieee, str) or not isinstance(target_ieee, str):
            partial = True
            continue
        source = refs.get(source_ieee.lower())
        target = refs.get(target_ieee.lower())
        if source is None or target is None or source not in allowed_refs or target not in allowed_refs:
            partial = True
            continue
        lqi_raw = item.get("lqi", item.get("linkquality"))
        if isinstance(lqi_raw, str) and lqi_raw.isascii() and lqi_raw.isdigit() and len(lqi_raw) <= 6:
            lqi_raw = int(lqi_raw)
        lqi = (
            lqi_raw
            if isinstance(lqi_raw, int) and not isinstance(lqi_raw, bool) and 0 <= lqi_raw <= 255
            else None
        )
        relationship = _topology_relationship(item.get("relationship"))
        key = (source, target, lqi, relationship)
        if key in seen_links:
            continue
        seen_links.add(key)
        link: dict[str, Any] = {"source": source, "target": target}
        if lqi is not None:
            link["lqi"] = lqi
        if relationship is not None:
            link["relationship"] = relationship
        projected_links.append(link)

    projected_links.sort(
        key=lambda item: (
            item["source"], item["target"], item.get("lqi", -1), item.get("relationship", "")
        )
    )
    if len(projected_links) > _ZIGBEE_TOPOLOGY_MAX_LINKS:
        projected_links = projected_links[:_ZIGBEE_TOPOLOGY_MAX_LINKS]
        partial = True
    return {
        "backend": backend,
        "nodes": projected_nodes,
        "links": projected_links,
        "node_count": len(projected_nodes),
        "link_count": len(projected_links),
        "partial": partial,
        "routes_included": False,
    }


def _bounded_expose_scalar(value: Any) -> Any:
    """Return one bounded JSON scalar from an expose definition, else None."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value if not isinstance(value, float) or math.isfinite(value) else None
    if isinstance(value, str):
        return value[:_Z2M_EXPOSE_MAX_STRING]
    return None


def _project_z2m_expose(
    raw: Any, *, depth: int, budget: list[int]
) -> dict[str, Any] | None:
    """Allowlist one Z2M expose object under a shared item budget."""
    if not isinstance(raw, dict) or depth > _Z2M_EXPOSE_MAX_DEPTH or budget[0] <= 0:
        return None
    budget[0] -= 1
    out: dict[str, Any] = {}
    for key in (
        "type",
        "name",
        "label",
        "property",
        "category",
        "access",
        "value_on",
        "value_off",
        "value_toggle",
        "value_min",
        "value_max",
        "value_step",
        "unit",
        "endpoint",
        "length_min",
        "length_max",
        "description",
    ):
        if key in raw:
            value = _bounded_expose_scalar(raw.get(key))
            if value is not None:
                out[key] = value

    values = raw.get("values")
    if isinstance(values, list):
        projected_values = []
        for value in values[:_Z2M_EXPOSE_MAX_VALUES]:
            scalar = _bounded_expose_scalar(value)
            if scalar is not None:
                projected_values.append(scalar)
        out["values"] = projected_values
        if len(values) > len(projected_values):
            out["values_truncated"] = True

    presets = raw.get("presets")
    if isinstance(presets, list):
        projected_presets = []
        for preset in presets[:_Z2M_EXPOSE_MAX_VALUES]:
            if not isinstance(preset, dict):
                continue
            item = {}
            for key in ("name", "value", "description"):
                if key in preset:
                    scalar = _bounded_expose_scalar(preset.get(key))
                    if scalar is not None:
                        item[key] = scalar
            if item:
                projected_presets.append(item)
        if projected_presets:
            out["presets"] = projected_presets
        if len(presets) > len(projected_presets):
            out["presets_truncated"] = True

    item_type = raw.get("item_type")
    if isinstance(item_type, dict):
        projected_item = _project_z2m_expose(
            item_type, depth=depth + 1, budget=budget
        )
        if projected_item is not None:
            out["item_type"] = projected_item
        else:
            out["item_type_truncated"] = True

    features = raw.get("features")
    if isinstance(features, list):
        projected_features = []
        for feature in features:
            projected = _project_z2m_expose(
                feature, depth=depth + 1, budget=budget
            )
            if projected is None:
                break
            projected_features.append(projected)
        out["features"] = projected_features
        out["features_total"] = len(features)
        if len(projected_features) < len(features):
            out["features_truncated"] = True
    return out or None


def project_z2m_expose_list(raw: Any) -> dict[str, Any]:
    """Return a bounded, recursively allowlisted Z2M expose list."""
    source = raw if isinstance(raw, list) else []
    budget = [_Z2M_EXPOSE_MAX_ITEMS]
    items = []
    for item in source:
        projected = _project_z2m_expose(item, depth=0, budget=budget)
        if projected is None:
            break
        items.append(projected)
    return {
        "items": items,
        "total": len(source),
        "truncated": len(items) < len(source),
    }


def _option_definition_map(entry: Any) -> dict[str, dict[str, Any]]:
    """Map converter option property names to their raw expose definitions."""
    entry = entry if isinstance(entry, dict) else {}
    definition = entry.get("definition")
    options = definition.get("options") if isinstance(definition, dict) else None
    result: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for item in options if isinstance(options, list) else []:
        if not isinstance(item, dict):
            continue
        prop = item.get("property")
        if not isinstance(prop, str) or not prop or len(prop) > 128:
            continue
        if prop in result:
            duplicates.add(prop)
        else:
            result[prop] = item
    for prop in duplicates:
        result.pop(prop, None)
    return result


def z2m_exposed_property_map(entry: Any) -> dict[str, dict[str, Any]]:
    """Map unique exposed property names to their raw leaf definitions.

    Repeated properties are omitted, since no endpoint can be proved for a direct read or
    write.
    """
    entry = entry if isinstance(entry, dict) else {}
    definition = entry.get("definition")
    exposes = definition.get("exposes") if isinstance(definition, dict) else None
    result: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    budget = [_Z2M_EXPOSE_MAX_ITEMS]
    overflow = [False]

    def _walk(items: Any, depth: int) -> None:
        if not isinstance(items, list):
            return
        if depth > _Z2M_EXPOSE_MAX_DEPTH or budget[0] <= 0:
            if items:
                overflow[0] = True
            return
        for item in items:
            if budget[0] <= 0:
                overflow[0] = True
                return
            if not isinstance(item, dict):
                continue
            budget[0] -= 1
            prop = item.get("property")
            if (
                isinstance(prop, str)
                and prop
                and len(prop) <= _Z2M_PROPERTY_MAX_NAME
                and item.get("type") in _Z2M_DIRECT_PROPERTY_TYPES
            ):
                if prop in result:
                    duplicates.add(prop)
                else:
                    result[prop] = item
            _walk(item.get("features"), depth + 1)

    _walk(exposes, 0)
    if overflow[0]:
        return {}
    for prop in duplicates:
        result.pop(prop, None)
    return result


def project_z2m_property_definition(schema: dict[str, Any]) -> dict[str, Any]:
    """Return the bounded allowlist projection for one exposed property."""
    return _project_z2m_expose(schema, depth=0, budget=[1]) or {}


def z2m_property_hash(property_name: str, value: Any) -> str:
    """Stable, type-preserving hash for one direct exposed-property value."""
    canonical = json.dumps(
        {"property": property_name, "value": value},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return keyed_hash(canonical.encode())


def validate_z2m_exposed_value(
    property_name: str, value: Any, schema: dict[str, Any]
) -> Any:
    """Validate one direct exposed-property value against its converter schema."""
    try:
        return _validate_option_value(value, schema, f"property {property_name!r}")
    except Z2MOptionValidationError as exc:
        raise Z2MPropertyValidationError(
            str(exc).replace("option type", "property type")
        ) from exc


def _z2m_device_topic(entry: Any) -> str:
    """Build the exact Z2M device topic from bridge/devices data only."""
    entry = entry if isinstance(entry, dict) else {}
    friendly_name = entry.get("friendly_name")
    if (
        not isinstance(friendly_name, str)
        or not friendly_name
        or len(friendly_name) > _Z2M_FRIENDLY_NAME_MAX_LENGTH
        or "\x00" in friendly_name
        or "+" in friendly_name
        or "#" in friendly_name
    ):
        raise RadioError("Zigbee2MQTT returned an unsafe device friendly name.")
    return f"{Z2M_BASE_TOPIC}/{friendly_name}"


def _normalize_option_value(value: Any, *, depth: int = 0) -> Any:
    """Normalize one current/requested option value to bounded JSON data."""
    if depth > _Z2M_OPTION_MAX_DEPTH:
        raise Z2MOptionValidationError("Option values may not be nested that deeply.")
    if value is None or isinstance(value, (str, bool, int, float)):
        if isinstance(value, str) and len(value) > _Z2M_OPTION_MAX_STRING:
            raise Z2MOptionValidationError("Option text is too long.")
        if isinstance(value, float) and not math.isfinite(value):
            raise Z2MOptionValidationError("Option numbers must be finite.")
        return value
    if isinstance(value, list):
        if len(value) > _Z2M_OPTION_MAX_CONTAINER_ITEMS:
            raise Z2MOptionValidationError("Option lists are too large.")
        return [_normalize_option_value(item, depth=depth + 1) for item in value]
    if isinstance(value, dict):
        if len(value) > _Z2M_OPTION_MAX_CONTAINER_ITEMS:
            raise Z2MOptionValidationError("Option objects are too large.")
        out = {}
        for key, item in value.items():
            if not isinstance(key, str) or not key or len(key) > 128:
                raise Z2MOptionValidationError("Option object keys must be short strings.")
            out[key] = _normalize_option_value(item, depth=depth + 1)
        return out
    raise Z2MOptionValidationError("Option values must be JSON-compatible.")


def z2m_options_hash(options: dict[str, Any]) -> str:
    """Stable content hash for the managed converter-option slice."""
    canonical = json.dumps(
        options, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return keyed_hash(canonical.encode())


def z2m_effective_device_options(
    info: Any, entry: Any, ieee: str
) -> dict[str, Any]:
    """Reconstruct Z2M Device.options and select converter-defined options.

    Merges config.device_options with the device's own block. Only definition.options
    properties are selected, so the rest of the bridge config stays out.
    """
    info = info if isinstance(info, dict) else {}
    config = info.get("config") if isinstance(info.get("config"), dict) else {}
    defaults = config.get("device_options")
    devices = config.get("devices")
    own = None
    if isinstance(devices, dict):
        own = devices.get(ieee)
        if own is None:
            own = next(
                (value for key, value in devices.items() if str(key).lower() == ieee.lower()),
                None,
            )
    merged = {
        **(defaults if isinstance(defaults, dict) else {}),
        **(own if isinstance(own, dict) else {}),
    }
    values = {}
    for prop in _option_definition_map(entry):
        if prop in merged:
            values[prop] = _normalize_option_value(merged[prop])
    return values


def _same_scalar(left: Any, right: Any) -> bool:
    """Strict scalar equality, avoiding True == 1 and False == 0."""
    return type(left) is type(right) and left == right


def _validate_option_value(value: Any, schema: dict[str, Any], path: str) -> Any:
    value = _normalize_option_value(value)
    kind = schema.get("type")
    if kind == "binary":
        if "value_on" not in schema or "value_off" not in schema:
            raise Z2MOptionValidationError(
                f"{path} has no usable binary value definition."
            )
        binary_allowed = [schema.get("value_on"), schema.get("value_off")]
        if not any(_same_scalar(value, candidate) for candidate in binary_allowed):
            raise Z2MOptionValidationError(
                f"{path} must equal the option's value_on or value_off value."
            )
        return value
    if kind == "enum":
        enum_allowed = schema.get("values")
        if not isinstance(enum_allowed, list) or not any(
            _same_scalar(value, candidate) for candidate in enum_allowed
        ):
            raise Z2MOptionValidationError(f"{path} is not one of the allowed values.")
        return value
    if kind == "numeric":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise Z2MOptionValidationError(f"{path} must be a number.")
        for field, relation in (("value_min", "minimum"), ("value_max", "maximum")):
            bound = schema.get(field)
            if isinstance(bound, (int, float)) and not isinstance(bound, bool):
                if field == "value_min" and value < bound:
                    raise Z2MOptionValidationError(f"{path} is below its {relation} of {bound}.")
                if field == "value_max" and value > bound:
                    raise Z2MOptionValidationError(f"{path} is above its {relation} of {bound}.")
        step = schema.get("value_step")
        if isinstance(step, (int, float)) and not isinstance(step, bool) and step > 0:
            origin = schema.get("value_min", 0)
            try:
                quotient = (Decimal(str(value)) - Decimal(str(origin))) / Decimal(str(step))
            except (InvalidOperation, ValueError):
                raise Z2MOptionValidationError(f"{path} does not match its numeric step.") from None
            if quotient != quotient.to_integral_value():
                raise Z2MOptionValidationError(f"{path} does not match its numeric step of {step}.")
        return value
    if kind == "text":
        if not isinstance(value, str):
            raise Z2MOptionValidationError(f"{path} must be text.")
        minimum, maximum = schema.get("length_min"), schema.get("length_max")
        if isinstance(minimum, int) and len(value) < minimum:
            raise Z2MOptionValidationError(
                f"{path} needs at least {minimum} characters."
            )
        if isinstance(maximum, int) and len(value) > maximum:
            raise Z2MOptionValidationError(
                f"{path} allows at most {maximum} characters."
            )
        return value
    if kind == "list":
        if not isinstance(value, list):
            raise Z2MOptionValidationError(f"{path} must be a list.")
        minimum, maximum = schema.get("length_min"), schema.get("length_max")
        if isinstance(minimum, int) and len(value) < minimum:
            raise Z2MOptionValidationError(f"{path} needs at least {minimum} items.")
        if isinstance(maximum, int) and len(value) > maximum:
            raise Z2MOptionValidationError(f"{path} allows at most {maximum} items.")
        item_schema = schema.get("item_type")
        if not isinstance(item_schema, dict):
            raise Z2MOptionValidationError(f"{path} has no usable item definition.")
        return [
            _validate_option_value(item, item_schema, f"{path}[{index}]")
            for index, item in enumerate(value)
        ]
    if kind == "composite":
        if not isinstance(value, dict) or not value:
            raise Z2MOptionValidationError(f"{path} must be a non-empty object.")
        features = schema.get("features")
        feature_map = {}
        for feature in features if isinstance(features, list) else []:
            if not isinstance(feature, dict):
                continue
            key = feature.get("property") or feature.get("name")
            if isinstance(key, str) and key and key not in feature_map:
                feature_map[key] = feature
        unknown = sorted(set(value) - set(feature_map))
        if unknown:
            raise Z2MOptionValidationError(
                f"{path} contains unknown fields: {', '.join(unknown)}."
            )
        return {
            key: _validate_option_value(item, feature_map[key], f"{path}.{key}")
            for key, item in value.items()
        }
    raise Z2MOptionValidationError(
        f"{path} uses unsupported option type {kind!r}."
    )


def validate_z2m_option_changes(entry: Any, changes: Any) -> dict[str, Any]:
    """Validate a non-empty partial converter-option update."""
    if not isinstance(changes, dict) or not changes:
        raise Z2MOptionValidationError("options must be a non-empty object.")
    if len(changes) > _Z2M_OPTION_MAX_CHANGES:
        raise Z2MOptionValidationError(
            f"options may change at most {_Z2M_OPTION_MAX_CHANGES} properties at once."
        )
    definitions = _option_definition_map(entry)
    unknown = sorted(
        str(key) for key in changes if not isinstance(key, str) or key not in definitions
    )
    if unknown:
        raise Z2MOptionValidationError(
            f"Unknown or ambiguous converter options: {', '.join(unknown)}."
        )
    return {
        key: _validate_option_value(value, definitions[key], f"options.{key}")
        for key, value in changes.items()
    }


def project_z2m_option_values(entry: Any, values: Any) -> dict[str, Any]:
    """Select and normalize converter-defined values from a Z2M options object."""
    if not isinstance(values, dict):
        raise Z2MOptionValidationError("Zigbee2MQTT returned no resulting options.")
    definitions = _option_definition_map(entry)
    return {
        key: _normalize_option_value(value)
        for key, value in values.items()
        if key in definitions
    }


async def async_read_z2m_exposed_property(
    hass: HomeAssistant,
    entry: dict[str, Any],
    property_name: str,
    schema: dict[str, Any],
    *,
    timeout: float = Z2M_RETAINED_READ_TIMEOUT_SECONDS,
) -> Any:
    """Read one allowlisted property over a device's exact state/get topics."""
    topic = _z2m_device_topic(entry)
    future: asyncio.Future = hass.loop.create_future()

    @callback
    def _on_state(msg: Any) -> None:
        payload = _parse_json(getattr(msg, "payload", None))
        if not isinstance(payload, dict) or property_name not in payload or future.done():
            return
        try:
            value = validate_z2m_exposed_value(
                property_name, payload[property_name], schema
            )
        except Z2MPropertyValidationError:
            return
        future.set_result(value)

    try:
        unsubscribe = await _mqtt_subscribe(hass, topic, _on_state)
    except Exception as exc:  # broker/integration unavailable
        raise RadioError(f"MQTT is not available: {exc}") from exc
    try:
        try:
            await _mqtt_publish(
                hass,
                f"{topic}/get",
                json.dumps({property_name: ""}, ensure_ascii=False),
            )
        except Exception as exc:
            raise RadioError(f"MQTT is not available: {exc}") from exc
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise RadioError(
                f"Zigbee2MQTT did not return property {property_name!r}."
            ) from exc
    finally:
        unsubscribe()


async def async_set_z2m_exposed_property(
    hass: HomeAssistant,
    entry: dict[str, Any],
    property_name: str,
    value: Any,
    schema: dict[str, Any],
    *,
    timeout: float = Z2M_REQUEST_TIMEOUT_SECONDS,
) -> Any:
    """Write and exactly confirm one allowlisted property on device state."""
    topic = _z2m_device_topic(entry)
    expected = validate_z2m_exposed_value(property_name, value, schema)
    future: asyncio.Future = hass.loop.create_future()

    @callback
    def _on_state(msg: Any) -> None:
        payload = _parse_json(getattr(msg, "payload", None))
        if not isinstance(payload, dict) or property_name not in payload or future.done():
            return
        try:
            observed = validate_z2m_exposed_value(
                property_name, payload[property_name], schema
            )
        except Z2MPropertyValidationError:
            return
        if z2m_property_hash(property_name, observed) == z2m_property_hash(
            property_name, expected
        ):
            future.set_result(observed)

    try:
        unsubscribe = await _mqtt_subscribe(hass, topic, _on_state)
    except Exception as exc:
        raise RadioError(f"MQTT is not available: {exc}") from exc
    try:
        try:
            await _mqtt_publish(
                hass,
                f"{topic}/set",
                json.dumps({property_name: expected}, ensure_ascii=False),
            )
        except Exception as exc:
            raise RadioError(f"MQTT is not available: {exc}") from exc
        try:
            return await asyncio.wait_for(future, timeout)
        except TimeoutError as exc:
            raise RadioError(
                "Timed out waiting for Zigbee2MQTT to confirm the property change. "
                "Read the property again before retrying because the device may have applied it."
            ) from exc
    finally:
        unsubscribe()


def _z2m_endpoint_id(value: Any, path: str) -> int:
    """Return one real Zigbee endpoint id from retained metadata or arguments."""
    if isinstance(value, str) and value.isascii() and value.isdigit() and len(value) <= 6:
        value = int(value)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 254:
        raise Z2MRadioConfigurationError(f"{path} must be an integer from 1 to 254.")
    return value


def _z2m_short_name(value: Any, path: str) -> str:
    """Validate a bounded Zigbee cluster or attribute name."""
    if (
        not isinstance(value, str)
        or not value
        or len(value) > _Z2M_RADIO_MAX_NAME
        or "\x00" in value
    ):
        raise Z2MRadioConfigurationError(f"{path} must be a short non-empty string.")
    return value


def _z2m_cluster_list(value: Any, path: str) -> list[str]:
    """Validate one bounded retained input/output cluster list."""
    if not isinstance(value, list) or len(value) > _Z2M_RADIO_MAX_CLUSTERS:
        raise Z2MRadioConfigurationError(f"{path} is missing or too large.")
    result: list[str] = []
    for index, item in enumerate(value):
        name = _z2m_short_name(item, f"{path}[{index}]")
        if name not in result:
            result.append(name)
    return result


def z2m_radio_configuration(entry: Any) -> dict[str, Any]:
    """Normalize the exact endpoint, binding and reporting slice of one Z2M device.

    Both the content-hash source and the mutation validator. Fails closed, not truncated, as a
    partial tree could hide a conflicting record.
    """
    entry = entry if isinstance(entry, dict) else {}
    raw_endpoints = entry.get("endpoints")
    if not isinstance(raw_endpoints, dict) or len(raw_endpoints) > _Z2M_RADIO_MAX_ENDPOINTS:
        raise Z2MRadioConfigurationError("Zigbee2MQTT endpoint metadata is missing or too large.")
    endpoints: list[dict[str, Any]] = []
    binding_count = 0
    reporting_count = 0
    seen_ids: set[int] = set()
    for raw_id, raw_endpoint in raw_endpoints.items():
        endpoint_id = _z2m_endpoint_id(raw_id, "endpoint")
        if endpoint_id in seen_ids or not isinstance(raw_endpoint, dict):
            raise Z2MRadioConfigurationError("Zigbee2MQTT endpoint metadata is ambiguous.")
        seen_ids.add(endpoint_id)
        raw_clusters = raw_endpoint.get("clusters")
        if not isinstance(raw_clusters, dict):
            raise Z2MRadioConfigurationError("Zigbee2MQTT cluster metadata is missing.")
        endpoint: dict[str, Any] = {
            "endpoint": endpoint_id,
            "input_clusters": _z2m_cluster_list(
                raw_clusters.get("input"), f"endpoint {endpoint_id} input clusters"
            ),
            "output_clusters": _z2m_cluster_list(
                raw_clusters.get("output"), f"endpoint {endpoint_id} output clusters"
            ),
            "bindings": [],
            "configured_reportings": [],
        }
        raw_name = raw_endpoint.get("name")
        if raw_name is not None:
            endpoint["name"] = _z2m_short_name(raw_name, f"endpoint {endpoint_id} name")

        raw_bindings = raw_endpoint.get("bindings")
        if not isinstance(raw_bindings, list):
            raise Z2MRadioConfigurationError("Zigbee2MQTT binding metadata is missing.")
        binding_count += len(raw_bindings)
        if binding_count > _Z2M_RADIO_MAX_BINDINGS:
            raise Z2MRadioConfigurationError("Zigbee2MQTT binding metadata is too large.")
        for index, raw_binding in enumerate(raw_bindings):
            if not isinstance(raw_binding, dict) or not isinstance(raw_binding.get("target"), dict):
                raise Z2MRadioConfigurationError("Zigbee2MQTT binding metadata is malformed.")
            cluster = _z2m_short_name(
                raw_binding.get("cluster"), f"endpoint {endpoint_id} binding {index} cluster"
            )
            raw_target = raw_binding["target"]
            target_type = raw_target.get("type")
            if target_type == "endpoint":
                ieee = raw_target.get("ieee_address")
                if not isinstance(ieee, str) or not ieee or len(ieee) > 32:
                    raise Z2MRadioConfigurationError("Zigbee2MQTT binding target is malformed.")
                target = {
                    "type": "endpoint",
                    "ieee_address": ieee.lower(),
                    "endpoint": _z2m_endpoint_id(
                        raw_target.get("endpoint"), "binding target endpoint"
                    ),
                }
            elif target_type == "group":
                group_id = raw_target.get("id")
                if isinstance(group_id, bool) or not isinstance(group_id, int) or not 1 <= group_id <= 65535:
                    raise Z2MRadioConfigurationError("Zigbee2MQTT binding group target is malformed.")
                target = {"type": "group", "id": group_id}
            else:
                raise Z2MRadioConfigurationError("Zigbee2MQTT binding target type is unknown.")
            endpoint["bindings"].append({"cluster": cluster, "target": target})

        raw_reportings = raw_endpoint.get("configured_reportings")
        if not isinstance(raw_reportings, list):
            raise Z2MRadioConfigurationError("Zigbee2MQTT reporting metadata is missing.")
        reporting_count += len(raw_reportings)
        if reporting_count > _Z2M_RADIO_MAX_REPORTINGS:
            raise Z2MRadioConfigurationError("Zigbee2MQTT reporting metadata is too large.")
        for index, raw_reporting in enumerate(raw_reportings):
            if not isinstance(raw_reporting, dict):
                raise Z2MRadioConfigurationError("Zigbee2MQTT reporting metadata is malformed.")
            attribute = raw_reporting.get("attribute")
            if isinstance(attribute, bool) or not isinstance(attribute, (str, int)):
                raise Z2MRadioConfigurationError("Zigbee2MQTT reporting attribute is malformed.")
            if isinstance(attribute, str):
                attribute = _z2m_short_name(
                    attribute, f"endpoint {endpoint_id} reporting {index} attribute"
                )
            elif not 0 <= attribute <= 65535:
                raise Z2MRadioConfigurationError("Zigbee2MQTT reporting attribute is out of range.")
            minimum = raw_reporting.get("minimum_report_interval")
            maximum = raw_reporting.get("maximum_report_interval")
            for field, value in (("minimum", minimum), ("maximum", maximum)):
                if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 65535:
                    raise Z2MRadioConfigurationError(
                        f"Zigbee2MQTT reporting {field} interval is malformed."
                    )
            reporting: dict[str, Any] = {
                "cluster": _z2m_short_name(
                    raw_reporting.get("cluster"), f"endpoint {endpoint_id} reporting {index} cluster"
                ),
                "attribute": attribute,
                "minimum_report_interval": minimum,
                "maximum_report_interval": maximum,
            }
            change = raw_reporting.get("reportable_change")
            if change is not None:
                if (
                    isinstance(change, bool)
                    or not isinstance(change, (int, float))
                    or not math.isfinite(change)
                    or change < 0
                ):
                    raise Z2MRadioConfigurationError("Zigbee2MQTT reportable change is malformed.")
                reporting["reportable_change"] = change
            endpoint["configured_reportings"].append(reporting)
        endpoint["bindings"].sort(
            key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":"))
        )
        endpoint["configured_reportings"].sort(
            key=lambda item: json.dumps(item, sort_keys=True, separators=(",", ":"))
        )
        endpoints.append(endpoint)
    endpoints.sort(key=lambda item: item["endpoint"])
    return {"endpoints": endpoints}


def z2m_radio_configuration_hash(configuration: dict[str, Any]) -> str:
    """Stable hash for a normalized endpoint/binding/reporting configuration."""
    canonical = json.dumps(
        configuration, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    return keyed_hash(canonical.encode())


def validate_zigbee_group_name(value: Any) -> str:
    """Validate a user-facing group name without accepting an MQTT topic."""
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > _ZIGBEE_GROUP_NAME_MAX_LENGTH
        or any(char in value for char in ("\x00", "/", "+", "#"))
    ):
        raise ZigbeeGroupConfigurationError(
            "name must be 1 to 128 characters with no surrounding whitespace or MQTT topic characters."
        )
    return value


def _zigbee_group_id(value: Any) -> int:
    """Validate a backend-provided Zigbee group id."""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 65535:
        raise ZigbeeGroupConfigurationError("Zigbee group id is malformed.")
    return value


def _zigbee_group_ieee(value: Any) -> str:
    """Bound one backend-provided IEEE address for internal resolution only."""
    if not isinstance(value, str) or not value or len(value) > 32 or "\x00" in value:
        raise ZigbeeGroupConfigurationError("Zigbee group member address is malformed.")
    return value.lower()


def _zigbee_group_members(raw: Any, *, zha: bool) -> list[dict[str, Any]]:
    """Normalize one bounded backend member list."""
    if not isinstance(raw, list) or len(raw) > _ZIGBEE_GROUP_MAX_MEMBERS:
        raise ZigbeeGroupConfigurationError("Zigbee group members are missing or too large.")
    members: list[dict[str, Any]] = []
    seen: set[tuple[str, int]] = set()
    for item in raw:
        if not isinstance(item, dict):
            raise ZigbeeGroupConfigurationError("Zigbee group member is malformed.")
        if zha:
            device = item.get("device")
            ieee = device.get("ieee") if isinstance(device, dict) else None
            endpoint = item.get("endpoint_id")
        else:
            ieee = item.get("ieee_address")
            endpoint = item.get("endpoint")
        key = (
            _zigbee_group_ieee(ieee),
            _z2m_endpoint_id(endpoint, "Zigbee group member endpoint"),
        )
        if key in seen:
            raise ZigbeeGroupConfigurationError("Zigbee group contains a duplicate member.")
        seen.add(key)
        members.append({"ieee": key[0], "endpoint": key[1]})
    members.sort(key=lambda item: (item["ieee"], item["endpoint"]))
    return members


def normalize_z2m_group(raw: Any) -> dict[str, Any]:
    """Normalize the complete Z2M group slice used for CAS and mutation."""
    if not isinstance(raw, dict):
        raise ZigbeeGroupConfigurationError("Zigbee2MQTT group is malformed.")
    scenes = raw.get("scenes")
    if not isinstance(scenes, list) or len(scenes) > _ZIGBEE_GROUP_MAX_SCENES:
        raise ZigbeeGroupConfigurationError("Zigbee2MQTT group scenes are missing or too large.")
    normalized_scenes: list[dict[str, Any]] = []
    for scene in scenes:
        if not isinstance(scene, dict):
            raise ZigbeeGroupConfigurationError("Zigbee2MQTT group scene is malformed.")
        scene_id = scene.get("id")
        scene_name = scene.get("name")
        if (
            isinstance(scene_id, bool)
            or not isinstance(scene_id, int)
            or not 0 <= scene_id <= 255
            or not isinstance(scene_name, str)
            or len(scene_name) > _ZIGBEE_GROUP_NAME_MAX_LENGTH
            or "\x00" in scene_name
        ):
            raise ZigbeeGroupConfigurationError("Zigbee2MQTT group scene is malformed.")
        normalized_scenes.append({"id": scene_id, "name": scene_name})
    normalized_scenes.sort(key=lambda item: (item["id"], item["name"]))
    return {
        "id": _zigbee_group_id(raw.get("id")),
        "name": validate_zigbee_group_name(raw.get("friendly_name")),
        "members": _zigbee_group_members(raw.get("members"), zha=False),
        "scenes": normalized_scenes,
    }


def normalize_zha_group(raw: Any) -> dict[str, Any]:
    """Normalize the complete ZHA group slice used for CAS and mutation."""
    if not isinstance(raw, dict):
        raise ZigbeeGroupConfigurationError("ZHA group is malformed.")
    members = _zigbee_group_members(raw.get("members"), zha=True)
    entity_ids: set[str] = set()
    for item in raw.get("members", []):
        entities = item.get("entities") if isinstance(item, dict) else None
        if not isinstance(entities, list) or len(entities) > _ZIGBEE_GROUP_MAX_ENTITY_IDS:
            raise ZigbeeGroupConfigurationError("ZHA group entity metadata is malformed or too large.")
        for entity in entities:
            entity_id = entity.get("entity_id") if isinstance(entity, dict) else None
            if (
                not isinstance(entity_id, str)
                or not entity_id
                or len(entity_id) > 255
                or "\x00" in entity_id
            ):
                raise ZigbeeGroupConfigurationError("ZHA group entity metadata is malformed.")
            entity_ids.add(entity_id)
            if len(entity_ids) > _ZIGBEE_GROUP_MAX_ENTITY_IDS:
                raise ZigbeeGroupConfigurationError("ZHA group has too many entity anchors.")
    return {
        "id": _zigbee_group_id(raw.get("group_id")),
        "name": validate_zigbee_group_name(raw.get("name")),
        "members": members,
        "scenes": [],
        "entity_ids": sorted(entity_ids),
    }


def zigbee_group_hash(backend: str, configuration: dict[str, Any]) -> str:
    """Return a stable full-state hash without exposing radio identifiers."""
    canonical = json.dumps(
        {
            "backend": backend,
            "id": configuration.get("id"),
            "name": configuration.get("name"),
            "members": configuration.get("members"),
            "scenes": configuration.get("scenes"),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return keyed_hash(canonical.encode())


def normalize_zigbee_groups(backend: str, raw: Any) -> list[dict[str, Any]]:
    """Normalize a bounded full group list from one backend."""
    if not isinstance(raw, list) or len(raw) > _ZIGBEE_GROUP_MAX_GROUPS:
        raise ZigbeeGroupConfigurationError("Zigbee group list is missing or too large.")
    if backend == BACKEND_Z2M:
        normalizer = normalize_z2m_group
    elif backend == BACKEND_ZHA:
        normalizer = normalize_zha_group
    else:
        raise ZigbeeGroupConfigurationError(f"Unknown Zigbee backend: {backend}")
    groups = [normalizer(item) for item in raw]
    ids = [item["id"] for item in groups]
    names = [item["name"] for item in groups]
    if len(ids) != len(set(ids)) or len(names) != len(set(names)):
        raise ZigbeeGroupConfigurationError("Zigbee group list contains duplicate identities.")
    groups.sort(key=lambda item: item["id"])
    return groups


def project_z2m_radio_configuration(
    entry: Any,
    *,
    visible_ieee_map: dict[str, str],
    coordinator_ieee: str | None = None,
) -> dict[str, Any]:
    """Scope-project endpoints without exposing inaccessible IEEE addresses."""
    try:
        configuration = z2m_radio_configuration(entry)
    except Z2MRadioConfigurationError:
        return {
            "status": "unavailable",
            "reason": "unsafe_or_unsupported_metadata",
        }
    projected = json.loads(json.dumps(configuration))
    visible = {key.lower(): value for key, value in visible_ieee_map.items()}
    coordinator = coordinator_ieee.lower() if isinstance(coordinator_ieee, str) else None
    for endpoint in projected["endpoints"]:
        for binding in endpoint["bindings"]:
            target = binding["target"]
            if target.get("type") == "group":
                binding["target"] = {"kind": "group"}
                continue
            ieee = str(target.get("ieee_address", "")).lower()
            target_endpoint = target.get("endpoint")
            if coordinator and ieee == coordinator:
                binding["target"] = {
                    "kind": "coordinator",
                    "endpoint": target_endpoint,
                }
            elif ieee in visible:
                binding["target"] = {
                    "kind": "device",
                    "device_id": visible[ieee],
                    "endpoint": target_endpoint,
                }
            else:
                binding["target"] = {"kind": "redacted_device"}
    return {
        "status": "available",
        **projected,
        "content_hash": z2m_radio_configuration_hash(configuration),
    }


def _z2m_configuration_endpoint(
    configuration: dict[str, Any], endpoint_id: int
) -> dict[str, Any]:
    endpoint = next(
        (item for item in configuration.get("endpoints", []) if item.get("endpoint") == endpoint_id),
        None,
    )
    if endpoint is None:
        raise Z2MRadioConfigurationError(f"Device does not have endpoint {endpoint_id}.")
    return endpoint


def validate_z2m_binding(
    source_entry: Any,
    target_entry: Any,
    *,
    target_ieee: str,
    source_endpoint: Any,
    target_endpoint: Any,
    clusters: Any,
    operation: str,
) -> tuple[int, int, tuple[str, ...], dict[str, Any], dict[str, Any]]:
    """Validate one exact device-to-device binding change against both devices."""
    if operation not in {"bind", "unbind"}:
        raise Z2MRadioConfigurationError("operation must be bind or unbind.")
    source_endpoint_id = _z2m_endpoint_id(source_endpoint, "source_endpoint")
    target_endpoint_id = _z2m_endpoint_id(target_endpoint, "target_endpoint")
    if (
        not isinstance(clusters, list)
        or not clusters
        or len(clusters) > _Z2M_RADIO_MAX_REQUEST_CLUSTERS
    ):
        raise Z2MRadioConfigurationError(
            f"clusters must contain 1 to {_Z2M_RADIO_MAX_REQUEST_CLUSTERS} names."
        )
    requested: list[str] = []
    for index, raw_cluster in enumerate(clusters):
        cluster = _z2m_short_name(raw_cluster, f"clusters[{index}]")
        if cluster in requested:
            raise Z2MRadioConfigurationError("clusters must not contain duplicates.")
        requested.append(cluster)
    source_configuration = z2m_radio_configuration(source_entry)
    target_configuration = z2m_radio_configuration(target_entry)
    source = _z2m_configuration_endpoint(source_configuration, source_endpoint_id)
    target = _z2m_configuration_endpoint(target_configuration, target_endpoint_id)
    allowed = set(source["output_clusters"]) & set(target["input_clusters"])
    unsupported = sorted(set(requested) - allowed)
    if unsupported:
        raise Z2MRadioConfigurationError(
            "Clusters are not source-output/target-input compatible: " + ", ".join(unsupported) + "."
        )
    target_ieee = target_ieee.lower()
    present = {
        item["cluster"]
        for item in source["bindings"]
        if item["target"].get("type") == "endpoint"
        and item["target"].get("ieee_address") == target_ieee
        and item["target"].get("endpoint") == target_endpoint_id
    }
    if operation == "bind" and present & set(requested):
        raise Z2MRadioConfigurationError("One or more requested bindings already exist.")
    if operation == "unbind" and set(requested) - present:
        raise Z2MRadioConfigurationError("One or more requested bindings do not exist.")
    return (
        source_endpoint_id,
        target_endpoint_id,
        tuple(requested),
        source_configuration,
        target_configuration,
    )


def validate_z2m_reporting(
    entry: Any,
    *,
    endpoint: Any,
    cluster: Any,
    attribute: Any,
    minimum_report_interval: Any,
    maximum_report_interval: Any,
    reportable_change: Any,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate one reporting configuration against retained endpoint metadata."""
    endpoint_id = _z2m_endpoint_id(endpoint, "endpoint")
    cluster_name = _z2m_short_name(cluster, "cluster")
    # Zigbee2MQTT lists a configured attribute by its name whichever form the request used, and
    # refuses an id it has no name for, so only a name can be confirmed.
    if not isinstance(attribute, str):
        raise Z2MRadioConfigurationError(
            "attribute must be the Zigbee attribute's name, such as currentLevel; numeric IDs are not accepted."
        )
    attribute = _z2m_short_name(attribute, "attribute")
    for name, value in (
        ("minimum_report_interval", minimum_report_interval),
        ("maximum_report_interval", maximum_report_interval),
    ):
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 65535:
            raise Z2MRadioConfigurationError(f"{name} must be an integer from 0 to 65535.")
    if minimum_report_interval > maximum_report_interval and maximum_report_interval != Z2M_REPORTING_OFF_INTERVAL:
        raise Z2MRadioConfigurationError(
            "minimum_report_interval cannot exceed maximum_report_interval."
        )
    if reportable_change is not None and (
        isinstance(reportable_change, bool)
        or not isinstance(reportable_change, (int, float))
        or not math.isfinite(reportable_change)
        or reportable_change < 0
    ):
        raise Z2MRadioConfigurationError("reportable_change must be a finite non-negative number.")
    configuration = z2m_radio_configuration(entry)
    endpoint_config = _z2m_configuration_endpoint(configuration, endpoint_id)
    if cluster_name not in endpoint_config["input_clusters"]:
        raise Z2MRadioConfigurationError(
            "cluster must be listed as an input cluster on the selected endpoint."
        )
    desired: dict[str, Any] = {
        "cluster": cluster_name,
        "attribute": attribute,
        "minimum_report_interval": minimum_report_interval,
        "maximum_report_interval": maximum_report_interval,
    }
    if reportable_change is not None:
        desired["reportable_change"] = reportable_change
    existing = next(
        (
            item
            for item in endpoint_config["configured_reportings"]
            if item["cluster"] == cluster_name and item["attribute"] == attribute
        ),
        None,
    )
    if existing == desired:
        raise Z2MRadioConfigurationError("The requested reporting configuration is already current.")
    return configuration, {"endpoint": endpoint_id, **desired}


def project_z2m_device(
    entry: Any,
    *,
    current_options: dict[str, Any] | None = None,
    visible_ieee_map: dict[str, str] | None = None,
    coordinator_ieee: str | None = None,
) -> dict[str, Any]:
    """Project one bridge/devices entry to the safe per-device view.

    Z2M has no per-device neighbor data without a whole-network map scan, so
    the view carries interview, definition, option and endpoint metadata only.
    """
    entry = entry if isinstance(entry, dict) else {}
    definition = (
        entry.get("definition")
        if isinstance(entry.get("definition"), dict)
        else {}
    )
    projected = {
        "protocol": "zigbee",
        "backend": BACKEND_Z2M,
        "ieee": _scalar(entry.get("ieee_address")),
        "friendly_name": _scalar(entry.get("friendly_name")),
        "type": _scalar(entry.get("type")),
        "network_address": _scalar(entry.get("network_address")),
        "power_source": _scalar(entry.get("power_source")),
        "supported": _scalar(entry.get("supported")),
        "disabled": _scalar(entry.get("disabled")),
        "model": _scalar(definition.get("model")),
        "vendor": _scalar(definition.get("vendor")),
        "description": _scalar(definition.get("description")),
    }
    # Z2M spells interview state differently across versions.
    for key in ("interview_state", "interview_completed", "interviewing"):
        if entry.get(key) is not None:
            projected[key] = _scalar(entry.get(key))
    projected["exposes"] = project_z2m_expose_list(definition.get("exposes"))
    values = current_options if isinstance(current_options, dict) else {}
    projected["options"] = {
        "definitions": project_z2m_expose_list(definition.get("options")),
        "values": values,
        "content_hash": z2m_options_hash(values),
    }
    projected["radio_configuration"] = project_z2m_radio_configuration(
        entry,
        visible_ieee_map=visible_ieee_map or {},
        coordinator_ieee=coordinator_ieee,
    )
    return projected


def project_zha_device(
    raw: Any,
    *,
    accessible_entity_ids: set[str],
    visible_ieee_map: dict[str, str],
    pass_through: bool,
) -> dict[str, Any]:
    """Project a zha/device payload to the scoped per-device view.
    Entities are filtered to the key's set. Neighbor metrics pass, but ieee and nwk become
    "<redacted>" unless the neighbor is visible, when its device_id is added. Routes are
    omitted, being uncheckable. Pass-through sees everything.
    """
    raw = raw if isinstance(raw, dict) else {}
    projected = {
        "protocol": "zigbee",
        "backend": BACKEND_ZHA,
        "ieee": _scalar(raw.get("ieee")),
        "nwk": _scalar(raw.get("nwk")),
        "name": _scalar(raw.get("name")),
        "manufacturer": _scalar(raw.get("manufacturer")),
        "model": _scalar(raw.get("model")),
        "quirk_applied": _scalar(raw.get("quirk_applied")),
        "power_source": _scalar(raw.get("power_source")),
        "lqi": _scalar(raw.get("lqi")),
        "rssi": _scalar(raw.get("rssi")),
        "last_seen": _scalar(raw.get("last_seen")),
        "available": _scalar(raw.get("available")),
        "device_type": _scalar(raw.get("device_type")),
    }
    entities = []
    for item in raw.get("entities") or []:
        entity_id = (item or {}).get("entity_id") if isinstance(item, dict) else None
        if entity_id in accessible_entity_ids:
            entities.append({"entity_id": entity_id, "name": _scalar(item.get("name"))})
    projected["entities"] = entities
    neighbors = []
    for item in raw.get("neighbors") or []:
        if not isinstance(item, dict):
            continue
        neighbor: dict[str, Any] = {
            "lqi": _count(item.get("lqi")),
            "depth": _count(item.get("depth")),
            "relationship": _scalar(item.get("relationship")),
            "device_type": _scalar(item.get("device_type")),
        }
        ieee = _scalar(item.get("ieee"))
        if pass_through:
            neighbor["ieee"] = ieee
            neighbor["nwk"] = _scalar(item.get("nwk"))
        elif isinstance(ieee, str) and ieee in visible_ieee_map:
            neighbor["ieee"] = ieee
            neighbor["nwk"] = _scalar(item.get("nwk"))
            neighbor["device_id"] = visible_ieee_map[ieee]
        else:
            neighbor["ieee"] = "<redacted>"
            neighbor["nwk"] = "<redacted>"
        neighbors.append(neighbor)
    projected["neighbors"] = neighbors
    return projected


# ---------------------------------------------------------------------------
# Ops. Each raises RadioError on backend unavailability or a backend-reported
# failure; TimeoutError and HomeAssistantError from service calls propagate so
# the executors can apply their precedented handling (partial success, generic
# denial).
# ---------------------------------------------------------------------------


async def async_radio_networks(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Read and project every present radio network. Absent backends are omitted."""
    networks: list[dict[str, Any]] = []
    if z2m_present(hass):
        try:
            _require_backend(hass, BACKEND_Z2M)
            info = await async_z2m_retained(hass, "bridge/info")
            networks.append(project_z2m_network(info))
        except RadioError as exc:
            networks.append(
                {"protocol": "zigbee", "backend": BACKEND_Z2M, "error": str(exc)}
            )
    if zha_present(hass):
        try:
            _require_backend(hass, BACKEND_ZHA)
            raw = await async_ws_command(hass, "zha/network/settings", {})
            networks.append(project_zha_network(raw))
        except (RadioError, WsDispatchError) as exc:
            networks.append(
                {"protocol": "zigbee", "backend": BACKEND_ZHA, "error": str(exc)}
            )
    return networks


async def async_z2m_device_entry(hass: HomeAssistant, ieee: str) -> dict[str, Any] | None:
    """Find one device's entry in the retained bridge/devices list, or None."""
    devices = await async_z2m_retained(hass, "bridge/devices")
    if not isinstance(devices, list):
        raise RadioError("Unexpected Zigbee2MQTT device list payload.")
    for entry in devices:
        if (
            isinstance(entry, dict)
            and str(entry.get("ieee_address")).lower() == ieee.lower()
        ):
            return entry
    return None


async def async_z2m_device_snapshot_with_info(
    hass: HomeAssistant, ieee: str
) -> tuple[dict[str, Any] | None, dict[str, Any], str, dict[str, Any]]:
    """Read one Z2M device, effective options, hash, and the source info."""
    devices, info = await asyncio.gather(
        async_z2m_retained(hass, "bridge/devices"),
        async_z2m_retained(hass, "bridge/info"),
    )
    if not isinstance(devices, list):
        raise RadioError("Unexpected Zigbee2MQTT device list payload.")
    entry = next(
        (
            item
            for item in devices
            if isinstance(item, dict)
            and str(item.get("ieee_address")).lower() == ieee.lower()
        ),
        None,
    )
    if entry is None:
        return None, {}, z2m_options_hash({}), info if isinstance(info, dict) else {}
    try:
        options = z2m_effective_device_options(info, entry, ieee)
    except Z2MOptionValidationError as exc:
        raise RadioError(f"Unsafe Zigbee2MQTT option payload: {exc}") from exc
    return entry, options, z2m_options_hash(options), info if isinstance(info, dict) else {}


async def async_z2m_device_snapshot(
    hass: HomeAssistant, ieee: str
) -> tuple[dict[str, Any] | None, dict[str, Any], str]:
    """Read one Z2M device plus its effective converter options and hash."""
    entry, options, content_hash, _info = await async_z2m_device_snapshot_with_info(
        hass, ieee
    )
    return entry, options, content_hash


async def async_confirm_z2m_device_options(
    hass: HomeAssistant,
    ieee: str,
    expected: dict[str, Any],
    *,
    timeout: float = Z2M_RETAINED_READ_TIMEOUT_SECONDS,
) -> tuple[dict[str, Any], dict[str, Any], str, bool]:
    """Confirm requested options from retained state after a missing response.

    A bounded fallback for a persisted write whose response was lost. Only an exact,
    type-preserving match of every requested option counts as success.
    """
    deadline = hass.loop.time() + timeout
    expected_hash = z2m_options_hash(expected)
    while True:
        remaining = deadline - hass.loop.time()
        if remaining <= 0:
            raise TimeoutError
        async with asyncio.timeout(remaining):
            entry, current, current_hash, info = (
                await async_z2m_device_snapshot_with_info(hass, ieee)
            )
        if entry is None:
            raise RadioError("Device is no longer on the Zigbee network.")
        if all(key in current for key in expected):
            requested_slice = {key: current[key] for key in expected}
            if z2m_options_hash(requested_slice) == expected_hash:
                restart_required = bool(info.get("restart_required"))
                return entry, current, current_hash, restart_required
        remaining = deadline - hass.loop.time()
        if remaining <= 0:
            raise TimeoutError
        await asyncio.sleep(min(0.25, remaining))


async def async_zha_device_info(hass: HomeAssistant, ieee: str) -> dict[str, Any]:
    """Read one device's zha_device_info via the zha/device WS command."""
    try:
        raw = await async_ws_command(hass, "zha/device", {"ieee": ieee})
    except WsDispatchError as exc:
        raise RadioError(str(exc)) from exc
    return raw if isinstance(raw, dict) else {}


@dataclass
class _LateMap:
    """The last raw map Zigbee2MQTT answered after a scan stopped waiting for it."""

    event: asyncio.Event
    value: dict[str, Any] | None = None
    at: datetime | None = None


_LATE_MAP_KEY = "phoenix_mcp_z2m_late_map"


def _late_map(hass: HomeAssistant) -> _LateMap:
    late = hass.data.get(_LATE_MAP_KEY)
    if not isinstance(late, _LateMap):
        late = hass.data[_LATE_MAP_KEY] = _LateMap(asyncio.Event())
    return late


async def async_scan_z2m_topology(hass: HomeAssistant) -> dict[str, Any]:
    """Run Zigbee2MQTT's raw neighbor scan without requesting route tables.

    A catcher listens from before the request until well after its timeout, so a large mesh's
    map that Zigbee2MQTT finishes late is kept (see :func:`async_z2m_late_networkmap`) with no
    moment in which it could pass unheard.
    """
    late = _late_map(hass)
    transaction = uuid.uuid4().hex[:12]

    @callback
    def _catch(msg: Any) -> None:
        # Zigbee2MQTT never retains a response, so a retained one was put there by someone else;
        # an answer to another request names that request's transaction.
        if getattr(msg, "retain", False):
            return
        answer = _parse_json(getattr(msg, "payload", None))
        if not isinstance(answer, dict) or answer.get("transaction", transaction) != transaction:
            return
        if answer.get("status") == "ok":
            if (raw := _raw_networkmap(answer.get("data"))) is not None:
                late.value, late.at = raw, utcnow()
                late.event.set()

    try:
        unsubscribe = await _mqtt_subscribe(hass, f"{Z2M_BASE_TOPIC}/bridge/response/networkmap", _catch)
    except Exception as exc:  # broker/integration unavailable
        raise RadioError(f"MQTT is not available: {exc}") from exc
    try:
        data = await async_z2m_request(
            hass,
            "networkmap",
            {"type": "raw", "routes": False},
            timeout=ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
            transaction=transaction,
        )
    except TimeoutError:
        hass.loop.call_later(ZIGBEE_TOPOLOGY_LATE_SECONDS, unsubscribe)
        raise
    except BaseException:
        unsubscribe()
        raise
    unsubscribe()
    value = data.get("value") if isinstance(data, dict) else None
    if (
        data.get("type") != "raw"
        or data.get("routes") is not False
        or not isinstance(value, dict)
        or not isinstance(value.get("nodes"), list)
        or not isinstance(value.get("links"), list)
    ):
        raise RadioError("Zigbee2MQTT returned an unsafe topology response.")
    return value


def _raw_networkmap(data: Any) -> dict[str, Any] | None:
    """The raw map in one networkmap response's data, or None when it is not one."""
    value = data.get("value") if isinstance(data, dict) else None
    if (
        not isinstance(data, dict)
        or data.get("type") != "raw"
        or data.get("routes") is not False
        or not isinstance(value, dict)
        or not isinstance(value.get("nodes"), list)
        or not isinstance(value.get("links"), list)
    ):
        return None
    return value


async def async_z2m_late_networkmap(
    hass: HomeAssistant, timeout: float, since: datetime,
) -> dict[str, Any] | None:
    """The raw map Zigbee2MQTT finished after ``since``, once a scan stopped waiting for it, or None.

    The scan's own catcher keeps it; this waits up to ``timeout`` for one that has not arrived yet.
    The returned IEEE values must pass through :func:`project_zigbee_topology`.
    """
    late = _late_map(hass)
    loop = hass.loop
    deadline = loop.time() + timeout
    while True:
        # Cleared before the check, so a map arriving in between still wakes the wait below.
        late.event.clear()
        if late.value is not None and late.at is not None and late.at >= since:
            return late.value
        remaining = deadline - loop.time()
        if remaining <= 0:
            return None
        try:
            await asyncio.wait_for(late.event.wait(), remaining)
        except TimeoutError:
            return None


def _zha_device_type(device: Any, coordinator: Any) -> str:
    if device is coordinator:
        return "Coordinator"
    node_desc = getattr(device, "node_desc", None)
    if bool(getattr(node_desc, "is_router", False)):
        return "Router"
    return "EndDevice"


def _get_zha_gateway(hass: HomeAssistant) -> Any:
    """Resolve the live ZHA gateway behind one narrow, testable HA seam."""
    require_component(hass, "zha")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.zha.helpers import get_zha_gateway

    return get_zha_gateway(hass)


def _zha_devices(app: Any, visible_ieees: set[str]) -> tuple[Any, list[Any], list[Any]]:
    """The coordinator, the visible devices, and those whose neighbor tables a scan reads."""
    coordinator = getattr(app, "_device", None)
    visible = {ieee.lower() for ieee in visible_ieees}
    scoped_devices = [
        device
        for device in list(app.devices.values())
        if str(getattr(device, "ieee", "")).lower() in visible
    ]
    scan_devices = [
        device
        for device in scoped_devices
        if bool(getattr(getattr(device, "node_desc", None), "is_router", False))
        or device is coordinator
    ]
    return coordinator, scoped_devices, scan_devices


def _zha_topology_snapshot(
    topology: Any, coordinator: Any, scoped_devices: list[Any], scan_devices: list[Any]
) -> dict[str, Any]:
    """Nodes and neighbor links from zigpy's neighbor tables as they stand."""
    nodes: list[dict[str, Any]] = []
    if coordinator is not None:
        nodes.append({"ieeeAddr": str(coordinator.ieee), "type": "Coordinator"})
    nodes.extend(
        {
            "ieeeAddr": str(device.ieee),
            "type": _zha_device_type(device, coordinator),
        }
        for device in scoped_devices
        if device is not coordinator
    )

    links: list[dict[str, Any]] = []
    for device in scan_devices:
        target_ieee = str(device.ieee)
        for neighbor in topology.neighbors.get(device.ieee, []):
            links.append(
                {
                    "source": {"ieeeAddr": str(getattr(neighbor, "ieee", ""))},
                    "target": {"ieeeAddr": target_ieee},
                    "lqi": _scalar(getattr(neighbor, "lqi", None)),
                    "relationship": _scalar(
                        getattr(
                            getattr(neighbor, "relationship", None),
                            "name",
                            getattr(neighbor, "relationship", None),
                        )
                    ),
                }
            )
            neighbor_ieee = str(getattr(neighbor, "ieee", ""))
            if neighbor_ieee and not any(
                item["ieeeAddr"].lower() == neighbor_ieee.lower() for item in nodes
            ):
                nodes.append(
                    {
                        "ieeeAddr": neighbor_ieee,
                        "type": _scalar(
                            getattr(
                                getattr(neighbor, "device_type", None),
                                "name",
                                getattr(neighbor, "device_type", "EndDevice"),
                            )
                        ),
                    }
                )
    return {"nodes": nodes, "links": links}


async def async_scan_zha_topology(
    hass: HomeAssistant, visible_ieees: set[str]
) -> dict[str, Any]:
    """Scan only key-visible ZHA routers and return an internal raw map.

    Uses zigpy directly, as ZHA's websocket update has no result. The returned IEEE values
    must pass through :func:`project_zigbee_topology`.
    """
    try:
        gateway = _get_zha_gateway(hass)
        app = gateway.application_controller
        topology = app.topology
        coordinator, scoped_devices, scan_devices = _zha_devices(app, visible_ieees)
        await asyncio.wait_for(
            topology.scan(devices=scan_devices),
            ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
        )
    except TimeoutError:
        raise
    except Exception as exc:  # HA/zigpy internals vary by release
        raise RadioError(f"ZHA topology scan failed: {exc}") from exc
    return _zha_topology_snapshot(topology, coordinator, scoped_devices, scan_devices)


def zha_cached_topology(hass: HomeAssistant, visible_ieees: set[str]) -> dict[str, Any]:
    """ZHA's neighbor tables from its own last scan, read without scanning the mesh again.

    zigpy rescans on its own schedule, so this costs the mesh nothing. The returned IEEE
    values must pass through :func:`project_zigbee_topology`.
    """
    try:
        app = _get_zha_gateway(hass).application_controller
        coordinator, scoped_devices, scan_devices = _zha_devices(app, visible_ieees)
        return _zha_topology_snapshot(app.topology, coordinator, scoped_devices, scan_devices)
    except Exception as exc:  # HA/zigpy internals vary by release
        raise RadioError(f"ZHA neighbor tables could not be read: {exc}") from exc


def zha_backup_times(hass: HomeAssistant) -> list[datetime]:
    """When ZHA's coordinator backups were taken; only their times, never their contents.

    A backup holds the network key, so nothing else of it is read.
    """
    try:
        backups = list(_get_zha_gateway(hass).application_controller.backups)
    except Exception as exc:  # HA/zigpy internals vary by release
        raise RadioError(f"ZHA backups could not be read: {exc}") from exc
    return [when for backup in backups if isinstance(when := getattr(backup, "backup_time", None), datetime)]


def thread_present(hass: HomeAssistant) -> bool:
    """Whether Home Assistant keeps Thread networks at all."""
    return "thread" in hass.config.components


async def async_thread_datasets(hass: HomeAssistant) -> list[dict[str, Any]]:
    """The Thread networks Home Assistant holds credentials for, which one it prefers, never the credentials.

    A dataset's TLV carries the network key, so only the fields Home Assistant's own Thread
    page lists are read from it.
    """
    require_component(hass, "thread")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.thread import dataset_store

    try:
        store = await dataset_store.async_get_store(hass)
        preferred = store.preferred_dataset
        rows = []
        for entry in store.datasets.values():
            rows.append({
                "id": entry.id, "network_name": entry.network_name, "channel": entry.channel,
                "extended_pan_id": entry.extended_pan_id.lower(), "preferred": entry.id == preferred,
                "preferred_extended_address": (entry.preferred_extended_address or "").lower() or None,
            })
    except Exception as exc:  # HA internals vary by release; a bad dataset must not stop the scan
        raise RadioError(f"Thread networks could not be read: {exc}") from exc
    return rows


async def async_thread_border_routers(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Thread border routers already in Home Assistant's mDNS cache; nothing is sent to the network."""
    require_component(hass, "thread")
    require_component(hass, "zeroconf")
    # Local: optional components, imported only when this path runs.
    from homeassistant.components import zeroconf
    from homeassistant.components.thread import discovery

    try:
        cached = discovery.async_read_zeroconf_cache(await zeroconf.async_get_async_instance(hass))
    except Exception as exc:  # HA/zeroconf internals vary by release
        raise RadioError(f"Thread border routers could not be read: {exc}") from exc
    routers: dict[str, dict[str, Any]] = {}
    for item in cached:
        address = str(item.extended_address).lower()
        routers[address] = {
            "extended_address": address, "extended_pan_id": str(item.extended_pan_id).lower(),
            "network_name": item.network_name, "name": item.instance_name, "vendor": item.vendor_name,
            "unconfigured": item.unconfigured is True,
        }
    return list(routers.values())


def _thread_router_row(router: dict[str, Any]) -> dict[str, Any]:
    return {key: router[key] for key in ("name", "vendor", "unconfigured") if router.get(key) not in (None, "", False)}


async def async_thread_network(hass: HomeAssistant) -> dict[str, Any] | None:
    """Thread as get_radio_network shows it: stored networks and the border routers heard; None without Thread.

    Network names, channels and border router names only: never the network key, and never a
    router's addresses.
    """
    if not thread_present(hass):
        return None
    datasets = await async_thread_datasets(hass)
    try:
        routers = await async_thread_border_routers(hass)
    except (RadioError, ImportError):
        routers = []
    if not datasets and not routers:
        return None
    by_network: dict[str, list[dict[str, Any]]] = {}
    for router in routers:
        by_network.setdefault(str(router.get("extended_pan_id") or ""), []).append(router)
    networks = []
    for row in sorted(datasets, key=lambda item: (not item["preferred"], str(item.get("network_name")))):
        heard = by_network.pop(row["extended_pan_id"], [])
        networks.append({
            "network_name": row.get("network_name"), "extended_pan_id": row["extended_pan_id"], "channel": row.get("channel"),
            "preferred": row["preferred"], "border_routers": [_thread_router_row(router) for router in heard],
        })
    other = [{"network_name": next((r.get("network_name") for r in heard if r.get("network_name")), None),
              "extended_pan_id": xpan or None, "border_routers": [_thread_router_row(router) for router in heard]}
             for xpan, heard in sorted(by_network.items())]
    return {"protocol": "thread", "networks": networks, "heard_without_credentials": other}


async def async_set_thread_preferred(hass: HomeAssistant, extended_pan_id: str) -> dict[str, Any]:
    """Make the stored Thread network with this extended PAN ID the one Home Assistant prefers.

    Goes through Home Assistant's own Thread command. Returns the network as stored afterwards.
    """
    wanted = extended_pan_id.lower()
    row = next((item for item in await async_thread_datasets(hass) if item["extended_pan_id"] == wanted), None)
    if row is None:
        raise RadioError("Home Assistant has no stored Thread network with that extended PAN ID.")
    try:
        await async_ws_command(hass, "thread/set_preferred_dataset", {"dataset_id": row["id"]})
    except WsDispatchError as exc:
        raise RadioError(f"Home Assistant refused the preferred Thread network: {exc}") from exc
    after = next((item for item in await async_thread_datasets(hass) if item["extended_pan_id"] == wanted), None)
    return {"network_name": row.get("network_name"), "extended_pan_id": wanted,
            "preferred": bool(after and after["preferred"])}


async def async_scan_zigbee_topology(
    hass: HomeAssistant, backend: str, visible_ieees: set[str]
) -> dict[str, Any]:
    """Run one backend topology scan; caller owns scope projection."""
    if backend == BACKEND_Z2M:
        return await async_scan_z2m_topology(hass)
    if backend == BACKEND_ZHA:
        return await async_scan_zha_topology(hass, visible_ieees)
    raise RadioError(f"Unknown Zigbee backend: {backend}")


async def async_zigbee_groups(
    hass: HomeAssistant, backend: str
) -> list[dict[str, Any]]:
    """Read and normalize the complete group state for one Zigbee backend."""
    _require_backend(hass, backend)
    try:
        if backend == BACKEND_Z2M:
            raw = await async_z2m_retained(hass, "bridge/groups")
        elif backend == BACKEND_ZHA:
            raw = await async_ws_command(hass, "zha/groups", {})
        else:
            raise RadioError(f"Unknown Zigbee backend: {backend}")
        return normalize_zigbee_groups(backend, raw)
    except (WsDispatchError, ZigbeeGroupConfigurationError) as exc:
        raise RadioError(f"Unsafe or unavailable {backend} group state: {exc}") from exc


async def async_zha_groupable_devices(hass: HomeAssistant) -> list[dict[str, Any]]:
    """Read ZHA's groupable device endpoints for scoped projection upstream."""
    _require_backend(hass, BACKEND_ZHA)
    try:
        raw = await async_ws_command(hass, "zha/devices/groupable", {})
    except WsDispatchError as exc:
        raise RadioError(str(exc)) from exc
    if not isinstance(raw, list) or len(raw) > _ZIGBEE_GROUP_MAX_MEMBERS:
        raise RadioError("ZHA groupable device payload is malformed or too large.")
    return [item for item in raw if isinstance(item, dict)]


async def _async_confirm_zigbee_group(
    hass: HomeAssistant,
    backend: str,
    predicate: Callable[[list[dict[str, Any]]], bool],
    *,
    timeout: float = Z2M_RETAINED_READ_TIMEOUT_SECONDS,
) -> list[dict[str, Any]]:
    """Poll backend group state until an exact mutation predicate holds."""
    deadline = hass.loop.time() + timeout
    while True:
        groups = await async_zigbee_groups(hass, backend)
        if predicate(groups):
            return groups
        remaining = deadline - hass.loop.time()
        if remaining <= 0:
            raise TimeoutError
        await asyncio.sleep(min(0.25, remaining))


def _group_by_id(groups: list[dict[str, Any]], group_id: int) -> dict[str, Any] | None:
    return next((group for group in groups if group["id"] == group_id), None)


async def _z2m_undo(hass: HomeAssistant, path: str, payload: dict[str, Any]) -> bool:
    """Take back one step of a group change; False when Zigbee2MQTT did not confirm it."""
    try:
        await async_z2m_request(hass, path, payload)
    except Exception:  # every step is tried, and the answer says the rollback is incomplete
        _LOGGER.warning("Zigbee2MQTT did not confirm %s while a group change was taken back", path)
        return False
    return True


async def _finish_compensation(undo: Coroutine[Any, Any, None]) -> None:
    """Run the rollback to its end although the request that needs it was cancelled."""
    try:
        await save_through_cancellation(undo)
    except asyncio.CancelledError:
        _LOGGER.debug("A Zigbee group change was taken back after its request ended")


async def async_create_zigbee_group(
    hass: HomeAssistant,
    *,
    backend: str,
    name: str,
    members: tuple[tuple[str, int], ...],
) -> dict[str, Any]:
    """Create a non-empty group and exactly confirm its resolved membership."""
    name = validate_zigbee_group_name(name)
    if not members or len(members) > _ZIGBEE_GROUP_MAX_MEMBERS:
        raise ZigbeeGroupConfigurationError("A group needs 1 to 256 members.")
    normalized_members = tuple(
        (_zigbee_group_ieee(ieee), _z2m_endpoint_id(endpoint, "member endpoint"))
        for ieee, endpoint in members
    )
    if len(normalized_members) != len(set(normalized_members)):
        raise ZigbeeGroupConfigurationError("Group members must not contain duplicates.")

    if backend == BACKEND_ZHA:
        payload_members = [
            {"ieee": ieee, "endpoint_id": endpoint}
            for ieee, endpoint in normalized_members
        ]
        try:
            raw = await async_ws_command(
                hass,
                "zha/group/add",
                {"group_name": name, "members": payload_members},
                timeout=Z2M_REQUEST_TIMEOUT_SECONDS,
            )
            created = normalize_zha_group(raw)
        except WsCommandTimedOutError as exc:
            raise RadioWriteUnknown(_ZHA_UNANSWERED) from exc
        except (WsDispatchError, ZigbeeGroupConfigurationError) as exc:
            raise RadioError("ZHA could not safely create and confirm the group.") from exc
        expected = set(normalized_members)
        if created["name"] != name or {
            (item["ieee"], item["endpoint"]) for item in created["members"]
        } != expected:
            raise RadioError("ZHA returned a mismatched group after creation.")
        return created

    if backend != BACKEND_Z2M:
        raise RadioError(f"Unknown Zigbee backend: {backend}")
    try:
        response = await async_z2m_request(
            hass, "group/add", {"friendly_name": name}
        )
    except (RadioError, TimeoutError) as exc:
        raise RadioError(
            "Zigbee2MQTT could not create the group. Read groups before retrying."
        ) from exc
    group_id = _zigbee_group_id(response.get("id"))
    if response.get("friendly_name") != name:
        raise RadioError("Zigbee2MQTT returned a mismatched group after creation.")
    added: list[tuple[str, int]] = []
    undone = {"failed": False}

    async def undo_create() -> None:
        for ieee, endpoint in reversed(added):
            undone["failed"] |= not await _z2m_undo(hass, "group/members/remove", {
                "group": group_id, "device": ieee, "endpoint": endpoint, "skip_disable_reporting": True})
        undone["failed"] |= not await _z2m_undo(hass, "group/remove", {"id": group_id, "force": False})

    try:
        for ieee, endpoint in normalized_members:
            await async_z2m_request(
                hass,
                "group/members/add",
                {"group": group_id, "device": ieee, "endpoint": endpoint},
            )
            added.append((ieee, endpoint))
    except BaseException as exc:  # compensate a partially-created group, for a caller that went away too
        if not isinstance(exc, Exception):
            added.append((ieee, endpoint))  # this one was sent, and may have landed
        await _finish_compensation(undo_create())
        if not isinstance(exc, Exception):
            raise
        suffix = " Cleanup was incomplete; inspect groups before retrying." if undone["failed"] else " The empty group was rolled back."
        raise RadioError(f"Zigbee2MQTT could not add every requested member.{suffix}") from exc

    expected = set(normalized_members)
    try:
        groups = await _async_confirm_zigbee_group(
            hass,
            backend,
            lambda current: (
                (group := _group_by_id(current, group_id)) is not None
                and group["name"] == name
                and {(item["ieee"], item["endpoint"]) for item in group["members"]}
                == expected
            ),
        )
    except TimeoutError as exc:
        raise RadioError(
            "Timed out waiting for Zigbee2MQTT to confirm the new group. Read groups again before retrying."
        ) from exc
    confirmed_created = _group_by_id(groups, group_id)
    assert confirmed_created is not None
    return confirmed_created


async def async_set_zigbee_group_members(
    hass: HomeAssistant,
    *,
    backend: str,
    group: dict[str, Any],
    operation: str,
    members: tuple[tuple[str, int], ...],
) -> dict[str, Any]:
    """Add/remove exact members and confirm the complete resulting group state."""
    if operation not in {"add", "remove"}:
        raise ZigbeeGroupConfigurationError("operation must be add or remove.")
    group_id = _zigbee_group_id(group.get("id"))
    normalized = tuple(
        (_zigbee_group_ieee(ieee), _z2m_endpoint_id(endpoint, "member endpoint"))
        for ieee, endpoint in members
    )
    if not normalized or len(normalized) != len(set(normalized)):
        raise ZigbeeGroupConfigurationError("members must be a non-empty list without duplicates.")
    before = {(item["ieee"], item["endpoint"]) for item in group["members"]}
    requested = set(normalized)
    expected = before | requested if operation == "add" else before - requested
    if operation == "remove" and not expected:
        raise ZigbeeGroupConfigurationError(
            "Removing every member would leave an unanchored group; remove the group instead."
        )
    expected_configuration = {
        **group,
        "members": [
            {"ieee": ieee, "endpoint": endpoint}
            for ieee, endpoint in sorted(expected)
        ],
    }
    expected_hash = zigbee_group_hash(backend, expected_configuration)

    if backend == BACKEND_ZHA:
        try:
            raw = await async_ws_command(
                hass,
                f"zha/group/members/{operation}",
                {
                    "group_id": group_id,
                    "members": [
                        {"ieee": ieee, "endpoint_id": endpoint}
                        for ieee, endpoint in normalized
                    ],
                },
                timeout=Z2M_REQUEST_TIMEOUT_SECONDS,
            )
            after = normalize_zha_group(raw)
        except WsCommandTimedOutError as exc:
            raise RadioWriteUnknown(_ZHA_UNANSWERED) from exc
        except (WsDispatchError, ZigbeeGroupConfigurationError) as exc:
            raise RadioError(
                "ZHA could not confirm the complete group membership change. Read groups before retrying because some endpoints may have changed."
            ) from exc
        if zigbee_group_hash(backend, after) != expected_hash:
            raise RadioError("ZHA returned a mismatched group membership result.")
        return after

    if backend != BACKEND_Z2M:
        raise RadioError(f"Unknown Zigbee backend: {backend}")
    applied: list[tuple[str, int]] = []
    undone = {"failed": False}

    async def undo_change() -> None:
        inverse = "remove" if operation == "add" else "add"
        for ieee, endpoint in reversed(applied):
            undone["failed"] |= not await _z2m_undo(hass, f"group/members/{inverse}", {
                "group": group_id, "device": ieee, "endpoint": endpoint,
                **({"skip_disable_reporting": True} if inverse == "remove" else {})})

    try:
        for ieee, endpoint in normalized:
            payload: dict[str, Any] = {
                "group": group_id,
                "device": ieee,
                "endpoint": endpoint,
            }
            if operation == "remove":
                payload["skip_disable_reporting"] = True
            await async_z2m_request(hass, f"group/members/{operation}", payload)
            applied.append((ieee, endpoint))
    except BaseException as exc:  # compensate a partial batch, for a caller that went away too
        if not isinstance(exc, Exception):
            applied.append((ieee, endpoint))  # this one was sent, and may have landed
        await _finish_compensation(undo_change())
        if not isinstance(exc, Exception):
            raise
        rollback_failed = undone["failed"]
        suffix = (
            " Rollback was incomplete; read groups before retrying."
            if rollback_failed
            else " The completed endpoints were rolled back."
        )
        raise RadioError(
            f"Zigbee2MQTT could not change every requested group member.{suffix}"
        ) from exc
    try:
        groups = await _async_confirm_zigbee_group(
            hass,
            backend,
            lambda current: (
                (updated := _group_by_id(current, group_id)) is not None
                and zigbee_group_hash(backend, updated) == expected_hash
            ),
        )
    except TimeoutError as exc:
        raise RadioError(
            "Timed out waiting for Zigbee2MQTT to confirm group membership. Read groups again before retrying."
        ) from exc
    confirmed_after = _group_by_id(groups, group_id)
    assert confirmed_after is not None
    return confirmed_after


async def async_remove_zigbee_group(
    hass: HomeAssistant, *, backend: str, group: dict[str, Any]
) -> None:
    """Remove one resolved group without force and confirm that it is absent."""
    group_id = _zigbee_group_id(group.get("id"))
    if backend == BACKEND_ZHA:
        try:
            raw = await async_ws_command(
                hass,
                "zha/group/remove",
                {"group_ids": [group_id]},
                timeout=Z2M_REQUEST_TIMEOUT_SECONDS,
            )
            groups = normalize_zigbee_groups(backend, raw)
        except WsCommandTimedOutError as exc:
            raise RadioWriteUnknown(_ZHA_UNANSWERED) from exc
        except (WsDispatchError, ZigbeeGroupConfigurationError) as exc:
            raise RadioError("ZHA could not safely remove and confirm the group.") from exc
        if _group_by_id(groups, group_id) is not None:
            raise RadioError("ZHA did not confirm group removal.")
        return
    if backend != BACKEND_Z2M:
        raise RadioError(f"Unknown Zigbee backend: {backend}")
    try:
        response = await async_z2m_request(
            hass, "group/remove", {"id": group_id, "force": False}
        )
    except (RadioError, TimeoutError) as exc:
        raise RadioError(
            "Zigbee2MQTT could not remove the group. Read groups before retrying."
        ) from exc
    if response.get("id") != group_id or response.get("force") is not False:
        raise RadioError("Zigbee2MQTT returned a mismatched group removal result.")
    try:
        await _async_confirm_zigbee_group(
            hass,
            backend,
            lambda groups: _group_by_id(groups, group_id) is None,
        )
    except TimeoutError as exc:
        raise RadioError(
            "Timed out waiting for Zigbee2MQTT to confirm group removal. Read groups again before retrying."
        ) from exc


def z2m_availability_on(config: dict[str, Any]) -> bool:
    """Zigbee2MQTT 2 keeps ``availability.enabled``; 1.x took a bare true or an object."""
    value = config.get("availability")
    if isinstance(value, dict):
        return value.get("enabled", True) is not False
    return bool(value)


def z2m_availability_applied(info: dict[str, Any]) -> bool:
    """Availability on and in effect: Zigbee2MQTT starts its availability timers only when it
    starts, so a saved setting waiting for a restart (``restart_required``) is not on yet."""
    config = info.get("config")
    if not isinstance(config, dict):
        raise RadioError("Unexpected Zigbee2MQTT bridge info payload.")
    return z2m_availability_on(config) and info.get("restart_required") is not True


async def async_z2m_availability_enabled(hass: HomeAssistant) -> bool:
    """Whether Zigbee2MQTT reports offline devices, from its retained bridge info."""
    info = await async_z2m_retained(hass, "bridge/info")
    if not isinstance(info, dict):
        raise RadioError("Unexpected Zigbee2MQTT bridge info payload.")
    return z2m_availability_applied(info)


async def async_enable_z2m_availability(hass: HomeAssistant) -> dict[str, Any]:
    """Turn on Zigbee2MQTT availability and restart it so the setting applies.

    Zigbee2MQTT marks ``availability.enabled`` as needing a restart: its availability timers
    start only when it starts. The restart request is answered first and the restart follows in
    the same process, which publishes its bridge state offline and then online again. The result
    says whether that restart was seen and whether the republished settings have it on.
    """
    data = await async_z2m_request(hass, "options", {"options": {"availability": {"enabled": True}}})
    restarted = False
    if data.get("restart_required") is not False:
        seen: list[str] = []
        back = asyncio.Event()

        @callback
        def _state(msg: Any) -> None:
            value = _parse_json(getattr(msg, "payload", None))
            state = value.get("state") if isinstance(value, dict) else value
            seen.append(str(state))
            if state == "online" and "offline" in seen:
                back.set()

        try:
            unsubscribe = await _mqtt_subscribe(hass, f"{Z2M_BASE_TOPIC}/bridge/state", _state)
        except Exception as exc:  # broker/integration unavailable
            raise RadioError(f"MQTT is not available: {exc}") from exc
        try:
            await async_z2m_request(hass, "restart", {})
            try:
                await asyncio.wait_for(back.wait(), ZIGBEE2MQTT_RESTART_WAIT_SECONDS)
                restarted = True
            except TimeoutError:
                restarted = False
        finally:
            unsubscribe()
    else:
        restarted = True
    try:
        on = await async_z2m_availability_enabled(hass)
    except RadioError:
        on = None
    # On only once it was seen applied: a setting Zigbee2MQTT holds but has not restarted for is off.
    return {"restarted": restarted, "enabled": None if on is None else (on and restarted)}


async def async_permit_join(
    hass: HomeAssistant,
    backend: str,
    duration: int,
    router_ieee: str | None = None,
) -> dict[str, Any]:
    """Open (or with duration 0, close) the Zigbee network for joining."""
    if backend == BACKEND_Z2M:
        payload: dict[str, Any] = {"time": duration}
        if router_ieee:
            payload["device"] = router_ieee
        data = await async_z2m_request(hass, "permit_join", payload)
        return {"backend": backend, "time": data.get("time", duration)}
    if backend == BACKEND_ZHA:
        payload = {"duration": duration}
        if router_ieee:
            payload["ieee"] = router_ieee
        try:
            await hass.services.async_call("zha", "permit", payload, blocking=True)
        except ServiceNotFound as exc:
            raise RadioError("ZHA is not available.") from exc
        return {"backend": backend, "time": duration}
    raise RadioError(f"Unknown Zigbee backend: {backend}")


async def _async_confirm(check: Callable[[], Awaitable[bool]]) -> bool | None:
    """Read until `check` holds: True, False if it never did, None if it could not be read."""
    deadline = time.monotonic() + ZIGBEE_CONFIRM_SECONDS
    while True:
        try:
            if await check():
                return True
        except (RadioError, WsDispatchError, TimeoutError):
            return None
        if time.monotonic() >= deadline:
            return False
        await asyncio.sleep(0.25)


async def async_confirm_permit_join(hass: HomeAssistant, backend: str, duration: int) -> bool | None:
    """Read the join window back. ZHA reports no join state, so its answer is None."""
    if backend != BACKEND_Z2M:
        return None

    async def window_matches() -> bool:
        info = await async_z2m_retained(hass, "bridge/info", timeout=ZIGBEE_CONFIRM_SECONDS)
        if not isinstance(info, dict):
            raise RadioError("Unexpected Zigbee2MQTT bridge info payload.")
        if duration == 0:
            return info.get("permit_join") is False
        end = info.get("permit_join_end")
        # Older Zigbee2MQTT releases report that it is open, without an end.
        if info.get("permit_join") is not True or not isinstance(end, int):
            return info.get("permit_join") is True and end is None
        return abs(end / 1000 - (time.time() + duration)) <= ZIGBEE_PERMIT_END_TOLERANCE_SECONDS

    return await _async_confirm(window_matches)


async def async_confirm_device_removed(hass: HomeAssistant, backend: str, ieee: str) -> bool | None:
    """Read the backend's device list back: True once `ieee` has left it."""

    async def absent() -> bool:
        if backend == BACKEND_Z2M:
            devices = await async_z2m_retained(hass, "bridge/devices", timeout=ZIGBEE_CONFIRM_SECONDS)
            key = "ieee_address"
        else:
            devices = await async_ws_command(hass, "zha/devices", {})
            key = "ieee"
        if not isinstance(devices, list):
            raise RadioError("Unexpected Zigbee device list payload.")
        return not any(
            isinstance(item, dict) and str(item.get(key)).lower() == ieee.lower()
            for item in devices
        )

    return await _async_confirm(absent)


async def async_reconfigure_device(hass: HomeAssistant, backend: str, ieee: str) -> dict[str, Any]:
    """Re-interview a Zigbee device (re-reads endpoints, bindings, reporting)."""
    if backend == BACKEND_Z2M:
        # Z2M answers device/configure only after the interview finishes, so a
        # timeout here usually means a sleepy device that will complete later.
        await async_z2m_request(hass, "device/configure", {"id": ieee})
        return {"backend": backend, "completed": True}
    if backend == BACKEND_ZHA:
        try:
            await async_zha_reconfigure_device(hass, ieee)
        except WsDispatchError as exc:
            raise RadioError(str(exc)) from exc
        return {"backend": backend, "completed": False}
    raise RadioError(f"Unknown Zigbee backend: {backend}")


async def async_remove_device(hass: HomeAssistant, backend: str, ieee: str) -> dict[str, Any]:
    """Remove (leave) a Zigbee device from the network."""
    if backend == BACKEND_Z2M:
        await async_z2m_request(hass, "device/remove", {"id": ieee, "force": False})
        return {"backend": backend, "removed": True}
    if backend == BACKEND_ZHA:
        try:
            await hass.services.async_call("zha", "remove", {"ieee": ieee}, blocking=True)
        except ServiceNotFound as exc:
            raise RadioError("ZHA is not available.") from exc
        return {"backend": backend, "removed": True}
    raise RadioError(f"Unknown Zigbee backend: {backend}")


async def async_set_z2m_device_options(
    hass: HomeAssistant, ieee: str, options: dict[str, Any]
) -> dict[str, Any]:
    """Change converter-defined options for one Z2M device by IEEE address."""
    return await async_z2m_request(
        hass,
        "device/options",
        {"id": ieee, "options": options},
        timeout=Z2M_DEVICE_OPTIONS_RESPONSE_TIMEOUT_SECONDS,
    )


async def _async_confirm_z2m_radio_configuration(
    hass: HomeAssistant,
    ieee: str,
    predicate: Callable[[dict[str, Any]], bool],
    *,
    timeout: float = Z2M_RETAINED_READ_TIMEOUT_SECONDS,
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Poll retained bridge/devices until one exact radio mutation is visible."""
    deadline = hass.loop.time() + timeout
    while True:
        entry = await async_z2m_device_entry(hass, ieee)
        if entry is None:
            raise RadioError("Device is no longer on the Zigbee network.")
        try:
            configuration = z2m_radio_configuration(entry)
        except Z2MRadioConfigurationError as exc:
            raise RadioError(f"Unsafe Zigbee2MQTT radio metadata: {exc}") from exc
        if predicate(configuration):
            return entry, configuration, z2m_radio_configuration_hash(configuration)
        remaining = deadline - hass.loop.time()
        if remaining <= 0:
            raise TimeoutError
        await asyncio.sleep(min(0.25, remaining))


async def async_set_z2m_binding(
    hass: HomeAssistant,
    *,
    operation: str,
    source_ieee: str,
    target_ieee: str,
    source_endpoint: int,
    target_endpoint: int,
    clusters: tuple[str, ...],
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Apply and exactly confirm one bounded device-to-device Z2M binding."""
    if operation not in {"bind", "unbind"}:
        raise Z2MRadioConfigurationError("operation must be bind or unbind.")
    payload = {
        "from": source_ieee,
        "from_endpoint": source_endpoint,
        "to": target_ieee,
        "to_endpoint": target_endpoint,
        "clusters": list(clusters),
        # Never let unbinding silently remove manual reporting configuration.
        "skip_disable_reporting": True,
    }
    response = await async_z2m_request(hass, f"device/{operation}", payload)
    returned = response.get("clusters")
    failed = response.get("failed")
    if (
        not isinstance(returned, list)
        or not isinstance(failed, list)
        or failed
        or not all(isinstance(cluster, str) for cluster in returned)
        or set(returned) != set(clusters)
        or len(returned) != len(clusters)
    ):
        raise RadioError(
            f"Zigbee2MQTT did not confirm every requested cluster for {operation}."
        )

    expected_present = operation == "bind"

    def _confirmed(configuration: dict[str, Any]) -> bool:
        try:
            endpoint = _z2m_configuration_endpoint(configuration, source_endpoint)
        except Z2MRadioConfigurationError:
            return False
        present = {
            item["cluster"]
            for item in endpoint["bindings"]
            if item["target"].get("type") == "endpoint"
            and item["target"].get("ieee_address") == target_ieee.lower()
            and item["target"].get("endpoint") == target_endpoint
        }
        return all((cluster in present) is expected_present for cluster in clusters)

    try:
        return await _async_confirm_z2m_radio_configuration(
            hass, source_ieee, _confirmed
        )
    except TimeoutError as exc:
        raise RadioError(
            "Timed out waiting for Zigbee2MQTT retained state to confirm the binding change. "
            "Read both devices again before retrying because the change may have applied."
        ) from exc


async def async_set_zha_binding(
    hass: HomeAssistant,
    *,
    operation: str,
    source_ieee: str,
    target_ieee: str,
) -> None:
    """Ask ZHA to bind/unbind every pair its own binding helper deems valid."""
    if operation not in {"bind", "unbind"}:
        raise RadioError("operation must be bind or unbind.")
    try:
        await async_ws_command(
            hass,
            f"zha/devices/{operation}",
            {"source_ieee": source_ieee, "target_ieee": target_ieee},
            timeout=Z2M_REQUEST_TIMEOUT_SECONDS,
        )
    except WsCommandTimedOutError as exc:
        raise RadioWriteUnknown(_ZHA_UNANSWERED) from exc
    except WsDispatchError as exc:
        raise RadioError(str(exc)) from exc


async def async_configure_z2m_reporting(
    hass: HomeAssistant,
    *,
    ieee: str,
    desired: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], str]:
    """Configure and exactly confirm one Z2M reporting record."""
    payload = {"id": ieee, **desired}
    response = await async_z2m_request(
        hass, "device/reporting/configure", payload
    )
    for key, value in payload.items():
        if key == "reportable_change" and value is None:
            continue
        if key not in response or not _same_scalar(response[key], value):
            raise RadioError(
                "Zigbee2MQTT returned an incomplete or mismatched reporting confirmation."
            )

    endpoint_id = desired["endpoint"]
    reporting = {key: value for key, value in desired.items() if key != "endpoint"}
    # The largest maximum interval turns reporting off, and Zigbee2MQTT then keeps no record.
    turned_off = desired["maximum_report_interval"] == Z2M_REPORTING_OFF_INTERVAL

    def _confirmed(configuration: dict[str, Any]) -> bool:
        try:
            endpoint = _z2m_configuration_endpoint(configuration, endpoint_id)
        except Z2MRadioConfigurationError:
            return False
        if turned_off:
            return not any(
                item["cluster"] == reporting["cluster"] and item["attribute"] == reporting["attribute"]
                for item in endpoint["configured_reportings"]
            )
        return any(item == reporting for item in endpoint["configured_reportings"])

    try:
        return await _async_confirm_z2m_radio_configuration(hass, ieee, _confirmed)
    except TimeoutError as exc:
        raise RadioError(
            "Timed out waiting for Zigbee2MQTT retained state to confirm reporting. "
            "Read the device again before retrying because the change may have applied."
        ) from exc
