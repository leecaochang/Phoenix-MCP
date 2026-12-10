"""Released credential schemas preserve authority and history during normalization."""

from copy import deepcopy
from datetime import timedelta
import hashlib
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_schema import normalize_access_key_fields
from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
from custom_components.phoenix_mcp.agent_recovery import AgentRecovery, RecoveryRequired
from custom_components.phoenix_mcp.approvals import PendingApproval, async_cancel_approvals_for_access_key, REASON_REVOKED
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery, ConfigurationRecoveryError
from custom_components.phoenix_mcp.const import (
    APPROVAL_REASON_FORMAT_INCOMPATIBLE, STORAGE_KEY, STORAGE_VERSION, AUDIT_STORAGE_VERSION, VERSION_STORAGE_VERSION,
)
from custom_components.phoenix_mcp.oauth_grants import OAuthGrant, OAuthGrantStore
from custom_components.phoenix_mcp.version_store import VersionStore


async def test_v4_upgrade_preserves_secret_bindings_scope_and_pending_authority(hass, hass_storage):
    stamp = utcnow().isoformat()
    secret = 'phx_' + 'a' * 64
    digest = hashlib.sha256(secret.encode()).hexdigest()
    permission = {"entities": {"light.fixture": {"state": "GREEN", "hint": "Existing scope"}}}
    old_key = {"id": "existing", "name": "Existing", "token_hash": digest,
               "created_at": stamp, "created_by": "owner", "cap_physical_control": "confirm",
               "permissions": permission, "settings_version": 17}
    approval = {"id": "pending", "token_id": "existing", "token_name": "Existing",
                "tool_name": "call_service", "cap_name": "cap_physical_control", "status": "pending",
                "created_at": stamp, "expires_at": (utcnow() + timedelta(hours=1)).isoformat(),
                "household_request": True, "ha_user_id": "household-owner",
                "args": {"service_data": {"token_name": "authored-content"}}}
    archived = {**old_key, "id": "retired", "revoked": True, "revoked_at": stamp}
    hass_storage[STORAGE_KEY] = {"version": 4, "minor_version": 1, "key": STORAGE_KEY, "data": {
        "version": 4, "tokens": [old_key], "archived_tokens": [archived],
        "settings": {"assist_bound_token_id": "existing", "voice_agent_token_id": "existing",
                     "ai_task_token_id": "existing", "token_presets_enabled": True},
        "pending_approvals": [approval, {**approval, "id": "executing", "execution_started_at": stamp}],
    }}
    store = await AccessKeyStore.async_create(hass)
    key = store.get_access_key_by_hash(digest)
    assert key.id == "existing" and key.settings_version == 17
    assert key.cap_physical_control == "confirm"
    assert key.permissions.to_dict()["entities"] == permission["entities"]
    assert [(record.id, record.access_key_hash) for record in store.list_archived()] == [("retired", digest)]
    settings = store.get_settings()
    assert settings.assist_bound_access_key_id == settings.voice_agent_access_key_id == settings.ai_task_access_key_id == key.id
    assert settings.access_key_presets_enabled
    pending, executing = store.get_pending_approvals()
    assert pending["status"] == "pending" and pending["ha_user_id"] == "household-owner"
    assert pending["args"] == approval["args"]
    assert executing["execution_started_at"] == stamp
    saved = hass_storage[STORAGE_KEY]
    assert saved["version"] == STORAGE_VERSION
    assert "tokens" not in saved["data"] and "archived_tokens" not in saved["data"]
    assert saved["data"]["access_keys"][0]["access_key_hash"] == digest
    assert "token_hash" not in saved["data"]["access_keys"][0]
    # Retiring the same key still closes its review; an execution claim retains uncertainty.
    async with store.async_lock:
        closed = await async_cancel_approvals_for_access_key(store, key.id, REASON_REVOKED)
    assert {r.id: r.closure_reason for r in closed} == {
        "pending": "access_key_revoked", "executing": "execution_interrupted"}
    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_access_key_by_hash(digest).id == key.id
    assert reloaded.get_pending_approvals()[0]["args"] == approval["args"]


async def test_a_stored_closure_reason_moves_to_its_new_field_on_load(hass, hass_storage):
    stamp = utcnow().isoformat()
    closed = {"id": "closed", "access_key_id": "key", "tool_name": "set_entity", "cap_name": "cap_registry_write",
              "status": "failed", "created_at": stamp, "expires_at": stamp, "resolved_at": stamp, "args": {},
              "rejected_reason": "execution_failed"}
    hass_storage[STORAGE_KEY] = {"version": 5, "minor_version": 1, "key": STORAGE_KEY, "data": {
        "version": 5, "access_keys": [], "archived_access_keys": [], "settings": {},
        "pending_approvals": [closed, {**closed, "id": "expired", "rejected_reason": "token_expired"}],
    }}
    store = await AccessKeyStore.async_create(hass)
    assert [row["closure_reason"] for row in store.get_pending_approvals()] == ["execution_failed", "access_key_expired"]
    assert PendingApproval.from_dict(store.get_pending_approvals()[0]).closure_reason == "execution_failed"
    await store.async_save()
    await hass.async_block_till_done()
    saved = hass_storage[STORAGE_KEY]
    assert saved["version"] == STORAGE_VERSION == 6
    assert all("rejected_reason" not in row for row in saved["data"]["pending_approvals"])


async def test_an_older_store_cancels_its_unstarted_approval_under_the_new_field(hass, hass_storage):
    stamp = utcnow().isoformat()
    pending = {"id": "pending", "access_key_id": "key", "tool_name": "set_entity", "cap_name": "cap_registry_write",
               "status": "pending", "created_at": stamp, "expires_at": stamp, "args": {}}
    hass_storage[STORAGE_KEY] = {"version": 3, "minor_version": 1, "key": STORAGE_KEY, "data": {
        "version": 3, "tokens": [], "archived_tokens": [], "settings": {}, "pending_approvals": [pending],
    }}
    store = await AccessKeyStore.async_create(hass)
    row = store.get_pending_approvals()[0]
    assert row["status"] == "cancelled" and row["closure_reason"] == APPROVAL_REASON_FORMAT_INCOMPATIBLE


async def test_released_audit_and_version_attribution_survives_load_and_save():
    stamp = utcnow().isoformat()
    old_audit = {"request_id": "request", "timestamp": stamp, "token_id": "admin",
                 "token_name": "admin:owner", "originating_token_id": "existing", "ha_user_id": "owner",
                 "method": "version/restore", "resource": "version:fixture", "outcome": "allowed", "client_ip": ""}
    disk = MagicMock(async_load=AsyncMock(return_value={"version": AUDIT_STORAGE_VERSION, "entries": [old_audit]}), async_save=AsyncMock())
    audit = AuditLog(store=disk)
    await audit.async_load()
    row = audit.query(access_key_id="admin")[0].to_dict()
    assert row["access_key_name"] == "admin:owner" and row["originating_access_key_id"] == "existing"
    assert "token_id" not in row
    await audit.async_save()
    assert disk.async_save.call_args.args[0]["entries"][0] == row
    authored = {"token_name": "authored-content"}
    old_version = {"id": "version", "resource_type": "automation", "resource_id": "fixture", "action": "edit",
                   "token_id": "existing", "token_name": "Historical name", "before": authored, "after": {}, "timestamp": stamp}
    disk.async_load.return_value = {"version": VERSION_STORAGE_VERSION, "versions": [old_version]}
    versions = VersionStore(disk)
    await versions.async_load()
    version = versions.get("version")
    assert version.access_key_id == "existing" and version.access_key_name == "Historical name"
    assert version.before == authored
    await versions.async_save()
    assert "token_name" not in disk.async_save.call_args.args[0]["versions"][0]


async def test_released_recovery_records_keep_both_write_barriers():
    stamp = utcnow().isoformat()
    disk = MagicMock(async_load=AsyncMock(return_value={"records": {
        "request": {"token_id": "existing", "tool": "call_service", "started_at": stamp}
    }}), async_save=AsyncMock())
    recovery = AgentRecovery(disk)
    await recovery.async_load()
    assert recovery.blocks("existing") and not recovery.blocks("different")
    with pytest.raises(RecoveryRequired):
        await recovery.begin("existing", "call_service", "duplicate")
    await recovery.begin("different", "call_service", "other")
    assert disk.async_save.call_args.args[0]["records"]["request"]["access_key_id"] == "existing"
    before = {"alias": "Existing config"}
    old = {"id": "config", "token_id": "existing", "resource": "automation:fixture", "operation": "edit",
           "phase": "unknown", "created_at": stamp, "before": before, "source": None, "expected": None}
    disk.async_load.return_value = {"records": {"config": deepcopy(old)}}
    configuration = ConfigurationRecovery(disk)
    await configuration.async_load()
    assert configuration.get("config")["access_key_id"] == "existing"
    assert configuration.get("config")["before"] == before
    with pytest.raises(ConfigurationRecoveryError):
        await configuration.begin("automation:fixture", "edit", "existing", {})
    await configuration.update("config", approval_id="review")
    saved = disk.async_save.call_args.args[0]["records"]["config"]
    assert saved["access_key_id"] == "existing" and "token_id" not in saved


def test_canonical_fields_win_and_normalization_does_not_traverse_authored_payloads():
    args = {"token_id": "authored", "token_name": "authored-name"}
    old = {"token_id": "old", "access_key_id": "current", "rejected_reason": "token_expired", "args": args}
    row = normalize_access_key_fields(old)
    assert row == {"access_key_id": "current", "closure_reason": "access_key_expired", "args": args}
    assert old["token_id"] == "old" and old["rejected_reason"] == "token_expired"


@pytest.mark.parametrize('tool,preview', [
    ('set_entity', {'phoenix_configuration': [{'kind': 'token_permission', 'token_id': 'existing'}]}),
    ('delete_entity', {'phoenix_configuration': [{'kind': 'token_permission', 'token_id': 'existing'}]}),
    ('remove_device', {'device_permission_references': [{'kind': 'token_permission', 'token_id': 'existing'}]}),
    ('remove_integration', {'permission_references': {
        'entities': [{'kind': 'token_permission', 'token_id': 'existing'}],
        'devices': [{'kind': 'token_permission', 'token_id': 'existing'}]}}),
])
async def test_saved_permission_previews_convert_only_owned_paths(hass, hass_storage, tool, preview):
    authored = {'kind': 'token_permission', 'token_id': 'authored', 'token_version': 99}
    old = {'id': 'review', 'tool_name': tool, 'args': deepcopy(authored),
           'diff': {'kind': 'system_action', 'preview': {**preview, 'configuration': deepcopy(authored)}}}
    original = deepcopy(old)
    hass_storage[STORAGE_KEY] = {'version': STORAGE_VERSION, 'minor_version': 1, 'key': STORAGE_KEY,
                                'data': {'pending_approvals': [old]}}
    store = await AccessKeyStore.async_create(hass)
    row = store.get_pending_approvals()[0]
    assert row['args'] == authored and row['diff']['preview']['configuration'] == authored
    owned = {key: value for key, value in row['diff']['preview'].items() if key != 'configuration'}
    assert 'token_permission' not in str(owned) and 'token_id' not in str(owned)
    assert 'access_key_permission' in str(owned) and 'existing' in str(owned)
    assert old == original
    assert hass_storage[STORAGE_KEY]['data']['pending_approvals'][0] == row
    reloaded = await AccessKeyStore.async_create(hass)
    assert reloaded.get_pending_approvals()[0] == row


@pytest.mark.parametrize('tool', ['call_service', 'call_service_rule_approved'])
async def test_saved_command_proof_conversion_keeps_original_authority(hass, hass_storage, tool):
    from custom_components.phoenix_mcp.routing.routing_tables import COMMAND_ROUTING_PLAN_KEY

    proof = {'token_id': 'existing', 'token_version': 17, 'settings': 'original-settings-digest',
             'fingerprints': {'light.fixture': 'original-target-digest'},
             'proposal': {'intent': 'HassTurnOn', 'entity_ids': ['light.fixture']}}
    authored = {'token_version': 99, 'kind': 'token_permission'}
    old = {'id': 'review', 'tool_name': tool,
           'args': {COMMAND_ROUTING_PLAN_KEY: proof, 'service_data': authored},
           'execution_started_at': 'original-execution-marker'}
    unrelated = {**deepcopy(old), 'id': 'authored', 'tool_name': 'edit_automation'}
    hass_storage[STORAGE_KEY] = {'version': STORAGE_VERSION, 'minor_version': 1, 'key': STORAGE_KEY,
                                'data': {'pending_approvals': [deepcopy(old), unrelated]}}
    store = await AccessKeyStore.async_create(hass)
    row, unmodified = store.get_pending_approvals()
    assert row['args'][COMMAND_ROUTING_PLAN_KEY] == {
        **{key: value for key, value in proof.items() if key not in ('token_id', 'token_version')},
        'access_key_id': 'existing', 'access_key_version': 17}
    assert row['args']['service_data'] == authored
    assert row['execution_started_at'] == old['execution_started_at']
    assert unmodified == unrelated
    saved = hass_storage[STORAGE_KEY]['data']['pending_approvals'][0]
    assert saved == row
    # Canonical values, including an invalid one, must never acquire legacy authority.
    saved['args'][COMMAND_ROUTING_PLAN_KEY].update(token_version=17, access_key_version=None)
    await store.async_load()
    assert store.get_pending_approvals()[0]['args'][COMMAND_ROUTING_PLAN_KEY]['access_key_version'] is None


def test_an_approval_saved_under_the_old_safety_layer_runs_as_a_guardrail_approval():
    """A pending approval from before the upgrade keeps an executor, which checks the guardrails again."""
    from custom_components.phoenix_mcp.access_key_schema import normalize_access_key_root
    from custom_components.phoenix_mcp.const import RULE_APPROVED_EXECUTOR

    from custom_components.phoenix_mcp.const import RULE_CONFIRM_CAP

    raw = {"pending_approvals": [{"id": "a1", "tool_name": "call_service_mesa_approved", "cap_name": "mesa_control_mode",
                                  "args": {"domain": "light", "service": "turn_on"}}]}
    result, changed = normalize_access_key_root(raw)
    assert changed
    assert result["pending_approvals"][0]["tool_name"] == RULE_APPROVED_EXECUTOR
    # The approve path skips the capability recheck only for the guardrail sentinel.
    assert result["pending_approvals"][0]["cap_name"] == RULE_CONFIRM_CAP
    assert raw["pending_approvals"][0]["tool_name"] == "call_service_mesa_approved"


@pytest.mark.parametrize("damaged", [None, 123, ["x"], "é" * 64])
async def test_a_key_with_a_damaged_hash_matches_nothing_and_breaks_no_lookup(hass, hass_storage, damaged):
    good = "a" * 64

    def row(key_id, key_hash):
        return {"id": key_id, "name": f"key_{key_id}", "access_key_hash": key_hash, "created_by": "u",
                "created_at": "2026-01-01T00:00:00+00:00", "expires_at": None}

    hass_storage[STORAGE_KEY] = {"version": STORAGE_VERSION, "minor_version": 1, "key": STORAGE_KEY, "data": {
        "access_keys": [row("bad", damaged), row("good", good)], "archived_access_keys": [], "settings": {},
        "pending_approvals": [], "entity_hints": {}}}
    store = await AccessKeyStore.async_create(hass)
    assert store.get_access_key_by_hash("0" * 64) is None
    found = store.get_access_key_by_hash(good)
    assert found is not None and found.id == "good"


def test_a_sign_in_with_a_damaged_hash_breaks_no_token_lookup():
    damaged = "é" * 64
    grants = OAuthGrantStore()
    grants._grants = {"g": OAuthGrant.from_dict({
        "id": "g", "access_key_id": "k", "generation": 0, "client_id": "https://app.example/c",
        "created_at": "2026-01-01T00:00:00+00:00", "refresh_hashes": [damaged],
        "access_tokens": [{"hash": damaged, "until": "2099-01-01T00:00:00+00:00"}]})}
    assert grants.find_access_token("0" * 64) is None
    assert grants.grant_for_refresh("phxr_" + "0" * 64) is None
