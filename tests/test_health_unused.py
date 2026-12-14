"""Unused helpers and scripts: made by hand, used by nothing Home Assistant knows of, and quiet.

A storage helper or script is reported only when no source refers to it, Assist cannot use it, it
is over a month old, and it neither changed nor ran in the idle window, which needs at least a week
of Recorder history. A restart that writes the same value again is not a change. Any source that
cannot be read makes the answer "can't tell", so nothing is reported. Its fix removes it, one at a
time, under an approval bound to the finding.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.health import manager as manager_module, unused as unused_module
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore
from tests.runtime_fixtures import with_health_reads


def test_yaml_files_under_the_configuration_folder_are_searched_for_mentions(tmp_path):
    (tmp_path / "configuration.yaml").write_text("template:\n  - sensor:\n      state: \"{{ states('input_number.target') }}\"\n")
    (tmp_path / "packages").mkdir()
    (tmp_path / "packages" / "alarm.yaml").write_text("alert:\n  door:\n    entity_id: input_boolean.away\n")
    (tmp_path / "secrets.yaml").write_text("x: input_boolean.secret_only\n")
    (tmp_path / ".storage").mkdir()
    (tmp_path / ".storage" / "core.yaml").write_text("input_boolean.hidden_store\n")
    wanted = {"input_number.target", "input_boolean.away", "input_boolean.secret_only", "input_boolean.hidden_store", "script.none"}
    assert unused_module.yaml_mentions(str(tmp_path), wanted) == {"input_number.target", "input_boolean.away"}
    with patch.object(unused_module, "_YAML_MAX_BYTES", 10):
        assert unused_module.yaml_mentions(str(tmp_path), wanted) is None


def test_a_yaml_mention_in_capitals_is_a_use(tmp_path):
    """Home Assistant lowers an ID before reading it, so a capitalized one keeps its helper in use."""
    (tmp_path / "configuration.yaml").write_text("template:\n  - sensor:\n      state: \"{{ states('Input_Number.Target') }}\"\n")
    assert unused_module.yaml_mentions(str(tmp_path), {"input_number.target"}) == {"input_number.target"}


def _helper(hass: HomeAssistant, domain: str, object_id: str, *, age_days: int = 60, state: str = "off",
            attributes: dict | None = None, unique_id: str | None = None) -> str:
    row = er.async_get(hass).async_get_or_create(domain, domain, unique_id or object_id, suggested_object_id=object_id)
    er.async_get(hass).async_update_entity(row.entity_id)  # keep the row
    object.__setattr__(row, "created_at", utcnow() - timedelta(days=age_days))
    er.async_get(hass).entities[row.entity_id] = row
    hass.states.async_set(row.entity_id, state, attributes or {})
    return row.entity_id


def _ctx(hass: HomeAssistant, *, idle_days: int = 90):
    covers: dict[str, Coverage] = {}
    entities = er.async_get(hass)
    return with_health_reads(SimpleNamespace(
        hass=hass, now=utcnow(), settings=HealthSettings(automation_idle_days=idle_days),
        states=lambda: iter(hass.states.async_all()), entry=entities.async_get,
        excluded_entity=lambda entity_id: entity_id.endswith("excluded"), area_name=lambda entity_id: None,
        cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
    ))


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


@pytest.fixture
def sources(recorder_mock):
    """A real Recorder, and every reference source at its seam: by default nothing refers to anything.

    The Recorder's oldest stored state is pinned, as the database holds only this test's rows.
    """
    hass_history = {"oldest": utcnow() - timedelta(days=30)}
    refs = {"refs": {}, "skipped": [], "unreadable": [], "hits": set(), "gaps": [], "yaml": set()}

    patches = [
        patch.object(unused_module, "oldest_stored_state", AsyncMock(side_effect=lambda *_: hass_history["oldest"])),
        patch.object(unused_module, "_scan_relationships", side_effect=lambda *_: ([], refs["refs"], refs["unreadable"])),
        patch.object(unused_module, "yaml_mentions", side_effect=lambda *_: refs["yaml"]),
        patch.object(unused_module, "_relationship_dashboards", AsyncMock(side_effect=lambda *_: ([], refs["skipped"]))),
        patch.object(unused_module, "_relationship_config_entries", return_value=[]),
        patch.object(unused_module, "_relationship_graph_hits", AsyncMock(side_effect=lambda *_: (refs["hits"], refs["gaps"], True))),
        patch.object(unused_module, "entity_exposed_to_assist", side_effect=lambda _h, entity_id: entity_id.endswith("voice")),
    ]
    for item in patches:
        item.start()
    yield SimpleNamespace(history=hass_history, refs=refs)
    for item in patches:
        item.stop()


async def _find(hass: HomeAssistant, sources, **kwargs):
    await async_wait_recording_done(hass)
    return await unused_module.unused(_ctx(hass, **kwargs))


async def test_only_old_quiet_unreferenced_storage_helpers_and_scripts_are_reported(hass: HomeAssistant, sources):
    quiet = _helper(hass, "input_boolean", "guest_mode", unique_id="guest_mode_id")
    _helper(hass, "input_boolean", "toggled_lately")
    _helper(hass, "input_boolean", "brand_new", age_days=5)
    _helper(hass, "input_boolean", "asked_by_voice")
    _helper(hass, "input_boolean", "garden_excluded")
    _helper(hass, "counter", "used_by_automation")
    _helper(hass, "sensor", "not_a_helper")
    old_script = _helper(hass, "script", "old_party", attributes={"last_triggered": (utcnow() - timedelta(days=200)).isoformat()})
    _helper(hass, "script", "ran_yesterday", attributes={"last_triggered": (utcnow() - timedelta(days=1)).isoformat()})
    hass.states.async_set("input_boolean.toggled_lately", "on")
    # A restart writes the same value again: a second row, but no change.
    hass.states.async_set(quiet, "off", force_update=True)
    sources.refs["refs"] = {"counter.used_by_automation": [{"kind": "automation"}]}

    found = await _find(hass, sources)
    by = {f.object_id: f for f in found}
    assert set(by) == {quiet, old_script}
    # History reaches back 30 days: the helper may have been quiet far longer, so the count is a least.
    assert by[quiet].problem == "helper_unused" and by[quiet].params == {"days": 30, "at_least": True}
    assert by[quiet].severity == "low"
    assert by[quiet].fix == {"kind": "unused_helper", "tool": "delete_helper", "target": "guest_mode_id",
                             "entity": quiet, "choices": ["input_boolean"]}
    # Its last run is a real date: the count is exact, and the finding dates from that run.
    assert by[old_script].problem == "script_unused" and by[old_script].params == {"days": 200}
    assert by[old_script].since is not None
    assert by[old_script].fix == {"kind": "unused_script", "tool": "delete_script", "target": "old_party", "entity": old_script}


async def test_a_script_that_never_ran_counts_the_window_as_a_least(hass: HomeAssistant, sources):
    never = _helper(hass, "script", "never_ran")
    [found] = await _find(hass, sources)
    assert found.object_id == never and found.params == {"days": 30, "at_least": True} and found.since is None


async def test_a_script_or_helper_gone_from_its_file_is_not_reported_as_unused(hass: HomeAssistant, sources):
    """A registry row whose script or helper no longer exists is only restored as unavailable at start.
    There is no script to remove, only the row, which the devices section reports as left over."""
    for domain, object_id in (("script", "registration_probe"), ("input_boolean", "old_toggle")):
        row = er.async_get(hass).async_get_or_create(domain, domain, object_id, suggested_object_id=object_id)
        object.__setattr__(row, "created_at", utcnow() - timedelta(days=60))
        er.async_get(hass).entities[row.entity_id] = row
        # What Home Assistant writes at start for a registered entity that nothing provides.
        row.write_unavailable_state(hass)
        assert hass.states.get(row.entity_id).attributes.get("restored") is True
    real = _helper(hass, "script", "still_here")
    assert [f.object_id for f in await _find(hass, sources)] == [real]


@pytest.mark.parametrize("gap", ["skipped", "unreadable", "gaps", "yaml"])
async def test_any_source_that_cannot_be_read_reports_nothing(hass: HomeAssistant, sources, gap):
    _helper(hass, "input_boolean", "guest_mode")
    if gap == "yaml":
        sources.refs["yaml"] = None
    else:
        sources.refs[gap] = [{"kind": "dashboard", "reason": "could not be read"}]
    assert await _find(hass, sources) == []


async def test_too_little_history_or_the_idle_check_off_reports_nothing(hass: HomeAssistant, sources):
    _helper(hass, "input_boolean", "guest_mode")
    sources.history["oldest"] = utcnow() - timedelta(days=3)
    assert await _find(hass, sources) == []
    sources.history["oldest"] = utcnow() - timedelta(days=30)
    assert await _find(hass, sources, idle_days=0) == []
    assert len(await _find(hass, sources)) == 1


async def test_a_mention_in_yaml_or_hass_own_search_counts_as_a_use(hass: HomeAssistant, sources):
    _helper(hass, "input_boolean", "in_a_template")
    _helper(hass, "input_boolean", "in_hass_search")
    sources.refs["yaml"] = {"input_boolean.in_a_template"}
    sources.refs["hits"] = {("automation", "automation.x", "input_boolean.in_hass_search")}
    assert await _find(hass, sources) == []


def _found(kind: str, target: str, **fix) -> dict:
    return {"ref": f"hf_{target}", "fix": {"kind": kind, "tool": "delete_helper" if kind == "unused_helper" else "delete_script",
                                           "target": target, **fix}}


def test_health_may_remove_only_the_helper_or_script_its_finding_names():
    scope = build_scope([_found("unused_helper", "guest_mode_id", entity="input_boolean.guest_mode", choices=["input_boolean"]),
                         _found("unused_script", "old_party", entity="script.old_party")], frozenset(), object())
    assert scope.write_entities == frozenset({"input_boolean.guest_mode", "script.old_party"})
    assert health_call_refusal(scope, "delete_helper", {"helper_type": "input_boolean", "helper_id": "guest_mode_id"}) is None
    assert health_call_refusal(scope, "delete_script", {"script_id": "old_party"}) is None
    assert health_call_refusal(scope, "delete_script", {"script_id": "script.old_party"}) is None
    for tool, args in (("delete_helper", {"helper_type": "counter", "helper_id": "guest_mode_id"}),
                       ("delete_helper", {"helper_type": "input_boolean", "helper_id": "other"}),
                       ("delete_script", {"script_id": "another"})):
        assert health_call_refusal(scope, tool, args), args


async def test_the_panel_queues_one_removal_for_its_finding():
    store = HealthStore()
    store.scans = [{"findings": [_found("unused_helper", "guest_mode_id", entity="input_boolean.guest_mode", choices=["input_boolean"]),
                                 _found("unused_script", "old_party", entity="script.old_party")]}]
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=SimpleNamespace(get_pending_approvals=list)), grant_for=lambda user: object(),
                            _refuse_when_stopped=lambda: None, _queue_locks={})
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:delete_helper:appr_3", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_guest_mode_id") == ("pending_approval", "appr_3")
        assert dispatch.call_args.args[2] == {"name": "delete_helper",
                                              "arguments": {"helper_type": "input_boolean", "helper_id": "guest_mode_id"}}
        await HealthManager.async_queue_fix(owner, "admin", "hf_old_party")
        assert dispatch.call_args.args[2] == {"name": "delete_script", "arguments": {"script_id": "old_party"}}


async def test_a_helper_named_only_in_a_template_is_in_use(recorder_mock, hass: HomeAssistant):
    """The real relationship scan: a dashboard template and a template helper's options are uses."""
    from pytest_homeassistant.common import MockConfigEntry

    in_card = _helper(hass, "input_number", "in_a_card")
    in_helper = _helper(hass, "input_number", "in_a_helper")
    unused_one = _helper(hass, "input_number", "unused_one")
    MockConfigEntry(domain="template", entry_id="tpl", title="Above target",
                    options={"state": "{{ states('input_number.in_a_helper') | float > 3 }}"}).add_to_hass(hass)
    dashboard = ("home", "Home", {"views": [{"cards": [
        {"type": "markdown", "content": "Set to {{ states.input_number.in_a_card.state }}"}]}]})
    await async_wait_recording_done(hass)
    with patch.object(unused_module, "oldest_stored_state", AsyncMock(return_value=utcnow() - timedelta(days=30))), \
            patch.object(unused_module, "_relationship_dashboards", AsyncMock(return_value=([dashboard], []))), \
            patch.object(unused_module, "_relationship_graph_hits", AsyncMock(return_value=(set(), [], True))), \
            patch.object(unused_module, "entity_exposed_to_assist", return_value=False):
        found = await unused_module.unused(_ctx(hass))
    assert {finding.object_id for finding in found} == {unused_one}
    assert in_card not in {f.object_id for f in found} and in_helper not in {f.object_id for f in found}


def test_an_id_counts_only_where_it_stands_on_its_own(tmp_path):
    """A longer ID that contains it names something else; Zigbee2MQTT's own files name only its devices."""
    (tmp_path / "automations.yaml").write_text(
        "- id: a1\n  actions:\n    - action: light.turn_on\n      target: {entity_id: light.outside_house_lights_laundry_zb}\n"
        "    - action: input_number.set_value\n      target: {entity_id: input_number.target_temp}\n")
    (tmp_path / "zigbee2mqtt").mkdir()
    (tmp_path / "zigbee2mqtt" / "configuration.yaml").write_text("devices:\n  '0xa4':\n    friendly_name: outside house lights laundry zb\n")
    (tmp_path / "scripts.yaml").write_text("wash:\n  sequence:\n    - action: homeassistant.turn_on\n      target: {area_id: [kitchen]}\n")
    assert unused_module.yaml_mentions(str(tmp_path), {"laundry", "input_number.target", "kitchen"}) == {"kitchen"}


def test_an_area_floor_or_label_is_named_only_as_one(tmp_path):
    """A target, an area card or a template's literal names it; an automation called "laundry is finished",
    a comment or an entity whose ID contains the word does not. A file that does not parse is searched as text."""
    (tmp_path / "automations.yaml").write_text(
        "- id: a1\n  alias: laundry is finished  # the laundry room\n  actions:\n"
        "    - action: light.turn_on\n      target: {entity_id: light.outside_laundry_zb, area_id: [kitchen]}\n"
        "    - action: notify.phone\n      data: {message: \"{{ area_entities('garage') | count }}\"}\n")
    (tmp_path / "scripts.yaml").write_text("tidy:\n  sequence:\n    - action: homeassistant.turn_off\n      target:\n"
                                         "        floor_id: upstairs\n        label_id: [seasonal]\n")
    (tmp_path / "broken.yaml").write_text("cellar: [unclosed\n")
    wanted = {"laundry", "kitchen", "garage", "upstairs", "seasonal", "cellar", "attic"}
    assert unused_module.location_mentions(str(tmp_path), wanted) == {"kitchen", "garage", "upstairs", "seasonal", "cellar"}
    assert unused_module.location_ids_in({"views": [{"cards": [{"type": "area", "area": "Pantry"}]}]}) == {"pantry"}


def test_another_integration_s_key_named_after_labels_names_them():
    """HAGHS keeps the label it ignores by under ignore_labels: removing that label would end its ignores."""
    assert unused_module.location_ids_in({"ignore_labels": ["haghs_ignore"], "exclude_areas": "Garage",
                                          "area_ids": ["den"], "name": "labels"}) == {"haghs_ignore", "garage", "den"}
