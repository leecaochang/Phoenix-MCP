"""Tests for the bounded get_statistics tool contract."""

from __future__ import annotations

import functools
import json
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.util import dt as dt_util
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from tests.recorder_rows import instant

# These tests stand in for loaded components; see _module_loaded_components in conftest.
LOADED_COMPONENTS = ("recorder",)


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="t",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="u",
        permissions=PermissionTree(domains={"sensor": PermissionNode(state="GREEN")}),
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _call(args: dict, hass):
    return await _call_tool("get_statistics", args, _access_key(), hass, MagicMock())


def _recorder(rows: list[dict]) -> tuple[MagicMock, AsyncMock]:
    """A recorder whose executor returns read_statistics_page's (rows, units, warnings)."""
    instance = MagicMock()
    instance.keep_days = 10
    executor = AsyncMock(return_value=(rows, None, []))
    instance.async_add_executor_job = executor
    return instance, executor


async def test_statistics_common_envelope_and_safe_day_cap(hass) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    rows = [
        {"start": now - timedelta(days=2), "mean": 10.0},
        {"start": now - timedelta(days=1), "mean": 12.0},
    ]
    instance, executor = _recorder(rows)
    with patch("homeassistant.components.recorder.get_instance", return_value=instance):
        content, outcome, _ = await _call(
            {
                "entity_id": "sensor.power",
                "start_time": (now - timedelta(days=500)).isoformat(),
                "end_time": now.isoformat(),
                "period": "day",
                "limit": 1000,
                "statistic_types": ["mean", "last_reset"],
            },
            hass,
        )
    body = _json(content)
    assert outcome == "allowed"
    assert body["period"] == "day"
    assert body["limit"] == 1000
    assert body["effective_limit"] == 366
    assert body["has_more"] is True
    assert instant(body["next_cursor"]) == instant(body["covered_range"]["end"])
    # The rest of the requested range is named, so an empty first page is not read as "no data".
    assert body["unread_range"] == {"start": body["covered_range"]["end"], "end": body["requested_range"]["end"]}
    assert body["retention"] == {"kind": "long_term"}
    assert body["statistics_csv"] == ""
    assert body["count"] == 0
    # An empty oldest page with more to read must not claim the entity has no statistics.
    assert "Later pages may hold them" in body["warnings"][0]
    assert not any("state_class" in warning for warning in body["warnings"])
    job = executor.await_args.args[0]
    assert isinstance(job, functools.partial)
    assert job.args[-1] == {"mean", "last_reset"}


async def test_empty_five_minute_page_can_have_more_and_warn_about_retention(hass) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    instance, _ = _recorder([])
    with patch("homeassistant.components.recorder.get_instance", return_value=instance):
        content, outcome, _ = await _call(
            {"entity_id": "sensor.power", "start_time": "30d", "period": "5minute", "limit": 10},
            hass,
        )
    body = _json(content)
    assert outcome == "allowed"
    assert body["statistics_csv"] == ""
    assert body["has_more"] is True
    assert body["next_cursor"] is not None
    assert body["retention"] == {"kind": "short_term", "configured_days": 10}
    assert len(body["warnings"]) == 2


async def test_an_empty_final_statistics_page_says_the_entity_has_none(hass) -> None:
    hass.states.async_set("sensor.power", "12", {})
    instance, _ = _recorder([])
    with patch("homeassistant.components.recorder.get_instance", return_value=instance):
        content, outcome, _ = await _call(
            {"entity_id": "sensor.power", "start_time": "6h", "period": "hour", "limit": 100}, hass,
        )
    body = _json(content)
    assert outcome == "allowed" and body["has_more"] is False and "unread_range" not in body
    assert any(warning.startswith("Home Assistant keeps no statistics under this ID") for warning in body["warnings"])


async def test_an_empty_page_with_unreadable_metadata_claims_neither_case(hass) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    instance = MagicMock()
    instance.keep_days = 10
    instance.async_add_executor_job = AsyncMock(
        return_value=([], None, ["The unit could not be read from Recorder metadata, so these values are unlabelled."]))
    with patch("homeassistant.components.recorder.get_instance", return_value=instance):
        content, _outcome, _ = await _call(
            {"entity_id": "sensor.power", "start_time": "6h", "period": "hour", "limit": 100}, hass,
        )
    warnings = _json(content)["warnings"]
    assert "No statistics were returned for this window." in warnings
    assert not any("keeps no statistics" in warning or "no rows in the requested" in warning for warning in warnings)


async def test_statistics_returns_rows_and_complete_final_page(hass) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=2)
    rows = [
        {"start": start, "mean": 10.0},
        {"start": start + timedelta(hours=1), "mean": 12.0},
    ]
    instance, _ = _recorder(rows)
    with patch("homeassistant.components.recorder.get_instance", return_value=instance):
        content, outcome, _ = await _call(
            {
                "entity_id": "sensor.power",
                "start_time": start.isoformat(),
                "end_time": now.isoformat(),
                "period": "hour",
                "limit": 10,
            },
            hass,
        )
    body = _json(content)
    assert outcome == "allowed"
    # One table with a header: local times to the second, the unit's values as they are.
    local = [dt_util.as_local(start + timedelta(hours=hour)).isoformat() for hour in (0, 1)]
    assert body["statistics_csv"] == f"start,mean\n{local[0]},10.0\n{local[1]},12.0\n"
    assert "statistics" not in body
    assert body["count"] == 2
    assert body["has_more"] is False
    assert body["next_cursor"] is None
    assert "unread_range" not in body
    assert body["warnings"] == []
    assert body["data_range"] == {"start": local[0], "end": local[1]}


async def test_statistics_rejects_unknown_type_before_recorder_query(hass) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    with patch("homeassistant.components.recorder.get_instance") as get_instance:
        content, outcome, _ = await _call(
            {"entity_id": "sensor.power", "statistic_types": ["median"]}, hass,
        )
    assert outcome == "invalid_request"
    assert "statistic_types" in content["content"][0]["text"]
    get_instance.assert_not_called()
