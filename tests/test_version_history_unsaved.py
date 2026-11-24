"""A write whose version history was not saved says so in its reply, once, and still succeeds."""

from __future__ import annotations

import asyncio
import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from homeassistant.util.file import WriteError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.durable_storage import DurableStorageError, ReportingStore
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.tool_common import HISTORY_NOT_SAVED, with_history_warning
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.version_store import VersionStore

_WRITE = "homeassistant.helpers.storage.Store._async_write_data"


def _key(*, cap: str = "allow") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="history-test", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_registry_write=cap,
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
    )


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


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


@pytest.fixture
def lights(hass: HomeAssistant) -> list[str]:
    entry = MockConfigEntry(domain="test_integration", entry_id="history")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    ids = []
    for name in ("one", "two", "three"):
        entity = registry.async_get_or_create(
            "light", "test_integration", f"history-{name}", config_entry=entry, suggested_object_id=f"history_{name}",
        )
        hass.states.async_set(entity.entity_id, "off")
        ids.append(entity.entity_id)
    return ids


def _reporting_versions(hass: HomeAssistant) -> VersionStore:
    return VersionStore(ReportingStore(hass, 1, "phoenix_mcp_history_test", private=True, atomic_writes=True))


async def test_a_real_store_that_cannot_write_reaches_the_reply(hass: HomeAssistant, lights) -> None:
    """Home Assistant's own Store logs a failed write; the history store must raise it instead."""
    one = lights[0]
    data = await _data(hass)
    data.versions = _reporting_versions(hass)
    with patch(_WRITE, AsyncMock(side_effect=WriteError("disk full"))):
        content, outcome, _ = await _call_tool(
            "set_entity", {"entity_id": one, "changes": {"hidden": True}}, _key(), hass, data,
        )
    assert outcome == "allowed" and not content.get("isError")
    assert _body(content)["warnings"].count(HISTORY_NOT_SAVED) == 1
    # The change itself was applied.
    assert er.async_get(hass).async_get(one).hidden_by is not None


async def test_a_saved_history_adds_no_warning(hass: HomeAssistant, lights) -> None:
    data = await _data(hass)
    data.versions = _reporting_versions(hass)
    with patch(_WRITE, AsyncMock()):
        content, outcome, _ = await _call_tool(
            "set_entity", {"entity_id": lights[0], "changes": {"hidden": True}}, _key(), hass, data,
        )
    assert outcome == "allowed"
    assert HISTORY_NOT_SAVED not in json.dumps(content)
    assert data.versions.list_recent()[0].resource_id == lights[0]


async def test_a_batch_warns_once_however_many_entities_changed(hass: HomeAssistant, lights) -> None:
    one, two, three = lights
    data = await _data(hass)
    data.versions._store.async_save.side_effect = DurableStorageError("Critical storage could not be written.")
    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": [one, two, three], "changes": {"hidden": True}}, _key(), hass, data,
    )
    body = _body(content)
    assert outcome == "allowed" and body["succeeded"] == 3
    assert body["warnings"].count(HISTORY_NOT_SAVED) == 1
    assert json.dumps(content).count(HISTORY_NOT_SAVED) == 1


async def test_an_approved_write_carries_the_warning_to_the_approval_result(hass: HomeAssistant, lights) -> None:
    data = await _data(hass)
    data.versions._store.async_save.side_effect = DurableStorageError("Critical storage could not be written.")
    content, outcome, _ = await async_execute_approved_tool(
        "set_entity", {"entity_id": lights[0], "hidden": True}, _key(cap="confirm"), hass, data,
    )
    assert outcome == "allowed", content
    assert _body(content)["warnings"].count(HISTORY_NOT_SAVED) == 1


async def test_a_record_that_could_not_be_made_warns_too(hass: HomeAssistant, lights) -> None:
    data = await _data(hass)
    with patch.object(data.versions, "record", AsyncMock(side_effect=ValueError("unknown resource_type"))):
        content, outcome, _ = await _call_tool(
            "set_entity", {"entity_id": lights[0], "changes": {"hidden": True}}, _key(), hass, data,
        )
    assert outcome == "allowed"
    assert _body(content)["warnings"] == [HISTORY_NOT_SAVED]


def test_the_warning_joins_existing_warnings_or_becomes_a_text_line() -> None:
    body = {"content": [{"type": "text", "text": json.dumps({"ok": True, "warnings": ["earlier"]})}]}
    joined, _, _ = with_history_warning((body, "allowed", "x"), ["x"])
    assert json.loads(joined["content"][0]["text"])["warnings"] == ["earlier", HISTORY_NOT_SAVED]
    plain = {"content": [{"type": "text", "text": "Done."}]}
    lined, _, _ = with_history_warning((plain, "allowed", "x"), ["x"])
    assert lined["content"][-1] == {"type": "text", "text": HISTORY_NOT_SAVED}
    assert with_history_warning((plain, "allowed", "x"), [])[0] is plain


async def test_a_rename_or_wipe_whose_save_fails_only_logs(hass: HomeAssistant, caplog) -> None:
    versions = _reporting_versions(hass)
    await versions.record(resource_type="entity", resource_id="light.old", action="edit",
                          before={}, after={"hidden": True}, persist=False)
    with patch(_WRITE, AsyncMock(side_effect=WriteError("disk full"))):
        assert await versions.async_rename_resource("entity", "light.old", "light.new") == 1
        await versions.async_wipe()
    assert "could not be saved" in caplog.text
    assert len(versions) == 0
