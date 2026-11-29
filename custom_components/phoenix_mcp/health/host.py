"""Health system checks of the machine Home Assistant runs on: memory, processor, heat and disk wear.

Memory, processor load and temperature are judged over the past week from System Monitor's hourly
long-term statistics, never from one reading, since the checkup itself loads the processor. Those
sensors start disabled on a new setup, so a home without that history gets only one check made at
scan time: memory almost gone, read from ``/proc/meminfo``. Swap is evidence beside memory rather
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
"""

from __future__ import annotations

from datetime import timedelta
import logging
import os
from typing import Any

from ..component_guard import supervisor_client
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
# System Monitor's sensors by their unique id, which is their key.
_SOURCES = ("memory_use_percent", "swap_use_percent", "processor_use", "load_15m", "processor_temperature")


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


def _memory(rows: list[dict[str, Any]], swap: list[dict[str, Any]] | None) -> Finding | None:
    means = _means(rows)
    hours = sum(mean >= MEMORY_FULL_PERCENT for mean in means)
    if hours < BUSY_HOURS:
        return None
    critical = sum(mean >= MEMORY_CRITICAL_PERCENT for mean in means) >= BUSY_HOURS
    evidence: dict[str, Any] = {"peak_percent": _peak(rows)}
    if swap and (swap_peak := _peak(swap)) is not None:
        evidence["swap_peak_percent"] = swap_peak
    return Finding(SYSTEM, "memory_low", "high" if critical else "medium", SYSTEM, "memory", "Memory",
                   params={"hours": hours}, evidence=evidence, manual="reduce_memory")


def _processor(use: list[dict[str, Any]] | None, load: list[dict[str, Any]] | None) -> Finding | None:
    cores = os.cpu_count() or 1
    hours = max(sum(mean >= CPU_BUSY_PERCENT for mean in _means(use or [])),
                sum(mean >= LOAD_PER_CORE * cores for mean in _means(load or [])))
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
    """Memory, processor and temperature over the past week, memory now without history, and disk wear."""
    cover = ctx.cover(SYSTEM)
    sensors = _system_monitor_sensors(ctx)
    rows = await _hourly(ctx, sorted(sensors.values())) or {}
    series = {key: rows.get(entity_id) or [] for key, entity_id in sensors.items()}
    findings: list[Finding | None] = []
    if series.get("memory_use_percent"):
        cover.checked += 1
        findings.append(_memory(series["memory_use_percent"], series.get("swap_use_percent")))
    elif (available := await ctx.hass.async_add_executor_job(read_meminfo)) is not None:
        cover.checked += 1
        if available < MEMORY_AVAILABLE_CRITICAL_PERCENT:
            findings.append(Finding(SYSTEM, "memory_low_now", "medium", SYSTEM, "memory", "Memory",
                                    params={"available_percent": round(available, 1)}, manual="reduce_memory"))
    if series.get("processor_use") or series.get("load_15m"):
        cover.checked += 1
        findings.append(_processor(series.get("processor_use"), series.get("load_15m")))
    if series.get("processor_temperature"):
        cover.checked += 1
        findings.append(_temperature(series["processor_temperature"]))
    findings.append(await _disk_wear(ctx))
    return [finding for finding in findings if finding is not None]
