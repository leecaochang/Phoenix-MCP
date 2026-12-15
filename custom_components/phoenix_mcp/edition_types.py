"""The shapes an edition declares: its name, tools, capabilities and registration hook.

Standard library only, so the active edition and every core table can import it without
pulling the integration in behind it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

EDITION_MARKETPLACE = "marketplace"
EDITION_PRO = "pro"
EDITION_NAMES = frozenset({EDITION_MARKETPLACE, EDITION_PRO})

# Names that exist only in Phoenix MCP Pro. Its text lives in the core for both builds (the Guide,
# the catalogs), so the Marketplace build must know which names it is allowed to lack.
# frontend_src/edition/pro_names.ts mirrors these.
PRO_CAPABILITIES: tuple[str, ...] = (
    "cap_file_write", "cap_yaml_write", "cap_esphome_write", "cap_core_config", "cap_debug_read",
)
PRO_TOOLS: frozenset[str] = frozenset({
    "write_file", "set_yaml_config", "patch_yaml_config",
    "set_esphome_yaml", "delete_esphome_yaml", "rename_esphome_device", "set_esphome_secret",
    "add_esphome_component", "set_esphome_automation", "delete_esphome_automation", "create_esphome_device",
    "restore_esphome_version", "set_core_config", "reinstall_integration",
})
# Approval and history summary templates only Pro's tools use (catalog_templates.py).
PRO_SUMMARY_KEYS: frozenset[str] = frozenset({
    "file.create", "file.write", "restore.file", "restore.file.delete",
    "yaml.set", "yaml.set.removing", "yaml.set.removing_entry", "yaml.set.removing_entries",
    "yaml.patch.set", "yaml.patch.append", "yaml.patch.remove", "restore.yaml_file",
    "esphome_yaml.set", "esphome_yaml.set.device", "esphome_yaml.archive", "esphome_yaml.archive.device",
    "esphome.rename", "esphome.rename.services", "esphome_secret.add", "esphome_secret.replace",
    "esphome_component.add", "esphome_component.add.device", "esphome_automation.set", "esphome_automation.set.device",
    "esphome_automation.delete", "esphome_automation.delete.device", "esphome_device.create",
    "esphome_version.restore", "esphome_version.restore.device", "core_config.set",
    "health_repair.recorder_exclude", "health_repair.recorder_keep_days", "health_repair.group_prune", "health_repair.trusted_networks_remove",
    "health_repair.secret_move", "health_repair.remote_code_remove", "health_repair.resource_remove",
    "health_repair.core_country", "health_repair.core_currency", "health_repair.core_unit_system",
    "integration.reinstall", "health_repair.reinstall_integration",
    "health_repair.customize_prune", "health_repair.notify_group_prune",
    "health_repair.alert_prune", "health_repair.helper_source_prune",
    "health_repair.alert_entity_replace", "health_repair.helper_source_replace",
    "health_repair.helper_source_replace_restart", "health_repair.integration_remove", "health_repair.template_reference_replace",
})


# What the authoring tools' descriptions say of an automation, script or scene outside Home Assistant's
# editor files. An edition that changes some of those replaces it with its own words (hand_written_text).
HAND_WRITTEN_REFUSED = "one defined in hand-written YAML, an included file or a package is refused"


@dataclass(frozen=True)
class EditionCapability:
    """A capability an edition adds.

    Deny in every persona and for Health grants unless persona_caps or health_caps names it, at Confirm; never granted by pass-through, never a household
    capability. Confirm is always offered; ``confirm_only`` also withholds Allow.
    """

    name: str
    tier: str
    confirm_only: bool = False


@dataclass(frozen=True)
class HealthRepair:
    """One action an edition adds to the Health-only repair tool, fix_security_finding.

    ``current(target, hass, data)`` answers (subject, None) while the finding still holds, or
    (None, why not); ``diff(subject)`` is what Review shows; ``execute(subject, target, access_key,
    hass, data)`` makes the change after an administrator approves and returns what was done, a
    JSON-ready dict handed back to the agent, or raises HealthRepairFailed. The core rechecks
    ``current`` before ``execute``.
    """

    current: Callable[..., Awaitable[tuple[Any, str | None]]]
    diff: Callable[[Any], dict]
    execute: Callable[..., Awaitable[dict]]
    # What Review shows of the subject (a file's text, say): the core binds its hash into the
    # approval and refuses the approved run when ``current`` finds something else there.
    reviewed: Callable[[Any], Any] | None = None


class HealthRepairFailed(Exception):
    """Raised by a Health repair's ``execute`` when the change did not land as approved.

    ``result`` is the tool result tuple (result, outcome, resource) the agent receives instead,
    such as a refusal before anything was written or an outcome the repair could not confirm.
    """

    def __init__(self, result: tuple[dict, str, str]) -> None:
        super().__init__(result[1])
        self.result = result


@dataclass(frozen=True)
class RecoveryAdapter:
    """How an edition restores and observes one kind of configuration recovery record.

    ``request(args, record, side, access_key, hass, data, request_id, client_ip)`` answers
    restore_configuration, ``execute(args, record, side, selected, access_key, hass, data)`` runs
    the approved restore, and ``observe(hass, record, snapshot)`` reads the live state without
    effects. ``caps`` are the capabilities any of which lets a key ask for the restore.
    """

    caps: tuple[str, ...]
    request: Callable[..., Awaitable[tuple]]
    execute: Callable[..., Awaitable[tuple]]
    observe: Callable[..., Awaitable[dict]]


@dataclass(frozen=True)
class EditionSpec:
    """What an edition adds to the core catalog. The default adds nothing.

    Everything here is data the core tables read at import. ``registration_module`` names the
    package module tool_registration imports once the core is loaded, before executor tracking is
    frozen; it binds handlers and executors and registers restore adapters through edition.py.
    ``async_setup(hass, entry)`` runs once the runtime is built and registers its own cleanup with
    ``entry.async_on_unload``. ``file_writers`` names each (module, function) that writes a file,
    with why, for the write-scope guard.
    """

    name: str = EDITION_MARKETPLACE
    tool_defs: tuple[dict[str, Any], ...] = ()
    tool_annotations: Mapping[str, Mapping[str, bool]] = field(
        default_factory=lambda: MappingProxyType({}))
    capabilities: tuple[EditionCapability, ...] = ()
    registration_module: str | None = None
    async_setup: Callable[[Any, Any], Awaitable[None]] | None = None
    versioned_resource_types: frozenset[str] = frozenset()
    # Device Builder commands the edition sends besides the core's; never one the core forbids.
    builder_commands: frozenset[str] = frozenset()
    # Home Assistant WebSocket commands the edition sends through ws_dispatch besides the core's.
    ws_commands: frozenset[str] = frozenset()
    # Capabilities that let a key restore the edition's recovery records with restore_configuration.
    recovery_caps: tuple[str, ...] = ()
    file_writers: Mapping[tuple[str, str], str] = field(default_factory=lambda: MappingProxyType({}))
    # For the approved-executor sweep: arguments that queue one approval for each edition executor.
    approval_seeds: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: MappingProxyType({}))
    # ... or why an executor cannot be seeded there, as the sweep's GATE_EXEMPT records it.
    approval_sweep_exempt: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # The Tool Reference's example call for each of the edition's tools.
    tool_examples: Mapping[str, Mapping[str, Any]] = field(default_factory=lambda: MappingProxyType({}))
    # For the guardrail guards: each mutating tool with no entity for the guardrails to judge, and each
    # service call site that actuates no entity, with why ("pro/files.py::_execute_write_file").
    rule_exempt_tools: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    rule_exempt_actuators: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # What yaml_includes asks before refusing an automation, script or scene outside Home Assistant's
    # editor files; None writes only those files. Its methods (named where yaml_includes calls them)
    # admit or refuse a located entry, choose where a new one goes, and rewrite, remove or create a
    # hand-written file, inside the write's own executor job. Import-light, like the rest of the spec.
    authoring: Any = None
    # With that hook, what the authoring tools' descriptions say in place of HAND_WRITTEN_REFUSED.
    hand_written_text: str = ""
    # Actions the edition adds to the Health-only repair tool (fix_security_finding), each fixing one
    # open finding after an administrator approves, and the sentence the tool's description gains for
    # them. Their handlers, and the scan hook that offers them on findings, are registered.
    health_repair_actions: tuple[str, ...] = ()
    health_repair_text: str = ""
    # Edition capabilities a Health grant holds, each at Confirm, for fixes that need one (a
    # hand-written automation file needs cap_yaml_write, say). The grant's tool allowlist and
    # finding bindings still decide what it may call; every other edition capability stays Deny.
    health_caps: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    # Edition capabilities a persona grants, by persona name, each at Confirm. A key on that persona
    # takes them when the persona is chosen and, on an upgrade, when the store loads it; every other
    # edition capability stays Deny in every persona. Home Companion and Custom take none.
    persona_caps: Mapping[str, Mapping[str, str]] = field(default_factory=lambda: MappingProxyType({}))
    # For the Guide's tool reference (tool_reference_data.TOOL_CALL_CAPS): the edition's own
    # capabilities a tool checks for some calls, such as one that widens what a read returns.
    tool_call_caps: Mapping[str, tuple[str, ...]] = field(default_factory=lambda: MappingProxyType({}))
    # The edition's own capability whose Allow reads the INFO and DEBUG records Phoenix keeps from every
    # integration while an administrator has turned that capture on (Settings, debug_capture_all). None
    # means the capture never covers more than the integrations a key raised, and the setting does not exist.
    debug_wide_read_cap: str | None = None
