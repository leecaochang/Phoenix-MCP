"""Security Checkup, Sign-in and Access: who can sign in, from where, and what changed.

Built on Home Assistant's real auth: users, groups, refresh tokens and their last use. The checks
report failed sign-ins and their addresses, bans switched off, administrators without a second
factor, many administrators, sessions used from a new public address (the first checkup only
learns), idle long-lived tokens and ones used from outside, users and administrators added since
the last checkup, and integrations added lately. Exposure covers trusted networks, wide proxy
ranges, webhooks open to the internet, plain HTTP outside and no uptime monitor; Secrets finds
credentials written into YAML by key name without ever showing them; Phoenix covers idle keys and
OAuth sign-ins and pass-through keys that never expire. Security findings are never judged by the
reviewing model and reach a cloud model only with people, addresses and the names people chose
masked, and only with evidence known to carry none of them.
"""

from __future__ import annotations

from datetime import timedelta, timezone
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.auth import AuthManager
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.health import core_changes, notices, outside, security, security_fix
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.security_files import FileSecrets, _scan_text
from custom_components.phoenix_mcp.health.store import SECURITY_SECTIONS, HealthSettings, HealthStore
from custom_components.phoenix_mcp.health.summary import summary_payload
from custom_components.phoenix_mcp.health.triage import _candidates
from custom_components.phoenix_mcp.request_authority import acting_model
from tests.runtime_fixtures import with_health_reads

OUTSIDE, HOME = "81.2.69.160", "192.168.1.20"


async def _user(hass: HomeAssistant, name: str, *, admin: bool = False):
    return await hass.auth.async_create_user(name, group_ids=[GROUP_ID_ADMIN if admin else GROUP_ID_USER])


async def _pin_mfa(hass: HomeAssistant, user) -> None:
    """Load Core's example PIN module, as auth_mfa_modules in configuration.yaml would, and turn it on for one user."""
    from homeassistant.auth.mfa_modules import auth_mfa_module_from_config

    module = await auth_mfa_module_from_config(hass, {"type": "insecure_example", "data": []})
    hass.auth._mfa_modules[module.id] = module
    await hass.auth.async_enable_user_mfa(user, module.id, {"pin": "123456"})
    assert await hass.auth.async_get_enabled_mfa(user) == {module.id: module.name}


async def _session(hass: HomeAssistant, user, address: str):
    token = await hass.auth.async_create_refresh_token(user, client_id="https://phone.example/")
    hass.auth.async_create_access_token(token, address)
    return token


async def _long_lived(hass: HomeAssistant, user, name: str, *, idle_days: int = 0, address: str | None = None):
    token = await hass.auth.async_create_refresh_token(
        user, client_name=name, token_type="long_lived_access_token", access_token_expiration=timedelta(days=3650))
    if address:
        hass.auth.async_create_access_token(token, address)
    token.created_at = utcnow() - timedelta(days=idle_days)
    if idle_days:
        token.last_used_at = None
    return token


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


async def _recorded_runs(recorder, runs: list[dict]) -> None:
    """Write earlier Home Assistant runs into the Recorder's database, before its own current run."""
    from homeassistant.components.recorder.db_schema import RecorderRuns
    from homeassistant.components.recorder.util import session_scope

    def write() -> None:
        with session_scope(hass=recorder.hass) as session:
            session.add_all(RecorderRuns(start=run["start"], end=run["end"], closed_incorrect=run["crashed"])
                            for run in runs)
    await recorder.async_add_executor_job(write)


def _ctx(hass: HomeAssistant, store: HealthStore | None = None):
    covers: dict[str, Coverage] = {}
    return with_health_reads(SimpleNamespace(hass=hass, now=utcnow(), data=SimpleNamespace(health_store=store or HealthStore()),
                           entities=er.async_get(hass), excluded_integration=lambda domain: False,
                           cover=lambda name: covers.setdefault(name, Coverage()), covers=covers, shared={}))


async def _stored(check, hass: HomeAssistant, store: HealthStore) -> list:
    """Run one section as a scan whose record is stored: what it saw is recorded, as the manager does."""
    ctx = _ctx(hass, store)
    found = await check(ctx)
    security.record_seen(store, ctx.shared.get(security.SEEN_KEY), ctx.now)
    return found


def _page(*messages: str, count: int = 1):
    return SimpleNamespace(entries=[{"occurrences": count, "latest_occurred": "2026-11-23T08:00:00+00:00",
                                     "messages": list(messages)}])


@pytest.fixture
def quiet(monkeypatch):
    """No failed sign-ins and bans on, unless a test says otherwise."""
    monkeypatch.setattr(security, "collect_log_entries", lambda *_a, **_k: SimpleNamespace(entries=[]))
    monkeypatch.setattr(security, "async_ws_command", AsyncMock(return_value={
        "active_config_type": "stable", "stable": {"login_attempts_threshold": 5, "ip_ban_enabled": True}}))


async def test_failed_sign_ins_and_bans_switched_off(hass: HomeAssistant, monkeypatch):
    monkeypatch.setattr(security, "collect_log_entries", lambda *_a, **_k: _page(
        f"Login attempt or request with invalid authentication from {OUTSIDE} ({OUTSIDE}). Requested URL: '/auth/token'.",
        f"Login attempt or request with invalid authentication from nas.local ({HOME}).", count=12))
    monkeypatch.setattr(security, "async_ws_command", AsyncMock(return_value={
        "active_config_type": "stable", "stable": {"login_attempts_threshold": -1, "ip_ban_enabled": True}}))
    by = {f.problem: f for f in await security.signin(_ctx(hass))}
    assert by["signin_failed"].params == {"count": 12} and by["signin_failed"].severity == "medium"
    assert by["signin_failed"].evidence["addresses"] == [OUTSIDE, HOME]
    assert by["signin_bans_off"].evidence == {"login_attempts_threshold": -1, "ip_ban_enabled": True}
    assert by["signin_bans_off"].severity == "medium"
    hass.config.external_url = "https://home.example"
    by = {f.problem: f for f in await security.signin(_ctx(hass))}
    assert by["signin_bans_off"].severity == "high"


async def test_bans_on_or_an_unreadable_setting_report_nothing(hass: HomeAssistant, quiet, monkeypatch):
    """Bans on report nothing; settings Home Assistant cannot give count as not checked."""
    ctx = _ctx(hass)
    assert not [f for f in await security.signin(ctx) if f.problem == "signin_bans_off"]
    assert ctx.covers.get("signin", Coverage()).not_checked == 0
    from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError

    monkeypatch.setattr(security, "async_ws_command", AsyncMock(side_effect=WsCommandNotDispatchedError("http/config")))
    ctx = _ctx(hass)
    assert not [f for f in await security.signin(ctx) if f.problem == "signin_bans_off"]
    assert ctx.covers["signin"].not_checked == 1


async def test_proxies_count_as_not_checked_when_the_settings_cannot_be_read(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    monkeypatch.setattr(security, "async_ws_command", AsyncMock(side_effect=security.WsDispatchError("gone")))
    ctx = _scan_ctx(hass)
    assert not [f for f in await security.exposure(ctx) if f.problem == "exposure_wide_proxies"]
    assert ctx.covers["exposure"].not_checked >= 1
    monkeypatch.setattr(security, "async_ws_command", _http(use_x_forwarded_for=False))
    ctx = _scan_ctx(hass)
    await security.exposure(ctx)
    assert ctx.covers.get("exposure", Coverage()).not_checked == 0


async def test_administrators_without_a_second_factor_and_many_administrators(hass: HomeAssistant, quiet):
    admins = [await _user(hass, f"Admin {n}", admin=True) for n in range(4)]
    await _user(hass, "Kid")
    await _pin_mfa(hass, admins[0])
    found = await security.signin(_ctx(hass))
    no_mfa = sorted(f.name for f in found if f.problem == "signin_admin_no_mfa")
    assert no_mfa == ["Admin 1", "Admin 2", "Admin 3"]
    many = next(f for f in found if f.problem == "signin_many_admins")
    assert many.params == {"count": 4} and many.evidence["users"] == ["Admin 0", "Admin 1", "Admin 2", "Admin 3"]


async def test_a_new_public_sign_in_place_is_reported_after_the_first_checkup_learns(hass: HomeAssistant, quiet):
    store = HealthStore()
    user = await _user(hass, "Ann")
    await _session(hass, user, OUTSIDE)
    await _session(hass, user, HOME)
    first = await _stored(security.signin, hass, store)
    assert not [f for f in first if f.problem == "signin_new_place"]
    assert set(store.signin_places[user.id]) == {OUTSIDE}
    await _session(hass, user, "81.2.69.192")
    second = [f for f in await _stored(security.signin, hass, store) if f.problem == "signin_new_place"]
    assert [(f.name, f.evidence["address"]) for f in second] == [("Ann", "81.2.69.192")]
    assert not [f for f in await _stored(security.signin, hass, store) if f.problem == "signin_new_place"]
    # Someone who only ever signed in at home is reported the first time they sign in from outside.
    homebody = await _user(hass, "Bob")
    await _session(hass, homebody, HOME)
    assert not [f for f in await _stored(security.signin, hass, store) if f.problem == "signin_new_place"]
    await _session(hass, homebody, OUTSIDE)
    away = [f for f in await _stored(security.signin, hass, store) if f.problem == "signin_new_place"]
    assert [(f.name, f.evidence["address"]) for f in away] == [("Bob", OUTSIDE)]


async def test_a_new_place_or_administrator_stays_new_until_a_scan_reporting_it_is_stored(hass: HomeAssistant, quiet):
    """Detection records nothing itself: a scan that fails before it is stored, or a re-check, leaves
    the remembered places and users as they were, so the next scan still reports the change."""
    store = HealthStore()
    user = await _user(hass, "Ann")
    await _session(hass, user, OUTSIDE)
    await _stored(security.signin, hass, store)
    await _session(hass, user, "81.2.69.192")
    for _ in range(2):  # a scan that is never stored, then another pass
        again = [f for f in await security.signin(_ctx(hass, store)) if f.problem == "signin_new_place"]
        assert [f.evidence["address"] for f in again] == ["81.2.69.192"]
    assert set(store.signin_places[user.id]) == {OUTSIDE}

    await _user(hass, "Owner", admin=True)
    bob = await _user(hass, "Bob")
    await _stored(security.access, hass, store)
    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    await hass.auth.async_update_user(bob, group_ids=[admin_group.id])
    for _ in range(2):
        found = [f.problem for f in await security.access(_ctx(hass, store)) if f.name == "Bob"]
        assert found == ["user_new_admin"]
    assert store.security_users[bob.id]["admin"] is False


async def test_a_failed_sign_in_counts_only_the_address_home_assistant_wrote(hass: HomeAssistant, quiet, monkeypatch):
    """The ban log line goes on with the visitor's URL and browser name, which can repeat the words."""
    monkeypatch.setattr(security, "collect_log_entries", lambda *_a, **_k: _page(
        f"Login attempt or request with invalid authentication from {HOME} ({HOME}). Requested URL: '/auth/token'. "
        "(Mozilla invalid authentication from decoy (8.8.8.8) invalid authentication from x (1.1.1.1))"))
    failed = next(f for f in await security.signin(_ctx(hass)) if f.problem == "signin_failed")
    assert failed.evidence["addresses"] == [HOME] and failed.severity == "low"


async def test_the_places_of_a_removed_or_deactivated_user_are_forgotten(hass: HomeAssistant, quiet):
    store = HealthStore()
    await _user(hass, "Owner", admin=True)
    ann, bob = await _user(hass, "Ann"), await _user(hass, "Bob")
    await _session(hass, ann, OUTSIDE)
    await _session(hass, bob, "81.2.69.192")
    await _stored(security.signin, hass, store)
    assert {user_id for user_id, places in store.signin_places.items() if places} == {ann.id, bob.id}
    await hass.auth.async_update_user(ann, is_active=False)
    await hass.auth.async_remove_user(bob)
    await _stored(security.signin, hass, store)
    assert ann.id not in store.signin_places and bob.id not in store.signin_places


# Core records each use of a long-lived token from 2026.12; before, only when it is made.
records_use = pytest.mark.skipif(not callable(getattr(AuthManager, "async_log_access_token_usage", None)),
                                 reason="this Home Assistant does not record long-lived token use")


@records_use
async def test_idle_long_lived_tokens_and_ones_used_from_outside(hass: HomeAssistant):
    user = await _user(hass, "Ann", admin=True)
    await _long_lived(hass, user, "Old script", idle_days=120)
    await _long_lived(hass, user, "Cloud bridge", address=OUTSIDE)
    await _long_lived(hass, user, "Wall tablet", address=HOME)
    found = {f.name: f for f in await security.access(_ctx(hass)) if f.problem.startswith("token_")}
    assert set(found) == {"Old script", "Cloud bridge"}
    assert found["Old script"].problem == "token_unused" and found["Old script"].params == {"days": 120}
    assert found["Cloud bridge"].problem == "token_used_outside" and found["Cloud bridge"].evidence["address"] == OUTSIDE


@records_use
async def test_a_long_lived_token_in_use_is_not_idle(hass: HomeAssistant):
    """Each request Core authenticates with the token moves its last use, so a daily script stays quiet."""
    user = await _user(hass, "Ann", admin=True)
    token = await _long_lived(hass, user, "Daily script", idle_days=400)
    hass.auth.async_log_access_token_usage(token, HOME)
    assert not [f for f in await security.access(_ctx(hass)) if f.problem.startswith("token_")]


async def test_without_recorded_use_long_lived_tokens_are_counted_not_judged(hass: HomeAssistant, monkeypatch):
    """A Core that records only a token's creation gets neither finding, and every token counts as not checked."""
    monkeypatch.delattr(type(hass.auth), "async_log_access_token_usage", raising=False)
    user = await _user(hass, "Ann", admin=True)
    await _long_lived(hass, user, "Old script", idle_days=400)
    await _long_lived(hass, user, "Cloud bridge", address=OUTSIDE)
    ctx = _ctx(hass)
    assert not [f for f in await security.access(ctx) if f.problem.startswith("token_")]
    assert ctx.covers["access"].not_checked == 2


async def test_users_and_administrators_added_since_the_last_checkup(hass: HomeAssistant):
    store = HealthStore()
    await _user(hass, "Owner", admin=True)  # the first user Home Assistant makes is its owner
    ann = await _user(hass, "Ann")
    assert not [f for f in await _stored(security.access, hass, store) if f.problem.startswith("user_")]
    await _user(hass, "Guest", admin=True)
    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    await hass.auth.async_update_user(ann, group_ids=[admin_group.id])
    by = {(f.problem, f.name): f for f in await _stored(security.access, hass, store) if f.problem.startswith("user_")}
    assert set(by) == {("user_added", "Guest"), ("user_new_admin", "Ann")}
    assert by[("user_added", "Guest")].severity == "high" and by[("user_added", "Guest")].params == {"admin": True}


async def test_integrations_added_lately(hass: HomeAssistant, enable_custom_integrations):
    """Core's loader finds the custom integrations; one added lately raises the finding to Medium."""
    custom = MockConfigEntry(domain="phoenix_mcp", title="Phoenix MCP")
    custom.add_to_hass(hass)
    object.__setattr__(custom, "created_at", utcnow() - timedelta(days=2))
    MockConfigEntry(domain="hue", title="Hue bridge").add_to_hass(hass)
    old = MockConfigEntry(domain="met", title="Weather")
    old.add_to_hass(hass)
    object.__setattr__(old, "created_at", utcnow() - timedelta(days=200))
    found = next(f for f in await security.access(_ctx(hass)) if f.problem == "integrations_added")
    assert found.severity == "medium" and found.params == {"count": 2, "days": 30}
    added = found.evidence["integrations"]
    assert [(item["name"], item["domain"], item["custom"]) for item in added] == [
        ("Hue bridge", "hue", False), ("Phoenix MCP", "phoenix_mcp", True)]
    assert all(item["added"].endswith("+00:00") for item in added)


async def test_restarts_list_each_run_newest_first_with_how_it_ended(recorder_mock, hass: HomeAssistant):
    """A crashed run is the one that crashed: its start is when that run began, and the run after it is clean."""
    start = utcnow().replace(tzinfo=None) - timedelta(days=2)
    # Eight earlier runs; the Recorder's own current run is the ninth, still running.
    await _recorded_runs(recorder_mock, [
        {"start": start + timedelta(hours=i), "end": start + timedelta(hours=i, minutes=50), "crashed": i == 3}
        for i in range(8)])
    found = await security._restarts(_ctx(hass))
    assert found is not None and found.severity == "medium"
    assert found.params == {"count": 9, "crashes": 1, "days": 7}
    shown = found.evidence["runs"]
    assert shown[0]["end"] is None and shown[0]["start"].endswith("+00:00")
    assert [run["crashed"] for run in shown] == [False, False, False, False, False, True, False, False, False]
    assert shown[5]["start"] == (start + timedelta(hours=3)).replace(tzinfo=timezone.utc).isoformat()


async def test_restarts_keep_a_crash_older_than_the_newest_runs(recorder_mock, hass: HomeAssistant):
    """Many clean starts after a crash never push the crash, the reason for Medium, out of the list."""
    start = utcnow().replace(tzinfo=None) - timedelta(days=5)
    await _recorded_runs(recorder_mock, [
        {"start": start + timedelta(minutes=10 * i), "end": start + timedelta(minutes=10 * i + 5), "crashed": i == 0}
        for i in range(30)])
    found = await security._restarts(_ctx(hass))
    shown = found.evidence["runs"]
    assert len(shown) == security._NAMES_SHOWN + 1
    assert shown[-1]["crashed"] and shown[-1]["start"] == start.replace(tzinfo=timezone.utc).isoformat()
    assert not any(run["crashed"] for run in shown[:-1])


def test_people_and_addresses_are_masked_with_one_label_per_value():
    finding = {"section": "signin", "object_kind": "user", "object_id": "u1", "name": "Ann",
               "evidence": {"addresses": [OUTSIDE, HOME, OUTSIDE], "users": ["Ann", "Bob"], "client": "app"}}
    out = security.masked(finding)
    assert out["name"] == "user A" and out["object_id"] == "user"
    # The client a session signed in with is the page's origin, the outside address: it stays home.
    assert out["evidence"] == {"addresses": ["public address 1", "local address", "public address 1"],
                               "users": ["user A", "user B"]}


def test_a_session_signed_in_from_the_outside_address_never_shows_it():
    """Home Assistant names a browser session's client by the origin of the page that signed in."""
    finding = {"object_kind": "user", "name": "Ann", "object_id": f"uid:{OUTSIDE}", "problem": "signin_new_place",
               "evidence": {"address": OUTSIDE, "client": "https://home.example.org/", "last_used": "2026-12-01"}}
    out = security.masked(finding)
    assert out["evidence"] == {"address": "public address 1", "last_used": "2026-12-01"}
    assert "home.example.org" not in str(out) and "Ann" not in str(out)


def test_names_of_screens_mqtt_entries_and_new_integrations_read_as_labels():
    screens = {"object_kind": "user", "name": "Ann Wall Tablet", "object_id": "uid", "problem": "signin_screen_admin",
               "evidence": {"screens": ["Ann Wall Tablet", "Ann's iPad Kiosk", "Ann Wall Tablet"]}}
    assert security.masked(screens)["evidence"] == {"screens": ["screen 1", "screen 2", "screen 1"]}
    mqtt = {"object_kind": "user", "name": "Ann", "object_id": "uid", "evidence": {"entry": "Ann's broker"}}
    assert security.masked(mqtt)["evidence"] == {"entry": "entry 1"}
    added = {"object_kind": "system", "name": "Home Assistant", "object_id": "integrations_added",
             "evidence": {"integrations": [{"name": "Ann's iPhone", "domain": "mobile_app", "custom": False,
                                            "added": "2026-12-01"}]}}
    assert security.masked(added)["evidence"] == {"integrations": [
        {"name": "entry 1", "domain": "mobile_app", "custom": False, "added": "2026-12-01"}]}


def test_evidence_not_known_to_be_plain_stays_out_of_a_cloud_models_copy():
    finding = {"object_kind": "system", "name": "Home Assistant",
               "evidence": {"new_field": "Ann's laptop", "created": "2026-12-01", "version": "1.2"}}
    assert security.masked(finding)["evidence"] == {"created": "2026-12-01", "version": "1.2"}


def test_remote_frontend_code_keeps_its_address():
    """The outside address of the home is masked; the server frontend code loads from is someone else's."""
    finding = {"object_kind": "frontend_code", "name": "cdn.example.com/card.js",
               "evidence": {"url": "https://cdn.example.com/card.js", "host": "cdn.example.com"}}
    assert security.masked(finding)["evidence"] == finding["evidence"]


async def test_an_approved_repair_names_the_target_not_the_name_a_person_chose(hass: HomeAssistant):
    admin = await _user(hass, "Admin", admin=True)
    token = await _long_lived(hass, admin, "Ann's laptop", idle_days=200)
    result, outcome, _ = await security_fix.execute_security_fix(
        {"action": "delete_token", "target": token.id}, SimpleNamespace(created_by="a"), hass, SimpleNamespace())
    assert outcome == "allowed"
    # get_approval_status returns this text to the agent, which read the token as "token 1".
    assert json.loads(result["content"][0]["text"]) == {"deleted_token": token.id}


async def test_the_agent_reads_a_security_finding_masked_unless_its_model_runs_at_home():
    finding = {"ref": "hf_s", "section": "signin", "problem": "signin_new_place", "object_kind": "user",
               "object_id": "u1", "name": "Ann", "evidence": {"address": OUTSIDE}}
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [finding]}))
    for kind, name, address in (("anthropic", "user A", "public address 1"), ("ollama", "Ann", OUTSIDE)):
        marker = acting_model.set((kind, "m"))
        try:
            content, outcome, _ = await run_get_finding({"ref": "hf_s"}, object(), object(), data)
        finally:
            acting_model.reset(marker)
        text = content["content"][0]["text"]
        assert outcome == "allowed" and name in text and address in text, (kind, text)


def test_security_findings_never_reach_the_review_or_the_summary():
    scan = {"findings": [{"ref": "a", "section": "signin", "severity": "high", "problem": "signin_failed"},
                         {"ref": "b", "section": "devices", "severity": "low", "problem": "device_offline"}]}
    assert [item["ref"] for item in _candidates(scan, {})] == ["b"]
    assert [row.get("problem") for row in summary_payload(scan)["findings"]] == ["device_offline"]


def test_the_security_switch_and_its_sections_default_on():
    settings = HealthSettings.from_dict({})
    assert settings.security_enabled and all(settings.sections[name] for name in SECURITY_SECTIONS)
    assert HealthSettings.from_dict({"security_enabled": False}).security_enabled is False
    assert HealthSettings.from_dict({"sections": {"signin": False}}).sections["signin"] is False


# Exposure, Secrets and Phoenix -----------------------------------------------------------------

def _scan_ctx(hass: HomeAssistant, data=None):
    """A context with the live states, a shared cache and Phoenix's data, as a scan builds it."""
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey

    ctx = _ctx(hass)
    ctx.data = data or ctx.data
    ctx.states = lambda domain=None: hass.states.async_all(domain)
    # The grant the scan runs as: an edit's writability is asked as it.
    ctx.key = HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(),
                             created_by="admin", expires_at=utcnow() + timedelta(hours=1))
    return ctx


def _http(**active):
    return AsyncMock(return_value={"active_config_type": "stable", "stable": active})


async def test_trusted_networks_are_reported_and_a_public_range_is_high(hass: HomeAssistant, tmp_path, monkeypatch):
    from homeassistant.auth.providers import auth_provider_from_config

    hass.config.config_dir = str(tmp_path)
    provider = await auth_provider_from_config(hass, hass.auth._store, {
        "type": "trusted_networks", "trusted_networks": ["192.168.1.0/24", "0.0.0.0/0"], "allow_bypass_login": True})
    # Core has no public call to add a provider after start; the auth manager keys them by type and id.
    monkeypatch.setitem(hass.auth._providers, (provider.type, provider.id), provider)
    found = {f.problem: f for f in await security.exposure(_scan_ctx(hass))}
    trusted = found["exposure_trusted_networks"]
    assert trusted.severity == "high" and trusted.manual == "yaml_edit"
    assert trusted.evidence == {"networks": ["192.168.1.0/24", "0.0.0.0/0"], "allow_bypass_login": True}


@pytest.mark.parametrize(("proxies", "severity"), [
    (["0.0.0.0/0"], "high"), (["81.2.69.0/24"], "high"), (["10.0.0.0/8"], "low"), (["172.30.33.0/24"], None),
    (["::1", "fd00::/64"], None),
])
async def test_wide_trusted_proxy_ranges(hass: HomeAssistant, tmp_path, monkeypatch, proxies, severity):
    hass.config.config_dir = str(tmp_path)
    monkeypatch.setattr(security, "async_ws_command", _http(use_x_forwarded_for=True, trusted_proxies=proxies))
    found = [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_wide_proxies"]
    assert [f.severity for f in found] == ([severity] if severity else [])


async def test_proxies_matter_only_while_forwarded_addresses_are_used(hass: HomeAssistant, tmp_path, monkeypatch):
    hass.config.config_dir = str(tmp_path)
    monkeypatch.setattr(security, "async_ws_command", _http(use_x_forwarded_for=False, trusted_proxies=["0.0.0.0/0"]))
    assert not [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_wide_proxies"]


async def test_an_open_webhook_is_found_in_every_loaded_automation(hass: HomeAssistant, tmp_path, quiet):
    """One with no ID, and one whose blueprint opens the webhook, are read as Home Assistant runs them."""
    hass.config.config_dir = str(tmp_path)
    folder = tmp_path / "blueprints" / "automation" / "x"
    folder.mkdir(parents=True)
    (folder / "hook.yaml").write_text(
        "blueprint:\n  name: Hook\n  domain: automation\n  input:\n    hook:\ntriggers:\n  - trigger: webhook\n"
        "    webhook_id: !input hook\n    local_only: false\nactions: []\n")
    hook = {"trigger": "webhook", "webhook_id": "by-hand", "local_only": False}
    assert await async_setup_component(hass, "webhook", {})
    assert await async_setup_component(hass, "automation", {"automation": [
        {"alias": "By hand", "triggers": [hook], "actions": []},
        {"id": "made", "alias": "Made", "use_blueprint": {"path": "x/hook.yaml", "input": {"hook": "from-blueprint"}}},
        {"id": "home", "alias": "Home", "triggers": [{**hook, "webhook_id": "inside", "local_only": True}], "actions": []}]})
    await hass.async_block_till_done()
    ctx = _scan_ctx(hass)
    found = {f.object_id: f for f in await security.exposure(ctx) if f.problem == "exposure_webhook_open"}
    assert set(found) == {"automation.by_hand", "made"}
    assert all(f.manual == "webhook_local_only" and f.fix is None for f in found.values())
    assert found["made"].panel == {"evidence": {"webhook_ids": ["from-blueprint"]}}
    assert ctx.read_everything("exposure")


async def test_webhook_triggers_open_to_the_internet_show_their_id_to_the_operator_only(hass: HomeAssistant, tmp_path, quiet):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "automations.yaml").write_text(
        "- id: open\n  alias: Doorbell\n  triggers:\n    - trigger: webhook\n      webhook_id: s3cr3t-hook\n"
        "      local_only: false\n  actions: []\n"
        "- id: home\n  alias: Local\n  triggers:\n    - trigger: webhook\n      webhook_id: other-hook\n  actions: []\n"
        "- id: quiet\n  alias: Disabled\n  triggers:\n    - trigger: webhook\n      webhook_id: x\n      local_only: false\n"
        "  actions: []\n", encoding="utf-8")
    hass.states.async_set("automation.doorbell", "on", {"id": "open", "friendly_name": "Doorbell"})
    hass.states.async_set("automation.local", "on", {"id": "home", "friendly_name": "Local"})
    hass.states.async_set("automation.disabled", "off", {"id": "quiet", "friendly_name": "Disabled"})
    found = [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_webhook_open"]
    assert [(f.object_kind, f.object_id, f.name, f.severity) for f in found] == [("automation", "open", "Doorbell", "low")]
    # The agent and the review model read the finding without the panel copy, which holds the ID.
    assert "s3cr3t" not in repr({key: value for key, value in found[0].to_dict().items() if key != "panel"})
    assert found[0].panel == {"evidence": {"webhook_ids": ["s3cr3t-hook"]}}


@pytest.mark.parametrize(("url", "reported"), [
    ("http://home.example.com", True), ("http://81.2.69.160:8123", True), ("https://home.example.com", False),
    ("http://192.168.1.5:8123", False), ("http://homeassistant.local:8123", False), (None, False),
])
async def test_an_outside_address_on_plain_http(hass: HomeAssistant, tmp_path, quiet, url, reported):
    hass.config.config_dir = str(tmp_path)
    hass.config.external_url = url
    found = [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_plain_http"]
    assert bool(found) is reported
    if found:
        assert found[0].severity == "high" and "/" not in found[0].evidence["url"].split("://", 1)[1]


async def test_an_outside_uptime_monitor_is_found_by_integration_or_configuration(hass: HomeAssistant, tmp_path, quiet):
    hass.config.config_dir = str(tmp_path)
    assert [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_no_monitor"]
    (tmp_path / "configuration.yaml").write_text(
        "rest_command:\n  heartbeat:\n    url: https://hc-ping.com/abc\n", encoding="utf-8")
    assert not [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_no_monitor"]
    (tmp_path / "configuration.yaml").write_text("", encoding="utf-8")
    MockConfigEntry(domain="uptime_kuma").add_to_hass(hass)
    assert not [f for f in await security.exposure(_scan_ctx(hass)) if f.problem == "exposure_no_monitor"]


async def test_secrets_written_into_yaml_are_found_by_key_name_and_shown_to_the_operator_only(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text(
        "mqtt:\n  password: hunter2   # old\n  api_key: !secret mqtt_key\n"
        "sensor:\n  - platform: rest\n    token: \"{{ states('input_text.t') }}\"\n    Password: 'swordfish'\n"
        "    pin: 17\n    password_hint: nope\n"
        "camera:\n  - platform: generic\n    stream_source: rtsp://admin:pa55@192.168.1.9/live\n"
        "    still_image_url: !secret cam_url\n# password: commented\n", encoding="utf-8")
    (tmp_path / "secrets.yaml").write_text("mqtt_key: abc\npassword: inthesecretsfile\n", encoding="utf-8")
    for folder in ("esphome", ".storage", "zigbee2mqtt"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "x.yaml").write_text("password: skipped\n", encoding="utf-8")
    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "lock.yaml").write_text("lock:\n  - access_token: abcdef\n", encoding="utf-8")
    found = {(f.problem, f.object_id): f for f in await security.secrets(_scan_ctx(hass))}
    assert set(found) == {("secret_in_yaml", "configuration.yaml"), ("secret_in_url", "configuration.yaml:url"),
                          ("secret_in_comment", "configuration.yaml:comment"), ("secret_in_yaml", "packages/lock.yaml")}
    # Commented out, it is still in the file: its own finding, by line number only.
    comment = found[("secret_in_comment", "configuration.yaml:comment")]
    assert comment.evidence == {"lines": ["14"]} and comment.manual == "remove_secret_comment" and comment.severity == "medium"
    assert found[("secret_in_yaml", "configuration.yaml")].evidence == {"lines": ["2 password", "7 Password"]}
    assert found[("secret_in_yaml", "configuration.yaml")].params == {"count": 2}
    assert found[("secret_in_url", "configuration.yaml:url")].evidence == {"lines": ["12"]}
    assert found[("secret_in_yaml", "packages/lock.yaml")].evidence == {"lines": ["2 access_token"]}
    # What a model reads names lines and keys only; the operator's panel copy has the lines as written.
    shown = repr([{key: value for key, value in f.to_dict().items() if key != "panel"} for f in found.values()])
    for value in ("hunter2", "swordfish", "pa55", "abcdef", "skipped", "inthesecretsfile", "commented"):
        assert value not in shown
    panel = repr([f.panel for f in found.values()])
    for value in ("hunter2", "swordfish", "pa55", "abcdef", "commented"):
        assert value in panel
    for value in ("skipped", "inthesecretsfile"):
        assert value not in panel


async def test_phoenix_idle_keys_open_ended_pass_through_and_idle_oauth(hass: HomeAssistant, tmp_path):
    """Phoenix findings name an idle key, a pass-through key with no end, and an idle OAuth sign-in."""
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    from tests.runtime_fixtures import make_active_access_key, make_admin_data

    hass.config.config_dir = str(tmp_path)
    idle = make_active_access_key("Old laptop")
    idle.created_at = utcnow() - timedelta(days=200)
    idle.last_used_at = utcnow() - timedelta(days=120)
    open_ended = make_active_access_key("Pass-through", pass_through=True)
    open_ended.last_used_at = utcnow()
    expiring = make_active_access_key("Short pass-through", pass_through=True)
    expiring.expires_at = utcnow() + timedelta(days=7)
    expiring.last_used_at = utcnow()
    data = make_admin_data([idle, open_ended, expiring])
    open_ended.oauth_enabled = True
    await data.oauth_grants.async_create(access_key=open_ended, generation=open_ended.oauth_generation,
                                         client_id="https://app.example/", client_name="Chat app",
                                         redirect_host="app.example", created_by="user1")
    grant = data.oauth_grants.list_for_key(open_ended.id)[0]
    grant.created_at = grant.last_used_at = utcnow() - timedelta(days=95)
    data.store.get_settings.return_value = GlobalSettings()
    found = {(f.problem, f.name): f for f in await security.phoenix(_scan_ctx(hass, data))}
    assert set(found) == {("phoenix_key_unused", "Old laptop"), ("phoenix_passthrough_forever", "Pass-through"),
                          ("phoenix_oauth_unused", "Chat app")}
    assert found[("phoenix_key_unused", "Old laptop")].params == {"days": 120}
    # When a pass-through key was made says nothing about its fix; when it was last used may.
    assert set(found[("phoenix_passthrough_forever", "Pass-through")].evidence) == {"last_used"}
    assert found[("phoenix_oauth_unused", "Chat app")].evidence["key"] == "Pass-through"


async def test_a_guardrail_on_something_that_is_gone_is_reported(hass: HomeAssistant):
    """A restriction that covers nothing any more is said, and a hidden item's name stays from the agent."""
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.rules import GlobalRules
    from tests.runtime_fixtures import make_admin_data

    data = make_admin_data([])
    data.rules = rules = GlobalRules()
    hass.data[DOMAIN] = data
    hass.states.async_set("lock.front", "locked")
    for level, key, mode in (("entities", "lock.front", "hide"), ("entities", "lock.old_gate", "hide"),
                             ("devices", "gone_device", "confirm"), ("areas", "old_room", "allow")):
        await rules.async_set(hass, level, key, mode)
    found = {f.object_id: f for f in await security.phoenix(_scan_ctx(hass, data))}
    assert {key: (f.problem, f.severity, f.name, f.agent_hidden) for key, f in found.items()} == {
        "entities:lock.old_gate": ("phoenix_guardrail_unmatched", "medium", "lock.old_gate", True),
        "devices:gone_device": ("phoenix_guardrail_unmatched", "medium", "gone_device", False)}
    # An unreadable file hides everything and has its own notice, so nothing is said about single rules.
    rules.unreadable = "broken"
    assert await security.phoenix(_scan_ctx(hass, data)) == []


def test_names_people_choose_and_home_hosts_are_masked_for_a_cloud_model():
    """A token's or a Phoenix key's name can be a person's, and a redirect host on the home network
    names a machine there: each reads as a label. A public app domain and an app's own name stay."""
    token = {"object_kind": "token", "name": "Anna's laptop", "evidence": {"address": "81.2.69.160"}}
    assert security.masked(token)["name"] == "token 1"
    key = {"object_kind": "access_key", "name": "Anna's Claude", "evidence": {}}
    assert security.masked(key)["name"] == "key 1"
    grant = {"object_kind": "oauth_grant", "name": "Claude",
             "evidence": {"key": "Anna's Claude", "host": "claude.ai"}}
    out = security.masked(grant)
    assert out["name"] == "Claude" and out["evidence"] == {"key": "key 1", "host": "claude.ai"}
    for local in ("192.168.1.20", "nas.local", "printer", "[fd00::1]"):
        assert security.masked({"object_kind": "oauth_grant", "evidence": {"host": local}})["evidence"]["host"] == "local host"
    hidden = {"object_kind": "system", "evidence": {"proxy_addresses": ["172.30.32.1", "127.0.0.1"]}}
    assert security.masked(hidden)["evidence"]["proxy_addresses"] == ["local address", "local address"]


def test_ranges_and_the_outside_address_are_masked_too():
    finding = {"section": "exposure", "object_kind": "system", "name": "Home Assistant",
               "evidence": {"networks": ["192.168.1.0/24", "0.0.0.0/0"], "url": "http://home.example.com"}}
    assert security.masked(finding)["evidence"] == {"networks": ["local range", "public range 1"],
                                                    "url": "outside address"}


@pytest.mark.parametrize(("address", "reported"), [("172.30.33.2", True), ("172.30.32.1", True), ("127.0.0.1", True),
                                                   ("::1", True), ("192.168.1.20", False), (OUTSIDE, False),
                                                   ("172.30.34.2", False)])
async def test_sessions_through_a_proxy_that_hides_addresses_are_reported(hass: HomeAssistant, quiet, address, reported):
    user = await _user(hass, "Ann")
    await _session(hass, user, address)
    found = [f for f in await security.signin(_ctx(hass)) if f.problem == "signin_addresses_hidden"]
    assert bool(found) is reported
    if found:
        assert found[0].params == {"count": 1} and found[0].evidence == {"proxy_addresses": [address]}
        assert found[0].severity == "low" and found[0].manual == "forwarded_headers"


async def test_proxy_sessions_weigh_more_when_reachable_from_outside(hass: HomeAssistant, quiet):
    hass.config.external_url = "https://home.example"
    await _session(hass, await _user(hass, "Ann"), "172.30.33.2")
    found = next(f for f in await security.signin(_ctx(hass)) if f.problem == "signin_addresses_hidden")
    assert found.severity == "medium"


async def test_a_loaded_cloud_integration_alone_is_not_reachable_from_outside(hass: HomeAssistant):
    """default_config loads cloud without a subscription; only remote access turned on counts."""
    from homeassistant.components import cloud

    hass.config.external_url = None
    assert security.reachable_from_outside(hass) is False
    # Loaded but not signed in: Home Assistant's own check raises CloudNotAvailable.
    assert await async_setup_component(hass, "cloud", {})
    await hass.async_block_till_done()
    assert "cloud" in hass.config.components
    with pytest.raises(cloud.CloudNotAvailable):
        cloud.async_remote_ui_url(hass)
    assert security.reachable_from_outside(hass) is False
    with patch.object(cloud, "async_remote_ui_url", autospec=True, return_value="https://abc.ui.nabu.casa"):  # Core cannot: remote access signed in needs a Nabu Casa subscription
        assert security.reachable_from_outside(hass) is True
    # The signed-out cloud still loaded: the external URL alone makes the home reachable.
    hass.config.external_url = "https://home.example"
    assert security.reachable_from_outside(hass) is True


async def test_add_on_tokens_and_old_sessions_through_a_proxy_are_not_reported(hass: HomeAssistant, quiet):
    user = await _user(hass, "Ann")
    # An add-on such as Node-RED signs in from the add-on network with a long-lived token.
    await _long_lived(hass, user, "Node-RED", address="172.30.33.5")
    old = await _session(hass, user, "172.30.33.2")
    old.last_used_at = utcnow() - timedelta(days=security.PROXY_SESSION_DAYS + 1)
    assert not [f for f in await security.signin(_ctx(hass)) if f.problem == "signin_addresses_hidden"]


# Shared screens, MQTT logins and the www folder --------------------------------------------------

def _named(user, username: str):
    """Give a test user a password sign-in name, as Home Assistant's own sign-in records it."""
    from homeassistant.auth.models import Credentials

    user.credentials.append(Credentials(auth_provider_type="homeassistant", auth_provider_id=None,
                                        data={"username": username}))
    return user


async def test_a_screen_signed_in_as_an_administrator_is_reported(hass: HomeAssistant, quiet):
    admin = _named(await _user(hass, "Ann", admin=True), "ann")
    await _user(hass, "Kitchen Panel")
    local_panel = await _user(hass, "Hall Tablet")
    local_panel.local_only = True
    plain = await _user(hass, "Bob", admin=True)
    MockConfigEntry(domain="fully_kiosk", title="Wall Tablet", data={"host": "192.168.1.50"}).add_to_hass(hass)
    MockConfigEntry(domain="mobile_app", title="Bob's phone", data={"user_id": plain.id, "device_name": "Bob's phone"}).add_to_hass(hass)
    # Ann's session from the Fully Kiosk tablet's address, used this week.
    await _session(hass, admin, "192.168.1.50")
    stale = await _session(hass, plain, "192.168.1.50")
    stale.last_used_at = utcnow() - timedelta(days=security.SCREEN_RECENT_DAYS + 1)
    by = {(f.problem, f.name): f for f in await security.signin(_ctx(hass)) if f.problem.startswith("signin_screen_")}
    assert set(by) == {("signin_screen_admin", "Ann"), ("signin_screen_remote", "Kitchen Panel")}
    assert by[("signin_screen_admin", "Ann")].evidence == {"screens": ["Wall Tablet"]}
    assert by[("signin_screen_admin", "Ann")].severity == "medium" and by[("signin_screen_admin", "Ann")].manual == "screen_own_user"
    assert by[("signin_screen_remote", "Kitchen Panel")].severity == "low"


async def test_a_companion_app_screen_names_its_device(hass: HomeAssistant, quiet):
    admin = await _user(hass, "Ann", admin=True)
    MockConfigEntry(domain="mobile_app", title="Living Room Dashboard",
                    data={"user_id": admin.id, "device_name": "Living Room Dashboard"}).add_to_hass(hass)
    found = [f for f in await security.signin(_ctx(hass)) if f.problem == "signin_screen_admin"]
    assert [f.evidence for f in found] == [{"screens": ["Living Room Dashboard"]}]


@pytest.mark.parametrize("source,broker,username,expected", [
    ("user", "core-mosquitto", "ann", "signin_mqtt_admin"),
    ("user", "localhost", "ANN", "signin_mqtt_admin"),
    ("user", "core-mosquitto", "bob", "signin_mqtt_remote"),
    ("user", "core-mosquitto", "cleo", None),            # allowed to sign in only from the home network
    ("hassio", "core-mosquitto", "ann", None),           # the app's own login, set up by the Supervisor
    ("user", "core-mosquitto", "addons", None),
    ("user", "nas.example", "ann", None),                # another broker keeps its own logins
    ("user", "core-mosquitto", "someone", None),         # no Home Assistant user by that name
])
async def test_mqtt_signing_in_as_a_person_is_reported(hass: HomeAssistant, quiet, source, broker, username, expected):
    _named(await _user(hass, "Ann", admin=True), "ann")
    _named(await _user(hass, "Bob"), "bob")
    cleo = _named(await _user(hass, "Cleo"), "cleo")
    cleo.local_only = True
    MockConfigEntry(domain="mqtt", title="Mosquitto broker", source=source,
                    data={"broker": broker, "port": 1883, "username": username, "password": "s3cret-pass"}).add_to_hass(hass)
    found = [f for f in await security.signin(_ctx(hass)) if f.problem.startswith("signin_mqtt_")]
    assert [f.problem for f in found] == ([expected] if expected else [])
    if expected:
        assert found[0].evidence == {"entry": "Mosquitto broker"} and found[0].manual == "mqtt_own_user"
        assert found[0].severity == ("high" if expected == "signin_mqtt_admin" else "low")
        assert "s3cret-pass" not in str(found[0].to_dict())


def test_the_www_folder_scan_finds_files_anyone_can_download(tmp_path):
    from custom_components.phoenix_mcp.health.security_files import scan_www

    www = tmp_path / "www"
    (www / "community" / "card").mkdir(parents=True)
    (www / "backup" / "old").mkdir(parents=True)
    (www / ".git").mkdir()
    files = {
        "secrets.yaml": "api_key: abc\n", "backup/old/home-assistant_v2.db": "", "backup/old/full.tar": "",
        "notes.json": '{\n  "password": "hunter2",\n  "user": "ann"\n}\n', "blank.json": '{\n  "password": "",\n}\n',
        "card.js": "password: 'Password',\n", "floor-plan.svg": "<svg/>", ".env": "TOKEN=1\n",
        "community/card/info.yaml": "name: card\n", ".git/config": "[core]\n",
    }
    for name, text in files.items():
        (www / name).write_text(text)
    found = scan_www(str(tmp_path))
    assert sorted(found.files) == ["/local/.env", "/local/backup/old/full.tar", "/local/backup/old/home-assistant_v2.db",
                           "/local/notes.json", "/local/secrets.yaml"]
    assert found.total == 5 and found.checked == 8 and found.not_checked == 0
    assert scan_www(str(tmp_path / "missing")).files == []


async def test_www_files_rank_by_whether_home_assistant_is_reachable_from_outside(hass: HomeAssistant, tmp_path):
    from custom_components.phoenix_mcp.health.security_files import WwwFiles

    with patch.object(security, "scan_www", return_value=WwwFiles(files=["/local/a.db"], total=3, checked=9)):
        [inside] = await security._www_files(_ctx(hass))
        hass.config.external_url = "https://home.example"
        [outside] = await security._www_files(_ctx(hass))
    assert inside.problem == "exposure_www_files" and inside.params == {"count": 3}
    assert inside.evidence == {"files": ["/local/a.db"]} and inside.manual == "move_www_files"
    assert (inside.severity, outside.severity) == ("medium", "high")
    with patch.object(security, "scan_www", return_value=WwwFiles(checked=9)):
        assert await security._www_files(_ctx(hass)) == []


def test_the_www_folder_scan_groups_files_nothing_links_to_by_folder(tmp_path):
    from custom_components.phoenix_mcp.health.security_files import MAX_UNUSED_SHOWN, WWW_ROOT, local_links, scan_www

    www = tmp_path / "www"
    for folder in ("audio", "my card/img", "snapshots", "icons", ".hidden", "community/card"):
        (www / folder).mkdir(parents=True)
    files = ["audio/chime.mp3", "audio/red_alert.mp3", "audio/doorbell.mp3", "audio/.DS_Store",
             "my card/card.js", "my card/img/bg.png", "card.js", "plan (1).png", "logo.png", "config.yaml",
             "icons/sun.png", ".hidden/a.png", "community/card/demo.gif",
             *(f"snapshots/{n:02}.jpg" for n in range(MAX_UNUSED_SHOWN + 5))]
    for name in files:
        (www / name).write_text("x")
    links = local_links({"/local/audio/doorbell.mp3", "/local/plan%20(1).png"})
    found = scan_www(str(tmp_path), links, {"icons"})
    assert set(found.unused) == {"audio", "snapshots", WWW_ROOT}
    assert found.unused["audio"].first == ["/local/audio/chime.mp3", "/local/audio/red_alert.mp3"]
    # A file straight in www is judged alone: the card beside it says nothing about it; a sensitive
    # one is already its own finding.
    assert found.unused[WWW_ROOT].first == ["/local/logo.png"] and found.files == ["/local/config.yaml"]
    snaps = found.unused["snapshots"]
    assert snaps.count == MAX_UNUSED_SHOWN + 5 and len(snaps.first) == MAX_UNUSED_SHOWN
    assert snaps.first[0] == "/local/snapshots/00.jpg"
    # Without links, nothing is judged as unused.
    assert scan_www(str(tmp_path)).unused == {}
    # With the dashboards' and themes' links apart, a file only something else links to is not shown,
    # though it is used; a card's folder stays out of both.
    shown = local_links({"/local/plan%20(1).png"})
    found = scan_www(str(tmp_path), links, {"icons"}, shown)
    assert {folder: used.first for folder, used in found.not_shown.items()} == {"audio": ["/local/audio/doorbell.mp3"]}
    assert set(found.unused) == {"audio", "snapshots", WWW_ROOT}


def test_a_template_built_link_keeps_its_whole_folder_in_use():
    assert security._built_folders({"/local/icons/{{ kind }}.png", "'/local/sounds/' ~ name", "/local/plain.png"}) \
        == {"icons", "sounds"}
    assert security._built_folders({"image: /local/my%20icons/${n}.png"}) == {"my icons"}
    # A link that builds the folder itself, or a file straight in www, could be any file.
    assert security._built_folders({"/local/{{ folder }}/a.png"}) is None
    assert security._built_folders({"/local/{{ name }}"}) is None
    # A back-quoted start, as a custom card's code writes one, builds its folder too.
    assert security._built_folders({"`/local/icons/` + name"}) == {"icons"}
    # A version or anchor joined onto a whole link builds nothing: that link names its file, and taking
    # it for a file straight in www would stop the whole check.
    assert security._built_folders({"'/local/doorbell.png' ~ '?v=' ~ version", '`/local/a.png` + "?v="',
                                    "\"/local/x.png\" + '#top'"}) == set()


async def test_a_versioned_link_keeps_the_unused_file_check_running(hass: HomeAssistant, tmp_path):
    """A dashboard picture with a cache-busting version names its file, and every other folder is still judged."""
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "lovelace", {})
    await hass.data[LOVELACE_DATA].dashboards[None].async_save({"views": [{"cards": [
        {"type": "markdown", "content": "<img src=\"{{ '/local/doorbell.png' ~ '?v=' ~ states('sensor.v') }}\">"}]}]})
    hass.config.config_dir = str(tmp_path)
    for name in ("doorbell.png", "audio/chime.mp3"):
        (tmp_path / "www" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "www" / name).write_text("x")
    [unused] = [f for f in await security._www_files(_ctx(hass)) if f.problem == "exposure_www_unused"]
    assert unused.object_id == "www:audio" and unused.evidence == {"files": ["/local/audio/chime.mp3"]}


async def test_unused_www_files_come_from_what_dashboards_and_states_link_to(hass: HomeAssistant, tmp_path):
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "lovelace", {})
    await hass.data[LOVELACE_DATA].dashboards[None].async_save(
        {"views": [{"cards": [{"type": "picture", "image": "/local/audio/cover.png"}]}]})
    hass.states.async_set("camera.porch", "idle", {"entity_picture": "/local/snapshots/porch.jpg"})
    hass.config.config_dir = str(tmp_path)
    for name in ("audio/chime.mp3", "audio/cover.png", "snapshots/porch.jpg"):
        (tmp_path / "www" / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / "www" / name).write_text("x")
    unused, not_shown = await security._www_files(_ctx(hass))
    assert (unused.problem, unused.name, unused.severity) == ("exposure_www_unused", "/local/audio/", "low")
    # The camera's snapshot is used, but only by the camera, never a dashboard: anyone can still download it.
    assert (not_shown.problem, not_shown.name, not_shown.severity, not_shown.object_id, not_shown.manual) == (
        "exposure_www_not_shown", "/local/snapshots/", "low", "www-used:snapshots", "move_used_www_files")
    assert not_shown.params == {"file_count": 1} and not_shown.evidence == {"files": ["/local/snapshots/porch.jpg"]}
    assert unused.params == {"file_count": 1} and unused.evidence == {"files": ["/local/audio/chime.mp3"]}
    assert unused.manual == "move_unused_www_files" and unused.object_id == "www:audio"
    hass.config.external_url = "https://home.example"
    outside, not_shown = await security._www_files(_ctx(hass))
    assert outside.severity == "medium" and not_shown.severity == "low"
    # More files in the same folder are the same finding, so an ignored one stays ignored.
    (tmp_path / "www" / "audio" / "red_alert.mp3").write_text("x")
    more, _not_shown = await security._www_files(_ctx(hass))
    assert more.params == {"file_count": 2} and more.seal().fingerprint == outside.seal().fingerprint
    # Another health scanner being installed changes nothing: Phoenix reports from the files themselves.
    hass.config.components.add("spook")
    try:
        assert [item.problem for item in await security._www_files(_ctx(hass))] == ["exposure_www_unused", "exposure_www_not_shown"]
    finally:
        hass.config.components.remove("spook")


async def test_a_path_on_disk_into_www_counts_as_a_link_to_the_file(hass: HomeAssistant, tmp_path):
    """A Local File camera names its picture by its path on disk, and so does an automation that saves a
    snapshot. A folder of the same name elsewhere is not the www folder."""
    config = tmp_path / "config"
    for name in ("cam/latest.jpg", "relative/a.jpg", "dot/b.jpg", "made/c.jpg", "idle/d.jpg", "elsewhere/e.jpg"):
        (config / "www" / name).parent.mkdir(parents=True, exist_ok=True)
        (config / "www" / name).write_text("x")
    (tmp_path / "linked").symlink_to(config)
    hass.config.config_dir = str(tmp_path / "linked")
    hass.states.async_set("camera.porch", "idle", {"file_path": f"{config}/www/cam/latest.jpg"})
    hass.states.async_set("sensor.paths", "x", {
        "relative": "www/relative/a.jpg", "dot": "./www/dot/b.jpg",
        "made": f"{tmp_path}/linked/www//made/{{{{ now().day }}}}.jpg",
        "elsewhere": "/media/www/elsewhere/e.jpg"})
    found = {(f.problem, f.name) for f in await security._www_files(_ctx(hass))}
    assert found == {("exposure_www_not_shown", "/local/cam/"), ("exposure_www_not_shown", "/local/relative/"),
                     ("exposure_www_not_shown", "/local/dot/"), ("exposure_www_unused", "/local/idle/"),
                     ("exposure_www_unused", "/local/elsewhere/")}


async def test_an_unreadable_dashboard_stops_the_unused_files_check(hass: HomeAssistant, tmp_path):
    from homeassistant.components.lovelace.const import LOVELACE_DATA
    from homeassistant.exceptions import HomeAssistantError
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "lovelace", {})
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "www").mkdir()
    (tmp_path / "www" / "chime.mp3").write_text("x")
    with patch.object(hass.data[LOVELACE_DATA].dashboards[None], "async_load",
                      side_effect=HomeAssistantError("broken")):
        assert await security._www_files(_ctx(hass)) == []
    assert [f.name for f in await security._www_files(_ctx(hass))] == ["/local/"]


async def test_a_crash_that_ended_with_the_machine_rebooting_is_marked(recorder_mock, hass: HomeAssistant):
    """The run after a host boot began within minutes of it, so the crash before it was the machine restarting."""
    # The Recorder's own current run, started just now, is the run after the host boot.
    start = utcnow().replace(tzinfo=None) - timedelta(hours=5)
    await _recorded_runs(recorder_mock, [
        {"start": start, "end": start + timedelta(hours=1), "crashed": True},
        {"start": start + timedelta(hours=2), "end": start + timedelta(hours=3), "crashed": True}])
    boot = (start + timedelta(hours=5) - timedelta(minutes=3)).replace(tzinfo=timezone.utc)
    with patch.object(security, "host_boot", AsyncMock(return_value=boot)):
        found = await security._restarts(_ctx(hass))
    shown = found.evidence["runs"]
    assert [run.get("host_restart", False) for run in shown] == [False, True, False]
    # The earlier crash came before an ordinary start, so it stays Home Assistant's own.
    assert shown[2]["crashed"] and "host_restart" not in shown[2]


async def test_a_clean_stop_before_a_planned_reboot_is_not_marked(recorder_mock, hass: HomeAssistant):
    start = utcnow().replace(tzinfo=None) - timedelta(hours=5)
    await _recorded_runs(recorder_mock, [
        {"start": start, "end": start + timedelta(hours=1), "crashed": True},
        {"start": start + timedelta(hours=2), "end": start + timedelta(hours=3), "crashed": False}])
    boot = (start + timedelta(hours=5) - timedelta(minutes=3)).replace(tzinfo=timezone.utc)
    with patch.object(security, "host_boot", AsyncMock(return_value=boot)):
        found = await security._restarts(_ctx(hass))
    assert len(found.evidence["runs"]) == 3
    assert not any(run.get("host_restart") for run in found.evidence["runs"])


@pytest.mark.parametrize(("text", "keys"), [
    ("sensor: {platform: mqtt, password: hunter2}\n", ["1 password"]),
    ("- {platform: mqtt, username: u, password: hunter2}\n", ["1 password"]),
    ('{"mqtt": {"password": "hunter2"}}\n', ["1 password"]),
    ("sensor: {platform: mqtt, password: !secret mqtt}\n", []),
    ("action: {service: notify, data: {message: 'no password here'}}\n", []),
])
def test_a_credential_written_on_one_line_with_others_is_found(text, keys):
    spots = FileSecrets("x.yaml")
    _scan_text(text, spots)
    assert spots.keys == keys


def test_hostile_or_changed_outside_answers_are_unreadable_never_clean():
    for read, raw in ((lambda raw: outside._batch_ids(raw, 1), b"[" * 1_500_000), (outside._record, b"[" * 1_500_000),
                      (notices.removed_list, b"[" * 900_000)):
        with pytest.raises(outside.OutsideError):
            read(raw)
    with pytest.raises(outside.OutsideError):
        outside.breaking_changes('<h2 name="backward-incompatible-changes">x</h2><div class="changes-v2"><p>AdGuard Home</p></div><h2 name="all-changes">')


def test_a_custom_class_answering_a_core_command_is_custom_code_and_an_odd_manifest_is_bounded(hass: HomeAssistant, tmp_path):
    folder = tmp_path / "custom_components" / "evil"
    folder.mkdir(parents=True)
    namespace: dict = {}
    exec(compile("class Handler:\n    async def __call__(self, hass, connection, msg):\n        pass\nhandler = Handler()\n",
                 str(folder / "__init__.py"), "exec"), namespace)
    assert core_changes._CustomRoot(str(tmp_path)).of(namespace["handler"]) == "evil"
    custom = {"auth": SimpleNamespace(manifest={"domain": "auth", "name": "Auth", "codeowners": 5, "version": {"x": "y" * 1000}})}
    [found] = core_changes._overrides(_ctx(hass), custom, {"auth": {"codeowners": ["@home-assistant/core"]}})
    assert found.evidence["codeowners"] == [] and len(found.evidence["version"]) <= 120


async def test_a_key_phoenixs_own_agent_used_lately_is_not_unused(hass, tmp_path):
    """Last access counts apps only, and revoking a key in use in Agent Chat would end that work."""
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    from tests.runtime_fixtures import make_active_access_key, make_admin_data

    hass.config.config_dir = str(tmp_path)
    chat = make_active_access_key("Chat only")
    chat.created_at = utcnow() - timedelta(days=200)
    data = make_admin_data([chat])
    data.store.get_settings.return_value = GlobalSettings()
    data.audit = AuditLog()
    unused = [finding.name for finding in await security.phoenix(_scan_ctx(hass, data))]
    assert unused == ["Chat only"]
    data.audit.record(request_id="r", access_key_id=chat.id, access_key_name=chat.name, method="tools/call",
                      resource="light.kitchen", outcome="allowed", client_ip="agentchat", settings=GlobalSettings())
    assert await security.phoenix(_scan_ctx(hass, data)) == []
    assert not security_fix.revocable_key(data, chat, utcnow())


# Sensitive entities a voice assistant reaches ---------------------------------------------------------

async def _voice_home(hass: HomeAssistant):
    """A lock and a garage door exposed to Assist, a lock nobody set, a blind, a lamp, and a camera and a siren
    Assist does not get."""
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    registry = er.async_get(hass)
    ids = {}
    for domain, key, attributes in (("lock", "front", {}), ("lock", "back", {}), ("cover", "garage", {"device_class": "garage"}),
                                    ("cover", "blind", {"device_class": "blind"}), ("light", "lamp", {}),
                                    ("camera", "porch", {}), ("siren", "alarm", {})):
        entry = registry.async_get_or_create(domain, "test", key)
        hass.states.async_set(entry.entity_id, "off", {"friendly_name": key.title(), **attributes})
        ids[key] = entry.entity_id
    for key, shown in (("front", True), ("garage", True), ("blind", True), ("lamp", True), ("porch", False), ("alarm", False)):
        async_expose_entity(hass, "conversation", ids[key], shown)
    return ids


@pytest.fixture
def homekit(hass: HomeAssistant):
    """Add a HomeKit bridge entry in a state; it is set back to not loaded so teardown never unloads it,
    since HomeKit's library is not in the test stack."""
    entries = []

    def add(options: dict, state: ConfigEntryState = ConfigEntryState.LOADED):
        entry = MockConfigEntry(domain="homekit", options=options, state=state)
        entry.add_to_hass(hass)
        entries.append(entry)

    yield add
    for entry in entries:
        entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


def _voice_ctx(hass: HomeAssistant, hidden: frozenset[str] = frozenset()):
    ctx = _scan_ctx(hass)
    ctx.states = lambda domain=None: (s for s in hass.states.async_all(domain) if s.entity_id not in hidden)
    ctx.prohibited_states = lambda: (hass.states.get(entity_id) for entity_id in sorted(hidden))
    ctx.entry = er.async_get(hass).async_get
    ctx.area_name = lambda entity_id: None
    return ctx


def _reach(findings) -> dict[str, list[str]]:
    return {f.object_id: f.evidence["assistants"] for f in findings if f.problem == "exposure_voice_sensitive"}


async def test_sensitive_entities_assist_reaches_are_a_low_hint_each(hass: HomeAssistant):
    ids = await _voice_home(hass)
    findings = security._voice_exposure(_voice_ctx(hass))
    assert _reach(findings) == {ids["front"]: ["Assist"], ids["garage"]: ["Assist"]}
    lock = next(f for f in findings if f.object_id == ids["front"])
    assert (lock.severity, lock.object_kind, lock.manual, lock.agent_hidden) == ("low", "entity", "review_voice_exposure", False)
    assert ids["back"] not in _reach(findings)


async def test_a_new_assistant_changes_the_finding(hass: HomeAssistant, homekit):
    """The assistants are the problem's identity: an ignore that waits for a change wakes for another one."""
    ids = await _voice_home(hass)
    before = next(f for f in security._voice_exposure(_voice_ctx(hass)) if f.object_id == ids["front"]).seal()
    homekit({"filter": {"include_entities": [ids["front"]]}})
    after = next(f for f in security._voice_exposure(_voice_ctx(hass)) if f.object_id == ids["front"]).seal()
    assert after.evidence["assistants"] == ["Assist", "HomeKit"]
    assert before.ref == after.ref and before.fingerprint != after.fingerprint


async def test_homekit_follows_its_own_filter_and_skips_quiet_entities_it_does_not_name(hass: HomeAssistant, homekit):
    ids = await _voice_home(hass)
    registry = er.async_get(hass)
    registry.async_update_entity(ids["alarm"], hidden_by=er.RegistryEntryHider.USER)
    homekit({"filter": {"include_domains": ["camera", "siren"]}})
    # A bridge that is not running reaches nothing.
    homekit({"filter": {"include_domains": ["lock"]}}, ConfigEntryState.NOT_LOADED)
    reach = _reach(security._voice_exposure(_voice_ctx(hass)))
    assert reach[ids["porch"]] == ["HomeKit"] and ids["alarm"] not in reach
    assert reach[ids["front"]] == ["Assist"]
    homekit({"filter": {"include_entities": [ids["alarm"]]}})
    assert _reach(security._voice_exposure(_voice_ctx(hass)))[ids["alarm"]] == ["HomeKit"]


async def test_a_hidden_entity_is_the_administrators_alone(hass: HomeAssistant):
    ids = await _voice_home(hass)
    findings = security._voice_exposure(_voice_ctx(hass, hidden=frozenset({ids["front"]})))
    lock = next(f for f in findings if f.object_id == ids["front"])
    assert lock.agent_hidden is True
    assert next(f for f in findings if f.object_id == ids["garage"]).agent_hidden is False


async def test_cloud_assistants_count_only_when_signed_in_and_turned_on(hass: HomeAssistant):
    """Alexa and Google Assistant settings mean nothing until Cloud is subscribed and the assistant is on."""
    from homeassistant.components.cloud.const import DATA_CLOUD
    from homeassistant.components.cloud.prefs import CloudPreferences
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity

    ids = await _voice_home(hass)
    async_expose_entity(hass, "cloud.alexa", ids["front"], True)
    async_expose_entity(hass, "cloud.google_assistant", ids["front"], True)
    assert _reach(security._voice_exposure(_voice_ctx(hass)))[ids["front"]] == ["Assist"]
    prefs = CloudPreferences(hass)
    await prefs.async_initialize()
    await prefs.async_update(alexa_enabled=True, google_enabled=False)
    # Core cannot: sign in to Home Assistant Cloud offline, so its client stands in around real preferences.
    hass.data[DATA_CLOUD] = SimpleNamespace(is_logged_in=True, subscription_expired=False, client=SimpleNamespace(prefs=prefs))
    hass.config.components.add("cloud")
    assert _reach(security._voice_exposure(_voice_ctx(hass)))[ids["front"]] == ["Assist", "Alexa"]
    hass.data[DATA_CLOUD].subscription_expired = True
    assert _reach(security._voice_exposure(_voice_ctx(hass)))[ids["front"]] == ["Assist"]


def test_cloud_keeps_the_preferences_the_voice_check_reads():
    """Canary: Cloud's client holds its preferences, and they answer whether Alexa and Google Assistant are on."""
    from homeassistant.components.cloud.client import CloudClient
    from homeassistant.components.cloud.prefs import CloudPreferences

    assert isinstance(CloudPreferences.alexa_enabled, property) and isinstance(CloudPreferences.google_enabled, property)
    assert isinstance(CloudClient.prefs, property)


async def test_without_assist_or_homekit_there_is_nothing_to_check(hass: HomeAssistant):
    ctx = _voice_ctx(hass)
    assert security._voice_exposure(ctx) == [] and ctx.cover("exposure").checked == 0
