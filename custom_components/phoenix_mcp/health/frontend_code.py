"""Security Checkup: code that Home Assistant's pages load from another site.

A dashboard resource, an extra frontend module (``frontend: extra_module_url`` and its ES5
sibling) or a custom panel can name a script on another site. The browser runs it inside Home
Assistant's pages with the signed-in user's rights, so whoever controls that site, or that address,
can act as each person who opens the page. Only configuration is read and nothing is fetched. An
address that names no fixed version, or uses plain http, can change without anyone here changing
anything, so it ranks higher. A finding keeps the scheme, host and path of an address: credentials,
query strings and fragments never enter it.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

from homeassistant.components.frontend import DATA_EXTRA_JS_URL_ES5, DATA_EXTRA_MODULE_URL, DATA_PANELS
from homeassistant.core import HomeAssistant

from ..ws_dispatch import async_lovelace_resources
from .context import ScanContext
from .core_changes import CORE_CHANGES
from .findings import Finding

PROBLEM = "frontend_code_remote"
OBJECT_KIND = "frontend_code"

# A version in the path: card-mod@3.4.3, /v1.2.0/, chart-4.4.1.min.js, or a 40-hex commit. A
# version in the query string is a cache tag the server may ignore, so it pins nothing.
_PINNED = re.compile(r"(?:[@/_-]v?\d+\.\d+(?:\.\d+)*(?=$|[/._-])|/[0-9a-f]{40}(?=/|$))")


def _own_hosts(hass: HomeAssistant) -> set[str]:
    """The host names this Home Assistant is reached by, whose addresses are its own."""
    hosts = set()
    for url in (hass.config.internal_url, hass.config.external_url):
        if url and (host := urlsplit(url).hostname):
            hosts.add(host.lower())
    return hosts


def remote_address(url: str, own: set[str]) -> dict[str, Any] | None:
    """An address on another site as a finding shows it, or None for one this Home Assistant serves.

    Returns ``url`` (scheme, host, port and path only), ``host`` and ``pinned``.
    """
    text = url.strip()
    if not text.lower().startswith(("http://", "https://", "//")):
        return None
    try:
        parts = urlsplit(text if not text.startswith("//") else "https:" + text)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return None
    if not host or host in own:
        return None
    netloc = host if port is None else f"{host}:{port}"
    shown = f"{parts.scheme.lower()}://{netloc}{parts.path}"
    return {"url": shown, "host": host,
            "pinned": parts.scheme.lower() == "https" and bool(_PINNED.search(parts.path))}


def _panel_urls(hass: HomeAssistant) -> list[str]:
    """The script addresses of every custom panel."""
    urls = []
    for panel in (hass.data.get(DATA_PANELS) or {}).values():
        config = getattr(panel, "config", None)
        custom = config.get("_panel_custom") if isinstance(config, dict) else None
        if getattr(panel, "component_name", None) == "custom" and isinstance(custom, dict):
            urls += [value for key in ("module_url", "js_url") if isinstance(value := custom.get(key), str)]
    return urls


def _module_urls(hass: HomeAssistant) -> list[str]:
    """Every extra frontend module and ES5 script, from configuration and from integrations."""
    urls: list[str] = []
    for key in (DATA_EXTRA_MODULE_URL, DATA_EXTRA_JS_URL_ES5):
        manager = hass.data.get(key)
        urls += sorted(url for url in getattr(manager, "urls", ()) if isinstance(url, str))
    return urls


async def remote_code(ctx: ScanContext) -> list[Finding]:
    """One finding per address on another site that Home Assistant's pages load code from."""
    hass = ctx.hass
    cover = ctx.cover(CORE_CHANGES)
    own = _own_hosts(hass)
    sources: list[tuple[str, str]] = []
    resources = await async_lovelace_resources(hass)
    if resources is None:
        cover.not_checked += 1
    else:
        # Stylesheets cannot run code; a resource of any other type loads a script.
        sources += [("resource", item["url"]) for item in resources.items if item.get("type") != "css"]
    sources += [("module", url) for url in _module_urls(hass)]
    sources += [("panel", url) for url in _panel_urls(hass)]
    cover.checked += len(sources)
    found: dict[tuple[str, str], Finding] = {}
    for source, url in sources:
        address = remote_address(url, own)
        if address is None or (source, address["url"]) in found:
            continue
        # A dashboard resource is changed in Settings when it is stored there; the rest live in YAML.
        in_settings = source == "resource" and resources is not None and resources.mode == "storage"
        file = urlsplit(address["url"]).path.rstrip("/").rsplit("/", 1)[-1]
        name = f"{address['host']}/{file}" if file else address["host"]
        found[(source, address["url"])] = Finding(
            CORE_CHANGES, PROBLEM, "low" if address["pinned"] else "medium", OBJECT_KIND,
            f"{source}:{address['url']}", name, params={"source": source},
            evidence={"url": address["url"], "host": address["host"]},
            manual="remote_code_resource" if in_settings else "remote_code_yaml")
    return list(found.values())
