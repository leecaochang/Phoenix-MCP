"""Provider model catalogues: automatic mode, retirement, listing, and per-provider request rules."""

from __future__ import annotations

import asyncio
import copy
import json
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import agent_chat_views, provider_constants
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm import provider_openai as provider_openai_module
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
from custom_components.phoenix_mcp.llm.provider_openai import (
    OpenAICompatProvider,
    _filter_chatgpt_models,
    _filter_gemini_models,
    _filter_meta_models,
    _filter_mistral_models,
    _filter_nvidia_models,
    _filter_opencode_models,
    _filter_openrouter_models,
)
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig


class _Content:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def iter_chunked(self, _n: int):
        yield self._data


class _Resp:
    def __init__(self, status=200, body=b"", json_data=None, text=""):
        self.status, self._text = status, text
        self.content = _Content(body or text.encode() or json.dumps(json_data).encode())
        self.headers: dict = {}

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _Session:
    """Answers each request from a queue and records what was sent."""

    def __init__(self, *responses: _Resp) -> None:
        self.responses = list(responses)
        self.calls: list[dict] = []

    def _next(self, **call):
        self.calls.append(call)
        return self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]

    def get(self, url, headers=None, timeout=None, allow_redirects=None, params=None):
        return self._next(method="GET", url=url, params=params, headers=headers, allow_redirects=allow_redirects)

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        # A copy: the provider edits its body in place when it retries.
        return self._next(method="POST", url=url, json=copy.deepcopy(json), headers=headers,
                          allow_redirects=allow_redirects)


def _sse(*frames: str) -> bytes:
    return ("\n\n".join(frames) + "\n\n").encode()


async def _collect(agen):
    return [ev async for ev in agen]


# ---------------------------------------------------------------- store: automatic mode

@pytest.mark.asyncio
async def test_new_account_is_automatic_and_follows_the_catalogue():
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("claude", {"api_key": "k"})
    assert store.resolve(iid).model == ""
    listed = store.list_instances()[0]
    assert listed["model_mode"] == "auto" and listed["model"] == ""

    await store.set_catalog(iid, ["claude-haiku-4-5", "claude-opus-4-8"], {}, "t1")
    assert store.resolve(iid).model == "claude-opus-4-8"

    # The provider ships a newer model; the account follows it with no edit.
    await store.set_catalog(iid, ["claude-opus-5-5", "claude-opus-4-8", "claude-haiku-4-5"], {}, "t2")
    assert store.resolve(iid).model == "claude-opus-5-5"
    assert store.list_instances()[0]["model"] == "claude-opus-5-5"


@pytest.mark.asyncio
async def test_a_retired_explicit_model_is_replaced_but_a_custom_one_is_not():
    store = llm_accounts.AgentCliStore(AsyncMock())
    retired = await store.add("deepseek", {"api_key": "a", "model": "deepseek-v4-flash"})
    custom = await store.add("deepseek", {"api_key": "b", "model": "my-finetune"})
    for iid in (retired, custom):
        await store.set_catalog(iid, ["deepseek-v4-flash", "deepseek-v4-pro"], {}, "t1")
    assert store.resolve(retired).model == "deepseek-v4-flash"

    for iid in (retired, custom):
        await store.set_catalog(iid, ["deepseek-flash", "deepseek-v4-pro"], {}, "t2")
    assert store.resolve(retired).model == "deepseek-flash"
    assert store.list_instances()[0]["model_replaced_from"] in (None, "deepseek-v4-flash")
    assert store.resolve(custom).model == "my-finetune"
    # A per-surface override (Voice, AI Task, the chat dropdown) gets the same rule:
    # an id the provider never listed is honoured, a retired one is replaced.
    assert store.resolve(retired, "x-y").model == "x-y"
    assert store.resolve(retired, "deepseek-v4-flash").model == "deepseek-flash"


@pytest.mark.asyncio
async def test_an_empty_listing_never_replaces_the_catalogue():
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("claude", {"api_key": "k"})
    await store.set_catalog(iid, ["claude-opus-4-8"], {}, "t1")
    assert await store.set_catalog(iid, [], {}, "t2") is False
    assert store.resolve(iid).model == "claude-opus-4-8"


@pytest.mark.asyncio
async def test_automatic_mode_skips_a_model_that_cannot_call_tools():
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("chatgpt", {"api_key": "k"})
    await store.set_catalog(iid, ["gpt-6-sol", "gpt-5-sol"], {}, "t1")
    assert store.resolve(iid).model == "gpt-6-sol"
    await store.record_refusal(iid, "gpt-6-sol", "tools", utcnow().isoformat())
    assert store.resolve(iid).model == "gpt-5-sol"
    # The learned refusal expires like every other learned refusal.
    stale = (utcnow() - timedelta(days=3650)).isoformat()
    store._data[iid]["learned"] = {"gpt-6-sol": {"tools": stale}}
    assert store.resolve(iid).model == "gpt-6-sol"


@pytest.mark.asyncio
async def test_resolve_carries_the_declared_off_switch_and_effort_support():
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("claude", {"api_key": "k", "model": "claude-sonnet-5-5"})
    await store.set_catalog(iid, ["claude-sonnet-5-5", "claude-haiku-4-5", "claude-opus-4-8"], {}, "t1")
    await store.set_capabilities(iid, {
        "claude-sonnet-5-5": {"thinking": True, "thinking_off": "between_tools"},
        "claude-haiku-4-5": {"thinking": True, "thinking_off": "disabled", "effort": False},
    }, "t1")
    sonnet = store.resolve(iid)
    assert (sonnet.thinking_off, sonnet.effort) == ("between_tools", None)
    haiku = store.resolve(iid, "claude-haiku-4-5")
    assert (haiku.thinking_off, haiku.effort) == ("disabled", False)
    # Nothing declared stays unknown, never "cannot".
    opus = store.resolve(iid, "claude-opus-4-8")
    assert (opus.thinking_off, opus.effort) == (None, None)


@pytest.mark.asyncio
async def test_claude_turn_sends_the_declared_off_and_learns_nothing_from_thinking_refusals():
    sonnet = ProviderConfig(kind="claude", model="claude-sonnet-5-5", base_url="https://a", api_key="k",
                            thinking_off="between_tools")
    refusal = _Resp(status=400, text=json.dumps({"error": {"type": "invalid_request_error",
                    "message": "thinking blocks in the latest assistant message cannot be modified"}}))
    session = _Session(refusal)
    events = await _collect(ClaudeProvider(sonnet).stream_turn(
        session, system_prompt="s", messages=[], tools=[],
        options={"thinking": False, "effort": "max", "show_thinking": True}))
    sent = session.calls[0]["json"]
    assert sent["thinking"] == {"type": "between_tools"}
    assert sent["output_config"] == {"effort": "high"}
    failure = events[-1]
    assert failure["type"] == "provider_error" and failure.get("refused") is None
    # MiniMax publishes no capabilities, so its thinking refusals still teach.
    minimax = ProviderConfig(kind="minimax", model="MiniMax-M3", base_url="https://m", api_key="k")
    events = await _collect(ClaudeProvider(minimax).stream_turn(
        _Session(refusal), system_prompt="s", messages=[], tools=[], options={"thinking": True}))
    assert events[-1].get("refused") == "thinking"


def test_plan_routes_carry_their_terms_note():
    """Routes whose terms forbid use from application backends say so in the form."""
    notes = {
        (kind, choice.value): choice.public().get("note_key")
        for kind, definition in llm_accounts.PROVIDER_DEFINITIONS.items()
        for field in definition.fields for choice in field.choices or ()
    }
    assert notes[("zai", "coding")] == "settings.agentcliZaiCodingTerms"
    for route in ("token_plan", "token_plan_sgp", "token_plan_ams"):
        assert notes[("mimo", route)] == "settings.agentcliMimoTokenPlanTerms"
    assert notes[("zai", "standard")] is None and notes[("mimo", "payg")] is None
    assert {key for (_kind, _value), key in notes.items() if key} == {
        "settings.agentcliZaiCodingTerms", "settings.agentcliMimoTokenPlanTerms"}


@pytest.mark.asyncio
async def test_decision_accounts_never_follow_the_catalogue():
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("typesafe", {"api_key": "k", "model": "jev-1.13.0"})
    await store.set_catalog(iid, ["jev-1.13.0", "jev-2.0.0"], {}, "t1")
    assert store.resolve(iid, purpose="decision").model == "jev-1.13.0"
    assert store.list_instances()[0]["model_mode"] == "fixed"


# ---------------------------------------------------------------- Anthropic listing

@pytest.mark.asyncio
async def test_claude_list_models_follows_pagination_and_reads_capabilities():
    page1 = {"data": [{"id": "claude-opus-5-5", "created_at": "2026-07-24T00:00:00Z",
                       "capabilities": {"image_input": {"supported": True},
                                        "thinking": {"supported": True},
                                        "effort": {"supported": True, "low": {"supported": True},
                                                   "high": {"supported": True}, "max": {"supported": False}}}}],
             "has_more": True, "last_id": "claude-opus-5-5"}
    page2 = {"data": [{"id": "claude-haiku-4-5", "created_at": "1970-01-01T00:00:00Z",
                       "capabilities": {"image_input": {"supported": False}}},
                      {"id": "claude-sonnet-5-5", "created_at": "1970-01-01T00:00:00Z",
                       "capabilities": {"thinking": {"supported": True, "types": {
                           "adaptive": {"supported": True}, "disabled": {"supported": False},
                           "between_tools": {"supported": True}}}}},
                      {"id": "claude-opus-5", "created_at": "1970-01-01T00:00:00Z",
                       "capabilities": {"thinking": {"supported": True, "types": {
                           "adaptive": {"supported": True}, "disabled": {"supported": True}}},
                           "effort": {"supported": False}}},
                      {"id": "claude-sonnet-5", "created_at": "1970-01-01T00:00:00Z",
                       "capabilities": {"thinking": {"supported": True, "types": {
                           "disabled": {"supported": True}, "between_tools": {"supported": True}}}}},
                      {"id": "claude-fable-5-2", "created_at": "1970-01-01T00:00:00Z",
                       "capabilities": {"thinking": {"supported": True, "types": {
                           "adaptive": {"supported": True}, "disabled": {"supported": False},
                           "enabled": {"supported": False}}}}}], "has_more": False}
    session = _Session(_Resp(json_data=page1), _Resp(json_data=page2))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="", base_url="https://a", api_key="k"))
    models = await provider.list_models(session)
    assert models == ["claude-opus-5-5", "claude-haiku-4-5", "claude-sonnet-5-5", "claude-opus-5", "claude-sonnet-5",
                      "claude-fable-5-2"]
    assert session.calls[0]["params"]["limit"] == "1000"
    assert session.calls[1]["params"]["after_id"] == "claude-opus-5-5"
    assert provider.model_created == {"claude-opus-5-5": pytest.approx(1784851200.0)}
    caps = await provider.list_model_capabilities(session, models)
    assert caps["claude-opus-5-5"] == {"vision": True, "thinking": True, "effort_levels": ["low", "high"]}
    assert caps["claude-haiku-4-5"] == {"vision": False}
    # How Off is sent: disabled, a real off, before between_tools; "" where thinking cannot stop.
    assert caps["claude-sonnet-5-5"] == {"thinking": True, "thinking_off": "between_tools"}
    assert caps["claude-opus-5"] == {"thinking": True, "thinking_off": "disabled", "effort": False}
    assert caps["claude-sonnet-5"] == {"thinking": True, "thinking_off": "disabled"}
    assert caps["claude-fable-5-2"] == {"thinking": True, "thinking_off": ""}


@pytest.mark.asyncio
async def test_claude_list_models_without_a_configured_model_has_no_fallback():
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="", base_url="https://a", api_key="k"))
    assert await provider.list_models(_Session(_Resp(status=500))) == []


@pytest.mark.asyncio
async def test_claude_adaptive_thinking_rejection_retries_with_an_enabled_budget():
    llm_base._CLAUDE_NO_ADAPTIVE.clear()
    err = _Resp(status=400, text=json.dumps({"error": {"type": "invalid_request_error",
                "message": "adaptive thinking is not supported on this model"}}))
    ok = _Resp(body=_sse(
        'data: {"type":"message_start","message":{"usage":{"input_tokens":1}}}',
        'data: {"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}',
        'data: {"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"hi"}}',
        'data: {"type":"content_block_stop","index":0}',
        'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":2}}',
        'data: {"type":"message_stop"}'))
    session = _Session(err, ok)
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-haiku-x", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(
        session, system_prompt="s", messages=[], tools=[], options={"max_tokens": 8000}))
    assert [e for e in events if e["type"] == "message_done"]
    first, second = (c["json"] for c in session.calls)
    assert first["thinking"]["type"] == "adaptive" and "output_config" in first
    assert second["thinking"] == {"type": "enabled", "budget_tokens": 4000}
    assert "output_config" not in second
    assert any(model == "claude-haiku-x" for _base, model in llm_base._CLAUDE_NO_ADAPTIVE)
    llm_base._CLAUDE_NO_ADAPTIVE.clear()


@pytest.mark.asyncio
async def test_claude_overloaded_stream_error_is_retryable_and_504_is_transient():
    overloaded = _Resp(body=_sse('data: {"type":"error","error":{"type":"overloaded_error","message":"x"}}'))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://a", api_key="k"))
    events = await _collect(provider.stream_turn(
        _Session(overloaded), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["type"] == "provider_error" and events[-1]["retryable"] is True

    gateway = _Resp(status=504, text=json.dumps({"error": {"type": "timeout_error", "message": "x"}}))
    events = await _collect(provider.stream_turn(
        _Session(gateway), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["retryable"] is True

    billing = _Resp(status=402, text=json.dumps({"error": {"type": "billing_error", "message": "x"}}))
    events = await _collect(provider.stream_turn(
        _Session(billing), system_prompt="s", messages=[], tools=[], options={}))
    assert events[-1]["retryable"] is False and events[-1]["code"] == "quota"


# ---------------------------------------------------------------- OpenAI-compatible request rules

def _openai(kind="chatgpt", model="gpt-x"):
    return OpenAICompatProvider(ProviderConfig(kind=kind, model=model, base_url="https://h/v1", api_key="k"))


_DONE_BODY = _sse(
    'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":null}]}',
    'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}', "data: [DONE]")
_TOOL = [{"type": "function", "function": {"name": "t", "parameters": {}}}]


@pytest.mark.asyncio
async def test_openai_responses_only_refusal_is_learned_as_no_tools():
    reject = _Resp(status=400, text=json.dumps({"error": {
        "message": "Function calling is not supported with this model on Chat Completions; use the Responses API.",
        "type": "invalid_request_error"}}))
    events = await _collect(_openai().stream_turn(
        _Session(reject), system_prompt="s", messages=[], tools=_TOOL, options={}))
    assert events[-1]["refused"] == "tools"
    # An unrelated 400 that merely contains the word "tools" teaches nothing.
    other = _Resp(status=400, text=json.dumps({"error": {"message": "Invalid schema for tools[0]", "type": "x"}}))
    events = await _collect(_openai().stream_turn(
        _Session(other), system_prompt="s", messages=[], tools=_TOOL, options={}))
    assert events[-1]["refused"] is None


@pytest.mark.asyncio
async def test_probe_uses_max_completion_tokens_for_openai():
    session = _Session(_Resp(status=200))
    await _openai().probe_option(session, {})
    assert "max_completion_tokens" in session.calls[0]["json"] and "max_tokens" not in session.calls[0]["json"]
    session = _Session(_Resp(status=200))
    await _openai("deepseek", "m").probe_option(session, {})
    assert "max_tokens" in session.calls[0]["json"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "message", "answer"), [
    (400, "Could not finish the message because max_tokens or model output limit was reached. "
          "Please try again with higher max_tokens.", 200),
    (400, "Unsupported value: 'reasoning_effort' does not support 'bogus' with this model.", 400),
    (401, "Could not finish the message because max_tokens or model output limit was reached.", 401),
])
async def test_a_probe_that_only_ran_out_of_output_counts_as_accepted(status, message, answer):
    """OpenAI's GPT-6 models refuse the one-token control instead of cutting it short; its options passed."""
    session = _Session(_Resp(status=status, json_data={"error": {"message": message, "type": "invalid_request_error"}}))
    assert await _openai("chatgpt", "gpt-6.1-terra").probe_option(session, {}) == answer


def test_groq_tool_results_carry_no_name_but_others_keep_it():
    result = [{"tool_use_id": "c1", "tool_name": "t", "content": "x"}]
    for kind, expect in (("groq", False), ("deepseek", True)):
        messages: list[dict] = []
        _openai(kind, "m").append_tool_results(messages, result)
        assert ("name" in messages[0]) is expect


@pytest.mark.asyncio
async def test_kimi_and_openrouter_replay_reasoning_with_tool_calls():
    tool_frame = ('data: {"choices":[{"delta":{"reasoning_content":"think","reasoning_details":[{"type":"x","id":1}],'
                  '"tool_calls":[{"index":0,"id":"c1","function":{"name":"t","arguments":"{}"}}]},"finish_reason":null}]}')
    body = _sse(tool_frame, 'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}', "data: [DONE]")
    for kind in ("kimi", "openrouter"):
        events = await _collect(_openai(kind, "m").stream_turn(
            _Session(_Resp(body=body)), system_prompt="s", messages=[], tools=_TOOL, options={}))
        message = next(e for e in events if e["type"] == "message_done")["assistant_msg"]
        # OpenRouter replays its structured details; the others replay the text.
        assert ("reasoning_content" in message) is (kind == "kimi")
        assert ("reasoning_details" in message) is (kind == "openrouter")
    events = await _collect(_openai("groq", "m").stream_turn(
        _Session(_Resp(body=body)), system_prompt="s", messages=[], tools=_TOOL, options={}))
    assert "reasoning_content" not in next(e for e in events if e["type"] == "message_done")["assistant_msg"]


# ---------------------------------------------------------------- catalogue filters

def test_chatgpt_filter_drops_responses_only_and_special_purpose_models():
    ids = ["gpt-6-sol", "gpt-6-sol-pro", "o3-deep-research", "gpt-live-1", "gpt-5.6-cyber",
           "gpt-5.3-codex", "chat-latest", "gpt-audio", "o4-mini"]
    assert _filter_chatgpt_models(ids) == ["gpt-6-sol", "o4-mini"]


def test_gemini_filter_drops_media_and_live_models():
    ids = ["models/gemini-3.8-flash", "gemini-3.8-live", "gemini-3.8-flash-tts", "gemini-3.1-flash-image",
           "gemini-2.5-flash-native-audio-preview", "gemini-embedding-001", "gemini-3.5-flash-lite"]
    assert _filter_gemini_models(ids) == ["gemini-3.8-flash", "gemini-3.5-flash-lite"]


def test_opencode_legacy_allows_qualified_qwen_models_without_opening_the_family():
    ids = ["gpt-5.5", "claude-sonnet-5-5", "gemini-3.8-flash", "jev-1.13", "grok-4.7", "muse-spark-1.3",
           "qwen3.8-max", "qwen3.5-plus", "qwen3.8-flash", "qwen-next", "deepseek-flash", "kimi-k3", "glm-5.3",
           "big-pickle", "minimax-m3"]
    # big-pickle is a free model, which OpenCode refuses outside its own app.
    assert _filter_opencode_models(ids) == [
        "deepseek-flash", "glm-5.3", "kimi-k3", "minimax-m3", "qwen3.5-plus", "qwen3.8-max",
    ]


@pytest.mark.parametrize("verified_only", [False, True])
def test_opencode_never_restores_an_unsupported_catalog(verified_only):
    assert _filter_opencode_models(
        ["gpt-6.1-sol", "claude-sonnet-5-5", "qwen3.8-flash", "jev-1.13"],
        verified_only=verified_only,
    ) == []


def test_opencode_console_requires_per_model_endpoint_evidence():
    ids = ["qwen3.8-max", "qwen3.5-plus", "qwen3.8-flash", "kimi-k3", "new-vendor-model", "test"]
    assert _filter_opencode_models(ids, verified_only=True) == ["kimi-k3", "qwen3.5-plus", "qwen3.8-max"]
    assert _filter_opencode_models(ids) == ["kimi-k3", "new-vendor-model", "qwen3.5-plus", "qwen3.8-max", "test"]


@pytest.mark.asyncio
@pytest.mark.parametrize("base_url", ["https://opencode.ai/zen/v1", provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL])
async def test_opencode_lists_only_its_chat_rows_and_reads_their_declared_reasoning(base_url):
    """Both routes list embedding, speech, video and image models too; each row names its type."""
    rows = [
        {"id": "kimi-k3.1-pro", "type": "chat", "capabilities": {
            "tools": {"supported": True},
            "reasoning": {"supported": True, "effort": ["low", "high", "max"],
                          "default": {"type": "effort", "value": "max"}}}},
        {"id": "amazon-ergo-1.0", "type": "chat", "capabilities": {"tools": {"supported": True}}},
        {"id": "bge-m3", "type": "embedding"}, {"id": "kokoro-82m", "type": "speech"},
        {"id": "seedance-2.5", "type": "video"}, {"id": "seedream-5.5", "type": "image"},
    ]
    session = _Session(_Resp(json_data={"data": rows}))
    provider = OpenAICompatProvider(ProviderConfig("opencode", "kimi-k3.1-pro", base_url, "k"))
    models = await provider.list_models(session)
    assert models == ["amazon-ergo-1.0", "kimi-k3.1-pro"]
    caps = await provider.list_model_capabilities(session, models)
    assert caps["kimi-k3.1-pro"] == {"tools": True, "effort_levels": ["low", "high", "max"], "thinking_default": "max"}
    assert caps["amazon-ergo-1.0"] == {"tools": True}


@pytest.mark.asyncio
async def test_opencode_setup_routes_are_explicit_and_credentials_keep_their_identity(hass):
    from custom_components.phoenix_mcp.provider_constants import (
        AGENT_CHAT_OPENCODE_BASE_URL, AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    )

    # A new account without a route starts on Console; a stored one without a route stays on Zen.
    legacy = await agent_chat_views._probe_config("opencode", {"api_key": "secret", "endpoint_id": "zen"})
    fresh = await agent_chat_views._probe_config("opencode", {"api_key": "secret"})
    assert isinstance(fresh, ProviderConfig) and fresh.base_url == AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL
    console = await agent_chat_views._probe_config("opencode", {
        "api_key": "secret", "endpoint_id": "console", "base_url": "https://untrusted.example",
    })
    assert isinstance(legacy, ProviderConfig) and isinstance(console, ProviderConfig)
    assert legacy.base_url == AGENT_CHAT_OPENCODE_BASE_URL
    assert console.base_url == AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL
    assert "base_url" not in agent_chat_views._stored_setup_config(console)
    assert agent_chat_views._stored_setup_config(console)["endpoint_id"] == "console"
    assert isinstance(await agent_chat_views._probe_config("opencode", {
        "api_key": "secret", "endpoint_id": "https://untrusted.example",
    }), llm_base.ProbeConfigError)
    old = {"api_key": "secret", "model": "kimi-k3"}
    store = llm_accounts.AgentCliStore(AsyncMock())
    iid = await store.add("opencode", old)
    snapshot = copy.deepcopy(store.get(iid))
    assert store.resolve(iid).base_url == AGENT_CHAT_OPENCODE_BASE_URL
    assert store.resolve(iid).model == "kimi-k3"
    assert store.has_duplicate("opencode", agent_chat_views._stored_setup_config(console))
    assert store.get(iid) == snapshot
    public = next(p for p in llm_accounts._provider_catalog() if p["kind"] == "opencode")
    assert "Bearer secret" not in json.dumps(public)
    assert "https://" not in json.dumps(public)
    assert [c["value"] for c in public["fields"][0]["choices"]] == ["console", "zen"]


@pytest.mark.asyncio
@pytest.mark.parametrize("route", ["zen", "console"])
@pytest.mark.parametrize("model", ["qwen3.8-max", "qwen3.5-plus"])
async def test_opencode_catalog_and_all_inference_probes_use_their_own_urls(route, model):
    cfg = await agent_chat_views._probe_config("opencode", {
        "api_key": "secret", "endpoint_id": route, "model": model,
    })
    provider = OpenAICompatProvider(cfg)
    base = "https://opencode.ai/zen/v1" if route == "zen" else "https://opencode.ai/inference/openai/v1"
    catalog = f"{base}/models" if route == "zen" else "https://opencode.ai/inference/v1/models"
    session = _Session(_Resp(json_data={"data": [{"id": "kimi-k3"}, {"id": "qwen3.8-max"}, {"id": "qwen3.5-plus"}, {"id": "qwen3.8-flash"}]}))
    assert await provider.validate(session) == (True, "")
    assert await provider.list_models(session) == ["kimi-k3", "qwen3.5-plus", "qwen3.8-max"]
    assert await provider.probe_option(session, {}) == 200
    await provider.probe_image(session, "image", "question")
    assert [c["url"] for c in session.calls] == [catalog, catalog, f"{base}/chat/completions", f"{base}/chat/completions"]
    assert all(c["allow_redirects"] is False for c in session.calls)
    assert all(c["headers"]["Authorization"] == "Bearer secret" for c in session.calls)


def test_opencode_does_not_redirect_credentials_from_a_saved_custom_url():
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="custom", base_url="https://operator.example/v1", endpoint_id="console",
    ))
    assert provider._models_url() == "https://operator.example/v1/models"
    assert provider._chat_url() == "https://operator.example/v1/chat/completions"


@pytest.mark.asyncio
@pytest.mark.parametrize("data", [None, {}, [None, "bad", {"id": 12}, {"id": ""}, {"id": "qwen3.8-flash"}]])
async def test_opencode_console_catalog_refuses_bad_rows_without_restoring_the_saved_model(data):
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="qwen3.8-max", base_url=provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    ))
    assert await provider.list_models(_Session(_Resp(json_data={"data": data}))) == []


@pytest.mark.asyncio
async def test_opencode_console_refuses_other_api_families_before_any_network_call():
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="qwen3.8-flash", base_url=provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    ))
    session = _Session()
    events = await _collect(provider.stream_turn(session, system_prompt="", messages=[], tools=[], options={}))
    assert events[0]["code"] == "model_api_unsupported" and not events[0]["retryable"]
    assert await provider.probe_option(session, {}) == 400
    assert await provider.probe_image(session, "image", "question") == (400, "")
    assert await provider.list_models(_Session(_Resp(status=503))) == []
    assert session.calls == []


@pytest.mark.asyncio
async def test_opencode_replays_reasoning_and_complete_tool_calls_without_usage_flags():
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="qwen3.8-max", base_url=provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    ))
    frame = {"choices": [{"delta": {"reasoning_content": "retained reasoning", "tool_calls": [{
        "index": 0, "id": "call_1", "function": {"name": "read", "arguments": '{"x":1}'},
    }]}, "finish_reason": "tool_calls"}]}
    session = _Session(_Resp(body=_sse("data: " + json.dumps(frame))))
    tools = provider.format_tools([{"name": "read", "description": "Read", "inputSchema": {
        "type": "object", "properties": {"x": {"type": "integer"}}, "required": ["x"],
    }}])
    assert tools[0]["function"]["parameters"]["properties"]["x"] == {"type": "integer"}
    messages = [{"role": "user", "content": "Read."}]
    events = await _collect(provider.stream_turn(session, system_prompt="", messages=messages, tools=tools, options={}))
    assistant = events[-1]["assistant_msg"]
    assert assistant["reasoning_content"] == "retained reasoning"
    assert not any(e["type"] == "thinking_delta" for e in events)
    provider.append_assistant(messages, assistant)
    provider.append_tool_results(messages, [{"tool_use_id": "call_1", "tool_name": "read", "content": "1"}])
    await _collect(provider.stream_turn(session, system_prompt="", messages=messages, tools=tools, options={}))
    body = session.calls[-1]["json"]
    assert body["messages"][-2] == assistant
    assert body["messages"][-1]["tool_call_id"] == "call_1"
    assert body["tools"] == tools
    assert "stream_options" not in body


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "error", "code", "retryable"), [
    (401, {"type": "CreditsError", "message": "Insufficient balance."}, "quota", False),
    (402, {"message": "No credit."}, "quota", False),
    (429, {"type": "RateLimitError", "message": "Slow down."}, "rate_limit", True),
    # A free model outside OpenCode's app: a refusal of this request, not a bad key.
    (403, {"type": "FreeTierError", "message": "Free tier requires OpenCode."}, "provider_rejected", False),
])
async def test_opencode_console_keeps_billing_and_rate_limit_classifications(status, error, code, retryable):
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="qwen3.8-max", base_url=provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    ))
    session = _Session(_Resp(status=status, text=json.dumps({"error": error})))
    events = await _collect(provider.stream_turn(session, system_prompt="", messages=[], tools=[], options={}))
    assert events[0]["code"] == code and events[0]["retryable"] is retryable
    assert len(session.calls) == 1


@pytest.mark.asyncio
async def test_opencode_stream_cancellation_closes_the_response_without_retrying():
    entered, closed = asyncio.Event(), asyncio.Event()

    class WaitingContent:
        async def iter_chunked(self, _n):
            entered.set()
            await asyncio.Event().wait()
            yield b""

    class WaitingResponse(_Resp):
        async def __aexit__(self, *_a):
            closed.set()
            return False

    response = WaitingResponse()
    response.content = WaitingContent()
    session = _Session(response)
    provider = OpenAICompatProvider(ProviderConfig(
        kind="opencode", model="kimi-k3", base_url=provider_constants.AGENT_CHAT_OPENCODE_CONSOLE_BASE_URL,
    ))
    task = asyncio.create_task(_collect(provider.stream_turn(
        session, system_prompt="", messages=[], tools=[], options={},
    )))
    await asyncio.wait_for(entered.wait(), timeout=2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert closed.is_set() and len(session.calls) == 1


def test_meta_filter_excludes_non_chat_and_data_sharing_models():
    ids = ["muse-spark-1.3", "muse-spark-1.3-contributor", "muse-image-1.0", "sam-3.1"]
    assert _filter_meta_models(ids) == ["muse-spark-1.3"]
    # With no chat line it recognises, every id is offered, except one that trains on prompts.
    assert _filter_meta_models(["muse-nova-2.0", "muse-nova-2.0-contributor"]) == ["muse-nova-2.0"]
    assert _filter_meta_models(["muse-spark-1.3-contributor"]) == []


def test_mistral_filter_keeps_deprecated_models_and_drops_labs_and_magistral():
    caps = {"completion_chat": True, "function_calling": True}
    rows = [{"id": "mistral-medium-latest", "capabilities": caps},
            # Deprecated is not retired: it stays selectable until Mistral stops listing it.
            {"id": "mistral-old", "capabilities": caps, "deprecation": "2026-01-01T00:00:00Z"},
            {"id": "labs-thing", "capabilities": caps}, {"id": "magistral-medium-latest", "capabilities": caps},
            {"id": "mistral-archived", "capabilities": caps, "archived": True},
            {"id": "mistral-embed", "capabilities": {"completion_chat": False, "function_calling": False}}]
    assert _filter_mistral_models(rows) == ["mistral-medium-latest", "mistral-old"]
    # A past deprecation date does not expire the row either.
    assert not llm_base._is_expired(rows[1])


def test_mistral_capabilities_mark_deprecation_and_its_named_replacement():
    caps = {"completion_chat": True, "function_calling": True}
    rows = [{"id": "mistral-medium-3-5", "capabilities": caps, "deprecation": "2026-10-31T00:00:00Z",
             "deprecation_replacement_model": "mistral-large-4"},
            {"id": "mistral-large-4", "capabilities": caps}]
    out = provider_openai_module._mistral_capabilities(rows, ["mistral-medium-3-5", "mistral-large-4"])
    assert out["mistral-medium-3-5"] == {"tools": True, "deprecated": True, "replacement": "mistral-large-4"}
    assert out["mistral-large-4"] == {"tools": True}


@pytest.mark.asyncio
async def test_a_deprecated_model_leaves_automatic_mode_and_hands_over_to_its_named_replacement():
    store = llm_accounts.AgentCliStore(AsyncMock())
    auto = await store.add("mistral", {"api_key": "a"})
    pinned = await store.add("mistral", {"api_key": "b", "model": "mistral-medium-3-5"})
    for iid in (auto, pinned):
        await store.set_catalog(iid, ["mistral-medium-3-5", "mistral-large-2512", "mistral-small-4"], {}, "t1")
        await store.set_capabilities(iid, {
            "mistral-medium-3-5": {"tools": True, "deprecated": True, "replacement": "mistral-small-4"},
            # The top tier, but announced for retirement.
            "mistral-large-2512": {"tools": True, "deprecated": True},
            "mistral-small-4": {"tools": True},
        }, "t1")
    # Automatic mode skips both deprecated models; an explicit choice keeps its model while it is listed.
    assert store.resolve(auto).model == "mistral-small-4"
    store._data[pinned]["model"] = "mistral-medium-3-5"
    assert store.resolve(pinned).model == "mistral-medium-3-5"
    # Once Mistral stops listing it, the replacement it named takes over, not the family heuristic.
    for iid in (auto, pinned):
        await store.set_catalog(iid, ["mistral-medium-latest", "mistral-small-4"], {}, "t2")
        await store.set_capabilities(iid, {"mistral-medium-latest": {"tools": True}, "mistral-small-4": {"tools": True}}, "t2")
    assert store.resolve(pinned).model == "mistral-small-4"


def test_catalogue_filters_keep_ember_and_drop_domain_fine_tunes():
    assert provider_openai_module._filter_meta_models(
        ["muse-ember-1.0", "muse-spark-1.3", "muse-wonder-1.0", "muse-spark-1.3-contributor", "muse-voice-1"]
    ) == ["muse-ember-1.0", "muse-spark-1.3", "muse-wonder-1.0"]
    assert _filter_nvidia_models(["writer/palmyra-creative-122b", "writer/palmyra-med-70b-32k",
                                  "writer/palmyra-fin-70b-32k", "meta/codellama-70b",
                                  "nvidia/nemotron-3-super-120b-a12b"]) == ["nvidia/nemotron-3-super-120b-a12b"]
    # MiniMax's Anthropic-compatible API lists only these; the fallback no longer keeps retired M2 ids alive.
    assert provider_constants.AGENT_CHAT_MINIMAX_MODELS == ("MiniMax-M4", "MiniMax-M3.1-Flash", "MiniMax-M3")


def test_nvidia_cap_leaves_its_reasoning_models_their_default_output():
    # Kimi K2.6 and Nemotron 3 Super default to 16384 output tokens and share them with reasoning.
    assert provider_constants.AGENT_CHAT_NVIDIA_MAX_TOKENS >= 16384


def test_groq_drops_rows_it_no_longer_serves():
    assert llm_base._is_expired({"id": "old", "active": False})
    assert not llm_base._is_expired({"id": "new", "active": True})


def test_nvidia_and_openrouter_filters_drop_non_chat_entries():
    assert _filter_nvidia_models(["meta/llama-3.3-70b", "nvidia/nvclip", "meta/llama-guard-4-12b",
                                  "nvidia/nemotron-4-340b-reward", "nvidia/embed-qa-4"]) == ["meta/llama-3.3-70b"]
    rows = [{"id": "a/chat", "supported_parameters": ["tools"], "architecture": {"output_modalities": ["text"]}},
            {"id": "a/chat:batch", "supported_parameters": ["tools"]},
            {"id": "a/img", "supported_parameters": ["tools"], "architecture": {"output_modalities": ["image", "text"]}},
            {"id": "a/notools", "supported_parameters": []}]
    assert _filter_openrouter_models(rows) == ["a/chat"]


@pytest.mark.asyncio
async def test_models_past_their_shutdown_date_are_not_listed():
    past = (utcnow() - timedelta(days=2)).date().isoformat()
    future = (utcnow() + timedelta(days=200)).date().isoformat()
    body = {"data": [{"id": "gpt-old", "created": 1, "shutdown_date": past},
                     {"id": "gpt-new", "created": 2, "shutdown_date": future},
                     {"id": "gpt-keep", "created": 3, "shutdown_date": None}]}
    provider = _openai()
    models = await provider.list_models(_Session(_Resp(json_data=body)))
    assert sorted(models) == ["gpt-keep", "gpt-new"]
    assert provider.model_created["gpt-keep"] == 3


def _ollama(session_body: bytes) -> tuple:
    provider = OpenAICompatProvider(ProviderConfig(
        kind="ollama", model="fallback", base_url="http://ollama:11434", api_key=""))
    return provider, _Session(_Resp(body=session_body))


@pytest.mark.parametrize("body", [b"[1, 2]", b'{"models": [1, 2]}', b'{"models": "x"}', b"null", b"{"])
async def test_a_malformed_catalogue_is_no_listing_rather_than_an_error(body):
    provider, session = _ollama(body)
    assert await provider.list_models(session) == ["fallback"]


async def test_an_oversized_catalogue_is_refused_before_it_is_buffered(monkeypatch):
    monkeypatch.setattr(llm_base, "AGENT_CHAT_MAX_JSON_BYTES", 64)
    provider, session = _ollama(json.dumps({"models": [{"name": "x" * 100}]}).encode())
    assert await provider.list_models(session) == ["fallback"]


async def test_a_catalogue_is_capped_and_unusable_ids_are_dropped(monkeypatch):
    monkeypatch.setattr(llm_base, "AGENT_CHAT_MAX_CATALOG_MODELS", 3)
    rows = [{"name": name} for name in ("a", "a", "x" * 201, "b", "c", "d")]
    provider, session = _ollama(json.dumps({"models": rows}).encode())
    assert await provider.list_models(session) == ["a", "b", "c"]


async def test_a_deeply_nested_reply_is_a_value_error():
    resp = _Resp(body=b"[" * 200000)
    with pytest.raises(ValueError):
        await llm_base._read_json(resp)


async def test_an_empty_reply_reads_as_no_body():
    assert await llm_base._read_json(_Resp()) is None


async def test_declared_capabilities_survive_a_malformed_body():
    provider = OpenAICompatProvider(ProviderConfig(
        kind="openrouter", model="m", base_url="https://openrouter.test/api/v1", api_key="k"))
    assert await provider.list_model_capabilities(_Session(_Resp(body=b"[1]")), ["m"]) == {}


async def test_one_hosts_adaptive_refusal_does_not_reshape_another_hosts_requests():
    llm_base._CLAUDE_NO_ADAPTIVE.clear()
    llm_base._CLAUDE_NO_ADAPTIVE.add(("https://other-host", "claude-haiku-x"))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-haiku-x", base_url="https://a", api_key="k"))
    assert (provider.cfg.base_url, provider.cfg.model) not in llm_base._CLAUDE_NO_ADAPTIVE
    llm_base._CLAUDE_NO_ADAPTIVE.clear()


def test_routed_and_console_sets_follow_the_vendors_current_tables():
    assert provider_constants.GEMINI_ROUTED_MODELS["gemini-4-argon"] == ("gemini-4-carbon", "2026-12-15")
    console = provider_constants.AGENT_CHAT_OPENCODE_CHAT_MODELS
    assert "kimi-k3.1-pro" in console
    assert not {"glm-5.2", "glm-5.1", "glm-5", "kimi-k2.5", "kimi-k2.7-code", "minimax-m2.5"} & console


def test_tencents_translation_and_3d_models_are_not_chat_models():
    from custom_components.phoenix_mcp.llm.provider_openai import _filter_generic_chat_models
    assert _filter_generic_chat_models(["hy4-flash", "hy3", "hy-mt3-pro", "hy-3d-3.6"]) == ["hy3", "hy4-flash"]


def test_openai_models_with_an_announced_shutdown_are_deprecated():
    from custom_components.phoenix_mcp.llm.provider_openai import _openai_announced_shutdowns
    rows = [{"id": "gpt-5", "shutdown_date": "2026-12-11"}, {"id": "gpt-6.1-terra", "shutdown_date": None},
            {"id": "o3", "shutdown_date": "2026-12-11"}, {"id": "gpt-4o"}]
    assert _openai_announced_shutdowns(rows, ["gpt-5", "gpt-6.1-terra", "gpt-4o"]) == {"gpt-5": {"deprecated": True}}


@pytest.mark.asyncio
async def test_claude_models_announced_for_retirement_are_deprecated():
    from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="m", base_url="https://a", api_key="k"))
    provider._model_rows = {
        "claude-opus-4-5": {"id": "claude-opus-4-5", "lifecycle": "deprecated", "deprecated_at": "2026-11-23",
                            "capabilities": {"image_input": {"supported": True}}},
        "claude-new": {"id": "claude-new", "lifecycle": "active", "capabilities": {"image_input": {"supported": True}}},
        "claude-bare": {"id": "claude-bare", "deprecated_at": "2026-12-01"},
    }
    caps = await provider.list_model_capabilities(None, ["claude-opus-4-5", "claude-new", "claude-bare"])
    assert caps["claude-opus-4-5"] == {"vision": True, "deprecated": True}
    assert caps["claude-new"] == {"vision": True}
    assert caps["claude-bare"] == {"deprecated": True}


@pytest.mark.asyncio
async def test_an_azure_request_over_the_deployments_minute_limit_is_not_retried():
    """Azure names the deployment's tokens per minute; a request needing more never passes by waiting."""
    def refusal(limit: str) -> _Resp:
        resp = _Resp(429, json_data={"error": {"code": "RateLimitReached", "message": "exceeded token rate limit"}})
        resp.headers = {"x-ratelimit-limit-tokens": limit, "retry-after": "50"}
        return resp
    cfg = ProviderConfig("azure", "mistral-large-4-latest", "https://r.services.ai.azure.com/openai/v1", "k")
    big = [{"role": "user", "content": "x" * 100_000}]   # about 21,700 estimated tokens
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _Session(refusal("8000")), system_prompt="s", messages=big, tools=[], options={}))
    assert (events[0]["code"], events[0]["retryable"]) == ("deployment_over_minute_limit", False)
    assert events[0]["message_params"]["limit"] == 8000 and events[0]["message_params"]["needed"] > 8000
    # A limit the request fits is an ordinary burst, waited out as before.
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _Session(refusal("200000")), system_prompt="s", messages=big, tools=[], options={}))
    assert (events[0]["code"], events[0]["retryable"]) == ("rate_limit", True)
    assert events[0]["rate_limit"]["retry_after_seconds"] == 50


@pytest.mark.asyncio
async def test_a_spent_mistral_request_window_names_a_wait_and_a_zero_limit_is_final():
    """Mistral sends its window counts but no Retry-After; a spent minute reopens within the minute."""
    def refusal(limit: str) -> _Resp:
        resp = _Resp(429, json_data={"message": "Rate limit exceeded", "code": "1300"})
        resp.headers = {"x-ratelimit-limit-req-minute": limit, "x-ratelimit-remaining-req-minute": "0"}
        return resp
    cfg = ProviderConfig("mistral", "ministral-3b-2512", "https://api.mistral.ai/v1", "k")
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _Session(refusal("2")), system_prompt="s", messages=[], tools=[], options={}))
    assert events[0]["retryable"] is True and events[0]["rate_limit"]["retry_after_seconds"] == 57
    events = await _collect(OpenAICompatProvider(cfg).stream_turn(
        _Session(refusal("0")), system_prompt="s", messages=[], tools=[], options={}))
    assert events[0]["retryable"] is False and "retry_after_seconds" not in events[0]["rate_limit"]
