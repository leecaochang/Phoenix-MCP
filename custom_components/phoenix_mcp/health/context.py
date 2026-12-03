"""What every scan section shares: the grant, registries read once, exclusions and coverage.

Readability is the grant's own resolver answer, so the scan sees exactly what the Health
agent may read. MESA Prohibited entities are kept apart for the one pass that reports their
availability and battery without ever handing them to the agent.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from ..access_key_store import HealthGrantKey
from ..policy_engine import Permission, device_config_entry_ids, resolve
from .store import HealthSettings

_READABLE = (Permission.READ, Permission.WRITE)


@dataclass
class Coverage:
    """How far one section got: scanned, turned off, skipped with a reason, timed out, cancelled."""

    status: str = "scanned"
    reason: str | None = None
    checked: int = 0
    excluded: int = 0
    not_checked: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {key: value for key, value in self.__dict__.items() if value not in (None, 0) or key == "status"}


@dataclass
class ScanContext:
    """One scan's shared view of the home, built once at its start."""

    hass: HomeAssistant
    data: Any
    key: HealthGrantKey
    settings: HealthSettings
    exclusions: dict[str, list[str]]
    prohibited: frozenset[str]
    now: datetime
    entities: er.EntityRegistry = field(init=False)
    devices: dr.DeviceRegistry = field(init=False)
    coverage: dict[str, Coverage] = field(default_factory=dict)
    # Extra state the sections pass on: offline devices for cause grouping, failed entries.
    shared: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.entities = er.async_get(self.hass)
        self.devices = dr.async_get(self.hass)
        self._excluded = {kind: frozenset(ids) for kind, ids in self.exclusions.items()}
        self._skipped: set[str] = set()
        self._readable: dict[str, bool] = {}

    def skip_excluded(self, ident: str) -> None:
        """Count an item an exclusion skipped, once per scan however many sections meet it."""
        self._skipped.add(ident)
        self.cover("_excluded").excluded = len(self._skipped)

    def entry(self, entity_id: str) -> er.RegistryEntry | None:
        return self.entities.async_get(entity_id)

    def device_of(self, entity_id: str) -> Any | None:
        entry = self.entry(entity_id)
        return self.devices.async_get(entry.device_id) if entry is not None and entry.device_id else None

    def readable(self, entity_id: str) -> bool:
        """The grant's answer, asked once per scan: each ask includes MESA's current policy."""
        if (known := self._readable.get(entity_id)) is None:
            known = self._readable[entity_id] = resolve(entity_id, self.key, self.hass) in _READABLE
        return known

    def excluded_entity(self, entity_id: str) -> bool:
        """Whether an exclusion rule covers this entity, its device, area, labels or integration."""
        rules = self._excluded
        if entity_id in rules.get("entities", ()):
            return True
        entry = self.entry(entity_id)
        if entry is None:
            return False
        device = self.devices.async_get(entry.device_id) if entry.device_id else None
        if device is not None and self.excluded_device(device):
            return True
        area = entry.area_id or (device.area_id if device is not None else None)
        return (area in rules.get("areas", ()) or entry.platform in rules.get("integrations", ())
                or bool(set(entry.labels) & rules.get("labels", frozenset())))

    def excluded_device(self, device: Any) -> bool:
        rules = self._excluded
        domains = {entry.domain for entry_id in device_config_entry_ids(device)
                   if (entry := self.hass.config_entries.async_get_entry(entry_id)) is not None}
        return (device.id in rules.get("devices", ()) or device.area_id in rules.get("areas", ())
                or bool(set(device.labels) & rules.get("labels", frozenset()))
                or bool(domains & rules.get("integrations", frozenset())))

    def excluded_integration(self, domain: str) -> bool:
        return domain in self._excluded.get("integrations", ())

    def states(self, domain: str | None = None) -> Iterator[State]:
        """Live states the grant may read and no exclusion covers."""
        for state in (self.hass.states.async_all(domain) if domain else self.hass.states.async_all()):
            if state.entity_id in self.prohibited:
                continue
            if self.excluded_entity(state.entity_id):
                self.skip_excluded(state.entity_id)
                continue
            if self.readable(state.entity_id):
                yield state

    def prohibited_states(self) -> Iterator[State]:
        """Live states of MESA Prohibited entities, for the availability and battery pass only."""
        for entity_id in sorted(self.prohibited):
            state = self.hass.states.get(entity_id)
            if state is not None and not self.excluded_entity(entity_id):
                yield state

    def cover(self, section: str) -> Coverage:
        return self.coverage.setdefault(section, Coverage())

    def area_name(self, entity_id: str) -> str | None:
        entry = self.entry(entity_id)
        if entry is None:
            return None
        area_id = entry.area_id
        if area_id is None and entry.device_id and (device := self.devices.async_get(entry.device_id)):
            area_id = device.area_id
        if area_id is None:
            return None
        # Local: always loaded with Core's registries.
        from homeassistant.helpers import area_registry as ar
        area = ar.async_get(self.hass).async_get_area(area_id)
        return area.name if area is not None else None

    @staticmethod
    def device_name(device: Any) -> str:
        return device.name_by_user or device.name or device.id
