"""Entities Assist cannot tell apart by name: part of the ``tidy`` section.

Home Assistant finds what a voice command means by name or alias, whatever kind of entity it is. When
two exposed entities share one, it tries the area of the speaker that heard the command. Entities in
the same area, or with no area at all, stay ambiguous, so the command fails every time with "there are
multiple devices called ...", even for a light and a sensor. Two in different areas are left alone: a
speaker in either area works. A home that does not use voice is not told.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import State
from homeassistant.helpers import intent

from ..device_semantics import device_registry_snapshot, effective_entity_area_id
from ..policy_engine import entity_exposed_to_assist
from ..time_text import parse_datetime
from .context import ScanContext
from .control import CONTROL_DOMAINS
from .findings import Finding

SECTION = "tidy"
NAME_SHARED = "voice_name_shared"
# A home with no voice device counts as using Assist when a conversation agent answered this recently.
VOICE_USED = timedelta(days=30)


def _uses_voice(ctx: ScanContext) -> bool:
    """Whether a voice device is set up, or a conversation agent answered lately: its state says when."""
    states = ctx.hass.states
    return bool(states.async_entity_ids_count("assist_satellite")) or any(
        (last := parse_datetime(state.state)) is not None and ctx.now - last <= VOICE_USED
        for state in states.async_all("conversation"))


async def shared_names(ctx: ScanContext) -> list[Finding]:
    """One finding per name that exposed entities share where no speaker's area can tell them apart.

    Medium when a command would control one of them, Low when they can only be asked about. Readings of
    one device are left out: its integration named them, such as a battery's level and its low warning.
    """
    if "conversation" not in ctx.hass.config.components or not _uses_voice(ctx):
        return []
    devices = device_registry_snapshot(ctx.hass)
    named: dict[tuple[str, str | None], dict[str, tuple[str, State]]] = {}
    for state in ctx.states():
        if not entity_exposed_to_assist(ctx.hass, state.entity_id):
            continue
        ctx.cover(SECTION).checked += 1
        entry = ctx.entry(state.entity_id)
        area = effective_entity_area_id(entry, devices)
        for name in intent.async_get_entity_aliases(ctx.hass, entry, state=state):
            # As Home Assistant compares a spoken name with them.
            if key := name.strip().casefold():
                named.setdefault((key, area), {}).setdefault(state.entity_id, (name.strip(), state))
    findings: list[Finding] = []
    reported: set[frozenset[str]] = set()
    for (key, area), found in sorted(named.items(), key=lambda item: (item[0][0], item[0][1] or "")):
        # The same entities sharing a second name are the same problem.
        if len(found) < 2 or frozenset(found) in reported:
            continue
        reported.add(frozenset(found))
        entities = sorted(found)
        controls = any(entity_id.split(".", 1)[0] in CONTROL_DOMAINS for entity_id in entities)
        owners = {entry.device_id if (entry := ctx.entry(entity_id)) is not None else None for entity_id in entities}
        if not controls and len(owners) == 1 and None not in owners:
            continue
        findings.append(Finding(
            SECTION, NAME_SHARED, "medium" if controls else "low", "voice_name", f"{key}:{area or ''}", found[entities[0]][0],
            params={"count": len(entities)}, area=ctx.area_name(entities[0]), evidence={"entities": entities},
            manual="voice_rename"))
    return findings
