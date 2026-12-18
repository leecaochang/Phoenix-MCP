"""Tests for the agentCLI in-panel LLM chat (provider parsers + agent loop)."""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timedelta, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.phoenix_mcp.agent_recovery import AgentRecovery
from custom_components.phoenix_mcp import agent_chat, agent_turn, agent_chat_views, const, provider_constants, tool_catalog
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm import factory as llm_factory
from custom_components.phoenix_mcp.llm import probes as llm_probes
from custom_components.phoenix_mcp.llm import provider_claude as llm_provider_claude
from custom_components.phoenix_mcp.llm import provider_openai as llm_provider_openai
from custom_components.phoenix_mcp.llm import provider_responses as llm_provider_responses
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_MINIMAX_MODELS
from custom_components.phoenix_mcp.routing.tool_routing import ToolReview
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.base import _norm_stop
from custom_components.phoenix_mcp.agent_turn import _parse_pending
from custom_components.phoenix_mcp.agent_chat import async_run_agent_turn
from custom_components.phoenix_mcp.approvals import (
    STATUS_APPROVED,
    STATUS_FAILED,
    STATUS_PENDING,
    STATUS_REJECTED,
)
from custom_components.phoenix_mcp.provider_constants import (
    AGENT_CHAT_DEEPSEEK_MAX_TOKENS, AGENT_CHAT_PROVIDERS,
)
from custom_components.phoenix_mcp.const import (
    CONVERSATION_STYLES, ENGLISH_ONLY_CONVERSATION_STYLES, RULE_APPROVED_EXECUTOR,
)
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from tests.runtime_fixtures import patch_readers


# --------------------------------------------------------------------------- #
# Fakes for the raw-HTTP layer
# --------------------------------------------------------------------------- #

class _FakeContent:
    def __init__(self, data: bytes, chunk: int = 8) -> None:
        self._data = data
        self._chunk = chunk

    async def iter_chunked(self, _n: int):
        for i in range(0, len(self._data), self._chunk):
            yield self._data[i:i + self._chunk]


class _FakeResp:
    def __init__(
        self, status: int = 200, body: bytes = b"", json_data=None,
        text_data: str = "", headers: dict | None = None,
    ) -> None:
        self.status = status
        self.content = _FakeContent(body or text_data.encode() or json.dumps(json_data).encode())
        self._text = text_data
        self.headers = headers or {}

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _FakeSession:
    def __init__(self, resp: _FakeResp) -> None:
        self._resp = resp
        self.calls: list[tuple[str, dict]] = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        if url.endswith("/api/show"):
            # A local Ollama's model details: no serving context named, so /api/ps decides.
            return _FakeResp(200, json_data={})
        self.calls.append(("POST", {"url": url, "json": json, "allow_redirects": allow_redirects}))
        return self._resp

    def get(self, url, headers=None, timeout=None, allow_redirects=None, params=None):
        if url.endswith("/api/ps"):
            # A local Ollama's loaded-model list: nothing loaded, so no context check applies.
            return _FakeResp(200, json_data={"models": []})
        self.calls.append(("GET", {"url": url, "allow_redirects": allow_redirects, "params": params}))
        return self._resp


def _sse(*frames: str) -> bytes:
    return ("\n\n".join(frames) + "\n\n").encode()


async def _collect(agen):
    return [ev async for ev in agen]


# --------------------------------------------------------------------------- #
# Provider SSE parsing
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_claude_stream_parses_text_tool_and_done():
    body = _sse(
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hi"}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"tu1","name":"get_state"}}',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\\"entity_id\\":\\"light.x\\"}"}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}',
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"}}',
        'event: message_stop\ndata: {"type":"message_stop"}',
    )
    cfg = ProviderConfig(kind="claude", model="claude-opus-4-8", base_url="https://x", api_key="k")
    provider = ClaudeProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    types = [e["type"] for e in events]
    assert llm_base.EV_TEXT in types
    tool = next(e for e in events if e["type"] == llm_base.EV_TOOL)
    assert tool["name"] == "get_state"
    assert tool["input"] == {"entity_id": "light.x"}
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["stop_reason"] == "tool_use"
    # Assembled assistant message carries text + tool_use blocks in order.
    blocks = done["assistant_msg"]["content"]
    assert blocks[0]["type"] == "text" and blocks[0]["text"] == "Hi"
    assert blocks[1]["type"] == "tool_use" and blocks[1]["id"] == "tu1"


@pytest.mark.asyncio
async def test_claude_stream_non_200_yields_error():
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="bad")
    provider = ClaudeProvider(cfg)
    session = _FakeSession(_FakeResp(401, b"", text_data="unauthorized"))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    assert events == [] or events[0]["type"] == llm_base.EV_ERROR
    err = events[0]
    assert err["type"] == llm_base.EV_ERROR and err["code"] == "auth"


def test_parse_provider_error_extracts_message_and_code():
    body = ('{"error": {"message": "You exceeded your current quota.", '
            '"type": "insufficient_quota", "param": null, "code": "insufficient_quota"}}')
    msg, code = llm_base._parse_provider_error(body)
    assert msg == "You exceeded your current quota."
    assert code == "insufficient_quota"
    # message-only nested error still yields the human sentence.
    msg2, code2 = llm_base._parse_provider_error('{"error": {"message": "bad request"}}')
    assert msg2 == "bad request" and code2 is None
    # non-JSON falls back to the raw (trimmed) text, no code.
    msg3, code3 = llm_base._parse_provider_error("  plain text error  ")
    assert msg3 == "plain text error" and code3 is None


@pytest.mark.asyncio
async def test_openai_quota_error_is_clean_and_not_retryable():
    body = ('{"error": {"message": "You exceeded your current quota, please check '
            'your plan and billing details.", "type": "insufficient_quota", '
            '"code": "insufficient_quota"}}')
    cfg = ProviderConfig(kind="chatgpt", model="gpt-5", base_url="https://api.openai.com/v1", api_key="k")
    provider = llm_provider_openai.OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(429, b"", text_data=body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    err = events[0]
    assert err["type"] == llm_base.EV_ERROR
    assert err["code"] == "quota"
    assert err["retryable"] is False
    # Only the classification/status escapes; providers can echo prompts in prose.
    assert err["message"] == "Provider request failed (HTTP 429)."
    assert "{" not in err["message"]


@pytest.mark.asyncio
async def test_openai_plain_rate_limit_stays_retryable():
    body = '{"error": {"message": "Rate limit reached.", "type": "rate_limit_exceeded"}}'
    cfg = ProviderConfig(kind="chatgpt", model="gpt-5", base_url="https://api.openai.com/v1", api_key="k")
    provider = llm_provider_openai.OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(429, b"", text_data=body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    err = events[0]
    assert err["code"] == "rate_limit"
    assert err["retryable"] is True
    assert err["message"] == "Provider request failed (HTTP 429)."


@pytest.mark.asyncio
async def test_mistral_rate_limit_exposes_only_safe_numeric_quota_headers():
    cfg = ProviderConfig(
        kind="mistral", model="mistral-small-latest",
        base_url="https://api.mistral.ai/v1", api_key="k")
    response = _FakeResp(429, text_data="Rate limit exceeded", headers={
        "X-RateLimit-Limit-Tokens-Minute": "50000",
        "X-RateLimit-Remaining-Tokens-Minute": "0",
        "X-RateLimit-Limit-Tokens-Month": "4000000",
        "X-RateLimit-Remaining-Tokens-Month": "3991234",
        "X-RateLimit-Limit-Req-Second": "1",
        "X-RateLimit-Remaining-Req-Second": "0",
        "Retry-After": "48",
        "X-RateLimit-Tokens-Query-Cost": "not-a-number",
        "Authorization": "must never escape",
    })

    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert events[0]["rate_limit"] == {
        "tokens_minute_limit": 50000,
        "tokens_minute_remaining": 0,
        "tokens_month_limit": 4000000,
        "tokens_month_remaining": 3991234,
        "requests_second_limit": 1,
        "requests_second_remaining": 0,
        "retry_after_seconds": 48,
    }
    assert "Authorization" not in json.dumps(events[0])


@pytest.mark.asyncio
async def test_rate_limit_headers_are_not_forwarded_for_another_provider():
    cfg = ProviderConfig(
        kind="chatgpt", model="gpt-5", base_url="https://api.openai.com/v1", api_key="k")
    response = _FakeResp(429, text_data="Rate limit exceeded", headers={
        "X-RateLimit-Limit-Tokens-Minute": "50000",
        "X-RateLimit-Remaining-Tokens-Minute": "0",
    })

    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert "rate_limit" not in events[0]


@pytest.mark.asyncio
async def test_retry_after_is_the_only_header_forwarded_for_another_provider():
    """aiohttp hands adapters a case-insensitive multidict, so the fixture uses one."""
    from multidict import CIMultiDict, CIMultiDictProxy

    cfg = ProviderConfig(
        kind="groq", model="m", base_url="https://api.groq.com/openai/v1", api_key="k")
    response = _FakeResp(429, text_data="Rate limit exceeded", headers=CIMultiDictProxy(CIMultiDict({
        "Retry-After": "7",
        "X-RateLimit-Limit-Requests-Minute": "30",
        "X-RateLimit-Remaining": "0",
    })))

    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert events[0]["code"] == "rate_limit"
    assert events[0]["rate_limit"] == {"retry_after_seconds": 7}


@pytest.mark.asyncio
async def test_claude_rate_limit_carries_retry_after_seconds():
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")
    body = '{"type": "error", "error": {"type": "rate_limit_error", "message": "Too many tokens."}}'
    response = _FakeResp(429, text_data=body, headers={
        "retry-after": "23",
        "anthropic-ratelimit-input-tokens-remaining": "0",
    })

    events = await _collect(ClaudeProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert events[0]["code"] == "rate_limit" and events[0]["retryable"] is True
    assert events[0]["rate_limit"] == {"retry_after_seconds": 23}


@pytest.mark.parametrize("value", ["Wed, 21 Oct 2026 07:28:00 GMT", "1.5", "-3", "", "١٢"])
@pytest.mark.asyncio
async def test_retry_after_without_delay_seconds_is_dropped(value):
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")
    response = _FakeResp(429, text_data="slow down", headers={"Retry-After": value})

    events = await _collect(ClaudeProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert events[0]["code"] == "rate_limit"
    assert "rate_limit" not in events[0]


@pytest.mark.asyncio
async def test_retry_after_on_an_overloaded_answer_is_kept_for_pacing():
    # RFC 9110 defines Retry-After for 503 too; the retry wrapper waits it out.
    cfg = ProviderConfig(kind="chatgpt", model="gpt-5", base_url="https://api.openai.com/v1", api_key="k")
    response = _FakeResp(503, text_data="overloaded", headers={"Retry-After": "30"})

    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert events[0]["code"] == "upstream" and events[0]["retryable"] is True
    assert events[0]["rate_limit"] == {"retry_after_seconds": 30}


@pytest.mark.asyncio
async def test_retry_after_on_a_server_error_is_not_reported():
    cfg = ProviderConfig(kind="chatgpt", model="gpt-5", base_url="https://api.openai.com/v1", api_key="k")
    response = _FakeResp(500, text_data="boom", headers={"Retry-After": "30"})

    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))

    assert "rate_limit" not in events[0]


@pytest.mark.asyncio
async def test_openai_stream_accumulates_split_tool_args():
    body = _sse(
        'data: {"choices":[{"delta":{"content":"Hello"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{\\"entity_id\\":"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"light.x\\"}"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    tool = next(e for e in events if e["type"] == llm_base.EV_TOOL)
    assert tool["name"] == "get_state" and tool["input"] == {"entity_id": "light.x"}
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["stop_reason"] == "tool_use"


@pytest.mark.asyncio
async def test_claude_stream_reports_usage_from_message_start_and_delta():
    # message_start carries the call's input tokens (fresh + cache write + cache
    # read all count as sent context); the closing message_delta carries the
    # final cumulative output tokens. Both surface as EV_USAGE.
    body = _sse(
        'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":100,"cache_creation_input_tokens":20,"cache_read_input_tokens":300,"output_tokens":2}}}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Hi"}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}',
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":55}}',
        'event: message_stop\ndata: {"type":"message_stop"}',
    )
    cfg = ProviderConfig(kind="claude", model="claude-opus-4-8", base_url="https://x", api_key="k")
    provider = ClaudeProvider(cfg)
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    usage = [e for e in events if e["type"] == llm_base.EV_USAGE]
    # Cache reads and writes stay inside input_tokens and are also reported apart.
    cache = {"cache_read_tokens": 300, "cache_write_tokens": 20}
    assert usage[0] == {"type": llm_base.EV_USAGE, "input_tokens": 420, "output_tokens": 2, **cache}
    assert usage[-1] == {"type": llm_base.EV_USAGE, "input_tokens": 420, "output_tokens": 55, **cache}


@pytest.mark.asyncio
async def test_openai_usage_chunk_with_empty_choices_reports_usage():
    # OpenAI's final usage chunk (stream_options include_usage) carries
    # choices: [] and must not be skipped by the empty-choices guard.
    body = _sse(
        'data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":"stop"}]}',
        'data: {"choices":[],"usage":{"prompt_tokens":812,"completion_tokens":90,"total_tokens":902}}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    usage = next(e for e in events if e["type"] == llm_base.EV_USAGE)
    assert usage["input_tokens"] == 812 and usage["output_tokens"] == 90
    # The reply itself still parses normally.
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == "Hi"


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "expects_flag"), [
    ("chatgpt", True), ("deepseek", True), ("openrouter", True), ("kimi", True),
    ("groq", True), ("ollama", True), ("ollama_cloud", True),
    ("gemini", True), ("grok", True), ("mistral", False), ("nvidia", True), ("meta", True),
    ("zai", False), ("tencent", True),
    ("together", False), ("cerebras", False), ("fireworks", False), ("qwen", True),
])
async def test_stream_options_include_usage_only_for_curated_kinds(kind, expects_flag):
    # OpenAI and Ollama omit streaming usage unless asked; DeepSeek, OpenRouter, Kimi,
    # Groq, Qwen, xAI, Meta, TokenHub and Gemini's compatibility layer document accepting the flag. NVIDIA gets
    # it with a drop on refusal. Everyone else must NOT get it (an unrecognized
    # stream_options could reject the whole request there).
    body = _sse("data: [DONE]")
    cfg = ProviderConfig(kind=kind, model="m", base_url="https://h", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    sent = session.calls[0][1]["json"]
    if expects_flag:
        assert sent["stream_options"] == {"include_usage": True}
    else:
        assert "stream_options" not in sent


@pytest.mark.asyncio
async def test_mistral_reasoning_stream_is_displayed_and_preserved_in_history():
    chunks = [
        {"type": "thinking", "thinking": [{"type": "text", "text": "Work it out."}]},
        {"type": "text", "text": "The answer is "},
    ]
    body = _sse(
        f'data: {json.dumps({"choices": [{"delta": {"content": chunks}, "finish_reason": None}]})}',
        f'data: {json.dumps({"choices": [{"delta": {"content": "42."}, "finish_reason": "stop"}]})}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(
        kind="mistral", model="mistral-small-latest",
        base_url="https://api.mistral.ai/v1", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))

    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"effort": "high", "show_thinking": True, "temperature": 0.2}))

    sent = session.calls[0][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert sent["temperature"] == 0.2
    assert next(e for e in events if e["type"] == llm_base.EV_THINKING)["text"] == "Work it out."
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == [
        {"type": "thinking", "thinking": [{"type": "text", "text": "Work it out."}]},
        {"type": "text", "text": "The answer is 42."},
    ]


@pytest.mark.asyncio
async def test_mistral_reasoning_is_preserved_when_verbose_output_is_hidden():
    chunks = [{"type": "thinking", "thinking": [{"type": "text", "text": "private trace"}]}]
    body = _sse(
        f'data: {json.dumps({"choices": [{"delta": {"content": chunks}, "finish_reason": None}]})}',
        f'data: {json.dumps({"choices": [{"delta": {"content": "answer"}, "finish_reason": "stop"}]})}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(
        kind="mistral", model="mistral-small-latest",
        base_url="https://api.mistral.ai/v1", api_key="k")
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[],
        options={"effort": "high", "show_thinking": False}))

    assert not any(e["type"] == llm_base.EV_THINKING for e in events)
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"][0]["type"] == "thinking"


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "model", "temperature", "top_p"), [
    ("mistral", "mistral-small-latest", 0, 1), ("opencode", "mistral-large-4", 0, 1),
    ("opencode", "mistral-large-4", 0.7, None), ("opencode", "glm-5.3", 0, None),
])
async def test_mistral_greedy_temperature_sends_top_p_one(kind, model, temperature, top_p):
    """Mistral refuses temperature 0 unless top_p is 1, naming only top_p.

    Phoenix cannot learn that refusal as a temperature one, so every Agent Chat
    turn at temperature 0 on a Mistral model failed until the user changed it.
    """
    session = _FakeSession(_FakeResp(200, _sse("data: [DONE]")))
    cfg = ProviderConfig(kind=kind, model=model, base_url="https://h", api_key="k")
    await _collect(OpenAICompatProvider(cfg).stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": temperature}))
    sent = session.calls[0][1]["json"]
    assert sent["temperature"] == temperature
    assert sent.get("top_p") == top_p


def _delta_stream(deltas: tuple[dict, ...], finish: str) -> bytes:
    frames = [f'data: {json.dumps({"choices": [{"delta": delta, "finish_reason": None}]})}' for delta in deltas]
    return _sse(*frames, f'data: {{"choices":[{{"delta":{{}},"finish_reason":"{finish}"}}]}}', "data: [DONE]")


async def _delta_events(*deltas: dict, finish: str = "stop") -> list[dict]:
    cfg = ProviderConfig(kind="together", model="m", base_url="https://api.together.xyz/v1", api_key="k")
    return await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(_FakeResp(200, _delta_stream(deltas, finish))), system_prompt="s", messages=[], tools=[], options={}))


@pytest.mark.asyncio
async def test_a_null_for_an_unset_tool_field_means_absent():
    events = await _delta_events(
        {"content": "hi", "tool_calls": None},
        {"tool_calls": [{"index": 0, "id": "c1", "function": None}]},
        {"tool_calls": [{"index": 0, "function": {"name": "get_state", "arguments": "{}"}}]},
        finish="tool_calls",
    )
    assert [event for event in events if event["type"] == llm_base.EV_ERROR] == []
    assert [event["text"] for event in events if event["type"] == llm_base.EV_TEXT] == ["hi"]
    assert next(event for event in events if event["type"] == llm_base.EV_TOOL)["name"] == "get_state"


@pytest.mark.asyncio
@pytest.mark.parametrize("delta", [
    {"tool_calls": {}}, {"tool_calls": ""}, {"tool_calls": 0}, {"tool_calls": False}, {"tool_calls": "x"},
    {"tool_calls": [{"index": 0, "function": ""}]}, {"tool_calls": [{"index": 0, "function": 0}]},
    {"tool_calls": [{"index": 0, "function": False}]}, {"tool_calls": [{"index": 0, "function": []}]},
])
async def test_any_other_wrong_shape_for_a_tool_field_is_refused(delta):
    """The call before it is complete, so only the shape can be what is refused."""
    whole = {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "get_state", "arguments": "{}"}}]}
    events = await _delta_events(whole, delta, finish="tool_calls")
    assert next(event for event in events if event["type"] == llm_base.EV_ERROR)["code"] == "provider_malformed"


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "mistral_shape"), [("mistral-large-4", True), ("glm-5.3", False)])
async def test_opencode_accepts_mistral_content_parts_only_for_mistral_models(model, mistral_shape):
    """OpenCode forwards a Mistral model's replies in Mistral's typed content shape.

    Every turn on such a model failed as malformed. The same shape from any other
    model behind OpenCode is still malformed, so the exception follows the family.
    """
    chunks = [{"type": "thinking", "thinking": [{"type": "text", "text": "Check the light."}], "closed": True}]
    body = _sse(
        'data: {"choices":[{"delta":{"role":"assistant","content":""},"finish_reason":null}]}',
        f'data: {json.dumps({"choices": [{"delta": {"content": chunks}, "finish_reason": None}]})}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{\\"entity_id\\": \\"light.desk\\"}"}}]},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="opencode", model=model, base_url="https://opencode.ai/zen/v1", api_key="k")
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))

    done = next((e for e in events if e["type"] == llm_base.EV_DONE), None)
    if not mistral_shape:
        assert done is None
        assert next(e for e in events if e["type"] == llm_base.EV_ERROR)["code"] == "provider_malformed"
        return
    assert next(e for e in events if e["type"] == llm_base.EV_TOOL)["input"] == {"entity_id": "light.desk"}
    # Mistral requires the reasoning parts back on the next turn.
    assert done["assistant_msg"]["content"] == chunks


@pytest.mark.asyncio
async def test_openai_tool_only_assistant_content_is_empty_string_not_null():
    # A tool-only reply (no text) must carry content "" not null: a JSON null is
    # rejected by Ollama's OpenAI-compatible endpoint on the next turn.
    body = _sse(
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{}"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="ollama", model="llama", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == ""
    assert done["assistant_msg"]["content"] is not None


@pytest.mark.asyncio
async def test_openai_reasoning_content_surfaces_as_thinking():
    body = _sse(
        'data: {"choices":[{"delta":{"reasoning_content":"Let me think. "},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"reasoning_content":"Turn it on."},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"Done."},"finish_reason":"stop"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"show_thinking": True}))
    thinking = "".join(e["text"] for e in events if e["type"] == llm_base.EV_THINKING)
    assert thinking == "Let me think. Turn it on."
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    # Reasoning is display-only: it is not folded into the assistant message.
    assert done["assistant_msg"]["content"] == "Done."


@pytest.mark.asyncio
async def test_openai_reasoning_hidden_when_show_thinking_off():
    body = _sse(
        'data: {"choices":[{"delta":{"reasoning_content":"secret plan"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"Done."},"finish_reason":"stop"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))  # show_thinking off
    assert not any(e["type"] == llm_base.EV_THINKING for e in events)


@pytest.mark.asyncio
async def test_ollama_reasoning_field_surfaces_as_thinking_only():
    body = _sse(
        'data: {"choices":[{"delta":{"reasoning":"Let me think. "},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"Done."},"finish_reason":"stop"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="ollama", model="m", base_url="http://h:11434")
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[],
        options={"show_thinking": True},
    ))
    assert "".join(e["text"] for e in events if e["type"] == llm_base.EV_THINKING) == "Let me think. "
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == "Done."


@pytest.mark.asyncio
async def test_openai_inline_think_tags_are_split_out():
    # <think> arrives split across chunks; the reply text must exclude it.
    body = _sse(
        'data: {"choices":[{"delta":{"content":"<thi"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":"nk>secret</think>Hello"},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"content":" there."},"finish_reason":"stop"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="ollama", model="r1", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    # show_thinking on: thinking captured, reply excludes it
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[],
        options={"show_thinking": True}))
    text = "".join(e["text"] for e in events if e["type"] == llm_base.EV_TEXT)
    thinking = "".join(e["text"] for e in events if e["type"] == llm_base.EV_THINKING)
    assert text == "Hello there."
    assert thinking == "secret"
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == "Hello there."
    # show_thinking off: thinking dropped, reply still excludes the tags
    events2 = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert "".join(e["text"] for e in events2 if e["type"] == llm_base.EV_TEXT) == "Hello there."
    assert not any(e["type"] == llm_base.EV_THINKING for e in events2)


@pytest.mark.asyncio
async def test_deepseek_thinking_toggle_maps_to_body():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    # Thinking on: enabled toggle + reasoning_effort; temperature is dropped
    # (thinking mode does not support it).
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": True, "effort": "max", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "enabled"}
    assert sent["reasoning_effort"] == "max"
    assert "temperature" not in sent
    # Thinking off: disabled toggle, no reasoning_effort, temperature honored.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": False, "effort": "max", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in sent
    assert sent["temperature"] == 0.5


@pytest.mark.asyncio
async def test_chatgpt_reasoning_effort_maps_to_body():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    cfg = ProviderConfig(kind="chatgpt", model="o3-mini", base_url="https://o", api_key="k")
    provider = OpenAICompatProvider(cfg)
    # A reasoning model: effort becomes reasoning_effort; temperature is dropped.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"effort": "high", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert "temperature" not in sent
    # A plain gpt-* model sends no effort: temperature is honored.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert "reasoning_effort" not in sent
    assert sent["temperature"] == 0.5


@pytest.mark.asyncio
async def test_ollama_reasoning_effort_maps_to_openai_body():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    provider = OpenAICompatProvider(ProviderConfig(
        kind="ollama", model="m", base_url="http://h:11434",
    ))
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": True, "effort": "high", "temperature": 0.2},
    ))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert sent["temperature"] == 0.2
    assert "think" not in sent

    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": False, "temperature": 0.2},
    ))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "none"
    assert "think" not in sent

    # On with no level (a boolean model): a recognised level, which Ollama reads
    # as think true; nothing would leave a default-off model off.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"thinking": True}))
    assert session.calls[-1][1]["json"]["reasoning_effort"] == "high"

    # A turn with no choice (Voice, AI Task) still sends nothing.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert "reasoning_effort" not in session.calls[-1][1]["json"]


@pytest.mark.asyncio
async def test_gemini_sends_reasoning_effort_and_never_temperature():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    cfg = ProviderConfig(kind="gemini", model="gemini-3.5-flash",
                         base_url="https://generativelanguage.googleapis.com/v1beta/openai", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    # effort maps to Gemini's thinking_level; temperature is dropped even if passed
    # (Google recommends leaving it at the default for its reasoning models).
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"effort": "high", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert "temperature" not in sent
    # Uses the OpenAI-compat chat path under the Gemini base URL.
    assert session.calls[-1][1]["url"].endswith("/v1beta/openai/chat/completions")


@pytest.mark.asyncio
async def test_grok_reasoning_effort_and_bearer_and_url():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    cfg = ProviderConfig(kind="grok", model="grok-4", base_url="https://api.x.ai/v1", api_key="k")
    provider = OpenAICompatProvider(cfg)
    # An effort level maps to reasoning_effort and drops temperature (reasoning turn).
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": True, "effort": "high", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert "temperature" not in sent
    assert session.calls[-1][1]["url"] == "https://api.x.ai/v1/chat/completions"
    # No effort: no reasoning_effort, temperature honored, Bearer auth.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert "reasoning_effort" not in sent
    assert sent["temperature"] == 0.5
    assert provider._headers()["Authorization"] == "Bearer k"


@pytest.mark.asyncio
async def test_kimi_k3_takes_effort_and_k2_takes_thinking_toggle():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    # K3: reasoning_effort only (it always reasons, so the panel sends no thinking
    # flag), and temperature is dropped because no kimi-k* model accepts it.
    cfg = ProviderConfig(kind="kimi", model="kimi-k3",
                         base_url="https://api.moonshot.ai/v1", api_key="mk")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"effort": "max", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "max"
    assert "thinking" not in sent
    assert "temperature" not in sent
    # Runs through the OpenAI-compatible path, Bearer auth.
    assert session.calls[-1][1]["url"] == "https://api.moonshot.ai/v1/chat/completions"
    assert provider._headers()["Authorization"] == "Bearer mk"
    # K2.x: the thinking object instead, with no reasoning_effort (it has none).
    cfg2 = ProviderConfig(kind="kimi", model="kimi-k2.6",
                          base_url="https://api.moonshot.ai/v1", api_key="mk")
    provider2 = OpenAICompatProvider(cfg2)
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider2.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": False, "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "disabled"}
    assert "reasoning_effort" not in sent
    assert "temperature" not in sent
    # A legacy moonshot-v1 model has no reasoning control at all, so a headless
    # turn (no options) sends neither field and temperature is honored.
    cfg3 = ProviderConfig(kind="kimi", model="moonshot-v1-128k",
                          base_url="https://api.moonshot.ai/v1", api_key="mk")
    provider3 = OpenAICompatProvider(cfg3)
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider3.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert "thinking" not in sent and "reasoning_effort" not in sent
    assert sent["temperature"] == 0.5


@pytest.mark.asyncio
async def test_meta_sends_reasoning_effort_and_never_temperature():
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    cfg = ProviderConfig(kind="meta", model="muse-spark-1.1",
                         base_url="https://api.meta.ai/v1", api_key="LLM|1|k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    # effort maps to reasoning_effort; temperature is dropped even if passed (Meta
    # tunes the model for its default).
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"effort": "xhigh", "temperature": 0.5}))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "xhigh"
    assert "temperature" not in sent
    assert session.calls[-1][1]["url"] == "https://api.meta.ai/v1/chat/completions"
    assert provider._headers()["Authorization"] == "Bearer LLM|1|k"
    # A headless turn passes no options: Muse Spark always reasons, so nothing is
    # sent and the model's own default effort applies. Never reasoning_effort
    # "none", which Muse Spark rejects with a 400.
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    sent = session.calls[-1][1]["json"]
    assert "reasoning_effort" not in sent


def test_provider_kinds_match_the_const_allowlist():
    from custom_components.phoenix_mcp.routing.routing_tables import DECISION_PROVIDERS
    assert set(llm_accounts._KINDS) == set(AGENT_CHAT_PROVIDERS | DECISION_PROVIDERS)
    assert {key for key, value in llm_accounts.PROVIDER_DEFINITIONS.items() if value.purpose == "decision"} == DECISION_PROVIDERS



def test_provider_registry_catalog_is_complete_and_secret_free():
    catalog = llm_accounts._provider_catalog()
    assert [row["label"] for row in catalog] == sorted(
        (row["label"] for row in catalog), key=str.lower,
    )
    assert {row["kind"] for row in catalog} == set(AGENT_CHAT_PROVIDERS)
    encoded = json.dumps(catalog)
    assert "api.z.ai" not in encoded
    assert "api_key\"" in encoded
    assert "secret" in encoded
    assert "sk-" not in encoded


@pytest.mark.parametrize(("kind", "base_url"), [
    ("groq", "https://api.groq.com/openai/v1"),
    ("opencode", "https://opencode.ai/zen/v1"),
    ("mimo", "https://api.xiaomimimo.com/v1"),
    ("tencent", "https://tokenhub-intl.tencentcloudmaas.com/v1"),
    ("together", "https://api.together.ai/v1"),
    ("cerebras", "https://api.cerebras.ai/v1"),
    ("fireworks", "https://api.fireworks.ai/inference/v1"),
])
def test_new_openai_compatible_provider_routes(kind, base_url):
    cfg = ProviderConfig(kind=kind, model="m", base_url=base_url, api_key="key")
    provider = llm_factory.build_provider(cfg)
    assert isinstance(provider, OpenAICompatProvider)
    assert provider._chat_url() == f"{base_url}/chat/completions"
    assert provider._headers()["Authorization"] == "Bearer key"


@pytest.mark.asyncio
async def test_zai_preserves_reasoning_and_enables_streamed_tools():
    body = _sse(
        'data: {"choices":[{"delta":{"reasoning_content":"check "}}]}',
        'data: {"choices":[{"delta":{"reasoning_content":"state","tool_calls":[{"index":0,"id":"t1","function":{"name":"get_state","arguments":"{\\"entity_id\\":\\"light.kitchen\\"}"}}]},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(
        kind="zai", model="glm", base_url="https://api.z.ai/api/paas/v4",
        api_key="key", endpoint_id="standard",
    )
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        session, system_prompt="s", messages=[], tools=[{"type": "function"}],
        options={"thinking": True, "show_thinking": False},
    ))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "enabled", "clear_thinking": False}
    assert sent["tool_stream"] is True
    assert "clear_thinking" not in sent
    done = next(event for event in events if event["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["reasoning_content"] == "check state"


@pytest.mark.asyncio
async def test_probe_config_selects_zai_plan_and_qwen_url(monkeypatch):
    coding = await agent_chat_views._probe_config("zai", {
        "api_key": "key", "endpoint_id": "coding",
    })
    assert isinstance(coding, ProviderConfig)
    assert coding.base_url == "https://api.z.ai/api/coding/paas/v4"
    assert coding.endpoint_id == "coding"

    async def public_url(_url, *, allow_private=True):
        assert allow_private is False
        return None

    monkeypatch.setattr(agent_chat_views, "_validate_base_url", public_url)
    qwen = await agent_chat_views._probe_config("qwen", {
        "api_key": "key",
        "base_url": "https://workspace.ap-southeast-1.maas.aliyuncs.com/compatible-mode/v1/",
    })
    assert isinstance(qwen, ProviderConfig)
    assert qwen.base_url.endswith("/compatible-mode/v1")


@pytest.mark.asyncio
async def test_qwen_private_url_and_unknown_zai_plan_are_rejected():
    private = await agent_chat_views._probe_config("qwen", {
        "api_key": "key", "base_url": "https://127.0.0.1/v1",
    })
    assert isinstance(private, llm_base.ProbeConfigError)
    invalid_plan = await agent_chat_views._probe_config("zai", {
        "api_key": "key", "endpoint_id": "enterprise",
    })
    assert isinstance(invalid_plan, llm_base.ProbeConfigError)
    assert invalid_plan.key == "providerEndpointInvalid"


@pytest.mark.asyncio
async def test_minimax_runs_through_claude_provider_bearer_and_adaptive():
    cfg = ProviderConfig(kind="minimax", model="MiniMax-M2",
                         base_url="https://api.minimax.io/anthropic", api_key="mkey")
    # Routed to the Anthropic-format provider, not OpenAICompat.
    provider = llm_factory.build_provider(cfg)
    assert isinstance(provider, ClaudeProvider)
    # Auth is Bearer (not Anthropic's x-api-key), with the anthropic-version header.
    h = provider._headers()
    assert h["Authorization"] == "Bearer mkey"
    assert "x-api-key" not in h
    assert h["anthropic-version"]
    # Thinking on: plain adaptive; none of Anthropic's display/output_config extras.
    body = _sse('data: {"type":"message_stop"}')
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": True, "effort": "high", "show_thinking": True}))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "adaptive"}
    assert "output_config" not in sent
    assert session.calls[-1][1]["url"].endswith("/anthropic/v1/messages")
    # Claude itself is unchanged: x-api-key auth and an output_config effort.
    ccfg = ProviderConfig(kind="claude", model="m", base_url="https://api.anthropic.com", api_key="ck")
    ch = ClaudeProvider(ccfg)._headers()
    assert ch["x-api-key"] == "ck" and "Authorization" not in ch


@pytest.mark.asyncio
async def test_claude_sets_prompt_cache_breakpoints():
    cfg = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")
    provider = ClaudeProvider(cfg)
    body = _sse('data: {"type":"message_stop"}')
    # String-content user message (the typed chat message shape).
    messages = [{"role": "user", "content": "hi"}]
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="sys", messages=messages, tools=[], options={}))
    sent = session.calls[-1][1]["json"]
    # System becomes a cached block; the last message's last block is marked.
    assert sent["system"] == [
        {"type": "text", "text": "sys", "cache_control": {"type": "ephemeral"}}]
    last_block = sent["messages"][-1]["content"][-1]
    assert last_block == {
        "type": "text", "text": "hi", "cache_control": {"type": "ephemeral"}}
    # The caller's stored transcript is never mutated (it round-trips the browser).
    assert messages == [{"role": "user", "content": "hi"}]

    # Block-content last message (tool_result shape): marker on the LAST block only.
    messages = [
        {"role": "assistant", "content": [{"type": "text", "text": "a"}]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "t1", "content": []},
            {"type": "tool_result", "tool_use_id": "t2", "content": []},
        ]},
    ]
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="sys", messages=messages, tools=[], options={}))
    sent = session.calls[-1][1]["json"]
    blocks = sent["messages"][-1]["content"]
    assert "cache_control" not in blocks[0]
    assert blocks[1]["cache_control"] == {"type": "ephemeral"}
    assert "cache_control" not in sent["messages"][0]["content"][0]
    assert "cache_control" not in messages[-1]["content"][-1]


@pytest.mark.asyncio
async def test_minimax_gets_no_cache_markers():
    # MiniMax's Anthropic-compatible API is not verified to accept cache_control.
    cfg = ProviderConfig(kind="minimax", model="MiniMax-M2",
                         base_url="https://api.minimax.io/anthropic", api_key="mk")
    provider = ClaudeProvider(cfg)
    body = _sse('data: {"type":"message_stop"}')
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="sys", messages=[{"role": "user", "content": "hi"}],
        tools=[], options={}))
    sent = session.calls[-1][1]["json"]
    assert sent["system"] == "sys"
    assert sent["messages"] == [{"role": "user", "content": "hi"}]


@pytest.mark.asyncio
async def test_openrouter_bearer_url_and_tool_capable_model_filter():
    cfg = ProviderConfig(kind="openrouter", model="",
                         base_url="https://openrouter.ai/api/v1", api_key="or")
    provider = llm_factory.build_provider(cfg)
    assert isinstance(provider, OpenAICompatProvider)
    assert provider._headers()["Authorization"] == "Bearer or"
    # Chat goes to the OpenAI-compat path under the OpenRouter base.
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": 0.5}))
    assert session.calls[-1][1]["url"] == "https://openrouter.ai/api/v1/chat/completions"
    # No thinking branch fires: temperature is honored, no reasoning_effort/think.
    sent = session.calls[-1][1]["json"]
    assert sent["temperature"] == 0.5
    assert "reasoning_effort" not in sent and "think" not in sent
    # Model list keeps only tool-capable models, sorted.
    models_json = {"data": [
        {"id": "meta-llama/llama-3.3-70b-instruct", "supported_parameters": ["tools", "temperature"]},
        {"id": "some/embedding-model", "supported_parameters": ["temperature"]},
        {"id": "anthropic/claude-x", "supported_parameters": ["tools"]},
    ]}
    models = await provider.list_models(_FakeSession(_FakeResp(200, b"", json_data=models_json)))
    assert models == ["anthropic/claude-x", "meta-llama/llama-3.3-70b-instruct"]


@pytest.mark.asyncio
async def test_nvidia_bearer_url_and_non_chat_model_filter():
    cfg = ProviderConfig(kind="nvidia", model="",
                         base_url="https://integrate.api.nvidia.com/v1", api_key="nvapi-x")
    provider = llm_factory.build_provider(cfg)
    assert isinstance(provider, OpenAICompatProvider)
    assert provider._headers()["Authorization"] == "Bearer nvapi-x"
    # The base already carries /v1, so the OpenAI-compat path appends cleanly.
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"temperature": 0.5}))
    assert session.calls[-1][1]["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    # No thinking branch fires: temperature is honored, no reasoning_effort/think.
    sent = session.calls[-1][1]["json"]
    assert sent["temperature"] == 0.5
    assert "reasoning_effort" not in sent and "think" not in sent
    # Model list drops embedding/reranking models, sorted; tool support is not
    # detectable from NVIDIA's catalog, so chat models are all kept.
    models_json = {"data": [
        {"id": "meta/llama-3.3-70b-instruct"},
        {"id": "nvidia/nv-embedqa-e5-v5"},
        {"id": "nvidia/nv-rerankqa-mistral-4b-v3"},
        {"id": "deepseek-ai/deepseek-r1"},
        # Decision models name only the decision endpoints they serve, so they cannot chat.
        {"id": "nvidia/nemotron-3.5-decision-8b", "supported_endpoints": ["/v1/decisions", "/v1/systemone"]},
        {"id": "perplexity-ai/pplx-decider-v1.3", "supported_endpoints": ["/v1/decisions", "/v1/systemone"]},
        {"id": "vendor/chat-model", "supported_endpoints": ["/v1/chat/completions"]},
        # An entity extractor and a code-completion base model.
        {"id": "fastino/gliner2-pii"},
        {"id": "bigcode/starcoder2-15b"},
    ]}
    models = await provider.list_models(_FakeSession(_FakeResp(200, b"", json_data=models_json)))
    assert models == ["deepseek-ai/deepseek-r1", "meta/llama-3.3-70b-instruct", "vendor/chat-model"]


@pytest.mark.asyncio
async def test_together_lists_chat_models_from_top_level_array():
    cfg = ProviderConfig(kind="together", model="",
                         base_url="https://api.together.ai/v1", api_key="together-key")
    provider = llm_factory.build_provider(cfg)
    models_json = [
        {"id": "vendor/chat-z", "type": "chat"},
        {"id": "vendor/embed", "type": "embedding"},
        {"id": "vendor/chat-a", "type": "chat"},
    ]

    models = await provider.list_models(
        _FakeSession(_FakeResp(200, b"", json_data=models_json)))

    assert models == ["vendor/chat-a", "vendor/chat-z"]


@pytest.mark.asyncio
async def test_fireworks_412_explains_account_activation():
    cfg = ProviderConfig(kind="fireworks", model="",
                         base_url="https://api.fireworks.ai/inference/v1",
                         api_key="fireworks-key")
    provider = llm_factory.build_provider(cfg)

    ok, message = await provider.validate(
        _FakeSession(_FakeResp(412, b"", text_data="account suspended")))

    assert ok is False
    assert "account is not active" in message
    assert "free-trial credits" in message


@pytest.mark.asyncio
async def test_qwen_404_explains_openai_compatible_endpoint_requirement():
    cfg = ProviderConfig(kind="qwen", model="",
                         base_url="https://dashscope-intl.aliyuncs.com/apps/anthropic",
                         api_key="qwen-key")
    provider = llm_factory.build_provider(cfg)

    ok, message = await provider.validate(
        _FakeSession(_FakeResp(404, b"", text_data="not found")))

    assert ok is False
    assert "OpenAI-compatible Chat Completions" in message
    assert "/apps/anthropic" in message


@pytest.mark.asyncio
async def test_ollama_cloud_uses_bearer_and_v1_path_and_tags_with_auth():
    cfg = ProviderConfig(kind="ollama_cloud", model="gpt-oss:120b",
                         base_url="https://ollama.com", api_key="ok")
    provider = llm_factory.build_provider(cfg)
    assert isinstance(provider, OpenAICompatProvider)
    # Cloud is keyed: Bearer header (local Ollama is keyless, no header).
    assert provider._headers()["Authorization"] == "Bearer ok"
    local = OpenAICompatProvider(ProviderConfig(kind="ollama", model="llama3",
                                                base_url="http://h:11434", api_key=None))
    assert "Authorization" not in local._headers()
    # Chat goes to the OpenAI-compat /v1 path under the cloud host.
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"effort": "high"}))
    assert session.calls[-1][1]["url"] == "https://ollama.com/v1/chat/completions"
    assert session.calls[-1][1]["json"]["reasoning_effort"] == "high"
    assert "think" not in session.calls[-1][1]["json"]
    # Model listing hits /api/tags (with the Bearer header) and 401 rejects.
    ok, _ = await provider.validate(_FakeSession(_FakeResp(200, b"", json_data={"models": []})))
    assert ok is True
    ok, msg = await provider.validate(_FakeSession(_FakeResp(401, b"", text_data="bad")))
    assert ok is False and "rejected" in msg.lower()


@pytest.mark.asyncio
async def test_minimax_validate_soft_accepts_and_list_models_fallback():
    cfg = ProviderConfig(kind="minimax", model="MiniMax-M2",
                         base_url="https://api.minimax.io/anthropic", api_key="k")
    provider = ClaudeProvider(cfg)
    # A missing models endpoint (404) is not an auth failure, so soft-accept.
    ok, _ = await provider.validate(_FakeSession(_FakeResp(404, b"", text_data="not found")))
    assert ok is True
    # A real auth failure still rejects.
    ok, msg = await provider.validate(_FakeSession(_FakeResp(401, b"", text_data="bad")))
    assert ok is False and "rejected" in msg.lower()
    # list_models falls back to the curated set when the endpoint is absent.
    models = await provider.list_models(_FakeSession(_FakeResp(404, b"", text_data="x")))
    assert models == list(AGENT_CHAT_MINIMAX_MODELS)


@pytest.mark.asyncio
async def test_validate_retries_a_transient_connection_failure(monkeypatch):
    from aiohttp import ClientError
    monkeypatch.setattr(llm_base, "_VALIDATE_RETRY_BACKOFF_SECONDS", 0)

    class _FlakySession:
        """Raises a ClientError (a DNS/connect blip) on its first N get() calls."""
        def __init__(self, fail_times: int, resp: _FakeResp) -> None:
            self.fail_times = fail_times
            self.resp = resp
            self.calls = 0

        def get(self, url, headers=None, timeout=None, allow_redirects=None):
            self.calls += 1
            if self.calls <= self.fail_times:
                raise ClientError("temporary failure in name resolution")
            return self.resp

    cfg = ProviderConfig(kind="chatgpt", model="gpt-5",
                         base_url="https://api.openai.com/v1", api_key="k")
    provider = OpenAICompatProvider(cfg)

    # One transient blip then success: the probe retries and validates.
    sess = _FlakySession(1, _FakeResp(200, b""))
    ok, _ = await provider.validate(sess)
    assert ok is True and sess.calls == 2

    # A persistent failure gives up after the attempt budget with a friendly message.
    sess2 = _FlakySession(99, _FakeResp(200, b""))
    ok2, msg2 = await provider.validate(sess2)
    assert ok2 is False and sess2.calls == llm_base._VALIDATE_ATTEMPTS
    assert "could not reach" in msg2.lower()

    # An auth rejection (a real HTTP status, not a network error) is NOT retried.
    sess3 = _FlakySession(0, _FakeResp(401, b"", text_data="bad"))
    ok3, msg3 = await provider.validate(sess3)
    assert ok3 is False and sess3.calls == 1 and "rejected" in msg3.lower()


def test_filter_gemini_models_strips_prefix_and_drops_non_chat():
    raw = [
        "models/gemini-2.5-flash", "models/gemini-2.5-pro", "models/gemini-1.5-pro",
        "models/text-embedding-004", "models/gemini-embedding-001", "models/imagen-3.0",
        "models/aqa",
    ]
    kept = llm_provider_openai._filter_gemini_models(raw)
    assert kept == ["gemini-2.5-flash", "gemini-2.5-pro", "gemini-1.5-pro"]


def test_filter_chatgpt_models_keeps_only_chat_models():
    raw = [
        "gpt-4o", "gpt-4o-mini", "gpt-4.1", "o1", "o3-mini", "chatgpt-4o-latest",
        "text-embedding-3-small", "gpt-4o-audio-preview", "gpt-4o-realtime-preview",
        "gpt-4o-transcribe", "gpt-4o-mini-tts", "gpt-image-1", "dall-e-3",
        "whisper-1", "omni-moderation-latest", "gpt-3.5-turbo-instruct",
        "gpt-4o-search-preview",
    ]
    kept = llm_provider_openai._filter_chatgpt_models(raw)
    assert kept == ["gpt-4o", "gpt-4o-mini", "gpt-4.1", "o1", "o3-mini", "chatgpt-4o-latest"]
    # If nothing matches (e.g. a proxy with odd names), fall back to the raw list
    # rather than returning an empty dropdown.
    assert llm_provider_openai._filter_chatgpt_models(["weird-model"]) == ["weird-model"]


def test_claude_show_thinking_controls_display():
    body: dict = {}
    llm_base._apply_claude_options(body, {"thinking": True, "show_thinking": True})
    assert body["thinking"] == {"type": "adaptive", "display": "summarized"}
    body = {}
    llm_base._apply_claude_options(body, {"thinking": True, "show_thinking": False})
    assert body["thinking"] == {"type": "adaptive", "display": "omitted"}
    body = {}
    llm_base._apply_claude_options(body, {"thinking": True})  # default: omitted
    assert body["thinking"]["display"] == "omitted"
    body = {}
    llm_base._apply_claude_options(body, {"thinking": False, "show_thinking": True})
    assert "thinking" not in body


@pytest.mark.parametrize(("off", "effort", "thinking", "sent_effort"), [
    # Sonnet 5.5's off switch and the disabled type, both refused above high.
    ("between_tools", "max", {"type": "between_tools"}, "high"),
    ("disabled", "xhigh", {"type": "disabled"}, "high"),
    ("disabled", "low", {"type": "disabled"}, "low"),
    # Nothing declared, or a model that cannot stop: no thinking object, as before.
    (None, "max", None, "max"),
    ("", "max", None, "max"),
    ("adaptive", "max", None, "max"),
])
def test_claude_off_uses_the_declared_off_type(off, effort, thinking, sent_effort):
    body: dict = {}
    llm_base._apply_claude_options(body, {"thinking": False, "show_thinking": True, "effort": effort},
                                   thinking_off=off)
    assert body.get("thinking") == thinking
    assert body["output_config"] == {"effort": sent_effort}
    # With thinking on, the off type changes nothing.
    body = {}
    llm_base._apply_claude_options(body, {"thinking": True, "effort": effort}, thinking_off=off)
    assert body["thinking"]["type"] == "adaptive"
    assert body["output_config"] == {"effort": effort}


def test_claude_model_without_effort_gets_none():
    body: dict = {}
    llm_base._apply_claude_options(body, {"thinking": True, "effort": "high"}, effort_supported=False)
    assert "output_config" not in body
    body = {}
    llm_base._apply_claude_options(body, {"thinking": True, "effort": "high"}, effort_supported=True)
    assert body["output_config"] == {"effort": "high"}
    # MiniMax ignores both.
    body = {"model": "MiniMax-M3"}
    llm_base._apply_claude_options(body, {"thinking": False, "effort": "high"}, "minimax", thinking_off="disabled")
    assert "thinking" not in body and "output_config" not in body
    # DeepSeek-Flash, which MiniMax also serves, thinks unless told otherwise: Off says so.
    body = {"model": "DeepSeek-Flash"}
    llm_base._apply_claude_options(body, {"thinking": False, "effort": "high"}, "minimax")
    assert body["thinking"] == {"type": "disabled"} and "output_config" not in body
    body = {"model": "DeepSeek-Flash"}
    llm_base._apply_claude_options(body, {"thinking": True, "effort": "xhigh"}, "minimax")
    assert body["thinking"] == {"type": "adaptive"} and body["output_config"] == {"effort": "xhigh"}
    # Voice sends no options: the model's own default, thinking on.
    body = {"model": "DeepSeek-Flash"}
    llm_base._apply_claude_options(body, {}, "minimax")
    assert body["thinking"] == {"type": "adaptive"} and "output_config" not in body


def test_refused_option_skips_ignored_keys():
    sent = {"thinking": {"type": "adaptive"}, "messages": []}
    message = "thinking blocks in the latest assistant message cannot be modified"
    assert llm_base._refused_option(400, message, sent) == "thinking"
    assert llm_base._refused_option(400, message, sent, ignore=("thinking",)) is None


@pytest.mark.asyncio
async def test_malformed_tool_args_withhold_the_batch_and_are_handed_back():
    body = _sse(
        'data: {"choices":[{"delta":{"tool_calls":[{"index":1,"id":"c2","function":{"name":"get_capability_summary","arguments":"{\\"x\\": 1}"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{not json"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="ollama", model="llama", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    # The entire malformed batch is withheld, including its valid call.
    assert not any(e["type"] in (llm_base.EV_TOOL, llm_base.EV_DONE, llm_base.EV_ERROR) for e in events)
    invalid = events[-1]
    assert invalid["type"] == llm_base.EV_INVALID_TOOLS and invalid["code"] == "bad_tool_call"
    calls = invalid["assistant_msg"]["tool_calls"]
    # Replayed history never carries text a server would fail to parse; the
    # valid sibling keeps its real arguments.
    assert [c["function"]["arguments"] for c in calls] == ["{}", '{"x": 1}']
    results = {r["tool_use_id"]: r for r in invalid["results"]}
    assert set(results) == {"c1", "c2"} and all(r["is_error"] for r in results.values())
    assert "not valid JSON" in results["c1"]["result_text"]
    assert "character 1 of 9" in results["c1"]["result_text"]
    assert results["c2"]["result_text"] == llm_base._INVALID_BATCH_SIBLING


@pytest.mark.asyncio
@pytest.mark.parametrize(("call_id", "finish"), [("c1", "stop"), (None, "tool_calls")])
async def test_malformed_tool_args_that_cannot_be_handed_back_stay_terminal(call_id, finish):
    # A tool result needs a usable call ID, and a response that did not finish on
    # its tool call is not a complete tool-call round to answer.
    delta = {"index": 0, "function": {"name": "get_state", "arguments": "{not json"}}
    if call_id:
        delta["id"] = call_id
    body = _sse(
        "data: " + json.dumps({"choices": [{"delta": {"tool_calls": [delta]}, "finish_reason": None}]}),
        "data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": finish}]}),
    )
    provider = OpenAICompatProvider(ProviderConfig("deepseek", "m", "https://d", "k"))
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["type"] == llm_base.EV_ERROR and events[-1]["code"] == "bad_tool_call"
    assert not any(e["type"] in (llm_base.EV_TOOL, llm_base.EV_INVALID_TOOLS) for e in events)


@pytest.mark.asyncio
async def test_truncated_tool_args_at_output_limit_reports_truncation():
    # A whole-dashboard write's JSON arguments can hit the provider's output-token
    # limit mid-stream (finish_reason "length"), so the args never parse. That is
    # truncation, not model syntax; the error must say so instead of the generic
    # "invalid tool call".
    body = _sse(
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"set_dashboard_config","arguments":"{\\"config\\": {\\"views\\": [{\\"ca"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"length"}]}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    err = next(e for e in events if e["type"] == llm_base.EV_ERROR)
    assert err["code"] == "tool_call_truncated"
    assert "output length limit" in err["message"]
    # Not retryable: the same request would hit the same cap again.
    assert err["retryable"] is False
    assert not any(e["type"] == llm_base.EV_TOOL for e in events)


@pytest.mark.asyncio
async def test_tool_args_cut_off_mid_stream_reports_a_dropped_connection():
    # The response stops arriving: partial arguments, and no chunk ever
    # carries a finish_reason. Every provider reports one when it finishes, so
    # its absence is the signal that the connection dropped rather than the
    # model emitting bad syntax. Reported as its own case because the other
    # readings both send the operator somewhere useless: "invalid tool call"
    # sends them to inspect a request that was fine, and the truncation message
    # sends them to make it smaller when size was never the problem.
    body = _sse(
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"edit_automation","arguments":"{\\"config\\": {\\"trig"}}]},"finish_reason":null}]}',
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    err = next(e for e in events if e["type"] == llm_base.EV_ERROR)
    assert err["code"] == "tool_call_cut"
    assert "connection to the model ended" in err["message"]
    # The one retryable member of the family: nothing about the request was
    # wrong, so sending it again is the fix rather than a doomed repeat.
    assert err["retryable"] is True
    assert not any(e["type"] == llm_base.EV_TOOL for e in events)
    assert not any(e["type"] == llm_base.EV_DONE for e in events)


@pytest.mark.asyncio
async def test_clean_stream_with_bad_json_is_not_reported_as_a_dropped_connection():
    # The boundary the cut case must not swallow: a stream that ended cleanly on
    # a finish_reason but whose arguments are malformed is the model's syntax,
    # even though no "[DONE]" sentinel arrived. Keying the cut case on that
    # sentinel instead of on finish_reason would relabel this as a dropped
    # connection for every backend that does not send one.
    body = _sse(
        'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{not json"}}]},"finish_reason":null}]}',
        'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
    )
    cfg = ProviderConfig(kind="ollama", model="llama", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["type"] == llm_base.EV_INVALID_TOOLS
    assert events[-1]["code"] == "bad_tool_call"


@pytest.mark.asyncio
async def test_deepseek_gets_explicit_max_tokens_other_kinds_do_not():
    # DeepSeek's 8K non-thinking default can truncate a large tool call, so Phoenix
    # MCP raises it while thinking is off. With thinking on, or left at DeepSeek's
    # default (on), its own larger defaults stand. ChatGPT must NOT get max_tokens
    # (OpenAI reasoning models reject the field).
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    ds = OpenAICompatProvider(ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k"))
    for options in ({"thinking": True}, {}):
        session = _FakeSession(_FakeResp(200, body))
        await _collect(ds.stream_turn(session, system_prompt="s", messages=[], tools=[], options=options))
        assert "max_tokens" not in session.calls[-1][1]["json"]
    session = _FakeSession(_FakeResp(200, body))
    await _collect(ds.stream_turn(session, system_prompt="s", messages=[], tools=[], options={"thinking": False}))
    assert session.calls[-1][1]["json"]["max_tokens"] == AGENT_CHAT_DEEPSEEK_MAX_TOKENS
    for kind, base in (("chatgpt", "https://o"), ("ollama", "http://h:11434")):
        other = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url=base, api_key="k"))
        session = _FakeSession(_FakeResp(200, body))
        await _collect(other.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
        assert "max_tokens" not in session.calls[-1][1]["json"]


@pytest.mark.asyncio
async def test_a_model_id_that_cannot_be_stored_never_enters_the_catalogue(hass, hass_storage):
    tags = b'{"models": [{"name": "good"}, {"name": "m\\ud800"}, {"model": "\\udc00"}]}'
    provider = OpenAICompatProvider(ProviderConfig(kind="ollama", model="", base_url="http://h:11434", api_key=None))
    models = await provider.list_models(_FakeSession(_FakeResp(200, body=tags)))
    assert models == ["good"]

    store = await llm_accounts.AgentCliStore.async_create(hass)
    first = await store.add("ollama", {"base_url": "http://h:11434"})
    await store.set_catalog(first, models, {}, "t1")
    second = await store.add("ollama", {"base_url": "http://other:11434"})
    await store._store.async_save({"instances": store._data})
    saved = hass_storage[store._store.key]["data"]["instances"]
    assert set(saved) == {first, second}
    assert saved[first]["seen"] == ["good"]


async def test_ollama_list_models_parses_api_tags():
    tags = {"models": [
        {"name": "llama3:latest", "model": "llama3:latest"},
        {"name": "qwen2:7b", "model": "qwen2:7b"},
    ]}
    cfg = ProviderConfig(kind="ollama", model="", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, json_data=tags))
    models = await provider.list_models(session)
    assert models == ["llama3:latest", "qwen2:7b"]
    # the request hit /api/tags, not the OpenAI /models path
    assert session.calls[-1][1]["url"].endswith("/api/tags")


@pytest.mark.asyncio
async def test_ollama_500_before_stream_yields_backend_error():
    cfg = ProviderConfig(kind="ollama", model="llama", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(500, b"", text_data="unknown tool"))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    assert events[0]["type"] == llm_base.EV_ERROR
    assert events[0]["code"] == "ollama_backend"


# --------------------------------------------------------------------------- #
# Tool-schema mapping and result append
# --------------------------------------------------------------------------- #

def test_tool_schema_mapping_per_provider():
    mcp = [{"name": "get_state", "description": "d",
            "inputSchema": {"type": "object", "properties": {"entity_id": {"type": "string"}}}}]
    claude = ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k")).format_tools(mcp)
    assert claude[0]["input_schema"]["properties"]["entity_id"]["type"] == "string"
    assert "inputSchema" not in claude[0]
    oai = OpenAICompatProvider(ProviderConfig("deepseek", "m", "https://d", "k")).format_tools(mcp)
    assert oai[0]["type"] == "function"
    assert oai[0]["function"]["parameters"]["properties"]["entity_id"]["type"] == "string"


def test_tool_list_orders_orientation_tools_first():
    # announce_all + pass_through: the full surface, no gating in play, so this
    # exercises pure ordering. Priority tools lead in their declared order; the
    # rest keep source order (stable sort).
    access_key = SimpleNamespace(announce_all_tools=True, pass_through=True)
    data = SimpleNamespace()
    names = [t["name"] for t in tool_catalog.build_mcp_tool_list(access_key, data)]
    priority = list(tool_catalog._TOOL_PRIORITY)
    assert names[:len(priority)] == priority
    # No duplicates introduced by the reorder.
    assert len(names) == len(set(names))
    # A pair of non-priority tools keeps its relative source order.
    assert names.index("get_history") < names.index("get_statistics")


def test_append_tool_results_shapes():
    results = [{"tool_use_id": "t1", "tool_name": "get_state", "result_text": "ok", "is_error": False},
               {"tool_use_id": "t2", "tool_name": "call_service", "result_text": "bad", "is_error": True}]
    claude_msgs: list = []
    ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k")).append_tool_results(claude_msgs, results)
    # Anthropic: one user message with all tool_result blocks.
    assert len(claude_msgs) == 1
    content = claude_msgs[0]["content"]
    assert content[0]["tool_use_id"] == "t1" and "is_error" not in content[0]
    assert content[1]["is_error"] is True
    oai_msgs: list = []
    OpenAICompatProvider(ProviderConfig("deepseek", "m", "https://d", "k")).append_tool_results(oai_msgs, results)
    # OpenAI: one tool message per result.
    assert len(oai_msgs) == 2
    assert oai_msgs[0]["role"] == "tool" and oai_msgs[0]["tool_call_id"] == "t1"


def test_append_tool_results_translates_images_only_for_vision_models():
    image = {
        "data": "aGVsbG8=",
        "mime_type": "image/jpeg",
    }
    results = [{
        "tool_use_id": "t1",
        "tool_name": "get_entity_image",
        "result_text": "camera metadata",
        "images": [image],
        "is_error": False,
    }]

    claude_msgs: list = []
    ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k", True)).append_tool_results(
        claude_msgs, results,
    )
    assert claude_msgs[0]["content"][0]["content"][1]["source"]["media_type"] == "image/jpeg"

    openai_msgs: list = []
    OpenAICompatProvider(ProviderConfig("chatgpt", "m", "https://x", "k", True)).append_tool_results(
        openai_msgs, results,
    )
    assert openai_msgs[1]["role"] == "user"
    assert openai_msgs[1]["content"][1]["type"] == "image_url"
    assert openai_msgs[1]["content"][1]["image_url"]["url"].startswith("data:image/jpeg;base64,")

    text_only: list = []
    ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k")).append_tool_results(
        text_only, results,
    )
    assert "not known to support visual input" in text_only[0]["content"][0]["content"][0]["text"]
    assert len(text_only[0]["content"][0]["content"]) == 1


def test_mistral_vision_uses_a_base64_data_uri_string():
    results = [{
        "tool_use_id": "t1",
        "tool_name": "get_entity_image",
        "result_text": "camera metadata",
        "images": [{"data": "YWJj", "mime_type": "image/jpeg"}],
        "is_error": False,
    }]
    messages: list = []
    OpenAICompatProvider(ProviderConfig(
        "mistral", "pixtral", "https://api.mistral.ai/v1", "k", True,
    )).append_tool_results(messages, results)

    assert messages[1]["content"][1] == {
        "type": "image_url",
        "image_url": "data:image/jpeg;base64,YWJj",
    }


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #

def test_parse_pending_strict():
    pend = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "a1",
         "review_url": "javascript:alert(1)"})}]}
    record = SimpleNamespace(
        id="a1", status=STATUS_PENDING,
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        access_key_id="t1", tool_name="call_service", request_id="rid-1",
    )
    data = SimpleNamespace(store=object())

    def parse(result=pend, **overrides):
        context = {
            "outcome": "pending_approval", "data": data, "access_key_id": "t1",
            "tool_name": "call_service", "request_id": "rid-1",
        }
        context.update(overrides)
        return _parse_pending(result, **context)

    with patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record):
        trusted = parse()
        assert trusted["approval_id"] == "a1"
        assert trusted["review_url"] == "/phoenix-mcp/approvals/a1"
        assert parse(outcome="allowed") is None
        assert parse(access_key_id="foreign") is None
        assert parse(tool_name="get_state") is None
        assert parse(request_id="other-invocation") is None
        record.tool_name = RULE_APPROVED_EXECUTOR
        assert parse()["approval_id"] == "a1"
        assert parse(dict(pend, isError=True)) is None
        assert parse({"content": [{"type": "text", "text": '{"status":"pending_approval"}'}]}) is None
    with patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=None):
        assert parse() is None


def test_resolved_result_reports_execution_failure_with_the_executor_error():
    # An admin APPROVED the action but the executor failed (the approve path
    # stores the error and resolves the record as failed/"execution_failed").
    # Reporting that as a bare "rejected" would make the agent treat an approval
    # as a refusal and retry the same doomed call forever, so the feedback must
    # say approved-but-failed and carry the executor's error.
    from types import SimpleNamespace
    approval = SimpleNamespace(
        closure_reason="execution_failed",
        result={"tool_result": {"isError": True, "content": [{"type": "text", "text": (
            "This configuration changed since you last read it (expected_hash no "
            "longer matches). Re-read it and reapply your change."
        )}]}, "outcome": "invalid_request"},
    )
    out = agent_turn._resolved_result(STATUS_FAILED, None, approval)
    assert out["isError"] is True
    body = json.loads(out["content"][0]["text"])
    assert body["status"] == "execution_failed"
    assert "APPROVED" in body["message"]
    assert "expected_hash no longer matches" in body["message"]
    assert "re-read" in body["message"].lower()


def test_resolved_result_reports_interrupted_execution_as_uncertain_not_rejected():
    from types import SimpleNamespace

    approval = SimpleNamespace(
        closure_reason="execution_interrupted",
        result=None,
    )
    out = agent_turn._resolved_result(STATUS_FAILED, None, approval)
    body = json.loads(out["content"][0]["text"])
    assert body["status"] == STATUS_FAILED
    assert "APPROVED" in body["message"]
    assert "may have partly applied" in body["message"]
    assert "rejected" not in body["message"].lower()


def test_resolved_result_admin_rejection_keeps_reason_and_status():
    from types import SimpleNamespace
    approval = SimpleNamespace(closure_reason="wrong sensor", result=None)
    out = agent_turn._resolved_result("rejected", None, approval)
    body = json.loads(out["content"][0]["text"])
    assert body["status"] == "rejected"
    assert "wrong sensor" in body["message"]
    # An admin typing the literal slug as their reason is NOT an execution
    # failure (no stored result): stays a plain rejection.
    slug = SimpleNamespace(closure_reason="execution_failed", result=None)
    body2 = json.loads(agent_turn._resolved_result("rejected", None, slug)["content"][0]["text"])
    assert body2["status"] == "rejected"


def test_resolved_result_approved_carries_operator_accepted_note():
    # An approval read as merely "this step landed" leads an agent iterating toward
    # a goal to keep proposing variations of a change the operator already settled
    # on. The approved result must tell it the operator accepted this exact
    # change, appended without mutating the stored record's result.
    applied = {"content": [{"type": "text", "text": '{"saved": true}'}]}
    out = agent_turn._resolved_result(STATUS_APPROVED, applied)
    assert out["content"][0] == {"type": "text", "text": '{"saved": true}'}
    assert "reviewed this exact change and approved it" in out["content"][1]["text"]
    assert "Do not revise, move, replace, or re-attempt" in out["content"][1]["text"]
    assert "do not file a corrective follow-up" in out["content"][1]["text"]
    assert not out.get("isError")
    assert applied["content"] == [{"type": "text", "text": '{"saved": true}'}]


def test_norm_stop_mapping():
    assert _norm_stop("tool_calls") == "tool_use"
    assert _norm_stop("stop") == "end_turn"
    assert _norm_stop("length") == "max_tokens"
    assert _norm_stop("tool_use") == "tool_use"


def test_memory_chars_setting_clamps():
    assert GlobalSettings.from_dict({"agentcli_memory_chars": 9999999}).agentcli_memory_chars == 960_000
    assert GlobalSettings.from_dict({"agentcli_memory_chars": -5}).agentcli_memory_chars == 0
    assert GlobalSettings.from_dict({"agentcli_memory_chars": "nope"}).agentcli_memory_chars == 200_000
    assert GlobalSettings.from_dict({}).agentcli_memory_chars == 200_000
    # The retired line count is not read as characters.
    assert GlobalSettings.from_dict({"agentcli_scrollback_lines": 300}).agentcli_memory_chars == 200_000
    # round-trips through to_dict
    assert GlobalSettings(agentcli_memory_chars=1200).to_dict()["agentcli_memory_chars"] == 1200


def test_clip_display_caps_long_tool_results():
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_TOOL_RESULT_MAX_CHARS

    short = "small result"
    assert agent_turn._clip_display(short) == short
    big = "x" * (AGENT_CHAT_TOOL_RESULT_MAX_CHARS + 500)
    clipped = agent_turn._clip_display(big)
    assert len(clipped) < len(big)
    assert "truncated" in clipped


# --------------------------------------------------------------------------- #
# Secrets store
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_secret_store_initialization_is_shared_across_concurrent_callers(hass):
    hass.data.pop("_phoenix_agentcli_store", None)
    hass.data.pop("_phoenix_agentcli_store_lock", None)
    store = llm_accounts.AgentCliStore(AsyncMock())
    entered = asyncio.Event()
    release = asyncio.Event()

    async def create_once(_hass):
        entered.set()
        await release.wait()
        return store

    with patch.object(llm_accounts.AgentCliStore, "async_create", side_effect=create_once) as create:
        first = asyncio.create_task(llm_accounts._get_secret_store(hass))
        await entered.wait()
        second = asyncio.create_task(llm_accounts._get_secret_store(hass))
        release.set()
        one, two = await asyncio.gather(first, second)

    assert one is store and two is store
    create.assert_awaited_once_with(hass)


@pytest.mark.asyncio
async def test_secret_store_serializes_concurrent_mutations():
    snapshots: list[set[str]] = []
    first_save_entered = asyncio.Event()
    release_first_save = asyncio.Event()

    class SavingStore:
        async def async_save(self, payload):
            snapshots.append(set(payload["instances"]))
            if len(snapshots) == 1:
                first_save_entered.set()
                await release_first_save.wait()

    store = llm_accounts.AgentCliStore(SavingStore())
    first = asyncio.create_task(store.add("claude", {"api_key": "key-one"}))
    await first_save_entered.wait()
    second = asyncio.create_task(store.add("openrouter", {"api_key": "key-two"}))
    await asyncio.sleep(0)

    assert len(snapshots) == 1
    release_first_save.set()
    await asyncio.gather(first, second)

    assert len(store.list_instances()) == 2
    assert [len(snapshot) for snapshot in snapshots] == [1, 2]

@pytest.mark.asyncio
async def test_secret_store_instances(hass):
    store = llm_accounts.AgentCliStore(AsyncMock())
    c1 = await store.add("claude", {"api_key": "sk-secretw5c4", "model": "claude-opus-4-8"})
    c2 = await store.add("claude", {"api_key": "sk-otherq9r8", "model": "claude-opus-4-8"})
    o1 = await store.add("ollama", {"base_url": "http://192.168.1.44:11434"})

    listed = store.list_instances()
    names = {i["name"] for i in listed}
    # Two Anthropic accounts get discriminators; the single Ollama stays plain.
    assert f"Anthropic ({c1[:8]})" in names and f"Anthropic ({c2[:8]})" in names
    assert "w5c4" not in json.dumps(listed) and "q9r8" not in json.dumps(listed)
    assert "Ollama (local)" in names
    # The list never leaks a key.
    assert "api_key" not in json.dumps(listed)
    assert "sk-" not in json.dumps(listed)

    # resolve returns a usable config (with the key, server-side only)
    cfg = store.resolve(c1, model_override="claude-opus-4-7")
    assert cfg.api_key == "sk-secretw5c4" and cfg.model == "claude-opus-4-7" and cfg.kind == "claude"
    assert store.resolve("nope") is None  # unknown instance
    # Ollama added with only a base URL (no model yet) still resolves.
    ollama = store.resolve(o1)
    assert ollama is not None and ollama.base_url == "http://192.168.1.44:11434"
    assert ollama.api_key is None and ollama.model == ""

    await store.delete(c2)
    assert store.resolve(c2) is None
    # With one Anthropic account left, its name drops the discriminator.
    remaining = {i["name"] for i in store.list_instances()}
    assert "Anthropic" in remaining


@pytest.mark.asyncio
async def test_secret_store_rejects_duplicate_provider_identity():
    store = llm_accounts.AgentCliStore(AsyncMock())
    await store.add("ollama", {"base_url": "HTTP://LOCALHOST:11434/", "model": "one"})

    with pytest.raises(llm_accounts.DuplicateProviderError):
        await store.add("ollama", {"base_url": "http://localhost:11434", "model": "two"})

    # Different endpoints are legitimate separate Ollama accounts.
    await store.add("ollama", {"base_url": "http://other-host:11434", "model": "one"})

    await store.add("openrouter", {"api_key": "same-key", "model": "one"})
    with pytest.raises(llm_accounts.DuplicateProviderError):
        await store.add("openrouter", {"api_key": "same-key", "model": "two"})
    await store.add("openrouter", {"api_key": "different-key", "model": "one"})

    await store.add("zai", {"api_key": "zai-key", "endpoint_id": "standard"})
    await store.add("zai", {"api_key": "zai-key", "endpoint_id": "coding"})
    with pytest.raises(llm_accounts.DuplicateProviderError):
        await store.add("zai", {"api_key": "zai-key", "endpoint_id": "standard"})

    await store.add("qwen", {
        "api_key": "qwen-key", "base_url": "https://workspace.example/v1/",
    })
    with pytest.raises(llm_accounts.DuplicateProviderError):
        await store.add("qwen", {
            "api_key": "qwen-key", "base_url": "https://WORKSPACE.example/v1",
        })
    await store.add("qwen", {
        "api_key": "qwen-key", "base_url": "https://other.example/v1",
    })


@pytest.mark.asyncio
async def test_secret_store_wipe_clears_all_accounts(hass):
    class _FakeHAStore:
        def __init__(self, *a, **k):
            self.saved = None
        async def async_load(self):
            return {}
        async def async_save(self, d):
            self.saved = d

    with patch("custom_components.phoenix_mcp.llm.accounts.DurableStore", _FakeHAStore):
        store = await llm_accounts.AgentCliStore.async_create(hass)
    await store.add("claude", {"api_key": "sk-secretwipe", "model": "claude-opus-4-8"})
    await store.add("ollama", {"base_url": "http://192.168.1.44:11434"})
    decisions = [await store.add(kind, {"api_key": f"wipe-{kind}-key", "model": "decision-model"})
                 for kind in ("typesafe",)]
    assert all(store.get(account) is not None for account in decisions)
    assert len(store.list_instances()) == 3

    await store.async_wipe()

    assert store.list_instances() == []
    assert all(store.get(account) is None for account in decisions)
    # The emptied set is persisted, so the on-disk key is gone too.
    assert store._store.saved == {"instances": {}}


@pytest.mark.asyncio
async def test_wipe_agentcli_secrets_helper(hass):
    store = llm_accounts.AgentCliStore(AsyncMock())
    await store.add("claude", {"api_key": "sk-secretwipe2", "model": "claude-opus-4-8"})
    with patch_readers(
        "custom_components.phoenix_mcp.llm.accounts._get_secret_store",
        new=AsyncMock(return_value=store),
    ):
        await llm_accounts.async_wipe_agentcli_secrets(hass)
    assert store.list_instances() == []


# --------------------------------------------------------------------------- #
# The agent loop
# --------------------------------------------------------------------------- #

class _ScriptedProvider:
    """A provider whose turns are pre-scripted normalized-event lists."""

    def __init__(self, turns: list[list[dict]]) -> None:
        self.turns = turns
        self.i = 0
        self.system_prompts: list[str] = []
        self.sent_messages: list[list[dict]] = []
        self.tool_catalogs: list[list[dict]] = []

    def format_tools(self, tools):
        return tools

    def append_assistant(self, messages, msg):
        messages.append(msg)

    def append_tool_results(self, messages, results):
        messages.append({"role": "user", "tool_results": results})

    async def stream_turn(self, session, *, system_prompt, messages, tools, options):
        self.system_prompts.append(system_prompt)
        self.sent_messages.append(copy.deepcopy(messages))
        self.tool_catalogs.append(tools)
        turn = self.turns[self.i]
        self.i += 1
        for ev in turn:
            yield ev


def _done(stop_reason: str) -> dict:
    return {"type": llm_base.EV_DONE, "stop_reason": stop_reason,
            "assistant_msg": {"role": "assistant", "content": []}}


def _loop_data():
    """A MagicMock PhoenixData that passes _current_dispatch_access_key: not shutting down,
    kill switch off, and a live valid access key, so dispatches proceed."""
    data = MagicMock()
    data.agent_recovery = AgentRecovery()
    data.shutting_down = False
    data.store.get_settings.return_value = GlobalSettings()
    live = MagicMock(id="tid")
    live.is_valid.return_value = True
    data.store.get_access_key_by_id.return_value = live
    return data


@pytest.mark.parametrize(("style", "phrase"), [
    ("direct", "matter-of-fact"),
    ("warm", "first person"),
    ("calm_guide", "number the steps"),
    ("lively", "playful remark"),
    ("technical", "precise terminology"),
    ("explanatory", "How this worked:"),
    ("sarcastic", "lay the sarcasm on thick"),
    ("caveman", "cartoon caveman"),
    ("pirate", "storybook pirate"),
    ("butler", "English butler"),
    ("shakespearean", "Early Modern English"),
    ("drama_queen", "soap opera twist"),
    ("grumpy_teenager", "put-upon teenager"),
    ("nature_documentary", "wildlife documentary"),
    ("starship_computer", "onboard computer"),
    ("noir_detective", "film noir"),
])
@pytest.mark.parametrize(("detail", "detail_phrase"), [
    ("concise", "at most three short sentences"),
    ("balanced", "short paragraph"),
    ("detailed", "tradeoffs, and caveats"),
])
def test_conversation_behavior_prompt_presets_preserve_invariants(
    style, phrase, detail, detail_phrase,
):
    prompt = agent_turn._conversation_behavior_prompt(style, detail)
    assert phrase in prompt
    assert detail_phrase in prompt
    assert "never change tools, tool arguments" in prompt
    assert "Explicit operator tone or detail instructions override" in prompt
    assert "Suspend humor, sarcasm, and character voices only" in prompt
    assert "keep it through the whole reply" in prompt
    assert "keep negations, numbers, units, names" in prompt
    assert "even when earlier assistant messages used different" in prompt
    assert agent_turn._HOME_FOCUS_INSTRUCTION not in prompt


def test_every_stored_style_has_its_own_instruction():
    assert set(agent_turn._STYLE_INSTRUCTIONS) == set(CONVERSATION_STYLES)
    assert len(set(agent_turn._STYLE_INSTRUCTIONS.values())) == len(CONVERSATION_STYLES)
    for style, text in agent_turn._STYLE_INSTRUCTIONS.items():
        assert "Example:" in text
        assert ("for English replies only" in text) == (style in ENGLISH_ONLY_CONVERSATION_STYLES)


@pytest.mark.parametrize("style", sorted(ENGLISH_ONLY_CONVERSATION_STYLES))
def test_character_style_becomes_direct_when_the_language_is_known_not_english(style):
    direct = agent_turn._conversation_behavior_prompt("direct", "concise")
    assert agent_turn._conversation_behavior_prompt(style, "concise", language="de") == direct
    assert agent_turn._conversation_behavior_prompt(style, "concise", language="zh-Hans") == direct
    kept = agent_turn._conversation_behavior_prompt(style, "concise", language="en-GB")
    assert kept != direct and "for English replies only" in kept
    # Agent Chat does not know the reply language, so the model gets the condition.
    assert agent_turn._conversation_behavior_prompt(style, "concise") == kept


def test_known_language_leaves_the_other_styles_alone():
    for style in set(CONVERSATION_STYLES) - ENGLISH_ONLY_CONVERSATION_STYLES:
        assert (agent_turn._conversation_behavior_prompt(style, "balanced", language="fr")
                == agent_turn._conversation_behavior_prompt(style, "balanced"))


def test_explanatory_finishes_the_task_instead_of_handing_it_over():
    prompt = agent_turn._conversation_behavior_prompt("explanatory", "concise")
    assert "do the whole task yourself" in prompt
    assert "Never hand part of the task to the user" in prompt
    assert "even at the concise detail level" in prompt


def test_direct_concise_prompt_has_concrete_prose_guardrails():
    prompt = agent_turn._conversation_behavior_prompt("direct", "concise")
    assert "Do not add praise, encouragement, conversational preambles" in prompt
    assert "three short steps or bullets" in prompt
    assert "Do not add background, a full general workflow" in prompt


def test_agentcli_addendum_stops_on_a_contradicted_home_premise():
    prompt = agent_turn._AGENT_CHAT_ADDENDUM
    assert "narrowly filtered name-and-domain search" in prompt
    assert "stop the broad investigation" in prompt
    assert "ask one focused clarifying question" in prompt
    assert "Do not substitute a merely related entity" in prompt
    assert "Treat correlation as a lead, never as a cause" in prompt


def test_agentcli_inventory_result_repeats_resource_mismatch_guard_for_model_only():
    original = '{"count": 80, "automations": []}'
    guided = agent_turn._agentcli_add_resource_match_guidance(
        "list_automations", {}, original,
    )
    assert guided.startswith(original)
    assert "stop now" in guided
    assert "Do not substitute a related entry" in guided


def test_agentcli_zero_match_search_repeats_guard_but_positive_result_does_not():
    empty = '{"count": 0, "truncated": false, "entities": []}'
    guided = agent_turn._agentcli_add_resource_match_guidance(
        "search_entities", {"query": "heating", "domain": "automation"}, empty,
    )
    assert "filtered discovery found no matching entity" in guided
    positive = '{"count": 1, "entities": [{"entity_id": "automation.heating"}]}'
    assert agent_turn._agentcli_add_resource_match_guidance(
        "search_entities", {"query": "heating"}, positive,
    ) == positive


def test_agentcli_resource_match_guard_is_not_added_to_unrelated_tool_results():
    original = '{"entries": []}'
    assert agent_turn._agentcli_add_resource_match_guidance(
        "get_logbook", {}, original,
    ) == original


def test_conversation_behavior_prompt_includes_exact_home_focus_contract():
    prompt = agent_turn._conversation_behavior_prompt(
        "direct", "concise", home_focused=True,
    )
    assert agent_turn._HOME_FOCUS_INSTRUCTION in prompt
    assert "must not answer, solve, summarize" in prompt
    assert "short, easy, harmless, or already known" in prompt


def test_home_focus_marker_protocol_is_a_final_output_contract():
    contract = agent_turn._home_focus_output_contract(True)
    assert agent_turn._HOME_FOCUS_REFUSAL_MARKER in contract
    assert "first characters" in contract
    assert "do not omit" in contract.lower()
    assert agent_turn._home_focus_output_contract(False) == ""


@pytest.mark.parametrize("assistant_msg", [
    {"role": "assistant", "content": "PHXFOCUS: No."},
    {"role": "assistant", "content": [
        {"type": "text", "text": "PHXFOCUS: No."},
    ]},
    {"role": "assistant", "content": [
        {"type": "text", "text": "PHXFOCUS: No.", "extra": "mistral"},
    ]},
])
def test_focus_marker_strips_from_provider_message_shapes(assistant_msg):
    cleaned, declined = agent_turn._strip_focus_marker_message(assistant_msg)
    assert declined is True
    assert agent_turn._HOME_FOCUS_REFUSAL_MARKER not in json.dumps(cleaned)
    assert "No." in json.dumps(cleaned)


@pytest.mark.parametrize("ending", ["", "  ", "\n"])
def test_focus_prefix_buffer_never_exposes_a_marker_only_stream(ending):
    focus = agent_turn._FocusPrefixBuffer(enabled=True)
    assert focus.feed(agent_turn._HOME_FOCUS_REFUSAL_MARKER + ending) == ""
    assert focus.finish() == ""
    assert focus.declined is True


@pytest.mark.parametrize("chunks", [
    # Gemini's compatibility stream sends whole sentences, so the marker and
    # the refusal arrive together in one chunk far longer than the marker.
    ["PHXFOCUS:This conversation is in Home-focused mode, so I can only assist with operating your home."],
    ["\n" * 80 + "PHXFOCUS: No, that is outside this home.", " More text."],
    ["PHX", "FOCUS:" + "x" * 200],
    ["PHXFOCUS:", "  ", "Outside this home."],
])
def test_focus_prefix_buffer_strips_a_marker_in_a_long_first_chunk(chunks):
    focus = agent_turn._FocusPrefixBuffer(enabled=True)
    visible = "".join(focus.feed(chunk) for chunk in chunks) + focus.finish()
    assert focus.declined is True
    assert agent_turn._HOME_FOCUS_REFUSAL_MARKER not in visible
    assert visible.strip()


def test_focus_prefix_buffer_releases_ordinary_text_unchanged():
    long_text = "Your porch light is on and the back door is locked. " * 3
    for chunks in ([long_text], ["Your", " porch light is on."], [" " * 100, "Hello"]):
        focus = agent_turn._FocusPrefixBuffer(enabled=True)
        visible = "".join(focus.feed(chunk) for chunk in chunks) + focus.finish()
        assert visible == "".join(chunks)
        assert focus.declined is False


@pytest.mark.asyncio
async def test_focus_marker_split_chunks_is_hidden_signaled_and_not_persisted(hass):
    marker = agent_turn._HOME_FOCUS_REFUSAL_MARKER
    assistant = {"role": "assistant", "content": marker + " This is Home-focused."}
    provider = _ScriptedProvider([[
        {"type": llm_base.EV_TEXT, "text": "  " + marker[:12]},
        {"type": llm_base.EV_TEXT, "text": marker[12:] + " This is "},
        {"type": llm_base.EV_TEXT, "text": "Home-focused."},
        {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": assistant},
    ]])
    events: list[tuple[str, dict]] = []

    async def emit(name, payload):
        events.append((name, payload))

    access_key = MagicMock(id="tid")
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        messages = await async_run_agent_turn(
            hass=hass, data=_loop_data(), access_key=access_key, provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "sort this"}],
            options={}, client_ip="agentcli", base_url="http://h", emit=emit,
            cancel=asyncio.Event(), home_focused=True,
        )

    assert [name for name, _ in events].count("focus_declined") == 1
    visible = "".join(payload["text"] for name, payload in events
                      if name == "assistant_delta")
    assert visible == "This is Home-focused."
    assert marker not in json.dumps(messages)
    assert messages[-1]["content"] == "This is Home-focused."
    prompt = provider.system_prompts[0]
    assert prompt.rfind(marker) > prompt.rfind("interactive chat")


@pytest.mark.parametrize(("zone", "offset_hours", "offset_label"), [
    ("Asia/Bangkok", 7, "UTC+07:00"),
    ("America/New_York", -4, "UTC-04:00"),
])
@pytest.mark.asyncio
async def test_run_agent_turn_uses_home_assistant_timezone_silently(
    hass, freezer, zone, offset_hours, offset_label,
):
    """UTC entity timestamps must be interpreted in the HA-configured zone."""
    provider = _ScriptedProvider([[_done("end_turn")]])
    data = _loop_data()
    await hass.config.async_set_time_zone(zone)
    local_now = datetime(
        2026, 8, 13, 11, 26, tzinfo=timezone(timedelta(hours=offset_hours)),
    )

    catalog = [{"name": "GetDateTime"}, {"name": "get_logbook"}]
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=catalog), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        freezer.move_to(local_now)
        stored = await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "What happened?"}], options={},
            client_ip="agentcli", base_url="http://h", emit=AsyncMock(), cancel=asyncio.Event(),
        )

    prompt = provider.system_prompts[0]
    assert "preserve their canonical timestamps" in prompt
    assert "authoritative companion fields" in prompt
    assert "Use the _local value" in prompt
    assert "without a timezone suffix" in prompt
    assert "State dates and times matter-of-factly" in prompt
    assert [tool["name"] for tool in provider.tool_catalogs[0]] == ["get_logbook"]
    # The clock changes every turn, so it stays out of the cached system prompt
    # and rides on the operator's message in the request copy only.
    assert "2026-08-13 11:26" not in prompt and agent_turn._TIME_CONTEXT_LEAD not in prompt
    sent = provider.sent_messages[0][-1]["content"]
    assert sent.startswith("What happened?" + agent_turn._TIME_CONTEXT_LEAD)
    assert zone in sent and offset_label in sent and "2026-08-13 11:26" in sent
    assert stored[0] == {"role": "user", "content": "What happened?"}


def test_agentcli_adds_local_companions_without_changing_canonical_timestamps():
    payload = {
        "filters": {
            "start_time": "2026-08-13T22:00:00+00:00",
            "end_time": "2026-08-13T23:00:00+00:00",
        },
        "entries": [{"when": 1786659257.0, "name": "Bedroom AC"}],
    }

    augmented = json.loads(agent_turn._agentcli_add_local_time_fields(
        "get_logbook", json.dumps(payload), timezone(timedelta(hours=7)),
    ))

    assert augmented["filters"]["start_time"] == "2026-08-13T22:00:00+00:00"
    assert augmented["filters"]["end_time"] == "2026-08-13T23:00:00+00:00"
    assert augmented["filters"]["start_time_local"] == "2026-08-14T05:00:00+07:00"
    assert augmented["filters"]["end_time_local"] == "2026-08-14T06:00:00+07:00"
    assert augmented["entries"][0]["when"] == 1786659257.0
    assert augmented["entries"][0]["when_local"] == "2026-08-14T05:14:17+07:00"

    history = json.loads(agent_turn._agentcli_add_local_time_fields(
        "get_history",
        '{"requested_range":{"start":"2026-08-13T22:00:00+00:00"},'
        '"next_cursor":"2026-08-13T22:30:00+00:00"}',
        timezone(timedelta(hours=7)),
    ))
    # Cursors are protocol values that the model must be able to echo unchanged.
    assert history["requested_range"]["start"] == "2026-08-13T22:00:00+00:00"
    assert history["requested_range"]["start_local"] == "2026-08-14T05:00:00+07:00"
    assert history["next_cursor"] == "2026-08-13T22:30:00+00:00"
    assert "next_cursor_local" not in history


def test_agentcli_leaves_non_temporal_tool_results_unchanged():
    text = '{"timestamp":"2026-08-13T22:14:17+00:00"}'

    assert agent_turn._agentcli_add_local_time_fields(
        "read_config", text, timezone(timedelta(hours=7)),
    ) == text


@pytest.mark.parametrize(("tool", "first", "second"), [
    ("get_logbook", "start_time", "end_time"),
    ("get_history", "start_time", "end_time"),
    ("get_statistics", "start_time", "end_time"),
    ("compare_states", "t1", "t2"),
    ("get_logs", "since", "until"),
    ("get_phoenix_diagnostics", "since", "until"),
])
def test_agentcli_passes_wall_times_and_rejects_shifted_ones(tool, first, second):
    # Every listed tool reads a wall time as HA local time itself, so Agent Chat
    # passes it unchanged and refuses only an offset the model invented.
    local_tz = timezone(timedelta(hours=7))

    assert agent_turn._agentcli_time_arg_error(
        tool, {first: "2026-08-14T05:00:00", second: "2h"}, local_tz,
    ) is None
    error = agent_turn._agentcli_time_arg_error(tool, {first: "2026-08-13T22:00:00Z"}, local_tz)
    assert "without a timezone suffix" in str(error)

    # A _local value sent back is already in the home zone: the exact instant.
    echoed = {first: "2026-08-14T05:14:17.250000+07:00", second: "2026-08-14T06:00:00+07:00"}
    assert agent_turn._agentcli_time_arg_error(tool, echoed, local_tz) is None


def test_agentcli_accepts_the_home_offset_of_each_instant_across_daylight_saving():
    from zoneinfo import ZoneInfo

    local_tz = ZoneInfo("America/Los_Angeles")
    for value, accepted in (("2026-07-01T05:00:00-07:00", True), ("2026-01-01T05:00:00-08:00", True),
                            ("2026-07-01T05:00:00-08:00", False), ("2026-01-01T05:00:00-07:00", False)):
        error = agent_turn._agentcli_time_arg_error("get_logbook", {"start_time": value}, local_tz)
        assert (error is None) is accepted, value


def test_agentcli_states_the_logbook_resume_time_locally_so_it_can_be_sent_back():
    local_tz = timezone(timedelta(hours=7))
    text = json.dumps({"entries": [], "older_end_time": "2026-08-13T22:14:17.250000+00:00"})
    augmented = json.loads(agent_turn._agentcli_add_local_time_fields("get_logbook", text, local_tz))
    assert augmented["older_end_time"] == "2026-08-14T05:14:17.250000+07:00"
    assert "older_end_time_local" not in augmented
    assert agent_turn._agentcli_time_arg_error(
        "get_logbook", {"end_time": augmented["older_end_time"]}, local_tz,
    ) is None


def test_every_absolute_time_a_read_takes_follows_the_agent_chat_wall_time_rule():
    """A new read tool time parameter must join the table or be named here with its reason."""
    from tests.runtime_fixtures import all_tool_defs as _all_defs

    # Calendar reads already take a naive time as local and keep the offsets events carry.
    exempt = {("get_calendar_events", "start_time"), ("get_calendar_events", "end_time")}
    taken = set()
    for definition in _all_defs():
        if not (definition.get("annotations") or {}).get("readOnlyHint"):
            continue
        for name, schema in (definition["inputSchema"].get("properties") or {}).items():
            description = schema.get("description", "") if isinstance(schema, dict) else ""
            if "ISO" in description and "next_cursor" not in description:
                taken.add((definition["name"], name))
    covered = {(tool, field) for tool, fields in agent_turn._AGENT_CHAT_LOCAL_QUERY_FIELDS.items() for field in fields}
    assert taken - exempt == covered
    prompt = agent_turn._agentcli_time_guidance()
    assert all(tool in prompt for tool in agent_turn._AGENT_CHAT_LOCAL_QUERY_FIELDS)


def test_agentcli_adds_local_companions_to_log_occurrences():
    text = json.dumps({"source": {"latest_occurred": "2026-08-13T22:14:17+00:00", "read_at": "2026-08-13T23:00:00+00:00"},
                       "filters": {"since": "2026-08-13T21:00:00+00:00"},
                       "entries": [{"first_occurred": "2026-08-13T22:00:00+00:00"}]})
    for tool in ("get_logs", "get_phoenix_diagnostics"):
        augmented = json.loads(agent_turn._agentcli_add_local_time_fields(tool, text, timezone(timedelta(hours=7))))
        assert augmented["source"]["latest_occurred"] == "2026-08-13T22:14:17+00:00"
        assert augmented["source"]["latest_occurred_local"] == "2026-08-14T05:14:17+07:00"
        assert augmented["source"]["read_at_local"] == "2026-08-14T06:00:00+07:00"
        assert augmented["filters"]["since_local"] == "2026-08-14T04:00:00+07:00"
        assert augmented["entries"][0]["first_occurred_local"] == "2026-08-14T05:00:00+07:00"


@pytest.mark.asyncio
async def test_run_agent_turn_read_tool(hass):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {"entity_id": "light.x"}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "It is on."}, _done("end_turn")],
    ])
    data = _loop_data()
    tool_result = {"content": [{"type": "text", "text": "on"}]}
    fake_dispatch = AsyncMock(return_value=({"result": tool_result}, "m", "r", "allowed"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    names = [n for n, _ in events]
    assert "tool_call" in names and "tool_result" in names
    assert names[-1] == "done"
    tr = next(p for n, p in events if n == "tool_result")
    assert tr["is_error"] is False and tr["summary"] == "on"
    fake_dispatch.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_next_turn_resends_earlier_history_unchanged(hass, freezer):
    """A prompt cache is a prefix: the time note must not alter history a later turn re-sends."""
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {"entity_id": "light.x"}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "It is on."}, _done("end_turn")],
        [{"type": llm_base.EV_TEXT, "text": "Yes."}, _done("end_turn")],
    ])
    data = _loop_data()
    fake_dispatch = AsyncMock(return_value=({"result": {"content": [{"type": "text", "text": "on"}]}}, "m", "r", "allowed"))
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 8, 13, 11, 26, tzinfo=timezone.utc))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        messages = [{"role": "user", "content": "Is the light on?"}]
        for text in (None, "Still?"):
            if text is not None:
                freezer.tick(timedelta(minutes=1))
                messages = [*messages, {"role": "user", "content": text}]
            messages = await async_run_agent_turn(
                hass=hass, data=data, access_key=MagicMock(), provider=provider,
                session=MagicMock(), messages=messages, options={}, client_ip="agentcli",
                base_url="http://h", emit=AsyncMock(), cancel=asyncio.Event(),
            )

    first, second, third = provider.sent_messages
    # Every round of a turn carries the same note on the same message.
    assert first[0]["content"] == second[0]["content"] != "Is the light on?"
    assert "11:26" in first[0]["content"]
    # The next turn re-sends the stored history byte for byte and stamps only its own message.
    assert third[:-1] == messages[:4] and third[0] == {"role": "user", "content": "Is the light on?"}
    assert third[-1]["content"].startswith("Still?" + agent_turn._TIME_CONTEXT_LEAD) and "11:27" in third[-1]["content"]
    assert len(set(provider.system_prompts)) == 1
    assert all(agent_turn._TIME_CONTEXT_LEAD not in json.dumps(message) for message in messages)


def test_the_time_note_skips_tool_results_and_joins_block_content():
    tool_results = {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": "on"}]}
    image = {"role": "user", "content": [{"type": "image", "source": {}}, {"type": "text", "text": "What is this?"}]}
    messages = [image, {"role": "assistant", "content": [{"type": "tool_use", "id": "t1"}]}, tool_results]
    assert llm_base._operator_message_index(messages) == 0
    assert llm_base._operator_message_index([tool_results]) is None
    stamped = agent_turn._with_time_context(messages, 0, agent_turn._TIME_CONTEXT_LEAD + "UTC (UTC).]")
    assert stamped[0]["content"][:2] == image["content"]
    assert stamped[0]["content"][2] == {"type": "text", "text": agent_turn._TIME_CONTEXT_LEAD.lstrip("\n") + "UTC (UTC).]"}
    assert stamped[1:] == messages[1:] and len(image["content"]) == 2


@pytest.mark.asyncio
async def test_run_agent_turn_adds_logbook_local_companions_before_model_sees_it(hass, freezer):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_logbook", "input": {
            "start_time": "2026-08-14T05:00:00",
            "end_time": "2026-08-14T06:00:00",
        }},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "The AC turned off at 05:14."},
         _done("end_turn")],
    ])
    data = _loop_data()
    wire_text = json.dumps({
        "filters": {
            "start_time": "2026-08-13T22:00:00+00:00",
            "end_time": "2026-08-13T23:00:00+00:00",
        },
        "entries": [{"when": 1786659257.0, "name": "Bedroom AC"}],
    })
    fake_dispatch = AsyncMock(return_value=(
        {"result": {"content": [{"type": "text", "text": wire_text}]}},
        "m", "r", "allowed",
    ))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    await hass.config.async_set_time_zone("Asia/Bangkok")
    freezer.move_to(datetime(2026, 8, 14, 11, 26, tzinfo=timezone(timedelta(hours=7))))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        messages = await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    model_result = next(
        result["result_text"]
        for message in messages if "tool_results" in message
        for result in message["tool_results"]
    )
    panel_result = next(payload["summary"] for name, payload in events if name == "tool_result")
    for result_text in (model_result, panel_result):
        assert '"when":1786659257.0' in result_text
        assert '"when_local":"2026-08-14T05:14:17+07:00"' in result_text
    # The wall time reaches the tool unchanged; the tool reads it as HA local time.
    dispatch_params = fake_dispatch.await_args.args[2]
    assert dispatch_params["arguments"]["start_time"] == "2026-08-14T05:00:00"
    assert dispatch_params["arguments"]["end_time"] == "2026-08-14T06:00:00"


@pytest.mark.asyncio
async def test_run_agent_turn_repeated_rejections_stay_iteration_friendly(hass):
    # Reject-with-reason is the operator STEERING the next proposal; iterating
    # through several rejections is the normal card-building workflow. A
    # stricter contract (forbid variations, hard "stop proposing" escalation on
    # the second rejection) makes models pedantic, give up, or side-step the tools
    # (dumping raw data into chat, building an HTML chart instead). Every
    # rejection's feedback must present the reason as direction, and no rejection
    # count may escalate to a stop order.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "add_dashboard_card", "input": {}},
         _done("tool_use")],
        [{"type": llm_base.EV_TOOL, "id": "tu2", "name": "add_dashboard_card", "input": {}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Here is the revised card."}, _done("end_turn")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/x"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    rejected_record = MagicMock(status=STATUS_REJECTED, diff=None, result=None,
                                closure_reason="only two lines, average the sensors")

    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": rejected_record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=rejected_record):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        ))
        for index in range(2):
            await _until(lambda: _announced(events) > index)
            hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "ap1"})
        messages = await task

    results = [m["tool_results"] for m in messages if isinstance(m, dict) and "tool_results" in m]
    assert len(results) == 2
    for res in results:
        text = res[0]["result_text"]
        assert "only two lines, average the sensors" in text
        assert "direction for what to do next" in text
        assert "Stop proposing" not in text
        assert "declined" not in text


@pytest.mark.parametrize("reason", ["only remove the lamp", "only remove the lamp.", "why the id?", "只删除灯。"])
def test_resolved_result_modification_ends_its_sentence_once(reason):
    from types import SimpleNamespace
    out = agent_turn._resolved_result("rejected", None, SimpleNamespace(closure_reason=reason, result=None))
    message = json.loads(out["content"][0]["text"])["message"]
    assert "the operator asked for a modification" in message
    assert ".." not in message and "?." not in message and "。." not in message


def test_resolved_result_reasonless_rejection_asks_instead_of_retrying():
    from types import SimpleNamespace
    out = agent_turn._resolved_result(
        "rejected", None, SimpleNamespace(closure_reason=None, result=None))
    body = json.loads(out["content"][0]["text"])
    assert body["status"] == "rejected"
    assert "no reason given" in body["message"]
    assert "ask the operator" in body["message"]


@pytest.mark.asyncio
async def test_run_agent_turn_emits_turn_cumulative_usage(hass):
    # EV_USAGE is replace-semantics per model call; the loop folds finished
    # calls and emits SSE "usage" with turn-cumulative totals plus the newest
    # call's input tokens as the context size.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_USAGE, "input_tokens": 1000, "output_tokens": 5},
         {"type": llm_base.EV_USAGE, "input_tokens": 1000, "output_tokens": 50},
         {"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {}},
         _done("tool_use")],
        [{"type": llm_base.EV_USAGE, "input_tokens": 1600, "output_tokens": 30},
         {"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    data = _loop_data()
    ok_result = {"content": [{"type": "text", "text": "on"}]}
    fake_dispatch = AsyncMock(return_value=({"result": ok_result}, "m", "r", "allowed"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    usage = [p for n, p in events if n == "usage"]
    none = {"cache_read_tokens": 0, "cache_write_tokens": 0}
    assert usage[0] == {"input_tokens": 1000, "output_tokens": 5, "context_tokens": 1000, **none}
    assert usage[1] == {"input_tokens": 1000, "output_tokens": 50, "context_tokens": 1000, **none}
    # Second call: prior call folded (1000 in / 50 out) + new call's report.
    assert usage[2] == {"input_tokens": 2600, "output_tokens": 80, "context_tokens": 1600, **none}


@pytest.mark.asyncio
def _announced(events: list) -> int:
    """How many approvals the turn has announced to the chat so far."""
    return sum(1 for name, _ in events if name == "approval_required")


async def _until(condition, timeout: float = 5.0) -> None:
    """Yield to the event loop until ``condition()`` holds, instead of guessing a delay."""
    async with asyncio.timeout(timeout):
        while not condition():
            await asyncio.sleep(0)


async def test_a_decision_made_while_the_turn_announces_it_is_not_missed(hass):
    """The resolution fires during emit("approval_required"), before the wait listens."""
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    record = MagicMock(status=STATUS_APPROVED, diff=None,
                       result={"tool_result": {"content": [{"type": "text", "text": "applied"}], "isError": False}})
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))
        if name == "approval_required":
            hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "ap1"})
            await asyncio.sleep(0)

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn.AGENT_CHAT_APPROVAL_WAIT_SECONDS", 3600), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1", "expires_at": None, "record": record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record):
        async with asyncio.timeout(5):
            await async_run_agent_turn(
                hass=hass, data=data, access_key=MagicMock(), provider=provider,
                session=MagicMock(), messages=[], options={}, client_ip="agentcli",
                base_url="http://h", emit=emit, cancel=asyncio.Event(),
            )

    resolved = next(p for n, p in events if n == "approval_resolved")
    assert resolved["status"] == STATUS_APPROVED



async def test_a_health_plan_fix_is_queued_and_the_turn_carries_on(hass):
    """A fix that belongs to a Health plan never blocks the turn, and its approval is left pending."""
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "edit_automation", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Both fixes are queued."}, _done("end_turn")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    record = MagicMock(status="pending", diff={"kind": "yaml_diff"}, plan_id="plan_abc")
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    cancel = AsyncMock()
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1", "expires_at": None, "record": record,
        }), \
        patch("custom_components.phoenix_mcp.agent_turn._cancel_agent_approval", cancel):
        async with asyncio.timeout(5):
            await async_run_agent_turn(
                hass=hass, data=data, access_key=MagicMock(), provider=provider,
                session=MagicMock(), messages=[], options={}, client_ip="agentcli",
                base_url="http://h", emit=emit, cancel=asyncio.Event(),
            )

    required = next(p for n, p in events if n == "approval_required")
    assert required["plan_id"] == "plan_abc"
    assert "approval_resolved" not in [n for n, _ in events]
    cancel.assert_not_awaited()
    assert provider.i == 2  # the model was answered at once and finished its turn
    result = next(p for n, p in events if n == "tool_result")
    assert (result["is_error"], result["summary"].startswith("Queued with the Health plan")) == (False, True)

@pytest.mark.parametrize("approval_status", [STATUS_APPROVED, STATUS_FAILED])
async def test_run_agent_turn_inline_approval_resume(hass, approval_status):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))

    approved_record = MagicMock(status=approval_status, diff=None,
                                result={"tool_result": {"content": [{"type": "text", "text": "applied"}],
                                                        "isError": approval_status == STATUS_FAILED}})

    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": approved_record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=approved_record):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        ))
        # Once the turn announces the approval, fire the resolution event.
        await _until(lambda: _announced(events))
        hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "ap1"})
        await task

    names = [n for n, _ in events]
    assert "approval_required" in names
    assert "approval_resolved" in names
    if approval_status == STATUS_FAILED:
        assert provider.i == 1
        assert data.agent_recovery.blocks("tid")
        assert any(n == "error" and p["code"] == "outcome_unknown" for n, p in events)
        # The returned conversation still answers the call, so the next turn
        # is accepted by the provider once the barrier is reviewed.
        returned = next(p["messages"] for n, p in events if n == "messages")
        assert returned[-1]["tool_results"] == [{
            "tool_use_id": "tu1", "tool_name": "call_service",
            "result_text": agent_turn._UNKNOWN_OUTCOME_RESULT, "is_error": True,
        }]
        return
    # The executed result flows back to the transcript as the tool_result summary,
    # with the operator-accepted note appended so the model treats the approved
    # change as settled instead of iterating on it.
    tr = next(p for n, p in events if n == "tool_result")
    assert tr["summary"].startswith("applied")
    assert "reviewed this exact change and approved it" in tr["summary"]
    assert names[-1] == "done"


class _ClaudeShapedProvider(_ScriptedProvider):
    """Scripted turns that keep the conversation in Anthropic's message shapes."""

    def __init__(self, turns: list[list[dict]]) -> None:
        super().__init__(turns)
        self._claude = ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k"))

    def append_tool_results(self, messages, results):
        self._claude.append_tool_results(messages, results)


def _tool_use_done(*calls: tuple[str, str]) -> dict:
    """A tool_use stop whose assistant message carries the calls as Anthropic blocks."""
    return {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {
        "role": "assistant",
        "content": [{"type": "tool_use", "id": call_id, "name": name, "input": {}} for call_id, name in calls],
    }}


def _unanswered_tool_uses(messages: list[dict]) -> list[str]:
    """Return tool_use ids that the next message does not answer, the rule Anthropic enforces."""
    missing = []
    for index, message in enumerate(messages):
        if message.get("role") != "assistant" or not isinstance(message.get("content"), list):
            continue
        after = messages[index + 1] if index + 1 < len(messages) else {}
        answered = {block.get("tool_use_id") for block in after.get("content", [])
                    if isinstance(block, dict) and block.get("type") == "tool_result"} \
            if after.get("role") == "user" and isinstance(after.get("content"), list) else set()
        missing += [block["id"] for block in message["content"]
                    if block.get("type") == "tool_use" and block["id"] not in answered]
    return missing


@pytest.mark.asyncio
async def test_unknown_outcome_answers_every_call_in_the_round(hass):
    # A read succeeds, the next write's outcome is unknown, and a third call
    # never starts. The turn ends there, but the conversation handed back to the
    # browser answers all three, so the next turn is not refused by the provider.
    provider = _ClaudeShapedProvider([[
        {"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {}},
        {"type": llm_base.EV_TOOL, "id": "tu2", "name": "call_service", "input": {}},
        {"type": llm_base.EV_TOOL, "id": "tu3", "name": "call_service", "input": {}},
        _tool_use_done(("tu1", "get_state"), ("tu2", "call_service"), ("tu3", "call_service")),
    ]])
    data = _loop_data()

    async def dispatch(method, tool_id, params, *args, **kwargs):
        if params["name"] == "get_state":
            return {"result": {"content": [{"type": "text", "text": "on"}]}}, "m", "r", "allowed"
        # An error after the handler ran: the write may have been applied.
        return {"result": {"content": [{"type": "text", "text": "Failed."}], "isError": True}}, "m", "r", "invalid_request"

    fake_dispatch = AsyncMock(side_effect=dispatch)
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "go"}], options={},
            client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    assert fake_dispatch.await_count == 2  # the call after the unknown outcome never ran
    assert provider.i == 1  # and no further model round turned the error into a replay
    assert data.agent_recovery.blocks("tid")
    assert [p["code"] for n, p in events if n == "error"] == ["outcome_unknown"]
    returned = next(p["messages"] for n, p in events if n == "messages")
    assert _unanswered_tool_uses(returned) == []
    answers = {block["tool_use_id"]: block for block in returned[-1]["content"]}
    assert answers["tu1"]["content"][0]["text"] == "on" and "is_error" not in answers["tu1"]
    assert answers["tu2"]["content"][0]["text"] == agent_turn._UNKNOWN_OUTCOME_RESULT
    assert answers["tu3"]["content"][0]["text"] == agent_turn._NOT_RUN_AFTER_UNKNOWN
    assert answers["tu2"]["is_error"] is answers["tu3"]["is_error"] is True
    assert events[-1] == ("done", {"stop_reason": "error"})


@pytest.mark.asyncio
@pytest.mark.parametrize(("ending", "code"), [
    ("output_limit", "output_limit"), ("review", "review_changed"), ("authority", "unauthorized"), (None, None),
])
async def test_a_failed_turn_ends_with_an_error_stop_reason(hass, ending, code):
    """A turn that sent an error says so in ``done`` too, not the model's own stop reason."""
    call = [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {}}, _tool_use_done(("tu1", "get_state"))]
    provider = _ClaudeShapedProvider([call, [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")]])
    data = _loop_data()
    allowed = {"result": {"content": [{"type": "text", "text": "on"}]}}

    async def dispatch(*_args, **_kwargs):
        if ending == "authority":
            data.store.get_access_key_by_id.return_value = None
        return allowed, "m", "r", "allowed"

    review = AsyncMock(return_value=ToolReview("stop", "context_changed") if ending == "review" else ToolReview())
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", AsyncMock(side_effect=dispatch)), \
        patch.object(agent_chat, "async_review_tools", review), \
        patch.object(agent_chat, "AGENT_CHAT_MAX_TURN_OUTPUT_BYTES", 1 if ending == "output_limit" else 1_000_000):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "go"}], options={},
            client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    assert [p["code"] for n, p in events if n == "error"] == ([code] if code else [])
    assert events[-1] == ("done", {"stop_reason": "error" if code else "end_turn"})


@pytest.mark.asyncio
@pytest.mark.parametrize("marked", [True, False])
async def test_a_refusal_before_writing_returns_to_the_model(hass, marked):
    # A stale expected_hash is refused before anything is written, so the model
    # gets the error and can re-read. The same error without the server-owned
    # marker keeps the unknown-outcome barrier: losing the marker fails closed.
    from custom_components.phoenix_mcp.tool_common import _tool_error, _tool_refused_before_write

    provider = _ClaudeShapedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "edit_dashboard_card", "input": {}},
         _tool_use_done(("tu1", "edit_dashboard_card"))],
        [{"type": llm_base.EV_TEXT, "text": "Re-reading."}, _done("end_turn")],
    ])
    data = _loop_data()
    stale = "This configuration changed since you last read it (expected_hash no longer matches)."
    result = _tool_refused_before_write(stale) if marked else _tool_error(stale)
    fake_dispatch = AsyncMock(return_value=({"result": result}, "m", "r", "invalid_request"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "go"}], options={},
            client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    returned = next(p["messages"] for n, p in events if n == "messages")
    assert _unanswered_tool_uses(returned) == []
    errors = [p["code"] for n, p in events if n == "error"]
    if marked:
        assert provider.i == 2 and errors == []
        assert not data.agent_recovery.blocks("tid")
        assert data.agent_recovery.records("tid") == []
        answer = returned[2]["content"][0]
        assert answer["is_error"] is True and answer["content"][0]["text"] == stale
        assert events[-1] == ("done", {"stop_reason": "end_turn"})
    else:
        assert provider.i == 1 and errors == ["outcome_unknown"]
        assert data.agent_recovery.blocks("tid")


@pytest.mark.asyncio
@pytest.mark.parametrize("refused", [True, False])
async def test_an_approved_run_refused_before_writing_returns_to_the_model(hass, refused):
    # The dashboard changed while the approval waited, so the approved executor
    # refused its stale hash before writing. The persisted flag lets the model
    # read the executor's reason and continue; without it the outcome stays
    # unknown, and the synthetic result still carries that reason.
    provider = _ClaudeShapedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "patch_dashboard", "input": {}},
         _tool_use_done(("tu1", "patch_dashboard"))],
        [{"type": llm_base.EV_TEXT, "text": "Re-reading."}, _done("end_turn")],
    ])
    data = _loop_data()
    stale = "This configuration changed since you last read it (expected_hash no longer matches)."
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    record = SimpleNamespace(
        status=STATUS_FAILED, closure_reason="execution_failed", diff=None, execution_started_at=None,
        result={"tool_result": {"content": [{"type": "text", "text": stale}], "isError": True},
                "outcome": "invalid_request", **({"refused_before_write": True} if refused else {})},
    )
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[{"role": "user", "content": "go"}], options={},
            client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event(),
        ))
        await _until(lambda: _announced(events))
        hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "ap1"})
        await task

    returned = next(p["messages"] for n, p in events if n == "messages")
    assert _unanswered_tool_uses(returned) == []
    answer = returned[2]["content"][0]
    assert answer["is_error"] is True
    errors = [p["code"] for n, p in events if n == "error"]
    if refused:
        assert provider.i == 2 and errors == []
        assert data.agent_recovery.records("tid") == []
        message = json.loads(answer["content"][0]["text"])
        assert message["status"] == "execution_failed"
        assert f"executing it failed: {stale}" in message["message"]
        assert events[-1] == ("done", {"stop_reason": "end_turn"})
    else:
        assert provider.i == 1 and errors == ["outcome_unknown"]
        assert data.agent_recovery.blocks("tid")
        assert answer["content"][0]["text"] == f"{agent_turn._UNKNOWN_OUTCOME_RESULT} The executor reported: {stale}"


@pytest.mark.asyncio
async def test_cancel_mid_approval_wait_skips_remaining_batch_calls(hass):
    # One batch with a gated call then a second call. Cancel fires while the
    # loop is blocked on the approval wait: the second call must never
    # dispatch (no side effect after the operator cancelled), but its
    # tool_use id still gets a synthetic result so the batch stays complete.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}},
         {"type": llm_base.EV_TOOL, "id": "tu2", "name": "call_service", "input": {}},
         _done("tool_use")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    pending_record = MagicMock(status=STATUS_PENDING, diff=None, result=None)
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    cancel = asyncio.Event()
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": pending_record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=pending_record):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=cancel,
        ))
        # Once the turn announces the approval, cancel instead of resolving.
        await _until(lambda: _announced(events))
        cancel.set()
        msgs = await task

    # Only the first (gated) call was ever dispatched.
    assert fake_dispatch.await_count == 1
    # Every tool_use id is still answered; tu2 carries the synthetic result.
    batch = next(m for m in msgs if m.get("tool_results"))
    by_id = {r["tool_use_id"]: r for r in batch["tool_results"]}
    assert set(by_id) == {"tu1", "tu2"}
    assert by_id["tu2"]["is_error"] is True
    assert "not run" in by_id["tu2"]["result_text"]
    # And the turn reported the cancellation.
    assert any(n == "error" and p.get("code") == "cancelled" for n, p in events)


@pytest.mark.asyncio
async def test_validate_base_url_blocks_ssrf_shapes():
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    # Literal-IP and shape checks need no DNS, so patch getaddrinfo away to be safe.
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(return_value=[(2, 1, 6, "", ("93.184.216.34", 0))])
        # Acceptable: loopback and private literals, and a hostname resolving public.
        assert await _validate_base_url("http://127.0.0.1:11434") is None
        assert await _validate_base_url("http://192.168.1.50:11434") is None
        assert await _validate_base_url("https://ollama.example.com") is None
        # Rejected: non-http scheme, embedded credentials, fragment, link-local IP.
        assert await _validate_base_url("file:///etc/passwd") is not None
        assert await _validate_base_url("ftp://host") is not None
        assert await _validate_base_url("http://user:pass@host:11434") is not None
        assert await _validate_base_url("http://host:11434/#frag") is not None
        assert await _validate_base_url("http://169.254.169.254/latest/meta-data") is not None


@pytest.mark.parametrize("url", [
    "http://93.184.216.34:11434/?x=1", "http://93.184.216.34:11434/v1?api-version=1",
    "http://93.184.216.34:99999", "http://93.184.216.34:0", "http://93.184.216.34:port",
])
@pytest.mark.parametrize("kind", ["ollama", "local_openai", "qwen", "local_decision"])
async def test_a_server_url_with_a_query_or_an_impossible_port_is_refused(kind, url):
    body = {"kind": kind, "base_url": url if kind != "qwen" else url.replace("http:", "https:"), "api_key": "k"}
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(return_value=[(2, 1, 6, "", ("93.184.216.34", 0))])
        probe = await agent_chat_views._probe_config(kind, body)
    assert isinstance(probe, llm_base.ProbeConfigError) and probe.key == "providerUrlInvalid"


@pytest.mark.asyncio
async def test_validate_base_url_rejects_hostname_resolving_to_metadata():
    # A DNS name (e.g. metadata.google.internal, *.nip.io) that resolves into
    # link-local metadata space must be rejected even though it is not a literal IP.
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(
            return_value=[(2, 1, 6, "", ("169.254.169.254", 0))])
        assert await _validate_base_url("http://metadata.google.internal") is not None
    # A local server may answer only to Home Assistant's own mDNS resolver.
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(side_effect=OSError("no such host"))
        assert await _validate_base_url("http://does-not-resolve.invalid") is None


@pytest.mark.asyncio
async def test_a_remote_url_that_cannot_be_resolved_is_refused():
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(side_effect=OSError("no such host"))
        error = await _validate_base_url("https://does-not-resolve.invalid", allow_private=False)
    assert error.key == "providerRemoteUrlResolutionFailed"


def _answers(*addresses):
    return [(10 if ":" in str(item[0] if isinstance(item, tuple) else item) else 2, 1, 6, "",
             item if isinstance(item, tuple) else (item, 0)) for item in addresses]


@pytest.mark.parametrize("url", ["http://127.0.0.1:11434", "http://[::1]:11434", "http://[::ffff:127.0.0.1]:11434"])
async def test_loopback_is_a_local_server_and_never_a_remote_provider(url):
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    assert await _validate_base_url(url, allow_private=True) is None
    assert await _validate_base_url(url.replace("http:", "https:"), allow_private=False) is not None


@pytest.mark.parametrize("answers", [
    ["127.0.0.1", "::1"],
    ["::1"],
    ["192.168.1.20", "fe80::1%en0"],
    ["192.168.1.20", ("fe80::1", 0, 0, 7)],
    ["fe80::1%en0", "fd12:3456::20"],
])
async def test_a_local_server_name_with_a_usable_answer_is_allowed(answers):
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(return_value=_answers(*answers))
        assert await _validate_base_url("http://ollama.local:11434", allow_private=True) is None


@pytest.mark.parametrize("answers, allow_private", [
    (["fe80::1%en0"], True),
    (["fe80::1"], True),
    (["192.168.1.20", "fe80::1"], True),
    (["192.168.1.20", "169.254.169.254"], True),
    (["192.168.1.20", "fe80::1%en0", "fd00:ec2::254%en0"], True),
    (["fd00:ec2::254%en0"], True),
    (["192.168.1.20", "100.100.100.200"], True),
    (["1.1.1.1", "::1"], False),
    (["1.1.1.1", "fe80::1%en0"], False),
    (["127.0.0.1"], False),
])
async def test_a_name_with_a_blocked_answer_is_refused(answers, allow_private):
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    with patch("asyncio.get_running_loop") as grl:
        grl.return_value.getaddrinfo = AsyncMock(return_value=_answers(*answers))
        assert await _validate_base_url("https://name.example", allow_private=allow_private) is not None


@pytest.mark.parametrize("address, allow_private, refused", [
    ("2001:0:102:304::5601:5601", True, True),  # client 169.254.169.254
    ("2001:0:102:304::5601:5601", False, True),
    ("2001:0:102:304::3f57:fefe", True, False),  # client 192.168.1.1
    ("2001:0:102:304::3f57:fefe", False, True),
    ("2001:0:102:304::f7f7:f7f7", False, True),  # client 8.8.8.8, still not global itself
])
async def test_a_teredo_address_is_judged_by_its_client_and_itself(address, allow_private, refused):
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url
    error = await _validate_base_url(f"https://[{address}]/", allow_private=allow_private)
    assert (error is not None) is refused


@pytest.mark.asyncio
async def test_sse_lines_caps_a_newlineless_flood():
    from custom_components.phoenix_mcp.llm.base import _sse_lines

    class _FloodContent:
        async def iter_chunked(self, _n):
            # Never a newline: a real frame is tiny, this is the hostile case.
            for _ in range(4000):
                yield b"x" * 4096

    resp = MagicMock()
    resp.content = _FloodContent()
    with pytest.raises(llm_base.ClientError):
        async for _line in _sse_lines(resp):
            pass


@pytest.mark.asyncio
async def test_sse_lines_caps_cumulative_newline_delimited_output(monkeypatch):
    # Many small newline-terminated frames (each under the per-frame cap) must
    # still be bounded in aggregate, or a hostile provider exhausts memory.
    monkeypatch.setattr(llm_base, "AGENT_CHAT_MAX_STREAM_BYTES", 100)

    class _ManyFrames:
        async def iter_chunked(self, _n):
            for _ in range(50):
                yield b"data: x\n"  # 8 bytes each: 400 total, over the cap of 100

    resp = MagicMock()
    resp.content = _ManyFrames()
    with pytest.raises(llm_base.ClientError):
        async for _line in llm_base._sse_lines(resp):
            pass


@pytest.mark.asyncio
async def test_error_body_read_stops_at_its_cap():
    # An error body is classified from its start, so an endless one must not be buffered.
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROVIDER_ERROR_BYTES

    class _Endless:
        chunks = 0

        async def iter_chunked(self, _n):
            while True:
                _Endless.chunks += 1
                yield b"x" * 1024

    resp = MagicMock()
    resp.content = _Endless()
    assert len(await llm_base._error_body(resp)) == AGENT_CHAT_PROVIDER_ERROR_BYTES
    assert _Endless.chunks <= AGENT_CHAT_PROVIDER_ERROR_BYTES // 1024 + 1


@pytest.mark.asyncio
async def test_openai_requests_disable_redirects():
    # The admin-supplied Ollama base URL is an SSRF surface; requests must not
    # follow a redirect (which could 302 to a metadata endpoint).
    body = _sse("data: [DONE]")
    cfg = ProviderConfig(kind="ollama", model="llama", base_url="http://h:11434", api_key=None)
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, body))
    await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={}))
    assert session.calls[-1][1]["allow_redirects"] is False


@pytest.mark.asyncio
async def test_claude_requests_disable_redirects():
    # aiohttp strips only Authorization on a cross-origin redirect, so following
    # one would forward the x-api-key header to another host.
    cfg = ProviderConfig(kind="claude", model="claude-opus-4-8", base_url="https://x", api_key="k")
    provider = ClaudeProvider(cfg)
    session = _FakeSession(_FakeResp(200, _sse('event: message_stop\ndata: {"type":"message_stop"}'),
                                     json_data={"data": [], "has_more": False}))
    await provider.validate(session)
    await provider.list_models(session)
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert {method for method, _ in session.calls} == {"GET", "POST"}
    assert all(call["allow_redirects"] is False for _, call in session.calls)


@pytest.mark.asyncio
async def test_responses_chat_stream_disables_redirects():
    # The OpenAI Responses stream carries the account's API key, as the others do.
    provider = llm_provider_responses.OpenAIResponsesProvider(ProviderConfig(
        kind="chatgpt", model="gpt-6-astra", base_url="https://api.openai.com/v1", api_key="k"))
    session = _FakeSession(_FakeResp(200, _sse(
        'data: {"type":"response.completed","response":{"status":"completed","usage":null}}')))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert [method for method, _ in session.calls] == ["POST"]
    assert session.calls[0][1]["allow_redirects"] is False


def _make_chat_request(body: bytes):
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    user = MagicMock()
    user.is_admin = True
    user.id = "admin"

    def _get(k, default=None):
        if k == KEY_HASS_USER:
            return user
        if k == KEY_AUTHENTICATED:
            return True
        return default

    request = MagicMock()
    request.method = "POST"
    request.path = "/api/phoenix-mcp/agentcli/chat"
    request.content_length = len(body)
    request.content = MagicMock()
    request.content.read = AsyncMock(return_value=body)
    request.content.at_eof = MagicMock(return_value=True)
    request.__getitem__ = MagicMock(side_effect=lambda k: user if k == KEY_HASS_USER else None)
    request.get = MagicMock(side_effect=_get)
    return request


@pytest.mark.asyncio
async def test_chat_view_refuses_when_kill_switch_or_shutting_down(hass):
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliChatView

    view = PhoenixAgentCliChatView()
    for down, kill, expect in [(True, False, 503), (False, True, 503)]:
        data = MagicMock()
        data.shutting_down = down
        data.store.get_settings.return_value = MagicMock(kill_switch=kill)
        hass.data[const.DOMAIN] = data
        view.hass = hass
        req = _make_chat_request(json.dumps({"access_key_id": "t"}).encode())
        resp = await view.post(req)
        assert resp.status == expect


@pytest.mark.asyncio
@pytest.mark.parametrize(("down", "ready", "kill", "key"), [
    (True, False, True, "adminError.serviceStopping"),
    (False, False, True, "adminError.setupIncomplete"),
    (False, True, True, "adminError.serviceDisabled"),
])
async def test_chat_view_unavailable_answers_one_key_per_cause(hass, down, ready, kill, key):
    """Shutdown, incomplete setup and the kill switch each answer 503 with their own key, in that order."""
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliChatView

    data = MagicMock()
    data.shutting_down = down
    data.ready = ready
    data.store.get_settings.return_value = MagicMock(kill_switch=kill)
    view = PhoenixAgentCliChatView()
    hass.data[const.DOMAIN] = data
    view.hass = hass
    resp = await view.post(_make_chat_request(json.dumps({"access_key_id": "t"}).encode()))
    assert resp.status == 503
    assert json.loads(resp.text)["message_key"] == key
    data.store.get_access_key_by_id.assert_not_called()


@pytest.mark.asyncio
async def test_chat_view_refuses_revoked_or_missing_access_key(hass):
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliChatView

    view = PhoenixAgentCliChatView()

    def _data(access_key):
        d = MagicMock()
        d.shutting_down = False
        d.store.get_settings.return_value = MagicMock(kill_switch=False)
        d.store.get_access_key_by_id.return_value = access_key
        return d

    # Missing access key: 404.
    hass.data[const.DOMAIN] = _data(None)
    view.hass = hass
    resp = await view.post(_make_chat_request(json.dumps({"access_key_id": "t"}).encode()))
    assert resp.status == 404

    # Revoked/expired access key: 400 (never opens the stream).
    revoked = MagicMock()
    revoked.is_valid.return_value = False
    hass.data[const.DOMAIN] = _data(revoked)
    view.hass = hass
    resp = await view.post(_make_chat_request(json.dumps({"access_key_id": "t"}).encode()))
    assert resp.status == 400


@pytest.mark.asyncio
@pytest.mark.parametrize(("health_mode", "kind", "status"), [
    (True, "ordinary", 404), ("true", "ordinary", 404), (1, "ordinary", 404), ({}, "ordinary", 404),
    (True, "own grant", 400), (True, "another's grant", 404),
    (False, "ordinary", 400), (None, "ordinary", 400),
])
async def test_a_health_mode_request_runs_only_on_the_caller_s_own_health_grant(hass, health_mode, kind, status):
    """A request sent in Health mode never runs on an ordinary key; it answers as an unknown one.

    400 is the next admission step (a key past its expiry), so the key itself was admitted.
    """
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliChatView

    key = MagicMock() if kind == "ordinary" else MagicMock(spec=HealthGrantKey)
    key.created_by = "admin" if kind != "another's grant" else "someone-else"
    key.is_valid.return_value = False
    data = MagicMock()
    data.shutting_down = False
    data.store.get_settings.return_value = MagicMock(kill_switch=False)
    data.store.get_access_key_by_id.return_value = key
    view = PhoenixAgentCliChatView()
    hass.data[const.DOMAIN] = data
    view.hass = hass
    access_key_id = "t1" if kind == "ordinary" else "health_1"
    resp = await view.post(_make_chat_request(json.dumps(
        {"access_key_id": access_key_id, "health_mode": health_mode, "instance_id": "i1", "user": "hi"}).encode()))
    assert resp.status == status
    if status == 404:
        assert json.loads(resp.text)["message_key"] == "adminError.accessKeyNotFound"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["new", "bypass", "continue", "health"])
async def test_chat_view_streams_ready_and_cleans_up(hass, mode):
    # Happy path through the streaming view: it opens the SSE stream, writes the
    # `ready` frame, drives async_run_agent_turn, and closes the stream in finally.
    from custom_components.phoenix_mcp import agent_turn, const
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliChatView

    writes: list = []

    class _FakeStream:
        def __init__(self, **kw):
            self.headers = dict(kw.get("headers", {}))
            self.status = kw.get("status")

        async def prepare(self, req):
            pass

        async def write(self, data):
            writes.append(data)

        async def write_eof(self):
            writes.append(b"__EOF__")

    data = MagicMock()
    data.agent_recovery = AgentRecovery()
    data.shutting_down = False
    data.store.get_settings.return_value = GlobalSettings(
        agentcli_conversation_style="warm",
        agentcli_detail_level="detailed",
        agentcli_home_focused=True,
    )
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    # A Health grant's turn talks plainly, whatever the chat's own style and detail are.
    tok = MagicMock(spec=HealthGrantKey) if mode == "health" else MagicMock()
    tok.is_valid.return_value = True
    tok.id = "health_1" if mode == "health" else "t1"
    tok.created_by = "admin"
    data.store.get_access_key_by_id.return_value = tok

    store = MagicMock()
    store.resolve.return_value = ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")

    view = PhoenixAgentCliChatView()
    view.hass = hass
    hass.data[const.DOMAIN] = data

    body = json.dumps({
        "access_key_id": tok.id, "instance_id": "i1", "user": "hi",
        "messages": [
            {"role": "user", "content": "earlier"},
            {"role": "assistant", "content": "retained"},
        ],
        "language": "en",
        **({"home_focus_bypass": True} if mode == "bypass" else {"continue": True} if mode == "continue"
           else {"health_mode": True} if mode == "health" else {}),
    }).encode()
    with patch.object(agent_turn.web, "StreamResponse", _FakeStream), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=MagicMock()), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_run_agent_turn", new=AsyncMock()) as rat:
        await view.post(_make_chat_request(body))

    joined = b"".join(w for w in writes if isinstance(w, bytes) and w != b"__EOF__")
    assert b"event: ready" in joined       # the stream opened and emitted
    assert b"__EOF__" in writes            # write_eof ran in the finally (cleanup)
    rat.assert_awaited_once()              # the agent turn was driven
    kwargs = rat.call_args.kwargs
    assert kwargs["conversation_style"] == ("direct" if mode == "health" else "warm")
    assert kwargs["detail_level"] == ("balanced" if mode == "health" else "detailed")
    # A client-supplied bypass flag is ignored: Home-focused mode has no override.
    assert kwargs["home_focused"] is True
    assert kwargs["routing_language"] == ("en" if mode in ("new", "bypass", "health") else None)
    assert kwargs["messages"] == [
        {"role": "user", "content": "earlier"},
        {"role": "assistant", "content": "retained"},
        *([] if mode == "continue" else [{"role": "user", "content": "hi"}]),
    ]


@pytest.mark.asyncio
async def test_await_agent_approval_cancels_orphaned_approval(hass):
    # When the turn is cancelled while an approval is pending, the stored
    # approval must be transitioned to a terminal (cancelled) state so an admin
    # cannot later approve and execute it after the operator abandoned the chat.
    from homeassistant.util.dt import utcnow

    from custom_components.phoenix_mcp.agent_turn import _await_agent_approval
    from custom_components.phoenix_mcp.approvals import (
        STATUS_CANCELLED,
        STATUS_PENDING,
        PendingApproval,
        get_approval,
    )

    now = utcnow()
    appr = PendingApproval(
        id="a1", access_key_id="t", access_key_name="n", tool_name="call_service",
        cap_name="cap_physical_control", args={}, diff={}, status=STATUS_PENDING,
        created_at=now, expires_at=now, request_id="r",
    )

    class _Store:
        def __init__(self) -> None:
            self._a = [appr.to_dict(redact_args=False)]
            self.async_lock = asyncio.Lock()
            self.async_save = AsyncMock()

        def get_pending_approvals(self):
            return self._a

        def set_pending_approvals(self, v):
            self._a = v

        def get_settings(self):
            return MagicMock()

    store = _Store()
    data = MagicMock(store=store)
    cancel = asyncio.Event()
    cancel.set()  # operator cancelled/closed the chat

    with patch("custom_components.phoenix_mcp.agent_turn.dismiss_approval_notification") as dismiss, \
         patch("custom_components.phoenix_mcp.agent_turn.fire_approval_resolved_event") as fire:
        result = await _await_agent_approval(hass, data, "a1", cancel, timeout=0.01)

    # The persisted approval is now terminal, so the admin approve endpoint (which
    # refuses a non-pending record) can no longer execute it.
    assert get_approval(store, "a1").status == STATUS_CANCELLED
    dismiss.assert_called_once()
    fire.assert_called_once()
    # The agent is told the action was not applied.
    assert result.get("isError") is True


@pytest.mark.asyncio
@pytest.mark.parametrize(("cancelled", "reason"), [
    (True, "agent_chat_ended"),
    (False, "agent_chat_wait_timed_out"),
])
async def test_await_agent_approval_names_why_it_stopped_waiting(hass, cancelled, reason):
    """A wait that ran out with the chat still open is not recorded as the chat ending.

    Both cases reach the same withdrawal, so the cancel event decides; a chat
    that ended at the moment the wait ran out records the chat ending.
    """
    from homeassistant.util.dt import utcnow

    from custom_components.phoenix_mcp.agent_turn import _await_agent_approval
    from custom_components.phoenix_mcp.approvals import STATUS_PENDING, PendingApproval, get_approval

    now = utcnow()
    appr = PendingApproval(
        id="a1", access_key_id="t", access_key_name="n", tool_name="call_service",
        cap_name="cap_physical_control", args={}, diff={}, status=STATUS_PENDING,
        created_at=now, expires_at=now, request_id="r",
    )

    class _Store:
        def __init__(self) -> None:
            self._a = [appr.to_dict(redact_args=False)]
            self.async_lock = asyncio.Lock()
            self.async_save = AsyncMock()

        def get_pending_approvals(self):
            return self._a

        def set_pending_approvals(self, v):
            self._a = v

        def get_settings(self):
            return MagicMock()

    store = _Store()
    data = MagicMock(store=store, approvals_in_progress=set())
    cancel = asyncio.Event()
    if cancelled:
        cancel.set()

    with patch("custom_components.phoenix_mcp.agent_turn.dismiss_approval_notification"), \
         patch("custom_components.phoenix_mcp.agent_turn.fire_approval_resolved_event"):
        await _await_agent_approval(hass, data, "a1", cancel, timeout=0.01)

    assert get_approval(store, "a1").closure_reason == reason
    # The withdrawal is in the audit log, under the queuing request.
    row = data.audit.record.call_args.kwargs
    assert (row["method"], row["request_id"], row["access_key_id"]) == ("approval/cancelled", "r", "t")
    assert row["payload"] == {"approval_id": "a1", "reason": reason}


@pytest.mark.parametrize(("reason", "kill_switch", "code"), [
    ("cancelled", False, "cancelled"),
    ("catalog_changed", False, "review_changed"),
    ("context_changed", True, "review_changed"),
    ("authority_changed", True, "kill_switch"),
    ("authority_changed", False, "unauthorized"),
])
def test_review_stop_names_what_stopped_the_turn(reason, kill_switch, code):
    """A tool review that stops a turn reports the kill switch and a changed tool list as themselves.

    Reporting either as an unauthorized key sends the operator to fix a key that is fine.
    """
    from custom_components.phoenix_mcp.agent_turn import _review_stop_error

    data = MagicMock()
    data.store.get_settings.return_value = MagicMock(kill_switch=kill_switch)
    with patch("custom_components.phoenix_mcp.agent_turn._kill_switch_on", return_value=kill_switch):
        assert _review_stop_error(reason, data)["code"] == code


@pytest.mark.asyncio
async def test_await_agent_approval_does_not_cancel_an_in_progress_approval(hass):
    # An admin approve claims the id in approvals_in_progress, releases the lock,
    # and runs the side effect while the record is still pending. Cancellation
    # must NOT flip that record to cancelled (the executor owns finalization);
    # otherwise the side effect runs but the record wrongly reads cancelled.
    from homeassistant.util.dt import utcnow

    from custom_components.phoenix_mcp.agent_turn import _await_agent_approval
    from custom_components.phoenix_mcp.approvals import (
        STATUS_PENDING,
        PendingApproval,
        get_approval,
    )

    now = utcnow()
    appr = PendingApproval(
        id="a1", access_key_id="t", access_key_name="n", tool_name="call_service",
        cap_name="cap_physical_control", args={}, diff={}, status=STATUS_PENDING,
        created_at=now, expires_at=now, request_id="r",
    )

    class _Store:
        def __init__(self) -> None:
            self._a = [appr.to_dict(redact_args=False)]
            self.async_lock = asyncio.Lock()
            self.async_save = AsyncMock()

        def get_pending_approvals(self):
            return self._a

        def set_pending_approvals(self, v):
            self._a = v

        def get_settings(self):
            return MagicMock()

    store = _Store()
    data = MagicMock(store=store)
    data.approvals_in_progress = {"a1"}  # an admin is mid-execution
    cancel = asyncio.Event()
    cancel.set()

    with patch("custom_components.phoenix_mcp.agent_turn.dismiss_approval_notification") as dismiss, \
         patch("custom_components.phoenix_mcp.agent_turn.fire_approval_resolved_event") as fire:
        await _await_agent_approval(hass, data, "a1", cancel, timeout=0.01)

    # Left pending for the executor to finalize; never cancelled out from under it.
    assert get_approval(store, "a1").status == STATUS_PENDING
    dismiss.assert_not_called()
    fire.assert_not_called()


@pytest.mark.asyncio
async def test_run_agent_turn_stops_on_output_budget(hass, monkeypatch):
    # A provider that produces more retained output than the turn budget is cut
    # off with an output_limit error rather than accumulating unbounded memory.
    monkeypatch.setattr(agent_chat, "AGENT_CHAT_MAX_TURN_OUTPUT_BYTES", 100)
    big_done = {
        "type": llm_base.EV_DONE, "stop_reason": "end_turn",
        "assistant_msg": {"role": "assistant", "content": [{"type": "text", "text": "x" * 500}]},
    }
    provider = _ScriptedProvider([[{"type": llm_base.EV_TEXT, "text": "hi"}, big_done]])
    data = _loop_data()
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    access_key = MagicMock()
    access_key.id = "tid"
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", AsyncMock()):
        msgs = await async_run_agent_turn(
            hass=hass, data=data, access_key=access_key, provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )
    assert any(n == "error" and p.get("code") == "output_limit" for n, p in events)
    # The offending message was rejected BEFORE append: it is not retained in the
    # returned transcript, which therefore stays within the budget.
    blob = json.dumps(msgs)
    assert "x" * 500 not in blob
    assert len(blob) <= 100 + 200  # budget + slack, never budget + a full message


def test_current_dispatch_access_key_gating():
    from custom_components.phoenix_mcp.agent_turn import _current_dispatch_access_key

    def _data(*, kill=False, down=False, access_key=None):
        d = MagicMock()
        d.shutting_down = down
        d.store.get_settings.return_value = MagicMock(kill_switch=kill)
        d.store.get_access_key_by_id.return_value = access_key
        return d

    valid = MagicMock()
    valid.is_valid.return_value = True
    revoked = MagicMock()
    revoked.is_valid.return_value = False

    assert _current_dispatch_access_key(_data(kill=True, access_key=valid), "t") is None
    assert _current_dispatch_access_key(_data(down=True, access_key=valid), "t") is None
    assert _current_dispatch_access_key(_data(access_key=None), "t") is None
    assert _current_dispatch_access_key(_data(access_key=revoked), "t") is None
    # Valid, live, kill switch off: a usable access key comes back.
    assert _current_dispatch_access_key(_data(access_key=valid), "t") is not None


@pytest.mark.asyncio
async def test_run_agent_turn_stops_when_access_key_revoked_midturn(hass):
    # The access key is revoked while the turn is running: no remaining call may
    # dispatch a side effect, every tool_use id still gets a synthetic result
    # (batch stays complete), and the turn ends with an unauthorized error.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}},
         {"type": llm_base.EV_TOOL, "id": "tu2", "name": "call_service", "input": {}},
         _done("tool_use")],
    ])
    data = _loop_data()
    fake_dispatch = AsyncMock(return_value=({"result": {}}, "m", "r", "allowed"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    access_key = MagicMock()
    access_key.id = "tid"
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key",
                       side_effect=[access_key] + [None] * 10):
        msgs = await async_run_agent_turn(
            hass=hass, data=data, access_key=access_key, provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    fake_dispatch.assert_not_awaited()
    batch = next(m for m in msgs if m.get("tool_results"))
    by_id = {r["tool_use_id"]: r for r in batch["tool_results"]}
    assert set(by_id) == {"tu1", "tu2"}
    assert all(r["is_error"] and "no longer authorized" in r["result_text"] for r in by_id.values())
    assert any(n == "error" and p.get("code") == "unauthorized" for n, p in events)


@pytest.mark.asyncio
async def test_run_agent_turn_names_the_kill_switch_when_it_stops_a_turn(hass):
    """The kill switch is not the key's fault, so the chat says which stopped it."""
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}}, _done("tool_use")],
    ])
    data = _loop_data()
    data.store.get_settings.return_value = GlobalSettings(kill_switch=True)
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    access_key = MagicMock()
    access_key.id = "tid"
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key",
                       side_effect=[access_key] + [None] * 10):
        msgs = await async_run_agent_turn(
            hass=hass, data=data, access_key=access_key, provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    batch = next(m for m in msgs if m.get("tool_results"))
    assert "kill switch" in batch["tool_results"][0]["result_text"]
    codes = [p.get("code") for n, p in events if n == "error"]
    assert codes == ["kill_switch"]


@pytest.mark.asyncio
async def test_run_agent_turn_rejection_reason_reaches_agent(hass):
    # An admin rejects from the Approvals panel WITH a reason; the agent loop must
    # feed that reason back as the tool result so the model can report it.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "call_service", "input": {}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Understood."}, _done("end_turn")],
    ])
    data = _loop_data()
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1"})}]}
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))

    rejected_record = MagicMock(status=STATUS_REJECTED, diff=None, result=None,
                                closure_reason="Wrong room, use the office light")

    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": rejected_record,
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=rejected_record):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        ))
        await _until(lambda: _announced(events))
        hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": "ap1"})
        await task

    tr = next(p for n, p in events if n == "tool_result")
    assert tr["is_error"] is True
    assert "Wrong room, use the office light" in tr["summary"]
    # The rejection status is reported on the resolved event too.
    ar = next(p for n, p in events if n == "approval_resolved")
    assert ar["status"] == STATUS_REJECTED


@pytest.mark.asyncio
@pytest.mark.parametrize(("first_round", "reason", "follows"), [
    # The request after a modification names the one it answers.
    (["ap1"], "Use an entities card instead.", [None, "ap1"]),
    # A plain rejection, or a fix left out of a Health plan, asks for nothing.
    (["ap1"], None, [None, None]),
    (["ap1"], "left_out_of_plan", [None, None]),
    # A second call of the same response was written before the model read the decision.
    (["ap1", "other"], "Use an entities card instead.", [None, None, "ap1"]),
])
async def test_run_agent_turn_marks_the_request_that_follows_a_modification(hass, first_round, reason, follows):
    queued = [*first_round, "ap2"]

    def call(index):
        return {"type": llm_base.EV_TOOL, "id": f"tu{index}", "name": "call_service", "input": {}}

    provider = _ScriptedProvider([
        [*[call(index) for index in range(len(first_round))], _done("tool_use")],
        [call(len(first_round)), _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    records = {
        # Only the first request is answered with words; the others are turned down plainly.
        name: MagicMock(status=STATUS_REJECTED, diff=None, result=None,
                        closure_reason=reason if name == "ap1" else None)
        for name in queued
    }
    pending_result = {"content": [{"type": "text", "text": json.dumps({"status": "pending_approval"})}]}
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    def announced(name):
        return any(n == "approval_required" and p["approval_id"] == name for n, p in events)

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp",
                      AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", side_effect=[
            {"approval_id": name, "review_url": f"/phoenix-mcp/approvals/{name}", "expires_at": None,
             "record": records[name]} for name in queued]), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval",
                      side_effect=lambda _store, approval_id: records[approval_id]):
        task = hass.async_create_task(async_run_agent_turn(
            hass=hass, data=_loop_data(), access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        ))
        for name in queued:
            await _until(lambda: announced(name))
            hass.bus.async_fire("phoenix_mcp_approval_resolved", {"approval_id": name})
        await task

    assert [p.get("follows") for n, p in events if n == "approval_required"] == follows


@pytest.mark.asyncio
async def test_run_agent_turn_retries_transient_connection_error(hass):
    # A retryable connection error before any content is retried silently, and the
    # retry's success flows through (the user never sees the transient blip).
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_ERROR, "code": "network", "message": "DNS timeout", "retryable": True}],
        [{"type": llm_base.EV_TEXT, "text": "Recovered."}, _done("end_turn")],
    ])
    data = _loop_data()
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0.01):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    names = [n for n, _ in events]
    assert "error" not in names  # the transient failure was not surfaced
    assert "".join(p.get("text", "") for n, p in events if n == "assistant_delta") == "Recovered."
    assert provider.i == 2  # stream_turn was called twice (one retry)


@pytest.mark.asyncio
@pytest.mark.parametrize(("final_error", "expected_code", "expected_text"), [
    (
        {"type": llm_base.EV_ERROR, "status": 429, "code": "rate_limit",
         "message": "Rate limit exceeded", "retryable": False},
        "provider_rate_limit_exhausted",
        "Phoenix retried for about 0 s, but the provider's rate limit was still exceeded. "
        "Provider detail: Rate limit exceeded",
    ),
    (
        {"type": llm_base.EV_ERROR, "status": 503, "code": "upstream",
         "message": "Temporarily unavailable", "retryable": False},
        "provider_retry_exhausted",
        "Phoenix retried for about 0 s, but the provider did not answer. Temporarily unavailable",
    ),
])
async def test_retry_exhaustion_only_specializes_an_explicit_http_429(
    final_error, expected_code, expected_text,
):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_ERROR, "status": 503, "code": "upstream", "message": "Provider request failed (HTTP 503).",
          "provider_detail": "This model is currently experiencing high demand.", "retryable": True}],
        [final_error],
    ])

    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0):
        events = await _collect(agent_turn._stream_turn_resilient(
            provider, MagicMock(), system_prompt="sys", messages=[], tools=[],
            options={}, cancel=asyncio.Event(),
        ))

    # The retry is announced with the provider's own sentence.
    # No detail_code: the detail is the provider's own sentence, shown verbatim.
    assert events[0] == {"type": llm_base.EV_RETRYING, "attempt": 2, "status": 503,
                         "detail": "This model is currently experiencing high demand.", "detail_code": ""}
    # The final error gives the real time spent and keeps the failure that started the retries.
    assert events[1]["code"] == expected_code
    assert events[1]["message"] == expected_text
    # The detail is Phoenix's own sentence, so its code lets the panel translate it.
    assert events[1]["message_params"] == {"seconds": 0, "detail": final_error["message"],
                                           "detail_code": final_error["code"]}
    assert events[1]["provider_detail"] == "This model is currently experiencing high demand."


@pytest.mark.asyncio
async def test_a_retry_that_sends_nothing_stops_at_the_first_reply_bound():
    """A provider that just failed and then stays silent is stuck, so the retry does not wait the full read bound."""
    class _Silent:
        cfg = None
        calls = 0

        async def stream_turn(self, session, **kwargs):
            self.calls += 1
            if self.calls == 1:
                yield {"type": llm_base.EV_ERROR, "status": 503, "code": "upstream", "retryable": True,
                       "message": "Provider request failed (HTTP 503).", "provider_detail": "High demand."}
                return
            await asyncio.sleep(3600)
            yield {"type": llm_base.EV_TEXT, "text": "late"}

    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0), \
            patch("custom_components.phoenix_mcp.agent_turn.AGENT_CHAT_RETRY_FIRST_REPLY_SECONDS", 0.05):
        events = await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
            _Silent(), MagicMock(), system_prompt="sys", messages=[], tools=[],
            options={}, cancel=asyncio.Event(),
        )), 5)
    assert [ev["type"] for ev in events] == [llm_base.EV_RETRYING, llm_base.EV_ERROR]
    assert events[1]["code"] == "provider_retry_exhausted" and events[1]["retryable"] is True
    assert events[1]["provider_detail"] == "High demand." and "no reply within" in events[1]["message"]


class _SilentFirst:
    """A provider whose first attempt sends nothing for an hour."""
    cfg = None
    calls = 0

    async def stream_turn(self, session, **kwargs):
        self.calls += 1
        await asyncio.sleep(3600)
        yield {"type": llm_base.EV_TEXT, "text": "late"}


@pytest.mark.asyncio
@pytest.mark.parametrize(("dispatch_started", "write_started", "code", "outcome"), [
    (False, False, "provider_slow", None),
    # A read already ran: still slow, never retried.
    (True, False, "provider_slow", None),
    # A write may have run: the turn reports an unknown outcome instead.
    (True, True, "provider_after_dispatch", "outcome_unknown"),
])
async def test_a_bounded_first_reply_ends_the_call_without_retrying(dispatch_started, write_started, code, outcome):
    provider = _SilentFirst()
    events = await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
        provider, MagicMock(), system_prompt="sys", messages=[], tools=[], options={},
        cancel=asyncio.Event(), dispatch_started=dispatch_started, write_started=write_started,
        first_reply_seconds=0.05,
    )), 5)
    assert provider.calls == 1
    assert [ev["type"] for ev in events] == [llm_base.EV_ERROR]
    assert events[0]["code"] == code and events[0]["retryable"] is False
    assert events[0].get("outcome") == outcome


@pytest.mark.asyncio
async def test_without_a_first_reply_bound_a_slow_start_still_answers():
    class _SlowStart:
        cfg = None

        async def stream_turn(self, session, **kwargs):
            await asyncio.sleep(0.1)
            yield {"type": llm_base.EV_TEXT, "text": "answer"}

    events = await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
        _SlowStart(), MagicMock(), system_prompt="sys", messages=[], tools=[], options={}, cancel=asyncio.Event(),
    )), 5)
    assert events == [{"type": llm_base.EV_TEXT, "text": "answer"}]


@pytest.mark.asyncio
async def test_a_retry_keeps_the_shorter_of_the_two_first_reply_bounds():
    class _FailThenSilent(_SilentFirst):
        async def stream_turn(self, session, **kwargs):
            self.calls += 1
            if self.calls == 1:
                yield {"type": llm_base.EV_ERROR, "status": 503, "code": "upstream", "retryable": True,
                       "message": "Provider request failed (HTTP 503)."}
                return
            await asyncio.sleep(3600)
            yield {"type": llm_base.EV_TEXT, "text": "late"}

    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0):
        events = await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
            _FailThenSilent(), MagicMock(), system_prompt="sys", messages=[], tools=[], options={},
            cancel=asyncio.Event(), first_reply_seconds=0.05,
        )), 5)
    assert [ev["type"] for ev in events] == [llm_base.EV_RETRYING, llm_base.EV_ERROR]
    assert events[1]["code"] == "provider_retry_exhausted"


def _rate_limited(retry_after: int | None = 0, retryable: bool = True) -> dict:
    """An HTTP 429 the way an adapter reports it, naming its wait when retry_after is given."""
    ev = {"type": llm_base.EV_ERROR, "status": 429, "code": "rate_limit", "retryable": retryable,
          "message": "Provider request failed (HTTP 429).", "provider_detail": "Token rate limit exceeded."}
    return {**ev, "rate_limit": {"retry_after_seconds": retry_after}} if retry_after is not None else ev


async def _rate_limit_run(turns, *, rate_limit_wait=60, dispatch_started=True, write_started=False):
    provider = _ScriptedProvider(turns)
    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0), \
            patch("custom_components.phoenix_mcp.agent_turn._RATE_LIMIT_MARGIN_SECONDS", 0):
        events = await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
            provider, MagicMock(), system_prompt="sys", messages=[], tools=[], options={},
            cancel=asyncio.Event(), dispatch_started=dispatch_started, write_started=write_started,
            rate_limit_wait=rate_limit_wait,
        )), 5)
    return provider, events


@pytest.mark.asyncio
async def test_a_named_rate_limit_wait_is_retried_after_tools_ran():
    """A 429 did no work and the retry resends the same messages, so no tool runs again."""
    provider, events = await _rate_limit_run([[_rate_limited()], [{"type": llm_base.EV_TEXT, "text": "ok"}]])
    assert provider.i == 2
    assert events[0]["type"] == llm_base.EV_RETRYING and events[0]["status"] == 429
    assert events[1:] == [{"type": llm_base.EV_TEXT, "text": "ok"}]


@pytest.mark.asyncio
async def test_a_rate_limit_wait_longer_than_the_retry_window_is_retried_when_it_fits_the_wait():
    turns = [[_rate_limited()], [{"type": llm_base.EV_TEXT, "text": "ok"}]]
    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_WINDOW_SECONDS", 0):
        provider, events = await _rate_limit_run(turns, dispatch_started=False)
        assert provider.i == 2 and events[-1] == {"type": llm_base.EV_TEXT, "text": "ok"}
        provider, events = await _rate_limit_run(turns, dispatch_started=False, rate_limit_wait=None)
        assert provider.i == 1 and events[-1]["type"] == llm_base.EV_ERROR


@pytest.mark.asyncio
@pytest.mark.parametrize(("error", "rate_limit_wait"), [
    # Voice, AI Task and Home Companion keep their own deadlines and never wait.
    (_rate_limited(), None),
    # A wait past the bound, a 429 that names no wait, and a refusal the adapter marked final.
    (_rate_limited(120), 60),
    (_rate_limited(None), 60),
    (_rate_limited(0, retryable=False), 60),
])
async def test_after_tools_ran_only_a_bounded_named_rate_limit_wait_is_retried(error, rate_limit_wait):
    provider, events = await _rate_limit_run([[error], [{"type": llm_base.EV_TEXT, "text": "late"}]],
                                             rate_limit_wait=rate_limit_wait)
    assert provider.i == 1
    assert [ev["type"] for ev in events] == [llm_base.EV_ERROR]
    assert events[0]["retryable"] is False and events[0]["dispatch_started"] is True


@pytest.mark.asyncio
async def test_a_rate_limit_still_refused_after_a_write_reports_an_unknown_outcome():
    """The retries' own account never hides that an earlier action may have run."""
    attempts = agent_turn._RATE_LIMIT_MAX_ATTEMPTS
    provider, events = await _rate_limit_run([[_rate_limited()]] * attempts, write_started=True)
    assert provider.i == attempts
    assert [ev["type"] for ev in events] == [llm_base.EV_RETRYING] * (attempts - 1) + [llm_base.EV_ERROR]
    assert events[-1]["code"] == "provider_after_dispatch" and events[-1]["outcome"] == "outcome_unknown"
    assert events[-1]["retryable"] is False


@pytest.mark.asyncio
async def test_a_short_named_wait_backs_off_by_doubling_until_the_bound():
    """A token limit names a wait too short for the request, so each gap doubles, the last ending at the bound."""
    clock = {"now": 0.0}
    waits: list[float] = []

    async def _waited(awaitable, timeout):
        # The wait passes on the fake clock instead of the real one.
        waits.append(timeout)
        clock["now"] += timeout
        awaitable.close()
        raise asyncio.TimeoutError

    provider = _ScriptedProvider([[_rate_limited(1)]] * agent_turn._RATE_LIMIT_MAX_ATTEMPTS)
    with patch("custom_components.phoenix_mcp.agent_turn.asyncio.wait_for", _waited), \
            patch.object(asyncio.get_running_loop(), "time", lambda: clock["now"]):
        events = await _collect(agent_turn._stream_turn_resilient(
            provider, MagicMock(), system_prompt="sys", messages=[], tools=[], options={},
            cancel=asyncio.Event(), dispatch_started=True, rate_limit_wait=60))
    assert waits == [2.0, 4.0, 8.0, 16.0, 30.0]
    assert events[-1]["type"] == llm_base.EV_ERROR and provider.i == len(waits) + 1


@pytest.mark.asyncio
async def test_agent_chat_calls_wait_out_a_named_rate_limit():
    provider = _ScriptedProvider([[_rate_limited()], [{"type": llm_base.EV_TEXT, "text": "ok"}, _done("end_turn")]])
    frames: list = []

    async def emit(name, payload):
        frames.append((name, payload))

    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0), \
            patch("custom_components.phoenix_mcp.agent_turn._RATE_LIMIT_MARGIN_SECONDS", 0):
        result = await agent_turn._consume_model_stream(
            provider, MagicMock(), system="sys", messages=[], tools=[], options={}, cancel=asyncio.Event(),
            emit=emit, usage_done_input=0, usage_done_output=0, context_tokens=0, dispatch_started=True,
        )
    assert provider.i == 2 and not result.errored
    assert "".join(p.get("text", "") for n, p in frames if n == "assistant_delta") == "ok"


@pytest.mark.asyncio
async def test_run_agent_turn_does_not_retry_non_retryable_error(hass):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_ERROR, "code": "auth", "message": "API key rejected.", "retryable": False}],
    ])
    data = _loop_data()
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    err = next(p for n, p in events if n == "error")
    assert err["code"] == "auth"
    assert provider.i == 1  # no retry for a non-retryable error


@pytest.mark.asyncio
async def test_run_agent_turn_preserves_provider_rate_limit_diagnostics(hass):
    rate_limit = {
        "tokens_minute_limit": 50_000,
        "tokens_minute_remaining": 0,
        "retry_after_seconds": 48,
    }
    provider = _ScriptedProvider([[
        {"type": llm_base.EV_ERROR, "status": 429, "code": "rate_limit",
         "message": "Rate limit exceeded", "retryable": False,
         "rate_limit": rate_limit},
    ]])
    data = _loop_data()
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )

    err = next(payload for name, payload in events if name == "error")
    assert err["code"] == "rate_limit"
    assert err["rate_limit"] == rate_limit


@pytest.mark.asyncio
async def test_human_rejection_resets_iteration_budget(hass):
    # A human rejecting an action each round means no runaway, so the safety cap
    # (here 2) must NOT trip even after more than 2 rejected attempts.
    rejected = {"content": [{"type": "text", "text": json.dumps(
        {"status": "rejected", "message": "no"})}], "isError": True}
    pending_result = {"content": [{"type": "text", "text": json.dumps(
        {"status": "pending_approval", "approval_id": "ap1", "review_url": "/x"})}]}
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "t1", "name": "create_automation", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TOOL, "id": "t2", "name": "create_automation", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TOOL, "id": "t3", "name": "create_automation", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Okay, I'll stop."}, _done("end_turn")],
    ])
    data = _loop_data()
    fake_dispatch = AsyncMock(return_value=({"result": pending_result}, "m", "r", "pending_approval"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
        patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch), \
        patch("custom_components.phoenix_mcp.agent_turn._parse_pending", return_value={
            "approval_id": "ap1", "review_url": "/phoenix-mcp/approvals/ap1",
            "expires_at": None, "record": MagicMock(diff=None),
        }), \
        patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=None), \
         patch("custom_components.phoenix_mcp.agent_turn._await_agent_approval", AsyncMock(return_value=rejected)):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(), max_iterations=2,
        )

    assert not any(p.get("code") == "max_iterations" for n, p in events if n == "error")
    assert "".join(p.get("text", "") for n, p in events if n == "assistant_delta") == "Okay, I'll stop."
    assert provider.i == 4  # all four turns ran despite the cap of 2


@pytest.mark.asyncio
async def test_turn_emits_notice_on_output_limit_and_empty_reply(hass):
    data = _loop_data()

    async def run(final_events):
        provider = _ScriptedProvider([final_events])
        events: list = []

        async def emit(name, payload):
            events.append((name, payload))

        with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
             patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
            await async_run_agent_turn(
                hass=hass, data=data, access_key=MagicMock(), provider=provider,
                session=MagicMock(), messages=[], options={}, client_ip="agentcli",
                base_url="http://h", emit=emit, cancel=asyncio.Event(),
            )
        return events

    # Truncated at the output limit: a notice explains why it stopped.
    ev = await run([{"type": llm_base.EV_TEXT, "text": "half a sen"}, _done("max_tokens")])
    notice = next(p for n, p in ev if n == "notice")
    assert "output length limit" in notice["message"]

    # An empty end_turn reply: a notice, not a silent stop.
    ev = await run([_done("end_turn")])
    assert any(n == "notice" for n, _ in ev)

    # A normal reply with text: NO notice.
    ev = await run([{"type": llm_base.EV_TEXT, "text": "All done."}, _done("end_turn")])
    assert not any(n == "notice" for n, _ in ev)


@pytest.mark.asyncio
async def test_safety_cap_pauses_at_continue_checkpoint_without_a_human(hass):
    # No human in the loop (tool calls just resolve): at the cap the turn must
    # pause with a continue_required checkpoint (not a hard error), and leave the
    # conversation resumable so a continue request can carry on.
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": f"t{i}", "name": "get_state", "input": {}}, _done("tool_use")]
        for i in range(6)
    ])
    data = _loop_data()
    fake_dispatch = AsyncMock(return_value=(
        {"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
        messages = await async_run_agent_turn(
            hass=hass, data=data, access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(), max_iterations=2,
        )

    # A continue checkpoint, not a hard-stop error.
    assert any(n == "continue_required" for n, _p in events)
    assert not any(p.get("code") == "max_iterations" for n, p in events if n == "error")
    # The conversation was left resumable (the last dispatched round's tool
    # results are retained, so a continue request continues from here).
    assert messages


@pytest.mark.asyncio
async def test_run_agent_turn_provider_error_stops(hass):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_ERROR, "code": "auth", "message": "bad key", "retryable": False}],
    ])
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(
            hass=hass, data=_loop_data(), access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )
    names = [n for n, _ in events]
    assert ("error", ) == tuple(dict.fromkeys(n for n in names if n == "error"))
    assert not any(n == "notice" and p.get("code") == "empty_turn" for n, p in events)
    assert names[-1] == "done"
    err = next(p for n, p in events if n == "error")
    assert err["code"] == "auth"


@pytest.mark.asyncio
async def test_delete_provider_clears_voice_agent_binding(hass):
    """Deleting the provider the voice agent points at clears its config and re-syncs."""
    import asyncio as _asyncio
    from unittest.mock import AsyncMock, MagicMock
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings

    holder = {"s": GlobalSettings(voice_agent_enabled=True, voice_agent_access_key_id="t",
                                  voice_agent_provider_id="pid", voice_agent_model="m")}
    store = MagicMock()
    store.get_settings.side_effect = lambda: holder["s"]
    store.async_lock = _asyncio.Lock()

    async def _patch(**kw):
        holder["s"] = GlobalSettings.from_dict({**holder["s"].to_dict(), **kw})
        return holder["s"]
    store.async_patch_settings = AsyncMock(side_effect=_patch)

    data = MagicMock()
    data.store = store
    data.settings_update_lock = _asyncio.Lock()
    data.async_sync_voice_agent = MagicMock()

    hass.data[DOMAIN] = data
    secret_store = MagicMock()
    secret_store.delete = AsyncMock()

    user = MagicMock(); user.is_admin = True; user.id = "admin"

    def _get(k, d=None):
        return {"phoenix_mcp_rid": "rid", KEY_AUTHENTICATED: True, KEY_HASS_USER: user}.get(k, d)

    req = MagicMock()
    req.get = MagicMock(side_effect=_get)
    req.__getitem__ = MagicMock(side_effect=lambda k: {KEY_AUTHENTICATED: True, KEY_HASS_USER: user}.get(k))

    view = agent_chat_views.PhoenixAgentCliProviderView()
    view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)):
        resp = await view.delete(req, instance_id="pid")

    assert resp.status == 200
    assert holder["s"].voice_agent_provider_id is None
    assert holder["s"].voice_agent_model is None
    data.async_sync_voice_agent.assert_called_once()


@pytest.mark.asyncio
async def test_delete_provider_clears_ai_task_binding(hass):
    """Deleting the provider the AI Task entity points at clears its config."""
    import asyncio as _asyncio
    from unittest.mock import AsyncMock, MagicMock
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings

    holder = {"s": GlobalSettings(ai_task_enabled=True, ai_task_access_key_id="t",
                                  ai_task_provider_id="pid", ai_task_model="m")}
    store = MagicMock()
    store.get_settings.side_effect = lambda: holder["s"]
    store.async_lock = _asyncio.Lock()

    async def _patch(**kw):
        holder["s"] = GlobalSettings.from_dict({**holder["s"].to_dict(), **kw})
        return holder["s"]
    store.async_patch_settings = AsyncMock(side_effect=_patch)

    data = MagicMock()
    data.store = store
    data.settings_update_lock = _asyncio.Lock()
    data.async_sync_voice_agent = MagicMock()

    hass.data[DOMAIN] = data
    secret_store = MagicMock()
    secret_store.delete = AsyncMock()

    user = MagicMock(); user.is_admin = True; user.id = "admin"

    def _get(k, d=None):
        return {"phoenix_mcp_rid": "rid", KEY_AUTHENTICATED: True, KEY_HASS_USER: user}.get(k, d)

    req = MagicMock()
    req.get = MagicMock(side_effect=_get)
    req.__getitem__ = MagicMock(side_effect=lambda k: {KEY_AUTHENTICATED: True, KEY_HASS_USER: user}.get(k))

    view = agent_chat_views.PhoenixAgentCliProviderView()
    view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)):
        resp = await view.delete(req, instance_id="pid")

    assert resp.status == 200
    assert holder["s"].ai_task_provider_id is None
    assert holder["s"].ai_task_model is None


@pytest.mark.asyncio
async def test_instances_sort_by_display_name_not_kind(hass):
    """Provider dropdowns list accounts alphabetically by display name.

    The sort key is the display NAME, not the kind key: the two diverge (kind
    "claude" displays as "Anthropic", "chatgpt" as "OpenAI"), so keying on kind
    would list them out of order in both the Settings card and the Agent Chat
    provider dropdown.
    """
    store = llm_accounts.AgentCliStore(AsyncMock())
    await store.add("openrouter", {"api_key": "sk-or"})
    await store.add("chatgpt", {"api_key": "sk-oa"})      # displays as "OpenAI"
    await store.add("claude", {"api_key": "sk-an"})       # displays as "Anthropic"
    await store.add("deepseek", {"api_key": "sk-ds"})

    names = [i["name"] for i in store.list_instances()]

    assert names == sorted(names, key=str.lower)
    assert names == ["Anthropic", "DeepSeek", "OpenAI", "OpenRouter"]


# --------------------------------------------------------------------------- #
# Held-tool progress relay
# --------------------------------------------------------------------------- #

class TestDispatchProgress:
    """Agent Chat is the second consumer of the MCP transport's progress bus.

    A firmware build holds the request open for minutes; without this the panel
    shows a tool call and then nothing at all until it finishes.
    """

    @pytest.fixture(autouse=True)
    def _fast_ticks(self, monkeypatch):
        monkeypatch.setattr(agent_turn, "AGENT_CHAT_PROGRESS_INTERVAL_SECONDS", 0.01)

    async def _run(self, statuses):
        from custom_components.phoenix_mcp.tool_common import _set_progress_status

        emitted: list[tuple[str, dict]] = []

        async def emit(event, payload):
            emitted.append((event, payload))

        async def dispatch():
            for status in statuses:
                _set_progress_status(status)
                await asyncio.sleep(0.03)
            return ({"result": {"ok": True}}, "m", "r", "allowed")

        result = await agent_turn._dispatch_with_progress(emit, "call-1", dispatch())
        return result, [p["message"] for e, p in emitted if e == "tool_progress"]

    async def test_relays_each_new_status(self):
        result, messages = await self._run(
            ["Compiling rf-blaster2: 20%", "Compiling rf-blaster2: 80%", "Flashing rf-blaster2: 40%"])

        assert result[0] == {"result": {"ok": True}}
        # The phase switch is the part a human reads; order must be preserved.
        assert messages[0] == "Compiling rf-blaster2: 20%"
        assert "Flashing rf-blaster2: 40%" in messages
        assert messages.index("Compiling rf-blaster2: 80%") < messages.index("Flashing rf-blaster2: 40%")

    async def test_an_unchanged_status_is_not_repeated(self):
        """A five-minute build must not spam the transcript with one line."""
        _result, messages = await self._run(["Compiling x: 10%"] * 5)
        assert messages == ["Compiling x: 10%"]

    async def test_a_tool_that_reports_nothing_emits_nothing(self):
        emitted: list = []

        async def emit(event, payload):
            emitted.append(event)

        async def dispatch():
            await asyncio.sleep(0.03)
            return ({"result": {}}, "m", "r", "allowed")

        await agent_turn._dispatch_with_progress(emit, "call-1", dispatch())
        assert emitted == []

    async def test_the_bus_does_not_leak_into_the_next_call(self):
        """Each dispatch gets its own bus; a stale status must not resurface."""
        from custom_components.phoenix_mcp.tool_common import _progress_ctx, _set_progress_status

        async def dispatch():
            _set_progress_status("Compiling x: 50%")
            return ({"result": {}}, "m", "r", "allowed")

        await agent_turn._dispatch_with_progress(AsyncMock(), "call-1", dispatch())
        assert _progress_ctx.get() is None



class TestHeadlessSurfacesShareOneLoop:
    """The two headless surfaces keep delegating to one shared loop.

    async_run_voice_turn and async_run_ai_task differ only in the provider-error
    policy, the audit sentinel, and collecting review URLs. Everything else,
    including the access key re-resolution before each dispatch and the shape of every
    tool result, lives once, so a fix cannot land on one surface and miss the other.

    These read the AST rather than the behaviour because the failure mode is
    structural: re-inlining a loop into one surface passes every behavioural test
    it was written against and silently restores the fork.
    """

    HEADLESS = ("async_run_voice_turn", "async_run_ai_task")

    @staticmethod
    def _func(name):
        import ast
        import pathlib

        src = pathlib.Path(agent_chat.__file__).read_text() + pathlib.Path(agent_turn.__file__).read_text()
        for node in ast.walk(ast.parse(src)):
            if isinstance(node, ast.AsyncFunctionDef) and node.name == name:
                return node
        raise AssertionError(f"{name} not found; was it renamed?")

    def _calls(self, name):
        import ast

        return {
            n.func.id for n in ast.walk(self._func(name))
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
        }

    def test_both_delegate_to_the_shared_loop(self):
        for name in self.HEADLESS:
            assert "_run_headless_turn" in self._calls(name), (
                f"{name} no longer calls _run_headless_turn; the two headless "
                "surfaces have re-forked and a fix to one will miss the other."
            )

    def test_neither_dispatches_tools_itself(self):
        """The tool loop lives in one place; a surface only decides how to report."""
        for name in self.HEADLESS:
            assert "_dispatch_mcp" not in self._calls(name), (
                f"{name} dispatches tools directly again. Access key re-resolution, the "
                "queued_for_approval degradation and the output ceiling all live in "
                "_run_headless_turn; a private loop silently opts out of every one."
            )

    def test_the_shared_loop_enforces_the_turn_output_ceiling(self):
        """Pins the constant by name: the ceiling is the whole point of sharing."""
        import ast

        names = {
            n.id for n in ast.walk(self._func("_run_headless_turn"))
            if isinstance(n, ast.Name)
        }
        assert "AGENT_CHAT_MAX_TURN_OUTPUT_BYTES" in names


# --- changing an account's default model ---


def _admin_request(body: dict | None = None):
    """An authenticated admin request whose body is `body`."""
    import json as _json
    from unittest.mock import AsyncMock, MagicMock
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    user = MagicMock(); user.is_admin = True; user.id = "admin"
    ctx = {"phoenix_mcp_rid": "rid", KEY_AUTHENTICATED: True, KEY_HASS_USER: user}
    req = MagicMock()
    req.get = MagicMock(side_effect=lambda k, d=None: ctx.get(k, d))
    req.__getitem__ = MagicMock(side_effect=lambda k: ctx[k])
    raw = _json.dumps(body or {}).encode()
    req.content.read = AsyncMock(side_effect=[raw, b""])
    req.headers = {}
    # _read_body compares content_length against the size cap, so a MagicMock
    # here raises a TypeError before the handler is reached.
    req.content_length = len(raw)
    return req


@pytest.mark.asyncio
async def test_create_provider_discovers_declared_capabilities(hass):
    """A newly added account has model metadata before its first chat."""
    secret_store = MagicMock()
    secret_store.add = AsyncMock(return_value="new-id")
    secret_store.list_instances.return_value = [{
        "id": "new-id", "kind": "ollama", "model": "muse-glimmer:30b-mlx",
    }]
    secret_store.has_duplicate.return_value = False
    secret_store.set_capabilities = AsyncMock(return_value=True)

    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    provider.list_models = AsyncMock(return_value=["muse-glimmer:30b-mlx"])
    provider.list_model_capabilities = AsyncMock(return_value={
        "muse-glimmer:30b-mlx": {"tools": True, "thinking": True, "vision": True},
    })
    cfg = llm_accounts.ProviderConfig(
        kind="ollama", model="muse-glimmer:30b-mlx",
        base_url="http://127.0.0.1:11434",
    )
    view = agent_chat_views.PhoenixAgentCliProvidersView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.agent_chat_views._probe_config", AsyncMock(return_value=cfg)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        response = await view.post(_admin_request({
            "kind": "ollama", "base_url": "http://127.0.0.1:11434",
            "model": "muse-glimmer:30b-mlx",
        }))

    assert response.status == 201
    secret_store.set_capabilities.assert_awaited_once()
    assert secret_store.set_capabilities.await_args.args[1] == {
        "muse-glimmer:30b-mlx": {"tools": True, "thinking": True, "vision": True},
    }


@pytest.mark.asyncio
async def test_create_provider_returns_conflict_for_duplicate(hass):
    secret_store = MagicMock()
    secret_store.has_duplicate.return_value = True
    secret_store.add = AsyncMock()
    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    cfg = llm_accounts.ProviderConfig(
        kind="ollama", model="m", base_url="http://127.0.0.1:11434",
    )
    view = agent_chat_views.PhoenixAgentCliProvidersView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.agent_chat_views._probe_config", AsyncMock(return_value=cfg)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        response = await view.post(_admin_request({
            "kind": "ollama", "base_url": "http://127.0.0.1:11434", "model": "m",
        }))

    assert response.status == 409
    assert json.loads(response.text)["error"] == "already_exists"
    assert "already configured" in json.loads(response.text)["message"]
    assert json.loads(response.text)["message_key"] == "adminError.providerAlreadyConfigured"
    provider.validate.assert_not_awaited()
    secret_store.add.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_provider_handles_duplicate_detected_during_add(hass):
    secret_store = MagicMock()
    secret_store.has_duplicate.return_value = False
    secret_store.add = AsyncMock(side_effect=llm_accounts.DuplicateProviderError())
    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    cfg = llm_accounts.ProviderConfig(
        kind="ollama", model="m", base_url="http://127.0.0.1:11434",
    )
    view = agent_chat_views.PhoenixAgentCliProvidersView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.agent_chat_views._probe_config", AsyncMock(return_value=cfg)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        response = await view.post(_admin_request({
            "kind": "ollama", "base_url": "http://127.0.0.1:11434", "model": "m",
        }))

    assert response.status == 409
    assert json.loads(response.text)["message_key"] == "adminError.providerAlreadyConfigured"
    secret_store.add.assert_awaited_once()


@pytest.mark.asyncio
async def test_probe_provider_returns_conflict_before_listing_models(hass):
    secret_store = MagicMock()
    secret_store.has_duplicate.return_value = True
    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    provider.list_models = AsyncMock(return_value=["m"])
    cfg = llm_accounts.ProviderConfig(
        kind="ollama", model="", base_url="http://127.0.0.1:11434",
    )
    view = agent_chat_views.PhoenixAgentCliProbeView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.agent_chat_views._probe_config", AsyncMock(return_value=cfg)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=provider), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)), \
         patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        response = await view.post(_admin_request({
            "kind": "ollama", "base_url": "http://127.0.0.1:11434",
        }))

    assert response.status == 409
    assert json.loads(response.text)["error"] == "already_exists"
    assert json.loads(response.text)["message_key"] == "adminError.providerAlreadyConfigured"
    provider.validate.assert_not_awaited()
    provider.list_models.assert_not_awaited()


class TestSetDefaultModel:
    """The default model of an existing account can be changed in place.

    Correcting it must not mean deleting the account and re-entering the API key:
    a shipped default id can be retired by the provider, so the value goes stale on
    the PROVIDER's schedule.
    """

    @pytest.mark.asyncio
    async def test_store_updates_only_the_model(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_model"))
        iid = await store.add("deepseek", {"api_key": "k", "model": "old", "base_url": "https://d"})

        assert await store.set_model(iid, "deepseek-v4-flash") is True

        cfg = store.get(iid)
        assert cfg["model"] == "deepseek-v4-flash"
        # The credential and endpoint are what the account IS; a model change
        # must not disturb them or a working account breaks on an unrelated edit.
        assert cfg["api_key"] == "k"
        assert cfg["base_url"] == "https://d"
        assert cfg["kind"] == "deepseek"

    @pytest.mark.asyncio
    async def test_store_reports_an_unknown_account(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_missing"))
        assert await store.set_model("nope", "m") is False

    @pytest.mark.asyncio
    async def test_patch_sets_the_model(self, hass):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.set_model = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                   AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"model": "  deepseek-v4-flash  "}), instance_id="pid")
        assert resp.status == 200
        # Trimmed, because a stray space in a model id is a 400 from the provider
        # much later, in a place that does not mention the space.
        secret_store.set_model.assert_awaited_once_with("pid", "deepseek-v4-flash")

    @pytest.mark.asyncio
    async def test_patch_refuses_an_empty_model(self, hass):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.set_model = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                   AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"model": "   "}), instance_id="pid")
        assert resp.status == 400
        secret_store.set_model.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_patch_auto_on_a_decision_account_needs_a_model(self, hass):
        """Automatic model selection on a decision account answers decisionModelRequired and saves nothing."""
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.get = MagicMock(return_value={"kind": "typesafe"})
        secret_store.set_model = AsyncMock(return_value=True)
        secret_store.set_auto = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                   AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"auto": True}), instance_id="pid")
        assert resp.status == 400
        assert json.loads(resp.text)["message_key"] == "adminError.decisionModelRequired"
        secret_store.get.assert_called_once_with("pid")
        secret_store.set_model.assert_not_awaited()
        secret_store.set_auto.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_patch_reports_an_unknown_account(self, hass):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.set_model = AsyncMock(return_value=False)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                   AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"model": "m"}), instance_id="gone")
        assert resp.status == 404


# --- declared model capabilities ---


class TestDeclaredCapabilities:
    """Most provider APIs return an id and an owner and nothing else, so
    capability discovery is limited to providers with explicit metadata. The
    consumer contract that matters is that a MISSING key means "not declared"
    and can never be read as a limit."""

    def test_mistral_filters_to_active_chat_models_with_function_calling(self):
        data = [
            {"id": "mistral-large-latest", "capabilities": {
                "completion_chat": True, "function_calling": True, "vision": True}},
            {"id": "codestral-embed", "capabilities": {
                "completion_chat": False, "function_calling": False, "vision": False}},
            {"id": "old-model", "archived": True, "capabilities": {
                "completion_chat": True, "function_calling": True, "vision": False}},
        ]
        assert llm_provider_openai._filter_mistral_models(data) == ["mistral-large-latest"]

    def test_mistral_filter_falls_back_when_capability_schema_is_absent(self):
        data = [{"id": "future-model"}, {"id": "archived", "archived": True}]
        assert llm_provider_openai._filter_mistral_models(data) == ["future-model"]

    def test_mistral_declares_tool_and_vision_support(self):
        caps = llm_provider_openai._mistral_capabilities([
            {"id": "pixtral", "capabilities": {
                "completion_chat": True, "function_calling": True, "vision": True}},
            {"id": "plain", "capabilities": {
                "completion_chat": True, "function_calling": False, "vision": False}},
        ], ["pixtral", "plain"])
        assert caps == {
            "pixtral": {"tools": True, "vision": True},
            "plain": {"tools": False, "vision": False},
        }

    @pytest.mark.asyncio
    async def test_mistral_lists_and_refreshes_declared_capabilities(self):
        data = [
            {"id": "mistral-large-latest", "capabilities": {
                "completion_chat": True, "function_calling": True, "vision": True}},
            {"id": "embed", "capabilities": {
                "completion_chat": False, "function_calling": False, "vision": False}},
        ]
        cfg = llm_accounts.ProviderConfig(
            kind="mistral", model="", base_url="https://api.mistral.ai/v1", api_key="k")
        provider = llm_provider_openai.OpenAICompatProvider(cfg)

        models = await provider.list_models(
            _FakeSession(_FakeResp(200, b"", json_data={"data": data})))
        caps = await provider.list_model_capabilities(
            _FakeSession(_FakeResp(200, b"", json_data={"data": data})), models)

        assert models == ["mistral-large-latest"]
        assert caps == {"mistral-large-latest": {"tools": True, "vision": True}}

    @pytest.mark.asyncio
    async def test_mistral_does_not_restore_a_configured_non_tool_model(self):
        data = [{"id": "plain", "capabilities": {
            "completion_chat": True, "function_calling": False, "vision": False,
        }}]
        cfg = llm_accounts.ProviderConfig(
            kind="mistral", model="plain",
            base_url="https://api.mistral.ai/v1", api_key="k")

        models = await llm_provider_openai.OpenAICompatProvider(cfg).list_models(
            _FakeSession(_FakeResp(200, b"", json_data={"data": data})))

        assert models == []

    def test_openrouter_keeps_what_the_tools_filter_threw_away(self):
        caps = llm_base._openrouter_capabilities([
            {"id": "a/reasoner", "supported_parameters": ["tools", "reasoning", "temperature"],
             "architecture": {"input_modalities": ["text", "image"]}},
            {"id": "b/plain", "supported_parameters": ["temperature"]},
        ])
        assert caps["a/reasoner"] == {"tools": True, "thinking": True, "temperature": True, "vision": True}
        assert caps["b/plain"] == {"tools": False, "thinking": False, "temperature": True}

    def test_openrouter_can_keep_modality_metadata_without_parameters(self):
        caps = llm_base._openrouter_capabilities([
            {"id": "a/vision", "architecture": {"input_modalities": ["text", "image"]}},
        ])
        assert caps["a/vision"] == {"vision": True}

    def test_openrouter_skips_a_model_that_declares_nothing(self):
        """No supported_parameters is "not declared", so the model must be absent
        rather than present with everything False, which would read as a model
        that supports nothing at all."""
        caps = llm_base._openrouter_capabilities([
            {"id": "a/quiet"},
            {"id": "b/loud", "supported_parameters": ["tools"]},
        ])
        assert "a/quiet" not in caps
        assert caps["b/loud"]["tools"] is True

    @pytest.mark.asyncio
    async def test_ollama_reads_capabilities_and_omits_temperature(self):
        """Ollama takes a temperature for every model through its options block
        and does not list it, so claiming False would invent a limit."""
        from unittest.mock import MagicMock

        class _Resp:
            status = 200
            def __init__(self, body): self.content = _FakeContent(json.dumps(body).encode())
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False

        bodies = {
            "toolful": {"capabilities": ["completion", "tools", "thinking"]},
            "toolless": {"capabilities": ["completion"]},
        }
        session = MagicMock()
        session.post = lambda url, **kw: _Resp(bodies[kw["json"]["model"]])

        caps = await llm_base._ollama_capabilities(session, "http://h", {}, ["toolful", "toolless"])
        assert caps["toolful"] == {"tools": True, "thinking": True, "vision": False}
        assert caps["toolless"] == {"tools": False, "thinking": False, "vision": False}
        assert "temperature" not in caps["toolful"]

    @pytest.mark.asyncio
    async def test_ollama_drops_a_model_whose_lookup_failed(self):
        """A failed lookup says nothing about the model; recording it as
        all-False would strip a working model's controls."""
        from unittest.mock import MagicMock

        class _Resp:
            def __init__(self, status, body=None):
                self.status, self.content = status, _FakeContent(json.dumps(body).encode())
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False

        session = MagicMock()
        session.post = lambda url, **kw: (
            _Resp(200, {"capabilities": ["tools"]}) if kw["json"]["model"] == "ok" else _Resp(500))

        caps = await llm_base._ollama_capabilities(session, "http://h", {}, ["ok", "broken"])
        assert set(caps) == {"ok"}

    @pytest.mark.asyncio
    async def test_a_provider_that_declares_nothing_returns_empty(self, hass):
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind="deepseek", model="deepseek-v4-flash",
                                      base_url="https://d", api_key="k")
        caps = await llm_provider_openai.OpenAICompatProvider(cfg).list_model_capabilities(
            MagicMock(), ["deepseek-v4-flash"])
        assert caps == {}

    @pytest.mark.asyncio
    async def test_kimi_marks_its_announced_retirements_with_their_replacement(self, hass):
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind="kimi", model="kimi-k2.7-code", base_url="https://k", api_key="k")
        caps = await llm_provider_openai.OpenAICompatProvider(cfg).list_model_capabilities(
            MagicMock(), ["kimi-k3", "kimi-k3.1-pro"])
        # Kept after the listing drops the ids, so a stored one still moves to its replacement.
        assert caps["kimi-k2.7-code"] == {"deprecated": True, "replacement": "kimi-k3.1-pro"}
        assert caps["kimi-k2.6"]["replacement"] == "kimi-k3.1-pro" and "kimi-k3.1-pro" not in caps

    @pytest.mark.asyncio
    async def test_claude_declares_nothing(self, hass):
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind="claude", model="claude-opus-4-8",
                                      base_url="https://a", api_key="k")
        assert await llm_provider_claude.ClaudeProvider(cfg).list_model_capabilities(MagicMock(), ["x"]) == {}

    @pytest.mark.asyncio
    async def test_store_records_capabilities_with_a_timestamp(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_caps"))
        iid = await store.add("ollama", {"base_url": "http://h", "model": "m"})

        assert await store.set_capabilities(iid, {"m": {"tools": True}}, "2026-08-04T00:00:00+00:00") is True

        row = next(i for i in store.list_instances() if i["id"] == iid)
        assert row["capabilities"] == {"m": {"tools": True}}
        # The timestamp is half the value: capabilities have no invalidation
        # signal of their own, so "last checked" is what lets an operator judge
        # a silently ageing answer.
        assert row["capabilities_checked_at"] == "2026-08-04T00:00:00+00:00"

    @pytest.mark.asyncio
    async def test_an_account_that_never_refreshed_reports_no_timestamp(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_nocaps"))
        await store.add("claude", {"api_key": "k", "model": "m"})
        row = store.list_instances()[0]
        assert row["capabilities"] == {}
        assert row["capabilities_checked_at"] is None


# --- capability PROBE: asking the API instead of guessing ---


class _ProbeProvider:
    """Stands in for a provider, answering a scripted status per request body."""

    def __init__(self, answer):
        self.answer = answer
        self.sent: list[dict] = []

    async def probe_option(self, session, extra: dict):
        self.sent.append(extra)
        return self.answer(extra)


def _effort_of(extra: dict):
    """The effort level in a probe fragment, whichever backend shape it uses."""
    if "reasoning_effort" in extra:
        return extra["reasoning_effort"]
    if "reasoning" in extra:
        return (extra.get("reasoning") or {}).get("effort")
    return (extra.get("output_config") or {}).get("effort")


class TestCapabilityProbe:
    """The two-stage technique, and it is the ORDER that makes it sound.

    Stage one sends a deliberately invalid effort and asks whether the field is
    VALIDATED. Only then does stage two's 200 mean anything, because a field
    known to be validated accepts a value only if it is in the vocabulary.
    Without stage one, a server that ignores unknown parameters answers 200 to
    every level and reads as "supports all five".
    """

    async def _probe(self, hass, kind, answer, model="m"):
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind=kind, model=model, base_url="https://x", api_key="k")
        prov = _ProbeProvider(answer)
        with patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=prov):
            caps, calls, answered = await llm_probes.async_probe_capabilities(MagicMock(), cfg)
        return caps, calls, prov, answered

    @pytest.mark.asyncio
    async def test_a_control_call_that_gets_no_answer_is_asked_once_more(self, hass):
        """A cold model can outlast one call's wait; the next call finds it loaded."""
        silent = [None]

        def answer(extra):
            if not extra:
                return silent.pop() if silent else 200
            return 400
        caps, calls, prov, answered = await self._probe(hass, "bedrock", answer)
        assert answered is True and prov.sent[:2] == [{}, {}]
        # A provider that never answers is asked twice, not again and again.
        caps, calls, prov, answered = await self._probe(hass, "bedrock", lambda extra: None)
        assert answered is False and calls == 2 and prov.sent == [{}, {}]

    @pytest.mark.asyncio
    async def test_finds_the_levels_a_validated_field_accepts(self, hass):
        from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROBE_SENTINEL
        accepted = {"low", "high", "max"}

        def answer(extra):
            level = _effort_of(extra)
            if level is None:
                return 200                      # the temperature probe
            return 200 if level in accepted else 400

        caps, _calls, prov, _a = await self._probe(hass, "deepseek", answer)
        assert caps["effort_levels"] == ["low", "high", "max"]
        # The control went first, then the sentinel: the validation question has
        # to be answered before any level result can be read.
        assert prov.sent[0] == {}
        assert _effort_of(prov.sent[1]) == AGENT_CHAT_PROBE_SENTINEL
        # DeepSeek only reads the effort when thinking is on, so a probe that
        # omitted the toggle would test nothing and pass every level.
        assert prov.sent[1]["thinking"] == {"type": "enabled"}

    @pytest.mark.asyncio
    async def test_a_server_that_ignores_unknown_parameters_teaches_nothing(self, hass):
        """The failure this whole design exists to avoid: everything answers 200,
        which would read as "supports all five levels"."""
        caps, calls, prov, _a = await self._probe(hass, "deepseek", lambda extra: 200)
        assert "effort_levels" not in caps
        # One sentinel call, then it gave up on levels entirely.
        assert calls == 3  # control + sentinel + temperature
        assert len([s for s in prov.sent if _effort_of(s)]) == 1

    @pytest.mark.asyncio
    async def test_an_unreachable_provider_records_nothing(self, hass):
        caps, _calls, _p, _a = await self._probe(hass, "deepseek", lambda extra: None)
        assert caps == {}

    @pytest.mark.asyncio
    async def test_every_level_refused_records_nothing(self, hass):
        """Cannot be true of a working model, so something else answered the
        calls; recording it would strip the control entirely."""
        caps, _calls, _p, _a = await self._probe(hass, "deepseek", lambda extra: 400)
        assert "effort_levels" not in caps

    @pytest.mark.asyncio
    async def test_a_refused_temperature_is_recorded_a_accepted_one_is_not(self, hass):
        def refuses_temp(extra):
            if "temperature" in extra:
                return 400
            return 200 if _effort_of(extra) != "phoenix-probe-invalid" else 400
        caps, _c, _p, _a = await self._probe(hass, "chatgpt", refuses_temp)
        assert caps["temperature"] is False

        def accepts_temp(extra):
            return 200 if "temperature" in extra or not extra else 400
        caps, _c, _p, _a = await self._probe(hass, "chatgpt", accepts_temp)
        # An accepted temperature may still be ignored, so 200 records nothing.
        assert "temperature" not in caps

    @pytest.mark.asyncio
    async def test_ollama_levels_come_from_api_show_not_a_walk(self, hass):
        # A model without thinking metadata accepts every alias, so a walk would record levels it lacks.
        caps, calls, prov, _a = await self._probe(hass, "ollama", lambda extra: 400 if _effort_of(extra) == "phoenix-probe-invalid" else 200)
        assert "effort_levels" not in caps
        assert not any(_effort_of(sent) for sent in prov.sent)
        assert calls == 2  # control + temperature

    @pytest.mark.asyncio
    async def test_claude_uses_its_own_nested_effort_field(self, hass):
        caps, _c, prov, _a = await self._probe(
            hass, "claude", lambda extra: 400 if _effort_of(extra) == "phoenix-probe-invalid" else 200)
        assert caps["effort_levels"] == list(
            __import__("custom_components.phoenix_mcp.provider_constants", fromlist=["x"]).AGENT_CHAT_EFFORT_LEVEL_ORDER)
        assert "output_config" in prov.sent[1]

    @pytest.mark.asyncio
    async def test_a_level_nothing_settled_leaves_the_list_unknown(self, hass):
        """A rate limit on one level must not delete the documented control for the rest."""
        def answer(extra):
            level = _effort_of(extra)
            if level == "phoenix-probe-invalid":
                return 400
            return 429 if level == "max" else 200
        caps, calls, prov, _a = await self._probe(hass, "deepseek", answer)
        assert "effort_levels" not in caps
        assert sum(1 for sent in prov.sent if _effort_of(sent) == "max") == 2  # asked once more
        from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROBE_MAX_CALLS
        assert calls <= AGENT_CHAT_PROBE_MAX_CALLS

    @pytest.mark.asyncio
    async def test_a_level_that_answers_on_the_second_ask_counts(self, hass):
        seen: list = []

        def answer(extra):
            level = _effort_of(extra)
            if level == "phoenix-probe-invalid":
                return 400
            seen.append(level)
            return 503 if level == "max" and seen.count("max") == 1 else 200
        caps, _c, _p, _a = await self._probe(hass, "deepseek", answer)
        assert "max" in caps["effort_levels"]

    @pytest.mark.asyncio
    async def test_an_openai_refusal_must_name_the_effort_to_remove_a_level(self, hass):
        from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROBE_SENTINEL

        def answer(extra):
            level = _effort_of(extra)
            return 400 if level in (AGENT_CHAT_PROBE_SENTINEL, "max") else 200

        # A 400 that says nothing about the effort proves nothing about it.
        caps, _c, prov, _a = await self._probe(hass, "chatgpt", answer)
        assert "effort_levels" not in caps

        prov.probe_error = "Unsupported value: 'max' is not supported with this model."
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind="chatgpt", model="m", base_url="https://x", api_key="k")
        with patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=prov):
            caps, _calls, _answered = await llm_probes.async_probe_capabilities(MagicMock(), cfg)
        assert "max" not in caps["effort_levels"] and "xhigh" in caps["effort_levels"]

    @pytest.mark.asyncio
    async def test_the_run_is_bounded(self, hass):
        from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROBE_MAX_CALLS
        _caps, calls, _p, _a = await self._probe(
            hass, "deepseek", lambda extra: 400 if _effort_of(extra) == "phoenix-probe-invalid" else 200)
        assert calls <= AGENT_CHAT_PROBE_MAX_CALLS


# --- learning from a refusal during real work (the always-on backstop) ---


class TestLearnedRefusals:
    """Covers the providers the other two mechanisms cannot reach: the ones that
    publish no capabilities AND do not validate a probe. A real turn refusing a
    parameter is ground truth, costs nothing extra, and is the only signal left."""

    def test_names_the_option_the_provider_refused(self):
        assert llm_base._refused_option(
            400, "Unsupported parameter: 'temperature' is not supported with this model.",
            {"temperature": 0.7}) == "temperature"

    def test_ignores_an_option_phoenix_did_not_send(self):
        """An error naming an option Phoenix did not send teaches nothing.

        It must not mark that knob unsupported.
        """
        assert llm_base._refused_option(
            400, "temperature must be provided by the caller", {"model": "m"}) is None

    @pytest.mark.parametrize("status", [401, 429, 500, 503])
    def test_only_a_400_teaches_anything(self, status):
        """An outage, a quota or an auth failure says nothing about the option."""
        assert llm_base._refused_option(
            status, "'temperature' is not supported", {"temperature": 1}) is None

    def test_a_substring_match_is_not_enough(self):
        """`max_temperature` is not `temperature`; a word boundary keeps a
        neighbouring field name from disabling the wrong control."""
        assert llm_base._refused_option(
            400, "max_temperature out of range", {"temperature": 1}) is None

    @pytest.mark.asyncio
    async def test_a_refusal_narrows_what_the_panel_offers(self, hass):
        from homeassistant.helpers.storage import Store
        from homeassistant.util.dt import utcnow
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_learned"))
        iid = await store.add("chatgpt", {"api_key": "k", "model": "o9"})

        assert await store.record_refusal(iid, "o9", "temperature", utcnow().isoformat()) is True

        row = next(i for i in store.list_instances() if i["id"] == iid)
        assert row["capabilities"]["o9"]["temperature"] is False

    @pytest.mark.asyncio
    async def test_a_refusal_expires(self, hass):
        from datetime import timedelta
        from homeassistant.helpers.storage import Store
        from homeassistant.util.dt import utcnow
        from custom_components.phoenix_mcp.provider_constants import (
            AGENT_CHAT_LEARNED_REFUSAL_TTL_DAYS,
        )

        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_learned_old"))
        iid = await store.add("chatgpt", {"api_key": "k", "model": "o9"})
        stale = (utcnow() - timedelta(days=AGENT_CHAT_LEARNED_REFUSAL_TTL_DAYS + 1)).isoformat()
        await store.record_refusal(iid, "o9", "temperature", stale)

        # A model that rejected a parameter a month ago may accept it after an
        # upgrade. A permanent "no" learned from one moment is the same silently
        # stale answer this whole area exists to remove.
        row = next(i for i in store.list_instances() if i["id"] == iid)
        assert row["capabilities"].get("o9", {}) == {}

    @pytest.mark.asyncio
    async def test_an_unreadable_timestamp_expires_rather_than_sticking(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_learned_bad"))
        iid = await store.add("chatgpt", {"api_key": "k", "model": "o9"})
        await store.record_refusal(iid, "o9", "temperature", "not-a-date")
        # Fails toward offering the control rather than hiding it.
        row = next(i for i in store.list_instances() if i["id"] == iid)
        assert row["capabilities"].get("o9", {}) == {}

    @pytest.mark.asyncio
    async def test_learning_never_overwrites_a_declared_fact_on_disk(self, hass):
        """Declared and probed answers are durable statements about the API;
        a learned refusal is one observation that has to fade, so it is stored
        apart and merged only on read."""
        from homeassistant.helpers.storage import Store
        from homeassistant.util.dt import utcnow
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_learned_merge"))
        iid = await store.add("openrouter", {"api_key": "k", "model": "a/b"})
        await store.set_capabilities(iid, {"a/b": {"tools": True, "temperature": True}}, utcnow().isoformat())
        await store.record_refusal(iid, "a/b", "temperature", utcnow().isoformat())

        row = next(i for i in store.list_instances() if i["id"] == iid)
        assert row["capabilities"]["a/b"]["temperature"] is False             # overlaid on read
        assert row["capabilities"]["a/b"]["tools"] is True
        # AFTER the overlay ran, not before: get() copies only the top level, so
        # an overlay that wrote through would corrupt the stored fact and a check
        # taken beforehand would never see it.
        assert store.get(iid)["capabilities"]["a/b"]["temperature"] is True
        row2 = next(i for i in store.list_instances() if i["id"] == iid)
        assert row2["capabilities"]["a/b"]["temperature"] is False


class TestProbeAnswered:
    """A provider that declines every question has said nothing about the model.

    An account-level refusal (for example a key with no credit) answers every probe
    with a refusal, which must not be reported as a finding about the model. Only
    200 and 400 are answers; everything else is the provider declining to be asked.
    """

    async def _probe(self, hass, answer):
        from unittest.mock import MagicMock
        cfg = llm_accounts.ProviderConfig(kind="deepseek", model="m", base_url="https://x", api_key="k")
        with patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=_ProbeProvider(answer)):
            return await llm_probes.async_probe_capabilities(MagicMock(), cfg)

    @pytest.mark.asyncio
    @pytest.mark.parametrize("status", [401, 402, 429, 503, None])
    async def test_a_declined_probe_is_not_an_answer(self, hass, status):
        _caps, _calls, answered = await self._probe(hass, lambda extra: status)
        assert answered is False

    @pytest.mark.asyncio
    async def test_a_400_after_an_accepted_control_counts_as_an_answer(self, hass):
        """A refusal of one option IS information once the plain request works."""
        caps, _calls, answered = await self._probe(hass, lambda extra: 200 if not extra else 400)
        assert answered is True
        assert caps == {"temperature": False}

    @pytest.mark.asyncio
    async def test_a_refused_control_records_nothing(self, hass):
        """A 400 to everything is a refused model or request, not option evidence.

        Before the control, every 400 here was read as a refused option, so a
        model the endpoint rejected outright recorded temperature as unsupported.
        """
        caps, calls, answered = await self._probe(hass, lambda extra: 400)
        assert (caps, calls, answered) == ({}, 1, False)

    @pytest.mark.asyncio
    async def test_a_200_counts_as_an_answer(self, hass):
        _caps, _calls, answered = await self._probe(hass, lambda extra: 200)
        assert answered is True


class TestAggregatorEffort:
    """An aggregator fronts many vendors behind one key.

    No built-in answer fits every model, so aggregators are probed: a probe runs
    against ONE selected model, which is exactly what per-model variation needs.
    """

    @pytest.mark.parametrize("kind", ["nvidia", "opencode", "tencent"])
    def test_the_probe_asks_them_about_effort(self, kind):
        assert llm_probes._effort_probe_body(kind, "high") == {"reasoning_effort": "high"}

    def test_infron_is_asked_through_its_nested_reasoning_object(self):
        # The top-level field has no "max"; the nested object carries every level.
        assert llm_probes._effort_probe_body("infron", "max") == {"reasoning": {"effort": "max"}}

    def test_openrouter_levels_come_from_its_catalogue_not_a_walk(self):
        # OpenRouter maps an unsupported level to the nearest one, so a walk would overwrite the catalogue.
        assert llm_probes._effort_probe_body("openrouter", "max") is None

    def test_minimax_and_zai_carry_the_switch_their_effort_needs(self):
        assert llm_probes._effort_probe_body("minimax", "low") == {
            "thinking": {"type": "adaptive"}, "output_config": {"effort": "low"}}
        assert llm_probes._effort_probe_body("zai", "low") == {"thinking": {"type": "enabled"}, "reasoning_effort": "low"}

    @pytest.mark.parametrize("kind", ["mimo", "qwen"])
    def test_a_backend_with_no_level_vocabulary_is_still_skipped(self, kind):
        """These take an on/off switch, not a level vocabulary."""
        assert llm_probes._effort_probe_body(kind, "high") is None

    @pytest.mark.parametrize("kind", ["ollama", "ollama_cloud"])
    def test_ollama_is_not_walked_for_effort(self, kind):
        assert llm_probes._effort_probe_body(kind, "high") is None

    @pytest.mark.asyncio
    @pytest.mark.parametrize("kind", ["openrouter", "infron", "nvidia", "opencode", "tencent"])
    async def test_an_effort_reaches_the_request(self, hass, kind):
        cfg = llm_accounts.ProviderConfig(kind=kind, model="vendor/m", base_url="https://x", api_key="k")
        # Capture the request the real builder produces.
        provider = llm_provider_openai.OpenAICompatProvider(cfg)
        sent = {}

        class _Resp:
            status = 200
            async def text(self): return ""
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            @property
            def content(self): raise AssertionError("not reached")

        def _post(url, **kw):
            sent.update(kw.get("json") or {})
            return _Resp()

        session = MagicMock()
        session.post = _post
        gen = provider.stream_turn(session, system_prompt="s", messages=[], tools=[],
                                   options={"effort": "high"})
        try:
            async for _ev in gen:
                break
        except Exception:
            pass
        if kind in ("openrouter", "infron"):
            assert sent.get("reasoning") == {"effort": "high"} and "reasoning_effort" not in sent
        else:
            assert sent.get("reasoning_effort") == "high"

    @pytest.mark.asyncio
    async def test_no_effort_means_no_field(self, hass):
        """A turn that chose nothing must not force a level on the model."""
        cfg = llm_accounts.ProviderConfig(kind="openrouter", model="vendor/m",
                                      base_url="https://x", api_key="k")
        provider = llm_provider_openai.OpenAICompatProvider(cfg)
        sent = {}

        class _Resp:
            status = 200
            async def text(self): return ""
            async def __aenter__(self): return self
            async def __aexit__(self, *a): return False
            @property
            def content(self): raise AssertionError("not reached")

        session = MagicMock()
        session.post = lambda url, **kw: (sent.update(kw.get("json") or {}), _Resp())[1]
        gen = provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={})
        try:
            async for _ev in gen:
                break
        except Exception:
            pass
        assert sent.get("model") == "vendor/m", "the request never reached the provider"
        assert "reasoning_effort" not in sent


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", ["null", "[]", '"secret"', '{"choices":1}', '{"choices":[null]}',
                                     '{"choices":[{"delta":{"tool_calls":[null]}}]}', '{broken'])
@pytest.mark.parametrize("kind", ["claude", "deepseek"])
async def test_malformed_provider_envelopes_are_total_and_content_free(kind, payload):
    provider = llm_factory.build_provider(ProviderConfig(kind, "model", "https://example", "secret"))
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, _sse(f"data: {payload}"))),
        system_prompt="private prompt", messages=[], tools=[], options={},
    ))
    assert any(e["type"] == llm_base.EV_ERROR for e in events)
    assert not any(e["type"] in (llm_base.EV_TOOL, llm_base.EV_DONE) for e in events)
    assert "secret" not in json.dumps(events)
    assert "private prompt" not in json.dumps(events)


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["claude", "deepseek"])
async def test_http_200_prompt_block_is_never_retried(kind):
    provider = llm_factory.build_provider(ProviderConfig(kind, "model", "https://example", "secret"))
    session = _FakeSession(_FakeResp(200, _sse('data: {"promptFeedback":{"blockReason":"SAFETY"}}')))
    events = await _collect(agent_turn._stream_turn_resilient(
        provider, session, system_prompt="s", messages=[], tools=[], options={}, cancel=asyncio.Event()))
    assert len(session.calls) == 1
    assert events[-1]["code"] == "provider_blocked"
    assert events[-1]["retryable"] is False


@pytest.mark.asyncio
async def test_groq_in_stream_tool_use_failure_is_an_invalid_call_not_a_block():
    """Groq streams tool_use_failed in place of a call it rejects; the model erred, so it is retried.

    Reported as a provider block it read as a policy refusal and ended the turn.
    """
    error = ('data: {"error":{"message":"Tool choice is none, but model called a tool","type":"invalid_request_error",'
             '"code":"tool_use_failed","failed_generation":"{\\"name\\": \\"x\\"}","status_code":400}}')
    provider = OpenAICompatProvider(ProviderConfig("groq", "model", "https://example", "key"))
    replies = iter([_FakeResp(200, _sse(error)), _FakeResp(200, _sse(
        'data: {"choices":[{"delta":{"content":"Done."},"finish_reason":"stop"}]}', "data: [DONE]"))])
    session = _FakeSession(_FakeResp())
    post = session.post
    session.post = lambda *args, **kwargs: (post(*args, **kwargs), next(replies))[1]
    events = await _collect(agent_turn._stream_turn_resilient(
        provider, session, system_prompt="s", messages=[], tools=[], options={}, cancel=asyncio.Event()))
    assert len(session.calls) == 2
    assert [e["text"] for e in events if e["type"] == llm_base.EV_TEXT] == ["Done."]
    single = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, _sse(error))),
                                                 system_prompt="s", messages=[], tools=[], options={}))
    failure = next(e for e in single if e["type"] == llm_base.EV_ERROR)
    assert failure["code"] == "bad_tool_call" and failure["retryable"] is True
    assert "failed_generation" not in json.dumps(single) and '"x"' not in json.dumps(single)


@pytest.mark.asyncio
async def test_valid_json_tool_without_terminal_stream_never_dispatches():
    provider = OpenAICompatProvider(ProviderConfig("deepseek", "model", "https://example", "key"))
    body = _sse('data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"a","function":{"name":"call_service","arguments":"{}"}}]}}]}')
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)),
                         system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["code"] == "provider_incomplete"
    assert not any(e["type"] == llm_base.EV_TOOL for e in events)


@pytest.mark.asyncio
async def test_claude_bad_arguments_never_dispatch_their_placeholder():
    body = _sse(
        'data: {"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"a","name":"call_service"}}',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{private"}}',
        'data: {"type":"content_block_stop","index":0}',
        'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"}}',
        'data: {"type":"message_stop"}',
    )
    provider = ClaudeProvider(ProviderConfig("claude", "model", "https://example", "key"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)),
                         system_prompt="s", messages=[], tools=[], options={}))
    invalid = events[-1]
    assert invalid["type"] == llm_base.EV_INVALID_TOOLS
    # The `{}` exists only in replayed history; nothing is dispatchable.
    assert not any(e["type"] in (llm_base.EV_TOOL, llm_base.EV_DONE) for e in events)
    assert invalid["assistant_msg"]["content"] == [{"type": "tool_use", "id": "a", "name": "call_service", "input": {}}]
    # The hand-back names position and structure, never the model's own text.
    assert "not valid JSON" in invalid["results"][0]["result_text"]
    assert "private" not in json.dumps(events)


@pytest.mark.asyncio
async def test_schema_retry_count_and_dispatch_boundary():
    error = {"type": llm_base.EV_ERROR, "code": "provider_malformed", "retryable": True}
    for dispatched, write_started, expected in [(False, False, 3), (True, False, 1), (True, True, 1)]:
        provider = _ScriptedProvider([[error]] * 5)
        with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0):
            events = await _collect(agent_turn._stream_turn_resilient(
                provider, None, system_prompt="s", messages=[], tools=[], options={},
                cancel=asyncio.Event(), dispatch_started=dispatched, write_started=write_started))
        assert provider.i == expected
        if dispatched:
            assert (events[-1].get("outcome") == "outcome_unknown") is write_started
            assert events[-1]["retryable"] is False


@pytest.mark.asyncio
async def test_cancel_interrupts_retry_backoff_without_another_request():
    provider = _ScriptedProvider([[{"type": llm_base.EV_ERROR, "code": "network", "retryable": True}]] * 3)
    cancel = asyncio.Event()
    async def stop():
        await asyncio.sleep(0.01)
        cancel.set()
    stopper = asyncio.create_task(stop())
    await asyncio.wait_for(_collect(agent_turn._stream_turn_resilient(
        provider, None, system_prompt="s", messages=[], tools=[], options={}, cancel=cancel)), timeout=0.5)
    await stopper
    assert provider.i == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("task_cancel", [False, True])
async def test_cancel_closes_a_silent_provider_stream(task_cancel):
    entered = asyncio.Event()
    closed = asyncio.Event()
    async def stream():
        try:
            entered.set()
            await asyncio.Event().wait()
            yield {}
        finally:
            closed.set()
    cancel = asyncio.Event()
    task = asyncio.create_task(_collect(agent_turn._cancelable_provider_events(stream(), cancel)))
    await entered.wait()
    if task_cancel:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    else:
        cancel.set()
        await asyncio.wait_for(task, 0.5)
    assert closed.is_set()


@pytest.mark.asyncio
@pytest.mark.parametrize('tool_name', ['get_state', 'call_service'])
async def test_provider_failure_after_dispatch_retains_only_write_uncertainty(hass, tool_name):
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "a", "name": tool_name, "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_ERROR, "code": "network", "retryable": True}],
    ])
    data = _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    dispatch = AsyncMock(return_value=({"result": {"content": []}}, tool_name, tool_name, "allowed"))
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        await async_run_agent_turn(hass=hass, data=data, access_key=access_key, provider=provider,
            session=None, messages=[], options={}, client_ip="agentcli", base_url="http://h",
            emit=emit, cancel=asyncio.Event())
    assert provider.i == 2
    dispatch.assert_awaited_once()
    errors = [body for name, body in events if name == 'error']
    assert len(errors) == 1 and errors[0]['retryable'] is False
    if tool_name == 'call_service':
        assert data.agent_recovery.blocks(access_key.id)
        assert data.agent_recovery.records(access_key.id)[0]["dispatch_result"] == "received"
        assert errors[0]['code'] == 'provider_after_dispatch'
        assert errors[0]['outcome'] == 'outcome_unknown'
    else:
        assert not data.agent_recovery.blocks(access_key.id)
        assert not data.agent_recovery.records(access_key.id)
        assert errors[0]['code'] == 'network'
        assert errors[0].get('outcome') != 'outcome_unknown'


@pytest.mark.asyncio
async def test_split_utf8_provider_bytes_preserve_text():
    provider = OpenAICompatProvider(ProviderConfig("deepseek", "m", "http://h", "k"))
    body = _sse('data: {"choices":[{"delta":{"content":"你好世界"},"finish_reason":"stop"}]}')
    response = _FakeResp(200, body)
    response.content = _FakeContent(body, chunk=1)
    events = await _collect(provider.stream_turn(_FakeSession(response), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["assistant_msg"]["content"] == "你好世界"


@pytest.mark.asyncio
async def test_explicit_transient_sse_error_is_distinct_from_policy_block():
    provider = ClaudeProvider(ProviderConfig("claude", "m", "http://h", "k"))
    body = _sse('data: {"type":"error","error":{"type":"overloaded_error","message":"private prompt"}}')
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["code"] == "provider_transient"
    assert events[-1]["retryable"] is True
    assert "private prompt" not in json.dumps(events)


@pytest.mark.asyncio
@pytest.mark.parametrize(("error_type", "code", "retryable"), [
    # Anthropic's errors page: retry an internal error or a timeout.
    ("api_error", "provider_transient", True),
    ("timeout_error", "provider_transient", True),
    ("invalid_request_error", "provider_blocked", False),
])
async def test_claude_mid_stream_errors_are_classified_by_type(error_type, code, retryable):
    provider = ClaudeProvider(ProviderConfig("claude", "m", "http://h", "k"))
    body = _sse(f'data: {{"type":"error","error":{{"type":"{error_type}","message":"x"}}}}')
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert (events[-1]["code"], events[-1]["retryable"]) == (code, retryable)


@pytest.mark.asyncio
@pytest.mark.parametrize("error_code", ["enforced_spend_limit_reached", "contract_spend_limit_reached"])
async def test_claude_mid_stream_spend_cap_is_out_of_credit_not_a_rate_limit(error_code):
    # Anthropic names the cause in details.error_code; the type alone says rate limit.
    provider = ClaudeProvider(ProviderConfig("claude", "m", "http://h", "k"))
    body = _sse('data: ' + json.dumps({"type": "error", "error": {
        "type": "rate_limit_error", "message": "You have reached your API usage limits.",
        "details": {"error_code": error_code}}}))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert (events[-1]["code"], events[-1]["retryable"]) == ("quota", False)


@pytest.mark.parametrize("code", ["server_shutting_down", "service_overloaded", "backend_unavailable"])
def test_meta_mid_stream_unavailability_is_transient(code):
    with pytest.raises(llm_base._ProviderResponseError) as raised:
        llm_base._provider_object(json.dumps({"error": {"code": code, "message": "x"}}))
    assert raised.value.code == "provider_transient" and raised.value.retryable is True


@pytest.mark.asyncio
@pytest.mark.parametrize("arguments", [None, False, [], {}, 0, "[]", "false", "null"])
async def test_non_object_tool_input_never_becomes_an_empty_action(arguments):
    provider = OpenAICompatProvider(ProviderConfig("deepseek", "m", "http://h", "k"))
    chunk = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "t", "function": {
        "name": "call_service", "arguments": arguments,
    }}]}, "finish_reason": "tool_calls"}]}
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, _sse('data: '+json.dumps(chunk)))),
        system_prompt="s", messages=[], tools=[], options={}))
    assert any(e["type"] == llm_base.EV_ERROR for e in events)
    assert not any(e["type"] in (llm_base.EV_TOOL, llm_base.EV_DONE) for e in events)


@pytest.mark.asyncio
@pytest.mark.parametrize("initial", [[], None, False, {"entity_id": "light.x"}])
async def test_claude_initial_tool_input_is_validated_and_preserved(initial):
    provider = ClaudeProvider(ProviderConfig("claude", "m", "http://h", "k"))
    start = {"type": "content_block_start", "index": 0, "content_block": {
        "type": "tool_use", "id": "t", "name": "get_state", "input": initial,
    }}
    body = _sse('data: '+json.dumps(start),
        'data: {"type":"content_block_stop","index":0}',
        'data: {"type":"message_delta","delta":{"stop_reason":"tool_use"}}',
        'data: {"type":"message_stop"}')
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)),
        system_prompt="s", messages=[], tools=[], options={}))
    calls = [e for e in events if e["type"] == llm_base.EV_TOOL]
    if isinstance(initial, dict):
        assert calls[0]["input"] == initial
    else:
        assert not calls
        assert events[-1]["type"] == llm_base.EV_ERROR


@pytest.mark.asyncio
async def test_unreconciled_action_cannot_be_reported_complete_by_a_new_model_turn(hass):
    data = _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    await data.agent_recovery.begin(access_key.id, "call_service", "old")
    data.agent_recovery.interrupted("old")
    provider = _ScriptedProvider([[{"type": llm_base.EV_TEXT, "text": "All done."}, _done("end_turn")]])
    emit = AsyncMock()
    await async_run_agent_turn(hass=hass, data=data, access_key=access_key, provider=provider, session=None,
        messages=[], options={}, client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event())
    assert provider.i == 0
    assert emit.await_args_list[0].args[1]["code"] == "outcome_unknown"
    result = await agent_turn._run_headless_turn(hass, data, access_key, provider, None, "http://h",
        system="s", seed="retry", client_ip="voice", max_iterations=2)
    assert result.outcome == agent_turn.TURN_OUTCOME_UNKNOWN
    assert result.text == ""
    assert provider.i == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(("site", "host"), [
    ("singapore", "tokenhub-intl.tencentcloudmaas.com"),
    ("guangzhou", "tokenhub.tencentcloudmaas.com"),
    ("silicon_valley", "tokenhub-us.tencentcloudmaas.com"),
])
async def test_tencent_site_persists_and_routes_validation_catalog_and_chat(site, host):
    cfg = await agent_chat_views._probe_config("tencent", {
        "api_key": "site-key", "endpoint_id": site, "base_url": "https://ignored.invalid",
    })
    assert isinstance(cfg, ProviderConfig)
    assert cfg.base_url == f"https://{host}/v1"
    stored = agent_chat_views._stored_setup_config(cfg, "hy3")
    assert "base_url" not in stored
    store = llm_accounts.AgentCliStore(AsyncMock())
    instance_id = await store.add("tencent", stored)
    restored = store.resolve(instance_id)
    assert restored.base_url == cfg.base_url
    provider = llm_factory.build_provider(restored)
    session = _FakeSession(_FakeResp(json_data={"data": [{"id": "hy3", "status": "online"}]}))
    assert await provider.validate(session) == (True, "")
    assert await provider.list_models(session) == ["hy3"]
    assert all(call[1]["url"] == f"https://{host}/v1/models" for call in session.calls)
    assert provider._chat_url() == f"https://{host}/v1/chat/completions"
    assert provider._headers()["Authorization"] == "Bearer site-key"
    assert "site-key" not in json.dumps(store.list_instances())


@pytest.mark.asyncio
async def test_tencent_site_validation_and_duplicate_identity():
    default = await agent_chat_views._probe_config("tencent", {"api_key": "key"})
    assert default.endpoint_id == "singapore"
    invalid = await agent_chat_views._probe_config("tencent", {"api_key": "key", "endpoint_id": "unknown"})
    assert isinstance(invalid, llm_base.ProbeConfigError)
    store = llm_accounts.AgentCliStore(AsyncMock())
    await store.add("tencent", {"api_key": "key"})
    with pytest.raises(llm_accounts.DuplicateProviderError):
        await store.add("tencent", {"api_key": "key", "endpoint_id": "singapore"})
    await store.add("tencent", {"api_key": "key", "endpoint_id": "guangzhou"})
    assert {row["name"] for row in store.list_instances()} == {
        "Tencent Cloud TokenHub (Singapore)", "Tencent Cloud TokenHub (Guangzhou)",
    }
    # A second key on one site shares kind and site, so its ID tells the two apart.
    first = next(row["id"] for row in store.list_instances() if row["endpoint_id"] is None)
    second = await store.add("tencent", {"api_key": "other", "endpoint_id": "singapore"})
    assert {row["name"] for row in store.list_instances()} == {
        f"Tencent Cloud TokenHub (Singapore, {first[:8]})", f"Tencent Cloud TokenHub (Singapore, {second[:8]})",
        "Tencent Cloud TokenHub (Guangzhou)",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["mimo", "tencent"])
async def test_new_provider_catalog_excludes_non_chat_and_offline_models(kind):
    rows = [
        {"id": "mimo-v2.5-pro", "status": "online"},
        {"id": "mimo-v2.5-asr", "status": "online"},
        {"id": "mimo-v2.5-tts", "status": "online"},
        {"id": "kinfra-text-embedding-0.6b", "status": "online"},
    ]
    cfg = ProviderConfig(kind, "mimo-v2.5-asr", llm_accounts._default_base_url(kind), "key")
    provider = llm_factory.build_provider(cfg)
    session = _FakeSession(_FakeResp(json_data={"data": rows}))
    assert await provider.list_models(session) == ["mimo-v2.5-pro"]
    session = _FakeSession(_FakeResp(json_data={"data": rows[1:]}))
    assert await provider.list_models(session) == []
    if kind == "tencent":
        session = _FakeSession(_FakeResp(json_data={"data": [
            {"id": "hy3", "status": "online"},
            {"id": "retired", "status": "offline"},
            {"id": "retiring", "status": "pre-offline"},
        ]}))
        assert await provider.list_models(session) == ["hy3"]


@pytest.mark.asyncio
@pytest.mark.parametrize('thinking', [True, False])
async def test_deepseek_hidden_reasoning_survives_tool_and_text_rounds(thinking):
    provider = OpenAICompatProvider(ProviderConfig('deepseek','deepseek-flash','https://d','key'))
    messages = []
    for tool_round in [True, False]:
        delta = {'reasoning_content':'protocol reasoning'}
        if tool_round:
            delta['tool_calls'] = [{'index':0,'id':'read','function':{'name':'get_state','arguments':'{}'}}]
        else:
            delta['content'] = 'answer'
        frame = {'choices':[{'delta':delta,'finish_reason':'tool_calls' if tool_round else 'stop'}]}
        session = _FakeSession(_FakeResp(body=_sse('data: '+json.dumps(frame), 'data: [DONE]')))
        events = await _collect(provider.stream_turn(session,system_prompt='s',messages=messages,
                                                     tools=[],options={'show_thinking':thinking}))
        done = next(e for e in events if e['type']==llm_base.EV_DONE)
        provider.append_assistant(messages,done['assistant_msg'])
        assert messages[-1]['reasoning_content']=='protocol reasoning'
        if tool_round:
            provider.append_tool_results(messages,[{'tool_use_id':'read','tool_name':'get_state','content':'ok'}])
        else:
            replayed = session.calls[-1][1]['json']['messages']
            assert replayed[1]['reasoning_content']=='protocol reasoning'
        assert any(e['type']==llm_base.EV_THINKING for e in events) is thinking


@pytest.mark.asyncio
@pytest.mark.parametrize("thinking", [True, False])
async def test_mimo_thinking_and_tool_reasoning_round_trip(thinking):
    cfg = await agent_chat_views._probe_config("mimo", {"api_key": "key", "model": "mimo-v2.5-pro"})
    assert cfg.base_url == "https://api.xiaomimimo.com/v1"
    provider = llm_factory.build_provider(cfg)
    frame = {"choices": [{"delta": {"reasoning_content": "inspect", "tool_calls": [
        {"index": 0, "id": "tool-1", "function": {"name": "get_state", "arguments": "{}"}},
    ]}, "finish_reason": "tool_calls"}]}
    session = _FakeSession(_FakeResp(body=_sse("data: " + json.dumps(frame), "data: [DONE]")))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": thinking, "temperature": 0.7},
    ))
    sent = session.calls[-1][1]["json"]
    assert sent["thinking"] == {"type": "enabled" if thinking else "disabled"}
    assert ("temperature" in sent) is (not thinking)
    assert "reasoning_effort" not in sent
    assert "tool_stream" not in sent
    done = next(event for event in events if event["type"] == llm_base.EV_DONE)
    messages = []
    provider.append_assistant(messages, done["assistant_msg"])
    provider.append_tool_results(messages, [{"tool_use_id": "tool-1", "tool_name": "get_state", "content": "ok"}])
    assert messages[0]["reasoning_content"] == "inspect"
    assert messages[1]["tool_call_id"] == "tool-1"
    await _collect(provider.stream_turn(session, system_prompt="s", messages=messages, tools=[], options={}))
    assert session.calls[-1][1]["json"]["messages"][1]["reasoning_content"] == "inspect"
    await provider.probe_option(session, {"temperature": 0.7})
    assert session.calls[-1][1]["json"]["max_completion_tokens"] == 1
    assert "max_tokens" not in session.calls[-1][1]["json"]


@pytest.mark.asyncio
async def test_tencent_replays_reasoning_without_inventing_provider_specific_flags():
    provider = llm_factory.build_provider(ProviderConfig(
        "tencent", "hy3", llm_accounts._default_base_url("tencent"), "key",
    ))
    frame = {"choices": [{"delta": {"reasoning_content": "reason", "content": "answer"}, "finish_reason": "stop"}]}
    session = _FakeSession(_FakeResp(body=_sse("data: " + json.dumps(frame), "data: [DONE]")))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"effort": "high"},
    ))
    sent = session.calls[-1][1]["json"]
    assert sent["reasoning_effort"] == "high"
    assert "thinking" not in sent and "tool_stream" not in sent
    done = next(event for event in events if event["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["reasoning_content"] == "reason"
    assert done["assistant_msg"]["content"] == "answer"


@pytest.mark.asyncio
async def test_cerebras_keeps_its_reasoning_and_sends_it_back_as_reasoning():
    """Cerebras documents an assistant message's earlier reasoning under `reasoning`."""
    provider = llm_factory.build_provider(ProviderConfig(
        "cerebras", "inkling-2-small", llm_accounts._default_base_url("cerebras"), "key"))
    frame = {"choices": [{"delta": {"reasoning": "reason", "content": "answer"}, "finish_reason": "stop"}]}
    session = _FakeSession(_FakeResp(body=_sse("data: " + json.dumps(frame), "data: [DONE]")))
    history = [{"role": "user", "content": "q"},
               {"role": "assistant", "content": "a", "reasoning_content": "earlier"},
               {"role": "user", "content": "q2"}]
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=history, tools=[], options={}))
    sent = session.calls[-1][1]["json"]["messages"]
    assert sent[2] == {"role": "assistant", "content": "a", "reasoning": "earlier"}
    assert history[1]["reasoning_content"] == "earlier"
    done = next(event for event in events if event["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["reasoning_content"] == "reason"


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["local_shadow", "hybrid", "auto"])
@pytest.mark.parametrize("chat_mode", ["off", "local", "hybrid", "auto"])
async def test_decision_account_admin_catalog_isolated_and_delete_clears_binding(hass, access_key_store, mode, chat_mode):
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.data import PhoenixData
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    store = llm_accounts.AgentCliStore(AsyncMock())
    account = await store.add('typesafe', {'api_key':'decision-private-key','model':'jev-latest'})
    chat = await store.add('deepseek', {'api_key':'chat-private-key','model':'chat'})
    await access_key_store.async_patch_settings(decision_provider_id=account,decision_shadow_enabled=True,
                                          voice_agent_routing_mode=mode, agentcli_routing_mode=chat_mode,
                                          agentcli_routing_shadow_enabled=True)
    view = agent_chat_views.PhoenixAgentCliProvidersView(); view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)):
        for purpose, expected in [('conversation',[chat]), ('decision',[account])]:
            request = _admin_request(); request.query = {'purpose':purpose}
            result = json.loads((await view.get(request)).body)
            assert [item['id'] for item in result['instances']] == expected
            assert 'private-key' not in json.dumps(result)
        delete = agent_chat_views.PhoenixAgentCliProviderView(); delete.hass = hass
        assert (await delete.delete(_admin_request(), instance_id=account)).status == 200
    assert not access_key_store.get_settings().decision_shadow_enabled
    assert access_key_store.get_settings().decision_provider_id is None
    assert access_key_store.get_settings().voice_agent_routing_mode == ("off" if mode == "hybrid" else mode)
    assert access_key_store.get_settings().agentcli_routing_mode == ("off" if chat_mode == "hybrid" else chat_mode)
    # Chat shadow ends with a routing mode the removal turns off, and stays otherwise.
    assert access_key_store.get_settings().agentcli_routing_shadow_enabled is ("hybrid" not in (mode, chat_mode))
    assert store.resolve(chat).model == 'chat'


@pytest.mark.parametrize('kind', ['typesafe'])
@pytest.mark.parametrize('model', ['real-model', 'abcdefg', '', None, ['real-model']])
async def test_decision_create_requires_advertised_model(hass, kind, model):
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider

    store = llm_accounts.AgentCliStore(AsyncMock())
    view = agent_chat_views.PhoenixAgentCliProvidersView()
    view.hass = hass
    request = _admin_request({
        'kind': kind, 'api_key': 'private-key', 'base_url': 'http://localhost:8000/v1', 'model': model,
    })
    catalog = {'data': [{'id': 'real-model'}]}
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch.object(agent_chat_views, '_validate_base_url', AsyncMock(return_value=None)),
          patch.object(DecisionProvider, '_request', AsyncMock(return_value=catalog)) as transport):
        response = await view.post(request)
    assert response.status == (201 if model == 'real-model' else 400)
    assert bool(store.list_instances()) == (model == 'real-model')
    assert all(call.args[1:3] == ('GET', 'models')
               for call in transport.await_args_list)
    assert 'private-key' not in response.text


@pytest.mark.parametrize('kind', ['typesafe'])
async def test_decision_discovery_requires_key_but_not_model(hass, kind):
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider

    store = llm_accounts.AgentCliStore(AsyncMock())
    view = agent_chat_views.PhoenixAgentCliProbeView()
    view.hass = hass
    request = _admin_request({'kind': kind, 'api_key': 'private-key'})
    catalog = {'data': [{'id': 'jev-latest'}]}
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch.object(agent_chat_views, '_validate_base_url', AsyncMock(return_value=None)),
          patch.object(DecisionProvider, '_request', AsyncMock(return_value=catalog)) as transport):
        response = await view.post(request)
    body = json.loads(response.body)
    assert body['ok'] and body['models'] == ['jev-latest']
    assert not store.list_instances()
    assert all(call.args[1:3] == ('GET', 'models')
               for call in transport.await_args_list)


async def test_a_decision_catalog_failure_after_validation_answers_connection_failed(hass):
    from custom_components.phoenix_mcp.routing.decision_types import DecisionError

    store = llm_accounts.AgentCliStore(AsyncMock())
    view = agent_chat_views.PhoenixAgentCliProbeView()
    view.hass = hass
    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    provider.list_models = AsyncMock(side_effect=DecisionError('unavailable'))
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch.object(agent_chat_views, '_build_setup_provider', return_value=provider)):
        response = await view.post(_admin_request({'kind': 'typesafe', 'api_key': 'private-key'}))
    body = json.loads(response.body)
    assert response.status == 200
    assert body == {'ok': False, 'error': 'Connection failed.',
                    'message_key': 'adminError.providerConnectionFailedNoDetail', 'models': []}
    assert not store.list_instances()


@pytest.mark.parametrize('case', ['valid', 'unlisted', 'offline', 'deleted', 'changed'])
async def test_decision_model_edits_validate_before_save_and_recheck_account(hass, access_key_store, case):
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.routing.decision_types import DecisionError
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider

    hass.data[DOMAIN] = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    store = llm_accounts.AgentCliStore(AsyncMock())
    account = await store.add('typesafe', {'api_key': 'private-key', 'model': 'old-model'})
    view = agent_chat_views.PhoenixAgentCliProviderView()
    view.hass = hass
    request = _admin_request({'model': 'new-model' if case != 'unlisted' else 'abcdefg'})
    async def models(*args, **kwargs):
        if case == 'offline': raise DecisionError('unavailable')
        if case == 'deleted': await store.delete(account)
        if case == 'changed': await store.set_model(account, 'other-model')
        return {'models': [{'name': 'new-model'}]}
    with (patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)),
          patch.object(DecisionProvider, '_request', AsyncMock(side_effect=models))):
        response = await view.patch(request, instance_id=account)
    assert response.status == (200 if case == 'valid' else 409 if case in ('deleted', 'changed') else 400)
    if case in ('deleted', 'changed'):
        assert json.loads(response.body)['error'] == 'conflict'
    assert 'private-key' not in response.text
    if case == 'deleted': assert store.get(account) is None
    else: assert store.get(account)['model'] == ('new-model' if case == 'valid' else 'other-model' if case == 'changed' else 'old-model')


@pytest.mark.parametrize('kind', ['typesafe'])
async def test_legacy_numeric_flags_are_inert_and_model_changes_invalidate_plans(hass, kind):
    backing = AsyncMock()
    backing.async_load.return_value = {'instances': {'legacy': {
        'kind': kind, 'api_key': 'private-key', 'model': 'model-a', 'base_url': 'http://server/v1',
        'decision_numeric_enabled': True, 'decision_numeric_categories': ['light_brightness'],
        'decision_routing_revision': 'old-revision',
    }}}
    with patch.object(llm_accounts, 'DurableStore', return_value=backing):
        store = await llm_accounts.AgentCliStore.async_create(hass)
    hass.data['_phoenix_agentcli_store'] = store
    assert not hasattr(store.resolve('legacy', purpose='decision'), 'decision_numeric_enabled')
    assert 'decision_numeric_enabled' not in store.list_instances()[0]
    assert 'private-key' not in json.dumps(store.list_instances())
    first = llm_accounts.decision_account_fingerprint(hass, 'legacy')
    await store.set_model('legacy', 'model-a')
    assert llm_accounts.decision_account_fingerprint(hass, 'legacy') == first
    await store.set_model('legacy', 'model-b')
    await store.set_model('legacy', 'model-a')
    assert llm_accounts.decision_account_fingerprint(hass, 'legacy') != first


@pytest.mark.parametrize('body', [
    {'decision_numeric_enabled': True, 'expected_model': 'test-model'},
    {'decision_numeric_enabled': False, 'expected_model': 'test-model'},
    {'model': 'test-model', 'decision_numeric_enabled': True},
])
async def test_obsolete_numeric_patch_is_rejected_without_mutation(hass, body):
    view = agent_chat_views.PhoenixAgentCliProviderView()
    view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store") as store:
        response = await view.patch(_admin_request(body), instance_id='account')
    assert response.status == 400
    assert json.loads(response.text)['message_key'] == 'adminError.unknownFields'
    store.assert_not_called()


@pytest.mark.parametrize("kind", [
    kind for kind, definition in llm_accounts.PROVIDER_DEFINITIONS.items()
    if any(field.id == "api_key" for field in definition.fields)
])
@pytest.mark.parametrize("bad_key", ["x" * 4097, "key\rvalue", "key\nvalue", "key\x00value", "key\x7fvalue", ["key"]])
async def test_all_provider_key_inputs_refuse_before_setup(hass, kind, bad_key):
    view = agent_chat_views.PhoenixAgentCliProvidersView()
    view.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store") as store:
        response = await view.post(_admin_request({"kind": kind, "api_key": bad_key}))
    assert response.status == 400
    assert json.loads(response.text)["error"] == "invalid_request"
    store.assert_not_called()


@pytest.mark.parametrize("kind", ["claude", "chatgpt", "typesafe"])
async def test_provider_key_length_boundary_is_accepted(kind):
    with patch.object(agent_chat_views, "_validate_base_url", AsyncMock(return_value=None)):
        cfg = await agent_chat_views._probe_config(kind, {
            "api_key": "k" * 4096, "base_url": "https://example.com/v1", "model": "model",
        })
    assert isinstance(cfg, ProviderConfig)
    assert len(cfg.api_key) == 4096


@pytest.mark.parametrize("kind", ["claude", "minimax", "chatgpt", "ollama"])
async def test_provider_validation_refuses_value_error_without_secret_echo(kind):
    provider = llm_factory.build_provider(ProviderConfig(kind, "model", "https://example.com", "key"))
    session = MagicMock()
    session.get.side_effect = ValueError("private provider setting")
    ok, message = await provider.validate(session)
    assert not ok
    assert message == "Invalid provider connection settings."
    assert "private" not in message
    session.get.assert_called_once()


@pytest.mark.asyncio
async def test_deleting_the_default_decision_account_passes_the_default_on_but_stays_off(hass, access_key_store):
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.data import PhoenixData
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    store = llm_accounts.AgentCliStore(AsyncMock())
    first = await store.add("typesafe", {"api_key": "k1", "model": "jev-latest"})
    second = await store.add("typesafe", {"api_key": "k2", "model": "jev-latest"})
    await access_key_store.async_patch_settings(decision_provider_id=first, decision_provider_default_id=first,
                                                ai_task_decisions_enabled=True, ai_task_decisions_access_key_id="k")
    data.async_sync_ai_task = MagicMock()
    delete = agent_chat_views.PhoenixAgentCliProviderView(); delete.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)):
        assert (await delete.delete(_admin_request(), instance_id=first)).status == 200
    settings = access_key_store.get_settings()
    assert settings.ai_task_decisions_enabled is False
    data.async_sync_ai_task.assert_called_once_with()
    # One account must stay selected while any exists; using it is a separate switch.
    assert settings.decision_provider_default_id == second
    assert settings.decision_provider_id is None
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)):
        assert (await delete.delete(_admin_request(), instance_id=second)).status == 200
    assert access_key_store.get_settings().decision_provider_default_id is None


def test_older_settings_with_only_an_active_decision_account_select_it_as_default():
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    loaded = GlobalSettings.from_dict({"decision_provider_id": "abc"})
    assert loaded.decision_provider_default_id == "abc"
    assert GlobalSettings.from_dict({}).decision_provider_default_id is None
    off = GlobalSettings.from_dict({"decision_provider_default_id": "abc", "decision_provider_id": None})
    assert off.decision_provider_default_id == "abc" and off.decision_provider_id is None


@pytest.mark.asyncio
async def test_scheduled_catalog_refresh_honours_the_operator_settings(hass, access_key_store):
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.data import PhoenixData
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    store = llm_accounts.AgentCliStore(AsyncMock())
    fresh = await store.add("claude", {"api_key": "a"})
    stale = await store.add("deepseek", {"api_key": "b"})
    new = await store.add("groq", {"api_key": "c"})
    now = llm_base.utcnow()
    await store.set_catalog(fresh, ["m"], {}, (now - timedelta(hours=2)).isoformat())
    await store.set_catalog(stale, ["m"], {}, (now - timedelta(hours=30)).isoformat())

    async def refreshed(**settings):
        await access_key_store.async_patch_settings(**settings)
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
             patch.object(agent_chat_views, "async_refresh_catalog", AsyncMock()) as refresh:
            await agent_chat_views.async_refresh_all_catalogs(hass)
        return {call.args[1] for call in refresh.await_args_list}

    # Default: every 24 hours, so only the 30-hour-old catalogue and the missing one.
    assert await refreshed() == {stale, new}
    # A longer period leaves the stale one alone, but a missing catalogue is never optional.
    assert await refreshed(provider_catalog_refresh_hours=48) == {new}
    # The shortest period (6 hours) still leaves a 2-hour-old catalogue alone.
    assert await refreshed(provider_catalog_refresh_hours=6) == {stale, new}
    # Checks off: only the account that has no catalogue yet.
    assert await refreshed(provider_catalog_refresh_enabled=False, provider_catalog_refresh_hours=6) == {new}


# --------------------------------------------------------------------------- #
# Tool schemas as providers receive them
# --------------------------------------------------------------------------- #

def _full_catalog() -> list[dict]:
    from custom_components.phoenix_mcp.tool_defs import (
        _ENTITY_TOOL_DEFS,
        _NATIVE_TOOL_DEFS,
        _SYSTEM_TOOL_DEFS,
    )
    return [*_ENTITY_TOOL_DEFS, *_NATIVE_TOOL_DEFS, *_SYSTEM_TOOL_DEFS]


def _sent_schemas(kind: str, catalog: list[dict]) -> list[tuple[str, dict]]:
    provider = llm_factory.build_provider(ProviderConfig(kind, "m", "https://x", "k"))
    return [(tool.get("name") or tool["function"]["name"], tool.get("input_schema") or tool["function"]["parameters"])
            for tool in provider.format_tools(catalog)]


def _nested(schema: dict):
    """Yield every nested subschema with its path, the root excluded."""
    def walk(node, path):
        if not isinstance(node, dict):
            return
        if path:
            yield path, node
        for name, sub in (node.get("properties") or {}).items():
            yield from walk(sub, f"{path}.{name}")
        for key in ("items", "additionalProperties"):
            if isinstance(node.get(key), dict):
                yield from walk(node[key], f"{path}.{key}")
        for key in ("anyOf", "oneOf", "allOf"):
            for index, sub in enumerate(node.get(key) or []):
                yield from walk(sub, f"{path}.{key}[{index}]")
    yield from walk(schema, "")


@pytest.mark.parametrize("kind", sorted(k for k, d in llm_accounts.PROVIDER_DEFINITIONS.items() if d.purpose == "conversation"))
def test_every_provider_receives_schemas_strict_validators_accept(kind):
    """Several providers refuse the WHOLE request over one tool.

    Anthropic, and OpenAI even without strict mode, refuse a top-level anyOf,
    oneOf or allOf; gateways forward it unchanged. xAI's strict rules close an
    object that does not say it is open, and Kimi refuses any keyword beside a
    type list. The schemas are valid JSON Schema, so a metaschema check cannot
    catch any of it.
    """
    catalog = _full_catalog()
    before = json.dumps(catalog, sort_keys=True)
    assert any(key in tool["inputSchema"] for tool in catalog for key in ("anyOf", "oneOf", "allOf"))
    for name, schema in _sent_schemas(kind, catalog):
        assert schema.get("type") == "object" and schema.get("additionalProperties") is False, name
        assert not {"anyOf", "oneOf", "allOf"} & set(schema), name
        for path, sub in _nested(schema):
            if sub.get("type") == "object":
                assert "additionalProperties" in sub, f"{name}{path}"
            if isinstance(sub.get("type"), list):
                assert "additionalProperties" not in sub, f"{name}{path}"
    # The published catalog is never mutated by adapting it.
    assert json.dumps(catalog, sort_keys=True) == before


def test_lowered_combinators_keep_every_property_and_state_each_rule():
    schema = {
        "type": "object", "additionalProperties": False, "required": ["level"],
        "properties": {"name": {"type": "string"}, "level": {"type": "integer"},
                       "data": {"type": "object", "description": "Free-form."},
                       "any": {"type": ["object", "null"]}},
        "allOf": [
            {"anyOf": [{"required": ["name"]}, {"required": ["area"]}]},
            {"properties": {"area": {"type": "string"}}, "required": ["mode"]},
        ],
        "oneOf": [{"required": ["a"]}, {"required": ["b", "c"]}],
    }
    original = json.loads(json.dumps(schema))
    tool = {"name": "t", "description": "Sets a thing", "inputSchema": schema}
    expected = {
        "type": "object", "additionalProperties": False, "required": ["level", "mode"],
        "properties": {"name": {"type": "string"}, "level": {"type": "integer"},
                       "data": {"type": "object", "description": "Free-form.", "additionalProperties": True},
                       "any": {"type": ["object", "null"]}, "area": {"type": "string"}},
    }
    rules = "Sets a thing. Provide exactly one of: a or (b and c). Provide at least one of: name or area."
    claude = ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k")).format_tools([tool])[0]
    openai = OpenAICompatProvider(ProviderConfig("deepseek", "m", "https://d", "k")).format_tools([tool])[0]
    assert claude == {"name": "t", "description": rules, "input_schema": expected}
    assert openai == {"type": "function", "function": {"name": "t", "description": rules, "parameters": expected}}
    assert schema == original
    # A schema that needs nothing is sent as the same object, description untouched.
    plain = {"type": "object", "properties": {"x": {"type": "string"}}, "additionalProperties": False}
    assert ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k")).format_tools(
        [{"name": "p", "description": "Plain", "inputSchema": plain}])[0]["input_schema"] is plain


# --------------------------------------------------------------------------- #
# Provider error detail for administrators
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_a_refused_request_carries_the_provider_sentence_for_the_administrator():
    envelope = {"type": "error", "error": {"type": "invalid_request_error", "message": (
        "tools.17.custom.input_schema: input_schema does not support oneOf, allOf, or anyOf at the top level")}}
    provider = ClaudeProvider(ProviderConfig("claude", "m", "https://x", "k"))
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(400, b"", text_data=json.dumps(envelope))),
        system_prompt="s", messages=[], tools=[], options={}))
    err = events[-1]
    # Not an outage: the same request would be refused again.
    assert err["code"] == "provider_rejected" and err["retryable"] is False
    assert err["message"] == "Provider request failed (HTTP 400)."
    assert err["provider_detail"] == envelope["error"]["message"]


@pytest.mark.parametrize(("body", "expected"), [
    ('{"error": "model not found"}', "model not found"),
    ('{"message": "Insufficient Balance"}', "Insufficient Balance"),
    # Gemini's OpenAI-compatible endpoint wraps its envelope in a one-item list.
    ('[{"error": {"code": 404, "message": "model not found", "status": "NOT_FOUND"}}]', "model not found"),
    ('[{"error": {"message": "a"}}, {"error": {"message": "b"}}]', ""),
    ("<html><body>502 Bad Gateway</body></html>", ""),
    ("not json at all", ""),
    ('{"error": {"message": "   "}}', ""),
])
def test_provider_detail_comes_only_from_an_error_envelope(body, expected):
    assert llm_base._provider_error_detail(body) == expected


def test_provider_detail_is_scrubbed_and_clipped():
    echoed = llm_base._provider_error_detail(json.dumps({"error": {"message": (
        "Incorrect API key provided: sk-proj-abcdefghijklmnopqrstuvwx. Request from 192.168.1.20 refused.")}}))
    assert "sk-proj-abcdefghijklmnop" not in echoed and "192.168.1.20" not in echoed
    assert "<redacted>" in echoed
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROVIDER_DETAIL_CHARS
    long = llm_base._provider_error_detail(json.dumps({"error": {"message": "word " * 400}}))
    assert len(long) <= AGENT_CHAT_PROVIDER_DETAIL_CHARS


@pytest.mark.parametrize("key", [
    "AIza" + "SyA1b2C3d4E5f6G7h8I9j0KlMnOpQrStUvW", "gsk_" + "a1B2c3D4" * 6, "xai-" + "Q9w8E7r6" * 6,
    "nvapi-" + "z1X2c3V4" * 6, "custom.Format+With/Symbols==",
])
def test_provider_detail_never_echoes_a_key(key):
    """Known prefixes are scrubbed in any text; the configured key is removed whatever its shape."""
    for message in (f"Invalid API key provided: {key}", f"The key {key} is not valid"):
        body = json.dumps({"error": {"message": message}})
        assert key not in llm_base._provider_error_detail(body, key)
        failure = llm_base._http_failure("groq", 401, body, code="auth", retryable=False, api_key=key)
        assert key not in failure.get("provider_detail", "")
    if not key.startswith("custom"):
        assert key not in llm_base._provider_error_detail(json.dumps({"error": {"message": f"The key {key} is not valid"}}))


@pytest.mark.asyncio
async def test_provider_detail_reaches_the_panel_but_never_voice_or_ai_task(hass):
    failure = {"type": llm_base.EV_ERROR, "status": 400, "code": "provider_rejected", "retryable": False,
               "message": "Provider request failed (HTTP 400).", "provider_detail": "input_schema does not support oneOf"}
    data = _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(hass=hass, data=data, access_key=access_key, provider=_ScriptedProvider([[failure]]),
            session=None, messages=[], options={}, client_ip="agentcli", base_url="http://h",
            emit=emit, cancel=asyncio.Event())
        result = await agent_turn._run_headless_turn(hass, data, access_key, _ScriptedProvider([[failure]]), None,
            "http://h", system="s", seed="hi", client_ip="voice", max_iterations=2)
    errors = [body for name, body in events if name == "error"]
    assert errors[0]["provider_detail"] == "input_schema does not support oneOf"
    assert result.outcome == agent_turn.TURN_PROVIDER_ERROR
    assert result.detail == "Provider request failed (HTTP 400)."


# --------------------------------------------------------------------------- #
# Malformed tool-call JSON is handed back to the model
# --------------------------------------------------------------------------- #

@pytest.mark.parametrize(("raw", "expected"), [
    # The production shape: a `]` missing, so the parser meets `}` inside an array.
    ('{"config": {"triggers": [{"at": "1"}}, "id": "x"}',
     "innermost open array (the value of \"triggers\") starts at character 24, so ']' is probably missing"),
    ('{"config": {"triggers": [{"at": "1"}]', "2 unclosed objects or arrays, so '}}' is probably missing at the end"),
    ('{"a": 1', "1 unclosed object or array, so '}' is probably missing at the end"),
    ('{"a": [1', "2 unclosed objects or arrays, so ']}' is probably missing at the end"),
    ('{"a": "unterminated', "closing quote is probably missing"),
    ('{"a": 1} trailing', "the text after it is extra"),
])
def test_json_error_hint_names_the_likely_missing_closer(raw, expected):
    with pytest.raises(json.JSONDecodeError) as caught:
        json.loads(raw)
    hint = llm_base._json_error_hint(raw, caught.value)
    assert expected in hint
    assert hint.startswith("Not run:") and "Send the call again" in hint


def _invalid_round(call_id: str = "bad", name: str = "edit_automation") -> dict:
    raw = '{"config": {"triggers": [{"at": "1"}}}'
    with pytest.raises(json.JSONDecodeError) as caught:
        json.loads(raw)
    return llm_base._invalid_tool_calls(
        [(call_id, name, None, llm_base._json_error_hint(raw, caught.value))],
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": call_id, "type": "function", "function": {"name": name, "arguments": "{}"}}]},
    )


async def _chat(hass, rounds, data=None):
    data = data or _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    provider = _ScriptedProvider(rounds)
    dispatch = AsyncMock(side_effect=lambda method, tool_id, params, *a, **k: (
        {"result": {"content": [{"type": "text", "text": "ok"}]}}, params["name"], params["name"], "allowed"))
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        messages = await async_run_agent_turn(hass=hass, data=data, access_key=access_key, provider=provider,
            session=None, messages=[], options={}, client_ip="agentcli", base_url="http://h",
            emit=emit, cancel=asyncio.Event())
    return provider, dispatch, events, messages, data, access_key


@pytest.mark.asyncio
async def test_chat_hands_malformed_tool_json_back_and_runs_the_corrected_call(hass):
    invalid = _invalid_round()
    provider, dispatch, events, messages, data, access_key = await _chat(hass, [
        [invalid],
        [{"type": llm_base.EV_TOOL, "id": "good", "name": "get_state", "input": {"entity_id": "light.k"}},
         _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    assert provider.i == 3
    # Only the resent call ran, with the resent arguments.
    dispatch.assert_awaited_once()
    assert dispatch.await_args.args[2] == {"name": "get_state", "arguments": {"entity_id": "light.k"}}
    assert not [body for name, body in events if name == "error"]
    assert [body["code"] for name, body in events if name == "notice"] == ["bad_tool_call_retry"]
    # The model saw its call (placeholder arguments) answered by the JSON error.
    assert messages[0] == invalid["assistant_msg"]
    assert messages[1] == {"role": "user", "tool_results": invalid["results"]}
    assert "probably missing" in messages[1]["tool_results"][0]["result_text"]
    # A corrected turn is a successful turn: no recovery barrier.
    assert not data.agent_recovery.blocks(access_key.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("write_first", [False, True])
async def test_chat_stops_handing_back_malformed_json_after_the_budget(hass, write_first):
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_MAX_TOOL_CALL_CORRECTIONS
    rounds = [[{"type": llm_base.EV_TOOL, "id": "w", "name": "call_service", "input": {}}, _done("tool_use")]] \
        if write_first else []
    rounds += [[_invalid_round(f"bad{i}")] for i in range(AGENT_CHAT_MAX_TOOL_CALL_CORRECTIONS + 1)]
    provider, dispatch, events, _messages, data, access_key = await _chat(hass, rounds)
    assert provider.i == len(rounds)
    assert dispatch.await_count == (1 if write_first else 0)
    notices = [body for name, body in events if name == "notice" and body.get("code") == "bad_tool_call_retry"]
    assert len(notices) == AGENT_CHAT_MAX_TOOL_CALL_CORRECTIONS
    errors = [body for name, body in events if name == "error"]
    assert len(errors) == 1
    if write_first:
        # The earlier write keeps the existing after-dispatch uncertainty rule.
        assert errors[0]["code"] == "provider_after_dispatch" and errors[0]["outcome"] == "outcome_unknown"
        assert data.agent_recovery.blocks(access_key.id)
    else:
        assert errors[0]["code"] == "bad_tool_call"
        assert not data.agent_recovery.blocks(access_key.id)


@pytest.mark.asyncio
async def test_headless_hands_malformed_tool_json_back_within_its_rounds(hass):
    data = _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    invalid = _invalid_round()
    provider = _ScriptedProvider([
        [invalid],
        [{"type": llm_base.EV_TEXT, "text": "It is on."}, _done("end_turn")],
    ])
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]):
        result = await agent_turn._run_headless_turn(hass, data, access_key, provider, None, "http://h",
            system="s", seed="is it on", client_ip="voice", max_iterations=3)
    assert result.outcome == agent_turn.TURN_OK and result.text == "It is on."
    assert provider.i == 2
    # With no round left for the corrected call, the turn ends as a provider error.
    provider = _ScriptedProvider([[invalid]])
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]):
        result = await agent_turn._run_headless_turn(hass, data, access_key, provider, None, "http://h",
            system="s", seed="is it on", client_ip="voice", max_iterations=1)
    assert result.outcome == agent_turn.TURN_PROVIDER_ERROR


# --------------------------------------------------------------------------- #
# Tools-array cap
# --------------------------------------------------------------------------- #

# OpenAI documents no tool cap for its Responses API.
@pytest.mark.parametrize(("kind", "capped"), [("chatgpt", False), ("groq", True), ("mistral", True), ("zai", True),
                                              ("gemini", True), ("kimi", True), ("openrouter", True),
                                              ("deepseek", False), ("claude", False)])
def test_documented_tools_array_caps(kind, capped):
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_MAX_TOOLS_PER_REQUEST
    assert llm_accounts.PROVIDER_DEFINITIONS[kind].max_tools == (AGENT_CHAT_MAX_TOOLS_PER_REQUEST if capped else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("count", [128, 129])
async def test_a_catalog_over_the_providers_cap_is_refused_before_any_request(hass, count):
    """Past the cap the provider answers HTTP 400 to every request; trimming would
    hide capabilities silently. A catalog with no deferrable tools cannot be
    declared in parts, so the turn is refused up front, saying why."""
    catalog = [{"name": f"tool_{i}", "description": "d", "inputSchema": {"type": "object", "properties": {}}}
               for i in range(count)]
    provider = _ScriptedProvider([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
    provider.kind = "groq"
    data = _loop_data()
    access_key = data.store.get_access_key_by_id.return_value
    events = []
    async def emit(name, payload):
        events.append((name, payload))
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=catalog), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(hass=hass, data=data, access_key=access_key, provider=provider,
            session=None, messages=[], options={}, client_ip="agentcli", base_url="http://h",
            emit=emit, cancel=asyncio.Event())
        headless_provider = _ScriptedProvider([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
        headless_provider.kind = "groq"
        result = await agent_turn._run_headless_turn(hass, data, access_key, headless_provider, None, "http://h",
            system="s", seed="hi", client_ip="voice", max_iterations=2)
    errors = [body for name, body in events if name == "error"]
    if count == 128:
        assert provider.i == 1 and not errors and result.outcome == agent_turn.TURN_OK
        return
    assert provider.i == 0 and headless_provider.i == 0
    assert errors == [{
        "code": "too_many_tools", "retryable": False,
        "message_params": {"count": 129, "limit": 128, "provider": "Groq"},
        "message": "This access key announces 129 tools, but Groq accepts at most 128 in one request. "
                   "Narrow the access key's capabilities or choose another provider.",
    }]
    assert result.outcome == agent_turn.TURN_PROVIDER_ERROR and "129 tools" in result.detail


# --------------------------------------------------------------------------- #
# Gemini's OpenAI-compatible tool-call stream
# --------------------------------------------------------------------------- #

def _gemini_stream(*chunks: dict, finish: str = "stop") -> bytes:
    frames = ["data: " + json.dumps({"choices": [{"index": 0, "delta": delta, "finish_reason": None}]})
              for delta in chunks]
    frames.append("data: " + json.dumps({"choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}))
    frames.append("data: [DONE]")
    return _sse(*frames)


async def _parse_stream(kind: str, body: bytes) -> list[dict]:
    provider = OpenAICompatProvider(ProviderConfig(kind, "m", "https://g", "k"))
    return await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)),
        system_prompt="s", messages=[], tools=[], options={}))


def _call(arguments: str, call_id: str = "call_1", name: str = "search_entities", **extra) -> dict:
    return {"tool_calls": [{"id": call_id, "type": "function", **extra,
                            "function": {"name": name, "arguments": arguments}}]}


@pytest.mark.asyncio
async def test_gemini_whole_arguments_sent_twice_make_one_call():
    """Gemini may send `{}` first, then the full arguments, ending with "stop".

    The OpenAI rule of concatenating fragments produced `{}{...}`, so no
    Gemini tool call could ever run.
    """
    signature = {"google": {"thought_signature": "c2lnbmF0dXJl"}}
    events = await _parse_stream("gemini", _gemini_stream(
        _call("{}"), _call('{"query":"Bed Light","domain":"light"}', extra_content=signature)))
    tools = [e for e in events if e["type"] == llm_base.EV_TOOL]
    assert [(t["id"], t["input"]) for t in tools] == [("call_1", {"query": "Bed Light", "domain": "light"})]
    done = events[-1]
    assert done["type"] == llm_base.EV_DONE and done["stop_reason"] == "tool_use"
    # The thought signature returns with its call, unchanged.
    assert done["assistant_msg"]["tool_calls"][0]["extra_content"] == signature
    # The same stream from an OpenAI-convention provider is still malformed.
    other = await _parse_stream("deepseek", _gemini_stream(
        _call("{}"), _call('{"query":"Bed Light"}'), finish="tool_calls"))
    assert other[-1]["type"] == llm_base.EV_INVALID_TOOLS


@pytest.mark.asyncio
@pytest.mark.parametrize(("fragments", "expected"), [
    (['{"query":"a"}', "{}"], {"query": "a"}),                 # {} never replaces real arguments
    (['{"query":', '"a"}'], {"query": "a"}),                    # genuine deltas still concatenate
    (['{"a": ', '{"b": 1}', "}"], {"a": {"b": 1}}),             # a nested object is not a replacement
    (["{}"], {}),                                               # a call that takes no arguments
])
async def test_gemini_argument_fragments_merge_safely(fragments, expected):
    events = await _parse_stream("gemini", _gemini_stream(*(_call(fragment) for fragment in fragments)))
    tools = [e for e in events if e["type"] == llm_base.EV_TOOL]
    assert [t["input"] for t in tools] == [expected]


@pytest.mark.asyncio
async def test_gemini_parallel_calls_are_kept_apart_by_id():
    # Gemini can omit or repeat `index`; the call ID keeps parallel calls apart,
    # and a signature on the delta attaches to the call it arrived with.
    signature = {"google": {"thought_signature": "c2ln"}}
    events = await _parse_stream("gemini", _gemini_stream(
        {**_call('{"query":"a"}', "c1"), "extra_content": signature},
        {"tool_calls": [{"index": 0, "id": "c2", "function": {"name": "get_state", "arguments": '{"entity_id":"x"}'}}]},
    ))
    tools = [(e["id"], e["name"], e["input"]) for e in events if e["type"] == llm_base.EV_TOOL]
    assert tools == [("c1", "search_entities", {"query": "a"}), ("c2", "get_state", {"entity_id": "x"})]
    calls = events[-1]["assistant_msg"]["tool_calls"]
    assert calls[0]["extra_content"] == signature and "extra_content" not in calls[1]


# --------------------------------------------------------------------------- #
# Billing refusals
# --------------------------------------------------------------------------- #

# (kind, HTTP status, body, is a billing refusal). Signatures captured live
# (OpenAI, Moonshot) or taken from each provider's documentation and community
# reports; each billing case sits beside that provider's ordinary rate limit,
# which must stay retryable.
_PROVIDER_REFUSALS = [
    ("chatgpt", 429, {"error": {"code": "credit_balance_exhausted", "message": "You have no credits remaining."}}, True),
    ("chatgpt", 429, {"error": {"code": "project_spend_limit_exceeded", "message": "Spend limit."}}, True),
    ("chatgpt", 429, {"error": {"code": None, "type": "billing_not_active", "message": "Not active."}}, True),
    ("chatgpt", 429, {"error": {"code": "rate_limit_exceeded", "message": "Check your plan and billing details."}}, False),
    ("kimi", 429, {"error": {"type": "exceeded_current_quota_error", "message": "Insufficient balance."}}, True),
    ("kimi", 429, {"error": {"type": "rate_limit_reached_error", "message": "Max RPM."}}, False),
    ("claude", 400, {"type": "error", "error": {"type": "invalid_request_error",
                     "message": "Your credit balance is too low to access the Anthropic API."}}, True),
    ("claude", 429, {"type": "error", "error": {"type": "rate_limit_error", "message": "Spend cap.",
                     "details": {"error_code": "enforced_spend_limit_reached"}}}, True),
    ("claude", 429, {"type": "error", "error": {"type": "rate_limit_error", "message": "Too many requests."}}, False),
    ("gemini", 402, [{"error": {"code": 402, "message": "Your prepayment credits are depleted.",
                                "status": "RESOURCE_EXHAUSTED"}}], True),
    ("gemini", 429, [{"error": {"code": 429, "message": "Your project has exceeded its monthly spending cap.",
                                "status": "RESOURCE_EXHAUSTED"}}], True),
    ("gemini", 429, [{"error": {"code": 429, "message": "Quota exceeded; check your plan and billing details.",
                                "status": "RESOURCE_EXHAUSTED"}}], False),
    ("grok", 403, {"code": "permission-denied", "error": "Your team has used all available credits."}, True),
    ("groq", 400, {"error": {"code": "blocked_api_access", "message": "Spend limit reached."}}, True),
    ("groq", 429, {"error": {"code": "rate_limit_exceeded", "type": "tokens", "message": "Slow down."}}, False),
    ("cerebras", 402, {"message": "Payment required.", "type": "payment_required_error", "code": "payment_required"}, True),
    ("cerebras", 429, {"message": "Too many.", "code": "request_quota_exceeded"}, False),
    ("fireworks", 412, {"error": {"code": "PRECONDITION_FAILED", "message": "Account x is suspended."}}, True),
    ("together", 400, {"error": {"type": "credit_limit", "code": None, "message": "Credit limit exceeded."}}, True),
    ("meta", 402, {"error": {"type": "billing_error", "code": "billing_not_configured", "message": "Billing."}}, True),
    ("nvidia", 402, {"status": 402, "title": "Payment Required", "detail": "Cloud credits expired."}, True),
    ("openrouter", 402, {"error": {"code": 402, "message": "Insufficient credits.",
                                   "metadata": {"limit_source": "openrouter_credits"}}}, True),
    ("openrouter", 402, {"error": {"code": 402, "message": "Busy.",
                                   "metadata": {"limit_source": "openrouter_in_flight_budget"}}}, False),
    ("opencode", 401, {"error": {"type": "CreditsError", "message": "Insufficient balance."}}, True),
    ("opencode", 429, {"error": {"type": "RateLimitError", "message": "Slow down."}}, False),
    ("ollama_cloud", 403, {"error": "this model requires a subscription"}, True),
    ("deepseek", 402, {"error": {"message": "Insufficient Balance", "type": "unknown_error",
                                 "code": "invalid_request_error"}}, True),
    ("mimo", 402, {"error": {"message": "Insufficient account balance."}}, True),
    ("mistral", 402, {"message": "No payment method on account."}, True),
    ("mistral", 429, {"object": "error", "type": "rate_limited", "code": "1300", "message": "Slow."}, False),
    ("zai", 429, {"error": {"code": "1113", "message": "Insufficient balance."}}, True),
    ("zai", 429, {"error": {"code": "1302", "message": "Rate limit."}}, False),
    ("tencent", 402, {"error": {"code": "403004", "message": "Overdue payment."}}, True),
    ("tencent", 429, {"error": {"code": 429001, "message": "Rate."}}, False),
    ("minimax", 500, {"type": "error", "error": {"type": "api_error", "message": "insufficient balance (1008)"}}, True),
    ("qwen", 400, {"error": {"code": "Arrearage", "type": "Arrearage", "message": "Account not in good standing."}}, True),
    # DashScope's insufficient_quota is a token-rate limit, unlike OpenAI's.
    ("qwen", 429, {"error": {"code": "insufficient_quota", "message": "You exceeded your current quota."}}, False),
    # Another provider's numeric code means nothing elsewhere.
    ("deepseek", 429, {"error": {"code": "1113", "message": "Rate limit."}}, False),
]


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "status", "body", "billing"), _PROVIDER_REFUSALS)
async def test_billing_refusals_are_not_retried_as_rate_limits(kind, status, body, billing):
    provider = llm_factory.build_provider(ProviderConfig(kind, "m", "https://x", "k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(status, b"", text_data=json.dumps(body))),
        system_prompt="s", messages=[], tools=[], options={}))
    err = events[-1]
    if billing:
        # An account with no billing at all gets its own notice; spent credit reads as quota.
        expected = "billing_setup" if "billing_not_configured" in json.dumps(body) else "quota"
        assert (err["code"], err["retryable"]) == (expected, False)
    else:
        assert err["code"] != "quota"
        assert err["retryable"] is True
    assert err.get("provider_detail")


def test_only_identifier_shaped_provider_codes_are_kept():
    shaped = llm_base._http_failure("chatgpt", 429, json.dumps({"error": {"code": "rate_limit_exceeded"}}),
                                    code="rate_limit", retryable=True)
    prose = llm_base._http_failure("chatgpt", 429, json.dumps({"error": {"code": "see https://x.invalid/ now"}}),
                                   code="rate_limit", retryable=True)
    assert shaped["provider_code"] == "rate_limit_exceeded" and "provider_code" not in prose


def test_agentcli_states_when_each_automation_last_triggered_locally():
    text = json.dumps({"automations": [{"entity_id": "automation.a", "last_triggered": "2026-08-13T22:00:00+00:00"}]})
    augmented = json.loads(agent_turn._agentcli_add_local_time_fields("list_automations", text, timezone(timedelta(hours=7))))
    assert augmented["automations"][0]["last_triggered_local"] == "2026-08-14T05:00:00+07:00"



def test_the_history_before_the_operator_message_is_its_own_cached_prefix():
    """The operator's message carries the turn's time note, so the history before it gets a breakpoint."""
    marker = {"cache_control": {"type": "ephemeral"}}
    earlier = [
        {"role": "user", "content": "Is the light on?"},
        {"role": "assistant", "content": [{"type": "text", "text": "It is on."},
                                          {"type": "thinking", "thinking": "t", "signature": "s"}]},
    ]
    messages = [*earlier, {"role": "user", "content": "Still?" + agent_turn._TIME_CONTEXT_LEAD + "UTC (UTC).]"}]
    system, marked = llm_base._cache_marked("stable instructions", messages)
    assert system == [{"type": "text", "text": "stable instructions", **marker}]
    # A thinking block cannot hold a breakpoint, so the text block before it does.
    assert marked[1]["content"][0] == {"type": "text", "text": "It is on.", **marker}
    assert "cache_control" not in marked[1]["content"][1] and marked[0] == messages[0]
    assert marked[2]["content"][-1]["cache_control"] == marker["cache_control"]
    assert "cache_control" not in json.dumps(messages)
    # A first message, or a tool-result round, has no earlier history to mark separately.
    _, single = llm_base._cache_marked("s", messages[2:])
    assert [block.get("cache_control") for block in single[0]["content"]] == [marker["cache_control"]]
    tool_round = [*messages, {"role": "assistant", "content": [{"type": "tool_use", "id": "t1"}]},
                  {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": ""}]}]
    _, marked = llm_base._cache_marked("s", tool_round)
    assert ["cache_control" in json.dumps(message) for message in marked] == [False, True, False, False, True]


@pytest.mark.asyncio
@pytest.mark.parametrize(("extra", "cached"), [
    ('"prompt_tokens_details":{"cached_tokens":64}', 64),  # OpenAI
    ('"prompt_cache_hit_tokens":32,"prompt_cache_miss_tokens":68', 32),  # DeepSeek
    ('"total_tokens":105', 0),
])
async def test_openai_compatible_cached_prompt_tokens_are_reported(extra, cached):
    body = _sse(
        'data: {"choices":[{"delta":{"content":"Hi"},"finish_reason":"stop"}]}',
        'data: {"choices":[],"usage":{"prompt_tokens":100,"completion_tokens":5,' + extra + '}}',
        "data: [DONE]",
    )
    cfg = ProviderConfig(kind="deepseek", model="deepseek-v4-flash", base_url="https://d", api_key="k")
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    usage = next(e for e in events if e["type"] == llm_base.EV_USAGE)
    assert usage["input_tokens"] == 100 and usage["cache_read_tokens"] == cached


class _KindScripted(_ScriptedProvider):
    kind = "gemini"


async def _consume(provider, events, **status):
    async def emit(name, payload):
        events.append((name, payload))
    return await agent_turn._consume_model_stream(
        provider, MagicMock(), system="sys", messages=[], tools=[], options={}, cancel=asyncio.Event(),
        emit=emit, usage_done_input=0, usage_done_output=0, context_tokens=0, status=status or None)


@pytest.mark.asyncio
async def test_the_status_line_names_the_provider_step_and_tools_and_ends_once_the_reply_shows():
    events: list = []
    provider = _KindScripted([[{"type": llm_base.EV_TEXT, "text": "Hi"},
                               {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {}}]])
    await _consume(provider, events, step=3, tools=2)
    statuses = [p for n, p in events if n == "status"]
    assert statuses == [{"provider": "Gemini", "step": 3, "tools": 2, "phase": "waiting", "seconds": 0}]


@pytest.mark.asyncio
async def test_a_silent_model_call_is_reported_until_something_shows():
    class _Slow(_KindScripted):
        async def stream_turn(self, session, **kwargs):
            yield {"type": llm_base.EV_THINKING, "text": "..."}
            await asyncio.sleep(0.05)
            yield {"type": llm_base.EV_TEXT, "text": "Done"}
            await asyncio.sleep(0.05)
            yield {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {}}

    events: list = []
    with patch("custom_components.phoenix_mcp.agent_turn.AGENT_CHAT_STATUS_INTERVAL_SECONDS", 0.02):
        await _consume(_Slow([]), events, step=1, tools=0)
    phases = [p["phase"] for n, p in events if n == "status"]
    # Waiting, then thinking, refreshed while nothing visible, and quiet once the reply shows.
    assert phases[:2] == ["waiting", "thinking"] and set(phases[2:]) <= {"thinking"} and len(phases) >= 3
    reply = next(i for i, (n, _p) in enumerate(events) if n == "assistant_delta")
    assert all(n != "status" for n, _p in events[reply + 1:])


@pytest.mark.asyncio
async def test_a_retry_is_shown_with_the_providers_own_sentence():
    events: list = []
    provider = _KindScripted([
        [{"type": llm_base.EV_ERROR, "status": 503, "code": "upstream", "retryable": True,
          "message": "Provider request failed (HTTP 503).", "provider_detail": "High demand."}],
        [{"type": llm_base.EV_TEXT, "text": "Recovered"},
         {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {}}],
    ])
    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0):
        await _consume(provider, events, step=1, tools=0)
    retrying = [p for n, p in events if n == "status" and p["phase"] == "retrying"]
    assert retrying == [{"provider": "Gemini", "step": 1, "tools": 0, "attempt": 2, "detail": "High demand.",
                         "detail_code": "", "phase": "retrying", "seconds": 0}]
    assert all(n != "error" for n, _p in events)


@pytest.mark.asyncio
async def test_the_turn_counts_steps_and_tools_for_the_status_line(hass):
    provider = _KindScripted([
        [{"type": llm_base.EV_TOOL, "id": "t1", "name": "get_state", "input": {"entity_id": "light.x"}},
         {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {"role": "assistant"}}],
        [{"type": llm_base.EV_TEXT, "text": "On."},
         {"type": llm_base.EV_DONE, "stop_reason": "end_turn", "assistant_msg": {"role": "assistant"}}],
    ])
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))
    batch = MagicMock(results=[{"tool_use_id": "t1", "result_text": "on"}], write_started=False, human_resolved=False,
                      stop_turn=False, authority_lost=False, outcome_unknown=False)
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
         patch("custom_components.phoenix_mcp.agent_chat._run_tool_batch", AsyncMock(return_value=batch)):
        await async_run_agent_turn(
            hass=hass, data=_loop_data(), access_key=MagicMock(), provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )
    assert [(p["step"], p["tools"]) for n, p in events if n == "status"] == [(1, 0), (2, 1)]


class _StalledSession:
    """A session whose request connects and then hits aiohttp's read timeout."""

    def post(self, *args, **kwargs):
        from aiohttp import SocketTimeoutError
        raise SocketTimeoutError("Timeout on reading data from socket")


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", [
    ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://x", api_key="k")),
    OpenAICompatProvider(ProviderConfig(kind="gemini", model="m", base_url="https://x", api_key="k")),
])
async def test_a_stream_that_goes_silent_says_so_instead_of_connection_failed(provider):
    events = await _collect(provider.stream_turn(_StalledSession(), system_prompt="s", messages=[], tools=[], options={}))
    assert events == [{"type": llm_base.EV_ERROR, "status": 0, "code": "provider_silent", "retryable": True,
                       "message": "The provider sent nothing for 180s, so the request was stopped.",
                       "message_params": {"seconds": 180}}]


# --------------------------------------------------------------------------- #
# Provider protocol repairs: stream errors, retry pacing, refusals, replay
# --------------------------------------------------------------------------- #

class _SeqSession:
    """Answers each POST with the next response, recording the request bodies."""

    def __init__(self, *responses: _FakeResp) -> None:
        self._responses = list(responses)
        self.bodies: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        self.bodies.append(copy.deepcopy(json))
        return self._responses.pop(0)


def _claude_sse(*events: dict) -> bytes:
    return _sse(*(f'event: {ev["type"]}\ndata: {json.dumps(ev)}' for ev in events))


@pytest.mark.parametrize(("error", "code", "retryable"), [
    ({"code": 502, "message": "x", "metadata": {"error_type": "provider_unavailable"}}, "provider_transient", True),
    ({"code": 504, "message": "x"}, "provider_transient", True),
    ({"code": "408", "message": "x"}, "provider_transient", True),
    ({"code": "429006", "message": "upstream busy"}, "provider_transient", True),
    ({"code": 502001, "message": "x"}, "provider_transient", True),
    ({"code": "x", "metadata": {"error_type": "timeout"}}, "provider_transient", True),
    ({"code": "451001", "message": "content safety"}, "provider_blocked", False),
    ({"code": 403, "message": "moderation"}, "provider_blocked", False),
])
def test_stream_errors_are_classified_by_their_http_class(error, code, retryable):
    with pytest.raises(llm_base._ProviderResponseError) as raised:
        llm_base._provider_object(json.dumps({"error": error}))
    assert raised.value.code == code and raised.value.retryable is retryable


@pytest.mark.asyncio
@pytest.mark.parametrize(("finish", "code", "retryable"), [
    ("model_context_window_exceeded", "provider_context_limit", False),
    ("model_length", "provider_context_limit", False),
    ("sensitive", "provider_blocked", False),
    ("insufficient_system_resource", "provider_transient", True),
    ("network_error", "provider_transient", True),
    ("error", "provider_transient", True),
])
async def test_documented_finish_reasons_are_not_called_malformed(finish, code, retryable):
    body = _sse(f'data: {{"choices":[{{"delta":{{"content":"partial"}},"finish_reason":"{finish}"}}]}}', "data: [DONE]")
    provider = OpenAICompatProvider(ProviderConfig(kind="zai", model="glm-5.3", base_url="https://z", api_key="k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s",
                                                 messages=[], tools=[], options={}))
    error = events[-1]
    assert error["type"] == llm_base.EV_ERROR and error["code"] == code and error["retryable"] is retryable


@pytest.mark.asyncio
async def test_a_repetition_cut_is_an_output_limit():
    body = _sse('data: {"choices":[{"delta":{"content":"again again"},"finish_reason":"repetition_truncation"}]}',
                "data: [DONE]")
    provider = OpenAICompatProvider(ProviderConfig(kind="mimo", model="mimo-v2.6-pro", base_url="https://m", api_key="k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s",
                                                 messages=[], tools=[], options={}))
    assert events[-1]["type"] == llm_base.EV_DONE and events[-1]["stop_reason"] == "max_tokens"


@pytest.mark.asyncio
async def test_claude_context_window_stop_is_not_retried():
    body = _claude_sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "message_delta", "delta": {"stop_reason": "model_context_window_exceeded"}, "usage": {"output_tokens": 0}},
        {"type": "message_stop"},
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s",
                                                 messages=[], tools=[], options={}))
    assert events[-1]["code"] == "provider_context_limit" and events[-1]["retryable"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [408, 504, 529])
async def test_timeouts_and_overload_are_retryable_on_every_adapter(status):
    for provider in (OpenAICompatProvider(ProviderConfig(kind="groq", model="m", base_url="https://g", api_key="k")),
                     ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://a", api_key="k"))):
        events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(status, text_data="{}")),
                                                     system_prompt="s", messages=[], tools=[], options={}))
        assert events[0]["retryable"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "status", "error", "code", "retryable"), [
    ("zai", 429, {"code": "1308", "message": "Usage limit reached for 5 hour. Resets at 18:00"}, "rate_limit", False),
    ("zai", 429, {"code": "1302", "message": "Rate limit reached"}, "rate_limit", True),
    ("zai", 429, {"code": "1311", "message": "Your plan does not include this model"}, "provider_rejected", False),
    ("zai", 429, {"code": "1314", "message": "Your enterprise package has expired"}, "quota", False),
    ("zai", 429, {"code": "1315", "message": "This key is limited to the coding package"}, "provider_rejected", False),
    ("opencode", 429, {"message": "Upstream request failed: Policy budget exceeded"}, "quota", False),
    ("kimi", 429, {"type": "rate_limit_reached_error",
                   "message": "Organization-level TPD limit reached, please try again tomorrow"}, "rate_limit", False),
    ("kimi", 429, {"type": "rate_limit_reached_error", "message": "Your RPM rate limit reached"}, "rate_limit", True),
    ("qwen", 429, {"code": "Throttling.AllocationQuota", "message": "Hour allocated quota exceeded."}, "rate_limit", False),
    ("qwen", 429, {"code": "Throttling.AllocationQuota", "message": "Month allocated quota exceeded."}, "rate_limit", False),
    ("qwen", 429, {"code": "Throttling.RateQuota", "message": "Requests rate limit exceeded"}, "rate_limit", True),
    ("tencent", 429, {"code": "429004", "message": "daily token limit"}, "rate_limit", False),
    ("tencent", 429, {"code": "429001", "message": "rate limit"}, "rate_limit", True),
])
async def test_plan_quotas_are_not_retried_as_rate_limits(kind, status, error, code, retryable):
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="https://p", api_key="test-secret"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(status, text_data=json.dumps({"error": error}))),
                                                 system_prompt="s", messages=[], tools=[], options={}))
    assert events[0]["code"] == code and events[0]["retryable"] is retryable
    assert events[0]["provider_detail"] == error["message"]


@pytest.mark.asyncio
async def test_gemini_daily_quota_and_retry_delay_are_read_from_details():
    def body(quota_id: str) -> str:
        return json.dumps([{"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded.", "details": [
            {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
            {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"},
        ]}}])
    provider = OpenAICompatProvider(ProviderConfig(kind="gemini", model="gemini-3-flash", base_url="https://g", api_key="k"))
    daily = await _collect(provider.stream_turn(_FakeSession(_FakeResp(429, text_data=body(
        "GenerateRequestsPerDayPerProjectPerModel-FreeTier"))), system_prompt="s", messages=[], tools=[], options={}))
    minute = await _collect(provider.stream_turn(_FakeSession(_FakeResp(429, text_data=body(
        "GenerateRequestsPerMinutePerProjectPerModel"))), system_prompt="s", messages=[], tools=[], options={}))
    assert daily[0]["retryable"] is False
    assert minute[0]["retryable"] is True and minute[0]["rate_limit"] == {"retry_after_seconds": 37}


class _ErrorThenText:
    cfg = None

    def __init__(self, retry_after: int | None) -> None:
        self.calls = 0
        self.retry_after = retry_after

    async def stream_turn(self, session, **kwargs):
        self.calls += 1
        if self.calls == 1:
            limits = {"rate_limit": {"retry_after_seconds": self.retry_after}} if self.retry_after is not None else {}
            yield {"type": llm_base.EV_ERROR, "status": 429, "code": "rate_limit", "retryable": True,
                   "message": "Provider request failed (HTTP 429).", **limits}
            return
        yield {"type": llm_base.EV_TEXT, "text": "ok"}


@pytest.mark.asyncio
async def test_a_named_wait_beyond_the_retry_window_is_not_retried_early():
    provider = _ErrorThenText(retry_after=30)
    events = await _collect(agent_turn._stream_turn_resilient(
        provider, MagicMock(), system_prompt="s", messages=[], tools=[], options={}, cancel=asyncio.Event()))
    assert provider.calls == 1 and [ev["type"] for ev in events] == [llm_base.EV_ERROR]


@pytest.mark.asyncio
async def test_a_named_wait_inside_the_window_is_waited_out():
    provider = _ErrorThenText(retry_after=3)
    waits: list[float] = []

    async def fake_wait_for(awaitable, timeout):
        waits.append(timeout)
        awaitable.close()
        raise asyncio.TimeoutError

    with patch.object(llm_base.asyncio, "wait_for", fake_wait_for):
        events = await _collect(agent_turn._stream_turn_resilient(
            provider, MagicMock(), system_prompt="s", messages=[], tools=[], options={}, cancel=asyncio.Event()))
    assert provider.calls == 2 and waits == [3.0]
    assert [ev["type"] for ev in events] == [llm_base.EV_RETRYING, llm_base.EV_TEXT]


def test_validation_refusals_teach_options_on_422_too():
    assert llm_base._refused_option(422, "temperature: Input should be less than 1", {"temperature": 1.5}) == "temperature"
    assert llm_base._refused_option(500, "temperature broke", {"temperature": 1.5}) is None


@pytest.mark.parametrize(("body", "message"), [
    ({"object": "error", "message": {"detail": [{"type": "enum", "loc": ["body", "reasoning_effort"],
                                                 "msg": "Input should be 'none' or 'high'"}]}},
     "reasoning_effort: Input should be 'none' or 'high'"),
    ({"detail": [{"loc": ["body", "temperature"], "msg": "too large"}]}, "temperature: too large"),
    ({"detail": "plain"}, "plain"),
])
def test_validation_detail_lists_become_one_sentence(body, message):
    assert llm_base._envelope_message(body) == message


@pytest.mark.asyncio
async def test_effort_probe_accepts_a_422_refusal(hass):
    # control, sentinel refused, then none..max (low and high accepted), temperature.
    statuses = iter([200, 422, 422, 422, 200, 422, 200, 422, 422, 200])

    async def probe_option(self, session, extra):
        return next(statuses)

    cfg = ProviderConfig(kind="nvidia", model="openai/gpt-oss-120b", base_url="https://n", api_key="k")
    with patch.object(OpenAICompatProvider, "probe_option", probe_option):
        caps, _calls, answered = await llm_probes.async_probe_capabilities(MagicMock(), cfg)
    assert answered is True and caps.get("effort_levels")


@pytest.mark.asyncio
async def test_claude_tool_round_replays_thinking_with_its_signature():
    body = _claude_sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": "check it"}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig=="}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "redacted_thinking", "data": "opaque"}},
        {"type": "content_block_stop", "index": 1},
        {"type": "content_block_start", "index": 2, "content_block": {"type": "tool_use", "id": "tu1", "name": "get_state"}},
        {"type": "content_block_delta", "index": 2, "delta": {"type": "input_json_delta", "partial_json": "{}"}},
        {"type": "content_block_stop", "index": 2},
        {"type": "message_delta", "delta": {"stop_reason": "tool_use"}, "usage": {"output_tokens": 9}},
        {"type": "message_stop"},
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-haiku-4-5", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s",
                                                 messages=[], tools=[], options={}))
    done = next(ev for ev in events if ev["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == [
        {"type": "thinking", "thinking": "check it", "signature": "sig=="},
        {"type": "redacted_thinking", "data": "opaque"},
        {"type": "tool_use", "id": "tu1", "name": "get_state", "input": {}},
    ]


@pytest.mark.asyncio
async def test_claude_final_answer_keeps_no_thinking():
    body = _claude_sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 5}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "sig=="}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": "Done."}},
        {"type": "content_block_stop", "index": 1},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 3}},
        {"type": "message_stop"},
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(_FakeSession(_FakeResp(200, body)), system_prompt="s",
                                                 messages=[], tools=[], options={}))
    done = next(ev for ev in events if ev["type"] == llm_base.EV_DONE)
    assert done["assistant_msg"]["content"] == [{"type": "text", "text": "Done."}]


def test_finished_history_drops_thinking_blocks():
    from custom_components.phoenix_mcp.routing.decision_history import without_thinking
    history = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "thinking", "thinking": "t", "signature": "s"},
                                          {"type": "redacted_thinking", "data": "d"},
                                          {"type": "tool_use", "id": "tu1", "name": "get_state", "input": {}}]},
    ]
    stripped = without_thinking(history)
    assert stripped[1]["content"] == [{"type": "tool_use", "id": "tu1", "name": "get_state", "input": {}}]
    assert history[1]["content"][0]["type"] == "thinking"  # the input is not modified


def test_tool_images_follow_every_tool_message():
    provider = OpenAICompatProvider(ProviderConfig(kind="chatgpt", model="gpt-5", base_url="https://o",
                                                   api_key="k", vision=True))
    image = {"mime_type": "image/png", "data": "AAAA"}
    messages: list[dict] = []
    provider.append_tool_results(messages, [
        {"tool_use_id": "c1", "tool_name": "camera", "result_text": "one", "images": [image]},
        {"tool_use_id": "c2", "tool_name": "camera", "result_text": "two", "images": [image]},
        {"tool_use_id": "c3", "tool_name": "get_state", "result_text": "three"},
    ])
    assert [m["role"] for m in messages] == ["tool", "tool", "tool", "user"]
    parts = messages[-1]["content"]
    assert [p["type"] for p in parts] == ["text", "image_url", "text", "image_url"]
    assert "c1" in parts[0]["text"] and "c2" in parts[2]["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("stop_reason", ["end_turn", "tool_use"])
async def test_claude_response_without_any_content_is_a_retryable_incomplete(stop_reason):
    body = _claude_sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
        {"type": "message_delta", "delta": {"stop_reason": stop_reason}, "usage": {"output_tokens": 0}},
        {"type": "message_stop"},
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-x", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(_SeqSession(_FakeResp(200, body)), system_prompt="s", messages=[],
                                                  tools=[], options={}))
    assert events[-1]["type"] == llm_base.EV_ERROR
    assert (events[-1]["code"], events[-1]["retryable"]) == ("provider_incomplete", True)


@pytest.mark.asyncio
async def test_claude_output_cap_falls_back_for_a_smaller_model():
    ok = _claude_sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
        {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "ok"}},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    )
    refused = _FakeResp(400, text_data=json.dumps({"type": "error", "error": {
        "type": "invalid_request_error", "message": "max_tokens: 32000 > 8192, which is the maximum allowed"}}))
    session = _SeqSession(refused, _FakeResp(200, ok))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-old", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert [b["max_tokens"] for b in session.bodies] == [provider_constants.AGENT_CHAT_DEFAULT_MAX_TOKENS, 8192]
    assert events[-1]["type"] == llm_base.EV_DONE


@pytest.mark.asyncio
async def test_nvidia_gets_an_output_cap_and_drops_it_when_refused():
    ok = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    refused = _FakeResp(422, text_data=json.dumps({"detail": [{"loc": ["body", "max_tokens"], "msg": "too large"}]}))
    session = _SeqSession(refused, _FakeResp(200, ok))
    provider = OpenAICompatProvider(ProviderConfig(kind="nvidia", model="meta/llama", base_url="https://n", api_key="k"))
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert session.bodies[0]["max_tokens"] == provider_constants.AGENT_CHAT_NVIDIA_MAX_TOKENS
    assert "max_tokens" not in session.bodies[1]
    assert events[-1]["type"] == llm_base.EV_DONE


def test_mimo_offers_each_token_plan_region():
    hosts = {choice.value: choice.base_url for choice in llm_accounts.PROVIDER_DEFINITIONS["mimo"].endpoints}
    assert hosts["token_plan"] == "https://token-plan-cn.xiaomimimo.com/v1"
    assert hosts["token_plan_sgp"] == "https://token-plan-sgp.xiaomimimo.com/v1"
    assert hosts["token_plan_ams"] == "https://token-plan-ams.xiaomimimo.com/v1"


# --------------------------------------------------------------------------- #
# OpenAI through the Responses API
# --------------------------------------------------------------------------- #

def _responses_sse(*events: dict) -> bytes:
    return _sse(*(f'event: {ev["type"]}\ndata: {json.dumps(ev)}' for ev in events))


_OPENAI_TOOLS = [{"type": "function", "function": {"name": "get_state", "description": "Read one entity.",
                                                   "parameters": {"type": "object", "properties": {}}}}]
_REASONING_ITEM = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "enc=="}
_CALL_ITEM = {"type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "get_state",
              "arguments": '{"entity_id": "light.x"}', "status": "completed"}


def _responses_provider(model: str = "gpt-6-astra") -> llm_provider_responses.OpenAIResponsesProvider:
    return llm_provider_responses.OpenAIResponsesProvider(ProviderConfig(
        kind="chatgpt", model=model, base_url="https://api.openai.com/v1", api_key="test-secret", vision=True))


def test_openai_accounts_use_the_responses_adapter():
    provider = llm_factory.build_provider(ProviderConfig(kind="chatgpt", model="gpt-6-luna", base_url="https://o", api_key="k"))
    assert isinstance(provider, llm_provider_responses.OpenAIResponsesProvider)
    other = llm_factory.build_provider(ProviderConfig(kind="grok", model="grok-4", base_url="https://x", api_key="k"))
    assert type(other) is OpenAICompatProvider


@pytest.mark.asyncio
async def test_responses_request_converts_history_tools_and_reasoning():
    done = _responses_sse({"type": "response.completed", "response": {"status": "completed", "usage": None}})
    session = _SeqSession(_FakeResp(200, done))
    messages = [
        {"role": "user", "content": [{"type": "text", "text": "look"},
                                     {"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]},
        {"role": "assistant", "content": "", "tool_calls": [
            {"id": "call_0", "type": "function", "function": {"name": "get_state", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "call_0", "name": "get_state", "content": "on"},
    ]
    await _collect(_responses_provider().stream_turn(
        session, system_prompt="SYS", messages=messages, tools=_OPENAI_TOOLS,
        options={"effort": "high", "show_thinking": True, "temperature": 0.4}))
    body = session.bodies[0]
    assert body["instructions"] == "SYS" and body["store"] is False and body["stream"] is True
    assert body["include"] == ["reasoning.encrypted_content"]
    assert body["reasoning"] == {"effort": "high", "summary": "auto"}
    assert "temperature" not in body
    assert body["tools"] == [{"type": "function", "name": "get_state", "description": "Read one entity.",
                              "parameters": {"type": "object", "properties": {}}, "strict": False}]
    assert body["input"] == [
        {"role": "user", "content": [{"type": "input_text", "text": "look"},
                                     {"type": "input_image", "image_url": "data:image/png;base64,AAAA", "detail": "auto"}]},
        {"type": "function_call", "call_id": "call_0", "name": "get_state", "arguments": "{}"},
        {"type": "function_call_output", "call_id": "call_0", "output": "on"},
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "options", "sent"), [
    ("gpt-6-luna", {"temperature": 0.4}, False),         # reasons by default
    ("gpt-6-luna", {"temperature": 0.4, "effort": "none"}, True),
    ("gpt-4.1", {"temperature": 0.4}, True),             # not a reasoning model
])
async def test_responses_temperature_only_without_reasoning(model, options, sent):
    done = _responses_sse({"type": "response.completed", "response": {"status": "completed"}})
    session = _SeqSession(_FakeResp(200, done))
    await _collect(_responses_provider(model).stream_turn(session, system_prompt="s", messages=[],
                                                          tools=[], options=options))
    assert ("temperature" in session.bodies[0]) is sent


@pytest.mark.asyncio
async def test_responses_tool_round_streams_and_replays_its_output_items():
    stream = _responses_sse(
        {"type": "response.created", "response": {"status": "in_progress"}},
        {"type": "response.output_item.added", "output_index": 0, "item": {"type": "reasoning", "id": "rs_1"}},
        {"type": "response.reasoning_summary_text.delta", "output_index": 0, "delta": "Checking."},
        {"type": "response.output_item.done", "output_index": 0, "item": _REASONING_ITEM},
        {"type": "response.output_item.added", "output_index": 1,
         "item": {**_CALL_ITEM, "arguments": "", "status": "in_progress"}},
        {"type": "response.function_call_arguments.delta", "output_index": 1, "delta": '{"entity_id"'},
        {"type": "response.output_item.done", "output_index": 1, "item": _CALL_ITEM},
        {"type": "response.completed", "response": {"status": "completed", "usage": {
            "input_tokens": 120, "input_tokens_details": {"cached_tokens": 100}, "output_tokens": 30}}},
    )
    provider = _responses_provider()
    events = await _collect(provider.stream_turn(_SeqSession(_FakeResp(200, stream)), system_prompt="s",
                                                 messages=[{"role": "user", "content": "hi"}], tools=_OPENAI_TOOLS,
                                                 options={"show_thinking": True}))
    assert {"type": llm_base.EV_THINKING, "text": "Checking."} in events
    tool = next(ev for ev in events if ev["type"] == llm_base.EV_TOOL)
    assert tool["id"] == "call_1" and tool["name"] == "get_state" and tool["input"] == {"entity_id": "light.x"}
    usage = next(ev for ev in events if ev["type"] == llm_base.EV_USAGE)
    assert usage["input_tokens"] == 120 and usage["cache_read_tokens"] == 100 and usage["output_tokens"] == 30
    done = events[-1]
    assert done["type"] == llm_base.EV_DONE and done["stop_reason"] == "tool_use"
    assistant = done["assistant_msg"]
    assert assistant["response_items"] == [_REASONING_ITEM, _CALL_ITEM]

    # The next round sends those items back unchanged, then the tool output.
    history = [{"role": "user", "content": "hi"}, assistant]
    provider.append_tool_results(history, [{"tool_use_id": "call_1", "tool_name": "get_state", "result_text": "on"}])
    after = _responses_sse({"type": "response.completed", "response": {"status": "completed"}})
    session = _SeqSession(_FakeResp(200, after))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=history, tools=_OPENAI_TOOLS, options={}))
    sent = session.bodies[0]["input"]
    assert sent[0] == {"role": "user", "content": "hi"}
    assert sent[1:3] == [_REASONING_ITEM, _CALL_ITEM]
    assert sent[3]["type"] == "function_call_output" and sent[3]["call_id"] == "call_1"

    # Once the turn is over, the encrypted items leave the history.
    from custom_components.phoenix_mcp.routing.decision_history import without_thinking
    assert "response_items" not in without_thinking(history)[1]


@pytest.mark.asyncio
async def test_responses_final_answer_carries_no_output_items():
    stream = _responses_sse(
        {"type": "response.output_item.done", "output_index": 0, "item": _REASONING_ITEM},
        {"type": "response.output_text.delta", "output_index": 1, "delta": "All off."},
        {"type": "response.output_item.done", "output_index": 1, "item": {
            "type": "message", "id": "msg_1", "role": "assistant", "phase": "final_answer",
            "content": [{"type": "output_text", "text": "All off."}]}},
        {"type": "response.completed", "response": {"status": "completed"}},
    )
    events = await _collect(_responses_provider().stream_turn(_SeqSession(_FakeResp(200, stream)), system_prompt="s",
                                                              messages=[], tools=[], options={}))
    assert "".join(ev["text"] for ev in events if ev["type"] == llm_base.EV_TEXT) == "All off."
    done = events[-1]
    assert done["stop_reason"] == "end_turn" and done["assistant_msg"] == {"role": "assistant", "content": "All off."}


@pytest.mark.asyncio
async def test_responses_replay_uses_the_corrected_arguments_of_an_unparseable_call():
    assistant = {"role": "assistant", "content": "", "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": "get_state", "arguments": "{}"}}],
        "response_items": [_REASONING_ITEM, {**_CALL_ITEM, "arguments": '{"entity_id": '}]}
    items = llm_provider_responses._responses_input([{"role": "user", "content": "hi"}, assistant])
    assert items[2]["arguments"] == "{}" and items[1] == _REASONING_ITEM


@pytest.mark.asyncio
@pytest.mark.parametrize(("event", "code", "retryable", "stop"), [
    ({"type": "response.incomplete", "response": {"status": "incomplete",
                                                  "incomplete_details": {"reason": "max_output_tokens"}}},
     None, None, "max_tokens"),
    ({"type": "response.incomplete", "response": {"status": "incomplete",
                                                  "incomplete_details": {"reason": "content_filter"}}},
     "provider_blocked", False, None),
    ({"type": "response.failed", "response": {"status": "failed",
                                              "error": {"code": "server_error", "message": "x"}}},
     "provider_transient", True, None),
    ({"type": "response.failed", "response": {"status": "failed",
                                              "error": {"code": "invalid_prompt", "message": "x"}}},
     "provider_blocked", False, None),
    ({"type": "error", "code": "rate_limit_exceeded", "message": "slow down"}, "provider_transient", True, None),
    # A residency mismatch or a bad image is the request's fault, not a content block.
    ({"type": "response.failed", "response": {"status": "failed",
                                              "error": {"code": "data_residency_mismatch", "message": "x"}}},
     "provider_rejected", False, None),
    ({"type": "response.failed", "response": {"status": "failed",
                                              "error": {"code": "image_too_large", "message": "x"}}},
     "provider_rejected", False, None),
    ({"type": "error", "code": "context_length_exceeded", "message": "x"}, "provider_context_limit", False, None),
    # An account out of credit inside a started stream says so, as the HTTP refusal does.
    ({"type": "response.failed", "response": {"status": "failed",
                                              "error": {"code": "insufficient_quota", "message": "x"}}},
     "quota", False, None),
    ({"type": "error", "code": "credit_balance_exhausted", "message": "Credit balance exhausted"}, "quota", False, None),
    # OpenAI's documented in-stream form: a rate-limit code whose type names the empty balance.
    ({"type": "response.failed", "response": {"status": "failed", "error": {
        "code": "rate_limit_exceeded", "type": "insufficient_quota", "message": "x"}}}, "quota", False, None),
])
async def test_responses_terminal_events(event, code, retryable, stop):
    stream = _responses_sse({"type": "response.output_text.delta", "output_index": 0, "delta": "part"}, event)
    events = await _collect(_responses_provider().stream_turn(_SeqSession(_FakeResp(200, stream)), system_prompt="s",
                                                              messages=[], tools=[], options={}))
    if stop:
        assert events[-1]["type"] == llm_base.EV_DONE and events[-1]["stop_reason"] == stop
    else:
        assert events[-1]["type"] == llm_base.EV_ERROR
        assert events[-1]["code"] == code and events[-1]["retryable"] is retryable


@pytest.mark.asyncio
async def test_responses_http_errors_keep_the_shared_classification():
    refused = _FakeResp(429, text_data=json.dumps({"error": {"message": "Slow down", "type": "rate_limit_error",
                                                             "code": "slow_down"}}), headers={"Retry-After": "7"})
    events = await _collect(_responses_provider().stream_turn(_SeqSession(refused), system_prompt="s",
                                                              messages=[], tools=[], options={}))
    assert events[0]["code"] == "rate_limit" and events[0]["retryable"] is True
    assert events[0]["rate_limit"] == {"retry_after_seconds": 7}
    billing = _FakeResp(429, text_data=json.dumps({"error": {"message": "No credit", "type": "insufficient_quota",
                                                             "code": "insufficient_quota"}}))
    events = await _collect(_responses_provider().stream_turn(_SeqSession(billing), system_prompt="s",
                                                              messages=[], tools=[], options={}))
    assert events[0]["code"] == "quota" and events[0]["retryable"] is False


@pytest.mark.asyncio
async def test_responses_refusal_of_one_effort_level_is_learned_as_that_level():
    """OpenAI quotes the refused level; only it goes, the model keeps its other levels."""
    refused = _FakeResp(400, text_data=json.dumps({"error": {
        "message": "Unsupported value: 'reasoning.effort' does not support 'none' with this model.",
        "type": "invalid_request_error", "param": "reasoning.effort"}}))
    events = await _collect(_responses_provider().stream_turn(_SeqSession(refused), system_prompt="s",
                                                              messages=[], tools=[], options={"effort": "none"}))
    assert events[0]["refused"] == f"{llm_base.REFUSED_LEVEL_PREFIX}none"


@pytest.mark.asyncio
async def test_responses_effort_refusal_naming_no_level_is_learned_as_thinking():
    refused = _FakeResp(400, text_data=json.dumps({"error": {
        "message": "Unsupported parameter: 'reasoning.effort' is not supported with this model.",
        "type": "invalid_request_error", "param": "reasoning.effort"}}))
    events = await _collect(_responses_provider().stream_turn(_SeqSession(refused), system_prompt="s",
                                                              messages=[], tools=[], options={"effort": "high"}))
    assert events[0]["refused"] == "reasoning_effort"


# --------------------------------------------------------------------------- #
# Local Ollama: a prompt longer than the loaded context
# --------------------------------------------------------------------------- #

class _OllamaSession:
    """Answers /api/ps from a queue of loaded-context values and POSTs with one response."""

    def __init__(self, contexts: list[int | None], response: _FakeResp, model: str = "qwen3.8:27b",
                 serving: int | None = None) -> None:
        self.contexts = list(contexts)
        self.response = response
        self.model = model
        self.serving = serving
        self.posts: list[dict] = []
        self.ps_calls = 0

    def get(self, url, headers=None, timeout=None, allow_redirects=None, params=None):
        assert url.endswith("/api/ps")
        self.ps_calls += 1
        context = self.contexts.pop(0) if self.contexts else None
        rows = [] if context is None else [{"name": self.model, "model": self.model, "context_length": context}]
        return _FakeResp(200, json_data={"models": rows})

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        if url.endswith("/api/show"):
            return _FakeResp(200, json_data={} if self.serving is None else {"serving_context_length": self.serving})
        self.posts.append(json)
        return self.response


_OLLAMA_TOOL_REPLY = _sse(
    'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"c1","function":{"name":"get_state","arguments":"{}"}}]},"finish_reason":null}]}',
    'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}',
    "data: [DONE]",
)
_BIG_PROMPT = [{"role": "user", "content": "x" * 100_000}]   # about 21,700 estimated tokens


def _local_ollama(kind: str = "ollama") -> OpenAICompatProvider:
    return OpenAICompatProvider(ProviderConfig(kind=kind, model="qwen3.8:27b", base_url="http://ollama.test:11434",
                                               api_key=None if kind == "ollama" else "k"))


def test_prompt_estimate_and_context_problem():
    # 4.6 characters per token, as measured on a whole Phoenix request.
    assert llm_provider_openai._estimated_prompt_tokens({"messages": _BIG_PROMPT, "tools": []}) == pytest.approx(21_740, rel=0.01)
    assert llm_provider_openai._ollama_context_problem(20_000, None) is None
    assert llm_provider_openai._ollama_context_problem(20_000, 32_768) is None
    problem = llm_provider_openai._ollama_context_problem(20_000, 8_192)
    assert problem["code"] == "ollama_context_too_small" and problem["retryable"] is False
    assert problem["message_params"] == {"needed": 20_000, "context": 8_192, "suggested": 32_768}
    # A tenth of the context is kept for the reply: a prompt that fits but leaves no room is refused.
    assert llm_provider_openai._ollama_context_problem(29_000, 32_768) is None
    assert llm_provider_openai._ollama_context_problem(30_000, 32_768)["code"] == "ollama_context_too_small"


@pytest.mark.asyncio
async def test_the_serving_context_decides_over_a_smaller_one_another_client_loaded():
    """Home Assistant's Ollama agent loads a model at 8,192; Phoenix's request reloads it at the serving context."""
    session = _OllamaSession([8_192], _FakeResp(200, _OLLAMA_TOOL_REPLY), serving=65_536)
    events = await _collect(_local_ollama().stream_turn(session, system_prompt="s", messages=_BIG_PROMPT,
                                                        tools=[], options={}))
    assert len(session.posts) == 1 and not any(e.get("code") == "ollama_context_too_small" for e in events)
    # A serving context too small for the prompt is refused before anything is sent.
    session = _OllamaSession([], _FakeResp(200, _OLLAMA_TOOL_REPLY), serving=16_384)
    events = await _collect(_local_ollama().stream_turn(session, system_prompt="s", messages=_BIG_PROMPT,
                                                        tools=[], options={}))
    assert session.posts == [] and events[-1]["code"] == "ollama_context_too_small"
    assert events[-1]["message_params"]["context"] == 16_384


@pytest.mark.asyncio
async def test_a_loaded_small_context_is_refused_before_sending():
    session = _OllamaSession([8_192], _FakeResp(200, _OLLAMA_TOOL_REPLY))
    events = await _collect(_local_ollama().stream_turn(session, system_prompt="s", messages=_BIG_PROMPT,
                                                        tools=[], options={}))
    assert [ev["code"] for ev in events] == ["ollama_context_too_small"]
    assert session.posts == []


@pytest.mark.asyncio
async def test_a_cold_model_is_checked_before_its_tool_calls_run():
    # Not loaded before the request; loaded with 4K by it.
    session = _OllamaSession([None, 4_096], _FakeResp(200, _OLLAMA_TOOL_REPLY))
    events = await _collect(_local_ollama().stream_turn(session, system_prompt="s", messages=_BIG_PROMPT,
                                                        tools=[], options={}))
    assert len(session.posts) == 1
    assert not any(ev["type"] in (llm_base.EV_TOOL, llm_base.EV_DONE) for ev in events)
    assert events[-1]["code"] == "ollama_context_too_small"


@pytest.mark.asyncio
@pytest.mark.parametrize("contexts", [[262_144], [None, 262_144], [None, None]])
async def test_a_prompt_that_fits_or_an_unknown_context_runs(contexts):
    session = _OllamaSession(contexts, _FakeResp(200, _OLLAMA_TOOL_REPLY))
    events = await _collect(_local_ollama().stream_turn(session, system_prompt="s", messages=_BIG_PROMPT,
                                                        tools=[], options={}))
    assert any(ev["type"] == llm_base.EV_TOOL for ev in events) and events[-1]["type"] == llm_base.EV_DONE
    # A context found before the request is not asked for again.
    assert session.ps_calls == (1 if contexts[0] is not None else 2)


@pytest.mark.asyncio
async def test_ollama_cloud_is_not_checked():
    session = _OllamaSession([4_096], _FakeResp(200, _OLLAMA_TOOL_REPLY))
    events = await _collect(_local_ollama("ollama_cloud").stream_turn(
        session, system_prompt="s", messages=_BIG_PROMPT, tools=[], options={}))
    assert session.ps_calls == 0 and events[-1]["type"] == llm_base.EV_DONE


# --------------------------------------------------------------------------- #
# Thinking controls: levels from catalogs, and each backend's effort field
# --------------------------------------------------------------------------- #

def test_openrouter_catalog_supplies_each_models_levels():
    caps = llm_base._openrouter_capabilities([
        {"id": "a/optional", "supported_parameters": ["tools", "reasoning"],
         "reasoning": {"supported_efforts": ["none", "low", "high", "max", "ultra"], "mandatory": False}},
        {"id": "b/mandatory", "supported_parameters": ["tools", "reasoning"],
         "reasoning": {"supported_efforts": ["none", "low", "medium"], "mandatory": True}},
        {"id": "c/plain", "supported_parameters": ["tools", "temperature"]},
    ])
    assert caps["a/optional"]["effort_levels"] == ["none", "low", "high", "max"]
    assert caps["b/mandatory"]["effort_levels"] == ["low", "medium"]
    assert "effort_levels" not in caps["c/plain"]


def test_openrouter_catalog_default_effort_is_the_starting_level():
    caps = llm_base._openrouter_capabilities([
        {"id": "a/m", "supported_parameters": ["tools", "reasoning"],
         "reasoning": {"supported_efforts": ["low", "medium", "high"], "default_effort": "medium"}},
        # A default outside the levels Phoenix records is not taken.
        {"id": "b/m", "supported_parameters": ["tools", "reasoning"],
         "reasoning": {"supported_efforts": ["low", "high"], "default_effort": "ultra"}},
    ])
    assert caps["a/m"]["thinking_default"] == "medium"
    assert "thinking_default" not in caps["b/m"]


@pytest.mark.asyncio
async def test_ollama_show_supplies_thinking_levels():
    class _Show:
        def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
            body = {"capabilities": ["completion", "tools", "thinking"],
                    "thinking": {"values": [False, "low", "medium", "xhigh"], "default": "medium"}}
            return _FakeResp(200, json_data=body)
    caps = await llm_base._ollama_capabilities(_Show(), "http://o", {}, ["qwen3.8:27b"])
    assert caps["qwen3.8:27b"]["effort_levels"] == ["low", "medium", "xhigh"]
    assert caps["qwen3.8:27b"]["thinking_off"] == "none"
    assert caps["qwen3.8:27b"]["thinking_default"] == "medium"


@pytest.mark.asyncio
@pytest.mark.parametrize(("thinking", "expected"), [
    # gpt-oss: levels, no false, so no off switch.
    ({"values": ["low", "medium", "high"], "default": "medium"},
     {"effort_levels": ["low", "medium", "high"], "thinking_off": "", "thinking_default": "medium"}),
    # A boolean model that does not think unless asked: it starts Off.
    ({"values": [False, True], "default": False}, {"thinking_off": "none", "thinking_default": "off"}),
    # A model whose default is to think names no level, so none is recorded.
    ({"values": [False, True, "low", "max"], "default": True},
     {"effort_levels": ["low", "max"], "thinking_off": "none"}),
    # An unknown default is not recorded.
    ({"values": [False, "low"], "default": "turbo"}, {"effort_levels": ["low"], "thinking_off": "none"}),
    # No thinking metadata at all: nothing declared.
    (None, {}),
])
async def test_ollama_show_declares_off_switch_and_default(thinking, expected):
    class _Show:
        def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
            body = {"capabilities": ["completion", "thinking"], **({"thinking": thinking} if thinking else {})}
            return _FakeResp(200, json_data=body)
    row = (await llm_base._ollama_capabilities(_Show(), "http://o", {}, ["m"]))["m"]
    assert {k: v for k, v in row.items() if k in ("effort_levels", "thinking_off", "thinking_default")} == expected


_PRESERVED = {"type": "enabled", "clear_thinking": False}


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "options", "thinking", "effort"), [
    # The panel's shapes: a level alone for GLM 5.2 and later, with "none" as Off.
    ("glm-5.3", {"effort": "low"}, _PRESERVED, "low"),
    ("glm-5.2", {"effort": "none"}, {"type": "disabled"}, None),
    # Voice and AI Task send no options: the model's default, on, keeping earlier reasoning.
    ("glm-5.3", {}, _PRESERVED, None),
    ("glm-4.7", {}, _PRESERVED, None),
    # An older model without default thinking gets nothing it did not ask for.
    ("glm-4-32b-0414-128k", {}, None, None),
    # The boolean shape older models' panels send.
    ("glm-5.1", {"thinking": True}, _PRESERVED, None),
    ("glm-5.1", {"thinking": False}, {"type": "disabled"}, None),
])
async def test_zai_keeps_preserved_thinking_on_every_shape_the_callers_send(model, options, thinking, effort):
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _FakeSession(_FakeResp(200, body))
    provider = OpenAICompatProvider(ProviderConfig(kind="zai", model=model, base_url="https://z", api_key="k"))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[{"type": "function"}],
                                        options=options))
    sent = session.calls[-1][1]["json"]
    assert sent.get("thinking") == thinking and sent.get("reasoning_effort") == effort


@pytest.mark.asyncio
@pytest.mark.parametrize(("options", "thinking", "effort", "capped"), [
    # After Check options lists DeepSeek's "none", the panel sends a level alone.
    ({"effort": "none"}, {"type": "disabled"}, None, True),
    ({"effort": "max"}, {"type": "enabled"}, "max", False),
    ({"thinking": True, "effort": "low"}, {"type": "enabled"}, "low", False),
    ({"thinking": False}, {"type": "disabled"}, None, True),
    ({}, None, None, False),
])
async def test_deepseek_honours_a_level_sent_without_the_switch(options, thinking, effort, capped):
    body = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _FakeSession(_FakeResp(200, body))
    provider = OpenAICompatProvider(ProviderConfig(kind="deepseek", model="deepseek-flash", base_url="https://d", api_key="k"))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[{"type": "function"}],
                                        options=options))
    sent = session.calls[-1][1]["json"]
    assert sent.get("thinking") == thinking and sent.get("reasoning_effort") == effort
    assert ("max_tokens" in sent) is capped


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "sent_effort"),
                         [("MiniMax-M3.1-Flash", "low"), ("MiniMax-M4", "low"), ("MiniMax-M3", None),
                          ("DeepSeek-Flash", "low"), ("MiniMax-Internal-Model", None)])
async def test_minimax_effort_only_on_m31_flash_and_m4(model, sent_effort):
    done = _claude_sse({"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
                       {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1}},
                       {"type": "message_stop"})
    session = _SeqSession(_FakeResp(200, done))
    provider = ClaudeProvider(ProviderConfig(kind="minimax", model=model, base_url="https://m/anthropic", api_key="k"))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[],
                                        options={"thinking": True, "effort": "low"}))
    assert (session.bodies[0].get("output_config") or {}).get("effort") == sent_effort


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "stream"), [("qwen", True), ("deepseek", False)])
async def test_qwen_probes_stream_because_some_models_only_stream(kind, stream):
    session = _FakeSession(_FakeResp(200))
    await OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="https://q", api_key="k")).probe_option(session, {})
    assert session.calls[-1][1]["json"]["stream"] is stream


@pytest.mark.parametrize("url", [
    "https://100.100.100.200/", "https://168.63.129.16/", "https://192.0.0.192/",
    "https://[fd00:ec2::254]/", "https://[2002:a9fe:a9fe::]/",
])
@pytest.mark.parametrize("allow_private", [True, False])
async def test_validate_base_url_refuses_metadata_outside_link_local(url, allow_private):
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url

    assert await _validate_base_url(url, allow_private=allow_private) is not None


async def test_validate_base_url_keeps_shared_address_space_for_local_servers_only():
    from custom_components.phoenix_mcp.agent_chat_views import _validate_base_url

    assert await _validate_base_url("http://100.64.0.1:11434", allow_private=True) is None
    assert await _validate_base_url("https://100.64.0.1/", allow_private=False) is not None


@pytest.mark.parametrize("status,reason,result", [
    ("failed", "execution_failed", {"tool_result": {"content": []}}),
    ("failed", "execution_failed", {"tool_result": {"content": [{"type": "text", "text": "boom"}]}}),
    ("failed", "execution_interrupted", None),
    ("failed", None, None),
    ("rejected", "too bright", None),
    ("rejected", None, None),
    ("cancelled", "kill_switch", None),
])
def test_both_approval_waits_report_one_outcome(status, reason, result):
    from custom_components.phoenix_mcp.agent_turn import _resolved_result
    from custom_components.phoenix_mcp.tool_common import _tool_inline_resolved

    approval = SimpleNamespace(id="a", status=status, closure_reason=reason, result=result)
    inline = json.loads(_tool_inline_resolved(approval)["content"][0]["text"])
    interactive = json.loads(_resolved_result(status, None, approval)["content"][0]["text"])
    assert (inline["status"], inline["message"]) == (interactive["status"], interactive["message"])
    if status == "failed":
        assert "not applied" not in inline["message"]


def test_a_rejection_tells_the_agent_what_the_operator_was_looking_at():
    """An agent that never saw the approval page could not explain it after a rejection."""
    from types import SimpleNamespace
    approval = SimpleNamespace(
        closure_reason=None, result=None, cap_name="cap_registry_write",
        diff={"summary": "Delete the registry entry for light.desk",
              "preview": {"approval_reason": "This access key's Manage entity registry capability is set to Confirm.",
                          "relationships": {"consumers": [{"name": "Hidden Automation"}]}}},
    )
    body = json.loads(agent_turn._resolved_result(STATUS_REJECTED, None, approval)["content"][0]["text"])
    assert body["status"] == "rejected"
    assert body["review_showed"]["summary"] == "Delete the registry entry for light.desk"
    assert "Manage entity registry" in body["review_showed"]["why_approval"]
    assert "Hidden Automation" not in json.dumps(body)
    assert "saw when deciding" in body["review_showed"]["note"]


@pytest.mark.asyncio
async def test_claude_closes_a_turn_with_its_tools_and_tool_calls_switched_off():
    """The closing round keeps the tool list, part of the prefix replayed thinking is bound to."""
    done = _claude_sse({"type": "message_start", "message": {"usage": {"input_tokens": 1}}},
                       {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 1}},
                       {"type": "message_stop"})
    session = _SeqSession(_FakeResp(200, done))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://a", api_key="k"))
    assert provider.keeps_prefix_on_final_round is True
    tools = [{"name": "get_state", "description": "d", "input_schema": {"type": "object"}}]
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[{"role": "user", "content": "hi"}],
                                        tools=tools, options={"tool_choice": "none"}))
    assert session.bodies[0]["tool_choice"] == {"type": "none"}
    assert session.bodies[0]["tools"] == tools
    minimax = ClaudeProvider(ProviderConfig(kind="minimax", model="MiniMax-M3", base_url="https://m/anthropic", api_key="k"))
    assert minimax.keeps_prefix_on_final_round is False


@pytest.mark.asyncio
async def test_a_continued_turn_repeats_the_paused_turns_time_note(hass, freezer):
    """Replayed reasoning followed the original note, and a provider refuses it after a changed one."""
    provider = _ScriptedProvider([
        [{"type": llm_base.EV_TOOL, "id": "t1", "name": "get_state", "input": {}}, _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    fake_dispatch = AsyncMock(return_value=(
        {"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))
    started = datetime(2026, 11, 1, 9, 0, 0, tzinfo=timezone.utc)
    later = datetime(2026, 11, 1, 9, 7, 30, tzinfo=timezone.utc)
    first: list = []
    second: list = []

    await hass.config.async_set_time_zone("UTC")

    async def run(messages, events, now, **extra):
        async def emit(name, payload):
            events.append((name, payload))
        freezer.move_to(now)
        with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
             patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
             patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", fake_dispatch):
            return await async_run_agent_turn(
                hass=hass, data=_loop_data(), access_key=MagicMock(), provider=provider,
                session=MagicMock(), messages=messages, options={}, client_ip="agentcli",
                base_url="http://h", emit=emit, cancel=asyncio.Event(), max_iterations=1, **extra)

    held = await run([{"role": "user", "content": "Check it."}], first, started)
    [checkpoint] = [payload for name, payload in first if name == "continue_required"]
    assert checkpoint["turn_started_at"] == started.isoformat()
    from custom_components.phoenix_mcp.agent_chat_views import _continued_turn_start
    resumed = _continued_turn_start({"continue": True, "turn_started_at": checkpoint["turn_started_at"]})
    await run(held, second, later, turn_started_at=resumed)
    operator_then = provider.sent_messages[0][0]["content"]
    operator_now = provider.sent_messages[1][0]["content"]
    assert operator_now == operator_then and "09:07:30" not in operator_now


@pytest.mark.parametrize(("body", "kept"), [
    ({"continue": True, "turn_started_at": "2026-11-01T09:00:00+00:00"}, True),
    ({"continue": True, "turn_started_at": "2026-11-12T09:00:00"}, False),
    ({"continue": True, "turn_started_at": "2999-01-01T00:00:00+00:00"}, False),
    ({"continue": True, "turn_started_at": "\ud800"}, False),
    ({"continue": True, "turn_started_at": 12}, False),
    ({"turn_started_at": "2026-11-12T09:00:00+00:00"}, False),
])
def test_only_a_real_past_start_is_kept_for_a_continue(body, kept):
    from custom_components.phoenix_mcp.agent_chat_views import _continued_turn_start
    assert (_continued_turn_start(body) is not None) is kept


class TestToolLoadingSetting:
    """Each conversation account chooses whether Phoenix loads its tools in parts.

    The setting travels to every turn through ProviderConfig, so the store, the
    resolver and the admin PATCH must agree on its three values and its default.
    """

    @pytest.mark.asyncio
    async def test_the_store_saves_it_and_the_resolver_carries_it(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_tool_loading"))
        iid = await store.add("deepseek", {"api_key": "k", "model": "m", "base_url": "https://d"})
        assert store.resolve(iid).tool_loading == "auto"
        assert await store.set_tool_loading(iid, "never") is True
        assert store.resolve(iid).tool_loading == "never"
        assert next(i for i in store.list_instances() if i["id"] == iid)["tool_loading"] == "never"
        assert store.get(iid)["api_key"] == "k" and store.get(iid)["model"] == "m"
        assert await store.set_tool_loading("nope", "always") is False

    @pytest.mark.asyncio
    async def test_an_unrecognized_stored_value_reads_as_automatic(self, hass):
        from homeassistant.helpers.storage import Store
        store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_tool_loading_bad"))
        iid = await store.add("deepseek", {"api_key": "k", "model": "m", "base_url": "https://d", "tool_loading": "sometimes"})
        assert store.resolve(iid).tool_loading == "auto"

    @pytest.mark.asyncio
    async def test_patch_sets_it_alone_without_touching_the_model(self, hass):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.get = MagicMock(return_value={"kind": "deepseek"})
        secret_store.set_tool_loading = AsyncMock(return_value=True)
        secret_store.set_model = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                           AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"tool_loading": "always"}), instance_id="pid")
        assert resp.status == 200
        secret_store.set_tool_loading.assert_awaited_once_with("pid", "always")
        secret_store.set_model.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("value", ["sometimes", None, True, ""])
    async def test_patch_refuses_an_unknown_value(self, hass, value):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.get = MagicMock(return_value={"kind": "deepseek"})
        secret_store.set_tool_loading = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                           AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"tool_loading": value}), instance_id="pid")
        assert resp.status == 400
        secret_store.set_tool_loading.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_patch_refuses_a_decision_account_and_saves_nothing(self, hass):
        from unittest.mock import AsyncMock
        secret_store = MagicMock()
        secret_store.get = MagicMock(return_value={"kind": "typesafe"})
        secret_store.set_tool_loading = AsyncMock(return_value=True)
        view = agent_chat_views.PhoenixAgentCliProviderView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                           AsyncMock(return_value=secret_store)):
            resp = await view.patch(_admin_request({"tool_loading": "never"}), instance_id="pid")
        assert resp.status == 400
        secret_store.set_tool_loading.assert_not_awaited()


@pytest.mark.asyncio
async def test_claude_keeps_tool_search_blocks_in_order_and_dispatches_only_its_own_calls():
    """Anthropic's tool search runs on its side: its blocks return unchanged, and only tool_use is a call."""
    body = _sse(
        'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":10,"output_tokens":1}}}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"server_tool_use","id":"srv_1","name":"tool_search_tool_bm25","input":{}}}',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\\"query\\": \\"esphome logs\\"}"}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":1,"content_block":{"type":"tool_search_tool_result","tool_use_id":"srv_1","content":{"type":"tool_search_tool_search_result","tool_references":[{"type":"tool_reference","tool_name":"get_esphome_device_logs"}]}}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":1}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":2,"content_block":{"type":"tool_use","id":"tu_1","name":"get_esphome_device_logs","input":{}}}',
        'event: content_block_delta\ndata: {"type":"content_block_delta","index":2,"delta":{"type":"input_json_delta","partial_json":"{\\"file\\": \\"a.yaml\\"}"}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":2}',
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":20}}',
        'event: message_stop\ndata: {"type":"message_stop"}',
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://x", api_key="k"))
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    assert [e["name"] for e in events if e["type"] == llm_base.EV_TOOL] == ["get_esphome_device_logs"]
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["stop_reason"] == "tool_use"
    assert [b["type"] for b in done["assistant_msg"]["content"]] == ["server_tool_use", "tool_search_tool_result", "tool_use"]
    assert done["assistant_msg"]["content"][0]["input"] == {"query": "esphome logs"}
    assert done["assistant_msg"]["content"][1]["content"]["tool_references"][0]["tool_name"] == "get_esphome_device_logs"


@pytest.mark.asyncio
async def test_claude_pause_turn_is_reported_for_the_loop_to_continue():
    body = _sse(
        'event: message_start\ndata: {"type":"message_start","message":{"usage":{"input_tokens":10,"output_tokens":1}}}',
        'event: content_block_start\ndata: {"type":"content_block_start","index":0,"content_block":{"type":"server_tool_use","id":"srv_1","name":"tool_search_tool_bm25","input":{"query":"x"}}}',
        'event: content_block_stop\ndata: {"type":"content_block_stop","index":0}',
        'event: message_delta\ndata: {"type":"message_delta","delta":{"stop_reason":"pause_turn"},"usage":{"output_tokens":3}}',
        'event: message_stop\ndata: {"type":"message_stop"}',
    )
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://x", api_key="k"))
    events = await _collect(provider.stream_turn(
        _FakeSession(_FakeResp(200, body)), system_prompt="s", messages=[], tools=[], options={}))
    done = next(e for e in events if e["type"] == llm_base.EV_DONE)
    assert done["stop_reason"] == "pause_turn"
    assert done["assistant_msg"]["content"] == [{"type": "server_tool_use", "id": "srv_1", "name": "tool_search_tool_bm25",
                                                 "input": {"query": "x"}}]


def test_cache_breakpoints_skip_tool_search_blocks():
    message = {"role": "assistant", "content": [
        {"type": "text", "text": "Looking."}, {"type": "server_tool_use", "id": "s", "name": "tool_search_tool_bm25", "input": {}},
        {"type": "tool_search_tool_result", "tool_use_id": "s", "content": {}}]}
    marked = llm_base._cache_marked_message(message)
    assert "cache_control" in marked["content"][0]
    assert all("cache_control" not in block for block in marked["content"][1:])


_CF_BASE = "https://api.cloudflare.com/client/v4/accounts/0123456789abcdef0123456789abcdef/ai/v1"


def _cf_model(name, task="Text Generation", tools=None):
    row = {"id": name.rsplit("/", 1)[-1], "name": name, "task": {"name": task}, "properties": []}
    if tools is not None:
        row["properties"].append({"property_id": "function_calling", "value": "true" if tools else "false"})
    return row


@pytest.mark.asyncio
@pytest.mark.parametrize("rows,expected", [
    # Where the catalog marks function calling, only those models can run an agent turn.
    ([_cf_model("@cf/openai/gpt-oss-120b", tools=True), _cf_model("@cf/meta/llama-3.1-8b-instruct", tools=False),
      _cf_model("@cf/baai/bge-m3", task="Text Embeddings"), _cf_model("@cf/qwen/qwen3.8-27b", tools=True)],
     ["@cf/openai/gpt-oss-120b", "@cf/qwen/qwen3.8-27b"]),
    # A catalog that marks nothing keeps every text-generation model.
    ([_cf_model("@cf/b/two"), _cf_model("@cf/a/one"), {"name": "not-a-model"}], ["@cf/a/one", "@cf/b/two"]),
])
async def test_cloudflare_lists_tool_capable_models_from_the_account_search(rows, expected):
    cfg = ProviderConfig(kind="cloudflare", model="", base_url=_CF_BASE, api_key="cf-token")
    provider = llm_factory.build_provider(cfg)
    session = _FakeSession(_FakeResp(200, b"", json_data={"result": rows, "success": True, "errors": [], "messages": []}))
    assert await provider.list_models(session) == expected
    assert session.calls[0][1]["url"].startswith(_CF_BASE[:-len("v1")] + "models/search?task=Text%20Generation")


@pytest.mark.asyncio
async def test_cloudflare_chat_posts_to_the_openai_compatible_address():
    cfg = ProviderConfig(kind="cloudflare", model="@cf/openai/gpt-oss-120b", base_url=_CF_BASE, api_key="cf-token")
    provider = OpenAICompatProvider(cfg)
    session = _FakeSession(_FakeResp(200, _sse("data: [DONE]")))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    method, call = session.calls[0]
    assert method == "POST" and call["url"] == _CF_BASE + "/chat/completions"
    assert provider._headers()["Authorization"] == "Bearer cf-token"
    assert call["json"]["stream_options"] == {"include_usage": True}


@pytest.mark.parametrize("status,code,expected,retryable", [
    (429, 3036, "quota", False),
    (429, 4006, "quota", False),
    # A model that needs Workers Paid: the plan, not the credit, is what is missing.
    (403, 5035, "plan_required", False),
    (429, 3040, "rate_limit", True),
])
def test_cloudflare_error_envelope_is_read_and_account_limits_are_not_retried(status, code, expected, retryable):
    from custom_components.phoenix_mcp.llm.base import _http_failure, _http_failure_code
    body = json.dumps({"errors": [{"code": code, "message": f"Cloudflare says {code}."}], "success": False,
                       "result": None, "messages": []})
    event = _http_failure("cloudflare", status, body, code=_http_failure_code(status), retryable=status == 429)
    assert (event["code"], event["retryable"]) == (expected, retryable)
    assert event["provider_detail"] == f"Cloudflare says {code}." and event["provider_code"] == str(code)


class _KillOnRateLimit(_ScriptedProvider):
    """A 429 naming a short wait, during which the operator turns the kill switch on."""

    def __init__(self, turns, data):
        super().__init__(turns)
        self.data = data
        self.requests_after_kill = 0

    async def stream_turn(self, session, *, system_prompt, messages, tools, options):
        if self.data.store.get_settings.return_value.kill_switch:
            self.requests_after_kill += 1
        async for ev in super().stream_turn(session, system_prompt=system_prompt, messages=messages,
                                            tools=tools, options=options):
            if ev.get("code") == "rate_limit":
                self.data.store.get_settings.return_value = GlobalSettings(kill_switch=True)
            yield ev


@pytest.mark.asyncio
async def test_a_rate_limit_wait_ending_after_the_kill_switch_sends_nothing_more(hass):
    """The retry would resend the tool results already read; the turn ends as the switch says."""
    data = _loop_data()
    provider = _KillOnRateLimit([
        [{"type": llm_base.EV_TOOL, "id": "tu1", "name": "get_state", "input": {"entity_id": "sensor.x"}}, _done("tool_use")],
        [_rate_limited(0)],
        [{"type": llm_base.EV_TEXT, "text": "answer built from the earlier tool result"}, _done("end_turn")],
    ], data)
    result = {"content": [{"type": "text", "text": json.dumps({"state": "21"})}]}
    events = []

    async def emit(name, payload):
        events.append((name, payload))

    access_key = MagicMock()
    access_key.id = "tid"
    with patch("custom_components.phoenix_mcp.agent_turn._CONNECT_RETRY_BACKOFF_SECONDS", 0), \
            patch("custom_components.phoenix_mcp.agent_turn._RATE_LIMIT_MARGIN_SECONDS", 0), \
            patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp",
                          AsyncMock(return_value=({"result": result}, "m", "r", "allowed"))):
        await async_run_agent_turn(
            hass=hass, data=data, access_key=access_key, provider=provider,
            session=MagicMock(), messages=[], options={}, client_ip="agentcli",
            base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )
    assert provider.requests_after_kill == 0 and provider.i == 2
    assert [payload["code"] for name, payload in events if name == "error"] == ["kill_switch"]


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["demote", "deactivate", "remove", "sign_out", "rename"])
async def test_an_agent_chat_turn_ends_when_its_administrator_loses_the_role(hass, change):
    """Admission checked the administrator once; a turn outlives that by many rounds and waits."""
    from custom_components.phoenix_mcp.agent_chat_views import _watch_administrator

    owner = await hass.auth.async_create_user("Owner", group_ids=["system-admin"])
    admin = await hass.auth.async_create_user("Second", group_ids=["system-admin"])
    assert owner.is_owner and not admin.is_owner
    session = await hass.auth.async_create_refresh_token(admin, "https://panel.example/")
    cancel = asyncio.Event()
    stop = _watch_administrator(hass, admin.id, session.id, cancel)
    try:
        if change == "demote":
            await hass.auth.async_update_user(admin, group_ids=["system-users"])
        elif change == "deactivate":
            await hass.auth.async_deactivate_user(admin)
        elif change == "remove":
            await hass.auth.async_remove_user(admin)
        elif change == "sign_out":
            hass.auth.async_remove_refresh_token(session)
        else:
            await hass.auth.async_update_user(admin, name="Renamed")
        await hass.async_block_till_done()
        assert cancel.is_set() is (change != "rename")
    finally:
        stop()


@pytest.mark.asyncio
@pytest.mark.parametrize("routed_locally", [True, False])
async def test_a_command_the_local_route_runs_names_no_acting_model(hass, routed_locally):
    """Audit rows and approvals name the model that acted; a local route calls none."""
    from custom_components.phoenix_mcp import agent_chat
    from custom_components.phoenix_mcp.request_authority import acting_model

    seen: dict[str, object] = {}

    async def route(*_args, **_kwargs):
        seen["route"] = acting_model.get()
        return not routed_locally

    provider = _ScriptedProvider([[{"type": llm_base.EV_TEXT, "text": "ok"}, _done("end_turn")]])
    provider.cfg = SimpleNamespace(kind="claude", model="conversation-model")
    real_stream = provider.stream_turn

    async def stream_turn(session, **kwargs):
        seen["model"] = acting_model.get()
        async for ev in real_stream(session, **kwargs):
            yield ev

    provider.stream_turn = stream_turn
    access_key = MagicMock()
    access_key.id = "tid"

    async def emit(_name, _payload):
        return None

    with patch.object(agent_chat, "async_route_chat_command", route), \
            patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await async_run_agent_turn(
            hass=hass, data=_loop_data(), access_key=access_key, provider=provider, session=MagicMock(),
            messages=[{"role": "user", "content": "turn on the kitchen light"}], options={},
            client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event(),
        )
    assert seen["route"] is None
    assert ("model" in seen) is (not routed_locally)
    if not routed_locally:
        assert seen["model"] == ("claude", "conversation-model")


# --- Azure GPT-6 tool turns, probe token field, and closing rounds that keep their tools ---


def test_azure_gpt_deployments_use_the_responses_adapter():
    """Azure refuses function tools on Chat Completions for GPT-5.6 and GPT-6 deployments."""
    for model in ("gpt-6.2-sol", "gpt-6-luna", "GPT-5.6-terra"):
        provider = llm_factory.build_provider(ProviderConfig(
            kind="azure", model=model, base_url="https://r.openai.azure.com/openai/v1", api_key="k"))
        assert isinstance(provider, llm_provider_responses.OpenAIResponsesProvider), model
    for model in ("kimi-k3", "deepseek-v4", "gpt-5.5", "my-deployment"):
        provider = llm_factory.build_provider(ProviderConfig(
            kind="azure", model=model, base_url="https://r.openai.azure.com/openai/v1", api_key="k"))
        assert type(provider) is OpenAICompatProvider, model


@pytest.mark.asyncio
async def test_azure_responses_request_uses_its_own_key_header_and_no_obfuscation_option():
    done = _responses_sse({"type": "response.completed", "response": {"status": "completed", "usage": None}})
    session = _SeqSession(_FakeResp(200, done))
    provider = llm_provider_responses.OpenAIResponsesProvider(ProviderConfig(
        kind="azure", model="gpt-6.2-sol", base_url="https://r.openai.azure.com/openai/v1", api_key="k"))
    assert provider._headers()["api-key"] == "k" and "Authorization" not in provider._headers()
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=_OPENAI_TOOLS, options={}))
    assert "stream_options" not in session.bodies[0] and session.bodies[0]["store"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["azure", "chatgpt"])
async def test_one_token_probes_use_the_completion_token_field(kind):
    session = _SeqSession(_FakeResp(200, json_data={}))
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="gpt-6.2-sol", base_url="https://x/openai/v1", api_key="k"))
    assert await provider.probe_option(session, {}) == 200
    assert session.bodies[0].get("max_completion_tokens") == 1 and "max_tokens" not in session.bodies[0]


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["openrouter", "infron", "azure"])
async def test_a_closing_round_keeps_its_tools_and_forbids_calling_them(kind):
    """OpenRouter wants tools on every request, so the round keeps them and sends tool_choice none."""
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="a/b", base_url="https://x/v1", api_key="k"))
    assert provider.keeps_prefix_on_final_round is True
    done = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")
    session = _SeqSession(_FakeResp(200, done), _FakeResp(200, done))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=_OPENAI_TOOLS,
                                        options={"tool_choice": "none"}))
    await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=_OPENAI_TOOLS, options={}))
    assert session.bodies[0]["tool_choice"] == "none" and session.bodies[0]["tools"]
    assert "tool_choice" not in session.bodies[1]


def test_other_openai_compatible_kinds_keep_their_own_closing_round():
    for kind in ("grok", "deepseek", "chatgpt"):
        provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="https://x", api_key="k"))
        assert provider.keeps_prefix_on_final_round is False


@pytest.mark.asyncio
async def test_responses_closing_round_sends_tool_choice_none():
    done = _responses_sse({"type": "response.completed", "response": {"status": "completed", "usage": None}})
    session = _SeqSession(_FakeResp(200, done))
    await _collect(_responses_provider().stream_turn(
        session, system_prompt="s", messages=[], tools=_OPENAI_TOOLS, options={"tool_choice": "none"}))
    assert session.bodies[0]["tool_choice"] == "none" and session.bodies[0]["tools"]


@pytest.mark.asyncio
async def test_responses_probe_asks_through_the_responses_api():
    """Chat Completions refuses `max` on GPT-6.1 Terra while Responses serves it, so levels are asked here."""
    refusal = json.dumps({"error": {"message": "Invalid value: 'reasoning.effort' is not supported."}})
    session = _SeqSession(_FakeResp(200, json_data={}), _FakeResp(400, body=refusal.encode()),
                          _FakeResp(200, json_data={}))
    provider = _responses_provider("gpt-6.1-terra")
    assert await provider.probe_option(session, {"reasoning_effort": "max"}) == 200
    assert await provider.probe_option(session, {"reasoning_effort": "phoenix-probe-invalid"}) == 400
    assert "effort" in provider.probe_error
    assert await provider.probe_option(session, {"temperature": 0.7}) == 200
    assert session.bodies[0] == {"model": "gpt-6.1-terra", "store": False, "input": "hi",
                                 "max_output_tokens": 16, "reasoning": {"effort": "max"}}
    assert session.bodies[2]["temperature"] == 0.7 and "reasoning" not in session.bodies[2]


@pytest.mark.asyncio
async def test_ollama_cloud_validation_asks_the_endpoint_that_needs_the_key():
    """Its model list is public, so only /api/balance can tell a bad key from a good one."""
    cloud = OpenAICompatProvider(ProviderConfig(kind="ollama_cloud", model="m", base_url="https://ollama.com", api_key="k"))
    session = _FakeSession(_FakeResp(401, b"", text_data="Unauthorized"))
    ok, msg = await cloud.validate(session)
    assert ok is False and "rejected" in msg.lower()
    assert session.calls[-1][1]["url"] == "https://ollama.com/api/balance"
    local = OpenAICompatProvider(ProviderConfig(kind="ollama", model="m", base_url="http://h:11434", api_key=None))
    session = _FakeSession(_FakeResp(200, b"", json_data={"models": []}))
    assert (await local.validate(session))[0] is True
    assert session.calls[-1][1]["url"] == "http://h:11434/api/tags"


@pytest.mark.asyncio
@pytest.mark.parametrize(("model", "as_developer"), [("gpt-6.2-sol", True), ("gpt-6.3-astra", True),
                                                      ("gpt-6.1-terra", False), ("gpt-6-astra", False)])
async def test_gpt_6_2_keeps_the_system_prompt_in_the_cacheable_prefix(model, as_developer):
    done = _responses_sse({"type": "response.completed", "response": {"status": "completed", "usage": None}})
    session = _SeqSession(_FakeResp(200, done))
    await _collect(_responses_provider(model).stream_turn(
        session, system_prompt="SYS", messages=[{"role": "user", "content": "hi"}], tools=[], options={}))
    body = session.bodies[0]
    if as_developer:
        assert "instructions" not in body
        assert body["input"][0] == {"role": "developer", "content": "SYS"}
        assert body["input"][1] == {"role": "user", "content": "hi"}
    else:
        assert body["instructions"] == "SYS" and body["input"][0]["role"] == "user"


def test_a_key_spend_limit_is_a_billing_problem_not_a_rate_limit():
    assert "api_key_spend_limit_exceeded" in llm_base._DEFAULT_BILLING_CODES


# --- provider account audit rows ---


@pytest.fixture
async def audited_accounts(hass, access_key_store):
    """A real account store and a real audit log, with Phoenix's data in place."""
    from homeassistant.helpers.storage import Store

    from custom_components.phoenix_mcp.audit import AuditLog
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.rate_limiter import RateLimiter

    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=AuditLog(), hass=hass)
    hass.data[DOMAIN] = data
    accounts = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_agentcli_audit"))
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=accounts)):
        yield data, accounts


def _audit_row(data) -> dict:
    rows = data.audit.query(limit=1)
    assert rows, "no audit row"
    return json.loads(rows[0].payload)


def _listing_provider(models: list[str]) -> MagicMock:
    provider = MagicMock()
    provider.validate = AsyncMock(return_value=(True, ""))
    provider.list_models = AsyncMock(return_value=models)
    provider.list_model_capabilities = AsyncMock(return_value={})
    provider.model_created = {}
    provider.model_remote = ()
    provider.server_name = None
    return provider


@pytest.mark.asyncio
async def test_provider_account_writes_record_what_they_did_and_never_the_api_key(hass, audited_accounts):
    data, accounts = audited_accounts
    secret = "sk-audit-row-secret-1234"
    providers = agent_chat_views.PhoenixAgentCliProvidersView(); providers.hass = hass
    account = agent_chat_views.PhoenixAgentCliProviderView(); account.hass = hass
    with patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider",
                       return_value=_listing_provider(["deepseek-v4-pro", "deepseek-v4-flash"])), \
            patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        response = await providers.post(_admin_request({"kind": "deepseek", "api_key": secret, "model": "deepseek-v4-pro"}))
        assert response.status == 201, response.text
        instance_id = json.loads(response.text)["instance"]["id"]
        row = data.audit.query(limit=1)[0]
        assert secret not in row.payload and "api_key" not in row.payload
        made = json.loads(row.payload)["created"]
        assert made["id"] == instance_id and made["kind"] == "deepseek" and made["model"] == "deepseek-v4-pro"
        assert made["name"] == accounts.list_instances()[0]["name"]
        target = {"id": instance_id, "kind": "deepseek", "name": made["name"]}

        assert (await account.patch(_admin_request({"model": "deepseek-v4-flash"}), instance_id=instance_id)).status == 200
        assert _audit_row(data) == {"target": target, "changed": {
            "model": {"from": "deepseek-v4-pro", "to": "deepseek-v4-flash"}}}

        assert (await account.patch(_admin_request({"tool_loading": "always"}), instance_id=instance_id)).status == 200
        assert _audit_row(data) == {"target": target, "changed": {
            "tool_loading": {"from": made.get("tool_loading"), "to": "always"}}}

        refresh = agent_chat_views.PhoenixAgentCliRefreshView(); refresh.hass = hass
        assert (await refresh.post(_admin_request(), instance_id=instance_id)).status == 200
        assert _audit_row(data) == {"action": "refresh_models", "target": target, "models": 2}

    probe = agent_chat_views.PhoenixAgentCliProbeCapsView(); probe.hass = hass
    with patch.object(agent_chat_views, "async_probe_capabilities", AsyncMock(return_value=({"tools": True}, 1, False))), \
            patch("custom_components.phoenix_mcp.agent_chat_views.async_get_clientsession", return_value=MagicMock()):
        assert (await probe.post(_admin_request(), instance_id=instance_id)).status == 200
    assert _audit_row(data) == {"action": "probe_capabilities", "target": target, "model": "deepseek-v4-flash",
                                "capabilities": {"tools": True}}

    assert (await account.delete(_admin_request(), instance_id=instance_id)).status == 200
    assert _audit_row(data) == {"deleted": {**target, "settings_cleared": []}}
    assert secret not in "".join(entry.payload or "" for entry in data.audit.query(limit=100))


@pytest.mark.asyncio
async def test_a_decision_threshold_change_records_the_old_and_new_bar(hass, audited_accounts):
    data, accounts = audited_accounts
    instance_id = await accounts.add("local_decision", {"base_url": "http://10.20.30.40:11434/v1", "model": "clef"})
    before = accounts.list_instances()[0]
    account = agent_chat_views.PhoenixAgentCliProviderView(); account.hass = hass
    assert before["decision_threshold"] != 0.75
    assert (await account.patch(_admin_request({"decision_threshold": 0.75}), instance_id=instance_id)).status == 200
    assert _audit_row(data) == {
        "target": {"id": instance_id, "kind": "local_decision", "name": before["name"]},
        "changed": {"decision_threshold": {"from": before["decision_threshold"], "to": 0.75}}}
