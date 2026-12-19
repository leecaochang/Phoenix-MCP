"""A scan reads a real Core home and ranks what is wrong, one cause per finding.

Offline devices behind a failed integration fold into that integration's finding, switched-off
sections are skipped, exclusions hide what they cover, and a cancelled scan keeps what finished.
"""

from __future__ import annotations

from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.cloud.const import DATA_CLOUD
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.util.dt import utc_from_timestamp, utcnow
from pytest_homeassistant.common import MockConfigEntry, MockEntity, MockEntityPlatform

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.report import build_report
from custom_components.phoenix_mcp.health.scan import build_scope, merge_partial, new_progress, run_scan
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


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
    registry = dr.async_get(hass)
    base = {"config_entry_id": entry.entry_id, "identifiers": {(entry.domain, name)}, "name": name}
    if via is None:
        return registry.async_get_or_create(**base)
    return registry.async_get_or_create(**base, via_device_id=via.id)


def _entity(hass, entry, device, domain, object_id, state, attributes=None, *, since=None):
    registry = er.async_get(hass)
    item = registry.async_get_or_create(domain, entry.domain, object_id, device_id=device.id if device else None,
                                        config_entry=entry, suggested_object_id=object_id)
    hass.states.async_set(item.entity_id, state, attributes or {}, timestamp=(since or utcnow()).timestamp())
    return item.entity_id


@pytest.fixture
def home(hass: HomeAssistant):
    long_ago = utcnow() - timedelta(days=2)
    hub_entry = MockConfigEntry(domain="hubby", title="Hubby", state=ConfigEntryState.LOADED)
    hub_entry.add_to_hass(hass)
    hub = _device(hass, hub_entry, "Hub")
    _entity(hass, hub_entry, hub, "sensor", "hub_status", "unavailable", since=long_ago)
    bulb = _device(hass, hub_entry, "Bulb", via=hub)
    _entity(hass, hub_entry, bulb, "light", "bulb", "unavailable", since=long_ago)
    remote = _device(hass, hub_entry, "Remote")
    _entity(hass, hub_entry, remote, "sensor", "remote_battery", "80")
    ok_entry = MockConfigEntry(domain="fine", title="Fine", state=ConfigEntryState.LOADED)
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
    # Each affected device's id beside its name, so the panel can link it.
    assert offline[0]["affects_ids"] == [home["bulb"].id]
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


async def test_a_problem_sensor_names_its_integration_and_its_device_readings(hass, health, admin, home):
    lamp_entry = next(entry for entry in hass.config_entries.async_entries("fine"))
    power = _entity(hass, lamp_entry, home["lamp"], "sensor", "lamp_power", "12.5", {"unit_of_measurement": "W"})
    secret = _entity(hass, lamp_entry, home["lamp"], "sensor", "lamp_secret", "7")
    gone = _entity(hass, lamp_entry, home["lamp"], "sensor", "lamp_gone", "unavailable")
    health.health_store.set_exclusions({"entities": [secret]})
    scan = await _scan(hass, health, admin)
    reported = _by_problem(scan)["problem_reported"][0]
    assert reported["evidence"]["entry"] == "Fine"
    readings = {item["entity_id"]: item for item in reported["evidence"]["readings"]}
    # Sensors only: never the light, the excluded sensor or one that cannot be read, nor the problem sensor itself.
    assert set(readings) == {power}
    assert readings[power]["state"] == "12.5" and readings[power]["unit"] == "W"
    assert gone not in readings and reported["object_id"] not in readings
    # Without the recorder the age is the live state's own, two days here.
    assert reported["params"]["hours"] >= 47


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
    # The section the model judges is read again through its own path, and leaves its row too.
    await check_section(hass, health, health.health.grant_for(admin.id), "control")
    checks = [call.kwargs["resource"] for call in health.audit.record.call_args_list if call.kwargs.get("method") == "health/check"]
    assert checks == ["health:devices", "health:control"]


async def test_switched_off_and_excluded(hass, health, admin, home):
    health.health_store.settings.sections["problems"] = False
    health.health_store.set_exclusions({"devices": [home["hub"].id]})
    scan = await _scan(hass, health, admin)
    found = _by_problem(scan)
    assert "problem_reported" not in found
    assert scan["coverage"]["problems"]["status"] == "off"
    assert all(item["object_id"] != home["hub"].id for item in found.get("device_offline", []))


@pytest.mark.parametrize("on", [True, False])
async def test_a_section_switched_off_reports_no_hidden_item_either(hass, health, admin, home, on):
    hass.states.async_set("sensor.lock_battery", "15", {"device_class": "battery"})
    health.health_store.settings.sections["batteries"] = on
    with patch("custom_components.phoenix_mcp.health.scan.prohibited_entities",
               AsyncMock(return_value=frozenset({"sensor.lock_battery"}))):
        scan = await _scan(hass, health, admin)
    assert scan["coverage"]["batteries"]["status"] == ("scanned" if on else "off")
    assert ("protected_battery_low" in _by_problem(scan)) is on


async def test_a_hidden_button_event_or_phone_is_not_offline_and_a_hidden_sensor_is(hass, health, admin):
    """What is offline by design stays quiet hidden by a guardrail too; its battery is still read."""
    entry = MockConfigEntry(domain="vault", title="Vault", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    phone = MockConfigEntry(domain="mobile_app", title="Phone", state=ConfigEntryState.LOADED)
    phone.add_to_hass(hass)
    since = utcnow() - timedelta(days=2)
    device = _device(hass, entry, "Panel")
    hidden = [_entity(hass, entry, device, domain, domain, "unavailable", since=since)
              for domain in ("button", "event", "device_tracker", "sensor")]
    hidden += [_entity(hass, phone, None, "sensor", "phone_steps", "unavailable", since=since),
               _entity(hass, phone, None, "sensor", "phone_battery", "9", {"device_class": "battery"})]
    with patch("custom_components.phoenix_mcp.health.scan.prohibited_entities", AsyncMock(return_value=frozenset(hidden))):
        found = _by_problem(await _scan(hass, health, admin))
    assert [item["object_id"] for item in found["protected_offline"]] == ["sensor.sensor"]
    assert [item["object_id"] for item in found["protected_battery_low"]] == ["sensor.phone_battery"]


async def _dead(hass, platform: str, name: str, *, domain: str = "sensor", entry=None, days: float = 10,
                state: str = "unavailable", unique: bool = True, attributes=None, **registered) -> str:
    """An entity on no device that its platform really added to Home Assistant, then in one state for days."""
    added = MockEntityPlatform(hass, domain=domain, platform_name=platform)
    added.config_entry = entry
    await added.async_add_entities([MockEntity(name=name, unique_id=f"{platform}_{name}" if unique else None, available=False)])
    entity_id = f"{domain}.{name.lower().replace(' ', '_')}"
    if registered:
        er.async_get(hass).async_update_entity(entity_id, **registered)
    hass.states.async_remove(entity_id)
    hass.states.async_set(entity_id, state, attributes or {}, timestamp=(utcnow() - timedelta(days=days)).timestamp())
    return entity_id


async def test_an_entity_on_no_device_unavailable_for_a_week_is_reported(hass, health, admin):
    """Registered or not, set up from YAML or by a running integration; its age is how long it has been gone."""
    entry = MockConfigEntry(domain="weather_site", title="Weather Site", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    await _dead(hass, "rest", "River Level")
    await _dead(hass, "command_line", "Disk Health", unique=False)
    await _dead(hass, "weather_site", "Forecast Rain", entry=entry)
    found = {item["object_id"]: item for item in _by_problem(await _scan(hass, health, admin))["entity_unavailable"]}
    assert sorted(found) == ["sensor.disk_health", "sensor.forecast_rain", "sensor.river_level"]
    river = found["sensor.river_level"]
    assert (river["severity"], river["manual"], river["fix"], river["params"]["integration"]) == (
        "low", "check_entity_source", None, "rest")
    assert 239 <= river["params"]["hours"] <= 241
    assert found["sensor.forecast_rain"]["evidence"] == {"entry": "Weather Site"}


async def test_an_entity_on_no_device_is_left_alone_when_something_else_explains_it(hass, health, admin):
    failed = MockConfigEntry(domain="weather_site", title="Weather Site", state=ConfigEntryState.SETUP_RETRY)
    failed.add_to_hass(hass)
    await _dead(hass, "rest", "Since Yesterday", days=6)
    await _dead(hass, "rest", "Not Known Yet", state="unknown")
    await _dead(hass, "rest", "Restart Router", domain="button")
    await _dead(hass, "rest", "Hidden Level", hidden_by=er.RegistryEntryHider.USER)
    await _dead(hass, "rest", "Left Behind", attributes={"restored": True})
    await _dead(hass, "ping", "Laptop Round Trip")
    await _dead(hass, "derivative", "Rain Rate")
    await _dead(hass, "bayesian", "In Bed", domain="binary_sensor")
    await _dead(hass, "automation", "Broken Config", domain="automation")
    await _dead(hass, "weather_site", "Forecast Rain", entry=failed)
    # Nothing provides a state set through the API, so nothing can be checked.
    hass.states.async_set("sensor.by_hand", "unavailable", timestamp=(utcnow() - timedelta(days=10)).timestamp())
    assert "entity_unavailable" not in _by_problem(await _scan(hass, health, admin))


async def test_a_hidden_device_with_a_battery_gets_the_longer_wait(hass, health, admin):
    """Two hours offline is past the hour any device gets, and short of the four one with a battery gets."""
    entry = MockConfigEntry(domain="vault", title="Vault", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    since = utcnow() - timedelta(hours=2)
    wired = _entity(hass, entry, _device(hass, entry, "Siren"), "switch", "siren", "unavailable", since=since)
    lock = _device(hass, entry, "Lock")
    powered = _entity(hass, entry, lock, "lock", "door", "unavailable", since=since)
    er.async_get(hass).async_get_or_create("sensor", "vault", "battery", device_id=lock.id, config_entry=entry,
                                           original_device_class="battery")
    with patch("custom_components.phoenix_mcp.health.scan.prohibited_entities",
               AsyncMock(return_value=frozenset({wired, powered}))):
        scan = await _scan(hass, health, admin)
    assert [item["object_id"] for item in _by_problem(scan)["protected_offline"]] == [wired]


async def test_a_repair_an_edition_offers_keeps_the_step_it_replaces(hass, health, admin, home):
    """The report of an edition without that repair shows the step again, and offers nothing it cannot run."""
    async def offer(_hass, _data, findings):
        for finding in findings:
            if finding.problem == "device_offline":
                finding.fix, finding.manual = {"kind": "security_of_another_edition", "target": "x:y"}, None

    with patch("custom_components.phoenix_mcp.health.scan.HEALTH_FINDING_FIXERS", [offer]):
        scan = await _scan(hass, health, admin)
    health.health_store.add_scan(scan)
    rows = {row["problem"]: row for row in build_report(health.health_store, utcnow())["findings"]}
    offline = rows["device_offline"]
    assert (offline["fix"], offline["fixable"], offline["manual"]) == (None, False, "device_visit")
    reload = rows["integration_broken"]
    assert reload["fixable"] and reload["fix"]["kind"] == "reload_integration"
    key = health.health.grant_for(admin.id)
    result, _outcome, _ = await run_get_finding({"ref": offline["ref"]}, key, hass, health)
    body = json.loads(result["content"][0]["text"])
    assert body["fix"] is None and body["manual"] == "device_visit"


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
    entry = MockConfigEntry(domain="meshy", title="Mesh", state=ConfigEntryState.LOADED)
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


def test_a_carried_finding_keeps_its_verdict_but_not_a_reason_in_another_language_or_a_stale_cause():
    from custom_components.phoenix_mcp.health.language import drop_other_language
    previous = {"language": "zh-Hans", "findings": [
        {"ref": "a", "section": "logs", "triage": {"verdict": "real", "reason": "棚屋灯离线。", "cause": 2}}]}
    coverage = {"logs": {"status": "timed_out"}}
    merged = merge_partial({"findings": [], "coverage": coverage}, previous)
    assert merged["findings"][0]["triage"] == {"verdict": "real", "reason": "棚屋灯离线。", "language": "zh-Hans"}
    # A Japanese review drops the Chinese reason; a Chinese one keeps it.
    japanese = {**merged, "language": "ja", "findings": [dict(f) for f in merged["findings"]]}
    drop_other_language(japanese)
    assert japanese["findings"][0]["triage"] == {"verdict": "real", "reason": "", "language": "zh-Hans"}
    chinese = {**merged, "language": "zh-Hans", "findings": [dict(f) for f in merged["findings"]]}
    drop_other_language(chinese)
    assert chinese["findings"][0]["triage"]["reason"] == "棚屋灯离线。"
    # Carried again, it keeps the language its reason was first written in.
    again = merge_partial({"findings": [], "coverage": coverage}, {**merged, "language": "ja"})
    assert again["findings"][0]["triage"]["language"] == "zh-Hans"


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


async def test_a_backup_of_apps_alone_does_not_count_as_a_backup_of_the_home(hass, monkeypatch):
    """An app update makes a backup of that app alone; it restores no home, so it never hides that
    automatic backups stopped."""
    now = utcnow()
    local = {"hassio.local": {"protected": True, "size": 1}}
    info = {"backups": [_backup("Automatic backup 2026.11.3", now - timedelta(days=16), local),
                        {**_backup("Music Assistant 2.10.13", now - timedelta(days=7), local),
                         "homeassistant_included": False, "database_included": False}], "agent_errors": {}}
    [finding] = await _system_findings(hass, monkeypatch, info)
    assert (finding.problem, finding.severity, finding.params["days"]) == ("backup_old", "high", 16)
    assert finding.evidence["backup_name"] == "Automatic backup 2026.11.3"
    # A backup that says it holds Home Assistant counts, as one that says nothing does.
    info["backups"][1]["homeassistant_included"] = True
    assert await _system_findings(hass, monkeypatch, info) == []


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
    # Nothing says how automatic backups are set up, so the step stays the general one.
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
    assert (finding.problem, finding.severity, finding.manual) == ("backup_failed", "high", "backup_see_failure")
    assert finding.evidence["last_attempt"] == record.last_attempted_automatic_backup.isoformat()
    assert finding.evidence["last_automatic_backup"] == record.last_completed_automatic_backup.isoformat()


@pytest.mark.parametrize(("configured", "recurrence", "schedule", "step"), [
    (False, "never", "not_set_up", "backup_set_up"),
    (True, "never", "off", "backup_turn_on"),
    (True, "daily", "scheduled", "backup_check_schedule"),
    # Home Assistant's scheduler runs a daily schedule even when its settings page says automatic backups
    # were never set up, so that schedule has stopped running.
    (False, "daily", "scheduled", "backup_check_schedule"),
])
async def test_an_old_backup_says_how_automatic_backups_are_set_up(hass, monkeypatch, configured, recurrence, schedule, step):
    """Never set up, turned off, or scheduled but not running: each has its own step."""
    from types import SimpleNamespace

    from homeassistant.components.backup.config import ScheduleRecurrence
    from homeassistant.components.backup.const import DATA_MANAGER

    now = utcnow()
    record = SimpleNamespace(last_completed_automatic_backup=now - timedelta(days=20),
                             last_attempted_automatic_backup=now - timedelta(days=20),
                             automatic_backups_configured=configured,
                             schedule=SimpleNamespace(recurrence=ScheduleRecurrence(recurrence)),
                             create_backup=SimpleNamespace(agent_ids=["hassio.NAS_BACKUP"]))
    hass.data[DATA_MANAGER] = SimpleNamespace(config=SimpleNamespace(data=record))
    nas = {"hassio.NAS_BACKUP": {"protected": True, "size": 1}}
    [finding] = await _system_findings(hass, monkeypatch, {"backups": [_backup("Automatic backup", now - timedelta(days=20), nas)],
                                                           "agent_errors": {}})
    assert (finding.problem, finding.params["schedule"], finding.manual) == ("backup_old", schedule, step)
    # With somewhere for backups to go, one can be made now beside the step; never set up, there is nowhere.
    expected = None if schedule == "not_set_up" else {"kind": "backup_create", "tool": "create_backup", "target": "backup"}
    assert finding.fix == expected


@pytest.mark.parametrize(("changes", "supervised", "expected"), [
    ({}, True, set()),
    ({"include_database": False}, True, {"backup_no_database"}),
    ({"include_all_addons": False}, True, {"backup_no_apps"}),
    # Some apps were chosen, or there is no Supervisor to have any.
    ({"include_all_addons": False, "include_addons": ["core_mosquitto"]}, True, set()),
    ({"include_all_addons": False}, False, set()),
    # Nothing is made on a schedule, which has a finding of its own.
    ({"include_database": False, "schedule": "never"}, True, set()),
])
async def test_what_automatic_backups_leave_out(hass, monkeypatch, changes, supervised, expected):
    """Read from the backup integration's own settings."""
    from homeassistant.components.backup.const import DATA_MANAGER
    from homeassistant.setup import async_setup_component
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    assert await async_setup_component(hass, "backup", {})
    now = utcnow()
    config = hass.data[DATA_MANAGER].config
    recurrence = type(config.data.schedule.recurrence)
    config.data.schedule.recurrence = recurrence(changes.get("schedule", "daily"))
    config.data.create_backup.agent_ids = ["cloud.cloud"]
    config.data.create_backup.include_all_addons = True
    for key in changes.keys() - {"schedule"}:
        setattr(config.data.create_backup, key, changes[key])
    config.data.last_completed_automatic_backup = config.data.last_attempted_automatic_backup = now

    async def newest(_hass):
        return {"date": now.isoformat(), "name": "Automatic backup", "agents": ["cloud.cloud"]}, [], 0

    monkeypatch.setattr(sections, "_newest_backup", newest)
    monkeypatch.setattr(sections, "_database_is_a_file", lambda _hass: True)
    monkeypatch.setattr(sections, "is_hassio", lambda _hass: supervised)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    found = [f for f in await sections.system(ctx) if f.problem.startswith("backup_")]
    assert {f.problem for f in found} == expected and all(f.severity == "low" for f in found)


async def test_backups_kept_only_on_the_home_assistant_server_are_their_own_finding(hass, monkeypatch):
    """Where automatic backups go decides; with none set up, where the newest backup is. A location off the
    server anywhere among them is enough."""
    from types import SimpleNamespace

    from homeassistant.components.backup.const import DATA_MANAGER
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    now = utcnow()
    local = {"hassio.local": {"protected": True, "size": 1}}
    fresh = {"backups": [_backup("Automatic backup", now - timedelta(hours=3), local)], "agent_errors": {}}

    async def scan(agent_ids):
        hass.data[DATA_MANAGER] = SimpleNamespace(config=SimpleNamespace(data=SimpleNamespace(
            last_completed_automatic_backup=now - timedelta(hours=3), last_attempted_automatic_backup=now - timedelta(hours=3),
            automatic_backups_configured=True, schedule=None, create_backup=SimpleNamespace(agent_ids=agent_ids))))

        async def fake_ws(_hass, _command, _payload):
            return fresh

        monkeypatch.setattr(sections, "async_ws_command", fake_ws)
        hass.config.components.add("backup")
        ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
        return [f for f in await sections.system(ctx) if f.problem == "backup_on_server"]

    [finding] = await scan(["hassio.local"])
    assert (finding.severity, finding.object_id, finding.manual) == ("low", "backup_storage", "backup_store_elsewhere")
    assert finding.evidence == {"backup_locations": ["hassio.local"]}
    assert await scan(["hassio.local", "hassio.NAS_BACKUP"]) == []
    assert await scan(["cloud.cloud"]) == []
    # No automatic backups set up: the newest backup's own location decides.
    assert len(await scan([])) == 1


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


@pytest.mark.parametrize(("evidence", "manual"), [
    ({"reason": "rechargeable"}, "charge_battery"),
    ({"battery_type": "Rechargeable"}, "charge_battery"),
    ({"replacements": ["2026-10-01T00:00:00+00:00"]}, "replace_battery"),
    ({"battery_type": "CR2032"}, "replace_battery"),
    ({"reason": "not_draining", "replacements": []}, "charge_or_replace_battery"),
    ({}, "charge_or_replace_battery"),
])
async def test_a_battery_step_is_charge_replace_or_either_by_what_the_scan_knows(hass: HomeAssistant, evidence, manual):
    """Charging seen or a rechargeable type: charge. A swap seen or a cell type: replace. Neither known: either."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    hass.states.async_set("sensor.headset_battery", "8", {"device_class": "battery", "unit_of_measurement": "%"})
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    finding = sections._battery_finding(ctx, hass.states.get("sensor.headset_battery"), "battery_low", "high", {"level": 8}, evidence)
    assert finding.manual == manual


async def test_a_battery_low_switch_is_left_out_when_its_device_reports_a_level(hass: HomeAssistant, monkeypatch):
    """One battery, one finding: the level wins over the device's own low switch; a switch alone still counts."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    door = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", "door")})
    plug = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", "plug")})
    for unique_id, entity_id, device in (("lvl", "sensor.door_battery", door), ("low", "binary_sensor.door_battery_low", door),
                                         ("low2", "binary_sensor.plug_battery_low", plug)):
        domain, object_id = entity_id.split(".")
        entities.async_get_or_create(domain, "zha", unique_id, suggested_object_id=object_id, device_id=device.id)
    hass.states.async_set("sensor.door_battery", "5", {"device_class": "battery", "unit_of_measurement": "%"})
    hass.states.async_set("binary_sensor.door_battery_low", "on", {"device_class": "battery"})
    hass.states.async_set("binary_sensor.plug_battery_low", "on", {"device_class": "battery"})

    async def no_history(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(sections, "_daily_statistics", no_history)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    ctx.states = lambda: [hass.states.get(e) for e in ("sensor.door_battery", "binary_sensor.door_battery_low", "binary_sensor.plug_battery_low")]
    found = {(f.object_id, f.problem) for f in await sections.batteries(ctx)}
    assert ("sensor.door_battery", "battery_low") in found
    assert ("binary_sensor.door_battery_low", "battery_low_reported") not in found
    assert ("binary_sensor.plug_battery_low", "battery_low_reported") in found


async def test_a_reading_outside_the_usual_range_says_how_long_it_has_held(hass: HomeAssistant, monkeypatch):
    """An oven probe at 250 C for six days: the finding carries how long, so the review can tell a stuck probe from an oven in use."""
    from datetime import timedelta

    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    probe = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", "probe")})
    er.async_get(hass).async_get_or_create("sensor", "zha", "oven", suggested_object_id="oven_probe", device_id=probe.id,
                                           original_device_class="temperature")
    now = utcnow()
    held = now - timedelta(days=6)
    hass.states.async_set("sensor.oven_probe", "250", {"device_class": "temperature", "unit_of_measurement": "°C"},
                          timestamp=held.timestamp())

    async def no_history(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(sections, "_significant_history", no_history)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), now)
    ctx.states = lambda domain=None: [hass.states.get("sensor.oven_probe")]
    found = [f for f in await sections.silent(ctx) if f.problem == "reading_impossible"]
    assert len(found) == 1
    assert found[0].params["hours"] == 144 and found[0].params["value"] == "250"
    assert found[0].since == hass.states.get("sensor.oven_probe").last_changed.isoformat()

    # A restart resets last_changed: the recorded history still says how long the value has held.
    from homeassistant.core import State

    hass.states.async_set("sensor.oven_probe", "250", {"device_class": "temperature", "unit_of_measurement": "°C"},
                          force_update=True, timestamp=(now - timedelta(minutes=5)).timestamp())
    history = [State("sensor.oven_probe", "180", last_changed=now - timedelta(days=8)),
               State("sensor.oven_probe", "250", last_changed=held),
               State("sensor.oven_probe", "unavailable", last_changed=now - timedelta(minutes=6)),
               State("sensor.oven_probe", "250", last_changed=now - timedelta(minutes=5))]

    async def recorded(*_args, **_kwargs):
        return {"sensor.oven_probe": history}

    monkeypatch.setattr(sections, "_significant_history", recorded)
    found = [f for f in await sections.silent(ctx) if f.problem == "reading_impossible"]
    assert found[0].params["hours"] == 144 and found[0].since == held.isoformat()


async def test_a_ph_reading_off_its_scale_is_reported_and_a_normal_one_is_not(hass: HomeAssistant, monkeypatch):
    """A pH sensor is a silence candidate, so a value outside 0 to 14 is an impossible reading."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    for name, value in (("pond", "15.2"), ("pool", "7.4")):
        device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", name)})
        registry.async_get_or_create("sensor", "zha", name, suggested_object_id=f"{name}_ph", device_id=device.id,
                                     original_device_class="ph")
        hass.states.async_set(f"sensor.{name}_ph", value, {"device_class": "ph"})

    async def no_history(*_args, **_kwargs):
        return {}

    monkeypatch.setattr(sections, "_significant_history", no_history)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    ctx.states = lambda domain=None: [hass.states.get("sensor.pond_ph"), hass.states.get("sensor.pool_ph")]
    found = [f for f in await sections.silent(ctx) if f.problem == "reading_impossible"]
    assert [f.object_id for f in found] == ["sensor.pond_ph"]
    assert found[0].params["value"] == "15.2"


@pytest.mark.parametrize(("platform", "restart"), [("marketplace", True), ("hacs", True), ("zwave_js", False)])
async def test_an_update_installed_through_the_marketplace_waits_for_a_restart(hass: HomeAssistant, platform, restart):
    """Home Assistant's Marketplace, like HACS before it, applies a custom integration's update at the next start."""
    from types import SimpleNamespace

    er.async_get(hass).async_get_or_create("update", platform, "repo1", suggested_object_id="loona_update")
    finding = {"object_id": "update.loona_update"}
    assert HealthManager._needs_restart(SimpleNamespace(hass=hass), finding) is restart


async def test_an_idle_automation_waiting_on_healthy_sensors_is_not_reported_but_a_dead_trigger_is(hass: HomeAssistant, monkeypatch):
    """A door that seldom opens is no problem, nor is one seldom left open at sunset; a trigger sensor that
    is down is, and it is named."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    now = utcnow()

    def sensor(name, state, *, reported_days=0, battery_days=None):
        device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", name)}, name=name)
        door = entities.async_get_or_create("binary_sensor", "zha", f"{name}_door", suggested_object_id=f"{name}_door", device_id=device.id)
        hass.states.async_set(door.entity_id, state, {"friendly_name": f"{name} door"},
                              timestamp=(now - timedelta(days=reported_days)).timestamp())
        if battery_days is not None:
            battery = entities.async_get_or_create("sensor", "zha", f"{name}_battery", suggested_object_id=f"{name}_battery", device_id=device.id)
            hass.states.async_set(battery.entity_id, "80", timestamp=(now - timedelta(days=battery_days)).timestamp())
        return door.entity_id, device.id

    quiet, _ = sensor("office", "off", reported_days=90, battery_days=1)     # unchanged for months; its battery still reports
    dead, _ = sensor("garage", "unavailable", reported_days=20)
    silent, _ = sensor("loft", "off", reported_days=90, battery_days=60)    # the whole device has gone quiet
    _, keypad = sensor("hall", "off", reported_days=90, battery_days=2)
    hidden, _ = sensor("vault", "off", reported_days=90, battery_days=1)
    configs = [
        {"id": "a_quiet", "triggers": [{"trigger": "state", "entity_id": quiet, "to": "on"}]},
        {"id": "a_dead", "triggers": [{"trigger": "state", "entity_id": [dead]}]},
        {"id": "a_silent", "triggers": [{"trigger": "state", "entity_id": silent}]},
        {"id": "a_clock", "triggers": [{"trigger": "time", "at": "07:00"}]},
        {"id": "a_device", "triggers": [{"platform": "device", "device_id": keypad, "domain": "zha", "type": "opened"}]},
        {"id": "a_hidden", "triggers": [{"trigger": "state", "entity_id": hidden}]},
        # Fires each evening; Home Assistant marks it triggered only when the door is found open.
        {"id": "a_sunset", "triggers": [{"event": "sunset", "offset": "-00:10:00", "trigger": "sun"},
                                        {"event": "sunset", "offset": "+01:00:00", "trigger": "sun"}],
         "conditions": [{"condition": "state", "entity_id": quiet, "state": "on", "for": {"minutes": 20}}]},
        {"id": "a_pattern", "trigger": [{"platform": "time_pattern", "minutes": "/5"}], "condition": [{"condition": "template"}]},
        {"id": "a_morning", "triggers": [{"trigger": "time", "at": ["07:00", "19:30:00"]}], "conditions": [{"condition": "sun"}]},
        {"id": "a_alarm_time", "triggers": [{"trigger": "time", "at": "input_datetime.alarm"}], "conditions": [{"condition": "sun"}]},
        {"id": "a_sunset_dead", "triggers": [{"trigger": "sun", "event": "sunset"}, {"trigger": "state", "entity_id": dead}],
         "conditions": [{"condition": "sun"}]},
    ]
    last = (now - timedelta(days=91)).isoformat()
    for cfg in configs:
        hass.states.async_set(f"automation.{cfg['id']}", "on", {"id": cfg["id"], "last_triggered": last, "friendly_name": cfg["id"]})
    monkeypatch.setattr(sections, "_domain_entries", lambda _hass, domain: (configs if domain == "automation" else [], []))
    monkeypatch.setattr(sections, "_restore_saved_traces", AsyncMock())
    monkeypatch.setattr(sections, "_trace_overview", lambda *_a: ({"content": [{"text": "{}"}]}, None, None))
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(automation_idle_days=60), {}, frozenset(), now)
    monkeypatch.setattr(ctx, "readable", lambda entity_id: entity_id != hidden)
    monkeypatch.setattr(ctx, "states", lambda domain=None: (s for s in hass.states.async_all(domain) if s.entity_id.startswith("automation.")))
    found = {f.object_id: f for f in await sections.automations(ctx)}
    assert not {"automation.a_quiet", "automation.a_device", "automation.a_sunset", "automation.a_pattern",
                "automation.a_morning"} & set(found)
    assert found["automation.a_sunset_dead"].problem == "automation_trigger_down"
    down = found["automation.a_dead"]
    assert (down.problem, down.severity, down.params, down.manual) == ("automation_trigger_down", "medium", {"trigger": "garage door"}, "device_visit")
    assert down.evidence["triggers_down"] == [dead]
    # A device gone quiet, a clock with no condition to hold it, a time read from an entity, and a sensor
    # the grant cannot read leave the finding as it was.
    idle = ("automation.a_silent", "automation.a_clock", "automation.a_alarm_time", "automation.a_hidden")
    assert {key: found[key].problem for key in idle} == dict.fromkeys(idle, "automation_idle")


async def test_never_triggered_counts_days_only_from_a_real_creation_date(hass: HomeAssistant, monkeypatch):
    """An entity older than the registry's creation dates carries the Unix epoch: no age, not 20,000 days."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    now = utcnow()
    created = {"automation.made_lately": now - timedelta(days=100),
               "automation.from_long_ago": utc_from_timestamp(0)}
    for entity_id in created:
        hass.states.async_set(entity_id, "on", {"id": entity_id.split(".")[1], "friendly_name": entity_id})
    monkeypatch.setattr(sections, "_restore_saved_traces", AsyncMock())
    monkeypatch.setattr(sections, "_trace_overview", lambda *_a: ({"content": [{"text": "{}"}]}, None, None))
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(automation_idle_days=60), {}, frozenset(), now)
    monkeypatch.setattr(ctx, "states", lambda domain=None: (s for s in hass.states.async_all(domain) if s.entity_id.startswith("automation.")))
    monkeypatch.setattr(ctx, "entry", lambda entity_id: SimpleNamespace(created_at=created[entity_id]))
    found = {f.object_id: f for f in await sections.automations(ctx)}
    assert found["automation.made_lately"].params == {"days": 100}
    assert found["automation.from_long_ago"].problem == "automation_never_triggered"
    assert found["automation.from_long_ago"].params == {}


def _retrying(hass, domain: str, title: str, key: str | None, translation_domain: str | None = None):
    """An entry retrying setup with the reason a coordinator gave, as Core stores it on the entry."""
    entry = MockConfigEntry(domain=domain, title=title, state=ConfigEntryState.SETUP_RETRY)
    entry.add_to_hass(hass)
    # Core sets these through its own state change; the test writes them as that change leaves them.
    object.__setattr__(entry, "reason", "Timed out while fetching the data")
    object.__setattr__(entry, "error_reason_translation_domain", translation_domain)
    object.__setattr__(entry, "error_reason_translation_key", key)
    object.__setattr__(entry, "error_reason_translation_placeholders", None)
    return entry


async def test_a_translated_setup_reason_is_kept_and_shown_in_the_readers_language(hass, health, admin):
    """The scan stores the reason's key and English text; the report reads it in the reader's language."""
    from custom_components.phoenix_mcp.repair_text import async_panel_repair_text

    entry = _retrying(hass, "cloudy", "Cloudy", "update_failed_timeout", "homeassistant")
    strings = {"en": {"component.homeassistant.exceptions.update_failed_timeout.message": "Timed out (en)"},
               "de": {"component.homeassistant.exceptions.update_failed_timeout.message": "Zeitüberschreitung"}}

    async def translations(_hass, language, category, domains):
        assert category == "exceptions" and list(domains) == ["homeassistant"]
        return strings.get(language, {})

    with patch("custom_components.phoenix_mcp.repair_text.async_get_translations", translations):
        scan = await _scan(hass, health, admin)
        finding = next(f for f in scan["findings"] if f["object_id"] == entry.entry_id)
        assert finding["params"]["reason_domain"] == "homeassistant"
        assert finding["params"]["reason_key"] == "update_failed_timeout"
        assert finding["evidence"]["reason"] == "Timed out (en)"
        localized = await async_panel_repair_text(hass, [finding], "de")
        assert localized[0]["evidence"]["reason"] == "Zeitüberschreitung"
        assert finding["evidence"]["reason"] == "Timed out (en)", "the stored finding keeps English"
        # A language Home Assistant has no text for shows its English.
        assert (await async_panel_repair_text(hass, [finding], "fr"))[0]["evidence"]["reason"] == "Timed out (en)"


async def test_an_untranslated_setup_reason_keeps_the_entrys_text(hass, health, admin):
    entry = _retrying(hass, "cloudy", "Cloudy", None)
    finding = next(f for f in (await _scan(hass, health, admin))["findings"] if f["object_id"] == entry.entry_id)
    assert "reason_key" not in finding["params"]
    assert finding["evidence"]["reason"] == "Timed out while fetching the data"


async def test_core_names_its_coordinator_retry_reasons():
    """The keys Core 2026.12's coordinator gives a retrying entry have Core's own text."""
    import json
    from pathlib import Path

    import homeassistant.components.homeassistant as core_component
    from homeassistant.helpers import update_coordinator

    if not hasattr(update_coordinator, "_setup_retry_translation_key"):
        pytest.skip("this Home Assistant gives a retrying entry no reason key")
    strings = json.loads((Path(core_component.__file__).parent / "strings.json").read_text())["exceptions"]
    assert {"update_failed", "update_failed_timeout"} <= set(strings)


async def test_a_repair_names_the_integration_entry_it_is_about(hass, health, admin):
    """An issue that names its config entry carries that entry, and the entry's exclusion hides it."""
    entry = MockConfigEntry(domain="porchcam", title="Porch camera")
    entry.add_to_hass(hass)
    ir.async_create_issue(hass, "porchcam", "firmware_old", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="firmware_old", config_entry_id=entry.entry_id)
    ir.async_create_issue(hass, "porchcam", "general", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="general")
    repairs = {f["object_id"]: f for f in (await _scan(hass, health, admin))["findings"] if f["problem"] == "repair_open"}
    assert repairs["porchcam.firmware_old"]["params"]["entry_id"] == entry.entry_id
    assert repairs["porchcam.firmware_old"]["evidence"]["entry"] == "Porch camera"
    assert "entry_id" not in repairs["porchcam.general"]["params"]


def _timed_start(hass, freezer, domain: str, seconds: float, *, entry=None, waited: float = 0.0) -> None:
    """Time one setup with Core's own clock while Home Assistant starts, as it times every integration.

    ``waited`` is spent inside Core's pause for a base component, which Core leaves out of the time.
    """
    from homeassistant import setup
    from homeassistant.core import CoreState

    running = hass.state
    hass.set_state(CoreState.starting)
    try:
        group = entry.entry_id if entry is not None else None
        phase = setup.SetupPhases.CONFIG_ENTRY_SETUP if entry is not None else setup.SetupPhases.SETUP
        with setup.async_start_setup(hass, domain, phase, group):
            if waited:
                freezer.tick(1.0)
                with setup.async_pause_setup(hass, setup.SetupPhases.WAIT_BASE_PLATFORM_SETUP):
                    freezer.tick(waited)
                freezer.tick(seconds - 1.0 - waited)
            else:
                freezer.tick(seconds)
    finally:
        hass.set_state(running)


async def test_integrations_that_start_slowly_are_named_slowest_first(hass, health, admin, freezer):
    """Only an integration's own setup counts; the slowest config entry and a custom version are named."""
    from pytest_homeassistant.common import MockModule, mock_integration

    mock_integration(hass, MockModule("slowpoke", partial_manifest={"name": "Slow Poke", "version": "1.2.3"}),
                     built_in=False)
    cloud = MockConfigEntry(domain="slowpoke", title="Upstairs hub", state=ConfigEntryState.LOADED)
    cloud.add_to_hass(hass)
    other = MockConfigEntry(domain="slowpoke", title="Garage hub", state=ConfigEntryState.LOADED)
    other.add_to_hass(hass)
    _timed_start(hass, freezer, "slowpoke", 34.0, entry=cloud)
    _timed_start(hass, freezer, "slowpoke", 8.0, entry=other)
    _timed_start(hass, freezer, "glacial", 75.0)
    _timed_start(hass, freezer, "quick", 12.0)
    _timed_start(hass, freezer, "patient", 40.0, waited=25.0)  # 15 s of its own work
    found = {f["object_id"]: f for f in (await _scan(hass, health, admin))["findings"]
             if f["problem"] == "integration_slow_start"}
    assert list(found) == ["glacial", "slowpoke"]
    assert found["glacial"]["severity"] == "medium" and found["glacial"]["params"]["seconds"] == 75
    slow = found["slowpoke"]
    assert slow["severity"] == "low" and slow["name"] == "Slow Poke"
    assert slow["params"] == {"domain": "slowpoke", "seconds": 34, "custom": True}
    assert slow["evidence"]["version"] == "1.2.3" and slow["evidence"]["entry"] == "Upstairs hub"
    assert slow["manual"] == "open_in_ha"


async def test_an_excluded_integration_is_not_named_for_a_slow_start(hass, health, admin, freezer):
    _timed_start(hass, freezer, "glacial", 75.0)
    health.health_store.exclusions["integrations"] = ["glacial"]
    findings = (await _scan(hass, health, admin))["findings"]
    assert not [f for f in findings if f["problem"] == "integration_slow_start"]


async def test_the_log_check_adds_a_slow_integrations_own_log_lines(hass):
    """The reviewer reads why a slow integration took long next to the finding."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.findings import Finding

    slow = Finding("integrations", "integration_slow_start", "low", "integration", "slowpoke", "Slow Poke")
    ctx = SimpleNamespace(shared={"slow_starts": {"slowpoke": slow}}, excluded_integration=lambda _domain: False,
                          cover=lambda _name: SimpleNamespace(checked=0), hass=hass)

    async def call(_tool, args):
        if args.get("source") == "fault_log":
            return {}
        return {"entries": [{"logger": "custom_components.slowpoke.api", "level": "WARNING", "occurrences": 2,
                             "messages": ["Cloud did not answer within 30 s, retrying"]}]}

    await sections.logs(ctx, call)
    assert slow.evidence["samples"] == ["Cloud did not answer within 30 s, retrying"]


@pytest.fixture
def reports(hass: HomeAssistant):
    """Devices whose state says something is wrong, beside look-alikes in states that are normal."""
    long_ago = utcnow() - timedelta(days=2)
    entry = MockConfigEntry(domain="houseware", title="Houseware")
    entry.add_to_hass(hass)

    def add(name, domain, state, attributes=None, since=long_ago):
        return _entity(hass, entry, _device(hass, entry, name), domain, name, state, attributes, since=since)

    ids = {
        "smoke": add("hall_smoke", "binary_sensor", "on", {"device_class": "smoke"}),
        "co": add("boiler_co", "binary_sensor", "on", {"device_class": "carbon_monoxide"}),
        "gas": add("stove_gas", "binary_sensor", "on", {"device_class": "gas"}),
        "water": add("sink_leak", "binary_sensor", "on", {"device_class": "moisture"}),
        "unsafe": add("press_guard", "binary_sensor", "on", {"device_class": "safety"}),
        "tamper": add("door_tamper", "binary_sensor", "on", {"device_class": "tamper"}),
        "jammed": add("front_lock", "lock", "jammed"),
        "triggered": add("house_alarm", "alarm_control_panel", "triggered"),
        "siren": add("yard_siren", "siren", "on"),
        "vacuum": add("hall_vacuum", "vacuum", "error"),
        "mower": add("lawn_robot", "lawn_mower", "error"),
        "cover": add("garage", "cover", "opening", {"device_class": "garage"}),
        "valve": add("main_water", "valve", "closing"),
        "arming": add("shed_alarm", "alarm_control_panel", "arming"),
        "unlocking": add("back_lock", "lock", "unlocking"),
        "returning": add("upstairs_vacuum", "vacuum", "returning"),
        # Changes that began less than an hour ago are still under way.
        "moving": add("blind", "cover", "closing", since=utcnow() - timedelta(minutes=20)),
        # Under an hour: its age in minutes reaches the panel, not a whole hour rounded down to none.
        "recent": add("utility_leak", "binary_sensor", "on", {"device_class": "moisture"}, since=utcnow() - timedelta(minutes=40)),
    }
    quiet = [
        add("attic_smoke", "binary_sensor", "off", {"device_class": "smoke"}),
        add("porch_motion", "binary_sensor", "on", {"device_class": "motion"}),
        add("kitchen_door", "binary_sensor", "on", {"device_class": "door"}),
        add("hot_tub_heat", "binary_sensor", "on", {"device_class": "heat"}),
        add("side_lock", "lock", "unlocked"),
        add("home_alarm", "alarm_control_panel", "disarmed"),
        add("away_alarm", "alarm_control_panel", "armed_away"),
        add("door_chime", "siren", "off"),
        add("loft_vacuum", "vacuum", "docked"),
        add("awning", "cover", "open"),
        add("drip_valve", "valve", "open"),
        add("gone_lock", "lock", "unavailable"),
    ]
    return ids, quiet


async def test_devices_that_report_a_fault_or_an_alarm_are_each_one_finding(hass, health, admin, reports):
    ids, quiet = reports
    scan = await _scan(hass, health, admin)
    found = {item["object_id"]: item for item in scan["findings"] if item["section"] == "problems"}
    expected = {
        "smoke": ("smoke_detected", "high", "check_for_smoke"), "co": ("co_detected", "high", "check_for_gas"),
        "gas": ("gas_detected", "high", "check_for_gas"), "water": ("water_detected", "high", "check_for_alarm"),
        "unsafe": ("unsafe_reported", "high", "check_for_alarm"), "tamper": ("tamper_detected", "medium", "check_tamper"),
        "jammed": ("lock_jammed", "high", "clear_jam"), "triggered": ("alarm_triggered", "high", "check_alarm_panel"),
        "siren": ("siren_on", "medium", "turn_off_siren"), "vacuum": ("device_error", "medium", "clear_device_error"),
        "mower": ("device_error", "medium", "clear_device_error"),
    }
    for key, (problem, severity, manual) in expected.items():
        item = found[ids[key]]
        assert (item["problem"], item["severity"], item["manual"]) == (problem, severity, manual), key
        # Without the recorder the age is the live state's own, two days here.
        assert item["params"]["hours"] >= 47 and not item["agent_hidden"], key
    assert 0.6 < found[ids["recent"]]["params"]["hours"] < 0.7
    for entity_id in quiet:
        assert entity_id not in found, entity_id
    # Every watched entity is counted, quiet ones included; motion, door and heat sensors are not watched.
    assert scan["coverage"]["problems"]["checked"] == len(ids) + len(quiet) - 3


async def test_a_status_sensor_names_its_failing_checks_and_points_at_the_device(hass, health, admin):
    long_ago = utcnow() - timedelta(days=9)
    entry = MockConfigEntry(domain="nas_os", title="NAS")
    entry.add_to_hass(hass)
    nas = _device(hass, entry, "Bingo")
    # Shaped as Synology DSM's security status: one attribute per Security Advisor category.
    security = _entity(hass, entry, nas, "binary_sensor", "bingo_security_status", "on", {
        "device_class": "safety", "friendly_name": "Bingo Security status", "attribution": "Data provided by Synology",
        "Malware": "safe", "Network": "safe", "SystemCheck": "safe", "Update": "safe", "UserInfo": "risk",
    }, since=long_ago)
    # A problem sensor naming two failing parts, one in other case and spacing.
    health_check = _entity(hass, entry, nas, "binary_sensor", "bingo_disk_health", "on", {
        "device_class": "problem", "Disk 1": "Failed", "Disk 2": "normal", "Volume": "At risk", "restored": True,
        "note": "risk of failure", "count": 3,
    }, since=long_ago)
    # A smoke alarm keeps its safety step whatever it lists; one listing nothing keeps the alarm step.
    smoke = _entity(hass, entry, _device(hass, entry, "Hall"), "binary_sensor", "hall_smoke", "on",
                    {"device_class": "smoke", "Chamber": "alert"}, since=long_ago)
    plain = _entity(hass, entry, _device(hass, entry, "Press"), "binary_sensor", "press_guard", "on",
                    {"device_class": "safety"}, since=long_ago)
    found = {item["object_id"]: item for item in (await _scan(hass, health, admin))["findings"] if item["section"] == "problems"}
    assert found[security]["problem"] == "unsafe_reported" and found[security]["severity"] == "high"
    assert found[security]["evidence"]["failing_parts"] == ["UserInfo: risk"]
    assert found[security]["manual"] == "check_reported_parts"
    # Whole values only: "risk of failure" is a sentence, not a check; numbers and flags are skipped.
    assert found[health_check]["evidence"]["failing_parts"] == ["Disk 1: Failed", "Volume: At risk"]
    assert found[health_check]["manual"] == "check_reported_parts"
    assert found[smoke]["evidence"]["failing_parts"] == ["Chamber: alert"] and found[smoke]["manual"] == "check_for_smoke"
    assert "failing_parts" not in found[plain]["evidence"] and found[plain]["manual"] == "check_for_alarm"


def test_a_change_in_the_failing_checks_is_a_change_ignore_wakes_for():
    from custom_components.phoenix_mcp.health.findings import Finding
    def made(parts):
        return Finding("problems", "unsafe_reported", "high", "entity", "binary_sensor.nas", "NAS",
                       params={"hours": 200}, evidence={"failing_parts": parts}).seal()
    assert made(["UserInfo: risk"]).fingerprint == made(["UserInfo: risk"]).fingerprint
    assert made(["UserInfo: risk"]).fingerprint != made(["Network: risk"]).fingerprint


async def test_a_change_stuck_partway_for_over_an_hour_names_its_state(hass, health, admin, reports):
    ids, _ = reports
    scan = await _scan(hass, health, admin)
    stuck = {item["object_id"]: item for item in scan["findings"] if item["problem"] == "state_stuck"}
    assert {stuck[ids[key]]["params"]["state"] for key in ("cover", "valve", "arming", "unlocking", "returning")} == {
        "opening", "closing", "arming", "unlocking", "returning"}
    # A lock stuck partway may be unlocked: high, and the jam's step.
    assert (stuck[ids["unlocking"]]["severity"], stuck[ids["unlocking"]]["manual"]) == ("high", "clear_jam")
    assert (stuck[ids["cover"]]["severity"], stuck[ids["cover"]]["manual"]) == ("medium", "device_visit")
    assert ids["moving"] not in stuck


async def test_a_prohibited_jammed_lock_reaches_the_administrator_and_never_the_agent(hass, health, admin, reports):
    ids, _ = reports
    hidden = frozenset({ids["jammed"], ids["water"]})
    with patch("custom_components.phoenix_mcp.health.scan.prohibited_entities", AsyncMock(return_value=hidden)):
        scan = await _scan(hass, health, admin)
    found = {item["object_id"]: item for item in scan["findings"] if item["section"] == "problems"}
    assert found[ids["jammed"]]["problem"] == "lock_jammed" and found[ids["jammed"]]["agent_hidden"]
    assert found[ids["water"]]["problem"] == "water_detected" and found[ids["water"]]["agent_hidden"]
    assert not found[ids["smoke"]]["agent_hidden"]


async def test_excluded_reports_stay_out(hass, health, admin, reports):
    ids, _ = reports
    health.health_store.set_exclusions({"entities": [ids["jammed"], ids["cover"]]})
    scan = await _scan(hass, health, admin)
    reported = {item["object_id"] for item in scan["findings"]}
    assert ids["jammed"] not in reported and ids["cover"] not in reported and ids["smoke"] in reported


async def test_a_device_down_before_a_restart_counts_from_when_it_went_down(hass, health, admin):
    """Its live state is ten minutes old after a restart, inside the grace; history says three days."""
    entry = MockConfigEntry(domain="porchly", title="Porchly", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    restart = utcnow() - timedelta(minutes=10)
    went_down = utcnow() - timedelta(days=3)
    camera = _entity(hass, entry, _device(hass, entry, "Porch Camera"), "camera", "porch", "unavailable", since=restart)
    rows = [State(camera, "idle", last_changed=went_down - timedelta(hours=1)), State(camera, "unavailable", last_changed=went_down),
            State(camera, "unknown", last_changed=restart - timedelta(minutes=1)), State(camera, "unavailable", last_changed=restart)]

    async def history(_ctx, entity_ids, _start):
        return {camera: rows} if camera in entity_ids else {}

    with patch("custom_components.phoenix_mcp.health.sections._significant_history", history):
        scan = await _scan(hass, health, admin)
    offline = [item for item in scan["findings"] if item["problem"] == "device_offline" and item["name"] == "Porch Camera"]
    assert len(offline) == 1, [item["name"] for item in scan["findings"] if item["problem"] == "device_offline"]
    assert offline[0]["severity"] == "high" and 71 < offline[0]["params"]["hours"] < 73
    assert offline[0]["since"] == went_down.isoformat()


async def test_a_device_down_since_before_the_history_counts_as_at_least_that_long(hass, health, admin):
    """The history read hands the state at its start with the start's own time, so a device down for months
    reads as down for the 14 days the read covers; that count is only the least it can be."""
    restart = utcnow() - timedelta(minutes=10)
    cameras = {}
    for name in ("Shed", "Porch", "Gate", "New"):
        # One integration each, so neither reads as a whole integration down.
        entry = MockConfigEntry(domain="porchly", title=f"{name} Hub", state=ConfigEntryState.LOADED)
        entry.add_to_hass(hass)
        cameras[name] = _entity(hass, entry, _device(hass, entry, f"{name} Camera"), "camera", name.lower(), "unavailable",
                                since=restart)
    shed, porch, gate, new = cameras["Shed"], cameras["Porch"], cameras["Gate"], cameras["New"]
    went_down = utcnow() - timedelta(days=3)
    purged = utcnow() - timedelta(days=10)
    added = utcnow() - timedelta(hours=5)
    registry = er.async_get(hass)
    for camera, created in ((shed, 60), (porch, 60), (gate, 60), (new, 0)):
        # The registry keeps when each was made: these three long ago, the new one with its first row.
        row = registry.async_get(camera)
        object.__setattr__(row, "created_at", added if created == 0 else utcnow() - timedelta(days=created))

    async def history(_ctx, entity_ids, start):
        return {shed: [State(shed, "unavailable", last_changed=start), State(shed, "unavailable", last_changed=restart)],
                porch: [State(porch, "idle", last_changed=start), State(porch, "unavailable", last_changed=went_down)],
                # The Recorder kept only 10 days: the oldest row it has is already unavailable.
                gate: [State(gate, "unavailable", last_changed=purged), State(gate, "unavailable", last_changed=restart)],
                # Added five hours ago and never online: its first row is when it began, which is exact.
                new: [State(new, "unavailable", last_changed=added), State(new, "unavailable", last_changed=restart)]}

    with patch("custom_components.phoenix_mcp.health.sections._significant_history", history):
        scan = await _scan(hass, health, admin)
    offline = {item["name"]: item["params"] for item in scan["findings"] if item["problem"] == "device_offline"}
    assert offline["Shed Camera"]["at_least"] is True and 335 < offline["Shed Camera"]["hours"] < 337
    assert "at_least" not in offline["Porch Camera"] and 71 < offline["Porch Camera"]["hours"] < 73
    # Offline since before the oldest history kept: ten days is the least it can be.
    assert offline["Gate Camera"]["at_least"] is True and 239 < offline["Gate Camera"]["hours"] < 241
    assert "at_least" not in offline["New Camera"] and 4 < offline["New Camera"]["hours"] < 6


async def test_a_reported_problem_older_than_the_history_counts_as_at_least_that_long(hass: HomeAssistant, monkeypatch):
    """A leak sensor wet since before the history read starts says at least; one wet for two days says two days."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    now = utcnow()
    for name in ("laundry", "kitchen"):
        hass.states.async_set(f"binary_sensor.{name}_leak", "on", {"device_class": "moisture"})

    async def history(_ctx, _ids, start):
        return {"binary_sensor.laundry_leak": [State("binary_sensor.laundry_leak", "on", last_changed=start)],
                "binary_sensor.kitchen_leak": [State("binary_sensor.kitchen_leak", "off", last_changed=start),
                                               State("binary_sensor.kitchen_leak", "on", last_changed=now - timedelta(days=2))]}

    monkeypatch.setattr(sections, "_significant_history", history)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), now)
    ctx.states = lambda domain=None: [state for state in hass.states.async_all(domain) if state.entity_id.endswith("_leak")]
    ctx.prohibited_states = lambda: []
    found = {f.object_id: f.params for f in await sections.problems(ctx)}
    assert found["binary_sensor.laundry_leak"] == {"hours": 336.0, "at_least": True}
    assert found["binary_sensor.kitchen_leak"] == {"hours": 48.0}


async def test_the_panel_keeps_log_lines_and_crash_frames_whole_while_agents_read_them_scrubbed(hass, tmp_path):
    """The scan reads logs through its access, scrubbed; the administrator's panel copy pairs each line unscrubbed."""
    from custom_components.phoenix_mcp.fault_log import FaultSnapshot
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.agent import run_get_finding
    from custom_components.phoenix_mcp.repair_text import async_panel_repair_text
    from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store

    raw = "Could not open /config/custom_components/slowpoke/cache.json at 192.168.1.20"
    await attach_log_store(hass, make_log_store([make_log_entry(name="custom_components.slowpoke.api", message=raw)]))
    scrubbed = "Could not open <redacted-path> at <redacted-ip>"
    dump_raw = ("Fatal Python error: Segmentation fault\n\nCurrent thread 0x1 [python3] (most recent call first):\n"
                '  File "/usr/src/homeassistant/homeassistant/util/dt.py", line 234 in parse_datetime\n\n')
    dump_scrubbed = ("Fatal Python error: Segmentation fault\n\nCurrent thread <thread> [python3] (most recent call first):\n"
                     '  File "<redacted-path>", line 234 in parse_datetime\n\n')

    async def call(_tool, args):
        if args.get("source") == "fault_log":
            return {"crash_recorded": True, "total": 1, "entries": [{"text": dump_scrubbed}]}
        return {"entries": [{"logger": "custom_components.slowpoke.api", "level": "ERROR", "occurrences": 1, "messages": [scrubbed]}]}

    ctx = SimpleNamespace(shared={}, excluded_integration=lambda _domain: False, cover=lambda _name: SimpleNamespace(checked=0),
                          hass=hass, now=utcnow())
    with patch.object(sections, "read_fault_snapshot", return_value=FaultSnapshot("ok", text=dump_raw)):
        log, crash = await sections.logs(ctx, call)
    assert log.evidence["samples"] == [scrubbed] and log.panel == {"evidence": {"samples": [raw]}}
    assert crash.evidence["frames"] == ['File "<redacted-path>", line 234 in parse_datetime']
    assert crash.panel == {"evidence": {"frames": ['File "/usr/src/homeassistant/homeassistant/util/dt.py", line 234 in parse_datetime']}}

    # The panel shows them whole; the agent never reads the panel copy.
    stored = log.seal().to_dict()
    [shown] = await async_panel_repair_text(hass, [stored], "en")
    assert shown["evidence"]["samples"] == [raw]
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [stored]}))
    content, _outcome, _ = await run_get_finding({"ref": stored["ref"]}, object(), hass, data)
    assert "192.168.1.20" not in content["content"][0]["text"] and "/config/custom_components" not in content["content"][0]["text"]

    # Lines that do not pair one for one are not kept, so no line shows in another's place.
    async def two(_tool, args):
        if args.get("source") == "fault_log":
            return {}
        return {"entries": [{"logger": "custom_components.slowpoke.api", "level": "ERROR", "occurrences": 1, "messages": ["a"]},
                            {"logger": "custom_components.slowpoke.api", "level": "ERROR", "occurrences": 1, "messages": ["b"]}]}
    [only] = await sections.logs(ctx, two)
    assert only.panel == {}


@pytest.mark.parametrize("value", [None, 0, "false", "", "yes", 1])
def test_only_a_stored_true_turns_on_a_section_that_starts_off(value):
    assert HealthSettings.from_dict({"sections": {"outside": value}}).sections["outside"] is False
    assert HealthSettings.from_dict({"sections": {"outside": True}}).sections["outside"] is True
    assert HealthSettings.from_dict({"sections": {"devices": value}}).sections["devices"] is True


@pytest.mark.parametrize(("section", "switch"), [("outside", "outside lookups"), ("signin", "security checkup"),
                                                 ("devices", "section")])
async def test_checking_again_reads_nothing_in_a_section_switched_off(hass, section, switch):
    """A re-check obeys the switches a scan obeys: it reads nothing, asks no outside host, and
    cannot tell whether anything is gone."""
    from custom_components.phoenix_mcp.health import scan as scan_module, sections

    store = HealthStore()
    assert store.settings.sections["outside"] is False  # off until an administrator turns it on
    if switch == "security checkup":
        store.settings.security_enabled = False
    elif switch == "section":
        store.settings.sections[section] = False
    data = SimpleNamespace(health_store=store)
    read = AsyncMock(return_value=[])
    with patch.object(scan_module, "prohibited_entities", AsyncMock(side_effect=AssertionError("read"))), \
            patch.object(sections, section, read):
        check = await scan_module.check_section(hass, data, MagicMock(), section)
    assert check == scan_module.SectionCheck(frozenset(), False) and read.await_count == 0


async def test_a_section_that_always_leaves_items_unchecked_can_still_mark_a_gone_finding_fixed(hass, health, admin):
    """Items a section never covers (a budget cap, a lookup it cannot make) do not hold a gone finding
    open; a refused tool read or a failing section does."""
    from custom_components.phoenix_mcp.health import manager as manager_module, scan as scan_module, sections

    health.health_store.add_scan({"id": "s1", "coverage": {}, "findings": [
        {"ref": "hf_quiet", "section": "silent", "status": "open"}]})
    await health.health.async_start(admin.id)

    async def capped(ctx):
        ctx.cover("silent").not_checked = 7  # past the budget, as every scan of a large home
        return []

    with patch.object(sections, "silent", capped):
        check = await scan_module.check_section(hass, health, health.health.grant_for(admin.id), "silent")
        assert (check.found, check.complete) == (frozenset(), True)
        assert await health.health.async_check("hf_quiet", admin.id) == "fixed"
    with patch.object(sections, "silent", AsyncMock(side_effect=RuntimeError("broken"))):
        assert (await scan_module.check_section(hass, health, health.health.grant_for(admin.id), "silent")).complete is False
    assert manager_module.check_section is scan_module.check_section


async def test_a_section_that_does_not_finish_keeps_none_of_the_places_or_users_it_saw(hass, health, admin, monkeypatch):
    """A new sign-in place seen by a section that then times out is not stored, so the next scan reports it."""
    from custom_components.phoenix_mcp.health import scan as scan_module, sections
    from custom_components.phoenix_mcp.health.security import SEEN_KEY

    async def signin(ctx):
        ctx.shared.setdefault(SEEN_KEY, {})["places"] = {"u1": {"203.0.113.9": ctx.now.isoformat()}}
        raise TimeoutError

    async def access(ctx):
        ctx.shared.setdefault(SEEN_KEY, {})["users"] = {"u1": {"name": "Ann", "admin": False}}
        return []

    monkeypatch.setattr(scan_module, "section_on", lambda _settings, name: name in ("signin", "access"))
    monkeypatch.setattr(sections, "signin", signin)
    monkeypatch.setattr(sections, "access", access)

    scan = await _scan(hass, health, admin)

    assert scan["coverage"]["signin"]["status"] == "timed_out"
    assert "places" not in scan[SEEN_KEY]
    assert scan[SEEN_KEY]["users"] == {"u1": {"name": "Ann", "admin": False}}


@pytest.mark.parametrize("recorder_config", [{"purge_keep_days": 365}])
async def test_a_large_database_names_how_long_the_recorder_keeps_history(recorder_mock, hass, monkeypatch):
    """The finding carries the Recorder's retention, which a large database often comes from."""
    from custom_components.phoenix_mcp.health import sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    assert recorder_mock.keep_days == 365

    async def huge(_ctx):
        return 50_000.0
    monkeypatch.setattr(sections, "_database_megabytes", huge)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    (finding,) = [f for f in await sections.system(ctx) if f.problem == "database_large"]
    assert finding.evidence == {"history_days": 365} and finding.manual == "yaml_edit"


@pytest.mark.parametrize("signed_in", [False, True])
async def test_a_home_assistant_cloud_mirror_is_offline_only_while_cloud_is_signed_in(hass, health, admin, signed_in):
    """Signed out of Home Assistant Cloud, a service device its maker names (another integration's mirror of the
    account) is unavailable by design. Signed in, its going unavailable is a real outage. Another service is
    judged as before either way."""
    long_ago = utcnow() - timedelta(days=2)
    entry = MockConfigEntry(domain="homie", title="Homie", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    link = registry.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("homie", "cloud")},
                                        name="Home Assistant Link", manufacturer="Nabu Casa Inc.",
                                        entry_type=dr.DeviceEntryType.SERVICE)
    _entity(hass, entry, link, "switch", "cloud_remote", "unavailable", since=long_ago)
    weather = registry.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("homie", "weather")},
                                           name="Weather Service", manufacturer="Weather Co.",
                                           entry_type=dr.DeviceEntryType.SERVICE)
    _entity(hass, entry, weather, "sensor", "forecast", "unavailable", since=long_ago)
    hass.config.components.add("cloud")
    # Core's own async_is_logged_in reads the cloud client's is_logged_in.
    hass.data[DATA_CLOUD] = SimpleNamespace(is_logged_in=signed_in)
    found = _by_problem(await _scan(hass, health, admin))
    offline = {item["name"] for item in found.get("device_offline", [])}
    offline |= {name for item in found.get("integration_devices_offline", []) for name in item["affects"]}
    assert offline == ({"Home Assistant Link", "Weather Service"} if signed_in else {"Weather Service"})


async def _disk_findings(hass: HomeAssistant, monkeypatch, *, free_gib: float, forecast=None, info=None, database=None):
    """The System section's disk and backup room findings with this much free space of 100 GiB."""
    from types import SimpleNamespace

    from custom_components.phoenix_mcp.health import host, sections
    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    gib = 1024**3
    monkeypatch.setattr(sections.os, "statvfs", lambda _path: SimpleNamespace(
        f_bavail=int(free_gib * gib), f_frsize=1, f_blocks=100 * gib))

    async def forecast_of(_ctx, _free):
        return forecast

    async def megabytes(_ctx):
        return database

    async def fake_ws(_hass, command, _payload):
        assert command == "backup/info"
        return info

    monkeypatch.setattr(host, "disk_forecast", forecast_of)
    monkeypatch.setattr(sections, "_database_megabytes", megabytes)
    monkeypatch.setattr(sections, "async_ws_command", fake_ws)
    if info is not None:
        hass.config.components.add("backup")
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    return {f.problem: f for f in await sections.system(ctx) if f.problem in ("disk_low", "disk_filling", "backup_no_room")}


async def test_a_low_disk_says_what_takes_the_space_and_when_it_fills(hass, monkeypatch):
    now = utcnow()
    info = {"backups": [_backup("Old", now - timedelta(days=3), {"hassio.local": {"protected": True, "size": 1024**3}}),
                        _backup("New", now - timedelta(days=1), {"hassio.local": {"protected": True, "size": 1024**3},
                                                                 "cloud.cloud": {"protected": True, "size": 1024**3}}),
                        _backup("Elsewhere", now - timedelta(days=2), {"cloud.cloud": {"protected": True, "size": 1024**3}})],
            "agent_errors": {}}
    found = await _disk_findings(hass, monkeypatch, free_gib=3, forecast=("sensor.system_monitor_disk_free", 6.4),
                                 info=info, database=812.4)
    low = found["disk_low"]
    assert low.severity == "high"
    assert low.evidence == {"database_megabytes": 812, "local_backups_megabytes": 2048, "full_in_days": 6}
    assert "disk_filling" not in found and "backup_no_room" not in found


async def test_a_disk_filling_within_two_months_is_its_own_finding(hass, monkeypatch):
    sensor = "sensor.system_monitor_disk_free"
    soon = (await _disk_findings(hass, monkeypatch, free_gib=40, forecast=(sensor, 10.2)))["disk_filling"]
    assert (soon.severity, soon.params, soon.manual) == ("medium", {"days": 10}, "free_space")
    assert soon.evidence == {"entity_id": sensor, "free_gb": 40.0}
    assert (await _disk_findings(hass, monkeypatch, free_gib=40, forecast=(sensor, 45)))["disk_filling"].severity == "low"
    assert await _disk_findings(hass, monkeypatch, free_gib=40, forecast=(sensor, 90)) == {}
    assert await _disk_findings(hass, monkeypatch, free_gib=40) == {}


async def test_no_room_for_a_backup_as_large_as_the_newest(hass, monkeypatch):
    now = utcnow()
    info = {"backups": [_backup("Automatic backup", now - timedelta(hours=5),
                                {"cloud.cloud": {"protected": True, "size": 12 * 1024**3}})], "agent_errors": {}}
    room = (await _disk_findings(hass, monkeypatch, free_gib=11, info=info))["backup_no_room"]
    assert (room.severity, room.params) == ("high", {"backup_megabytes": 12288, "free_megabytes": 11264})
    assert room.evidence == {"backup_name": "Automatic backup"}
    assert "backup_no_room" not in await _disk_findings(hass, monkeypatch, free_gib=13, info=info)
    # An unanswered backup list is no evidence either way.
    assert await _disk_findings(hass, monkeypatch, free_gib=11) == {}
