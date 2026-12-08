"""Circular buffer audit log for Phoenix MCP. Optionally persists entries to HA storage."""

from __future__ import annotations

import asyncio
import heapq
import ipaddress
import itertools
import json
import logging
import uuid
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import TYPE_CHECKING, Any, Literal

from homeassistant.util.dt import utcnow

from .access_key_schema import normalize_access_key_fields
from .const import (
    AI_TASK_CLIENT_IP, ASSIST_CLIENT_IP, AUDIT_LOG_MAXLEN, AUDIT_STORAGE_VERSION,
    CONVERSATION_LOG_MAX_DEPTH, CONVERSATION_LOG_SCAN_BYTES, HEALTH_CLIENT_IP, HOME_COMPANION_CLIENT_IP,
    RULE_APPROVED_EXECUTOR, VOICE_AGENT_CLIENT_IP,
)
from .conversation_log import sanitized
from .helpers import log_internal_failure
from .request_authority import acting_model, household_authority, request_authority
from .provider_constants import AGENT_CHAT_CLIENT_IP
from .access_key_store import GlobalSettings
from .time_text import parse_datetime

if TYPE_CHECKING:
    from homeassistant.helpers.storage import Store

_LOGGER = logging.getLogger(__name__)

# The executor name a Confirm approval was stored under before the guardrails replaced MESA.
_EARLIER_APPROVED_EXECUTOR = "call_service_mesa_approved"

# Outcome values:
#   allowed        - request completed successfully
#   denied         - blocked by permission rules, blocklist, dual-gate, or RED/NO_ACCESS
#   not_found      - entity absent from hass.states and entity registry (ghost pre-check)
#   rate_limited   - access key exceeded its rate limit
#   not_implemented - MCP method received but not supported (e.g. resources/templates/list)
#   invalid_request - request was structurally invalid (e.g. template render with bad syntax)
#   pending_approval - a cap_* mode of "confirm" queued the action for admin review.
#                       Always recorded regardless of the log_allowed/log_denied toggles
#                       (see record()); the approval trail should not be suppressible.
#   cancelled      - the caller left a write that had not reached the home, or that
#                    cannot change it. A statement of fact, so no toggle hides it.
#   unknown        - the caller or its authority went away while a write may have
#                    been running. Not a refusal, so no toggle hides it.
Outcome = Literal[
    "allowed", "denied", "not_found", "rate_limited",
    "not_implemented", "invalid_request", "pending_approval", "cancelled", "unknown",
]

_REDACTED = "[redacted]"

# Sources that are Phoenix's own surfaces, not a caller's address: Log client IP
# off hides addresses, and these name no one.
_INTERNAL_SOURCES = frozenset({
    AGENT_CHAT_CLIENT_IP, ASSIST_CLIENT_IP, VOICE_AGENT_CLIENT_IP, AI_TASK_CLIENT_IP, HOME_COMPANION_CLIENT_IP,
    HEALTH_CLIENT_IP,
})
# Payload keys that hold entity IDs, hidden with the resource when Log entity IDs is off, and
# the endings of keys that name one (a presence_entity).
_ENTITY_KEYS = frozenset({"entity_id", "entity_ids", "entity", "entities"})
_ENTITY_KEY_ENDINGS = ("_entity", "_entities", "_entity_id", "_entity_ids")
# Longer than any written IPv6 address with a zone, so a long text is never parsed.
_ADDRESS_MAX_CHARS = 64


def _entity_key(key: Any) -> bool:
    return isinstance(key, str) and (key in _ENTITY_KEYS or key.endswith(_ENTITY_KEY_ENDINGS))


def _without_entity_ids(value: Any, depth: int = 0) -> Any:
    """Return a payload with no field that identifies an entity.

    Entity-ID fields are replaced, and a tool's arguments keep only their names, leaving out
    dotted names, as any argument can identify an entity. Free text keeps what it says.
    """
    if depth > CONVERSATION_LOG_MAX_DEPTH:
        return _REDACTED
    if isinstance(value, dict):
        return {
            k: _argument_names(v) if k == "arguments"
            else _REDACTED if _entity_key(k)
            else _without_entity_ids(v, depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_without_entity_ids(v, depth + 1) for v in value]
    return value


def _is_address(value: str) -> bool:
    if len(value) > _ADDRESS_MAX_CHARS:
        return False
    try:
        ipaddress.ip_address(value.strip())
    except ValueError:
        return False
    return True


def _without_addresses(value: Any, depth: int = 0) -> Any:
    """Return a payload with every value that is an IP address replaced.

    A tool call's arguments keep theirs, as the Guide says, and so does free text.
    """
    if depth > CONVERSATION_LOG_MAX_DEPTH:
        return _REDACTED
    if isinstance(value, dict):
        return {k: v if k == "arguments" else _without_addresses(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list):
        return [_without_addresses(v, depth + 1) for v in value]
    return _REDACTED if isinstance(value, str) and _is_address(value) else value


def _argument_names(arguments: Any) -> Any:
    """The argument names of a tool call, or the redaction marker for any other shape."""
    if not isinstance(arguments, dict):
        return _REDACTED
    return sorted(name for name in arguments if isinstance(name, str) and "." not in name)


def _storable_text(value: Any) -> Any:
    """Escape what the JSON writer refuses, so one string cannot fail a whole save."""
    return value.encode("utf-8", "backslashreplace").decode("utf-8") if isinstance(value, str) else value


def _oauth_app_field(value: Any) -> dict[str, str] | None:
    """A stored or recorded app label as {"name", "host"} of bounded text, else None."""
    if not isinstance(value, dict):
        return None
    name, host = value.get("name"), value.get("host")
    if not isinstance(name, str) or not isinstance(host, str) or not host:
        return None
    return {"name": _bounded_field(name), "host": _bounded_field(host)}


def _model_fields(provider: Any, model: Any) -> tuple[str, str] | tuple[None, None]:
    """A saved row's provider and model as bounded text, or neither unless both are text."""
    if not isinstance(provider, str) or not provider or not isinstance(model, str) or not model:
        return None, None
    return _bounded_field(provider), _bounded_field(model)


def _request_oauth_app(access_key_id: str) -> dict[str, str] | None:
    """The app of the OAuth sign-in this request was admitted with, when it is this key's."""
    authority = request_authority.get()
    if authority is None or authority.oauth_grant_id is None or authority.access_key_id != access_key_id:
        return None
    grant = authority.data.oauth_grants.get(authority.oauth_grant_id)
    return None if grant is None else grant.audit_label()


def _bounded_field(value: object) -> str:
    """Coerce an audit scalar to a length-capped, storable string (see MAX_AUDIT_FIELD_LEN)."""
    s = value if isinstance(value, str) else str(value)
    return _storable_text(s if len(s) <= MAX_AUDIT_FIELD_LEN else s[:MAX_AUDIT_FIELD_LEN] + "...[truncated]")

MAX_QUERY_LIMIT = 500
# A key's cheap refusals beyond this many in one window are counted on one row, so a flood
# of junk cannot push everything else out of the log. Denied and not-found rows are scope
# refusals, the evidence of a probe, so they always keep a row of their own, as does a row
# about a write that may have run.
AUDIT_REFUSAL_ROWS_PER_WINDOW = 30
AUDIT_REFUSAL_WINDOW = timedelta(seconds=60)
_FOLDED_OUTCOMES = frozenset({"not_implemented", "invalid_request", "rate_limited"})
MAX_AUDIT_PAYLOAD_BYTES = 2048
# How much of a payload is sanitized. A row keeps MAX_AUDIT_PAYLOAD_BYTES, so more
# buys nothing, and the sanitizer runs on the event loop for every audited call,
# including refused ones, with text a client chose.
AUDIT_PAYLOAD_SCAN_CHARS = 8 * MAX_AUDIT_PAYLOAD_BYTES
# Hard cap for the scalar method/resource fields. Both derive from client-supplied
# JSON-RPC data (method names, resource URIs), so they must be normalized to a
# bounded string before storage: an unbounded or non-string value could bloat the
# ring buffer's persisted snapshot and crash any consumer that string-methods it.
MAX_AUDIT_FIELD_LEN = 256


def _logged_payload(payload: Any) -> str | None:
    """Return a payload as the audit log keeps it: redacted, then capped, or None."""
    clean = _scrubbed_payload(payload)
    if clean is None:
        return None
    return clean if len(clean) <= MAX_AUDIT_PAYLOAD_BYTES else clean[:MAX_AUDIT_PAYLOAD_BYTES] + "...[truncated]"


def stored_payload_size(payload: Any) -> int:
    """Length of a payload as the audit log stores it, before the row cap; 0 if it is left out."""
    clean = _scrubbed_payload(payload)
    return 0 if clean is None else len(clean)


def _scrubbed_payload(payload: Any) -> str | None:
    """Return a payload redacted, uncapped, or None.
    Uses the Conversation Log's sanitizer, which also hides device codes and bounds the scan,
    so a hidden value costs nothing and what does not fit leaves with its key. A clipped or
    legacy string is cleaned as text. A payload that cannot be sanitized is left out, never
    kept raw.
    """

    try:
        if isinstance(payload, str):
            try:
                value: Any = json.loads(payload)
            except ValueError:
                value = None
            text_form = value is None
            value = payload if text_form else value
        else:
            # Values that are not JSON (a datetime in an event) keep their text form.
            text_form = False
            value = json.loads(json.dumps(payload, default=str))
        clean = sanitized(value, max_bytes=CONVERSATION_LOG_SCAN_BYTES, scan_chars=AUDIT_PAYLOAD_SCAN_CHARS)
        if not text_form:
            clean = json.dumps(clean)
    except ValueError:
        return None
    except Exception as error:  # never keep the raw value
        log_internal_failure(_LOGGER, "audit_payload_sanitize", error)
        return None
    return clean


def generate_request_id() -> str:
    """Return a new UUID string for use as X-Phoenix-Request-ID."""
    return str(uuid.uuid4())


@dataclass
class AuditEntry:
    request_id: str
    timestamp: datetime
    access_key_id: str
    access_key_name: str
    method: str
    resource: str
    outcome: Outcome
    client_ip: str
    pass_through: bool = False
    payload: str | None = None
    # Rows written before the guardrails replaced MESA carry True when its advisory mode let a confirm entity
    # proceed with a warning instead of being gated.
    mesa_advisory: bool = False
    # Name of the access key's active settings preset at request time.
    preset: str | None = None
    # True when the stale-tool-list notice was injected into this response.
    stale_tools_advisory: bool = False
    ha_user_id: str | None = None
    # Server-owned source identity, never a bearer credential.
    originating_access_key_id: str | None = None
    # The OAuth sign-in's app, {"name", "host"}, copied when the row was written.
    oauth_app: dict[str, str] | None = None
    # The provider kind and model of the Phoenix AI turn that made the request.
    provider: str | None = None
    model: str | None = None
    # Insertion order across the log's two rings; never saved.
    seq: int = field(default=0, repr=False, compare=False)

    def to_dict(self) -> dict:
        d = {
            "request_id": self.request_id,
            "timestamp": self.timestamp.isoformat(),
            "access_key_id": self.access_key_id,
            "access_key_name": self.access_key_name,
            "method": self.method,
            "resource": self.resource,
            "outcome": self.outcome,
            "client_ip": self.client_ip,
            "pass_through": self.pass_through,
        }
        if self.payload is not None:
            d["payload"] = self.payload
        if self.mesa_advisory:
            d["mesa_advisory"] = True
        if self.preset is not None:
            d["preset"] = self.preset
        if self.stale_tools_advisory:
            d["stale_tools_advisory"] = True
        if self.ha_user_id is not None:
            d["ha_user_id"] = self.ha_user_id
        if self.originating_access_key_id is not None:
            d["originating_access_key_id"] = self.originating_access_key_id
        if self.oauth_app is not None:
            d["oauth_app"] = dict(self.oauth_app)
        if self.provider is not None and self.model is not None:
            d["provider"] = self.provider
            d["model"] = self.model
        return d


class AuditLog:
    """Circular buffer audit log, optionally persisted through a Store.

    Two rings of the same size: approval closures and administrator rows, and all others,
    including a key's queued requests, so requests a key sends never push the trail out.
    Logging toggles apply at record time, not query time. Counters in sensor.py ignore these toggles and reflect total activity.
    """

    def __init__(self, maxlen: int = AUDIT_LOG_MAXLEN, store: Store | None = None) -> None:
        self._log: deque[AuditEntry] = deque(maxlen=maxlen)
        # Approval and administrator rows, kept apart so other rows never push them out.
        self._trail: deque[AuditEntry] = deque(maxlen=maxlen)
        self._seq = itertools.count(1)
        self._refusals: dict[str, _RefusalWindow] = {}
        self._store = store
        self.save_failed = False

    def _append(self, entry: AuditEntry) -> None:
        entry.seq = next(self._seq)
        (self._trail if _is_trail_row(entry) else self._log).append(entry)

    def _rows(self) -> list[AuditEntry]:
        """Every row of both rings, oldest first."""
        return list(heapq.merge(self._log, self._trail, key=lambda entry: entry.seq))

    def _refusal_window(self, access_key_id: str, when: datetime) -> _RefusalWindow:
        """The key's current refusal window, opening a new one when the last has ended."""
        window = self._refusals.get(access_key_id)
        if window is None or not window.start <= when < window.start + AUDIT_REFUSAL_WINDOW:
            if len(self._refusals) >= 1024:
                self._refusals = {key: kept for key, kept in self._refusals.items()
                                  if when < kept.start + AUDIT_REFUSAL_WINDOW}
            window = self._refusals[access_key_id] = _RefusalWindow(when)
        return window

    def record(
        self,
        *,
        request_id: str,
        access_key_id: str,
        access_key_name: str,
        method: str,
        resource: str,
        outcome: Outcome,
        client_ip: str,
        settings: GlobalSettings,
        pass_through: bool = False,
        payload: dict | None = None,
        mesa_advisory: bool = False,
        preset: str | None = None,
        stale_tools_advisory: bool = False,
        timestamp: datetime | None = None,
        ha_user_id: str | None = None,
        originating_access_key_id: str | None = None,
        oauth_app: dict[str, str] | None = None,
        provider_model: tuple[str, str] | None = None,
        uncertain: bool = False,
    ) -> None:
        """Append an audit entry, subject to the current logging settings.
        Skipped by disable_all_logging or the per-outcome toggle, except pending_approval and
        approval/* rows. A key's cheap refusals past AUDIT_REFUSAL_ROWS_PER_WINDOW in one window
        are counted on one row; ``uncertain`` marks a write that may have run, never folded.
        log_entity_names and log_client_ip redact names and IPs, keeping Phoenix's own surfaces
        named. ``oauth_app`` defaults to the request's own OAuth sign-in, ``provider_model``
        (provider kind, model) to the acting model, if any.
        """
        if settings.disable_all_logging:
            return

        # Normalize the client-derived scalars before inspecting them too. A
        # malformed JSON-RPC request can supply a list here, and lifecycle
        # detection must be just as poison-safe as storage and querying.
        method = _bounded_field(method)
        resource = _bounded_field(resource)
        client_ip = _bounded_field(client_ip)

        # Approval lifecycle rows are the authorization trail itself. They are
        # never suppressible by the ordinary allowed/denied filters, just like
        # pending_approval, or an operator can see the request that waited for
        # consent but no durable account of the decision that released it.
        approval_lifecycle = method.startswith("approval/")

        if outcome == "allowed" and not settings.log_allowed and not approval_lifecycle:
            return
        if (
            outcome in ("denied", "not_found", "not_implemented", "invalid_request")
            and not settings.log_denied
            and not approval_lifecycle
        ):
            return
        if outcome == "rate_limited" and not settings.log_rate_limited:
            return

        when = timestamp or utcnow()
        window: _RefusalWindow | None = None
        if outcome in _FOLDED_OUTCOMES and not uncertain and not approval_lifecycle and access_key_id != "admin":
            window = self._refusal_window(access_key_id, when)
            window.rows += 1
            if window.rows <= AUDIT_REFUSAL_ROWS_PER_WINDOW:
                window = None
            elif window.summary is not None:
                window.fold(outcome)
                return

        logged_resource = resource if settings.log_entity_names else _REDACTED
        logged_ip = client_ip if settings.log_client_ip or client_ip in _INTERNAL_SOURCES else _REDACTED

        if payload is not None and not settings.log_entity_names:
            payload = _without_entity_ids(payload)
        if payload is not None and not settings.log_client_ip:
            payload = _without_addresses(payload)
        logged_payload = None if payload is None else _logged_payload(payload)


        household = household_authority.get()
        model = provider_model if provider_model is not None else acting_model.get()
        if ha_user_id is None and access_key_id == "admin" and access_key_name.startswith("admin:"):
            ha_user_id = access_key_name.removeprefix("admin:")
        entry = AuditEntry(
            request_id=_storable_text(request_id),
            timestamp=when,
            access_key_id=_storable_text(access_key_id),
            access_key_name=_storable_text(access_key_name),
            method=method,
            resource=logged_resource,
            outcome=outcome,
            client_ip=logged_ip,
            pass_through=pass_through,
            payload=logged_payload,
            mesa_advisory=mesa_advisory,
            preset=_storable_text(preset),
            stale_tools_advisory=stale_tools_advisory,
            ha_user_id=_storable_text(ha_user_id if ha_user_id is not None else household.user_id if household else None),
            originating_access_key_id=_storable_text(originating_access_key_id),
            oauth_app=_oauth_app_field(oauth_app if oauth_app is not None else _request_oauth_app(access_key_id)),
            provider=None if model is None else _bounded_field(model[0]),
            model=None if model is None else _bounded_field(model[1]),
        )
        if window is not None:
            # The first refusal past the window's allowance becomes the row that counts the rest.
            window.summary = entry
            window.fold(outcome)
        self._append(entry)

    _VALID_OUTCOMES = frozenset({
        "allowed", "denied", "not_found", "rate_limited", "not_implemented", "invalid_request",
        "pending_approval", "cancelled", "unknown",
    })

    def _filtered(
        self,
        *,
        access_key_id: str | None = None,
        outcome: str | None = None,
        client_ip: str | None = None,
        method: str | None = None,
        resource: str | None = None,
        request_id: str | None = None,
        since: datetime | None = None,
    ) -> list[AuditEntry] | None:
        """Shared filter pass behind query() and count(). Newest first.

        Returns None when outcome is not a recognised value, so both callers can
        surface the same 400 rather than one silently returning empty/zero.
        """
        if outcome is not None and outcome not in self._VALID_OUTCOMES:
            return None

        entries = self._rows()

        if access_key_id is not None:
            entries = [e for e in entries if e.access_key_id == access_key_id]
        if outcome is not None:
            entries = [e for e in entries if e.outcome == outcome]
        if client_ip is not None:
            entries = [e for e in entries if client_ip in e.client_ip]
        # str() guards against a persisted entry whose method/resource is not a
        # string: such a value snapshots to the Store and survives restart, and a
        # filtered query must not crash on .lower(). Ingress is type-checked
        # upstream, but a restored buffer may still hold such entries.
        if method is not None:
            entries = [e for e in entries if method.lower() in str(e.method).lower()]
        if resource is not None:
            # Rows from before the guardrails name the earlier gated-action executor, which reads the same.
            needles = {resource.lower(), resource.lower().replace(RULE_APPROVED_EXECUTOR, _EARLIER_APPROVED_EXECUTOR)}
            entries = [e for e in entries if any(needle in str(e.resource).lower() for needle in needles)]
        # Exact, not a substring: a request id identifies one request, and Needs
        # Attention links to it to show what became of an uncertain write.
        if request_id is not None:
            entries = [e for e in entries if str(e.request_id) == request_id]
        if since is not None:
            entries = [e for e in entries if e.timestamp >= since]

        entries.reverse()
        return entries

    def query(
        self,
        *,
        access_key_id: str | None = None,
        outcome: str | None = None,
        client_ip: str | None = None,
        method: str | None = None,
        resource: str | None = None,
        request_id: str | None = None,
        since: datetime | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[AuditEntry] | None:
        """Return filtered, paginated entries, newest first, or None for an unknown outcome.

        ``limit`` is capped at MAX_QUERY_LIMIT; ``offset`` applies after filtering.
        """
        entries = self._filtered(
            access_key_id=access_key_id, outcome=outcome, client_ip=client_ip,
            method=method, resource=resource, request_id=request_id, since=since,
        )
        if entries is None:
            return None
        limit = min(limit, MAX_QUERY_LIMIT)
        return entries[offset:offset + limit]

    def count(
        self,
        *,
        access_key_id: str | None = None,
        outcome: str | None = None,
        client_ip: str | None = None,
        method: str | None = None,
        resource: str | None = None,
        request_id: str | None = None,
        since: datetime | None = None,
    ) -> int | None:
        """Return the number of entries matching query()'s filters, ignoring limit/offset.

        Returns None for an unrecognised outcome, like query().
        """
        entries = self._filtered(
            access_key_id=access_key_id, outcome=outcome, client_ip=client_ip,
            method=method, resource=resource, request_id=request_id, since=since,
        )
        return None if entries is None else len(entries)

    def clear(self) -> None:
        """Remove all in-memory entries without touching storage."""
        self._log.clear()
        self._trail.clear()
        self._refusals.clear()

    def resize(self, maxlen: int) -> None:
        """Give both rings the given maxlen, dropping the oldest entries."""
        self._log = deque(self._log, maxlen=maxlen)
        self._trail = deque(self._trail, maxlen=maxlen)

    async def async_save(self) -> None:
        """Snapshot the in-memory buffer to HA storage.

        No-op when no store is configured. An audit_flush_interval of 0 ("Never")
        disables only the periodic timer; the shutdown handler still saves.
        """
        if self._store is None:
            return
        try:
            await self._store.async_save({
                "version": AUDIT_STORAGE_VERSION,
                "entries": [e.to_dict() for e in self._rows()],
            })
        except Exception:
            self.save_failed = True
            raise
        self.save_failed = False

    async def async_load(self) -> None:
        """Populate the in-memory buffer from HA storage.

        Corrupt or unrecognised entries are skipped with a warning. No-op when
        no store is configured.
        """
        if self._store is None:
            return
        raw = await self._store.async_load()
        if not raw:
            return
        if not isinstance(raw, dict) or not isinstance(raw.get("entries", []), list):
            _LOGGER.warning("Audit storage has the wrong shape; discarding on-disk log")
            return
        raw_version = raw.get("version")
        if raw_version != AUDIT_STORAGE_VERSION:
            _LOGGER.warning(
                "Audit storage version mismatch (got %s, expected %s); discarding on-disk log",
                raw_version, AUDIT_STORAGE_VERSION,
            )
            return
        # Scrubbing a full log takes seconds, so it runs off the event loop and
        # the rows are published here. The cleaned log is saved at once so codes
        # stored before device-code redaction leave the disk.
        entries, scrubbed = await asyncio.get_running_loop().run_in_executor(
            None, self._parse_rows, raw.get("entries", []),
        )
        for entry in entries:
            self._append(entry)
        if scrubbed:
            try:
                await self.async_save()
            except Exception as error:  # the flush timer retries, and save_failed reports it
                _LOGGER.warning("Audit log could not be saved after loading (%s)", type(error).__name__)

    def _parse_rows(self, rows: list) -> tuple[list[AuditEntry], int]:
        """Validate saved rows and scrub their payloads. Runs in a worker."""

        entries: list[AuditEntry] = []
        scrubbed = 0
        for r in rows:
            try:
                r = normalize_access_key_fields(r)
                ts = parse_datetime(r["timestamp"])
                if ts is None:
                    raise ValueError(f"unparseable timestamp: {r['timestamp']!r}")
                outcome = r["outcome"]
                if outcome not in self._VALID_OUTCOMES:
                    raise ValueError(f"unrecognised outcome: {outcome!r}")
                provider, model = _model_fields(r.get("provider"), r.get("model"))
                payload = r.get("payload")
                if payload is not None:
                    clean = _logged_payload(payload)
                    scrubbed += clean != payload
                    payload = clean
                entries.append(AuditEntry(
                    request_id=r["request_id"],
                    timestamp=ts,
                    access_key_id=r["access_key_id"],
                    access_key_name=r["access_key_name"],
                    method=r["method"],
                    resource=r["resource"],
                    outcome=outcome,
                    client_ip=r["client_ip"],
                    pass_through=r.get("pass_through", False),
                    payload=payload,
                    mesa_advisory=r.get("mesa_advisory", False),
                    preset=r.get("preset"),
                    stale_tools_advisory=r.get("stale_tools_advisory", False),
                    ha_user_id=r.get("ha_user_id"),
                    originating_access_key_id=r.get("originating_access_key_id"),
                    oauth_app=_oauth_app_field(r.get("oauth_app")),
                    provider=provider,
                    model=model,
                ))
            except (KeyError, TypeError, ValueError) as exc:
                _LOGGER.warning("Skipping corrupt audit entry: %s", exc)
        return entries, scrubbed

    async def async_wipe(self) -> None:
        """Clear all entries from memory and write an empty snapshot to disk."""
        self.clear()
        if self._store is None:
            return
        await self._store.async_save({
            "version": AUDIT_STORAGE_VERSION,
            "entries": [],
        })

    def __len__(self) -> int:
        return len(self._log) + len(self._trail)


def _is_trail_row(entry: AuditEntry) -> bool:
    """Whether a row belongs to the approval and administrator trail.

    A key's own request queued for approval, and its expiry, come from the key and go with its
    other requests, so no key can push the trail's decisions out.
    """
    if entry.access_key_id == "admin":
        return True
    method = str(entry.method)
    return method.startswith("approval/") and method != "approval/expired"


@dataclass
class _RefusalWindow:
    """One key's refused requests in one AUDIT_REFUSAL_WINDOW."""

    start: datetime
    rows: int = 0
    summary: AuditEntry | None = None
    outcomes: dict[str, int] = field(default_factory=dict)

    def fold(self, outcome: str) -> None:
        """Count one more refusal on the summary row and rewrite its payload."""
        self.outcomes[outcome] = self.outcomes.get(outcome, 0) + 1
        if self.summary is not None:
            self.summary.payload = json.dumps({"folded_refusals": {
                "requests": sum(self.outcomes.values()),
                "outcomes": dict(sorted(self.outcomes.items())),
                "window_seconds": int(AUDIT_REFUSAL_WINDOW.total_seconds()),
            }})
