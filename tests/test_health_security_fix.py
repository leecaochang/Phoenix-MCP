"""Security Checkup repairs: what each finding offers, who may call the repair tool, and what it does.

The Health-only fix_security_finding revokes an idle Phoenix key or OAuth sign-in, or deletes an idle
Home Assistant long-lived token, each bound to its open finding and waiting for an administrator.
Other keys never see or reach it, and every action checks again when it runs, so an approval given
after the key was used changes nothing. An open webhook is fixed
through edit_automation, with a call built from the stored automation that keeps its webhook ID and
changes only local_only.
"""

from __future__ import annotations

from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.auth.const import GROUP_ID_ADMIN
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.access_key_store import GlobalSettings, HealthGrantKey
from custom_components.phoenix_mcp.const import CAP_CONFIRM, CAP_DENY, HEALTH_SECURITY_FIX_CAP, HEALTH_SECURITY_FIX_TOOL
from custom_components.phoenix_mcp.capability import effective_cap
from custom_components.phoenix_mcp import yaml_includes
from custom_components.phoenix_mcp.health import security, security_fix, webhook_fix
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import (
    FIX_KINDS, health_call_refusal, matching_bindings, resolve_security_call, security_fix as fix_record,
)
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.tool_catalog import build_mcp_tool_list
from tests.runtime_fixtures import with_health_reads, current_content_hash, make_active_access_key, make_admin_data


def _grant(scope: HealthScope | None = None) -> HealthGrantKey:
    key = HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(),
                         created_by="admin", expires_at=utcnow() + timedelta(hours=1))
    key.health_scope = scope or HealthScope()
    return key


def _bound(kind: str, target: str) -> HealthScope:
    return HealthScope(bindings=(FixBinding("hf_1", kind, HEALTH_SECURITY_FIX_TOOL, target),))


def _ctx(hass: HomeAssistant, data):
    covers: dict[str, Coverage] = {}
    return with_health_reads(SimpleNamespace(hass=hass, now=utcnow(), data=data, excluded_integration=lambda domain: False,
                           cover=lambda name: covers.setdefault(name, Coverage()), covers=covers, shared={},
                           states=lambda domain=None: hass.states.async_all(domain), key=_grant()))


def _idle_key(name: str, days: int = 120):
    key = make_active_access_key(name)
    key.created_at = utcnow() - timedelta(days=days + 10)
    key.last_used_at = utcnow() - timedelta(days=days)
    return key


# What each finding offers ----------------------------------------------------------------------

async def test_phoenix_findings_offer_their_repair_and_a_surface_key_stays_manual(hass: HomeAssistant):
    idle, voice = _idle_key("Old laptop"), _idle_key("Voice")
    data = make_admin_data([idle, voice])
    data.store.get_settings.return_value = GlobalSettings(voice_agent_access_key_id=voice.id)
    data.health_store = HealthStore()
    found = {(f.problem, f.name): f for f in await security.phoenix(_ctx(hass, data))}
    assert found[("phoenix_key_unused", "Old laptop")].fix == fix_record("revoke_key", idle.id)
    assert found[("phoenix_key_unused", "Voice")].fix is None
    assert found[("phoenix_key_unused", "Voice")].manual == "phoenix_key_revoke"


async def test_an_idle_long_lived_token_offers_its_deletion(hass: HomeAssistant):
    if not security.records_token_use(hass):
        pytest.skip("this Home Assistant does not record long-lived token use")
    user = await hass.auth.async_create_user("Ann", group_ids=[GROUP_ID_ADMIN])
    token = await hass.auth.async_create_refresh_token(
        user, client_name="Old script", token_type="long_lived_access_token", access_token_expiration=timedelta(days=3650))
    token.created_at = utcnow() - timedelta(days=120)
    data = SimpleNamespace(health_store=HealthStore())
    found = next(f for f in await security.access(_ctx(hass, data)) if f.problem == "token_unused")
    assert found.fix == fix_record("delete_token", token.id) and found.manual is None


async def test_an_open_webhook_is_fixable_only_in_the_editor_file(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "automations.yaml").write_text(
        "- id: door\n  alias: Doorbell\n  triggers:\n    - trigger: webhook\n      webhook_id: abc\n"
        "      local_only: false\n  actions: []\n", encoding="utf-8")
    hass.states.async_set("automation.doorbell", "on", {"id": "door", "friendly_name": "Doorbell"})
    monkeypatch.setattr(security, "async_ws_command", AsyncMock(return_value={}))
    data = SimpleNamespace(health_store=HealthStore())
    found = next(f for f in await security.exposure(_ctx(hass, data)) if f.problem == "exposure_webhook_open")
    assert found.fix == {"kind": "webhook_local_only", "tool": "edit_automation", "target": "door"}
    monkeypatch.setattr(yaml_includes, "write_target_refusal", lambda *_a, **_k: object())
    found = next(f for f in await security.exposure(_ctx(hass, data)) if f.problem == "exposure_webhook_open")
    assert found.fix is None and found.manual == "webhook_local_only"


# Who may call it -------------------------------------------------------------------------------

def test_only_a_health_grant_sees_the_repair_tool_and_has_its_capability():
    other = make_active_access_key("Agent", pass_through=True)
    data = make_admin_data([other])
    assert HEALTH_SECURITY_FIX_TOOL not in {tool["name"] for tool in build_mcp_tool_list(other, data)}
    assert effective_cap(other, HEALTH_SECURITY_FIX_CAP) == CAP_DENY
    grant = _grant()
    assert effective_cap(grant, HEALTH_SECURITY_FIX_CAP) == CAP_CONFIRM
    assert HEALTH_SECURITY_FIX_TOOL in {tool["name"] for tool in build_mcp_tool_list(grant, data)}


async def test_another_key_reaching_the_handler_is_denied(hass: HomeAssistant):
    """A key that is not a Health grant is refused before any repair runs."""
    other = make_active_access_key("Agent", pass_through=True)
    idle = _idle_key("Old laptop")
    data = make_admin_data([other, idle])
    data.store.get_access_key_by_id.side_effect = {key.id: key for key in (other, idle)}.get
    data.store.get_settings.return_value = GlobalSettings()
    revoke = AsyncMock()
    with patch.object(security_fix, "async_revoke_access_key", revoke):
        _result, outcome, _tool = await security_fix.run_security_fix(
            {"action": "revoke_key", "target": idle.id}, other, hass, data)
    assert outcome == "denied"
    revoke.assert_not_awaited()


@pytest.mark.parametrize(("arguments", "allowed"), [
    ({"action": "revoke_key", "target": "k1"}, True),
    ({"action": "delete_token", "target": "k1"}, False),
    ({"action": "revoke_key", "target": "k2"}, False),
    ({"action": "revoke_key", "target": "k1", "_health_findings": ["x"]}, False),
])
def test_a_call_must_name_its_finding_s_own_action_and_object(arguments, allowed):
    scope = _bound("security_revoke_key", "revoke_key:k1")
    assert (health_call_refusal(scope, HEALTH_SECURITY_FIX_TOOL, arguments) is None) is allowed
    if "_health_findings" not in arguments:
        assert bool(matching_bindings(scope, HEALTH_SECURITY_FIX_TOOL, arguments)) is allowed


def test_every_action_has_a_direct_fix_kind_that_runs_alone():
    for action in ("revoke_key", "revoke_oauth", "delete_token", "app_protect", "theme_reset"):
        kind = FIX_KINDS[f"security_{action}"]
        assert kind.tool == HEALTH_SECURITY_FIX_TOOL and kind.plan is False
        assert kind.direct is not None and kind.direct(fix_record(action, "x")) == {"action": action, "target": "x"}


async def test_the_agent_reads_the_call_to_make():
    """The call names the finding's ref, and the grant accepts exactly that call."""
    finding = {"ref": "hf_1", "section": "phoenix", "problem": "phoenix_key_unused", "object_kind": "access_key",
               "object_id": "k1", "name": "Old laptop", "fix": fix_record("revoke_key", "k1")}
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [finding]}))
    scope = _bound("security_revoke_key", "revoke_key:k1")
    content, outcome, _ = await run_get_finding({"ref": "hf_1"}, _grant(scope), object(), data)
    body = json.loads(content["content"][0]["text"])
    assert outcome == "allowed" and body["fix"]["open"] is True and body["fix"]["target"] == "hf_1"
    assert body["fix"]["arguments"] == {"action": "revoke_key", "target": "hf_1"}
    assert health_call_refusal(scope, HEALTH_SECURITY_FIX_TOOL, body["fix"]["arguments"]) is None


@pytest.mark.parametrize("arguments", [
    {"action": "delete_token", "target": "hf_1"},  # another action on that finding
    {"action": "revoke_key", "target": "hf_2"},  # no open finding
    {"action": "revoke_key", "target": "hf_3"},  # a finding another tool fixes
])
def test_a_ref_stands_only_for_its_own_open_repair(arguments):
    scope = HealthScope(bindings=(FixBinding("hf_1", "security_revoke_key", HEALTH_SECURITY_FIX_TOOL, "revoke_key:k1"),
                                  FixBinding("hf_3", "entity_remove", "delete_entity", "sensor.x")))
    assert health_call_refusal(scope, HEALTH_SECURITY_FIX_TOOL, arguments) is not None
    assert resolve_security_call(scope, arguments) == arguments


async def test_a_repair_queued_by_ref_changes_the_object_its_finding_names(hass: HomeAssistant):
    """The approval and what the agent reads of it keep the ref; the approved run revokes the key behind it."""
    idle = _idle_key("Old laptop")
    data = make_admin_data([idle])
    data.store.get_access_key_by_id.side_effect = {idle.id: idle}.get
    data.store.get_settings.return_value = GlobalSettings()
    grant = _grant(_bound("security_revoke_key", f"revoke_key:{idle.id}"))
    call = {"action": "revoke_key", "target": "hf_1"}
    gate = AsyncMock(return_value=({"content": []}, "pending_approval", "approval:x"))
    with patch.object(security_fix, "_gate", gate):
        _result, outcome, _ = await security_fix.run_security_fix(call, grant, hass, data)
    assert outcome == "pending_approval" and gate.await_args.kwargs["args"] == call
    # Review names the key itself.
    assert gate.await_args.kwargs["diff"]()["target"] == {"type": "access_key", "id": idle.id, "label": "Old laptop"}
    revoke = AsyncMock(return_value="Old laptop")
    with patch.object(security_fix, "async_revoke_access_key", revoke):
        _result, outcome, _ = await security_fix.execute_security_fix(call, grant, hass, data)
    assert outcome == "allowed" and revoke.await_args.args[2] == idle.id


# What each repair does when approved -------------------------------------------------------------

async def test_an_approved_token_deletion_removes_only_an_idle_long_lived_token(hass: HomeAssistant):
    user = await hass.auth.async_create_user("Ann", group_ids=[GROUP_ID_ADMIN])
    idle = await hass.auth.async_create_refresh_token(
        user, client_name="Old script", token_type="long_lived_access_token", access_token_expiration=timedelta(days=3650))
    idle.created_at = utcnow() - timedelta(days=120)
    busy = await hass.auth.async_create_refresh_token(
        user, client_name="Tablet", token_type="long_lived_access_token", access_token_expiration=timedelta(days=3650))
    session = await hass.auth.async_create_refresh_token(user, client_id="https://phone.example/")
    session.created_at = utcnow() - timedelta(days=120)
    data = make_admin_data([])
    for token, outcome in ((busy, "denied"), (session, "denied"), (idle, "allowed")):
        _result, got, _ = await security_fix.execute_security_fix(
            {"action": "delete_token", "target": token.id}, _grant(), hass, data)
        assert got == outcome, token.client_name
    assert hass.auth.async_get_refresh_token(idle.id) is None
    assert hass.auth.async_get_refresh_token(busy.id) is not None
    assert hass.auth.async_get_refresh_token(session.id) is not None


async def test_an_approved_key_revocation_revokes_only_an_idle_key_no_surface_uses(hass: HomeAssistant):
    idle, used, voice = _idle_key("Old laptop"), make_active_access_key("Tablet"), _idle_key("Voice")
    used.last_used_at = utcnow()
    data = make_admin_data([idle, used, voice])
    data.store.get_access_key_by_id.side_effect = {key.id: key for key in (idle, used, voice)}.get
    data.store.get_settings.return_value = GlobalSettings(voice_agent_access_key_id=voice.id)
    revoke = AsyncMock(return_value="Old laptop")
    with patch.object(security_fix, "async_revoke_access_key", revoke):
        for key, outcome in ((used, "denied"), (voice, "denied"), (idle, "allowed")):
            _result, got, _ = await security_fix.execute_security_fix(
                {"action": "revoke_key", "target": key.id}, _grant(), hass, data)
            assert got == outcome, key.name
    revoke.assert_awaited_once_with(hass, data, idle.id, revoked_by="admin")


async def test_an_approved_sign_in_removal_removes_only_an_idle_sign_in(hass: HomeAssistant):
    key = make_active_access_key("Pass-through")
    key.oauth_enabled = True
    data = make_admin_data([key])
    data.store.get_access_key_by_id.side_effect = {key.id: key}.get
    for client in ("Old app", "New app"):
        await data.oauth_grants.async_create(access_key=key, generation=key.oauth_generation, client_id=f"https://{client}/",
                                             client_name=client, redirect_host="app.example", created_by="admin")
    old, new = data.oauth_grants.list_for_key(key.id)
    old.created_at = old.last_used_at = utcnow() - timedelta(days=95)
    with patch.object(security_fix, "async_cancel_sign_in_approvals", AsyncMock()) as cancel:
        for grant, outcome in ((new, "denied"), (old, "allowed")):
            _result, got, _ = await security_fix.execute_security_fix(
                {"action": "revoke_oauth", "target": grant.id}, _grant(), hass, data)
            assert got == outcome, grant.client_name
    assert [grant.client_name for grant in data.oauth_grants.list_for_key(key.id)] == ["New app"]
    cancel.assert_awaited_once()


@pytest.mark.parametrize("arguments", [
    {"action": "wipe", "target": "x"}, {"action": "revoke_key"}, {"action": "revoke_key", "target": "k1", "extra": 1},
    {"action": "revoke_key", "target": ""},
])
async def test_malformed_calls_change_nothing(hass: HomeAssistant, arguments):
    data = make_admin_data([])
    data.store.get_settings.return_value = GlobalSettings()
    _result, outcome, _ = await security_fix.execute_security_fix(arguments, _grant(), hass, data)
    assert outcome == "invalid_request"
    data.store.async_patch_settings.assert_not_called()


# The webhook call ------------------------------------------------------------------------------

async def test_the_webhook_call_turns_on_local_only_and_keeps_everything_else(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "automations.yaml").write_text(
        "- id: door\n  alias: Doorbell\n  triggers:\n    - trigger: webhook\n      webhook_id: abc-secret\n"
        "      local_only: false\n      allowed_methods: [POST]\n    - trigger: state\n      entity_id: binary_sensor.door\n"
        "  actions:\n    - action: light.turn_on\n      target:\n        entity_id: light.hall\n"
        "- id: quiet\n  alias: Local\n  triggers:\n    - trigger: webhook\n      webhook_id: xyz\n  actions: []\n",
        encoding="utf-8")
    # The call is bound to the entry it was built from, as get_automation would report its hash.
    read_hash = await current_content_hash(hass, "edit_automation", {"automation_id": "door"})
    call = await webhook_fix.webhook_local_only_call(hass, {"target": "door"})
    assert read_hash and call["expected_hash"] == read_hash
    assert call == {"automation_id": "door", "expected_hash": read_hash, "config": {
        "alias": "Doorbell",
        "triggers": [{"trigger": "webhook", "webhook_id": "abc-secret", "local_only": True, "allowed_methods": ["POST"]},
                     {"trigger": "state", "entity_id": "binary_sensor.door"}],
        "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.hall"}}]}}
    assert await webhook_fix.webhook_local_only_call(hass, {"target": "quiet"}) is None
    assert await webhook_fix.webhook_local_only_call(hass, {"target": "gone"}) is None


# Turning an app's protection mode back on ---------------------------------------------------------

def _app(protected: bool = False, state: str = "started"):
    from dataclasses import replace
    from pathlib import Path
    from aiohasupervisor.models import InstalledAddonComplete
    raw = json.loads((Path(__file__).parent / "fixtures" / "supervisor" / "apps.json").read_text())
    return replace(InstalledAddonComplete.from_dict(raw["info"]["396f0234_cloudflared"]), protected=protected,
                   state=state)


def _supervisor(monkeypatch, app, *, restart_fails: bool = False):
    from custom_components.phoenix_mcp.health import apps
    client = SimpleNamespace(addons=SimpleNamespace(
        addon_info=AsyncMock(return_value=app) if app is not None else AsyncMock(side_effect=RuntimeError("gone")),
        set_addon_security=AsyncMock(),
        restart_addon=AsyncMock(side_effect=RuntimeError("busy") if restart_fails else None)))
    monkeypatch.setattr(security_fix, "supervisor_client", lambda _hass: client)
    monkeypatch.setattr(apps, "supervisor_client", lambda _hass: client)
    return client


_PROTECT = {"action": "app_protect", "target": "396f0234_cloudflared"}


async def test_an_approved_protection_repair_turns_protection_on_and_restarts_a_running_app(
        hass: HomeAssistant, monkeypatch):
    from aiohasupervisor.models import AddonsSecurityOptions
    client = _supervisor(monkeypatch, _app())
    result, outcome, _ = await security_fix.execute_security_fix(_PROTECT, _grant(), hass, make_admin_data([]))
    assert outcome == "allowed"
    client.addons.set_addon_security.assert_awaited_once_with(
        "396f0234_cloudflared", AddonsSecurityOptions(protected=True))
    client.addons.restart_addon.assert_awaited_once_with("396f0234_cloudflared")
    assert json.loads(result["content"][0]["text"]) == {"protected_app": "Cloudflared", "restarted": True}


async def test_a_stopped_app_is_protected_without_a_restart(hass: HomeAssistant, monkeypatch):
    client = _supervisor(monkeypatch, _app(state="stopped"))
    result, outcome, _ = await security_fix.execute_security_fix(_PROTECT, _grant(), hass, make_admin_data([]))
    assert outcome == "allowed" and json.loads(result["content"][0]["text"])["restarted"] is False
    client.addons.set_addon_security.assert_awaited_once()
    client.addons.restart_addon.assert_not_called()


async def test_a_failed_restart_keeps_protection_and_says_so(hass: HomeAssistant, monkeypatch):
    client = _supervisor(monkeypatch, _app(), restart_fails=True)
    result, outcome, _ = await security_fix.execute_security_fix(_PROTECT, _grant(), hass, make_admin_data([]))
    body = json.loads(result["content"][0]["text"])
    assert outcome == "allowed" and body["restarted"] is False and body["restart_failed"] is True
    client.addons.set_addon_security.assert_awaited_once()


@pytest.mark.parametrize("app", ["protected", "gone", "no_supervisor"])
async def test_the_repair_changes_nothing_once_it_no_longer_applies(hass: HomeAssistant, monkeypatch, app):
    if app == "no_supervisor":
        monkeypatch.setattr(security_fix, "supervisor_client", lambda _hass: None)
        client = None
    else:
        client = _supervisor(monkeypatch, _app(protected=True) if app == "protected" else None)
    for run in (security_fix.run_security_fix, security_fix.execute_security_fix):
        _result, outcome, _ = await run(_PROTECT, _grant(), hass, make_admin_data([]))
        assert outcome == "denied"
    if client is not None:
        client.addons.set_addon_security.assert_not_called()
        client.addons.restart_addon.assert_not_called()


async def test_the_protection_approval_names_the_app_and_the_restart(hass: HomeAssistant, monkeypatch):
    _supervisor(monkeypatch, _app())
    diff = security_fix._diff("app_protect", _app())
    assert diff["target"] == {"type": "app", "id": "396f0234_cloudflared", "label": "Cloudflared"}
    assert diff["preview"] == {"protected": True, "restarts": True}
    assert security_fix._diff("app_protect", _app(state="stopped"))["preview"]["restarts"] is False


async def test_the_protection_repair_waits_for_an_administrator(hass: HomeAssistant, monkeypatch):
    client = _supervisor(monkeypatch, _app())
    data = make_admin_data([])
    with patch.object(security_fix, "_gate", AsyncMock(return_value=({"queued": True}, "pending", "x"))) as gate:
        _result, outcome, _ = await security_fix.run_security_fix(_PROTECT, _grant(), hass, data)
    assert outcome == "pending" and gate.await_args.kwargs["review"] is True
    client.addons.set_addon_security.assert_not_called()


async def test_an_approved_removal_deletes_only_an_area_floor_or_label_nothing_uses_now(hass: HomeAssistant, tmp_path,
                                                                                    hass_admin_user):
    """Checked again when it runs: an area something moved into, or one a dashboard or a YAML file names
    since the scan, is left alone."""
    from homeassistant.helpers import area_registry as ar, entity_registry as er, floor_registry as fr, label_registry as lr
    from homeassistant.setup import async_setup_component

    from custom_components.phoenix_mcp.ws_dispatch import async_save_lovelace_config

    hass.config.config_dir = str(tmp_path)
    assert await async_setup_component(hass, "lovelace", {})
    areas, floors, labels = ar.async_get(hass), fr.async_get(hass), lr.async_get(hass)
    attic = floors.async_create("Attic")
    shed = areas.async_create("Shed")
    porch = areas.async_create("Porch")
    pantry = areas.async_create("Pantry")
    loft = areas.async_create("Loft")
    seasonal = labels.async_create("Seasonal")
    entry = er.async_get(hass).async_get_or_create("light", "garden", "porch")
    er.async_get(hass).async_update_entity(entry.entity_id, area_id=porch.id)
    await async_save_lovelace_config(hass, None, {"views": [{"cards": [{"type": "area", "area": pantry.id}]}]})
    (tmp_path / "automations.yaml").write_text(f"- id: a1\n  actions:\n    - action: light.turn_on\n      target:\n        area_id: {loft.id}\n")
    data = make_admin_data([])

    async def remove(action: str, target: str) -> str:
        _result, outcome, _ = await security_fix.execute_security_fix({"action": action, "target": target}, _grant(), hass, data)
        return outcome

    assert [await remove("area_remove", area.id) for area in (porch, pantry, loft)] == ["denied", "denied", "denied"]
    assert await remove("area_remove", shed.id) == "allowed" and areas.async_get_area(shed.id) is None
    assert await remove("floor_remove", attic.floor_id) == "allowed" and floors.async_get_floor(attic.floor_id) is None
    assert await remove("label_remove", seasonal.label_id) == "allowed" and labels.async_get_label(seasonal.label_id) is None
    assert all(areas.async_get_area(area.id) is not None for area in (porch, pantry, loft))
    # Gone already: nothing to delete.
    assert await remove("area_remove", shed.id) == "denied"


def test_an_unused_blueprint_is_removed_through_delete_blueprint_and_nothing_else():
    kind = FIX_KINDS["unused_blueprint"]
    assert kind.direct({"target": "automation/garden/frost_alert.yaml"}) == {
        "domain": "automation", "path": "garden/frost_alert.yaml"}
    scope = HealthScope(bindings=(FixBinding("hf_bp", "unused_blueprint", "delete_blueprint",
                                             "automation/garden/frost_alert.yaml"),))
    assert matching_bindings(scope, "delete_blueprint", {"domain": "automation", "path": "garden/frost_alert.yaml"})
    assert not matching_bindings(scope, "delete_blueprint", {"domain": "automation", "path": "garden/other.yaml"})
    assert not matching_bindings(scope, "delete_blueprint", {"domain": "script", "path": "garden/frost_alert.yaml"})
