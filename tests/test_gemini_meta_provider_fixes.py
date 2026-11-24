"""Gemini and Meta answers Phoenix reads the way each provider documents them."""

from __future__ import annotations

import json
from datetime import timedelta

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.llm.accounts import _with_learned
from custom_components.phoenix_mcp.llm.base import _http_failure, _refused_option, _ProviderResponseError
from custom_components.phoenix_mcp.llm.probes import _distinct_levels
from custom_components.phoenix_mcp.llm.provider_openai import (
    _FINISH_ALIASES, _chunk_choice, _filter_meta_models, _gemini_routed_capabilities,
)
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.provider_constants import GEMINI_ROUTED_MODELS


def test_routed_gemini_ids_are_marked_from_their_start_date() -> None:
    models = ["gemini-3.7-flash", "gemini-2.5-flash", "gemini-4-hydrogen"]
    before = _gemini_routed_capabilities(models, "2026-11-30")
    assert before == {"gemini-3.7-flash": {"deprecated": True, "routed_to": "gemini-3.8-flash"}}
    after = _gemini_routed_capabilities(models, "2026-12-01")
    assert after["gemini-2.5-flash"] == {"deprecated": True, "routed_to": "gemini-3.5-flash-lite"}
    assert "gemini-4-hydrogen" not in after
    # Every successor is a plain id, never itself routed.
    assert not {target for target, _ in GEMINI_ROUTED_MODELS.values()} & set(GEMINI_ROUTED_MODELS)


@pytest.mark.parametrize(("message", "learned"), [
    # Google names the level it refused: only that level goes.
    ("Thinking level MINIMAL is not supported for this model. Please retry with other thinking level.",
     "effort_level:minimal"),
    ("reasoning_effort 'minimal' is not supported by this model", "effort_level:minimal"),
    # A refusal of the field itself still removes the control.
    ("reasoning_effort is not supported for this model", "reasoning_effort"),
    ("Unknown parameter: foo", None),
])
def test_a_refused_level_is_learned_on_its_own(message, learned) -> None:
    assert _refused_option(400, message, {"reasoning_effort": "minimal", "messages": []}) == learned


def test_a_learned_level_refusal_removes_only_that_level() -> None:
    now = utcnow()
    inst = {"capabilities": {"m": {"tools": True}}, "learned": {"m": {
        "effort_level:minimal": now.isoformat(), "effort_level:xhigh": now.isoformat(),
        "effort_level:low": (now - timedelta(days=400)).isoformat()}}}
    caps = _with_learned(inst)["m"]
    assert sorted(caps["refused_levels"]) == ["minimal", "xhigh"]
    assert "thinking" not in caps and caps["tools"] is True


def _failure(kind: str, status: int, body: dict) -> dict:
    return _http_failure(kind, status, json.dumps(body), code="provider_rejected", retryable=False)


def test_gemini_mistyped_key_reads_as_a_key_problem() -> None:
    event = _failure("gemini", 400, {"error": {"code": 400, "message": "Please pass a valid API key.",
                                               "status": "INVALID_ARGUMENT"}})
    assert (event["code"], event["retryable"]) == ("auth", False)
    other = _failure("gemini", 400, {"error": {"code": 400, "message": "Invalid value at 'contents'."}})
    assert other["code"] == "provider_rejected"


def test_billing_not_configured_is_its_own_notice() -> None:
    event = _failure("meta", 402, {"error": {"code": "billing_not_configured", "message": "Set up billing."}})
    assert (event["code"], event["retryable"]) == ("billing_setup", False)
    spent = _failure("meta", 402, {"error": {"code": "insufficient_balance", "message": "No credit."}})
    assert spent["code"] == "quota"


def test_meta_context_overflow_reads_as_a_context_limit() -> None:
    event = _failure("meta", 400, {"error": {"message": "This request is too long: the model's context length "
                                                         "is only 1048576 tokens."}})
    assert event["code"] == "provider_context_limit"


def test_meta_function_call_finish_means_tool_calls() -> None:
    assert _FINISH_ALIASES["meta"] == {"function_call": "tool_calls"}


def test_a_terminal_error_frame_in_a_chat_stream_is_read_as_an_error() -> None:
    with pytest.raises(_ProviderResponseError) as caught:
        _chunk_choice({"type": "error", "code": "server_shutting_down", "message": "Restarting."})
    assert caught.value.code == "provider_transient"
    with pytest.raises(_ProviderResponseError) as malformed:
        _chunk_choice({"type": "chunk"})
    assert malformed.value.code == "provider_malformed"


def test_probed_gemini_4_levels_drop_minimal_which_runs_as_low() -> None:
    levels = ["minimal", "low", "medium", "high"]
    gemini4 = ProviderConfig(kind="gemini", model="gemini-4-neon", base_url="https://x", api_key="k")
    flash = ProviderConfig(kind="gemini", model="gemini-3.6-flash", base_url="https://x", api_key="k")
    assert _distinct_levels(gemini4, levels) == ["low", "medium", "high"]
    assert _distinct_levels(flash, levels) == levels


def test_meta_filter_never_offers_contributor_models() -> None:
    assert _filter_meta_models(["muse-nova-2.0-contributor"]) == []
