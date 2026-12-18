"""The Health model: which chat account and model a scan's reviews use, and the errors that stop a scan.

The Health Settings choice comes first; when its account is gone or has no model, the account and
model Agent Chat uses take over. A review call that ends on a provider error (a rate limit, a
network failure, a refused key) stops the whole scan: a report judged by half a review would read
as complete. An answer that only fails to be the JSON asked for leaves its findings as the rules
made them, as before.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
import logging
from typing import Any

from homeassistant.core import HomeAssistant

from ..agent_turn import TURN_AUTHORITY_LOST, TURN_OUTCOME_UNKNOWN, TURN_PROVIDER_ERROR
from ..conversation_log import record_current, record_health_step, record_identity, recorded_turn, recorder
from ..helpers import log_internal_failure
from ..llm.accounts import _get_secret_store, provider_purpose
from ..provider_constants import AGENT_CHAT_LOCAL_SERVER_KINDS
from ..routing.decision_types import DecisionError

# Provider error codes grouped under the reason the panel names.
_REASONS = {
    "rate_limit": "rate_limit",
    "network": "network", "upstream": "network", "provider_slow": "network", "provider_silent": "network",
    "provider_transient": "network", "provider_incomplete": "network",
    "auth": "auth", "unauthorized": "auth", "gemini_project_refused": "auth",
    "quota": "quota", "billing_setup": "quota", "plan_limit": "quota", "plan_required": "quota",
    "provider_context_limit": "too_large", "request_over_minute_limit": "too_large",
    "deployment_over_minute_limit": "too_large",
}


_LOGGER = logging.getLogger(__name__)
# Failures a moment later may not repeat: a dropped or cut-short stream, a garbled reply, a busy
# provider. One more try after a pause, before the scan stops. A call that ran out of time is not
# tried again: it already waited its whole limit.
RETRIED_CODES = frozenset({"rate_limit", "network", "upstream", "provider_silent", "provider_transient",
                           "provider_incomplete", "provider_malformed"})
REVIEW_RETRY_SECONDS = 15


async def review_turn(call: Callable[[], Awaitable[Any]]) -> Any:
    """One review call, tried once more after a pause when it failed in a way that may not repeat."""
    turn = await call()
    code = str(getattr(turn, "detail_code", "") or "")
    if getattr(turn, "outcome", None) == TURN_PROVIDER_ERROR and code in RETRIED_CODES:
        _LOGGER.info("Health review call failed (%s); trying once more", code)
        await asyncio.sleep(REVIEW_RETRY_SECONDS)
        turn = await call()
    return turn


def turn_reply(turn: Any) -> str | None:
    """What the model answered in one review call, for the Conversation Log."""
    return getattr(turn, "text", None) or None


@recorded_turn("health", "prompt", transform=lambda answer, call: call.get("reply", turn_reply)(answer))
async def _recorded_review(data: Any, key: Any, cfg: Any, prompt: Any, call: Callable[[], Awaitable[Any]],
                           reply: Callable[[Any], Any] = turn_reply, step: str = "") -> Any:
    """Run one Health model call as its own Conversation Log entry, with its key, provider, model and step."""
    record_identity(access_key=key, config=cfg)
    record_health_step(step)
    answer = await call()
    outcome = getattr(answer, "outcome", None)
    if isinstance(outcome, str):
        record_current("turn_outcome", {"outcome": outcome})
    return answer


async def recorded_review(data: Any, key: Any, cfg: Any, step: str, prompt: Any, call: Callable[[], Awaitable[Any]],
                          reply: Callable[[Any], Any] = turn_reply) -> Any:
    """Run one Health model call, recorded in the Conversation Log as a Health Checkup entry.

    The entry keeps what was sent, the model's answer, the Health key, the account's provider and
    model, and ``step``, one of ``HEALTH_LOG_STEPS``, which the panel shows as the entry's name in
    place of the data sent. A call that ends without an answer records its outcome, so the entry
    reads as failed. A log that cannot be opened leaves the call unrecorded, never failed. The
    checkup's own tool calls involve no model and are not logged here.
    """
    try:
        recorder(data)
    except Exception as error:
        log_internal_failure(_LOGGER, "health_review_log", error)
        return await call()
    return await _recorded_review(data, key, cfg, prompt, call, reply, step)


def decision_guard(data: Any) -> Callable[[], None]:
    """A DecisionProvider request guard that refuses a Health request once the kill switch is on."""
    def guard() -> None:
        if data.store.get_settings().kill_switch:
            raise DecisionError("authority_unavailable")

    return guard


class HealthModelError(Exception):
    """A model call that stops the scan; ``reason`` names the panel's sentence."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(reason)
        self.reason = reason
        # The provider's own words, for an administrator; never shown to the model.
        self.detail = detail[:300]


def stop_on_failure(turn: Any) -> None:
    """Raise HealthModelError when a review call ended without an answer for a reason that stops the scan."""
    outcome = getattr(turn, "outcome", None)
    if outcome == TURN_AUTHORITY_LOST:
        raise HealthModelError("access_ended")
    if outcome in (TURN_PROVIDER_ERROR, TURN_OUTCOME_UNKNOWN):
        code = str(getattr(turn, "detail_code", "") or "")
        raise HealthModelError(_REASONS.get(code, "provider_error"),
                               " ".join(part for part in (code, str(getattr(turn, "detail", "") or "")) if part))


async def health_model(hass: HomeAssistant, data: Any, chat_instance: str,
                       chat_model: str | None) -> tuple[str, str | None] | None:
    """The account and model a scan's reviews use now: Health Settings' choice, else Agent Chat's; None when neither resolves."""
    store = await _get_secret_store(hass)
    settings = data.health_store.settings
    for instance_id, model in ((settings.instance_id, settings.model or None), (chat_instance, chat_model or None)):
        if not instance_id:
            continue
        cfg = store.resolve(instance_id, model)
        if cfg is not None and cfg.model:
            return instance_id, model
    return None


# How long a model review is expected to take before this account and model have finished one: a
# server the operator runs at home is usually much slower than a hosted model.
REVIEW_EXPECTED_SECONDS = 240
REVIEW_EXPECTED_LOCAL_SECONDS = 900


async def serves_one_at_a_time(hass: HomeAssistant, instance_id: str) -> bool:
    """Whether the account is a local server, which answers one request at a time."""
    store = await _get_secret_store(hass)
    return str((store.get(instance_id) or {}).get("kind") or "") in AGENT_CHAT_LOCAL_SERVER_KINDS


async def review_calls(kind: str, calls: list[Callable[[], Awaitable[Any]]],
                       stop_on: type[Exception] | None = None) -> list[Any]:
    """Each call's result or exception, in order, as gather with return_exceptions gives them.

    A local server's calls run one after another, and an exception of type stop_on ends that run.
    Hosted providers get them together.
    """
    # Ollama and llama.cpp answer one request at a time by default: sent together, every call after
    # the first sends nothing while it waits its turn, and the silence bound ends it.
    if kind not in AGENT_CHAT_LOCAL_SERVER_KINDS:
        return list(await asyncio.gather(*(call() for call in calls), return_exceptions=True))
    results: list[Any] = []
    for call in calls:
        try:
            results.append(await call())
        except Exception as exc:  # gathered the same way: each caller judges its own failures
            results.append(exc)
            if stop_on is not None and isinstance(exc, stop_on):
                break
    return results


async def first_review_seconds(hass: HomeAssistant, instance_id: str) -> float:
    """The first guess at a review's length for this account, before it has finished one."""
    store = await _get_secret_store(hass)
    kind = str((store.get(instance_id) or {}).get("kind") or "")
    return REVIEW_EXPECTED_LOCAL_SECONDS if kind in AGENT_CHAT_LOCAL_SERVER_KINDS else REVIEW_EXPECTED_SECONDS


async def chat_accounts(hass: HomeAssistant) -> int:
    """How many chat provider accounts are set up; a Health checkup needs one."""
    store = await _get_secret_store(hass)
    return sum(1 for item in store.list_instances() if provider_purpose(str(item.get("kind"))) == "conversation")
