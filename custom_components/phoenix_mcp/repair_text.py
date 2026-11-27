"""Home Assistant's own words for a repair issue: its translated title and description.

Read from the integration's `issues` translations, as Home Assistant's Repairs page shows them, and
filled only from placeholders the caller has already scrubbed, so an out-of-scope entity, a URL or
private topology that the placeholders held stays out. Markdown links keep their text and lose their
target. A description is bounded; an issue without a translation has no title or description, and
callers keep their own fields for it.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .tools.flow_driver import fill_placeholders

_LOGGER = logging.getLogger(__name__)

ISSUE_TITLE_MAX = 200
ISSUE_DESCRIPTION_MAX = 600
_LINK = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_LANGUAGE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")


def valid_language(value: Any) -> str | None:
    """A language code Home Assistant's translations use, or None."""
    return value if isinstance(value, str) and _LANGUAGE.match(value) else None


async def async_issue_strings(hass: HomeAssistant, language: str, domains: Iterable[str]) -> Mapping[str, str]:
    """The `issues` translations of these integrations in one language; empty when unreadable."""
    wanted = sorted({domain for domain in domains if isinstance(domain, str) and domain})
    if not wanted:
        return {}
    try:
        return dict(await async_get_translations(hass, language, "issues", wanted))
    except Exception:  # translations are a courtesy; the issue's own fields still describe it
        _LOGGER.debug("No issue translations for %s in %s", wanted, language, exc_info=True)
        return {}


def _clean(text: str, placeholders: Mapping[str, Any], limit: int) -> str:
    filled = _LINK.sub(r"\1", fill_placeholders(text.strip(), placeholders))
    return filled if len(filled) <= limit else filled[: limit - 3].rstrip() + "..."


def issue_text(strings: Mapping[str, str], domain: str, translation_key: str | None,
               placeholders: Mapping[str, Any]) -> tuple[str | None, str | None]:
    """(title, description) of one issue from its integration's strings, or (None, None)."""
    if not translation_key:
        return None, None
    base = f"component.{domain}.issues.{translation_key}."
    title = strings.get(f"{base}title")
    description = strings.get(f"{base}description")
    if not description:
        # A fixable issue often explains itself in its repair flow's first step instead.
        steps = sorted(key for key in strings if key.startswith(f"{base}fix_flow.step.") and key.endswith(".description"))
        description = strings.get(steps[0]) if steps else None
    return (_clean(title, placeholders, ISSUE_TITLE_MAX) if isinstance(title, str) and title.strip() else None,
            _clean(description, placeholders, ISSUE_DESCRIPTION_MAX)
            if isinstance(description, str) and description.strip() else None)


async def async_exception_strings(hass: HomeAssistant, language: str, domains: Iterable[str]) -> Mapping[str, str]:
    """The `exceptions` translations of these integrations in one language; empty when unreadable."""
    wanted = sorted({domain for domain in domains if isinstance(domain, str) and domain})
    if not wanted:
        return {}
    try:
        return dict(await async_get_translations(hass, language, "exceptions", wanted))
    except Exception:  # translations are a courtesy; the entry's own reason still describes it
        _LOGGER.debug("No exception translations for %s in %s", wanted, language, exc_info=True)
        return {}


def exception_text(strings: Mapping[str, str], domain: str, translation_key: str | None,
                   placeholders: Mapping[str, Any]) -> str | None:
    """An integration's translated message for one error, as a config entry's setup reason names it."""
    if not translation_key:
        return None
    message = strings.get(f"component.{domain}.exceptions.{translation_key}.message")
    return _clean(message, placeholders, ISSUE_DESCRIPTION_MAX) if isinstance(message, str) and message.strip() else None


async def _localize_setup_reasons(hass: HomeAssistant, rows: list[dict[str, Any]], language: str) -> list[dict[str, Any]]:
    """Failed-integration findings with the entry's setup reason in ``language``, as copies."""
    wanted = [row for row in rows if row.get("section") == "integrations" and isinstance(row.get("params"), dict)
              and row["params"].get("reason_key")]
    if not wanted:
        return rows
    strings = await async_exception_strings(hass, language, (row["params"].get("reason_domain") for row in wanted))
    chosen = {id(row) for row in wanted}
    out = []
    for row in rows:
        params = row.get("params") if id(row) in chosen else None
        raw = params.get("reason_placeholders") if isinstance(params, dict) else None
        reason = exception_text(strings, str(params.get("reason_domain")), params.get("reason_key"),
                                raw if isinstance(raw, dict) else {}) if isinstance(params, dict) else None
        out.append({**row, "evidence": {**(row.get("evidence") or {}), "reason": reason}} if reason else row)
    return out


async def async_localize_repair_findings(hass: HomeAssistant, rows: list[dict[str, Any]],
                                         language: str) -> list[dict[str, Any]]:
    """Health repair findings with their title and description, and failed integrations with their
    setup reason, in ``language``, as copies.

    The stored finding keeps Home Assistant's English text; a language Home Assistant has no text
    for keeps it too.
    """
    rows = await _localize_setup_reasons(hass, rows, language)
    wanted = [row for row in rows if row.get("section") == "repairs" and isinstance(row.get("params"), dict)
              and row["params"].get("translation_key")]
    if not wanted:
        return rows
    strings = await async_issue_strings(hass, language, (row["params"].get("domain") for row in wanted))
    chosen = {id(row) for row in wanted}
    out = []
    for row in rows:
        params = row.get("params") if id(row) in chosen else None
        if not isinstance(params, dict):
            out.append(row)
            continue
        raw = params.get("placeholders")
        placeholders = raw if isinstance(raw, dict) else {}
        title, description = issue_text(strings, str(params.get("domain")), params.get("translation_key"), placeholders)
        changed = dict(row)
        if title:
            changed["name"] = title
        if description:
            changed["evidence"] = {**(row.get("evidence") or {}), "description": description}
        out.append(changed)
    return out
