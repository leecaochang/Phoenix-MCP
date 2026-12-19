"""An offline device weighed by what depends on it.

Each offline device finding names what refers to its entities: enabled automations, scripts, scenes,
groups, dashboards, integration entries, a YAML mention and Assist. The same automation found by the
stored-configuration walk and by Home Assistant's reference graph counts once; a disabled automation
and one the grant may not read do not count. A device nothing uses drops one severity step, unless it
is a safety device; a source that cannot be read leaves the answer "unknown" and the severity as it was.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
import pytest

from custom_components.phoenix_mcp.health import dependents
from custom_components.phoenix_mcp.health.findings import Finding


def _device(hass: HomeAssistant, name: str, *entities: tuple[str, dict]) -> tuple[str, list[str]]:
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", name)}, name=name)
    ids = []
    for domain, attributes in entities:
        row = er.async_get(hass).async_get_or_create(domain, "test", f"{name}-{domain}", device_id=device.id,
                                                     config_entry=entry)
        hass.states.async_set(row.entity_id, "unavailable", attributes)
        ids.append(row.entity_id)
    return device.id, ids


def _offline(device_id: str, severity: str = "high") -> Finding:
    return Finding("devices", "device_offline", severity, "device", device_id, "Device")


def _ctx(hass: HomeAssistant, hidden: frozenset[str] = frozenset()):
    return SimpleNamespace(hass=hass, entities=er.async_get(hass), readable=lambda entity_id: entity_id not in hidden)


@pytest.fixture
def sources():
    """Every reference source at its seam; by default nothing refers to anything and everything is read."""
    refs = {"consumers": [], "unreadable": [], "skipped": [], "hits": set(), "gaps": [], "yaml": set(), "assist": set()}
    patches = [
        patch.object(dependents, "_scan_relationships", side_effect=lambda *_: (refs["consumers"], {}, refs["unreadable"])),
        patch.object(dependents, "_relationship_dashboards", AsyncMock(side_effect=lambda *_: ([], refs["skipped"]))),
        patch.object(dependents, "_relationship_config_entries", return_value=[]),
        patch.object(dependents, "_relationship_graph_hits", AsyncMock(side_effect=lambda *_: (refs["hits"], refs["gaps"], True))),
        patch.object(dependents, "yaml_mentions", side_effect=lambda _dir, wanted: refs["yaml"] & wanted),
        patch.object(dependents, "entity_exposed_to_assist", side_effect=lambda _h, entity_id: entity_id in refs["assist"]),
    ]
    for item in patches:
        item.start()
    yield refs
    for item in patches:
        item.stop()


def _consumer(kind: str, ident: str, *entity_ids: str) -> dict:
    return {"kind": kind, "id": ident, "entities": [{"entity_id": entity_id, "roles": ["action"]} for entity_id in entity_ids]}


async def test_what_uses_a_device_is_counted_once_by_kind(hass: HomeAssistant, sources):
    device_id, (light,) = _device(hass, "lamp", ("light", {}))
    automation = er.async_get(hass).async_get_or_create("automation", "automation", "night", suggested_object_id="night")
    hass.states.async_set(automation.entity_id, "on")
    off = er.async_get(hass).async_get_or_create("automation", "automation", "old", suggested_object_id="old")
    hass.states.async_set(off.entity_id, "off")
    hidden = er.async_get(hass).async_get_or_create("automation", "automation", "secret", suggested_object_id="secret")
    hass.states.async_set(hidden.entity_id, "on")
    sources["consumers"] = [_consumer("automation", "night", light), _consumer("automation", "old", light),
                            _consumer("dashboard", "lovelace", light), _consumer("script", "wake", light)]
    # The graph finds the same automation by its entity, and one the grant may not read.
    sources["hits"] = {("automation", automation.entity_id, light), ("automation", hidden.entity_id, light)}
    sources["assist"] = {light}
    finding = _offline(device_id)
    await dependents.weigh_offline(_ctx(hass, frozenset({hidden.entity_id})), [finding])
    assert finding.evidence["used_by"] == {"automations": 1, "dashboards": 1, "scripts": 1, "assist": True}
    assert finding.severity == "high" and "safety" not in finding.evidence


async def test_a_device_nothing_uses_drops_a_step_unless_it_keeps_people_safe(hass: HomeAssistant, sources):
    spare, _ = _device(hass, "spare", ("sensor", {"device_class": "temperature"}))
    smoke, _ = _device(hass, "smoke", ("binary_sensor", {"device_class": "smoke"}))
    lock, _ = _device(hass, "door", ("lock", {}))
    findings = [_offline(spare), _offline(smoke), _offline(lock, "medium")]
    await dependents.weigh_offline(_ctx(hass), findings)
    assert [(f.severity, f.evidence.get("safety"), f.evidence["used_by"]) for f in findings] == [
        ("medium", None, {}), ("high", True, {}), ("medium", True, {})]
    low = _offline(spare, "medium")
    await dependents.weigh_offline(_ctx(hass), [low])
    assert low.severity == "low"


async def test_a_yaml_mention_is_a_use(hass: HomeAssistant, sources):
    device_id, (sensor,) = _device(hass, "meter", ("sensor", {}))
    sources["yaml"] = {sensor}
    finding = _offline(device_id)
    await dependents.weigh_offline(_ctx(hass), [finding])
    assert finding.evidence["used_by"] == {"yaml": True} and finding.severity == "high"


@pytest.mark.parametrize("gap", ["unreadable", "skipped", "gaps", "yaml"])
async def test_a_source_that_cannot_be_read_leaves_the_answer_unknown(hass: HomeAssistant, sources, gap):
    device_id, _ = _device(hass, "spare", ("sensor", {}))
    if gap == "yaml":
        with patch.object(dependents, "yaml_mentions", return_value=None):
            finding = _offline(device_id)
            await dependents.weigh_offline(_ctx(hass), [finding])
    else:
        sources[gap] = [{"kind": "x"}]
        finding = _offline(device_id)
        await dependents.weigh_offline(_ctx(hass), [finding])
    assert finding.evidence["used_by"] == "unknown" and finding.severity == "high"


async def test_too_many_entities_is_unknown_and_nothing_is_searched(hass: HomeAssistant, sources):
    device_id, _ = _device(hass, "big", ("sensor", {}), ("light", {}))
    finding = _offline(device_id)
    with patch.object(dependents, "MAX_SCOPE", 1):
        await dependents.weigh_offline(_ctx(hass), [finding])
    assert finding.evidence["used_by"] == "unknown"
    dependents._scan_relationships.assert_not_called()
