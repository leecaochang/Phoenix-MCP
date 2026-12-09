"""Tests for HassMediaSearchAndPlay searching a player before playing."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.media_player import BrowseMedia, MediaClass, MediaPlayerEntityFeature, SearchMedia
from homeassistant.core import SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite

TOOL = "media_player__HassMediaSearchAndPlay"
SEARCHABLE = int(MediaPlayerEntityFeature.SEARCH_MEDIA | MediaPlayerEntityFeature.PLAY_MEDIA)
PLAIN = int(MediaPlayerEntityFeature.PLAY_MEDIA)


def _access_key(state: str = "GREEN") -> AccessKeyRecord:
    tree = PermissionTree(domains={"media_player": PermissionNode(state=state)})
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
                           created_by="u", permissions=tree)


def _album(uri: str, title: str) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.ALBUM, media_content_id=uri, media_content_type="music",
                       title=title, can_play=True, can_expand=True)


class Player:
    """Real states and stand-ins for the two services the tool calls."""

    def __init__(self, hass) -> None:
        self.hass, self.searches, self.plays, self.results = hass, [], [], [_album("library://album/1", "Rumours")]

    def add(self, name: str, features: int) -> str:
        entity_id = f"media_player.{name}"
        er.async_get(self.hass).async_get_or_create("media_player", "test", name, suggested_object_id=name,
                                                    original_name=name.title())
        self.hass.states.async_set(entity_id, "idle", {"friendly_name": name.title(), "supported_features": features})
        return entity_id

    async def search(self, call):
        self.searches.append(call)
        return {call.data["entity_id"]: SearchMedia(result=self.results)}

    async def play(self, call):
        self.plays.append(call)


@pytest.fixture
async def player(hass):
    """Stand-in services over real states on a set-up media_player, with MESA switched off."""
    assert await async_setup_component(hass, "media_player", {})
    stub = Player(hass)
    data = MagicMock()
    hass.data[DOMAIN] = data
    hass.services.async_register("media_player", "search_media", stub.search, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("media_player", "play_media", stub.play)
    return stub


async def test_plays_the_first_search_result(hass, player):
    entity_id = player.add("kitchen", SEARCHABLE)
    content, outcome, _ = await _call_tool(
        TOOL, {"name": "Kitchen", "search_query": "Fleetwood Mac - Rumours", "media_class": "album"},
        _access_key(), hass, MagicMock())
    assert outcome == "allowed", content
    assert player.searches[0].data["search_query"] == "Fleetwood Mac - Rumours"
    assert player.searches[0].data["media_filter_classes"] == ["album"]
    assert player.plays[0].data["media_content_id"] == "library://album/1"
    assert player.plays[0].data["entity_id"] == [entity_id]


async def test_no_results_tells_the_agent_how_to_search_and_plays_nothing(hass, player):
    player.add("kitchen", SEARCHABLE)
    player.results = []
    content, outcome, _ = await _call_tool(
        TOOL, {"name": "Kitchen", "search_query": "Rumours Fleetwood Mac"}, _access_key(), hass, MagicMock())
    assert outcome == "invalid_request"
    assert "Artist - Title" in content["content"][0]["text"]
    # Nothing can have changed, so an agent turn may retry instead of stopping.
    assert isinstance(content, RefusedBeforeWrite)
    assert player.plays == []


async def test_a_failed_search_plays_nothing(hass, player):
    player.add("kitchen", SEARCHABLE)
    from homeassistant.exceptions import HomeAssistantError

    async def _fails(call):
        raise HomeAssistantError("boom")

    hass.services.async_register("media_player", "search_media", _fails, supports_response=SupportsResponse.ONLY)
    content, outcome, _ = await _call_tool(
        TOOL, {"name": "Kitchen", "search_query": "Rumours"}, _access_key(), hass, MagicMock())
    assert outcome == "invalid_request"
    assert isinstance(content, RefusedBeforeWrite)
    assert "boom" not in json.dumps(content)
    assert player.plays == []


@pytest.mark.parametrize(("features", "query"), [(PLAIN, "Rumours"), (SEARCHABLE, "http://example.test/a.mp3")])
async def test_a_player_without_search_or_a_url_plays_directly(hass, player, features, query):
    player.add("kitchen", features)
    content, outcome, _ = await _call_tool(
        TOOL, {"name": "Kitchen", "search_query": query}, _access_key(), hass, MagicMock())
    assert outcome == "allowed", content
    assert player.searches == []
    assert player.plays[0].data["media_content_id"] == query
    assert player.plays[0].data["media_content_type"] == "music"


async def test_a_read_only_player_is_neither_searched_nor_played(hass, player):
    player.add("kitchen", SEARCHABLE)
    _, outcome, _ = await _call_tool(
        TOOL, {"name": "Kitchen", "search_query": "Rumours"}, _access_key("YELLOW"), hass, MagicMock())
    assert outcome == "denied"
    assert player.searches == [] and player.plays == []


class TestSource:
    """Choosing between a Music Assistant library and a connected streaming service."""

    def speaker(self, hass, player, *, platform: str = "music_assistant") -> str:
        entry = MockConfigEntry(domain=platform)
        entry.add_to_hass(hass)
        registry = er.async_get(hass)
        row = registry.async_get_or_create("media_player", platform, "den", suggested_object_id="den",
                                           original_name="Den", config_entry=entry)
        hass.states.async_set(row.entity_id, "idle", {"supported_features": SEARCHABLE})
        self.entry_id = entry.entry_id
        return row.entity_id

    def stub(self, hass, albums: list[str]) -> list:
        searches: list = []

        async def _search(call):
            searches.append(call)
            uris = [uri for uri in albums if not call.data["library_only"] or uri.startswith("library://")]
            return {"albums": [{"uri": uri} for uri in uris], "tracks": []}

        hass.services.async_register("music_assistant", "search", _search, supports_response=SupportsResponse.ONLY)
        return searches

    @pytest.mark.parametrize(("source", "library_only", "uri"), [
        ("library", True, "library://album/1"), ("streaming", False, "ytmusic--a://album/2"),
    ])
    async def test_plays_from_the_named_source(self, hass, player, source, library_only, uri):
        entity_id = self.speaker(hass, player)
        searches = self.stub(hass, ["library://album/1", "ytmusic--a://album/2"])
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Den", "search_query": "Rumours", "media_class": "album", "source": source},
            _access_key(), hass, MagicMock())
        assert outcome == "allowed", content
        assert searches[0].data["config_entry_id"] == self.entry_id
        assert searches[0].data["library_only"] is library_only
        assert searches[0].data["media_type"] == ["album"]
        assert player.searches == []
        assert player.plays[0].data["media_content_id"] == uri
        assert player.plays[0].data["entity_id"] == [entity_id]

    async def test_streaming_does_not_fall_back_to_the_library(self, hass, player):
        self.speaker(hass, player)
        self.stub(hass, ["library://album/1"])
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Den", "search_query": "Rumours", "source": "streaming"},
            _access_key(), hass, MagicMock())
        assert outcome == "invalid_request"
        assert isinstance(content, RefusedBeforeWrite)
        assert player.plays == []

    async def test_a_speaker_outside_music_assistant_is_refused(self, hass, player):
        self.speaker(hass, player, platform="cast")
        searches = self.stub(hass, ["library://album/1"])
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Den", "search_query": "Rumours", "source": "library"},
            _access_key(), hass, MagicMock())
        assert outcome == "invalid_request"
        assert "Music Assistant speaker" in content["content"][0]["text"]
        assert searches == [] and player.plays == []

    async def test_an_unknown_source_is_refused(self, hass, player):
        self.speaker(hass, player)
        searches = self.stub(hass, ["library://album/1"])
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Den", "search_query": "Rumours", "source": "everywhere"},
            _access_key(), hass, MagicMock())
        assert outcome == "invalid_request"
        assert searches == [] and player.plays == []

    async def test_a_read_only_speaker_is_neither_searched_nor_played(self, hass, player):
        self.speaker(hass, player)
        searches = self.stub(hass, ["library://album/1"])
        _, outcome, _ = await _call_tool(
            TOOL, {"name": "Den", "search_query": "Rumours", "source": "library"},
            _access_key("YELLOW"), hass, MagicMock())
        assert outcome == "denied"
        assert searches == [] and player.plays == []


class TestSharedName:
    """One speaker listed twice, once per integration, under the same name."""

    async def test_the_searchable_player_is_used(self, hass, player):
        wanted = player.add("kitchen", SEARCHABLE)
        twin = "media_player.kitchen_two"
        er.async_get(hass).async_get_or_create("media_player", "other", "two", suggested_object_id="kitchen_two",
                                               original_name="KITCHEN")
        hass.states.async_set(twin, "idle", {"supported_features": PLAIN})
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Kitchen", "search_query": "Rumours"}, _access_key(), hass, MagicMock())
        assert outcome == "allowed", content
        assert player.plays[0].data["entity_id"] == [wanted]

    @pytest.mark.parametrize("features", [PLAIN, SEARCHABLE])
    async def test_a_real_ambiguity_is_named_and_nothing_plays(self, hass, player, features):
        first = player.add("kitchen", features)
        twin = "media_player.kitchen_two"
        er.async_get(hass).async_get_or_create("media_player", "other", "two", suggested_object_id="kitchen_two",
                                               original_name="Kitchen")
        hass.states.async_set(twin, "idle", {"supported_features": features})
        content, outcome, _ = await _call_tool(
            TOOL, {"name": "Kitchen", "search_query": "Rumours"}, _access_key(), hass, MagicMock())
        text = content["content"][0]["text"]
        assert outcome == "invalid_request"
        assert first in text and twin in text
        assert isinstance(content, RefusedBeforeWrite)
        assert player.plays == [] and player.searches == []


BROWSABLE = int(MediaPlayerEntityFeature.BROWSE_MEDIA | MediaPlayerEntityFeature.PLAY_MEDIA)
STATION = "media-source://radio_browser/0b0b0b0b-1111-2222-3333-444444444444"


class TestMediaSources:
    """A player that cannot search plays what the open media sources find: local media, then radio stations."""

    @pytest.fixture
    async def sources(self, hass, player, tmp_path):
        """Real local media under tmp_path, and a Radio Browser source that finds one station."""
        hass.config.media_dirs = {"local": str(tmp_path)}
        assert await async_setup_component(hass, "media_source", {})
        from homeassistant.components.media_source import BrowseMediaSource, MediaSource
        from homeassistant.components.media_source.const import DATA_MEDIA_SOURCE_PLATFORMS

        class Radio(MediaSource):
            """Stand-in for Radio Browser's source: a folder, which cannot play, then one station."""

            name = "Radio Browser"
            queries: list = []

            async def async_search_media(self, item, query):
                Radio.queries.append(query)
                station = BrowseMediaSource(
                    domain="radio_browser", identifier=STATION.rsplit("/", 1)[-1], media_class=MediaClass.MUSIC,
                    media_content_type="audio/mpeg", title="106 Family News Radio", can_play=True, can_expand=False)
                folder = BrowseMediaSource(
                    domain="radio_browser", identifier="country/NZ", media_class=MediaClass.DIRECTORY,
                    media_content_type="", title="106 Family News Radio stations", can_play=False, can_expand=True)
                return SearchMedia(result=[folder, station])

        # Radio Browser's library is not installed here, so its processed platform is seeded
        # where media_source's lazy lookup keeps it.
        hass.data[DATA_MEDIA_SOURCE_PLATFORMS]._processed["radio_browser"] = Radio("radio_browser")
        hass.config.components.add("radio_browser")
        return Radio

    async def _play(self, hass, args):
        return await _call_tool(TOOL, {"name": "Daemon", **args}, _access_key(), hass, MagicMock())

    async def test_a_radio_station_is_found_and_played(self, hass, player, sources):
        entity_id = player.add("daemon", BROWSABLE)
        content, outcome, _ = await self._play(hass, {"search_query": "106 Family News Radio"})
        assert outcome == "allowed", content
        assert sources.queries[0].search_query == "106 Family News Radio"
        assert player.plays[0].data["media_content_id"] == STATION
        assert player.plays[0].data["media_content_type"] == "audio/mpeg"
        assert player.plays[0].data["entity_id"] == [entity_id]
        assert player.searches == []

    async def test_local_media_comes_before_radio(self, hass, player, sources, tmp_path):
        player.add("daemon", BROWSABLE)
        (tmp_path / "Rumours.mp3").write_bytes(b"")
        content, outcome, _ = await self._play(hass, {"search_query": "rumours"})
        assert outcome == "allowed", content
        assert player.plays[0].data["media_content_id"] == "media-source://media_source/local/Rumours.mp3"
        assert sources.queries == []

    async def test_a_channel_is_looked_for_among_radio_stations_only(self, hass, player, sources, tmp_path):
        player.add("daemon", BROWSABLE)
        (tmp_path / "106 Family News Radio.mp3").write_bytes(b"")
        content, outcome, _ = await self._play(hass, {"search_query": "106 Family News Radio", "media_class": "channel"})
        assert outcome == "allowed", content
        assert player.plays[0].data["media_content_id"] == STATION

    async def test_a_video_is_never_looked_for_among_radio_stations(self, hass, player, sources):
        player.add("daemon", BROWSABLE)
        content, outcome, _ = await self._play(hass, {"search_query": "Holiday", "media_class": "video"})
        assert outcome == "allowed", content
        assert sources.queries == []
        # Nothing matched, so the player gets the text as before.
        assert player.plays[0].data["media_content_id"] == "Holiday"

    @pytest.mark.fail_open("the radio source search raises an error")
    async def test_a_failing_source_is_skipped_and_the_text_is_played(self, hass, player, sources):
        from homeassistant.components.media_player import BrowseError

        async def _fails(self, item, query):
            raise BrowseError("Radio Browser is down")

        sources.async_search_media = _fails
        player.add("daemon", BROWSABLE)
        content, outcome, _ = await self._play(hass, {"search_query": "106 Family News Radio"})
        assert outcome == "allowed", content
        assert player.plays[0].data["media_content_id"] == "106 Family News Radio"

    async def test_a_player_that_cannot_browse_is_given_the_text(self, hass, player, sources):
        player.add("daemon", PLAIN)
        content, outcome, _ = await self._play(hass, {"search_query": "106 Family News Radio"})
        assert outcome == "allowed", content
        assert sources.queries == []
        assert player.plays[0].data["media_content_id"] == "106 Family News Radio"

    async def test_a_read_only_player_searches_nothing(self, hass, player, sources):
        player.add("daemon", BROWSABLE)
        _, outcome, _ = await _call_tool(
            TOOL, {"name": "Daemon", "search_query": "106 Family News Radio"}, _access_key("YELLOW"), hass, MagicMock())
        assert outcome == "denied"
        assert sources.queries == [] and player.plays == []


async def test_a_camera_stream_is_not_played_without_camera_access_as_call_service_refuses_it(hass, player):
    """The native tool judges the media ID like call_service does: a camera stream needs the camera capability."""
    entity_id = player.add("den", PLAIN)
    key = _access_key()
    assert key.cap_camera_read != "allow"
    query = "media-source://camera/camera.front_door"
    content, outcome, _ = await _call_tool(TOOL, {"name": "Den", "search_query": query}, key, hass, MagicMock())
    assert outcome == "denied", content
    assert player.plays == []
    content, outcome, _ = await _call_tool("call_service", {
        "service": {"domain": "media_player", "name": "play_media",
                    "data": {"media_content_id": query, "media_content_type": "video"}},
        "targets": [{"kind": "entity", "ids": [entity_id]}]}, key, hass, MagicMock())
    assert outcome == "denied", content
    assert player.plays == []


async def test_a_stream_that_never_starts_is_reported_and_remembered(hass, player):
    player.add("kitchen", PLAIN)

    async def hang(call):
        await asyncio.sleep(30)

    hass.services.async_register("media_player", "play_media", hang)
    arguments = {"name": "Kitchen", "search_query": "https://radio.example/live"}
    with patch("custom_components.phoenix_mcp.tools.native.PROXY_TIMEOUT_SECONDS", 0.05):
        first = await _call_tool(TOOL, arguments, _access_key(), hass, MagicMock())
        second = await _call_tool(TOOL, arguments, _access_key(), hass, MagicMock())
    assert isinstance(first[0], RefusedBeforeWrite) and "nothing is playing" in first[0]["content"][0]["text"]
    assert isinstance(second[0], RefusedBeforeWrite) and "could not start a stream" in second[0]["content"][0]["text"]
