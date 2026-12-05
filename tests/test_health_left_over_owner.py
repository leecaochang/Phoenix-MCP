"""A restored entity counts as left over only when its integration is running or gone.

At start Home Assistant writes a restored unavailable state for every enabled registry entity that
has no state yet, including every entity of a config entry in setup retry or setup error. Those are
not left over: removing them would lose their settings and history, so the scan reports only the
entities of a loaded entry or of none.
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
    (None, True),
], ids=["loaded", "setup_retry", "setup_error", "migration_error", "not_loaded", "no_config_entry"])
async def test_only_a_running_or_missing_owner_makes_an_entity_left_over(hass, state, reported):
    registry = er.async_get(hass)
    owner = None
    if state is not None:
        owner = MockConfigEntry(domain="garden", title="Garden hub", state=state)
        owner.add_to_hass(hass)
    entity = registry.async_get_or_create("sensor", "garden", "soil_1", config_entry=owner,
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
