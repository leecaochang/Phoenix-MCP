"""Adversarial contracts for bounded system-log and Phoenix diagnostics reads."""

from __future__ import annotations

from contextlib import contextmanager
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.components.system_log import DedupStore
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import log_read, tool_defs, tool_dispatch
from custom_components.phoenix_mcp.tools import system as system_tools
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import (
    DOMAIN,
    SYSTEM_LOG_MAX_DETAIL_BYTES,
    SYSTEM_LOG_MAX_EXCEPTION_BYTES,
    SYSTEM_LOG_MAX_MESSAGE_BYTES,
    SYSTEM_LOG_MAX_RESPONSE_BYTES,
    ACCESS_KEY_PREFIX,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.policy_engine import Permission
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store
from tests.runtime_fixtures import make_mcp_data as _make_data, prepare_mcp_hass, make_mcp_access_key as _make_access_key


@contextmanager
def _log_scope(**kwargs):
    """Decide entity visibility for both readers of it: the log reader and the redactor."""
    with patch("custom_components.phoenix_mcp.log_read.resolve", **kwargs) as scope, \
            patch("custom_components.phoenix_mcp.redaction.resolve", scope):
        yield scope


async def _call(tool: str, args: dict, *, hass: HomeAssistant, access_key=None, data=None):
    if access_key is None:
        access_key, _ = _make_access_key(cap_log_read="allow")
    if data is None:
        data = _make_data(access_key)
        await prepare_mcp_hass(hass, data)
        await hass.async_block_till_done(wait_background_tasks=True)
        await attach_log_store(hass, DedupStore(maxlen=50))
    response, _method, _resource, outcome = await tool_dispatch._dispatch_mcp(
        "tools/call",
        3,
        {"name": tool, "arguments": args},
        access_key,
        hass,
        data,
        "127.0.0.1",
        base_url="http://homeassistant.local",
    )
    if "error" in response:
        return response["error"], {"isError": True}, outcome
    text = response["result"]["content"][0]["text"]
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = text
    return body, response["result"], outcome


async def _hass_with_entries(hass: HomeAssistant, access_key, entries, *, capacity=50):
    """Real Core with Phoenix's data and a real system log holding these entries."""
    data = _make_data(access_key)
    await prepare_mcp_hass(hass, data)
    # The blueprint copy automation and script start must land before config_dir becomes /config.
    await hass.async_block_till_done(wait_background_tasks=True)
    await attach_log_store(hass, make_log_store(entries, capacity=capacity))
    return hass, data


@pytest.mark.asyncio
async def test_empty_real_store_is_available_and_truthfully_empty(hass):
    body, result, outcome = await _call("get_logs", {}, hass=hass)
    assert outcome == "allowed"
    assert "isError" not in result
    assert body["source"] == {
        "status": "available",
        "kind": "home_assistant_system_log",
        "semantics": "deduplicated_buckets",
        "pagination": "best_effort_live_ring",
        "capacity": 50,
        "retained_buckets": 0,
        "skipped_buckets": 0,
        "earliest_first_occurred": None,
        "latest_occurred": None,
        "read_at": body["source"]["read_at"],
        "recorded_levels": ["WARNING", "ERROR", "CRITICAL"],
    }
    assert body["count"] == body["matched_buckets"] == 0
    assert body["entries"] == []


@pytest.mark.asyncio
async def test_absent_and_unreadable_sources_are_structured_tool_errors(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    body, result, outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert body["source"]["status"] == "unavailable"
    assert body["entries"] == []
    assert body["filters"]["time_basis"] == "latest_occurrence"

    class UnreadableRecords:
        maxlen = 50

        def values(self):
            raise RuntimeError("changed upstream")

    hass.data["system_log"] = SimpleNamespace(records=UnreadableRecords())
    body, result, outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert body["source"]["status"] == "degraded"
    assert "changed upstream" not in body["source"]["reason"]


@pytest.mark.asyncio
async def test_partial_shape_drift_skips_only_bad_buckets_and_reports_coverage(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    good = make_log_entry(created=1_700_000_010)
    good.first_occurred = 1_700_000_000
    store = make_log_store([good], capacity=77)
    store["bad"] = SimpleNamespace(level="ERROR")
    hass, data = await _hass_with_entries(hass, access_key, [])
    await attach_log_store(hass, store)
    body, _result, outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "allowed"
    assert body["source"]["status"] == "degraded"
    assert body["source"]["capacity"] == 77
    assert body["source"]["retained_buckets"] == 2
    assert body["source"]["skipped_buckets"] == 1
    assert body["source"]["earliest_first_occurred"] == "2023-11-14T22:13:20+00:00"
    assert body["source"]["latest_occurred"] == "2023-11-14T22:13:30+00:00"
    assert body["count"] == 1
    assert "Skipped 1 malformed" in body["warnings"][0]


@pytest.mark.asyncio
async def test_bucket_with_unreadable_messages_is_skipped_not_raised(hass):
    class BrokenMessages:
        def __iter__(self):
            raise RuntimeError("bad bucket")

    access_key, _ = _make_access_key(cap_log_read="allow")
    good = make_log_entry()
    broken = SimpleNamespace(
        level="ERROR",
        name="homeassistant.components.light",
        timestamp=1_700_000_001,
        first_occurred=1_700_000_001,
        message=BrokenMessages(),
        count=1,
    )
    store = make_log_store([good])
    store["broken"] = broken
    hass, data = await _hass_with_entries(hass, access_key, [])
    await attach_log_store(hass, store)
    body, _result, outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "allowed"
    assert body["source"]["status"] == "degraded"
    assert body["source"]["skipped_buckets"] == 1
    assert body["count"] == 1


@pytest.mark.asyncio
async def test_real_dedup_store_preserves_all_five_retained_message_variants(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entries = [
        make_log_entry(message=f"variant {index}", created=1_700_000_000 + index)
        for index in range(7)
    ]
    hass, data = await _hass_with_entries(hass, access_key, entries)
    body, _result, outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "allowed"
    assert body["count"] == 1
    assert body["entries"][0]["messages"] == [
        "variant 2",
        "variant 3",
        "variant 4",
        "variant 5",
        "variant 6",
    ]
    assert body["entries"][0]["occurrences"] == 7
    assert body["entries"][0]["first_occurred"] == "2023-11-14T22:13:20+00:00"
    assert body["entries"][0]["latest_occurred"] == "2023-11-14T22:13:26+00:00"


@pytest.mark.asyncio
async def test_source_and_root_cause_paths_are_normalized_without_host_disclosure(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    safe = make_log_entry(
        pathname="/usr/lib/homeassistant/components/light/__init__.py",
        lineno=44,
    )
    safe.root_cause = (
        "/config/custom_components/example/client.py",
        91,
        "async_update",
    )
    unsafe = make_log_entry(
        pathname="/srv/private/vendor/secret.py",
        lineno=12,
        created=1_700_000_001,
    )
    hass, data = await _hass_with_entries(hass, access_key, [safe, unsafe])
    body, _result, _outcome = await _call(
        "get_logs", {}, access_key=access_key, hass=hass, data=data
    )
    by_line = {entry["source"]["line"]: entry for entry in body["entries"]}
    assert by_line[44]["source"] == {
        "file": "homeassistant/components/light/__init__.py",
        "line": 44,
    }
    assert by_line[44]["root_cause"] == {
        "file": "custom_components/example/client.py",
        "line": 91,
        "function": "async_update",
    }
    assert by_line[12]["source"] == {"file": "<redacted-path>", "line": 12}


@pytest.mark.asyncio
async def test_filters_use_latest_occurrence_and_complete_logger_namespaces(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entries = [
        make_log_entry(
            name="homeassistant.components.light",
            message="light exact",
            created=1_700_000_010,
            pathname="/config/custom_components/light/a.py",
        ),
        make_log_entry(
            name="homeassistant.components.light.child",
            message="light child",
            created=1_700_000_020,
            pathname="/config/custom_components/light/b.py",
        ),
        make_log_entry(
            name="homeassistant.components.lighthouse",
            message="lookalike",
            created=1_700_000_030,
            pathname="/config/custom_components/lighthouse/a.py",
        ),
    ]
    hass, data = await _hass_with_entries(hass, access_key, entries)
    args = {
        "integration": "light",
        "logger": "homeassistant.components.light",
        "search": "LIGHT",
        "since": "2023-11-14T22:13:35+00:00",
        "until": "2023-11-14T22:13:45+00:00",
    }
    body, _result, outcome = await _call(
        "get_logs", args, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "allowed"
    assert [entry["messages"][0] for entry in body["entries"]] == ["light child"]
    assert body["filters"] == {
        "level": "WARNING",
        "integration": "light",
        "logger": "homeassistant.components.light",
        "search": "LIGHT",
        "since": "2023-11-14T22:13:35+00:00",
        "until": "2023-11-14T22:13:45+00:00",
        "time_basis": "latest_occurrence",
    }
    integration_only, _result, _outcome = await _call(
        "get_logs", {"integration": "light"}, access_key=access_key, hass=hass, data=data
    )
    assert {entry["messages"][0] for entry in integration_only["entries"]} == {
        "light exact",
        "light child",
    }


@pytest.mark.asyncio
async def test_search_runs_after_scrubbing_and_cannot_probe_raw_credentials(hass):
    raw_access_key = ACCESS_KEY_PREFIX + "a" * 64
    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry(message="request rejected")
    entry.exception = f"authentication failed for {raw_access_key}"
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    raw_body, _result, _outcome = await _call(
        "get_logs", {"search": raw_access_key}, access_key=access_key, hass=hass, data=data
    )
    safe_body, _result, _outcome = await _call(
        "get_logs", {"search": "<phoenix-access-key>"}, access_key=access_key, hass=hass, data=data
    )
    assert raw_body["matched_buckets"] == 0
    assert safe_body["matched_buckets"] == 1
    assert raw_access_key not in json.dumps(safe_body)


@pytest.mark.asyncio
async def test_a_bound_without_an_offset_is_home_assistant_local_time(hass):
    from zoneinfo import ZoneInfo
    from homeassistant.util import dt as dt_util

    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry(created=1_700_000_000)  # 2023-11-14T22:13:20Z
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    original = dt_util.get_default_time_zone()
    dt_util.set_default_time_zone(ZoneInfo("Asia/Bangkok"))
    try:
        body, _result, outcome = await _call(
            "get_logs",
            {"since": "2023-11-15T05:00:00", "until": "2023-11-14T23:00:00Z"},
            access_key=access_key, hass=hass, data=data,
        )
        later_clock, _result, _outcome = await _call(
            "get_logs",
            {"since": "2023-11-14T22:20:00", "until": "2023-11-14T23:00:00Z"},
            access_key=access_key, hass=hass, data=data,
        )
    finally:
        dt_util.set_default_time_zone(original)
    assert outcome == "allowed"
    assert body["count"] == 1
    assert body["filters"]["since"] == "2023-11-14T22:00:00+00:00"
    # 22:20 read as UTC would start after the 22:13Z entry; as Bangkok time it is 15:20Z.
    assert later_clock["count"] == 1
    assert later_clock["filters"]["since"] == "2023-11-14T15:20:00+00:00"


@pytest.mark.asyncio
async def test_pagination_is_filter_bound_deterministic_and_reports_live_semantics(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entries = [
        make_log_entry(
            message=f"row {index}",
            created=1_700_000_100,
            pathname=f"/config/custom_components/example/file_{index}.py",
        )
        for index in range(5)
    ]
    hass, data = await _hass_with_entries(hass, access_key, entries)
    first, _result, _outcome = await _call(
        "get_logs", {"limit": 2}, access_key=access_key, hass=hass, data=data
    )
    second, _result, _outcome = await _call(
        "get_logs",
        {"limit": 2, "cursor": first["next_cursor"]},
        access_key=access_key,
        hass=hass,
        data=data,
    )
    assert first["matched_buckets"] == second["matched_buckets"] == 5
    assert first["source"]["pagination"] == "best_effort_live_ring"
    first_messages = {entry["messages"][0] for entry in first["entries"]}
    second_messages = {entry["messages"][0] for entry in second["entries"]}
    assert first_messages.isdisjoint(second_messages)
    assert second["warnings"] == [
        "Pagination is best-effort over a live deduplicated ring; buckets updated after the first page may move."
    ]

    error, result, outcome = await _call(
        "get_logs",
        {"limit": 2, "level": "ERROR", "cursor": first["next_cursor"]},
        access_key=access_key,
        hass=hass,
        data=data,
    )
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert error == "Invalid cursor for these log filters."


@pytest.mark.asyncio
async def test_relative_time_cursor_reuses_the_original_resolved_window(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    now = utcnow().timestamp()
    entries = [
        make_log_entry(
            message=f"recent {index}",
            created=now - index,
            pathname=f"/config/custom_components/example/recent_{index}.py",
        )
        for index in range(3)
    ]
    hass, data = await _hass_with_entries(hass, access_key, entries)
    first, _result, _outcome = await _call(
        "get_logs", {"since": "1h", "limit": 1}, access_key=access_key, hass=hass, data=data
    )
    second, _result, outcome = await _call(
        "get_logs",
        {"since": "1h", "limit": 1, "cursor": first["next_cursor"]},
        access_key=access_key,
        hass=hass,
        data=data,
    )
    assert outcome == "allowed"
    assert second["filters"]["since"] == first["filters"]["since"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "args",
    [
        {"since": "2024-01-02T00:00:00+00:00", "until": "2024-01-01T00:00:00+00:00"},
        {"integration": "Light!"},
        {"logger": "homeassistant..light"},
        {"search": "x" * 513},
        {"cursor": "x" * 4097},
    ],
)
async def test_invalid_log_filters_fail_before_reading_the_source(hass, args):
    access_key, _ = _make_access_key(cap_log_read="allow")
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    body, result, outcome = await _call(
        "get_logs", args, access_key=access_key, hass=hass, data=data
    )
    assert outcome == "invalid_request"
    assert result["isError"] is True
    assert isinstance(body, str)


@pytest.mark.asyncio
async def test_phoenix_diagnostics_requires_both_capabilities_before_validation(hass):
    for log_mode, diagnostics_mode in (("deny", "allow"), ("allow", "deny")):
        access_key, _ = _make_access_key(cap_log_read=log_mode)
        access_key.cap_diagnostics = diagnostics_mode
        body, _result, outcome = await _call(
            "get_phoenix_diagnostics", {"level": "INFO"}, access_key=access_key
        , hass=hass)
        assert outcome == "denied"
        assert body.startswith("Forbidden")


@pytest.mark.asyncio
async def test_phoenix_diagnostics_is_separate_and_strongly_redacted(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    phoenix = make_log_entry(
        name="custom_components.phoenix_mcp.mcp_transport",
        message=(
            "entity sensor.allowed denied sensor.hidden at http://nas.local:8123/a "
            "/config/.storage/core 10.0.0.4 "
            "123e4567-e89b-12d3-a456-426614174000 "
            "01ARZ3NDEKTSV4RRFFQ69G5FAV "
            "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
        ),
    )
    lookalike = make_log_entry(
        name="custom_components.phoenix_mcp_extra",
        message="not Phoenix",
        created=1_700_000_001,
        pathname="/config/custom_components/phoenix_mcp_extra/a.py",
    )
    ordinary = make_log_entry(
        name="homeassistant.components.light",
        message="ordinary",
        created=1_700_000_002,
    )
    hass, data = await _hass_with_entries(hass, access_key, [phoenix, lookalike, ordinary])

    def permission(entity_id, _access_key, _hass):
        return Permission.READ if entity_id == "sensor.allowed" else Permission.NO_ACCESS

    with _log_scope(side_effect=permission):
        general, _result, _outcome = await _call(
            "get_logs", {}, access_key=access_key, hass=hass, data=data
        )
        diagnostics, _result, outcome = await _call(
            "get_phoenix_diagnostics",
            {"logger": "custom_components.phoenix_mcp"},
            access_key=access_key,
            hass=hass,
            data=data,
        )

    assert outcome == "allowed"
    assert {entry["messages"][0] for entry in general["entries"]} == {
        "not Phoenix",
        "ordinary",
    }
    assert diagnostics["count"] == 1
    text = diagnostics["entries"][0]["messages"][0]
    assert "sensor.allowed" in text
    assert "sensor.hidden" not in text
    assert "<redacted-entity>" in text
    assert "nas.local" not in text
    assert "/config" not in text
    assert "10.0.0.4" not in text
    assert "123e4567" not in text
    assert "01ARZ3" not in text
    assert "aaaaaaaaaaaaaaaa" not in text
    assert diagnostics["source"]["recorded_levels"] == [
        "WARNING",
        "ERROR",
        "CRITICAL",
    ]

    with _log_scope(side_effect=RuntimeError("registry drift")):
        fail_closed, _result, fail_closed_outcome = await _call(
            "get_phoenix_diagnostics", {}, access_key=access_key, hass=hass, data=data
        )
    assert fail_closed_outcome == "allowed"
    assert "sensor.allowed" not in fail_closed["entries"][0]["messages"][0]


@pytest.mark.asyncio
async def test_phoenix_search_cannot_probe_pre_redaction_topology(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    entry = make_log_entry(
        name="custom_components.phoenix_mcp",
        message="connection from 192.168.1.55 failed",
    )
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    with _log_scope(return_value=Permission.NO_ACCESS):
        raw, _result, _outcome = await _call(
            "get_phoenix_diagnostics",
            {"search": "192.168.1.55"},
            access_key=access_key,
            hass=hass,
            data=data,
        )
        safe, _result, _outcome = await _call(
            "get_phoenix_diagnostics",
            {"search": "<redacted-ip>"},
            access_key=access_key,
            hass=hass,
            data=data,
        )
    assert raw["matched_buckets"] == 0
    assert safe["matched_buckets"] == 1


@pytest.mark.asyncio
async def test_dual_cap_tool_announcement_and_gate_map_require_both_caps(hass):
    for log_mode, diagnostics_mode, expected in (
        ("allow", "deny", False),
        ("deny", "allow", False),
        ("allow", "allow", True),
    ):
        access_key, _ = _make_access_key(cap_log_read=log_mode)
        access_key.cap_diagnostics = diagnostics_mode
        data = _make_data(access_key)
        hass = await prepare_mcp_hass(hass, data)
        response, _method, _resource, _outcome = await tool_dispatch._dispatch_mcp(
            "tools/list",
            1,
            {},
            access_key,
            hass,
            data,
            "127.0.0.1",
            base_url="http://homeassistant.local",
        )
        names = {tool["name"] for tool in response["result"]["tools"]}
        gate_map = system_tools._tool_gate_map(access_key, data, hass)
        assert ("get_phoenix_diagnostics" in names) is expected
        bucket = "usable" if expected else "unavailable"
        assert "get_phoenix_diagnostics" in gate_map[bucket]
        published = next(
            tool
            for tool in tool_defs._SYSTEM_TOOL_DEFS
            if tool["name"] == "get_phoenix_diagnostics"
        )
        assert published["caps"] == ["cap_diagnostics", "cap_log_read"]


def _binary_warning():
    return (
        "Detected blocking call to write_bytes with args (b'"
        + "\\xff\\xd8\\x00" * 20000
        + "') inside the event loop\n"
        + '  File "homeassistant/components/example/camera.py", line 27, in write_image\n'
        + "    path.write_bytes(image)\n"
    )


def _long_traceback():
    return (
        "Traceback (most recent call last):\n"
        + ''.join(f'  File "components/example/client.py", line {index + 1}, in frame_{index}\n'
                  for index in range(500))
        + '  File "components/example/client.py", line 501, in innermost_failure\n'
        + "ValueError: final diagnosis\n"
    )


@pytest.mark.asyncio
async def test_binary_warning_and_traceback_have_bounded_useful_ends_and_metadata(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry(message=_binary_warning())
    entry.exception = _long_traceback()
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, result, outcome = await _call("get_logs", {"limit": 1}, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed"
    preview = body["entries"][0]
    assert preview["messages"][0].startswith("Detected blocking call to write_bytes")
    assert preview["messages"][0].endswith("    path.write_bytes(image)\n")
    assert preview["exception"].startswith("Traceback (most recent call last):")
    assert "innermost_failure" in preview["exception"]
    assert preview["exception"].endswith("ValueError: final diagnosis\n")
    for text, budget, metadata in (
        (preview["messages"][0], SYSTEM_LOG_MAX_MESSAGE_BYTES, preview["truncation"]["messages"][0]),
        (preview["exception"], SYSTEM_LOG_MAX_EXCEPTION_BYTES, preview["truncation"]["exception"]),
    ):
        assert len(json.dumps(text).encode()) <= budget
        assert metadata["omitted_chars"] > 0
        assert metadata["original_chars"] == metadata["omitted_chars"] + metadata["head_chars"] + metadata["tail_chars"]
    assert body["payload"]["byte_limited"] is False
    assert body["matched_buckets"] == 1 and body["has_more"] is False
    assert len(json.dumps(result).encode()) <= SYSTEM_LOG_MAX_RESPONSE_BYTES


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["message", "exception"])
async def test_search_matches_text_omitted_from_previews(hass, field):
    access_key, _ = _make_access_key(cap_log_read="allow")
    text = "begin " + "x" * 10000 + "needle-in-cut" + "y" * 10000 + " end"
    entry = make_log_entry(message=text if field == "message" else "failure")
    entry.exception = text if field == "exception" else ""
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, _result, outcome = await _call("get_logs", {"search": "NEEDLE-IN-CUT"}, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and body["matched_buckets"] == 1
    value = body["entries"][0]["messages"][0] if field == "message" else body["entries"][0]["exception"]
    assert "needle-in-cut" not in value


@pytest.mark.asyncio
async def test_phoenix_compaction_and_search_use_the_full_scrubbed_text(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    entry = make_log_entry(name="custom_components.phoenix_mcp", message=_binary_warning() + "retained end")
    entry.exception = "traceback start\n" + "x " * 10000 + "needle-in-cut 192.168.1.55 " + "y " * 10000 + "innermost end"
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, result, outcome = await _call("get_phoenix_diagnostics", {"search": "needle-in-cut"},
                                       access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and body["count"] == 1
    preview = body["entries"][0]
    assert preview["truncation"]["messages"][0]["omitted_chars"] > 0
    assert preview["truncation"]["exception"]["omitted_chars"] > 0
    assert "needle-in-cut" not in preview["exception"] and preview["exception"].endswith("innermost end")
    assert len(json.dumps(result).encode()) <= SYSTEM_LOG_MAX_RESPONSE_BYTES
    raw, _result, _outcome = await _call("get_phoenix_diagnostics", {"search": "192.168.1.55"},
                                        access_key=access_key, hass=hass, data=data)
    assert raw["matched_buckets"] == 0


@pytest.mark.asyncio
async def test_unexpected_variant_count_is_explicit_and_omitted_variants_remain_retrievable(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry()
    entry.message = [f"variant {index}" for index in range(8)]
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, _result, _outcome = await _call("get_logs", {"search": "variant 7"}, access_key=access_key, hass=hass, data=data)
    preview = body["entries"][0]
    assert len(preview["messages"]) == 5 and preview["truncation"]["omitted_message_variants"] == 3
    detail, _result, outcome = await _call("get_log_detail", {"detail_ref": preview["detail_ref"], "message_index": 7},
                                          access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and detail["detail"]["text"] == "variant 7"


@pytest.mark.asyncio
async def test_detail_boundaries_reject_missing_variants_and_out_of_range_offsets(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry(message="short")
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, _result, _outcome = await _call("get_logs", {}, access_key=access_key, hass=hass, data=data)
    reference = body["entries"][0]["detail_ref"]
    for arguments in ({"message_index": 1}, {"detail_offset": 6}):
        error, result, outcome = await _call("get_log_detail", {"detail_ref": reference, **arguments},
                                            access_key=access_key, hass=hass, data=data)
        assert outcome == "invalid_request" and result["isError"] and "short" not in error
    empty, _result, outcome = await _call("get_log_detail", {"detail_ref": reference, "detail_field": "exception"},
                                          access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and empty["detail"]["text"] == "" and not empty["detail"]["has_more"]


@pytest.mark.asyncio
async def test_large_escaped_metadata_and_payload_still_allow_pagination_progress(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entry = make_log_entry(name="homeassistant.components." + "x" * 20000,
                           message='"' * 50000,
                           pathname="/config/custom_components/" + "x" * 20000 + "/file.py")
    entry.message = ['"' * 50000] * 5
    entry.exception = '"' * 50000
    entry.root_cause = ("/config/custom_components/" + "y" * 20000 + "/file.py", 1, "z" * 20000)
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, result, outcome = await _call("get_logs", {}, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and body["count"] == 1
    assert body["entries"][0]["truncation"]["metadata"]["logger"]["omitted_chars"] > 0
    assert len(json.dumps(result).encode()) <= SYSTEM_LOG_MAX_RESPONSE_BYTES


@pytest.mark.asyncio
async def test_all_retained_variants_and_exception_can_be_reassembled_in_bounded_chunks(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entries = [make_log_entry(message=f"variant {index}: " + '\u4e2d"\\\n' * 3000,
                              created=1_700_000_000 + index) for index in range(7)]
    hass, data = await _hass_with_entries(hass, access_key, entries)
    record = next(iter(hass.data["system_log"].records.values()))
    record.exception = _long_traceback()
    body, _result, _outcome = await _call("get_logs", {}, access_key=access_key, hass=hass, data=data)
    preview = body["entries"][0]
    assert len(preview["messages"]) == 5
    assert preview["truncation"]["omitted_message_variants"] == 0
    assert all(item["omitted_chars"] for item in preview["truncation"]["messages"])
    for field, index, expected in [*(('message', index, value) for index, value in enumerate(record.message)),
                                   ("exception", None, record.exception)]:
        arguments = {"detail_ref": preview["detail_ref"], "detail_field": field}
        if index is not None:
            arguments["message_index"] = index
        parts = []
        offset = 0
        while True:
            chunk, result, outcome = await _call("get_log_detail", {**arguments, "detail_offset": offset},
                                                 access_key=access_key, hass=hass, data=data)
            assert outcome == "allowed"
            detail = chunk["detail"]
            assert detail["offset"] == offset and detail["total_chars"] == len(expected)
            assert len(json.dumps(detail["text"]).encode()) <= SYSTEM_LOG_MAX_DETAIL_BYTES
            assert len(json.dumps(result).encode()) <= SYSTEM_LOG_MAX_RESPONSE_BYTES
            parts.append(detail["text"])
            if not detail["has_more"]:
                assert detail["next_offset"] is None
                break
            assert detail["next_offset"] == detail["end_offset"] > offset
            offset = detail["next_offset"]
        assert ''.join(parts) == expected
        end, _result, outcome = await _call("get_log_detail", {**arguments, "detail_offset": len(expected)},
                                            access_key=access_key, hass=hass, data=data)
        assert outcome == "allowed" and end["detail"]["text"] == ""
        assert end["detail"]["has_more"] is False


@pytest.mark.asyncio
@pytest.mark.parametrize("unit", ["x", "\u4e2d", chr(0x10000), '"\\\n', "\ud800"])
async def test_byte_limited_pagination_visits_every_bucket_without_losing_coverage(hass, unit):
    access_key, _ = _make_access_key(cap_log_read="allow")
    entries = []
    for bucket in range(12):
        for variant in range(5):
            item = make_log_entry(message=f"bucket {bucket} variant {variant}: " + unit * 10000,
                                  created=1_700_000_000 + bucket,
                                  pathname=f"/config/custom_components/example/bucket_{bucket}.py")
            item.exception = _long_traceback()
            entries.append(item)
    hass, data = await _hass_with_entries(hass, access_key, entries)
    arguments = {"limit": 100}
    seen = []
    pages = 0
    while True:
        body, result, outcome = await _call("get_logs", arguments, access_key=access_key, hass=hass, data=data)
        assert outcome == "allowed"
        assert len(json.dumps(result).encode()) <= SYSTEM_LOG_MAX_RESPONSE_BYTES
        assert body["matched_buckets"] == body["source"]["retained_buckets"] == 12
        assert body["source"]["skipped_buckets"] == 0
        assert body["source"]["status"] == "available"
        assert body["count"] > 0
        seen.extend(entry["detail_ref"] for entry in body["entries"])
        pages += 1
        if not body["has_more"]:
            assert body["next_cursor"] is None
            break
        assert body["payload"]["byte_limited"] and body["next_cursor"]
        arguments["cursor"] = body["next_cursor"]
    assert len(seen) == len(set(seen)) == 12
    assert pages > 1


@pytest.mark.asyncio
async def test_detail_references_are_bound_to_access_key_namespace_and_current_bucket(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    entry = make_log_entry(message="must-not-disclose " + "x" * 10000)
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, _result, _outcome = await _call("get_logs", {}, access_key=access_key, hass=hass, data=data)
    args = {"detail_ref": body["entries"][0]["detail_ref"]}
    other, _ = _make_access_key(cap_log_read="allow")
    data.store.get_access_key_by_hash.side_effect = lambda value: access_key if value == access_key.access_key_hash else other if value == other.access_key_hash else None
    error, result, outcome = await _call("get_log_detail", args, access_key=other, hass=hass, data=data)
    assert outcome == "invalid_request" and result["isError"]
    assert "must-not-disclose" not in json.dumps(error)
    entry.message.append("new variant")
    error, result, outcome = await _call("get_log_detail", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "invalid_request" and "stale" in error and result["isError"]


@pytest.mark.asyncio
async def test_a_phoenix_detail_reference_needs_diagnostics_at_use(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    entry = make_log_entry(name="custom_components.phoenix_mcp", message="phoenix-only text")
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    body, _result, _outcome = await _call("get_phoenix_diagnostics", {}, access_key=access_key, hass=hass, data=data)
    args = {"detail_ref": body["entries"][0]["detail_ref"]}
    chunk, _result, outcome = await _call("get_log_detail", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and "phoenix-only text" in chunk["detail"]["text"]
    access_key.cap_diagnostics = "deny"
    error, result, outcome = await _call("get_log_detail", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "invalid_request" and "stale" in error and "phoenix-only" not in json.dumps(error)


@pytest.mark.asyncio
async def test_phoenix_detail_uses_current_strong_scrubbing_and_scope(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    message = "diagnosis sensor.allowed sensor.hidden http://nas.local/test 192.168.1.55 /config/secrets " + ACCESS_KEY_PREFIX + "a" * 64
    entry = make_log_entry(name="custom_components.phoenix_mcp", message=message)
    hass, data = await _hass_with_entries(hass, access_key, [entry])
    def permission(entity_id, _access_key, _hass):
        return Permission.READ if entity_id == "sensor.allowed" else Permission.NO_ACCESS
    with _log_scope(side_effect=permission):
        body, _result, _outcome = await _call("get_phoenix_diagnostics", {}, access_key=access_key, hass=hass, data=data)
        args = {"detail_ref": body["entries"][0]["detail_ref"]}
        chunk, _result, outcome = await _call("get_log_detail", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "allowed" and "sensor.allowed" in chunk["detail"]["text"]
    for hidden in ("sensor.hidden", "nas.local", "192.168.1.55", "/config", ACCESS_KEY_PREFIX + "a" * 64):
        assert hidden not in chunk["detail"]["text"]
    with _log_scope(return_value=Permission.NO_ACCESS):
        error, result, outcome = await _call("get_log_detail", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "invalid_request" and result["isError"] and "stale" in error


@pytest.mark.asyncio
@pytest.mark.parametrize("tool", ["get_logs", "get_phoenix_diagnostics", "get_log_detail"])
async def test_detail_capability_denial_precedes_argument_validation_even_in_pass_through(hass, tool):
    access_key, _ = _make_access_key(cap_log_read="deny")
    access_key.pass_through = True
    access_key.cap_diagnostics = "allow"
    body, result, outcome = await _call(tool, {"detail_ref": []}, access_key=access_key, hass=hass)
    assert outcome == "denied" and result["isError"] and body.startswith("Forbidden")


@pytest.mark.asyncio
async def test_an_empty_placeholder_for_a_key_get_logs_does_not_take_is_absent(hass):
    access_key, _ = _make_access_key(cap_log_read="allow")
    for placeholder in (None, []):
        body, result, outcome = await _call("get_logs", {"detail_ref": placeholder}, access_key=access_key, hass=hass)
        assert outcome == "allowed" and "detail_ref" in body["arguments_adjusted"][0]


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"detail_ref": "x" * 64},
    {"detail_field": "exception"}, {"detail_offset": 0}, {"message_index": 0},
    {"detail_ref": "a" * 64, "limit": 1}, {"detail_ref": "a" * 64, "search": "x"},
    {"detail_ref": "a" * 64, "cursor": "x"}, {"detail_ref": "a" * 64, "detail_field": []},
    {"detail_ref": "a" * 64, "message_index": True}, {"detail_ref": "a" * 64, "message_index": -1},
    {"detail_ref": "a" * 64, "detail_offset": 1.5}, {"detail_ref": "a" * 64, "detail_offset": -1},
    {"detail_ref": "a" * 64, "detail_field": "exception", "message_index": 0},
    {"source": "fault_log", "detail_ref": "a" * 64},
])
async def test_invalid_detail_arguments_fail_before_source_access(hass, args):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    data = _make_data(access_key)
    hass = await prepare_mcp_hass(hass, data)
    body, result, outcome = await _call("get_logs", args, access_key=access_key, hass=hass, data=data)
    assert outcome == "invalid_request" and result["isError"] and isinstance(body, str)


@pytest.mark.asyncio
@pytest.mark.parametrize("change", ["revoke", "rotate", "kill", "unload", "permissions", "capability"])
async def test_detail_authority_changes_during_collection_block_disclosure(change, hass, access_key_store):
    access_key, _ = await access_key_store.async_create_access_key("system-log-test", "admin", rate_limit_requests=0)
    access_key.cap_log_read = "allow"
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=AuditLog())
    hass.data[DOMAIN] = data
    entry = make_log_entry(message="must-not-disclose")
    await attach_log_store(hass, make_log_store([entry]))
    body, _result, _outcome = await _call("get_logs", {}, access_key=access_key, hass=hass, data=data)
    original = log_read.collect_log_entries
    def changed_collection(*args, **kwargs):
        page = original(*args, **kwargs)
        if change == "revoke":
            access_key.revoked = True
        elif change == "rotate":
            access_key.access_key_hash = "different"
        elif change == "kill":
            data.store.get_settings().kill_switch = True
        elif change == "unload":
            data.shutting_down = True
        elif change == "permissions":
            access_key.settings_version += 1
        else:
            access_key.cap_log_read = "deny"
        return page
    with patch("custom_components.phoenix_mcp.tools.logs._collect_log_entries", side_effect=changed_collection):
        error, result, outcome = await _call("get_log_detail", {"detail_ref": body["entries"][0]["detail_ref"]},
                                             access_key=access_key, hass=hass, data=data)
    assert outcome == "denied" and result["isError"]
    assert "must-not-disclose" not in json.dumps(error)


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["INFO", "debug"])
async def test_a_debug_level_points_get_logs_at_the_source_that_holds_it(hass, level):
    access_key, _ = _make_access_key(cap_log_read="allow")
    access_key.cap_diagnostics = "allow"
    body, _result, outcome = await _call("get_logs", {"level": level}, access_key=access_key, hass=hass)
    assert outcome == "invalid_request"
    assert "set_integration_log_level" in body and "source integration_debug" in body
    assert "cannot be read through this tool" not in body
    body, _result, _outcome = await _call("get_phoenix_diagnostics", {"level": level}, access_key=access_key, hass=hass)
    assert "cannot be read through this tool" in body
