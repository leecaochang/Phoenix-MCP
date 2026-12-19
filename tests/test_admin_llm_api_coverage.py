"""Every tool of Home Assistant's admin LLM API is either covered by a Phoenix MCP tool or absent on purpose.

Phoenix mirrors only the Assist API, whose tool names, parameters and results are a contract held
elsewhere. The admin-only "Home Assistant" API is not mirrored: its results are whole-home and
unscrubbed, its writes run without review, and it changes quickly. Its tools still need a decision
each, so a client moving from Home Assistant's own MCP server finds the same reach under Phoenix's
names or a recorded reason why not. A tool the installed Home Assistant adds fails here until it is
mapped or explained, and an entry for a tool it no longer has fails too.
"""

from __future__ import annotations

import importlib
from pathlib import Path

import homeassistant.components
import pytest
from homeassistant.const import KEY_DATA_LOGGING, MAJOR_VERSION, MINOR_VERSION
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import llm as ha_llm
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.tool_defs import (
    _ENTITY_TOOL_DEFS, _NATIVE_TOOL_DEFS, _SYSTEM_TOOL_DEFS,
)

# The Phoenix tools that reach what each admin tool reaches, within an access key's scope.
COVERED: dict[str, tuple[str, ...]] = {
    "config__get_config_entries": ("list_integrations",),
    "config__reload_config_entry": ("reload_integration",),
    "history__get_history": ("get_statistics",),
    "homeassistant__render_template": ("render_template",),
    "homeassistant__search_actions": ("find_available_actions",),
    "homeassistant__call_action": ("call_service",),
    "system_log__get_entries": ("get_logs",),
    "search__search": ("search_entities", "list_devices", "list_areas", "list_labels",
                       "list_automations", "list_scripts", "list_scenes"),
    "system_health__get_system_info": ("get_system_health",),
    "hassio__get_apps": ("get_system_health",),
    "llm__GetDateTime": ("llm__GetDateTime",),
    "automation__list_automations": ("list_automations",),
    "automation__get_config": ("get_automation",),
    "script__list_scripts": ("list_scripts",),
    "script__get_config": ("get_script",),
    "scene__list_scenes": ("list_scenes",),
    "scene__get_config": ("get_scene",),
    "blueprint__list_blueprints": ("list_blueprints",),
    "blueprint__get_blueprint": ("get_blueprint",),
    "trace__list_traces": ("get_automation_traces",),
    "trace__get_trace": ("get_automation_traces",),
    "config__get_area_settings": ("describe_area", "list_areas"),
    "config__create_area": ("set_area_or_floor",),
    "config__update_area_settings": ("set_area_or_floor",),
    "config__delete_area": ("set_area_or_floor",),
    "config__get_floor_settings": ("list_floors",),
    "config__create_floor": ("set_area_or_floor",),
    "config__update_floor_settings": ("set_area_or_floor",),
    "config__delete_floor": ("set_area_or_floor",),
    "config__get_label_settings": ("list_labels",),
    "config__create_label": ("set_label_or_category",),
    "config__update_label_settings": ("set_label_or_category",),
    "config__delete_label": ("set_label_or_category",),
    "config__get_device_settings": ("get_device",),
    "config__update_device_settings": ("set_device",),
    "config__get_entity_settings": ("describe_entity",),
    "config__update_entity_settings": ("set_entity",),
    "config__remove_entity": ("delete_entity",),
    "config__get_core_config": ("get_config",),
    "energy__get_preferences": ("get_energy_config",),
    "energy__update_preferences": ("edit_energy_config",),
    "history__search_statistics": ("search_statistics",),
    # Discovered devices under discovered; an entry waiting for a sign-in is reauth_needed.
    "config__get_flows_in_progress": ("list_integrations",),
    "repairs__get_issues": ("get_repairs",),
    "repairs__start_fix_flow": ("fix_repair",),
    "repairs__configure_fix_flow": ("fix_repair",),
    # One entity with its device, the entries behind them (state and failure reason) and their repairs:
    # describe_entity's diagnosis gives them for a broken entity in one read, the others in full.
    "config__get_entity_details": ("describe_entity", "get_device", "list_integrations", "get_repairs"),
}

# Admin tools with no Phoenix counterpart, and why.
ABSENT: dict[str, str] = {
    "config__search_integrations": (
        "finds integrations to set up through a config flow; Phoenix does not add integrations, "
        "since an arbitrary setup form takes hosts and credentials"
    ),
    "system_log__get_logs": (
        "reads the raw log file at every level; Phoenix reads only the scrubbed WARNING-and-above "
        "system log (get_logs), as raw logs are unscoped whole-home text"
    ),
    "hassio__get_logs": (
        "reads raw Core, Supervisor and app logs at every level; Phoenix reads only the scrubbed "
        "WARNING-and-above system log (get_logs), as raw logs are unscoped whole-home text"
    ),
    "config__update_core_config": (
        "changes the home's name, location, units, time zone and currency, which every entity, "
        "statistic and automation reads; Phoenix reads them (get_config), and a write tool is "
        "reserved for the Extended add-on, behind approval"
    ),
    "config__start_flow": (
        "starts any config flow, mainly setting up a new integration from a form that takes hosts "
        "and credentials; Phoenix runs only the flows of an entry an access key covers "
        "(reconfigure_integration, set_integration_subentry, fix_repair) and of helpers (create_helper)"
    ),
    "config__configure_flow": (
        "answers the steps of any flow config__start_flow or a discovery started; Phoenix answers "
        "only the flows its own tools start, each behind its capability and approval"
    ),
}

# Admin tools Core added in 2026.12: a Core without them is not missing an entry.
SINCE_2026_12 = frozenset({
    "automation__list_automations", "automation__get_config", "script__list_scripts", "script__get_config",
    "scene__list_scenes", "scene__get_config", "blueprint__list_blueprints", "blueprint__get_blueprint",
    "trace__list_traces", "trace__get_trace", "config__get_area_settings", "config__create_area",
    "config__update_area_settings", "config__delete_area", "config__get_floor_settings", "config__create_floor",
    "config__update_floor_settings", "config__delete_floor", "config__get_label_settings", "config__create_label",
    "config__update_label_settings", "config__delete_label", "config__get_device_settings",
    "config__update_device_settings", "config__get_entity_settings", "config__update_entity_settings",
    "config__remove_entity", "config__get_core_config", "energy__get_preferences", "energy__update_preferences",
    "history__search_statistics", "repairs__get_issues", "repairs__start_fix_flow", "repairs__configure_fix_flow",
    "config__update_core_config", "config__start_flow", "config__configure_flow", "config__get_flows_in_progress",
    "hassio__get_apps",
})

# Admin tools Core added in 2027.1.
SINCE_2027_1 = frozenset({"config__get_entity_details"})


def _phoenix_tools() -> set[str]:
    """Every tool name Phoenix MCP publishes."""
    names: set[str] = set()
    for definitions in (_SYSTEM_TOOL_DEFS, _ENTITY_TOOL_DEFS, _NATIVE_TOOL_DEFS):
        for definition in (definitions.values() if isinstance(definitions, dict) else definitions):
            names.add(definition["name"] if isinstance(definition, dict) else definition)
    return names


def _context(user_id: str | None = None) -> ha_llm.LLMContext:
    return ha_llm.LLMContext(platform="phoenix_mcp", context=Context(user_id=user_id), language="en",
                             assistant="conversation", device_id=None)


@pytest.fixture
def admin_tools(hass: HomeAssistant) -> set[str]:
    """Every tool any installed component's LLM platform offers the admin API.

    Each platform is asked directly, as Home Assistant itself asks only the set-up ones. A log file
    is named, as the system log offers its raw log reader only off Supervisor with one.
    """
    hass.data[KEY_DATA_LOGGING] = str(Path(hass.config.config_dir) / "home-assistant.log")
    root = Path(homeassistant.components.__file__).parent
    names: set[str] = set()
    for platform in sorted(root.glob("*/llm.py")):
        module = importlib.import_module(f"homeassistant.components.{platform.parent.name}.llm")
        get_tools = getattr(module, "async_get_tools", None)
        result = get_tools(hass, _context(), ha_llm.LLM_API_HOME_ASSISTANT) if get_tools else None
        if result is not None:
            names.update(tool.name for tool in result.tools)
    return names


async def test_every_admin_tool_is_covered_or_explained(admin_tools):
    untriaged = sorted(admin_tools - set(COVERED) - set(ABSENT))
    assert not untriaged, (
        "the admin LLM API offers tools Phoenix MCP neither covers nor explains; "
        f"map them in COVERED or give a reason in ABSENT: {untriaged}"
    )


async def test_the_map_has_no_stale_entries(admin_tools):
    assert not set(COVERED) & set(ABSENT), "a tool is both covered and absent"
    assert all(reason.strip() for reason in ABSENT.values()), "every ABSENT entry needs a reason"
    gone = set(COVERED) | set(ABSENT)
    if (MAJOR_VERSION, MINOR_VERSION) < (2026, 12):
        gone -= SINCE_2026_12
    if (MAJOR_VERSION, MINOR_VERSION) < (2027, 1):
        gone -= SINCE_2027_1
    gone = sorted(gone - admin_tools)
    assert not gone, f"the map names tools the admin LLM API no longer offers: {gone}"
    ours = _phoenix_tools()
    missing = sorted({tool for tools in COVERED.values() for tool in tools} - ours)
    assert not missing, f"COVERED names Phoenix tools that do not exist: {missing}"
    published = sorted(set(ABSENT) & ours)
    assert not published, f"ABSENT names tools Phoenix now publishes: {published}"


async def test_the_collection_matches_home_assistants_own_api(hass: HomeAssistant, hass_admin_user, admin_tools):
    # Home Assistant's own route, for the components set up here, offers a subset of what the
    # direct collection found, so the collection cannot miss a tool by asking the wrong way.
    for domain in ("homeassistant", "llm", "search", "system_log"):
        assert await async_setup_component(hass, domain, {})
    await hass.async_block_till_done()
    api = await ha_llm.async_get_api(hass, ha_llm.LLM_API_HOME_ASSISTANT, _context(hass_admin_user.id))
    served = {tool.name for tool in api.tools}
    assert {"homeassistant__call_action", "search__search", "system_log__get_entries"} <= served
    assert served <= admin_tools
