"""Radio networks: the Zigbee mesh and Thread, read without disturbing either, and judged.

Every scan reads what costs the mesh nothing. From Zigbee2MQTT: whether the bridge is online,
whether it reports offline devices at all (its availability setting), which devices it could
not finish setting up, how often each device left and rejoined since Zigbee2MQTT started, and
which devices flood the mesh with messages. From ZHA: its own last neighbor scan and when it
last backed up the coordinator. Either way, a mesh with many end devices and no routers.

The mesh map says which routers others depend on and how strong each link is. ZHA usually keeps one;
Zigbee2MQTT does not, and mapping it slows the mesh for a few minutes, so Health asks:
a "not mapped" finding whose fix is one approved topology scan. The map that scan returns is
kept with the Health record and judged on later scans until it is a month old.

Thread is read from what Home Assistant already holds: the networks it has credentials for and
which one it prefers, and the border routers its mDNS cache has heard announce themselves.
Nothing is sent to the network and the network key is never read.

Matter is read from the map the Matter server keeps: routers other devices depend on, devices on
weak links, and devices the server cannot reach while their entities still show a value. No map,
or one a month old, is a finding whose fix is one approved map refresh. Matter devices offline
behind a bridge are already one finding in the Devices section, and a Thread network with no
border router heard is a Thread finding, so neither is repeated here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from datetime import UTC, datetime, timedelta
import logging
from typing import Any

from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from .. import matter_radio, radio_entry, zwave_radio
from .. import radio as radio_backend
from ..const import ZIGBEE2MQTT_MQTT_BACKLOG_MIN, ZIGBEE_TOPOLOGY_LATE_SECONDS, ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS
from ..radio import BACKEND_Z2M, BACKEND_ZHA, RadioError
from ..time_text import parse_datetime
from ..tools.discovery import _accessible_entity_ids
from .context import ScanContext
from .findings import Finding

_LOGGER = logging.getLogger(__name__)

SECTION = "radio"
# A kept map older than this is judged no longer.
MAP_MAX_AGE_DAYS = 30
# A device whose best link is below this LQI (0 to 255) is on a weak link.
WEAK_LQI = 40
# A device's link to its parent (or, with none named, its strongest neighbour) is lopsided when one
# direction is weak (below WEAK_LQI) and the other at least this much stronger. On a real 36-router
# mesh the two directions of a link differed by 30 at the median and 63 at the 90th percentile, often
# with both ends strong; only a weak end makes the gap matter.
LOPSIDED_GAP = 40
# How long Zigbee2MQTT may take to answer coordinator_check, which reads the adapter's own tables.
COORDINATOR_CHECK_SECONDS = 20
# Leaves or address changes since Zigbee2MQTT started before a device counts as unreliable.
REJOIN_MIN = 3
# Messages a second, averaged since Zigbee2MQTT started at least an hour ago, that flood the mesh.
CHATTY_PER_SECOND = 1.0
CHATTY_MIN_UPTIME_SECONDS = 3600
# End devices with no router at all: every one of them hangs on the coordinator.
NO_ROUTER_END_DEVICES = 10
# Devices a router's loss must cut off to be a single point of failure, and to be a High one.
SINGLE_POINT_MIN = 2
SINGLE_POINT_HIGH = 6
# A Z-Wave device dead this long is offered removal from the network; a newer one, a ping first.
ZWAVE_REMOVE_AFTER_DAYS = 14
# How long Health waits for a map Zigbee2MQTT finishes after the approved scan stopped waiting; the
# scan itself catches it for as long (ZIGBEE_TOPOLOGY_LATE_SECONDS).
LATE_MAP_SECONDS = ZIGBEE_TOPOLOGY_LATE_SECONDS
# A ZHA coordinator backup older than this, or none, is a finding.
BACKUP_MAX_DAYS = 30
_NAMES_SHOWN = 10
# How long before the scan's own timeout the approved scan may have started.
_SCAN_START_SLACK_SECONDS = 60
_BRIDGE = "zigbee2mqtt"


# The map ---------------------------------------------------------------------------------------

def analyze_map(nodes: Iterable[Mapping[str, Any]], links: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Single points of failure and weak links in one projected mesh map.

    A router is a single point of failure when, without it, other routers lose every path to the
    coordinator; the end devices that hear only those routers go with them. A device is on a weak
    link when every link it appears in is weaker than ``WEAK_LQI``. Links without an LQI count
    for paths but not for strength.

    A link is directed: ``target`` heard ``source`` at ``lqi``, from the target's own neighbour table.
    A device's link to its parent (else its strongest neighbour) is lopsided when both directions
    were heard, one below ``WEAK_LQI`` and the other at least ``LOPSIDED_GAP`` above it; a link only
    one end reported (end devices keep no table) says nothing about the other direction.
    """
    kinds = {str(node.get("node_id")): str(node.get("type")) for node in nodes if node.get("node_id")}
    relays = {node for node, kind in kinds.items() if kind in ("coordinator", "router")}
    neighbors: dict[str, set[str]] = {node: set() for node in kinds}
    best: dict[str, int] = {}
    # heard[(a, b)]: how well b hears a. parent[node]: the neighbour a table names as its parent.
    heard: dict[tuple[str, str], int] = {}
    parent: dict[str, str] = {}
    for link in links:
        source, target = str(link.get("source")), str(link.get("target"))
        if source not in kinds or target not in kinds or source == target:
            continue
        neighbors[source].add(target)
        neighbors[target].add(source)
        if link.get("relationship") == "parent":
            parent[target] = source
        elif link.get("relationship") == "child":
            parent[source] = target
        lqi = link.get("lqi")
        if isinstance(lqi, int) and not isinstance(lqi, bool):
            heard[(source, target)] = max(heard.get((source, target), -1), lqi)
            for node in (source, target):
                best[node] = max(best.get(node, -1), lqi)

    def reachable(without: str | None) -> set[str]:
        if "coordinator" not in relays or without == "coordinator":
            return set()
        seen, todo = {"coordinator"}, ["coordinator"]
        while todo:
            for other in neighbors[todo.pop()]:
                if other in relays and other != without and other not in seen:
                    seen.add(other)
                    todo.append(other)
        return seen

    whole = reachable(None)
    single_points: dict[str, list[str]] = {}
    for router in sorted(relays & whole - {"coordinator"}):
        lost = whole - reachable(router) - {router}
        if not lost:
            continue
        stranded = sorted(node for node, kind in kinds.items() if kind == "end_device" and neighbors[node]
                          and neighbors[node] & relays <= lost | {router} and neighbors[node] & lost)
        cut = sorted(lost) + stranded
        if len(cut) >= SINGLE_POINT_MIN:
            single_points[router] = cut
    weak = {node: lqi for node, lqi in best.items()
            if kinds.get(node) in ("router", "end_device") and 0 <= lqi < WEAK_LQI}

    def strength(node: str, other: str) -> int:
        return max(heard.get((node, other), -1), heard.get((other, node), -1))

    lopsided: dict[str, dict[str, Any]] = {}
    for node, kind in kinds.items():
        if kind not in ("router", "end_device") or not neighbors[node]:
            continue
        named = parent.get(node)
        partner = named if named is not None and named in neighbors[node] else max(
            sorted(neighbors[node]), key=lambda other: strength(node, other))
        hears, heard_by = heard.get((partner, node)), heard.get((node, partner))
        if hears is None or heard_by is None:
            continue
        low, high = min(hears, heard_by), max(hears, heard_by)
        if low < WEAK_LQI and high - low >= LOPSIDED_GAP:
            lopsided[node] = {"neighbor": partner, "hears": hears, "heard": heard_by}
    return {"single_points": single_points, "weak": weak, "lopsided": lopsided}


async def late_mesh_map(hass: HomeAssistant, key: Any, timeout: float = LATE_MAP_SECONDS) -> dict[str, Any] | None:
    """The map Zigbee2MQTT finishes after an approved scan stopped waiting, projected as the grant sees it.

    Any raw map that arrived since that scan could have started is this mesh as it is now.
    """
    since = utcnow() - timedelta(seconds=ZIGBEE_TOPOLOGY_SCAN_TIMEOUT_SECONDS + _SCAN_START_SLACK_SECONDS)
    try:
        raw = await radio_backend.async_z2m_late_networkmap(hass, timeout, since)
    except RadioError:
        return None
    if raw is None:
        return None
    visible = radio_backend.visible_zigbee_device_map(hass, _accessible_entity_ids(key, hass))
    return radio_backend.project_zigbee_topology(BACKEND_Z2M, raw, visible)


def map_age_days(kept: Mapping[str, Any] | None, now: datetime) -> int | None:
    """Whole days since a kept map was taken, or None when there is no usable one."""
    taken = parse_datetime(str((kept or {}).get("at") or ""))
    return (now - taken).days if taken is not None else None


# Reading the home ------------------------------------------------------------------------------

def _zigbee_devices(ctx: ScanContext) -> dict[tuple[str, str], Any]:
    """Readable, unexcluded Zigbee devices by (backend, IEEE), from the entities the grant reads."""
    found: dict[tuple[str, str], Any] = {}
    for state in ctx.states():
        device = ctx.device_of(state.entity_id)
        if device is None or device.disabled_by is not None:
            continue
        detected = radio_backend.zigbee_backend_for_device(device)
        if detected is not None:
            found[(detected[0], detected[1].lower())] = device
    return found


def _by_id(devices: Mapping[tuple[str, str], Any]) -> dict[str, Any]:
    return {device.id: device for device in devices.values()}


def _device_finding(ctx: ScanContext, device: Any, problem: str, severity: str, **extra: Any) -> Finding:
    return Finding(SECTION, problem, severity, "device", device.id, ctx.device_name(device), **extra)


def _bridge_finding(problem: str, severity: str, manual: str, **extra: Any) -> Finding:
    return Finding(SECTION, problem, severity, "system", _BRIDGE, "Zigbee2MQTT", manual=manual, **extra)


def _map_findings(ctx: ScanContext, devices: Mapping[str, Any], kept: Mapping[str, Any],
                  taken: str | None) -> list[Finding]:
    """Single points of failure and weak links from one map, named by the devices the grant reads."""
    result = analyze_map(kept.get("nodes") or [], kept.get("links") or [])
    when = {"map_taken": taken} if taken else {}
    findings: list[Finding] = []
    for router, cut in result["single_points"].items():
        if (device := devices.get(router)) is None:
            continue
        cut_off = [devices[node] for node in cut if node in devices]
        names = [ctx.device_name(item) for item in cut_off]
        findings.append(_device_finding(
            ctx, device, "zigbee_single_point", "high" if len(cut) >= SINGLE_POINT_HIGH else "medium",
            params={"count": len(cut)}, evidence={"cut_off": names[:_NAMES_SHOWN], **when},
            affects=names, affects_ids=[item.id for item in cut_off], manual="device_visit"))
    kinds = {str(node.get("node_id")): node.get("type") for node in kept.get("nodes") or []}
    for node, lqi in sorted(result["weak"].items()):
        if (device := devices.get(node)) is None:
            continue
        findings.append(_device_finding(
            ctx, device, "zigbee_weak_link", "medium" if kinds.get(node) == "router" else "low",
            params={"lqi": lqi}, evidence={"lqi": lqi, **when}, manual="device_visit"))
    for node, link in sorted(result["lopsided"].items()):
        if (device := devices.get(node)) is None:
            continue
        # The neighbour is readable (the map holds no other) or the coordinator, which has no device here.
        neighbor = "coordinator" if link["neighbor"] == "coordinator" else (
            ctx.device_name(devices[link["neighbor"]]) if link["neighbor"] in devices else None)
        if neighbor is None:
            continue
        findings.append(_device_finding(
            ctx, device, "zigbee_lopsided_link", "low", params={"hears": link["hears"], "heard": link["heard"]},
            evidence={"neighbor": neighbor, "hears_lqi": link["hears"], "heard_lqi": link["heard"], **when,
                      **({"neighbor_id": devices[link["neighbor"]].id} if link["neighbor"] in devices else {})},
            manual="device_visit"))
    return findings


def _unmapped(ctx: ScanContext, backend: str, age: int | None) -> Finding:
    return Finding(SECTION, "zigbee_mesh_unmapped", "low", "system", f"{backend}_mesh",
                   "Zigbee2MQTT" if backend == BACKEND_Z2M else "ZHA",
                   params={"days": age}, evidence={"backend": backend},
                   fix={"kind": "zigbee_map", "tool": "scan_radio_network", "target": backend})


async def _retained(ctx: ScanContext, topic: str) -> Any:
    """One retained bridge topic, or None when it could not be read, which counts as not checked."""
    try:
        return await radio_backend.async_z2m_retained(ctx.hass, topic)
    except RadioError:
        ctx.could_not_check(SECTION)
        return None


async def _z2m(ctx: ScanContext, devices: dict[tuple[str, str], Any], kept: Mapping[str, Any] | None) -> list[Finding]:
    state = await _retained(ctx, "bridge/state")
    if state is None:
        # Nothing says the bridge is offline, and nothing says what its other topics are worth.
        return []
    online = (state.get("state") if isinstance(state, Mapping) else state) == "online"
    if not online:
        # Its retained topics describe the network as it last was; judge none of them.
        return [_bridge_finding("zigbee_bridge_offline", "high", "check_zigbee2mqtt")]
    findings: list[Finding] = []
    info = await _retained(ctx, "bridge/info")
    config = info.get("config") if isinstance(info, Mapping) else None
    if isinstance(config, Mapping) and not radio_backend.z2m_availability_applied(dict(info)):
        findings.append(Finding(SECTION, "zigbee_availability_off", "medium", "system", _BRIDGE, "Zigbee2MQTT",
                                fix={"kind": "zigbee_availability", "tool": "enable_zigbee_availability", "target": "z2m"}))

    entries = await _retained(ctx, "bridge/devices")
    entries = [item for item in entries if isinstance(item, Mapping)] if isinstance(entries, list) else []
    types = [item.get("type") for item in entries]
    if types.count("Router") == 0 and types.count("EndDevice") >= NO_ROUTER_END_DEVICES:
        findings.append(_bridge_finding("zigbee_no_routers", "medium", "device_visit",
                                        params={"count": types.count("EndDevice")}))
    for item in entries:
        device = devices.get((BACKEND_Z2M, str(item.get("ieee_address") or "").lower()))
        if device is None or item.get("type") == "Coordinator" or item.get("interviewing"):
            continue
        state_name = item.get("interview_state")
        failed = state_name == "FAILED" if isinstance(state_name, str) else item.get("interview_completed") is False
        if failed:
            findings.append(_device_finding(ctx, device, "zigbee_interview_failed", "low", manual="device_visit"))

    findings.extend(await _lost_routers(ctx, devices))

    health = await _retained(ctx, "bridge/health")
    mqtt = health.get("mqtt") if isinstance(health, Mapping) else None
    queued = mqtt.get("queued") if isinstance(mqtt, Mapping) else None
    if isinstance(queued, int) and not isinstance(queued, bool) and queued >= ZIGBEE2MQTT_MQTT_BACKLOG_MIN:
        # Zigbee2MQTT sends this report through the same broker connection, so a backlog still
        # there when the report got out is one the broker has been slow to take.
        findings.append(_bridge_finding("zigbee_mqtt_backlog", "medium", "check_mqtt_broker",
                                        params={"count": queued}, evidence={"queued": queued}))
    if isinstance(health, Mapping) and isinstance(health.get("devices"), Mapping):
        uptime = (health.get("process") or {}).get("uptime_sec") if isinstance(health.get("process"), Mapping) else None
        days = round(uptime / 86400, 1) if isinstance(uptime, (int, float)) and uptime > 0 else None
        for ieee, stats in health["devices"].items():
            device = devices.get((BACKEND_Z2M, str(ieee).lower()))
            if device is None or not isinstance(stats, Mapping):
                continue
            leaves, moves = stats.get("leave_count") or 0, stats.get("network_address_changes") or 0
            if isinstance(leaves, int) and isinstance(moves, int) and max(leaves, moves) >= REJOIN_MIN:
                findings.append(_device_finding(
                    ctx, device, "zigbee_rejoins", "medium", params={"leaves": leaves, "rejoins": moves, "days": days},
                    evidence={"leaves": leaves, "rejoins": moves, "since_days": days}, manual="device_visit"))
            rate = stats.get("messages_per_sec")
            if (isinstance(rate, (int, float)) and rate >= CHATTY_PER_SECOND
                    and isinstance(uptime, (int, float)) and uptime >= CHATTY_MIN_UPTIME_SECONDS):
                findings.append(_device_finding(
                    ctx, device, "zigbee_chatty", "medium", params={"per_minute": round(rate * 60)},
                    evidence={"per_minute": round(rate * 60), "since_days": days}, manual="zigbee2mqtt_setting"))

    age = map_age_days(kept, ctx.now)
    if age is None or age > MAP_MAX_AGE_DAYS:
        findings.append(_unmapped(ctx, BACKEND_Z2M, age))
    else:
        findings.extend(_map_findings(ctx, _by_id(devices), kept or {}, str((kept or {}).get("at"))))
    return findings


async def _lost_routers(ctx: ScanContext, devices: dict[tuple[str, str], Any]) -> list[Finding]:
    """Routers Zigbee2MQTT knows that the coordinator's own tables have lost, from one coordinator_check.

    It only reads, so it needs no approval. Adapters that keep no coordinator backup answer with an
    error, and a slow one may not answer: either is a check not made, never a healthy mesh. Routers the
    grant reads are named one by one; the rest are only counted.
    """
    try:
        answer = await radio_backend.async_z2m_request(ctx.hass, "coordinator_check", {}, timeout=COORDINATOR_CHECK_SECONDS)
    except (RadioError, TimeoutError):
        ctx.could_not_check(SECTION)
        return []
    ctx.cover(SECTION).checked += 1
    missing = answer.get("missing_routers")
    missing = [item for item in missing if isinstance(item, Mapping)] if isinstance(missing, list) else []
    findings: list[Finding] = []
    unnamed = 0
    for item in missing:
        device = devices.get((BACKEND_Z2M, str(item.get("ieee_address") or "").lower()))
        if device is None:
            unnamed += 1
            continue
        findings.append(_device_finding(ctx, device, "zigbee_router_lost", "medium", manual="zigbee_repair_router"))
    if unnamed:
        findings.append(_bridge_finding("zigbee_routers_lost_unnamed", "medium", "zigbee_repair_router",
                                        params={"count": unnamed}))
    return findings


def _zha(ctx: ScanContext, devices: dict[tuple[str, str], Any], kept: Mapping[str, Any] | None) -> list[Finding]:
    findings: list[Finding] = []
    visible = {ieee: device.id for (backend, ieee), device in devices.items() if backend == BACKEND_ZHA}
    try:
        cached = radio_backend.project_zigbee_topology(
            BACKEND_ZHA, radio_backend.zha_cached_topology(ctx.hass, set(visible)), visible)
    except RadioError:
        _LOGGER.debug("ZHA neighbor tables could not be read", exc_info=True)
        ctx.could_not_check(SECTION)
        cached = {}
    if cached.get("links"):
        findings.extend(_map_findings(ctx, _by_id(devices), cached, None))
    elif (age := map_age_days(kept, ctx.now)) is not None and age <= MAP_MAX_AGE_DAYS:
        findings.extend(_map_findings(ctx, _by_id(devices), kept or {}, str((kept or {}).get("at"))))
    else:
        findings.append(_unmapped(ctx, BACKEND_ZHA, age))
    kinds = [node.get("type") for node in cached.get("nodes") or []]
    if kinds.count("router") == 0 and kinds.count("end_device") >= NO_ROUTER_END_DEVICES:
        findings.append(Finding(SECTION, "zigbee_no_routers", "medium", "system", "zha", "ZHA",
                                params={"count": kinds.count("end_device")}, manual="device_visit"))
    try:
        times = radio_backend.zha_backup_times(ctx.hass)
    except RadioError:
        ctx.could_not_check(SECTION)
        return findings
    newest = max(times, default=None)
    if newest is None or ctx.now - newest > timedelta(days=BACKUP_MAX_DAYS):
        findings.append(Finding(
            SECTION, "zigbee_backup_old" if newest else "zigbee_backup_none", "medium", "system", "zha_backup",
            "ZHA", params={"days": (ctx.now - newest).days if newest else None},
            evidence={"last_backup": newest.isoformat()} if newest else {}, manual="zha_backup"))
    return findings


# Thread ----------------------------------------------------------------------------------------

def _router_label(router: Mapping[str, Any]) -> str:
    name, vendor = router.get("name") or router.get("extended_address"), router.get("vendor")
    return f"{name} ({vendor})" if vendor and vendor not in str(name) else str(name)


def _network_rows(routers: Iterable[Mapping[str, Any]]) -> dict[str, list[Mapping[str, Any]]]:
    """Configured border routers by the Thread network (extended PAN ID) they announce."""
    networks: dict[str, list[Mapping[str, Any]]] = {}
    for router in routers:
        if not router.get("unconfigured") and router.get("extended_pan_id"):
            networks.setdefault(str(router["extended_pan_id"]), []).append(router)
    return networks


def _network_line(routers: list[Mapping[str, Any]]) -> str:
    name = next((str(router["network_name"]) for router in routers if router.get("network_name")), "?")
    return f"{name}: " + ", ".join(sorted(_router_label(router) for router in routers))


def analyze_thread(datasets: Sequence[Mapping[str, Any]], routers: Sequence[Mapping[str, Any]],
                   *, matter: bool) -> list[Finding]:
    """What Home Assistant's Thread credentials and the border routers it hears say about the home.

    Home Assistant adds Thread devices (Matter over Thread) only on the network it prefers and
    reaches them only through that network's border routers. Without Matter and without any stored
    network, Thread is not Home Assistant's concern and nothing is judged.
    """
    findings: list[Finding] = []
    networks = _network_rows(routers)
    if not datasets:
        if matter and networks:
            findings.append(Finding(
                SECTION, "thread_no_credentials", "medium", "system", "thread", "Thread",
                params={"count": len(networks)},
                evidence={"thread_networks": [_network_line(rows) for rows in networks.values()]},
                manual="thread_credentials"))
        return findings
    preferred = next((row for row in datasets if row.get("preferred")), None)
    if preferred is None:
        findings.append(Finding(
            SECTION, "thread_no_preferred", "medium", "system", "thread", "Thread",
            evidence={"thread_networks": sorted(str(row.get("network_name") or row.get("extended_pan_id"))
                                                for row in datasets)},
            fix={"kind": "thread_preferred", "tool": "set_thread_preferred_network", "target": "thread",
                 "choices": sorted(str(row["extended_pan_id"]) for row in datasets)}))
    else:
        own = networks.get(str(preferred.get("extended_pan_id") or ""), [])
        label = str(preferred.get("network_name") or preferred.get("extended_pan_id"))
        object_id = f"thread_{preferred.get('extended_pan_id')}"
        if not own:
            # mDNS that hears other border routers but none of this network is a fact; hearing
            # none at all may be mDNS itself, so it weighs less.
            findings.append(Finding(
                SECTION, "thread_preferred_unseen", "medium" if routers else "low", "system", object_id, label,
                params={"network": label}, evidence={"channel": preferred.get("channel")} if preferred.get("channel") else {},
                manual="thread_border_router"))
        elif len(own) == 1:
            findings.append(Finding(
                SECTION, "thread_single_router", "low", "system", object_id, label,
                params={"network": label}, evidence={"border_routers": [_router_label(own[0])]},
                manual="thread_add_router"))
    if len(networks) >= 2:
        findings.append(Finding(
            SECTION, "thread_networks_split", "low", "system", "thread_networks", "Thread",
            params={"count": len(networks)},
            evidence={"thread_networks": sorted(_network_line(rows) for rows in networks.values())},
            manual="thread_one_network"))
    for router in routers:
        if router.get("unconfigured"):
            findings.append(Finding(
                SECTION, "thread_router_unconfigured", "low", "system",
                f"thread_router_{router.get('extended_address')}", _router_label(router), manual="thread_settings"))
    return findings


async def thread(ctx: ScanContext) -> list[Finding] | None:
    """Thread findings, or None when Home Assistant has no Thread network to judge."""
    hass = ctx.hass
    if not radio_backend.thread_present(hass) or ctx.excluded_integration("thread"):
        return None
    matter = radio_entry.present(hass, matter_radio.DOMAIN)
    try:
        datasets = await radio_backend.async_thread_datasets(hass)
    except RadioError:
        _LOGGER.debug("Thread networks could not be read", exc_info=True)
        ctx.could_not_check(SECTION)
        return []
    if not datasets and not matter:
        return None
    try:
        routers = await radio_backend.async_thread_border_routers(hass)
    except (RadioError, ImportError):
        # Without mDNS nothing can be said about border routers; judge only the stored networks.
        _LOGGER.debug("Thread border routers could not be read", exc_info=True)
        ctx.could_not_check(SECTION)
        routers = []
    ctx.cover(SECTION).checked += len(datasets) + len(routers)
    return analyze_thread(datasets, routers, matter=matter)


# Matter ----------------------------------------------------------------------------------------

def _matter_devices(ctx: ScanContext) -> dict[str, tuple[Any, bool]]:
    """Readable, unexcluded Matter devices by id, and whether one of their entities shows a value."""
    found: dict[str, tuple[Any, bool]] = {}
    for state in ctx.states():
        device = ctx.device_of(state.entity_id)
        if device is None or device.disabled_by is not None or not matter_radio.is_matter_device(device):
            continue
        showing = found.get(device.id, (device, False))[1] or state.state not in (STATE_UNAVAILABLE, STATE_UNKNOWN)
        found[device.id] = (device, showing)
    return found


def _matter_unmapped(age: int | None) -> Finding:
    return Finding(SECTION, "matter_mesh_unmapped", "low", "system", "matter_mesh", "Matter",
                   params={"days": age}, fix={"kind": "matter_map", "tool": "scan_radio_network", "target": "matter"})


def analyze_matter(ctx: ScanContext, topology: Mapping[str, Any], devices: Mapping[str, tuple[Any, bool]]) -> list[Finding]:
    """Routers others depend on, weak links and unreachable devices, from one Matter map.

    Only devices the grant reads are named; one it cannot read neither appears nor counts.
    """
    nodes = {str(node.get("id")): node for node in topology.get("nodes") or [] if isinstance(node, Mapping)}
    by_node = {node_id: devices[str(node.get("ha_device_id"))][0] for node_id, node in nodes.items()
               if node.get("kind") == "matter" and str(node.get("ha_device_id")) in devices}
    taken = topology.get("collected_at")
    when = {"map_taken": datetime.fromtimestamp(taken, UTC).isoformat()} if isinstance(taken, (int, float)) and taken > 0 else {}
    findings: list[Finding] = []
    for router, cut in matter_radio.analyze(topology).items():
        if (device := by_node.get(router)) is None:
            continue
        cut_off = sorted((by_node[node] for node in cut if node in by_node), key=ctx.device_name)
        names = [ctx.device_name(item) for item in cut_off]
        if len(names) < SINGLE_POINT_MIN:
            continue
        findings.append(_device_finding(
            ctx, device, "matter_single_point", "high" if len(names) >= SINGLE_POINT_HIGH else "medium",
            params={"count": len(names)}, evidence={"cut_off": names[:_NAMES_SHOWN], **when},
            affects=names, affects_ids=[item.id for item in cut_off], manual="device_visit"))
    links: dict[str, list[Mapping[str, Any]]] = {}
    for link in topology.get("connections") or []:
        if isinstance(link, Mapping):
            for end in ("source", "target"):
                links.setdefault(str(link.get(end)), []).append(link)
    for node_id, device in sorted(by_node.items(), key=lambda item: ctx.device_name(item[1])):
        node = nodes[node_id]
        if node.get("available") is False:
            if devices[device.id][1]:
                findings.append(_device_finding(ctx, device, "matter_unreachable", "medium", evidence=dict(when),
                                                manual="device_visit"))
            continue
        own = links.get(node_id, [])
        if own and all(link.get("strength") in matter_radio.WEAK_STRENGTHS for link in own):
            best = max(own, key=lambda link: 0 if link.get("strength") == "none" else 1)
            signal = matter_radio.link_signal(best)
            findings.append(_device_finding(
                ctx, device, "matter_weak_link", "medium" if node.get("role") in ("leader", "router") else "low",
                params={"strength": best.get("strength")},
                evidence={**signal, **when}, manual="device_visit"))
    return findings


async def matter(ctx: ScanContext) -> list[Finding] | None:
    """Matter findings from the map the Matter server keeps, or None when there is nothing to judge."""
    hass = ctx.hass
    if not radio_entry.present(hass, matter_radio.DOMAIN) or ctx.excluded_integration("matter"):
        return None
    devices = _matter_devices(ctx)
    if not devices:
        return None
    try:
        topology = await matter_radio.async_topology(hass)
    except matter_radio.TopologyUnsupported:
        # An older Home Assistant or Matter Server keeps no map; there is nothing more to judge.
        ctx.cover(SECTION).checked += len(devices)
        return []
    except matter_radio.MatterReadError:
        _LOGGER.debug("Matter network map could not be read", exc_info=True)
        ctx.could_not_check(SECTION, len(devices))
        return []
    ctx.cover(SECTION).checked += len(devices)
    taken = topology.get("collected_at")
    mapped = any(isinstance(node, Mapping) and node.get("kind") == "matter" for node in topology.get("nodes") or [])
    if not mapped or not isinstance(taken, (int, float)) or taken <= 0:
        return [_matter_unmapped(None)]
    age = (ctx.now - datetime.fromtimestamp(taken, UTC)).days
    if age > MAP_MAX_AGE_DAYS:
        return [_matter_unmapped(age)]
    return analyze_matter(ctx, topology, devices)


# Z-Wave -----------------------------------------------------------------------------------------

def _zwave_devices(ctx: ScanContext) -> dict[str, Any]:
    """Readable, unexcluded Z-Wave devices by id."""
    found: dict[str, Any] = {}
    for state in ctx.states():
        device = ctx.device_of(state.entity_id)
        if device is not None and device.disabled_by is None and zwave_radio.is_zwave_device(device):
            found[device.id] = device
    return found


def _zwave_fix(kind: str, tool: str, device: Any) -> dict[str, str]:
    return {"kind": kind, "tool": tool, "target": device.id}


def analyze_zwave(ctx: ScanContext, devices: Mapping[str, Any]) -> list[Finding]:
    """Dead devices, repeaters others route through, failing links, unfinished interviews and a
    controller dropping messages, from what Z-Wave JS keeps; only devices the grant reads are named."""
    hass = ctx.hass
    nodes = {device_id: node for device_id in devices
             if (node := _zwave_node(hass, device_id)) is not None and not getattr(node, "is_controller_node", False)}
    findings: list[Finding] = []
    dead = {device_id for device_id, node in nodes.items() if zwave_radio.status(node) == zwave_radio.DEAD}
    behind: dict[str, list[str]] = {}
    for device_id in sorted(dead):
        route = getattr(nodes[device_id].statistics, "lwr", None)
        repeaters = [zwave_radio.device_id_of(hass, repeater) for repeater in getattr(route, "repeaters", None) or []]
        cause = next((repeater for repeater in repeaters if repeater in dead and repeater != device_id), None)
        if cause is not None:
            behind.setdefault(cause, []).append(device_id)
    grouped = {device_id for members in behind.values() for device_id in members}
    for device_id in sorted(dead - grouped, key=lambda item: ctx.device_name(devices[item])):
        device, node = devices[device_id], nodes[device_id]
        last_seen = getattr(node.statistics, "last_seen", None)
        days = (ctx.now - last_seen).days if isinstance(last_seen, datetime) else None
        evidence: dict[str, Any] = {"last_seen": last_seen.isoformat()} if isinstance(last_seen, datetime) else {}
        behind_it = sorted((devices[other] for other in behind.get(device_id, [])), key=ctx.device_name)
        members = [ctx.device_name(item) for item in behind_it]
        member_ids = [item.id for item in behind_it]
        if members:
            evidence["behind_it"] = members
        if days is not None and days >= ZWAVE_REMOVE_AFTER_DAYS:
            findings.append(_device_finding(ctx, device, "zwave_dead_long", "medium", params={"days": days},
                                            evidence=evidence, affects=members, affects_ids=member_ids,
                                            fix=_zwave_fix("zwave_remove_failed", "remove_zwave_failed_node", device)))
        else:
            findings.append(_device_finding(ctx, device, "zwave_dead", "medium", evidence=evidence, affects=members,
                                            affects_ids=member_ids, manual="zwave_ping"))
    for repeater, routed in zwave_radio._repeaters_used(hass, nodes.values()).items():
        if repeater not in devices or repeater in dead:
            continue
        through = sorted((devices[device_id] for device_id in routed if device_id in devices), key=ctx.device_name)
        names = [ctx.device_name(item) for item in through]
        if len(names) >= SINGLE_POINT_MIN:
            findings.append(_device_finding(
                ctx, devices[repeater], "zwave_single_point", "high" if len(names) >= SINGLE_POINT_HIGH else "medium",
                params={"count": len(names)}, evidence={"routed_through_it": names[:_NAMES_SHOWN]}, affects=names,
                affects_ids=[item.id for item in through], manual="device_visit"))
    for device_id, node in sorted(nodes.items(), key=lambda item: ctx.device_name(devices[item[0]])):
        if device_id in dead:
            continue
        device = devices[device_id]
        if (reasons := zwave_radio.failing(node)) is not None:
            findings.append(_device_finding(
                ctx, device, "zwave_weak_link", "medium" if node.is_routing else "low", evidence=reasons,
                fix=_zwave_fix("zwave_routes", "rebuild_zwave_routes", device)))
        if not node.ready and zwave_radio.status(node) in ("alive", "awake"):
            findings.append(_device_finding(
                ctx, device, "zwave_interview_unfinished", "low",
                evidence={"stage": str(getattr(node, "interview_stage", None) or "")},
                fix=_zwave_fix("zwave_reinterview", "reinterview_radio_device", device)))
    controller = zwave_radio.controller_of(nodes.values())
    if controller is not None and (problem := zwave_radio.controller_problem(controller)) is not None:
        findings.append(Finding(SECTION, "zwave_controller_drops", "medium", "system", "zwave_controller",
                                "Z-Wave controller", evidence=problem, manual="zwave_usb"))
    return findings


def _zwave_node(hass: HomeAssistant, device_id: str) -> Any | None:
    try:
        return zwave_radio.node_for_device(hass, device_id)
    except zwave_radio.ZwaveReadError:
        return None


def zwave(ctx: ScanContext) -> list[Finding] | None:
    """Z-Wave findings from what Z-Wave JS keeps, or None when there is nothing to judge; sends nothing."""
    if not radio_entry.present(ctx.hass, zwave_radio.DOMAIN) or ctx.excluded_integration(zwave_radio.DOMAIN):
        return None
    devices = _zwave_devices(ctx)
    if not devices:
        return None
    if not radio_entry.loaded(ctx.hass, zwave_radio.DOMAIN):
        ctx.could_not_check(SECTION, len(devices))
        return []
    ctx.cover(SECTION).checked += len(devices)
    return analyze_zwave(ctx, devices)


async def mesh(ctx: ScanContext, kept_maps: Mapping[str, Any]) -> list[Finding]:
    """Every Zigbee network present, Zigbee2MQTT and ZHA alike, Thread, Matter and Z-Wave; nothing when there is none."""
    present = radio_backend.present_zigbee_backends(ctx.hass)
    thread_findings = await thread(ctx)
    matter_findings = await matter(ctx)
    zwave_findings = zwave(ctx)
    if not present and thread_findings is None and matter_findings is None and zwave_findings is None:
        cover = ctx.cover(SECTION)
        cover.status, cover.reason = "skipped", "no_radio"
        return []
    findings: list[Finding] = [*(thread_findings or []), *(matter_findings or []), *(zwave_findings or [])]
    every = _zigbee_devices(ctx) if present else {}
    for backend in present:
        if ctx.excluded_integration("mqtt" if backend == BACKEND_Z2M else "zha"):
            continue
        devices = {key: device for key, device in every.items() if key[0] == backend}
        if radio_backend.backend_problem(ctx.hass, backend) is not None:
            # An entry that failed to start is the Integrations section's finding; its mesh cannot be judged.
            ctx.could_not_check(SECTION, max(len(devices), 1))
            continue
        ctx.cover(SECTION).checked += len(devices)
        kept = kept_maps.get(backend)
        findings.extend(await _z2m(ctx, devices, kept) if backend == BACKEND_Z2M else _zha(ctx, devices, kept))
    return findings
