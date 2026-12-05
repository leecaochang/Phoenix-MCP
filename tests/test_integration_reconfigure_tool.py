"""Security and approval tests for the generic reconfigure tool."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.catalog_templates import APPROVAL_SUMMARY_TEMPLATES
from custom_components.phoenix_mcp.approvals import PendingApproval
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tools.integrations import (
    _CONFIG_ENTRY_CONTEXT_FINGERPRINT,
    _CONFIG_ENTRY_PRIVATE_IDENTITY_FINGERPRINT,
    _CONFIG_ENTRY_RECONFIGURE_SNAPSHOT,
    _CONFIG_ENTRY_STABLE_IDENTITY_FINGERPRINT,
    _ConfigEntryPrivateIdentity,
    _build_diff_reconfigure_integration,
    _config_entry_private_identity,
)
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.access_key_store import (
    GlobalSettings,
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
    AccessKeyStore,
)
from custom_components.phoenix_mcp.tools.integration_reconfigure import (
    ReconfigureFlowResult,
    STATUS_VERIFIED,
)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def test_approval_summary_and_all_catalogs_state_the_review_limitations():
    english = APPROVAL_SUMMARY_TEMPLATES["integration.reconfigure.body"]
    for phrase in (
        "agent-provided values",
        "has not validated",
        "Browser or OAuth",
        "asynchronous progress",
        "cannot automatically roll",
    ):
        assert phrase in english
    catalog_dir = Path(__file__).parents[1] / "custom_components/phoenix_mcp/catalogs"
    for catalog_path in sorted(catalog_dir.glob("*.json")):
        catalog = json.loads(catalog_path.read_text())
        body = catalog["panel"]["approvalSummary"]["integration.reconfigure.body"]
        assert "{label}" in body
        assert body != ""


async def _data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    data = PhoenixData(
        store=store,
        rate_limiter=MagicMock(),
        audit=MagicMock(),
        hass=hass,
        mesa=await async_setup_mesa(hass, "off"),
    )
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def reconfigure_env(hass: HomeAssistant) -> dict:
    entry = MockConfigEntry(
        domain="test_integration",
        entry_id="reconfigure-owner",
        title="Test integration",
        unique_id="private-entry-identity",
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "device-private-id")},
        connections={("mac", "00:11:22:33:44:55")},
        name="Test device",
    )
    entity = er.async_get(hass).async_get_or_create(
        "sensor",
        "test_integration",
        "reconfigure-sensor",
        config_entry=entry,
        device_id=device.id,
        suggested_object_id="reconfigure_sensor",
    )
    hass.states.async_set(entity.entity_id, "on")
    return {"entry": entry, "device": device, "entity": entity}


def _access_key(
    env: dict,
    *,
    cap="allow",
    write="deny",
    pass_through=False,
    device_state="GREEN",
    entity_state=None,
):
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="reconfigure-test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        pass_through=pass_through,
        cap_integration_write=write,
        cap_integration_reconfigure=cap,
        permissions=PermissionTree(
            devices={env["device"].id: PermissionNode(state=device_state)},
            domains={"sensor": PermissionNode(state="GREEN")},
            entities=(
                {env["entity"].entity_id: PermissionNode(state=entity_state)}
                if entity_state is not None
                else {}
            ),
        ),
    )


async def test_capability_is_enforced_for_pass_through(hass, reconfigure_env):
    data = await _data(hass)
    _content, outcome, _resource = await _call_tool(
        "reconfigure_integration",
        {"entry_id": reconfigure_env["entry"].entry_id, "config": {}},
        _access_key(reconfigure_env, cap="deny", pass_through=True),
        hass,
        data,
    )
    assert outcome == "denied"


@pytest.mark.parametrize(
    "access_key_kwargs",
    ({"device_state": "YELLOW"}, {"entity_state": "YELLOW"}),
)
async def test_complete_config_entry_write_is_required(
    hass, reconfigure_env, access_key_kwargs
):
    data = await _data(hass)
    runner = AsyncMock()
    with patch(
        "custom_components.phoenix_mcp.tools.integrations.async_run_reconfigure_flow", runner
    ):
        content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            {"entry_id": reconfigure_env["entry"].entry_id, "config": {}},
            _access_key(reconfigure_env, **access_key_kwargs),
            hass,
            data,
        )
    assert outcome == "not_found"
    assert "Integration not found" in content["content"][0]["text"]
    runner.assert_not_awaited()


async def test_a_template_the_worker_refuses_never_reaches_the_flow(hass, reconfigure_env):
    """A reconfigure form's template fields compile in Home Assistant, with no approval in Allow."""
    data = await _data(hass)
    runner, gate = AsyncMock(), AsyncMock(return_value=None)
    with patch("custom_components.phoenix_mcp.tools.integrations.async_run_reconfigure_flow", runner), \
            patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
        content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            {"entry_id": reconfigure_env["entry"].entry_id,
             "config": {"value_template": "{{ as_timestamp('\\ud800', 0) }}"}},
            _access_key(reconfigure_env),
            hass,
            data,
        )
    assert outcome == "invalid_request", content
    assert "Templates refused" in content["content"][0]["text"]
    assert "lone surrogate" in content["content"][0]["text"]
    runner.assert_not_awaited()
    gate.assert_not_awaited()


async def test_list_integrations_accepts_either_capability(hass, reconfigure_env):
    data = await _data(hass)
    content, outcome, _resource = await _call_tool(
        "list_integrations",
        {},
        _access_key(reconfigure_env, cap="allow", write="deny"),
        hass,
        data,
    )
    assert outcome == "allowed"
    assert _body(content)["integrations"][0]["entry_id"] == "reconfigure-owner"


async def test_review_preview_redacts_credentials_but_keeps_endpoint(
    hass, reconfigure_env
):
    diff = await _build_diff_reconfigure_integration(
        {
            "entry_id": reconfigure_env["entry"].entry_id,
            "config": {
                "host": "ha.example.test",
                "url": "https://ha.example.test/api",
                "password": "do-not-show",
                "api_token": "also-secret",
            },
            "menu_choices": ["local"],
        },
        _access_key(reconfigure_env),
        hass,
    )
    preview = diff["preview"]
    assert "before" not in diff and "after" not in diff
    assert preview["submitted_config"]["host"] == "ha.example.test"
    assert preview["submitted_config"]["url"] == "https://ha.example.test/api"
    assert preview["submitted_config"]["password"] == "<redacted>"
    assert preview["submitted_config"]["api_token"] == "<redacted>"
    assert preview["operator_editable"] is False
    assert preview["automatic_rollback"] is False
    assert preview["affected_entities"] == [{
        "entity_id": reconfigure_env["entity"].entity_id,
        "device_id": reconfigure_env["device"].id,
    }]


async def test_approval_binds_private_identity_and_keeps_exact_durable_args(
    hass, reconfigure_env
):
    data = await _data(hass)
    gate = AsyncMock(return_value=({}, "pending_approval", "approval"))
    args = {
        "entry_id": reconfigure_env["entry"].entry_id,
        "config": {"host": "10.0.0.8", "password": "exact-secret"},
        "menu_choices": ["local"],
    }
    with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
        _content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            args,
            _access_key(reconfigure_env, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    assert saved["config"]["password"] == "exact-secret"
    assert saved["menu_choices"] == ["local"]
    assert isinstance(saved[_CONFIG_ENTRY_CONTEXT_FINGERPRINT], str)
    assert isinstance(saved[_CONFIG_ENTRY_PRIVATE_IDENTITY_FINGERPRINT], str)
    assert isinstance(saved[_CONFIG_ENTRY_STABLE_IDENTITY_FINGERPRINT], str)


async def test_real_durable_approval_replay_keeps_raw_config_and_the_admin_view_shows_it(
    hass, reconfigure_env
):
    data = await _data(hass)
    args = {
        "entry_id": reconfigure_env["entry"].entry_id,
        "config": {"host": "ha.example.test", "password": "durable-secret"},
        "menu_choices": ["local"],
    }
    content, outcome, _resource = await _call_tool(
        "reconfigure_integration",
        args,
        _access_key(reconfigure_env, cap="confirm"),
        hass,
        data,
    )
    assert outcome == "pending_approval"
    assert "durable-secret" not in json.dumps(content)
    stored = data.store.set_pending_approvals.call_args.args[0][0]
    assert stored["args"]["config"]["password"] == "durable-secret"
    public = PendingApproval.from_dict(stored).to_dict()
    # The reviewing administrator sees the value; the agent's reply above never does.
    assert public["args"]["config"]["password"] == "durable-secret"
    assert public["args"][_CONFIG_ENTRY_PRIVATE_IDENTITY_FINGERPRINT] == "<redacted>"


async def test_identity_race_refuses_before_starting_flow(hass, reconfigure_env):
    data = await _data(hass)
    gate = AsyncMock(return_value=({}, "pending_approval", "approval"))
    args = {"entry_id": reconfigure_env["entry"].entry_id, "config": {"host": "new"}}
    with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
        await _call_tool(
            "reconfigure_integration",
            args,
            _access_key(reconfigure_env, cap="confirm"),
            hass,
            data,
        )
    saved = gate.await_args.kwargs["args"]
    dr.async_get(hass).async_update_device(
        reconfigure_env["device"].id,
        new_connections={("mac", "AA:BB:CC:DD:EE:FF")},
    )
    runner = AsyncMock()
    with patch(
        "custom_components.phoenix_mcp.tools.integrations.async_run_reconfigure_flow", runner
    ):
        content, outcome, _resource = await async_execute_approved_tool(
            "reconfigure_integration",
            saved,
            _access_key(reconfigure_env, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "denied"
    assert "changed after approval" in content["content"][0]["text"]
    runner.assert_not_awaited()


async def test_same_domain_shared_owner_is_blocked(hass, reconfigure_env):
    data = await _data(hass)
    identity = _ConfigEntryPrivateIdentity(
        binding_fingerprint="binding",
        stable_fingerprint="stable",
        entities=[],
        devices=[],
        cross_domain_coowners=[],
        same_domain_coowners=[{
            "device_id": reconfigure_env["device"].id,
            "entry_id": "same-domain-coowner",
            "domain": "test_integration",
        }],
    )
    with patch(
        "custom_components.phoenix_mcp.tools.integrations._config_entry_private_identity",
        return_value=identity,
    ):
        content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            {"entry_id": reconfigure_env["entry"].entry_id, "config": {}},
            _access_key(reconfigure_env),
            hass,
            data,
        )
    assert outcome == "denied"
    body = _body(content)
    assert body["status"] == "flow_aborted_before_apply"
    assert body["retry_safe"] is True


async def test_applied_result_is_versioned_redacted_and_never_retryable(
    hass, reconfigure_env
):
    data = await _data(hass)
    entry = reconfigure_env["entry"]
    flow_result = ReconfigureFlowResult(
        STATUS_VERIFIED,
        True,
        "Home Assistant accepted the reconfigure flow.",
        {"reload_verified": True},
    )
    with patch(
        "custom_components.phoenix_mcp.tools.integrations.async_run_reconfigure_flow",
        new=AsyncMock(return_value=flow_result),
    ):
        content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            {
                "entry_id": entry.entry_id,
                "config": {"host": "ha.example.test", "password": "do-not-store"},
            },
            _access_key(reconfigure_env),
            hass,
            data,
        )
    assert outcome == "allowed"
    body = _body(content)
    assert body["status"] == "applied_and_verified"
    assert body["retry_safe"] is False
    version = data.versions.list_for("config_entry", entry.entry_id)[0]
    assert version.before is None
    assert version.after["snapshot_type"] == _CONFIG_ENTRY_RECONFIGURE_SNAPSHOT
    assert version.after["restorable"] is False
    assert version.after["submitted_config"]["host"] == "ha.example.test"
    assert version.after["submitted_config"]["password"] == "<redacted>"
    assert "do-not-store" not in json.dumps(version.to_dict())


async def test_post_apply_private_identity_change_has_explicit_status(
    hass, reconfigure_env
):
    data = await _data(hass)
    entry = reconfigure_env["entry"]
    initial = _config_entry_private_identity(entry, hass)
    assert initial is not None
    changed = _ConfigEntryPrivateIdentity(
        binding_fingerprint="changed-binding",
        stable_fingerprint="changed-stable",
        entities=initial.entities,
        devices=initial.devices,
        cross_domain_coowners=[],
        same_domain_coowners=[],
    )
    flow_result = ReconfigureFlowResult(
        STATUS_VERIFIED,
        True,
        "Home Assistant accepted the reconfigure flow.",
        {"reload_verified": True},
    )
    with (
        patch(
            "custom_components.phoenix_mcp.tools.integrations._config_entry_private_identity",
            side_effect=[initial, initial, changed],
        ),
        patch(
            "custom_components.phoenix_mcp.tools.integrations.async_run_reconfigure_flow",
            new=AsyncMock(return_value=flow_result),
        ),
    ):
        content, outcome, _resource = await _call_tool(
            "reconfigure_integration",
            {"entry_id": entry.entry_id, "config": {}},
            _access_key(reconfigure_env),
            hass,
            data,
        )
    assert outcome == "allowed"
    body = _body(content)
    assert body["status"] == "applied_identity_mismatch"
    assert body["retry_safe"] is False


async def test_private_identity_reads_a_child_device_without_core_reports(hass, reconfigure_env):
    # A child device's connections is a compatibility shim that reports each read;
    # the parent's real connections still anchor the identity, unchanged.
    from unittest.mock import patch as _patch
    entry, parent = reconfigure_env["entry"], reconfigure_env["device"]
    child = dr.async_get(hass).async_get_or_create_child(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "child-private-id")},
        parent_device_id=parent.id)
    er.async_get(hass).async_get_or_create("sensor", "test_integration", "child-sensor", config_entry=entry,
                                           device_id=child.id, suggested_object_id="child_sensor")
    with _patch("homeassistant.helpers.device_registry.report_usage") as report:
        identity = _config_entry_private_identity(entry, hass)
    report.assert_not_called()
    rows = {row["device_id"]: row for row in identity.devices}
    assert rows[parent.id]["connections"] == [("mac", "00:11:22:33:44:55")]
    assert rows[child.id]["connections"] == []
