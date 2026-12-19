"""Real HA writer faults cannot acknowledge an unwritten execution barrier."""

import asyncio
import json
from pathlib import Path
import stat
import threading
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import CoreState
from homeassistant.helpers.storage import Store
from homeassistant.util.file import WriteError
from homeassistant.util.json import SerializationError

from custom_components.phoenix_mcp.agent_recovery import AgentRecovery, RecoveryRequired
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.routing.decision_budget import DecisionBudgetError, DecisionRequestBudget
from custom_components.phoenix_mcp.durable_storage import DurableStorageError, DurableStore, ReportingStore
from custom_components.phoenix_mcp import _async_durable_state
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
from custom_components.phoenix_mcp.const import RULES_STORAGE_KEY, RULES_STORAGE_VERSION, STORAGE_KEY
from custom_components.phoenix_mcp.llm.accounts import AgentCliStore
from custom_components.phoenix_mcp.logger_control import LOGGER_CONTROL_STORAGE_KEY, LoggerOverrideManager
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_SECRETS_STORAGE_KEY
from custom_components.phoenix_mcp.recovery_storage import RecoveryStorage
from custom_components.phoenix_mcp.tools.calendar import CalendarWriteJournal
from tests.ha_storage import WRITE, WRITER, real_storage as real_ha_storage, real_writer



@pytest.fixture(autouse=True)
def real_storage(hass):
    """Qualify the installed HA writer, not the harness's simulated persistence."""
    with real_ha_storage():
        yield


@pytest.mark.parametrize("failure", [WriteError("disk unavailable"), SerializationError("unsupported value")])
@pytest.mark.parametrize("owner", ["configuration", "agent", "calendar", "access_key"])
async def test_critical_storage_raises_when_real_ha_writer_fails(hass, failure, owner):
    """Patch only HA's final writer, preserving the swallowing handler under test."""
    store = DurableStore(hass, 1, "critical-test", atomic_writes=True)
    with patch.object(WRITER, WRITE, side_effect=failure):
        # Positive reproduction: ordinary HA storage logs this fault and returns up to 2026.12, and from
        # 2027.1 raises it to the caller; either way nothing is written.
        ordinary = Store(hass, 1, "ordinary-control")
        try:
            await ordinary.async_save({"claim": "not-written"})
        except (WriteError, SerializationError):
            pass
        assert not Path(ordinary.path).exists()
        if owner == "configuration":
            recovery = ConfigurationRecovery(store)
            with pytest.raises(DurableStorageError):
                await recovery.begin("resource", "delete", "access_key", {})
            assert recovery.records()[0]["phase"] == "prepared"
            assert not recovery.records()[0]["active"]
        elif owner == "agent":
            recovery = AgentRecovery(store)
            with pytest.raises(RecoveryRequired, match="nothing was dispatched"):
                await recovery.begin("access_key", "call_service", "request")
            assert recovery.blocks("access_key")
        elif owner == "calendar":
            journal = CalendarWriteJournal(hass)
            journal.records = [{"receipt_id": "pending", "status": "outcome_unknown"}]
            with pytest.raises(DurableStorageError):
                await journal.save()
        else:
            access_keys = await AccessKeyStore.async_create(hass)
            with pytest.raises(DurableStorageError):
                await access_keys.async_create_access_key("test", "admin")
        assert not Path(store.path).exists()


async def test_critical_store_writes_reloadable_record_and_rejects_deferred_writes(hass):
    store = DurableStore(hass, 1, "durable-success", atomic_writes=True)
    await store.async_save({"claim": "before-dispatch"})
    assert Path(store.path).is_file()
    fresh = DurableStore(hass, 1, "durable-success")
    assert await fresh.async_load() == {"claim": "before-dispatch"}
    readonly = DurableStore(hass, 1, "readonly", read_only=True)
    with pytest.raises(DurableStorageError):
        await readonly.async_save({"claim": "no"})
    hass.set_state(CoreState.stopping)
    with pytest.raises(DurableStorageError):
        await store.async_save({"claim": "deferred"})
    assert await fresh.async_load() == {"claim": "before-dispatch"}


async def test_phoenix_store_files_are_readable_by_their_owner_only(hass):
    """HA writes a store 0644 unless it is private; Phoenix's hold key hashes and policy."""
    access_keys = await AccessKeyStore.async_create(hass)
    await access_keys.async_create_access_key(name="secret", created_by="admin")
    store = DurableStore(hass, RULES_STORAGE_VERSION, RULES_STORAGE_KEY, atomic_writes=True)
    await store.async_save({"rules": {"entities": {"light.bed": "hide"}}})
    for path in (Path(store.path), Path(store.path).with_name(STORAGE_KEY)):
        assert stat.S_IMODE(path.stat().st_mode) == 0o600, path.name


async def test_every_phoenix_store_is_created_private(hass):
    """Every store setup and the provider accounts open is private, whatever class builds it."""
    created: dict[str, bool] = {}
    build = Store.__init__

    def recording(self, hass, version, key, private=False, **kwargs):
        created[key] = private
        build(self, hass, version, key, private, **kwargs)

    with patch.object(Store, "__init__", recording):  # Core cannot: it keeps no record of the stores built; the wrapper notes each one and runs the real constructor
        await _async_durable_state(hass)
        await AgentCliStore.async_create(hass)
        LoggerOverrideManager(hass)
        await RecoveryStorage(hass).async_save({"records": {}})
    assert {STORAGE_KEY, RULES_STORAGE_KEY, AGENT_CHAT_SECRETS_STORAGE_KEY, LOGGER_CONTROL_STORAGE_KEY} <= set(created)
    assert len(created) > 15
    assert {key: private for key, private in created.items() if not private} == {}


async def test_a_provider_account_change_that_was_not_saved_is_withdrawn(hass):
    """A refused write raises and leaves the accounts as they were on disk; what a provider
    reported stays in memory for the next save."""
    accounts = await AgentCliStore.async_create(hass)
    kept = await accounts.add("chatgpt", {"api_key": "sk-test-kept", "model": "gpt-4o"})
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk full")):
        with pytest.raises(DurableStorageError):
            await accounts.add("claude", {"api_key": "sk-test-lost", "model": "claude"})
        with pytest.raises(DurableStorageError):
            await accounts.set_model(kept, "gpt-5")
        with pytest.raises(DurableStorageError):
            await accounts.delete(kept)
        with pytest.raises(DurableStorageError):
            await accounts.async_wipe()
        assert await accounts.set_capabilities(kept, {"gpt-4o": {"tools": True}}, "2026-12-03T00:00:00+00:00")
    assert [row["id"] for row in accounts.list_instances()] == [kept]
    assert accounts.get(kept)["model"] == "gpt-4o"
    assert accounts.get(kept)["capabilities_checked_at"] == "2026-12-03T00:00:00+00:00"
    hass.set_state(CoreState.stopping)
    with pytest.raises(DurableStorageError):
        await accounts.set_tool_loading(kept, "all")
    assert "tool_loading" not in accounts.get(kept)
    reloaded = await AgentCliStore.async_create(hass)
    assert reloaded.get(kept)["api_key"] == "sk-test-kept"
    assert [row["id"] for row in reloaded.list_instances()] == [kept]


async def test_a_failed_access_key_save_leaves_the_durable_policy_in_force(hass):
    """Mutators change memory before saving; a refused write must not keep the change.

    A broader permission tree, a new access key, a revocation and a settings
    change are each refused by the real writer, and the live state must match
    what storage still holds.
    """
    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    store = await AccessKeyStore.async_create(hass)
    key, _ = await store.async_create_access_key("scoped", "admin")
    version = key.settings_version
    grant = PermissionTree(entities={"light.kitchen": PermissionNode(state="GREEN")})
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk full")):
        with pytest.raises(DurableStorageError):
            await store.async_set_permissions(key.id, grant)
        with pytest.raises(DurableStorageError):
            await store.async_create_access_key("second", "admin")
        with pytest.raises(DurableStorageError):
            await store.async_patch_settings(kill_switch=True)
        with pytest.raises(DurableStorageError):
            await store.async_archive_access_key(key.id, revoked=True)

    live = store.get_access_key_by_id(key.id)
    assert live is key, "a surviving record keeps its identity for in-flight holders"
    assert key.permissions.entities == {}
    assert key.settings_version == version
    assert [k.name for k in store.list_access_keys()] == ["scoped"]
    assert store.get_settings().kill_switch is False

    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_access_key_by_id(key.id).permissions.entities == {}
    assert [k.name for k in reloaded.list_access_keys()] == ["scoped"]

    # The next good write still lands, and later failures restore to it.
    await store.async_set_permissions(key.id, grant)
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk full")):
        with pytest.raises(DurableStorageError):
            await store.async_set_permissions(key.id, PermissionTree())
    assert set(key.permissions.entities) == {"light.kitchen"}


class _HeldWriter:
    """HA's final writer, held on its executor thread until the test releases it."""

    def __init__(self, loop, *, fail=False):
        import asyncio
        import threading

        self.loop, self.fail = loop, fail
        self.entered = asyncio.Event()
        self.release = threading.Event()
        self.calls = 0
        self.real = real_writer

    def __call__(self, owner, mode, serialized):
        self.calls += 1
        if self.calls > 1:
            return self.real(owner, mode, serialized)
        self.loop.call_soon_threadsafe(self.entered.set)
        assert self.release.wait(5), "test did not release the writer"
        if self.fail:
            raise WriteError("held writer failed")
        return self.real(owner, mode, serialized)


async def _set_permissions(store, key, tree):
    async with store.async_lock:
        return await store.async_set_permissions(key.id, tree)


@pytest.mark.parametrize("first_write_fails", [False, True])
async def test_a_cancelled_save_still_settles_before_a_later_failure(hass, first_write_fails):
    """Cancelling the caller does not stop HA's executor write; the store must
    still learn its outcome, or a later failed grant has nothing to restore to."""
    import asyncio

    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    store = await AccessKeyStore.async_create(hass)
    key, _ = await store.async_create_access_key("scoped", "admin")
    writer = _HeldWriter(asyncio.get_running_loop(), fail=first_write_fails)
    with patch.object(WRITER, WRITE, lambda owner, mode, data: writer(owner, mode, data)):
        caller = asyncio.create_task(store.async_patch_settings(agentcli_memory_chars=321))
        await asyncio.wait_for(writer.entered.wait(), 2)
        caller.cancel()
        await asyncio.sleep(0)
        assert not caller.done(), "a cancelled caller keeps waiting for its write"
        writer.release.set()
        with pytest.raises(asyncio.CancelledError):
            await caller
    grant = PermissionTree(entities={"light.kitchen": PermissionNode(state="GREEN")})
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk full")):
        with pytest.raises(DurableStorageError):
            await _set_permissions(store, key, grant)
    assert key.permissions.entities == {}
    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_access_key_by_id(key.id).permissions.entities == {}
    assert store.get_settings().agentcli_memory_chars == reloaded.get_settings().agentcli_memory_chars


async def test_an_older_write_cannot_land_after_a_newer_one(hass):
    """A cancelled grant still being written must not overwrite a later removal."""
    import asyncio

    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    store = await AccessKeyStore.async_create(hass)
    key, _ = await store.async_create_access_key("scoped", "admin")
    grant = PermissionTree(entities={"light.kitchen": PermissionNode(state="GREEN")})
    writer = _HeldWriter(asyncio.get_running_loop())
    with patch.object(WRITER, WRITE, lambda owner, mode, data: writer(owner, mode, data)):
        old = asyncio.create_task(_set_permissions(store, key, grant))
        await asyncio.wait_for(writer.entered.wait(), 2)
        old.cancel()
        # Not under the access-key lock, like a settings change: only the
        # store's own write order can keep the removal last.
        newer = asyncio.create_task(store.async_set_permissions(key.id, PermissionTree()))
        await asyncio.sleep(0)
        writer.release.set()
        with pytest.raises(asyncio.CancelledError):
            await old
        await newer
    assert key.permissions.entities == {}
    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_access_key_by_id(key.id).permissions.entities == {}


async def test_reporting_store_tells_the_caller_about_a_failed_write(hass):
    """HA logs this fault and returns, so a retry written above it would never run."""
    from custom_components.phoenix_mcp.conversation_log import ConversationLog
    from custom_components.phoenix_mcp.durable_storage import ReportingStore
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings

    log = ConversationLog(ReportingStore(hass, 1, "log-test", atomic_writes=True))
    log.configure(GlobalSettings(conversation_log_enabled=True))
    log.begin("voice", prompt="hello")
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk unavailable")):
        await log.async_save()
    assert log.available is False and log._dirty is True
    await log.async_save()
    assert log.available is True and log._dirty is False
    assert Path(log._store.path).exists()


async def test_routing_statistics_retry_a_failed_flush(hass):
    from custom_components.phoenix_mcp.durable_storage import ReportingStore
    from custom_components.phoenix_mcp.routing.routing_statistics import RoutingStatistics

    statistics = RoutingStatistics(ReportingStore(hass, 1, "statistics-test"))
    statistics.revision = 1
    with patch.object(WRITER, WRITE, side_effect=WriteError("disk unavailable")):
        with pytest.raises(DurableStorageError):
            await statistics.async_save()
    assert statistics.saved_revision == 0
    await statistics.async_save()
    assert statistics.saved_revision == 1


async def test_reporting_store_defers_to_the_final_write_during_shutdown(hass):
    from homeassistant.const import EVENT_HOMEASSISTANT_FINAL_WRITE

    from custom_components.phoenix_mcp.durable_storage import ReportingStore

    store = ReportingStore(hass, 1, "final-write-test")
    hass.set_state(CoreState.stopping)
    await store.async_save({"kept": True})
    assert not Path(store.path).exists()
    hass.set_state(CoreState.final_write)
    hass.bus.async_fire(EVENT_HOMEASSISTANT_FINAL_WRITE)
    await hass.async_block_till_done()
    hass.set_state(CoreState.running)
    assert await store.async_load() == {"kept": True}


async def test_a_failed_audit_save_is_reported_and_clears_on_the_next_good_one():
    store = MagicMock()
    store.async_save = AsyncMock(side_effect=[DurableStorageError("disk"), None])
    audit = AuditLog(store=store)
    with pytest.raises(DurableStorageError):
        await audit.async_save()
    assert audit.save_failed is True
    await audit.async_save()
    assert audit.save_failed is False


async def test_a_real_audit_store_reports_a_refused_write(hass, hass_storage):
    audit = AuditLog(store=ReportingStore(hass, 1, "phoenix_audit_report"))
    audit._log.append(MagicMock(to_dict=lambda: {"method": "\ud800"}))
    with pytest.raises(DurableStorageError):
        await audit.async_save()
    assert audit.save_failed is True


async def test_a_real_budget_store_refuses_a_reservation_it_could_not_save(hass, hass_storage):
    budget = DecisionRequestBudget(DurableStore(hass, 1, "phoenix_budget_report"))
    with patch.object(DurableStore, "_async_write_data", AsyncMock(side_effect=DurableStorageError("disk"))):
        with pytest.raises(DecisionBudgetError):
            await budget.reserve(5)
    with pytest.raises(DecisionBudgetError):
        await budget.reserve(5)


async def test_a_queued_save_writes_the_state_it_was_asked_for(hass):
    """A save waiting behind another keeps its moment's state, though memory changes before it lands."""
    import asyncio

    store = await AccessKeyStore.async_create(hass)
    writer = _HeldWriter(asyncio.get_running_loop())
    with patch.object(WRITER, WRITE, lambda owner, mode, data: writer(owner, mode, data)):
        first = asyncio.create_task(store.async_patch_settings(agentcli_memory_chars=321))
        await asyncio.wait_for(writer.entered.wait(), 2)
        second = asyncio.create_task(store.async_patch_settings(agentcli_memory_chars=654))
        await asyncio.sleep(0)
        # Changed in memory after the second save was submitted, and never saved.
        store.get_settings().agentcli_memory_chars = 999
        writer.release.set()
        await first
        await second
    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_settings().agentcli_memory_chars == 654


async def _rule_change(hass):
    from custom_components.phoenix_mcp.rules import async_load_rules
    rules = await async_load_rules(hass)
    return (RULES_STORAGE_KEY, rules.async_set(hass, "domains", "light", "hide"),
            lambda stored: stored["rules"]["domains"].get("light") == "hide",
            lambda: rules.own_rule("domains", "light") == "hide")


async def _oauth_sign_in_removal(hass):
    from custom_components.phoenix_mcp.const import OAUTH_GRANTS_STORAGE_KEY
    from custom_components.phoenix_mcp.oauth_grants import OAuthGrantStore
    keys = await AccessKeyStore.async_create(hass)
    key, _ = await keys.async_create_access_key("app", "admin", oauth_enabled=True)
    grants = OAuthGrantStore(DurableStore(hass, 1, OAUTH_GRANTS_STORAGE_KEY))
    issued = await grants.async_create(access_key=key, generation=key.oauth_generation, client_id="c",
                                       client_name="App", redirect_host="app.example", created_by="admin")
    return (OAUTH_GRANTS_STORAGE_KEY, grants.async_remove(issued.grant_id),
            lambda stored: stored["grants"] == [], lambda: grants.get(issued.grant_id) is None)


async def _dashboard_resource_ownership(hass):
    from custom_components.phoenix_mcp.dashboard_resource_ownership import DashboardResourceOwnership
    owned = DashboardResourceOwnership(DurableStore(hass, 1, "phoenix_mcp_owned_test"))
    return ("phoenix_mcp_owned_test", owned._replace({"abc"}),
            lambda stored: stored["ids"] == ["abc"], lambda: owned._ids == {"abc"})


@pytest.mark.parametrize("prepare", [_rule_change, _oauth_sign_in_removal, _dashboard_resource_ownership])
async def test_a_change_cancelled_while_its_file_is_written_is_in_force_too(hass, prepare):
    """A closed browser tab cancels the request, not the write Home Assistant already started."""
    storage_key, change, on_disk, in_force = await prepare(hass)
    loop = asyncio.get_running_loop()
    entered, release = asyncio.Event(), threading.Event()

    def held(owner, mode, data):
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(5)
        return real_writer(owner, mode, data)

    with patch.object(WRITER, WRITE, held):
        task = asyncio.create_task(change)
        await asyncio.wait_for(entered.wait(), 5)
        task.cancel()
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert on_disk(json.loads(Path(hass.config.path(".storage", storage_key)).read_text())["data"])
    assert in_force()
