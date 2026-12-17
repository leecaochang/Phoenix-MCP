"""The edition seam: what an edition may add, what the panel agrees on, and what a downgrade keeps."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from custom_components.phoenix_mcp import edition
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord
from custom_components.phoenix_mcp.admin.settings import PhoenixAdminInfoView
from custom_components.phoenix_mcp.capability import effective_cap, effective_caps
from custom_components.phoenix_mcp.const import CAP_ALLOW, CAP_DENY, GITHUB_URL, PRO_GITHUB_URL
from custom_components.phoenix_mcp.edition_types import (
    EDITION_MARKETPLACE, EDITION_PRO, HAND_WRITTEN_REFUSED, EditionCapability, EditionSpec,
)
from tests.runtime_fixtures import make_admin_data, make_admin_request, prepare_admin_hass

ROOT = Path(__file__).resolve().parents[1]
PANEL_EDITION = ROOT / "frontend_src" / "edition" / "active.ts"


def _tool(name: str, **extra) -> dict:
    return {"name": name, "description": "x", "cap": "cap_x", "inputSchema": {"type": "object", "properties": {}}, **extra}


_HINTS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


@pytest.mark.parametrize("spec", [
    EditionSpec(name="enterprise"),
    EditionSpec(capabilities=(EditionCapability("cap_yaml_edit", "system"),)),
    EditionSpec(capabilities=(EditionCapability("yaml_write", "system"),)),
    EditionSpec(capabilities=(EditionCapability("cap_x", "read"),)),
    EditionSpec(capabilities=(EditionCapability("cap_x", "system"), EditionCapability("cap_x", "system"))),
    EditionSpec(tool_defs=(_tool("HassExtra"),), tool_annotations={"HassExtra": _HINTS}),
    EditionSpec(tool_defs=(_tool("extra"),)),
    EditionSpec(tool_annotations={"extra": _HINTS}),
])
def test_an_edition_can_only_add_well_formed_entries(spec):
    """A reused core name, a read-tier capability or a tool without hints is refused at import."""
    with pytest.raises(ValueError):
        edition._validated(spec)


_CAP_X = (EditionCapability("cap_x", "system"),)


def _one_tool(name: str = "extra", tool: dict | None = None, **extra) -> EditionSpec:
    """A well-formed edition with one tool, changed by ``extra``."""
    return EditionSpec(**{
        "name": EDITION_PRO, "capabilities": _CAP_X, "tool_defs": (tool or _tool(name),), "tool_annotations": {name: _HINTS},
        "registration_module": "pro.registration", **extra})


@pytest.mark.parametrize("spec", [
    _one_tool("fix_security_finding"), _one_tool("get_health_finding"), _one_tool("home_request"),
    _one_tool(capabilities=(EditionCapability("cap_security_repair", "system"),), tool=_tool("extra", cap="cap_security_repair")),
    _one_tool(capabilities=(EditionCapability("cap_X y", "system"),), tool=_tool("extra", cap="cap_X y")),
], ids=["health_fix", "health_read", "home_request", "health_capability", "malformed_capability"])
def test_an_edition_cannot_take_a_name_the_core_keeps_outside_its_catalog(spec):
    with pytest.raises(ValueError):
        edition._validated(spec)


@pytest.mark.parametrize("caps,accepted", [
    ({"cap": "cap_x"}, True), ({"cap": "cap_restart"}, True), ({"cap": None, "caps": ["cap_x", "cap_yaml_edit"]}, True),
    ({"cap": None}, False), ({"cap": "cap_other"}, False), ({"cap": None, "caps": ["cap_x", "cap_other"]}, False),
])
def test_an_edition_tool_declares_capabilities_this_build_knows(caps, accepted):
    """The core gates a tool by what it declares, so one that declares nothing would never be refused."""
    spec = _one_tool(tool=_tool("extra", **caps))
    if accepted:
        assert edition._validated(spec) is spec
    else:
        with pytest.raises(ValueError):
            edition._validated(spec)


@pytest.mark.parametrize("extra,accepted", [
    ({"rule_exempt_tools": {"extra": "writes a file only"}}, True),
    ({"rule_exempt_tools": {"call_service": "writes a file only"}}, False),
    ({"rule_exempt_tools": {"extra": ""}}, False),
    ({"approval_sweep_exempt": {"extra": "needs a builder"}}, True),
    ({"approval_sweep_exempt": {"restart_ha": "needs a builder"}}, False),
    ({"rule_exempt_actuators": {"pro/files.py::_write": "reloads the themes"}}, True),
    ({"rule_exempt_actuators": {"tools/service.py::_call": "reloads the themes"}}, False),
    ({"file_writers": {("pro.files", "_write"): "writes one file"}}, True),
    ({"file_writers": {("tools.service", "_write"): "writes one file"}}, False),
    ({"file_writers": {("pro.files", "_write"): ""}}, False),
])
def test_an_edition_exempts_only_its_own_code_and_says_why(extra, accepted):
    """An exemption for a core tool would switch off the core's own guard tests for it."""
    spec = _one_tool(**extra)
    if accepted:
        assert edition._validated(spec) is spec
    else:
        with pytest.raises(ValueError):
            edition._validated(spec)


@pytest.mark.parametrize("authoring,text,accepted", [
    (None, "", True), (object(), "a key with Write YAML can change those", True),
    (object(), "", False), (None, "a key with Write YAML can change those", False),
])
def test_an_authoring_hook_and_what_the_descriptions_say_of_it_go_together(authoring, text, accepted):
    spec = _one_tool(authoring=authoring, hand_written_text=text)
    if accepted:
        assert edition._validated(spec) is spec
    else:
        with pytest.raises(ValueError):
            edition._validated(spec)


def test_the_authoring_descriptions_say_what_this_edition_does_with_hand_written_yaml():
    """An agent that reads that a change is refused never asks for it, so the sentence follows the edition's hook."""
    from custom_components.phoenix_mcp.tool_catalog import _TOOL_DEFS_BY_NAME

    for operation in ("edit", "delete"):
        for kind in ("automation", "script", "scene"):
            description = _TOOL_DEFS_BY_NAME[f"{operation}_{kind}"]["description"]
            assert (HAND_WRITTEN_REFUSED in description) is (edition.EDITION.authoring is None)
            assert (edition.EDITION.hand_written_text or HAND_WRITTEN_REFUSED) in description


def test_every_edition_tool_has_a_handler():
    from custom_components.phoenix_mcp.tool_catalog import _TOOL_HANDLERS

    assert {definition["name"] for definition in edition.EDITION.tool_defs} <= set(_TOOL_HANDLERS)


def test_every_command_family_the_core_curates_is_closed_to_an_edition():
    """What the core leaves out of such a family (blueprint/import, backup/restore) an edition cannot add."""
    from custom_components.phoenix_mcp.const import STORAGE_HELPER_TYPES
    from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS

    core = ALLOWED_WS_COMMANDS - edition.EDITION.ws_commands
    families = {command.split("/", 1)[0] for command in core} - set(STORAGE_HELPER_TYPES)
    assert len(families) > 10
    assert [family for family in sorted(families) if not edition.ws_command_never_allowed(f"{family}/anything")] == []


@pytest.mark.parametrize("command", [
    "Marketplace/Install", "marketplace", "marketplace/", "a b/c", "x/y; z", "../esc",
    "auth/delete", "config/auth/create", "config_entries/flow/init", "hassio/api", "call_service", "person/create",
    "blueprint/import", "backup/restore", "http/configure", "http/promote", "matter/open_commissioning_window",
])
def test_an_edition_websocket_command_must_be_a_plain_command_name_outside_the_forbidden_families(command):
    """The dispatcher runs a handler as an administrator, so the names an edition adds are checked."""
    with pytest.raises(ValueError):
        edition._validated(EditionSpec(name=EDITION_PRO, ws_commands=frozenset({command})))


def test_an_edition_may_add_a_plain_websocket_command():
    spec = EditionSpec(name=EDITION_PRO, ws_commands=frozenset({"marketplace/repositories/list"}))
    assert edition._validated(spec) is spec


def test_a_well_formed_edition_is_accepted():
    spec = EditionSpec(
        name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system", confirm_only=True),),
        tool_defs=(_tool("extra"),), tool_annotations={"extra": _HINTS},
    )
    assert edition._validated(spec) is spec


def test_the_panel_names_the_same_edition_and_capabilities():
    """The two active files are replaced together; a build that replaced one would disagree here."""
    source = PANEL_EDITION.read_text(encoding="utf-8")
    name = re.search(r'export const EDITION: EditionName = "(\w+)";', source)
    assert name is not None and name[1] == edition.EDITION_NAME
    panel_caps = re.findall(r'key:\s*"(cap_\w+)",\s*tier:\s*"(\w+)"(?:,\s*confirmOnly:\s*(true|false))?', source)
    assert {key: (tier, flag == "true") for key, tier, flag in panel_caps} == {
        c.name: (c.tier, c.confirm_only) for c in edition.EDITION.capabilities
    }


def test_the_panel_offers_restore_for_the_version_types_the_backend_restores():
    """Changes offers Restore on a configuration file version only when a restorer is registered for its type."""
    source = PANEL_EDITION.read_text(encoding="utf-8")
    listed = re.search(r"export const EDITION_RESTORABLE_TYPES: readonly string\[\] = \[(.*?)\];", source, re.S)
    assert listed is not None
    panel = set(re.findall(r'"(\w+)"', listed[1]))
    assert panel == set(edition.VERSION_RESTORERS) == set(edition.EDITION.versioned_resource_types)
    changes = (ROOT / "frontend_src" / "shell" / "changes.tsx").read_text(encoding="utf-8")
    history_only = re.search(r"const HISTORY_ONLY_TYPES = new Set\(\[(.*?)\]", changes)
    assert history_only is not None
    assert panel <= set(re.findall(r'"(\w+)"', history_only[1]))


def test_the_panel_offers_the_wide_debug_capture_exactly_when_the_edition_does():
    source = PANEL_EDITION.read_text(encoding="utf-8")
    flag = re.search(r"export const DEBUG_CAPTURE_ALL_SETTING: boolean = (true|false);", source)
    assert flag is not None and (flag[1] == "true") == (edition.EDITION.debug_wide_read_cap is not None)


@pytest.mark.parametrize("persona_caps", [
    {"home_companion": {"cap_x": "confirm"}},
    {"custom": {"cap_x": "confirm"}},
    {"nobody": {"cap_x": "confirm"}},
    {"home_admin": {"cap_log_read": "confirm"}},
    {"home_admin": {"cap_x": "allow"}},
], ids=["home_companion", "custom", "unknown_persona", "core_capability", "allow"])
def test_a_persona_holds_only_the_editions_own_capabilities_at_confirm(persona_caps):
    spec = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),), persona_caps=persona_caps)
    with pytest.raises(ValueError):
        edition._validated(spec)
    own = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),),
                      persona_caps={"home_admin": {"cap_x": "confirm"}})
    assert edition._validated(own) is own


def test_the_panel_grants_personas_what_the_edition_does():
    source = PANEL_EDITION.read_text(encoding="utf-8")
    block = re.search(r"EDITION_PERSONA_CAPS[^=]*=\s*\{(.*?)\};", source, re.S)
    assert block is not None
    panel = {persona: dict(re.findall(r'(cap_\w+):\s*"(\w+)"', caps))
             for persona, caps in re.findall(r"(\w+):\s*\{([^}]*)\}", block[1])}
    assert panel == {persona: dict(caps) for persona, caps in edition.EDITION.persona_caps.items()}


@pytest.mark.parametrize("cap", ["cap_log_read", "cap_other"])
def test_the_wide_debug_reader_must_be_the_editions_own_capability(cap):
    spec = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),), debug_wide_read_cap=cap)
    with pytest.raises(ValueError):
        edition._validated(spec)
    own = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),), debug_wide_read_cap="cap_x")
    assert edition._validated(own) is own


@pytest.mark.skipif(edition.EDITION_NAME != EDITION_MARKETPLACE, reason="Marketplace edition only")
def test_the_marketplace_edition_adds_nothing_and_ships_no_pro_package():
    assert edition.EDITION == EditionSpec()
    assert edition.ALL_CAPABILITY_NAMES == edition.CAPABILITY_NAMES
    assert not (ROOT / "custom_components" / "phoenix_mcp" / "pro").exists()
    assert not (ROOT / "frontend_src" / "pro").exists()


def _stored(**extra) -> dict:
    return {
        "id": "k1", "name": "key", "access_key_hash": "0" * 64, "created_at": "2026-01-01T00:00:00+00:00",
        "created_by": "u", **extra,
    }


def test_a_capability_of_another_edition_is_dropped_on_load():
    """A store written by another edition never grants here, and a save does not carry the grant on."""
    record = AccessKeyRecord.from_dict(_stored(cap_from_another_edition=CAP_ALLOW, pass_through=True))
    assert "cap_from_another_edition" not in record.caps_dict()
    assert "cap_from_another_edition" not in record.to_storage_dict()
    assert record.cap_mode("cap_from_another_edition") == CAP_DENY
    assert effective_cap(record, "cap_from_another_edition") == CAP_DENY
    with pytest.raises(ValueError):
        record.set_cap_mode("cap_from_another_edition", CAP_ALLOW)


def test_every_capability_this_build_knows_round_trips():
    record = AccessKeyRecord.from_dict(_stored(**dict.fromkeys(edition.ALL_CAPABILITY_NAMES, CAP_DENY)))
    assert set(record.caps_dict()) == set(edition.ALL_CAPABILITY_NAMES)
    assert set(effective_caps(record)) == set(edition.ALL_CAPABILITY_NAMES)
    assert AccessKeyRecord.from_dict(record.to_storage_dict()).caps_dict() == record.caps_dict()


@pytest.mark.parametrize("capability", edition.EDITION_CAPABILITY_NAMES or ["(none in this edition)"])
def test_an_edition_capability_is_never_opened_by_pass_through(capability):
    if capability not in edition.EDITION_CAPABILITY_NAMES:
        pytest.skip("this edition adds no capabilities")
    record = AccessKeyRecord.from_dict(_stored(pass_through=True))
    assert effective_cap(record, capability) == CAP_DENY


async def test_the_about_payload_names_the_edition_and_both_repositories(hass):
    view = PhoenixAdminInfoView()
    view.hass = prepare_admin_hass(hass, make_admin_data([]))
    response = await view.get(make_admin_request())
    payload = json.loads(response.body)
    payload = payload.get("data", payload)
    assert payload["edition"] == edition.EDITION_NAME
    assert payload["marketplace_url"] == GITHUB_URL
    assert payload["pro_url"] == PRO_GITHUB_URL
    assert payload["github_url"] == (PRO_GITHUB_URL if edition.EDITION_NAME == EDITION_PRO else GITHUB_URL)


def _adapter(*caps: str):
    from custom_components.phoenix_mcp.edition_types import RecoveryAdapter

    async def call(*_args):
        return {}
    return RecoveryAdapter(caps=caps, request=call, execute=call, observe=call)


@pytest.mark.parametrize("snapshot_type", ["blueprint_source", "dashboard_layout", "energy_preferences", "anything"])
def test_an_edition_can_claim_only_the_file_records_core_refuses(monkeypatch, snapshot_type):
    monkeypatch.setattr(edition, "RECOVERY_ADAPTERS", {})
    monkeypatch.setattr(edition, "EDITION", EditionSpec(name=EDITION_PRO, recovery_caps=("cap_x",),
                                                        capabilities=(EditionCapability("cap_x", "system"),)))
    with pytest.raises(ValueError):
        edition.register_recovery_adapter(snapshot_type, _adapter("cap_x"))


def test_a_recovery_record_type_is_claimed_once_with_declared_capabilities(monkeypatch):
    monkeypatch.setattr(edition, "RECOVERY_ADAPTERS", {})
    monkeypatch.setattr(edition, "EDITION", EditionSpec(name=EDITION_PRO, recovery_caps=("cap_x",),
                                                        capabilities=(EditionCapability("cap_x", "system"),)))
    with pytest.raises(ValueError):
        edition.register_recovery_adapter("authored_file", _adapter("cap_undeclared"))
    with pytest.raises(ValueError):
        edition.register_recovery_adapter("authored_file", _adapter())
    edition.register_recovery_adapter("authored_file", _adapter("cap_x"))
    with pytest.raises(ValueError):
        edition.register_recovery_adapter("authored_file", _adapter("cap_x"))


def test_a_version_restorer_needs_a_type_the_edition_versions(monkeypatch):
    monkeypatch.setattr(edition, "VERSION_RESTORERS", {})
    monkeypatch.setattr(edition, "EDITION", EditionSpec(name=EDITION_PRO, versioned_resource_types=frozenset({"file"})))

    async def restore(*_args):
        return {}
    with pytest.raises(ValueError):
        edition.register_version_restorer("automation", restore)
    edition.register_version_restorer("file", restore)
    with pytest.raises(ValueError):
        edition.register_version_restorer("file", restore)


@pytest.mark.parametrize("spec", [
    EditionSpec(versioned_resource_types=frozenset({"automation"})),
    EditionSpec(recovery_caps=("cap_helper_write",)),
])
def test_an_edition_cannot_reuse_core_types_or_recover_under_core_capabilities(spec):
    with pytest.raises(ValueError):
        edition._validated(spec)


@pytest.mark.skipif(edition.EDITION_NAME != EDITION_MARKETPLACE, reason="Marketplace edition only")
def test_the_marketplace_edition_registers_no_restore_adapters():
    assert edition.RECOVERY_ADAPTERS == {} and edition.VERSION_RESTORERS == {}


def test_the_panel_lists_the_same_pro_names():
    from custom_components.phoenix_mcp.edition_types import PRO_CAPABILITIES, PRO_TOOLS

    source = (ROOT / "frontend_src" / "edition" / "pro_names.ts").read_text(encoding="utf-8")
    listed = re.search(r"PRO_CAPABILITIES: readonly string\[\] = \[([^\]]*)\]", source)
    assert listed is not None and re.findall(r'"(\w+)"', listed[1]) == list(PRO_CAPABILITIES)
    tools = re.search(r"PRO_TOOLS: readonly string\[\] = \[([^\]]*)\]", source)
    assert tools is not None and re.findall(r'"(\w+)"', tools[1]) == sorted(PRO_TOOLS)


@pytest.mark.skipif(edition.EDITION_NAME != EDITION_PRO, reason="Pro edition only")
def test_the_pro_names_are_what_pro_adds():
    from custom_components.phoenix_mcp.edition_types import PRO_CAPABILITIES, PRO_TOOLS

    assert set(PRO_CAPABILITIES) == set(edition.EDITION_CAPABILITY_NAMES)
    assert PRO_TOOLS == {definition["name"] for definition in edition.EDITION.tool_defs}


@pytest.mark.parametrize("command", [
    "firmware/reset_build_env", "devices/get_api_key", "devices/get_config", "devices/delete", "files/delete",
    "remote_build/start", "devices/update_config_bulk", "yaml/search", "version_history/get_diff",
])
def test_an_edition_cannot_enable_a_forbidden_builder_command(command):
    with pytest.raises(ValueError):
        edition._validated(EditionSpec(name=EDITION_PRO, builder_commands=frozenset({command})))


def test_the_core_builder_allowlist_holds_no_forbidden_command():
    from custom_components.phoenix_mcp.esphome_builder import ESPHOME_BUILDER_ALLOWED_COMMANDS, _ALLOWED_COMMANDS
    from custom_components.phoenix_mcp.esphome_constants import builder_command_never_allowed

    assert not any(builder_command_never_allowed(command) for command in _ALLOWED_COMMANDS)
    assert _ALLOWED_COMMANDS == ESPHOME_BUILDER_ALLOWED_COMMANDS | edition.EDITION.builder_commands


@pytest.mark.parametrize("spec", [
    EditionSpec(name=EDITION_PRO, health_repair_actions=("recorder_exclude",)),  # no description sentence
    EditionSpec(name=EDITION_PRO, health_repair_actions=("Bad-Name",), health_repair_text="x"),
    EditionSpec(name=EDITION_PRO, health_repair_actions=("twice", "twice"), health_repair_text="x"),
])
def test_health_repair_actions_must_be_named_and_described(spec):
    with pytest.raises(ValueError):
        edition._validated(spec)


def test_a_health_repair_is_bound_once_to_a_declared_action(monkeypatch):
    from custom_components.phoenix_mcp.edition_types import HealthRepair

    monkeypatch.setattr(edition, "HEALTH_REPAIRS", {})
    monkeypatch.setattr(edition, "HEALTH_FINDING_FIXERS", [])
    monkeypatch.setattr(edition, "EDITION", EditionSpec(name=EDITION_PRO, health_repair_actions=("tidy",),
                                                        health_repair_text="tidy tidies."))

    async def current(*_args):
        return None, "gone"

    async def execute(*_args):
        return {}
    repair = HealthRepair(current=current, diff=lambda subject: {}, execute=execute)
    with pytest.raises(ValueError):
        edition.check_health_repairs_bound()
    with pytest.raises(ValueError):
        edition.register_health_repair("undeclared", repair)
    edition.register_health_repair("tidy", repair)
    with pytest.raises(ValueError):
        edition.register_health_repair("tidy", repair)
    edition.check_health_repairs_bound()
    edition.register_health_finding_fixer(current)
    assert edition.HEALTH_FINDING_FIXERS == [current]


def test_the_marketplace_edition_adds_no_health_repairs():
    from custom_components.phoenix_mcp.health.fixes import CORE_SECURITY_ACTIONS, SECURITY_ACTIONS

    if edition.EDITION_NAME == "marketplace":
        assert SECURITY_ACTIONS == CORE_SECURITY_ACTIONS
        assert edition.HEALTH_REPAIRS == {} and edition.HEALTH_FINDING_FIXERS == []
    else:
        assert set(SECURITY_ACTIONS) - set(CORE_SECURITY_ACTIONS) == set(edition.HEALTH_REPAIRS)


@pytest.mark.parametrize("health_caps", [
    {"cap_automation_write": "confirm"},  # a core capability
    {"cap_x": "allow"},  # anything but Confirm
    {"cap_other": "confirm"},  # not the edition's own
])
def test_a_health_grant_may_hold_only_the_editions_own_capabilities_at_confirm(health_caps):
    spec = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),), health_caps=health_caps)
    with pytest.raises(ValueError):
        edition._validated(spec)


def test_a_health_grant_holds_the_editions_health_caps_and_nothing_else():
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    from custom_components.phoenix_mcp.health.manager import _apply_caps
    from datetime import datetime, timezone

    key = HealthGrantKey(id="g", name="h", access_key_hash="x", created_at=datetime.now(timezone.utc), created_by="u")
    _apply_caps(key)
    for name in edition.EDITION_CAPABILITY_NAMES:
        expected = "confirm" if name in edition.EDITION.health_caps else "deny"
        assert effective_cap(key, name) == expected


def test_a_registered_executor_cannot_be_bound_again(monkeypatch):
    """An edition registers after the core, so a second binding would replace a core executor."""
    from custom_components.phoenix_mcp import tool_catalog

    original = tool_catalog._EXECUTOR_REGISTRY["restart_ha"]
    # Restored afterwards even if the registration went through.
    monkeypatch.setitem(tool_catalog._EXECUTOR_REGISTRY, "restart_ha", original)

    async def stand_in(*_args, **_kwargs):
        return {}, "allowed", "restart_ha"
    with pytest.raises(ValueError):
        tool_catalog._register_executor("restart_ha", stand_in)
    assert tool_catalog._EXECUTOR_REGISTRY["restart_ha"] is original


@pytest.mark.parametrize("register", ["_register_tool", "_register_executor"])
def test_a_tool_without_a_definition_cannot_be_registered(monkeypatch, register):
    """Its capability check would find no definition and refuse nothing."""
    from custom_components.phoenix_mcp import tool_catalog

    for registry in (tool_catalog._TOOL_HANDLERS, tool_catalog._EXECUTOR_REGISTRY):
        # Removed afterwards even if the registration went through.
        monkeypatch.setitem(registry, "undeclared_tool", None)
        monkeypatch.delitem(registry, "undeclared_tool")

    async def handler(args, access_key, hass):
        return {}, "allowed", "undeclared_tool"
    with pytest.raises(ValueError):
        getattr(tool_catalog, register)("undeclared_tool", handler)
    assert "undeclared_tool" not in tool_catalog._TOOL_HANDLERS
    assert "undeclared_tool" not in tool_catalog._EXECUTOR_REGISTRY


def _seam_key(**caps: str) -> AccessKeyRecord:
    from homeassistant.util.dt import utcnow

    from custom_components.phoenix_mcp.access_key_store import PermissionTree
    return AccessKeyRecord(id="seam-key", name="seam", access_key_hash="x", created_at=utcnow(), created_by="test",
                           permissions=PermissionTree(), **caps)


def _seam_data():
    from unittest.mock import MagicMock

    from custom_components.phoenix_mcp.data import PhoenixData
    from tests.runtime_fixtures import settings_store
    return PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())


@pytest.mark.parametrize("cap_restart, runs", [(CAP_DENY, False), ("confirm", True)])
async def test_an_approved_call_rechecks_every_declared_capability(hass, monkeypatch, cap_restart, runs):
    """The core, not the executor, refuses an approved call once a capability its tool declares is Deny."""
    from custom_components.phoenix_mcp import tool_catalog
    from custom_components.phoenix_mcp.tool_dispatch import async_execute_approved_tool

    calls: list[dict] = []

    async def unchecked(args, access_key, hass, data):
        calls.append(args)
        return {"content": [{"type": "text", "text": "ran"}]}, "allowed", "restart_ha"
    monkeypatch.setitem(tool_catalog._EXECUTOR_REGISTRY, "restart_ha", unchecked)
    result, outcome, _ = await async_execute_approved_tool(
        "restart_ha", {}, _seam_key(cap_restart=cap_restart), hass, _seam_data())
    assert (outcome == "allowed") is runs, result
    assert bool(calls) is runs


@pytest.mark.parametrize("entry", ["tool", "execute"])
@pytest.mark.parametrize("adapter_caps, runs", [(("cap_unheld",), False), (("cap_helper_write",), True)])
async def test_a_recovery_adapter_runs_only_for_a_key_holding_one_of_its_capabilities(
    hass, monkeypatch, entry, adapter_caps, runs,
):
    """An adapter that checks nothing itself is still refused by the core, on the receipt and the approved run."""
    from custom_components.phoenix_mcp.edition_types import RecoveryAdapter
    from custom_components.phoenix_mcp.tool_dispatch import _call_tool
    from custom_components.phoenix_mcp.tools import recovery

    calls: list[str] = []

    async def request(*_args):
        calls.append("request")
        return {"content": [{"type": "text", "text": "{}"}]}, "allowed", "restore_configuration"

    async def execute(*_args):
        calls.append("execute")
        return {"content": [{"type": "text", "text": "{}"}]}, "allowed", "restore_configuration"

    async def observe(*_args):
        return {}
    monkeypatch.setitem(recovery.RECOVERY_ADAPTERS, "authored_file",
                        RecoveryAdapter(caps=adapter_caps, request=request, execute=execute, observe=observe))
    # A core restore capability lets the key reach restore_configuration at all.
    key, runtime = _seam_key(cap_helper_write=CAP_ALLOW), _seam_data()
    snapshot = {"snapshot_type": "authored_file", "schema": 1, "resource_id": "www/seam.txt", "exists": True,
                "content": "before\n"}
    rid = await runtime.config_recovery.begin("authored_file:www/seam.txt", "file_write", key.id, snapshot)
    await runtime.config_recovery.mark(rid, "verified")
    runtime.config_recovery.leave(rid)
    args = {"recovery_id": rid, "side": "before"}
    if entry == "tool":
        result, outcome, _ = await _call_tool("restore_configuration", args, key, hass, runtime)
    else:
        result, outcome, _ = await recovery._execute_restore_configuration(args, key, hass, runtime)
    assert outcome == ("allowed" if runs else "denied"), result
    assert calls == ([("request" if entry == "tool" else "execute")] if runs else [])
