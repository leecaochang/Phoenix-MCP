"""The edition this build is, and the core tables it extends.

Phoenix ships as the Marketplace edition and as Phoenix MCP Pro, which is this source plus an
overlay that replaces ``edition_active.py``. Core code reads the active edition only through this
module. Nothing outside the package can register, and an edition can only add: its tools and
capabilities may not reuse a core name.
"""

from __future__ import annotations

import re

from collections.abc import Awaitable, Callable
from types import MappingProxyType

from .const import (
    CAP_CONFIRM, CAPABILITY_NAMES, CAPABILITY_TIERS, CONFIRM_AVAILABLE_CAPS, CONFIRM_ONLY_CAPS, PERSONA_CUSTOM,
    PERSONA_HOME_COMPANION, PERSONA_NAMES, VERSIONED_RESOURCE_TYPES,
)
from .edition_active import EDITION_SPEC
from .esphome_constants import builder_command_never_allowed
from .edition_types import EDITION_NAMES, EditionSpec, HealthRepair, RecoveryAdapter

# Home Assistant command families that run with its full authority or manage who may sign in. The
# WebSocket dispatcher runs a handler as an administrator, so no edition may ask for one of these.
_WS_NEVER_ALLOWED = frozenset({
    "auth", "config", "config_entries", "person", "hassio", "supervisor", "cloud", "onboarding",
    "call_service", "execute_script", "render_template", "subscribe_events", "subscribe_trigger",
})


def ws_command_never_allowed(command: str) -> bool:
    """Whether a Home Assistant command name belongs to a family no edition may add to the dispatcher."""
    return command.split("/", 1)[0] in _WS_NEVER_ALLOWED


# Tiers where Confirm is meaningful; an edition capability always offers it.
_EDITION_TIERS = frozenset({"config_write", "system", "irreversible"})


def _validated(spec: EditionSpec) -> EditionSpec:
    """Return the spec, refusing an unknown name, a reused or malformed capability, or a tool without hints."""
    if spec.name not in EDITION_NAMES:
        raise ValueError(f"unknown edition {spec.name!r}")
    seen: set[str] = set()
    for capability in spec.capabilities:
        if not capability.name.startswith("cap_") or capability.name in CAPABILITY_NAMES or capability.name in seen:
            raise ValueError(f"edition capability {capability.name!r} is malformed or reused")
        if capability.tier not in _EDITION_TIERS:
            raise ValueError(f"edition capability {capability.name!r} has tier {capability.tier!r}")
        seen.add(capability.name)
    names = [definition["name"] for definition in spec.tool_defs]
    if any(name.startswith(("Hass", "llm__")) for name in names):
        raise ValueError("edition tools may not use a reserved prefix")
    if len(set(names)) != len(names) or set(names) != set(spec.tool_annotations):
        raise ValueError("edition tool definitions and annotations disagree")
    if spec.versioned_resource_types & VERSIONED_RESOURCE_TYPES:
        raise ValueError("edition resource types reuse core ones")
    if any(builder_command_never_allowed(command) for command in spec.builder_commands):
        raise ValueError("an edition may not enable a Device Builder command the core forbids")
    if any(not re.fullmatch(r"[a-z_]+(/[a-z_]+)+", command) for command in spec.ws_commands):
        raise ValueError("edition WebSocket commands must be plain Home Assistant command names")
    if any(ws_command_never_allowed(command) for command in spec.ws_commands):
        raise ValueError("an edition may not enable a Home Assistant command family the core forbids")
    if not set(spec.recovery_caps) <= seen:
        raise ValueError("edition recovery capabilities must be the edition's own")
    actions = spec.health_repair_actions
    if len(set(actions)) != len(actions) or not all(re.fullmatch(r"[a-z][a-z_]{1,40}", action) for action in actions):
        raise ValueError("edition Health repair actions must be unique snake_case names")
    if actions and not spec.health_repair_text:
        raise ValueError("edition Health repair actions need their sentence for the tool description")
    if any(not set(caps) <= seen for caps in spec.tool_call_caps.values()):
        raise ValueError("an edition's tool reference entries may name only its own capabilities")
    if not set(spec.health_caps) <= seen or any(mode != CAP_CONFIRM for mode in spec.health_caps.values()):
        raise ValueError("a Health grant may hold only the edition's own capabilities, at Confirm")
    if (not set(spec.persona_caps) <= PERSONA_NAMES - {PERSONA_CUSTOM, PERSONA_HOME_COMPANION}
            or any(not set(caps) <= seen or any(mode != CAP_CONFIRM for mode in caps.values())
                   for caps in spec.persona_caps.values())):
        raise ValueError("a persona may hold only the edition's own capabilities, at Confirm, and never Home Companion")
    if spec.debug_wide_read_cap is not None and spec.debug_wide_read_cap not in seen:
        raise ValueError("the capability that reads every integration's debug records must be the edition's own")
    return spec


EDITION: EditionSpec = _validated(EDITION_SPEC)
EDITION_NAME: str = EDITION.name

EDITION_CAPABILITY_NAMES: tuple[str, ...] = tuple(c.name for c in EDITION.capabilities)
# Every capability this build knows: core first, in CAPABILITY_NAMES order, then the edition's.
ALL_CAPABILITY_NAMES: tuple[str, ...] = (*CAPABILITY_NAMES, *EDITION_CAPABILITY_NAMES)
ALL_CAPABILITY_TIERS = MappingProxyType(
    {**CAPABILITY_TIERS, **{c.name: c.tier for c in EDITION.capabilities}})
ALL_CONFIRM_AVAILABLE_CAPS: frozenset[str] = CONFIRM_AVAILABLE_CAPS | frozenset(EDITION_CAPABILITY_NAMES)
ALL_CONFIRM_ONLY_CAPS: frozenset[str] = CONFIRM_ONLY_CAPS | frozenset(
    c.name for c in EDITION.capabilities if c.confirm_only)
ALL_VERSIONED_RESOURCE_TYPES: frozenset[str] = VERSIONED_RESOURCE_TYPES | EDITION.versioned_resource_types

# Filled by the edition's registration module, which imports the core and so cannot be read at import.
# A recovery snapshot type maps to its adapter; a version resource type to its restorer, called as
# (resource_id, target, access_key, hass, data) under the admin restore context.
RECOVERY_ADAPTERS: dict[str, RecoveryAdapter] = {}
VERSION_RESTORERS: dict[str, Callable[..., Awaitable[tuple]]] = {}

# Recovery snapshot types the core refuses to write back; an edition may claim them, nothing else.
_CLAIMABLE_SNAPSHOT_TYPES = frozenset({"authored_file", "yaml_file", "esphome_yaml_file"})


def register_recovery_adapter(snapshot_type: str, adapter: RecoveryAdapter) -> None:
    """Claim one recovery snapshot type the core leaves to an edition; each is claimed once."""
    if snapshot_type not in _CLAIMABLE_SNAPSHOT_TYPES or snapshot_type in RECOVERY_ADAPTERS:
        raise ValueError(f"recovery snapshot type {snapshot_type!r} cannot be claimed")
    if not adapter.caps or not set(adapter.caps) <= set(EDITION.recovery_caps):
        raise ValueError("a recovery adapter needs capabilities, all declared in recovery_caps")
    RECOVERY_ADAPTERS[snapshot_type] = adapter


# Each Health repair action the edition declares maps to its handlers. A finding fixer runs once per
# scan, before findings are sealed, as fixer(hass, data, findings): it may give a finding the edition
# can repair a fix naming one of those actions, in place of its manual step.
HEALTH_REPAIRS: dict[str, HealthRepair] = {}
HEALTH_FINDING_FIXERS: list[Callable[..., Awaitable[None]]] = []


def register_health_repair(action: str, repair: HealthRepair) -> None:
    """Bind one declared Health repair action to its handlers; each once."""
    if action not in EDITION.health_repair_actions or action in HEALTH_REPAIRS:
        raise ValueError(f"Health repair action {action!r} is not declared or is bound twice")
    HEALTH_REPAIRS[action] = repair


def register_health_finding_fixer(fixer: Callable[..., Awaitable[None]]) -> None:
    """Add a scan hook that offers the edition's repairs on the findings it can fix."""
    if not EDITION.health_repair_actions:
        raise ValueError("a Health finding fixer needs declared repair actions")
    HEALTH_FINDING_FIXERS.append(fixer)


def check_health_repairs_bound() -> None:
    """After registration: every declared Health repair action has handlers."""
    if missing := set(EDITION.health_repair_actions) - set(HEALTH_REPAIRS):
        raise ValueError(f"Health repair actions without handlers: {sorted(missing)}")


def register_version_restorer(resource_type: str, restorer: Callable[..., Awaitable[tuple]]) -> None:
    """Restore one resource type the edition versions; each is registered once."""
    if resource_type not in EDITION.versioned_resource_types or resource_type in VERSION_RESTORERS:
        raise ValueError(f"version resource type {resource_type!r} cannot be restored by this edition")
    VERSION_RESTORERS[resource_type] = restorer
