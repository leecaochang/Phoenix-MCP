"""The published tool catalog: capability gates, fingerprint and handler registries."""

from __future__ import annotations

from copy import deepcopy
from types import MappingProxyType
from typing import Any, cast

from homeassistant.core import HomeAssistant

from .access_key_store import AccessKeyRecord, is_health
from .const import (
    CALL_SERVICE_NO_TARGET_CAPS, CAP_DENY, HEALTH_SECURITY_FIX_TOOL, HOME_COMPANION_TOOLS, RULE_APPROVED_EXECUTOR,
)
from .health.agent import finding_tool, security_fix_tool
from .health.fixes import HEALTH_TOOLS
from .data import PhoenixData
from .helpers import content_hash
from .capability import access_key_has_write_scope, effective_cap
from .home_companion import is_companion, internal_turn, wrapper_tool
from .household_authority import household_tool_access
from .tool_defs import (
    _ENTITY_TOOL_DEFS, _NATIVE_TOOL_DEFS, _NATIVE_TOOL_NAMES, _NATIVE_TOOL_PUBLIC_TO_INTERNAL,
    _SYSTEM_TOOL_DEFS, _TOOL_ANNOTATIONS,
)
from .tools.discovery import _requires_satisfied


# Stamped onto the defs at import: a tool added without an annotation raises
# KeyError here rather than shipping with the spec's unsafe defaults.
for _def in (*_ENTITY_TOOL_DEFS, *_NATIVE_TOOL_DEFS, *_SYSTEM_TOOL_DEFS):
    _def["annotations"] = _TOOL_ANNOTATIONS[_def["name"]]
del _def


def _catalog_fingerprint() -> str:
    """Hash every tool name and inputSchema this build defines."""
    catalog = [
        (d["name"], d.get("inputSchema"))
        for d in (*_ENTITY_TOOL_DEFS, *_NATIVE_TOOL_DEFS, *_SYSTEM_TOOL_DEFS)
    ]
    return content_hash(sorted(catalog, key=lambda row: row[0]))[:16]


_TOOL_CATALOG_FINGERPRINT = _catalog_fingerprint()


def tool_catalog_counts() -> dict[str, int]:
    """Return the tool counts from the registry, the one definition.

    Native means HA's domain-prefixed tool names; additional is everything else.
    """
    names = {
        d["name"]
        for d in (*_ENTITY_TOOL_DEFS, *_NATIVE_TOOL_DEFS, *_SYSTEM_TOOL_DEFS)
    }
    native = names & set(_NATIVE_TOOL_NAMES.values())
    return {"total": len(names), "native": len(native), "additional": len(names - native)}


# Keys of a tool definition that say what it needs; no client ever receives them.
GATING_FIELDS = frozenset({"cap", "caps", "caps_any", "caps_when", "requires"})

# Tools that fill one result with rows up to TOOL_RESULT_MAX_BYTES and name or page the
# rest. Their text is at most that many characters, since the budget counts it escaped.
LARGE_RESULT_TOOLS = frozenset({
    "get_automation_traces", "get_calendar_events", "get_history", "get_logbook", "get_notifications",
    "get_relationships", "get_statistics", "get_todo_items", "get_yaml_config", "list_automations",
    "list_devices", "list_files", "list_helpers", "list_integrations", "list_scenes", "list_scripts",
    "search_entities", "search_statistics",
})
# Claude Code moves a result over 50,000 characters into a file unless the tool declares a
# larger size. This covers the budget above with room for the stale-list notices appended to
# it; a full result that also carries changed operator notes, once, may still be filed.
LARGE_RESULT_MAX_CHARS = 65_536
_LARGE_RESULT_META = MappingProxyType({"anthropic/maxResultSizeChars": LARGE_RESULT_MAX_CHARS})


def client_tool_definition(tool_def: dict) -> dict:
    """A tool definition as an MCP client receives it: gating keys removed, result size declared.

    The size hint concerns only how a client shows a result, so Phoenix's own surfaces,
    which keep every result inline, are not sent it.
    """
    out = {k: v for k, v in tool_def.items() if k not in GATING_FIELDS}
    if tool_def["name"] in LARGE_RESULT_TOOLS:
        out["_meta"] = {**(tool_def.get("_meta") or {}), **_LARGE_RESULT_META}
    return out


# Tools that perform writes/actions. They are announced in tools/list only when
# the access key has write scope (any GREEN grant or pass_through). Cap-tied tools
# (those with a "cap", "caps" or "caps_any" key) gate on their capability, and a
# tool that is both needs both; all remaining tools (reads, GetDateTime, get_approval_status) are
# always announced. The announce_all_tools access key flag overrides this gating
# entirely.
_WRITE_GATED_TOOLS = frozenset({
    "call_service", "set_todo_item",
    "HassTurnOn", "HassTurnOff", "HassLightSet", "HassFanSetSpeed",
    "HassClimateSetTemperature", "HassSetPosition", "HassSetVolume",
    "HassSetVolumeRelative", "HassMediaPause", "HassMediaUnpause",
    "HassMediaNext", "HassMediaPrevious", "HassMediaSearchAndPlay",
    "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassCancelAllTimers",
    "HassStopMoving",
    "HassVacuumStart", "HassVacuumReturnToBase", "HassVacuumCleanArea",
})


def _scopes_for_tool(tool_def: dict) -> tuple[str, ...]:
    """The capabilities a tool requires, every one of them: its per-tool scopes."""
    caps = tool_def.get("caps")
    if isinstance(caps, (list, tuple)):
        return tuple(cap for cap in caps if isinstance(cap, str))
    cap = tool_def.get("cap")
    return (cap,) if isinstance(cap, str) else ()


def _tool_any_caps(tool_def: dict) -> tuple[str, ...]:
    """Return capabilities for which any non-Deny grant makes a tool visible."""
    caps = tool_def.get("caps_any")
    if isinstance(caps, (list, tuple)):
        return tuple(cap for cap in caps if isinstance(cap, str))
    return ()


def _write_gate_open(internal_name: str, access_key: AccessKeyRecord, has_write: bool) -> bool:
    """Whether a write-gated tool can do anything for this access key."""
    return has_write or (internal_name == "call_service" and any(
        effective_cap(access_key, cap) != CAP_DENY for cap in CALL_SERVICE_NO_TARGET_CAPS
    ))


def _tool_is_announced(
    tool_def: dict, access_key: AccessKeyRecord, has_write: bool, hass: HomeAssistant
) -> bool:
    """Return whether a tool appears in tools/list for this access key.
    Cap-tied tools gate on the cap, write tools on write scope, ``requires`` on its system
    surface; the rest always show. The caller applies announce_all_tools. _tool_gate_map
    decides independently, so change both together.
    """
    caps = _scopes_for_tool(tool_def)
    any_caps = _tool_any_caps(tool_def)
    if any(effective_cap(access_key, cap) == CAP_DENY for cap in caps):
        return False
    if any_caps and all(effective_cap(access_key, cap) == CAP_DENY for cap in any_caps):
        return False
    internal_name = _NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(
        tool_def["name"], tool_def["name"]
    )
    # A write tool that also names a capability needs both, so a whole-tool
    # physical gate never announces a tool the key has no target for.
    if internal_name in _WRITE_GATED_TOOLS and not _write_gate_open(
        internal_name, access_key, has_write
    ):
        return False
    return _requires_satisfied(tool_def, hass)


# Executor registry for the admin-approval gate. When an admin approves a pending
# request, the approve handler looks up the saved tool_name here and invokes the
# corresponding _execute_X function with the saved args.
_EXECUTOR_REGISTRY: dict[str, Any] = {}


# A Home Companion request runs the agent loop, which dispatches its own tool calls,
# so the dispatcher reaches that turn through this slot instead of importing it.
_COMPANION_TURN: list[Any] = []


def _register_companion_turn(fn: Any) -> None:
    """Record the function that runs a home_request. Called once at module import."""
    _COMPANION_TURN[:] = [fn]


async def run_companion_turn(arguments: dict, access_key: Any, hass: HomeAssistant, data: Any) -> tuple:
    """Run a home_request through the registered companion turn."""
    return await _COMPANION_TURN[0](arguments, access_key, hass, data)


# The Health-only security repair runs approval and revocation code that reaches back into the agent
# loop, so the dispatcher reaches it through this slot as well.
_SECURITY_FIX: list[Any] = []


def _register_security_fix(fn: Any) -> None:
    """Record the function that queues a Health security repair. Called once at module import."""
    _SECURITY_FIX[:] = [fn]


async def run_security_fix(arguments: dict, access_key: Any, hass: HomeAssistant, data: Any,
                           request_id: str, client_ip: str | None) -> tuple:
    """Queue a Health security repair through the registered handler."""
    return await _SECURITY_FIX[0](arguments, access_key, hass, data, request_id, client_ip)


# Approved executors with no published tool: the Confirm guardrail re-run and the Health-only repair.
_EXECUTORS_WITHOUT_TOOL = frozenset({RULE_APPROVED_EXECUTOR, HEALTH_SECURITY_FIX_TOOL})


def _register_executor(tool_name: str, fn: Any) -> None:
    """Record an executor function for a tool. Called once at module import.

    Refuses a second binding, so an edition registering later cannot replace a core executor, and a
    name that is neither a defined tool nor one of the executors without a tool.
    """
    if tool_name in _EXECUTOR_REGISTRY:
        raise ValueError(f"duplicate executor registration: {tool_name}")
    if tool_name not in _DEFINED_HANDLER_NAMES and tool_name not in _EXECUTORS_WITHOUT_TOOL:
        raise ValueError(f"executor for a tool without a definition: {tool_name}")
    _EXECUTOR_REGISTRY[tool_name] = fn


# Tools whose handler changes Home Assistant without calling its registered executor and
# without marking dispatch itself, so a marked executor proves nothing about them. Empty
# while every such handler marks inline (tool_dispatch._BOUNDARY_TRACKED_HANDLERS); a
# test keeps this equal to the code.
_HANDLER_WRITES_DIRECTLY: frozenset[str] = frozenset()
# (tool name, registered handler) pairs whose executor marks dispatch on entry, frozen
# once registration is complete so a stand-in handler is never trusted.
_EXECUTOR_TRACKED: set[tuple[str, Any]] = set()


def _freeze_executor_tracking() -> None:
    """Record which registered handlers a @write_boundary executor covers. Called once."""
    _EXECUTOR_TRACKED.clear()
    _EXECUTOR_TRACKED.update(
        (name, entry[0]) for name, entry in _TOOL_HANDLERS.items()
        if name not in _HANDLER_WRITES_DIRECTLY
        and getattr(_EXECUTOR_REGISTRY.get(name), "phoenix_write_boundary", False) is True
    )


def executor_tracked(tool_name: str, handler: Any) -> bool:
    """Whether a @write_boundary executor covers this registered handler's writes.

    A handler that writes without that executor marks inline or is in _HANDLER_WRITES_DIRECTLY.
    """
    return (tool_name, handler) in _EXECUTOR_TRACKED


# Tool dispatch registry: name -> (handler, context params it accepts, bound kwargs).
# Populated by tool_registration, once every handler is defined.
_TOOL_HANDLERS: dict[str, tuple[Any, tuple[str, ...], dict[str, Any]]] = {}

# Request context a handler opts into by naming the parameter. Reads take
# (args, access_key, hass); gated writes add all three of these.
_TOOL_CONTEXT_PARAMS = ("data", "request_id", "client_ip")


def _register_tool(name: str, handler: Any, /, **bound: Any) -> None:
    """Bind a tool name to its handler. Called once per tool at module import.
    Parameter names come from the code object, as inspect.signature can evaluate annotations
    on Python 3.14. ``bound`` holds per-registration constants; name and handler stay
    positional-only. A name without a definition is refused, because its capability check would
    find nothing to deny.
    """
    if name in _TOOL_HANDLERS:
        raise ValueError(f"duplicate tool registration: {name}")
    if name not in _DEFINED_HANDLER_NAMES:
        raise ValueError(f"handler for a tool without a definition: {name}")
    code = handler.__code__
    accepted = set(code.co_varnames[: code.co_argcount + code.co_kwonlyargcount])
    wanted = tuple(p for p in _TOOL_CONTEXT_PARAMS if p in accepted)
    _TOOL_HANDLERS[name] = (handler, wanted, bound)


_TOOL_DEFS_BY_NAME: dict[str, dict] = {
    definition["name"]: definition
    for definition in (*_ENTITY_TOOL_DEFS, *_SYSTEM_TOOL_DEFS, *_NATIVE_TOOL_DEFS)
}
# Registry names of the defined tools: a native tool registers under its internal name.
_DEFINED_HANDLER_NAMES: frozenset[str] = frozenset(
    _NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(name, name) for name in _TOOL_DEFS_BY_NAME
)




# --------------------------------------------------------------------------- #
# Tool list (mirrors the MCP tools/list gating) and result helpers
# --------------------------------------------------------------------------- #

# Orientation and everyday tools listed first: models weight early tools more
# (weak local ones especially), and the system prompt tells the agent to orient
# via get_capability_summary/get_overview/search_entities before acting, so
# those should not sit buried mid-list. Everything else keeps its source order
# (the sort is stable). Deterministic across turns, so it never busts the
# provider prompt cache.
_TOOL_PRIORITY = (
    "get_capability_summary", "get_overview", "search_entities", "recognize_intent",
    "describe_entity", "describe_area", "get_state",
    "call_service", "dry_run_service", "find_available_actions",
)


def build_mcp_tool_list(access_key: AccessKeyRecord, data: PhoenixData) -> list[dict]:
    """Tool defs this key would announce, cap key stripped: tools/list's set, in priority order."""

    if is_companion(access_key) and not internal_turn(access_key):
        return [wrapper_tool()]
    announce_all = getattr(access_key, "announce_all_tools", False) and not is_companion(access_key)
    has_write = access_key_has_write_scope(access_key)
    hass = getattr(data, "hass", None)
    out = []
    for d in list(_ENTITY_TOOL_DEFS) + list(_NATIVE_TOOL_DEFS) + list(_SYSTEM_TOOL_DEFS):
        if household_tool_access(d["name"]) and (announce_all or _tool_is_announced(d, access_key, has_write, cast(Any, hass))):
            out.append({k: v for k, v in d.items() if k not in GATING_FIELDS})
    if is_companion(access_key):
        out = [tool for tool in out if tool["name"] in HOME_COMPANION_TOOLS]
    elif is_health(access_key):
        # The finding read is in no shared catalog; only a Health grant is shown it.
        out = [tool for tool in out if tool["name"] in HEALTH_TOOLS] + [finding_tool(), security_fix_tool()]
    rank = {name: i for i, name in enumerate(_TOOL_PRIORITY)}
    out.sort(key=lambda t: rank.get(t["name"], len(rank)))
    return out


def build_agent_tool_list(access_key: AccessKeyRecord, data: PhoenixData, surface: str) -> list[dict]:
    """Share each planner's complete announced catalog with tool review."""
    tools = build_mcp_tool_list(access_key, data)
    # Chat already supplies current local time in every turn's system context.
    return deepcopy([tool for tool in tools if surface != "chat"
                     or tool.get("name") not in ("llm__GetDateTime", "GetDateTime")])
