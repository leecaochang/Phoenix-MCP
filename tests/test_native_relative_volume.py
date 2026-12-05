"""Whole-request semantics for numeric native relative-volume actions."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import config_validation as cv
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.tool_dispatch import async_execute_approved_tool
from custom_components.phoenix_mcp.policy_engine import Permission
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.tools.native import (
    _execute_hass_set_volume_relative,
    _tool_hass_set_volume_relative,
)

NATIVE = "custom_components.phoenix_mcp.tools.native"


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id="access_key",
        name="test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="admin",
        permissions=PermissionTree(),
    )


def _data(*, with_mesa: bool) -> SimpleNamespace:
    return SimpleNamespace(
        mesa=MagicMock() if with_mesa else None,
        mesa_setup_failed=False,
        store=SimpleNamespace(get_settings=lambda: SimpleNamespace(mesa_mode="advisory" if with_mesa else "off")),
    )


# Core's own validation refuses this level, as a player's service schema would.
_BELOW_FULL = cv.make_entity_service_schema(
    {probatio.Required("volume_level"): probatio.All(probatio.Coerce(float), probatio.Range(max=0.99))})


class _Speakers:
    """Media players at these volume levels on a real hass, and a real volume_set service.

    Each call reaches ``answer`` with its data; ``calls`` holds every call Core dispatched.
    """

    def __init__(self, hass, levels: dict[str, float | None], answer=None, schema=None) -> None:
        self.calls: list[dict] = []
        for entity_id, level in levels.items():
            hass.states.async_set(entity_id, "playing", {"friendly_name": entity_id, "volume_level": level})

        async def handler(call) -> None:
            self.calls.append(dict(call.data))
            if answer is not None:
                await answer(call.data)

        hass.services.async_register("media_player", "volume_set", handler, schema=schema)


def _mesa_outcome(
    decision: str,
    *,
    entities: list[str] | None = None,
    approval: object | None = None,
    blocked: list | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        decision=decision,
        entities=entities or [],
        approval=approval,
        blocked=blocked or [],
        warnings=[],
    )


def _plan() -> dict:
    return {
        "_relative_volume_plan_version": 1,
        "target_levels": [
            {"entity_id": "media_player.one", "volume_level": 0.45},
            {"entity_id": "media_player.two", "volume_level": 1.0},
        ],
        "volume_step": 25,
    }


async def test_confirmation_covers_the_complete_frozen_target_mapping(hass):
    speakers = _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9})
    data = _data(with_mesa=True)
    approval = SimpleNamespace(id="approval", expires_at=None)
    gate_result = _mesa_outcome("pending", approval=approval)
    pending = (
        {"content": []},
        "pending_approval",
        "approval:HassSetVolumeRelative:approval",
    )
    with patch(
        f"{NATIVE}.resolve_intent_entities",
        return_value=["media_player.one", "media_player.two"],
    ), patch(f"{NATIVE}.resolve", return_value=Permission.WRITE), patch(
        f"{NATIVE}.async_apply_mesa_to_call",
        AsyncMock(return_value=gate_result),
    ) as mesa_gate, patch(
        f"{NATIVE}._pending_or_inline", AsyncMock(return_value=pending)
    ):
        result = await _tool_hass_set_volume_relative(
            {"name": "Speakers", "volume_step": 25},
            _access_key(),
            hass,
            data,
            request_id="rid",
            client_ip="1.2.3.4",
        )

    assert result[1] == "pending_approval"
    mesa_gate.assert_awaited_once()
    kwargs = mesa_gate.await_args.kwargs
    assert kwargs["entities"] == ["media_player.one", "media_player.two"]
    assert kwargs["service_data_by_entity"] == {
        "media_player.one": {"volume_level": 0.45},
        "media_player.two": {"volume_level": 1.0},
    }
    assert kwargs["approval_args"] == _plan()
    assert kwargs["approval_tool_name"] == "HassSetVolumeRelative"
    assert kwargs["require_all"] is True
    assert speakers.calls == []


async def test_mesa_denial_refuses_the_whole_plan_before_dispatch(hass):
    speakers = _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9})
    data = _data(with_mesa=True)
    gate_result = _mesa_outcome(
        "deny",
        blocked=[("media_player.two", "control_mode:read_only", "read only")],
    )
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE), patch(
        f"{NATIVE}.async_apply_mesa_to_call",
        AsyncMock(return_value=gate_result),
    ), patch(f"{NATIVE}.fire_mesa_blocked_event"):
        _response, outcome, _resource = await _execute_hass_set_volume_relative(
            _plan(), _access_key(), hass, data,
        )

    assert outcome == "denied"
    assert speakers.calls == []


async def test_approved_execution_reuses_levels_instead_of_recomputing_state(hass):
    from homeassistant.helpers import entity_registry as er
    from custom_components.phoenix_mcp.approval_targets import bind_targets

    for name, level in (("one", 0.8), ("two", 0.1)):
        er.async_get(hass).async_get_or_create("media_player", "test", name, suggested_object_id=name)
        hass.states.async_set(f"media_player.{name}", "playing", {"volume_level": level})
    from pytest_homeassistant.common import async_mock_service
    recorded = async_mock_service(hass, "media_player", "volume_set")
    saved_args = bind_targets(_plan(), ["media_player.one", "media_player.two"], hass)
    data = _data(with_mesa=True)
    gate_result = _mesa_outcome(
        "allow", entities=["media_player.one", "media_player.two"]
    )
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE), patch(
        f"{NATIVE}.async_apply_mesa_to_call",
        AsyncMock(return_value=gate_result),
    ) as mesa_gate:
        _response, outcome, _resource = await async_execute_approved_tool(
            "HassSetVolumeRelative", saved_args, _access_key(), hass, data,
        )

    assert outcome == "allowed"
    assert mesa_gate.await_args.kwargs["confirm_approved"] is True
    calls = [call.data for call in recorded]
    assert calls == [
        {"volume_level": 0.45, "entity_id": ["media_player.one"]},
        {"volume_level": 1.0, "entity_id": ["media_player.two"]},
    ]


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (HomeAssistantError("offline"), "denied"),
        (None, "invalid_request"),  # Core's schema refuses the full level
        (asyncio.TimeoutError(), "timeout"),
    ],
)
async def test_partial_group_failures_are_reported(hass, failure, reason):
    async def answer(call_data):
        if call_data["volume_level"] == 1.0:
            raise failure

    _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9},
              answer if failure is not None else None, _BELOW_FULL if failure is None else None)
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            _plan(), _access_key(), hass, _data(with_mesa=False),
        )

    assert outcome == "allowed"
    body = json.loads(response["content"][0]["text"])
    assert body["partial"] is True
    assert [entry["id"] for entry in body["data"]["success"]] == [
        "media_player.one"
    ]
    assert body["data"]["failed"][0]["id"] == "media_player.two"
    assert body["data"]["failed"][0]["reason"] == reason


async def test_distinct_volume_groups_dispatch_concurrently(hass):
    second_started = asyncio.Event()

    async def answer(call_data):
        if call_data["volume_level"] == 0.45:
            await asyncio.wait_for(second_started.wait(), timeout=0.5)
        else:
            second_started.set()

    _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9}, answer)
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            _plan(), _access_key(), hass, _data(with_mesa=False),
        )

    body = json.loads(response["content"][0]["text"])
    assert outcome == "allowed"
    assert body["data"]["failed"] == []
    assert {entry["id"] for entry in body["data"]["success"]} == {
        "media_player.one",
        "media_player.two",
    }


async def test_distinct_volume_groups_have_a_fixed_concurrency_ceiling(hass):
    entity_count = 40
    levels = {
        f"media_player.player_{index}": index / entity_count
        for index in range(entity_count)
    }
    active = 0
    peak = 0

    async def answer(_call_data):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        try:
            await asyncio.sleep(0.005)
        finally:
            active -= 1

    speakers = _Speakers(hass, levels, answer)
    plan = {
        "_relative_volume_plan_version": 1,
        "target_levels": [
            {"entity_id": entity_id, "volume_level": level}
            for entity_id, level in levels.items()
        ],
        "volume_step": 1,
    }
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            plan, _access_key(), hass, _data(with_mesa=False),
        )

    body = json.loads(response["content"][0]["text"])
    assert outcome == "allowed"
    assert len(body["data"]["success"]) == entity_count
    assert len(speakers.calls) == entity_count
    assert peak == 8


async def test_relative_volume_uses_one_deadline_and_reports_undispatched_groups(hass):
    entity_count = 20
    levels = {
        f"media_player.player_{index}": index / entity_count
        for index in range(entity_count)
    }
    cancelled = 0

    async def answer(_call_data):
        nonlocal cancelled
        try:
            await asyncio.Event().wait()
        finally:
            cancelled += 1

    speakers = _Speakers(hass, levels, answer)
    plan = {
        "_relative_volume_plan_version": 1,
        "target_levels": [
            {"entity_id": entity_id, "volume_level": level}
            for entity_id, level in levels.items()
        ],
        "volume_step": 1,
    }
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE), patch(
        f"{NATIVE}.PROXY_TIMEOUT_SECONDS", 0.02,
    ):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            plan, _access_key(), hass, _data(with_mesa=False),
        )

    body = json.loads(response["content"][0]["text"])
    reasons = [entry["reason"] for entry in body["data"]["failed"]]
    assert outcome == "allowed"
    assert body["partial"] is True
    assert len(speakers.calls) == 8
    assert cancelled == 8
    assert reasons.count("timeout") == 8
    assert reasons.count("deadline_exceeded") == entity_count - 8


async def test_deadline_stops_queue_when_service_suppresses_cancellation(hass):
    entity_count = 20
    levels = {
        f"media_player.player_{index}": index / entity_count
        for index in range(entity_count)
    }
    async def answer(_call_data):
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            return

    speakers = _Speakers(hass, levels, answer)
    plan = {
        "_relative_volume_plan_version": 1,
        "target_levels": [
            {"entity_id": entity_id, "volume_level": level}
            for entity_id, level in levels.items()
        ],
        "volume_step": 1,
    }
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE), patch(
        f"{NATIVE}.PROXY_TIMEOUT_SECONDS", 0.02,
    ):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            plan, _access_key(), hass, _data(with_mesa=False),
        )

    body = json.loads(response["content"][0]["text"])
    reasons = [entry["reason"] for entry in body["data"]["failed"]]
    assert outcome == "allowed"
    assert body["data"]["success"] == []
    assert len(speakers.calls) == 8
    assert reasons.count("timeout") == 8
    assert reasons.count("deadline_exceeded") == entity_count - 8


async def test_relative_volume_cancellation_stops_workers_and_propagates(hass):
    levels = {
        f"media_player.player_{index}": index / 20
        for index in range(20)
    }
    started = asyncio.Event()
    cancelled = 0

    async def answer(_call_data):
        nonlocal cancelled
        started.set()
        try:
            await asyncio.Event().wait()
        finally:
            cancelled += 1

    speakers = _Speakers(hass, levels, answer)
    plan = {
        "_relative_volume_plan_version": 1,
        "target_levels": [
            {"entity_id": entity_id, "volume_level": level}
            for entity_id, level in levels.items()
        ],
        "volume_step": 1,
    }
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        task = asyncio.create_task(_execute_hass_set_volume_relative(
            plan, _access_key(), hass, _data(with_mesa=False),
        ))
        await started.wait()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert len(speakers.calls) == 8
    assert cancelled == 8


@pytest.mark.parametrize("reverse", [False, True])
async def test_all_failed_groups_keep_details_with_deterministic_outcome(hass, reverse):
    async def answer(call_data):
        if call_data["volume_level"] == 0.45:
            raise HomeAssistantError("offline")

    # Core's schema refuses the full level before the handler runs.
    _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9}, answer, _BELOW_FULL)
    plan = _plan()
    if reverse:
        plan["target_levels"].reverse()
    with patch(f"{NATIVE}.resolve", return_value=Permission.WRITE):
        response, outcome, _resource = await _execute_hass_set_volume_relative(
            plan, _access_key(), hass, _data(with_mesa=False),
        )

    body = json.loads(response["content"][0]["text"])
    failed = {entry["id"]: entry["reason"] for entry in body["data"]["failed"]}
    assert outcome == "invalid_request"
    assert response["isError"] is True
    assert body["data"]["success"] == []
    assert failed == {
        "media_player.one": "denied",
        "media_player.two": "invalid_request",
    }
    assert "partial" not in body


async def test_unversioned_frozen_plan_is_refused_before_dispatch(hass):
    speakers = _Speakers(hass, {"media_player.one": 0.2, "media_player.two": 0.9})
    plan = _plan()
    plan.pop("_relative_volume_plan_version")

    response, outcome, _resource = await _execute_hass_set_volume_relative(
        plan, _access_key(), hass, _data(with_mesa=False),
    )

    assert outcome == "invalid_request"
    assert "invalid relative-volume target plan" in response["content"][0]["text"]
    assert speakers.calls == []


async def test_missing_current_volume_refuses_before_mesa_or_dispatch(hass):
    speakers = _Speakers(hass, {"media_player.one": 0.2, "media_player.two": None})
    mesa_gate = AsyncMock()
    with patch(
        f"{NATIVE}.resolve_intent_entities",
        return_value=["media_player.one", "media_player.two"],
    ), patch(f"{NATIVE}.async_apply_mesa_to_call", mesa_gate):
        response, outcome, _resource = await _tool_hass_set_volume_relative(
            {"name": "Speakers", "volume_step": 25},
            _access_key(),
            hass,
            _data(with_mesa=True),
        )

    assert outcome == "invalid_request"
    assert "current volume is unavailable" in response["content"][0]["text"]
    mesa_gate.assert_not_awaited()
    assert speakers.calls == []
