"""A canary for each place Phoenix reads past Home Assistant's public API.

Phoenix reads a few private names and internal shapes of Home Assistant. Each canary here
reads the installed Core the way Phoenix does and checks the shape Phoenix relies on, so a
release that moves one fails the suite on the day the test stack moves (the floor and the
newest release) rather than at the next smoke test. COUPLING_POINTS names every one with
its canary; the inventory test fails when Phoenix starts reading a private Home Assistant
name, or a Core key of hass.data, that has no entry, or marks a new HA-COUPLING POINT.
"""

from __future__ import annotations

import ast
import functools
import inspect
import pathlib
import re

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.helpers import entity_registry as er, service as ha_service
from homeassistant.helpers.storage import Store
from homeassistant.setup import async_setup_component

PACKAGE = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "phoenix_mcp"
TESTS = pathlib.Path(__file__).resolve().parent

# Each coupling point and the test that guards it, as "file::test" (file is this one when omitted).
COUPLING_POINTS = {
    "_async_admin_handler": "test_admin_services_still_dispatch_through_cores_admin_handler",
    "_async_resolve_default_pipeline_settings": "test_one_click_pipeline_reads_cores_store_and_resolver",
    "_cmds": "test_rules_helper_drives.py::test_a_universal_media_player_reaches_its_children_and_commands",
    "_async_write_data": "test_store_still_writes_through_the_method_phoenix_overrides",
    "_deleted_devices": "test_core_behavior_copies.py::test_core_keeps_deleted_records_where_phoenix_drops_them",
    "_device": "test_zigpy_coordinator_field",
    "_exact": "test_health_setting_references.py::test_customize_entries_for_gone_entities",
    "_service_name": "test_health_setting_references.py::test_a_legacy_notify_group_naming_a_gone_action",
    "_primary_entities_only": "test_entity_trigger_and_condition_classes_keep_the_primary_flag",
    "_stored_config": "test_logger_control.py::test_installed_logger_compatibility_surface_still_has_required_state",
    "hass.data['entity_components']": "test_update_entities_are_found_in_cores_component_table",
    "hass.data['system_log']": "test_system_log_keeps_the_records_get_logs_reads",
    "hass.data['webhook']": "test_health_custom_code.py::test_webhooks_a_custom_integration_opens_to_the_internet",
    "hass.data['websocket_api']": "test_websocket_command_table_maps_names_to_handlers",
}
# Files that mark an HA-COUPLING POINT in a comment, and the test that guards each.
COUPLING_COMMENTS = {
    "health/custom_code.py": "test_health_custom_code.py::test_views_served_without_sign_in_or_open_to_other_sites",
    "health/sections.py": "test_health_sections_still_match_core",
    "health/security.py": "test_health_security.py::test_cloud_keeps_the_preferences_the_voice_check_reads",
    "health/setting_references.py": "test_health_setting_references.py::test_a_legacy_notify_group_naming_a_gone_action",
    "health/template_checks.py": "test_health_templates.py::test_the_limited_list_comes_from_core",
    "radio.py": "test_zigpy_coordinator_field",
    "stored_steps.py": "test_rules_helper_drives.py::test_a_helper_is_held_to_the_guardrail_of_what_it_drives",
    "tools/authoring.py": "test_automation_traces_keep_runs_and_not_triggered_apart",
    "tools/helper.py": "test_a_tag_gets_the_entity_id_phoenix_predicts",
    "tools/native.py": "test_core_behavior_copies.py::test_numeric_routing_names_cores_service_fields_and_attributes",
    "voice_agent.py": "test_one_click_pipeline_reads_cores_store_and_resolver",
}

_DEFINED = re.compile(r"(?:self\.|cls\.|def |class |^\s*)(_[a-z]\w*)\s*[:=(]", re.M)


def _private(name: str) -> bool:
    return name.startswith("_") and not name.startswith("__")


def _phoenix_files() -> list[pathlib.Path]:
    return list(PACKAGE.rglob("*.py"))


def _coupling_points() -> dict[str, set[str]]:
    """Private Home Assistant names and Core hass.data keys Phoenix reads, with the files reading them.

    A private name counts when Phoenix itself never defines it (or reads it through super()),
    so Phoenix's own private attributes stay out.
    """
    files = _phoenix_files()
    own = set().union(*(set(_DEFINED.findall(path.read_text(encoding="utf-8"))) for path in files))
    found: dict[str, set[str]] = {}
    for path in files:
        rel = str(path.relative_to(PACKAGE))
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            keys: list[str] = []
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "homeassistant":
                keys = [alias.name for alias in node.names if _private(alias.name)]
            elif isinstance(node, ast.Attribute) and _private(node.attr):
                via_super = isinstance(node.value, ast.Call) and getattr(node.value.func, "id", None) == "super"
                on_self = isinstance(node.value, ast.Name) and node.value.id in ("self", "cls")
                if via_super or (node.attr not in own and not on_self):
                    keys = [node.attr]
            elif (isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("getattr", "hasattr")
                  and len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
                  and isinstance(node.args[1].value, str) and _private(node.args[1].value)
                  and node.args[1].value not in own):
                keys = [node.args[1].value]
            else:
                receiver, key = None, None
                if isinstance(node, ast.Subscript) and isinstance(node.slice, ast.Constant):
                    receiver, key = node.value, node.slice.value
                elif (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                      and node.func.attr in ("get", "setdefault", "pop") and node.args
                      and isinstance(node.args[0], ast.Constant)):
                    receiver, key = node.func.value, node.args[0].value
                if (receiver is not None and isinstance(key, str) and ast.unparse(receiver).endswith("hass.data")
                        and not key.lower().lstrip("_").startswith("phoenix")):
                    keys = [f"hass.data[{key!r}]"]
            for key in keys:
                found.setdefault(key, set()).add(rel)
    return found


def _test_exists(reference: str) -> bool:
    file, _, name = reference.rpartition("::")
    source = (TESTS / (file or pathlib.Path(__file__).name)).read_text(encoding="utf-8")
    return re.search(rf"^\s*(async )?def {re.escape(name)}\(", source, re.M) is not None


def test_every_coupling_point_has_a_canary():
    found = _coupling_points()
    assert set(found) == set(COUPLING_POINTS), (
        f"new: {sorted(set(found) - set(COUPLING_POINTS))}, gone: {sorted(set(COUPLING_POINTS) - set(found))}")
    marked = {str(path.relative_to(PACKAGE)) for path in _phoenix_files()
              if re.search(r"HA-COUPLING POINT|HA-coupling points", path.read_text(encoding="utf-8"))}
    assert marked == set(COUPLING_COMMENTS)
    missing = [ref for ref in (*COUPLING_POINTS.values(), *COUPLING_COMMENTS.values()) if not _test_exists(ref)]
    assert not missing, missing


def test_the_inventory_recognises_what_it_lists():
    """The scan finds a private import, attribute, getattr and Core key, and skips Phoenix's own."""
    assert {"_async_admin_handler", "_async_write_data", "hass.data['system_log']"} <= set(_coupling_points())
    assert "_live_turns" not in _coupling_points()  # Phoenix's own attribute


async def test_admin_services_still_dispatch_through_cores_admin_handler(hass: HomeAssistant):
    """Household authority refuses a service whose registered job unwraps to Core's admin handler."""
    async def handler(call: ServiceCall) -> None:
        """Do nothing."""

    ha_service.async_register_admin_service(hass, "phx_canary", "admin_only", handler)
    target = hass.services.async_services()["phx_canary"]["admin_only"].job.target
    target = inspect.unwrap(target)
    while isinstance(target, functools.partial):
        target = inspect.unwrap(target.func)
    assert target is ha_service._async_admin_handler


async def test_store_still_writes_through_the_method_phoenix_overrides(hass: HomeAssistant, hass_storage):
    """DurableStore overrides Store._async_write_data; Core's save must still call it."""
    written: list[object] = []

    class _Recording(Store):
        async def _async_write_data(self, data):  # type: ignore[override]
            written.append(data)
            await super()._async_write_data(data)

    store = _Recording(hass, 1, "phx_canary_store")
    await store.async_save({"kept": True})
    assert written and hass_storage["phx_canary_store"]["data"] == {"kept": True}


def test_zigpy_coordinator_field():
    """radio.py reads the coordinator as `getattr(app, "_device", None)` off zigpy's
    ControllerApplication; without it the topology loses its root without an error. zigpy
    is pinned in both test stacks; ZHA's websocket shapes are not, and the ZHA emulator
    entry covers them."""
    from zigpy.application import ControllerApplication

    coordinator = inspect.getattr_static(ControllerApplication, "_device")
    assert isinstance(coordinator, property) and coordinator.fget is not None


def test_entity_trigger_and_condition_classes_keep_the_primary_flag():
    """automation_test reads `_primary_entities_only` off Core's entity trigger and condition classes;
    without it Phoenix assumes the widest expansion, so the flag going away would widen silently."""
    from homeassistant.helpers.condition.entity_condition import EntityConditionBase
    from homeassistant.helpers.trigger.entity_trigger import EntityTriggerBase

    assert isinstance(EntityTriggerBase._primary_entities_only, bool)
    assert isinstance(EntityConditionBase._primary_entities_only, bool)


async def test_system_log_keeps_the_records_get_logs_reads(hass: HomeAssistant):
    from custom_components.phoenix_mcp.log_read import check_system_log_compat

    assert await async_setup_component(hass, "system_log", {})
    assert check_system_log_compat(hass) is None
    assert callable(hass.data["system_log"].records.values)


async def test_websocket_command_table_maps_names_to_handlers(hass: HomeAssistant):
    """Health's core-changes check reads hass.data['websocket_api'] as command -> (handler, schema)."""
    assert await async_setup_component(hass, "websocket_api", {})
    table = hass.data["websocket_api"]
    assert isinstance(table, dict)
    handler, _schema = table["get_states"]
    assert callable(handler)


async def test_update_entities_are_found_in_cores_component_table(hass: HomeAssistant):
    """Health's update review finds an update entity through hass.data['entity_components']['update']."""
    assert await async_setup_component(hass, "update", {})
    component = hass.data["entity_components"]["update"]
    assert callable(component.get_entity)


async def test_one_click_pipeline_reads_cores_store_and_resolver(hass: HomeAssistant, caplog):
    """voice_agent reaches the Assist pipeline store and its private default-settings resolver."""
    from custom_components.phoenix_mcp import voice_agent

    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    assert voice_agent.assist_pipeline_supported()
    store = voice_agent._pipeline_store(hass)
    assert store is not None and isinstance(store.data, dict) and callable(store.async_create_item)
    settings = voice_agent._resolve_pipeline_settings(hass, "conversation.home_assistant")
    assert settings["conversation_engine"] == "conversation.home_assistant"
    assert "resolver unavailable" not in caplog.text


async def test_automation_traces_keep_runs_and_not_triggered_apart(hass: HomeAssistant):
    """Trace reads take hass.data[DATA_TRACE][key] as a TraceBuckets: `runs` and `not_triggered` up to
    2026.12, a bucket per way a run ended from 2027.1, which `all_traces` and `get` read in either."""
    from homeassistant.components.trace.const import DATA_TRACE
    from homeassistant.components.trace.models import TraceBuckets

    assert await async_setup_component(hass, "automation", {"automation": {
        "id": "canary", "alias": "Canary", "triggers": [{"trigger": "event", "event_type": "phx_canary"}],
        "actions": []}})
    hass.bus.async_fire("phx_canary")
    await hass.async_block_till_done()
    buckets = hass.data[DATA_TRACE]["automation.canary"]
    assert isinstance(buckets, TraceBuckets)
    [trace] = list(buckets.all_traces())
    if hasattr(buckets, "buckets"):  # 2027.1: Phoenix looks a run up with the buckets' own get
        assert buckets.get(trace.run_id) is trace and "not_triggered" in buckets.buckets
    else:
        assert len(buckets.runs) == 1 and isinstance(buckets.not_triggered, dict)


async def test_a_tag_gets_the_entity_id_phoenix_predicts(hass: HomeAssistant, hass_admin_user):
    """helper.py predicts a new tag's entity ID by mirroring tag._create_entry; create one and compare."""
    from custom_components.phoenix_mcp.tools.helper import _predict_tag_entity_id
    from custom_components.phoenix_mcp.ws_dispatch import async_ws_command

    assert await async_setup_component(hass, "tag", {})
    predicted = _predict_tag_entity_id(hass, "phx-canary-tag", "Front Door Card")
    await async_ws_command(hass, "tag/create", {"tag_id": "phx-canary-tag", "name": "Front Door Card"})
    await hass.async_block_till_done()
    assert er.async_get(hass).async_get_entity_id("tag", "tag", "phx-canary-tag") == predicted


def test_health_sections_still_match_core():
    """The Core behaviour the Health sections rely on.

    An entity registered before the registry kept creation dates gets the Unix epoch on migration, which
    the never-triggered check reads as an unknown age rather than a 56-year-old automation. The backup
    scheduler runs a schedule without reading automatic_backups_configured, so a daily schedule counts
    as scheduled whatever that flag says.
    """
    source = inspect.getsource(er.EntityRegistryStore._async_migrate_func)
    assert re.search(r"created_at = utc_from_timestamp\(0\)", source)
    from homeassistant.components.backup import config as backup_config

    schedule = inspect.getsource(backup_config.BackupSchedule)
    assert "def apply" in schedule and "automatic_backups_configured" not in schedule
