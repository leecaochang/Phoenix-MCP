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
    assert found["Morning"].evidence == {"missing_entities": ["light.porch_old"],
                                         "similar_entities": ["light.porch_old: light.porch"]}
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
    dash = {"target": {"url_path": "lovelace"}, "changes": [{"path": CARD, "kind": "set", "value": "light.porch"}]}
    assert [item.ref for item in matching_bindings(scope, "patch_dashboard", dash)] == ["hf_dash"]
    assert [item.ref for item in matching_bindings(scope, "patch_dashboard", {"changes": dash["changes"]})] == ["hf_dash"]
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
