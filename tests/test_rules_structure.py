"""Every mutating tool and every actuation site reaches the guardrails gate, or states why it cannot.

Two scans read the package's source. The first walks the call graph from every tool: a tool
that is not read-only must reach a rules gate or state why it has no entity for a rule to
judge, its executor must reach the gate too, and a read-only tool must reach no dispatch
site. The second lists every function that calls a service or writes a calendar event and
requires each to hold a rules gate or a declared exemption. Each scan has self-tests that
prove it is not vacuous.
"""

from __future__ import annotations

import ast

import pytest

from custom_components.phoenix_mcp import tool_defs
from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.tool_catalog import _TOOL_HANDLERS
from custom_components.phoenix_mcp.tools import radio as radio_tools
from tests.code_scan import (
    PACKAGE, PACKAGE_NAME, call_graph, catalog_tools, dispatch_sites, function_bodies, mutating_tools, reachable,
)

# Mutating tools that act on nothing a rule can judge, each with the reason. A rule governs
# an entity through its device, area, integration and domain, so a tool that targets
# configuration text or the instance has no entity to resolve.
_NO_ENTITY_TO_JUDGE = {
    "add_dashboard_card": "dashboard configuration; it displays entities and actuates none",
    "analyze_esphome_memory": "compiles and reports; nothing reaches a device",
    "cancel_esphome_job": "stops a Device Builder job and starts nothing",
    "check_esphome_connectivity": "a network probe of a device the key can read",
    "clean_esphome_build": "deletes build artifacts in the Device Builder",
    "compile_esphome_firmware": "builds an image; flashing is install_esphome_firmware",
    "create_automation": "configuration text; the entities it calls are judged when it is written (authoring.py)",
    "create_backup": "instance-wide, with no entity target",
    "create_blueprint": "configuration text with no entity target",
    "create_dashboard": "dashboard configuration",
    "create_scene": "configuration text; activating it is a gated service call",
    "create_script": "configuration text; the entities it calls are judged when it is written (authoring.py)",
    "delete_automation": "configuration text",
    "delete_blueprint": "configuration text",
    "delete_dashboard": "dashboard configuration",
    "delete_dashboard_card": "dashboard configuration",
    "delete_scene": "configuration text",
    "delete_script": "configuration text",
    "edit_automation": "configuration text; the entities it newly calls are judged when it is written (authoring.py)",
    "edit_blueprint": "configuration text",
    "edit_dashboard": "dashboard configuration",
    "edit_dashboard_card": "dashboard configuration",
    "edit_energy_config": "energy preferences, which actuate nothing",
    "edit_scene": "configuration text",
    "edit_script": "configuration text; the entities it newly calls are judged when it is written (authoring.py)",
    "patch_dashboard": "dashboard configuration",
    "permit_zigbee_join": "opens the coordinator's join window; it acts on the network, not a device",
    "restart_ha": "no entity target",
    "scan_radio_network": "maps a network from what its devices report and changes no device",
    "enable_zigbee_availability": "a Zigbee2MQTT setting and its restart; it acts on no device",
    "set_thread_preferred_network": "chooses which stored Thread network new devices join; it acts on no device",
    "set_dashboard_config": "dashboard configuration",
    "set_dashboard_resource": "a dashboard's script or stylesheet URL, with no entity target",
    "set_integration_log_level": "log verbosity, with no entity target",
    "set_label_or_category": "registry metadata; no rule resolves through a label or a category",
}
# The active edition declares its own, each with the reason.
_NO_ENTITY_TO_JUDGE = {**_NO_ENTITY_TO_JUDGE, **EDITION.rule_exempt_tools}

# What a call must reach to count as gated: the shared actuation gate, or the registry gate
# every entity identity action uses.
_GATES = frozenset({
    f"{PACKAGE_NAME}.rules_gate:async_apply_rules_to_call", f"{PACKAGE_NAME}.rules_gate:evaluate_registry_action",
})

# A read-only tool that calls a service outside READ_SERVICES, with the reason it changes
# nothing. get_todo_items reads through todo.get_items, which is one of them.
_READS_THROUGH_A_SERVICE: dict[str, str] = {}


def _reaches_gate(start: str, edges: dict[str, set[str]]) -> bool:
    return bool(reachable(start, edges) & _GATES)


def _catalog_radio_tools() -> tuple[str, ...]:
    """The mutating tools the radio module serves that act on a device, as the catalog lists them."""
    names = {
        tool_defs._NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(public, public)
        for public, hints in tool_defs._TOOL_ANNOTATIONS.items() if not hints.get("readOnlyHint")
    }
    return tuple(sorted(
        name for name in names
        if name not in _NO_ENTITY_TO_JUDGE and _TOOL_HANDLERS[name][0].__module__ == radio_tools.__name__
    ))


RADIO_TOOLS = _catalog_radio_tools()


def test_every_mutating_tool_reaches_the_rules_or_states_why_it_cannot():
    """A mutating tool with no path to a rules gate is listed with a reason, or fails here."""
    _functions, edges = function_bodies()
    tools = mutating_tools()
    assert len(tools) > 50, f"the scan found only {len(tools)} mutating tools; it is not working"
    ungated = sorted(
        name for name, (handler, executor) in tools.items()
        if name not in _NO_ENTITY_TO_JUDGE
        and not (_reaches_gate(handler, edges) or (executor is not None and _reaches_gate(executor, edges)))
    )
    assert not ungated, (
        "These mutating tools reach no rules gate. Route them through the shared gate, "
        f"or add them to _NO_ENTITY_TO_JUDGE with the reason: {ungated}"
    )


def test_a_gated_tool_gates_in_its_executor_too():
    """A tool with an executor can be replayed by an approval, which skips the tool."""
    _functions, edges = function_bodies()
    tools = mutating_tools()
    gated_at_tool_only = sorted(
        name for name, (handler, executor) in tools.items()
        if name not in _NO_ENTITY_TO_JUDGE and executor is not None
        and _reaches_gate(handler, edges) and not _reaches_gate(executor, edges)
    )
    assert not gated_at_tool_only, f"An approval could replay these past their rules gate: {gated_at_tool_only}"


def test_the_exemption_list_has_no_stale_entries():
    """A tool left here after it gained a gate would lose this guard's protection."""
    _functions, edges = function_bodies()
    tools = mutating_tools()
    stale = set(_NO_ENTITY_TO_JUDGE) - set(tools)
    assert not stale, f"_NO_ENTITY_TO_JUDGE names tools that are gone or read-only: {sorted(stale)}"
    gated = sorted(
        name for name in _NO_ENTITY_TO_JUDGE
        if _reaches_gate(tools[name][0], edges) or (tools[name][1] is not None and _reaches_gate(tools[name][1], edges))
    )
    assert not gated, f"These reach a rules gate, so they are not exempt: {gated}"


def test_the_radio_tool_list_is_not_empty():
    """The device-action cases below take their tools from the catalog; an empty list would test nothing."""
    assert len(RADIO_TOOLS) >= 10, RADIO_TOOLS


@pytest.mark.parametrize("tool", RADIO_TOOLS + ("install_esphome_firmware", "remove_device", "set_device", "set_entity"))
def test_device_actions_are_never_exempt(tool):
    """A whole-device action reaches the gate from its tool and from its executor."""
    assert tool not in _NO_ENTITY_TO_JUDGE
    _functions, edges = function_bodies()
    handler, executor = mutating_tools()[tool]
    assert _reaches_gate(handler, edges) and _reaches_gate(executor, edges)


def test_a_read_only_tool_reaches_no_dispatch_site():
    """The annotation exempts a tool from every scan above, so it has to be earned."""
    nodes, edges = function_bodies()
    sites = dispatch_sites(nodes) | _GATES
    tools = catalog_tools(read_only=True)
    assert len(tools) > 50, f"the scan found only {len(tools)} read-only tools; it is not working"
    dispatching = sorted(
        name for name, (handler, executor) in tools.items()
        if name not in _READS_THROUGH_A_SERVICE
        and (reachable(handler, edges) | (reachable(executor, edges) if executor else set())) & sites
    )
    assert not dispatching, (
        "These tools are marked read-only but can reach a service call or a rules gate. Correct "
        f"the annotation, or add them to _READS_THROUGH_A_SERVICE with the reason: {dispatching}"
    )


def test_the_read_service_exemptions_are_current():
    """Every read-through-a-service exemption still reaches a dispatch site, or it is stale."""
    nodes, edges = function_bodies()
    sites = dispatch_sites(nodes)
    tools = catalog_tools(read_only=True)
    assert {name for name in _READS_THROUGH_A_SERVICE if reachable(tools[name][0], edges) & sites} == set(_READS_THROUGH_A_SERVICE)


_GATE_MODULE = "async def async_apply_rules_to_call():\n    pass\n"


def test_the_scan_would_notice_a_tool_with_no_gate():
    """A tool whose helper calls a service with no gate is reported as ungated."""
    edges, _nodes = call_graph({
        f"{PACKAGE_NAME}.rules_gate": (_GATE_MODULE, False),
        f"{PACKAGE_NAME}.tools.new": ("async def _tool_new(hass):\n    await _helper(hass)\n"
                                      "def _helper(hass):\n    return hass.services.async_call('lock', 'unlock')\n", False),
    })
    assert not _reaches_gate(f"{PACKAGE_NAME}.tools.new:_tool_new", edges)


def test_the_scan_follows_an_import_and_a_re_export_to_the_gate():
    """A gate imported under another name through a package re-export still counts."""
    edges, _nodes = call_graph({
        f"{PACKAGE_NAME}.rules_gate": (_GATE_MODULE, False),
        f"{PACKAGE_NAME}.tools": ("from ..rules_gate import async_apply_rules_to_call as gate\n", True),
        f"{PACKAGE_NAME}.tools.new": ("from . import gate\nasync def _tool_new():\n    await gate()\n", False),
    })
    assert _reaches_gate(f"{PACKAGE_NAME}.tools.new:_tool_new", edges)


def test_the_scan_keeps_functions_that_share_a_name_apart():
    """Two modules' helpers of one name do not lend each other a gate."""
    edges, _nodes = call_graph({
        f"{PACKAGE_NAME}.rules_gate": (_GATE_MODULE, False),
        f"{PACKAGE_NAME}.tools.gated": ("from ..rules_gate import async_apply_rules_to_call\n"
                                        "async def _prepare():\n    await async_apply_rules_to_call()\n"
                                        "async def _tool_gated():\n    await _prepare()\n", False),
        f"{PACKAGE_NAME}.tools.ungated": ("async def _prepare():\n    pass\n"
                                          "async def _tool_ungated():\n    await _prepare()\n", False),
    })
    assert _reaches_gate(f"{PACKAGE_NAME}.tools.gated:_tool_gated", edges)
    assert not _reaches_gate(f"{PACKAGE_NAME}.tools.ungated:_tool_ungated", edges)


def test_the_scan_would_notice_a_read_only_tool_that_dispatches():
    """A read-only tool whose helper calls a service is caught."""
    edges, nodes = call_graph({
        f"{PACKAGE_NAME}.tools.new": ("async def _tool_new(hass):\n    await _helper(hass)\n"
                                      "def _helper(hass):\n    return hass.services.async_call('lock', 'unlock')\n", False),
    })
    assert reachable(f"{PACKAGE_NAME}.tools.new:_tool_new", edges) & dispatch_sites(nodes)


@pytest.mark.parametrize(("tool", "module"), [
    ("set_label_or_category", "labels"), ("set_dashboard_resource", "dashboard_resources"),
])
def test_tools_outside_the_rules_stay_listed_with_their_reason(tool, module):
    """A tool that judges no rule of its own keeps its stated reason; telling the owner of a held entity is no gate."""
    source = (PACKAGE / "tools" / f"{module}.py").read_text(encoding="utf-8")
    assert not any(gate in source for gate in (*RULE_MARKERS, "evaluate_", "entity_rule", "item_guardrail"))
    assert _NO_ENTITY_TO_JUDGE[tool]


# --- actuation sites --------------------------------------------------------

# The calls that act on the home: a service call, direct or through async_call_action, and a calendar write.
_ACTUATIONS = ("services.async_call(", "async_call_action(", ".async_create_event(", ".async_update_event(",
               ".async_delete_event(")

# Functions that call hass.services.async_call without a rules gate, each with the reason it
# is genuinely exempt. Adding a name here is a deliberate act that has to be justified in
# review; forgetting to add one fails the test below. The categories are all "no entity for
# a rule to judge": no entity target at all, a reload after a gated config write, a read that
# happens to use a service, radio coordinator operations, and notifications Phoenix raises.
RULE_EXEMPT_ACTUATORS = {
    "helpers.py::fire_rate_limit_events": "persistent_notification Phoenix raises about itself",
    "tools/detached_call.py::async_call_action": "runs the call for its callers, which this scan checks one by one",
    "tools/service.py::_dispatch_no_target_tool_call": "NO_TARGET_SERVICES take no entity",
    "tools/system.py::_execute_restart_ha": "homeassistant.restart has no entity target",
    "tools/native.py::_first_search_result": "media search before the gated play; nothing actuated",
    "tools/native.py::_first_source_result": "media search before the gated play; nothing actuated",
    "tools/service.py::_execute_music_assistant_library_read": "response-only library read; no entity target, nothing actuated",
    "tools/native.py::_relative_volume_worker": (
        "private relative-volume worker runs only after its enclosing executor "
        "gates the complete frozen target plan"
    ),
    "radio.py::async_permit_join": "Zigbee coordinator operation, not entity actuation",
    "radio.py::async_remove_device": "backend of remove_zigbee_device, whose tool and executor hold the rules gate",
    "tools/authoring.py::_finish_entity_write": "automation.reload, script.reload or scene.reload after a gated config write; domain supplied by the owning executor",
    "tools/authoring.py::_finish_entity_delete": "automation.reload, script.reload or scene.reload after a config write",
    "health/security_fix.py::execute_security_fix": "frontend.set_theme stores the default theme for a Health repair; no entity target",
    "tools/todo.py::_items": "todo.get_items only reads a list the key can READ; item changes run through call_service and its rules gate",
}
# The active edition declares its own, each with the reason.
RULE_EXEMPT_ACTUATORS = {**RULE_EXEMPT_ACTUATORS, **EDITION.rule_exempt_actuators}

RULE_MARKERS = ("async_apply_rules_to_call", "_rule_gate_native", "_rule_gate")


def _actuation_sites() -> dict[str, bool]:
    """Map service dispatch and public calendar writes to whether they hold a rules gate."""
    out: dict[str, bool] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        if "fastmcp" in path.parts:
            continue
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            body = ast.unparse(node)
            if not any(call in body for call in _ACTUATIONS):
                continue
            key = f"{path.relative_to(PACKAGE)}::{node.name}"
            out[key] = any(m in body for m in RULE_MARKERS)
    return out


def test_every_actuation_site_gates_on_the_rules_or_is_a_declared_exemption():
    """A function that calls a service holds a rules gate or a declared exemption."""
    sites = _actuation_sites()
    assert len(sites) > 10, f"the scan found only {len(sites)} actuation sites; it is not working"
    ungated = {k for k, gated in sites.items() if not gated} - set(RULE_EXEMPT_ACTUATORS)
    assert not ungated, (
        "These call hass.services.async_call without a rules gate and are not "
        "declared exempt. Either route them through _rule_gate_native "
        "or add them to RULE_EXEMPT_ACTUATORS with the reason:\n  "
        + "\n  ".join(sorted(ungated))
    )


def test_the_actuator_exemption_list_has_no_stale_entries():
    """A name left behind after a rename makes the list stop protecting anything."""
    sites = _actuation_sites()
    stale = set(RULE_EXEMPT_ACTUATORS) - set(sites)
    assert not stale, (
        "RULE_EXEMPT_ACTUATORS names functions that no longer actuate (renamed, "
        "moved, or the call was removed): " + ", ".join(sorted(stale))
    )


def test_the_two_fixed_tools_are_not_on_the_exemption_list():
    """HassCancelAllTimers and HassBroadcast actuate with their own calls, so they must stay gated."""
    for name in ("tools/native.py::_tool_hass_cancel_all_timers",
                 "tools/native.py::_tool_hass_broadcast"):
        assert name not in RULE_EXEMPT_ACTUATORS
        assert _actuation_sites().get(name) is True, f"{name} lost its rules gate"


def test_the_scan_would_notice_an_ungated_actuator():
    """A scan that looked for the wrong call would report zero ungated sites, like a gated codebase."""
    fake = ast.parse(
        "async def _tool_new_thing(args, access_key, hass):\n"
        "    await hass.services.async_call('lock', 'unlock', {})\n"
    ).body[0]
    body = ast.unparse(fake)
    assert "services.async_call(" in body, "the scan cannot see an actuation call"
    assert not any(m in body for m in RULE_MARKERS), "the scan would count an ungated actuator as gated"


@pytest.mark.parametrize("tool", ["_tool_hass_cancel_all_timers", "_tool_hass_broadcast"])
def test_the_fixed_tools_use_the_shared_gate_not_a_copy(tool):
    """One definition of the native gate's decision routing."""
    tree = ast.parse((PACKAGE / "tools" / "native.py").read_text())
    node = next(n for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == tool)
    body = ast.unparse(node)
    assert "_rule_gate_native(" in body
    assert "async_apply_rules_to_call(" not in body, (
        f"{tool} calls the rules gate directly instead of through _rule_gate_native; that is "
        "a second copy of the gate's decision routing"
    )
