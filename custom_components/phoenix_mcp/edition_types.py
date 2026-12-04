"""The shapes an edition declares: its name, tools, capabilities and registration hook.

Standard library only, so the active edition and every core table can import it without
pulling the integration in behind it.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any

EDITION_MARKETPLACE = "marketplace"
EDITION_PRO = "pro"
EDITION_NAMES = frozenset({EDITION_MARKETPLACE, EDITION_PRO})


@dataclass(frozen=True)
class EditionCapability:
    """A capability an edition adds.

    Deny in every persona and for Health grants, never granted by pass-through, never a household
    capability. Confirm is always offered; ``confirm_only`` also withholds Allow.
    """

    name: str
    tier: str
    confirm_only: bool = False


@dataclass(frozen=True)
class EditionSpec:
    """What an edition adds to the core catalog. The default adds nothing.

    ``register`` binds the edition's handlers and executors; tool_registration calls it once,
    before executor tracking is frozen. ``async_setup(hass, entry)`` runs once the runtime is built,
    and registers its own cleanup with ``entry.async_on_unload``.
    """

    name: str = EDITION_MARKETPLACE
    tool_defs: tuple[dict[str, Any], ...] = ()
    tool_annotations: Mapping[str, Mapping[str, bool]] = field(
        default_factory=lambda: MappingProxyType({}))
    capabilities: tuple[EditionCapability, ...] = ()
    register: Callable[[], None] | None = None
    async_setup: Callable[[Any, Any], Awaitable[None]] | None = None
