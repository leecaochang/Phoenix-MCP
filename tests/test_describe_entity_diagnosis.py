"""describe_entity says why a broken entity may not work, in the one read an agent already makes.

An entity that is unavailable, unknown, without a state, disabled or only restored gets ``diagnosis``:
its integration entry's state and setup failure reason, the open repairs Home Assistant files under
that entry, how the device's other readable entities stand, and plain notes. Each part needs the
capability of the tool it stands in for (list_integrations, get_repairs, get_device) and only covers
an entry or device the key may read. A working entity gets no diagnosis.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

ALL_CAPS = {"cap_integration_write": "allow", "cap_diagnostics": "allow", "cap_registry_read": "allow"}


def _key(hidden: tuple[str, ...] = (), **caps) -> AccessKeyRecord:
    tree = PermissionTree(domains={"sensor": PermissionNode(state="GREEN"), "switch": PermissionNode(state="GREEN")},
                          entities={entity_id: PermissionNode(state="RED") for entity_id in hidden})
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           cap_search="allow", permissions=tree, **{**ALL_CAPS, **caps})


async def _describe(hass: HomeAssistant, entity_id: str, key: AccessKeyRecord) -> dict:
    content, outcome, _ = await _call_tool("describe_entity", {"entity_id": entity_id}, key, hass, MagicMock())
    assert outcome == "allowed", content
    return json.loads(content["content"][0]["text"])


@pytest.fixture
def meter(hass: HomeAssistant):
    """A water meter whose integration keeps retrying, with a repair filed under its entry and four other
    entities: one working, one unavailable, one disabled and one the key may not read."""
    entry = MockConfigEntry(domain="test_meter", title="Water meter at 192.168.1.50", state=ConfigEntryState.SETUP_RETRY,
                            reason="Timeout connecting to 192.168.1.50")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test_meter", "m1")},
                                                    name="Water meter")
    registry = er.async_get(hass)
    ids = {}
    for key, state, disabled in (("flow", "unavailable", False), ("total", "120", False), ("leak", "unavailable", False),
                                 ("battery", None, True), ("secret", "1", False)):
        row = registry.async_get_or_create("sensor", "test_meter", key, config_entry=entry, device_id=device.id,
                                           suggested_object_id=f"meter_{key}",
                                           disabled_by=er.RegistryEntryDisabler.USER if disabled else None)
        if state is not None:
            hass.states.async_set(row.entity_id, state)
        ids[key] = row.entity_id
    ir.async_create_issue(hass, "test_meter", "firmware_old", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="firmware_old", config_entry_id=entry.entry_id)
    other = MockConfigEntry(domain="test_meter", title="Another meter")
    other.add_to_hass(hass)
    ir.async_create_issue(hass, "test_meter", "other_entry", is_fixable=False, severity=ir.IssueSeverity.ERROR,
                          translation_key="other", config_entry_id=other.entry_id)
    return entry, device, ids


async def test_a_broken_entity_says_why(hass: HomeAssistant, meter):
    entry, device, ids = meter
    diagnosis = (await _describe(hass, ids["flow"], _key(hidden=(ids["secret"],))))["diagnosis"]
    integration = diagnosis["integration"]
    assert (integration["domain"], integration["state"]) == ("test_meter", "setup_retry")
    # The entry's title and failure reason are scrubbed as list_integrations scrubs them.
    assert integration["title"].startswith("Water meter at ")
    assert integration["setup_failure_reason"].startswith("Timeout connecting to ")
    assert "192.168.1.50" not in json.dumps(diagnosis)
    [repair] = diagnosis["repairs"]
    assert repair["severity"] == "warning" and repair["repair_ref"].startswith("repair_")
    # The device's other entities the key reads: the hidden one is neither counted nor named.
    assert diagnosis["device"] == {"device_id": device.id, "name": "Water meter", "disabled_by": None,
                                   "other_entities": {"available": 1, "unavailable": 1, "disabled": 1}}
    assert "notes" not in diagnosis


async def test_a_working_entity_gets_no_diagnosis(hass: HomeAssistant, meter):
    _entry, _device, ids = meter
    assert "diagnosis" not in await _describe(hass, ids["total"], _key())


async def test_disabled_and_restored_entities_say_so(hass: HomeAssistant, meter):
    _entry, _device, ids = meter
    disabled = (await _describe(hass, ids["battery"], _key()))["diagnosis"]
    assert disabled["notes"] == ["It has no state because it is disabled."]
    hass.states.async_set(ids["total"], "unavailable", {"restored": True})
    restored = (await _describe(hass, ids["total"], _key()))["diagnosis"]
    assert restored["notes"] == ["Home Assistant restored this state: its integration does not provide the entity right now."]


async def test_each_part_needs_its_own_tools_capability(hass: HomeAssistant, meter):
    """No integration or repair capability, no entry facts; no diagnostics, no repairs; no registry read, no device."""
    _entry, _device, ids = meter
    bare = await _describe(hass, ids["flow"], _key(cap_integration_write="deny", cap_diagnostics="deny",
                                                  cap_registry_read="deny"))
    assert "diagnosis" not in bare
    entry_only = (await _describe(hass, ids["flow"], _key(cap_diagnostics="deny", cap_registry_read="deny")))["diagnosis"]
    assert set(entry_only) == {"integration"}
    diagnostics = (await _describe(hass, ids["flow"], _key(cap_integration_write="deny", cap_registry_read="deny")))["diagnosis"]
    assert set(diagnostics) == {"integration", "repairs"}


async def test_an_entry_that_is_gone_is_named_as_gone(hass: HomeAssistant, meter):
    entry, _device, ids = meter
    registry = er.async_get(hass)
    orphan = registry.async_get_or_create("switch", "test_meter", "relay", suggested_object_id="meter_relay")
    hass.states.async_set(orphan.entity_id, "unavailable")
    # The registry keeps the id of an entry removed underneath it until Core cleans up.
    registry.entities[orphan.entity_id] = registry.entities[orphan.entity_id]
    object.__setattr__(registry.entities[orphan.entity_id], "config_entry_id", "gone_entry")
    diagnosis = (await _describe(hass, orphan.entity_id, _key()))["diagnosis"]
    assert diagnosis["notes"] == ["The integration entry that provided it no longer exists."]
    assert "integration" not in diagnosis and entry.entry_id != "gone_entry"
