"""Optional HA recognition features fail closed without changing diagnostics."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest

from custom_components.phoenix_mcp.routing.intent_recognition import RecognitionUnavailable, async_recognize



@pytest.fixture(autouse=True)
async def conversation_loaded(hass):
    """Core's conversation component, set up for real, so recognition is not refused as unloaded."""
    from homeassistant.setup import async_setup_component

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})


async def test_strict_mode_is_never_downgraded(hass):
    calls = []
    async def old_recognizer(user_input):
        calls.append(user_input)
        return None
    with patch("homeassistant.components.conversation.agent_manager.async_get_agent",  # Core cannot: an agent from a release before strict recognition
               return_value=SimpleNamespace(async_recognize_intent=old_recognizer)):
        with pytest.raises(RecognitionUnavailable):
            await async_recognize(hass, "hello", "en", strict=True)
        assert calls == []
        assert await async_recognize(hass, "hello", "en") is None
        assert len(calls) == 1


async def test_missing_agent_is_unavailable(hass, caplog):
    caplog.set_level("DEBUG", logger="custom_components.phoenix_mcp.routing.intent_recognition")
    with patch("homeassistant.components.conversation.agent_manager.async_get_agent", side_effect=KeyError):  # Core cannot: a loaded conversation component without its default agent
        with pytest.raises(RecognitionUnavailable):
            await async_recognize(hass, "hello", "en", strict=True)
    # The log names which check failed, never the sentence.
    assert "no recognition method" in caplog.text and "hello" not in caplog.text


def _reading(unmatched: bool = False, **slots):
    """A recognition result as Core returns it: slot name to an object with a value."""
    return SimpleNamespace(unmatched_entities={"name": object()} if unmatched else {},
                           entities={key: SimpleNamespace(value=value) for key, value in slots.items()})


@pytest.fixture
async def lamp_home(hass):
    """A lamp in the kitchen, an empty garage, and the components Core's matching needs."""
    from homeassistant.helpers import area_registry as ar, entity_registry as er
    from homeassistant.setup import async_setup_component

    kitchen = ar.async_get(hass).async_create("Kitchen")
    garage = ar.async_get(hass).async_create("Garage")
    lamp = er.async_get(hass).async_get_or_create("light", "test", "lamp", original_name="Lamp")
    er.async_get(hass).async_update_entity(lamp.entity_id, area_id=kitchen.id)
    hass.states.async_set(lamp.entity_id, "off", {"friendly_name": "Lamp"})
    assert await async_setup_component(hass, "homeassistant", {})
    return SimpleNamespace(kitchen=kitchen, garage=garage, lamp=lamp.entity_id)


async def test_readings_api_returns_the_first_reading_that_finds_targets(hass, lamp_home):
    """Core 2026.12's list of readings becomes the one Core would handle, in strict mode too."""
    empty_garage = _reading(area="Garage", domain="light")
    lamp = _reading(name="Lamp")
    calls = []

    async def readings(user_input, strict_intents_only=False):
        calls.append(strict_intents_only)
        return [empty_garage, lamp]

    async def no_trigger(user_input):
        return None

    agent = SimpleNamespace(async_recognize_intents=readings, async_recognize_sentence_trigger=no_trigger,
                            async_recognize_intent=None)
    with patch("homeassistant.components.conversation.agent_manager.async_get_agent", return_value=agent):  # Core cannot: the readings API exists only from 2026.12, and Core picks the readings' order
        assert await async_recognize(hass, "turn on the lamp", "en", strict=True) is lamp
        assert await async_recognize(hass, "turn on the lamp", "en") is lamp
    assert calls == [True, False]


async def test_no_reading_is_no_result(hass):
    """An empty list of readings is no recognition, never a candidate."""
    async def readings(user_input, strict_intents_only=False):
        return []

    async def no_trigger(user_input):
        return None

    agent = SimpleNamespace(async_recognize_intents=readings, async_recognize_sentence_trigger=no_trigger)
    with patch("homeassistant.components.conversation.agent_manager.async_get_agent", return_value=agent):  # Core cannot: the readings API exists only from 2026.12
        assert await async_recognize(hass, "hello", "en", strict=True) is None
        assert await async_recognize(hass, "hello", "en") is None


async def test_a_sentence_trigger_still_wins_over_readings(hass, lamp_home):
    """An automation's sentence trigger matches before any intent reading is tried."""
    from homeassistant.setup import async_setup_component
    from custom_components.phoenix_mcp.routing.intent_recognition import SentenceTriggerMatch

    assert await async_setup_component(hass, "automation", {"automation": {
        "trigger": {"platform": "conversation", "command": "turn on the lamp"},
        "action": {"event": "lamp_sentence"}}})
    with pytest.raises(SentenceTriggerMatch):
        await async_recognize(hass, "turn on the lamp", "en", strict=True)


async def test_reading_choice_skips_unmatched_names_and_falls_back_to_the_last(hass, lamp_home):
    from custom_components.phoenix_mcp.routing.intent_recognition import reading_to_try

    unmatched = _reading(unmatched=True, name="Lamp")
    empty_garage = _reading(area="Garage", domain="light")
    garage_lamp = _reading(area="Garage", name="Lamp")
    lamp = _reading(name="Lamp")
    unfiltered = _reading()
    assert reading_to_try(hass, [unmatched, empty_garage, lamp], None) is lamp
    assert reading_to_try(hass, [empty_garage, garage_lamp], None) is garage_lamp
    # A reading without a filter matches nothing, as in Core, rather than every entity.
    assert reading_to_try(hass, [unfiltered, garage_lamp], None) is garage_lamp
    assert reading_to_try(hass, [lamp], lamp_home.kitchen.id) is lamp
    assert reading_to_try(hass, [], None) is None
    assert reading_to_try(hass, None, None) is None


async def test_unexposed_entities_are_no_targets(hass, lamp_home):
    """Core's matching counts only entities exposed to Assist, whatever a key can see."""
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
    from custom_components.phoenix_mcp.routing.intent_recognition import reading_to_try

    async_expose_entity(hass, "conversation", lamp_home.lamp, False)
    empty_garage = _reading(area="Garage", domain="light")
    lamp = _reading(name="Lamp")
    kitchen_lights = _reading(area="Kitchen", domain="light")
    assert reading_to_try(hass, [lamp, kitchen_lights, empty_garage], None) is empty_garage

