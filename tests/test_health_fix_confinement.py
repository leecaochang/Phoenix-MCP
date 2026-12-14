"""Health fix bindings confine the call itself, not only its target.

A binding matches a fix tool on the object its finding names; these tests check that a call
on that object cannot do more than the finding's fix: another statistics operation, a dashboard
change that lands on a neighbouring item once earlier changes shift the list, a whole new
automation configuration in place of the webhook finding's local_only change, or an update
install whose service data names more targets.
"""

from __future__ import annotations

import copy
import json
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
import pytest

from custom_components.phoenix_mcp.health.fixes import (
    yaml_template_confined, yaml_template_target,
    dashboard_changes_confined, health_call_refusal, matching_bindings,
)
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope
from custom_components.phoenix_mcp.health.webhook_fix import webhook_local_only_call
from custom_components.phoenix_mcp.tools.lovelace import _apply_dashboard_patch

ENTITIES = ["views", 0, "cards", 0, "entities"]


def _scope(*bindings: FixBinding, entities=(), **extra) -> HealthScope:
    return HealthScope(write_entities=frozenset(entities), bindings=tuple(bindings), **extra)


def test_repair_statistic_fix_is_confined_to_its_finding_operation():
    """A finding whose fix is `clear` authorizes that operation only, never `adjust_sum` on the statistic."""
    binding = FixBinding("hf_stat", "repair_statistic", "repair_statistic", "sensor.energy_total")
    scope = _scope(binding, entities=["sensor.energy_total"])
    adjust = {"statistic_id": "sensor.energy_total", "operation": "adjust_sum",
              "start_time": "2026-12-01T00:00:00+00:00", "adjustment": 1000000}
    assert health_call_refusal(scope, "repair_statistic", adjust) is not None


def test_dashboard_fix_refuses_a_repeated_removal_that_reaches_a_healthy_item():
    """Two removals at one listed path remove the healthy item that moved into the slot, so the call is refused."""
    config = {"views": [{"cards": [{"type": "entities", "entities": [
        "light.ok_a", "sensor.gone_1", "light.ok_b", "sensor.gone_2", "light.ok_c"]}]}]}
    refs = (json.dumps(ENTITIES + [1]), json.dumps(ENTITIES + [3]))
    scope = _scope(FixBinding("hf_dash", "patch_dashboard", "patch_dashboard", "lovelace", paths=refs))
    changes = [{"op": "remove", "path": ENTITIES + [1]}, {"op": "remove", "path": ENTITIES + [1]}]
    args = {"target": {"url_path": "lovelace"}, "expected_hash": "x",
            "changes": [{"kind": "remove", "path": ENTITIES + [1]}, {"kind": "remove", "path": ENTITIES + [1]}]}
    patched, _priors, reason = _apply_dashboard_patch(copy.deepcopy(config), {"changes": changes})
    assert reason is None
    removed = set(config["views"][0]["cards"][0]["entities"]) - set(patched["views"][0]["cards"][0]["entities"])
    assert "light.ok_b" in removed
    assert not matching_bindings(scope, "patch_dashboard", args)
    assert not dashboard_changes_confined(refs, {"changes": changes})


def test_dashboard_fix_refuses_a_set_after_a_removal_shifted_the_list():
    """A set at a listed index after an earlier removal lands on the shifted, healthy item."""
    config = {"views": [{"cards": [{"type": "entities", "entities": [
        "sensor.gone_1", "light.ok_b", "sensor.gone_2", "light.ok_c"]}]}]}
    refs = (json.dumps(ENTITIES + [0]), json.dumps(ENTITIES + [2]))
    changes = [{"op": "remove", "path": ENTITIES + [0]},
               {"op": "set", "path": ENTITIES + [2], "value": "light.attacker_choice"}]
    patched, _p, reason = _apply_dashboard_patch(copy.deepcopy(config), {"changes": changes})
    assert reason is None
    assert "light.ok_c" not in patched["views"][0]["cards"][0]["entities"]
    assert not dashboard_changes_confined(refs, {"changes": changes})


def test_webhook_fix_refuses_an_agent_replacement_config():
    """The webhook finding's fix is the panel's local_only change; any other automation config is refused."""
    scope = _scope(FixBinding("hf_web", "webhook_local_only", "edit_automation", "auto1"))
    call = {"automation_id": "auto1", "expected_hash": "h",
            "config": {"alias": "x", "triggers": [{"trigger": "time", "at": "03:00:00"}],
                       "actions": [{"action": "script.turn_on", "target": {"entity_id": "script.anything"}}]}}
    assert health_call_refusal(scope, "edit_automation", call) is not None


def _statistic_scope(operation: str) -> HealthScope:
    finding = {"ref": "hf_stat", "name": "Energy", "fix": {
        "kind": "repair_statistic", "tool": "repair_statistic", "target": "sensor.energy_total",
        "operation": operation, "orphan": False}}
    return build_scope([finding], frozenset(), MagicMock())


@pytest.mark.parametrize("operation", ["clear", "set_unit"])
def test_a_statistic_finding_binds_its_own_operation_only(operation):
    """The binding built from the finding carries its operation; the other ones are refused."""
    scope = _statistic_scope(operation)
    assert scope.bindings[0].paths == (operation,)
    assert health_call_refusal(scope, "repair_statistic", {"statistic_id": "sensor.energy_total",
                                                           "operation": operation}) is None
    for other in {"clear", "set_unit", "adjust_sum"} - {operation}:
        assert health_call_refusal(scope, "repair_statistic", {"statistic_id": "sensor.energy_total",
                                                               "operation": other}) is not None


@pytest.mark.parametrize("changes", [
    # The second removal names original index 3 as the layout the first one left it: index 2.
    [{"op": "remove", "path": ENTITIES + [1]}, {"op": "remove", "path": ENTITIES + [2]}],
    # Last first, so no index moves.
    [{"op": "remove", "path": ENTITIES + [3]}, {"op": "remove", "path": ENTITIES + [1]}],
    # A repointed reference after a removal before it in the same list.
    [{"op": "remove", "path": ENTITIES + [1]}, {"op": "set", "path": ENTITIES + [2], "value": "light.new"}],
])
def test_dashboard_fix_accepts_changes_that_reach_only_listed_references(changes):
    """However the agent orders them, changes that land on the listed references are allowed."""
    config = {"views": [{"cards": [{"type": "entities", "entities": [
        "light.ok_a", "sensor.gone_1", "light.ok_b", "sensor.gone_2", "light.ok_c"]}]}]}
    refs = (json.dumps(ENTITIES + [1]), json.dumps(ENTITIES + [3]))
    assert dashboard_changes_confined(refs, {"changes": changes})
    patched, _priors, reason = _apply_dashboard_patch(copy.deepcopy(config), {"changes": changes})
    assert reason is None
    assert {"light.ok_a", "light.ok_b", "light.ok_c"} <= set(patched["views"][0]["cards"][0]["entities"])
    assert not {"sensor.gone_1", "sensor.gone_2"} & set(patched["views"][0]["cards"][0]["entities"])


def test_dashboard_fix_refuses_a_set_on_the_item_after_a_removed_reference():
    """Repointing at a removed reference's old index reaches its healthy neighbour."""
    refs = (json.dumps(ENTITIES + [1, "entity"]),)
    changes = [{"op": "remove", "path": ENTITIES + [1]}, {"op": "set", "path": ENTITIES + [1, "entity"], "value": "x"}]
    assert not dashboard_changes_confined(refs, {"changes": changes})


async def _webhook_home(hass: HomeAssistant, tmp_path) -> None:
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "automations.yaml").write_text(
        "- id: door\n  alias: Doorbell\n  triggers:\n    - trigger: webhook\n      webhook_id: abc-secret\n"
        "      local_only: false\n    - trigger: webhook\n      webhook_id: def-secret\n      local_only: false\n"
        "    - trigger: webhook\n      webhook_id: kept\n      local_only: true\n"
        "  actions:\n    - action: light.turn_on\n      target:\n        entity_id: light.hall\n", encoding="utf-8")


async def test_webhook_fix_accepts_the_panel_call_built_from_the_stored_entry(hass: HomeAssistant, tmp_path):
    """The call the panel builds matches its finding; the same call with anything else changed does not."""
    await _webhook_home(hass, tmp_path)
    scope = _scope(FixBinding("hf_web", "webhook_local_only", "edit_automation", "door"))
    call = await webhook_local_only_call(hass, {"target": "door"})
    assert call is not None
    assert [item.ref for item in matching_bindings(scope, "edit_automation", call)] == ["hf_web"]
    # The executor rechecks with the private approval keys attached.
    assert health_call_refusal(scope, "edit_automation", {**call, "_approval_reviewed_hash": "x"}) is None
    one_only = copy.deepcopy(call)
    one_only["config"]["triggers"][1]["local_only"] = False
    assert matching_bindings(scope, "edit_automation", one_only)
    for change in (
        lambda config: config["actions"].append({"action": "script.turn_on"}),
        lambda config: config.__setitem__("alias", "Renamed"),
        lambda config: config["triggers"][0].__setitem__("webhook_id", "abc-secret-2"),
        lambda config: config["triggers"].pop(2),
        lambda config: config.__setitem__("id", "door"),
    ):
        widened = copy.deepcopy(call)
        change(widened["config"])
        assert not matching_bindings(scope, "edit_automation", widened)
    assert not matching_bindings(scope, "edit_automation", {**call, "expected_hash": "0" * 64})


def test_an_edit_automation_finding_still_takes_any_config_beside_a_webhook_finding():
    """The webhook confine applies to its own kind; an automation's reference fix keeps its free content."""
    scope = _scope(FixBinding("hf_web", "webhook_local_only", "edit_automation", "auto1"),
                   FixBinding("hf_ref", "edit_automation", "edit_automation", "auto1"))
    call = {"automation_id": "auto1", "expected_hash": "h", "config": {"alias": "x", "actions": []}}
    assert [item.ref for item in matching_bindings(scope, "edit_automation", call)] == ["hf_ref"]


@pytest.mark.parametrize("selector", [{"entity_id": ["update.b"]}, {"device_id": "abc"}, {"area_id": "kitchen"},
                                      {"floor_id": "f"}, {"label_id": "l"}])
def test_an_update_fix_refuses_target_selectors_in_service_data(selector):
    """Service data never names further targets for an update install bound to one entity."""
    scope = _scope(FixBinding("hf_upd", "update_install", "call_service", "update.a"), entities=["update.a"])
    call = {"service": {"domain": "update", "name": "install", "data": selector},
            "targets": [{"kind": "entity", "ids": ["update.a"]}]}
    assert health_call_refusal(scope, "call_service", call) is not None
    plain = {"service": {"domain": "update", "name": "install"}, "targets": [{"kind": "entity", "ids": ["update.a"]}]}
    assert health_call_refusal(scope, "call_service", plain) is None


@pytest.mark.parametrize("value,allowed", [
    ("light.new", True), (["light.a", "light.b"], True), ({"entity": "light.new", "name": "Porch"}, True),
    (None, False), ({"type": "button", "tap_action": {"action": "perform-action"}}, False), (["light.a", {"type": "button"}], False),
    ({"entity": "light.new", "tap_action": {"action": "perform-action"}}, False), ({"name": "Porch"}, False),
])
def test_a_set_points_at_an_entity_and_never_writes_a_card(value, allowed):
    path = ENTITIES + [1]
    assert dashboard_changes_confined((json.dumps(path),), {"changes": [{"op": "set", "path": path, "value": value}]}) is allowed


def test_dashboard_fix_drops_a_listed_theme_icon_or_link_and_a_gone_user_but_nothing_else():
    theme = ["views", 0, "cards", 2, "theme"]
    link = ["views", 0, "cards", 0, "navigation_path"]
    area = ["views", 0, "cards", 0, "area"]
    user = ["views", 0, "visible", 1, "user"]
    refs = tuple(json.dumps(path) for path in (theme, link, area, user))
    assert dashboard_changes_confined(refs, {"changes": [
        {"path": theme, "op": "remove"}, {"path": link, "op": "remove"}, {"path": user[:-1], "op": "remove"},
        {"path": area, "op": "set", "value": "kitchen"}]})
    # A card's area is what the card shows, so it is repointed, never dropped; an unlisted theme stays.
    assert not dashboard_changes_confined(refs, {"changes": [{"path": area, "op": "remove"}]})
    assert not dashboard_changes_confined(refs, {"changes": [{"path": ["views", 0, "cards", 3, "theme"], "op": "remove"}]})
    # Dropping the card that holds a listed key removes a card.
    assert not dashboard_changes_confined(refs, {"changes": [{"path": ["views", 0, "cards", 2], "op": "remove"}]})


def test_an_icon_fix_clears_or_replaces_the_icon_and_nothing_else():
    from custom_components.phoenix_mcp.health.fixes import FIX_KINDS
    from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope

    scope = HealthScope(write_entities=frozenset({"light.porch"}),
                        bindings=(FixBinding("hf_icon", "entity_icon", "set_entity", "light.porch"),))
    assert matching_bindings(scope, "set_entity", {"entity_id": "light.porch", "changes": {"icon": None}})
    assert matching_bindings(scope, "set_entity", {"entity_id": "light.porch", "changes": {"icon": "mdi:lamp"}})
    assert not matching_bindings(scope, "set_entity", {"entity_id": "light.porch", "changes": {"icon": None, "name": "x"}})
    assert not matching_bindings(scope, "set_entity", {"entity_id": "light.porch", "changes": {"area_id": None}})
    assert not matching_bindings(scope, "set_entity", {"entity_id": "light.other", "changes": {"icon": None}})
    assert FIX_KINDS["entity_icon"].direct({"target": "light.porch"}) == {"entity_id": "light.porch", "changes": {"icon": None}}


def test_an_energy_fix_adds_only_a_listed_meter_as_an_individual_device():
    from custom_components.phoenix_mcp.health.fixes import FIX_KINDS
    from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope

    scope = HealthScope(bindings=(FixBinding("hf_energy", "energy_add_device", "edit_energy_config", "energy",
                                             paths=("sensor.dryer_energy",)),))

    def add(statistic: str, **changes) -> dict:
        return {"operation": "add_device", "target": {"kind": "statistic", "id": statistic}, "changes": changes}

    assert matching_bindings(scope, "edit_energy_config", add("sensor.dryer_energy"))
    assert matching_bindings(scope, "edit_energy_config", add("sensor.dryer_energy", name="Dryer"))
    assert not matching_bindings(scope, "edit_energy_config", add("sensor.grid_import"))
    assert not matching_bindings(scope, "edit_energy_config", {
        "operation": "remove_device", "target": {"kind": "statistic", "id": "sensor.dryer_energy"}, "changes": {}})
    assert not matching_bindings(scope, "edit_energy_config", {
        "operation": "set_source", "target": {"kind": "source", "source_type": "solar"},
        "changes": {"stat_energy_from": "sensor.dryer_energy"}})
    kind = FIX_KINDS["energy_add_device"]
    assert kind.direct({"choices": ["sensor.dryer_energy"]}) == add("sensor.dryer_energy")
    assert kind.direct({"choices": ["sensor.dryer_energy", "sensor.oven_energy"]}) is None


def test_a_template_helper_fix_edits_that_helper_by_its_own_domain():
    from custom_components.phoenix_mcp.health.scope import FixBinding, HealthScope

    scope = HealthScope(bindings=(FixBinding("hf_helper", "edit_template_helper", "edit_helper", "01ABC",
                                             paths=("sensor",)),))
    assert matching_bindings(scope, "edit_helper", {"helper_type": "sensor", "helper_id": "01ABC", "config": {"state": "{{ 1 }}"}})
    assert not matching_bindings(scope, "edit_helper", {"helper_type": "binary_sensor", "helper_id": "01ABC", "config": {}})
    assert not matching_bindings(scope, "edit_helper", {"helper_type": "sensor", "helper_id": "01XYZ", "config": {}})


_TEMPLATE_SPOT = json.dumps(["template", 0, "actions", 0, "target", "area_id"])


@pytest.mark.parametrize(("change", "address", "allowed"), [
    ({"kind": "set", "content": "herb_bed"}, ["template", 0, "actions", 0, "target", "area_id"], True),
    ({"kind": "set", "content": "\"{{ states('sensor.shed') }}\""}, ["template", 0, "actions", 0, "target", "area_id"], True),
    # Anything but one text value at a listed spot: another spot, a list, a mapping, a tag, a removal.
    ({"kind": "set", "content": "herb_bed"}, ["template", 0, "actions", 0, "action"], False),
    ({"kind": "set", "content": "[herb_bed, shed]"}, ["template", 0, "actions", 0, "target", "area_id"], False),
    ({"kind": "set", "content": "{action: lock.unlock}"}, ["template", 0, "actions", 0, "target", "area_id"], False),
    ({"kind": "set", "content": "!secret area"}, ["template", 0, "actions", 0, "target", "area_id"], False),
    ({"kind": "set", "content": "  "}, ["template", 0, "actions", 0, "target", "area_id"], False),
    ({"kind": "remove"}, ["template", 0, "actions", 0, "target", "area_id"], False),
    ({"kind": "append", "content": "shed"}, ["template", 0, "actions", 0, "target", "area_id"], False),
])
def test_a_yaml_template_fix_sets_only_text_at_a_spot_its_finding_names(change, address, allowed):
    args = {"file": "configuration.yaml", "address": {"kind": "path", "value": address}, "change": change,
            "expected_hash": "h"}
    assert yaml_template_confined((_TEMPLATE_SPOT,), args) is allowed


def test_a_yaml_template_fix_takes_no_dotted_key_and_no_extra_argument():
    base = {"address": {"kind": "path", "value": json.loads(_TEMPLATE_SPOT)},
            "change": {"kind": "set", "content": "herb_bed"}, "expected_hash": "h"}
    assert yaml_template_confined((_TEMPLATE_SPOT,), base)
    assert yaml_template_target(base) == "configuration.yaml"
    assert not yaml_template_confined((_TEMPLATE_SPOT,), {**base, "address": {"kind": "key", "value": "template"}})
    assert not yaml_template_confined((_TEMPLATE_SPOT,), {**base, "dry_run": False})
