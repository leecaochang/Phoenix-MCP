"""Read the package's call graph and its dispatch sites off the AST, for the structural scans.

Shared by the guardrail-reach scan and the dispatch-marking scan, which walk the same graph
from every tool. A name resolves through the module's own definitions and imports, re-exports
included, so two functions that share a name stay apart.
"""

from __future__ import annotations

import ast
import functools
from pathlib import Path

from custom_components.phoenix_mcp import tool_defs, tool_dispatch
from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY, _TOOL_HANDLERS

PACKAGE_NAME = "custom_components.phoenix_mcp"
PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "phoenix_mcp"

# The calls that change Home Assistant from a tracked handler: a service call, a registry
# write, an integration's own device-removal hook, a dashboard layout save, a Zigbee group
# change through the radio backend, and a Device Builder command that is not a read.
EFFECT_ATTRIBUTES = frozenset({
    "async_call", "async_update_entity", "async_remove", "async_update_device", "async_remove_device", "hook",
})
EFFECT_FUNCTIONS = frozenset({
    "async_call_action", "update_device_registry_entry", "async_save_lovelace_config",
    "async_create_zigbee_group", "async_set_zigbee_group_members", "async_remove_zigbee_group",
})
# Services that only answer: a todo list's items, a player's or Music Assistant's search.
READ_SERVICES = frozenset({"get_items", "search_media", "search"})
# Every Device Builder command Phoenix may send, split by whether it starts, changes or
# cancels something. troubleshoot refreshes the Builder's own reachability verdict.
BUILDER_WRITES = frozenset({
    "firmware/compile", "firmware/install", "firmware/clean", "firmware/cancel", "firmware/analyze_memory",
    "devices/troubleshoot",
}) | EDITION.builder_commands
BUILDER_READS = frozenset({
    "devices/list", "devices/validate", "boards/get_board", "boards/get_boards", "components/get_component_bodies",
    "components/get_components", "components/get_categories", "automations/get_available", "automations/parse",
    "automations/get_bodies", "editor/migrate_config", "version_history/list_versions",
    "version_history/get_version", "version_history/list_deleted", "devices/logs", "devices/stop_stream",
    "devices/decode_backtrace", "firmware/get_job", "firmware/get_jobs", "firmware/follow_job",
})


def package_sources() -> dict[str, tuple[str, bool]]:
    """Every first-party module's source, and whether it is a package."""
    sources: dict[str, tuple[str, bool]] = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        if "fastmcp" in path.parts:
            continue
        relative = path.relative_to(PACKAGE).with_suffix("")
        parts = relative.parts[:-1] if relative.name == "__init__" else relative.parts
        sources[".".join((PACKAGE_NAME, *parts))] = (path.read_text(encoding="utf-8"), relative.name == "__init__")
    return sources


def _import_bindings(
    module: str, is_package: bool, tree: ast.AST, modules: set[str],
) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    """What a module's imports bind, anywhere in it: names to (module, name), and aliases to modules."""
    package = module.split(".") if is_package else module.split(".")[:-1]
    names: dict[str, tuple[str, str]] = {}
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        base = package[:len(package) - node.level + 1] if node.level else []
        target = ".".join([*base, *(node.module or "").split(".")]).rstrip(".")
        for alias in node.names:
            if f"{target}.{alias.name}" in modules:
                aliases[alias.asname or alias.name] = f"{target}.{alias.name}"
            elif target in modules:
                names[alias.asname or alias.name] = (target, alias.name)
    return names, aliases


def call_graph(sources: dict[str, tuple[str, bool]]) -> tuple[dict[str, set[str]], dict[str, ast.AST]]:
    """Every top-level function and class as ``module:name``, with what each one refers to.

    A reference through a module alias counts; an attribute of anything else could be any
    object, and counting those would reach everything.
    """
    trees = {module: ast.parse(source) for module, (source, _is_package) in sources.items()}
    definitions = {
        module: {
            node.name: node for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
        }
        for module, tree in trees.items()
    }
    imports = {
        module: _import_bindings(module, sources[module][1], tree, set(trees))
        for module, tree in trees.items()
    }

    def resolve(module: str, name: str, depth: int = 0) -> str | None:
        if name in definitions[module]:
            return f"{module}:{name}"
        target = imports[module][0].get(name)
        return resolve(*target, depth + 1) if target is not None and depth < 8 else None

    edges: dict[str, set[str]] = {}
    nodes: dict[str, ast.AST] = {}
    for module, defined in definitions.items():
        aliases = imports[module][1]
        for name, definition in defined.items():
            references = set()
            for child in ast.walk(definition):
                if isinstance(child, ast.Name):
                    references.add(resolve(module, child.id))
                elif (isinstance(child, ast.Attribute) and isinstance(child.value, ast.Name)
                      and child.value.id in aliases):
                    references.add(resolve(aliases[child.value.id], child.attr))
            edges[f"{module}:{name}"] = references - {None}
            nodes[f"{module}:{name}"] = definition
    return edges, nodes


@functools.cache
def function_bodies() -> tuple[dict[str, ast.AST], dict[str, set[str]]]:
    """The package's functions and the call graph among them, read once per run; callers do not change them."""
    edges, nodes = call_graph(package_sources())
    return nodes, edges


def reachable(start: str, edges: dict[str, set[str]]) -> set[str]:
    """Everything a function can reach through the graph, itself included."""
    seen: set[str] = set()
    queue = [start]
    while queue:
        name = queue.pop()
        if name not in seen:
            seen.add(name)
            queue.extend(edges.get(name, ()))
    return seen


def qualified(function) -> str:
    """A live function's graph name."""
    return f"{function.__module__}:{function.__qualname__}"


def catalog_tools(*, read_only: bool) -> dict[str, tuple[str, str | None]]:
    """Each advertised tool of one kind, with its handler and executor names."""
    tools: dict[str, tuple[str, str | None]] = {}
    for public, hints in tool_defs._TOOL_ANNOTATIONS.items():
        if bool(hints.get("readOnlyHint")) is not read_only:
            continue
        name = tool_defs._NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(public, public)
        handler = _TOOL_HANDLERS.get(name)
        assert handler is not None, f"{public} is advertised with no handler"
        executor = _EXECUTOR_REGISTRY.get(name)
        tools[name] = (qualified(handler[0]), qualified(executor) if executor is not None else None)
    return tools


def mutating_tools() -> dict[str, tuple[str, str | None]]:
    """Each advertised tool that is not annotated read-only."""
    return catalog_tools(read_only=False)


def _string_argument(call: ast.Call, index: int) -> str | None:
    """A call's positional argument when it is a string literal, else None."""
    if len(call.args) > index and isinstance(call.args[index], ast.Constant) and isinstance(call.args[index].value, str):
        return call.args[index].value
    return None


def is_effect(child: ast.AST) -> bool:
    """Whether one AST node is a call that changes Home Assistant."""
    if not isinstance(child, ast.Call):
        return False
    func = child.func
    if isinstance(func, ast.Attribute) and func.attr == "async_call":
        return _string_argument(child, 1) not in READ_SERVICES
    if getattr(func, "id", getattr(func, "attr", None)) == "async_builder_command":
        # Every write is sent by its literal name; the board and component reads pick theirs in a variable.
        return _string_argument(child, 2) in BUILDER_WRITES
    if isinstance(func, ast.Attribute) and func.attr in EFFECT_ATTRIBUTES:
        # Phoenix deleting its own Store file changes nothing in Home Assistant.
        return not (func.attr == "async_remove" and "store" in ast.unparse(func.value).lower())
    return getattr(func, "id", getattr(func, "attr", None)) in EFFECT_FUNCTIONS


def dispatch_sites(nodes: dict[str, ast.AST]) -> set[str]:
    """Every function holding a call that changes Home Assistant.

    A helper named in EFFECT_FUNCTIONS is the effect itself: its callers are checked.
    """
    return {
        name for name, node in nodes.items()
        if name.rsplit(":", 1)[-1] not in EFFECT_FUNCTIONS and any(is_effect(child) for child in ast.walk(node))
    }


def tracked_handlers() -> set[str]:
    """The handlers tool_dispatch trusts for dispatch evidence, asked the way it asks."""
    return {
        qualified(handler) for name, (handler, *_rest) in _TOOL_HANDLERS.items()
        if tool_dispatch._boundary_tracked(handler, name)
    }
