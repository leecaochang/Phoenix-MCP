"""A device with no entity at all is a tidy-up, where it is likely left over.

Built on Home Assistant's real device and entity registries. A disabled entity still counts as an
entity; a disabled device, a service, a hub, a parent of child devices, a device whose integration is
not running, a device younger than a day, and the only device of a config entry with no entity at all
(it stands for the entry's services) are never reported. A child device is checked like any
other. When its one integration can remove a device and the guardrails would not refuse a device
with no entity, the fix asks it to through remove_device, and the Health grant may make exactly that call;
otherwise the step is Home Assistant's.
"""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import sections, tidy
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings
from custom_components.phoenix_mcp.policy_engine import Permission
from tests.runtime_fixtures import settings_store


def _ctx(hass, *, days: float = 2, exclusions=None, data=None) -> ScanContext:
    data = data or PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())
    return ScanContext(hass, data, MagicMock(), HealthSettings(), exclusions or {}, frozenset(),
                       utcnow() + timedelta(days=days))


async def _found(hass, ctx, hook=None) -> list:
    async def removal_hook(_hass, _entry):
        return hook

    with (patch.object(tidy, "resolve_device_registry_access", lambda *_args: Permission.READ),
          patch.object(tidy, "device_removal_hook", removal_hook)):
        return await tidy._empty_devices(ctx)


async def _empty(hass, ctx) -> list[str]:
    found = await _found(hass, ctx)
    for finding in found:
        assert finding.problem == "device_no_entities" and finding.section == "tidy"
        assert finding.manual == "remove_in_ha" and finding.fix is None
    return sorted(finding.name for finding in found)


@pytest.fixture
def garden(hass):
    entry = MockConfigEntry(domain="garden", title="Garden hub", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    # A working entity, so that the entry is not one that only provides services.
    er.async_get(hass).async_get_or_create("sensor", "garden", "hub_status", config_entry=entry)
    return entry


def _device(hass, entry, name, **extra):
    return dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id,
                                                  identifiers={("garden", name)}, name=name, **extra)


async def test_a_device_with_no_entity_is_reported(hass, garden):
    _device(hass, garden, "Old valve")
    used = _device(hass, garden, "Pump")
    er.async_get(hass).async_get_or_create("switch", "garden", "pump", config_entry=garden, device_id=used.id)
    assert await _empty(hass, _ctx(hass)) == ["Old valve"]


async def test_a_disabled_entity_still_counts(hass, garden):
    device = _device(hass, garden, "Spare valve")
    er.async_get(hass).async_get_or_create("switch", "garden", "spare", config_entry=garden, device_id=device.id,
                                           disabled_by=er.RegistryEntryDisabler.USER)
    assert await _empty(hass, _ctx(hass)) == []


async def test_disabled_service_and_new_devices_are_skipped(hass, garden):
    _device(hass, garden, "Disabled valve", disabled_by=dr.DeviceEntryDisabler.USER)
    _device(hass, garden, "Cloud account", entry_type=dr.DeviceEntryType.SERVICE)
    assert await _empty(hass, _ctx(hass)) == []
    _device(hass, garden, "New valve")
    assert await _empty(hass, _ctx(hass, days=0)) == []
    assert await _empty(hass, _ctx(hass)) == ["New valve"]


async def test_a_hub_and_a_parent_are_skipped_and_an_empty_child_is_reported(hass, garden):
    hub = _device(hass, garden, "Bridge")
    _device(hass, garden, "Sensor behind bridge", via_device_id=hub.id)
    parent = _device(hass, garden, "Controller")
    dr.async_get(hass).async_get_or_create_child(config_entry_id=garden.entry_id, identifiers={("garden", "zone")},
                                                 name="Zone 1", parent_device_id=parent.id)
    assert hub.id
    assert await _empty(hass, _ctx(hass)) == ["Sensor behind bridge", "Zone 1"]


@pytest.mark.parametrize("state", [ConfigEntryState.SETUP_RETRY, ConfigEntryState.SETUP_ERROR,
                                   ConfigEntryState.NOT_LOADED])
async def test_a_device_whose_integration_is_not_running_is_skipped(hass, state):
    entry = MockConfigEntry(domain="garden", title="Garden hub", state=state)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "garden", "hub_status", config_entry=entry)
    _device(hass, entry, "Old valve")
    assert await _empty(hass, _ctx(hass)) == []


async def test_an_excluded_device_is_skipped(hass, garden):
    device = _device(hass, garden, "Old valve")
    assert await _empty(hass, _ctx(hass, exclusions={"devices": [device.id]})) == []
    assert await _empty(hass, _ctx(hass, exclusions={"integrations": ["garden"]})) == []


async def test_a_device_its_integration_can_remove_gets_the_removal_fix(hass, garden):
    device = _device(hass, garden, "Old valve")
    [finding] = await _found(hass, _ctx(hass), hook=lambda *_args: True)
    assert finding.fix == {"kind": "device_remove", "tool": "remove_device", "target": device.id}
    assert finding.manual is None
    scope = build_scope([{"ref": "hf_1", **finding.to_dict()}], frozenset(), object())
    assert device.id in scope.write_devices
    assert health_call_refusal(scope, "remove_device", {"device_id": device.id}) is None
    # The tool binds the owner it resolved before the approval is created.
    assert health_call_refusal(scope, "remove_device", {"device_id": device.id, "config_entry_id": garden.entry_id}) is None
    for refused in ({"device_id": "other"}, {"device_id": device.id, "name": "Valve"}):
        assert health_call_refusal(scope, "remove_device", refused), refused


@pytest.mark.parametrize(("rule", "offered"), [
    (None, True),
    ("allow", True),
    ("confirm", False),
    ("read_only", False),
], ids=["no_rule", "allow", "confirm", "read_only"])
async def test_the_removal_fix_is_offered_only_where_the_rules_let_it_run(hass, garden, rule, offered):
    """A device with no entity is judged by its own rule; where that refuses, the step stays Home Assistant's."""
    device = _device(hass, garden, "Old valve")
    data = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    if rule is not None:
        await data.rules.async_set(hass, "devices", device.id, rule)
    ctx = _ctx(hass, data=data)
    [finding] = sections._runnable_removals(ctx, await _found(hass, ctx, hook=lambda *_args: True))
    if offered:
        assert finding.fix == {"kind": "device_remove", "tool": "remove_device", "target": device.id}
    else:
        assert finding.fix is None and finding.manual == "remove_in_ha"


async def test_a_bluetooth_adapter_has_no_entity_by_design(hass):
    entry = MockConfigEntry(domain="bluetooth", title="Proxy", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "bluetooth", "proxy_status", config_entry=entry)
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("bluetooth", "AA:BB")},
                                           name="Bluetooth Proxy")
    assert await _empty(hass, _ctx(hass)) == []


@pytest.fixture
def file_tools(hass):
    """An entry that provides services only, and registers one device to stand for them."""
    entry = MockConfigEntry(domain="file_tools", title="File tools", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    _device(hass, entry, "File tools")
    return entry


async def test_the_only_device_of_an_entry_with_no_entity_stands_for_its_services(hass, garden, file_tools):
    """Another entry's left-over device is still reported beside it."""
    _device(hass, garden, "Old valve")
    assert await _empty(hass, _ctx(hass)) == ["Old valve"]


@pytest.mark.parametrize("disabled_by", [None, er.RegistryEntryDisabler.USER], ids=["enabled", "disabled"])
async def test_the_only_device_of_an_entry_with_an_entity_is_reported(hass, file_tools, disabled_by):
    """The entry's one entity belongs to no device; a disabled one counts too."""
    er.async_get(hass).async_get_or_create("sensor", "file_tools", "status", config_entry=file_tools,
                                           disabled_by=disabled_by)
    assert await _empty(hass, _ctx(hass)) == ["File tools"]


async def test_one_of_several_devices_without_entities_is_reported(hass, file_tools):
    _device(hass, file_tools, "Old tools")
    assert await _empty(hass, _ctx(hass)) == ["File tools", "Old tools"]
