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
