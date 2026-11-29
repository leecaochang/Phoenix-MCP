"""Permission resolution, entity filtering, target flattening and response redaction."""

from __future__ import annotations

import ast
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import attr
import pytest
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_registry import RegistryEntryHider
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import policy_engine
from custom_components.phoenix_mcp.policy_engine import (
    Permission,
    call_needs_physical_gate,
    config_entry_registry_context,
    device_config_entry_ids,
    filter_entities_for_access_key,
    filter_service_response,
    get_effective_hint,
    parse_relative_time,
    resolve,
    resolve_config_entry_registry_access,
    resolve_config_entry_registry_write,
    resolve_device_registry_access,
    resolve_device_registry_write,
    resolve_registry_access,
    resolve_intent_entities,
    resolve_service_targets,
    scrub_sensitive_attributes,
    service_target_binding_valid,
)
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.policy_engine import _phoenix_owned_device


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def _make_access_key(
    pass_through: bool = False,
    domains: dict | None = None,
    devices: dict | None = None,
    entities: dict | None = None,
    cap_restart: str = "deny",
) -> AccessKeyRecord:
    return AccessKeyRecord(
        id="test-id",
        name="test",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="admin",
        pass_through=pass_through,
        cap_restart=cap_restart,
        permissions=PermissionTree(
            domains={k: PermissionNode(state=v) for k, v in (domains or {}).items()},
            devices={k: PermissionNode(state=v) for k, v in (devices or {}).items()},
            entities={k: PermissionNode(state=v) for k, v in (entities or {}).items()},
        ),
    )


def _node(state: str, hint: str | None = None) -> PermissionNode:
    return PermissionNode(state=state, hint=hint)


@pytest.mark.parametrize('domain_state,device_state,entity_state', product(
    (None, 'GREY', 'YELLOW', 'GREEN', 'RED'), repeat=3,
))
async def test_companion_uses_ordinary_light_tree_precedence(hass, device_env, domain_state, device_state, entity_state):
    entity = device_env['light_main']
    access_key = _make_access_key(
        domains={'light':domain_state} if domain_state else {},
        devices={device_env['device'].id:device_state} if device_state else {},
        entities={entity.entity_id:entity_state} if entity_state else {},
    )
    ordinary = resolve(entity.entity_id, access_key, hass)
    access_key.persona = 'home_companion'
    assert resolve(entity.entity_id, access_key, hass) == ordinary


@pytest.fixture
def config_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(domain="test_integration", entry_id="test_entry")
    entry.add_to_hass(hass)
    return entry


@pytest.fixture
def entity_reg(hass: HomeAssistant) -> er.EntityRegistry:
    return er.async_get(hass)


@pytest.fixture
def device_reg(hass: HomeAssistant) -> dr.DeviceRegistry:
    return dr.async_get(hass)


@pytest.fixture
def basic_env(hass: HomeAssistant, config_entry: MockConfigEntry):
    hass.states.async_set("light.kitchen", "on", {"friendly_name": "Kitchen"})
    hass.states.async_set("sensor.temp", "22", {"unit_of_measurement": "C"})
    hass.states.async_set("lock.front_door", "locked", {})
    hass.states.async_set("phoenix_mcp.internal_sensor", "on", {})
    return hass


@pytest.fixture
def registered_env(hass: HomeAssistant, config_entry: MockConfigEntry, entity_reg):
    """Entities registered in both the state machine and the entity registry."""
    lights = {}
    for slug, unique in [("kitchen", "uid_light_kitchen"), ("hallway", "uid_light_hallway")]:
        entry = entity_reg.async_get_or_create(
            "light", "test_integration", unique,
            config_entry=config_entry,
            suggested_object_id=slug,
        )
        hass.states.async_set(entry.entity_id, "on", {})
        lights[slug] = entry

    sensors = {}
    for slug, unique in [("temp", "uid_sensor_temp")]:
        entry = entity_reg.async_get_or_create(
            "sensor", "test_integration", unique,
            config_entry=config_entry,
            suggested_object_id=slug,
        )
        hass.states.async_set(entry.entity_id, "22", {})
        sensors[slug] = entry

    return {"lights": lights, "sensors": sensors}


@pytest.fixture
def device_env(hass: HomeAssistant, config_entry: MockConfigEntry, entity_reg, device_reg):
    area_reg = __import__(
        "homeassistant.helpers.area_registry", fromlist=["async_get"]
    ).async_get(hass)
    area = area_reg.async_create("Living Room")

    device = device_reg.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={("test_integration", "device_living")},
        name="Living Room Hub",
    )
    device_reg.async_update_device(device.id, area_id=area.id)
    device = device_reg.async_get(device.id)

    # light.living_main - in device, domain light
    light_main = entity_reg.async_get_or_create(
        "light", "test_integration", "living_main",
        config_entry=config_entry,
        device_id=device.id,
    )
    hass.states.async_set(light_main.entity_id, "on", {})

    # light.living_accent - in device, domain light
    light_accent = entity_reg.async_get_or_create(
        "light", "test_integration", "living_accent",
        config_entry=config_entry,
        device_id=device.id,
    )
    hass.states.async_set(light_accent.entity_id, "off", {})

    # sensor.living_temp - in device, domain sensor (different domain - diagnostic)
    sensor = entity_reg.async_get_or_create(
        "sensor", "test_integration", "living_temp",
        config_entry=config_entry,
        device_id=device.id,
    )
    hass.states.async_set(sensor.entity_id, "21", {})

    return {
        "area": area,
        "device": device,
        "light_main": light_main,
        "light_accent": light_accent,
        "sensor": sensor,
    }


@pytest.fixture
def part_env(hass, device_env, config_entry, entity_reg, device_reg):
    """A child device that is a part of the hub, plus a via-device dependent."""
    hub = device_env["device"]
    part = device_reg.async_get_or_create_child(
        config_entry_id=config_entry.entry_id,
        identifiers={("test_integration", "hub-outlet")},
        name="Outlet",
        parent_device_id=hub.id,
    )
    part_light = entity_reg.async_get_or_create(
        "light", "test_integration", "hub-outlet-light",
        config_entry=config_entry,
        device_id=part.id,
    )
    hass.states.async_set(part_light.entity_id, "on")
    dependent = device_reg.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={("test_integration", "hub-dependent")},
        name="Dependent",
        via_device_id=hub.id,
    )
    dependent_light = entity_reg.async_get_or_create(
        "light", "test_integration", "hub-dependent-light",
        config_entry=config_entry,
        device_id=dependent.id,
    )
    hass.states.async_set(dependent_light.entity_id, "on")
    return {
        "hub": hub,
        "part": part,
        "part_light": part_light.entity_id,
        "dependent": dependent,
        "dependent_light": dependent_light.entity_id,
    }


@pytest.mark.usefixtures("requires_child_devices")
class TestChildDeviceAuthority:
    """A main device's node governs its child devices; via_device does not."""

    def test_parent_red_blocks_child_entity_despite_domain_grant(self, hass, part_env):
        key = _make_access_key(
            domains={"light": "GREEN"}, devices={part_env["hub"].id: "RED"}
        )
        assert resolve(part_env["part_light"], key, hass) == Permission.DENY
        assert resolve(part_env["dependent_light"], key, hass) == Permission.WRITE

    def test_parent_grant_reaches_child_entity(self, hass, part_env):
        key = _make_access_key(devices={part_env["hub"].id: "GREEN"})
        assert resolve(part_env["part_light"], key, hass) == Permission.WRITE
        assert resolve(part_env["dependent_light"], key, hass) == Permission.NO_ACCESS

    @pytest.mark.parametrize(
        ("part_state", "hub_state", "expected"),
        [
            ("YELLOW", "GREEN", Permission.READ),
            ("GREEN", "YELLOW", Permission.WRITE),
            ("GREEN", "RED", Permission.DENY),
            ("RED", "GREEN", Permission.DENY),
        ],
    )
    def test_child_node_is_more_specific_but_red_ancestor_wins(
        self, hass, part_env, part_state, hub_state, expected
    ):
        key = _make_access_key(
            devices={part_env["part"].id: part_state, part_env["hub"].id: hub_state}
        )
        assert resolve(part_env["part_light"], key, hass) == expected

    def test_registry_only_child_entity_inherits_parent(self, hass, part_env, entity_reg):
        entity_reg.async_update_entity(
            part_env["part_light"], disabled_by=er.RegistryEntryDisabler.USER
        )
        key = _make_access_key(devices={part_env["hub"].id: "GREEN"})
        assert resolve_registry_access(part_env["part_light"], key, hass) == Permission.WRITE
        key = _make_access_key(
            domains={"light": "GREEN"}, devices={part_env["hub"].id: "RED"}
        )
        assert resolve_registry_access(part_env["part_light"], key, hass) == Permission.DENY

    @pytest.mark.parametrize(
        ("hub_state", "expected"),
        [("GREEN", Permission.WRITE), ("YELLOW", Permission.READ), ("RED", Permission.DENY)],
    )
    def test_child_device_registry_resolvers_inherit_parent(
        self, hass, part_env, hub_state, expected
    ):
        key = _make_access_key(devices={part_env["hub"].id: hub_state})
        assert resolve_device_registry_write(part_env["part"].id, key, hass) == expected
        assert resolve_device_registry_write(
            part_env["dependent"].id, key, hass
        ) == Permission.NO_ACCESS
        if expected != Permission.DENY:
            assert resolve_device_registry_access(part_env["part"].id, key, hass) == expected

    def test_parent_red_beats_child_device_grant(self, hass, part_env):
        key = _make_access_key(
            devices={part_env["part"].id: "GREEN", part_env["hub"].id: "RED"}
        )
        assert resolve_device_registry_write(part_env["part"].id, key, hass) == Permission.DENY

    def test_parent_hint_reaches_child_entity(self, hass, part_env):
        key = _make_access_key()
        key.permissions.devices[part_env["hub"].id] = _node("GREEN", "Hub hint")
        assert get_effective_hint(key, part_env["part_light"], hass) == "Hub hint"
        key.permissions.devices[part_env["part"].id] = _node("GREY", "Outlet hint")
        assert get_effective_hint(key, part_env["part_light"], hass) == "Outlet hint"

    def test_parent_device_target_reaches_parts_not_dependents(self, hass, part_env):
        key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            device_id=part_env["hub"].id,
            service_domain="light",
            access_key=key,
            hass=hass,
        )
        assert part_env["part_light"] in result
        assert part_env["dependent_light"] not in result

        result, _ = resolve_service_targets(
            device_id=part_env["part"].id,
            service_domain="light",
            access_key=key,
            hass=hass,
        )
        assert result == [part_env["part_light"]]

    def test_parent_target_still_filters_child_permissions(self, hass, part_env):
        key = _make_access_key(
            domains={"light": "GREEN"}, devices={part_env["part"].id: "RED"}
        )
        result, _ = resolve_service_targets(
            device_id=part_env["hub"].id,
            service_domain="light",
            access_key=key,
            hass=hass,
        )
        assert part_env["part_light"] not in result

    def test_device_target_leaves_out_a_disabled_entity_whose_state_lingers(self, hass, part_env, entity_reg):
        key = _make_access_key(domains={"light": "GREEN"})
        entity_reg.async_update_entity(part_env["part_light"], disabled_by=er.RegistryEntryDisabler.USER)
        hass.states.async_set(part_env["part_light"], "on")
        result, _ = resolve_service_targets(
            device_id=part_env["part"].id, service_domain="light", access_key=key, hass=hass,
        )
        assert result == []


class TestConfigEntryRegistryPolicy:
    """Config-entry authorization is inherited without a new tree level."""

    def test_exact_context_and_device_derived_visibility(
        self, hass, config_entry, device_env
    ):
        context = config_entry_registry_context(config_entry.entry_id, hass)
        assert context is not None
        assert context.device_ids == (device_env["device"].id,)
        assert set(context.entity_ids) == {
            device_env["light_main"].entity_id,
            device_env["light_accent"].entity_id,
            device_env["sensor"].entity_id,
        }
        access_key = _make_access_key(devices={device_env["device"].id: "YELLOW"})
        assert resolve_config_entry_registry_access(
            config_entry.entry_id, access_key, hass
        ) == Permission.READ

    def test_disabled_registry_entity_only_grant_cannot_reveal_entry(
        self, hass, config_entry, entity_reg
    ):
        entity = entity_reg.async_get_or_create(
            "switch", "test_integration", "disabled_only",
            config_entry=config_entry,
            disabled_by=er.RegistryEntryDisabler.USER,
        )
        access_key = _make_access_key(entities={entity.entity_id: "GREEN"})
        assert resolve_config_entry_registry_access(
            config_entry.entry_id, access_key, hass
        ) == Permission.NO_ACCESS

    def test_complete_write_requires_every_entity_and_exact_device(
        self, hass, config_entry, device_env
    ):
        device_id = device_env["device"].id
        access_key = _make_access_key(
            domains={"light": "GREEN", "sensor": "GREEN"},
            devices={device_id: "GREEN"},
        )
        assert resolve_config_entry_registry_write(
            config_entry.entry_id, access_key, hass
        ) == Permission.WRITE
        access_key.permissions.entities[device_env["sensor"].entity_id] = _node("YELLOW")
        assert resolve_config_entry_registry_write(
            config_entry.entry_id, access_key, hass
        ) == Permission.READ

    def test_force_registry_only_prevents_post_disable_self_lockout(
        self, hass, config_entry, registered_env
    ):
        entity_ids = [
            item.entity_id
            for group in registered_env.values()
            for item in group.values()
        ]
        access_key = _make_access_key(entities={entity_id: "GREEN" for entity_id in entity_ids})
        assert resolve_config_entry_registry_write(
            config_entry.entry_id, access_key, hass
        ) == Permission.WRITE
        assert resolve_config_entry_registry_write(
            config_entry.entry_id, access_key, hass, force_registry_only=True
        ) == Permission.NO_ACCESS

    def test_resource_less_scoped_entry_fails_closed(self, hass, config_entry):
        access_key = _make_access_key(domains={"test_integration": "GREEN"})
        assert resolve_config_entry_registry_access(
            config_entry.entry_id, access_key, hass
        ) == Permission.NO_ACCESS
        assert resolve_config_entry_registry_write(
            config_entry.entry_id, access_key, hass
        ) == Permission.NO_ACCESS

    def test_pass_through_entry_visibility_preserves_assist_exposure(
        self, hass, config_entry, registered_env
    ):
        access_key = _make_access_key(pass_through=True)
        access_key.use_assist_exposure = True
        with patch(
            "custom_components.phoenix_mcp.policy_engine._assist_exposed",
            lambda _hass, _entity_id: False,
        ):
            assert resolve_config_entry_registry_access(
                config_entry.entry_id, access_key, hass
            ) == Permission.NO_ACCESS
        with patch(
            "custom_components.phoenix_mcp.policy_engine._assist_exposed",
            lambda _hass, _entity_id: True,
        ):
            assert resolve_config_entry_registry_access(
                config_entry.entry_id, access_key, hass
            ) == Permission.WRITE


@pytest.fixture
def category_env(hass: HomeAssistant, config_entry: MockConfigEntry, entity_reg, device_reg):
    """A primary switch plus same-domain config, diagnostic and hidden switches.

    Held in one device and area to exercise the primary-entities-only indirect
    filter. Same domain as the primary control on purpose: a config-category switch
    like a child lock would be swept in by "every switch in the area", which domain
    scoping alone cannot catch.
    """
    area_reg = __import__(
        "homeassistant.helpers.area_registry", fromlist=["async_get"]
    ).async_get(hass)
    area = area_reg.async_create("Utility")

    device = device_reg.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={("test_integration", "device_utility")},
        name="Utility Hub",
    )
    device_reg.async_update_device(device.id, area_id=area.id)
    device = device_reg.async_get(device.id)

    primary = entity_reg.async_get_or_create(
        "switch", "test_integration", "utility_relay",
        config_entry=config_entry, device_id=device.id,
        suggested_object_id="relay",
        original_name="Relay",
    )
    hass.states.async_set(primary.entity_id, "on", {"friendly_name": "Relay"})

    config_ent = entity_reg.async_get_or_create(
        "switch", "test_integration", "utility_child_lock",
        config_entry=config_entry, device_id=device.id,
        suggested_object_id="child_lock",
        entity_category=EntityCategory.CONFIG,
        original_name="Child Lock",
    )
    hass.states.async_set(config_ent.entity_id, "off", {"friendly_name": "Child Lock"})

    diag = entity_reg.async_get_or_create(
        "switch", "test_integration", "utility_led",
        config_entry=config_entry, device_id=device.id,
        suggested_object_id="led",
        entity_category=EntityCategory.DIAGNOSTIC,
        original_name="Status LED",
    )
    hass.states.async_set(diag.entity_id, "on", {"friendly_name": "Status LED"})

    hidden = entity_reg.async_get_or_create(
        "switch", "test_integration", "utility_hidden",
        config_entry=config_entry, device_id=device.id,
        suggested_object_id="hidden",
        hidden_by=RegistryEntryHider.USER,
        original_name="Hidden Switch",
    )
    hass.states.async_set(hidden.entity_id, "on", {"friendly_name": "Hidden Switch"})

    return {
        "area": area,
        "device": device,
        "primary": primary,
        "config": config_ent,
        "diag": diag,
        "hidden": hidden,
    }


# ---------------------------------------------------------------------------
# resolve() - core two-pass algorithm
# ---------------------------------------------------------------------------


class TestResolveBasicInheritance:
    async def test_grey_entity_under_yellow_domain_is_read(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "YELLOW"})
        assert resolve("light.kitchen", access_key, hass) == Permission.READ

    async def test_grey_entity_under_green_domain_is_write(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        assert resolve("light.kitchen", access_key, hass) == Permission.WRITE

    async def test_grey_entity_under_grey_domain_is_no_access(self, hass, basic_env):
        access_key = _make_access_key()
        assert resolve("light.kitchen", access_key, hass) == Permission.NO_ACCESS

    async def test_green_entity_under_yellow_domain_is_write(self, hass, basic_env):
        access_key = _make_access_key(
            domains={"light": "YELLOW"},
            entities={"light.kitchen": "GREEN"},
        )
        assert resolve("light.kitchen", access_key, hass) == Permission.WRITE

    async def test_yellow_entity_under_green_domain_is_read(self, hass, basic_env):
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={"light.kitchen": "YELLOW"},
        )
        assert resolve("light.kitchen", access_key, hass) == Permission.READ

    async def test_red_entity_under_green_domain_is_deny(self, hass, basic_env):
        """Pass 1 must catch RED even when a more specific GREEN exists above it."""
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={"light.kitchen": "RED"},
        )
        assert resolve("light.kitchen", access_key, hass) == Permission.DENY

    async def test_green_entity_under_red_domain_is_deny(self, hass, basic_env):
        """RED on domain wins over GREEN on entity - two-pass is critical here."""
        access_key = _make_access_key(
            domains={"light": "RED"},
            entities={"light.kitchen": "GREEN"},
        )
        assert resolve("light.kitchen", access_key, hass) == Permission.DENY

    async def test_red_domain_denies_grey_entity(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "RED"})
        assert resolve("light.kitchen", access_key, hass) == Permission.DENY

    async def test_all_grey_chain_is_no_access(self, hass, basic_env):
        access_key = _make_access_key()
        assert resolve("sensor.temp", access_key, hass) == Permission.NO_ACCESS

    async def test_entity_level_overrides_domain_read_with_write(self, hass, basic_env):
        """Escalation: child GREEN beats parent YELLOW."""
        access_key = _make_access_key(
            domains={"sensor": "YELLOW"},
            entities={"sensor.temp": "GREEN"},
        )
        assert resolve("sensor.temp", access_key, hass) == Permission.WRITE

    async def test_entity_level_restricts_domain_write_to_read(self, hass, basic_env):
        """Restriction: child YELLOW beats parent GREEN."""
        access_key = _make_access_key(
            domains={"sensor": "GREEN"},
            entities={"sensor.temp": "YELLOW"},
        )
        assert resolve("sensor.temp", access_key, hass) == Permission.READ


class TestResolveDeviceLevel:
    async def test_grey_entity_under_green_device_is_write(self, hass, device_env):
        env = device_env
        device_id = env["device"].id
        access_key = _make_access_key(devices={device_id: "GREEN"})
        assert resolve(env["light_main"].entity_id, access_key, hass) == Permission.WRITE

    async def test_grey_entity_under_yellow_device_is_read(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(devices={env["device"].id: "YELLOW"})
        assert resolve(env["light_main"].entity_id, access_key, hass) == Permission.READ

    async def test_red_device_denies_green_entity(self, hass, device_env):
        env = device_env
        device_id = env["device"].id
        entity_id = env["light_main"].entity_id
        access_key = _make_access_key(
            devices={device_id: "RED"},
            entities={entity_id: "GREEN"},
        )
        assert resolve(entity_id, access_key, hass) == Permission.DENY

    async def test_entity_overrides_device_green_with_red(self, hass, device_env):
        env = device_env
        device_id = env["device"].id
        entity_id = env["light_main"].entity_id
        access_key = _make_access_key(
            devices={device_id: "GREEN"},
            entities={entity_id: "RED"},
        )
        assert resolve(entity_id, access_key, hass) == Permission.DENY

    async def test_device_overrides_domain(self, hass, device_env):
        """Device GREEN with domain YELLOW gives WRITE: the device is more specific."""
        env = device_env
        access_key = _make_access_key(
            domains={"light": "YELLOW"},
            devices={env["device"].id: "GREEN"},
        )
        assert resolve(env["light_main"].entity_id, access_key, hass) == Permission.WRITE

    async def test_domain_red_beats_device_green(self, hass, device_env):
        """Domain RED with device GREEN gives DENY: Pass 1 catches domain RED."""
        env = device_env
        access_key = _make_access_key(
            domains={"light": "RED"},
            devices={env["device"].id: "GREEN"},
        )
        assert resolve(env["light_main"].entity_id, access_key, hass) == Permission.DENY


class TestResolveRegistryAccess:
    async def test_live_entity_keeps_entity_level_write(self, hass, registered_env):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(entities={entity_id: "GREEN"})
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.WRITE

    async def test_registry_only_entity_grant_cannot_create_access(
        self, hass, registered_env
    ):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        hass.states.async_remove(entity_id)
        access_key = _make_access_key(entities={entity_id: "GREEN"})
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.NO_ACCESS

    async def test_registry_only_deviceless_entity_inherits_domain_write(
        self, hass, registered_env
    ):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        hass.states.async_remove(entity_id)
        access_key = _make_access_key(domains={"light": "GREEN"})
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.WRITE

    async def test_registry_only_entity_inherits_device_before_domain(
        self, hass, device_env
    ):
        entity_id = device_env["light_main"].entity_id
        hass.states.async_remove(entity_id)
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            devices={device_env["device"].id: "YELLOW"},
        )
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.READ

    async def test_entity_yellow_still_restricts_inherited_domain_write(
        self, hass, registered_env
    ):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        hass.states.async_remove(entity_id)
        access_key = _make_access_key(
            domains={"light": "GREEN"}, entities={entity_id: "YELLOW"}
        )
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.READ

    async def test_red_still_denies_inherited_device_write(self, hass, device_env):
        entity_id = device_env["light_main"].entity_id
        hass.states.async_remove(entity_id)
        access_key = _make_access_key(
            devices={device_env["device"].id: "GREEN"},
            entities={entity_id: "RED"},
        )
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.DENY

    async def test_disabled_flag_uses_inherited_scope_even_if_state_lingers(
        self, hass, registered_env, entity_reg
    ):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        entity_reg.async_update_entity(
            entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        access_key = _make_access_key(entities={entity_id: "GREEN"})
        assert resolve_registry_access(entity_id, access_key, hass) == Permission.NO_ACCESS

    async def test_forced_registry_scope_predicts_disable_self_lockout(
        self, hass, registered_env
    ):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        entity_only = _make_access_key(entities={entity_id: "GREEN"})
        domain_write = _make_access_key(domains={"light": "GREEN"})
        assert (
            resolve_registry_access(
                entity_id, entity_only, hass, force_registry_only=True
            )
            == Permission.NO_ACCESS
        )
        assert (
            resolve_registry_access(
                entity_id, domain_write, hass, force_registry_only=True
            )
            == Permission.WRITE
        )

    async def test_pass_through_keeps_registry_write(self, hass, registered_env):
        entity_id = registered_env["lights"]["kitchen"].entity_id
        hass.states.async_remove(entity_id)
        assert (
            resolve_registry_access(entity_id, _make_access_key(pass_through=True), hass)
            == Permission.WRITE
        )


class TestResolveGhostAndBlocklist:
    async def test_ghost_entity_returns_not_found(self, hass):
        access_key = _make_access_key(domains={"light": "GREEN"})
        result = resolve("light.ghost_entity", access_key, hass)
        assert result == Permission.NOT_FOUND

    async def test_ghost_entity_with_no_grants_returns_not_found(self, hass):
        access_key = _make_access_key()
        assert resolve("sensor.does_not_exist", access_key, hass) == Permission.NOT_FOUND

    @pytest.mark.parametrize("bad", [True, 0, 1.5, ["light.a", "light.b"], {"id": "light.a"}, None])
    async def test_a_non_string_entity_id_is_a_ghost_not_a_crash(self, hass, bad):
        """A non-string entity id is a ghost, not a crash.

        resolve() is the single choke point every permission decision runs through,
        and a model does not always follow the tool schema (a list where a string
        is declared). The ghost answer is byte-identical to any absent entity and
        fails closed; callers coerce their own arguments, so this is the floor for
        the MCP, Assist and Agent Chat paths, pinned directly because a guard that
        nothing tests is a guard someone deletes.
        """
        access_key = _make_access_key(domains={"light": "GREEN"})
        assert resolve(bad, access_key, hass) == Permission.NOT_FOUND

    async def test_phoenix_domain_is_blocked_regardless_of_grant(self, hass, basic_env):
        access_key = _make_access_key(domains={"phoenix_mcp": "GREEN"})
        assert resolve("phoenix_mcp.internal_sensor", access_key, hass) == Permission.NO_ACCESS

    async def test_phoenix_domain_blocked_with_no_grant(self, hass, basic_env):
        access_key = _make_access_key()
        assert resolve("phoenix_mcp.internal_sensor", access_key, hass) == Permission.NO_ACCESS

    async def test_phoenix_domain_blocked_even_in_pass_through(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        assert resolve("phoenix_mcp.internal_sensor", access_key, hass) == Permission.NO_ACCESS


class TestResolvePassThrough:
    async def test_pass_through_returns_write_for_all_entities(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        assert resolve("light.kitchen", access_key, hass) == Permission.WRITE
        assert resolve("sensor.temp", access_key, hass) == Permission.WRITE
        assert resolve("lock.front_door", access_key, hass) == Permission.WRITE

    async def test_pass_through_still_blocks_ghosts(self, hass):
        access_key = _make_access_key(pass_through=True)
        assert resolve("light.ghost", access_key, hass) == Permission.NOT_FOUND

    async def test_pass_through_ignores_permission_tree(self, hass, basic_env):
        """Even RED grants are ignored in pass-through mode."""
        access_key = _make_access_key(
            pass_through=True,
            domains={"light": "RED"},
            entities={"sensor.temp": "RED"},
        )
        assert resolve("light.kitchen", access_key, hass) == Permission.WRITE
        assert resolve("sensor.temp", access_key, hass) == Permission.WRITE


class TestResolveAliasCanonical:
    async def test_resolves_to_canonical_entity_id(self, hass, config_entry, entity_reg):
        """Resolution should use the canonical entity_id from the registry."""
        entry = entity_reg.async_get_or_create(
            "light", "test_platform", "unique_canonical",
            config_entry=config_entry,
        )
        canonical_id = entry.entity_id
        hass.states.async_set(canonical_id, "on", {})

        access_key = _make_access_key(entities={canonical_id: "GREEN"})
        assert resolve(canonical_id, access_key, hass) == Permission.WRITE

    async def test_permission_on_canonical_not_presented_id(self, hass, config_entry, entity_reg):
        """Permission is stored on canonical entity_id; it applies regardless of lookup form."""
        entry = entity_reg.async_get_or_create(
            "light", "test_platform", "unique_alias_test",
            config_entry=config_entry,
        )
        canonical_id = entry.entity_id
        hass.states.async_set(canonical_id, "on", {})

        access_key_with_canonical = _make_access_key(entities={canonical_id: "YELLOW"})
        assert resolve(canonical_id, access_key_with_canonical, hass) == Permission.READ


# ---------------------------------------------------------------------------
# scrub_sensitive_attributes()
# ---------------------------------------------------------------------------


class TestScrubSensitiveAttributes:
    def _state(self, entity_id: str, attrs: dict) -> State:
        return State(entity_id, "on", attrs)

    def test_an_attribute_named_after_a_hidden_entity_is_dropped(self, hass):
        hass.states.async_set("lock.front_door", "locked")
        hass.states.async_set("light.porch", "on")
        key = _make_access_key(entities={"light.porch": "GREEN", "lock.front_door": "RED"})
        state = self._state("light.porch", {"lock.front_door": "unlocked at 03:12", "brightness": 10})
        attributes = scrub_sensitive_attributes(state, key, hass)["attributes"]
        assert "lock.front_door" not in attributes
        assert attributes["brightness"] == 10

    def test_removes_entity_picture(self, hass):
        state = self._state("camera.front", {"entity_picture": "/api/camera/front", "name": "Front"})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert "entity_picture" not in result["attributes"]
        assert result["attributes"]["name"] == "Front"

    def test_removes_a_media_players_tokenized_proxy_url(self, hass):
        state = self._state("media_player.den", {
            "entity_picture_local": "/api/media_player_proxy/media_player.den?token=PLAINTOKEN&cache=1", "volume_level": 0.3})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert "PLAINTOKEN" not in str(result) and result["attributes"]["volume_level"] == 0.3

    def test_removes_stream_url(self, hass):
        state = self._state("camera.front", {"stream_url": "rtsp://...", "name": "Cam"})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert "stream_url" not in result["attributes"]

    def test_removes_access_token(self, hass):
        state = self._state("camera.front", {"access_token": "secret123"})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert "access_token" not in result["attributes"]

    def test_removes_still_image_url(self, hass):
        state = self._state("camera.front", {"still_image_url": "http://..."})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert "still_image_url" not in result["attributes"]

    def test_preserves_all_safe_attributes(self, hass):
        attrs = {"friendly_name": "Test", "brightness": 255, "color_temp": 300}
        state = self._state("light.test", attrs)
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert result["attributes"] == attrs

    def test_preserves_entity_id_and_state(self, hass):
        state = self._state("light.test", {})
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert result["entity_id"] == "light.test"
        assert result["state"] == "on"

    def test_scrubs_all_sensitive_at_once(self, hass):
        state = self._state("camera.x", {
            "entity_picture": "x",
            "stream_url": "x",
            "access_token": "x",
            "still_image_url": "x",
            "safe_attr": "keep",
        })
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert set(result["attributes"].keys()) == {"safe_attr"}

    def test_scrubs_sensitive_key_substrings(self, hass):
        # Keys not in the fixed list but matching a sensitive substring are dropped.
        state = self._state("sensor.thirdparty", {
            "api_key": "x",
            "password": "x",
            "client_secret": "x",
            "auth_token": "x",
            "session_id": "x",
            "friendly_name": "keep",
            "battery": 90,
        })
        result = scrub_sensitive_attributes(state, _make_access_key(), hass)
        assert set(result["attributes"].keys()) == {"friendly_name", "battery"}


# ---------------------------------------------------------------------------
# filter_entities_for_access_key()
# ---------------------------------------------------------------------------


class TestFilterEntitiesForAccessKey:
    def _states(self, hass: HomeAssistant) -> list[State]:
        return hass.states.async_all()

    async def test_empty_grant_returns_empty(self, hass, basic_env):
        access_key = _make_access_key()
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        assert result == []

    async def test_domain_read_filters_to_that_domain(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "YELLOW"})
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        entity_ids = [r["entity_id"] for r in result]
        assert "light.kitchen" in entity_ids
        assert "sensor.temp" not in entity_ids

    async def test_domain_green_includes_entity(self, hass, basic_env):
        access_key = _make_access_key(domains={"sensor": "GREEN"})
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        entity_ids = [r["entity_id"] for r in result]
        assert "sensor.temp" in entity_ids

    async def test_red_entity_excluded(self, hass, basic_env):
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={"light.kitchen": "RED"},
        )
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        entity_ids = [r["entity_id"] for r in result]
        assert "light.kitchen" not in entity_ids

    async def test_phoenix_domain_always_excluded(self, hass, basic_env):
        access_key = _make_access_key(domains={"phoenix_mcp": "GREEN"})
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        entity_ids = [r["entity_id"] for r in result]
        assert not any(eid.startswith("phoenix_mcp.") for eid in entity_ids)

    async def test_pass_through_returns_all_except_phoenix(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        entity_ids = [r["entity_id"] for r in result]
        assert "light.kitchen" in entity_ids
        assert "sensor.temp" in entity_ids
        assert "lock.front_door" in entity_ids
        assert not any(eid.startswith("phoenix_mcp.") for eid in entity_ids)

    async def test_pass_through_still_scrubs_sensitive_attributes(self, hass):
        hass.states.async_set("camera.test", "idle", {
            "stream_url": "rtsp://secret",
            "access_token": "abc123",
            "name": "Test Cam",
        })
        access_key = _make_access_key(pass_through=True)
        states = [hass.states.get("camera.test")]
        result = filter_entities_for_access_key(states, access_key, hass)
        assert len(result) == 1
        assert "stream_url" not in result[0]["attributes"]
        assert "access_token" not in result[0]["attributes"]
        assert result[0]["attributes"]["name"] == "Test Cam"

    async def test_results_are_dicts_not_state_objects(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        result = filter_entities_for_access_key(self._states(hass), access_key, hass)
        for item in result:
            assert isinstance(item, dict)


# ---------------------------------------------------------------------------
# resolve_service_targets()
# ---------------------------------------------------------------------------


class TestResolveServiceTargetsEntityId:
    async def test_single_entity_with_write(self, hass, registered_env):
        light_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            entity_id=light_id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert light_id in result

    async def test_single_entity_with_read_excluded(self, hass, registered_env):
        light_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(domains={"light": "YELLOW"})
        result, _ = resolve_service_targets(
            entity_id=light_id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []

    async def test_red_entity_excluded_from_results(self, hass, registered_env):
        light_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={light_id: "RED"},
        )
        result, _ = resolve_service_targets(
            entity_id=light_id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []

    async def test_nonexistent_entity_is_skipped_and_never_dispatched(self, hass):
        access_key = _make_access_key(domains={"light": "GREEN"})
        assert resolve_service_targets(
            entity_id="light.does_not_exist",
            service_domain="light",
            access_key=access_key,
            hass=hass,
        ) == ([], 0)

    async def test_all_expands_to_domain_entities(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        hallway_id = registered_env["lights"]["hallway"].entity_id
        sensor_id = registered_env["sensors"]["temp"].entity_id
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            entity_id="all",
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id in result
        assert hallway_id in result
        assert sensor_id not in result

    async def test_all_filters_by_write(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        hallway_id = registered_env["lights"]["hallway"].entity_id
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={hallway_id: "RED"},
        )
        result, _ = resolve_service_targets(
            entity_id="all",
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id in result
        assert hallway_id not in result

    async def test_result_is_list_of_entity_ids_not_device_or_area(self, hass, registered_env):
        light_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            entity_id=light_id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        for item in result:
            assert "." in item
            assert not item.startswith("device.")
            assert not item.startswith("area.")

    async def test_list_of_entity_ids(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        hallway_id = registered_env["lights"]["hallway"].entity_id
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            entity_id=[kitchen_id, hallway_id],
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id in result
        assert hallway_id in result

    async def test_empty_result_when_no_entities_have_write(self, hass, registered_env):
        light_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key()
        result, _ = resolve_service_targets(
            entity_id=light_id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []


class TestResolveServiceTargetsDeviceId:
    async def test_device_id_expands_to_service_domain_entities_only(self, hass, device_env):
        """Only light.* entities for the device should be returned, not sensor.*."""
        env = device_env
        access_key = _make_access_key(devices={env["device"].id: "GREEN"})
        result, _ = resolve_service_targets(
            device_id=env["device"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        entity_ids = set(result)
        assert env["light_main"].entity_id in entity_ids
        assert env["light_accent"].entity_id in entity_ids
        assert env["sensor"].entity_id not in entity_ids

    async def test_device_id_red_entity_silently_skipped(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(
            devices={env["device"].id: "GREEN"},
            entities={env["light_accent"].entity_id: "RED"},
        )
        result, _ = resolve_service_targets(
            device_id=env["device"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert env["light_main"].entity_id in result
        assert env["light_accent"].entity_id not in result

    async def test_device_id_result_never_contains_device_id(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(devices={env["device"].id: "GREEN"})
        result, _ = resolve_service_targets(
            device_id=env["device"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert env["device"].id not in result

    async def test_device_id_empty_when_all_read(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(devices={env["device"].id: "YELLOW"})
        result, _ = resolve_service_targets(
            device_id=env["device"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []


class TestResolveServiceTargetsAreaId:
    async def test_area_id_expands_to_service_domain_entities(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            area_id=env["area"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        entity_ids = set(result)
        assert env["light_main"].entity_id in entity_ids
        assert env["light_accent"].entity_id in entity_ids
        assert env["sensor"].entity_id not in entity_ids

    @pytest.mark.usefixtures("requires_child_devices")
    async def test_area_id_expands_child_device_inherited_placement(
        self, hass, device_env, config_entry, entity_reg, device_reg
    ):
        child = device_reg.async_get_or_create_child(
            config_entry_id=config_entry.entry_id,
            identifiers={("test_integration", "area-child")},
            name="Area child",
            parent_device_id=device_env["device"].id,
        )
        child_light = entity_reg.async_get_or_create(
            "light",
            "test_integration",
            "area-child-light",
            config_entry=config_entry,
            device_id=child.id,
        )
        hass.states.async_set(child_light.entity_id, "on")

        result, _ = resolve_service_targets(
            area_id=device_env["area"].id,
            service_domain="light",
            access_key=_make_access_key(domains={"light": "GREEN"}),
            hass=hass,
        )

        assert child_light.entity_id in result

    async def test_area_id_red_entity_silently_skipped(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={env["light_accent"].entity_id: "RED"},
        )
        result, _ = resolve_service_targets(
            area_id=env["area"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert env["light_main"].entity_id in result
        assert env["light_accent"].entity_id not in result

    async def test_area_id_result_never_contains_area_id(self, hass, device_env):
        env = device_env
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            area_id=env["area"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert env["area"].id not in result

    async def test_area_empty_after_permission_filter_returns_empty(self, hass, device_env):
        env = device_env
        access_key = _make_access_key()
        result, _ = resolve_service_targets(
            area_id=env["area"].id,
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []


class TestResolveServiceTargetsUntargeted:
    async def test_untargeted_call_expands_to_all_writable_domain_entities(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        sensor_id = registered_env["sensors"]["temp"].entity_id
        access_key = _make_access_key(domains={"light": "GREEN"})
        result, _ = resolve_service_targets(
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id in result
        assert sensor_id not in result

    async def test_untargeted_excludes_read_only_entities(self, hass, registered_env):
        access_key = _make_access_key(domains={"light": "YELLOW"})
        result, _ = resolve_service_targets(
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert result == []

    async def test_untargeted_excludes_red_entities(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(
            domains={"light": "GREEN"},
            entities={kitchen_id: "RED"},
        )
        result, _ = resolve_service_targets(
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id not in result


class TestResolveServiceTargetsPassThrough:
    async def test_pass_through_returns_all_domain_entities_with_write(self, hass, registered_env):
        kitchen_id = registered_env["lights"]["kitchen"].entity_id
        access_key = _make_access_key(pass_through=True)
        result, _ = resolve_service_targets(
            entity_id="all",
            service_domain="light",
            access_key=access_key,
            hass=hass,
        )
        assert kitchen_id in result

    async def test_pass_through_entity_creation_still_blocked(self, hass):
        access_key = _make_access_key(pass_through=True)
        assert resolve_service_targets(
            entity_id="light.ghost_entity",
            service_domain="light",
            access_key=access_key,
            hass=hass,
        ) == ([], 0)

    async def test_pass_through_still_blocks_phoenix_domain(self, hass, registered_env):
        access_key = _make_access_key(pass_through=True)
        result, _ = resolve_service_targets(
            entity_id="all",
            service_domain="phoenix_mcp",
            access_key=access_key,
            hass=hass,
        )
        assert result == []


class TestResolveServiceTargetsEntityCategory:
    """Indirect (device/area) expansion excludes config/diagnostic and hidden
    entities, matching HA's primary_entities_only default; direct entity_id and
    the "all"/whole-domain paths keep them (HA does not filter those either).
    """

    async def test_area_expansion_excludes_config_diagnostic_hidden(self, hass, category_env):
        env = category_env
        access_key = _make_access_key(domains={"switch": "GREEN"})
        result, _ = resolve_service_targets(
            area_id=env["area"].id,
            service_domain="switch",
            access_key=access_key,
            hass=hass,
        )
        result_set = set(result)
        assert env["primary"].entity_id in result_set
        assert env["config"].entity_id not in result_set
        assert env["diag"].entity_id not in result_set
        assert env["hidden"].entity_id not in result_set

    async def test_device_expansion_excludes_config_diagnostic_hidden(self, hass, category_env):
        env = category_env
        access_key = _make_access_key(devices={env["device"].id: "GREEN"})
        result, _ = resolve_service_targets(
            device_id=env["device"].id,
            service_domain="switch",
            access_key=access_key,
            hass=hass,
        )
        result_set = set(result)
        assert env["primary"].entity_id in result_set
        assert env["config"].entity_id not in result_set
        assert env["diag"].entity_id not in result_set
        assert env["hidden"].entity_id not in result_set

    async def test_explicit_entity_id_keeps_config_entity(self, hass, category_env):
        # The deliberate escape hatch: a direct entity_id is never filtered, so an
        # operator can still actuate a granted child-lock switch on purpose.
        env = category_env
        access_key = _make_access_key(entities={env["config"].entity_id: "GREEN"})
        result, _ = resolve_service_targets(
            entity_id=env["config"].entity_id,
            service_domain="switch",
            access_key=access_key,
            hass=hass,
        )
        assert result == [env["config"].entity_id]

    async def test_all_keeps_config_and_diagnostic(self, hass, category_env):
        # entity_id:"all" mirrors HA's ENTITY_MATCH_ALL, which applies no
        # entity_category filter; hidden is also kept (it is not a direct-target
        # filter, only an indirect one).
        env = category_env
        access_key = _make_access_key(domains={"switch": "GREEN"})
        result, _ = resolve_service_targets(
            entity_id="all",
            service_domain="switch",
            access_key=access_key,
            hass=hass,
        )
        result_set = set(result)
        assert env["primary"].entity_id in result_set
        assert env["config"].entity_id in result_set
        assert env["diag"].entity_id in result_set

    async def test_untargeted_whole_domain_keeps_config_and_diagnostic(self, hass, category_env):
        # No target means whole-domain expansion, same semantics as "all": unfiltered.
        env = category_env
        access_key = _make_access_key(domains={"switch": "GREEN"})
        result, _ = resolve_service_targets(
            service_domain="switch",
            access_key=access_key,
            hass=hass,
        )
        result_set = set(result)
        assert env["config"].entity_id in result_set
        assert env["diag"].entity_id in result_set


# ---------------------------------------------------------------------------
# filter_service_response()
# ---------------------------------------------------------------------------


class TestFilterServiceResponse:
    async def test_accessible_entity_id_preserved(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        result = filter_service_response("light.kitchen", access_key, hass)
        assert result == "light.kitchen"

    async def test_inaccessible_entity_id_redacted(self, hass, basic_env):
        access_key = _make_access_key()
        result = filter_service_response("light.kitchen", access_key, hass)
        assert result == "<redacted>"

    async def test_ghost_entity_id_redacted(self, hass):
        access_key = _make_access_key(domains={"light": "GREEN"})
        result = filter_service_response("light.ghost", access_key, hass)
        assert result == "<redacted>"

    async def test_non_entity_string_preserved(self, hass, basic_env):
        access_key = _make_access_key()
        assert filter_service_response("some plain string", access_key, hass) == "some plain string"
        assert filter_service_response("not_an_entity", access_key, hass) == "not_an_entity"

    async def test_dict_with_entity_id_values_redacted(self, hass, basic_env):
        access_key = _make_access_key()
        response = {"entity_id": "light.kitchen", "message": "ok"}
        result = filter_service_response(response, access_key, hass)
        assert result["entity_id"] == "<redacted>"
        assert result["message"] == "ok"

    async def test_nested_dict_entity_ids_redacted(self, hass, basic_env):
        access_key = _make_access_key()
        response = {"data": {"entity": "light.kitchen", "value": 42}}
        result = filter_service_response(response, access_key, hass)
        assert result["data"]["entity"] == "<redacted>"
        assert result["data"]["value"] == 42

    async def test_list_with_entity_ids_redacted(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        hass.states.async_set("sensor.secret", "on", {})
        response = ["light.kitchen", "sensor.secret", "not_an_entity"]
        result = filter_service_response(response, access_key, hass)
        assert result[0] == "light.kitchen"
        assert result[1] == "<redacted>"
        assert result[2] == "not_an_entity"

    async def test_non_string_values_preserved(self, hass, basic_env):
        access_key = _make_access_key()
        assert filter_service_response(42, access_key, hass) == 42
        assert filter_service_response(3.14, access_key, hass) == 3.14
        assert filter_service_response(None, access_key, hass) is None
        assert filter_service_response(True, access_key, hass) is True

    async def test_sensitive_keyed_values_redacted(self, hass, basic_env):
        access_key = _make_access_key()
        response = {
            "access_token": "abc123",
            "url": "https://example.com",
            "nested": {"api_key": "k", "count": 3},
            "message": "ok",
        }
        result = filter_service_response(response, access_key, hass)
        assert result["access_token"] == "<redacted>"
        assert result["nested"]["api_key"] == "<redacted>"
        assert result["nested"]["count"] == 3
        assert result["message"] == "ok"

    async def test_inaccessible_entity_id_key_dropped(self, hass, basic_env):
        """A denied entity id used as a dict KEY leaks the whole entry if kept.

        weather.get_forecasts and calendar.get_events key their response by
        entity_id, so the value under a denied key is that entity's own data.
        """
        access_key = _make_access_key(domains={"light": "GREEN"})
        response = {
            "light.kitchen": {"state": "on"},
            "lock.front_door": {"state": "locked"},
        }
        result = filter_service_response(response, access_key, hass)
        assert "lock.front_door" not in result
        assert result == {"light.kitchen": {"state": "on"}}

    async def test_ghost_entity_id_key_dropped(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        response = {"light.ghost": {"state": "on"}, "light.kitchen": {"state": "on"}}
        result = filter_service_response(response, access_key, hass)
        assert list(result) == ["light.kitchen"]

    async def test_multiple_denied_keys_all_dropped_without_collision(self, hass, basic_env):
        """Dropping avoids the collision a shared "<redacted>" key would cause."""
        access_key = _make_access_key(domains={"light": "GREEN"})
        hass.states.async_set("sensor.secret_a", "1", {})
        hass.states.async_set("sensor.secret_b", "2", {})
        response = {
            "sensor.secret_a": {"v": 1},
            "sensor.secret_b": {"v": 2},
            "light.kitchen": {"v": 3},
        }
        result = filter_service_response(response, access_key, hass)
        assert result == {"light.kitchen": {"v": 3}}

    async def test_nested_denied_key_dropped(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        response = {"response": {"lock.front_door": {"state": "locked"}, "ok": True}}
        result = filter_service_response(response, access_key, hass)
        assert result["response"] == {"ok": True}

    async def test_accessible_entity_id_key_kept_and_value_filtered(self, hass, basic_env):
        access_key = _make_access_key(domains={"light": "GREEN"})
        response = {"light.kitchen": {"related": "lock.front_door", "state": "on"}}
        result = filter_service_response(response, access_key, hass)
        assert result["light.kitchen"]["state"] == "on"
        assert result["light.kitchen"]["related"] == "<redacted>"

    async def test_non_entity_and_non_string_keys_untouched(self, hass, basic_env):
        access_key = _make_access_key()
        response = {"count": 2, 5: "five", "not_an_entity": "x"}
        result = filter_service_response(response, access_key, hass)
        assert result == {"count": 2, 5: "five", "not_an_entity": "x"}

    async def test_depth_limit_truncates_containers(self, hass, basic_env):
        """Past the depth limit containers truncate to empty, never pass through raw."""
        access_key = _make_access_key()
        deep: Any = {"entity": "light.kitchen"}
        for _ in range(12):
            deep = {"nested": deep}
        result = filter_service_response(deep, access_key, hass)
        node = result
        for _ in range(11):
            node = node["nested"]
        assert node == {}

    async def test_depth_limit_still_redacts_entity_strings(self, hass, basic_env):
        access_key = _make_access_key()
        assert filter_service_response("light.kitchen", access_key, hass, _depth=11) == "<redacted>"
        assert filter_service_response([], access_key, hass, _depth=11) == []


# ---------------------------------------------------------------------------
# parse_relative_time()
# ---------------------------------------------------------------------------


class TestParseRelativeTime:
    def test_hours(self):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 12, 0, 0)
            result = parse_relative_time("24h")
        assert result == datetime(2026, 4, 9, 12, 0, 0)

    def test_days(self):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 0, 0, 0)
            result = parse_relative_time("7d")
        assert result == datetime(2026, 4, 3, 0, 0, 0)

    def test_weeks(self):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 0, 0, 0)
            result = parse_relative_time("2w")
        assert result == datetime(2026, 3, 27, 0, 0, 0)

    def test_months(self):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 0, 0, 0)
            result = parse_relative_time("1mo")
        assert result == datetime(2026, 3, 11, 0, 0, 0)

    @pytest.mark.parametrize(("value", "expected"), [
        ("30min", datetime(2026, 4, 10, 11, 30)),
        ("45 minutes", datetime(2026, 4, 10, 11, 15)),
        ("24H", datetime(2026, 4, 9, 12, 0)),
        ("24 hours", datetime(2026, 4, 9, 12, 0)),
        ("-24h", datetime(2026, 4, 9, 12, 0)),
        ("2 days ago", datetime(2026, 4, 8, 12, 0)),
        ("1 Week", datetime(2026, 4, 3, 12, 0)),
        ("2 months", datetime(2026, 2, 9, 12, 0)),
        ("+7d", datetime(2026, 4, 17, 12, 0)),
        ("+90min", datetime(2026, 4, 10, 13, 30)),
    ])
    def test_spelled_signed_and_minute_units(self, value, expected):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 12, 0, 0)
            assert parse_relative_time(value) == expected

    @pytest.mark.parametrize("value", ["5m", "30M", "1 m"])
    def test_bare_m_is_refused_as_ambiguous(self, value):
        from custom_components.phoenix_mcp.policy_engine import RelativeTimeError
        with pytest.raises(RelativeTimeError, match="min for minutes or .*mo for months"):
            parse_relative_time(value)

    @pytest.mark.parametrize("value", ["367d", "53w", "13mo", "+400d", "530000min"])
    def test_range_cap_is_a_refusal_with_its_reason(self, value):
        from custom_components.phoenix_mcp.policy_engine import RelativeTimeError
        with pytest.raises(RelativeTimeError, match="maximum allowed range of 366 days"):
            parse_relative_time(value)

    @pytest.mark.parametrize("value", ["366d", "52w", "12mo"])
    def test_range_cap_allows_a_year(self, value):
        now = datetime(2026, 4, 10, 12, 0, 0)
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow", return_value=now):
            assert now - parse_relative_time(value) >= timedelta(days=360)

    @pytest.mark.parametrize("value", ["now", " NOW "])
    def test_now_is_the_current_time(self, value):
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow") as mock_now:
            mock_now.return_value = datetime(2026, 4, 10, 12, 0, 0)
            assert parse_relative_time(value) == datetime(2026, 4, 10, 12, 0, 0)

    def test_whitespace_stripped(self):
        now = datetime(2026, 4, 10, 12, 0, 0)
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow", return_value=now):
            assert parse_relative_time("  6h  ") == now - timedelta(hours=6)

    def test_zero_value(self):
        now = datetime(2026, 4, 10, 12, 0, 0)
        with patch("custom_components.phoenix_mcp.policy_engine.utcnow", return_value=now):
            assert parse_relative_time("0h") == now

    def test_invalid_format_raises(self):
        with pytest.raises(ValueError):
            parse_relative_time("invalid")

    @pytest.mark.parametrize("value", ["5x", "+7d ago", "7 fortnights", "yesterday"])
    def test_invalid_unit_raises(self, value):
        from custom_components.phoenix_mcp.policy_engine import RelativeTimeError
        with pytest.raises(ValueError) as caught:
            parse_relative_time(value)
        assert not isinstance(caught.value, RelativeTimeError)

    def test_no_number_raises(self):
        with pytest.raises(ValueError):
            parse_relative_time("h")

    def test_result_is_in_the_past(self):
        result = parse_relative_time("1h")
        assert result < utcnow()


# ---------------------------------------------------------------------------
# Permission enum
# ---------------------------------------------------------------------------


class TestPermissionEnum:
    def test_values_are_distinct(self):
        values = {p.value for p in Permission}
        assert len(values) == len(Permission)

    def test_not_found_distinct_from_no_access(self):
        assert Permission.NOT_FOUND != Permission.NO_ACCESS

    def test_deny_distinct_from_no_access(self):
        assert Permission.DENY != Permission.NO_ACCESS


class TestEffectiveHint:
    """get_effective_hint: per-access-key node hint wins, global entity_hints is the fallback."""

    def test_global_fallback_when_no_node_hint(self, hass):
        from custom_components.phoenix_mcp.policy_engine import get_effective_hint
        access_key = _make_access_key(entities={"light.x": "GREEN"})
        assert get_effective_hint(access_key, "light.x", hass, {"light.x": "global note"}) == "global note"

    def test_node_hint_wins_over_global(self, hass):
        from custom_components.phoenix_mcp.policy_engine import get_effective_hint
        access_key = _make_access_key()
        access_key.permissions.entities["light.x"] = _node("GREEN", "node note")
        assert get_effective_hint(access_key, "light.x", hass, {"light.x": "global note"}) == "node note"

    def test_none_when_unset(self, hass):
        from custom_components.phoenix_mcp.policy_engine import get_effective_hint
        access_key = _make_access_key(entities={"light.x": "GREEN"})
        assert get_effective_hint(access_key, "light.x", hass, {}) is None
        assert get_effective_hint(access_key, "light.x", hass) is None


class TestResolveIntentEntities:
    """resolve_intent_entities native-tool targeting, esp. the fail-closed guard.

    A native intent action (HassTurnOn, etc.) with no recognized selector (no
    name/area/floor/domain/device_class) must match NOTHING, not fan out to the
    access key's entire writable scope. The typical trigger is an unrecognized argument
    such as entity_id, which these tools do not accept; without the guard the call
    would actuate every entity the access key can write.
    """

    def test_no_selectors_returns_empty(self, hass, basic_env):
        # Pass-through access key: resolve() is WRITE for every non-phoenix_mcp entity,
        # so an unguarded call would return the whole writable scope here.
        access_key = _make_access_key(pass_through=True)
        assert resolve_intent_entities(hass, access_key) == []

    def test_domain_only_still_filters(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        result = resolve_intent_entities(hass, access_key, domains=["light"])
        assert result == ["light.kitchen"]

    def test_domain_only_scopes_to_that_domain(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        result = resolve_intent_entities(hass, access_key, domains=["lock"])
        assert result == ["lock.front_door"]

    def test_device_class_only_is_a_real_selector(self, hass, basic_env):
        # A device_class filter (no name/area/floor/domain) is still a selector, so
        # it must not hit the empty guard; it filters rather than returning [].
        hass.states.async_set(
            "cover.garage", "closed", {"device_class": "garage"}
        )
        access_key = _make_access_key(pass_through=True)
        result = resolve_intent_entities(hass, access_key, device_classes=["garage"])
        assert result == ["cover.garage"]

    def test_list_typed_name_matches_nothing_rather_than_widening(self, hass, basic_env):
        # A model targeting several locks may send name=["Front Door Lock", "Rear
        # door lock"] (a list) instead of a string. HA's own async_match_targets
        # assumes name is str | None and raises AttributeError on anything else, so
        # it must not crash; and dropping the name would let the domain selector
        # alone act on every lock, so the whole selection matches nothing.
        access_key = _make_access_key(pass_through=True)
        result = resolve_intent_entities(
            hass, access_key, domains=["lock"], name=["Front Door Lock", "Rear door lock"]
        )
        assert result == []

    def test_list_typed_name_with_no_other_selector_fails_closed(self, hass, basic_env):
        # No domain/device_class alongside the malformed name: degrading name to
        # None leaves zero real selectors, so the existing zero-selector
        # fail-closed guard applies (must not crash AND must not fan out).
        access_key = _make_access_key(pass_through=True)
        assert resolve_intent_entities(hass, access_key, name=["a", "b"]) == []

    def test_list_typed_area_and_floor_do_not_crash_or_widen(self, hass, basic_env):
        access_key = _make_access_key(pass_through=True)
        result = resolve_intent_entities(
            hass, access_key, domains=["light"], area=["Kitchen"], floor=["Ground"]
        )
        assert result == []
        assert resolve_intent_entities(hass, access_key, domains=["light"], name="") == ["light.kitchen"]

    def test_domain_selector_excludes_config_diagnostic_hidden(self, hass, category_env):
        # Native Hass* tools bypass Assist exposure, so the entity_category/hidden
        # filter is what keeps a "switch" intent from sweeping in the same-domain
        # config/diagnostic/hidden switches.
        env = category_env
        access_key = _make_access_key(domains={"switch": "GREEN"})
        result = resolve_intent_entities(hass, access_key, domains=["switch"])
        assert result == [env["primary"].entity_id]

    def test_name_path_candidate_set_excludes_categorized(self, hass, category_env):
        # The entity_category/hidden filter is applied to the candidate list BEFORE
        # async_match_targets runs, so a name match can never reach a config,
        # diagnostic or hidden entity. Capture what the matcher is handed (name
        # matching itself needs more registry setup than this harness gives, so
        # assert on the candidate set rather than a live name match).
        from homeassistant.helpers.intent import MatchTargetsResult

        env = category_env
        access_key = _make_access_key(domains={"switch": "GREEN"})
        captured: dict = {}

        def _fake_match(hass_, constraints, preferences=None, states=None):
            captured["ids"] = {s.entity_id for s in states}
            return MatchTargetsResult(is_match=False)

        with patch("homeassistant.helpers.intent.async_match_targets", _fake_match):
            resolve_intent_entities(hass, access_key, name="Child Lock")

        assert env["primary"].entity_id in captured["ids"]
        assert env["config"].entity_id not in captured["ids"]
        assert env["diag"].entity_id not in captured["ids"]
        assert env["hidden"].entity_id not in captured["ids"]


class TestCallNeedsPhysicalGate:
    """The physical-control gate keys on the actuator DOMAIN, so a new or
    non-listed service (cover.toggle, the tilt family, valve.toggle,
    alarm_arm_custom_bypass) cannot slip a cap_physical_control=deny access key, and
    the generic homeassistant.toggle redispatch is caught when it targets a
    physical entity.
    """

    @pytest.mark.parametrize("domain,service", [
        ("cover", "toggle"),
        ("cover", "open_cover_tilt"),
        ("cover", "close_cover_tilt"),
        ("cover", "stop_cover_tilt"),
        ("cover", "toggle_cover_tilt"),
        ("cover", "open_cover"),
        ("valve", "toggle"),
        ("valve", "open_valve"),
        ("lock", "unlock"),
        ("alarm_control_panel", "alarm_arm_custom_bypass"),
        ("alarm_control_panel", "alarm_disarm"),
    ])
    def test_every_actuator_domain_service_is_gated(self, domain, service):
        """Such a service is gated before anything resolves, so no hass is ever touched."""
        access_key = _make_access_key()
        assert call_needs_physical_gate(
            domain=domain, service=service, entity_id=f"{domain}.x",
            access_key=access_key, hass=object(),
        ) is True

    @pytest.mark.parametrize("domain,service", [
        ("light", "turn_on"),
        ("switch", "toggle"),
        ("climate", "set_temperature"),
        ("media_player", "play_media"),
    ])
    async def test_non_physical_domains_are_not_gated(self, hass, domain, service):
        access_key = _make_access_key()
        with patch(
            "custom_components.phoenix_mcp.policy_engine.resolve_service_targets",
            return_value=([f"{domain}.x"], 1),
        ):
            assert call_needs_physical_gate(
                domain=domain, service=service, entity_id=f"{domain}.x",
                access_key=access_key, hass=hass,
            ) is False

    async def test_homeassistant_toggle_targeting_a_cover_is_gated(self, hass):
        access_key = _make_access_key()
        with patch(
            "custom_components.phoenix_mcp.policy_engine.resolve_service_targets",
            return_value=(["cover.garage"], 1),
        ):
            assert call_needs_physical_gate(
                domain="homeassistant", service="toggle",
                entity_id="cover.garage", access_key=access_key, hass=hass,
            ) is True

    async def test_homeassistant_toggle_targeting_only_a_light_is_not_gated(self, hass):
        access_key = _make_access_key()
        with patch(
            "custom_components.phoenix_mcp.policy_engine.resolve_service_targets",
            return_value=(["light.x"], 1),
        ):
            assert call_needs_physical_gate(
                domain="homeassistant", service="toggle",
                entity_id="light.x", access_key=access_key, hass=hass,
            ) is False

    async def test_homeassistant_turn_on_is_not_gated_even_for_a_cover(self, hass):
        # turn_on/off verifiably no-op on physical domains, so they are excluded
        # to avoid spurious approvals; only toggle redispatches to cover.toggle.
        access_key = _make_access_key()
        with patch(
            "custom_components.phoenix_mcp.policy_engine.resolve_service_targets",
            return_value=(["cover.garage"], 1),
        ):
            assert call_needs_physical_gate(
                domain="homeassistant", service="turn_on",
                entity_id="cover.garage", access_key=access_key, hass=hass,
            ) is False


# ---------------------------------------------------------------------------
# Device ownership across registry generations
# ---------------------------------------------------------------------------

async def test_single_owner_device_never_reads_deprecated_owner_fields(hass: HomeAssistant, monkeypatch):
    """HA 2026.10 reports config_entries reads; a plain device answers from config_entry_id."""
    reports: list[str] = []
    if hasattr(dr, "_report_deprecated_config_entries_property"):
        monkeypatch.setattr(dr, "_report_deprecated_config_entries_property",
                            lambda _device, name, *_replacements: reports.append(name))
    owner = MockConfigEntry(domain="test_integration", entry_id="device-owner")
    owner.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=owner.entry_id, identifiers={("test_integration", "owned")})
    assert device_config_entry_ids(device) == ["device-owner"]
    assert reports == []


async def test_restored_composite_device_keeps_every_owner(hass: HomeAssistant):
    """A pre-migration composite id still answers with all owners, Phoenix's included."""
    if "config_entry_id" not in attr.fields_dict(dr.DeviceEntry):
        pytest.skip("registries before HA 2026.9 have no restored composite devices")
    MockConfigEntry(domain=DOMAIN, entry_id="phoenix-owner").add_to_hass(hass)
    device = dr.DeviceEntry(
        config_entry_id="b-owner",
        composite_subentries={"b-owner": {None}, "a-owner": {None}, "phoenix-owner": {None}},
    )
    # 2026.9 has composite devices but no is_composite_device yet.
    assert getattr(device, "is_composite_device", True) is True
    assert device_config_entry_ids(device) == ["a-owner", "b-owner", "phoenix-owner"]
    assert _phoenix_owned_device(device, hass) is True


def test_registry_shape_without_single_owner_uses_owner_set():
    assert device_config_entry_ids(SimpleNamespace(config_entries={"b", "a", None})) == ["a", "b"]
    assert device_config_entry_ids(SimpleNamespace()) == []


def _companion_key(**fields) -> AccessKeyRecord:
    key = _make_access_key(**fields)
    key.persona = "home_companion"
    return key


async def test_home_companion_is_never_pass_through(hass: HomeAssistant):
    hass.states.async_set("light.a", "on")
    assert resolve("light.a", _companion_key(pass_through=True), hass) == Permission.NO_ACCESS


async def test_home_companion_grant_on_a_read_domain_stays_read(hass: HomeAssistant):
    hass.states.async_set("sensor.temp", "20", {"device_class": "temperature"})
    assert resolve("sensor.temp", _companion_key(domains={"sensor": "GREEN"}), hass) == Permission.READ
    hass.states.async_set("light.a", "on")
    assert resolve("light.a", _companion_key(domains={"light": "GREEN"}), hass) == Permission.WRITE


async def test_malformed_device_ancestry_confers_nothing_through_the_domain(hass: HomeAssistant):
    hass.states.async_set("light.a", "on")
    key = _make_access_key(domains={"light": "GREEN"})
    assert resolve("light.a", key, hass) == Permission.WRITE
    with patch("custom_components.phoenix_mcp.policy_engine.device_authority_chain", return_value=None):
        assert resolve("light.a", key, hass) == Permission.NO_ACCESS


def _named_script(hass: HomeAssistant, object_id: str, **fields) -> str:
    return er.async_get(hass).async_get_or_create(
        "script", "script", object_id, suggested_object_id=object_id, **fields).entity_id


async def test_named_script_service_takes_exactly_its_own_entity(hass: HomeAssistant):
    run = _named_script(hass, "run")
    other = _named_script(hass, "other")
    assert service_target_binding_valid("script", "run", [run], hass)
    assert not service_target_binding_valid("script", "run", [run, other], hass)
    assert not service_target_binding_valid("script", "run", [other], hass)


async def test_named_script_service_refuses_a_disabled_script(hass: HomeAssistant):
    run = _named_script(hass, "run", disabled_by=er.RegistryEntryDisabler.USER)
    assert not service_target_binding_valid("script", "run", [run], hass)


def test_device_registry_lookups_core_deprecates_stay_behind_a_fallback():
    """Core removes these in 2027: they stay only where a release without the replacement needs them."""
    package = Path(policy_engine.__file__).parent
    fallbacks = {("policy_engine.py", "devices_by_identifier"), ("proxy_diagnostics.py", "_bluetooth_devices")}
    found = []
    for path in package.rglob("*.py"):
        if "mesa_core" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        owner = {child: node.name for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) for child in ast.walk(node)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Attribute):
                continue
            name = path.relative_to(package).as_posix()
            if node.attr == "async_get_device" and (name, owner.get(node)) not in fallbacks:
                found.append(f"{name}:{node.lineno} async_get_device")
            if node.attr == "primary_config_entry":
                found.append(f"{name}:{node.lineno} primary_config_entry")
            if node.attr == "devices" and ast.unparse(node.value) in ("dr.async_get(hass)", "dr.async_get(self.hass)"):
                found.append(f"{name}:{node.lineno} the devices mapping")
    assert found == []

