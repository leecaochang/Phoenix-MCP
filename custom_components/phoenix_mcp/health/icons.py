"""The ``mdi:`` icons the installed frontend draws, to tell an icon that shows from one that does not.

The frontend draws an ``mdi:`` icon from a list of names in its own static files, read here from the
installed ``hass_frontend`` package, so it is the list the browser gets. A name not on it shows as an
empty spot, with no error anywhere. Only ``mdi:`` is judged: every other prefix is an icon set someone
added in the frontend, which Phoenix has no list of. Anything less than the whole list judges nothing.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from homeassistant.core import HomeAssistant

from ..component_guard import ComponentNotLoaded, imported_module

MDI_PREFIX = "mdi"
# Logos the frontend draws under the mdi prefix from its own code rather than the list (its ha-icon.ts).
FRONTEND_OWN_ICONS = frozenset({"esphome", "home-assistant", "matter", "mqtt", "music-assistant"})
# What a template or a card's own variables become is known only when they run: Jinja, button-card's
# [[[ ]]], decluttering-card's [[ ]] and config-template-card's ${ }.
_TEMPLATE_MARKERS = ("{{", "{%", "{#", "[[", "${")


def _read_names(static: Path) -> frozenset[str] | None:
    folder = static / "mdi"
    names: set[str] = set()
    try:
        metadata = json.loads((folder / "iconMetadata.json").read_text("utf-8"))
        for part in metadata["parts"]:
            chunk = json.loads((folder / f"{part['file']}.json").read_text("utf-8"))
            # The frontend's build never writes an empty part, so one means a broken list.
            if not isinstance(chunk, dict) or not chunk:
                return None
            names.update(chunk)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return frozenset(names) or None


async def async_mdi_names(hass: HomeAssistant) -> frozenset[str] | None:
    """The mdi icon names the installed frontend draws, or None when it cannot say."""
    try:
        frontend = imported_module("hass_frontend")
        static = Path(frontend.where()) / "static"
    except (ComponentNotLoaded, AttributeError, TypeError):
        return None
    return await hass.async_add_executor_job(_read_names, static)


def unknown_icon(icon: Any, names: frozenset[str] | None) -> bool:
    """Whether an icon is an mdi icon the frontend does not draw. Read as the frontend reads it: the
    part after the first colon is the name, and anything after a second colon is dropped."""
    if names is None or not isinstance(icon, str) or any(marker in icon for marker in _TEMPLATE_MARKERS):
        return False
    prefix, _, rest = icon.partition(":")
    name = rest.split(":", 1)[0]
    return prefix == MDI_PREFIX and bool(name) and name not in names and name not in FRONTEND_OWN_ICONS
