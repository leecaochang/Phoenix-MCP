"""The history behind a finding's chart, read from the real Recorder.

A stuck or impossible sensor, and the free space of a disk filling, gives its readings as recorded, carried to now, with the physical range
of its device class in its own unit for an impossible one; many readings fold into hourly mean,
minimum and maximum. Drop-outs and an offline device give each offline spell, one still going left
open. A chatty entity gives its state rows per hour, counted by the database. Other findings have no
history of this kind, and a home without the Recorder gets no points.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import timedelta
import logging

from homeassistant.core import HomeAssistant, State
from homeassistant.util import dt as dt_util
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
import pytest

from custom_components.phoenix_mcp.health import series


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


@pytest.fixture(autouse=True)
def quiet_sql_engine() -> Iterator[None]:
    """Keep SQL statement logging out of the run when an earlier test left INFO enabled."""
    logger = logging.getLogger("sqlalchemy.engine")
    level = logger.level
    logger.setLevel(logging.WARNING)
    yield
    logger.setLevel(level)


def _finding(problem: str, object_id: str, section: str = "silent", kind: str = "entity", **evidence) -> dict:
    return {"section": section, "problem": problem, "object_kind": kind, "object_id": object_id, "evidence": evidence}


@pytest.mark.parametrize(("finding", "kind", "entity"), [
    (_finding("reading_stuck", "sensor.t"), "reading", "sensor.t"),
    (_finding("device_drop_outs", "dev1", kind="device", entity_id="sensor.t"), "availability", "sensor.t"),
    (_finding("device_offline", "dev1", section="devices", kind="device", entities=["light.a", "light.b"]), "availability", "light.a"),
    (_finding("entity_chatty", "sensor.power", section="database"), "rate", "sensor.power"),
    (_finding("battery_low", "sensor.b", section="batteries"), "battery", "sensor.b"),
    (_finding("disk_filling", "disk", section="system", kind="system", entity_id="sensor.disk_free"), "reading", "sensor.disk_free"),
    (_finding("device_offline", "dev1", section="devices", kind="device"), "availability", None),
    (_finding("repair_open", "x.y", section="repairs", kind="repair"), None, None),
])
def test_which_findings_have_a_history_and_whose(finding, kind, entity):
    assert series.series_kind(finding) == kind
    if kind != "battery":
        assert series.series_entity(finding) == entity


async def test_a_stuck_reading_is_its_values_carried_to_now(recorder_mock, hass: HomeAssistant):
    now = dt_util.utcnow()
    for hours, value in ((100, "20.5"), (80, "unavailable"), (79, "21.0")):
        hass.states.async_set("sensor.t", value, {"unit_of_measurement": "°C", "device_class": "temperature"},
                              timestamp=(now - timedelta(hours=hours)).timestamp())
    await async_wait_recording_done(hass)
    out = await series.finding_series(hass, _finding("reading_stuck", "sensor.t"), now)
    assert out["kind"] == "reading" and out["unit"] == "°C" and "limits" not in out
    assert [point["value"] for point in out["points"]] == [20.5, None, 21.0, 21.0]
    assert out["points"][-1]["t"] == now.isoformat()


async def test_an_impossible_reading_carries_its_physical_range_in_its_own_unit(recorder_mock, hass: HomeAssistant):
    now = dt_util.utcnow()
    hass.states.async_set("sensor.h", "140", {"unit_of_measurement": "%", "device_class": "humidity"},
                          timestamp=(now - timedelta(hours=2)).timestamp())
    await async_wait_recording_done(hass)
    out = await series.finding_series(hass, _finding("reading_impossible", "sensor.h"), now)
    assert out["limits"] == {"low": 0.0, "high": 100.0}
    assert series.plausible_limits("temperature", "°F")["low"] == pytest.approx(-130.0)  # -90 °C
    assert series.plausible_limits("illuminance", "lx") == {"low": 0.0}
    assert series.plausible_limits("humidity", "g/m³") is None


def test_many_readings_fold_into_hourly_mean_minimum_and_maximum():
    now = dt_util.utcnow().replace(minute=30, second=0, microsecond=0)
    start = now - timedelta(days=1)
    states = [State("sensor.p", str(minute % 10), last_changed=start + timedelta(minutes=minute))
              for minute in range(series.MAX_POINTS + 50)]
    points = series.reading_points(states, now, start)
    assert len(points) < series.MAX_POINTS
    first = points[0]
    assert (first["min"], first["max"]) == (0.0, 9.0) and first["value"] == pytest.approx(4.5, abs=0.5)


async def test_offline_spells_end_at_the_next_real_state_and_one_still_going_stays_open(recorder_mock, hass: HomeAssistant):
    now = dt_util.utcnow()
    for hours, value in ((50, "on"), (40, "unavailable"), (39.5, "unknown"), (39, "off"), (2, "unavailable")):
        hass.states.async_set("binary_sensor.door", value, timestamp=(now - timedelta(hours=hours)).timestamp())
    await async_wait_recording_done(hass)
    out = await series.finding_series(
        hass, _finding("device_drop_outs", "dev1", kind="device", entity_id="binary_sensor.door"), now)
    assert out["kind"] == "availability" and out["end"] == now.isoformat()
    # The history starts 50 hours ago: the chart starts there, not at the 14 days it asked for, so days
    # it holds nothing for are not drawn as online.
    assert dt_util.parse_datetime(out["start"]) == pytest.approx(now - timedelta(hours=50), abs=timedelta(seconds=1))
    # No registry entry says it is newer than its history, so a spell at the start would read as cut off.
    assert "new" not in out
    spells = out["spells"]
    assert len(spells) == 2
    assert dt_util.parse_datetime(spells[0]["end"]) - dt_util.parse_datetime(spells[0]["start"]) == timedelta(hours=1)
    assert spells[1]["end"] is None


async def test_an_entity_made_where_its_history_starts_is_marked_new(recorder_mock, hass: HomeAssistant):
    """Its first spell began with it; only an entity older than its first row can have been offline before."""
    from homeassistant.helpers import entity_registry as er

    now = dt_util.utcnow()
    er.async_get(hass).async_get_or_create("binary_sensor", "demo", "new_door", suggested_object_id="new_door")
    hass.states.async_set("binary_sensor.new_door", "unavailable")
    await async_wait_recording_done(hass)
    out = await series.finding_series(
        hass, _finding("device_offline", "dev1", kind="device", entity_id="binary_sensor.new_door"), now + timedelta(minutes=1))
    assert out["new"] is True and out["spells"][0]["start"] == out["start"]


async def test_a_drop_out_finding_marks_only_the_spells_its_scan_counted(recorder_mock, hass: HomeAssistant):
    """The chart reaches further back and later than the scan; only the scan's own short spells are marked."""
    now = dt_util.utcnow()
    counted_at = now - timedelta(days=2)
    # (went offline, came back), in hours before now.
    spells = [
        (24 * 10, 24 * 10 - 0.1),  # short, but more than 7 days before the scan
        (24 * 5, 24 * 5 - 0.2),    # short, inside the scan's week: counted
        (24 * 4, 24 * 4 - 0.25),   # counted
        (24 * 3.5, 24 * 3),        # half a day: an outage, not a drop-out
        (24 * 3, 24 * 3 - 0.1),    # counted
        (24, 24 - 0.1),            # short, but after the scan
    ]
    hass.states.async_set("sensor.t", "20", timestamp=(now - timedelta(days=12)).timestamp())
    for went, back in spells:
        hass.states.async_set("sensor.t", "unavailable", timestamp=(now - timedelta(hours=went)).timestamp())
        hass.states.async_set("sensor.t", "20", timestamp=(now - timedelta(hours=back)).timestamp())
    await async_wait_recording_done(hass)
    finding = _finding("device_drop_outs", "dev1", kind="device", entity_id="sensor.t", counted_at=counted_at.isoformat())
    out = await series.finding_series(hass, finding, now)
    marked = [round((now - dt_util.parse_datetime(s["start"])).total_seconds() / 3600, 3) for s in out["spells"] if s.get("counted")]
    assert len(out["spells"]) == 6
    assert marked == [24 * 5, 24 * 4, 24 * 3]
    # A scan from before the counting time was kept marks nothing; an offline device never does.
    del finding["evidence"]["counted_at"]
    assert not any(s.get("counted") for s in (await series.finding_series(hass, finding, now))["spells"])
    offline = _finding("device_offline", "dev1", section="devices", kind="device", entity_id="sensor.t", counted_at=counted_at.isoformat())
    assert not any(s.get("counted") for s in (await series.finding_series(hass, offline, now))["spells"])


async def test_a_chatty_entity_s_rows_are_counted_per_hour(recorder_mock, hass: HomeAssistant):
    now = dt_util.utcnow()
    hour = now.replace(minute=0, second=0, microsecond=0)
    for index in range(5):
        hass.states.async_set("sensor.power", str(index), timestamp=(hour - timedelta(hours=3) + timedelta(minutes=index)).timestamp())
    hass.states.async_set("sensor.power", "9", timestamp=(hour + timedelta(seconds=1)).timestamp() if hour + timedelta(seconds=1) <= now else now.timestamp())
    await async_wait_recording_done(hass)
    out = await series.finding_series(hass, _finding("entity_chatty", "sensor.power", section="database"), now)
    counts = {point["t"]: point["count"] for point in out["points"]}
    assert len(out["points"]) == series.RATE_DAYS * 24 + 1
    assert counts[(hour - timedelta(hours=3)).isoformat()] == 5 and counts[hour.isoformat()] == 1
    assert sum(counts.values()) == 6


async def test_an_entity_the_database_never_saw_counts_nothing(recorder_mock, hass: HomeAssistant):
    now = dt_util.utcnow()
    out = await series.finding_series(hass, _finding("entity_chatty", "sensor.none", section="database"), now)
    assert {point["count"] for point in out["points"]} == {0}


async def test_without_the_recorder_there_are_no_points(hass: HomeAssistant):
    out = await series.finding_series(hass, _finding("reading_stuck", "sensor.t"), dt_util.utcnow())
    assert out == {"kind": "reading", "points": []}
    assert await series.finding_series(hass, _finding("repair_open", "x", section="repairs"), dt_util.utcnow()) is None
