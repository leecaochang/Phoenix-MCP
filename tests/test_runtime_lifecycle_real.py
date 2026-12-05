"""Real HA entry setup, reload, route ownership, unload and credential deletion."""

from homeassistant.core import callback
import asyncio
import copy
from datetime import timedelta
import json
import logging

from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.llm.accounts import _get_secret_store
from custom_components.phoenix_mcp.const import DOMAIN, MIN_HA_VERSION
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore


@pytest.mark.parametrize("stored", [
    {"version": 1, "data": {"records": {"a": 1}}},
    {"version": 1, "data": {"records": ["x"]}},
    {"version": 1, "data": {"records": None}},
    {"version": 2, "data": {"records": []}},
])
async def test_unreadable_calendar_journal_does_not_abort_entry(hass, hass_storage, enable_custom_integrations, stored):
    key = "phoenix_mcp_calendar_writes"
    hass_storage[key] = copy.deepcopy(stored)
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    data = hass.data[DOMAIN]
    assert data.ready and data.calendar_writes.unavailable
    with pytest.raises(ValueError, match="Calendar recovery storage is unavailable"):
        await data.calendar_writes.load()
    with pytest.raises(ValueError):
        await data.calendar_writes.save()
    assert hass_storage[key] == stored
    assert await hass.config_entries.async_unload(entry.entry_id)


def _mesa_profile(key: str, mode: str):
    from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile

    return SemanticProfile.from_dict(
        key, {"semantic_profile": {"operational_boundaries": {"control_mode": mode}}},
        default_origin=MetadataOrigin.USER,
    )


async def _setup_runtime(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    return entry, hass.data[DOMAIN]


async def test_reload_detaches_mesa_audit_handler(hass, enable_custom_integrations):
    """Entry-owned logging handlers must not accumulate across real reloads."""
    from custom_components.phoenix_mcp.mesa_audit import audit_logger, detach_mesa_audit_bridge

    baseline = set(audit_logger.handlers)
    entry = None
    try:
        entry, _ = await _setup_runtime(hass)
        assert len(set(audit_logger.handlers) - baseline) == 1
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert len(set(audit_logger.handlers) - baseline) == 1
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert set(audit_logger.handlers) == baseline
    finally:
        if entry is not None and entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)
        for handler in set(audit_logger.handlers) - baseline:
            detach_mesa_audit_bridge(handler)


async def test_unload_drains_owned_decision_job(hass, enable_custom_integrations):
    """Unload must await cancellation before discarding the runtime owner."""
    entry, data = await _setup_runtime(hass)
    entered, finished = asyncio.Event(), asyncio.Event()

    async def provider_job():
        entered.set()
        try:
            await asyncio.Future()
        finally:
            finished.set()

    job = hass.async_create_background_task(provider_job(), 'qualification_decision')
    data.decision_shadow.task = job
    try:
        await entered.wait()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert job.cancelled() and finished.is_set()
    finally:
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        if entry.state is ConfigEntryState.LOADED:
            await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_persists_dirty_routing_statistics(hass, hass_storage, enable_custom_integrations):
    """An unsaved completed turn survives a real entry unload and reload."""
    from custom_components.phoenix_mcp.routing.routing_tables import ROUTING_STATISTICS_STORAGE_KEY
    from custom_components.phoenix_mcp.routing.routing_statistics import TurnStatistics

    entry, data = await _setup_runtime(hass)
    statistics = data.routing_statistics
    statistics.finish(TurnStatistics('chat', statistics.surfaces['chat']['generation'],
                                     route='local', completed=True))
    assert statistics.revision != statistics.saved_revision
    expected = statistics.summary()
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert hass_storage[ROUTING_STATISTICS_STORAGE_KEY]['data'] == expected
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.data[DOMAIN].routing_statistics.summary() == expected
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_startup_archives_expired_access_keys_and_schedules_future_expiry(hass, enable_custom_integrations):
    """Startup enforces expiry without waiting for a request or interval sweep."""
    store = await AccessKeyStore.async_create(hass)
    expired, _ = await store.async_create_access_key('expired', 'admin',
                                               expires_at=utcnow() - timedelta(minutes=1))
    future, _ = await store.async_create_access_key('future', 'admin',
                                              expires_at=utcnow() + timedelta(minutes=5))
    entry, data = await _setup_runtime(hass)
    try:
        assert data.store.get_access_key_by_id(expired.id) is None
        assert any(access_key.id == expired.id for access_key in data.store.list_archived())
        assert data.store.get_access_key_by_id(future.id) is not None
        assert set(data.expiry_timers) == {future.id}
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_real_entry_reload_has_stable_routes_and_deletion_retires_credentials(hass, enable_custom_integrations, caplog):
    from homeassistant.helpers import llm

    entry, data = await _setup_runtime(hass)
    assert data.ready and not data.mesa_setup_failed
    access_key, _ = await data.store.async_create_access_key("lifecycle", "admin")
    secrets = await _get_secret_store(hass)
    account = await secrets.add("chatgpt", {"api_key": "synthetic-example-key", "model": "example"})
    assert len(secrets.list_instances()) == 1
    assert secrets.resolve(account).api_key == "synthetic-example-key"
    await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id,
        voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id=account, voice_agent_model="example",
        ai_task_enabled=True, ai_task_access_key_id=access_key.id,
        ai_task_provider_id=account, ai_task_model="example")
    resources = len(list(hass.http.app.router.resources()))
    watched = ("entity_registry_updated", "device_registry_updated", "area_registry_updated", "label_registry_updated", "automation_reloaded", "homeassistant_stop")
    expected_listeners = None
    for _ in range(3):
        previous = hass.data[DOMAIN]
        assert await hass.config_entries.async_reload(entry.entry_id)
        await hass.async_block_till_done()
        assert len(list(hass.http.app.router.resources())) == resources
        assert hass.data[DOMAIN] is not previous
        assert hass.data[DOMAIN].store.get_access_key_by_id(access_key.id) is not None
        assert any(api.id == DOMAIN for api in llm.async_get_apis(hass))
        assert _voice_agent(hass, entry) is not None
        counts = {event: hass.bus.async_listeners().get(event, 0) for event in watched}
        if expected_listeners is not None:
            assert counts == expected_listeners
        expected_listeners = counts
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert DOMAIN not in hass.data
    assert all(api.id != DOMAIN for api in llm.async_get_apis(hass))
    assert _voice_agent(hass, entry) is None
    assert not any("UrlManager" in record.message or "setup rollback" in record.message or "Setup failed" in record.message for record in caplog.records if record.levelno >= 40)
    assert (await hass.config_entries.async_remove(entry.entry_id))["require_restart"] is False
    restored = await AccessKeyStore.async_create(hass)
    assert restored.get_access_key_by_id(access_key.id) is None
    assert restored.list_archived()[0].revoked
    settings = restored.get_settings()
    assert settings.assist_bound_access_key_id is None
    assert settings.voice_agent_access_key_id is None and not settings.voice_agent_enabled
    assert settings.ai_task_access_key_id is None and not settings.ai_task_enabled
    secrets = await _get_secret_store(hass)
    assert secrets.list_instances() == []
    assert secrets.resolve(account) is None


async def test_registry_changes_drop_the_cached_permission_tree(hass, enable_custom_integrations):
    """Entity, device, area and label changes each make the next tree request rebuild it."""
    from homeassistant.helpers import area_registry as ar, label_registry as lr

    entry, data = await _setup_runtime(hass)
    try:
        def change_area():
            ar.async_get(hass).async_create("Tree cache area")

        def change_label():
            lr.async_get(hass).async_create("Tree cache label")

        def fire(event):
            return lambda: hass.bus.async_fire(event, {"action": "update"})

        for change in (change_area, change_label, fire("entity_registry_updated"), fire("device_registry_updated")):
            data.entity_tree_cache = {}
            data.entity_tree_cache_valid = True
            change()
            await hass.async_block_till_done()
            assert data.entity_tree_cache_valid is False
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_idle_usage_ticks_do_not_write_and_changed_usage_flushes_once(hass, enable_custom_integrations, monkeypatch):
    from pytest_homeassistant.common import async_fire_time_changed
    from custom_components.phoenix_mcp.const import FLUSH_INTERVAL

    entry, data = await _setup_runtime(hass)
    access_key, _ = await data.store.async_create_access_key("flush", "admin")
    saves = []
    original = data.store.async_save

    async def save():
        saves.append(1)
        await original()

    monkeypatch.setattr(data.store, "async_save", save)
    now = utcnow()
    for index in range(1, 3):
        async_fire_time_changed(hass, now + FLUSH_INTERVAL * index + timedelta(seconds=1))
        await hass.async_block_till_done()
    assert saves == []
    data.store.update_last_used(access_key.id, now)
    async_fire_time_changed(hass, now + FLUSH_INTERVAL * 3 + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert saves == [1]
    async_fire_time_changed(hass, now + FLUSH_INTERVAL * 4 + timedelta(seconds=1))
    await hass.async_block_till_done()
    assert saves == [1]
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_flushes_usage_and_audit_added_during_platform_unload(hass, hass_storage, enable_custom_integrations, monkeypatch):
    entry, data = await _setup_runtime(hass)
    access_key, _ = await data.store.async_create_access_key("unload", "admin")
    original = hass.config_entries.async_unload_platforms
    stamp = utcnow() + timedelta(seconds=1)

    async def unload(*args, **kwargs):
        result = await original(*args, **kwargs)
        data.store.update_last_used(access_key.id, stamp)
        data.audit.record(request_id="last-unload-row", access_key_id=access_key.id, access_key_name=access_key.name,
            method="get_state", resource="fixture", outcome="allowed", client_ip="", settings=data.store.get_settings())
        return result

    monkeypatch.setattr(hass.config_entries, "async_unload_platforms", unload)  # Core cannot: add usage and audit at the moment it unloads the platforms; the wrapper runs the real unload first
    assert await hass.config_entries.async_unload(entry.entry_id)
    persisted = next(row for row in hass_storage[DOMAIN]["data"]["access_keys"] if row["id"] == access_key.id)
    assert persisted["last_used_at"] == stamp.isoformat()
    assert any(row["request_id"] == "last-unload-row" for row in hass_storage["phoenix_mcp_audit"]["data"]["entries"])


async def test_failed_platform_unload_persists_audit_and_keeps_runtime_available(hass, hass_storage, enable_custom_integrations):
    """A refused platform unload still persists the audit log and leaves the runtime available,
    Health included: a live grant keeps the timer that ends it."""
    from unittest.mock import patch

    entry, data = await _setup_runtime(hass)
    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    grant = await data.health.async_start(admin.id)
    data.audit.record(request_id='failed-unload-row', access_key_id='fixture', access_key_name='fixture',
                      method='get_state', resource='fixture', outcome='allowed', client_ip='',
                      settings=data.store.get_settings())

    async def refuse(*args, **kwargs):
        return False

    try:
        with patch.object(hass.config_entries, 'async_unload_platforms', refuse):  # Core cannot: refuse a platform unload on demand
            assert not await hass.config_entries.async_unload(entry.entry_id)
        assert hass.data[DOMAIN] is data and data.ready and not data.shutting_down
        assert any(row['request_id'] == 'failed-unload-row'
                   for row in hass_storage['phoenix_mcp_audit']['data']['entries'])
        assert data.health.live_grants() == [grant] and grant.id in data.health._timers
    finally:
        # Reset the synthetic failure now that the real platform unload is back.
        # HA otherwise rejects further teardown of a FAILED_UNLOAD entry.
        entry._async_set_state(hass, ConfigEntryState.LOADED, None)
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_stop_gates_real_http_admission_before_persistence(hass, enable_custom_integrations, hass_client_no_auth):
    from homeassistant.const import EVENT_HOMEASSISTANT_STOP

    entry, data = await _setup_runtime(hass)
    _, raw = await data.store.async_create_access_key("stop", "admin")
    client = await hass_client_no_auth()
    headers = {"Authorization": "Bearer " + raw}
    assert (await client.get("/api/phoenix-mcp/context", headers=headers)).status == 200
    hass.bus.async_fire(EVENT_HOMEASSISTANT_STOP)
    await hass.async_block_till_done()
    assert not data.ready and data.shutting_down
    assert (await client.get("/api/phoenix-mcp/context", headers=headers)).status == 503
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_routes_left_behind_by_unload_refuse_with_503(hass, enable_custom_integrations, hass_client_no_auth):
    """aiohttp cannot remove routes, so the views outlive the runtime they served."""
    entry, data = await _setup_runtime(hass)
    _, raw = await data.store.async_create_access_key("unloaded", "admin")
    client = await hass_client_no_auth()
    headers = {"Authorization": "Bearer " + raw}
    assert (await client.get("/api/phoenix-mcp/context", headers=headers)).status == 200
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert DOMAIN not in hass.data
    for request_headers in (headers, {}):
        assert (await client.get("/api/phoenix-mcp/context", headers=request_headers)).status == 503


async def test_unload_releases_real_expiry_and_sensor_flush_timers(hass, enable_custom_integrations):
    from custom_components.phoenix_mcp.helpers import update_access_key_counter

    entry, data = await _setup_runtime(hass)
    access_key, _ = await data.store.async_create_access_key("timers", "admin", expires_at=utcnow() + timedelta(hours=1))
    await data.async_on_access_key_created(access_key)
    await hass.async_block_till_done()
    assert access_key.id in data.expiry_timers
    update_access_key_counter(data, access_key.id, "allowed")
    assert data.sensor_flush_cancel is not None
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert data.expiry_timers == {}
    assert data.sensor_flush_cancel is None


async def test_startup_prunes_terminal_history_and_payloads(hass, enable_custom_integrations):
    from custom_components.phoenix_mcp.const import APPROVAL_HISTORY_LIMIT

    store = await AccessKeyStore.async_create(hass)
    old = (utcnow() - timedelta(hours=2)).isoformat()
    store.set_pending_approvals([
        {"id": str(index), "status": "approved", "resolved_at": old,
         "args": {"content": "private"}, "diff": {"before": "private"}, "result": "private"}
        for index in range(APPROVAL_HISTORY_LIMIT + 5)
    ])
    await store.async_save()
    entry, data = await _setup_runtime(hass)
    rows = data.store.get_pending_approvals()
    assert len(rows) == APPROVAL_HISTORY_LIMIT
    assert all(row["args"] == {} and row["diff"] == {} and row["result"] is None for row in rows)
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_cancels_inflight_mesa_priming(hass, enable_custom_integrations, monkeypatch):
    from custom_components.phoenix_mcp import mesa

    entered, release, finished = asyncio.Event(), asyncio.Event(), asyncio.Event()
    completed = []

    async def import_profiles(*args):
        entered.set()
        try:
            await release.wait()
            completed.append(True)
            return 0
        finally:
            finished.set()

    monkeypatch.setattr(mesa, "async_import_sidecar_profiles", import_profiles)
    entry, _ = await _setup_runtime(hass)
    try:
        async with asyncio.timeout(3):
            await entered.wait()
        assert await hass.config_entries.async_unload(entry.entry_id)
        async with asyncio.timeout(3):
            await finished.wait()
        assert completed == []
    finally:
        release.set()


async def test_removal_records_each_cancelled_approval_in_the_audit_log(hass, enable_custom_integrations):
    """Removing Phoenix keeps the audit log, so the requests it cancels are written there."""
    from custom_components.phoenix_mcp import _DURABLE_STATE_KEY
    from custom_components.phoenix_mcp.approvals import async_create_pending_approval, get_approval

    entry, data = await _setup_runtime(hass)
    access_key, _ = await data.store.async_create_access_key("removed", "admin")
    async with data.store.async_lock:
        approval = await async_create_pending_approval(
            data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="restart_ha", cap_name="cap_restart", args={}, diff={}, request_id="rid-removal",
        )
    state = hass.data[_DURABLE_STATE_KEY]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert get_approval(state.store, approval.id).closure_reason == "integration_removed"
    (row,) = [e for e in state.audit.query(limit=50) if e.method == "approval/cancelled"]
    assert (row.request_id, row.access_key_id) == ("rid-removal", access_key.id)
    assert '"integration_removed"' in row.payload


async def test_removal_cancels_requests_a_health_grant_or_recovery_queued(
        hass, enable_custom_integrations, hass_admin_user):
    """Every unclaimed approval goes with the entry, not only those an access key queued."""
    from custom_components.phoenix_mcp import _DURABLE_STATE_KEY
    from custom_components.phoenix_mcp.approvals import STATUS_CANCELLED, async_create_pending_approval, get_approval
    from custom_components.phoenix_mcp.const import CONFIG_RECOVERY_APPROVAL_ACCESS_KEY
    from custom_components.phoenix_mcp.health.fixes import FixBinding, HealthScope

    entry, data = await _setup_runtime(hass)
    await data.store.async_patch_settings(health_enabled=True)
    grant = await data.health.async_start(hass_admin_user.id)
    await data.health.async_set_scope(grant, HealthScope(
        prohibited=frozenset(), write_entities=frozenset(), write_devices=frozenset(), write_entries=frozenset(),
        orphan_statistics=frozenset(), restart_pending=True,
        bindings=(FixBinding("restart", "restart", "restart_ha", "homeassistant"),),
    ))
    async with data.store.async_lock:
        queued = [await async_create_pending_approval(
            data.store, access_key_id=key_id, access_key_name=name, tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id=f"rid-{name}",
        ) for key_id, name in ((grant.id, grant.name), (CONFIG_RECOVERY_APPROVAL_ACCESS_KEY, "recovery"))]
    state = hass.data[_DURABLE_STATE_KEY]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    for approval in queued:
        stored = get_approval(state.store, approval.id)
        assert (stored.status, stored.closure_reason) == (STATUS_CANCELLED, "integration_removed")
    rows = {e.access_key_id for e in state.audit.query(limit=50) if e.method == "approval/cancelled"}
    assert rows == {grant.id, CONFIG_RECOVERY_APPROVAL_ACCESS_KEY}
    assert state.store.list_internal_keys() == []


async def test_removal_of_an_entry_never_set_up_here_clears_health_and_queued_requests(
        hass, hass_storage, enable_custom_integrations):
    """A restart leaves no state in memory; removal still deletes the Health record and closes
    the requests on disk, writing each closure to the audit log."""
    from custom_components.phoenix_mcp import _DURABLE_STATE_KEY
    from custom_components.phoenix_mcp.approvals import async_create_pending_approval
    from custom_components.phoenix_mcp.const import AUDIT_STORAGE_KEY, HEALTH_STORAGE_KEY, STORAGE_KEY

    entry, data = await _setup_runtime(hass)
    async with data.health_store.lock:
        data.health_store.signin_places = {"user-1": {"203.0.113.9": "2026-12-03T00:00:00+00:00"}}
        data.health_store.grants = [{"id": "health_x", "access_key_hash": "h", "created_by": "user-1",
                                     "created_at": "2026-12-03T00:00:00+00:00",
                                     "consented_at": "2026-12-03T00:00:00+00:00",
                                     "expires_at": "2026-12-03T01:00:00+00:00"}]
        await data.health_store.async_save()
    async with data.store.async_lock:
        await async_create_pending_approval(
            data.store, access_key_id="health_x", access_key_name="Health checkup", tool_name="restart_ha",
            cap_name="cap_restart", args={}, diff={}, request_id="rid-earlier-process",
        )
    assert "203.0.113.9" in str(hass_storage[HEALTH_STORAGE_KEY]["data"])
    assert await hass.config_entries.async_unload(entry.entry_id)
    hass.data.pop(_DURABLE_STATE_KEY)
    assert entry.state is ConfigEntryState.NOT_LOADED
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert HEALTH_STORAGE_KEY not in hass_storage
    (row,) = [row for row in hass_storage[STORAGE_KEY]["data"]["pending_approvals"]
              if row["request_id"] == "rid-earlier-process"]
    assert (row["status"], row["closure_reason"]) == ("cancelled", "integration_removed")
    assert "rid-earlier-process" in str(hass_storage[AUDIT_STORAGE_KEY]["data"])


async def test_rate_limit_notices_go_with_their_key_and_the_entry(hass, enable_custom_integrations):
    from homeassistant.components import persistent_notification

    from custom_components.phoenix_mcp.access_key_revoke import async_revoke_access_key
    from custom_components.phoenix_mcp.helpers import fire_rate_limit_events

    assert await async_setup_component(hass, "persistent_notification", {})
    entry, data = await _setup_runtime(hass)
    revoked, _ = await data.store.async_create_access_key("revoked", "admin")
    kept, _ = await data.store.async_create_access_key("kept", "admin")
    async with data.settings_update_lock, data.store.async_lock:
        await data.store.async_patch_settings(notify_on_rate_limit=True)
    for key in (revoked, kept):
        fire_rate_limit_events(hass, data, key)
    await hass.async_block_till_done()

    def shown() -> set[str]:
        return {n for n in persistent_notification._async_get_or_create_notifications(hass)
                if n.startswith("phoenix_mcp_rate_limit_")}

    assert shown() == {f"phoenix_mcp_rate_limit_{revoked.id}", f"phoenix_mcp_rate_limit_{kept.id}"}
    await async_revoke_access_key(hass, data, revoked.id, revoked_by="admin")
    assert shown() == {f"phoenix_mcp_rate_limit_{kept.id}"}
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert shown() == set()


async def test_sweep_records_an_expired_approval_in_the_audit_log(hass, enable_custom_integrations):
    """Expiry found by the sweep is audited like expiry found at approve time, naming the model that asked."""
    from pytest_homeassistant.common import async_fire_time_changed
    from custom_components.phoenix_mcp.approvals import async_create_pending_approval
    from custom_components.phoenix_mcp.const import APPROVAL_SWEEP_INTERVAL
    from custom_components.phoenix_mcp.request_authority import acting_model

    entry, data = await _setup_runtime(hass)
    try:
        access_key, _ = await data.store.async_create_access_key("sweeper", "admin")
        await data.store.async_patch_settings(log_entity_names=False)
        token = acting_model.set(("claude", "claude-sonnet-5-5"))
        async with data.store.async_lock:
            approval = await async_create_pending_approval(
                data.store, access_key_id=access_key.id, access_key_name=access_key.name,
                tool_name="restart_ha", cap_name="cap_restart", args={}, diff={}, request_id="rid-sweep",
            )
            acting_model.reset(token)
            rows = data.store.get_pending_approvals()
            for row in rows:
                if row["id"] == approval.id:
                    row["expires_at"] = (utcnow() - timedelta(minutes=1)).isoformat()
            data.store.set_pending_approvals(rows)
        async_fire_time_changed(hass, utcnow() + APPROVAL_SWEEP_INTERVAL + timedelta(seconds=1))
        # The interval job runs as a background task.
        await hass.async_block_till_done(wait_background_tasks=True)
        audited = [e for e in data.audit.query(limit=50) if e.method == "approval/expired"]
        # With entity names hidden the resource is withheld; the payload still names the approval.
        assert [json.loads(e.payload) for e in audited] == [{"approval_id": approval.id}]
        assert audited[0].request_id == "rid-sweep" and audited[0].outcome == "denied"
        assert (audited[0].provider, audited[0].model) == ("claude", "claude-sonnet-5-5")
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_restart_names_each_approval_it_closes_with_entity_names_hidden(hass, enable_custom_integrations):
    """A queued request cancelled at startup and an interrupted one stay linkable by approval ID."""
    from custom_components.phoenix_mcp import _DURABLE_STATE_KEY
    from custom_components.phoenix_mcp.approvals import async_create_pending_approval

    entry, data = await _setup_runtime(hass)
    access_key, _ = await data.store.async_create_access_key("restarted", "admin")
    await data.store.async_patch_settings(log_entity_names=False)
    async with data.store.async_lock:
        queued, started = [await async_create_pending_approval(
            data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="restart_ha", cap_name="cap_restart", args={"n": index}, diff={}, request_id=f"rid-{index}",
        ) for index in range(2)]
        rows = data.store.get_pending_approvals()
        for row in rows:
            if row["id"] == started.id:
                row["execution_started_at"] = utcnow().isoformat()
        data.store.set_pending_approvals(rows)
        await data.store.async_save()
    assert await hass.config_entries.async_unload(entry.entry_id)
    # Without the state a reload keeps, the next setup is a restart.
    hass.data.pop(_DURABLE_STATE_KEY)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    try:
        audit = hass.data[DOMAIN].audit
        named = {e.method: json.loads(e.payload).get("approval_id") for e in audit.query(limit=50)
                 if e.method in ("approval/failed", "approval/cancelled")}
        assert named == {"approval/failed": started.id, "approval/cancelled": queued.id}
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_entity_rename_carries_its_grant_over(hass, enable_custom_integrations):
    """Renaming an entity in Home Assistant keeps its per-key grant."""
    from homeassistant.helpers import entity_registry as er

    entry, data = await _setup_runtime(hass)
    try:
        registry = er.async_get(hass)
        entity = registry.async_get_or_create("light", "test", "rename-me", suggested_object_id="before")
        access_key, _ = await data.store.async_create_access_key("renamer", "admin")
        await data.store.async_patch_permission_node(access_key.id, "entities", entity.entity_id, "GREEN", hint="desk")
        earlier = await data.versions.record(
            resource_type="entity", resource_id="light.before", action="edit",
            before={"name": None}, after={"name": "Desk"},
        )
        registry.async_update_entity(entity.entity_id, new_entity_id="light.after")
        await hass.async_block_till_done(wait_background_tasks=True)
        nodes = data.store.get_access_key_by_id(access_key.id).permissions.entities
        assert "light.before" not in nodes
        assert (nodes["light.after"].state, nodes["light.after"].hint) == ("GREEN", "desk")
        # Its Changes history moves with it.
        assert [r.id for r in data.versions.list_for("entity", "light.after")] == [earlier.id]
        assert data.versions.list_for("entity", "light.before") == []
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_entity_rename_carries_its_mesa_profile(hass, enable_custom_integrations, hass_storage):
    """Protection follows the entity from the moment the registry event fires."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.phoenix_mcp.const import MESA_STORAGE_KEY

    entry, data = await _setup_runtime(hass)
    try:
        registry = er.async_get(hass)
        entity = registry.async_get_or_create("light", "test", "vault", suggested_object_id="vault")
        data.mesa.store.set(entity.entity_id, _mesa_profile(entity.entity_id, "prohibited"))
        await data.mesa.async_save()

        registry.async_update_entity(entity.entity_id, new_entity_id="light.vault2")
        # No await: nothing may run between the rename and the move.
        assert data.mesa.store.get("light.vault2") is not None
        assert data.mesa.store.get("light.vault") is None

        await hass.async_block_till_done(wait_background_tasks=True)
        stored = hass_storage[MESA_STORAGE_KEY]["data"]["profiles"]
        assert "light.vault2" in stored and "light.vault" not in stored
        assert data.mesa.orphans == []
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(("old_mode", "new_mode", "governs", "orphan"), [
    ("prohibited", "autonomous", "prohibited", "autonomous"),
    ("autonomous", "prohibited", "prohibited", "prohibited"),
    ("confirm", "confirm", "confirm", "confirm"),
])
async def test_a_rename_onto_a_profiled_id_keeps_both_and_never_loosens(
    hass, enable_custom_integrations, caplog, old_mode, new_mode, governs, orphan,
):
    from homeassistant.helpers import entity_registry as er

    entry, data = await _setup_runtime(hass)
    try:
        registry = er.async_get(hass)
        entity = registry.async_get_or_create("light", "test", "taken", suggested_object_id="before")
        data.mesa.store.set("light.before", _mesa_profile("light.before", old_mode))
        data.mesa.store.set("light.after", _mesa_profile("light.after", new_mode))
        await data.mesa.async_save()

        registry.async_update_entity(entity.entity_id, new_entity_id="light.after")
        await hass.async_block_till_done(wait_background_tasks=True)

        mode = lambda eid: data.mesa.store.get(eid).operational_boundaries.control_mode.value
        assert mode("light.after") == governs
        assert mode("light.before") == orphan
        assert data.mesa.orphans == ["light.before"]
        assert "already has a profile" in caplog.text
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_rename_whose_save_fails_keeps_the_entity_protected(
    hass, enable_custom_integrations, caplog,
):
    """A failed save returns memory to the durable set, which the move already updated."""
    from unittest.mock import patch

    from homeassistant.helpers import entity_registry as er
    from homeassistant.util.file import WriteError

    entry, data = await _setup_runtime(hass)
    try:
        registry = er.async_get(hass)
        entity = registry.async_get_or_create("light", "test", "held", suggested_object_id="held")
        data.mesa.store.set(entity.entity_id, _mesa_profile(entity.entity_id, "prohibited"))
        await data.mesa.async_save()
        with patch("homeassistant.helpers.storage.Store._async_write_data", side_effect=WriteError("full")):  # Core cannot: a full disk on demand
            registry.async_update_entity(entity.entity_id, new_entity_id="light.held2")
            await hass.async_block_till_done(wait_background_tasks=True)
        assert data.mesa.store.get("light.held2") is not None
        assert "could not be saved" in caplog.text
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_a_corrupt_store_starts_the_integration_with_the_gates_closed(hass, enable_custom_integrations):
    """Reads and recovery stay up; state changes refuse, and the operator is told."""
    from pathlib import Path

    from custom_components.phoenix_mcp.const import MESA_STORAGE_KEY

    path = Path(hass.config.path(".storage", f"{MESA_STORAGE_KEY}.corrupt.2026-01-01T00:00:00+00:00"))
    path.parent.mkdir(exist_ok=True)
    path.write_text("not json")
    entry, data = await _setup_runtime(hass)
    try:
        assert data.mesa is None
        assert data.mesa_setup_failed is True
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_ends_leases_so_their_event_still_fires(hass, enable_custom_integrations):
    """A reload replaces the lease manager, so a lease must end before it goes."""
    entry, data = await _setup_runtime(hass)
    ended = []
    hass.bus.async_listen(f"{DOMAIN}_mesa_lease_expired", callback(lambda event: ended.append(event)))
    entity = "light.leased"
    hass.states.async_set(entity, "on")
    granted = data.mesa.lease_manager.request([entity], 30, session_id="key", caller_id="key")
    assert granted.granted

    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()

    assert [event.data["lease_id"] for event in ended] == [granted.lease_id]


async def test_reload_leaves_logger_handlers_where_it_found_them(hass, enable_custom_integrations):
    """Debug capture attaches only to a raised integration's loggers, and unload takes it off.

    Setup attaches nothing, and a reload drops the capture with the rest of Phoenix's runtime.
    """
    from custom_components.phoenix_mcp.debug_capture import async_detach_debug_capture, async_update_debug_capture

    names = ("homeassistant.components", "custom_components", "homeassistant.components.hue", "custom_components.hue")
    loggers = [logging.getLogger(name) for name in names]
    baseline = [list(logger.handlers) for logger in loggers]
    entry, _ = await _setup_runtime(hass)
    try:
        assert [list(logger.handlers) for logger in loggers] == baseline
        async_update_debug_capture(hass, "hue", "DEBUG", "key")
        assert [len(logger.handlers) for logger in loggers] == [
            len(handlers) + (index >= 2) for index, handlers in enumerate(baseline)]
        for _cycle in range(2):
            assert await hass.config_entries.async_reload(entry.entry_id)
            await hass.async_block_till_done()
            assert [list(logger.handlers) for logger in loggers] == baseline
        async_update_debug_capture(hass, "hue", "DEBUG", "key")
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert [list(logger.handlers) for logger in loggers] == baseline
    finally:
        async_detach_debug_capture(hass)


async def test_setup_refuses_a_home_assistant_older_than_the_minimum(hass, enable_custom_integrations, caplog, monkeypatch):
    """A manual install skips the Marketplace's version check; setup says why it stops."""
    from homeassistant import const as ha_const

    monkeypatch.setattr(ha_const, "__version__", "2026.10.4")  # Core cannot: run as an older release; only the version string setup reads changes
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert f"needs Home Assistant {MIN_HA_VERSION} or newer, and this is 2026.10.4" in caplog.text
    assert DOMAIN not in hass.data


def _voice_agent(hass, entry):
    """The live voice conversation entity of this entry, or None."""
    from homeassistant.components.conversation.const import DATA_COMPONENT

    from custom_components.phoenix_mcp.voice_agent import voice_entity_id

    entity_id = voice_entity_id(hass, entry)
    component = hass.data.get(DATA_COMPONENT)
    return component.get_entity(entity_id) if entity_id and component is not None else None


async def test_a_settings_change_finishing_on_a_retired_runtime_leaves_the_live_one_alone(
        hass, enable_custom_integrations):
    """A PATCH admitted before a reload runs its side effects after it, against the old runtime."""
    from homeassistant.helpers import llm

    from custom_components.phoenix_mcp.admin.settings import _apply_settings_side_effects

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    store = await AccessKeyStore.async_create(hass)
    await store.async_patch_settings(voice_agent_enabled=True, voice_agent_access_key_id="k",
                                     voice_agent_provider_id="p", voice_agent_model="m")
    entry, old = await _setup_runtime(hass)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    new = hass.data[DOMAIN]
    assert new is not old
    assert _voice_agent(hass, entry)._data is new

    settings = old.store.get_settings()
    await _apply_settings_side_effects(
        hass, old, {"kill_switch": False, "voice_agent_model": "m", "ai_task_access_key_id": None}, settings, True)

    assert _voice_agent(hass, entry)._data is new
    [api] = [api for api in llm.async_get_apis(hass) if api.id == DOMAIN]
    assert api._data is new
    assert old.assist_api_unregister is None
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert all(api.id != DOMAIN for api in llm.async_get_apis(hass))


async def test_a_settings_change_finishing_between_unload_and_setup_registers_nothing(
        hass, enable_custom_integrations, caplog):
    from homeassistant.helpers import llm

    from custom_components.phoenix_mcp.admin.settings import _apply_settings_side_effects

    entry, old = await _setup_runtime(hass)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await _apply_settings_side_effects(hass, old, {"kill_switch": False}, old.store.get_settings(), True)
    assert all(api.id != DOMAIN for api in llm.async_get_apis(hass))

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    new = hass.data[DOMAIN]
    [api] = [api for api in llm.async_get_apis(hass) if api.id == DOMAIN]
    assert api._data is new
    assert "already registered" not in caplog.text
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert all(api.id != DOMAIN for api in llm.async_get_apis(hass))


async def test_a_settings_change_on_the_live_runtime_still_resyncs_it(hass, enable_custom_integrations):
    from homeassistant.helpers import llm

    from custom_components.phoenix_mcp.admin.settings import _apply_settings_side_effects

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "conversation", {})
    entry, data = await _setup_runtime(hass)
    assert _voice_agent(hass, entry) is None
    await data.store.async_patch_settings(voice_agent_enabled=True, voice_agent_access_key_id="k",
                                          voice_agent_provider_id="p", voice_agent_model="m")
    await _apply_settings_side_effects(hass, data, {"voice_agent_model": "m"}, data.store.get_settings(), False)
    assert _voice_agent(hass, entry)._data is data
    assert any(api.id == DOMAIN for api in llm.async_get_apis(hass))
    assert await hass.config_entries.async_unload(entry.entry_id)


# --- removal and expiry clean-up --------------------------------------------------


async def _timed_debug(hass, domain: str = "sun"):
    from custom_components.phoenix_mcp.debug_capture import async_update_debug_capture
    from custom_components.phoenix_mcp.logger_control import IntegrationOverride, async_get_logger_override_manager

    manager = await async_get_logger_override_manager(hass)
    prior = manager.adapter.get_override(domain)
    await manager.async_set(domain=domain, desired=IntegrationOverride("DEBUG", "none"), prior=prior,
                            loggers=await manager.adapter.declared_loggers(domain), owner_access_key_id="k",
                            duration_minutes=5)
    async_update_debug_capture(hass, domain, "DEBUG", "k")
    return manager, prior


async def test_removing_phoenix_ends_its_timed_log_levels_and_deletes_their_file(
        hass, hass_storage, enable_custom_integrations, hass_admin_user):
    from pytest_homeassistant.common import async_fire_time_changed

    from custom_components.phoenix_mcp.logger_control import (
        LOGGER_CONTROL_RUNTIME_KEY, LOGGER_CONTROL_STORAGE_KEY, IntegrationOverride,
    )

    assert await async_setup_component(hass, "logger", {})
    entry, _data = await _setup_runtime(hass)
    manager, prior = await _timed_debug(hass)
    assert manager.adapter.get_override("sun") == IntegrationOverride("DEBUG", "none")
    assert LOGGER_CONTROL_STORAGE_KEY in hass_storage

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()

    assert manager.adapter.get_override("sun") in (prior, IntegrationOverride("NOTSET", "none"))
    assert LOGGER_CONTROL_STORAGE_KEY not in hass_storage
    assert LOGGER_CONTROL_RUNTIME_KEY not in hass.data
    assert manager.records == {} and manager._timers == {}
    async_fire_time_changed(hass, utcnow() + timedelta(minutes=10))
    await hass.async_block_till_done()
    assert LOGGER_CONTROL_STORAGE_KEY not in hass_storage


async def test_removing_phoenix_set_up_in_no_process_still_deletes_the_log_level_file(
        hass, hass_storage, enable_custom_integrations):
    from custom_components.phoenix_mcp.logger_control import LOGGER_CONTROL_STORAGE_KEY

    hass_storage[LOGGER_CONTROL_STORAGE_KEY] = {"version": 1, "key": LOGGER_CONTROL_STORAGE_KEY,
                                                "data": {"overrides": {}}}
    assert await async_setup_component(hass, "homeassistant", {})
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert LOGGER_CONTROL_STORAGE_KEY not in hass_storage


async def test_a_timed_log_level_that_expires_ends_its_capture(hass, enable_custom_integrations, hass_admin_user):
    from pytest_homeassistant.common import async_fire_time_changed

    from custom_components.phoenix_mcp.debug_capture import DEBUG_CAPTURE_RUNTIME_KEY

    assert await async_setup_component(hass, "logger", {})
    entry, _data = await _setup_runtime(hass)
    manager, _prior = await _timed_debug(hass)
    assert "sun" in hass.data[DEBUG_CAPTURE_RUNTIME_KEY].domains
    async_fire_time_changed(hass, utcnow() + timedelta(minutes=6))
    await hass.async_block_till_done()
    assert manager.active("sun") is None
    assert "sun" not in hass.data[DEBUG_CAPTURE_RUNTIME_KEY].domains
    assert await hass.config_entries.async_unload(entry.entry_id)


async def test_unload_cancels_a_model_catalog_refresh_still_running(hass, enable_custom_integrations, monkeypatch):
    from custom_components.phoenix_mcp import agent_chat_views

    started, cancelled = asyncio.Event(), asyncio.Event()

    async def held(_hass):
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    monkeypatch.setattr(agent_chat_views, "async_refresh_all_catalogs", held)
    entry, _data = await _setup_runtime(hass)
    async with asyncio.timeout(3):
        await started.wait()
    assert await hass.config_entries.async_unload(entry.entry_id)
    async with asyncio.timeout(3):
        await cancelled.wait()


async def test_stores_holding_raw_configuration_are_private(hass, enable_custom_integrations):
    """Version history keeps whole configurations, which can carry credentials."""
    entry, data = await _setup_runtime(hass)
    try:
        for store in (data.versions._store, data.audit._store):
            # Older Home Assistant keeps the flag on the Store, newer on its file writer.
            assert getattr(store, "_io", store)._private is True
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize(("setting", "builder", "sync", "remove", "marker"), [
    ("mesa_inject_enabled", "_inject_url_with_cache_bust", "async_sync_mesa_inject", "remove_mesa_inject",
     "phoenix-mcp-inject"),
    ("agentcli_global", "_agentchat_url_with_cache_bust", "async_sync_agentchat_inject", "remove_agentchat_inject",
     "agentchat"),
])
async def test_an_inject_sync_finishing_after_unload_registers_nothing(
        hass, enable_custom_integrations, monkeypatch, setting, builder, sync, remove, marker):
    """The URL is built in the executor; an unload in that time has already removed it."""
    import threading

    from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
    from custom_components.phoenix_mcp import panel

    entry, data = await _setup_runtime(hass)
    # The setting is turned on while the entry unloads, so nothing is registered yet.
    getattr(panel, remove)(hass)
    await data.store.async_patch_settings(**{setting: True})
    gate, entered = threading.Event(), threading.Event()
    real = getattr(panel, builder)

    def slow():
        entered.set()
        gate.wait(5)
        return real()

    monkeypatch.setattr(panel, builder, slow)
    task = hass.async_create_task(getattr(panel, sync)(hass))
    while not entered.is_set():
        await asyncio.sleep(0.01)
    assert await hass.config_entries.async_unload(entry.entry_id)
    gate.set()
    await task
    assert [url for url in hass.data[DATA_EXTRA_MODULE_URL].urls if marker in url] == []


async def test_a_health_fix_approved_right_after_health_is_turned_off_never_runs(
        hass, enable_custom_integrations, hass_client, hass_admin_user):
    """Turning Health off ends its grants in the background; an approval or a Health chat turn that
    arrives first is refused at once, and the approval is closed."""
    from unittest.mock import AsyncMock, patch

    from custom_components.phoenix_mcp.agent_turn import _current_dispatch_access_key
    from custom_components.phoenix_mcp.approvals import (
        REASON_HEALTH_DISABLED, STATUS_CANCELLED, async_create_pending_approval, get_approval,
    )
    from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope

    entry, data = await _setup_runtime(hass)
    client = await hass_client()
    try:
        grant = await data.health.async_start(hass_admin_user.id)
        await data.health.async_set_scope(grant, HealthScope(
            bindings=(FixBinding("restart", "restart", "restart_ha", "homeassistant"),), restart_pending=True))
        async with data.store.async_lock:
            approval = await async_create_pending_approval(
                data.store, access_key_id=grant.id, access_key_name=grant.name, tool_name="restart_ha",
                cap_name="cap_restart", args={}, diff={}, request_id="req-health-1")
        executor = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "allowed", "x"))
        # Holds the window open: the background end of the grants has not run yet.
        with patch("custom_components.phoenix_mcp.admin.approvals.async_execute_approved_tool", executor), \
                patch.object(data.health, "async_disable", AsyncMock()):
            assert (await client.patch("/api/phoenix-mcp/admin/settings", json={"health_enabled": False})).status == 200
            approved = await client.post(f"/api/phoenix-mcp/admin/approvals/{approval.id}/approve", json={})
            chat = await client.post("/api/phoenix-mcp/agentcli/chat", json={"access_key_id": grant.id, "messages": []})
            # The grant is still in memory until the background task runs; no tool dispatch may use it.
            in_window = _current_dispatch_access_key(data, grant.id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert approved.status == 409 and (await approved.json())["message_key"] == "adminError.healthDisabled"
        assert chat.status == 409 and in_window is None
        executor.assert_not_awaited()
        stored = get_approval(data.store, approval.id)
        assert stored.status == STATUS_CANCELLED and stored.closure_reason == REASON_HEALTH_DISABLED
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_core_wipe_during_a_health_scan_leaves_the_health_record_clean(
        hass, enable_custom_integrations, hass_client, hass_admin_user):
    """The stopped scan finishes after the wipe and writes no failure back into the wiped record."""
    from unittest.mock import patch

    entry, data = await _setup_runtime(hass)
    client = await hass_client()
    try:
        started, release = asyncio.Event(), asyncio.Event()

        async def slow_scan(*_args, **_kwargs):
            started.set()
            await release.wait()
            return {"cancelled": False, "findings": []}

        with patch("custom_components.phoenix_mcp.health.manager.run_scan", side_effect=slow_scan):
            await data.health.async_start(hass_admin_user.id)
            await data.health.async_scan(hass_admin_user.id)
            await started.wait()
            response = await client.delete("/api/phoenix-mcp/admin/wipe", json={"confirm": "WIPE"})
            assert response.status in (200, 204)
            await hass.async_block_till_done(wait_background_tasks=True)
        assert data.health_store.failure is None and data.health_store.scans == []
    finally:
        assert await hass.config_entries.async_unload(entry.entry_id)


async def test_an_admin_request_that_spans_an_unload_answers_503(
        hass, enable_custom_integrations, hass_client, hass_admin_user, monkeypatch):
    """The handler reads the runtime after awaiting the body; by then it is gone."""
    from custom_components.phoenix_mcp.admin import health as admin_health

    entry, _ = await _setup_runtime(hass)
    client = await hass_client()

    async def body_after_unload(_request, _rid):
        assert await hass.config_entries.async_unload(entry.entry_id)
        return {}

    monkeypatch.setattr(admin_health, "_read_body", body_after_unload)
    response = await client.put("/api/phoenix-mcp/admin/health/settings", json={})
    assert response.status == 503
    assert (await response.json())["message_key"] == "adminError.setupIncomplete"


async def test_a_home_assistant_stop_logs_no_error_and_keeps_the_last_audit_row(
        hass, hass_storage, enable_custom_integrations, caplog):
    """The audit log is saved once at the final write, with a row added while Home Assistant stops."""
    from homeassistant.const import EVENT_HOMEASSISTANT_STOP

    _, data = await _setup_runtime(hass)

    async def late_row(_event):
        data.audit.record(request_id="row-at-stop", access_key_id="fixture", access_key_name="fixture",
                          method="get_state", resource="fixture", outcome="allowed", client_ip="",
                          settings=data.store.get_settings())

    hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, late_row)
    caplog.clear()
    await hass.async_stop()
    errors = [record.getMessage()[:160] for record in caplog.records if record.levelno >= logging.ERROR]
    assert not errors, errors
    assert any(row["request_id"] == "row-at-stop" for row in hass_storage["phoenix_mcp_audit"]["data"]["entries"])
