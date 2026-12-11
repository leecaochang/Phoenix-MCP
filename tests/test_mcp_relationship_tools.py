"""Tests for get_relationships and describe_entity (reverse/forward references).

Automation references go through automation_refs.entities_by_role; script and
scene references are extracted by Phoenix MCP. Forward references are scoped to entities
the access key can access; reverse references describe the accessible entity itself.
"""

from __future__ import annotations

import json
import os
import uuid
from unittest.mock import MagicMock, patch

import pytest
import yaml
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord


def _access_key(cap_search: str = "allow", **caps) -> AccessKeyRecord:
    tree = PermissionTree(domains={
        "light": PermissionNode(state="GREEN"),
        "automation": PermissionNode(state="GREEN"),
        "script": PermissionNode(state="GREEN"),
        "scene": PermissionNode(state="GREEN"),
        "group": PermissionNode(state="GREEN"),
    })
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x",
        created_at=utcnow(), created_by="u",
        cap_search=cap_search, permissions=tree, **caps,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _dangling(body: dict) -> list[str]:
    """Just the dead ids. Most assertions are about WHICH ids survive the
    filter; the holder detail has its own test."""
    return [d["entity_id"] for d in body["dangling_references"]]


async def _call(name, args, access_key, hass):
    args = dict(args)
    if name == "get_relationships":
        selectors = {
            "entity_id": "entity",
            "device_id": "device",
            "integration": "integration",
            "area": "area",
            "label": "label",
        }
        for legacy, kind in selectors.items():
            if legacy in args:
                args["scope"] = {"kind": kind, "id": args.pop(legacy)}
                break
    # Model HA's loaded consumer identities rather than assuming YAML names grant access.
    from custom_components.phoenix_mcp.tools.discovery import _domain_entries
    registry = er.async_get(hass)
    for domain in ("automation", "script", "scene", "group"):
        configs, _ = _domain_entries(hass, domain)
        pairs = configs.items() if isinstance(configs, dict) else [(str(c.get("id", "")), c) for c in configs if isinstance(c, dict)]
        for identity, config in pairs:
            if not identity or not isinstance(config, dict):
                continue
            entry = registry.async_get_or_create(domain, "test_integration", str(identity), suggested_object_id=str(identity))
            hass.states.async_set(entry.entity_id, "on")
    data = MagicMock()
    return await _call_tool(name, args, access_key, hass, data)


def _write(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        yaml.safe_dump(data, f)


@pytest.fixture
def rel_env(hass: HomeAssistant):
    entry = MockConfigEntry(domain="test_integration", entry_id="e1")
    entry.add_to_hass(hass)
    ent_reg = er.async_get(hass)

    for slug, uid in (("kitchen", "uid_k"), ("bedroom", "uid_b")):
        e = ent_reg.async_get_or_create("light", "test_integration", uid, config_entry=entry, suggested_object_id=slug)
        hass.states.async_set(e.entity_id, "on", {})
    auto = ent_reg.async_get_or_create(
        "automation", "test_integration", "auto1", config_entry=entry, suggested_object_id="morning")
    hass.states.async_set(auto.entity_id, "on", {})
    # sensor.secret stays ungranted/denied.
    hass.states.async_set("sensor.secret", "1", {})

    _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
        {
            "id": "auto1", "alias": "Morning",
            "trigger": [{"platform": "state", "entity_id": "light.kitchen"}],
            "action": [{"service": "light.turn_on", "target": {"entity_id": "light.bedroom"}}],
        },
    ])
    _write(hass.config.path("scripts.yaml"), {
        "greet": {"alias": "Greet", "sequence": [
            {"service": "light.turn_on", "target": {"entity_id": "light.kitchen"}}]},
    })
    _write(hass.config.path("scenes.yaml"), [
        {"id": "s1", "name": "Evening", "entities": {"light.kitchen": "on"}},
    ])
    _write(hass.config.path("groups.yaml"), {
        "downstairs_lights": {
            "name": "Downstairs lights",
            "entities": ["light.kitchen", "light.bedroom"],
        },
    })
    return {"automation": auto.entity_id}


class TestGetRelationships:
    async def test_deny_without_cap(self, hass, rel_env):
        _, outcome, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(cap_search="deny"), hass)
        assert outcome == "denied"

    async def test_consumers_are_grouped_by_consumer(self, hass, rel_env):
        """Results group by consumer, so a caller reads which automations to edit
        without unioning per-entity results by hand."""
        content, outcome, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        by_kind = {c["kind"]: c for c in body["consumers"]}
        assert by_kind["automation"]["name"] == "Morning"
        assert by_kind["automation"]["roles"] == ["trigger"]
        assert by_kind["automation"]["entities"] == [
            {"entity_id": "light.kitchen", "roles": ["trigger"]}]
        assert by_kind["script"]["id"] == "greet"
        assert by_kind["scene"]["name"] == "Evening"
        assert by_kind["group"]["id"] == "downstairs_lights"
        assert by_kind["group"]["roles"] == ["member"]
        assert body["scope"] == {
            "selector": "entity_id", "value": "light.kitchen",
            "entity_ids": ["light.kitchen"], "count": 1}

    async def test_a_consumer_reports_each_entity_in_its_own_role(self, hass, rel_env):
        """One automation can use A as a trigger and B as an action; a single
        roles list would say both entities do both."""
        content, _, _ = await _call(
            "get_relationships", {"integration": "test_integration"}, _access_key(), hass)
        auto = next(c for c in _json(content)["consumers"] if c["kind"] == "automation")
        roles = {e["entity_id"]: e["roles"] for e in auto["entities"]}
        assert roles["light.kitchen"] == ["trigger"]
        assert roles["light.bedroom"] == ["action"]
        assert auto["roles"] == ["action", "trigger"]

    async def test_forward_references_scoped(self, hass, rel_env):
        content, _, _ = await _call("get_relationships", {"entity_id": rel_env["automation"]}, _access_key(), hass)
        body = _json(content)
        # The automation references both lights; both are accessible.
        assert set(body["references"]) == {"light.bedroom", "light.kitchen"}

    async def test_forward_references_follow_include_layout(self, hass, rel_env):
        """Forward references must use the same include-aware walk as consumers."""
        os.remove(os.path.join(hass.config.config_dir, "automations.yaml"))
        with open(hass.config.path("configuration.yaml"), "w", encoding="utf-8") as f:
            f.write("automation: !include_dir_list automations/\n")
        os.makedirs(os.path.join(hass.config.config_dir, "automations"), exist_ok=True)
        _write(os.path.join(hass.config.config_dir, "automations", "one.yaml"), {
            "id": "auto1", "alias": "Split Out",
            "trigger": [],
            "action": [{"service": "light.turn_on", "target": {"entity_id": "light.kitchen"}}],
        })

        content, _, _ = await _call(
            "get_relationships", {"entity_id": rel_env["automation"]}, _access_key(), hass)
        body = _json(content)
        assert body["references"] == ["light.kitchen"]
        assert "references_not_searched" not in body

    async def test_forward_script_references_follow_include_layout(self, hass, rel_env):
        """Scripts use the named-entry form of the same include-aware loader."""
        from custom_components.phoenix_mcp.tools.discovery import _forward_references_details

        os.remove(hass.config.path("scripts.yaml"))
        with open(hass.config.path("configuration.yaml"), "w", encoding="utf-8") as f:
            f.write("script: !include_dir_named scripts/\n")
        os.makedirs(hass.config.path("scripts"), exist_ok=True)
        _write(hass.config.path("scripts/greet.yaml"), {
            "alias": "Greet",
            "sequence": [{"service": "light.turn_on", "target": {"entity_id": "light.kitchen"}}],
        })

        references, not_searched = await hass.async_add_executor_job(
            _forward_references_details, hass, "script.greet",
        )
        assert references == ["light.kitchen"]
        assert not not_searched

    async def test_forward_references_only_for_a_single_entity(self, hass, rel_env):
        """"What does it reference" has no meaning for a set of entities."""
        content, _, _ = await _call(
            "get_relationships", {"integration": "test_integration"}, _access_key(), hass)
        assert "references" not in _json(content)

    async def test_forward_excludes_out_of_scope(self, hass, rel_env):
        # Add an action targeting sensor.secret (denied); it must not appear.
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {
                "id": "auto1", "alias": "Morning",
                "trigger": [{"platform": "state", "entity_id": "light.kitchen"}],
                "action": [{"service": "homeassistant.update_entity", "target": {"entity_id": "sensor.secret"}}],
            },
        ])
        content, _, _ = await _call("get_relationships", {"entity_id": rel_env["automation"]}, _access_key(), hass)
        assert "sensor.secret" not in _json(content)["references"]

    async def test_inaccessible_not_found(self, hass, rel_env):
        _, outcome, _ = await _call("get_relationships", {"entity_id": "sensor.secret"}, _access_key(), hass)
        assert outcome == "not_found"

    async def test_an_out_of_scope_entity_never_appears_as_a_consumer_entity(self, hass, rel_env):
        """Scope is built from resolve() before any scan, so a denied entity
        cannot be named even when a consumer in scope also touches it."""
        content, _, _ = await _call(
            "get_relationships", {"integration": "test_integration"}, _access_key(), hass)
        named = {e["entity_id"] for c in _json(content)["consumers"] for e in c["entities"]}
        assert "sensor.secret" not in named

    async def test_uses_executor_for_file_io(self, hass, rel_env, monkeypatch):
        """_scan_relationships/_forward_references_details read YAML files synchronously;
        they must run via async_add_executor_job rather than blocking the loop."""
        import threading

        from custom_components.phoenix_mcp.tools import discovery

        threads: dict[str, int] = {}

        def recorded(name):
            original = getattr(discovery, name)

            def run(*args):
                threads[name] = threading.get_ident()
                return original(*args)
            monkeypatch.setattr(discovery, name, run)

        recorded("_scan_relationships")
        recorded("_forward_references_details")
        await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert set(threads) == {"_scan_relationships", "_forward_references_details"}
        assert hass.loop_thread_id not in threads.values()

    async def test_reverse_references_follow_device_triggers(self, hass, rel_env):
        """An automation referencing this entity only through a device trigger
        (no entity_id anywhere in its config) still shows up, via
        automation_refs' expand_target callback."""
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er_mod

        entry = MockConfigEntry(domain="test_integration", entry_id="dev_e")
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={("test_integration", "d1")})
        dev_light = er_mod.async_get(hass).async_get_or_create(
            "light", "test_integration", "uid_dev", config_entry=entry,
            suggested_object_id="rack", device_id=device.id)
        hass.states.async_set(dev_light.entity_id, "on", {})

        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {
                "id": "auto_dev", "alias": "Device trig",
                "trigger": [{"platform": "device", "device_id": device.id,
                             "domain": "light", "type": "turned_on"}],
                "action": [],
            },
        ])
        content, outcome, _ = await _call(
            "get_relationships", {"entity_id": dev_light.entity_id}, _access_key(), hass)
        assert outcome == "allowed"
        autos = [c for c in _json(content)["consumers"] if c["kind"] == "automation"]
        assert autos and autos[0]["name"] == "Device trig"
        assert autos[0]["roles"] == ["trigger"]


class TestUnreferencedEntities:
    """'Which helpers or scripts does nothing use' is one call over a list scope."""

    @pytest.fixture
    def helper_env(self, hass):
        registry = er.async_get(hass)
        for domain, platform, uid in (("automation", "automation", "a1"), ("automation", "automation", "a2"),
                                      ("script", "script", "greet"),
                                      ("script", "script", "lonely"), ("input_boolean", "input_boolean", "used"),
                                      ("input_boolean", "input_boolean", "idle"), ("counter", "counter", "visits")):
            entry = registry.async_get_or_create(domain, platform, uid, suggested_object_id=uid)
            hass.states.async_set(entry.entity_id, "on")
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [{
            "id": "a1", "alias": "Arrival",
            "triggers": [{"trigger": "state", "entity_id": "input_boolean.used"}],
            "actions": [{"action": "script.greet"}, {"action": "script.removed"},
                        {"action": "counter.increment", "target": {"entity_id": "counter.visits"}}],
        }, {
            # script.turn_on names a verb; the script it runs is the target.
            "id": "a2", "alias": "Greeting again", "triggers": [],
            "actions": [{"action": "script.turn_on", "target": {"entity_id": "script.greet"}}],
        }])
        _write(hass.config.path("scripts.yaml"), {
            "greet": {"alias": "Greet", "sequence": [{"delay": 0}]},
            "lonely": {"alias": "Lonely", "sequence": [{"delay": 0}]},
        })

    def _key(self):
        return AccessKeyRecord(
            id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
            cap_search="allow", permissions=PermissionTree(domains={
                domain: PermissionNode(state="GREEN") for domain in ("automation", "script", "input_boolean", "counter")}))

    async def _ask(self, hass, scope):
        data = MagicMock()
        return await _call_tool("get_relationships", {"scope": scope}, self._key(), hass, data)

    async def test_every_helper_type_in_one_call_names_the_unused_ones(self, hass, helper_env):
        content, outcome, _ = await self._ask(hass, {"kind": "integration", "id": ["input_boolean", "counter"]})
        assert outcome == "allowed"
        body = _json(content)
        assert body["scope"]["value"] == ["input_boolean", "counter"]
        assert body["scope"]["entity_ids"] == ["counter.visits", "input_boolean.idle", "input_boolean.used"]
        assert body["unreferenced"] == ["input_boolean.idle"]
        assert [consumer["id"] for consumer in body["consumers"]] == ["a1"]

    async def test_a_script_called_as_an_action_is_used(self, hass, helper_env):
        body = _json((await self._ask(hass, {"kind": "integration", "id": "script"}))[0])
        assert body["unreferenced"] == ["script.lonely"]
        assert {consumer["id"]: consumer["entities"] for consumer in body["consumers"]}["a1"] == [
            {"entity_id": "script.greet", "roles": ["action"]}]
        # Running a script that no longer exists is a dead reference, as on a dashboard.
        assert [ref["entity_id"] for ref in body["dangling_references"]] == ["script.removed"]

    async def test_a_list_of_entities_is_one_scope_without_forward_references(self, hass, helper_env):
        body = _json((await self._ask(hass, {"kind": "entity", "id": ["input_boolean.used", "input_boolean.idle"]}))[0])
        assert body["unreferenced"] == ["input_boolean.idle"] and "references" not in body

    @pytest.mark.parametrize("scope_id", [[], ["input_boolean", 3], ["input_boolean", " "]])
    async def test_a_malformed_id_list_is_refused(self, hass, helper_env, scope_id):
        content, outcome, _ = await self._ask(hass, {"kind": "integration", "id": scope_id})
        assert outcome == "invalid_request"

    async def test_consumers_past_one_result_are_counted_and_unreferenced_stays_whole(self, hass, helper_env):
        from custom_components.phoenix_mcp import tool_common
        from custom_components.phoenix_mcp.conversation_log import json_size
        configs = [{"id": f"x{index}", "alias": f"Extra {index}",
                    "triggers": [{"trigger": "state", "entity_id": "input_boolean.used"}], "actions": []}
                   for index in range(40)]
        registry = er.async_get(hass)
        for config in configs:
            hass.states.async_set(registry.async_get_or_create(
                "automation", "automation", config["id"], suggested_object_id=config["id"]).entity_id, "on")
        path = os.path.join(hass.config.config_dir, "automations.yaml")
        with open(path, encoding="utf-8") as handle:
            original = yaml.safe_load(handle)
        # The only consumer of counter.visits comes last, past what the result lists.
        _write(path, configs + original)
        with patch.object(tool_common, "TOOL_RESULT_MAX_BYTES", 4000):
            body = _json((await self._ask(hass, {"kind": "integration", "id": ["input_boolean", "counter"]}))[0])
        assert body["consumer_count"] == 41 and body["consumers_not_listed"] == 41 - len(body["consumers"])
        assert "a1" not in [consumer["id"] for consumer in body["consumers"]]
        assert body["unreferenced"] == ["input_boolean.idle"] and json_size(json.dumps(body)) <= 4000


class TestRelationshipSelectors:
    """One call per SCOPE, not per entity: a selector covers every entity it names at once."""

    async def test_exactly_one_selector_is_required(self, hass, rel_env):
        for args in ({}, {"entity_id": "light.kitchen", "integration": "test_integration"}):
            content, outcome, _ = await _call("get_relationships", args, _access_key(), hass)
            assert outcome == "invalid_request"
            assert any(
                phrase in content["content"][0]["text"]
                for phrase in ("scope must", "no longer accepts", "Missing required argument: scope")
            )

    async def test_integration_scope_covers_every_entity_at_once(self, hass, rel_env):
        content, outcome, _ = await _call(
            "get_relationships", {"integration": "test_integration"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert set(body["scope"]["entity_ids"]) >= {"light.kitchen", "light.bedroom"}
        assert {c["kind"] for c in body["consumers"]} == {
            "automation", "script", "scene", "group"
        }

    async def test_device_scope(self, hass, rel_env):
        from homeassistant.helpers import device_registry as dr
        from homeassistant.helpers import entity_registry as er_mod

        entry = MockConfigEntry(domain="test_integration", entry_id="dev_scope")
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id, identifiers={("test_integration", "dscope")})
        light = er_mod.async_get(hass).async_get_or_create(
            "light", "test_integration", "uid_scope", config_entry=entry,
            suggested_object_id="desk", device_id=device.id)
        hass.states.async_set(light.entity_id, "on", {})
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "a", "alias": "Desk", "trigger": [], "action": [
                {"service": "light.turn_on", "target": {"entity_id": light.entity_id}}]},
        ])
        content, outcome, _ = await _call(
            "get_relationships", {"device_id": device.id}, _access_key(), hass)
        assert outcome == "allowed"
        assert _json(content)["scope"]["entity_ids"] == [light.entity_id]
        assert _json(content)["consumers"][0]["name"] == "Desk"

    async def test_area_scope_accepts_a_name_as_well_as_an_id(self, hass, rel_env):
        from homeassistant.helpers import area_registry as ar
        from homeassistant.helpers import entity_registry as er_mod

        area = ar.async_get(hass).async_get_or_create("Kitchen")
        er_mod.async_get(hass).async_update_entity("light.kitchen", area_id=area.id)
        for value in (area.id, "Kitchen", "kitchen"):
            content, outcome, _ = await _call(
                "get_relationships", {"area": value}, _access_key(), hass)
            assert outcome == "allowed", value
            assert _json(content)["scope"]["entity_ids"] == ["light.kitchen"]

    async def test_label_scope(self, hass, rel_env):
        from homeassistant.helpers import entity_registry as er_mod

        from homeassistant.helpers import label_registry as lr_mod

        # Core refuses a label it does not have.
        lr_mod.async_get(hass).async_create("critical")
        er_mod.async_get(hass).async_update_entity("light.kitchen", labels={"critical"})
        content, outcome, _ = await _call(
            "get_relationships", {"label": "critical"}, _access_key(), hass)
        assert outcome == "allowed"
        assert _json(content)["scope"]["entity_ids"] == ["light.kitchen"]

    async def test_an_empty_scope_is_the_same_answer_however_it_got_there(self, hass, rel_env):
        """A scope that matches nothing answers the same however it got there.

        A missing device and an unknown integration are byte-identical, so an
        empty scope is not an existence oracle.
        """
        missing, out1, _ = await _call(
            "get_relationships", {"device_id": "no_such_device"}, _access_key(), hass)
        unknown_platform, out2, _ = await _call(
            "get_relationships", {"integration": "not_installed"}, _access_key(), hass)
        assert out1 == out2 == "not_found"
        assert missing["content"][0]["text"] == unknown_platform["content"][0]["text"]


class TestRelationshipCoverage:
    """A fast call with silent blind spots is worse than a slow one: it produces
    a confident wrong answer to "is anything still using this"."""

    async def test_missing_caps_are_reported_not_hidden(self, hass, rel_env):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        body = _json(content)
        assert body["searched"] == ["automation", "script", "scene", "group"]
        assert {n["kind"] for n in body["not_searched"]} == {
            "dashboard", "config_entry", "reference_graph", "consumer_identity", "template",
        }
        cap_gaps = [n for n in body["not_searched"] if n["kind"] in {"dashboard", "config_entry"}]
        assert all("requires cap_" in n["reason"] for n in cap_gaps)

    async def test_reference_graph_adds_a_consumer_absent_from_yaml(
        self, hass, rel_env, monkeypatch,
    ):
        """HA's loaded graph covers consumers Phoenix cannot read from YAML."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        registry = er.async_get(hass)
        graph_only = registry.async_get_or_create(
            "automation",
            "test_integration",
            "graph-only-id",
            suggested_object_id="graph_only",
        )
        hass.states.async_set(graph_only.entity_id, "on", {"friendly_name": "Graph only"})

        async def _graph(hass_, command, payload):
            assert command == "search/related"
            assert payload == {"item_type": "entity", "item_id": "light.kitchen"}
            return {"automation": {graph_only.entity_id}}

        monkeypatch.setattr(disc, "async_ws_command", _graph)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass,
        )
        body = _json(content)
        consumer = next(c for c in body["consumers"] if c["name"] == "Graph only")
        assert consumer == {
            "kind": "automation",
            "id": "graph-only-id",
            "entity_id": "automation.graph_only",
            "name": "Graph only",
            "roles": ["reference"],
            "entities": [{"entity_id": "light.kitchen", "roles": ["reference"]}],
        }
        assert "person" in body["searched"]
        assert not [n for n in body.get("not_searched", []) if n["kind"] == "reference_graph"]

    async def test_real_home_assistant_graph_reaches_the_tool(
        self, hass, hass_admin_user,
    ):
        """Contract test: drive HA's real graph through Phoenix end to end."""
        from homeassistant.setup import async_setup_component

        hass.states.async_set("light.graph_target", "off")
        assert await async_setup_component(hass, "automation", {
            "automation": [{
                "id": "real-graph-contract",
                "alias": "Real graph contract",
                "trigger": [{"platform": "state", "entity_id": "light.graph_target"}],
                "action": [],
            }],
        })
        await hass.async_block_till_done()
        assert await async_setup_component(hass, "search", {"search": {}})

        content, outcome, _ = await _call(
            "get_relationships", {"entity_id": "light.graph_target"}, _access_key(), hass,
        )
        assert outcome == "allowed"
        consumer = next(
            item for item in _json(content)["consumers"]
            if item["name"] == "Real graph contract"
        )
        assert consumer["id"] == "real-graph-contract"
        assert consumer["roles"] == ["reference"]
        assert consumer["entities"] == [
            {"entity_id": "light.graph_target", "roles": ["reference"]},
        ]

    async def test_reference_graph_merges_without_weakening_yaml_roles(
        self, hass, rel_env, monkeypatch,
    ):
        """A graph hit must not duplicate a YAML hit or replace trigger/action detail."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _graph(hass_, command, payload):
            return {"automation": {rel_env["automation"]}}

        monkeypatch.setattr(disc, "async_ws_command", _graph)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass,
        )
        automations = [
            c for c in _json(content)["consumers"]
            if c["kind"] == "automation" and c["id"] == "auto1"
        ]
        assert len(automations) == 1
        assert automations[0]["roles"] == ["trigger"]
        assert automations[0]["entities"] == [
            {"entity_id": "light.kitchen", "roles": ["trigger"]},
        ]

    async def test_reference_graph_failure_keeps_yaml_and_discloses_the_gap(
        self, hass, rel_env, monkeypatch,
    ):
        """An unavailable graph is partial evidence, never an empty graph."""
        import custom_components.phoenix_mcp.tools.discovery as disc
        from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

        async def _unavailable(hass_, command, payload):
            raise WsDispatchError("WebSocket command not available: search/related")

        monkeypatch.setattr(disc, "async_ws_command", _unavailable)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass,
        )
        body = _json(content)
        assert {c["kind"] for c in body["consumers"]} >= {
            "automation", "script", "scene", "group",
        }
        gap = next(n for n in body["not_searched"] if n["kind"] == "reference_graph")
        assert "loaded in the UI" in gap["reason"]
        assert "reason_key" not in gap  # An agent's answer holds the sentence alone.

    async def test_reference_graph_queries_every_entity_in_a_broad_scope(
        self, hass, rel_env, monkeypatch,
    ):
        """A broad selector queries the reference graph for every entity in scope."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        queried = []

        async def _graph(hass_, command, payload):
            queried.append(payload["item_id"])
            return {}

        monkeypatch.setattr(disc, "async_ws_command", _graph)
        content, _, _ = await _call(
            "get_relationships", {"integration": "test_integration"}, _access_key(), hass,
        )
        body = _json(content)
        assert queried == sorted(body["scope"]["entity_ids"])
        assert "person" in body["searched"]

    async def test_reference_graph_unknown_consumer_type_is_a_visible_gap(
        self, hass, rel_env, monkeypatch,
    ):
        """A future HA relation must not be silently misread as completeness."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _future(hass_, command, payload):
            return {"future_consumer": {"future.example"}}

        monkeypatch.setattr(disc, "async_ws_command", _future)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass,
        )
        gap = next(
            item for item in _json(content)["not_searched"]
            if item["kind"] == "future_consumer"
        )
        assert "doesn't know" in gap["reason"]

    async def test_registry_write_preview_uses_the_same_reference_graph(
        self, hass, rel_env, monkeypatch,
    ):
        """Rename/delete approval previews need the same safety coverage."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        registry = er.async_get(hass)
        graph_only = registry.async_get_or_create(
            "automation",
            "test_integration",
            "preview-graph-id",
            suggested_object_id="preview_graph",
        )
        hass.states.async_set(graph_only.entity_id, "on", {"friendly_name": "Preview graph"})

        async def _dispatch(hass_, command, payload):
            if command == "search/related":
                return {"automation": {graph_only.entity_id}}
            assert command == "lovelace/dashboards/list"
            return []

        async def _dashboard(hass_, url_path):
            return None

        monkeypatch.setattr(disc, "async_ws_command", _dispatch)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _dashboard)
        preview = await disc._registry_relationships_preview(hass, ["light.kitchen"])
        assert any(
            consumer["id"] == "preview-graph-id"
            for consumer in preview["consumers"]
        )
        assert "person" in preview["searched"]

    async def test_dashboards_are_searched_with_a_patchable_path(self, hass, rel_env, monkeypatch):
        """The path is patch_dashboard's own addressing form, so a hit is
        directly actionable rather than something to go and find."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        layout = {"views": [{"cards": [
            {"type": "tile", "entity": "light.kitchen"},
            {"type": "tile", "entity": "light.elsewhere"},
        ]}]}

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return layout if url_path == "home" else None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        body = _json(content)
        assert "dashboard" in body["searched"]
        dash = next(c for c in body["consumers"] if c["kind"] == "dashboard")
        assert dash["id"] == "home" and dash["name"] == "Home"
        assert dash["paths"] == [["views", 0, "cards", 0, "entity"]]

    async def test_an_unreadable_dashboard_is_reported_not_skipped(self, hass, rel_env, monkeypatch):
        """Skipping a dashboard that failed to load while still claiming "searched:
        dashboard" is the confident-wrong-answer this whole tool exists to avoid, so
        the skip has to be visible."""
        import custom_components.phoenix_mcp.tools.discovery as disc
        from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

        async def _list(hass_, cmd, payload):
            return [{"url_path": "yamlmode", "title": "Legacy"}]

        async def _config(hass_, url_path):
            raise WsDispatchError("dashboard is not in storage mode")

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        body = _json(content)
        skipped = [n for n in body["not_searched"] if n.get("id") == "yamlmode"]
        assert skipped and "couldn't read dashboard yamlmode" in skipped[0]["reason"]

    async def test_a_failed_dashboard_list_says_none_were_searched(self, hass, rel_env, monkeypatch):
        import custom_components.phoenix_mcp.tools.discovery as disc
        from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError

        async def _list(hass_, cmd, payload):
            raise WsDispatchError("lovelace not loaded")

        async def _config(hass_, url_path):
            return None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        reasons = [n["reason"] for n in _json(content)["not_searched"]]
        assert any("searched none of them" in r for r in reasons)

    async def test_an_absent_default_dashboard_is_not_reported_as_a_gap(self, hass, rel_env, monkeypatch):
        """An auto-generated default has nothing stored to search, and saying so
        on every call would train the reader to ignore the field."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _list(hass_, cmd, payload):
            return []

        async def _config(hass_, url_path):
            return None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        body = _json(content)
        assert "dashboard" in body["searched"]
        assert not [n for n in body.get("not_searched", []) if n["kind"] == "dashboard"]

    @pytest.mark.parametrize("hidden", [False, True])
    async def test_a_config_entry_built_on_an_entity_is_found(self, hass, rel_env, hidden):
        """A config entry built on an entity is scanned, but never named to an access key
        that cannot access it.

        A helper config entry keeps an integration alive and nothing in HA records
        that dependency, so config entries are searched; a reference never grants
        visibility of the consumer's identity.
        """
        helper = MockConfigEntry(
            domain="attribute_as_sensor", entry_id="helper1", title="Kitchen brightness",
            options={"entity_id": "light.kitchen", "attribute": "brightness"},
        )
        helper.add_to_hass(hass)
        entity = er.async_get(hass).async_get_or_create(
            "sensor", helper.domain, "brightness", config_entry=helper,
            suggested_object_id="kitchen_brightness")
        hass.states.async_set(entity.entity_id, "10")
        access_key = _access_key(cap_integration_write="allow")
        access_key.permissions.entities[entity.entity_id] = PermissionNode(state="RED" if hidden else "GREEN")
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            access_key, hass)
        body = _json(content)
        assert "config_entry" in body["searched"]
        matches = [c for c in body["consumers"] if c["id"] == "helper1"]
        if hidden:
            assert matches == []
        else:
            assert len(matches) == 1
            assert matches[0]["kind"] == "config_entry"
            assert matches[0]["entities"] == [{"entity_id": "light.kitchen", "roles": [helper.domain]}]

    @pytest.mark.parametrize("hidden", [False, True])
    async def test_a_config_entry_key_name_is_never_assumed(self, hass, rel_env, hidden):
        """Config entries are matched by entity-id-shaped VALUE, not by key name.

        Integrations store their source entity under whatever key they like
        (entity_id, source, entity_ids). An entry the access key cannot access is still
        never named.
        """
        helper = MockConfigEntry(
            domain="derivative", entry_id="helper2", title="Rate",
            options={"source": "light.kitchen"},
        )
        helper.add_to_hass(hass)
        entity = er.async_get(hass).async_get_or_create(
            "sensor", helper.domain, "rate", config_entry=helper,
            suggested_object_id="kitchen_rate")
        hass.states.async_set(entity.entity_id, "1")
        access_key = _access_key(cap_integration_write="allow")
        access_key.permissions.entities[entity.entity_id] = PermissionNode(state="RED" if hidden else "GREEN")
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            access_key, hass)
        matches = [c for c in _json(content)["consumers"] if c["id"] == "helper2"]
        if hidden:
            assert matches == []
        else:
            assert len(matches) == 1
            assert matches[0]["kind"] == "config_entry"
            assert matches[0]["entities"] == [{"entity_id": "light.kitchen", "roles": [helper.domain]}]

    async def test_a_config_entry_consumer_name_is_scrubbed(self, hass, rel_env):
        """An entry titled by its host shows the same scrubbed title as list_integrations."""
        helper = MockConfigEntry(
            domain="derivative", entry_id="helper3", title="Rate from 192.168.1.50",
            options={"source": "light.kitchen"},
        )
        helper.add_to_hass(hass)
        entity = er.async_get(hass).async_get_or_create(
            "sensor", helper.domain, "rate3", config_entry=helper, suggested_object_id="kitchen_rate3")
        hass.states.async_set(entity.entity_id, "1")
        access_key = _access_key(cap_integration_write="allow")
        access_key.permissions.entities[entity.entity_id] = PermissionNode(state="GREEN")
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, access_key, hass)
        matches = [c for c in _json(content)["consumers"] if c["id"] == "helper3"]
        assert [m["name"] for m in matches] == ["Rate from <redacted-ip>"]

    async def test_a_ui_group_helper_is_listed_once(self, hass, rel_env, monkeypatch):
        """The body scan finds its config entry and HA's graph names its group entity: one consumer."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        helper = MockConfigEntry(
            domain="group", entry_id="group-helper", title="Kitchen lights",
            options={"group_type": "light", "entities": ["light.kitchen"]},
        )
        helper.add_to_hass(hass)
        entity = er.async_get(hass).async_get_or_create(
            "light", "group", "group-helper", config_entry=helper, suggested_object_id="kitchen_lights")
        hass.states.async_set(entity.entity_id, "on", {"friendly_name": "Kitchen lights"})

        async def _graph(hass_, command, payload):
            return {"group": {entity.entity_id}} if payload["item_id"] == "light.kitchen" else {}

        monkeypatch.setattr(disc, "async_ws_command", _graph)
        access_key = _access_key(cap_integration_write="allow")
        access_key.permissions.entities[entity.entity_id] = PermissionNode(state="GREEN")
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, access_key, hass)
        matches = [c for c in _json(content)["consumers"] if "group-helper" in (c["id"], c.get("entity_id"))
                   or c.get("entity_id") == entity.entity_id]
        assert len(matches) == 1, matches
        assert matches[0]["kind"] == "config_entry" and matches[0]["id"] == "group-helper"
        assert matches[0]["entity_id"] == entity.entity_id
        assert matches[0]["entities"] == [{"entity_id": "light.kitchen", "roles": ["group"]}]

    async def test_a_list_scope_names_the_values_that_cover_nothing_readable(self, hass, rel_env):
        """Hidden and missing alike, instead of narrowing the answer silently."""
        access_key = _access_key()
        content, _, _ = await _call("get_relationships", {"scope": {"kind": "entity", "id": [
            "light.kitchen", "sensor.secret", "light.nowhere"]}}, access_key, hass)
        scope = _json(content)["scope"]
        assert scope["entity_ids"] == ["light.kitchen"]
        assert scope["not_found"] == ["sensor.secret", "light.nowhere"]
        content, _, _ = await _call("get_relationships", {"scope": {"kind": "integration", "id": [
            "test_integration", "nothing_here"]}}, access_key, hass)
        assert _json(content)["scope"]["not_found"] == ["nothing_here"]
        content, _, _ = await _call("get_relationships", {"scope": {"kind": "entity", "id": "light.kitchen"}},
                                    access_key, hass)
        assert "not_found" not in _json(content)["scope"]

    async def test_dangling_references_come_free_with_the_walk(self, hass, rel_env):
        """An id referenced by something but present in neither hass.states nor
        the registry can never resolve again, for anyone."""
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "a", "alias": "Dead", "trigger": [
                {"platform": "state", "entity_id": "light.kitchen"}], "action": [
                {"service": "lock.lock", "target": {"entity_id": "lock.front_door"}}]},
        ])
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert "lock.front_door" in _dangling(_json(content))

    async def test_a_dead_reference_in_a_domain_that_is_gone_is_still_reported(self, hass, rel_env):
        """Typed holders are trusted without a domain check.

        A reference into a domain the instance no longer has at all can never
        resolve, which makes it MORE dangling. `lock` has no entities and no
        services here, and lock.front_door must still be reported.
        """
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "a", "alias": "Dead", "trigger": [
                {"platform": "state", "entity_id": "light.kitchen"}], "action": [
                {"service": "lock.lock", "target": {"entity_id": "lock.front_door"}}]},
        ])
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert "lock.front_door" in _dangling(_json(content))

    @pytest.mark.parametrize("value", [
        "{{ trigger.entity_id }}", "input_boolean.{{ fan | lower }}_state", "all",
    ])
    async def test_a_runtime_computed_target_is_not_a_dead_reference(self, hass, rel_env, value):
        """A templated entity_id and HA's `all` wildcard are computed at runtime,
        so they are never reported as dead references."""
        _write(hass.config.path("scripts.yaml"), {
            "greet": {"alias": "Greet", "sequence": [
                {"service": "light.turn_on", "target": {"entity_id": "light.kitchen"}},
                {"service": "light.turn_off", "target": {"entity_id": value}}]},
        })
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert _dangling(_json(content)) == []

    @pytest.mark.parametrize("junk", ["1.3em", "3.4", "attributes.device_class", "deye_p3.yaml"])
    async def test_a_dashboard_string_that_merely_looks_like_an_id_is_not_reported(
        self, hass, rel_env, monkeypatch, junk,
    ):
        """A card's CSS, a version string, a template fragment and a filename all
        match the entity-id shape. The value walk has no type information, so it
        gets the domain check the typed sources deliberately do not."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [
                {"type": "tile", "entity": "light.kitchen", "height": junk}]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert _dangling(_json(content)) == []

    async def test_a_dashboard_reference_to_a_removed_entity_is_still_reported(
        self, hass, rel_env, monkeypatch,
    ):
        """The domain check must not hide a dashboard reference to a removed
        entity: that is exactly the ghost that makes a layout unwritable."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [
                {"type": "tile", "entity": "light.kitchen"},
                {"type": "tile", "entity": "light.removed_last_year"}]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert _dangling(_json(content)) == ["light.removed_last_year"]

    async def test_a_domain_with_services_but_no_entities_still_counts(
        self, hass, rel_env, monkeypatch,
    ):
        """A domain with services but no entities still counts as a real domain.

        The domain set unions services, so when an integration is loaded but its
        last entity is gone, a dashboard still pointing at one is a real dead
        reference rather than a made-up domain.
        """
        import custom_components.phoenix_mcp.tools.discovery as disc

        hass.services.async_register("lock", "lock", lambda call: None)

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [
                {"type": "tile", "entity": "light.kitchen"},
                {"type": "tile", "entity": "lock.front_door"}]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert "lock.front_door" in _dangling(_json(content))

    async def test_a_card_calling_a_service_is_not_a_dead_entity(self, hass, rel_env, monkeypatch):
        """A card's perform_action holds `button.press`, which has the shape of an
        entity id in a position the value walk reads. Its POSITION (a service
        field) marks it as a verb, so it is not reported as a dead entity."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        hass.services.async_register("button", "press", lambda call: None)

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [{
                "type": "button", "entity": "light.kitchen",
                "tap_action": {"action": "perform-action", "perform_action": "button.press"},
            }]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert _dangling(_json(content)) == []

    async def test_a_card_calling_a_script_that_is_gone_is_still_reported(
        self, hass, rel_env, monkeypatch,
    ):
        """A card calling a deleted script is still reported.

        Running a script IS its service name, so the service-position exclusion
        spares the `script` domain: a card pointing at a deleted script looks like
        the service call above and is the most valuable find here.
        """
        import custom_components.phoenix_mcp.tools.discovery as disc

        # Any instance that can have a dead script reference has the script
        # integration loaded, which is what puts `script` in the domain set.
        hass.services.async_register("script", "turn_on", lambda call: None)

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [{
                "type": "button", "entity": "light.kitchen",
                "tap_action": {"action": "perform-action",
                               "perform_action": "script.deleted_last_year"},
            }]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert _dangling(_json(content)) == ["script.deleted_last_year"]

    async def test_a_script_targeting_a_service_name_is_still_a_bad_reference(self, hass, rel_env):
        """The service exclusion is scoped to the value walk, and this is why.
        An `entity_id:` key states that its value was MEANT to be an entity, so
        one holding a service name is a config error worth surfacing, not a
        service call to filter away."""
        hass.services.async_register("button", "press", lambda call: None)
        _write(hass.config.path("scripts.yaml"), {
            "greet": {"alias": "Greet", "sequence": [
                {"service": "light.turn_on", "target": {"entity_id": "light.kitchen"}},
                {"service": "button.press", "target": {"entity_id": "button.press"}}]},
        })
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert _dangling(_json(content)) == ["button.press"]

    async def test_a_dangling_reference_names_what_still_points_at_it(
        self, hass, rel_env, monkeypatch,
    ):
        """A dangling entry names the consumer, and the card path, still pointing at it.

        "script.x is dead" sends someone hunting; the holder makes it a repair.
        """
        import custom_components.phoenix_mcp.tools.discovery as disc

        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "auto1", "alias": "Morning", "trigger": [
                {"platform": "state", "entity_id": "light.kitchen"}], "action": [
                {"service": "light.turn_on", "target": {"entity_id": "light.gone"}}]},
        ])

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [
                {"type": "tile", "entity": "light.kitchen"},
                {"type": "tile", "entity": "light.gone"}]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        entry = next(d for d in _json(content)["dangling_references"]
                     if d["entity_id"] == "light.gone")
        holders = {h["kind"]: h for h in entry["referenced_by"]}
        assert holders["automation"]["name"] == "Morning"
        assert holders["dashboard"]["id"] == "home"
        assert holders["dashboard"]["paths"] == [["views", 0, "cards", 1, "entity"]]
        assert holders["dashboard"]["path_count"] == 1
        assert holders["dashboard"]["truncated"] is False
        # The provenance flags are how the filter decides; they are not a caller's
        # business and must not leak into the response.
        assert "typed" not in holders["automation"] and "service" not in holders["automation"]

    async def test_one_vouching_holder_is_enough(self, hass, rel_env, monkeypatch):
        """A dead id can be referenced from several places at once, and the
        holders disagree about how much they knew. An automation's `entity_id:`
        key says this was meant to be an entity; a card's perform_action for the
        same string says nothing (it is where a verb goes). The typed holder
        settles it, so requiring every holder to vouch would lose the finding."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        hass.services.async_register("button", "press", lambda call: None)
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "auto1", "alias": "Morning", "trigger": [
                {"platform": "state", "entity_id": "light.kitchen"}], "action": [
                {"service": "button.press", "target": {"entity_id": "button.gone"}}]},
        ])

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [{
                "type": "button", "entity": "light.kitchen",
                "tap_action": {"action": "perform-action", "perform_action": "button.gone"},
            }]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        assert _dangling(_json(content)) == ["button.gone"]

    async def test_many_hits_on_one_consumer_group_into_one_holder(
        self, hass, rel_env, monkeypatch,
    ):
        """Many hits on one consumer group into one holder with its paths.

        The operator's question is WHICH thing to open, so an ungrouped list that
        repeats one dashboard's identity per hit would bury the answer.
        """
        import custom_components.phoenix_mcp.tools.discovery as disc
        from custom_components.phoenix_mcp.const import MAX_DANGLING_PATHS

        cards = [{"type": "tile", "entity": "light.kitchen"}] + [
            {"type": "button", "tap_action": {"perform_action": "script.gone"}}
            for _ in range(18)
        ]

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            # None is the default dashboard; only "home" carries the layout.
            return {"views": [{"cards": cards}]} if url_path == "home" else None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        hass.services.async_register("script", "turn_on", lambda call: None)
        content, _, _ = await _call(
            "get_relationships", {"entity_id": "light.kitchen"},
            _access_key(cap_lovelace_write="allow"), hass)
        entry = next(d for d in _json(content)["dangling_references"]
                     if d["entity_id"] == "script.gone")
        assert len(entry["referenced_by"]) == 1
        holder = entry["referenced_by"][0]
        # The clipped list reports its own true size, so it cannot read as whole.
        assert holder["path_count"] == 18
        assert len(holder["paths"]) == MAX_DANGLING_PATHS
        assert holder["truncated"] is True

    async def test_one_consumer_referencing_a_dead_id_twice_is_listed_once(self, hass, rel_env):
        """One consumer naming the same dead entity in two roles is listed once."""
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "auto1", "alias": "Morning",
             "trigger": [{"platform": "state", "entity_id": "light.gone"},
                         {"platform": "state", "entity_id": "light.kitchen"}],
             "action": [{"service": "light.turn_on", "target": {"entity_id": "light.gone"}}]},
        ])
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        entry = next(d for d in _json(content)["dangling_references"]
                     if d["entity_id"] == "light.gone")
        assert len(entry["referenced_by"]) == 1
        assert entry["referenced_by"][0]["name"] == "Morning"

    async def test_a_non_default_yaml_layout_is_still_read(self, hass, rel_env):
        """A non-default layout is still read.

        A domain routed through !include_dir_list must not read as EMPTY, which is
        indistinguishable from a genuinely unused entity and the worst answer here.
        """
        os.remove(os.path.join(hass.config.config_dir, "automations.yaml"))
        with open(hass.config.path("configuration.yaml"), "w", encoding="utf-8") as f:
            f.write("automation: !include_dir_list automations/\n")
        os.makedirs(os.path.join(hass.config.config_dir, "automations"), exist_ok=True)
        _write(os.path.join(hass.config.config_dir, "automations", "one.yaml"), {
            "id": "split1", "alias": "Split Out",
            "trigger": [{"platform": "state", "entity_id": "light.kitchen"}], "action": [],
        })
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        autos = [c for c in _json(content)["consumers"] if c["kind"] == "automation"]
        assert autos and autos[0]["name"] == "Split Out"

    async def test_a_package_tree_is_named_rather_than_silently_skipped(self, hass, rel_env):
        """HA merges packages into the domain and this does not resolve them, so
        the answer is incomplete and has to say so."""
        with open(hass.config.path("configuration.yaml"), "w", encoding="utf-8") as f:
            f.write("homeassistant:\n  packages: !include_dir_named packages/\n"
                    "automation: !include automations.yaml\n")
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        body = _json(content)
        # Still searched, just not exhaustively; both facts are reported.
        assert "automation" in body["searched"]
        assert any("packages" in n["reason"] for n in body["not_searched"])

    async def test_a_live_entity_is_never_reported_dangling(self, hass, rel_env):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert _dangling(_json(content)) == []


class TestDescribeEntity:
    async def test_deny_without_cap(self, hass, rel_env):
        _, outcome, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, _access_key(cap_search="deny"), hass)
        assert outcome == "denied"

    async def test_describe(self, hass, rel_env):
        content, outcome, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["domain"] == "light"
        assert body["state"] == "on"
        assert body["writable"] is True
        kinds = {r["kind"] for r in body["referenced_by"]}
        assert kinds == {"automation", "script", "scene"}
        assert "mesa_control_mode" not in body  # MagicMock data, so skipped via the mode check below

    async def test_describe_reports_unreadable_reference_branches(self, hass, rel_env):
        """A short reverse-reference list must not hide package coverage gaps."""
        with open(hass.config.path("configuration.yaml"), "w", encoding="utf-8") as f:
            f.write("homeassistant:\n  packages: !include_dir_named packages/\n"
                    "automation: !include automations.yaml\n"
                    "script: !include scripts.yaml\n"
                    "scene: !include scenes.yaml\n")

        content, _, _ = await _call(
            "describe_entity", {"entity_id": "light.kitchen"}, _access_key(), hass)
        body = _json(content)
        assert {r["kind"] for r in body["referenced_by"]} == {"automation", "script", "scene"}
        assert any("packages" in item["reason"] for item in body["referenced_by_not_searched"])

    async def test_inaccessible_not_found(self, hass, rel_env):
        _, outcome, _ = await _call("describe_entity", {"entity_id": "sensor.secret"}, _access_key(), hass)
        assert outcome == "not_found"

    async def test_referenced_by_states_its_own_limit(self, hass, rel_env):
        """referenced_by covers only automations, scripts and scenes, and says so.

        Unqualified, a short list here reads as PROOF nothing else uses the entity,
        the confident wrong answer get_relationships exists to avoid. The
        difference in coverage is fine; hiding it is not.
        """
        content, _, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, _access_key(), hass)
        note = _json(content)["referenced_by_note"]
        assert "get_relationships" in note
        assert "dashboards" in note and "config entries" in note

    async def test_entity_category_annotated(self, hass, rel_env):
        # describe_entity labels a config/diagnostic entity with its category
        # (a setup/health entity, not a primary control), independent of MESA.
        ent_reg = er.async_get(hass)
        diag = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_diag",
            suggested_object_id="firmware",
            entity_category=EntityCategory.DIAGNOSTIC,
        )
        hass.states.async_set(diag.entity_id, "1.0", {})
        content, outcome, _ = await _call("describe_entity", {"entity_id": diag.entity_id}, _access_key(), hass)
        assert outcome == "allowed"
        assert _json(content)["entity_category"] == "diagnostic"

    async def test_entity_category_omitted_for_primary(self, hass, rel_env):
        content, _, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, _access_key(), hass)
        assert "entity_category" not in _json(content)


class TestWholeHomeDangling:
    """Scope kind home: every readable holder's dead references, without naming a scope first."""

    async def _home(self, hass, monkeypatch, access_key, scope=None):
        import custom_components.phoenix_mcp.tools.discovery as disc

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return {"views": [{"cards": [
                {"type": "tile", "entity": "light.gone"},
                {"type": "custom:mushroom-card", "entity": "sensor.custom_gone",
                 "tap_action": {"action": "perform-action", "perform_action": "script.turn_on"}},
                {"type": "button", "tap_action": {"action": "perform-action", "perform_action": "script.gone"}},
                {"type": "tile", "entity": "light.kitchen"}]}]}

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        hass.services.async_register("script", "turn_on", lambda call: None)
        return await _call_tool("get_relationships", {"scope": scope or {"kind": "home", "id": "all"}}, access_key, hass, MagicMock())

    async def test_home_lists_every_holders_dead_references_and_nothing_else(self, hass, rel_env, monkeypatch):
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [
            {"id": "auto1", "alias": "Morning", "trigger": [{"platform": "state", "entity_id": "light.kitchen"}],
             "action": [{"service": "light.turn_on", "target": {"entity_id": "light.gone"}}]},
        ])
        content, outcome, resource = await self._home(hass, monkeypatch, _access_key(cap_lovelace_write="allow"))
        body = _json(content)
        assert (outcome, resource, body["scope"]) == ("allowed", "home", {"kind": "home"})
        assert "consumers" not in body and "unreferenced" not in body
        # script.turn_on is the script domain's own verb; script.gone names a script that is gone.
        assert sorted(_dangling(body)) == ["light.gone", "script.gone", "sensor.custom_gone"] and body["dangling_count"] == 3
        gone = {h["kind"]: h for h in next(d for d in body["dangling_references"] if d["entity_id"] == "light.gone")["referenced_by"]}
        assert gone["automation"]["name"] == "Morning" and "custom_card_paths" not in gone["dashboard"]
        custom = next(d for d in body["dangling_references"] if d["entity_id"] == "sensor.custom_gone")["referenced_by"][0]
        assert (custom["paths"], custom["custom_card_paths"]) == ([["views", 0, "cards", 1, "entity"]], 1)

    async def test_home_hides_holders_the_key_cannot_see(self, hass, rel_env, monkeypatch):
        """Without dashboard reach the dashboards are not searched, and say so."""
        content, _outcome, _ = await self._home(hass, monkeypatch, _access_key())
        body = _json(content)
        assert _dangling(body) == []
        assert {"kind": "dashboard", "reason": "requires cap_lovelace_write"} in body["not_searched"]

    async def test_home_takes_only_the_id_all(self, hass, rel_env, monkeypatch):
        key = _access_key(cap_lovelace_write="allow")
        content, outcome, _ = await self._home(hass, monkeypatch, key, scope={"kind": "home"})
        assert outcome == "invalid_request" and "required field: id" in content["content"][0]["text"]
        for scope in ({"kind": "home", "id": "x"}, {"kind": "home", "id": ["all"]}):
            content, outcome, _ = await self._home(hass, monkeypatch, key, scope=scope)
            assert outcome == "invalid_request" and 'takes id "all"' in content["content"][0]["text"], scope


class TestDashboardDangling:
    """Scope kind dashboard: what one dashboard's cards name that no longer exists."""

    CARD = {"type": "custom:mod-card", "style": "ha-card { border: 0 }", "card": {
        "type": "custom:vertical-stack-in-card", "cards": [
            {"type": "entities", "entities": ["light.gone", "sensor.secret", "light.kitchen"]}]}}

    @pytest.fixture
    async def boards(self, hass, hass_admin_user, rel_env):
        from custom_components.phoenix_mcp.ws_dispatch import async_save_lovelace_config, async_ws_command
        assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
        for url_path in ("board-a", "board-empty"):
            await async_ws_command(hass, "lovelace/dashboards/create", {"url_path": url_path, "title": url_path})
        await async_save_lovelace_config(hass, "board-a", {"views": [{"cards": [{"type": "clock"}, self.CARD]}]})
        await async_save_lovelace_config(hass, None, {"views": [{"cards": [{"type": "tile", "entity": "light.default_gone"}]}]})
        return hass

    async def _ask(self, hass, scope_id, **caps):
        return await _call_tool("get_relationships", {"scope": {"kind": "dashboard", "id": scope_id}},
                                _access_key(**{"cap_lovelace_write": "allow", **caps}), hass, MagicMock())

    async def test_it_names_the_missing_entity_with_its_card_path_and_never_the_hidden_one(self, boards):
        _write(os.path.join(boards.config.config_dir, "automations.yaml"), [
            {"id": "auto1", "alias": "Morning", "trigger": [{"platform": "state", "entity_id": "light.gone"}],
             "action": [{"service": "light.turn_on", "target": {"entity_id": "light.other_gone"}}]}])
        content, outcome, resource = await self._ask(boards, "board-a")
        body = _json(content)
        assert (outcome, resource, body["scope"]) == ("allowed", "dashboard:board-a", {"kind": "dashboard", "id": "board-a"})
        dead, = body["dangling_references"]
        assert dead["entity_id"] == "light.gone" and body["dangling_count"] == 1
        # The automation naming it too is another holder, outside this scope.
        holder, = dead["referenced_by"]
        assert (holder["kind"], holder["id"]) == ("dashboard", "board-a")
        assert holder["paths"] == [["views", 0, "cards", 1, "card", "cards", 0, "entities", 0]]
        assert "sensor.secret" not in content["content"][0]["text"] and body["searched"] == ["dashboard"]

    async def test_the_default_dashboard_goes_by_the_name_the_search_gives_it(self, boards):
        assert _dangling(_json((await self._ask(boards, "lovelace"))[0])) == ["light.default_gone"]

    async def test_it_needs_the_capability_a_dashboard_read_needs(self, boards):
        content, outcome, _ = await self._ask(boards, "board-a", cap_lovelace_write="deny")
        assert outcome == "denied" and "light.gone" not in content["content"][0]["text"]
        content, outcome, _ = await self._ask(boards, "board-a", cap_search="deny")
        assert outcome == "denied"

    @pytest.mark.parametrize("scope_id,outcome,needle", [
        ("board-none", "invalid_request", "Could not read dashboard"),
        ("board-empty", "not_found", "stores no cards"),
        (["board-a"], "invalid_request", "one URL path"),
        (" ", "invalid_request", "one URL path"),
    ])
    async def test_a_dashboard_without_stored_cards_is_never_reported_clean(self, boards, scope_id, outcome, needle):
        content, got, _ = await self._ask(boards, scope_id)
        assert got == outcome and needle in content["content"][0]["text"]


class TestTemplateReferences:
    """An entity ID written in a template or other text is a use, found as a whole token.

    Only in-scope IDs leave the text, so it never names an unrelated or hidden entity and never
    adds a dangling reference. An ID a template builds while it runs cannot be found, and
    not_searched says so.
    """

    @pytest.fixture
    def templated(self, hass, rel_env, monkeypatch):
        """Every source holding light.kitchen in a template only, and a dashboard reader."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [{
            "id": "auto_t", "alias": "Templated",
            "trigger": [{"platform": "template", "value_template": "{{ is_state('light.kitchen', 'on') }}"}],
            "action": [{"service": "notify.notify", "data": {
                "message": "{{ states.light.bedroom.state }} and {{ states('sensor.gone') }} {{ states('sensor.secret') }}"}}],
        }])
        _write(hass.config.path("scripts.yaml"), {
            "report": {"alias": "Report", "sequence": [
                {"service": "notify.notify", "data": {"message": "{{ state_attr('light.kitchen', 'brightness') }}"}}]},
        })
        layout = {"views": [{"cards": [
            {"type": "markdown", "content": "Kitchen is {{ states('light.kitchen') }}"},
            {"type": "tile", "entity": "light.bedroom"},
        ]}]}

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return layout if url_path == "home" else None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        price = MockConfigEntry(domain="energy_prices", entry_id="price", title="Prices",
                                data={"price_template": "{{ states('light.kitchen') | float * 2 }}"})
        helper = MockConfigEntry(domain="template", entry_id="tpl", title="Kitchen on",
                                 options={"template_type": "binary_sensor",
                                          "state": "{{ is_state(\"light.kitchen\", 'on') }}"})
        key = _access_key(cap_lovelace_write="allow", cap_integration_write="allow")
        for entry in (price, helper):
            entry.add_to_hass(hass)
            row = er.async_get(hass).async_get_or_create(
                "sensor", entry.domain, entry.entry_id, config_entry=entry, suggested_object_id=entry.entry_id)
            hass.states.async_set(row.entity_id, "1")
            key.permissions.entities[row.entity_id] = PermissionNode(state="GREEN")
        return key

    async def test_every_source_finds_an_id_written_only_in_a_template(self, hass, templated):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, templated, hass)
        body = _json(content)
        by = {(c["kind"], c["id"]): c for c in body["consumers"]}
        assert by[("automation", "auto_t")]["entities"] == [{"entity_id": "light.kitchen", "roles": ["reference"]}]
        assert by[("script", "report")]["entities"] == [{"entity_id": "light.kitchen", "roles": ["reference"]}]
        dashboard = by[("dashboard", "home")]
        assert dashboard["paths"] == [["views", 0, "cards", 0, "content"]]
        assert by[("config_entry", "price")]["entities"] == [{"entity_id": "light.kitchen", "roles": ["energy_prices"]}]
        assert by[("config_entry", "tpl")]["entities"] == [{"entity_id": "light.kitchen", "roles": ["template"]}]
        assert "light.kitchen" not in body["unreferenced"]

    async def test_the_states_object_form_and_a_typed_role_beside_it(self, hass, templated):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.bedroom"}, templated, hass)
        by = {(c["kind"], c["id"]): c for c in _json(content)["consumers"]}
        assert by[("automation", "auto_t")]["entities"] == [{"entity_id": "light.bedroom", "roles": ["reference"]}]
        # The tile names it as a whole value; the role and path are the card's, once.
        assert by[("dashboard", "home")]["paths"] == [["views", 0, "cards", 1, "entity"]]

    async def test_a_typed_role_is_not_diluted_by_a_mention(self, hass, rel_env):
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [{
            "id": "auto1", "alias": "Morning",
            "trigger": [{"platform": "state", "entity_id": "light.kitchen"}],
            "action": [{"service": "notify.notify", "data": {"message": "{{ states('light.kitchen') }}"}}],
        }])
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        automation = next(c for c in _json(content)["consumers"] if c["kind"] == "automation")
        assert automation["entities"] == [{"entity_id": "light.kitchen", "roles": ["trigger"]}]

    async def test_text_names_no_hidden_entity_and_no_dangling_reference(self, hass, templated):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, templated, hass)
        body = _json(content)
        text = json.dumps(body)
        assert "sensor.secret" not in text and "sensor.gone" not in text
        assert body["dangling_references"] == []
        home, _, _ = await _call("get_relationships", {"scope": {"kind": "home", "id": "all"}}, templated, hass)
        assert "sensor.gone" not in _dangling(_json(home))

    async def test_a_whole_token_only(self, hass, rel_env):
        tax = er.async_get(hass).async_get_or_create("light", "test_integration", "uid_tax", suggested_object_id="tax")
        hass.states.async_set(tax.entity_id, "on")
        _write(hass.config.path("scripts.yaml"), {
            "rate": {"alias": "Rate", "sequence": [
                {"service": "notify.notify", "data": {"message": "{{ states('light.tax_rate') }} light.taxes"}}]},
        })
        content, _, _ = await _call("get_relationships", {"entity_id": "light.tax"}, _access_key(), hass)
        body = _json(content)
        assert body["consumers"] == [] and body["unreferenced"] == ["light.tax"]

    async def test_not_searched_says_built_ids_cannot_be_found(self, hass, rel_env):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, _access_key(), hass)
        reasons = {n["kind"]: n["reason"] for n in _json(content)["not_searched"]}
        assert "builds while it runs" in reasons["template"]

    async def test_the_approval_preview_finds_a_template_consumer(self, hass, templated):
        import custom_components.phoenix_mcp.tools.discovery as disc

        preview = await disc._registry_relationships_preview(hass, ["light.kitchen"])
        kinds = {(c["kind"], c["id"]) for c in preview["consumers"]}
        assert {("automation", "auto_t"), ("script", "report"), ("dashboard", "home"),
                ("config_entry", "price"), ("config_entry", "tpl")} <= kinds
        assert any(gap["kind"] == "template" for gap in preview["not_searched"])

    async def test_describe_entity_lists_a_template_consumer(self, hass, templated):
        content, _, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, templated, hass)
        refs = {(r["kind"], r["id"]): r["roles"] for r in _json(content)["referenced_by"]}
        assert refs[("automation", "auto_t")] == ["reference"]
        assert refs[("script", "report")] == ["reference"]


class TestCaseAndKeyReferences:
    """An entity ID in any case, or used as a dictionary key, is a use of that entity.

    The permission check reads an ID in any case, so the search does too, and a scope spelled with
    capitals never lists a used entity as unreferenced. Capitals and keys in an untyped holder count
    toward use, never toward a dangling reference.
    """

    @pytest.fixture
    def keyed(self, hass, rel_env, monkeypatch):
        """A HomeKit-like entry keyed by entity ID, a custom card's per-entity map, and capitals."""
        import custom_components.phoenix_mcp.tools.discovery as disc

        layout = {"views": [{"cards": [
            {"type": "custom:fancy-card", "styles": {"light.kitchen": {"color": "red"}, "light.gone": {}}},
            {"type": "markdown", "content": "{{ states('Light.Bedroom') }}"},
            {"type": "tile", "entity": "Media.Player"},
        ]}]}

        async def _list(hass_, cmd, payload):
            return [{"url_path": "home", "title": "Home"}]

        async def _config(hass_, url_path):
            return layout if url_path == "home" else None

        monkeypatch.setattr(disc, "async_ws_command", _list)
        monkeypatch.setattr(disc, "async_get_lovelace_config", _config)
        bridge = MockConfigEntry(domain="homekit", entry_id="bridge", title="Bridge",
                                 options={"entity_config": {"light.kitchen": {"name": "Island"},
                                                            "light.missing": {}},
                                          "filter": {"include_entities": ["Light.Bedroom"]}})
        key = _access_key(cap_lovelace_write="allow", cap_integration_write="allow")
        bridge.add_to_hass(hass)
        row = er.async_get(hass).async_get_or_create(
            "switch", "homekit", "bridge", config_entry=bridge, suggested_object_id="bridge")
        hass.states.async_set(row.entity_id, "on")
        key.permissions.entities[row.entity_id] = PermissionNode(state="GREEN")
        return key

    @pytest.mark.parametrize("pass_through", [False, True])
    async def test_a_scope_in_capitals_finds_the_same_consumers(self, hass, rel_env, pass_through):
        key = _access_key()
        if pass_through:
            from tests.runtime_fixtures import exposure_key
            key = exposure_key(filtered=False)
        lower, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, key, hass)
        upper, outcome, _ = await _call("get_relationships", {"entity_id": "LIGHT.Kitchen"}, key, hass)
        lower_body, upper_body = _json(lower), _json(upper)
        assert outcome == "allowed"
        assert upper_body["consumers"] == lower_body["consumers"] != []
        assert upper_body["unreferenced"] == []
        assert upper_body["scope"]["entity_ids"] == ["light.kitchen"]
        assert upper_body["scope"]["value"] == "light.kitchen"

    async def test_a_list_naming_one_entity_twice_is_one_entity(self, hass, rel_env):
        content, _, _ = await _call(
            "get_relationships", {"scope": {"kind": "entity", "id": ["light.kitchen", "LIGHT.KITCHEN"]}},
            _access_key(), hass)
        scope = _json(content)["scope"]
        assert scope["value"] == ["light.kitchen"] and scope["count"] == 1 and scope["not_found"] == []

    @pytest.mark.parametrize("pass_through", [False, True])
    async def test_a_hidden_entity_in_capitals_reads_as_missing(self, home, rel_env, pass_through):
        from tests.runtime_fixtures import EXPOSURE_HIDDEN, exposure_key

        hass = home
        if pass_through:
            key, hidden = exposure_key(), EXPOSURE_HIDDEN.upper()
        else:
            key, hidden = _access_key(), "SENSOR.SECRET"
        answers = []
        for entity_id in (hidden, hidden.lower(), "light.nothing_here"):
            content, outcome, _ = await _call("get_relationships", {"entity_id": entity_id}, key, hass)
            answers.append((content["content"][0]["text"], outcome))
        assert answers[0] == answers[1] == answers[2] == ("Entity not found.", "not_found")

    async def test_a_configuration_in_capitals_is_a_use(self, hass, rel_env):
        _write(os.path.join(hass.config.config_dir, "automations.yaml"), [{
            "id": "auto_c", "alias": "Capitals",
            "trigger": [{"platform": "state", "entity_id": "Light.Kitchen"}],
            "action": [{"service": "notify.notify", "data": {"message": "{{ states('Light.Bedroom') }}"}},
                       {"service": "light.turn_on", "target": {"entity_id": "Light.Gone"}}],
        }])
        _write(hass.config.path("scripts.yaml"), {
            "caps": {"alias": "Caps", "sequence": [
                {"service": "light.turn_on", "target": {"entity_id": "LIGHT.KITCHEN"}}]},
        })
        _write(hass.config.path("scenes.yaml"), [
            {"id": "s1", "name": "Evening", "entities": {"Light.Kitchen": "on"}},
        ])
        content, _, _ = await _call(
            "get_relationships", {"scope": {"kind": "entity", "id": ["light.kitchen", "light.bedroom"]}},
            _access_key(), hass)
        body = _json(content)
        by = {(c["kind"], c["id"]): c["entities"] for c in body["consumers"]}
        assert by[("automation", "auto_c")] == [
            {"entity_id": "light.bedroom", "roles": ["reference"]},
            {"entity_id": "light.kitchen", "roles": ["trigger"]}]
        assert by[("script", "caps")] == [{"entity_id": "light.kitchen", "roles": ["sequence"]}]
        assert by[("scene", "s1")] == [{"entity_id": "light.kitchen", "roles": ["member"]}]
        assert body["unreferenced"] == []
        # A typed holder vouches for the ID it names, in whatever case it is written.
        assert "light.gone" in _dangling(body)

    async def test_describe_entity_and_the_preview_read_capitals(self, hass, rel_env):
        import custom_components.phoenix_mcp.tools.discovery as disc

        content, outcome, _ = await _call("describe_entity", {"entity_id": "LIGHT.KITCHEN"}, _access_key(), hass)
        body = _json(content)
        assert outcome == "allowed" and body["entity_id"] == "light.kitchen" and body["domain"] == "light"
        assert {(r["kind"], r["id"]) for r in body["referenced_by"]} >= {("automation", "auto1"), ("scene", "s1")}
        preview = await disc._registry_relationships_preview(hass, ["LIGHT.KITCHEN"])
        assert {(c["kind"], c["id"]) for c in preview["consumers"]} >= {("automation", "auto1"), ("scene", "s1")}

    async def test_a_key_naming_an_entity_is_a_use(self, hass, keyed):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.kitchen"}, keyed, hass)
        body = _json(content)
        by = {(c["kind"], c["id"]): c for c in body["consumers"]}
        assert by[("config_entry", "bridge")]["entities"] == [{"entity_id": "light.kitchen", "roles": ["homekit"]}]
        dashboard = by[("dashboard", "home")]
        assert dashboard["entities"] == [{"entity_id": "light.kitchen", "roles": ["card"]}]
        # No patch_dashboard path replaces a key, so a key hit gives none.
        assert "paths" not in dashboard
        assert body["unreferenced"] == []

    async def test_capitals_in_an_untyped_holder_are_a_use(self, hass, keyed):
        content, _, _ = await _call("get_relationships", {"entity_id": "light.bedroom"}, keyed, hass)
        body = _json(content)
        by = {(c["kind"], c["id"]): c for c in body["consumers"]}
        assert by[("config_entry", "bridge")]["entities"] == [{"entity_id": "light.bedroom", "roles": ["homekit"]}]
        assert by[("dashboard", "home")]["paths"] == [["views", 0, "cards", 1, "content"]]

    async def test_a_key_or_capitals_never_make_a_dangling_reference(self, hass, keyed):
        hass.services.async_register("media", "noop", lambda call: None)
        content, _, _ = await _call("get_relationships", {"scope": {"kind": "home", "id": "all"}}, keyed, hass)
        dead = _dangling(_json(content))
        assert "light.missing" not in dead and "light.gone" not in dead and "media.player" not in dead

    async def test_a_scene_member_key_counts_once(self, hass, rel_env):
        content, _, _ = await _call("describe_entity", {"entity_id": "light.kitchen"}, _access_key(), hass)
        scenes = [r for r in _json(content)["referenced_by"] if r["kind"] == "scene"]
        assert scenes == [{"kind": "scene", "id": "s1", "name": "Evening", "roles": ["member"]}]
