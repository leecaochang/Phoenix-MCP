"""Global rules: Allow, Confirm, Read-only or Hide on a domain, integration, area, device or entity.

Rules apply to every access key. An entity's rule is the one at the most specific level that has
one; no rule anywhere reads as Allow. The file is the one owner of what rules exist.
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
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.storage import Store

from .const import (
    RULE_ALLOW, RULE_LEVEL_UNREADABLE, RULE_LEVELS, RULE_MODES, RULE_READ_ONLY, RULE_STARTER,
    RULES_STORAGE_KEY, RULES_STORAGE_VERSION,
)
from .device_semantics import device_authority_chain, device_effective_area_id
from .durable_storage import DurableStorageError, DurableStore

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
_UNREADABLE = EffectiveRule(RULE_READ_ONLY, RULE_LEVEL_UNREADABLE)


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
            if not isinstance(key, str) or not key or mode not in RULE_MODES:
                return None
            table[level][key] = mode
    return table


def _corrupt_copies(path: str) -> list[str]:
    """Copies Home Assistant set aside when a store could not be parsed. Touches the disk."""
    return glob.glob(f"{glob.escape(path)}.corrupt.*")


class GlobalRules:
    """The rules in force, loaded once per process and rewritten whole on each change.

    An unreadable file makes every entity Read-only and refuses changes until it is restored
    or deleted, since starting from no rules would lift every restriction the owner set.
    """

    def __init__(self, store: Store[dict] | None = None) -> None:
        self._store = store
        self._rules: RuleTable = _empty()
        self.lock = asyncio.Lock()
        self.unreadable: str | None = None

    async def async_load(self, hass: HomeAssistant) -> None:
        """Read the file; a missing file starts the starter rules and writes them."""
        if self._store is None:
            return
        raw = await self._store.async_load()
        path = self._store.path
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
                    self._rules = _starter()
                    _LOGGER.warning("The starter rules could not be saved; they apply until the next change saves them")
                return
        else:
            table = _parse(raw)
            if table is not None:
                self._rules = table
                return
            self.unreadable = (f"The rules file at {path} has an invalid shape. Restore it from a backup, "
                               "or delete it to start again with the starter rules, then reload Phoenix MCP.")
        _LOGGER.error("%s Until then every entity is Read-only for agents.", self.unreadable)

    async def _async_commit(self, table: RuleTable) -> None:
        """Write ``table`` and make it current only once the write succeeded."""
        if self._store is not None:
            try:
                await self._store.async_save({"rules": table})
            except DurableStorageError as err:
                raise RulesSaveError("The rules could not be saved.") from err
        self._rules = table

    # -- reading --------------------------------------------------------------

    def has_rules(self, mode: str | None = None) -> bool:
        """Whether any rule is set, or any rule with ``mode``; an unreadable file counts."""
        if self.unreadable is not None:
            return True
        return any(mode is None or value == mode for rules in self._rules.values() for value in rules.values())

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
            entities[entry.entity_id if entry is not None else key] = mode
        table["entities"] = entities
        return table

    def effective(self, hass: HomeAssistant, entity_id: str) -> EffectiveRule:
        """The rule for one entity: the first level with a rule, from entity to domain. Event loop only."""
        if self.unreadable is not None:
            return _UNREADABLE
        entity_id = entity_id.lower()
        entry = er.async_get(hass).async_get(entity_id)
        if entry is not None:
            entity_id = entry.entity_id
        rules = self._rules
        if (mode := rules["entities"].get(entry.id if entry is not None else entity_id)) is not None:
            return EffectiveRule(mode, "entities", entity_id)
        device_id = entry.device_id if entry is not None else None
        for device in device_authority_chain(hass, device_id) or ():
            if (mode := rules["devices"].get(device)) is not None:
                return EffectiveRule(mode, "devices", device)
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
            if mode is None:
                table[level].pop(stored, None)
            else:
                table[level][stored] = mode
            if prior != mode:
                await self._async_commit(table)
            return prior

    async def async_clear(self) -> RuleTable:
        """Remove every rule and save; the starter rules are not added back. Returns what was removed."""
        async with self.lock:
            if self.unreadable is not None:
                raise RulesUnreadableError(self.unreadable)
            prior = self._rules
            await self._async_commit(_empty())
            return prior


async def async_load_rules(hass: HomeAssistant) -> GlobalRules:
    """Load the rules file of this process."""
    rules = GlobalRules(DurableStore(hass, RULES_STORAGE_VERSION, RULES_STORAGE_KEY, atomic_writes=True))
    await rules.async_load(hass)
    return rules
