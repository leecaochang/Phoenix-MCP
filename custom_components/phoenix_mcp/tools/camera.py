"""Camera and image entity pictures with Phoenix capability, scope, and MESA checks.

This module deliberately uses Home Assistant's in-process camera and image helpers. It
never calls Home Assistant's own REST camera or image proxy, and it never returns a
picture URL or stores image bytes in Phoenix-owned state.
"""

from __future__ import annotations

import asyncio
import base64
from contextlib import nullcontext
import json
import logging
import os
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from ..const import (
    AI_TASK_ATTACHMENT_FIELD, AI_TASK_GENERATED_IMAGES_KEPT, AI_TASK_IMAGE_SERVICE, CAP_ALLOW, MESA_MODE_OFF,
    PICTURE_FILE_SERVICES,
)
from ..data import PhoenixData
from ..tool_input import str_arg
from ..capability import effective_cap
from ..mesa import build_caller_context
from ..mesa_audit import request_context
from ..policy_engine import (
    Permission, canonical_entity_id, required_service_cap, resolve_read, resolve_service_targets,
)
from ..access_key_store import AccessKeyRecord
from ..service_targets import (
    AI_TASK_ATTACHMENT_REFUSAL, media_source_entities, media_source_library_items, media_source_recordings,
    unscoped_attachments,
)
from ..tool_common import _CAP_FORBIDDEN_MESSAGE, _tool_error
from ..component_guard import require_component

_LOGGER = logging.getLogger(__name__)

_MAX_CAMERA_DIMENSION = 2048
_MAX_CAMERA_IMAGE_BYTES = 4 * 1024 * 1024
_CAMERA_FETCH_TIMEOUT_SECONDS = 30
_ALLOWED_CAMERA_MIME_TYPES = frozenset({"image/jpeg", "image/png", "image/gif"})
# Non-standard names some integrations report, mapped to the type returned to the client.
_MIME_ALIASES = {"image/jpg": "image/jpeg", "image/pjpeg": "image/jpeg"}


def _image_size(data: bytes, mime_type: str) -> tuple[int, int] | None:
    """Read pixel dimensions from a PNG, GIF or JPEG header; None when unreadable."""
    if mime_type == "image/png" and len(data) >= 24 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if mime_type == "image/gif" and len(data) >= 10 and data[:4] == b"GIF8":
        return int.from_bytes(data[6:8], "little"), int.from_bytes(data[8:10], "little")
    if mime_type == "image/jpeg" and data[:2] == b"\xff\xd8":
        index = 2
        while index + 9 <= len(data):
            if data[index] != 0xFF:
                return None
            marker = data[index + 1]
            if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                index += 2
                continue
            length = int.from_bytes(data[index + 2:index + 4], "big")
            # Start-of-frame markers carry height then width.
            if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
                return int.from_bytes(data[index + 7:index + 9], "big"), int.from_bytes(data[index + 5:index + 7], "big")
            index += 2 + length
    return None


def _camera_denied(resource: str, outcome: str = "denied") -> tuple[dict, str, str]:
    """Return the uniform camera refusal without revealing camera existence."""
    return _tool_error("Entity not found."), outcome, resource


def picture_read_denied(
    entity_id: str, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None, *, caller: str, preview: bool = False,
) -> str | None:
    """Return the refusal outcome for reading one camera or image picture, or None if allowed.

    Scope, then MESA privacy; the capability is the caller's check. "not_found" and "denied"
    must reach the agent alike. A preview's privacy denial stays out of the audit log.
    """
    permission = resolve_read(entity_id, access_key, hass)
    if permission == Permission.NOT_FOUND:
        return "not_found"
    if permission not in (Permission.READ, Permission.WRITE):
        return "denied"
    if data.store.get_settings().mesa_mode == MESA_MODE_OFF:
        return None
    runtime = data.mesa
    if runtime is None:
        _LOGGER.warning("MESA runtime unavailable while reading picture %s", entity_id)
        return "denied"
    profile = runtime.resolver.resolve(entity_id)
    with nullcontext() if preview else request_context(access_key, request_id, client_ip):
        decision = runtime.enforcer.privacy.evaluate(
            profile.privacy_classification,
            build_caller_context(access_key, request_id or caller),
            entity_id=entity_id,
            is_person=profile.domain == "person",
            is_minor=profile.person_traits.is_minor is True,
        )
    return None if decision.allowed else "denied"


MEDIA_READ_REFUSAL = (
    "This call names a camera or image as a media-source ID, which Home Assistant reads. That "
    "needs camera image access to it, as get_entity_image does. No action was dispatched."
)
RECORDING_READ_REFUSAL = (
    "This call names a camera recording as a media-source ID, which Home Assistant reads. Its "
    "integration can reach any of its cameras, so it needs camera image access to every camera "
    "of that integration. No action was dispatched."
)
LIBRARY_READ_REFUSAL = (
    "This call names a private photo, file or capture library item as a media-source ID, which "
    "Home Assistant reads for any caller. That needs camera image access. No action was dispatched."
)


def _recording_read_denied(
    source: str, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str, client_ip: str | None, *, preview: bool,
) -> bool:
    """Whether some camera of the integration behind a recording source fails the picture read.

    Every registered camera of that integration counts, disabled ones too, as the integration
    still serves their recordings. An integration with no camera entity proves nothing, so it fails.
    """
    cameras = [
        entry.entity_id for entry in er.async_get(hass).entities.values()
        if entry.platform == source and entry.entity_id.startswith("camera.")
    ]
    return not cameras or any(
        picture_read_denied(camera, access_key, hass, data, request_id, client_ip,
                            caller="call_service", preview=preview) is not None
        for camera in cameras
    )


def media_read_refusal(
    domain: str, service_data: object, access_key: AccessKeyRecord, hass: HomeAssistant,
    data: PhoenixData, request_id: str = "", client_ip: str | None = None, *, preview: bool = False,
) -> tuple[str, str] | None:
    """Return (message, outcome) when a call's data names a picture the key may not read.

    Every camera or image media-source ID needs cap_camera_read and the read check of
    get_entity_image; a hidden and a missing one read alike. A camera recording needs that read
    on every camera of its integration, and a private library item needs the capability alone.
    An AI Task attachment from any other source is refused, as nothing scopes it, unless this key
    generated that image; such an image needs nothing more anywhere.
    """
    generated = data.generated_images.get(access_key.id, ())
    if unscoped_attachments(domain, service_data, generated):
        return AI_TASK_ATTACHMENT_REFUSAL, "invalid_request"
    named = media_source_entities(service_data)
    recordings = media_source_recordings(service_data)
    library = [item for item in media_source_library_items(service_data)
               if not (item[0] == "ai_task" and item[1] in generated)]
    if not named and not recordings and not library:
        return None
    if effective_cap(access_key, "cap_camera_read") != CAP_ALLOW:
        refusal = MEDIA_READ_REFUSAL if named else RECORDING_READ_REFUSAL if recordings else LIBRARY_READ_REFUSAL
        return refusal, "denied"
    for source, identifier in named:
        entity_id = canonical_entity_id(identifier, hass)
        if (not valid_entity_id(entity_id) or entity_id.split(".", 1)[0] != source
                or picture_read_denied(entity_id, access_key, hass, data, request_id, client_ip,
                                       caller="call_service", preview=preview) is not None):
            return MEDIA_READ_REFUSAL, "denied"
    if any(_recording_read_denied(source, access_key, hass, data, request_id, client_ip, preview=preview)
           for source in recordings):
        return RECORDING_READ_REFUSAL, "denied"
    return None


PICTURE_FILE_READ_REFUSAL = (
    "This action saves a camera or image picture to a file, so it needs camera image access to "
    "every target, as get_entity_image does. No action was dispatched."
)
PICTURE_FILE_SERVED_REFUSAL = (
    "This action would save a picture into www/, which Home Assistant serves to anyone who can "
    "reach it, without a sign-in. Choose a file outside www/. No action was dispatched."
)
PICTURE_FILE_EXISTS_REFUSAL = (
    "This action would replace a file that already exists. Choose a file name that is not in use. "
    "No action was dispatched."
)


def _within(path: str, directory: str) -> bool:
    """Whether path is directory or lies under it, judged by the file system, not by spelling."""
    if not os.path.isdir(directory):
        return False
    current = path
    while True:
        try:
            if os.path.samefile(current, directory):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _picture_file_problem(config_dir: str, filename: str) -> str | None:
    """The refusal for saving a picture to this file name, or None. Runs in the executor.

    Resolved as Home Assistant opens it, links followed. Anything at that name, a dangling link
    included, is a file the call would replace.
    """
    resolved = os.path.realpath(filename)
    if _within(resolved, os.path.join(config_dir, "www")):
        return PICTURE_FILE_SERVED_REFUSAL
    if os.path.lexists(filename) or os.path.lexists(resolved):
        return PICTURE_FILE_EXISTS_REFUSAL
    return None


async def picture_file_refusal(
    domain: str, service: str, service_data: object, targets: list[str], access_key: AccessKeyRecord,
    hass: HomeAssistant, data: PhoenixData, request_id: str = "", client_ip: str | None = None,
    *, preview: bool = False,
) -> tuple[str, str] | None:
    """Return (message, outcome) when a call would save a picture the key may not have saved.

    A snapshot or recording is a picture read that ends in a file, so it needs cap_camera_read
    and the read check of get_entity_image on every target. The file may not land in www/,
    which no capability lets a key write and Home Assistant serves without a sign-in, nor
    replace a file, as nothing keeps a copy to restore.
    """
    if f"{domain}/{service}" not in PICTURE_FILE_SERVICES:
        return None
    if effective_cap(access_key, "cap_camera_read") != CAP_ALLOW:
        return _CAP_FORBIDDEN_MESSAGE, "denied"
    if any(picture_read_denied(target, access_key, hass, data, request_id, client_ip,
                               caller="call_service", preview=preview) is not None for target in targets):
        return PICTURE_FILE_READ_REFUSAL, "denied"
    filename = service_data.get("filename") if isinstance(service_data, dict) else None
    # Home Assistant reads any scalar as the template text of the name.
    if filename is None or isinstance(filename, (dict, list)):
        return None
    problem = await hass.async_add_executor_job(_picture_file_problem, hass.config.config_dir, str(filename))
    return (problem, "denied") if problem else None


def remember_generated_image(
    data: PhoenixData, access_key: AccessKeyRecord, service_key: str, response: object,
) -> None:
    """Keep the media-source ID an image generation returned, so this key may attach it later."""
    if service_key != AI_TASK_IMAGE_SERVICE or not isinstance(response, dict):
        return
    media_id = response.get("media_source_id")
    if not isinstance(media_id, str) or not media_id:
        return
    kept = [item for item in data.generated_images.get(access_key.id, []) if item != media_id]
    data.generated_images[access_key.id] = [*kept, media_id][-AI_TASK_GENERATED_IMAGES_KEPT:]


def picture_attachment(entity_id: str, mime_type: str) -> dict[str, str]:
    """The AI Task attachment that names this camera or image entity's picture."""
    return {"media_content_id": f"media-source://{entity_id.split('.', 1)[0]}/{entity_id}",
            "media_content_type": mime_type}


def picture_describers(entity_id: str, mime_type: str, access_key: AccessKeyRecord,
                       hass: HomeAssistant) -> list[str]:
    """AI Task entities this key may ask, with no approval, to describe this picture.

    Each one takes data tasks with attachments and is writable to the key, and every capability
    ai_task.generate_data needs is Allow; its response needs cap_service_response, as Core
    registers it response-only. MESA still judges the call.
    """
    if "ai_task" not in hass.config.components or not hass.services.has_service("ai_task", "generate_data"):
        return []
    # Local: optional component, confirmed loaded above.
    from homeassistant.components.ai_task.const import AITaskEntityFeature
    needed = AITaskEntityFeature.GENERATE_DATA | AITaskEntityFeature.SUPPORT_ATTACHMENTS
    candidates = [
        state.entity_id for state in hass.states.async_all("ai_task")
        if state.state != STATE_UNAVAILABLE
        and isinstance(features := state.attributes.get("supported_features"), int)
        and features & needed == needed
    ]
    if not candidates:
        return []
    writable, _ = resolve_service_targets(entity_id=candidates, service_domain="ai_task",
                                          access_key=access_key, hass=hass)
    service_data = {AI_TASK_ATTACHMENT_FIELD: [picture_attachment(entity_id, mime_type)]}
    return sorted(
        target for target in writable
        if (cap := required_service_cap(domain="ai_task", service="generate_data", service_data=service_data,
                                        entity_id=target, access_key=access_key, hass=hass)) is None
        or effective_cap(access_key, cap) == CAP_ALLOW
    )


def _dimension(value: Any, name: str) -> tuple[int | None, str | None]:
    if value is None:
        return None, None
    if isinstance(value, bool) or not isinstance(value, int):
        return None, f"{name} must be a positive integer no greater than {_MAX_CAMERA_DIMENSION}."
    if value < 1 or value > _MAX_CAMERA_DIMENSION:
        return None, f"{name} must be a positive integer no greater than {_MAX_CAMERA_DIMENSION}."
    return value, None


# Entity domains whose picture get_entity_image reads, each through its own component.
_PICTURE_DOMAINS = frozenset({"camera", "image"})


async def _fetch_picture(hass: HomeAssistant, entity_id: str, width: int | None, height: int | None) -> Any:
    """One picture from Home Assistant's camera or image component; raises on any failure.

    Only the camera component rescales, so width and height reach cameras alone.
    """
    async with asyncio.timeout(_CAMERA_FETCH_TIMEOUT_SECONDS):
        if entity_id.startswith("camera."):
            require_component(hass, "camera")
            # Local: optional component, imported only when this path runs.
            from homeassistant.components.camera import async_get_image as camera_image
            return await camera_image(hass, entity_id, width=width, height=height)
        require_component(hass, "image")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.image import async_get_image as entity_image
        return await entity_image(hass, entity_id, timeout=_CAMERA_FETCH_TIMEOUT_SECONDS)


async def _tool_get_entity_image(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: one scoped camera or image entity picture as an MCP image block."""
    if effective_cap(access_key, "cap_camera_read") != CAP_ALLOW:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "get_entity_image"

    raw_entity_id = str_arg(args.get("entity_id"))
    if not raw_entity_id:
        return _camera_denied("get_entity_image", "not_found")

    entity_id = canonical_entity_id(raw_entity_id, hass)
    if not valid_entity_id(entity_id) or entity_id.split(".", 1)[0] not in _PICTURE_DOMAINS:
        return _camera_denied(entity_id, "not_found")

    if (outcome := picture_read_denied(entity_id, access_key, hass, data, request_id, client_ip,
                                       caller="get_entity_image")) is not None:
        return _camera_denied(entity_id, outcome)

    width, error = _dimension(args.get("width"), "width")
    if error:
        return _tool_error(error), "invalid_request", entity_id
    height, error = _dimension(args.get("height"), "height")
    if error:
        return _tool_error(error), "invalid_request", entity_id
    is_camera = entity_id.startswith("camera.")

    try:
        image = await _fetch_picture(hass, entity_id, width, height)
        image_bytes = bytes(image.content)
        content_type = str(image.content_type or "").lower().split(";", 1)[0].strip()
        content_type = _MIME_ALIASES.get(content_type, content_type)
    except Exception:  # camera and image integrations expose varied failures
        _LOGGER.debug("Picture retrieval failed for %s", entity_id, exc_info=True)
        return _tool_error("Unable to retrieve the image."), "invalid_request", entity_id

    if not image_bytes:
        return _tool_error("Unable to retrieve the image."), "invalid_request", entity_id
    if len(image_bytes) > _MAX_CAMERA_IMAGE_BYTES:
        return _tool_error("The image is too large to return."), "invalid_request", entity_id
    if content_type not in _ALLOWED_CAMERA_MIME_TYPES:
        return _tool_error("The entity returned an unsupported image format."), "invalid_request", entity_id

    encoded = base64.b64encode(image_bytes).decode("ascii")
    metadata: dict[str, Any] = {
        "entity_id": entity_id,
        "mime_type": content_type,
        "bytes": len(image_bytes),
        "retrieved_at": dt_util.utcnow().isoformat(),
    }
    if (size := _image_size(image_bytes, content_type)) is not None:
        metadata["width"], metadata["height"] = size
    if is_camera and width is not None:
        metadata["requested_width"] = width
    if is_camera and height is not None:
        metadata["requested_height"] = height
    return {
        "content": [
            {"type": "text", "text": json.dumps(metadata, separators=(",", ":"), sort_keys=True)},
            {"type": "image", "data": encoded, "mimeType": content_type},
        ]
    }, "allowed", entity_id
