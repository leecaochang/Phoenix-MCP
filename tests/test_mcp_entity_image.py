"""Tests for get_entity_image, the scoped picture read of camera and image entities."""

from __future__ import annotations

import asyncio
import importlib
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import MESA_MODE_ADVISORY, MESA_MODE_OFF
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord



@pytest.fixture(autouse=True)
async def picture_components(hass) -> None:
    """Set up Core's camera and image components, as a running Home Assistant has them."""
    _camera_module()
    assert await async_setup_component(hass, "camera", {})
    assert await async_setup_component(hass, "image", {})


def _data(*, mesa_mode: str = MESA_MODE_OFF, mesa: object | None = None) -> PhoenixData:
    store = MagicMock()
    store.get_settings.return_value = SimpleNamespace(mesa_mode=mesa_mode)
    return PhoenixData(
        store=store,
        rate_limiter=MagicMock(),
        audit=MagicMock(),
        mesa=mesa,
        mesa_setup_failed=False,
    )


def _access_key(*, camera: str = "allow", camera_scope: str = "GREEN", image_scope: str = "GREEN") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="camera-test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        cap_camera_read=camera,
        permissions=PermissionTree(
            domains={"camera": PermissionNode(state=camera_scope), "image": PermissionNode(state=image_scope)},
        ),
    )


def _camera_module():
    """Load HA's camera module without requiring its optional JPEG library."""
    turbojpeg = SimpleNamespace(TurboJPEG=type("TurboJPEG", (), {}))
    sys.modules.setdefault("turbojpeg", turbojpeg)
    return importlib.import_module("homeassistant.components.camera")


async def _camera(hass, entity_id: str = "camera.front_door", content: bytes = b"jpeg-bytes",
                  content_type: str = "image/jpeg", delay: float = 0):
    """A real camera entity in Core's camera component; each snapshot request is counted."""

    class _Camera(_camera_module().Camera):
        def __init__(self) -> None:
            super().__init__()
            self.entity_id = entity_id
            self.content = content
            self.content_type = content_type
            self.fetches: list[tuple] = []

        async def async_camera_image(self, width=None, height=None) -> bytes | None:
            self.fetches.append((width, height))
            await asyncio.sleep(delay)
            return self.content

    camera = _Camera()
    await hass.data["camera"].async_add_entities([camera])
    return camera


async def _image(hass, entity_id: str = "image.doorbell", content: bytes | None = None,
                 content_type: str = "image/png", error: Exception | None = None, delay: float = 0):
    """A real image entity in Core's image component; each picture request is counted."""
    from homeassistant.components.image import ImageEntity

    class _Image(ImageEntity):
        def __init__(self) -> None:
            super().__init__(hass)
            self.entity_id = entity_id
            self.content = _png() if content is None else content
            self._attr_content_type = content_type
            self._attr_image_last_updated = utcnow()
            self.fetches = 0

        async def async_image(self) -> bytes | None:
            self.fetches += 1
            await asyncio.sleep(delay)
            if error is not None:
                raise error
            return self.content

    picture = _Image()
    await hass.data["image"].async_add_entities([picture])
    return picture


async def test_returns_standard_mcp_image_content(hass) -> None:
    camera = await _camera(hass)
    result, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"},
        _access_key(), hass, _data(), "req-1", None,
    )

    assert outcome == "allowed"
    assert resource == "camera.front_door"
    assert result.get("isError") is None
    assert result["content"][0]["type"] == "text"
    image_block = result["content"][1]
    assert image_block["type"] == "image"
    assert image_block["mimeType"] == "image/jpeg"
    assert image_block["data"]
    assert camera.fetches == [(None, None)]


@pytest.mark.parametrize("mesa_mode", ["advisory", "enforced", "off"])
@pytest.mark.parametrize("setup_failed", [False, True])
async def test_missing_mesa_runtime_refuses_camera_unless_explicitly_off(
    hass, mesa_mode, setup_failed,
) -> None:
    camera = await _camera(hass)
    data = _data(mesa_mode=mesa_mode)
    data.mesa_setup_failed = setup_failed
    result, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"},
        _access_key(), hass, data, "missing-runtime", None,
    )
    assert resource == "camera.front_door"
    if mesa_mode == "off":
        assert outcome == "allowed"
        assert result["content"][1]["type"] == "image"
        assert len(camera.fetches) == 1
    else:
        assert outcome == "denied"
        assert result["content"][0]["text"] == "Entity not found."
        assert camera.fetches == []


async def test_requires_dedicated_capability_before_entity_lookup(hass) -> None:
    result, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "camera.secret"},
        _access_key(camera="deny"), hass, _data(), "req-1", None,
    )

    assert outcome == "denied"
    assert resource == "get_entity_image"
    assert result["content"][0]["text"].startswith("Forbidden:")


async def test_requires_camera_permission(hass) -> None:
    camera = await _camera(hass)
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"},
        _access_key(camera_scope="RED"), hass, _data(), "req-1", None,
    )

    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."
    assert camera.fetches == []


async def test_rejects_invalid_dimensions_without_fetching(hass) -> None:
    camera = await _camera(hass)
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door", "width": 2049},
        _access_key(), hass, _data(), "req-1", None,
    )

    assert outcome == "invalid_request"
    assert "width" in result["content"][0]["text"]
    assert camera.fetches == []


async def test_rejects_empty_oversized_and_unsupported_images(hass) -> None:
    camera = await _camera(hass)
    # Core raises for an empty snapshot rather than returning one.
    for content, content_type, text in (
        (b"", "image/jpeg", "Unable to retrieve the image."),
        (b"x" * (4 * 1024 * 1024 + 1), "image/jpeg", "The image is too large to return."),
        (b"bytes", "image/webp", "The entity returned an unsupported image format."),
    ):
        camera.content, camera.content_type = content, content_type
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"},
            _access_key(), hass, _data(), "req-1", None,
        )
        assert outcome == "invalid_request"
        assert result["content"][0]["text"] == text


async def test_handles_camera_timeout_without_leaking_exception(hass, monkeypatch) -> None:
    from custom_components.phoenix_mcp.tools import camera as camera_tools

    monkeypatch.setattr(camera_tools, "_CAMERA_FETCH_TIMEOUT_SECONDS", 0.05)
    await _camera(hass, delay=10)
    async with asyncio.timeout(5):
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"},
            _access_key(), hass, _data(), "req-1", None,
        )

    assert outcome == "invalid_request"
    assert result["content"][0]["text"] == "Unable to retrieve the image."


async def test_mesa_deny_for_is_honored_without_control_mode_gate(hass) -> None:
    camera = await _camera(hass)
    profile = MagicMock(
        domain="camera",
        privacy_classification=MagicMock(),
        person_traits=SimpleNamespace(is_minor=False),
    )
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = profile
    runtime.enforcer.privacy.evaluate.return_value = SimpleNamespace(allowed=False)
    data = _data(mesa_mode=MESA_MODE_ADVISORY, mesa=runtime)

    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"},
        _access_key(), hass, data, "req-1", None,
    )

    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."
    assert camera.fetches == []
    runtime.enforcer.privacy.evaluate.assert_called_once()


async def test_metadata_reports_actual_pixel_size_and_retrieval_time(hass) -> None:
    import io
    import json

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (320, 180)).save(buffer, "JPEG")
    await _camera(hass, "camera.front", buffer.getvalue())
    content, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front", "width": 640}, _access_key(), hass, _data(),
    )
    assert outcome == "allowed"
    metadata = json.loads(content["content"][0]["text"])
    assert (metadata["width"], metadata["height"], metadata["requested_width"]) == (320, 180, 640)
    assert metadata["retrieved_at"].endswith("+00:00")


def _png(width: int = 64, height: int = 48) -> bytes:
    import io

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (width, height)).save(buffer, "PNG")
    return buffer.getvalue()


def _image_module():
    return importlib.import_module("homeassistant.components.image")


async def test_reads_a_real_image_entity_through_the_image_component(hass) -> None:
    """A real ImageEntity in Home Assistant's own image component, fetched with its own helper."""
    import json

    image = _image_module()

    class VacuumMap(image.ImageEntity):
        _attr_content_type = "image/png"
        _attr_name = "Vacuum map"

        def __init__(self) -> None:
            super().__init__(hass)
            self.entity_id = "image.vacuum_map"

        async def async_image(self) -> bytes | None:
            return _png(64, 48)

    await hass.data[image.DATA_COMPONENT].async_add_entities([VacuumMap()])
    await hass.async_block_till_done()

    content, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "image.vacuum_map", "width": 320, "height": 200},
        _access_key(), hass, _data(), "req-1", None,
    )
    assert (outcome, resource) == ("allowed", "image.vacuum_map")
    metadata = json.loads(content["content"][0]["text"])
    assert (metadata["width"], metadata["height"], metadata["mime_type"]) == (64, 48, "image/png")
    # Only the camera component rescales: an image entity's own size comes back, and no request is echoed.
    assert "requested_width" not in metadata and "requested_height" not in metadata
    assert content["content"][1] == {"type": "image", "data": content["content"][1]["data"], "mimeType": "image/png"}


async def test_an_image_entity_is_fetched_with_the_tool_timeout_and_without_a_size(hass, monkeypatch) -> None:
    import json

    from custom_components.phoenix_mcp.tools import camera as camera_tools

    picture = await _image(hass)
    camera = await _camera(hass)
    content, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "image.doorbell", "width": 640}, _access_key(), hass, _data(),
    )
    assert outcome == "allowed"
    assert picture.fetches == 1 and camera.fetches == []
    assert "requested_width" not in json.loads(content["content"][0]["text"])
    # A picture slower than the tool timeout ends at that timeout.
    monkeypatch.setattr(camera_tools, "_CAMERA_FETCH_TIMEOUT_SECONDS", 0.05)
    slow = await _image(hass, "image.slow", delay=10)
    async with asyncio.timeout(5):
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "image.slow"}, _access_key(), hass, _data(),
        )
    assert outcome == "invalid_request" and slow.fetches == 1
    assert result["content"][0]["text"] == "Unable to retrieve the image."


async def test_an_image_entity_out_of_scope_reads_as_missing(hass) -> None:
    picture = await _image(hass)
    hidden = await _call_tool(
        "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(image_scope="RED"), hass, _data(),
    )
    ghost = await _call_tool(
        "get_entity_image", {"entity_id": "image.ghost"}, _access_key(), hass, _data(),
    )
    assert hidden[0] == ghost[0] == {"content": [{"type": "text", "text": "Entity not found."}], "isError": True}
    assert (hidden[1], ghost[1]) == ("denied", "not_found")
    assert picture.fetches == 0


async def test_a_mesa_private_image_entity_is_refused_before_fetching(hass) -> None:
    picture = await _image(hass)
    profile = MagicMock(domain="image", privacy_classification=MagicMock(),
                        person_traits=SimpleNamespace(is_minor=False))
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = profile
    runtime.enforcer.privacy.evaluate.return_value = SimpleNamespace(allowed=False)
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(), hass,
        _data(mesa_mode=MESA_MODE_ADVISORY, mesa=runtime),
    )
    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."
    assert picture.fetches == 0
    runtime.resolver.resolve.assert_called_once_with("image.doorbell")


async def test_an_image_entity_needs_the_camera_capability(hass) -> None:
    picture = await _image(hass)
    result, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(camera="deny"), hass, _data(),
    )
    assert (outcome, resource) == ("denied", "get_entity_image")
    assert result["content"][0]["text"].startswith("Forbidden:")
    assert picture.fetches == 0


@pytest.mark.parametrize("entity_id", ["sensor.front_door", "light.desk", "media_player.tv"])
async def test_other_domains_read_as_missing(hass, entity_id) -> None:
    hass.states.async_set(entity_id, "on")
    result, outcome, _ = await _call_tool("get_entity_image", {"entity_id": entity_id}, _access_key(), hass, _data())
    assert outcome == "not_found"
    assert result["content"][0]["text"] == "Entity not found."


async def test_image_entity_failures_return_the_same_bounded_errors(hass) -> None:
    from homeassistant.exceptions import HomeAssistantError

    # An empty picture is Core's image_unavailable error, as is a non-image content type.
    for index, (entity, text) in enumerate((
        (dict(error=HomeAssistantError("device offline")), "Unable to retrieve the image."),
        (dict(content=b""), "Unable to retrieve the image."),
        (dict(content=b"<html/>", content_type="text/html"), "Unable to retrieve the image."),
        (dict(content=b"x" * (4 * 1024 * 1024 + 1)), "The image is too large to return."),
        (dict(content=b"<svg/>", content_type="image/svg+xml"), "The entity returned an unsupported image format."),
    )):
        entity_id = f"image.doorbell_{index}"
        picture = await _image(hass, entity_id, **entity)
        result, outcome, resource = await _call_tool(
            "get_entity_image", {"entity_id": entity_id}, _access_key(), hass, _data(),
        )
        assert (outcome, resource) == ("invalid_request", entity_id)
        assert result["content"][0]["text"] == text
        assert picture.fetches == 1


async def test_an_image_entity_without_the_image_component_is_not_fetched(hass) -> None:
    picture = await _image(hass)
    # As if the component had not loaded: the guard reads Core's loaded-component set.
    set.discard(hass.config.components, "image")
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(), hass, _data(),
    )
    assert outcome == "invalid_request"
    assert result["content"][0]["text"] == "Unable to retrieve the image."
    assert picture.fetches == 0


@pytest.mark.parametrize("reported", ["image/jpg", "image/pjpeg", "IMAGE/JPG; charset=binary"])
async def test_a_non_standard_jpeg_type_is_returned_as_image_jpeg(hass, reported) -> None:
    """Home Assistant's demo camera, among others, reports image/jpg."""
    await _camera(hass, content=b"\xff\xd8jpeg", content_type=reported)
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"}, _access_key(), hass, _data(),
    )
    assert outcome == "allowed"
    assert result["content"][1]["mimeType"] == "image/jpeg"
