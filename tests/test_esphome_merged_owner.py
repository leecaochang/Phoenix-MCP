"""Who owns an ESPHome file that pulls its configuration in from elsewhere.

A file built on packages or includes could belong to any adopted device, so a key that cannot reach
them all is refused. The Device Builder's validated, merged configuration settles it: its final name
and addresses decide the owner. A file naming a new device then follows the capability, one whose
package points at an adopted device needs that device, and no answer from the Builder keeps the
refusal. A key reaching every device never waits on a validation.

Real entity registry rows, real files in a temporary config directory, and only the Device
Builder's replies scripted.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from homeassistant.config_entries import ConfigEntryState

from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree
from custom_components.phoenix_mcp.esphome_builder import BuilderResult, BuilderUnavailable
from custom_components.phoenix_mcp.esphome_yaml import DeclaredDevice, merged_declared_device
from custom_components.phoenix_mcp.tools import esphome
from tests.runtime_fixtures import (
    FakeBuilder, esphome_call as _call, esphome_entry as _entry, esphome_yaml_access_key as _key,
)

_DASHBOARD_PATCH = "custom_components.phoenix_mcp.tools.esphome._esphome_dashboard"
_COMMAND_PATCH = "custom_components.phoenix_mcp.tools.esphome.async_builder_command"
# A Device Builder template: everything but the name comes from a remote package.
TEMPLATE = (
    "substitutions:\n  name: test-proxy\n  friendly_name: Test Proxy\n"
    "packages:\n  esphome.bluetooth-proxy: github://esphome/bluetooth-proxies/esp32-generic/esp32-generic.yaml@main\n"
    "esphome:\n  name: ${name}\n  friendly_name: ${friendly_name}\n"
    "wifi:\n  ssid: !secret wifi_ssid\n  password: !secret wifi_password\n"
)


def _validated(name: str = "test-proxy", address: str | None = None, *, suffix: bool = False,
               before: str = "") -> str:
    """devices/validate output in the shape the Device Builder prints it."""
    return (
        "INFO ESPHome 2026.11.2\nINFO Reading configuration /config/esphome/proxy.yaml...\n" + before +
        f"esphome:\n  name: {name}\n  friendly_name: Test Proxy\n  name_add_mac_suffix: {str(suffix).lower()}\n"
        "esp32:\n  board: esp32dev\n"
        "api:\n  encryption:\n    key: <removed>\n"
        "wifi:\n  domain: .local\n  networks:\n    - ssid: !secret 'wifi_ssid'\n      password: !secret 'wifi_password'\n"
        f"  use_address: {address or name + '.local'}\n"
        "esp32_ble_tracker:\n  scan_parameters:\n    active: true\n"
        "INFO Configuration is valid!\n"
    )


def _builder(output: str | None = None, *, success: bool = True, error: Exception | None = None) -> FakeBuilder:
    reply = error or BuilderResult(output=output or _validated(), success=success, exit_code=0 if success else 2)
    return FakeBuilder(**{"devices/validate": reply})


def _dash():
    return SimpleNamespace(url="http://127.0.0.1:6052", data={}, last_update_success=True)


def _private(hass, entries, name: str = "private-device"):
    """An adopted device no key here can reach."""
    return _entry(hass, entries, entity_ids=("light.private_device",), state=ConfigEntryState.NOT_LOADED,
                  data={"device_name": name}, title="Private")


def _mine(hass, entries, name: str = "own-device"):
    """An adopted device the default key reaches through its sensor."""
    return _entry(hass, entries, entity_ids=(f"sensor.{name.replace('-', '_')}_rssi",),
                  state=ConfigEntryState.NOT_LOADED, data={"device_name": name}, title="Mine")


@pytest.fixture(autouse=True)
def _fresh_cache():
    esphome._MERGED_DECLARED.clear()
    yield
    esphome._MERGED_DECLARED.clear()


@pytest.fixture
def proxy(esphome_dir):
    (esphome_dir / "proxy.yaml").write_text(TEMPLATE)
    return esphome_dir / "proxy.yaml"


async def _read(hass, key=None):
    _content, outcome, _ = await _call("get_esphome_yaml", {"file": "proxy.yaml"}, key or _key(), hass)
    return outcome


class TestMergedDeclaredDevice:
    """Reading the device from the validation output."""

    def test_the_final_name_and_address(self):
        assert merged_declared_device(_validated()) == DeclaredDevice("test-proxy", False, ("test-proxy.local",), True)

    def test_a_package_address_is_kept(self):
        assert merged_declared_device(_validated(address="192.168.1.50")).addresses == ("192.168.1.50",)

    def test_the_mac_suffix_flag(self):
        assert merged_declared_device(_validated(suffix=True)).mac_suffix is True

    def test_warnings_before_the_configuration_are_skipped(self):
        found = merged_declared_device(_validated(before="WARNING GPIO2 is a strapping PIN\n"))
        assert found is not None and found.name == "test-proxy"

    @pytest.mark.parametrize("output", [
        _validated().replace("INFO Configuration is valid!\n", "ERROR Invalid config\n"),
        _validated().replace("use_address: test-proxy.local", "use_address: !secret 'proxy_ip'"),
        _validated().replace("  name: test-proxy\n", "  name: !secret 'proxy_name'\n"),
        _validated().replace("  name: test-proxy\n", ""),
        "INFO Configuration is valid!\n",
        "",
    ], ids=["not_valid", "secret_address", "secret_name", "no_name", "no_configuration", "empty"])
    def test_anything_short_of_a_plain_name_and_address_settles_nothing(self, output):
        assert merged_declared_device(output) is None


class TestOwnerFromTheMergedConfiguration:
    """The scope decision for a template-built file, with one adopted device out of reach."""

    async def test_a_new_device_follows_the_capability(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "allowed"
        assert builder.args_for("devices/validate") == {"configuration": "proxy.yaml", "show_secrets": False}

    async def test_without_the_builder_it_needs_every_device(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=None):
            assert await _read(hass) == "denied"

    @pytest.mark.parametrize("builder", [
        _builder(error=BuilderUnavailable("down")),
        _builder(success=False),
        _builder("INFO Reading configuration\nERROR Could not find package\n", success=False),
        _builder(_validated().replace("  name: test-proxy\n", "")),
    ], ids=["unreachable", "invalid", "package_missing", "unparseable"])
    async def test_no_answer_keeps_the_refusal(self, hass, proxy, esphome_entries, builder):
        _private(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "denied"

    @pytest.mark.parametrize("output", [
        _validated(address="private-device.local"),
        _validated(name="private-device"),
    ], ids=["package_address", "package_name"])
    async def test_a_package_pointing_at_an_adopted_device_needs_it(self, hass, proxy, esphome_entries, output):
        _private(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, _builder(output)):
            assert await _read(hass) == "denied"

    async def test_a_package_address_of_a_device_the_key_reaches_is_allowed(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        _mine(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), \
                patch(_COMMAND_PATCH, _builder(_validated(address="own-device.local"))):
            assert await _read(hass) == "allowed"

    async def test_a_key_reaching_every_device_never_validates(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        everything = _key(permissions=PermissionTree(domains={
            "light": PermissionNode(state="GREEN"), "sensor": PermissionNode(state="GREEN")}))
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass, everything) == "allowed"
        assert builder.calls == []

    async def test_a_self_contained_file_never_validates(self, hass, esphome_dir, esphome_entries):
        (esphome_dir / "proxy.yaml").write_text("esphome:\n  name: test-proxy\n")
        _private(hass, esphome_entries)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "allowed"
        assert builder.calls == []

    async def test_the_listing_shows_the_new_device(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, _builder()):
            rows = await esphome._esphome_listing(hass, _key())
        assert "proxy.yaml" in {row["file"] for row in rows}

    async def test_a_listing_resolves_a_bounded_number_of_files(self, hass, esphome_dir, esphome_entries):
        for index in range(6):
            (esphome_dir / f"proxy{index}.yaml").write_text(TEMPLATE)
        _private(hass, esphome_entries)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder), \
                patch.object(esphome, "ESPHOME_MERGED_CONFIG_MAX_FILES", 2):
            rows = await esphome._esphome_listing(hass, _key())
        assert len(builder.calls) == 2
        assert len([row for row in rows if row["file"].startswith("proxy")]) == 2


class TestReuse:
    """One validation serves later decisions until the file changes or the window passes."""

    async def test_reads_reuse_one_validation(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            for _ in range(3):
                assert await _read(hass) == "allowed"
            assert len(builder.calls) == 1
            proxy.write_text(TEMPLATE + "logger:\n")
            os.utime(proxy, ns=(1, 1))
            assert await _read(hass) == "allowed"
        assert len(builder.calls) == 2

    async def test_the_window_passes(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            await _read(hass)
            with patch.object(esphome.time, "monotonic",
                              return_value=esphome.time.monotonic() + esphome.ESPHOME_MERGED_CONFIG_TTL_SECONDS + 1):
                await _read(hass)
        assert len(builder.calls) == 2

    async def test_a_failed_validation_is_reused_as_a_refusal(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder(success=False)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "denied"
            assert await _read(hass) == "denied"
        assert len(builder.calls) == 1

    async def test_an_unreachable_builder_is_asked_again(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder(error=BuilderUnavailable("down"))
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            await _read(hass)
            await _read(hass)
        assert len(builder.calls) == 2

    async def test_a_file_that_keeps_changing_during_validation_settles_nothing(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        times = iter(range(2, 100))

        def change(_args):
            proxy.write_text(TEMPLATE + "logger:\n")
            stamp = next(times)
            os.utime(proxy, ns=(stamp, stamp))
            return BuilderResult(output=_validated(), success=True, exit_code=0)
        builder = FakeBuilder(**{"devices/validate": change})
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "denied"
        assert len(builder.calls) == 2

    async def test_a_file_that_settles_after_one_change_is_validated_again(self, hass, proxy, esphome_entries):
        """A save writes twice; a validation caught between the writes runs once more on the settled file."""
        _private(hass, esphome_entries)
        changed = []

        def change(_args):
            if not changed:
                proxy.write_text(TEMPLATE + "logger:\n")
                os.utime(proxy, ns=(2, 2))
                changed.append(True)
            return BuilderResult(output=_validated(), success=True, exit_code=0)
        builder = FakeBuilder(**{"devices/validate": change})
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            assert await _read(hass) == "allowed"
        assert len(builder.calls) == 2

    async def test_a_build_reuses_only_a_recent_validation(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        builder = _builder()
        later = esphome.time.monotonic() + esphome.ESPHOME_MERGED_CONFIG_FRESH_SECONDS + 1
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            await _read(hass)
            with patch.object(esphome.time, "monotonic", return_value=later):
                refusal, _path, _rel = await esphome._esphome_file_precheck(
                    hass, _key(), {"file": "proxy.yaml"}, "compile_esphome_firmware", write=True)
        assert refusal is None
        assert len(builder.calls) == 2


class TestActionsThatReachTheDevice:
    """A file naming a device the key reaches, whose package adds another device's address."""

    @pytest.fixture
    def named(self, esphome_dir):
        (esphome_dir / "own-device.yaml").write_text(TEMPLATE.replace("name: test-proxy", "name: own-device"))

    async def test_a_read_needs_only_the_named_device(self, hass, named, esphome_entries):
        _private(hass, esphome_entries)
        _mine(hass, esphome_entries)
        builder = _builder(_validated(name="own-device", address="private-device.local"))
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            _content, outcome, _ = await _call("get_esphome_yaml", {"file": "own-device.yaml"}, _key(), hass)
        assert outcome == "allowed" and builder.calls == []

    @pytest.mark.parametrize("write, reaches", [(True, None), (False, True)], ids=["build", "logs"])
    async def test_reaching_the_device_needs_the_package_address_too(self, hass, named, esphome_entries, write, reaches):
        _private(hass, esphome_entries)
        _mine(hass, esphome_entries)
        builder = _builder(_validated(name="own-device", address="private-device.local"))
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            refusal, _path, _rel = await esphome._esphome_file_precheck(
                hass, _key(), {"file": "own-device.yaml"}, "tool", write=write, reaches_device=reaches)
        assert refusal is not None and refusal[1] == "denied"

    async def test_reaching_the_device_with_its_own_address_is_allowed(self, hass, named, esphome_entries):
        _private(hass, esphome_entries)
        _mine(hass, esphome_entries)
        builder = _builder(_validated(name="own-device"))
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            refusal, _path, _rel = await esphome._esphome_file_precheck(
                hass, _key(), {"file": "own-device.yaml"}, "tool", reaches_device=True)
        assert refusal is None and len(builder.calls) == 1


class TestChangesThatKeepTheDevice:
    """A change to a template-built file is judged by the Builder's answer when it keeps what decides the device."""

    @pytest.mark.parametrize("after, same", [
        (TEMPLATE + "sensor:\n  - platform: uptime\n    name: Uptime\n", True),
        (TEMPLATE + "# a comment\n", True),
        (TEMPLATE.replace("friendly_name: Test Proxy", "friendly_name: Renamed"), False),
        (TEMPLATE.replace("@main", "@dev"), False),
        (TEMPLATE + "packages:\n  more: !include more.yaml\n", False),
        (TEMPLATE.replace("wifi:\n", "wifi:\n  use_address: 10.0.0.9\n"), False),
        ("a: [unclosed\n", False),
    ], ids=["new_component", "comment", "substitution", "package_ref", "new_package", "address", "unparseable"])
    def test_provenance(self, after, same):
        assert esphome._esphome_same_provenance(TEMPLATE, after) is same

    async def test_a_change_that_keeps_it_takes_the_builder_answer(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        after = TEMPLATE + "sensor:\n  - platform: uptime\n    name: Uptime\n"
        own = esphome.declared_device(after)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, _builder()):
            declared = await esphome._esphome_draft_declared(hass, _key(), "proxy.yaml", TEMPLATE, after, own)
        assert declared.self_contained and esphome._esphome_file_in_scope(
            hass, _key(), "proxy.yaml", write=True, declared=declared)

    async def test_a_change_to_what_decides_it_keeps_the_strict_rule(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        after = TEMPLATE.replace("@main", "@dev")
        own = esphome.declared_device(after)
        builder = _builder()
        with patch(_DASHBOARD_PATCH, return_value=_dash()), patch(_COMMAND_PATCH, builder):
            declared = await esphome._esphome_draft_declared(hass, _key(), "proxy.yaml", TEMPLATE, after, own)
        assert declared == own and builder.calls == []
        assert not esphome._esphome_file_in_scope(hass, _key(), "proxy.yaml", write=True, declared=declared)

    async def test_a_package_pointing_elsewhere_still_needs_that_device(self, hass, proxy, esphome_entries):
        _private(hass, esphome_entries)
        after = TEMPLATE + "logger:\n"
        own = esphome.declared_device(after)
        with patch(_DASHBOARD_PATCH, return_value=_dash()), \
                patch(_COMMAND_PATCH, _builder(_validated(address="private-device.local"))):
            declared = await esphome._esphome_draft_declared(hass, _key(), "proxy.yaml", TEMPLATE, after, own)
        assert not esphome._esphome_file_in_scope(hass, _key(), "proxy.yaml", write=True, declared=declared)
