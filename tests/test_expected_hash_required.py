"""A request that replaces stored configuration carries the content_hash of the caller's read.

edit_automation, edit_script, edit_scene, edit_blueprint, the four dashboard card and patch tools,
and set_dashboard_config over a stored layout refuse a request without expected_hash before any
approval exists, and refuse a stale one, so an agent resending an old copy cannot undo a change made
since its read. A dashboard's first stored layout, an administrator's restore and an approval queued
before the rule still write without one, and an approved card op stays bound to the card its review
showed rather than to the whole layout. The cases run through the real dispatcher, Confirm gate and
approved executor; only Home Assistant's blueprint commands and consumer scan are replaced.
"""

from __future__ import annotations

import asyncio
import json
import os
import textwrap
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import yaml_includes as yi
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.health.webhook_fix import webhook_local_only_call
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools import blueprint as blueprint_tools
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_get_lovelace_config, async_save_lovelace_config
from tests.runtime_fixtures import current_content_hash, static_tool_defs

pytestmark = pytest.mark.usefixtures("immediate_authoring_observation")

BLUEPRINT = """\
blueprint:
  name: Door left open
  domain: automation
  input:
    door:
      name: Door
triggers:
  - trigger: state
    entity_id: !input door
actions:
  - action: light.turn_on
    target:
      entity_id: light.kitchen
mode: single
"""
REL = "author/door.yaml"
WEATHER = {"type": "markdown", "content": "weather"}
ALARM = {"type": "markdown", "content": "alarm"}

REQUESTS = {
    "edit_automation": {"automation_id": "a1", "config": {
        "alias": "Porch", "triggers": [{"trigger": "homeassistant", "event": "start"}], "actions": [{"delay": 5}]}},
    "edit_script": {"script_id": "porch", "config": {"alias": "Porch", "sequence": [{"delay": 5}]}},
    "edit_scene": {"scene_id": "1", "config": {"name": "Porch", "entities": {"light.kitchen": "off"}}},
    "edit_blueprint": {"domain": "automation", "path": REL, "content": BLUEPRINT.replace("Door left open", "Agent")},
    "set_dashboard_config": {"config": {"views": [{"title": "Mine", "cards": []}]}},
    "add_dashboard_card": {"view_index": 0, "card": {"type": "markdown", "content": "new"}},
    "edit_dashboard_card": {"view_index": 0, "card_index": 0, "card": {"type": "markdown", "content": "w2"}},
    "delete_dashboard_card": {"view_index": 0, "card_index": 0},
    "patch_dashboard": {"changes": [{"path": ["views", 0, "title"], "kind": "set", "value": "Renamed"}]},
}
TOOLS = list(REQUESTS)
ALLOW = {cap: "allow" for cap in ("cap_automation_write", "cap_script_write", "cap_scene_write",
                                  "cap_lovelace_write", "cap_blueprint_write", "cap_config_read")}
CONFIRM = {**{cap: "confirm" for cap in ALLOW}, "cap_config_read": "allow"}


class ApprovalStore:
    """The slice of the integration store the Confirm gate keeps pending approvals in."""

    def __init__(self) -> None:
        self.pending: list = []
        self.async_lock = asyncio.Lock()
        self.async_save = AsyncMock()

    def get_pending_approvals(self) -> list:
        return self.pending

    def set_pending_approvals(self, approvals: list) -> None:
        self.pending = approvals

    def get_settings(self):
        return SimpleNamespace(mesa_mode="off", notify_on_approval=False)


def _data() -> tuple[PhoenixData, ApprovalStore]:
    store = ApprovalStore()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore(), mesa=None), store


def _key(caps: dict) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={
            "light": PermissionNode(state="GREEN"), "scene": PermissionNode(state="GREEN"),
        }),
        **{"cap_registry_read": "allow", **caps},
    )


def _text(content: dict) -> str:
    return content["content"][0]["text"]


def _args(approval) -> dict:
    return approval["args"] if isinstance(approval, dict) else approval.args


@pytest.fixture
async def home(hass: HomeAssistant, tmp_path):
    """Stored automation, script, scene, blueprint and default dashboard layout, with Core's blueprint commands faked."""
    hass.config.config_dir = str(tmp_path)
    for domain in ("automation", "script", "scene"):
        hass.services.async_register(domain, "reload", lambda call: None)
    entry = MockConfigEntry(domain="test_integration", entry_id="e1")
    entry.add_to_hass(hass)
    light = er.async_get(hass).async_get_or_create(
        "light", "test_integration", "uid_k", config_entry=entry, suggested_object_id="kitchen")
    hass.states.async_set(light.entity_id, "on", {})
    (tmp_path / "configuration.yaml").write_text(
        "automation: !include automations.yaml\nscript: !include scripts.yaml\nscene: !include scenes.yaml\n")
    (tmp_path / "automations.yaml").write_text(textwrap.dedent("""\
        - id: a1
          alias: Porch
          triggers:
          - trigger: homeassistant
            event: start
          actions:
          - delay: 1
        """))
    (tmp_path / "scripts.yaml").write_text("porch:\n  alias: Porch\n  sequence:\n  - delay: 1\n")
    (tmp_path / "scenes.yaml").write_text("- id: '1'\n  name: Porch\n  entities:\n    light.kitchen: 'on'\n")
    target = os.path.join(str(tmp_path), "blueprints", "automation", REL)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as stream:
        stream.write(BLUEPRINT)
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    await async_save_lovelace_config(hass, None, {"views": [{"title": "V", "cards": [dict(WEATHER), dict(ALARM)]}]})

    async def blueprint_command(_hass, command, payload, **kwargs):
        if command == "blueprint/save":
            with open(target, "w", encoding="utf-8") as stream:
                stream.write(blueprint_tools._canonical_blueprint_source(payload["domain"], payload["yaml"]))
        return {"overrides_existing": True}

    ws = AsyncMock(side_effect=blueprint_command)
    with patch.object(blueprint_tools, "async_ws_command", new=ws), \
            patch.object(blueprint_tools, "_blueprint_consumers", return_value=[]):
        yield SimpleNamespace(path=tmp_path, blueprint=target, ws=ws)


async def _snapshot(hass, home) -> dict:
    files = {name: (home.path / name).read_text() for name in ("automations.yaml", "scripts.yaml", "scenes.yaml")}
    with open(home.blueprint, encoding="utf-8") as stream:
        files["blueprint"] = stream.read()
    files["dashboard"] = await async_get_lovelace_config(hass, None)
    return files


async def _person_edit(hass, home, tool: str) -> None:
    """A change made in Home Assistant after the agent's read, to the target the tool replaces."""
    if tool == "edit_automation":
        (home.path / "automations.yaml").write_text(
            (home.path / "automations.yaml").read_text().replace("delay: 1", "delay: 7"))
    elif tool == "edit_script":
        (home.path / "scripts.yaml").write_text("porch:\n  alias: Porch\n  sequence:\n  - delay: 9\n")
    elif tool == "edit_scene":
        (home.path / "scenes.yaml").write_text("- id: '1'\n  name: Porch\n  entities:\n    light.kitchen: 'on'\n  icon: mdi:door\n")
    elif tool == "edit_blueprint":
        with open(home.blueprint, "w", encoding="utf-8") as stream:
            stream.write(BLUEPRINT.replace("Door left open", "Person"))
    else:
        await async_save_lovelace_config(hass, None, {"views": [{"title": "V", "cards": [dict(ALARM), dict(WEATHER)]}]})


class TestRequestNeedsTheHash:
    @pytest.mark.parametrize("tool", TOOLS)
    @pytest.mark.parametrize("value", ["absent", "", "   ", None])
    async def test_a_request_without_a_hash_is_refused_before_any_approval(self, hass, home, tool, value):
        data, store = _data()
        args = dict(REQUESTS[tool]) | ({} if value == "absent" else {"expected_hash": value})
        before = await _snapshot(hass, home)
        content, outcome, _ = await _call_tool(tool, args, _key(CONFIRM), hass, data)
        assert outcome == "invalid_request"
        assert "expected_hash" in _text(content)
        assert store.pending == []
        assert await _snapshot(hass, home) == before
        home.ws.assert_not_awaited()

    @pytest.mark.parametrize("tool", [tool for tool in TOOLS if tool != "set_dashboard_config"])
    async def test_an_absent_hash_says_where_to_get_one(self, hass, home, tool):
        data, _ = _data()
        content, _, _ = await _call_tool(tool, dict(REQUESTS[tool]), _key(ALLOW), hass, data)
        assert "Missing required argument: expected_hash. Pass the content_hash" in _text(content)

    @pytest.mark.parametrize("tool", TOOLS)
    async def test_a_request_without_a_hash_never_writes_under_allow(self, hass, home, tool):
        data, _ = _data()
        before = await _snapshot(hass, home)
        content, outcome, _ = await _call_tool(tool, dict(REQUESTS[tool]), _key(ALLOW), hass, data)
        assert outcome == "invalid_request", _text(content)
        assert await _snapshot(hass, home) == before

    @pytest.mark.parametrize("tool", TOOLS)
    async def test_a_stale_hash_is_refused_and_the_newer_change_survives(self, hass, home, tool):
        data, _ = _data()
        read = await current_content_hash(hass, tool, REQUESTS[tool])
        await _person_edit(hass, home, tool)
        after_person = await _snapshot(hass, home)
        content, outcome, _ = await _call_tool(tool, {**REQUESTS[tool], "expected_hash": read}, _key(ALLOW), hass, data)
        assert outcome == "invalid_request"
        assert "changed since you last read it" in _text(content)
        assert await _snapshot(hass, home) == after_person

    @pytest.mark.parametrize("tool", TOOLS)
    async def test_the_current_hash_writes(self, hass, home, tool):
        """Positive control: the refusals above come from the hash, not from the request."""
        data, _ = _data()
        before = await _snapshot(hass, home)
        args = {**REQUESTS[tool], "expected_hash": await current_content_hash(hass, tool, REQUESTS[tool])}
        content, outcome, _ = await _call_tool(tool, args, _key(ALLOW), hass, data)
        assert outcome == "allowed", _text(content)
        assert await _snapshot(hass, home) != before


class TestSchemas:
    @pytest.mark.parametrize("tool", [tool for tool in TOOLS if tool != "set_dashboard_config"])
    def test_the_hash_is_a_required_argument(self, tool):
        (definition,) = [d for d in static_tool_defs() if d["name"] == tool]
        assert "expected_hash" in definition["inputSchema"]["required"]

    def test_a_whole_layout_write_lists_it_as_optional_for_a_first_layout(self):
        (definition,) = [d for d in static_tool_defs() if d["name"] == "set_dashboard_config"]
        assert "expected_hash" not in definition["inputSchema"]["required"]
        assert "Required unless the dashboard has no stored layout" in (
            definition["inputSchema"]["properties"]["expected_hash"]["description"])


class TestBlueprintRead:
    async def test_get_blueprint_returns_the_hash_edit_blueprint_takes(self, hass, home):
        data, _ = _data()
        listed = {REL: SimpleNamespace(metadata={"name": "Door left open", "input": {}})}
        with patch.object(blueprint_tools, "_domain_blueprints", AsyncMock(return_value=listed)):
            content, outcome, _ = await _call_tool(
                "get_blueprint", {"domain": "automation", "path": REL}, _key(ALLOW), hass, data)
        assert outcome == "allowed"
        body = json.loads(_text(content))
        assert body["content_hash"] == content_hash(BLUEPRINT)
        args = {**REQUESTS["edit_blueprint"], "expected_hash": body["content_hash"]}
        content, outcome, _ = await _call_tool("edit_blueprint", args, _key(ALLOW), hass, data)
        assert outcome == "allowed", _text(content)

    async def test_the_writing_step_compares_the_hash_again(self, hass, home):
        """A change between the request's check and the save refuses the save."""
        data, _ = _data()
        args = {**REQUESTS["edit_blueprint"], "expected_hash": content_hash(BLUEPRINT)}
        await _person_edit(hass, home, "edit_blueprint")
        content, outcome, _ = await blueprint_tools._execute_edit_blueprint(args, _key(ALLOW), hass, data)
        assert outcome == "invalid_request" and "changed since you last read it" in _text(content)
        home.ws.assert_not_awaited()


class TestExemptPaths:
    async def test_a_dashboard_s_first_layout_needs_no_hash(self, hass, home):
        data, _ = _data()
        assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
        hass.data["lovelace"].dashboards["dashboard-new"] = hass.data["lovelace"].dashboards[None].__class__(
            hass, {"id": "dashboard_new", "url_path": "dashboard-new", "mode": "storage"})
        assert await async_get_lovelace_config(hass, "dashboard-new") is None
        layout = {"views": [{"title": "First", "cards": []}]}
        content, outcome, _ = await _call_tool(
            "set_dashboard_config", {"url_path": "dashboard-new", "config": layout}, _key(ALLOW), hass, data)
        assert outcome == "allowed", _text(content)
        assert await async_get_lovelace_config(hass, "dashboard-new") == layout
        # The result carries the hash the next write needs.
        assert json.loads(_text(content))["content_hash"] == content_hash(layout)

    @pytest.mark.parametrize("resource_type,resource_id,tool", [
        ("automation", "a1", "edit_automation"), ("script", "porch", "edit_script"), ("scene", "1", "edit_scene"),
        ("dashboard", "lovelace", "set_dashboard_config"), ("blueprint", f"automation/{REL}", "edit_blueprint"),
    ])
    async def test_an_administrator_s_restore_needs_no_hash(self, hass, home, resource_type, resource_id, tool):
        data, _ = _data()
        target = {
            "edit_automation": REQUESTS["edit_automation"]["config"],
            "edit_script": REQUESTS["edit_script"]["config"],
            "edit_scene": REQUESTS["edit_scene"]["config"],
            "set_dashboard_config": REQUESTS["set_dashboard_config"]["config"],
            "edit_blueprint": {"content": REQUESTS["edit_blueprint"]["content"]},
        }[tool]
        record = SimpleNamespace(resource_type=resource_type, resource_id=resource_id, before=None, after=target)
        user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
        before = await _snapshot(hass, home)
        content, outcome, _ = await async_restore_version(record, user.id, hass, data, side="after")
        assert outcome == "allowed", _text(content)
        assert await _snapshot(hass, home) != before

    @pytest.mark.parametrize("tool", TOOLS)
    async def test_an_approval_queued_before_the_rule_still_runs(self, hass, home, tool):
        """An approval stored without expected_hash keeps its review binding, which is what it runs on."""
        data, store = _data()
        key = _key(CONFIRM)
        args = {**REQUESTS[tool], "expected_hash": await current_content_hash(hass, tool, REQUESTS[tool])}
        _, outcome, _ = await _call_tool(tool, args, key, hass, data)
        assert outcome == "pending_approval"
        older = {name: value for name, value in _args(store.pending[0]).items() if name != "expected_hash"}
        before = await _snapshot(hass, home)
        content, outcome, _ = await async_execute_approved_tool(tool, older, key, hass, data)
        assert outcome == "allowed", _text(content)
        assert await _snapshot(hass, home) != before


class TestApprovedCardOps:
    @pytest.mark.parametrize("tool", ["edit_dashboard_card", "patch_dashboard"])
    async def test_a_change_elsewhere_while_it_waits_leaves_it_valid(self, hass, home, tool):
        """The request's hash goes stale, but the card or path its review showed is unchanged."""
        data, store = _data()
        key = _key(CONFIRM)
        args = {**REQUESTS[tool], "expected_hash": await current_content_hash(hass, tool, REQUESTS[tool])}
        _, outcome, _ = await _call_tool(tool, args, key, hass, data)
        assert outcome == "pending_approval"
        extra = {"title": "Added meanwhile", "cards": [{"type": "markdown", "content": "elsewhere"}]}
        await async_save_lovelace_config(
            hass, None, {"views": [{"title": "V", "cards": [dict(WEATHER), dict(ALARM)]}, extra]})
        content, outcome, _ = await async_execute_approved_tool(tool, _args(store.pending[0]), key, hass, data)
        assert outcome == "allowed", _text(content)
        view, other = (await async_get_lovelace_config(hass, None))["views"]
        assert other == extra
        if tool == "patch_dashboard":
            assert view["title"] == "Renamed"
        else:
            assert view["cards"][0] == REQUESTS[tool]["card"]

    async def test_a_change_to_the_reviewed_card_still_refuses(self, hass, home):
        data, store = _data()
        key = _key(CONFIRM)
        tool = "edit_dashboard_card"
        args = {**REQUESTS[tool], "expected_hash": await current_content_hash(hass, tool, REQUESTS[tool])}
        await _call_tool(tool, args, key, hass, data)
        person = {"views": [{"title": "V", "cards": [dict(WEATHER, content="person"), dict(ALARM)]}]}
        await async_save_lovelace_config(hass, None, person)
        content, outcome, _ = await async_execute_approved_tool(tool, _args(store.pending[0]), key, hass, data)
        assert outcome == "invalid_request" and yi.MSG_CHANGED_SINCE_REVIEW in _text(content)
        assert await async_get_lovelace_config(hass, None) == person

    async def test_a_whole_layout_approval_still_refuses_any_change(self, hass, home):
        data, store = _data()
        key = _key(CONFIRM)
        tool = "set_dashboard_config"
        args = {**REQUESTS[tool], "expected_hash": await current_content_hash(hass, tool, REQUESTS[tool])}
        await _call_tool(tool, args, key, hass, data)
        await _person_edit(hass, home, tool)
        content, outcome, _ = await async_execute_approved_tool(tool, _args(store.pending[0]), key, hass, data)
        assert outcome == "invalid_request" and yi.MSG_CHANGED_SINCE_REVIEW in _text(content)


async def test_the_health_webhook_fix_carries_the_read_hash(hass, home):
    (home.path / "automations.yaml").write_text(textwrap.dedent("""\
        - id: a2
          alias: Hook
          triggers:
          - trigger: webhook
            webhook_id: secret-hook
            local_only: false
          actions:
          - delay: 1
        """))
    call = await webhook_local_only_call(hass, {"target": "a2"})
    assert call["expected_hash"] == content_hash(yi.read_entry(str(home.path), "automation", "a2"))
    data, _ = _data()
    content, outcome, _ = await _call_tool("edit_automation", call, _key(ALLOW), hass, data)
    assert outcome == "allowed", _text(content)
    assert yi.read_entry(str(home.path), "automation", "a2")["triggers"][0]["local_only"] is True


@pytest.mark.parametrize("tool", ["edit_automation", "edit_script", "edit_scene", "patch_dashboard"])
@pytest.mark.parametrize("value", ["absent", "", None])
def test_a_health_fix_without_a_hash_is_told_so(tool, value):
    """Not the finding-mismatch refusal, which would send the Health agent looking for the wrong problem."""
    args = dict(REQUESTS[tool]) | ({} if value == "absent" else {"expected_hash": value})
    scope = MagicMock()
    refusal = health_call_refusal(scope, tool, args)
    assert refusal is not None and refusal.startswith("expected_hash is required")
    scope.bindings_for.assert_not_called()
