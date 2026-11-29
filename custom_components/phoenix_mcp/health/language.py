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
_WRITE_IN = "\nWrite every reason, cause and summary item in {language}."


def scan_language(scan: dict[str, Any] | None) -> str:
    """The language the scan's model text was written in; English for scans from before it was kept."""
    language = (scan or {}).get("language")
    return language if language in LANGUAGE_NAMES else "en"


def write_in(scan: dict[str, Any]) -> str:
    """The line a review prompt adds so the model writes in the scan's language; none for English."""
    language = scan_language(scan)
    return "" if language == "en" else _WRITE_IN.format(language=LANGUAGE_NAMES[language])
