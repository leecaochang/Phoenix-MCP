"""Checks of the system made at scan time: kernel stalls without System Monitor's pressure sensors,
Core's months behind the newest release, and a restart or reboot left waiting."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir, system_state
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.health import host, sections
from custom_components.phoenix_mcp.health.context import Coverage, ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore


def test_the_kernel_s_five_minute_share_is_read(tmp_path):
    (tmp_path / "memory").write_text("some avg10=1.00 avg60=2.00 avg300=3.50 total=1\nfull avg10=0.5 avg60=1 avg300=12.25 total=2\n")
    (tmp_path / "io").write_text("garbled\n")
    assert host.read_pressure("memory", "full", str(tmp_path)) == 12.25
    assert host.read_pressure("memory", "some", str(tmp_path)) == 3.5
    assert host.read_pressure("io", "full", str(tmp_path)) is None
    assert host.read_pressure("cpu", "some", str(tmp_path)) is None


async def test_stalls_now_only_where_no_sensor_watches(hass: HomeAssistant, monkeypatch):
    readings = {("memory", "full"): 25.0, ("io", "full"): 4.0}
    monkeypatch.setattr(host, "read_pressure", lambda kind, line: readings.get((kind, line)))
    covers: dict[str, Coverage] = {}
    ctx = SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()))
    [finding] = await host._pressure_now(ctx, {})
    assert (finding.problem, finding.object_id, finding.params, finding.manual) == (
        "host_pressure_now", "pressure_memory", {"kind": "memory", "percent": 25.0}, "reduce_memory")
    assert covers["system"].checked == 2
    # System Monitor's sensor watches memory: its week of history judges, not one reading.
    assert await host._pressure_now(ctx, {"memory_pressure_full_avg300": "sensor.x"}) == []


def _scan_ctx(hass: HomeAssistant, now=None) -> ScanContext:
    data = MagicMock()
    data.health_store.first_seen = {}
    ctx = ScanContext(hass, data, MagicMock(), HealthSettings(), {}, frozenset(), now or utcnow())
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return ctx


@pytest.mark.parametrize(("installed", "severity", "months"), [
    ("2026.5.2", "high", 7), ("2026.8.0", "medium", 4), ("2026.10.1", "low", None)])
async def test_core_months_behind_raise_its_update(hass: HomeAssistant, installed, severity, months):
    entry = er.async_get(hass).async_get_or_create("update", "hassio", "home_assistant_core_version_latest",
                                                    suggested_object_id="home_assistant_core_update")
    hass.states.async_set(entry.entity_id, "on", {"installed_version": installed, "latest_version": "2026.12.1"})
    ctx = _scan_ctx(hass)
    [finding] = await sections.updates(ctx)
    assert (finding.problem, finding.severity) == ("update_pending", severity)
    assert finding.evidence.get("months_behind") == months


async def test_without_an_update_entity_core_is_aged_by_the_calendar(hass: HomeAssistant):
    from custom_components.phoenix_mcp.health import outside

    if outside.series(HA_VERSION) is None:
        # A dev or beta build is ahead of every release, so the calendar never ages it.
        assert await sections.updates(_scan_ctx(hass, utcnow().replace(year=utcnow().year + 1))) == []
        return
    year, month = (int(part) for part in HA_VERSION.split(".")[:2])
    index = year * 12 + month - 1 + 4
    later = utcnow().replace(year=index // 12, month=index % 12 + 1, day=10)
    [finding] = await sections.updates(_scan_ctx(hass, later))
    assert (finding.problem, finding.severity, finding.params["months"]) == ("core_behind", "medium", 4)
    # In the first week of a month, that month's release may not be out yet.
    early = later.replace(day=3)
    assert await sections.updates(_scan_ctx(hass, early)) == []


def _repairs_ctx(hass: HomeAssistant, store: HealthStore):
    covers: dict[str, Coverage] = {}

    def ctx(now):
        return SimpleNamespace(hass=hass, now=now, key=MagicMock(), settings=HealthSettings(),
                               data=SimpleNamespace(health_store=store),
                               cover=lambda name: covers.setdefault(name, Coverage()),
                               excluded_integration=lambda domain: False, hidden_integration=lambda _domain: False,
                               hidden_entry=lambda _entry: False, shared={})
    return ctx


async def test_a_reboot_left_waiting_is_read_from_cores_system_state(hass: HomeAssistant):
    """Core 2027.1 raises no repair for it: the system state flag is the source, dated by the first scan
    that saw it, Low today and Medium once a day has gone by."""
    store = HealthStore()
    ctx = _repairs_ctx(hass, store)
    assert await sections.repairs(ctx(utcnow())) == []
    system_state.async_set_host_reboot_required(hass, True)
    [today] = await sections.repairs(ctx(utcnow()))
    assert (today.problem, today.severity, today.object_id, today.manual) == (
        "host_reboot_waiting", "low", "host_reboot", "reboot_host")
    [later] = await sections.repairs(ctx(utcnow() + timedelta(days=2)))
    assert later.severity == "medium" and later.since == today.since
    # Put off in Home Assistant, it is left alone, like a dismissed repair.
    system_state.async_dismiss(hass)
    assert await sections.repairs(ctx(utcnow() + timedelta(days=2))) == []
    # Done: the next request starts a new wait.
    system_state.async_set_host_reboot_required(hass, False)
    assert await sections.repairs(ctx(utcnow())) == [] and "host_reboot" not in store.first_seen


async def test_up_to_2026_12_the_repair_dates_the_reboot_and_is_not_reported_twice(hass: HomeAssistant):
    store = HealthStore()
    ir.async_create_issue(hass, "hassio", "reboot_required_x", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="issue_system_reboot_required")
    system_state.async_set_host_reboot_required(hass, True)
    created = ir.async_get(hass).async_get_issue("hassio", "reboot_required_x").created
    [finding] = await sections.repairs(_repairs_ctx(hass, store)(utcnow() + timedelta(days=2)))
    assert (finding.problem, finding.severity, finding.since) == ("host_reboot_waiting", "medium", created.isoformat())
    assert "host_reboot" not in store.first_seen


def test_a_backup_fix_binds_only_the_plain_call():
    """Back Up Now makes the backup Home Assistant's settings describe: a name or location of its own is refused."""
    from custom_components.phoenix_mcp.health.fixes import HEALTH_CAPS, matching_bindings
    from custom_components.phoenix_mcp.health.scan import build_scope

    finding = {"ref": "hf_backup", "name": "Backups", "fix": {"kind": "backup_create", "tool": "create_backup", "target": "backup"}}
    scope = build_scope([finding], frozenset(), MagicMock())
    assert [binding.ref for binding in matching_bindings(scope, "create_backup", {})] == ["hf_backup"]
    assert matching_bindings(scope, "create_backup", {"name": "mine"}) == ()
    assert matching_bindings(scope, "create_backup", {"agent_ids": ["backup.local"]}) == ()
    assert HEALTH_CAPS["cap_backup"] == "confirm"
