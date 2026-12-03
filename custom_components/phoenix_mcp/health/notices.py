"""Security Checkup: integrations the store removed, and integrations Home Assistant has an alert about.

Three sources, each already in Home Assistant or one allow-listed lookup away:

- The store's own repairs. Home Assistant's Marketplace (2026.11 onward) and HACS (before it) compare
  what they installed with the HACS removed list and raise a ``removed_<repository id>`` repair for
  each removed one that stays installed. A repository marked critical is uninstalled by the
  Marketplace itself, which raises a ``critical_repository`` repair afterwards.
- Home Assistant Alerts (``homeassistant_alerts``, part of ``default_config``), which raises a repair
  for each alert about an integration this home has loaded, on the versions the alert names.
- Custom integrations installed by hand, which no store checks: while the outside lookups are on,
  their GitHub repository, from the manifest's ``documentation`` or ``issue_tracker`` link, is looked
  up in the HACS removed list (``removed_integrations``). One that names no GitHub repository is
  counted as not checked, never as clean.

The repairs section leaves these repairs to this one while it runs, so each shows once.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir

from ..tools.discovery import _safe_repair_text
from ..web_links import web_link
from .context import ScanContext
from .core_changes import UPDATE_PICTURE
from .findings import Finding
from .outside import OUTSIDE, REMOVED_LIST_HOST, OutsideError, fetch

_LOGGER = logging.getLogger(__name__)

NOTICES = "notices"
# The stores that install custom integrations: Home Assistant's Marketplace, and HACS before it.
STORE_DOMAINS = ("marketplace", "hacs")
ALERTS_DOMAIN = "homeassistant_alerts"
_REMOVED_KEYS = frozenset({"removed", "removed_without_reason"})
_CRITICAL_KEY = "critical_repository"
# Where each store shows one repository, by its id.
_STORE_PAGE = {"marketplace": "/marketplace/repository/{id}", "hacs": "/hacs/repository/{id}"}
_STORE_STEP = {"marketplace": "uninstall_from_marketplace", "hacs": "uninstall_from_hacs"}
# The HACS removed list as HACS publishes it: every removed repository, its reason and removal type.
REMOVED_LIST_URL = f"https://{REMOVED_LIST_HOST}/hacs/default/master/removed"
REMOVED_LIST_MAX_BYTES = 1_000_000
_GITHUB_REPOSITORY = re.compile(r"^https://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)", re.IGNORECASE)
_DESCRIPTION_SHOWN = 1500
_REMOVED_TEXT_SHOWN = 300


def notice_kind(issue: ir.IssueEntry) -> str | None:
    """Which notice a repair is: ``removed``, ``critical`` or ``alert``; None for any other repair."""
    if issue.domain in STORE_DOMAINS:
        if issue.translation_key in _REMOVED_KEYS:
            return "removed"
        if issue.translation_key == _CRITICAL_KEY:
            return "critical"
    if issue.domain == ALERTS_DOMAIN:
        return "alert"
    return None


def store_repositories(hass: HomeAssistant) -> dict[str, dict[str, Any]]:
    """Each repository a store's update entity stands for, by repository id: its entity, domain and version.

    A store's update entities are registered with the repository id as their unique id; an integration's
    picture names its domain. A dashboard card or theme has no domain.
    """
    found: dict[str, dict[str, Any]] = {}
    for entry in er.async_get(hass).entities.values():
        if entry.domain != "update" or entry.platform not in STORE_DOMAINS:
            continue
        state = hass.states.get(entry.entity_id)
        attributes = state.attributes if state is not None else {}
        picture = UPDATE_PICTURE.search(str(attributes.get("entity_picture") or ""))
        found[str(entry.unique_id)] = {
            "store": entry.platform, "entity_id": entry.entity_id, "domain": picture.group(1) if picture else None,
            # The store names an update entity after its device, the repository's own name.
            "title": attributes.get("title") or (state.name if state is not None else None),
            "version": attributes.get("installed_version"),
        }
    return found


def managed_domains(hass: HomeAssistant) -> set[str]:
    """Custom integrations a store installed, by the domain its update entity names."""
    return {item["domain"] for item in store_repositories(hass).values() if item["domain"]}


async def _integration_name(hass: HomeAssistant, domain: str) -> str:
    # Local: the loader answers from its own cache.
    from homeassistant.loader import IntegrationNotFound, async_get_integration
    try:
        return str((await async_get_integration(hass, domain)).name or domain)
    except IntegrationNotFound:
        return domain


def _text(ctx: ScanContext, value: Any) -> str:
    return str(_safe_repair_text(str(value or ""), ctx.key, ctx.hass))


def _whole(evidence: dict[str, Any], raw: dict[str, Any]) -> dict[str, Any]:
    """The administrator's panel copy of the evidence fields whose stored text was scrubbed."""
    kept = {key: str(value) for key, value in raw.items() if value and key in evidence and str(value) != evidence[key]}
    return {"evidence": kept} if kept else {}


def _store_finding(ctx: ScanContext, issue: ir.IssueEntry, kind: str, repositories: dict[str, dict[str, Any]],
                   custom: dict[str, Any]) -> Finding | None:
    placeholders = issue.translation_placeholders or {}
    if kind == "critical":
        name = _text(ctx, placeholders.get("repository"))
        evidence = {key: value for key, value in (
            ("repository", name), ("reason", _text(ctx, placeholders.get("reason"))),
            ("removal_record", web_link(issue.learn_more_url))) if value}
        return Finding(
            NOTICES, "store_removed_critical", "high", "repository", name or issue.issue_id, name or issue.issue_id,
            params={"store": issue.domain}, evidence=evidence,
            since=issue.created.isoformat() if issue.created else None, manual="confirm_critical_removal",
            panel=_whole(evidence, {"repository": placeholders.get("repository"), "reason": placeholders.get("reason")}))
    # HACS spelled the placeholder "repositry_id"; the issue id carries it either way.
    repository_id = issue.issue_id.removeprefix("removed_")
    known = repositories.get(repository_id, {})
    domain = known.get("domain")
    if domain and ctx.excluded_integration(domain):
        ctx.skip_excluded(f"integration:{domain}")
        return None
    full_name = _text(ctx, placeholders.get("name"))
    page = _STORE_PAGE[issue.domain].format(id=repository_id)
    # An integration by its own name; a card or theme by the name the store gives it.
    integration = custom.get(domain) if domain else None
    name = str((integration.name if integration is not None else None) or known.get("title") or full_name or repository_id)
    evidence = {key: value for key, value in (
        ("version", known.get("version")), ("repository", full_name),
        ("reason", _text(ctx, placeholders.get("reason"))), ("page", page)) if value}
    return Finding(
        NOTICES, "store_removed", "medium", "integration" if domain else "repository",
        domain or full_name or repository_id, name,
        params={"store": issue.domain}, evidence=evidence,
        since=issue.created.isoformat() if issue.created else None, manual=_STORE_STEP[issue.domain],
        panel=_whole(evidence, {"repository": placeholders.get("name"), "reason": placeholders.get("reason")}))


async def _alert_finding(ctx: ScanContext, issue: ir.IssueEntry) -> Finding | None:
    domain = issue.issue_domain if isinstance(issue.issue_domain, str) and issue.issue_domain else None
    if domain and ctx.excluded_integration(domain):
        ctx.skip_excluded(f"integration:{domain}")
        return None
    placeholders = issue.translation_placeholders or {}
    title = _text(ctx, placeholders.get("title"))
    description = _text(ctx, placeholders.get("description"))[:_DESCRIPTION_SHOWN]
    evidence = {key: value for key, value in (("alert", title), ("description", description)) if value}
    return Finding(
        NOTICES, "integration_alert", "medium", "integration" if domain else "repair", domain or issue.issue_id,
        await _integration_name(ctx.hass, domain) if domain else title or issue.issue_id,
        evidence=evidence, since=issue.created.isoformat() if issue.created else None, manual="read_alert",
        panel=_whole(evidence, {"alert": placeholders.get("title"), "description": placeholders.get("description")}))


async def notices(ctx: ScanContext) -> list[Finding]:
    """Store removals and Home Assistant alerts, from the repairs their own integrations raised."""
    registry = ir.async_get(ctx.hass)
    hidden = getattr(registry, "async_is_hidden", lambda _issue: False)
    cover = ctx.cover(NOTICES)
    repositories = store_repositories(ctx.hass)
    # Local: read through the loader module, so its own custom integration cache answers.
    from homeassistant.loader import async_get_custom_components
    custom = await async_get_custom_components(ctx.hass)
    # What was checked: each repository a store installed, and each alert Home Assistant raised.
    cover.checked += len(repositories)
    findings = []
    for issue in list(registry.issues.values()):
        kind = notice_kind(issue)
        if kind is None or not issue.active or issue.dismissed_version is not None or hidden(issue):
            continue
        if kind == "alert":
            cover.checked += 1
        finding = (await _alert_finding(ctx, issue) if kind == "alert"
                   else _store_finding(ctx, issue, kind, repositories, custom))
        if finding is not None:
            findings.append(finding)
    return findings


# Custom integrations installed by hand ----------------------------------------------------------

def github_repositories(manifest: Mapping[str, Any]) -> set[str]:
    """The GitHub repositories a manifest links, as lower-case ``owner/name``."""
    found = set()
    for key in ("documentation", "issue_tracker"):
        match = _GITHUB_REPOSITORY.match(str(manifest.get(key) or ""))
        if match:
            found.add(f"{match.group(1)}/{match.group(2).removesuffix('.git')}".lower())
    return found


def removed_list(raw: bytes) -> dict[str, dict[str, Any]]:
    """The removed list by lower-case repository; anything that is not one of its entries is left out."""
    try:
        items = json.loads(raw)
    except ValueError as err:
        raise OutsideError("the removed list is not JSON") from err
    if not isinstance(items, list):
        raise OutsideError("the removed list is not a list")
    return {str(item["repository"]).lower(): item for item in items
            if isinstance(item, dict) and isinstance(item.get("repository"), str)}


async def removed_integrations(ctx: ScanContext) -> list[Finding]:
    """Custom integrations no store installed whose repository is on the HACS removed list."""
    hass = ctx.hass
    cover = ctx.cover(OUTSIDE)
    # Local: read through the loader module, so its own custom integration cache answers.
    from homeassistant.loader import async_get_custom_components
    managed = managed_domains(hass)
    candidates: dict[str, tuple[Any, set[str]]] = {}
    for domain, integration in (await async_get_custom_components(hass)).items():
        if ctx.excluded_integration(domain) or domain in managed:
            continue
        repositories = github_repositories(integration.manifest)
        if repositories:
            candidates[domain] = (integration, repositories)
        else:
            # No GitHub link to look up: not checked, never clean.
            cover.not_checked += 1
    if not candidates:
        return []
    try:
        removed = removed_list(await fetch(hass, REMOVED_LIST_URL, max_bytes=REMOVED_LIST_MAX_BYTES))
    except OutsideError:
        _LOGGER.debug("The HACS removed list could not be read", exc_info=True)
        cover.not_checked += len(candidates)
        return []
    findings = []
    for domain, (integration, repositories) in sorted(candidates.items()):
        cover.checked += 1
        entry = next((removed[name] for name in sorted(repositories) if name in removed), None)
        if entry is None:
            continue
        findings.append(Finding(
            OUTSIDE, "integration_on_removed_list", "high" if entry.get("removal_type") == "critical" else "medium",
            "integration", domain, str(integration.manifest.get("name") or domain),
            evidence={key: value for key, value in (
                ("version", integration.manifest.get("version")),
                ("repository", str(entry["repository"])[:_REMOVED_TEXT_SHOWN]),
                ("reason", str(entry.get("reason") or "")[:_REMOVED_TEXT_SHOWN]),
                ("removal_record", web_link(entry.get("link")))) if value},
            manual="remove_custom_integration"))
    return findings
