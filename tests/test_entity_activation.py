"""After enabling, set_entity and set_device say how Home Assistant brings the entity back."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import RELOAD_AFTER_UPDATE_DELAY
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import (
    MockConfigEntry, MockModule, async_fire_time_changed, mock_integration, mock_platform,
)

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.registry import _build_diff_set_device, _build_diff_set_entity
from custom_components.phoenix_mcp.version_store import VersionStore


def _key(*, cap: str = "allow", devices: tuple[str, ...] = ()) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="activation-test", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_registry_write=cap,
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")},
                                   devices={device_id: PermissionNode(state="GREEN") for device_id in devices}),
    )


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
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=await async_setup_mesa(hass, "off"), versions=VersionStore(history))
    hass.data[DOMAIN] = data
    return data


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


# Home Assistant 2026.11 wants None from entry setup and unload, and refuses a boolean from a
# core integration; the 2026.7 floor reads None as a failed setup and wants True.
_SETUP_RESULT = None if hasattr(config_entries, "_async_process_entry_method_result") else True


@pytest.fixture
def flows(monkeypatch):
    """Register a config flow for a mock domain for the whole test, as setup and reload need one."""
    def register(domain: str) -> None:
        monkeypatch.setitem(config_entries.HANDLERS, domain, type(f"{domain}Flow", (config_entries.ConfigFlow,), {}))
    return register


async def _entry(hass: HomeAssistant, domain: str, *, unloadable: bool, flows) -> tuple[MockConfigEntry, AsyncMock]:
    """A config entry of a real (mock) integration, set up so Core knows whether it can unload."""
    flows(domain)
    setup = AsyncMock(return_value=_SETUP_RESULT)
    module = MockModule(domain, async_setup_entry=setup,
                        **({"async_unload_entry": AsyncMock(return_value=_SETUP_RESULT)} if unloadable else {}))
    mock_integration(hass, module)
    mock_platform(hass, f"{domain}.config_flow", None)
    entry = MockConfigEntry(domain=domain)
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.supports_unload is unloadable
    return entry, setup


def _disabled_light(hass: HomeAssistant, entry: MockConfigEntry | None, name: str, device_id: str | None = None) -> str:
    entity = er.async_get(hass).async_get_or_create(
        "light", entry.domain if entry else "nowhere", name, config_entry=entry, device_id=device_id,
        suggested_object_id=name, disabled_by=er.RegistryEntryDisabler.USER,
    )
    return entity.entity_id


async def test_an_unloadable_entry_reloads_by_itself_after_the_core_delay(hass: HomeAssistant, flows) -> None:
    entry, setup = await _entry(hass, "reloads", unloadable=True, flows=flows)
    light = _disabled_light(hass, entry, "porch")
    content, outcome, _ = await _call_tool("set_entity", {"entity_id": light, "changes": {"enabled": True}},
                                           _key(), hass, await _data(hass))
    activation = _body(content)["activation"]
    assert outcome == "allowed"
    assert activation["reload_in_seconds"] == RELOAD_AFTER_UPDATE_DELAY and "needs_restart" not in activation
    assert "reload_integration" in activation["note"]
    # What the reply promises, Core does: the entry sets up again once the delay has passed.
    assert setup.await_count == 1
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=RELOAD_AFTER_UPDATE_DELAY + 1))
    await hass.async_block_till_done()
    assert setup.await_count == 2


async def test_an_entry_that_cannot_unload_needs_a_restart(hass: HomeAssistant, flows) -> None:
    entry, _ = await _entry(hass, "sticky", unloadable=False, flows=flows)
    light = _disabled_light(hass, entry, "gate")
    content, _, _ = await _call_tool("set_entity", {"entity_id": light, "changes": {"enabled": True}},
                                     _key(), hass, await _data(hass))
    activation = _body(content)["activation"]
    assert activation["needs_restart"] is True and "reload_in_seconds" not in activation
    assert "restarts" in activation["note"]


async def test_an_entity_without_a_config_entry_needs_a_restart(hass: HomeAssistant) -> None:
    light = _disabled_light(hass, None, "orphan")
    content, _, _ = await _call_tool("set_entity", {"entity_id": light, "changes": {"enabled": True}},
                                     _key(), hass, await _data(hass))
    assert _body(content)["activation"]["needs_restart"] is True


async def test_the_approval_preview_says_the_same(hass: HomeAssistant, flows) -> None:
    entry, _ = await _entry(hass, "previewed", unloadable=True, flows=flows)
    light = _disabled_light(hass, entry, "hall")
    preview = (await _build_diff_set_entity({"entity_id": light, "enabled": True}, _key(cap="confirm"), hass))["preview"]
    assert preview["activation"]["reload_in_seconds"] == RELOAD_AFTER_UPDATE_DELAY
    assert "will reload" in preview["activation"]["note"]
    # Disabling, or enabling an entity that is already enabled, says nothing about activation.
    er.async_get(hass).async_update_entity(light, disabled_by=None)
    assert "activation" not in (await _build_diff_set_entity({"entity_id": light, "enabled": True}, _key(), hass))["preview"]


async def test_the_device_preview_says_the_same(hass: HomeAssistant, flows) -> None:
    entry, _ = await _entry(hass, "devicepreview", unloadable=False, flows=flows)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, "hub")}, name="Hub",
    )
    _disabled_light(hass, entry, "spot", device_id=device.id)
    preview = (await _build_diff_set_device({"device_id": device.id, "enabled": True}, _key(), hass))["preview"]
    assert preview["activation"]["needs_restart"] is True


async def test_a_batch_answers_per_entity(hass: HomeAssistant, flows) -> None:
    reloads, _ = await _entry(hass, "batchreload", unloadable=True, flows=flows)
    sticky, _ = await _entry(hass, "batchsticky", unloadable=False, flows=flows)
    first, second = _disabled_light(hass, reloads, "one"), _disabled_light(hass, sticky, "two")
    content, outcome, _ = await _call_tool("set_entity", {"entity_ids": [first, second], "changes": {"enabled": True}},
                                           _key(), hass, await _data(hass))
    body = _body(content)
    rows = {row["entity_id"]: row for row in body["entities"]}
    assert outcome == "allowed"
    assert rows[first]["reload_in_seconds"] == RELOAD_AFTER_UPDATE_DELAY and "needs_restart" not in rows[first]
    assert rows[second]["needs_restart"] is True and "reload_in_seconds" not in rows[second]
    assert "reload_integration" in body["activation_note"]


@pytest.mark.parametrize(("unloadable", "key"), [(True, "reload_in_seconds"), (False, "needs_restart")])
async def test_enabling_a_device_follows_its_entities_entries(hass: HomeAssistant, flows, unloadable, key) -> None:
    entry, _ = await _entry(hass, f"device{int(unloadable)}", unloadable=unloadable, flows=flows)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, "hub")}, name="Hub",
    )
    _disabled_light(hass, entry, f"lamp{int(unloadable)}", device_id=device.id)
    dr.async_get(hass).async_update_device(device.id, disabled_by=dr.DeviceEntryDisabler.USER)
    content, outcome, _ = await async_execute_approved_tool(
        "set_device", {"device_id": device.id, "enabled": True}, _key(devices=(device.id,)), hass, await _data(hass),
    )
    assert outcome == "allowed", content
    activation = _body(content)["activation"]
    assert key in activation and len({"reload_in_seconds", "needs_restart"} & set(activation)) == 1
