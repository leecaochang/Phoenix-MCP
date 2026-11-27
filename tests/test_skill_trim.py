"""The skill guide over MCP is trimmed to the tools tools/list announces to each key.

A block that names a tool the key lacks is left out, and so is a block or section whose needs
marker lists none of the key's tools, so a read-only key reads no authoring recipes. Whatever
a key reads names only tools it was announced, its manifest's digest and size are of exactly
those bytes, and the skill page still serves the whole guide.
"""

from __future__ import annotations

import hashlib
import re
import uuid
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import skill_view, skills, tool_catalog, tool_dispatch
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord
from custom_components.phoenix_mcp.const import PERSONA_HOME_COMPANION, PERSONA_READ_ONLY
from custom_components.phoenix_mcp.personas import PERSONA_DEFINITIONS

KNOWN = skills.known_tool_names()
_NAMES = re.compile(r"\b(" + "|".join(sorted(map(re.escape, KNOWN), key=len, reverse=True)) + r")\b")
PERSONAS = sorted(set(PERSONA_DEFINITIONS) - {PERSONA_HOME_COMPANION})


def _named(markdown: str) -> set[str]:
    return set(_NAMES.findall(markdown))


def _persona_tools(hass: HomeAssistant, persona: str) -> frozenset[str]:
    """What tools/list announces to a key of this persona, with every system surface present."""
    key = AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        persona=persona, pass_through=persona != PERSONA_READ_ONLY, **PERSONA_DEFINITIONS[persona],
    )
    with patch.object(tool_catalog, "_requires_satisfied", return_value=True):
        return tool_dispatch._skill_tools(key, hass, SimpleNamespace(mesa=object()))


def test_the_whole_guide_is_the_skill_pages_text():
    assert skills.skill_markdown(None) == skill_view.PHOENIX_SKILL_MARKDOWN
    assert "<!--" not in skill_view.PHOENIX_SKILL_MARKDOWN


def test_every_marker_names_known_tools_or_groups():
    markers = skill_view.NEEDS_MARKER.findall(skill_view.PHOENIX_SKILL_SOURCE)
    assert markers
    for words in markers:
        for word in words.split():
            assert word in skills.MARKER_GROUPS or word in KNOWN, word
    for group, tools in skills.MARKER_GROUPS.items():
        assert tools <= KNOWN, (group, tools - KNOWN)
    # A marker sits directly above its block, never in the text an agent reads.
    for line_no, line in enumerate(skill_view.PHOENIX_SKILL_SOURCE.split("\n")):
        if skill_view.NEEDS_MARKER.fullmatch(line.strip()):
            following = skill_view.PHOENIX_SKILL_SOURCE.split("\n")[line_no + 1]
            assert following.strip(), f"marker on line {line_no} is followed by a blank line"


@pytest.mark.parametrize("persona", PERSONAS)
async def test_each_persona_reads_only_tools_it_was_announced(hass: HomeAssistant, persona: str):
    tools = _persona_tools(hass, persona)
    markdown = skills.skill_markdown(tools)
    assert _named(markdown) <= tools, sorted(_named(markdown) - tools)
    assert markdown.startswith(skill_view.PHOENIX_SKILL_MARKDOWN.split("\n# ", 1)[0])  # the same frontmatter
    entry = skills.phoenix_skill_entry(tools)
    served = skills.phoenix_skill_contents(tools)["text"].encode("utf-8")
    assert entry["resources"] == [{
        "uri": skills.PHOENIX_SKILL_URI, "digest": "sha256:" + hashlib.sha256(served).hexdigest(),
        "size": len(served),
    }]


async def test_a_read_only_key_reads_no_authoring_recipes(hass: HomeAssistant):
    read_only = skills.skill_markdown(_persona_tools(hass, PERSONA_READ_ONLY))
    for heading in ("## Home Assistant authoring best practices", "### Automations", "### 4. Act",
                    "### Dashboards and cards", "## Calendar event authoring", "### Building and flashing"):
        assert heading not in read_only
    assert "## Approval is normal, not an error" in read_only
    assert "## If a tool is not listed, you do not have it" in read_only
    assert len(read_only) < len(skill_view.PHOENIX_SKILL_MARKDOWN) / 2
    # Two keys with different tools read different guides, each with its own digest.
    power = skills.phoenix_skill_entry(_persona_tools(hass, "power_user"))
    assert power != skills.phoenix_skill_entry(_persona_tools(hass, PERSONA_READ_ONLY))
    assert "### Automations" in skills.skill_markdown(_persona_tools(hass, "power_user"))


def test_one_missing_tool_takes_only_the_blocks_that_name_it():
    markdown = skills.skill_markdown(KNOWN - {"get_automation_traces"})
    assert "get_automation_traces" not in markdown
    assert "Re-read state (`get_state`, `describe_entity`) after a change." in markdown
    # A nested item goes alone; the item above it and its other nested items stay.
    radio = skills.skill_markdown(KNOWN - {"enable_zigbee_availability"})
    assert "Radio management, when granted" in radio and "`permit_zigbee_join` opens" in radio
    assert "Zigbee2MQTT's offline reporting" not in radio


def test_a_marker_takes_its_block_or_whole_section():
    without_scenes = skills.skill_markdown(KNOWN - {"create_scene", "edit_scene"})
    assert "A scene is a snapshot of entity states." not in without_scenes
    assert "A script runs a `sequence` of steps" in without_scenes
    no_esphome = skills.skill_markdown(KNOWN - {name for name in KNOWN if "esphome" in name})
    assert "ESPHome Device Builder add-on" not in no_esphome
    assert "### Reading ESPHome device YAML" not in no_esphome


def test_a_heading_left_with_nothing_under_it_goes():
    markdown = skills.skill_markdown(frozenset({"get_capability_summary"}))
    headings = [line for line in markdown.split("\n") if line.startswith("#")]
    body = markdown.split("\n")
    for heading in headings:
        index = body.index(heading)
        level = len(heading) - len(heading.lstrip("#"))
        following = next((line for line in body[index + 1:] if line.strip()), "")
        if following.startswith("#"):
            assert len(following) - len(following.lstrip("#")) > level, heading
    assert "### 2. Discover" not in markdown
    assert _named(markdown) == {"get_capability_summary"}


def test_the_whole_guide_keeps_every_block():
    assert skills.skill_markdown(KNOWN) == skill_view.PHOENIX_SKILL_MARKDOWN
