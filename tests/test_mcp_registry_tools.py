"""Tests for the registry-read MCP tools (list_areas/floors/zones/devices, get_device).

These tools gate on cap_registry_read. Area/floor reads are scoped to accessible
entities; device reads additionally accept explicit device grants, including for
disabled and entity-less registry entries. get_device returns an identical
not_found for a missing device and an inaccessible one.
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.const import EntityCategory
from homeassistant.auth.models import Group
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import floor_registry as fr
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.household_authority import household_scope
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord


def _access_key(
    cap_registry_read: str = "allow",
    cap_search: str = "allow",
    permissions: PermissionTree | None = None,
    **caps,
) -> AccessKeyRecord:
    """Access key that grants READ/WRITE on the light domain and the zone.home entity."""
    tree = permissions or PermissionTree(
        domains={"light": PermissionNode(state="GREEN")},
        entities={"zone.home": PermissionNode(state="YELLOW")},
    )
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="reg-access-key",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="user1",
        cap_registry_read=cap_registry_read,
        cap_search=cap_search,
        permissions=tree,
        **caps,
    )


def _result_json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _during_fuzzy_ranking(hass: HomeAssistant, change):
    """Run `change` on the event loop while the real executor job ranks fuzzy matches."""
    from custom_components.phoenix_mcp.tools import discovery

    rank = discovery._fuzzy_search_matches

    def ranked_after_change(matches, query):
        asyncio.run_coroutine_threadsafe(change(), hass.loop).result(timeout=5)
        return rank(matches, query)

    return patch.object(discovery, "_fuzzy_search_matches", ranked_after_change)


@pytest.fixture
def reg_env(hass: HomeAssistant):
    """Floor + areas + devices + entities with mixed accessibility.

    Accessible (light domain + zone.home): light.kitchen (device Hub, area
    Kitchen), light.bedroom (area Bedroom), zone.home. Denied: sensor.garage
    (device Sensor Hub, area Garage) - so Garage and Sensor Hub are invisible.
    """
    entry = MockConfigEntry(domain="test_integration", entry_id="e1")
    entry.add_to_hass(hass)
    area_reg = ar.async_get(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    floor_reg = fr.async_get(hass)

    ground = floor_reg.async_create("Ground", level=0)
    kitchen = area_reg.async_create("Kitchen")
    area_reg.async_update(kitchen.id, floor_id=ground.floor_id)
    bedroom = area_reg.async_create("Bedroom")
    area_reg.async_update(bedroom.id, floor_id=ground.floor_id)
    garage = area_reg.async_create("Garage")

    hub = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "hub")},
        name="Living Hub",
        manufacturer="Acme",
        model="H1",
    )
    dev_reg.async_update_device(hub.id, area_id=kitchen.id)
    sensor_hub = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "sensor_hub")},
        name="Sensor Hub",
    )
    dev_reg.async_update_device(sensor_hub.id, area_id=garage.id)

    light_kitchen = ent_reg.async_get_or_create(
        "light", "test_integration", "uid_lk",
        config_entry=entry, device_id=hub.id, suggested_object_id="kitchen",
    )
    hass.states.async_set(light_kitchen.entity_id, "on", {"friendly_name": "Kitchen Light"})

    light_bedroom = ent_reg.async_get_or_create(
        "light", "test_integration", "uid_lb",
        config_entry=entry, suggested_object_id="bedroom",
    )
    ent_reg.async_update_entity(light_bedroom.entity_id, area_id=bedroom.id)
    hass.states.async_set(light_bedroom.entity_id, "off", {})

    sensor_garage = ent_reg.async_get_or_create(
        "sensor", "test_integration", "uid_sg",
        config_entry=entry, device_id=sensor_hub.id, suggested_object_id="garage",
    )
    hass.states.async_set(sensor_garage.entity_id, "5", {})

    hass.states.async_set("zone.home", "zoning", {
        "friendly_name": "Home", "latitude": 1.0, "longitude": 2.0, "radius": 100,
    })

    # A lock in Kitchen, denied by the default access key (no lock grant) so it does
    # not disturb the scoped-enumeration tests; used by find_available_actions.
    lock_front = ent_reg.async_get_or_create(
        "lock", "test_integration", "uid_lock",
        config_entry=entry, device_id=hub.id, suggested_object_id="front",
    )
    hass.states.async_set(lock_front.entity_id, "locked", {})

    hass.services.async_register("light", "turn_on", lambda call: None)
    hass.services.async_register("light", "turn_off", lambda call: None)
    hass.services.async_register("lock", "lock", lambda call: None)
    hass.services.async_register("lock", "unlock", lambda call: None)

    return {
        "ground": ground, "kitchen": kitchen, "bedroom": bedroom, "garage": garage,
        "hub": hub, "sensor_hub": sensor_hub,
        "light_kitchen": light_kitchen.entity_id,
        "lock_front": lock_front.entity_id,
    }


async def _call(name: str, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> tuple[dict, str, str]:
    data = MagicMock()
    data.mesa = None  # MESA-off path; per-tool MESA behavior is tested separately
    return await _call_tool(name, args, access_key, hass, data)


@pytest.mark.parametrize("pass_through", [False, True])
async def test_household_registry_reads_intersect_ha_permissions(hass, hass_admin_user, reg_env, pass_through):
    user = await hass.auth.async_create_user("restricted member", group_ids=[])
    user.groups = [Group(name="Kitchen", policy={"entities": {"entity_ids": {reg_env["light_kitchen"]: True}}})]
    empty_floor = fr.async_get(hass).async_create("Empty private floor")
    empty_area = ar.async_get(hass).async_create("Empty private area")
    ar.async_get(hass).async_update(empty_area.id, floor_id=empty_floor.floor_id)
    access_key = _access_key(pass_through=pass_through)
    # A Phoenix device grant cannot enlarge the requesting HA user's authority.
    access_key.permissions.devices[reg_env["sensor_hub"].id] = PermissionNode(state="GREEN")
    async with household_scope(hass, Context(user_id=user.id)):
        for tool, key, expected in (("list_areas", "areas", {"Kitchen"}),
                                    ("list_floors", "floors", {"Ground"}),
                                    ("list_devices", "devices", {"Living Hub"})):
            content, outcome, _ = await _call(tool, {}, access_key, hass)
            assert outcome == "allowed", content
            assert {row["name"] for row in _result_json(content)[key]} == expected
        content, outcome, _ = await _call("get_device", {"device_id": reg_env["hub"].id}, access_key, hass)
        assert outcome == "allowed"
        assert _result_json(content)["entities"] == [reg_env["light_kitchen"]]
        hidden = await _call("get_device", {"device_id": reg_env["sensor_hub"].id}, access_key, hass)
        missing = await _call("get_device", {"device_id": "absent"}, access_key, hass)
        assert hidden[:2] == missing[:2]
        assert hidden[1] == "not_found"


@pytest.mark.parametrize("pass_through", [False, True])
async def test_unidentified_registry_reads_keep_the_bound_access_key_scope(hass, reg_env, pass_through):
    access_key = _access_key(pass_through=pass_through)
    async with household_scope(hass):
        content, outcome, _ = await _call("get_device", {"device_id": reg_env["hub"].id}, access_key, hass)
        assert outcome == "allowed"
        assert reg_env["light_kitchen"] in _result_json(content)["entities"]
        access_key.cap_registry_read = "deny"
        assert (await _call("get_device", {"device_id": reg_env["hub"].id}, access_key, hass))[1] == ("allowed" if pass_through else "denied")


class TestCapGate:
    @pytest.mark.parametrize("tool", ["list_areas", "list_floors", "list_zones", "list_devices", "get_device"])
    async def test_deny_without_cap(self, hass, reg_env, tool):
        access_key = _access_key(cap_registry_read="deny")
        content, outcome, _ = await _call(tool, {"device_id": reg_env["hub"].id}, access_key, hass)
        assert outcome == "denied"
        assert content.get("isError") is True


class TestListAreas:
    async def test_only_accessible_areas(self, hass, reg_env):
        content, outcome, _ = await _call("list_areas", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        names = {a["name"] for a in body["areas"]}
        assert names == {"Kitchen", "Bedroom"}  # Garage has no accessible entity
        kitchen = next(a for a in body["areas"] if a["name"] == "Kitchen")
        assert kitchen["accessible_entity_count"] == 1
        assert kitchen["floor_id"] == reg_env["ground"].floor_id


class TestListFloors:
    async def test_floor_rollup(self, hass, reg_env):
        content, outcome, _ = await _call("list_floors", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["count"] == 1
        floor = body["floors"][0]
        assert floor["name"] == "Ground"
        assert floor["accessible_area_count"] == 2
        assert floor["accessible_entity_count"] == 2


class TestListZones:
    async def test_accessible_zone(self, hass, reg_env):
        content, outcome, _ = await _call("list_zones", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert [z["entity_id"] for z in body["zones"]] == ["zone.home"]
        assert body["zones"][0]["radius"] == 100


class TestListDevices:
    async def test_only_accessible_devices(self, hass, reg_env):
        content, outcome, _ = await _call("list_devices", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        ids = {d["device_id"] for d in body["devices"]}
        assert ids == {reg_env["hub"].id}  # Sensor Hub has no accessible entity
        assert body["devices"][0]["manufacturer"] == "Acme"

    async def test_child_device_is_listed_with_inherited_area_and_parent(
        self, hass, reg_env
    ):
        registry = dr.async_get(hass)
        child = registry.async_get_or_create_child(
            config_entry_id="e1",
            identifiers={("test_integration", "child-light")},
            name="Child Light",
            parent_device_id=reg_env["hub"].id,
        )
        entity = er.async_get(hass).async_get_or_create(
            "light",
            "test_integration",
            "child-light-entity",
            config_entry=hass.config_entries.async_get_entry("e1"),
            device_id=child.id,
        )
        hass.states.async_set(entity.entity_id, "on")

        listed, _, _ = await _call("list_devices", {}, _access_key(), hass)
        rows = {row["device_id"]: row for row in _result_json(listed)["devices"]}
        assert rows[child.id]["area_id"] == reg_env["kitchen"].id
        assert rows[child.id]["via_device_id"] is None
        assert rows[child.id]["parent_device_id"] == reg_env["hub"].id
        assert rows[child.id]["manufacturer"] is None

        parent, _, _ = await _call(
            "get_device", {"device_id": reg_env["hub"].id}, _access_key(), hass
        )
        assert _result_json(parent)["child_device_ids"] == [child.id]

        areas, _, _ = await _call("list_areas", {}, _access_key(), hass)
        kitchen = next(
            row
            for row in _result_json(areas)["areas"]
            if row["area_id"] == reg_env["kitchen"].id
        )
        assert kitchen["accessible_entity_count"] == 2

    async def test_registry_state_filters_disabled_devices(self, hass, reg_env):
        device = reg_env["sensor_hub"]
        dr.async_get(hass).async_update_device(
            device.id, disabled_by=dr.DeviceEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(
            devices={device.id: PermissionNode(state="YELLOW")}
        ))

        enabled, _, _ = await _call("list_devices", {}, access_key, hass)
        disabled, _, _ = await _call(
            "list_devices", {"registry_state": "disabled"}, access_key, hass
        )
        all_devices, _, _ = await _call(
            "list_devices", {"registry_state": "all"}, access_key, hass
        )
        assert _result_json(enabled)["devices"] == []
        assert [row["device_id"] for row in _result_json(disabled)["devices"]] == [
            device.id
        ]
        assert [row["device_id"] for row in _result_json(all_devices)["devices"]] == [
            device.id
        ]

    async def test_invalid_registry_state_is_refused(self, hass, reg_env):
        content, outcome, _ = await _call(
            "list_devices", {"registry_state": "orphaned"}, _access_key(), hass
        )
        assert outcome == "invalid_request"
        assert "enabled, disabled, all" in content["content"][0]["text"]

    async def test_explicit_grant_reaches_entityless_device(self, hass, reg_env):
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id="e1",
            identifiers={("test_integration", "entityless")},
            name="Entityless",
        )
        access_key = _access_key(permissions=PermissionTree(
            devices={device.id: PermissionNode(state="YELLOW")}
        ))
        content, outcome, _ = await _call("list_devices", {}, access_key, hass)
        assert outcome == "allowed"
        row = _result_json(content)["devices"][0]
        assert row["device_id"] == device.id
        assert row["accessible_entity_count"] == 0

    async def test_entity_only_grant_cannot_reach_registry_only_child(
        self, hass, reg_env
    ):
        entity_id = reg_env["light_kitchen"]
        er.async_get(hass).async_update_entity(
            entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(
            entities={entity_id: PermissionNode(state="GREEN")}
        ))
        content, _, _ = await _call(
            "list_devices", {"registry_state": "all"}, access_key, hass
        )
        assert _result_json(content)["devices"] == []

    async def test_entity_only_grant_cannot_reach_disabled_device_with_stale_state(
        self, hass, reg_env
    ):
        device = reg_env["hub"]
        entity_id = reg_env["light_kitchen"]
        dr.async_get(hass).async_update_device(
            device.id, disabled_by=dr.DeviceEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(
            entities={entity_id: PermissionNode(state="GREEN")}
        ))
        content, _, _ = await _call(
            "list_devices", {"registry_state": "all"}, access_key, hass
        )
        assert _result_json(content)["devices"] == []

    async def test_domain_inheritance_reaches_registry_only_child(
        self, hass, reg_env
    ):
        device = reg_env["sensor_hub"]
        entity_id = "sensor.garage"
        er.async_get(hass).async_update_entity(
            entity_id, disabled_by=er.RegistryEntryDisabler.DEVICE
        )
        access_key = _access_key(permissions=PermissionTree(
            domains={"sensor": PermissionNode(state="YELLOW")}
        ))
        content, _, _ = await _call(
            "list_devices", {"registry_state": "all"}, access_key, hass
        )
        assert [row["device_id"] for row in _result_json(content)["devices"]] == [
            device.id
        ]

    async def test_device_red_overrides_attached_domain_grant(self, hass, reg_env):
        device = reg_env["hub"]
        access_key = _access_key(permissions=PermissionTree(
            domains={"light": PermissionNode(state="GREEN")},
            devices={device.id: PermissionNode(state="RED")},
        ))
        content, _, _ = await _call("list_devices", {}, access_key, hass)
        assert _result_json(content)["devices"] == []

    async def test_assist_exposure_does_not_leak_other_devices(self, hass, reg_env):
        access_key = _access_key(
            permissions=PermissionTree(),
            pass_through=True,
            use_assist_exposure=True,
        )
        with patch(
            "custom_components.phoenix_mcp.policy_engine._assist_exposed",
            lambda _hass, entity_id: entity_id == reg_env["light_kitchen"],
        ):
            content, _, _ = await _call("list_devices", {}, access_key, hass)
        assert [row["device_id"] for row in _result_json(content)["devices"]] == [
            reg_env["hub"].id
        ]

    async def test_phoenix_owned_device_is_never_visible(self, hass, reg_env):
        entry = MockConfigEntry(domain="phoenix_mcp", entry_id="phoenix-device")
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={("phoenix_mcp", "internal")},
            name="Internal",
        )
        access_key = _access_key(permissions=PermissionTree(
            devices={device.id: PermissionNode(state="GREEN")}
        ))
        content, _, _ = await _call(
            "list_devices", {"registry_state": "all"}, access_key, hass
        )
        assert _result_json(content)["devices"] == []


class TestGetDevice:
    async def test_accessible_device(self, hass, reg_env):
        content, outcome, _ = await _call("get_device", {"device_id": reg_env["hub"].id}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["entities"] == [reg_env["light_kitchen"]]
        assert body["model"] == "H1"

    async def test_more_specific_entity_restrictions_filter_children(
        self, hass, reg_env
    ):
        device = reg_env["hub"]
        access_key = _access_key(permissions=PermissionTree(
            devices={device.id: PermissionNode(state="GREEN")},
            entities={
                reg_env["light_kitchen"]: PermissionNode(state="RED"),
                reg_env["lock_front"]: PermissionNode(state="YELLOW"),
            },
        ))
        content, outcome, _ = await _call(
            "get_device", {"device_id": device.id}, access_key, hass
        )
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["entities"] == [reg_env["lock_front"]]
        assert body["accessible_entity_count"] == 1

    async def test_parent_and_children_are_permission_filtered(self, hass, reg_env):
        parent = dr.async_get(hass).async_get_or_create(
            config_entry_id="e1",
            identifiers={("test_integration", "parent")},
            name="Parent",
        )
        child = reg_env["hub"]
        dr.async_get(hass).async_update_device(child.id, via_device_id=parent.id)

        child_only, _, _ = await _call(
            "get_device", {"device_id": child.id}, _access_key(), hass
        )
        assert _result_json(child_only)["via_device_id"] is None

        access_key = _access_key(permissions=PermissionTree(devices={
            parent.id: PermissionNode(state="YELLOW"),
            child.id: PermissionNode(state="YELLOW"),
        }))
        child_result, _, _ = await _call(
            "get_device", {"device_id": child.id}, access_key, hass
        )
        parent_result, _, _ = await _call(
            "get_device", {"device_id": parent.id}, access_key, hass
        )
        assert _result_json(child_result)["via_device_id"] == parent.id
        assert _result_json(parent_result)["child_device_ids"] == [child.id]

    async def test_safe_projection_omits_sensitive_device_identity(self, hass, reg_env):
        device = reg_env["hub"]
        dr.async_get(hass).async_update_device(
            device.id,
            configuration_url="https://secret-device.invalid/settings",
            serial_number="SERIAL-SECRET-123",
        )
        content, outcome, _ = await _call(
            "get_device", {"device_id": device.id}, _access_key(), hass
        )
        assert outcome == "allowed"
        body = _result_json(content)
        encoded = json.dumps(body)
        assert "configuration_url" not in body
        assert "serial_number" not in body
        assert "identifiers" not in body
        assert "connections" not in body
        assert "SERIAL-SECRET-123" not in encoded
        assert body["original_name"] == "Living Hub"
        assert body["config_entries"] == [{
            "entry_id": "e1",
            "domain": "test_integration",
            "title": "Mock Title",
            "disabled_by": None,
            "supports_remove_device": None,
        }]

    async def test_owner_title_gets_the_list_integrations_scrub(self, hass, reg_env):
        device = reg_env["hub"]
        entry = hass.config_entries.async_get_entry("e1")
        hass.config_entries.async_update_entry(entry, title="Hub 192.168.1.50 http://hub.local/admin")
        content, _, _ = await _call("get_device", {"device_id": device.id}, _access_key(), hass)
        assert _result_json(content)["config_entries"][0]["title"] == "Hub <redacted-ip> <redacted-url>"

    async def test_missing_device_not_found(self, hass, reg_env):
        content, outcome, _ = await _call("get_device", {"device_id": "does_not_exist"}, _access_key(), hass)
        assert outcome == "not_found"
        assert content.get("isError") is True

    async def test_inaccessible_device_identical_not_found(self, hass, reg_env):
        # Sensor Hub exists but has only a denied entity: must look identical to a
        # nonexistent device (no existence oracle).
        missing, missing_outcome, _ = await _call("get_device", {"device_id": "does_not_exist"}, _access_key(), hass)
        hidden, hidden_outcome, _ = await _call("get_device", {"device_id": reg_env["sensor_hub"].id}, _access_key(), hass)
        assert hidden_outcome == missing_outcome == "not_found"
        assert hidden == missing

    async def test_missing_arg(self, hass, reg_env):
        content, outcome, _ = await _call("get_device", {}, _access_key(), hass)
        assert outcome == "invalid_request"


class TestSearchEntities:
    async def test_deny_without_cap(self, hass, reg_env):
        content, outcome, _ = await _call("search_entities", {}, _access_key(cap_search="deny"), hass)
        assert outcome == "denied"
        assert content.get("isError") is True

    async def test_query_matches_name(self, hass, reg_env):
        content, outcome, _ = await _call("search_entities", {"query": "kitchen"}, _access_key(), hass)
        assert outcome == "allowed"
        ids = [e["entity_id"] for e in _result_json(content)["entities"]]
        assert ids == ["light.kitchen"]

    async def test_domain_filter(self, hass, reg_env):
        content, _, _ = await _call("search_entities", {"domain": "light"}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.kitchen", "light.bedroom"}

    async def test_comma_joined_domain_string_is_split(self, hass, reg_env):
        """A comma-joined domain string is split into multiple domains.

        domain accepts oneOf[string, array], and a model may join several domains
        into one string; treating it as one literal (nonexistent) domain would
        match nothing.
        """
        content, _, _ = await _call("search_entities", {"domain": "light,zone"}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.kitchen", "light.bedroom", "zone.home"}

    async def test_denied_domain_returns_empty(self, hass, reg_env):
        # sensor.garage is not granted, so a sensor search returns nothing.
        content, _, _ = await _call("search_entities", {"domain": "sensor"}, _access_key(), hass)
        assert _result_json(content)["entities"] == []

    async def test_state_and_area_filter(self, hass, reg_env):
        content, _, _ = await _call("search_entities", {"state": "on", "area": "Kitchen"}, _access_key(), hass)
        ids = [e["entity_id"] for e in _result_json(content)["entities"]]
        assert ids == ["light.kitchen"]

    # Each filter's skip branch (the `continue`) needs a test asserting what the
    # filter DROPS, not only what it keeps: a filter that silently stopped
    # excluding would otherwise pass.

    async def test_device_class_filter_excludes_non_matching(self, hass, reg_env):
        hass.states.async_set("light.kitchen", "on",
                              {"friendly_name": "Kitchen Light", "device_class": "outlet"})
        content, _, _ = await _call("search_entities", {"device_class": "outlet"}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        # bedroom has no device_class, so the filter must drop it.
        assert ids == {"light.kitchen"}

    async def test_unavailable_filter_excludes_healthy_entities(self, hass, reg_env):
        hass.states.async_set("light.bedroom", "unavailable", {})
        content, _, _ = await _call("search_entities", {"unavailable": True}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.bedroom"}, "an 'on' light must not survive the unavailable filter"

    async def test_area_filter_excludes_entities_with_no_area(self, hass, reg_env):
        """zone.home has no area at all, so an area filter must drop it."""
        content, _, _ = await _call("search_entities", {"area": "Kitchen"}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert "zone.home" not in ids
        assert ids == {"light.kitchen"}

    async def test_area_filter_excludes_a_different_area(self, hass, reg_env):
        """light.bedroom has an area, just the wrong one: the other skip branch."""
        content, _, _ = await _call("search_entities", {"area": "Bedroom"}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.bedroom"}

    async def test_empty_string_device_class_is_not_a_filter(self, hass, reg_env):
        """device_class="" behaves like omitting it.

        A schema-completing caller sends every declared optional field, unset ones
        as an empty string. Treating "" as a filter for device_class == "" (which
        no real entity has) would silently zero every result.
        """
        content, _, _ = await _call(
            "search_entities", {"domain": "light", "device_class": ""}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.kitchen", "light.bedroom"}

    async def test_empty_string_state_is_not_a_filter(self, hass, reg_env):
        content, _, _ = await _call(
            "search_entities", {"domain": "light", "state": ""}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.kitchen", "light.bedroom"}

    async def test_empty_string_domain_is_not_a_filter(self, hass, reg_env):
        content, _, _ = await _call("search_entities", {"domain": ""}, _access_key(), hass)
        ids = {e["entity_id"] for e in _result_json(content)["entities"]}
        assert ids == {"light.kitchen", "light.bedroom", "zone.home"}

    async def test_stale_hours_does_not_crash_on_real_state(self, hass, reg_env):
        """stale_hours parses last_changed from a real state dict.

        State.as_dict() serializes last_changed as an ISO string, never a datetime,
        so stale_hours filtering must parse it before subtracting; subtracting
        from the string raises TypeError and fails every call with this argument.
        """
        content, outcome, _ = await _call(
            "search_entities", {"query": "kitchen", "stale_hours": 999999}, _access_key(), hass)
        assert outcome == "allowed"
        # A state just set by the fixture is nowhere near 999999 hours stale.
        assert _result_json(content)["entities"] == []

    async def test_stale_hours_zero_includes_everything(self, hass, reg_env):
        content, outcome, _ = await _call(
            "search_entities", {"query": "kitchen", "stale_hours": 0}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        ids = [e["entity_id"] for e in body["entities"]]
        assert ids == ["light.kitchen"]
        # Each row shows the time it was judged by, and nothing is beyond the horizon.
        assert body["entities"][0]["last_changed"] == hass.states.get("light.kitchen").last_changed.isoformat()
        assert "warnings" not in body

    async def test_stale_hours_past_every_last_changed_names_the_restart_horizon(self, hass, reg_env):
        # Just after a restart every last_changed is recent, so an empty result must
        # not read as "nothing has been quiet".
        content, outcome, _ = await _call("search_entities", {"stale_hours": 72}, _access_key(), hass)
        body = _result_json(content)
        oldest = min(hass.states.get(eid).last_changed for eid in ("light.kitchen", "light.bedroom", "zone.home"))
        assert outcome == "allowed" and body["entities"] == []
        assert body["oldest_last_changed"] == oldest.isoformat()
        assert "resets last_changed when it restarts" in body["warnings"][0]
        assert "mode summary" in body["warnings"][0]

    async def test_no_stale_hours_adds_no_stale_fields(self, hass, reg_env):
        content, _, _ = await _call("search_entities", {"query": "kitchen"}, _access_key(), hass)
        body = _result_json(content)
        assert "oldest_last_changed" not in body and "last_changed" not in body["entities"][0]

    async def test_control_mode_annotated_when_non_default(self, hass, reg_env):
        data = MagicMock()
        data.mesa = MagicMock()
        data.store.get_settings.return_value = SimpleNamespace(mesa_mode="advisory")
        with patch("custom_components.phoenix_mcp.tools.discovery.entity_control_mode", return_value="read_only"):
            content, outcome, _ = await _call_tool(
                "search_entities", {"query": "kitchen"}, _access_key(), hass, data)
        assert outcome == "allowed"
        row = _result_json(content)["entities"][0]
        assert row["control_mode"] == "read_only"

    async def test_control_mode_omitted_when_autonomous(self, hass, reg_env):
        data = MagicMock()
        data.mesa = MagicMock()
        data.store.get_settings.return_value = SimpleNamespace(mesa_mode="advisory")
        with patch("custom_components.phoenix_mcp.tools.discovery.entity_control_mode", return_value="autonomous"):
            content, _, _ = await _call_tool(
                "search_entities", {"query": "kitchen"}, _access_key(), hass, data)
        assert "control_mode" not in _result_json(content)["entities"][0]

    async def test_entity_category_annotated(self, hass, reg_env):
        # A config/diagnostic entity in scope is tagged with its entity_category so
        # the agent can tell a setup/health entity from a primary control. Discovery
        # keeps it visible (unlike bulk service targeting) and just labels it. The
        # annotation is independent of MESA (data.mesa is None via _call here).
        ent_reg = er.async_get(hass)
        diag = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_calib",
            suggested_object_id="calibration",
            entity_category=EntityCategory.CONFIG,
        )
        hass.states.async_set(diag.entity_id, "off", {"friendly_name": "Calibration"})
        content, outcome, _ = await _call("search_entities", {"query": "calibration"}, _access_key(), hass)
        assert outcome == "allowed"
        row = _result_json(content)["entities"][0]
        assert row["entity_id"] == diag.entity_id
        assert row["entity_category"] == "config"

    async def test_entity_category_omitted_for_primary(self, hass, reg_env):
        content, _, _ = await _call("search_entities", {"query": "kitchen"}, _access_key(), hass)
        assert "entity_category" not in _result_json(content)["entities"][0]

    async def test_typo_falls_back_to_fuzzy(self, hass, reg_env):
        # A misspelled query matches nothing exactly, so the fuzzy fallback runs
        # and surfaces the closest entity, flagged as approximate.
        content, outcome, _ = await _call("search_entities", {"query": "kitchne"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["fuzzy_fallback"] is True
        assert [e["entity_id"] for e in body["entities"]] == ["light.kitchen"]

    async def test_exact_match_does_not_flag_fuzzy(self, hass, reg_env):
        # The common path (exact match found) is untouched: no fuzzy flag at all.
        content, _, _ = await _call("search_entities", {"query": "kitchen"}, _access_key(), hass)
        body = _result_json(content)
        assert "fuzzy_fallback" not in body
        assert [e["entity_id"] for e in body["entities"]] == ["light.kitchen"]

    async def test_far_off_query_still_empty(self, hass, reg_env):
        # A query nowhere near any entity stays empty even through the fallback.
        content, _, _ = await _call("search_entities", {"query": "xyzzyqwertz"}, _access_key(), hass)
        body = _result_json(content)
        assert body["entities"] == []
        assert "fuzzy_fallback" not in body

    async def test_default_search_does_not_add_registry_only_entries(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_disabled_default",
            suggested_object_id="disabled_default", original_name="Disabled Default",
        )
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        content, _, _ = await _call("search_entities", {}, _access_key(), hass)
        ids = {row["entity_id"] for row in _result_json(content)["entities"]}
        assert entry.entity_id not in ids

    async def test_disabled_search_returns_inherited_domain_entry(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_disabled_search",
            suggested_object_id="disabled_search", original_name="Disabled Search",
        )
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        content, outcome, _ = await _call(
            "search_entities", {"registry_state": "disabled", "query": "disabled search"},
            _access_key(), hass,
        )
        assert outcome == "allowed"
        rows = _result_json(content)["entities"]
        assert [row["entity_id"] for row in rows] == [entry.entity_id]
        assert rows[0]["state"] is None
        assert rows[0]["registry_state"] == "disabled"
        assert rows[0]["state_available"] is False
        assert rows[0]["friendly_name"] == "Disabled Search"

    async def test_disabled_flag_wins_while_a_live_state_lingers(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_disabled_lingering",
            suggested_object_id="disabled_lingering",
        )
        hass.states.async_set(entry.entity_id, "on", {"friendly_name": "Lingering"})
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        enabled, _, _ = await _call("search_entities", {}, _access_key(), hass)
        disabled, _, _ = await _call(
            "search_entities", {"registry_state": "disabled"}, _access_key(), hass
        )
        assert entry.entity_id not in {
            row["entity_id"] for row in _result_json(enabled)["entities"]
        }
        row = next(
            row for row in _result_json(disabled)["entities"]
            if row["entity_id"] == entry.entity_id
        )
        assert row["state"] == "on"
        assert row["registry_state"] == "disabled"
        assert row["state_available"] is True

    async def test_disabled_search_accepts_device_grant(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "sensor", "test_integration", "uid_device_disabled",
            device_id=reg_env["sensor_hub"].id,
            suggested_object_id="device_disabled", original_name="Device Disabled",
        )
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(devices={
            reg_env["sensor_hub"].id: PermissionNode(state="YELLOW")
        }))
        content, _, _ = await _call(
            "search_entities", {"registry_state": "disabled"}, access_key, hass
        )
        assert [row["entity_id"] for row in _result_json(content)["entities"]] == [
            entry.entity_id
        ]

    async def test_entity_only_grant_cannot_find_disabled_entry(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_entity_only_disabled",
            suggested_object_id="entity_only_disabled",
        )
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(entities={
            entry.entity_id: PermissionNode(state="GREEN")
        }))
        content, _, _ = await _call(
            "search_entities", {"registry_state": "disabled"}, access_key, hass
        )
        assert _result_json(content)["entities"] == []

    async def test_all_includes_enabled_registry_entry_without_state(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_missing_state",
            suggested_object_id="missing_state", original_name="Missing State",
        )
        content, _, _ = await _call(
            "search_entities", {"registry_state": "all", "query": "missing state"},
            _access_key(), hass,
        )
        row = _result_json(content)["entities"][0]
        assert row["entity_id"] == entry.entity_id
        assert row["registry_state"] == "enabled"
        assert row["state_available"] is False

    async def test_invalid_registry_state_is_rejected(self, hass, reg_env):
        _, outcome, _ = await _call(
            "search_entities", {"registry_state": "everything"}, _access_key(), hass
        )
        assert outcome == "invalid_request"


class TestDescribeRegistryOnlyEntity:
    async def test_describe_disabled_entry_returns_allowlisted_registry_data(
        self, hass, reg_env
    ):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "secret-unique-id",
            device_id=reg_env["hub"].id, suggested_object_id="disabled_describe",
            original_name="Disabled Describe", original_device_class="outlet",
        )
        # Core refuses a label it does not have.
        from homeassistant.helpers import label_registry as lr

        lr.async_get(hass).async_create("Safe label")
        entry = ent_reg.async_update_entity(
            entry.entity_id,
            disabled_by=er.RegistryEntryDisabler.USER,
            hidden_by=er.RegistryEntryHider.USER,
            labels={"safe_label"},
            categories={"scope": "safe-category"},
        )
        content, outcome, _ = await _call(
            "describe_entity", {"entity_id": entry.entity_id}, _access_key(), hass
        )
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["state"] is None
        assert body["attributes"] == {}
        assert body["writable"] is True
        assert body["registry"]["disabled_by"] == "user"
        assert body["registry"]["hidden_by"] == "user"
        assert body["registry"]["device_id"] == reg_env["hub"].id
        assert body["registry"]["labels"] == ["safe_label"]
        assert body["registry"]["categories"] == {"scope": "safe-category"}
        assert body["registry"]["name_source"] == "integration"
        assert set(body["registry"]) == {
            "platform", "name", "original_name", "icon", "original_icon",
            "area_id", "device_id", "device_class", "original_device_class",
            "entity_category", "disabled_by", "hidden_by", "labels",
            "categories", "has_entity_name", "name_source",
        }
        wire = json.dumps(body)
        assert "secret-unique-id" not in wire
        assert "config_entry_id" not in wire
        assert "options" not in wire

    async def test_entity_only_grant_cannot_describe_disabled_entry(self, hass, reg_env):
        ent_reg = er.async_get(hass)
        entry = ent_reg.async_get_or_create(
            "light", "test_integration", "uid_describe_entity_only",
            suggested_object_id="describe_entity_only",
        )
        ent_reg.async_update_entity(
            entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER
        )
        access_key = _access_key(permissions=PermissionTree(entities={
            entry.entity_id: PermissionNode(state="GREEN")
        }))
        _, outcome, _ = await _call(
            "describe_entity", {"entity_id": entry.entity_id}, access_key, hass
        )
        assert outcome == "not_found"


@pytest.fixture
def radio_env(hass: HomeAssistant):
    """One binary sensor per way a device connects, with identifiers as each integration records them."""
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    entries = {}
    for domain in ("zha", "mqtt", "zwave_js", "matter", "xiaomi_ble", "esphome"):
        entries[domain] = MockConfigEntry(domain=domain, entry_id=f"radio-{domain}")
        entries[domain].add_to_hass(hass)
    devices = {
        "zha_leak": ("zha", {("zha", "00:11:22:33:44:55:66:77")}, set()),
        "z2m_door": ("mqtt", {("mqtt", "zigbee2mqtt_0x00124b0012345678")}, set()),
        "z2m_bridge": ("mqtt", {("mqtt", "zigbee2mqtt_bridge_0x00124b002e1e03c7")}, set()),
        "mqtt_strimmer": ("mqtt", {("mqtt", "strimmer_1")}, set()),
        "zwave_motion": ("zwave_js", {("zwave_js", "3967712345-12")}, set()),
        "matter_contact": ("matter", {("matter", "deviceid_0000000000000001-0000000000000005-MatterNodeDevice")}, set()),
        "ble_plant": ("xiaomi_ble", {("xiaomi_ble", "AA:BB:CC:DD:EE:FF")}, {(dr.CONNECTION_BLUETOOTH, "AA:BB:CC:DD:EE:FF")}),
        "wifi_plug": ("esphome", {("esphome", "plug")}, {(dr.CONNECTION_NETWORK_MAC, "11:22:33:44:55:66")}),
    }
    for name, (domain, identifiers, connections) in devices.items():
        device = dev_reg.async_get_or_create(config_entry_id=entries[domain].entry_id, identifiers=identifiers,
                                             connections=connections, name=name)
        entity = ent_reg.async_get_or_create("binary_sensor", domain, name, config_entry=entries[domain],
                                             device_id=device.id, suggested_object_id=name)
        hass.states.async_set(entity.entity_id, "off", {"device_class": "door" if "door" in name else "moisture"})
        if name == "z2m_door":
            # A child device takes its parent's radio.
            child = dev_reg.async_get_or_create_child(config_entry_id=entries["mqtt"].entry_id,
                                                      identifiers={("mqtt", "z2m_door_l2")}, parent_device_id=device.id)
            part = ent_reg.async_get_or_create("binary_sensor", "mqtt", "z2m_door_l2", config_entry=entries["mqtt"],
                                               device_id=child.id, suggested_object_id="z2m_door_l2")
            hass.states.async_set(part.entity_id, "off", {"device_class": "door"})
    return hass


# radio_env's child device of z2m_door.
_PART = ["z2m_door_l2"]


def _radio_key() -> AccessKeyRecord:
    return _access_key(permissions=PermissionTree(domains={"binary_sensor": PermissionNode(state="GREEN")}))


class TestSearchByRadioAndIntegration:
    @pytest.mark.parametrize(("radio", "expected"), [
        ("zigbee", {"zha_leak", "z2m_door", *_PART}),
        ("zwave", {"zwave_motion"}),
        ("matter", {"matter_contact"}),
        ("bluetooth", {"ble_plant"}),
        (["zwave", "bluetooth"], {"zwave_motion", "ble_plant"}),
    ])
    async def test_radio_reads_the_device_registry(self, hass, radio_env, radio, expected):
        # Zigbee covers ZHA and Zigbee2MQTT but not the bridge or other MQTT devices.
        content, outcome, _ = await _call("search_entities", {"radio": radio}, _radio_key(), hass)
        assert outcome == "allowed"
        assert {row["entity_id"].split(".")[1] for row in _result_json(content)["entities"]} == expected

    async def test_a_child_device_is_read_without_core_compatibility_reports(self, hass, radio_env, caplog):
        # connections is a deprecated shim on a child device; reading it reports
        # usage and stops working in a later Home Assistant release.
        caplog.set_level(logging.WARNING, logger="homeassistant.helpers.frame")
        content, outcome, _ = await _call("search_entities", {"radio": "bluetooth"}, _radio_key(), hass)
        assert outcome == "allowed" and _result_json(content)["total"] == 1
        assert [record.getMessage() for record in caplog.records if record.name == "homeassistant.helpers.frame"] == []

    async def test_integration_is_the_provider_not_the_radio(self, hass, radio_env):
        content, _, _ = await _call("search_entities", {"integration": "mqtt"}, _radio_key(), hass)
        ids = {row["entity_id"].split(".")[1] for row in _result_json(content)["entities"]}
        assert ids == {"z2m_door", *_PART, "z2m_bridge", "mqtt_strimmer"}

    @pytest.mark.parametrize("device_class", [["door", "window"], "door,window", '["door", "window"]'])
    async def test_device_class_accepts_several(self, hass, radio_env, device_class):
        content, _, _ = await _call("search_entities", {"radio": "zigbee", "device_class": device_class}, _radio_key(), hass)
        ids = {row["entity_id"].split(".")[1] for row in _result_json(content)["entities"]}
        assert ids == {"z2m_door", *_PART}

    @pytest.mark.parametrize(("args", "message"), [
        ({"radio": "thread"}, "radio must be one or more of: zigbee, zwave, matter, bluetooth."),
        ({"radio": ["zigbee", 7]}, "radio must be a string or an array of strings."),
        ({"integration": {"name": "mqtt"}}, "integration must be a string or an array of strings."),
        ({"device_class": 3}, "device_class must be a string or an array of strings."),
    ])
    async def test_a_malformed_filter_is_refused_not_dropped(self, hass, radio_env, args, message):
        content, outcome, _ = await _call("search_entities", args, _radio_key(), hass)
        assert outcome == "invalid_request" and content["content"][0]["text"] == message


def _add_battery(hass, device_name: str, domain: str = "sensor", diagnostic: bool = True) -> str:
    """A battery entity on one radio_env device, as integrations register them."""
    dev_reg, ent_reg = dr.async_get(hass), er.async_get(hass)
    device = next(d for d in dev_reg.devices if d.name == device_name)
    entry = ent_reg.async_get_or_create(domain, "test", f"{device_name}_battery", device_id=device.id,
                                        suggested_object_id=f"{device_name}_battery",
                                        original_device_class="battery",
                                        entity_category=er.EntityCategory.DIAGNOSTIC if diagnostic else None)
    hass.states.async_set(entry.entity_id, "80" if domain == "sensor" else "off", {"device_class": "battery"})
    return entry.entity_id


class TestSearchByPower:
    @pytest.fixture
    def power_env(self, radio_env):
        hass = radio_env
        _add_battery(hass, "zha_leak")
        _add_battery(hass, "z2m_door", "binary_sensor")
        hidden = _add_battery(hass, "mqtt_strimmer")
        # A battery that is the device's main reading, as on a car or a home storage system.
        _add_battery(hass, "wifi_plug", diagnostic=False)
        return hass, hidden

    def _key(self, hidden: str) -> AccessKeyRecord:
        return _access_key(permissions=PermissionTree(
            domains={"binary_sensor": PermissionNode(state="GREEN"), "sensor": PermissionNode(state="GREEN")},
            entities={hidden: PermissionNode(state="RED")}))

    async def test_battery_selects_devices_with_a_readable_battery_entity(self, power_env):
        hass, hidden = power_env
        content, outcome, _ = await _call("search_entities", {"power": "battery", "domain": "binary_sensor"},
                                          self._key(hidden), hass)
        ids = {row["entity_id"].split(".")[1] for row in _result_json(content)["entities"]}
        # A child device counts with its main device; a device whose only battery
        # entity the key cannot read is left out, so the hidden entity stays unrevealed;
        # a battery that is the device's main reading does not make it battery powered.
        assert outcome == "allowed" and ids == {"zha_leak", "z2m_door", *_PART, "z2m_door_battery"}

    async def test_battery_combines_with_radio_and_drops_diagnostics_in_a_summary_select(self, power_env):
        hass, hidden = power_env
        content, _, _ = await _call("search_entities", {"power": "battery", "radio": "zwave"}, self._key(hidden), hass)
        assert _result_json(content)["total"] == 0
        from custom_components.phoenix_mcp.tools.history import _resolve_select
        data = MagicMock()
        data.mesa = None
        chosen, selection = await _resolve_select({"power": "battery", "radio": "zigbee"}, "get_history",
                                                  self._key(hidden), hass, data)
        assert [eid.split(".")[1] for eid in chosen] == ["z2m_door", *_PART, "zha_leak"]
        assert selection["select"] == {"power": "battery", "radio": "zigbee"}

    @pytest.mark.parametrize(("power", "message"), [
        ("mains", "power must be battery. Home Assistant records a battery reading but no mains or other power source."),
        (["battery"], "power must be a string."),
    ])
    async def test_an_unknown_power_source_is_refused(self, power_env, power, message):
        hass, hidden = power_env
        content, outcome, _ = await _call("search_entities", {"power": power}, self._key(hidden), hass)
        assert outcome == "invalid_request" and content["content"][0]["text"] == message


class TestGetOverview:
    async def test_deny_without_cap(self, hass, reg_env):
        _, outcome, _ = await _call("get_overview", {}, _access_key(cap_search="deny"), hass)
        assert outcome == "denied"

    async def test_counts(self, hass, reg_env):
        content, outcome, _ = await _call("get_overview", {}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["total_accessible_entities"] == 3  # 2 lights + zone.home
        assert body["by_domain"] == {"light": 2, "zone": 1}
        assert body["by_area"] == {"(no area)": 1, "Bedroom": 1, "Kitchen": 1}
        assert body["unavailable_count"] == 0
        assert body["unknown_count"] == 0
        assert "mesa_mode" not in body  # mesa disabled in this data mock

    async def test_unknown_is_counted_apart_from_unavailable(self, hass, reg_env):
        # A never-pressed button or an idle event entity reads unknown; that is not an outage.
        hass.states.async_set("light.kitchen", "unknown", {})
        hass.states.async_set("light.bedroom", "unavailable", {})
        content, _, _ = await _call("get_overview", {}, _access_key(), hass)
        body = _result_json(content)
        assert body["unavailable_count"] == 1 and body["unknown_count"] == 1

    async def test_mesa_mode_present_when_active(self, hass, reg_env):
        data = MagicMock()
        data.mesa = MagicMock()
        data.store.get_settings.return_value = SimpleNamespace(mesa_mode="enforced")
        content, _, _ = await _call_tool("get_overview", {}, _access_key(), hass, data)
        assert _result_json(content)["mesa_mode"] == "enforced"

    @staticmethod
    async def _data_with_authored(hass, mesa_mode):
        from custom_components.phoenix_mcp.mesa import async_setup_mesa
        from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile

        runtime = await async_setup_mesa(hass, "enforced")
        runtime.store.set("light.gov", SemanticProfile.from_dict(
            "light.gov",
            {"semantic_profile": {"operational_boundaries": {
                "control_mode": "read_only", "control_reason": "Observe only."}}},
            default_origin=MetadataOrigin.USER,
        ))
        hass.states.async_set("light.gov", "on", {})
        data = MagicMock()
        data.mesa = runtime
        data.store.get_settings.return_value = SimpleNamespace(mesa_mode=mesa_mode)
        return data

    async def test_mesa_restrictions_present_with_cap(self, hass, reg_env):
        data = await self._data_with_authored(hass, "enforced")
        content, _, _ = await _call_tool(
            "get_overview", {}, _access_key(cap_config_read="allow"), hass, data)
        body = _result_json(content)
        assert body["mesa_mode"] == "enforced"
        r = body["mesa_restrictions"]
        assert r["by_control_mode"] == {"read_only": 1}
        assert r["restricted_entities"][0]["entity_id"] == "light.gov"

    async def test_mesa_restrictions_omitted_without_cap(self, hass, reg_env):
        data = await self._data_with_authored(hass, "enforced")
        content, _, _ = await _call_tool("get_overview", {}, _access_key(), hass, data)
        body = _result_json(content)
        assert body["mesa_mode"] == "enforced"
        assert "mesa_restrictions" not in body  # cap_config_read defaults to deny

    async def test_mesa_restrictions_omitted_when_off(self, hass, reg_env):
        data = await self._data_with_authored(hass, "off")
        content, _, _ = await _call_tool(
            "get_overview", {}, _access_key(cap_config_read="allow"), hass, data)
        assert "mesa_restrictions" not in _result_json(content)


class TestDescribeArea:
    async def test_deny_without_cap(self, hass, reg_env):
        _, outcome, _ = await _call("describe_area", {"area": "Kitchen"}, _access_key(cap_search="deny"), hass)
        assert outcome == "denied"

    async def test_describe_by_name(self, hass, reg_env):
        content, outcome, _ = await _call("describe_area", {"area": "kitchen"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["name"] == "Kitchen"
        assert body["floor_name"] == "Ground"
        assert body["accessible_entity_count"] == 1
        assert body["entities_by_domain"]["light"][0]["entity_id"] == "light.kitchen"

    async def test_empty_area_identical_not_found(self, hass, reg_env):
        # Garage exists but all its entities are denied: identical to nonexistent.
        missing, missing_outcome, _ = await _call("describe_area", {"area": "Nowhere"}, _access_key(), hass)
        hidden, hidden_outcome, _ = await _call("describe_area", {"area": "Garage"}, _access_key(), hass)
        assert hidden_outcome == missing_outcome == "not_found"
        assert hidden == missing

    async def test_missing_arg(self, hass, reg_env):
        _, outcome, _ = await _call("describe_area", {}, _access_key(), hass)
        assert outcome == "invalid_request"


def _data_no_mesa():
    data = MagicMock()
    data.mesa = None
    return data


def _lock_access_key(cap_physical_control: str = "deny") -> AccessKeyRecord:
    tree = PermissionTree(domains={"lock": PermissionNode(state="GREEN")})
    return _access_key(permissions=tree, cap_physical_control=cap_physical_control)


class TestFindAvailableActions:
    async def test_deny_without_cap(self, hass, reg_env):
        content, outcome, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["light_kitchen"]},
            _access_key(cap_search="deny"), hass, _data_no_mesa(),
        )
        assert outcome == "denied"

    async def test_inaccessible_identical_not_found(self, hass, reg_env):
        access_key = _access_key()
        missing, missing_o, _ = await _call_tool(
            "find_available_actions", {"entity_id": "light.ghost"}, access_key, hass, _data_no_mesa())
        # sensor.garage exists but is denied to this access key.
        hidden, hidden_o, _ = await _call_tool(
            "find_available_actions", {"entity_id": "sensor.garage"}, access_key, hass, _data_no_mesa())
        assert hidden_o == missing_o == "not_found"
        assert hidden == missing

    async def test_writable_service_available(self, hass, reg_env):
        content, outcome, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["light_kitchen"]},
            _access_key(), hass, _data_no_mesa())
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["writable"] is True
        turn_on = next(a for a in body["actions"] if a["service"] == "light.turn_on")
        assert turn_on["available"] is True
        assert "mesa_control_mode" not in body  # mesa disabled in this data mock

    async def test_physical_gate_blocks_without_cap(self, hass, reg_env):
        content, outcome, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["lock_front"]},
            _lock_access_key(cap_physical_control="deny"), hass, _data_no_mesa())
        assert outcome == "allowed"
        lock_svc = next(a for a in _result_json(content)["actions"] if a["service"] == "lock.lock")
        assert lock_svc["available"] is False
        assert "physical control" in lock_svc["reason"]

    async def test_physical_gate_allows_with_cap(self, hass, reg_env):
        content, _, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["lock_front"]},
            _lock_access_key(cap_physical_control="allow"), hass, _data_no_mesa())
        lock_svc = next(a for a in _result_json(content)["actions"] if a["service"] == "lock.lock")
        assert lock_svc["available"] is True

    async def test_missing_arg(self, hass, reg_env):
        _, outcome, _ = await _call_tool(
            "find_available_actions", {}, _access_key(), hass, _data_no_mesa())
        assert outcome == "invalid_request"

    async def test_includes_semantic_moments_for_any_read_entity(self, hass, reg_env, monkeypatch):
        # Purpose-built triggers/conditions (with examples) surface here for any
        # READ-accessible entity, independent of MESA profiles - the authoring
        # discovery path. Moments are omitted (not errored) if the HA lookup fails.
        async def _fake_moments(_hass, entity_id):
            return [{"id": "light.turned_on", "kind": "trigger", "example": {"trigger": "light.turned_on"}}]

        monkeypatch.setattr(
            "custom_components.phoenix_mcp.tools.discovery.async_semantic_moments", _fake_moments
        )
        content, outcome, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["light_kitchen"]},
            _access_key(), hass, _data_no_mesa())
        assert outcome == "allowed"
        body = _result_json(content)
        assert body["semantic_moments"][0]["id"] == "light.turned_on"
        assert body["semantic_moments"][0]["example"] == {"trigger": "light.turned_on"}

    async def test_semantic_moments_omitted_when_lookup_returns_none(self, hass, reg_env, monkeypatch):
        async def _no_moments(_hass, entity_id):
            return None

        monkeypatch.setattr(
            "custom_components.phoenix_mcp.tools.discovery.async_semantic_moments", _no_moments
        )
        content, _, _ = await _call_tool(
            "find_available_actions", {"entity_id": reg_env["light_kitchen"]},
            _access_key(), hass, _data_no_mesa())
        assert "semantic_moments" not in _result_json(content)


def test_rank_search_matches_multiword_and_relevance():
    from custom_components.phoenix_mcp.tools.discovery import _rank_search_matches

    rows = [
        {"entity_id": "light.kitchen", "friendly_name": "Kitchen Light"},
        {"entity_id": "light.kitchen_counter", "friendly_name": "Kitchen Counter"},
        {"entity_id": "sensor.outdoor_temp", "friendly_name": "Outdoor Temperature"},
    ]
    out = _rank_search_matches(rows, "kitchen light")
    ids = [r["entity_id"] for r in out]
    # token-AND: every word must be present, so the outdoor sensor is dropped.
    assert "sensor.outdoor_temp" not in ids
    assert set(ids) == {"light.kitchen", "light.kitchen_counter"}
    # the exact friendly-name match leads.
    assert ids[0] == "light.kitchen"


def test_rank_search_matches_empty_query_is_passthrough():
    from custom_components.phoenix_mcp.tools.discovery import _rank_search_matches

    rows = [{"entity_id": "light.a", "friendly_name": "A"}]
    assert _rank_search_matches(rows, "") == rows


def test_fuzzy_search_matches_ranks_by_similarity():
    from custom_components.phoenix_mcp.tools.discovery import _fuzzy_search_matches

    rows = [
        {"entity_id": "light.kitchen", "friendly_name": "Kitchen Light"},
        {"entity_id": "sensor.outdoor_temp", "friendly_name": "Outdoor Temperature"},
    ]
    # "kitchne" is a transposition typo of kitchen; the outdoor sensor is far off.
    out = _fuzzy_search_matches(rows, "kitchne")
    assert [r["entity_id"] for r in out] == ["light.kitchen"]


def test_fuzzy_search_matches_empty_when_nothing_close():
    from custom_components.phoenix_mcp.tools.discovery import _fuzzy_search_matches

    rows = [{"entity_id": "light.kitchen", "friendly_name": "Kitchen Light"}]
    assert _fuzzy_search_matches(rows, "xyzzyqwertz") == []


class TestEntityAliases:
    """set_entity's add_aliases / remove_aliases.

    Aliases are how Home Assistant matches an entity by voice, and it builds
    that matching from the registry's alias list ALONE. The list is ordered and
    carries a COMPUTED_NAME sentinel meaning "my own current name", so the two
    states that must stay unreachable are an empty list (the entity drops out of
    voice control entirely) and a list with the sentinel removed (it stops
    tracking renames). Add/remove makes both unreachable rather than guarded,
    which is why there is no absolute set-the-aliases argument.
    """

    def _aliases(self, hass, entity_id):
        return list(er.async_get(hass).async_get(entity_id).aliases)

    async def _set(self, hass, entity_id, access_key=None, **args):
        return await _call(
            "set_entity", {"entity_id": entity_id, "changes": args},
            access_key or _access_key(cap_registry_write="allow"), hass,
        )

    async def test_ha_seeds_the_sentinel_on_a_real_entity(self, hass, reg_env):
        """HA seeds [COMPUTED_NAME] on a real entity.

        The design relies on it: if async_get_or_create stopped seeding the
        sentinel, add/remove alone would no longer guarantee own-name matching.
        """
        assert self._aliases(hass, reg_env["light_kitchen"]) == [er.COMPUTED_NAME]

    async def test_add_appends_and_keeps_the_sentinel(self, hass, reg_env):
        eid = reg_env["light_kitchen"]
        content, outcome, _ = await self._set(hass, eid, add_aliases=["lounge lamp"])
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "lounge lamp"]
        body = json.loads(content["content"][0]["text"])
        assert body["aliases_added"] == ["lounge lamp"]
        # The reported names are RESOLVED, so the entity's own name is visible
        # rather than the sentinel that stands for it.
        assert "lounge lamp" in body["aliases"]
        assert er.COMPUTED_NAME not in body["aliases"]

    async def test_updated_projection_resolves_the_computed_name(self, hass, reg_env):
        """A metadata-only edit must not leak the restore-only null sentinel."""
        eid = reg_env["light_kitchen"]
        content, outcome, _ = await self._set(hass, eid, icon="mdi:lamp")
        assert outcome == "allowed"
        body = json.loads(content["content"][0]["text"])
        aliases = body["updated"]["aliases"]
        entry = er.async_get(hass).async_get(eid)
        assert None not in aliases
        assert er.async_get_full_entity_name(hass, entry) in aliases

    async def test_remove_takes_only_the_named_alias(self, hass, reg_env):
        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["lounge lamp", "big light"])
        _, outcome, _ = await self._set(hass, eid, remove_aliases=["big light"])
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "lounge lamp"]

    async def test_removing_every_alias_leaves_the_entity_voice_addressable(self, hass, reg_env):
        """The property that makes an absolute write unnecessary."""
        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["lounge lamp"])
        _, outcome, _ = await self._set(hass, eid, remove_aliases=["lounge lamp"])
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME]
        assert er.async_get_entity_aliases(hass, er.async_get(hass).async_get(eid))

    async def test_add_and_remove_in_one_call(self, hass, reg_env):
        """Renaming an alias is one approval, one diff, one version record."""
        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["old name"])
        _, outcome, _ = await self._set(
            hass, eid, add_aliases=["new name"], remove_aliases=["old name"])
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "new name"]

    async def test_adding_an_existing_alias_is_a_reported_no_op(self, hass, reg_env):
        """Case-insensitive, because that is how hassil matches spoken text."""
        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["Lounge Lamp"])
        content, outcome, _ = await self._set(hass, eid, add_aliases=["lounge lamp"])
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "Lounge Lamp"]
        assert json.loads(content["content"][0]["text"])["aliases_added"] == []

    async def test_removing_an_absent_alias_is_a_reported_no_op(self, hass, reg_env):
        eid = reg_env["light_kitchen"]
        content, outcome, _ = await self._set(hass, eid, remove_aliases=["never set"])
        assert outcome == "allowed"
        assert json.loads(content["content"][0]["text"])["aliases_removed"] == []

    async def test_emptying_a_sentinel_less_list_is_refused(self, hass, reg_env):
        """An entity with no sentinel CAN be emptied, so that case is refused."""
        eid = reg_env["light_kitchen"]
        er.async_get(hass).async_update_entity(eid, aliases=["only one"])
        content, outcome, _ = await self._set(hass, eid, remove_aliases=["only one"])
        assert outcome == "invalid_request"
        assert "no names at all" in content["content"][0]["text"]
        assert self._aliases(hass, eid) == ["only one"]

    @pytest.mark.parametrize("field", ["add_aliases", "remove_aliases"])
    @pytest.mark.parametrize("value,fragment", [
        (5, "string or array"),
        ({"a": 1}, "string or array"),
        (["ok", 7], "must be string"),
        (["x" * 300], "longer than"),
    ])
    async def test_a_wrong_shaped_value_is_refused_not_degraded(
        self, hass, reg_env, field, value, fragment
    ):
        eid = reg_env["light_kitchen"]
        before = self._aliases(hass, eid)
        content, outcome, _ = await self._set(hass, eid, **{field: value})
        assert outcome == "invalid_request"
        assert fragment in content["content"][0]["text"]
        assert self._aliases(hass, eid) == before

    async def test_a_bare_string_is_accepted_as_one_alias(self, hass, reg_env):
        eid = reg_env["light_kitchen"]
        _, outcome, _ = await self._set(hass, eid, add_aliases="lounge lamp")
        assert outcome == "allowed"
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "lounge lamp"]

    async def test_the_count_cap_is_enforced(self, hass, reg_env):
        from custom_components.phoenix_mcp.const import MAX_ENTITY_ALIASES

        eid = reg_env["light_kitchen"]
        content, outcome, _ = await self._set(
            hass, eid, add_aliases=[f"alias {n}" for n in range(MAX_ENTITY_ALIASES + 1)])
        assert outcome == "invalid_request"
        assert "at most" in content["content"][0]["text"]

    async def test_a_caller_supplied_absolute_list_is_refused(self, hass, reg_env):
        """`aliases` is read by the executor for the restore path only.

        If a caller could reach it, the whole-set write this design refuses would
        be back. The tool-argument schema guard exempts it on that basis.
        """
        eid = reg_env["light_kitchen"]
        content, outcome, _ = await self._set(hass, eid, aliases=[])
        assert outcome == "invalid_request"
        assert "unsupported fields" in content["content"][0]["text"]
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME]

    async def test_write_scope_is_required(self, hass, reg_env):
        """A read-only entity cannot have its spoken names edited."""
        _, outcome, _ = await self._set(
            hass, "zone.home", add_aliases=["home base"])
        assert outcome == "denied"

    async def test_the_version_snapshot_uses_ha_own_wire_form(self, hass, reg_env):
        """null for the sentinel, matching aliases_v2, so a restore round-trips.

        Resolving it to the entity's current name instead would freeze that
        name: a later rename would silently stop matching by voice.
        """
        from custom_components.phoenix_mcp.tools.registry import _entity_meta_snapshot

        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["lounge lamp"])
        snap = _entity_meta_snapshot(er.async_get(hass).async_get(eid))
        assert snap["aliases"] == [None, "lounge lamp"]
        assert json.dumps(snap)  # must survive the version store

    async def test_a_restore_reapplies_the_list_absolutely(self, hass, reg_env):
        """The one path allowed the whole-set write the tool itself refuses.

        Reproducing the admin's chosen snapshot is the operation, exactly as a
        YAML restore is exempt from the removal guard.
        """
        from custom_components.phoenix_mcp.tools.registry import _execute_set_entity
        from custom_components.phoenix_mcp.tool_common import _restore_ctx

        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["current"])
        marker = _restore_ctx.set({"user_id": "admin"})
        try:
            _, outcome, _ = await _execute_set_entity(
                {"entity_id": eid, "aliases": [None, "snapshot alias"]},
                _access_key(cap_registry_write="allow"), hass, MagicMock(),
            )
        finally:
            _restore_ctx.reset(marker)
        assert outcome == "allowed"
        # Sentinel and order both come back, not just the strings.
        assert self._aliases(hass, eid) == [er.COMPUTED_NAME, "snapshot alias"]

    async def test_describe_entity_reports_the_resolved_names(self, hass, reg_env):
        """The read half: what Assist actually matches, no sentinel in the API."""
        eid = reg_env["light_kitchen"]
        await self._set(hass, eid, add_aliases=["lounge lamp"])
        content, outcome, _ = await _call(
            "describe_entity", {"entity_id": eid},
            _access_key(cap_registry_write="allow"), hass)
        assert outcome == "allowed"
        aliases = json.loads(content["content"][0]["text"])["aliases"]
        assert "lounge lamp" in aliases
        # The sentinel, resolved. Asserted against HA's own computation rather
        # than a literal: the full name composes the device name, so hardcoding
        # it pins the fixture's shape instead of the behaviour.
        entry = er.async_get(hass).async_get(eid)
        assert er.async_get_full_entity_name(hass, entry) in aliases

    async def test_the_approval_diff_shows_resolved_names_on_both_sides(self, hass, reg_env):
        """An operator approves a change to what voice matches, not to a list
        containing a sentinel they have never heard of."""
        from custom_components.phoenix_mcp.tools.registry import _build_diff_set_entity

        eid = reg_env["light_kitchen"]
        access_key = _access_key(cap_registry_write="allow")
        diff = await _build_diff_set_entity(
            {"entity_id": eid, "add_aliases": ["lounge lamp"]}, access_key, hass)
        preview = diff["preview"]["aliases"]
        own_name = er.async_get_full_entity_name(
            hass, er.async_get(hass).async_get(eid))
        assert preview["before"] == [own_name]
        assert preview["after"] == [own_name, "lounge lamp"]
        assert diff["target"] == {
            "type": "entity", "id": eid, "label": own_name,
        }


class TestSearchMembership:
    """Membership is bounded discovery evidence, independently scoped per member."""

    @pytest.mark.parametrize("attrs,expected", [
        ({"group_entities": ["light.bedroom", "light.kitchen", "light.bedroom"]},
         {"is_group": True, "member_entity_ids": ["light.bedroom", "light.kitchen"]}),
        ({"group_entities": [], "entity_id": ["light.kitchen"]},
         {"is_group": True, "member_entity_ids": []}),
        ({"group_entities": ["bad", "light.bedroom"], "entity_id": ["light.kitchen"]},
         {"is_group": True, "member_entity_ids": ["light.kitchen"]}),
        ({"entity_id": "light.kitchen"}, {"is_group": False}),
        ({"entity_id": {"light.kitchen": True}}, {"is_group": False}),
        ({"entity_id": ["light.kitchen", None]}, {"is_group": False}),
        ({"entity_id": ["LIGHT.KITCHEN"]}, {"is_group": False}),
        ({"group_members": ["light.kitchen"]}, {"is_group": False}),
        ({}, {"is_group": False}),
    ])
    async def test_evidence(self, hass, reg_env, attrs, expected):
        hass.states.async_set("light.aggregate", "on", attrs)
        content, outcome, _ = await _call("search_entities", {
            "query": "light.aggregate", "include_membership": True,
        }, _access_key(), hass)
        assert outcome == "allowed"
        row = _result_json(content)["entities"][0]
        assert {k: row[k] for k in ("is_group", "member_entity_ids") if k in row} == expected

    @pytest.mark.parametrize("collection", [list, tuple, set, frozenset])
    async def test_collection_types(self, hass, reg_env, collection):
        hass.states.async_set("light.aggregate", "on", {"entity_id": collection(["light.kitchen"])})
        content, _, _ = await _call("search_entities", {"query": "aggregate", "include_membership": True}, _access_key(), hass)
        assert _result_json(content)["entities"][0]["member_entity_ids"] == ["light.kitchen"]

    @pytest.mark.parametrize("query", ["light.kitchen", "kitchen", "kitchne"])
    async def test_projection_and_scoping(self, hass, reg_env, query):
        registry = er.async_get(hass)
        registry.async_update_entity("light.bedroom", hidden_by=er.RegistryEntryHider.USER)
        hass.states.async_set("light.kitchen", "on", {"entity_id": [
            "light.kitchen", "light.bedroom", "sensor.garage", "light.missing",
        ]})
        # Nested cycle remains direct membership, never expanded.
        hass.states.async_set("light.bedroom", "off", {"entity_id": ["light.kitchen", "zone.home"]})
        content, _, _ = await _call("search_entities", {
            "query": query, "area": "Kitchen", "state": "on", "domain": "light",
            "limit": 1, "include_membership": True,
        }, _access_key(), hass)
        row = _result_json(content)["entities"][0]
        assert row["member_entity_ids"] == ["light.bedroom", "light.kitchen"]

    async def test_default_does_not_compute_metadata(self, hass, reg_env):
        with patch("custom_components.phoenix_mcp.tools.discovery._search_membership", side_effect=AssertionError):
            for args in ({}, {"include_membership": False}):
                content, _, _ = await _call("search_entities", args, _access_key(), hass)
                assert all("is_group" not in row and "member_entity_ids" not in row
                           for row in _result_json(content)["entities"])

    # A read takes "true" as true and an empty placeholder as not given.
    @pytest.mark.parametrize("value", [1, 0, "yes", {}])
    async def test_argument_validation_and_capability_precedence(self, hass, reg_env, value):
        args = {"include_membership": value}
        assert (await _call("search_entities", args, _access_key(), hass))[1] == "invalid_request"
        assert (await _call("search_entities", args, _access_key(cap_search="deny"), hass))[1] == "denied"

    async def test_registry_only_parent_and_member(self, hass, reg_env):
        registry = er.async_get(hass)
        entry = registry.async_get_or_create("light", "test_integration", "membership_disabled",
                                             suggested_object_id="disabled_member")
        registry.async_update_entity(entry.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
        hass.states.async_set("light.kitchen", "on", {"entity_id": [entry.entity_id]})
        content, _, _ = await _call("search_entities", {"registry_state": "all", "include_membership": True}, _access_key(), hass)
        rows = {row["entity_id"]: row for row in _result_json(content)["entities"]}
        assert rows[entry.entity_id]["is_group"] is None
        assert "member_entity_ids" not in rows[entry.entity_id]
        assert rows["light.kitchen"]["member_entity_ids"] == [entry.entity_id]
        access_key = _access_key(permissions=PermissionTree(entities={
            "light.kitchen": PermissionNode(state="YELLOW"), entry.entity_id: PermissionNode(state="GREEN"),
        }))
        content, _, _ = await _call("search_entities", {"include_membership": True}, access_key, hass)
        assert _result_json(content)["entities"][0]["member_entity_ids"] == []

    async def test_red_ancestor(self, hass, reg_env):
        hass.states.async_set("light.kitchen", "on", {"entity_id": ["sensor.garage"]})
        access_key = _access_key(permissions=PermissionTree(
            domains={"light": PermissionNode(state="GREEN"), "sensor": PermissionNode(state="RED")},
            entities={"sensor.garage": PermissionNode(state="GREEN")},
        ))
        content, _, _ = await _call("search_entities", {"query": "kitchen", "include_membership": True}, access_key, hass)
        assert _result_json(content)["entities"][0]["member_entity_ids"] == []

    @pytest.mark.parametrize("exposure", [False, True])
    async def test_pass_through_exposure(self, hass, reg_env, exposure):
        hass.states.async_set("light.kitchen", "on", {"entity_id": ["sensor.garage", "light.bedroom"]})
        assert await async_setup_component(hass, "homeassistant", {})
        for entity_id in ("light.kitchen", "light.bedroom", "sensor.garage"):
            async_expose_entity(hass, "conversation", entity_id, entity_id != "sensor.garage")
        content, _, _ = await _call("search_entities", {"query": "kitchen", "include_membership": True},
                                    _access_key(pass_through=True, use_assist_exposure=exposure), hass)
        assert _result_json(content)["entities"][0]["member_entity_ids"] == (
            ["light.bedroom"] if exposure else ["light.bedroom", "sensor.garage"])

    async def test_bounds_do_not_return_partial_lists(self, hass, reg_env):
        from custom_components.phoenix_mcp.tools.discovery import _search_membership
        from custom_components.phoenix_mcp.const import MAX_SEARCH_MEMBERS

        hass.states.async_set("light.aggregate", "on", {"entity_id": ["light.kitchen"] * (MAX_SEARCH_MEMBERS + 1)})
        assert _search_membership("light.aggregate", _access_key(), hass, None, [4096]) == {"is_group": None}
        hass.states.async_set("light.aggregate", "on", {"entity_id": ["light.kitchen", "light.bedroom"]})
        assert _search_membership("light.aggregate", _access_key(), hass, None, [1]) == {"is_group": None}
        budget = [2]
        assert _search_membership("light.aggregate", _access_key(), hass, None, budget)["is_group"] is True
        assert budget == [0]
        assert _search_membership("light.aggregate", _access_key(), hass, None, budget) == {"is_group": None}

    async def test_fuzzy_wait_rechecks_parent_and_members(self, hass, reg_env):
        from custom_components.phoenix_mcp.tools.discovery import _tool_search_entities

        access_key = _access_key()
        hass.states.async_set("light.kitchen", "on", {"entity_id": ["light.bedroom"]})

        async def change():
            access_key.permissions.entities["light.bedroom"] = PermissionNode(state="RED")

        data = MagicMock(mesa=None)
        with _during_fuzzy_ranking(hass, change):
            content, _, _ = await _tool_search_entities({"query": "kitchne", "include_membership": True}, access_key, hass, data)
        assert _result_json(content)["entities"][0]["member_entity_ids"] == []

        async def removal():
            hass.states.async_remove("light.kitchen")
            er.async_get(hass).async_remove("light.kitchen")

        with _during_fuzzy_ranking(hass, removal):
            content, _, _ = await _tool_search_entities({"query": "kitchne", "include_membership": True}, access_key, hass, data)
        assert _result_json(content)["entities"] == []

    @pytest.mark.parametrize("change", ["revoke", "policy", "kill_switch"])
    async def test_fuzzy_wait_rechecks_request_authority(self, hass, reg_env, change):
        from custom_components.phoenix_mcp.const import DOMAIN
        from custom_components.phoenix_mcp.request_authority import (
            AuthorityChangedError, RequestAuthority, policy_version, request_authority,
        )
        from custom_components.phoenix_mcp.tools.discovery import _tool_search_entities

        access_key = _access_key()
        data = MagicMock(mesa=None, ready=True, shutting_down=False)
        data.store.get_settings.return_value.kill_switch = False
        data.store.get_access_key_by_hash.return_value = access_key
        hass.data[DOMAIN] = data

        async def rank_after_change():
            if change == "revoke":
                data.store.get_access_key_by_hash.return_value = None
            elif change == "policy":
                access_key.settings_version += 1
            else:
                data.store.get_settings.return_value.kill_switch = True

        authority = request_authority.set(RequestAuthority(hass, data, access_key.id, access_key.access_key_hash))
        version = policy_version.set(access_key.settings_version)
        try:
            with _during_fuzzy_ranking(hass, rank_after_change):
                with pytest.raises(AuthorityChangedError):
                    await _tool_search_entities({"query": "kitchne", "include_membership": True}, access_key, hass, data)
        finally:
            policy_version.reset(version)
            request_authority.reset(authority)

    async def test_page_budget_and_id_bound(self, hass, reg_env):
        from custom_components.phoenix_mcp.tools.discovery import _search_membership
        from custom_components.phoenix_mcp.const import MAX_SEARCH_MEMBER_ID_LEN

        hass.states.async_set("light.kitchen", "on", {"entity_id": ["light.bedroom"]})
        hass.states.async_set("light.bedroom", "off", {"entity_id": ["light.kitchen"]})
        with patch("custom_components.phoenix_mcp.tools.discovery.MAX_SEARCH_MEMBER_CHECKS", 1):
            content, _, _ = await _call("search_entities", {"domain": "light", "include_membership": True}, _access_key(), hass)
        rows = _result_json(content)["entities"]
        assert sum(row["is_group"] is True for row in rows) == 1
        assert sum(row["is_group"] is None for row in rows) == 1
        assert all("member_entity_ids" not in row for row in rows if row["is_group"] is None)
        hass.states.async_set("light.kitchen", "on", {"entity_id": ["light." + "x" * MAX_SEARCH_MEMBER_ID_LEN]})
        assert _search_membership("light.kitchen", _access_key(), hass, None, [4096]) == {"is_group": None}


@pytest.fixture
def definition_env(hass: HomeAssistant):
    """One entity defined each way: a UI Template helper, storage and YAML helpers, an integration, an automation."""
    ent_reg = er.async_get(hass)
    template = MockConfigEntry(domain="template", title="Server Room AC Not On 10min", entry_id="01TEMPLATEHELPER")
    template.add_to_hass(hass)
    integration = MockConfigEntry(domain="hue", entry_id="hue-entry")
    integration.add_to_hass(hass)
    rows = {
        "binary_sensor.ac_not_on": ("binary_sensor", "template", "01TEMPLATEHELPER", template, {}),
        "input_boolean.guest": ("input_boolean", "input_boolean", "guest", None, {"editable": True}),
        "input_boolean.yaml_flag": ("input_boolean", "input_boolean", "yaml_flag", None, {"editable": False}),
        "light.hue_lamp": ("light", "hue", "lamp-1", integration, {}),
        "automation.wake": ("automation", "automation", "1700", None, {"id": "1700"}),
        "tag.front_door": ("tag", "tag", "front_door", None, {"tag_id": "front_door"}),
    }
    for entity_id, (domain, platform, unique_id, entry, attrs) in rows.items():
        ent_reg.async_get_or_create(domain, platform, unique_id, config_entry=entry,
                                    suggested_object_id=entity_id.split(".")[1])
        hass.states.async_set(entity_id, "on", attrs)
    hass.states.async_set("binary_sensor.unregistered", "on")
    return hass


def _definition_key(**caps) -> AccessKeyRecord:
    return _access_key(permissions=PermissionTree(domains={
        domain: PermissionNode(state="GREEN") for domain in ("binary_sensor", "input_boolean", "light", "automation", "tag")}),
        **{"cap_helper_write": "allow", "cap_yaml_edit": "allow", "cap_automation_write": "allow", **caps})


class TestDescribeEntityDefinedBy:
    @pytest.mark.parametrize(("entity_id", "expected"), [
        ("binary_sensor.ac_not_on", {"kind": "ui_helper", "helper_type": "template", "title": "Server Room AC Not On 10min",
                                     "entry_id": "01TEMPLATEHELPER", "read_with": "get_helper_settings"}),
        ("input_boolean.guest", {"kind": "storage_helper", "helper_type": "input_boolean", "helper_id": "guest",
                                 "read_with": "list_helpers"}),
        ("input_boolean.yaml_flag", {"kind": "yaml", "read_with": "get_yaml_config"}),
        ("light.hue_lamp", {"kind": "integration", "integration": "hue"}),
        ("automation.wake", {"kind": "yaml", "read_with": "get_automation"}),
        # Tags exist only in storage and carry no editable flag.
        ("tag.front_door", {"kind": "storage_helper", "helper_type": "tag", "helper_id": "front_door",
                            "read_with": "list_helpers"}),
    ])
    async def test_says_where_an_entity_is_defined_and_what_reads_it(self, definition_env, entity_id, expected):
        content, outcome, _ = await _call("describe_entity", {"entity_id": entity_id}, _definition_key(), definition_env)
        assert outcome == "allowed" and _result_json(content)["defined_by"] == expected

    async def test_a_tool_or_id_the_key_cannot_use_is_left_out(self, definition_env):
        content, _, _ = await _call("describe_entity", {"entity_id": "binary_sensor.ac_not_on"},
                                    _definition_key(cap_helper_write="deny", cap_registry_read="deny"), definition_env)
        assert _result_json(content)["defined_by"] == {"kind": "ui_helper", "helper_type": "template",
                                                       "title": "Server Room AC Not On 10min"}

    async def test_a_helper_title_is_scrubbed_like_other_entry_titles(self, definition_env):
        entry = definition_env.config_entries.async_get_entry("01TEMPLATEHELPER")
        definition_env.config_entries.async_update_entry(entry, title="Rack token=hunter2 via http://user:pw@nas/x")
        content, _, _ = await _call("describe_entity", {"entity_id": "binary_sensor.ac_not_on"},
                                    _definition_key(), definition_env)
        title = _result_json(content)["defined_by"]["title"]
        assert "hunter2" not in title and "user:pw" not in title and title.startswith("Rack token=")

    async def test_an_entity_without_a_registry_entry_is_not_guessed(self, definition_env):
        content, outcome, _ = await _call("describe_entity", {"entity_id": "binary_sensor.unregistered"},
                                          _definition_key(), definition_env)
        assert outcome == "allowed" and "defined_by" not in _result_json(content)
