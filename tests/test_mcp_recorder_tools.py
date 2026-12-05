"""Tests for the bounded get_statistics tool contract, on Home Assistant's own recorder."""

from __future__ import annotations

import json
import uuid
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.recorder.models import StatisticMeanType
from homeassistant.components.recorder.statistics import async_import_statistics
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util
from homeassistant.util.dt import utcnow
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.recorder_queries import read_statistics_page

from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from tests.recorder_rows import instant

_READ_PAGE = "custom_components.phoenix_mcp.tools.history.read_statistics_page"


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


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


async def _import_means(hass: HomeAssistant, rows: list[dict]) -> None:
    """Hourly mean statistics for sensor.power, written through the recorder."""
    async_import_statistics(hass, {
        "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": None, "source": "recorder",
        "statistic_id": "sensor.power", "unit_class": None, "unit_of_measurement": None,
    }, [{"start": row["start"], "mean": row["mean"], "min": row["mean"], "max": row["mean"]} for row in rows])
    await async_wait_recording_done(hass)


async def test_statistics_common_envelope_and_safe_day_cap(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    await _import_means(hass, [
        {"start": now - timedelta(days=2), "mean": 10.0},
        {"start": now - timedelta(days=1), "mean": 12.0},
    ])
    with patch(_READ_PAGE, wraps=read_statistics_page) as read_page:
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
    assert read_page.call_args.args[-1] == {"mean", "last_reset"}


async def test_empty_five_minute_page_can_have_more_and_warn_about_retention(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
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


async def test_an_empty_final_statistics_page_says_the_entity_has_none(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.power", "12", {})
    content, outcome, _ = await _call(
        {"entity_id": "sensor.power", "start_time": "6h", "period": "hour", "limit": 100}, hass,
    )
    body = _json(content)
    assert outcome == "allowed" and body["has_more"] is False and "unread_range" not in body
    assert any(warning.startswith("Home Assistant keeps no statistics under this ID") for warning in body["warnings"])


async def test_an_empty_page_with_unreadable_metadata_claims_neither_case(recorder_mock, hass: HomeAssistant) -> None:
    """Unreadable metadata is planted in Phoenix's page reader: the recorder does not produce it on demand."""
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    unreadable = ([], None, ["The unit could not be read from Recorder metadata, so these values are unlabelled."])
    with patch(_READ_PAGE, return_value=unreadable):
        content, _outcome, _ = await _call(
            {"entity_id": "sensor.power", "start_time": "6h", "period": "hour", "limit": 100}, hass,
        )
    warnings = _json(content)["warnings"]
    assert "No statistics were returned for this window." in warnings
    assert not any("keeps no statistics" in warning or "no rows in the requested" in warning for warning in warnings)


async def test_statistics_returns_rows_and_complete_final_page(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    now = utcnow().replace(minute=0, second=0, microsecond=0)
    start = now - timedelta(hours=2)
    await _import_means(hass, [
        {"start": start, "mean": 10.0},
        {"start": start + timedelta(hours=1), "mean": 12.0},
    ])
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
    assert body["statistics_csv"] == f"start,mean,min,max\n{local[0]},10.0,10.0,10.0\n{local[1]},12.0,12.0,12.0\n"
    assert "statistics" not in body
    assert body["count"] == 2
    assert body["has_more"] is False
    assert body["next_cursor"] is None
    assert "unread_range" not in body
    assert body["warnings"] == []
    assert body["data_range"] == {"start": local[0], "end": local[1]}


async def test_statistics_rejects_unknown_type_before_recorder_query(recorder_mock, hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.power", "12", {"state_class": "measurement"})
    with patch(_READ_PAGE, wraps=read_statistics_page) as read_page:
        content, outcome, _ = await _call(
            {"entity_id": "sensor.power", "statistic_types": ["median"]}, hass,
        )
    assert outcome == "invalid_request"
    assert "statistic_types" in content["content"][0]["text"]
    read_page.assert_not_called()
