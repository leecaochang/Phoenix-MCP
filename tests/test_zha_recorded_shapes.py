"""The ZHA reply fields Phoenix reads, checked against ZHA's own recorded replies.

zha and zigpy are not installed in the test stack, so ZHA's WebSocket replies are recorded from
Core's zha on an in-memory radio (tests/fixtures/zha). READS names every field radio.py and the
radio tools take from each reply; a ZHA release that renames or drops one fails here once the
recordings are taken again, and the projections are checked to fill every field from them.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import custom_components.phoenix_mcp.radio as radio

FIXTURES = Path(__file__).parent / "fixtures" / "zha"

# Recording -> the paths read from it; "[]" walks every item of a list.
READS: dict[str, tuple[str, ...]] = {
    # radio.project_zha_network
    "network_settings": (
        "radio_type", "settings.network_info.channel", "settings.network_info.channel_mask",
        "settings.network_info.pan_id", "settings.network_info.extended_pan_id",
        "settings.network_info.nwk_update_id", "settings.network_info.security_level",
        "settings.node_info.ieee", "settings.node_info.nwk", "settings.node_info.logical_type",
    ),
    # radio.project_zha_device
    "device_lantern": (
        "ieee", "nwk", "name", "manufacturer", "model", "quirk_applied", "power_source", "lqi", "rssi",
        "last_seen", "available", "device_type", "entities.[].entity_id", "entities.[].name",
        "neighbors.[].lqi", "neighbors.[].depth", "neighbors.[].relationship", "neighbors.[].device_type",
        "neighbors.[].ieee", "neighbors.[].nwk",
    ),
    # radio.normalize_zha_group, for zha/groups and the group writes' replies
    "groups": ("[].group_id", "[].name", "[].members.[].device.ieee", "[].members.[].endpoint_id",
               "[].members.[].entities.[].entity_id"),
    "group_add": ("group_id", "name", "members.[].device.ieee", "members.[].endpoint_id"),
    # tools/radio.py, the groupable endpoints a group may take
    "devices_groupable": ("[].device.ieee", "[].endpoint_id"),
    # radio.async_confirm_device_removed
    "devices": ("[].ieee",),
}


def _recording(name: str) -> Any:
    return json.loads((FIXTURES / f"{name}.json").read_text())


def _values(value: Any, path: list[str]) -> list[Any]:
    """Every value at `path`; a missing key or an empty list yields a KeyError naming it."""
    if not path:
        return [value]
    head, rest = path[0], path[1:]
    if head == "[]":
        if not isinstance(value, list) or not value:
            raise KeyError("[] (an empty or missing list)")
        return [found for item in value for found in _values(item, rest)]
    if not isinstance(value, dict) or head not in value:
        raise KeyError(head)
    return _values(value[head], rest)


@pytest.mark.parametrize("name", sorted(READS))
def test_every_field_phoenix_reads_is_in_the_recording(name: str) -> None:
    recorded = _recording(name)
    missing = []
    for path in READS[name]:
        try:
            values = _values(recorded, path.split("."))
        except KeyError as err:
            missing.append(f"{path}: {err}")
            continue
        if any(value is None for value in values):
            missing.append(f"{path}: null")
    assert not missing, f"{name}.json lacks fields Phoenix reads: {missing}"


def test_the_network_projection_fills_every_field() -> None:
    projected = radio.project_zha_network(_recording("network_settings"))
    assert all(value is not None for value in projected.values())
    assert all(value is not None for value in projected["coordinator"].values())


def test_the_device_projection_fills_every_field() -> None:
    recorded = _recording("device_lantern")
    projected = radio.project_zha_device(
        recorded,
        accessible_entity_ids={item["entity_id"] for item in recorded["entities"]},
        visible_ieee_map={},
        pass_through=True,
    )
    assert all(projected[key] is not None for key in projected if key not in ("entities", "neighbors"))
    assert projected["entities"] and projected["neighbors"]
    for neighbor in projected["neighbors"]:
        assert all(value is not None for value in neighbor.values())
        assert isinstance(neighbor["lqi"], int) and isinstance(neighbor["depth"], int)


def test_the_group_replies_normalize() -> None:
    [group] = radio.normalize_zigbee_groups("zha", _recording("groups"))
    assert len(group["members"]) == 2 and group["entity_ids"]
    created = radio.normalize_zha_group(_recording("group_add"))
    assert created["members"]
