"""What the steps of a script, automation, scene or helper reach, for the guardrails to judge.

Home Assistant runs stored steps itself, past every check a service call makes, so what they reach is
read from the configuration: when an agent saves it, and when an agent starts the stored item. Every
step form Home Assistant accepts is read, and a script, automation or scene the steps start is
followed. So is an entity that drives other entities: a template entity's actions, a generic
thermostat's switch, a light over a switch, a universal media player's children, the transmitter of an
infrared remote. What cannot be read is reported, never left out in silence.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
import json
import logging
from operator import attrgetter
from typing import Any

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.helpers.script import Script
from homeassistant.helpers.template import Template
from homeassistant.util import slugify

from . import yaml_includes
from .automation_refs import (
    AutomationConfigError, authored_steps, build_expand_target, call_name, call_references, decided_at_run_time,
    run_time_call_key,
)
from .component_guard import require_component
from .const import NON_ACTUATING_SERVICES, RULE_ALLOW, SCRIPT_ENTITY_SERVICES, WHOLE_DEVICE_SERVICES
from .esphome_constants import ESPHOME_DOMAIN
from .policy_engine import (
    esphome_entry_entities, group_member_ids, group_member_lists, resolve_esphome_user_service, whole_device_entities,
)
from .rules import rules_of

_LOGGER = logging.getLogger(__name__)

# Every script, automation and scene one start may lead to; past it the rest counts as unread.
_MAX_ITEMS = 200
# The services that take one of these as a target without running it, by the target's domain.
_DOES_NOT_RUN = {
    "script": frozenset({"script/turn_off", "script/reload", "homeassistant/turn_off", "homeassistant/update_entity"}),
    "automation": frozenset({
        "automation/turn_on", "automation/turn_off", "automation/toggle", "automation/reload",
        "homeassistant/turn_on", "homeassistant/turn_off", "homeassistant/toggle", "homeassistant/update_entity"}),
    "scene": frozenset({"scene/reload", "scene/delete", "homeassistant/turn_off", "homeassistant/update_entity"}),
}


def runs_steps(domain: str, service: str, entity_id: str) -> bool:
    """Whether this service, given this target, runs the target's stored steps."""
    item = entity_id.split(".", 1)[0]
    return item in _DOES_NOT_RUN and f"{domain}/{service}" not in _DOES_NOT_RUN[item]


# Platforms (domain.platform where another domain of it drives nothing) whose entity commands other entities as
# Home Assistant, and the attribute of the loaded entity that holds which entities, or which actions
# (HA-COUPLING POINT: the attributes are Core's own). Groups and Switch as X have members instead
# (policy_engine.group_member_ids).
_HELPER_DRIVES = {
    "template": "_action_scripts",
    "generic_thermostat": "heater_entity_id",
    "generic_hygrostat": "_switch_entity_id",
    "universal": "_children",
    "light.switch": "_switch_entity_id",
    "switch.flux": "_lights",
    "switch.wake_on_lan": "_off_script",
    "panasonic_viera": "_remote._on_action",
    "switch.klik_aan_klik_uit": "_transmitter",
}
# Core's base entities for a device operated through an infrared or radio transmitter entity, on any platform.
_TRANSMITTER_ATTRIBUTES = ("_infrared_emitter_entity_id", "_rf_transmitter_entity_id")
# The actions here are optional; None means that the entity has none to run.
_OPTIONAL_ACTIONS = frozenset({"_off_script", "_remote._on_action"})
# Unlike a lock's, a helper's own turn services actuate.
_HELPER_IDLE_SERVICES = NON_ACTUATING_SERVICES - {"homeassistant/turn_on", "homeassistant/turn_off"}


def _loaded_entity(hass: HomeAssistant, entity_id: str) -> Any:
    component = hass.data.get(DATA_INSTANCES, {}).get(entity_id.split(".", 1)[0])
    return component.get_entity(entity_id) if component is not None else None


def _drives_attribute(entity: Any) -> str | None:
    """The attribute that says what a loaded entity drives, or None for an entity that drives no other."""
    platform = getattr(entity, "platform", None)
    name = getattr(platform, "platform_name", None)
    for key in (name, f"{getattr(platform, 'domain', None)}.{name}"):
        if key in _HELPER_DRIVES:
            return _HELPER_DRIVES[key]
    return next((name for name in _TRANSMITTER_ATTRIBUTES if getattr(entity, name, None) is not None), None)


def _drives_others(hass: HomeAssistant, entity_id: str) -> bool:
    """Whether this is a helper entity whose commands are judged by what it drives.

    An Allow set on the helper itself is the administrator's word that agents may use it whatever is
    behind it. One that is not loaded commands nothing.
    """
    if _drives_attribute(_loaded_entity(hass, entity_id)) is None:
        return False
    rules = rules_of(hass)
    own = rules.effective(hass, entity_id) if rules is not None else None
    return own is None or (own.level, own.mode) != ("entities", RULE_ALLOW)


def starts_steps(hass: HomeAssistant, domain: str, service: str, entity_id: str) -> bool:
    """Whether this service, given this target, runs stored steps or a helper that drives other devices."""
    return runs_steps(domain, service, entity_id) or (
        f"{domain}/{service}" not in _HELPER_IDLE_SERVICES and _drives_others(hass, entity_id))


def _as_authored(value: Any) -> Any:
    """A validated action as it was written: templates and durations as text, which the step reader expects."""
    if isinstance(value, Template):
        return value.template
    if isinstance(value, timedelta):
        return str(value)
    if isinstance(value, Mapping):
        return {_as_authored(key): _as_authored(item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_as_authored(item) for item in value]
    return value


def _helper_steps(entity: Any, attribute: str) -> tuple[list[str], Any] | None:
    """(entities a loaded helper drives, the actions it runs), or None when it does not say."""
    try:
        drives = attrgetter(attribute)(entity)
    except AttributeError:
        return None
    if drives is None and attribute in _OPTIONAL_ACTIONS:
        return [], {}
    if isinstance(drives, str):
        return [drives], {}
    scripts = [drives] if isinstance(drives, Script) else list(drives.values()) if isinstance(drives, Mapping) else None
    if scripts is not None:
        return [], {"sequence": [_as_authored(getattr(script, "sequence", None)) for script in scripts]}
    if not isinstance(drives, (list, tuple)):
        return None
    commands: Any = {}
    if attribute == _HELPER_DRIVES["universal"]:
        commands = getattr(entity, "_cmds", None)
        if not isinstance(commands, Mapping):
            return None
    return [str(item) for item in drives], {"sequence": _as_authored(list(commands.values()))}


@dataclass
class StepReach:
    """What some steps reach, followed through the scripts, automations and scenes they start.

    ``run_time`` holds each call whose target is decided while it runs, by content. ``unread`` names
    what could not be read: a configuration kept elsewhere, a blueprint that does not load, a stored
    item with no readable steps.
    """

    entities: dict[str, None] = field(default_factory=dict)
    run_time: set[str] = field(default_factory=set)
    unread: set[str] = field(default_factory=set)


def _canonical(registry: er.EntityRegistry, token: str) -> str | None:
    """The entity ID a token names, read from an entity ID or a registry ID; None for any other text."""
    entry = registry.async_get(token)
    if entry is not None:
        return entry.entity_id
    return token if valid_entity_id(token) else None


async def _with_blueprint(hass: HomeAssistant, domain: str | None, config: Any) -> Any:
    """A configuration with its blueprint's steps in place of ``use_blueprint``; raises when it cannot be made."""
    if not isinstance(config, Mapping) or "use_blueprint" not in config:
        return config
    if domain == "automation":
        require_component(hass, "automation")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.automation import async_get_blueprints as get_blueprints
    elif domain == "script":
        require_component(hass, "script")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.script import async_get_blueprints as get_blueprints
    else:
        raise ValueError("a blueprint of a domain whose steps Phoenix does not read")
    inputs = await get_blueprints(hass).async_inputs_from_config(dict(config))
    return inputs.async_substitute()


def loaded_config(hass: HomeAssistant, entity_id: str) -> Any:
    """The configuration Home Assistant runs a script or automation from, blueprint inputs filled in, or None."""
    component = hass.data.get(DATA_INSTANCES, {}).get(entity_id.split(".", 1)[0])
    entity = component.get_entity(entity_id) if component is not None else None
    return getattr(entity, "raw_config", None)


def loaded_blueprint(hass: HomeAssistant, entity_id: str) -> str | None:
    """The blueprint a loaded script or automation was made from, or None."""
    component = hass.data.get(DATA_INSTANCES, {}).get(entity_id.split(".", 1)[0])
    entity = component.get_entity(entity_id) if component is not None else None
    return getattr(entity, "referenced_blueprint", None)


def _stored_id(hass: HomeAssistant, entity_id: str) -> str | None:
    """The ID a script or automation is stored under, which a renamed entity no longer shares."""
    domain, object_id = entity_id.split(".", 1)
    entry = er.async_get(hass).async_get(entity_id)
    if entry is not None and entry.platform == domain:
        return entry.unique_id
    state = hass.states.get(entity_id)
    stored = state.attributes.get("id") if state is not None else None
    if isinstance(stored, str):
        return stored
    return object_id if domain == "script" else None


def script_entity(hass: HomeAssistant, name: str) -> str:
    """The entity of the script whose own service is ``script.<name>``."""
    return er.async_get(hass).async_get_entity_id("script", "script", name) or f"script.{name}"


def stored_item_entity(hass: HomeAssistant, domain: str, item_id: str, name: str | None = None) -> str | None:
    """The entity of a stored script, automation or scene, or None when it has none.

    One stored without an ID has no registry entry, so ``name`` (its alias) finds it as Home Assistant names it.
    """
    platform = "homeassistant" if domain == "scene" else domain
    if item_id and (entity_id := er.async_get(hass).async_get_entity_id(domain, platform, item_id)):
        return entity_id
    named = f"{domain}.{slugify(name)}" if name else None
    return named if named and hass.states.get(named) is not None else None


class _Reader:
    """Collects one StepReach: steps are read, resolved to entities, and what they start is queued."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self.reach = StepReach()
        self._expand = build_expand_target(hass, strict=True)
        self._registry = er.async_get(hass)
        self._queue: list[str] = []
        self._seen: set[str] = set()

    def start(self, entity_id: str) -> None:
        """Queue a script, automation or scene whose stored steps run, or a helper that drives others."""
        if entity_id not in self._seen:
            self._seen.add(entity_id)
            self._queue.append(entity_id)

    def _expanded(self, targets: Iterable[tuple[str, str]], where: str) -> list[str]:
        found: list[str] = []
        for kind, ref in sorted(targets):
            try:
                found.extend(item.strip().lower() for item in self._expand(kind, ref))
            except Exception:  # noqa: BLE001 - an unreadable registry leaves the steps unread, never unjudged
                _LOGGER.debug("A %s target could not be expanded to its entities", kind, exc_info=True)
                self.reach.unread.add(where)
        return found

    def _read_call(self, call: dict[str, Any], feeds: list[Any], where: str) -> None:
        if decided_at_run_time(call):
            self.reach.run_time.add(run_time_call_key(call, feeds))
        named, targets, values = call_references(call)
        entities = [found for token in sorted(named) if (found := _canonical(self._registry, token))]
        entities += self._expanded(targets, where)
        # Text in another field counts only as an entity that exists, so an ordinary word stays one.
        entities += [found for token in sorted(values - named) if (found := _canonical(self._registry, token))
                     and (self._registry.async_get(found) is not None or self.hass.states.get(found) is not None)]
        domain, _, service = call_name(call).partition(".")
        if domain == "script" and service and service not in SCRIPT_ENTITY_SERVICES and service != "reload":
            entities.append(script_entity(self.hass, service))
        elif domain == ESPHOME_DOMAIN and (entry := resolve_esphome_user_service(self.hass, service)) is not None:
            entities += esphome_entry_entities(self.hass, entry)
        elif f"{domain}/{service}" in WHOLE_DEVICE_SERVICES:
            entities = whole_device_entities(entities, self.hass)
        for entity_id in entities:
            self.reach.entities[entity_id] = None
            for item in (entity_id, *sorted(group_member_ids(entity_id, self.hass) or ())):
                if starts_steps(self.hass, domain, service, item):
                    self.start(item)

    async def read(self, domain: str | None, config: Any, where: str) -> None:
        """Read one configuration; one that cannot be read whole marks ``where`` unread."""
        try:
            steps = authored_steps(await _with_blueprint(self.hass, domain, config))
        except AutomationConfigError:
            self.reach.unread.add(where)
            return
        except Exception:  # noqa: BLE001 - a blueprint that does not load leaves its steps unread
            _LOGGER.debug("A blueprint could not be filled in, so its steps are not read", exc_info=True)
            self.reach.unread.add(where)
            return
        if steps.unread:
            self.reach.unread.add(where)
        for call in steps.calls:
            self._read_call(call, steps.feeds, where)
        for action in steps.device_actions:
            named = action.get("entity_id")
            entity_id = _canonical(self._registry, named.strip().lower()) if isinstance(named, str) else None
            # A device action that names no entity, or one that is gone, can act on the whole device.
            acted = [entity_id] if entity_id else self._expanded({("device_id", action["device_id"])}, where)
            self.reach.entities.update(dict.fromkeys(acted))
        for scene in steps.scenes:
            self.reach.entities[scene] = None
            self.start(scene)

    async def _read_helper(self, entity_id: str) -> None:
        entity = _loaded_entity(self.hass, entity_id)
        attribute = _drives_attribute(entity)
        if attribute is None:
            return
        if (read := _helper_steps(entity, attribute)) is None:
            self.reach.unread.add(entity_id)
            return
        driven, steps = read
        for token in driven:
            if (found := _canonical(self._registry, token.lower())) is None:
                self.reach.unread.add(entity_id)
                continue
            self.reach.entities[found] = None
            # What it drives can be a group, or another helper, of its own.
            for item in (found, *sorted(group_member_ids(found, self.hass) or ())):
                if _drives_others(self.hass, item):
                    self.start(item)
        await self.read(None, steps, entity_id)

    async def _read_item(self, entity_id: str) -> None:
        domain = entity_id.split(".", 1)[0]
        if domain not in _DOES_NOT_RUN:
            await self._read_helper(entity_id)
            return
        state = self.hass.states.get(entity_id)
        if domain == "scene":
            # Only a scene Home Assistant stores lists its members; a hub's own scene is the hub's entity.
            for members in group_member_lists(self.hass, entity_id) if state is not None else ():
                if not isinstance(members, (list, tuple, set, frozenset)):
                    self.reach.unread.add(entity_id)
                    continue
                self.reach.entities.update(dict.fromkeys(str(member).lower() for member in members))
            return
        config = loaded_config(self.hass, entity_id)
        if config is None and (stored := _stored_id(self.hass, entity_id)) is not None:
            config = await self.hass.async_add_executor_job(
                yaml_includes.read_entry, self.hass.config.config_dir, domain, stored)
        if config is not None:
            await self.read(domain, config, entity_id)
        elif state is not None:
            self.reach.unread.add(entity_id)

    async def follow(self) -> StepReach:
        """Read everything queued, and what that starts in turn."""
        while self._queue:
            entity_id = self._queue.pop()
            if len(self._seen) > _MAX_ITEMS:
                self.reach.unread.add(entity_id)
                return self.reach
            await self._read_item(entity_id)
        return self.reach


async def async_config_reach(hass: HomeAssistant, items: Iterable[tuple[str | None, Any]]) -> StepReach:
    """What configurations reach; each item is (automation, script or None for any other, its configuration)."""
    reader = _Reader(hass)
    for domain, config in items:
        # Named by its content, so a save that leaves an unreadable part as it is adds nothing.
        await reader.read(domain, config, json.dumps(config, sort_keys=True, default=str))
    return await reader.follow()


async def async_items_reach(hass: HomeAssistant, entity_ids: Iterable[str]) -> StepReach:
    """What the stored steps of some scripts, automations, scenes and helpers reach, as Home Assistant runs them now."""
    reader = _Reader(hass)
    for entity_id in entity_ids:
        reader.start(entity_id)
    return await reader.follow()
