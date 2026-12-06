"""A device with no entity at all is a tidy-up, where it is likely left over.

Built on Home Assistant's real device and entity registries. A disabled entity still counts as an
entity; a disabled device, a service, a hub, a parent of child devices, a device whose integration is
not running, and a device younger than a day are never reported. A child device is checked like any
other. When its one integration can remove a device and MESA would not refuse a device with no
entity, the fix asks it to through remove_device, and the Health grant may make exactly that call;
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

from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import sections, tidy
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings
from custom_components.phoenix_mcp.policy_engine import Permission
from tests.runtime_fixtures import mesa_off_store


def _ctx(hass, *, days: float = 2, exclusions=None, data=None) -> ScanContext:
    data = data or PhoenixData(store=mesa_off_store(), rate_limiter=MagicMock(), audit=MagicMock())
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


@pytest.mark.parametrize(("mode", "stored_profile", "offered"), [
    ("off", False, True),
    ("advisory", False, True),
    ("advisory", True, False),
    ("enforced", False, False),
], ids=["off", "advisory", "advisory_with_profile", "enforced"])
async def test_the_removal_fix_is_offered_only_where_mesa_lets_it_run(hass, garden, mode, stored_profile, offered):
    # A device with no entity gives MESA nothing to resolve policy through; where MESA then refuses,
    # remove_device always would, so the step stays Home Assistant's.
    device = _device(hass, garden, "Old valve")
    store = mesa_off_store()
    store.get_settings.return_value = GlobalSettings(mesa_mode=mode)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), mesa=await async_setup_mesa(hass, mode))
    if stored_profile:
        data.mesa.store.set_device_profile(device.id, SemanticProfile.from_dict(
            device.id, {"semantic_profile": {"operational_boundaries": {"control_mode": "prohibited"}}},
            default_origin=MetadataOrigin.USER))
    ctx = _ctx(hass, data=data)
    [finding] = sections._runnable_removals(ctx, await _found(hass, ctx, hook=lambda *_args: True))
    if offered:
        assert finding.fix == {"kind": "device_remove", "tool": "remove_device", "target": device.id}
    else:
        assert finding.fix is None and finding.manual == "remove_in_ha"


async def test_a_bluetooth_adapter_has_no_entity_by_design(hass):
    entry = MockConfigEntry(domain="bluetooth", title="Proxy", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("bluetooth", "AA:BB")},
                                           name="Bluetooth Proxy")
    assert await _empty(hass, _ctx(hass)) == []
