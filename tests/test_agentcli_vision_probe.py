"""Tests for the image check that Check options runs on models of unknown vision.

Covers how a reply is scored, what each adapter sends and reads back, and when
the probe endpoint runs the check and records its answer.
"""

from __future__ import annotations

import base64
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.runtime_fixtures import patch_readers

from custom_components.phoenix_mcp import agent_chat_views
from custom_components.phoenix_mcp.llm import probes as llm_probes
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.picture_header import image_kind_and_size
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROBE_IMAGE_MAX_TOKENS

STRIPES = ["blue", "white", "red"]


class _Content:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def iter_chunked(self, _n: int):
        yield self._data


class _Resp:
    def __init__(self, status: int, payload: object = None, text: str = "") -> None:
        self.status = status
        self._text = text
        self.content = _Content(text.encode() or json.dumps(payload).encode())

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _Session:
    def __init__(self, resp: _Resp) -> None:
        self.resp = resp
        self.sent: list[tuple[str, dict]] = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        self.sent.append((url, json))
        return self.resp


class _Provider:
    def __init__(self, status, text: str = "") -> None:
        self.answer = (status, text)
        self.asked: list[tuple[str, str]] = []

    async def probe_image(self, session, image, question):
        self.asked.append((image, question))
        return self.answer


async def _vision(status, text: str = ""):
    provider = _Provider(status, text)
    cfg = ProviderConfig(kind="deepseek", model="m", base_url="https://x", api_key="k")
    with patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch.object(llm_probes, "_probe_stripes", return_value=list(STRIPES)):
        return await llm_probes.async_probe_vision(MagicMock(), cfg), provider


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
@pytest.mark.parametrize("text", [
    "blue, white, red",
    "Blue, White, Red.",
    "<think>Not green. Left looks blue, then white, then red.</think>blue, white, red",
    "The stripes are blue, white and red.",
])
async def test_naming_the_stripes_in_order_establishes_vision(text):
    vision, provider = await _vision(200, text)
    assert vision is True
    image, question = provider.asked[0]
    assert image_kind_and_size(base64.b64decode(image)) == ("image/png", 240, 80)
    assert "three vertical stripes" in question


@pytest.mark.asyncio
@pytest.mark.parametrize("status, text", [
    (200, "I can't view the image; it came through as unsupported."),
    (200, "red, white, blue"),
    (200, "blue, white"),
    (400, "Failed to deserialize the JSON body: messages[0]: unknown variant `image_url`, expected `text`"),
    (400, "Image input is not supported for this model."),
])
async def test_a_wrong_or_refused_answer_marks_the_model_text_only(status, text):
    assert (await _vision(status, text))[0] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("status, text", [
    (200, ""),
    (200, "<think>The left stripe is blue, then white, then</think>"),
    (400, "max_tokens is too large for this model"),
    (429, "slow down"),
    (503, "overloaded"),
    (None, ""),
])
async def test_no_usable_answer_establishes_nothing(status, text):
    assert (await _vision(status, text))[0] is None


def test_the_stripes_are_three_different_listed_colours():
    for _ in range(20):
        stripes = llm_probes._probe_stripes()
        assert len(set(stripes)) == 3 and set(stripes) <= set(llm_probes._PROBE_COLOURS)


# --------------------------------------------------------------------------- #
# Adapters
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_claude_sends_the_image_and_reads_the_text_blocks():
    session = _Session(_Resp(200, {"content": [
        {"type": "thinking", "thinking": "red?"}, {"type": "text", "text": "blue, white, red"}]}))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k"))

    status, text = await provider.probe_image(session, "QUJD", "question?")

    assert (status, text) == (200, "blue, white, red")
    url, body = session.sent[0]
    assert url == "https://x/v1/messages"
    assert body["max_tokens"] == AGENT_CHAT_PROBE_IMAGE_MAX_TOKENS
    assert body["messages"] == [{"role": "user", "content": [
        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "QUJD"}},
        {"type": "text", "text": "question?"}]}]


@pytest.mark.asyncio
@pytest.mark.parametrize("content", ["blue, white, red", [{"type": "text", "text": "blue, white, red"}]])
async def test_openai_compatible_reads_string_or_part_content(content):
    session = _Session(_Resp(200, {"choices": [{"message": {"role": "assistant", "content": content}}]}))
    provider = OpenAICompatProvider(ProviderConfig(kind="chatgpt", model="m", base_url="https://x", api_key="k"))

    assert await provider.probe_image(session, "QUJD", "question?") == (200, "blue, white, red")
    _url, body = session.sent[0]
    assert body["stream"] is False
    assert body["max_completion_tokens"] == AGENT_CHAT_PROBE_IMAGE_MAX_TOKENS
    assert body["messages"][0]["content"][0] == {
        "type": "image_url", "image_url": {"url": "data:image/png;base64,QUJD"}}


@pytest.mark.asyncio
@pytest.mark.parametrize("kind, thinking", [("deepseek", {"type": "disabled"}), ("chatgpt", None)])
async def test_deepseek_answers_without_thinking(kind, thinking):
    session = _Session(_Resp(200, {"choices": [{"message": {"content": "blue, white, red"}}]}))
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="https://x", api_key="k"))

    await provider.probe_image(session, "QUJD", "q")

    assert session.sent[0][1].get("thinking") == thinking


@pytest.mark.asyncio
async def test_a_refused_image_reports_the_providers_message():
    error = json.dumps({"error": {"message": "unknown variant `image_url`, expected `text`"}})
    session = _Session(_Resp(400, text=error))
    provider = OpenAICompatProvider(ProviderConfig(kind="deepseek", model="m", base_url="https://x", api_key="k"))

    assert await provider.probe_image(session, "QUJD", "q") == (400, "unknown variant `image_url`, expected `text`")


# --------------------------------------------------------------------------- #
# The probe endpoint
# --------------------------------------------------------------------------- #

def _request():
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    user = MagicMock(is_admin=True, id="admin")
    request = MagicMock()
    request.__getitem__ = MagicMock(side_effect=lambda k: user if k == KEY_HASS_USER else None)
    request.get = MagicMock(side_effect=lambda k, default=None: (
        user if k == KEY_HASS_USER else True if k == KEY_AUTHENTICATED else default))
    return request


async def _probe_endpoint(hass, *, vision, answered=True, found=None, body=None):
    store = MagicMock()
    store.resolve.side_effect = lambda _id, model=None: ProviderConfig(
        kind="deepseek", model=model or "m", base_url="https://x", api_key="k", vision=vision)
    store.get.return_value = {"model": "m", "capabilities": {"m": {"tools": True}},
                              "catalog": {"models": ["m", "listed"]}}
    store.set_capabilities = AsyncMock(return_value=True)
    view = agent_chat_views.PhoenixAgentCliProbeCapsView()
    view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch.object(agent_chat_views, "async_get_clientsession", return_value=MagicMock()), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_probe_capabilities", AsyncMock(return_value=({}, 3, answered))), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_probe_vision", AsyncMock(return_value=found)) as check, \
         patch.object(agent_chat_views, "_read_body", AsyncMock(return_value=body or {})):
        response = await view.post(_request(), instance_id="i1")
    return json.loads(response.text), store, check


@pytest.mark.asyncio
@pytest.mark.parametrize("found", [True, False])
async def test_an_unknown_model_is_checked_and_the_answer_stored(hass, found):
    body, store, check = await _probe_endpoint(hass, vision=None, found=found)

    check.assert_awaited_once()
    assert body["vision_checked"] is True and body["probed"]["vision"] is found and body["calls"] == 4
    stored = store.set_capabilities.call_args.args[1]
    assert stored["m"] == {"tools": True, "vision": found}


@pytest.mark.asyncio
async def test_an_inconclusive_check_stores_nothing_about_vision(hass):
    body, store, _check = await _probe_endpoint(hass, vision=None, found=None)

    assert body["vision_checked"] is True and "vision" not in body["probed"]
    assert "vision" not in store.set_capabilities.call_args.args[1]["m"]


@pytest.mark.asyncio
@pytest.mark.parametrize("vision, answered", [(True, True), (False, True), (None, False)])
async def test_known_support_or_an_unanswering_provider_is_not_checked(hass, vision, answered):
    body, _store, check = await _probe_endpoint(hass, vision=vision, answered=answered)

    check.assert_not_awaited()
    assert body["vision_checked"] is False and body["calls"] == 3


@pytest.mark.asyncio
async def test_a_named_listed_model_is_checked_and_stored_under_its_own_name(hass):
    # Agent Chat names the model its dropdown picked; the account's own model is untouched.
    body, store, _check = await _probe_endpoint(hass, vision=True, body={"model": "listed"})

    assert body["model"] == "listed"
    store.resolve.assert_called_once_with("i1", "listed")
    stored = store.set_capabilities.call_args.args[1]
    assert set(stored) == {"m", "listed"} and stored["m"] == {"tools": True}


@pytest.mark.asyncio
@pytest.mark.parametrize(("body", "key"), [
    ({"model": "unlisted"}, "providerModelNotListed"), ({"model": 3}, "providerModelNotListed"),
    ({"model": "listed", "extra": 1}, "unknownFields"), ({"modle": "listed"}, "unknownFields"),
])
async def test_only_a_model_the_account_listed_is_checked(hass, body, key):
    # The check spends the account's credit, so neither any model id nor a misspelled field starts one.
    response, store, _check = await _probe_endpoint(hass, vision=True, body=body)

    assert response["message_key"] == f"adminError.{key}"
    store.resolve.assert_not_called()
    store.set_capabilities.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "model", "effort"), [
    ("gemini", "gemini-4-neon", "low"), ("meta", "muse-wonder-1.0", "minimal"), ("chatgpt", "m", None)])
async def test_long_thinking_models_get_a_low_effort_in_the_image_check(kind, model, effort):
    """Gemini 4 and Muse Wonder think at length by default and could spend the whole allowance."""
    session = _Session(_Resp(200, {"choices": [{"message": {"role": "assistant", "content": "blue, white, red"}}]}))
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model=model, base_url="https://x", api_key="k"))
    assert await provider.probe_image(session, "QUJD", "question?") == (200, "blue, white, red")
    assert session.sent[0][1].get("reasoning_effort") == effort


class _ResponsesSession:
    """Answers one POST with a Responses API reply and records the request."""

    def __init__(self, status: int, body: dict) -> None:
        self.status, self.body, self.calls = status, body, []

    def post(self, url, *, headers, json, timeout, allow_redirects):
        from contextlib import asynccontextmanager
        from types import SimpleNamespace

        self.calls.append({"url": url, "json": json})
        raw = __import__("json").dumps(self.body).encode()

        async def chunks(_size):
            yield raw

        @asynccontextmanager
        async def response():
            yield SimpleNamespace(status=self.status, content=SimpleNamespace(iter_chunked=chunks))
        return response()


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "reasoning"), [("gpt-6.1-terra", True), ("gpt-4.1", False)])
async def test_openai_checks_images_through_the_responses_api(model, reasoning):
    from custom_components.phoenix_mcp.llm.provider_responses import OpenAIResponsesProvider

    reply = {"output": [{"type": "reasoning", "summary": []},
                        {"type": "message", "content": [{"type": "output_text", "text": "red, green, blue"}]}]}
    session = _ResponsesSession(200, reply)
    provider = OpenAIResponsesProvider(ProviderConfig(kind="chatgpt", model=model, base_url="https://api.openai.com/v1",
                                                      api_key="k"))
    status, text = await provider.probe_image(session, "QUJD", "Which colours?")
    assert (status, text) == (200, "red, green, blue")
    call = session.calls[0]
    assert call["url"] == "https://api.openai.com/v1/responses"
    assert call["json"]["input"] == [{"role": "user", "content": [
        {"type": "input_image", "image_url": "data:image/png;base64,QUJD", "detail": "auto"},
        {"type": "input_text", "text": "Which colours?"}]}]
    assert ("reasoning" in call["json"]) is reasoning


@pytest.mark.asyncio
async def test_a_refused_responses_image_check_returns_the_status():
    from custom_components.phoenix_mcp.llm.provider_responses import OpenAIResponsesProvider

    session = _ResponsesSession(400, {"error": {"message": "Image input is not supported for this model."}})
    provider = OpenAIResponsesProvider(ProviderConfig(kind="chatgpt", model="m", base_url="https://x", api_key="k"))
    status, text = await provider.probe_image(session, "QUJD", "Which colours?")
    assert status == 400 and "not supported" in text
