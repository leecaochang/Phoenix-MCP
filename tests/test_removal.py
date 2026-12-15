"""Removing Phoenix MCP, with and without the Keep Settings choice, and the setup after it.

Every case runs Home Assistant's own setup, removal and registries, and adds Phoenix again as a new config
entry: in the same process, and after a restart that reads everything back from storage. Kept, the same key
signs in, and the voice assistant, AI Task entity and key sensors are the ones there were, as a person named
them. Waiting approvals and Health access end either way. Anything that could leave credentials kept without
an end retires them instead.
"""

from __future__ import annotations

from datetime import timedelta
import json
from unittest.mock import patch

from homeassistant.components.ai_task.const import DATA_PREFERENCES
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import area_registry as ar, entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import removal
from custom_components.phoenix_mcp.admin.settings import PhoenixAdminKeepSettingsView, PhoenixAdminWipeView
from custom_components.phoenix_mcp.approvals import async_create_pending_approval
from custom_components.phoenix_mcp.const import (
    CONTENT_HASH_KEY_STORAGE_KEY, DOMAIN, DURABLE_STATE_KEY, HEALTH_STORAGE_KEY, KEEP_SETTINGS_STORAGE_KEY,
)
from custom_components.phoenix_mcp.durable_storage import DurableStorageError, DurableStore
from custom_components.phoenix_mcp.llm.accounts import _get_secret_store
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_SECRETS_STORAGE_KEY
from tests.runtime_fixtures import make_admin_request

pytestmark = pytest.mark.usefixtures("enable_custom_integrations")


async def _add(hass, *, created_at=None) -> MockConfigEntry:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    if created_at is not None:
        object.__setattr__(entry, "created_at", created_at)
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


@pytest.fixture
async def home(hass, hass_storage):
    """A configured Phoenix: a key, an account used by voice and AI Task, a Health grant, an approval, and
    the voice assistant renamed, placed and exposed by hand."""
    for domain in ("homeassistant", "ai_task", "conversation"):
        assert await async_setup_component(hass, domain, {})
    entry = await _add(hass)
    assert entry.state is ConfigEntryState.LOADED
    data = hass.data[DOMAIN]
    key, raw = await data.store.async_create_access_key("phone", "admin")
    await data.async_on_access_key_created(key)
    account = await (await _get_secret_store(hass)).add("chatgpt", {"api_key": "synthetic", "model": "m"})
    async with data.store.async_lock:
        await data.store.async_patch_settings(
            ai_task_enabled=True, ai_task_access_key_id=key.id, ai_task_provider_id=account, ai_task_model="m",
            voice_agent_enabled=True, voice_agent_access_key_id=key.id, voice_agent_provider_id=account,
            voice_agent_model="m", audit_flush_interval=30)
        await async_create_pending_approval(
            data.store, access_key_id=key.id, access_key_name="phone", tool_name="call_service", cap_name="cap_restart",
            args={}, diff={}, request_id="r1")
    data.async_sync_ai_task()
    data.async_sync_voice_agent()
    await hass.async_block_till_done()
    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    await data.health.async_start(admin.id)
    async with data.health_store.lock:
        data.health_store.exclusions["areas"] = ["attic"]
        await data.health_store.async_save()
    registry = er.async_get(hass)
    hall = ar.async_get(hass).async_create("Hall")
    registry.async_update_entity("conversation.phoenix_mcp", new_entity_id="conversation.butler", name="Butler", area_id=hall.id)
    registry.async_update_entity_options("conversation.butler", "conversation", {"should_expose": True})
    await hass.async_block_till_done()
    hass.data[DATA_PREFERENCES].async_set_preferences(gen_data_entity_id="ai_task.phoenix_mcp_data_generation")
    return {"entry": entry, "key": key, "raw": raw, "account": account, "sensors": _sensors(hass), "hall": hall.id,
            "hash_key": hass_storage[CONTENT_HASH_KEY_STORAGE_KEY]["data"]["key"]}


def _sensors(hass) -> set[str]:
    return {entry.entity_id for entry in er.async_get(hass).entities.values()
            if entry.platform == DOMAIN and entry.domain == "sensor"}


def _forget_process(hass) -> None:
    """Drop what this process holds in memory, so the next setup reads storage as after a restart."""
    hass.data.pop(DURABLE_STATE_KEY, None)
    for key in [key for key in hass.data if "agentcli" in str(key)]:
        hass.data.pop(key)


async def _switch(hass, home, *, restart: bool = False, created_at=None) -> MockConfigEntry:
    await hass.config_entries.async_remove(home["entry"].entry_id)
    await hass.async_block_till_done()
    if restart:
        _forget_process(hass)
    return await _add(hass, created_at=created_at)


async def _accounts(hass) -> list[str]:
    return [item["id"] for item in (await _get_secret_store(hass)).list_instances()]


async def _assert_retired(hass, home, hass_storage) -> None:
    store = hass.data[DOMAIN].store
    settings = store.get_settings()
    assert store.list_access_keys() == [] and await _accounts(hass) == []
    assert (settings.voice_agent_enabled, settings.voice_agent_provider_id, settings.ai_task_enabled) == (False, None, False)
    assert hass.data[DOMAIN].health_store.exclusions["areas"] == []
    assert hass_storage[CONTENT_HASH_KEY_STORAGE_KEY]["data"]["key"] != home["hash_key"]
    assert hass.data[DATA_PREFERENCES].gen_data_entity_id is None
    assert er.async_get(hass).async_get("conversation.butler") is None
    assert KEEP_SETTINGS_STORAGE_KEY not in hass_storage


def _assert_ended(hass, hass_storage) -> None:
    """What a removal ends whatever was chosen."""
    data = hass.data[DOMAIN]
    assert [row for row in data.store.get_pending_approvals() if row.get("status") == "pending"] == []
    assert data.store.list_internal_keys() == []
    assert data.health.live_grants() == [] and hass_storage[HEALTH_STORAGE_KEY]["data"]["grants"] == []


@pytest.mark.parametrize("restart", [False, True], ids=["same_process", "after_a_restart"])
async def test_a_kept_removal_brings_everything_back_as_it_was(hass, hass_storage, home, restart):
    await removal.async_choose_keep(hass, providers=True)
    entry = await _switch(hass, home, restart=restart)
    assert entry.state is ConfigEntryState.LOADED and entry.entry_id != home["entry"].entry_id
    data = hass.data[DOMAIN]
    key = data.store.get_access_key_by_hash(home["key"].access_key_hash)
    assert key.id == home["key"].id and key.is_valid() and await _accounts(hass) == [home["account"]]
    settings = data.store.get_settings()
    assert (settings.voice_agent_provider_id, settings.ai_task_provider_id, settings.audit_flush_interval) == (
        home["account"], home["account"], 30)
    assert data.health_store.exclusions["areas"] == ["attic"]
    assert hass_storage[CONTENT_HASH_KEY_STORAGE_KEY]["data"]["key"] == home["hash_key"]
    voice = er.async_get(hass).async_get("conversation.butler")
    assert (voice.name, voice.area_id, voice.options["conversation"]) == ("Butler", home["hall"], {"should_expose": True})
    assert voice.unique_id == f"{entry.entry_id}_voice_agent" and voice.config_entry_id == entry.entry_id
    assert not hass.states.get("conversation.butler").attributes.get("restored")
    assert hass.states.get("ai_task.phoenix_mcp_data_generation") is not None
    assert hass.data[DATA_PREFERENCES].gen_data_entity_id == "ai_task.phoenix_mcp_data_generation"
    assert _sensors(hass) == home["sensors"] and len(home["sensors"]) > 3
    _assert_ended(hass, hass_storage)
    assert KEEP_SETTINGS_STORAGE_KEY not in hass_storage


async def test_the_choice_works_once(hass, hass_storage, home):
    await removal.async_choose_keep(hass, providers=True)
    home["entry"] = await _switch(hass, home)
    await _switch(hass, home)
    await _assert_retired(hass, home, hass_storage)


async def test_without_the_provider_box_accounts_go_and_what_used_them_is_reset(hass, hass_storage, home):
    await removal.async_choose_keep(hass, providers=False)
    await hass.config_entries.async_remove(home["entry"].entry_id)
    await hass.async_block_till_done()
    # Erased at removal, not at the next setup, which may never come.
    assert "synthetic" not in json.dumps(hass_storage.get(AGENT_CHAT_SECRETS_STORAGE_KEY, {}))
    assert hass.data[DURABLE_STATE_KEY].store.list_internal_keys() == []
    await _add(hass)
    data = hass.data[DOMAIN]
    settings = data.store.get_settings()
    assert data.store.get_access_key_by_hash(home["key"].access_key_hash).is_valid() and await _accounts(hass) == []
    assert (settings.voice_agent_provider_id, settings.ai_task_provider_id) == (None, None)
    assert settings.voice_agent_access_key_id == home["key"].id
    # The voice assistant needs an account, so its entity is gone and so is the AI Task default.
    assert er.async_get(hass).async_get("conversation.butler") is None
    assert hass.data[DATA_PREFERENCES].gen_data_entity_id is None
    _assert_ended(hass, hass_storage)


@pytest.mark.parametrize("age", [None, timedelta(days=1, minutes=1), timedelta(minutes=-5)],
                         ids=["never_chosen", "chosen_over_a_day_ago", "chosen_in_the_future"])
async def test_a_removal_without_a_current_choice_retires_everything(hass, hass_storage, home, age):
    if age is not None:
        await removal._async_save(hass, removal.KeepChoice(utcnow() - age, True))
    await hass.config_entries.async_remove(home["entry"].entry_id)
    await hass.async_block_till_done()
    # At removal, not at the next setup, which may never come.
    assert "synthetic" not in json.dumps(hass_storage.get(AGENT_CHAT_SECRETS_STORAGE_KEY, {}))
    await _add(hass)
    await _assert_retired(hass, home, hass_storage)
    _assert_ended(hass, hass_storage)


@pytest.mark.parametrize("restart", [False, True], ids=["same_process", "after_a_restart"])
async def test_phoenix_added_after_the_day_retires_what_was_kept(hass, hass_storage, home, restart):
    chosen = await removal.async_choose_keep(hass, providers=True)
    await _switch(hass, home, restart=restart, created_at=chosen.expires_at + timedelta(minutes=1))
    await _assert_retired(hass, home, hass_storage)
    _assert_ended(hass, hass_storage)


async def test_a_choice_that_could_not_be_marked_used_keeps_nothing(hass, hass_storage, home):
    await removal.async_choose_keep(hass, providers=True)
    real = DurableStore.async_save

    async def refuse_the_choice(self, data):
        if self.key == KEEP_SETTINGS_STORAGE_KEY:
            raise DurableStorageError("disk full")
        await real(self, data)

    with patch.object(DurableStore, "async_save", refuse_the_choice):
        await hass.config_entries.async_remove(home["entry"].entry_id)
        await hass.async_block_till_done()
    await _add(hass)
    await _assert_retired(hass, home, hass_storage)


async def test_a_used_choice_left_on_disk_never_retires_a_phoenix_added_in_time(hass, hass_storage, home):
    """A later restart judges the entry by when it was made, however long ago that is."""
    with patch.object(removal, "async_forget_choice", side_effect=OSError("read-only")):
        chosen = await removal.async_choose_keep(hass, providers=True)
        entry = await _switch(hass, home)
    assert hass_storage[KEEP_SETTINGS_STORAGE_KEY]["data"]["kept"] is True
    assert await hass.config_entries.async_unload(entry.entry_id)
    _forget_process(hass)
    with patch.object(removal, "utcnow", return_value=chosen.chosen_at + timedelta(days=30)):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert hass.data[DOMAIN].store.get_access_key_by_hash(home["key"].access_key_hash).is_valid()
    assert KEEP_SETTINGS_STORAGE_KEY not in hass_storage


async def test_a_late_setup_that_cannot_forget_the_choice_does_not_start(hass, hass_storage, home):
    """It would retire again at every restart, with the keys made since; and what was kept is not used."""
    chosen = await removal.async_choose_keep(hass, providers=True)
    with patch.object(removal, "async_forget_choice", side_effect=OSError("read-only")):
        entry = await _switch(hass, home, created_at=chosen.expires_at + timedelta(minutes=1))
        assert entry.state is ConfigEntryState.SETUP_ERROR
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await _assert_retired(hass, home, hass_storage)


async def _ask(hass, view_class, method: str, body: dict | None = None):
    view = view_class()
    view.hass = hass
    response = await getattr(view, method)(make_admin_request(body=json.dumps(body or {}).encode()))
    return response.status, json.loads(response.body) if response.body else None


async def test_the_panel_chooses_reads_and_takes_back_the_choice(hass, hass_storage, home):
    none = {"active": False, "providers": None, "expires_at": None}
    assert await _ask(hass, PhoenixAdminKeepSettingsView, "get") == (200, none)
    for body in ({}, {"confirm": "keep", "providers": True}, {"confirm": "KEEP"}, {"confirm": "KEEP", "providers": "yes"}):
        status, _answer = await _ask(hass, PhoenixAdminKeepSettingsView, "post", body)
        assert status == 400 and KEEP_SETTINGS_STORAGE_KEY not in hass_storage
    status, chosen = await _ask(hass, PhoenixAdminKeepSettingsView, "post", {"confirm": "KEEP", "providers": False})
    assert status == 200 and chosen["active"] is True and chosen["providers"] is False
    assert await _ask(hass, PhoenixAdminKeepSettingsView, "get") == (200, chosen)
    assert await _ask(hass, PhoenixAdminKeepSettingsView, "delete") == (200, none)
    assert KEEP_SETTINGS_STORAGE_KEY not in hass_storage
    rows = [json.loads(row.payload) if isinstance(row.payload, str) else row.payload
            for row in hass.data[DOMAIN].audit.query(limit=10) if "keep_settings" in str(row.payload)]
    assert {row["action"] for row in rows} == {"keep_settings", "keep_settings_cancelled"}


async def test_a_core_wipe_takes_the_choice_back(hass, hass_storage, home):
    await removal.async_choose_keep(hass, providers=True)
    status, _ = await _ask(hass, PhoenixAdminWipeView, "delete", {"confirm": "WIPE", "wipe_providers": False})
    assert status == 204 and KEEP_SETTINGS_STORAGE_KEY not in hass_storage
