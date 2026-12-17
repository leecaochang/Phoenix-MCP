"""Radio networks: the Zigbee mesh read without disturbing it, and judged from its map.

Every scan reads Zigbee2MQTT's retained bridge topics and ZHA's own neighbor tables and backup
times, never scanning the mesh itself. A router is a single point of failure only when other
routers lose every path to the coordinator without it; a device is on a weak link only when
every link it has is weak. Zigbee2MQTT keeps no map, so Health offers one approved scan whose
map is kept and judged until it is a month old. The grant may call that scan for its finding's
backend and no other radio tool.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryDisabler
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
import pytest

from custom_components.phoenix_mcp.const import CAP_CONFIRM
from custom_components.phoenix_mcp.health import manager as manager_module, mesh
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.fixes import HEALTH_CAPS, HEALTH_TOOLS, health_call_refusal
from custom_components.phoenix_mcp.health.manager import HealthGrantError, HealthManager
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.radio import RadioError
from tests.runtime_fixtures import load_radio, with_health_reads, THREAD_NETWORK_KEY, thread_router, thread_tlv


def test_a_router_is_a_single_point_only_when_other_routers_hang_on_it():
    nodes = [{"node_id": "coordinator", "type": "coordinator"}] + [
        {"node_id": name, "type": kind} for name, kind in (
            ("hall", "router"), ("shed", "router"), ("kitchen", "router"),
            ("door", "end_device"), ("motion", "end_device"), ("sensor", "end_device"), ("lamp", "end_device"))]
    links = [
        {"source": "coordinator", "target": "hall", "lqi": 200}, {"source": "hall", "target": "shed", "lqi": 120},
        {"source": "shed", "target": "door", "lqi": 90}, {"source": "motion", "target": "shed", "lqi": 90},
        {"source": "coordinator", "target": "kitchen", "lqi": 180}, {"source": "kitchen", "target": "sensor", "lqi": 20},
        # A child of the hall plug alone re-parents when it fails; it is not counted as cut off.
        {"source": "hall", "target": "lamp", "lqi": 150},
    ]
    found = mesh.analyze_map(nodes, links)
    assert found["single_points"] == {"hall": ["shed", "door", "motion"]}
    assert found["weak"] == {"sensor": 20}

    # A second path to the shed (through the kitchen plug) means the hall plug is no longer one.
    found = mesh.analyze_map(nodes, [*links, {"source": "kitchen", "target": "shed", "lqi": 60}])
    assert found["single_points"] == {}
    # A strong link anywhere keeps a device off the weak list; a link with no LQI says nothing.
    found = mesh.analyze_map(nodes, [*links, {"source": "sensor", "target": "hall", "lqi": 140},
                                     {"source": "door", "target": "kitchen"}])
    assert "sensor" not in found["weak"]
    # One router cutting off only one device is not reported.
    small = mesh.analyze_map(nodes[:3], links[:2])
    assert small["single_points"] == {}


def test_a_link_good_one_way_and_poor_the_other_is_lopsided_only_when_both_ends_reported_it():
    """A link reads `target heard source`; one end alone (end devices keep no table) says nothing of the other way."""
    nodes = [{"node_id": "coordinator", "type": "coordinator"}] + [
        {"node_id": name, "type": kind} for name, kind in (("hall", "router"), ("shed", "router"), ("door", "end_device"))]
    both_ways = [{"source": "coordinator", "target": "hall", "lqi": 200}, {"source": "hall", "target": "coordinator", "lqi": 180}]
    # Symmetric: strong both ways.
    assert mesh.analyze_map(nodes, [*both_ways, {"source": "hall", "target": "shed", "lqi": 150},
                                    {"source": "shed", "target": "hall", "lqi": 140}])["lopsided"] == {}
    # Lopsided: the shed hears the hall at 120, the hall hears the shed at 18; its best link passes the weak check.
    found = mesh.analyze_map(nodes, [*both_ways, {"source": "hall", "target": "shed", "lqi": 120},
                                     {"source": "shed", "target": "hall", "lqi": 18}])
    assert found["lopsided"] == {"shed": {"neighbor": "hall", "hears": 120, "heard": 18}}
    assert "shed" not in found["weak"]
    # One-sided: only the shed's own table reported the link.
    assert mesh.analyze_map(nodes, [*both_ways, {"source": "hall", "target": "shed", "lqi": 120}])["lopsided"] == {}
    # A wide gap with both ends strong is no problem; a weak end with a gap under LOPSIDED_GAP is not lopsided.
    for hears, heard in ((170, 70), (30 + mesh.LOPSIDED_GAP - 1, 30)):
        assert mesh.analyze_map(nodes, [*both_ways, {"source": "hall", "target": "shed", "lqi": hears},
                                        {"source": "shed", "target": "hall", "lqi": heard}])["lopsided"] == {}
    # The parent the tables name is judged, though a stronger neighbour exists.
    found = mesh.analyze_map(nodes, [*both_ways, {"source": "coordinator", "target": "shed", "lqi": 230},
                                     {"source": "shed", "target": "coordinator", "lqi": 220},
                                     {"source": "hall", "target": "shed", "lqi": 120, "relationship": "parent"},
                                     {"source": "shed", "target": "hall", "lqi": 18}])
    assert found["lopsided"] == {"shed": {"neighbor": "hall", "hears": 120, "heard": 18}}


_DEVICES = {
    "Hall Plug": ("0x00124b0000000001", "Router"),
    "Shed Plug": ("0x00124b0000000002", "Router"),
    "Kitchen Plug": ("0x00124b0000000003", "Router"),
    "Shed Door": ("0x00124b0000000004", "EndDevice"),
    "Shed Motion": ("0x00124b0000000005", "EndDevice"),
    "Kitchen Sensor": ("0x00124b0000000006", "EndDevice"),
}


def _z2m_home(hass: HomeAssistant) -> dict[str, dr.DeviceEntry]:
    """Zigbee2MQTT devices as MQTT discovery registers them, each with one sensor."""
    entry = MockConfigEntry(domain="mqtt")
    entry.add_to_hass(hass)
    load_radio(hass, "mqtt")
    devices, entities = dr.async_get(hass), er.async_get(hass)
    devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mqtt", "zigbee2mqtt_bridge_0x00124b00ffffffff")},
                                name="Zigbee2MQTT Bridge")
    out = {}
    for name, (ieee, _kind) in _DEVICES.items():
        device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("mqtt", f"zigbee2mqtt_{ieee}")}, name=name)
        row = entities.async_get_or_create("sensor", "mqtt", f"{ieee}_linkquality", device_id=device.id, config_entry=entry)
        hass.states.async_set(row.entity_id, "100")
        out[name] = device
    return out


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()):
    covers: dict[str, Coverage] = {}
    entities, devices = er.async_get(hass), dr.async_get(hass)

    def device_of(entity_id: str):
        row = entities.async_get(entity_id)
        return devices.async_get(row.device_id) if row is not None and row.device_id else None

    return with_health_reads(SimpleNamespace(
        hass=hass, now=utcnow(), device_of=device_of, excluded_integration=lambda domain: False,
        states=lambda: (state for state in hass.states.async_all() if state.entity_id not in prohibited),
        device_name=lambda device: device.name_by_user or device.name,
        cover=lambda name: covers.setdefault(name, Coverage()), covers=covers,
    ))


def _map(home: dict[str, dr.DeviceEntry], days_old: int) -> dict:
    """The map an approved Zigbee2MQTT scan returns, projected to device ids."""
    ids = {name: device.id for name, device in home.items()}
    nodes = [{"node_id": "coordinator", "kind": "coordinator", "type": "coordinator"}] + [
        {"node_id": ids[name], "kind": "device", "device_id": ids[name], "type": "router" if kind == "Router" else "end_device"}
        for name, (_ieee, kind) in _DEVICES.items()]
    pairs = (("coordinator", "Hall Plug", 200), ("Hall Plug", "Shed Plug", 120), ("Shed Plug", "Shed Door", 90),
             ("Shed Plug", "Shed Motion", 90), ("coordinator", "Kitchen Plug", 180), ("Kitchen Plug", "Kitchen Sensor", 20))
    links = [{"source": ids.get(a, a), "target": ids.get(b, b), "lqi": lqi} for a, b, lqi in pairs]
    return {"at": (utcnow() - timedelta(days=days_old)).isoformat(), "nodes": nodes, "links": links}


def _retained(topics: dict):
    async def read(_hass, topic, **_kw):
        if topic not in topics:
            raise RadioError("no data")
        return topics[topic]
    return read


def _topics(**overrides) -> dict:
    devices = [{"ieee_address": ieee, "type": kind, "interview_state": "SUCCESSFUL"} for ieee, kind in _DEVICES.values()]
    devices[4]["interview_state"] = "FAILED"
    topics = {
        "bridge/state": {"state": "online"},
        "bridge/info": {"config": {"availability": {"enabled": False}}},
        "bridge/devices": [{"ieee_address": "0x00124b00ffffffff", "type": "Coordinator"}, *devices],
        "bridge/health": {"process": {"uptime_sec": 2 * 86400}, "devices": {
            _DEVICES["Shed Door"][0]: {"leave_count": 4, "network_address_changes": 1, "messages_per_sec": 0.01},
            _DEVICES["Kitchen Plug"][0]: {"leave_count": 0, "network_address_changes": 0, "messages_per_sec": 2.5},
            _DEVICES["Hall Plug"][0]: {"leave_count": 1, "network_address_changes": 2, "messages_per_sec": 0.9},
        }},
    }
    topics.update(overrides)
    return topics


async def _unsupported(_hass, path, _payload, **_kw):
    raise RadioError(f"Zigbee2MQTT rejected the {path} request: Coordinator check is not supported by this adapter")


async def _scan(hass, topics, maps, prohibited=frozenset(), request=_unsupported, ctx=None):
    with patch.object(mesh.radio_backend, "async_z2m_retained", _retained(topics)), \
         patch.object(mesh.radio_backend, "async_z2m_request", request):
        return await mesh.mesh(ctx or _ctx(hass, prohibited), maps)


async def test_zigbee2mqtt_is_read_from_its_retained_topics_and_its_kept_map(hass: HomeAssistant):
    home = _z2m_home(hass)
    found = await _scan(hass, _topics(), {"z2m": _map(home, days_old=2)})
    by = {(f.problem, f.name) for f in found}
    assert by == {
        ("zigbee_availability_off", "Zigbee2MQTT"), ("zigbee_interview_failed", "Shed Motion"),
        ("zigbee_rejoins", "Shed Door"), ("zigbee_chatty", "Kitchen Plug"),
        ("zigbee_single_point", "Hall Plug"), ("zigbee_weak_link", "Kitchen Sensor"),
    }
    hall = next(f for f in found if f.problem == "zigbee_single_point")
    assert hall.severity == "medium" and hall.params == {"count": 3}
    assert hall.evidence["cut_off"] == hall.affects and sorted(hall.affects) == ["Shed Door", "Shed Motion", "Shed Plug"]
    from homeassistant.helpers import device_registry as dr
    registry = dr.async_get(hass)
    assert [registry.async_get(device_id).name for device_id in hall.affects_ids] == hall.affects
    door = next(f for f in found if f.problem == "zigbee_rejoins")
    assert door.params == {"leaves": 4, "rejoins": 1, "days": 2.0}
    chatty = next(f for f in found if f.problem == "zigbee_chatty")
    assert chatty.params == {"per_minute": 150}
    off = next(f for f in found if f.problem == "zigbee_availability_off")
    assert off.fix == {"kind": "zigbee_availability", "tool": "enable_zigbee_availability", "target": "z2m"}
    assert all(f.fix is None for f in found if f is not off)


def _missing(*ieees):
    async def answer(_hass, path, _payload, *, timeout):
        assert path == "coordinator_check" and timeout == mesh.COORDINATOR_CHECK_SECONDS
        return {"missing_routers": [{"ieee_address": ieee, "friendly_name": f"Router {ieee[-2:]}"} for ieee in ieees]}
    return answer


async def test_routers_the_coordinator_lost_are_named_when_readable_and_counted_when_not(hass: HomeAssistant):
    home = _z2m_home(hass)
    shed = er.async_get(hass).async_get_entity_id("sensor", "mqtt", _DEVICES["Shed Plug"][0] + "_linkquality")
    lost = ("zigbee_router_lost", "zigbee_routers_lost_unnamed")
    # None missing: checked, nothing found.
    ctx = _ctx(hass)
    found = await _scan(hass, _topics(), {"z2m": _map(home, 2)}, request=_missing(), ctx=ctx)
    assert not [f for f in found if f.problem in lost] and ctx.covers["radio"].not_checked == 0
    # Missing: Kitchen Plug is read and named; Shed Plug is hidden and an unknown router is no device here, so both are counted.
    ctx = _ctx(hass, frozenset({shed}))
    found = await _scan(hass, _topics(), {"z2m": _map(home, 2)}, request=_missing(
        _DEVICES["Kitchen Plug"][0], _DEVICES["Shed Plug"][0], "0x00124b00000000ff"), ctx=ctx)
    named = [f for f in found if f.problem == "zigbee_router_lost"]
    assert [(f.name, f.severity, f.manual) for f in named] == [("Kitchen Plug", "medium", "zigbee_repair_router")]
    counted = [f for f in found if f.problem == "zigbee_routers_lost_unnamed"]
    assert [(f.params, f.name) for f in counted] == [({"count": 2}, "Zigbee2MQTT")]
    assert "Shed Plug" not in json.dumps([f.to_dict() for f in found if f.problem in lost])


@pytest.mark.parametrize("failure", [RadioError("Coordinator check is not supported by this adapter"), TimeoutError()])
async def test_an_adapter_that_cannot_answer_is_not_checked_never_healthy(hass: HomeAssistant, failure):
    home = _z2m_home(hass)

    async def fails(*_args, **_kw):
        raise failure

    ctx = _ctx(hass)
    found = await _scan(hass, _topics(), {"z2m": _map(home, 2)}, request=fails, ctx=ctx)
    assert not [f for f in found if f.problem.startswith("zigbee_router") or f.problem.startswith("zigbee_routers")]
    assert ctx.covers["radio"].not_checked == 1


async def test_a_lopsided_link_in_the_kept_map_names_the_device_and_both_directions(hass: HomeAssistant):
    home = _z2m_home(hass)
    kept = _map(home, 2)
    ids = {name: device.id for name, device in home.items()}
    kept["links"].append({"source": ids["Shed Plug"], "target": ids["Hall Plug"], "lqi": 18})
    found = await _scan(hass, _topics(), {"z2m": kept})
    [link] = [f for f in found if f.problem == "zigbee_lopsided_link"]
    assert (link.name, link.severity, link.params) == ("Shed Plug", "low", {"hears": 120, "heard": 18})
    assert {key: link.evidence[key] for key in ("neighbor", "hears_lqi", "heard_lqi")} == {"neighbor": "Hall Plug", "hears_lqi": 120, "heard_lqi": 18}


async def test_a_mesh_with_no_kept_map_or_an_old_one_asks_for_one_approved_scan(hass: HomeAssistant):
    home = _z2m_home(hass)
    for maps, days in (({}, None), ({"z2m": _map(home, days_old=40)}, 40)):
        found = await _scan(hass, _topics(), maps)
        unmapped = [f for f in found if f.problem == "zigbee_mesh_unmapped"]
        assert [(f.fix, f.params) for f in unmapped] == [
            ({"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}, {"days": days})]
        assert not [f for f in found if f.problem in ("zigbee_single_point", "zigbee_weak_link")]


async def test_an_offline_bridge_is_one_finding_and_its_stale_topics_are_not_judged(hass: HomeAssistant):
    home = _z2m_home(hass)
    found = await _scan(hass, _topics(**{"bridge/state": {"state": "offline"}}), {"z2m": _map(home, 2)})
    assert [(f.problem, f.severity, f.manual) for f in found] == [("zigbee_bridge_offline", "high", "check_zigbee2mqtt")]
    # Zigbee2MQTT 1.x published a bare word.
    found = await _scan(hass, _topics(**{"bridge/state": "online", "bridge/info": {"config": {"availability": True}}}),
                        {"z2m": _map(home, 2)})
    assert "zigbee_availability_off" not in {f.problem for f in found}


async def test_hidden_devices_are_never_named_but_still_count_in_the_map(hass: HomeAssistant):
    home = _z2m_home(hass)
    entity = er.async_get(hass).async_get_entity_id
    sensor = entity("sensor", "mqtt", _DEVICES["Kitchen Sensor"][0] + "_linkquality")
    shed = entity("sensor", "mqtt", _DEVICES["Shed Plug"][0] + "_linkquality")
    found = await _scan(hass, _topics(), {"z2m": _map(home, 2)}, prohibited=frozenset({sensor, shed}))
    assert "zigbee_weak_link" not in {f.problem for f in found}
    hall = next(f for f in found if f.problem == "zigbee_single_point")
    assert sorted(hall.affects) == ["Shed Door", "Shed Motion"] and hall.params == {"count": 3}


async def test_end_devices_with_no_router_and_a_home_with_no_zigbee(hass: HomeAssistant):
    _z2m_home(hass)
    lonely = [{"ieee_address": f"0x00124b00000001{index:02x}", "type": "EndDevice"} for index in range(10)]
    found = await _scan(hass, _topics(**{"bridge/devices": lonely, "bridge/health": None}), {})
    assert [(f.problem, f.params) for f in found if f.problem == "zigbee_no_routers"] == [("zigbee_no_routers", {"count": 10})]

    # A disabled entry leaves its component loaded until Home Assistant restarts.
    entry = hass.config_entries.async_entries("mqtt")[0]
    await hass.config_entries.async_set_disabled_by(entry.entry_id, ConfigEntryDisabler.USER)
    assert "mqtt" in hass.config.components
    ctx = _ctx(hass)
    assert await mesh.mesh(ctx, {}) == []
    assert ctx.covers["radio"].status == "skipped" and ctx.covers["radio"].reason == "no_radio"


async def test_zha_is_judged_from_its_own_neighbor_tables_and_backup_times(hass: HomeAssistant):
    entry = MockConfigEntry(domain="zha")
    entry.add_to_hass(hass)
    load_radio(hass, "zha")
    devices, entities = dr.async_get(hass), er.async_get(hass)
    ieees = {"Hall Plug": "00:12:4b:00:00:00:00:01", "Shed Plug": "00:12:4b:00:00:00:00:02",
             "Shed Door": "00:12:4b:00:00:00:00:04", "Shed Motion": "00:12:4b:00:00:00:00:05"}
    for name, ieee in ieees.items():
        device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("zha", ieee)}, name=name)
        row = entities.async_get_or_create("sensor", "zha", ieee, device_id=device.id, config_entry=entry)
        hass.states.async_set(row.entity_id, "1")
    raw = {"nodes": [{"ieeeAddr": "00:12:4b:00:00:00:00:00", "type": "Coordinator"},
                     {"ieeeAddr": ieees["Hall Plug"], "type": "Router"}, {"ieeeAddr": ieees["Shed Plug"], "type": "Router"},
                     {"ieeeAddr": ieees["Shed Door"], "type": "EndDevice"}, {"ieeeAddr": ieees["Shed Motion"], "type": "EndDevice"}],
           "links": [{"source": {"ieeeAddr": a}, "target": {"ieeeAddr": b}, "lqi": lqi} for a, b, lqi in (
               ("00:12:4b:00:00:00:00:00", ieees["Hall Plug"], 200), (ieees["Hall Plug"], ieees["Shed Plug"], 130),
               (ieees["Shed Plug"], ieees["Shed Door"], 90), (ieees["Shed Plug"], ieees["Shed Motion"], 30))]}
    ctx = _ctx(hass)
    with patch.object(mesh.radio_backend, "zha_cached_topology", return_value=raw), \
         patch.object(mesh.radio_backend, "zha_backup_times", return_value=[ctx.now - timedelta(days=45)]):
        found = await mesh.mesh(ctx, {})
    assert {(f.problem, f.name) for f in found} == {
        ("zigbee_single_point", "Hall Plug"), ("zigbee_weak_link", "Shed Motion"), ("zigbee_backup_old", "ZHA")}
    assert next(f for f in found if f.problem == "zigbee_backup_old").params == {"days": 45}

    # No neighbor tables yet and no kept map: ask for one scan; no backups at all is said too.
    with patch.object(mesh.radio_backend, "zha_cached_topology", return_value={"nodes": [], "links": []}), \
         patch.object(mesh.radio_backend, "zha_backup_times", return_value=[]):
        found = await mesh.mesh(_ctx(hass), {})
    assert {f.problem for f in found} == {"zigbee_mesh_unmapped", "zigbee_backup_none"}


def test_the_grant_may_map_the_mesh_its_finding_names_and_touch_no_other_radio_tool():
    assert HEALTH_CAPS["cap_radio_write"] == CAP_CONFIRM
    assert "scan_radio_network" in HEALTH_TOOLS
    for tool in ("permit_zigbee_join", "remove_zigbee_device",
                 "set_zigbee_device_options", "set_zigbee_device_property", "set_zigbee_binding"):
        assert tool not in HEALTH_TOOLS, tool
    # A Health tool for Z-Wave findings only: without a finding's binding, the grant may not call it.
    assert health_call_refusal(build_scope([], frozenset(), object()), "reinterview_radio_device", {"device_id": "d"})
    scope = build_scope([{"ref": "hf_map", "name": "Zigbee2MQTT",
                          "fix": {"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}}], frozenset(), object())
    assert health_call_refusal(scope, "scan_radio_network", {"network": "zigbee", "backend": "z2m"}) is None
    for refused in ({"network": "zigbee", "backend": "zha"}, {"network": "zigbee"}, {"network": "matter"}, {"backend": "z2m"}):
        assert health_call_refusal(scope, "scan_radio_network", refused), refused
    assert scope.write_entities == scope.write_devices == scope.write_entries == frozenset()


async def test_a_map_is_kept_only_from_an_approved_scan_that_returned_one():
    store = HealthStore()
    record = SimpleNamespace(id="ap_1")
    topology = {"success": True, "backend": "z2m", "partial": False,
                "nodes": [{"node_id": "coordinator", "type": "coordinator"}], "links": []}

    def approval(result):
        return patch.object(manager_module, "get_approval", return_value=SimpleNamespace(result=result))

    owner = SimpleNamespace(data=SimpleNamespace(store=object()), store=store)
    for result in (None, {"tool_result": {"isError": True, "content": [{"type": "text", "text": "no"}]}},
                   {"tool_result": {"content": [{"type": "text", "text": json.dumps({**topology, "backend": "zha"})}]}}):
        with approval(result):
            await HealthManager._keep_mesh_map(owner, record, "z2m")
        assert store.mesh_maps == {}
    with approval({"tool_result": {"content": [{"type": "text", "text": json.dumps(topology)}]}}):
        await HealthManager._keep_mesh_map(owner, record, "z2m")
    assert store.mesh_maps["z2m"]["nodes"] == topology["nodes"] and store.mesh_maps["z2m"]["at"]

    saved = store._payload()
    again = HealthStore(SimpleNamespace(async_load=AsyncMock(return_value=saved)))
    await again.async_load()
    assert again.mesh_maps == store.mesh_maps
    await store.async_wipe()
    assert store.mesh_maps == {}


# An approval store with nothing waiting, so every fix is queued afresh.
_NO_APPROVALS = SimpleNamespace(get_pending_approvals=lambda: [])


async def test_the_panel_queues_only_a_fix_with_nothing_to_choose():
    store = HealthStore()
    store.scans = [{"findings": [
        {"ref": "hf_map", "fix": {"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}},
        {"ref": "hf_room", "fix": {"kind": "device_area", "tool": "set_device", "target": "dev1"}},
        {"ref": "hf_hidden", "agent_hidden": True, "fix": {"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}},
    ]}]
    grant = object()
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=_NO_APPROVALS), _refuse_when_stopped=lambda: None, _queue_locks={},
                            grant_for=lambda user: grant if user == "admin" else None)
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:scan_radio_network:appr_1", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_map") == ("pending_approval", "appr_1")
        params = dispatch.call_args.args[2]
        assert params == {"name": "scan_radio_network", "arguments": {"network": "zigbee", "backend": "z2m"}}
        assert dispatch.call_args.args[3] is grant
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_room") is None
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_hidden") is None
        assert dispatch.await_count == 1
        with pytest.raises(HealthGrantError):
            await HealthManager.async_queue_fix(owner, "someone", "hf_map")


async def test_offline_reporting_is_turned_on_from_the_panel_and_only_for_its_finding():
    off = {"ref": "hf_off", "fix": {"kind": "zigbee_availability", "tool": "enable_zigbee_availability", "target": "z2m"}}
    store = HealthStore()
    store.scans = [{"findings": [off]}]
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=_NO_APPROVALS), grant_for=lambda user: object(),
                            _refuse_when_stopped=lambda: None, _queue_locks={})
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:enable_zigbee_availability:appr_2", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_off") == ("pending_approval", "appr_2")
    assert dispatch.call_args.args[2] == {"name": "enable_zigbee_availability", "arguments": {}}
    assert health_call_refusal(build_scope([off], frozenset(), object()), "enable_zigbee_availability", {}) is None
    assert health_call_refusal(build_scope([], frozenset(), object()), "enable_zigbee_availability", {})


@pytest.mark.parametrize(("queued", "found"), [(120, True), (50, True), (49, False), (None, False)])
async def test_a_backlog_for_the_mqtt_broker_is_one_finding(hass: HomeAssistant, queued, found):
    _z2m_home(hass)
    health = json.loads(json.dumps(_topics()["bridge/health"]))
    if queued is not None:
        health["mqtt"] = {"connected": True, "queued": queued, "published": 900, "received": 40}
    result = await _scan(hass, _topics(**{"bridge/health": health}), {})
    backlog = [(f.params, f.manual) for f in result if f.problem == "zigbee_mqtt_backlog"]
    assert backlog == ([({"count": queued}, "check_mqtt_broker")] if found else [])


async def test_a_scan_that_times_out_keeps_catching_its_map_with_no_gap(hass: HomeAssistant):
    """The catcher listens from before the request until long after its timeout, so a large mesh's
    map Zigbee2MQTT finishes late is kept; one from before the scan is not handed over."""
    from custom_components.phoenix_mcp import radio

    handlers, unsubscribed = [], []

    async def subscribe(_hass, topic, handler):
        assert topic == "zigbee2mqtt/bridge/response/networkmap"
        handlers.append(handler)
        return lambda: unsubscribed.append(handler)

    def deliver(value: dict) -> None:
        handlers[0](SimpleNamespace(payload=json.dumps(
            {"status": "ok", "data": {"type": "raw", "routes": False, "value": value}})))

    value = {"nodes": [{"ieeeAddr": "0x1", "type": "Coordinator"}], "links": []}
    before = utcnow()
    with patch.object(radio, "_mqtt_subscribe", subscribe), \
         patch.object(radio, "async_z2m_request", AsyncMock(side_effect=TimeoutError)):
        with pytest.raises(TimeoutError):
            await radio.async_scan_z2m_topology(hass)
    # Still listening: the unsubscribe waits for the late window, not the scan's timeout.
    async_fire_time_changed(hass, utcnow() + timedelta(seconds=radio.ZIGBEE_TOPOLOGY_LATE_SECONDS - 1))
    assert unsubscribed == []

    waiting = hass.async_create_task(radio.async_z2m_late_networkmap(hass, 5, before))
    await asyncio.sleep(0)
    handlers[0](SimpleNamespace(payload=json.dumps({"status": "error", "error": "busy"})))
    deliver(value)
    assert await waiting == value
    assert await radio.async_z2m_late_networkmap(hass, 0.01, before) == value
    # A map older than the scan that asks is not this scan's.
    assert await radio.async_z2m_late_networkmap(hass, 0.01, utcnow() + timedelta(seconds=5)) is None
    async_fire_time_changed(hass, utcnow() + timedelta(seconds=radio.ZIGBEE_TOPOLOGY_LATE_SECONDS + 1))
    assert unsubscribed == [handlers[0]]

    handlers.clear()
    unsubscribed.clear()
    with patch.object(radio, "_mqtt_subscribe", subscribe), \
         patch.object(radio, "async_z2m_request", AsyncMock(return_value={"type": "raw", "routes": False, "value": value})):
        assert await radio.async_scan_z2m_topology(hass) == value
    assert unsubscribed == [handlers[0]]


async def test_after_a_timed_out_approval_health_keeps_the_map_that_arrives_later():
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey

    store = HealthStore()
    store.scans = [{"findings": [{"ref": "hf_map", "section": "radio",
                                  "fix": {"kind": "zigbee_map", "tool": "scan_radio_network", "target": "z2m"}}]}]
    grant = HealthGrantKey.__new__(HealthGrantKey)
    grant.created_by = "admin"
    checked = []
    owner = SimpleNamespace(
        store=store, hass=object(), restart_pending=False,
        data=SimpleNamespace(store=SimpleNamespace(get_access_key_by_id=lambda *_a, **_kw: grant)),
        async_apply_deferred=AsyncMock(), _keep_mesh_map=AsyncMock(return_value=False),
        async_check_many=AsyncMock(side_effect=lambda refs, _user: checked.extend(refs)),
        _needs_restart=lambda finding: False,
    )
    record = SimpleNamespace(id="ap_1", tool_name="scan_radio_network", access_key_id="health_x",
                             args={manager_module.HEALTH_FINDING_ARG: ["hf_map"]})
    late = {"nodes": [{"node_id": "coordinator", "type": "coordinator"}], "links": [], "partial": False}
    with patch.object(manager_module, "late_mesh_map", AsyncMock(return_value=late)) as listen, \
         patch.object(manager_module.asyncio, "sleep", AsyncMock()):
        await HealthManager._after_fix(owner, record)
    listen.assert_awaited_once()
    assert store.mesh_maps["z2m"]["nodes"] == late["nodes"] and checked == ["hf_map"]

    # Nothing arrives: no map is made up, and the finding is not re-checked as fixed.
    store.mesh_maps, checked[:] = {}, []
    with patch.object(manager_module, "late_mesh_map", AsyncMock(return_value=None)), \
         patch.object(manager_module.asyncio, "sleep", AsyncMock()):
        await HealthManager._after_fix(owner, record)
    assert store.mesh_maps == {} and checked == []


async def test_a_mesh_scan_never_starts_without_time_for_its_whole_wait():
    """An approved scan may wait its whole timeout; with less Health access left it is cancelled, not run."""
    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    from custom_components.phoenix_mcp.admin import approvals as admin_approvals
    from custom_components.phoenix_mcp.approvals import REASON_HEALTH_GRANT_ENDING
    from custom_components.phoenix_mcp.const import (
        HEALTH_EXECUTION_MARGINS, HEALTH_GRANT_EXECUTION_MARGIN_SECONDS, ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS,
    )

    assert HEALTH_EXECUTION_MARGINS["scan_radio_network"] >= ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS
    key = HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(), created_by="admin",
                         expires_at=utcnow() + timedelta(minutes=4))
    record = SimpleNamespace(tool_name="scan_radio_network")
    attempt = SimpleNamespace(data=SimpleNamespace(store=object()), approval_id="ap_1", user=SimpleNamespace(id="admin"),
                              record=record, recovery_request=False, rid="r1")
    closed = AsyncMock(return_value=record)
    with patch.object(admin_approvals, "async_update_approval_status", closed):
        result = await admin_approvals._close_without_authority(attempt, key)
    assert result is not None and closed.await_args.kwargs["closure_reason"] == REASON_HEALTH_GRANT_ENDING


# Thread ----------------------------------------------------------------------------------------

async def _thread_home(hass: HomeAssistant, *names_xpans: tuple[str, str], preferred: int | None = 0):
    from homeassistant.components.thread import dataset_store

    hass.config.components.update({"thread", "zeroconf"})
    store = await dataset_store.async_get_store(hass)
    ids = []
    for name, xpan in names_xpans:
        await dataset_store.async_add_dataset(hass, "test", thread_tlv(name, xpan))
        ids.append(next(entry.id for entry in store.datasets.values() if entry.extended_pan_id == xpan))
    if preferred is not None and ids:
        store.preferred_dataset = ids[preferred]


async def _thread_scan(hass: HomeAssistant, routers: list, *, maps: dict | None = None):
    ctx = _ctx(hass)
    with (
        patch("homeassistant.components.thread.discovery.async_read_zeroconf_cache", return_value=routers),  # Core cannot: no border router answers mDNS in the test process
        patch("homeassistant.components.zeroconf.async_get_async_instance", AsyncMock()),  # Core cannot: zeroconf opens host network sockets
    ):
        found = await mesh.mesh(ctx, maps or {})
    return ctx, found


async def test_thread_networks_are_read_without_their_network_key(hass: HomeAssistant):
    await _thread_home(hass, ("MyHome", "0123456789abcdef"), ("Guest", "1111222233334444"), preferred=0)
    rows = await mesh.radio_backend.async_thread_datasets(hass)
    assert sorted((row["network_name"], row["extended_pan_id"], row["channel"], row["preferred"]) for row in rows) == [
        ("Guest", "1111222233334444", 15, False), ("MyHome", "0123456789abcdef", 15, True)]
    assert THREAD_NETWORK_KEY not in json.dumps(rows) and not any("tlv" in row for row in rows)


async def test_border_routers_come_from_the_mdns_cache_once_each(hass: HomeAssistant):
    hass.config.components.update({"thread", "zeroconf"})
    tv = thread_router("Apple TV", "0123456789ABCDEF", "A1B2C3D4E5F60708")
    with (
        patch("homeassistant.components.thread.discovery.async_read_zeroconf_cache", return_value=[tv, tv]) as read,  # Core cannot: no border router answers mDNS in the test process
        patch("homeassistant.components.zeroconf.async_get_async_instance", AsyncMock()),  # Core cannot: zeroconf opens host network sockets
    ):
        routers = await mesh.radio_backend.async_thread_border_routers(hass)
    assert read.call_count == 1
    assert routers == [{"extended_address": "a1b2c3d4e5f60708", "extended_pan_id": "0123456789abcdef", "network_name": "MyHome",
                        "name": "Apple TV", "vendor": "Apple", "unconfigured": False}]


async def test_a_healthy_thread_network_has_no_findings_and_counts_as_checked(hass: HomeAssistant):
    await _thread_home(hass, ("MyHome", "0123456789abcdef"))
    ctx, found = await _thread_scan(hass, [thread_router("Apple TV", "0123456789abcdef", "01"),
                                           thread_router("Kitchen HomePod", "0123456789abcdef", "02")])
    assert found == [] and ctx.covers["radio"].checked == 3 and ctx.covers["radio"].status != "skipped"


async def test_one_border_router_another_network_and_an_unconfiguredthread_router(hass: HomeAssistant):
    await _thread_home(hass, ("MyHome", "0123456789abcdef"))
    _ctx_, found = await _thread_scan(hass, [
        thread_router("Apple TV", "0123456789abcdef", "01"), thread_router("Nest Hub", "9999888877776666", "02", vendor="Google"),
        thread_router("Home Assistant Yellow", "", "03", vendor="HomeAssistant", unconfigured=True)])
    by = {f.problem: f for f in found}
    assert set(by) == {"thread_single_router", "thread_networks_split", "thread_router_unconfigured"}
    assert by["thread_single_router"].params == {"network": "MyHome"} and by["thread_single_router"].severity == "low"
    assert by["thread_single_router"].evidence == {"border_routers": ["Apple TV"]}
    assert by["thread_networks_split"].params == {"count": 2}
    assert by["thread_networks_split"].evidence["thread_networks"] == ["MyHome: Apple TV", "MyHome: Nest Hub (Google)"]
    assert by["thread_router_unconfigured"].name == "Home Assistant Yellow (HomeAssistant)"
    assert all(f.manual and f.fix is None for f in found)


async def test_an_unheard_preferred_network_weighs_less_when_mdns_hears_nothing(hass: HomeAssistant):
    await _thread_home(hass, ("MyHome", "0123456789abcdef"))
    for routers, severity in (([thread_router("Nest Hub", "9999888877776666", "02")], "medium"), ([], "low")):
        _ctx_, found = await _thread_scan(hass, routers)
        unseen = [f for f in found if f.problem == "thread_preferred_unseen"]
        assert [(f.severity, f.params, f.evidence) for f in unseen] == [
            (severity, {"network": "MyHome"}, {"channel": 15})], routers


async def test_no_preferred_network_and_no_credentials_with_matter(hass: HomeAssistant):
    await _thread_home(hass, ("MyHome", "0123456789abcdef"), preferred=None)
    _ctx_, found = await _thread_scan(hass, [])
    assert [(f.problem, f.severity, f.evidence) for f in found] == [
        ("thread_no_preferred", "medium", {"thread_networks": ["MyHome"]})]

    # A fresh home: Matter set up, Apple border routers heard, nothing shared with Home Assistant.
    from homeassistant.components.thread import dataset_store

    (await dataset_store.async_get_store(hass)).datasets.clear()
    MockConfigEntry(domain="matter").add_to_hass(hass)
    _ctx_, found = await _thread_scan(hass, [thread_router("Apple TV", "0123456789abcdef", "01")])
    assert [(f.problem, f.evidence) for f in found] == [
        ("thread_no_credentials", {"thread_networks": ["MyHome: Apple TV"]})]


async def test_thread_is_not_judged_without_credentials_or_matter_or_when_excluded(hass: HomeAssistant):
    await _thread_home(hass)
    ctx, found = await _thread_scan(hass, [thread_router("Apple TV", "0123456789abcdef", "01")])
    assert found == [] and ctx.covers["radio"].reason == "no_radio"

    await _thread_home(hass, ("MyHome", "0123456789abcdef"))
    ctx = _ctx(hass)
    ctx.excluded_integration = lambda domain: domain == "thread"
    assert await mesh.mesh(ctx, {}) == [] and ctx.covers["radio"].reason == "no_radio"


@pytest.mark.parametrize("gone", ["bridge/info", "bridge/devices", "bridge/health"])
async def test_a_topic_that_cannot_be_read_is_not_checked_never_healthy(hass: HomeAssistant, gone):
    home, topics, ctx = _z2m_home(hass), _topics(), _ctx(hass)
    del topics[gone]
    await _scan(hass, topics, {"z2m": _map(home, 2)}, ctx=ctx, request=_missing())
    assert ctx.covers["radio"].not_checked == 1 and not ctx.read_everything("radio")


async def test_an_unreadable_bridge_state_is_not_an_offline_bridge(hass: HomeAssistant):
    home, topics, ctx = _z2m_home(hass), _topics(), _ctx(hass)
    del topics["bridge/state"]
    assert await _scan(hass, topics, {"z2m": _map(home, 2)}, ctx=ctx) == []
    assert ctx.covers["radio"].not_checked == 1 and not ctx.read_everything("radio")
