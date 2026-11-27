"""Timestamps read from text that Phoenix does not own, and the parser guard Home Assistant runs under."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime
import functools
from typing import Any

import ciso8601
from homeassistant.util import dt as dt_util


def _encodable(value: object) -> bool:
    """Whether text encodes to UTF-8. Anything else is left for the parser to refuse."""
    if not isinstance(value, str):
        return True
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


# ciso8601 dereferences a failed UTF-8 conversion, so a lone surrogate, which
# json.loads makes from a \ud800 escape, ends the process in C where no handler runs.
def parse_datetime(value: str) -> datetime | None:
    """Home Assistant's parser, answering None for text that does not encode to UTF-8."""
    return dt_util.parse_datetime(value) if _encodable(value) else None


def parse_date(value: str) -> date | None:
    """Home Assistant's date parser, under the same refusal as `parse_datetime`."""
    return dt_util.parse_date(value) if _encodable(value) else None


# ciso8601's parsers, which Home Assistant calls through the module (dt_util, the recorder).
_GUARDED = ("parse_datetime", "parse_datetime_as_naive", "parse_rfc3339")
_originals: dict[str, Callable[..., Any]] = {}


def _guarded(original: Callable[..., Any]) -> Callable[..., Any]:
    @functools.wraps(original)
    def parse(value: Any, *args: Any, **kwargs: Any) -> Any:
        # ASCII is the common case and always encodes; only other text pays for the check.
        if isinstance(value, str) and not value.isascii() and not _encodable(value):
            raise ValueError("Text that does not encode to UTF-8 is not a timestamp.")
        return original(value, *args, **kwargs)

    parse.__phoenix_guard__ = True  # type: ignore[attr-defined]
    return parse


def guard_parser() -> None:
    """Make ciso8601 refuse text that does not encode to UTF-8 instead of ending the process.

    A template can build a lone surrogate at render time ("%c" % 55296), and as_timestamp or
    as_datetime then hands it to ciso8601, which crashes Home Assistant in C. A ValueError is
    what ciso8601 raises for any other bad text, so Home Assistant's own handling applies.
    Installed while Phoenix is loaded; installing twice changes nothing.
    """
    for name in _GUARDED:
        current = getattr(ciso8601, name, None)
        if current is None or getattr(current, "__phoenix_guard__", False):
            continue
        _originals[name] = current
        setattr(ciso8601, name, _guarded(current))


def release_parser() -> None:
    """Put ciso8601's own parsers back, unless something else has since replaced the guard."""
    for name, original in list(_originals.items()):
        if getattr(getattr(ciso8601, name, None), "__phoenix_guard__", False):
            setattr(ciso8601, name, original)
        del _originals[name]
