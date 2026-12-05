"""A child device's hub is read through its public fields, never the deprecated via_device_id shim.

Home Assistant 2026.11 returns a ChildDeviceEntry for a child device. Reading via_device_id on one from
a custom integration logs a deprecation warning and stops working in 2027.9. Phoenix reads the field
through device_semantics.device_entry_value, which uses the public dict_repr.
"""

from __future__ import annotations

import ast
from datetime import timedelta
import logging
from pathlib import Path
from unittest.mock import MagicMock, patch

from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.device_semantics import device_entry_value
from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings

PACKAGE = Path(__file__).resolve().parent.parent / "custom_components" / "phoenix_mcp"
# The one module that may name the field: it reads it from a plain stand-in that has no dict_repr.
_ALLOWED = {"device_semantics.py"}


def test_no_module_reads_via_device_id_as_an_attribute():
    found = []
    for path in PACKAGE.rglob("*.py"):
        if "mesa_core" in path.parts or path.name in _ALLOWED:
            continue
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Attribute) and node.attr == "via_device_id":
                found.append(f"{path.relative_to(PACKAGE)}:{node.lineno}")
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr"
                    and len(node.args) > 1 and isinstance(node.args[1], ast.Constant)
                    and node.args[1].value == "via_device_id"):
                found.append(f"{path.relative_to(PACKAGE)}:{node.lineno}")
    assert found == []


async def test_an_offline_child_device_is_scanned_without_the_shim_warning(hass, caplog):
    entry = MockConfigEntry(domain="garden", title="Garden hub")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    hub = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("garden", "hub")}, name="Hub")
    child = devices.async_get_or_create_child(config_entry_id=entry.entry_id, identifiers={("garden", "valve")},
                                              name="Valve", parent_device_id=hub.id)
    assert isinstance(child, dr.ChildDeviceEntry)
    assert device_entry_value(child, "via_device_id") is None
    entity = er.async_get(hass).async_get_or_create("switch", "garden", "valve", config_entry=entry,
                                                    device_id=child.id)
    hass.states.async_set(entity.entity_id, "unavailable")

    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(),
                      utcnow() + timedelta(days=2))
    caplog.set_level(logging.WARNING)
    with patch.object(ScanContext, "readable", lambda _self, _entity_id: True):
        findings = await sections.devices(ctx)
    assert [f.object_id for f in findings if f.problem == "device_offline"] == [child.id]
    assert "ChildDeviceEntry" not in caplog.text
