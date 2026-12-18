"""A call Home Assistant fails is reported as that failure, never as a permission refusal."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import patch
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.exceptions import HomeAssistantError, ServiceNotSupported, ServiceValidationError, Unauthorized
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.const import SERVICE_FAILURE_TEXT_MAX
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite, ReportedFailure, UncertainOutcome
from custom_components.phoenix_mcp.tool_dispatch import _call_tool


def _key(entity_id: str | None = None, **caps) -> AccessKeyRecord:
    entities = {entity_id: PermissionNode(state="GREEN")} if entity_id else {}
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=PermissionTree(entities=entities), cap_search="allow", **caps)


def _data() -> PhoenixData:
    store = MagicMock()
    store.get_settings.return_value = SimpleNamespace()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())


def _entity(hass, domain: str) -> str:
    entity_id = er.async_get(hass).async_get_or_create(domain, "test", "x", suggested_object_id="x").entity_id
    hass.states.async_set(entity_id, "off")
    return entity_id


async def _failing_call(hass, domain: str, service: str, error: Exception, key: AccessKeyRecord | None = None, target: bool = True):
    entity_id = _entity(hass, domain)
    hass.services.async_register(domain, service, AsyncMock(side_effect=error))
    arguments: dict = {"service": {"domain": domain, "name": service}}
    if target:
        arguments["targets"] = [{"kind": "entity", "ids": [entity_id]}]
    return await _call_tool("call_service", arguments, key or _key(entity_id), hass, _data())


def _message(result: tuple) -> str:
    body = json.loads(result[0]["content"][0]["text"])
    assert (body["status"], body["retry_safe"]) == ("unknown", False)
    return body["message"]


async def test_a_failed_call_is_reported_with_its_reason(hass):
    result = await _failing_call(hass, "light", "turn_on", HomeAssistantError("The bridge did not answer"))
    assert result[1] == "invalid_request"
    assert isinstance(result[0], ReportedFailure) and result[0]["isError"] is True
    assert "The bridge did not answer. It may have applied in part" in _message(result)
    # Approval closes such a run as interrupted, not failed.
    assert isinstance(result[0], UncertainOutcome)


async def test_the_reason_is_scrubbed_before_its_bound(hass):
    secret = "abcdefghijklmnopqrstuvwxyz0123456789"
    reason = f"Failed at http://192.168.1.50/x with lock.front_door, password={secret} " + "y" * 900
    message = _message(await _failing_call(hass, "light", "turn_on", HomeAssistantError(reason)))
    assert "192.168.1.50" not in message and "lock.front_door" not in message and secret not in message
    assert len(message) < SERVICE_FAILURE_TEXT_MAX + 150


async def test_a_refusal_by_home_assistant_stays_a_refusal(hass):
    content, outcome, _ = await _failing_call(hass, "light", "turn_on", Unauthorized())
    assert outcome == "denied" and content["content"][0]["text"] == "Forbidden."


async def test_a_validation_error_still_explains_the_argument(hass):
    content, outcome, _ = await _failing_call(hass, "light", "turn_on", ServiceValidationError("brightness is too high"))
    assert outcome == "invalid_request" and "brightness is too high" in content["content"][0]["text"]
    assert not isinstance(content, ReportedFailure)


@pytest.mark.parametrize("domain", ["scene", "script", "automation"])
async def test_a_service_running_other_entities_gives_no_reason(hass, domain):
    result = await _failing_call(hass, domain, "turn_on", HomeAssistantError("Unlocking the Hidden Door failed"))
    assert result[1] == "invalid_request"
    assert "Hidden Door" not in _message(result) and f"{domain}.turn_on" in _message(result)


async def test_a_dual_gate_service_reports_failure_without_its_reason(hass):
    key = _key(cap_restart="allow")
    result = await _failing_call(hass, "homeassistant", "stop", HomeAssistantError("Supervisor at 10.0.0.2 refused"), key, target=False)
    assert result[1] == "invalid_request"
    assert "Supervisor" not in _message(result)


async def test_a_reload_gives_its_reason(hass):
    key = _key(cap_yaml_edit="allow")
    result = await _failing_call(hass, "automation", "reload", HomeAssistantError("Config has an error"), key, target=False)
    assert result[1] == "invalid_request"
    assert "Config has an error" in _message(result)


class _LibraryError(Exception):
    """An integration library's own error, which Home Assistant does not wrap."""


async def test_an_integration_library_error_is_reported_with_its_reason(hass):
    result = await _failing_call(hass, "light", "turn_on", _LibraryError("[50@0] {add} No such directory"))
    assert result[1] == "invalid_request"
    assert isinstance(result[0], ReportedFailure)
    assert "light.turn_on: [50@0] {add} No such directory. It may have applied in part" in _message(result)


async def test_an_integration_library_error_is_scrubbed(hass):
    secret = "abcdefghijklmnopqrstuvwxyz0123456789"
    reason = f"Connect call failed ('192.168.1.50', 6600) for lock.front_door, password={secret}"
    message = _message(await _failing_call(hass, "light", "turn_on", OSError(reason)))
    assert "192.168.1.50" not in message and "lock.front_door" not in message and secret not in message


async def test_a_dual_gate_library_error_reports_failure_without_its_reason(hass):
    key = _key(cap_restart="allow")
    result = await _failing_call(hass, "homeassistant", "stop", _LibraryError("Supervisor at 10.0.0.2 refused"), key, target=False)
    assert result[1] == "invalid_request" and isinstance(result[0], ReportedFailure)
    assert "Supervisor" not in _message(result)


@pytest.mark.parametrize("target", [True, False])
async def test_a_lapsed_authority_is_never_reported_as_a_failure(hass, target):
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError

    key = None if target else _key(cap_restart="allow")
    with pytest.raises(AuthorityChangedError):
        await _failing_call(hass, "light" if target else "homeassistant", "turn_on" if target else "stop",
                            AuthorityChangedError("Unauthorized."), key, target=target)


@pytest.mark.parametrize(("content_id", "hinted"), [
    ("106 Family News Radio", True),
    ("http://192.168.1.20/stream.mp3", False),
    ("media-source://radio_browser/0b0b0b0b", False),
])
async def test_a_name_given_to_play_media_points_to_the_search_tool(hass, content_id, hinted):
    entity_id = _entity(hass, "media_player")
    hass.services.async_register("media_player", "play_media", AsyncMock(side_effect=_LibraryError("No such directory")))
    result = await _call_tool("call_service", {
        "service": {"domain": "media_player", "name": "play_media",
                    "data": {"media_content_id": content_id, "media_content_type": "music"}},
        "targets": [{"kind": "entity", "ids": [entity_id]}],
    }, _key(entity_id), hass, _data())
    assert isinstance(result[0], ReportedFailure)
    assert ("media_player__HassMediaSearchAndPlay" in _message(result)) is hinted


async def test_another_failed_service_gets_no_search_hint(hass):
    assert "HassMediaSearchAndPlay" not in _message(await _failing_call(hass, "light", "turn_on", _LibraryError("down")))


async def test_an_action_the_entity_does_not_support_changed_nothing(hass):
    """Home Assistant raises it while choosing targets, before any entity runs, so no barrier is held."""
    entity_id = _entity(hass, "media_player")
    error = ServiceNotSupported("media_player", "search_media", entity_id)
    content, outcome, _ = await _failing_call(hass, "media_player", "search_media", error)
    assert outcome == "invalid_request" and isinstance(content, RefusedBeforeWrite)
    assert "does not support action" in content["content"][0]["text"]


_RADIO = {"media_content_id": "media-source://radio_browser/abc", "media_content_type": "audio/mpeg"}


async def _stream_call(hass, side_effect, key=None, entity_id=None):
    entity_id = entity_id or _entity(hass, "media_player")
    if not hass.services.has_service("media_player", "play_media"):
        hass.services.async_register("media_player", "play_media", side_effect)
    key = key or _key(entity_id)
    arguments = {"service": {"domain": "media_player", "name": "play_media", "data": _RADIO},
                 "targets": [{"kind": "entity", "ids": [entity_id]}]}
    return entity_id, key, await _call_tool("call_service", arguments, key, hass, _data())


async def test_a_stream_the_player_refuses_is_a_plain_refusal_and_remembered(hass):
    refused = AsyncMock(side_effect=HomeAssistantError("Streaming the requested media is not supported"))
    entity_id, key, first = await _stream_call(hass, refused)
    assert first[1] == "invalid_request" and isinstance(first[0], RefusedBeforeWrite)
    assert "another player" in first[0]["content"][0]["text"]
    # The next try is refused before anything is sent.
    refused.reset_mock()
    _, _, second = await _stream_call(hass, refused, key, entity_id)
    assert isinstance(second[0], RefusedBeforeWrite) and "could not start a stream" in second[0]["content"][0]["text"]
    refused.assert_not_awaited()


async def test_a_stream_that_never_starts_is_cancelled_and_reported_as_not_playing(hass):
    async def hang(call):
        await asyncio.sleep(30)

    with patch("custom_components.phoenix_mcp.tools.service.PROXY_TIMEOUT_SECONDS", 0.05):
        entity_id, key, result = await _stream_call(hass, hang)
        assert result[1] == "invalid_request" and isinstance(result[0], RefusedBeforeWrite)
        assert "nothing is playing" in result[0]["content"][0]["text"]
        _, _, again = await _stream_call(hass, hang, key, entity_id)
    assert "could not start a stream" in again[0]["content"][0]["text"]


async def test_a_play_that_reached_playing_before_the_timeout_keeps_the_dispatched_answer(hass):
    entity_id = _entity(hass, "media_player")

    async def start_then_hang(call):
        hass.states.async_set(entity_id, "playing")
        await asyncio.sleep(30)

    with patch("custom_components.phoenix_mcp.tools.service.PROXY_TIMEOUT_SECONDS", 0.05):
        _, _, result = await _stream_call(hass, start_then_hang, entity_id=entity_id)
    body = json.loads(result[0]["content"][0]["text"])
    assert body["partial"] is True and result[1] == "allowed"


async def test_a_file_play_that_hangs_is_not_remembered_as_a_stream_failure(hass):
    entity_id = _entity(hass, "media_player")

    async def hang(call):
        await asyncio.sleep(30)

    arguments = {"service": {"domain": "media_player", "name": "play_media",
                             "data": {"media_content_id": "media-source://media_source/local/a.mp3",
                                      "media_content_type": "audio/mpeg"}},
                 "targets": [{"kind": "entity", "ids": [entity_id]}]}
    hass.services.async_register("media_player", "play_media", hang)
    with patch("custom_components.phoenix_mcp.tools.service.PROXY_TIMEOUT_SECONDS", 0.05):
        await _call_tool("call_service", arguments, _key(entity_id), hass, _data())
        _, _, radio = await _stream_call(hass, hang, entity_id=entity_id, key=_key(entity_id))
    assert "could not start a stream" not in radio[0]["content"][0]["text"]

