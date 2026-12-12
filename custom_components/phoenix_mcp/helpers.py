"""Shared helpers used by multiple Phoenix MCP views."""

from __future__ import annotations

import asyncio
from datetime import datetime
from functools import partial
import hashlib
import hmac
import json
import logging
import secrets
import time
from typing import TYPE_CHECKING, Any

from aiohttp import web
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.network import get_url
from homeassistant.util.dt import get_default_time_zone, utcnow

from .access_key_store import is_health
from .catalog_text import notification_text
from .const import APPROVAL_REASON_LEFT_OUT_OF_PLAN, DOMAIN_SERVICE_HINTS, SENSOR_WRITE_DEBOUNCE_SECONDS
from .policy_engine import RelativeTimeError, parse_relative_time
from .request_authority import dispatch_request_id
from .time_text import parse_datetime

if TYPE_CHECKING:
    import voluptuous as vol
    from homeassistant.exceptions import ServiceValidationError

    # Type-only: helpers reaches the audit log through data.audit and never
    # imports the module at runtime. Annotations are lazy here, so this cannot
    # introduce a cycle.
    from .audit import Outcome
    from .data import PhoenixData
    from .access_key_store import AccessKeyRecord

_LOGGER = logging.getLogger(__name__)


def asks_for_modification(status: str | None, reason: str | None) -> bool:
    """Whether a decision asks the agent to change its request: a rejection with the operator's own words."""
    return status == "rejected" and bool(reason) and reason != APPROVAL_REASON_LEFT_OUT_OF_PLAN


def build_error_response(code: str, message: str, status: int, request_id: str) -> web.Response:
    """Return a JSON error response with an X-Phoenix-Request-ID header."""
    body: dict[str, Any] = {"error": code, "message": message}
    return web.Response(
        status=status,
        content_type="application/json",
        text=json.dumps(body),
        headers={"X-Phoenix-Request-ID": request_id},
    )


def service_not_found_hint(domain: str, service: str) -> tuple[str, list[str]] | None:
    """Return (message, suggestions) for a ServiceNotFound on a known core actuator domain.

    None off DOMAIN_SERVICE_HINTS, keeping the generic "Forbidden.". Safe only in that
    post-authorization catch; the rationale sits at the constant.
    """
    services = DOMAIN_SERVICE_HINTS.get(domain)
    if not services:
        return None
    valid = list(services)
    message = (
        f"No service {domain}.{service}. Valid {domain} services include: "
        f"{', '.join(valid)}."
    )
    return message, valid


async def read_bounded_body(stream: Any, limit: int, timeout: float) -> bytes:
    """Read ``stream`` to its end, stopping once more than ``limit`` bytes arrived.

    Returns at most ``limit + 1`` bytes, so an oversized body shows by its length. Raises
    TimeoutError when the whole read outlasts ``timeout`` seconds, and whatever the stream
    raises. aiohttp's ``read(n)`` returns as soon as any data is buffered, hence the loop.
    """
    chunks: list[bytes] = []
    total = 0
    async with asyncio.timeout(timeout):
        while total <= limit:
            chunk = await stream.read(limit - total + 1)
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            at_eof = getattr(stream, "at_eof", None)
            if callable(at_eof) and at_eof():
                break
    return b"".join(chunks)


def get_client_ip(request: web.Request) -> str:
    """Return the remote IP address, or an empty string if unavailable."""
    return request.remote or ""


def log_request(
    data: PhoenixData,
    access_key: AccessKeyRecord,
    *,
    request_id: str,
    method: str,
    resource: str,
    outcome: Outcome,
    client_ip: str,
    payload: dict | None = None,
    mesa_advisory: bool = False,
    stale_tools_advisory: bool = False,
    oauth_app: dict[str, str] | None = None,
    uncertain: bool = False,
) -> None:
    """Record an audit entry and update in-memory access key counters.

    ``uncertain`` marks a write that may have run, whose row is never folded. A key's request
    never names an ``approval/`` method: those rows go to the approval trail, which only the
    approval code writes, through ``AuditLog.record``.
    """
    if method.startswith("approval/"):
        method = "unknown"
    # Attribute the request to the access key's active settings preset, when one is
    # set. getattr-guarded for partial key objects.
    preset_name: str | None = None
    active_preset_id = getattr(access_key, "active_preset_id", None)
    if active_preset_id:
        preset_name = next(
            (p.name for p in getattr(access_key, "presets", []) if p.id == active_preset_id),
            None,
        )
    data.audit.record(
        request_id=request_id,
        access_key_id=access_key.id,
        access_key_name=access_key.name,
        method=method,
        resource=resource,
        outcome=outcome,
        client_ip=client_ip,
        settings=data.store.get_settings(),
        pass_through=access_key.pass_through,
        payload=payload,
        mesa_advisory=mesa_advisory,
        preset=preset_name,
        stale_tools_advisory=stale_tools_advisory,
        oauth_app=oauth_app,
        uncertain=uncertain,
        # A Health grant acts for the administrator who started it, so its rows name them.
        ha_user_id=access_key.created_by if is_health(access_key) else None,
    )
    update_access_key_counter(data, access_key.id, outcome)


def fire_rate_limit_events(hass: HomeAssistant, data: PhoenixData, access_key: AccessKeyRecord) -> None:
    """Bound bus and notification notices to one per access key per minute."""
    now_mono = time.monotonic()
    last = data.rate_limit_notified.get(access_key.id)
    if last is not None and now_mono - last < 60.0:
        return
    data.rate_limit_notified[access_key.id] = now_mono
    hass.bus.async_fire("phoenix_mcp_rate_limited", {
        "access_key_id": access_key.id,
        "access_key_name": access_key.name,
        "timestamp": utcnow().isoformat(),
    })
    # Notification is throttled.
    settings = data.store.get_settings()
    if settings.notify_on_rate_limit:
        hass.async_create_task(
            hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "message": notification_text(
                        hass, "rate_limit.message", access_key=access_key.name),
                    "title": notification_text(hass, "rate_limit.title"),
                    "notification_id": _rate_limit_notification_id(access_key.id),
                },
            )
        )


def _rate_limit_notification_id(access_key_id: str) -> str:
    return f"phoenix_mcp_rate_limit_{access_key_id}"


def dismiss_rate_limit_notification(hass: HomeAssistant, access_key_id: str) -> None:
    """Take down a key's rate-limit notice once the key or the entry is gone; a failure is logged."""
    # Local: set up during bootstrap, before any integration.
    from homeassistant.components import persistent_notification

    try:
        persistent_notification.async_dismiss(hass, _rate_limit_notification_id(access_key_id))
    except Exception:
        _LOGGER.warning("Could not dismiss the rate-limit notice of access key %s", access_key_id, exc_info=True)


# Until setup loads the saved key (content_hash_key.py), a key of this process only.
_content_hash_key = secrets.token_bytes(32)


def set_content_hash_key(key: bytes) -> None:
    """Use `key` for every content hash from now on."""
    global _content_hash_key
    _content_hash_key = key


def keyed_hash(raw: bytes) -> str:
    """An HMAC-SHA256 of `raw` under the content hash key.

    Content can hold what a read redacts, and a plain hash would let a caller confirm a
    guessed hidden value offline. Only Phoenix can compute this one.
    """
    return hmac.new(_content_hash_key, raw, hashlib.sha256).hexdigest()


def content_hash(content: str | bytes | dict | list) -> str:
    """Hash content for compare-and-swap checks on Confirm-gated whole-blob writes.

    JSON-able content hashes over a canonical serialization, text and bytes as raw UTF-8. The
    value is opaque and keyed (keyed_hash): agents echo it, and cannot recompute it.
    """
    if isinstance(content, (dict, list)):
        raw = json.dumps(content, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    elif isinstance(content, bytes):
        raw = content
    else:
        raw = str(content).encode("utf-8")
    return keyed_hash(raw)


TIME_INPUT_FORMS = (
    "Use an ISO 8601 time (2026-10-24T08:00:00; without an offset it is Home Assistant "
    "local time), a date, now, or a relative amount ago such as 30min, 24h, 7d, 2w or 1mo "
    "(+7d is 7 days ahead)."
)


def parse_time_param(value: str) -> datetime:
    """Parse a relative time, ISO timestamp or date into an aware datetime.

    A value without an offset is HA local time. Raises ValueError with a client-safe message.
    """
    # HA's parse_datetime regex-matches its argument, so a non-string reaches it
    # as a TypeError rather than the ValueError every caller here handles.
    if not isinstance(value, str):
        raise ValueError(f"Unrecognized time format. {TIME_INPUT_FORMS}")
    try:
        return parse_relative_time(value)
    except RelativeTimeError:
        raise
    except OverflowError:
        raise ValueError(f"Time out of range: {value!r}. {TIME_INPUT_FORMS}") from None
    except ValueError:
        pass
    dt = parse_datetime(value.strip())
    if dt is None:
        raise ValueError(f"Unrecognized time format: {value!r}. {TIME_INPUT_FORMS}")
    if dt.tzinfo is None or dt.utcoffset() is None:
        dt = dt.replace(tzinfo=get_default_time_zone())
    # The first and last year of the calendar parse, then overflow in a caller's zone
    # conversion or range arithmetic.
    if not 2 <= dt.year <= 9998:
        raise ValueError(f"Time out of range: {value!r}. {TIME_INPUT_FORMS}")
    return dt


def cancel_expiry_timer(data: PhoenixData, access_key_id: str) -> None:
    """Cancel and remove the pending expiry timer for an access key, if one exists."""
    cancel = data.expiry_timers.pop(access_key_id, None)
    if cancel is not None:
        cancel()


@callback
def flush_sensor_writes(data: PhoenixData, _now=None) -> None:
    """Write HA state for every access key marked dirty since the last flush.

    Must stay @callback: async_write_ha_state needs the event loop, and HassJob would run a
    plain function in the executor.
    """
    data.sensor_flush_cancel = None
    dirty = data.sensor_write_dirty
    data.sensor_write_dirty = set()
    for access_key_id in dirty:
        for sensor in data.access_key_id_sensors.get(access_key_id, []):
            if sensor.hass is not None:
                sensor.async_write_ha_state()


def update_access_key_counter(data: PhoenixData, access_key_id: str, outcome: str) -> None:
    """Increment the in-memory request, denied and rate-limit counters for a key.

    Sensor writes are debounced by SENSOR_WRITE_DEBOUNCE_SECONDS, so calls do not each emit a
    state_changed event and recorder row.
    """
    if access_key_id not in data.access_key_counters:
        data.access_key_counters[access_key_id] = {
            "request_count": 0,
            "denied_count": 0,
            "rate_limit_hits": 0,
        }
    counters = data.access_key_counters[access_key_id]
    counters["request_count"] += 1
    if outcome in ("denied", "not_found"):
        counters["denied_count"] += 1
    elif outcome == "rate_limited":
        counters["rate_limit_hits"] += 1

    data.sensor_write_dirty.add(access_key_id)
    if data.hass is None:
        # Without a hass there is no loop to schedule on; write immediately.
        flush_sensor_writes(data)
        return
    # A retired runtime's sensors are gone and nothing would cancel its timer.
    if data.sensor_flush_cancel is None and not data.shutting_down:
        data.sensor_flush_cancel = async_call_later(
            data.hass,
            SENSOR_WRITE_DEBOUNCE_SECONDS,
            partial(flush_sensor_writes, data),
        )


def validation_error_message(err: ServiceValidationError | vol.Invalid) -> str:
    """Return a non-empty agent-facing message for a service validation error."""
    detail = str(err).strip()
    return f"Invalid request: {detail}" if detail else "Invalid request."


def instance_base_url(hass: HomeAssistant) -> str:
    """Home Assistant's best available URL for links in prompts, or "" if it has none."""
    # Local: not part of the recorded Home Assistant import floor.
    from homeassistant.helpers.network import NoURLAvailableError

    try:
        return get_url(hass)
    except NoURLAvailableError:
        return ""
    except Exception as exc:
        log_fail_open(_LOGGER, "the instance address could not be read, so links are relative", exc)
        return ""


class RepeatedFailureLog:
    """Log a recurring job's failure at WARNING once, then at debug until it recovers.

    The warning names only the exception type, as third-party text can carry hosts or
    credentials; the debug line keeps the traceback.
    """

    def __init__(self, logger: logging.Logger, message: str) -> None:
        self._logger = logger
        self._message = message
        self._failing = False

    def failed(self, exc: BaseException) -> None:
        if self._failing:
            self._logger.debug("%s (%s)", self._message, type(exc).__name__, exc_info=exc)
            return
        self._failing = True
        self._logger.warning("%s (%s)", self._message, type(exc).__name__)

    def recovered(self) -> None:
        self._failing = False


# The fixed start of every fail-open warning; the test suite fails a test that logs it unexpectedly.
FAIL_OPEN_MARKER = "Phoenix fell back"
# A fail-open site warns once per exception type in this many seconds and logs at debug
# in between, so a lasting failure on a per-call read does not fill the log.
_FAIL_OPEN_REPEAT_SECONDS = 3600
# Sites remembered at most; past it the memory starts over and each site warns once more.
_FAIL_OPEN_SITES_MAX = 256
_fail_open_warned: dict[tuple[str, str, str], float] = {}


def log_fail_open(logger: logging.Logger, what: str, exc: BaseException) -> None:
    """Log that a Home Assistant read failed and Phoenix went on with a less strict or less
    complete default. Warning level with the exception type only, never its text, so a
    changed Home Assistant shape is seen in the log instead of hiding behind the default.

    A site (the logger and `what`) warns once per exception type an hour; repeats in
    between go to debug with the same text.
    """
    key = (logger.name, what, type(exc).__name__)
    now = time.monotonic()
    last = _fail_open_warned.get(key)
    if last is not None and now - last < _FAIL_OPEN_REPEAT_SECONDS:
        logger.debug("%s: %s (%s)", FAIL_OPEN_MARKER, what, type(exc).__name__)
        return
    if len(_fail_open_warned) >= _FAIL_OPEN_SITES_MAX:
        _fail_open_warned.clear()
    _fail_open_warned[key] = now
    logger.warning("%s: %s (%s)", FAIL_OPEN_MARKER, what, type(exc).__name__)


def log_internal_failure(logger: logging.Logger, phase: str, exc: BaseException) -> None:
    """Log fixed failure metadata and Phoenix frame locations, never error text or locals."""
    frames = []
    traceback = exc.__traceback__
    while traceback is not None:
        code = traceback.tb_frame.f_code
        if "/custom_components/phoenix_mcp/" in code.co_filename:
            frames.append(f"{code.co_filename.rsplit('/', 1)[-1]}:{traceback.tb_lineno}:{code.co_name}")
        traceback = traceback.tb_next
    logger.warning("Phoenix internal failure phase=%s type=%s rid=%s frames=%s",
                   phase, type(exc).__name__, dispatch_request_id.get() or "-", ",".join(frames[-8:]))
