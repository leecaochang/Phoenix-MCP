"""Tidy-ups: registry gaps that quietly make a home harder to use, each with a confined fix.

A device with no area is left out of every area command, card and voice request ("turn off the
kitchen"). A sensor with a unit but no device class gets no unit conversion, and Home Assistant
cannot tell what it measures; long-term statistics follow its state class, not this. Each finding names the one change that fixes it: the
device's area, or the sensor's device class from the classes Home Assistant allows for its unit.
Units several kinds of sensor share ("%", ppm, litres) are left out, since a CPU load is not a
humidity. Service devices (cloud accounts, add-ons) belong to no room and are skipped.
"""

from __future__ import annotations

from collections.abc import Mapping
import re
from typing import Any

from homeassistant.components.sensor.const import DEVICE_CLASS_UNITS
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers.device_registry import DeviceEntryType

from ..device_semantics import device_effective_area_id
from ..policy_engine import Permission, resolve_device_registry_access
from .context import ScanContext
from .findings import Finding

# A unit qualifies when at most this many device classes allow it.
MAX_CLASSES_PER_UNIT = 2
_SHARED_UNITS = frozenset({None, "%"})
_HINT_LIMIT = 3
_WORD = re.compile(r"[a-z0-9]+")


def unit_classes() -> dict[str, list[str]]:
    """Device classes by the units that name them clearly enough to suggest one."""
    found: dict[str, set[str]] = {}
    for device_class, units in DEVICE_CLASS_UNITS.items():
        for unit in units:
            if unit not in _SHARED_UNITS:
                found.setdefault(str(unit), set()).add(str(getattr(device_class, "value", device_class)))
    return {unit: sorted(classes) for unit, classes in found.items() if len(classes) <= MAX_CLASSES_PER_UNIT}


def _numeric(value: str) -> bool:
    try:
        float(value)
    except (TypeError, ValueError):
        return False
    return True


def _area_hints(name: str, areas: list[Any]) -> list[Any]:
    """Areas whose whole name appears among the device name's words, longest first."""
    words = set(_WORD.findall(name.lower()))
    hits = [area for area in areas if (area_words := _WORD.findall(area.name.lower())) and set(area_words) <= words]
    return sorted(hits, key=lambda area: -len(area.name))[:_HINT_LIMIT]


def _device_findings(ctx: ScanContext, entities_by_device: dict[str, list[str]]) -> list[Finding]:
    areas = list(ar.async_get(ctx.hass).async_list_areas())
    findings: list[Finding] = []
    for device_id, entity_ids in sorted(entities_by_device.items()):
        device = ctx.devices.async_get(device_id)
        # A child device with no area of its own sits in its parent's.
        if device is None or device.disabled_by is not None or device_effective_area_id(ctx.hass, device_id):
            continue
        # A child device has no entry type of its own (HA 2026.12 reports reading it); its
        # parent's says whether it is a service.
        parent_id = getattr(device, "parent_device_id", None)
        owner = ctx.devices.async_get(parent_id) if parent_id else device
        if getattr(owner, "entry_type", None) == DeviceEntryType.SERVICE:
            continue
        if ctx.excluded_device(device):
            ctx.skip_excluded(f"device:{device.id}")
            continue
        if resolve_device_registry_access(device_id, ctx.key, ctx.hass) not in (Permission.READ, Permission.WRITE):
            continue
        # A device holding a MESA Prohibited entity is the administrator's to place.
        if any(entry.entity_id in ctx.prohibited for entry in ctx.entities.entities.get_entries_for_device_id(device_id)):
            continue
        ctx.cover("tidy").checked += 1
        name = ctx.device_name(device)
        hints = _area_hints(name, areas)
        fix: dict[str, Any] = {"kind": "device_area", "tool": "set_device", "target": device_id}
        # One clear suggestion can be accepted for many devices at once; none or several wait for a choice.
        if len(hints) == 1:
            fix["suggested"] = hints[0].id
        findings.append(Finding(
            "tidy", "device_no_area", "low", "device", device_id, name,
            params={"entities": len(entity_ids)},
            evidence={"entities": sorted(entity_ids)[:5], "area_hints": [area.name for area in hints]},
            fix=fix,
        ))
    return findings


async def tidy(ctx: ScanContext) -> list[Finding]:
    """Devices with no area, and numeric sensors with a unit but no device class."""
    classes = unit_classes()
    findings: list[Finding] = []
    without_area: dict[str, list[str]] = {}
    for state in ctx.states():
        entry = ctx.entry(state.entity_id)
        if entry is None or entry.disabled_by is not None:
            continue
        if entry.device_id and not entry.area_id and entry.entity_category is None:
            without_area.setdefault(entry.device_id, []).append(state.entity_id)
        if state.domain != "sensor" or entry.entity_category is not None:
            continue
        unit = state.attributes.get("unit_of_measurement")
        if (not isinstance(unit, str) or unit not in classes or state.attributes.get("device_class")
                or entry.device_class or entry.original_device_class or not _numeric(state.state)):
            continue
        ctx.cover("tidy").checked += 1
        choices = classes[unit]
        findings.append(Finding(
            "tidy", "sensor_no_device_class", "low", "entity", state.entity_id, state.name,
            params={"unit": unit}, area=ctx.area_name(state.entity_id),
            evidence={"unit": unit, "device_classes": choices},
            fix={"kind": "entity_device_class", "tool": "set_entity", "target": state.entity_id, "choices": choices},
        ))
    return _device_findings(ctx, without_area) + findings


def _changes(args: Mapping[str, Any], target_key: str) -> dict[str, Any]:
    """The fields a normalized registry call would change: everything but its target and private keys."""
    return {key: value for key, value in args.items() if key != target_key and not key.startswith("_")}


def device_area_confined(_choices: tuple[str, ...], args: Mapping[str, Any]) -> bool:
    """A set_device fix may set the area and nothing else, and never clear it."""
    changes = _changes(args, "device_id")
    return set(changes) == {"area_id"} and isinstance(changes["area_id"], str) and bool(changes["area_id"].strip())


def device_class_confined(choices: tuple[str, ...], args: Mapping[str, Any]) -> bool:
    """A set_entity fix may set the device class, to one its unit allows, and nothing else."""
    changes = _changes(args, "entity_id")
    return set(changes) == {"device_class"} and changes["device_class"] in choices
