"""Outside lookups: what the Health Checkup asks services outside the home, only while switched on.

The kill switch refuses every request here, whatever the section switch says.

Two questions, each to one allow-listed host over HTTPS, without redirects, with a timeout and a
size cap, and every answer read as data:

- Home Assistant's own site, for the backward-incompatible changes of each monthly Core release
  between the installed and the offered version. The site's feed names recent release posts, and a
  month's changelog page (/changelogs/core-YYYY.M/) names its own for older months. Only these pages
  are read; nothing about the home is sent. A patch release within the installed month is bug fixes,
  by Home Assistant's policy.
- OSV (api.osv.dev), for known vulnerabilities in the Python packages custom integrations require,
  by package name and installed version. Packages Home Assistant itself requires are left out: their
  fix is a Home Assistant update, which the updates section already reports.

- DB-IP (download.db-ip.com), for its free country and network-owner databases, once a month;
  sign-in addresses are looked up in them at home (health/geo.py) and never sent.
- The HACS removed list (raw.githubusercontent.com/hacs/default/master/removed), read whole, for
  custom integrations no store installed; their repositories are matched at home (health/notices.py)
  and never sent.

Nothing fails a scan: a release that could not be read is listed as unverified, never as clean.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import html
from importlib import metadata
import json
import logging
import re
from typing import Any
from urllib.parse import urlsplit

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.loader import async_get_custom_components
from packaging.version import InvalidVersion, Version

from ..const import DOMAIN
from .context import ScanContext
from .findings import SEVERITY_ORDER, Finding

_LOGGER = logging.getLogger(__name__)

OUTSIDE = "outside"
HA_SITE = "www.home-assistant.io"
OSV_HOST = "api.osv.dev"
# DB-IP's free location databases, downloaded monthly for sign-in addresses (health/geo.py).
GEO_HOST = "download.db-ip.com"
# The HACS removed list, for custom integrations installed by hand (health/notices.py).
REMOVED_LIST_HOST = "raw.githubusercontent.com"
OUTSIDE_HOSTS = frozenset({HA_SITE, OSV_HOST, GEO_HOST, REMOVED_LIST_HOST})
FETCH_SECONDS = 15
FEED_MAX_BYTES = 2_000_000
POST_MAX_BYTES = 3_000_000
# A month's changelog page links its release post, for months older than the feed reaches; it is
# large, so only this many are read per scan.
CHANGELOG_MAX_BYTES = 3_000_000
CHANGELOG_PAGES_PER_SCAN = 3
OSV_MAX_BYTES = 2_000_000
# Release posts kept once read: their backward-incompatible changes do not change.
RELEASES_KEPT = 12
# Packages asked about per scan; the rest count as not checked.
MAX_PACKAGES = 60
OSV_PARALLEL = 4
# An answer is outside text: what is read of it is bounded, so a hostile or broken one costs little
# time and storage. A real release post lists a few dozen changes, a package a few dozen advisories.
MAX_CHANGES = 300
MAX_ADVISORY_RECORDS = 1000
_TITLE_CHARS = 160
_ID_CHARS = 64
_VERSION_CHARS = 40
_ALIASES_READ = 50
_DOMAINS_READ = 30
# Raw text read for one title or summary before its tags are taken out; a title sits at the start
# of its block.
_RAW_TEXT_CHARS = 2000
_SHOWN = 10
_ADVISORIES_SHOWN = 5

_SERIES = re.compile(r"^(\d{4})\.(\d{1,2})(?:\.(\d+))?$")
_POST_LINK = re.compile(r'href="(?:https://www\.home-assistant\.io)?(/blog/\d{4}/\d{2}/\d{2}/release-(\d{4})(\d{1,2})/)"')
_SECTION_START = 'name="backward-incompatible-changes"'
_SECTION_END = 'name="all-changes"'
_BLOCK_START = '<details class="details-block-item">'
_BLOCK_END = "</details>"
_TITLE = re.compile(r'<summary[^>]*>\s*<span>(.*?)</span>', re.DOTALL)
_DOMAIN = re.compile(r'href="/integrations/([a-z0-9_]{1,64})/"')
_TAG = re.compile(r"<[^>]+>")
_REQUIREMENT = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")
_GHSA_SEVERITY = {"CRITICAL": "high", "HIGH": "high", "MODERATE": "medium", "MEDIUM": "medium", "LOW": "low"}
# OSV's malicious-packages records: code written to do harm, not a mistake to update past.
_MALWARE_PREFIX = "MAL-"
# CVSS 3.x base metric weights (FIRST's specification, section 7.4); PR changes with the scope.
_CVSS3_WEIGHTS: dict[str, dict[str, float]] = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}, "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62}, "C": {"H": 0.56, "L": 0.22, "N": 0.0},
    "I": {"H": 0.56, "L": 0.22, "N": 0.0}, "A": {"H": 0.56, "L": 0.22, "N": 0.0},
}
_CVSS3_PRIVILEGES = {"U": {"N": 0.85, "L": 0.62, "H": 0.27}, "C": {"N": 0.85, "L": 0.68, "H": 0.5}}


class OutsideError(Exception):
    """A lookup that could not be made or answered; the caller reports it as unverified."""


def kill_switch_on(hass: HomeAssistant) -> bool:
    """Whether the kill switch is on, which stops every outside lookup and download."""
    data = hass.data.get(DOMAIN)
    return data is not None and bool(data.store.get_settings().kill_switch)


async def fetch(hass: HomeAssistant, url: str, *, max_bytes: int, body: Any = None,
                seconds: float | None = FETCH_SECONDS) -> bytes:
    """One request to an allow-listed host over HTTPS, without redirects, within the time and size caps.

    ``seconds`` bounds the whole request (None: the caller bounds it); an answer that stops arriving
    for FETCH_SECONDS ends it sooner. Refused while the kill switch is on.
    """
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in OUTSIDE_HOSTS:
        raise OutsideError(f"{parts.hostname} is not an outside lookup host")
    if kill_switch_on(hass):
        raise OutsideError("the kill switch is on")
    session = async_get_clientsession(hass)
    try:
        async with session.request("POST" if body is not None else "GET", url, json=body, allow_redirects=False,
                                   timeout=ClientTimeout(total=seconds, sock_read=FETCH_SECONDS)) as response:
            if response.status != 200:
                raise OutsideError(f"{parts.hostname} answered {response.status}")
            raw = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > max_bytes:
                    raise OutsideError(f"{parts.hostname} answered more than {max_bytes} bytes")
            return bytes(raw)
    except (ClientError, TimeoutError) as err:
        raise OutsideError(f"{parts.hostname} could not be reached") from err


def _plain_text(fragment: str) -> str:
    """Plain text of an HTML fragment, read from its first _RAW_TEXT_CHARS characters only."""
    return " ".join(html.unescape(_TAG.sub(" ", fragment[:_RAW_TEXT_CHARS])).split())


# Core releases ----------------------------------------------------------------------------------

def series(version: Any) -> tuple[int, int] | None:
    """A Core version's monthly series, (year, month); None for a beta, dev or unknown version."""
    match = _SERIES.match(str(version or "").strip())
    return (int(match.group(1)), int(match.group(2))) if match else None


def series_between(installed: Any, latest: Any) -> list[tuple[int, int]] | None:
    """The monthly series after the installed one up to the offered one; None when either is unknown."""
    start, end = series(installed), series(latest)
    if start is None or end is None or end < start:
        return None
    found: list[tuple[int, int]] = []
    year, month = start
    while (year, month) < end:
        month += 1
        if month > 12:
            year, month = year + 1, 1
        found.append((year, month))
    return found


def release_posts(feed: str) -> dict[tuple[int, int], str]:
    """Release post addresses in the site's feed, by series."""
    return {(int(year), int(month)): f"https://{HA_SITE}{path}" for path, year, month in _POST_LINK.findall(feed)}


def breaking_changes(post: str) -> list[dict[str, Any]]:
    """Each backward-incompatible change of a release post: its title and the integrations it links.

    Read in one pass, at most MAX_CHANGES changes; runs in the executor.
    """
    start = post.find(_SECTION_START)
    if start < 0:
        raise OutsideError("the release post has no backward-incompatible changes section")
    end = post.find(_SECTION_END, start + len(_SECTION_START))
    section = post[start:end] if end >= 0 else post[start:]
    changes: list[dict[str, Any]] = []
    position = 0
    while len(changes) < MAX_CHANGES:
        opened = section.find(_BLOCK_START, position)
        if opened < 0:
            break
        closed = section.find(_BLOCK_END, opened)
        if closed < 0:
            break
        block = section[opened + len(_BLOCK_START):closed]
        position = closed + len(_BLOCK_END)
        title = _TITLE.search(block, 0, _RAW_TEXT_CHARS)
        changes.append({"title": _plain_text(title.group(1))[:_TITLE_CHARS] if title else "?",
                        "domains": sorted(set(_DOMAIN.findall(block)))[:_DOMAINS_READ]})
    if not changes:
        # The section is there and none of its changes could be read: the page was laid out anew.
        raise OutsideError("the release post's backward-incompatible changes could not be read")
    return changes


def installed_domains(hass: HomeAssistant) -> set[str]:
    """Integrations set up in this home."""
    return ({entry.domain for entry in hass.config_entries.async_entries()}
            | {component.split(".", 1)[0] for component in hass.config.components})


async def _series_changes(hass: HomeAssistant, store: Any, wanted: list[tuple[int, int]]
                          ) -> tuple[dict[tuple[int, int], list[dict[str, Any]]], list[str]]:
    """The changes of each wanted series, from the kept posts or the site; the series not read."""
    kept = store.release_changes
    found: dict[tuple[int, int], list[dict[str, Any]]] = {}
    missing = [item for item in wanted if f"{item[0]}.{item[1]}" not in kept]
    posts: dict[tuple[int, int], str] = {}
    if missing:
        try:
            posts = release_posts((await fetch(hass, f"https://{HA_SITE}/atom.xml", max_bytes=FEED_MAX_BYTES))
                                  .decode("utf-8", "replace"))
        except OutsideError:
            _LOGGER.debug("The Home Assistant site feed could not be read", exc_info=True)
    unread: list[str] = []
    changelogs = CHANGELOG_PAGES_PER_SCAN
    for year, month in wanted:
        key = f"{year}.{month}"
        if key not in kept and (year, month) not in posts and changelogs > 0:
            # Older than the feed reaches: the month's changelog page links its release post.
            changelogs -= 1
            try:
                page = (await fetch(hass, f"https://{HA_SITE}/changelogs/core-{key}/", max_bytes=CHANGELOG_MAX_BYTES)
                        ).decode("utf-8", "replace")
                posts.update({found: url for found, url in release_posts(page).items() if found == (year, month)})
            except OutsideError:
                _LOGGER.debug("Changelog page %s could not be read", key, exc_info=True)
        if key not in kept and (year, month) in posts:
            try:
                post = (await fetch(hass, posts[(year, month)], max_bytes=POST_MAX_BYTES)).decode("utf-8", "replace")
                kept[key] = await hass.async_add_executor_job(breaking_changes, post)
            except OutsideError:
                _LOGGER.debug("Release post %s could not be read", key, exc_info=True)
        if key in kept:
            found[(year, month)] = kept[key]
        else:
            unread.append(key)
    for old in sorted(kept, key=lambda item: tuple(int(part) for part in item.split(".")))[:-RELEASES_KEPT]:
        kept.pop(old, None)
    return found, unread


async def review_core(hass: HomeAssistant, store: Any, finding: Finding) -> None:
    """Judge a Core update from Home Assistant's own release posts: High when a backward-incompatible
    change names an integration this home uses."""
    installed, latest = finding.params.get("installed"), finding.params.get("latest")
    between = series_between(installed, latest)
    if between is None:
        finding.params["review"] = "unverified"
        finding.evidence["unverified_releases"] = [str(latest)]
        return
    if not between:
        # Within the installed month: patch releases carry only bug fixes.
        finding.params["review"] = "bug_fixes"
        return
    found, unread = await _series_changes(hass, store, between)
    domains = installed_domains(hass)
    hits, general = [], []
    for (year, month), changes in sorted(found.items()):
        for change in changes:
            label = f"{year}.{month}: {change['title']}"
            if set(change["domains"]) & domains:
                hits.append(label)
            elif not change["domains"]:
                general.append(label)
    finding.evidence.update({key: value for key, value in (
        ("breaking_changes", hits[:_SHOWN]), ("general_changes", general[:_SHOWN]),
        ("unverified_releases", unread)) if value})
    if hits:
        finding.params["review"] = "breaking"
        finding.severity = "high"
    else:
        finding.params["review"] = "unverified" if unread else "checked"


def is_core_update(ctx_or_hass: Any, entity_id: str) -> bool:
    """Whether an update entity is Home Assistant Core's own, as the Supervisor provides it."""
    hass = getattr(ctx_or_hass, "hass", ctx_or_hass)
    entry = er.async_get(hass).async_get(entity_id)
    return entry is not None and entry.platform == "hassio" and str(entry.unique_id).startswith("home_assistant_core")


# Packages of custom integrations ----------------------------------------------------------------

@dataclass
class Package:
    """One package custom integrations require, with its installed version and who needs it."""

    name: str
    version: str
    integrations: list[str] = field(default_factory=list)


def _installed_packages(requirements: dict[str, list[str]]) -> list[Package]:
    """Installed versions of the packages custom integrations require, without Home Assistant's own."""
    try:
        core = {_REQUIREMENT.match(item).group(1).lower().replace("_", "-")  # type: ignore[union-attr]
                for item in metadata.requires("homeassistant") or [] if _REQUIREMENT.match(item)}
    except metadata.PackageNotFoundError:
        core = set()
    packages: dict[str, Package] = {}
    for integration, items in sorted(requirements.items()):
        for item in items:
            match = _REQUIREMENT.match(item)
            if match is None:
                continue
            name = match.group(1).lower().replace("_", "-")
            if name in core:
                continue
            try:
                version = metadata.version(name)
            except metadata.PackageNotFoundError:
                continue
            packages.setdefault(name, Package(name, version)).integrations.append(integration)
    return list(packages.values())


def _roundup(value: float) -> float:
    """CVSS 3.1's Roundup: the smallest one-decimal number not below the value, free of float error."""
    whole = round(value * 100_000)
    return whole / 100_000.0 if whole % 10_000 == 0 else (whole // 10_000 + 1) / 10.0


def cvss3_score(vector: str) -> float | None:
    """The base score of a CVSS 3.0 or 3.1 vector string, or None when it is not one."""
    parts = vector.split("/")
    if not parts or not parts[0].startswith("CVSS:3"):
        return None
    metrics = dict(part.split(":", 1) for part in parts[1:] if ":" in part)
    try:
        scope = metrics["S"]
        weights = {name: _CVSS3_WEIGHTS[name][metrics[name]] for name in _CVSS3_WEIGHTS}
        privileges = _CVSS3_PRIVILEGES[scope][metrics["PR"]]
    except KeyError:
        return None
    base = 1 - (1 - weights["C"]) * (1 - weights["I"]) * (1 - weights["A"])
    impact = 6.42 * base if scope == "U" else 7.52 * (base - 0.029) - 3.25 * (base - 0.02) ** 15
    if impact <= 0:
        return 0.0
    exploitability = 8.22 * weights["AV"] * weights["AC"] * privileges * weights["UI"]
    total = impact + exploitability if scope == "U" else 1.08 * (impact + exploitability)
    return _roundup(min(total, 10.0))


def _cvss_severity(vuln: dict[str, Any]) -> str | None:
    """The severity of the highest CVSS 3.x score a record gives, by CVSS's own bands."""
    scores = [score for item in vuln.get("severity") or [] if isinstance(item, dict)
              if (score := cvss3_score(str(item.get("score") or ""))) is not None]
    if not scores:
        return None
    top = max(scores)
    return "high" if top >= 7.0 else "medium" if top >= 4.0 else "low"


def malicious(vuln: dict[str, Any]) -> bool:
    """Whether OSV records this as a malicious package, under its own id or an alias."""
    return any(str(name).startswith(_MALWARE_PREFIX) for name in [vuln.get("id"), *(vuln.get("aliases") or [])])


def _severity(vuln: dict[str, Any]) -> str:
    """Malware is High; else GitHub's label, else the record's CVSS 3.x score, else Medium."""
    if malicious(vuln):
        return "high"
    specific = vuln.get("database_specific")
    label = str(specific.get("severity") or "").upper() if isinstance(specific, dict) else ""
    return _GHSA_SEVERITY.get(label) or _cvss_severity(vuln) or "medium"


def _fixed(vuln: dict[str, Any]) -> list[str]:
    return [str(event["fixed"])[:_VERSION_CHARS] for affected in vuln.get("affected") or [] if isinstance(affected, dict)
            for item in affected.get("ranges") or [] if isinstance(item, dict)
            for event in item.get("events") or [] if isinstance(event, dict) and event.get("fixed")]


def _version_key(version: str) -> tuple[int, Any]:
    """Order of fixed versions: Python's own version order (1.0rc1 before 1.0), any other text first."""
    try:
        return (1, Version(version))
    except InvalidVersion:
        return (0, version)


def _record_names(vuln: dict[str, Any]) -> set[str]:
    """A record's id and its first aliases, clipped."""
    aliases = vuln.get("aliases")
    return {str(vuln.get("id"))[:_ID_CHARS]} | {
        str(alias)[:_ID_CHARS] for alias in (aliases if isinstance(aliases, list) else [])[:_ALIASES_READ]}


def advisories(vulns: list[Any]) -> list[dict[str, Any]]:
    """One advisory per vulnerability, malware first, then by severity.

    OSV lists one vulnerability under several records (a GitHub advisory, its PyPI copy, a malware
    record): they merge into the first one's id and summary, keeping the strongest severity, the
    malware mark and every fixed version. At most MAX_ADVISORY_RECORDS records are read.
    """
    merged: list[dict[str, Any]] = []
    owner: dict[str, dict[str, Any]] = {}
    for vuln in vulns[:MAX_ADVISORY_RECORDS]:
        if not isinstance(vuln, dict) or vuln.get("withdrawn"):
            continue
        names = _record_names(vuln)
        # The earliest record's group keeps its id and summary.
        groups = sorted({id(owner[name]): owner[name] for name in names if name in owner}.values(),
                        key=lambda group: group["_order"])
        item = groups[0] if groups else None
        if item is None:
            item = {"id": str(vuln.get("id"))[:_ID_CHARS], "summary": _plain_text(str(vuln.get("summary") or ""))[:160],
                    "severity": "low", "fixed": {}, "malicious": False, "_names": set(), "_order": len(merged),
                    "_joined": False}
            merged.append(item)
        for other in groups[1:]:
            # A record aliasing two groups joins them.
            item["_names"] |= other["_names"]
            item["fixed"].update(other["fixed"])
            item["malicious"] |= other["malicious"]
            item["severity"] = min(item["severity"], other["severity"], key=SEVERITY_ORDER.__getitem__)
            other["_joined"] = True
            for name in other["_names"]:
                owner[name] = item
        item["_names"] |= names
        item["fixed"].update(dict.fromkeys(_fixed(vuln)))
        item["malicious"] |= malicious(vuln)
        item["severity"] = min(item["severity"], _severity(vuln), key=SEVERITY_ORDER.__getitem__)
        for name in names:
            owner[name] = item
    out = [{**{key: value for key, value in item.items() if not key.startswith("_")}, "fixed": list(item["fixed"])}
           for item in merged if not item["_joined"]]
    out.sort(key=lambda item: (not item["malicious"], SEVERITY_ORDER[str(item["severity"])], str(item["id"])))
    return out


def _osv_answer(raw: bytes) -> list[dict[str, Any]]:
    """The advisories in one OSV answer; runs in the executor."""
    try:
        answer = json.loads(raw) if raw.strip() else {}
    except (ValueError, RecursionError) as err:
        raise OutsideError("OSV answered something that is not JSON") from err
    vulns = answer.get("vulns") if isinstance(answer, dict) else None
    try:
        return advisories(vulns if isinstance(vulns, list) else [])
    except (TypeError, ValueError, AttributeError) as err:
        raise OutsideError("OSV answered records of an unknown shape") from err


async def _osv(hass: HomeAssistant, package: Package) -> list[dict[str, Any]]:
    raw = await fetch(hass, f"https://{OSV_HOST}/v1/query", max_bytes=OSV_MAX_BYTES,
                      body={"package": {"name": package.name, "ecosystem": "PyPI"}, "version": package.version})
    return await hass.async_add_executor_job(_osv_answer, raw)


async def vulnerable_packages(ctx: ScanContext) -> list[Finding]:
    """Known vulnerabilities in the packages custom integrations require, one finding per package."""
    hass = ctx.hass
    custom = await async_get_custom_components(hass)
    requirements = {str(integration.name or domain): list(integration.requirements or [])
                    for domain, integration in custom.items() if not ctx.excluded_integration(domain)}
    packages = await hass.async_add_executor_job(_installed_packages, requirements)
    cover = ctx.cover(OUTSIDE)
    # Packages past the cap are not asked about, and say so.
    cover.not_checked += max(len(packages) - MAX_PACKAGES, 0)
    packages = packages[:MAX_PACKAGES]
    limit = asyncio.Semaphore(OSV_PARALLEL)

    async def check(package: Package) -> tuple[Package, list[dict[str, Any]] | None]:
        async with limit:
            try:
                return package, await _osv(hass, package)
            except OutsideError:
                _LOGGER.debug("OSV could not answer for %s", package.name, exc_info=True)
                return package, None

    findings = []
    for package, found in await asyncio.gather(*(check(package) for package in packages)):
        if found is None:
            cover.not_checked += 1
            continue
        cover.checked += 1
        if not found:
            continue
        fixed = sorted({version for item in found for version in item["fixed"]}, key=_version_key)
        # Malware already ran: a later version undoes nothing, so it is removed and the home's
        # credentials changed. A fixed version is still named, as the record gives it.
        malware = found[0]["malicious"]
        findings.append(Finding(
            OUTSIDE, "package_malicious" if malware else "package_vulnerable", found[0]["severity"], "package",
            package.name, f"{package.name} {package.version}", params={"count": len(found)},
            evidence={"integrations": sorted(set(package.integrations)),
                      "advisories": [f"{item['id']}: {item['summary']}" for item in found[:_ADVISORIES_SHOWN]],
                      **({"fixed_in": fixed[-1]} if fixed and not malware else {})},
            manual="remove_malicious_package" if malware else "update_custom_integration"))
    return findings
