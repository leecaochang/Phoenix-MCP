"""Saving a camera or image picture to a file through call_service.

camera.snapshot, camera.record and image.snapshot write wherever the call's filename points and
Home Assistant allows, www/ included, which it serves without a sign-in. Each needs camera image
access to its targets, may not write into www/, and may not replace a file, at admission and
again when a saved approval runs.
"""

from __future__ import annotations

import os
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.components.camera import Camera
from homeassistant.components.image import ImageEntity
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import service as service_tool
from custom_components.phoenix_mcp.tools.camera import (
    PICTURE_FILE_EXISTS_REFUSAL, PICTURE_FILE_READ_REFUSAL, PICTURE_FILE_SERVED_REFUSAL, picture_file_refusal,
)
from custom_components.phoenix_mcp.version_store import VersionStore
from tests.runtime_fixtures import settings_store

_JPEG = b"\xff\xd8\xff\xe0 jpeg bytes"
_PNG = b"\x89PNG\r\n\x1a\npng"
_CARD = "customElements.define('x-card', class extends HTMLElement {});\n"


class _Camera(Camera):
    """A camera whose picture is a fixed JPEG."""

    def __init__(self, entity_id: str) -> None:
        super().__init__()
        self.entity_id = entity_id
        self._attr_unique_id = entity_id

    async def async_camera_image(self, width=None, height=None) -> bytes:
        return _JPEG


class _Image(ImageEntity):
    """An image entity whose picture is a fixed PNG."""

    _attr_content_type = "image/png"

    def __init__(self, hass: HomeAssistant, entity_id: str) -> None:
        super().__init__(hass)
        self.entity_id = entity_id
        self._attr_unique_id = entity_id
        self._attr_image_last_updated = utcnow()

    async def async_image(self) -> bytes:
        return _PNG


@pytest.fixture
async def home(hass: HomeAssistant, tmp_path):
    """A camera and an image entity, with www/ and a snapshot folder allowed as Home Assistant allows them."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "www").mkdir()
    (tmp_path / "snaps").mkdir()
    hass.config.allowlist_external_dirs = {str(tmp_path / "www"), str(tmp_path / "snaps")}
    assert await async_setup_component(hass, "camera", {})
    assert await async_setup_component(hass, "image", {})
    # Each entity component keeps itself under its domain (its DATA_COMPONENT key).
    await hass.data["camera"].async_add_entities([_Camera("camera.porch")])
    await hass.data["image"].async_add_entities([_Image(hass, "image.doorbell")])
    await hass.async_block_till_done()
    return hass, tmp_path


def _data() -> PhoenixData:
    store = settings_store()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())


def _key(camera_read: str = "allow", **caps: str) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="k", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={d: PermissionNode(state="GREEN") for d in ("camera", "image")}),
        cap_camera_read=camera_read, **caps,
    )


def _args(domain: str, service: str, entity_id: str, filename: str) -> dict:
    return {"service": {"domain": domain, "name": service, "data": {"filename": filename}},
            "targets": [{"kind": "entity", "ids": [entity_id]}]}


_SNAPSHOTS = [("camera", "snapshot", "camera.porch"), ("image", "snapshot", "image.doorbell")]
_ALL = [*_SNAPSHOTS, ("camera", "record", "camera.porch")]


def _text(result: dict) -> str:
    return result["content"][0]["text"]


@pytest.mark.parametrize("domain,service,entity_id", _SNAPSHOTS)
async def test_a_snapshot_outside_www_to_a_new_file_is_saved(home, domain, service, entity_id):
    hass, tmp = home
    target = tmp / "snaps" / "new.img"
    result, outcome, _ = await _call_tool("call_service", _args(domain, service, entity_id, str(target)),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "allowed", result
    assert target.read_bytes() in (_JPEG, _PNG)


@pytest.mark.parametrize("domain,service,entity_id", _ALL)
async def test_without_camera_image_access_nothing_is_written(home, domain, service, entity_id):
    hass, tmp = home
    target = tmp / "snaps" / "new.img"
    key = _key(camera_read="deny")
    assert key.cap_filesystem == "deny"
    result, outcome, _ = await _call_tool("call_service", _args(domain, service, entity_id, str(target)),
                                          key, hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert not target.exists()


@pytest.mark.parametrize("domain,service,entity_id", _ALL)
async def test_the_preview_predicts_the_refusals_of_a_picture_file(home, domain, service, entity_id):
    """dry_run_service refuses what call_service refuses, writing nothing: www/, then no camera access."""
    hass, tmp = home
    target = tmp / "www" / "new.jpg"
    args = {"domain": domain, "service": service, "service_data": {"filename": str(target)}, "entity_id": entity_id}
    result, outcome, _ = await _call_tool("dry_run_service", args, _key(cap_search="allow"), hass, _data())
    assert outcome == "denied", result
    assert _text(result).startswith(PICTURE_FILE_SERVED_REFUSAL)
    result, outcome, _ = await _call_tool("dry_run_service", args, _key(camera_read="deny", cap_search="allow"),
                                          hass, _data())
    assert outcome == "denied", result
    assert not target.exists()


@pytest.mark.parametrize("domain,service,entity_id", _ALL)
async def test_a_new_file_in_www_is_refused(home, domain, service, entity_id):
    hass, tmp = home
    target = tmp / "www" / "new.jpg"
    result, outcome, _ = await _call_tool("call_service", _args(domain, service, entity_id, str(target)),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert _text(result).startswith(PICTURE_FILE_SERVED_REFUSAL)
    assert not target.exists()


@pytest.mark.parametrize("domain,service,entity_id", _ALL)
async def test_a_dashboard_file_in_www_is_not_overwritten(home, domain, service, entity_id):
    hass, tmp = home
    card = tmp / "www" / "card.js"
    card.write_text(_CARD, encoding="utf-8")
    result, outcome, _ = await _call_tool("call_service", _args(domain, service, entity_id, str(card)),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert card.read_text(encoding="utf-8") == _CARD


@pytest.mark.parametrize("spelling", ["snaps/../www/x.jpg", "link/x.jpg", "www"])
async def test_every_way_of_reaching_www_is_refused(home, spelling):
    hass, tmp = home
    (tmp / "link").symlink_to(tmp / "www")
    target = os.path.join(str(tmp), spelling)
    result, outcome, _ = await _call_tool("call_service", _args("camera", "snapshot", "camera.porch", target),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert _text(result).startswith(PICTURE_FILE_SERVED_REFUSAL)
    assert os.listdir(tmp / "www") == []


@pytest.mark.parametrize("domain,service,entity_id", _ALL)
async def test_an_existing_file_outside_www_is_not_replaced(home, domain, service, entity_id):
    hass, tmp = home
    kept = tmp / "snaps" / "kept.jpg"
    kept.write_bytes(b"original")
    result, outcome, _ = await _call_tool("call_service", _args(domain, service, entity_id, str(kept)),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert _text(result).startswith(PICTURE_FILE_EXISTS_REFUSAL)
    assert kept.read_bytes() == b"original"


async def test_a_dangling_link_counts_as_a_file_in_use(home):
    hass, tmp = home
    link = tmp / "snaps" / "dangling.jpg"
    link.symlink_to(tmp / "elsewhere.jpg")
    result, outcome, _ = await _call_tool("call_service", _args("camera", "snapshot", "camera.porch", str(link)),
                                          _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert not (tmp / "elsewhere.jpg").exists()


async def test_a_hidden_camera_is_refused_as_a_snapshot_target(home):
    """A camera the guardrails hide is refused as a snapshot target, and no file is written."""
    hass, tmp = home
    target = tmp / "snaps" / "new.jpg"
    data = _data()
    hass.data[DOMAIN] = data
    await data.rules.async_set(hass, "entities", "camera.porch", "hide")
    result, outcome, _ = await _call_tool("call_service", _args("camera", "snapshot", "camera.porch", str(target)),
                                          _key(), hass, data)
    await hass.async_block_till_done()
    assert outcome == "denied", result
    # A hidden camera reads as one that does not exist.
    assert _text(result) == "Entity not found."
    assert not target.exists()
    # The picture-file check behind scope refuses it by the picture read as well.
    assert await picture_file_refusal("camera", "snapshot", {"filename": str(target)}, ["camera.porch"], _key(), hass) == (
        PICTURE_FILE_READ_REFUSAL, "denied")


async def test_the_executor_refuses_a_file_that_appeared_while_waiting(home):
    """A saved approval runs the executor alone; a file made since admission is not replaced."""
    hass, tmp = home
    later = tmp / "snaps" / "later.jpg"
    later.write_bytes(b"made while the approval waited")
    result, outcome, _ = await service_tool._execute_call_service(
        {"domain": "camera", "service": "snapshot", "entity_id": ["camera.porch"],
         "service_data": {"filename": str(later)}}, _key(), hass, _data())
    await hass.async_block_till_done()
    assert outcome == "denied", result
    assert later.read_bytes() == b"made while the approval waited"


async def test_the_executor_refuses_www_and_a_lost_capability(home):
    hass, tmp = home
    for key, filename in ((_key(), tmp / "www" / "x.jpg"), (_key(camera_read="deny"), tmp / "snaps" / "x.jpg")):
        result, outcome, _ = await service_tool._execute_call_service(
            {"domain": "camera", "service": "snapshot", "entity_id": ["camera.porch"],
             "service_data": {"filename": str(filename)}}, key, hass, _data())
        await hass.async_block_till_done()
        assert outcome == "denied", result
        assert not filename.exists()
