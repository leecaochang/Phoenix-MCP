"""delete_entity with entity_ids: one approval removes a batch, each entity checked on its own.

A batch is the way to clear many orphaned registry entries at once. Each entity meets the same
scope, MESA and current-authority checks a single removal meets, at the call and again when it
applies; one that fails is refused on its own row and never joins the approval, and an approved
batch never widens past what it named.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DELETE_ENTITY_MAX_BATCH, DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa, evaluate_registry_action
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.version_store import VersionStore

_GATE = "custom_components.phoenix_mcp.tools.registry._gate"
_MESA_APPROVAL = "custom_components.phoenix_mcp.tools.registry._create_registry_mesa_approval"
_FINGERPRINTS = "_registry_mesa_fingerprints"


def _key(*, cap: str = "allow") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="bulk-delete", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_registry_write=cap,
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
    )


def _profile(key: str, mode: str, reason: str = "Bulk delete test") -> SemanticProfile:
    return SemanticProfile.from_dict(
        key, {"semantic_profile": {"operational_boundaries": {"control_mode": mode, "control_reason": reason}}},
        default_origin=MetadataOrigin.USER,
    )


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _data(hass: HomeAssistant, mesa_mode: str = "off") -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode=mesa_mode)
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    history = MagicMock()
    history.async_save = AsyncMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=await async_setup_mesa(hass, mesa_mode), versions=VersionStore(history))
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def orphans(hass: HomeAssistant) -> list[str]:
    """Three readable lights whose integration is gone, and one sensor outside the key's scope."""
    entry = MockConfigEntry(domain="test_integration", entry_id="gone")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    ids = []
    for name in ("one", "two", "three"):
        entity = registry.async_get_or_create("light", "test_integration", f"orphan-{name}", config_entry=entry,
                                              suggested_object_id=f"orphan_{name}")
        hass.states.async_set(entity.entity_id, "unavailable", {"restored": True})
        ids.append(entity.entity_id)
    sensor = registry.async_get_or_create("sensor", "test_integration", "orphan-sensor", config_entry=entry,
                                          suggested_object_id="orphan_sensor")
    hass.states.async_set(sensor.entity_id, "unavailable", {"restored": True})
    return [*ids, sensor.entity_id]


async def test_an_allowed_batch_removes_each_entity_and_answers_briefly(hass: HomeAssistant, orphans):
    one, two, three, sensor = orphans
    data = await _data(hass)
    registry = er.async_get(hass)

    content, outcome, resource = await _call_tool(
        "delete_entity", {"entity_ids": [one, two, three, sensor]}, _key(), hass, data)

    body = _body(content)
    assert outcome == "allowed" and resource == "entities:3" and not content.get("isError")
    assert body["succeeded"] == 3 and body["failed"] == 1
    assert body["entities"][:3] == [{"entity_id": eid, "deleted": True} for eid in (one, two, three)]
    assert body["entities"][3]["entity_id"] == sensor and "refused" in body["entities"][3]
    assert all(registry.async_get(eid) is None for eid in (one, two, three))
    assert registry.async_get(sensor) is not None
    # One history record per removed entity, and the history file saved once.
    assert sorted(record.resource_id for record in data.versions.list_recent()) == sorted([one, two, three])
    data.versions._store.async_save.assert_awaited_once()


async def test_a_batch_where_every_entity_is_refused_is_an_error(hass: HomeAssistant, orphans):
    data = await _data(hass)
    content, outcome, _ = await _call_tool("delete_entity", {"entity_ids": [orphans[3], "light.never_was"]},
                                           _key(), hass, data)
    assert content.get("isError") and outcome in ("not_found", "invalid_request", "denied")
    assert _body(content)["succeeded"] == 0


async def test_a_confirm_key_gets_one_approval_that_lists_every_entity_it_removes(hass: HomeAssistant, orphans):
    one, two, _three, sensor = orphans
    data = await _data(hass)
    pending = ({"content": [{"type": "text", "text": "{\"status\": \"pending_approval\"}"}]}, "pending_approval", "approval:1")
    gate = AsyncMock(return_value=pending)

    with patch(_GATE, gate):
        content, outcome, _ = await _call_tool("delete_entity", {"entity_ids": [one, sensor, two]},
                                               _key(cap="confirm"), hass, data)

    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    assert saved == {"entity_ids": [one, two]}
    diff = await gate.await_args.kwargs["diff"]()
    assert diff["summary_key"] == "diff.delete_entity.bulk" and diff["summary_params"]["count"] == 2
    assert [row["entity_id"] for row in diff["preview"]["entities"]] == [one, two]
    assert "orphan stays gone" in diff["preview"]["warning"]
    refused = json.loads(content["content"][-1]["text"])
    assert [row["entity_id"] for row in refused["refused_before_approval"]] == [sensor]
    assert er.async_get(hass).async_get(one) is not None

    result, outcome, _ = await async_execute_approved_tool("delete_entity", saved, _key(cap="confirm"), hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert er.async_get(hass).async_get(two) is None


async def test_one_mesa_confirm_entity_sends_the_whole_batch_to_one_approval(hass: HomeAssistant, orphans):
    one, two, _three, _sensor = orphans
    data = await _data(hass, "enforced")
    data.mesa.store.set(one, _profile(one, "confirm"))
    create = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "approval:2"))

    with patch(_GATE, AsyncMock(return_value=None)), patch(_MESA_APPROVAL, create):
        _content, outcome, _ = await _call_tool("delete_entity", {"entity_ids": [one, two]}, _key(), hass, data)

    assert outcome == "pending_approval"
    registry = er.async_get(hass)
    assert registry.async_get(one) is not None and registry.async_get(two) is not None
    saved = create.await_args.kwargs["args"]
    assert saved["entity_ids"] == [one, two] and list(saved[_FINGERPRINTS]) == [one]

    result, outcome, _ = await async_execute_approved_tool("delete_entity", saved, _key(), hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert registry.async_get(one) is None


async def test_a_mesa_prohibited_entity_stays_on_its_own_row(hass: HomeAssistant, orphans):
    one, two, _three, _sensor = orphans
    data = await _data(hass, "enforced")
    data.mesa.store.set(one, _profile(one, "prohibited"))

    content, outcome, _ = await _call_tool("delete_entity", {"entity_ids": [one, two]}, _key(), hass, data)

    body = _body(content)
    assert outcome == "allowed" and body["succeeded"] == 1
    assert body["entities"][1]["entity_id"] == one and "MESA blocked" in body["entities"][1]["refused"]
    assert er.async_get(hass).async_get(one) is not None


async def test_an_approved_batch_rechecks_each_entity_and_never_widens(hass: HomeAssistant, orphans):
    one, two, three, _sensor = orphans
    data = await _data(hass, "enforced")
    key = _key()
    data.mesa.store.set(one, _profile(one, "confirm"))
    fingerprint = evaluate_registry_action(data, key, one, action="delete", session_id="t").profile_fingerprint
    saved = {"entity_ids": [one, two], _FINGERPRINTS: {one: fingerprint}}
    key.permissions.entities[two] = PermissionNode(state="RED")

    result, outcome, _ = await async_execute_approved_tool("delete_entity", saved, key, hass, data)

    body = _body(result)
    assert outcome == "allowed" and body["succeeded"] == 1
    assert body["entities"][0] == {"entity_id": one, "deleted": True}
    assert body["entities"][1]["entity_id"] == two and "refused" in body["entities"][1]
    registry = er.async_get(hass)
    assert registry.async_get(two) is not None and registry.async_get(three) is not None


async def test_a_fingerprint_for_one_entity_never_confirms_another(hass: HomeAssistant, orphans):
    one, two, _three, _sensor = orphans
    data = await _data(hass, "enforced")
    key = _key()
    data.mesa.store.set(one, _profile(one, "confirm", "First reason"))
    data.mesa.store.set(two, _profile(two, "confirm", "Second reason"))
    fingerprint = evaluate_registry_action(data, key, one, action="delete", session_id="t").profile_fingerprint

    result, _outcome, _ = await async_execute_approved_tool(
        "delete_entity", {"entity_ids": [one, two], _FINGERPRINTS: {one: fingerprint}}, key, hass, data)

    assert "MESA blocked" in _body(result)["entities"][1]["refused"]
    assert er.async_get(hass).async_get(two) is not None


async def test_an_agent_cannot_send_the_fingerprints(hass: HomeAssistant, orphans):
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "delete_entity", {"entity_ids": orphans[:1], _FINGERPRINTS: {orphans[0]: "x"}}, _key(), hass, data)
    assert outcome == "invalid_request" and "Unknown argument" in content["content"][0]["text"]
    assert er.async_get(hass).async_get(orphans[0]) is not None


@pytest.mark.parametrize(("args", "message"), [
    ({"entity_id": "light.a", "entity_ids": ["light.b"]}, "not both"),
    ({"entity_ids": []}, "non-empty list"),
    ({"entity_ids": [f"light.x{index}" for index in range(DELETE_ENTITY_MAX_BATCH + 1)]}, "at most"),
])
async def test_a_malformed_batch_is_refused_before_any_entity_is_read(hass: HomeAssistant, orphans, args, message):
    data = await _data(hass)
    content, outcome, _ = await _call_tool("delete_entity", args, _key(), hass, data)
    assert outcome == "invalid_request" and message in content["content"][0]["text"]
    assert all(er.async_get(hass).async_get(eid) is not None for eid in orphans)


async def test_a_denied_key_learns_nothing_about_the_batch(hass: HomeAssistant, orphans):
    data = await _data(hass)
    content, outcome, _ = await _call_tool("delete_entity", {"entity_ids": orphans}, _key(cap="deny"), hass, data)
    assert outcome == "denied" and content.get("isError")
    assert not any(eid in content["content"][0]["text"] for eid in orphans)


@pytest.mark.parametrize("cap", ["confirm", "allow"])
async def test_an_id_with_no_registry_entry_is_refused_before_any_approval(hass: HomeAssistant, orphans, cap):
    """The executor would refuse it, so an approval would only show an empty consumer list."""
    data = await _data(hass)
    gate = AsyncMock()
    with patch(_GATE, gate):
        content, outcome, _ = await _call_tool("delete_entity", {"entity_id": orphans[0].upper()},
                                               _key(cap=cap), hass, data)
    assert outcome == "invalid_request" and content["content"][0]["text"] == "Entity has no registry entry to delete."
    gate.assert_not_awaited()
    assert er.async_get(hass).async_get(orphans[0]) is not None
