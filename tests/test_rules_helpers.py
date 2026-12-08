"""The guardrails on helper authoring, settings and restoration.

Helpers are created, edited, deleted and restored through Home Assistant's own helper
components and config flows, with a real approval queue. Read-only and Hide refuse before any
approval; a Confirm rule merges with the helper capability into one approval whose fingerprint
pins the rules it previewed, so a rule tightened while it waited refuses the replay.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.helper import _HELPER_RULE_FINGERPRINT
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_ws_command


def _access_key(domain: str, *, cap: str = "confirm") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="helper-rules-test", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_helper_write=cap, cap_registry_read="allow",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN")}),
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass, versions=VersionStore())
    hass.data[DOMAIN] = data
    return data


async def _approve(hass: HomeAssistant, data: PhoenixData, key: AccessKeyRecord, approval: dict):
    """Run an approval as the administrator's Approve does, marked in progress."""
    data.approvals_in_progress.add(approval["id"])
    try:
        return await async_execute_approved_tool(approval["tool_name"], approval["args"], key, hass, data)
    finally:
        data.approvals_in_progress.discard(approval["id"])


_HELPERS = {
    "input_button": {"name": "Rules Button"},
    "schedule": {"name": "Rules Schedule", "monday": [{"from": "08:00:00", "to": "09:00:00"}]},
    "zone": {"name": "Rules Zone", "latitude": 10.0, "longitude": 20.0, "radius": 100},
    "tag": {"tag_id": "rules-tag", "name": "Rules Tag"},
}


async def _create_raw_helper(hass: HomeAssistant, helper_type: str) -> tuple[str, str, dict]:
    assert await async_setup_component(hass, helper_type, {helper_type: {}})
    item = await async_ws_command(hass, f"{helper_type}/create", dict(_HELPERS[helper_type]))
    helper_id = item["id"]
    entity_id = er.async_get(hass).async_get_entity_id(helper_type, helper_type, helper_id)
    assert entity_id is not None
    return helper_id, entity_id, item


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("helper_type", tuple(_HELPERS))
async def test_read_only_and_hide_refuse_helper_edit_and_delete_before_approval(
    hass: HomeAssistant, hass_admin_user, helper_type: str, mode: str,
):
    """A refusing rule on the helper's entity refuses an edit and a delete, and asks no administrator."""
    helper_id, entity_id, item = await _create_raw_helper(hass, helper_type)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, mode)

    for tool_name, args in (
        ("edit_helper", {"helper_type": helper_type, "helper_id": helper_id, "config": {"name": "Must Not Change"}}),
        ("delete_helper", {"helper_type": helper_type, "helper_id": helper_id}),
    ):
        content, outcome, _resource = await _call_tool(tool_name, args, _access_key(helper_type), hass, data)
        assert outcome in {"denied", "not_found"}, content

    assert data.store.get_pending_approvals() == []
    assert er.async_get(hass).async_get(entity_id) is not None
    listed = await async_ws_command(hass, f"{helper_type}/list", {})
    assert [row.get("name") for row in listed] == [item.get("name")]
    await async_ws_command(hass, f"{helper_type}/delete", {f"{helper_type}_id": helper_id})


@pytest.mark.parametrize("helper_type", tuple(_HELPERS))
async def test_a_read_only_domain_refuses_helper_create_before_approval(
    hass: HomeAssistant, hass_admin_user, helper_type: str,
):
    """A new helper's entity would be Read-only, so creating it is refused."""
    assert await async_setup_component(hass, helper_type, {helper_type: {}})
    data = _data(hass)
    await data.rules.async_set(hass, "domains", helper_type, "read_only")
    content, outcome, _resource = await _call_tool(
        "create_helper", {"helper_type": helper_type, "config": dict(_HELPERS[helper_type])},
        _access_key(helper_type), hass, data,
    )
    assert outcome in {"denied", "not_found"}, content
    assert data.store.get_pending_approvals() == []
    assert await async_ws_command(hass, f"{helper_type}/list", {}) == []


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_rule_tightened_while_a_tag_delete_waited_refuses_it(hass: HomeAssistant, hass_admin_user, mode):
    """The approval pins the rules it previewed, so a tag made Read-only or hidden meanwhile is not deleted."""
    helper_id, entity_id, _item = await _create_raw_helper(hass, "tag")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    key = _access_key("tag")
    _content, outcome, _resource = await _call_tool(
        "delete_helper", {"helper_type": "tag", "helper_id": helper_id}, key, hass, data)
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert isinstance(approval["args"][_HELPER_RULE_FINGERPRINT], str)

    await data.rules.async_set(hass, "entities", entity_id, mode)
    content, outcome, _resource = await _approve(hass, data, key, approval)
    assert outcome in {"denied", "not_found"}, content
    assert er.async_get(hass).async_get(entity_id) is not None


async def test_a_capability_approval_covers_an_unchanged_confirm_domain_on_create(hass: HomeAssistant, hass_admin_user):
    """A Confirm capability and a Confirm domain queue one approval, which creates the helper."""
    assert await async_setup_component(hass, "input_button", {"input_button": {}})
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "input_button", "confirm")
    key = _access_key("input_button")
    _content, outcome, _resource = await _call_tool(
        "create_helper", {"helper_type": "input_button", "config": {"name": "Confirmed helper"}}, key, hass, data)
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert approval["diff"]["preview"]["rules"]["decision"] == "confirm"

    content, outcome, _resource = await _approve(hass, data, key, approval)
    assert outcome == "allowed", content
    helper = json.loads(content["content"][0]["text"])["helper"]
    assert len(data.store.get_pending_approvals()) == 1
    await async_ws_command(hass, "input_button/delete", {"input_button_id": helper["id"]})


async def test_a_confirm_rule_queues_one_helper_approval_when_the_capability_allows(hass: HomeAssistant, hass_admin_user):
    """With the capability on Allow the rule alone asks, through the shared pending helper."""
    helper_id, entity_id, _item = await _create_raw_helper(hass, "tag")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    held = ({}, "pending_approval", "approval-1")
    with patch("custom_components.phoenix_mcp.tools.helper._pending_or_inline", AsyncMock(return_value=held)) as pending:
        _content, outcome, _resource = await _call_tool(
            "delete_helper", {"helper_type": "tag", "helper_id": helper_id}, _access_key("tag", cap="allow"),
            hass, data)
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()
    assert approval["tool_name"] == "delete_helper"
    assert approval["diff"]["preview"]["rules"]["confirm_entities"] == [entity_id]
    assert pending.await_args.args[0] is hass and pending.await_args.args[1] is data
    assert pending.await_args.args[3].id == approval["id"]
    assert er.async_get(hass).async_get(entity_id) is not None
    await async_ws_command(hass, "tag/delete", {"tag_id": helper_id})


async def test_a_deleted_tag_restore_honors_its_read_only_rule_but_accepts_confirm(hass: HomeAssistant, hass_admin_user):
    """A restore recreates the helper's entity, so that entity's rule is judged: Read-only refuses, Confirm does not."""
    helper_id, entity_id, item = await _create_raw_helper(hass, "tag")
    data = _data(hass)
    await async_ws_command(hass, "tag/delete", {"tag_id": helper_id})
    assert er.async_get(hass).async_get(entity_id) is None
    before = {"name": item["name"]}
    if item.get("description") is not None:
        before["description"] = item["description"]
    record = SimpleNamespace(resource_type="helper", resource_id=f"tag:{helper_id}", before=before, after=None)

    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    content, outcome, _resource = await async_restore_version(record, hass_admin_user.id, hass, data)
    assert outcome == "denied", content
    assert await async_ws_command(hass, "tag/list", {}) == []

    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    content, outcome, _resource = await async_restore_version(record, hass_admin_user.id, hass, data)
    assert outcome == "allowed", content
    assert er.async_get(hass).async_get(entity_id) is not None
    await async_ws_command(hass, "tag/delete", {"tag_id": helper_id})


@pytest.mark.parametrize(("config", "occupied", "expected"), [
    ({"tag_id": "sticker-01", "name": "Front door"}, None, "tag.front_door"),
    ({"tag_id": "sticker-01", "name": "Front door"}, "tag.front_door", "tag.front_door_2"),
    ({"tag_id": "Sticker 01"}, None, "tag.sticker_01"),
])
async def test_a_confirmed_tag_create_predicts_the_entity_home_assistant_creates(
    hass: HomeAssistant, hass_admin_user, config, occupied, expected,
):
    """Home Assistant names a tag's entity from its name, not its tag_id, and avoids taken IDs."""
    assert await async_setup_component(hass, "tag", {"tag": {}})
    if occupied:
        hass.states.async_set(occupied, "unknown")
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "tag", "confirm")
    key = _access_key("tag")
    _content, outcome, _resource = await _call_tool(
        "create_helper", {"helper_type": "tag", "config": config}, key, hass, data)
    assert outcome == "pending_approval", _content
    [approval] = data.store.get_pending_approvals()
    content, outcome, _resource = await _approve(hass, data, key, approval)
    assert outcome == "allowed", content
    assert er.async_get(hass).async_get_entity_id("tag", "tag", config["tag_id"]) == expected
    await async_ws_command(hass, "tag/delete", {"tag_id": config["tag_id"]})


async def test_a_restored_tag_is_checked_against_its_returning_entity(hass: HomeAssistant, hass_admin_user):
    """A recreated tag gets its deleted entity ID back, so that entity's rule must judge the restore."""
    assert await async_setup_component(hass, "tag", {"tag": {}})
    await async_ws_command(hass, "tag/create", {"tag_id": "sticker-01", "name": "Front door"})
    er.async_get(hass).async_update_entity("tag.front_door", new_entity_id="tag.porch_sticker")
    await async_ws_command(hass, "tag/delete", {"tag_id": "sticker-01"})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "tag.porch_sticker", "read_only")
    record = SimpleNamespace(resource_type="helper", resource_id="tag:sticker-01",
                             before={"name": "Front door"}, after=None)
    ws = AsyncMock(wraps=async_ws_command)
    with patch("custom_components.phoenix_mcp.tools.helper.async_ws_command", ws):
        content, outcome, _resource = await async_restore_version(record, hass_admin_user.id, hass, data)
    assert outcome == "denied", content
    assert not any(call.args[1] == "tag/create" for call in ws.await_args_list)
    await data.rules.async_set(hass, "entities", "tag.porch_sticker", "confirm")
    content, outcome, _resource = await async_restore_version(record, hass_admin_user.id, hass, data)
    assert outcome == "allowed", content
    assert er.async_get(hass).async_get_entity_id("tag", "tag", "sticker-01") == "tag.porch_sticker"
    await async_ws_command(hass, "tag/delete", {"tag_id": "sticker-01"})


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_refusing_rule_blocks_config_flow_helper_settings_before_approval(
    hass: HomeAssistant, hass_admin_user, mode,
):
    """A config-flow helper's settings are not changed when its entity is Read-only or hidden."""
    entry = MockConfigEntry(
        domain="threshold", entry_id="rules-helper-settings", title="Rules threshold",
        options={"entity_id": "sensor.source", "hysteresis": 0.0},
    )
    entry.add_to_hass(hass)
    object.__setattr__(entry, "_supports_options", True)
    registry_entry = er.async_get(hass).async_get_or_create(
        "binary_sensor", "threshold", "rules-helper-settings", config_entry=entry,
        suggested_object_id="rules_threshold",
    )
    hass.states.async_set(registry_entry.entity_id, "off")
    hass.states.async_set("sensor.source", "20")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", registry_entry.entity_id, mode)
    access_key = _access_key("sensor")
    access_key.permissions.domains["binary_sensor"] = PermissionNode(state="YELLOW")

    async def _helper_integration(_hass: HomeAssistant, _domain):
        return MagicMock(integration_type="helper")

    with patch("custom_components.phoenix_mcp.tools.helper.async_get_integration", _helper_integration):
        content, outcome, _resource = await _call_tool(
            "set_helper_settings",
            {"entry_id": entry.entry_id, "settings": {"entity_id": "sensor.source", "hysteresis": 1.0}},
            access_key, hass, data,
        )
    assert outcome in {"denied", "not_found"}, content
    assert data.store.get_pending_approvals() == []
    assert entry.options["hysteresis"] == 0.0


@pytest.mark.parametrize("kind", ["sensor", "binary_sensor"])
async def test_the_template_menu_judges_the_domain_of_the_entity_it_will_create(hass: HomeAssistant, kind):
    """A template helper's chosen type decides which domain's rule refuses it."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", kind, "read_only")
    content, outcome, _ = await _call_tool("create_helper", {
        "helper_type": "template", "flow_steps": [
            {"step_id": "user", "data": {"next_step_id": kind}},
            {"step_id": kind, "data": {"name": "Rules Template", "state": "{{ 7 }}"}},
        ],
    }, _access_key(kind), hass, data)
    assert outcome in {"denied", "not_found"}, content
    assert data.store.get_pending_approvals() == []
    assert not hass.config_entries.async_entries("template")


@pytest.mark.parametrize("changed", [False, True])
async def test_a_template_restore_keeps_the_fingerprint_it_was_approved_under(hass: HomeAssistant, changed):
    """A Confirm-gated restore runs once approved, unless its entity turned Read-only while it waited."""
    from homeassistant.config_entries import SOURCE_USER

    from custom_components.phoenix_mcp.template_snapshots import template_snapshot

    assert await async_setup_component(hass, "homeassistant", {})
    flow = hass.config_entries.flow
    result = await flow.async_init("template", context={"source": SOURCE_USER})
    result = await flow.async_configure(result["flow_id"], {"next_step_id": "sensor"})
    result = await flow.async_configure(result["flow_id"], {"name": "Confirmed restore", "state": "{{ 7 }}"})
    await hass.async_block_till_done()
    entry = result["result"]
    snapshot = template_snapshot(hass, entry)
    hass.config_entries.async_update_entry(entry, options={**entry.options, "state": "{{ 8 }}"})
    data, access_key = _data(hass), _access_key("sensor")
    entity_id = snapshot["entities"][0]["entity_id"]
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    rid = await data.config_recovery.begin(f"config_entry:{entry.entry_id}", "edit", access_key.id, snapshot)
    await data.config_recovery.mark(rid, "verified")
    data.config_recovery.leave(rid)
    args = {"recovery_id": rid, "side": "before"}
    content, outcome, _ = await _call_tool("restore_configuration", args, access_key, hass, data)
    assert outcome == "allowed", content
    receipt = json.loads(content["content"][0]["text"])
    args.update({key: receipt[key] for key in ("snapshot_digest", "target_fingerprint")})
    _content, outcome, _ = await _call_tool("restore_configuration", args, access_key, hass, data)
    assert outcome == "pending_approval", _content
    [approval] = data.store.get_pending_approvals()
    if changed:
        await data.rules.async_set(hass, "entities", entity_id, "read_only")
    content, outcome, _ = await _approve(hass, data, access_key, approval)
    if changed:
        assert outcome in {"denied", "not_found"}, content
        assert entry.options["state"] == "{{ 8 }}"
        assert len(data.config_recovery.records()) == 1
    else:
        assert outcome == "allowed", content
        assert entry.options["state"] == "{{ 7 }}"
        assert data.config_recovery.records()[0]["phase"] == "verified"


async def test_an_allow_capability_with_no_confirm_rule_needs_no_template_approval(hass: HomeAssistant):
    """Rules elsewhere do not make a template helper's create, edit and restore ask."""
    data, access_key = _data(hass), _access_key("sensor", cap="allow")
    await data.rules.async_set(hass, "domains", "lock", "confirm")
    assert await async_setup_component(hass, "homeassistant", {})
    content, outcome, _ = await _call_tool("create_helper", {
        "helper_type": "template", "flow_steps": [
            {"step_id": "user", "data": {"next_step_id": "sensor"}},
            {"step_id": "sensor", "data": {"name": "Unruled helper", "state": "{{ 7 }}"}},
        ],
    }, access_key, hass, data)
    assert outcome == "allowed", content
    entry_id = json.loads(content["content"][0]["text"])["config_entry"]["entry_id"]
    content, outcome, _ = await _call_tool("set_helper_settings", {
        "entry_id": entry_id, "settings": {"state": "{{ 8 }}"},
    }, access_key, hass, data)
    assert outcome == "allowed", content
    rid = json.loads(content["content"][0]["text"])["recovery_id"]
    args = {"recovery_id": rid, "side": "before"}
    content, outcome, _ = await _call_tool("restore_configuration", args, access_key, hass, data)
    assert outcome == "allowed", content
    receipt = json.loads(content["content"][0]["text"])
    args.update({key: receipt[key] for key in ("snapshot_digest", "target_fingerprint")})
    content, outcome, _ = await _call_tool("restore_configuration", args, access_key, hass, data)
    assert outcome == "allowed", content
    assert hass.config_entries.async_get_entry(entry_id).options["state"] == "{{ 7 }}"
    assert data.store.get_pending_approvals() == []
