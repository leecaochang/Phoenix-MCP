"""Sentence recognition is diagnostic, read-only, and permission scoped."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.core import EVENT_CALL_SERVICE, HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree
from custom_components.phoenix_mcp.routing.intent_recognition import async_recognize
from custom_components.phoenix_mcp.tools.discovery import _tool_recognize_intent
from tests.runtime_fixtures import make_mcp_access_key as _make_access_key


@pytest.fixture
async def conversation(hass: HomeAssistant) -> list:
    """Home Assistant's conversation and light components, set up for real; yields every service call made."""
    calls: list = []
    hass.bus.async_listen(EVENT_CALL_SERVICE, calls.append)
    for domain in ("homeassistant", "conversation", "light"):
        assert await async_setup_component(hass, domain, {})
    return calls


def _body(tool_result: dict) -> dict:
    return json.loads(tool_result["content"][0]["text"])


@pytest.mark.asyncio
async def test_recognition_requires_search_or_config_read(hass):
    access_key, _ = _make_access_key()
    result, outcome, resource = await _tool_recognize_intent(
        {"sentence": "turn on the kitchen"}, access_key, hass
    )
    assert result["isError"] is True
    assert outcome == "denied"
    assert resource == "recognize_intent"


@pytest.mark.asyncio
async def test_config_read_alone_can_recognize_without_executing(hass, conversation):
    from homeassistant.components.conversation.agent_manager import async_get_agent
    from homeassistant.components.conversation.const import HOME_ASSISTANT_AGENT

    hass.states.async_set("light.kitchen", "off", {"friendly_name": "Kitchen Light"})
    access_key, _ = _make_access_key(cap_config_read="allow", permissions=PermissionTree(entities={
        "light.kitchen": PermissionNode(state="GREEN"),
    }))
    agent = async_get_agent(hass, HOME_ASSISTANT_AGENT)
    # Core 2026.12 recognizes every reading; earlier releases one. Either is watched, never replaced.
    method = "async_recognize_intents" if hasattr(agent, "async_recognize_intents") else "async_recognize_intent"
    with patch.object(agent, method, wraps=getattr(agent, method)) as recognize:  # Core cannot: pass-through spy; Core keeps no record of the input it recognized
        result, outcome, _ = await _tool_recognize_intent(
            {"sentence": "turn on the kitchen light", "language": "en"}, access_key, hass
        )
    await hass.async_block_till_done()

    assert outcome == "allowed"
    assert _body(result)["intent"] == {"name": "HassTurnOn"}
    assert _body(result)["resolved_entities"] == [{"entity_id": "light.kitchen", "state_match": True}]
    # Recognized only: no service ran and the light is still off.
    assert conversation == [] and hass.states.get("light.kitchen").state == "off"
    user_input = recognize.await_args.args[0]
    assert user_input.text == "turn on the kitchen light"
    assert user_input.language == "en"
    assert user_input.device_id is None
    assert user_input.conversation_id is None


@pytest.mark.asyncio
async def test_installed_ha_default_agent_recognizes_without_processing(hass):
    """Exercise the real HA conversation API at the installed version."""
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    access_key, _ = _make_access_key(cap_config_read="allow")

    result, outcome, _ = await _tool_recognize_intent(
        {"sentence": "what time is it", "language": "en"}, access_key, hass
    )

    body = _body(result)
    assert outcome == "allowed"
    assert body["match"] is True
    assert body["intent"]["name"] == "HassGetCurrentTime"
    assert body["resolved_entities"] == []


@pytest.mark.asyncio
@pytest.mark.parametrize("exposed", [True, False])
async def test_success_targets_are_intersected_with_read_scope(hass, conversation, exposed):
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity

    hass.states.async_set("light.allowed", "on", {"friendly_name": "Allowed"})
    hass.states.async_set("light.secret", "off", {"friendly_name": "Secret"})
    # Targets are matched as Assist sees them: an entity hidden from Assist is never resolved.
    async_expose_entity(hass, "conversation", "light.allowed", exposed)
    access_key, _ = _make_access_key(permissions=PermissionTree(entities={
        "light.allowed": PermissionNode(state="YELLOW"),
    }))
    access_key.cap_search = "allow"

    result, outcome, _ = await _tool_recognize_intent(
        {"sentence": "which lights are on"}, access_key, hass
    )

    assert outcome == "allowed"
    if not exposed:
        assert _body(result) == {"match": False, "near_misses": []}
        return
    assert _body(result) == {
        "match": True,
        "intent": {"name": "HassGetState"},
        "slots": {"domain": "light", "state": "on"},
        "resolved_entities": [
            {"entity_id": "light.allowed", "state_match": True},
        ],
        "source": "builtin",
    }


@pytest.mark.asyncio
async def test_empty_read_scope_never_falls_back_to_all_states(hass, conversation):
    """Home Assistant's matcher reads an empty state list as every state, so the light would resolve."""
    from homeassistant.helpers.intent import MatchTargetsConstraints, async_match_targets

    hass.states.async_set("light.secret", "on", {"friendly_name": "Secret"})
    premise = async_match_targets(hass, MatchTargetsConstraints(domains={"light"}, assistant="conversation"), states=[])
    assert [state.entity_id for state in premise.states] == ["light.secret"]
    access_key, _ = _make_access_key()
    access_key.cap_search = "allow"

    result, _, _ = await _tool_recognize_intent(
        {"sentence": "which lights are on"}, access_key, hass
    )

    assert _body(result) == {"match": False, "near_misses": []}


@pytest.mark.asyncio
async def test_incomplete_recognition_returns_one_scrubbed_near_miss(hass):
    """A custom sentence that names no known entity matches with an unmatched name and its file in metadata."""
    sentences = Path(hass.config.config_dir, "custom_sentences", "en")
    sentences.mkdir(parents=True)
    (sentences / "private.yaml").write_text(
        'language: "en"\nintents:\n  GlowThing:\n    data:\n      - sentences:\n          - "make the {name} glow"\n'
    )
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    access_key, _ = _make_access_key()
    access_key.cap_search = "allow"
    premise = await async_recognize(hass, "make the ultraviolet lamp glow", "en")
    assert "name" in premise.unmatched_entities
    assert premise.intent_metadata["hass_custom_file"].endswith("private.yaml")

    result, _, _ = await _tool_recognize_intent(
        {"sentence": "make the ultraviolet lamp glow"}, access_key, hass
    )

    body = _body(result)
    assert body == {"match": False, "near_misses": []}
    assert "private.yaml" not in result["content"][0]["text"]


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {},
    {"sentence": ""},
    {"sentence": 42},
    {"sentence": "x" * 513},
    {"sentence": "hello", "language": ""},
    {"sentence": "hello", "language": 42},
])
async def test_recognition_rejects_invalid_bounded_input(hass, args):
    access_key, _ = _make_access_key()
    access_key.cap_search = "allow"
    result, outcome, _ = await _tool_recognize_intent(args, access_key, hass)
    assert result["isError"] is True
    assert outcome == "invalid_request"
