"""Global rules: Allow, Confirm, Read-only or Hide on a domain, integration, area, device or entity.

Rules apply to every access key. An entity's rule is the one at the most specific level that has
one; no rule anywhere reads as Allow. A switch Home Assistant converted into a light, lock or
another type also follows the converted entity's rule when that is stricter. The file is the one
owner of what rules exist.
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass
import glob
import logging
import os
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import (
    DOMAIN, DURABLE_STATE_KEY, RULE_ALLOW, RULE_HIDE, RULE_LEVEL_UNREADABLE, RULE_LEVELS, RULE_MODES, RULE_READ_ONLY,
    RULE_STARTER, RULE_STRICTNESS, RULES_STORAGE_KEY, RULES_STORAGE_VERSION,
)
from .device_semantics import device_authority_chain, device_config_entry_ids, device_effective_area_id
from .durable_storage import DurableStorageError, DurableStore, save_through_cancellation

_LOGGER = logging.getLogger(__name__)

type RuleTable = dict[str, dict[str, str]]


class RulesSaveError(DurableStorageError):
    """A rule change was not written, and memory still holds the rules on disk."""


class RulesUnreadableError(Exception):
    """The rules file cannot be trusted, so no rule may be changed until it is repaired."""


@dataclass(frozen=True, slots=True)
class EffectiveRule:
    """The rule that governs one entity, and the level and id it was set at (None: no rule)."""

    mode: str
    level: str | None = None
    key: str | None = None


_NO_RULE = EffectiveRule(RULE_ALLOW)
_CURRENT_AREA: Any = object()
_UNREADABLE = EffectiveRule(RULE_HIDE, RULE_LEVEL_UNREADABLE)


# Home Assistant's "Change device type of a switch" helper: an entity of another domain that drives a switch.
SWITCH_AS_X_PLATFORM = "switch_as_x"


def converted_entities(hass: HomeAssistant, entity_id: str) -> list[er.RegistryEntry]:
    """The entities Home Assistant made from this switch to give it another type; empty for anything else.

    A disabled one still counts, so disabling it never lifts the rule its switch follows.
    """
    registry = er.async_get(hass)
    entry = registry.async_get(entity_id)
    names = {entity_id} if entry is None else {entry.entity_id, entry.id}
    if not (entity_id if entry is None else entry.entity_id).startswith("switch."):
        return []
    return [
        converted for helper in hass.config_entries.async_entries(SWITCH_AS_X_PLATFORM)
        if helper.options.get("entity_id") in names
        for converted in er.async_entries_for_config_entry(registry, helper.entry_id)
    ]


def _empty() -> RuleTable:
    return {level: {} for level in RULE_LEVELS}


def _starter() -> RuleTable:
    table = _empty()
    for level, rules in RULE_STARTER.items():
        table[level].update(rules)
    return table


def _parse(raw: Any) -> RuleTable | None:
    """The rule table a stored document holds, or None when it is not one Phoenix wrote."""
    if not isinstance(raw, dict) or not isinstance(raw.get("rules"), dict):
        return None
    table = _empty()
    for level, rules in raw["rules"].items():
        if level not in table or not isinstance(rules, dict):
            return None
        for key, mode in rules.items():
            if not isinstance(key, str) or not key or not isinstance(mode, str) or mode not in RULE_MODES:
                return None
            table[level][key] = mode
    return table


def _parse_entity_ids(raw: Any) -> dict[str, str]:
    """The last known entity ID of each ruled registry entry; a file from before it was kept has none."""
    stored = raw.get("entity_ids") if isinstance(raw, dict) else None
    if not isinstance(stored, dict):
        return {}
    return {key: value for key, value in stored.items() if isinstance(key, str) and isinstance(value, str)}


def _corrupt_copies(path: str) -> list[str]:
    """Copies Home Assistant set aside when a store could not be parsed. Touches the disk."""
    return glob.glob(f"{glob.escape(path)}.corrupt.*")


class GlobalRules:
    """The rules in force, loaded once per process and rewritten whole on each change.

    An unreadable file hides every entity from agents and refuses changes until it is restored
    or deleted, since starting from no rules would lift every restriction the owner set.
    """

    def __init__(self, store: Store[dict] | None = None) -> None:
        self._store = store
        self._rules: RuleTable = _empty()
        # Each ruled registry entry's entity ID, so its rule outlives the registry: Home Assistant starts a
        # new registry, with new entry ids, when its file is corrupt.
        self._entity_ids: dict[str, str] = {}
        self.lock = asyncio.Lock()
        self.unreadable: str | None = None
        # Whether any rule hides or makes Read-only, kept with the table so the permission
        # check on every entity read skips the lookup when no such rule exists.
        self._restricts = False

    async def async_load(self, hass: HomeAssistant) -> None:
        """Read the file; a missing file starts the starter rules and writes them."""
        if self._store is None:
            return
        path = self._store.path
        try:
            raw = await self._store.async_load()
        except Exception as err:
            # A wrong envelope (a list, a missing version or data key, a newer version) is raised
            # by Home Assistant before Phoenix sees the document; setup must still finish.
            self.unreadable = (f"The rules file at {path} cannot be read ({type(err).__name__}). Restore it from a backup, "
                               "or delete it to start again with the starter rules, then reload Phoenix MCP.")
            self._restricts = True
            _LOGGER.error("%s Until then every entity is hidden from agents.", self.unreadable)
            return
        if raw is None:
            if corrupt := await hass.async_add_executor_job(_corrupt_copies, path):
                self.unreadable = (f"The rules file is corrupt. Copy {sorted(corrupt)[-1]} back to {path}, "
                                   "or delete that copy to start again with the starter rules, then reload Phoenix MCP.")
            elif await hass.async_add_executor_job(os.path.exists, path):
                self.unreadable = f"The rules file at {path} is empty. Delete it to start again with the starter rules."
            else:
                try:
                    await self._async_commit(_starter())
                except RulesSaveError:
                    # In force now; the next rule change writes the file.
                    self._use(_starter())
                    _LOGGER.warning("The starter rules could not be saved; they apply until the next change saves them")
                return
        else:
            table = _parse(raw)
            if table is not None:
                self._use(table, _parse_entity_ids(raw))
                return
            self.unreadable = (f"The rules file at {path} has an invalid shape. Restore it from a backup, "
                               "or delete it to start again with the starter rules, then reload Phoenix MCP.")
        self._restricts = True
        _LOGGER.error("%s Until then every entity is hidden from agents.", self.unreadable)

    async def async_retry_load(self, hass: HomeAssistant) -> None:
        """Read an unreadable file again, so a reload picks up a repaired one."""
        if self.unreadable is None:
            return
        async with self.lock:
            # Read into a fresh owner, so the hide-everything fallback holds until the swap.
            fresh = GlobalRules(self._store)
            await fresh.async_load(hass)
            self._rules, self._entity_ids = fresh._rules, fresh._entity_ids
            self._restricts, self.unreadable = fresh._restricts, fresh.unreadable

    async def _async_commit(self, table: RuleTable, entity_ids: dict[str, str] | None = None) -> None:
        """Write ``table``, with the entity ID of each registry entry it rules, and make it current only once the write succeeded, even for a caller that went away."""
        async def commit() -> None:
            if self._store is not None:
                try:
                    await self._store.async_save({"rules": table, "entity_ids": entity_ids or {}})
                except DurableStorageError as err:
                    raise RulesSaveError("The rules could not be saved.") from err
            self._use(table, entity_ids)
        await save_through_cancellation(commit())

    def _use(self, table: RuleTable, entity_ids: dict[str, str] | None = None) -> None:
        self._rules = table
        self._entity_ids = entity_ids or {}
        self._restricts = any(mode in (RULE_HIDE, RULE_READ_ONLY) for rules in table.values() for mode in rules.values())

    # -- reading --------------------------------------------------------------

    def has_rules(self, mode: str | None = None) -> bool:
        """Whether any rule is set, or any rule with ``mode``; an unreadable file counts."""
        if self.unreadable is not None:
            return True
        return any(mode is None or value == mode for rules in self._rules.values() for value in rules.values())

    def restricts(self) -> bool:
        """Whether any rule (or an unreadable file) hides an entity or makes it Read-only."""
        return self._restricts

    def own_rule(self, level: str, key: str) -> str | None:
        """The rule set at exactly this level and stored key, if any."""
        return self._rules.get(level, {}).get(key)

    def admin_table(self, hass: HomeAssistant) -> RuleTable:
        """Every rule, entity rules under their current entity ID (a removed entity keeps its stored key)."""
        registry = er.async_get(hass)
        table = copy.deepcopy(self._rules)
        entities: dict[str, str] = {}
        for key, mode in table["entities"].items():
            entry = registry.async_get(key)
            # The rule under the registry entry wins over one left under the entity ID.
            if entry is None or key == entry.id or entry.entity_id not in entities:
                entities[entry.entity_id if entry is not None else key] = mode
        table["entities"] = entities
        return table

    def effective(self, hass: HomeAssistant, entity_id: str, *, area_id: Any = _CURRENT_AREA,
                  inherited: bool = False) -> EffectiveRule:
        """The rule for one entity: the first level with a rule, from entity to domain. Event loop only.

        A converted switch drives the same device as the entity made from it, so it follows that
        entity's rule where that is stricter, unless the switch has a rule of its own.

        ``area_id`` asks what the rule would be with the entity in another area (None: no area), and
        ``inherited`` what it would be with no rule of its own.
        """
        if self.unreadable is not None:
            return _UNREADABLE
        entity_id = entity_id.lower()
        rule = self._by_level(hass, entity_id, area_id=area_id, inherited=inherited)
        if rule.level == "entities":
            return rule
        for converted in converted_entities(hass, entity_id):
            other = self._by_level(hass, converted.entity_id)
            if RULE_STRICTNESS[other.mode] > RULE_STRICTNESS[rule.mode]:
                rule = other
        return rule

    def _by_level(self, hass: HomeAssistant, entity_id: str, *, area_id: Any = _CURRENT_AREA,
                  inherited: bool = False) -> EffectiveRule:
        """The rule an entity's own levels give it, before any entity converted from it."""
        entry = er.async_get(hass).async_get(entity_id)
        if entry is not None:
            entity_id = entry.entity_id
        rules = self._rules
        # A rule set while the entity had no registry entry stays under its entity ID until changed.
        own = rules["entities"].get(entry.id) if entry is not None else None
        if not inherited and (mode := own or rules["entities"].get(entity_id)) is not None:
            return EffectiveRule(mode, "entities", entity_id)
        device_id = entry.device_id if entry is not None else None
        for device in device_authority_chain(hass, device_id) or ():
            if (mode := rules["devices"].get(device)) is not None:
                return EffectiveRule(mode, "devices", device)
        if area_id is _CURRENT_AREA:
            area_id = (entry.area_id if entry is not None else None) or device_effective_area_id(hass, device_id)
        if area_id and (mode := rules["areas"].get(area_id)) is not None:
            return EffectiveRule(mode, "areas", area_id)
        platform = entry.platform if entry is not None else None
        if platform and (mode := rules["integrations"].get(platform)) is not None:
            return EffectiveRule(mode, "integrations", platform)
        domain = entity_id.split(".", 1)[0]
        if (mode := rules["domains"].get(domain)) is not None:
            return EffectiveRule(mode, "domains", domain)
        return _NO_RULE

    def effective_for_device(self, hass: HomeAssistant, device_id: str, *, inherited: bool = False) -> EffectiveRule:
        """The rule for a device itself: device, main parent, area, then its integration. Event loop only.

        ``inherited`` asks what it would be with no rule of its own.
        """
        if self.unreadable is not None:
            return _UNREADABLE
        rules = self._rules
        for device in device_authority_chain(hass, device_id) or (device_id,):
            if inherited and device == device_id:
                continue
            if (mode := rules["devices"].get(device)) is not None:
                return EffectiveRule(mode, "devices", device)
        area_id = device_effective_area_id(hass, device_id)
        if area_id and (mode := rules["areas"].get(area_id)) is not None:
            return EffectiveRule(mode, "areas", area_id)
        entry = dr.async_get(hass).async_get(device_id)
        entry_ids = [] if entry is None else device_config_entry_ids(entry)
        for entry_id in entry_ids:
            config_entry = hass.config_entries.async_get_entry(entry_id)
            if config_entry is not None and (mode := rules["integrations"].get(config_entry.domain)) is not None:
                return EffectiveRule(mode, "integrations", config_entry.domain)
        return _NO_RULE

    def effective_for_domain(self, domain: str) -> EffectiveRule:
        """The rule set on a whole domain, for an action that carries no entity (a legacy notify service)."""
        if self.unreadable is not None:
            return _UNREADABLE
        if (mode := self._rules["domains"].get(domain)) is not None:
            return EffectiveRule(mode, "domains", domain)
        return _NO_RULE

    def effective_for_integration(self, domain: str) -> EffectiveRule:
        """The rule for a config entry that owns no entity or device: its integration's, else none."""
        if self.unreadable is not None:
            return _UNREADABLE
        if (mode := self._rules["integrations"].get(domain)) is not None:
            return EffectiveRule(mode, "integrations", domain)
        return _NO_RULE

    # -- changing -------------------------------------------------------------

    def storage_key(self, hass: HomeAssistant, level: str, key: str) -> str:
        """The key a rule is stored under: an entity's registry entry id when it has one."""
        if level != "entities":
            return key
        entry = er.async_get(hass).async_get(key.lower())
        return entry.id if entry is not None else key.lower()

    async def async_set(self, hass: HomeAssistant, level: str, key: str, mode: str | None) -> str | None:
        """Set (or with None remove) one rule and save. Returns the rule it replaced.

        Raises RulesUnreadableError while the file is unreadable, and RulesSaveError when the
        write failed, in which case nothing changed.
        """
        if level not in RULE_LEVELS or (mode is not None and mode not in RULE_MODES):
            raise ValueError("unknown rule level or mode")
        async with self.lock:
            if self.unreadable is not None:
                raise RulesUnreadableError(self.unreadable)
            stored = self.storage_key(hass, level, key)
            table = copy.deepcopy(self._rules)
            prior = table[level].get(stored)
            if level == "entities" and stored != key.lower():
                # Fold in a rule set before the entity had a registry entry.
                left = table[level].pop(key.lower(), None)
                prior = prior or left
            if mode is None:
                table[level].pop(stored, None)
            else:
                table[level][stored] = mode
            if table != self._rules:
                await self._async_commit(table, self._known_entity_ids(hass, table))
            return prior

    def _known_entity_ids(self, hass: HomeAssistant, table: RuleTable) -> dict[str, str]:
        """The entity ID of each registry entry ``table`` rules: today's, else the last one known."""
        registry = er.async_get(hass)
        known: dict[str, str] = {}
        for key in table["entities"]:
            if "." in key:
                continue
            entry = registry.async_get(key)
            entity_id = entry.entity_id if entry is not None else self._entity_ids.get(key)
            if entity_id is not None:
                known[key] = entity_id
        return known

    def rebinds(self, hass: HomeAssistant) -> dict[str, str]:
        """Entity rules stored under a key that no longer names their entity, mapped to the key that does.

        A rule is kept under the entity's registry id so a rename keeps it. Two cases leave it
        under the wrong key: a rule set on an entity ID before the entity was registered, which
        belongs under the registry id once there is one, and a rule whose registry entry is gone,
        which follows the entity ID so that an entity created again under that ID is still ruled.
        The entry is gone when the entity was removed, and when the registry itself was lost and
        started again: that one keeps no record of it, so the entity ID saved with the rule is used.
        """
        registry = er.async_get(hass)
        removed = {item.id: item.entity_id for item in registry.deleted_entities.values()}
        moves: dict[str, str] = {}
        for key in self._rules["entities"]:
            if "." in key:
                entry = registry.async_get(key)
                if entry is not None:
                    moves[key] = entry.id
            elif registry.async_get(key) is None and (
                    entity_id := removed.get(key) or self._entity_ids.get(key)) is not None:
                again = registry.async_get(entity_id)
                moves[key] = again.id if again is not None else entity_id
        return moves

    def unsettled(self, hass: HomeAssistant) -> bool:
        """Whether a rule must move to another key, or an entity ID saved with one is out of date."""
        return bool(self.rebinds(hass)) or self._known_entity_ids(hass, self._rules) != self._entity_ids

    def unmatched(self, hass: HomeAssistant) -> list[tuple[str, str, str]]:
        """(level, key, mode) of each restriction on an entity, device or area Home Assistant no longer has.

        An Allow is left out, since losing it makes nothing looser, and so are integrations and domains,
        which may be ruled before anything of theirs exists.
        """
        entities, devices, areas = er.async_get(hass), dr.async_get(hass), ar.async_get(hass)

        def gone(level: str, key: str) -> bool:
            if level == "entities":
                return entities.async_get(key) is None and ("." not in key or hass.states.get(key) is None)
            return (devices.async_get(key) if level == "devices" else areas.async_get_area(key)) is None

        return [(level, key, mode) for level in ("entities", "devices", "areas")
                for key, mode in self._rules[level].items() if mode != RULE_ALLOW and gone(level, key)]

    async def async_rebind(self, hass: HomeAssistant) -> None:
        """Move entity rules to the key that names their entity now, and keep the entity IDs saved with
        them current. Event loop only."""
        if self.unreadable is not None or not self.unsettled(hass):
            return
        async with self.lock:
            if self.unreadable is not None or not self.unsettled(hass):
                return
            moves = self.rebinds(hass)
            table = copy.deepcopy(self._rules)
            for old, new in moves.items():
                mode = table["entities"].pop(old)
                kept = table["entities"].get(new)
                # Both keys held a rule: the stricter stays, so a move never loosens anything.
                if kept is None or RULE_STRICTNESS[mode] > RULE_STRICTNESS[kept]:
                    table["entities"][new] = mode
            known = self._known_entity_ids(hass, table)
            try:
                await self._async_commit(table, known)
            except RulesSaveError:
                # In force now: no lookup finds a rule left under an entry id of a lost registry. The
                # file keeps the old keys with their entity IDs, so the next start moves them again.
                self._use(table, known)
                _LOGGER.warning("Entity rules moved to their entity's current key could not be saved; "
                                "they apply, and the next rule change saves them")

    async def async_reset(self) -> None:
        """Write a file with no rules, which also repairs an unreadable one. Raises RulesSaveError."""
        async with self.lock:
            await self._async_commit(_empty())
            self.unreadable = None

    async def async_clear(self) -> RuleTable:
        """Remove every rule and save; the starter rules are not added back. Returns what was removed."""
        async with self.lock:
            if self.unreadable is not None:
                raise RulesUnreadableError(self.unreadable)
            prior = self._rules
            await self._async_commit(_empty())
            return prior


def rules_of(hass: HomeAssistant) -> GlobalRules | None:
    """The rules in force, or None before Phoenix's runtime exists.

    The process-wide state outlives an unload of the config entry, so a request still running
    then is judged by the same rules instead of by none.
    """
    if (rules := getattr(hass.data.get(DOMAIN), "rules", None)) is not None:
        return rules
    return getattr(hass.data.get(DURABLE_STATE_KEY), "rules", None)


async def async_load_rules(hass: HomeAssistant) -> GlobalRules:
    """Load the rules file of this process."""
    rules = GlobalRules(DurableStore(hass, RULES_STORAGE_VERSION, RULES_STORAGE_KEY, atomic_writes=True))
    await rules.async_load(hass)
    return rules
