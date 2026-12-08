"""Tests for the ESPHome MCP tools (fleet status, device YAML reads and history)."""

from __future__ import annotations

import json
import os
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.esphome_builder import BuilderResult
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.tools import esphome
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.tools.esphome import esphome_availability
from custom_components.phoenix_mcp.const import DOMAIN, VERSION_STORAGE_VERSION
from custom_components.phoenix_mcp.rules import GlobalRules
from custom_components.phoenix_mcp.version_store import VersionRecord, VersionStore
from custom_components.phoenix_mcp.policy_engine import resolve_esphome_user_service
from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree
from tests.runtime_fixtures import DEVICE_YAML, FakeBuilder, esphome_access_key as _access_key, esphome_call as _call, esphome_device_info as _device_info, esphome_entry as _esphome_entry, esphome_json as _json, esphome_runtime as _runtime, esphome_yaml_access_key as _yaml_access_key

_DASHBOARD_PATCH = "custom_components.phoenix_mcp.tools.esphome._esphome_dashboard"


def _user_service(name="transmit_raw", args=(("timings", "INT_ARRAY"), ("repeats", "INT"))):
    return SimpleNamespace(
        name=name,
        args=[SimpleNamespace(name=n, type=SimpleNamespace(name=t)) for n, t in args],
    )


def _dashboard(data=None, last_update_success=True):
    return SimpleNamespace(data=data or {}, last_update_success=last_update_success)


class TestOverviewGating:
    async def test_cap_denied(self, hass):
        content, outcome, resource = await _call(
            "get_esphome_overview", {}, _access_key(cap_diagnostics="deny"), hass)
        assert outcome == "denied"
        assert resource == "get_esphome_overview"
        assert "Forbidden" in content["content"][0]["text"]

    async def test_no_esphome_entries(self, hass):
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, outcome, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["count"] == 0
        assert body["devices"] == []


class TestOverviewScoping:
    async def test_device_with_no_accessible_entity_is_absent(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("light.other_thing",), runtime=_runtime())
        access_key = _access_key(permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="GREEN")}))
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, access_key, hass)
        assert _json(content)["count"] == 0

    async def test_accessible_device_is_present_with_count(self, hass, esphome_entries):
        _esphome_entry(
            hass, esphome_entries,
            entity_ids=("sensor.rf_blaster1_rssi", "sensor.rf_blaster1_uptime"),
            runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        body = _json(content)
        assert body["count"] == 1
        assert body["devices"][0]["accessible_entity_count"] == 2
        assert body["devices"][0]["name"] == "rf-blaster1"
        # HA's own value, not the enum's repr ("ConfigEntryState.LOADED").
        assert body["devices"][0]["state"] == "loaded"


class TestOverviewUnloadedEntries:
    async def test_unloaded_entry_does_not_raise_and_stays_minimal(self, hass, esphome_entries):
        # runtime_data is deleted on unload; reading it would raise AttributeError.
        _esphome_entry(hass, esphome_entries, state=ConfigEntryState.NOT_LOADED, runtime=None,
                             title="Bluetooth Proxy Steve Office")
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, outcome, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert outcome == "allowed"
        device = _json(content)["devices"][0]
        assert device["loaded"] is False
        assert device["state"] == "not_loaded"
        assert device["title"] == "Bluetooth Proxy Steve Office"
        assert "esphome_version" not in device
        assert "available" not in device

    async def test_unloaded_entry_never_reports_live_fields(self, hass, esphome_entries):
        # A non-loaded entry can still carry runtime_data (setup that failed
        # after populating it, or a later state change). The LOADED guard is
        # what stops stale live data being reported as current.
        _esphome_entry(hass, esphome_entries, state=ConfigEntryState.SETUP_ERROR,
                       runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        device = _json(content)["devices"][0]
        assert device["loaded"] is False
        assert device["state"] == "setup_error"
        assert "available" not in device
        assert "esphome_version" not in device
        assert "name" not in device

    async def test_unloaded_entry_still_counted_against_the_tree(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("light.not_mine",),
                             state=ConfigEntryState.NOT_LOADED, runtime=None)
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert _json(content)["count"] == 0


class TestOverviewSecurityPins:
    async def test_no_mac_address_anywhere(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        raw = content["content"][0]["text"]
        assert "AA:BB:CC:DD:EE:FF" not in raw
        assert "AA:BB:CC:DD:EE:00" not in raw
        assert "mac_address" not in raw

    async def test_entry_data_never_read(self, hass, esphome_entries):
        # The real entry.data carries the noise PSK and host; the tool must never
        # read it, so a leak here would show up verbatim in the response.
        _esphome_entry(hass, esphome_entries, runtime=_runtime(),
                       data={"noise_psk": "SUPERSECRETPSK=", "host": "192.168.1.55"})
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        raw = content["content"][0]["text"]
        assert "SUPERSECRETPSK=" not in raw
        assert "192.168.1.55" not in raw

    async def test_dashboard_address_is_not_disclosed(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        dash = _dashboard({"rf-blaster1": {
            "configuration": "rf-blaster1.yaml", "current_version": "2026.6.0",
            "deployed_version": "2026.6.0", "target_platform": "ESP32",
            "address": "rf-blaster1.local", "web_port": 80,
        }})
        with patch(_DASHBOARD_PATCH, return_value=dash):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        raw = content["content"][0]["text"]
        assert "rf-blaster1.local" not in raw
        assert "rf-blaster1.yaml" in raw


class TestOverviewDashboard:
    async def test_absent_dashboard_warns(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        body = _json(content)
        assert any("Device Builder is not available" in w for w in body["warnings"])
        assert "device_builder" not in body["devices"][0]

    async def test_stale_dashboard_warns_but_still_reports(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        dash = _dashboard({"rf-blaster1": {"configuration": "rf-blaster1.yaml",
                                           "current_version": "2026.7.0"}},
                          last_update_success=False)
        with patch(_DASHBOARD_PATCH, return_value=dash):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        body = _json(content)
        assert any("unreachable at its last refresh" in w for w in body["warnings"])
        assert body["devices"][0]["device_builder"]["configuration"] == "rf-blaster1.yaml"

    async def test_update_available_true_when_versions_differ(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(_device_info(esphome_version="2026.6.0")))
        dash = _dashboard({"rf-blaster1": {"configuration": "rf-blaster1.yaml",
                                           "current_version": "2026.7.0"}})
        with patch(_DASHBOARD_PATCH, return_value=dash):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert _json(content)["devices"][0]["device_builder"]["update_available"] is True

    async def test_update_available_false_when_versions_match(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(_device_info(esphome_version="2026.7.0")))
        dash = _dashboard({"rf-blaster1": {"configuration": "rf-blaster1.yaml",
                                           "current_version": "2026.7.0"}})
        with patch(_DASHBOARD_PATCH, return_value=dash):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert _json(content)["devices"][0]["device_builder"]["update_available"] is False

    async def test_hidden_configurations_do_not_affect_visible_counts(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        dash = _dashboard({
            "rf-blaster1": {"configuration": "rf-blaster1.yaml", "current_version": "2026.7.0"},
            "rf-blaster3": {"configuration": "rf-blaster3.yaml", "current_version": "2026.7.0"},
            "doorbell": {"configuration": "esphome-web-31fca4.yaml", "current_version": "2026.7.0"},
        })
        with patch(_DASHBOARD_PATCH, return_value=dash):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        raw = content["content"][0]["text"]
        assert "unmapped_configurations" not in _json(content)
        assert _json(content)["count"] == 1
        assert "rf-blaster3" not in raw
        assert "esphome-web-31fca4.yaml" not in raw


class TestOverviewBluetoothProxy:
    async def test_slot_counts_reported(self, hass, esphome_entries):
        bt = SimpleNamespace(available=True, ble_connections_free=2, ble_connections_limit=3)
        _esphome_entry(hass, esphome_entries, runtime=_runtime(bluetooth_device=bt))
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert _json(content)["devices"][0]["bluetooth_proxy"] == {
            "available": True, "connections_free": 2, "connections_limit": 3}

    async def test_absent_when_not_a_proxy(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert "bluetooth_proxy" not in _json(content)["devices"][0]


class TestUserServiceDispatch:
    """esphome.<device>_<action>: no entity target, device write scope authorizes."""

    async def _register(self, hass, name="rf_blaster1_transmit_raw"):
        calls: list = []

        async def _handler(call):
            calls.append(call)

        hass.services.async_register("esphome", name, _handler)
        return calls

    async def test_dispatched_with_bare_service_data(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        calls = await self._register(hass)
        content, outcome, _ = await _call(
            "call_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw",
             "service_data": {"timings": [1, 2, 3], "repeats": 2}},
            _access_key(), hass)
        assert outcome == "allowed"
        # A device action changes no entity, so there is nothing to read back.
        assert _json(content)["success"] is True and _json(content)["verified"] is None
        assert len(calls) == 1
        # Target flattening must NOT apply: the device-declared schema has no
        # entity_id field and voluptuous would reject the call outright.
        assert "entity_id" not in calls[0].data
        assert calls[0].data == {"timings": [1, 2, 3], "repeats": 2}

    async def test_read_only_access_key_refused(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        calls = await self._register(hass)
        access_key = _access_key(permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="YELLOW")}))
        content, outcome, _ = await _call(
            "call_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw", "service_data": {}},
            access_key, hass)
        assert outcome == "denied"
        assert "Forbidden" in content["content"][0]["text"]
        assert calls == []

    async def test_stale_service_with_no_loaded_owner_refused(self, hass, esphome_entries):
        # The esphome integration never removes its dynamically registered
        # services on unload, so a registered service can outlive its device.
        calls = await self._register(hass, "ghost_device_transmit_raw")
        content, outcome, _ = await _call(
            "call_service",
            {"domain": "esphome", "service": "ghost_device_transmit_raw", "service_data": {}},
            _access_key(), hass)
        assert outcome == "denied"
        assert "Forbidden" in content["content"][0]["text"]
        assert calls == []

    async def test_stale_service_of_a_still_loaded_device_refused(self, hass, esphome_entries):
        # The device is loaded and its name prefixes the stale service, but its
        # current firmware no longer declares that action. Prefix matching alone
        # would dispatch it, so the owning entry's declared action set decides.
        _esphome_entry(hass, esphome_entries,
                       runtime=_runtime(services={1: _user_service("transmit_raw")}))
        calls = await self._register(hass, "rf_blaster1_legacy_blast")
        content, outcome, _ = await _call(
            "call_service",
            {"domain": "esphome", "service": "rf_blaster1_legacy_blast", "service_data": {}},
            _access_key(), hass)
        assert outcome == "denied"
        assert "Forbidden" in content["content"][0]["text"]
        assert calls == []
        assert resolve_esphome_user_service(hass, "rf_blaster1_legacy_blast") is None

    async def test_longest_prefix_wins_over_shadowing_device(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("sensor.short_rssi",),
                       runtime=_runtime(_device_info(name="rf-blaster1"),
                                        services={1: _user_service("ext_transmit_raw")}))
        _esphome_entry(hass, esphome_entries, entity_ids=("sensor.long_rssi",),
                       runtime=_runtime(_device_info(name="rf-blaster1-ext"),
                                        services={1: _user_service("transmit_raw")}))
        # Both devices can claim rf_blaster1_ext_transmit_raw; the longer device
        # name is the real owner.
        entry = resolve_esphome_user_service(hass, "rf_blaster1_ext_transmit_raw")
        assert entry.runtime_data.device_info.name == "rf-blaster1-ext"

    async def test_schema_rejection_is_surfaced_not_swallowed(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))

        async def _handler(call):
            raise vol.Invalid("extra keys not allowed @ data['timing']")

        hass.services.async_register("esphome", "rf_blaster1_transmit_raw", _handler)
        content, outcome, _ = await _call(
            "call_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw",
             "service_data": {"timing": [1]}},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "extra keys not allowed" in content["content"][0]["text"]

    async def test_audit_resource_matches_other_service_calls(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        await self._register(hass)
        _, _, resource = await _call(
            "call_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw", "service_data": {}},
            _access_key(), hass)
        assert resource == "service:esphome/rf_blaster1_transmit_raw"


class TestUserServiceDryRun:
    async def test_reports_signature_and_argument_mismatches(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        content, outcome, _ = await _call(
            "dry_run_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw",
             "service_data": {"timings": [1], "bogus": 1}},
            _access_key(cap_search="allow"), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["device_action"] is True
        assert body["would_execute"] is True
        assert body["declared_args"] == [
            {"name": "timings", "type": "int_array"},
            {"name": "repeats", "type": "int"},
        ]
        assert body["unknown_args"] == ["bogus"]
        assert body["missing_args"] == ["repeats"]

    async def test_read_only_access_key_predicts_denied(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        access_key = _access_key(cap_search="allow", permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="YELLOW")}))
        content, _, _ = await _call(
            "dry_run_service",
            {"domain": "esphome", "service": "rf_blaster1_transmit_raw", "service_data": {}},
            access_key, hass)
        body = _json(content)
        assert body["would_execute"] is False
        assert body["predicted_outcome"] == "denied"


    async def test_a_confirm_rule_on_the_device_predicts_pending(self, hass, esphome_entries):
        """A Confirm rule on an entity of the device holds the device action, so the preview says so."""
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        hass.states.async_set("sensor.rf_blaster1_rssi", "-60")
        data = MagicMock()
        data.rules = GlobalRules()
        hass.data[DOMAIN] = data
        await data.rules.async_set(hass, "entities", "sensor.rf_blaster1_rssi", "confirm")
        content, _, _ = await _call_tool("dry_run_service", {"service": {
            "domain": "esphome", "name": "rf_blaster1_transmit_raw", "data": {"timings": [1], "repeats": 1}}},
            _access_key(cap_search="allow"), hass, data)
        body = _json(content)
        assert body["predicted_outcome"] == "pending_approval" and body["would_execute"] is False
        assert body["rules"]["confirm"] == ["sensor.rf_blaster1_rssi"]


class TestUserServiceDiscovery:
    async def test_find_available_actions_lists_device_actions(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        hass.states.async_set("sensor.rf_blaster1_rssi", "-60")
        content, outcome, _ = await _call(
            "find_available_actions", {"entity_id": "sensor.rf_blaster1_rssi"},
            _access_key(cap_search="allow"), hass)
        assert outcome == "allowed"
        rows = [a for a in _json(content)["actions"] if a["service"].startswith("esphome.")]
        assert len(rows) == 1
        assert rows[0]["service"] == "esphome.rf_blaster1_transmit_raw"
        assert rows[0]["available"] is True
        # The signature matters: these schemas are device-defined, so without it
        # an agent has no way to learn what the action expects.
        assert rows[0]["args"] == [
            {"name": "timings", "type": "int_array"},
            {"name": "repeats", "type": "int"},
        ]

    async def test_read_only_entity_marks_action_unavailable(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        hass.states.async_set("sensor.rf_blaster1_rssi", "-60")
        access_key = _access_key(cap_search="allow", permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="YELLOW")}))
        content, _, _ = await _call(
            "find_available_actions", {"entity_id": "sensor.rf_blaster1_rssi"}, access_key, hass)
        rows = [a for a in _json(content)["actions"] if a["service"].startswith("esphome.")]
        assert rows[0]["available"] is False
        assert rows[0]["reason"] == "read-only access to this device"

    @pytest.mark.parametrize(("cap_notify", "available"), [("deny", False), ("allow", True)])
    async def test_a_row_asks_the_capability_call_service_asks(self, hass, esphome_entries, cap_notify, available):
        """A device with a notify entity needs Notifications, not only Physical Control, to run an action."""
        _esphome_entry(hass, esphome_entries, entity_ids=("sensor.rf_blaster1_rssi", "notify.rf_blaster1_chime"),
                       runtime=_runtime(services={1: _user_service()}))
        hass.states.async_set("sensor.rf_blaster1_rssi", "-60")
        access_key = _access_key(cap_search="allow", cap_physical_control="allow", cap_notify=cap_notify,
                                 permissions=PermissionTree(domains={"sensor": PermissionNode(state="GREEN"),
                                                                     "notify": PermissionNode(state="GREEN")}))
        content, _, _ = await _call("find_available_actions", {"entity_id": "sensor.rf_blaster1_rssi"}, access_key, hass)
        [row] = [a for a in _json(content)["actions"] if a["service"].startswith("esphome.")]
        assert row["available"] is available
        assert row.get("reason") == (None if available else "requires notifications capability")
        dry, _, _ = await _call("dry_run_service", {"domain": "esphome", "service": "rf_blaster1_transmit_raw",
                                                    "service_data": {"timings": [1], "repeats": 1}}, access_key, hass)
        assert _json(dry)["would_execute"] is available

    async def test_non_esphome_entity_gains_no_rows(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: _user_service()}))
        hass.states.async_set("sensor.unrelated", "1")
        content, _, _ = await _call(
            "find_available_actions", {"entity_id": "sensor.unrelated"},
            _access_key(cap_search="allow"), hass)
        assert [a for a in _json(content)["actions"] if a["service"].startswith("esphome.")] == []


class TestDeviceYamlRead:
    async def test_cap_denied(self, hass, esphome_dir):
        content, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "rf-blaster1.yaml"},
            _yaml_access_key(cap_esphome_yaml="deny"), hass)
        assert outcome == "denied"
        # A fully denied access key must learn nothing about the file or its payload.
        assert "rf-blaster1" not in content["content"][0]["text"]

    async def test_credentials_masked_and_hash_is_of_the_masked_text(self, hass, esphome_dir):
        content, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert "REALAPIKEY123456=" not in content["content"][0]["text"]
        assert "realotapassword" not in content["content"][0]["text"]
        assert body["redacted_paths"] == ["api.encryption.key", "ota[0].password"]
        # A hash of the raw bytes beside text that differs only in its
        # credentials would let a weak inline password be guessed offline.
        assert body["content_hash"] == content_hash(body["content"])
        assert body["content_hash"] != content_hash(DEVICE_YAML)
        # Formatting and tag references survive, so the masked text still reads
        # as the operator wrote it.
        assert "# Enable Home Assistant API" in body["content"]
        assert "ssid: !secret wifi_ssid" in body["content"]
        assert "baud_rate: 9600" in body["content"]

    async def test_a_local_package_is_read_through_the_jail(self, hass, esphome_dir):
        (esphome_dir / "common").mkdir()
        (esphome_dir / "common" / "wifi.yaml").write_text("wifi:\n  password: ${net_word}\n")
        (esphome_dir.parent / "outside.yaml").write_text("wifi:\n  ssid: ${room}\n")
        head = "substitutions:\n  net_word: hunter2hunter2\n  room: Kitchen\npackages:\n"
        (esphome_dir / "pkg.yaml").write_text(head + "  wifi: !include common/wifi.yaml\n")
        # Outside the folder, or secrets.yaml itself, is never read: it counts as a remote package.
        (esphome_dir / "far.yaml").write_text(head + "  a: !include common/wifi.yaml\n  b: !include ../outside.yaml\n")
        (esphome_dir / "sec.yaml").write_text(head + "  a: !include common/wifi.yaml\n  b: !include secrets.yaml\n")
        shown = {}
        for name in ("pkg.yaml", "far.yaml", "sec.yaml"):
            content, outcome, _ = await _call("get_esphome_yaml", {"file": name}, _yaml_access_key(), hass)
            assert outcome == "allowed"
            shown[name] = _json(content)["content"]
            assert "hunter2hunter2" not in shown[name]
        assert "room: Kitchen" in shown["pkg.yaml"]
        assert "Kitchen" not in shown["far.yaml"] and "Kitchen" not in shown["sec.yaml"]

    async def test_defined_secrets_exposes_names_never_values(self, hass, esphome_dir):
        content, _, _ = await _call(
            "get_esphome_yaml", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        raw = content["content"][0]["text"]
        assert _json(content)["defined_secrets"] == ["wifi_password", "wifi_ssid"]
        assert "housepassword1" not in raw
        assert "MyHomeNetwork" not in raw

    async def test_listing_omits_excluded_entries(self, hass, esphome_dir):
        content, outcome, _ = await _call("get_esphome_yaml", {}, _yaml_access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        names = [row["file"] for row in body["files"]]
        assert names == ["rf-blaster1.yaml"]
        raw = content["content"][0]["text"]
        assert "secrets.yaml" not in raw
        assert "archive" not in raw
        assert "device-builder" not in raw

    @pytest.mark.parametrize("bad", [
        "secrets.yaml", "SECRETS.YAML", "archive/old-device.yaml",
        ".device-builder.json", "../configuration.yaml", "/etc/passwd",
        "rf-blaster1.yaml/../secrets.yaml", "notes.txt",
    ])
    async def test_jail_refuses(self, hass, esphome_dir, bad):
        content, outcome, _ = await _call(
            "get_esphome_yaml", {"file": bad}, _yaml_access_key(), hass)
        assert outcome == "invalid_request"
        assert "housepassword1" not in content["content"][0]["text"]

    async def test_symlink_to_secrets_refused(self, hass, esphome_dir):
        (esphome_dir / "sneaky.yaml").symlink_to(esphome_dir / "secrets.yaml")
        content, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "sneaky.yaml"}, _yaml_access_key(), hass)
        # The rules re-run on the RESOLVED path, so renaming cannot launder it.
        assert outcome == "invalid_request"
        assert "housepassword1" not in content["content"][0]["text"]

    async def test_symlink_out_of_jail_refused(self, hass, esphome_dir, tmp_path):
        outside = tmp_path / "configuration.yaml"
        outside.write_text("homeassistant:\n")
        (esphome_dir / "escape.yaml").symlink_to(outside)
        _, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "escape.yaml"}, _yaml_access_key(), hass)
        assert outcome == "invalid_request"

    async def test_unparseable_file_fails_closed(self, hass, esphome_dir):
        (esphome_dir / "broken.yaml").write_text('api:\n  key: "unclosed\n  x: [1,\n')
        content, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "broken.yaml"}, _yaml_access_key(), hass)
        assert outcome == "invalid_request"
        assert "could not be parsed" in content["content"][0]["text"]
        assert "unclosed" not in content["content"][0]["text"]

    async def test_missing_file_and_out_of_scope_are_identical(self, hass, esphome_dir, esphome_entries):
        missing, _, _ = await _call(
            "get_esphome_yaml", {"file": "nope.yaml"}, _yaml_access_key(), hass)
        # A device the access key cannot see must be indistinguishable from absent.
        _esphome_entry(hass, esphome_entries, entity_ids=("light.not_mine",),
                       runtime=_runtime(_device_info(name="rf-blaster1")))
        scoped, _, _ = await _call(
            "get_esphome_yaml", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert missing["content"][0]["text"] == scoped["content"][0]["text"]


@pytest.mark.parametrize("state", [ConfigEntryState.NOT_LOADED, ConfigEntryState.SETUP_ERROR])
@pytest.mark.parametrize("write", [False, True])
async def test_unloaded_yaml_owner_preserves_entity_scope(hass, esphome_entries, state, write):
    from custom_components.phoenix_mcp.tools.esphome import _esphome_file_in_scope

    _esphome_entry(hass, esphome_entries, entity_ids=("light.private_device",),
                   state=state, runtime=None, data={"device_name": "private-device"})
    dash = _dashboard({"private-device": {"configuration": "other-filename.yaml"}})
    with patch(_DASHBOARD_PATCH, return_value=dash):
        assert not _esphome_file_in_scope(hass, _yaml_access_key(), "other-filename.yaml", write=write)
        permitted = _yaml_access_key(permissions=PermissionTree(
            domains={"light": PermissionNode(state="GREEN")}))
        assert _esphome_file_in_scope(hass, permitted, "other-filename.yaml", write=write)
    with patch(_DASHBOARD_PATCH, return_value=None):
        assert not _esphome_file_in_scope(hass, _yaml_access_key(), "private-device.yaml", write=write)


async def test_ambiguous_yaml_owners_require_all_scopes(hass, esphome_entries):
    from custom_components.phoenix_mcp.tools.esphome import _esphome_file_in_scope

    _esphome_entry(hass, esphome_entries, runtime=_runtime(_device_info(name="same")))
    _esphome_entry(hass, esphome_entries, entity_ids=("light.private_device",),
                   state=ConfigEntryState.NOT_LOADED, runtime=None, data={"device_name": "same"})
    assert not _esphome_file_in_scope(hass, _yaml_access_key(), "same.yaml", write=False)
    assert not _esphome_file_in_scope(hass, _yaml_access_key(), "same.yaml", write=True)


class TestFilePrecheck:
    """The shared resolve-and-authorize step every file-bound Builder tool awaits first.

    Path resolution and the existence probe run in one worker job; the scope
    decision stays on the event loop and is taken before the probe result is
    used, so a file outside the access key's tree never reveals whether it exists.
    """

    async def test_an_in_scope_file_resolves_to_its_real_path(self, hass, esphome_dir):
        refusal, path, rel = await esphome._esphome_file_precheck(
            hass, _yaml_access_key(), {"file": "rf-blaster1.yaml"}, "validate_esphome_yaml")
        assert refusal is None
        assert rel == "rf-blaster1.yaml"
        assert path == os.path.realpath(esphome_dir / "rf-blaster1.yaml")

    async def test_scope_is_decided_before_existence(self, hass, esphome_dir, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("light.not_mine",),
                       runtime=_runtime(_device_info(name="ghost")))
        missing, _path, _rel = await esphome._esphome_file_precheck(
            hass, _yaml_access_key(), {"file": "nope.yaml"}, "validate_esphome_yaml")
        hidden, _path, rel = await esphome._esphome_file_precheck(
            hass, _yaml_access_key(), {"file": "ghost.yaml"}, "validate_esphome_yaml")
        # Neither file exists; only the audit outcome tells them apart.
        assert missing[1] == "not_found"
        assert hidden[1] == "denied"
        assert rel == "ghost.yaml"
        assert missing[0] == hidden[0]

    async def test_job_starters_need_write_scope_and_lookups_only_read(
        self, hass, esphome_dir, esphome_entries
    ):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        read_only = _access_key(cap_esphome_yaml="allow", permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="YELLOW")}))
        lookup, _path, _rel = await esphome._esphome_file_precheck(
            hass, read_only, {"file": "rf-blaster1.yaml"}, "validate_esphome_yaml")
        start, _path, _rel = await esphome._esphome_file_precheck(
            hass, read_only, {"file": "rf-blaster1.yaml"}, "compile_esphome_firmware", write=True)
        assert lookup is None
        assert start[1] == "denied"

    @pytest.mark.parametrize("bad", ["secrets.yaml", "archive/old-device.yaml", "../configuration.yaml", None])
    async def test_jail_refusal_carries_no_path(self, hass, esphome_dir, bad):
        refusal, path, rel = await esphome._esphome_file_precheck(
            hass, _yaml_access_key(), {"file": bad}, "validate_esphome_yaml")
        assert refusal[1] == "invalid_request"
        assert (path, rel) == ("", "")


# Device YAML versions are restorable in an edition that registers a restorer for them.
@pytest.mark.skipif("esphome_yaml" in EDITION.versioned_resource_types, reason="the edition restores device YAML")
class TestDeviceYamlHistory:
    """A stored device-file version is history only.

    Device YAML is the operator's configuration, so a version stays readable for
    copying by hand while the restore path refuses it and the file on disk keeps
    its current bytes.
    """

    @staticmethod
    async def _seed(*, before, after, action):
        """History as an upgraded install holds it: loaded from storage, never recorded anew."""
        stored = VersionRecord(
            id=uuid.uuid4().hex, resource_type="esphome_yaml", resource_id="rf-blaster1.yaml",
            alias="rf-blaster1.yaml", action=action,
            before=None if before is None else {"content": before},
            after=None if after is None else {"content": after},
            access_key_id=None, access_key_name="agent", request_id=None,
            approved_by_user_id=None, timestamp=utcnow().isoformat(),
        )
        store = MagicMock()
        store.async_load = AsyncMock(return_value={
            "version": VERSION_STORAGE_VERSION, "versions": [stored.to_dict()]})
        store.async_save = AsyncMock()
        versions = VersionStore(store)
        await versions.async_load()
        return versions, versions.get(stored.id)

    @staticmethod
    def _data(versions):
        return PhoenixData(
            store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=versions)

    @pytest.mark.parametrize("side", ["before", "after"])
    async def test_restoring_an_edit_is_refused_and_the_file_is_untouched(
        self, hass, esphome_dir, side
    ):
        earlier = DEVICE_YAML.replace("baud_rate: 9600", "baud_rate: 115200")
        versions, record = await self._seed(before=earlier, after=DEVICE_YAML, action="edit")
        (esphome_dir / "rf-blaster1.yaml").write_text(earlier + "\nlogger:\n")

        content, outcome, _ = await async_restore_version(
            record, "admin-1", hass, self._data(versions), side=side)

        text = content["content"][0]["text"]
        assert outcome == "invalid_request"
        assert "does not write back" in text
        # The refusal names the way out and echoes none of the stored text.
        assert "by hand" in text
        assert "REALAPIKEY123456=" not in text
        assert (esphome_dir / "rf-blaster1.yaml").read_text() == earlier + "\nlogger:\n"
        assert versions.list_for("esphome_yaml", "rf-blaster1.yaml") == [record]

    async def test_restoring_a_delete_never_recreates_the_file(self, hass, esphome_dir):
        versions, record = await self._seed(before=DEVICE_YAML, after=None, action="delete")
        (esphome_dir / "rf-blaster1.yaml").unlink()

        content, outcome, _ = await async_restore_version(
            record, "admin-1", hass, self._data(versions), side="before")

        assert outcome == "invalid_request"
        assert "does not write back" in content["content"][0]["text"]
        assert not (esphome_dir / "rf-blaster1.yaml").exists()

    async def test_the_refused_file_is_still_readable_masked(self, hass, esphome_dir):
        versions, record = await self._seed(before=DEVICE_YAML, after=DEVICE_YAML, action="edit")
        _content, outcome, _ = await async_restore_version(
            record, "admin-1", hass, self._data(versions), side="before")
        assert outcome == "invalid_request"

        read, outcome, _ = await _call(
            "get_esphome_yaml", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert outcome == "allowed"
        assert _json(read)["content_hash"] == content_hash(_json(read)["content"])
        assert "REALAPIKEY123456=" not in read["content"][0]["text"]


async def _inventory_call(hass, name, args, result, access_key=None):
    from custom_components.phoenix_mcp.esphome_builder import BuilderResult

    builder = AsyncMock(return_value=BuilderResult(result=result))
    dashboard = SimpleNamespace(url="http://127.0.0.1:6052", data={}, last_update_success=True)
    with patch(_DASHBOARD_PATCH, return_value=dashboard), patch(
        "custom_components.phoenix_mcp.tools.esphome.async_builder_command", builder
    ):
        reply = await _call(name, args, access_key or _yaml_access_key(), hass)
    return reply, builder


class TestScopedEsphomeInventory:
    async def test_action_metadata_is_optional_bounded_and_scrubbed(self, hass, esphome_entries):
        arg = SimpleNamespace(name="message", type="string", description="Target light.private",
                              example="password=example-secret")
        service = SimpleNamespace(name="announce", args=[arg], description="Announce " + "x" * 1000)
        _esphome_entry(hass, esphome_entries, runtime=_runtime(services={1: service}))
        content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        action = _json(content)["devices"][0]["actions"][0]
        assert len(action["description"]) <= 512
        assert "light.private" not in action["args"][0]["description"]
        assert "example-secret" not in action["args"][0]["example"]

    async def test_registry_only_file_owner_needs_inherited_scope(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("light.private",),
                       state=ConfigEntryState.NOT_LOADED, runtime=None, data={"device_name": "private"})
        access_key = _yaml_access_key(permissions=PermissionTree(
            entities={"light.private": PermissionNode(state="GREEN")}))
        assert not esphome._esphome_file_in_scope(hass, access_key, "private.yaml", write=True)
        assert not esphome._esphome_file_in_scope(hass, access_key, "private.yaml", write=False)

    @pytest.mark.parametrize("name", ["search_esphome_yaml", "list_esphome_jobs", "list_esphome_devices"])
    async def test_denied_capability_precedes_bad_arguments_and_io(self, hass, name):
        with patch("custom_components.phoenix_mcp.tools.esphome.async_builder_command",
                   side_effect=AssertionError("no network for denied access keys")):
            content, outcome, _ = await _call(name, {"query": [], "status": []},
                                             _yaml_access_key(cap_esphome_yaml="deny"), hass)
        assert outcome == "denied"
        assert content["isError"] is True

    async def test_search_masks_before_matching_and_lists_nested_files(self, hass, esphome_dir):
        nested = esphome_dir / "nested"
        nested.mkdir()
        (nested / "visible.yaml").write_text("esphome:\n  name: visible\n# Needle\n# context\n")
        content, outcome, _ = await _call("search_esphome_yaml", {"query": "needle"}, _yaml_access_key(), hass)
        assert outcome == "allowed"
        row = _json(content)["matches"][0]
        assert row["file"] == "nested/visible.yaml"
        assert row["line"] == 3
        assert "context" in row["text"]
        content, _, _ = await _call("search_esphome_yaml", {"query": "REALAPIKEY123456="}, _yaml_access_key(), hass)
        assert _json(content)["count"] == 0
        content, _, _ = await _call("get_esphome_yaml", {}, _yaml_access_key(), hass)
        assert "nested/visible.yaml" in [row["file"] for row in _json(content)["files"]]

    async def test_search_case_paging_and_hidden_unloaded_owner(self, hass, esphome_dir, esphome_entries):
        (esphome_dir / "private.yaml").write_text("esphome:\n  name: private\n# needle\n")
        (esphome_dir / "a.yaml").write_text("esphome:\n  name: a\n# Needle\n# needle\n")
        _esphome_entry(hass, esphome_entries, entity_ids=("light.private",),
                       state=ConfigEntryState.NOT_LOADED, runtime=None, data={"device_name": "private"})
        content, _, _ = await _call("search_esphome_yaml", {"query": "needle", "limit": 1}, _yaml_access_key(), hass)
        body = _json(content)
        # count is this page and total every scoped match, as on every paged read.
        assert (body["count"], body["total"], body["has_more"]) == (1, 2, True)
        assert body["next_offset"] == 1
        assert body["matches"][0]["file"] == "a.yaml"
        content, _, _ = await _call("search_esphome_yaml", {"query": "needle", "case_sensitive": True}, _yaml_access_key(), hass)
        assert _json(content)["count"] == 1

    async def test_search_scope_text_and_jail_before_matching(self, hass, esphome_dir, tmp_path):
        hass.states.async_set("light.another", "on")
        (esphome_dir / "a.yaml").write_text("# light.attic_hidden\n")
        outside = tmp_path / "outside.yaml"
        outside.write_text("# hiddenneedle\n")
        (esphome_dir / "alias.yaml").symlink_to(outside)
        (esphome_dir / "secret-alias.yaml").symlink_to(esphome_dir / "secrets.yaml")
        for query in ("attic_hidden", "hiddenneedle", "housepassword1"):
            content, _, _ = await _call("search_esphome_yaml", {"query": query}, _yaml_access_key(), hass)
            assert _json(content)["count"] == 0

    async def test_search_bad_yaml_fails_closed_and_budget_reports_incomplete(self, hass, esphome_dir):
        (esphome_dir / "broken.yaml").write_text("api: [unclosed\n")
        content, _, _ = await _call("search_esphome_yaml", {"query": "unclosed"}, _yaml_access_key(), hass)
        assert _json(content)["count"] == 0
        assert _json(content)["incomplete"] is True
        with patch("custom_components.phoenix_mcp.tools.esphome.ESPHOME_YAML_SEARCH_MAX_BYTES", 1):
            content, _, _ = await _call("search_esphome_yaml", {"query": "api"}, _yaml_access_key(), hass)
        assert _json(content)["incomplete"] is True

    @pytest.mark.parametrize("args", [{"query": []}, {"query": "x", "context_lines": True},
                                      {"query": "x", "case_sensitive": "maybe"}, {"query": "x" * 201}])
    async def test_search_rejects_malformed_arguments(self, hass, args):
        _, outcome, _ = await _call("search_esphome_yaml", args, _yaml_access_key(), hass)
        assert outcome == "invalid_request"

    async def test_jobs_scope_before_count_filter_and_page(self, hass, esphome_dir, esphome_entries):
        (esphome_dir / "private.yaml").write_text("esphome:\n  name: private\n")
        _esphome_entry(hass, esphome_entries, entity_ids=("light.private",),
                       state=ConfigEntryState.SETUP_ERROR, runtime=None, data={"device_name": "private"})
        jobs = [
            {"job_id": "hidden", "configuration": "private.yaml", "status": "failed"},
            {"job_id": "old", "configuration": "rf-blaster1.yaml", "status": "completed", "created_at": "2026-09-01"},
            # The Device Builder 1.25.0 record shape: job_type and completed_at,
            # plus fields the projection must never carry.
            {"job_id": "new", "configuration": "rf-blaster1.yaml", "job_type": "compile", "status": "failed",
             "created_at": "2026-09-02", "started_at": "2026-09-02T00:00:01", "completed_at": "2026-09-02T00:01:00",
             "output": ["REALAPIKEY123456="], "error": "housepassword1", "port": "192.168.1.10",
             "skip_bootloader": True, "failure_reason": "", "remote_peer": "PRIVATE"},
            {"job_id": "escape", "configuration": "../private.yaml", "status": "failed"},
        ]
        (content, outcome, _), builder = await _inventory_call(hass, "list_esphome_jobs", {"limit": 1}, jobs)
        assert outcome == "allowed"
        body = _json(content)
        assert (body["count"], body["total"], body["has_more"]) == (1, 2, True)
        assert body["jobs"][0] == {
            "file": "rf-blaster1.yaml", "job_id": "new", "status": "failed", "job_type": "compile",
            "created_at": "2026-09-02", "started_at": "2026-09-02T00:00:01",
            "completed_at": "2026-09-02T00:01:00",
        }
        assert body["next_offset"] == 1
        assert builder.await_args.args[2] == "firmware/get_jobs"
        (content, _, _), _builder = await _inventory_call(hass, "list_esphome_jobs", {"status": "completed"}, jobs)
        last = _json(content)
        assert last["count"] == 1 and last["has_more"] is False and "next_offset" not in last

    async def test_device_projection_importable_scope_and_network_confidentiality(self, hass, esphome_dir, esphome_entries):
        _esphome_entry(hass, esphome_entries, entity_ids=("light.private",),
                       state=ConfigEntryState.NOT_LOADED, runtime=None, data={"device_name": "private"})
        result = {"configured": [{"name": "rf-blaster1", "configuration": "rf-blaster1.yaml",
                                   "runtime_state": {"state": "Online", "ip_addresses": ["192.168.1.10"]},
                                   "api_key": "PRIVATE", "mac_address": "PRIVATE"}],
                  "importable": [{"name": "new", "friendly_name": "New", "package_import_url": "PRIVATE", "network": "PRIVATE"},
                                 {"name": "private", "friendly_name": "PRIVATE"}]}
        (content, outcome, _), builder = await _inventory_call(hass, "list_esphome_devices",
                                                              {"include_importable": True}, result)
        assert outcome == "allowed"
        body = _json(content)
        assert body["count"] == 2
        assert "PRIVATE" not in json.dumps(body)
        assert "192.168.1.10" not in json.dumps(body)
        assert builder.await_args.args[2] == "devices/list"
        (content, _, _), _builder = await _inventory_call(hass, "list_esphome_devices", {"state": "online"}, result)
        assert _json(content)["count"] == 1

    @pytest.mark.parametrize(("name", "result"), [
        ("list_esphome_jobs", [
            {"job_id": "a", "configuration": "rf-blaster1.yaml", "status": "completed"},
            {"job_id": "b", "configuration": "gone.yaml", "status": "failed"},
        ]),
        ("list_esphome_devices", {"configured": [
            {"name": "rf-blaster1", "configuration": "rf-blaster1.yaml"},
            {"name": "gone", "configuration": "gone.yaml"},
        ]}),
    ])
    async def test_reported_paths_are_located_in_one_worker_pass(self, hass, esphome_dir, name, result):
        with patch.object(esphome, "_locate_esphome_files", wraps=esphome._locate_esphome_files) as locate:
            (content, outcome, _), _builder = await _inventory_call(hass, name, {}, result)
        assert outcome == "allowed"
        locate.assert_called_once()
        assert locate.call_args.args[1] == ["rf-blaster1.yaml", "gone.yaml"]
        # A row whose file is no longer on disk is dropped, not reported.
        assert _json(content)["count"] == 1

    def test_locating_keeps_only_existing_jailed_files(self, hass, esphome_dir, tmp_path):
        outside = tmp_path / "outside.yaml"
        outside.write_text("esphome:\n  name: outside\n")
        (esphome_dir / "escape.yaml").symlink_to(outside)
        (esphome_dir / "secret-alias.yaml").symlink_to(esphome_dir / "secrets.yaml")
        (esphome_dir / "alias.yaml").symlink_to(esphome_dir / "rf-blaster1.yaml")
        found = esphome._locate_esphome_files(hass, [
            "rf-blaster1.yaml", "alias.yaml", "rf-blaster1.yaml", "missing.yaml",
            "../configuration.yaml", "secrets.yaml", "secret-alias.yaml", "escape.yaml",
            "archive/old-device.yaml", None, 7,
        ])
        assert set(found) == {"rf-blaster1.yaml", "alias.yaml"}
        # Keyed by the reported string; the value is the resolved file.
        real = os.path.realpath(esphome_dir / "rf-blaster1.yaml")
        assert found["alias.yaml"] == (real, "rf-blaster1.yaml")
        assert found["rf-blaster1.yaml"] == (real, "rf-blaster1.yaml")


class TestWsAllowlistGuard:
    def test_encryption_key_command_never_allowlisted(self):
        # esphome/get_encryption_key returns the device's noise PSK in cleartext.
        assert "esphome/get_encryption_key" not in ALLOWED_WS_COMMANDS


class TestAvailability:
    def test_reports_all_three_surfaces(self, hass):
        hass.config.components.add("esphome")
        with patch(_DASHBOARD_PATCH, return_value=_dashboard(last_update_success=True)):
            avail = esphome_availability(hass)
        assert avail == (True, True, True)

    def test_unreachable_builder_is_still_configured(self, hass):
        """A stopped add-on must stay "configured": announcement keys on this."""
        hass.config.components.add("esphome")
        with patch(_DASHBOARD_PATCH, return_value=_dashboard(last_update_success=False)):
            avail = esphome_availability(hass)
        assert avail.builder is True
        assert avail.builder_live is False

    def test_no_esphome_at_all(self, hass):
        assert hass.config_entries.async_entries("esphome") == []
        with patch(_DASHBOARD_PATCH, return_value=None):
            avail = esphome_availability(hass)
        assert avail == (False, False, False)

    def test_config_entry_alone_counts_as_integration_present(self, hass):
        MockConfigEntry(domain="esphome").add_to_hass(hass)
        assert "esphome" not in hass.config.components
        with patch(_DASHBOARD_PATCH, return_value=None):
            avail = esphome_availability(hass)
        assert avail.integration is True
        assert avail.builder is False

    def test_unknown_host_fails_open(self):
        # Hiding tools is a usability affordance, not a security control, so an
        # unknown host must announce everything rather than lose a tool surface.
        assert esphome_availability(None) == (True, True, True)

    @pytest.mark.fail_open("an ESPHome probe that raises")
    def test_probe_failure_fails_open(self, hass):
        assert "esphome" not in hass.config.components
        with patch(_DASHBOARD_PATCH, return_value=None), \
                patch.object(hass.config_entries, "async_entries", autospec=True,  # Core cannot: raise from the entry lookup on demand
                             side_effect=RuntimeError("boom")) as lookup:
            avail = esphome_availability(hass)
        lookup.assert_called_once_with("esphome")
        assert avail.integration is True


class TestOverviewDeclaredActions:
    async def test_actions_listed_with_munged_service_name_and_args(self, hass, esphome_entries):
        runtime = _runtime(services={1: _user_service()})
        _esphome_entry(hass, esphome_entries, runtime=runtime)
        hass.services.async_register("esphome", "rf_blaster1_transmit_raw", lambda call: None)
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        action = _json(content)["devices"][0]["actions"][0]
        assert action["name"] == "transmit_raw"
        # Hyphens in the device name become underscores in the HA service name.
        assert action["ha_service"] == "esphome.rf_blaster1_transmit_raw"
        assert action["registered"] is True
        assert action["args"] == [
            {"name": "timings", "type": "int_array"},
            {"name": "repeats", "type": "int"},
        ]

    async def test_unregistered_action_surfaces_drift(self, hass, esphome_entries):
        runtime = _runtime(services={1: _user_service()})
        _esphome_entry(hass, esphome_entries, runtime=runtime)
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert _json(content)["devices"][0]["actions"][0]["registered"] is False

    async def test_no_actions_key_when_device_declares_none(self, hass, esphome_entries):
        _esphome_entry(hass, esphome_entries, runtime=_runtime())
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, _, _ = await _call("get_esphome_overview", {}, _access_key(), hass)
        assert "actions" not in _json(content)["devices"][0]


PRIVATE_FILE = "esphome:\n  name: private-device\napi:\n  encryption:\n    key: abcdefgh\n"


def _private_entry(hass, esphome_entries, device_name="private-device"):
    return _esphome_entry(hass, esphome_entries, entity_ids=("light.private_device",),
                          state=ConfigEntryState.NOT_LOADED, runtime=None, data={"device_name": device_name})


def _all_lights_key():
    return _yaml_access_key(permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}))


class TestReadScopeFollowsTheDeclaredDevice:
    """A file's owner is found by what the file states, on every read and with no Builder running."""

    @pytest.mark.parametrize("source", [
        PRIVATE_FILE,
        "substitutions:\n  devicename: private-device\nesphome:\n  name: ${devicename}\n",
        "esphome:\n  name: private\n  name_add_mac_suffix: true\n",
        "esphome:\n  name: harmless\nwifi:\n  use_address: private-device.local\n",
    ], ids=["literal", "substitution", "mac_suffix", "address"])
    async def test_a_differently_named_file_is_hidden_from_a_key_outside_its_device(
        self, hass, esphome_dir, esphome_entries, source
    ):
        (esphome_dir / "private_device.yaml").write_text(source)
        _private_entry(hass, esphome_entries, "private-a1b2c3" if "mac" in source else "private-device")
        with patch(_DASHBOARD_PATCH, return_value=None):
            content, outcome, _ = await _call("get_esphome_yaml", {"file": "private_device.yaml"}, _yaml_access_key(), hass)
            assert outcome == "denied" and "private" not in content["content"][0]["text"].replace("private_device", "")
            listing, _, _ = await _call("get_esphome_yaml", {}, _yaml_access_key(), hass)
            assert all(row["file"] != "private_device.yaml" for row in _json(listing)["files"])
            found, _, _ = await _call("search_esphome_yaml", {"query": "esphome"}, _yaml_access_key(), hass)
            assert all(row["file"] != "private_device.yaml" for row in _json(found)["matches"])
            refusal, _path, _rel = await esphome._esphome_file_precheck(
                hass, _yaml_access_key(), {"file": "private_device.yaml"}, "validate_esphome_yaml")
            assert refusal[1] == "denied"
            content, outcome, _ = await _call("get_esphome_yaml", {"file": "private_device.yaml"}, _all_lights_key(), hass)
            assert outcome == "allowed"

    @pytest.mark.parametrize("source", [
        "packages:\n  base: !include base.yaml\n",
        "wifi:\n  ssid: x\n",
        "esphome:\n  name: ${elsewhere}\n",
        "esphome:\n  name: other\nwifi:\n  use_address: nowhere.example\n",
        "esphome:\n  name: other\npackages:\n  base: !include base.yaml\n",
        "a: [unclosed\n",
    ], ids=["package", "fragment", "open_substitution", "unmatched_address", "name_with_package", "unparseable"])
    async def test_an_unknown_owner_needs_every_adopted_device(self, hass, esphome_dir, esphome_entries, source):
        (esphome_dir / "unknown.yaml").write_text(source)
        _private_entry(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=None):
            _content, outcome, _ = await _call("get_esphome_yaml", {"file": "unknown.yaml"}, _yaml_access_key(), hass)
            assert outcome == "denied"
            assert not esphome._esphome_file_in_scope(hass, _yaml_access_key(), "unknown.yaml", write=False)
            _content, outcome, _ = await _call("get_esphome_yaml", {"file": "unknown.yaml"}, _all_lights_key(), hass)
            assert outcome != "denied"

    async def test_a_file_proving_it_names_another_device_follows_the_capability(self, hass, esphome_dir, esphome_entries):
        (esphome_dir / "own.yaml").write_text("esphome:\n  name: own\n")
        _private_entry(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=None):
            _content, outcome, _ = await _call("get_esphome_yaml", {"file": "own.yaml"}, _yaml_access_key(), hass)
        assert outcome == "allowed"

    async def test_past_the_byte_budget_an_owner_is_unknown(self, hass, esphome_dir, esphome_entries):
        (esphome_dir / "own.yaml").write_text("esphome:\n  name: own\n")
        _private_entry(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=None), \
                patch("custom_components.phoenix_mcp.tools.esphome.ESPHOME_YAML_SCOPE_MAX_BYTES", 1):
            rows = await esphome._esphome_listing(hass, _yaml_access_key())
        assert rows == []

    async def test_a_file_is_parsed_once_per_version(self, hass, esphome_dir, esphome_entries):
        target = esphome_dir / "own.yaml"
        target.write_text("esphome:\n  name: own\n")
        _private_entry(hass, esphome_entries)
        with patch.object(esphome, "declared_device", wraps=esphome.declared_device) as parse:
            for _ in range(3):
                await hass.async_add_executor_job(esphome._read_declared_device, hass, "own.yaml")
            assert parse.call_count == 1
            target.write_text("esphome:\n  name: changed\n")
            os.utime(target, ns=(1, 1))
            assert (await hass.async_add_executor_job(esphome._read_declared_device, hass, "own.yaml")).name == "changed"


class TestFileReadsHideEntitiesAndValues:
    FILE = (
        "esphome:\n  name: own\nsensor:\n  - platform: homeassistant\n    entity_id: lock.vault_door\n"
        "lambda: |-\n  it.printf(0, 0, \"x\");\n"
    )

    async def test_a_read_hides_an_entity_the_key_cannot_read(self, hass, esphome_dir):
        hass.states.async_set("lock.vault_door", "locked")
        (esphome_dir / "own.yaml").write_text(self.FILE)
        content, outcome, _ = await _call("get_esphome_yaml", {"file": "own.yaml"}, _yaml_access_key(), hass)
        body = _json(content)
        assert outcome == "allowed" and "vault_door" not in body["content"]
        assert "entity_id: <redacted-entity>" in body["content"]
        assert body["content_hash"] == content_hash(body["content"])

    async def test_a_read_and_a_search_show_the_same_text(self, hass, esphome_dir):
        hass.states.async_set("lock.vault_door", "locked")
        (esphome_dir / "own.yaml").write_text(self.FILE)
        found, _, _ = await _call("search_esphome_yaml", {"query": "printf", "context_lines": 3}, _yaml_access_key(), hass)
        assert "it.printf" in _json(found)["matches"][0]["text"]
        assert "vault_door" not in _json(found)["matches"][0]["text"]

    async def test_builder_output_hides_an_entity_and_keeps_file_names(self, hass, esphome_dir):
        """Validate echoes the config and device logs print states; a compile log names sensor.cpp."""
        hass.states.async_set("lock.vault_door", "locked")
        hass.states.async_set("sensor.outdoor", "1")
        (esphome_dir / "own.yaml").write_text(self.FILE)
        log = ("[sensor:042] 'Vault' from lock.vault_door: locked\n"
               "src/esphome/components/sensor/sensor.cpp:12: warning in light.h\n"
               "  use_address: porch-light.local\n")
        builder = FakeBuilder(**{"devices/validate": BuilderResult(output=log, success=True, exit_code=0)})
        dash = SimpleNamespace(url="http://b", data={})
        with patch(_DASHBOARD_PATCH, return_value=dash), \
                patch("custom_components.phoenix_mcp.tools.esphome.async_builder_command", builder):
            content, outcome, _ = await _call("validate_esphome_yaml", {"file": "own.yaml"}, _yaml_access_key(), hass)
        output = _json(content)["output"]
        assert outcome == "allowed" and "vault_door" not in output and "<redacted-entity>" in output
        assert "sensor/sensor.cpp:12" in output and "light.h" in output and "porch-light.local" in output

    async def test_an_entity_the_key_can_read_stays(self, hass, esphome_dir):
        hass.states.async_set("lock.vault_door", "locked")
        (esphome_dir / "own.yaml").write_text(self.FILE)
        key = _yaml_access_key(permissions=PermissionTree(domains={"lock": PermissionNode(state="YELLOW")}))
        content, _, _ = await _call("get_esphome_yaml", {"file": "own.yaml"}, key, hass)
        assert "lock.vault_door" in _json(content)["content"]

    async def test_a_read_and_a_search_mask_a_secrets_value_inside_a_scalar(self, hass, esphome_dir):
        (esphome_dir / "own.yaml").write_text(
            "esphome:\n  name: own\nx:\n  url: http://x/housepassword1/y\n# note housepassword1\n")
        content, _, _ = await _call("get_esphome_yaml", {"file": "own.yaml"}, _yaml_access_key(), hass)
        assert "housepassword1" not in _json(content)["content"]
        assert "http://x/<redacted>/y" in _json(content)["content"]
        found, _, _ = await _call("search_esphome_yaml", {"query": "http", "context_lines": 3}, _yaml_access_key(), hass)
        assert "housepassword1" not in json.dumps(_json(found))


class TestSecretsFileThatWillNotConstruct:
    @pytest.mark.parametrize("line", ["pin_date: 2024-13-01", "a: 2020-02-31", "a: !!int abc"])
    async def test_every_read_keeps_working(self, hass, esphome_dir, line):
        (esphome_dir / "secrets.yaml").write_text(f"{line}\nwifi_password: housepassword1\n")
        (esphome_dir / "own.yaml").write_text("esphome:\n  name: own\nnote: see housepassword1\n")
        content, outcome, _ = await _call("get_esphome_yaml", {"file": "own.yaml"}, _yaml_access_key(), hass)
        assert outcome == "allowed"
        assert "housepassword1" not in _json(content)["content"]
        assert "wifi_password" in _json(content)["defined_secrets"]
        _content, outcome, _ = await _call("get_esphome_yaml", {}, _yaml_access_key(), hass)
        assert outcome == "allowed"

    async def test_an_undecodable_secrets_file_leaves_the_other_layers(self, hass, esphome_dir):
        (esphome_dir / "secrets.yaml").write_bytes(b"a: \xff\xfe\n")
        _content, outcome, _ = await _call("get_esphome_yaml", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert outcome == "allowed"


class TestScrubComesBeforeTheBound:
    async def test_metadata_is_redacted_whole(self, hass):
        token = "eyJhbGciOiJIUzI1NiJ9." + "a" * 40 + "." + "b" * 40
        text = "x" * 480 + token
        with patch.object(esphome, "ESPHOME_BUILDER_METADATA_MAX_CHARS", 512):
            clipped = esphome._esphome_metadata_text(text, _yaml_access_key(), hass)
        assert "eyJ" not in clipped

    async def test_output_is_scrubbed_before_the_collector_bounds_it(self, hass):
        secret = "hunter2secretvalue"
        hass.states.async_set("lock.vault_door", "locked")
        view = esphome._esphome_entity_view(_yaml_access_key(), hass)
        scrub = esphome._esphome_output_scrub({secret}, view, hass)
        for line, hidden in ((secret, "hunter2"), (" lock.vault_door", "lock.vau")):
            text, truncated = esphome.collect_output_lines(["x" * 90 + line, "y" * 200], 100, head_ratio=1.0,
                                                           scrub_output=scrub)
            assert truncated and hidden not in text

    async def test_a_commit_message_is_scrubbed_before_its_bound(self, hass, esphome_dir):
        secret = "housepassword1"
        message = "m" * (esphome.ESPHOME_BUILDER_METADATA_MAX_CHARS - 5) + secret
        builder = FakeBuilder(**{"version_history/list_versions": [{"sha": "a" * 40, "message": message}]})
        dash = SimpleNamespace(url="http://b", data={})
        with patch(_DASHBOARD_PATCH, return_value=dash), \
                patch("custom_components.phoenix_mcp.tools.esphome.async_builder_command", builder):
            content, _, _ = await _call("get_esphome_history", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert "house" not in _json(content)["versions"][0]["message"]

    async def test_a_value_holding_a_quote_is_scrubbed_from_an_encoded_result(self, hass, esphome_dir):
        value = 'pass"word12345'
        (esphome_dir / "secrets.yaml").write_text(f"a: '{value}'\n")
        builder = FakeBuilder(**{"automations/get_available": {"triggers": [{"id": f"x{value}"}]}})
        dash = SimpleNamespace(url="http://b", data={})
        with patch(_DASHBOARD_PATCH, return_value=dash), \
                patch("custom_components.phoenix_mcp.tools.esphome.async_builder_command", builder), \
                patch.object(esphome, "_project_esphome_automations", side_effect=lambda result: result):
            content, _, _ = await _call("get_esphome_automations", {"file": "rf-blaster1.yaml"}, _yaml_access_key(), hass)
        assert "word12345" not in content["content"][0]["text"]


class TestAutomationRowsAndMigrationDiff:
    RAW = 'on_boot:\n  - lambda: |-\n      id(x).call("lock.vault_door");\n'
    VIEW = esphome._EntityView(frozenset(), frozenset({"lock"}))

    def test_a_row_shows_no_hidden_entity_and_is_scrubbed_before_its_bound(self, hass):
        parsed = [{"from_line": 1, "to_line": 3, "raw_yaml": self.RAW, "label": "a housepassword1",
                   "location": {"id": "x" * 505 + "housepassword1"}}]
        rows, _warnings = esphome._esphome_automation_rows(
            hass, self.RAW, set(), {"housepassword1"}, parsed, self.VIEW, "rf-blaster1.yaml")
        assert "vault_door" not in rows[0]["yaml"] and "<redacted-entity>" in rows[0]["yaml"]
        assert rows[0]["label"] == "a <redacted>"
        assert "house" not in rows[0]["location"]["id"]

    def test_a_migration_diff_shows_no_hidden_entity(self, hass):
        raw = "entity_id: lock.vault_door\nold: 1\n"
        shown = esphome._esphome_migration_diff(
            hass, raw, {"fromLine": 2, "toLine": 2, "replacement": "new: 1\n"}, set(), "a.yaml", self.VIEW)
        assert shown is not None and "new: 1" in shown[0]
        assert "vault_door" not in shown[0]
