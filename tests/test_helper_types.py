"""list_helpers with available_types lists every helper type create_helper takes, as Home Assistant's
Create helper dialog offers them, read from the installed Core.

Storage helpers keep the names create_helper gives them; config-flow helpers come from Core's
integration descriptions, each one only if create_helper would take it, so OTP, which needs an
interactive step, stays out. Each type has its English name and Core's categories, named where Core
ships category names; a category keeps one of them.
"""

from __future__ import annotations

import json
import uuid

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord
from custom_components.phoenix_mcp.const import STORAGE_HELPER_TYPES
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import helper


def _key(**caps: str) -> AccessKeyRecord:
    caps.setdefault("cap_registry_read", "allow")
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u", **caps)


async def _types(hass: HomeAssistant, **args) -> tuple[dict, str]:
    content, outcome, _ = await _call_tool("list_helpers", {"available_types": True, **args}, _key(), hass, None, "r", None)
    return json.loads(content["content"][0]["text"]), outcome


async def test_every_type_create_helper_takes_is_listed_with_its_kind(hass: HomeAssistant):
    body, outcome = await _types(hass)
    assert outcome == "allowed"
    rows = {row["helper_type"]: row for row in body["helper_types"]}
    assert STORAGE_HELPER_TYPES <= set(rows)
    assert all(rows[domain]["kind"] == "storage" for domain in STORAGE_HELPER_TYPES)
    for domain in ("derivative", "template", "mold_indicator", "history_stats", "utility_meter"):
        assert rows[domain]["kind"] == "config_flow", domain
        assert await helper._is_config_flow_helper(hass, domain)
    # A generated one-time password needs a code typed in a later step, so create_helper refuses it.
    assert "otp" not in rows
    assert rows["derivative"]["name"] == "Derivative sensor"  # Core's own title for it
    if rows["derivative"]["categories"]:  # Core names categories from 2026.11
        assert rows["derivative"]["categories"] == ["helpers.calculate_value"]
        assert rows["input_number"]["categories"] == ["helpers.store_value"]


async def test_every_config_flow_type_listed_is_one_create_helper_takes(hass: HomeAssistant):
    body, _ = await _types(hass)
    for row in body["helper_types"]:
        if row["kind"] == "config_flow":
            assert await helper._is_config_flow_helper(hass, row["helper_type"]), row


async def test_categories_are_named_where_core_ships_their_names(hass: HomeAssistant):
    body, _ = await _types(hass)
    if not body["categories"]:
        pytest.skip("this Home Assistant gives helpers no categories")
    names = helper._category_names()
    if not names:  # Core before 2026.11 ships no category names; the ids stand in
        assert body["categories"]["helpers.calculate_value"] == "helpers.calculate_value"
        return
    assert body["categories"]["helpers.calculate_value"] == "Calculate a value"
    assert body["categories"]["helpers.store_value"] == "Store a value"


async def test_a_category_keeps_its_types_by_id_or_last_part(hass: HomeAssistant):
    if not (await _types(hass))[0]["categories"]:
        pytest.skip("this Home Assistant gives helpers no categories")
    by_part, _ = await _types(hass, category="calculate_value")
    by_id, _ = await _types(hass, category="helpers.calculate_value")
    assert by_part == by_id
    kinds = {row["helper_type"] for row in by_part["helper_types"]}
    assert "derivative" in kinds and "input_number" not in kinds
    assert all("helpers.calculate_value" in row["categories"] for row in by_part["helper_types"])
    # Each listed type's other categories are named too.
    assert "helpers.calculate_value" in by_part["categories"]
    nothing, outcome = await _types(hass, category="no_such_category")
    assert outcome == "allowed" and nothing == {"helper_types": [], "categories": {}}


async def test_listing_types_needs_registry_read_and_a_string_category(hass: HomeAssistant):
    denied = await _call_tool("list_helpers", {"available_types": True}, _key(cap_registry_read="deny"), hass, None, "r", None)
    assert denied[1] == "denied"
    wrong = await _call_tool("list_helpers", {"available_types": True, "category": 3}, _key(), hass, None, "r", None)
    assert wrong[1] == "invalid_request"
