"""A read that returns fewer rows than matched has to say so.

An agent cannot ask a follow-up question about data it does not know was
withheld. A clipped page that looks complete is worse than an error, because the
agent proceeds confidently on a partial world: fifty errors out of fifty reads as
a bounded problem, fifty out of five hundred does not. `get_logs` is the tool an
agent reaches for to ask whether anything is wrong with the instance, so it is
the worst place in the surface to be silent.

Two kinds of test here. The behavioural ones pin the actual field values for each
paginating MCP read. The AST guard covers tools nobody has written yet: it finds
every limit-slice in the package and requires the enclosing function to report
either `truncated`, a pre-slice `total`, or the cursor pair `has_more` plus
`next_cursor`, so a new paginating read cannot ship silent.
"""

from __future__ import annotations

import ast
import json
import pathlib
import pytest

from custom_components.phoenix_mcp.log_read import collect_log_entries
from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store
from tests.runtime_fixtures import make_mcp_data as _make_data, make_mcp_access_key as _make_access_key, prepare_mcp_hass

PACKAGE = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "phoenix_mcp"

_SKIP_DIRS = {"mesa_core"}

# Any of these satisfies the contract: a boolean the caller reports directly, a
# pre-slice count a caller can compare against what it returned, or the cursor
# pair. collect_log_entries reports the cursor pair (has_more, next_cursor), which
# is why "truncated" alone would be the wrong test.
_DIRECT_SIGNALS = {"truncated", "total"}
_CURSOR_SIGNALS = {"has_more", "next_cursor"}

# Functions whose limit-slice bounds the LENGTH OF ONE VALUE rather than the size
# of a result set. Nothing is withheld that a caller could have asked for, so
# there is no follow-up question a truncation flag would enable. Each entry needs
# a written reason; the point of the list is that adding one is a decision.
_NOT_PAGINATION = {
    # Bound what a damaged Health record may load: a storage cap at load time, never a
    # page of rows a caller reads.
    "health/store.py:_string_list",
    "health/store.py:_mapping",
    # Caps one update's release notes before they are sent to a decision model; the
    # length of one value, not a page of rows.
    "health/update_review.py:_release_notes",
    "health/update_review.py:notes_excerpt",
    # Shortens evidence values and a model's reason before triage sends or stores them;
    # the length of one value, not a page of rows. Whole findings left out by the
    # budget are counted in the report as unjudged.
    "health/triage.py:_scrub",
    "health/triage.py:_reason",
    # The same newest log buckets the Health scan's get_logs page holds, unscrubbed for the administrator's
    # panel copy; the scan reads the page through get_logs, which reports its own completion.
    "log_read.py:raw_log_messages",
    # Keeps the few areas a device's name suggests, as hints beside a tidy-up; it ranks
    # suggestions, not rows.
    "health/tidy.py:_area_hints",
    # Keeps the few closest registered trigger or condition keys as a "did you
    # mean" hint inside a validation message. It ranks suggestions, not rows.
    "authoring_validation.py:_closest_keys",
    # A background retention policy deletes resolved storage history. It returns
    # no caller page; approval-list pagination has its own completion contract.
    "approvals.py:async_prune_terminal_approvals",
    # Clips an over-long card name/description harvested from third-party card
    # code to a bound. The value is a string, not a page of rows.
    "card_catalog.py:_clean_str",
    # Bounds one diagnostic message or source excerpt, with an explicit ellipsis.
    # This is caller-visible string clipping, not pagination over result rows.
    "template_diagnostics.py:_bounded_text",
    # Cuts one string before redaction, dropping the word at the cut. The caller records
    # the omission; this is the length of one value, not a page of rows.
    "conversation_log.py:clip_text",
    # Takes the items one write removes. _cleared reports truncated and remaining_completed
    # for the batch it was handed.
    "tools/todo.py:_clear_completed",
}


async def _hass_with_logs(hass, data, count: int):
    """A real hass with Phoenix's data and `count` system-log entries."""
    await prepare_mcp_hass(hass, data, components=())
    entries = [
        make_log_entry(
            created=1_700_000_000 + i,
            pathname=f"/config/custom_components/light/file_{i}.py",
        )
        for i in range(count)
    ]
    await attach_log_store(hass, make_log_store(entries))
    return hass


async def _call_get_logs(hass, access_key, data, args: dict) -> dict:
    res, _m, _r, outcome = await _dispatch_mcp(
        "tools/call", 3, {"name": "get_logs", "arguments": args},
        access_key, hass, data, "127.0.0.1", base_url="http://h",
    )
    assert outcome == "allowed"
    return json.loads(res["result"]["content"][0]["text"])


class TestGetLogsReportsTruncation:
    @pytest.mark.asyncio
    async def test_clipped_page_is_flagged_and_counts_the_rest(self, hass):
        access_key, _ = _make_access_key(cap_log_read="allow")
        data = _make_data(access_key)
        await _hass_with_logs(hass, data, 10)
        body = await _call_get_logs(hass, access_key, data, {"limit": 3})
        assert body["count"] == 3
        assert body["matched_buckets"] == 10
        assert body["has_more"] is True
        assert body["next_cursor"]

    @pytest.mark.asyncio
    async def test_complete_page_is_not_flagged(self, hass):
        access_key, _ = _make_access_key(cap_log_read="allow")
        data = _make_data(access_key)
        await _hass_with_logs(hass, data, 3)
        body = await _call_get_logs(hass, access_key, data, {"limit": 10})
        assert body["count"] == 3
        assert body["matched_buckets"] == 3
        assert body["has_more"] is False
        assert body["next_cursor"] is None

    @pytest.mark.asyncio
    async def test_total_counts_after_filtering_not_before(self, hass):
        """`matched_buckets` counts matches after filtering, not before.

        Otherwise an agent that narrowed by integration would read the instance-wide
        count as its own result set and conclude it was missing rows.
        """
        access_key, _ = _make_access_key(cap_log_read="allow")
        data = _make_data(access_key)
        await prepare_mcp_hass(hass, data, components=())
        entries = [
            make_log_entry(
                name="homeassistant.components.light",
                pathname=f"/config/custom_components/light/file_{i}.py",
            )
            for i in range(2)
        ]
        entries.append(make_log_entry(name="homeassistant.components.climate"))
        await attach_log_store(hass, make_log_store(entries))
        body = await _call_get_logs(hass, access_key, data, {"integration": "light"})
        assert body["matched_buckets"] == 2
        assert body["has_more"] is False

    async def test_helper_reports_the_pre_slice_total(self, hass):
        """collect_log_entries returns the pre-slice match count with the page.

        A caller cannot then report a clipped page as the whole log by accident.
        """
        data = _make_data()
        await _hass_with_logs(hass, data, 7)
        page = collect_log_entries(
            hass,
            "WARNING",
            None,
            None,
            None,
            None,
            None,
            None,
            None,
            2,
            None,
        )
        assert len(page.entries) == 2
        assert page.matched_buckets == 7
        assert page.has_more is True
        assert page.next_cursor


class TestLimitSlicesReportTruncation:
    """Every limit-slice in the package must be reportable by its caller.

    The behavioural tests above cover the reads that exist. This covers the ones
    nobody has written: a new paginating read that slices by a limit and says
    nothing fails here rather than shipping silent.
    """

    @staticmethod
    def _slice_bound_name(node: ast.Subscript) -> str | None:
        """The name of a slice's upper bound, when it is a name at all.

        `entries[:limit]` and `matches[:f.limit]` are the paginating shape.
        `hex[:16]` and `parts[:2]` are constants doing unrelated string work and
        are not pagination, so an unnamed bound is not a finding.
        """
        if not isinstance(node.slice, ast.Slice) or node.slice.upper is None:
            return None
        upper = node.slice.upper
        if isinstance(upper, ast.Name):
            return upper.id
        if isinstance(upper, ast.Attribute):
            return upper.attr
        return None

    @classmethod
    def _findings(cls) -> list[str]:
        findings = []
        for path in sorted(PACKAGE.rglob("*.py")):
            if any(part in _SKIP_DIRS for part in path.relative_to(PACKAGE).parts):
                continue
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for func in ast.walk(tree):
                if not isinstance(func, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                slices = [
                    node for node in ast.walk(func)
                    if isinstance(node, ast.Subscript)
                    and (name := cls._slice_bound_name(node)) is not None
                    and "limit" in name.lower()
                ]
                if not slices:
                    continue
                if f"{path.relative_to(PACKAGE)}:{func.name}" in _NOT_PAGINATION:
                    continue
                # A signal can be a response-body key ("truncated": ...) or a keyword
                # of a returned page (LogEntryPage(has_more=...)); both tell the
                # caller the same thing, so both count.
                signal_names = {
                    node.value
                    for node in ast.walk(func)
                    if (
                        isinstance(node, ast.Constant)
                        and isinstance(node.value, str)
                        and node.value in _DIRECT_SIGNALS | _CURSOR_SIGNALS
                    )
                }
                signal_names.update(
                    node.arg
                    for node in ast.walk(func)
                    if (
                        isinstance(node, ast.keyword)
                        and node.arg in _DIRECT_SIGNALS | _CURSOR_SIGNALS
                    )
                )
                reported = bool(signal_names & _DIRECT_SIGNALS) or _CURSOR_SIGNALS <= signal_names
                if not reported:
                    findings.append(
                        f"{path.relative_to(PACKAGE)}:{slices[0].lineno} ({func.name})"
                    )
        return findings

    def test_every_limit_slice_reports_completion(self):
        assert not self._findings(), (
            "These functions clip a result set by a limit without reporting "
            '"truncated", a pre-slice "total", or both "has_more" and '
            '"next_cursor", so a caller cannot tell a '
            "complete answer from a clipped one: " + ", ".join(self._findings())
        )

    def test_the_walk_actually_finds_limit_slices(self):
        """The walk is not blind, since the test above asserts an ABSENCE.

        A detector that silently matched nothing would pass forever.
        """
        tree = ast.parse("x = rows[:limit]\ny = rows[:f.limit]\nz = h[:16]\n")
        subscripts = [n for n in ast.walk(tree) if isinstance(n, ast.Subscript)]
        bounds = [self._slice_bound_name(n) for n in subscripts]
        assert "limit" in bounds, "a bare [:limit] must be detected"
        assert bounds.count("limit") == 2, "an attribute bound like f.limit must be detected"
        assert None in bounds, "a constant bound like [:16] must not be treated as pagination"

    def test_no_stale_exemptions(self):
        """An exemption for a function that no longer exists must be removed.

        It reads as a considered decision while covering nothing.
        """
        for entry in _NOT_PAGINATION:
            filename, func_name = entry.split(":")
            tree = ast.parse((PACKAGE / filename).read_text(encoding="utf-8"))
            names = {
                node.name for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
            assert func_name in names, f"exempted function {entry} no longer exists"

    def test_the_walk_covers_the_module_that_regressed(self):
        """The scan covers log_read.py (the log-page slice) and the dispatch and tool modules.

        A path-filter change cannot then quietly drop them.
        """
        scanned = {
            str(p.relative_to(PACKAGE)) for p in PACKAGE.rglob("*.py")
            if not any(part in _SKIP_DIRS for part in p.relative_to(PACKAGE).parts)
        }
        assert {"log_read.py", "mcp_transport.py", "tool_dispatch.py", "tools/history.py", "tools/logs.py"} <= scanned
