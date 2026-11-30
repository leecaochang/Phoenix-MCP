"""The language a scan's review models write in: the panel's, when the scan started.

Scans from before the language was kept were written in English.
"""

from __future__ import annotations

from typing import Any

from ..locales import SHIPPED_LOCALES

# The model's name for each panel language, as the prompts write it.
LANGUAGE_NAMES = {
    "da": "Danish", "de": "German", "en": "English", "es": "Spanish", "fi": "Finnish", "fr": "French",
    "it": "Italian", "ja": "Japanese", "ko": "Korean", "nb": "Norwegian Bokmal", "nl": "Dutch", "pl": "Polish",
    "ru": "Russian", "sv": "Swedish", "zh-Hans": "Simplified Chinese", "zh-Hant": "Traditional Chinese",
}
assert set(LANGUAGE_NAMES) == SHIPPED_LOCALES
# Names stay as Home Assistant shows them: the reader finds a device or automation by its name, and a
# name the model translated cannot be translated back.
_WRITE_IN = (
    "\nWrite every reason, cause and summary item in {language}. Keep names of devices, entities, areas, "
    "automations, scripts, scenes and integrations exactly as Home Assistant shows them, untranslated, "
    "and entity IDs as written."
)


def scan_language(scan: dict[str, Any] | None) -> str:
    """The language the scan's model text was written in; English for scans from before it was kept."""
    language = (scan or {}).get("language")
    return language if language in LANGUAGE_NAMES else "en"


def write_in(scan: dict[str, Any]) -> str:
    """The line a review prompt adds so the model writes in the scan's language; none for English."""
    language = scan_language(scan)
    return "" if language == "en" else _WRITE_IN.format(language=LANGUAGE_NAMES[language])


def drop_other_language(scan: dict[str, Any]) -> None:
    """Clear carried reasons written in another language than this scan's, so a review never mixes two.

    A finding a scan did not reach keeps the previous scan's verdict and reason (`merge_partial`). When
    that scan wrote in another language, the reason would read as this scan's text and be translated
    from the wrong language; the verdict stays, the reason goes.
    """
    language = scan_language(scan)
    for finding in scan.get("findings") or []:
        triage = finding.get("triage")
        if finding.get("not_scanned") and isinstance(triage, dict) and triage.get("reason") \
                and triage.get("language", language) != language:
            finding["triage"] = {**triage, "reason": ""}
