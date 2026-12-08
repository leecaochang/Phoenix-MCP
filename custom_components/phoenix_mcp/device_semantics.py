"""Compatibility-aware Home Assistant device-registry read semantics."""

from __future__ import annotations

import logging
from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass
from typing import Any

import attr

from homeassistant import loader
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class DeviceRegistrySnapshot:
    """One deterministic view of main and child device collections."""

    entries: tuple[Any, ...]
    by_id: dict[str, Any]
    effective_area_by_id: dict[str, str | None]
    parent_by_id: dict[str, str]
    child_parent_by_id: dict[str, str]
    children_by_parent: dict[str, tuple[str, ...]]
    conflicting_ids: frozenset[str]
    invalid_ancestry_ids: frozenset[str]

    def get(self, device_id: str | None) -> Any | None:
        """Return an unambiguous registry entry by id."""
        return self.by_id.get(device_id) if isinstance(device_id, str) else None

    def effective_area_id(self, device_id: str | None) -> str | None:
        """Return Core's effective direct-or-parent area for one device."""
        if not isinstance(device_id, str):
            return None
        return self.effective_area_by_id.get(device_id)

    def parent_id(self, device_id: str | None) -> str | None:
        """Return the direct child parent or ordinary via-device parent."""
        if not isinstance(device_id, str):
            return None
        return self.parent_by_id.get(device_id)

    def child_ids(self, device_id: str) -> tuple[str, ...]:
        """Return direct child and ordinary via-device ids."""
        return self.children_by_parent.get(device_id, ())

    def child_parent_id(self, device_id: str | None) -> str | None:
        """Return a child device's direct main parent id."""
        if not isinstance(device_id, str):
            return None
        return self.child_parent_by_id.get(device_id)

    def part_ids(self, device_id: str | None) -> tuple[str, ...]:
        """Return the child devices that are parts of one main device.

        Via-device dependents are separate products and excluded; a child has no parts.
        """
        if not isinstance(device_id, str) or device_id in self.child_parent_by_id:
            return ()
        return tuple(sorted(
            child_id
            for child_id, parent_id in self.child_parent_by_id.items()
            if parent_id == device_id
        ))


def _single_owner(device: Any) -> list[str]:
    """The one owning config-entry id a device reports, if any."""
    config_entry_id = getattr(device, "config_entry_id", None)
    return [config_entry_id] if isinstance(config_entry_id, str) else []


def device_config_entry_ids(device: Any) -> list[str]:
    """Return a device's owning config-entry ids.

    Reads config_entry_id unless the device is a restored composite, avoiding the deprecation
    warning on config_entries.
    """
    if not getattr(device, "is_composite_device", False):
        return _single_owner(device)
    config_entries = getattr(device, "config_entries", None)
    if not isinstance(config_entries, (set, frozenset, list, tuple)):
        return _single_owner(device)
    return sorted(entry_id for entry_id in config_entries if isinstance(entry_id, str))


def device_authority_chain(
    hass: HomeAssistant, device_id: str | None
) -> tuple[str, ...] | None:
    """Return a device and, for a child device, its main parent.
    A parent's node governs a child as an ancestor; via_device is not followed. Returns an
    empty tuple without a device and None for malformed ancestry, on which callers fail
    closed.
    """
    if not isinstance(device_id, str) or not device_id:
        return ()
    registry = dr.async_get(hass)
    device = registry.async_get(device_id)
    parent_id = getattr(device, "parent_device_id", None) if device is not None else None
    if parent_id is None:
        return (device_id,)
    parent = registry.async_get(parent_id) if isinstance(parent_id, str) and parent_id else None
    if parent is None or getattr(parent, "parent_device_id", None) is not None:
        return None
    return (device_id, parent_id)


def device_effective_area_id(hass: HomeAssistant, device_id: str | None) -> str | None:
    """Return one device's direct-or-parent area without a registry-wide snapshot.

    The single-device form of DeviceRegistrySnapshot.effective_area_id, for a
    lookup that runs once per entity.
    """
    if not isinstance(device_id, str) or not device_id:
        return None
    registry = dr.async_get(hass)
    device = registry.async_get(device_id)
    if device is None:
        return None
    document = _entry_document(device)
    parent_id = _valid_id(document.get("parent_device_id"))
    documents: dict[str, Mapping[str, Any]] = {}
    if parent_id is not None and (parent := registry.async_get(parent_id)) is not None:
        documents[parent_id] = _entry_document(parent)
    return _effective_area(document, documents)[0]


def _collection_entries(collection: object) -> Collection[Any]:
    """Return a registry collection view's entries, or nothing for any other shape."""
    if isinstance(collection, Collection):
        return collection
    return ()


def _entry_document(entry: Any) -> dict[str, Any]:
    """Return the public registry representation without compatibility attrs."""
    document = getattr(entry, "dict_repr", None)
    if isinstance(document, Mapping):
        return dict(document)
    if isinstance(entry, Mapping):
        return dict(entry)
    return {
        "id": getattr(entry, "id", None),
        "area_id": getattr(entry, "area_id", None),
        "parent_device_id": getattr(entry, "parent_device_id", None),
        "via_device_id": getattr(entry, "via_device_id", None),
    }


def device_entry_value(entry: Any, key: str, default: Any = None) -> Any:
    """Read a public device field without child compatibility shims."""
    return _entry_document(entry).get(key, default)


def _valid_id(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _effective_area(
    document: Mapping[str, Any], documents_by_id: Mapping[str, Mapping[str, Any]]
) -> tuple[str | None, bool]:
    """Return effective area and whether malformed ancestry was encountered."""
    direct_area = document.get("area_id")
    if direct_area is not None:
        return (_valid_id(direct_area), _valid_id(direct_area) is None)

    parent_value = document.get("parent_device_id")
    if parent_value is None:
        return None, False
    parent_id = _valid_id(parent_value)
    if parent_id is None:
        return None, True
    parent = documents_by_id.get(parent_id)
    if parent is None or parent.get("parent_device_id") is not None:
        return None, True
    parent_area = parent.get("area_id")
    if parent_area is None:
        return None, False
    area_id = _valid_id(parent_area)
    return area_id, area_id is None


def device_registry_snapshot_from_registry(registry: Any) -> DeviceRegistrySnapshot:
    """Build one snapshot across the main and child device collections."""
    collections = [getattr(registry, "devices", ()), getattr(registry, "child_devices", ())]

    order: list[str] = []
    by_id: dict[str, Any] = {}
    documents: dict[str, dict[str, Any]] = {}
    conflicts: set[str] = set()
    for collection in collections:
        for entry in _collection_entries(collection):
            document = _entry_document(entry)
            device_id = _valid_id(document.get("id"))
            if device_id is None or device_id in conflicts:
                continue
            if device_id not in by_id:
                order.append(device_id)
                by_id[device_id] = entry
                documents[device_id] = document
                continue
            if documents[device_id] != document:
                conflicts.add(device_id)
                del by_id[device_id]
                del documents[device_id]

    if conflicts:
        _LOGGER.warning(
            "Device registry contained conflicting identity rows; excluding %d "
            "ambiguous device id(s)",
            len(conflicts),
        )

    effective_areas: dict[str, str | None] = {}
    invalid_ancestry: set[str] = set()
    parent_by_id: dict[str, str] = {}
    child_parent_by_id: dict[str, str] = {}
    children: dict[str, list[str]] = {}
    for device_id, document in documents.items():
        effective_areas[device_id], invalid = _effective_area(document, documents)
        if invalid:
            invalid_ancestry.add(device_id)
        child_parent = document.get("parent_device_id")
        relation_parent = _valid_id(
            child_parent if child_parent is not None else document.get("via_device_id")
        )
        if relation_parent is not None and relation_parent in documents:
            parent_by_id[device_id] = relation_parent
            if child_parent is not None:
                child_parent_by_id[device_id] = relation_parent
            children.setdefault(relation_parent, []).append(device_id)

    entries = tuple(by_id[device_id] for device_id in order if device_id in by_id)
    return DeviceRegistrySnapshot(
        entries=entries,
        by_id=by_id,
        effective_area_by_id=effective_areas,
        parent_by_id=parent_by_id,
        child_parent_by_id=child_parent_by_id,
        children_by_parent={
            parent_id: tuple(sorted(child_ids))
            for parent_id, child_ids in children.items()
        },
        conflicting_ids=frozenset(conflicts),
        invalid_ancestry_ids=frozenset(invalid_ancestry),
    )


def device_registry_snapshot(hass: HomeAssistant) -> DeviceRegistrySnapshot:
    """Build the current compatibility-aware device snapshot."""
    return device_registry_snapshot_from_registry(dr.async_get(hass))


class LiveDeviceSnapshot:
    """A device snapshot that stays current across awaits, rebuilt only after a registry change.

    Home Assistant fires its device registry event synchronously on every create, update and
    removal, so current() equals a fresh snapshot while building one only when something changed.
    Event loop only; close() when done.
    """

    def __init__(self, hass: HomeAssistant) -> None:
        self._hass = hass
        self._snapshot: DeviceRegistrySnapshot | None = None
        self._unsubscribe: Callable[[], None] | None = hass.bus.async_listen(
            dr.EVENT_DEVICE_REGISTRY_UPDATED, self._changed)

    @callback
    def _changed(self, _event: Event[Any]) -> None:
        self._snapshot = None

    def current(self) -> DeviceRegistrySnapshot:
        """Return the snapshot, rebuilding it when the registry changed since the last read."""
        if self._snapshot is None:
            self._snapshot = device_registry_snapshot(self._hass)
        return self._snapshot

    def close(self) -> None:
        """Stop listening; safe to call twice."""
        if self._unsubscribe is not None:
            self._unsubscribe()
            self._unsubscribe = None


def update_device_registry_entry(
    registry: Any, device_id: str, updates: dict[str, Any]
) -> Any | None:
    """Update a main or child device through the registry method for its kind."""
    snapshot = device_registry_snapshot_from_registry(registry)
    device = snapshot.get(device_id)
    if device is None:
        return None
    document = _entry_document(device)
    if document.get("parent_device_id") is not None:
        return registry.async_update_child_device(device_id, **updates)
    return registry.async_update_device(device_id, **updates)


def entity_device_name(hass: HomeAssistant, entry: Any) -> str | None:
    """Return the name of the device an entity belongs to, if it has one."""
    device = device_registry_snapshot(hass).get(getattr(entry, "device_id", None))
    if device is None:
        return None
    name = device_entry_value(device, "name_by_user") or device_entry_value(device, "name")
    return name if isinstance(name, str) and name else None


def entity_follows_device_name(hass: HomeAssistant, entry: Any) -> bool:
    """Return whether HA shows this entity under its device name when its override is empty.

    Asks HA's friendly-name helper about the entry without ``compat_name``, which that
    helper reads first.
    """
    device_name = entity_device_name(hass, entry)
    if device_name is None:
        return False
    cleared = attr.evolve(entry, name="", compat_name=None)
    return bool(er.async_get_legacy_friendly_name(hass, cleared) == device_name)


def entity_full_name(hass: HomeAssistant, entry: Any, friendly_name: str | None = None) -> str | None:
    """Return HA's composed name for an entity, else ``friendly_name``."""
    if entry is None:
        return friendly_name
    return er.async_get_full_entity_name(hass, entry) or friendly_name


def _names_hidden_parent(hass: HomeAssistant, entry: Any, parent_readable: Callable[[str], bool]) -> bool:
    """Whether HA's composed name of an entity can start with a main parent the caller cannot read."""
    device_id = getattr(entry, "device_id", None)
    device = dr.async_get(hass).async_get(device_id) if isinstance(device_id, str) else None
    parent_id = _valid_id(_entry_document(device).get("parent_device_id")) if device is not None else None
    return parent_id is not None and not parent_readable(parent_id)


def readable_full_name(
    hass: HomeAssistant, entry: Any, friendly_name: str | None, parent_readable: Callable[[str], bool],
) -> str | None:
    """HA's composed name, or `friendly_name` when the composed one could name a hidden parent."""
    if _names_hidden_parent(hass, entry, parent_readable):
        return friendly_name
    return entity_full_name(hass, entry, friendly_name)


def composed_name_fields(
    hass: HomeAssistant, entry: Any, friendly_name: str | None, parent_readable: Callable[[str], bool],
) -> dict[str, str]:
    """`composed_name` for a read, present only when it says more than `friendly_name` does."""
    composed = readable_full_name(hass, entry, friendly_name, parent_readable)
    return {"composed_name": composed} if composed and composed != friendly_name else {}


def readable_entity_aliases(
    hass: HomeAssistant, entry: Any, friendly_name: str | None, parent_readable: Callable[[str], bool],
) -> list[str]:
    """HA's resolved aliases; the entry for the computed name follows `readable_full_name`."""
    if not _names_hidden_parent(hass, entry, parent_readable):
        return er.async_get_entity_aliases(hass, entry)
    aliases = [alias.strip() if isinstance(alias, str) else friendly_name for alias in entry.aliases or ()]
    return [alias for alias in aliases if alias]


def entity_name_source(hass: HomeAssistant, entry: Any) -> str:
    """Name an entity's naming state: custom, device, integration, or none."""
    name = getattr(entry, "name", None)
    if name:
        return "custom"
    if name is None:
        return "integration"
    return "device" if entity_follows_device_name(hass, entry) else "none"


def effective_entity_area_id(entry: Any, snapshot: DeviceRegistrySnapshot) -> str | None:
    """Return an entity's direct area or its device's effective area."""
    if entry is None:
        return None
    direct_area = getattr(entry, "area_id", None)
    if direct_area is not None:
        return _valid_id(direct_area)
    return snapshot.effective_area_id(getattr(entry, "device_id", None))


async def device_removal_hook(hass: HomeAssistant, entry: Any) -> Any | None:
    """Load an integration and return its device-removal hook, if supported.

    Loading is the authoritative check, repeated in the executor, since HA's support cache can be
    uninitialized.
    """
    try:
        integration = await loader.async_get_integration(hass, entry.domain)
        component = await integration.async_get_component()
    except (ImportError, loader.IntegrationNotFound):
        return None
    except Exception:  # a broken integration must fail closed
        _LOGGER.exception(
            "Could not load %s to resolve device removal support", entry.domain
        )
        return None
    hook = getattr(component, "async_remove_config_entry_device", None)
    return hook if callable(hook) else None
