"""Security Checkup: who can sign in to Home Assistant, from where, and what changed.

Sign-in reads Home Assistant's own failed sign-in log lines and ban list, its web server's ban
settings, its users and whether administrators have multi-factor authentication, and where each
user's sessions are used from. Access reads long-lived access tokens, users and administrators
added since the last checkup or within the Recorder's window, integrations added lately and recent
restarts. Every read uses Home Assistant's supported interfaces; nothing replaces its code.

These findings name users, sign-in addresses and tokens, so the reviewing model never judges them,
and the Health agent sees them masked unless it runs on a local server.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import ipaddress
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant

from ..log_read import SystemLogUnavailableError, collect_log_entries
from ..recorder_queries import read_events, read_recorder_runs
from ..ws_dispatch import WsDispatchError, async_ws_command
from .context import ScanContext
from .findings import Finding

_LOGGER = logging.getLogger(__name__)

SIGNIN, ACCESS = "signin", "access"
# Failed sign-ins at least this many since Home Assistant started weigh more.
FAILED_MANY = 10
# More administrators than this widens who can change everything.
MANY_ADMINS = 3
# A long-lived access token unused this long is a key nobody needs.
TOKEN_IDLE_DAYS = 90
# How long a user's sign-in place is remembered.
PLACE_KEEP_DAYS = 90
# How far back added integrations, users and restarts are listed.
RECENT_DAYS = 30
RESTART_DAYS = 7
# More starts than this in RESTART_DAYS, or any crash, is worth a look.
RESTARTS_MANY = 7
_NAMES_SHOWN = 20
_BAN_LOGGER = "homeassistant.components.http.ban"
# "Login attempt or request with invalid authentication from host (address)."
_FAILED_RE = re.compile(r"invalid authentication from (\S+) \(([^)\s]+)\)")
_TOKEN_NORMAL = "normal"
_TOKEN_LONG_LIVED = "long_lived_access_token"


def public_address(address: Any) -> bool:
    """Whether an address is on the open internet, not the home network or the machine itself."""
    try:
        parsed = ipaddress.ip_address(str(address))
    except ValueError:
        return False
    return parsed.is_global


def reachable_from_outside(hass: HomeAssistant) -> bool:
    """Whether Home Assistant is set up to be reached from outside the home network."""
    return bool(hass.config.external_url) or "cloud" in hass.config.components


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
            for _host, address in _FAILED_RE.findall(str(message)):
                if address not in addresses:
                    addresses.append(address)
    if not count:
        return None
    outside = any(public_address(address) for address in addresses)
    return Finding(SIGNIN, "signin_failed", "medium" if outside or count >= FAILED_MANY else "low", "system",
                   "failed_signins", "Home Assistant", params={"count": count},
                   evidence={"addresses": addresses[:_NAMES_SHOWN], **({"last_attempt": latest} if latest else {})},
                   manual="check_signins")


async def _bans_off(ctx: ScanContext) -> Finding | None:
    """Home Assistant bans no address for failed sign-ins unless its web server settings say so."""
    try:
        conf = await async_ws_command(ctx.hass, "http/config", {})
    except WsDispatchError:
        return None
    if not isinstance(conf, dict):
        return None
    slot = conf.get("active_config_type")
    active = conf.get("default" if str(slot).startswith("default") else slot) or conf.get("stable")
    if not isinstance(active, dict):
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
    so a user who has only ever signed in at home is reported the first time they sign in from outside."""
    store = ctx.data.health_store
    places = store.signin_places
    learning = not store.signin_learned
    now = ctx.now
    findings: list[Finding] = []
    for user in users:
        known = places.setdefault(user.id, {})
        for token in list(user.refresh_tokens.values()):
            address = getattr(token, "last_used_ip", None)
            if getattr(token, "token_type", None) != _TOKEN_NORMAL or not public_address(address):
                continue
            if address not in known and not learning:
                findings.append(Finding(
                    SIGNIN, "signin_new_place", "medium", "user", f"{user.id}:{address}", user.name or "?",
                    evidence={"address": address, "client": token.client_name or token.client_id or "",
                              "last_used": _iso(token.last_used_at), "signed_in": _iso(token.created_at)},
                    manual="review_sessions"))
            known[str(address)] = now.isoformat()
        cutoff = now - timedelta(days=PLACE_KEEP_DAYS)
        places[user.id] = {address: seen for address, seen in known.items()
                           if (parsed := _parse(seen)) is not None and parsed >= cutoff}
    store.signin_learned = True
    return findings


def _parse(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


async def signin(ctx: ScanContext) -> list[Finding]:
    """Failed sign-ins, bans switched off, administrators without a second factor, many administrators,
    and sessions used from a new public address."""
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
    return findings + _new_places(ctx, users)


# Access and changes ---------------------------------------------------------------------------

def _tokens(ctx: ScanContext, users: list[Any]) -> list[Finding]:
    """Long-lived access tokens nobody used for TOKEN_IDLE_DAYS, and ones last used from outside."""
    findings: list[Finding] = []
    for user in users:
        for token in list(user.refresh_tokens.values()):
            if getattr(token, "token_type", None) != _TOKEN_LONG_LIVED:
                continue
            ctx.cover(ACCESS).checked += 1
            last = token.last_used_at
            idle = (ctx.now - (last or token.created_at)).days
            name = token.client_name or "?"
            evidence = {"user": user.name or "?", "created": _iso(token.created_at), "last_used": _iso(last)}
            if idle >= TOKEN_IDLE_DAYS:
                findings.append(Finding(ACCESS, "token_unused", "low", "token", token.id, name,
                                        params={"days": idle}, evidence=evidence, manual="delete_token"))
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
        except Exception:  # the comparison with the last checkup still stands
            _LOGGER.debug("Recorded user events could not be read", exc_info=True)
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
    store.security_users = current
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
    lines = [f"{entry.title} ({entry.domain}{', custom' if entry.domain in custom else ''}), "
             f"{entry.created_at.date().isoformat()}" for entry in recent[:_NAMES_SHOWN]]
    return Finding(ACCESS, "integrations_added", "medium" if has_custom else "low", "system", "integrations_added",
                   "Home Assistant", params={"count": len(recent), "days": RECENT_DAYS},
                   evidence={"integrations": lines}, manual="review_integrations")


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
    except Exception:  # without the Recorder's runs there is nothing to say
        _LOGGER.debug("Recorder runs could not be read", exc_info=True)
        return None
    crashes = sum(1 for run in runs if run["crashed"])
    if not crashes and len(runs) <= RESTARTS_MANY:
        return None
    return Finding(ACCESS, "restarts", "medium" if crashes else "low", "system", "restarts", "Home Assistant",
                   params={"count": len(runs), "crashes": crashes, "days": RESTART_DAYS},
                   evidence={"restarts": [_iso(_utc(run["start"])) for run in runs[-_NAMES_SHOWN:]],
                             **({"crashed": [_iso(_utc(run["start"])) for run in runs if run["crashed"]][-_NAMES_SHOWN:]}
                                if crashes else {})},
                   manual="open_in_ha")


async def access(ctx: ScanContext) -> list[Finding]:
    """Long-lived tokens, users and administrators added, integrations added lately, and restarts."""
    users = await _users(ctx.hass)
    findings = _tokens(ctx, users) + await _user_changes(ctx, users)
    findings += [finding for finding in (await _integrations_added(ctx), await _restarts(ctx)) if finding is not None]
    return findings


# What the Health agent sees -------------------------------------------------------------------

# Evidence that names a person or an address, masked for a model that does not run at home.
_ADDRESS_KEYS = ("address", "addresses")
_PERSON_KEYS = ("user", "users")


def masked(finding: dict[str, Any]) -> dict[str, Any]:
    """A security finding with its people and addresses replaced by labels, the same label for the
    same value: "user A", "public address 1", "local address"."""
    people: dict[str, str] = {}
    places: dict[str, str] = {}

    def person(name: Any) -> str:
        return people.setdefault(str(name), f"user {chr(ord('A') + len(people) % 26)}")

    def place(address: Any) -> str:
        if not public_address(address):
            return "local address"
        return places.setdefault(str(address), f"public address {len(places) + 1}")

    out = dict(finding)
    if out.get("object_kind") == "user":
        out["name"] = person(out.get("name"))
        out["object_id"] = "user"
    evidence = dict(out.get("evidence") or {})
    for key, value in evidence.items():
        if key in _ADDRESS_KEYS:
            evidence[key] = [place(item) for item in value] if isinstance(value, list) else place(value)
        elif key in _PERSON_KEYS:
            evidence[key] = [person(item) for item in value] if isinstance(value, list) else person(value)
    out["evidence"] = evidence
    return out
