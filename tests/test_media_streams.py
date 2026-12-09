"""A player that could not start a stream is refused another one for a while, and only for streams."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from custom_components.phoenix_mcp.const import STREAM_FAILURE_MEMORY_SECONDS
from custom_components.phoenix_mcp.tools import media_streams

RADIO = {"media_content_id": "media-source://radio_browser/abc", "media_content_type": "audio/mpeg"}
FILE = {"media_content_id": "media-source://media_source/local/a.mp3", "media_content_type": "audio/mpeg"}


@pytest.mark.parametrize(("domain", "service", "data", "expected"), [
    ("media_player", "play_media", RADIO, True),
    ("media_player", "play_media", {"media_content_id": "HTTPS://radio.example/live"}, True),
    ("media_player", "play_media", {"media_content_id": "http://radio.example/live"}, True),
    ("media_player", "play_media", FILE, False),
    ("media_player", "play_media", {"media_content_id": "Love Radio"}, False),
    ("media_player", "play_media", {"media_content_id": 5}, False),
    ("media_player", "play_media", None, False),
    ("media_player", "media_stop", RADIO, False),
    ("light", "play_media", RADIO, False),
])
def test_only_a_web_stream_or_radio_station_counts_as_a_stream(domain, service, data, expected):
    assert media_streams.is_stream_play(domain, service, data) is expected


def test_a_remembered_player_is_refused_a_stream_until_the_memory_runs_out(hass):
    hass.states.async_set("media_player.kitchen", "idle", {"friendly_name": "Kitchen Homepod"})
    media_streams.remember_failure(hass, ["media_player.kitchen"])
    refusal = media_streams.refusal(hass, "media_player", "play_media", RADIO, ["media_player.kitchen"])
    assert refusal is not None and "Kitchen Homepod" in refusal
    # Another player, and a file on the same player, are not refused.
    assert media_streams.refusal(hass, "media_player", "play_media", RADIO, ["media_player.other"]) is None
    assert media_streams.refusal(hass, "media_player", "play_media", FILE, ["media_player.kitchen"]) is None
    with patch.object(media_streams.time, "monotonic", return_value=media_streams.time.monotonic() + STREAM_FAILURE_MEMORY_SECONDS + 1):
        assert media_streams.refusal(hass, "media_player", "play_media", RADIO, ["media_player.kitchen"]) is None
    assert media_streams.refusal(hass, "media_player", "play_media", RADIO, ["media_player.kitchen"]) is None


def test_the_memory_belongs_to_one_instance(hass):
    media_streams.remember_failure(hass, ["media_player.kitchen"])
    assert media_streams.refusal(hass, "media_player", "play_media", RADIO, ["media_player.kitchen"]) is not None


def test_an_unsupported_stream_error_is_recognised_only_for_a_stream(hass):
    error = Exception("Streaming the requested media is not supported")
    assert media_streams.refused_stream(hass, "media_player", "play_media", FILE, ["media_player.a"], error) is None
    assert media_streams.refused_stream(hass, "media_player", "play_media", RADIO, ["media_player.a"],
                                        Exception("The bridge did not answer")) is None
    assert media_streams.refused_stream(hass, "media_player", "play_media", RADIO, ["media_player.a"], error)
