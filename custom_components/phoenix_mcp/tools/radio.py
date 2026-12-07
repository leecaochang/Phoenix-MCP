"""Radio tools: the Zigbee network and device surface (cap_radio_write).

The tool layer only; the adapter for Zigbee2MQTT and ZHA is the package-level radio.py, imported as
`radio_backend`. Every tool resolves through the key's permission tree first, so a lookup cannot
become an oracle for the mesh. Every mutating tool is Confirm-eligible with a registry-scoped diff,
because topology changes are not reversible from here. This module never imports the dispatcher.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any
import asyncio
import dataclasses
import json
import logging
import re

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

from ..const import (
    CAP_CONFIRM, CAP_DENY, DEVICE_ACTUATOR_DOMAINS, MATTER_INTERVIEW_TIMEOUT_SECONDS, MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS, MESA_MODE_OFF,
    PROXY_TIMEOUT_SECONDS, Z2M_BASE_TOPIC, ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS, ZWAVE_INTERVIEW_TIMEOUT_SECONDS,
    ZWAVE_NEIGHBORS_TIMEOUT_SECONDS, ZWAVE_ROUTES_TIMEOUT_SECONDS,
)
from ..data import PhoenixData
from ..device_semantics import device_entry_value, device_registry_snapshot
from ..mesa import (
    UNRESOLVED_CONTEXT_WARNING,
    unresolved_context_refused,
    async_apply_mesa_to_call,
    entity_control_mode,
    fire_mesa_blocked_event,
)
from ..radio import RadioError
from ..mesa_audit import note_mesa_advisory
from ..catalog_text import (
    diff_summary_fields as _summary, version_summary_fields as _version_summary,
)
from ..capability import effective_cap
from ..redaction import _scrub_log_text
from .discovery import _accessible_entity_ids
from ..tool_common import (
    MESA_DENIED_MESSAGE, _CAP_FORBIDDEN_MESSAGE, _gate, _mesa_confirm_annotation, _pending_or_inline, _record_version, _set_progress_status, _tool_error, _tool_refused_before_write, _tool_reported_failure, _tool_success, _tool_uncertain, _truncate, _with_mesa_advisory,
)
from ..request_authority import _approved_exec_ctx, mark_dispatch_started, write_boundary
from ..policy_engine import (
    Permission,
    device_cascade_entity_ids,
    device_config_entry_ids,
    full_pass_through,
    device_registry_entries,
    resolve,
    resolve_device_registry_access,
    resolve_device_registry_write,
)
from ..proxy_diagnostics import bluetooth_network, serial_inventory
from ..access_key_store import AccessKeyRecord
from ..service_targets import CallReach, visible_reach_warnings
from .. import matter_radio, zwave_radio
from .. import radio as radio_backend
from ..component_guard import require_component

_LOGGER = logging.getLogger(__name__)

# The radio writes that mean the same thing on every radio are one tool each; the device's or the
# named network's radio picks the protocol code below.
SCAN_TOOL = "scan_radio_network"
REINTERVIEW_TOOL = "reinterview_radio_device"
_NOT_RADIO = "Not a radio-managed device."


@dataclasses.dataclass(frozen=True)
class _ResolvedRadioDevice:
    """A radio device resolved under an access key's scope: all three always present."""

    device: Any
    backend: str
    ieee: str


@dataclasses.dataclass(frozen=True)
class _ResolvedZ2MOptionChange:
    """One validated, conflict-checked Zigbee2MQTT option update."""

    device: Any
    ieee: str
    entry: dict[str, Any]
    before: dict[str, Any]
    after: dict[str, Any]
    changes: dict[str, Any]
    before_hash: str


@dataclasses.dataclass(frozen=True)
class _Z2MPropertyCoverage:
    """HA MQTT discovery ownership for one device's exposed properties."""

    owners: dict[str, tuple[str, ...]]
    ambiguous: frozenset[str]


@dataclasses.dataclass(frozen=True)
class _ResolvedZ2MPropertyChange:
    """One validated, conflict-checked direct exposed-property update."""

    device: Any
    ieee: str
    entry: dict[str, Any]
    property_name: str
    schema: dict[str, Any]
    before: Any
    after: Any
    before_hash: str


@dataclasses.dataclass(frozen=True)
class _ResolvedZigbeeBindingChange:
    """One registry-scoped Zigbee device-to-device binding change."""

    operation: str
    backend: str
    source: _ResolvedRadioDevice
    target: _ResolvedRadioDevice
    source_endpoint: int | None
    target_endpoint: int | None
    clusters: tuple[str, ...]
    source_entry: dict[str, Any] | None
    target_entry: dict[str, Any] | None
    source_before: dict[str, Any] | None
    target_before: dict[str, Any] | None
    source_hash: str | None
    target_hash: str | None


@dataclasses.dataclass(frozen=True)
class _ResolvedZigbeeReportingChange:
    """One exact, conflict-checked Zigbee2MQTT reporting update."""

    device: Any
    ieee: str
    entry: dict[str, Any]
    before: dict[str, Any]
    before_hash: str
    desired: dict[str, Any]


@dataclasses.dataclass(frozen=True)
class _ResolvedZigbeeGroup:
    """One group resolved from an accessible HA group entity."""

    backend: str
    entity_id: str
    entity_ids: tuple[str, ...]
    configuration: dict[str, Any]
    content_hash: str
    visible_members: tuple[tuple[str, int], ...]
    hidden_member_count: int


@dataclasses.dataclass(frozen=True)
class _ResolvedZigbeeGroupChange:
    """A conflict-checked group create, membership, or removal change."""

    tool_name: str
    operation: str
    backend: str
    name: str
    group: _ResolvedZigbeeGroup | None
    members: tuple[_ResolvedRadioDevice, ...]
    endpoints: tuple[int, ...]
    before_hash: str | None


@dataclasses.dataclass(frozen=True)
class _ResolvedGroupMembers:
    devices: tuple[_ResolvedRadioDevice, ...]
    endpoints: tuple[int, ...]


@dataclasses.dataclass(frozen=True)
class _ResolvedTopologyScan:
    """One backend scan with the caller's current registry-scoped IEEE map."""

    backend: str
    visible_map: dict[str, str]


def _z2m_root_property_groups(entry: dict[str, Any]) -> dict[str, list[set[str]]]:
    """Group recursive property leaves by each top-level expose type."""
    definition = entry.get("definition") if isinstance(entry, dict) else None
    exposes = definition.get("exposes") if isinstance(definition, dict) else None
    groups: dict[str, list[set[str]]] = {}

    def _properties(item: Any, depth: int = 0) -> set[str]:
        if not isinstance(item, dict) or depth > 4:
            return set()
        found = set()
        prop = item.get("property")
        if isinstance(prop, str) and prop:
            found.add(prop)
        raw_features = item.get("features")
        features = raw_features if isinstance(raw_features, list) else []
        for feature in features:
            found.update(_properties(feature, depth + 1))
        return found

    for root in exposes if isinstance(exposes, list) else []:
        if not isinstance(root, dict) or not isinstance(root.get("type"), str):
            continue
        props = _properties(root)
        if props:
            groups.setdefault(root["type"], []).append(props)
    return groups


def _z2m_property_coverage(
    hass: HomeAssistant, device_id: str, entry: dict[str, Any]
) -> _Z2MPropertyCoverage:
    """Index exact HA MQTT discovery ownership, failing closed on ambiguity."""
    # Private MQTT runtime detail, kept lazy so a compatibility drift cannot
    # prevent Phoenix itself from loading. Any failure below becomes ambiguity.
    try:
        require_component(hass, "mqtt")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.mqtt.const import ATTR_DISCOVERY_PAYLOAD
        from homeassistant.components.mqtt.models import DATA_MQTT
    except ImportError:
        return _Z2MPropertyCoverage({}, frozenset(radio_backend.z2m_exposed_property_map(entry)))
    definitions = radio_backend.z2m_exposed_property_map(entry)
    all_properties = set(definitions)
    if not all_properties:
        return _Z2MPropertyCoverage({}, frozenset())
    owners: dict[str, set[str]] = {prop: set() for prop in definitions}
    ambiguous: set[str] = set()
    mqtt_data = hass.data.get(DATA_MQTT)
    debug_entities = getattr(mqtt_data, "debug_info_entities", None)
    if not isinstance(debug_entities, dict):
        return _Z2MPropertyCoverage({}, frozenset(all_properties))

    root_groups = _z2m_root_property_groups(entry)
    entries = er.async_entries_for_device(
        er.async_get(hass), device_id, include_disabled_entities=True
    )
    mqtt_entry_count = 0
    for registry_entry in entries:
        if registry_entry.platform != "mqtt":
            continue
        mqtt_entry_count += 1
        if registry_entry.disabled_by is not None:
            # Even if stale debug metadata remains, disabling an entity must
            # never unlock a lower-level control path.
            ambiguous.update(all_properties)
            continue
        entity_info = debug_entities.get(registry_entry.entity_id)
        discovery_data = (
            entity_info.get("discovery_data")
            if isinstance(entity_info, dict)
            else None
        )
        payload = (
            discovery_data.get(ATTR_DISCOVERY_PAYLOAD)
            if isinstance(discovery_data, dict)
            else None
        )
        if not isinstance(payload, dict):
            # Disabled/unloaded MQTT entities are deliberately a full block:
            # disabling an HA entity must never unlock a lower-level bypass.
            ambiguous.update(all_properties)
            continue
        serialized = json.dumps(payload, ensure_ascii=False, default=str)
        recognized = {
            prop
            for prop in all_properties
            if re.search(
                rf"(?<![A-Za-z0-9_]){re.escape(prop)}(?![A-Za-z0-9_])",
                serialized,
            )
        }
        for prop in recognized:
            owners[prop].add(registry_entry.entity_id)

        matching_roots = root_groups.get(registry_entry.domain, [])
        if len(matching_roots) == 1:
            for prop in matching_roots[0]:
                if prop in owners:
                    owners[prop].add(registry_entry.entity_id)
        elif len(matching_roots) > 1:
            for prop in set().union(*matching_roots) - recognized:
                ambiguous.add(prop)
        elif not recognized:
            # A device MQTT entity whose discovery payload cannot be related to
            # any expose makes ownership indeterminate; fail closed.
            ambiguous.update(all_properties)

    if mqtt_entry_count == 0:
        ambiguous.update(all_properties)

    return _Z2MPropertyCoverage(
        {prop: tuple(sorted(entity_ids)) for prop, entity_ids in owners.items() if entity_ids},
        frozenset(ambiguous),
    )


def _property_fallback_summary(
    hass: HomeAssistant, device_id: str, entry: dict[str, Any]
) -> dict[str, Any]:
    """Bounded inventory of exposes safe for direct fallback."""
    definitions = radio_backend.z2m_exposed_property_map(entry)
    coverage = _z2m_property_coverage(hass, device_id, entry)
    items = []
    for prop, schema in sorted(definitions.items()):
        access = schema.get("access")
        if (
            not isinstance(access, int)
            or isinstance(access, bool)
            or not access & 1
            or prop in coverage.owners
            or prop in coverage.ambiguous
        ):
            continue
        items.append(
            {
                "property": prop,
                "readable": True,
                "writable": bool(access & 2),
                "definition": radio_backend.project_z2m_property_definition(schema),
            }
        )
    return {
        "status": "available" if items else "unavailable",
        "properties": items,
        "note": (
            "Direct fallback is listed only when MQTT discovery proves no Home Assistant entity owns the property."
        ),
    }


def _resolve_radio_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, tool_name: str, *, require_write: bool,
    matter: bool = False, zwave: bool = False,
) -> _ResolvedRadioDevice | tuple[dict, str, str]:
    """Resolve a device_id to a _ResolvedRadioDevice, or the tool error to return.

    Ghost and out-of-scope devices return identical not_found bodies. Write ops need write on an
    entity, or on the device when it has no live entity. A non-radio device is invalid_request;
    a Matter or Z-Wave device resolves (backend matter or zwave_js, no IEEE) only when ``matter`` or
    ``zwave`` is set.
    """
    # Callers narrow with `isinstance(result, tuple)`, so success is a frozen dataclass rather than
    # a NamedTuple. Visibility mirrors get_device: at least one accessible entity. A visible
    # read-only device gets a specific message, since the key can already see it. A device with no
    # live entity, such as a repeater whose only sensor is disabled, follows the registry resolvers.
    # The Z2M bridge never detects as a radio device, which protects the coordinator.
    device_id = str(args.get("device_id") or "").strip()
    if not device_id:
        return _tool_error("device_id is required."), "invalid_request", tool_name
    snapshot = device_registry_snapshot(hass)
    device = snapshot.get(device_id)
    ent_reg = er.async_get(hass)
    accessible = [
        eid for eid in _accessible_entity_ids(access_key, hass)
        if (entry := ent_reg.async_get(eid)) is not None and entry.device_id == device_id
    ]
    visible = bool(accessible) or resolve_device_registry_access(
        device_id, access_key, hass, snapshot=snapshot
    ) in (Permission.READ, Permission.WRITE)
    if device is None or not visible:
        return _tool_error("Device not found."), "not_found", device_id
    detected = radio_backend.zigbee_backend_for_device(device)
    if detected is None and matter and matter_radio.is_matter_device(device):
        detected = (matter_radio.DOMAIN, "")
    if detected is None and zwave and zwave_radio.is_zwave_device(device):
        detected = (zwave_radio.DOMAIN, "")
    if detected is None:
        return _tool_error(_NOT_RADIO), "invalid_request", device_id
    some_write = (
        any(resolve(eid, access_key, hass) == Permission.WRITE for eid in accessible)
        if accessible
        else resolve_device_registry_write(device_id, access_key, hass, snapshot=snapshot) == Permission.WRITE
    )
    # A radio write acts on the whole device, as an ESPHome device action does: it needs write on
    # everything the device can operate, entities disabled in Home Assistant included.
    actuators_writable = all(
        resolve(entry.entity_id, access_key, hass) == Permission.WRITE
        for entry in er.async_entries_for_device(ent_reg, device_id, include_disabled_entities=True)
        if entry.domain in DEVICE_ACTUATOR_DOMAINS
    )
    if require_write and not some_write:
        return (
            _tool_error("Read-only access to this device; radio writes need write access."),
            "denied",
            device_id,
        )
    if require_write and not actuators_writable:
        return (
            _tool_error("A radio write acts on the whole device, so it needs write access to everything the "
                        "device can operate, including entities disabled in Home Assistant. Grant the device "
                        "itself to cover those. Nothing was sent."),
            "denied",
            device_id,
        )
    backend, ieee = detected
    return _ResolvedRadioDevice(device=device, backend=backend, ieee=ieee)


async def _resolve_z2m_option_change(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZ2MOptionChange | tuple[dict, str, str]:
    """Resolve, validate, and conflict-check a converter-option update."""
    tool = "set_zigbee_device_options"
    resolved = _resolve_radio_device(
        args, access_key, hass, tool, require_write=True
    )
    if isinstance(resolved, tuple):
        return resolved
    if resolved.backend != radio_backend.BACKEND_Z2M:
        return (
            _tool_error("Device options are available only for Zigbee2MQTT devices."),
            "invalid_request",
            resolved.device.id,
        )
    expected_hash = args.get("expected_hash")
    if (
        not isinstance(expected_hash, str)
        or len(expected_hash) != 64
        or any(char not in "0123456789abcdef" for char in expected_hash)
    ):
        return (
            _tool_error(
                "expected_hash must be the lowercase content_hash returned by get_radio_device."
            ),
            "invalid_request",
            resolved.device.id,
        )
    try:
        entry, before, before_hash = await radio_backend.async_z2m_device_snapshot(
            hass, resolved.ieee
        )
    except RadioError as exc:
        return (
            _tool_error(f"Failed to read Zigbee2MQTT device options: {exc}"),
            "invalid_request",
            resolved.device.id,
        )
    if entry is None:
        return (
            _tool_error("Device is not on the Zigbee network."),
            "invalid_request",
            resolved.device.id,
        )
    if expected_hash != before_hash:
        return (
            _tool_error(
                "Zigbee2MQTT device options changed after they were read. "
                "Call get_radio_device again and retry with its new content_hash."
            ),
            "invalid_request",
            resolved.device.id,
        )
    try:
        changes = radio_backend.validate_z2m_option_changes(
            entry, args.get("options")
        )
    except radio_backend.Z2MOptionValidationError as exc:
        return _tool_error(str(exc)), "invalid_request", resolved.device.id
    after = {**before, **changes}
    if after == before:
        return (
            _tool_error("The requested Zigbee2MQTT options are already current."),
            "invalid_request",
            resolved.device.id,
        )
    return _ResolvedZ2MOptionChange(
        device=resolved.device,
        ieee=resolved.ieee,
        entry=entry,
        before=before,
        after=after,
        changes=changes,
        before_hash=before_hash,
    )


async def _resolve_z2m_property_change(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZ2MPropertyChange | tuple[dict, str, str]:
    """Resolve, ownership-check, validate, and conflict-check a direct write."""
    tool = "set_zigbee_device_property"
    resolved = _resolve_radio_device(args, access_key, hass, tool, require_write=True)
    if isinstance(resolved, tuple):
        return resolved
    if resolved.backend != radio_backend.BACKEND_Z2M:
        return (
            _tool_error("Direct exposed properties are available only for Zigbee2MQTT devices."),
            "invalid_request",
            resolved.device.id,
        )
    property_name = args.get("property")
    if not isinstance(property_name, str) or not property_name:
        return (
            _tool_error("property must be a non-empty exposed property name."),
            "invalid_request",
            resolved.device.id,
        )
    expected_hash = args.get("expected_hash")
    if (
        not isinstance(expected_hash, str)
        or len(expected_hash) != 64
        or any(char not in "0123456789abcdef" for char in expected_hash)
    ):
        return (
            _tool_error(
                "expected_hash must be the lowercase content_hash returned by get_radio_device's property_read."
            ),
            "invalid_request",
            resolved.device.id,
        )
    try:
        entry, _options, _options_hash = await radio_backend.async_z2m_device_snapshot(
            hass, resolved.ieee
        )
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", resolved.device.id
    if entry is None:
        return (
            _tool_error("Device is not on the Zigbee network."),
            "invalid_request",
            resolved.device.id,
        )
    definitions = radio_backend.z2m_exposed_property_map(entry)
    schema = definitions.get(property_name)
    if not isinstance(schema, dict):
        return (
            _tool_error("Unknown, ambiguous, or non-readable/writable exposed property."),
            "invalid_request",
            resolved.device.id,
        )
    access = schema.get("access")
    if isinstance(access, bool) or not isinstance(access, int) or access & 3 != 3:
        return (
            _tool_error("Unknown, ambiguous, or non-readable/writable exposed property."),
            "invalid_request",
            resolved.device.id,
        )
    coverage = _z2m_property_coverage(hass, resolved.device.id, entry)
    if property_name in coverage.owners:
        accessible = _accessible_entity_ids(access_key, hass)
        visible = sorted(set(coverage.owners[property_name]) & accessible)
        message = (
            f"Use Home Assistant entity {visible[0]} for this property."
            if visible
            else "Use the Home Assistant entity that owns this property."
        )
        return _tool_error(message), "invalid_request", resolved.device.id
    if property_name in coverage.ambiguous:
        return (
            _tool_error(
                "Direct fallback is unavailable because Home Assistant MQTT discovery ownership is ambiguous."
            ),
            "invalid_request",
            resolved.device.id,
        )
    try:
        before = await radio_backend.async_read_z2m_exposed_property(
            hass, entry, property_name, schema
        )
        after = radio_backend.validate_z2m_exposed_value(
            property_name, args.get("value"), schema
        )
    except (RadioError, radio_backend.Z2MPropertyValidationError) as exc:
        return _tool_error(str(exc)), "invalid_request", resolved.device.id
    before_hash = radio_backend.z2m_property_hash(property_name, before)
    if before_hash != expected_hash:
        return (
            _tool_error(
                "The Zigbee2MQTT property changed after it was read. Call get_radio_device again and retry with its new content_hash."
            ),
            "invalid_request",
            resolved.device.id,
        )
    if type(before) is type(after) and before == after:
        return (
            _tool_error("The requested Zigbee2MQTT property value is already current."),
            "invalid_request",
            resolved.device.id,
        )
    return _ResolvedZ2MPropertyChange(
        device=resolved.device,
        ieee=resolved.ieee,
        entry=entry,
        property_name=property_name,
        schema=schema,
        before=before,
        after=after,
        before_hash=before_hash,
    )


def _valid_content_hash(value: Any) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _radio_mesa_entities(
    hass: HomeAssistant, device_ids: Iterable[str], extra: Iterable[str] = ()
) -> list[str]:
    """Every entity an action on these devices must satisfy, children and disabled ones included.

    The action reaches the whole device, so neither enabled state nor a key's write scope narrows
    the set.
    """
    return sorted({
        *extra,
        *(entity_id for device_id in device_ids for entity_id in device_cascade_entity_ids(hass, device_id)),
    })


async def _radio_device_mesa_gate(
    hass: HomeAssistant,
    data: PhoenixData,
    access_key: AccessKeyRecord,
    devices: Sequence[Any],
    *,
    tool_name: str,
    service: str,
    service_data: dict[str, Any],
    args: dict,
    diff: Any,
    request_id: str,
    client_ip: str | None,
    extra_entities: Iterable[str] = (),
    resource: str | None = None,
    domain: str = "zigbee",
) -> tuple[dict, str, str] | list[str]:
    """Apply MESA to an action on whole Zigbee or Matter devices; the only gate of a radio tool.

    Returns the refusal or pending approval, else advisory warnings. Every entity of
    _radio_mesa_entities is evaluated, and one refusal stops the action.
    """
    # Called from the tool and again from its executor, where an approval satisfies Confirm for this
    # exact action and nothing stricter. A device with no registry entity cannot be judged: it warns
    # in advisory mode and is refused where policy must be met.
    device_ids = [device.id for device in devices]
    resource = resource or device_ids[0]
    entities = _radio_mesa_entities(hass, device_ids, extra_entities)
    unjudged = [device_id for device_id in device_ids if not device_cascade_entity_ids(hass, device_id)]
    warnings: list[str] = []
    if unjudged and data.store.get_settings().mesa_mode != MESA_MODE_OFF:
        if any(unresolved_context_refused(data, device_id) for device_id in unjudged):
            return _tool_refused_before_write(MESA_DENIED_MESSAGE), "denied", resource
        note_mesa_advisory([UNRESOLVED_CONTEXT_WARNING])
        warnings = [UNRESOLVED_CONTEXT_WARNING]
        if not entities:
            return warnings
    outcome = await async_apply_mesa_to_call(
        hass,
        data,
        access_key,
        domain=domain,
        service=service,
        service_data=service_data,
        entities=entities,
        request_id=request_id or tool_name,
        client_ip=client_ip,
        session_id=request_id or tool_name,
        confirm_approved=_approved_exec_ctx.get(),
        approval_tool_name=tool_name,
        approval_args=args,
        approval_diff=diff,
        require_all=True,
    )
    if outcome.blocked:
        fire_mesa_blocked_event(hass, access_key, outcome.blocked)
    if outcome.decision == "pending":
        return await _pending_or_inline(hass, data, access_key, outcome.approval)
    if outcome.decision == "deny":
        return _tool_refused_before_write(MESA_DENIED_MESSAGE), "denied", resource
    return [*warnings, *visible_reach_warnings(outcome.warnings, CallReach(entities), access_key, hass)]


def _same_radio_network(
    source: _ResolvedRadioDevice, target: _ResolvedRadioDevice
) -> bool:
    """Prove two registry devices belong to the same backend network."""
    if source.backend != target.backend:
        return False
    source_via = device_entry_value(source.device, "via_device_id")
    target_via = device_entry_value(target.device, "via_device_id")
    if source.backend == radio_backend.BACKEND_Z2M:
        return source_via is not None and source_via == target_via
    if source_via is not None or target_via is not None:
        return source_via is not None and source_via == target_via
    return bool(set(device_config_entry_ids(source.device)) & set(device_config_entry_ids(target.device)))


def _mqtt_discovery_payload(hass: HomeAssistant, entity_id: str) -> dict[str, Any] | None:
    """Return one MQTT entity's live discovery payload, or fail closed."""
    try:
        require_component(hass, "mqtt")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.mqtt.const import ATTR_DISCOVERY_PAYLOAD
        from homeassistant.components.mqtt.models import DATA_MQTT
    except ImportError:
        return None
    mqtt_data = hass.data.get(DATA_MQTT)
    debug_entities = getattr(mqtt_data, "debug_info_entities", None)
    entity_info = debug_entities.get(entity_id) if isinstance(debug_entities, dict) else None
    discovery_data = entity_info.get("discovery_data") if isinstance(entity_info, dict) else None
    payload = (
        discovery_data.get(ATTR_DISCOVERY_PAYLOAD)
        if isinstance(discovery_data, dict)
        else None
    )
    return payload if isinstance(payload, dict) else None


def _z2m_group_entity_ids(
    hass: HomeAssistant, name: str, accessible: set[str]
) -> tuple[str, ...]:
    """Resolve a retained Z2M group to exact HA MQTT discovery entities."""
    registry = er.async_get(hass)
    exact_topic = f"{Z2M_BASE_TOPIC}/{name}"
    found = []
    for entity_id in accessible:
        entry = registry.async_get(entity_id)
        if entry is None or entry.platform != "mqtt" or entry.disabled_by is not None:
            continue
        payload = _mqtt_discovery_payload(hass, entity_id)
        if payload is not None and payload.get("state_topic") == exact_topic:
            found.append(entity_id)
    return tuple(sorted(found))


def _group_entity_ids(
    hass: HomeAssistant,
    backend: str,
    configuration: dict[str, Any],
    accessible: set[str],
) -> tuple[str, ...]:
    if backend == radio_backend.BACKEND_Z2M:
        return _z2m_group_entity_ids(hass, configuration["name"], accessible)
    entity_ids = configuration.get("entity_ids")
    if not isinstance(entity_ids, list):
        return ()
    return tuple(
        sorted(
            entity_id
            for entity_id in entity_ids
            if isinstance(entity_id, str) and entity_id in accessible
        )
    )


def _scoped_zigbee_device_map(
    hass: HomeAssistant, accessible: set[str]
) -> dict[tuple[str, str], str]:
    """Map (backend, IEEE) to one visible registry device, failing collisions closed."""
    entity_registry = er.async_get(hass)
    visible_device_ids = {
        entry.device_id
        for entity_id in accessible
        if (entry := entity_registry.async_get(entity_id)) is not None
        and entry.device_id is not None
    }
    device_registry = dr.async_get(hass)
    candidates: dict[tuple[str, str], set[str]] = {}
    for device_id in visible_device_ids:
        device = device_registry.async_get(device_id)
        detected = (
            radio_backend.zigbee_backend_for_device(device)
            if device is not None
            else None
        )
        if detected is None:
            continue
        backend, ieee = detected
        candidates.setdefault((backend, ieee.lower()), set()).add(device_id)
    return {
        key: next(iter(device_ids))
        for key, device_ids in candidates.items()
        if len(device_ids) == 1
    }


def _resolved_group_view(
    hass: HomeAssistant,
    backend: str,
    configuration: dict[str, Any],
    accessible: set[str],
) -> _ResolvedZigbeeGroup | None:
    """Build one scoped group view; no accessible HA group entity means absent."""
    entity_ids = _group_entity_ids(hass, backend, configuration, accessible)
    if not entity_ids:
        return None
    visible_map = _scoped_zigbee_device_map(hass, accessible)
    visible_members: list[tuple[str, int]] = []
    hidden = 0
    for member in configuration["members"]:
        device_id = visible_map.get((backend, member["ieee"].lower()))
        if device_id is None:
            hidden += 1
        else:
            visible_members.append((device_id, member["endpoint"]))
    visible_members.sort()
    return _ResolvedZigbeeGroup(
        backend=backend,
        entity_id=entity_ids[0],
        entity_ids=entity_ids,
        configuration=configuration,
        content_hash=radio_backend.zigbee_group_hash(backend, configuration),
        visible_members=tuple(visible_members),
        hidden_member_count=hidden,
    )


async def _scoped_zigbee_groups(
    access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[list[_ResolvedZigbeeGroup], list[dict[str, str]]]:
    """Read every present backend and retain only accessible group entities."""
    accessible = set(_accessible_entity_ids(access_key, hass))
    groups: list[_ResolvedZigbeeGroup] = []
    errors: list[dict[str, str]] = []
    for backend in radio_backend.present_zigbee_backends(hass):
        try:
            configurations = await radio_backend.async_zigbee_groups(hass, backend)
        except RadioError as exc:
            errors.append({"backend": backend, "error": str(exc)})
            continue
        for configuration in configurations:
            resolved = _resolved_group_view(
                hass, backend, configuration, accessible
            )
            if resolved is not None:
                groups.append(resolved)
    groups.sort(key=lambda item: (item.backend, item.configuration["name"], item.entity_id))
    return groups, errors


async def _scoped_groupable_members(
    access_key: AccessKeyRecord, hass: HomeAssistant
) -> list[dict[str, Any]]:
    """Project exact groupable endpoints for visible devices on both backends."""
    accessible = set(_accessible_entity_ids(access_key, hass))
    visible = _scoped_zigbee_device_map(hass, accessible)
    by_key: dict[tuple[str, str], set[int]] = {}
    if radio_backend.BACKEND_Z2M in radio_backend.present_zigbee_backends(hass):
        try:
            raw_devices = await radio_backend.async_z2m_retained(
                hass, "bridge/devices"
            )
        except RadioError:
            raw_devices = []
        for entry in raw_devices if isinstance(raw_devices, list) else []:
            ieee = entry.get("ieee_address") if isinstance(entry, dict) else None
            device_id = (
                visible.get((radio_backend.BACKEND_Z2M, ieee.lower()))
                if isinstance(ieee, str)
                else None
            )
            if device_id is None:
                continue
            try:
                configuration = radio_backend.z2m_radio_configuration(entry)
            except radio_backend.Z2MRadioConfigurationError:
                continue
            endpoints = {
                endpoint["endpoint"]
                for endpoint in configuration["endpoints"]
                if "genGroups" in endpoint["input_clusters"]
            }
            if endpoints:
                by_key[(radio_backend.BACKEND_Z2M, device_id)] = endpoints
    if radio_backend.BACKEND_ZHA in radio_backend.present_zigbee_backends(hass):
        try:
            raw_groupable = await radio_backend.async_zha_groupable_devices(hass)
        except RadioError:
            raw_groupable = []
        for item in raw_groupable:
            device = item.get("device")
            ieee = device.get("ieee") if isinstance(device, dict) else None
            endpoint = item.get("endpoint_id")
            device_id = (
                visible.get((radio_backend.BACKEND_ZHA, ieee.lower()))
                if isinstance(ieee, str)
                else None
            )
            if (
                device_id is not None
                and isinstance(endpoint, int)
                and not isinstance(endpoint, bool)
                and 1 <= endpoint <= 254
            ):
                by_key.setdefault((radio_backend.BACKEND_ZHA, device_id), set()).add(
                    endpoint
                )
    return [
        {"backend": backend, "device_id": device_id, "endpoints": sorted(endpoints)}
        for (backend, device_id), endpoints in sorted(by_key.items())
    ]


def _project_zigbee_group(group: _ResolvedZigbeeGroup) -> dict[str, Any]:
    """Project one group without any group id, IEEE address, or MQTT topic."""
    return {
        "backend": group.backend,
        "name": group.configuration["name"],
        "group_entity_ids": list(group.entity_ids),
        "members": [
            {"device_id": device_id, "endpoint": endpoint}
            for device_id, endpoint in group.visible_members
        ],
        "hidden_member_count": group.hidden_member_count,
        "scene_count": len(group.configuration.get("scenes", [])),
        "content_hash": group.content_hash,
        "fully_scoped": group.hidden_member_count == 0,
    }


async def _resolve_zigbee_group(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    tool: str,
    *,
    require_write: bool,
) -> _ResolvedZigbeeGroup | tuple[dict, str, str]:
    """Resolve a caller's HA group entity to one exact backend group."""
    entity_id = args.get("group_entity_id")
    if not isinstance(entity_id, str) or not entity_id:
        return _tool_error("group_entity_id is required."), "invalid_request", tool
    permission = resolve(entity_id, access_key, hass)
    if permission not in {Permission.READ, Permission.WRITE}:
        return _tool_error("Group not found."), "not_found", entity_id
    if require_write and permission != Permission.WRITE:
        return (
            _tool_error("Read-only access to this group; membership changes need write access."),
            "denied",
            entity_id,
        )
    groups, _errors = await _scoped_zigbee_groups(access_key, hass)
    matches = [group for group in groups if entity_id in group.entity_ids]
    if len(matches) != 1:
        return _tool_error("Group not found."), "not_found", entity_id
    return dataclasses.replace(matches[0], entity_id=entity_id)


async def _groupable_endpoints(
    hass: HomeAssistant,
    backend: str,
    devices: tuple[_ResolvedRadioDevice, ...],
) -> dict[str, set[int]]:
    """Return exact groupable endpoints for already-scoped devices."""
    if backend == radio_backend.BACKEND_Z2M:
        result: dict[str, set[int]] = {}
        for device in devices:
            entry = await radio_backend.async_z2m_device_entry(hass, device.ieee)
            if entry is None:
                raise RadioError("A selected device is no longer on the Zigbee network.")
            configuration = radio_backend.z2m_radio_configuration(entry)
            result[device.ieee.lower()] = {
                endpoint["endpoint"]
                for endpoint in configuration["endpoints"]
                if "genGroups" in endpoint["input_clusters"]
            }
        return result
    raw = await radio_backend.async_zha_groupable_devices(hass)
    wanted = {device.ieee.lower() for device in devices}
    result = {ieee: set() for ieee in wanted}
    for item in raw:
        raw_device = item.get("device")
        ieee = raw_device.get("ieee") if isinstance(raw_device, dict) else None
        endpoint = item.get("endpoint_id")
        if isinstance(ieee, str) and ieee.lower() in wanted:
            if (
                isinstance(endpoint, bool)
                or not isinstance(endpoint, int)
                or not 1 <= endpoint <= 254
            ):
                continue
            result[ieee.lower()].add(endpoint)
    return result


def _group_member_args(args: dict) -> list[dict[str, Any]] | None:
    members = args.get("members")
    if not isinstance(members, list) or not 1 <= len(members) <= 32:
        return None
    return members if all(
        isinstance(item, dict) and set(item) == {"device_id", "endpoint"}
        and isinstance(item["device_id"], str) and item["device_id"]
        and isinstance(item["endpoint"], int) and not isinstance(item["endpoint"], bool)
        and 1 <= item["endpoint"] <= 254 for item in members
    ) else None


async def _resolve_group_members(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    tool: str,
    *,
    require_groupable: bool = True,
) -> _ResolvedGroupMembers | tuple[dict, str, str]:
    raw_members = _group_member_args(args)
    if raw_members is None:
        return _tool_error("members must contain 1 to 32 device/endpoint objects."), "invalid_request", tool
    devices: list[_ResolvedRadioDevice] = []
    endpoints: list[int] = []
    seen: set[tuple[str, int]] = set()
    for index, item in enumerate(raw_members):
        resolved = _resolve_radio_device(
            {"device_id": item.get("device_id")}, access_key, hass, tool, require_write=True
        )
        if isinstance(resolved, tuple):
            return resolved
        endpoint = item.get("endpoint")
        if isinstance(endpoint, bool) or not isinstance(endpoint, int) or not 1 <= endpoint <= 254:
            return _tool_error(f"members[{index}].endpoint must be an integer from 1 to 254."), "invalid_request", tool
        key = (resolved.device.id, endpoint)
        if key in seen:
            return _tool_error("members must not contain duplicates."), "invalid_request", tool
        seen.add(key)
        devices.append(resolved)
        endpoints.append(endpoint)
    first = devices[0]
    if any(not _same_radio_network(first, device) for device in devices[1:]):
        return _tool_error("All members must belong to the same Zigbee network."), "invalid_request", tool
    if require_groupable:
        try:
            allowed = await _groupable_endpoints(hass, first.backend, tuple(devices))
        except (RadioError, radio_backend.Z2MRadioConfigurationError) as exc:
            return _tool_error(str(exc)), "invalid_request", tool
        for device, endpoint in zip(devices, endpoints, strict=True):
            if endpoint not in allowed.get(device.ieee.lower(), set()):
                return (
                    _tool_error(
                        f"Endpoint {endpoint} is not groupable on device {device.device.id}."
                    ),
                    "invalid_request",
                    tool,
                )
    return _ResolvedGroupMembers(tuple(devices), tuple(endpoints))


def _group_change_entities(change: _ResolvedZigbeeGroupChange) -> tuple[list[Any], tuple[str, ...]]:
    """The devices a group change reaches, and the group entity when one exists yet."""
    devices = [member.device for member in change.members]
    return devices, (change.group.entity_id,) if change.group is not None else ()


def _zigbee_group_summary_op(change: _ResolvedZigbeeGroupChange) -> str:
    """The summary variant for a group change, one template per operation."""
    # Separate templates let each language conjugate its own: membership edits and removing the
    # whole group are different sentences though both carry operation "remove".
    if change.tool_name == "set_zigbee_group_members":
        return "add_members" if change.operation == "add" else "remove_members"
    return "create" if change.operation == "create" else "delete"


async def _resolve_create_zigbee_group(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZigbeeGroupChange | tuple[dict, str, str]:
    tool = "create_zigbee_group"
    try:
        name = radio_backend.validate_zigbee_group_name(args.get("name"))
    except radio_backend.ZigbeeGroupConfigurationError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    resolved_members = await _resolve_group_members(args, access_key, hass, tool)
    if isinstance(resolved_members, tuple):
        return resolved_members
    devices, endpoints = resolved_members.devices, resolved_members.endpoints
    backend = devices[0].backend
    if backend == radio_backend.BACKEND_Z2M and name.lower() == "bridge":
        return (
            _tool_error("bridge is reserved by Zigbee2MQTT and cannot be used as a group name."),
            "invalid_request",
            tool,
        )
    try:
        current = await radio_backend.async_zigbee_groups(hass, backend)
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", tool
    if any(group["name"] == name for group in current):
        return _tool_error("A Zigbee group with that name already exists."), "invalid_request", tool
    return _ResolvedZigbeeGroupChange(
        tool_name=tool,
        operation="create",
        backend=backend,
        name=name,
        group=None,
        members=devices,
        endpoints=endpoints,
        before_hash=None,
    )


async def _resolve_set_zigbee_group_members(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZigbeeGroupChange | tuple[dict, str, str]:
    tool = "set_zigbee_group_members"
    operation = args.get("operation")
    if operation not in {"add", "remove"}:
        return _tool_error("operation must be add or remove."), "invalid_request", tool
    group = await _resolve_zigbee_group(args, access_key, hass, tool, require_write=True)
    if isinstance(group, tuple):
        return group
    expected_hash = args.get("expected_hash")
    if not _valid_content_hash(expected_hash):
        return _tool_error("expected_hash must be the lowercase content_hash from get_zigbee_groups."), "invalid_request", tool
    if expected_hash != group.content_hash:
        return (
            _tool_error("The Zigbee group changed after it was read. Call get_zigbee_groups again and retry."),
            "invalid_request",
            group.entity_id,
        )
    resolved_members = await _resolve_group_members(
        args,
        access_key,
        hass,
        tool,
        require_groupable=operation == "add",
    )
    if isinstance(resolved_members, tuple):
        return resolved_members
    devices, endpoints = resolved_members.devices, resolved_members.endpoints
    if any(device.backend != group.backend for device in devices):
        return _tool_error("Group and members must use the same Zigbee backend."), "invalid_request", group.entity_id
    current = {
        (member["ieee"].lower(), member["endpoint"])
        for member in group.configuration["members"]
    }
    requested = {
        (device.ieee.lower(), endpoint)
        for device, endpoint in zip(devices, endpoints, strict=True)
    }
    if operation == "add" and current & requested:
        return _tool_error("One or more selected endpoints are already group members."), "invalid_request", group.entity_id
    if operation == "remove" and requested - current:
        return _tool_error("One or more selected endpoints are not group members."), "invalid_request", group.entity_id
    if operation == "remove" and requested == current:
        return (
            _tool_error("Removing every member would leave an unanchored group; use remove_zigbee_group instead."),
            "invalid_request",
            group.entity_id,
        )
    return _ResolvedZigbeeGroupChange(
        tool_name=tool,
        operation=operation,
        backend=group.backend,
        name=group.configuration["name"],
        group=group,
        members=devices,
        endpoints=endpoints,
        before_hash=group.content_hash,
    )


async def _resolve_remove_zigbee_group(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZigbeeGroupChange | tuple[dict, str, str]:
    tool = "remove_zigbee_group"
    group = await _resolve_zigbee_group(args, access_key, hass, tool, require_write=True)
    if isinstance(group, tuple):
        return group
    expected_hash = args.get("expected_hash")
    if not _valid_content_hash(expected_hash) or expected_hash != group.content_hash:
        return (
            _tool_error("The Zigbee group changed after it was read. Call get_zigbee_groups again and retry with its content_hash."),
            "invalid_request",
            group.entity_id,
        )
    if group.hidden_member_count:
        return (
            _tool_error("The group has members outside this access key's scope and cannot be removed safely."),
            "denied",
            group.entity_id,
        )
    devices: list[_ResolvedRadioDevice] = []
    endpoints: list[int] = []
    for device_id, endpoint in group.visible_members:
        resolved = _resolve_radio_device(
            {"device_id": device_id}, access_key, hass, tool, require_write=True
        )
        if isinstance(resolved, tuple):
            return resolved
        devices.append(resolved)
        endpoints.append(endpoint)
    device_tuple = tuple(devices)
    return _ResolvedZigbeeGroupChange(
        tool_name=tool,
        operation="remove",
        backend=group.backend,
        name=group.configuration["name"],
        group=group,
        members=device_tuple,
        endpoints=tuple(endpoints),
        before_hash=group.content_hash,
    )


async def _resolve_zigbee_binding_change(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZigbeeBindingChange | tuple[dict, str, str]:
    """Resolve both scoped devices and validate one backend binding change."""
    tool = "set_zigbee_binding"
    operation = args.get("operation")
    if operation not in {"bind", "unbind"}:
        return _tool_error("operation must be bind or unbind."), "invalid_request", tool
    source_id = args.get("source_device_id")
    target_id = args.get("target_device_id")
    source = _resolve_radio_device(
        {"device_id": source_id}, access_key, hass, tool, require_write=True
    )
    if isinstance(source, tuple):
        return source
    target = _resolve_radio_device(
        {"device_id": target_id}, access_key, hass, tool, require_write=True
    )
    if isinstance(target, tuple):
        return target
    if source.device.id == target.device.id:
        return (
            _tool_error("Source and target must be different Zigbee devices."),
            "invalid_request",
            source.device.id,
        )
    if not _same_radio_network(source, target):
        return (
            _tool_error("Source and target must belong to the same Zigbee network."),
            "invalid_request",
            source.device.id,
        )
    if source.backend == radio_backend.BACKEND_ZHA:
        z2m_only = (
            "source_endpoint",
            "target_endpoint",
            "clusters",
            "expected_source_hash",
            "expected_target_hash",
        )
        if any(args.get(key) is not None for key in z2m_only):
            return (
                _tool_error(
                    "For ZHA, omit endpoints, clusters, and hashes; ZHA selects all compatible bindings internally."
                ),
                "invalid_request",
                source.device.id,
            )
        return _ResolvedZigbeeBindingChange(
            operation=operation,
            backend=source.backend,
            source=source,
            target=target,
            source_endpoint=None,
            target_endpoint=None,
            clusters=(),
            source_entry=None,
            target_entry=None,
            source_before=None,
            target_before=None,
            source_hash=None,
            target_hash=None,
        )

    expected_source_hash = args.get("expected_source_hash")
    expected_target_hash = args.get("expected_target_hash")
    if not _valid_content_hash(expected_source_hash) or not _valid_content_hash(
        expected_target_hash
    ):
        return (
            _tool_error(
                "Zigbee2MQTT bindings require expected_source_hash and expected_target_hash from get_radio_device radio_configuration."
            ),
            "invalid_request",
            source.device.id,
        )
    try:
        (source_entry, _source_options, _), (target_entry, _target_options, _) = (
            await asyncio.gather(
                radio_backend.async_z2m_device_snapshot(hass, source.ieee),
                radio_backend.async_z2m_device_snapshot(hass, target.ieee),
            )
        )
        if source_entry is None or target_entry is None:
            raise RadioError("Source or target is no longer on the Zigbee network.")
        (
            source_endpoint,
            target_endpoint,
            clusters,
            source_before,
            target_before,
        ) = radio_backend.validate_z2m_binding(
            source_entry,
            target_entry,
            target_ieee=target.ieee,
            source_endpoint=args.get("source_endpoint"),
            target_endpoint=args.get("target_endpoint"),
            clusters=args.get("clusters"),
            operation=operation,
        )
    except (RadioError, radio_backend.Z2MRadioConfigurationError) as exc:
        return _tool_error(str(exc)), "invalid_request", source.device.id
    source_hash = radio_backend.z2m_radio_configuration_hash(source_before)
    target_hash = radio_backend.z2m_radio_configuration_hash(target_before)
    if expected_source_hash != source_hash or expected_target_hash != target_hash:
        return (
            _tool_error(
                "A Zigbee2MQTT endpoint, binding, or reporting configuration changed after it was read. "
                "Call get_radio_device for both devices and retry with the new hashes."
            ),
            "invalid_request",
            source.device.id,
        )
    return _ResolvedZigbeeBindingChange(
        operation=operation,
        backend=source.backend,
        source=source,
        target=target,
        source_endpoint=source_endpoint,
        target_endpoint=target_endpoint,
        clusters=clusters,
        source_entry=source_entry,
        target_entry=target_entry,
        source_before=source_before,
        target_before=target_before,
        source_hash=source_hash,
        target_hash=target_hash,
    )


async def _resolve_zigbee_reporting_change(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedZigbeeReportingChange | tuple[dict, str, str]:
    """Resolve and conflict-check one Zigbee2MQTT reporting update."""
    tool = "configure_zigbee_reporting"
    resolved = _resolve_radio_device(args, access_key, hass, tool, require_write=True)
    if isinstance(resolved, tuple):
        return resolved
    if resolved.backend != radio_backend.BACKEND_Z2M:
        return (
            _tool_error(
                "Targeted reporting configuration is available only for Zigbee2MQTT devices; use reinterview_radio_device for ZHA."
            ),
            "invalid_request",
            resolved.device.id,
        )
    expected_hash = args.get("expected_hash")
    if not _valid_content_hash(expected_hash):
        return (
            _tool_error(
                "expected_hash must be the lowercase radio_configuration.content_hash from get_radio_device."
            ),
            "invalid_request",
            resolved.device.id,
        )
    try:
        entry, _options, _ = await radio_backend.async_z2m_device_snapshot(
            hass, resolved.ieee
        )
        if entry is None:
            raise RadioError("Device is not on the Zigbee network.")
        before, desired = radio_backend.validate_z2m_reporting(
            entry,
            endpoint=args.get("endpoint"),
            cluster=args.get("cluster"),
            attribute=args.get("attribute"),
            minimum_report_interval=args.get("minimum_report_interval"),
            maximum_report_interval=args.get("maximum_report_interval"),
            reportable_change=args.get("reportable_change"),
        )
    except (RadioError, radio_backend.Z2MRadioConfigurationError) as exc:
        return _tool_error(str(exc)), "invalid_request", resolved.device.id
    before_hash = radio_backend.z2m_radio_configuration_hash(before)
    if expected_hash != before_hash:
        return (
            _tool_error(
                "The Zigbee2MQTT endpoint, binding, or reporting configuration changed after it was read. "
                "Call get_radio_device again and retry with its new hash."
            ),
            "invalid_request",
            resolved.device.id,
        )
    return _ResolvedZigbeeReportingChange(
        device=resolved.device,
        ieee=resolved.ieee,
        entry=entry,
        before=before,
        before_hash=before_hash,
        desired=desired,
    )


@dataclasses.dataclass(frozen=True)
class _ResolvedPermitJoin:
    """Validated permit_zigbee_join args; backend and duration always present."""

    backend: str
    duration: int
    router_ieee: str | None = None
    router_label: str | None = None


def _resolve_topology_scan(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedTopologyScan | tuple[dict, str, str]:
    """Validate the backend and capture only devices visible to this access key."""
    tool = SCAN_TOOL
    backend = args.get("backend")
    if backend is not None and backend not in radio_backend.ZIGBEE_BACKENDS:
        return _tool_error("backend must be one of: z2m, zha."), "invalid_request", tool
    present = radio_backend.present_zigbee_backends(hass)
    if backend is None:
        if not present:
            return _tool_error("No Zigbee network is available."), "invalid_request", tool
        if len(present) > 1:
            return (
                _tool_error("Both Zigbee backends are present; pass backend: z2m or zha."),
                "invalid_request",
                tool,
            )
        backend = present[0]
    elif backend not in present:
        return _tool_error("That Zigbee backend is not available."), "invalid_request", tool

    accessible = _accessible_entity_ids(access_key, hass)
    scoped = _scoped_zigbee_device_map(hass, accessible)
    visible_map = {
        ieee: device_id
        for (candidate_backend, ieee), device_id in scoped.items()
        if candidate_backend == backend
    }
    if not visible_map:
        return (
            _tool_error("No Zigbee devices on that backend are accessible to this access key."),
            "invalid_request",
            tool,
        )
    return _ResolvedTopologyScan(backend=backend, visible_map=visible_map)


def _resolve_permit_join(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _ResolvedPermitJoin | tuple[dict, str, str]:
    """Validate permit_zigbee_join args into a _ResolvedPermitJoin, or the tool error.

    Shared by pre-gate, diff builder and executor. The optional router needs only read visibility,
    and with both backends and no router, backend is required.
    """
    duration_raw = args.get("duration", 60)
    if isinstance(duration_raw, str) and duration_raw.strip().lstrip("-").isdigit():
        duration_raw = int(duration_raw)
    if isinstance(duration_raw, bool) or not isinstance(duration_raw, int) or not 0 <= duration_raw <= 254:
        return _tool_error("duration must be an integer between 0 and 254."), "invalid_request", "permit_zigbee_join"
    backend = args.get("backend")
    if backend is not None and backend not in radio_backend.ZIGBEE_BACKENDS:
        return _tool_error("backend must be one of: z2m, zha."), "invalid_request", "permit_zigbee_join"
    router_ieee = None
    router_label = None
    if args.get("device_id"):
        resolved = _resolve_radio_device(
            args, access_key, hass, "permit_zigbee_join", require_write=False
        )
        if isinstance(resolved, tuple):
            return resolved
        device, dev_backend, ieee = resolved.device, resolved.backend, resolved.ieee
        if backend is not None and backend != dev_backend:
            return _tool_error("The router device belongs to the other Zigbee backend."), "invalid_request", "permit_zigbee_join"
        backend = dev_backend
        router_ieee = ieee
        router_label = device.name_by_user or device.name or ieee
    present = radio_backend.present_zigbee_backends(hass)
    if backend is None:
        if not present:
            return _tool_error("No Zigbee network is available."), "invalid_request", "permit_zigbee_join"
        if len(present) > 1:
            return _tool_error("Both Zigbee backends are present; pass backend: z2m or zha."), "invalid_request", "permit_zigbee_join"
        backend = present[0]
    elif backend not in present:
        return _tool_error("That Zigbee backend is not available."), "invalid_request", "permit_zigbee_join"
    return _ResolvedPermitJoin(backend, duration_raw, router_ieee, router_label)


async def _build_diff_permit_zigbee_join(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> dict:
    permit = _resolve_permit_join(args, access_key, hass)
    if isinstance(permit, tuple):
        return {"kind": "system_action", **_summary("zigbee_permit"), "preview": {}}
    backend, duration, router_label = permit.backend, permit.duration, permit.router_label
    if duration == 0:
        fields = _summary("zigbee_permit.close")
        warning = "Closes the join window immediately."
    else:
        fields = _summary("zigbee_permit.open", duration=duration)
        warning = "Any nearby Zigbee device can join while the network is open."
    preview: dict[str, Any] = {"duration": duration, "backend": backend, "warning": warning}
    if router_label:
        preview["via_device"] = router_label
    return {
        "kind": "system_action",
        **fields,
        "target": {"type": "system", "id": f"zigbee:{backend}", "label": "Zigbee network"},
        "preview": preview,
    }


async def _build_diff_scan_zigbee_topology(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> dict:
    """Approval preview for the active mesh scan."""
    resolved = _resolve_topology_scan(args, access_key, hass)
    if isinstance(resolved, tuple):
        return {
            "kind": "system_action",
            **_summary("zigbee_topology"),
            "preview": {},
        }
    # The title and body name the backend as the reader knows it, not by its stored slug.
    backend_name = "Zigbee2MQTT" if resolved.backend == "z2m" else "ZHA"
    return {
        "kind": "system_action",
        **_summary("zigbee_topology.backend", backend=backend_name),
        "target": {
            "type": "system",
            "id": f"zigbee:{resolved.backend}",
            "label": "Zigbee network",
        },
        "preview": {
            "backend": resolved.backend,
            "visible_device_count": len(resolved.visible_map),
            "target_semantics": "dynamic_accessible_devices",
            "target_membership": "may_change",
            "routes": False,
            "warning": (
                "This actively queries Zigbee routers. The mesh may be less responsive "
                "while the scan runs, normally 10 seconds to 2 minutes."
            ),
        },
    }


def _radio_device_diff_preview(device: Any, ieee: str) -> dict:
    return {
        "device": device.name_by_user or device.name or ieee,
        "ieee": ieee,
        # Read from the public representation: on a child device these are
        # compatibility shims that report every read.
        "manufacturer": device_entry_value(device, "manufacturer"),
        "model": device_entry_value(device, "model"),
    }


async def _build_diff_reconfigure_zigbee_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> dict:
    resolved = _resolve_radio_device(
        args, access_key, hass, REINTERVIEW_TOOL, require_write=True
    )
    if isinstance(resolved, tuple):
        return {"kind": "system_action", **_summary("zigbee_reconfigure"), "preview": {}}
    device, ieee = resolved.device, resolved.ieee
    preview = _radio_device_diff_preview(device, ieee)
    # ZHA re-interviews, reading the endpoints again; Zigbee2MQTT's device/configure only applies
    # the converter's bindings and reporting again.
    z2m = resolved.backend == radio_backend.BACKEND_Z2M
    preview["note"] = (
        "Applies the device's bindings and reporting again; it may be briefly unresponsive. Battery devices must be awake."
        if z2m else
        "Re-interviews the device; it may be briefly unresponsive. Battery devices must be awake."
    )
    label = preview["device"]
    return {
        "kind": "system_action",
        **_summary("zigbee_reconfigure.device.z2m" if z2m else "zigbee_reconfigure.device", label=label),
        "target": {"type": "device", "id": device.id, "label": label},
        "preview": preview,
    }


async def _build_diff_set_zigbee_device_options(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    change: _ResolvedZ2MOptionChange | None = None,
) -> dict:
    if change is None:
        resolved_change = await _resolve_z2m_option_change(args, access_key, hass)
    else:
        resolved_change = change
    if isinstance(resolved_change, tuple):
        return {
            "kind": "config_diff",
            **_summary("zigbee_options"),
            "before": "{}",
            "after": "{}",
            "preview": {},
        }
    change = resolved_change
    label = change.device.name_by_user or change.device.name or change.ieee
    keys = sorted(change.changes)
    return {
        "kind": "config_diff",
        **_summary(
            "zigbee_options.device", label=label, keys=", ".join(keys)
        ),
        "target": {
            "type": "device",
            "id": change.device.id,
            "label": label,
        },
        "before": _truncate(json.dumps(change.before, indent=2, default=str)),
        "after": _truncate(json.dumps(change.after, indent=2, default=str)),
        "preview": {
            "backend": radio_backend.BACKEND_Z2M,
            "changed_keys": keys,
            "content_hash": change.before_hash,
            "warning": (
                "Some options require a Zigbee2MQTT restart. Phoenix reports that "
                "requirement but does not restart Zigbee2MQTT automatically."
            ),
        },
    }


async def _build_diff_set_zigbee_device_property(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    change: _ResolvedZ2MPropertyChange | None = None,
) -> dict:
    """Approval preview for one exact direct exposed-property change."""
    resolved_change = change or await _resolve_z2m_property_change(args, access_key, hass)
    if isinstance(resolved_change, tuple):
        return {
            "kind": "config_diff",
            **_summary("zigbee_property"),
            "before": "null",
            "after": "null",
            "preview": {},
        }
    change = resolved_change
    label = change.device.name_by_user or change.device.name or change.ieee
    preview: dict[str, Any] = {
        "backend": radio_backend.BACKEND_Z2M,
        "property": change.property_name,
        "content_hash": change.before_hash,
        "warning": (
            "This bypasses Home Assistant's entity layer only because MQTT discovery proves no entity owns the property."
        ),
    }
    mesa_note = _mesa_confirm_annotation(
        access_key,
        hass,
        [("zigbee", "set_property", _radio_mesa_entities(hass, [change.device.id]))],
    )
    if mesa_note:
        preview["mesa"] = mesa_note
    return {
        "kind": "config_diff",
        **_summary(
            "zigbee_property.device",
            label=label,
            property=change.property_name,
        ),
        "target": {"type": "device", "id": change.device.id, "label": label},
        "before": _truncate(json.dumps(change.before, indent=2, default=str)),
        "after": _truncate(json.dumps(change.after, indent=2, default=str)),
        "preview": preview,
    }


async def _build_diff_set_zigbee_binding(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    change: _ResolvedZigbeeBindingChange | None = None,
) -> dict:
    """Approval preview for one registry-scoped binding relationship."""
    resolved = change or await _resolve_zigbee_binding_change(args, access_key, hass)
    if isinstance(resolved, tuple):
        return {
            "kind": "config_diff",
            **_summary("zigbee_binding"),
            "before": "{}",
            "after": "{}",
            "preview": {},
        }
    change = resolved
    source_label = (
        change.source.device.name_by_user
        or change.source.device.name
        or change.source.device.id
    )
    target_label = (
        change.target.device.name_by_user
        or change.target.device.name
        or change.target.device.id
    )
    before = {
        "bound": change.operation == "unbind",
        "source_device_id": change.source.device.id,
        "target_device_id": change.target.device.id,
    }
    after = {**before, "bound": change.operation == "bind"}
    if change.backend == radio_backend.BACKEND_Z2M:
        before.update(
            {
                "source_endpoint": change.source_endpoint,
                "target_endpoint": change.target_endpoint,
                "clusters": list(change.clusters),
            }
        )
        after.update(
            {
                "source_endpoint": change.source_endpoint,
                "target_endpoint": change.target_endpoint,
                "clusters": list(change.clusters),
            }
        )
    preview: dict[str, Any] = {
        "backend": change.backend,
        "operation": change.operation,
        "source": {
            "device_id": change.source.device.id,
            "label": source_label,
        },
        "target_device": {
            "device_id": change.target.device.id,
            "label": target_label,
        },
        "warning": (
            "Binding changes direct device control that can operate without Home Assistant. "
            "Wake battery-powered source devices immediately before approval."
        ),
    }
    if change.backend == radio_backend.BACKEND_ZHA:
        preview["selection"] = "ZHA will derive every compatible endpoint and cluster."
    mesa_note = _mesa_confirm_annotation(
        access_key,
        hass,
        [("zigbee", "set_binding", _radio_mesa_entities(hass, [change.source.device.id, change.target.device.id]))],
    )
    if mesa_note:
        preview["mesa"] = mesa_note
    return {
        "kind": "config_diff",
        **_summary(
            f"zigbee_binding.devices.{change.operation}",
            source=source_label,
            target=target_label,
        ),
        "target": {
            "type": "device",
            "id": change.source.device.id,
            "label": source_label,
        },
        "before": _truncate(json.dumps(before, indent=2)),
        "after": _truncate(json.dumps(after, indent=2)),
        "preview": preview,
    }


def _group_change_states(
    change: _ResolvedZigbeeGroupChange,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Build safe before/after approval states from registry identifiers only."""
    selected = [
        {"device_id": device.device.id, "endpoint": endpoint}
        for device, endpoint in zip(change.members, change.endpoints, strict=True)
    ]
    if change.group is None:
        return None, {"name": change.name, "members": selected}
    before_members = [
        {"device_id": device_id, "endpoint": endpoint}
        for device_id, endpoint in change.group.visible_members
    ]
    before = {
        "name": change.name,
        "group_entity_id": change.group.entity_id,
        "members": before_members,
        "hidden_member_count": change.group.hidden_member_count,
    }
    if change.tool_name == "remove_zigbee_group":
        return before, None
    selected_keys = {(item["device_id"], item["endpoint"]) for item in selected}
    if change.operation == "add":
        after_members = before_members + selected
    else:
        after_members = [
            item
            for item in before_members
            if (item["device_id"], item["endpoint"]) not in selected_keys
        ]
    after_members.sort(key=lambda item: (item["device_id"], item["endpoint"]))
    return before, {**before, "members": after_members}


async def _build_diff_zigbee_group(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    tool_name: str,
    change: _ResolvedZigbeeGroupChange | None = None,
) -> dict:
    resolver = {
        "create_zigbee_group": _resolve_create_zigbee_group,
        "set_zigbee_group_members": _resolve_set_zigbee_group_members,
        "remove_zigbee_group": _resolve_remove_zigbee_group,
    }[tool_name]
    resolved = change or await resolver(args, access_key, hass)
    if isinstance(resolved, tuple):
        return {
            "kind": "config_diff",
            **_summary("zigbee_group"),
            "before": "null",
            "after": "null",
            "preview": {},
        }
    change = resolved
    before, after = _group_change_states(change)
    preview: dict[str, Any] = {
        "backend": change.backend,
        "operation": change.operation,
        "member_count": len(change.members),
        "warning": (
            "Zigbee group membership changes which devices respond together even when Home Assistant is unavailable."
        ),
    }
    if change.before_hash:
        preview["content_hash"] = change.before_hash
    devices, group_entity = _group_change_entities(change)
    mesa_note = _mesa_confirm_annotation(
        access_key,
        hass,
        [("zigbee", f"group_{change.operation}", _radio_mesa_entities(hass, [d.id for d in devices], group_entity))],
    )
    if mesa_note:
        preview["mesa"] = mesa_note
    target = (
        {
            "type": "entity",
            "id": change.group.entity_id,
            "label": change.name,
        }
        if change.group is not None
        else {
            "type": "device",
            "id": change.members[0].device.id,
            "label": change.name,
        }
    )
    return {
        "kind": "config_diff",
        **_summary(f"zigbee_group.named.{_zigbee_group_summary_op(change)}", name=change.name),
        "target": target,
        "before": _truncate(json.dumps(before, indent=2)),
        "after": _truncate(json.dumps(after, indent=2)),
        "preview": preview,
    }


async def _build_diff_configure_zigbee_reporting(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    *,
    change: _ResolvedZigbeeReportingChange | None = None,
) -> dict:
    """Approval preview for one exact reporting record."""
    resolved = change or await _resolve_zigbee_reporting_change(args, access_key, hass)
    if isinstance(resolved, tuple):
        return {
            "kind": "config_diff",
            **_summary("zigbee_reporting"),
            "before": "null",
            "after": "null",
            "preview": {},
        }
    change = resolved
    label = change.device.name_by_user or change.device.name or change.device.id
    endpoint = next(
        item
        for item in change.before["endpoints"]
        if item["endpoint"] == change.desired["endpoint"]
    )
    before = next(
        (
            item
            for item in endpoint["configured_reportings"]
            if item["cluster"] == change.desired["cluster"]
            and item["attribute"] == change.desired["attribute"]
        ),
        None,
    )
    return {
        "kind": "config_diff",
        **_summary(
            "zigbee_reporting.device",
            label=label,
            cluster=change.desired["cluster"],
            attribute=change.desired["attribute"],
        ),
        "target": {"type": "device", "id": change.device.id, "label": label},
        "before": _truncate(json.dumps(before, indent=2, default=str)),
        "after": _truncate(json.dumps(change.desired, indent=2, default=str)),
        "preview": {
            "backend": radio_backend.BACKEND_Z2M,
            "content_hash": change.before_hash,
            "warning": (
                "Short reporting intervals can increase Zigbee traffic and drain battery devices. "
                "A maximum interval of 65535 disables reporting for this attribute."
            ),
        },
    }


async def _build_diff_remove_zigbee_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> dict:
    resolved = _resolve_radio_device(
        args, access_key, hass, "remove_zigbee_device", require_write=True
    )
    if isinstance(resolved, tuple):
        return {"kind": "system_action", **_summary("zigbee_remove"), "preview": {}}
    device, ieee = resolved.device, resolved.ieee
    preview = _radio_device_diff_preview(device, ieee)
    # The approval diff is admin-only, so it lists all of the device's registry
    # entities (not just the access-key-visible ones) plus any MESA control modes:
    # the reviewer should see the full blast radius of dropping the device.
    entries = er.async_entries_for_device(er.async_get(hass), device.id, include_disabled_entities=True)
    preview["entities"] = sorted(entry.entity_id for entry in entries)
    mesa_modes = {}
    for entry in entries:
        mode = entity_control_mode(data.mesa, access_key, entry.entity_id)
        if mode is not None:
            mesa_modes[entry.entity_id] = mode
    if mesa_modes:
        preview["mesa_control_modes"] = mesa_modes
    preview["warning"] = "Device must be re-paired to rejoin; its entities become unavailable."
    label = preview["device"]
    return {
        "kind": "system_action",
        **_summary("zigbee_remove.device", label=label),
        "target": {"type": "device", "id": device.id, "label": label},
        "preview": preview,
    }


async def _tool_get_radio_network(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: report every radio network present (safe projection only).

    A key that sees what HA sees also gets the Bluetooth network (scanners and a
    bounded nearby snapshot) and the serial port inventory.
    """
    if effective_cap(access_key, "cap_diagnostics") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_radio_network"
    networks = await radio_backend.async_radio_networks(hass)
    try:
        thread = await radio_backend.async_thread_network(hass)
    except (RadioError, ImportError):
        _LOGGER.debug("Thread networks could not be read", exc_info=True)
        thread = {"protocol": "thread", "error": "The Thread networks could not be read."}
    if thread is not None:
        networks.append(thread)
    if matter_radio.matter_present(hass):
        networks.append(await _matter_network(access_key, hass))
    if zwave_radio.zwave_present(hass):
        networks.append(_zwave_network(access_key, hass))
    body: dict[str, Any] = {"networks": networks}
    # Said outright, so "which Zigbee devices are weak" ends here when there are none.
    absent = [protocol for protocol in ("zigbee", "thread", "matter", "zwave")
              if not any(network.get("protocol") == protocol for network in networks)]
    if absent:
        body["absent"] = absent
    if full_pass_through(access_key, hass):
        try:
            bluetooth = bluetooth_network(hass)
        except Exception:  # one backend must not fail the others
            _LOGGER.exception("Bluetooth snapshot failed")
            bluetooth = {"protocol": "bluetooth", "error": "The Bluetooth snapshot could not be read."}
        if bluetooth is not None:
            networks.append(bluetooth)
        try:
            serial = await serial_inventory(hass)
        except Exception:  # one backend must not fail the others
            _LOGGER.exception("Serial port inventory failed")
            serial = {"error": "The serial port inventory could not be read."}
        if serial is not None:
            body["serial_ports"] = serial
    return (
        _tool_success(json.dumps(body, default=str)),
        "allowed",
        "get_radio_network",
    )


_XPAN = re.compile(r"^[0-9a-fA-F]{16}$")


async def _resolve_thread_preferred(args: dict, hass: HomeAssistant) -> dict | tuple[dict, str, str]:
    """The stored Thread network a call names, or the refusal; nothing is changed."""
    tool = "set_thread_preferred_network"
    xpan = args.get("extended_pan_id")
    if not isinstance(xpan, str) or not _XPAN.match(xpan):
        return _tool_error("extended_pan_id must be the network's 16 hex digit extended PAN ID."), "invalid_request", tool
    if not radio_backend.thread_present(hass):
        return _tool_error("Home Assistant's Thread integration is not set up."), "invalid_request", tool
    try:
        rows = await radio_backend.async_thread_datasets(hass)
    except RadioError:
        return _tool_error("The Thread networks could not be read."), "invalid_request", tool
    row = next((item for item in rows if item["extended_pan_id"] == xpan.lower()), None)
    if row is None:
        return (_tool_error("Home Assistant has no stored Thread network with that extended PAN ID; "
                            "get_radio_network lists the stored ones."), "invalid_request", tool)
    if row["preferred"]:
        return _tool_error("That Thread network is already the preferred one."), "invalid_request", tool
    current = next((item for item in rows if item["preferred"]), None)
    return {"network": row, "current": current}


def _thread_label(row: dict | None) -> str | None:
    return None if row is None else str(row.get("network_name") or row["extended_pan_id"])


async def _build_diff_set_thread_preferred_network(args: dict, hass: HomeAssistant) -> dict:
    resolved = await _resolve_thread_preferred(args, hass)
    if isinstance(resolved, tuple):
        return {"kind": "system_action", **_summary("thread_preferred"), "preview": {}}
    label = _thread_label(resolved["network"])
    return {
        "kind": "system_action",
        **_summary("thread_preferred.network", network=label),
        "target": {"type": "system", "id": f"thread:{resolved['network']['extended_pan_id']}", "label": "Thread network"},
        "preview": {"network": label, "channel": resolved["network"].get("channel"),
                    "replaces": _thread_label(resolved["current"]),
                    "warning": "New Thread devices join this network. Devices already on another network stay there."},
    }


async def _tool_set_thread_preferred_network(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: choose which stored Thread network Home Assistant prefers (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_thread_preferred_network"
    resolved = await _resolve_thread_preferred(args, hass)
    if isinstance(resolved, tuple):
        return resolved
    blocked = await _gate(
        "cap_radio_write", access_key, hass, data,
        tool_name="set_thread_preferred_network", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_set_thread_preferred_network(args, hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_set_thread_preferred_network(args, access_key, hass, data)


@write_boundary
async def _execute_set_thread_preferred_network(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    del data
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_thread_preferred_network"
    resolved = await _resolve_thread_preferred(args, hass)
    if isinstance(resolved, tuple):
        return resolved
    try:
        result = await radio_backend.async_set_thread_preferred(hass, resolved["network"]["extended_pan_id"])
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", "set_thread_preferred_network"
    body = {"success": result["preferred"], **result, "previous": _thread_label(resolved["current"])}
    return _tool_success(json.dumps(body)), "allowed", f"thread:{result['extended_pan_id']}"


async def _resolve_enable_availability(hass: HomeAssistant) -> tuple[dict, str, str] | None:
    """Why availability cannot be turned on now, or None when it can; nothing is changed."""
    tool = "enable_zigbee_availability"
    if not radio_backend.z2m_present(hass):
        return _tool_error("Zigbee2MQTT is not set up."), "invalid_request", tool
    try:
        enabled = await radio_backend.async_z2m_availability_enabled(hass)
    except RadioError:
        return _tool_error("Zigbee2MQTT's settings could not be read; is it running?"), "invalid_request", tool
    if enabled:
        return _tool_error("Zigbee2MQTT already reports offline devices."), "invalid_request", tool
    return None


async def _build_diff_enable_zigbee_availability(hass: HomeAssistant) -> dict:
    del hass
    return {
        "kind": "system_action",
        **_summary("zigbee_availability.enable"),
        "target": {"type": "system", "id": "zigbee:z2m", "label": "Zigbee2MQTT"},
        "preview": {
            "setting": "availability.enabled: true",
            "restart": True,
            "warning": "Zigbee2MQTT restarts to apply it; Zigbee devices cannot be reached for about a minute.",
        },
    }


async def _tool_enable_zigbee_availability(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: turn on Zigbee2MQTT's offline reporting and restart it (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "enable_zigbee_availability"
    if (refused := await _resolve_enable_availability(hass)) is not None:
        return refused
    blocked = await _gate(
        "cap_radio_write", access_key, hass, data,
        tool_name="enable_zigbee_availability", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_enable_zigbee_availability(hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_enable_zigbee_availability(args, access_key, hass, data)


def _z2m_unanswered(resource: str, change: str) -> tuple[dict, str, str]:
    """A Zigbee2MQTT change request that got no answer in time: it may still apply, so never a plain failure."""
    return _tool_uncertain({
        "status": "unknown", "retry_safe": False,
        "message": (f"Zigbee2MQTT did not answer the {change} request in time; it may still apply it, "
                    "for example when a sleeping device wakes. Read the device with get_radio_device "
                    "before retrying."),
    }), "invalid_request", resource


@write_boundary
async def _execute_enable_zigbee_availability(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    del args, data
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "enable_zigbee_availability"
    if (refused := await _resolve_enable_availability(hass)) is not None:
        return refused
    _set_progress_status("Turning on offline reporting and restarting Zigbee2MQTT; Zigbee devices pause for about a minute.")
    try:
        result = await radio_backend.async_enable_z2m_availability(hass)
    except RadioError as exc:
        _LOGGER.error("enable_zigbee_availability failed: %s", _scrub_log_text(str(exc)))
        return _tool_error(str(exc)), "invalid_request", "zigbee:z2m"
    except TimeoutError as exc:
        answered = isinstance(exc, radio_backend.Z2MRequestUnanswered) and exc.path == "restart"
        return _tool_uncertain({
            "status": "unknown", "retry_safe": False, "setting_answered": answered,
            "message": (
                "Zigbee2MQTT took the setting but did not answer the restart request in time, so it "
                "may be restarting now. Check that it is back online and has offline reporting on "
                "before retrying, so it does not restart twice." if answered else
                "Zigbee2MQTT did not answer the request to turn on offline reporting in time, so it "
                "may still apply it and restart. Check its availability setting before retrying."),
        }), "invalid_request", "zigbee:z2m"
    body = {"success": result["enabled"] is True, **result}
    if result["enabled"] is not True:
        body["message"] = ("Zigbee2MQTT took the setting, but it did not report offline reporting on "
                           "after its restart in time. Check it in Zigbee2MQTT before retrying.")
    return _tool_success(json.dumps(body)), "allowed", "zigbee:z2m"


async def _tool_get_zigbee_groups(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: scoped group membership and groupable endpoint inventory."""
    if effective_cap(access_key, "cap_diagnostics") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_zigbee_groups"
    groups, errors = await _scoped_zigbee_groups(access_key, hass)
    candidates = await _scoped_groupable_members(access_key, hass)
    body: dict[str, Any] = {
        "groups": [_project_zigbee_group(group) for group in groups],
        "groupable_members": candidates,
    }
    if errors:
        body["backend_errors"] = errors
    return (
        _tool_success(json.dumps(body, default=str)),
        "allowed",
        "get_zigbee_groups",
    )


async def _scan_zigbee(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: run one approval-eligible active Zigbee mesh scan."""
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    resolved = _resolve_topology_scan(args, access_key, hass)
    if isinstance(resolved, tuple):
        return resolved
    diff = await _build_diff_scan_zigbee_topology(args, access_key, hass)
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(
                cap,
                access_key,
                hass,
                data,
                tool_name=SCAN_TOOL,
                args=args,
                request_id=request_id,
                client_ip=client_ip,
                diff=diff,
            )
            if blocked is not None:
                return blocked
    return await _execute_scan_radio_network(args, access_key, hass, data)


@write_boundary
async def _execute_scan_zigbee(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Re-resolve scope, scan, and project without returning radio addresses."""
    del data
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    resolved = _resolve_topology_scan(args, access_key, hass)
    if isinstance(resolved, tuple):
        return resolved
    _set_progress_status(
        "Scanning Zigbee neighbor tables; the mesh may be less responsive."
    )
    try:
        raw = await radio_backend.async_scan_zigbee_topology(
            hass, resolved.backend, set(resolved.visible_map)
        )
        topology = radio_backend.project_zigbee_topology(
            resolved.backend, raw, resolved.visible_map
        )
    except RadioError as exc:
        _LOGGER.error("%s topology scan failed: %s", resolved.backend, _scrub_log_text(str(exc)))
        return (
            _tool_error(f"The {resolved.backend} topology scan failed."),
            "invalid_request",
            f"zigbee:{resolved.backend}",
        )
    except TimeoutError:
        return (
            _tool_error(
                f"The topology scan exceeded {round(ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS)} seconds. Do not retry immediately; "
                "Zigbee2MQTT may still be finishing the network scan."
            ),
            "invalid_request",
            f"zigbee:{resolved.backend}",
        )
    body = {
        "success": True,
        **topology,
        "scope": "accessible_registry_devices",
        "message": (
            "Topology scan complete. Routes and links involving inaccessible devices were omitted."
        ),
    }
    return (
        _tool_success(json.dumps(body, default=str)),
        "allowed",
        f"zigbee:{resolved.backend}",
    )


def _matter_names(access_key: AccessKeyRecord, hass: HomeAssistant, device_ids: Iterable[Any]) -> dict[str, str]:
    """Device id to name for the Matter devices among ``device_ids`` the key may see.

    Visible as for every radio device: an entity the key reads, or read access to the device itself.
    """
    ent_reg = er.async_get(hass)
    snapshot = device_registry_snapshot(hass)
    with_entities = {entry.device_id for entity_id in _accessible_entity_ids(access_key, hass)
                     if (entry := ent_reg.async_get(entity_id)) is not None and entry.device_id}
    names: dict[str, str] = {}
    for device_id in {value for value in device_ids if isinstance(value, str) and value}:
        device = snapshot.get(device_id)
        if device is None or not matter_radio.is_matter_device(device):
            continue
        if device_id in with_entities or resolve_device_registry_access(
                device_id, access_key, hass, snapshot=snapshot) in (Permission.READ, Permission.WRITE):
            names[device_id] = str(device.name_by_user or device.name or device_id)
    return names


def _map_device_ids(topology: dict[str, Any] | None) -> list[Any]:
    return [node.get("ha_device_id") for node in (topology or {}).get("nodes") or [] if isinstance(node, dict)]


async def _matter_network(access_key: AccessKeyRecord, hass: HomeAssistant) -> dict[str, Any]:
    """The Matter section of get_radio_network, from the map the Matter server already keeps."""
    try:
        topology = await matter_radio.async_topology(hass)
    except matter_radio.NotConnected:
        return {"protocol": "matter", "error": matter_radio.NOT_CONNECTED_MESSAGE}
    except matter_radio.TopologyUnsupported:
        return {"protocol": "matter", "map": "unsupported",
                "note": "This Matter server cannot give a network map; it needs Matter Server schema 13 or newer."}
    except matter_radio.MatterReadError:
        _LOGGER.debug("Matter network map could not be read", exc_info=True)
        return {"protocol": "matter", "error": "The Matter network map could not be read."}
    return matter_radio.project_network(topology, _matter_names(access_key, hass, _map_device_ids(topology)))


async def _matter_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, device: Any
) -> tuple[dict, str, str]:
    """get_radio_device for a Matter device; ``ping`` also pings it, which sends to the device."""
    ping = args.get("ping", False)
    if not isinstance(ping, bool):
        return _tool_error("ping must be true or false."), "invalid_request", device.id
    if args.get("property") is not None:
        return _tool_error("property applies to Zigbee2MQTT devices only."), "invalid_request", device.id
    try:
        diagnostics = await matter_radio.async_node_diagnostics(hass, device.id)
    except matter_radio.MatterReadError as exc:
        return (_tool_error(f"Failed to read Matter device: {_scrub_log_text(str(exc))}"),
                "invalid_request", device.id)
    try:
        topology: dict[str, Any] | None = await matter_radio.async_topology(hass)
    except matter_radio.MatterReadError:
        topology = None
    bridge = device_entry_value(device, "via_device_id")
    names = _matter_names(access_key, hass, [*_map_device_ids(topology), bridge])
    projected = matter_radio.project_device(diagnostics, topology, [device.id] + ([bridge] if bridge else []), names)
    if topology is None:
        projected["map"] = "unavailable"
    if bridge and bridge in names:
        projected["through_bridge"] = {"device_id": bridge, "name": names[bridge]}
    if ping:
        try:
            projected["ping"] = await matter_radio.async_ping(hass, device.id)
        except matter_radio.MatterReadError:
            projected["ping"] = {"error": "The ping could not be sent."}
    projected["device_id"] = device.id
    projected["name"] = device.name_by_user or device.name
    area_id = device_registry_snapshot(hass).effective_area_id(device.id)
    if area_id:
        projected["area_id"] = area_id
        if (area := ar.async_get(hass).async_get_area(area_id)) is not None:
            projected["area"] = area.name
    return _tool_success(json.dumps(projected, default=str)), "allowed", device.id


def _matter_device_ids(hass: HomeAssistant) -> list[str]:
    return [device.id for device in device_registry_entries(dr.async_get(hass)) if matter_radio.is_matter_device(device)]


async def _resolve_matter_scan(
    access_key: AccessKeyRecord, hass: HomeAssistant
) -> dict[str, str] | tuple[dict, str, str]:
    """The Matter devices the key may see, or why there is nothing to map; sends nothing to a device."""
    tool = SCAN_TOOL
    if not matter_radio.matter_present(hass):
        return _tool_error("No Matter network is available."), "invalid_request", tool
    names = _matter_names(access_key, hass, _matter_device_ids(hass))
    if not names:
        return _tool_error("No Matter devices are accessible to this access key."), "invalid_request", tool
    try:
        # The kept map answers at once; it shows whether this server can map the network at all.
        await matter_radio.async_topology(hass)
    except matter_radio.NotConnected:
        return _tool_error(matter_radio.NOT_CONNECTED_MESSAGE), "invalid_request", tool
    except matter_radio.TopologyUnsupported:
        return (_tool_error("This Matter server cannot map the network; it needs Matter Server schema 13 or newer."),
                "invalid_request", tool)
    except matter_radio.MatterReadError:
        return _tool_error("The Matter network could not be read."), "invalid_request", tool
    return names


def _build_diff_scan_matter_topology(names: dict[str, str]) -> dict:
    return {
        "kind": "system_action",
        **_summary("matter_topology"),
        "target": {"type": "system", "id": "matter", "label": "Matter network"},
        "preview": {
            "visible_device_count": len(names),
            "target_semantics": "dynamic_accessible_devices",
            "target_membership": "may_change",
            "warning": ("This asks every Matter device for its Thread and Wi-Fi neighbours again. The Thread "
                        "mesh is busier while it runs; sleepy devices answer when they next wake."),
        },
    }


async def _scan_matter(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: ask every Matter device for its neighbours again and return the scoped map."""
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    names = await _resolve_matter_scan(access_key, hass)
    if isinstance(names, tuple):
        return names
    diff = _build_diff_scan_matter_topology(names)
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(cap, access_key, hass, data, tool_name=SCAN_TOOL, args=args,
                                  request_id=request_id, client_ip=client_ip, diff=diff)
            if blocked is not None:
                return blocked
    return await _execute_scan_radio_network(args, access_key, hass, data)


@write_boundary
async def _execute_scan_matter(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Re-resolve scope, refresh the map, and project it without addresses or hidden devices."""
    del args, data
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    names = await _resolve_matter_scan(access_key, hass)
    if isinstance(names, tuple):
        return names
    _set_progress_status("Asking every Matter device for its neighbours; the Thread mesh is busier meanwhile.")
    mark_dispatch_started()
    try:
        topology = await matter_radio.async_topology(hass, refresh=True, timeout=MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS)
    except matter_radio.StillRunning:
        return (_tool_error(f"The Matter map did not finish within {round(MATTER_TOPOLOGY_SCAN_TIMEOUT_SECONDS)} "
                            "seconds. Do not retry at once; get_radio_network shows the map once the Matter "
                            "server has it."), "invalid_request", "matter")
    except matter_radio.NotConnected:
        return _tool_error(matter_radio.NOT_CONNECTED_MESSAGE), "invalid_request", "matter"
    except matter_radio.MatterReadError as exc:
        _LOGGER.error("Matter map refresh failed: %s", _scrub_log_text(str(exc)))
        return _tool_error("The Matter map could not be refreshed."), "invalid_request", "matter"
    names = _matter_names(access_key, hass, [*_map_device_ids(topology), *names])
    body = {"success": True, **matter_radio.project_network(topology, names),
            "message": "Matter map refreshed. Devices this key cannot see and their links were omitted."}
    return _tool_success(json.dumps(body, default=str)), "allowed", "matter"


@dataclasses.dataclass(frozen=True)
class _MatterInterview:
    """The device a re-interview names and the device whose node is read (its bridge, if bridged)."""

    device: Any
    node: Any


def _resolve_matter_interview(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> _MatterInterview | tuple[dict, str, str]:
    """(device, node device) for a re-interview, or the refusal.

    A bridged device has no node of its own: its bridge is interviewed, so the key needs write
    access to the bridge as well.
    """
    tool = REINTERVIEW_TOOL
    resolved = _resolve_radio_device(args, access_key, hass, tool, require_write=True, matter=True)
    if isinstance(resolved, tuple):
        return resolved
    if resolved.backend != matter_radio.DOMAIN:
        return _tool_error("Not a Matter device."), "invalid_request", resolved.device.id
    bridge = device_entry_value(resolved.device, "via_device_id")
    if not bridge:
        return _MatterInterview(resolved.device, resolved.device)
    node = _resolve_radio_device({"device_id": bridge}, access_key, hass, tool, require_write=True, matter=True)
    if isinstance(node, tuple):
        if node[1] == "denied":
            return node
        return (_tool_error("The bridge this device belongs to is not accessible to this access key."),
                "denied", resolved.device.id)
    return _MatterInterview(resolved.device, node.device)


def _build_diff_reinterview_matter_device(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    resolved = _resolve_matter_interview(args, access_key, hass)
    if isinstance(resolved, tuple):
        return {"kind": "system_action", **_summary("matter_reinterview"), "preview": {}}
    device, node = resolved.device, resolved.node
    label = device.name_by_user or device.name or device.id
    preview: dict[str, Any] = {
        "device": label,
        "manufacturer": device_entry_value(device, "manufacturer"),
        "model": device_entry_value(device, "model"),
        "note": ("Reads every attribute of the device again; it may be briefly busy. A battery device "
                 "answers when it next wakes."),
    }
    if node is not device:
        preview["bridge"] = node.name_by_user or node.name or node.id
        preview["note"] = ("A bridged device is read through its bridge: the bridge and every device on it "
                           "are read again.")
    return {
        "kind": "system_action",
        **_summary("matter_reinterview.device", label=label),
        "target": {"type": "device", "id": device.id, "label": label},
        "preview": preview,
    }


async def _reinterview_matter(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: have the Matter server read a device's attributes again (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    resolved = _resolve_matter_interview(args, access_key, hass)
    if isinstance(resolved, tuple):
        return resolved
    if not matter_radio.matter_connected(hass):
        # Refused before any approval: one queued now could only fail when it runs.
        return _tool_error(matter_radio.NOT_CONNECTED_MESSAGE), "invalid_request", resolved.device.id
    diff = lambda: _build_diff_reinterview_matter_device(args, access_key, hass)
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (resolved.node,), tool_name=REINTERVIEW_TOOL, service="interview",
        service_data={}, args=args, diff=diff, request_id=request_id, client_ip=client_ip,
        resource=resolved.device.id, domain="matter",
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate("cap_radio_write", access_key, hass, data, tool_name=REINTERVIEW_TOOL,
                          args=args, request_id=request_id, client_ip=client_ip, diff=diff)
    if blocked is not None:
        return blocked
    return await _execute_reinterview_radio_device(args, access_key, hass, data, request_id=request_id,
                                                   client_ip=client_ip)


@write_boundary
async def _execute_reinterview_matter(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    # A MESA approval carries no capability of its own, so the current one is read here.
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    resolved = _resolve_matter_interview(args, access_key, hass)
    if isinstance(resolved, tuple):
        return resolved
    device, node = resolved.device, resolved.node
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (node,), tool_name=REINTERVIEW_TOOL, service="interview",
        service_data={}, args=args, diff=lambda: _build_diff_reinterview_matter_device(args, access_key, hass),
        request_id=request_id, client_ip=client_ip, resource=device.id, domain="matter",
    )
    if isinstance(advisory, tuple):
        return advisory
    _set_progress_status("Reading every attribute of the Matter device again.")
    mark_dispatch_started()
    try:
        await matter_radio.async_interview(hass, node.id, MATTER_INTERVIEW_TIMEOUT_SECONDS)
    except matter_radio.StillRunning:
        body = {"success": True, "partial": True,
                "message": "The interview started and is still running; a battery device answers when it next wakes."}
        return _with_mesa_advisory((_tool_success(json.dumps(body)), "allowed", device.id), advisory)
    except matter_radio.NotConnected:
        return _tool_error(matter_radio.NOT_CONNECTED_MESSAGE), "invalid_request", device.id
    except matter_radio.MatterReadError as exc:
        _LOGGER.error("Matter interview failed: %s", _scrub_log_text(str(exc)))
        return _tool_error("The Matter server could not interview the device."), "invalid_request", device.id
    body = {"success": True, "message": "Interview completed; the device's entities show what it reported."}
    if node is not device:
        body["bridge"] = node.name_by_user or node.name or node.id
    return _with_mesa_advisory((_tool_success(json.dumps(body)), "allowed", device.id), advisory)


async def _tool_get_radio_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: radio-level diagnostics for one visible device."""
    if effective_cap(access_key, "cap_diagnostics") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_radio_device"
    resolved = _resolve_radio_device(
        args, access_key, hass, "get_radio_device", require_write=False, matter=True, zwave=True
    )
    if isinstance(resolved, tuple):
        return resolved
    device, backend, ieee = resolved.device, resolved.backend, resolved.ieee
    if backend == matter_radio.DOMAIN:
        return await _matter_device(args, access_key, hass, device)
    if backend == zwave_radio.DOMAIN:
        return await _zwave_device(args, access_key, hass, device)
    try:
        if backend == radio_backend.BACKEND_Z2M:
            entry, current_options, _options_hash, bridge_info = (
                await radio_backend.async_z2m_device_snapshot_with_info(hass, ieee)
            )
            if entry is None:
                # Registered in HA but unknown to Z2M (a stale discovery
                # leftover). The access key already sees the device, so no oracle.
                return _tool_error("Device is not on the Zigbee network."), "invalid_request", device.id
            accessible = _accessible_entity_ids(access_key, hass)
            projected = radio_backend.project_z2m_device(
                entry,
                current_options=current_options,
                visible_ieee_map=radio_backend.visible_zigbee_device_map(
                    hass, accessible
                ),
                coordinator_ieee=(
                    bridge_info.get("coordinator", {}).get("ieee_address")
                    if isinstance(bridge_info.get("coordinator"), dict)
                    else None
                ),
            )
            projected["direct_property_fallback"] = _property_fallback_summary(
                hass, device.id, entry
            )
            requested_property = args.get("property")
            if requested_property is not None:
                if not isinstance(requested_property, str) or not requested_property:
                    return (
                        _tool_error("property must be a non-empty exposed property name."),
                        "invalid_request",
                        device.id,
                    )
                definitions = radio_backend.z2m_exposed_property_map(entry)
                schema = definitions.get(requested_property)
                if not isinstance(schema, dict):
                    return (
                        _tool_error("Unknown, ambiguous, or unreadable exposed property."),
                        "invalid_request",
                        device.id,
                    )
                access = schema.get("access")
                if isinstance(access, bool) or not isinstance(access, int) or not access & 1:
                    return (
                        _tool_error("Unknown, ambiguous, or unreadable exposed property."),
                        "invalid_request",
                        device.id,
                    )
                coverage = _z2m_property_coverage(hass, device.id, entry)
                owners = coverage.owners.get(requested_property, ())
                if owners:
                    accessible = _accessible_entity_ids(access_key, hass)
                    visible_owners = sorted(set(owners) & accessible)
                    message = (
                        f"Use Home Assistant entity {visible_owners[0]} for this property."
                        if visible_owners
                        else "Use the Home Assistant entity that owns this property."
                    )
                    return _tool_error(message), "invalid_request", device.id
                if requested_property in coverage.ambiguous:
                    return (
                        _tool_error(
                            "Direct fallback is unavailable because Home Assistant MQTT discovery ownership is ambiguous."
                        ),
                        "invalid_request",
                        device.id,
                    )
                value = await radio_backend.async_read_z2m_exposed_property(
                    hass, entry, requested_property, schema
                )
                projected["property_read"] = {
                    "property": requested_property,
                    "value": value,
                    "content_hash": radio_backend.z2m_property_hash(
                        requested_property, value
                    ),
                    "definition": radio_backend.project_z2m_property_definition(schema),
                    "source": "zigbee2mqtt_direct_fallback",
                }
        else:
            raw = await radio_backend.async_zha_device_info(hass, ieee)
            accessible = _accessible_entity_ids(access_key, hass)
            projected = radio_backend.project_zha_device(
                raw,
                accessible_entity_ids=accessible,
                visible_ieee_map=radio_backend.visible_zigbee_device_map(hass, accessible),
                pass_through=full_pass_through(access_key, hass),
            )
            projected["radio_configuration"] = {
                "status": "managed_by_zha",
                "binding_mode": "all_zha_compatible_clusters",
                "note": (
                    "ZHA selects compatible endpoints and clusters internally; "
                    "its public device view does not expose an exact binding snapshot."
                ),
            }
    except RadioError as exc:
        return _tool_error(f"Failed to read Zigbee device: {exc}"), "invalid_request", device.id
    projected["device_id"] = device.id
    projected["name"] = device.name_by_user or device.name or projected.get("friendly_name")
    area_id = device_registry_snapshot(hass).effective_area_id(device.id)
    if area_id:
        projected["area_id"] = area_id
        if (area := ar.async_get(hass).async_get_area(area_id)) is not None:
            projected["area"] = area.name
    return _tool_success(json.dumps(projected, default=str)), "allowed", device.id


async def _tool_permit_zigbee_join(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: open/close the Zigbee join window (Confirm-eligible)."""
    # Capability gate first: a denied access key gets a uniform Forbidden with no
    # device work, so the tool can never be a scope/existence oracle.
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "permit_zigbee_join"
    pre = _resolve_permit_join(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    blocked = await _gate(
        "cap_radio_write", access_key, hass, data,
        tool_name="permit_zigbee_join", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_permit_zigbee_join(args, access_key, hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_permit_zigbee_join(args, access_key, hass, data)


@write_boundary
async def _execute_permit_zigbee_join(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    permit = _resolve_permit_join(args, access_key, hass)
    if isinstance(permit, tuple):
        return permit
    backend, duration = permit.backend, permit.duration
    router_ieee, router_label = permit.router_ieee, permit.router_label
    try:
        async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
            await radio_backend.async_permit_join(hass, backend, duration, router_ieee)
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", "permit_zigbee_join"
    except TimeoutError:
        return _tool_error("Timed out talking to the Zigbee network."), "invalid_request", "permit_zigbee_join"
    except HomeAssistantError as exc:
        _LOGGER.error("permit_zigbee_join failed: %s", _scrub_log_text(str(exc)))
        return _tool_error("Failed to change the Zigbee join window."), "denied", "permit_zigbee_join"
    verified = await radio_backend.async_confirm_permit_join(hass, backend, duration)
    body: dict[str, Any] = {"success": True, "backend": backend, "duration": duration, "verified": verified}
    if duration == 0:
        body["message"] = "Join window closed."
    else:
        body["message"] = f"Network open to new devices for {duration} {'second' if duration == 1 else 'seconds'}."
    if verified is False:
        body["message"] = "The network accepted the request, but its reported join window does not match."
    if router_label:
        body["via_device"] = router_label
    return _tool_success(json.dumps(body)), "allowed", "permit_zigbee_join"


async def _reinterview_zigbee(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: re-interview a Zigbee device (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    pre = _resolve_radio_device(
        args, access_key, hass, REINTERVIEW_TOOL, require_write=True
    )
    if isinstance(pre, tuple):
        return pre
    diff = lambda: _build_diff_reconfigure_zigbee_device(args, access_key, hass)
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.device,),
        tool_name=REINTERVIEW_TOOL, service="reconfigure", service_data={},
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate(
        "cap_radio_write", access_key, hass, data,
        tool_name=REINTERVIEW_TOOL, args=args, request_id=request_id,
        client_ip=client_ip, diff=diff,
    )
    if blocked is not None:
        return blocked
    return await _execute_reinterview_radio_device(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_reinterview_zigbee(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    # A MESA approval carries no capability of its own, so the current one is read here.
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    resolved = _resolve_radio_device(
        args, access_key, hass, REINTERVIEW_TOOL, require_write=True
    )
    if isinstance(resolved, tuple):
        return resolved
    device, backend, ieee = resolved.device, resolved.backend, resolved.ieee
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (device,),
        tool_name=REINTERVIEW_TOOL, service="reconfigure", service_data={},
        args=args, diff=lambda: _build_diff_reconfigure_zigbee_device(args, access_key, hass),
        request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory
    return _with_mesa_advisory(await _reconfigure_zigbee_device(hass, device, backend, ieee), advisory)


async def _reconfigure_zigbee_device(
    hass: HomeAssistant, device: Any, backend: str, ieee: str
) -> tuple[dict, str, str]:
    """Run the re-interview after every gate."""
    try:
        async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
            result = await radio_backend.async_reconfigure_device(hass, backend, ieee)
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", device.id
    except TimeoutError:
        # Z2M answers device/configure only when the interview finishes; no
        # answer inside the window means it is still working (a battery
        # device may be asleep, but a mains device can just be slow to
        # complete its full endpoint/binding re-interview).
        body = {
            "success": True,
            "partial": True,
            "message": "Reconfigure started; it did not finish within the timeout and is still running.",
        }
        return _tool_success(json.dumps(body)), "allowed", device.id
    except HomeAssistantError as exc:
        _LOGGER.error("Zigbee re-interview failed for %s: %s", ieee, _scrub_log_text(str(exc)))
        return _tool_error("Failed to reconfigure the device."), "denied", device.id
    if result.get("completed"):
        message = "Reconfigure completed."
    else:
        message = "Reconfigure started; it completes in the background (check get_radio_device later)."
    return (
        _tool_success(json.dumps({"success": True, "ieee": ieee, "backend": backend, "message": message})),
        "allowed",
        device.id,
    )


async def _tool_set_zigbee_device_options(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: change Z2M converter options (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_device_options"
    pre = await _resolve_z2m_option_change(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    diff = lambda: _build_diff_set_zigbee_device_options(
        args, access_key, hass, change=pre
    )
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.device,),
        tool_name="set_zigbee_device_options", service="set_options",
        service_data={"changes": pre.changes},
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate(
        "cap_radio_write",
        access_key,
        hass,
        data,
        tool_name="set_zigbee_device_options",
        args=args,
        request_id=request_id,
        client_ip=client_ip,
        diff=diff,
    )
    if blocked is not None:
        return blocked
    return await _execute_set_zigbee_device_options(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_set_zigbee_device_options(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Apply one validated option update and record its bounded history."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_device_options"
    change = await _resolve_z2m_option_change(args, access_key, hass)
    if isinstance(change, tuple):
        return change
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (change.device,),
        tool_name="set_zigbee_device_options", service="set_options",
        service_data={"changes": change.changes},
        args=args,
        diff=lambda: _build_diff_set_zigbee_device_options(args, access_key, hass, change=change),
        request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory
    return _with_mesa_advisory(await _apply_zigbee_device_options(change, access_key, hass, data), advisory)


async def _apply_zigbee_device_options(
    change: _ResolvedZ2MOptionChange, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Send one validated option update after every gate."""
    confirmation = "response"
    try:
        async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
            result = await radio_backend.async_set_z2m_device_options(
                hass, change.ieee, change.changes
            )
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", change.device.id
    except TimeoutError:
        try:
            _entry, retained_after, _retained_hash, restart_required = (
                await radio_backend.async_confirm_z2m_device_options(
                    hass, change.ieee, change.changes
                )
            )
        except (RadioError, TimeoutError):
            return (
                _tool_error(
                    "Timed out waiting for Zigbee2MQTT to confirm the option change, "
                    "and the requested values were not visible in retained state. "
                    "Call get_radio_device before retrying because the change may apply later."
                ),
                "invalid_request",
                change.device.id,
            )
        result = {
            "to": retained_after,
            "restart_required": restart_required,
        }
        confirmation = "retained_state"

    raw_to = result.get("to")
    try:
        after = radio_backend.project_z2m_option_values(change.entry, raw_to)
        if not isinstance(raw_to, dict) or any(
            key not in raw_to for key in change.changes
        ):
            raise radio_backend.Z2MOptionValidationError(
                "Zigbee2MQTT returned no value for a requested option."
            )
        confirmed = radio_backend.validate_z2m_option_changes(
            change.entry,
            {key: raw_to[key] for key in change.changes},
        )
    except radio_backend.Z2MOptionValidationError as exc:
        _LOGGER.error(
            "set_zigbee_device_options received an unsafe result for %s: %s",
            change.ieee,
            _scrub_log_text(str(exc)),
        )
        return (
            _tool_error(
                "Zigbee2MQTT applied the request but returned an unsafe or incomplete result. "
                "Call get_radio_device to verify the current options."
            ),
            "invalid_request",
            change.device.id,
        )
    if confirmed != change.changes:
        return (
            _tool_error(
                "Zigbee2MQTT did not confirm every requested option value. "
                "Call get_radio_device to verify the current options."
            ),
            "invalid_request",
            change.device.id,
        )
    after_hash = radio_backend.z2m_options_hash(after)
    label = change.device.name_by_user or change.device.name or change.ieee
    snapshot_before = {
        "snapshot_type": "zigbee_device_options",
        "restorable": False,
        "options": change.before,
        "content_hash": change.before_hash,
    }
    snapshot_after = {
        "snapshot_type": "zigbee_device_options",
        "restorable": False,
        "options": after,
        "content_hash": after_hash,
    }
    await _record_version(
        data,
        access_key,
        resource_type="device",
        resource_id=change.device.id,
        action="edit",
        before=snapshot_before,
        after=snapshot_after,
        alias=label,
        summary=_version_summary(
            "device.zigbee_options", keys=", ".join(sorted(change.changes))
        ),
    )
    restart_required = bool(result.get("restart_required"))
    return (
        _tool_success(
            json.dumps(
                {
                    "success": True,
                    "backend": radio_backend.BACKEND_Z2M,
                    "device_id": change.device.id,
                    "changed": change.changes,
                    "options": after,
                    "content_hash": after_hash,
                    "restart_required": restart_required,
                    "confirmation": confirmation,
                    "message": (
                        "Options changed. Restart Zigbee2MQTT to apply every change."
                        if restart_required
                        else "Options changed."
                    ),
                }
            )
        ),
        "allowed",
        change.device.id,
    )


async def _tool_set_zigbee_device_property(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: direct Z2M exposed-property write.

    Gated by cap_radio_write and cap_physical_control, then MESA.
    """
    caps = ("cap_radio_write", "cap_physical_control")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_device_property"
    pre = await _resolve_z2m_property_change(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    pre_diff = await _build_diff_set_zigbee_device_property(
        args, access_key, hass, change=pre
    )
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.device,),
        tool_name="set_zigbee_device_property", service="set_property",
        service_data={"property": pre.property_name, "value": pre.after},
        args=args, diff=pre_diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(
                cap,
                access_key,
                hass,
                data,
                tool_name="set_zigbee_device_property",
                args=args,
                request_id=request_id,
                client_ip=client_ip,
                diff=pre_diff,
            )
            if blocked is not None:
                return blocked
    return await _execute_set_zigbee_device_property(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_set_zigbee_device_property(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Apply one exact direct property write after all gates are satisfied."""
    if any(
        effective_cap(access_key, cap) == CAP_DENY
        for cap in ("cap_radio_write", "cap_physical_control")
    ):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_device_property"
    change = await _resolve_z2m_property_change(args, access_key, hass)
    if isinstance(change, tuple):
        return change

    diff = await _build_diff_set_zigbee_device_property(
        args, access_key, hass, change=change
    )
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (change.device,),
        tool_name="set_zigbee_device_property", service="set_property",
        service_data={"property": change.property_name, "value": change.after},
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory

    try:
        confirmed = await radio_backend.async_set_z2m_exposed_property(
            hass,
            change.entry,
            change.property_name,
            change.after,
            change.schema,
        )
    except (RadioError, radio_backend.Z2MPropertyValidationError) as exc:
        return _tool_error(str(exc)), "invalid_request", change.device.id

    after_hash = radio_backend.z2m_property_hash(change.property_name, confirmed)
    label = change.device.name_by_user or change.device.name or change.ieee
    await _record_version(
        data,
        access_key,
        resource_type="device",
        resource_id=change.device.id,
        action="edit",
        before={
            "snapshot_type": "zigbee_exposed_property",
            "restorable": False,
            "property": change.property_name,
            "value": change.before,
            "content_hash": change.before_hash,
        },
        after={
            "snapshot_type": "zigbee_exposed_property",
            "restorable": False,
            "property": change.property_name,
            "value": confirmed,
            "content_hash": after_hash,
        },
        alias=label,
        summary=_version_summary(
            "device.zigbee_property", property=change.property_name
        ),
    )
    body: dict[str, Any] = {
        "success": True,
        "backend": radio_backend.BACKEND_Z2M,
        "device_id": change.device.id,
        "property": change.property_name,
        "previous": change.before,
        "value": confirmed,
        "content_hash": after_hash,
        "confirmation": "device_state",
        "message": "Property changed and confirmed by Zigbee2MQTT device state.",
    }
    if advisory:
        body["mesa_advisory"] = advisory
    return _tool_success(json.dumps(body)), "allowed", change.device.id


async def _tool_set_zigbee_binding(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: bind/unbind two scoped Zigbee devices.

    Gated by cap_radio_write and cap_physical_control, then MESA.
    """
    caps = ("cap_radio_write", "cap_physical_control")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_binding"
    pre = await _resolve_zigbee_binding_change(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    pre_diff = await _build_diff_set_zigbee_binding(
        args, access_key, hass, change=pre
    )
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.source.device, pre.target.device),
        tool_name="set_zigbee_binding", service="set_binding",
        service_data={
            "operation": pre.operation,
            "source_device_id": pre.source.device.id,
            "target_device_id": pre.target.device.id,
            "clusters": list(pre.clusters),
        },
        args=args, diff=pre_diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(
                cap,
                access_key,
                hass,
                data,
                tool_name="set_zigbee_binding",
                args=args,
                request_id=request_id,
                client_ip=client_ip,
                diff=pre_diff,
            )
            if blocked is not None:
                return blocked
    return await _execute_set_zigbee_binding(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_set_zigbee_binding(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Revalidate, apply, and audit one exact binding relationship."""
    if any(
        effective_cap(access_key, cap) == CAP_DENY
        for cap in ("cap_radio_write", "cap_physical_control")
    ):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_zigbee_binding"
    change = await _resolve_zigbee_binding_change(args, access_key, hass)
    if isinstance(change, tuple):
        return change
    diff = await _build_diff_set_zigbee_binding(
        args, access_key, hass, change=change
    )
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (change.source.device, change.target.device),
        tool_name="set_zigbee_binding", service="set_binding",
        service_data={
            "operation": change.operation,
            "source_device_id": change.source.device.id,
            "target_device_id": change.target.device.id,
            "clusters": list(change.clusters),
        },
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory

    source_after_hash: str | None = None
    target_after_hash: str | None = None
    try:
        if change.backend == radio_backend.BACKEND_Z2M:
            assert change.source_endpoint is not None
            assert change.target_endpoint is not None
            _entry, _source_after, source_after_hash = (
                await radio_backend.async_set_z2m_binding(
                    hass,
                    operation=change.operation,
                    source_ieee=change.source.ieee,
                    target_ieee=change.target.ieee,
                    source_endpoint=change.source_endpoint,
                    target_endpoint=change.target_endpoint,
                    clusters=change.clusters,
                )
            )
            target_entry = await radio_backend.async_z2m_device_entry(
                hass, change.target.ieee
            )
            if target_entry is None:
                raise RadioError("Target disappeared after the binding change.")
            target_after = radio_backend.z2m_radio_configuration(target_entry)
            target_after_hash = radio_backend.z2m_radio_configuration_hash(
                target_after
            )
        else:
            await radio_backend.async_set_zha_binding(
                hass,
                operation=change.operation,
                source_ieee=change.source.ieee,
                target_ieee=change.target.ieee,
            )
    except (RadioError, radio_backend.Z2MRadioConfigurationError) as exc:
        return _tool_error(str(exc)), "invalid_request", change.source.device.id
    except TimeoutError:
        return _z2m_unanswered(change.source.device.id, "binding")

    source_label = (
        change.source.device.name_by_user
        or change.source.device.name
        or change.source.device.id
    )
    snapshot_base: dict[str, Any] = {
        "snapshot_type": "zigbee_binding",
        "restorable": False,
        "backend": change.backend,
        "source_device_id": change.source.device.id,
        "target_device_id": change.target.device.id,
        "source_endpoint": change.source_endpoint,
        "target_endpoint": change.target_endpoint,
        "clusters": list(change.clusters),
    }
    await _record_version(
        data,
        access_key,
        resource_type="device",
        resource_id=change.source.device.id,
        action="edit",
        before={
            **snapshot_base,
            "bound": change.operation == "unbind",
            "source_content_hash": change.source_hash,
            "target_content_hash": change.target_hash,
        },
        after={
            **snapshot_base,
            "bound": change.operation == "bind",
            "source_content_hash": source_after_hash,
            "target_content_hash": target_after_hash,
        },
        alias=source_label,
        summary=_version_summary(
            f"device.zigbee_binding.{change.operation}",
            target=(
                change.target.device.name_by_user
                or change.target.device.name
                or change.target.device.id
            ),
        ),
    )
    body: dict[str, Any] = {
        "success": True,
        "backend": change.backend,
        "operation": change.operation,
        "source_device_id": change.source.device.id,
        "target_device_id": change.target.device.id,
        "source_endpoint": change.source_endpoint,
        "target_endpoint": change.target_endpoint,
        "clusters": list(change.clusters),
        "source_content_hash": source_after_hash,
        "target_content_hash": target_after_hash,
        "confirmation": (
            "retained_binding_state"
            if change.backend == radio_backend.BACKEND_Z2M
            else "zha_operation_complete"
        ),
        "message": (
            "Binding created."
            if change.operation == "bind"
            else "Binding removed without deleting unrelated reporting configuration."
        ),
    }
    if change.backend == radio_backend.BACKEND_ZHA:
        body["selection"] = "all_zha_compatible_clusters"
    if advisory:
        body["mesa_advisory"] = advisory
    return _tool_success(json.dumps(body)), "allowed", change.source.device.id


async def _tool_configure_zigbee_reporting(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: configure one Z2M attribute reporting record."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "configure_zigbee_reporting"
    pre = await _resolve_zigbee_reporting_change(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    diff = lambda: _build_diff_configure_zigbee_reporting(
        args, access_key, hass, change=pre
    )
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.device,),
        tool_name="configure_zigbee_reporting", service="configure_reporting",
        service_data=dict(pre.desired),
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate(
        "cap_radio_write",
        access_key,
        hass,
        data,
        tool_name="configure_zigbee_reporting",
        args=args,
        request_id=request_id,
        client_ip=client_ip,
        diff=diff,
    )
    if blocked is not None:
        return blocked
    return await _execute_configure_zigbee_reporting(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_configure_zigbee_reporting(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Revalidate, apply, exactly confirm, and audit reporting configuration."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "configure_zigbee_reporting"
    change = await _resolve_zigbee_reporting_change(args, access_key, hass)
    if isinstance(change, tuple):
        return change
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (change.device,),
        tool_name="configure_zigbee_reporting", service="configure_reporting",
        service_data=dict(change.desired),
        args=args,
        diff=lambda: _build_diff_configure_zigbee_reporting(args, access_key, hass, change=change),
        request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory
    return _with_mesa_advisory(await _apply_zigbee_reporting(change, access_key, hass, data), advisory)


async def _apply_zigbee_reporting(
    change: _ResolvedZigbeeReportingChange, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Send one reporting update after every gate, then confirm and record it."""
    try:
        _entry, _after, after_hash = await radio_backend.async_configure_z2m_reporting(
            hass, ieee=change.ieee, desired=change.desired
        )
    except (RadioError, radio_backend.Z2MRadioConfigurationError) as exc:
        return _tool_error(str(exc)), "invalid_request", change.device.id
    except TimeoutError:
        return _z2m_unanswered(change.device.id, "reporting")
    label = change.device.name_by_user or change.device.name or change.device.id
    turned_off = change.desired["maximum_report_interval"] == radio_backend.Z2M_REPORTING_OFF_INTERVAL
    snapshot_base = {
        "snapshot_type": "zigbee_reporting",
        "restorable": False,
        "endpoint": change.desired["endpoint"],
        "cluster": change.desired["cluster"],
        "attribute": change.desired["attribute"],
    }
    before_endpoint = next(
        item
        for item in change.before["endpoints"]
        if item["endpoint"] == change.desired["endpoint"]
    )
    before_reporting = next(
        (
            item
            for item in before_endpoint["configured_reportings"]
            if item["cluster"] == change.desired["cluster"]
            and item["attribute"] == change.desired["attribute"]
        ),
        None,
    )
    await _record_version(
        data,
        access_key,
        resource_type="device",
        resource_id=change.device.id,
        action="edit",
        before={
            **snapshot_base,
            "reporting": before_reporting,
            "content_hash": change.before_hash,
        },
        after={
            **snapshot_base,
            "reporting": None if turned_off else change.desired,
            "content_hash": after_hash,
        },
        alias=label,
        summary=_version_summary(
            "device.zigbee_reporting",
            cluster=change.desired["cluster"],
            attribute=change.desired["attribute"],
        ),
    )
    return (
        _tool_success(
            json.dumps(
                {
                    "success": True,
                    "backend": radio_backend.BACKEND_Z2M,
                    "device_id": change.device.id,
                    "reporting": change.desired,
                    "content_hash": after_hash,
                    "confirmation": "retained_reporting_state",
                    "message": (
                        "Reporting turned off and confirmed." if turned_off
                        else "Reporting configuration changed and confirmed."
                    ),
                }
            )
        ),
        "allowed",
        change.device.id,
    )


_GROUP_CHANGE_RESOLVERS = {
    "create_zigbee_group": _resolve_create_zigbee_group,
    "set_zigbee_group_members": _resolve_set_zigbee_group_members,
    "remove_zigbee_group": _resolve_remove_zigbee_group,
}


async def _tool_zigbee_group_change(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    *,
    tool_name: str,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Shared gate for group topology changes.

    cap_radio_write and cap_physical_control, then MESA.
    """
    caps = ("cap_radio_write", "cap_physical_control")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    resolver = _GROUP_CHANGE_RESOLVERS[tool_name]
    pre = await resolver(args, access_key, hass)
    if isinstance(pre, tuple):
        return pre
    pre_diff = await _build_diff_zigbee_group(
        args, access_key, hass, tool_name=tool_name, change=pre
    )
    devices, group_entity = _group_change_entities(pre)
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, devices,
        tool_name=tool_name, service=f"group_{pre.operation}",
        service_data={
            "operation": pre.operation,
            "name": pre.name,
            "members": [
                {"device_id": device.device.id, "endpoint": endpoint}
                for device, endpoint in zip(pre.members, pre.endpoints, strict=True)
            ],
        },
        args=args, diff=pre_diff, request_id=request_id, client_ip=client_ip,
        extra_entities=group_entity, resource=tool_name,
    )
    if isinstance(refused, tuple):
        return refused
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(
                cap,
                access_key,
                hass,
                data,
                tool_name=tool_name,
                args=args,
                request_id=request_id,
                client_ip=client_ip,
                diff=pre_diff,
            )
            if blocked is not None:
                return blocked
    return await _execute_zigbee_group_change(
        args,
        access_key,
        hass,
        data,
        tool_name=tool_name,
        request_id=request_id,
        client_ip=client_ip,
    )


async def _execute_zigbee_group_change(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    *,
    tool_name: str,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Revalidate, execute, exactly confirm, and audit one group change."""
    if any(
        effective_cap(access_key, cap) == CAP_DENY
        for cap in ("cap_radio_write", "cap_physical_control")
    ):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    change = await _GROUP_CHANGE_RESOLVERS[tool_name](args, access_key, hass)
    if isinstance(change, tuple):
        return change
    diff = await _build_diff_zigbee_group(
        args, access_key, hass, tool_name=tool_name, change=change
    )
    devices, group_entity = _group_change_entities(change)
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, devices,
        tool_name=tool_name, service=f"group_{change.operation}",
        service_data={
            "operation": change.operation,
            "name": change.name,
            "members": [
                {"device_id": device.device.id, "endpoint": endpoint}
                for device, endpoint in zip(change.members, change.endpoints, strict=True)
            ],
        },
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
        extra_entities=group_entity, resource=tool_name,
    )
    if isinstance(advisory, tuple):
        return advisory

    mark_dispatch_started()
    try:
        if change.operation == "create":
            after_configuration = await radio_backend.async_create_zigbee_group(
                hass,
                backend=change.backend,
                name=change.name,
                members=tuple(
                    (device.ieee, endpoint)
                    for device, endpoint in zip(
                        change.members, change.endpoints, strict=True
                    )
                ),
            )
        elif tool_name == "set_zigbee_group_members" and change.group is not None:
            after_configuration = await radio_backend.async_set_zigbee_group_members(
                hass,
                backend=change.backend,
                group=change.group.configuration,
                operation=change.operation,
                members=tuple(
                    (device.ieee, endpoint)
                    for device, endpoint in zip(
                        change.members, change.endpoints, strict=True
                    )
                ),
            )
        elif tool_name == "remove_zigbee_group" and change.group is not None:
            await radio_backend.async_remove_zigbee_group(
                hass, backend=change.backend, group=change.group.configuration
            )
            after_configuration = None
        else:
            raise RadioError("Unsupported Zigbee group change.")
    except (RadioError, radio_backend.ZigbeeGroupConfigurationError) as exc:
        target_id = change.group.entity_id if change.group else change.members[0].device.id
        return _tool_error(str(exc)), "invalid_request", target_id

    before_state, after_state = _group_change_states(change)
    after_hash = (
        radio_backend.zigbee_group_hash(change.backend, after_configuration)
        if after_configuration is not None
        else None
    )
    target_id = change.group.entity_id if change.group else change.members[0].device.id
    await _record_version(
        data,
        access_key,
        resource_type="device",
        resource_id=target_id,
        action=(
            "create"
            if tool_name == "create_zigbee_group"
            else "delete"
            if tool_name == "remove_zigbee_group"
            else "edit"
        ),
        before={
            "snapshot_type": "zigbee_group",
            "restorable": False,
            "state": before_state,
            "content_hash": change.before_hash,
        },
        after={
            "snapshot_type": "zigbee_group",
            "restorable": False,
            "state": after_state,
            "content_hash": after_hash,
        },
        alias=change.name,
        summary=_version_summary(
            f"device.zigbee_group.{_zigbee_group_summary_op(change)}", name=change.name
        ),
    )
    body: dict[str, Any] = {
        "success": True,
        "backend": change.backend,
        "operation": change.operation,
        "name": change.name,
        "content_hash": after_hash,
        "confirmation": (
            "retained_group_state"
            if change.backend == radio_backend.BACKEND_Z2M
            else "zha_operation_complete"
        ),
        "message": "Zigbee group change completed and confirmed.",
    }
    if change.group is not None:
        body["group_entity_id"] = change.group.entity_id
    if advisory:
        body["mesa_advisory"] = advisory
    return _tool_success(json.dumps(body)), "allowed", target_id


@write_boundary
async def _execute_create_zigbee_group(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    return await _execute_zigbee_group_change(
        args, access_key, hass, data, tool_name="create_zigbee_group",
        request_id=request_id, client_ip=client_ip,
    )


@write_boundary
async def _execute_set_zigbee_group_members(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    return await _execute_zigbee_group_change(
        args, access_key, hass, data, tool_name="set_zigbee_group_members",
        request_id=request_id, client_ip=client_ip,
    )


@write_boundary
async def _execute_remove_zigbee_group(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    return await _execute_zigbee_group_change(
        args, access_key, hass, data, tool_name="remove_zigbee_group",
        request_id=request_id, client_ip=client_ip,
    )


async def _tool_remove_zigbee_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: remove a device from the Zigbee network (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "remove_zigbee_device"
    pre = _resolve_radio_device(
        args, access_key, hass, "remove_zigbee_device", require_write=True
    )
    if isinstance(pre, tuple):
        return pre
    diff = lambda: _build_diff_remove_zigbee_device(args, access_key, hass, data)
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (pre.device,),
        tool_name="remove_zigbee_device", service="remove", service_data={},
        args=args, diff=diff, request_id=request_id, client_ip=client_ip,
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate(
        "cap_radio_write", access_key, hass, data,
        tool_name="remove_zigbee_device", args=args, request_id=request_id,
        client_ip=client_ip, diff=diff,
    )
    if blocked is not None:
        return blocked
    return await _execute_remove_zigbee_device(
        args, access_key, hass, data, request_id=request_id, client_ip=client_ip
    )


@write_boundary
async def _execute_remove_zigbee_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "remove_zigbee_device"
    resolved = _resolve_radio_device(
        args, access_key, hass, "remove_zigbee_device", require_write=True
    )
    if isinstance(resolved, tuple):
        return resolved
    device, backend, ieee = resolved.device, resolved.backend, resolved.ieee
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (device,),
        tool_name="remove_zigbee_device", service="remove", service_data={},
        args=args, diff=lambda: _build_diff_remove_zigbee_device(args, access_key, hass, data),
        request_id=request_id, client_ip=client_ip,
    )
    if isinstance(advisory, tuple):
        return advisory
    return _with_mesa_advisory(await _remove_zigbee_device(hass, device, backend, ieee), advisory)


async def _remove_zigbee_device(
    hass: HomeAssistant, device: Any, backend: str, ieee: str
) -> tuple[dict, str, str]:
    """Remove the device from its network after every gate."""
    try:
        async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
            await radio_backend.async_remove_device(hass, backend, ieee)
    except RadioError as exc:
        return _tool_error(str(exc)), "invalid_request", device.id
    except TimeoutError:
        # Removing an unreachable device can outlast the window; the leave request stays queued,
        # so the outcome is unknown, never a failure that invites a retry.
        return _tool_uncertain({
            "status": "partial", "retry_safe": False, "verified": None,
            "message": "Removal started; the network drops the device when it responds or times out.",
        }), "invalid_request", device.id
    except HomeAssistantError as exc:
        _LOGGER.error("remove_zigbee_device failed for %s: %s", ieee, _scrub_log_text(str(exc)))
        return _tool_reported_failure("Failed to remove the device."), "invalid_request", device.id
    verified = await radio_backend.async_confirm_device_removed(hass, backend, ieee)
    if verified is None:
        message = ("The network accepted the removal, but its device list could not be read to confirm it. "
                   "Check with get_radio_device before retrying.")
    elif verified:
        message = "Device removed. Re-pair it to rejoin the network."
    else:
        message = "The network accepted the removal, but it still lists the device."
    return (
        _tool_success(json.dumps({
            "success": True,
            "removed": verified,
            "verified": verified,
            "ieee": ieee,
            "backend": backend,
            "message": message,
        })),
        "allowed",
        device.id,
    )


# One tool per shared radio write ------------------------------------------------------------------

_SCAN_NETWORKS = ("zigbee", "matter", "zwave")


def _scan_network(args: dict) -> str | tuple[dict, str, str]:
    network = args.get("network")
    if network not in _SCAN_NETWORKS:
        return _tool_error("network must be one of: " + ", ".join(_SCAN_NETWORKS) + "."), "invalid_request", SCAN_TOOL
    if network != "zigbee" and "backend" in args:
        return _tool_error("backend applies to the Zigbee network only."), "invalid_request", SCAN_TOOL
    return str(network)


async def _tool_scan_radio_network(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: map one radio network again (Confirm-eligible), by the network it names."""
    network = _scan_network(args)
    if isinstance(network, tuple):
        return network
    if network == "zigbee":
        return await _scan_zigbee(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)
    if network == "zwave":
        return await _scan_zwave(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)
    return await _scan_matter(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)


@write_boundary
async def _execute_scan_radio_network(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Run an approved network map: the named network's own executor checks everything again."""
    network = _scan_network(args)
    if isinstance(network, tuple):
        return network
    if network == "zigbee":
        return await _execute_scan_zigbee(args, access_key, hass, data)
    if network == "zwave":
        return await _execute_scan_zwave(args, access_key, hass, data)
    return await _execute_scan_matter(args, access_key, hass, data)


def _reinterview_radio(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> str | tuple[dict, str, str]:
    """The radio a device to re-interview uses, after the same scope checks every radio write makes.

    Ghost and out-of-scope devices get the shared not-found answer before any radio is named.
    """
    resolved = _resolve_radio_device(args, access_key, hass, REINTERVIEW_TOOL, require_write=True, matter=True,
                                     zwave=True)
    if isinstance(resolved, tuple):
        if resolved[1] == "invalid_request" and resolved[0]["content"][0]["text"] == _NOT_RADIO:
            return (_tool_error("Not a device this tool can re-interview: it covers Zigbee (ZHA and Zigbee2MQTT), "
                                "Matter and Z-Wave devices."), "invalid_request", resolved[2])
        return resolved
    if resolved.backend == matter_radio.DOMAIN:
        return "matter"
    return "zwave" if resolved.backend == zwave_radio.DOMAIN else "zigbee"


async def _tool_reinterview_radio_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: have the device's own integration learn it again (Confirm-eligible)."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    radio = _reinterview_radio(args, access_key, hass)
    if isinstance(radio, tuple):
        return radio
    if radio == "matter":
        return await _reinterview_matter(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)
    if radio == "zwave":
        return await _zwave_device_write(_ZWAVE_REINTERVIEW, args, access_key, hass, data,
                                         request_id=request_id, client_ip=client_ip)
    return await _reinterview_zigbee(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)


@write_boundary
async def _execute_reinterview_radio_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Run an approved re-interview: the device's radio is read again, then its own executor checks."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", REINTERVIEW_TOOL
    radio = _reinterview_radio(args, access_key, hass)
    if isinstance(radio, tuple):
        return radio
    if radio == "matter":
        return await _execute_reinterview_matter(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)
    if radio == "zwave":
        return await _execute_zwave_device_write(_ZWAVE_REINTERVIEW, args, access_key, hass, data,
                                                 request_id=request_id, client_ip=client_ip)
    return await _execute_reinterview_zigbee(args, access_key, hass, data, request_id=request_id, client_ip=client_ip)


# Z-Wave ------------------------------------------------------------------------------------------

def _zwave_device_ids(hass: HomeAssistant) -> list[str]:
    return [device.id for device in device_registry_entries(dr.async_get(hass)) if zwave_radio.is_zwave_device(device)]


def _zwave_names(access_key: AccessKeyRecord, hass: HomeAssistant) -> dict[str, str]:
    """Device id to name for the Z-Wave devices the key may see, as for every radio device."""
    ent_reg = er.async_get(hass)
    snapshot = device_registry_snapshot(hass)
    with_entities = {entry.device_id for entity_id in _accessible_entity_ids(access_key, hass)
                     if (entry := ent_reg.async_get(entity_id)) is not None and entry.device_id}
    names: dict[str, str] = {}
    for device_id in _zwave_device_ids(hass):
        device = snapshot.get(device_id)
        if device is None:
            continue
        if device_id in with_entities or resolve_device_registry_access(
                device_id, access_key, hass, snapshot=snapshot) in (Permission.READ, Permission.WRITE):
            names[device_id] = str(device.name_by_user or device.name or device_id)
    return names


def _zwave_network(access_key: AccessKeyRecord, hass: HomeAssistant) -> dict[str, Any]:
    """The Z-Wave section of get_radio_network, from what Z-Wave JS already keeps; sends nothing."""
    if not zwave_radio.zwave_connected(hass):
        # Said outright: with no connection every node is unknown, which would read as an empty network.
        return {"protocol": "zwave", "error": zwave_radio.NOT_CONNECTED_MESSAGE}
    try:
        return zwave_radio.project_network(hass, _zwave_device_ids(hass), _zwave_names(access_key, hass))
    except Exception:  # one radio must not fail the others
        _LOGGER.debug("Z-Wave network could not be read", exc_info=True)
        return {"protocol": "zwave", "error": "The Z-Wave network could not be read."}


async def _zwave_device(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, device: Any
) -> tuple[dict, str, str]:
    """get_radio_device for a Z-Wave device; ``ping`` also pings it, which sends to the device."""
    ping = args.get("ping", False)
    if not isinstance(ping, bool):
        return _tool_error("ping must be true or false."), "invalid_request", device.id
    if args.get("property") is not None:
        return _tool_error("property applies to Zigbee2MQTT devices only."), "invalid_request", device.id
    try:
        node = zwave_radio.node_for_device(hass, device.id)
    except zwave_radio.ZwaveReadError as exc:
        return (_tool_error(f"Failed to read Z-Wave device: {_scrub_log_text(str(exc))}"),
                "invalid_request", device.id)
    projected = zwave_radio.project_device(hass, node, _zwave_names(access_key, hass))
    if ping:
        try:
            async with asyncio.timeout(PROXY_TIMEOUT_SECONDS):
                projected["ping"] = {"responded": bool(await node.async_ping())}
        except Exception:  # a ping that cannot be sent says so instead of failing the read
            projected["ping"] = {"error": "The ping could not be sent."}
    projected["device_id"] = device.id
    projected["name"] = device.name_by_user or device.name
    area_id = device_registry_snapshot(hass).effective_area_id(device.id)
    if area_id:
        projected["area_id"] = area_id
        if (area := ar.async_get(hass).async_get_area(area_id)) is not None:
            projected["area"] = area.name
    return _tool_success(json.dumps(projected, default=str)), "allowed", device.id


@dataclasses.dataclass(frozen=True)
class _ZwaveWrite:
    """One device-level Z-Wave write: its tool, MESA service name and what it does."""

    tool: str
    service: str
    note: str
    progress: str
    timeout: float
    dead_only: bool = False


_ZWAVE_REINTERVIEW = _ZwaveWrite(
    REINTERVIEW_TOOL, "refresh_info",
    "Interviews the device again from the start; a battery device waits until it next wakes.",
    "Interviewing the Z-Wave device again.", ZWAVE_INTERVIEW_TIMEOUT_SECONDS)
_ZWAVE_ROUTES = _ZwaveWrite(
    "rebuild_zwave_routes", "rebuild_routes",
    "Rebuilds the device's routes; it and its neighbours are busier while it runs.",
    "Rebuilding the Z-Wave device's routes.", ZWAVE_ROUTES_TIMEOUT_SECONDS)
_ZWAVE_REMOVE_FAILED = _ZwaveWrite(
    "remove_zwave_failed_node", "remove_failed_node",
    "Removes the failed device from the Z-Wave network; it must be paired again to come back.",
    "Removing the failed Z-Wave device.", ZWAVE_ROUTES_TIMEOUT_SECONDS, dead_only=True)


def _resolve_zwave_write(
    write: _ZwaveWrite, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[Any, Any] | tuple[dict, str, str]:
    """(device, node) a Z-Wave write may act on, or the refusal; sends nothing to the device."""
    resolved = _resolve_radio_device(args, access_key, hass, write.tool, require_write=True, zwave=True)
    if isinstance(resolved, tuple):
        return resolved
    if resolved.backend != zwave_radio.DOMAIN:
        return _tool_error("Not a Z-Wave device."), "invalid_request", resolved.device.id
    try:
        node = zwave_radio.node_for_device(hass, resolved.device.id)
    except zwave_radio.NotConnected:
        return _tool_error(zwave_radio.NOT_CONNECTED_MESSAGE), "invalid_request", resolved.device.id
    except zwave_radio.ZwaveReadError:
        return _tool_error("Home Assistant's Z-Wave JS integration does not know this device."), "invalid_request", resolved.device.id
    if getattr(node, "is_controller_node", False):
        return _tool_error("This is the Z-Wave controller itself."), "invalid_request", resolved.device.id
    if write.dead_only and zwave_radio.status(node) != zwave_radio.DEAD:
        return (_tool_error("Only a device Z-Wave JS marks as dead can be removed this way; ping it first, or "
                            "exclude it from Home Assistant's Z-Wave page."), "invalid_request", resolved.device.id)
    return resolved.device, node


def _zwave_summary(write: _ZwaveWrite, label: str | None) -> dict[str, Any]:
    """The approval summary of a Z-Wave write, named when the device resolved."""
    if write is _ZWAVE_ROUTES:
        return _summary("zwave_routes.device", label=label) if label else _summary("zwave_routes")
    if write is _ZWAVE_REMOVE_FAILED:
        return _summary("zwave_remove_failed.device", label=label) if label else _summary("zwave_remove_failed")
    return _summary("zwave_reinterview.device", label=label) if label else _summary("zwave_reinterview")


def _zwave_write_diff(write: _ZwaveWrite, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    resolved = _resolve_zwave_write(write, args, access_key, hass)
    if len(resolved) == 3:
        return {"kind": "system_action", **_zwave_summary(write, None), "preview": {}}
    device, node = resolved
    label = device.name_by_user or device.name or device.id
    return {"kind": "system_action", **_zwave_summary(write, label),
            "target": {"type": "device", "id": device.id, "label": label},
            "preview": {"device": label, "manufacturer": device_entry_value(device, "manufacturer"),
                        "model": device_entry_value(device, "model"), "status": zwave_radio.status(node),
                        "note": write.note}}


async def _zwave_device_write(
    write: _ZwaveWrite, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """A Z-Wave device write: scope, MESA on the device, then the capability's approval."""
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", write.tool
    resolved = _resolve_zwave_write(write, args, access_key, hass)
    if len(resolved) == 3:
        return resolved
    device, _node = resolved
    diff = lambda: _zwave_write_diff(write, args, access_key, hass)
    refused = await _radio_device_mesa_gate(
        hass, data, access_key, (device,), tool_name=write.tool, service=write.service, service_data={},
        args=args, diff=diff, request_id=request_id, client_ip=client_ip, resource=device.id, domain=zwave_radio.DOMAIN,
    )
    if isinstance(refused, tuple):
        return refused
    blocked = await _gate("cap_radio_write", access_key, hass, data, tool_name=write.tool, args=args,
                          request_id=request_id, client_ip=client_ip, diff=diff)
    if blocked is not None:
        return blocked
    if write is _ZWAVE_REINTERVIEW:
        return await _execute_reinterview_radio_device(args, access_key, hass, data, request_id=request_id,
                                                       client_ip=client_ip)
    if write is _ZWAVE_ROUTES:
        return await _execute_rebuild_zwave_routes(args, access_key, hass, data, request_id=request_id,
                                                   client_ip=client_ip)
    return await _execute_remove_zwave_failed_node(args, access_key, hass, data, request_id=request_id,
                                                   client_ip=client_ip)


async def _execute_zwave_device_write(
    write: _ZwaveWrite, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Run an approved Z-Wave device write after checking scope, the node and MESA again."""
    # A MESA approval carries no capability of its own, so the current one is read here.
    if effective_cap(access_key, "cap_radio_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", write.tool
    resolved = _resolve_zwave_write(write, args, access_key, hass)
    if len(resolved) == 3:
        return resolved
    device, node = resolved
    advisory = await _radio_device_mesa_gate(
        hass, data, access_key, (device,), tool_name=write.tool, service=write.service, service_data={},
        args=args, diff=lambda: _zwave_write_diff(write, args, access_key, hass), request_id=request_id,
        client_ip=client_ip, resource=device.id, domain=zwave_radio.DOMAIN,
    )
    if isinstance(advisory, tuple):
        return advisory
    # Local: the client library is installed only with Home Assistant's Z-Wave JS integration.
    from zwave_js_server.exceptions import BaseZwaveJSServerError
    _set_progress_status(write.progress)
    mark_dispatch_started()
    try:
        async with asyncio.timeout(write.timeout):
            if write is _ZWAVE_REINTERVIEW:
                await node.async_refresh_info()
                body: dict[str, Any] = {"success": True, "message": (
                    "The interview started; the device's entities update as it answers. A battery device "
                    "answers when it next wakes.")}
            elif write is _ZWAVE_ROUTES:
                rebuilt = await node.client.driver.controller.async_rebuild_node_routes(node)
                body = {"success": bool(rebuilt), "message": "Routes rebuilt." if rebuilt else
                        "Z-Wave JS could not rebuild the device's routes; it may be out of reach or asleep."}
            else:
                await node.client.driver.controller.async_remove_failed_node(node)
                body = {"success": True, "message": "The failed device was removed from the Z-Wave network."}
    except TimeoutError:
        return (_tool_error(f"Z-Wave JS did not finish within {round(write.timeout)} seconds; it may still be "
                            "running. Check the device before retrying."), "invalid_request", device.id)
    except BaseZwaveJSServerError as exc:  # Z-Wave JS refused the command; anything else is an unknown outcome
        _LOGGER.error("Z-Wave %s failed: %s", write.service, _scrub_log_text(str(exc)))
        return _tool_error("Z-Wave JS refused this for the device."), "invalid_request", device.id
    return _with_mesa_advisory((_tool_success(json.dumps(body)), "allowed", device.id), advisory)


async def _tool_rebuild_zwave_routes(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: rebuild one Z-Wave device's routes (Confirm-eligible)."""
    return await _zwave_device_write(_ZWAVE_ROUTES, args, access_key, hass, data,
                                     request_id=request_id, client_ip=client_ip)


@write_boundary
async def _execute_rebuild_zwave_routes(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    return await _execute_zwave_device_write(_ZWAVE_ROUTES, args, access_key, hass, data,
                                             request_id=request_id, client_ip=client_ip)


async def _tool_remove_zwave_failed_node(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: remove a Z-Wave device Z-Wave JS marks as dead (Confirm-eligible)."""
    return await _zwave_device_write(_ZWAVE_REMOVE_FAILED, args, access_key, hass, data,
                                     request_id=request_id, client_ip=client_ip)


@write_boundary
async def _execute_remove_zwave_failed_node(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    return await _execute_zwave_device_write(_ZWAVE_REMOVE_FAILED, args, access_key, hass, data,
                                             request_id=request_id, client_ip=client_ip)


def _zwave_entry_id(hass: HomeAssistant) -> str | tuple[dict, str, str]:
    every = hass.config_entries.async_entries(zwave_radio.DOMAIN)
    entries = [entry for entry in every if entry.state is ConfigEntryState.LOADED]
    if not entries:
        message = zwave_radio.NOT_CONNECTED_MESSAGE if every else "No Z-Wave network is available."
        return _tool_error(message), "invalid_request", SCAN_TOOL
    if len(entries) > 1:
        return (_tool_error("Several Z-Wave networks are set up; map them from Home Assistant's Z-Wave page."),
                "invalid_request", SCAN_TOOL)
    return entries[0].entry_id


def _zwave_scan_diff(names: dict[str, str]) -> dict:
    return {"kind": "system_action", **_summary("zwave_neighbors"),
            "target": {"type": "system", "id": "zwave", "label": "Z-Wave network"},
            "preview": {"visible_device_count": len(names), "target_semantics": "dynamic_accessible_devices",
                        "target_membership": "may_change",
                        "warning": ("This turns the Z-Wave radio off while every device's neighbours are read. "
                                    "No Z-Wave device can be reached until it finishes, so a command sent "
                                    "meanwhile is lost.")}}


async def _scan_zwave(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """Map the Z-Wave network from every device's neighbours (Confirm-eligible)."""
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    entry_id = _zwave_entry_id(hass)
    if isinstance(entry_id, tuple):
        return entry_id
    names = _zwave_names(access_key, hass)
    if not names:
        return _tool_error("No Z-Wave devices are accessible to this access key."), "invalid_request", SCAN_TOOL
    if not _approved_exec_ctx.get():
        for cap in caps:
            if effective_cap(access_key, cap) != CAP_CONFIRM:
                continue
            blocked = await _gate(cap, access_key, hass, data, tool_name=SCAN_TOOL, args=args, request_id=request_id,
                                  client_ip=client_ip, diff=_zwave_scan_diff(names))
            if blocked is not None:
                return blocked
    return await _execute_scan_radio_network(args, access_key, hass, data)


@write_boundary
async def _execute_scan_zwave(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Read every node's neighbours with the radio off, then project them without hidden devices."""
    del args, data
    caps = ("cap_diagnostics", "cap_radio_write")
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", SCAN_TOOL
    entry_id = _zwave_entry_id(hass)
    if isinstance(entry_id, tuple):
        return entry_id
    names = _zwave_names(access_key, hass)
    _set_progress_status("Reading every Z-Wave device's neighbours; the radio is off meanwhile.")
    mark_dispatch_started()
    try:
        neighbors = await zwave_radio.async_neighbors(hass, entry_id)
    except zwave_radio.StillRunning:
        return (_tool_error(f"The Z-Wave neighbour read did not finish within {round(ZWAVE_NEIGHBORS_TIMEOUT_SECONDS)} "
                            "seconds; Home Assistant goes on reading with the radio off until it does. Do not retry "
                            "at once: a second read waits for this one and turns the radio off again."),
                "invalid_request", "zwave")
    except zwave_radio.ZwaveReadError as exc:
        _LOGGER.error("Z-Wave neighbour read failed: %s", _scrub_log_text(str(exc)))
        return _tool_error("The Z-Wave neighbours could not be read."), "invalid_request", "zwave"
    body = {"success": True, **zwave_radio.project_neighbors(hass, neighbors, _zwave_device_ids(hass), names),
            "message": "Z-Wave neighbours read; the radio is on again. Devices this key cannot see were omitted."}
    return _tool_success(json.dumps(body, default=str)), "allowed", "zwave"
