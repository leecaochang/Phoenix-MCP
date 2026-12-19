"""Health system checks of the machine Home Assistant runs on: memory, processor, heat and disk wear.

Memory, processor load and temperature are judged over the past week from System Monitor's hourly
long-term statistics, never from one reading, since the checkup itself loads the processor. Those
sensors start disabled on a new setup, so a home without that history gets checks made at scan
time instead: memory almost gone, read from ``/proc/meminfo``, and memory or disk stalls over the
last five minutes from ``/proc/pressure`` for each whose System Monitor sensor is off. Swap is evidence beside memory rather
than a finding: Home Assistant OS swaps to compressed memory (zram), so a full swap alone says little.
Disk wear is the Supervisor's estimate of the system disk's rated life used (eMMC and NVMe only).

Thresholds, and why:
- Memory: an hourly mean of ``MEMORY_FULL_PERCENT`` or more is a full hour of memory pressure;
  ``BUSY_HOURS`` of them in a week is a pattern, not a spike. Above ``MEMORY_CRITICAL_PERCENT`` the
  kernel is close to stopping processes, so High.
- Processor: an hourly mean use of ``CPU_BUSY_PERCENT``, or a 15-minute load of ``LOAD_PER_CORE``
  times the core count (work queued twice over), for ``BUSY_HOURS`` in a week.
- Temperature: ``HOT_CELSIUS`` is where a Raspberry Pi 4 starts to throttle its processor (Raspberry
  Pi's documentation); most PC processors throttle higher, so a sustained mean there is hot anywhere.
- Disk wear: ``WORN_PERCENT`` of rated life used is time to plan a replacement; 100 means the
  manufacturer's endurance estimate is used up (NVMe "Percentage Used", eMMC life time type B).
- Pressure stall information (Linux PSI, System Monitor's 5-minute averages): "full" is the share
  of time every task waited at once. ``STALL_PERCENT`` of an hour (six minutes) with everything
  waiting on memory counts as memory nearly full; on the disk it is ``disk_slow``, the sign of a slow
  or failing SD card or eMMC. ``CPU_PRESSURE_PERCENT`` of the time with some task waiting for the
  processor counts as busy.
- Other disks: System Monitor's use of each mount other than the configuration disk (``disk_low``
  judges that one), Medium from ``OTHER_DISK_PERCENT``, High from ``OTHER_DISK_FULL_PERCENT``.
- Disk filling: a straight line through the daily mean of System Monitor's free space on the
  configuration disk over ``FORECAST_DAYS``, from ``FORECAST_MIN_POINTS`` days of history. The disk
  is full when the line reaches zero at today's rate; ``FILLING_DAYS`` or sooner is Low and
  ``FILLING_SOON_DAYS`` or sooner Medium. The sensor is the one whose free space matches the
  configuration folder's now, so a mount of another disk is never taken for it.
- UPS: NUT's ``ups.status`` flags and apcupsd's status words: on battery Medium, low battery High,
  a battery to replace Medium.
- Open files: System Monitor's file count for a watched process, rising by ``FILES_RISE`` times from
  the week's first day to its last and at least ``FILES_MIN``: a leak, which ends in "too many
  open files".

Which app uses the most memory or processor, from the Supervisor at scan time, is evidence beside
a memory or processor finding, never the judgement.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import os
from typing import Any

from homeassistant.const import UnitOfInformation
from homeassistant.util.unit_conversion import InformationConverter

from ..component_guard import supervisor_client
from ..time_text import parse_datetime
from .context import ScanContext
from .findings import Finding

_LOGGER = logging.getLogger(__name__)

SYSTEM = "system"
WEEK = timedelta(days=7)
MEMORY_FULL_PERCENT = 90.0
MEMORY_CRITICAL_PERCENT = 95.0
CPU_BUSY_PERCENT = 90.0
LOAD_PER_CORE = 2.0
HOT_CELSIUS = 80.0
BUSY_HOURS = 24
HOT_HOURS = 6
# A reading at scan time this low is reported without any history.
MEMORY_AVAILABLE_CRITICAL_PERCENT = 5.0
WORN_PERCENT = 80.0
WORN_OUT_PERCENT = 100.0
STALL_PERCENT = 10.0
CPU_PRESSURE_PERCENT = 50.0
OTHER_DISK_PERCENT = 90.0
OTHER_DISK_FULL_PERCENT = 95.0
FORECAST_DAYS = 30
FORECAST_MIN_POINTS = 7
FILLING_DAYS = 60
FILLING_SOON_DAYS = 14
# How close System Monitor's free space must be to the configuration folder's to be that disk, in GiB and share.
_SAME_DISK_GIB, _SAME_DISK_SHARE = 0.5, 0.02
FILES_RISE = 1.5
FILES_MIN = 500
HEAVIEST_SHOWN = 3
# Mounts the configuration disk check already judges, as System Monitor's unique id names them; the
# root mount "/" slugifies to nothing and never carries the prefix.
_CONFIG_MOUNTS = frozenset({"config", "homeassistant"})
# System Monitor's sensors by their unique id, which is their key.
_SOURCES = ("memory_use_percent", "swap_use_percent", "processor_use", "load_15m", "processor_temperature",
            "memory_pressure_full_avg300", "io_pressure_full_avg300", "cpu_pressure_some_avg300")
# NUT's status flags and apcupsd's status words: (on battery, low battery, replace battery).
_UPS_FLAGS = {"nut": ("OB", "LB", "RB"), "apcupsd": ("ONBATT", "LOWBATT", "REPLACEBATT")}
_UPS_STATUS_KEYS = {"nut": "ups.status", "apcupsd": "status"}


def _system_monitor_sensors(ctx: ScanContext) -> dict[str, str]:
    """System Monitor's enabled sensors of interest, as key to entity id, less excluded ones."""
    found = {}
    for entry in ctx.entities.entities.values():
        if (entry.platform == "systemmonitor" and entry.domain == "sensor" and entry.unique_id in _SOURCES
                and entry.disabled_by is None and not ctx.excluded_entity(entry.entity_id)):
            found[entry.unique_id] = entry.entity_id
    return found


async def _hourly(ctx: ScanContext, statistic_ids: list[str]) -> dict[str, list[dict[str, Any]]] | None:
    """The past week's hourly mean and max per statistic, or None without a Recorder."""
    hass = ctx.hass
    if not statistic_ids or "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder import statistics as recorder_stats

    def read() -> dict[str, list[dict[str, Any]]]:
        rows = recorder_stats.statistics_during_period(
            hass, ctx.now - WEEK, ctx.now, set(statistic_ids), "hour", None, {"mean", "max"})
        return {key: [dict(row) for row in value] for key, value in rows.items()}

    return await get_instance(hass).async_add_executor_job(read)


def _means(rows: list[dict[str, Any]]) -> list[float]:
    return [float(row["mean"]) for row in rows if isinstance(row.get("mean"), (int, float))]


def _peak(rows: list[dict[str, Any]]) -> float | None:
    values = [float(row["max"]) for row in rows if isinstance(row.get("max"), (int, float))]
    return round(max(values), 1) if values else None


def read_meminfo(path: str = "/proc/meminfo") -> float | None:
    """The percent of memory available now, from the kernel's own count, or None where it gives none."""
    try:
        with open(path, encoding="ascii") as handle:
            fields = {line.split(":", 1)[0]: line.split(":", 1)[1].split()[0]
                      for line in handle if ":" in line and line.split(":", 1)[1].split()}
        total, available = int(fields["MemTotal"]), int(fields["MemAvailable"])
    except (OSError, KeyError, ValueError):
        return None
    return available / total * 100 if total > 0 else None


# The kernel's pressure files read at scan time, which line each reads and which System Monitor
# sensor stands for it: the share of time every task waited. The processor is left out, since the
# checkup itself loads it.
_PRESSURE = {"memory": ("full", "memory_pressure_full_avg300", STALL_PERCENT),
             "io": ("full", "io_pressure_full_avg300", STALL_PERCENT)}
_PRESSURE_STEPS = {"memory": "reduce_memory", "io": "check_disk"}


def read_pressure(kind: str, line: str, folder: str = "/proc/pressure") -> float | None:
    """The kernel's five-minute stall share for one resource now (``avg300`` of the ``some`` or ``full``
    line), or None where the kernel keeps none. Executor only."""
    try:
        with open(f"{folder}/{kind}", encoding="ascii") as handle:
            for row in handle:
                parts = row.split()
                if parts and parts[0] == line:
                    fields = dict(part.split("=", 1) for part in parts[1:] if "=" in part)
                    return float(fields["avg300"])
    except (OSError, KeyError, ValueError):
        return None
    return None


async def _pressure_now(ctx: ScanContext, sensors: dict[str, str]) -> list[Finding]:
    """Stalls the kernel counts now, for each resource System Monitor's pressure sensor does not watch."""
    findings: list[Finding] = []
    for kind, (line, sensor, threshold) in _PRESSURE.items():
        if sensor in sensors:
            continue
        percent = await ctx.hass.async_add_executor_job(read_pressure, kind, line)
        if percent is None:
            continue
        ctx.cover(SYSTEM).checked += 1
        if percent >= threshold:
            findings.append(Finding(SYSTEM, "host_pressure_now", "medium", SYSTEM, f"pressure_{kind}",
                                    {"memory": "Memory", "io": "Disk"}[kind],
                                    params={"kind": kind, "percent": round(percent, 1)}, manual=_PRESSURE_STEPS[kind]))
    return findings


def _memory(rows: list[dict[str, Any]], swap: list[dict[str, Any]] | None,
            stall: list[dict[str, Any]] | None) -> Finding | None:
    means = _means(rows)
    stalled = sum(mean >= STALL_PERCENT for mean in _means(stall or []))
    hours = max(sum(mean >= MEMORY_FULL_PERCENT for mean in means), stalled)
    if hours < BUSY_HOURS:
        return None
    critical = sum(mean >= MEMORY_CRITICAL_PERCENT for mean in means) >= BUSY_HOURS
    evidence: dict[str, Any] = {"peak_percent": _peak(rows)} if rows else {}
    if swap and (swap_peak := _peak(swap)) is not None:
        evidence["swap_peak_percent"] = swap_peak
    if stalled:
        evidence["stalled_hours"] = stalled
    return Finding(SYSTEM, "memory_low", "high" if critical else "medium", SYSTEM, "memory", "Memory",
                   params={"hours": hours}, evidence=evidence, manual="reduce_memory")


def _processor(use: list[dict[str, Any]] | None, load: list[dict[str, Any]] | None,
               waiting: list[dict[str, Any]] | None) -> Finding | None:
    cores = os.cpu_count() or 1
    hours = max(sum(mean >= CPU_BUSY_PERCENT for mean in _means(use or [])),
                sum(mean >= LOAD_PER_CORE * cores for mean in _means(load or [])),
                sum(mean >= CPU_PRESSURE_PERCENT for mean in _means(waiting or [])))
    if hours < BUSY_HOURS:
        return None
    evidence: dict[str, Any] = {"cores": cores}
    if use and (peak := _peak(use)) is not None:
        evidence["peak_percent"] = peak
    return Finding(SYSTEM, "cpu_busy", "medium", SYSTEM, "processor", "Processor",
                   params={"hours": hours}, evidence=evidence, manual="reduce_cpu")


def _temperature(rows: list[dict[str, Any]]) -> Finding | None:
    hours = sum(mean >= HOT_CELSIUS for mean in _means(rows))
    if hours < HOT_HOURS:
        return None
    return Finding(SYSTEM, "host_hot", "medium", SYSTEM, "temperature", "Temperature",
                   params={"hours": hours}, evidence={"peak_celsius": _peak(rows)}, manual="cool_host")


def _disk_slow(rows: list[dict[str, Any]]) -> Finding | None:
    hours = sum(mean >= STALL_PERCENT for mean in _means(rows))
    if hours < BUSY_HOURS:
        return None
    return Finding(SYSTEM, "disk_slow", "medium", SYSTEM, "disk_io", "Disk",
                   params={"hours": hours}, evidence={"peak_percent": _peak(rows)}, manual="check_disk")


def _argument_sensors(ctx: ScanContext, prefix: str) -> dict[str, str]:
    """System Monitor's enabled sensors of one kind with an argument, as argument to entity id."""
    found = {}
    for entry in ctx.entities.entities.values():
        if (entry.platform == "systemmonitor" and entry.domain == "sensor" and entry.disabled_by is None
                and isinstance(entry.unique_id, str) and entry.unique_id.startswith(prefix)
                and not ctx.excluded_entity(entry.entity_id)):
            found[entry.unique_id.removeprefix(prefix)] = entry.entity_id
    return found


def _other_disks(ctx: ScanContext) -> list[Finding]:
    """Mounts other than the configuration disk that are nearly full now."""
    findings = []
    for argument, entity_id in _argument_sensors(ctx, "disk_use_percent_").items():
        state = ctx.hass.states.get(entity_id)
        try:
            used = float(state.state) if state is not None else None
        except ValueError:
            used = None
        if state is None or used is None:
            continue
        ctx.cover(SYSTEM).checked += 1
        # The argument is the mount slugified (/media is "media"); the sensor's name shows the mount itself.
        if argument in _CONFIG_MOUNTS or used < OTHER_DISK_PERCENT:
            continue
        findings.append(Finding(SYSTEM, "disk_other_full", "high" if used >= OTHER_DISK_FULL_PERCENT else "medium",
                                "entity", entity_id, state.name, params={"used_percent": round(used)},
                                manual="free_space"))
    return findings


def _config_disk_sensor(ctx: ScanContext, free_gib: float) -> str | None:
    """System Monitor's free space sensor for the configuration folder's disk: the enabled one, readable by
    the grant, whose reading now is closest to the folder's own free space and within a small margin."""
    best: tuple[float, str] | None = None
    for entry in ctx.entities.entities.values():
        unique_id = entry.unique_id
        if (entry.platform != "systemmonitor" or entry.domain != "sensor" or entry.disabled_by is not None
                or not isinstance(unique_id, str) or not (unique_id == "disk_free" or unique_id.startswith("disk_free_"))
                or ctx.excluded_entity(entry.entity_id)):
            continue
        state = ctx.shown_state(entry.entity_id)
        try:
            reading = float(state.state) if state is not None else None
        except ValueError:
            reading = None
        if reading is None or state is None or state.attributes.get("unit_of_measurement") != UnitOfInformation.GIBIBYTES:
            continue
        gap = abs(reading - free_gib)
        if gap <= max(_SAME_DISK_GIB, _SAME_DISK_SHARE * free_gib) and (best is None or gap < best[0]):
            best = (gap, entry.entity_id)
    return best[1] if best is not None else None


def days_to_full(daily_free: list[tuple[float, float]], free_gib: float) -> float | None:
    """Days until the disk is full at the rate a least-squares line through (day, free GiB) points shows,
    counted from ``free_gib`` now; None when there are too few days or the disk is not filling."""
    if len(daily_free) < FORECAST_MIN_POINTS:
        return None
    count = len(daily_free)
    mean_x = sum(x for x, _ in daily_free) / count
    mean_y = sum(y for _, y in daily_free) / count
    spread = sum((x - mean_x) ** 2 for x, _ in daily_free)
    if spread == 0:
        return None
    slope = sum((x - mean_x) * (y - mean_y) for x, y in daily_free) / spread
    if slope >= 0:
        return None
    return max(free_gib, 0.0) / -slope


async def disk_forecast(ctx: ScanContext, free_bytes: float) -> tuple[str, float] | None:
    """The configuration disk's free space sensor and the days until it is full, or None without one,
    without enough history, or while the disk is not filling."""
    hass = ctx.hass
    free_gib = free_bytes / 1024**3
    sensor = _config_disk_sensor(ctx, free_gib)
    if sensor is None or "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder import statistics as recorder_stats

    start = ctx.now - timedelta(days=FORECAST_DAYS)

    def read() -> list[dict[str, Any]]:
        rows = recorder_stats.statistics_during_period(
            hass, start, ctx.now, {sensor}, "day", {InformationConverter.UNIT_CLASS: UnitOfInformation.GIBIBYTES}, {"mean"})
        return [dict(row) for row in rows.get(sensor, [])]

    rows = await get_instance(hass).async_add_executor_job(read)
    ctx.cover(SYSTEM).checked += 1
    points = [((float(row["start"]) - start.timestamp()) / 86400, float(row["mean"])) for row in rows
              if isinstance(row.get("mean"), (int, float)) and isinstance(row.get("start"), (int, float))]
    days = days_to_full(points, free_gib)
    return (sensor, days) if days is not None else None


def _open_files(rows_by_process: dict[str, list[dict[str, Any]]]) -> list[Finding]:
    """A watched process whose open files grew steadily over the week."""
    findings = []
    for process, rows in sorted(rows_by_process.items()):
        means = _means(rows)
        if len(means) < 48:
            continue
        first, last = sum(means[:24]) / 24, sum(means[-24:]) / 24
        if last >= FILES_MIN and first > 0 and last >= FILES_RISE * first:
            findings.append(Finding(SYSTEM, "files_rising", "low", SYSTEM, f"files:{process}", process,
                                    params={"first": round(first), "last": round(last)}, manual="restart_and_watch"))
    return findings


def _ups(ctx: ScanContext) -> list[Finding]:
    """UPS units on battery, low or asking for a new battery, from NUT and apcupsd."""
    findings = []
    for entry in ctx.entities.entities.values():
        flags = _UPS_FLAGS.get(entry.platform)
        if (flags is None or entry.domain != "sensor" or entry.disabled_by is not None
                or not str(entry.unique_id).endswith("_" + _UPS_STATUS_KEYS[entry.platform])
                or ctx.excluded_entity(entry.entity_id)):
            continue
        state = ctx.hass.states.get(entry.entity_id)
        if state is None:
            continue
        ctx.cover(SYSTEM).checked += 1
        words = set(str(state.state).upper().split())
        on_battery, low, replace = (flag in words for flag in flags)
        name = state.name
        if on_battery or low:
            findings.append(Finding(SYSTEM, "ups_on_battery", "high" if low else "medium", "entity", entry.entity_id,
                                    name, params={"low": low}, manual="check_power"))
        if replace:
            findings.append(Finding(SYSTEM, "ups_battery_replace", "medium", "entity", entry.entity_id, name,
                                    manual="replace_ups_battery"))
    return findings


async def host_boot(ctx: ScanContext) -> datetime | None:
    """When the machine last started: the Supervisor's boot time, else System Monitor's last boot."""
    client = supervisor_client(ctx.hass)
    if client is not None:
        try:
            stamp = (await client.host.info()).boot_timestamp
        except Exception:  # a hint for the restart finding only
            _LOGGER.debug("The Supervisor's boot time could not be read", exc_info=True)
            stamp = None
        if isinstance(stamp, int) and stamp > 0:
            return datetime.fromtimestamp(stamp / 1_000_000, timezone.utc)
    for entry in ctx.entities.entities.values():
        if entry.platform == "systemmonitor" and entry.unique_id == "last_boot" and entry.disabled_by is None:
            state = ctx.hass.states.get(entry.entity_id)
            if state is not None and (when := parse_datetime(state.state)) is not None:
                return when
    return None


async def _app_use(ctx: ScanContext) -> list[dict[str, Any]]:
    """The memory and processor each running app, and Home Assistant itself, uses now, from the Supervisor."""
    client = supervisor_client(ctx.hass)
    if client is None:
        return []
    try:
        rows: list[dict[str, Any]] = [{"name": "Home Assistant", **_usage(await client.homeassistant.stats())}]
        for app in await client.addons.list():
            if str(getattr(app.state, "value", app.state)) == "started":
                rows.append({"name": app.name, **_usage(await client.addons.addon_stats(app.slug))})
    except Exception:  # only a hint beside a finding
        _LOGGER.debug("The Supervisor's app use could not be read", exc_info=True)
        return []
    return rows


def _usage(stats: Any) -> dict[str, float]:
    return {"memory_percent": round(float(stats.memory_percent), 1), "cpu_percent": round(float(stats.cpu_percent), 1)}


async def _disk_wear(ctx: ScanContext) -> Finding | None:
    """The Supervisor's estimate of the system disk's life used; None where it gives none."""
    client = supervisor_client(ctx.hass)
    if client is None:
        return None
    try:
        used = (await client.host.info()).disk_life_time
    except Exception:  # the Supervisor's answer is only advice here
        _LOGGER.debug("The Supervisor's host information could not be read", exc_info=True)
        ctx.cover(SYSTEM).not_checked += 1
        return None
    if not isinstance(used, (int, float)):
        return None
    ctx.cover(SYSTEM).checked += 1
    if used < WORN_PERCENT:
        return None
    return Finding(SYSTEM, "disk_worn", "high" if used >= WORN_OUT_PERCENT else "medium", SYSTEM, "disk_wear",
                   "Disk wear", params={"used_percent": round(used)}, manual="replace_disk")


async def host_findings(ctx: ScanContext) -> list[Finding]:
    """Memory, processor, heat and disk stalls over the past week, memory now without history, disk
    wear, other disks, UPS units and open files."""
    cover = ctx.cover(SYSTEM)
    sensors = _system_monitor_sensors(ctx)
    files = _argument_sensors(ctx, "process_num_fds_")
    rows = await _hourly(ctx, sorted({*sensors.values(), *files.values()})) or {}
    series = {key: rows.get(entity_id) or [] for key, entity_id in sensors.items()}
    findings: list[Finding | None] = []
    if series.get("memory_use_percent") or series.get("memory_pressure_full_avg300"):
        cover.checked += 1
        findings.append(_memory(series.get("memory_use_percent") or [], series.get("swap_use_percent"),
                                series.get("memory_pressure_full_avg300")))
    elif (available := await ctx.hass.async_add_executor_job(read_meminfo)) is not None:
        cover.checked += 1
        if available < MEMORY_AVAILABLE_CRITICAL_PERCENT:
            findings.append(Finding(SYSTEM, "memory_low_now", "medium", SYSTEM, "memory", "Memory",
                                    params={"available_percent": round(available, 1)}, manual="reduce_memory"))
    if series.get("processor_use") or series.get("load_15m") or series.get("cpu_pressure_some_avg300"):
        cover.checked += 1
        findings.append(_processor(series.get("processor_use"), series.get("load_15m"),
                                   series.get("cpu_pressure_some_avg300")))
    if series.get("processor_temperature"):
        cover.checked += 1
        findings.append(_temperature(series["processor_temperature"]))
    if series.get("io_pressure_full_avg300"):
        cover.checked += 1
        findings.append(_disk_slow(series["io_pressure_full_avg300"]))
    findings.append(await _disk_wear(ctx))
    findings.extend(await _pressure_now(ctx, sensors))
    found = [finding for finding in findings if finding is not None]
    # Which app weighs most, beside a memory or processor finding: a hint for the step to take.
    if any(finding.problem in ("memory_low", "memory_low_now", "cpu_busy", "host_pressure_now") for finding in found):
        if apps := await _app_use(ctx):
            for finding in found:
                if finding.problem in ("memory_low", "memory_low_now", "cpu_busy") or (
                        finding.problem == "host_pressure_now" and finding.params["kind"] == "memory"):
                    # By what the finding is about: an app can fill the processor with little memory.
                    use = "cpu_percent" if finding.problem == "cpu_busy" else "memory_percent"
                    finding.evidence["heaviest_apps"] = sorted(apps, key=lambda row: -float(row[use]))[:HEAVIEST_SHOWN]
    if files:
        cover.checked += len(files)
    found += _open_files({process: rows.get(entity_id) or [] for process, entity_id in files.items()})
    found += _other_disks(ctx)
    found += _ups(ctx)
    return found
