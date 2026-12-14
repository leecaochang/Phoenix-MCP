"""A restored entity counts as left over only when its integration is running or gone.

At start Home Assistant writes a restored unavailable state for every enabled registry entity that
has no state yet, including every entity of a config entry in setup retry or setup error. Those are
not left over: removing them would lose their settings and history, so the scan reports only the
entities of a loaded entry or of a removed one. An entity set up from YAML has no config entry, so its
platform stands in: it is left over only when its platform or integration loaded and the platform is
not on Home Assistant's setup error list, or when Home Assistant cannot find its integration at all.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_START
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings


@pytest.mark.parametrize(("state", "reported"), [
    (ConfigEntryState.LOADED, True),
    (ConfigEntryState.SETUP_RETRY, False),
    (ConfigEntryState.SETUP_ERROR, False),
    (ConfigEntryState.MIGRATION_ERROR, False),
    (ConfigEntryState.NOT_LOADED, False),
    (None, False),
], ids=["loaded", "setup_retry", "setup_error", "migration_error", "not_loaded", "no_config_entry_not_loaded"])
async def test_only_a_running_or_missing_owner_makes_an_entity_left_over(hass, state, reported):
    registry = er.async_get(hass)
    owner = None
    if state is not None:
        owner = MockConfigEntry(domain="garden", title="Garden hub", state=state)
        owner.add_to_hass(hass)
    # Without an entry, a real integration that is not loaded: one Home Assistant cannot find is left over.
    entity = registry.async_get_or_create("sensor", "garden" if owner else "derivative", "soil_1", config_entry=owner,
                                          original_name="Soil moisture")
    # Home Assistant's own start listener writes the restored state, as after a restart.
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    await hass.async_block_till_done()
    assert hass.states.get(entity.entity_id).attributes.get("restored") is True

    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())
    with patch.object(ScanContext, "readable", lambda _self, _entity_id: True):
        findings = await sections.devices(ctx)
    left_over = [f for f in findings if f.problem == "entity_left_over"]
    if not reported:
        assert left_over == []
        return
    assert [f.object_id for f in left_over] == [entity.entity_id]
    assert left_over[0].fix == {"kind": "entity_remove", "tool": "delete_entity", "target": entity.entity_id}
    assert left_over[0].params["integration_present"] is (owner is not None)


async def _restored_yaml_entity(hass, platform: str = "derivative") -> str:
    entity = er.async_get(hass).async_get_or_create("sensor", platform, "soil_1", original_name="Soil moisture")
    hass.bus.async_fire(EVENT_HOMEASSISTANT_START)
    await hass.async_block_till_done()
    assert hass.states.get(entity.entity_id).attributes.get("restored") is True
    return entity.entity_id


async def _left_over_ids(hass) -> list[str]:
    ctx = ScanContext(hass, MagicMock(health_store=MagicMock(first_seen={})), MagicMock(), HealthSettings(), {},
                      frozenset(), utcnow())
    with patch.object(ScanContext, "readable", lambda _self, _entity_id: True):
        findings = await sections.devices(ctx)
    return [f.object_id for f in findings if f.problem == "entity_left_over"]


@pytest.mark.parametrize(("loaded", "errors", "reported"), [
    ({"derivative.sensor"}, {}, True),
    ({"derivative"}, {}, True),
    (set(), {"derivative.sensor": None}, False),
    ({"derivative"}, {"derivative.sensor": None}, False),
    (set(), {}, False),
], ids=["platform_loaded", "integration_loaded", "platform_failed", "integration_up_platform_failed",
        "nothing_loaded"])
async def test_an_entity_set_up_from_yaml_is_left_over_only_when_its_platform_runs(hass, loaded, errors, reported):
    entity_id = await _restored_yaml_entity(hass)
    hass.config.components.update(loaded)
    hass.data[sections._SETUP_ERRORS_KEY] = errors
    assert await _left_over_ids(hass) == ([entity_id] if reported else [])


@pytest.mark.parametrize("errors", [{}, {"garden_gone.sensor": None}], ids=["no_error", "platform_failed"])
async def test_an_entity_set_up_from_yaml_by_an_integration_that_is_gone_is_left_over(hass, errors):
    """A custom integration removed from disk never starts again, so its entities are left over."""
    entity_id = await _restored_yaml_entity(hass, "garden_gone")
    hass.data[sections._SETUP_ERRORS_KEY] = errors
    assert await _left_over_ids(hass) == [entity_id]
