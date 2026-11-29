"""Health system checks of the host: memory, processor, heat and disk wear.

A week of System Monitor's hourly statistics decides memory, processor and heat; without that
history only memory almost gone at scan time is reported. Disk wear is the Supervisor's estimate.
Disabled and excluded sensors count as absent, and a Supervisor that cannot answer is not checked.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health import host
from custom_components.phoenix_mcp.health.context import Coverage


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

    with patch.object(host, "_hourly", hourly), patch.object(host, "read_meminfo", return_value=meminfo), \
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
    client.host.info = AsyncMock(return_value=SimpleNamespace(disk_life_time=life)) if not isinstance(life, Exception) \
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


async def test_the_week_is_read_as_hourly_mean_and_max(hass):
    hass.config.components.add("recorder")
    instance = SimpleNamespace(async_add_executor_job=AsyncMock(side_effect=lambda fn: fn()))
    with patch("homeassistant.components.recorder.get_instance", return_value=instance), \
            patch("homeassistant.components.recorder.statistics.statistics_during_period",
                  return_value={"sensor.m": [{"mean": 1.0, "max": 2.0}]}) as read:
        rows = await host._hourly(_ctx(hass), ["sensor.m"])
    assert rows == {"sensor.m": [{"mean": 1.0, "max": 2.0}]}
    args = read.call_args.args
    assert args[3:] == ({"sensor.m"}, "hour", None, {"mean", "max"})
    assert await host._hourly(_ctx(hass), []) is None
