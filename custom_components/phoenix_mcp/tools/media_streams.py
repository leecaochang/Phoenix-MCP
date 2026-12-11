"""Remember which players could not start a stream, and say so instead of dispatching it again.

Some players (an Apple HomePod behind Home Assistant's Apple TV integration is one) take a play_media
stream call and never start playing, or refuse the stream outright. The call then hangs, so it is
cancelled when the wait for it ends. A cancelled play changes nothing lasting, so it is reported as a plain
failure rather than an unknown outcome, and the player is remembered for an hour so the next try
says why it is refused before anything is sent.
"""

from __future__ import annotations

import time
from typing import Any
from weakref import WeakKeyDictionary

from homeassistant.core import HomeAssistant

from ..const import STREAM_FAILURE_MEMORY_SECONDS

_FAILED: WeakKeyDictionary[HomeAssistant, dict[str, float]] = WeakKeyDictionary()
_PLAYING = frozenset({"playing", "buffering"})
_NOT_SUPPORTED = "streaming the requested media is not supported"


def is_stream_play(domain: str, service: str, service_data: Any) -> bool:
    """Whether the call plays an internet stream: play_media with a web address or a radio station."""
    if (domain, service) != ("media_player", "play_media") or not isinstance(service_data, dict):
        return False
    media_id = service_data.get("media_content_id")
    return isinstance(media_id, str) and media_id.lower().startswith(
        ("http://", "https://", "media-source://radio_browser"))


def remember_failure(hass: HomeAssistant, entity_ids: list[str]) -> None:
    """Remember these players could not start a stream, for STREAM_FAILURE_MEMORY_SECONDS."""
    failed = _FAILED.setdefault(hass, {})
    now = time.monotonic()
    for entity_id in entity_ids:
        failed[entity_id] = now


def refusal(hass: HomeAssistant, domain: str, service: str, service_data: Any, entity_ids: list[str]) -> str | None:
    """The sentence refusing a stream to a player that recently could not start one, or None."""
    failed = _FAILED.get(hass)
    if not failed or not is_stream_play(domain, service, service_data):
        return None
    now = time.monotonic()
    names = []
    for entity_id in entity_ids:
        since = failed.get(entity_id)
        if since is None:
            continue
        if now - since > STREAM_FAILURE_MEMORY_SECONDS:
            del failed[entity_id]
            continue
        state = hass.states.get(entity_id)
        names.append(str(state.attributes.get("friendly_name") or entity_id) if state else entity_id)
    if not names:
        return None
    return (f"{', '.join(names)} could not start a stream a short while ago, so nothing was sent. "
            "Home Assistant cannot play internet radio on that kind of player. "
            "Nothing was played; offer the user another player.")


def never_started(hass: HomeAssistant, domain: str, service: str, entity_ids: list[str]) -> bool:
    """Whether a play_media call reached no player: none of them plays or buffers.

    Such a call is cancelled when the wait for it ends. One that plays is left alone, because some
    players answer only when the stream ends, and cancelling them would stop the music.
    """
    if (domain, service) != ("media_player", "play_media"):
        return False
    states = [hass.states.get(entity_id) for entity_id in entity_ids]
    return not any(state is not None and state.state in _PLAYING for state in states)


def stopped_play(hass: HomeAssistant, domain: str, service: str, service_data: Any, entity_ids: list[str]) -> str:
    """The sentence for a play cancelled because it never started; remembers a player that failed a stream."""
    if is_stream_play(domain, service, service_data):
        remember_failure(hass, entity_ids)
    return ("The player did not start playing within the time limit, so the call was cancelled and "
            "nothing is playing. It may not be able to play this kind of stream through Home Assistant; "
            "offer the user another player.")


def refused_stream(hass: HomeAssistant, domain: str, service: str, service_data: Any, entity_ids: list[str],
                   error: Exception) -> str | None:
    """A sentence when Home Assistant refused a stream as unsupported, else None; remembers the player."""
    if not is_stream_play(domain, service, service_data) or _NOT_SUPPORTED not in str(error).lower():
        return None
    remember_failure(hass, entity_ids)
    return ("This player cannot play that stream through Home Assistant, so nothing was played. "
            "Offer the user another player.")
