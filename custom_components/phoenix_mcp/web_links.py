"""Which links from integrations may be offered to a person to open.

Release pages, documentation links and removal records come from integrations and from outside
text. A link is kept only when a browser reads the same destination that the text shows.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlsplit


def web_link(url: Any, *, schemes: tuple[str, ...] = ("https",)) -> str | None:
    """The URL unchanged when it is a plain web address in one of ``schemes``, else None.

    Refused: a user name or password before the host, which reads as the host; a backslash,
    which a browser takes as a slash; control characters, which it drops; and a host holding
    spaces or percent escapes.
    """
    if not isinstance(url, str) or "\\" in url or any(char < " " or char == "\x7f" for char in url):
        return None
    try:
        parts = urlsplit(url)
        _ = parts.port  # raises on a malformed port
    except ValueError:
        return None
    if (parts.scheme not in schemes or not parts.hostname or parts.username is not None or "%" in parts.netloc
            or any(char.isspace() for char in parts.netloc)):
        return None
    return url
