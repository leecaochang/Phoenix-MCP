"""What a Health grant may reach: read everything, write only what an open finding's fix names.

Standard library only, so the key store and the policy engine can import it without a cycle.
A scan replaces the whole snapshot at once; nothing here is mutated in place.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class FixBinding:
    """One open fixable finding: the fix kind, its tool and the one object it may change."""

    ref: str
    kind: str
    tool: str
    target: str
    needs_restart: bool = False
    title: str = ""
    # What the fix may change within its target: a dashboard fix's JSON-encoded card paths, or a
    # device-class fix's allowed classes. Nothing outside it.
    paths: tuple[str, ...] = ()


@dataclass(frozen=True)
class HealthScope:
    """The scan-time reach of a Health grant.

    ``prohibited`` holds the entity ids a guardrail hides, unreadable to the grant. The write sets
    hold exactly the objects open findings' fixes change; everything else readable is READ.
    """

    prohibited: frozenset[str] = frozenset()
    write_entities: frozenset[str] = frozenset()
    write_devices: frozenset[str] = frozenset()
    write_entries: frozenset[str] = frozenset()
    orphan_statistics: frozenset[str] = frozenset()
    bindings: tuple[FixBinding, ...] = ()
    restart_pending: bool = False

    def binding(self, ref: str) -> FixBinding | None:
        """The open binding with this finding ref, if any."""
        return next((item for item in self.bindings if item.ref == ref), None)

    def bindings_for(self, tool: str, target: str) -> tuple[FixBinding, ...]:
        """Open bindings whose fix is this tool on this exact target."""
        return tuple(item for item in self.bindings if item.tool == tool and item.target == target)

    def to_dict(self) -> dict[str, Any]:
        return {
            "prohibited": sorted(self.prohibited), "write_entities": sorted(self.write_entities),
            "write_devices": sorted(self.write_devices), "write_entries": sorted(self.write_entries),
            "orphan_statistics": sorted(self.orphan_statistics),
            "bindings": [asdict(item) for item in self.bindings], "restart_pending": self.restart_pending,
        }

    @classmethod
    def from_dict(cls, raw: object) -> HealthScope:
        """Rebuild a stored scope; anything malformed reads as no reach at all."""
        if not isinstance(raw, Mapping):
            return EMPTY_SCOPE

        def ids(name: str) -> frozenset[str]:
            value = raw.get(name)
            return frozenset(item for item in value if isinstance(item, str)) if isinstance(value, list) else frozenset()

        bindings: list[FixBinding] = []
        for item in raw.get("bindings") or []:
            if isinstance(item, Mapping) and all(isinstance(item.get(key), str) for key in ("ref", "kind", "tool", "target")):
                paths = item.get("paths")
                bindings.append(FixBinding(item["ref"], item["kind"], item["tool"], item["target"],
                                           item.get("needs_restart") is True, str(item.get("title") or ""),
                                           tuple(path for path in paths if isinstance(path, str))
                                           if isinstance(paths, (list, tuple)) else ()))
        return cls(ids("prohibited"), ids("write_entities"), ids("write_devices"), ids("write_entries"),
                   ids("orphan_statistics"), tuple(bindings), raw.get("restart_pending") is True)


EMPTY_SCOPE = HealthScope()
