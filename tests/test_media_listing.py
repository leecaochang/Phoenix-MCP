"""media_player.browse_media and search_media answers through call_service, as plain data the key may reach."""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.components.media_player import BrowseMedia, MediaClass, SearchMedia
from homeassistant.core import SupportsResponse
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

PLAYER = "media_player.daemon"
STATION = "media-source://radio_browser/0b0b0b0b-1111-2222-3333-444444444444"


def _item(content_id: str, title: str, *, can_play: bool = True) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.MUSIC, media_content_id=content_id, media_content_type="audio/mpeg",
                       title=title, can_play=can_play, can_expand=not can_play,
                       thumbnail="/api/media_player_proxy/x?token=secret-token")


def _key(*readable: str, **caps) -> AccessKeyRecord:
    entities = {PLAYER: PermissionNode(state="GREEN"), **{e: PermissionNode(state="YELLOW") for e in readable}}
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=PermissionTree(entities=entities), cap_service_response="allow", **caps)


def _data() -> PhoenixData:
    store = MagicMock()
    store.get_settings.return_value = SimpleNamespace()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())


def _entity(hass, entity_id: str) -> None:
    domain, object_id = entity_id.split(".")
    er.async_get(hass).async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
    hass.states.async_set(entity_id, "idle")


@pytest.fixture
async def answer(hass):
    """A player whose browse and search answer with what the test sets."""
    assert await async_setup_component(hass, "media_player", {})
    _entity(hass, PLAYER)
    _entity(hass, "camera.porch")
    _entity(hass, "camera.garage")
    holder = SimpleNamespace(value=None)

    async def respond(call):
        return {PLAYER: holder.value}

    hass.services.async_register("media_player", "browse_media", respond, supports_response=SupportsResponse.ONLY)
    hass.services.async_register("media_player", "search_media", respond, supports_response=SupportsResponse.ONLY)
    return holder


async def _call(hass, service: str, key: AccessKeyRecord, data: dict | None = None) -> dict:
    content, outcome, _ = await _call_tool("call_service", {
        "service": {"domain": "media_player", "name": service, "data": data or {}},
        "targets": [{"kind": "entity", "ids": [PLAYER]}],
    }, key, hass, _data())
    assert outcome == "allowed", content
    return json.loads(content["content"][0]["text"])["service_response"][PLAYER]


def _folder(*children: BrowseMedia) -> BrowseMedia:
    return BrowseMedia(media_class=MediaClass.DIRECTORY, media_content_id="media-source://radio_browser/country/TH",
                       media_content_type="", title="Thailand", can_play=False, can_expand=True, children=list(children))


async def test_a_browsed_folder_lists_its_stations_as_data(hass, answer):
    answer.value = _folder(_item(STATION, "106 Family News Radio"), _item("app:radio", "Radio app"))
    listed = await _call(hass, "browse_media", _key(), {"media_content_id": "media-source://radio_browser/country/TH"})
    assert listed["title"] == "Thailand" and listed["can_expand"] is True
    assert [child["media_content_id"] for child in listed["children"]] == [STATION, "app:radio"]
    assert listed["children"][0] == {
        "title": "106 Family News Radio", "media_class": "music", "media_content_type": "audio/mpeg",
        "media_content_id": STATION, "can_play": True, "can_expand": False, "can_search": False,
    }
    assert "more" not in listed


async def test_thumbnails_and_their_tokens_are_left_out(hass, answer):
    answer.value = _folder(_item(STATION, "106 Family News Radio"))
    text = json.dumps(await _call(hass, "browse_media", _key()))
    assert "thumbnail" not in text and "secret-token" not in text


@pytest.mark.parametrize(("child", "caps", "readable"), [
    pytest.param("media-source://camera/camera.porch", {}, ("camera.porch",), id="camera-without-picture-access"),
    pytest.param("media-source://camera/camera.garage", {"cap_camera_read": "allow"}, ("camera.porch",), id="camera-out-of-scope"),
    pytest.param("media-source://immich/album/1", {}, (), id="private-library"),
    pytest.param("media-source://nest/device/1", {"cap_camera_read": "allow"}, (), id="recording-without-a-readable-camera"),
])
async def test_an_item_the_key_cannot_reach_is_left_out_without_a_trace(hass, answer, child, caps, readable):
    answer.value = _folder(_item(STATION, "106 Family News Radio"), _item(child, "Hidden thing"))
    listed = await _call(hass, "browse_media", _key(*readable, **caps))
    assert [item["media_content_id"] for item in listed["children"]] == [STATION]
    assert "Hidden thing" not in json.dumps(listed) and "more" not in listed


async def test_a_camera_the_key_may_see_is_listed(hass, answer):
    answer.value = _folder(_item("media-source://camera/camera.porch", "Porch"))
    listed = await _call(hass, "browse_media", _key("camera.porch", cap_camera_read="allow"))
    assert [item["title"] for item in listed["children"]] == ["Porch"]


async def test_a_long_list_is_cut_and_says_how_many_more(hass, answer, monkeypatch):
    from custom_components.phoenix_mcp.tools import media_listing

    monkeypatch.setattr(media_listing, "MEDIA_LISTING_ITEMS_MAX", 2)
    answer.value = _folder(*(_item(f"{STATION}{n}", f"Station {n}") for n in range(5)),
                           _item("media-source://immich/album/1", "Hidden thing"))
    listed = await _call(hass, "browse_media", _key())
    assert [item["title"] for item in listed["children"]] == ["Station 0", "Station 1"]
    # Only reachable items are counted.
    assert listed["more"] == 3


async def test_search_results_are_data_and_filtered_too(hass, answer):
    answer.value = SearchMedia(result=[_item(STATION, "106 Family News Radio"),
                                       _item("media-source://immich/album/1", "Hidden thing")])
    listed = await _call(hass, "search_media", _key(), {"search_query": "106"})
    assert [item["media_content_id"] for item in listed["result"]] == [STATION]


async def test_another_response_is_left_as_it_was(hass, answer):
    answer.value = {"queue": ["one", "two"]}
    assert await _call(hass, "browse_media", _key()) == {"queue": ["one", "two"]}
