"""Outside lookups: the only requests the Health Checkup sends out, and what it makes of the answers.

Requests go only to allow-listed hosts over HTTPS. A Core update is judged from Home Assistant's own
release posts: a backward-incompatible change naming an installed integration makes it High, none
leaves it checked, a release that could not be read leaves it unverified (never clean), and a patch
within the installed month is bug fixes. Older months are found through their changelog page. OSV
advisories for custom integrations' packages are merged with their aliases and ranked, and Home
Assistant's own requirements are left out. The section is off until an administrator turns it on.
A hostile or broken answer is read in bounded time and kept in bounded size, a version that does
not compare with another ends nothing, and packages past the cap count as not checked.
"""

from __future__ import annotations

import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.health import outside, update_review
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore


def _block(title: str, *domains: str) -> str:
    links = "".join(f'<a href="/integrations/{domain}/">{title} documentation</a>' for domain in domains)
    return (f'<div class="details-block"><details class="details-block-item"><summary class="details-block-title">'
            f'<span>{title}</span><div class="details-block-arrow"></div></summary>'
            f'<div class="details-block-content"><p>Something changed.</p><p>{links}</p></div></details></div>')


def _post(*blocks: str) -> str:
    return (f'<h2>New things</h2><h2>Backward-incompatible changes <a name="backward-incompatible-changes"></a></h2>'
            f'{"".join(blocks)}<h2>All changes <a name="all-changes"></a></h2><ul><li>Fix x</li></ul>')


FEED = ('<feed><entry><link href="https://www.home-assistant.io/blog/2026/11/04/release-202611/"/></entry>'
        '<entry><link href="/blog/2026/10/07/release-202610/"/></entry></feed>')
CHANGELOG = '<a href="/blog/2026/06/03/release-20266/">2026.6</a><a href="/blog/2026/11/04/release-202611/">latest</a>'


@pytest.mark.parametrize("url", ["http://www.home-assistant.io/atom.xml", "https://example.com/x",
                                 "https://api.osv.dev.evil.example/v1/query"])
async def test_only_allow_listed_hosts_over_https_are_asked(hass: HomeAssistant, url):
    with pytest.raises(outside.OutsideError):
        await outside.fetch(hass, url, max_bytes=10)


def test_a_release_post_s_backward_incompatible_changes_and_their_integrations():
    changes = outside.breaking_changes(_post(_block("AdGuard Home", "adguard"), _block("Alert card"),
                                             _block("Z-Wave &amp; more", "zwave_js", "zwave_me")))
    assert changes == [{"title": "AdGuard Home", "domains": ["adguard"]}, {"title": "Alert card", "domains": []},
                       {"title": "Z-Wave & more", "domains": ["zwave_js", "zwave_me"]}]
    with pytest.raises(outside.OutsideError):
        outside.breaking_changes("<h2>Something else</h2>")


def test_release_posts_are_found_by_absolute_or_relative_link():
    assert outside.release_posts(FEED) == {
        (2026, 11): "https://www.home-assistant.io/blog/2026/11/04/release-202611/",
        (2026, 10): "https://www.home-assistant.io/blog/2026/10/07/release-202610/"}


@pytest.mark.parametrize(("installed", "latest", "between"), [
    ("2026.9.3", "2026.11.2", [(2026, 10), (2026, 11)]), ("2026.11.1", "2026.11.2", []),
    ("2026.11.2", "2027.1.0", [(2026, 12), (2027, 1)]), ("2026.12.0b1", "2026.12.0", None), ("x", "2026.1", None),
    ("2026.11.0", "2026.10.0", None),
])
def test_the_monthly_releases_between_two_versions(installed, latest, between):
    assert outside.series_between(installed, latest) == between


def _core(installed: str, latest: str) -> Finding:
    return Finding("updates", "update_pending", "low", "entity", "update.home_assistant_core_update", "Core",
                   params={"installed": installed, "latest": latest, "days": 1})


def _site(pages: dict[str, str]):
    """A stand-in for the site: the pages it serves, and every address asked."""
    asked: list[str] = []

    async def fetch(_hass, url, *, max_bytes, body=None):
        asked.append(url)
        if url not in pages:
            raise outside.OutsideError("missing")
        return pages[url].encode()

    return fetch, asked


async def test_a_core_update_breaking_an_installed_integration_is_high_and_kept(hass: HomeAssistant, monkeypatch):
    MockConfigEntry(domain="adguard").add_to_hass(hass)
    fetch, asked = _site({
        "https://www.home-assistant.io/atom.xml": FEED,
        "https://www.home-assistant.io/blog/2026/10/07/release-202610/": _post(_block("Hue", "hue")),
        "https://www.home-assistant.io/blog/2026/11/04/release-202611/": _post(_block("AdGuard Home", "adguard"), _block("Alert card")),
    })
    monkeypatch.setattr(outside, "fetch", fetch)
    store = HealthStore()
    finding = _core("2026.9.3", "2026.11.2")
    await outside.review_core(hass, store, finding)
    assert finding.params["review"] == "breaking" and finding.severity == "high"
    assert finding.evidence == {"breaking_changes": ["2026.11: AdGuard Home"], "general_changes": ["2026.11: Alert card"]}
    assert set(store.release_changes) == {"2026.10", "2026.11"}
    # Read posts are kept: the next scan asks the site nothing.
    asked.clear()
    await outside.review_core(hass, store, _core("2026.9.3", "2026.11.2"))
    assert asked == []


async def test_a_core_update_with_no_change_for_installed_integrations_is_checked(hass: HomeAssistant, monkeypatch):
    fetch, _asked = _site({"https://www.home-assistant.io/atom.xml": FEED,
                           "https://www.home-assistant.io/blog/2026/11/04/release-202611/": _post(_block("Hue", "hue"))})
    monkeypatch.setattr(outside, "fetch", fetch)
    finding = _core("2026.10.4", "2026.11.0")
    await outside.review_core(hass, HealthStore(), finding)
    assert finding.params["review"] == "checked" and finding.severity == "low"


async def test_an_unread_release_is_unverified_never_clean(hass: HomeAssistant, monkeypatch):
    fetch, _asked = _site({"https://www.home-assistant.io/atom.xml": FEED,
                           "https://www.home-assistant.io/blog/2026/10/07/release-202610/": "<h2>no section</h2>",
                           "https://www.home-assistant.io/blog/2026/11/04/release-202611/": _post(_block("Hue", "hue"))})
    monkeypatch.setattr(outside, "fetch", fetch)
    finding = _core("2026.9.3", "2026.11.2")
    await outside.review_core(hass, HealthStore(), finding)
    assert finding.params["review"] == "unverified" and finding.evidence["unverified_releases"] == ["2026.10"]


async def test_older_months_are_found_through_their_changelog_page(hass: HomeAssistant, monkeypatch):
    MockConfigEntry(domain="hue").add_to_hass(hass)
    fetch, asked = _site({
        "https://www.home-assistant.io/atom.xml": FEED,
        "https://www.home-assistant.io/changelogs/core-2026.6/": CHANGELOG,
        "https://www.home-assistant.io/blog/2026/06/03/release-20266/": _post(_block("Hue", "hue")),
    })
    monkeypatch.setattr(outside, "fetch", fetch)
    finding = _core("2026.5.2", "2026.6.1")
    await outside.review_core(hass, HealthStore(), finding)
    assert finding.params["review"] == "breaking"
    assert "https://www.home-assistant.io/changelogs/core-2026.6/" in asked


async def test_only_a_few_changelog_pages_are_read_per_scan(hass: HomeAssistant, monkeypatch):
    fetch, asked = _site({"https://www.home-assistant.io/atom.xml": FEED})
    monkeypatch.setattr(outside, "fetch", fetch)
    finding = _core("2025.1.0", "2025.12.0")
    await outside.review_core(hass, HealthStore(), finding)
    assert sum("/changelogs/" in url for url in asked) == outside.CHANGELOG_PAGES_PER_SCAN
    assert finding.params["review"] == "unverified" and len(finding.evidence["unverified_releases"]) == 11


@pytest.mark.parametrize(("installed", "latest", "review"), [("2026.11.1", "2026.11.2", "bug_fixes"),
                                                            ("2026.11.2", "2026.12.0b1", "unverified")])
async def test_a_patch_is_bug_fixes_and_a_beta_is_unverified_without_asking(hass: HomeAssistant, monkeypatch,
                                                                         installed, latest, review):
    fetch, asked = _site({})
    monkeypatch.setattr(outside, "fetch", fetch)
    finding = _core(installed, latest)
    await outside.review_core(hass, HealthStore(), finding)
    assert finding.params["review"] == review and asked == []


async def test_the_update_review_reads_core_s_posts_only_while_outside_lookups_are_on(hass: HomeAssistant, monkeypatch):
    entry = er.async_get(hass).async_get_or_create("update", "hassio", "home_assistant_core_version_latest",
                                                   suggested_object_id="home_assistant_core_update")
    hass.states.async_set(entry.entity_id, "on", {})
    hass.data.setdefault("entity_components", {})["update"] = SimpleNamespace(get_entity=lambda _eid: None)
    review = AsyncMock()
    monkeypatch.setattr(update_review, "review_core", review)
    store = HealthStore()
    data = SimpleNamespace(health_store=store, store=SimpleNamespace(get_settings=lambda: SimpleNamespace(
        decision_provider_id=None, kill_switch=False)))
    finding = Finding("updates", "update_pending", "low", "entity", entry.entity_id, "Core",
                      params={"installed": "2026.10.0", "latest": "2026.11.0"})
    await update_review.review_updates(hass, data, [finding])
    assert finding.params["review"] == "not_read" and review.await_count == 0
    store.settings.sections["outside"] = True
    finding.params.pop("review")
    await update_review.review_updates(hass, data, [finding])
    review.assert_awaited_once()


def test_outside_lookups_are_off_until_turned_on():
    assert HealthSettings.from_dict({}).sections["outside"] is False
    assert HealthSettings.from_dict({"sections": {"outside": True}}).sections["outside"] is True


def test_advisories_are_merged_with_their_aliases_ranked_and_withdrawn_ones_dropped():
    vulns = [
        {"id": "PYSEC-1", "aliases": ["GHSA-a"], "summary": "copy", "affected": []},
        {"id": "GHSA-a", "aliases": ["PYSEC-1"], "summary": "Header leak", "database_specific": {"severity": "MODERATE"},
         "affected": [{"ranges": [{"events": [{"introduced": "0"}, {"fixed": "2.31.0"}]}]}]},
        {"id": "GHSA-b", "summary": "Remote code", "database_specific": {"severity": "CRITICAL"},
         "affected": [{"ranges": [{"events": [{"introduced": "0"}, {"fixed": "2.32.1"}]}]}]},
        {"id": "GHSA-c", "summary": "gone", "withdrawn": "2026-01-01"},
    ]
    found = outside.advisories(vulns)
    assert [item["id"] for item in found] == ["GHSA-b", "PYSEC-1"]
    assert found[0]["severity"] == "high" and found[0]["fixed"] == ["2.32.1"]


def _per_package(osv):
    """A batch lookup built from a per-package one; a package it raises for is unanswered."""
    async def many(hass, packages):
        out = {}
        for package in packages:
            try:
                out[package.name] = await osv(hass, package)
            except outside.OutsideError:
                out[package.name] = None
        return out
    return many


def test_home_assistant_s_own_requirements_and_missing_packages_are_left_out():
    packages = outside._installed_packages({"My Cloud": ["aiohttp>=3", "pytest==99.0", "no-such-package-x==1"],
                                            "Other": ["PyTest"]})
    assert (packages[0].name, packages[0].integrations, packages[0].via) == ("pytest", ["My Cloud", "Other"], [])
    # What pytest pulls in, less what Home Assistant itself needs at any depth, follows with who pulled it in.
    pulled = packages[1:]
    core = outside._closure(["homeassistant"])
    assert pulled and all(package.via == ["pytest"] and package.name not in core for package in pulled)
    assert "pluggy" in {package.name for package in pulled}


def test_a_requirement_only_an_extra_installs_is_not_followed():
    assert outside._requirement_names(["anyio>=4", "trio; extra == 'trio'", "uvloop ; sys_platform != 'win32'"]) == [
        "anyio", "uvloop"]


def test_cwe_506_is_malware_whatever_the_id():
    found = outside.advisories([{"id": "GHSA-q", "summary": "Backdoor", "database_specific": {"cwe_ids": ["CWE-506"]}}])
    assert (found[0]["malicious"], found[0]["severity"]) == (True, "high")


async def test_one_batch_query_then_each_record_once(hass: HomeAssistant, monkeypatch):
    asked: list[str] = []
    record = {"id": "GHSA-b", "summary": "Remote code", "database_specific": {"severity": "HIGH"}}

    async def fetch(_hass, url, *, max_bytes, body=None, seconds=None):
        asked.append(url)
        if url.endswith("/v1/querybatch"):
            assert [query["package"]["name"] for query in body["queries"]] == ["requests", "urllib3", "clean"]
            return json.dumps({"results": [{"vulns": [{"id": "GHSA-b"}]}, {"vulns": [{"id": "GHSA-b"}, {"id": "PYSEC-9"}]},
                                           {}]}).encode()
        if url.endswith("/GHSA-b"):
            return json.dumps(record).encode()
        raise outside.OutsideError("down")

    monkeypatch.setattr(outside, "fetch", fetch)
    packages = [outside.Package("requests", "2.0"), outside.Package("urllib3", "1.0"), outside.Package("clean", "1.0")]
    found = await outside._osv_many(hass, packages)
    assert [item["id"] for item in found["requests"]] == ["GHSA-b"]
    assert found["urllib3"] is None and found["clean"] == []
    assert asked == ["https://api.osv.dev/v1/querybatch", "https://api.osv.dev/v1/vulns/GHSA-b",
                     "https://api.osv.dev/v1/vulns/PYSEC-9"]


async def test_a_record_id_of_an_odd_shape_fails_the_batch(hass: HomeAssistant, monkeypatch):
    async def fetch(_hass, url, *, max_bytes, body=None, seconds=None):
        return json.dumps({"results": [{"vulns": [{"id": "../../admin"}]}]}).encode()

    monkeypatch.setattr(outside, "fetch", fetch)
    assert await outside._osv_many(hass, [outside.Package("requests", "2.0")]) == {"requests": None}


@pytest.mark.parametrize(("reachable", "vector", "severity", "exposure"), [
    (True, "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "high", None),
    (False, "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "medium", "home_only"),
    (True, "CVSS:3.1/AV:L/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", "medium", "local_attack"),
])
async def test_high_needs_a_home_reachable_from_outside_and_a_network_attack(hass: HomeAssistant, monkeypatch, reachable,
                                                                                vector, severity, exposure):
    monkeypatch.setattr(outside, "async_get_custom_components", AsyncMock(return_value={
        "mycloud": SimpleNamespace(name="My Cloud", requirements=["requests==1"])}))
    monkeypatch.setattr(outside, "_installed_packages", lambda requirements: [outside.Package("requests", "2.0", ["My Cloud"])])

    async def osv(_hass, package):
        return outside.advisories([{"id": "PYSEC-1", "summary": "Bad", "severity": [{"type": "CVSS_V3", "score": vector}]}])

    monkeypatch.setattr(outside, "_osv_many", _per_package(osv))
    ctx = SimpleNamespace(hass=hass, cover=lambda name: Coverage(), excluded_integration=lambda domain: False)
    [finding] = await outside.vulnerable_packages(ctx, reachable)
    assert finding.severity == severity and finding.evidence.get("exposure") == exposure


async def test_a_vulnerable_package_is_one_finding_and_an_unanswered_one_not_checked(hass: HomeAssistant, monkeypatch):
    monkeypatch.setattr(outside, "async_get_custom_components", AsyncMock(return_value={
        "mycloud": SimpleNamespace(name="My Cloud", requirements=["pytest==1"]),
        "skipped": SimpleNamespace(name="Skipped", requirements=["pytest==1"])}))
    monkeypatch.setattr(outside, "_installed_packages", lambda requirements: [
        outside.Package("requests", "2.25.0", list(requirements)), outside.Package("flaky", "1.0", ["My Cloud"])])

    async def osv(_hass, package):
        if package.name == "flaky":
            raise outside.OutsideError("down")
        return outside.advisories([{"id": "GHSA-b", "summary": "Remote code", "database_specific": {"severity": "HIGH"},
                                    "affected": [{"ranges": [{"events": [{"fixed": "2.31.0"}]}]}]}])

    monkeypatch.setattr(outside, "_osv_many", _per_package(osv))
    covers: dict[str, Coverage] = {}
    ctx = SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()),
                          excluded_integration=lambda domain: domain == "skipped")
    found = await outside.vulnerable_packages(ctx)
    assert [(f.problem, f.name, f.severity, f.params) for f in found] == [
        ("package_vulnerable", "requests 2.25.0", "high", {"count": 1})]
    assert found[0].evidence == {"integrations": ["My Cloud"], "advisories": ["GHSA-b: Remote code"], "fixed_in": "2.31.0"}
    assert (covers["outside"].checked, covers["outside"].not_checked) == (1, 1)


@pytest.mark.parametrize(("vector", "score"), [
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:N/I:H/A:N", 8.6),
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", 9.8),
    ("CVSS:3.1/AV:N/AC:L/PR:L/UI:N/S:C/C:L/I:L/A:N", 6.4),
    ("CVSS:3.0/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N", 5.5),
    ("CVSS:3.1/AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:N/A:N", 3.1),
    ("CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:N/I:N/A:N", 0.0),
    ("CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:H/VA:N/SC:N/SI:N/SA:N", None),
    ("CVSS:3.1/AV:N/AC:L", None),
    ("CVSS:3.1/AV:X/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H", None),
])
def test_cvss_3_vectors_score_as_first_s_calculator(vector, score):
    assert outside.cvss3_score(vector) == score


@pytest.mark.parametrize(("severity", "expected"), [
    ([{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:C/C:N/I:H/A:N"},
      {"type": "CVSS_V4", "score": "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:N/VI:H/VA:N/SC:N/SI:N/SA:N"}], "high"),
    ([{"type": "CVSS_V3", "score": "CVSS:3.1/AV:L/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N"}], "medium"),
    ([{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:H/PR:N/UI:R/S:U/C:L/I:N/A:N"}], "low"),
    ([{"type": "CVSS_V4", "score": "CVSS:4.0/AV:N/AC:L/AT:N/PR:N/UI:N/VC:H/VI:H/VA:H/SC:N/SI:N/SA:N"}], "medium"),
    ([], "medium"),
])
def test_a_record_without_a_label_ranks_by_its_cvss_3_score(severity, expected):
    found = outside.advisories([{"id": "PYSEC-2024-154", "summary": "Crypto miner", "severity": severity}])
    assert found[0]["severity"] == expected and found[0]["malicious"] is False


def test_github_s_label_wins_over_the_score():
    found = outside.advisories([{"id": "GHSA-x", "database_specific": {"severity": "LOW"},
                                 "severity": [{"type": "CVSS_V3", "score": "CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:H"}]}])
    assert found[0]["severity"] == "low"


def test_malware_is_high_first_and_keeps_its_mark_through_a_merge():
    vulns = [
        {"id": "GHSA-crit", "summary": "Remote code", "database_specific": {"severity": "CRITICAL"}},
        # The GitHub copy comes first and keeps the id, but the malware record it aliases marks it.
        {"id": "GHSA-jxr6", "aliases": ["MAL-2025-6794"], "summary": "Malicious code in ultralytics",
         "database_specific": {"severity": "LOW"},
         "affected": [{"ranges": [{"events": [{"introduced": "8.3.41"}, {"fixed": "8.3.42"}]}]}]},
        {"id": "MAL-2025-6794", "aliases": ["GHSA-jxr6", "PYSEC-2025-72"], "summary": "malware copy"},
        {"id": "PYSEC-2025-72", "aliases": ["MAL-2025-6794"], "summary": "pypi copy",
         "affected": [{"ranges": [{"events": [{"fixed": "8.3.43"}]}]}]},
    ]
    found = outside.advisories(vulns)
    assert [(item["id"], item["severity"], item["malicious"]) for item in found] == [
        ("GHSA-jxr6", "high", True), ("GHSA-crit", "high", False)]
    assert found[0]["summary"] == "Malicious code in ultralytics" and found[0]["fixed"] == ["8.3.42", "8.3.43"]


def test_a_malware_record_alone_is_high():
    found = outside.advisories([{"id": "MAL-2025-6794", "summary": "Malicious code"}])
    assert (found[0]["severity"], found[0]["malicious"]) == ("high", True)


def test_a_record_naming_two_groups_joins_them():
    found = outside.advisories([
        {"id": "A", "summary": "first", "database_specific": {"severity": "LOW"}},
        {"id": "B", "summary": "second", "database_specific": {"severity": "HIGH"}},
        {"id": "C", "aliases": ["A", "B"], "summary": "both"},
    ])
    assert [(item["id"], item["severity"]) for item in found] == [("A", "high")]


async def test_a_malicious_package_is_its_own_finding_with_removal_advice(hass: HomeAssistant, monkeypatch):
    monkeypatch.setattr(outside, "async_get_custom_components", AsyncMock(return_value={
        "vision": SimpleNamespace(name="Vision", requirements=["ultralytics==8.3.41"])}))
    monkeypatch.setattr(outside, "_installed_packages", lambda requirements: [
        outside.Package("ultralytics", "8.3.41", ["Vision"]), outside.Package("requests", "2.25.0", ["Vision"])])

    async def osv(_hass, package):
        if package.name == "requests":
            return outside.advisories([{"id": "GHSA-b", "summary": "Leak", "database_specific": {"severity": "MODERATE"},
                                        "affected": [{"ranges": [{"events": [{"fixed": "2.31.0"}]}]}]}])
        return outside.advisories([
            *[{"id": f"GHSA-{n}", "summary": f"Bug {n}", "database_specific": {"severity": "CRITICAL"}} for n in range(6)],
            {"id": "MAL-2025-6794", "summary": "Malicious code", "affected": [{"ranges": [{"events": [{"fixed": "8.3.42"}]}]}]},
        ])

    monkeypatch.setattr(outside, "_osv_many", _per_package(osv))
    ctx = SimpleNamespace(hass=hass, cover=lambda name: Coverage(), excluded_integration=lambda domain: False)
    found = {f.object_id: f for f in await outside.vulnerable_packages(ctx)}
    bad = found["ultralytics"]
    assert (bad.problem, bad.severity, bad.manual, bad.params) == ("package_malicious", "high", "remove_malicious_package",
                                                                   {"count": 7})
    # Shown first though six critical advisories would fill the list; no version fixes malware that ran.
    assert bad.evidence["advisories"][0] == "MAL-2025-6794: Malicious code" and "fixed_in" not in bad.evidence
    assert (found["requests"].problem, found["requests"].manual) == ("package_vulnerable", "update_custom_integration")


def test_a_release_post_of_unclosed_blocks_is_read_quickly():
    post = '<a name="backward-incompatible-changes"></a>' + '<details class="details-block-item">' * 6_000 + '<a name="all-changes"></a>'
    started = time.perf_counter()
    with pytest.raises(outside.OutsideError):  # no change could be read, so the release is unverified
        outside.breaking_changes(post)
    assert time.perf_counter() - started < 1.0


def test_what_is_kept_of_a_release_post_is_bounded():
    long_title = "<b>" + "x" * 5_000 + "</b>"
    changes = outside.breaking_changes(_post(*[_block(long_title, "hue")] * (outside.MAX_CHANGES + 5)))
    assert len(changes) == outside.MAX_CHANGES
    assert len(changes[0]["title"]) <= 160 and changes[0]["domains"] == ["hue"]


def test_many_advisories_merge_quickly_and_are_bounded():
    started = time.perf_counter()
    found = outside.advisories([{"id": f"X-{index}" + "y" * 500} for index in range(12_000)])
    assert time.perf_counter() - started < 1.0
    assert len(found) == outside.MAX_ADVISORY_RECORDS and max(len(item["id"]) for item in found) <= 64


async def test_an_osv_record_of_an_unknown_shape_is_unanswered(hass: HomeAssistant, monkeypatch):
    async def fetch(_hass, url, *, max_bytes, body=None, seconds=None):
        if url.endswith("/v1/querybatch"):
            return json.dumps({"results": [{"vulns": [{"id": "X"}]}]}).encode()
        return json.dumps({"id": "X", "aliases": 5}).encode()

    monkeypatch.setattr(outside, "fetch", fetch)
    assert await outside._osv_many(hass, [outside.Package("requests", "2.0")]) == {"requests": None}
    with pytest.raises(outside.OutsideError):
        outside._batch_ids(json.dumps({"results": []}).encode(), 1)


async def test_a_prerelease_fixed_version_does_not_hide_a_malicious_package(hass: HomeAssistant, monkeypatch):
    answers = {
        "badpkg": {"vulns": [{"id": "MAL-2026-1", "summary": "malware"}]},
        "oddpkg": {"vulns": [{"id": "GHSA-a", "affected": [{"ranges": [{"events": [{"fixed": "1.0"}]}]}]},
                             {"id": "GHSA-b", "affected": [{"ranges": [{"events": [{"fixed": "1.0rc1"}]}]}]},
                             {"id": "GHSA-c", "affected": [{"ranges": [{"events": [{"fixed": "not a version"}]}]}]}]},
    }

    records = {vuln["id"]: vuln for answer in answers.values() for vuln in answer["vulns"]}

    async def fetch(_hass, url, *, max_bytes, body=None, seconds=None):
        if body is not None:
            return json.dumps({"results": [{"vulns": [{"id": vuln["id"]} for vuln in answers[query["package"]["name"]]["vulns"]]}
                                           for query in body["queries"]]}).encode()
        return json.dumps(records[url.rsplit("/", 1)[1]]).encode()

    monkeypatch.setattr(outside, "async_get_custom_components", AsyncMock(return_value={
        "evil": SimpleNamespace(name="Evil", requirements=["badpkg"]),
        "odd": SimpleNamespace(name="Odd", requirements=["oddpkg"])}))
    monkeypatch.setattr(outside, "_installed_packages", lambda _requirements: [
        outside.Package("badpkg", "1.0", ["Evil"]), outside.Package("oddpkg", "0.9", ["Odd"])])
    monkeypatch.setattr(outside, "fetch", fetch)
    ctx = SimpleNamespace(hass=hass, cover=lambda name: Coverage(), excluded_integration=lambda domain: False)
    found = {f.object_id: f for f in await outside.vulnerable_packages(ctx)}
    assert found["badpkg"].problem == "package_malicious"
    assert found["oddpkg"].evidence["fixed_in"] == "1.0"


async def test_packages_past_the_cap_count_as_not_checked(hass: HomeAssistant, monkeypatch):
    asked: list[str] = []

    async def osv(_hass, package):
        asked.append(package.name)
        return []

    extra = 7
    monkeypatch.setattr(outside, "async_get_custom_components", AsyncMock(return_value={}))
    monkeypatch.setattr(outside, "_installed_packages", lambda _requirements: [
        outside.Package(f"pkg{index:03}", "1.0", ["Many"]) for index in range(outside.MAX_PACKAGES + extra)])
    monkeypatch.setattr(outside, "_osv_many", _per_package(osv))
    covers: dict[str, Coverage] = {}
    ctx = SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()),
                          excluded_integration=lambda domain: False)
    assert await outside.vulnerable_packages(ctx) == []
    assert len(asked) == outside.MAX_PACKAGES
    assert (covers["outside"].checked, covers["outside"].not_checked) == (outside.MAX_PACKAGES, extra)
