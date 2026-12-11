"""Durable aggregate turn accounting for Phoenix Chat, Voice and AI Task Evaluate, without transcripts."""
from __future__ import annotations

import asyncio
from contextvars import ContextVar
import re
from copy import deepcopy
from dataclasses import dataclass, field
from functools import wraps
from typing import Any
from uuid import uuid4

from homeassistant.util.dt import utcnow

from ..const import TIME_CONTEXT_LEAD, TURN_DELIVERED_EVENT
from .routing_tables import ROUTING_STATISTICS_OUTCOMES, ROUTING_STATISTICS_SURFACES
from ..conversation_log import routing_span, record_current
from ..time_text import parse_datetime


def _empty() -> dict:
    return {"since": utcnow().isoformat(), "generation": uuid4().hex,
            "outcomes": dict.fromkeys(ROUTING_STATISTICS_OUTCOMES, 0), "provider_turns": 0,
            "decision_usage": _usage(), "provider_usage": _usage()}


def _usage() -> dict:
    return dict.fromkeys(("requests", "reports", "input_tokens", "output_tokens"), 0)


def _valid_count(value: Any) -> bool:
    return type(value) is int and 0 <= value <= 2**53 - 1


class RoutingStatistics:
    """Only fixed counters persist; resets invalidate in-flight turns for that surface."""

    def __init__(self, store=None):
        self.store = store
        self.surfaces = {surface: _empty() for surface in ROUTING_STATISTICS_SURFACES}
        self.lock = asyncio.Lock()
        self.revision = 0
        self.saved_revision = 0

    async def async_load(self) -> None:
        raw = await self.store.async_load() if self.store else None
        if not isinstance(raw, dict):
            return
        for surface in ROUTING_STATISTICS_SURFACES:
            row = raw.get(surface)
            if not isinstance(row, dict) or not isinstance(row.get("since"), str) or parse_datetime(row["since"]) is None:
                continue
            fresh = _empty()
            fresh["since"] = row["since"]
            fresh["provider_turns"] = row.get("provider_turns", 0) if _valid_count(row.get("provider_turns")) else 0
            for group in ("outcomes", "decision_usage", "provider_usage"):
                values = row.get(group, {})
                if isinstance(values, dict):
                    for key in fresh[group]:
                        if _valid_count(values.get(key)):
                            fresh[group][key] = values[key]
            self.surfaces[surface] = fresh

    def summary(self) -> dict:
        return {surface: {k: deepcopy(v) for k, v in row.items() if k != "generation"}
                for surface, row in self.surfaces.items()}

    async def async_save(self) -> None:
        async with self.lock:
            if self.store and self.saved_revision != self.revision:
                revision = self.revision
                await self.store.async_save(self.summary())
                self.saved_revision = revision

    async def async_reset(self, surface: str | None = None) -> None:
        async with self.lock:
            proposed = deepcopy(self.surfaces)
            for name in (ROUTING_STATISTICS_SURFACES if surface is None else (surface,)):
                proposed[name] = _empty()
            if self.store:
                await self.store.async_save({name: {k: v for k, v in row.items() if k != "generation"}
                                             for name, row in proposed.items()})
            for name in (ROUTING_STATISTICS_SURFACES if surface is None else (surface,)):
                self.surfaces[name] = proposed[name]
            self.revision += 1

    async def async_wipe(self) -> None:
        async with self.lock:
            if self.store:
                await self.store.async_remove()
            self.surfaces = {surface: _empty() for surface in ROUTING_STATISTICS_SURFACES}
            self.revision += 1
            self.saved_revision = self.revision

    def finish(self, turn: TurnStatistics) -> None:
        row = self.surfaces[turn.surface]
        if row["generation"] != turn.generation:
            return
        outcome = ("cancelled" if turn.cancelled else "refused" if turn.refused else "failed" if turn.failed
                   else "pending" if turn.pending else turn.route if turn.completed else "failed")
        if turn.provider_used and outcome in ("local", "decision"):
            outcome = "provider"
        # A question about the target ends no command: the reply to it carries the outcome.
        if not turn.asks_target or turn.cancelled or turn.failed:
            row["outcomes"][outcome] += 1
        row["provider_turns"] += int(turn.provider_used)
        for group in ("decision_usage", "provider_usage"):
            for key, value in getattr(turn, group).items():
                row[group][key] += value
        self.revision += 1


@dataclass
class TurnStatistics:
    surface: str
    generation: str
    route: str = "provider"
    completed: bool = False
    failed: bool = False
    cancelled: bool = False
    pending: bool = False
    refused: bool = False
    provider_used: bool = False
    asks_target: bool = False
    closed: bool = False
    decision_usage: dict = field(default_factory=_usage)
    provider_usage: dict = field(default_factory=_usage)

    def usage(self, group: str, body: Any, *, started: bool = False) -> None:
        if self.closed:
            return
        values = getattr(self, group)
        if not started:
            values["requests"] += 1
        if isinstance(body, dict) and all(_valid_count(body.get(k)) for k in ("input_tokens", "output_tokens")):
            values["reports"] += 1
            for key in ("input_tokens", "output_tokens"):
                values[key] += body[key]


_current: ContextVar[TurnStatistics | None] = ContextVar("phoenix_routing_statistics", default=None)


def local_result(reply: Any, route: str) -> None:
    record_current("routing", {"route": route, "outcome": reply.outcome})
    turn = _current.get()
    if turn is not None:
        turn.route = route
        turn.pending = bool(reply.pending)
        turn.completed = reply.statistics_completed
        turn.cancelled = reply.outcome == "cancelled"
        turn.asks_target = reply.asks_target
        turn.failed = not (turn.pending or turn.completed or turn.cancelled or turn.asks_target)


def voice_result(outcome: str, pending: bool, has_text: bool) -> None:
    record_current("turn_outcome", {"outcome": outcome, "pending": pending})
    turn = _current.get()
    if turn is not None:
        turn.pending = pending
        turn.completed = outcome == "ok" and has_text
        turn.failed = not turn.completed and not pending


def evaluation_result(outcome: str) -> None:
    """Record how an Evaluate call ended: answered, refused or failed. Cancellation is the wrapper's."""
    turn = _current.get()
    if turn is not None and turn.surface == "ai_task":
        turn.route = "decision"
        turn.completed = outcome == "answered"
        turn.refused = outcome == "refused"
        turn.failed = outcome == "failed"


def begin_decision(scope: str) -> TurnStatistics | None:
    turn = _current.get()
    if turn is not None and not turn.closed and scope in (turn.surface, f"tool_{turn.surface}", f"{turn.surface}_evaluate"):
        turn.decision_usage["requests"] += 1
        return turn
    return None


def end_decision(turn: TurnStatistics | None, body: Any) -> None:
    if turn is not None:
        turn.usage("decision_usage", body.get("usage") if isinstance(body, dict) else None, started=True)


def decision_usage(scope: str, body: Any) -> None:
    end_decision(begin_decision(scope), body)


_TEXT_BLOCKS = frozenset({"text", "input_text"})
_FILE_BLOCKS = frozenset({"image", "image_url", "input_image"})
# The time note as Phoenix writes it (agent_turn._agentcli_time_context): one line that ends the
# message and closes its bracket. A marker the user typed with more text after it is not one.
_TIME_NOTE_RE = re.compile(r"(?:\A|\n\n)" + re.escape(TIME_CONTEXT_LEAD.lstrip("\n")) + r"[^\n\]]*+\]\Z")


def _without_suffix(text: str, note: str | None) -> str:
    """The text less a note Phoenix joined on at its end, or the whole text when it is not there."""
    if note is None:
        return text
    if text == note:
        return ""
    return text.removesuffix("\n\n" + note)


def _without_time_note(text: str) -> str:
    match = _TIME_NOTE_RE.search(text)
    return text if match is None else text[:match.start()]


def _user_text(last: Any, added_note: str | None = None) -> str | None:
    """The words the user sent in a request's last message; None for a tool-result round.

    Images and files are left out, and a message holding anything but text and images is not the user's.
    What Phoenix adds at the message's end is left out too, as text or as its own block: the
    ``added_note`` of a closing round, then the turn's time note. Text the user typed stays whole.
    """
    if not isinstance(last, dict) or last.get("role") != "user":
        return None
    content = last.get("content")
    if isinstance(content, list):
        blocks = [block for block in content if isinstance(block, dict)]
        if len(blocks) != len(content) or any(block.get("type") not in _TEXT_BLOCKS | _FILE_BLOCKS for block in blocks):
            return None
        texts = [block["text"] for block in blocks
                 if block.get("type") in _TEXT_BLOCKS and isinstance(block.get("text"), str)]
        if texts and added_note is not None and texts[-1] == added_note:
            texts.pop()
        if texts:
            texts[-1] = _without_time_note(texts[-1])
        content = "\n\n".join(text for text in texts if text)
    elif isinstance(content, str):
        content = _without_time_note(_without_suffix(content, added_note))
    if not isinstance(content, str):
        return None
    return content or None


async def provider_events(events, *, config=None, messages=None, added_note: str | None = None):
    """Replace cumulative usage within each actual request, then add requests once.

    ``added_note`` is text Phoenix joined to the last message for this request, kept out of the
    receipt's user text.
    """
    turn = _current.get()
    usage = None
    if turn is not None:
        turn.provider_used = True
        turn.route = "provider"
        turn.provider_usage["requests"] += 1
    # Record the message shape and the user's own words. Never copy provider envelopes,
    # instructions, tool definitions or private reasoning.
    last = messages[-1] if messages else {}
    content = last.get("content")
    tool_results = last.get("role") == "tool" or (last.get("role") == "user" and isinstance(content, list)
        and any(isinstance(block, dict) and block.get("type") == "tool_result" for block in content))
    text = _user_text(last, added_note)
    with routing_span("provider", provider=getattr(config, "kind", None), model=getattr(config, "model", None),
                      purpose="tool_results" if tool_results else "conversation", message_count=len(messages or []),
                      text_characters=0, tool_call_count=0, **({"input": {"text": text}} if text else {})) as receipt:
        try:
            async for event in events:
                if event.get("type") == "usage_update":
                    usage = event
                if event.get("type") == "text_delta" and isinstance(event.get("text"), str):
                    receipt["text_characters"] += len(event["text"])
                if event.get("type") == "tool_use_complete":
                    receipt["tool_call_count"] += 1
                if event.get("type") == "message_done":
                    receipt["result"] = "completed"
                    receipt["stop_reason"] = event.get("stop_reason")
                # agentcli.EV_ERROR and EV_INVALID_TOOLS; imported names would be circular.
                if event.get("type") in ("provider_error", "invalid_tool_calls"):
                    receipt["result"] = "failed"
                    receipt["reason"] = event.get("code", "provider_error")
                    if event.get("status"):
                        receipt["http_status"] = event["status"]
                    if event.get("provider_detail"):
                        # Already clipped and scrubbed by the provider adapter.
                        receipt["provider_detail"] = event["provider_detail"]
                    if event.get("provider_code"):
                        receipt["provider_code"] = event["provider_code"]
                yield event
        finally:
            if receipt["result"] == "running":
                receipt["result"] = "interrupted"
            await events.aclose()
            if turn is not None:
                turn.usage("provider_usage", usage, started=True)


def tracked_turn(surface: str):
    """Observe the existing boundary without changing dispatch or response behavior."""
    def decorate(function):
        @wraps(function)
        async def wrapped(*args, **kwargs):
            data = kwargs.get("data") if "data" in kwargs else args[1]
            stats = getattr(data, "routing_statistics", None)
            if stats is None:
                return await function(*args, **kwargs)
            turn = TurnStatistics(surface, stats.surfaces[surface]["generation"])
            context = _current.set(turn)
            delivered = False
            if surface == "chat":
                emit = kwargs["emit"]
                cancel = kwargs.get("cancel")
                async def observed(event, payload):
                    nonlocal delivered
                    if event == "error":
                        turn.cancelled = payload.get("code") == "cancelled"
                        turn.failed = not turn.cancelled
                    elif event == "approval_required":
                        turn.pending = True
                    elif event == "approval_resolved":
                        turn.pending = False
                    elif event == "done":
                        turn.completed = turn.completed or (turn.provider_used and payload.get("stop_reason") == "end_turn")
                    elif event == "continue_required" or (event == "notice" and payload.get("code") == "empty_turn"):
                        turn.failed = True
                    await emit(event, payload)
                    delivered = delivered or (event == TURN_DELIVERED_EVENT and not (cancel is not None and cancel.is_set()))
                kwargs["emit"] = observed
            try:
                return await function(*args, **kwargs)
            except asyncio.CancelledError:
                # A client leaving after a delivered turn does not cancel it.
                turn.cancelled = turn.cancelled or not delivered
                raise
            except BaseException:
                turn.failed = True
                raise
            finally:
                turn.closed = True
                _current.reset(context)
                stats.finish(turn)
        return wrapped
    return decorate


def untracked_turn(function):
    """AI Task cannot inherit a surrounding Voice/Chat accounting context."""
    @wraps(function)
    async def wrapped(*args, **kwargs):
        context = _current.set(None)
        try:
            return await function(*args, **kwargs)
        finally:
            _current.reset(context)
    return wrapped
