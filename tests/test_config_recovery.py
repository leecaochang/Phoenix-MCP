"""Durability, secret refusal, cancellation, and real Template recovery tests."""

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import SOURCE_USER
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.util.file import WriteError
from pytest_homeassistant.common import MockConfigEntry

from tests.runtime_fixtures import settings_store

from custom_components.phoenix_mcp.edition import RECOVERY_ADAPTERS
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery, ConfigurationRecoveryError
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.recovery_storage import RecoveryStorage
from custom_components.phoenix_mcp.tools.restore import _restore_access_key
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore, PermissionNode, PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.template_snapshots import template_snapshot
from custom_components.phoenix_mcp.template_recovery import restore_template
from custom_components.phoenix_mcp.tool_common import UncertainOutcome
from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError, WsDispatchError
from homeassistant.util.dt import utcnow


def data():
    return PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())


async def test_failed_save_keeps_barrier_and_no_active_claim():
    store = MagicMock(async_save=AsyncMock(side_effect=OSError))
    recovery = ConfigurationRecovery(store)
    with pytest.raises(OSError):
        await recovery.begin("r", "delete", "t", {"name": "safe"})
    assert recovery.records()[0]["phase"] == "prepared"
    assert not recovery.records()[0]["active"]
    with pytest.raises(ConfigurationRecoveryError):
        await recovery.begin("r", "delete", "t", {})


async def test_cancellation_and_reload_keep_snapshot():
    store = MagicMock(async_save=AsyncMock())
    recovery = ConfigurationRecovery(store)
    rid = await recovery.begin("r", "delete", "t", {"name": "safe"})
    await recovery.mark(rid, "dispatching")
    recovery.leave(rid)
    store.async_load = AsyncMock(return_value=store.async_save.call_args.args[0])
    fresh = ConfigurationRecovery(store)
    await fresh.async_load()
    assert fresh.get(rid)["before"] == {"name": "safe"}
    with pytest.raises(ConfigurationRecoveryError):
        await fresh.begin("r", "delete", "t", {})
    with pytest.raises(ConfigurationRecoveryError):
        await fresh.reviewed(rid, "admin", delete=True)
    await fresh.reviewed(rid, "admin")
    await fresh.reviewed(rid, "admin", delete=True)
    assert fresh.records() == []


@pytest.mark.parametrize("payload", [
    {"password": "secret"},
    {"x": "https://user:pass@host"},
    {"x": "<redacted>"},
    {"x": "<phoenix-token>"},
    {"x": "<phoenix-access-key>"},
    {"x": float("nan")},
])
async def test_secret_or_unrestorable_snapshot_never_persists(payload):
    store = MagicMock(async_save=AsyncMock())
    with pytest.raises(ConfigurationRecoveryError):
        await ConfigurationRecovery(store).begin("r", "delete", "t", payload)
    store.async_save.assert_not_awaited()


async def test_scrubber_failure_and_retryable_initialization():
    store = MagicMock(async_save=AsyncMock(), async_load=AsyncMock(side_effect=[OSError, None]))
    recovery = ConfigurationRecovery(store)
    with pytest.raises(ConfigurationRecoveryError):
        await recovery.async_load()
    with patch("custom_components.phoenix_mcp.config_recovery._unsafe_location", side_effect=RuntimeError):
        with pytest.raises(ConfigurationRecoveryError):
            await recovery.begin("r", "delete", "t", {})
    store.async_save.assert_not_awaited()
    await recovery.begin("r", "delete", "t", {})
    assert store.async_load.await_count == 2


@pytest.mark.parametrize("change", ["mark", "delete"])
async def test_a_cancelled_save_leaves_memory_matching_what_was_written(hass, change):
    """The recovery store finishes a cancelled save, so memory keeps the change it wrote."""
    storage = RecoveryStorage(hass)
    recovery = ConfigurationRecovery(storage, hass=hass)
    await recovery.async_load()
    rid = await recovery.begin("automation:automation.test", "edit_automation", "key1", before={"alias": "a"})
    if change == "delete":
        await recovery.mark(rid, "verified")
        recovery.leave(rid)
    write = storage._save
    entered = asyncio.Event()

    async def slow_write(rows):
        entered.set()
        await asyncio.sleep(0.05)
        return await write(rows)

    storage._save = slow_write
    task = asyncio.create_task(recovery.mark(rid, "verified") if change == "mark"
                               else recovery.reviewed(rid, "admin", delete=True))
    await entered.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert recovery.get(rid) == storage._rows.get(rid)
    if change == "mark":
        assert recovery.get(rid)["phase"] == "verified"
    else:
        assert recovery.get(rid) is None


async def create_template(hass, kind="sensor"):
    from homeassistant.setup import async_setup_component
    assert await async_setup_component(hass, "homeassistant", {})
    result = await hass.config_entries.flow.async_init("template", context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": kind})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Recover me", "state": "{{ 7 }}" if kind == "sensor" else "{{ true }}"})
    assert result["type"] == FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    return result["result"]


@pytest.mark.parametrize("kind", ["sensor", "binary_sensor"])
async def test_real_template_recreation_preserves_identity(hass, kind):
    entry = await create_template(hass, kind)
    registry = er.async_get(hass)
    entity = er.async_entries_for_config_entry(registry, entry.entry_id)[0]
    target = f"{kind}.custom_recovered"
    registry.async_update_entity(entity.entity_id, new_entity_id=target, name="My custom name")
    await hass.async_block_till_done()
    snapshot = template_snapshot(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    runtime = data()
    result, outcome, _ = await restore_template(snapshot, _restore_access_key("admin"), hass, runtime)
    body = json.loads(result["content"][0]["text"])
    assert outcome == "allowed", body
    assert body["entry_id"] != entry.entry_id
    assert registry.async_get(target).name == "My custom name"
    assert dict(hass.config_entries.async_get_entry(body["entry_id"]).options) == snapshot["options"]
    assert runtime.config_recovery.records()[0]["phase"] == "verified"


def _template_agent(domain: str, *, access_key_id: str | None = None) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=access_key_id or uuid.uuid4().hex, name="template-agent", access_key_hash="x",
        created_at=utcnow(), created_by="test",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN")}),
        cap_helper_write="allow", cap_registry_read="allow",
    )


async def test_agent_template_restore_is_owner_scoped_and_rechecks_target(hass):
    from custom_components.phoenix_mcp.tools.helper import _execute_set_config_entry_options

    entry = await create_template(hass)
    domain = entry.options["template_type"]
    access_key = _template_agent(domain)
    runtime = data()
    source = template_snapshot(hass, entry)
    await _execute_set_config_entry_options(
        {"entry_id": entry.entry_id, "settings": {"state": "{{ 8 }}"}},
        access_key, hass, runtime,
    )
    recovery_id = await runtime.config_recovery.begin(
        f"config_entry:{entry.entry_id}", "test_agent_restore", access_key.id, source,
    )
    await runtime.config_recovery.mark(recovery_id, "verified")
    runtime.config_recovery.leave(recovery_id)

    receipt, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": recovery_id, "side": "before"},
        access_key, hass, runtime,
    )
    assert outcome == "allowed"
    body = json.loads(receipt["content"][0]["text"])
    assert body["status"] == "needs_confirmation"
    assert body["adapter"]["type"] == "sensor"

    # Empty receipt fields are placeholders: the receipt comes back, not "changed".
    placeholder, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": recovery_id, "side": "before",
                                  "snapshot_digest": "", "target_fingerprint": ""},
        access_key, hass, runtime,
    )
    assert outcome == "allowed"
    assert json.loads(placeholder["content"][0]["text"]) == body
    half, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": recovery_id, "side": "before",
                                  "snapshot_digest": body["snapshot_digest"], "target_fingerprint": ""},
        access_key, hass, runtime,
    )
    assert outcome == "invalid_request"
    assert "Send both snapshot_digest and target_fingerprint" in half["content"][0]["text"]

    stranger = _template_agent(domain)
    result, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": recovery_id, "side": "before"},
        stranger, hass, runtime,
    )
    assert outcome == "not_found"

    stale = dict(body)
    stale["target_fingerprint"] = "stale"
    result, outcome, _ = await _call_tool(
        "restore_configuration", {
            "recovery_id": recovery_id, "side": "before",
            "snapshot_digest": stale["snapshot_digest"],
            "target_fingerprint": stale["target_fingerprint"],
        }, access_key, hass, runtime,
    )
    assert outcome == "invalid_request"
    assert "changed" in result["content"][0]["text"]

    result, outcome, _ = await _call_tool(
        "restore_configuration", {
            "recovery_id": recovery_id, "side": "before",
            "snapshot_digest": body["snapshot_digest"],
            "target_fingerprint": body["target_fingerprint"],
        }, access_key, hass, runtime,
    )
    assert outcome == "allowed", result
    assert entry.options["state"] == source["options"]["state"]


def _blueprint_agent(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=uuid.uuid4().hex, name="blueprint-agent", access_key_hash="x",
        created_at=utcnow(), created_by="test", permissions=PermissionTree(),
        **(caps or {"cap_blueprint_write": "allow", "cap_automation_write": "allow"}),
    )


# A record type the active edition restores is tested with that edition.
@pytest.mark.parametrize("family", [family for family in ("authored_file", "yaml_file") if family not in RECOVERY_ADAPTERS])
@pytest.mark.parametrize("entry", ["tool", "execute"])
async def test_stored_file_record_restore_is_refused_on_both_paths(hass, family, entry):
    """Configuration file text in a recovery record is history; no restore path writes it.

    No current tool records file snapshots, so each record is built in its stored
    form. A blueprint record owned by the same key is still receipted, so the
    refusal belongs to the file family and not to the key.
    """
    from pathlib import Path
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.tools.blueprint import _blueprint_recovery_snapshot
    from custom_components.phoenix_mcp.tools.recovery import _FILE_RECORD_REFUSED, _execute_restore_configuration

    access_key = _blueprint_agent()
    runtime = data()
    rel = "packages/recovery.yaml" if family == "yaml_file" else "www/recovery.txt"
    target = Path(hass.config.path(rel))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("current: true\n", encoding="utf-8")
    snapshot = {"snapshot_type": family, "schema": 1, "resource_id": rel, "exists": True, "content": "before: true\n"}
    rid = await runtime.config_recovery.begin(f"{family}:{rel}", "file_write", access_key.id, snapshot)
    await runtime.config_recovery.mark(rid, "verified")
    runtime.config_recovery.leave(rid)
    bound = {
        "recovery_id": rid, "side": "before",
        "snapshot_digest": content_hash(snapshot),
        "target_fingerprint": content_hash({**snapshot, "content": "current: true\n"}),
    }
    if entry == "tool":
        results = [
            await _call_tool("restore_configuration", {"recovery_id": rid, "side": "before"}, access_key, hass, runtime),
            await _call_tool("restore_configuration", bound, access_key, hass, runtime),
        ]
    else:
        results = [await _execute_restore_configuration(bound, access_key, hass, runtime)]
    for result, outcome, _ in results:
        assert outcome == "invalid_request", result
        assert result["content"][0]["text"] == _FILE_RECORD_REFUSED
    assert target.read_text(encoding="utf-8") == "current: true\n"
    assert [record["id"] for record in runtime.config_recovery.records()] == [rid]

    blueprint = Path(hass.config.path("blueprints", "automation", "author", "control.yaml"))
    blueprint.parent.mkdir(parents=True, exist_ok=True)
    blueprint.write_text("blueprint:\n  name: Current\n  domain: automation\ntriggers: []\nactions: []\n", encoding="utf-8")
    control = _blueprint_recovery_snapshot(
        "automation", "author/control.yaml",
        "blueprint:\n  name: Before\n  domain: automation\ntriggers: []\nactions: []\n",
    )
    control_id = await runtime.config_recovery.begin(
        "blueprint:automation/author/control.yaml", "edit_blueprint", access_key.id, control,
    )
    await runtime.config_recovery.mark(control_id, "verified")
    runtime.config_recovery.leave(control_id)
    receipt, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": control_id, "side": "before"}, access_key, hass, runtime,
    )
    assert outcome == "allowed", receipt
    assert json.loads(receipt["content"][0]["text"])["status"] == "needs_confirmation"


@pytest.mark.parametrize("caps", [
    {"cap_filesystem": "allow", "cap_yaml_edit": "allow"},
    {"cap_blueprint_write": "allow"},
])
async def test_file_capabilities_alone_do_not_open_restore_configuration(hass, caps):
    """Reading files and configuration YAML grants no restore authority of its own."""
    result, outcome, _ = await _call_tool(
        "restore_configuration", {"recovery_id": "missing", "side": "before"},
        _blueprint_agent(**caps), hass, data(),
    )
    if "cap_blueprint_write" in caps:
        assert outcome == "not_found", result
    else:
        assert outcome == "denied", result


async def test_agent_blueprint_restore_uses_ha_blueprint_command(hass):
    from pathlib import Path
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.tools.blueprint import _blueprint_recovery_snapshot
    from custom_components.phoenix_mcp.tools.recovery import _execute_restore_configuration

    access_key = AccessKeyRecord(
        id=uuid.uuid4().hex, name="blueprint-agent", access_key_hash="x",
        created_at=utcnow(), created_by="test", permissions=PermissionTree(),
        cap_blueprint_write="allow", cap_automation_write="allow",
    )
    path = Path(hass.config.path("blueprints", "automation", "author", "restore.yaml"))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("blueprint: current\n", encoding="utf-8")
    snapshot = _blueprint_recovery_snapshot("automation", "author/restore.yaml", "blueprint:\n  name: Before\n  domain: automation\ntriggers: []\nactions: []\n")
    target = _blueprint_recovery_snapshot("automation", "author/restore.yaml", "blueprint: current\n")
    runtime = data()
    rid = await runtime.config_recovery.begin(
        "blueprint:automation/author/restore.yaml", "edit_blueprint", access_key.id, snapshot,
    )
    await runtime.config_recovery.mark(rid, "verified")

    async def ws(_hass, command, payload):
        assert command == "blueprint/save"
        from homeassistant.components.blueprint.models import Blueprint
        from homeassistant.components.blueprint.schemas import BLUEPRINT_SCHEMA
        from homeassistant.util import yaml as yaml_util
        path.write_text(Blueprint(yaml_util.parse_yaml(payload["yaml"]), expected_domain="automation", schema=BLUEPRINT_SCHEMA).yaml(), encoding="utf-8")
        return {"overrides_existing": True}

    with patch("custom_components.phoenix_mcp.tools.recovery.async_ws_command", AsyncMock(side_effect=ws)):
        result, outcome, _ = await _execute_restore_configuration({
            "recovery_id": rid, "side": "before",
            "snapshot_digest": content_hash(snapshot),
            "target_fingerprint": content_hash(target),
        }, access_key, hass, runtime)

    body = json.loads(result["content"][0]["text"])
    assert outcome == "allowed", body
    assert body["status"] == "verified"
    assert "name: Before" in path.read_text(encoding="utf-8")
    assert runtime.config_recovery.records()[0]["source"]["content"] == path.read_text(encoding="utf-8")


async def test_agent_dashboard_registry_restore_uses_dashboard_command(hass):
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.tools.recovery import _execute_restore_configuration

    access_key = AccessKeyRecord(
        id=uuid.uuid4().hex, name="dashboard-agent", access_key_hash="x",
        created_at=utcnow(), created_by="test", permissions=PermissionTree(),
        cap_lovelace_write="allow",
    )
    row = {"id": "dash-1", "url_path": "dashboard-one", "title": "Current"}
    rows = [dict(row)]

    async def ws(_hass, command, payload=None):
        if command == "lovelace/dashboards/list":
            return [dict(item) for item in rows]
        if command == "lovelace/dashboards/update":
            current = next(item for item in rows if item["id"] == payload["dashboard_id"])
            current.update({k: v for k, v in payload.items() if k != "dashboard_id"})
            return dict(current)
        raise AssertionError(command)

    snapshot = {
        "snapshot_type": "dashboard_registry", "schema": 1,
        "resource_id": "dashboard-one", "exists": True,
        "dashboard": {"id": "dash-1", "url_path": "dashboard-one", "title": "Before"},
    }
    runtime = data()
    rid = await runtime.config_recovery.begin(
        "dashboard_registry:dashboard-one", "edit_dashboard", access_key.id, snapshot,
    )
    await runtime.config_recovery.mark(rid, "verified")
    target = {
        "snapshot_type": "dashboard_registry", "schema": 1,
        "resource_id": "dashboard-one", "exists": True, "dashboard": row,
    }
    with patch("custom_components.phoenix_mcp.tools.lovelace.async_ws_command", AsyncMock(side_effect=ws)), patch(
        "custom_components.phoenix_mcp.tools.recovery.async_ws_command", AsyncMock(side_effect=ws),
    ):
        result, outcome, _ = await _execute_restore_configuration({
            "recovery_id": rid, "side": "before",
            "snapshot_digest": content_hash(snapshot),
            "target_fingerprint": content_hash(target),
        }, access_key, hass, runtime)

    body = json.loads(result["content"][0]["text"])
    assert outcome == "allowed", body
    assert body["status"] == "verified"
    assert rows[0]["title"] == "Before"
    assert runtime.config_recovery.records()[0]["operation"] == "dashboard_registry_restore"


@pytest.mark.parametrize(("error", "phase", "uncertain"), [
    (WsDispatchError("timed out after dispatch"), "unknown", True),
    (WsCommandNotDispatchedError("not loaded"), "not_applied", False),
], ids=["lost", "never_ran"])
async def test_an_agent_dashboard_registry_restore_closes_by_what_is_known(hass, error, phase, uncertain):
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.tools.recovery import _execute_restore_configuration

    access_key = AccessKeyRecord(
        id=uuid.uuid4().hex, name="dashboard-agent", access_key_hash="x", created_at=utcnow(), created_by="test",
        permissions=PermissionTree(), cap_lovelace_write="allow",
    )
    row = {"id": "dash-1", "url_path": "dashboard-one", "title": "Current"}

    async def ws(_hass, command, payload=None):
        if command == "lovelace/dashboards/list":
            return [dict(row)]
        raise error

    snapshot = {"snapshot_type": "dashboard_registry", "schema": 1, "resource_id": "dashboard-one", "exists": True,
                "dashboard": {"id": "dash-1", "url_path": "dashboard-one", "title": "Before"}}
    target = {"snapshot_type": "dashboard_registry", "schema": 1, "resource_id": "dashboard-one", "exists": True,
              "dashboard": row}
    runtime = data()
    rid = await runtime.config_recovery.begin("dashboard_registry:dashboard-one", "edit_dashboard", access_key.id, snapshot)
    await runtime.config_recovery.mark(rid, "verified")
    with patch("custom_components.phoenix_mcp.tools.lovelace.async_ws_command", AsyncMock(side_effect=ws)), patch(
        "custom_components.phoenix_mcp.tools.recovery.async_ws_command", AsyncMock(side_effect=ws),
    ):
        result, outcome, _ = await _execute_restore_configuration({
            "recovery_id": rid, "side": "before", "snapshot_digest": content_hash(snapshot),
            "target_fingerprint": content_hash(target),
        }, access_key, hass, runtime)
    assert outcome == "invalid_request" and isinstance(result, UncertainOutcome) is uncertain, result
    assert runtime.config_recovery.records()[0]["phase"] == phase


async def test_real_template_collision_never_creates(hass):
    entry = await create_template(hass)
    snapshot = template_snapshot(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    hass.states.async_set(snapshot["entities"][0]["entity_id"], "occupied")
    result, outcome, _ = await restore_template(snapshot, _restore_access_key("admin"), hass, data())
    assert outcome == "invalid_request"
    assert "occupied" in result["content"][0]["text"]
    assert not hass.config_entries.async_entries("template")


async def test_real_template_settings_and_deleted_restore_from_history(hass):
    from custom_components.phoenix_mcp.tools.integrations import _execute_remove_integration
    from custom_components.phoenix_mcp.tools.restore import async_restore_version
    from custom_components.phoenix_mcp.tools.helper import _execute_set_config_entry_options
    entry = await create_template(hass)
    runtime = data()
    access_key = _restore_access_key("admin")
    result, outcome, _ = await _execute_set_config_entry_options(
        {"entry_id": entry.entry_id, "settings": {"state": "{{ 8 }}"}}, access_key, hass, runtime)
    assert outcome == "allowed", result
    assert entry.options["state"] == "{{ 8 }}"
    assert runtime.config_recovery.records()[0]["before"]["options"]["state"] == "{{ 7 }}"
    await hass.async_block_till_done()
    result, outcome, _ = await _execute_remove_integration({"entry_id": entry.entry_id}, access_key, hass, runtime)
    assert outcome == "allowed", result
    await hass.async_block_till_done()
    version = runtime.versions.list_for("config_entry", entry.entry_id)[0]
    assert version.before["snapshot_type"] == "template_helper"
    result, outcome, _ = await async_restore_version(version, "admin", hass, runtime)
    assert outcome == "allowed", result


@pytest.mark.parametrize("domain", ["template", "group"])
async def test_the_review_of_a_removal_says_whether_changes_can_restore_it(hass, domain):
    from custom_components.phoenix_mcp.tools.integrations import _build_diff_remove_integration

    entry = await create_template(hass) if domain == "template" else MockConfigEntry(domain=domain, title="Group")
    if domain != "template":
        entry.add_to_hass(hass)
    runtime = PhoenixData(store=await AccessKeyStore.async_create(hass), rate_limiter=MagicMock(), audit=MagicMock())
    diff = await _build_diff_remove_integration({"entry_id": entry.entry_id}, _restore_access_key("admin"), hass, runtime)
    assert ("Changes can restore the helper" in diff["preview"]["warning"]) is (domain == "template")
    assert ("can't restore" in diff["preview"]["warning"]) is (domain != "template")


async def test_invalid_template_settings_do_not_create_recovery_barrier(hass):
    """A field rejected by the real options schema cannot block the next edit."""
    from custom_components.phoenix_mcp.tools.helper import _execute_set_config_entry_options

    entry = await create_template(hass)
    runtime = data()
    access_key = _restore_access_key("admin")
    result, outcome, _ = await _execute_set_config_entry_options(
        {"entry_id": entry.entry_id, "settings": {"name": "Rejected rename"}},
        access_key, hass, runtime,
    )
    assert outcome == "invalid_request"
    assert "rejected" in result["content"][0]["text"]
    assert runtime.config_recovery.records() == []
    assert entry.options["state"] == "{{ 7 }}"
    result, outcome, _ = await _execute_set_config_entry_options(
        {"entry_id": entry.entry_id, "settings": {"state": "{{ 8 }}"}},
        access_key, hass, runtime,
    )
    assert outcome == "allowed", result
    assert entry.options["state"] == "{{ 8 }}"


async def test_numeric_version_is_not_a_helper_entity_reference(hass):
    """Update version strings coexist with recursively scoped entity targets."""
    from custom_components.phoenix_mcp.tools.helper import _entities_in_options

    assert _entities_in_options({
        "installed_version": "1.0", "latest_version": "2.0",
        "install": [{"target": {"entity_id": "update.firmware"}}],
    }, er.async_get(hass)) == {"update.firmware"}


async def test_template_storage_failure_prevents_removal(hass):
    from custom_components.phoenix_mcp.tools.integrations import _execute_remove_integration
    entry = await create_template(hass)
    runtime = data()
    runtime.config_recovery = ConfigurationRecovery(MagicMock(async_save=AsyncMock(side_effect=OSError)))
    result, outcome, _ = await _execute_remove_integration({"entry_id": entry.entry_id}, _restore_access_key("admin"), hass, runtime)
    assert outcome == "invalid_request"
    assert hass.config_entries.async_get_entry(entry.entry_id) is entry


async def test_template_identity_changes_during_safety_save_refuse(hass):
    from custom_components.phoenix_mcp.tools.integrations import _execute_remove_integration
    entry = await create_template(hass)
    runtime = data()
    async def change(_):
        hass.config_entries.async_update_entry(entry, title="Changed elsewhere")
    runtime.config_recovery = ConfigurationRecovery(MagicMock(async_save=AsyncMock(side_effect=change)))
    result, outcome, _ = await _execute_remove_integration({"entry_id": entry.entry_id}, _restore_access_key("admin"), hass, runtime)
    assert outcome == "invalid_request"
    assert hass.config_entries.async_get_entry(entry.entry_id) is entry
    assert runtime.config_recovery.records()[0]["phase"] == "not_applied"


async def test_restart_lost_response_is_not_replayed_and_fresh_runtime_is_distinct(hass):
    from custom_components.phoenix_mcp.tools.system import _execute_restart_ha, _tool_get_config
    runtime = data()
    access_key = _restore_access_key("admin")
    restarts = []

    async def lost_response(call):
        """A restart whose response never comes back to the caller."""
        restarts.append(call)
        raise asyncio.TimeoutError

    hass.services.async_register("homeassistant", "restart", lost_response)
    result, outcome, _ = await _execute_restart_ha({}, access_key, hass, runtime)
    assert outcome == "allowed"
    receipt = json.loads(result["content"][0]["text"])
    assert receipt["retry_safe"] is False
    _, outcome, _ = await _execute_restart_ha({}, access_key, hass, runtime)
    assert outcome == "invalid_request"
    assert len(restarts) == 1
    observed, _, _ = await _tool_get_config({}, access_key, hass)
    assert json.loads(observed["content"][0]["text"])["runtime_identity"] == receipt["runtime_identity"]
    # A restarted Home Assistant starts with empty hass.data, so the runtime identity is minted anew.
    hass.data.pop("phoenix_mcp_runtime_identity")
    observed, _, _ = await _tool_get_config({}, access_key, hass)
    assert json.loads(observed["content"][0]["text"])["runtime_identity"] != receipt["runtime_identity"]
    assert runtime.config_recovery.records()[0]["phase"] == "dispatching"


async def test_restore_existing_template_reproduces_optional_fields_and_custom_name(hass):
    from custom_components.phoenix_mcp.tools.helper import _execute_set_config_entry_options
    entry = await create_template(hass)
    snapshot = template_snapshot(hass, entry)
    runtime = data()
    access_key = _restore_access_key("admin")
    result, outcome, _ = await _execute_set_config_entry_options({"entry_id": entry.entry_id,
        "settings": {"state": "{{ 9 }}", "unit_of_measurement": "m"}}, access_key, hass, runtime)
    assert outcome == "allowed", result
    await hass.async_block_till_done()
    entity_id = snapshot["entities"][0]["entity_id"]
    er.async_get(hass).async_update_entity(entity_id, name="Changed")
    result, outcome, _ = await restore_template(snapshot, access_key, hass, runtime)
    assert outcome == "allowed", result
    assert dict(entry.options) == snapshot["options"]
    assert er.async_get(hass).async_get(entity_id).name is None
    assert runtime.config_recovery.records()[0]["source"] == snapshot


@pytest.mark.parametrize("change", ["legacy", "version", "unknown_field"])
async def test_incompatible_snapshot_refuses_before_creation(hass, change):
    entry = await create_template(hass)
    snapshot = template_snapshot(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    if change == "legacy":
        del snapshot["entities"]
    elif change == "version":
        snapshot["version"] = 999
    else:
        snapshot["options"]["unsupported"] = "x"
    result, outcome, _ = await restore_template(snapshot, _restore_access_key("admin"), hass, data())
    assert outcome == "invalid_request", result
    assert not hass.config_entries.async_entries("template")
    assert not hass.config_entries.flow.async_progress()


async def test_recreation_partial_keeps_replacement_and_source(hass):
    entry = await create_template(hass)
    snapshot = template_snapshot(hass, entry)
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    original = registry.async_update_entity
    def fail_name(entity_id, **kwargs):
        if "new_entity_id" in kwargs:
            raise RuntimeError("injected registry failure")
        return original(entity_id, **kwargs)
    runtime = data()
    with patch.object(registry, "async_update_entity", side_effect=fail_name):  # Core cannot: restore refuses an occupied identity before creating, so Core never fails this rename
        result, outcome, _ = await restore_template(snapshot, _restore_access_key("admin"), hass, runtime)
    assert outcome == "invalid_request"
    body = json.loads(result["content"][0]["text"])
    assert body["status"] == "partial"
    assert hass.config_entries.async_get_entry(body["replacement_entry_id"]) is not None
    assert runtime.config_recovery.records()[0]["source"] == snapshot
    assert runtime.config_recovery.records()[0]["phase"] == "partial"


async def test_completed_artifacts_rotate_automatically_at_capacity(monkeypatch):
    from custom_components.phoenix_mcp import config_recovery
    from custom_components.phoenix_mcp.version_store import VersionStore
    monkeypatch.setattr(config_recovery, "CONFIG_RECOVERY_MAX_RECORDS", 1)
    recovery = ConfigurationRecovery()
    rid = await recovery.begin("helper:x", "delete", "t", {"name": "only copy"})
    await recovery.mark(rid, "verified")
    recovery.leave(rid)
    versions = VersionStore()
    for _ in range(30):
        await versions.record(resource_type="helper", resource_id="x", action="edit", before={}, after={})
    assert recovery.get(rid)["before"] == {"name": "only copy"}
    next_id = await recovery.begin("helper:y", "delete", "t", {})
    assert recovery.get(rid) is None
    with pytest.raises(ConfigurationRecoveryError):
        await recovery.begin("helper:z", "delete", "t", {})
    assert recovery.get(next_id) is not None


async def test_private_atomic_store_uses_real_filesystem(hass, tmp_path):
    from homeassistant.helpers.storage import Store
    from tests.ha_storage import real_storage, write_prepared
    with real_storage():
        store = Store(hass, 1, "recovery-atomic-test", private=True, atomic_writes=True)
    # Bypass the suite's mocked HA disk-write boundary, not the implementation.
    await hass.async_add_executor_job(write_prepared, store, "w", '{"data":{"records":{}}}')
    path = tmp_path / ".storage" / "recovery-atomic-test"
    assert json.loads(path.read_text())["data"]["records"] == {}
    assert path.stat().st_mode & 0o777 == 0o600
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    old = path.read_bytes()
    with patch("homeassistant.util.file.AtomicWriter.commit", autospec=True, side_effect=OSError):  # Core cannot: a disk failure at the atomic rename; the filesystem gives none on demand
        with pytest.raises(WriteError):
            await hass.async_add_executor_job(write_prepared, store, "w", '{"changed":true}')
    assert path.read_bytes() == old


async def test_admin_recovery_requires_ha_admin_and_keeps_active_records(hass):
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    from custom_components.phoenix_mcp.admin.changes import (
        PhoenixAdminConfigurationRecoveryView, PhoenixAdminConfigurationRecoveryRecordView,
    )
    from custom_components.phoenix_mcp.const import DOMAIN
    runtime = data()
    hass.data[DOMAIN] = runtime
    rid = await runtime.config_recovery.begin("helper:test", "delete", "t", {"name": "safe"})
    user = MagicMock(is_admin=False, id="admin")
    values = {KEY_HASS_USER: user, KEY_AUTHENTICATED: True, "phoenix_mcp_rid": "request"}
    request = MagicMock()
    request.get.side_effect = lambda k, default=None: values.get(k, default)
    request.__getitem__.side_effect = values.__getitem__
    view = PhoenixAdminConfigurationRecoveryView()
    view.hass = hass
    assert (await view.get(request)).status == 403
    user.is_admin = True
    response = await view.get(request)
    assert response.status == 200
    assert json.loads(response.body)["records"][0]["id"] == rid
    action_view = PhoenixAdminConfigurationRecoveryRecordView()
    action_view.hass = hass
    with patch("custom_components.phoenix_mcp.admin.changes._read_body", new=AsyncMock(return_value={"action": "reviewed"})):
        assert (await action_view.post(request, recovery_id=rid)).status == 409
    runtime.config_recovery.leave(rid)
    with patch("custom_components.phoenix_mcp.admin.changes._read_body", new=AsyncMock(return_value={"action": "reviewed"})):
        assert (await action_view.post(request, recovery_id=rid)).status == 200
    assert runtime.config_recovery.get(rid)["reviewed_by"] == "admin"


async def test_an_admin_recovery_action_records_its_action_and_record(hass, hass_admin_user):
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    from custom_components.phoenix_mcp.admin.changes import PhoenixAdminConfigurationRecoveryRecordView
    from custom_components.phoenix_mcp.audit import AuditLog
    from custom_components.phoenix_mcp.const import DOMAIN
    runtime = data()
    runtime.audit = AuditLog()
    hass.data[DOMAIN] = runtime
    rid = await runtime.config_recovery.begin("helper:test", "delete", "t", {"name": "safe"})
    runtime.config_recovery.leave(rid)
    values = {KEY_HASS_USER: hass_admin_user, KEY_AUTHENTICATED: True, "phoenix_mcp_rid": "request"}
    request = MagicMock()
    request.get.side_effect = lambda k, default=None: values.get(k, default)
    request.__getitem__.side_effect = values.__getitem__
    view = PhoenixAdminConfigurationRecoveryRecordView()
    view.hass = hass
    # A record is reviewed before it can be deleted.
    for action in ("reviewed", "delete"):
        with patch("custom_components.phoenix_mcp.admin.changes._read_body", new=AsyncMock(return_value={"action": action})):
            assert (await view.post(request, recovery_id=rid)).status == 200
        assert json.loads(runtime.audit.query(limit=1)[0].payload) == {"action": action, "target": {"id": rid}, "side": None}

@pytest.mark.parametrize(("active", "key"), [
    (True, "adminError.recoveryOperationActive"),
    (False, "adminError.recoveryReviewBeforeRestoring"),
])
async def test_admin_restore_refusal_names_active_or_unreviewed_record(hass, hass_admin_user, active, key):
    """Restore of a still-active record answers recoveryOperationActive; an inactive unreviewed one, recoveryReviewBeforeRestoring."""
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
    from custom_components.phoenix_mcp.admin.changes import PhoenixAdminConfigurationRecoveryRecordView
    from custom_components.phoenix_mcp.const import DOMAIN
    runtime = data()
    hass.data[DOMAIN] = runtime
    rid = await runtime.config_recovery.begin("helper:test", "delete", "t", {"name": "safe"})
    if active:
        # Verified but still running: activity alone blocks the restore.
        await runtime.config_recovery.mark(rid, "verified")
    else:
        runtime.config_recovery.leave(rid)
    values = {KEY_HASS_USER: hass_admin_user, KEY_AUTHENTICATED: True, "phoenix_mcp_rid": "request"}
    request = MagicMock()
    request.get.side_effect = lambda k, default=None: values.get(k, default)
    request.__getitem__.side_effect = values.__getitem__
    view = PhoenixAdminConfigurationRecoveryRecordView()
    view.hass = hass
    with patch("custom_components.phoenix_mcp.admin.changes._read_body",
               new=AsyncMock(return_value={"action": "restore", "side": "before"})), \
         patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", new=AsyncMock()) as restore:
        response = await view.post(request, recovery_id=rid)
    assert response.status == 409
    assert json.loads(response.text)["message_key"] == key
    restore.assert_not_awaited()
    assert [r["active"] for r in runtime.config_recovery.records() if r["id"] == rid] == [active]


@pytest.mark.parametrize("change_on_call", [1, 2])
async def test_template_change_during_form_preparation_never_submits(hass, change_on_call):
    from custom_components.phoenix_mcp.tools import helper
    entry = await create_template(hass)
    runtime = data()
    original = helper._init_settings_flow
    calls = 0

    async def changed(*args):
        nonlocal calls
        calls += 1
        form = await original(*args)
        if calls == change_on_call:
            hass.config_entries.async_update_entry(entry, title="Changed externally")
        return form

    with patch.object(helper, "_init_settings_flow", side_effect=changed), patch.object(
        helper, "_configure_settings_flow", new=AsyncMock()
    ) as submit:
        result = await helper._execute_set_config_entry_options(
            {"entry_id": entry.entry_id, "settings": {"state": "{{ 99 }}"}},
            _restore_access_key("admin"), hass, runtime,
        )
    assert result[0]["isError"]
    submit.assert_not_awaited()
    assert entry.options["state"] == "{{ 7 }}"
    if change_on_call == 1:
        assert runtime.config_recovery.records() == []
    else:
        assert runtime.config_recovery.records()[0]["before"]["title"] == "Recover me"


async def test_recovery_scans_run_outside_event_loop_and_preserve_owned_copies(hass):
    import threading
    from custom_components.phoenix_mcp.config_recovery import safe_snapshot

    loop_thread = threading.get_ident()
    scans = []

    def scan(value):
        assert threading.get_ident() != loop_thread
        scans.append(value)
        return safe_snapshot(value)

    store = MagicMock(async_save=AsyncMock())
    recovery = ConfigurationRecovery(store, hass=hass)
    before = {"content": "harmless file content\n" * 24000}
    with patch("custom_components.phoenix_mcp.config_recovery.safe_snapshot", new=scan):
        rid = await recovery.begin("r", "edit", "t", before, expected=before)
        await recovery.mark(rid, "dispatching", details={"state": "ready"})
        source = {"content": "observed"}
        await recovery.set_source(rid, source)
        await recovery.update(rid, observations={"state": "verified"})
        store.async_load = AsyncMock(return_value=store.async_save.call_args.args[0])
        restored = ConfigurationRecovery(store, hass=hass)
        await restored.async_load()
    assert len(scans) == 9
    before["content"] = "changed"
    source["content"] = "changed"
    assert restored.get(rid)["before"]["content"].startswith("harmless file content")
    assert restored.get(rid)["source"]["content"] == "observed"
    assert restored.get(rid)["observations"] == {"state": "verified"}


def test_recovery_refusals_name_their_own_operator_text():
    """Each refusal an administrator can act on maps to its own translated message.

    The text is matched exactly, so a reworded refusal would drop out of the map
    and fall back to the general message: every mapped sentence must still be
    the message of a ConfigurationRecoveryError some module raises.
    """
    import ast
    from pathlib import Path

    from custom_components.phoenix_mcp import config_recovery

    root = Path(config_recovery.__file__).parent
    raised = set()
    for path in [*root.glob("*.py"), *root.glob("admin/*.py"), *root.glob("routing/*.py"), *root.glob("tools/*.py")]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "ConfigurationRecoveryError" and node.args
                    and isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str)):
                raised.add(node.args[0].value)
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id == "ConfigurationRecoveryError" and node.args
                    and isinstance(node.args[0], ast.Name) and node.args[0].id == "SNAPSHOT_UNSAFE_MESSAGE"):
                raised.add(config_recovery.SNAPSHOT_UNSAFE_MESSAGE)
    assert raised, "no ConfigurationRecoveryError messages were found"
    for message, key in config_recovery._OPERATOR_KEYS.items():
        assert message in raised, message
        assert config_recovery.recovery_error_key(message) == key
    assert config_recovery.recovery_error_key("Unsupported Template creation form.") == "recoveryBlocked"


def test_template_refusal_reaches_the_panel_without_its_json():
    """A Template refusal that applied nothing is shown as its sentence, never the agent's JSON object."""
    from custom_components.phoenix_mcp.admin.changes import _recovery_refusal

    detail = json.dumps({"error": "Template references are outside current write authority.",
                         "recovery_id": "r1", "replacement_entry_id": None,
                         "status": "not_applied", "retry_safe": False})
    assert _recovery_refusal(detail) == "Template references are outside current write authority."
    assert _recovery_refusal("This version is too large to restore inline.") is None
    assert _recovery_refusal(json.dumps({"status": "partial"})) is None


async def test_an_administrator_restores_a_layout_that_a_write_was_allowed_to_save(hass, hass_admin_user):
    """A card option whose name looks like a credential does not stop a dashboard version from coming back."""
    from homeassistant.setup import async_setup_component
    from custom_components.phoenix_mcp.tools.lovelace import _execute_set_dashboard_config
    from custom_components.phoenix_mcp.tools.restore import async_restore_version
    from custom_components.phoenix_mcp.version_store import VersionStore
    from custom_components.phoenix_mcp.ws_dispatch import async_get_lovelace_config, async_save_lovelace_config

    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    await async_save_lovelace_config(hass, None, {"views": [{"title": "V", "cards": []}]})
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())
    key = AccessKeyRecord(id="k", name="k", access_key_hash="x", created_at=utcnow(), created_by="u",
                          permissions=PermissionTree(), cap_lovelace_write="allow")
    first = {"views": [{"title": "V", "cards": [{"type": "markdown", "content": "usage", "show_token_count": True}]}]}
    for config in (first, {"views": [{"title": "V", "cards": []}]}):
        saved = await _execute_set_dashboard_config({"config": config}, key, hass, data)
        assert saved[1] == "allowed", saved
    oldest = data.versions.list_recent()[-1]
    result, outcome, _ = await async_restore_version(oldest, "admin", hass, data, "after")
    assert outcome == "allowed", result["content"][0]["text"]
    assert await async_get_lovelace_config(hass, None) == first
