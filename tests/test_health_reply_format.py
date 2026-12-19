"""Health model replies asked for in the provider's JSON mode, and the plain request when it is refused.

A reply format goes only into a round without tools, in the form each provider documents: Anthropic's
``output_config.format``, the Responses API's ``text.format``, chat completions' ``json_schema``, or
DeepSeek's ``json_object``; a provider with no JSON mode gets none. A 400 that names the format sends
the same request again without it, keeping the effort beside it. Each Health step's shape is one every
JSON mode accepts, and the review's parser reads the replacement list the shape asks for as well as the
object an older prompt asked for.
"""

from __future__ import annotations

import copy
import json

import pytest

from custom_components.phoenix_mcp.health.control import CONTROL_FORMAT
from custom_components.phoenix_mcp.health.summary import SUMMARY_FORMAT
from custom_components.phoenix_mcp.health.triage import REVIEW_FORMAT, parse_triage
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider
from custom_components.phoenix_mcp.llm.provider_responses import OpenAIResponsesProvider

FORMAT = {"name": "health_review", "schema": {"type": "object", "properties": {}, "required": [],
                                              "additionalProperties": False}}


class _Content:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def iter_chunked(self, _n: int):
        yield self._data


class _Resp:
    def __init__(self, status: int, body: bytes = b"", text: str = "") -> None:
        self.status, self.headers, self._text = status, {}, text
        self.content = _Content(body or text.encode())

    async def text(self):
        return self._text

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _Session:
    """Answers each POST with the next response and keeps a copy of every body sent."""

    def __init__(self, *responses: _Resp) -> None:
        self._responses = list(responses)
        self.bodies: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        if url.endswith("/api/show"):
            return _Resp(200, b"{}")
        self.bodies.append(copy.deepcopy(json))
        return self._responses.pop(0)

    def get(self, url, headers=None, timeout=None, allow_redirects=None, params=None):
        return _Resp(200, b'{"models": []}')


def _refusal(message: str) -> _Resp:
    return _Resp(400, text=json.dumps({"error": {"message": message}}))


_CHAT_DONE = b'data: {"choices":[{"delta":{"content":"{}"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n'
_CLAUDE_DONE = (b'data: {"type":"message_start","message":{"usage":{"input_tokens":1}}}\n\n'
                b'data: {"type":"message_delta","delta":{"stop_reason":"end_turn"}}\n\n'
                b'data: {"type":"message_stop"}\n\n')


async def _send(provider, session, *, tools=(), options=None) -> list[dict]:
    return [event async for event in provider.stream_turn(
        session, system_prompt="s", messages=[{"role": "user", "content": "x"}], tools=list(tools),
        options={"response_format": FORMAT, **(options or {})})]


@pytest.mark.parametrize(("kind", "expected"), [
    ("ollama", {"type": "json_schema", "json_schema": {"name": "health_review", "schema": FORMAT["schema"], "strict": True}}),
    ("mistral", {"type": "json_schema", "json_schema": {"name": "health_review", "schema": FORMAT["schema"], "strict": True}}),
    ("deepseek", {"type": "json_object"}),
    # A server held to a schema can keep a thinking model reasoning until its limit (llama.cpp).
    ("local_openai", None),
    ("cerebras", None),
])
async def test_chat_completions_send_the_mode_each_provider_documents(kind, expected):
    session = _Session(_Resp(200, _CHAT_DONE))
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="http://h:1/v1", api_key="k"))
    await _send(provider, session)
    assert session.bodies[0].get("response_format") == expected


async def test_a_round_with_tools_never_carries_a_format():
    session = _Session(_Resp(200, _CHAT_DONE))
    provider = OpenAICompatProvider(ProviderConfig(kind="ollama", model="m", base_url="http://h:1", api_key=""))
    await _send(provider, session, tools=[{"type": "function", "function": {"name": "get_state", "parameters": {}}}])
    assert "response_format" not in session.bodies[0]


async def test_a_refused_format_is_sent_again_without_it():
    session = _Session(_refusal("response_format json_schema is not supported by this model"), _Resp(200, _CHAT_DONE))
    provider = OpenAICompatProvider(ProviderConfig(kind="ollama", model="m", base_url="http://h:1", api_key=""))
    events = await _send(provider, session)
    assert "response_format" in session.bodies[0] and "response_format" not in session.bodies[1]
    assert events[-1]["type"] == llm_base.EV_DONE


async def test_another_refusal_is_reported_as_it_was():
    session = _Session(_refusal("maximum context length exceeded"))
    provider = OpenAICompatProvider(ProviderConfig(kind="ollama", model="m", base_url="http://h:1", api_key=""))
    events = await _send(provider, session)
    assert len(session.bodies) == 1 and events[-1]["type"] == llm_base.EV_ERROR


async def test_claude_takes_the_schema_beside_its_effort_and_drops_only_the_schema_when_refused():
    session = _Session(_refusal("output_config.format: schema is too complex for compilation"), _Resp(200, _CLAUDE_DONE))
    provider = ClaudeProvider(ProviderConfig(kind="claude", model="claude-opus-5-5", base_url="https://x", api_key="k"))
    await _send(provider, session, options={"thinking": True, "effort": "high"})
    first, second = session.bodies
    assert first["output_config"]["format"] == {"type": "json_schema", "schema": FORMAT["schema"]}
    assert second["output_config"] == {"effort": "high"}


async def test_minimax_on_the_anthropic_adapter_gets_no_format():
    session = _Session(_Resp(200, _CLAUDE_DONE))
    provider = ClaudeProvider(ProviderConfig(kind="minimax", model="MiniMax-M3", base_url="https://x", api_key="k"))
    await _send(provider, session)
    assert "format" not in (session.bodies[0].get("output_config") or {})


async def test_the_responses_api_takes_a_strict_text_format_and_drops_it_when_refused():
    done = (b'data: {"type":"response.completed","response":{"status":"completed","output":[],'
            b'"usage":{"input_tokens":1,"output_tokens":1}}}\n\n')
    session = _Session(_refusal("Invalid schema for response_format 'health_review'"), _Resp(200, done))
    provider = OpenAIResponsesProvider(ProviderConfig(kind="chatgpt", model="gpt-6.2", base_url="https://x/v1", api_key="k"))
    await _send(provider, session)
    assert session.bodies[0]["text"] == {"format": {"type": "json_schema", "name": "health_review",
                                                    "schema": FORMAT["schema"], "strict": True}}
    assert "text" not in session.bodies[1]


def _objects(schema: dict):
    if schema.get("type") == "object":
        yield schema
        for item in schema["properties"].values():
            yield from _objects(item)
    elif schema.get("type") == "array":
        yield from _objects(schema["items"])


@pytest.mark.parametrize("shape", [REVIEW_FORMAT, CONTROL_FORMAT, SUMMARY_FORMAT])
def test_every_shape_is_one_every_json_mode_accepts(shape):
    """Closed objects with every property required, few unions, and none of the limits strict modes refuse."""
    text = json.dumps(shape["schema"])
    for item in _objects(shape["schema"]):
        assert item["additionalProperties"] is False and item["required"] == list(item["properties"])
    assert text.count('["string", "null"]') <= 16
    for banned in ("minimum", "maximum", "minLength", "maxLength", "oneOf", "pattern"):
        assert banned not in text


def test_the_review_reads_replacements_as_the_shape_asks_and_as_the_old_prompt_did():
    ids = {"f1": ["ref1"]}
    for replacements in ([{"missing": "light.old", "use": "light.new"}, {"missing": "light.gone", "use": None}],
                         {"light.old": "light.new", "light.gone": None}):
        answer = json.dumps({"verdicts": [{"id": "f1", "verdict": "real", "severity": None, "reason": "Renamed.",
                                           "step": None, "replacements": replacements}], "causes": []})
        verdicts, _causes = parse_triage(answer, ids)
        assert verdicts["ref1"]["replacements"] == {"light.old": "light.new", "light.gone": None}
        assert verdicts["ref1"]["severity"] is None and "step" not in verdicts["ref1"]
