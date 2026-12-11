"""History and statistics warnings come from what the Recorder holds, not from configuration.

Run against a real Recorder database, so Core's oldest-state query and statistics
validation answer as they do on an instance.
"""

from __future__ import annotations

from collections.abc import Iterator
import json
import logging
import uuid
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp import recorder_queries
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

OLDEST = "The Recorder's oldest stored state is from"
CONFIGURED = "configured 10-day short-term Recorder retention"


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


@pytest.fixture(autouse=True)
def quiet_sql_engine() -> Iterator[None]:
    logger = logging.getLogger("sqlalchemy.engine")
    level = logger.level
    logger.setLevel(logging.WARNING)
    yield
    logger.setLevel(level)


def _key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=dt_util.utcnow(), created_by="u",
        permissions=PermissionTree(domains={"sensor": PermissionNode(state="GREEN")}))


async def _body(hass: HomeAssistant, tool: str, args: dict) -> dict:
    content, outcome, _ = await _call_tool(tool, args, _key(), hass, MagicMock(), "r", None)
    assert outcome == "allowed", content
    return json.loads(content["content"][0]["text"])


def _ago(days: float) -> str:
    return (dt_util.utcnow() - timedelta(days=days)).isoformat()


async def test_a_window_before_the_oldest_stored_state_says_so_on_a_new_install(recorder_mock, hass):
    """Two days back is inside the configured ten days, but the Recorder holds nothing that old."""
    hass.states.async_set("sensor.fresh", "1")
    await async_wait_recording_done(hass)

    body = await _body(hass, "get_history", {"entity_id": "sensor.fresh", "start_time": _ago(2)})

    assert any(warning.startswith(OLDEST) for warning in body["warnings"])
    assert not any(CONFIGURED in warning for warning in body["warnings"])
    assert body["retention"]["configured_days"] == 10 and body["retention"]["oldest_stored_state"]


async def test_a_window_the_recorder_still_holds_is_not_warned_about(recorder_mock, hass):
    """Eleven days back is past the configured ten, but the Recorder still holds twelve, as before a purge."""
    hass.states.async_set("sensor.kept", "1", timestamp=(dt_util.utcnow() - timedelta(days=12)).timestamp())
    hass.states.async_set("sensor.kept", "2")
    await async_wait_recording_done(hass)

    body = await _body(hass, "get_history", {"entity_id": "sensor.kept", "start_time": _ago(11)})

    assert not any(OLDEST in warning or CONFIGURED in warning for warning in body["warnings"])


@pytest.mark.fail_open("an unreadable oldest recorded state")
async def test_an_unreadable_oldest_state_falls_back_to_the_configured_retention(recorder_mock, hass):
    hass.states.async_set("sensor.kept", "1")
    await async_wait_recording_done(hass)

    with patch.object(recorder_queries, "read_oldest_state", side_effect=RuntimeError("no database")):
        body = await _body(hass, "get_history", {"entity_id": "sensor.kept", "start_time": _ago(11)})

    assert any(CONFIGURED in warning for warning in body["warnings"])
    assert "oldest_stored_state" not in body["retention"]


async def _meter(hass: HomeAssistant, attributes: dict) -> None:
    """Statistics metadata and six hours of rows for sensor.meter, as an energy meter leaves them."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics

    assert await async_setup_component(hass, "sensor", {})
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=6)
    hass.states.async_set("sensor.meter", "1", attributes)
    async_import_statistics(hass, {
        "mean_type": StatisticMeanType.NONE, "has_sum": True, "name": None, "source": "recorder",
        "statistic_id": "sensor.meter", "unit_class": "energy", "unit_of_measurement": "kWh",
    }, [{"start": start + timedelta(hours=i), "state": i, "sum": i} for i in range(4)])
    await async_wait_recording_done(hass)


_METER = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}


def _empty_window() -> dict:
    """A window before the meter's first row."""
    return {"entity_id": "sensor.meter", "start_time": _ago(3), "end_time": _ago(2), "period": "hour"}


async def test_a_statistic_with_no_rows_in_the_window_says_so_and_nothing_else(recorder_mock, hass):
    await _meter(hass, _METER)

    body = await _body(hass, "get_statistics", _empty_window())

    assert body["count"] == 0
    assert "This statistic has no rows in the requested window." in body["warnings"]
    assert not any("statistics check" in warning or "state_class" in warning for warning in body["warnings"])


async def test_core_statistics_issues_for_the_statistic_are_reported(recorder_mock, hass):
    """A meter whose state lost its state_class keeps its statistics; Core's check names that."""
    await _meter(hass, {"unit_of_measurement": "kWh", "device_class": "energy"})

    body = await _body(hass, "get_statistics", _empty_window())

    issues = [warning for warning in body["warnings"] if warning.startswith("Home Assistant's statistics check")]
    assert len(issues) == 1 and "state_class_removed" in issues[0]
    assert "statistic_id=" not in issues[0]


@pytest.mark.parametrize(("unit", "issue"), [("kWh", None), ("cats", "units_changed")])
async def test_a_page_with_rows_names_the_issue_a_repair_needs(recorder_mock, hass, unit, issue):
    """repair_statistic's set_unit applies to a statistic that still has rows, so its reader hears of the issue."""
    await _meter(hass, {**_METER, "unit_of_measurement": unit})
    window = {"entity_id": "sensor.meter", "start_time": _ago(1), "period": "hour"}

    body = await _body(hass, "get_statistics", window)
    issues = [warning for warning in body["warnings"] if warning.startswith("Home Assistant's statistics check")]
    assert body["count"] == 4 and [issue in warning for warning in issues] == ([] if issue is None else [True])

    first_page = await _body(hass, "get_statistics", {**window, "limit": 1})
    assert first_page["has_more"] and not any("statistics check" in warning for warning in first_page["warnings"])


async def test_an_entity_without_statistics_is_told_apart_from_an_empty_window(recorder_mock, hass):
    hass.states.async_set("sensor.plain", "1")
    await async_wait_recording_done(hass)

    body = await _body(hass, "get_statistics", {"entity_id": "sensor.plain", "start_time": _ago(1), "period": "hour"})

    assert any(warning.startswith("Home Assistant keeps no statistics under this ID") for warning in body["warnings"])
    assert not any("no rows in the requested window" in warning for warning in body["warnings"])


async def test_the_oldest_state_is_read_once_for_close_calls(hass):
    instance = MagicMock()
    instance.async_add_executor_job = AsyncMock(return_value=dt_util.utcnow())
    first = await recorder_queries.oldest_stored_state(instance, hass)
    second = await recorder_queries.oldest_stored_state(instance, hass)
    assert first == second and instance.async_add_executor_job.await_count == 1


@pytest.mark.fail_open("a recorder validation that raises")
async def test_a_validation_failure_adds_no_warning(hass):
    instance = MagicMock()
    instance.async_add_executor_job = AsyncMock(side_effect=RuntimeError("platform failed"))
    assert await recorder_queries.statistic_issue_warnings(instance, hass, "sensor.meter") == []
