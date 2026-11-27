"""The Phoenix skill as the MCP Skills extension serves it.

One skill, `phoenix`, whose only file is the guide the skill page serves. Its listing
entry carries the file's frontmatter and a manifest of URI, SHA-256 digest and byte size,
all derived once from the bytes served, so the digest cannot drift from the content.
"""

from __future__ import annotations

import hashlib
from types import MappingProxyType
from typing import Any

import yaml

from .skill_view import PHOENIX_SKILL_MARKDOWN

SKILLS_EXTENSION = "io.modelcontextprotocol/skills"
PHOENIX_SKILL_URI = "skill://phoenix/SKILL.md"
PHOENIX_SKILL_MIME_TYPE = "text/markdown"

_SKILL_BYTES = PHOENIX_SKILL_MARKDOWN.encode("utf-8")
_SKILL_DIGEST = "sha256:" + hashlib.sha256(_SKILL_BYTES).hexdigest()


def _frontmatter(markdown: str) -> dict[str, Any]:
    """The YAML frontmatter at the top of a SKILL.md, parsed; refuses a file without one."""
    if not markdown.startswith("---\n"):
        raise ValueError("SKILL.md must start with YAML frontmatter")
    head, separator, _body = markdown[4:].partition("\n---\n")
    parsed = yaml.safe_load(head) if separator else None
    if not isinstance(parsed, dict) or not parsed.get("name") or not parsed.get("description"):
        raise ValueError("SKILL.md frontmatter needs a name and a description")
    return parsed


_FRONTMATTER = MappingProxyType(_frontmatter(PHOENIX_SKILL_MARKDOWN))


def phoenix_skill_entry() -> dict[str, Any]:
    """The `Skill` record that skills/list and skills/get return, as a fresh copy."""
    return {
        "uri": PHOENIX_SKILL_URI,
        "frontmatter": dict(_FRONTMATTER),
        "resources": [{"uri": PHOENIX_SKILL_URI, "digest": _SKILL_DIGEST, "size": len(_SKILL_BYTES)}],
    }


def phoenix_skill_resource() -> dict[str, Any]:
    """The SKILL.md entry for resources/list, named and described by its frontmatter."""
    return {
        "uri": PHOENIX_SKILL_URI,
        "name": _FRONTMATTER["name"],
        "description": _FRONTMATTER["description"],
        "mimeType": PHOENIX_SKILL_MIME_TYPE,
    }


def phoenix_skill_contents() -> dict[str, Any]:
    """The resources/read content of SKILL.md: exactly the bytes the manifest describes."""
    return {"uri": PHOENIX_SKILL_URI, "mimeType": PHOENIX_SKILL_MIME_TYPE, "text": PHOENIX_SKILL_MARKDOWN}
