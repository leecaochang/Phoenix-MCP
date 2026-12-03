"""What the reviewing model is told about the home's own events, and in which timezone.

Outages are easy to misread without the restarts, reloads and log problems around them: a whole
Zigbee network dropping at once is a coordinator restart when an automation pressed its restart
button at that minute. The model gets Home Assistant's starts (and crashes), the automations that
restart or reload part of the system with when each last ran, and recent log problems, and every
time it reads is the home's local time, never UTC. Nothing an exclusion covers is among them.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health import control, triage
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.sections import _replacement_pool, logs
from custom_components.phoenix_mcp.health.store import HealthSettings


async def test_every_time_the_model_reads_is_the_homes_local_time(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Asia/Bangkok")
    assert triage._scrub("2026-11-15T12:36:52.017408+00:00") == "2026-11-15T19:36+07:00"
    assert triage._scrub({"spells": [["2026-11-15T19:42:00+00:00", "2026-11-15T19:44:00+00:00"]]}) == {
        "spells": [["2026-11-16T02:42+07:00", "2026-11-16T02:44+07:00"]]}
    assert triage._scrub("Turned off at 12:00") == "Turned off at 12:00"


async def test_home_events_reach_the_model_scrubbed_and_local(hass: HomeAssistant):
    await hass.config.async_set_time_zone("Asia/Bangkok")
    scan = {"finished_at": "2026-11-22T05:00:00+00:00", "findings": [], "home_events": {
        "home_assistant_starts": [{"started": "2026-11-15T12:36:52+00:00", "previous_run_crashed": True}],
        "system_automations": [{"by": "Coordinator Restart", "services": ["presses Zigbee coordinator restart"],
                                "last_ran": "2026-11-21T19:42:34+00:00"}],
        "log_events": [{"logger": "zigpy", "level": "ERROR", "latest_occurred": "2026-11-21T19:42:40+00:00",
                        "message": "Lost connection to the coordinator; token=abc"}],
    }}
    payload, _ids = triage.merged(triage.triage_batches(hass, scan, {}), scan)
    events = payload["home_events"]
    assert payload["now"] == "2026-11-22T12:00+07:00"
    assert events["home_assistant_starts"] == [{"started": "2026-11-15T19:36+07:00", "previous_run_crashed": True}]
    assert events["system_automations"][0]["last_ran"] == "2026-11-22T02:42+07:00"
    assert "abc" not in str(events["log_events"])
    assert "home_events" in triage.TRIAGE_SYSTEM


def test_restarts_reloads_and_restart_buttons_are_system_actions():
    steps = control._steps([
        {"action": "homeassistant.restart"},
        {"if": [{"condition": "time"}], "then": [{"action": "button.press", "target": {"entity_id": ["button.hypervisor_vm_reboot"]}}]},
        {"action": "button.press", "target": {"entity_id": "button.zigbee_coordinator_restart"}},
        {"action": "button.press", "target": {"entity_id": "button.doorbell_chime"}},
        {"action": "zha.permit"},
        {"action": "light.turn_on", "target": {"entity_id": "light.porch"}},
    ])
    buttons = {"button.zigbee_coordinator_restart": "Zigbee coordinator restart", "button.hypervisor_vm_reboot": "Hypervisor VM Reboot"}
    assert control._system_calls(steps, buttons) == [
        "homeassistant.restart", "presses Hypervisor VM Reboot", "presses Zigbee coordinator restart", "zha.permit"]
    assert control._RESTART_WORDS.search("button.hypervisor_vm_reboot hypervisor vm reboot")
    for quiet in ("button.esp_factory_reset", "button.restarter_toy", "button.doorbell_chime"):
        assert not control._RESTART_WORDS.search(quiet), quiet


async def test_an_excluded_integrations_log_lines_stay_out_of_the_home_events(hass: HomeAssistant):
    """An exclusion skips an integration in the log section and in what the reviewer is told."""
    entries = {"entries": [
        {"logger": "homeassistant.components.private_int", "level": "ERROR", "occurrences": 3,
         "first_occurred": "2026-12-03T01:00:00+00:00", "latest_occurred": "2026-12-03T02:00:00+00:00",
         "messages": ["private_int failed for the nursery camera"]},
        {"logger": "homeassistant.components.zha", "level": "ERROR", "occurrences": 1,
         "first_occurred": "2026-12-03T01:00:00+00:00", "latest_occurred": "2026-12-03T02:00:00+00:00",
         "messages": ["zha coordinator lost"]}]}

    async def call(name, arguments):
        return entries if arguments.get("source") != "fault_log" else {}

    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {"integrations": ["private_int"]},
                      frozenset(), utcnow())
    findings = await logs(ctx, call)
    assert [finding.object_id for finding in findings] == ["zha"]
    sent = str(triage._scrub_events({"log_events": ctx.shared["log_events"]}))
    assert "nursery camera" not in sent and "zha coordinator lost" in sent


async def test_an_excluded_entity_is_never_offered_as_a_replacement(hass: HomeAssistant):
    """A broken reference's candidates, sent to the reviewer, leave out excluded entities."""
    hass.states.async_set("switch.nursery_camera_power", "on")
    hass.states.async_set("switch.garden_pump", "on")
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {"entities": ["switch.nursery_camera_power"]},
                      frozenset(), utcnow())
    ctx.readable = lambda entity_id: True
    ids = [entity_id for entity_id, _domain, _words in _replacement_pool(ctx)]
    assert ids == ["switch.garden_pump"]
