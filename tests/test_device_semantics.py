"""Device-registry snapshots handle legacy and child-device shapes and fail closed.

Effective area resolves through parent devices, and conflicting identities or
invalid ancestry are reported rather than guessed at.
"""

import pytest

from types import SimpleNamespace
from unittest.mock import patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.device_semantics import (
    device_authority_chain,
    device_registry_snapshot,
    device_registry_snapshot_from_registry,
    effective_entity_area_id,
)


def test_conflicting_identity_and_invalid_ancestry_fail_closed() -> None:
    first = {"id": "conflict", "area_id": "one"}
    second = {"id": "conflict", "area_id": "two", "parent_device_id": "missing"}
    invalid_child = {
        "id": "invalid-child",
        "area_id": None,
        "parent_device_id": "missing",
    }
    snapshot = device_registry_snapshot_from_registry(
        SimpleNamespace(devices=[first], child_devices=[second, invalid_child])
    )

    assert snapshot.get("conflict") is None
    assert snapshot.conflicting_ids == frozenset({"conflict"})
    assert snapshot.effective_area_id("invalid-child") is None
    assert snapshot.invalid_ancestry_ids == frozenset({"invalid-child"})


async def test_real_child_collection_inherits_one_parent_area(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain="test_integration", entry_id="child-semantics")
    entry.add_to_hass(hass)
    parent_area = ar.async_get(hass).async_create("Parent Area")
    child_area = ar.async_get(hass).async_create("Child Area")
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "parent")},
        name="Parent",
    )
    registry.async_update_device(parent.id, area_id=parent_area.id)
    child = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "child")},
        name="Child",
        parent_device_id=parent.id,
    )

    snapshot = device_registry_snapshot(hass)
    assert set(snapshot.by_id) == {parent.id, child.id}
    assert snapshot.effective_area_id(child.id) == parent_area.id
    assert snapshot.parent_id(child.id) == parent.id
    assert snapshot.child_ids(parent.id) == (child.id,)

    registry.async_update_child_device(child.id, area_id=child_area.id)
    snapshot = device_registry_snapshot(hass)
    assert snapshot.effective_area_id(child.id) == child_area.id


def test_entity_direct_area_presence_prevents_device_fallback() -> None:
    device = {"id": "child", "area_id": "device-area"}
    snapshot = device_registry_snapshot_from_registry(
        SimpleNamespace(devices=[device])
    )

    assert effective_entity_area_id(
        SimpleNamespace(area_id="", device_id="child"), snapshot
    ) is None
    assert effective_entity_area_id(
        SimpleNamespace(area_id=None, device_id="child"), snapshot
    ) == "device-area"


async def test_authority_chain_follows_one_valid_parent(hass: HomeAssistant) -> None:
    """A main device stands alone and a child device joins its main parent."""
    entry = MockConfigEntry(domain="test_integration")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    main = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "main")}
    )
    child = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "child")},
        parent_device_id=main.id,
    )
    assert device_authority_chain(hass, "absent") == ("absent",)
    assert device_authority_chain(hass, main.id) == (main.id,)
    assert device_authority_chain(hass, child.id) == (child.id, main.id)
    assert device_authority_chain(hass, None) == ()


@pytest.mark.parametrize(
    "devices",
    [
        {"child": SimpleNamespace(id="child", parent_device_id="main")},
        {"child": SimpleNamespace(id="child", parent_device_id="middle"),
         "middle": SimpleNamespace(id="middle", parent_device_id="main"),
         "main": SimpleNamespace(id="main")},
    ],
)
def test_authority_chain_refuses_malformed_ancestry(devices) -> None:
    """A missing parent or a child of a child is malformed ancestry: None."""
    registry = SimpleNamespace(async_get=devices.get)
    with patch(  # Core cannot: its registry refuses a missing parent and a child of a child
        "custom_components.phoenix_mcp.device_semantics.dr.async_get",
        return_value=registry,
    ):
        assert device_authority_chain(object(), "child") is None


async def test_part_ids_exclude_via_dependents_and_children(
    hass: HomeAssistant,
) -> None:
    entry = MockConfigEntry(domain="test_integration")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    main = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "main")}
    )
    part = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "part")},
        parent_device_id=main.id,
    )
    dependent = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "dependent")},
        via_device_id=main.id,
    )
    snapshot = device_registry_snapshot(hass)

    assert snapshot.part_ids(main.id) == (part.id,)
    assert set(snapshot.child_ids(main.id)) == {part.id, dependent.id}
    assert snapshot.part_ids(part.id) == ()
    assert snapshot.part_ids(dependent.id) == ()
