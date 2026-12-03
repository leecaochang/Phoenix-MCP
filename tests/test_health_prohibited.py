"""MESA Prohibited entities stay out of a Health grant's reach whenever the grant reads them.

A scan records which entities MESA prohibits for its own filtering, but the grant outlives the
scan. These tests change MESA after the scan, start a grant with no stored scan, and clear the
scan results, and check the grant still cannot read an entity MESA prohibits at that moment.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.policy_engine import Permission, resolve, resolve_config_entry_registry_write
from custom_components.phoenix_mcp.rate_limiter import RateLimiter


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


async def _mesa(hass: HomeAssistant, data: PhoenixData, mode: str = "enforced") -> None:
    await data.store.async_patch_settings(mesa_mode=mode)
    data.mesa = await async_setup_mesa(hass, mode)


def _prohibit(data: PhoenixData, entity_id: str) -> None:
    data.mesa.store.set(entity_id, SemanticProfile.from_dict(
        entity_id, {"semantic_profile": {"operational_boundaries": {"control_mode": "prohibited"}}},
        default_origin=MetadataOrigin.USER))


async def _admin(hass: HomeAssistant, name: str):
    return await hass.auth.async_create_user(name, group_ids=["system-admin"])


async def test_an_entity_prohibited_after_the_scan_is_unreadable_to_the_grant(hass, health):
    """A profile made Prohibited after the stored scan applies to the grant's next read."""
    hass.states.async_set("switch.vault_power", "on")
    await _mesa(hass, health)
    health.health_store.add_scan({"id": "s1", "findings": [], "coverage": {}, "prohibited": []})
    key = await health.health.async_start((await _admin(hass, "Admin")).id)
    _prohibit(health, "switch.vault_power")
    assert resolve("switch.vault_power", key, hass) == Permission.DENY


async def test_a_grant_started_before_any_scan_cannot_read_a_prohibited_entity(hass, health):
    """With no stored scan the grant's snapshot is empty, yet MESA Prohibited still holds."""
    hass.states.async_set("switch.vault_power", "on")
    hass.states.async_set("light.hall", "on")
    await _mesa(hass, health)
    _prohibit(health, "switch.vault_power")
    key = await health.health.async_start((await _admin(hass, "Admin")).id)
    assert resolve("switch.vault_power", key, hass) == Permission.DENY
    assert resolve("light.hall", key, hass) == Permission.READ


async def test_clear_scan_results_keeps_a_prohibited_entity_unreadable(hass, health):
    """Clear Scan Results drops the scan's snapshot, but not MESA's current answer."""
    hass.states.async_set("switch.vault_power", "on")
    await _mesa(hass, health)
    _prohibit(health, "switch.vault_power")
    health.health_store.add_scan({"id": "s1", "findings": [], "coverage": {}, "prohibited": ["switch.vault_power"]})
    key = await health.health.async_start((await _admin(hass, "Admin")).id)
    assert resolve("switch.vault_power", key, hass) == Permission.DENY
    assert await health.health.async_clear_results()
    assert resolve("switch.vault_power", key, hass) == Permission.DENY


async def test_mesa_off_leaves_every_entity_readable(hass, health):
    """With MESA off nothing is prohibited, as the scan itself reads it."""
    hass.states.async_set("switch.vault_power", "on")
    await _mesa(hass, health)
    _prohibit(health, "switch.vault_power")
    await health.store.async_patch_settings(mesa_mode="off")
    key = await health.health.async_start((await _admin(hass, "Admin")).id)
    assert resolve("switch.vault_power", key, hass) == Permission.READ


async def test_a_config_entry_with_a_prohibited_entity_is_denied_to_the_grant(hass, health):
    """An integration entry owning an entity MESA prohibits now is refused as a whole."""
    entry = MockConfigEntry(domain="demo_power", title="Power")
    entry.add_to_hass(hass)
    switch = er.async_get(hass).async_get_or_create("switch", "demo_power", "vault", config_entry=entry)
    hass.states.async_set(switch.entity_id, "on")
    await _mesa(hass, health)
    key = await health.health.async_start((await _admin(hass, "Admin")).id)
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.READ
    _prohibit(health, switch.entity_id)
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.DENY
