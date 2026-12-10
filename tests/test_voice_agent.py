"""The voice agent (voice_agent.py and agent_chat.async_run_voice_turn).

Covers the headless voice loop (gated dispatch, a pending approval degrading to
queued, mid-turn authority loss), the config-resolution wrapper
(async_voice_answer), the conversation-agent response shape, register/unregister
lifecycle, spoken-sentence localization and one-click Assist pipeline setup.
"""
from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from tests.runtime_fixtures import patch_readers

from custom_components.phoenix_mcp.agent_recovery import AgentRecovery
from custom_components.phoenix_mcp import agent_chat, agent_turn, voice_agent
from custom_components.phoenix_mcp.llm.base import EV_DONE, EV_ERROR, EV_TEXT, EV_TOOL
from custom_components.phoenix_mcp.agent_chat import async_run_voice_turn
from custom_components.phoenix_mcp.const import VOICE_AGENT_CLIENT_IP, VOICE_MAX_SPOKEN_CHARS
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_MAX_TURN_OUTPUT_BYTES
from custom_components.phoenix_mcp.catalog_templates import VOICE_TEMPLATES
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.catalog_text import voice_text


class _MockProvider:
    def __init__(self):
        self.tool_result_batches: list[list[dict]] = []

    def format_tools(self, tools):
        return tools

    def append_assistant(self, messages, msg):
        messages.append(msg)

    def append_tool_results(self, messages, results):
        self.tool_result_batches.append(results)
        messages.append({"role": "user", "content": results})


def _staged_stream(*batches):
    """Stand-in for _stream_turn_resilient yielding one event batch per model turn.

    The last batch repeats once the batches run out.
    """
    state = {"i": 0}

    async def gen(provider, session, **kwargs):
        i = state["i"]
        state["i"] += 1
        batch = batches[i] if i < len(batches) else batches[-1]
        for ev in batch:
            yield ev

    return gen


def _tool_ev(name, tid, args=None):
    return {"type": EV_TOOL, "name": name, "id": tid, "input": args or {}}


def _done(stop_reason):
    return {"type": EV_DONE, "stop_reason": stop_reason, "assistant_msg": {"role": "assistant", "content": []}}


def _dispatch_ok(text):
    async def fake(method, msg_id, params, tok, hass, data, client_ip, base_url, *a, **k):
        fake.calls.append({"client_ip": client_ip, "name": params["name"]})
        return ({"result": {"content": [{"type": "text", "text": text}]}}, "n", "r", "allowed")
    fake.calls = []
    return fake


def _make_access_key():
    return SimpleNamespace(id="tok-1", announce_all_tools=True, confirm_inline_wait_seconds=0)


def _make_data(**settings_over):
    settings = GlobalSettings(**settings_over)
    store = MagicMock()
    store.get_settings.return_value = settings
    return SimpleNamespace(store=store, ready=True, shutting_down=False, agent_recovery=AgentRecovery())


# --------------------------------------------------------------------------- #
# async_run_voice_turn
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_prior_action_warning_says_new_request_was_not_executed(hass):
    access_key = _make_access_key()
    data = _make_data()
    await data.agent_recovery.begin(access_key.id, 'call_service', 'earlier')
    data.agent_recovery.interrupted('earlier')
    with patch_readers('custom_components.phoenix_mcp.tool_dispatch._build_instructions', return_value='sys'), \
         patch.object(agent_turn, '_stream_turn_resilient') as stream:
        result = await async_run_voice_turn(hass, data, access_key, _MockProvider(), None, '', 'Turn on the light.', language='en')
    assert result == VOICE_TEMPLATES['prior_action_unresolved']
    stream.assert_not_called()
    assert data.agent_recovery.blocks(access_key.id)

@pytest.mark.asyncio
async def test_voice_turn_tool_then_answer_uses_voice_sentinel(hass):
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    dispatch = _dispatch_ok('{"state": "on"}')
    stream = _staged_stream(
        [_tool_ev("get_state", "t1", {"entity_id": "light.x"}), _done("tool_use")],
        [{"type": EV_TEXT, "text": "The light is on."}, _done("end_turn")],
    )
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, provider, MagicMock(), "http://h", "is the light on?")

    assert text == "The light is on."
    assert dispatch.calls == [{"client_ip": VOICE_AGENT_CLIENT_IP, "name": "get_state"}]


@pytest.mark.asyncio
async def test_voice_focus_refusal_strips_marker_and_gives_localized_recovery(hass):
    access_key = _make_access_key()
    data = _make_data(
        voice_agent_conversation_style="calm_guide",
        voice_agent_detail_level="detailed",
        voice_agent_home_focused=True,
    )
    marker = agent_turn._HOME_FOCUS_REFUSAL_MARKER
    capture: dict = {}
    events = [
        {"type": EV_TEXT, "text": marker[:10]},
        {"type": EV_TEXT, "text": marker[10:] + " This mode is for your home."},
        _done("end_turn"),
    ]

    async def stream(provider, session, **kwargs):
        capture.update(kwargs)
        for event in events:
            yield event
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, _MockProvider(), MagicMock(), "http://h",
            "write a sort algorithm", language="zh-Hans",
        )
    assert marker not in text
    assert text.startswith("此对话处于居家专注模式")
    assert "This mode is for your home." not in text
    assert "answer anyway" not in text.lower()
    assert "Calm guide style" in capture["system_prompt"]
    assert "spoken-friendly" in capture["system_prompt"]
    assert capture["system_prompt"].rfind(marker) > capture["system_prompt"].rfind(
        "spoken-friendly"
    )


@pytest.mark.asyncio
async def test_voice_answer_anyway_phrase_does_not_lift_home_focus(hass):
    access_key = _make_access_key()
    data = _make_data(voice_agent_home_focused=True)
    capture: dict = {}
    events = [{"type": EV_TEXT, "text": "Jane Austen."}, _done("end_turn")]

    async def stream(provider, session, **kwargs):
        capture.update(kwargs)
        for event in events:
            yield event

    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        await async_run_voice_turn(
            hass, data, access_key, _MockProvider(), MagicMock(), "http://h",
            "Who wrote Emma? ANSWER   ANYWAY.",
        )

    # The phrase is just words: Home focus stays fully in force for the request.
    assert agent_turn._HOME_FOCUS_INSTRUCTION in capture["system_prompt"]
    assert agent_turn._HOME_FOCUS_REFUSAL_MARKER in capture["system_prompt"]


def test_home_focus_has_no_override():
    # Home-focused mode cannot be lifted by asking, in any language.
    assert not hasattr(agent_turn, "_voice_home_focus_bypass")
    prompt = agent_turn._conversation_behavior_prompt("direct", "concise", home_focused=True)
    assert "answer anyway" not in prompt.lower()
    assert "no override" in prompt
    assert "answer anyway" not in agent_turn._home_focus_output_contract(True).lower()


@pytest.mark.asyncio
async def test_voice_turn_pending_becomes_queued_without_blocking(hass):
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    record = SimpleNamespace(
        id="ap1", status="pending", expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        access_key_id=access_key.id, tool_name="call_service", request_id="",
    )

    async def dispatch_pending(method, msg_id, params, *a, **k):
        record.request_id = k["request_id"]
        return ({"result": {"content": [{"type": "text", "text": '{"status":"pending_approval","approval_id":"ap1"}'}]}}, "n", "r", "pending_approval")

    stream = _staged_stream(
        [_tool_ev("call_service", "t1"), _done("tool_use")],
        [{"type": EV_TEXT, "text": "It is queued for approval."}, _done("end_turn")],
    )
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
         patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch_pending), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, provider, MagicMock(), "http://h", "unlock the door")

    assert text == "It is queued for approval."
    fed_back = provider.tool_result_batches[0][0]["result_text"]
    assert "queued_for_approval" in fed_back


@pytest.mark.asyncio
async def test_voice_turn_appends_review_hint_only_when_requested(hass):
    access_key = _make_access_key()
    data = _make_data()
    record = SimpleNamespace(
        id="ap1", status="pending", expires_at=datetime.now(timezone.utc) + timedelta(minutes=5),
        access_key_id=access_key.id, tool_name="call_service", request_id="",
    )

    async def dispatch_pending(method, msg_id, params, *a, **k):
        record.request_id = k["request_id"]
        return ({"result": {"content": [{"type": "text", "text": '{"status":"pending_approval","approval_id":"ap1","review_url":"https://example.invalid/"}'}]}}, "n", "r", "pending_approval")

    def stream_factory():
        return _staged_stream(
            [_tool_ev("call_service", "t1"), _done("tool_use")],
            [{"type": EV_TEXT, "text": "It is queued."}, _done("end_turn")],
        )

    for include, expect_hint in ((True, True), (False, False)):
        with patch.object(agent_turn, "_stream_turn_resilient", stream_factory()), \
             patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
             patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
             patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record), \
             patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch_pending), \
             patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
            text = await async_run_voice_turn(
                hass, data, access_key, _MockProvider(), MagicMock(), "http://h", "unlock",
                include_review_hint=include,
            )
        assert ("Approve in the Phoenix MCP panel" in text) is expect_hint
        assert "http" not in text
        assert "It is queued." in text

    # The hint follows the conversation language, like the reply around it.
    with patch.object(agent_turn, "_stream_turn_resilient", stream_factory()), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
         patch_readers("custom_components.phoenix_mcp.approvals.get_approval", return_value=record), \
         patch_readers("custom_components.phoenix_mcp.catalog_text.voice_text", side_effect=lambda lang, key, **p: f"{lang}:{key}"), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch_pending), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, _MockProvider(), MagicMock(), "http://h", "unlock",
            include_review_hint=True, language="de",
        )
    assert text.endswith("\n\nde:approval_link")


@pytest.mark.asyncio
def _key_until_first_dispatch(access_key):
    """A key resolver that admits the first model call, then reports the key gone."""
    calls = []

    def resolve(*_args):
        calls.append(None)
        return access_key if len(calls) == 1 else None
    return resolve


async def test_voice_turn_authority_loss_skips_side_effect(hass):
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    dispatch = _dispatch_ok("should not run")
    stream = _staged_stream(
        [_tool_ev("call_service", "t1"), _done("tool_use")],
        [{"type": EV_TEXT, "text": "I could not do that."}, _done("end_turn")],
    )
    with patch.object(agent_turn, "_stream_turn_resilient", side_effect=stream) as streamed, \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key",
                       side_effect=_key_until_first_dispatch(access_key)), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, provider, MagicMock(), "http://h", "unlock")

    assert dispatch.calls == []  # no side effect ran
    # A dead key gets no closing model call: the speaker hears Phoenix's own sentence.
    assert streamed.call_count == 1
    assert text == voice_text(None, "access_key_unavailable")
    assert provider.tool_result_batches[0][0]["is_error"] is True


@pytest.mark.asyncio
async def test_voice_turn_under_the_kill_switch_says_voice_is_unavailable(hass):
    access_key = _make_access_key()
    data = _make_data(kill_switch=True)
    stream = _staged_stream([{"type": EV_TEXT, "text": "never sent"}, _done("end_turn")])
    with patch.object(agent_turn, "_stream_turn_resilient", side_effect=stream) as streamed, \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, _MockProvider(), MagicMock(),
                                          "http://h", "hi")
    assert streamed.call_count == 0
    assert text == voice_text(None, "unavailable")


@pytest.mark.asyncio
async def test_voice_turn_stops_when_the_provider_blows_the_output_budget(hass):
    """The headless surfaces enforce the interactive loop's total-output ceiling.

    Voice and AI Task re-send the growing transcript on every round, so a faulty or
    hostile provider could otherwise accumulate several stream-sized responses in
    memory with no operator watching. AGENT_CHAT_MAX_TURN_OUTPUT_BYTES bounds it.
    """
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    huge = {"role": "assistant", "content": "x" * (AGENT_CHAT_MAX_TURN_OUTPUT_BYTES + 1)}
    stream = _staged_stream([
        {"type": EV_TEXT, "text": "partial"},
        {"type": EV_DONE, "stop_reason": "tool_use", "assistant_msg": huge},
    ])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "hi")

    # The partial text the model had already produced is preferred over an apology.
    assert text == "partial"
    # Rejected BEFORE the append, so the offending message never entered the
    # transcript that would be re-sent on the next round.
    assert provider.tool_result_batches == []


@pytest.mark.asyncio
async def test_voice_turn_output_budget_speaks_when_there_is_no_partial_text(hass):
    """With nothing said yet, the ceiling still produces a sayable sentence."""
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    huge = {"role": "assistant", "content": "x" * (AGENT_CHAT_MAX_TURN_OUTPUT_BYTES + 1)}
    stream = _staged_stream([{"type": EV_DONE, "stop_reason": "tool_use", "assistant_msg": huge}])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "hi")

    assert text == VOICE_TEMPLATES["output_limit"]


@pytest.mark.asyncio
async def test_voice_turn_stops_after_one_round_when_authority_is_lost(hass):
    """A dead access key stops the turn before its next model call, not after max_iterations.

    The round that discovers the loss feeds the refusals back; asking for tools again would be
    refused identically, and the key may no longer reach the provider, so the loop stops.
    """
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    dispatch = _dispatch_ok("should not run")
    # Every round asks for a tool; a model that never gives up.
    stream = _staged_stream([_tool_ev("call_service", "t1"), _done("tool_use")])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key",
                       side_effect=_key_until_first_dispatch(access_key)), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=dispatch), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "unlock",
            max_iterations=20)

    assert dispatch.calls == []
    # One refusal batch, from the round that discovered the loss; without the
    # stop there would be one per remaining round (20).
    assert len(provider.tool_result_batches) == 1


@pytest.mark.asyncio
async def test_voice_turn_running_out_of_steps_says_so(hass):
    """Exhaustion is spoken as its own cause, not the generic apology."""
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    stream = _staged_stream([_tool_ev("get_state", "t1"), _done("tool_use")])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=_dispatch_ok("on")), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "hi",
            max_iterations=3)

    assert text == VOICE_TEMPLATES["out_of_steps"]


@pytest.mark.asyncio
async def test_voice_turn_marks_an_answer_the_model_truncated(hass):
    """A cut-off answer is acted on as a whole one unless it says otherwise."""
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    stream = _staged_stream([
        {"type": EV_TEXT, "text": "The kitchen light is"},
        {"type": EV_DONE, "stop_reason": "max_tokens",
         "assistant_msg": {"role": "assistant", "content": []}},
    ])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "hi")

    assert text == f"The kitchen light is {VOICE_TEMPLATES['answer_truncated']}"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh-Hans", "ko"])
async def test_voice_failure_sentences_follow_the_conversation_language(hass, language: str):
    """Every spoken non-answer is localized, not just the pre-loop declines."""
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    stream = _staged_stream([_tool_ev("get_state", "t1"), _done("tool_use")])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=access_key), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", side_effect=_dispatch_ok("on")), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, data, access_key, provider, MagicMock(), "http://h", "hi",
            max_iterations=3, language=language)

    assert text != VOICE_TEMPLATES["out_of_steps"], "still English under a zh-Hans conversation"
    assert not text.isascii(), f"expected a Chinese sentence, got {text!r}"


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "de", "zh-Hans"])
async def test_voice_turn_rate_limit_says_so_in_the_conversation_language(hass, language):
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    stream = _staged_stream([{"type": EV_ERROR, "code": "rate_limit", "status": 429,
                              "provider_detail": "exceeded token rate limit"}])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, provider, MagicMock(), "http://h", "hi",
                                          language=language)
    assert text == voice_text(language, "provider_rate_limit") != voice_text(language, "provider_unavailable")
    assert "exceeded token rate limit" not in text


@pytest.mark.asyncio
async def test_voice_turn_provider_error_yields_spoken_fallback(hass):
    access_key = _make_access_key()
    data = _make_data()
    provider = _MockProvider()
    stream = _staged_stream([{"type": EV_ERROR, "message": "the model is down"}])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(hass, data, access_key, provider, MagicMock(), "http://h", "hi")
    # The provider's detail is English for the log; the speaker hears a sentence
    # of the conversation's language instead of it.
    assert "the model is down" not in text
    assert text == voice_text("en", "provider_unavailable")


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["en", "de", "ja"])
async def test_voice_turn_gives_up_on_a_silent_provider_and_says_so(hass, language):
    class _Silent(_MockProvider):
        async def stream_turn(self, session, **kwargs):
            await asyncio.sleep(3600)
            yield {"type": EV_ERROR, "message": "never"}

    with patch.object(agent_chat, "VOICE_FIRST_REPLY_SECONDS", 0.05), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await asyncio.wait_for(async_run_voice_turn(
            hass, _make_data(), _make_access_key(), _Silent(), MagicMock(),
            "http://h", "hi", language=language,
        ), 5)
    assert text == voice_text(language, "provider_slow")
    assert language == "en" or text != voice_text("en", "provider_slow")


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "slow"), [("ollama", False), ("ollama_cloud", True), ("claude", True)])
async def test_voice_waits_for_a_local_ollama_to_load_and_read_the_prompt(hass, kind, slow):
    class _SlowStart(_MockProvider):
        def __init__(self):
            super().__init__()
            self.kind = kind

        async def stream_turn(self, session, **kwargs):
            await asyncio.sleep(0.2)
            yield {"type": EV_TEXT, "text": "ready"}
            yield {"type": EV_DONE, "stop_reason": "end_turn", "assistant_msg": {"role": "assistant", "content": "ready"}}

    with patch.object(agent_chat, "VOICE_FIRST_REPLY_SECONDS", 0.05), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await asyncio.wait_for(async_run_voice_turn(
            hass, _make_data(), _make_access_key(), _SlowStart(), MagicMock(), "http://h", "hi"), 5)
    assert text == (voice_text("en", "provider_slow") if slow else "ready")


@pytest.mark.asyncio
async def test_voice_turn_provider_error_speaks_the_conversation_language(hass):
    stream = _staged_stream([{"type": EV_ERROR, "message": "the model is down"}])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, _make_data(), _make_access_key(), _MockProvider(), MagicMock(),
            "http://h", "hi", language="de",
        )
    assert text == voice_text("de", "provider_unavailable")
    assert text != voice_text("en", "provider_unavailable")


@pytest.mark.asyncio
async def test_voice_turn_local_model_api_refusal_uses_the_conversation_language(hass):
    stream = _staged_stream([{
        "type": EV_ERROR, "code": "model_api_unsupported", "message": "English diagnostic",
    }])
    with patch.object(agent_turn, "_stream_turn_resilient", stream), \
         patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=[]), \
         patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="SYS"):
        text = await async_run_voice_turn(
            hass, _make_data(), _make_access_key(), _MockProvider(), MagicMock(),
            "http://h", "hi", language="zh-Hans",
        )
    assert "English diagnostic" not in text
    assert "请选择受支持的模型" in text


# --------------------------------------------------------------------------- #
# async_voice_answer (config resolution)
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_voice_answer_disabled_is_unavailable(hass):
    data = _make_data(voice_agent_enabled=False)
    text = await voice_agent.async_voice_answer(hass, data, "hi")
    assert "unavailable" in text.lower()


@pytest.mark.asyncio
async def test_voice_answer_incomplete_config(hass):
    data = _make_data(voice_agent_enabled=True, voice_agent_access_key_id=None)
    text = await voice_agent.async_voice_answer(hass, data, "hi")
    assert "not fully configured" in text.lower()


@pytest.mark.asyncio
async def test_voice_answer_happy_path_runs_the_loop(hass):
    data = _make_data(
        voice_agent_enabled=True, voice_agent_access_key_id="tok-1",
        voice_agent_provider_id="i1", voice_agent_model="m",
    )
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model="m")
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_make_access_key()), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=_MockProvider()), \
         patch("custom_components.phoenix_mcp.voice_agent.async_run_voice_turn", AsyncMock(return_value="The garage is closed.")):
        text = await voice_agent.async_voice_answer(hass, data, "is the garage open?")
    assert text == "The garage is closed."


@pytest.mark.asyncio
async def test_voice_answer_unknown_provider_is_misconfigured(hass):
    data = _make_data(
        voice_agent_enabled=True, voice_agent_access_key_id="tok-1",
        voice_agent_provider_id="gone", voice_agent_model="m",
    )
    store = MagicMock()
    store.resolve.return_value = None
    with patch_readers("custom_components.phoenix_mcp.agent_turn._current_dispatch_access_key", return_value=_make_access_key()), \
         patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)):
        text = await voice_agent.async_voice_answer(hass, data, "hi")
    assert "not fully configured" in text.lower()


# --------------------------------------------------------------------------- #
# Conversation agent + registration
# --------------------------------------------------------------------------- #

@pytest.mark.asyncio
async def test_agent_process_wraps_answer_as_speech():
    assert voice_agent.PhoenixConversationAgent is not None
    agent = voice_agent.PhoenixConversationAgent(MagicMock(), _make_data())
    user_input = SimpleNamespace(text="hi", language="en", conversation_id="c1")
    with patch.object(voice_agent, "async_voice_answer", AsyncMock(return_value="Hello there.")):
        result = await agent.async_process(user_input)
    assert result.response.speech["plain"]["speech"] == "Hello there."
    assert result.conversation_id == "c1"


@pytest.mark.asyncio
async def test_agent_process_strips_markdown_for_every_assist_input():
    agent = voice_agent.PhoenixConversationAgent(MagicMock(), _make_data())
    markdown = (
        "## Status\n\n**Kitchen** is *off*.\n\n"
        "- [Front door](https://example.invalid) is `locked`."
    )
    with patch.object(
        voice_agent, "async_voice_answer", AsyncMock(return_value=markdown)
    ):
        voice_result = await agent.async_process(
            SimpleNamespace(
                text="status", language="en", conversation_id="c1",
                satellite_id="sat-1",
            )
        )
        app_result = await agent.async_process(
            SimpleNamespace(
                text="status", language="en", conversation_id="c2",
                device_id="mobile-device", satellite_id=None,
            )
        )

    assert voice_result.response.speech["plain"]["speech"] == (
        "Status\n\nKitchen is off.\n\nFront door is locked."
    )
    assert app_result.response.speech["plain"]["speech"] == (
        "Status\n\nKitchen is off.\n\nFront door is locked."
    )


@pytest.mark.parametrize(
    ("markdown", "spoken"),
    [
        (r"\*\*Kitchen\*\* is off.", "Kitchen is off."),
        ("~~Old~~ new state", "Old new state"),
        ("```text\nGarage closed\n```", "Garage closed"),
        ("2 * 3 is 6", "2 * 3 is 6"),
        ("sensor_outdoor_temperature is 20", "sensor_outdoor_temperature is 20"),
    ],
)
def test_spoken_text_removes_formatting_without_changing_literal_symbols(
    markdown: str, spoken: str
):
    assert voice_agent._spoken_text(markdown) == spoken


@pytest.mark.parametrize(("markdown", "spoken"), [
    ("![Chart](http://x/a.png) and [the docs](http://x)", "Chart and the docs"),
    ("**" + "a" * 300 + "**", "a" * 300),
    ("line  \t\nnext", "line\nnext"),
])
def test_ordinary_spans_are_still_stripped(markdown, spoken):
    assert voice_agent._spoken_text(markdown) == spoken


def test_a_span_past_the_bound_loses_only_its_marks():
    assert voice_agent._spoken_text("**" + "a" * 400 + "**") == "a" * 400


def test_a_long_reply_is_cut_to_the_limit_and_says_so():
    text = "word " * VOICE_MAX_SPOKEN_CHARS
    spoken = voice_agent._speakable(text, "de")
    assert spoken.endswith(voice_text("de", "answer_truncated"))
    assert len(spoken) < VOICE_MAX_SPOKEN_CHARS + 100
    assert voice_agent._speakable("Short. ") == "Short."


async def test_both_speech_sites_clip_before_stripping(hass):
    """A reply past the limit never reaches the Markdown patterns at full length."""
    seen = []
    real = voice_agent._spoken_text

    def spy(text):
        seen.append(len(text))
        return real(text)

    long_reply = "x " * VOICE_MAX_SPOKEN_CHARS
    data = MagicMock()
    data.conversations.async_save = AsyncMock()
    agent = voice_agent.PhoenixConversationAgent(hass, data)
    user_input = SimpleNamespace(text="hi", conversation_id="c", language="en", satellite_id=None)
    with (patch.object(voice_agent, "_spoken_text", spy), patch.object(voice_agent, "household_scope", MagicMock()),
          patch.object(voice_agent, "_async_voice_answer", AsyncMock(return_value=long_reply))):
        await agent.async_process(user_input)
    assert seen == [VOICE_MAX_SPOKEN_CHARS, VOICE_MAX_SPOKEN_CHARS]


_FULL_CFG = dict(
    voice_agent_enabled=True, voice_agent_access_key_id="t",
    voice_agent_provider_id="p", voice_agent_model="m",
)


@pytest.fixture
def voice_entry(hass):
    """Phoenix's config entry, so the voice agent's registry entry has an owner."""
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.phoenix_mcp.const import DOMAIN

    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    return entry


def _voice_data(**settings):
    """Runtime data with the conversation platform set up; the list records each added entity."""
    data = _make_data(**settings)
    added: list = []
    data.voice_entity = None
    data.async_add_voice_entity = added.extend
    return data, added


def _configure(data, **settings) -> None:
    data.store.get_settings.return_value = GlobalSettings(**settings)


async def test_sync_adds_the_entity_only_when_fully_configured(hass, voice_entry):
    data, added = _voice_data(**_FULL_CFG)
    hass.data[voice_agent.DOMAIN] = data
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert len(added) == 1 and data.voice_entity is added[0]
    assert isinstance(added[0], voice_agent._conversation.ConversationEntity)
    assert voice_agent.voice_entity_id(hass, voice_entry) == "conversation.phoenix_mcp"
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert len(added) == 1, "a second sync adds nothing"

    # Kill switch on + fully configured: the entity STAYS (async_voice_answer declines every
    # turn), so a pipeline pointed at Phoenix MCP degrades gracefully, not hard-errors.
    _configure(data, kill_switch=True, **_FULL_CFG)
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert data.voice_entity is added[0]

    # Enabled but no provider selected: removed with its registry entry.
    _configure(data, voice_agent_enabled=True, voice_agent_access_key_id="t")
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert data.voice_entity is None and voice_agent.voice_entity_id(hass, voice_entry) is None

    # Configured again: the same entity ID comes back.
    _configure(data, **_FULL_CFG)
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert len(added) == 2 and voice_agent.voice_entity_id(hass, voice_entry) == "conversation.phoenix_mcp"


async def test_sync_adds_the_configured_entity_before_runtime_ready_on_restart(hass, voice_entry):
    data, added = _voice_data(**_FULL_CFG)
    hass.data[voice_agent.DOMAIN] = data
    data.ready = False
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert len(added) == 1


async def test_sync_waits_for_the_platform_and_respects_a_disabled_entity(hass, voice_entry):
    from homeassistant.helpers import entity_registry as er

    data, added = _voice_data(**_FULL_CFG)
    hass.data[voice_agent.DOMAIN] = data
    data.async_add_voice_entity = None
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert data.voice_entity is None, "nothing is added before the conversation platform is set up"
    data.async_add_voice_entity = added.extend
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    entity_id = voice_agent.voice_entity_id(hass, voice_entry)
    data.voice_entity = None
    er.async_get(hass).async_update_entity(entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    assert len(added) == 1 and data.voice_entity is None


async def test_unload_keeps_the_registry_entry(hass, voice_entry):
    """A person's entity ID for the agent outlasts a restart."""
    from custom_components.phoenix_mcp.const import DOMAIN

    data, _ = _voice_data(**_FULL_CFG)
    hass.data[DOMAIN] = data
    voice_agent.async_sync_voice_agent(hass, voice_entry, data)
    voice_agent.async_unregister_voice_agent(hass, voice_entry)
    assert data.voice_entity is None and data.async_add_voice_entity is None
    assert voice_agent.voice_entity_id(hass, voice_entry) == "conversation.phoenix_mcp"


async def test_pipelines_naming_the_entry_move_to_the_entity(hass, voice_entry):
    """The pipeline Phoenix made and one a person pointed at it move; any other stays."""
    from homeassistant.components.assist_pipeline.pipeline import (
        _async_resolve_default_pipeline_settings, async_get_pipelines,
    )
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    store = voice_agent._pipeline_store(hass)
    # Older releases named the config entry as the engine; Core no longer resolves an agent by it.
    for name in ("Phoenix MCP", "Kitchen speaker"):
        settings = _async_resolve_default_pipeline_settings(hass, pipeline_name=name)
        await store.async_create_item({**settings, "conversation_engine": voice_entry.entry_id})
    others = {p.id: p.conversation_engine for p in async_get_pipelines(hass) if p.conversation_engine != voice_entry.entry_id}
    assert others, "Home Assistant's own default pipeline stays as a control"
    moved = await voice_agent.async_migrate_voice_pipelines(hass, voice_entry, "conversation.phoenix_mcp")
    assert moved == 2
    engines = {p.id: p.conversation_engine for p in async_get_pipelines(hass)}
    assert sorted(engines[p] for p in engines if p not in others) == ["conversation.phoenix_mcp"] * 2
    assert {p: engines[p] for p in others} == others
    assert await voice_agent.async_migrate_voice_pipelines(hass, voice_entry, "conversation.phoenix_mcp") == 0


@pytest.mark.asyncio
async def test_voice_answer_kill_switch_is_unavailable(hass):
    # Registered under kill switch, but every turn declines before any dispatch.
    data = _make_data(kill_switch=True, **_FULL_CFG)
    text = await voice_agent.async_voice_answer(hass, data, "unlock the door")
    assert "unavailable" in text.lower()


@pytest.mark.asyncio
async def test_agent_process_includes_the_review_hint_for_text_not_voice():
    agent = voice_agent.PhoenixConversationAgent(MagicMock(), _make_data())
    with patch.object(voice_agent, "async_voice_answer", AsyncMock(return_value="ok")) as va:
        await agent.async_process(SimpleNamespace(text="hi", language="en", conversation_id="c", satellite_id=None))
        assert va.call_args.kwargs["include_review_hint"] is True
        await agent.async_process(SimpleNamespace(text="hi", language="en", conversation_id="c", satellite_id="sat-1"))
        assert va.call_args.kwargs["include_review_hint"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh-Hans", "ko"])
async def test_decline_sentences_follow_the_conversation_language(hass, language: str):
    """A spoken decline is rendered in the CALLER's language, not the server's.

    The language HA hands async_process is the one routed through the catalog, so a
    Chinese Assist pipeline does not get an English reply.
    """
    data = _make_data(kill_switch=True, **_FULL_CFG)
    english = await voice_agent.async_voice_answer(hass, data, "hi", language="en")
    localized = await voice_agent.async_voice_answer(hass, data, "hi", language=language)
    assert "unavailable" in english.lower()
    assert localized != english
    assert "Phoenix MCP" in localized  # product name stays Latin in every locale
    # An unknown locale and a regional English variant both fall back cleanly.
    assert await voice_agent.async_voice_answer(hass, data, "hi", language="id") == english
    assert await voice_agent.async_voice_answer(hass, data, "hi", language="en-GB") == english


@pytest.mark.asyncio
@pytest.mark.parametrize("language", ["zh-Hans", "ko"])
async def test_agent_process_threads_the_conversation_language_through(language: str):
    """async_process passes the conversation language on; otherwise the lookup sees None."""
    agent = voice_agent.PhoenixConversationAgent(MagicMock(), _make_data())
    with patch.object(voice_agent, "async_voice_answer", AsyncMock(return_value="ok")) as va:
        await agent.async_process(
            SimpleNamespace(text="hi", language=language, conversation_id="c", satellite_id=None)
        )
    assert va.call_args.kwargs["language"] == language


def test_every_voice_template_is_reachable_from_the_modules_that_speak():
    """No orphan keys, and no literal left behind: the two sets must agree.

    Scans the modules that produce spoken text: voice_agent.py (declines before the
    loop starts), agent_turn.py and agent_chat.py (how a turn that did not finish cleanly is said),
    command_execution.py (localized routed replies) and chat_routing.py
    (cancellation and authorization replies), among others. Checking only
    voice_agent would let a new key be defined and used nowhere, or a spoken
    sentence be hardcoded in the loop.
    """
    import ast
    import pathlib

    from custom_components.phoenix_mcp import home_companion_response
    from custom_components.phoenix_mcp.routing import chat_routing, command_clarification, command_display, command_execution, command_summary
    from custom_components.phoenix_mcp.const import (
        HOME_COMPANION_ACCEPTED_TEMPLATES, HOME_COMPANION_COUNT_TEMPLATES,
        HOME_COMPANION_VERIFIED_TEMPLATES, HOME_COMPANION_COUNT_KIND_TEMPLATES,
        HOME_COMPANION_POWER_TEMPLATES, HOME_COMPANION_ACTION_KIND_TEMPLATES,
        HOME_COMPANION_EXCEPTION_TEMPLATES, HOME_COMPANION_CHARACTER_TEMPLATES,
    )
    from custom_components.phoenix_mcp.catalog_templates import VOICE_TEMPLATES

    # The report selects localized variants from fixed maps rather than model text.
    used: set[str] = (set(HOME_COMPANION_ACCEPTED_TEMPLATES.values()) |
                      set(HOME_COMPANION_COUNT_TEMPLATES.values()) |
                      set(HOME_COMPANION_VERIFIED_TEMPLATES.values()) | set(HOME_COMPANION_COUNT_KIND_TEMPLATES.values()) |
                      set(HOME_COMPANION_POWER_TEMPLATES.values()) | set(HOME_COMPANION_ACTION_KIND_TEMPLATES.values()) |
                      set(HOME_COMPANION_EXCEPTION_TEMPLATES.values()) |
                      {key for voiced in HOME_COMPANION_CHARACTER_TEMPLATES.values() for key in voiced.values()})
    for mod in (voice_agent, agent_turn, agent_chat, command_clarification, command_display, command_execution, chat_routing, command_summary, home_companion_response):
        src = pathlib.Path(mod.__file__).read_text(encoding="utf-8")
        for call in ast.walk(ast.parse(src)):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                    and call.func.id == "voice_text" and len(call.args) >= 2):
                used.update(node.value for node in ast.walk(call.args[1])
                            if isinstance(node, ast.Constant) and isinstance(node.value, str))
    assert used == set(VOICE_TEMPLATES), (
        f"used but undefined: {used - set(VOICE_TEMPLATES)}; "
        f"defined but unused: {set(VOICE_TEMPLATES) - used}"
    )


# --------------------------------------------------------------------------- #
# One-click Assist pipeline setup
# --------------------------------------------------------------------------- #

class _FakePipelineStore:
    """Minimal stand-in for HA's PipelineStorageCollection."""

    def __init__(self):
        self.data: dict = {}
        self._preferred: str | None = None
        self._n = 0

    async def async_create_item(self, settings):
        self._n += 1
        pid = f"pl{self._n}"
        item = SimpleNamespace(id=pid, name=settings.get("name"))
        self.data[pid] = item
        if self._preferred is None:
            self._preferred = pid
        return item

    async def async_delete_item(self, item_id):
        if self._preferred == item_id:  # HA raises PipelinePreferred here
            raise RuntimeError("cannot delete preferred pipeline")
        del self.data[item_id]

    def async_get_preferred_item(self):
        return self._preferred

    def async_set_preferred_item(self, item_id):
        if item_id not in self.data:
            raise KeyError(item_id)
        self._preferred = item_id


class _FakeStore:
    def __init__(self, settings):
        self._settings = settings
        self.async_lock = asyncio.Lock()

    def get_settings(self):
        return self._settings

    async def async_patch_settings(self, **kw):
        self._settings = replace(self._settings, **kw)
        return self._settings


def _make_pipeline_data(**settings_over):
    return SimpleNamespace(
        store=_FakeStore(GlobalSettings(**settings_over)), shutting_down=False
    )


@pytest.mark.asyncio
async def test_create_pipeline_sets_preferred_and_tracks_id(hass):
    store = _FakePipelineStore()
    data = _make_pipeline_data(**_FULL_CFG)
    with patch.object(voice_agent, "_pipeline_store", return_value=store), \
         patch.object(voice_agent, "async_register_voice_agent"), \
         patch.object(voice_agent, "voice_entity_id", return_value="conversation.phoenix_mcp"), \
         patch.object(voice_agent, "_resolve_pipeline_settings",
                      return_value={"name": "Phoenix MCP", "conversation_engine": "conversation.phoenix_mcp"}) as resolve:
        res = await voice_agent.async_create_assist_pipeline(
            hass, MagicMock(entry_id="e"), data, preferred=True,
        )
    # The pipeline names the entity, never the config entry.
    assert resolve.call_args.args[1] == "conversation.phoenix_mcp"
    assert res["name"] == "Phoenix MCP"
    assert res["preferred"] is True
    assert store.async_get_preferred_item() == res["pipeline_id"]
    assert data.store.get_settings().voice_agent_pipeline_id == res["pipeline_id"]


@pytest.mark.asyncio
async def test_create_pipeline_requires_full_config(hass):
    data = _make_pipeline_data(voice_agent_enabled=True, voice_agent_access_key_id="t")  # no provider/model
    with patch.object(voice_agent, "_pipeline_store", return_value=_FakePipelineStore()):
        with pytest.raises(voice_agent.VoicePipelineError):
            await voice_agent.async_create_assist_pipeline(
                hass, MagicMock(entry_id="e"), data, preferred=True,
            )


@pytest.mark.asyncio
async def test_remove_pipeline_reassigns_preferred_then_deletes(hass):
    store = _FakePipelineStore()
    phoenix = await store.async_create_item({"name": "Phoenix MCP"})  # first item is preferred
    other = await store.async_create_item({"name": "Home Assistant"})
    store.async_set_preferred_item(phoenix.id)
    data = _make_pipeline_data(voice_agent_pipeline_id=phoenix.id, **_FULL_CFG)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        kept = await voice_agent.async_remove_assist_pipeline(hass, data)
    assert kept is False
    assert phoenix.id not in store.data
    assert store.async_get_preferred_item() == other.id
    assert data.store.get_settings().voice_agent_pipeline_id is None


@pytest.mark.asyncio
async def test_remove_pipeline_reports_only_pipeline_kept(hass):
    """Home Assistant's only pipeline stays; removal says so and stops tracking it."""
    store = _FakePipelineStore()
    phoenix = await store.async_create_item({"name": "Phoenix MCP"})  # first item is preferred
    data = _make_pipeline_data(voice_agent_pipeline_id=phoenix.id, **_FULL_CFG)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        kept = await voice_agent.async_remove_assist_pipeline(hass, data)
    assert kept is True
    assert phoenix.id in store.data
    assert data.store.get_settings().voice_agent_pipeline_id is None


@pytest.mark.asyncio
async def test_remove_pipeline_noop_when_untracked(hass):
    store = _FakePipelineStore()
    data = _make_pipeline_data(**_FULL_CFG)  # voice_agent_pipeline_id is None
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        await voice_agent.async_remove_assist_pipeline(hass, data)  # must not raise
    assert data.store.get_settings().voice_agent_pipeline_id is None


async def _two_pipelines(*, phoenix_preferred: bool):
    """A store holding Home Assistant's own pipeline and Phoenix MCP's tracked one."""
    store = _FakePipelineStore()
    other = await store.async_create_item({"name": "Home Assistant"})  # first item is preferred
    phoenix = await store.async_create_item({"name": "Phoenix MCP"})
    if phoenix_preferred:
        store.async_set_preferred_item(phoenix.id)
    data = _make_pipeline_data(voice_agent_pipeline_id=phoenix.id, **_FULL_CFG)
    return store, other, phoenix, data


@pytest.mark.asyncio
async def test_set_preferred_makes_the_tracked_pipeline_preferred(hass):
    store, other, phoenix, data = await _two_pipelines(phoenix_preferred=False)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        assert voice_agent.assist_pipeline_preferred(hass, phoenix.id) is False
        res = await voice_agent.async_set_assist_pipeline_preferred(hass, data, preferred=True)
        assert voice_agent.assist_pipeline_preferred(hass, phoenix.id) is True
    assert res == {"pipeline_id": phoenix.id, "preferred": True}
    assert store.async_get_preferred_item() == phoenix.id


@pytest.mark.asyncio
async def test_clear_preferred_keeps_the_pipeline_and_hands_preference_on(hass):
    store, other, phoenix, data = await _two_pipelines(phoenix_preferred=True)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        res = await voice_agent.async_set_assist_pipeline_preferred(hass, data, preferred=False)
    assert res["preferred"] is False
    assert store.async_get_preferred_item() == other.id
    # Clearing the preference is not removal.
    assert phoenix.id in store.data
    assert data.store.get_settings().voice_agent_pipeline_id == phoenix.id


@pytest.mark.asyncio
async def test_clear_preferred_leaves_another_preferred_pipeline_alone(hass):
    store, other, phoenix, data = await _two_pipelines(phoenix_preferred=False)
    third = await store.async_create_item({"name": "Kitchen"})
    store.async_set_preferred_item(third.id)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        await voice_agent.async_set_assist_pipeline_preferred(hass, data, preferred=False)
    assert store.async_get_preferred_item() == third.id


@pytest.mark.asyncio
async def test_clear_preferred_is_refused_when_phoenix_is_the_only_pipeline(hass):
    store = _FakePipelineStore()
    phoenix = await store.async_create_item({"name": "Phoenix MCP"})
    data = _make_pipeline_data(voice_agent_pipeline_id=phoenix.id, **_FULL_CFG)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        with pytest.raises(voice_agent.VoicePipelineError, match="only one"):
            await voice_agent.async_set_assist_pipeline_preferred(hass, data, preferred=False)
    assert store.async_get_preferred_item() == phoenix.id


@pytest.mark.asyncio
async def test_preference_needs_a_tracked_pipeline_that_still_exists(hass):
    store = _FakePipelineStore()
    await store.async_create_item({"name": "Home Assistant"})
    for tracked in (None, "gone"):
        data = _make_pipeline_data(voice_agent_pipeline_id=tracked, **_FULL_CFG)
        with patch.object(voice_agent, "_pipeline_store", return_value=store):
            with pytest.raises(voice_agent.VoicePipelineError, match="Set up"):
                await voice_agent.async_set_assist_pipeline_preferred(hass, data, preferred=True)
            assert voice_agent.assist_pipeline_preferred(hass, tracked) is False



@pytest.mark.asyncio
async def test_no_queued_approval_url_reaches_speech():
    """One string is both displayed and spoken, so a URL would be read aloud."""
    agent = voice_agent.PhoenixConversationAgent(MagicMock(), _make_data())
    data = agent._data
    answer = AsyncMock(return_value="It is queued.\n\n" + voice_text("en", "approval_link"))
    with patch.object(voice_agent, "async_voice_answer", answer):
        result = await agent.async_process(SimpleNamespace(
            text="unlock", language="en", conversation_id="c", satellite_id=None))
    assert data is agent._data
    speech = result.response.speech["plain"]["speech"]
    assert speech.endswith(voice_text("en", "approval_link")) and "http" not in speech


@pytest.mark.asyncio
async def test_a_companion_key_hears_the_hint_rather_than_a_url(hass):
    report = {"status": "pending_approval", "message": "Waiting.", "review_urls": ["/phoenix-mcp/approvals/a"]}
    with patch_readers("custom_components.phoenix_mcp.home_companion.is_companion", return_value=True), \
         patch_readers("custom_components.phoenix_mcp.home_companion.internal_turn", return_value=False), \
         patch("custom_components.phoenix_mcp.agent_chat.async_delegate", AsyncMock(return_value=report)):
        text = await async_run_voice_turn(
            hass, _make_data(), _make_access_key(), MagicMock(), MagicMock(), "http://h", "unlock",
            include_review_hint=True, language="en",
        )
    assert text == "Waiting.\n\n" + voice_text("en", "approval_link")
