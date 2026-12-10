"""What one tool refuses or hides, its siblings refuse and hide too: groups, labels, Energy entries, devices,
dashboards and the lists a refusal or a description carries."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, label_registry as lr
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools.lovelace import _active_content
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_ws_command

GREEN, RED = PermissionNode(state="GREEN"), PermissionNode(state="RED")


@pytest.fixture
def data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    made = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass, versions=VersionStore())
    hass.data[DOMAIN] = made
    return made


def _key(tree: PermissionTree | None = None, **fields) -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="k", access_key_hash="x", created_at=utcnow(), created_by="t",
                           permissions=tree or PermissionTree(), **fields)


async def _call(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord, tool: str, args: dict) -> tuple[str, str]:
    content, outcome, _ = await _call_tool(tool, args, key, hass, data)
    return outcome, content["content"][0]["text"]


@pytest.fixture
def hub(hass: HomeAssistant):
    """(entry, device with a light and a lock, device with no entity)."""
    entry = MockConfigEntry(domain="plain", title="Hub")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("plain", "d1")}, name="Device")
    bare = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("plain", "d2")}, name="Bridge")
    for domain, name in (("light", "open"), ("lock", "vault_door")):
        row = er.async_get(hass).async_get_or_create(
            domain, "plain", name, suggested_object_id=name, config_entry=entry, device_id=device.id)
        hass.states.async_set(row.entity_id, "on")
    return entry, device, bare


async def test_a_relative_volume_step_leaves_out_a_group_with_a_denied_member(hass: HomeAssistant, data):
    registry = er.async_get(hass)
    for name, extra in (("a", {}), ("b", {}), ("grp", {"entity_id": ["media_player.a", "media_player.b"]})):
        registry.async_get_or_create("media_player", "group" if extra else "hub", name, suggested_object_id=name,
                                     original_name=f"Speaker {name}", supported_features=4)
        hass.states.async_set(f"media_player.{name}", "idle", {
            "volume_level": 0.5, "friendly_name": f"Speaker {name}", "supported_features": 4, **extra})
    calls = async_mock_service(hass, "media_player", "volume_set")
    tree = PermissionTree(domains={"media_player": GREEN})
    args = {"name": "Speaker grp", "volume_step": 10}
    outcome, text = await _call(hass, data, _key(tree), "HassSetVolumeRelative", args)
    assert outcome == "allowed" and len(calls) == 1, text
    tree.entities["media_player.b"] = RED
    assert (await _call(hass, data, _key(tree), "HassSetVolumeRelative", args))[0] == "denied" and len(calls) == 1


async def test_a_label_only_a_device_carries_needs_the_device(hass: HomeAssistant, data, hub):
    _entry, device, _bare = hub
    label = lr.async_get(hass).async_create("DeviceOnly")
    dr.async_get(hass).async_update_device(device.id, labels={label.label_id})
    args = {"kind": "label", "operation": "delete", "id": label.label_id}
    caps = {"cap_registry_read": "allow", "cap_registry_write": "allow"}
    outcome, text = await _call(hass, data, _key(PermissionTree(entities={"light.open": GREEN}), **caps), "set_label_or_category", args)
    assert outcome == "denied" and lr.async_get(hass).async_get_label(label.label_id) is not None, text
    outcome, text = await _call(hass, data, _key(PermissionTree(devices={device.id: GREEN}), **caps), "set_label_or_category", args)
    assert outcome == "allowed", text


@pytest.mark.parametrize("how", ["denied", "hidden"])
async def test_an_energy_entry_of_an_entity_the_key_may_not_see_reads_as_absent(hass: HomeAssistant, data, how):
    from homeassistant.components.energy import websocket_api as energy_ws
    energy_ws.async_setup(hass)
    prefs = {"energy_sources": [{"type": "solar", "stat_energy_from": "sensor.secret_meter"}], "device_consumption_water": [],
             "device_consumption": [{"stat_consumption": "sensor.washer", "name": "Washer"}, {"stat_consumption": "sensor.gone", "name": "Gone"},
                                    {"stat_consumption": "sensor.secret_meter", "name": "Secret Heater"}]}
    saved: list = []

    async def dispatch(_hass, command, payload, **_kw):
        if command == "energy/save_prefs":
            saved.append(payload)
            prefs.update(payload)
        return {"energy_sources": [], "device_consumption": []} if command == "energy/validate" else json.loads(json.dumps(prefs))

    for entity_id in ("sensor.washer", "sensor.secret_meter", "sensor.untracked"):
        hass.states.async_set(entity_id, "1")
    tree = PermissionTree(domains={"sensor": GREEN}, entities={"sensor.secret_meter": RED} if how == "denied" else {})
    if how == "hidden":
        await data.rules.async_set(hass, "entities", "sensor.secret_meter", "hide")
    key = _key(tree, cap_config_read="allow", cap_energy_write="allow")

    async def edit(operation: str, kind: str, ident: str, changes: dict | None = None) -> tuple[str, str]:
        return await _call(hass, data, key, "edit_energy_config",
                           {"operation": operation, "target": {"kind": kind, "id": ident}, "changes": changes or {}})

    with patch("custom_components.phoenix_mcp.tools.energy.async_ws_command", AsyncMock(side_effect=dispatch)):
        for operation, changes in (("remove_device", None), ("rename_device", {"name": "X"})):
            hidden = await edit(operation, "statistic", "sensor.secret_meter", changes)
            absent = await edit(operation, "statistic", "sensor.untracked", changes)
            assert hidden[0] == absent[0] == "invalid_request" and saved == []
            assert hidden[1].replace("secret_meter", "x") == absent[1].replace("untracked", "x")
        # One whose entity is gone stays repairable, which is what addressing by ID is for.
        assert (await edit("remove_device", "statistic", "sensor.gone"))[0] == "allowed" and len(saved) == 1


async def test_a_guardrail_on_a_device_with_no_entity_holds_for_an_entry_that_has_some(hass: HomeAssistant, data, hub):
    entry, _device, bare = hub
    key = _key(pass_through=True, cap_integration_write="allow")
    args = {"entry_id": entry.entry_id, "changes": {"title": "Renamed"}}
    await data.rules.async_set(hass, "devices", bare.id, "confirm")
    outcome, text = await _call(hass, data, key, "set_integration", args)
    assert outcome != "allowed" and entry.title == "Hub", text
    await data.rules.async_set(hass, "devices", bare.id, "allow")
    assert (await _call(hass, data, key, "set_integration", args))[0] == "allowed"


def test_a_page_at_an_ipv6_address_is_active_content():
    for url in ("https://[2001:db8::1]/x.png", "//[2001:db8::1]/x", "http://[::1]:8123/"):
        assert _active_content({"cards": [{"type": "iframe", "url": url}]}, {"cards": []}), url


async def test_a_description_names_only_the_services_that_take_this_entity(hass: HomeAssistant, data):
    assert await async_setup_component(hass, "script", {"script": {"open_it": {"sequence": []}, "disarm_panic_room": {"sequence": []}}})
    await hass.async_block_till_done()
    key = _key(PermissionTree(entities={"script.open_it": GREEN}), cap_search="allow")
    outcome, text = await _call(hass, data, key, "describe_entity", {"entity_id": "script.open_it"})
    services = json.loads(text)["domain_services"]
    assert outcome == "allowed" and "disarm_panic_room" not in text and {"open_it", "turn_on", "reload"} <= set(services)


async def test_a_device_refusal_names_only_what_the_key_can_read(hass: HomeAssistant, data, hub):
    _entry, device, _bare = hub
    key = _key(PermissionTree(entities={"light.open": GREEN}, devices={device.id: GREEN}), cap_registry_write="allow")
    args = {"device_id": device.id, "changes": {"name": "Renamed"}}
    await data.rules.async_set(hass, "entities", "lock.vault_door", "hide")
    outcome, text = await _call(hass, data, key, "set_device", args)
    assert outcome == "denied" and "vault_door" not in text and json.loads(text)["blocked_count"] == 1
    await data.rules.async_set(hass, "entities", "lock.vault_door", "read_only")
    assert json.loads((await _call(hass, data, key, "set_device", args))[1])["blocked_entities"] == ["lock.vault_door"]


async def test_restoring_a_dashboard_to_everyone_waits_for_a_person(hass: HomeAssistant, data, hass_admin_user):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    key = _key(cap_lovelace_write="allow", cap_registry_read="allow")
    row = await async_ws_command(hass, "lovelace/dashboards/create", {"url_path": "board-x", "title": "Board", "require_admin": False})
    outcome, text = await _call(hass, data, key, "edit_dashboard", {"dashboard_id": row["id"], "config": {"title": "Renamed"}})
    assert outcome == "allowed", text
    args = {"recovery_id": json.loads(text)["recovery_id"], "side": "before"}
    for admin_only, expected in ((True, "pending_approval"), (False, "allowed")):
        await async_ws_command(hass, "lovelace/dashboards/update", {"dashboard_id": row["id"], "require_admin": admin_only})
        receipt = json.loads((await _call(hass, data, key, "restore_configuration", args))[1])
        confirmed = {**args, **{name: receipt[name] for name in ("snapshot_digest", "target_fingerprint")}}
        outcome, text = await _call(hass, data, key, "restore_configuration", confirmed)
        assert outcome == expected, text
