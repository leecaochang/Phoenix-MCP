"""Phoenix MCP as a Home Assistant conversation agent.

A conversation entity on Phoenix's conversation platform (conversation.py), present while the
voice agent is fully configured, that drives Assist with Phoenix's own model loop: the
counterpart to the llm.API bridge in assist_api.py. Assist pipelines name it by its entity ID;
one that still names the config entry, as before the entity existed, is moved to it.

Every tool dispatches through tool_dispatch._dispatch_mcp, so scope, guardrails, approvals and audit
apply. A confirm-gated action degrades to queued and a turn never blocks. The key, provider
and model are GlobalSettings.voice_agent_*.
"""
from __future__ import annotations

from contextvars import ContextVar
from copy import deepcopy

import logging
import re
from typing import Any, Literal

from homeassistant.const import MATCH_ALL
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import entity_registry as er, intent
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from uuid import uuid4

from .agent_chat import async_run_voice_turn
from .agent_turn import _current_dispatch_access_key
from .catalog_text import LocalizedReason, spoken_sentences, voice_text
from .const import DOMAIN, VOICE_MAX_SPOKEN_CHARS
from .helpers import log_fail_open
from .helpers import instance_base_url as _base_url
from .home_companion import is_companion
from .device_hint import speaking_for
from .household_authority import household_scope
from .llm.accounts import _get_secret_store
from .llm.factory import build_provider
from .request_authority import AuthorityChangedError, acting_model_scope, household_authority, note_acting_model
from .routing.command_clarification import (
    async_clarification_reply, clarification_binding, clarification_prompt, is_clarification_cancel,
)
from .routing.command_execution import (
    async_execute_command_plan, async_execute_local_command, LocalCommandReply,
)
from .routing.command_routing import (
    RoutingAuthority, async_evaluate_command, effective_routing_mode,
)
from .routing.decision_shadow import async_preview_decision
from .routing.voice_context import capture_voice_origin

_LOGGER = logging.getLogger(__name__)

_MARKDOWN_FENCE_LINE_RE = re.compile(
    r"^[ \t]*(?:```+|~~~+)(?:[A-Za-z0-9_.+-]+)?[ \t]*$", re.MULTILINE
)
# Spans are bounded, as each opening mark otherwise scans the rest of the reply, which makes
# unclosed marks quadratic. Marks around a longer span are removed one by one instead.
_MARKDOWN_SPAN = 300
_MARKDOWN_URL = 1000
_MARKDOWN_IMAGE_RE = re.compile(rf"!\[([^\]]{{0,{_MARKDOWN_SPAN}}})\]\([^\n)]{{0,{_MARKDOWN_URL}}}\)")
_MARKDOWN_LINK_RE = re.compile(rf"\[([^\]]{{1,{_MARKDOWN_SPAN}}})\]\([^\n)]{{0,{_MARKDOWN_URL}}}\)")
_MARKDOWN_HEADING_RE = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+", re.MULTILINE)
_MARKDOWN_QUOTE_RE = re.compile(r"^[ \t]{0,3}>[ \t]?", re.MULTILINE)
_MARKDOWN_BULLET_RE = re.compile(r"^[ \t]*[-+*][ \t]+", re.MULTILINE)
_MARKDOWN_RULE_RE = re.compile(r"^[ \t]*(?:[-*_][ \t]*){3,}$", re.MULTILINE)
_MARKDOWN_STRONG_RE = re.compile(rf"(\*\*|__)(?=\S)(.{{1,{_MARKDOWN_SPAN}}}?)(?<=\S)\1", re.DOTALL)
_MARKDOWN_EMPHASIS_RE = re.compile(
    rf"(?<!\w)([*_])(?=\S)(.{{1,{_MARKDOWN_SPAN}}}?)(?<=\S)\1(?!\w)", re.DOTALL
)
_MARKDOWN_STRIKE_RE = re.compile(rf"~~(?=\S)(.{{1,{_MARKDOWN_SPAN}}}?)(?<=\S)~~", re.DOTALL)
_MARKDOWN_ESCAPE_RE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!>|])")


def _spoken_text(text: str) -> str:
    """Remove common visual Markdown syntax before handing text to TTS."""
    spoken = _MARKDOWN_RULE_RE.sub("", text)
    spoken = _MARKDOWN_FENCE_LINE_RE.sub("", spoken)
    spoken = _MARKDOWN_IMAGE_RE.sub(r"\1", spoken)
    spoken = _MARKDOWN_LINK_RE.sub(r"\1", spoken)
    spoken = _MARKDOWN_HEADING_RE.sub("", spoken)
    spoken = _MARKDOWN_QUOTE_RE.sub("", spoken)
    spoken = _MARKDOWN_BULLET_RE.sub("", spoken)
    spoken = _MARKDOWN_ESCAPE_RE.sub(r"\1", spoken)
    spoken = _MARKDOWN_STRIKE_RE.sub(r"\1", spoken)
    spoken = _MARKDOWN_STRONG_RE.sub(r"\2", spoken)
    spoken = _MARKDOWN_EMPHASIS_RE.sub(r"\2", spoken)
    spoken = spoken.replace("`", "")
    spoken = re.sub(r"[*_~]{2,}", "", spoken)
    spoken = re.sub(r"(?<![ \t])[ \t]+\n", "\n", spoken)
    spoken = re.sub(r"\n{3,}", "\n\n", spoken)
    return spoken.strip()


def _speakable(text: str, language: object = None) -> str:
    """A reply as speech: at most the spoken limit, saying so when cut, without Markdown."""
    if len(text) <= VOICE_MAX_SPOKEN_CHARS:
        return _spoken_text(text)
    return spoken_sentences([_spoken_text(text[:VOICE_MAX_SPOKEN_CHARS]), voice_text(language, "answer_truncated")],
                            language)


# conversation is a declared after-dependency, and routing_tables needs the intents
# package it brings. This guard only keeps the agent class undefined when the
# component itself fails to import (same feature-detect as assist_api).
try:
    from homeassistant.components import conversation as _conversation

    _CONVERSATION_AVAILABLE = True
except ImportError:  # pragma: no cover - conversation absent only in broken envs
    _conversation = None  # type: ignore[assignment]
    _CONVERSATION_AVAILABLE = False


from .routing.routing_statistics import tracked_turn, local_result


from .conversation_log import recorded_turn, record_identity
from .component_guard import require_component


# How a turn's spoken reply invites an answer, filled while one voice turn runs: "target" when
# Phoenix asked which entity was meant, "model" when the reply is the model's own text.
_reply_kind: ContextVar[list[str] | None] = ContextVar("phoenix_voice_reply_kind", default=None)


def _note_reply(kind: str) -> None:
    holder = _reply_kind.get()
    if holder is not None:
        holder.append(kind)


def _keeps_listening(kinds: list[str], speech: str) -> bool:
    """Whether the satellite should listen again without the wake word.

    Phoenix's own target question always does. A model reply follows Home Assistant's rule for
    every LLM agent (``ChatLog.continue_conversation``: the reply ends in a question mark), read
    from Core so the punctuation it accepts stays Core's. A pending approval does not: nobody
    answers it by voice.
    """
    if "target" in kinds:
        return True
    if "model" not in kinds or not speech:
        return False
    log = _conversation.ChatLog(None, "", content=[_conversation.AssistantContent(agent_id="", content=speech)])  # type: ignore[arg-type]
    return bool(log.continue_conversation)


# The log keeps what the speaker heard, in the conversation's language.
@acting_model_scope
@recorded_turn("voice", "user_text", transform=lambda text, call: _speakable(text, call.get("language")))
async def async_voice_answer(
    hass: HomeAssistant, data: Any, user_text: str, *,
    include_review_hint: bool = False, language: object = None,
    satellite_id: object = None, device_id: object = None,
    conversation_id: object = None, context: Context | None = None,
) -> str:
    """Run one voice turn inside the requesting HA user's authority scope.

    A change to that user mid-turn ends the turn with the "access key unavailable" sentence.
    """

    try:
        async with household_scope(hass, context):
            with speaking_for(device_id):
                return await _async_voice_answer(
                    hass, data, user_text, include_review_hint=include_review_hint,
                    language=language, satellite_id=satellite_id, device_id=device_id,
                    conversation_id=conversation_id,
                )
    except AuthorityChangedError:
        return voice_text(language, "access_key_unavailable")


@tracked_turn("voice")
async def _async_voice_answer(
    hass: HomeAssistant,
    data: Any,
    user_text: str,
    *,
    include_review_hint: bool = False,
    language: object = None,
    satellite_id: object = None,
    device_id: object = None,
    conversation_id: object = None,
) -> str:
    """Resolve config, key and provider, then route or run the gated voice loop.

    A failure degrades to a spoken sentence, in the conversation's language or English.
    ``include_review_hint`` passes through to the model loop; local commands need no hint.
    """

    settings = data.store.get_settings()
    if (
        not data.ready
        or data.shutting_down
        or settings.kill_switch
        or not settings.voice_agent_enabled
    ):
        return voice_text(language, "unavailable")
    if not (settings.voice_agent_access_key_id and settings.voice_agent_provider_id):
        return voice_text(language, "not_configured")

    # Re-resolve the access key every turn (never cache it). This also zeroes the
    # inline-confirm wait, so a confirm gate returns pending immediately and the
    # loop reports it queued instead of blocking the turn.
    access_key = _current_dispatch_access_key(data, settings.voice_agent_access_key_id)
    if access_key is None:
        return voice_text(language, "access_key_unavailable")


    routing_mode = effective_routing_mode(settings)
    authority = RoutingAuthority.capture(data, access_key) if routing_mode in ("local_shadow", "local", "hybrid") else None
    store = await _get_secret_store(hass)
    cfg = store.resolve(settings.voice_agent_provider_id, settings.voice_agent_model or None)
    if cfg is None or not cfg.model:
        return voice_text(language, "not_configured")

    record_identity(access_key=access_key, config=cfg)

    if authority is not None and not is_companion(access_key):
        if authority.current(hass) is None:
            return voice_text(language, "access_key_unavailable")
        origin = capture_voice_origin(hass, satellite_id, device_id)
        context: dict[str, Any] = {'voice_origin': origin} if origin is not None else {}
        can_clarify = routing_mode in ('local', 'hybrid') and isinstance(conversation_id, str) and 0 < len(conversation_id) <= 128
        # The conversation ID is client-chosen, so a pending choice also belongs to the HA user who asked.
        household = household_authority.get()
        conversation = ['voice', conversation_id, satellite_id, device_id, household.user_id if household else None]
        binding = clarification_binding(hass, authority, language, origin)
        pending = data.command_routing.clarifications.consume(conversation, binding) if can_clarify else None
        if pending is not None:
            selected, reply = await async_clarification_reply(hass, data, access_key, pending, user_text,
                language if isinstance(language, str) else 'en', ingress='voice', voice_origin=origin)
            access_key = authority.current(hass)
            if access_key is None:
                return voice_text(language, 'access_key_unavailable')
            if reply is not None:
                if not pending.get('_expired') and is_clarification_cancel(user_text):
                    local_result(LocalCommandReply(reply, 'cancelled'), 'local')
                return reply
            if selected is not None:
                answer = await async_execute_local_command(hass, data, access_key, selected, authority,
                    _base_url(hass), language=language)
                return answer if answer is not None else voice_text(language, 'local_clarification_expired')
        if can_clarify:
            context['clarify'] = True
        observation = await async_evaluate_command(hass, data, access_key, user_text, language or "en", **context)
        access_key = authority.current(hass)
        if access_key is None or observation['reason'] == 'authority_changed':
            return voice_text(language, "access_key_unavailable")
        if can_clarify and observation.get('_clarification') is not None:
            pending = observation['_clarification']
            data.command_routing.clarifications.remember(conversation, binding, pending)
            question = LocalCommandReply(clarification_prompt(language, pending), asks_target=True)
            local_result(question, 'local')
            _note_reply("target")
            return question.text
        data.command_routing.observe(observation)
        # Preserve the ordinary voice loop, including its zero inline wait.
        access_key = _current_dispatch_access_key(data, access_key.id)
        if access_key is None:
            return voice_text(language, "access_key_unavailable")
        if (settings.voice_agent_routing_mode in ("local", "local_shadow") and settings.decision_shadow_enabled and settings.decision_provider_id
                and observation["reason"] in ("no_match", "unsupported", "no_target")):
            # Single-flight background observation: it cannot delay or influence
            # the provider turn.
            data.decision_shadow.start(hass, data, access_key, user_text, language or "en", observe=True)
        if routing_mode in ("local", "hybrid") and observation["proposal"]:

            answer = await async_execute_local_command(
                hass, data, access_key, observation["proposal"], authority, _base_url(hass), language=language,
            )
            if answer is not None:
                return answer
            if authority.current(hass) is None:
                return voice_text(language, "access_key_unavailable")
        if routing_mode == "hybrid" and not observation["proposal"]:

            decision = await async_preview_decision(hass, data, access_key, user_text, language or "en",
                                                    observation, targets=True, prepare=True)
            access_key = authority.current(hass)
            data.decision_shadow.observe_hybrid(decision, authority_changed=access_key is None)
            if access_key is None or decision["reason"] in ("authority_changed", "cancelled"):
                return voice_text(language, "access_key_unavailable")
            if decision.get("_plan") is not None:
                return await async_execute_command_plan(
                    hass, data, access_key, decision["_plan"], authority, _base_url(hass), language=language,
                )

    # Named only now: a command the local route or a decision provider ran had no model act.
    note_acting_model(cfg)
    provider = build_provider(cfg)
    session = async_get_clientsession(hass)
    key_id = access_key.id
    account = settings.voice_agent_provider_id
    account_snapshot = deepcopy(store.get(account))

    def account_current() -> bool:
        # Deleting or editing the provider account (a leaked key, a runaway bill) stops the turn.
        return store.get(account) == account_snapshot

    def still_bound() -> bool:
        # The binding is the grant, as on Assist: switching Voice off or rebinding it stops this key.
        current = data.store.get_settings()
        return bool(current.voice_agent_enabled and current.voice_agent_access_key_id == key_id)

    try:
        answer = await async_run_voice_turn(
            hass, data, access_key, provider, session, _base_url(hass), user_text,
            include_review_hint=include_review_hint,
            max_iterations=data.store.get_settings().agentcli_max_iterations,
            language=language, still_bound=still_bound, account_current=account_current,
        )
        _note_reply("model")
        return answer
    except Exception:  # a provider/loop failure must not raise
        _LOGGER.exception("Phoenix MCP voice agent turn failed")
        return voice_text(language, "error")


if _CONVERSATION_AVAILABLE:

    class PhoenixConversationAgent(_conversation.ConversationEntity):
        """A conversation entity that runs Phoenix MCP's scoped model loop for one bound access key."""

        _attr_name = "Phoenix MCP"

        def __init__(self, hass: HomeAssistant, data: Any, entry: Any = None) -> None:
            self.hass = hass
            self._data = data
            if entry is not None:
                self._attr_unique_id = voice_entity_unique_id(entry.entry_id)

        @property
        def supported_languages(self) -> list[str] | Literal["*"]:
            # No language gate; the underlying model handles it.
            return MATCH_ALL

        async def async_process(
            self, user_input: "_conversation.ConversationInput"
        ) -> "_conversation.ConversationResult":
            """Answer one utterance, spoken as the final assistant text."""
            # A hardware satellite sets satellite_id, so the approval hint is suppressed
            # there. Companion-app STT does not set it, and HA discards the pipeline's
            # start_stage before calling the agent, so app voice and typed turns are
            # indistinguishable. Every response is sanitized because HA uses this one
            # plain-speech value for both its visible Assist reply and TTS input.
            satellite_id = getattr(user_input, "satellite_id", None)
            conversation_id = user_input.conversation_id or uuid4().hex
            kinds: list[str] = []
            token = _reply_kind.set(kinds)
            try:
                text = await async_voice_answer(
                    self.hass, self._data, user_input.text,
                    include_review_hint=satellite_id is None,
                    language=user_input.language,
                    satellite_id=satellite_id,
                    device_id=getattr(user_input, 'device_id', None),
                    conversation_id=conversation_id,
                    context=getattr(user_input, "context", None),
                )
            finally:
                _reply_kind.reset(token)
            speech = _speakable(text, user_input.language)
            response = intent.IntentResponse(language=user_input.language)
            response.async_set_speech(speech)
            return _conversation.ConversationResult(
                response=response,
                conversation_id=conversation_id,
                continue_conversation=_keeps_listening(kinds, speech),
            )

else:  # pragma: no cover - conversation absent only in broken envs
    PhoenixConversationAgent = None  # type: ignore[assignment,misc]


VOICE_ENTITY_SUFFIX = "voice_agent"


def voice_entity_supported() -> bool:
    """Whether this Home Assistant has the conversation entity Phoenix's voice agent is."""
    return _CONVERSATION_AVAILABLE


def voice_entity_unique_id(entry_id: str) -> str:
    return f"{entry_id}_{VOICE_ENTITY_SUFFIX}"


def voice_entity_id(hass: HomeAssistant, entry: Any) -> str | None:
    """The registered entity ID of Phoenix MCP's conversation entity, or None while it has none."""
    return er.async_get(hass).async_get_entity_id("conversation", DOMAIN, voice_entity_unique_id(entry.entry_id))


def _is_live_runtime(hass: HomeAssistant, data: Any) -> bool:
    return not data.shutting_down and hass.data.get(DOMAIN) is data


def async_register_voice_agent(hass: HomeAssistant, entry: Any, data: Any) -> None:
    """Add Phoenix MCP's conversation entity for this config entry, once. Never raises.

    The registry entry is made first, so its entity ID is known before the platform adds the
    entity. A no-op before the conversation platform is set up, while a person has disabled the
    entity, or for a runtime that has unloaded.
    """
    if (not _CONVERSATION_AVAILABLE or data.async_add_voice_entity is None or data.voice_entity is not None
            or not _is_live_runtime(hass, data)):
        return
    try:
        registry = er.async_get(hass)
        registered = registry.async_get_or_create(
            "conversation", DOMAIN, voice_entity_unique_id(entry.entry_id),
            config_entry=entry, suggested_object_id="phoenix_mcp")
        if registered.disabled:
            return
        entity = PhoenixConversationAgent(hass, data, entry)
        data.voice_entity = entity
        data.async_add_voice_entity([entity])
        hass.async_create_task(async_migrate_voice_pipelines(hass, entry, registered.entity_id),
                               "phoenix_mcp voice pipeline migration")
    except Exception:
        data.voice_entity = None
        _LOGGER.warning("Could not add the Phoenix MCP voice agent", exc_info=True)


def async_unregister_voice_agent(hass: HomeAssistant, entry: Any) -> None:
    """Forget the live entity when the entry unloads, which removes it. Idempotent; never raises.

    The registry entry stays, so a person's name or entity ID for it outlasts a restart.
    """
    data = hass.data.get(DOMAIN)
    if data is not None:
        data.voice_entity = None
        data.async_add_voice_entity = None


def _async_remove_voice_entity(hass: HomeAssistant, entry: Any, data: Any) -> None:
    """Remove the conversation entity and its registry entry while the voice agent is not configured."""
    data.voice_entity = None
    try:
        entity_id = voice_entity_id(hass, entry)
        if entity_id is not None:
            er.async_get(hass).async_remove(entity_id)
    except Exception:
        _LOGGER.debug("Voice agent removal failed", exc_info=True)


async def async_migrate_voice_pipelines(hass: HomeAssistant, entry: Any, entity_id: str) -> int:
    """Point every Assist pipeline that names this config entry at the conversation entity.

    Before the entity existed Phoenix's agent was named by its entry ID, in the pipeline Phoenix
    made and in any a person pointed at it. Returns how many moved; never raises.
    """
    if "assist_pipeline" not in hass.config.components:
        return 0
    try:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.assist_pipeline.pipeline import async_get_pipelines, async_update_pipeline

        moved = 0
        for pipeline in async_get_pipelines(hass):
            if pipeline.conversation_engine == entry.entry_id:
                await async_update_pipeline(hass, pipeline, conversation_engine=entity_id)
                moved += 1
        return moved
    except Exception:
        _LOGGER.warning("Could not move Assist pipelines to the Phoenix MCP voice agent", exc_info=True)
        return 0


def async_sync_voice_agent(hass: HomeAssistant, entry: Any, data: Any) -> None:
    """Register or unregister the agent to match current settings.

    Registered only when fully configured and not shutting down. The kill switch is not part
    of this gate: async_voice_answer declines each turn, so a pipeline speaks "unavailable".
    A retired runtime changes nothing, as the agent it would remove is its successor's.
    """
    current = hass.data.get(DOMAIN)
    if current is not None and current is not data:
        return
    s = data.store.get_settings()
    fully_configured = bool(
        s.voice_agent_enabled and s.voice_agent_access_key_id
        and s.voice_agent_provider_id and s.voice_agent_model
    )
    # Do not require data.ready: the agent is wired before the final ready flag is
    # published, so requiring it would skip registration on every HA restart. The
    # per-turn async_voice_answer gate keeps it unavailable until startup ends.
    if fully_configured and not data.shutting_down:
        async_register_voice_agent(hass, entry, data)
    elif data.shutting_down:
        # Unload removes the live entity and keeps its registry entry.
        data.voice_entity = None
    else:
        _async_remove_voice_entity(hass, entry, data)


# --- One-click Assist pipeline setup -------------------------------------------------
#
# Phoenix MCP can create an Assist pipeline that points at its own conversation
# agent, so the operator need not wire it up in Settings > Voice assistants. This
# reaches into assist_pipeline internals (the Pipeline store, the private default
# settings resolver), a HA-COUPLING POINT re-verified on upgrades. Every access is
# guarded and degrades to a clean error, and the private resolver has a hand-built
# text-only fallback, so a resolver rename only loses STT/TTS auto-population.

try:  # assist_pipeline is a default HA integration but guard like the rest.
    from homeassistant.components.assist_pipeline.pipeline import (
        KEY_ASSIST_PIPELINE as _KEY_ASSIST_PIPELINE,
    )

    _ASSIST_PIPELINE_AVAILABLE = True
except ImportError:  # pragma: no cover - assist_pipeline absent only in minimal envs
    _KEY_ASSIST_PIPELINE = None  # type: ignore[assignment]
    _ASSIST_PIPELINE_AVAILABLE = False
    _LOGGER.warning("Assist pipeline internals are unavailable; one-click Voice pipeline setup is disabled")


class VoicePipelineError(Exception):
    """A one-click Assist pipeline operation could not complete."""


def assist_pipeline_supported() -> bool:
    """Whether the running HA exposes the Assist pipeline store seam (one-click)."""
    return _ASSIST_PIPELINE_AVAILABLE


def _pipeline_store(hass: HomeAssistant) -> Any:
    """Return the Assist pipeline storage collection, or None if unavailable."""
    if not _ASSIST_PIPELINE_AVAILABLE:
        return None
    pipeline_data = hass.data.get(_KEY_ASSIST_PIPELINE)
    return getattr(pipeline_data, "pipeline_store", None)


def _resolve_pipeline_settings(hass: HomeAssistant, agent_id: str) -> dict:
    """Build pipeline settings for Phoenix MCP's agent (best-effort STT/TTS defaults)."""
    try:
        require_component(hass, "assist_pipeline")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.assist_pipeline.pipeline import (
            _async_resolve_default_pipeline_settings,
        )

        settings = _async_resolve_default_pipeline_settings(
            hass, conversation_engine_id=agent_id, pipeline_name="Phoenix MCP"
        )
    except Exception as exc:  # private helper drift: fall back to text-only
        # A warning, not debug: the fallback yields a pipeline with no STT or TTS, and
        # the operator would otherwise get no signal that anything degraded. The
        # catch is broad because the resolver is private and may raise for reasons
        # beyond an import failure.
        log_fail_open(
            _LOGGER,
            "the Assist pipeline settings resolver is unavailable, so the pipeline is text-only "
            "with no STT or TTS; set these in Settings > Voice assistants",
            exc,
        )
        lang = hass.config.language or "en"
        settings = {
            "conversation_engine": agent_id,
            "conversation_language": lang,
            "language": lang,
            "name": "Phoenix MCP",
            "stt_engine": None,
            "stt_language": None,
            "tts_engine": None,
            "tts_language": None,
            "tts_voice": None,
            "wake_word_entity": None,
            "wake_word_id": None,
        }
    # Phoenix MCP must actually receive the utterance, so never prefer local intent handling.
    # The dict mixes str/None/bool values, so it is not a dict[str, str | None].
    settings["prefer_local_intents"] = False  # type: ignore[assignment]
    return settings


async def async_create_assist_pipeline(
    hass: HomeAssistant, entry: Any, data: Any, *, preferred: bool
) -> dict:
    """Create or return the Phoenix MCP Assist pipeline; optionally set it preferred.

    Needs a fully configured voice agent. The id is persisted for teardown. Raises
    VoicePipelineError on any problem the caller should surface.
    """
    store = _pipeline_store(hass)
    if store is None:
        raise VoicePipelineError(LocalizedReason("Assist pipeline support is not available.", "assistPipelineUnavailable"))

    s = data.store.get_settings()
    if not (
        s.voice_agent_enabled and s.voice_agent_access_key_id
        and s.voice_agent_provider_id and s.voice_agent_model
    ):
        raise VoicePipelineError(LocalizedReason(
            "Configure and enable the Phoenix MCP voice agent (access key, provider, and model) first.",
            "voiceAgentNotConfigured",
        ))

    # Idempotent: if a tracked pipeline still exists, reuse it rather than duplicate.
    existing = s.voice_agent_pipeline_id
    if existing is not None and existing in getattr(store, "data", {}):
        if preferred:
            _set_preferred(store, existing)
        item = store.data[existing]
        return {"pipeline_id": existing, "name": getattr(item, "name", "Phoenix MCP"),
                "preferred": _is_preferred(store, existing)}

    # Ensure the entity exists so conversation_engine names a live agent.
    async_register_voice_agent(hass, entry, data)
    entity_id = voice_entity_id(hass, entry)
    if entity_id is None:
        raise VoicePipelineError(LocalizedReason("Could not create the Phoenix MCP Assist pipeline.", "assistPipelineFailed"))
    settings = _resolve_pipeline_settings(hass, entity_id)
    try:
        pipeline = await store.async_create_item(settings)
    except Exception as err:
        raise VoicePipelineError(LocalizedReason("Could not create the Phoenix MCP Assist pipeline.", "assistPipelineFailed")) from err

    if preferred:
        _set_preferred(store, pipeline.id)

    async with data.store.async_lock:
        await data.store.async_patch_settings(voice_agent_pipeline_id=pipeline.id)
    return {"pipeline_id": pipeline.id, "name": getattr(pipeline, "name", "Phoenix MCP"),
            "preferred": _is_preferred(store, pipeline.id)}


async def async_remove_assist_pipeline(hass: HomeAssistant, data: Any) -> bool:
    """Delete the Phoenix-created Assist pipeline if tracked, best-effort.

    Moves preference away first and clears the tracked id. HA keeps at least one pipeline, so
    a sole pipeline stays. Returns True when the pipeline still exists afterwards.
    """
    s = data.store.get_settings()
    pipeline_id = s.voice_agent_pipeline_id
    if pipeline_id is None:
        return False

    store = _pipeline_store(hass)
    if store is not None and pipeline_id in getattr(store, "data", {}):
        try:
            if _is_preferred(store, pipeline_id):
                other = next((pid for pid in store.data if pid != pipeline_id), None)
                if other is None:
                    # Phoenix MCP's is the only/preferred pipeline; HA keeps at least one,
                    # so leave it (clearing the tracked id below is enough).
                    _LOGGER.debug("Phoenix MCP pipeline is the only preferred one; not deleting")
                else:
                    _set_preferred(store, other)
            if not _is_preferred(store, pipeline_id):
                await store.async_delete_item(pipeline_id)
        except Exception:  # never let cleanup raise
            _LOGGER.warning("Could not remove the Phoenix MCP Assist pipeline", exc_info=True)

    async with data.store.async_lock:
        await data.store.async_patch_settings(voice_agent_pipeline_id=None)
    return store is not None and pipeline_id in getattr(store, "data", {})


def assist_pipeline_preferred(hass: HomeAssistant, pipeline_id: str | None) -> bool:
    """Whether Phoenix MCP's tracked Assist pipeline is Home Assistant's preferred one."""
    store = _pipeline_store(hass)
    return bool(
        store is not None and pipeline_id is not None
        and pipeline_id in getattr(store, "data", {}) and _is_preferred(store, pipeline_id)
    )


async def async_set_assist_pipeline_preferred(hass: HomeAssistant, data: Any, *, preferred: bool) -> dict:
    """Make Phoenix MCP's Assist pipeline preferred, or stop it being preferred.

    The pipeline stays. Clearing hands preference to the first other one, and needs one to
    exist. Raises VoicePipelineError with no tracked pipeline or on a failed change.
    """
    store = _pipeline_store(hass)
    if store is None:
        raise VoicePipelineError(LocalizedReason("Assist pipeline support is not available.", "assistPipelineUnavailable"))
    pipeline_id = data.store.get_settings().voice_agent_pipeline_id
    if pipeline_id is None or pipeline_id not in getattr(store, "data", {}):
        raise VoicePipelineError(LocalizedReason("Set up the Phoenix MCP assistant first.", "assistantSetupFirst"))
    try:
        if preferred:
            if not _is_preferred(store, pipeline_id):
                store.async_set_preferred_item(pipeline_id)
        elif _is_preferred(store, pipeline_id):
            other = next((pid for pid in store.data if pid != pipeline_id), None)
            if other is None:
                raise VoicePipelineError(LocalizedReason(
                    "The Phoenix MCP assistant is the only one, so Home Assistant keeps it preferred.",
                    "assistantOnlyOneStaysPreferred",
                ))
            store.async_set_preferred_item(other)
    except VoicePipelineError:
        raise
    except Exception as err:  # HA store errors become one clear failure
        raise VoicePipelineError(LocalizedReason(
            "Could not change the preferred assistant. Check the Home Assistant log, then try again.",
            "assistantPreferredFailed")) from err
    return {"pipeline_id": pipeline_id, "preferred": _is_preferred(store, pipeline_id)}


def _is_preferred(store: Any, pipeline_id: str) -> bool:
    try:
        return store.async_get_preferred_item() == pipeline_id
    except Exception:
        return False


def _set_preferred(store: Any, pipeline_id: str) -> None:
    try:
        store.async_set_preferred_item(pipeline_id)
    except Exception:
        _LOGGER.debug("Could not set preferred Assist pipeline", exc_info=True)
