"""Setup, unload, removal, wipe and Zigbee group changes that are cancelled or fail part way."""

import asyncio
from datetime import timedelta
from unittest.mock import patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.helpers.entity_platform import async_get_platforms
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import config_reconciliation, radio
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
from custom_components.phoenix_mcp.agent_turn import _await_agent_approval
from custom_components.phoenix_mcp.approvals import STATUS_PENDING, PendingApproval
from custom_components.phoenix_mcp.const import (
    CONTENT_HASH_KEY_STORAGE_KEY, DOMAIN, HEALTH_STORAGE_KEY, OAUTH_GRANTS_STORAGE_KEY, STORAGE_KEY, STORAGE_VERSION,
    VERSION_STORAGE_KEY,
)
from custom_components.phoenix_mcp.durable_storage import DurableStorageError
from custom_components.phoenix_mcp.llm.accounts import _get_secret_store
from custom_components.phoenix_mcp.logger_control import IntegrationOverride, LoggerOverrideManager
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_SECRETS_STORAGE_KEY
from custom_components.phoenix_mcp.voice_agent import async_register_voice_agent

LAMP, PLUG = "0x00124b0001020301", "0x00124b0001020302"


async def _entry(hass):
    for domain in ("homeassistant", "ai_task", "conversation"):
        assert await async_setup_component(hass, domain, {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    return entry


async def _running(hass):
    entry = await _entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry, hass.data[DOMAIN]


async def _configure_agents(hass, data):
    await data.store.async_patch_settings(
        ai_task_enabled=True, ai_task_access_key_id="k", ai_task_provider_id="p", ai_task_model="m",
        voice_agent_enabled=True, voice_agent_access_key_id="k", voice_agent_provider_id="p", voice_agent_model="m")
    data.async_sync_ai_task()
    data.async_sync_voice_agent()
    await hass.async_block_till_done()


def _live(hass):
    return {state.entity_id for state in hass.states.async_all()
            if state.entity_id.startswith(("ai_task.phoenix", "conversation.phoenix"))
            and not state.attributes.get("restored")}


async def test_a_retired_runtime_adds_no_entity_and_leaves_the_next_its_own(hass, enable_custom_integrations):
    entry, old = await _running(hass)
    await _configure_agents(hass, old)
    first = _live(hass)
    assert {"ai_task.phoenix_mcp_data_generation", "conversation.phoenix_mcp"} <= first
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    # What a request that began before the unload still runs when it ends.
    old.ai_task_entity = old.voice_entity = None
    old.async_sync_ai_task()
    async_register_voice_agent(hass, entry, old)
    await hass.async_block_till_done()
    assert _live(hass) == set()
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    new = hass.data[DOMAIN]
    assert _live(hass) == first
    assert new.ai_task_entity.platform is not None and new.voice_entity.platform is not None


@pytest.mark.parametrize("cancelled", ["sensor", "ai_task", "conversation"])
async def test_a_setup_cancelled_while_a_platform_comes_up_is_undone_and_can_be_retried(
        hass, enable_custom_integrations, cancelled):
    entry, data = await _running(hass)
    await _configure_agents(hass, data)
    first = _live(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    real = hass.config_entries.async_forward_entry_setups

    async def forward(target, platforms):
        await real(target, platforms)
        if cancelled in [str(platform) for platform in platforms]:
            raise asyncio.CancelledError

    with patch.object(hass.config_entries, "async_forward_entry_setups", forward):  # Core cannot: be cancelled on demand
        await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert [p.domain for p in async_get_platforms(hass, DOMAIN) if p.config_entry is entry] == []
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert _live(hass) == first


def _credential_stores(hass_storage) -> list[str]:
    return [key for key in (AGENT_CHAT_SECRETS_STORAGE_KEY, OAUTH_GRANTS_STORAGE_KEY, CONTENT_HASH_KEY_STORAGE_KEY,
                            HEALTH_STORAGE_KEY)
            if hass_storage.get(key, {}).get("data") not in (None, {}, {"instances": {}})]


async def test_removal_deletes_credentials_although_the_main_store_is_unreadable(
        hass, hass_storage, enable_custom_integrations, caplog):
    newer = {"version": STORAGE_VERSION + 1, "minor_version": 1, "key": STORAGE_KEY, "data": {}}
    hass_storage[STORAGE_KEY] = newer
    for key, stored in {
        AGENT_CHAT_SECRETS_STORAGE_KEY: {"instances": {"abc": {"kind": "chatgpt", "api_key": "synthetic", "model": "m"}}},
        OAUTH_GRANTS_STORAGE_KEY: {"grants": []},
        CONTENT_HASH_KEY_STORAGE_KEY: {"key": "0" * 64},
        HEALTH_STORAGE_KEY: {"signin_places": {"u": {"203.0.113.9": "x"}}},
    }.items():
        hass_storage[key] = {"version": 1, "minor_version": 1, "key": key, "data": stored}
    entry = await _entry(hass)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert _credential_stores(hass_storage) == []
    assert hass_storage[STORAGE_KEY] == newer
    assert "could not read the access keys during removal" in caplog.text


async def test_removal_deletes_provider_keys_although_the_main_store_cannot_be_written(
        hass, hass_storage, enable_custom_integrations):
    entry, data = await _running(hass)
    await data.store.async_create_access_key("k", "admin")
    secrets = await _get_secret_store(hass)
    await secrets.add("chatgpt", {"api_key": "synthetic", "model": "m"})
    assert hass_storage[AGENT_CHAT_SECRETS_STORAGE_KEY]["data"]["instances"]
    assert await hass.config_entries.async_unload(entry.entry_id)

    async def full_disk(self):
        raise DurableStorageError("disk full")

    with patch.object(AccessKeyStore, "async_save", full_disk):
        await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    # Health keeps its own record, emptied; the files that hold secrets are what must not stay.
    assert set(_credential_stores(hass_storage)) <= {HEALTH_STORAGE_KEY}


async def _wipe(client, **scope):
    return await client.delete("/api/phoenix-mcp/admin/wipe", json={"confirm": "WIPE", **scope})


async def test_a_wipe_that_cannot_clear_the_history_does_the_rest_and_says_so(
        hass, hass_storage, enable_custom_integrations, hass_client, hass_admin_user):
    _, data = await _running(hass)
    await data.store.async_create_access_key("k", "admin")
    secrets = await _get_secret_store(hass)
    await secrets.add("chatgpt", {"api_key": "synthetic", "model": "m"})
    await data.versions.record(resource_type="automation", resource_id="a", action="edit",
                               before={"a": 1}, after={"password": "synthetic"})
    store = data.versions._store
    real = store.async_save

    async def keeps_history(payload):
        if payload.get("versions") == []:
            raise DurableStorageError("disk")
        await real(payload)

    client = await hass_client()
    with patch.object(store, "async_save", side_effect=keeps_history):
        response = await _wipe(client, wipe_core=True, wipe_providers=True)
    assert response.status == 500
    assert (await response.json())["message_key"] == "adminError.wipeIncomplete"
    assert hass_storage[VERSION_STORAGE_KEY]["data"]["versions"]
    assert data.store.list_access_keys() == [] and secrets.list_instances() == []
    [row] = [str(entry.to_dict()) for entry in data.audit.query(limit=50) if "wipe" in str(entry.to_dict())]
    assert '"core": false' in row and '"providers": true' in row
    assert (await _wipe(client, wipe_core=True, wipe_providers=True)).status == 204
    assert hass_storage[VERSION_STORAGE_KEY]["data"]["versions"] == []


async def test_a_wipe_that_cannot_delete_the_keys_announces_none_as_gone(
        hass, enable_custom_integrations, hass_client, hass_admin_user):
    _, data = await _running(hass)
    key, _ = await data.store.async_create_access_key("k", "admin")
    client = await hass_client()
    with patch.object(data.store, "async_wipe", side_effect=DurableStorageError("disk")):
        response = await _wipe(client, wipe_core=True, wipe_providers=False)
    assert response.status == 500
    assert [record.id for record in data.store.list_access_keys()] == [key.id]


class _Bridge:
    """Answers group requests and holds the second member change unanswered until it is cancelled."""

    def __init__(self):
        self.calls: list[tuple[str, str | None]] = []
        self.waiting = asyncio.Event()

    async def request(self, _hass, path, payload, **_kwargs):
        self.calls.append((path, payload.get("device")))
        if path == "group/add":
            return {"id": 7, "friendly_name": payload["friendly_name"]}
        if payload.get("device") == PLUG and not self.waiting.is_set():
            self.waiting.set()
            await asyncio.Future()
        return {}


async def _cancel_midway(bridge, change):
    task = asyncio.create_task(change)
    await bridge.waiting.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_a_cancelled_zigbee_group_is_removed_again(hass, monkeypatch):
    bridge = _Bridge()
    monkeypatch.setattr(radio, "async_z2m_request", bridge.request)
    await _cancel_midway(bridge, radio.async_create_zigbee_group(
        hass, backend=radio.BACKEND_Z2M, name="Kitchen", members=((LAMP, 1), (PLUG, 1))))
    # The unanswered member may have joined, so it is taken out too.
    assert bridge.calls[3:] == [("group/members/remove", PLUG), ("group/members/remove", LAMP), ("group/remove", None)]


async def test_a_cancelled_zigbee_member_change_is_taken_back(hass, monkeypatch):
    bridge = _Bridge()
    monkeypatch.setattr(radio, "async_z2m_request", bridge.request)
    group = {"id": 7, "name": "Kitchen", "members": [{"ieee": "0x00124b0001020303", "endpoint": 1}]}
    await _cancel_midway(bridge, radio.async_set_zigbee_group_members(
        hass, backend=radio.BACKEND_Z2M, group=group, operation="add", members=((LAMP, 1), (PLUG, 1))))
    assert bridge.calls[2:] == [("group/members/remove", PLUG), ("group/members/remove", LAMP)]


async def test_a_timed_log_level_whose_request_ended_still_expires(hass):
    """The client that asked for five minutes of DEBUG went away while the record was being saved."""
    manager = LoggerOverrideManager(hass)
    saving, gate = asyncio.Event(), asyncio.Event()

    async def apply(_domain, _override):
        return None

    async def slow_save():
        saving.set()
        await gate.wait()

    manager.adapter.apply, manager._save = apply, slow_save
    task = asyncio.create_task(manager.async_set(
        domain="zha", desired=IntegrationOverride("DEBUG", "none"), prior=None, loggers={"zigpy"},
        owner_access_key_id="k", duration_minutes=5))
    await saving.wait()
    task.cancel()
    gate.set()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert "zha" in manager.records and "zha" in manager._timers
    manager._cancel_timer("zha")


async def test_a_chat_waiting_for_approval_ends_cancelled_while_home_assistant_stops(hass, enable_custom_integrations):
    _, data = await _running(hass)
    now = utcnow()
    waiting = PendingApproval(
        id="a1", access_key_id="t", access_key_name="n", tool_name="call_service", cap_name="cap_physical_control",
        args={}, diff={}, status=STATUS_PENDING, created_at=now, expires_at=now + timedelta(hours=1), request_id="r")
    data.store.set_pending_approvals([waiting.to_dict(redact_args=False)])
    task = hass.async_create_task(_await_agent_approval(hass, data, "a1", asyncio.Event(), timeout=30))
    await asyncio.sleep(0.05)
    hass.set_state(CoreState.stopping)
    task.cancel()
    await asyncio.wait({task})
    hass.set_state(CoreState.running)
    assert task.cancelled()


async def test_a_sweep_still_reading_at_removal_queues_no_recovery_request(hass, enable_custom_integrations, monkeypatch):
    entry, data = await _running(hass)
    recovery, store = data.config_recovery, data.store
    rid = await recovery.begin("homeassistant:restart", "restart_ha", "key-1",
                               {"snapshot_type": "restart_receipt", "runtime_identity": {"id": "x"}})
    await recovery.mark(rid, "dispatching")
    recovery.leave(rid)
    observing, release = asyncio.Event(), asyncio.Event()

    async def slow_observe(_hass, _record):
        observing.set()
        await release.wait()
        raise RuntimeError("unavailable")

    monkeypatch.setattr(config_reconciliation, "observe_configuration", slow_observe)
    sweep = asyncio.create_task(config_reconciliation.reconcile_configurations(hass, data))
    await observing.wait()
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    release.set()
    await sweep
    assert [row for row in store.get_pending_approvals() if row.get("status") == "pending"] == []


async def test_phoenix_removed_and_added_again_saves_a_new_hash_key(hass, hass_storage, enable_custom_integrations):
    entry, _ = await _running(hass)
    first = hass_storage[CONTENT_HASH_KEY_STORAGE_KEY]["data"]["key"]
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert CONTENT_HASH_KEY_STORAGE_KEY not in hass_storage
    again = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    again.add_to_hass(hass)
    assert await hass.config_entries.async_setup(again.entry_id)
    await hass.async_block_till_done()
    assert hass_storage[CONTENT_HASH_KEY_STORAGE_KEY]["data"]["key"] != first


@pytest.mark.parametrize("damage", [{"id": 7}, {"status": ["pending"]}, {"id": None}])
async def test_one_damaged_request_does_not_stop_setup(hass, hass_storage, enable_custom_integrations, damage):
    stamp = utcnow().isoformat()
    row = {"id": "a1", "access_key_id": "k", "tool_name": "call_service", "status": "pending", "created_at": stamp,
           "expires_at": stamp, "args": {}, "diff": {}, **damage}
    hass_storage[STORAGE_KEY] = {"version": STORAGE_VERSION, "minor_version": 1, "key": STORAGE_KEY, "data": {
        "access_keys": [], "archived_access_keys": [], "settings": {}, "pending_approvals": [row], "entity_hints": {}}}
    _, data = await _running(hass)
    assert data.store.get_pending_approvals() == []
