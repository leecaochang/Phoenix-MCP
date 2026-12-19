"""Building blocks for the JSON shape of each Health model reply, sent where the provider has a JSON mode.

Each step's module owns its shape (``triage.REVIEW_FORMAT``, ``control.CONTROL_FORMAT``,
``summary.SUMMARY_FORMAT``, ``translate`` per call). Every shape keeps to what every JSON mode accepts:
each object closed (``additionalProperties`` false) with every property required, an optional value
written as a choice with null, and no numeric or length limits. A shape only guides the reply; the step's
parser still checks every value, and a reply cut off at the token limit still fails.
"""

from __future__ import annotations

from types import MappingProxyType
from typing import Any

TEXT: dict[str, Any] = {"type": "string"}


def closed(properties: dict[str, Any]) -> dict[str, Any]:
    """An object with exactly these properties, all of them required."""
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def listed(item: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": item}


def one_of(choices: tuple[str, ...] | list[str], *, nullable: bool = False) -> dict[str, Any]:
    """A string from ``choices``, or null as well when ``nullable``."""
    if nullable:
        return {"type": ["string", "null"], "enum": [*choices, None]}
    return {"type": "string", "enum": list(choices)}


def reply_format(name: str, properties: dict[str, Any]) -> MappingProxyType:
    """A reply format as ``_run_headless_turn`` takes it: its name and its closed schema."""
    return MappingProxyType({"name": name, "schema": closed(properties)})
