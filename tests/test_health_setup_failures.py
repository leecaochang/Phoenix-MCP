"""Integrations that could not be set up at all, and log lines filed under the integration they name.

An entry whose integration never loaded (its files missing or unreadable) stays "not loaded" with no
error state, repair or log line, so the check reads the entry and the loaded components. An integration
set up from YAML that failed leaves its name in Home Assistant's setup error list. Home Assistant's own
setup and loader lines name the integration in the message, and every warning is reported.
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntryState
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings


def _ctx(hass) -> ScanContext:
    data = SimpleNamespace(health_store=SimpleNamespace(first_seen={}))
    return ScanContext(hass, data, MagicMock(), HealthSettings(), {}, frozenset(), utcnow())


def _broken(findings) -> dict[str, dict]:
    return {f.object_id: f for f in findings if f.problem == "integration_broken"}


async def test_an_entry_whose_integration_never_loaded_cannot_be_set_up(hass):
    gone = MockConfigEntry(domain="truncated_install", title="Truncated", state=ConfigEntryState.NOT_LOADED)
    gone.add_to_hass(hass)
    ignored = MockConfigEntry(domain="ignored_thing", source=SOURCE_IGNORE, state=ConfigEntryState.NOT_LOADED)
    ignored.add_to_hass(hass)
    unloaded = MockConfigEntry(domain="loaded_domain", state=ConfigEntryState.NOT_LOADED)
    unloaded.add_to_hass(hass)
    hass.config.components.add("loaded_domain")
    found = _broken(await sections.integrations(_ctx(hass)))
    assert set(found) == {gone.entry_id}
    finding = found[gone.entry_id]
    assert finding.params["state"] == "not_set_up" and finding.severity == "high"
    # Its files cannot be read, so starting it again cannot help.
    assert finding.manual == "reinstall_integration" and finding.fix is None
    assert finding.evidence["reason"] == sections._NOT_FOUND_REASON


async def test_an_integration_that_is_found_but_never_started_offers_a_reload(hass):
    entry = MockConfigEntry(domain="sun", state=ConfigEntryState.NOT_LOADED)
    entry.add_to_hass(hass)
    assert "sun" not in hass.config.components
    ctx = _ctx(hass)
    ctx.data.health_store.first_seen[f"entry|{entry.entry_id}|not_set_up"] = (utcnow() - timedelta(days=1)).isoformat()
    finding = _broken(await sections.integrations(ctx))[entry.entry_id]
    assert finding.fix == {"kind": "reload_integration", "tool": "reload_integration", "target": entry.entry_id}
    assert finding.evidence["reason"] == sections._NOT_SET_UP_REASON


async def test_an_integration_found_but_not_set_up_waits_out_the_grace(hass):
    # Home Assistant runs once start-up passes its wait, while a slow integration may still be setting up.
    entry = MockConfigEntry(domain="sun", state=ConfigEntryState.NOT_LOADED)
    entry.add_to_hass(hass)
    ctx = _ctx(hass)
    assert entry.entry_id not in _broken(await sections.integrations(ctx))
    grace = timedelta(minutes=ctx.settings.offline_grace_minutes)
    ctx.data.health_store.first_seen[f"entry|{entry.entry_id}|not_set_up"] = (utcnow() - grace * 2).isoformat()
    assert entry.entry_id in _broken(await sections.integrations(ctx))


async def test_a_failed_yaml_setup_is_reported_until_it_loads(hass):
    MockConfigEntry(domain="has_entry", state=ConfigEntryState.LOADED).add_to_hass(hass)
    hass.config.components.add("has_entry")
    hass.config.components.add("fixed_since")
    hass.data[sections._SETUP_ERRORS_KEY] = {
        "broken_yaml": None, "broken_yaml.sensor": None, "fixed_since": None, "has_entry": None,
    }
    found = _broken(await sections.integrations(_ctx(hass)))
    assert set(found) == {"broken_yaml"}
    finding = found["broken_yaml"]
    assert finding.object_kind == "integration" and finding.params["state"] == "yaml_setup_error"
    assert finding.evidence["failed"] == ["broken_yaml", "broken_yaml.sensor"]


@pytest.mark.parametrize(("logger", "message", "integration"), [
    ("homeassistant.setup", "Setup failed for custom integration 'uix': Integration not found.", "uix"),
    ("homeassistant.setup", "Setup failed for 'zha': Invalid config.", "zha"),
    ("homeassistant.setup", "Unable to set up dependencies of 'garden_hub'. Setup failed for dependencies: x", "garden_hub"),
    ("homeassistant.setup", "Unable to prepare setup for platform 'template.sensor': boom", "template"),
    ("homeassistant.setup", "Error during setup of component mqtt: boom", "mqtt"),
    ("homeassistant.loader", "Error parsing manifest.json file at /config/custom_components/uix/manifest.json: x", "uix"),
    ("homeassistant.config_entries", "Error setting up entry Kitchen for hue", "hue"),
    ("homeassistant.helpers.frame", "Detected that custom integration 'solarman' sets `DeviceInfo`", "solarman"),
    ("homeassistant.helpers.translation", "Failed to load integration for translation: Integration 'water_softener' not found.", "water_softener"),
    ("homeassistant.util.loop", "Detected blocking call to open with args ('/x',) inside the event loop by custom integration "
     "'garden_hub' at custom_components/garden_hub/hub.py, line 3: open(x) (offender: /x.py, line 1: y), please report", "garden_hub"),
    ("homeassistant.util.loop", "Detected blocking call to sleep with args (1,) inside the event loop by integration 'zha' at x", "zha"),
    ("homeassistant.util.loop", "Detected blocking call to open with args ('/x',) in /config/custom_components/uix/a.py, "
     "line 3: open(x) inside the event loop; This is causing stability issues.", "uix"),
    ("homeassistant.util.loop", "Detected blocking call to open with args ('/x',) in /usr/lib/python3.14/a.py, line 3: x "
     "inside the event loop; This is causing stability issues.", "homeassistant"),
    ("homeassistant.setup", "Something else entirely", "homeassistant"),
    ("homeassistant.components.mqtt.client", "Disconnected", "mqtt"),
    ("custom_components.uix.frontend", "boom", "uix"),
])
def test_a_setup_line_is_filed_under_the_integration_it_names(logger, message, integration):
    assert sections._integration_of(logger, message) == integration


async def test_a_single_warning_is_reported(hass):
    async def call(name, args):
        if args.get("source") == "fault_log":
            return {}
        return {"entries": [{"logger": "custom_components.uix", "level": "WARNING", "occurrences": 1,
                             "messages": ["Slow response"]}]}
    findings = await sections.logs(_ctx(hass), call)
    assert [(f.problem, f.object_id) for f in findings] == [("log_warnings", "uix")]


def test_the_panel_translates_the_reasons_steps_and_names_health_writes():
    """The panel knows each by the exact text or code stored here; one it misses shows in English, or as no step."""
    root = Path(__file__).resolve().parents[1]
    names = (root / "frontend_src" / "utils" / "health_names.ts").read_text(encoding="utf-8")
    view = (root / "frontend_src" / "views" / "HealthView.tsx").read_text(encoding="utf-8")
    for reason in (sections._NOT_FOUND_REASON, sections._NOT_SET_UP_REASON):
        assert f'"{reason}"' in names
    health = "\n".join(path.read_text(encoding="utf-8")
                       for path in sorted((root / "custom_components" / "phoenix_mcp" / "health").glob("*.py")))
    steps = set(re.findall(r'\bmanual="(\w+)"', health)) | set(sections._BACKUP_STEPS.values())
    table = view[view.index("const MANUAL_KEYS"):]
    known = set(re.findall(r"^  (\w+): \"", table[:table.index("\n};")], re.M)) | {"open_in_ha"}
    assert {"zha_backup", "limit_proxies", "use_https"} <= steps and steps <= known, steps - known
    # A part of the system Phoenix names itself; Home Assistant and the radio networks keep their own names.
    named = set(re.findall(r'(?:"system"|SYSTEM), "(\w+)",\s+"([A-Z][^"]*)"', health))
    own = {object_id for object_id, name in named if name not in {"Home Assistant", "ZHA", "Thread", "Matter", "Zigbee2MQTT"}}
    assert {"disk_wear", "backup_storage", "zwave_controller"} <= own
    assert own <= set(re.findall(r"^  (\w+): \"health\.name", names, re.M)), own


async def test_the_store_keeps_the_newest_first_seen_times():
    from unittest.mock import AsyncMock

    from custom_components.phoenix_mcp.health.store import _MAX_REVIEWS, HealthStore

    store = HealthStore()
    store._store = SimpleNamespace(async_load=AsyncMock(return_value={
        "first_seen": {f"key{index}": "2026-01-01T00:00:00+00:00" for index in range(_MAX_REVIEWS + 5)}}))
    await store.async_load()
    assert len(store.first_seen) == _MAX_REVIEWS
    assert f"key{_MAX_REVIEWS + 4}" in store.first_seen and "key0" not in store.first_seen
