"""Model provider clients for Agent Chat, voice and AI Task.

The package takes no external Python dependency: the Anthropic Messages API and
the OpenAI-compatible provider APIs are spoken over raw aiohttp via Home
Assistant's shared client session, parsing streaming SSE by hand. A provider API
key is loaded from a dedicated secrets Store and is never logged, persisted into
a transcript, or echoed in an error payload.

Home Assistant takes any integration's ``llm`` module for a platform that adds tools to its own Assist
API, which ``async_get_tools`` answers: Phoenix adds none there.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant


def async_get_tools(hass: HomeAssistant, llm_context: Any, api_id: str) -> None:
    """Home Assistant's question to an LLM tools platform: no tools and no prompt for its own Assist API."""
    return None
