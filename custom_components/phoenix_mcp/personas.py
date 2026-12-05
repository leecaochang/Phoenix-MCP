"""Hardcoded persona presets for Phoenix MCP access keys.

Personas seed the capability matrix when an admin selects them. After applying,
the admin may override individual caps; the access key's persona field records
which preset was applied. Home Companion additionally enforces delegated access;
ordinary persona labels are not authorization.

Adding a new capability requires extending every persona in PERSONA_DEFINITIONS;
_validate_definitions fails at import otherwise.
"""

from __future__ import annotations

from .const import (
    CAP_ALLOW,
    CAP_CONFIRM,
    CAP_DENY,
    CAPABILITY_NAMES,
    PERSONA_AUTOMATION_BUILDER,
    PERSONA_CUSTOM,
    PERSONA_HOME_COMPANION,
    PERSONA_DASHBOARD_DESIGNER,
    PERSONA_ESPHOME,
    PERSONA_HOME_ADMIN,
    PERSONA_MAINTENANCE,
    PERSONA_NEW_USER,
    PERSONA_POWER_USER,
    PERSONA_READ_ONLY,
    PERSONA_VOICE_ASSISTANT,
)
from .edition import EDITION, EDITION_CAPABILITY_NAMES

PERSONA_DEFINITIONS: dict[str, dict[str, str]] = {
    PERSONA_HOME_COMPANION: {name: CAP_ALLOW if name in {"cap_search", "cap_registry_read"}
                             else CAP_CONFIRM if name == "cap_physical_control" else CAP_DENY
                             for name in CAPABILITY_NAMES},
    PERSONA_NEW_USER: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_DENY,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_DENY,
        "cap_diagnostics": CAP_DENY,
        "cap_broadcast": CAP_DENY,
        "cap_notify": CAP_DENY,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_CONFIRM,
        "cap_restart": CAP_DENY,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_READ_ONLY: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_ALLOW,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_DENY,
        "cap_notify": CAP_DENY,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_DENY,
        "cap_restart": CAP_DENY,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_VOICE_ASSISTANT: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_DENY,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_DENY,
        "cap_diagnostics": CAP_DENY,
        "cap_broadcast": CAP_ALLOW,
        "cap_notify": CAP_CONFIRM,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_CONFIRM,
        "cap_restart": CAP_DENY,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_AUTOMATION_BUILDER: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_ALLOW,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_ALLOW,
        "cap_notify": CAP_CONFIRM,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_ALLOW,
        "cap_script_write": CAP_ALLOW,
        "cap_blueprint_write": CAP_ALLOW,
        "cap_scene_write": CAP_ALLOW,
        "cap_helper_write": CAP_ALLOW,
        "cap_calendar_write": CAP_ALLOW,
        "cap_physical_control": CAP_CONFIRM,
        "cap_restart": CAP_CONFIRM,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_POWER_USER: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_ALLOW,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_ALLOW,
        "cap_notify": CAP_CONFIRM,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_ALLOW,
        "cap_script_write": CAP_ALLOW,
        "cap_blueprint_write": CAP_ALLOW,
        "cap_scene_write": CAP_ALLOW,
        "cap_helper_write": CAP_ALLOW,
        "cap_calendar_write": CAP_ALLOW,
        "cap_physical_control": CAP_CONFIRM,
        "cap_restart": CAP_CONFIRM,
        "cap_integration_write": CAP_CONFIRM,
        "cap_integration_reconfigure": CAP_CONFIRM,
        "cap_lovelace_write": CAP_CONFIRM,
        "cap_registry_write": CAP_CONFIRM,
        "cap_radio_write": CAP_CONFIRM,
        "cap_energy_write": CAP_CONFIRM,
        "cap_statistics_write": CAP_CONFIRM,
        "cap_dashboard_resources": CAP_CONFIRM,
        "cap_backup": CAP_CONFIRM,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_HOME_ADMIN: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_ALLOW,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_ALLOW,
        "cap_notify": CAP_CONFIRM,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_ALLOW,
        "cap_script_write": CAP_ALLOW,
        "cap_blueprint_write": CAP_ALLOW,
        "cap_scene_write": CAP_ALLOW,
        "cap_helper_write": CAP_ALLOW,
        "cap_calendar_write": CAP_ALLOW,
        "cap_physical_control": CAP_CONFIRM,
        "cap_restart": CAP_CONFIRM,
        "cap_integration_write": CAP_CONFIRM,
        "cap_integration_reconfigure": CAP_CONFIRM,
        "cap_lovelace_write": CAP_CONFIRM,
        "cap_registry_write": CAP_CONFIRM,
        "cap_radio_write": CAP_CONFIRM,
        "cap_energy_write": CAP_CONFIRM,
        "cap_statistics_write": CAP_CONFIRM,
        "cap_dashboard_resources": CAP_CONFIRM,
        "cap_backup": CAP_CONFIRM,
        "cap_filesystem": CAP_ALLOW,
        "cap_esphome_yaml": CAP_ALLOW,
        # Denied even for this general-purpose administrator: flashing firmware is
        # a specialist action that can leave a device unreachable, so it is granted
        # on purpose (the esphome persona) rather than inherited.
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_CONFIRM,
    },
    PERSONA_DASHBOARD_DESIGNER: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_DENY,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_DENY,
        "cap_diagnostics": CAP_DENY,
        "cap_broadcast": CAP_DENY,
        "cap_notify": CAP_DENY,
        "cap_service_response": CAP_DENY,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_DENY,
        "cap_restart": CAP_DENY,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_ALLOW,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_CONFIRM,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_CONFIRM,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_ALLOW,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_MAINTENANCE: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_ALLOW,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_ALLOW,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_DENY,
        "cap_notify": CAP_DENY,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_DENY,
        "cap_restart": CAP_CONFIRM,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_CONFIRM,
        "cap_radio_write": CAP_CONFIRM,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_CONFIRM,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_ALLOW,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_DENY,
        "cap_esphome_flash": CAP_DENY,
        "cap_yaml_edit": CAP_DENY,
    },
    PERSONA_ESPHOME: {
        "cap_config_read": CAP_ALLOW,
        "cap_camera_read": CAP_DENY,
        "cap_template_render": CAP_DENY,
        "cap_log_read": CAP_ALLOW,
        "cap_log_control": CAP_DENY,
        "cap_search": CAP_ALLOW,
        "cap_registry_read": CAP_ALLOW,
        "cap_traces": CAP_DENY,
        "cap_diagnostics": CAP_ALLOW,
        "cap_broadcast": CAP_DENY,
        "cap_notify": CAP_DENY,
        "cap_service_response": CAP_ALLOW,
        "cap_automation_write": CAP_DENY,
        "cap_script_write": CAP_DENY,
        "cap_blueprint_write": CAP_DENY,
        "cap_scene_write": CAP_DENY,
        "cap_helper_write": CAP_DENY,
        "cap_calendar_write": CAP_DENY,
        "cap_physical_control": CAP_DENY,
        "cap_restart": CAP_DENY,
        "cap_integration_write": CAP_DENY,
        "cap_integration_reconfigure": CAP_DENY,
        "cap_lovelace_write": CAP_DENY,
        "cap_registry_write": CAP_DENY,
        "cap_radio_write": CAP_DENY,
        "cap_energy_write": CAP_DENY,
        "cap_statistics_write": CAP_DENY,
        "cap_dashboard_resources": CAP_DENY,
        "cap_backup": CAP_DENY,
        "cap_filesystem": CAP_DENY,
        "cap_esphome_yaml": CAP_ALLOW,
        "cap_esphome_flash": CAP_CONFIRM,
        "cap_yaml_edit": CAP_DENY,
    },
}


def _validate_definitions() -> None:
    """Ensure every persona defines a value for every capability.

    Called at import time so missing entries fail fast in development.
    """
    expected = set(CAPABILITY_NAMES)
    for name, mapping in PERSONA_DEFINITIONS.items():
        missing = expected - mapping.keys()
        extra = mapping.keys() - expected
        if missing:
            raise RuntimeError(
                f"Persona {name!r} is missing capabilities: {sorted(missing)}"
            )
        if extra:
            raise RuntimeError(
                f"Persona {name!r} references unknown capabilities: {sorted(extra)}"
            )


_validate_definitions()


def get_persona_caps(persona: str) -> dict[str, str] | None:
    """Return {cap name: mode} for a named persona, edition capabilities included, or None for custom/unknown."""
    core = PERSONA_DEFINITIONS.get(persona) if persona != PERSONA_CUSTOM else None
    return None if core is None else {**core, **persona_edition_caps(persona)}


def persona_edition_caps(persona: str) -> dict[str, str]:
    """The mode of every edition capability under a persona: what the edition grants it, else Deny."""
    granted = EDITION.persona_caps.get(persona, {})
    return {cap: granted.get(cap, CAP_DENY) for cap in EDITION_CAPABILITY_NAMES}


def matches_persona(access_key_caps: dict[str, str], persona: str) -> bool:
    """Check whether an access key's current cap values exactly match a persona's defaults.

    Personas list the core capabilities; the edition says which of its own a persona grants
    (EDITION.persona_caps), and every other edition capability is Deny in it.
    """
    expected = get_persona_caps(persona)
    if expected is None:
        return False
    return all(access_key_caps.get(cap, CAP_DENY) == mode for cap, mode in expected.items())


def detect_persona(access_key_caps: dict[str, str]) -> str:
    """Identify which persona an access key's current caps match.

    Returns PERSONA_CUSTOM without an exact match. PERSONA_HOME_COMPANION is never inferred.
    """
    for name in (
        PERSONA_NEW_USER,
        PERSONA_READ_ONLY,
        PERSONA_VOICE_ASSISTANT,
        PERSONA_DASHBOARD_DESIGNER,
        PERSONA_MAINTENANCE,
        PERSONA_ESPHOME,
        PERSONA_AUTOMATION_BUILDER,
        PERSONA_POWER_USER,
        PERSONA_HOME_ADMIN,
    ):
        if matches_persona(access_key_caps, name):
            return name
    return PERSONA_CUSTOM
