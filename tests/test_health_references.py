"""Broken references in a Health scan: one finding per holder, ranked, and fixable only within itself.

The section reads get_relationships' whole-home dangling list as the grant. These tests feed it
that body and check the ranking, the fixes it names and what each fix may change: a dashboard
fix sets or drops only the listed references, and a scene fix reaches only that scene's members.
"""

from __future__ import annotations

import json
import os
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
import yaml

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.fixes import dashboard_changes_confined, matching_bindings
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings

CARD = ["views", 0, "cards", 2, "entity"]
LIST_ITEM = ["views", 0, "cards", 3, "entities", 1, "entity"]


def _holder(kind: str, ident: str, name: str, **extra) -> dict:
    return {"kind": kind, "id": ident, "name": name, **extra}


def _write(hass: HomeAssistant, name: str, data) -> None:
    with open(os.path.join(hass.config.config_dir, name), "w", encoding="utf-8") as handle:
        yaml.safe_dump(data, handle)


async def _scan(hass: HomeAssistant, body: dict, prohibited: frozenset[str] = frozenset()) -> dict:
    async def call(name: str, arguments: dict) -> dict:
        assert (name, arguments) == ("get_relationships", {"scope": {"kind": "home", "id": "all"}})
        return body

    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, utcnow())
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return {finding.name: finding for finding in await sections.references(ctx, call)}


async def test_each_holder_is_one_finding_ranked_by_what_it_breaks(hass: HomeAssistant):
    """A running automation is High; a switched-off one is left out; dashboards are Low."""
    _write(hass, "automations.yaml", [{"id": "a1", "alias": "Morning", "trigger": [], "action": []},
                                      {"id": "a2", "alias": "Holiday", "trigger": [], "action": []}])
    _write(hass, "scripts.yaml", {"greet": {"alias": "Greet", "sequence": []}})
    _write(hass, "scenes.yaml", [{"id": "s1", "name": "Evening", "entities": {"light.kitchen": "on", "light.porch_old": "on"}},
                                 {"id": "s2", "name": "Away", "entities": {"lock.front": "locked", "light.porch_old": "off"}}])
    hass.states.async_set("automation.morning", "on", {"id": "a1", "friendly_name": "Morning"})
    hass.states.async_set("automation.holiday", "off", {"id": "a2", "friendly_name": "Holiday"})
    hass.states.async_set("script.greet", "off", {"friendly_name": "Greet"})
    hass.states.async_set("scene.evening", "scening", {"id": "s1"})
    hass.states.async_set("scene.away", "scening", {"id": "s2"})
    hass.states.async_set("lock.front", "locked")
    hass.states.async_set("light.kitchen", "on")
    hass.states.async_set("light.porch", "off")
    body = {"dangling_references": [
        {"entity_id": "light.porch_old", "referenced_by": [
            _holder("automation", "a1", "Morning"), _holder("automation", "a2", "Holiday"),
            _holder("script", "greet", "Greet"), _holder("scene", "s1", "Evening"), _holder("scene", "s2", "Away"),
            _holder("dashboard", "lovelace", "Home", paths=[CARD], path_count=1),
            _holder("group", "downstairs", "Downstairs"),
        ]},
        {"entity_id": "sensor.gone", "referenced_by": [
            _holder("dashboard", "phone", "Phone", paths=[LIST_ITEM], path_count=1, custom_card_paths=1),
            _holder("automation", "", "Packaged one"),
        ]},
    ]}
    found = await _scan(hass, body)
    assert "Holiday" not in found
    assert {name: (f.severity, f.problem) for name, f in found.items()} == {
        "Morning": ("high", "references_broken"), "Greet": ("medium", "references_broken"),
        "Evening": ("medium", "references_broken"), "Away": ("medium", "references_broken"),
        "Home": ("low", "references_broken"),
        "Downstairs": ("medium", "references_broken"), "Phone": ("low", "references_possibly_broken"),
        "Packaged one": ("medium", "references_broken"),
    }
    assert found["Morning"].fix == {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"}
    assert found["Morning"].evidence == {"missing_entities": ["light.porch_old"], "replacements": [
        {"missing": "light.porch_old", "likely": ["light.porch"], "less_likely": []}]}
    assert found["Greet"].fix["target"] == "greet"
    assert found["Evening"].fix == {"kind": "edit_scene", "tool": "edit_scene", "target": "s1",
                                    "entities": ["light.kitchen", "light.porch_old"]}
    # A scene that drives a lock needs physical control, which the grant never holds.
    assert (found["Away"].fix, found["Away"].manual) == (None, "open_in_ha")
    assert found["Home"].fix == {"kind": "patch_dashboard", "tool": "patch_dashboard", "target": "lovelace",
                                 "paths": [json.dumps(CARD)]}
    assert found["Home"].evidence["card_paths"] == ["views[0].cards[2].entity"]
    assert (found["Downstairs"].fix, found["Downstairs"].manual) == (None, "yaml_edit")
    assert (found["Packaged one"].fix, found["Packaged one"].manual) == (None, "yaml_edit")


async def test_a_holder_outside_the_editor_files_is_manual_and_a_prohibited_one_is_hidden(hass: HomeAssistant):
    _write(hass, "automations.yaml", [])
    hass.states.async_set("automation.packaged", "on", {"id": "p1"})
    hass.states.async_set("automation.locked", "on", {"id": "p2"})
    body = {"dangling_references": [{"entity_id": "lock.gone", "referenced_by": [
        _holder("automation", "p1", "Packaged"), _holder("automation", "p2", "Locked")]}]}
    found = await _scan(hass, body, prohibited=frozenset({"automation.locked"}))
    assert (found["Packaged"].fix, found["Packaged"].manual, found["Packaged"].agent_hidden) == (None, "yaml_edit", False)
    assert found["Locked"].agent_hidden is True


def test_a_dashboard_fix_changes_only_the_listed_references():
    paths = (json.dumps(CARD), json.dumps(LIST_ITEM))

    def ok(*changes: dict) -> bool:
        normalized = [{"op" if key == "kind" else key: value for key, value in change.items()} for change in changes]
        return dashboard_changes_confined(paths, {"changes": normalized})

    assert ok({"path": CARD, "kind": "set", "value": "light.porch"})
    assert ok({"path": LIST_ITEM[:-1], "kind": "remove"})  # drops the entry that names the dead entity
    assert ok({"path": LIST_ITEM, "kind": "set", "value": "sensor.new"}, {"path": CARD, "kind": "set", "value": "x"})
    assert not ok({"path": CARD[:-1], "kind": "remove"})  # the card itself
    assert not ok({"path": ["views", 0], "kind": "remove"})
    assert not ok({"path": CARD, "kind": "remove"})  # a card without its entity breaks
    assert not ok({"path": ["views", 0, "cards", 4, "entity"], "kind": "set", "value": "x"})
    assert not ok({"path": ["views", 0, "cards"], "kind": "append", "value": {"type": "tile"}})
    assert not ok({"path": CARD, "kind": "set", "value": "x"}, {"path": ["views", 1, "title"], "kind": "set", "value": "y"})
    assert not dashboard_changes_confined((), {"changes": [{"path": CARD, "op": "set", "value": "x"}]})


def test_bindings_carry_the_dashboard_paths_and_the_scene_members():
    findings = [
        {"ref": "hf_dash", "name": "Home", "fix": {"kind": "patch_dashboard", "target": "lovelace", "paths": [json.dumps(CARD)]}},
        {"ref": "hf_scene", "name": "Evening", "fix": {"kind": "edit_scene", "target": "s1",
                                                       "entities": ["light.kitchen", "light.gone", "lock.front"]}},
    ]
    scope = build_scope(findings, frozenset({"lock.front"}), MagicMock())
    assert scope.write_entities == {"light.kitchen", "light.gone"}
    assert HealthScope.from_dict(scope.to_dict()) == scope
    dash = {"target": {"url_path": "lovelace"}, "changes": [{"path": CARD, "kind": "set", "value": "light.porch"}],
            "expected_hash": "0" * 16}
    assert [item.ref for item in matching_bindings(scope, "patch_dashboard", dash)] == ["hf_dash"]
    assert [item.ref for item in matching_bindings(
        scope, "patch_dashboard", {"changes": dash["changes"], "expected_hash": dash["expected_hash"]})] == ["hf_dash"]
    other = {**dash, "changes": [{"path": ["views", 0, "title"], "kind": "set", "value": "x"}]}
    assert matching_bindings(scope, "patch_dashboard", other) == ()
    assert matching_bindings(scope, "patch_dashboard", {**dash, "target": {"url_path": "phone"}}) == ()
    # The approval and its execution see the handler's normalized arguments.
    normalized = {"url_path": "lovelace", "changes": [{"path": CARD, "op": "set", "value": "light.porch"}]}
    assert [item.ref for item in matching_bindings(scope, "patch_dashboard", normalized)] == ["hf_dash"]
    assert matching_bindings(scope, "patch_dashboard", {**normalized, "changes": [{"path": CARD[:-1], "op": "remove"}]}) == ()
    assert [item.ref for item in matching_bindings(scope, "edit_scene", {"scene_id": "s1"})] == ["hf_scene"]
    assert matching_bindings(scope, "edit_scene", {"scene_id": "s2"}) == ()
    assert FixBinding("r", "k", "t", "x").paths == ()


def test_a_replacement_keeps_every_word_and_adds_only_a_radio_or_number():
    """The renamed device's main entity is likely; its other entities, and other domains, are less likely;
    an entity sharing none of the words is no match."""
    from custom_components.phoenix_mcp.health.sections import _replacements

    ids = ["switch.garden_pump_zb", "switch.garden_pump_zb_child_lock", "switch.office_ir_learn",
           "sensor.garden_pump_zb_current", "sensor.garden_pump_zb_power", "light.living_room",
           "light.porch", "light.porch_2", "switch.garden_pump_zb_2", "update.garden_pump_zb",
           "automation.garden_pump_on", "button.garden_pump_zb_identify", "light.garden_pump_zb_lamp"]
    pool = [(entity_id, entity_id.split(".")[0], entity_id.split(".")[1].split("_")) for entity_id in ids]
    assert _replacements(pool, "switch.garden_pump") == {
        "likely": ["switch.garden_pump_zb", "switch.garden_pump_zb_2"],
        "less_likely": ["light.garden_pump_zb_lamp", "switch.garden_pump_zb_child_lock"]}
    # A reading the new device does not have: nothing likely; the device's other readings less likely, and
    # never its update, button or automation.
    assert _replacements(pool, "sensor.garden_pump_trigger_source") == {"likely": [], "less_likely": [
        "sensor.garden_pump_zb_current", "sensor.garden_pump_zb_power"]}
    assert _replacements(pool, "light.livingroom")["likely"] == ["light.living_room"]
    assert _replacements(pool, "light.porch_old")["likely"] == ["light.porch", "light.porch_2"]
    assert _replacements(pool, "switch.office_learn")["likely"] == []


def test_a_card_path_reads_as_its_view_section_card_and_row():
    from custom_components.phoenix_mcp.health.dashboard_checks import card_location as _card_location

    config = {"views": [
        {"title": "Garden", "path": "garden", "sections": [{"cards": [
            {"type": "heading", "heading": "Pests"}, {"type": "tile"},
            {"type": "entities", "title": "Pump", "entities": ["a", {"entity": "b"}]}]}]},
        {"cards": [{"type": "vertical-stack", "cards": [{"type": "glance", "title": "Inner"}]}]},
    ]}
    assert _card_location(config, "home", ["views", 0, "sections", 0, "cards", 2, "entities", 1, "entity"]) == {
        "view": "Garden", "view_index": 0, "view_url": "/home/garden", "section_index": 0, "section": "Pests",
        "card_index": 2, "card_type": "entities", "card": "Pump", "row": 2}
    # A view without a path is addressed by its index; a stack is the card a reader sees.
    assert _card_location(config, "home", ["views", 1, "cards", 0, "cards", 0, "entity"]) == {
        "view": None, "view_index": 1, "view_url": "/home/1", "card_index": 0, "card_type": "vertical-stack", "card": None}
    assert _card_location(None, "home", ["views", 0]) is None
    assert _card_location(config, "home", ["views", 9, "cards", 0]) is None



async def test_a_hand_written_automation_gets_the_manual_step_not_an_edit_it_cannot_make(hass: HomeAssistant):
    """Only what the grant could change gets the edit fix; the edit tools refuse a hand-written file here."""
    with open(os.path.join(hass.config.config_dir, "configuration.yaml"), "w", encoding="utf-8") as handle:
        handle.write("automation: !include automations.yaml\nautomation manual: !include_dir_list manual\n")
    _write(hass, "automations.yaml", [{"id": "a1", "alias": "Morning", "trigger": [], "action": []}])
    os.makedirs(os.path.join(hass.config.config_dir, "manual"), exist_ok=True)
    _write(hass, "manual/evening.yaml", {"id": "a3", "alias": "Evening", "trigger": [], "action": []})
    hass.states.async_set("automation.morning", "on", {"id": "a1", "friendly_name": "Morning"})
    hass.states.async_set("automation.evening", "on", {"id": "a3", "friendly_name": "Evening"})
    body = {"dangling_references": [{"entity_id": "light.gone", "referenced_by": [
        _holder("automation", "a1", "Morning"), _holder("automation", "a3", "Evening")]}]}
    found = await _scan(hass, body)
    assert found["Morning"].fix == {"kind": "edit_automation", "tool": "edit_automation", "target": "a1"}
    assert (found["Evening"].fix, found["Evening"].manual) == (None, "yaml_edit")


async def test_a_missing_entity_says_when_home_assistant_removed_it(hass: HomeAssistant):
    """Home Assistant keeps a record of a deleted registry entry with when it went; one it never registered has none."""
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    registry.async_get_or_create("light", "zha", "laundry", suggested_object_id="laundry_zb")
    registry.async_remove("light.laundry_zb")
    _write(hass, "automations.yaml", [{"id": "a1", "alias": "Sunset", "trigger": [], "action": []}])
    hass.states.async_set("automation.sunset", "on", {"id": "a1", "friendly_name": "Sunset"})
    body = {"dangling_references": [
        {"entity_id": "light.laundry_zb", "referenced_by": [_holder("automation", "a1", "Sunset")]},
        {"entity_id": "light.never_registered", "referenced_by": [_holder("automation", "a1", "Sunset")]},
    ]}
    found = await _scan(hass, body)
    removed = found["Sunset"].evidence["removed"]
    assert set(removed) == {"light.laundry_zb"}
    assert removed["light.laundry_zb"] == registry.deleted_entities[("light", "zha", "laundry")].modified_at.isoformat()
