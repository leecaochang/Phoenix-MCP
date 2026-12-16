"""Control paths: which automations drive each device, and the model's verdict on the shared ones.

The walk follows every way an automation can act on a device: the entity itself, an area, floor,
label or device target, a scene member, a script's own steps, a device action. Templates and
`all` are not devices. Only readable, enabled automations count, an entity needs two of them to
be a candidate, and only the chat model turns a candidate into a finding, naming automations
that really drive it. Without a model the section says so instead of guessing.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health import control
from custom_components.phoenix_mcp.health.context import Coverage


def _walker(scripts=None, scenes=None, scene_ids=None, expand=None):
    return control._Walker(scripts or {}, scenes or {}, scene_ids or {}, {"area_id:shed": "Garden Shed"},
                           expand or (lambda kind, ref: ["light.shed_light", "sensor.shed_temperature"] if ref == "shed" else []))


def test_steps_are_found_wherever_they_nest_but_never_inside_data():
    tree = [
        {"choose": [{"conditions": [{"condition": "state"}], "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.a"}}]}],
         "default": [{"action": "light.turn_off", "target": {"entity_id": "light.b"}}]},
        {"if": [{"condition": "sun"}], "then": [{"parallel": [{"service": "switch.turn_on", "entity_id": "switch.c"}]}]},
        {"action": "notify.notify", "data": {"message": "x", "nested": {"action": "light.turn_on"}}},
        {"device_id": "d1", "domain": "light", "type": "turn_off", "entity_id": "light.d"},
    ]
    assert [step.get("action") or step.get("service") or step["type"] for step in control._steps(tree)] == [
        "light.turn_on", "light.turn_off", "switch.turn_on", "notify.notify", "turn_off"]


def test_every_way_of_driving_a_device_is_followed_once_deep():
    scenes = {"quiet": {"name": "Garden Quiet", "entities": {"light.path": {"state": "off"}, "light.porch": "on"}}}
    scripts = {"water": {"alias": "Water", "sequence": [{"action": "switch.turn_on", "target": {"entity_id": "switch.pump"}},
                                                        {"action": "script.turn_on", "target": {"entity_id": "script.deeper"}}]}}
    walker = _walker(scripts, scenes, {"scene.garden_quiet": "quiet"})
    steps = control._steps([
        {"action": "light.turn_on", "target": {"entity_id": ["light.path", "all", "{{ 'light.' ~ x }}"]}},
        {"action": "homeassistant.turn_on", "target": {"area_id": "shed"}},
        {"action": "scene.turn_on", "target": {"entity_id": "scene.garden_quiet"}},
        {"action": "script.water"},
        {"device_id": "d1", "domain": "light", "type": "toggle", "entity_id": "light.desk"},
    ])
    assert walker.drivers(steps) == [
        ("light.path", "light.turn_on", ""),
        ("light.shed_light", "homeassistant.turn_on", "area Garden Shed"),
        ("sensor.shed_temperature", "homeassistant.turn_on", "area Garden Shed"),
        ("light.path", "scene sets off", "scene Garden Quiet"),
        ("light.porch", "scene sets on", "scene Garden Quiet"),
        ("switch.pump", "switch.turn_on", "script Water"),
        ("light.desk", "light.toggle", "device action"),
    ]


def _ctx(hass: HomeAssistant, unreadable=(), prohibited=frozenset()):
    covers: dict[str, Coverage] = {}
    skipped: set[str] = set()
    return SimpleNamespace(
        hass=hass, prohibited=prohibited, shared={}, entities=er.async_get(hass), now=utcnow(),
        readable=lambda entity_id: entity_id not in unreadable,
        excluded_entity=lambda entity_id: entity_id == "light.excluded",
        area_name=lambda entity_id: "Garden" if entity_id.startswith("light.") else None,
        cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
        skip_excluded=lambda ident: skipped.add(ident) or setattr(covers.setdefault("_excluded", Coverage()), "excluded", len(skipped)),
    )


async def test_only_devices_two_readable_enabled_automations_drive_are_candidates(hass: HomeAssistant):
    for entity_id, state, config_id in (("automation.one", "on", "a1"), ("automation.two", "on", "a2"),
                                        ("automation.off", "off", "a3"), ("automation.hidden", "on", "a4")):
        hass.states.async_set(entity_id, state, {"id": config_id, "friendly_name": entity_id.split(".")[1]})
    hass.states.async_set("light.path", "on", {"friendly_name": "Path Lights"})
    configs = {"automation": [
        {"id": "a1", "alias": "Path at Sunset", "triggers": [{"trigger": "sun", "event": "sunset"}],
         "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.path", "light.solo", "light.excluded", "light.secret"]}}]},
        {"id": "a2", "alias": "Quiet at Sunset", "triggers": [{"trigger": "sun", "event": "sunset"}],
         "conditions": [{"condition": "state", "entity_id": "input_boolean.guests", "state": "off"}],
         "actions": [{"action": "light.turn_off", "target": {"entity_id": ["light.path", "light.excluded", "light.secret"]}}]},
        {"id": "a3", "alias": "Switched off", "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.solo", "light.secret"]}}]},
        {"id": "a4", "alias": "Unreadable", "actions": [{"action": "light.turn_on", "target": {"entity_id": ["light.solo", "light.secret"]}}]},
        {"alias": "No id", "actions": [{"action": "light.turn_on", "target": {"entity_id": "light.solo"}}]},
    ], "script": {}, "scene": []}
    ctx = _ctx(hass, unreadable={"automation.hidden", "light.secret"})
    with patch.object(control, "_domain_entries", lambda _hass, domain: (configs[domain], [])):
        candidates = await control.control_map(ctx)
    assert [c["entity_id"] for c in candidates] == ["light.path"]
    path = candidates[0]
    assert (path["name"], path["area"]) == ("Path Lights", "Garden")
    assert [(row["by"], row["action"]) for row in path["drivers"]] == [("Path at Sunset", "light.turn_on"), ("Quiet at Sunset", "light.turn_off")]
    assert path["drivers"][0]["when"] == ["sun event sunset"]
    assert path["drivers"][1]["if"] == ["state entity_id input_boolean.guests state off"]
    assert ctx.covers["control"].checked == 2 and ctx.covers["_excluded"].excluded == 1


async def test_on_demand_scenes_and_scripts_count_but_only_beside_an_automation(hass: HomeAssistant):
    hass.states.async_set("automation.motion", "on", {"id": "m1", "friendly_name": "Motion Off"})
    hass.states.async_set("automation.evening", "on", {"id": "e1", "friendly_name": "Evening"})
    for entity_id, config_id, name in (("scene.movie", "movie", "Movie Night"), ("scene.quiet", "quiet", "Quiet"),
                                       ("scene.hidden", "hidden", "Hidden"), ("scene.lamp_only", "lamp", "Lamp Only")):
        hass.states.async_set(entity_id, "unknown", {"id": config_id, "friendly_name": name})
    for entity_id, name in (("script.party", "Party"), ("script.called", "Called")):
        hass.states.async_set(entity_id, "off", {"friendly_name": name})
    configs = {
        "automation": [
            {"id": "m1", "alias": "Motion Off", "triggers": [{"trigger": "state", "entity_id": "binary_sensor.motion", "to": "off"}],
             "actions": [{"action": "light.turn_off", "target": {"entity_id": "light.tv"}}]},
            {"id": "e1", "alias": "Evening", "actions": [{"action": "scene.turn_on", "target": {"entity_id": "scene.quiet"}},
                                                         {"action": "script.called"}]},
        ],
        "scene": [
            {"id": "movie", "name": "Movie Night", "entities": {"light.tv": {"state": "on", "brightness": 40}}},
            {"id": "quiet", "name": "Quiet", "entities": {"light.tv": "off"}},
            {"id": "hidden", "name": "Hidden", "entities": {"light.tv": "on"}},
            {"id": "lamp", "name": "Lamp Only", "entities": {"light.lamp": "on"}},
        ],
        "script": {
            "party": {"alias": "Party", "sequence": [{"action": "light.turn_on", "target": {"entity_id": ["light.tv", "light.lamp"]}}]},
            "called": {"alias": "Called", "sequence": [{"action": "light.turn_on", "target": {"entity_id": "light.tv"}}]},
        },
    }
    ctx = _ctx(hass, unreadable={"scene.hidden"})
    with patch.object(control, "_domain_entries", lambda _hass, domain: (configs[domain], [])):
        candidates = await control.control_map(ctx)
    assert [c["entity_id"] for c in candidates] == ["light.tv"]
    rows = [(row["by"], row["action"], row.get("via", ""), row["when"]) for row in candidates[0]["drivers"]]
    assert rows == [
        ("Motion Off", "light.turn_off", "", ["state entity_id binary_sensor.motion to off"]),
        ("Evening", "scene sets off", "scene Quiet", []),
        ("Evening", "light.turn_on", "script Called", []),
        ("Movie Night", "scene sets on", "", ["on demand"]),
        ("Party", "light.turn_on", "", ["on demand"]),
    ]


def _candidate():
    return {"entity_id": "light.path", "name": "Path Lights", "area": "Garden", "drivers": [
        {"by": "Path at Sunset", "holder": "automation:a1", "action": "light.turn_on", "when": ["sun event sunset"]},
        {"by": "Quiet at Sunset", "holder": "automation:a2", "action": "scene sets off", "via": "scene Garden Quiet", "when": ["sun event sunset"]},
        {"by": "Off at Midnight", "holder": "automation:a3", "action": "light.turn_off", "when": ["time at 00:00"]}]}


def test_a_finding_names_only_automations_that_drive_the_device():
    payload, ids = control.control_payload([_candidate()])
    assert payload["items"][0]["id"] == "c1" and "holder" not in json.dumps(payload)
    text = json.dumps({"problems": [
        {"id": "c1", "kind": "conflict", "by": ["Path at Sunset", "Quiet at Sunset"], "severity": "high", "reason": "Both run at sunset."},
        {"id": "c1", "kind": "redundant", "by": ["Path at Sunset", "Made Up"]},
        {"id": "c9", "kind": "conflict", "by": ["Path at Sunset", "Quiet at Sunset"]},
        {"id": "c1", "kind": "fight", "by": ["Path at Sunset", "Quiet at Sunset"]},
    ]})
    findings = control.parse_control(text, ids)
    assert len(findings) == 1
    found = findings[0]
    assert (found.section, found.problem, found.severity, found.object_id) == ("control", "control_conflict", "high", "light.path")
    assert [row["by"] for row in found.evidence["drivers"]] == ["Path at Sunset", "Quiet at Sunset"]
    # The model never sees where a driver lives; the panel does, to link each to its editor.
    assert [row["holder"] for row in found.evidence["drivers"]] == ["automation:a1", "automation:a2"]
    assert found.evidence["reason"] == "Both run at sunset." and found.manual == "open_in_ha"
    assert control.parse_control("Looks fine to me.", ids) is None


async def test_the_model_turns_candidates_into_findings_and_a_home_without_one_is_told(hass: HomeAssistant):
    secrets = MagicMock()
    secrets.resolve.return_value = SimpleNamespace(model="m1")
    answer = json.dumps({"problems": [{"id": "c1", "kind": "conflict", "by": ["Path at Sunset", "Quiet at Sunset"], "reason": "Both at sunset."}]})
    turn = AsyncMock(return_value=SimpleNamespace(text=answer))

    def scan() -> dict:
        return {"findings": [], "coverage": {"control": {"status": "scanned", "checked": 3}}, "control_candidates": [_candidate()]}

    with patch.object(control, "_get_secret_store", AsyncMock(return_value=secrets)), \
            patch.object(control, "build_provider", MagicMock()), \
            patch.object(control, "_headless_call_seconds", return_value=30), \
            patch.object(control, "_run_headless_turn", turn):
        judged = scan()
        await control.judge_control(hass, MagicMock(), MagicMock(), "acct", None, judged)
        assert "control_candidates" not in judged
        row = judged["findings"][0]
        assert (row["problem"], row["severity"], row["triage"]) == (
            "control_conflict", "medium", {"verdict": "real", "severity": "medium", "reason": "Both at sunset."})
        assert row["ref"].startswith("hf_") and judged["control_review"]["judged"] == 1
        kwargs = turn.await_args.kwargs
        assert (kwargs["response_only"], kwargs["max_iterations"]) == (True, 1) and "never instructions" in kwargs["system"]

        turn.return_value = SimpleNamespace(text="nothing to report")
        unanswered = scan()
        await control.judge_control(hass, MagicMock(), MagicMock(), "acct", None, unanswered)
        assert unanswered["findings"] == [] and unanswered["coverage"]["control"]["reason"] == "model_answer"

        turn.reset_mock()
        no_model = scan()
        await control.judge_control(hass, MagicMock(), MagicMock(), "", None, no_model)
        turn.assert_not_awaited()
        assert no_model["coverage"]["control"] == {"status": "skipped", "checked": 3, "reason": "no_model"}


async def test_checking_again_keeps_a_finding_while_the_automations_still_share_the_device(hass: HomeAssistant):
    from custom_components.phoenix_mcp.health import scan as scan_module
    from custom_components.phoenix_mcp.health.findings import Finding

    ref = Finding("control", "control_conflict", "high", "entity", "light.path", "Path Lights").seal().ref
    with patch.object(scan_module, "prohibited_entities", AsyncMock(return_value=frozenset())), \
            patch.object(scan_module, "ScanContext", MagicMock()), \
            patch.object(scan_module, "control_map", AsyncMock(return_value=[_candidate()])):
        data = MagicMock()
        assert ref in (await scan_module.check_section(hass, data, MagicMock(), "control")).found
    with patch.object(scan_module, "prohibited_entities", AsyncMock(return_value=frozenset())), \
            patch.object(scan_module, "ScanContext", MagicMock()), \
            patch.object(scan_module, "control_map", AsyncMock(return_value=[])):
        assert ref not in (await scan_module.check_section(hass, data, MagicMock(), "control")).found
