"""The guardrails on the native Hass* tool path.

_tool_intent_action is the one choke point for the native tools that map onto one service
call, so every decision of its gate (refuse, ask, keep a subset) is exercised there against
real rules and a real service registration. HassCancelAllTimers, HassBroadcast and the
relative-volume plan actuate with their own service calls and reach the same gate through
_rule_gate_native; each is checked that a Read-only target is not actuated.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_capture_events, async_mock_service

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionTree,
)
from custom_components.phoenix_mcp.const import ANNOUNCE_BIT, DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.policy_engine import Permission
from custom_components.phoenix_mcp.request_authority import _approved_exec_ctx
from custom_components.phoenix_mcp.tools.native import (
    _tool_hass_broadcast, _tool_hass_cancel_all_timers, _tool_hass_set_volume_relative, _tool_intent_action,
)

NATIVE = "custom_components.phoenix_mcp.tools.native"
_NO_MATCH = "No accessible entities matched your request."


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="admin",
        persona="power_user", permissions=PermissionTree(), cap_broadcast="allow",
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _registered(hass: HomeAssistant, *entity_ids: str) -> None:
    """Registry entries, so an approval can bind to them."""
    registry = er.async_get(hass)
    for entity_id in entity_ids:
        domain, object_id = entity_id.split(".", 1)
        registry.async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
        hass.states.async_set(entity_id, "off")


async def _turn_on(hass: HomeAssistant, entities=("light.kitchen",), selector: dict | None = None):
    return await _tool_intent_action(
        "HassTurnOn", "homeassistant", "turn_on", {}, list(entities), hass, _access_key(), selector or {})


class TestRuleDecisionRouting:
    async def test_a_refusal_returns_the_same_message_as_no_match(self, hass: HomeAssistant):
        """A refused entity is indistinguishable from "nothing matched", so its existence does not leak."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "lock.front", "read_only")
        calls = async_mock_service(hass, "homeassistant", "turn_on")

        content, outcome, _resource = await _turn_on(hass, ("lock.front",))

        assert outcome == "denied"
        assert content["content"][0]["text"] == _NO_MATCH
        assert calls == []

    @pytest.mark.parametrize("mode", ["read_only", "hide"])
    async def test_allow_actuates_only_the_entities_the_rules_kept(self, hass: HomeAssistant, mode):
        """The gate's filtered list is what reaches Home Assistant, not the list it was given."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "lock.front", mode)
        calls = async_mock_service(hass, "homeassistant", "turn_on")

        _content, outcome, _resource = await _turn_on(hass, ("light.kitchen", "lock.front"))

        assert outcome == "allowed"
        [call] = calls
        assert call.data["entity_id"] == ["light.kitchen"]

    async def test_a_refused_entity_fires_the_blocked_event_even_when_others_run(self, hass: HomeAssistant):
        """A partial refusal stays observable on the event bus."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "lock.front", "read_only")
        async_mock_service(hass, "homeassistant", "turn_on")
        events = async_capture_events(hass, f"{DOMAIN}_rule_blocked")

        await _turn_on(hass, ("light.kitchen", "lock.front"))
        await hass.async_block_till_done()

        assert [(event.data["entity_id"], event.data["rule_applied"]) for event in events] == [
            ("lock.front", "rule:read_only")]

    async def test_confirm_queues_one_approval_and_does_not_actuate(self, hass: HomeAssistant):
        """A Confirm entity hands its approval to the shared pending helper, which decides whether to wait."""
        _registered(hass, "light.kitchen")
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "light.kitchen", "confirm")
        calls = async_mock_service(hass, "homeassistant", "turn_on")
        held = ({"content": [], "_p": True}, "pending_approval", "approval:HassTurnOn:ap-1")

        with patch(f"{NATIVE}._pending_or_inline", new=AsyncMock(return_value=held)) as pend:
            content, outcome, resource = await _turn_on(hass)

        assert (content, outcome, resource) == held
        [approval] = data.store.get_pending_approvals()
        assert pend.await_args.args[3].id == approval["id"]
        assert calls == []

    async def test_an_approved_replay_runs_a_confirm_entity(self, hass: HomeAssistant):
        """Under an approved execution Confirm is satisfied and the call goes through."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "light.kitchen", "confirm")
        calls = async_mock_service(hass, "homeassistant", "turn_on")

        token = _approved_exec_ctx.set(True)
        try:
            _content, outcome, _resource = await _turn_on(hass)
        finally:
            _approved_exec_ctx.reset(token)

        assert outcome == "allowed"
        assert len(calls) == 1
        assert data.store.get_pending_approvals() == []

    async def test_an_approved_replay_still_refuses_a_read_only_entity(self, hass: HomeAssistant):
        """An approval satisfies Confirm, never a refusal."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "light.kitchen", "read_only")
        calls = async_mock_service(hass, "homeassistant", "turn_on")

        token = _approved_exec_ctx.set(True)
        try:
            _content, outcome, _resource = await _turn_on(hass)
        finally:
            _approved_exec_ctx.reset(token)

        assert outcome == "denied"
        assert calls == []

    async def test_an_allowed_call_leaves_speech_empty(self, hass: HomeAssistant):
        """The rules add no speech to a call they let through."""
        data = _data(hass)
        await data.rules.async_set(hass, "domains", "lock", "read_only")
        async_mock_service(hass, "homeassistant", "turn_on")

        content, _outcome, _resource = await _turn_on(hass)

        assert json.loads(content["content"][0]["text"])["speech"] == {}

    async def test_missing_domain_data_refuses_the_write(self, hass: HomeAssistant):
        """With no Phoenix runtime there are no rules to read, so nothing is actuated."""
        calls = async_mock_service(hass, "homeassistant", "turn_on")
        hass.data.pop(DOMAIN, None)

        _content, outcome, _resource = await _turn_on(hass)

        assert outcome == "denied"
        assert calls == []


class TestServiceCallFailures:
    """The error taxonomy on the native path, from a real homeassistant.turn_on handler."""

    async def _call(self, hass: HomeAssistant, handler=None, schema=None):
        """Call the native path with turn_on served by `handler`, or with no such service."""
        _data(hass)
        if handler is not None:
            hass.services.async_register("homeassistant", "turn_on", handler, schema)
        else:
            hass.services.async_remove("homeassistant", "turn_on")
        return await _turn_on(hass)

    @staticmethod
    def _raising(exc):
        """A service handler that raises `exc`."""
        async def handler(_call: ServiceCall) -> None:
            raise exc
        return handler

    async def test_timeout_reports_partial_success_not_an_error(self, hass: HomeAssistant, monkeypatch):
        """A slow service is dispatched, not failed."""
        async def slow(_call: ServiceCall) -> None:
            await asyncio.sleep(5)

        monkeypatch.setattr(f"{NATIVE}.PROXY_TIMEOUT_SECONDS", 0.01)
        content, outcome, _ = await self._call(hass, slow)
        assert outcome == "allowed"
        body = json.loads(content["content"][0]["text"])
        assert body["success"] is True and body["partial"] is True

    async def test_service_not_found_stays_opaque(self, hass: HomeAssistant):
        """A native ServiceNotFound is an internal mapping bug, never a hint."""
        content, outcome, _ = await self._call(hass)
        assert outcome == "denied"
        assert content["content"][0]["text"] == "Service call failed."

    async def test_validation_error_message_is_surfaced(self, hass: HomeAssistant):
        """The entities are already WRITE-permitted and the complaint is about the caller's own argument."""
        from homeassistant.exceptions import ServiceValidationError

        content, outcome, _ = await self._call(hass, self._raising(ServiceValidationError("brightness out of range")))
        assert outcome == "invalid_request"
        assert "brightness out of range" in content["content"][0]["text"]

    async def test_vol_invalid_is_surfaced_too(self, hass: HomeAssistant):
        """hass.services.async_call re-raises the target schema's vol.Invalid unwrapped."""
        import voluptuous as vol

        content, outcome, _ = await self._call(hass, self._raising(AssertionError("schema not checked")), vol.Schema({}))
        assert outcome == "invalid_request"
        # Core's schema refuses the extra entity_id key; Phoenix words it for the agent.
        assert content["content"][0]["text"] == "Invalid request: not a valid option at 'entity_id'"

    @pytest.mark.parametrize("error", [
        pytest.param("ha", id="home-assistant-error"),
        pytest.param("library", id="integration-library-error"),
    ])
    async def test_a_failed_call_is_reported_without_its_text(self, hass: HomeAssistant, error):
        """A call Home Assistant or the integration's own library failed is a reported failure, not
        a refusal and not an unknown outcome; the native path passes no reason on."""
        from homeassistant.exceptions import HomeAssistantError
        from custom_components.phoenix_mcp.tool_common import ReportedFailure

        exc = HomeAssistantError("device offline") if error == "ha" else ConnectionResetError("device offline")
        content, outcome, _ = await self._call(hass, self._raising(exc))
        assert outcome == "invalid_request"
        assert isinstance(content, ReportedFailure)
        text = content["content"][0]["text"]
        assert "device offline" not in text and "homeassistant.turn_on" in text

    async def test_a_refusal_by_home_assistant_stays_a_refusal(self, hass: HomeAssistant):
        """Unauthorized is a refusal, not a failure."""
        from homeassistant.exceptions import Unauthorized

        content, outcome, _ = await self._call(hass, self._raising(Unauthorized()))
        assert outcome == "denied"
        assert content["content"][0]["text"] == "Service call failed."

    async def test_a_lapsed_authority_is_never_reported_as_a_failure(self, hass: HomeAssistant):
        """The dispatcher's own authority error passes through the broad handler."""
        from custom_components.phoenix_mcp.request_authority import AuthorityChangedError

        with pytest.raises(AuthorityChangedError):
            await self._call(hass, self._raising(AuthorityChangedError("Unauthorized.")))


async def test_empty_entity_list_never_reaches_the_gate_or_home_assistant(hass: HomeAssistant):
    """The zero-selector fail-closed case, asserted at both downstream calls."""
    _data(hass)
    calls = async_mock_service(hass, "homeassistant", "turn_on")

    with patch(f"{NATIVE}.async_apply_rules_to_call", AsyncMock()) as gate:
        content, outcome, _ = await _turn_on(hass, ())

    assert outcome == "denied"
    assert content["content"][0]["text"] == _NO_MATCH
    gate.assert_not_awaited()
    assert calls == []


@pytest.mark.parametrize("selector,expected_type", [("area", "area"), ("floor", "floor")])
async def test_target_context_leads_the_success_list(hass: HomeAssistant, selector, expected_type):
    """The native envelope names the area or floor the caller asked for."""
    _data(hass)
    async_mock_service(hass, "homeassistant", "turn_on")

    with patch(f"{NATIVE}._area_id_from_name", return_value="area_1"):
        content, _outcome, _ = await _turn_on(hass, selector={selector: "Kitchen"})

    body = json.loads(content["content"][0]["text"])
    assert body["data"]["success"][0]["type"] == expected_type


class TestCancelAllTimers:
    @pytest.mark.parametrize("mode", ["read_only", "hide"])
    async def test_a_read_only_timer_is_not_cancelled(self, hass: HomeAssistant, mode):
        """Asserted on the real service: the timer the rules refuse is not cancelled."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "timer.laundry", mode)
        fired: list = []
        hass.services.async_register("timer", "cancel", fired.append)

        with patch(f"{NATIVE}.resolve_intent_entities", return_value=["timer.laundry"]):
            _content, outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)
        await hass.async_block_till_done()

        assert fired == [], "a Read-only timer was cancelled anyway"
        assert outcome == "denied"

    async def test_an_unruled_timer_still_cancels(self, hass: HomeAssistant):
        """The gate does not break the ordinary case."""
        data = _data(hass)
        await data.rules.async_set(hass, "domains", "lock", "read_only")
        fired: list = []
        hass.services.async_register("timer", "cancel", fired.append)

        with patch(f"{NATIVE}.resolve_intent_entities", return_value=["timer.laundry"]):
            _content, outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)
        await hass.async_block_till_done()

        assert len(fired) == 1
        assert outcome == "allowed"

    async def test_the_reported_count_is_what_the_rules_allowed(self, hass: HomeAssistant):
        """speech_slots must not claim timers the rules stopped; the count is what the caller acts on next."""
        data = _data(hass)
        await data.rules.async_set(hass, "entities", "timer.blocked", "read_only")
        hass.services.async_register("timer", "cancel", lambda call: None)

        with patch(f"{NATIVE}.resolve_intent_entities", return_value=["timer.ok", "timer.blocked"]):
            content, outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)
        await hass.async_block_till_done()

        assert outcome == "allowed"
        assert json.loads(content["content"][0]["text"])["speech_slots"]["canceled"] == 1

    async def test_zero_timers_still_reports_speech_slots(self, hass: HomeAssistant):
        """Native parity: speech_slots is unconditional, including zero."""
        _data(hass)
        with patch(f"{NATIVE}.resolve_intent_entities", return_value=[]):
            content, outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)

        assert json.loads(content["content"][0]["text"])["speech_slots"] == {"canceled": 0}
        assert outcome == "allowed"

    async def test_a_key_that_cannot_write_any_timer_cancels_none_and_learns_nothing(self, hass: HomeAssistant):
        """Running timers the key cannot write answer like no timers at all: Home Assistant's own empty answer."""
        _data(hass)
        hass.states.async_set("timer.kitchen", "active")
        cancelled: list = []
        hass.services.async_register("timer", "cancel", cancelled.append)
        content, outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)
        await hass.async_block_till_done()

        hass.states.async_remove("timer.kitchen")
        empty, empty_outcome, _ = await _tool_hass_cancel_all_timers({}, _access_key(), hass)

        assert cancelled == []
        assert (outcome, json.loads(content["content"][0]["text"])) == (
            empty_outcome, json.loads(empty["content"][0]["text"]))
        assert json.loads(content["content"][0]["text"])["speech_slots"] == {"canceled": 0}


class TestBroadcast:
    @staticmethod
    def _satellite(hass: HomeAssistant, entity_id: str = "assist_satellite.kitchen") -> str:
        hass.states.async_set(entity_id, "idle", {"supported_features": ANNOUNCE_BIT})
        return entity_id

    @pytest.mark.parametrize("mode", ["read_only", "hide"])
    async def test_a_read_only_satellite_is_not_announced_to(self, hass: HomeAssistant, mode):
        """A satellite the rules refuse hears nothing."""
        eid = self._satellite(hass)
        data = _data(hass)
        await data.rules.async_set(hass, "entities", eid, mode)
        fired: list = []
        hass.services.async_register("assist_satellite", "announce", fired.append)

        with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
            _content, outcome, _ = await _tool_hass_broadcast({"message": "hi"}, _access_key(), hass)
        await hass.async_block_till_done()

        assert fired == [], "a Read-only satellite was announced to anyway"
        assert outcome == "denied"

    async def test_an_unruled_satellite_still_announces(self, hass: HomeAssistant):
        """The gate does not break the ordinary case."""
        self._satellite(hass)
        _data(hass)
        fired: list = []
        hass.services.async_register("assist_satellite", "announce", fired.append)

        with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
            _content, outcome, _ = await _tool_hass_broadcast({"message": "hi"}, _access_key(), hass)
        await hass.async_block_till_done()

        assert len(fired) == 1
        assert outcome == "allowed"

    async def test_only_satellites_that_announce_are_chosen(self, hass: HomeAssistant):
        """A satellite that cannot announce is left out of the broadcast."""
        from homeassistant.components.assist_satellite.const import AssistSatelliteEntityFeature

        hass.states.async_set("assist_satellite.announces", "idle",
                              {"supported_features": int(AssistSatelliteEntityFeature.ANNOUNCE)})
        hass.states.async_set("assist_satellite.converses", "idle",
                              {"supported_features": int(AssistSatelliteEntityFeature.START_CONVERSATION)})
        _data(hass)
        fired: list = []
        hass.services.async_register("assist_satellite", "announce", fired.append)

        with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
            _content, outcome, _ = await _tool_hass_broadcast({"message": "hi"}, _access_key(), hass)
        await hass.async_block_till_done()

        assert outcome == "allowed"
        assert [call.data["entity_id"] for call in fired] == [["assist_satellite.announces"]]


async def test_a_read_only_speaker_refuses_the_whole_relative_volume_plan(hass: HomeAssistant):
    """The relative-volume plan is all or nothing, so one Read-only player sets no level anywhere."""
    for name, level in (("one", 0.2), ("two", 0.9)):
        hass.states.async_set(f"media_player.{name}", "playing", {"volume_level": level})
    calls = async_mock_service(hass, "media_player", "volume_set")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "media_player.two", "read_only")

    with patch(f"{NATIVE}.resolve_intent_entities", return_value=["media_player.one", "media_player.two"]), \
         patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        _content, outcome, _ = await _tool_hass_set_volume_relative(
            {"name": "Speakers", "volume_step": 25}, _access_key(), hass, data, request_id="rid")

    assert outcome == "denied"
    assert calls == []
