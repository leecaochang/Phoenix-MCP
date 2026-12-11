"""Config-entry metadata, lifecycle, approval, and guardrail safety tests."""

from __future__ import annotations

import asyncio
from enum import StrEnum
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_integration, mock_platform

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tools.integrations import (
    _CONFIG_ENTRY_CONTEXT_FINGERPRINT,
    _CONFIG_ENTRY_METADATA_SNAPSHOT,
)
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.policy_engine import (
    config_entry_registry_context,
    resolve_config_entry_registry_write,
)
from custom_components.phoenix_mcp.access_key_store import (
    GlobalSettings,
    PermissionNode,
    PermissionTree,
    AccessKeyRecord,
    AccessKeyStore,
)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _access_key(
    env: dict,
    *,
    cap: str = "allow",
    device_state: str = "GREEN",
    domain_state: str = "GREEN",
    entity_states: dict[str, str] | None = None,
) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="integration-write-test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        cap_integration_write=cap,
        permissions=PermissionTree(
            devices={env["device_id"]: PermissionNode(state=device_state)},
            domains={
                "light": PermissionNode(state=domain_state),
                "sensor": PermissionNode(state=domain_state),
            },
            entities={
                entity_id: PermissionNode(state=state)
                for entity_id, state in (entity_states or {}).items()
            },
        ),
    )


async def _data(hass: HomeAssistant) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    data = PhoenixData(
        store=store,
        rate_limiter=MagicMock(),
        audit=MagicMock(),
        hass=hass,
    )
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def integration_env(hass: HomeAssistant, monkeypatch) -> dict:
    # A real integration Core loads, reloads and unloads; it counts each call.
    calls = {"setup": 0, "unload": 0, "unload_ok": True}

    async def setup_entry(_hass, _entry) -> None:
        calls["setup"] += 1

    async def unload_entry(_hass, _entry) -> None:
        calls["unload"] += 1
        if not calls["unload_ok"]:
            raise ConfigEntryError("The integration refuses to unload")

    mock_integration(hass, MockModule(
        "test_integration", async_setup_entry=setup_entry, async_unload_entry=unload_entry))
    mock_platform(hass, "test_integration.config_flow", None)
    monkeypatch.setitem(config_entries.HANDLERS, "test_integration",
                        type("TestIntegrationFlow", (config_entries.ConfigFlow,), {}))
    entry = MockConfigEntry(
        domain="test_integration",
        entry_id="integration-write-owner",
        title="Original integration",
    )
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "integration-write-device")},
        name="Integration write device",
    )
    entity_ids = []
    for domain in ("light", "sensor"):
        registry_entry = er.async_get(hass).async_get_or_create(
            domain,
            "test_integration",
            f"integration-{domain}",
            config_entry=entry,
            device_id=device.id,
            suggested_object_id=f"integration_{domain}",
        )
        hass.states.async_set(registry_entry.entity_id, "off")
        entity_ids.append(registry_entry.entity_id)
    return {
        "entry": entry,
        "entry_id": entry.entry_id,
        "device_id": device.id,
        "entity_ids": sorted(entity_ids),
        "calls": calls,
    }


async def test_scoped_write_requires_every_entity_and_exact_device(
    hass: HomeAssistant, integration_env
):
    data = await _data(hass)
    for access_key in (
        _access_key(integration_env, device_state="YELLOW"),
        _access_key(
            integration_env,
            entity_states={integration_env["entity_ids"][0]: "YELLOW"},
        ),
    ):
        context = config_entry_registry_context(integration_env["entry_id"], hass)
        assert context is not None
        assert context.device_ids == (integration_env["device_id"],)
        assert access_key.pass_through is False
        assert resolve_config_entry_registry_write(
            integration_env["entry_id"], access_key, hass
        ).value != "write"
        content, outcome, _ = await _call_tool(
            "set_integration",
            {"entry_id": integration_env["entry_id"], "changes": {"title": "Blocked"}},
            access_key,
            hass,
            data,
        )
        assert outcome == "not_found"
        assert "Integration not found" in content["content"][0]["text"]


async def test_resource_less_scoped_entry_fails_closed(hass: HomeAssistant):
    entry = MockConfigEntry(domain="empty_integration", entry_id="empty-entry")
    entry.add_to_hass(hass)
    data = await _data(hass)
    env = {"device_id": "unused"}
    _content, outcome, _ = await _call_tool(
        "set_integration",
        {"entry_id": entry.entry_id, "changes": {"title": "No resources"}},
        _access_key(env),
        hass,
        data,
    )
    assert outcome == "not_found"


async def test_metadata_noop_skips_gate_and_version(
    hass: HomeAssistant, integration_env
):
    data = await _data(hass)
    gate = AsyncMock()
    with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
        content, outcome, _ = await _call_tool(
            "set_integration",
            {
                "entry_id": integration_env["entry_id"],
                "changes": {"title": integration_env["entry"].title},
            },
            _access_key(integration_env, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "allowed"
    assert _body(content)["changed"] is False
    assert data.versions.list_for("config_entry", integration_env["entry_id"]) == []
    gate.assert_not_awaited()


async def test_metadata_update_polling_reload_and_version_restore(
    hass: HomeAssistant, integration_env
):
    entry = integration_env["entry"]
    assert await hass.config_entries.async_setup(entry.entry_id)
    data = await _data(hass)
    access_key = _access_key(integration_env)
    content, outcome, _ = await _call_tool(
        "set_integration",
        {
            "entry_id": entry.entry_id,
            "changes": {
                "title": "Updated integration",
                "pref_disable_new_entities": True,
                "pref_disable_polling": True,
            },
        },
        access_key,
        hass,
        data,
    )
    assert outcome == "allowed"
    assert _body(content)["reload_succeeded"] is True
    assert entry.state is ConfigEntryState.LOADED
    assert integration_env["calls"] == {"setup": 2, "unload": 1, "unload_ok": True}
    version = data.versions.list_for("config_entry", entry.entry_id)[0]
    assert version.before["snapshot_type"] == _CONFIG_ENTRY_METADATA_SNAPSHOT
    assert version.after["title"] == "Updated integration"

    hass.config_entries.async_update_entry(entry, title="Changed again")
    restored_content, restored_outcome, _ = await async_restore_version(
        version, "admin-integration", hass, data, side="before"
    )
    assert restored_outcome == "allowed", restored_content
    assert entry.title == "Original integration"
    assert data.versions.list_for("config_entry", entry.entry_id)[0].action == "rollback"


async def test_admin_restore_satisfies_confirm_but_not_read_only(
    hass: HomeAssistant, integration_env
):
    entry = integration_env["entry"]
    data = await _data(hass)
    current = {
        "snapshot_type": _CONFIG_ENTRY_METADATA_SNAPSHOT,
        "title": entry.title,
        "pref_disable_new_entities": False,
        "pref_disable_polling": False,
        "disabled_by": None,
    }
    restore_confirmed = SimpleNamespace(
        resource_type="config_entry",
        resource_id=entry.entry_id,
        before={**current, "title": "Admin confirmed restore"},
        after=current,
    )
    content, outcome, _ = await async_restore_version(
        restore_confirmed, "admin-integration", hass, data, side="before"
    )
    assert outcome == "allowed", content
    assert entry.title == "Admin confirmed restore"

    await data.rules.async_set(hass, "integrations", entry.domain, "read_only")
    restore_blocked = SimpleNamespace(
        resource_type="config_entry",
        resource_id=entry.entry_id,
        before={**current, "title": "Must not restore"},
        after={**current, "title": entry.title},
    )
    content, outcome, _ = await async_restore_version(
        restore_blocked, "admin-integration", hass, data, side="before"
    )
    # The administrator restoring is told the guardrail refused it, not that the entry is gone.
    assert outcome == "denied", content
    assert "guardrail" in content["content"][0]["text"]
    assert entry.title == "Admin confirmed restore"


@pytest.mark.parametrize("with_device", [False, True])
async def test_an_administrators_restore_passes_confirm_with_no_entity_to_carry_it(hass: HomeAssistant, with_device):
    """An agent is refused there; the administrator's restore is itself the confirmation."""
    entry = MockConfigEntry(domain="test_bare", title="Now", entry_id="bare-entry")
    entry.add_to_hass(hass)
    if with_device:
        dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test_bare", "box")})
    data = await _data(hass)
    record = SimpleNamespace(resource_type="config_entry", resource_id=entry.entry_id, after=None, before={
        "snapshot_type": _CONFIG_ENTRY_METADATA_SNAPSHOT, "title": "Earlier",
        "pref_disable_new_entities": False, "pref_disable_polling": False, "disabled_by": None})
    await data.rules.async_set(hass, "integrations", "test_bare", "confirm")
    content, outcome, _ = await async_restore_version(record, "admin", hass, data, side="before")
    assert outcome == "allowed" and entry.title == "Earlier", content
    hass.config_entries.async_update_entry(entry, title="Now")
    await data.rules.async_set(hass, "integrations", "test_bare", "read_only")
    content, outcome, _ = await async_restore_version(record, "admin", hass, data, side="before")
    assert outcome != "allowed" and entry.title == "Now", content


async def test_title_only_does_not_reload(hass: HomeAssistant, integration_env):
    assert await hass.config_entries.async_setup(integration_env["entry_id"])
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_integration",
        {"entry_id": integration_env["entry_id"], "changes": {"title": "Title only"}},
        _access_key(integration_env),
        hass,
        data,
    )
    assert outcome == "allowed"
    assert _body(content)["reload_attempted"] is False
    assert integration_env["calls"] == {"setup": 1, "unload": 0, "unload_ok": True}


async def test_enable_disable_user_only_and_truthful_reload(
    hass: HomeAssistant, integration_env
):
    entry = integration_env["entry"]
    assert await hass.config_entries.async_setup(entry.entry_id)
    # The integration refuses to unload, so Core's disable cannot take effect until a restart.
    integration_env["calls"]["unload_ok"] = False
    data = await _data(hass)
    content, outcome, _ = await _call_tool(
        "set_integration_enabled",
        {"entry_id": entry.entry_id, "enabled": False},
        _access_key(integration_env),
        hass,
        data,
    )
    assert outcome == "allowed"
    assert entry.disabled_by is ConfigEntryDisabler.USER and entry.state is ConfigEntryState.FAILED_UNLOAD
    assert _body(content)["reload_succeeded"] is False
    assert _body(content)["requires_restart"] is True

    # Not a disabler Core offers today; a str enum, so Core's entry store still saves it.
    entry.disabled_by = StrEnum("Disabler", {"INTEGRATION": "integration"}).INTEGRATION
    _content, outcome, _ = await _call_tool(
        "set_integration_enabled",
        {"entry_id": entry.entry_id, "enabled": True},
        _access_key(integration_env),
        hass,
        data,
    )
    assert outcome == "denied"


async def test_reload_refuses_disabled_and_records_no_version(
    hass: HomeAssistant, integration_env
):
    entry = integration_env["entry"]
    entry.disabled_by = ConfigEntryDisabler.USER
    data = await _data(hass)
    _content, outcome, _ = await _call_tool(
        "reload_integration",
        {"entry_id": entry.entry_id},
        _access_key(integration_env),
        hass,
        data,
    )
    assert outcome == "denied"
    assert data.versions.list_for("config_entry", entry.entry_id) == []


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_integration_rule_controls_rename_and_reload(
    hass: HomeAssistant,
    integration_env,
    mode,
):
    """A Read-only or hidden integration refuses a rename and a reload, and Core is never reached."""
    data = await _data(hass)
    await data.rules.async_set(hass, "integrations", integration_env["entry"].domain, mode)
    access_key = _access_key(integration_env)
    for tool_name, args in (
        (
            "set_integration",
            {"entry_id": integration_env["entry_id"], "changes": {"title": "Guarded title"}},
        ),
        ("reload_integration", {"entry_id": integration_env["entry_id"]}),
    ):
        _content, outcome, _ = await _call_tool(
            tool_name, args, access_key, hass, data
        )
        # Either rule leaves the key no write on the entry, which reads as not found.
        assert outcome == "not_found"
    assert integration_env["entry"].title != "Guarded title"
    assert integration_env["calls"]["setup"] == 0


async def test_integration_scope_read_only_blocks_disable_and_enable(
    hass: HomeAssistant, integration_env
):
    """A Read-only integration rule refuses disabling and enabling its entry."""
    data = await _data(hass)
    await data.rules.async_set(hass, "integrations", integration_env["entry"].domain, "read_only")
    access_key = _access_key(integration_env)
    _content, outcome, _ = await _call_tool(
        "set_integration_enabled",
        {"entry_id": integration_env["entry_id"], "enabled": False},
        access_key,
        hass,
        data,
    )
    # Read-only leaves the key no write on the entry, which reads as not found.
    assert outcome == "not_found"
    assert integration_env["entry"].disabled_by is None

    integration_env["entry"].disabled_by = ConfigEntryDisabler.USER
    _content, outcome, _ = await _call_tool(
        "set_integration_enabled",
        {"entry_id": integration_env["entry_id"], "enabled": True},
        access_key,
        hass,
        data,
    )
    assert outcome == "not_found"
    assert integration_env["entry"].disabled_by is ConfigEntryDisabler.USER
    assert integration_env["calls"] == {"setup": 0, "unload": 0, "unload_ok": True}


async def test_entityless_entry_fails_closed_under_an_integration_rule(
    hass: HomeAssistant
):
    """An entry with no entity to judge refuses a rename while its integration has a rule."""
    entry = MockConfigEntry(
        domain="entityless_integration",
        entry_id="entityless-rules-entry",
        title="Entity-less",
    )
    entry.add_to_hass(hass)
    data = await _data(hass)
    await data.rules.async_set(hass, "integrations", "entityless_integration", "confirm")
    access_key = AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="entityless-pass-through",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="test",
        pass_through=True,
        cap_integration_write="allow",
    )
    content, outcome, _ = await _call_tool(
        "set_integration",
        {"entry_id": entry.entry_id, "changes": {"title": "Still blocked"}},
        access_key,
        hass,
        data,
    )
    assert outcome == "denied"
    assert "unresolved_config_entry" in content["content"][0]["text"]
    assert entry.title == "Entity-less"


async def test_capability_approval_pins_membership_and_rules(
    hass: HomeAssistant, integration_env
):
    """A capability approval under a Confirm integration rule refuses once the entry gains an entity."""
    data = await _data(hass)
    await data.rules.async_set(hass, "integrations", integration_env["entry"].domain, "confirm")
    gate = AsyncMock(return_value=({}, "pending_approval", "approval"))
    with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
        _content, outcome, _ = await _call_tool(
            "reload_integration",
            {"entry_id": integration_env["entry_id"]},
            _access_key(integration_env, cap="confirm"),
            hass,
            data,
        )
    assert outcome == "pending_approval"
    approved_args = gate.await_args.kwargs["args"]
    assert isinstance(approved_args[_CONFIG_ENTRY_CONTEXT_FINGERPRINT], str)

    joined = er.async_get(hass).async_get_or_create(
        "switch",
        "test_integration",
        "approval-window-member",
        config_entry=integration_env["entry"],
        device_id=integration_env["device_id"],
        suggested_object_id="approval_window_member",
    )
    hass.states.async_set(joined.entity_id, "off")
    content, outcome, _ = await async_execute_approved_tool(
        "reload_integration",
        approved_args,
        _access_key(integration_env),
        hass,
        data,
    )
    assert outcome == "denied"
    assert "changed after approval" in content["content"][0]["text"]
    assert integration_env["calls"] == {"setup": 0, "unload": 0, "unload_ok": True}


class TestSubentryRename:
    """set_integration with subentry_id renames one subentry, such as an AI agent, under the entry's checks.

    The key needs the entry rename's complete write coverage, and the guardrails must allow a rename. An unchanged
    title creates no approval or version, and an approval is bound to the title it reviewed.
    """

    @pytest.fixture
    def agent(self, hass: HomeAssistant, integration_env) -> dict:
        entry = MockConfigEntry(
            domain="test_integration", entry_id="integration-with-agents", title="AI service",
            subentries_data=[{"data": {"prompt": "Be brief"}, "subentry_id": "agent-1",
                              "subentry_type": "conversation", "title": "Old Agent", "unique_id": None}],
        )
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, config_subentry_id="agent-1",
            identifiers={("test_integration", "agent-device")}, name="Agent device")
        row = er.async_get(hass).async_get_or_create(
            "sensor", "test_integration", "agent-sensor", config_entry=entry, config_subentry_id="agent-1",
            device_id=device.id, suggested_object_id="agent_sensor")
        hass.states.async_set(row.entity_id, "on")
        return {"entry": entry, "entry_id": entry.entry_id, "device_id": device.id, "entity_ids": [row.entity_id]}

    @staticmethod
    def _rename(agent: dict, title: str, subentry_id: str = "agent-1") -> dict:
        return {"entry_id": agent["entry_id"], "subentry_id": subentry_id, "changes": {"title": title}}

    async def test_a_rename_changes_only_the_subentry_and_restores(self, hass: HomeAssistant, agent):
        data = await _data(hass)
        entry = agent["entry"]
        content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "Kitchen Agent"),
                                               _access_key(agent), hass, data)
        assert outcome == "allowed", content
        body = _body(content)
        assert body == {"entry_id": entry.entry_id, "subentry_id": "agent-1", "changed": True,
                        "updated": {"title": "Kitchen Agent"}}
        assert entry.subentries["agent-1"].title == "Kitchen Agent" and entry.title == "AI service"
        assert dict(entry.subentries["agent-1"].data) == {"prompt": "Be brief"}
        version = data.versions.list_for("config_entry", entry.entry_id)[0]
        assert version.before == {"snapshot_type": "phoenix.config_subentry.title.v1", "subentry_id": "agent-1",
                                  "subentry_type": "conversation", "title": "Old Agent"}
        assert version.after["title"] == "Kitchen Agent"
        assert version.summary_key == "version.config_subentry.rename"

        restored, outcome, _ = await async_restore_version(version, "admin-integration", hass, data, side="before")
        assert outcome == "allowed", restored
        assert entry.subentries["agent-1"].title == "Old Agent"

        hass.config_entries.async_remove_subentry(entry, "agent-1")
        restored, outcome, _ = await async_restore_version(version, "admin-integration", hass, data, side="after")
        assert outcome == "not_found" and restored["content"][0]["text"] == "Subentry not found."

    async def test_an_unchanged_title_makes_no_approval_or_version(self, hass: HomeAssistant, agent):
        data = await _data(hass)
        gate = AsyncMock()
        with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
            content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "Old Agent"),
                                                   _access_key(agent, cap="confirm"), hass, data)
        assert outcome == "allowed" and _body(content) == {
            "entry_id": agent["entry_id"], "subentry_id": "agent-1", "changed": False}
        gate.assert_not_awaited()
        assert data.versions.list_for("config_entry", agent["entry_id"]) == []

    @pytest.mark.parametrize(("changes", "message"), [
        ({"title": "   "}, "title must not be empty."),
        ({"title": "X", "pref_disable_polling": True}, "With subentry_id, changes takes only title."),
        ({"pref_disable_polling": True}, "With subentry_id, changes takes only title."),
    ])
    async def test_a_malformed_rename_is_refused(self, hass: HomeAssistant, agent, changes, message):
        data = await _data(hass)
        content, outcome, _ = await _call_tool(
            "set_integration", {"entry_id": agent["entry_id"], "subentry_id": "agent-1", "changes": changes},
            _access_key(agent), hass, data)
        assert outcome == "invalid_request" and content["content"][0]["text"] == message
        assert agent["entry"].subentries["agent-1"].title == "Old Agent"

    async def test_a_missing_subentry_and_a_partial_key_are_refused(self, hass: HomeAssistant, agent, integration_env):
        data = await _data(hass)
        content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "X", "nope"),
                                               _access_key(agent), hass, data)
        assert outcome == "not_found" and content["content"][0]["text"] == "Subentry not found."
        # A key short of the entry's whole write coverage learns nothing about its subentries.
        partial = _access_key(agent, entity_states={agent["entity_ids"][0]: "YELLOW"})
        answers = []
        for subentry_id in ("agent-1", "nope"):
            content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "X", subentry_id),
                                                   partial, hass, data)
            answers.append((content["content"][0]["text"], outcome))
        assert answers == [("Integration not found.", "not_found")] * 2
        # Another entry's subentry is not found through this one.
        content, outcome, _ = await _call_tool(
            "set_integration", {"entry_id": integration_env["entry_id"], "subentry_id": "agent-1",
                                "changes": {"title": "X"}}, _access_key(integration_env), hass, data)
        assert outcome == "not_found" and content["content"][0]["text"] == "Subentry not found."
        assert agent["entry"].subentries["agent-1"].title == "Old Agent"

    async def test_an_approval_is_bound_to_the_title_it_reviewed(self, hass: HomeAssistant, agent):
        data = await _data(hass)
        entry = agent["entry"]
        gate = AsyncMock(return_value=({}, "pending_approval", "approval"))
        with patch("custom_components.phoenix_mcp.tools.integrations._gate", gate):
            _content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "Kitchen Agent"),
                                                    _access_key(agent, cap="confirm"), hass, data)
        assert outcome == "pending_approval"
        saved = gate.await_args.kwargs["args"]
        assert entry.subentries["agent-1"].title == "Old Agent"
        diff = await gate.await_args.kwargs["diff"]()
        assert diff["summary_key"] == "diff.integration.subentry.rename"
        assert diff["preview"]["title"] == {"before": "Old Agent", "after": "Kitchen Agent"}
        assert diff["preview"]["subentry"] == {"subentry_id": "agent-1", "subentry_type": "conversation"}

        hass.config_entries.async_update_subentry(entry, entry.subentries["agent-1"], title="Renamed meanwhile")
        content, outcome, _ = await async_execute_approved_tool("set_integration", saved, _access_key(agent), hass, data)
        assert outcome == "denied" and "renamed after the request was reviewed" in content["content"][0]["text"]
        assert entry.subentries["agent-1"].title == "Renamed meanwhile"

        hass.config_entries.async_update_subentry(entry, entry.subentries["agent-1"], title="Old Agent")
        content, outcome, _ = await async_execute_approved_tool("set_integration", saved, _access_key(agent), hass, data)
        assert outcome == "allowed", content
        assert entry.subentries["agent-1"].title == "Kitchen Agent"

        # Removing the subentry removes its device and entity too, so the entry's write check refuses first.
        hass.config_entries.async_remove_subentry(entry, "agent-1")
        content, outcome, _ = await async_execute_approved_tool("set_integration", saved, _access_key(agent), hass, data)
        assert outcome == "not_found" and content["content"][0]["text"] in ("Subentry not found.", "Integration not found.")
        assert "agent-1" not in entry.subentries

    async def test_rule_read_only_blocks_a_subentry_rename(self, hass: HomeAssistant, agent):
        """A Read-only integration rule refuses a subentry rename."""
        data = await _data(hass)
        await data.rules.async_set(hass, "integrations", agent["entry"].domain, "read_only")
        content, outcome, _ = await _call_tool("set_integration", self._rename(agent, "Kitchen Agent"),
                                               _access_key(agent), hass, data)
        assert outcome == "not_found", content
        assert agent["entry"].subentries["agent-1"].title == "Old Agent"
