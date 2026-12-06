"""MiniMax error numbers: a plan limit or an empty balance is not a rate limit, and nothing retries it."""

from __future__ import annotations

import json

import pytest

from custom_components.phoenix_mcp.health.model import _REASONS
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider

_PLAN = ("The Token Plan usage limit has been reached. To avoid interruption, please upgrade your plan or buy "
         "credits and turn on auto consumption. (2067)")


class _Content:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def iter_chunked(self, _n: int):
        for i in range(0, len(self._data), 8):
            yield self._data[i:i + 8]


class _Resp:
    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.content = _Content(body)
        self._body = body
        self.headers: dict = {}

    async def text(self):
        return self._body.decode()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _Session:
    def __init__(self, resp: _Resp) -> None:
        self._resp = resp
        self.bodies: list[dict] = []

    def post(self, *_a, **kwargs):
        self.bodies.append(kwargs.get("json") or {})
        return self._resp


def _failure(kind: str, status: int, message: str, error_type: str = "rate_limit_error") -> dict:
    text = json.dumps({"type": "error", "error": {"type": error_type, "message": message}})
    return llm_base._http_failure(kind, status, text, code=llm_base._http_failure_code(status),
                                  retryable=status in llm_base._RETRYABLE_STATUSES)


@pytest.mark.parametrize(("status", "message", "code"), [
    (429, _PLAN, "plan_limit"),
    (429, "Usage limit exceeded, wait for the next 5-hour window. (2056)", "plan_limit"),
    (402, "insufficient balance (1008)", "quota"),
    (429, "Insufficient credit. (2053)", "quota"),
    (401, "The API key is invalid. (1004)", "auth"),
    (500, "This model is no longer available. (2069)", "provider_rejected"),
    (403, "Your plan does not support this model. (2061)", "provider_rejected"),
])
def test_a_number_no_retry_changes_is_not_retried_and_has_its_own_class(status, message, code):
    event = _failure("minimax", status, message)
    assert (event["code"], event["retryable"]) == (code, False)


@pytest.mark.parametrize(("status", "message"), [
    (429, "Rate limit reached, please retry later. (1002)"),
    (429, "The request rate of your M Plan is too high. (2062)"),
    (429, "Too many requests"),
])
def test_other_numbers_and_plain_rate_limits_keep_the_status_classification(status, message):
    event = _failure("minimax", status, message)
    assert (event["code"], event["retryable"]) == ("rate_limit", True)


def test_the_number_is_read_only_at_the_end_of_the_sentence_and_only_for_minimax():
    assert _failure("minimax", 429, "Quota (2067) is low for model x")["code"] == "rate_limit"
    assert llm_base._minimax_class("(2067)") == "plan_limit"
    assert llm_base._minimax_class("limit (2067).") == "plan_limit"
    assert llm_base._minimax_class("limit (20670)") is None
    assert _failure("zai", 429, _PLAN)["code"] == "rate_limit"
    assert _failure("claude", 429, _PLAN)["retryable"] is True


def test_the_provider_sentence_stays_for_the_administrator_and_the_panel_text_is_shared():
    event = _failure("minimax", 429, _PLAN)
    assert "(2067)" in event["provider_detail"]
    assert event["message"] == "Provider request failed (HTTP 429)."
    assert _REASONS["plan_limit"] == "quota"


@pytest.mark.asyncio
async def test_a_plan_limit_on_the_message_endpoint_ends_the_turn_without_a_retry_event():
    body = json.dumps({"type": "error", "error": {"type": "rate_limit_error", "message": _PLAN}}).encode()
    provider = ClaudeProvider(ProviderConfig(kind="minimax", model="MiniMax-M4", base_url="https://h", api_key="k"))
    events = [ev async for ev in provider.stream_turn(_Session(_Resp(429, body)), system_prompt="s", messages=[],
                                                      tools=[], options={})]
    assert [ev["type"] for ev in events] == [llm_base.EV_ERROR]
    assert (events[0]["code"], events[0]["retryable"]) == ("plan_limit", False)


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "retryable"), [("minimax", False), ("claude", True)])
async def test_a_plan_limit_inside_a_200_stream_is_final_only_for_minimax(kind, retryable):
    frames = [{"type": "message_start", "message": {"usage": {}}},
              {"type": "error", "error": {"type": "overloaded_error", "message": _PLAN}}]
    data = ("\n\n".join("data: " + json.dumps(f) for f in frames) + "\n\n").encode()
    provider = ClaudeProvider(ProviderConfig(kind=kind, model="m", base_url="https://h", api_key="k"))
    events = [ev async for ev in provider._parse(_Resp(200, data))]
    assert events[-1]["type"] == llm_base.EV_ERROR and events[-1]["retryable"] is retryable
    if kind == "minimax":
        assert events[-1]["code"] == "plan_limit"


@pytest.mark.parametrize(("kind", "options", "expected"), [
    ("minimax", {}, 131072),
    ("minimax", {"max_tokens": 5000}, 5000),
    ("claude", {}, 32000),
])
def test_minimax_asks_for_the_output_cap_it_recommends(kind, options, expected):
    body: dict = {"model": "MiniMax-M4"}
    llm_base._apply_claude_options(body, options, kind)
    assert body["max_tokens"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "sent"), [("claude", True), ("minimax", False)])
async def test_only_claude_is_asked_to_use_no_tools_in_the_closing_round(kind, sent):
    session = _Session(_Resp(400, b"{}"))
    provider = ClaudeProvider(ProviderConfig(kind=kind, model="m", base_url="https://h", api_key="k"))
    tools = [{"name": "t", "description": "d", "input_schema": {"type": "object"}}]
    [ev async for ev in provider.stream_turn(session, system_prompt="s", messages=[], tools=tools,
                                             options={"tool_choice": "none"})]
    assert ("tool_choice" in session.bodies[0]) is sent
