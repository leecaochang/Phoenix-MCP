"""Phoenix MCP's conversation platform: the voice agent's entity, owned by voice_agent.py.

The entity exists only while the voice agent is fully configured; voice_agent.async_sync_voice_agent
adds or removes it through the callback kept here.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from .const import DOMAIN


async def async_setup_entry(hass: HomeAssistant, config_entry: Any, async_add_entities: Any) -> None:
    """Keep the add callback and add the entity now if the voice agent is already configured."""
    data = hass.data.get(DOMAIN)
    if data is None:
        return
    data.async_add_voice_entity = async_add_entities
    if data.async_sync_voice_agent is not None:
        data.async_sync_voice_agent()
