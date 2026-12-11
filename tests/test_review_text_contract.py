"""Every sentence Phoenix writes for an approval's Review page carries its catalog key.

Review shows why a change needs approval, its warnings and notes, and what was not searched. The
record keeps the English for logs and agents; the panel translates the key stored beside it, so a
sentence written without one reads in English in every language. The scan below reads the shipped
source, because no test run builds every preview; the rest runs the helper that stores both.
"""

from __future__ import annotations

import ast
import copy
import json
import pathlib
import string
from types import SimpleNamespace
from unittest.mock import create_autospec

from homeassistant.helpers import entity_registry as er
import pytest

from custom_components.phoenix_mcp.catalog_templates import REVIEW_TEMPLATES
from custom_components.phoenix_mcp.catalog_text import ReviewText, review_fields, review_text
from custom_components.phoenix_mcp import rules_gate, service_targets
from custom_components.phoenix_mcp.tools import (
    dashboard_resources, discovery, helper, integrations, locations, radio, registry, statistics_repair,
)
from custom_components.phoenix_mcp.ws_dispatch import WsDispatchError
from tests.runtime_fixtures import make_mcp_access_key, make_mcp_data

PACKAGE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "phoenix_mcp"
PANEL = json.loads((PACKAGE / "catalogs" / "en.json").read_text(encoding="utf-8"))["panel"]
SENTENCES = {"approval_reason", "warning", "warnings", "note", "reason"}
# Functions whose plain sentence no approval shows: an agent's own answer, the reason a service preview
# stores beside each blocked entity, where Review names the guardrail instead, and the log's copy of a request.
EXEMPT = {
    "conversation_log.py": {"approval"},
    "rules_gate.py": {"build_rules_service_diff"},
    "tools/discovery.py": {"_rules_preview"},
    "tools/helper.py": {"_helper_rule_preview"},
    "tools/integrations.py": {"_config_entry_rule_preview"},
    "tools/registry.py": {"_device_rule_preview"},
}
# Phoenix MCP Pro's templates live here too, so the Marketplace build carries them without a caller.
PRO_KEYS = {key for key in REVIEW_TEMPLATES if key.startswith(("reviewed.", "esphome.archive", "esphome.create", "esphome.rename."))}


def _builds_review(function: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Whether a function makes an approval's preview, or a part of one."""
    if function.name.startswith("_build_diff") or function.name.endswith(("_preview", "_diff", "_review", "_approval_reason")):
        return True
    return any(isinstance(node, ast.Dict) and any(isinstance(key, ast.Constant) and key.value == "preview" for key in node.keys)
               for node in ast.walk(function))


def _written(node: ast.AST) -> set[str]:
    """The sentence fields a node writes by name, as a dictionary key or an item assignment."""
    if isinstance(node, ast.Dict):
        return {key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)} & SENTENCES
    if isinstance(node, ast.Assign):
        return {target.slice.value for target in node.targets
                if isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant)
                and isinstance(target.slice.value, str)} & SENTENCES
    return set()


def _plain_writers(source: str) -> set[str]:
    return {function.name for function in ast.walk(ast.parse(source))
            if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)) and _builds_review(function)
            and any(_written(node) for node in ast.walk(function))}


def test_every_review_sentence_is_stored_with_its_catalog_key():
    """review_fields writes the field and its key together, so a builder never names the field itself."""
    found = {}
    for path in sorted(PACKAGE.rglob("*.py")):
        relative = path.relative_to(PACKAGE).as_posix()
        if names := _plain_writers(path.read_text(encoding="utf-8")) - EXEMPT.get(relative, set()):
            found[relative] = names
    assert found == {}


@pytest.mark.parametrize(("body", "plain"), [
    ('return {"preview": {"warning": "Gone."}}', True),
    ('diff = {"preview": {}}\n    diff["preview"]["note"] = "Gone."\n    return diff', True),
    ('return {"preview": {**review_fields(warning=review_text("delete.helper"))}}', False),
    ('return {"warning": "An answer to the agent."}', False),
])
def test_the_scan_sees_a_sentence_written_without_its_key(body, plain):
    assert bool(_plain_writers(f"def build():\n    {body}\n")) is plain


def test_the_catalog_matches_the_templates():
    """Drift means a hand edit to en.json: regenerate with scripts/gen_diff_catalog.py."""
    assert PANEL["reviewText"] == dict(sorted(REVIEW_TEMPLATES.items()))


def test_every_template_is_named_by_the_code():
    named = {node.value for path in PACKAGE.rglob("*.py") if path.name != "catalog_templates.py"
             for node in ast.walk(ast.parse(path.read_text(encoding="utf-8")))
             if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert set(REVIEW_TEMPLATES) - named - PRO_KEYS == set()


@pytest.mark.parametrize("key", REVIEW_TEMPLATES)
def test_the_english_is_the_template_the_key_names(key):
    names = {name for _, name, _, _ in string.Formatter().parse(REVIEW_TEMPLATES[key]) if name}
    stored = review_fields(warning=review_text(key, **{name: f"<{name}>" for name in names}))
    assert stored["warning_key"] == f"reviewText.{key}"
    assert stored["warning"] == REVIEW_TEMPLATES[key].format(**{name: f"<{name}>" for name in names})
    assert stored.get("warning_params", {}) == {name: f"<{name}>" for name in names}


def test_a_parameter_may_be_a_catalog_label_or_a_list():
    label = ReviewText("Manage statistics", "caps.cap_statistics_write.label")
    assert review_fields(approval_reason=review_text("capability.confirm", capability=label)) == {
        "approval_reason": "This access key's Manage statistics capability is set to Confirm.",
        "approval_reason_key": "reviewText.capability.confirm",
        "approval_reason_params": {"capability": {"key": "caps.cap_statistics_write.label"}},
    }
    several = review_fields(reason=review_text("guardrail.confirm.entities", entities=["light.a", "light.b"]))
    assert several["reason"].endswith("light.a, light.b.") and several["reason_params"] == {"entities": ["light.a", "light.b"]}


def test_a_list_keeps_one_entry_for_each_sentence():
    """Text from Home Assistant has no key, so its place holds None and the English shows."""
    assert review_fields(warnings=[review_text("log.disk"), "From an integration."], note=None) == {
        "warnings": [REVIEW_TEMPLATES["log.disk"], "From an integration."],
        "warnings_key": [{"key": "reviewText.log.disk"}, None],
    }
    assert review_fields(warnings=["From an integration."]) == {"warnings": ["From an integration."]}
    assert review_fields(warnings=[]) == {"warnings": []}


def test_a_copied_sentence_keeps_its_key():
    copied = copy.deepcopy({"reason": review_text("unsearched.yaml", detail="scripts.yaml could not be read")})["reason"]
    assert isinstance(copied, ReviewText) and copied.entry() == {
        "key": "reviewText.unsearched.yaml", "params": {"detail": "scripts.yaml could not be read"}}
    assert json.dumps({"reason": copied}) == json.dumps({"reason": str(copied)})


async def test_what_a_search_for_uses_missed_is_said_with_its_key(hass, monkeypatch):
    """Each gap of the search behind a deletion's Review, with Home Assistant's dashboards and graph unreadable."""
    async def refused(*_args, **_kwargs):
        raise WsDispatchError("not loaded")

    monkeypatch.setattr(discovery, "async_ws_command", refused)
    er.async_get(hass).async_get_or_create("light", "demo", "1", suggested_object_id="lamp")
    preview = await discovery._registry_relationship_preview(hass, "light.lamp")
    assert {gap["reason_key"] for gap in preview["not_searched"]} == {
        "reviewText.unsearched.graphUnavailable", "reviewText.unsearched.dashboards", "reviewText.unsearched.template"}


@pytest.mark.parametrize("operation", ["update", "delete"])
def test_only_a_deletion_warns_that_a_location_loses_its_uses(operation):
    plan = locations.LocationPlan("area", operation, "hall", None, {"name": "Hall"}, {"name": "Hall"}, "binding", [])
    preview = locations._preview(plan)["preview"]
    assert preview.get("warning_key") == ("reviewText.delete.area" if operation == "delete" else None)


def test_a_helper_review_gives_each_guardrail_reason_once_with_its_key():
    """A reason from the catalog keeps its key through the helper's own summary of the guardrails."""
    from custom_components.phoenix_mcp.rules_gate import RegistryDecision

    reason = review_text("guardrail.confirm.entity", entity="input_boolean.a")
    context = helper._HelperRuleContext(
        action="delete", decision="confirm", fingerprint="f" * 64, warnings=(),
        decisions=(("input_boolean.a", RegistryDecision("confirm", "rule:confirm", "redacted", raw_reason=reason)),))
    assert helper._helper_rule_preview(context, admin=True)["entities"][0]["reason_key"] == "reviewText.guardrail.confirm.entity"
    agent = helper._helper_rule_preview(context)["entities"][0]
    assert agent["reason"] == "redacted" and "reason_key" not in agent


def _access_key(**caps):
    return make_mcp_access_key(**caps)[0]


@pytest.mark.parametrize(("cap", "label"), registry._CAP_PREVIEW_LABELS.items())
def test_a_registry_review_names_the_capability_by_its_label_key(cap, label):
    """The English label is the panel's own, and the guardrail is named instead when it asks."""
    key = _access_key()
    setattr(key, cap, "confirm")
    reason = registry._approval_reason(key, cap, None)
    assert reason["approval_reason"] == f"This access key's {label} capability is set to Confirm."
    assert reason["approval_reason_params"] == {"capability": {"key": f"caps.{cap}.label"}}
    assert PANEL["caps"][cap]["label"] == label
    held = registry._approval_reason(key, cap, SimpleNamespace(decision="confirm"))
    assert held["approval_reason_key"] == "reviewText.guardrail.confirm"


async def test_a_bulk_device_review_names_each_entity_on_confirm_once(hass):
    """One sentence a device, for the entities that ask, with none where only a warning is shown."""
    rows = [{"entity_id": entity_id, "decision": decision} for entity_id, decision in (
        ("light.a", "confirm"), ("light.b", "allow"), ("light.a", "confirm"), ("lock.c", "confirm"))]
    decisions = {
        "held": registry._DeviceRuleDecision("confirm", ["rename", "disable"], rows, [], "f", []),
        "warned": registry._DeviceRuleDecision("allow", ["rename"], [], ["W"], "f", [], ["W"]),
    }
    items = [{"device_id": device_id, "name": "N"} for device_id in decisions]
    held, warned = (await registry._build_diff_set_devices(items, _access_key(), hass, decisions))["preview"]["rules"]
    assert held["reason_key"] == "reviewText.guardrail.confirm.entities"
    assert held["reason_params"] == {"entities": ["light.a", "lock.c"]}
    assert warned["warnings"] == ["W"] and "reason" not in warned


@pytest.mark.parametrize(("preview", "decision_type"), [
    (registry._device_rule_preview, registry._DeviceRuleDecision),
    (integrations._config_entry_rule_preview, integrations._ConfigEntryActionDecision),
])
def test_only_the_review_of_a_guardrail_verdict_carries_keys(preview, decision_type):
    """The agent's refusal keeps its own redacted words and gets no catalog key."""
    reason = review_text("guardrail.confirm.entity", entity="light.a")
    row = {"entity_id": "light.a", "decision": "confirm", "reason": "redacted", "warnings": [],
           "admin_rule": None, "admin_reason": reason, "admin_warnings": []}
    decision = create_autospec(decision_type, instance=True, spec_set=False, decision="confirm", actions=["rename"],
                               entities=[row], warnings=[], admin_warnings=[review_text("log.disk")],
                               profile_fingerprint="f" * 64, fingerprint="f" * 64)
    shown, told = preview(decision, admin=True), preview(decision)
    assert shown["entities"][0]["reason_key"] == "reviewText.guardrail.confirm.entity"
    assert shown["warnings_key"] == [{"key": "reviewText.log.disk"}]
    assert told["entities"][0]["reason"] == "redacted" and "reason_key" not in told["entities"][0]
    assert told["warnings"] == [] and "warnings_key" not in told


@pytest.mark.parametrize(("kind", "key"), [
    ("module", "dashboard_resource.module"), ("js", "dashboard_resource.js"), ("css", None)])
def test_a_resource_review_translates_what_the_agent_reads_in_english(kind, key):
    """A duplicate is named in the agent's answer too, in its own words; Review has the catalog's key beside them."""
    duplicate = ReviewText("Resource 7 already loads the same file.", "reviewText.dashboard_resource.duplicate", {"resource": 7})
    plan = dashboard_resources.ResourcePlan(
        "create", "lovelace/resources/create", {}, "url", "/local/a.js", {}, None,
        {"url": "/local/a.js", "type": kind}, "binding", [duplicate])
    preview = dashboard_resources._preview(plan)["preview"]
    assert preview.get("warning_key") == (key and f"reviewText.{key}")
    assert preview["warnings"] == ["Resource 7 already loads the same file."]
    assert preview["warnings_key"] == [{"key": "reviewText.dashboard_resource.duplicate", "params": {"resource": 7}}]


@pytest.mark.parametrize(("operation", "field", "key"), [
    ("adjust_sum", "note", "statistic.sum"), ("set_unit", "warning", "statistic.unit"), ("clear", "warning", "delete.statistic")])
def test_a_statistics_repair_review_stores_its_sentence_with_its_key(operation, field, key):
    before = {"start": "s", "sum": 1, "unit_of_measurement": "kWh", "rows": 2}
    plan = statistics_repair.RepairPlan(
        "sensor.a", operation, statistics_repair.StatisticState(None, []), before,
        None if operation == "clear" else before, "binding", None)
    preview = statistics_repair._preview(plan, _access_key())["preview"]
    assert preview[f"{field}_key"] == f"reviewText.{key}"


@pytest.mark.parametrize(("rule", "agent", "review"), [
    (None, "entity_registry rename is allowed.", "guardrail.allowed"),
    ("allow", "entity_registry rename is allowed.", "guardrail.allowed"),
    ("confirm", "entity_registry rename on light.a needs approval under the owner's guardrails.", "guardrail.confirm.entity"),
])
async def test_a_guardrail_verdict_says_one_thing_to_the_agent_and_the_catalogs_to_review(hass, rule, agent, review):
    key, data = make_mcp_access_key(pass_through=True)[0], make_mcp_data()
    data.hass, hass.data["phoenix_mcp"] = hass, data
    hass.states.async_set("light.a", "on")
    if rule is not None:
        await data.rules.async_set(hass, "entities", "light.a", rule)
    decision = rules_gate.evaluate_registry_action(data, key, "light.a", action="rename")
    assert decision.reason == agent
    assert review_fields(reason=decision.admin_reason)["reason_key"] == f"reviewText.{review}"


def test_the_todo_removal_warning_is_the_catalogs_own(hass):
    """The panel shows this text for every removal, so the stored English must say the same."""
    stored = service_targets.todo_removal_review(hass, "todo", "remove_item", {"item": "Milk"}, ["todo.list"])
    assert stored["warning_key"] == "approvals.todoRemovalWarning"
    assert stored["warning"] == PANEL["approvals"]["todoRemovalWarning"]


def test_a_radio_scan_stores_its_warning_with_its_key():
    preview = radio._zwave_scan_diff({"a": "Lamp"})["preview"]
    assert (preview["warning"], preview["warning_key"]) == (REVIEW_TEMPLATES["zwave.scan"], "reviewText.zwave.scan")
