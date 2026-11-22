"""The Health scan summary: what the model is sent, when the call is skipped, and how it is made.

The payload must never carry entity IDs, evidence, log text or MESA Prohibited findings, and the
request is skipped whole rather than cut when it is too large. The call is tool-free and leaves out
the headless turn's closing note about device commands.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.health import summary


def _finding(ref: str, **over: object) -> dict:
    base = {"ref": ref, "section": "devices", "severity": "medium", "problem": "device_offline",
            "object_id": f"sensor.secret_{ref}", "name": f"Device {ref}", "params": {"hours": 30},
            "evidence": {"samples": ["token=abc"]}, "fix": None, "agent_hidden": False}
    return base | over


def test_the_payload_keeps_only_what_ranking_needs():
    """Names with emails replaced, grouped ages and safe params; never ids, evidence or hidden findings."""
    scan = {"findings": [
        _finding("a", severity="low", name="Phone of me@example.com"),
        _finding("b", severity="high", params={"hours": 30, "entity_id": "lock.front", "days": 3}),
        _finding("c", severity="high", name="Prohibited lock", agent_hidden=True),
    ]}
    payload = summary.summary_payload(scan)
    text = json.dumps(payload)
    assert payload["counts"] == {"high": 1, "low": 1} and payload["total"] == 2
    assert [row["severity"] for row in payload["findings"]] == ["high", "low"]
    assert payload["findings"][0]["params"] == {"days": 3, "age": "1 to 7 days"}
    assert "[email]" in text and "example.com" not in text
    for leaked in ("sensor.secret", "lock.front", "token=abc", "Prohibited lock", "evidence", "object_id"):
        assert leaked not in text


async def test_the_call_is_tool_free_and_skipped_without_a_model_or_when_too_large(hass: HomeAssistant):
    store = MagicMock()
    turn = AsyncMock(return_value=SimpleNamespace(text="First.\n\nSecond."))
    scan = {"findings": [_finding("a")]}
    with patch.object(summary, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(summary, "build_provider", MagicMock()), \
            patch.object(summary, "_headless_call_seconds", return_value=30), \
            patch.object(summary, "_run_headless_turn", turn):
        store.resolve.return_value = None
        assert await summary.summarize(hass, MagicMock(), MagicMock(), "acct", None, scan) is None
        store.resolve.return_value = SimpleNamespace(model="m1")
        result = await summary.summarize(hass, MagicMock(), MagicMock(), "acct", None, scan)
        assert result == {"text": "First.\n\nSecond.", "sent": summary.summary_payload(scan), "model": "m1"}
        kwargs = turn.await_args.kwargs
        assert (kwargs["response_only"], kwargs["closing_note"], kwargs["max_iterations"]) == (True, False, 1)
        assert "blank line" in kwargs["system"]
        turn.reset_mock()
        with patch.object(summary, "MAX_SUMMARY_CHARS", 10):
            assert await summary.summarize(hass, MagicMock(), MagicMock(), "acct", None, scan) is None
        turn.assert_not_awaited()
