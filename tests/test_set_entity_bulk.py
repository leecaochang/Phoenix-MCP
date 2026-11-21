"""set_entity with entity_ids: one approval for a batch, each entity checked on its own."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import label_registry as lr
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN, SET_ENTITY_MAX_BATCH
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.registry import _REGISTRY_MESA_FINGERPRINT
from custom_components.phoenix_mcp.version_store import VersionStore

_GATE = "custom_components.phoenix_mcp.tools.registry._gate"
_MESA_APPROVAL = "custom_components.phoenix_mcp.tools.registry._create_registry_mesa_approval"
_FINGERPRINTS = "_registry_mesa_fingerprints"


def _key(*, cap: str = "allow", entities: dict[str, str] | None = None) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="bulk-test", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_registry_write=cap,
        permissions=PermissionTree(
            domains={"light": PermissionNode(state="GREEN")},
            entities={eid: PermissionNode(state=state) for eid, state in (entities or {}).items()},
        ),
    )


def _profile(key: str, mode: str, reason: str = "Bulk test") -> SemanticProfile:
    return SemanticProfile.from_dict(
        key,
        {"semantic_profile": {"operational_boundaries": {"control_mode": mode, "control_reason": reason}}},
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
    data = PhoenixData(
        store=store, rate_limiter=MagicMock(), audit=MagicMock(),
        mesa=await async_setup_mesa(hass, mesa_mode), versions=VersionStore(history),
    )
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def lights(hass: HomeAssistant) -> list[str]:
    """Three readable lights and one sensor outside the key's scope."""
    entry = MockConfigEntry(domain="test_integration", entry_id="bulk")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    ids = []
    for name in ("one", "two", "three"):
        entity = registry.async_get_or_create(
            "light", "test_integration", f"bulk-{name}", config_entry=entry, suggested_object_id=f"bulk_{name}",
        )
        hass.states.async_set(entity.entity_id, "off")
        ids.append(entity.entity_id)
    sensor = registry.async_get_or_create(
        "sensor", "test_integration", "bulk-sensor", config_entry=entry, suggested_object_id="bulk_sensor",
    )
    hass.states.async_set(sensor.entity_id, "1")
    return [*ids, sensor.entity_id]


async def test_an_allowed_batch_changes_each_entity_and_answers_briefly(hass: HomeAssistant, lights):
    one, two, three, sensor = lights
    data = await _data(hass)
    registry = er.async_get(hass)
    registry.async_update_entity(three, hidden_by=er.RegistryEntryHider.USER)

    content, outcome, resource = await _call_tool(
        "set_entity", {"entity_ids": [one, two, three, sensor], "changes": {"hidden": True}}, _key(), hass, data,
    )

    body = _body(content)
    assert outcome == "allowed" and resource == "entities:3" and not content.get("isError")
    assert body["succeeded"] == 3 and body["failed"] == 1
    assert body["entities"] == [
        {"entity_id": one, "changed": {"hidden": True}},
        {"entity_id": two, "changed": {"hidden": True}},
        {"entity_id": three, "changed": {}},
        {"entity_id": sensor, "refused": "Entity not found."},
    ]
    assert all(registry.async_get(eid).hidden_by is not None for eid in (one, two, three))
    assert registry.async_get(sensor).hidden_by is None
    # One history record per changed entity, and the history file saved once.
    assert [record.resource_id for record in data.versions.list_recent()] == [three, two, one]
    data.versions._store.async_save.assert_awaited_once()


async def test_a_batch_where_every_entity_is_refused_is_an_error(hass: HomeAssistant, lights):
    data = await _data(hass)
    key = _key(entities={lights[0]: "YELLOW"})

    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": [lights[0], "light.missing"], "changes": {"hidden": True}}, key, hass, data,
    )

    body = _body(content)
    assert content["isError"] and outcome == "denied"
    assert body["succeeded"] == 0 and body["failed"] == 2
    assert body["entities"][0]["refused"].startswith("Read-only access")
    assert data.versions.list_recent() == []


async def test_a_confirm_key_gets_one_approval_for_the_entities_that_passed(hass: HomeAssistant, lights):
    one, two, _three, sensor = lights
    data = await _data(hass)
    label = lr.async_get(hass).async_create("Orphans")
    pending = ({"content": [{"type": "text", "text": "{\"status\": \"pending_approval\"}"}]}, "pending_approval", "approval:1")
    gate = AsyncMock(return_value=pending)

    with patch(_GATE, gate):
        content, outcome, _ = await _call_tool(
            "set_entity",
            {"entity_ids": [one, sensor, two], "changes": {"add_labels": [label.label_id], "hidden": True}},
            _key(cap="confirm"), hass, data,
        )

    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    assert saved == {"entity_ids": [one, two], "hidden": True, "add_labels": [label.label_id]}
    diff = await gate.await_args.kwargs["diff"]()
    assert diff["summary_key"] == "diff.set_entity.bulk" and diff["summary_params"]["count"] == 2
    rows = diff["preview"]["entities"]
    assert [row["entity_id"] for row in rows] == [one, two]
    assert rows[0]["hidden"] == {"before": False, "after": True}
    assert rows[0]["labels"] == {"before": [], "after": [label.label_id]}
    refused = json.loads(content["content"][-1]["text"])
    assert refused["refused_before_approval"] == [{"entity_id": sensor, "refused": "Entity not found."}]
    assert er.async_get(hass).async_get(one).hidden_by is None

    result, outcome, _ = await async_execute_approved_tool("set_entity", saved, _key(cap="confirm"), hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert label.label_id in er.async_get(hass).async_get(two).labels


async def test_one_mesa_confirm_entity_sends_the_whole_batch_to_one_approval(hass: HomeAssistant, lights):
    one, two, _three, _sensor = lights
    data = await _data(hass, "enforced")
    data.mesa.store.set(one, _profile(one, "confirm"))
    create = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "approval:2"))

    with patch(_GATE, AsyncMock(return_value=None)), patch(_MESA_APPROVAL, create):
        _content, outcome, _ = await _call_tool(
            "set_entity", {"entity_ids": [one, two], "changes": {"enabled": False}}, _key(), hass, data,
        )

    assert outcome == "pending_approval"
    registry = er.async_get(hass)
    assert registry.async_get(one).disabled_by is None and registry.async_get(two).disabled_by is None
    saved = create.await_args.kwargs["args"]
    assert saved["entity_ids"] == [one, two] and list(saved[_FINGERPRINTS]) == [one]
    mesa = create.await_args.kwargs["diff"]["preview"]["mesa"]
    assert [(row["entity_id"], row["decision"]) for row in mesa] == [(one, "confirm")]

    result, outcome, _ = await async_execute_approved_tool("set_entity", saved, _key(), hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert registry.async_get(one).disabled_by is er.RegistryEntryDisabler.USER


async def test_a_mesa_refusal_stays_on_its_own_row(hass: HomeAssistant, lights):
    one, two, _three, _sensor = lights
    data = await _data(hass, "enforced")
    data.mesa.store.set(one, _profile(one, "prohibited"))

    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": [one, two], "changes": {"enabled": False}}, _key(), hass, data,
    )

    body = _body(content)
    assert outcome == "allowed" and body["succeeded"] == 1
    assert body["entities"][1]["entity_id"] == one and "MESA blocked" in body["entities"][1]["refused"]
    assert er.async_get(hass).async_get(one).disabled_by is None


async def test_an_approved_batch_rechecks_each_entity_and_never_widens(hass: HomeAssistant, lights):
    one, two, three, _sensor = lights
    data = await _data(hass, "enforced")
    key = _key()
    data.mesa.store.set(one, _profile(one, "confirm"))
    from custom_components.phoenix_mcp.mesa import evaluate_registry_action
    fingerprint = evaluate_registry_action(data, key, one, action="disable", session_id="t").profile_fingerprint
    saved = {"entity_ids": [one, two], "enabled": False, _FINGERPRINTS: {one: fingerprint}}
    key.permissions.entities[two] = PermissionNode(state="RED")

    result, outcome, _ = await async_execute_approved_tool("set_entity", saved, key, hass, data)

    body = _body(result)
    assert outcome == "allowed" and body["succeeded"] == 1
    assert body["entities"] == [
        {"entity_id": one, "changed": {"enabled": False}},
        {"entity_id": two, "refused": "Entity not found."},
    ]
    registry = er.async_get(hass)
    assert registry.async_get(two).disabled_by is None and registry.async_get(three).disabled_by is None


async def test_a_fingerprint_for_one_entity_never_confirms_another(hass: HomeAssistant, lights):
    one, two, _three, _sensor = lights
    data = await _data(hass, "enforced")
    key = _key()
    data.mesa.store.set(one, _profile(one, "confirm", "First reason"))
    data.mesa.store.set(two, _profile(two, "confirm", "Second reason"))
    from custom_components.phoenix_mcp.mesa import evaluate_registry_action
    fingerprint = evaluate_registry_action(data, key, one, action="disable", session_id="t").profile_fingerprint
    assert fingerprint != evaluate_registry_action(data, key, two, action="disable", session_id="t").profile_fingerprint

    result, _outcome, _ = await async_execute_approved_tool(
        "set_entity", {"entity_ids": [one, two], "enabled": False, _FINGERPRINTS: {one: fingerprint}}, key, hass, data,
    )

    assert "MESA blocked" in _body(result)["entities"][1]["refused"]
    assert er.async_get(hass).async_get(two).disabled_by is None


async def test_an_agent_cannot_send_the_fingerprints(hass: HomeAssistant, lights):
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_entity",
        {"entity_ids": lights[:1], "changes": {"enabled": False}, _FINGERPRINTS: {lights[0]: "x"},
         _REGISTRY_MESA_FINGERPRINT: "x"},
        _key(), hass, data,
    )
    assert outcome == "invalid_request" and "Unknown argument" in content["content"][0]["text"]


@pytest.mark.parametrize(("args", "message"), [
    ({"entity_id": "light.a", "entity_ids": ["light.b"], "changes": {"hidden": True}}, "not both"),
    ({"entity_ids": [], "changes": {"hidden": True}}, "entity_ids must have 1 to"),
    ({"entity_ids": ["light.a", 3], "changes": {"hidden": True}}, "entity_ids[1] must be string"),
    ({"entity_ids": [f"light.x{n}" for n in range(SET_ENTITY_MAX_BATCH + 1)], "changes": {"hidden": True}},
     f"1 to {SET_ENTITY_MAX_BATCH} items"),
    ({"entity_ids": ["light.a"], "changes": {"name": "X", "hidden": True}}, "Change name one entity at a time"),
    ({"entity_ids": ["light.a"], "changes": {"new_entity_id": "light.b"}}, "Change new_entity_id"),
    ({"entity_ids": ["light.a"], "changes": {"hidden": "yes"}}, "changes.hidden must be boolean"),
    ({"entity_ids": ["light.a"], "changes": {"add_labels": ["no_such_label"]}}, "label"),
])
async def test_a_malformed_batch_is_refused_once_before_any_entity_is_read(hass: HomeAssistant, lights, args, message):
    data = await _data(hass)
    with patch("custom_components.phoenix_mcp.tools.registry._registry_write_precheck") as precheck:
        content, outcome, _ = await _call_tool("set_entity", args, _key(), hass, data)
    assert outcome == "invalid_request" and content["isError"]
    assert message in content["content"][0]["text"]
    precheck.assert_not_called()


@pytest.mark.parametrize(("args", "message"), [
    ({"entity_ids": [], "hidden": True}, "non-empty list"),
    ({"entity_ids": [f"light.x{n}" for n in range(SET_ENTITY_MAX_BATCH + 1)], "hidden": True}, "at most"),
    ({"entity_ids": ["light.a"], "hidden": "yes"}, "hidden must be true or false"),
    ({"entity_ids": ["light.a"], "icon": "mdi:x"}, "Change icon one entity at a time"),
])
async def test_the_approved_executor_refuses_a_malformed_batch_itself(hass: HomeAssistant, lights, args, message):
    data = await _data(hass)
    content, outcome, _ = await async_execute_approved_tool("set_entity", args, _key(), hass, data)
    assert outcome == "invalid_request" and message in content["content"][0]["text"]


async def test_a_denied_key_learns_nothing_about_the_batch(hass: HomeAssistant, lights):
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": ["light.secret_marker"], "changes": {"name": "secret_marker"}},
        _key(cap="deny"), hass, data,
    )
    assert outcome == "denied" and "secret_marker" not in content["content"][0]["text"]


async def test_repeats_and_registry_ids_of_one_entity_change_it_once(hass: HomeAssistant, lights):
    one = lights[0]
    data = await _data(hass)
    registry_id = er.async_get(hass).async_get(one).id

    content, _outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": [one, f" {one} ", registry_id], "changes": {"hidden": True}}, _key(), hass, data,
    )

    assert _body(content)["entities"] == [{"entity_id": one, "changed": {"hidden": True}}]
    assert len(data.versions.list_recent()) == 1


async def test_a_batch_records_restorable_history_for_each_entity(hass: HomeAssistant, lights):
    one, two, _three, _sensor = lights
    data = await _data(hass)
    await _call_tool(
        "set_entity", {"entity_ids": [one, two], "changes": {"categories": {}, "enabled": False}}, _key(), hass, data,
    )
    for record in data.versions.list_recent():
        assert record.resource_type == "entity" and record.action == "edit"
        assert record.before["disabled_by"] is None and record.after["disabled_by"] == "user"
