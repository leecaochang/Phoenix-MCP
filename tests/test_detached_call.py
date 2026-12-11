"""An action that outlives Phoenix's wait for it goes on in Home Assistant, and the answer says so."""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.assist_satellite import AssistSatelliteEntityFeature
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tools.detached_call import async_call_action, CallStillRunning
from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite, ReportedFailure
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import native as native_tools, notify as notify_tools, service as service_tools
from tests.runtime_fixtures import fail_service, settings_store

_LIMIT = 0.05
_DELAY = 0.2


def _key(**caps) -> AccessKeyRecord:
    domains = ("script", "automation", "cover", "light", "media_player", "assist_satellite")
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN") for domain in domains}),
        **{"cap_physical_control": "allow", **caps})


async def _call(hass, tool, args, key=None, limit=_LIMIT):
    """One tool call with every wait for an action set to ``limit`` seconds."""
    data = hass.data[DOMAIN] = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())
    with (patch.object(service_tools, "PROXY_TIMEOUT_SECONDS", limit),
          patch.object(native_tools, "PROXY_TIMEOUT_SECONDS", limit),
          patch.object(notify_tools, "_NOTIFY_TIMEOUT_SECONDS", limit)):
        return await _call_tool(tool, args, key or _key(), hass, data)


def _body(result) -> dict:
    return json.loads(result[0]["content"][0]["text"])


async def _until(done) -> None:
    async with asyncio.timeout(3):
        while not done():
            await asyncio.sleep(0.01)


@pytest.fixture
async def gate(hass) -> list[str]:
    """A script, an automation and a template cover that each open a gate, wait, then close it."""
    ran: list[str] = []
    hass.services.async_register("test", "step", lambda call: ran.append(call.data["name"]))
    steps = [{"action": "test.step", "data": {"name": "open"}}, {"delay": {"milliseconds": int(_DELAY * 1000)}},
             {"action": "test.step", "data": {"name": "close"}}]
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "script", {"script": {"gate": {"alias": "Gate", "sequence": steps}}})
    assert await async_setup_component(hass, "automation", {"automation": [
        {"id": "gate", "alias": "Gate", "triggers": [], "actions": steps}]})
    assert await async_setup_component(hass, "template", {"template": [{"cover": [{
        "name": "Shutter", "unique_id": "shutter", "optimistic": True, "device_class": "shutter",
        "open_cover": steps, "close_cover": steps}]}]})
    await hass.async_block_till_done()
    return ran


_ACTIONS = [
    pytest.param("call_service", {"domain": "script", "service": "gate", "entity_id": "script.gate"}, id="script"),
    pytest.param("call_service", {"domain": "automation", "service": "trigger", "entity_id": "automation.gate"},
                 id="automation"),
    pytest.param("call_service", {"domain": "cover", "service": "open_cover", "entity_id": "cover.shutter"},
                 id="template-cover"),
    pytest.param("HassTurnOn", {"name": "Shutter"}, id="native-tool"),
]


@pytest.mark.parametrize("limit", [5, _LIMIT])
@pytest.mark.parametrize(("tool", "args"), _ACTIONS)
async def test_an_action_that_outlives_the_wait_runs_its_last_step(hass, gate, tool, args, limit):
    result = await _call(hass, tool, args, limit=limit)
    assert result[1] == "allowed"
    body = _body(result)
    if limit == _LIMIT:
        assert gate == ["open"]
        assert body["partial"] is True and "continues" in body["message"]
    else:
        assert gate == ["open", "close"] and "partial" not in body
    await _until(lambda: gate == ["open", "close"])


@pytest.mark.parametrize(("tool", "args"), _ACTIONS)
async def test_an_action_whose_caller_leaves_runs_its_last_step(hass, gate, tool, args):
    request = asyncio.create_task(_call(hass, tool, args, limit=5))
    await _until(lambda: gate)
    request.cancel()
    with pytest.raises(asyncio.CancelledError):
        await request
    assert gate == ["open"]
    await _until(lambda: gate == ["open", "close"])


async def test_a_reload_outlives_the_wait(hass):
    reloaded = []

    async def slow(_call):
        await asyncio.sleep(_DELAY)
        reloaded.append(True)
    hass.services.async_register("automation", "reload", slow)
    result = await _call(hass, "call_service", {"domain": "automation", "service": "reload"}, _key(cap_yaml_edit="allow"))
    assert result[1] == "allowed" and _body(result)["partial"] is True and not reloaded
    await _until(lambda: reloaded)


async def test_a_broadcast_outlives_the_wait(hass):
    spoken = []

    async def slow(call):
        await asyncio.sleep(_DELAY)
        spoken.append(call.data["message"])
    hass.services.async_register("assist_satellite", "announce", slow)
    er.async_get(hass).async_get_or_create("assist_satellite", "test", "kitchen", suggested_object_id="kitchen")
    hass.states.async_set("assist_satellite.kitchen", "idle",
                          {"supported_features": int(AssistSatelliteEntityFeature.ANNOUNCE)})
    result = await _call(hass, "HassBroadcast", {"message": "Dinner"}, _key(cap_broadcast="allow"))
    assert result[1] == "allowed" and _body(result)["partial"] is True and not spoken
    await _until(lambda: spoken == ["Dinner"])


async def test_a_notification_outlives_the_wait(hass):
    sent = []

    async def slow(call):
        await asyncio.sleep(_DELAY)
        sent.append(call.data["message"])
    hass.services.async_register("notify", "mobile_app_phone", slow)
    result = await _call(hass, "send_notification", {"target": "notify.mobile_app_phone", "message": "Hello"},
                         _key(cap_notify="allow"))
    assert result[1] == "allowed"
    assert (_body(result)["sent"], _body(result)["partial"]) == (None, True) and not sent
    await _until(lambda: sent == ["Hello"])


@pytest.mark.parametrize("tool", ["call_service", "HassBroadcast"])
async def test_a_timeout_of_the_devices_own_is_a_failure_not_a_running_action(hass, tool):
    """A library that gave up has answered: nothing is still running."""
    fail_service(hass, "light", "turn_on", TimeoutError())
    fail_service(hass, "assist_satellite", "announce", TimeoutError())
    registry = er.async_get(hass)
    for domain, features in (("light", 0), ("assist_satellite", int(AssistSatelliteEntityFeature.ANNOUNCE))):
        registry.async_get_or_create(domain, "test", "a", suggested_object_id="a")
        hass.states.async_set(f"{domain}.a", "off", {"supported_features": features})
    args = {"message": "Dinner"} if tool == "HassBroadcast" else {
        "domain": "light", "service": "turn_on", "entity_id": "light.a"}
    result = await _call(hass, tool, args, _key(cap_broadcast="allow"), limit=5)
    assert result[1] == "invalid_request" and isinstance(result[0], ReportedFailure)


@pytest.mark.parametrize("ending", ["timeout", "caller"])
@pytest.mark.parametrize("starts", [True, False])
async def test_a_play_goes_on_only_when_a_player_started(hass, starts, ending):
    """Some players answer when the stream ends, so a playing one is left alone and a silent one is cancelled."""
    entity_id = er.async_get(hass).async_get_or_create("media_player", "test", "a", suggested_object_id="a").entity_id
    hass.states.async_set(entity_id, "off")
    outcome: list[str] = []
    called = asyncio.Event()

    async def play(_call):
        if starts:
            hass.states.async_set(entity_id, "playing")
        called.set()
        try:
            await asyncio.sleep(_DELAY)
        except asyncio.CancelledError:
            outcome.append("cancelled")
            raise
        outcome.append("finished")
    hass.services.async_register("media_player", "play_media", play)
    request = asyncio.create_task(_call(hass, "call_service", {
        "domain": "media_player", "service": "play_media", "entity_id": entity_id,
        "service_data": {"media_content_id": "https://radio.example/live", "media_content_type": "music"},
    }, limit=_LIMIT if ending == "timeout" else 5))
    await called.wait()
    if ending == "caller":
        request.cancel()
        with pytest.raises(asyncio.CancelledError):
            await request
    else:
        result = await request
        assert isinstance(result[0], RefusedBeforeWrite) is not starts
    await _until(lambda: outcome)
    assert outcome == (["finished"] if starts else ["cancelled"])


async def test_a_failure_after_the_wait_is_logged_once(hass, caplog):
    async def fails_late(_call):
        await asyncio.sleep(_LIMIT)
        raise OSError("the bridge went away")
    hass.services.async_register("light", "turn_on", fails_late)
    with pytest.raises(CallStillRunning) as late:
        await async_call_action(hass, "light", "turn_on", {}, timeout=0.01)
    assert late.value.stopped is False
    await _until(lambda: "the bridge went away" in caplog.text)
    errors = [record for record in caplog.records if record.levelno >= logging.ERROR]
    assert [record.getMessage() for record in errors] == ["light.turn_on failed after Phoenix stopped waiting for it"]


async def test_home_assistant_ends_a_running_action_when_it_stops(hass, caplog):
    ended = []

    async def endless(_call):
        try:
            await asyncio.Event().wait()
        finally:
            ended.append(True)
    hass.services.async_register("light", "turn_on", endless)
    with pytest.raises(CallStillRunning):
        await async_call_action(hass, "light", "turn_on", {}, timeout=0.01)
    assert not ended
    await hass.async_stop(force=True)
    assert ended
    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
