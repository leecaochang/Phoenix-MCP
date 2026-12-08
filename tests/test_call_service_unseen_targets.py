"""A call_service target the key cannot see is answered as one that does not exist.

A hidden entity, one outside the key's scope and one Home Assistant does not have all read as
"Entity not found.", as describe_entity answers, so the refusal reveals nothing a read would not.
An entity the key sees but may not change stays Forbidden.
"""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

PLAYER = "media_player.den"
OTHER = "media_player.kitchen"


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _key(*writable: str) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="unseen", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_search="allow",
        permissions=PermissionTree(entities={e: PermissionNode(state="GREEN") for e in writable}),
    )


@pytest.fixture
async def data(hass: HomeAssistant) -> PhoenixData:
    assert await async_setup_component(hass, "media_player", {})
    for entity_id in (PLAYER, OTHER):
        er.async_get(hass).async_get_or_create("media_player", "test", entity_id, suggested_object_id=entity_id.split(".")[1])
        hass.states.async_set(entity_id, "playing")
    hass.services.async_register("media_player", "media_stop", AsyncMock())
    return _data(hass)


async def _stop(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord, *ids: str) -> tuple[str, str]:
    content, outcome, _ = await _call_tool("call_service", {
        "service": {"domain": "media_player", "name": "media_stop"},
        "targets": [{"kind": "entity", "ids": list(ids)}],
    }, key, hass, data)
    return content["content"][0]["text"], outcome


async def _describe(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord, entity_id: str) -> str:
    content, _, _ = await _call_tool("describe_entity", {"entity_id": entity_id}, key, hass, data)
    return content["content"][0]["text"]


async def test_a_hidden_entity_reads_as_one_that_does_not_exist(hass, data):
    key = _key(PLAYER)
    await data.rules.async_set(hass, "entities", PLAYER, "hide")
    hidden = await _stop(hass, data, key, PLAYER)
    missing = await _stop(hass, data, key, "media_player.no_such_player")
    assert hidden == missing == ("Entity not found.", "denied")
    assert await _describe(hass, data, key, PLAYER) == "Entity not found."


async def test_an_entity_outside_the_key_reads_as_missing_too(hass, data):
    assert await _stop(hass, data, _key(PLAYER), OTHER) == ("Entity not found.", "denied")


async def test_a_read_only_entity_stays_forbidden(hass, data):
    key = _key(PLAYER)
    await data.rules.async_set(hass, "entities", PLAYER, "read_only")
    assert await _stop(hass, data, key, PLAYER) == ("Forbidden.", "denied")


async def test_a_visible_entity_beside_a_hidden_one_keeps_the_call_forbidden(hass, data):
    key = _key(PLAYER)
    await data.rules.async_set(hass, "entities", PLAYER, "read_only")
    assert await _stop(hass, data, key, PLAYER, "media_player.no_such_player") == ("Forbidden.", "denied")
