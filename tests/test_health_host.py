"""Health system checks of the host: memory, processor, heat and disk wear.

A week of System Monitor's hourly statistics decides memory, processor and heat; without that
history only memory almost gone at scan time is reported. Disk wear is the Supervisor's estimate.
Disabled and excluded sensors count as absent, and a Supervisor that cannot answer is not checked.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohasupervisor.models import AddonsStats, HomeAssistantStats, HostInfo, InstalledAddon
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.health import host
from custom_components.phoenix_mcp.health.context import Coverage


# The Supervisor's own answers, recorded from a real Home Assistant OS host.
_SUPERVISOR = Path(__file__).parent / "fixtures" / "supervisor"
_HOST = json.loads((_SUPERVISOR / "host.json").read_text())
_APP = json.loads((_SUPERVISOR / "apps.json").read_text())["addons"][0]


def _host_info(**changes) -> HostInfo:
    return HostInfo.from_dict({**_HOST["host_info"], **changes})


def _usage(model, memory_percent: float, cpu_percent: float):
    """Core's or an app's resource answer with these two readings."""
    recorded = _HOST["core_stats"] if model is HomeAssistantStats else _HOST["addon_stats"]
    return model.from_dict({**recorded, "memory_percent": memory_percent, "cpu_percent": cpu_percent})


def _app(name: str, slug: str, state: str) -> InstalledAddon:
    return InstalledAddon.from_dict({**_APP, "name": name, "slug": slug, "state": state})


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


def _ctx(hass: HomeAssistant, excluded: tuple[str, ...] = ()) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, now=utcnow(), entities=er.async_get(hass),
                           cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
                           excluded_entity=lambda entity_id: entity_id in excluded)


def _sensor(hass: HomeAssistant, key: str, *, disabled: bool = False) -> str:
    entry = er.async_get(hass).async_get_or_create(
        "sensor", "systemmonitor", key, suggested_object_id=f"system_monitor_{key}",
        disabled_by=er.RegistryEntryDisabler.INTEGRATION if disabled else None)
    return entry.entity_id


def _hours(*runs: tuple[int, float]) -> list[dict]:
    """Hourly rows: each run is (hours, mean), the max a little above the mean."""
    return [{"mean": mean, "max": mean + 2} for count, mean in runs for _ in range(count)]


async def _run(hass, rows_by_key: dict[str, list[dict]], *, meminfo: float | None = 50.0, excluded=(),
               disabled=(), supervisor=None):
    ids = {key: _sensor(hass, key, disabled=key in disabled) for key in rows_by_key}
    ctx = _ctx(hass, tuple(ids[key] for key in excluded))
    rows = {ids[key]: value for key, value in rows_by_key.items()}

    async def hourly(_ctx, statistic_ids):
        return {statistic_id: rows.get(statistic_id, []) for statistic_id in statistic_ids}

    # The kernel's stall files are the machine's own; tests/test_health_system_now.py reads them.
    with patch.object(host, "_hourly", hourly), patch.object(host, "read_meminfo", return_value=meminfo), \
            patch.object(host, "read_pressure", return_value=None), \
            patch.object(host, "supervisor_client", return_value=supervisor):
        found = await host.host_findings(ctx)
    return {f.problem: f for f in found}, ctx.covers.get("system", Coverage())


async def test_memory_nearly_full_for_a_day_of_the_week_is_reported_with_swap_beside_it(hass):
    found, cover = await _run(hass, {"memory_use_percent": _hours((30, 91.0), (100, 60.0)),
                                     "swap_use_percent": _hours((10, 99.0))})
    memory = found["memory_low"]
    assert (memory.severity, memory.params, memory.manual) == ("medium", {"hours": 30}, "reduce_memory")
    assert memory.evidence == {"peak_percent": 93.0, "swap_peak_percent": 101.0}
    assert cover.checked == 1


async def test_memory_almost_gone_for_a_day_is_high_and_fewer_hours_are_nothing(hass):
    found, _ = await _run(hass, {"memory_use_percent": _hours((24, 96.0))})
    assert found["memory_low"].severity == "high"
    found, _ = await _run(hass, {"memory_use_percent": _hours((23, 99.0), (140, 50.0))})
    assert found == {}


async def test_a_busy_processor_by_use_or_by_load_per_core(hass):
    found, _ = await _run(hass, {"processor_use": _hours((25, 95.0))})
    assert (found["cpu_busy"].params, found["cpu_busy"].evidence["peak_percent"]) == ({"hours": 25}, 97.0)
    with patch.object(host.os, "cpu_count", return_value=2):
        found, _ = await _run(hass, {"load_15m": _hours((30, 4.5))})
        assert found["cpu_busy"].evidence == {"cores": 2} and found["cpu_busy"].params == {"hours": 30}
        found, _ = await _run(hass, {"load_15m": _hours((30, 3.9))})
        assert "cpu_busy" not in found


async def test_heat_sustained_for_six_hours_is_reported(hass):
    found, _ = await _run(hass, {"processor_temperature": _hours((6, 81.0))})
    assert (found["host_hot"].severity, found["host_hot"].evidence) == ("medium", {"peak_celsius": 83.0})
    found, _ = await _run(hass, {"processor_temperature": _hours((5, 90.0), (100, 60.0))})
    assert found == {}


async def test_without_history_only_memory_almost_gone_now_is_reported(hass):
    found, cover = await _run(hass, {}, meminfo=3.2)
    assert (found["memory_low_now"].params, found["memory_low_now"].severity) == ({"available_percent": 3.2}, "medium")
    assert cover.checked == 1
    found, _ = await _run(hass, {}, meminfo=20.0)
    assert found == {}
    found, cover = await _run(hass, {}, meminfo=None)
    assert found == {} and cover.checked == 0


@pytest.mark.parametrize("how", ["disabled", "excluded", "no_rows"])
async def test_a_disabled_excluded_or_empty_sensor_counts_as_absent(hass, how):
    rows = {"memory_use_percent": [] if how == "no_rows" else _hours((48, 99.0)),
            "processor_use": [] if how == "no_rows" else _hours((48, 99.0))}
    keys = ("memory_use_percent", "processor_use")
    found, _ = await _run(hass, rows, meminfo=2.0, disabled=keys if how == "disabled" else (),
                          excluded=keys if how == "excluded" else ())
    assert set(found) == {"memory_low_now"}


def _supervisor(life):
    client = MagicMock()
    client.host.info = AsyncMock(return_value=_host_info(disk_life_time=life)) if not isinstance(life, Exception) \
        else AsyncMock(side_effect=life)
    return client


@pytest.mark.parametrize(("life", "expected"), [
    (100.0, ("high", {"used_percent": 100})), (80.0, ("medium", {"used_percent": 80})), (90.0, ("medium", {"used_percent": 90})),
    (70.0, None), (None, None),
])
async def test_disk_wear_is_the_supervisor_s_estimate_of_life_used(hass, life, expected):
    found, cover = await _run(hass, {}, supervisor=_supervisor(life))
    worn = found.get("disk_worn")
    assert ((worn.severity, worn.params) if worn else None) == expected
    if worn:
        assert worn.manual == "replace_disk"
    assert cover.checked == (1 if life is not None else 0) + 1


async def test_a_supervisor_that_cannot_answer_is_not_checked(hass):
    _found, cover = await _run(hass, {}, supervisor=_supervisor(RuntimeError("down")))
    assert cover.not_checked == 1


def test_meminfo_reads_the_kernel_s_available_memory(tmp_path):
    path = tmp_path / "meminfo"
    path.write_text("MemTotal:        4000000 kB\nMemFree:          100000 kB\nMemAvailable:     200000 kB\n")
    assert host.read_meminfo(str(path)) == 5.0
    path.write_text("MemTotal: 4000000 kB\n")
    assert host.read_meminfo(str(path)) is None
    assert host.read_meminfo(str(tmp_path / "missing")) is None


async def test_the_week_is_read_as_hourly_mean_and_max(recorder_mock, hass):
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics

    hour = utcnow().replace(minute=0, second=0, microsecond=0)
    rows = [(timedelta(days=8), 50.0), (timedelta(hours=3), 1.0), (timedelta(hours=2), 3.0)]
    async_import_statistics(hass, {
        "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": None, "source": "recorder",
        "statistic_id": "sensor.m", "unit_class": None, "unit_of_measurement": "%",
    }, [{"start": hour - ago, "mean": mean, "min": mean - 1, "max": mean + 1} for ago, mean in rows])
    await async_wait_recording_done(hass)
    read = await host._hourly(_ctx(hass), ["sensor.m"])
    assert [(row["mean"], row["max"]) for row in read["sensor.m"]] == [(1.0, 2.0), (3.0, 4.0)]
    assert {key for row in read["sensor.m"] for key in row} == {"start", "end", "mean", "max"}
    assert await host._hourly(_ctx(hass), []) is None


async def test_memory_stalls_count_as_memory_nearly_full(hass):
    found, _ = await _run(hass, {"memory_pressure_full_avg300": _hours((26, 12.0))})
    memory = found["memory_low"]
    assert (memory.params, memory.evidence["stalled_hours"], memory.severity) == ({"hours": 26}, 26, "medium")


async def test_the_disk_stalling_everything_is_a_slow_disk(hass):
    found, _ = await _run(hass, {"io_pressure_full_avg300": _hours((24, 15.0))})
    slow = found["disk_slow"]
    assert (slow.severity, slow.params, slow.manual, slow.evidence) == ("medium", {"hours": 24}, "check_disk",
                                                                       {"peak_percent": 17.0})
    found, _ = await _run(hass, {"io_pressure_full_avg300": _hours((24, 9.0))})
    assert "disk_slow" not in found


async def test_tasks_waiting_for_the_processor_count_as_busy(hass):
    found, _ = await _run(hass, {"cpu_pressure_some_avg300": _hours((30, 60.0))})
    assert found["cpu_busy"].params == {"hours": 30}


async def test_the_heaviest_apps_stand_beside_a_memory_finding(hass):
    client = MagicMock()
    client.host.info = AsyncMock(return_value=_host_info(disk_life_time=None))
    client.homeassistant.stats = AsyncMock(return_value=_usage(HomeAssistantStats, 12.34, 3.0))
    client.addons.list = AsyncMock(return_value=[
        _app("Frigate", "frigate", "started"), _app("Stopped", "stopped", "stopped"), _app("Mosquitto", "mqtt", "started")])
    stats = {"frigate": _usage(AddonsStats, 40.0, 55.5), "mqtt": _usage(AddonsStats, 1.0, 0.1)}
    client.addons.addon_stats = AsyncMock(side_effect=lambda slug: stats[slug])
    found, _ = await _run(hass, {"memory_use_percent": _hours((30, 92.0))}, supervisor=client)
    assert found["memory_low"].evidence["heaviest_apps"] == [
        {"name": "Frigate", "memory_percent": 40.0, "cpu_percent": 55.5},
        {"name": "Home Assistant", "memory_percent": 12.3, "cpu_percent": 3.0},
        {"name": "Mosquitto", "memory_percent": 1.0, "cpu_percent": 0.1}]
    # A busy processor lists the apps by the processor they use.
    stats["mqtt"] = _usage(AddonsStats, 1.0, 80.0)
    found, _ = await _run(hass, {"cpu_pressure_some_avg300": _hours((30, 60.0))}, supervisor=client)
    assert [app["name"] for app in found["cpu_busy"].evidence["heaviest_apps"]] == ["Mosquitto", "Frigate", "Home Assistant"]
    # Nothing to explain, nothing asked of the Supervisor.
    client.addons.list.reset_mock()
    await _run(hass, {"memory_use_percent": _hours((5, 92.0))}, supervisor=client)
    client.addons.list.assert_not_called()


async def test_other_disks_nearly_full_and_the_configuration_disk_left_to_its_own_check(hass):
    for mount, used in (("media", "96.0"), ("share", "91"), ("backup", "40"), ("config", "99"), ("nas", "unknown")):
        entity_id = _sensor(hass, f"disk_use_percent_{mount}")
        hass.states.async_set(entity_id, used, {"friendly_name": f"Disk usage /{mount}"})
    rows = [f for f in (await _all(hass)) if f.problem == "disk_other_full"]
    assert {f.name: (f.severity, f.params) for f in rows} == {
        "Disk usage /media": ("high", {"used_percent": 96}), "Disk usage /share": ("medium", {"used_percent": 91})}


async def _all(hass):
    with patch.object(host, "_hourly", AsyncMock(return_value={})), patch.object(host, "read_meminfo", return_value=50.0), \
            patch.object(host, "supervisor_client", return_value=None):
        return await host.host_findings(_ctx(hass))


@pytest.mark.parametrize(("platform", "key", "state", "expected"), [
    ("nut", "ups.status", "OB DISCHRG", {("ups_on_battery", "medium")}),
    ("nut", "ups.status", "OB LB", {("ups_on_battery", "high")}),
    ("nut", "ups.status", "OL RB", {("ups_battery_replace", "medium")}),
    ("nut", "ups.status", "OL CHRG", set()),
    ("apcupsd", "status", "ONBATT", {("ups_on_battery", "medium")}),
    ("apcupsd", "status", "ONLINE REPLACEBATT", {("ups_battery_replace", "medium")}),
    ("apcupsd", "status", "ONLINE", set()),
])
async def test_a_ups_on_battery_low_or_asking_for_a_battery(hass, platform, key, state, expected):
    entry = er.async_get(hass).async_get_or_create("sensor", platform, f"serial123_{key}", suggested_object_id="ups_status")
    hass.states.async_set(entry.entity_id, state, {"friendly_name": "Rack UPS"})
    found = {(f.problem, f.severity) for f in await _all(hass) if f.problem.startswith("ups_")}
    assert found == expected


async def test_open_files_rising_through_the_week(hass):
    rows = _hours((24, 400.0), (120, 600.0), (24, 900.0))
    found, cover = await _run(hass, {"process_num_fds_python3": rows})
    files = found["files_rising"]
    assert (files.name, files.params, files.severity) == ("python3", {"first": 400, "last": 900}, "low")
    found, _ = await _run(hass, {"process_num_fds_python3": _hours((168, 900.0))})
    assert "files_rising" not in found


async def test_the_machine_s_boot_time_comes_from_the_supervisor_else_system_monitor(hass):
    client = MagicMock()
    client.host.info = AsyncMock(return_value=_host_info(boot_timestamp=1_795_000_000_000_000))
    with patch.object(host, "supervisor_client", return_value=client):
        assert (await host.host_boot(_ctx(hass))).timestamp() == 1_795_000_000
    entity_id = _sensor(hass, "last_boot")
    hass.states.async_set(entity_id, "2026-11-28T06:00:00+00:00")
    with patch.object(host, "supervisor_client", return_value=None):
        assert (await host.host_boot(_ctx(hass))).isoformat() == "2026-11-28T06:00:00+00:00"


def test_days_to_full_follows_the_fill_rate_and_needs_a_week():
    falling = [(day, 30.0 - 0.5 * day) for day in range(10)]
    assert host.days_to_full(falling, 10.0) == pytest.approx(20.0)
    assert host.days_to_full(falling[:6], 10.0) is None
    assert host.days_to_full([(day, 30.0 + 0.1 * day) for day in range(10)], 10.0) is None
    assert host.days_to_full([(day, 30.0) for day in range(10)], 10.0) is None


def _disk_sensor(hass: HomeAssistant, unique_id: str, free: float) -> str:
    entity_id = er.async_get(hass).async_get_or_create("sensor", "systemmonitor", unique_id).entity_id
    hass.states.async_set(entity_id, str(free), {"unit_of_measurement": "GiB"})
    return entity_id


async def test_the_configuration_disk_fills_at_the_rate_its_free_space_falls(recorder_mock, hass):
    """The sensor whose reading matches the configuration folder's free space is that disk; another mount
    filling faster is not it, and a hidden sensor gives no forecast."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics

    config = _disk_sensor(hass, "disk_free_config", 10.2)
    media = _disk_sensor(hass, "disk_free_media", 400.0)
    hour = utcnow().replace(minute=0, second=0, microsecond=0)
    for entity_id, start, per_day in ((config, 30.0, 1.0), (media, 800.0, 20.0)):
        async_import_statistics(hass, {
            "mean_type": StatisticMeanType.ARITHMETIC, "has_sum": False, "name": None, "source": "recorder",
            "statistic_id": entity_id, "unit_class": "information", "unit_of_measurement": "GiB",
        }, [{"start": hour - timedelta(hours=ago), "mean": start - per_day * (20 - ago / 24),
             "min": 0.0, "max": 0.0} for ago in range(20 * 24, 0, -1)])
    await async_wait_recording_done(hass)
    ctx = _ctx(hass)
    ctx.shown_state = hass.states.get
    sensor, days = await host.disk_forecast(ctx, 10 * 1024**3)
    assert sensor == config and days == pytest.approx(10.0, rel=0.1)
    # Nothing matches a disk this size, so nothing is forecast.
    assert await host.disk_forecast(ctx, 200 * 1024**3) is None
    ctx.shown_state = lambda entity_id: None
    assert await host.disk_forecast(ctx, 10 * 1024**3) is None
