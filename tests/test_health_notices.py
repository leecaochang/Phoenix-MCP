"""Security Checkup, Integration notices: what the store removed and what Home Assistant has an alert about.

Built on Home Assistant's real issue and entity registries, with the repairs written as the
Marketplace (2026.11 onward), HACS (before it) and Home Assistant Alerts write them. A store removal is
Medium and names the integration its update entity installs, or the repository for a card; a critical
removal, which the store already uninstalled, is High; an alert is Medium and names its integration.
The Repairs section leaves these repairs to this one while it runs, and keeps them while it is off.

Custom integrations installed by hand are looked up in the HACS removed list, by the GitHub
repository their manifest links, only through the outside lookups: one a store installed is left to
the store, one with no GitHub link and a list that cannot be read count as not checked.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.loader import DATA_CUSTOM_COMPONENTS
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionTree
from custom_components.phoenix_mcp.health import notices, outside, sections
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.store import SECURITY_SECTIONS, HealthSettings, HealthStore


def _key() -> AccessKeyRecord:
    return AccessKeyRecord(id="k", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=PermissionTree(), cap_diagnostics="allow")


def _ctx(hass: HomeAssistant, settings: HealthSettings | None = None,
         excluded: frozenset[str] = frozenset()) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    skipped: list[str] = []
    return SimpleNamespace(hass=hass, now=utcnow(), key=_key(), data=SimpleNamespace(health_store=HealthStore()), shared={}, settings=settings or HealthSettings(), covers=covers,
                           cover=lambda name: covers.setdefault(name, Coverage()),
                           excluded_integration=lambda domain: domain in excluded, skip_excluded=skipped.append,
                           hidden_integration=lambda _domain: False, hidden_entry=lambda _entry: False,
                           skipped=skipped)


def _store_update(hass: HomeAssistant, store: str, repository_id: str, picture: str | None,
                  title: str, version: str = "1.0.0") -> str:
    """A store's update entity, registered as the store registers it: the repository id is its unique id, its
    title empty and its name its device's, the repository's own."""
    entry = er.async_get(hass).async_get_or_create("update", store, repository_id, suggested_object_id=title.lower())
    attributes: dict[str, Any] = {"title": None, "friendly_name": title, "installed_version": version,
                                  "latest_version": version}
    if picture:
        attributes["entity_picture"] = picture
    hass.states.async_set(entry.entity_id, "off", attributes)
    return entry.entity_id


def _removed_issue(hass: HomeAssistant, store: str, repository_id: str, name: str, reason: str | None) -> None:
    placeholders = {"name": name, "repository_id" if store == "marketplace" else "repositry_id": repository_id}
    if reason is not None:
        placeholders["reason"] = reason
    ir.async_create_issue(hass, store, f"removed_{repository_id}", is_fixable=False, issue_domain=store,
                          severity=ir.IssueSeverity.WARNING,
                          translation_key="removed" if reason or store == "hacs" else "removed_without_reason",
                          translation_placeholders=placeholders)


def _alert_issue(hass: HomeAssistant, integration: str) -> None:
    ir.async_create_issue(hass, "homeassistant_alerts", f"{integration}.markdown_{integration}", is_fixable=False,
                          issue_domain=integration, severity=ir.IssueSeverity.WARNING, translation_key="alert",
                          translation_placeholders={"title": "Cloud login is broken",
                                                    "description": "Sign in again after updating."})


def test_notices_are_a_security_checkup_section():
    assert "notices" in SECURITY_SECTIONS and HealthSettings().sections["notices"] is True


@pytest.mark.parametrize("store", ["marketplace", "hacs"])
async def test_a_store_removal_names_the_integration_its_update_entity_installs(hass: HomeAssistant, store, custom):
    picture = ("/api/brands/integration/solarman/icon.png" if store == "marketplace"
               else "https://brands.home-assistant.io/_/solarman/icon.png")
    custom["solarman"] = _manifest("solarman", name="Solarman Stick Logger")
    _store_update(hass, store, "123", picture, "ha-solarman", "25.08.16")
    _removed_issue(hass, store, "123", "someone/ha-solarman", "Repository is archived")
    ctx = _ctx(hass)
    [finding] = await notices.notices(ctx)
    assert (finding.section, finding.problem, finding.severity) == ("notices", "store_removed", "medium")
    assert (finding.object_kind, finding.object_id, finding.name) == ("integration", "solarman", "Solarman Stick Logger")
    assert finding.manual == f"uninstall_from_{store}"
    assert finding.evidence == {"version": "25.08.16", "repository": "someone/ha-solarman",
                                "reason": "Repository is archived", "page": f"/{store}/repository/123"}
    assert ctx.covers["notices"].checked == 1


async def test_a_removed_card_is_named_by_its_repository_and_a_missing_reason_is_left_out(hass: HomeAssistant):
    _store_update(hass, "marketplace", "77", None, "battery-card")
    _removed_issue(hass, "marketplace", "77", "someone/battery-card", None)
    [finding] = await notices.notices(_ctx(hass))
    assert (finding.object_kind, finding.object_id, finding.name) == ("repository", "someone/battery-card", "battery-card")
    assert "reason" not in finding.evidence


async def test_a_critical_removal_is_high_and_points_at_the_repair(hass: HomeAssistant):
    ir.async_create_issue(hass, "marketplace", "critical_repository_bad/thing", is_fixable=True, is_persistent=True,
                          severity=ir.IssueSeverity.CRITICAL, learn_more_url="https://github.com/hacs/default/pull/9",
                          translation_key="critical_repository",
                          translation_placeholders={"repository": "bad/thing", "reason": "Steals sign-ins"})
    [finding] = await notices.notices(_ctx(hass))
    assert (finding.problem, finding.severity, finding.object_kind, finding.name) == (
        "store_removed_critical", "high", "repository", "bad/thing")
    assert finding.evidence == {"repository": "bad/thing", "reason": "Steals sign-ins",
                                "removal_record": "https://github.com/hacs/default/pull/9"}
    assert finding.manual == "confirm_critical_removal"


async def test_an_alert_names_its_integration_and_says_what_home_assistant_says(hass: HomeAssistant):
    _alert_issue(hass, "hue")
    ctx = _ctx(hass)
    [finding] = await notices.notices(ctx)
    assert (finding.problem, finding.severity, finding.object_kind, finding.object_id) == (
        "integration_alert", "medium", "integration", "hue")
    assert finding.name == "Philips Hue"
    assert finding.evidence == {"alert": "Cloud login is broken", "description": "Sign in again after updating."}
    assert finding.manual == "read_alert" and ctx.covers["notices"].checked == 1


async def test_an_excluded_integration_and_a_dismissed_repair_give_nothing(hass: HomeAssistant):
    _store_update(hass, "marketplace", "123", "/api/brands/integration/solarman/icon.png", "Solarman")
    _removed_issue(hass, "marketplace", "123", "someone/ha-solarman", "Abandoned")
    _alert_issue(hass, "hue")
    ir.async_ignore_issue(hass, "homeassistant_alerts", "hue.markdown_hue", True)
    ctx = _ctx(hass, excluded=frozenset({"solarman"}))
    assert await notices.notices(ctx) == []
    assert ctx.skipped == ["integration:solarman"]


async def test_other_store_repairs_are_not_notices(hass: HomeAssistant):
    ir.async_create_issue(hass, "marketplace", "restart_required_5_x", is_fixable=True,
                          severity=ir.IssueSeverity.WARNING, translation_key="restart_required")
    assert await notices.notices(_ctx(hass)) == []


@pytest.mark.parametrize(("security", "section", "in_repairs"), [
    (True, True, False), (False, True, True), (True, False, True)])
async def test_repairs_leaves_notices_to_their_section_only_while_it_runs(hass: HomeAssistant, security, section,
                                                                         in_repairs):
    _removed_issue(hass, "marketplace", "123", "someone/ha-solarman", "Abandoned")
    _alert_issue(hass, "hue")
    settings = HealthSettings(security_enabled=security)
    settings.sections["notices"] = section
    found = await sections.repairs(_ctx(hass, settings))
    assert ({finding.object_id for finding in found} == {"marketplace.removed_123", "homeassistant_alerts.hue.markdown_hue"}
            ) is in_repairs
    assert in_repairs or found == []


# Custom integrations installed by hand --------------------------------------------------------------

REMOVED = [
    {"repository": "Someone/Old-Thing", "reason": "Abandoned", "removal_type": "remove",
     "link": "https://github.com/hacs/default/pull/1"},
    {"repository": "bad/stealer", "reason": "Security issues, known to steal auth tokens.", "removal_type": "critical",
     "link": "https://github.com/hacs/default/pull/2"},
    {"repository": "store/managed", "removal_type": "remove"},
    "not an entry",
]


def _manifest(domain: str, **links: str) -> dict[str, str]:
    return {"domain": domain, "name": domain.title(), "version": "1.2", **links}


class _CustomIntegrations:
    """Custom integrations laid out as manifests in the test's own custom_components folder."""

    def __init__(self, hass: HomeAssistant, root: Path) -> None:
        self._hass, self._root = hass, root

    def __setitem__(self, domain: str, manifest: dict[str, str]) -> None:
        """Write the integration's manifest and drop the loader's cached scan."""
        folder = self._root / domain
        folder.mkdir(parents=True)
        (folder / "__init__.py").write_text("")
        (folder / "manifest.json").write_text(json.dumps(manifest))
        self._hass.data.pop(DATA_CUSTOM_COMPONENTS, None)


@pytest.fixture
def custom(hass: HomeAssistant, enable_custom_integrations, isolated_config_dir, monkeypatch):
    """The custom integrations Home Assistant's loader finds, the only ones in this test's config folder."""
    import custom_components

    root = Path(isolated_config_dir) / "custom_components"
    root.mkdir()
    monkeypatch.setattr(custom_components, "__path__", [str(root)])
    return _CustomIntegrations(hass, root)


def _list(monkeypatch, answer: Any) -> list[str]:
    asked: list[str] = []

    async def fetch(_hass, url, *, max_bytes, body=None):
        asked.append(url)
        if isinstance(answer, Exception):
            raise answer
        return json.dumps(answer).encode()

    monkeypatch.setattr(notices, "fetch", fetch)
    return asked


def test_the_removed_list_is_an_allow_listed_outside_host():
    assert notices.REMOVED_LIST_URL.startswith(f"https://{outside.REMOVED_LIST_HOST}/")
    assert outside.REMOVED_LIST_HOST in outside.OUTSIDE_HOSTS


@pytest.mark.parametrize(("manifest", "found"), [
    ({"documentation": "https://github.com/Owner/Repo", "issue_tracker": "https://github.com/owner/repo/issues"},
     {"owner/repo"}),
    ({"documentation": "https://www.github.com/a/b.git"}, {"a/b"}),
    ({"documentation": "https://example.com/docs", "issue_tracker": "http://github.com/a/b"}, set()),
    ({}, set()),
])
def test_a_manifest_names_its_github_repository(manifest, found):
    assert notices.github_repositories(manifest) == found


async def test_a_hand_installed_integration_on_the_list_is_found_and_a_critical_one_is_high(
        hass: HomeAssistant, custom, monkeypatch):
    custom["old_thing"] = _manifest("old_thing", documentation="https://github.com/someone/old-thing")
    custom["stealer"] = _manifest("stealer", issue_tracker="https://github.com/bad/stealer/issues")
    custom["fine"] = _manifest("fine", documentation="https://github.com/good/fine")
    custom["no_link"] = _manifest("no_link", documentation="https://example.com")
    custom["excluded"] = _manifest("excluded", documentation="https://github.com/someone/old-thing")
    asked = _list(monkeypatch, REMOVED)
    ctx = _ctx(hass, excluded=frozenset({"excluded"}))
    found = await notices.removed_integrations(ctx)
    assert asked == [notices.REMOVED_LIST_URL]
    assert [(f.section, f.problem, f.object_id, f.severity, f.manual) for f in found] == [
        ("outside", "integration_on_removed_list", "old_thing", "medium", "remove_custom_integration"),
        ("outside", "integration_on_removed_list", "stealer", "high", "remove_custom_integration")]
    assert found[0].evidence == {"version": "1.2", "repository": "Someone/Old-Thing", "reason": "Abandoned",
                                 "removal_record": "https://github.com/hacs/default/pull/1"}
    assert (ctx.covers["outside"].checked, ctx.covers["outside"].not_checked) == (3, 1)


@pytest.mark.parametrize(("link", "shown"), [
    ("https://github.com/hacs/default/pull/1", True), ("https://github.com@evil.example/pull/1", False),
    ("https://evil.example\\@github.com/", False), ("https://github.com/\n", False), ("http://github.com/", False),
])
async def test_a_removal_record_is_offered_only_as_a_plain_link(hass: HomeAssistant, custom, monkeypatch, link, shown):
    """The removed list's link passes the same check as every other outside link, and its
    repository name is bounded like its reason."""
    repository = "someone/" + "r" * 400
    custom["old_thing"] = _manifest("old_thing", documentation=f"https://github.com/{repository}")
    _list(monkeypatch, [{"repository": repository, "reason": "x" * 400, "link": link}])
    [found] = await notices.removed_integrations(_ctx(hass))
    assert found.evidence.get("removal_record") == (link if shown else None)
    assert len(found.evidence["reason"]) == len(found.evidence["repository"]) == 300


async def test_an_integration_a_store_installed_is_left_to_the_store(hass: HomeAssistant, custom, monkeypatch):
    custom["managed"] = _manifest("managed", documentation="https://github.com/store/managed")
    _store_update(hass, "marketplace", "5", "/api/brands/integration/managed/icon.png", "Managed")
    asked = _list(monkeypatch, REMOVED)
    assert await notices.removed_integrations(_ctx(hass)) == [] and asked == []


@pytest.mark.parametrize("answer", [outside.OutsideError("down"), {"not": "a list"}])
async def test_an_unreadable_list_leaves_every_candidate_not_checked(hass: HomeAssistant, custom, monkeypatch, answer):
    custom["old_thing"] = _manifest("old_thing", documentation="https://github.com/someone/old-thing")
    if isinstance(answer, dict):
        async def fetch(_hass, url, *, max_bytes, body=None):
            return json.dumps(answer).encode()
        monkeypatch.setattr(notices, "fetch", fetch)
    else:
        _list(monkeypatch, answer)
    ctx = _ctx(hass)
    assert await notices.removed_integrations(ctx) == []
    assert (ctx.covers["outside"].checked, ctx.covers["outside"].not_checked) == (0, 1)


async def test_the_outside_section_asks_both_osv_and_the_removed_list(hass: HomeAssistant, monkeypatch):
    monkeypatch.setattr(outside, "vulnerable_packages", AsyncMock(return_value=["osv"]))
    monkeypatch.setattr(notices, "removed_integrations", AsyncMock(return_value=["removed"]))
    assert await sections.outside(MagicMock()) == ["osv", "removed"]


async def test_the_panel_reads_an_alert_whole_while_agents_read_it_scrubbed(hass: HomeAssistant):
    """The stored evidence, which agents and the review model read, has its path scrubbed; the panel's copy keeps it."""
    from custom_components.phoenix_mcp.health.report import build_report
    from custom_components.phoenix_mcp.repair_text import async_panel_repair_text

    ir.async_create_issue(hass, "homeassistant_alerts", "hue.markdown_hue", is_fixable=False, issue_domain="hue",
                          severity=ir.IssueSeverity.WARNING, translation_key="alert",
                          translation_placeholders={"title": "Cloud login is broken",
                                                    "description": "Delete /config/.storage/hue_tokens and sign in again."})
    [finding] = await notices.notices(_ctx(hass))
    stored = finding.seal().to_dict()
    assert "/config/.storage" not in stored["evidence"]["description"]
    assert stored["panel"] == {"evidence": {"description": "Delete /config/.storage/hue_tokens and sign in again."}}
    [shown] = await async_panel_repair_text(hass, [stored], "en")
    assert shown["evidence"]["description"] == "Delete /config/.storage/hue_tokens and sign in again."
    assert shown["evidence"]["alert"] == "Cloud login is broken" and "panel" not in shown

    # Once gone, the resolved list names it as the panel did.
    store = SimpleNamespace(last_scan={"findings": [], "coverage": {"notices": {"status": "scanned"}}}, ignores={}, verdicts={},
                            failure=None, settings=HealthSettings())
    store.scans = [{"findings": [{**stored, "name": "a <redacted-path>", "panel": {"name": "a /config/x"}}],
                    "coverage": {"notices": {"status": "scanned"}}}, store.last_scan]
    assert build_report(store, utcnow())["resolved"][0]["name"] == "a /config/x"
