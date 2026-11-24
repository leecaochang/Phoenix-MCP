"""list_integrations marks an entry waiting for a new sign-in, and only an entry the key already sees."""

from __future__ import annotations

import json
from typing import Any
import uuid
from unittest.mock import MagicMock

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_config_flow, mock_integration, mock_platform

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool


class ReauthFlow(config_entries.ConfigFlow):
    VERSION = 1

    async def async_step_reauth(self, entry_data: Any) -> Any:
        return self.async_show_form(step_id="reauth_confirm")

    async def async_step_reauth_confirm(self, user_input: Any = None) -> Any:
        return self.async_abort(reason="not_now")


def _key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="reauth-test", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_integration_write="confirm",
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
    )


def _entry_with(hass: HomeAssistant, domain: str, title: str, entity_domain: str) -> MockConfigEntry:
    entry = MockConfigEntry(domain=domain, title=title)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create(entity_domain, domain, title, config_entry=entry)
    return entry


async def test_an_entry_waiting_for_a_new_sign_in_is_marked(hass: HomeAssistant) -> None:
    mock_integration(hass, MockModule("cloudy"))
    mock_platform(hass, "cloudy.config_flow", None)
    signed_out = _entry_with(hass, "cloudy", "Signed out", "light")
    fine = _entry_with(hass, "cloudy", "Fine", "light")
    hidden = _entry_with(hass, "cloudy", "Hidden", "lock")
    with mock_config_flow("cloudy", ReauthFlow):
        signed_out.async_start_reauth(hass)
        hidden.async_start_reauth(hass)
        await hass.async_block_till_done()
        reauth = [flow for flow in hass.config_entries.flow.async_progress()
                  if flow["context"].get("source") == config_entries.SOURCE_REAUTH]
        assert {flow["context"]["entry_id"] for flow in reauth} == {signed_out.entry_id, hidden.entry_id}

        content, outcome, _ = await _call_tool("list_integrations", {"domain": "cloudy"}, _key(), hass,
                                               PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock()))
    rows = {row["entry_id"]: row for row in json.loads(content["content"][0]["text"])["integrations"]}
    assert outcome == "allowed"
    assert rows[signed_out.entry_id]["reauth_needed"] is True
    assert "reauth_needed" not in rows[fine.entry_id]
    # An entry the key cannot see stays out entirely, its sign-in state with it.
    assert hidden.entry_id not in rows
    # Nothing about the flow itself is returned.
    assert reauth[0]["flow_id"] not in content["content"][0]["text"]
