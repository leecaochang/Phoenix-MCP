"""A picture read through the Phoenix LLM API says it was not delivered, and how to have it described.

Home Assistant's llm.ToolResult carries JSON only, so the image block of get_entity_image cannot
reach a conversation agent. The Assist result says so, and suggests ai_task.generate_data with the
picture as an attachment only to a key that may run that call with no approval.
"""

from __future__ import annotations

import importlib
import json
import sys
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.assist_api import PhoenixAssistTool
from custom_components.phoenix_mcp.const import DOMAIN, MESA_MODE_OFF
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools.camera import picture_describers
from tests.runtime_fixtures import (
    assist_ctx, assist_result_parts, assist_tool_input, make_assist_data, patch_readers,
)

_DATA_TASK_WITH_ATTACHMENTS = 3
_DATA_TASK_ONLY = 1


def _key(*, response: str = "allow", ai_task: str = "GREEN", camera: str = "allow") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="picture-test", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_camera_read=camera, cap_service_response=response,
        permissions=PermissionTree(domains={
            "camera": PermissionNode(state="GREEN"), "image": PermissionNode(state="GREEN"),
            "ai_task": PermissionNode(state=ai_task),
        }),
    )


def _ai_task(hass, object_id: str, features: int | None, *, platform: str = "anthropic",
             state: str = "unknown") -> str:
    entry = er.async_get(hass).async_get_or_create(
        "ai_task", platform, object_id, suggested_object_id=object_id)
    hass.states.async_set(entry.entity_id, state,
                          {} if features is None else {"supported_features": features})
    return entry.entity_id


@pytest.fixture
def ai_task_unloaded(hass):
    """Core's ai_task services registered while the ai_task component itself is not loaded."""
    importlib.import_module("homeassistant.components.ai_task.services").async_setup_services(hass)


@pytest.fixture(autouse=True)
async def picture_components(hass, request):
    """Core's camera, image and ai_task components, as a running Home Assistant has them."""
    _camera_module()
    if "ai_task_unloaded" not in request.fixturenames:
        for domain in ("homeassistant", "camera", "image", "ai_task"):
            assert await async_setup_component(hass, domain, {})


async def _describer(hass, object_id: str = "claude_ai_task"):
    """A real AI Task entity taking data tasks with attachments; it keeps each task Core hands it."""
    from homeassistant.components.ai_task import AITaskEntity, AITaskEntityFeature, GenDataTaskResult

    class _Describer(AITaskEntity):
        _attr_supported_features = AITaskEntityFeature.GENERATE_DATA | AITaskEntityFeature.SUPPORT_ATTACHMENTS
        _attr_unique_id = object_id

        def __init__(self) -> None:
            self.entity_id = f"ai_task.{object_id}"
            self.tasks: list = []

        async def _async_generate_data(self, task, chat_log) -> GenDataTaskResult:
            self.tasks.append(task)
            return GenDataTaskResult(conversation_id=chat_log.conversation_id, data="A person holding a parcel.")

    entity = _Describer()
    await hass.data["ai_task"].async_add_entities([entity])
    return entity


def _camera_module():
    """Load HA's camera module without requiring its optional JPEG library."""
    sys.modules.setdefault("turbojpeg", SimpleNamespace(TurboJPEG=type("TurboJPEG", (), {})))
    return importlib.import_module("homeassistant.components.camera")


def _mcp_data() -> PhoenixData:
    store = MagicMock()
    store.get_settings.return_value = SimpleNamespace(mesa_mode=MESA_MODE_OFF)
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), mesa=None,
                       mesa_setup_failed=False)


async def _picture_result(hass, key: AccessKeyRecord, entity_id: str = "camera.front_door") -> dict:
    """The real get_entity_image result, as an MCP client receives it, from a real camera entity."""

    class _Camera(_camera_module().Camera):
        def __init__(self) -> None:
            super().__init__()
            self.entity_id = entity_id

        async def async_camera_image(self, width=None, height=None) -> bytes:
            return b"\xff\xd8jpeg-bytes"

    if hass.data["camera"].get_entity(entity_id) is None:
        await hass.data["camera"].async_add_entities([_Camera()])
    result, outcome, _ = await _call_tool("get_entity_image", {"entity_id": entity_id}, key, hass,
                                          _mcp_data(), "req-1", None)
    assert outcome == "allowed"
    return result


async def _through_assist(hass, key: AccessKeyRecord, result: dict) -> tuple[dict, object]:
    hass.data[DOMAIN] = make_assist_data(key, bound_id=key.id)

    async def dispatch(*_args, **_kwargs):
        return {"result": result}, "get_entity_image", "camera.front_door", "allowed"

    tool = PhoenixAssistTool("get_entity_image", "d", MagicMock(), key.id)
    with patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch), \
         patch("custom_components.phoenix_mcp.assist_api._current_dispatch_access_key", return_value=key):
        return assist_result_parts(await tool.async_call(hass, assist_tool_input({}), assist_ctx()))


async def test_an_mcp_client_still_gets_the_image_block(hass) -> None:
    result = await _picture_result(hass, _key())
    assert [block["type"] for block in result["content"]] == ["text", "image"]


async def test_the_assist_route_says_the_picture_was_not_delivered(hass) -> None:
    key = _key(response="deny")
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    body, error = await _through_assist(hass, key, await _picture_result(hass, key))

    assert not error
    assert body["entity_id"] == "camera.front_door"
    assert body["picture_delivered"] is False
    assert "not seen" in body["picture_notice"]
    # No response capability: no suggestion it could not use.
    assert "describe_picture" not in body
    assert "data" not in json.dumps(body).replace('"mime_type"', "")


async def test_a_key_that_can_run_the_call_is_told_how_to_have_it_described(hass) -> None:
    key = _key()
    describer = _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    body, _ = await _through_assist(hass, key, await _picture_result(hass, key))

    suggestion = body["describe_picture"]
    assert "another model's description" in suggestion["note"]
    assert "model provider" in suggestion["note"]
    call = suggestion["call"]
    assert call["service"]["domain"] == "ai_task" and call["service"]["name"] == "generate_data"
    assert call["service"]["data"]["attachments"] == [
        {"media_content_id": "media-source://camera/camera.front_door", "media_content_type": "image/jpeg"}]
    assert call["targets"] == [{"kind": "entity", "ids": [describer]}]
    assert "other_ai_task_entities" not in suggestion


async def test_the_suggested_call_passes_call_service_and_reaches_the_ai_task(hass) -> None:
    key = _key()
    describer = await _describer(hass)
    body, _ = await _through_assist(hass, key, await _picture_result(hass, key))
    call = body["describe_picture"]["call"]
    assert call["targets"] == [{"kind": "entity", "ids": [describer.entity_id]}]
    call["service"]["data"]["instructions"] = "Is anyone at the door?"
    result, outcome, _ = await _call_tool("call_service", call, key, hass, _mcp_data(), "req-2", None)

    assert outcome == "allowed", result
    task, = describer.tasks
    assert task.instructions == "Is anyone at the door?"
    # Core resolved the camera picture behind the media-source ID into a file for the task.
    attachment, = task.attachments
    assert attachment.media_content_id == "media-source://camera/camera.front_door"
    assert attachment.mime_type == "image/jpeg"
    assert "A person holding a parcel." in result["content"][0]["text"]


async def test_an_image_entity_is_attached_by_its_own_media_source(hass) -> None:
    key = _key()
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    result = {"content": [
        {"type": "text", "text": json.dumps({"entity_id": "image.vacuum_map", "mime_type": "image/png"})},
        {"type": "image", "data": "iVBORw0KGgo=", "mimeType": "image/png"},
    ]}
    body, _ = await _through_assist(hass, key, result)
    assert body["describe_picture"]["call"]["service"]["data"]["attachments"][0] == {
        "media_content_id": "media-source://image/image.vacuum_map", "media_content_type": "image/png"}


async def test_a_result_without_a_picture_gets_no_notice(hass) -> None:
    key = _key()
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    body, _ = await _through_assist(hass, key, {"content": [{"type": "text", "text": '{"state": "on"}'}]})
    assert body == {"state": "on"}


async def test_several_describers_are_named_and_the_first_is_suggested(hass) -> None:
    key = _key()
    second = _ai_task(hass, "z_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    first = _ai_task(hass, "a_ai_task", _DATA_TASK_WITH_ATTACHMENTS | 4)
    body, _ = await _through_assist(hass, key, await _picture_result(hass, key))
    assert body["describe_picture"]["call"]["targets"][0]["ids"] == [first]
    assert body["describe_picture"]["other_ai_task_entities"] == [second]


@pytest.mark.parametrize("features", [None, _DATA_TASK_ONLY, 2, "3"])
async def test_an_ai_task_that_cannot_take_an_attached_data_task_is_not_suggested(hass, features) -> None:
    _ai_task(hass, "claude_ai_task", features)
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == []


async def test_an_unavailable_ai_task_is_not_suggested(hass) -> None:
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS, state="unavailable")
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == []


async def test_phoenixs_own_ai_task_is_not_suggested(hass) -> None:
    _ai_task(hass, "phoenix_ai_task", _DATA_TASK_WITH_ATTACHMENTS, platform=DOMAIN)
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == []


@pytest.mark.parametrize(("response", "scope"), [
    ("deny", "GREEN"), ("confirm", "GREEN"), ("allow", "YELLOW"), ("allow", "RED"),
])
async def test_a_key_that_cannot_run_the_call_without_approval_gets_no_suggestion(hass, response, scope) -> None:
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    assert picture_describers("camera.front_door", "image/jpeg", _key(response=response, ai_task=scope), hass) == []


async def test_a_key_that_can_is_offered_the_ai_task(hass) -> None:
    describer = _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == [describer]


async def test_nothing_is_suggested_while_ai_task_is_not_loaded(hass, ai_task_unloaded) -> None:
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    assert hass.services.has_service("ai_task", "generate_data")
    assert "ai_task" not in hass.config.components
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == []


async def test_nothing_is_suggested_while_the_service_is_missing(hass) -> None:
    _ai_task(hass, "claude_ai_task", _DATA_TASK_WITH_ATTACHMENTS)
    hass.services.async_remove("ai_task", "generate_data")
    assert picture_describers("camera.front_door", "image/jpeg", _key(), hass) == []
