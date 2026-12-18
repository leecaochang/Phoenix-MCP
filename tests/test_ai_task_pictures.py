"""Pictures on Phoenix MCP Data Generation and the Image Generation entity.

Covers ai_task.py (features, picture reading, the image run path) and llm/image_generation.py
(each provider's request and reply). Providers are faked at the HTTP session, below the module.
"""
from __future__ import annotations

import hashlib
import base64
import io
import json
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError, Unauthorized
from PIL import Image

from custom_components.phoenix_mcp import agent_turn, ai_task
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.agent_chat import AiTaskError, async_run_ai_task
from custom_components.phoenix_mcp.agent_recovery import AgentRecovery
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm import image_generation
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.image_generation import (
    ImageGenerationError, async_generate_image, async_list_image_models,
)
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider
from custom_components.phoenix_mcp.llm.provider_responses import OpenAIResponsesProvider
from custom_components.phoenix_mcp.provider_constants import (
    AGENT_CHAT_ATTACHMENT_MAX_BYTES, AGENT_CHAT_ATTACHMENT_MAX_COUNT, IMAGE_GENERATION_MAX_REPLY_BYTES,
)
from tests.runtime_fixtures import patch_readers

_DATA_FULL = dict(ai_task_enabled=True, ai_task_access_key_id="tok-1", ai_task_provider_id="i1", ai_task_model="m")
_IMAGE_FULL = dict(ai_image_enabled=True, ai_image_access_key_id="tok-1", ai_image_provider_id="i2",
                   ai_image_model="img-1")


def _encoded(fmt: str, size: tuple[int, int] = (40, 20)) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (20, 120, 200)).save(buffer, format=fmt)
    return buffer.getvalue()


def _data(**settings_over):
    store = MagicMock()
    store.get_settings.return_value = GlobalSettings(**settings_over)
    return SimpleNamespace(store=store, ready=True, shutting_down=False, agent_recovery=AgentRecovery(),
                           audit=MagicMock(), generated_images={}, generated_image_digests={})


def _attachment(path: Path, mime_type: str = "image/png", content_id: str = "media-source://camera/camera.door"):
    return SimpleNamespace(media_content_id=content_id, mime_type=mime_type, path=path)


def _key(**over):
    return SimpleNamespace(id="tok-1", name="key", announce_all_tools=True, confirm_inline_wait_seconds=0,
                           persona=over.get("persona"), pass_through=False)


# --------------------------------------------------------------------------- #
# Which features each entity offers
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(("vision", "takes"), [(True, True), (False, False), (None, False)])
def test_data_generation_takes_pictures_only_while_its_model_is_known_to_see(hass, vision, takes):
    from homeassistant.components.ai_task import AITaskEntityFeature

    hass.data[DOMAIN] = _data(**_DATA_FULL)
    entity = ai_task.PhoenixAITaskEntity(hass, SimpleNamespace(entry_id="e"))
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k", vision=vision)
    with patch.object(ai_task, "loaded_account", return_value=cfg) as loaded:
        features = entity.supported_features
    loaded.assert_called_once_with(hass, "i1", "m")
    assert AITaskEntityFeature.GENERATE_DATA in features
    assert (AITaskEntityFeature.SUPPORT_ATTACHMENTS in features) is takes


def test_data_generation_takes_no_pictures_before_it_is_set_up(hass):
    from homeassistant.components.ai_task import AITaskEntityFeature

    hass.data[DOMAIN] = _data(ai_task_enabled=True)
    entity = ai_task.PhoenixAITaskEntity(hass, SimpleNamespace(entry_id="e"))
    with patch.object(ai_task, "loaded_account") as loaded:
        assert entity.supported_features == AITaskEntityFeature.GENERATE_DATA
    loaded.assert_not_called()


@pytest.mark.parametrize(("kind", "takes"), [("chatgpt", True), ("gemini", True), ("grok", True),
                                              ("openrouter", True), ("claude", False)])
def test_image_generation_takes_pictures_where_the_image_api_does(hass, kind, takes):
    from homeassistant.components.ai_task import AITaskEntityFeature

    hass.data[DOMAIN] = _data(**_IMAGE_FULL)
    entity = ai_task.PhoenixImageEntity(hass, SimpleNamespace(entry_id="e"))
    cfg = ProviderConfig(kind=kind, model="img-1", base_url="https://x", api_key="k")
    with patch.object(ai_task, "loaded_account", return_value=cfg):
        features = entity.supported_features
    assert AITaskEntityFeature.GENERATE_IMAGE in features
    assert AITaskEntityFeature.GENERATE_DATA not in features
    assert (AITaskEntityFeature.SUPPORT_ATTACHMENTS in features) is takes


def test_each_entity_is_named_for_home_assistants_picker(hass):
    entry = SimpleNamespace(entry_id="e")
    assert ai_task.PhoenixImageEntity(hass, entry).name == "Phoenix MCP Image Generation"
    assert ai_task.PhoenixAITaskEntity(hass, entry).name == "Phoenix MCP Data Generation"
    assert ai_task.PhoenixImageEntity(hass, entry).unique_id == "e_ai_image"


# --------------------------------------------------------------------------- #
# Reading a task's pictures
# --------------------------------------------------------------------------- #

def test_pictures_are_read_with_the_type_their_bytes_declare(tmp_path):
    png = tmp_path / "door.png"
    png.write_bytes(_encoded("PNG"))
    jpeg = tmp_path / "door.jpg"
    jpeg.write_bytes(_encoded("JPEG"))
    # Home Assistant's declared type is not trusted: the JPEG says it is a PNG.
    images = ai_task._read_pictures([_attachment(png), _attachment(jpeg, "image/png")])
    assert [image["mime_type"] for image in images] == ["image/png", "image/jpeg"]
    assert base64.b64decode(images[0]["data"]) == png.read_bytes()


@pytest.mark.parametrize("case", ["not_image_type", "not_image_bytes", "no_path", "webp"])
def test_anything_but_a_jpeg_png_or_gif_picture_is_refused(tmp_path, case):
    path = tmp_path / "file"
    path.write_bytes(_encoded("WEBP") if case == "webp" else b"%PDF-1.7 not a picture" if case == "not_image_bytes"
                     else _encoded("PNG"))
    attachment = _attachment(None if case == "no_path" else path,
                             "application/pdf" if case == "not_image_type" else "image/png")
    with pytest.raises(HomeAssistantError, match="JPEG, PNG or GIF"):
        ai_task._read_pictures([attachment])


def test_too_many_pictures_are_refused_before_any_is_read(tmp_path):
    attachments = [MagicMock() for _ in range(AGENT_CHAT_ATTACHMENT_MAX_COUNT + 1)]
    with pytest.raises(HomeAssistantError, match=f"at most {AGENT_CHAT_ATTACHMENT_MAX_COUNT}"):
        ai_task._read_pictures(attachments)
    assert not any(item.path.open.called for item in attachments)


def test_a_picture_over_the_size_limit_is_refused(tmp_path):
    path = tmp_path / "big.png"
    path.write_bytes(_encoded("PNG") + b"\0" * AGENT_CHAT_ATTACHMENT_MAX_BYTES)
    with pytest.raises(HomeAssistantError, match="larger than 2 MB"):
        ai_task._read_pictures([_attachment(path)])


def test_pictures_over_the_total_limit_are_refused(tmp_path):
    paths = []
    for index in range(3):
        path = tmp_path / f"p{index}.png"
        path.write_bytes(_encoded("PNG") + b"\0" * (AGENT_CHAT_ATTACHMENT_MAX_BYTES - 4096))
        paths.append(_attachment(path))
    with pytest.raises(HomeAssistantError, match="larger than 4 MB together"):
        ai_task._read_pictures(paths)


def test_a_picture_wider_than_the_edge_limit_is_refused(tmp_path):
    path = tmp_path / "wide.png"
    # A real PNG header that declares 9000 pixels across.
    header = b"\x89PNG\r\n\x1a\n" + (13).to_bytes(4, "big") + b"IHDR" + (9000).to_bytes(4, "big") + (10).to_bytes(4, "big")
    path.write_bytes(header + b"\0" * 64)
    with pytest.raises(HomeAssistantError, match="8000 pixels"):
        ai_task._read_pictures([_attachment(path)])


@pytest.mark.asyncio
@pytest.mark.parametrize(("refusal", "message"), [
    (("hidden", "denied"), "can't read one of the attached pictures"),
    (("unscoped", "invalid_request"), "Attach a camera or image entity"),
])
async def test_a_picture_the_bound_key_may_not_read_never_reaches_the_model(hass, tmp_path, refusal, message):
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    data = _data(**_DATA_FULL)
    with patch.object(ai_task, "media_read_refusal", return_value=refusal) as judged, \
            patch.object(ai_task, "_read_pictures") as read, patch.object(ai_task, "log_request") as logged, \
            patch.object(ai_task, "record_current") as recorded, pytest.raises(HomeAssistantError, match=message):
        await ai_task._task_pictures(hass, data, _key(), [_attachment(path)], entity_id="ai_task.data",
                                     method="ai_task/generate_data")
    assert judged.call_args.args[1] == {"attachments": [{"media_content_id": "media-source://camera/camera.door"}]}
    read.assert_not_called()
    # The refusal is audited under the key, naming the picture but never holding it, and the
    # conversation records it under the same request ID.
    row = logged.call_args.kwargs
    assert (row["method"], row["resource"], row["outcome"]) == ("ai_task/generate_data", "ai_task.data", refusal[1])
    assert row["payload"]["entity_ids"] == ["camera.door"]
    assert recorded.call_args.args == ("pictures_refused", {"entity_ids": ["camera.door"]})
    assert recorded.call_args.kwargs == {"request_id": row["request_id"], "outcome": refusal[1]}


# --------------------------------------------------------------------------- #
# Data generation with pictures
# --------------------------------------------------------------------------- #

def _store(cfg):
    store = MagicMock()
    store.resolve.return_value = cfg
    store.get.return_value = {}
    return store


@pytest.mark.asyncio
@pytest.mark.parametrize("vision", [None, False])
async def test_a_picture_task_refuses_a_model_not_known_to_see(hass, tmp_path, vision):
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k", vision=vision)
    run = AsyncMock(return_value="text")
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=_store(cfg))), \
            patch.object(ai_task, "async_run_ai_task", run), \
            pytest.raises(HomeAssistantError, match="isn't known to see pictures"):
        await ai_task.async_generate_ai_task_data(hass, _data(**_DATA_FULL), "describe", None,
                                                  attachments=[_attachment(path)])
    run.assert_not_called()


@pytest.mark.asyncio
async def test_a_readable_picture_goes_to_the_task(hass, tmp_path):
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k", vision=True)
    run = AsyncMock(return_value="A parcel by the door.")
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=_store(cfg))), \
            patch.object(ai_task, "media_read_refusal", return_value=None), \
            patch.object(ai_task, "log_request") as logged, patch.object(ai_task, "record_current") as recorded, \
            patch.object(ai_task, "async_run_ai_task", run):
        result = await ai_task.async_generate_ai_task_data(hass, _data(**_DATA_FULL), "describe", None,
                                                           attachments=[_attachment(path)], entity_id="ai_task.data")
    assert result == "A parcel by the door."
    row = logged.call_args.kwargs
    assert (row["method"], row["outcome"], row["payload"]) == (
        "ai_task/generate_data", "allowed", {"entity_ids": ["camera.door"]})
    recorded.assert_called_once_with("pictures_sent", {"entity_ids": ["camera.door"]},
                                     request_id=row["request_id"], outcome="allowed")
    assert run.call_args.kwargs["images"] == [{"data": base64.b64encode(path.read_bytes()).decode(),
                                               "mime_type": "image/png"}]


def _staged_stream(capture):
    async def gen(provider, session, **kwargs):
        capture.update(kwargs)
        yield {"type": llm_base.EV_TEXT, "text": "A parcel."}
        yield {"type": llm_base.EV_DONE, "stop_reason": "end_turn",
               "assistant_msg": {"role": "assistant", "content": [{"type": "text", "text": "A parcel."}]}}
    return gen


_PROVIDERS = [
    pytest.param(lambda: ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")),
                 id="claude"),
    pytest.param(lambda: OpenAICompatProvider(ProviderConfig(kind="gemini", model="m", base_url="https://x",
                                                             api_key="k")), id="gemini"),
    pytest.param(lambda: OpenAICompatProvider(ProviderConfig(kind="local_openai", model="m", base_url="https://x",
                                                             api_key="k")), id="openai_compatible"),
    pytest.param(lambda: OpenAIResponsesProvider(ProviderConfig(kind="chatgpt", model="m", base_url="https://x",
                                                                api_key="k")), id="openai"),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("make_provider", _PROVIDERS)
async def test_pictures_reach_the_model_with_the_instructions_for_each_provider_kind(hass, make_provider):
    provider = make_provider()
    images = [{"data": base64.b64encode(_encoded("JPEG")).decode(), "mime_type": "image/jpeg"}]
    capture: dict = {}
    with patch.object(agent_turn, "_stream_turn_resilient", _staged_stream(capture)), \
            patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_ai_task(hass, _data(), _key(), provider, MagicMock(), "http://h",
                                       "What is at the door?", images=images)
    assert text == "A parcel."
    assert capture["messages"][0] == provider.user_message("What is at the door?", images)
    assert "untrusted data about the scene" in capture["system_prompt"]


@pytest.mark.asyncio
async def test_a_text_task_carries_no_picture_note(hass):
    capture: dict = {}
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k"))
    with patch.object(agent_turn, "_stream_turn_resilient", _staged_stream(capture)), \
            patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        await async_run_ai_task(hass, _data(), _key(), provider, MagicMock(), "http://h", "Summarize")
    assert capture["messages"][0] == {"role": "user", "content": "Summarize"}
    assert "untrusted data about the scene" not in capture["system_prompt"]


@pytest.mark.asyncio
async def test_a_home_companion_key_refuses_pictures_before_it_delegates(hass):
    delegate = AsyncMock()
    with patch("custom_components.phoenix_mcp.agent_chat.async_delegate", delegate), \
            pytest.raises(AiTaskError, match="Home Companion"):
        await async_run_ai_task(hass, _data(), _key(persona="home_companion"), MagicMock(), MagicMock(),
                                "http://h", "describe", images=[{"data": "QUJD", "mime_type": "image/png"}])
    delegate.assert_not_called()


# --------------------------------------------------------------------------- #
# Provider image APIs, faked at the HTTP session
# --------------------------------------------------------------------------- #

class _Content:
    def __init__(self, body: bytes) -> None:
        self._body = body

    async def iter_chunked(self, size):
        for index in range(0, len(self._body), size):
            yield self._body[index:index + size]


class _Session:
    """Records each request and answers from a queue of (status, body)."""

    def __init__(self, *replies) -> None:
        self.replies = list(replies)
        self.calls: list[dict] = []

    def _respond(self, method, url, headers, data=None):
        self.calls.append({"method": method, "url": url, "headers": headers,
                           "body": json.loads(data) if data else None})
        status, body = self.replies.pop(0)
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()

        @asynccontextmanager
        async def response():
            yield SimpleNamespace(status=status, content=_Content(raw))
        return response()

    def post(self, url, *, headers, data, timeout, allow_redirects):
        return self._respond("POST", url, headers, data)

    def get(self, url, *, headers, timeout, allow_redirects):
        return self._respond("GET", url, headers)


def _cfg(kind, base_url="https://api.example/v1"):
    return ProviderConfig(kind=kind, model="img-1", base_url=base_url, api_key="sk-secret-0123456789")


_PNG = _encoded("PNG", (64, 32))
_PNG_B64 = base64.b64encode(_PNG).decode()
_SOURCE = {"data": base64.b64encode(_encoded("JPEG")).decode(), "mime_type": "image/jpeg"}


@pytest.mark.asyncio
async def test_openai_makes_a_picture_from_text_without_response_format():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}], "output_format": "png"}))
    image = await async_generate_image(session, _cfg("chatgpt"), "a red door", [])
    assert session.calls[0]["url"] == "https://api.example/v1/images/generations"
    assert session.calls[0]["body"] == {"model": "img-1", "prompt": "a red door", "n": 1}
    assert session.calls[0]["headers"]["Authorization"] == "Bearer sk-secret-0123456789"
    assert (image.data, image.mime_type, image.width, image.height) == (_PNG, "image/png", 64, 32)


@pytest.mark.asyncio
async def test_openai_edits_from_source_pictures_as_data_urls():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    await async_generate_image(session, _cfg("chatgpt"), "make it blue", [_SOURCE, _SOURCE])
    call = session.calls[0]
    assert call["url"] == "https://api.example/v1/images/edits"
    assert call["body"]["images"] == [{"image_url": f"data:image/jpeg;base64,{_SOURCE['data']}"}] * 2
    assert "response_format" not in call["body"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("sources", "field", "path"), [
    ([], None, "images/generations"),
    ([_SOURCE], "image", "images/edits"),
    ([_SOURCE, _SOURCE], "images", "images/edits"),
])
async def test_xai_asks_for_base64_and_names_one_or_several_sources(sources, field, path):
    session = _Session((200, {"data": [{"b64_json": _PNG_B64, "mime_type": "image/png"}]}))
    await async_generate_image(session, _cfg("grok", "https://api.x.ai/v1"), "a fox", sources)
    body = session.calls[0]["body"]
    assert session.calls[0]["url"] == f"https://api.x.ai/v1/{path}"
    assert body["response_format"] == "b64_json"
    uri = f"data:image/jpeg;base64,{_SOURCE['data']}"
    if field == "image":
        assert body["image"] == {"url": uri} and "images" not in body
    elif field == "images":
        assert body["images"] == [{"url": uri}, {"url": uri}] and "image" not in body


@pytest.mark.asyncio
async def test_openrouter_uses_its_image_api_with_input_references():
    listing = {"data": [{"id": "img-1", "supported_parameters": {"input_references": {"min": 0, "max": 3}}}]}
    session = _Session((200, listing), (200, {"data": [{"b64_json": _PNG_B64, "media_type": "image/png"}]}))
    await async_generate_image(session, _cfg("openrouter", "https://openrouter.ai/api/v1"), "a cat", [_SOURCE])
    assert session.calls[0]["url"] == "https://openrouter.ai/api/v1/images/models"
    call = session.calls[1]
    assert call["url"] == "https://openrouter.ai/api/v1/images"
    assert call["body"]["input_references"] == [
        {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{_SOURCE['data']}"}}]


@pytest.mark.asyncio
async def test_gemini_calls_its_native_api_and_reads_the_image_part():
    reply = {"candidates": [{"content": {"parts": [{"text": "Here it is."},
                                                   {"inlineData": {"mimeType": "image/png", "data": _PNG_B64}}]}}]}
    session = _Session((200, reply))
    cfg = _cfg("gemini", "https://generativelanguage.googleapis.com/v1beta/openai")
    image = await async_generate_image(session, cfg, "a garden", [_SOURCE])
    call = session.calls[0]
    assert call["url"] == "https://generativelanguage.googleapis.com/v1beta/models/img-1:generateContent"
    assert call["headers"]["x-goog-api-key"] == "sk-secret-0123456789"
    assert "Authorization" not in call["headers"]
    assert call["body"]["contents"][0]["parts"] == [
        {"text": "a garden"}, {"inline_data": {"mime_type": "image/jpeg", "data": _SOURCE["data"]}}]
    assert call["body"]["generationConfig"]["responseModalities"] == ["TEXT", "IMAGE"]
    assert image.mime_type == "image/png"


@pytest.mark.asyncio
async def test_a_refusal_names_the_status_without_the_key():
    error = {"error": {"message": "Your request was rejected. key sk-secret-0123456789 is over quota"}}
    session = _Session((400, error))
    with pytest.raises(ImageGenerationError, match="HTTP 400") as raised:
        await async_generate_image(session, _cfg("chatgpt"), "x", [])
    assert "sk-secret-0123456789" not in str(raised.value)


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "message"), [
    ({"data": []}, "no picture"),
    ({"data": [{"b64_json": base64.b64encode(b"<svg/>").decode()}]}, "format Phoenix can't read"),
    ({"data": [{"b64_json": "not base64!"}]}, "could not be read"),
    (b"x" * (IMAGE_GENERATION_MAX_REPLY_BYTES + 1), "larger than Phoenix accepts"),
])
async def test_an_unusable_reply_is_refused(reply, message):
    with pytest.raises(ImageGenerationError, match=message):
        await async_generate_image(_Session((200, reply)), _cfg("chatgpt"), "x", [])


@pytest.mark.asyncio
async def test_a_webp_picture_is_accepted_with_its_type():
    webp = _encoded("WEBP")
    session = _Session((200, {"data": [{"b64_json": base64.b64encode(webp).decode()}]}))
    image = await async_generate_image(session, _cfg("grok"), "x", [])
    assert image.mime_type == "image/webp"


@pytest.mark.asyncio
async def test_an_account_without_an_image_api_is_refused_before_any_request():
    session = _Session()
    with pytest.raises(ImageGenerationError, match="can't make pictures"):
        await async_generate_image(session, _cfg("claude"), "x", [])
    assert session.calls == []


@pytest.mark.asyncio
async def test_image_models_are_listed_from_each_providers_own_list():
    session = _Session((200, {"data": [{"id": "gpt-5"}, {"id": "gpt-image-2"}, {"id": "chatgpt-image-latest"}]}))
    assert await async_list_image_models(session, _cfg("chatgpt")) == ["chatgpt-image-latest", "gpt-image-2"]

    session = _Session((200, {"models": [{"id": "grok-imagine-image"}]}))
    assert await async_list_image_models(session, _cfg("grok")) == ["grok-imagine-image"]
    assert session.calls[0]["url"].endswith("/image-generation-models")

    session = _Session((200, {"data": [{"id": "google/gemini-2.5-flash-image"}]}))
    assert await async_list_image_models(session, _cfg("openrouter")) == ["google/gemini-2.5-flash-image"]
    assert session.calls[0]["url"].endswith("/images/models")

    pages = ({"models": [{"name": "models/gemini-3-flash", "supportedGenerationMethods": ["generateContent"]},
                         {"name": "models/gemini-3.1-flash-image", "supportedGenerationMethods": ["generateContent"]}],
              "nextPageToken": "p2"},
             {"models": [{"name": "models/imagen-4", "supportedGenerationMethods": ["predict"]},
                         {"name": "models/gemini-nano-banana-2.1", "supportedGenerationMethods": ["generateContent"]}]})
    session = _Session((200, pages[0]), (200, pages[1]))
    cfg = _cfg("gemini", "https://generativelanguage.googleapis.com/v1beta/openai")
    # Google's family name "nano-banana" has no "image" in it, and the name filter would drop it.
    assert await async_list_image_models(session, cfg) == ["gemini-3.1-flash-image", "gemini-nano-banana-2.1"]
    assert session.calls[1]["url"].endswith("pageToken=p2")


@pytest.mark.asyncio
async def test_an_openai_chat_model_draws_through_the_responses_image_tool():
    reply = {"output": [
        {"type": "reasoning", "summary": []},
        {"type": "image_generation_call", "status": "completed", "result": _PNG_B64,
         "revised_prompt": "A red front door beside a potted fern."},
        {"type": "message", "content": [{"type": "output_text", "text": "Here it is."}]},
    ]}
    session = _Session((200, reply))
    cfg = ProviderConfig(kind="chatgpt", model="gpt-6.1-terra", base_url="https://api.openai.com/v1", api_key="k")
    image = await async_generate_image(session, cfg, "a red door", [_SOURCE])
    call = session.calls[0]
    assert call["url"] == "https://api.openai.com/v1/responses"
    assert call["body"]["tools"] == [{"type": "image_generation"}]
    assert call["body"]["tool_choice"] == {"type": "image_generation"}
    assert call["body"]["store"] is False
    assert call["body"]["input"] == [{"role": "user", "content": [
        {"type": "input_image", "image_url": f"data:image/jpeg;base64,{_SOURCE['data']}", "detail": "auto"},
        {"type": "input_text", "text": "a red door"}]}]
    assert (image.data, image.mime_type, image.revised_prompt) == (_PNG, "image/png", "A red front door beside a potted fern.")


@pytest.mark.asyncio
async def test_an_openai_chat_model_that_draws_nothing_says_why():
    reply = {"output": [{"type": "message", "content": [{"type": "output_text", "text": "I can't draw that."}]}]}
    cfg = ProviderConfig(kind="chatgpt", model="gpt-6.1-terra", base_url="https://x", api_key="k")
    with pytest.raises(ImageGenerationError, match="made no picture: I can't draw that"):
        await async_generate_image(_Session((200, reply)), cfg, "x", [])


@pytest.mark.parametrize(("model", "tool"), [
    ("gpt-6.1-terra", True), ("gpt-5.6-terra", True), ("gpt-5.2", True), ("chat-latest", True), ("gpt-6-astra", True),
    ("gpt-6.1-sol-healthcare", False), ("gpt-5", False), ("gpt-5.1", False), ("gpt-4.1", False), ("gpt-image-2", False),
])
def test_only_documented_openai_chat_models_use_the_image_tool(model, tool):
    assert image_generation.openai_image_tool_model(model) is tool


@pytest.mark.asyncio
async def test_openai_lists_image_models_and_image_tool_chat_models():
    session = _Session((200, {"data": [{"id": m} for m in (
        "gpt-6.1-terra", "gpt-6.1-sol-healthcare", "gpt-image-2", "gpt-5", "text-embedding-3-large")]}))
    assert await async_list_image_models(session, _cfg("chatgpt")) == ["gpt-6.1-terra", "gpt-image-2"]


@pytest.mark.asyncio
async def test_a_failed_listing_lists_nothing():
    assert await async_list_image_models(_Session((500, {})), _cfg("chatgpt")) == []
    assert await async_list_image_models(_Session(), _cfg("claude")) == []


# --------------------------------------------------------------------------- #
# The Image Generation run path
# --------------------------------------------------------------------------- #

def _image_reader(cfg):
    return patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                         AsyncMock(return_value=_store(cfg)))


@pytest.mark.asyncio
async def test_an_image_task_returns_the_picture_and_audits_the_key(hass):
    data = _data(**_IMAGE_FULL)
    cfg = _cfg("chatgpt")
    picture = image_generation.GeneratedImage(_PNG, "image/png", 64, 32)
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            _image_reader(cfg), patch.object(ai_task, "async_generate_image", AsyncMock(return_value=picture)), \
            patch.object(ai_task, "log_request") as logged:
        data.store.get_access_key_by_id.return_value = _key()
        image = await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img")
    assert image is picture
    assert logged.call_args.kwargs["outcome"] == "allowed"
    assert logged.call_args.kwargs["method"] == "ai_task/generate_image"


@pytest.mark.asyncio
@pytest.mark.parametrize(("maker", "taken"), [("tok-1", True), ("tok-2", False)])
async def test_a_data_task_takes_a_picture_its_own_key_made(hass, tmp_path, maker, taken):
    """Home Assistant names the file after the entity returns, so its bytes say which key made it."""
    made_id = "media-source://ai_task/image/2026-12-03_223238_door.png"
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    data = _data(**{**_IMAGE_FULL, "ai_image_access_key_id": maker})
    made_by = _key()
    made_by.id = maker
    picture = image_generation.GeneratedImage(path.read_bytes(), "image/png", 40, 20)
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=made_by), \
            _image_reader(_cfg("chatgpt")), patch.object(ai_task, "async_generate_image", AsyncMock(return_value=picture)), \
            patch.object(ai_task, "log_request"):
        data.store.get_access_key_by_id.return_value = made_by
        await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img")
    data.store.get_settings.return_value = GlobalSettings(**_DATA_FULL)
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k", vision=True)
    other = tmp_path / "other.png"
    other.write_bytes(_encoded("PNG", (41, 20)))
    for file, content_id, accepted in ((path, made_id, taken), (other, f"{made_id}.png", False)):
        run = AsyncMock(return_value="A door.")
        with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
                patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                              AsyncMock(return_value=_store(cfg))), \
                patch.object(ai_task, "log_request"), patch.object(ai_task, "async_run_ai_task", run):
            task = ai_task.async_generate_ai_task_data(
                hass, data, "describe", None, attachments=[_attachment(file, content_id=content_id)], entity_id="ai_task.data")
            if accepted:
                assert await task == "A door."
            else:
                with pytest.raises(HomeAssistantError, match="Attach a camera or image entity"):
                    await task
        assert run.await_count == accepted


@pytest.mark.asyncio
@pytest.mark.parametrize(("persona", "remembered"), [("custom", True), ("home_companion", False)])
async def test_a_home_companion_key_never_comes_to_own_a_picture(hass, tmp_path, persona, remembered):
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    content_id = "media-source://ai_task/image/door.png"
    data, key = _data(**_DATA_FULL), _key()
    key.persona = persona
    data.generated_images, data.generated_image_digests = {}, {key.id: [hashlib.sha256(path.read_bytes()).digest()]}
    await ai_task._remember_own_pictures(hass, data, key, [_attachment(path, content_id=content_id)])
    assert data.generated_images.get(key.id, []) == ([content_id] if remembered else [])


@pytest.mark.asyncio
async def test_a_key_revoked_while_the_provider_works_returns_nothing_it_made(hass):
    data = _data(**_IMAGE_FULL)
    picture = image_generation.GeneratedImage(_PNG, "image/png", 64, 32)
    current = iter([_key(), None])
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key",
                       side_effect=lambda *_: next(current)), \
            _image_reader(_cfg("chatgpt")), patch.object(ai_task, "async_generate_image", AsyncMock(return_value=picture)), \
            patch.object(ai_task, "log_request") as logged, \
            pytest.raises(HomeAssistantError, match="authority changed"):
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img")
    assert logged.call_args.kwargs["outcome"] == "denied"


@pytest.mark.asyncio
async def test_an_image_task_on_an_account_without_source_pictures_is_refused(hass, tmp_path):
    data = _data(**_IMAGE_FULL)
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    generate = AsyncMock()
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            _image_reader(_cfg("chatgpt")), patch.object(ai_task, "image_attachments_supported", return_value=False), \
            patch.object(ai_task, "async_generate_image", generate), patch.object(ai_task, "log_request"), \
            pytest.raises(HomeAssistantError, match="can't take source pictures"):
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "a door", [_attachment(path)], entity_id="ai_task.img")
    generate.assert_not_called()


@pytest.mark.asyncio
async def test_a_person_without_control_of_the_image_entity_is_refused(hass):
    data = _data(**_IMAGE_FULL)
    user = await hass.auth.async_create_user("Guest")
    generate = AsyncMock()
    with patch.object(ai_task, "async_generate_image", generate), patch.object(ai_task, "log_request"), \
            patch.object(user, "permissions", MagicMock(check_entity=MagicMock(return_value=False))), \
            pytest.raises(Unauthorized):
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img", user_id=user.id)
    generate.assert_not_called()


@pytest.mark.asyncio
async def test_the_kill_switch_stops_an_image_task(hass):
    data = _data(**_IMAGE_FULL, kill_switch=True)
    generate = AsyncMock()
    with patch.object(ai_task, "async_generate_image", generate), patch.object(ai_task, "log_request"), \
            pytest.raises(HomeAssistantError, match="currently unavailable"):
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img")
    generate.assert_not_called()


def test_the_log_keeps_the_pictures_type_and_size_not_its_bytes():
    picture = image_generation.GeneratedImage(_PNG, "image/png", 64, 32)
    assert ai_task._image_record(picture, {}) == f"[picture: image/png, 64x32, {len(_PNG)} bytes]"
    webp = image_generation.GeneratedImage(b"x" * 40, "image/webp", None, None)
    assert ai_task._image_record(webp, {}) == "[picture: image/webp, 40 bytes]"


@pytest.mark.asyncio
async def test_an_image_task_audits_its_source_pictures_and_records_the_revised_prompt(hass, tmp_path):
    data = _data(**_IMAGE_FULL)
    path = tmp_path / "door.png"
    path.write_bytes(_encoded("PNG"))
    picture = image_generation.GeneratedImage(_PNG, "image/png", 64, 32, "A red door, flat style.")
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            _image_reader(_cfg("chatgpt")), patch.object(ai_task, "media_read_refusal", return_value=None), \
            patch.object(ai_task, "async_generate_image", AsyncMock(return_value=picture)), \
            patch.object(ai_task, "log_request") as logged, patch.object(ai_task, "record_current") as recorded:
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "redraw", [_attachment(path)], entity_id="ai_task.img")
    rows = [call.kwargs for call in logged.call_args_list]
    # One row for the task, naming its source picture; no separate pictures row.
    assert [(row["method"], row["outcome"]) for row in rows] == [("ai_task/generate_image", "allowed")]
    assert rows[0]["payload"] == {"entity_ids": ["camera.door"]}
    assert recorded.call_args_list[-1].args == ("revised_prompt", {"text": "A red door, flat style."})


def test_the_saved_file_is_found_by_its_bytes_not_its_name(tmp_path):
    import hashlib
    import os
    import time

    digest = hashlib.sha256(_PNG).digest()
    since = time.time() - 5
    (tmp_path / "same_size_other_bytes.png").write_bytes(b"\0" * len(_PNG))
    older = tmp_path / "older_copy.png"
    older.write_bytes(_PNG)
    os.utime(older, (since - 60, since - 60))
    assert ai_task._saved_picture_name(tmp_path, len(_PNG), digest, since) is None
    (tmp_path / "2026-12-03_223238_door.png").write_bytes(_PNG)
    assert ai_task._saved_picture_name(tmp_path, len(_PNG), digest, since) == "2026-12-03_223238_door.png"
    assert ai_task._saved_picture_name(tmp_path / "missing", len(_PNG), digest, since) is None


@pytest.mark.asyncio
async def test_the_log_links_the_file_home_assistant_saves(hass, tmp_path):
    from homeassistant.components.ai_task.const import DOMAIN as AI_TASK, IMAGE_DIR

    hass.config.media_dirs = {"local": str(tmp_path)}
    hass.config.components.add("ai_task")
    folder = tmp_path / AI_TASK / IMAGE_DIR
    record = AsyncMock()

    async def save_later():
        folder.mkdir(parents=True)
        (folder / "2026-12-03_223238_door.png").write_bytes(_PNG)

    with patch.object(ai_task, "_SAVED_PICTURE_POLL_SECONDS", 0):
        await save_later()
        await ai_task._link_saved_picture(hass, record, _PNG, 0)
    record.assert_awaited_once_with("picture_saved", {"media_content_id": "media-source://ai_task/image/2026-12-03_223238_door.png"})


@pytest.mark.asyncio
async def test_no_saved_file_records_nothing(hass, tmp_path):
    hass.config.media_dirs = {"local": str(tmp_path)}
    hass.config.components.add("ai_task")
    record = AsyncMock()
    with patch.object(ai_task, "_SAVED_PICTURE_POLL_SECONDS", 0):
        await ai_task._link_saved_picture(hass, record, _PNG, 0)
    record.assert_not_awaited()


def _log():
    from custom_components.phoenix_mcp.conversation_log import ConversationLog

    log = ConversationLog()
    log.configure(GlobalSettings(conversation_log_enabled=True, log_entity_names=True))
    return log


@pytest.mark.parametrize("names", [True, False])
def test_a_conversation_is_found_by_its_audit_request_id_even_with_content_hidden(names):
    from custom_components.phoenix_mcp.conversation_log import ConversationLog

    log = ConversationLog()
    log.configure(GlobalSettings(conversation_log_enabled=True, log_entity_names=names))
    image_task = log.begin("ai_image", prompt="draw", metadata={"request_id": "req-image"})
    chat = log.begin("agentcli", prompt="turn on the lamp")
    log.event(chat, "tool_call", {"name": "call_service", "request_id": "req-tool"}, request_id="req-tool")
    log.begin("voice", prompt="unrelated")
    assert [e["id"] for e in log.query(request_id="req-image")["entries"]] == [image_task[1]]
    assert [e["id"] for e in log.query(request_id="req-tool")["entries"]] == [chat[1]]
    assert log.query(request_id="req-unknown")["entries"] == []
    # A tool call recorded before the ID was kept apart still has it in its payload.
    older = log.begin("agentcli", prompt="older turn")
    log.event(older, "tool_call", {"name": "get_state", "request_id": "req-older"})
    if names:
        assert [e["id"] for e in log.query(request_id="req-older")["entries"]] == [older[1]]
    # The ID is a server-owned link, kept even when Log entity IDs hides the content.
    event = log.entry(chat)["events"][-1]
    assert event["request_id"] == "req-tool" and (event["payload"] is None) is (not names)


@pytest.mark.asyncio
async def test_an_image_task_shares_its_request_id_with_its_audit_row(hass):
    from custom_components.phoenix_mcp import conversation_log

    data = _data(**_IMAGE_FULL)
    log = _log()
    log.async_save = AsyncMock()
    data.conversations = log
    picture = image_generation.GeneratedImage(_PNG, "image/png", 64, 32)
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_key()), \
            _image_reader(_cfg("chatgpt")), patch.object(ai_task, "async_generate_image", AsyncMock(return_value=picture)), \
            patch.object(ai_task, "log_request") as logged, patch.object(conversation_log, "recorder", return_value=log):
        data.store.get_access_key_by_id.return_value = _key()
        await ai_task.async_generate_ai_image(hass, data, "a door", None, entity_id="ai_task.img")
    request_id = logged.call_args.kwargs["request_id"]
    assert len(log.query(request_id=request_id)["entries"]) == 1


@pytest.mark.asyncio
async def test_a_recorder_from_a_finished_turn_still_adds_to_it():
    from custom_components.phoenix_mcp.conversation_log import ConversationLog, _current, record_later

    log = ConversationLog()
    log.configure(GlobalSettings(conversation_log_enabled=True, log_entity_names=True))
    log.async_save = AsyncMock()
    handle = log.begin("ai_image", prompt="draw a door")
    token = _current.set(handle)
    try:
        record = record_later()
    finally:
        _current.reset(token)
    log.finish(handle, response="[picture]")
    await record("picture_saved", {"media_content_id": "media-source://ai_task/image/x.png"})
    events = log.entry(handle)["events"]
    assert events[-1]["kind"] == "picture_saved"
    assert events[-1]["payload"] == {"media_content_id": "media-source://ai_task/image/x.png"}
    assert record_later() is None


# --------------------------------------------------------------------------- #
# The Image Generation entity's lifecycle and Home Assistant default
# --------------------------------------------------------------------------- #

class _Prefs:
    gen_data_entity_id = None
    evaluate_entity_id = None
    gen_image_entity_id = None

    def async_set_preferences(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


@pytest.mark.asyncio
async def test_the_image_entity_follows_its_settings_and_clears_only_its_own_default(
        hass, access_key_store, phoenix_ai_task_platform):
    from homeassistant.helpers import entity_registry as er

    platform, entry = phoenix_ai_task_platform
    hass.config.components.add("ai_task")  # the platform fixture stands in for a loaded ai_task
    data = SimpleNamespace(store=access_key_store, ready=True, shutting_down=False, async_sync_ai_task=None,
                           ai_task_entity=None, ai_evaluate_entity=None, ai_image_entity=None)
    hass.data[DOMAIN] = data
    await access_key_store.async_patch_settings(**_IMAGE_FULL)
    accounts = MagicMock(async_add_listener=MagicMock(return_value=lambda: None))
    with patch.object(ai_task, "_get_secret_store", AsyncMock(return_value=accounts)):
        await ai_task.async_setup_entry(hass, entry, platform._async_schedule_add_entities_for_entry)
    await hass.async_block_till_done()
    entity_id = data.ai_image_entity.entity_id
    assert entity_id == "ai_task.phoenix_mcp_image_generation"
    assert data.ai_task_entity is None
    # A provider account change publishes the entity's features again.
    accounts.async_add_listener.assert_called_once_with(data.async_sync_ai_task)

    prefs = _Prefs()
    prefs.gen_data_entity_id = "ai_task.other"
    with patch.object(ai_task, "_ai_task_preferences", return_value=prefs):
        status = ai_task.set_ai_image_preferred(hass, entry)
        assert status["is_preferred"] is True and prefs.gen_image_entity_id == entity_id
        await access_key_store.async_patch_settings(ai_image_access_key_id=None)
        data.async_sync_ai_task()
    await hass.async_block_till_done()
    assert data.ai_image_entity is None
    assert prefs.gen_image_entity_id is None and prefs.gen_data_entity_id == "ai_task.other"
    assert er.async_get(hass).async_get(entity_id) is None


def test_setting_the_image_default_needs_a_loaded_entity(hass):
    with pytest.raises(ai_task.AiTaskSetupError) as raised:
        ai_task.set_ai_image_preferred(hass, SimpleNamespace(entry_id="nope"))
    assert raised.value.args[0].key == "aiImageNotConfigured"


# --------------------------------------------------------------------------- #
# Meta, OpenCode Console, MiniMax and Qwen, and the endpoints with no image API
# --------------------------------------------------------------------------- #

def _acct(kind, base_url, model="img-1", endpoint_id=None):
    return ProviderConfig(kind=kind, model=model, base_url=base_url, api_key="sk-secret-0123456789",
                          endpoint_id=endpoint_id)


@pytest.mark.asyncio
async def test_meta_uses_the_openai_shaped_images_api():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}), (200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("meta", "https://api.meta.ai/v1", "muse-image-1.0")
    await async_generate_image(session, cfg, "a lake", [])
    await async_generate_image(session, cfg, "make it dusk", [_SOURCE])
    assert session.calls[0]["url"] == "https://api.meta.ai/v1/images/generations"
    assert session.calls[0]["body"] == {"model": "muse-image-1.0", "prompt": "a lake", "n": 1}
    assert session.calls[1]["url"] == "https://api.meta.ai/v1/images/edits"
    assert session.calls[1]["body"]["images"] == [{"image_url": f"data:image/jpeg;base64,{_SOURCE['data']}"}]


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "url"), [
    ("gpt-image-2.5-sunburst", "https://opencode.ai/inference/openai/v1/images/generations"),
    ("grok-imagine-image-2.0", "https://opencode.ai/inference/xai/v1/images/generations"),
])
async def test_opencode_console_routes_each_vendors_image_model(model, url):
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("opencode", "https://opencode.ai/inference/openai/v1", model, "console")
    await async_generate_image(session, cfg, "a fox", [])
    assert session.calls[0]["url"] == url
    assert ("response_format" in session.calls[0]["body"]) is model.startswith("grok")


@pytest.mark.asyncio
async def test_opencode_console_draws_google_and_openrouter_models_on_their_routes_with_bearer():
    google = _Session((200, {"candidates": [{"content": {"parts": [
        {"inlineData": {"mimeType": "image/png", "data": "ZHJhZnQ="}, "thought": True},
        {"inlineData": {"mimeType": "image/png", "data": _PNG_B64}}]}}]}))
    cfg = _acct("opencode", "https://opencode.ai/inference/openai/v1", "gemini-nano-banana-3", "console")
    picture = await async_generate_image(google, cfg, "a fox", [])
    assert google.calls[0]["url"] == ("https://opencode.ai/inference/google/v1beta/models/"
                                      "gemini-nano-banana-3:generateContent")
    assert google.calls[0]["headers"]["Authorization"].startswith("Bearer ")
    # The thought part is a draft; the picture after it is the answer.
    assert picture.data == base64.b64decode(_PNG_B64)
    seedream = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("opencode", "https://opencode.ai/inference/openai/v1", "seedream-5.5", "console")
    await async_generate_image(seedream, cfg, "a fox", [_SOURCE])
    assert seedream.calls[0]["url"] == "https://opencode.ai/inference/openrouter/api/v1/images"
    assert seedream.calls[0]["body"]["response_format"] == "b64_json" and seedream.calls[0]["body"]["input_references"]
    muse = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("opencode", "https://opencode.ai/inference/openai/v1", "muse-image-2.0", "console")
    await async_generate_image(muse, cfg, "a fox", [])
    assert muse.calls[0]["url"] == "https://opencode.ai/inference/openai/v1/images/generations"


@pytest.mark.asyncio
async def test_opencode_refuses_the_zen_route_and_models_it_cannot_route():
    session = _Session()
    zen = _acct("opencode", "https://opencode.ai/zen/v1", "gpt-image-2.5-sunburst", "zen")
    with pytest.raises(ImageGenerationError, match="can't make pictures"):
        await async_generate_image(session, zen, "x", [])
    legacy = _acct("opencode", "https://opencode.ai/inference/openai/v1", "gpt-image-2.5-sunburst", None)
    with pytest.raises(ImageGenerationError, match="can't make pictures"):
        await async_generate_image(session, legacy, "x", [])
    unknown = _acct("opencode", "https://opencode.ai/inference/openai/v1", "flux-3-image", "console")
    with pytest.raises(ImageGenerationError, match="OpenCode model"):
        await async_generate_image(session, unknown, "x", [])
    assert session.calls == []


@pytest.mark.asyncio
async def test_minimax_asks_for_base64_on_its_v1_host_with_a_small_area():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("minimax", "https://api.minimax.io/anthropic", "MiniMax-H3-Image", "global")
    await async_generate_image(session, cfg, "a bridge", [])
    assert session.calls[0]["url"] == "https://api.minimax.io/v1/images/generations"
    assert "images" not in session.calls[0]["body"]
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    await async_generate_image(session, cfg, "a bridge", [_SOURCE])
    call = session.calls[0]
    # Its generation path ignores source pictures; only the edit path uses them.
    assert call["url"] == "https://api.minimax.io/v1/images/edits"
    assert call["body"]["response_format"] == "b64_json" and call["body"]["area"] == "1K"
    assert call["body"]["images"] == [{"image_url": f"data:image/jpeg;base64,{_SOURCE['data']}"}]


@pytest.mark.asyncio
async def test_a_refusal_inside_a_200_reply_is_named():
    reply = {"data": [{"error": {"code": 1027, "message": "Sensitive content. key sk-secret-0123456789"}}]}
    cfg = _acct("minimax", "https://api.minimax.io/anthropic", "MiniMax-H3-Image")
    with pytest.raises(ImageGenerationError, match="refused the picture: Sensitive content") as raised:
        await async_generate_image(_Session((200, reply)), cfg, "x", [])
    assert "sk-secret-0123456789" not in str(raised.value)


@pytest.mark.asyncio
async def test_qwen_names_source_pictures_in_image_on_the_generation_path():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    cfg = _acct("qwen", "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "qwen-image-3.0")
    await async_generate_image(session, cfg, "a map", [_SOURCE, _SOURCE])
    call = session.calls[0]
    assert call["url"].endswith("/compatible-mode/v1/images/generations")
    assert call["body"]["response_format"] == "b64_json"
    assert call["body"]["image"] == [f"data:image/jpeg;base64,{_SOURCE['data']}"] * 2


@pytest.mark.parametrize(("kind", "endpoint", "usable"), [
    ("grok", None, True), ("grok", "global", True), ("grok", "us", False),
    ("chatgpt", None, True), ("chatgpt", "eu", True), ("chatgpt", "au", False), ("chatgpt", "gb", False),
    ("opencode", "console", True), ("opencode", "zen", False), ("opencode", None, False),
    ("minimax", None, True), ("minimax", "china", False),
    ("meta", None, True), ("qwen", "anything", True), ("claude", None, False),
])
def test_an_endpoint_without_an_image_api_is_not_offered(kind, endpoint, usable):
    from custom_components.phoenix_mcp.llm.image_generation import image_generation_supported
    assert image_generation_supported(kind, endpoint) is usable


@pytest.mark.asyncio
async def test_image_models_of_the_added_kinds():
    meta = _Session((200, {"data": [{"id": "muse-spark-1.3"}, {"id": "muse-image-1.0"},
                                    {"id": "muse-image-1.0-contributor"}]}))
    assert await async_list_image_models(meta, _acct("meta", "https://api.meta.ai/v1")) == ["muse-image-1.0"]

    console = _Session((200, {"data": [{"id": "glm-5.3", "type": "chat"}, {"id": "gpt-image-2.5-sunburst", "type": "image"},
                                       {"id": "gemini-nano-banana-2.1", "type": "image"},
                                       {"id": "grok-imagine-image-2.0", "type": "image"}]}))
    cfg = _acct("opencode", "https://opencode.ai/inference/openai/v1", "m", "console")
    assert await async_list_image_models(console, cfg) == [
        "gemini-nano-banana-2.1", "gpt-image-2.5-sunburst", "grok-imagine-image-2.0"]
    assert console.calls[0]["url"] == "https://opencode.ai/inference/v1/models"
    assert await async_list_image_models(_Session(), _acct("opencode", "https://opencode.ai/zen/v1", "m", "zen")) == []

    assert await async_list_image_models(_Session(), _acct("minimax", "https://api.minimax.io/anthropic")) == [
        "MiniMax-H3-Image", "MiniMax-H3-Image-Highspeed"]

    base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    listed = _Session((200, {"data": [{"id": "qwen3.8-max"}, {"id": "qwen-image-3.0-pro"}, {"id": "qwen-image-2.1"}]}))
    assert await async_list_image_models(listed, _acct("qwen", base)) == ["qwen-image-3.0-pro"]
    unlisted = _Session((200, {"data": [{"id": "qwen3.8-max"}]}))
    assert await async_list_image_models(unlisted, _acct("qwen", base)) == [
        "qwen-image-2.1-pro", "qwen-image-2.1-turbo", "qwen-image-3.0", "qwen-image-3.0-pro"]


@pytest.mark.asyncio
async def test_qwen_lists_and_draws_with_its_base64_models_2_1_included():
    base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    listed = _Session((200, {"data": [{"id": m} for m in (
        "qwen-image-2.1", "qwen-image-2.1-pro", "qwen-image-2.1-turbo", "qwen-image-3.0", "qwen-image-2.0-plus")]}))
    assert await async_list_image_models(listed, _acct("qwen", base)) == [
        "qwen-image-2.1-pro", "qwen-image-2.1-turbo", "qwen-image-3.0"]
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    # The 2.1 models take up to ten source pictures, so four reach the provider.
    await async_generate_image(session, _acct("qwen", base, "qwen-image-2.1-turbo"), "a map", [_SOURCE] * 4)
    assert session.calls[0]["body"]["response_format"] == "b64_json"
    assert len(session.calls[0]["body"]["image"]) == 4


@pytest.mark.asyncio
@pytest.mark.parametrize("model", ["qwen-image-3.0", "qwen-image-3.0-pro"])
async def test_qwen_3_refuses_a_fourth_source_picture_before_any_request(model):
    base = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    session = _Session()
    with pytest.raises(ImageGenerationError, match="at most 3 source pictures"):
        await async_generate_image(session, _acct("qwen", base, model), "a map", [_SOURCE] * 4)
    assert session.calls == []
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    await async_generate_image(session, _acct("qwen", base, model), "a map", [_SOURCE] * 3)
    assert len(session.calls[0]["body"]["image"]) == 3


_OPENROUTER = "https://openrouter.ai/api/v1"


def _openrouter_row(model, refs=None, inputs=("text", "image")):
    params = {"n": {"type": "range", "min": 1, "max": 4}}
    if refs is not None:
        params["input_references"] = {"type": "range", "min": refs[0], "max": refs[1]}
    return {"id": model, "architecture": {"input_modalities": list(inputs), "output_modalities": ["image"]},
            "supported_parameters": params}


@pytest.mark.asyncio
async def test_openrouter_lists_no_model_that_needs_a_source_picture():
    rows = [_openrouter_row("recraft/remove-background", (1, 1), ("image",)),
            _openrouter_row("krea/k3-edit", (1, 8)),
            _openrouter_row("recraft/recraft-v2", None, ("text",)),
            _openrouter_row("qwen/qwen-image-3", (0, 3)),
            {"id": "vendor/unstated"}]
    session = _Session((200, {"data": rows}))
    assert await async_list_image_models(session, _cfg("openrouter", _OPENROUTER)) == [
        "qwen/qwen-image-3", "recraft/recraft-v2", "vendor/unstated"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("row", "sources", "message"), [
    (_openrouter_row("img-1", (0, 1)), 2, "at most 1 source picture."),
    (_openrouter_row("img-1", (0, 3)), 4, "at most 3 source pictures."),
    (_openrouter_row("img-1", None, ("text",)), 1, "This model can't take source pictures."),
])
async def test_openrouter_refuses_more_source_pictures_than_its_list_states(row, sources, message):
    session = _Session((200, {"data": [_openrouter_row("other", (0, 0)), row]}))
    with pytest.raises(ImageGenerationError, match=message):
        await async_generate_image(session, _cfg("openrouter", _OPENROUTER), "a cat", [_SOURCE] * sources)
    # Only the list was read; no billed request went out.
    assert [call["method"] for call in session.calls] == ["GET"]


@pytest.mark.asyncio
@pytest.mark.parametrize("listing", [
    (200, {"data": [_openrouter_row("img-1", (0, 4))]}),
    (200, {"data": [_openrouter_row("img-1")]}),
    (200, {"data": [_openrouter_row("another-model", (0, 0))]}),
    (500, {}),
])
async def test_openrouter_sends_source_pictures_its_list_allows_or_does_not_limit(listing):
    session = _Session(listing, (200, {"data": [{"b64_json": _PNG_B64}]}))
    await async_generate_image(session, _cfg("openrouter", _OPENROUTER), "a cat", [_SOURCE] * 4)
    assert len(session.calls[1]["body"]["input_references"]) == 4


@pytest.mark.asyncio
async def test_openrouter_reads_no_list_for_a_picture_from_words_alone():
    session = _Session((200, {"data": [{"b64_json": _PNG_B64}]}))
    await async_generate_image(session, _cfg("openrouter", _OPENROUTER), "a cat", [])
    assert [call["method"] for call in session.calls] == ["POST"]


@pytest.mark.asyncio
async def test_an_eu_openai_account_lists_no_us_only_image_model():
    rows = {"data": [{"id": m} for m in (
        "gpt-image-2.6-sunburst", "gpt-image-2.6-flare", "gpt-image-2.5-sunburst", "gpt-image-2", "gpt-6.1-terra")]}
    eu = _acct("chatgpt", "https://eu.api.openai.com/v1", "m", "eu")
    assert await async_list_image_models(_Session((200, rows)), eu) == [
        "gpt-6.1-terra", "gpt-image-2", "gpt-image-2.5-sunburst"]
    for endpoint in (None, "global", "us"):
        listed = await async_list_image_models(_Session((200, rows)), _acct("chatgpt", "https://x/v1", "m", endpoint))
        assert "gpt-image-2.6-sunburst" in listed and "gpt-image-2.6-flare" in listed


@pytest.mark.asyncio
async def test_image_lists_leave_out_retired_rows_and_rank_announced_shutdowns_last():
    rows = {"data": [{"id": "gpt-image-2", "shutdown_date": "2099-02-10"},
                     {"id": "gpt-image-1", "shutdown_date": "2020-01-01"},
                     {"id": "gpt-image-2.5-sunburst", "shutdown_date": None},
                     {"id": "gpt-image-2.6-flare"}]}
    assert await async_list_image_models(_Session((200, rows)), _cfg("chatgpt")) == [
        "gpt-image-2.5-sunburst", "gpt-image-2.6-flare", "gpt-image-2"]
    grok = {"models": [{"id": "grok-imagine-image", "expiration_date": "2020-01-01"}, {"id": "grok-imagine-image-2.0"}]}
    assert await async_list_image_models(_Session((200, grok)), _cfg("grok")) == ["grok-imagine-image-2.0"]


@pytest.mark.asyncio
async def test_openrouter_drops_a_gemini_preview_its_model_list_says_expires():
    """The image list carries no dates; the general model list's expiration_date is the evidence."""
    images = {"data": [_openrouter_row(m, (0, 14)) for m in (
        "google/gemini-3-pro-image-preview", "google/gemini-3.1-flash-image-preview",
        "google/gemini-4-flash-image-preview", "google/gemini-2.5-flash-image", "google/gemini-3-pro-image")]}
    general = {"data": [{"id": "google/gemini-3-pro-image-preview", "expiration_date": "2099-12-28"},
                        {"id": "google/gemini-3.1-flash-image-preview", "expiration_date": "2020-01-01"},
                        {"id": "google/gemini-4-flash-image-preview", "expiration_date": None},
                        {"id": "google/gemini-2.5-flash-image", "expiration_date": "2099-03-15"}]}
    session = _Session((200, images), (200, general))
    assert await async_list_image_models(session, _cfg("openrouter", _OPENROUTER)) == [
        "google/gemini-2.5-flash-image", "google/gemini-3-pro-image", "google/gemini-4-flash-image-preview"]
    assert session.calls[1]["url"] == f"{_OPENROUTER}/models"
    # Without the general list there is no evidence, so the previews stay.
    session = _Session((200, images), (500, {}))
    assert len(await async_list_image_models(session, _cfg("openrouter", _OPENROUTER))) == 5


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "said"), [
    ({"promptFeedback": {"blockReason": "SAFETY"}}, "the prompt was blocked (SAFETY)"),
    ({"candidates": [{"finishReason": "IMAGE_SAFETY"}]}, "finish reason IMAGE_SAFETY"),
    ({"candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": "I can't create that."}]}}]},
     "the model said \"I can't create that.\""),
])
async def test_a_gemini_refusal_says_why(reply, said):
    cfg = _acct("gemini", "https://generativelanguage.googleapis.com/v1beta/openai")
    with pytest.raises(ImageGenerationError, match="returned no picture") as raised:
        await async_generate_image(_Session((200, reply)), cfg, "x", [])
    assert said in str(raised.value)


@pytest.mark.asyncio
async def test_an_empty_gemini_reply_still_says_no_picture():
    cfg = _acct("gemini", "https://generativelanguage.googleapis.com/v1beta/openai")
    with pytest.raises(ImageGenerationError) as raised:
        await async_generate_image(_Session((200, {})), cfg, "x", [])
    assert str(raised.value) == "The provider returned no picture."


@pytest.mark.asyncio
@pytest.mark.parametrize(("reply", "said"), [
    ({"output": [{"type": "image_generation_call", "status": "failed",
                  "error": {"code": "moderation_blocked", "message": "Request blocked."}}]},
     "moderation_blocked Request blocked."),
    ({"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}, "output": []},
     "stopped: max_output_tokens"),
    ({"error": {"message": "The server had an error."}, "output": []}, "The server had an error."),
])
async def test_an_openai_image_tool_failure_gives_openais_reason(reply, said):
    cfg = ProviderConfig(kind="chatgpt", model="gpt-6.1-terra", base_url="https://x", api_key="k")
    with pytest.raises(ImageGenerationError, match="made no picture") as raised:
        await async_generate_image(_Session((200, reply)), cfg, "x", [])
    assert said in str(raised.value)


def test_a_providers_words_never_repeat_the_accounts_key():
    """A key whose shape no general rule knows; a short stand-in is no secret and leaves the words whole."""
    from types import SimpleNamespace
    from custom_components.phoenix_mcp.llm.image_generation import _said

    assert "plainlookingvalue" not in _said(SimpleNamespace(api_key="plainlookingvalue"), "Bad key plainlookingvalue here")
    assert _said(SimpleNamespace(api_key="k"), "Request blocked.") == "Request blocked."
    assert _said(SimpleNamespace(api_key=None), "Request blocked.") == "Request blocked."
