"""Web addresses outside the home network in the data an agent hands to Home Assistant.

A player, a satellite, an integration or a viewer's browser fetches such an address, and anything
written into it (a query string, a path, the host name itself) leaves the home with that fetch. The
value decides, for every service and every field, so an action nobody listed is judged too. An
address is inside the home only when its host provably is: an address no public network routes, a
name with no dot (a media source, a Music Assistant item, a host on the local network), a name under
a suffix reserved for private networks, or Home Assistant's own address. Anything else is outside.
"""

from __future__ import annotations

import html
import ipaddress
import re
import socket
from collections.abc import Iterable
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

# A browser drops tab, newline and the other C0 controls inside a URL and reads a backslash as a
# slash, so java<TAB>script: and /\host are javascript: and //host to it.
URL_SPELLING = {**{code: None for code in range(32)}, ord("\\"): "/"}
# HTML character references, as in a link or image inside Markdown or HTML, are decoded before
# matching. Leading zeros are dropped and a longer number than any character has stands for the
# replacement character, as a browser reads it: Python refuses to convert huge numbers.
_REFERENCE_ZEROS = re.compile(r"&#(?:0+(?=[0-9])|([xX])0+(?=[0-9a-fA-F]))")
_REFERENCE_OVERLONG = re.compile(r"&#(?:[xX][0-9a-fA-F]{9,}|[0-9]{9,});?")
# The authority of scheme://authority or of a protocol-relative //authority, and of the web schemes
# a browser follows with one slash or none (http:host). Extra slashes are skipped as a browser
# skips them. A scheme starts where no scheme character precedes it, which keeps the search linear.
_AUTHORITY = r"(\[[0-9a-z:.%]*\](?::[0-9]*)?|[^\s/?#'\"<>()\[\]{}|^`]*)"
_ADDRESS_RE = re.compile(
    r"(?i)(?:(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*:)?//+" + _AUTHORITY
    + r"|(?<![a-z0-9+.-])(?:https?|wss?|ftp):/?(?!/)" + _AUTHORITY)
# One DNS label: a media source (media-source://radio_browser), a Music Assistant item
# (spotify://track/...) or a host the local resolver names. A leading digit could be an address.
_SINGLE_LABEL = re.compile(r"[a-z][a-z0-9_-]{0,62}")
# Reserved for private networks: mDNS, loopback, RFC 8375 and the ICANN private-use domain.
_LOCAL_SUFFIXES = (".local", ".localhost", ".home.arpa", ".internal")
# A host written as a number in any form inet_aton reads, as a browser does (2130706433, 0x7f.1).
_NUMERIC_HOST = re.compile(r"[0-9][0-9a-fx.]*")
# Field names whose value a stored step fetches; a template there cannot be judged before it runs.
ADDRESS_FIELD_RE = re.compile(r"(?i)(?:^|_)(?:url|uri|href|link|image|picture|media(?:_content)?_id)(?:_|$)")
_TEMPLATE_MARKERS = ("{{", "{%")
_SHOWN = 100


def url_text(text: str) -> str:
    """A string as a browser would read a URL written in it."""
    if "&" in text:
        text = _REFERENCE_ZEROS.sub(lambda match: "&#" + (match.group(1) or ""), text)
        text = html.unescape(_REFERENCE_OVERLONG.sub("\ufffd", text))
    return text.translate(URL_SPELLING)


def home_hosts(hass: HomeAssistant) -> frozenset[str]:
    """The hosts of Home Assistant's own internal and external URLs, lower case."""
    hosts: set[str] = set()
    for url in (hass.config.internal_url, hass.config.external_url):
        if isinstance(url, str) and url:
            try:
                host = urlsplit(url).hostname
            except ValueError:
                continue
            if host:
                hosts.add(host.lower())
    return frozenset(hosts)


def _ip(host: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address | None:
    """The address a host names as a literal, or None for a name."""
    if host.startswith("[") and host.endswith("]"):
        try:
            return ipaddress.IPv6Address(host[1:-1].split("%", 1)[0])
        except ValueError:
            return None
    try:
        return ipaddress.ip_address(host)
    except ValueError:
        pass
    if _NUMERIC_HOST.fullmatch(host):
        try:
            return ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            return None
    return None


def _inside(authority: str, home: frozenset[str]) -> bool:
    """Whether an authority provably names a host inside the home. A sign-in part is never judged."""
    if "@" in authority:
        return False
    host = authority.lower()
    if host.startswith("["):
        host = host[: host.find("]") + 1] if "]" in host else host
    elif host.count(":") == 1:
        host, port = host.split(":")
        if port and not port.isdigit():
            return False
    elif ":" in host:
        return False
    if not host or host in home:
        return True
    if (address := _ip(host)) is not None:
        mapped = getattr(address, "ipv4_mapped", None)
        return not (mapped or address).is_global
    if _NUMERIC_HOST.fullmatch(host):
        return False
    return bool(_SINGLE_LABEL.fullmatch(host)) or host.endswith(_LOCAL_SUFFIXES)


def _strings(value: object, skip_keys: frozenset[str]) -> Iterable[tuple[str, str]]:
    """Yield (key, text) for every string in value, keys included; a skipped key's subtree is left out."""
    pending: list[tuple[str, object]] = [("", value)]
    while pending:
        key, node = pending.pop()
        if isinstance(node, str):
            yield key, node
        elif isinstance(node, dict):
            for child_key, child in node.items():
                name = str(child_key)
                if name in skip_keys:
                    continue
                yield name, name
                pending.append((name, child))
        elif isinstance(node, (list, tuple, set, frozenset)):
            pending.extend((key, item) for item in node)


def text_outside_hosts(text: str, home: frozenset[str] = frozenset()) -> set[str]:
    """The hosts outside the home that web addresses in one string name, lower case."""
    found: set[str] = set()
    for match in _ADDRESS_RE.finditer(url_text(text)):
        authority = match.group(1) if match.group(1) is not None else match.group(2)
        if not _inside(authority, home):
            found.add(authority.lower()[:_SHOWN])
    return found


def outside_hosts(
    value: object, home: frozenset[str] = frozenset(), *, skip_keys: frozenset[str] = frozenset(),
) -> list[str]:
    """Every host outside the home that a web address anywhere in value names, sorted."""
    found: set[str] = set()
    for _key, text in _strings(value, skip_keys):
        found |= text_outside_hosts(text, home)
    return sorted(found)


def templated_address_fields(value: object) -> list[str]:
    """Each field named like a fetched address whose value is a template, sorted."""
    return sorted({key for key, text in _strings(value, frozenset())
                   if key != text and ADDRESS_FIELD_RE.search(key)
                   and any(marker in text for marker in _TEMPLATE_MARKERS)})
