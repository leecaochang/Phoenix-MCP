"""The Tool Reference's reader copy must match the agent text it was written from.

The Guide shows a reader copy of a tool's description or parameter in place of
the text the agent receives. When that agent text changes, the copy may describe
the old behavior, so each English copy carries a stamp of the agent text behind
it (tests/tool_reader_stamp.py). The synthetic cases keep the audit honest: one
that classified nothing would leave the real check green.
"""

from __future__ import annotations

import warnings

import pytest

from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.edition_types import HAND_WRITTEN_REFUSED

from . import tool_reader_stamp as stamper


def test_reader_copy_matches_the_agent_text_it_was_written_from() -> None:
    """Any drift fails with the module's own report, naming the tool and parameter."""
    agent = stamper.agent_texts()
    if EDITION.hand_written_text:  # the copy serves both editions, so it is stamped from the core's sentence
        agent = {key: value.replace(EDITION.hand_written_text, HAND_WRITTEN_REFUSED) for key, value in agent.items()}
    text = stamper.report(stamper.audit(agent, stamper.reader_copy(), stamper.load_baseline()), agent)
    if text:
        pytest.fail(text)


def test_long_descriptions_without_a_reader_copy_are_listed() -> None:
    """Allowed, since the agent's text shows instead, but named so the gap stays visible."""
    names = stamper.missing()
    if names:
        warnings.warn(f"Tool Reference descriptions over {stamper.LONG_DESCRIPTION_WORDS} words with no reader copy: {', '.join(names)}", stacklevel=1)


def test_every_agent_text_is_walked() -> None:
    """The walk finds nested and item parameters, so their reader copy has a key to match."""
    reference = {"tools": [{"name": "t", "description": "Does t.", "inputSchema": {"type": "object", "properties": {
        "a": {"type": "string", "description": "A."},
        "rows": {"type": "array", "items": {"type": "object", "properties": {"kind": {"type": "string", "description": "Kind."}}}},
        "pick": {"oneOf": [{"type": "object", "properties": {"x": {"type": "string", "description": "X."}}}]},
        "bare": {"type": "string"},
    }}}]}
    assert stamper.agent_texts(reference) == {
        "description.t": "Does t.", "parameter.t.a": "A.", "parameter.t.rows.kind": "Kind.", "parameter.t.pick.x": "X.",
    }


def test_audit_reports_a_changed_agent_text() -> None:
    problems = stamper.audit(
        agent={"description.t": "Reads the history of one entity."},
        copy={"description.t": "Reads an entity's history."},
        stamped={"description.t": stamper.digest("Reads the history.")},
    )
    assert problems["stale"] == ["description.t"]


def test_audit_is_quiet_when_the_agent_text_is_unchanged() -> None:
    problems = stamper.audit(
        agent={"description.t": "Reads."}, copy={"description.t": "Reads it."}, stamped={"description.t": stamper.digest("Reads.")},
    )
    assert problems == {"stale": [], "unstamped": [], "unknown": [], "orphaned": []}


def test_audit_reports_copy_without_a_stamp_or_an_agent_text_and_stamps_without_copy() -> None:
    problems = stamper.audit(
        agent={"description.t": "Reads."},
        copy={"description.t": "Reads it.", "parameter.t.gone": "Gone."},
        stamped={"parameter.t.old": stamper.digest("Old.")},
    )
    assert problems["unstamped"] == ["description.t"]
    assert problems["unknown"] == ["parameter.t.gone"]
    assert problems["orphaned"] == ["parameter.t.old"]


def test_reader_copy_of_a_pro_tool_absent_from_this_build_is_set_aside() -> None:
    """The core build has no Pro agent text; the Pro build checks that copy. Any other tool still counts."""
    from custom_components.phoenix_mcp.edition_types import PRO_TOOLS

    pro_tool = sorted(PRO_TOOLS)[0]
    copy = {f"description.{pro_tool}": "Writes.", f"parameter.{pro_tool}.file": "The file.", "description.gone": "Gone."}
    problems = stamper.audit(agent={"description.t": "Reads."}, copy=copy, stamped={})
    assert problems["unknown"] == ["description.gone"]
    with_pro = stamper.audit(agent={f"description.{pro_tool}": "Writes it."}, copy=copy, stamped={})
    assert with_pro["unstamped"] == [f"description.{pro_tool}"]
    assert with_pro["unknown"] == ["description.gone", f"parameter.{pro_tool}.file"]


def test_a_tool_or_parameter_without_reader_copy_is_not_drift() -> None:
    problems = stamper.audit(agent={"description.t": "Reads.", "parameter.t.a": "A."}, copy={}, stamped={})
    assert problems == {"stale": [], "unstamped": [], "unknown": [], "orphaned": []}


def test_stamping_only_chosen_keys_leaves_other_stale_copies_stale(monkeypatch, tmp_path) -> None:
    """Reviewing one copy must not mark the others as reviewed."""
    import json

    agent = {"description.a": "New a.", "description.b": "New b."}
    copy = {"description.a": "A.", "description.b": "B."}
    old = {k: stamper.digest("Old.") for k in copy}
    monkeypatch.setattr(stamper, "BASELINE", tmp_path / "hashes.json")
    stamper.BASELINE.write_text(json.dumps({"stamps": old}), encoding="utf-8")
    monkeypatch.setattr(stamper, "agent_texts", lambda: agent)
    monkeypatch.setattr(stamper, "reader_copy", lambda: copy)
    assert stamper.stamp({"description.a"}) == 0
    assert stamper.audit(agent, copy, stamper.load_baseline())["stale"] == ["description.b"]
    assert stamper.stamp({"description.missing"}) == 1
