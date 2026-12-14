"""What every scan section shares: the grant, registries read once, exclusions and coverage.

Readability is the grant's own resolver answer, so the scan sees exactly what the Health
agent may read. Entities hidden by a guardrail are kept apart for the one pass that reports their
availability and battery without ever handing them to the agent.
"""

from __future__ import annotations

from collections.abc import Iterator
import fnmatch
import re
import contextvars
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .. import yaml_includes
from ..access_key_store import HealthGrantKey
from ..const import RULE_HIDE
from ..device_semantics import device_entry_value
from ..policy_engine import (
    Permission, device_config_entry_ids, resolve, resolve_config_entry_registry_access, resolve_device_registry_access,
    resolve_registry_access,
)
from ..request_authority import RequestAuthority, request_authority
from ..rules import rules_of
from .store import HealthSettings

_READABLE = (Permission.READ, Permission.WRITE)
# Sections with a read that failed or was refused, kept in ScanContext.shared.
_UNREAD = "unread_sections"


def hidden_now(finding: dict[str, Any], access_key: HealthGrantKey, hass: HomeAssistant) -> bool:
    """Whether a guardrail hides a finding's object now; an object that is gone is not hidden."""
    object_id = str(finding.get("object_id") or "")
    kind = finding.get("object_kind")
    # An automation, script or scene is an entity too, where its finding names it by entity ID.
    if kind == "entity" or (kind in ("automation", "script", "scene") and object_id.startswith(f"{kind}.")):
        return resolve_registry_access(object_id, access_key, hass) is Permission.NO_ACCESS
    if finding.get("object_kind") == "device":
        return resolve_device_registry_access(object_id, access_key, hass) is Permission.NO_ACCESS
    if finding.get("object_kind") == "entry":
        return resolve_config_entry_registry_access(object_id, access_key, hass) is Permission.NO_ACCESS
    return False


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
        # Entity ID patterns such as sensor.docker_*: one expression for all, matched whole.
        patterns = self.exclusions.get("patterns") or []
        self._pattern = re.compile("|".join(fnmatch.translate(item) for item in patterns)) if patterns else None
        self._skipped: set[str] = set()
        self._readable: dict[str, bool] = {}
        self._removed: dict[str, Any] | None = None

    def skip_excluded(self, ident: str) -> None:
        """Count an item an exclusion skipped, once per scan however many sections meet it."""
        self._skipped.add(ident)
        self.cover("_excluded").excluded = len(self._skipped)

    def entry(self, entity_id: str) -> er.RegistryEntry | None:
        return self.entities.async_get(entity_id)

    def removed_at(self, entity_id: str) -> str | None:
        """When an entity that is gone was removed, from the record Home Assistant keeps of a deleted
        registry entry (the latest, when the ID was removed more than once); None when it keeps none."""
        if self._removed is None:
            self._removed = {}
            for deleted in self.entities.deleted_entities.values():
                when = deleted.modified_at
                if (known := self._removed.get(deleted.entity_id)) is None or when > known:
                    self._removed[deleted.entity_id] = when
        removed = self._removed.get(entity_id.lower())
        return removed.isoformat() if removed is not None else None

    def device_of(self, entity_id: str) -> Any | None:
        entry = self.entry(entity_id)
        return self.devices.async_get(entry.device_id) if entry is not None and entry.device_id else None

    def readable(self, entity_id: str) -> bool:
        """The grant's answer, asked once per scan: each ask includes the current guardrails."""
        if (known := self._readable.get(entity_id)) is None:
            known = self._readable[entity_id] = resolve(entity_id, self.key, self.hass) in _READABLE
        return known

    def hidden_entry(self, entry_id: str) -> bool:
        """Whether a guardrail hides a config entry, so its finding is the administrator's alone."""
        return resolve_config_entry_registry_access(entry_id, self.key, self.hass) not in _READABLE

    def hidden_integration(self, domain: str) -> bool:
        """Whether the guardrail on an integration hides it, for a finding no config entry carries."""
        rules = rules_of(self.hass)
        return rules is not None and rules.effective_for_integration(domain).mode == RULE_HIDE

    def shown_state(self, entity_id: str) -> State | None:
        """An entity's state, or None when the Health agent may not read it."""
        if entity_id in self.prohibited or not self.readable(entity_id):
            return None
        return self.hass.states.get(entity_id)

    def excluded_entity(self, entity_id: str) -> bool:
        """Whether an exclusion rule covers this entity, an entity ID pattern matches it, or one covers its
        device, area, labels or integration."""
        rules = self._excluded
        if entity_id in rules.get("entities", ()) or (self._pattern is not None and self._pattern.match(entity_id)):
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
        """Whether an exclusion rule covers this device, the device it is part of, or any hub it
        connects through, however far up."""
        seen: set[str] = set()
        waiting = [device]
        while waiting:
            current = waiting.pop()
            if current is None or current.id in seen:
                continue
            seen.add(current.id)
            if self._excluded_itself(current):
                return True
            # Public fields only: reading via_device_id on a child device is a deprecated shim.
            waiting.extend(self.devices.async_get(link) for key in ("parent_device_id", "via_device_id")
                           if isinstance(link := device_entry_value(current, key), str))
        return False

    def _excluded_itself(self, device: Any) -> bool:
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
        """Live states of entities hidden by a guardrail, for the availability and battery pass only."""
        for entity_id in sorted(self.prohibited):
            state = self.hass.states.get(entity_id)
            if state is not None and not self.excluded_entity(entity_id):
                yield state

    def cover(self, section: str) -> Coverage:
        return self.coverage.setdefault(section, Coverage())

    def could_not_check(self, section: str, count: int = 1) -> None:
        """Record a read that failed: its subjects count as not checked, and a re-check of the section cannot
        tell whether what it no longer finds is fixed."""
        self.cover(section).not_checked += count
        self.shared.setdefault(_UNREAD, set()).add(section)

    def read_everything(self, section: str) -> bool:
        """Whether the section ran to its end with no failed read. Subjects past a budget do not count."""
        return self.cover(section).status == "scanned" and section not in self.shared.get(_UNREAD, ())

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


async def writable_by_grant(ctx: ScanContext, domain: str, entry_id: str) -> bool:
    """Whether the grant's fix could change this automation, script or scene where it is written.

    The check the edit tools make first, asked as the grant, so the edition's authoring rules see
    the grant's own capabilities: Home Assistant's editor file always qualifies, and a hand-written
    file only when the edition admits it for this grant. Side-effect free.
    """
    def check() -> bool:
        request_authority.set(RequestAuthority(ctx.hass, ctx.data, ctx.key.id, ctx.key.access_key_hash))
        return yaml_includes.write_target_refusal(ctx.hass.config.config_dir, domain, entry_id, create=False) is None

    return await ctx.hass.async_add_executor_job(contextvars.copy_context().run, check)


def last_key_use(data: Any, key: Any) -> Any:
    """When this key last did anything: an app's request, or a call of Phoenix's own agent in the audit log.

    Last access in Access Keys counts apps only, so a key used in Agent Chat alone would read as unused.
    """
    used = [key.last_used_at] if key.last_used_at is not None else []
    used += [entry.timestamp for entry in data.audit.query(access_key_id=key.id, limit=1) or ()]
    return max(used, default=None)
