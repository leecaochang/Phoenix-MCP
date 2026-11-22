"""What the reviewing model is told about the home's own events, and in which timezone.

Outages are easy to misread without the restarts, reloads and log problems around them: a whole
Zigbee network dropping at once is a coordinator restart when an automation pressed its restart
button at that minute. The model gets Home Assistant's starts (and crashes), the automations that
restart or reload part of the system with when each last ran, and recent log problems, and every
time it reads is the home's local time, never UTC.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.health import control, triage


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
    payload, _ids = triage.triage_payload(hass, scan, {})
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
