"""The Health scan summary: what the model is sent, when the call is skipped, and how it is made.

The payload must never carry entity IDs, evidence, log text or MESA Prohibited findings, and the
request is skipped whole rather than cut when it is too large. The call is tool-free and leaves out
the headless turn's closing note about device commands. The answer's items name rows by their ids
of this call, which become finding refs; an answer that is not that JSON keeps its text alone.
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


def test_ages_in_part_hours_keep_their_band():
    """Hours are fractional (40 minutes is 0.667); a whole-number check would drop every such age."""
    scan = {"findings": [_finding("a", params={"hours": 0.667}), _finding("b", params={"hours": 30.5}),
                         _finding("c", params={"hours": True})]}
    ages = {row["name"]: row["params"].get("age") for row in summary.summary_payload(scan)["findings"]}
    assert ages == {"Device a": "under a day", "Device b": "1 to 7 days", "Device c": None}


def test_an_age_older_than_the_history_reads_at_least_never_a_band():
    """A device down for months reads 14 days from a 14-day history; a band of 1 to 4 weeks would claim it is under a month."""
    scan = {"findings": [_finding("a", params={"hours": 336.0, "at_least": True}),
                         _finding("b", params={"days": 20, "at_least": True})]}
    params = {row["name"]: row["params"] for row in summary.summary_payload(scan)["findings"]}
    assert params == {"Device a": {"age": "at least 14 days"}, "Device b": {"days": 20, "at_least": True}}
    assert "at least" in summary.SUMMARY_SYSTEM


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
        data = MagicMock()
        data.health_store.verdicts = {}
        result = await summary.summarize(hass, data, MagicMock(), "acct", None, scan)
        # Not the JSON asked for: the text is kept as written, with no items.
        assert result == {"text": "First.\n\nSecond.", "sent": summary.summary_payload(scan), "model": "m1"}
        kwargs = turn.await_args.kwargs
        assert (kwargs["response_only"], kwargs["closing_note"], kwargs["max_iterations"]) == (True, False, 1)
        assert '"noteworthy"' in kwargs["system"] and "ESPHome" in kwargs["system"]
        turn.reset_mock()
        with patch.object(summary, "MAX_SUMMARY_CHARS", 10):
            assert await summary.summarize(hass, MagicMock(), MagicMock(), "acct", None, scan) is None
        turn.assert_not_awaited()


def test_each_row_has_an_id_that_leads_back_to_its_finding():
    """Rows go most severe first, numbered from f1; the ref map follows the same order and skips what the payload skips."""
    scan = {"findings": [
        _finding("a", severity="low"), _finding("b", severity="high"),
        _finding("c", severity="high", agent_hidden=True), _finding("d", severity="medium", triage={"verdict": "expected"}),
    ]}
    payload = summary.summary_payload(scan)
    assert [row["id"] for row in payload["findings"]] == ["f1", "f2"]
    assert summary.summary_refs(scan) == {"f1": "b", "f2": "a"}
    assert payload["probably_fine"] == 1


def test_an_answer_becomes_items_by_group_naming_findings_by_ref():
    """Unknown ids are dropped, each group keeps its most items, and an item needs text."""
    refs = {"f1": "ref-a", "f2": "ref-b"}
    answer = json.dumps({
        "high": [{"text": "Backups have failed since 22 Nov.", "ids": ["f1", "f9", "f1"]}],
        "medium": [{"text": "", "ids": ["f2"]}, {"text": "Devices drop out.", "ids": "f2"}],
        "noteworthy": [{"text": f"Step {n}.", "ids": ["f2"]} for n in range(8)],
    })
    items = summary.parse_summary("```json\n" + answer + "\n```", refs)
    assert items is not None
    assert items["high"] == [{"text": "Backups have failed since 22 Nov.", "refs": ["ref-a"]}]
    assert items["medium"] == [{"text": "Devices drop out.", "refs": []}]
    assert [item["text"] for item in items["noteworthy"]] == [f"Step {n}." for n in range(5)]
    assert summary.summary_text(items).split("\n\n")[0] == "Backups have failed since 22 Nov."
    assert summary.parse_summary("Plain prose.", refs) is None
    assert summary.parse_summary(json.dumps({"high": [], "medium": []}), refs) is None


async def test_a_structured_answer_is_kept_as_items_and_text(hass: HomeAssistant):
    store = MagicMock()
    store.resolve.return_value = SimpleNamespace(model="m1")
    answer = json.dumps({"high": [{"text": "Fix the lock.", "ids": ["f1"]}], "medium": [], "noteworthy": [{"text": "Check later.", "ids": []}]})
    turn = AsyncMock(return_value=SimpleNamespace(text=answer))
    scan = {"findings": [_finding("a", severity="high")]}
    data = MagicMock()
    data.health_store.verdicts = {}
    with patch.object(summary, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(summary, "build_provider", MagicMock()), \
            patch.object(summary, "_headless_call_seconds", return_value=30), \
            patch.object(summary, "_run_headless_turn", turn):
        result = await summary.summarize(hass, data, MagicMock(), "acct", None, scan)
    assert result is not None
    assert result["items"] == {"high": [{"text": "Fix the lock.", "refs": ["a"]}], "medium": [],
                               "noteworthy": [{"text": "Check later.", "refs": []}]}
    assert result["text"] == "Fix the lock.\n\nCheck later."
