"""Minimal client for the ESPHome Device Builder WebSocket API.

Uses a bounded slice of the add-on's frontend API: validation, reference data, version
history, the firmware job model, device logs, connectivity checks and backtrace decoding. Each
call is one connection, and firmware jobs survive it in the add-on.

SECURITY: a Builder session is equivalent to shell access on the add-on's host, and the
command allowlist below is the only bound on what this client reaches. It is checked before
any socket work; widening it is a security decision.
"""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import json
import logging
import re
from dataclasses import dataclass, replace
from typing import Any

import aiohttp
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .edition import EDITION
from .esphome_constants import (
    ESPHOME_BUILDER_OUTPUT_MAX_CHARS, ESPHOME_BUILDER_REQUEST_TIMEOUT_SECONDS,
    ESPHOME_BUILDER_VERIFIED_VERSION, ESPHOME_COMPILER_VERIFIED_VERSION,
)

_LOGGER = logging.getLogger(__name__)

# Where the redirect-refusing Builder session is kept for the life of Home Assistant.
_SESSION_KEY = "phoenix_mcp_esphome_builder_session"


class BuilderRedirected(aiohttp.ClientError):
    """The Builder address answered with a redirect, which Phoenix never follows."""


async def _refuse_redirect(_session: Any, _context: Any, _params: Any) -> None:
    raise BuilderRedirected("The ESPHome Device Builder answered with a redirect.")


def _builder_session(hass: HomeAssistant) -> aiohttp.ClientSession:
    """The session Builder connections use: it refuses every redirect before following it.

    aiohttp's ws_connect has no redirect switch, and whatever answers at the Builder address
    could otherwise send the connection to any host.
    """
    session = hass.data.get(_SESSION_KEY)
    if session is None or session.closed:
        trace = aiohttp.TraceConfig()
        trace.on_request_redirect.append(_refuse_redirect)
        session = async_create_clientsession(hass, trace_configs=[trace])
        hass.data[_SESSION_KEY] = session
    return session

# Every command Phoenix MCP may send, in two bands.
#
# Reads: validation runs ESPHome's config check without compiling, and the rest
# return catalog or diagnostic data.
#
# Firmware: the add-on's job model. compile and install ENQUEUE and return a job
# record immediately, so a multi-minute build never runs inside a request; the
# job is polled afterwards through get_job / get_jobs / follow_job, and stopped
# with cancel. The jobs themselves are the add-on's, and survive its restart.
#
# Deliberately absent:
#   config/set_secret, config/set_wifi_credentials  write secrets.yaml
#   devices/delete, devices/archive                 destroy, bypassing versioning
#   firmware/reset_build_env                        cancels EVERY job, then wipes
#   remote_build/*                                  pairs with external builders
#   *_bulk variants                                 one configuration at a time
#   devices/get_config                              returns raw unredacted YAML
#   devices/get_api_key                             returns the native API key
#   devices/update_config, devices/add_component,   write, create, rename or
#   devices/create, devices/rename, automations/    restore device YAML
#   upsert|delete, version_history/restore
#   version_history/get_diff, yaml/search           return raw lines no mask can reach
# Phoenix MCP reads device YAML itself, through its own jail and credential
# masking, so a server-side raw read would only be a way around that. No command
# that writes device YAML is reachable at all: Phoenix MCP does not author it.
ESPHOME_BUILDER_ALLOWED_COMMANDS = frozenset({
    # Reads.
    "devices/list",
    "devices/validate",
    "boards/get_board",
    "boards/get_boards",
    "components/get_component_bodies",
    "components/get_components",
    "components/get_categories",
    "automations/get_available",
    # Returns each automation's raw YAML. Callers relay none of it: the text they
    # return is cut from Phoenix MCP's own masked read of the same file.
    "automations/parse",
    "automations/get_bodies",
    # Takes TEXT rather than a filename and is pure: no file, job or device is
    # touched. Callers send only the persisted file they read themselves, never a
    # caller's draft, and mask both sides before diffing.
    "editor/migrate_config",
    # Read-only git. Old versions can hold credentials since rotated out of every
    # current file, so callers mask each version whole and diff locally; get_diff
    # (raw hunks) and restore (a write) stay off.
    "version_history/list_versions",
    "version_history/get_version",
    "version_history/list_deleted",
    "devices/logs",
    # DNS, mDNS and ping probe. Not inert (it refreshes the Builder's own
    # reachability verdict) and its reply is full of LAN addresses, so callers
    # project booleans and counts only.
    "devices/troubleshoot",
    # Ends a stream this connection itself opened, and nothing else: one
    # connection per request means there is never another stream to hit.
    "devices/stop_stream",
    "devices/decode_backtrace",
    # Firmware job model.
    "firmware/compile",
    "firmware/install",
    "firmware/get_job",
    "firmware/get_jobs",
    "firmware/follow_job",
    "firmware/cancel",
    # Discards ONE configuration's build artifacts. Its sibling
    # firmware/reset_build_env stays off and the difference is categorical, not a
    # matter of degree: clean takes a configuration and leaves other jobs
    # running, while reset_build_env takes no argument at all and CANCELS every
    # in-flight job on both lanes before wiping. clean is still not fully
    # contained: it also drops the shared PlatformIO cache, so every device's next
    # build slows; the caller states that cost.
    "firmware/clean",
    # Compiles on the local lane and SUPERSEDES the device's queued or running
    # job, which could be an install, so callers refuse while one is in flight.
    # The add-on drops the job once it ends, so the report exists only on a follow
    # that is already attached.
    "firmware/analyze_memory",
})
# The core list plus the active edition's, which edition.py has already checked against the never-set.
_ALLOWED_COMMANDS = ESPHOME_BUILDER_ALLOWED_COMMANDS | EDITION.builder_commands

# The Device Builder colorizes its process output and sends the escape as the
# LITERAL five characters \033[ rather than a real 0x1b byte, so matching only
# the real byte strips nothing. Both forms are handled in case the add-on's
# encoding changes.
_ANSI_RE = re.compile(r"(?:\x1b|\\033|\\x1b|\\e)\[[0-9;]*[A-Za-z]")

_TRUNCATION_MARKER = "\n... [output truncated] ...\n"

# Correlates the one command each connection sends. The API allows many in
# flight over one socket; Phoenix MCP never needs that.
_MESSAGE_ID = "1"


class BuilderError(Exception):
    """Base class for Device Builder client failures."""


class BuilderUnavailable(BuilderError):
    """The Device Builder could not be reached or did not answer in time."""


class BuilderAuthRequired(BuilderError):
    """The Device Builder wants credentials, which Phoenix MCP does not hold."""


class BuilderCommandError(BuilderError):
    """The Device Builder refused the command."""

    def __init__(self, error_code: str, details: str | None = None) -> None:
        self.error_code = error_code
        self.details = details
        super().__init__(f"{error_code}: {details}" if details else error_code)


@dataclass(frozen=True)
class BuilderResult:
    """One command's outcome.

    Request commands populate ``result``; streaming ones populate ``output`` with the final
    frame's ``success`` and ``exit_code``. The versions are from this connection's handshake.
    """

    result: Any = None
    output: str = ""
    output_truncated: bool = False
    success: bool | None = None
    exit_code: int | None = None
    server_version: str = ""
    esphome_version: str = ""


def version_mismatch_note(
    command: str, server_version: str, esphome_version: str = ""
) -> str | None:
    """Explain a failure in terms of an unverified add-on version, or None.

    None when versions agree. Appended only to an error.
    """
    differences = []
    if server_version and server_version != ESPHOME_BUILDER_VERIFIED_VERSION:
        differences.append(
            f"Device Builder {server_version} (protocol target {ESPHOME_BUILDER_VERIFIED_VERSION})"
        )
    if esphome_version and esphome_version != ESPHOME_COMPILER_VERIFIED_VERSION:
        differences.append(
            f"ESPHome compiler {esphome_version} (target {ESPHOME_COMPILER_VERIFIED_VERSION})"
        )
    if not differences:
        return None
    return (
        f"Note: this connection reports {', '.join(differences)}. "
        f"If '{command}' worked before, an upgrade may have changed its behavior."
    )


class _OutputCollector:
    """Bounded accumulator for a streaming command's output.

    Keeps the head and the tail rather than the first N characters: a validation
    failure prints the offending line at the END, which is the whole reason the
    caller asked.
    """

    def __init__(
        self, max_chars: int, head_ratio: float = 0.75, scrub: Callable[[str], str] | None = None
    ) -> None:
        self._max_chars = max_chars
        # Runs on each line before the bound, or a credential crossing the cut survives as a prefix.
        self._scrub = scrub
        # head_ratio 0 keeps only the tail, which is what a caller polling a
        # build in progress wants: the newest lines say where it has got to, and
        # the banner at the top is identical on every poll.
        self._head_ratio = head_ratio
        self._head = ""
        self._tail = ""
        self._length = 0

    def add(self, chunk: str) -> None:
        cleaned = _ANSI_RE.sub("", chunk)
        if self._scrub is not None:
            cleaned = self._scrub(cleaned)
        # The add-on sends one event per line with the terminator already
        # stripped, so concatenating verbatim collapses the run into a single
        # line. Re-terminate only when the chunk did not bring its own, which
        # leaves a server that does send them untouched.
        if cleaned and not cleaned.endswith("\n"):
            cleaned += "\n"
        self._length += len(cleaned)
        head_len = int(self._max_chars * self._head_ratio)
        if len(self._head) < head_len:
            self._head += cleaned[:head_len - len(self._head)]
        self._tail = (self._tail + cleaned[-self._max_chars:])[-self._max_chars:]

    def finish(self) -> tuple[str, bool]:
        if self._length <= self._max_chars:
            return self._tail, False
        tail_len = self._max_chars - int(self._max_chars * self._head_ratio)
        return self._head + _TRUNCATION_MARKER + (self._tail[-tail_len:] if tail_len else ""), True


def _max_chars(override: int | None) -> int:
    """Resolve an output budget, reading the constant at call time."""
    return ESPHOME_BUILDER_OUTPUT_MAX_CHARS if override is None else override


def _as_frame(raw: str) -> dict[str, Any] | None:
    """Parse one text frame, ignoring anything that is not a JSON object."""
    try:
        frame = json.loads(raw)
    except ValueError:
        return None
    return frame if isinstance(frame, dict) else None


def _raise_for_error(frame: dict[str, Any]) -> None:
    code = frame.get("error_code")
    if not isinstance(code, str):
        return
    details = frame.get("details")
    if code == "not_authenticated":
        raise BuilderAuthRequired(
            "The ESPHome Device Builder rejected the connection as unauthenticated."
        )
    raise BuilderCommandError(code, details if isinstance(details, str) else None)


async def _await_handshake(ws: aiohttp.ClientWebSocketResponse) -> tuple[str, str]:
    """Consume frames until the server's opening ServerInfoMessage.

    Returns the Builder and compiler versions, "" when absent or malformed. Nothing may be
    sent first. A Builder configured with credentials is refused here, as Phoenix holds none.
    """
    async for msg in ws:
        if msg.type is not aiohttp.WSMsgType.TEXT:
            raise BuilderUnavailable(
                "The ESPHome Device Builder closed the connection during the handshake."
            )
        frame = _as_frame(msg.data)
        if frame is None:
            continue
        if "server_version" not in frame:
            _raise_for_error(frame)
            continue
        if frame.get("requires_auth"):
            raise BuilderAuthRequired(
                "The ESPHome Device Builder requires authentication."
            )
        builder = frame.get("server_version")
        compiler = frame.get("esphome_version")
        return (
            builder if isinstance(builder, str) else "",
            compiler if isinstance(compiler, str) else "",
        )
    raise BuilderUnavailable(
        "The ESPHome Device Builder closed the connection before the handshake."
    )


async def _read_reply(
    ws: aiohttp.ClientWebSocketResponse,
    collector: _OutputCollector | None,
) -> BuilderResult:
    """Read frames for the in-flight command until it resolves."""
    async for msg in ws:
        if msg.type is not aiohttp.WSMsgType.TEXT:
            raise BuilderUnavailable(
                "The ESPHome Device Builder closed the connection mid-command."
            )
        frame = _as_frame(msg.data)
        if frame is None or frame.get("message_id") != _MESSAGE_ID:
            continue

        _raise_for_error(frame)

        event = frame.get("event")
        if event == "output":
            if collector is not None:
                data = frame.get("data")
                if isinstance(data, str):
                    collector.add(data)
            continue
        if event == "result":
            data = frame.get("data")
            payload = data if isinstance(data, dict) else {}
            output, truncated = collector.finish() if collector else ("", False)
            success = payload.get("success")
            status = payload.get("status")
            if not isinstance(success, bool) and status in ("completed", "failed", "cancelled"):
                success = status == "completed"
            code = payload.get("code", payload.get("exit_code"))
            return BuilderResult(
                result=payload,
                output=output,
                output_truncated=truncated,
                success=success if isinstance(success, bool) else None,
                exit_code=code if isinstance(code, int) and not isinstance(code, bool) else None,
            )
        if "result" in frame:
            return BuilderResult(result=frame["result"])

    raise BuilderUnavailable(
        "The ESPHome Device Builder closed the connection before answering."
    )


async def async_builder_command(
    hass: HomeAssistant,
    url: str,
    command: str,
    args: dict[str, Any],
    *,
    timeout_seconds: float,
    collect_output: bool = False,
    max_chars: int | None = None,
    head_ratio: float = 0.75,
    scrub_output: Callable[[str], str] | None = None,
) -> BuilderResult:
    """Run one allowlisted Device Builder command and return its outcome.
    ``url`` is the dashboard coordinator's base URL; ``head_ratio`` is the share of bounded
    output kept from its start; ``scrub_output`` runs on each output line before that bound.
    Raises BuilderUnavailable, BuilderAuthRequired or BuilderCommandError.
    """
    if command not in _ALLOWED_COMMANDS:
        # Before any network work: this is the allowlist boundary, not a hint.
        raise ValueError(f"Command not allowed for the Device Builder client: {command}")

    session = _builder_session(hass)
    collector = _OutputCollector(_max_chars(max_chars), head_ratio, scrub_output) if collect_output else None
    endpoint = f"{url.rstrip('/')}/ws"

    try:
        async with asyncio.timeout(timeout_seconds):
            ws = await session.ws_connect(endpoint)
            try:
                version, compiler_version = await _await_handshake(ws)
                await ws.send_str(
                    json.dumps({
                        "command": command,
                        "message_id": _MESSAGE_ID,
                        "args": args,
                    })
                )
                try:
                    reply = await _read_reply(ws, collector)
                except BuilderCommandError as err:
                    # An add-on that lacks this command says so in its own words,
                    # which would read as a Phoenix bug without the version.
                    note = version_mismatch_note(command, version, compiler_version)
                    if note is None:
                        raise
                    raise BuilderCommandError(
                        err.error_code, f"{err.details} {note}".strip()
                    ) from err
                return replace(reply, server_version=version, esphome_version=compiler_version)
            finally:
                await ws.close()
    except TimeoutError as err:
        raise BuilderUnavailable(
            f"The ESPHome Device Builder did not answer within {timeout_seconds:.0f}s."
        ) from err
    except (aiohttp.ClientError, OSError) as err:
        _LOGGER.debug("ESPHome Device Builder request failed: %s", err)
        raise BuilderUnavailable("The ESPHome Device Builder could not be reached.") from err


def collect_output_lines(
    lines: Any, max_chars: int | None = None, *, head_ratio: float = 0.75,
    scrub_output: Callable[[str], str] | None = None,
) -> tuple[str, bool]:
    """Normalize output delivered as a list, through the same collector as frames."""
    collector = _OutputCollector(_max_chars(max_chars), head_ratio, scrub_output)
    for line in lines if isinstance(lines, list) else []:
        collector.add(str(line))
    return collector.finish()


async def _collect_until(
    ws: aiohttp.ClientWebSocketResponse,
    collector: _OutputCollector,
    seconds: float,
) -> None:
    """Read output frames until the capture window closes.

    Reaching the deadline is the normal end, so that TimeoutError is swallowed; an error frame
    raises. A stream that closes first says nothing about the device: with output it is marked as cut
    short, without any it raises. Streams are registered under the originating message_id.
    """
    received = False
    try:
        async with asyncio.timeout(seconds):
            async for msg in ws:
                if msg.type is not aiohttp.WSMsgType.TEXT:
                    break
                frame = _as_frame(msg.data)
                if frame is None or frame.get("message_id") != _MESSAGE_ID:
                    continue
                _raise_for_error(frame)
                if frame.get("event") == "output":
                    data = frame.get("data")
                    if isinstance(data, str):
                        received = True
                        collector.add(data)
    except TimeoutError:
        return
    if not received:
        raise BuilderUnavailable("The ESPHome Device Builder closed the stream before the capture ended.")
    collector.add("\n[The Device Builder closed the stream before the capture ended.]\n")


async def _stop_stream(ws: aiohttp.ClientWebSocketResponse) -> None:
    """End the stream server-side first, or the device logs CONNECTION_CLOSED; best-effort."""
    try:
        await ws.send_str(
            json.dumps({
                "command": "devices/stop_stream",
                "message_id": "2",
                "args": {"stream_id": _MESSAGE_ID},
            })
        )
    except (aiohttp.ClientError, OSError, RuntimeError):
        _LOGGER.debug("ESPHome stream stop failed; closing anyway", exc_info=True)


async def async_builder_capture(
    hass: HomeAssistant,
    url: str,
    command: str,
    args: dict[str, Any],
    *,
    capture_seconds: float,
    max_chars: int | None = None,
    scrub_output: Callable[[str], str] | None = None,
) -> BuilderResult:
    """Collect a bounded window of an open-ended stream, then close.

    devices/logs never sends a ``result`` frame, so the window is the request; it ends with
    devices/stop_stream. Returns what arrived before the deadline; empty is a normal outcome.
    """
    if command not in _ALLOWED_COMMANDS:
        # Before any network work, exactly as in async_builder_command.
        raise ValueError(f"Command not allowed for the Device Builder client: {command}")

    session = _builder_session(hass)
    collector = _OutputCollector(_max_chars(max_chars), scrub=scrub_output)

    try:
        # The connect and handshake get the normal request budget on top of the
        # capture window, so a slow add-on cannot eat the window the caller asked
        # for. The inner deadline in _collect_until always expires first.
        async with asyncio.timeout(ESPHOME_BUILDER_REQUEST_TIMEOUT_SECONDS + capture_seconds):
            ws = await session.ws_connect(f"{url.rstrip('/')}/ws")
            try:
                version, compiler_version = await _await_handshake(ws)
                await ws.send_str(
                    json.dumps({
                        "command": command,
                        "message_id": _MESSAGE_ID,
                        "args": args,
                    })
                )
                try:
                    await _collect_until(ws, collector, capture_seconds)
                except BuilderCommandError as err:
                    note = version_mismatch_note(command, version, compiler_version)
                    if note is None:
                        raise
                    raise BuilderCommandError(
                        err.error_code, f"{err.details} {note}".strip()
                    ) from err
                await _stop_stream(ws)
            finally:
                await ws.close()
    except TimeoutError as err:
        raise BuilderUnavailable(
            "The ESPHome Device Builder did not start the stream in time."
        ) from err
    except (aiohttp.ClientError, OSError) as err:
        _LOGGER.debug("ESPHome Device Builder stream failed: %s", err)
        raise BuilderUnavailable("The ESPHome Device Builder could not be reached.") from err

    output, truncated = collector.finish()
    return BuilderResult(
        output=output, output_truncated=truncated,
        server_version=version, esphome_version=compiler_version,
    )
