"""Security Checkup: who can sign in to Home Assistant, from where, and what changed.

Sign-in reads Home Assistant's own failed sign-in log lines and ban list, its web server's ban
settings, its users and whether administrators have multi-factor authentication, and where each
user's sessions are used from. Access reads long-lived access tokens, users and administrators
added since the last checkup or within the Recorder's window, integrations added lately and recent
restarts. Exposure reads how Home Assistant can be reached: trusted networks, proxy ranges, webhook
triggers open to the internet, an outside address without encryption, and whether anything outside
watches that it is up, and locks, alarms, doors, cameras and sirens a voice assistant can reach. Secrets reads the YAML files for credentials written in place of a !secret.
Phoenix reads its own access keys and OAuth sign-ins. Every read uses Home Assistant's
supported interfaces; nothing replaces its code.

These findings name users, sign-in addresses and tokens, so the reviewing model never judges them,
and the Health agent sees them masked unless it runs on a local server.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ipaddress
import logging
import os
import re
from typing import Any
from urllib.parse import unquote, urlsplit

from homeassistant.components.frontend import DATA_THEMES
from homeassistant.components.homeassistant.const import DATA_EXPOSED_ENTITIES
from homeassistant.components.lovelace.const import LOVELACE_DATA, ConfigNotFound
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_component import DATA_INSTANCES
from homeassistant.helpers.entityfilter import FILTER_SCHEMA

from ..const import RULE_HIDE
from ..helpers import log_fail_open
from ..log_read import SystemLogUnavailableError, collect_log_entries
from ..recorder_queries import read_events, read_recorder_runs
from ..rules import rules_of
from ..stored_steps import loaded_blueprint, loaded_config
from ..ws_dispatch import WsDispatchError, async_ws_command
from ..yaml_includes import read_all_entries
from .context import ScanContext, last_key_use, writable_by_grant
from .findings import Finding
from .geo import hosting_network, locate
from .host import host_boot
from .fixes import security_fix
from .frontend_code import OBJECT_KIND as FRONTEND_CODE_KIND
from .security_files import WWW_ROOT, ConfigFiles, WwwFiles, local_links, scan_config_files, scan_www

_LOGGER = logging.getLogger(__name__)

SIGNIN, ACCESS, EXPOSURE, SECRETS, PHOENIX = "signin", "access", "exposure", "secrets", "phoenix"
# Failed sign-ins at least this many since Home Assistant started weigh more.
FAILED_MANY = 10
# More administrators than this widens who can change everything.
MANY_ADMINS = 3
# A long-lived access token unused this long is a key nobody needs.
TOKEN_IDLE_DAYS = 90
# How long a user's sign-in place is remembered.
PLACE_KEEP_DAYS = 90
# Where a scan keeps the sign-in places and users it saw until the scan is stored (`record_seen`).
SEEN_KEY = "security_seen"
# Findings about something that happened, reported by the scan that first sees it: a re-check cannot
# tell them gone, since what it compares with already holds them.
EVENT_PROBLEMS = frozenset({"signin_new_place", "user_added", "user_new_admin"})
# How far back added integrations, users and restarts are listed.
RECENT_DAYS = 30
RESTART_DAYS = 7
# More starts than this in RESTART_DAYS, or any crash, is worth a look.
RESTARTS_MANY = 7
# A start this soon after the machine booted is the start that boot brought.
HOST_BOOT_WINDOW = timedelta(minutes=15)
# A Phoenix access key or OAuth sign-in unused this long is access nobody needs.
PHOENIX_IDLE_DAYS = 90
# A trusted proxy range wider than this (IPv4, IPv6 prefix length) trusts much of the network.
PROXY_WIDE_PREFIX = (16, 48)
# What a voice assistant reaching it could open, disarm, watch or sound: whole domains, and covers by device class.
VOICE_SENSITIVE_DOMAINS = frozenset({"lock", "alarm_control_panel", "camera", "siren"})
VOICE_SENSITIVE_COVERS = frozenset({"door", "garage", "gate"})
# Core's exposure settings by assistant, and the name a finding shows; HomeKit keeps its own filter.
_VOICE_ASSISTANTS = (("conversation", "Assist"), ("cloud.alexa", "Alexa"), ("cloud.google_assistant", "Google Assistant"))
# Integrations that watch from outside whether Home Assistant is up.
MONITOR_DOMAINS = frozenset({"uptimerobot", "uptime_kuma", "healthchecks", "healthchecksio"})
_NAMES_SHOWN = 20
# Where a proxy on the Home Assistant host connects from: the Supervisor's add-on network (cloudflared,
# the Tailscale Funnel proxy, NGINX) and the machine itself. A browser or app session last used from
# one of these reached Home Assistant through a proxy that did not pass on the visitor's address.
_PROXY_NETWORKS = (ipaddress.ip_network("172.30.32.0/23"), ipaddress.ip_network("127.0.0.0/8"),
                   ipaddress.ip_network("::1/128"))
PROXY_SESSION_DAYS = 30
_BAN_LOGGER = "homeassistant.components.http.ban"
# "Login attempt or request with invalid authentication from host (address)."
_FAILED_RE = re.compile(r"invalid authentication from (\S+) \(([^)\s]+)\)")
_TOKEN_NORMAL = "normal"
_TOKEN_LONG_LIVED = "long_lived_access_token"
# A screen whose sessions came from a Fully Kiosk tablet's address this recently is still in use.
SCREEN_RECENT_DAYS = 14
# Words a user or companion app device is named with when it is a shared screen on a wall or a stand.
_SCREEN_WORDS = re.compile(r"\b(?:tablet|kiosk|panel|wall|display|dashboard|screen)s?\b", re.IGNORECASE)
# The Mosquitto app checks MQTT logins against Home Assistant's users; these are the addresses it
# answers at. The logins the app and Supervisor make for themselves are no person's account.
_MOSQUITTO_HOSTS = frozenset({"core-mosquitto", "localhost", "127.0.0.1", "::1", "172.30.32.1"})
_APP_LOGINS = frozenset({"homeassistant", "addons"})


def public_address(address: Any) -> bool:
    """Whether an address is on the open internet, not the home network or the machine itself."""
    try:
        parsed = ipaddress.ip_address(str(address))
    except ValueError:
        return False
    return parsed.is_global


def reachable_from_outside(hass: HomeAssistant) -> bool:
    """Whether Home Assistant is set up to be reached from outside the home network.

    An external URL, or Home Assistant Cloud's remote access signed in and turned on. The cloud
    integration being loaded says nothing: default_config loads it without a subscription.
    """
    return bool(hass.config.external_url) or _cloud_remote_on(hass)


def _cloud_remote_on(hass: HomeAssistant) -> bool:
    if "cloud" not in hass.config.components:
        return False
    try:
        # Local: optional component, imported only when it is loaded.
        from homeassistant.components import cloud
    except ImportError:
        return False
    try:
        cloud.async_remote_ui_url(hass)
    except (cloud.CloudNotAvailable, KeyError, AttributeError):
        # Signed out, remote access off, or Cloud still starting.
        return False
    return True


def _utc(value: datetime) -> datetime:
    """The Recorder keeps run times as UTC without a zone."""
    return value if value.tzinfo is not None else value.replace(tzinfo=timezone.utc)


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


async def _users(hass: HomeAssistant) -> list[Any]:
    """People's accounts: active and not made by Home Assistant itself."""
    return [user for user in await hass.auth.async_get_users() if user.is_active and not user.system_generated]


# Sign-in --------------------------------------------------------------------------------------

def _failed_signins(ctx: ScanContext) -> Finding | None:
    """Failed sign-ins since Home Assistant started, with the addresses they came from."""
    try:
        page = collect_log_entries(ctx.hass, "WARNING", None, _BAN_LOGGER, "invalid authentication",
                                   None, None, None, None, 50, None)
    except SystemLogUnavailableError:
        return None
    count, addresses, latest = 0, [], None
    for entry in page.entries:
        count += int(entry.get("occurrences") or 1)
        latest = max(filter(None, (latest, entry.get("latest_occurred"))), default=None)
        for message in entry.get("messages") or []:
            # Only Home Assistant's own words at the start count: the line goes on with the
            # visitor's URL and browser name, which anyone can write.
            found = _FAILED_RE.search(str(message))
            if found and found.group(2) not in addresses:
                addresses.append(found.group(2))
    if not count:
        return None
    outside = any(public_address(address) for address in addresses)
    return Finding(SIGNIN, "signin_failed", "medium" if outside or count >= FAILED_MANY else "low", "system",
                   "failed_signins", "Home Assistant", params={"count": count},
                   evidence={"addresses": addresses[:_NAMES_SHOWN], **({"last_attempt": latest} if latest else {})},
                   manual="check_signins")


async def _http_settings(ctx: ScanContext) -> dict[str, Any] | None:
    """The web server settings Home Assistant runs with, read once per scan; None when unreadable."""
    if "http_settings" in ctx.shared:
        return ctx.shared["http_settings"]
    active: Any = None
    try:
        conf = await async_ws_command(ctx.hass, "http/config", {})
    except WsDispatchError:
        conf = None
    if isinstance(conf, dict):
        slot = conf.get("active_config_type")
        active = conf.get("default" if str(slot).startswith("default") else slot) or conf.get("stable")
    ctx.shared["http_settings"] = active if isinstance(active, dict) else None
    return ctx.shared["http_settings"]


async def _bans_off(ctx: ScanContext) -> Finding | None:
    """Home Assistant bans no address for failed sign-ins unless its web server settings say so."""
    active = await _http_settings(ctx)
    if active is None:  # unreadable
        ctx.could_not_check(SIGNIN)
        return None
    threshold = active.get("login_attempts_threshold", -1)
    enabled = active.get("ip_ban_enabled", True) is not False
    if enabled and isinstance(threshold, int) and threshold > 0:
        return None
    return Finding(SIGNIN, "signin_bans_off", "high" if reachable_from_outside(ctx.hass) else "medium", "system",
                   "http_bans", "Home Assistant",
                   evidence={"login_attempts_threshold": threshold, "ip_ban_enabled": enabled},
                   manual="network_settings")


def _new_places(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """Sessions used from a public address this user never used before; the first checkup only learns,
    so a user who has only ever signed in at home is reported the first time they sign in from outside.

    The places seen are recorded only when the scan is stored (`record_seen`), never here.
    """
    store = ctx.data.health_store
    places = store.signin_places
    learning = not store.signin_learned
    now = ctx.now
    findings: list[Finding] = []
    seen: dict[str, dict[str, str]] = {}
    for user in users:
        known = places.get(user.id, {})
        observed = seen.setdefault(user.id, {})
        for token in list(user.refresh_tokens.values()):
            address = getattr(token, "last_used_ip", None)
            if getattr(token, "token_type", None) != _TOKEN_NORMAL or not public_address(address):
                continue
            if address not in known and address not in observed and not learning:
                findings.append(Finding(
                    SIGNIN, "signin_new_place", "medium", "user", f"{user.id}:{address}", user.name or "?",
                    evidence={"address": address, "client": token.client_name or token.client_id or "",
                              "last_used": _iso(token.last_used_at), "signed_in": _iso(token.created_at)},
                    manual="review_sessions"))
            observed[str(address)] = now.isoformat()
    ctx.shared.setdefault(SEEN_KEY, {})["places"] = seen
    return findings


def record_seen(store: Any, seen: Any, now: datetime) -> None:
    """Record the sign-in places and users a stored scan saw, so later checkups report only what is
    new since. Places unseen for PLACE_KEEP_DAYS are forgotten. Caller holds the store's lock."""
    if not isinstance(seen, dict):
        return
    places = seen.get("places")
    if isinstance(places, dict):
        cutoff = now - timedelta(days=PLACE_KEEP_DAYS)
        # The scan saw every active person's account: places of one removed or deactivated since go.
        for user_id in [user_id for user_id in store.signin_places if user_id not in places]:
            del store.signin_places[user_id]
        for user_id, observed in places.items():
            known = {**store.signin_places.get(user_id, {}), **observed}
            store.signin_places[user_id] = {address: when for address, when in known.items()
                                            if (parsed := _parse(when)) is not None and parsed >= cutoff}
        store.signin_learned = True
    users = seen.get("users")
    if isinstance(users, dict):
        store.security_users = users


def _parse(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _proxy_address(address: Any) -> bool:
    try:
        parsed = ipaddress.ip_address(str(address))
    except ValueError:
        return False
    return any(parsed in network for network in _PROXY_NETWORKS if network.version == parsed.version)


def _hidden_addresses(ctx: ScanContext, users: list[Any]) -> Finding | None:
    """Browser or app sessions arriving through a proxy that hides each visitor's address, so the
    sign-in checks never see where people sign in from (and a ban would lock out the proxy)."""
    since = ctx.now - timedelta(days=PROXY_SESSION_DAYS)
    seen: set[str] = set()
    sessions = 0
    for user in users:
        for token in list(user.refresh_tokens.values()):
            if getattr(token, "token_type", None) != _TOKEN_NORMAL or not token.last_used_at or token.last_used_at < since:
                continue
            if _proxy_address(token.last_used_ip):
                sessions += 1
                seen.add(str(token.last_used_ip))
    if not sessions:
        return None
    return Finding(SIGNIN, "signin_addresses_hidden", "medium" if reachable_from_outside(ctx.hass) else "low",
                   "system", "proxy_sessions", "Home Assistant", params={"count": sessions},
                   evidence={"proxy_addresses": sorted(seen)[:_NAMES_SHOWN]}, manual="forwarded_headers")


def _sign_in_name(user: Any) -> str | None:
    """The user name a person types to sign in with a password, if they have one."""
    for credential in getattr(user, "credentials", None) or []:
        if credential.auth_provider_type == "homeassistant" and isinstance(credential.data.get("username"), str):
            return credential.data["username"]
    return None


def _account_risk(user: Any) -> str | None:
    """A shared login's risk: an administrator's, or one that also signs in from outside the home."""
    if user.is_admin:
        return "admin"
    return None if user.local_only else "remote"


def _screens(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """Wall panels and tablets signed in as an administrator, or as a user who can sign in from outside.

    A screen is a user named for one, a companion app device named for one, or a Fully Kiosk tablet
    whose address recently used one of the user's sessions.
    """
    hass = ctx.hass
    kiosks = {str(entry.data.get("host")): entry.title for entry in hass.config_entries.async_entries("fully_kiosk")
              if entry.data.get("host") and not ctx.excluded_integration(entry.domain)}
    apps = [entry for entry in hass.config_entries.async_entries("mobile_app") if not ctx.excluded_integration(entry.domain)]
    recent = ctx.now - timedelta(days=SCREEN_RECENT_DAYS)
    findings: list[Finding] = []
    for user in users:
        screens: set[str] = set()
        if _SCREEN_WORDS.search(f"{user.name or ''} {_sign_in_name(user) or ''}"):
            screens.add(str(user.name or "?"))
        for token in user.refresh_tokens.values():
            if (getattr(token, "token_type", None) == _TOKEN_NORMAL and token.last_used_ip in kiosks
                    and token.last_used_at is not None and token.last_used_at >= recent):
                screens.add(kiosks[token.last_used_ip])
        for entry in apps:
            device = str(entry.data.get("device_name") or entry.title or "")
            if entry.data.get("user_id") == user.id and _SCREEN_WORDS.search(device):
                screens.add(device)
        if not screens or (risk := _account_risk(user)) is None:
            continue
        findings.append(Finding(SIGNIN, f"signin_screen_{risk}", "medium" if risk == "admin" else "low", "user", user.id,
                                user.name or "?", evidence={"screens": sorted(screens)[:_NAMES_SHOWN]},
                                manual="screen_own_user"))
    return findings


def _mqtt_logins(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """The MQTT integration signing in to the Mosquitto app as a person's Home Assistant account.

    The Mosquitto app accepts any Home Assistant user, so an administrator's password then sits in the
    MQTT integration and in each device set up the same way, and crosses the network unencrypted on
    MQTT's plain port. The integration the Supervisor sets up uses the app's own login and is left out.
    """
    hass = ctx.hass
    if ctx.excluded_integration("mqtt"):
        return []
    by_name = {name.casefold(): user for user in users if (name := _sign_in_name(user))}
    findings: list[Finding] = []
    for entry in hass.config_entries.async_entries("mqtt"):
        username = entry.data.get("username")
        broker = str(entry.data.get("broker") or "").lower()
        if entry.source == "hassio" or not isinstance(username, str) or username.casefold() in _APP_LOGINS:
            continue
        if broker not in _MOSQUITTO_HOSTS and not broker.endswith("mosquitto"):
            continue
        ctx.cover(SIGNIN).checked += 1
        user = by_name.get(username.casefold())
        if user is None or (risk := _account_risk(user)) is None:
            continue
        findings.append(Finding(SIGNIN, f"signin_mqtt_{risk}", "high" if risk == "admin" else "low", "user", user.id,
                                user.name or "?", evidence={"entry": entry.title}, manual="mqtt_own_user"))
    return findings


async def signin(ctx: ScanContext) -> list[Finding]:
    """Failed sign-ins, bans switched off, administrators without a second factor, many administrators,
    sessions used from a new public address, and shared screens or MQTT signing in as a person."""
    hass = ctx.hass
    findings = [finding for finding in (_failed_signins(ctx), await _bans_off(ctx)) if finding is not None]
    users = await _users(hass)
    admins = [user for user in users if user.is_admin]
    ctx.cover(SIGNIN).checked += len(users)
    outside = reachable_from_outside(hass)
    for user in admins:
        if not await hass.auth.async_get_enabled_mfa(user):
            findings.append(Finding(SIGNIN, "signin_admin_no_mfa", "high" if outside else "medium", "user",
                                    user.id, user.name or "?", manual="set_up_mfa"))
    if len(admins) > MANY_ADMINS:
        findings.append(Finding(SIGNIN, "signin_many_admins", "low", "system", "admins", "Home Assistant",
                                params={"count": len(admins)},
                                evidence={"users": sorted(user.name or "?" for user in admins)[:_NAMES_SHOWN]},
                                manual="review_users"))
    findings += _new_places(ctx, users)
    findings += _screens(ctx, users) + _mqtt_logins(ctx, users)
    if (hidden := _hidden_addresses(ctx, users)) is not None:
        findings.append(hidden)
    await _locate(ctx, findings, SIGNIN)
    return findings


# Access and changes ---------------------------------------------------------------------------

def records_token_use(hass: HomeAssistant) -> bool:
    """Whether Core records each use of a long-lived token.

    From Core 2026.12 HTTP and websocket authentication log every use. Before, a long-lived token's
    last use is set once, when it is made, so it says nothing about whether the token is in use.
    """
    return callable(getattr(hass.auth, "async_log_access_token_usage", None))


def _tokens(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """Long-lived access tokens nobody used for TOKEN_IDLE_DAYS, and ones last used from outside.

    Judged only where Core records their use; elsewhere each token is counted as not checked, since
    calling a token in daily use idle would offer to delete it.
    """
    findings: list[Finding] = []
    judged = records_token_use(ctx.hass)
    for user in users:
        for token in list(user.refresh_tokens.values()):
            if getattr(token, "token_type", None) != _TOKEN_LONG_LIVED:
                continue
            if not judged:
                ctx.cover(ACCESS).not_checked += 1
                continue
            ctx.cover(ACCESS).checked += 1
            last = token.last_used_at
            idle = (ctx.now - (last or token.created_at)).days
            name = token.client_name or "?"
            evidence = {"user": user.name or "?", "created": _iso(token.created_at), "last_used": _iso(last)}
            if idle >= TOKEN_IDLE_DAYS:
                # Deleted after an administrator approves; a token unused this long is no session in use.
                findings.append(Finding(ACCESS, "token_unused", "low", "token", token.id, name,
                                        params={"days": idle}, evidence=evidence,
                                        fix=security_fix("delete_token", token.id)))
            elif public_address(token.last_used_ip):
                findings.append(Finding(ACCESS, "token_used_outside", "medium", "token", token.id, name,
                                        evidence={**evidence, "address": token.last_used_ip}, manual="review_token"))
    return findings


async def _user_changes(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """Users added since the last checkup or within the Recorder's window, and new administrators."""
    store = ctx.data.health_store
    before = store.security_users
    current: dict[str, dict[str, Any]] = {user.id: {"name": str(user.name or "?"), "admin": bool(user.is_admin)}
                                          for user in users}
    added_at: dict[str, datetime] = {}
    hass = ctx.hass
    if "recorder" in hass.config.components:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.recorder import get_instance

        try:
            for event in await get_instance(hass).async_add_executor_job(
                    read_events, hass, ["user_added"], ctx.now - timedelta(days=RECENT_DAYS)):
                user_id = event["data"].get("user_id")
                if isinstance(user_id, str):
                    added_at.setdefault(user_id, event["at"])
        except Exception as exc:  # the comparison with the last checkup still stands
            log_fail_open(_LOGGER, "the Security Checkup has no recorded user additions", exc)
    new = (set(current) - set(before)) if before else set()
    findings: list[Finding] = []
    for user_id in sorted((new | set(added_at)) & set(current)):
        user = current[user_id]
        when = added_at.get(user_id)
        findings.append(Finding(
            ACCESS, "user_added", "high" if user["admin"] else "medium", "user", user_id, str(user["name"]),
            params={"admin": user["admin"]}, evidence={"added": _iso(when)} if when else {}, manual="review_users"))
    for user_id, user in current.items():
        if before and user["admin"] and user_id in before and not before[user_id].get("admin"):
            findings.append(Finding(ACCESS, "user_new_admin", "high", "user", user_id, str(user["name"]),
                                    manual="review_users"))
    # Recorded only when the scan is stored (`record_seen`).
    ctx.shared.setdefault(SEEN_KEY, {})["users"] = current
    return findings


async def _integrations_added(ctx: ScanContext) -> Finding | None:
    """Integrations added within RECENT_DAYS; a custom one added lately is the one to look at."""
    # Local: loader is core, imported here to keep this module light.
    from homeassistant.loader import async_get_custom_components

    custom = set(await async_get_custom_components(ctx.hass))
    since = ctx.now - timedelta(days=RECENT_DAYS)
    recent = sorted((entry for entry in ctx.hass.config_entries.async_entries()
                     if entry.created_at >= since and entry.source not in ("ignore", "system")
                     and not ctx.excluded_integration(entry.domain)),
                    key=lambda entry: entry.created_at, reverse=True)
    if not recent:
        return None
    has_custom = any(entry.domain in custom for entry in recent)
    # Records, so the panel shows each date in the reader's own format and says "custom" in their language.
    added = [{"name": entry.title, "domain": entry.domain, "custom": entry.domain in custom, "added": _iso(entry.created_at)}
             for entry in recent[:_NAMES_SHOWN]]
    return Finding(ACCESS, "integrations_added", "medium" if has_custom else "low", "system", "integrations_added",
                   "Home Assistant", params={"count": len(recent), "days": RECENT_DAYS},
                   evidence={"integrations": added}, manual="review_integrations")


async def _restarts(ctx: ScanContext) -> Finding | None:
    """Starts within RESTART_DAYS, crashes marked; many, or any crash, is worth a look."""
    hass = ctx.hass
    if "recorder" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    try:
        runs = await get_instance(hass).async_add_executor_job(
            read_recorder_runs, hass, ctx.now - timedelta(days=RESTART_DAYS))
    except Exception as exc:  # without the Recorder's runs there is nothing to say
        log_fail_open(_LOGGER, "the Security Checkup restart check did not run because Recorder runs could not be read", exc)
        ctx.could_not_check(ACCESS)
        return None
    crashes = sum(1 for run in runs if run["crashed"])
    if not crashes and len(runs) <= RESTARTS_MANY:
        return None
    # A crashed run followed by a start soon after the machine itself booted ended with the machine:
    # a power cut, a watchdog reset or a kernel crash rather than Home Assistant alone. Only the
    # latest boot is known.
    if (boot := await host_boot(ctx)) is not None:
        for before, after in zip(runs, runs[1:]):
            started = _utc(after["start"])
            if before["crashed"] and boot <= started <= boot + HOST_BOOT_WINDOW:
                before["host_restart"] = True
    # The newest runs, and every crash in the period however far back, newest first, each with how it ended:
    # a crash, a clean stop, or still running (no end yet). A crashed run is the one that crashed, so its
    # start is when that run began, not the start after it. The crashes are why the finding is Medium.
    newest = runs[-_NAMES_SHOWN:]
    kept = [run for run in runs[:-_NAMES_SHOWN] if run["crashed"]][-_NAMES_SHOWN:] + newest
    shown = [{"start": _iso(_utc(run["start"])), "end": _iso(_utc(run["end"])) if run["end"] else None,
              "crashed": run["crashed"], **({"host_restart": True} if run.get("host_restart") else {})}
             for run in reversed(kept)]
    return Finding(ACCESS, "restarts", "medium" if crashes else "low", "system", "restarts", "Home Assistant",
                   params={"count": len(runs), "crashes": crashes, "days": RESTART_DAYS},
                   evidence={"runs": shown}, manual="open_in_ha")


async def access(ctx: ScanContext) -> list[Finding]:
    """Long-lived tokens, users and administrators added, integrations added lately, and restarts."""
    users = await _users(ctx.hass)
    findings = _tokens(ctx, users) + await _user_changes(ctx, users)
    findings += [finding for finding in (await _integrations_added(ctx), await _restarts(ctx)) if finding is not None]
    await _locate(ctx, findings, ACCESS)
    return findings


async def _locate(ctx: ScanContext, findings: list[Finding], section: str) -> None:
    """With the outside lookups on, the country and network owner of each public address a finding
    names, looked up at home in DB-IP's databases. Databases that could not be had or read count
    once as not checked in the section's coverage, since a new country then cannot rank High."""
    store = ctx.data.health_store
    if store.settings.sections.get("outside") is not True:
        return
    named = {str(address) for finding in findings
             for address in [finding.evidence.get("address"), *(finding.evidence.get("addresses") or [])]
             if address and public_address(address)}
    # The remembered sign-in places, without the ones this scan reports as new: where people usually are.
    new = {str(finding.evidence.get("address")) for finding in findings if finding.problem == "signin_new_place"}
    seen = ctx.shared.get(SEEN_KEY, {}).get("places", {})
    usual = {address for places in (*store.signin_places.values(), *seen.values()) for address in places} - new
    places = await locate(ctx.hass, store, ctx.now, sorted(named | usual))
    if places is None:
        ctx.cover(section).not_checked += 1
        return
    if not places:
        return
    countries = {places[address].get("country") for address in usual if address in places}
    countries.add(str(ctx.hass.config.country or ""))
    networks = {places[address].get("asn") for address in usual if address in places}
    for finding in findings:
        single = finding.evidence.get("address")
        if single in places:
            finding.evidence["location"] = places[single]
            if finding.problem in _RANKED_BY_PLACE:
                _rank_by_place(finding, places[single], countries, networks)
        listed = [{"address": address, **places[address]} for address in finding.evidence.get("addresses") or []
                  if address in places]
        if listed:
            finding.evidence["locations"] = listed[:_NAMES_SHOWN]


# A sign-in or a token used from somewhere new ranks High when the place itself is unusual. Failed
# sign-ins do not: password guessing comes from data centres everywhere.
_RANKED_BY_PLACE = frozenset({"signin_new_place", "token_used_outside"})


def _rank_by_place(finding: Finding, place: dict[str, Any], countries: set[Any], networks: set[Any]) -> None:
    """High for a country no usual place (nor the home's own) is in, or a data-centre or VPN network
    no usual place uses: a proxy the home always signs in through is usual, so it never flags."""
    unusual = []
    if place.get("country") and place["country"] not in countries:
        unusual.append("new_country")
    if hosting_network(place.get("network")) and place.get("asn") not in networks:
        unusual.append("data_centre")
    if unusual:
        finding.evidence["unusual"] = unusual
        finding.severity = "high"


# Exposure -------------------------------------------------------------------------------------

def _network(value: Any) -> ipaddress.IPv4Network | ipaddress.IPv6Network | None:
    try:
        return ipaddress.ip_network(str(value), strict=False)
    except ValueError:
        return None


def _has_public(network: ipaddress.IPv4Network | ipaddress.IPv6Network) -> bool:
    """Whether a range takes in addresses on the open internet."""
    return network.prefixlen < 8 or network.network_address.is_global or network.broadcast_address.is_global


def _trusted_networks(ctx: ScanContext) -> list[Finding]:
    """Trusted networks sign people in without a password; a public range or skipping the user
    choice widens that."""
    findings: list[Finding] = []
    for provider in ctx.hass.auth.auth_providers:
        if provider.type != "trusted_networks":
            continue
        networks = [net for net in (_network(item) for item in getattr(provider, "trusted_networks", [])) if net]
        bypass = bool(provider.config.get("allow_bypass_login", False))
        public = any(_has_public(net) for net in networks)
        ctx.cover(EXPOSURE).checked += 1
        findings.append(Finding(
            EXPOSURE, "exposure_trusted_networks", "high" if public else "medium" if bypass else "low", "system",
            f"trusted_networks:{provider.id or ''}", "Home Assistant",
            evidence={"networks": [str(net) for net in networks][:_NAMES_SHOWN], "allow_bypass_login": bypass},
            manual="yaml_edit"))
    return findings


async def _wide_proxies(ctx: ScanContext) -> Finding | None:
    """A trusted proxy range that takes in the internet, or much of the network, lets any address in
    it claim to be any other."""
    active = await _http_settings(ctx)
    if active is None:  # unreadable
        ctx.could_not_check(EXPOSURE)
        return None
    if not active.get("use_x_forwarded_for"):
        return None
    proxies = [net for net in (_network(item) for item in active.get("trusted_proxies") or []) if net]
    public = [net for net in proxies if _has_public(net)]
    wide = [net for net in proxies if net.prefixlen < PROXY_WIDE_PREFIX[net.version == 6]]
    if not public and not wide:
        return None
    return Finding(EXPOSURE, "exposure_wide_proxies", "high" if public else "low", "system", "http_proxies",
                   "Home Assistant", evidence={"proxies": [str(net) for net in (public or wide)][:_NAMES_SHOWN]},
                   manual="limit_proxies")


async def _open_webhooks(ctx: ScanContext) -> list[Finding]:
    """Automations whose webhook trigger answers callers from the internet, not only the home."""
    hass = ctx.hass
    configs: list[tuple[Any, Any]] = []
    unloaded = []
    for state in ctx.states("automation"):
        if state.state == "off":
            continue
        # What Home Assistant runs, a blueprint's triggers and an automation with no ID included.
        if (config := loaded_config(hass, state.entity_id)) is not None:
            configs.append((state, config))
        else:
            unloaded.append(state)
    if unloaded:
        try:
            found = await hass.async_add_executor_job(read_all_entries, hass.config.config_dir, "automation")
        except Exception as exc:  # the rest was read; these are not checked
            log_fail_open(_LOGGER, "the Security Checkup open webhook check left out automations whose files could not be read", exc)
            ctx.could_not_check(EXPOSURE, len(unloaded))
        else:
            stored = {str(item["id"]): item for item in (found.entries if isinstance(found.entries, list) else [])
                      if isinstance(item, dict) and item.get("id") is not None}
            for state in unloaded:
                config = stored.get(str(state.attributes.get("id")))
                if config is None or "use_blueprint" in config:
                    ctx.could_not_check(EXPOSURE)
                else:
                    configs.append((state, config))
    outside = reachable_from_outside(hass)
    findings: list[Finding] = []
    for state, config in configs:
        raw = config.get("triggers", config.get("trigger")) or []
        triggers = [item for item in (raw if isinstance(raw, list) else [raw]) if isinstance(item, dict)]
        ctx.cover(EXPOSURE).checked += 1
        if any(item.get("trigger", item.get("platform")) == "webhook" and item.get("local_only") is False
               for item in triggers):
            # The webhook ID is the credential that runs it, so it stays out of the finding. Phoenix
            # changes automations Home Assistant's editor keeps, and hand-written ones the edition
            # admits for the grant; the rest are manual.
            automation_id = str(state.attributes.get("id") or "")
            # A blueprint's trigger is not the automation's own text, and one without an ID has no editor.
            editable = bool(automation_id) and loaded_blueprint(hass, state.entity_id) is None and await writable_by_grant(
                ctx, "automation", automation_id)
            hooks = [str(item["webhook_id"]) for item in triggers
                     if item.get("trigger", item.get("platform")) == "webhook" and item.get("webhook_id") is not None]
            findings.append(Finding(
                EXPOSURE, "exposure_webhook_open", "medium" if outside else "low",
                "automation" if automation_id else "entity", automation_id or state.entity_id,
                str(state.attributes.get("friendly_name") or state.entity_id),
                # The ID, for the administrator's panel only.
                panel={"evidence": {"webhook_ids": hooks}} if hooks else {},
                **({"fix": {"kind": "webhook_local_only", "tool": "edit_automation", "target": automation_id}}
                   if editable else {"manual": "webhook_local_only"})))
    return findings


def _plain_http(ctx: ScanContext) -> Finding | None:
    """An outside address on plain HTTP sends passwords and tokens unencrypted across the internet."""
    url = ctx.hass.config.external_url or ""
    parts = urlsplit(url)
    if parts.scheme != "http" or not parts.hostname:
        return None
    host = parts.hostname
    try:
        local = not ipaddress.ip_address(host).is_global
    except ValueError:
        local = host.endswith((".local", ".lan", ".home.arpa", ".internal")) or "." not in host
    if local:
        return None
    return Finding(EXPOSURE, "exposure_plain_http", "high", "system", "external_url", "Home Assistant",
                   evidence={"url": f"{parts.scheme}://{host}"}, manual="use_https")


async def _config_files(ctx: ScanContext) -> ConfigFiles:
    """The configuration files read once per scan, for both secrets and monitor mentions."""
    if "config_files" not in ctx.shared:
        ctx.shared["config_files"] = await ctx.hass.async_add_executor_job(
            scan_config_files, ctx.hass.config.config_dir)
    return ctx.shared["config_files"]


async def _no_monitor(ctx: ScanContext) -> Finding | None:
    """Nothing outside the home notices when Home Assistant stops: no monitoring integration and no
    configuration that reports to a monitoring service."""
    if any(entry.domain in MONITOR_DOMAINS for entry in ctx.hass.config_entries.async_entries()):
        return None
    if (await _config_files(ctx)).monitor:
        return None
    return Finding(EXPOSURE, "exposure_no_monitor", "low", "system", "uptime_monitor", "Home Assistant",
                   manual="set_up_monitor")


# A /local/ link that a template fills in when it runs: Jinja, a JavaScript template, or a quoted
# start (in single, double or back quotes) that a template joins the rest onto, as in
# '/local/icons/' ~ kind. A query or fragment joined onto a whole link, as in
# '/local/door.png' ~ '?v=' ~ version, builds nothing: that link names its file. Read up to the first
# space, quote, ? or #, so a template elsewhere in the same text is not taken for part of the link.
_BUILT_LINK = re.compile(r"""/local/([^\s'"`?#]*?)(?:\{\{|\{%|\$\{|['"`]\s*[~+](?!\s*['"`][?#]))""")
# Only automations and scripts keep the configuration they were made from.
_CONFIGURED_DOMAINS = ("automation", "script")


def _www_paths(config_dir: str) -> re.Pattern[str]:
    """How a path on disk into the www folder starts: through the configuration folder, as named and with
    links followed, or from that folder (``www/``, ``./www/``). Executor only: it looks at the disk.

    Never inside a longer path, such as /media/www/.
    """
    roots = {config_dir.rstrip("/"), os.path.realpath(config_dir)}
    return re.compile(rf"(?<![\w.%/-])(?:(?:{'|'.join(re.escape(root) for root in sorted(roots))})/+|(?:\./+)?)www/+")


def _collect_local(node: Any, found: set[str], www: re.Pattern[str]) -> None:
    """Every text in ``node`` that mentions /local/, a path on disk into www written as its link.

    Custom cards keep pictures under any key, so every string counts, not a list of known keys. A path
    is how a Local File camera names its picture and an automation the snapshot it saves.
    """
    if isinstance(node, str):
        if "www/" in node:
            node = www.sub("/local/", node)
        if "/local/" in node:
            found.add(node)
    elif isinstance(node, dict):
        for value in node.values():
            _collect_local(value, found, www)
    elif isinstance(node, (list, tuple, set)):
        for value in node:
            _collect_local(value, found, www)


async def _local_link_texts(hass: HomeAssistant) -> tuple[set[str], set[str]] | None:
    """What dashboards and themes say about /local/ or the www folder, and what states, automations,
    scripts and config entries say about it.

    None when a dashboard can't be read: without its links, files it shows would be reported.
    """
    found: set[str] = set()
    www = await hass.async_add_executor_job(_www_paths, hass.config.config_dir)
    data = hass.data.get(LOVELACE_DATA)
    dashboards = dict(data.dashboards) if data is not None else {}
    for key, dashboard in dashboards.items():
        if key is None and "lovelace" in dashboards:
            continue  # the old default dashboard, which nobody can open any more
        try:
            config = await dashboard.async_load(False)
        except ConfigNotFound:
            continue  # generated on the fly, so it links to nothing in www
        except HomeAssistantError:
            return None
        _collect_local(config, found, www)
    _collect_local(hass.data.get(DATA_THEMES, {}), found, www)
    other: set[str] = set()
    for state in hass.states.async_all():
        _collect_local(state.state, other, www)
        _collect_local(dict(state.attributes), other, www)
    for domain in _CONFIGURED_DOMAINS:
        if component := hass.data.get(DATA_INSTANCES, {}).get(domain):
            for entity in list(component.entities):
                _collect_local(getattr(entity, "raw_config", None), other, www)
    for entry in hass.config_entries.async_entries():
        _collect_local(dict(entry.data), other, www)
        _collect_local(dict(entry.options), other, www)
    return found, other


def _built_folders(texts: set[str]) -> set[str] | None:
    """The www folders that template-built links point into, or None when one builds the folder
    itself or a file straight in www, so any file may be the one."""
    folders: set[str] = set()
    for text in texts:
        for match in _BUILT_LINK.finditer(text):
            folder, slash, _ = match[1].partition("/")
            if not slash:
                return None
            folders.add(unquote(folder))
    return folders


async def _www_scan(ctx: ScanContext) -> tuple[WwwFiles, bool]:
    """The www walk, and whether it judged unused files: not when a link text is unreadable or a
    template builds the folder itself."""
    links: str | None = None
    shown: str | None = None
    folders: set[str] = set()
    read = await _local_link_texts(ctx.hass)
    texts = read[0] | read[1] if read is not None else None
    built = _built_folders(texts) if texts is not None else None
    if read is not None and texts is not None and built is not None:
        links, shown, folders = local_links(texts), local_links(read[0]), built
    found: WwwFiles = await ctx.hass.async_add_executor_job(scan_www, ctx.hass.config.config_dir, links, folders, shown)
    return found, links is not None


async def _www_files(ctx: ScanContext) -> list[Finding]:
    """Configuration, databases, backups, logs, keys or credentials in the www folder, which Home
    Assistant serves at /local/ to anyone who can reach it, signed in or not, and by folder the
    files there that nothing links to."""
    found, judged = await _www_scan(ctx)
    cover = ctx.cover(EXPOSURE)
    cover.checked += found.checked
    cover.not_checked += found.not_checked
    outside = reachable_from_outside(ctx.hass)
    findings: list[Finding] = []
    if found.total:
        findings.append(Finding(EXPOSURE, "exposure_www_files", "high" if outside else "medium", "file", "www", "www",
                                params={"count": found.total}, evidence={"files": found.files},
                                manual="move_www_files"))
    if judged:
        for folder, unused in sorted(found.unused.items()):
            address = "/local/" if folder == WWW_ROOT else f"/local/{folder}/"
            # Keyed to the folder: an integration that keeps adding files is the same finding.
            findings.append(Finding(EXPOSURE, "exposure_www_unused", "medium" if outside else "low", "file",
                                    f"www:{folder}", address, params={"file_count": unused.count},
                                    evidence={"files": unused.first}, manual="move_unused_www_files"))
        for folder, used in sorted(found.not_shown.items()):
            address = "/local/" if folder == WWW_ROOT else f"/local/{folder}/"
            # Something needs these, so they stay; still, anyone can download them.
            findings.append(Finding(EXPOSURE, "exposure_www_not_shown", "low", "file",
                                    f"www-used:{folder}", address, params={"file_count": used.count},
                                    evidence={"files": used.first}, manual="move_used_www_files"))
    return findings


def _cloud_assistants(hass: HomeAssistant) -> set[str]:
    """The Home Assistant Cloud assistants turned on: Alexa and Google Assistant reach nothing while
    Cloud is signed out or the assistant is off, whatever their exposure settings say."""
    if "cloud" not in hass.config.components:
        return set()
    try:
        # Local: optional component, imported only when it is loaded.
        from homeassistant.components.cloud import async_active_subscription
        from homeassistant.components.cloud.const import DATA_CLOUD
    except ImportError:
        return set()
    if not async_active_subscription(hass):
        return set()
    # HA-COUPLING POINT: Cloud's preferences have no public reader; the panel's switches set these two.
    prefs = hass.data[DATA_CLOUD].client.prefs
    return {key for key, on in (("cloud.alexa", prefs.alexa_enabled), ("cloud.google_assistant", prefs.google_enabled)) if on}


def _homekit_filters(ctx: ScanContext) -> list[Any] | None:
    """Each running HomeKit bridge or accessory's entity filter; None when one cannot be read."""
    filters = []
    for entry in ctx.hass.config_entries.async_entries("homekit"):
        if entry.state is not ConfigEntryState.LOADED:
            continue
        try:
            filters.append(FILTER_SCHEMA(entry.options.get("filter", {})))
        except Exception as exc:  # Core accepted the options; the other assistants are still checked
            log_fail_open(_LOGGER, "the Security Checkup could not read a HomeKit filter", exc)
            return None
    return filters


def _homekit_includes(ctx: ScanContext, filters: list[Any], entity_id: str) -> bool:
    """Whether a HomeKit filter takes the entity in. As ``HomeKit.async_configure_accessories`` does, an
    entity category or hidden entity counts only when the filter names it."""
    entry = ctx.entry(entity_id)
    quiet = entry is not None and (entry.entity_category is not None or entry.hidden_by is not None)
    return any(item.get_filter()(entity_id) and (not quiet or item.explicitly_included(entity_id)) for item in filters)


def _voice_sensitive(state: Any) -> bool:
    return state.domain in VOICE_SENSITIVE_DOMAINS or (
        state.domain == "cover" and state.attributes.get("device_class") in VOICE_SENSITIVE_COVERS)


def _voice_exposure(ctx: ScanContext) -> list[Finding]:
    """Locks, alarm panels, doors, garage doors, gates, cameras and sirens each voice assistant can reach.

    One finding an entity, naming the assistants, as a hint: an owner who means it ignores it. An entity a
    guardrail hides is the administrator's alone. Read-only: the getter stores no default, as Core's
    ``async_should_expose`` would.
    """
    hass = ctx.hass
    exposed = hass.data.get(DATA_EXPOSED_ENTITIES)
    cloud = _cloud_assistants(hass)
    assistants = [(key, name) for key, name in _VOICE_ASSISTANTS
                  if key in cloud or (key == "conversation" and "conversation" in hass.config.components)]
    if exposed is None and assistants:
        ctx.could_not_check(EXPOSURE)
        assistants = []
    homekit = _homekit_filters(ctx)
    if homekit is None:
        ctx.could_not_check(EXPOSURE)
        homekit = []
    if not assistants and not homekit:
        return []
    candidates = [(state, False) for state in ctx.states() if _voice_sensitive(state)]
    candidates += [(state, True) for state in ctx.prohibited_states() if _voice_sensitive(state)]
    findings: list[Finding] = []
    for state, hidden in candidates:
        entity_id = state.entity_id
        ctx.cover(EXPOSURE).checked += 1
        reach = [name for key, name in assistants if exposed is not None and exposed.async_get_should_expose(key, entity_id)]
        if homekit and _homekit_includes(ctx, homekit, entity_id):
            reach.append("HomeKit")
        if reach:
            findings.append(Finding(
                EXPOSURE, "exposure_voice_sensitive", "low", "entity", entity_id,
                str(state.attributes.get("friendly_name") or entity_id), area=ctx.area_name(entity_id),
                # The assistants are the problem: one more wakes an ignore that waits for a change.
                params={"assistants": reach}, evidence={"assistants": reach}, manual="review_voice_exposure",
                agent_hidden=hidden))
    return findings


async def exposure(ctx: ScanContext) -> list[Finding]:
    """Trusted networks, wide proxy ranges, webhooks open to the internet, an unencrypted outside
    address, files anyone can download from the www folder, no outside uptime monitor, and sensitive
    entities a voice assistant can reach."""
    findings = _trusted_networks(ctx) + await _open_webhooks(ctx) + _voice_exposure(ctx)
    for finding in (await _wide_proxies(ctx), _plain_http(ctx), await _no_monitor(ctx)):
        if finding is not None:
            findings.append(finding)
    return findings + await _www_files(ctx)


# Secrets in files -----------------------------------------------------------------------------

async def secrets(ctx: ScanContext) -> list[Finding]:
    """Credentials written into YAML files instead of secrets.yaml, by file, with line numbers and the
    key name, never the value."""
    files = await _config_files(ctx)
    cover = ctx.cover(SECRETS)
    cover.checked += files.checked
    cover.not_checked += files.not_checked
    findings: list[Finding] = []
    for spots in files.secrets:
        # The lines with their values go only to the administrator's panel; the agent reads the line
        # numbers and key names, and the review model reads no security finding.
        if spots.keys:
            findings.append(Finding(SECRETS, "secret_in_yaml", "medium", "file", spots.path, spots.path,
                                    params={"count": spots.key_total}, evidence={"lines": spots.keys},
                                    manual="use_secrets", panel={"evidence": {"lines": spots.key_lines}}))
        if spots.urls:
            findings.append(Finding(SECRETS, "secret_in_url", "medium", "file", f"{spots.path}:url", spots.path,
                                    params={"count": spots.url_total}, evidence={"lines": spots.urls},
                                    manual="use_secrets", panel={"evidence": {"lines": spots.url_lines}}))
        if spots.comments:
            # Commented out, the value is still in plain text, in every backup, and it stops Phoenix
            # keeping the recovery copy an edit of this file needs.
            findings.append(Finding(SECRETS, "secret_in_comment", "medium", "file", f"{spots.path}:comment", spots.path,
                                    params={"count": spots.comment_total}, evidence={"lines": spots.comments},
                                    manual="remove_secret_comment", panel={"evidence": {"lines": spots.comment_lines}}))
    return findings


# Phoenix --------------------------------------------------------------------------------------

def _surface_keys(data: Any) -> set[str]:
    """The keys Assist, the voice agent and AI Task use: revoking one turns that surface off."""
    settings = data.store.get_settings()
    return {settings.assist_bound_access_key_id, settings.voice_agent_access_key_id,
            settings.ai_task_access_key_id, settings.ai_task_decisions_access_key_id,
            settings.ai_image_access_key_id} - {None}


def _idle_days(ctx: ScanContext, last: datetime | None, created: datetime) -> int:
    return (ctx.now - (last or created)).days


def _unmatched_guardrails(ctx: ScanContext) -> list[Finding]:
    """Guardrails that restrict an entity, device or area Home Assistant no longer has, so nothing.

    Something added again under another id is not covered by its old guardrail, which no other check
    says. A hidden item's name stays from the agent even once it is gone.
    """
    rules = rules_of(ctx.hass)
    if rules is None or rules.unreadable is not None:
        return []
    ctx.cover(PHOENIX).checked += 1
    return [Finding(PHOENIX, "phoenix_guardrail_unmatched", "medium", "guardrail", f"{level}:{key}", key,
                    manual="phoenix_guardrail_check", agent_hidden=mode == RULE_HIDE)
            for level, key, mode in rules.unmatched(ctx.hass)]


async def phoenix(ctx: ScanContext) -> list[Finding]:
    """Phoenix's own access: keys nobody used lately, pass-through keys that never expire, OAuth
    sign-ins nobody used lately, and guardrails on things that are gone."""
    data = ctx.data
    findings = _unmatched_guardrails(ctx)
    for key in data.store.list_access_keys():
        if not key.is_valid():
            continue
        ctx.cover(PHOENIX).checked += 1
        used = last_key_use(data, key)
        evidence = {"created": _iso(key.created_at), "last_used": _iso(used)}
        idle = _idle_days(ctx, used, key.created_at)
        if idle >= PHOENIX_IDLE_DAYS:
            # Revoked after an administrator approves, unless Assist, voice or AI Task uses it.
            surface = key.id in _surface_keys(data)
            findings.append(Finding(PHOENIX, "phoenix_key_unused", "low", "access_key", key.id, key.name,
                                    params={"days": idle}, evidence=evidence,
                                    **({"manual": "phoenix_key_revoke"} if surface
                                       else {"fix": security_fix("revoke_key", key.id)})))
        if key.pass_through and key.expires_at is None:
            # When the key was made says nothing about the fix, which is a new key with an expiry date.
            findings.append(Finding(PHOENIX, "phoenix_passthrough_forever", "medium", "access_key", f"{key.id}:expiry",
                                    key.name, evidence={"last_used": evidence["last_used"]} if evidence["last_used"] else {},
                                    manual="phoenix_key_expiry"))
        for grant in data.oauth_grants.list_for_key(key.id):
            if not grant.is_live(key):
                continue
            idle = _idle_days(ctx, grant.last_used_at, grant.created_at)
            if idle >= PHOENIX_IDLE_DAYS:
                findings.append(Finding(
                    PHOENIX, "phoenix_oauth_unused", "low", "oauth_grant", grant.id, grant.client_name or "?",
                    params={"days": idle},
                    evidence={"key": key.name, "host": grant.redirect_host, "created": _iso(grant.created_at),
                              "last_used": _iso(grant.last_used_at)},
                    fix=security_fix("revoke_oauth", grant.id)))
    return findings


# What the Health agent sees -------------------------------------------------------------------

# Evidence that names a person or an address, masked for a model that does not run at home.
_ADDRESS_KEYS = ("address", "addresses", "proxy_addresses")
# Findings named by something a person chose: a long-lived token's name, a Phoenix key's name. The
# name can be a person's ("Anna's laptop"), so a cloud model reads a label in its place.
_LABELLED_KINDS = {"token": "token", "access_key": "key", "automation": "automation", "entity": "automation"}
_LOCAL_SUFFIXES = (".local", ".lan", ".home", ".internal", ".home.arpa")
_PERSON_KEYS = ("user", "users")
_RANGE_KEYS = ("networks", "proxies")
# Evidence a cloud model reads as it is: times, counts, switches, fixed words, the country and network
# of a public address, files and lines in the configuration folder, and what an app, an integration's
# code or a store says about itself. Every other key is left out of the model's copy unless masked
# below, so evidence added later stays at home until it is listed here.
_PLAIN_EVIDENCE = frozenset({
    "last_attempt", "login_attempts_threshold", "ip_ban_enabled", "created", "last_used", "signed_in", "added",
    "runs", "location", "unusual", "allow_bypass_login", "files", "lines",
    "repository", "app_state", "rating", "page", "powers", "ports",
    "documentation", "version", "update_available", "codeowners", "built_in", "shares_code_owner",
    "config_entries", "commands", "middlewares", "providers", "patched",
    "reason", "removal_record", "alert", "description",
})


def _home_host(value: Any) -> bool:
    """Whether a host is on the home network, where it names a machine; a public domain is not."""
    name = str(value or "").lower()
    try:
        ipaddress.ip_address(name.strip("[]"))
    except ValueError:
        return "." not in name or name.endswith(_LOCAL_SUFFIXES)
    return not public_address(name.strip("[]"))


def masked(finding: dict[str, Any]) -> dict[str, Any]:
    """A security finding with its people, addresses, ranges and the names people chose replaced by
    labels, the same label for the same value ("user A", "public address 1", "local range",
    "screen 1"), and any evidence key neither listed as plain nor masked here left out."""
    people: dict[str, str] = {}
    places: dict[str, str] = {}

    def person(name: Any) -> str:
        return people.setdefault(str(name), f"user {chr(ord('A') + len(people) % 26)}")

    ranges: dict[str, str] = {}

    def span(value: Any) -> str:
        network = _network(value)
        if network is None or not _has_public(network):
            return "local range"
        return ranges.setdefault(str(value), f"public range {len(ranges) + 1}")

    def place(address: Any) -> str:
        if not public_address(address):
            return "local address"
        return places.setdefault(str(address), f"public address {len(places) + 1}")

    labels: dict[str, dict[str, str]] = {}

    def label(kind: str, name: Any) -> str:
        seen = labels.setdefault(kind, {})
        return seen.setdefault(str(name), f"{kind} {len(seen) + 1}")

    out = dict(finding)
    kind = out.get("object_kind")
    if kind == "user":
        out["name"] = person(out.get("name"))
        out["object_id"] = "user"
    elif kind in _LABELLED_KINDS:
        out["name"] = label(_LABELLED_KINDS[kind], out.get("name"))
        if kind in ("automation", "entity"):
            # An automation's ID can be words someone chose, as its name is.
            out["object_id"] = out["name"]
    elif kind == FRONTEND_CODE_KIND and _home_host((out.get("evidence") or {}).get("host")):
        # Code loaded from a machine in the home: its address is in the name and the ID too.
        out["name"], out["object_id"] = "local code", "local code"
    evidence: dict[str, Any] = {}
    for key, value in (out.get("evidence") or {}).items():
        if key in _ADDRESS_KEYS:
            evidence[key] = [place(item) for item in value] if isinstance(value, list) else place(value)
        elif key in _PERSON_KEYS:
            evidence[key] = [person(item) for item in value] if isinstance(value, list) else person(value)
        elif key in _RANGE_KEYS and isinstance(value, list):
            evidence[key] = [span(item) for item in value]
        elif key == "locations" and isinstance(value, list):
            # Country and network stay; the address beside them is masked like any other.
            evidence[key] = [{**item, "address": place(item.get("address"))} if isinstance(item, dict) else item
                             for item in value]
        elif key == "url":
            # The outside address names the home; remote frontend code is on someone else's server.
            evidence[key] = "outside address" if kind != FRONTEND_CODE_KIND else (
                "local address" if _home_host((finding.get("evidence") or {}).get("host")) else value)
        elif key == "key":
            # The Phoenix key an OAuth sign-in uses, named by whoever created it.
            evidence[key] = label("key", value)
        elif key == "host":
            evidence[key] = "local host" if _home_host(value) else value
        elif key == "screens" and isinstance(value, list):
            # A wall panel or phone is named for its room or its owner.
            evidence[key] = [label("screen", item) for item in value]
        elif key == "entry":
            evidence[key] = label("entry", value)
        elif key == "integrations" and isinstance(value, list):
            # An entry's title can be a person's or a device's; its integration says what it is.
            evidence[key] = [{**item, "name": label("entry", item.get("name"))} if isinstance(item, dict)
                             else label("entry", item) for item in value]
        elif key in _PLAIN_EVIDENCE:
            evidence[key] = value
    out["evidence"] = evidence
    return out
