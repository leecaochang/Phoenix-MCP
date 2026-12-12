"""Which dashboard an agent means when the operator names none.

Home Assistant opens the system default panel, while omitting url_path addresses the built-in
Overview. list_dashboards reports the former, and the dashboard tools and the Agent Chat prompt
send an agent there instead of to the Overview.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.components.frontend.storage import async_setup_frontend_storage, async_system_store
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import agent_turn
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionTree
from custom_components.phoenix_mcp.tool_defs import _ENTITY_TOOL_DEFS, _SYSTEM_TOOL_DEFS
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools.lovelace import _no_stored_config_message
from custom_components.phoenix_mcp.ws_dispatch import async_ws_command

DASHBOARD_TOOLS = (
    "get_dashboard_config", "set_dashboard_config", "add_dashboard_card", "edit_dashboard_card",
    "delete_dashboard_card", "patch_dashboard",
)


def _key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={}), cap_lovelace_write="allow",
    )


async def _listed(hass) -> dict:
    content, outcome, _ = await _call_tool("list_dashboards", {}, _key(), hass, MagicMock())
    assert outcome == "allowed"
    return json.loads(content["content"][0]["text"])


async def _set_default_panel(hass, panel) -> None:
    store = await async_system_store(hass)
    store.data["core"] = {} if panel is None else {"default_panel": panel}


@pytest.fixture
async def boards(hass, hass_admin_user):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    await async_setup_frontend_storage(hass)
    return await async_ws_command(hass, "lovelace/dashboards/create", {"url_path": "dashboard-main", "title": "Main"})


async def test_the_default_dashboard_is_the_one_home_assistant_opens(hass, boards):
    await _set_default_panel(hass, "dashboard-main")
    body = await _listed(hass)
    assert body["default_dashboard"] == "dashboard-main"
    assert [row["url_path"] for row in body["dashboards"]] == ["dashboard-main"]


@pytest.mark.parametrize("panel", [None, "lovelace"])
async def test_an_unset_default_is_the_built_in_overview(hass, boards, panel):
    await _set_default_panel(hass, panel)
    body = await _listed(hass)
    assert body["default_dashboard"] is None
    assert "built-in Overview" in body["default_dashboard_note"]


@pytest.mark.parametrize("panel", ["energy", "gone-board", 7])
async def test_a_default_that_is_no_listed_dashboard_is_not_reported(hass, boards, panel):
    await _set_default_panel(hass, panel)
    body = await _listed(hass)
    assert "default_dashboard" not in body and "default_dashboard_note" not in body


@pytest.mark.fail_open("the default dashboard read fails because frontend storage is not set up")
async def test_an_unreadable_default_is_left_out_not_guessed(hass, hass_admin_user):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    body = await _listed(hass)
    assert "default_dashboard" not in body
    assert body["dashboards"] == []


def test_the_overview_error_sends_the_agent_to_the_default_dashboard():
    text = _no_stored_config_message(None)
    assert "built-in Overview" in text and "list_dashboards" in text and "default_dashboard" in text
    assert "DEFAULT" not in _no_stored_config_message("dashboard-main")


def _description(name: str) -> str:
    return next(d["description"] for d in (*_ENTITY_TOOL_DEFS, *_SYSTEM_TOOL_DEFS) if d["name"] == name)


@pytest.mark.parametrize("name", DASHBOARD_TOOLS)
def test_every_dashboard_tool_says_what_omitting_url_path_means(name):
    text = _description(name)
    assert "Omit url_path only for the built-in Overview" in text, name
    assert "list_dashboards and use its default_dashboard" in text, name
    assert "for the default dashboard" not in text, name


def test_list_dashboards_describes_the_default_it_reports():
    text = _description("list_dashboards")
    assert "default_dashboard" in text and "built-in Overview" in text


def test_a_new_card_is_told_to_match_its_neighbors():
    text = _description("add_dashboard_card")
    assert "Unless the operator names a card type" in text
    assert "use their card type and style" in text


def test_agent_chat_keeps_card_source_out_of_the_chat_and_defaults_the_dashboard():
    prompt = agent_turn._AGENT_CHAT_ADDENDUM
    assert "Never paste the card's YAML or a plan for it into the chat unless the operator asks for the YAML" in prompt
    assert "gets the change sent for review" in prompt
    assert "use the default_dashboard that list_dashboards reports, and say which one you used" in prompt
    assert "match the type and style of the cards beside the new one" in prompt
