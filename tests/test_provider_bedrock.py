"""Amazon Bedrock account behavior: Region route, bearer key, model list from the control plane and effort probing."""

import json

import pytest

from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm import factory as llm_factory
from custom_components.phoenix_mcp.llm import probes as llm_probes
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider, _bedrock_models
from custom_components.phoenix_mcp.model_selection import best_model
from custom_components.phoenix_mcp.provider_constants import (
    AGENT_CHAT_BEDROCK_BASE_URL, AGENT_CHAT_BEDROCK_CONTROL_URL, AGENT_CHAT_BEDROCK_MODELS_PATH,
    AGENT_CHAT_BEDROCK_PROFILES_PATH, AGENT_CHAT_BEDROCK_REGIONS, AGENT_CHAT_MAX_TOOLS_PER_REQUEST, AGENT_CHAT_PROVIDERS,
)

_REGION = "us-west-2"
_BASE = AGENT_CHAT_BEDROCK_BASE_URL.format(region=_REGION)
_CONTROL = AGENT_CHAT_BEDROCK_CONTROL_URL.format(region=_REGION)
_MODELS = f"{_CONTROL}{AGENT_CHAT_BEDROCK_MODELS_PATH}"
_PROFILES = f"{_CONTROL}{AGENT_CHAT_BEDROCK_PROFILES_PATH}"


class _Content:
    def __init__(self, body: bytes) -> None:
        self.body = body

    async def iter_chunked(self, _size):
        yield self.body


class _Response:
    def __init__(self, status: int, payload: object = None) -> None:
        self.status = status
        self.payload = payload
        self.headers: dict = {}
        self.content = _Content(json.dumps(payload).encode())

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def json(self, *_, **__):
        return self.payload

    async def text(self, *_, **__):
        return json.dumps(self.payload)

    async def read(self):
        return (await self.text()).encode()


class _Session:
    """Answers by URL: the model list and the profile list are separate requests."""

    def __init__(self, answers: dict[str, _Response]) -> None:
        self.answers = answers
        self.calls: list[tuple[str, dict]] = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.answers[url]


def _provider(region: str = _REGION) -> OpenAICompatProvider:
    return OpenAICompatProvider(ProviderConfig(
        kind="bedrock", model="", base_url=AGENT_CHAT_BEDROCK_BASE_URL.format(region=region),
        api_key="test-secret", endpoint_id=region))


def _model(model_id: str, *, chat: bool = True, modes: tuple[str, ...] = ("ON_DEMAND",), output: tuple[str, ...] = ("TEXT",),
           status: str = "ACTIVE", started: str = "2026-01-02T00:00:00Z") -> dict:
    return {"modelId": model_id, "modelArn": f"arn:aws:bedrock:{_REGION}::foundation-model/{model_id}",
            "inferenceAPIsSupported": {"openAiChatCompletions": chat}, "inferenceTypesSupported": list(modes),
            "outputModalities": list(output), "modelLifecycle": {"status": status, "startOfLifeTime": started}}


def _profile(profile_id: str, *model_ids: str, status: str = "ACTIVE") -> dict:
    return {"inferenceProfileId": profile_id, "status": status,
            "models": [{"modelArn": f"arn:aws:bedrock:{_REGION}::foundation-model/{model}"} for model in model_ids]}


def test_bedrock_registration_and_route():
    definition = llm_accounts.PROVIDER_DEFINITIONS["bedrock"]
    assert "bedrock" in AGENT_CHAT_PROVIDERS
    assert definition.max_tools == AGENT_CHAT_MAX_TOOLS_PER_REQUEST
    assert definition.include_usage and definition.reasoning == "probed_effort"
    assert [field.id for field in definition.fields] == ["endpoint_id", "api_key"]
    assert [choice.value for choice in definition.endpoints] == list(AGENT_CHAT_BEDROCK_REGIONS)
    assert isinstance(llm_factory.build_provider(_provider().cfg), OpenAICompatProvider)
    assert _provider()._chat_url() == f"{_BASE}/chat/completions"
    assert _provider()._models_url() == _MODELS


def test_every_region_sends_the_key_only_to_amazon_hosts():
    for choice in llm_accounts.PROVIDER_DEFINITIONS["bedrock"].endpoints:
        assert choice.base_url == f"https://bedrock-runtime.{choice.value}.amazonaws.com/openai/v1"
        assert choice.models_url.startswith(f"https://bedrock.{choice.value}.amazonaws.com/")
        assert choice.label == choice.value and choice.label_key is None


def test_the_key_rides_a_bearer_header():
    headers = _provider()._headers()
    assert headers["Authorization"] == "Bearer test-secret"


def test_a_region_stored_without_a_base_url_resolves_its_runtime_host():
    assert llm_accounts._default_base_url("bedrock", "eu-west-1") == AGENT_CHAT_BEDROCK_BASE_URL.format(region="eu-west-1")
    assert llm_accounts._default_base_url("bedrock") == AGENT_CHAT_BEDROCK_BASE_URL.format(region=AGENT_CHAT_BEDROCK_REGIONS[0])


def test_the_same_key_in_two_regions_is_two_accounts():
    one = llm_accounts._provider_identity("bedrock", {"endpoint_id": "us-west-2", "api_key": "k"})
    other = llm_accounts._provider_identity("bedrock", {"endpoint_id": "eu-west-1", "api_key": "k"})
    assert one != other
    assert one == llm_accounts._provider_identity("bedrock", {"endpoint_id": "us-west-2", "api_key": " k "})


def test_models_keep_only_active_text_chat_models_and_name_profile_only_ones_by_profile():
    models = [
        _model("open.model", started="2026-03-01T00:00:00Z"),
        _model("amazon.profile-only", modes=("INFERENCE_PROFILE",), started="2026-05-01T00:00:00Z"),
        _model("no.chat.api", chat=False),
        _model("makes.images", output=("IMAGE",)),
        _model("old.model", status="LEGACY"),
        _model("no.profile", modes=("INFERENCE_PROFILE",)),
        _model("both.modes", modes=("ON_DEMAND", "INFERENCE_PROFILE")),
    ]
    profiles = [
        _profile("global.amazon.profile-only", "amazon.profile-only"),
        _profile("us.amazon.profile-only", "amazon.profile-only"),
        _profile("us.both.modes", "both.modes"),
        _profile("us.retired.profile", "no.profile", status="INACTIVE"),
    ]
    names, created = _bedrock_models(models, profiles)
    assert names == ["both.modes", "open.model", "us.amazon.profile-only"]
    assert set(created) == {"both.modes", "open.model", "us.amazon.profile-only"}
    assert created["us.amazon.profile-only"] > created["open.model"]


def test_a_global_profile_is_used_only_when_the_region_has_no_regional_one():
    names, _created = _bedrock_models([_model("m", modes=("INFERENCE_PROFILE",))], [_profile("global.m", "m")])
    assert names == ["global.m"]


@pytest.mark.parametrize("junk", [None, {}, "x", [None, 3, {"modelId": 5}]])
def test_a_malformed_model_list_names_nothing(junk):
    assert _bedrock_models(junk, junk) == ([], {})


@pytest.mark.asyncio
async def test_the_model_list_reads_both_collections_with_the_bearer_key():
    session = _Session({
        _MODELS: _Response(200, {"modelSummaries": [_model("open.model"), _model("amazon.ergo", modes=("INFERENCE_PROFILE",))]}),
        _PROFILES: _Response(200, {"inferenceProfileSummaries": [_profile("us.amazon.ergo", "amazon.ergo")]}),
    })
    provider = _provider()
    assert await provider.list_models(session) == ["open.model", "us.amazon.ergo"]
    assert set(provider.model_created) == {"open.model", "us.amazon.ergo"}
    assert [url for url, _ in session.calls] == [_MODELS, _PROFILES]
    assert all(kwargs["headers"]["Authorization"] == "Bearer test-secret" and kwargs["allow_redirects"] is False
               for _url, kwargs in session.calls)


@pytest.mark.asyncio
async def test_profile_pages_are_followed_by_their_token():
    second = f"{_PROFILES}&nextToken=a%2Bb"
    session = _Session({
        _MODELS: _Response(200, {"modelSummaries": [_model("a", modes=("INFERENCE_PROFILE",)),
                                                   _model("b", modes=("INFERENCE_PROFILE",))]}),
        _PROFILES: _Response(200, {"inferenceProfileSummaries": [_profile("us.a", "a")], "nextToken": "a+b"}),
        second: _Response(200, {"inferenceProfileSummaries": [_profile("us.b", "b")], "nextToken": None}),
    })
    assert await _provider().list_models(session) == ["us.a", "us.b"]
    assert [url for url, _ in session.calls] == [_MODELS, _PROFILES, second]


@pytest.mark.asyncio
async def test_a_refused_model_list_names_nothing_and_does_not_read_the_profiles():
    session = _Session({_MODELS: _Response(403, {"message": "denied"})})
    assert await _provider().list_models(session) == []
    assert [url for url, _ in session.calls] == [_MODELS]


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "valid"), [(200, True), (401, False), (403, False)])
async def test_the_key_is_checked_against_the_model_list(status, valid):
    session = _Session({_MODELS: _Response(status, {"modelSummaries": []})})
    ok, _reason = await _provider().validate(session)
    assert ok is valid
    assert [url for url, _ in session.calls] == [_MODELS]


def test_automatic_mode_starts_with_amazons_own_models():
    models = ["us.zai.glm-5.4", "us.amazon.ergo-1.0", "us.openai.gpt-6.2-sol"]
    created = {"us.zai.glm-5.4": 3.0, "us.amazon.ergo-1.0": 1.0, "us.openai.gpt-6.2-sol": 2.0}
    assert best_model("bedrock", models, created) == "us.amazon.ergo-1.0"


def test_effort_is_probed_on_the_standard_field():
    assert llm_probes._effort_probe_body("bedrock", "high") == {"reasoning_effort": "high"}


def test_an_application_profile_is_never_a_models_name():
    """An account's own profile has a random id the chat API refuses; only AWS's own profiles name a model."""
    application = {**_profile("abc123def456", "amazon.ergo"), "type": "APPLICATION"}
    system = {**_profile("us.amazon.ergo", "amazon.ergo"), "type": "SYSTEM_DEFINED"}
    names, _created = _bedrock_models([_model("amazon.ergo", modes=("INFERENCE_PROFILE",))], [application, system])
    assert names == ["us.amazon.ergo"]
    assert "type=SYSTEM_DEFINED" in _PROFILES and "typeEquals" not in _PROFILES


@pytest.mark.asyncio
async def test_a_list_whose_rows_lost_the_chat_field_keeps_the_stored_model_and_says_so(caplog):
    session = _Session({
        _MODELS: _Response(200, {"modelSummaries": [{"modelId": "amazon.ergo", "outputModalities": ["TEXT"],
                                                     "modelLifecycle": {"status": "ACTIVE"}}]}),
        _PROFILES: _Response(200, {"inferenceProfileSummaries": []}),
    })
    provider = OpenAICompatProvider(ProviderConfig(
        kind="bedrock", model="us.amazon.ergo-1.0", base_url=AGENT_CHAT_BEDROCK_BASE_URL.format(region=_REGION),
        api_key="test-secret", endpoint_id=_REGION))
    assert await provider.list_models(session) == ["us.amazon.ergo-1.0"]
    assert "none named the OpenAI chat API" in caplog.text
