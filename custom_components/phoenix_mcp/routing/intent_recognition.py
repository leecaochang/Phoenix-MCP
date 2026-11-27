"""Side-effect-free access to HA's default sentence recognizer."""

from __future__ import annotations

import dataclasses
from typing import Any

from homeassistant.core import Context, HomeAssistant
from .voice_context import voice_origin_current


class RecognitionUnavailable(Exception):
    """The installed HA agent does not expose the required recognition API."""


class SentenceTriggerMatch(Exception):
    """A sentence automation takes precedence over a built-in intent."""


async def async_recognize(
    hass: HomeAssistant, sentence: str, language: str, *, strict: bool = False,
    voice_origin: dict | None = None,
) -> Any:
    """Recognize only; never process a conversation or invoke an intent handler.

    Strict recognition is optional on older HA releases. Never silently use
    fuzzy recognition for a routing caller that requested strict recognition.
    """
    if "conversation" not in hass.config.components:
        raise RecognitionUnavailable
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.conversation.agent_manager import async_get_agent
    from homeassistant.components.conversation.const import HOME_ASSISTANT_AGENT
    from homeassistant.components.conversation.models import ConversationInput

    try:
        agent = async_get_agent(hass, HOME_ASSISTANT_AGENT)
    except KeyError:
        agent = None
    # Core 2026.12 returns every reading to try, in order; earlier releases return one.
    recognize = getattr(agent, "async_recognize_intents", None)
    readings = callable(recognize)
    if not readings:
        recognize = getattr(agent, "async_recognize_intent", None)
    if not callable(recognize):
        raise RecognitionUnavailable
    if strict:
        code = getattr(recognize, "__code__", None)
        if code is None or "strict_intents_only" not in code.co_varnames[
            :code.co_argcount + code.co_kwonlyargcount
        ]:
            raise RecognitionUnavailable

    wanted = {
        "text": sentence, "context": Context(), "conversation_id": None,
        "device_id": None, "satellite_id": None, "language": language,
        "agent_id": HOME_ASSISTANT_AGENT, "extra_system_prompt": None,
    }
    if voice_origin is not None:
        if not voice_origin_current(hass, voice_origin):
            raise RecognitionUnavailable
        wanted.update(device_id=voice_origin['device_id'], satellite_id=voice_origin['satellite_id'])
    declared = {field.name for field in dataclasses.fields(ConversationInput)}
    input_type: Any = ConversationInput
    user_input = input_type(**{key: val for key, val in wanted.items() if key in declared})
    if strict:
        trigger = getattr(agent, "async_recognize_sentence_trigger", None)
        if not callable(trigger):
            raise RecognitionUnavailable
        # This HA API only matches. Never call async_handle_sentence_triggers.
        if await trigger(user_input) is not None:
            raise SentenceTriggerMatch
        result = await recognize(user_input, strict_intents_only=True)
        if await trigger(user_input) is not None:
            raise SentenceTriggerMatch
    else:
        result = await recognize(user_input)
    if readings:
        area_id = voice_origin["area_id"] if voice_origin is not None else None
        return reading_to_try(hass, result, area_id)
    return result


def reading_to_try(hass: HomeAssistant, readings: Any, area_id: str | None) -> Any:
    """The reading Core's default agent would handle: the first that finds targets, else the last.

    Targets are judged by Core's own matching over the entities exposed to Assist, never by an
    access key's scope, so scope cannot change which reading wins. A reading with unmatched
    names is skipped. None when there is no reading.
    """
    if not readings:
        return None
    readings = list(readings)
    for reading in readings:
        if not reading.unmatched_entities and _finds_targets(hass, reading, area_id):
            return reading
    return readings[-1]


def _finds_targets(hass: HomeAssistant, reading: Any, area_id: str | None) -> bool:
    """Whether Core's target matching finds any entity for a reading's slots."""
    if "conversation" not in hass.config.components:
        return False
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.conversation.const import DOMAIN as CONVERSATION_DOMAIN
    from homeassistant.helpers import intent

    def values(key: str) -> set[str] | None:
        if key not in reading.entities:
            return None
        value = reading.entities[key].value
        return {str(item) for item in value} if isinstance(value, (list, tuple, set)) else {str(value)}

    def one(key: str) -> str | None:
        return str(reading.entities[key].value) if key in reading.entities else None

    constraints = intent.MatchTargetsConstraints(
        name=one("name"), area_name=one("area"), floor_name=one("floor"),
        domains=values("domain"), device_classes=values("device_class"),
        assistant=CONVERSATION_DOMAIN,
    )
    # Core matches nothing for a reading without a filter, rather than every entity.
    if not (constraints.has_constraints or "state" in reading.entities):
        return False
    preferences = intent.MatchTargetsPreferences(area_id=area_id)
    return bool(intent.async_match_targets(hass, constraints, preferences).states)
