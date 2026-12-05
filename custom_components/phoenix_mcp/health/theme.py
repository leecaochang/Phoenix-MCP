"""A default theme that no longer exists: Home Assistant shows its own theme instead, without a word.

The frontend keeps the chosen default light and dark themes in its own store. When the theme a
store names is gone (renamed or removed from YAML), Home Assistant falls back to its own theme in
memory and keeps the old name stored. The check compares the stored names with the themes loaded
now; the reset stores Home Assistant's own theme through frontend.set_theme, as Settings does.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.frontend import (
    DATA_DEFAULT_DARK_THEME, DATA_DEFAULT_THEME, DATA_THEMES, DATA_THEMES_STORE, DEFAULT_THEME, VALUE_NO_THEME,
)
from homeassistant.core import HomeAssistant

from .context import ScanContext
from .findings import Finding
from .fixes import security_fix

THEME_MODES = ("light", "dark")
_STORED_KEY = {"light": DATA_DEFAULT_THEME, "dark": DATA_DEFAULT_DARK_THEME}


async def missing_themes(hass: HomeAssistant) -> dict[str, str]:
    """The stored default theme of each mode that names no loaded theme, by mode."""
    store = hass.data.get(DATA_THEMES_STORE)
    if store is None:
        return {}
    stored = await store.async_load()
    if not isinstance(stored, dict):
        return {}
    loaded = hass.data.get(DATA_THEMES) or {}
    missing = {}
    for mode, key in _STORED_KEY.items():
        name = stored.get(key)
        if isinstance(name, str) and name and name not in (DEFAULT_THEME, VALUE_NO_THEME) and name not in loaded:
            missing[mode] = name
    return missing


async def themes(ctx: ScanContext) -> list[Finding]:
    """A stored default light or dark theme that no longer exists."""
    ctx.cover("tidy").checked += 1
    return [
        Finding("tidy", "theme_missing", "low", "system", f"theme_{mode}", name,
                params={"theme": name, "mode": mode}, fix=security_fix("theme_reset", mode))
        for mode, name in (await missing_themes(ctx.hass)).items()
    ]


def reset_call(mode: str) -> dict[str, Any]:
    """frontend.set_theme data storing Home Assistant's own theme for a mode: the default, or no dark theme."""
    return {"name": DEFAULT_THEME if mode == "light" else VALUE_NO_THEME, "mode": mode}
