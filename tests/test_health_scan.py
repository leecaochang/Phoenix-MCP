"""A scan reads a real Core home and ranks what is wrong, one cause per finding.

Offline devices behind a failed integration fold into that integration's finding, switched-off
sections are skipped, exclusions hide what they cover, and a cancelled scan keeps what finished.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.report import build_report
from custom_components.phoenix_mcp.health.scan import build_scope, merge_partial, new_progress, run_scan
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter


@pytest.fixture
async def admin(hass: HomeAssistant):
    return await hass.auth.async_create_user("Admin", group_ids=["system-admin"])


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    yield data
    data.health.async_unload()
    if data.sensor_flush_cancel is not None:
        data.sensor_flush_cancel()


def _device(hass, entry, name, *, via=None):
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, name)}, name=name,
        **({"via_device_id": via.id} if via is not None else {}))


def _entity(hass, entry, device, domain, object_id, state, attributes=None, *, since=None):
    registry = er.async_get(hass)
    item = registry.async_get_or_create(domain, entry.domain, object_id, device_id=device.id if device else None,
                                        config_entry=entry, suggested_object_id=object_id)
    hass.states.async_set(item.entity_id, state, attributes or {}, timestamp=(since or utcnow()).timestamp())
    return item.entity_id


@pytest.fixture
def home(hass: HomeAssistant):
    long_ago = utcnow() - timedelta(days=2)
    hub_entry = MockConfigEntry(domain="hubby", title="Hubby")
    hub_entry.add_to_hass(hass)
    hub = _device(hass, hub_entry, "Hub")
    _entity(hass, hub_entry, hub, "sensor", "hub_status", "unavailable", since=long_ago)
    bulb = _device(hass, hub_entry, "Bulb", via=hub)
    _entity(hass, hub_entry, bulb, "light", "bulb", "unavailable", since=long_ago)
    remote = _device(hass, hub_entry, "Remote")
    _entity(hass, hub_entry, remote, "sensor", "remote_battery", "80")
    ok_entry = MockConfigEntry(domain="fine", title="Fine")
    ok_entry.add_to_hass(hass)
    lamp = _device(hass, ok_entry, "Lamp")
    _entity(hass, ok_entry, lamp, "light", "lamp", "on")
    _entity(hass, ok_entry, lamp, "binary_sensor", "lamp_fault", "on", {"device_class": "problem"}, since=long_ago)
    _entity(hass, ok_entry, lamp, "update", "lamp_firmware", "on",
            {"installed_version": "1.0", "latest_version": "1.1", "title": "Lamp firmware"})
    broken = MockConfigEntry(domain="broken", title="Broken cloud", state=ConfigEntryState.SETUP_ERROR)
    broken.add_to_hass(hass)
    dead = _device(hass, broken, "Cloud plug")
    _entity(hass, broken, dead, "switch", "cloud_plug", "unavailable", since=long_ago)
    ir.async_create_issue(hass, "fine", "needs_fix", is_fixable=True, severity=ir.IssueSeverity.ERROR,
                          translation_key="needs_fix")
    return {"hub": hub, "bulb": bulb, "broken": broken, "lamp": lamp}


async def _scan(hass, health, admin) -> dict:
    key = await health.health.async_start(admin.id)
    return await run_scan(hass, health, key, new_progress(key))


def _by_problem(scan: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for finding in scan["findings"]:
        out.setdefault(finding["problem"], []).append(finding)
    return out


async def test_a_scan_ranks_one_finding_per_cause(hass, health, admin, home):
    scan = await _scan(hass, health, admin)
    found = _by_problem(scan)
    # The hub is down and the bulb behind it folds into the hub's finding.
    offline = found["device_offline"]
    assert [item["name"] for item in offline] == ["Hub"] and offline[0]["affects"] == ["Bulb"]
    assert offline[0]["severity"] == "high"
    # The cloud plug's integration failed to start, so it is that finding, with a reload fix.
    broken = found["integration_broken"][0]
    assert broken["object_id"] == home["broken"].entry_id and broken["affects"] == ["Cloud plug"]
    assert broken["fix"]["kind"] == "reload_integration"
    assert found["problem_reported"][0]["severity"] == "high"
    update = found["firmware_pending"][0] if "firmware_pending" in found else found["update_pending"][0]
    assert update["fix"]["target"].startswith("update.")
    assert found["repair_open"][0]["fix"]["kind"] == "fix_repair"
    assert all(item["ref"].startswith("hf_") and item["fingerprint"] for item in scan["findings"])


async def test_the_scope_binds_each_fix_to_its_object(hass, health, admin, home):
    scan = await _scan(hass, health, admin)
    key = health.health.grant_for(admin.id)
    scope = build_scope(scan["findings"], frozenset(), key)
    assert home["broken"].entry_id in scope.write_entries
    assert any(binding.tool == "fix_repair" and binding.target.startswith("repair_") for binding in scope.bindings)
    assert any(binding.tool == "call_service" for binding in scope.bindings)


async def test_a_scan_leaves_one_summary_row_for_its_direct_reads_naming_no_entity(hass, health, admin, home):
    scan = await _scan(hass, health, admin)
    rows = [call.kwargs for call in health.audit.record.call_args_list if call.kwargs.get("method") == "health/scan"]
    assert len(rows) == 1
    row = rows[0]
    assert row["request_id"] == scan["id"] and row["resource"] == "health:scan" and row["outcome"] == "allowed"
    assert row["access_key_id"].startswith("health_") and row["ha_user_id"] == admin.id and row["client_ip"] == "health"
    assert row["payload"]["findings"] == len(scan["findings"])
    assert row["payload"]["sections"]["devices"]["status"] == "scanned" and row["payload"]["sections"]["devices"]["checked"] >= 1
    assert "light." not in str(row["payload"]) and "sensor." not in str(row["payload"])

    health.audit.record.reset_mock()
    from custom_components.phoenix_mcp.health.scan import check_section
    await check_section(hass, health, health.health.grant_for(admin.id), "devices")
    checks = [call.kwargs for call in health.audit.record.call_args_list if call.kwargs.get("method") == "health/check"]
    assert [(row["resource"], list(row["payload"]["sections"])) for row in checks] == [("health:devices", ["devices"])]


async def test_switched_off_and_excluded(hass, health, admin, home):
    health.health_store.settings.sections["problems"] = False
    health.health_store.set_exclusions({"devices": [home["hub"].id]})
    scan = await _scan(hass, health, admin)
    found = _by_problem(scan)
    assert "problem_reported" not in found
    assert scan["coverage"]["problems"]["status"] == "off"
    assert all(item["object_id"] != home["hub"].id for item in found.get("device_offline", []))


async def test_ignores_and_new_marks_in_the_report(hass, health, admin, home):
    store = health.health_store
    first = await _scan(hass, health, admin)
    store.add_scan(first)
    target = first["findings"][0]
    store.ignores[target["ref"]] = {"ref": target["ref"], "mode": "until_changed", "fingerprint": target["fingerprint"]}
    second = await _scan(hass, health, admin)
    store.add_scan(second)
    report = build_report(store, utcnow())
    row = next(item for item in report["findings"] if item["ref"] == target["ref"])
    assert row["ignored"] and not row["new"]
    assert "fingerprint" not in row


async def test_a_whole_integration_down_is_one_finding_with_a_reload(hass, health, admin):
    long_ago = utcnow() - timedelta(days=2)
    entry = MockConfigEntry(domain="meshy", title="Mesh")
    entry.add_to_hass(hass)
    for name in ("Plug A", "Plug B"):
        device = _device(hass, entry, name)
        _entity(hass, entry, device, "switch", name.lower().replace(" ", "_"), "unavailable", since=long_ago)
    found = _by_problem(await _scan(hass, health, admin))
    grouped = found["integration_devices_offline"][0]
    assert grouped["affects"] == ["Plug A", "Plug B"] and grouped["fix"]["kind"] == "reload_integration"
    assert "device_offline" not in found


def test_a_cancelled_scan_carries_what_it_did_not_finish():
    previous = {"findings": [{"ref": "a", "section": "logs"}, {"ref": "b", "section": "devices"}]}
    scan = {"findings": [{"ref": "c", "section": "devices"}],
            "coverage": {"devices": {"status": "scanned"}, "logs": {"status": "cancelled"}}}
    merged = merge_partial(scan, previous)
    assert [item["ref"] for item in merged["findings"]] == ["c", "a"]
    assert merged["findings"][1]["not_scanned"] is True


def _backup(name: str, when, agents: dict) -> dict:
    return {"backup_id": name, "name": name, "date": when.isoformat(), "agents": agents}


async def _system_findings(hass: HomeAssistant, monkeypatch, info) -> list:
    """The System section's backup finding, with backup/info answering ``info`` (or raising it)."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    async def fake_ws(_hass, command, _payload):
        assert command == "backup/info"
        if isinstance(info, Exception):
            raise info
        return info

    monkeypatch.setattr(sections, "async_ws_command", fake_ws)
    hass.config.components.add("backup")
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    return [f for f in await sections.system(ctx) if f.object_id == "backup"]


async def test_backup_age_counts_every_location_and_every_kind(hass, monkeypatch):
    """A backup on a NAS location counts like a local one, and a manual backup counts like an automatic one."""
    now = utcnow()
    nas = {"hassio.NAS_BACKUP": {"protected": True, "size": 1}}
    local = {"hassio.local": {"protected": True, "size": 1}}
    fresh = {"backups": [_backup("Automatic backup", now - timedelta(days=20), local),
                         _backup("Automatic backup 2026.11.2", now - timedelta(hours=6), nas)], "agent_errors": {}}
    assert await _system_findings(hass, monkeypatch, fresh) == []
    manual = {"backups": [_backup("Before the update", now - timedelta(days=1), local)], "agent_errors": {}}
    assert await _system_findings(hass, monkeypatch, manual) == []

    stale = {"backups": [_backup("Automatic backup", now - timedelta(days=16), nas)],
             "agent_errors": {"hassio.offsite": "unreachable"}}
    [finding] = await _system_findings(hass, monkeypatch, stale)
    assert (finding.problem, finding.severity, finding.params["days"], finding.manual) == ("backup_old", "high", 16, "check_backups")
    assert finding.evidence == {"backup_name": "Automatic backup", "backup_locations": ["hassio.NAS_BACKUP"],
                                "unreadable_locations": ["hassio.offsite"]}
    [finding] = await _system_findings(hass, monkeypatch, {"backups": [], "agent_errors": {}})
    assert (finding.problem, finding.severity) == ("backup_none", "high")


async def test_an_offline_backup_location_does_not_hide_a_recent_automatic_backup(hass, monkeypatch):
    """A NAS that is offline drops its backups from the list without an error, but Home Assistant still
    records when its last automatic backup finished: the backup is not old, its location is unreachable.
    A failed latest attempt is said plainly."""
    from types import SimpleNamespace

    from homeassistant.components.backup.const import DATA_MANAGER

    now = utcnow()
    local = {"hassio.local": {"protected": True, "size": 1}}
    old_local = {"backups": [_backup("Pre-migration", now - timedelta(days=111), local)], "agent_errors": {}}
    record = SimpleNamespace(last_completed_automatic_backup=now - timedelta(hours=5),
                             last_attempted_automatic_backup=now - timedelta(hours=5, minutes=1),
                             create_backup=SimpleNamespace(agent_ids=["hassio.NAS_BACKUP", "hassio.local"], password="secret"))
    hass.data[DATA_MANAGER] = SimpleNamespace(config=SimpleNamespace(data=record))
    # Backups are made, but the NAS holding the newest one is offline: say both, not that they are old.
    [finding] = await _system_findings(hass, monkeypatch, old_local)
    assert (finding.problem, finding.severity, finding.params["days"]) == ("backup_unreachable", "medium", 0)
    assert finding.evidence["backup_destinations"] == ["hassio.NAS_BACKUP", "hassio.local"]
    assert finding.evidence["last_automatic_backup"] == record.last_completed_automatic_backup.isoformat()
    assert "secret" not in repr(finding.evidence)
    listed = {"backups": [_backup("Automatic backup", now - timedelta(hours=5, minutes=2), local)], "agent_errors": {}}
    assert await _system_findings(hass, monkeypatch, listed) == []

    record.last_attempted_automatic_backup = now - timedelta(hours=1)
    record.last_completed_automatic_backup = now - timedelta(days=2)
    [finding] = await _system_findings(hass, monkeypatch, old_local)
    assert (finding.problem, finding.severity) == ("backup_failed", "high")
    assert finding.evidence["last_attempt"] == record.last_attempted_automatic_backup.isoformat()
    assert finding.evidence["last_automatic_backup"] == record.last_completed_automatic_backup.isoformat()


async def test_backup_check_stays_quiet_when_home_assistant_cannot_answer(hass, monkeypatch):
    """An unanswered backup/info is no evidence of missing backups."""
    from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

    assert await _system_findings(hass, monkeypatch, WsDispatchError("backup not ready")) == []


async def test_an_excluded_item_counts_once_however_many_sections_skip_it(hass):
    """Every section that reads states meets the same excluded entity, but the scan reports it once."""
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    hass.states.async_set("sensor.hidden", "1")
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(),
                      {"entities": ["sensor.hidden"]}, frozenset(), utcnow())
    for _section in range(3):
        assert list(ctx.states("sensor")) == []
    assert ctx.cover("_excluded").excluded == 1
    ctx.skip_excluded("device:abc")
    ctx.skip_excluded("device:abc")
    assert ctx.cover("_excluded").excluded == 2
