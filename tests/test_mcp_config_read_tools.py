"""The automation/script/scene configuration READ tools.

get_automation / get_script / get_scene close a read-modify-write gap: the edit
tools replace a whole config, so without a read an agent must reconstruct one
blind and silently destroys anything it does not resend. Each read returns the
current config plus a content_hash the matching edit accepts as expected_hash,
the same compare-and-swap contract as get_dashboard_config.
"""

from __future__ import annotations

from types import SimpleNamespace

import json
import os
import uuid
from unittest.mock import patch, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from homeassistant.util.yaml import load_yaml
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.version_store import VersionStore

pytestmark = pytest.mark.usefixtures("immediate_authoring_observation")


def _read_automations_yaml(path: str) -> list:
    """The stored list in an editor file, as Home Assistant loads it."""
    if not os.path.isfile(path):
        return []
    data = load_yaml(path)
    return data if isinstance(data, list) else []


@pytest.fixture(autouse=True)
def isolated_config_dir(hass: HomeAssistant, tmp_path):
    """Isolate the authoring paths, which resolve configuration.yaml, from the shared config dir.

    The file uses the real HA-default include layout.
    """
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text(
        "automation: !include automations.yaml\n"
        "script: !include scripts.yaml\n"
        "scene: !include scenes.yaml\n",
        encoding="utf-8",
    )
    return tmp_path


def _data() -> PhoenixData:
    return PhoenixData(
        store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore(),
    )


def _access_key(tree: PermissionTree | None = None, **caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u", permissions=tree or PermissionTree(domains={}), **caps,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _text(content: dict) -> str:
    return content["content"][0]["text"]


def _cfg(**overrides) -> dict:
    """A fresh automation config per call.

    Deliberately a factory, not a shared constant: HA's config validator
    normalizes in place (trigger to triggers and so on), so tests sharing one
    dict would leak a mutated nested list into each other.
    """
    base = {
        "alias": "Porch",
        "trigger": [{"platform": "state", "entity_id": "input_boolean.x"}],
        "condition": [{"condition": "state", "entity_id": "input_boolean.x", "state": "on"}],
        "action": [{"service": "homeassistant.toggle", "entity_id": "input_boolean.x"}],
    }
    base.update(overrides)
    return base


@pytest.fixture
def automation_env(hass: HomeAssistant):
    hass.services.async_register("automation", "reload", lambda call: None)
    return hass


class TestGetAutomation:
    async def test_round_trip_returns_full_config_and_hash(self, hass, automation_env):
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": _cfg()}, access_key, hass, data))[0])
        aid = created["automation_id"]

        result, outcome, _res = await _call_tool("get_automation", {"automation_id": aid}, access_key, hass, data)
        assert outcome == "allowed"
        body = _json(result)
        assert body["automation_id"] == aid
        # Every authored part comes back, which is the whole point: an edit that
        # omits one of these would destroy it. HA normalizes trigger to triggers
        # and action to actions when it saves, so the stored form differs from
        # what was sent: another reason an agent must read before replacing.
        cfg = body["config"]
        assert cfg["alias"] == "Porch"
        assert cfg.get("triggers") or cfg.get("trigger")
        assert cfg.get("actions") or cfg.get("action")
        assert cfg.get("conditions") or cfg.get("condition")
        assert isinstance(body["content_hash"], str) and len(body["content_hash"]) == 64

    async def test_missing_automation_is_not_found(self, hass, automation_env):
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        result, outcome, _res = await _call_tool(
            "get_automation", {"automation_id": "nope"}, access_key, hass, data)
        assert outcome == "not_found"
        assert result.get("isError") is True

    async def test_denied_cap_is_forbidden(self, hass, automation_env):
        data = _data()
        access_key = _access_key(cap_automation_write="deny")
        result, outcome, _res = await _call_tool(
            "get_automation", {"automation_id": "x"}, access_key, hass, data)
        assert outcome == "denied"
        assert result.get("isError") is True

    async def test_confirm_cap_still_reads_without_approval(self, hass, automation_env):
        # A read is never approval-gated; Confirm on the write cap must not
        # block reading (mirrors get_dashboard_config under cap_lovelace_write).
        data = _data()
        writer = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": _cfg()}, writer, hass, data))[0])

        reader = _access_key(cap_automation_write="confirm")
        result, outcome, _res = await _call_tool(
            "get_automation", {"automation_id": created["automation_id"]}, reader, hass, data)
        assert outcome == "allowed"
        assert _json(result)["config"]["alias"] == "Porch"

    async def test_secret_tags_render_as_display_strings(self, hass, automation_env, tmp_path):
        # A !secret must surface as its display string, never resolved, and the
        # config must stay JSON-serializable.
        (tmp_path / "automations.yaml").write_text(
            "- id: sec1\n"
            "  alias: Secret\n"
            "  trigger:\n"
            "    - platform: state\n"
            "      entity_id: input_boolean.x\n"
            "  action:\n"
            "    - service: notify.notify\n"
            "      data:\n"
            "        message: !secret my_message\n",
            encoding="utf-8",
        )
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        result, outcome, _res = await _call_tool("get_automation", {"automation_id": "sec1"}, access_key, hass, data)
        assert outcome == "allowed"
        body = _json(result)
        assert body["config"]["action"][0]["data"]["message"] == "!secret my_message"


class TestAutomationCas:
    async def test_matching_hash_allows_edit_stale_hash_refuses(self, hass, automation_env):
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": _cfg()}, access_key, hass, data))[0])
        aid = created["automation_id"]
        read = _json((await _call_tool("get_automation", {"automation_id": aid}, access_key, hass, data))[0])
        good_hash = read["content_hash"]

        # The hash from the read is accepted.
        _r, outcome, _res = await _call_tool(
            "edit_automation",
            {"automation_id": aid, "config": _cfg(alias="Renamed"), "expected_hash": good_hash},
            access_key, hass, data,
        )
        assert outcome == "allowed"

        # That edit changed the automation, so the ORIGINAL hash is now stale:
        # a second edit carrying it is refused and must not write.
        result, outcome, _res = await _call_tool(
            "edit_automation",
            {"automation_id": aid, "config": _cfg(alias="Clobbered"), "expected_hash": good_hash},
            access_key, hass, data,
        )
        assert outcome == "invalid_request"
        assert "changed since you last read it" in _text(result)

        items = _read_automations_yaml(str(hass.config.config_dir) + "/automations.yaml")
        assert next(a for a in items if a.get("id") == aid)["alias"] == "Renamed"

    @pytest.mark.parametrize("sent", [{}, {"expected_hash": ""}, {"expected_hash": None}], ids=["absent", "empty", "null"])
    async def test_same_alias_edit_without_hash_is_refused(self, hass, automation_env, sent):
        """Every edit needs the hash of a read, not only a rename, so a stale resend cannot undo a change."""
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": _cfg()}, access_key, hass, data))[0])
        aid = created["automation_id"]
        path = str(hass.config.config_dir) + "/automations.yaml"
        before = _read_automations_yaml(path)
        result, outcome, _res = await _call_tool(
            "edit_automation",
            {"automation_id": aid, "config": _cfg(description="Updated description"), **sent},
            access_key, hass, data,
        )
        assert outcome == "invalid_request"
        assert "expected_hash" in _text(result)
        assert _read_automations_yaml(path) == before
        assert data.versions.list_for("automation", aid)[0].action == "create"

        read = _json((await _call_tool("get_automation", {"automation_id": aid}, access_key, hass, data))[0])
        _r, outcome, _res = await _call_tool(
            "edit_automation",
            {"automation_id": aid, "config": _cfg(description="Updated description"), "expected_hash": read["content_hash"]},
            access_key, hass, data,
        )
        assert outcome == "allowed"
        assert next(a for a in _read_automations_yaml(path) if a.get("id") == aid)["description"] == "Updated description"


class TestApprovalDiffCompleteness:
    async def test_big_automation_diff_is_not_display_truncated(self, hass, automation_env):
        # The approval diff is what an admin reads to decide, so clipping it
        # mid-config defeats the Confirm gate. A real automation easily exceeds
        # 4000 characters (asserted below); both sides must stay whole up to the
        # version-snapshot bound, so Approvals shows the same content the Changes
        # tab shows afterwards.
        from custom_components.phoenix_mcp.tools.authoring import _build_diff_edit_automation

        # Built literal here rather than derived from the shared module-level
        # config: HA's validator normalizes in place, so a shallow copy would
        # inherit another test's mutated nested lists.
        big_cfg = {
            "alias": "Long",
            "trigger": [{"platform": "state", "entity_id": "input_boolean.x"}],
            "action": [
                {"service": "homeassistant.toggle", "entity_id": f"input_boolean.x_{i}",
                 "data": {"note": f"step {i} of a long automation body"}}
                for i in range(60)
            ],
        }
        assert len(json.dumps(big_cfg, indent=2)) > 4000

        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": big_cfg}, access_key, hass, data))[0])

        diff = await _build_diff_edit_automation(
            {"automation_id": created["automation_id"], "config": big_cfg}, access_key, hass)
        assert "more characters)" not in diff["after"]
        assert "more characters)" not in diff["before"]
        # Whole JSON on both sides: the last step survives, not just the first.
        assert "step 59 of a long automation body" in diff["after"]
        assert "step 59 of a long automation body" in diff["before"]

    async def test_diff_truncation_never_affected_what_was_written(self, hass, automation_env):
        """Diff truncation is display-only and never changes what is written.

        The approval record keeps `args` (what the executor re-runs) and `diff`
        (what the panel renders) as SEPARATE fields, and the approve path executes
        from args, so even a clipped diff approves the complete automation. The
        rendered diff must never become the source of truth for execution.
        """
        import asyncio as _asyncio
        from unittest.mock import AsyncMock as _AsyncMock

        from custom_components.phoenix_mcp.tool_dispatch import async_execute_approved_tool
        from custom_components.phoenix_mcp.tools.authoring import _truncate

        class _ApprStore:
            def __init__(self) -> None:
                self._p: list = []
                self.async_lock = _asyncio.Lock()
                self.async_save = _AsyncMock()

            def get_pending_approvals(self) -> list:
                return self._p

            def set_pending_approvals(self, v: list) -> None:
                self._p = v

            def get_settings(self):
                return SimpleNamespace(notify_on_approval=True)

        big_cfg = {
            "alias": "Long",
            "trigger": [{"platform": "state", "entity_id": "input_boolean.x"}],
            "action": [
                {"service": "homeassistant.toggle", "entity_id": f"input_boolean.x_{i}",
                 "data": {"note": f"step {i} of a long automation body"}}
                for i in range(60)
            ],
        }
        store = _ApprStore()
        data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(),
                       versions=VersionStore())
        access_key = _access_key(cap_automation_write="allow")
        created = _json((await _call_tool("create_automation", {"config": big_cfg}, access_key, hass, data))[0])
        aid = created["automation_id"]

        # Gate an edit carrying a LARGE config so a real pending approval is
        # created with content that a display cap would have clipped.
        read = _json((await _call_tool("get_automation", {"automation_id": aid}, access_key, hass, data))[0])
        edit_cfg = dict(big_cfg, alias="Replaced")
        confirm_access_key = _access_key(cap_automation_write="confirm")
        confirm_access_key.id = access_key.id
        _r, outcome, _res = await _call_tool(
            "edit_automation", {"automation_id": aid, "config": edit_cfg, "expected_hash": read["content_hash"]},
            confirm_access_key, hass, data,
        )
        assert outcome == "pending_approval"
        appr = store._p[0]

        # The stored args hold the config in FULL. (HA's validator normalizes
        # keys in place, action to actions, so assert on content, not shape.)
        args_json = json.dumps(appr["args"]["config"])
        assert appr["args"]["config"]["alias"] == "Replaced"
        assert "step 59 of a long automation body" in args_json

        # A clipped RENDERING of that same config loses the tail; the args the
        # executor runs from are untouched by any such clipping. This is the
        # display-only property, made explicit.
        clipped = _truncate(args_json, max_chars=50)
        assert "more characters)" in clipped
        assert "step 59 of a long automation body" not in clipped

        # Approving executes from args, so the complete automation is written.
        out = await async_execute_approved_tool("edit_automation", appr["args"], access_key, hass, data)
        assert out[1] == "allowed"
        items = _read_automations_yaml(str(hass.config.config_dir) + "/automations.yaml")
        written = next(a for a in items if a.get("id") == aid)
        assert written["alias"] == "Replaced"
        assert len(written.get("actions") or written.get("action")) == 60
        assert "step 59 of a long automation body" in json.dumps(written)


class TestEditKeepsStoredShape:
    """An edit's review and write keep the stored id and key order, so only real changes show.

    The agent's config carries no id and its own key order; a line diff against the stored entry
    once showed the id as removed and reordered values as removed and added again.
    """

    _STORED = (
        "- id: '1723269986615'\n"
        "  alias: Bedroom AC\n"
        "  triggers:\n"
        "  - trigger: state\n"
        "    entity_id: input_boolean.x\n"
        "  actions:\n"
        "  - action: homeassistant.turn_off\n"
        "    data:\n"
        "      note: low\n"
        "    target:\n"
        "      entity_id: input_boolean.old\n"
    )

    @staticmethod
    def _sent(entity: str) -> dict:
        """The agent's config: no id, target before data, and one changed value."""
        return {
            "alias": "Bedroom AC",
            "triggers": [{"entity_id": "input_boolean.x", "trigger": "state"}],
            "actions": [{"action": "homeassistant.turn_off", "target": {"entity_id": entity}, "data": {"note": "low"}}],
        }

    async def test_review_diff_shows_only_the_changed_value(self, hass, automation_env, isolated_config_dir):
        import difflib
        from custom_components.phoenix_mcp.tools.authoring import _build_diff_edit_automation

        (isolated_config_dir / "automations.yaml").write_text(self._STORED, encoding="utf-8")
        diff = await _build_diff_edit_automation(
            {"automation_id": "1723269986615", "config": self._sent("input_boolean.new")},
            _access_key(cap_automation_write="allow"), hass)
        changed = [line for line in difflib.unified_diff(
            diff["before"].splitlines(), diff["after"].splitlines(), lineterm="", n=0)
            if line[:1] in "+-" and line[:3] not in ("+++", "---")]
        assert changed == ['-        "entity_id": "input_boolean.old"', '+        "entity_id": "input_boolean.new"']

    async def test_write_keeps_the_stored_order_and_id(self, hass, automation_env, isolated_config_dir):
        path = isolated_config_dir / "automations.yaml"
        path.write_text(self._STORED, encoding="utf-8")
        data = _data()
        access_key = _access_key(cap_automation_write="allow")
        read = _json((await _call_tool("get_automation", {"automation_id": "1723269986615"}, access_key, hass, data))[0])
        _r, outcome, _res = await _call_tool(
            "edit_automation",
            {"automation_id": "1723269986615", "config": self._sent("input_boolean.new"),
             "expected_hash": read["content_hash"]},
            access_key, hass, data,
        )
        assert outcome == "allowed"
        stored = _read_automations_yaml(str(path))[0]
        assert list(stored) == ["id", "alias", "triggers", "actions"]
        assert list(stored["triggers"][0]) == ["trigger", "entity_id"]
        assert list(stored["actions"][0]) == ["action", "data", "target"]
        assert stored["actions"][0]["target"] == {"entity_id": "input_boolean.new"}

    async def test_an_empty_placeholder_left_out_is_kept_on_the_same_action_only(self, hass, automation_env,
                                                                                isolated_config_dir):
        from custom_components.phoenix_mcp.tools.authoring import _build_diff_edit_automation

        (isolated_config_dir / "automations.yaml").write_text(
            "- id: '7'\n  alias: Fans\n  triggers:\n  - trigger: state\n    entity_id: input_boolean.x\n"
            "  actions:\n  - action: fan.turn_off\n    metadata: {}\n    data: {}\n    target:\n"
            "      entity_id: fan.a\n  - action: fan.set_percentage\n    metadata: {}\n    data:\n"
            "      percentage: 16\n  - action: light.turn_on\n    metadata: {}\n    data: {}\n", encoding="utf-8")
        sent = {"alias": "Fans", "triggers": [{"trigger": "state", "entity_id": "input_boolean.x"}], "actions": [
            {"action": "fan.turn_off", "target": {"entity_id": "fan.a"}},
            {"action": "fan.set_percentage", "data": {"percentage": 16}},
            {"delay": {"seconds": 1}},
        ]}
        diff = await _build_diff_edit_automation({"automation_id": "7", "config": sent},
                                                 _access_key(cap_automation_write="allow"), hass)
        actions = json.loads(diff["after"])["actions"]
        assert actions[0] == {"action": "fan.turn_off", "metadata": {}, "data": {}, "target": {"entity_id": "fan.a"}}
        assert actions[1] == {"action": "fan.set_percentage", "metadata": {}, "data": {"percentage": 16}}
        # A different step at that place takes nothing from the action it replaces.
        assert actions[2] == {"delay": {"seconds": 1}}

    async def test_script_diff_ignores_key_order(self, hass, isolated_config_dir):
        from custom_components.phoenix_mcp.tools.authoring import _build_diff_edit_script

        (isolated_config_dir / "scripts.yaml").write_text(
            "morning:\n  alias: Morning\n  sequence:\n  - delay:\n      seconds: 1\n  mode: single\n",
            encoding="utf-8")
        diff = await _build_diff_edit_script(
            {"script_id": "morning", "config": {"mode": "single", "sequence": [{"delay": {"seconds": 1}}],
                                                "alias": "Morning"}},
            _access_key(cap_script_write="allow"), hass)
        assert diff["after"] == diff["before"]

    async def test_scene_diff_keeps_the_stored_id(self, hass, isolated_config_dir):
        from custom_components.phoenix_mcp.tools.authoring import _build_diff_edit_scene

        (isolated_config_dir / "scenes.yaml").write_text(
            "- id: '42'\n  name: Movie\n  entities:\n    light.lamp: 'on'\n", encoding="utf-8")
        diff = await _build_diff_edit_scene(
            {"scene_id": "42", "config": {"entities": {"light.lamp": "on"}, "name": "Movie"}},
            _access_key(cap_scene_write="allow"), hass)
        assert diff["after"] == diff["before"]


class TestListTools:
    async def test_list_automations_reports_id_for_reading(self, hass):
        data = _data()
        access_key = _access_key(
            PermissionTree(domains={"automation": PermissionNode(state="GREEN")}),
            cap_registry_read="allow",
        )
        hass.states.async_set("automation.porch", "on", {"friendly_name": "Porch", "id": "auto-1",
                                                         "last_triggered": "2026-10-24T06:30:00+00:00"})
        hass.states.async_set("automation.never", "on", {"friendly_name": "Never", "id": "auto-2", "last_triggered": None})
        result, outcome, _res = await _call_tool("list_automations", {}, access_key, hass, data)
        assert outcome == "allowed"
        body = _json(result)
        assert body["count"] == 2
        never, row = body["automations"]
        assert row["entity_id"] == "automation.porch"
        assert row["automation_id"] == "auto-1"
        assert row["alias"] == "Porch"
        # When each last ran is in the listing, so "which ran today" is one call.
        assert row["last_triggered"] == "2026-10-24T06:30:00+00:00"
        assert never["last_triggered"] is None

    async def test_renamed_script_list_preserves_editable_storage_id(self, hass):
        hass.services.async_register("script", "reload", lambda call: None)
        access_key = _access_key(
            PermissionTree(domains={"script": PermissionNode(state="GREEN")}),
            cap_registry_read="allow", cap_script_write="allow",
        )
        data = _data()
        await _call_tool("create_script", {"script_id": "stored", "config": {"sequence": []}}, access_key, hass, data)
        entry = er.async_get(hass).async_get_or_create("script", "script", "stored", suggested_object_id="stored")
        entry = er.async_get(hass).async_update_entity(entry.entity_id, new_entity_id="script.renamed")
        hass.states.async_set(entry.entity_id, "off")
        row = _json((await _call_tool("list_scripts", {}, access_key, hass, data))[0])["scripts"][0]
        assert row["entity_id"] == "script.renamed" and row["script_id"] == "stored"
        result, outcome, _ = await _call_tool("get_script", {"script_id": row["script_id"]}, access_key, hass, data)
        assert outcome == "allowed"
        assert _json(result)["config"]["sequence"] == []

    async def test_list_scripts_derives_id_from_object_id(self, hass):
        data = _data()
        access_key = _access_key(
            PermissionTree(domains={"script": PermissionNode(state="GREEN")}),
            cap_registry_read="allow",
        )
        hass.states.async_set("script.morning", "off", {"friendly_name": "Morning"})
        body = _json((await _call_tool("list_scripts", {}, access_key, hass, data))[0])
        assert body["scripts"][0]["script_id"] == "morning"

    async def test_lists_are_scoped_to_the_access_key(self, hass):
        data = _data()
        access_key = _access_key(
            PermissionTree(entities={"automation.visible": PermissionNode(state="GREEN")}),
            cap_registry_read="allow",
        )
        hass.states.async_set("automation.visible", "on", {"id": "a1"})
        hass.states.async_set("automation.hidden", "on", {"id": "a2"})
        body = _json((await _call_tool("list_automations", {}, access_key, hass, data))[0])
        assert [a["entity_id"] for a in body["automations"]] == ["automation.visible"]

    async def test_list_denied_without_registry_read(self, hass):
        data = _data()
        access_key = _access_key(cap_registry_read="deny")
        _r, outcome, _res = await _call_tool("list_automations", {}, access_key, hass, data)
        assert outcome == "denied"


class TestAutomationSearch:
    """trigger and query answer set questions about automations in one list_automations call."""

    @pytest.fixture
    def search_env(self, hass, isolated_config_dir):
        import yaml
        configs = [
            {"id": "a1", "alias": "Wake", "triggers": [{"trigger": "time", "at": "07:00:00"}],
             "actions": [{"action": "notify.mobile_app_phone", "data": {"message": "Morning"}}]},
            {"id": "a2", "alias": "Sunset", "trigger": [{"platform": "sun", "event": "sunset", "offset": "-00:30:00"}],
             "action": [{"service": "light.turn_on", "target": {"entity_id": "light.porch"}}]},
            {"id": "a3", "alias": "Door", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.door", "to": "on"}],
             "actions": [{"action": "notify.mobile_app_phone"}]},
            {"id": "a4", "alias": "Motion", "use_blueprint": {"path": "motion_light.yaml", "input": {}}},
            {"id": "a5", "alias": "Hidden", "triggers": [{"trigger": "time", "at": "02:00:00"}], "actions": []},
            {"id": "a6", "alias": "Hook", "triggers": [{"trigger": "webhook", "webhook_id": "secret-hook"}], "actions": []},
        ]
        (isolated_config_dir / "automations.yaml").write_text(yaml.safe_dump(configs), encoding="utf-8")
        for entity_id, automation_id in (("automation.wake", "a1"), ("automation.sunset", "a2"), ("automation.door", "a3"),
                                         ("automation.motion", "a4"), ("automation.hidden", "a5"), ("automation.hook", "a6")):
            hass.states.async_set(entity_id, "on", {"id": automation_id})

    def _key(self, **caps):
        return _access_key(PermissionTree(domains={"automation": PermissionNode(state="GREEN")},
                                          entities={"automation.hidden": PermissionNode(state="RED")}),
                           **{"cap_registry_read": "allow", "cap_automation_write": "confirm", **caps})

    async def _search(self, hass, **args):
        result, outcome, _ = await _call_tool("list_automations", args, self._key(), hass, _data())
        return result, outcome

    async def test_a_trigger_type_lists_only_its_automations_with_their_triggers(self, hass, search_env):
        result, outcome = await self._search(hass, trigger="time")
        body = _json(result)
        assert outcome == "allowed" and [row["entity_id"] for row in body["automations"]] == ["automation.wake"]
        assert body["automations"][0]["triggers"] == [{"trigger": "time", "at": "07:00:00"}]
        assert body["blueprint_automations"] == ["automation.motion"]

    async def test_several_trigger_types_and_the_old_platform_key(self, hass, search_env):
        body = _json((await self._search(hass, trigger=["time", "sun"]))[0])
        rows = {row["entity_id"]: row["triggers"] for row in body["automations"]}
        assert rows == {"automation.sunset": [{"trigger": "sun", "event": "sunset", "offset": "-00:30:00"}],
                        "automation.wake": [{"trigger": "time", "at": "07:00:00"}]}

    async def test_a_query_names_where_the_text_appears(self, hass, search_env):
        body = _json((await self._search(hass, query="notify.mobile_app"))[0])
        assert [row["entity_id"] for row in body["automations"]] == ["automation.door", "automation.wake"]
        assert body["automations"][1]["matches"] == [
            {"path": ["actions", 0, "action"], "value": "notify.mobile_app_phone"}]
        assert "blueprint_automations" not in body

    async def test_a_webhook_id_is_not_summarized(self, hass, search_env):
        body = _json((await self._search(hass, trigger="webhook"))[0])
        assert body["automations"][0]["triggers"] == [{"trigger": "webhook"}]
        assert "secret-hook" not in json.dumps(body)

    async def test_searching_needs_the_configuration_read_capability(self, hass, search_env):
        key = self._key(cap_automation_write="deny")
        _r, outcome, _ = await _call_tool("list_automations", {"trigger": "time"}, key, hass, _data())
        assert outcome == "denied"
        result, outcome, _ = await _call_tool("list_automations", {}, key, hass, _data())
        assert outcome == "allowed" and "triggers" not in _json(result)["automations"][0]

    @pytest.mark.parametrize("args", [{"trigger": 3}, {"trigger": ["time", 3]}, {"query": 5}, {"query": "x" * 201}])
    async def test_a_malformed_filter_is_refused(self, hass, search_env, args):
        _r, outcome = await self._search(hass, **args)
        assert outcome == "invalid_request"

    async def test_matches_past_one_result_are_named(self, hass, search_env):
        from custom_components.phoenix_mcp import tool_common
        from custom_components.phoenix_mcp.conversation_log import json_size
        whole = json_size(json.dumps(_json((await self._search(hass, query="notify"))[0])))
        with patch.object(tool_common, "TOOL_RESULT_MAX_BYTES", whole - 1):
            body = _json((await self._search(hass, query="notify"))[0])
        assert body["count"] == 1 and body["not_listed"] == ["automation.wake"]
        assert json_size(json.dumps(body)) < whole


class TestGetScript:
    async def test_round_trip(self, hass):
        hass.services.async_register("script", "reload", lambda call: None)
        data = _data()
        access_key = _access_key(cap_script_write="allow")
        cfg = {"alias": "Morning", "sequence": [{"delay": {"seconds": 1}}]}
        await _call_tool("create_script", {"script_id": "morning", "config": cfg}, access_key, hass, data)

        result, outcome, _res = await _call_tool("get_script", {"script_id": "morning"}, access_key, hass, data)
        assert outcome == "allowed"
        body = _json(result)
        assert body["script_id"] == "morning"
        assert body["config"]["alias"] == "Morning"
        assert body["config"]["sequence"]
        assert len(body["content_hash"]) == 64

    async def test_missing_script_is_not_found(self, hass):
        data = _data()
        access_key = _access_key(cap_script_write="allow")
        _r, outcome, _res = await _call_tool("get_script", {"script_id": "ghost"}, access_key, hass, data)
        assert outcome == "not_found"


class TestGetScene:
    @pytest.fixture
    def scene_env(self, hass: HomeAssistant):
        entry = MockConfigEntry(domain="test_integration", entry_id="e1")
        entry.add_to_hass(hass)
        reg = er.async_get(hass)
        reg.async_get_or_create("light", "test_integration", "u1", config_entry=entry,
                                suggested_object_id="lamp")
        reg.async_get_or_create("light", "test_integration", "u2", config_entry=entry,
                                suggested_object_id="secret_lamp")
        hass.states.async_set("light.lamp", "on", {})
        hass.states.async_set("light.secret_lamp", "on", {})
        hass.services.async_register("scene", "reload", lambda call: None)
        return hass

    async def test_round_trip(self, hass, scene_env):
        data = _data()
        access_key = _access_key(
            PermissionTree(domains={"light": PermissionNode(state="GREEN"),
                                    "scene": PermissionNode(state="GREEN")}),
            cap_scene_write="allow",
        )
        created = _json((await _call_tool(
            "create_scene",
            {"config": {"name": "Movie", "entities": {"light.lamp": "on"}}},
            access_key, hass, data))[0])
        scene_id = created["scene_id"]

        result, outcome, _res = await _call_tool("get_scene", {"scene_id": scene_id}, access_key, hass, data)
        assert outcome == "allowed"
        body = _json(result)
        assert body["config"]["name"] == "Movie"
        assert body["config"]["entities"] == {"light.lamp": "on"}
        assert len(body["content_hash"]) == 64

    async def test_scene_with_unwritable_member_is_refused_like_a_missing_scene(self, hass, scene_env):
        # The scene id must not be an existence oracle: a scene controlling an
        # out-of-scope entity gets the same refusal as one that does not exist.
        data = _data()
        writer = _access_key(
            PermissionTree(domains={"light": PermissionNode(state="GREEN"),
                                    "scene": PermissionNode(state="GREEN")}),
            cap_scene_write="allow",
        )
        created = _json((await _call_tool(
            "create_scene",
            {"config": {"name": "Secret", "entities": {"light.secret_lamp": "on"}}},
            writer, hass, data))[0])
        scene_id = created["scene_id"]

        narrow = _access_key(
            PermissionTree(entities={"light.lamp": PermissionNode(state="GREEN")}),
            cap_scene_write="allow",
        )
        blocked, outcome, _res = await _call_tool("get_scene", {"scene_id": scene_id}, narrow, hass, data)
        missing, missing_outcome, _r2 = await _call_tool("get_scene", {"scene_id": "no-such"}, narrow, hass, data)
        # Same outcome and same message template either way. Each message echoes
        # the caller's own scene_id, which reveals nothing it did not supply; what
        # matters is that "exists but out of scope" is indistinguishable from
        # "does not exist".
        assert outcome == missing_outcome == "denied"
        suffix = ", or it controls entities outside your write scope."
        assert _text(blocked) == f"No scene found with id '{scene_id}'{suffix}"
        assert _text(missing) == f"No scene found with id 'no-such'{suffix}"
