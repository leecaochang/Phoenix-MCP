"""The Phoenix skill as the MCP Skills extension serves it, trimmed to each access key.

One skill, `phoenix`, whose only file is the skill guide. Over MCP each key reads the guide
trimmed to the tools tools/list announces to it: a block that names a tool the key lacks is
left out, and so is a block or section whose `needs` marker lists none of the key's tools. The
listing entry carries the file's frontmatter and a manifest of URI, SHA-256 digest and byte
size, derived from the same trimmed bytes, so the digest cannot drift from what that key reads.
The unauthenticated skill page serves the whole guide.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from types import MappingProxyType
from typing import Any

import yaml

from .mesa_tools import mesa_tool_defs
from .skill_view import NEEDS_MARKER, PHOENIX_SKILL_SOURCE
from .tool_defs import _ENTITY_TOOL_DEFS, _NATIVE_TOOL_DEFS, _SYSTEM_TOOL_DEFS

SKILLS_EXTENSION = "io.modelcontextprotocol/skills"
PHOENIX_SKILL_URI = "skill://phoenix/SKILL.md"
PHOENIX_SKILL_MIME_TYPE = "text/markdown"

_HEADING = re.compile(r"^(#{1,6}) ")
_ITEM = re.compile(r"^( *)(?:-|\d+\.) ")
_FENCE = "```"


def _frontmatter(markdown: str) -> dict[str, Any]:
    """The YAML frontmatter at the top of a SKILL.md, parsed; refuses a file without one."""
    if not markdown.startswith("---\n"):
        raise ValueError("SKILL.md must start with YAML frontmatter")
    head, separator, _body = markdown[4:].partition("\n---\n")
    parsed = yaml.safe_load(head) if separator else None
    if not isinstance(parsed, dict) or not parsed.get("name") or not parsed.get("description"):
        raise ValueError("SKILL.md frontmatter needs a name and a description")
    return parsed


_FRONTMATTER = MappingProxyType(_frontmatter(PHOENIX_SKILL_SOURCE))


def known_tool_names() -> frozenset[str]:
    """Every tool name Phoenix can announce, MESA's included, which the trim looks for."""
    defs = [*_ENTITY_TOOL_DEFS, *_NATIVE_TOOL_DEFS, *_SYSTEM_TOOL_DEFS, *mesa_tool_defs()]
    return frozenset(tool["name"] for tool in defs)


@dataclass
class _Block:
    """One heading, paragraph, list item or code block of the guide, with its own needs."""

    kind: str  # heading, item, paragraph or fence
    lines: list[str]
    needs: frozenset[str] | None = None
    level: int = 0  # a heading's depth
    blank_before: bool = False  # the source has a blank line before it
    children: list[_Block] = field(default_factory=list)  # an item's nested items
    pos: int = 0  # its place among the source's blocks


# Marker words for a kind of work, each standing for the tools that do it.
MARKER_GROUPS: dict[str, frozenset[str]] = {
    "@control": frozenset({
        "call_service", "intent__HassTurnOn", "intent__HassTurnOff", "light__HassLightSet",
        "intent__HassSetPosition", "climate__HassClimateSetTemperature", "fan__HassFanSetSpeed",
        "media_player__HassMediaSearchAndPlay",
    }),
    "@authoring": frozenset({
        "create_automation", "edit_automation", "create_script", "edit_script", "create_scene", "edit_scene",
        "create_blueprint", "edit_blueprint",
    }),
    "@dashboards": frozenset({
        "add_dashboard_card", "edit_dashboard_card", "delete_dashboard_card", "patch_dashboard",
        "set_dashboard_config", "create_dashboard", "edit_dashboard",
    }),
    "@radio": frozenset({
        "permit_zigbee_join", "reinterview_radio_device", "remove_zigbee_device", "enable_zigbee_availability",
        "set_thread_preferred_network", "scan_radio_network", "set_zigbee_device_options",
        "configure_zigbee_reporting",
    }),
    "@integrations": frozenset({
        "set_integration", "set_integration_enabled", "reload_integration", "reconfigure_integration",
        "remove_integration",
    }),
}


def _marker(line: str) -> frozenset[str] | None:
    """The tools a needs marker lists, its group words expanded; None for any other line."""
    match = NEEDS_MARKER.fullmatch(line.strip())
    if not match:
        return None
    return frozenset().union(*(MARKER_GROUPS.get(word, {word}) for word in match.group(1).split()))


def _item(lines: list[str], start: int, needs: frozenset[str] | None) -> tuple[_Block, int]:
    """A top-level list item from `start`: its own lines, then each nested item as a child."""
    block = _Block("item", [lines[start]], needs)
    index, pending = start + 1, None
    while index < len(lines):
        line = lines[index]
        if not line.strip() or not line.startswith(" "):
            break
        if (marker := _marker(line)) is not None:
            pending = marker
        elif _ITEM.match(line):
            block.children.append(_Block("item", [line], pending))
            pending = None
        elif block.children:
            block.children[-1].lines.append(line)
        else:
            block.lines.append(line)
        index += 1
    return block, index


def _parse(body: str) -> list[_Block]:
    """The guide's body as blocks in order; a needs marker applies to the block after it."""
    lines = body.split("\n")
    blocks: list[_Block] = []
    index, needs, blank = 0, None, False
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            blank = True
            index += 1
            continue
        if (marker := _marker(line)) is not None:
            needs = marker
            index += 1
            continue
        if line.startswith(_FENCE):
            end = lines.index(_FENCE, index + 1)
            blocks.append(_Block("fence", lines[index:end + 1], needs))
            index = end + 1
        elif heading := _HEADING.match(line):
            blocks.append(_Block("heading", [line], needs, level=len(heading.group(1))))
            index += 1
        elif _ITEM.match(line):
            block, index = _item(lines, index, needs)
            blocks.append(block)
        else:
            start = index
            while index < len(lines) and lines[index].strip() and not (
                lines[index].startswith(_FENCE) or _HEADING.match(lines[index]) or _ITEM.match(lines[index])
                or _marker(lines[index]) is not None
            ):
                index += 1
            blocks.append(_Block("paragraph", lines[start:index], needs))
        blocks[-1].blank_before, blocks[-1].pos = blank, len(blocks) - 1
        needs, blank = None, False
    return blocks


def _render(blocks: Iterable[_Block], source: list[_Block]) -> str:
    """Kept blocks back to Markdown, a blank line between two where the source had one between them."""
    out: list[str] = []
    previous: _Block | None = None
    for block in blocks:
        if previous is not None:
            between = source[previous.pos + 1:block.pos + 1]
            out.append("\n\n" if any(item.blank_before for item in between) else "\n")
        out.append("\n".join([*block.lines, *(line for child in block.children for line in child.lines)]))
        previous = block
    return "".join(out)


class _Trim:
    """Decides which blocks a key with these tools reads."""

    def __init__(self, tools: frozenset[str], known: frozenset[str]) -> None:
        self.tools = tools
        names = sorted(known, key=len, reverse=True)
        self._names = re.compile(r"\b(" + "|".join(map(re.escape, names)) + r")\b")

    def named(self, lines: Iterable[str]) -> set[str]:
        return set(self._names.findall("\n".join(lines)))

    def keeps(self, block: _Block) -> bool:
        """A block stays when its marker, if any, lists one of the tools and it names no other tool."""
        if block.needs is not None and not block.needs & self.tools:
            return False
        return self.named(block.lines) <= self.tools

    def item(self, block: _Block) -> _Block | None:
        """The item with the nested items this key reads, or None when the item itself goes."""
        if not self.keeps(block):
            return None
        children = [child for child in block.children if self.keeps(child)]
        return _Block(block.kind, block.lines, block.needs, block.level, block.blank_before, children, block.pos)


def _trimmed(blocks: list[_Block], trim: _Trim) -> list[_Block]:
    kept: list[_Block] = []
    skip_below: int | None = None  # a refused heading's level: its whole section goes
    last_kept = False
    for block in blocks:
        if block.kind == "heading":
            if skip_below is not None and block.level > skip_below:
                continue
            skip_below = None
            if not trim.keeps(block):
                skip_below = block.level
                continue
            kept.append(block)
            last_kept = True
            continue
        if skip_below is not None:
            continue
        if block.kind == "fence":  # an example stays only with the text that introduces it
            result = block if last_kept and trim.keeps(block) else None
        elif block.kind == "item":
            result = trim.item(block)
        else:
            result = block if trim.keeps(block) else None
        last_kept = result is not None
        if result is not None:
            kept.append(result)
    return _without_empty_headings(kept)


def _without_empty_headings(blocks: list[_Block]) -> list[_Block]:
    """Drop each heading whose section, its subsections included, kept nothing."""
    result: list[_Block] = []
    for index, block in enumerate(blocks):
        if block.kind != "heading":
            result.append(block)
            continue
        for following in blocks[index + 1:]:
            if following.kind == "heading" and following.level <= block.level:
                break
            if following.kind != "heading":
                result.append(block)
                break
    return result


def _split(source: str) -> tuple[str, str]:
    head, _separator, body = source[4:].partition("\n---\n")
    return "---\n" + head + "\n---\n", body


@lru_cache(maxsize=64)
def skill_markdown(tools: frozenset[str] | None = None) -> str:
    """The guide trimmed to these announced tools, or the whole guide without markers for None."""
    head, body = _split(PHOENIX_SKILL_SOURCE)
    text = body.strip("\n")
    lead, trail = body[:body.index(text)], body[body.index(text) + len(text):]
    source = _parse(text)
    blocks = source if tools is None else _trimmed(source, _Trim(tools, known_tool_names()))
    return head + lead + _render(blocks, source) + trail


def _digest(markdown: str) -> tuple[str, int]:
    data = markdown.encode("utf-8")
    return "sha256:" + hashlib.sha256(data).hexdigest(), len(data)


def phoenix_skill_entry(tools: frozenset[str]) -> dict[str, Any]:
    """The `Skill` record that skills/list and skills/get return for a key with these tools."""
    digest, size = _digest(skill_markdown(tools))
    return {
        "uri": PHOENIX_SKILL_URI,
        "frontmatter": dict(_FRONTMATTER),
        "resources": [{"uri": PHOENIX_SKILL_URI, "digest": digest, "size": size}],
    }


def phoenix_skill_resource() -> dict[str, Any]:
    """The SKILL.md entry for resources/list, named and described by its frontmatter."""
    return {
        "uri": PHOENIX_SKILL_URI,
        "name": _FRONTMATTER["name"],
        "description": _FRONTMATTER["description"],
        "mimeType": PHOENIX_SKILL_MIME_TYPE,
    }


def phoenix_skill_contents(tools: frozenset[str]) -> dict[str, Any]:
    """The resources/read content of SKILL.md: exactly the bytes this key's manifest describes."""
    return {"uri": PHOENIX_SKILL_URI, "mimeType": PHOENIX_SKILL_MIME_TYPE, "text": skill_markdown(tools)}
