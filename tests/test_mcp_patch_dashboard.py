"""Tests for patch_dashboard, the path-addressed single-value dashboard write.

set_dashboard_config needs the WHOLE layout, but a read of that layout is lossy:
entities the access key cannot resolve are redacted, as are ghosts (absent from both
hass.states and the registry). A dashboard with a few dead references therefore
cannot be written back without persisting the placeholder over them. Patching
never resends untouched bytes, and the sentinel guard refuses a placeholder value.

Also covers views[].badges[], which the card ops cannot address at all.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import REDACTION_SENTINEL
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tool_common import resolve_json_path, redaction_sentinel_path
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_get_lovelace_config, async_save_lovelace_config
from tests.runtime_fixtures import with_expected_hash


def _access_key(**caps) -> AccessKeyRecord:
    base = {"cap_lovelace_write": "allow"}
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u", permissions=PermissionTree(domains={}), **base,
    )


def _data() -> tuple[PhoenixData, VersionStore]:
    versions = VersionStore()
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=versions)
    return data, versions


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _text(content: dict) -> str:
    return content["content"][0]["text"]


async def _call(args, access_key=None, hass=None, data=None):
    args = dict(args)
    change = {"path": args.pop("path"), "kind": args.pop("op", "set")}
    if "value" in args:
        change["value"] = args.pop("value")
    if "url_path" in args:
        args["target"] = {"url_path": args.pop("url_path")}
    args["changes"] = [change]
    if hass is not None:
        # The agent's read of the layout, for every call that is not about the hash itself.
        args = await with_expected_hash(hass, "patch_dashboard", args)
    return await _call_tool(
        "patch_dashboard", args, access_key, hass, data if data is not None else MagicMock())


# A layout with a view-level badge (no card op can reach it) whose visibility
# names an entity that no longer exists.
LAYOUT = {
    "views": [
        {
            "title": "Home",
            "badges": [
                {"type": "entity", "entity": "sensor.old_remaining", "name": "Laundry"},
            ],
            "cards": [{"type": "markdown", "content": "a"}],
        }
    ]
}


@pytest.fixture
async def lovelace_env(hass: HomeAssistant):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    entry = MockConfigEntry(domain="test_integration", entry_id="e1")
    entry.add_to_hass(hass)
    e = er.async_get(hass).async_get_or_create(
        "light", "test_integration", "uid_k", config_entry=entry, suggested_object_id="kitchen")
    hass.states.async_set(e.entity_id, "on", {})
    return hass, e.entity_id


async def _seed(hass, config=None):
    await async_save_lovelace_config(hass, None, config or json.loads(json.dumps(LAYOUT)))


class TestPathResolution:
    """resolve_json_path is surface-agnostic, so it is tested directly."""

    def test_resolves_a_nested_leaf(self):
        root = {"views": [{"badges": [{"entity": "x"}]}]}
        container, key, reason = resolve_json_path(root, ["views", 0, "badges", 0, "entity"])
        assert reason is None and container["entity"] == "x" and key == "entity"

    def test_missing_parent_is_refused_not_created(self):
        root = {"views": []}
        container, _key, reason = resolve_json_path(root, ["views", 0, "badges", 0])
        assert container is None and "segment 1" in reason
        assert root == {"views": []}  # nothing was built along the way

    def test_negative_index_refused(self):
        """Python would accept -1; a stale read computing it edits the wrong end."""
        root = {"views": [{"badges": [{"entity": "x"}]}]}
        container, _key, reason = resolve_json_path(root, ["views", -1, "badges", 0])
        assert container is None and reason is not None

    def test_bool_is_not_an_index(self):
        """bool subclasses int, so True must not silently address element 1."""
        root = {"views": [{"a": 1}, {"b": 2}]}
        container, _key, reason = resolve_json_path(root, ["views", True, "b"])
        assert container is None and reason is not None

    def test_empty_or_wrong_shaped_path(self):
        for bad in ([], None, "views.0", {"a": 1}):
            container, _key, reason = resolve_json_path({"views": []}, bad)
            assert container is None and reason is not None

    def test_type_mismatch_is_named(self):
        root = {"views": [{"badges": []}]}
        _c, _k, reason = resolve_json_path(root, ["views", "0", "badges"])
        assert "integer" in reason


class TestRedactionSentinelDetection:
    def test_finds_nested_sentinel_and_reports_its_path(self):
        value = {"visibility": [{"condition": "state", "entity": REDACTION_SENTINEL}]}
        assert redaction_sentinel_path(value) == ["visibility", 0, "entity"]

    def test_finds_a_sentinel_used_as_a_key(self):
        assert redaction_sentinel_path({REDACTION_SENTINEL: 1}) == [REDACTION_SENTINEL]

    def test_clean_value_returns_none(self):
        assert redaction_sentinel_path({"entity": "sensor.real", "n": [1, 2]}) is None

    def test_bare_string_at_the_root(self):
        assert redaction_sentinel_path(REDACTION_SENTINEL) == []


class TestPatchDashboard:
    async def test_deny_without_cap_never_echoes_the_payload(self, hass, lovelace_env):
        """A denied access key learns nothing about its own arguments."""
        h, _l = lovelace_env
        await _seed(h)
        content, outcome, _ = await _call(
            {"path": ["views", 0, "badges", 0, "entity"], "value": "sensor.new"},
            _access_key(cap_lovelace_write="deny"), h)
        assert outcome == "denied"
        assert "sensor.new" not in _text(content)

    async def test_sets_a_view_level_badge(self, hass, lovelace_env):
        """The exact thing no card op can reach."""
        h, _l = lovelace_env
        await _seed(h)
        data, versions = _data()
        content, outcome, _ = await _call(
            {"path": ["views", 0, "badges", 0, "entity"], "value": "sensor.new_remaining"},
            _access_key(), h, data)
        assert outcome == "allowed"
        stored = await async_get_lovelace_config(h, None)
        assert stored["views"][0]["badges"][0]["entity"] == "sensor.new_remaining"
        # Everything else is byte-identical: nothing untouched was resent.
        assert stored["views"][0]["cards"] == LAYOUT["views"][0]["cards"]
        assert stored["views"][0]["badges"][0]["name"] == "Laundry"
        body = _json(content)
        assert body["saved"] is True and body["verified"] is True
        assert body["changes"] == [{"op": "set", "path": "views[0].badges[0].entity"}]
        assert body["content_hash"] == content_hash(stored)
        hist = versions.list_for("dashboard", "lovelace")
        assert len(hist) == 1 and hist[0].summary == "set views[0].badges[0].entity"

    async def test_refuses_a_value_carrying_the_redaction_sentinel(self, hass, lovelace_env):
        """A value carrying the redaction sentinel is refused.

        A caller that reads a layout and hands part of it back would otherwise
        persist the placeholder over real configuration, silently and
        irreversibly (the original entity id is gone from the stored config).
        """
        h, _l = lovelace_env
        await _seed(h)
        before = await async_get_lovelace_config(h, None)
        content, outcome, _ = await _call(
            {"path": ["views", 0, "badges", 0],
             "value": {"type": "entity", "entity": "sensor.ok",
                       "visibility": [{"condition": "state", "entity": REDACTION_SENTINEL}]}},
            _access_key(), h, _data()[0])
        assert outcome == "invalid_request"
        message = _text(content)
        assert REDACTION_SENTINEL in message
        assert "visibility[0].entity" in message  # names where to look
        assert await async_get_lovelace_config(h, None) == before  # nothing written

    async def test_append_to_a_list(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        _content, outcome, _ = await _call(
            {"path": ["views", 0, "badges"], "op": "append",
             "value": {"type": "entity", "entity": "sensor.second"}},
            _access_key(), h, _data()[0])
        assert outcome == "allowed"
        badges = (await async_get_lovelace_config(h, None))["views"][0]["badges"]
        assert len(badges) == 2 and badges[1]["entity"] == "sensor.second"

    async def test_append_requires_a_list(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        content, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "op": "append", "value": "x"},
            _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "list" in _text(content)

    async def test_remove_drops_the_leaf(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        _content, outcome, _ = await _call(
            {"path": ["views", 0, "badges", 0], "op": "remove"}, _access_key(), h, _data()[0])
        assert outcome == "allowed"
        assert (await async_get_lovelace_config(h, None))["views"][0]["badges"] == []

    async def test_remove_needs_no_value(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "op": "remove"}, _access_key(), h, _data()[0])
        assert outcome == "allowed"
        assert "title" not in (await async_get_lovelace_config(h, None))["views"][0]

    async def test_set_adds_a_key_the_card_lacks(self, hass, lovelace_env):
        """Giving a found card an option it does not have yet is the common case."""
        h, _l = lovelace_env
        await _seed(h)
        data, versions = _data()
        content, outcome, _ = await _call(
            {"path": ["views", 0, "cards", 0, "tap_action"], "value": {"action": "more-info"}}, _access_key(), h, data)
        assert outcome == "allowed", content
        assert (await async_get_lovelace_config(h, None))["views"][0]["cards"][0]["tap_action"] == {"action": "more-info"}
        assert len(versions.list_for("dashboard", "lovelace")) == 1

    @pytest.mark.parametrize("op,value", [("remove", None), ("append", "x")])
    async def test_remove_or_append_at_a_missing_key_is_refused(self, hass, lovelace_env, op, value):
        h, _l = lovelace_env
        await _seed(h)
        before = await async_get_lovelace_config(h, None)
        args = {"path": ["views", 0, "cards", 0, "tap_action"], "op": op}
        if value is not None:
            args["value"] = value
        content, outcome, _ = await _call(args, _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "does not exist" in _text(content)
        assert await async_get_lovelace_config(h, None) == before

    async def test_set_requires_a_value(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        content, outcome, _ = await _call(
            {"path": ["views", 0, "title"]}, _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "value is required" in _text(content)

    async def test_setting_null_is_not_the_same_as_omitting_value(self, hass, lovelace_env):
        """An explicit null is a real value; only an ABSENT key is 'no value'."""
        h, _l = lovelace_env
        await _seed(h)
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "value": None}, _access_key(), h, _data()[0])
        assert outcome == "allowed"
        assert (await async_get_lovelace_config(h, None))["views"][0]["title"] is None

    async def test_bad_path_writes_nothing(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        before = await async_get_lovelace_config(h, None)
        content, outcome, _ = await _call(
            {"path": ["views", 0, "sections", 3, "cards"], "value": []}, _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "does not exist" in _text(content)
        assert await async_get_lovelace_config(h, None) == before

    async def test_stale_expected_hash_is_refused(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "value": "New", "expected_hash": "0" * 64},
            _access_key(), h, _data()[0])
        assert outcome == "invalid_request"
        assert (await async_get_lovelace_config(h, None))["views"][0]["title"] == "Home"

    async def test_matching_expected_hash_applies(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        current = await async_get_lovelace_config(h, None)
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "value": "New",
             "expected_hash": content_hash(current)},
            _access_key(), h, _data()[0])
        assert outcome == "allowed"

    @pytest.mark.parametrize("expected", [None, "", "   ", 7])
    async def test_a_patch_without_the_layout_hash_is_refused_before_anything_is_written(
            self, hass, lovelace_env, expected):
        """The hash of the agent's read is required, so a patch cannot land on a layout it never saw."""
        h, _l = lovelace_env
        await _seed(h)
        args = {"changes": [{"path": ["views", 0, "title"], "kind": "set", "value": "New"}]}
        if expected is not None:
            args["expected_hash"] = expected
        content, outcome, _ = await _call_tool("patch_dashboard", args, _access_key(), h, _data()[0])
        assert outcome == "invalid_request"
        assert "expected_hash" in _text(content)
        assert await async_get_lovelace_config(h, None) == LAYOUT

    async def test_chained_hash_lets_a_second_patch_skip_the_re_read(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        content, _o, _r = await _call(
            {"path": ["views", 0, "title"], "value": "One"}, _access_key(), h, _data()[0])
        chained = _json(content)["content_hash"]
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "badges", 0, "name"], "value": "Two",
             "expected_hash": chained},
            _access_key(), h, _data()[0])
        assert outcome == "allowed"

    async def test_auto_generated_dashboard_is_refused(self, hass, lovelace_env):
        """No stored config to patch; steer to set_dashboard_config instead."""
        h, _l = lovelace_env
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "value": "x"}, _access_key(), h, _data()[0])
        assert outcome == "invalid_request"

    async def test_wrong_shaped_op_is_refused_without_writing(self, hass, lovelace_env):
        """Malformed change kinds must not silently select another operation."""
        h, _l = lovelace_env
        await _seed(h)
        _c, outcome, _ = await _call(
            {"path": ["views", 0, "title"], "op": ["remove"], "value": "Kept"},
            _access_key(), h, _data()[0])
        assert outcome == "invalid_request"
        assert await async_get_lovelace_config(h, None) == LAYOUT


class TestPatchDashboardSeveralChanges:
    async def test_several_changes_apply_in_order_under_one_write(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        data, versions = _data()
        content, outcome, _ = await _call_tool("patch_dashboard", await with_expected_hash(h, "patch_dashboard", {"changes": [
            {"path": ["views", 0, "badges", 0, "entity"], "kind": "set", "value": "sensor.new_remaining"},
            {"path": ["views", 0, "badges", 0, "name"], "kind": "set", "value": "Washer"},
        ]}), _access_key(), h, data)
        assert outcome == "allowed", content
        stored = await async_get_lovelace_config(h, None)
        assert stored["views"][0]["badges"][0]["entity"] == "sensor.new_remaining"
        assert stored["views"][0]["badges"][0]["name"] == "Washer"
        hist = versions.list_for("dashboard", "lovelace")
        assert len(hist) == 1 and hist[0].summary == "changes: 2"

    async def test_one_bad_change_writes_nothing_and_names_its_index(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        content, outcome, _ = await _call_tool("patch_dashboard", await with_expected_hash(h, "patch_dashboard", {"changes": [
            {"path": ["views", 0, "badges", 0, "name"], "kind": "set", "value": "Washer"},
            {"path": ["views", 9, "title"], "kind": "set", "value": "x"},
        ]}), _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "changes[1]" in _text(content)
        assert await async_get_lovelace_config(h, None) == LAYOUT

    async def test_a_change_that_would_blank_the_dashboard_is_refused(self, hass, lovelace_env):
        h, _l = lovelace_env
        await _seed(h)
        content, outcome, _ = await _call_tool("patch_dashboard", await with_expected_hash(h, "patch_dashboard", {"changes": [
            {"path": ["views", 0, "cards"], "kind": "set", "value": {"type": "markdown"}},
        ]}), _access_key(), h, _data()[0])
        assert outcome == "invalid_request" and "would not render" in _text(content)
        assert await async_get_lovelace_config(h, None) == LAYOUT


@pytest.mark.parametrize("layout", [
    {"views": {"title": "Home"}},
    {"views": [{"title": "Home", "cards": {"type": "markdown"}}]},
    {"views": [{"sections": [{"cards": [{"type": "vertical-stack", "cards": {"type": "markdown"}}]}]}]},
])
async def test_set_dashboard_config_refuses_a_layout_that_would_not_render(hass, lovelace_env, layout):
    h, _l = lovelace_env
    await _seed(h)
    content, outcome, _ = await _call_tool("set_dashboard_config", {"config": layout}, _access_key(), h, _data()[0])
    assert outcome == "invalid_request" and "would not render" in _text(content)
    assert await async_get_lovelace_config(h, None) == LAYOUT
