"""Hide keeps an object from a Health checkup's agent and review, and a cloud model never reads a home's own names.

The scan may still report a hidden object to the administrator. What the agent reads is decided when it
reads, so a guardrail set after the scan counts too.
"""

from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord
from custom_components.phoenix_mcp.approvals import STATUS_REJECTED, PendingApproval
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN, HEALTH_SECURITY_FIX_TOOL
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import control, sections, security
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.frontend_code import remote_address
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.security_fix import _diff
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore
from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
from custom_components.phoenix_mcp.policy_engine import Permission, resolve_config_entry_registry_access, resolve_statistic_read
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.request_authority import note_acting_model
from custom_components.phoenix_mcp.tool_common import _review_outline
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools.authoring import _finish_entity_write
from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

_SHOWN = (Permission.READ, Permission.WRITE)


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()
    if data.sensor_flush_cancel is not None:
        data.sensor_flush_cancel()


@pytest.fixture
async def grant(hass: HomeAssistant, health):
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    return await health.health.async_start(user.id)


def _passthrough() -> AccessKeyRecord:
    return AccessKeyRecord(id="pt", name="reader", access_key_hash="x", created_at=utcnow(), created_by="t",
                           pass_through=True, cap_search="allow", cap_registry_read="allow")


def _ctx(hass: HomeAssistant, key, prohibited=frozenset(), first_seen=None) -> ScanContext:
    data = SimpleNamespace(health_store=SimpleNamespace(first_seen=first_seen or {}))
    return ScanContext(hass, data, key, HealthSettings(), {}, frozenset(prohibited), utcnow())


async def test_a_hidden_integration_reads_as_missing_to_the_grant(hass: HomeAssistant, health, grant):
    """One with entities, one with none, its failed entry and its external statistics alike; a shown one stays."""
    entries = {}
    for domain in ("vault_hub", "bare_hub", "open_hub"):
        entries[domain] = MockConfigEntry(domain=domain, title=domain, state=ConfigEntryState.SETUP_ERROR)
        entries[domain].add_to_hass(hass)
    switch = er.async_get(hass).async_get_or_create("switch", "vault_hub", "v1", config_entry=entries["vault_hub"])
    hass.states.async_set(switch.entity_id, "on")
    for domain in ("vault_hub", "bare_hub"):
        await health.rules.async_set(hass, "integrations", domain, "hide")
    for domain, shown in (("vault_hub", False), ("bare_hub", False), ("open_hub", True)):
        for key in (grant, _passthrough()):
            assert (resolve_config_entry_registry_access(entries[domain].entry_id, key, hass) in _SHOWN) is shown, (domain, key.id)
            assert (resolve_statistic_read(f"{domain}:total", key, hass) in _SHOWN) is shown, (domain, key.id)
    result, _outcome, _ = await _call_tool("list_integrations", {}, grant, hass, health)
    assert {row["domain"] for row in json.loads(result["content"][0]["text"])["integrations"]} & set(entries) == {"open_hub"}
    old = (utcnow() - timedelta(days=2)).isoformat()
    ctx = _ctx(hass, grant, first_seen={f"entry|{entry.entry_id}|setup_error": old for entry in entries.values()})
    hidden = {finding.params["domain"]: finding.agent_hidden for finding in await sections.integrations(ctx)}
    assert hidden == {"vault_hub": True, "bare_hub": True, "open_hub": False}


async def test_a_repair_of_a_hidden_integration_is_the_administrators_alone(hass: HomeAssistant, health, grant):
    for domain in ("vault_hub", "open_hub"):
        ir.async_create_issue(hass, domain, "broken", is_fixable=False, severity=ir.IssueSeverity.ERROR, translation_key="broken")
    await health.rules.async_set(hass, "integrations", "vault_hub", "hide")
    assert {finding.params["domain"]: finding.agent_hidden for finding in await sections.repairs(_ctx(hass, grant))} == {
        "vault_hub": True, "open_hub": False}


async def test_a_pass_through_key_does_not_see_a_device_whose_every_entity_is_hidden(hass: HomeAssistant, health):
    entry = MockConfigEntry(domain="plain", title="Hub")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("plain", "v")}, name="Vault Safe")
    for name in ("vault_lamp", "vault_siren"):
        registered = er.async_get(hass).async_get_or_create("light", "plain", name, suggested_object_id=name, device_id=device.id)
        hass.states.async_set(registered.entity_id, "on")
    key = _passthrough()
    await health.rules.async_set(hass, "entities", "light.vault_lamp", "hide")
    for tool, args in (("get_device", {"device_id": device.id}), ("list_devices", {})):
        assert "Vault Safe" in json.dumps((await _call_tool(tool, args, key, hass, health))[0])
    await health.rules.async_set(hass, "entities", "light.vault_siren", "hide")
    for tool, args in (("get_device", {"device_id": device.id}), ("list_devices", {})):
        assert "Vault Safe" not in json.dumps((await _call_tool(tool, args, key, hass, health))[0])


async def test_a_finding_about_an_object_hidden_since_the_scan_is_not_read(hass: HomeAssistant, health, grant):
    hass.states.async_set("sensor.vault_energy", "1.5", {"friendly_name": "Vault energy"})
    finding = Finding("tidy", "sensor_no_device_class", "low", "entity", "sensor.vault_energy", "Vault energy").seal().to_dict()
    health.health_store.add_scan({"id": "s1", "findings": [finding], "coverage": {}, "prohibited": []})
    read = lambda: _call_tool("get_health_finding", {"ref": finding["ref"]}, grant, hass, health)  # noqa: E731
    assert (await read())[1] == "allowed"
    await health.rules.async_set(hass, "entities", "sensor.vault_energy", "hide")
    result, outcome, _ = await read()
    assert outcome == "not_found" and "Vault" not in json.dumps(result)


async def test_a_hidden_battery_gives_no_level_to_a_firmware_finding(hass: HomeAssistant, health, grant):
    entry = MockConfigEntry(domain="plain")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("plain", "1")})
    registry = er.async_get(hass)
    update = registry.async_get_or_create("update", "plain", "fw", device_id=device.id, config_entry=entry)
    battery = registry.async_get_or_create("sensor", "plain", "bat", device_id=device.id, config_entry=entry, original_device_class="battery")
    hass.states.async_set(update.entity_id, "on", {"installed_version": "1", "latest_version": "2", "device_class": "firmware"})
    hass.states.async_set(battery.entity_id, "17", {"device_class": "battery"})
    for prohibited, level in ((frozenset(), 17.0), ({battery.entity_id}, None)):
        [finding] = await sections.updates(_ctx(hass, grant, prohibited))
        assert finding.params.get("battery") == level


@pytest.mark.parametrize("how", ["hidden", "excluded"])
async def test_a_driver_never_names_a_hidden_entity_to_the_review(hass: HomeAssistant, health, grant, how):
    for entity_id, config_id in (("automation.one", "a1"), ("automation.two", "a2")):
        hass.states.async_set(entity_id, "on", {"id": config_id, "friendly_name": entity_id.split(".")[1]})
    hass.states.async_set("light.hall", "on", {"friendly_name": "Hall"})
    hass.states.async_set("lock.vault", "locked")
    configs = {"automation": [
        {"id": "a1", "alias": "One", "triggers": [{"trigger": "state", "entity_id": "lock.vault", "to": "unlocked"}],
         "conditions": [{"condition": "state", "entity_id": ["light.hall", "lock.vault"], "state": "unlocked"}],
         "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}]},
        {"id": "a2", "alias": "Two", "triggers": [{"trigger": "sun", "event": "sunset"}],
         "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.hall"}}]},
    ], "script": {}, "scene": []}
    ctx = _ctx(hass, grant, {"lock.vault"} if how == "hidden" else frozenset())
    if how == "excluded":
        ctx._excluded = {"entities": frozenset({"lock.vault"})}
    with patch.object(control, "_domain_entries", lambda _hass, domain: (configs[domain], [])):
        payload = json.dumps(control.control_payload(await control.control_map(ctx))[0])
    assert "vault" not in payload and "unlocked" not in payload
    assert "state of a hidden entity" in payload and "sun event sunset" in payload


def test_a_cloud_model_reads_no_automation_name_and_no_address_in_the_home():
    automation = security.masked({"object_kind": "automation", "object_id": "annas_garage", "name": "Anna's garage door", "evidence": {}})
    assert "nna" not in json.dumps(automation) and automation["name"] == "automation 1"
    for url in ("http://192.168.1.50:8123/local/cards/card.js", "http://nas.local/card.js"):
        address = remote_address(url, set())
        assert address is not None
        host = address["host"]
        out = json.dumps(security.masked({"object_kind": "frontend_code", "object_id": f"resource:{url}", "name": f"{host}/card.js",
                                          "evidence": {"url": address["url"], "host": host}}))
        assert "192.168" not in out and "nas.local" not in out
    public = {"object_kind": "frontend_code", "object_id": "module:x", "name": "cdn.example.com/card.js",
              "evidence": {"url": "https://cdn.example.com/card.js", "host": "cdn.example.com"}}
    assert security.masked(public) == public


@pytest.mark.parametrize("at_home", [False, True])
def test_the_outline_of_a_security_repair_names_its_target_to_a_cloud_model(at_home):
    key = SimpleNamespace(id="k1", name="Anna's Claude", last_used_at=None)
    now = utcnow()
    approval = PendingApproval(
        id="a1", access_key_id="h", access_key_name="Health checkup", tool_name=HEALTH_SECURITY_FIX_TOOL,
        cap_name="cap_security_repair", args={"action": "revoke_key", "target": "k1"}, diff=_diff("revoke_key", key),
        status=STATUS_REJECTED, created_at=now, expires_at=now + timedelta(hours=1), request_id="r1")
    note_acting_model(ProviderConfig(kind="ollama", model="m", base_url="http://192.168.1.5:11434") if at_home
                      else ProviderConfig(kind="claude", model="m", base_url="https://api.anthropic.com"))
    try:
        summary = _review_outline(approval)["summary"]
    finally:
        note_acting_model(None)
    assert ("Anna" in summary) is at_home and (at_home or summary == "revoke_key: k1")


async def test_a_health_fix_result_does_not_repeat_the_stored_configuration(hass: HomeAssistant, health, grant):
    """The stored automation can hold a webhook ID the agent was never shown; another key wrote what it reads back."""
    config = {"alias": "Doorbell", "triggers": [{"trigger": "webhook", "webhook_id": "abc-secret"}], "actions": []}
    for key, repeated in ((grant, False), (_passthrough(), True)):
        result, _, _ = await _finish_entity_write(
            hass, key, domain="automation", storage_id="door", config=config, tool_name="edit_automation")
        assert ("abc-secret" in json.dumps(result)) is repeated


# --- Check Again answers Fixed only when it could have found the problem ----------------------


def _stored(health, finding: dict) -> str:
    health.health_store.add_scan({"id": "s1", "findings": [finding], "coverage": {}, "prohibited": []})
    return finding["ref"]


async def test_check_again_judges_a_hidden_device_through_the_pass_that_reports_it(hass: HomeAssistant, health, freezer):
    er.async_get(hass).async_get_or_create("lock", "vault", "door", suggested_object_id="vault_door")
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await health.rules.async_set(hass, "entities", "lock.vault_door", "hide")
    key = await health.health.async_start(user.id)
    later = utcnow() + timedelta(days=2)
    hass.states.async_set("lock.vault_door", "unavailable")
    ctx = ScanContext(hass, health, key, HealthSettings(), {}, frozenset({"lock.vault_door"}), later)
    [finding] = await sections.prohibited(ctx)
    ref = _stored(health, finding.seal().to_dict())
    with patch("custom_components.phoenix_mcp.health.scan.utcnow", return_value=later):
        assert await health.health.async_check(ref, user.id) == "remains"
        hass.states.async_set("lock.vault_door", "locked")
        assert await health.health.async_check(ref, user.id) == "fixed"


async def test_check_again_cannot_tell_for_an_object_hidden_or_excluded_since(hass: HomeAssistant, health):
    er.async_get(hass).async_get_or_create("sensor", "vault", "e", suggested_object_id="vault_energy")
    hass.states.async_set("sensor.vault_energy", "1.5", {"unit_of_measurement": "kWh", "friendly_name": "Vault energy"})
    ref = _stored(health, Finding(
        "tidy", "sensor_no_device_class", "low", "entity", "sensor.vault_energy", "Vault energy",
        params={"unit": "kWh"}, evidence={"unit": "kWh", "device_classes": ["energy"]}).seal().to_dict())
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await health.health.async_start(user.id)
    assert await health.health.async_check(ref, user.id) == "remains"
    health.health_store.exclusions = {"entities": ["sensor.vault_energy"]}
    assert await health.health.async_check(ref, user.id) is None
    health.health_store.exclusions = {}
    await health.rules.async_set(hass, "entities", "sensor.vault_energy", "hide")
    assert await health.health.async_check(ref, user.id) is None


@pytest.mark.fail_open("the automation files cannot be read")
async def test_check_again_cannot_tell_when_the_section_could_not_read(hass: HomeAssistant, health, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.states.async_set("automation.doorbell", "on", {"id": "door", "friendly_name": "Doorbell"})
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await health.health.async_start(user.id)
    for section, problem in (("exposure", "exposure_webhook_open"), ("signin", "signin_bans_off")):
        ref = _stored(health, {"ref": f"hf_{section}", "section": section, "status": "open", "problem": problem})
        with patch.object(security, "read_all_entries", side_effect=OSError("unreadable")), \
                patch.object(security, "async_ws_command", AsyncMock(side_effect=WsDispatchError("unreadable"))):
            assert await health.health.async_check(ref, user.id) is None, section
