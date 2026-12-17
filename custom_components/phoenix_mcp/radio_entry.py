"""Whether a radio's integration is running, judged by its config entries.

A component stays loaded after its entry is disabled or unloaded, until Home Assistant restarts, so
the component says nothing about the radio. An entry the operator disabled, or a discovery they
ignored, is no radio at all; an enabled entry that is not loaded is one nobody can read now, and the
reason is its state.
"""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant

_LABELS = {"zha": "ZHA", "zwave_js": "Z-Wave JS", "matter": "Matter", "mqtt": "MQTT"}
# What an entry in setup retry cannot reach, and what to check meanwhile.
RETRYING = {
    "zha": ("Home Assistant is not connected to the ZHA Zigbee adapter right now and keeps retrying. "
            "Check that the adapter is connected."),
    "zwave_js": ("Home Assistant is not connected to the Z-Wave JS server right now and keeps retrying. "
                 "Check that the Z-Wave JS server is running."),
    "matter": ("Home Assistant is not connected to the Matter server right now and keeps retrying. "
               "Check that the Matter server is running."),
    "mqtt": ("Home Assistant is not connected to the MQTT broker right now and keeps retrying. "
             "Check that the MQTT broker is running."),
}


def _enabled(hass: HomeAssistant, domain: str) -> list[Any]:
    return hass.config_entries.async_entries(domain, include_ignore=False, include_disabled=False)


def present(hass: HomeAssistant, domain: str) -> bool:
    """Whether the integration has an entry that is neither disabled nor an ignored discovery."""
    return bool(_enabled(hass, domain))


def loaded(hass: HomeAssistant, domain: str) -> bool:
    """Whether an enabled entry is loaded, so its radio can be read now."""
    return any(entry.state is ConfigEntryState.LOADED for entry in _enabled(hass, domain))


def unloaded_reason(hass: HomeAssistant, domain: str) -> str | None:
    """Why an enabled entry of the integration is not loaded, or None when every one is."""
    states = [entry.state for entry in _enabled(hass, domain) if entry.state is not ConfigEntryState.LOADED]
    if not states:
        return None
    if ConfigEntryState.SETUP_RETRY in states:
        return RETRYING[domain]
    label = _LABELS[domain]
    if ConfigEntryState.SETUP_IN_PROGRESS in states:
        return f"Home Assistant is still starting the {label} integration. Try again in a minute."
    return (f"Home Assistant has not loaded the {label} integration (state: {states[0].value}). "
            "Check it under Settings > Devices & services.")


def problem(hass: HomeAssistant, domain: str) -> str | None:
    """Why the integration's radio cannot be read now, or None when one of its entries is loaded."""
    if loaded(hass, domain):
        return None
    if (reason := unloaded_reason(hass, domain)) is not None:
        return reason
    if hass.config_entries.async_has_entries(domain, include_ignore=False):
        return f"The {_LABELS[domain]} integration is disabled in Home Assistant."
    return f"The {_LABELS[domain]} integration is not set up in Home Assistant."
