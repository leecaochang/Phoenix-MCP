"""The edition this build is, and the core tables it extends.

Phoenix ships as the Marketplace edition and as Phoenix MCP Pro, which is this source plus an
overlay that replaces ``edition_active.py``. Core code reads the active edition only through this
module. Nothing outside the package can register, and an edition can only add: its tools and
capabilities may not reuse a core name.
"""

from __future__ import annotations

from types import MappingProxyType

from .const import CAPABILITY_NAMES, CAPABILITY_TIERS, CONFIRM_AVAILABLE_CAPS, CONFIRM_ONLY_CAPS
from .edition_active import EDITION_SPEC
from .edition_types import EDITION_NAMES, EditionSpec

# Tiers where Confirm is meaningful; an edition capability always offers it.
_EDITION_TIERS = frozenset({"config_write", "system", "irreversible"})


def _validated(spec: EditionSpec) -> EditionSpec:
    """Return the spec, refusing an unknown name, a reused or malformed capability, or a tool without hints."""
    if spec.name not in EDITION_NAMES:
        raise ValueError(f"unknown edition {spec.name!r}")
    seen: set[str] = set()
    for capability in spec.capabilities:
        if not capability.name.startswith("cap_") or capability.name in CAPABILITY_NAMES or capability.name in seen:
            raise ValueError(f"edition capability {capability.name!r} is malformed or reused")
        if capability.tier not in _EDITION_TIERS:
            raise ValueError(f"edition capability {capability.name!r} has tier {capability.tier!r}")
        seen.add(capability.name)
    names = [definition["name"] for definition in spec.tool_defs]
    if any(name.startswith(("mesa_", "Hass", "llm__")) for name in names):
        raise ValueError("edition tools may not use a reserved prefix")
    if len(set(names)) != len(names) or set(names) != set(spec.tool_annotations):
        raise ValueError("edition tool definitions and annotations disagree")
    return spec


EDITION: EditionSpec = _validated(EDITION_SPEC)
EDITION_NAME: str = EDITION.name

EDITION_CAPABILITY_NAMES: tuple[str, ...] = tuple(c.name for c in EDITION.capabilities)
# Every capability this build knows: core first, in CAPABILITY_NAMES order, then the edition's.
ALL_CAPABILITY_NAMES: tuple[str, ...] = (*CAPABILITY_NAMES, *EDITION_CAPABILITY_NAMES)
ALL_CAPABILITY_TIERS = MappingProxyType(
    {**CAPABILITY_TIERS, **{c.name: c.tier for c in EDITION.capabilities}})
ALL_CONFIRM_AVAILABLE_CAPS: frozenset[str] = CONFIRM_AVAILABLE_CAPS | frozenset(EDITION_CAPABILITY_NAMES)
ALL_CONFIRM_ONLY_CAPS: frozenset[str] = CONFIRM_ONLY_CAPS | frozenset(
    c.name for c in EDITION.capabilities if c.confirm_only)
