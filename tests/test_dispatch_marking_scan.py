"""Every tracked handler marks dispatch started before it changes Home Assistant.

tool_dispatch trusts a tracked handler's mark as the evidence of whether anything was written,
so a refusal from a handler that never marked can say "nothing written". These scans read the
package's call graph: every dispatch a tracked handler reaches comes after a mark, every
executor marks or its handler marks inline, and every Device Builder command is classified.
"""

from __future__ import annotations

import ast

from custom_components.phoenix_mcp import tool_catalog, tool_dispatch
from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.esphome_builder import ESPHOME_BUILDER_ALLOWED_COMMANDS
from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY, _TOOL_HANDLERS
from tests.code_scan import (
    BUILDER_READS, BUILDER_WRITES, dispatch_sites, function_bodies, is_effect, mutating_tools, qualified, reachable,
    tracked_handlers,
)


def _write_boundaries(nodes: dict[str, ast.AST]) -> set[str]:
    """Functions decorated @write_boundary: entering one marks dispatch started."""
    return {
        name for name, node in nodes.items()
        if any(getattr(decorator, "id", "") == "write_boundary" for decorator in getattr(node, "decorator_list", ()))
    }


def _reachable_before_mark(start: str, edges: dict[str, set[str]], boundaries: set[str]) -> set[str]:
    """What a handler reaches without entering a function that marks dispatch started."""
    seen: set[str] = set()
    queue = [start]
    while queue:
        name = queue.pop()
        if name not in seen and name not in boundaries:
            seen.add(name)
            queue.extend(edges.get(name, ()))
    return seen


def _unmarked_dispatches(node: ast.AST) -> list[int]:
    """Lines of a function's effects with no mark_dispatch_started before them."""
    calls = [child for child in ast.walk(node) if isinstance(child, ast.Call)]
    marks = [child.lineno for child in calls if getattr(child.func, "id", "") == "mark_dispatch_started"]
    return [child.lineno for child in calls if is_effect(child) and not any(mark <= child.lineno for mark in marks)]


def test_a_tracked_handler_marks_before_every_dispatch():
    """A tracked handler that never marked proves nothing ran, so one unmarked branch lies."""
    nodes, edges = function_bodies()
    tracked = tracked_handlers()
    assert len(tracked) >= 75, f"the scan found only {tracked}; it is not working"
    boundaries = _write_boundaries(nodes)
    reached = set().union(*(_reachable_before_mark(handler, edges, boundaries) for handler in tracked))
    sites = dispatch_sites(nodes) & reached
    assert len(sites) >= 15, f"the scan found only {sites}; it is not working"
    # Each kind of effect is still recognized where it happens.
    modules = {site.split(":")[0].rsplit(".", 1)[-1] for site in sites}
    assert modules >= {"service", "registry", "native", "lovelace", "radio", "esphome"}, modules
    unmarked = {site: lines for site in sites if (lines := _unmarked_dispatches(nodes[site]))}
    assert unmarked == {}


def test_every_executor_marks_dispatch_or_its_handler_marks_inline():
    """A new executor without @write_boundary would leave its handler's refusals unknown, or,
    tracked by mistake, call a refusal after a write 'nothing written'."""
    inline = {qualified(handler) for handler in tool_dispatch._BOUNDARY_TRACKED_HANDLERS}
    unmarked = sorted(
        name for name, executor in _EXECUTOR_REGISTRY.items()
        if getattr(executor, "phoenix_write_boundary", False) is not True
        and (name not in _TOOL_HANDLERS or qualified(_TOOL_HANDLERS[name][0]) not in inline)
    )
    assert unmarked == []


def test_the_direct_writers_are_exactly_the_handlers_that_skip_their_executor():
    """A handler that writes without its executor is declared, and only those are."""
    _nodes, edges = function_bodies()
    skipping = {
        name for name, (handler, executor) in mutating_tools().items()
        if executor is not None and handler not in {qualified(h) for h in tool_dispatch._BOUNDARY_TRACKED_HANDLERS}
        and executor not in reachable(handler, edges)
    }
    assert skipping == set(tool_catalog._HANDLER_WRITES_DIRECTLY)


def test_every_device_builder_command_is_a_read_or_a_write_to_the_scan():
    """A newly allowed command must be classified, or the scan cannot tell whether it needs a mark."""
    assert not BUILDER_WRITES & BUILDER_READS
    assert BUILDER_WRITES | BUILDER_READS == ESPHOME_BUILDER_ALLOWED_COMMANDS | EDITION.builder_commands


def test_the_marking_scan_catches_an_unmarked_dispatch():
    """A dispatch before the mark is reported; the one after it is not."""
    tree = ast.parse(
        "async def f(hass):\n"
        "    await hass.services.async_call('a', 'b')\n"
        "    mark_dispatch_started()\n"
        "    await hass.services.async_call('a', 'c')\n"
    )
    assert _unmarked_dispatches(tree) == [2]
