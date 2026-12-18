"""Invariants over the MCP tool catalog itself.

The tool defs are hand-maintained lists, and their MCP annotations a separate
hand-maintained map. A tool without an annotation, or whose annotation contradicts
how it is gated (a "read-only" tool in the executor registry), misinforms every
client that honors the hints, so these tests assert the relationships directly.
"""

from __future__ import annotations

import ast
import inspect
from types import SimpleNamespace

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.edition_types import HAND_WRITTEN_REFUSED
from custom_components.phoenix_mcp import const, provider_constants, tool_catalog, tool_defs, tool_dispatch
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import provider_claude as llm_provider_claude
from custom_components.phoenix_mcp.llm import provider_openai as llm_provider_openai
from custom_components.phoenix_mcp.tools import history as history_tools
from custom_components.phoenix_mcp.tools import system as system_tools
from custom_components.phoenix_mcp.tool_defs import (
    _NATIVE_TOOL_NAMES,
    _NATIVE_TOOL_PUBLIC_TO_INTERNAL,
)
from custom_components.phoenix_mcp.access_key_store import (
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
)
from tests.runtime_fixtures import all_tool_defs as _all_defs, static_tool_defs as _static_defs

_HINT_KEYS = {"readOnlyHint", "destructiveHint", "idempotentHint", "openWorldHint"}
# restart_ha is not named delete_*/remove_* but is the most destructive tool here.
_DESTRUCTIVE_BY_NAME_EXTRA = {"restart_ha"}
_OPEN_WORLD_EXPECTED = {"list_blueprints", "get_blueprint"}


# Words the tool-name scan matches that descriptions use for something else: Home
# Assistant services, script keys, policy values and result fields.
_DESCRIBED_NON_TOOLS = frozenset({
    "get_library", "read_only", "reload_status", "wait_for_trigger", "wait_template",
})


def _catalog_payload_metrics(access_key, data) -> dict[str, int]:
    """Deterministic byte metrics for the access key's announced catalog, per wire format."""
    import json

    tools = tool_catalog.build_mcp_tool_list(access_key, data)

    def size(value) -> int:
        return len(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())

    claude = llm_provider_claude.ClaudeProvider(llm_accounts.ProviderConfig("claude", "metrics", "")).format_tools(tools)
    openai = llm_provider_openai.OpenAICompatProvider(llm_accounts.ProviderConfig("chatgpt", "metrics", "")).format_tools(tools)
    return {"tool_count": len(tools), "canonical_bytes": size(tools), "claude_bytes": size(claude), "openai_bytes": size(openai)}



def _by_name() -> dict[str, dict]:
    return {d["name"]: d for d in _all_defs()}


def _public_name(name: str) -> str:
    return _NATIVE_TOOL_NAMES.get(name, name)


def _internal_name(name: str) -> str:
    return _NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(name, name)


def test_every_tool_carries_exactly_the_four_hints():
    missing = [d["name"] for d in _all_defs() if "annotations" not in d]
    assert not missing, f"tools with no MCP annotations: {sorted(missing)}"
    for d in _all_defs():
        assert set(d["annotations"]) == _HINT_KEYS, (
            f"{d['name']} annotations keys are {sorted(d['annotations'])}, "
            f"expected exactly {sorted(_HINT_KEYS)}"
        )
        for key, value in d["annotations"].items():
            assert isinstance(value, bool), f"{d['name']}.{key} is {value!r}, not a bool"


def test_annotation_map_matches_the_def_lists_both_ways():
    mapped = set(tool_defs._TOOL_ANNOTATIONS)
    defined = {d["name"] for d in _static_defs()}
    assert defined - mapped == set(), (
        f"tools with no entry in _TOOL_ANNOTATIONS: {sorted(defined - mapped)}"
    )
    assert mapped - defined == set(), (
        f"stale _TOOL_ANNOTATIONS entries for tools that no longer exist: "
        f"{sorted(mapped - defined)}"
    )


def test_executor_registry_tools_are_not_read_only():
    # Anything reachable from the approval executor registry has a side effect by
    # construction: it is the function an admin's Approve re-runs.
    defs = _by_name()
    offenders = [
        name for name in tool_catalog._EXECUTOR_REGISTRY
        if _public_name(name) in defs
        and defs[_public_name(name)]["annotations"]["readOnlyHint"]
    ]
    assert not offenders, f"executor-backed tools marked readOnlyHint true: {sorted(offenders)}"


def test_write_gated_tools_are_not_read_only():
    defs = _by_name()
    offenders = [
        name for name in tool_catalog._WRITE_GATED_TOOLS
        if defs[_public_name(name)]["annotations"]["readOnlyHint"]
    ]
    assert not offenders, f"write-gated tools marked readOnlyHint true: {sorted(offenders)}"


def test_read_only_tools_are_in_neither_write_set():
    # The reverse direction: a tool claiming readOnlyHint must not be gated as a
    # write anywhere, or the annotation is lying to the client.
    read_only = {d["name"] for d in _all_defs() if d["annotations"]["readOnlyHint"]}
    read_only_internal = {_internal_name(name) for name in read_only}
    assert not (read_only_internal & set(tool_catalog._EXECUTOR_REGISTRY))
    assert not (read_only_internal & tool_catalog._WRITE_GATED_TOOLS)


def test_destroying_tools_are_marked_destructive():
    offenders = [
        d["name"] for d in _all_defs()
        if (d["name"].startswith(("delete_", "remove_")) or d["name"] in _DESTRUCTIVE_BY_NAME_EXTRA)
        and not d["annotations"]["destructiveHint"]
    ]
    assert not offenders, f"destroying tools not marked destructiveHint: {sorted(offenders)}"


def test_read_only_tools_are_never_destructive():
    offenders = [
        d["name"] for d in _all_defs()
        if d["annotations"]["readOnlyHint"] and d["annotations"]["destructiveHint"]
    ]
    assert not offenders, f"tools claiming both readOnly and destructive: {sorted(offenders)}"


def test_open_world_is_exactly_the_blueprint_tools():
    open_world = {d["name"] for d in _all_defs() if d["annotations"]["openWorldHint"]}
    assert open_world == _OPEN_WORLD_EXPECTED, (
        "openWorldHint means the payload carries externally-authored content. "
        f"Expected {sorted(_OPEN_WORLD_EXPECTED)}, got {sorted(open_world)}"
    )


@pytest.mark.asyncio
async def test_tools_list_exposes_annotations_and_still_strips_cap(hass):
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

    access_key, _ = _make_access_key()
    access_key.announce_all_tools = True
    data = _make_data(access_key)
    res, _m, _r, _o = await tool_dispatch._dispatch_mcp(
        "tools/list", 1, {}, access_key, await prepare_mcp_hass(hass, data), data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    _cancel_sensor_flush(data)
    tools = res["result"]["tools"]
    assert tools, "expected a non-empty catalog"
    for tool in tools:
        assert "cap" not in tool, f"{tool['name']} leaked its gating cap to the client"
        assert "caps" not in tool, f"{tool['name']} leaked its gating caps to the client"
        assert "caps_any" not in tool, f"{tool['name']} leaked its any-of gating caps to the client"
        assert "requires" not in tool, f"{tool['name']} leaked its availability key to the client"
        assert "caps_when" not in tool, f"{tool['name']} leaked what each of its sources needs to the client"
        assert set(tool["annotations"]) == _HINT_KEYS


def test_catalog_payload_metrics_cover_representative_profiles_and_provider_wires():
    """Pin deterministic payload bytes for read, write, and announce-all access keys."""
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key

    read_only, _ = _make_access_key(cap_config_read="allow", cap_log_read="allow")
    read_only.cap_search = "allow"
    read_only.cap_registry_read = "allow"
    read_only.cap_diagnostics = "allow"

    write_capable, _ = _make_access_key(
        cap_config_read="allow", cap_log_read="allow", cap_automation_write="allow"
    )
    write_capable.cap_search = "allow"
    write_capable.cap_registry_read = "allow"
    write_capable.cap_diagnostics = "allow"
    write_capable.cap_helper_write = "allow"
    write_capable.cap_lovelace_write = "confirm"
    write_capable.cap_registry_write = "allow"
    write_capable.permissions = PermissionTree(
        domains={"light": PermissionNode(state="GREEN")}
    )

    announce_all, _ = _make_access_key()
    announce_all.announce_all_tools = True
    profiles = {
        "read_only": read_only,
        "write_capable": write_capable,
        "announce_all": announce_all,
    }
    metrics = {
        name: _catalog_payload_metrics(access_key, _make_data(access_key))
        for name, access_key in profiles.items()
    }
    # The pins measure the core catalog; an edition's tools show only to a key announcing all tools.
    edition_tools = len(EDITION.tool_defs)
    if edition_tools:
        announced = metrics.pop("announce_all")
        assert announced["tool_count"] == len(_static_defs()) == 178 + edition_tools
    if EDITION.hand_written_text:
        # The edition's own words in edit_automation and delete_automation, which the write-capable key sees.
        for name in ("canonical_bytes", "claude_bytes", "openai_bytes"):
            metrics["write_capable"][name] -= 2 * (len(EDITION.hand_written_text) - len(HAND_WRITTEN_REFUSED))
    assert metrics == {
        "read_only": {
            "tool_count": 57,
            "canonical_bytes": 73680,
            "claude_bytes": 68035,
            "openai_bytes": 69688,
        },
        "write_capable": {
            "tool_count": 103,
            "canonical_bytes": 145390,
            "claude_bytes": 134420,
            "openai_bytes": 137407,
        },
        **({} if edition_tools else {"announce_all": {
            "tool_count": 178,
            "canonical_bytes": 235649,
            "claude_bytes": 217017,
            "openai_bytes": 222179,
        }}),
    }
    if not edition_tools:
        assert metrics["announce_all"]["tool_count"] == len(_static_defs()) == 178
    assert tool_catalog.tool_catalog_counts()["total"] == 178 + edition_tools


def test_descriptions_name_only_tools_that_exist():
    """A tool-shaped word in a description is a call a model will try."""
    import re

    from custom_components.phoenix_mcp import const, skill_view

    defs = _all_defs()
    tools = {definition["name"] for definition in defs} | {definition["name"].split("__")[-1] for definition in defs}
    tools |= {"home_request", "load_tools"}
    # Prefixes the catalog's tool names use. Argument values and field names share
    # them, so those are named here rather than matched loosely.
    shaped = re.compile(
        r"\b((?:get|list|set|create|edit|delete|remove|search|find|describe|wait|watch|call|dry_run|compare"
        r"|recent|render|restore|validate|check|install|compile|clean|cancel|decode|analyze|scan|permit"
        r"|reconfigure|configure|reload|restart|send|patch|add|read)_[a-z_]+)\b"
    )
    fields: set[str] = set()

    def schema_words(node) -> list[str]:
        """Descriptions to scan; property names and enum values are arguments, not tools."""
        found = []
        if isinstance(node, dict):
            fields.update(key for key in (node.get("properties") or {}))
            fields.update(value for value in node.get("enum") or () if isinstance(value, str))
            if isinstance(node.get("const"), str):
                fields.add(node["const"])
            if isinstance(node.get("description"), str):
                found.append(node["description"])
            for value in node.values():
                found.extend(schema_words(value))
        elif isinstance(node, list):
            for value in node:
                found.extend(schema_words(value))
        return found

    sources = {definition["name"]: "\n".join(schema_words(definition)) for definition in defs}
    sources["skill"] = skill_view.PHOENIX_SKILL_MARKDOWN
    sources["orientation"] = const.ORIENTATION_GUIDANCE
    unknown: dict[str, set[str]] = {}
    for source, text in sources.items():
        for word in set(shaped.findall(text)) - tools - fields - _DESCRIBED_NON_TOOLS:
            unknown.setdefault(word, set()).add(source)
    assert not unknown, unknown


def test_arguments_the_skill_names_on_a_tool_exist_in_its_schema():
    """`dry_run: true` on `call_service` or `get_history` `mode: "summary"` is a call a model will try."""
    import re

    from custom_components.phoenix_mcp import skill_view

    schemas = {definition["name"]: definition["inputSchema"].get("properties") or {} for definition in _all_defs()}
    text = re.sub(r"\s+", " ", skill_view.PHOENIX_SKILL_MARKDOWN)
    named = re.findall(r"`([a-z_]+)(?:: [^`]*)?` on `([a-z_]+)`", text)
    named += [(argument, tool) for tool, argument in re.findall(r"`([a-z_]+)` `([a-z_]+): [^`]*`", text)]
    documented = [(argument, tool) for argument, tool in named if tool in schemas]
    assert documented
    missing = [(argument, tool) for argument, tool in documented if argument not in schemas[tool]]
    assert not missing, missing


def test_edit_helper_promises_a_recovery_id_only_for_template_helpers():
    """A storage-helper edit returns no recovery_id, and restore_configuration has no such family."""
    definition = next(d for d in _all_defs() if d["name"] == "edit_helper")
    assert "A verified Template helper edit includes a recovery_id." in definition["description"]
    assert "The verified result includes a recovery_id" not in definition["description"]


def test_every_public_parameter_has_a_description():
    """Every property at every schema depth must explain its public meaning."""
    from scripts.audit_mcp_catalog import missing_parameter_descriptions

    missing = [path for definition in _all_defs() for path in
               missing_parameter_descriptions(definition["inputSchema"], definition["name"])]
    assert not missing, f"public parameters without descriptions: {missing}"


def test_every_tool_capability_name_is_known():
    """A typo in either the single-cap or dual-cap form must fail closed in CI."""
    used = {
        cap
        for definition in _all_defs()
        for cap in tool_catalog._scopes_for_tool(definition) + tool_catalog._tool_any_caps(definition)
    }
    from custom_components.phoenix_mcp.edition import ALL_CAPABILITY_NAMES

    assert used <= set(ALL_CAPABILITY_NAMES)


def _esphome_set_up(hass) -> None:
    """Give the home a configured ESPHome entry; the integration itself cannot load in the test venv (no bleak_esphome)."""
    from pytest_homeassistant.common import MockConfigEntry

    MockConfigEntry(domain="esphome", title="Porch node").add_to_hass(hass)


def _cancel_sensor_flush(data) -> None:
    """Drop the sensor write a counted request scheduled, so no timer outlives the test."""
    if data.sensor_flush_cancel is not None:
        data.sensor_flush_cancel()
        data.sensor_flush_cancel = None


def test_requires_key_values_are_known():
    """A typo in a "requires" value would silently announce a tool unconditionally."""
    values = {d["requires"] for d in _all_defs() if "requires" in d}
    assert values <= {"esphome", "esphome_builder"}, f"unknown requires values: {sorted(values)}"


@pytest.mark.parametrize(
    ("integration", "builder"),
    [(False, False), (True, False), (True, True)],
)
@pytest.mark.asyncio
async def test_announcement_mirrors_agree_across_esphome_availability(hass, integration, builder):
    """tools/list, the Agent Chat tool list, and the gate map must never disagree.

    The three are separate implementations of the same rule, so a change to one
    can silently diverge: an agent would be handed a tool that get_capability_summary
    calls unavailable, or vice versa.
    """
    from unittest.mock import patch

    from custom_components.phoenix_mcp import tool_catalog
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

    access_key, _ = _make_access_key()
    # Grant every cap the ESPHome tools gate on, so this test varies only the
    # availability dimension it is about.
    access_key.cap_esphome_yaml = "allow"
    access_key.cap_esphome_flash = "allow"
    access_key.cap_diagnostics = "allow"
    data = _make_data(access_key)
    data.hass = await prepare_mcp_hass(hass, data)
    if integration:
        _esphome_set_up(hass)
    assert bool(hass.config_entries.async_entries("esphome")) is integration
    dashboard = object() if builder else None

    with patch("custom_components.phoenix_mcp.tools.esphome._esphome_dashboard", return_value=dashboard):
        res, _m, _r, _o = await tool_dispatch._dispatch_mcp(
            "tools/list", 1, {}, access_key, hass, data, "127.0.0.1",
            base_url="http://homeassistant.local",
        )
        announced = {t["name"] for t in res["result"]["tools"]}
        agent_names = {t["name"] for t in tool_catalog.build_mcp_tool_list(access_key, data)}
        gate_map = system_tools._tool_gate_map(access_key, data, hass)
    _cancel_sensor_flush(data)

    assert announced == agent_names, "tools/list and the Agent Chat list diverged"

    # An edition's Builder tools need the edition's own capability, which this key does not hold.
    edition_tools = {d["name"] for d in EDITION.tool_defs}
    builder_tools = {d["name"] for d in _all_defs() if d.get("requires") == "esphome_builder"} - edition_tools
    esphome_tools = {d["name"] for d in _all_defs() if d.get("requires") == "esphome"}

    if builder:
        assert builder_tools <= announced
    else:
        assert not (builder_tools & announced)
        assert builder_tools <= set(gate_map["unavailable"])
        reason_of = {tool: group["reason"] for group in gate_map["unavailable_reasons"] for tool in group["tools"]}
        for name in builder_tools:
            assert "Device Builder" in reason_of[name]
        # Tool names are values only, so no key can read like a credential and be masked.
        assert all(set(group) == {"reason", "tools"} for group in gate_map["unavailable_reasons"])

    if integration or builder:
        assert esphome_tools <= announced
    else:
        assert not (esphome_tools & announced)
        assert esphome_tools <= set(gate_map["unavailable"])

    bucketed = set(gate_map["usable"]) | set(gate_map["needs_approval"])
    assert not (bucketed & (builder_tools if not builder else set())), (
        "a hidden tool must never be bucketed as usable"
    )


async def test_esphome_persona_fits_the_provider_tool_cap(hass):
    """An ESPHome persona key with write scope stays within the tools-array cap.

    OpenAI, Groq, Mistral and Z.ai refuse a turn above AGENT_CHAT_MAX_TOOLS_PER_REQUEST,
    and every ESPHome tool lands in this persona's list once the Device Builder is
    present. A new ESPHome tool that pushes it over would make the persona built
    for ESPHome work unusable on those providers.
    """
    from unittest.mock import patch

    from custom_components.phoenix_mcp.personas import get_persona_caps
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

    access_key, _ = _make_access_key()
    for cap, mode in (get_persona_caps(const.PERSONA_ESPHOME) or {}).items():
        setattr(access_key, cap, mode)
    access_key.permissions = PermissionTree(domains={"light": PermissionNode(state="GREEN")})
    data = _make_data(access_key)
    data.hass = await prepare_mcp_hass(hass, data)
    _esphome_set_up(hass)
    with patch("custom_components.phoenix_mcp.tools.esphome._esphome_dashboard", return_value=object()):
        names = {t["name"] for t in tool_catalog.build_mcp_tool_list(access_key, data)}
    assert {"get_esphome_history", "analyze_esphome_memory", "check_esphome_connectivity"} <= names
    assert len(names) <= provider_constants.AGENT_CHAT_MAX_TOOLS_PER_REQUEST


@pytest.mark.parametrize("surface", ["chat", "voice"])
async def test_the_largest_catalog_loads_within_every_capped_provider(hass, surface):
    """Tool-level loading must leave room for any one deferred group under the smallest cap.

    The worst case grants every capability and satisfies every system
    requirement. Past this bound a capped provider could not load some group
    whole, and if the starting set alone outgrew the cap every turn would be
    refused, so a new tool must join a deferred group or leave room.
    """
    from unittest.mock import patch

    from custom_components.phoenix_mcp.tool_loading import ToolLoader
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

    from custom_components.phoenix_mcp.edition import EDITION_CAPABILITY_NAMES

    access_key, _ = _make_access_key()
    for cap in const.CAPABILITY_NAMES:
        setattr(access_key, cap, const.CAP_ALLOW)
    # The edition's own tools count too: the Pro build runs this with every Pro capability granted.
    for cap in EDITION_CAPABILITY_NAMES:
        access_key.set_cap_mode(cap, const.CAP_CONFIRM)
    access_key.permissions = PermissionTree(domains={"light": PermissionNode(state="GREEN")})
    data = _make_data(access_key)
    data.hass = await prepare_mcp_hass(hass, data)
    with patch.object(tool_catalog, "_requires_satisfied", return_value=True):
        catalog = tool_catalog.build_agent_tool_list(access_key, data, surface)
    limit = min(d.max_tools for d in llm_accounts.PROVIDER_DEFINITIONS.values() if d.max_tools)
    loader = ToolLoader(catalog, limit)

    assert len(catalog) > limit, "the worst case no longer needs loading; this bound is then vacuous"
    assert {tool["name"] for tool in catalog}.isdisjoint({provider_constants.AGENT_CHAT_LOAD_TOOLS_NAME})
    assert set(loader.groups) == set(provider_constants.AGENT_CHAT_TOOL_GROUPS)
    assert max(len(names) for names in loader.groups.values()) <= loader.capacity
    # Every tool is core or grouped: a new tool that matches no group would sit in every
    # request's starting set, so it must be given a group (or join the core) deliberately.
    assert {tool["name"] for tool in loader.starting} <= set(provider_constants.AGENT_CHAT_CORE_TOOLS)


# ---------------------------------------------------------------------------
# Dispatch registry invariants.
#
# The registry is a dict, so "every published tool is reachable" and "nothing
# unreachable is published" can both be asserted directly.
# ---------------------------------------------------------------------------


def test_dispatch_registry_matches_the_def_lists_both_ways():
    published = {_internal_name(name) for name in _by_name()}
    registered = set(tool_catalog._TOOL_HANDLERS)
    assert published - registered == set(), "published but not dispatchable"
    assert registered - published == set(), "dispatchable but not published"


def test_dispatch_registry_covers_the_reported_tool_count():
    # tool_catalog_counts is the single source of truth for the tool count
    # (docs and the admin info endpoint both read it).
    counts = tool_catalog.tool_catalog_counts()
    assert len(tool_catalog._TOOL_HANDLERS) == counts["total"]


def test_every_registered_handler_is_a_coroutine_function():
    # CO_COROUTINE off the code object, matching how _register_tool reads arity:
    # asyncio.iscoroutinefunction is deprecated and inspect.signature can
    # evaluate annotations eagerly on Python 3.14.
    co_coroutine = 0x80
    bad = [
        name for name, (handler, _w, _b) in tool_catalog._TOOL_HANDLERS.items()
        if not handler.__code__.co_flags & co_coroutine
    ]
    assert bad == []


def test_registered_context_params_are_real_handler_parameters():
    """_register_tool infers context from the code object; keep that honest.

    A handler that names a context param it does not actually accept, or a
    binding whose kwarg the handler cannot take, fails at call time on a tool
    nobody may exercise until production.
    """
    for name, (handler, wanted, bound) in tool_catalog._TOOL_HANDLERS.items():
        code = handler.__code__
        accepted = set(code.co_varnames[: code.co_argcount + code.co_kwonlyargcount])
        assert set(wanted) <= accepted, name
        assert set(bound) <= accepted, name
        # args/access key/hass are passed positionally by _call_tool.
        assert code.co_argcount >= 3, name


def test_duplicate_registration_is_refused():
    with pytest.raises(ValueError, match="duplicate tool registration"):
        tool_catalog._register_tool("get_state", history_tools._tool_get_state)


# The five targeting parameters the native Hass* tools share. They are the only
# way those tools select what to act on, and getting one wrong is not reported as
# a bad argument: an unusable value is coerced away, and a call left with no
# usable selector resolves to nothing and returns the same refusal as a denial.
_NATIVE_TARGET_PARAMS = ("name", "area", "floor", "domain", "device_class")

# (tool, param) pairs that share a targeting parameter's NAME while meaning
# something else, so they carry their own wording on purpose. HassVacuumCleanArea
# is the only one: its `area` is the room the vacuum is sent to clean, passed to
# the service as cleaning_area_id rather than scoping which entities are acted
# on, and its `name` is optional (omitting it uses every capable vacuum), so the
# at-least-one-selector rule in the shared text would be wrong there.
_NOT_A_TARGETING_SELECTOR = {
    (_NATIVE_TOOL_NAMES["HassVacuumCleanArea"], "area"),
    (_NATIVE_TOOL_NAMES["HassVacuumCleanArea"], "name"),
}

_NATIVE_TARGET_REQUIREMENTS = {
    _NATIVE_TOOL_NAMES["HassTurnOn"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassTurnOff"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassLightSet"]: {"name", "area", "floor", "domain"},
    _NATIVE_TOOL_NAMES["HassFanSetSpeed"]: {"name", "area", "floor", "domain"},
    _NATIVE_TOOL_NAMES["HassClimateSetTemperature"]: {"name", "area", "floor"},
    _NATIVE_TOOL_NAMES["HassSetPosition"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassSetVolume"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassSetVolumeRelative"]: {"name", "area", "floor"},
    _NATIVE_TOOL_NAMES["HassMediaPause"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassMediaUnpause"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassMediaNext"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassMediaPrevious"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassMediaSearchAndPlay"]: {"name", "area", "floor"},
    _NATIVE_TOOL_NAMES["HassMediaPlayerMute"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassMediaPlayerUnmute"]: {"name", "area", "floor", "domain", "device_class"},
    _NATIVE_TOOL_NAMES["HassVacuumStart"]: {"name", "area", "floor", "domain"},
    _NATIVE_TOOL_NAMES["HassVacuumReturnToBase"]: {"name", "area", "floor", "domain"},
    _NATIVE_TOOL_NAMES["HassStopMoving"]: {"name", "area", "floor", "domain", "device_class"},
}


def _required_any_of_sets(schema: dict) -> list[set[str]]:
    clauses = [schema, *schema.get("allOf", [])]
    return [
        {required for option in clause.get("anyOf", []) for required in option.get("required", [])}
        for clause in clauses
        if "anyOf" in clause
    ]


def test_every_targeted_native_action_schema_requires_a_caller_target():
    by_name = {tool["name"]: tool for tool in tool_defs._NATIVE_TOOL_DEFS}
    for tool_name, selectors in _NATIVE_TARGET_REQUIREMENTS.items():
        assert selectors in _required_any_of_sets(by_name[tool_name]["inputSchema"])


def test_native_action_schemas_require_their_operation_values():
    by_name = {tool["name"]: tool for tool in tool_defs._NATIVE_TOOL_DEFS}
    required = {
        _NATIVE_TOOL_NAMES["HassFanSetSpeed"]: "percentage",
        _NATIVE_TOOL_NAMES["HassClimateSetTemperature"]: "temperature",
        _NATIVE_TOOL_NAMES["HassSetPosition"]: "position",
        _NATIVE_TOOL_NAMES["HassSetVolume"]: "volume_level",
        _NATIVE_TOOL_NAMES["HassSetVolumeRelative"]: "volume_step",
        _NATIVE_TOOL_NAMES["HassMediaSearchAndPlay"]: "search_query",
    }
    for tool_name, argument in required.items():
        assert argument in by_name[tool_name]["inputSchema"].get("required", [])
    light_schema = by_name[_NATIVE_TOOL_NAMES["HassLightSet"]]["inputSchema"]
    assert {"brightness", "color", "temperature"} in _required_any_of_sets(light_schema)


def test_native_targeting_params_are_documented():
    """A native tool must not ship a bare targeting selector.

    HA's intent slot schemas carry a type per field and no prose, so a def copied
    from one tells a model nothing about the field's shape or that at least one
    selector is needed. Descriptions are therefore required.
    """
    undocumented = [
        (tool_def["name"], param)
        for tool_def in tool_defs._NATIVE_TOOL_DEFS
        for param, schema in tool_def["inputSchema"].get("properties", {}).items()
        if param in _NATIVE_TARGET_PARAMS and not schema.get("description", "").strip()
    ]
    assert not undocumented, f"native targeting params with no description: {undocumented}"


def test_native_targeting_descriptions_have_one_definition_each():
    """One wording per parameter, so the copies cannot drift apart.

    Asserts the result rather than the mechanism (shared module constants), so it
    still holds if they are inlined. domain is exempt: its enum-constrained variant
    drops the worked example, which would name a domain the enum does not accept.
    """
    for param in ("name", "area", "floor", "device_class"):
        wordings = {
            tool_def["inputSchema"]["properties"][param]["description"]
            for tool_def in tool_defs._NATIVE_TOOL_DEFS
            if param in tool_def["inputSchema"].get("properties", {})
            and (tool_def["name"], param) not in _NOT_A_TARGETING_SELECTOR
        }
        assert len(wordings) <= 1, f"{param} has {len(wordings)} different descriptions"


def test_the_not_a_targeting_selector_exemptions_are_all_live():
    """The exemption list must not outlive the tools or parameters it names.

    A stale entry silently re-opens the drift it was written to allow: the shared
    wording could diverge on a tool nobody is exempting any more.
    """
    by_name = {t["name"]: t for t in tool_defs._NATIVE_TOOL_DEFS}
    for tool_name, param in _NOT_A_TARGETING_SELECTOR:
        assert tool_name in by_name, f"exemption names a tool that no longer exists: {tool_name}"
        props = by_name[tool_name]["inputSchema"].get("properties", {})
        assert param in props, f"exemption names a parameter {tool_name} no longer has: {param}"


def test_every_published_parameter_declares_a_type():
    """No tool parameter may be left without a declared type.

    Not a style rule: a property with no "type" is not read as "any" by every
    client. A client may serialize an object argument into a JSON STRING when the
    schema declares nothing, which for a tool that writes structured config is
    silent corruption (a string lands where a mapping belongs and the write
    reports success).

    An enum or a oneOf/anyOf/allOf/$ref counts as a declaration. A parameter that
    genuinely accepts any JSON must SAY so with a type union, not by omission.
    """
    untyped = [
        f"{d['name']}.{param}"
        for d in _all_defs()
        for param, spec in (d.get("inputSchema", {}).get("properties") or {}).items()
        if isinstance(spec, dict)
        and not any(k in spec for k in ("type", "enum", "oneOf", "anyOf", "allOf", "$ref"))
    ]
    assert untyped == [], f"parameters with no declared type: {untyped}"


def _handler_calls_gate(fn) -> bool:
    """True when a handler calls a capability gate or its centralized wrapper."""
    source = inspect.getsource(fn)
    try:
        tree = ast.parse(source)
    except SyntaxError as err:  # a nested or replaced handler: name it, so the leak can be traced
        raise AssertionError(
            f"handler {fn.__module__}.{fn.__qualname__} from {fn.__code__.co_filename}:"
            f"{fn.__code__.co_firstlineno} does not parse as a top-level function: {err}") from err
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name in (
                "_gate",
                "_helper_rule_approval_gate",
                "_integration_gate",
                "_pending_or_inline",
                "_tool_restore_energy_configuration",
                "_tool_restore_file_configuration",
                "_tool_restore_blueprint_configuration",
                "_tool_restore_dashboard_layout",
                "_tool_restore_dashboard_registry",
                # The shared radio writes dispatch to the protocol handler that gates.
                "_scan_zigbee",
                "_scan_matter",
                "_reinterview_zigbee",
                "_reinterview_matter",
                "_zwave_device_write",
                "_scan_zwave",
            ):
                return True
    return False


def test_executor_registry_is_an_exact_proxy_for_gating():
    """For a cap-tied tool, "registers an executor" must mean "actually gates".

    _tool_gate_map buckets a Confirm-cap tool as needs_approval only when it is in
    _EXECUTOR_REGISTRY, because a cap-tied READ never calls _gate and would
    otherwise be reported as queueing for approval. That substitution is sound only
    while the two sets agree, so both directions are pinned: a gating tool with no
    executor could never be applied after approval, and a non-gating tool with one
    would misreport a read as approval-gated.

    Scoped to cap-tied tools: HassTurnOn/HassTurnOff gate through a helper, and
    call_service_rule_approved is the guardrail sentinel executor that _call_tool never
    dispatches; none of the three is cap-tied.
    """
    capped = {
        _internal_name(d["name"])
        for d in _all_defs()
        if tool_catalog._scopes_for_tool(d) + tool_catalog._tool_any_caps(d)
    }
    executors = set(tool_catalog._EXECUTOR_REGISTRY)
    gating = {
        name for name, (fn, _pos, _kw) in tool_catalog._TOOL_HANDLERS.items()
        if _handler_calls_gate(fn)
    }
    assert sorted(capped & executors) == sorted(capped & gating)


def test_cap_tied_reads_are_not_reported_as_needing_approval():
    """A Confirm cap must not gate a read.

    Asserts the behaviour rather than the predicate, so a refactor that keeps the
    sets aligned but changes the bucketing still fails here.
    """
    access_key = AccessKeyRecord(
        id="t1", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
        **{cap: "confirm" for cap in const.CAPABILITY_NAMES},
    )
    gate_map = system_tools._tool_gate_map(access_key, SimpleNamespace(), None)
    for read_tool in ("get_automation", "get_script", "get_dashboard_config", "get_yaml_config"):
        assert read_tool not in gate_map["needs_approval"], read_tool
        assert read_tool in gate_map["usable"], read_tool
    # The matching WRITES, on the same caps, must still be reported as gating.
    for write_tool in ("edit_automation", "edit_script", "set_dashboard_config", "patch_dashboard"):
        assert write_tool in gate_map["needs_approval"], write_tool


def test_list_integrations_is_visible_with_either_integration_capability():
    """The shared discovery read uses OR semantics, never accidental dual-cap AND."""
    base = dict(
        id="t1", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(),
    )
    definition = next(d for d in _all_defs() if d["name"] == "list_integrations")
    for granted in ("cap_integration_write", "cap_integration_reconfigure"):
        access_key = AccessKeyRecord(**base, **{granted: "allow"})
        assert tool_catalog._tool_is_announced(definition, access_key, False, None)
    denied = AccessKeyRecord(**base)
    assert not tool_catalog._tool_is_announced(definition, denied, False, None)


def test_recognize_intent_is_visible_with_search_or_config_read():
    """Sentence diagnostics use OR semantics and never require both read caps."""
    base = dict(
        id="t1", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(),
    )
    definition = next(d for d in _all_defs() if d["name"] == "recognize_intent")
    for granted in ("cap_search", "cap_config_read"):
        access_key = AccessKeyRecord(**base, **{granted: "allow"})
        assert tool_catalog._tool_is_announced(definition, access_key, False, None)
    denied = AccessKeyRecord(**base)
    assert not tool_catalog._tool_is_announced(definition, denied, False, None)
    assert "recognize_intent" not in tool_catalog._EXECUTOR_REGISTRY
    assert definition["annotations"]["readOnlyHint"] is True
    assert "agent_id" not in definition["inputSchema"]["properties"]


def test_set_questions_are_steered_to_one_summary_call():
    """The load-bearing wording that turns a set question into one get_history call.

    Live, models listed every matching entity before summarizing until the tool
    they start with said to skip that listing; both halves of the route stay pinned.
    """
    defs = {definition["name"]: definition for definition in _all_defs()}
    search = defs["search_entities"]["description"]
    assert "skip this listing" in search and "these filters as select" in search
    history = defs["get_history"]
    assert "select may name them by search_entities filters" in history["description"]
    assert set(history["inputSchema"]["properties"]["select"]["properties"]) == {
        "query", "domain", "device_class", "integration", "radio", "power", "area", "include_diagnostic"}


def _announcement_key(*, tree: PermissionTree | None = None, pass_through: bool = False, **caps) -> AccessKeyRecord:
    """An access key with only the given capabilities and permission tree."""
    return AccessKeyRecord(
        id="t1", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=tree or PermissionTree(), pass_through=pass_through, **caps,
    )


def _announced(name: str, access_key: AccessKeyRecord) -> bool:
    """tools/list's decision for one tool, with write scope computed as tools/list computes it."""
    from custom_components.phoenix_mcp.capability import access_key_has_write_scope

    return tool_catalog._tool_is_announced(_by_name()[name], access_key, access_key_has_write_scope(access_key), None)


@pytest.mark.parametrize("level", ["domains", "devices", "entities"])
@pytest.mark.parametrize(("state", "listed"), [("YELLOW", False), ("GREEN", True)])
def test_control_tools_are_listed_only_for_a_key_with_a_green_grant(level, state, listed):
    """A read-only key is not offered call_service or a control tool, at any level of its tree."""
    tree = PermissionTree(**{level: {"light.desk" if level == "entities" else "light": PermissionNode(state=state)}})
    access_key = _announcement_key(tree=tree, cap_physical_control="allow")
    assert _announced("call_service", access_key) is listed
    assert _announced(_public_name("HassTurnOn"), access_key) is listed


async def _summary_tools(access_key: AccessKeyRecord) -> dict:
    """The tools section get_capability_summary returns for this access key."""
    import json

    content, outcome, _ = await system_tools._tool_get_capability_summary({}, access_key, None, SimpleNamespace())
    assert outcome == "allowed"
    return json.loads(content["content"][0]["text"])["tools"]


async def test_firmware_install_is_announced_only_with_both_esphome_capabilities():
    """Installing needs the flash and the authoring capability; either one denied hides the tool."""
    name = "install_esphome_firmware"
    both = _announcement_key(cap_esphome_flash="allow", cap_esphome_yaml="allow")
    assert _announced(name, both)
    assert name in (await _summary_tools(both))["usable"]
    for denied in ("cap_esphome_flash", "cap_esphome_yaml"):
        access_key = _announcement_key(**{"cap_esphome_flash": "allow", "cap_esphome_yaml": "allow", denied: "deny"})
        assert not _announced(name, access_key), denied
        assert name in (await _summary_tools(access_key))["unavailable"], denied


_POSITION_TOOLS = [_public_name("HassSetPosition"), _public_name("HassStopMoving")]
_GREEN_COVERS = PermissionTree(domains={"cover": PermissionNode(state="GREEN")})


@pytest.mark.parametrize(("profile", "access_key", "announced"), [
    ("physical denied", _announcement_key(tree=_GREEN_COVERS, cap_physical_control="deny"), False),
    ("no write scope", _announcement_key(cap_physical_control="allow"), False),
    ("GREEN grant", _announcement_key(tree=_GREEN_COVERS, cap_physical_control="allow"), True),
    ("pass-through", _announcement_key(pass_through=True, cap_physical_control="allow"), True),
])
async def test_position_and_stop_tools_need_physical_control_and_write_scope(profile, access_key, announced):
    """Set-position and stop-moving are announced only with cap_physical_control and write scope together."""
    tools = await _summary_tools(access_key)
    for name in _POSITION_TOOLS:
        assert _announced(name, access_key) is announced, (profile, name)
        assert (name in tools["usable"]) is announced, (profile, name)
        assert (name in tools["unavailable"]) is not announced, (profile, name)


@pytest.mark.parametrize(("mode", "announced"), [("allow", True), ("deny", False)])
async def test_broadcast_is_announced_by_its_capability_without_write_scope(mode, announced):
    """Broadcast follows cap_broadcast alone; an access key with no write scope still sees it when allowed."""
    name = _public_name("HassBroadcast")
    access_key = _announcement_key(cap_broadcast=mode)
    tools = await _summary_tools(access_key)
    assert _announced(name, access_key) is announced
    assert (name in tools["usable"]) is announced
    assert (name in tools["unavailable"]) is not announced


_RESULT_SIZE_META = {"anthropic/maxResultSizeChars": tool_catalog.LARGE_RESULT_MAX_CHARS}


async def _wire_tools(hass, access_key) -> list[dict]:
    """The tools/list result an MCP client receives for this key."""
    from tests.runtime_fixtures import make_mcp_data as _make_data, prepare_mcp_hass

    data = _make_data(access_key)
    res, _m, _r, _o = await tool_dispatch._dispatch_mcp(
        "tools/list", 1, {}, access_key, await prepare_mcp_hass(hass, data), data, "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    _cancel_sensor_flush(data)
    return res["result"]["tools"]


def test_large_result_tools_are_reads_of_this_catalog_and_their_size_covers_the_budget():
    """The declared size must hold a full page and its stale-list notices, within what a client accepts."""
    defs = {d["name"]: d for d in _all_defs()}
    assert tool_catalog.LARGE_RESULT_TOOLS <= set(defs)
    for name in tool_catalog.LARGE_RESULT_TOOLS:
        assert defs[name]["annotations"]["readOnlyHint"] is True, name
    notices = len(tool_dispatch._STALE_TOOLS_ADVISORY) + len(tool_dispatch._STALE_CATALOG_ADVISORY)
    assert const.TOOL_RESULT_MAX_BYTES + notices <= tool_catalog.LARGE_RESULT_MAX_CHARS <= 500_000


async def test_tools_list_declares_the_result_size_only_on_large_result_tools(hass):
    """A large page stays inline in a client that files results over its default size; no other tool changes."""
    from tests.runtime_fixtures import make_mcp_access_key as _make_access_key

    access_key, _ = _make_access_key()
    access_key.announce_all_tools = True
    tools = await _wire_tools(hass, access_key)
    by_name = {tool["name"]: tool for tool in tools}
    assert tool_catalog.LARGE_RESULT_TOOLS <= set(by_name)
    for tool in tools:
        if tool["name"] in tool_catalog.LARGE_RESULT_TOOLS:
            assert tool["_meta"] == _RESULT_SIZE_META, tool["name"]
        else:
            assert "_meta" not in tool, tool["name"]
    # The shared definitions are copied, never stamped.
    assert not any("_meta" in d for d in _all_defs())


async def test_the_result_size_survives_gating_and_matches_the_internal_catalog(hass):
    """A gated key's announced large tools keep the hint; otherwise tools/list equals Phoenix's own tool list.

    Phoenix's own surfaces keep every result inline, so they get the same definitions without the hint.
    """
    from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key

    access_key, _ = _make_access_key(cap_config_read="allow", cap_log_read="allow")
    access_key.cap_search = "allow"
    wire = {tool["name"]: tool for tool in await _wire_tools(hass, access_key)}
    large = tool_catalog.LARGE_RESULT_TOOLS & set(wire)
    assert "search_entities" in large and large != tool_catalog.LARGE_RESULT_TOOLS
    assert all(wire[name]["_meta"] == _RESULT_SIZE_META for name in large)

    data = _make_data(access_key)
    data.hass = hass
    internal = {tool["name"]: tool for tool in tool_catalog.build_agent_tool_list(access_key, data, "voice")}
    assert set(internal) == set(wire)
    assert not any("_meta" in tool for tool in internal.values())
    assert {name: {k: v for k, v in tool.items() if k != "_meta"} for name, tool in wire.items()} == internal
