"""What an update's integration asks a person to do before it installs reaches the approval and the reply.

Core 2026.12 gives an update entity release-notes messages, translated by its own update/release_notes
command: the update component's "do not interrupt", and an integration's own, such as Z-Wave's
wake-up instructions for a sleeping device. They show only while an update is pending and only for an
entity that offers release notes. An update.install approval shows them in its preview, and the
reply after the install carries them. Older Core has none, and nothing changes.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import service

update_component = pytest.importorskip("homeassistant.components.update")
if not hasattr(update_component, "UpdateReleaseNotesMessage"):
    pytest.skip("this Home Assistant gives updates no release-notes messages", allow_module_level=True)

WAKE = "Press the button on the back three times."


class _Lock(update_component.UpdateEntity):
    """A battery lock's firmware update, as Z-Wave offers it for a sleeping device."""

    _attr_supported_features = (update_component.UpdateEntityFeature.INSTALL
                                | update_component.UpdateEntityFeature.RELEASE_NOTES)
    _attr_name = "Front lock firmware"

    def __init__(self, unique_id: str, *, latest: str = "2.0", notes: bool = True) -> None:
        self._attr_unique_id = unique_id
        self._attr_installed_version = "1.0"
        self._attr_latest_version = latest
        if not notes:
            self._attr_supported_features = update_component.UpdateEntityFeature.INSTALL
            self._attr_release_url = "https://example.com/lock/2.0"
            self._attr_release_summary = "Battery fixes."
        self._attr_release_notes_messages = (
            update_component.RELEASE_NOTES_MESSAGE_DO_NOT_INTERRUPT,
            update_component.UpdateReleaseNotesMessage(
                translation_domain="zwave_js", translation_key="sleeping_device_wakeup",
                translation_placeholders={"wakeup_instructions": WAKE}),
        )
        self.installed: list = []

    async def async_release_notes(self) -> str | None:
        return "<ha-alert alert-type='info'>Keep the lock powered.</ha-alert>\n## Fixes\n- The battery report <b>works</b>."

    async def async_install(self, version, backup, **kwargs) -> None:
        self.installed.append(version)


async def _updates(hass: HomeAssistant, *entities: _Lock) -> list[str]:
    from homeassistant.components.update.const import DOMAIN as UPDATE_DOMAIN
    from homeassistant.helpers.entity_component import EntityComponent

    assert await async_setup_component(hass, "update", {})
    component: EntityComponent = hass.data["entity_components"][UPDATE_DOMAIN]
    await component.async_add_entities(list(entities))
    await hass.async_block_till_done()
    return [entity.entity_id for entity in entities]


async def test_core_translates_each_message_for_a_pending_update(hass: HomeAssistant, hass_admin_user):
    [lock] = await _updates(hass, _Lock("lock"))
    messages = await service.update_messages(hass, [lock, "light.kitchen"])
    assert [item["entity_id"] for item in messages] == [lock, lock]
    assert messages[0]["severity"] == "warning" and messages[0]["message"]
    assert "sleeping device" in messages[1]["message"] and WAKE in messages[1]["message"]


async def test_no_pending_update_or_no_release_notes_means_no_messages(hass: HomeAssistant, hass_admin_user):
    current, silent = await _updates(hass, _Lock("current", latest="1.0"), _Lock("silent", notes=False))
    assert await service.update_messages(hass, [current, silent]) == []


async def test_the_approval_reads_notes_as_text_or_the_summary_and_link(hass: HomeAssistant, hass_admin_user):
    """As Home Assistant's install dialog: the notes, or without them the summary and a link."""
    lock, silent = await _updates(hass, _Lock("lock"), _Lock("silent", notes=False))
    rows = {row["entity_id"]: row for row in await service.update_reviews(hass, [lock, silent])}
    # Tags are dropped, an alert box keeps its words, and the Markdown stays for the panel to render.
    assert rows[lock]["notes"] == "Keep the lock powered.\n## Fixes\n- The battery report works."
    assert len(rows[lock]["messages"]) == 2 and "url" not in rows[lock]
    assert rows[silent] == {"entity_id": silent, "notes": "Battery fixes.", "url": "https://example.com/lock/2.0"}


async def test_long_notes_are_cut_and_a_secret_never_shown(hass: HomeAssistant, hass_admin_user):
    with patch.object(service, "UPDATE_NOTES_MAX_CHARS", 20):
        assert service._plain_notes("x" * 40).endswith("...")
    assert "hunter2" not in service._plain_notes("Set password: hunter2 in the options.")


async def test_reading_messages_is_bounded_and_never_fails(hass: HomeAssistant):
    async def slow(*_args):
        await asyncio.sleep(5)

    with patch.object(service, "async_ws_command", side_effect=slow), \
         patch.object(service, "UPDATE_MESSAGES_SECONDS", 0.05):
        assert await service.update_messages(hass, ["update.lock"]) == []


def _key(entity_id: str) -> AccessKeyRecord:
    return AccessKeyRecord(
        id="k", name="K", access_key_hash="x", created_at=utcnow(), created_by="a",
        permissions=PermissionTree(entities={entity_id: PermissionNode(state="GREEN")}),
        cap_restart="allow", cap_physical_control="allow", cap_search="allow",
    )


def _data(hass: HomeAssistant) -> tuple[PhoenixData, list]:
    pending: list = []
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.get_entity_hints.return_value = {}
    data = PhoenixData(store=store, audit=MagicMock(), rate_limiter=MagicMock())
    hass.data[DOMAIN] = data
    return data, pending


async def test_the_approval_shows_the_messages_before_anything_installs(hass: HomeAssistant, hass_admin_user):
    entity = _Lock("lock")
    [lock] = await _updates(hass, entity)
    data, pending = _data(hass)
    args = {"domain": "update", "service": "install", "entity_id": [lock]}
    result = await _call_tool("call_service", args, _key(lock), hass, data, "r1", None)
    assert result[1] == "pending_approval", result
    [row] = pending[0]["diff"]["preview"]["update_notes"]
    assert row["entity_id"] == lock and WAKE in row["messages"][1]["message"]
    assert "Fixes" in row["notes"]
    assert entity.installed == []


async def test_the_reply_after_the_install_carries_the_messages(hass: HomeAssistant, hass_admin_user):
    entity = _Lock("lock")
    [lock] = await _updates(hass, entity)
    data, _ = _data(hass)
    args = {"domain": "update", "service": "install", "entity_id": [lock]}
    content, outcome, _ = await service._execute_call_service(args, _key(lock), hass, data)
    assert outcome == "allowed", content
    body = json.loads(content["content"][0]["text"])
    assert entity.installed == [None]  # no version named: Core installs the latest
    assert WAKE in body["update_messages"][1]["message"]
    # The notes are outside text: they stay with the person who approves, never in the agent's reply.
    assert "Fixes" not in json.dumps(body)


async def test_any_other_call_reads_no_release_notes(hass: HomeAssistant):
    with patch.object(service, "update_reviews", AsyncMock(return_value=[])) as read:
        await service._build_diff_with_update_messages(
            {"domain": "update", "service": "install", "entity_id": []}, SimpleNamespace(), hass, [])
    read.assert_awaited_once()
    diff = service._build_diff_call_service({"domain": "light", "service": "turn_on"}, _key("light.x"), hass)
    assert "update_notes" not in diff["preview"]
