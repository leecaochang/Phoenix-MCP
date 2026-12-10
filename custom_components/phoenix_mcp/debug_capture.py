"""Bounded capture of INFO and DEBUG records from integrations Phoenix raised.

Home Assistant's system log keeps WARNING and above only, so an integration set
to DEBUG through set_integration_log_level would otherwise produce output no tool
can read. The handler is attached only to the loggers of integrations whose level
set_integration_log_level raised to INFO or DEBUG, and is removed, with what it
kept for that integration, when the level is lowered or a timed override ends.
Outside the wide capture below, records of any other integration are never captured.

A record is readable only by the access keys that had raised its integration when it
was written, and by the readers the wide capture below admits: debug output can hold
other clients' requests and devices outside a reader's tree, which the scrub and entity
scope applied on read cannot remove. A key
revoked or archived stops owning its captures, and an integration nobody owns any
more stops being captured.

A capture lasts only while Home Assistant still holds the setting Phoenix applied. Any
change made outside Phoenix (the Logger settings, the logger actions, YAML) ends it: a
later raise by someone else must never feed an old owner. Home Assistant's stored setting
is checked by identity on every record and every read, and the raised loggers' levels
every DEBUG_CAPTURE_RECHECK_SECONDS, since the logger actions change levels without
touching the stored setting.

An edition with a capability for it (EditionSpec.debug_wide_read_cap) also offers a wide
capture an administrator turns on in Settings: the handler then sits on the two namespace
loggers too and keeps every integration's records, whatever set their level. Each such record
carries WIDE_OWNER besides any raising keys, and only a key holding that capability at Allow
reads it; the scrub and the reader's entity scope still apply. Turning it off drops what only
the wide capture kept.
"""

from __future__ import annotations

import itertools
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.event import async_track_time_interval

from .const import (
    DEBUG_CAPTURE_CAPACITY, DEBUG_CAPTURE_MAX_CHARS, DEBUG_CAPTURE_RECHECK_SECONDS, DEBUG_CAPTURE_WIDE_CAPACITY, DOMAIN,
)

DEBUG_CAPTURE_RUNTIME_KEY = "phoenix_mcp_debug_capture"
# The owner of every record the wide capture keeps. Access key ids are UUIDs or prefixed slugs, so none
# can equal it, and no owner argument ever matches it.
WIDE_OWNER = "<every integration>"
_WIDE = frozenset({WIDE_OWNER})
# Set on a LogRecord once a handler has judged it: propagation hands a record of a raised integration
# to that integration's logger and to its namespace logger while the wide capture is on.
_SEEN_ATTR = "phoenix_mcp_debug_seen"
_HANDLER_TOKENS = itertools.count(1)
_NAMESPACES = ("homeassistant.components", "custom_components")
_EXCLUDED = tuple(f"{namespace}.{DOMAIN}" for namespace in _NAMESPACES)


def integration_domain(logger_name: str) -> str | None:
    """Return the integration domain a logger belongs to, or None."""
    for namespace in _NAMESPACES:
        prefix = namespace + "."
        if logger_name.startswith(prefix):
            return logger_name[len(prefix):].split(".", 1)[0] or None
    return None


def _domain_loggers(domain: str) -> list[logging.Logger]:
    return [logging.getLogger(f"{namespace}.{domain}") for namespace in _NAMESPACES]


# (sequence, created, level, logger, message, truncated, owners)
CapturedRecord = tuple[int, float, str, str, str, bool, frozenset[str]]
# Home Assistant's stored logger settings and the setting object Phoenix applied for one integration.
SettingWitness = tuple[dict[str, Any], Any]
# The witness (None where Home Assistant's settings could not be read) and each raised logger's level.
_Applied = tuple[SettingWitness | None, dict[str, int]]


def _setting_moved(domain: str, witness: SettingWitness | None) -> bool:
    return witness is not None and witness[0].get(domain) is not witness[1]


def _readable(row: CapturedRecord, owner: str, wide: bool) -> bool:
    return (owner != WIDE_OWNER and owner in row[6]) or (wide and WIDE_OWNER in row[6])


class DebugCapture(logging.Handler):
    """Keep the newest INFO/DEBUG records of the integrations Phoenix raised, by raising key.

    The wide capture keeps every integration's records in a ring of its own, so its volume never
    evicts what a key raised. A record both keep is in both rings and read once.
    """

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: deque[CapturedRecord] = deque(maxlen=DEBUG_CAPTURE_CAPACITY)
        self.wide_records: deque[CapturedRecord] = deque(maxlen=DEBUG_CAPTURE_WIDE_CAPACITY)
        self._sequence = itertools.count(1)
        self.attached_at = datetime.now(timezone.utc)
        # Replaced, never mutated, so a logging thread reads one consistent set.
        self._owners: dict[str, frozenset[str]] = {}
        self._applied: dict[str, _Applied] = {}
        self.unsubscribe_recheck: Callable[[], None] | None = None
        self._wide = False
        self.wide_since: datetime | None = None
        self._token = next(_HANDLER_TOKENS)

    @property
    def domains(self) -> set[str]:
        """The integrations being captured for the keys that raised them."""
        return set(self._owners)

    @property
    def capturing_all(self) -> bool:
        """Whether the wide capture is keeping every integration's records."""
        return self._wide

    def captures_for(self, domain: str, owner: str) -> bool:
        """Whether `owner` is capturing this integration's records now."""
        return owner in self._owners.get(domain, frozenset())

    def domains_for(self, owner: str) -> set[str]:
        """The integrations `owner` is capturing now."""
        return {domain for domain, owners in self._owners.items() if owner in owners}

    def start(self, domain: str, owner: str, level: str = "DEBUG", witness: SettingWitness | None = None) -> None:
        """Capture this integration's records for `owner` from now on. Event loop only.

        `witness` is the setting Phoenix just applied; it and the loggers now at `level` or
        chattier are what a later outside change is detected against.
        """
        if domain == DOMAIN or owner == WIDE_OWNER:
            return
        threshold = logging.getLevelName(level)
        raised = {logger.name: logger.getEffectiveLevel() for logger in _domain_loggers(domain)
                  if logger.getEffectiveLevel() <= threshold}
        self._applied = {**self._applied, domain: (witness, raised)}
        current = self._owners.get(domain)
        self._owners = {**self._owners, domain: (current or frozenset()) | {owner}}
        if current is None:
            for logger in _domain_loggers(domain):
                logger.addHandler(self)

    def stop(self, domain: str) -> None:
        """Stop capturing this integration for its raising keys; drop what only they could read. Event loop only."""
        if domain not in self._owners:
            return
        self._owners = {name: owners for name, owners in self._owners.items() if name != domain}
        self._applied = {name: applied for name, applied in self._applied.items() if name != domain}
        for logger in _domain_loggers(domain):
            logger.removeHandler(self)
        # The wide capture's copies of the same records stay in its own ring.
        self._keep(lambda row: integration_domain(row[3]) != domain)

    def start_wide(self) -> None:
        """Keep every integration's records for WIDE_OWNER from now on. Event loop only."""
        if self._wide:
            return
        self.wide_since = datetime.now(timezone.utc)
        self._wide = True
        for namespace in _NAMESPACES:
            logging.getLogger(namespace).addHandler(self)

    def stop_wide(self) -> None:
        """End the wide capture and drop the records only it kept. Event loop only."""
        if not self._wide:
            return
        self._wide = False
        self.wide_since = None
        for namespace in _NAMESPACES:
            logging.getLogger(namespace).removeHandler(self)
        self.acquire()
        try:
            self.wide_records.clear()
        finally:
            self.release()

    def forget(self, owner: str) -> None:
        """End every capture `owner` holds and drop records only it could read. Event loop only."""
        for domain, owners in list(self._owners.items()):
            if owner not in owners:
                continue
            if owners == {owner}:
                self.stop(domain)
            else:
                self._owners = {**self._owners, domain: owners - {owner}}
        self._keep(lambda row: bool(row[6] - {owner}))

    def reconcile(self) -> set[str]:
        """End every capture whose level changed outside Phoenix; return those domains. Event loop only."""
        moved = {domain for domain, (witness, raised) in self._applied.items()
                 if _setting_moved(domain, witness)
                 or any(logging.getLogger(name).getEffectiveLevel() != value for name, value in raised.items())}
        for domain in moved:
            self.stop(domain)
        return moved

    def stop_all(self) -> None:
        """Detach from every integration and namespace and drop all records. Event loop only."""
        self.stop_wide()
        for domain in list(self._owners):
            self.stop(domain)
        self.records.clear()
        self.wide_records.clear()

    def _keep(self, keep: Callable[[CapturedRecord], bool]) -> None:
        self.acquire()
        try:
            kept = [row for row in self.records if keep(row)]
            self.records.clear()
            self.records.extend(kept)
        finally:
            self.release()

    def emit(self, record: logging.LogRecord) -> None:
        # WARNING and above already reach the system log; keep only what it drops.
        # A record propagating from a child logger is checked against the set too,
        # so a domain stopped while a record is in flight is never kept.
        domain = integration_domain(record.name)
        if domain is None or record.levelno >= logging.WARNING or record.name.startswith(_EXCLUDED):
            return
        # Judged once: the same record reaches this handler again on the namespace logger.
        if getattr(record, _SEEN_ATTR, None) == self._token:
            return
        setattr(record, _SEEN_ATTR, self._token)
        owners = self._owners.get(domain, frozenset())
        # A setting Phoenix did not apply is someone else's raise; the next check ends the capture.
        applied = self._applied.get(domain)
        if owners and applied is not None and _setting_moved(domain, applied[0]):
            owners = frozenset()
        if not owners and not self._wide:
            return
        try:
            message = record.getMessage()
        except Exception:  # a bad format string must not break logging
            message = str(record.msg)
        truncated = len(message) > DEBUG_CAPTURE_MAX_CHARS
        if truncated:
            # Cut where a word ends: half a credential no longer looks like one to the scrub a reader gets.
            kept = message[:DEBUG_CAPTURE_MAX_CHARS]
            if not message[DEBUG_CAPTURE_MAX_CHARS].isspace() and len(words := kept.rsplit(None, 1)) == 2:
                message = words[0]
        row = (next(self._sequence), record.created, record.levelname, record.name,
               message[:DEBUG_CAPTURE_MAX_CHARS], truncated, owners)
        if owners:
            self.records.append(row)
        if self._wide:
            self.wide_records.append(row[:6] + (_WIDE,))

    def kept(self) -> list[CapturedRecord]:
        """Both rings as one list in capture order, a record kept by both once with both owners."""
        # Logging threads append while this runs on the event loop.
        self.acquire()
        try:
            owned, wide = list(self.records), list(self.wide_records)
        finally:
            self.release()
        merged: dict[int, CapturedRecord] = {row[0]: row for row in owned}
        for row in wide:
            kept = merged.get(row[0])
            merged[row[0]] = row if kept is None else kept[:6] + (kept[6] | row[6],)
        return [merged[sequence] for sequence in sorted(merged)]

    def retained_for(self, owner: str, wide: bool = False, visible: set[str] | None = None) -> int:
        """How many kept records `owner` may read; `wide` adds the wide capture's of `visible` integrations."""
        return sum(_readable(row, owner, False) or (_readable(row, owner, wide)
                                                    and (visible is None or integration_domain(row[3]) in visible))
                   for row in self.kept())

    def newest(self, domains: set[str], before: int | None, owner: str, wide: bool = False) -> list[CapturedRecord]:
        """Records of visible domains that `owner` captured, newest first, older than `before`.

        `wide` adds the wide capture's records, for a reader its edition lets read them. Callers
        scrub before searching, so a search can never test raw text.
        """
        return [row for row in reversed(self.kept())
                if (before is None or row[0] < before) and _readable(row, owner, wide)
                and integration_domain(row[3]) in domains]


def async_attach_debug_capture(hass: HomeAssistant) -> DebugCapture:
    """Create the process-wide capture once and return it; it captures nothing yet."""
    existing = hass.data.get(DEBUG_CAPTURE_RUNTIME_KEY)
    if isinstance(existing, DebugCapture):
        return existing
    handler = DebugCapture()
    hass.data[DEBUG_CAPTURE_RUNTIME_KEY] = handler
    return handler


def _sync_recheck(hass: HomeAssistant, handler: DebugCapture) -> None:
    """Run the periodic level check only while something is captured."""
    if handler.domains and handler.unsubscribe_recheck is None:
        @callback
        def recheck(_now: datetime) -> None:
            async_reconcile_debug_capture(hass)

        handler.unsubscribe_recheck = async_track_time_interval(
            hass, recheck, timedelta(seconds=DEBUG_CAPTURE_RECHECK_SECONDS), cancel_on_shutdown=True)
    elif not handler.domains and handler.unsubscribe_recheck is not None:
        handler.unsubscribe_recheck()
        handler.unsubscribe_recheck = None


def async_update_debug_capture(
    hass: HomeAssistant, domain: str, level: str | None, owner: str | None = None,
    witness: SettingWitness | None = None,
) -> None:
    """Capture `domain` for `owner` while Phoenix holds it at INFO or DEBUG, and stop otherwise."""
    handler = hass.data.get(DEBUG_CAPTURE_RUNTIME_KEY)
    if not isinstance(handler, DebugCapture):
        return
    if level in ("DEBUG", "INFO"):
        if owner is not None:
            handler.start(domain, owner, level, witness)
    else:
        handler.stop(domain)
    _sync_recheck(hass, handler)


def async_set_debug_capture_all(hass: HomeAssistant, on: bool) -> None:
    """Start or end the wide capture; the caller decides whether its edition offers it. Event loop only."""
    handler = hass.data.get(DEBUG_CAPTURE_RUNTIME_KEY)
    if isinstance(handler, DebugCapture):
        if on:
            handler.start_wide()
        else:
            handler.stop_wide()


def async_reconcile_debug_capture(hass: HomeAssistant) -> None:
    """End the captures whose level changed outside Phoenix. Event loop only."""
    handler = hass.data.get(DEBUG_CAPTURE_RUNTIME_KEY)
    if isinstance(handler, DebugCapture):
        handler.reconcile()
        _sync_recheck(hass, handler)


def async_forget_debug_capture_owner(hass: HomeAssistant, owner: str) -> None:
    """End what a revoked or archived access key captured. Event loop only."""
    handler = hass.data.get(DEBUG_CAPTURE_RUNTIME_KEY)
    if isinstance(handler, DebugCapture):
        handler.forget(owner)
        _sync_recheck(hass, handler)


def async_detach_debug_capture(hass: HomeAssistant) -> None:
    """Remove the handler from every integration and drop what it kept."""
    handler: Any = hass.data.pop(DEBUG_CAPTURE_RUNTIME_KEY, None)
    if isinstance(handler, DebugCapture):
        handler.stop_all()
        _sync_recheck(hass, handler)
