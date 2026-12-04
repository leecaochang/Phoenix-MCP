"""Persona templates cover every capability, use valid modes and round-trip."""

from __future__ import annotations

from custom_components.phoenix_mcp.const import (
    CAP_ALLOW,
    CAP_CONFIRM,
    CAP_DENY,
    CAPABILITY_NAMES,
    PERSONA_AUTOMATION_BUILDER,
    PERSONA_CUSTOM,
    PERSONA_DASHBOARD_DESIGNER,
    PERSONA_ESPHOME,
    PERSONA_MAINTENANCE,
    PERSONA_HOME_ADMIN,
    PERSONA_NAMES,
    PERSONA_NEW_USER,
    PERSONA_POWER_USER,
    PERSONA_READ_ONLY,
    PERSONA_VOICE_ASSISTANT,
)
from custom_components.phoenix_mcp.edition import (
    ALL_CONFIRM_AVAILABLE_CAPS, EDITION_CAPABILITY_NAMES,
)
from custom_components.phoenix_mcp.personas import (
    PERSONA_DEFINITIONS,
    detect_persona,
    get_persona_caps,
    matches_persona,
)


def test_all_personas_in_persona_names():
    """Every persona referenced in PERSONA_NAMES must have a definition or be custom."""
    expected_named = PERSONA_NAMES - {PERSONA_CUSTOM}
    assert set(PERSONA_DEFINITIONS.keys()) == expected_named


def test_every_persona_covers_every_cap():
    """Every persona defines every core capability and nothing else."""
    expected = set(CAPABILITY_NAMES)
    for name, mapping in PERSONA_DEFINITIONS.items():
        assert set(mapping.keys()) == expected, f"persona {name} cap set mismatch"


def test_frontend_presets_match_every_backend_capability_value():
    """The panel sends these overrides, so key-only parity cannot protect defaults."""
    import re
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "frontend_src/personas.ts").read_text()
    for persona, expected in PERSONA_DEFINITIONS.items():
        block = re.search(rf"\b{re.escape(persona)}:\s*\{{([^}}]+)\}}", source)
        assert block is not None, persona
        actual = dict(re.findall(r'"?(cap_\w+)"?\s*:\s*"(deny|allow|confirm)"', block[1]))
        # The literal lists core capabilities; personas.ts adds the edition's as Deny.
        assert actual == {cap: expected[cap] for cap in CAPABILITY_NAMES}, persona


def test_a_key_granted_an_edition_capability_matches_no_persona():
    """An edition capability is Deny in every persona, so granting one makes the key custom."""
    for name, mapping in PERSONA_DEFINITIONS.items():
        assert matches_persona(dict(mapping), name)
        for capability in EDITION_CAPABILITY_NAMES:
            assert not matches_persona({**mapping, capability: CAP_CONFIRM}, name)
            assert detect_persona({**mapping, capability: CAP_CONFIRM}) == PERSONA_CUSTOM


def test_persona_values_are_valid_modes():
    """Every persona value must be one of deny/allow/confirm."""
    valid = {CAP_DENY, CAP_ALLOW, CAP_CONFIRM}
    for name, mapping in PERSONA_DEFINITIONS.items():
        for cap, mode in mapping.items():
            assert mode in valid, f"persona {name} cap {cap} has invalid mode {mode!r}"


def test_confirm_only_used_on_confirm_eligible_caps():
    """A persona must not set confirm on a cap that does not support it."""
    for name, mapping in PERSONA_DEFINITIONS.items():
        for cap, mode in mapping.items():
            if mode == CAP_CONFIRM:
                assert cap in ALL_CONFIRM_AVAILABLE_CAPS, (
                    f"persona {name} sets {cap} to confirm but cap does not support it"
                )



class TestReadOnly:
    def test_no_writes(self):
        caps = get_persona_caps(PERSONA_READ_ONLY)
        assert caps["cap_automation_write"] == CAP_DENY
        assert caps["cap_script_write"] == CAP_DENY
        assert caps["cap_restart"] == CAP_DENY
        assert caps["cap_physical_control"] == CAP_DENY

    def test_reads_allowed(self):
        caps = get_persona_caps(PERSONA_READ_ONLY)
        assert caps["cap_config_read"] == CAP_ALLOW
        assert caps["cap_log_read"] == CAP_ALLOW
        assert caps["cap_template_render"] == CAP_ALLOW

    def test_broadcast_denied(self):
        caps = get_persona_caps(PERSONA_READ_ONLY)
        assert caps["cap_broadcast"] == CAP_DENY


class TestVoiceAssistant:
    def test_physical_is_confirm(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert caps["cap_physical_control"] == CAP_CONFIRM

    def test_no_writes(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert caps["cap_automation_write"] == CAP_DENY
        assert caps["cap_script_write"] == CAP_DENY
        assert caps["cap_restart"] == CAP_DENY

    def test_broadcast_allowed(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert caps["cap_broadcast"] == CAP_ALLOW


class TestAutomationBuilder:
    def test_writes_allowed(self):
        caps = get_persona_caps(PERSONA_AUTOMATION_BUILDER)
        assert caps["cap_automation_write"] == CAP_ALLOW
        assert caps["cap_script_write"] == CAP_ALLOW

    def test_restart_is_confirm(self):
        caps = get_persona_caps(PERSONA_AUTOMATION_BUILDER)
        assert caps["cap_restart"] == CAP_CONFIRM

    def test_physical_is_confirm(self):
        caps = get_persona_caps(PERSONA_AUTOMATION_BUILDER)
        assert caps["cap_physical_control"] == CAP_CONFIRM


class TestPowerUser:
    def test_restart_is_confirm(self):
        """The higher persona is never the stricter one about restarts."""
        caps = get_persona_caps(PERSONA_POWER_USER)
        assert caps["cap_restart"] == CAP_CONFIRM

    def test_physical_remains_confirm(self):
        """Power user keeps physical control gated.

        Door locks and alarm changes are high-cost surprises.
        """
        caps = get_persona_caps(PERSONA_POWER_USER)
        assert caps["cap_physical_control"] == CAP_CONFIRM


class TestDashboardDesigner:
    def test_dashboard_write_allowed(self):
        caps = get_persona_caps(PERSONA_DASHBOARD_DESIGNER)
        assert caps["cap_lovelace_write"] == CAP_ALLOW

    def test_theme_and_card_files_are_readable(self):
        caps = get_persona_caps(PERSONA_DASHBOARD_DESIGNER)
        assert caps["cap_filesystem"] == CAP_ALLOW

    def test_no_device_control_or_config_authoring(self):
        caps = get_persona_caps(PERSONA_DASHBOARD_DESIGNER)
        assert caps["cap_physical_control"] == CAP_DENY
        assert caps["cap_automation_write"] == CAP_DENY
        assert caps["cap_script_write"] == CAP_DENY


class TestMaintenance:
    def test_backup_allowed(self):
        caps = get_persona_caps(PERSONA_MAINTENANCE)
        assert caps["cap_backup"] == CAP_ALLOW

    def test_restart_is_confirm(self):
        caps = get_persona_caps(PERSONA_MAINTENANCE)
        assert caps["cap_restart"] == CAP_CONFIRM

    def test_diagnostics_allowed_no_authoring(self):
        caps = get_persona_caps(PERSONA_MAINTENANCE)
        assert caps["cap_diagnostics"] == CAP_ALLOW
        assert caps["cap_automation_write"] == CAP_DENY
        assert caps["cap_lovelace_write"] == CAP_DENY


class TestGetPersonaCaps:
    def test_returns_none_for_custom(self):
        assert get_persona_caps(PERSONA_CUSTOM) is None

    def test_returns_none_for_unknown(self):
        assert get_persona_caps("not_a_persona") is None

    def test_returns_dict_for_named(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert isinstance(caps, dict)
        assert len(caps) == len(CAPABILITY_NAMES)


class TestMatchesPersona:
    def test_exact_match(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert matches_persona(caps, PERSONA_VOICE_ASSISTANT) is True

    def test_one_diverged_cap_returns_false(self):
        caps = dict(get_persona_caps(PERSONA_VOICE_ASSISTANT))
        caps["cap_automation_write"] = CAP_ALLOW  # diverged
        assert matches_persona(caps, PERSONA_VOICE_ASSISTANT) is False

    def test_custom_never_matches(self):
        caps = get_persona_caps(PERSONA_VOICE_ASSISTANT)
        assert matches_persona(caps, PERSONA_CUSTOM) is False


class TestDetectPersona:
    def test_round_trip_each_persona(self):
        # Every named preset must be recognized from its own caps, otherwise
        # applying it would silently flip the access key to "custom".
        for name in PERSONA_DEFINITIONS:
            if name == "home_companion":
                continue  # Delegation requires an explicit persona selection.
            caps = get_persona_caps(name)
            assert detect_persona(caps) == name, f"{name} did not round-trip"

    def test_new_user_is_detected_not_custom(self):
        assert detect_persona(get_persona_caps(PERSONA_NEW_USER)) == PERSONA_NEW_USER

    def test_returns_custom_for_unmatched(self):
        all_allow = {cap: CAP_ALLOW for cap in CAPABILITY_NAMES}
        # all-allow is power_user EXCEPT physical_control which is confirm there.
        # So all-allow is custom.
        assert detect_persona(all_allow) == PERSONA_CUSTOM

    def test_returns_custom_for_empty(self):
        assert detect_persona({}) == PERSONA_CUSTOM


class TestEsphome:
    """The esphome persona is a narrow template for device work."""

    def test_reads_and_builds_and_flashes_only_with_approval(self):
        caps = get_persona_caps(PERSONA_ESPHOME)
        writable = {c for c, m in caps.items() if m != CAP_DENY and c.endswith("_write")}
        assert writable == set()
        assert caps["cap_esphome_yaml"] == CAP_ALLOW
        assert caps["cap_esphome_flash"] == CAP_CONFIRM
        # No device control and no HA config authoring: this access key reads and
        # builds device files and flashes with approval; it does not operate the house.
        assert caps["cap_physical_control"] == CAP_DENY
        assert caps["cap_yaml_edit"] == CAP_DENY
        assert caps["cap_filesystem"] == CAP_DENY
        assert caps["cap_restart"] == CAP_DENY

    def test_diagnostic_reads_allowed(self):
        caps = get_persona_caps(PERSONA_ESPHOME)
        for cap in ("cap_config_read", "cap_search", "cap_registry_read",
                    "cap_diagnostics", "cap_log_read"):
            assert caps[cap] == CAP_ALLOW, cap

    def test_detected_from_its_own_caps(self):
        assert detect_persona(get_persona_caps(PERSONA_ESPHOME)) == PERSONA_ESPHOME


class TestEsphomeCapDefaults:
    def test_no_other_persona_grants_esphome_yaml(self):
        """Only home_admin and esphome may read and build device YAML.

        A new cap must not silently widen an existing persona; every other preset
        stays at deny so applying a familiar persona never grants device-file access.
        """
        granted = {
            name for name, caps in PERSONA_DEFINITIONS.items()
            if caps["cap_esphome_yaml"] != CAP_DENY
        }
        assert granted == {PERSONA_HOME_ADMIN, PERSONA_ESPHOME}
