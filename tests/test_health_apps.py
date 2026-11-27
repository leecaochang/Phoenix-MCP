"""Security Checkup, Apps: what each installed app may do, read from the Supervisor.

Built on the Supervisor client's own models, parsed from real Supervisor answers with every app's
options emptied. Protection mode off is High when the app asks for a power the Supervisor grants only
without it (full hardware access, the Docker API, the host's processes) and Low otherwise; both offer
the repair that turns protection back on. A non-core app with the Supervisor's admin role, a host port
with neither Ingress nor Home Assistant's sign-in, and AppArmor turned off are the other findings. An
installation without the Supervisor skips the section, and an unreadable app counts as not checked.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock

from aiohasupervisor.models import InstalledAddon, InstalledAddonComplete, Repository
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.health import apps
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import security_fix
from custom_components.phoenix_mcp.health.store import SECURITY_SECTIONS, HealthSettings

_FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "supervisor" / "apps.json").read_text())
MOSQUITTO, TOKENS, TUNNEL = "core_mosquitto", "d5369777_ytm_po_token_generator", "396f0234_cloudflared"


def _info(slug: str, **changes: Any) -> InstalledAddonComplete:
    return replace(InstalledAddonComplete.from_dict(_FIXTURE["info"][slug]), **changes)


def _client(infos: dict[str, InstalledAddonComplete], *, failing: frozenset[str] = frozenset()) -> SimpleNamespace:
    async def addon_info(slug: str) -> InstalledAddonComplete:
        if slug in failing:
            raise RuntimeError("unreadable")
        return infos[slug]

    listed = [InstalledAddon.from_dict(row) for row in _FIXTURE["addons"] if row["slug"] in infos]
    return SimpleNamespace(
        addons=SimpleNamespace(list=AsyncMock(return_value=listed), addon_info=AsyncMock(side_effect=addon_info)),
        store=SimpleNamespace(repositories_list=AsyncMock(
            return_value=[Repository.from_dict(row) for row in _FIXTURE["repositories"]])))


def _ctx(hass: HomeAssistant) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()), covers=covers)


async def _scan(hass: HomeAssistant, monkeypatch: pytest.MonkeyPatch, client: Any) -> tuple[list, Coverage]:
    monkeypatch.setattr(apps, "supervisor_client", lambda _hass: client)
    ctx = _ctx(hass)
    found = await apps.apps(ctx)
    return found, ctx.covers["apps"]


def _problems(found: list) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {}
    for finding in found:
        out.setdefault(finding.object_id, []).append(finding.problem)
    return out


def test_apps_is_a_security_section_switched_on_by_default():
    assert {"apps", "core_changes"} <= SECURITY_SECTIONS
    sections = HealthSettings().sections
    assert sections["apps"] is True and sections["core_changes"] is True


async def test_real_answers_report_only_an_open_port_without_sign_in(hass: HomeAssistant, monkeypatch):
    infos = {slug: _info(slug) for slug in (MOSQUITTO, TOKENS, TUNNEL)}
    found, cover = await _scan(hass, monkeypatch, _client(infos))
    # Mosquitto signs in through Home Assistant and the tunnel maps no port, so neither is reported.
    assert _problems(found) == {TOKENS: ["app_open_port"]}
    port = found[0]
    assert port.severity == "low" and port.evidence["ports"] == ["4416/tcp"] and port.manual == "app_port"
    assert port.evidence["rating"] == infos[TOKENS].rating and port.evidence["app_state"] == "started"
    assert cover.checked == 3 and cover.not_checked == 0


async def test_the_repository_is_named_when_the_supervisor_names_it(hass: HomeAssistant, monkeypatch):
    found, _ = await _scan(hass, monkeypatch, _client({TOKENS: _info(TOKENS)}))
    names = {row["slug"]: row["name"] for row in _FIXTURE["repositories"]}
    assert found[0].evidence["repository"] == names[_info(TOKENS).repository]


@pytest.mark.parametrize("power", ["full_access", "docker_api", "host_pid"])
async def test_protection_off_with_a_power_is_high_and_offers_the_repair(hass: HomeAssistant, monkeypatch, power):
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: _info(TUNNEL, protected=False, **{power: True})}))
    assert [(f.problem, f.severity) for f in found] == [("app_unprotected_powers", "high")]
    assert found[0].evidence["powers"] == [power]
    assert found[0].fix == security_fix("app_protect", TUNNEL)


async def test_protection_off_without_a_power_is_low_and_offers_the_repair(hass: HomeAssistant, monkeypatch):
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: _info(TUNNEL, protected=False)}))
    assert [(f.problem, f.severity) for f in found] == [("app_unprotected", "low")]
    assert found[0].fix == security_fix("app_protect", TUNNEL)


async def test_a_power_asked_for_under_protection_is_not_reported(hass: HomeAssistant, monkeypatch):
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: _info(TUNNEL, full_access=True, docker_api=True)}))
    assert found == []


@pytest.mark.parametrize(("repository", "reported"), [("core", False), ("local", True), ("5c53de3b", True)])
async def test_the_admin_role_is_reported_outside_home_assistant_s_own_repository(
        hass: HomeAssistant, monkeypatch, repository, reported):
    info = _info(TUNNEL, supervisor_role="admin", repository=repository)
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: info}))
    assert ([(f.problem, f.severity) for f in found] == [("app_supervisor_admin", "medium")]) is reported
    if not reported:
        assert found == []


async def test_the_manager_role_and_host_network_alone_are_not_findings(hass: HomeAssistant, monkeypatch):
    info = _info(TUNNEL, supervisor_role="manager", host_network=True, privileged=["SYS_ADMIN"])
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: info}))
    assert found == []


@pytest.mark.parametrize(("changes", "reported"), [
    ({}, True),
    ({"ingress": True}, False),
    ({"auth_api": True}, False),
    ({"network": {"4416/tcp": None}}, False),
])
async def test_an_open_port_needs_no_ingress_and_no_sign_in(hass: HomeAssistant, monkeypatch, changes, reported):
    found, _ = await _scan(hass, monkeypatch, _client({TOKENS: _info(TOKENS, **changes)}))
    assert bool(found) is reported


async def test_apparmor_off_is_low(hass: HomeAssistant, monkeypatch):
    found, _ = await _scan(hass, monkeypatch, _client({TUNNEL: _info(TUNNEL, apparmor="disable")}))
    assert [(f.problem, f.severity, f.manual) for f in found] == [("app_apparmor_off", "low", "review_app")]


async def test_the_app_page_comes_from_its_device(hass: HomeAssistant, monkeypatch):
    entry = MockConfigEntry(domain="hassio")
    entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("hassio", TOKENS)},
                                           name="Token app", configuration_url=f"homeassistant://config/app/{TOKENS}")
    found, _ = await _scan(hass, monkeypatch, _client({TOKENS: _info(TOKENS)}))
    assert found[0].evidence["page"] == f"/config/app/{TOKENS}"


async def test_no_device_gives_no_page(hass: HomeAssistant, monkeypatch):
    found, _ = await _scan(hass, monkeypatch, _client({TOKENS: _info(TOKENS)}))
    assert "page" not in found[0].evidence


async def test_without_the_supervisor_the_section_is_skipped(hass: HomeAssistant, monkeypatch):
    found, cover = await _scan(hass, monkeypatch, None)
    assert found == [] and (cover.status, cover.reason) == ("skipped", "no_apps")


async def test_an_unreachable_supervisor_skips_the_section(hass: HomeAssistant, monkeypatch):
    client = _client({})
    client.addons.list = AsyncMock(side_effect=RuntimeError("down"))
    found, cover = await _scan(hass, monkeypatch, client)
    assert found == [] and cover.status == "skipped"


async def test_an_unreadable_app_is_counted_not_checked(hass: HomeAssistant, monkeypatch):
    infos = {TOKENS: _info(TOKENS), TUNNEL: _info(TUNNEL, protected=False)}
    found, cover = await _scan(hass, monkeypatch, _client(infos, failing=frozenset({TUNNEL})))
    assert _problems(found) == {TOKENS: ["app_open_port"]}
    assert cover.checked == 1 and cover.not_checked == 1


async def test_missing_repository_names_fall_back_to_the_slug(hass: HomeAssistant, monkeypatch):
    client = _client({TOKENS: _info(TOKENS)})
    client.store.repositories_list = AsyncMock(side_effect=RuntimeError("down"))
    found, _ = await _scan(hass, monkeypatch, client)
    assert found[0].evidence["repository"] == _info(TOKENS).repository


async def test_no_client_without_the_supervisor_or_before_its_integration_loads(hass: HomeAssistant, monkeypatch):
    from custom_components.phoenix_mcp import component_guard

    monkeypatch.setattr(component_guard, "is_hassio", lambda _hass: False)
    assert apps.supervisor_client(hass) is None
    monkeypatch.setattr(component_guard, "is_hassio", lambda _hass: True)
    assert "hassio" not in hass.config.components
    assert apps.supervisor_client(hass) is None
