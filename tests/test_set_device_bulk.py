"""set_device with devices: one approval moves many devices, each its own way, each checked on its own.

A batch carries each device's own change, such as each device into its own area. Every device meets
a single set_device's checks (write grant on the device, values, child devices, MESA over its
entities) at the call and again when it applies; one that fails is refused on its own row and never
joins the approval, and an approved batch never widens past what it named.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN, SET_DEVICE_MAX_BATCH
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.version_store import VersionStore

_GATE = "custom_components.phoenix_mcp.tools.registry._gate"


def _key(devices: list[str], *, cap: str = "allow") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="device-bulk", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_registry_write=cap, cap_registry_read="allow",
        permissions=PermissionTree(devices={device_id: PermissionNode(state="GREEN") for device_id in devices}),
    )


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    history = MagicMock()
    history.async_save = AsyncMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass,
                       mesa=await async_setup_mesa(hass, "off"), versions=VersionStore(history))
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def home(hass: HomeAssistant) -> dict:
    """Three plugs with one light each, and two areas to place them in."""
    entry = MockConfigEntry(domain="test_integration", entry_id="plugs")
    entry.add_to_hass(hass)
    devices, entities = dr.async_get(hass), er.async_get(hass)
    out: dict = {"areas": {name: ar.async_get(hass).async_get_or_create(name).id for name in ("Kitchen", "Hall")}}
    for name in ("kitchen_plug", "hall_plug", "shed_plug"):
        device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test_integration", name)}, name=name)
        light = entities.async_get_or_create("light", "test_integration", f"{name}_light", device_id=device.id, config_entry=entry)
        hass.states.async_set(light.entity_id, "off")
        out[name] = device.id
    return out


def _batch(home: dict, *names_areas: tuple[str, str]) -> dict:
    return {"devices": [{"device_id": home[name], "changes": {"area_id": home["areas"][area]}} for name, area in names_areas]}


async def test_each_device_moves_to_its_own_area_under_one_call(hass: HomeAssistant, home):
    data = await _data(hass)
    key = _key([home["kitchen_plug"], home["hall_plug"]])
    content, outcome, resource = await _call_tool(
        "set_device", _batch(home, ("kitchen_plug", "Kitchen"), ("hall_plug", "Hall"), ("shed_plug", "Hall")), key, hass, data)

    body = _body(content)
    assert outcome == "allowed" and resource == "devices:2"
    assert body["succeeded"] == 2 and body["failed"] == 1
    assert body["devices"][:2] == [
        {"device_id": home["kitchen_plug"], "changed": {"area_id": home["areas"]["Kitchen"]}},
        {"device_id": home["hall_plug"], "changed": {"area_id": home["areas"]["Hall"]}},
    ]
    assert body["devices"][2]["device_id"] == home["shed_plug"] and "refused" in body["devices"][2]
    registry = dr.async_get(hass)
    assert registry.async_get(home["kitchen_plug"]).area_id == home["areas"]["Kitchen"]
    assert registry.async_get(home["hall_plug"]).area_id == home["areas"]["Hall"]
    assert registry.async_get(home["shed_plug"]).area_id is None
    assert sorted(r.resource_id for r in data.versions.list_recent()) == sorted([home["kitchen_plug"], home["hall_plug"]])
    data.versions._store.async_save.assert_awaited_once()


async def test_a_confirm_key_gets_one_approval_listing_each_device_before_and_after(hass: HomeAssistant, home):
    data = await _data(hass)
    key = _key([home["kitchen_plug"], home["hall_plug"]], cap="confirm")
    gate = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "approval:1"))
    with patch(_GATE, gate):
        content, outcome, _ = await _call_tool(
            "set_device", _batch(home, ("kitchen_plug", "Kitchen"), ("shed_plug", "Hall"), ("hall_plug", "Hall")), key, hass, data)

    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    assert saved == {"devices": [
        {"device_id": home["kitchen_plug"], "changes": {"area_id": home["areas"]["Kitchen"]}},
        {"device_id": home["hall_plug"], "changes": {"area_id": home["areas"]["Hall"]}}]}
    diff = await gate.await_args.kwargs["diff"]()
    assert diff["summary_key"] == "diff.set_device.bulk" and diff["summary_params"]["count"] == 2
    rows = diff["preview"]["devices"]
    assert rows[0]["name"] == "kitchen_plug" and rows[0]["area_id"] == {"before": None, "after": "Kitchen"}
    refused = json.loads(content["content"][-1]["text"])["refused_before_approval"]
    assert [row["device_id"] for row in refused] == [home["shed_plug"]]
    assert dr.async_get(hass).async_get(home["kitchen_plug"]).area_id is None

    result, outcome, _ = await async_execute_approved_tool("set_device", saved, key, hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert dr.async_get(hass).async_get(home["hall_plug"]).area_id == home["areas"]["Hall"]


async def test_an_approved_batch_rechecks_each_device_and_never_widens(hass: HomeAssistant, home):
    data = await _data(hass)
    key = _key([home["kitchen_plug"], home["hall_plug"]])
    saved = _batch(home, ("kitchen_plug", "Kitchen"), ("hall_plug", "Hall"))
    key.permissions.devices[home["hall_plug"]] = PermissionNode(state="RED")

    result, outcome, _ = await async_execute_approved_tool("set_device", saved, key, hass, data)

    body = _body(result)
    assert outcome == "allowed" and body["succeeded"] == 1
    assert body["devices"][1]["device_id"] == home["hall_plug"] and "refused" in body["devices"][1]
    registry = dr.async_get(hass)
    assert registry.async_get(home["hall_plug"]).area_id is None and registry.async_get(home["shed_plug"]).area_id is None


@pytest.mark.parametrize(("args", "message"), [
    ({"device_id": "x", "devices": [{"device_id": "x", "changes": {"area_id": "kitchen"}}]}, "not both"),
    ({"devices": []}, "non-empty list"),
    ({"devices": [{"device_id": "x"}]}, "devices[0] must be"),
    ({"devices": [{"device_id": "x", "changes": {"area_id": "a"}}, {"device_id": "x", "changes": {"area_id": "b"}}]}, "repeats"),
    ({"devices": [{"device_id": f"d{index}", "changes": {"area_id": "a"}} for index in range(SET_DEVICE_MAX_BATCH + 1)]}, "at most"),
])
async def test_a_malformed_batch_is_refused_before_any_device_is_read(hass: HomeAssistant, home, args, message):
    data = await _data(hass)
    content, outcome, _ = await _call_tool("set_device", args, _key([home["kitchen_plug"]]), hass, data)
    assert outcome == "invalid_request" and message in content["content"][0]["text"]
    assert dr.async_get(hass).async_get(home["kitchen_plug"]).area_id is None


async def test_a_denied_key_learns_nothing_about_the_batch(hass: HomeAssistant, home):
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_device", _batch(home, ("kitchen_plug", "Kitchen")), _key([home["kitchen_plug"]], cap="deny"), hass, data)
    assert outcome == "denied" and home["kitchen_plug"] not in content["content"][0]["text"]


async def test_a_mesa_confirm_device_sends_the_batch_to_one_approval_pinned_per_device(hass: HomeAssistant, home):
    from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile

    data = await _data(hass)
    data.store.get_settings.return_value = GlobalSettings(mesa_mode="enforced")
    data.mesa = await async_setup_mesa(hass, "enforced")
    kitchen = home["kitchen_plug"]
    data.mesa.store.set_device_profile(kitchen, SemanticProfile.from_dict(kitchen, {"semantic_profile": {
        "operational_boundaries": {"control_mode": "confirm", "control_reason": "Confirm renames"}}},
        default_origin=MetadataOrigin.USER))
    create = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "approval:2"))
    key = _key([kitchen, home["hall_plug"]])
    args = {"devices": [{"device_id": kitchen, "changes": {"name": "Kettle plug"}},
                        {"device_id": home["hall_plug"], "changes": {"area_id": home["areas"]["Hall"]}}]}
    with patch(_GATE, AsyncMock(return_value=None)), \
         patch("custom_components.phoenix_mcp.tools.registry._create_registry_mesa_approval", create):
        _content, outcome, _ = await _call_tool("set_device", args, key, hass, data)

    assert outcome == "pending_approval"
    saved = create.await_args.kwargs["args"]
    assert [item["device_id"] for item in saved["devices"]] == [kitchen, home["hall_plug"]]
    assert kitchen in saved["_device_mesa_fingerprints"]
    registry = dr.async_get(hass)
    assert registry.async_get(kitchen).name_by_user is None and registry.async_get(home["hall_plug"]).area_id is None

    result, outcome, _ = await async_execute_approved_tool("set_device", saved, key, hass, data)
    assert outcome == "allowed" and _body(result)["succeeded"] == 2
    assert registry.async_get(kitchen).name_by_user == "Kettle plug"
