"""A flow that finishes by opening another (next_flow): Phoenix closes it and says how to run it."""

from __future__ import annotations

import asyncio
import json
from typing import Any
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.config_entries import SOURCE_USER, ConfigSubentryFlow, FlowType, OptionsFlow
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockModule, mock_integration, mock_platform

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.tool_dispatch import async_execute_approved_tool
from custom_components.phoenix_mcp.tools.flow_driver import follow_up_flow
from custom_components.phoenix_mcp.version_store import VersionStore


class _Observation(ConfigSubentryFlow):
    async def async_step_user(self, user_input: Any = None) -> Any:
        return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required("entity_id"): str}))


class _Options(OptionsFlow):
    async def async_step_init(self, user_input: Any = None) -> Any:
        return self.async_show_form(step_id="init", data_schema=vol.Schema({vol.Optional("level"): int}))


def _flow_class(follow: str) -> type[config_entries.ConfigFlow]:
    """A one-form helper flow that, once its entry exists, opens a follow-up flow of ``follow``."""

    class Flow(config_entries.ConfigFlow):
        VERSION = 1

        @classmethod
        def async_get_supported_subentry_types(cls, entry: Any) -> dict[str, type[ConfigSubentryFlow]]:
            return {"observation": _Observation}

        @staticmethod
        def async_get_options_flow(entry: Any) -> OptionsFlow:
            return _Options()

        async def async_step_user(self, user_input: Any = None) -> Any:
            if user_input is None:
                return self.async_show_form(step_id="user", data_schema=vol.Schema({vol.Required("name"): str}),
                                            last_step=True)
            if follow == FlowType.CONFIG_FLOW:
                other = await self.hass.config_entries.flow.async_init("followother", context={"source": SOURCE_USER})
                return self.async_create_entry(title=user_input["name"], data={},
                                               next_flow=(FlowType.CONFIG_FLOW, other["flow_id"]))
            return self.async_create_entry(title=user_input["name"], data={})

        async def async_on_create_entry(self, result: Any) -> Any:
            entry_id = result["result"].entry_id
            if follow == FlowType.CONFIG_SUBENTRIES_FLOW:
                opened = await self.hass.config_entries.subentries.async_init(
                    (entry_id, "observation"), context={"source": SOURCE_USER})
                result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, opened["flow_id"])
            elif follow == FlowType.OPTIONS_FLOW:
                opened = await self.hass.config_entries.options.async_init(entry_id)
                result["next_flow"] = (FlowType.OPTIONS_FLOW, opened["flow_id"])
            return result

    return Flow


class _Other(config_entries.ConfigFlow):
    async def async_step_user(self, user_input: Any = None) -> Any:
        return self.async_show_form(step_id="user")


@pytest.fixture
def helper(hass: HomeAssistant, monkeypatch):
    """Register the helper integration 'follow' whose flow opens the follow-up flow of a given type."""
    async def setup_entry(hass: HomeAssistant, entry: Any) -> None:
        # The helper's one entity, as a real helper integration's platform would register it.
        er.async_get(hass).async_get_or_create("sensor", entry.domain, entry.entry_id, config_entry=entry,
                                               suggested_object_id="watcher")

    def register(follow: str) -> None:
        for domain, flow in (("follow", _flow_class(follow)), ("followother", _Other)):
            mock_integration(hass, MockModule(domain, async_setup_entry=setup_entry, partial_manifest={
                "integration_type": "helper", "config_flow": True}))
            mock_platform(hass, f"{domain}.config_flow", None)
            monkeypatch.setitem(config_entries.HANDLERS, domain, flow)
    return register


def _open(hass: HomeAssistant) -> int:
    return sum(len(manager.async_progress()) for manager in (
        hass.config_entries.flow, hass.config_entries.options, hass.config_entries.subentries))


async def _create(hass: HomeAssistant) -> Any:
    result = await hass.config_entries.flow.async_init("follow", context={"source": SOURCE_USER})
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Watcher"})


async def test_a_subentry_follow_up_is_closed_and_named(hass: HomeAssistant, helper) -> None:
    helper(FlowType.CONFIG_SUBENTRIES_FLOW)
    result = await _create(hass)
    assert result["next_flow"][0] == FlowType.CONFIG_SUBENTRIES_FLOW and _open(hass) == 1
    follow_up = follow_up_flow(hass, result)
    assert follow_up["continue_with"] == {"tool": "set_integration_subentry", "arguments": {
        "entry_id": result["result"].entry_id, "subentry_type": "observation"}}
    assert _open(hass) == 0


async def test_an_options_follow_up_is_closed_and_named(hass: HomeAssistant, helper) -> None:
    helper(FlowType.OPTIONS_FLOW)
    result = await _create(hass)
    follow_up = follow_up_flow(hass, result)
    assert follow_up["continue_with"] == {"tool": "set_helper_settings",
                                          "arguments": {"entry_id": result["result"].entry_id}}
    assert "get_helper_settings" in follow_up["note"]
    assert _open(hass) == 0


async def test_another_config_flow_is_closed_and_left_to_home_assistant(hass: HomeAssistant, helper) -> None:
    helper(FlowType.CONFIG_FLOW)
    result = await _create(hass)
    follow_up = follow_up_flow(hass, result)
    assert follow_up["type"] == "config_flow" and follow_up["domain"] == "followother"
    assert "continue_with" not in follow_up and "Devices & services" in follow_up["note"]
    assert _open(hass) == 0


async def test_no_follow_up_means_nothing(hass: HomeAssistant) -> None:
    assert follow_up_flow(hass, {"type": "create_entry"}) is None


async def test_create_helper_reports_the_follow_up(hass: HomeAssistant, helper) -> None:
    """The approved create_helper path, end to end through Home Assistant's own flow manager."""
    helper(FlowType.CONFIG_SUBENTRIES_FLOW)
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    history = MagicMock()
    history.async_save = AsyncMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=await async_setup_mesa(hass, "off"), versions=VersionStore(history))
    hass.data[DOMAIN] = data
    key = AccessKeyRecord(id=str(uuid.uuid4()), name="follow-test", access_key_hash="x", created_at=utcnow(),
                          created_by="test", cap_helper_write="confirm",
                          permissions=PermissionTree(domains={"sensor": PermissionNode(state="GREEN")}))
    content, outcome, _ = await async_execute_approved_tool(
        "create_helper", {"helper_type": "follow", "flow_steps": [{"step_id": "user", "data": {"name": "Watcher"}}]},
        key, hass, data,
    )
    assert outcome == "allowed", content
    body = json.loads(content["content"][0]["text"])
    entry_id = body["config_entry"]["entry_id"]
    assert body["next_flow"]["continue_with"] == {"tool": "set_integration_subentry", "arguments": {
        "entry_id": entry_id, "subentry_type": "observation"}}
    assert _open(hass) == 0
