"""A Health review on a local model server sends its calls one at a time.

Ollama and llama.cpp answer one request at a time by default. The review used to send all its
triage calls, and the control review beside them, together; every call after the first then sent
nothing while it waited its turn, the stream's silence bound ended it as provider_silent, and the
scan stopped with "The provider could not be reached". Hosted providers still get the calls
together.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.phoenix_mcp.agent_turn import TURN_OK, TURN_PROVIDER_ERROR
from custom_components.phoenix_mcp.health import model, translate, triage
from custom_components.phoenix_mcp.health.model import HealthModelError, review_calls


class _Server:
    """A model server. One at a time, a call that arrives while another runs gets no data and is
    ended by the silence bound, as a queued request on a real local server is."""

    def __init__(self, *, one_at_a_time: bool, answer: str = "{}") -> None:
        self.one_at_a_time, self.answer = one_at_a_time, answer
        self.running = self.most = self.calls = 0

    async def turn(self, *_args, **_kwargs):
        self.calls += 1
        if self.one_at_a_time and self.running:
            return SimpleNamespace(outcome=TURN_PROVIDER_ERROR, detail_code="provider_silent",
                                   detail="The provider sent nothing for 180s, so the request was stopped.", text="")
        self.running += 1
        self.most = max(self.most, self.running)
        try:
            await asyncio.sleep(0.02)
        finally:
            self.running -= 1
        if self.answer == "verdicts":
            sent = json.loads(_kwargs.get("seed") or "{}").get("findings", [])
            text = json.dumps({"verdicts": [{"id": row["id"], "verdict": "real"} for row in sent]})
        else:
            text = self.answer
        return SimpleNamespace(outcome=TURN_OK, detail_code="", text=text)


@pytest.mark.parametrize(("kind", "together"), [("ollama", False), ("local_openai", False), ("anthropic", True)])
async def test_review_calls_run_together_only_on_a_hosted_provider(kind, together):
    server = _Server(one_at_a_time=False)
    results = await review_calls(kind, [server.turn for _ in range(3)])
    assert len(results) == 3 and server.most == (3 if together else 1)


async def test_review_calls_keep_each_failure_in_its_place():
    async def ok():
        return "fine"

    async def bad():
        raise ValueError("no answer")

    for kind in ("ollama", "anthropic"):
        results = await review_calls(kind, [ok, bad, ok])
        assert results[0] == "fine" and isinstance(results[1], ValueError) and results[2] == "fine"


async def test_a_stopping_failure_ends_a_local_run_early():
    started: list[int] = []

    def call(index: int):
        async def run():
            started.append(index)
            raise HealthModelError("network")
        return run

    results = await review_calls("ollama", [call(i) for i in range(3)], stop_on=HealthModelError)
    assert started == [0] and len(results) == 1 and isinstance(results[0], HealthModelError)


def _finding(ref: str) -> dict:
    return {"ref": ref, "section": "devices", "severity": "medium", "problem": f"kind_{ref}",
            "object_kind": "device", "object_id": f"dev_{ref}", "name": f"Device {ref}", "params": {"hours": 30},
            "evidence": {}, "fix": None, "agent_hidden": False, "fingerprint": "fp"}


@pytest.mark.parametrize("kind", ["ollama", "anthropic"])
async def test_a_triage_of_several_calls_finishes_on_a_one_at_a_time_local_server(hass: HomeAssistant, kind):
    scan = {"findings": [_finding(f"r{index}") for index in range(3)]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f1")))
    # The local server serves one request at a time; the hosted one serves them together.
    server = _Server(one_at_a_time=kind == "ollama", answer="verdicts")
    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind=kind))
    data = SimpleNamespace(health_store=SimpleNamespace(verdicts={}))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + one + 5), \
            patch.object(triage, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(triage, "build_provider", return_value=SimpleNamespace(kind=kind)), \
            patch.object(triage, "_headless_call_seconds", return_value=30), \
            patch.object(triage, "_run_headless_turn", server.turn), \
            patch.object(model, "REVIEW_RETRY_SECONDS", 0):
        assert await triage.triage_with_model(hass, data, object(), "acct", None, scan, lambda _n: None)
    assert server.calls == 3 and server.most == (1 if kind == "ollama" else 3)
    assert all((finding.get("triage") or {}).get("verdict") == "real" for finding in scan["findings"])


async def test_the_old_way_stops_the_scan_on_a_one_at_a_time_server(hass: HomeAssistant):
    """Control: sent together, the same server and scan end with the error the operator saw."""
    scan = {"findings": [_finding(f"r{index}") for index in range(3)]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f1")))
    server = _Server(one_at_a_time=True, answer=json.dumps({"verdicts": []}))
    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind="anthropic"))
    data = SimpleNamespace(health_store=SimpleNamespace(verdicts={}))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + one + 5), \
            patch.object(triage, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(triage, "build_provider", return_value=SimpleNamespace(kind="anthropic")), \
            patch.object(triage, "_headless_call_seconds", return_value=30), \
            patch.object(triage, "_run_headless_turn", server.turn), \
            patch.object(model, "REVIEW_RETRY_SECONDS", 0), \
            pytest.raises(HealthModelError) as stopped:
        await triage.triage_with_model(hass, data, object(), "acct", None, scan, lambda _n: None)
    assert stopped.value.reason == "network" and "provider_silent" in stopped.value.detail


async def test_a_translation_on_a_local_server_sends_one_part_at_a_time(hass: HomeAssistant):
    server = _Server(one_at_a_time=True, answer="{}")
    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind="ollama"))
    scan = {"findings": [{**_finding(f"r{index}"), "triage": {"reason": f"Reason number {index}."}} for index in range(6)]}
    with patch.object(translate, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(translate, "build_provider", return_value=SimpleNamespace(kind="ollama")), \
            patch.object(translate, "_headless_call_seconds", return_value=30), \
            patch.object(translate, "_run_headless_turn", server.turn), \
            patch.object(translate, "TRANSLATE_PARTS", 3), \
            patch.object(model, "REVIEW_RETRY_SECONDS", 0):
        result = await translate.translate_scan(hass, SimpleNamespace(), object(), "acct", None, scan, "de")
    assert result is not None and server.calls >= 2 and server.most == 1
