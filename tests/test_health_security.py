"""Security Checkup, Sign-in and Access: who can sign in, from where, and what changed.

Built on Home Assistant's real auth: users, groups, refresh tokens and their last use. The checks
report failed sign-ins and their addresses, bans switched off, administrators without a second
factor, many administrators, sessions used from a new public address (the first checkup only
learns), idle long-lived tokens and ones used from outside, users and administrators added since
the last checkup, and integrations added lately. Security findings are never judged by the
reviewing model and reach a cloud model only with people and addresses masked.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.health import security
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.store import SECURITY_SECTIONS, HealthSettings, HealthStore
from custom_components.phoenix_mcp.health.summary import summary_payload
from custom_components.phoenix_mcp.health.triage import _candidates
from custom_components.phoenix_mcp.request_authority import acting_model

OUTSIDE, HOME = "81.2.69.160", "192.168.1.20"


async def _user(hass: HomeAssistant, name: str, *, admin: bool = False):
    return await hass.auth.async_create_user(name, group_ids=[GROUP_ID_ADMIN if admin else GROUP_ID_USER])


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


def _ctx(hass: HomeAssistant, store: HealthStore | None = None):
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, now=utcnow(), data=SimpleNamespace(health_store=store or HealthStore()),
                           excluded_integration=lambda domain: False,
                           cover=lambda name: covers.setdefault(name, Coverage()), covers=covers)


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
    assert not [f for f in await security.signin(_ctx(hass)) if f.problem == "signin_bans_off"]
    monkeypatch.setattr(security, "async_ws_command", AsyncMock(side_effect=security.WsDispatchError("gone")))
    assert not [f for f in await security.signin(_ctx(hass)) if f.problem == "signin_bans_off"]


async def test_administrators_without_a_second_factor_and_many_administrators(hass: HomeAssistant, quiet):
    admins = [await _user(hass, f"Admin {n}", admin=True) for n in range(4)]
    await _user(hass, "Kid")
    with patch.object(hass.auth, "async_get_enabled_mfa",
                      AsyncMock(side_effect=lambda user: {"totp": "Authenticator"} if user is admins[0] else {})):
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
    first = await security.signin(_ctx(hass, store))
    assert not [f for f in first if f.problem == "signin_new_place"]
    assert set(store.signin_places[user.id]) == {OUTSIDE}
    await _session(hass, user, "81.2.69.192")
    second = [f for f in await security.signin(_ctx(hass, store)) if f.problem == "signin_new_place"]
    assert [(f.name, f.evidence["address"]) for f in second] == [("Ann", "81.2.69.192")]
    assert not [f for f in await security.signin(_ctx(hass, store)) if f.problem == "signin_new_place"]
    # Someone who only ever signed in at home is reported the first time they sign in from outside.
    homebody = await _user(hass, "Bob")
    await _session(hass, homebody, HOME)
    assert not [f for f in await security.signin(_ctx(hass, store)) if f.problem == "signin_new_place"]
    await _session(hass, homebody, OUTSIDE)
    away = [f for f in await security.signin(_ctx(hass, store)) if f.problem == "signin_new_place"]
    assert [(f.name, f.evidence["address"]) for f in away] == [("Bob", OUTSIDE)]


async def test_idle_long_lived_tokens_and_ones_used_from_outside(hass: HomeAssistant):
    user = await _user(hass, "Ann", admin=True)
    await _long_lived(hass, user, "Old script", idle_days=120)
    await _long_lived(hass, user, "Cloud bridge", address=OUTSIDE)
    await _long_lived(hass, user, "Wall tablet", address=HOME)
    found = {f.name: f for f in await security.access(_ctx(hass)) if f.problem.startswith("token_")}
    assert set(found) == {"Old script", "Cloud bridge"}
    assert found["Old script"].problem == "token_unused" and found["Old script"].params == {"days": 120}
    assert found["Cloud bridge"].problem == "token_used_outside" and found["Cloud bridge"].evidence["address"] == OUTSIDE


async def test_users_and_administrators_added_since_the_last_checkup(hass: HomeAssistant):
    store = HealthStore()
    await _user(hass, "Owner", admin=True)  # the first user Home Assistant makes is its owner
    ann = await _user(hass, "Ann")
    assert not [f for f in await security.access(_ctx(hass, store)) if f.problem.startswith("user_")]
    await _user(hass, "Guest", admin=True)
    admin_group = await hass.auth.async_get_group(GROUP_ID_ADMIN)
    await hass.auth.async_update_user(ann, group_ids=[admin_group.id])
    by = {(f.problem, f.name): f for f in await security.access(_ctx(hass, store)) if f.problem.startswith("user_")}
    assert set(by) == {("user_added", "Guest"), ("user_new_admin", "Ann")}
    assert by[("user_added", "Guest")].severity == "high" and by[("user_added", "Guest")].params == {"admin": True}


async def test_integrations_added_lately(hass: HomeAssistant):
    MockConfigEntry(domain="hue", title="Hue bridge").add_to_hass(hass)
    old = MockConfigEntry(domain="met", title="Weather")
    old.add_to_hass(hass)
    object.__setattr__(old, "created_at", utcnow() - timedelta(days=200))
    with patch("homeassistant.loader.async_get_custom_components", AsyncMock(return_value={"hue": object()})):
        found = next(f for f in await security.access(_ctx(hass)) if f.problem == "integrations_added")
    assert found.severity == "medium" and found.params == {"count": 1, "days": 30}
    assert found.evidence["integrations"][0].startswith("Hue bridge (hue, custom), ")


def test_people_and_addresses_are_masked_with_one_label_per_value():
    finding = {"section": "signin", "object_kind": "user", "object_id": "u1", "name": "Ann",
               "evidence": {"addresses": [OUTSIDE, HOME, OUTSIDE], "users": ["Ann", "Bob"], "client": "app"}}
    out = security.masked(finding)
    assert out["name"] == "user A" and out["object_id"] == "user"
    assert out["evidence"] == {"addresses": ["public address 1", "local address", "public address 1"],
                               "users": ["user A", "user B"], "client": "app"}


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
