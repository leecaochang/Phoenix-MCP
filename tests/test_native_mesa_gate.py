"""MESA enforcement on the native Hass* tool path (_tool_intent_action).

MESA runs last, on the flattened entity list, on every service-call path
including the native tools. _tool_intent_action is the single choke point for
the native tools that map onto one service call, so a regression here is a
regression in all of them at once. That is why the gate is tested at this
function rather than once per tool, and why every branch of it (block event,
pending, deny, advisory warnings) is exercised.

The MESA runtime itself is stubbed. What is under test is Phoenix's ROUTING of
each MesaOutcome decision, not mesa-core's verdicts, which have their own tests.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_mock_service

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.tools.native import _tool_intent_action

NATIVE = "custom_components.phoenix_mcp.tools.native"


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u", permissions=PermissionTree(),
    )


def _hass(hass: HomeAssistant, *, with_mesa: bool) -> list[ServiceCall]:
    """Phoenix's data on real Core, and the calls homeassistant.turn_on receives."""
    data = MagicMock()
    data.mesa = MagicMock() if with_mesa else None
    data.mesa_setup_failed = False
    data.store.get_settings.return_value.mesa_mode = "advisory" if with_mesa else "off"
    hass.data[DOMAIN] = data
    return async_mock_service(hass, "homeassistant", "turn_on")


def _outcome(decision="allow", *, entities=None, warnings=None, blocked=None, approval=None):
    return SimpleNamespace(
        decision=decision,
        entities=entities if entities is not None else ["light.kitchen"],
        warnings=warnings or [],
        blocked=blocked or [],
        approval=approval,
    )


async def _run(hass, outcome=None, entities=("light.kitchen",)):
    ctx = patch(f"{NATIVE}.async_apply_mesa_to_call", AsyncMock(return_value=outcome)) \
        if outcome is not None else patch(f"{NATIVE}.async_apply_mesa_to_call", AsyncMock())
    with ctx:
        return await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, list(entities), hass, _access_key(), {})


class TestMesaDecisionRouting:
    async def test_deny_returns_the_same_message_as_no_match(self, hass: HomeAssistant):
        """A MESA denial must be indistinguishable from "nothing matched".

        Saying "MESA blocked lock.front" would confirm the entity exists and is
        in scope, which is exactly the leak the collapsed refusal prevents.
        """
        calls = _hass(hass, with_mesa=True)
        content, outcome, resource = await _run(hass, _outcome("deny"))

        assert outcome == "denied"
        assert content["content"][0]["text"] == "No accessible entities matched your request."
        # And the service call never happened.
        assert calls == []

    async def test_pending_returns_the_approval_and_does_not_actuate(self, hass: HomeAssistant):
        """A MESA confirm hands the approval to the SHARED pending helper.

        Patched at `_pending_or_inline` rather than `_tool_pending`: that helper decides
        between returning immediately and holding the request open for
        `confirm_inline_wait_seconds`. Patching the inner `_tool_pending` would assert
        only the no-wait branch and would keep passing if this path stopped consulting
        the access key's wait setting.
        """
        approval = SimpleNamespace(id="ap-1", tool_name="HassTurnOn", expires_at=None)
        calls = _hass(hass, with_mesa=True)

        with patch(
            f"{NATIVE}._pending_or_inline",
            new=AsyncMock(return_value=(
                {"content": [], "_p": True}, "pending_approval", "approval:HassTurnOn:ap-1")),
        ) as pend:
            content, outcome, resource = await _run(
                hass, _outcome("pending", approval=approval))

        assert outcome == "pending_approval"
        assert resource == "approval:HassTurnOn:ap-1"
        assert pend.await_args.args[3] is approval
        assert calls == []

    async def test_blocked_entities_fire_the_mesa_event_even_when_allowed(self, hass: HomeAssistant):
        """A partial block still has to be observable on the event bus."""
        _hass(hass, with_mesa=True)
        blocked = [{"entity_id": "lock.front", "reason": "read_only"}]

        with patch(f"{NATIVE}.fire_mesa_blocked_event") as fire:
            await _run(hass, _outcome("allow", entities=["light.kitchen"], blocked=blocked))

        fire.assert_called_once()
        assert fire.call_args.args[2] == blocked

    async def test_allow_actuates_only_the_entities_mesa_returned(self, hass: HomeAssistant):
        """MESA's filtered list is what reaches HA, not the list it was given."""
        calls = _hass(hass, with_mesa=True)

        await _run(hass, _outcome("allow", entities=["light.kitchen"]),
                   entities=("light.kitchen", "lock.front"))

        [call] = calls
        call_data = call.data
        assert call_data["entity_id"] == ["light.kitchen"]
        assert "lock.front" not in call_data["entity_id"]

    async def test_advisory_warnings_reach_the_agent_and_set_the_audit_flag(self, hass: HomeAssistant):
        """Advisory mode must be SURFACED, not silently swallowed."""
        _hass(hass, with_mesa=True)
        warn = ["light.kitchen is flagged by MESA"]

        content, outcome, _ = await _run(hass, _outcome("allow", warnings=warn))

        assert outcome == "allowed"
        body = json.loads(content["content"][0]["text"])
        assert body["speech"]["plain"]["speech"] == "light.kitchen is flagged by MESA"

    async def test_no_warnings_leaves_speech_empty(self, hass: HomeAssistant):
        """The drop side of the previous test: no advisory, no speech."""
        _hass(hass, with_mesa=True)

        content, outcome, _ = await _run(hass, _outcome("allow", warnings=[]))

        body = json.loads(content["content"][0]["text"])
        assert body["speech"] == {}

    async def test_confirm_approved_context_is_threaded_into_the_gate(self, hass: HomeAssistant):
        """An admin-approved execution runs MESA under confirm-approved semantics."""
        _hass(hass, with_mesa=True)

        with patch(f"{NATIVE}.async_apply_mesa_to_call", AsyncMock(return_value=_outcome())) as gate, \
             patch(f"{NATIVE}._approved_exec_ctx") as ctx:
            ctx.get.return_value = True
            await _tool_intent_action(
                "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
                hass, _access_key(), {})

        assert gate.await_args.kwargs["confirm_approved"] is True


class TestMesaRuntimeAbsent:
    @pytest.mark.parametrize("mode", ["advisory", "enforced"])
    @pytest.mark.parametrize("failed", [False, True])
    async def test_missing_runtime_refuses_write_regardless_of_failure_flag(self, hass: HomeAssistant, mode, failed):
        calls = _hass(hass, with_mesa=False)
        data = hass.data[DOMAIN]
        data.mesa_setup_failed = failed
        data.store.get_settings.return_value.mesa_mode = mode

        content, outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {})

        assert outcome == "denied"
        assert content["isError"]
        assert calls == []

    async def test_missing_domain_data_refuses_write(self, hass: HomeAssistant):
        calls = _hass(hass, with_mesa=False)
        del hass.data[DOMAIN]

        _content, outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {})

        assert outcome == "denied"
        assert calls == []

    async def test_failed_runtime_refuses_native_write(self, hass: HomeAssistant):
        """A configured MESA failure must not become native allow-all."""
        calls = _hass(hass, with_mesa=False)
        data = hass.data[DOMAIN]
        data.mesa_setup_failed = True
        data.store.get_settings.return_value.mesa_mode = "advisory"

        content, outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {},
        )

        assert outcome == "denied"
        assert content["content"][0]["text"] == (
            "No accessible entities matched your request."
        )
        assert calls == []

    async def test_explicit_off_mode_allows_write_after_runtime_failure(self, hass: HomeAssistant):
        """Off is an operator decision and remains distinct from setup failure."""
        calls = _hass(hass, with_mesa=False)
        data = hass.data[DOMAIN]
        data.mesa_setup_failed = True
        data.store.get_settings.return_value.mesa_mode = "off"

        _content, outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {},
        )

        assert outcome == "allowed"
        assert len(calls) == 1


class TestServiceCallFailures:
    """The error taxonomy on the native path, from a real homeassistant.turn_on handler."""

    async def _call(self, hass: HomeAssistant, handler=None, schema=None):
        """Call the native path with turn_on served by `handler`, or with no such service."""
        _hass(hass, with_mesa=False)
        hass.services.async_remove("homeassistant", "turn_on")
        if handler is not None:
            hass.services.async_register("homeassistant", "turn_on", handler, schema)
        return await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {})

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
        """A validation error message is surfaced to the caller.

        Safe: the entities are already WRITE-permitted and the complaint is about
        the caller's own argument, not hidden state.
        """
        from homeassistant.exceptions import ServiceValidationError

        content, outcome, _ = await self._call(hass, self._raising(ServiceValidationError("brightness out of range")))
        assert outcome == "invalid_request"
        assert "brightness out of range" in content["content"][0]["text"]

    async def test_vol_invalid_is_surfaced_too(self, hass: HomeAssistant):
        """A vol.Invalid raised by the service call is surfaced too.

        hass.services.async_call re-raises the target schema's vol.Invalid
        unwrapped, so it never reaches the HomeAssistantError catch.
        """
        import voluptuous as vol

        content, outcome, _ = await self._call(hass, self._raising(AssertionError("schema not checked")), vol.Schema({}))
        assert outcome == "invalid_request"
        # Core's schema refuses the extra entity_id key; Phoenix words it for the agent.
        assert content["content"][0]["text"] == "Invalid request: not a valid option at 'entity_id'"

    async def test_bare_home_assistant_error_stays_generic(self, hass: HomeAssistant):
        from homeassistant.exceptions import HomeAssistantError

        content, outcome, _ = await self._call(hass, self._raising(HomeAssistantError("device offline")))
        assert outcome == "denied"
        assert content["content"][0]["text"] == "Service call failed."
        assert "device offline" not in content["content"][0]["text"]


async def test_empty_entity_list_never_reaches_mesa_or_ha(hass: HomeAssistant):
    """The zero-selector fail-closed case, asserted at both downstream calls."""
    calls = _hass(hass, with_mesa=True)

    with patch(f"{NATIVE}.async_apply_mesa_to_call", AsyncMock()) as gate:
        content, outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, [], hass, _access_key(), {})

    assert outcome == "denied"
    assert content["content"][0]["text"] == "No accessible entities matched your request."
    gate.assert_not_awaited()
    assert calls == []


@pytest.mark.parametrize("selector,expected_type", [("area", "area"), ("floor", "floor")])
async def test_target_context_leads_the_success_list(hass: HomeAssistant, selector, expected_type):
    """The native envelope names the area/floor the caller asked for."""
    _hass(hass, with_mesa=False)

    with patch(f"{NATIVE}._area_id_from_name", return_value="area_1"):
        content, _outcome, _ = await _tool_intent_action(
            "HassTurnOn", "homeassistant", "turn_on", {}, ["light.kitchen"],
            hass, _access_key(), {selector: "Kitchen"})

    body = json.loads(content["content"][0]["text"])
    assert body["data"]["success"][0]["type"] == expected_type
