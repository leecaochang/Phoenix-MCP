"""Home Assistant's own words for a repair issue: its translated title and description.

Read from the integration's `issues` translations, as Home Assistant's Repairs page shows them. What
an agent or a model reads is filled only from placeholders the caller has already scrubbed, so an
out-of-scope entity, a URL or private topology that the placeholders held stays out, and its
description is bounded. The administrator's panel instead shows the live issue's own placeholders in
full, as Home Assistant's Repairs page does (``async_panel_repair_text``). Markdown links keep their
text and lose their target. An issue without a translation has no title or description, and callers
keep their own fields for it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.translation import async_get_translations

from .helpers import log_fail_open
from .tools.flow_driver import fill_placeholders

_LOGGER = logging.getLogger(__name__)

ISSUE_TITLE_MAX = 200
ISSUE_DESCRIPTION_MAX = 600
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
# A placeholder that names an action (`service`, `action`), whose value has an entity ID's shape but is not one.
_ACTION_PLACEHOLDER = re.compile(r"service|action", re.IGNORECASE)
# A language, then at most a script and a region, which may be a number (es-419).
_LANGUAGE = re.compile(r"[a-z]{2,3}(-[A-Za-z0-9]{2,4}){0,2}")


def valid_language(value: Any) -> str | None:
    """A language code Home Assistant's translations use, or None."""
    return value if isinstance(value, str) and _LANGUAGE.fullmatch(value) else None


async def async_issue_strings(hass: HomeAssistant, language: str, domains: Iterable[str]) -> Mapping[str, str]:
    """The `issues` translations of these integrations in one language; empty when unreadable."""
    wanted = sorted({domain for domain in domains if isinstance(domain, str) and domain})
    if not wanted:
        return {}
    try:
        return dict(await async_get_translations(hass, language, "issues", wanted))
    except Exception as exc:  # translations are a courtesy; the issue's own fields still describe it
        log_fail_open(_LOGGER, "Home Assistant's repair issue text could not be read", exc)
        return {}


def repair_actions(placeholders: Mapping[str, Any] | None) -> list[str]:
    """The actions a repair's placeholders name, so the panel shows them as code and not as entities."""
    return sorted({value.strip() for key, value in (placeholders or {}).items()
                   if isinstance(key, str) and _ACTION_PLACEHOLDER.search(key) and isinstance(value, str) and value.strip()})


def _clean(text: str, placeholders: Mapping[str, Any], limit: int | None) -> str:
    filled = _LINK.sub(r"\1", fill_placeholders(text.strip(), placeholders))
    return filled if limit is None or len(filled) <= limit else filled[: limit - 3].rstrip() + "..."


def issue_text(strings: Mapping[str, str], domain: str, translation_key: str | None,
               placeholders: Mapping[str, Any], *, bounded: bool = True) -> tuple[str | None, str | None]:
    """(title, description) of one issue from its integration's strings, or (None, None).

    ``bounded`` False keeps the whole text, for the administrator's panel only.
    """
    if not translation_key:
        return None, None
    base = f"component.{domain}.issues.{translation_key}."
    title = strings.get(f"{base}title")
    description = strings.get(f"{base}description")
    if not description:
        # A fixable issue often explains itself in its repair flow's first step instead.
        steps = sorted(key for key in strings if key.startswith(f"{base}fix_flow.step.") and key.endswith(".description"))
        description = strings.get(steps[0]) if steps else None
    return (_clean(title, placeholders, ISSUE_TITLE_MAX if bounded else None)
            if isinstance(title, str) and title.strip() else None,
            _clean(description, placeholders, ISSUE_DESCRIPTION_MAX if bounded else None)
            if isinstance(description, str) and description.strip() else None)


async def async_exception_strings(hass: HomeAssistant, language: str, domains: Iterable[str]) -> Mapping[str, str]:
    """The `exceptions` translations of these integrations in one language; empty when unreadable."""
    wanted = sorted({domain for domain in domains if isinstance(domain, str) and domain})
    if not wanted:
        return {}
    try:
        return dict(await async_get_translations(hass, language, "exceptions", wanted))
    except Exception as exc:  # translations are a courtesy; the entry's own reason still describes it
        log_fail_open(_LOGGER, "Home Assistant's exception text could not be read", exc)
        return {}


def exception_text(strings: Mapping[str, str], domain: str, translation_key: str | None,
                   placeholders: Mapping[str, Any], *, bounded: bool = True) -> str | None:
    """An integration's translated message for one error, as a config entry's setup reason names it."""
    if not translation_key:
        return None
    message = strings.get(f"component.{domain}.exceptions.{translation_key}.message")
    return _clean(message, placeholders, ISSUE_DESCRIPTION_MAX if bounded else None) \
        if isinstance(message, str) and message.strip() else None


async def _panel_setup_reasons(hass: HomeAssistant, rows: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """Failed-integration findings with the entry's live setup reason in ``language``, in full, as copies."""
    wanted = {id(row): entry for row in rows if row.get("section") == "integrations"
              and (entry := hass.config_entries.async_get_entry(str(row.get("object_id")))) is not None
              and entry.reason}
    if not wanted:
        return rows
    domains = {getattr(entry, "error_reason_translation_domain", None) or entry.domain for entry in wanted.values()}
    strings = await async_exception_strings(hass, language, domains)
    # Home Assistant's English where it has no text in the reader's language.
    english = strings if language == "en" else await async_exception_strings(hass, "en", domains)
    out = []
    for row in rows:
        entry = wanted.get(id(row))
        if entry is None:
            out.append(row)
            continue
        key = getattr(entry, "error_reason_translation_key", None)
        placeholders = getattr(entry, "error_reason_translation_placeholders", None) or {}
        domain = getattr(entry, "error_reason_translation_domain", None) or entry.domain
        key = key if isinstance(key, str) else None
        reason = (exception_text(strings, domain, key, placeholders, bounded=False)
                  or exception_text(english, domain, key, placeholders, bounded=False) or str(entry.reason))
        out.append({**row, "evidence": {**(row.get("evidence") or {}), "reason": reason}})
    return out


def _live_issue(registry: ir.IssueRegistry, row: dict[str, Any]) -> ir.IssueEntry | None:
    """The open issue a repair finding names, by its domain and issue id."""
    domain = (row.get("params") or {}).get("domain")
    object_id = str(row.get("object_id") or "")
    if not isinstance(domain, str) or not object_id.startswith(f"{domain}."):
        return None
    issue = registry.issues.get((domain, object_id[len(domain) + 1:]))
    return issue if issue is not None and issue.active else None


def _kept_panel_text(row: dict[str, Any]) -> dict[str, Any]:
    """A finding with the text kept at scan time for the panel in place of its scrubbed copy. For a repair
    the live issue, when there is one, replaces it again: Home Assistant restores an issue from storage
    without its placeholders and inactive until its integration raises it again, as after every restart."""
    kept = row.get("panel")
    if "panel" not in row:
        return row
    changed = {key: value for key, value in row.items() if key != "panel"}
    if not isinstance(kept, dict):
        return changed
    if isinstance(kept.get("name"), str) and kept["name"] != row.get("name"):
        changed["name"] = kept["name"]
        changed["agent_name"] = row.get("name")
    # A text field, or a list of lines (log samples, crash frames) kept whole in the same order.
    evidence = {**(row.get("evidence") or {}), **{key: value for key, value in (kept.get("evidence") or {}).items()
                                                  if isinstance(key, str) and (isinstance(value, str) or (
                                                      isinstance(value, list) and all(isinstance(line, str) for line in value)))}}
    if isinstance(kept.get("description"), str):
        evidence["description"] = kept["description"]
    if isinstance(kept.get("actions"), list) and all(isinstance(action, str) for action in kept["actions"]):
        changed["repair_actions"] = kept["actions"]
    if evidence:
        changed["evidence"] = evidence
    return changed


async def async_panel_repair_text(hass: HomeAssistant, rows: list[dict[str, Any]],
                                  language: str) -> list[dict[str, Any]]:
    """Repair and failed-integration findings as the administrator's panel shows them, as copies.

    The title, description and setup reason come from Home Assistant's live issue or entry, in
    ``language`` where Home Assistant has it, filled from the issue's own placeholders and kept
    whole, as Home Assistant's own Repairs page shows them. Only this admin view gets that text: the
    stored finding, which agents and the review model read, keeps its scrubbed and bounded copy,
    and ``agent_name`` carries its name for what the panel hands to the agent.
    """
    rows = [_kept_panel_text(row) for row in await _panel_setup_reasons(hass, rows, language)]
    registry = ir.async_get(hass)
    wanted = {id(row): issue for row in rows if row.get("section") == "repairs"
              and (issue := _live_issue(registry, row)) is not None and issue.translation_key}
    if not wanted:
        return rows
    domains = {issue.domain for issue in wanted.values()}
    strings = await async_issue_strings(hass, language, domains)
    english = strings if language == "en" else await async_issue_strings(hass, "en", domains)
    out = []
    for row in rows:
        issue = wanted.get(id(row))
        if issue is None:
            out.append(row)
            continue
        placeholders = issue.translation_placeholders or {}
        title, description = issue_text(strings, issue.domain, issue.translation_key, placeholders, bounded=False)
        if not (title or description):
            title, description = issue_text(english, issue.domain, issue.translation_key, placeholders, bounded=False)
        changed = dict(row)
        if title and title != row.get("name"):
            changed["name"] = title
            changed.setdefault("agent_name", row.get("name"))
        if description:
            changed["evidence"] = {**(row.get("evidence") or {}), "description": description}
        if actions := repair_actions(placeholders):
            changed["repair_actions"] = actions
        out.append(changed)
    return out
