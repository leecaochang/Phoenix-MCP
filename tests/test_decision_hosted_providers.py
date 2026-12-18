"""Wire contracts and qualification boundaries of the hosted decision providers beside TypeSafe."""
from datetime import datetime, UTC
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from custom_components.phoenix_mcp import agent_chat_views
from custom_components.phoenix_mcp.llm import accounts as llm_accounts
from custom_components.phoenix_mcp.llm.base import ProbeConfigError
from custom_components.phoenix_mcp.routing import decision_provider as decision_provider_module
from custom_components.phoenix_mcp.routing.decision_provider import (
    DecisionProvider, decision_endpoint, decision_key, gemini_request, gemini_wire_names, nvidia_request,
    revision_admitted, sequential_revision_admitted,
)
from custom_components.phoenix_mcp.routing.decision_batch import batch_execution_eligible
from custom_components.phoenix_mcp.routing.decision_types import DecisionError
from custom_components.phoenix_mcp.routing.routing_tables import (
    DECISION_CLOUDFLARE_BASE_URL, DECISION_GEMINI_BASE_URL, DECISION_MAX_RESPONSE_BYTES, DECISION_OPENCODE_BASE_URL,
    DECISION_ROUTE_CHOICES, DECISION_SEQUENTIAL_EXECUTION_MODELS, DECISION_TYPESAFE_BASE_URL,
    DECISION_BATCH_EXECUTION_MODELS, DECISION_PERCENTAGE_EXECUTION_MODELS, DECISION_CONTEXT_EXECUTION_MODELS,
    DECISION_REFERENCE_EXECUTION_MODELS, DECISION_FOLLOWUP_EXECUTION_MODELS, DECISION_HOSTED_EXECUTION_MODELS,
    DECISION_AZURE_BASE_URL, DECISION_AZURE_DEPLOYMENT, DECISION_FIXED_MODELS, DECISION_LIQUID_BASE_URL,
    DECISION_NVIDIA_BASE_URL, DECISION_OPENROUTER_BASE_URL, DECISION_PERPLEXITY_BASE_URL,
    DECISION_FIRST_MESSAGE_MODELS, DECISION_FULL_MODELS, DECISION_LIQUID_DEPRECATED_MODELS, DECISION_MAX_TARGETS,
    DECISION_MODEL_VENDOR_PATHS,
)
from tests.runtime_fixtures import make_admin_request, patch_readers

ACCOUNT = "0123456789abcdef0123456789abcdef"
# The act-now answer every first-message classify request also asks for.
ACT_NOW = {"type": "choice", "choice": "act_now", "confidence": 1, "probabilities": {"act_now": 1.0, "not_now": 0.0}}


def _answer(model: str | None = "jev-1.13.0") -> dict:
    body = {"answers": {"route": {"type": "choice", "choice": "light_on", "confidence": 0.95,
                                  "probabilities": {key: 0.95 if key == "light_on" else 0.0125
                                                    for key in DECISION_ROUTE_CHOICES}},
                        "act": dict(ACT_NOW)},
            "usage": {"input_tokens": 10, "output_tokens": 0}}
    if model is not None:
        body["model"] = model
    return body


async def _serve(path: str, reply):
    """A local endpoint at ``path`` that records each request and answers with ``reply(request)``."""
    seen: list[dict] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append({"path": request.path, "headers": dict(request.headers), "body": await request.json()})
        return web.json_response(reply(request))

    app = web.Application()
    app.router.add_post(path, handler)
    return app, seen


async def test_opencode_posts_system_one_with_bearer_and_lists_fixed_models(socket_enabled):
    app, seen = await _serve("/v1/systemone", lambda _: _answer("jev-1.13.0"))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("opencode_decision", "jev-1.13", str(server.make_url("/v1")), "secret")
        provider = DecisionProvider(cfg, "systemone")
        # No network for the model list: these endpoints list no decision models.
        assert await provider.list_models(session) == [
            "gemini-decision-1", "gemini-decision-2", "gpt-6-luna-decision", "jev-1.13", "jev-1.14"]
        assert seen == []
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["choice"] == "light_on" and result["model"] == "jev-1.13.0"
    assert seen[0]["headers"]["Authorization"] == "Bearer secret"
    assert seen[0]["body"]["model"] == "jev-1.13" and "state" in seen[0]["body"]


async def test_fixed_model_validation_is_one_bounded_decision(socket_enabled):
    def reply(request):
        return {"model": "gemini-decision-1", "answers": {"check": {
            "type": "choice", "choice": "ready", "confidence": 0.99,
            "probabilities": {"ready": 0.99, "other": 0.01}}}}
    app, seen = await _serve("/v1/systemone", reply)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("opencode_decision", "gemini-decision-1", str(server.make_url("/v1")), "k")
        assert await DecisionProvider(cfg, "systemone").validate(session) == (True, "")
    assert len(seen) == 1 and set(seen[0]["body"]["questions"]) == {"check"}


async def test_cloudflare_runs_the_model_address_and_unwraps_its_envelope(socket_enabled):
    app, seen = await _serve("/run/clef-flash", lambda _: {
        "result": _answer("clef-flash"), "success": True, "errors": [], "messages": []})
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("cloudflare_decision", "clef-flash", str(server.make_url("/run")), "token")
        result = await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)
    assert result["model"] == "clef-flash"
    assert seen[0]["path"] == "/run/clef-flash" and seen[0]["headers"]["Authorization"] == "Bearer token"
    assert seen[0]["body"]["model"] == "clef-flash"


@pytest.mark.parametrize("envelope", [
    {"result": None, "success": True},
    {"result": {"answers": {}}, "success": False},
])
async def test_cloudflare_failed_envelope_is_unreadable(envelope, socket_enabled):
    app, _ = await _serve("/run/clef", lambda _: envelope)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("cloudflare_decision", "clef", str(server.make_url("/run")), "token")
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


async def test_gemini_sends_text_input_with_its_own_key_header(socket_enabled):
    app, seen = await _serve("/v1beta/decisions", lambda _: {**_answer(None), "usage": {
        "total_input_tokens": 12, "total_output_tokens": 0, "total_tokens": 12}})
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-1",
                                          str(server.make_url("/v1beta")), "google-key")
        result = await DecisionProvider(cfg, "gemini_decisions").classify(session, "Turn on the lamp", 1000)
    sent = seen[0]
    assert sent["headers"]["x-goog-api-key"] == "google-key" and "Authorization" not in sent["headers"]
    assert "state" not in sent["body"] and sent["body"]["input"].startswith("state = {")
    assert "Turn on the lamp" in sent["body"]["input"]
    assert result["model"] == "gemini-decision-1"


@pytest.mark.parametrize(("named", "admitted"), [("gemini-decision-1", True), ("gemini-decision-2", False)])
async def test_gemini_answer_naming_a_model_keeps_it_for_the_revision_check(named, admitted, socket_enabled):
    """A model Google routed the id to does not act unqualified: the revision check sees its name."""
    app, _ = await _serve("/v1beta/decisions", lambda _: _answer(named))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-1", DECISION_GEMINI_BASE_URL, "k")
        provider = DecisionProvider(llm_accounts.ProviderConfig(
            "gemini_decision", "gemini-decision-1", str(server.make_url("/v1beta")), "k"), "gemini_decisions")
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["model"] == named
    assert revision_admitted(DECISION_HOSTED_EXECUTION_MODELS, cfg, result["model"]) is admitted


async def test_gemini_answer_with_a_non_text_model_is_malformed(socket_enabled):
    app, _ = await _serve("/v1beta/decisions", lambda _: {**_answer(None), "model": 7})
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-1", str(server.make_url("/v1beta")), "k")
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "gemini_decisions").classify(session, "Turn on the lamp", 1000)


def test_gemini_request_converts_criteria_to_text_and_its_key_names():
    body = gemini_request("gemini-decision-1", {"utterance": "x"}, {
        "target": {"type": "choice", "instructions": "Pick.", "criteria": {"light.a": None, "none": "No match."}},
        "yes": {"type": "noul", "instructions": ["Is it?"], "criteria": {"true": "Yes.", "false": "No."}},
        "level": {"type": "score", "instructions": "Rate.", "criteria": ["low", {"label": "high"}]},
    })
    questions = body["questions"]
    assert questions["target"]["criteria"] == {"light.a": "", "none": "No match."}
    assert questions["yes"] == {"type": "noul", "instructions": '["Is it?"]',
                                "criteria": {"true_description": "Yes.", "false_description": "No."}}
    assert questions["level"]["criteria"] == ["low", '{"label":"high"}']


@pytest.mark.parametrize("kind,protocol", [
    ("opencode_decision", "gemini_decisions"),
    ("gemini_decision", "systemone"),
    ("claude", "systemone"),
])
def test_unknown_kind_and_protocol_pairs_are_refused(kind, protocol):
    with pytest.raises(ValueError):
        DecisionProvider(llm_accounts.ProviderConfig(kind, "m", "https://example.invalid"), protocol)


def test_every_cloudflare_account_shares_the_registry_endpoint():
    real = llm_accounts.ProviderConfig("cloudflare_decision", "clef-flash",
                                       DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT))
    assert decision_endpoint(real) == DECISION_CLOUDFLARE_BASE_URL
    assert decision_key(real) == ("cloudflare_decision", DECISION_CLOUDFLARE_BASE_URL, "clef-flash")
    for forged in ("https://evil.example/client/v4/accounts/" + ACCOUNT + "/ai/run/@cf/cloudflare",
                   DECISION_CLOUDFLARE_BASE_URL.format(account_id="../" + ACCOUNT[3:]),
                   DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT + "/x")):
        cfg = llm_accounts.ProviderConfig("cloudflare_decision", "clef-flash", forged)
        assert decision_endpoint(cfg) == forged
    # The same address under another kind is not Cloudflare's.
    other = llm_accounts.ProviderConfig("opencode_decision", "clef-flash", real.base_url)
    assert decision_endpoint(other) == real.base_url


@pytest.mark.parametrize("cfg", [
    llm_accounts.ProviderConfig("cloudflare_decision", "clef-flash",
                                "https://api.cloudflare.com/client/v4/accounts/not-an-id/ai/run/@cf/cloudflare"),
    llm_accounts.ProviderConfig("opencode_decision", "jev-1.13", "https://self-hosted.example/v1"),
    llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-1", "https://self-hosted.example/v1beta"),
    llm_accounts.ProviderConfig("azure_decision", "Decision-1", "https://forged.example/providers/microsoft/v1"),
])
def test_hosted_providers_cannot_act_sequentially_without_a_registry_entry(cfg):
    """Only a custom TypeSafe address is the operator's own choice; every other endpoint needs qualification."""
    assert decision_key(cfg) not in DECISION_SEQUENTIAL_EXECUTION_MODELS
    returned = cfg.model
    assert not sequential_revision_admitted(cfg, returned, returned)
    assert not revision_admitted(DECISION_SEQUENTIAL_EXECUTION_MODELS, cfg, returned)


def test_custom_typesafe_address_keeps_operator_choice():
    custom = llm_accounts.ProviderConfig("typesafe", "jev-latest", "https://jev.self-hosted.example/v1")
    assert sequential_revision_admitted(custom, "jev-x", "jev-x")
    assert not sequential_revision_admitted(custom, "jev-x", "jev-y")
    hosted = llm_accounts.ProviderConfig("typesafe", "jev-latest", DECISION_TYPESAFE_BASE_URL)
    assert not sequential_revision_admitted(hosted, "jev-preview", "jev-preview")


@pytest.mark.parametrize("account_id,ok", [
    (ACCOUNT, True),
    ("  " + ACCOUNT.upper() + " ", True),
    (ACCOUNT[:-1], False),
    (ACCOUNT + "0", False),
    ("../" + ACCOUNT[3:], False),
    ("", False),
    (None, False),
])
async def test_cloudflare_setup_takes_only_an_account_id(account_id, ok):
    probe = await agent_chat_views._probe_config("cloudflare_decision", {
        "account_id": account_id, "api_key": "token", "base_url": "https://evil.example", "model": "clef"})
    if not ok:
        assert isinstance(probe, ProbeConfigError) and probe.key == "providerAccountIdInvalid"
        return
    assert probe.base_url == DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT)
    stored = agent_chat_views._stored_setup_config(probe, "clef")
    assert stored == {"api_key": "token", "base_url": probe.base_url, "model": "clef"}


async def test_fixed_decision_endpoints_ignore_a_supplied_address():
    for kind, base_url in (("opencode_decision", DECISION_OPENCODE_BASE_URL),
                           ("gemini_decision", DECISION_GEMINI_BASE_URL)):
        probe = await agent_chat_views._probe_config(kind, {"api_key": "k", "base_url": "https://evil.example"})
        assert probe.base_url == base_url
        assert "base_url" not in agent_chat_views._stored_setup_config(probe, probe.model)


@pytest.mark.parametrize("kind,base_url,model", [
    ("opencode_decision", DECISION_OPENCODE_BASE_URL, "jev-1.13"),
    ("opencode_decision", DECISION_OPENCODE_BASE_URL, "gemini-decision-1"),
    ("opencode_decision", DECISION_OPENCODE_BASE_URL, "gpt-6-luna-decision"),
    ("gemini_decision", DECISION_GEMINI_BASE_URL, "gemini-decision-1"),
    ("openai_decision", "https://api.openai.com/v1", "gpt-6-luna"),
    ("cloudflare_decision", DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT), "clef-flash"),
    ("cloudflare_decision", DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT), "clef"),
])
def test_qualified_hosted_models_act_only_as_themselves_on_first_messages_and_follow_ups(kind, base_url, model):
    cfg = llm_accounts.ProviderConfig(kind, model, base_url)
    for registry in (DECISION_SEQUENTIAL_EXECUTION_MODELS, DECISION_BATCH_EXECUTION_MODELS,
                     DECISION_PERCENTAGE_EXECUTION_MODELS):
        assert revision_admitted(registry, cfg, model)
        # No followed alias here: another revision, even a JEV one, is not admitted.
        assert not revision_admitted(registry, cfg, "jev-1.14.0")
    assert sequential_revision_admitted(cfg, model, model)
    # Every hosted model passed the follow-up corpus, Clef included.
    followups = True
    for registry in (DECISION_CONTEXT_EXECUTION_MODELS, DECISION_REFERENCE_EXECUTION_MODELS,
                     DECISION_FOLLOWUP_EXECUTION_MODELS):
        assert (decision_key(cfg) in registry) is followups
        assert revision_admitted(registry, cfg, model) is followups
        assert not revision_admitted(registry, cfg, "jev-1.14.0")


@pytest.mark.parametrize("kind,expected", [
    ("opencode_decision", "provider_context_limit"),
    ("cloudflare_decision", "http_error"),
])
async def test_relayed_jev_capacity_refusal_is_recognized_only_where_jev_answers(kind, expected, socket_enabled):
    async def handler(request):
        return web.json_response({"detail": {"error_type": "max_tokens_exceeded"}}, status=400)
    app = web.Application()
    app.router.add_post("/v1/systemone", handler)
    app.router.add_post("/v1/clef", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig(kind, "clef" if kind == "cloudflare_decision" else "jev-1.13",
                                          str(server.make_url("/v1")), "k")
        with pytest.raises(DecisionError, match="^" + expected + "$"):
            await DecisionProvider(cfg, "systemone").classify(session, "command", 1000)


_OPENAI_ACT_NOW = {"type": "choice", "name": "act", "choice": "act_now", "confidence": 1,
                   "probabilities": [{"value": "act_now", "probability": 1.0}, {"value": "not_now", "probability": 0.0}]}


def _openai_answer(choice="light_on", name="route", **extra):
    return {"model": "gpt-6-luna", "answers": [{
        "type": "choice", "name": name, "choice": choice, "confidence": 0.95,
        "probabilities": [{"value": key, "probability": 0.95 if key == choice else 0.0125}
                          for key in DECISION_ROUTE_CHOICES], **extra}, _OPENAI_ACT_NOW],
        "usage": {"input_tokens": 50, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
                  "output_tokens": 0, "output_tokens_details": {"reasoning_tokens": 0}, "total_tokens": 50}}


async def test_openai_sends_ordered_named_questions_and_reads_ordered_answers(socket_enabled):
    app, seen = await _serve("/v1/decisions", lambda _: _openai_answer())
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openai_decision", "gpt-6-luna", str(server.make_url("/v1")), "sk-test")
        result = await DecisionProvider(cfg, "openai_decisions").classify(session, "Turn on the lamp", 1000)
    sent = seen[0]
    assert sent["headers"]["Authorization"] == "Bearer sk-test"
    message = sent["body"]["input"][0]
    assert message["role"] == "user" and "state" not in sent["body"]
    assert message["content"][1]["type"] == "input_json" and message["content"][1]["data"]["utterance"] == "Turn on the lamp"
    assert [question["name"] for question in sent["body"]["questions"]] == ["route", "act"]
    question = sent["body"]["questions"][0]
    assert question["type"] == "choice" and question["name"] == "route"
    assert [choice["value"] for choice in question["choices"]] == list(DECISION_ROUTE_CHOICES)
    assert all(choice["description"] for choice in question["choices"])
    assert result["choice"] == "light_on" and result["model"] == "gpt-6-luna"


@pytest.mark.parametrize("body,reason", [
    (_openai_answer(name="other"), "malformed"),
    ({"model": "gpt-6-luna", "answers": []}, "malformed"),
    ({"model": "gpt-6-luna", "answers": [{"type": "refusal", "name": "route"}, _OPENAI_ACT_NOW]}, "low_probability"),
    ({**_openai_answer(), "answers": [{**_openai_answer()["answers"][0], "probabilities": [
        {"value": "light_on", "probability": 0.5}, {"value": "light_on", "probability": 0.5}]}, _OPENAI_ACT_NOW]}, "malformed"),
    ({**_openai_answer(), "answers": [{**_openai_answer()["answers"][0], "choice": True}, _OPENAI_ACT_NOW]}, "malformed"),
])
async def test_openai_answers_must_match_each_question(body, reason, socket_enabled):
    app, _ = await _serve("/v1/decisions", lambda _: body)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openai_decision", "gpt-6-luna", str(server.make_url("/v1")), "k")
        with pytest.raises(DecisionError, match="^" + reason + "$"):
            await DecisionProvider(cfg, "openai_decisions").classify(session, "Turn on the lamp", 1000)


def test_openai_request_converts_types_and_folds_yes_no_meaning_into_instructions():
    from custom_components.phoenix_mcp.routing.decision_provider import openai_request
    body = openai_request("gpt-6-luna", {"x": 1}, {
        "pick": {"type": "choice", "instructions": "Pick.", "criteria": {"light.a": None, "40": "Forty."}},
        "yes": {"type": "noul", "instructions": "Is it?", "criteria": {"true": "Lit.", "false": "Dark."}},
        "level": {"type": "score", "instructions": "Rate.", "criteria": ["low", "high"]},
    })
    pick, yes, level = body["questions"]
    assert pick["choices"] == [{"value": "light.a"}, {"value": "40", "description": "Forty."}]
    assert yes == {"type": "predicate", "name": "yes", "instructions": "Is it? True means: Lit. False means: Dark."}
    assert level["levels"] == [{"label": "low"}, {"label": "high"}]


def test_openai_score_and_predicate_answers_take_system_one_shape():
    from custom_components.phoenix_mcp.routing.decision_provider import normalized_response
    body = normalized_response("openai_decision", "gpt-6-luna", {"model": "gpt-6-luna", "answers": [
        {"type": "predicate", "name": "yes", "probability": 0.8},
        {"type": "score", "name": "level", "score": 0.9, "confidence": 0.9, "probabilities": [
            {"value": 0, "label": "low", "probability": 0.1}, {"value": 1, "label": "high", "probability": 0.9}]},
    ]}, ["yes", "level"])
    assert body["answers"]["yes"] == {"type": "noul", "noul": 0.8}
    assert body["answers"]["level"] == {"type": "score", "confidence": 0.9, "score": 0.9,
                                        "probabilities": {"0": 0.1, "1": 0.9}, "legend": {"0": "low", "1": "high"}}


@pytest.mark.parametrize("code,expected", [("context_length_exceeded", "provider_context_limit"), ("other", "http_error")])
async def test_openai_context_limit_is_recognized(code, expected, socket_enabled):
    async def handler(request):
        return web.json_response({"error": {"message": "too long", "type": "invalid_request_error", "code": code}}, status=400)
    app = web.Application()
    app.router.add_post("/v1/decisions", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openai_decision", "gpt-6-luna", str(server.make_url("/v1")), "k")
        with pytest.raises(DecisionError, match="^" + expected + "$"):
            await DecisionProvider(cfg, "openai_decisions").classify(session, "command", 1000)


def test_openai_target_choices_carry_the_catalog_name_and_large_state_falls_back_to_text():
    from custom_components.phoenix_mcp.routing.decision_provider import openai_request
    spec = {"target": {"type": "choice", "instructions": "Pick.",
                       "criteria": {"light.bed": None, "light.den": None, "none": "No match."}}}
    plain = {"targets": {"light.bed": {"name": "Bed Light", "aliases": ["Nightlight"], "area": "Bedroom"},
                         "light.den": {"name": "", "aliases": [], "area": ""}}}
    columns = {"target_fields": ["aliases", "area", "name"],
               "targets": {"light.bed": [["Nightlight"], "Bedroom", "Bed Light"], "light.den": [[], "", ""]}}
    for state in (plain, columns):
        body = openai_request("gpt-6-luna", state, spec)
        assert body["questions"][0]["choices"] == [
            {"value": "light.bed", "description": "Bed Light; also called Nightlight; in Bedroom"},
            {"value": "light.den"}, {"value": "none", "description": "No match."}]
        assert body["input"][0]["content"][1] == {"type": "input_json", "data": state}
    # Beyond the documented input_json limits the state goes as text, never truncated.
    many = {"targets": {f"light.l{index}": {"name": f"L{index}"} for index in range(6000)}}
    deep: dict = {"x": 1}
    for _ in range(40):
        deep = {"d": deep}
    for state in (many, deep):
        body = openai_request("gpt-6-luna", state, spec)
        assert isinstance(body["input"], str) and body["input"].startswith("state = {")


@pytest.mark.parametrize("bar,top,confident", [
    (None, 0.85, False), (None, 0.90, True),
    (0.80, 0.85, True), (0.80, 0.79, False),
    (0.70, 0.70, True), (1.00, 0.99, False), (1.00, 1.0, True),
    # Out of bounds or the wrong type falls back to the default, never to a lower bar.
    (0.50, 0.85, False), (1.5, 0.95, True), ("0.7", 0.85, False), (True, 0.95, True),
])
def test_an_answer_meets_its_own_accounts_bar(bar, top, confident):
    from custom_components.phoenix_mcp.routing.decision_types import confident_choice
    answer = {"choice": "a", "probabilities": {"a": top, "b": round(1 - top, 4)}, "model": "m"}
    if bar is not None:
        answer["min_probability"] = bar
    assert confident_choice(answer) is confident


async def test_the_account_threshold_reaches_every_parsed_answer(socket_enabled):
    app, _ = await _serve("/v1/systemone", lambda _: {**_answer("jev-1.13"), "answers": {"route": {
        "type": "choice", "choice": "light_on", "confidence": 0.85,
        "probabilities": {key: 0.85 if key == "light_on" else round(0.15 / (len(DECISION_ROUTE_CHOICES) - 1), 6)
                          for key in DECISION_ROUTE_CHOICES}}, "act": dict(ACT_NOW)}})
    async with TestServer(app) as server, ClientSession() as session:
        for threshold, confident in ((0.90, False), (0.80, True)):
            cfg = llm_accounts.ProviderConfig("opencode_decision", "jev-1.13", str(server.make_url("/v1")), "k",
                                              decision_threshold=threshold)
            result = await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)
            from custom_components.phoenix_mcp.routing.decision_types import confident_choice
            assert result["min_probability"] == threshold and confident_choice(result) is confident


async def test_store_keeps_a_decision_threshold_only_for_decision_accounts(hass):
    from homeassistant.helpers.storage import Store
    store = llm_accounts.AgentCliStore(Store(hass, 1, "phx_test_decision_threshold"))
    decision = await store.add("typesafe", {"api_key": "k", "model": "jev-latest"})
    chat = await store.add("deepseek", {"api_key": "k2", "model": "m", "base_url": "https://d"})
    assert store.resolve(decision, purpose="decision").decision_threshold == 0.90
    assert await store.set_decision_threshold(decision, 0.8)
    assert store.resolve(decision, purpose="decision").decision_threshold == 0.8
    assert not await store.set_decision_threshold(chat, 0.8)
    rows = {row["id"]: row for row in store.list_instances()}
    assert rows[decision]["decision_threshold"] == 0.8 and "decision_threshold" not in rows[chat]
    # A decision account is named by its company alone; its model shows beside it.
    assert rows[decision]["name"] == "TypeSafe"
    # A stored value outside the bounds reads as the default.
    store._data[decision]["decision_threshold"] = 0.4
    assert store.resolve(decision, purpose="decision").decision_threshold == 0.90


@pytest.mark.parametrize("body,status,saved", [
    ({"decision_threshold": 0.8}, 200, 0.8),
    ({"decision_threshold": 1}, 200, 1.0),
    ({"decision_threshold": 0.69}, 400, None),
    ({"decision_threshold": 1.01}, 400, None),
    ({"decision_threshold": 0.805}, 400, None),
    ({"decision_threshold": "0.8"}, 400, None),
    ({"decision_threshold": True}, 400, None),
    ({"decision_threshold": 0.8, "model": "x"}, 400, None),
    # null clears the account's own bar, so it follows its model's again.
    ({"decision_threshold": None}, 200, "cleared"),
])
async def test_patch_validates_the_threshold(hass, body, status, saved):
    import json as _json
    from unittest.mock import AsyncMock, MagicMock
    from tests.runtime_fixtures import patch_readers
    secret_store = MagicMock()
    secret_store.get = MagicMock(return_value={"kind": "typesafe"})
    secret_store.set_decision_threshold = AsyncMock(return_value=True)
    view = agent_chat_views.PhoenixAgentCliProviderView()
    view.hass = hass
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    user = MagicMock(); user.is_admin = True; user.id = "admin"
    ctx = {"phoenix_mcp_rid": "rid", KEY_AUTHENTICATED: True, KEY_HASS_USER: user}
    request = MagicMock()
    request.get = MagicMock(side_effect=lambda k, d=None: ctx.get(k, d))
    request.__getitem__ = MagicMock(side_effect=lambda k: ctx[k])
    raw = _json.dumps(body).encode()
    request.content.read = AsyncMock(side_effect=[raw, b""])
    request.headers = {}
    request.content_length = len(raw)
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store",
                       AsyncMock(return_value=secret_store)):
        resp = await view.patch(request, instance_id="pid")
    assert resp.status == status
    if saved is None:
        secret_store.set_decision_threshold.assert_not_awaited()
    else:
        secret_store.set_decision_threshold.assert_awaited_once_with("pid", None if saved == "cleared" else saved)


@pytest.mark.parametrize("details,expected", [
    ([{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": "API_KEY_INVALID", "domain": "googleapis.com"}],
     "authentication"),
    ([{"@type": "type.googleapis.com/google.rpc.BadRequest", "fieldViolations": []}], "http_error"),
])
async def test_google_reports_a_bad_key_as_400_and_phoenix_reads_it_as_a_rejected_key(details, expected, socket_enabled):
    async def handler(request):
        return web.json_response({"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.",
                                             "status": "INVALID_ARGUMENT", "details": details}}, status=400)
    app = web.Application()
    app.router.add_post("/v1beta/decisions", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-1", str(server.make_url("/v1beta")), "bad")
        with pytest.raises(DecisionError, match="^" + expected + "$"):
            await DecisionProvider(cfg, "gemini_decisions").classify(session, "command", 1000)


def _review_answers(checks: dict) -> dict:
    """Answers to every question of a review table, each choosing its first choice at 0.85."""
    answers = {}
    for question, choices in checks.items():
        first = next(iter(choices))
        rest = round(0.15 / (len(choices) - 1), 6)
        answers[question] = {"type": "choice", "choice": first, "confidence": 0.85,
                             "probabilities": {key: 0.85 if key == first else rest for key in choices}}
    return {"model": "jev-1.13", "answers": answers}


@pytest.mark.parametrize("threshold, bar", [(0.80, 0.90), (0.70, 0.90), (0.95, 0.95)])
async def test_follow_up_reviews_never_go_below_the_default_bar(socket_enabled, threshold, bar):
    # Follow-ups were qualified at 0.90; at 0.80 a qualified model let a command through after
    # the user had asked for a translation, so a lower account bar stops at first messages.
    from custom_components.phoenix_mcp.routing.decision_types import confident_choice
    from custom_components.phoenix_mcp.routing.routing_tables import (
        DECISION_CONTEXT_CHECKS, DECISION_REFERENCE_CHECKS,
    )
    for checks, review in ((DECISION_CONTEXT_CHECKS, "review_context"), (DECISION_REFERENCE_CHECKS, "review_reference")):
        app, _ = await _serve("/v1/systemone", lambda _, checks=checks: _review_answers(checks))
        async with TestServer(app) as server, ClientSession() as session:
            cfg = llm_accounts.ProviderConfig("opencode_decision", "jev-1.13", str(server.make_url("/v1")), "k",
                                              decision_threshold=threshold)
            result = await getattr(DecisionProvider(cfg, "systemone"), review)(session, {}, 1000)
        for answer in result["checks"].values():
            assert answer["min_probability"] == bar and confident_choice(answer) is False


AZURE_HOST = "https://res-1.services.ai.azure.com"


async def test_azure_posts_system_one_with_its_key_header_and_lists_decision_deployments(socket_enabled):
    seen: list[dict] = []

    async def decide(request):
        seen.append({"path": request.path, "headers": dict(request.headers), "body": await request.json()})
        return web.json_response(_answer("microsoft-decision-1"))

    async def deployments(request):
        seen.append({"path": request.path, "query": dict(request.query), "headers": dict(request.headers)})
        return web.json_response({"data": [
            {"id": "Decision-1", "model": "Microsoft-Decision-1", "status": "succeeded"},
            {"id": "chat", "model": "Kimi-K3.1-Pro", "status": "succeeded"},
            {"id": "next", "model": "Microsoft-Decision-1.1", "status": "succeeded"}]})

    app = web.Application()
    app.router.add_post("/providers/microsoft/v1/systemone", decide)
    app.router.add_get("/openai/deployments", deployments)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("azure_decision", "Decision-1",
                                          str(server.make_url("/providers/microsoft/v1")), "secret")
        provider = DecisionProvider(cfg, "systemone")
        # Only the deployments of a Decision model are offered, by deployment name.
        assert await provider.list_models(session) == ["Decision-1", "next"]
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["choice"] == "light_on" and result["model"] == "microsoft-decision-1"
    listing, decision = seen
    assert listing["path"] == "/openai/deployments" and listing["query"] == {"api-version": "2023-03-15-preview"}
    for request in seen:
        assert request["headers"]["api-key"] == "secret" and "Authorization" not in request["headers"]
    assert decision["path"] == "/providers/microsoft/v1/systemone" and decision["body"]["model"] == "Decision-1"


async def test_azure_deployment_rows_without_names_are_unreadable(socket_enabled):
    async def deployments(request):
        return web.json_response({"data": [{"model": "Microsoft-Decision-1"}]})
    app = web.Application()
    app.router.add_get("/openai/deployments", deployments)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("azure_decision", "", str(server.make_url("/providers/microsoft/v1")), "k")
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "systemone").list_models(session)


def test_every_azure_resource_and_deployment_shares_one_registry_key():
    for host, model in ((AZURE_HOST, "Decision-1"), ("https://other.cognitiveservices.azure.com", "mine")):
        cfg = llm_accounts.ProviderConfig("azure_decision", model, host + "/providers/microsoft/v1")
        assert decision_endpoint(cfg) == DECISION_AZURE_BASE_URL
        assert decision_key(cfg) == ("azure_decision", DECISION_AZURE_BASE_URL, DECISION_AZURE_DEPLOYMENT)
    for forged in ("https://res-1.services.ai.azure.com.evil.example/providers/microsoft/v1",
                   "http://res-1.services.ai.azure.com/providers/microsoft/v1",
                   "https://res-1.services.ai.azure.com:8443/providers/microsoft/v1",
                   "https://res-1.services.ai.azure.com/providers/microsoft/v1/x",
                   "https://evil.example/providers/microsoft/v1"):
        cfg = llm_accounts.ProviderConfig("azure_decision", "Decision-1", forged)
        assert decision_endpoint(cfg) == forged and decision_key(cfg)[2] == "Decision-1"
    # The same address under another kind is not Azure's.
    other = llm_accounts.ProviderConfig("typesafe", "Decision-1", AZURE_HOST + "/providers/microsoft/v1")
    assert decision_endpoint(other) == other.base_url


@pytest.mark.parametrize("entered,stored", [
    (AZURE_HOST, AZURE_HOST + "/providers/microsoft/v1"),
    ("https://RES-1.services.ai.azure.com/api/projects/home", AZURE_HOST + "/providers/microsoft/v1"),
    ("https://res-1.openai.azure.com/openai/v1/", "https://res-1.openai.azure.com/providers/microsoft/v1"),
    ("https://test-gateway.azure-api.net/res-1/providers/microsoft/v1/systemone", None),
    ("http://res-1.services.ai.azure.com", None),
    ("https://evil.example", None),
])
async def test_azure_setup_keeps_only_the_resource_host(entered, stored, monkeypatch):
    async def _no_problem(*_args, **_kwargs):
        return None

    # The address check resolves the host; the resource rule is what is under test here.
    monkeypatch.setattr(agent_chat_views, "_validate_base_url", _no_problem)
    probe = await agent_chat_views._probe_config("azure_decision", {
        "base_url": entered, "api_key": "k", "model": "Decision-1"})
    if stored is None:
        assert isinstance(probe, ProbeConfigError) and probe.key == "providerAzureEndpointInvalid"
        return
    assert probe.base_url == stored
    assert agent_chat_views._stored_setup_config(probe, "Decision-1") == {
        "api_key": "k", "base_url": stored, "model": "Decision-1"}


@pytest.mark.parametrize("status,body,expected", [
    (422, {"detail": "invalid TypeSafe request: request is about 75014 tokens; "
                     "the limit for the state plus all questions is 64000"}, "provider_context_limit"),
    (422, {"detail": "invalid model request: Question prompt exceeds the 32768-token context limit "
                     "including the decision token"}, "provider_context_limit"),
    (422, {"detail": "invalid TypeSafe request: choice question \"route\" must have between 2 and 255 options"},
     "http_error"),
    (400, {"detail": "the limit for the state plus all questions"}, "http_error"),
    (404, {"error": {"code": "DeploymentNotFound"}}, "http_error"),
])
async def test_azure_input_limit_refusal_is_recognized(status, body, expected, socket_enabled):
    async def handler(request):
        return web.json_response(body, status=status)
    app = web.Application()
    app.router.add_post("/providers/microsoft/v1/systemone", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("azure_decision", "Decision-1",
                                          str(server.make_url("/providers/microsoft/v1")), "k")
        with pytest.raises(DecisionError, match="^" + expected + "$"):
            await DecisionProvider(cfg, "systemone").classify(session, "command", 1000)


def test_azure_accounts_are_one_per_resource_key():
    first = llm_accounts._provider_identity("azure_decision", {"base_url": AZURE_HOST + "/providers/microsoft/v1",
                                                               "api_key": "k", "model": "Decision-1"})
    second = llm_accounts._provider_identity("azure_decision", {
        "base_url": "https://res-1.cognitiveservices.azure.com/providers/microsoft/v1", "api_key": "k", "model": "next"})
    assert first == second
    assert first != llm_accounts._provider_identity("azure", {"base_url": AZURE_HOST + "/openai/v1", "api_key": "k"})


def test_microsoft_decision_acts_on_sequential_first_messages_only_and_only_as_decision_1():
    cfg = llm_accounts.ProviderConfig("azure_decision", "my-deployment", AZURE_HOST + "/providers/microsoft/v1")
    assert revision_admitted(DECISION_SEQUENTIAL_EXECUTION_MODELS, cfg, "microsoft-decision-1")
    # The deployment name is the operator's; a later model must qualify on its own.
    assert not revision_admitted(DECISION_SEQUENTIAL_EXECUTION_MODELS, cfg, "my-deployment")
    assert not revision_admitted(DECISION_SEQUENTIAL_EXECUTION_MODELS, cfg, "microsoft-decision-1.1")
    assert sequential_revision_admitted(cfg, "microsoft-decision-1", "microsoft-decision-1")
    assert not sequential_revision_admitted(cfg, "microsoft-decision-1", "microsoft-decision-1.1")
    assert not batch_execution_eligible(cfg, "en")
    for registry in (DECISION_BATCH_EXECUTION_MODELS, DECISION_PERCENTAGE_EXECUTION_MODELS,
                     DECISION_CONTEXT_EXECUTION_MODELS, DECISION_REFERENCE_EXECUTION_MODELS,
                     DECISION_FOLLOWUP_EXECUTION_MODELS):
        assert decision_key(cfg) not in registry
        assert not revision_admitted(registry, cfg, "microsoft-decision-1")


async def test_an_integer_past_the_digit_limit_is_a_malformed_answer(socket_enabled):
    """Python refuses to read such an integer with a plain ValueError, not a JSON error."""
    async def models(request):
        return web.Response(text='{"data": [{"id": ' + "9" * 5000 + "}]}", content_type="application/json")
    app = web.Application()
    app.router.add_get("/models", models)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("typesafe", "m", str(server.make_url("")).rstrip("/"))
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "systemone").list_models(session)


@pytest.mark.parametrize("kind", ["openai_decision", "opencode_decision", "gemini_decision", "cloudflare_decision",
                                  "perplexity_decision"])
async def test_adding_a_fixed_list_account_asks_one_decision_and_refuses_a_key_that_fails(kind, hass):
    """A fixed model list proves no key, so Add asks one small decision before it stores the account."""
    body = {"kind": kind, "api_key": "a-key", "account_id": ACCOUNT, "model": sorted(DECISION_FIXED_MODELS[kind])[0]}

    async def add(answer):
        store = llm_accounts.AgentCliStore(AsyncMock())
        view = agent_chat_views.PhoenixAgentCliProvidersView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
                patch.object(DecisionProvider, "request_evaluation", answer):
            response = await view.post(make_admin_request(body=json.dumps(body).encode()))
        return response, store

    refused = AsyncMock(side_effect=DecisionError("http_401"))
    response, store = await add(refused)
    assert response.status == 400, response.body
    assert refused.await_count == 1 and not store.list_instances(), response.body
    accepted = AsyncMock(return_value={"answers": {}})
    response, store = await add(accepted)
    assert response.status == 201, response.body
    assert accepted.await_count == 1 and len(store.list_instances()) == 1


async def _serve_models(path: str, body: dict, seen: list[dict]):
    """Add a GET ``path`` answering ``body`` to a recording app, keeping the query string."""
    async def handler(request: web.Request) -> web.Response:
        seen.append({"path": request.path, "query": request.query_string, "headers": dict(request.headers)})
        return web.json_response(body)
    return path, handler


async def test_perplexity_posts_system_one_at_decisions_and_offers_versioned_ids(socket_enabled):
    """Perplexity takes System One at /decisions; its answer echoes the id sent, so no alias is offered."""
    app, seen = await _serve("/v1/decisions", lambda _: _answer("pplx-decider-v1.3"))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("perplexity_decision", "pplx-decider-v1.3", str(server.make_url("/v1")), "pk")
        provider = DecisionProvider(cfg, "systemone")
        assert await provider.list_models(session) == ["pplx-decider-flash-v1.3", "pplx-decider-v1.3"]
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["choice"] == "light_on" and result["model"] == "pplx-decider-v1.3"
    assert seen[0]["path"] == "/v1/decisions" and seen[0]["headers"]["Authorization"] == "Bearer pk"
    # Perplexity refuses any top-level field it does not know.
    assert set(seen[0]["body"]) == {"model", "state", "questions"}
    assert not any(model.endswith("latest") for model in DECISION_FIXED_MODELS["perplexity_decision"])


async def test_liquid_lists_its_models_by_name_with_the_key_and_posts_system_one(socket_enabled):
    """Liquid's list needs the key, so reading it proves the key and setup asks no decision."""
    app, seen = await _serve("/decisions/v1/systemone", lambda _: _answer("d1.3"))
    listed: list[dict] = []
    app.router.add_get(*await _serve_models("/decisions/v1/models", {"models": [
        {"name": "d1.3", "release_date": "2026-12-09"}, {"name": "d1.3-ultra"}]}, listed))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        provider = DecisionProvider(cfg, "systemone")
        assert await provider.validate(session) == (True, "")
        assert seen == [] and listed[0]["headers"]["Authorization"] == "Bearer lk"
        assert await provider.list_models(session) == ["d1.3", "d1.3-ultra"]
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["model"] == "d1.3" and seen[0]["path"] == "/decisions/v1/systemone"
    assert isinstance(seen[0]["body"]["state"], dict)


async def test_nvidia_lists_its_system_one_models_and_sends_the_state_as_json_text(socket_enabled):
    """NVIDIA's list holds every hosted model; those naming the System One endpoint decide.

    Its reference types the state as a string, so a structured state goes as its JSON text.
    """
    app, seen = await _serve("/v1/systemone", lambda _: _answer("nvidia/nemotron-3.5-decision-8b"))
    listed: list[dict] = []
    app.router.add_get(*await _serve_models("/v1/models", {"data": [
        {"id": "meta/llama-3.3-70b-instruct"},
        {"id": "vendor/chat", "supported_endpoints": ["/v1/chat/completions"]},
        {"id": "nvidia/nemotron-3.5-decision-8b", "supported_endpoints": ["/v1/decisions", "/v1/systemone"]},
        {"id": "perplexity-ai/pplx-decider-v1.3", "supported_endpoints": ["/v1/decisions", "/v1/systemone"]},
    ]}, listed))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("nvidia_decision", "nvidia/nemotron-3.5-decision-8b",
                                          str(server.make_url("/v1")), "nvapi-k")
        provider = DecisionProvider(cfg, "systemone")
        assert await provider.list_models(session) == ["nvidia/nemotron-3.5-decision-8b", "perplexity-ai/pplx-decider-v1.3"]
        result = await provider.classify(session, "Turn on the lamp", 1000)
    assert result["choice"] == "light_on"
    state = seen[0]["body"]["state"]
    assert isinstance(state, str) and json.loads(state)["utterance"] == "Turn on the lamp"
    assert seen[0]["headers"]["Authorization"] == "Bearer nvapi-k"


async def test_openrouter_lists_decision_models_and_proves_the_key_at_its_key_endpoint(socket_enabled):
    """OpenRouter's filtered list answers without a key, so setup also reads its key endpoint.

    That spends no credit and names no model, so a route refusing one model cannot fail setup.
    """
    def reply(request):
        return _answer("liquid/d1.3-20261209")
    seen: list[dict] = []
    keys: list[dict] = []

    async def decisions(request: web.Request) -> web.Response:
        request["body"] = await request.json()
        seen.append({"path": request.path, "body": request["body"], "headers": dict(request.headers)})
        return web.json_response(reply(request))
    app = web.Application()
    app.router.add_post("/api/v1/decisions", decisions)
    listed: list[dict] = []
    # Each row also names its model for people; only the id is a model a request can name.
    app.router.add_get(*await _serve_models("/api/v1/models", {"data": [
        {"id": "google/gemini-decision-2", "name": "Google: Gemini Decision 2"},
        {"id": "liquid/d1.3", "name": "Liquid: d1.3"},
        {"id": "nvidia/nemotron-3.5-decision-8b", "name": "NVIDIA: Nemotron 3.5 Decision 8B"}]}, listed))
    app.router.add_get(*await _serve_models("/api/v1/key", {"data": {"label": "sk-or-v1-...", "limit": None}}, keys))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2",
                                          str(server.make_url("/api/v1")), "or-k")
        provider = DecisionProvider(cfg, "systemone")
        assert await provider.validate(session) == (True, "")
        assert seen == [] and keys[0]["headers"]["Authorization"] == "Bearer or-k"
        assert await provider.list_models(session) == [
            "google/gemini-decision-2", "liquid/d1.3", "nvidia/nemotron-3.5-decision-8b"]
        assert listed[0]["query"] == "output_modalities=decisions"
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "liquid/d1.3", str(server.make_url("/api/v1")), "or-k")
        result = await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)
    # OpenRouter names the dated model that answered.
    assert result["model"] == "liquid/d1.3-20261209"
    assert seen[-1]["path"] == "/api/v1/decisions" and seen[-1]["headers"]["Authorization"] == "Bearer or-k"


async def test_a_model_list_larger_than_a_decision_answer_is_read(socket_enabled):
    """OpenRouter's decision list outgrew the decision answer's bound; a list has its own, larger one."""
    rows = [{"id": f"vendor/decision-model-{index}", "description": "x" * 1500} for index in range(80)]
    rows.append({"id": "google/gemini-decision-2", "description": "Google's decision model."})
    assert len(json.dumps({"data": rows})) > DECISION_MAX_RESPONSE_BYTES
    app = web.Application()
    app.router.add_get(*await _serve_models("/api/v1/models", {"data": rows}, []))
    app.router.add_post("/api/v1/decisions", lambda _: web.Response(text="x" * (DECISION_MAX_RESPONSE_BYTES + 1)))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2",
                                          str(server.make_url("/api/v1")), "or-k")
        provider = DecisionProvider(cfg, "systemone")
        assert "google/gemini-decision-2" in await provider.list_models(session)
        assert await provider.target_choice_limit(session, 1000) >= 2
        # A decision answer keeps the smaller bound.
        with pytest.raises(DecisionError, match="^response_too_large$"):
            await provider.classify(session, "Turn on the lamp", 1000)


async def test_an_openrouter_refusal_is_no_confident_answer(socket_enabled):
    """OpenRouter's guide says to treat a refused question as unanswered."""
    body = _answer("google/gemini-decision-2-20261215")
    body["answers"]["route"] = {"type": "refusal"}
    app, _ = await _serve("/api/v1/decisions", lambda _: body)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2",
                                          str(server.make_url("/api/v1")), "or-k")
        with pytest.raises(DecisionError, match="^low_probability$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


ALL_REGISTRIES = {
    "sequential": DECISION_SEQUENTIAL_EXECUTION_MODELS, "batch": DECISION_BATCH_EXECUTION_MODELS,
    "percentage": DECISION_PERCENTAGE_EXECUTION_MODELS, "context": DECISION_CONTEXT_EXECUTION_MODELS,
    "reference": DECISION_REFERENCE_EXECUTION_MODELS, "followup": DECISION_FOLLOWUP_EXECUTION_MODELS,
}
OPENROUTER = DECISION_OPENROUTER_BASE_URL
# (kind, endpoint, configured model, the model it answers as) for the models admitted by name.
FULLY_ADMITTED = [
    ("perplexity_decision", DECISION_PERPLEXITY_BASE_URL, "pplx-decider-v1.3", "pplx-decider-v1.3"),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, "perplexity-ai/pplx-decider-v1.3", "pplx-decider-v1.3"),
    ("gemini_decision", DECISION_GEMINI_BASE_URL, "gemini-decision-2", "gemini-decision-2"),
    ("openrouter_decision", OPENROUTER, "google/gemini-decision-2", "google/gemini-decision-2-20261215"),
    # Admitted by model on routes the corpus did not run: the same model acted alike on every pair of routes.
    ("opencode_decision", DECISION_OPENCODE_BASE_URL, "gemini-decision-2", "gemini-decision-2"),
    ("openrouter_decision", OPENROUTER, "google/gemini-decision-2", "google/gemini-decision-2-20270301"),
    # Earlier models keep their own scope on new routes.
    ("openrouter_decision", OPENROUTER, "google/gemini-decision-1", "google/gemini-decision-1-20261111"),
    ("openrouter_decision", OPENROUTER, "cloudflare/clef-flash", "cloudflare/clef-flash-20261020"),
    # Perplexity's Decider under the vendor path each host gives it; an answer may name no path at all.
    ("openrouter_decision", OPENROUTER, "perplexity/pplx-decider-v1.3", "perplexity/pplx-decider-v1.3"),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, "perplexity-ai/pplx-decider-v1.3", "perplexity-ai/pplx-decider-v1.3"),
    ("openrouter_decision", OPENROUTER, "google/gemini-decision-2", "gemini-decision-2"),
]
FIRST_MESSAGES_ONLY = [
    ("typesafe", DECISION_TYPESAFE_BASE_URL, "jev-1.16.0", "jev-1.16.0"),
    ("openrouter_decision", OPENROUTER, "typesafe/jev-1.16", "typesafe/jev-1.16-20261216"),
    ("liquid_decision", DECISION_LIQUID_BASE_URL, "d1.3", "d1.3"),
    ("openrouter_decision", OPENROUTER, "liquid/d1.3", "liquid/d1.3-20261210"),
    ("cloudflare_decision", DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT), "clef-2", "clef-2"),
    ("opencode_decision", DECISION_OPENCODE_BASE_URL, "jev-1.14", "jev-1.14"),
    ("openrouter_decision", OPENROUTER, "cloudflare/clef-2", "cloudflare/clef-2-20261211"),
    ("openrouter_decision", OPENROUTER, "typesafe/jev-1.14", "typesafe/jev-1.14-20261014"),
    ("typesafe", DECISION_TYPESAFE_BASE_URL, "jev-1.14.0", "jev-1.14.0"),
    ("openrouter_decision", OPENROUTER, "microsoft/microsoft-decision-1", "microsoft/microsoft-decision-1-20261118"),
]
# Models the corpus did not qualify, free variants, moving aliases and addresses outside the official ones.
OBSERVE_ONLY = [
    ("cloudflare_decision", DECISION_CLOUDFLARE_BASE_URL.format(account_id=ACCOUNT), "clef-omni"),
    ("openrouter_decision", OPENROUTER, "~google/gemini-decision-latest"),
    ("openrouter_decision", OPENROUTER, "nvidia/nemotron-3.5-decision-8b:free"),
    ("perplexity_decision", "https://elsewhere.test/v1", "pplx-decider-v1.3"),
    ("perplexity_decision", DECISION_PERPLEXITY_BASE_URL, "pplx-decider-flash-v1.3"),
    ("openrouter_decision", OPENROUTER, "perplexity/pplx-decider-v1.3:free"),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, "nvidia/nemotron-3.5-decision-8b"),
    ("liquid_decision", DECISION_LIQUID_BASE_URL, "d1.3-ultra"),
    # An admitted name under a vendor path that does not serve it, or under none where ids carry one.
    ("openrouter_decision", OPENROUTER, "upstart/gemini-decision-2"),
    ("openrouter_decision", OPENROUTER, "gemini-decision-2"),
    ("openrouter_decision", OPENROUTER, "perplexity/jev-1.16"),
    ("openrouter_decision", OPENROUTER, "google/extra/gemini-decision-2"),
    ("openrouter_decision", OPENROUTER, "Google/gemini-decision-2"),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, "nvidia/pplx-decider-v1.3"),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, "pplx-decider-v1.3"),
    # A path where the vendor is the host is no id that vendor serves.
    ("typesafe", DECISION_TYPESAFE_BASE_URL, "upstart/jev-1.16.0"),
    ("perplexity_decision", DECISION_PERPLEXITY_BASE_URL, "perplexity/pplx-decider-v1.3"),
]


@pytest.mark.parametrize("kind,base_url,model,answers", FULLY_ADMITTED)
def test_a_fully_admitted_route_acts_everywhere_but_only_as_the_model_measured(kind, base_url, model, answers):
    cfg = llm_accounts.ProviderConfig(kind, model, base_url, "k")
    for name, registry in ALL_REGISTRIES.items():
        assert revision_admitted(registry, cfg, answers), name
        # Another model never acts in its place.
        assert not revision_admitted(registry, cfg, answers + "-next"), name
        assert not revision_admitted(registry, cfg, "jev-1.13.0"), name
    assert sequential_revision_admitted(cfg, answers, answers)
    assert batch_execution_eligible(cfg, "en")


@pytest.mark.parametrize("kind,base_url,model,answers", FIRST_MESSAGES_ONLY)
def test_a_first_message_route_acts_only_in_sequential_routing(kind, base_url, model, answers):
    """It passed must-not-act follow-ups, so follow-up, joint and numeric registries leave it out."""
    cfg = llm_accounts.ProviderConfig(kind, model, base_url, "k")
    assert sequential_revision_admitted(cfg, answers, answers)
    assert not sequential_revision_admitted(cfg, answers + "-next", answers + "-next")
    for name, registry in ALL_REGISTRIES.items():
        if name != "sequential":
            assert decision_key(cfg) not in registry, name
    assert not batch_execution_eligible(cfg, "en")


@pytest.mark.parametrize("kind,base_url,model", OBSERVE_ONLY)
def test_routes_the_corpus_did_not_qualify_only_observe(kind, base_url, model):
    """No execution registry names a route that has not run the inert corpora, even answering as itself."""
    cfg = llm_accounts.ProviderConfig(kind, model, base_url, "k")
    for registry in ALL_REGISTRIES.values():
        assert decision_key(cfg) not in registry
        assert not revision_admitted(registry, cfg, model)
    assert not sequential_revision_admitted(cfg, model, model)
    assert not batch_execution_eligible(cfg, "en")


@pytest.mark.parametrize("kind,base_url,exact", [
    ("perplexity_decision", DECISION_PERPLEXITY_BASE_URL, True),
    ("liquid_decision", DECISION_LIQUID_BASE_URL, True),
    ("nvidia_decision", DECISION_NVIDIA_BASE_URL, True),
    # Every model it serves that may act documents 255, and joint requests already send that many.
    ("openrouter_decision", DECISION_OPENROUTER_BASE_URL, True),
])
def test_the_255_choice_format_holds_only_where_the_vendor_documents_it(kind, base_url, exact):
    cfg = llm_accounts.ProviderConfig(kind, "m", base_url, "k")
    assert DecisionProvider(cfg, "systemone").supports_exact_percentages() is exact
    assert not DecisionProvider(llm_accounts.ProviderConfig(kind, "m", "https://elsewhere.test/v1", "k"),
                                "systemone").supports_exact_percentages()


@pytest.mark.asyncio
async def test_an_openrouter_target_step_reads_no_model_list():
    """The choice limit is the documented 255, so no device step downloads the whole catalog first."""
    class _NoRequests:
        def request(self, *args, **kwargs):
            raise AssertionError("no request may be sent")
        get = post = request
    cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2", DECISION_OPENROUTER_BASE_URL, "or-k")
    assert await DecisionProvider(cfg, "systemone").target_choice_limit(_NoRequests(), 1000) == 255


@pytest.mark.parametrize("kind,model", [("nvidia_decision", "nvidia/nemotron-3.5-decision-8b")])
async def test_adding_a_keyless_list_account_lists_then_asks_one_decision(kind, model, hass):
    """Its list answers without a key, so Add asks one small decision before it stores the account."""
    body = {"kind": kind, "api_key": "a-key", "model": model}

    async def add(answer):
        store = llm_accounts.AgentCliStore(AsyncMock())
        view = agent_chat_views.PhoenixAgentCliProvidersView()
        view.hass = hass
        with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=store)), \
                patch.object(DecisionProvider, "list_models", AsyncMock(return_value=[model])), \
                patch.object(DecisionProvider, "request_evaluation", answer):
            response = await view.post(make_admin_request(body=json.dumps(body).encode()))
        return response, store

    refused = AsyncMock(side_effect=DecisionError("authentication"))
    response, store = await add(refused)
    assert response.status == 400 and refused.await_count == 1 and not store.list_instances()
    accepted = AsyncMock(return_value={"answers": {}})
    response, store = await add(accepted)
    assert response.status == 201 and len(store.list_instances()) == 1


async def test_a_key_openrouter_refuses_fails_setup(socket_enabled):
    """A rejected key at the key endpoint fails setup as a rejected key, with no decision sent."""
    app = web.Application()
    listed: list[dict] = []
    app.router.add_get(*await _serve_models("/api/v1/models", {"data": [{"id": "liquid/d1.3"}]}, listed))

    async def refused(request: web.Request) -> web.Response:
        return web.json_response({"error": {"code": 401, "message": "User not found."}}, status=401)
    app.router.add_get("/api/v1/key", refused)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "liquid/d1.3", str(server.make_url("/api/v1")), "bad")
        ok, reason = await DecisionProvider(cfg, "systemone").validate(session)
    assert ok is False and reason.key == "providerKeyRejected"


async def test_openrouter_target_capacity_reads_its_own_model_by_id(socket_enabled):
    """The device step finds the account's model in OpenRouter's list by id, not by its display name."""
    app = web.Application()
    listed: list[dict] = []
    app.router.add_get(*await _serve_models("/api/v1/models", {"data": [
        {"id": "liquid/d1.3", "name": "Liquid: d1.3", "x_max_choice_options": 255}]}, listed))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "liquid/d1.3", str(server.make_url("/api/v1")), "or-k")
        assert await DecisionProvider(cfg, "systemone").target_choice_limit(session, 1000) == 255


@pytest.mark.parametrize("model,bar", [
    ("gemini-decision-2", 0.85), ("google/gemini-decision-2", 0.85), ("d1.3", 0.85), ("liquid/d1.3", 0.85),
    ("clef-2", 0.80), ("cloudflare/clef-2", 0.80), ("pplx-decider-v1.3", 0.90),
    ("perplexity-ai/pplx-decider-v1.3", 0.90), ("perplexity/pplx-decider-v1.3:free", 0.90),
    ("clef:latest", 0.90), ("typesafe/jev-1.16", 0.90),
    ("pplx-decider-flash-v1.3", None), ("~google/gemini-decision-latest", None), ("upstage/solar-decide", None),
    ("", None), (None, None),
])
def test_a_measured_model_has_the_same_default_bar_on_every_provider(model, bar):
    from custom_components.phoenix_mcp.routing.decision_types import model_threshold
    assert model_threshold(model) == bar


def test_an_account_bar_is_its_own_then_its_models_then_the_general_default():
    """The operator's bar wins; an unset one follows the model, and an unmeasured model is marked untested."""
    from custom_components.phoenix_mcp.llm.accounts import decision_threshold, decision_threshold_source
    measured = {"kind": "openrouter_decision", "model": "google/gemini-decision-2"}
    assert (decision_threshold(measured), decision_threshold_source(measured)) == (0.85, "tested")
    unmeasured = {"kind": "openrouter_decision", "model": "upstage/solar-decide"}
    assert (decision_threshold(unmeasured), decision_threshold_source(unmeasured)) == (0.90, "untested")
    for chosen in (0.95, 0.7, 1):
        stored = {**measured, "decision_threshold": chosen}
        assert (decision_threshold(stored), decision_threshold_source(stored)) == (chosen, "set")
    # A stored value out of bounds is no choice: the model's bar applies.
    for broken in (1.5, 0.2, True, "0.8"):
        assert decision_threshold({**measured, "decision_threshold": broken}) == 0.85


async def test_the_account_list_and_resolved_config_carry_the_models_bar():
    store = llm_accounts.AgentCliStore(AsyncMock())
    account = await store.add("liquid_decision", {"api_key": "k", "model": "d1.3"})
    row = next(item for item in store.list_instances() if item["id"] == account)
    assert (row["decision_threshold"], row["decision_threshold_source"]) == (0.85, "tested")
    assert store.resolve(account, purpose="decision").decision_threshold == 0.85
    # A model change moves an unset bar with it.
    await store.set_model(account, "d1.3-ultra")
    row = next(item for item in store.list_instances() if item["id"] == account)
    assert (row["decision_threshold"], row["decision_threshold_source"]) == (0.90, "untested")
    await store.set_decision_threshold(account, 0.8)
    assert store.resolve(account, purpose="decision").decision_threshold == 0.8
    # Clearing it returns the account to its model's bar.
    await store.set_model(account, "d1.3")
    await store.set_decision_threshold(account, None)
    row = next(item for item in store.list_instances() if item["id"] == account)
    assert (row["decision_threshold"], row["decision_threshold_source"]) == (0.85, "tested")


def test_every_admitted_name_names_the_vendor_paths_that_serve_it():
    """A name admitted without a vendor path would only observe on the hosts whose ids carry one."""
    assert set(DECISION_MODEL_VENDOR_PATHS) == DECISION_FULL_MODELS | DECISION_FIRST_MESSAGE_MODELS


@pytest.mark.parametrize("model,answers", [
    ("google/gemini-decision-2", "upstart/gemini-decision-2-20261215"),
    ("google/gemini-decision-2", "google/extra/gemini-decision-2"),
    ("typesafe/jev-1.16", "perplexity/jev-1.16-20261216"),
])
def test_an_answer_from_another_vendor_under_an_admitted_name_never_acts(model, answers):
    """The configured slug may be served, but the answer names a vendor path that does not serve the model."""
    cfg = llm_accounts.ProviderConfig("openrouter_decision", model, DECISION_OPENROUTER_BASE_URL, "k")
    for name, registry in ALL_REGISTRIES.items():
        assert not revision_admitted(registry, cfg, answers), name
    assert not sequential_revision_admitted(cfg, answers, answers)


async def test_liquid_offers_no_deprecated_model(socket_enabled):
    """Liquid's list may still name its deprecated models; only current ones and aliases are offered."""
    app = web.Application()
    app.router.add_get(*await _serve_models("/decisions/v1/models", {"models": [
        {"name": "d1"}, {"name": "d1.1"}, {"name": "d1-ultra"}, {"name": "d1.3"}, {"name": "d1.3-ultra"},
        {"name": "d1:latest"}]}, []))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        provider = DecisionProvider(cfg, "systemone")
        assert await provider.list_models(session) == ["d1.3", "d1.3-ultra", "d1:latest"]
        assert provider.selectable(await provider.list_models(session)) == ["d1.3", "d1.3-ultra", "d1:latest"]
    assert DECISION_LIQUID_DEPRECATED_MODELS == {"d1", "d1.1", "d1-ultra"}


@pytest.mark.parametrize("status,body,expected", [
    (422, {"error": {"message": "Question 'route' has 70000 input tokens; the limit is 65536.",
                     "type": "invalid_request_error", "param": "questions.route", "code": None}},
     "provider_context_limit"),
    (422, {"error": {"message": "Invalid request.", "type": "invalid_request_error",
                     "param": "questions.route.max_tokens", "code": None}}, "provider_context_limit"),
    (422, {"error": {"message": "Question text exceeds 250000 bytes.", "type": "invalid_request_error",
                     "param": None, "code": None}}, "provider_context_limit"),
    # Its other validation failures, a missing model and a body that is not its envelope stay failures.
    (422, {"error": {"message": "Unsupported question type 'box'.", "type": "invalid_request_error",
                     "param": "questions.route.type", "code": None}}, "http_error"),
    (422, {"error": "Question has too many input tokens."}, "http_error"),
    (422, {"detail": "token limit"}, "http_error"),
    (404, {"error": {"message": "The model `d1` does not exist.", "type": "not_found_error",
                     "param": "model", "code": None}}, "http_error"),
    (404, {"error": {"message": "Request exceeds the token limit.", "param": None}}, "http_error"),
])
async def test_liquid_limit_refusal_reads_as_a_context_limit(status, body, expected, socket_enabled):
    async def handler(request):
        return web.json_response(body, status=status)
    app = web.Application()
    app.router.add_post("/decisions/v1/systemone", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        with pytest.raises(DecisionError, match="^" + expected + "$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


async def test_a_liquid_limit_refusal_that_is_not_json_stays_a_failure(socket_enabled):
    async def handler(request):
        return web.Response(text="token limit", status=422)
    app = web.Application()
    app.router.add_post("/decisions/v1/systemone", handler)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        with pytest.raises(DecisionError, match="^http_error$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


def test_nvidia_request_sends_every_description_and_instruction_as_text():
    body = nvidia_request({"model": "m", "state": {"utterance": "x"}, "questions": {
        "target": {"type": "choice", "instructions": "Pick.", "criteria": {"t0": None, "none": "No match."}},
        "level": {"type": "score", "instructions": None, "criteria": ["low", None]},
        "yes": {"type": "noul", "instructions": "Is it?"},
    }})
    assert body["state"] == '{"utterance":"x"}'
    assert body["questions"]["target"]["criteria"] == {"t0": "", "none": "No match."}
    assert body["questions"]["level"] == {"type": "score", "instructions": "", "criteria": ["low", ""]}
    assert body["questions"]["yes"] == {"type": "noul", "instructions": "Is it?"}


def _none_answers(request_body: dict) -> dict:
    """Decline every question of a request, with its full distribution, as one model would."""
    answers = {}
    for name, spec in request_body["questions"].items():
        keys = list(spec["criteria"])
        selected = "none" if "none" in keys else keys[0]
        answers[name] = {"type": "choice", "choice": selected, "confidence": 1,
                         "probabilities": {key: float(key == selected) for key in keys}}
    return {"model": "perplexity-ai/pplx-decider-v1.3", "answers": answers}


@pytest.mark.parametrize("kind,path,base", [
    ("nvidia_decision", "/v1/systemone", "/v1"),
    ("typesafe", "/v1/systemone", "/v1"),
])
async def test_a_large_catalog_reaches_nvidia_with_no_null_description(kind, path, base, socket_enabled):
    """Choices beyond the descriptor limit carry no description; NVIDIA's schema takes only text for one.

    Every other System One endpoint keeps the shorter null form.
    """
    seen: list[dict] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append(await request.json())
        return web.json_response(_none_answers(seen[-1]))
    app = web.Application()
    app.router.add_post(path, handler)
    # A local address is no official endpoint, so the device step reads its capacity from the list.
    app.router.add_get(*await _serve_models(base + "/models", {"data": [
        {"id": "perplexity-ai/pplx-decider-v1.3", "x_max_choice_options": 255}]}, []))
    targets = {f"t{index}": {"name": f"Lamp {index}", "eligible_categories": ["light_on"]}
               for index in range(DECISION_MAX_TARGETS + 5)}
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig(kind, "perplexity-ai/pplx-decider-v1.3", str(server.make_url(base)), "k")
        answer = await DecisionProvider(cfg, "systemone").select_target(session, "Turn on the lamp", "light_on",
                                                                        targets, 1000)
    assert answer["choice"] == "none"
    descriptions = [text for spec in seen[0]["questions"].values() for text in spec["criteria"].values()]
    assert len(descriptions) == DECISION_MAX_TARGETS + 6
    if kind == "nvidia_decision":
        assert all(isinstance(text, str) for text in descriptions) and descriptions.count("") == DECISION_MAX_TARGETS + 5
    else:
        assert descriptions.count(None) == DECISION_MAX_TARGETS + 5


@pytest.mark.parametrize("answer", [
    {"type": "choice", "choice": "light_on", "confidence": 0.95},
    {"type": "choice", "choice": "light_on", "confidence": 0.95, "probabilities": None},
    {"type": "score", "score": 1, "confidence": 0.9},
])
async def test_an_openrouter_answer_without_probabilities_is_no_confident_answer(answer, socket_enabled):
    """OpenRouter's choice and score answers may omit their distribution, which leaves nothing to judge."""
    body = _answer("google/gemini-decision-2-20261215")
    body["answers"]["route"] = answer
    app, _ = await _serve("/api/v1/decisions", lambda _: body)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2",
                                          str(server.make_url("/api/v1")), "or-k")
        with pytest.raises(DecisionError, match="^low_probability$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


async def test_another_provider_without_probabilities_is_still_an_unreadable_answer(socket_enabled):
    body = _answer("liquid/d1.3")
    del body["answers"]["route"]["probabilities"]
    app, _ = await _serve("/decisions/v1/systemone", lambda _: body)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "systemone").classify(session, "Turn on the lamp", 1000)


async def test_openrouter_offers_no_model_past_its_expiration_date(socket_enabled):
    """OpenRouter removes a model on its expiration date, so a row due by today is not offered."""
    app = web.Application()
    app.router.add_get(*await _serve_models("/api/v1/models", {"data": [
        {"id": "perplexity/pplx-decider-flash-v1.2", "expiration_date": "2026-12-28"},
        {"id": "nace-ai/drex-max", "expiration_date": "2026-12-19"},
        {"id": "vendor/gone", "expiration_date": "2026-12-18"},
        {"id": "vendor/late", "expiration_date": "2026-12-19T00:30:00+02:00"},
        {"id": "vendor/next", "expiration_date": "2026-12-19T00:30:00-02:00"},
        {"id": "google/gemini-decision-2", "expiration_date": None},
        {"id": "liquid/d1.3"},
        {"id": "vendor/unreadable", "expiration_date": "soon"},
        {"id": "vendor/odd", "expiration_date": 20261201},
    ]}, []))
    now = datetime(2026, 12, 18, 23, 0, tzinfo=UTC)
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("openrouter_decision", "google/gemini-decision-2",
                                          str(server.make_url("/api/v1")), "or-k")
        with patch.object(decision_provider_module, "utcnow", return_value=now):
            listed = await DecisionProvider(cfg, "systemone").list_models(session)
    assert listed == ["google/gemini-decision-2", "liquid/d1.3", "nace-ai/drex-max",
                      "perplexity/pplx-decider-flash-v1.2", "vendor/next", "vendor/odd", "vendor/unreadable"]


async def test_an_expiration_date_on_another_provider_is_not_read(socket_enabled):
    app = web.Application()
    app.router.add_get(*await _serve_models("/decisions/v1/models", {"models": [
        {"name": "d1.3", "expiration_date": "2000-01-01"}]}, []))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("liquid_decision", "d1.3", str(server.make_url("/decisions/v1")), "lk")
        assert await DecisionProvider(cfg, "systemone").list_models(session) == ["d1.3"]


@pytest.mark.parametrize("names,renamed", [
    (["route", "target_2", "t0", "act-now", "a" * 64], {}),
    (["Is it raining?", "delivered"], {"Is it raining?": "q0", "delivered": "q1"}),
    (["delivered", "q0", "regnet_es"], {}),
    (["q1", "q0", "Paket da?"], {"q1": "q0", "q0": "q1", "Paket da?": "q2"}),
    (["a" * 65], {"a" * 65: "q0"}),
    (["\u5305\u88f9"], {"\u5305\u88f9": "q0"}),
    (["route\n"], {"route\n": "q0"}),
])
def test_google_is_sent_question_names_only_in_its_own_form(names, renamed):
    assert gemini_wire_names(names) == renamed


def _gemini_answer(request_body: dict) -> dict:
    """Answer each question by the name sent, as Google does, with no model named."""
    answers = {}
    for name, spec in request_body["questions"].items():
        if spec["type"] == "noul":
            answers[name] = {"type": "noul", "noul": 0.8}
        else:
            keys = list(spec["criteria"])
            answers[name] = {"type": "choice", "choice": keys[0], "confidence": 1,
                             "probabilities": {key: float(key == keys[0]) for key in keys}}
    return {"answers": answers}


async def test_google_answers_a_renamed_question_under_its_callers_name(socket_enabled):
    """Home Assistant takes any question name; Google takes letters, digits, `_` and `-` up to 64."""
    app, seen = await _serve("/v1beta/decisions", lambda request: _gemini_answer(seen[-1]["body"]))
    questions = {"Is it raining?": {"type": "noul", "instructions": "Is it raining?"},
                 "Welche T\u00fcr?": {"type": "choice", "instructions": "Which door?",
                                     "criteria": {"front": "The front door.", "back": "The back door."}}}
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-2", str(server.make_url("/v1beta")), "k")
        body = await DecisionProvider(cfg, "gemini_decisions").request_evaluation(session, {"rain": True}, questions, 1000)
    assert set(seen[0]["body"]["questions"]) == {"q0", "q1"}
    assert seen[0]["body"]["questions"]["q1"]["criteria"] == {"front": "The front door.", "back": "The back door."}
    assert set(body["answers"]) == set(questions) and body["answers"]["Is it raining?"]["noul"] == 0.8


async def test_google_names_in_its_own_form_reach_it_unchanged(socket_enabled):
    app, seen = await _serve("/v1beta/decisions", lambda request: _gemini_answer(seen[-1]["body"]))
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-2", str(server.make_url("/v1beta")), "k")
        body = await DecisionProvider(cfg, "gemini_decisions").request_evaluation(
            session, "s", {"q1": {"type": "noul", "instructions": "Yes?"}}, 1000)
    assert set(seen[0]["body"]["questions"]) == {"q1"} and set(body["answers"]) == {"q1"}


@pytest.mark.parametrize("answered", [
    {"q0": {"type": "noul", "noul": 0.8}},
    {"q0": {"type": "noul", "noul": 0.8}, "q1": {"type": "noul", "noul": 0.8}, "q2": {"type": "noul", "noul": 0.8}},
    {"Is it raining?": {"type": "noul", "noul": 0.8}, "q1": {"type": "noul", "noul": 0.8}},
    {"q0": {"type": "noul", "noul": 0.8}, "Is it raining?": {"type": "noul", "noul": 0.8}},
])
async def test_a_renamed_question_must_be_answered_under_each_name_sent(answered, socket_enabled):
    app, _ = await _serve("/v1beta/decisions", lambda _: {"answers": answered})
    questions = {"Is it raining?": {"type": "noul", "instructions": "Rain?"},
                 "Is it windy?": {"type": "noul", "instructions": "Wind?"}}
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-2", str(server.make_url("/v1beta")), "k")
        with pytest.raises(DecisionError, match="^malformed$"):
            await DecisionProvider(cfg, "gemini_decisions").request_evaluation(session, "s", questions, 1000)


@pytest.mark.parametrize("key", ["o" * 129, "\U0001f600" * 129, "\u5305" * 128 + "x"])
async def test_an_option_key_past_googles_limits_is_refused_before_the_request_is_spent(key):
    """Google takes option keys of 1 to 128 characters and up to 512 bytes; nothing is reserved or sent."""
    class _NoRequests:
        def request(self, *args, **kwargs):
            raise AssertionError("no request may be sent")
        get = post = request
    reserved: list[int] = []

    async def reserve(limit: int) -> None:
        reserved.append(limit)
    cfg = llm_accounts.ProviderConfig("gemini_decision", "gemini-decision-2", DECISION_GEMINI_BASE_URL, "k")
    provider = DecisionProvider(cfg, "gemini_decisions", request_budget=SimpleNamespace(reserve=reserve), request_limit=5)
    questions = {"pick": {"type": "choice", "instructions": "Pick.", "criteria": {key: "Long.", "short": "Short."}}}
    with pytest.raises(DecisionError, match="^evaluation_too_large$"):
        await provider.request_evaluation(_NoRequests(), "s", questions, 1000)
    assert reserved == []


@pytest.mark.parametrize("kind,base", [("gemini_decision", "/v1beta"), ("typesafe", "/v1")])
async def test_an_option_key_at_googles_limits_is_sent(kind, base, socket_enabled):
    """128 characters of up to four bytes each fit Google; every other provider keeps its own limits."""
    key = "\u5305" * 128
    path = base + ("/decisions" if kind == "gemini_decision" else "/systemone")
    app, seen = await _serve(path, lambda request: {**_gemini_answer(seen[-1]["body"]), "model": "m"})
    questions = {"pick": {"type": "choice", "instructions": "Pick.", "criteria": {key: "Long.", "short": "Short."}}}
    if kind == "typesafe":
        questions["pick"]["criteria"]["o" * 300] = "Longer."
    async with TestServer(app) as server, ClientSession() as session:
        cfg = llm_accounts.ProviderConfig(kind, "gemini-decision-2", str(server.make_url(base)), "k")
        protocol = "gemini_decisions" if kind == "gemini_decision" else "systemone"
        body = await DecisionProvider(cfg, protocol).request_evaluation(session, "s", questions, 1000)
    assert body["answers"]["pick"]["choice"] == key and len(seen) == 1
