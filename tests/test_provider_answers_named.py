"""Provider answers named as what they are, and requests shaped as each provider documents.

Covers OpenRouter's typed in-stream categories, gateway statuses in front of an origin, Claude's
over-long prompt, Bedrock's reasoning replay and Regions, six-digit snapshot ids, Claude's output
cap at the highest efforts, the output-cap field for Qwen and Kimi probes, NVIDIA's usage request,
Azure routing by the deployed model, and an Ollama model that starts with thinking off.
"""
import copy
import json

import pytest

from custom_components.phoenix_mcp import model_selection, provider_constants
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.factory import build_provider
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider, _azure_deployments
from custom_components.phoenix_mcp.llm.provider_responses import OpenAIResponsesProvider


class _FakeContent:
    """A response body read in small chunks, as a stream arrives."""

    def __init__(self, data: bytes) -> None:
        self._data = data

    async def iter_chunked(self, _n: int):
        for i in range(0, len(self._data), 8):
            yield self._data[i:i + 8]


class _FakeResp:
    """One provider answer: a status, a body and headers."""

    def __init__(self, status: int = 200, body: bytes = b"", json_data=None, text_data: str = "") -> None:
        self.status = status
        self.content = _FakeContent(body or text_data.encode() or json.dumps(json_data).encode())
        self._text = text_data or (json.dumps(json_data) if json_data is not None else body.decode())
        self.headers: dict = {}

    async def text(self):
        return self._text

    async def json(self, *_a, **_k):
        return json.loads(self._text)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


class _SeqSession:
    """Answers each POST with the next response, recording the request bodies."""

    def __init__(self, *responses: _FakeResp) -> None:
        self._responses = list(responses)
        self.bodies: list[dict] = []

    def post(self, url, headers=None, json=None, timeout=None, allow_redirects=None):
        self.bodies.append(copy.deepcopy(json))
        return self._responses.pop(0)


def _sse(*frames: str) -> bytes:
    return ("\n\n".join(frames) + "\n\n").encode()


async def _collect(agen):
    return [ev async for ev in agen]


@pytest.mark.parametrize(("error_type", "code"), [
    ("invalid_request", "provider_rejected"),
    # OpenAI names a policy-flagged prompt the same way, so it stays blocked.
    ("invalid_prompt", "provider_blocked"),
    ("not_found", "provider_rejected"),
    ("precondition_failed", "provider_rejected"),
    ("unprocessable", "provider_rejected"),
    ("unsupported_image_format", "provider_rejected"),
    ("image_not_found", "provider_rejected"),
    ("image_download_failed", "provider_rejected"),
    ("string_too_long", "provider_context_limit"),
    ("payload_too_large", "provider_context_limit"),
    ("authentication", "auth"),
    ("permission_denied", "auth"),
    # A content refusal still reads as blocked.
    ("content_policy_violation", "provider_blocked"),
])
def test_openrouter_in_stream_categories_name_the_failure(error_type, code):
    error = {"code": 400, "message": "x", "metadata": {"error_type": error_type}}
    with pytest.raises(llm_base._ProviderResponseError) as raised:
        llm_base._raise_stream_error(error, "openrouter")
    assert raised.value.code == code
    assert raised.value.retryable is False


def test_another_provider_keeps_its_own_reading_of_the_same_words():
    with pytest.raises(llm_base._ProviderResponseError) as raised:
        llm_base._raise_stream_error({"code": "invalid_request", "message": "x"}, "chatgpt")
    assert raised.value.code == "provider_blocked"


@pytest.mark.parametrize("status", [520, 522, 524])
def test_gateway_failures_in_front_of_an_origin_are_retried(status):
    assert status in llm_base._RETRYABLE_STATUSES
    with pytest.raises(llm_base._ProviderResponseError) as raised:
        llm_base._raise_stream_error({"code": status, "message": "x"}, "infron")
    assert raised.value.code == "provider_transient"


@pytest.mark.parametrize("kind", ["claude", "minimax"])
def test_an_over_long_prompt_reads_as_the_context_window(kind):
    text = json.dumps({"type": "error", "error": {"type": "invalid_request_error",
                                                  "message": "prompt is too long: 210000 tokens > 200000 maximum"}})
    event = llm_base._http_failure(kind, 400, text, code="provider_rejected", retryable=False)
    assert event["code"] == "provider_context_limit"
    other = json.dumps({"type": "error", "error": {"type": "invalid_request_error", "message": "bad field"}})
    assert llm_base._http_failure(kind, 400, other, code="provider_rejected", retryable=False)["code"] == "provider_rejected"


def test_bedrock_replays_reasoning_on_tool_rounds():
    assert "bedrock" in llm_base._REPLAY_REASONING_KINDS


def test_bedrock_offers_the_regions_where_its_keys_work():
    regions = provider_constants.AGENT_CHAT_BEDROCK_REGIONS
    for region in ("ap-northeast-3", "ap-south-2", "eu-central-2", "eu-south-1", "eu-south-2", "us-west-1", "us-east-2"):
        assert region in regions
    choices = {choice.value: choice.base_url for choice in llm_accounts.PROVIDER_DEFINITIONS["bedrock"].endpoints}
    assert choices["eu-south-2"] == "https://bedrock-runtime.eu-south-2.amazonaws.com/openai/v1"
    assert len(set(regions)) == len(regions)


def test_a_year_and_month_snapshot_ranks_after_the_moving_id():
    ranked = model_selection.rank_models("tencent", ["deepseek-v4-pro-202606", "deepseek-v4-pro"])
    assert ranked == ["deepseek-v4-pro", "deepseek-v4-pro-202606"]


@pytest.mark.parametrize(("effort", "thinking", "expected"), [
    ("xhigh", True, provider_constants.AGENT_CHAT_CLAUDE_HIGH_EFFORT_MAX_TOKENS),
    ("max", True, provider_constants.AGENT_CHAT_CLAUDE_HIGH_EFFORT_MAX_TOKENS),
    ("high", True, provider_constants.AGENT_CHAT_DEFAULT_MAX_TOKENS),
    # Off lowers the effort to high, and the cap with it.
    ("max", False, provider_constants.AGENT_CHAT_DEFAULT_MAX_TOKENS),
])
def test_claude_gets_a_larger_output_cap_at_the_highest_efforts(effort, thinking, expected):
    body: dict = {"model": "claude-opus-5-5"}
    llm_base._apply_claude_options(body, {"effort": effort, "thinking": thinking}, "claude", thinking_off="disabled")
    assert body["max_tokens"] == expected
    assert provider_constants.AGENT_CHAT_CLAUDE_HIGH_EFFORT_MAX_TOKENS == 64000


def test_an_explicit_output_cap_is_kept_at_the_highest_effort():
    body: dict = {"model": "claude-opus-5-5"}
    llm_base._apply_claude_options(body, {"effort": "max", "max_tokens": 1000}, "claude")
    assert body["max_tokens"] == 1000


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["qwen", "kimi"])
async def test_qwen_and_kimi_probes_name_the_output_cap_as_they_document(kind):
    session = _SeqSession(_FakeResp(200, json_data={"choices": [{"message": {"content": "ok"}}]}))
    provider = OpenAICompatProvider(ProviderConfig(kind=kind, model="m", base_url="https://q", api_key="k"))
    await provider.probe_image(session, "aGVsbG8=", "What is shown?")
    assert "max_completion_tokens" in session.bodies[0] and "max_tokens" not in session.bodies[0]


_OK = _sse('data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}', "data: [DONE]")


@pytest.mark.asyncio
async def test_nvidia_asks_for_usage():
    session = _SeqSession(_FakeResp(200, _OK))
    provider = OpenAICompatProvider(ProviderConfig(kind="nvidia", model="meta/llama", base_url="https://n", api_key="k"))
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert session.bodies[0]["stream_options"] == {"include_usage": True}
    assert events[-1]["type"] == llm_base.EV_DONE


@pytest.mark.asyncio
async def test_an_nvidia_model_that_refuses_the_usage_request_runs_without_it():
    refused = _FakeResp(422, text_data=json.dumps(
        {"detail": [{"loc": ["body", "stream_options"], "msg": "Extra inputs are not permitted"}]}))
    session = _SeqSession(refused, _FakeResp(200, _OK))
    provider = OpenAICompatProvider(ProviderConfig(kind="nvidia", model="nvidia/nemotron", base_url="https://n", api_key="k"))
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert "stream_options" not in session.bodies[1]
    assert session.bodies[1]["max_tokens"] == provider_constants.AGENT_CHAT_NVIDIA_MAX_TOKENS
    assert events[-1]["type"] == llm_base.EV_DONE


@pytest.mark.asyncio
async def test_an_nvidia_model_refusing_both_fields_drops_each_once():
    cap = _FakeResp(422, text_data=json.dumps({"detail": [{"loc": ["body", "max_tokens"], "msg": "too large"}]}))
    usage = _FakeResp(422, text_data=json.dumps({"detail": [{"loc": ["body", "stream_options"], "msg": "extra"}]}))
    session = _SeqSession(cap, usage, _FakeResp(200, _OK))
    provider = OpenAICompatProvider(ProviderConfig(kind="nvidia", model="nvidia/nemotron", base_url="https://n", api_key="k"))
    events = await _collect(provider.stream_turn(session, system_prompt="s", messages=[], tools=[], options={}))
    assert "max_tokens" not in session.bodies[2] and "stream_options" not in session.bodies[2]
    assert events[-1]["type"] == llm_base.EV_DONE


def _azure(model: str, deployment_model: str | None) -> ProviderConfig:
    return ProviderConfig(kind="azure", model=model, base_url="https://r.openai.azure.com/openai/v1", api_key="k",
                          deployment_model=deployment_model)


def test_an_azure_deployment_is_routed_by_the_model_it_runs():
    assert isinstance(build_provider(_azure("prod-chat", "gpt-6.3-astra")), OpenAIResponsesProvider)
    # A deployment named like a GPT-6 model that runs an older one stays on Chat Completions.
    assert not isinstance(build_provider(_azure("gpt-6-proxy", "gpt-4.1")), OpenAIResponsesProvider)
    # Before a list was read, the name decides as before.
    assert isinstance(build_provider(_azure("gpt-6.2-sol", None)), OpenAIResponsesProvider)
    assert not isinstance(build_provider(_azure("prod-chat", None)), OpenAIResponsesProvider)


@pytest.mark.asyncio
async def test_the_azure_list_records_each_deployments_model():
    deployments = {"data": [
        {"id": "prod-chat", "model": "gpt-6.3-astra", "status": "succeeded"},
        {"id": "old", "model": "gpt-4.1", "status": "succeeded"},
        {"id": "pending", "model": "gpt-6.2-sol", "status": "creating"},
    ]}

    class _Session:
        def get(self, url, headers=None, timeout=None, allow_redirects=None):
            return _FakeResp(200, json_data=deployments if "deployments" in url else {"data": []})

    provider = OpenAICompatProvider(_azure("prod-chat", None))
    models = await provider.list_models(_Session())
    assert models == ["old", "prod-chat"]
    capabilities = await provider.list_model_capabilities(_Session(), models)
    assert capabilities == {"prod-chat": {"deployment_model": "gpt-6.3-astra"}, "old": {"deployment_model": "gpt-4.1"}}
    assert _azure_deployments(deployments["data"], [])[0] == ["old", "prod-chat"]


@pytest.mark.asyncio
async def test_a_stored_deployment_model_reaches_the_account_config():
    from unittest.mock import AsyncMock
    store = llm_accounts.AgentCliStore(AsyncMock())
    instance_id = await store.add("azure", {"api_key": "k", "model": "prod-chat",
                                            "base_url": "https://r.openai.azure.com/openai/v1"})
    await store.set_capabilities(instance_id, {"prod-chat": {"deployment_model": "gpt-6.3-astra"}}, "2026-12-18T00:00:00+00:00")
    cfg = store.resolve(instance_id)
    assert cfg is not None and cfg.deployment_model == "gpt-6.3-astra"


@pytest.mark.parametrize("model", ["perplexity/pplx-decider-v1.3:free", "~google/gemini-decision-2"])
def test_a_free_or_floating_openrouter_route_is_not_called_tested(model):
    assert llm_accounts.decision_threshold_source({"model": model}) == "untested"
    assert llm_accounts.decision_threshold_source({"model": "perplexity/pplx-decider-v1.3"}) == "tested"


def test_openrouter_offers_its_in_region_hosts():
    definition = llm_accounts.PROVIDER_DEFINITIONS["openrouter"]
    hosts = {choice.value: choice.base_url for choice in definition.endpoints}
    assert hosts == {"global": "https://openrouter.ai/api/v1", "eu": "https://eu.openrouter.ai/api/v1",
                     "us": "https://us.openrouter.ai/api/v1"}
    assert [field.id for field in definition.fields] == ["endpoint_id", "api_key"]


def test_minimax_offers_its_united_states_host_without_images():
    hosts = {choice.value: choice.base_url for choice in llm_accounts.PROVIDER_DEFINITIONS["minimax"].endpoints}
    assert hosts["us"] == "https://api-us.minimax.io/anthropic"
    assert hosts["global"] == "https://api.minimax.io/anthropic"
    allowed, _default = provider_constants.IMAGE_GENERATION_ENDPOINTS["minimax"]
    assert "us" not in allowed


@pytest.mark.asyncio
@pytest.mark.parametrize(("endpoint", "base_url"), [
    (None, "https://openrouter.ai/api/v1"),
    ("eu", "https://eu.openrouter.ai/api/v1"),
    ("us", "https://us.openrouter.ai/api/v1"),
])
async def test_an_openrouter_account_reaches_the_host_its_region_names(endpoint, base_url):
    from unittest.mock import AsyncMock
    store = llm_accounts.AgentCliStore(AsyncMock())
    instance_id = await store.add("openrouter", {"api_key": "k", **({"endpoint_id": endpoint} if endpoint else {})})
    cfg = store.resolve(instance_id)
    assert cfg is not None and cfg.base_url == base_url
