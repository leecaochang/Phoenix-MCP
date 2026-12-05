"""A media-source ID naming a camera or image needs camera image access to it, in any service.

Core reads the picture behind ``media-source://camera/<id>`` for whatever service carries it,
and checks the caller only when its context has a user, which a Phoenix key does not. The
AI Task tests run on Core's real component, schema and service descriptions with a
third-party entity, so the refusal is pinned where Core would otherwise read the camera.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import homeassistant
import pytest
import voluptuous as vol
from homeassistant.components import ai_task as core_ai_task
from homeassistant.components.ai_task.const import DATA_COMPONENT, AITaskEntityFeature
from homeassistant.components.ai_task.entity import AITaskEntity
from homeassistant.components.ai_task.task import GenDataTaskResult, GenImageTaskResult
from homeassistant.components.camera import Camera
from homeassistant.components.camera.const import DATA_COMPONENT as CAMERA_COMPONENT
from homeassistant.components.image import ImageEntity
from homeassistant.components.image.const import DATA_COMPONENT as IMAGE_COMPONENT
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_mock_service

from custom_components.phoenix_mcp import mesa_audit
from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord,
    AccessKeyStore,
    GlobalSettings,
    PermissionNode,
    PermissionTree,
)
from custom_components.phoenix_mcp.const import (
    AI_TASK_GENERATED_IMAGES_KEPT,
    DOMAIN,
    MEDIA_SOURCE_ENTITY_DOMAINS,
    MEDIA_SOURCE_OPEN_DOMAINS,
    MEDIA_SOURCE_RECORDING_DOMAINS,
    MESA_MODE_ADVISORY,
    MESA_MODE_OFF,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool

TASK = "ai_task.other_vendor"
CAMERA = "camera.porch"
HIDDEN = "camera.bedroom"
IMAGE = "image.doorbell"


class _OtherVendorTask(AITaskEntity):
    """A third-party AI Task entity that records what Core hands it."""

    _attr_supported_features = (AITaskEntityFeature.GENERATE_DATA | AITaskEntityFeature.GENERATE_IMAGE
                                | AITaskEntityFeature.SUPPORT_ATTACHMENTS)
    _attr_unique_id = "other_vendor"
    _attr_name = None
    entity_id = TASK

    def __init__(self) -> None:
        self.tasks: list = []
        self.contexts: list = []
        # The attachments Core resolved for each task, as id and type.
        self.resolved: list = []
        # Each image task Core ran through this entity.
        self.images: list = []

    async def internal_async_generate_data(self, session, task, context=None):
        self.tasks.append(task)
        self.contexts.append(context)
        self.resolved.append([{"media_content_id": item.media_content_id, "media_content_type": item.mime_type}
                              for item in task.attachments or []])
        return GenDataTaskResult(conversation_id="c", data="described")

    async def _async_generate_image(self, task, chat_log) -> GenImageTaskResult:
        self.images.append(task)
        return GenImageTaskResult(image_data=b"\x89PNG\r\n\x1a\n", conversation_id=chat_log.conversation_id,
                                  mime_type="image/png")


def _environment(hass, *, mesa_mode: str = MESA_MODE_OFF, mesa=None) -> tuple[PhoenixData, list]:
    pending: list = []
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    store.get_settings.return_value = GlobalSettings(mesa_mode=mesa_mode)
    store.get_entity_hints.return_value = {}
    data = PhoenixData(store=store, audit=MagicMock(), rate_limiter=MagicMock(), mesa=mesa)
    hass.data[DOMAIN] = data
    return data, pending


def _key(entities: dict[str, str], key_id: str = "k", **fields) -> AccessKeyRecord:
    fields.setdefault("cap_camera_read", "allow")
    # Core runs generate_data only with a response requested.
    fields.setdefault("cap_service_response", "allow")
    return AccessKeyRecord(
        id=key_id, name=key_id.upper(), access_key_hash="x", created_at=utcnow(), created_by="a",
        permissions=PermissionTree(entities={e: PermissionNode(state=s) for e, s in entities.items()}),
        **fields,
    )


def _picture(hass, entity_id: str) -> None:
    domain, object_id = entity_id.split(".", 1)
    er.async_get(hass).async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
    hass.states.async_set(entity_id, "idle")


class _Camera(Camera):
    """A camera whose snapshot Core's media source reads."""

    def __init__(self, entity_id: str) -> None:
        super().__init__()
        self.entity_id = entity_id
        self._attr_unique_id = entity_id

    async def async_camera_image(self, width=None, height=None) -> bytes:
        return b"jpeg"


class _Image(ImageEntity):
    """An image entity whose picture Core's media source reads."""

    _attr_content_type = "image/jpeg"

    def __init__(self, hass, entity_id: str) -> None:
        super().__init__(hass)
        self.entity_id = entity_id
        self._attr_unique_id = entity_id
        self._attr_image_last_updated = utcnow()

    async def async_image(self) -> bytes:
        return b"jpeg"


@pytest.fixture
async def other_vendor(hass, tmp_path):
    """Core's AI Task component with one third-party entity, and real cameras and an image to attach."""
    # Core stores generated pictures in the first media folder: keep them in this test's own.
    hass.config.media_dirs = {"local": str(tmp_path / "media")}
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "media_source", {})
    assert await async_setup_component(hass, "camera", {})
    assert await async_setup_component(hass, "image", {})
    assert await async_setup_component(hass, "ai_task", {})
    entity = _OtherVendorTask()
    await hass.data[DATA_COMPONENT].async_add_entities([entity])
    await hass.data[CAMERA_COMPONENT].async_add_entities([_Camera(CAMERA), _Camera(HIDDEN)])
    await hass.data[IMAGE_COMPONENT].async_add_entities([_Image(hass, IMAGE)])
    yield entity, entity.resolved


def _generate(*attachments: str) -> dict:
    data = {
        "task_name": "look", "instructions": "Describe it",
        "attachments": [{"media_content_id": item, "media_content_type": "image/jpeg"} for item in attachments],
    }
    return {"service": {"domain": "ai_task", "name": "generate_data", "data": data},
            "targets": [{"kind": "entity", "ids": [TASK]}]}


def _text(result: dict) -> str:
    return result["content"][0]["text"]


async def test_core_reads_an_attachment_without_checking_a_userless_caller(hass, other_vendor):
    """The premise: Core forwards a hidden camera for a context with no user."""
    entity, resolved = other_vendor
    attachment = {"media_content_id": f"media-source://camera/{HIDDEN}", "media_content_type": "image/jpeg"}
    await hass.services.async_call("ai_task", "generate_data", {
        "task_name": "t", "instructions": "i", "entity_id": TASK, "attachments": [attachment]},
        blocking=True, return_response=True)
    assert resolved == [[attachment]] and len(entity.tasks) == 1
    assert entity.contexts[0].user_id is None


async def test_a_readable_camera_attachment_reaches_the_task(hass, other_vendor):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN", CAMERA: "YELLOW"})
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://camera/{CAMERA}"), key, hass, data)
    assert outcome == "allowed", result
    assert resolved == [[{"media_content_id": f"media-source://camera/{CAMERA}", "media_content_type": "image/jpeg"}]]
    assert len(entity.tasks) == 1


async def test_a_readable_image_attachment_reaches_the_task(hass, other_vendor):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN", IMAGE: "YELLOW"})
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://image/{IMAGE}"), key, hass, data)
    assert outcome == "allowed", result
    assert len(resolved) == 1 and len(entity.tasks) == 1


@pytest.mark.parametrize("pass_through", [False, True])
@pytest.mark.parametrize("media", [
    f"media-source://camera/{HIDDEN}",
    "media-source://camera/camera.nowhere",
    f"MEDIA-SOURCE://Camera/{HIDDEN.upper()}",
    f"  media-source://camera/{HIDDEN}  ",
    f"media-source://image/{HIDDEN}",
])
async def test_an_unreadable_or_missing_picture_is_refused_alike(hass, other_vendor, media, pass_through):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    grants = {TASK: "GREEN", CAMERA: "YELLOW", HIDDEN: "RED"}
    if pass_through:
        # Pass-through reads every camera; only the capability and Core's own reading are left.
        grants = {}
    key = _key(grants, pass_through=pass_through, cap_camera_read="deny" if pass_through else "allow")
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://camera/{CAMERA}", media),
                                          key, hass, data)
    assert outcome == "denied", result
    assert "camera image access" in _text(result) and HIDDEN not in _text(result)
    assert resolved == [] and entity.tasks == []


async def test_an_unreadable_camera_queues_no_approval(hass, other_vendor):
    """Refused at admission: an approval for it could never run."""
    entity, resolved = other_vendor
    data, pending = _environment(hass)
    key = _key({TASK: "GREEN", HIDDEN: "RED"}, cap_service_response="confirm")
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://camera/{HIDDEN}"), key, hass, data)
    assert outcome == "denied", result
    assert pending == [] and resolved == [] and entity.tasks == []


async def test_a_hidden_and_a_missing_camera_answer_the_same_bytes(hass, other_vendor):
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN", HIDDEN: "RED"})
    hidden = await _call_tool("call_service", _generate(f"media-source://camera/{HIDDEN}"), key, hass, data)
    missing = await _call_tool("call_service", _generate("media-source://camera/camera.nowhere"), key, hass, data)
    assert hidden[0] == missing[0] and hidden[1] == missing[1] == "denied"


@pytest.mark.parametrize("capability", ["deny", "confirm"])
async def test_a_readable_camera_still_needs_the_camera_capability(hass, other_vendor, capability):
    entity, resolved = other_vendor
    data, pending = _environment(hass)
    key = _key({TASK: "GREEN", CAMERA: "YELLOW"}, cap_camera_read=capability)
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://camera/{CAMERA}"), key, hass, data)
    assert outcome == "denied", result
    assert resolved == [] and entity.tasks == [] and pending == []


async def test_pass_through_with_the_camera_capability_attaches_any_camera(hass, other_vendor):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    key = _key({}, pass_through=True)
    result, outcome, _ = await _call_tool("call_service", _generate(f"media-source://camera/{HIDDEN}"), key, hass, data)
    assert outcome == "allowed", result
    assert len(resolved) == 1 and len(entity.tasks) == 1


@pytest.mark.parametrize("attachment", [
    {"media_content_id": "media-source://media_source/local/snapshots/bedroom.jpg", "media_content_type": "image/jpeg"},
    {"media_content_id": "media-source://image_upload/abc", "media_content_type": "image/png"},
    {"media_content_id": "/config/www/bedroom.jpg", "media_content_type": "image/jpeg"},
    {"media_content_type": "image/jpeg"},
    "media-source://camera/camera.porch",
])
async def test_an_attachment_from_another_source_is_refused(hass, other_vendor, attachment):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    call = _generate(f"media-source://camera/{CAMERA}")
    call["service"]["data"]["attachments"].append(attachment)
    result, outcome, _ = await _call_tool(
        "call_service", call, _key({TASK: "GREEN", CAMERA: "YELLOW"}), hass, data)
    assert outcome == "invalid_request", result
    assert "can only be cameras or images" in _text(result)
    assert resolved == [] and entity.tasks == []


async def test_a_mesa_privacy_denial_refuses_the_attachment(hass, other_vendor):
    entity, resolved = other_vendor
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = SimpleNamespace(
        domain="camera", privacy_classification=MagicMock(), person_traits=SimpleNamespace(is_minor=False))
    runtime.enforcer.privacy.evaluate.return_value = SimpleNamespace(allowed=False)
    data, _ = _environment(hass, mesa_mode=MESA_MODE_ADVISORY, mesa=runtime)
    result, outcome, _ = await _call_tool(
        "call_service", _generate(f"media-source://camera/{CAMERA}"), _key({TASK: "GREEN", CAMERA: "YELLOW"}), hass, data)
    assert outcome == "denied", result
    assert resolved == [] and entity.tasks == []
    runtime.enforcer.privacy.evaluate.assert_called_once()


async def test_the_preview_predicts_the_refusal_without_recording_a_privacy_denial(hass, other_vendor):
    runtime = MagicMock()
    runtime.resolver.resolve.return_value = SimpleNamespace(
        domain="camera", privacy_classification=MagicMock(), person_traits=SimpleNamespace(is_minor=False))
    attributed: list = []

    def evaluate(*_args, **_kwargs):
        attributed.append(mesa_audit._context.get())
        return SimpleNamespace(allowed=False)

    runtime.enforcer.privacy.evaluate.side_effect = evaluate
    data, _ = _environment(hass, mesa_mode=MESA_MODE_ADVISORY, mesa=runtime)
    key = _key({TASK: "GREEN", CAMERA: "YELLOW", HIDDEN: "RED"}, cap_search="allow")
    hidden = await _call_tool("dry_run_service", _generate(f"media-source://camera/{HIDDEN}"), key, hass, data)
    assert hidden[1] == "denied" and "camera image access" in _text(hidden[0])
    private = await _call_tool("dry_run_service", _generate(f"media-source://camera/{CAMERA}"), key, hass, data)
    assert private[1] == "denied"
    assert attributed == [None]


async def test_a_saved_approval_is_refused_when_the_camera_left_scope(hass, other_vendor):
    entity, resolved = other_vendor
    data, pending = _environment(hass)
    queued = await _call_tool("call_service", _generate(f"media-source://camera/{CAMERA}"),
                              _key({TASK: "GREEN", CAMERA: "YELLOW"}, cap_service_response="confirm"), hass, data)
    assert len(pending) == 1, queued
    saved = pending[0]["args"]
    narrowed = _key({TASK: "GREEN", CAMERA: "RED"})
    result, outcome, _ = await async_execute_approved_tool("call_service", saved, narrowed, hass, data)
    assert outcome == "denied", result
    assert "camera image access" in _text(result)
    assert resolved == [] and entity.tasks == []
    allowed = await async_execute_approved_tool("call_service", saved, _key({TASK: "GREEN", CAMERA: "YELLOW"}), hass, data)
    assert allowed[1] == "allowed", allowed
    assert len(entity.tasks) == 1


async def test_any_service_naming_a_camera_by_media_source_is_judged(hass):
    """A photo sent to a chat or played on a screen reads the camera as much as an attachment does."""
    calls = async_mock_service(hass, "chat_bot", "send_photo", schema=vol.Schema(
        {vol.Required("entity_id"): cv.entity_ids, vol.Required("media"): dict}, extra=vol.ALLOW_EXTRA))
    chat = "chat_bot.family"
    _picture(hass, chat)
    for picture in (HIDDEN, CAMERA, IMAGE):
        _picture(hass, picture)
    data, _ = _environment(hass)
    key = _key({chat: "GREEN", CAMERA: "YELLOW", IMAGE: "YELLOW", HIDDEN: "RED"})

    def send(media_id: str) -> dict:
        return {"service": {"domain": "chat_bot", "name": "send_photo", "data": {
            "media": {"media_content_id": media_id, "media_content_type": "image/jpeg"},
            "extra": [{"nested": [media_id]}]}},
            "targets": [{"kind": "entity", "ids": [chat]}]}

    refused = await _call_tool("call_service", send(f"media-source://camera/{HIDDEN}"), key, hass, data)
    assert refused[1] == "denied", refused
    mismatched = await _call_tool("call_service", send(f"media-source://camera/{IMAGE}"), key, hass, data)
    assert mismatched[1] == "denied", mismatched
    assert calls == []
    sent = await _call_tool("call_service", send(f"media-source://camera/{CAMERA}"), key, hass, data)
    assert sent[1] == "allowed", sent
    assert len(calls) == 1
    # Text that only mentions an ID is not read by Home Assistant, and passes.
    told = {"service": {"domain": "chat_bot", "name": "send_photo", "data": {
        "media": {}, "caption": f"see media-source://camera/{HIDDEN} later"}},
        "targets": [{"kind": "entity", "ids": [chat]}]}
    assert (await _call_tool("call_service", told, key, hass, data))[1] == "allowed"


async def test_a_call_without_media_ids_needs_no_camera_capability(hass, other_vendor):
    entity, _ = other_vendor
    data, _ = _environment(hass)
    call = _generate()
    del call["service"]["data"]["attachments"]
    result, outcome, _ = await _call_tool(
        "call_service", call, _key({TASK: "GREEN"}, cap_camera_read="deny"), hass, data)
    assert outcome == "allowed", result
    assert len(entity.tasks) == 1


PLAYER = "media_player.lounge"
FRONT, YARD, GARAGE = "camera.front", "camera.yard", "camera.garage"
RECORDING = "media-source://unifiprotect/nvr-1:event:4f2a"


@pytest.fixture
def recorder(hass):
    """A player that resolves media IDs, and three cameras of one recording integration."""
    calls = async_mock_service(hass, "media_player", "play_media", schema=vol.Schema(
        {vol.Required("entity_id"): cv.entity_ids}, extra=vol.ALLOW_EXTRA))
    _picture(hass, PLAYER)
    registry = er.async_get(hass)
    for camera in (FRONT, YARD):
        registry.async_get_or_create("camera", "unifiprotect", camera, suggested_object_id=camera.split(".")[1])
        hass.states.async_set(camera, "idle")
    registry.async_get_or_create("camera", "unifiprotect", GARAGE, suggested_object_id="garage",
                                 disabled_by=er.RegistryEntryDisabler.USER)
    _picture(hass, CAMERA)
    return calls


def _play(media_id: str, field: str = "media_content_id") -> dict:
    return {"service": {"domain": "media_player", "name": "play_media", "data": {
        field: media_id, "media_content_type": "video", "extra": [{"nested": media_id}]}},
        "targets": [{"kind": "entity", "ids": [PLAYER]}]}


_EVERY_CAMERA = {PLAYER: "GREEN", FRONT: "YELLOW", YARD: "YELLOW", GARAGE: "YELLOW"}


async def test_a_recording_plays_when_every_camera_of_its_integration_is_readable(hass, recorder):
    data, _ = _environment(hass)
    played = await _call_tool("call_service", _play(RECORDING), _key(_EVERY_CAMERA), hass, data)
    assert played[1] == "allowed", played
    assert len(recorder) == 1


@pytest.mark.parametrize("hidden", [YARD, GARAGE])
async def test_one_unreadable_camera_refuses_its_integrations_recordings(hass, recorder, hidden):
    """A disabled camera counts too: its integration still serves the recordings."""
    data, _ = _environment(hass)
    key = _key({**_EVERY_CAMERA, hidden: "RED"})
    refused = await _call_tool("call_service", _play(RECORDING), key, hass, data)
    assert refused[1] == "denied", refused
    assert "every camera of that integration" in _text(refused[0])
    assert recorder == []


@pytest.mark.parametrize("media_id", [
    RECORDING.upper().replace("MEDIA-SOURCE://UNIFIPROTECT", "media-source://UniFiProtect"),
    "  media-source://unifiprotect",
    "media-source://unifiprotect/",
    "media-source://nest/device-1/event-2",
])
async def test_any_recording_id_is_judged_by_its_source(hass, recorder, media_id):
    """Case, spacing, a folder and another recording source are judged alike."""
    data, _ = _environment(hass)
    key = _key({PLAYER: "GREEN", FRONT: "YELLOW", YARD: "RED", GARAGE: "YELLOW"})
    refused = await _call_tool("call_service", _play(media_id, "anything"), key, hass, data)
    assert refused[1] == "denied", refused
    assert recorder == []


async def test_a_recording_source_without_camera_entities_is_refused(hass, recorder):
    data, _ = _environment(hass)
    refused = await _call_tool("call_service", _play("media-source://reolink/CAM|entry|0|main"),
                               _key(_EVERY_CAMERA), hass, data)
    assert refused[1] == "denied", refused
    assert recorder == []


@pytest.mark.parametrize("capability", ["deny", "confirm"])
async def test_a_recording_needs_the_camera_capability(hass, recorder, capability):
    data, pending = _environment(hass)
    refused = await _call_tool("call_service", _play(RECORDING), _key(_EVERY_CAMERA, cap_camera_read=capability), hass, data)
    assert refused[1] == "denied", refused
    assert "camera recording" in _text(refused[0])
    assert recorder == [] and pending == []


async def test_pass_through_with_the_camera_capability_plays_recordings(hass, recorder):
    data, _ = _environment(hass)
    played = await _call_tool("call_service", _play(RECORDING), _key({}, pass_through=True), hass, data)
    assert played[1] == "allowed", played


async def test_a_mesa_privacy_denial_on_one_camera_refuses_the_recording(hass, recorder):
    data, _ = _environment(hass, mesa_mode=MESA_MODE_ADVISORY, mesa=MagicMock())
    data.mesa.resolver.resolve.side_effect = lambda entity_id: SimpleNamespace(
        privacy_classification="private" if entity_id == YARD else "public", domain="camera",
        person_traits=SimpleNamespace(is_minor=None))
    data.mesa.enforcer.privacy.evaluate.side_effect = lambda classification, *_a, **_k: SimpleNamespace(
        allowed=classification != "private")
    refused = await _call_tool("call_service", _play(RECORDING), _key(_EVERY_CAMERA), hass, data)
    assert refused[1] == "denied", refused
    assert recorder == []


async def test_a_saved_recording_approval_is_refused_once_a_camera_left_scope(hass, recorder):
    data, pending = _environment(hass)
    announce = _play(RECORDING)
    announce["service"]["data"]["announce"] = True
    queued = await _call_tool("call_service", announce, _key(_EVERY_CAMERA, cap_broadcast="confirm"), hass, data)
    assert len(pending) == 1, queued
    saved = pending[0]["args"]
    result, outcome, _ = await async_execute_approved_tool(
        "call_service", saved, _key({**_EVERY_CAMERA, FRONT: "RED"}, cap_broadcast="allow"), hass, data)
    assert outcome == "denied", result
    assert "every camera of that integration" in _text(result)
    assert recorder == []
    allowed = await async_execute_approved_tool(
        "call_service", saved, _key(_EVERY_CAMERA, cap_broadcast="allow"), hass, data)
    assert allowed[1] == "allowed", allowed
    assert len(recorder) == 1


async def test_the_preview_predicts_a_recording_refusal(hass, recorder):
    data, _ = _environment(hass)
    key = _key({**_EVERY_CAMERA, YARD: "RED"}, cap_search="allow")
    preview = await _call_tool("dry_run_service", _play(RECORDING), key, hass, data)
    assert preview[1] == "denied" and "every camera of that integration" in _text(preview[0]), preview
    allowed = await _call_tool("dry_run_service", _play(RECORDING), _key(_EVERY_CAMERA, cap_search="allow"), hass, data)
    assert allowed[1] == "allowed", allowed
    assert recorder == []


async def test_a_recording_source_name_only_mentioned_in_text_passes(hass, recorder):
    data, _ = _environment(hass)
    key = _key({PLAYER: "GREEN"}, cap_camera_read="deny")
    call = _play("http://example.invalid/clip.mp4")
    call["service"]["data"]["caption"] = f"see {RECORDING} later"
    assert (await _call_tool("call_service", call, key, hass, data))[1] == "allowed"


def test_core_still_names_the_attachment_field_and_its_scheme():
    """Phoenix reads Core's field and scheme by name; a rename must fail here, not pass silently."""
    from homeassistant.components.ai_task.const import ATTR_ATTACHMENTS
    from homeassistant.components.media_source import URI_SCHEME

    assert ATTR_ATTACHMENTS == "attachments" and URI_SCHEME == "media-source://"
    assert core_ai_task.DOMAIN == "ai_task"
    assert json.dumps(sorted(AITaskEntityFeature.__members__))


def _generated(index: int) -> str:
    return f"media-source://ai_task/image/2026-11-11_0000{index:02d}_sketch.png"


async def _generate_image(hass, data, key, index: int, freezer) -> tuple:
    """Run ai_task.generate_image through call_service; Core stores the picture as _generated(index)."""
    from datetime import datetime

    from homeassistant.util import dt as dt_util

    # Core names the stored picture after the local time it was made.
    freezer.move_to(datetime(2026, 11, 11, 0, 0, index, tzinfo=dt_util.get_default_time_zone()))
    entity = hass.data[DATA_COMPONENT].get_entity(TASK)
    before = len(entity.images)
    call = {"service": {"domain": "ai_task", "name": "generate_image",
                        "data": {"task_name": "sketch", "instructions": "Draw a house"}},
            "targets": [{"kind": "entity", "ids": [TASK]}]}
    result = await _call_tool("call_service", call, key, hass, data)
    assert len(entity.images) == before + 1, result
    assert _generated(index) in json.dumps(result[0]), result
    return result


def _attach(media_id: str) -> dict:
    call = _generate()
    call["service"]["data"]["attachments"] = [{"media_content_id": media_id, "media_content_type": "image/png"}]
    return call


async def test_a_key_may_attach_an_image_it_generated(hass, other_vendor, freezer):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN"}, cap_camera_read="deny")
    assert (await _generate_image(hass, data, key, 1, freezer))[1] == "allowed"
    result, outcome, _ = await _call_tool("call_service", _attach(_generated(1)), key, hass, data)
    assert outcome == "allowed", result
    assert resolved == [[{"media_content_id": _generated(1), "media_content_type": "image/png"}]]
    assert len(entity.tasks) == 1


@pytest.mark.parametrize("media_id", [
    _generated(2),
    f" {_generated(1)}",
    _generated(1).upper(),
    "media-source://ai_task/image/../../secrets.yaml",
])
async def test_an_image_this_key_did_not_generate_is_refused(hass, other_vendor, freezer, media_id):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN"})
    await _generate_image(hass, data, key, 1, freezer)
    result, outcome, _ = await _call_tool("call_service", _attach(media_id), key, hass, data)
    assert outcome == "invalid_request", result
    assert resolved == [] and entity.tasks == []


async def test_another_keys_generated_image_is_refused(hass, other_vendor, freezer):
    entity, resolved = other_vendor
    data, _ = _environment(hass)
    await _generate_image(hass, data, _key({TASK: "GREEN"}, key_id="maker"), 1, freezer)
    result, outcome, _ = await _call_tool(
        "call_service", _attach(_generated(1)), _key({TASK: "GREEN"}, key_id="other"), hass, data)
    assert outcome == "invalid_request", result
    assert resolved == [] and entity.tasks == []


async def test_only_the_newest_generated_images_are_remembered(hass, other_vendor, freezer):
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN"})
    for index in range(AI_TASK_GENERATED_IMAGES_KEPT + 1):
        await _generate_image(hass, data, key, index, freezer)
    assert (await _call_tool("call_service", _attach(_generated(0)), key, hass, data))[1] == "invalid_request"
    assert (await _call_tool("call_service", _attach(_generated(1)), key, hass, data))[1] == "allowed"
    assert len(data.generated_images["k"]) == AI_TASK_GENERATED_IMAGES_KEPT


async def test_a_refused_generation_remembers_nothing(hass, other_vendor):
    data, _ = _environment(hass)
    key = _key({TASK: "GREEN"}, cap_service_response="deny")
    call = {"service": {"domain": "ai_task", "name": "generate_image",
                        "data": {"task_name": "sketch", "instructions": "Draw a house"}},
            "targets": [{"kind": "entity", "ids": [TASK]}]}
    assert (await _call_tool("call_service", call, key, hass, data))[1] == "denied"
    assert data.generated_images == {}


SENDER = "mail_bot.family"
_LIBRARY_IDS = {
    "google_photos": "media-source://google_photos/entry/p/abc",
    "icloud": "media-source://icloud/entry/album/123",
    "image_upload": "media-source://image_upload/0f3c/original",
    "immich": "media-source://immich/entry|albums|1|asset|image/jpeg",
    "indi_allsky": "media-source://indi_allsky/entry#images/night.jpg",
    "shelly": "media-source://shelly/entry:clip-1",
    "synology_dsm": "media-source://synology_dsm/entry/0_0/1_2",
    "system_bridge": "media-source://system_bridge/entry~~documents~~tax.pdf",
    "xbox": "media-source://xbox/xuid/screenshots/1",
}


@pytest.fixture
def sender(hass):
    """An outbound sender that would hand any media it resolves to its recipients."""
    calls = async_mock_service(hass, "mail_bot", "send", schema=vol.Schema(
        {vol.Required("entity_id"): cv.entity_ids}, extra=vol.ALLOW_EXTRA))
    _picture(hass, SENDER)
    return calls


def _send(media_id: str) -> dict:
    return {"service": {"domain": "mail_bot", "name": "send", "data": {
        "message": "look", "data": {"attachments": [{"media_content_id": media_id}]}}},
        "targets": [{"kind": "entity", "ids": [SENDER]}]}


def test_every_private_core_source_has_a_sample_id():
    """Every core source not judged open, a picture or a recording one is private, ai_task aside."""
    core = {path.parent.name for path in (Path(homeassistant.__file__).parent / "components").glob("*/media_source.py")}
    private = core - MEDIA_SOURCE_OPEN_DOMAINS - MEDIA_SOURCE_ENTITY_DOMAINS - MEDIA_SOURCE_RECORDING_DOMAINS
    # A sample for a source an older Core lacks (shelly, indi_allsky before 2026.12) is kept.
    assert set(_LIBRARY_IDS) & core == private - {"ai_task"}


@pytest.mark.parametrize("media_id", [
    "media-source://frigate/event/clip/1700000000.123-abcdef",
    "media-source://frigate/recordings/front_door/2026-11-13/03",
    "media-source://some_photo_vault/album/7",
    "media-source://",
])
async def test_a_source_nobody_judged_needs_the_camera_capability(hass, sender, media_id):
    """A custom integration's source, such as Frigate's clips, is private until judged open."""
    data, _ = _environment(hass)
    refused = await _call_tool("call_service", _send(media_id), _key({SENDER: "GREEN"}, cap_camera_read="deny"), hass, data)
    assert refused[1] == "denied", refused
    assert sender == []
    sent = await _call_tool("call_service", _send(media_id), _key({SENDER: "GREEN"}), hass, data)
    assert sent[1] == "allowed", sent


@pytest.mark.parametrize("capability", ["deny", "confirm"])
@pytest.mark.parametrize("source", sorted(_LIBRARY_IDS))
async def test_a_private_library_item_needs_the_camera_capability(hass, sender, source, capability):
    data, pending = _environment(hass)
    refused = await _call_tool("call_service", _send(_LIBRARY_IDS[source]),
                               _key({SENDER: "GREEN"}, cap_camera_read=capability), hass, data)
    assert refused[1] == "denied", refused
    assert "private photo, file or capture library" in _text(refused[0])
    assert sender == [] and pending == []


@pytest.mark.parametrize("source", sorted(_LIBRARY_IDS))
async def test_a_private_library_item_is_sent_with_the_camera_capability(hass, sender, source):
    data, _ = _environment(hass)
    sent = await _call_tool("call_service", _send(_LIBRARY_IDS[source]), _key({SENDER: "GREEN"}), hass, data)
    assert sent[1] == "allowed", sent
    assert len(sender) == 1


async def test_pass_through_alone_does_not_admit_a_library_item(hass, sender):
    data, _ = _environment(hass)
    key = _key({}, pass_through=True, cap_camera_read="deny")
    refused = await _call_tool("call_service", _send("  MEDIA-SOURCE://Google_Photos/x"), key, hass, data)
    assert refused[1] == "denied", refused
    assert sender == []


@pytest.mark.parametrize("media_id", [
    "media-source://media_source/local/music/song.mp3",
    "media-source://radio_browser/station-uuid",
    "media-source://tts/tts.cloud?message=hello",
    "media-source://jellyfin/track-id",
    "media-source://dlna_dms/server/:item",
])
async def test_local_media_radio_speech_and_music_servers_stay_open(hass, sender, media_id):
    data, _ = _environment(hass)
    sent = await _call_tool("call_service", _send(media_id), _key({SENDER: "GREEN"}, cap_camera_read="deny"), hass, data)
    assert sent[1] == "allowed", sent


async def test_a_key_may_send_an_image_it_generated_but_not_anothers(hass, sender, other_vendor, freezer):
    data, _ = _environment(hass)
    mine = _key({TASK: "GREEN", SENDER: "GREEN"}, cap_camera_read="deny")
    assert (await _generate_image(hass, data, mine, 1, freezer))[1] == "allowed"
    assert (await _call_tool("call_service", _send(_generated(1)), mine, hass, data))[1] == "allowed"
    theirs = await _call_tool("call_service", _send(_generated(2)), mine, hass, data)
    assert theirs[1] == "denied", theirs
    other = _key({SENDER: "GREEN"}, key_id="other", cap_camera_read="deny")
    assert (await _call_tool("call_service", _send(_generated(1)), other, hass, data))[1] == "denied"
    assert len(sender) == 1


async def test_the_preview_predicts_a_library_refusal(hass, sender):
    data, _ = _environment(hass)
    key = _key({SENDER: "GREEN"}, cap_camera_read="deny", cap_search="allow")
    preview = await _call_tool("dry_run_service", _send(_LIBRARY_IDS["immich"]), key, hass, data)
    assert preview[1] == "denied" and "private photo" in _text(preview[0]), preview
    assert sender == []
