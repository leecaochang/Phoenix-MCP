"""Security Checkup: what the installed apps (Supervisor add-ons) are allowed to do.

Reads each app's security settings from the Supervisor through Home Assistant's own client
(``get_supervisor_client``, the path its add-on manager uses): protection mode, the powers the app
asks for, its Supervisor role, AppArmor and the ports it maps onto the host. The Supervisor grants
full hardware access, the Docker API and the host's process namespace only while protection mode is
off, so that is the check that matters most. The Supervisor's own 1 to 8 rating is shown as evidence,
never recomputed. Pwned passwords, deprecated apps, port conflicts and Docker configuration are
Supervisor checks Home Assistant already raises as repairs, and updates are the Updates section, so
none of them is repeated here.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.hassio import is_hassio

from .context import ScanContext
from .findings import Finding
from .fixes import security_fix

_LOGGER = logging.getLogger(__name__)

APPS = "apps"
# The powers the Supervisor grants only while an app's protection mode is off.
_UNPROTECTED_POWERS = ("full_access", "docker_api", "host_pid")
# The Supervisor role that can manage the Supervisor, backups and other apps.
_ADMIN_ROLE = "admin"
# Apps from Home Assistant's own repository.
_CORE_REPOSITORY = "core"
_APPARMOR_OFF = "disable"
# More apps than this are not read in one scan; the rest count as not checked.
MAX_APPS = 100


def supervisor_client(hass: HomeAssistant) -> Any | None:
    """Home Assistant's Supervisor client, or None on an installation without the Supervisor."""
    if not is_hassio(hass) or "hassio" not in hass.config.components:
        return None
    # Local: the client exists only where the Supervisor does, once its integration is loaded.
    from homeassistant.components.hassio import get_supervisor_client
    return get_supervisor_client(hass)


def _value(field: Any) -> str:
    """An enum's value or a plain string, as the Supervisor sends it."""
    return str(getattr(field, "value", field))


def _page(hass: HomeAssistant, slug: str) -> str | None:
    """The app's page in Home Assistant, from the device Home Assistant keeps for it.

    The device's configuration URL follows the running Home Assistant's own routes, which moved
    from ``hassio/addon`` to ``config/app``; it is read rather than guessed.
    """
    device = dr.async_get(hass).async_get_device(identifiers={("hassio", slug)})
    url = device.configuration_url if device is not None else None
    prefix = "homeassistant://"
    return "/" + url[len(prefix):].lstrip("/") if isinstance(url, str) and url.startswith(prefix) else None


def _powers(info: Any) -> list[str]:
    return [power for power in _UNPROTECTED_POWERS if getattr(info, power, False)]


def _host_ports(info: Any) -> list[str]:
    """Container ports the app maps onto the host, as ``host/protocol``."""
    network = getattr(info, "network", None) or {}
    ports = []
    for container, host in network.items():
        if host is not None:
            protocol = str(container).partition("/")[2] or "tcp"
            ports.append(f"{host}/{protocol}")
    return sorted(ports)


def app_findings(hass: HomeAssistant, info: Any, repositories: dict[str, str] | None = None) -> list[Finding]:
    """The findings one app's security settings give; ``repositories`` names the app repositories by slug."""
    slug, name = str(info.slug), str(info.name or info.slug)
    powers = _powers(info)
    repository = str(info.repository)
    evidence: dict[str, Any] = {"repository": (repositories or {}).get(repository) or repository, "app_state": _value(info.state),
                                "rating": info.rating}
    if (page := _page(hass, slug)) is not None:
        evidence["page"] = page
    findings: list[Finding] = []

    def add(problem: str, severity: str, extra: dict[str, Any] | None = None, **kw: Any) -> None:
        findings.append(Finding(APPS, problem, severity, "app", slug, name,
                                evidence={**evidence, **(extra or {})}, **kw))

    if not info.protected:
        fix = {"fix": security_fix("app_protect", slug)}
        if powers:
            add("app_unprotected_powers", "high", {"powers": powers}, **fix)
        else:
            add("app_unprotected", "low", **fix)
    if _value(info.supervisor_role) == _ADMIN_ROLE and repository != _CORE_REPOSITORY:
        add("app_supervisor_admin", "medium", manual="review_app")
    ports = _host_ports(info)
    if ports and not info.ingress and not info.auth_api:
        add("app_open_port", "low", {"ports": ports}, manual="app_port")
    if _value(info.apparmor) == _APPARMOR_OFF:
        add("app_apparmor_off", "low", manual="review_app")
    return findings


async def apps(ctx: ScanContext) -> list[Finding]:
    """Protection mode, Supervisor powers, open ports and AppArmor of every installed app."""
    hass = ctx.hass
    cover = ctx.cover(APPS)
    client = supervisor_client(hass)
    if client is None:
        cover.status, cover.reason = "skipped", "no_apps"
        return []
    try:
        installed = await client.addons.list()
    except Exception:  # an unreachable Supervisor leaves the section unchecked, never failed
        _LOGGER.debug("The Supervisor's app list could not be read", exc_info=True)
        cover.status, cover.reason = "skipped", "no_apps"
        return []
    try:
        repositories = {str(repo.slug): str(repo.name) for repo in await client.store.repositories_list()}
    except Exception:  # names are a courtesy; slugs stand in
        repositories = {}
    findings: list[Finding] = []
    for index, app in enumerate(sorted(installed, key=lambda item: str(item.slug))):
        if index >= MAX_APPS:
            cover.not_checked += 1
            continue
        try:
            info = await client.addons.addon_info(str(app.slug))
        except Exception:  # one unreadable app is not checked; the rest still are
            _LOGGER.debug("App %s could not be read", app.slug, exc_info=True)
            cover.not_checked += 1
            continue
        cover.checked += 1
        findings += app_findings(hass, info, repositories)
    return findings
