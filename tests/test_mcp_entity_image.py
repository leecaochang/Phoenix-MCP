"""Tests for get_entity_image, the scoped picture read of camera and image entities."""

from __future__ import annotations

import asyncio
import importlib
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import MESA_MODE_ADVISORY, MESA_MODE_OFF
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord

# These tests stand in for loaded components; see _module_loaded_components in conftest.
LOADED_COMPONENTS = ("camera", "image")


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


async def test_returns_standard_mcp_image_content(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    image = SimpleNamespace(content=b"jpeg-bytes", content_type="image/jpeg")

    camera = _camera_module()
    with patch.object(camera, "async_get_image", AsyncMock(return_value=image)) as get_image:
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
    get_image.assert_awaited_once_with(hass, "camera.front_door", width=None, height=None)


@pytest.mark.parametrize("mesa_mode", ["advisory", "enforced", "off"])
@pytest.mark.parametrize("setup_failed", [False, True])
async def test_missing_mesa_runtime_refuses_camera_unless_explicitly_off(
    hass, mesa_mode, setup_failed,
) -> None:
    hass.states.async_set("camera.front_door", "idle")
    data = _data(mesa_mode=mesa_mode)
    data.mesa_setup_failed = setup_failed
    image = SimpleNamespace(content=b"jpeg-bytes", content_type="image/jpeg")
    with patch.object(_camera_module(), "async_get_image", AsyncMock(return_value=image)) as fetch:
        result, outcome, resource = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"},
            _access_key(), hass, data, "missing-runtime", None,
        )
    assert resource == "camera.front_door"
    if mesa_mode == "off":
        assert outcome == "allowed"
        assert result["content"][1]["type"] == "image"
        fetch.assert_awaited_once()
    else:
        assert outcome == "denied"
        assert result["content"][0]["text"] == "Entity not found."
        fetch.assert_not_awaited()


async def test_requires_dedicated_capability_before_entity_lookup(hass) -> None:
    result, outcome, resource = await _call_tool(
        "get_entity_image", {"entity_id": "camera.secret"},
        _access_key(camera="deny"), hass, _data(), "req-1", None,
    )

    assert outcome == "denied"
    assert resource == "get_entity_image"
    assert result["content"][0]["text"].startswith("Forbidden:")


async def test_requires_camera_permission(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": "camera.front_door"},
        _access_key(camera_scope="RED"), hass, _data(), "req-1", None,
    )

    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."


async def test_rejects_invalid_dimensions_without_fetching(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    camera = _camera_module()
    with patch.object(camera, "async_get_image", AsyncMock()) as get_image:
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door", "width": 2049},
            _access_key(), hass, _data(), "req-1", None,
        )

    assert outcome == "invalid_request"
    assert "width" in result["content"][0]["text"]
    get_image.assert_not_awaited()


async def test_rejects_empty_oversized_and_unsupported_images(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    camera = _camera_module()
    for image in (
        SimpleNamespace(content=b"", content_type="image/jpeg"),
        SimpleNamespace(content=b"x" * (4 * 1024 * 1024 + 1), content_type="image/jpeg"),
        SimpleNamespace(content=b"bytes", content_type="image/webp"),
    ):
        with patch.object(camera, "async_get_image", AsyncMock(return_value=image)):
            result, outcome, _ = await _call_tool(
                "get_entity_image", {"entity_id": "camera.front_door"},
                _access_key(), hass, _data(), "req-1", None,
            )
        assert outcome == "invalid_request"
        assert result["content"][0]["text"]


async def test_handles_camera_timeout_without_leaking_exception(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    camera = _camera_module()
    with patch.object(camera, "async_get_image", AsyncMock(side_effect=asyncio.TimeoutError)):
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"},
            _access_key(), hass, _data(), "req-1", None,
        )

    assert outcome == "invalid_request"
    assert result["content"][0]["text"] == "Unable to retrieve the image."


async def test_mesa_deny_for_is_honored_without_control_mode_gate(hass) -> None:
    hass.states.async_set("camera.front_door", "idle")
    profile = MagicMock(
        domain="camera",
        privacy_classification=MagicMock(),
        person_traits=SimpleNamespace(is_minor=False),
    )
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = profile
    runtime.enforcer.privacy.evaluate.return_value = SimpleNamespace(allowed=False)
    data = _data(mesa_mode=MESA_MODE_ADVISORY, mesa=runtime)

    camera = _camera_module()
    with patch.object(camera, "async_get_image", AsyncMock()) as get_image:
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"},
            _access_key(), hass, data, "req-1", None,
        )

    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."
    get_image.assert_not_awaited()
    runtime.enforcer.privacy.evaluate.assert_called_once()


async def test_metadata_reports_actual_pixel_size_and_retrieval_time(hass) -> None:
    import io
    import json

    from PIL import Image

    buffer = io.BytesIO()
    Image.new("RGB", (320, 180)).save(buffer, "JPEG")
    hass.states.async_set("camera.front", "idle")
    camera = _camera_module()
    image = SimpleNamespace(content=buffer.getvalue(), content_type="image/jpeg")
    with patch.object(camera, "async_get_image", AsyncMock(return_value=image)):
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

    from homeassistant.setup import async_setup_component

    image = _image_module()

    class VacuumMap(image.ImageEntity):
        _attr_content_type = "image/png"
        _attr_name = "Vacuum map"

        def __init__(self) -> None:
            super().__init__(hass)
            self.entity_id = "image.vacuum_map"

        async def async_image(self) -> bytes | None:
            return _png(64, 48)

    # This module marks the image component loaded; set the real one up instead.
    set.discard(hass.config.components, "image")  # added by plain set.update in conftest
    assert await async_setup_component(hass, "image", {})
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


async def test_an_image_entity_is_fetched_with_the_tool_timeout_and_without_a_size(hass) -> None:
    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    picture = SimpleNamespace(content=_png(), content_type="image/png")
    with patch.object(_image_module(), "async_get_image", AsyncMock(return_value=picture)) as fetch, \
            patch.object(_camera_module(), "async_get_image", AsyncMock()) as camera_fetch:
        _, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "image.doorbell", "width": 640}, _access_key(), hass, _data(),
        )
    assert outcome == "allowed"
    fetch.assert_awaited_once_with(hass, "image.doorbell", timeout=30)
    camera_fetch.assert_not_awaited()


async def test_an_image_entity_out_of_scope_reads_as_missing(hass) -> None:
    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    with patch.object(_image_module(), "async_get_image", AsyncMock()) as fetch:
        hidden = await _call_tool(
            "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(image_scope="RED"), hass, _data(),
        )
        ghost = await _call_tool(
            "get_entity_image", {"entity_id": "image.ghost"}, _access_key(), hass, _data(),
        )
    assert hidden[0] == ghost[0] == {"content": [{"type": "text", "text": "Entity not found."}], "isError": True}
    assert (hidden[1], ghost[1]) == ("denied", "not_found")
    fetch.assert_not_awaited()


async def test_a_mesa_private_image_entity_is_refused_before_fetching(hass) -> None:
    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    profile = MagicMock(domain="image", privacy_classification=MagicMock(),
                        person_traits=SimpleNamespace(is_minor=False))
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = profile
    runtime.enforcer.privacy.evaluate.return_value = SimpleNamespace(allowed=False)
    with patch.object(_image_module(), "async_get_image", AsyncMock()) as fetch:
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(), hass,
            _data(mesa_mode=MESA_MODE_ADVISORY, mesa=runtime),
        )
    assert outcome == "denied"
    assert result["content"][0]["text"] == "Entity not found."
    fetch.assert_not_awaited()
    runtime.resolver.resolve.assert_called_once_with("image.doorbell")


async def test_an_image_entity_needs_the_camera_capability(hass) -> None:
    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    with patch.object(_image_module(), "async_get_image", AsyncMock()) as fetch:
        result, outcome, resource = await _call_tool(
            "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(camera="deny"), hass, _data(),
        )
    assert (outcome, resource) == ("denied", "get_entity_image")
    assert result["content"][0]["text"].startswith("Forbidden:")
    fetch.assert_not_awaited()


@pytest.mark.parametrize("entity_id", ["sensor.front_door", "light.desk", "media_player.tv"])
async def test_other_domains_read_as_missing(hass, entity_id) -> None:
    hass.states.async_set(entity_id, "on")
    result, outcome, _ = await _call_tool("get_entity_image", {"entity_id": entity_id}, _access_key(), hass, _data())
    assert outcome == "not_found"
    assert result["content"][0]["text"] == "Entity not found."


async def test_image_entity_failures_return_the_same_bounded_errors(hass) -> None:
    from homeassistant.exceptions import HomeAssistantError

    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    image = _image_module()
    for fetched, text in (
        (AsyncMock(side_effect=HomeAssistantError("image_unavailable")), "Unable to retrieve the image."),
        (AsyncMock(return_value=SimpleNamespace(content=b"", content_type="image/png")), "Unable to retrieve the image."),
        (AsyncMock(return_value=SimpleNamespace(content=b"x" * (4 * 1024 * 1024 + 1), content_type="image/png")),
         "The image is too large to return."),
        (AsyncMock(return_value=SimpleNamespace(content=b"<svg/>", content_type="image/svg+xml")),
         "The entity returned an unsupported image format."),
    ):
        with patch.object(image, "async_get_image", fetched):
            result, outcome, resource = await _call_tool(
                "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(), hass, _data(),
            )
        assert (outcome, resource) == ("invalid_request", "image.doorbell")
        assert result["content"][0]["text"] == text


async def test_an_image_entity_without_the_image_component_is_not_fetched(hass) -> None:
    hass.states.async_set("image.doorbell", "2026-11-24T10:00:00+00:00")
    set.discard(hass.config.components, "image")  # added by plain set.update in conftest
    with patch.object(_image_module(), "async_get_image", AsyncMock()) as fetch:
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "image.doorbell"}, _access_key(), hass, _data(),
        )
    assert outcome == "invalid_request"
    assert result["content"][0]["text"] == "Unable to retrieve the image."
    fetch.assert_not_awaited()


@pytest.mark.parametrize("reported", ["image/jpg", "image/pjpeg", "IMAGE/JPG; charset=binary"])
async def test_a_non_standard_jpeg_type_is_returned_as_image_jpeg(hass, reported) -> None:
    """Home Assistant's demo camera, among others, reports image/jpg."""
    hass.states.async_set("camera.front_door", "idle")
    image = SimpleNamespace(content=b"\xff\xd8jpeg", content_type=reported)
    with patch.object(_camera_module(), "async_get_image", AsyncMock(return_value=image)):
        result, outcome, _ = await _call_tool(
            "get_entity_image", {"entity_id": "camera.front_door"}, _access_key(), hass, _data(),
        )
    assert outcome == "allowed"
    assert result["content"][1]["mimeType"] == "image/jpeg"
