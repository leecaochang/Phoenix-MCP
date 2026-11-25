"""search_statistics and external statistics in get_statistics, against real Recorder statistics.

A utility integration records energy and cost as ``domain:name`` statistics with no entity. A key
finds and reads one when it can read a config entry of that integration; an entity's statistic
follows the entity, and a statistic whose entity no longer exists is never listed.
"""
from __future__ import annotations

from collections.abc import Iterator
import json
import logging
import uuid
from datetime import datetime, timedelta

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tool_dispatch import _call_tool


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


def _key(entities: dict[str, str] | None = None, *, pass_through: bool = False, **caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=dt_util.utcnow(), created_by="u",
        pass_through=pass_through,
        permissions=PermissionTree(entities={entity_id: PermissionNode(state=state)
                                             for entity_id, state in (entities or {}).items()}),
        **{"cap_search": "allow", **caps})


def _hour_ago(hours: int) -> datetime:
    return dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=hours)


def _import(hass: HomeAssistant, statistic_id: str, source: str, name: str | None, start: datetime,
            *, mean: bool = False) -> None:
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_add_external_statistics, async_import_statistics

    rows = [{"start": start + timedelta(hours=i), "mean": 20.0, "min": 19.0, "max": 21.0} if mean
            else {"start": start + timedelta(hours=i), "state": 2.0 + i, "sum": 2.0 + i} for i in range(3)]
    metadata = {"mean_type": StatisticMeanType.ARITHMETIC if mean else StatisticMeanType.NONE, "has_sum": not mean,
                "name": name, "source": source, "statistic_id": statistic_id,
                "unit_class": "temperature" if mean else "energy", "unit_of_measurement": "°C" if mean else "kWh"}
    (async_add_external_statistics if ":" in statistic_id else async_import_statistics)(hass, metadata, rows)


@pytest.fixture
async def utility_home(recorder_mock, hass: HomeAssistant) -> None:
    start = _hour_ago(6)
    entry = MockConfigEntry(domain="utility", title="Utility account", entry_id="utility-entry")
    entry.add_to_hass(hass)
    meter = er.async_get(hass).async_get_or_create(
        "sensor", "utility", "meter", config_entry=entry, suggested_object_id="utility_meter")
    hass.states.async_set(meter.entity_id, "5", {"unit_of_measurement": "kWh", "state_class": "total"})
    hass.states.async_set("sensor.kitchen_temp", "21", {"unit_of_measurement": "°C", "state_class": "measurement"})
    _import(hass, "utility:grid_energy", "utility", "Grid energy at 10.1.2.3", start)
    _import(hass, "orphaned:import", "orphaned", "Hand import", start)
    _import(hass, "sensor.utility_meter", "recorder", None, start)
    _import(hass, "sensor.kitchen_temp", "recorder", None, start, mean=True)
    # The entity is gone: no state and no registry entry.
    _import(hass, "sensor.gone_meter", "recorder", None, start)
    await async_wait_recording_done(hass)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _search(hass: HomeAssistant, key: AccessKeyRecord, **args) -> tuple[dict, str]:
    content, outcome, _ = await _call_tool("search_statistics", args, key, hass, None)
    return content, outcome


async def test_an_external_statistic_follows_its_integration(hass: HomeAssistant, utility_home) -> None:
    reader = _key({"sensor.utility_meter": "GREEN"})
    content, outcome = await _search(hass, reader, kind="external")
    assert outcome == "allowed", content
    rows = _body(content)["statistics"]
    assert [row["statistic_id"] for row in rows] == ["utility:grid_energy"]
    # The integration's own name for it is scrubbed like an integration title.
    assert rows[0]["name"] != "Grid energy at 10.1.2.3" and "10.1.2.3" not in json.dumps(rows)
    assert (rows[0]["source"], rows[0]["unit_class"], rows[0]["unit"], rows[0]["has_sum"]) == (
        "utility", "energy", "kWh", True)
    outsider = _key({"sensor.kitchen_temp": "GREEN"})
    content, outcome = await _search(hass, outsider, kind="external")
    assert outcome == "allowed" and _body(content)["statistics"] == [] and _body(content)["total"] == 0


async def test_a_key_that_sees_everything_finds_every_external_statistic(hass: HomeAssistant, utility_home) -> None:
    content, outcome = await _search(hass, _key(pass_through=True), kind="external")
    assert outcome == "allowed", content
    assert [row["statistic_id"] for row in _body(content)["statistics"]] == ["orphaned:import", "utility:grid_energy"]


async def test_an_orphaned_or_hidden_entity_statistic_is_never_listed(hass: HomeAssistant, utility_home) -> None:
    for key in (_key({"sensor.utility_meter": "GREEN"}), _key(pass_through=True)):
        content, outcome = await _search(hass, key, kind="entity")
        assert outcome == "allowed", content
        ids = [row["statistic_id"] for row in _body(content)["statistics"]]
        assert "sensor.gone_meter" not in ids and "sensor.utility_meter" in ids
    content, _ = await _search(hass, _key({"sensor.utility_meter": "RED"}))
    assert "sensor.utility_meter" not in json.dumps(_body(content))


@pytest.mark.parametrize(("args", "expected"), [
    ({"query": "GRID"}, ["utility:grid_energy"]),
    ({"query": "utility", "kind": "entity"}, ["sensor.utility_meter"]),
    ({"unit_class": "temperature"}, ["sensor.kitchen_temp"]),
    ({"statistic_type": "sum", "unit_class": "energy"}, ["sensor.utility_meter", "utility:grid_energy"]),
    ({"statistic_type": "mean"}, ["sensor.kitchen_temp"]),
])
async def test_filters_narrow_the_search(hass: HomeAssistant, utility_home, args, expected) -> None:
    key = _key({"sensor.utility_meter": "GREEN", "sensor.kitchen_temp": "GREEN"})
    content, outcome = await _search(hass, key, **args)
    assert outcome == "allowed", content
    assert [row["statistic_id"] for row in _body(content)["statistics"]] == expected


async def test_results_are_paged(hass: HomeAssistant, utility_home) -> None:
    key = _key({"sensor.utility_meter": "GREEN", "sensor.kitchen_temp": "GREEN"})
    first, _ = await _search(hass, key, limit=2)
    body = _body(first)
    assert (body["total"], body["count"], body["has_more"], body["next_offset"]) == (3, 2, True, 2)
    rest, _ = await _search(hass, key, limit=2, offset=2)
    assert [row["statistic_id"] for row in _body(rest)["statistics"]] == ["utility:grid_energy"]


@pytest.mark.parametrize("args", [
    {"statistic_type": "max"}, {"kind": "orphan"}, {"query": 3}, {"unit_class": ["energy"]}, {"limit": 0},
])
async def test_malformed_arguments_are_refused(hass: HomeAssistant, utility_home, args) -> None:
    _content, outcome = await _search(hass, _key(pass_through=True), **args)
    assert outcome == "invalid_request"


async def test_the_search_capability_is_required(hass: HomeAssistant, utility_home) -> None:
    _content, outcome = await _search(hass, _key({"sensor.utility_meter": "GREEN"}, cap_search="deny"))
    assert outcome == "denied"


async def test_get_statistics_reads_an_external_statistic_its_integration_allows(hass: HomeAssistant, utility_home) -> None:
    args = {"entity_id": "utility:grid_energy", "start_time": "12h", "period": "hour"}
    content, outcome, _ = await _call_tool("get_statistics", args, _key({"sensor.utility_meter": "GREEN"}), hass, None)
    assert outcome == "allowed", content
    assert "statistics_csv" in _body(content) and _body(content)["units"]
    for key in (_key({"sensor.kitchen_temp": "GREEN"}), _key({"sensor.utility_meter": "RED"})):
        content, outcome, _ = await _call_tool("get_statistics", args, key, hass, None)
        assert outcome in ("not_found", "denied") and "Statistic not found." in json.dumps(content)
    content, outcome, _ = await _call_tool("get_statistics", {**args, "entity_id": "orphaned:import"},
                                           _key({"sensor.utility_meter": "GREEN"}), hass, None)
    assert outcome == "not_found"


async def test_a_window_row_names_an_external_statistic(hass: HomeAssistant, utility_home) -> None:
    args = {"entity_id": ["utility:grid_energy", "orphaned:import"], "start_time": "12h"}
    content, outcome, _ = await _call_tool("get_statistics", args, _key({"sensor.utility_meter": "GREEN"}), hass, None)
    assert outcome == "allowed", content
    body = _body(content)
    [row] = body["entities"]
    assert row["entity_id"] == "utility:grid_energy" and row["name"] and "10.1.2.3" not in row["name"]
    assert body["not_found"] == ["orphaned:import"]
