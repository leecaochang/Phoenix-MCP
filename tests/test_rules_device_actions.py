"""The guardrails reach whole-device radio and firmware actions.

Each device action runs through its tool and its executor against real global rules, with the
radio or Device Builder seam recording whether anything was sent. The radio tool list comes
from the catalog, so a new radio tool joins every case or fails here. A whole-device action
answers to every entity of the device, children and entities the key cannot write included;
a device with no entity answers to its own rule.
"""

from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import radio as radio_backend
from custom_components.phoenix_mcp import tool_defs
from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY, _TOOL_HANDLERS
from custom_components.phoenix_mcp.tool_common import RULE_DENIED_MESSAGE
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools import radio as radio_tools
from tests.runtime_fixtures import FIRMWARE_FILE as FILE, FIRMWARE_JOB as JOB, FakeBuilder, firmware_dash as _dash
from tests.runtime_fixtures import esphome_device_info, esphome_entry as _esphome_entry, esphome_runtime as _runtime
from tests.runtime_fixtures import load_radio

_RADIO = "custom_components.phoenix_mcp.tools.radio"
_DASHBOARD = "custom_components.phoenix_mcp.tools.esphome._esphome_dashboard"
_COMMAND = "custom_components.phoenix_mcp.tools.esphome.async_builder_command"

_IEEE = "00:11:22:33:44:55:66:77"

# Radio tools that act on no device; the structural scan in test_rules_structure.py lists why.
_NO_DEVICE = {"permit_zigbee_join", "scan_radio_network", "enable_zigbee_availability",
              "set_thread_preferred_network", *EDITION.rule_exempt_tools}


def _catalog_radio_tools() -> tuple[str, ...]:
    """The mutating tools the radio module serves that act on a device, as the catalog lists them."""
    names = {
        tool_defs._NATIVE_TOOL_PUBLIC_TO_INTERNAL.get(public, public)
        for public, hints in tool_defs._TOOL_ANNOTATIONS.items() if not hints.get("readOnlyHint")
    }
    return tuple(sorted(
        name for name in names
        if name not in _NO_DEVICE and _TOOL_HANDLERS[name][0].__module__ == radio_tools.__name__
    ))


RADIO_TOOLS = _catalog_radio_tools()


def _access_key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="device-actions", access_key_hash="x", created_at=utcnow(), created_by="t",
        permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
        **{"cap_radio_write": "allow", "cap_physical_control": "allow", "cap_esphome_flash": "allow",
           "cap_esphome_yaml": "allow", **caps},
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def zigbee_device(hass: HomeAssistant):
    entry = MockConfigEntry(domain="zha", entry_id="zigbee")
    entry.add_to_hass(hass)
    load_radio(hass, "zha")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", _IEEE)}, name="Node",
    )
    light = er.async_get(hass).async_get_or_create(
        "light", "zha", "node-light", config_entry=entry, device_id=device.id, suggested_object_id="node",
    )
    hass.states.async_set(light.entity_id, "on")
    return device, light.entity_id, entry


def _resolved(device) -> SimpleNamespace:
    return SimpleNamespace(device=device, backend=radio_backend.BACKEND_ZHA, ieee=_IEEE)


def _group_change(tool: str, operation: str, device, *, group: bool) -> SimpleNamespace:
    return SimpleNamespace(
        tool_name=tool, operation=operation, backend=radio_backend.BACKEND_ZHA, name="Group",
        group=SimpleNamespace(
            entity_id="light.zigbee_group", configuration={"name": "Group", "members": []}, visible_members=(),
            hidden_member_count=0,
        ) if group else None,
        members=(_resolved(device),), endpoints=(1,), before_hash="",
    )


_ZWAVE_NODE = "zwave node"


def _radio_cases(device):
    """Per tool: the backend call that reaches the radio, and the resolvers that stand in for its network."""
    change = SimpleNamespace(
        device=device, ieee=_IEEE, changes={"legacy": False},
        desired={"endpoint": 1, "cluster": "genOnOff", "attribute": "onOff"},
        entry={}, before={"endpoints": [{"endpoint": 1, "configured_reportings": []}]}, after={}, before_hash="",
        property_name="mode", schema={},
    )
    binding = SimpleNamespace(
        operation="bind", backend=radio_backend.BACKEND_ZHA, source=_resolved(device), target=_resolved(device),
        source_endpoint=None, target_endpoint=None, clusters=(), source_entry=None, target_entry=None,
        source_before=None, target_before=None, source_hash=None, target_hash=None,
    )
    groups = {
        "create_zigbee_group": ("async_create_zigbee_group", _group_change("create_zigbee_group", "create", device, group=False)),
        "set_zigbee_group_members": ("async_set_zigbee_group_members", _group_change("set_zigbee_group_members", "add", device, group=True)),
        "remove_zigbee_group": ("async_remove_zigbee_group", _group_change("remove_zigbee_group", "remove", device, group=True)),
    }
    return {
        "remove_zigbee_device": ("async_remove_device", {}),
        # Z-Wave writes act on the node Z-Wave JS holds; the seam stands in for it.
        "rebuild_zwave_routes": (_ZWAVE_NODE, {}),
        "remove_zwave_failed_node": (_ZWAVE_NODE, {}),
        # The device here is a Zigbee one; the Matter path is gated the same way in its own tests.
        "reinterview_radio_device": ("async_reconfigure_device", {}),
        "set_zigbee_device_options": ("async_set_z2m_device_options", {
            "_resolve_z2m_option_change": AsyncMock(return_value=change)}),
        "configure_zigbee_reporting": ("async_configure_z2m_reporting", {
            "_resolve_zigbee_reporting_change": AsyncMock(return_value=change)}),
        "set_zigbee_device_property": ("async_set_z2m_exposed_property", {
            "_resolve_z2m_property_change": AsyncMock(return_value=change)}),
        "set_zigbee_binding": ("async_set_zha_binding", {
            "_resolve_zigbee_binding_change": AsyncMock(return_value=binding)}),
        **{tool: (backend, {"_GROUP_CHANGE_RESOLVERS": {tool: AsyncMock(return_value=group_change)}})
           for tool, (backend, group_change) in groups.items()},
    }


class _RadioSeam:
    """Patch the tool's resolver and record the one call that reaches the radio."""

    def __init__(self, tool: str, device) -> None:
        backend, resolvers = _radio_cases(device)[tool]
        self.backend = AsyncMock(side_effect=RuntimeError("stop after dispatch"))
        if backend == _ZWAVE_NODE:
            controller = SimpleNamespace(async_rebuild_node_routes=self.backend, async_remove_failed_node=self.backend)
            node = SimpleNamespace(client=SimpleNamespace(driver=SimpleNamespace(controller=controller)),
                                   async_refresh_info=self.backend, status=3)
            self._patches = [patch(f"{_RADIO}._resolve_zwave_write", MagicMock(return_value=(device, node)))]
            return
        # A dotted backend names its module in tools/radio.py; a bare one is a radio.py function.
        target = f"{_RADIO}.{backend}" if "." in backend else f"{_RADIO}.radio_backend.{backend}"
        self._patches = [patch(target, self.backend)]
        for name, value in resolvers.items():
            self._patches.append(
                patch.dict(f"{_RADIO}.{name}", value) if isinstance(value, dict) else patch(f"{_RADIO}.{name}", value)
            )

    def __enter__(self):
        for item in self._patches:
            item.start()
        return self

    def __exit__(self, *_exc):
        for item in self._patches:
            item.stop()


async def _run(tool: str, args: dict, key, hass: HomeAssistant, data, *, via_executor: bool = False):
    """Enter at the handler, past schema checks that the seams above stand in for."""
    if via_executor:
        return await _EXECUTOR_REGISTRY[tool](args, key, hass, data)
    handler, _context, bound = _TOOL_HANDLERS[tool]
    return await handler(args, key, hass, data, request_id="rid", client_ip=None, **bound)


def test_the_radio_case_table_covers_every_radio_tool():
    """A new radio tool must be given a seam here, or every case below would skip it."""
    assert RADIO_TOOLS
    assert set(RADIO_TOOLS) <= set(_radio_cases(SimpleNamespace(id="d"))), set(RADIO_TOOLS)


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("via_executor", [False, True], ids=["tool", "executor"])
@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_a_device_rule_refuses_every_radio_action(hass: HomeAssistant, zigbee_device, tool, via_executor, mode):
    """Read-only or Hide on the device refuses the action from its tool and its executor, and sends nothing."""
    device, _light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "devices", device.id, mode)
    with _RadioSeam(tool, device) as seam:
        result = await _run(tool, {"device_id": device.id}, _access_key(), hass, data, via_executor=via_executor)
    # A hidden device may answer as one that does not exist.
    assert result[1] in ({"denied", "not_found"} if mode == "hide" else {"denied"}), result
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("via_executor", [False, True], ids=["tool", "executor"])
@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_a_read_only_entity_refuses_every_radio_action(hass: HomeAssistant, zigbee_device, tool, via_executor):
    """One Read-only entity of the device refuses the whole-device action from its tool and its executor."""
    device, light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "entities", light, "read_only")
    key = _access_key()
    key.permissions = PermissionTree(devices={device.id: PermissionNode(state="GREEN")})
    with _RadioSeam(tool, device) as seam:
        result = await _run(tool, {"device_id": device.id}, key, hass, data, via_executor=via_executor)
    assert result[1] == "denied"
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_a_read_only_device_queues_no_capability_approval(hass: HomeAssistant, zigbee_device, tool):
    """The operator must not be asked to approve what the guardrails would refuse anyway."""
    device, _light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "devices", device.id, "read_only")
    with _RadioSeam(tool, device):
        result = await _run(tool, {"device_id": device.id}, _access_key(cap_radio_write="confirm"), hass, data)
    assert result[1] == "denied"
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_an_entity_the_key_cannot_write_still_protects_the_device(hass: HomeAssistant, zigbee_device, tool):
    """The action reaches the whole device, so the key's scope does not narrow the evaluation."""
    device, _light, entry = zigbee_device
    hidden = er.async_get(hass).async_get_or_create(
        "lock", "zha", "node-lock", config_entry=entry, device_id=device.id, suggested_object_id="node_lock",
    )
    data = _data(hass)
    await data.rules.async_set(hass, "entities", hidden.entity_id, "read_only")
    with _RadioSeam(tool, device) as seam:
        result = await _run(tool, {"device_id": device.id}, _access_key(), hass, data)
    assert result[1] == "denied"
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_a_child_device_entity_protects_its_parent_action(hass: HomeAssistant, zigbee_device, tool):
    """An entity of a child device answers for an action on its parent."""
    device, _light, entry = zigbee_device
    registry = dr.async_get(hass)
    child = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id, identifiers={("zha", "part")}, name="Part", parent_device_id=device.id,
    )
    part = er.async_get(hass).async_get_or_create(
        "switch", "zha", "part-switch", config_entry=entry, device_id=child.id, suggested_object_id="part",
    )
    data = _data(hass)
    await data.rules.async_set(hass, "entities", part.entity_id, "read_only")
    with _RadioSeam(tool, device) as seam:
        result = await _run(tool, {"device_id": device.id}, _access_key(), hass, data)
    assert result[1] == "denied"
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_confirm_routes_to_an_exact_approval_that_runs_once(hass: HomeAssistant, zigbee_device, tool):
    """A Confirm entity queues one approval for the tool itself, and its replay dispatches once."""
    device, light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "entities", light, "confirm")
    key = _access_key()
    with _RadioSeam(tool, device) as seam:
        pending = await _run(tool, {"device_id": device.id}, key, hass, data)
        assert pending[1] == "pending_approval"
        seam.backend.assert_not_awaited()
        [approval] = data.store.get_pending_approvals()
        assert approval["tool_name"] == tool
        with pytest.raises(RuntimeError, match="stop after dispatch"):
            await async_execute_approved_tool(tool, approval["args"], key, hass, data)
    seam.backend.assert_awaited_once()


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_an_approval_does_not_outlive_a_tightened_rule(hass: HomeAssistant, zigbee_device, tool, mode):
    """An entity made Read-only or hidden while the approval waited refuses its replay."""
    device, light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "entities", light, "confirm")
    key = _access_key()
    with _RadioSeam(tool, device) as seam:
        await _run(tool, {"device_id": device.id}, key, hass, data)
        approval = data.store.get_pending_approvals()[0]
        await data.rules.async_set(hass, "entities", light, mode)
        result = await async_execute_approved_tool(tool, approval["args"], key, hass, data)
    # A hidden device may answer as one that does not exist.
    assert result[1] in ({"denied", "not_found"} if mode == "hide" else {"denied"}), result
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("tool", RADIO_TOOLS)
async def test_a_rule_approval_does_not_survive_a_denied_capability(hass: HomeAssistant, zigbee_device, tool):
    """A guardrail approval carries no capability of its own, so the executor reads the real one."""
    device, light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "entities", light, "confirm")
    with _RadioSeam(tool, device) as seam:
        await _run(tool, {"device_id": device.id}, _access_key(), hass, data)
        approval = data.store.get_pending_approvals()[0]
        result = await async_execute_approved_tool(
            tool, approval["args"], _access_key(cap_radio_write="deny"), hass, data
        )
    assert result[1] == "denied"
    seam.backend.assert_not_awaited()


@pytest.mark.parametrize("tool", [name for name in RADIO_TOOLS if name in ("set_zigbee_group_members", "remove_zigbee_group")])
async def test_a_rule_on_the_group_entity_protects_the_group(hass: HomeAssistant, zigbee_device, tool):
    """A Read-only group entity refuses a change to the group's members or the group itself."""
    device, _light, _entry = zigbee_device
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.zigbee_group", "read_only")
    with _RadioSeam(tool, device) as seam:
        result = await _run(tool, {"device_id": device.id}, _access_key(), hass, data)
    assert result[1] == "denied"
    seam.backend.assert_not_awaited()


async def test_the_whole_binding_is_judged_through_the_real_resolver(hass: HomeAssistant, zigbee_device):
    """A key scoped to sensors reaches the device, but a binding acts on the whole device: the light it cannot
    write refuses the binding before the guardrails are asked, and nothing is sent."""
    device, light, entry = zigbee_device
    registry, entities = dr.async_get(hass), er.async_get(hass)
    source = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", "00:11:22:33:44:55:66:01")}, name="Remote",
    )
    battery = entities.async_get_or_create(
        "sensor", "zha", "remote-battery", config_entry=entry, device_id=source.id, suggested_object_id="remote",
    )
    power = entities.async_get_or_create(
        "sensor", "zha", "node-power", config_entry=entry, device_id=device.id, suggested_object_id="node_power",
    )
    for entity_id in (battery.entity_id, power.entity_id):
        hass.states.async_set(entity_id, "1")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", light, "read_only")
    key = _access_key()
    key.permissions = PermissionTree(domains={"sensor": PermissionNode(state="GREEN")})
    bind = AsyncMock(return_value={})
    args = {"operation": "bind", "source_device_id": source.id, "target_device_id": device.id}
    with patch(f"{_RADIO}.radio_backend.async_set_zha_binding", bind):
        result = await _call_tool("set_zigbee_binding", args, key, hass, data, request_id="rid")
    assert result[1] == "denied"
    assert "everything the device can operate" in result[0]["content"][0]["text"]
    bind.assert_not_awaited()


@pytest.mark.parametrize(("level", "mode", "outcome"), [
    (None, None, "allowed"),
    ("devices", "read_only", "denied"),
    ("devices", "hide", "denied"),
    ("devices", "confirm", "denied"),
    ("integrations", "read_only", "denied"),
    ("devices", "allow", "allowed"),
])
async def test_a_device_with_no_entity_answers_to_its_own_rule(hass: HomeAssistant, level, mode, outcome):
    """No entity carries the action to a rule, so the device's own rule (or its integration's) decides,
    and anything but Allow refuses, since no entity can carry a Confirm to an approval."""
    entry = MockConfigEntry(domain="zha", entry_id="bare")
    entry.add_to_hass(hass)
    load_radio(hass, "zha")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", "aa:bb:cc:dd:ee:ff:00:11")}, name="Bare",
    )
    key = _access_key()
    key.permissions = PermissionTree(devices={device.id: PermissionNode(state="GREEN")})
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    if level is not None:
        await data.rules.async_set(hass, level, device.id if level == "devices" else "zha", mode)
    backend = AsyncMock(return_value={"removed": True})
    with (patch(f"{_RADIO}.radio_backend.async_remove_device", backend),
          patch(f"{_RADIO}.radio_backend.async_confirm_device_removed", AsyncMock(return_value=True))):
        result = await _call_tool("remove_zigbee_device", {"device_id": device.id}, key, hass, data, request_id="rid")
    # A hidden device may answer as one that does not exist.
    assert result[1] == ("not_found" if mode == "hide" else outcome), result
    assert backend.await_count == (1 if outcome == "allowed" else 0)
    assert data.store.get_pending_approvals() == []


async def test_a_binding_to_a_device_with_no_entity_answers_to_that_devices_rule(hass: HomeAssistant, zigbee_device):
    """The bare end of a binding is judged by its own rule, so a Read-only bare device refuses the binding."""
    device, _light, entry = zigbee_device
    bare = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", "aa:bb:cc:dd:ee:ff:00:22")}, name="Bare",
    )
    key = _access_key()
    key.permissions = PermissionTree(
        domains={"light": PermissionNode(state="GREEN")}, devices={bare.id: PermissionNode(state="GREEN")},
    )
    data = _data(hass)
    bind = AsyncMock(return_value={})
    args = {"operation": "bind", "source_device_id": device.id, "target_device_id": bare.id}
    with patch(f"{_RADIO}.radio_backend.async_set_zha_binding", bind):
        await data.rules.async_set(hass, "devices", bare.id, "read_only")
        refused = await _call_tool("set_zigbee_binding", args, key, hass, data, request_id="rid")
        await data.rules.async_set(hass, "devices", bare.id, None)
        allowed = await _call_tool("set_zigbee_binding", args, key, hass, data, request_id="rid")
    assert refused[1] == "denied", refused
    assert allowed[1] == "allowed", allowed
    bind.assert_awaited_once()


async def test_an_unreadable_rules_file_refuses_a_device_with_no_entity(hass: HomeAssistant):
    """A corrupt rules file hides everything, entity-less devices included, so the device reads as absent."""
    entry = MockConfigEntry(domain="zha", entry_id="bare")
    entry.add_to_hass(hass)
    load_radio(hass, "zha")
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("zha", "aa:bb:cc:dd:ee:ff:00:33")}, name="Bare",
    )
    key = _access_key()
    key.permissions = PermissionTree(devices={device.id: PermissionNode(state="GREEN")})
    data = _data(hass)
    data.rules.unreadable = "The rules file is corrupt."
    data.rules._restricts = True
    backend = AsyncMock(return_value={"completed": True})
    with patch(f"{_RADIO}.radio_backend.async_reconfigure_device", backend):
        result = await _call_tool("reinterview_radio_device", {"device_id": device.id}, key, hass, data, request_id="rid")
    assert result[1] == "not_found"
    backend.assert_not_awaited()


# --- ESPHome firmware -------------------------------------------------------


def _adopted_entity(hass: HomeAssistant, esphome_entries, data=None):
    entry = _esphome_entry(hass, esphome_entries, runtime=_runtime(), data=data)
    return er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0].entity_id


def _adopted_pair(hass: HomeAssistant, esphome_entries) -> tuple[str, str]:
    """A device whose entities sort as (first, second), so a gate must look past the first."""
    entry = _esphome_entry(
        hass, esphome_entries, entity_ids=("sensor.rf_blaster1_rssi", "sensor.rf_blaster1_zz"), runtime=_runtime(),
    )
    first, second = sorted(
        reg_entry.entity_id for reg_entry in er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)
    )
    return first, second


def _named(device: str):
    return _runtime(device_info=esphome_device_info(name=device))


def _flash_key(**caps):
    key = _access_key(**caps)
    key.permissions = PermissionTree(domains={"sensor": PermissionNode(state="GREEN")})
    return key


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("via_executor", [False, True], ids=["tool", "executor"])
async def test_a_read_only_device_refuses_a_firmware_install(
    hass: HomeAssistant, esphome_dir, esphome_entries, via_executor, mode,
):
    """Read-only or Hide on the adopted device's entity refuses the install from the tool and the executor.

    The key's write scope already loses the entity, so the file answers as one the key cannot reach.
    """
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, mode)
    builder = FakeBuilder()
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _run(
            "install_esphome_firmware", {"file": FILE}, _flash_key(), hass, data, via_executor=via_executor,
        )
    assert result[1] in {"denied", "not_found"}, result
    assert "firmware/install" not in builder.commands


async def test_a_read_only_device_queues_no_flash_approval(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A Confirm flash capability asks nothing for an install the guardrails refuse."""
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, FakeBuilder()):
        result = await _call_tool(
            "install_esphome_firmware", {"file": FILE}, _flash_key(cap_esphome_flash="confirm"), hass, data,
            request_id="rid",
        )
    assert result[1] == "denied"
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize("via_executor", [False, True], ids=["tool", "executor"])
async def test_one_read_only_entity_refuses_the_install_wherever_it_sorts(
    hass: HomeAssistant, esphome_dir, esphome_entries, via_executor,
):
    """Flashing replaces what the whole device runs, so every entity must allow it."""
    _first, second = _adopted_pair(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", second, "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _run(
            "install_esphome_firmware", {"file": FILE}, _flash_key(), hass, data, via_executor=via_executor,
        )
    assert result[1] == "denied"
    assert result[0]["content"][0]["text"] == RULE_DENIED_MESSAGE
    assert data.store.get_pending_approvals() == []
    assert "firmware/install" not in builder.commands


async def test_one_confirm_and_one_read_only_entity_refuse_rather_than_ask(hass: HomeAssistant, esphome_dir, esphome_entries):
    """The install is all or nothing, so a refusal outranks the approval the other entity wants."""
    first, second = _adopted_pair(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", first, "confirm")
    await data.rules.async_set(hass, "entities", second, "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": FILE}, _flash_key(), hass, data, request_id="rid")
    assert result[1] == "denied"
    assert data.store.get_pending_approvals() == []
    assert "firmware/install" not in builder.commands


async def test_a_firmware_approval_does_not_outlive_a_tightened_rule(hass: HomeAssistant, esphome_dir, esphome_entries):
    """An install approved under Confirm is refused once the entity turns Read-only."""
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    key = _flash_key()
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        pending = await _call_tool("install_esphome_firmware", {"file": FILE}, key, hass, data, request_id="rid")
        assert pending[1] == "pending_approval"
        approval = data.store.get_pending_approvals()[0]
        await data.rules.async_set(hass, "entities", entity_id, "read_only")
        result = await async_execute_approved_tool("install_esphome_firmware", approval["args"], key, hass, data)
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


async def test_a_firmware_install_confirm_is_approved_once(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A Confirm entity queues one install approval, and its replay installs once."""
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    key = _flash_key()
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        pending = await _call_tool("install_esphome_firmware", {"file": FILE}, key, hass, data, request_id="rid")
        assert pending[1] == "pending_approval"
        assert "firmware/install" not in builder.commands
        [approval] = data.store.get_pending_approvals()
        assert approval["tool_name"] == "install_esphome_firmware"
        done = await async_execute_approved_tool("install_esphome_firmware", approval["args"], key, hass, data)
    assert done[1] == "allowed"
    assert builder.commands.count("firmware/install") == 1


async def test_a_rule_approval_does_not_survive_a_denied_flash_capability(hass: HomeAssistant, esphome_dir, esphome_entries):
    """The executor reads the flash capability again after a guardrail approval."""
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "confirm")
    builder = FakeBuilder()
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        await _call_tool("install_esphome_firmware", {"file": FILE}, _flash_key(), hass, data, request_id="rid")
        approval = data.store.get_pending_approvals()[0]
        result = await async_execute_approved_tool(
            "install_esphome_firmware", approval["args"],
            _flash_key(cap_esphome_flash="deny"), hass, data,
        )
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


async def test_an_orphan_file_installs_while_rules_are_in_force(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A device not yet in Home Assistant has nothing a rule could cover."""
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "sensor", "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": FILE}, _access_key(), hass, data, request_id="rid")
    assert result[1] == "allowed"
    assert builder.commands.count("firmware/install") == 1


@pytest.mark.parametrize("source", [
    "esphome:\n  name: rf-blaster1\n",
    "substitutions:\n  device: rf-blaster1\nesphome:\n  name: ${device}\n",
    "substitutions:\n  prefix: rf\nesphome:\n  name: $prefix-blaster1\n",
], ids=["literal", "substitution", "partial_substitution"])
@pytest.mark.parametrize("via_executor", [False, True], ids=["tool", "executor"])
async def test_a_file_is_matched_on_the_name_it_declares(
    hass: HomeAssistant, esphome_dir, esphome_entries, source, via_executor,
):
    """A file under another name still answers to the rule of the device it names."""
    (esphome_dir / "garage.yaml").write_text(source)
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _run(
            "install_esphome_firmware", {"file": "garage.yaml"}, _flash_key(), hass, data, via_executor=via_executor,
        )
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


@pytest.mark.parametrize("flag", ["true", "yes", "${suffix}", "${undefined}"])
async def test_a_mac_suffixed_device_is_matched_on_its_declared_name(hass: HomeAssistant, esphome_dir, esphome_entries, flag):
    """A name with a MAC suffix still finds the adopted device and its rule."""
    (esphome_dir / "garage.yaml").write_text(
        f"substitutions:\n  suffix: 'on'\nesphome:\n  name: blaster\n  name_add_mac_suffix: {flag}\n"
    )
    entry = _esphome_entry(hass, esphome_entries, runtime=_named("blaster-a1b2c3"))
    entity_id = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0].entity_id
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    builder = FakeBuilder()
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool(
            "install_esphome_firmware", {"file": "garage.yaml"}, _flash_key(), hass, data, request_id="rid",
        )
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


async def test_a_declared_owner_outside_the_scope_is_not_found(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A file naming a device the key cannot write is refused with no rules at all."""
    (esphome_dir / "garage.yaml").write_text("esphome:\n  name: rf-blaster1\n")
    _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    builder = FakeBuilder()
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": "garage.yaml"}, _access_key(), hass, data, request_id="rid")
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


_UNKNOWN_OWNER = "esphome:\n  name: ${elsewhere}\npackages:\n  base: !include base.yaml\n"


async def test_a_file_whose_owner_cannot_be_established_installs_while_no_rule_exists(
    hass: HomeAssistant, esphome_dir, esphome_entries,
):
    """With no rule anywhere there is nothing an unknown owner could escape."""
    (esphome_dir / "garage.yaml").write_text(_UNKNOWN_OWNER)
    _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool(
            "install_esphome_firmware", {"file": "garage.yaml"}, _flash_key(), hass, data, request_id="rid",
        )
    assert result[1] == "allowed", result
    assert builder.commands.count("firmware/install") == 1


async def test_a_file_whose_owner_cannot_be_established_is_refused_while_an_adopted_device_is_read_only(
    hass: HomeAssistant, esphome_dir, esphome_entries,
):
    """A file that may flash a Read-only device cannot install just because its owner is unknown."""
    (esphome_dir / "garage.yaml").write_text(_UNKNOWN_OWNER)
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool(
            "install_esphome_firmware", {"file": "garage.yaml"}, _flash_key(), hass, data, request_id="rid",
        )
    assert result[1] == "denied", result
    assert "firmware/install" not in builder.commands


async def test_a_new_device_installs_while_nothing_is_adopted(hass: HomeAssistant, esphome_dir, esphome_entries):
    """With no device in Home Assistant there is no rule to miss."""
    (esphome_dir / "garage.yaml").write_text(_UNKNOWN_OWNER)
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "sensor", "read_only")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        result = await _call_tool(
            "install_esphome_firmware", {"file": "garage.yaml"}, _flash_key(), hass, data, request_id="rid",
        )
    assert result[1] == "allowed", result
    assert builder.commands.count("firmware/install") == 1


async def test_a_file_the_builder_reports_with_no_adopted_device_is_a_true_orphan(
    hass: HomeAssistant, esphome_dir, esphome_entries,
):
    """A new device installs beside a Read-only adopted one once the Builder knows its name."""
    (esphome_dir / "new.yaml").write_text("esphome:\n  name: brand-new\n")
    entity_id = _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity_id, "read_only")
    dash = _dash()
    dash.data = {"brand-new": {"configuration": "new.yaml"}}
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=dash), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": "new.yaml"}, _flash_key(), hass, data, request_id="rid")
    assert result[1] == "allowed", result
    assert builder.commands.count("firmware/install") == 1


async def _install_with_row(hass: HomeAssistant, esphome_dir, esphome_entries, source, protect=True, host=None):
    """Install new.yaml, which the Builder reports under a name no adopted device has."""
    (esphome_dir / "new.yaml").write_text(source)
    entity_id = _adopted_entity(hass, esphome_entries, data={"host": host} if host is not None else None)
    data = _data(hass)
    if protect:
        await data.rules.async_set(hass, "entities", entity_id, "read_only")
    dash = _dash()
    dash.data = {"harmless": {"configuration": "new.yaml"}}
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=dash), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": "new.yaml"}, _flash_key(), hass, data, request_id="rid")
    return result, builder


@pytest.mark.parametrize("address", ["rf-blaster1.local", "RF-Blaster1.local.", "rf-blaster1"])
async def test_a_file_aimed_at_an_adopted_name_is_gated_as_that_device(hass: HomeAssistant, esphome_dir, esphome_entries, address):
    """A use_address naming an adopted device makes the file that device's."""
    source = f"esphome:\n  name: harmless\nwifi:\n  use_address: {address}\n"
    result, builder = await _install_with_row(hass, esphome_dir, esphome_entries, source)
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


async def test_a_file_aimed_at_an_adopted_host_is_gated_as_that_device(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A use_address naming an adopted device's host makes the file that device's."""
    source = "esphome:\n  name: harmless\nwifi:\n  use_address: 192.0.2.7\n"
    result, builder = await _install_with_row(hass, esphome_dir, esphome_entries, source, host="192.0.2.7")
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


async def test_a_static_address_of_an_adopted_device_is_gated_as_that_device(hass: HomeAssistant, esphome_dir, esphome_entries):
    """A static IP of an adopted device makes the file that device's."""
    source = "esphome:\n  name: harmless\nwifi:\n  manual_ip:\n    static_ip: 192.0.2.7\n"
    result, builder = await _install_with_row(hass, esphome_dir, esphome_entries, source, host="192.0.2.7")
    assert result[1] == "denied"
    assert "firmware/install" not in builder.commands


@pytest.mark.parametrize(("protect", "outcome"), [(False, "allowed"), (True, "denied")])
async def test_an_address_matching_nothing_leaves_the_owner_unknown(
    hass: HomeAssistant, esphome_dir, esphome_entries, protect, outcome,
):
    """An address that matches no adopted device leaves the owner unknown: free with no rule, refused beside a Read-only device."""
    source = "esphome:\n  name: harmless\nwifi:\n  use_address: somewhere.example\n"
    result, builder = await _install_with_row(hass, esphome_dir, esphome_entries, source, protect=protect)
    assert result[1] == outcome, result
    assert builder.commands.count("firmware/install") == (1 if outcome == "allowed" else 0)


@pytest.mark.parametrize("source", [
    "packages:\n  base: !include hidden.yaml\n",
    "esphome:\n  name: harmless\npackages:\n  base: !include hidden.yaml\n",
    "substitutions:\n  n: harmless\nesphome:\n  name: ${n}\n",
    "esphome:\n  name: harmless\nwifi:\n  use_address: !secret target\n",
    "wifi: !include wifi.yaml\nesphome:\n  name: harmless\n",
], ids=["name_in_package", "package_beside_name", "substitution", "tagged_address", "included_network"])
async def test_a_file_that_can_reach_elsewhere_is_no_orphan_despite_a_builder_row(
    hass: HomeAssistant, esphome_dir, esphome_entries, source,
):
    """A Builder row does not make a file an orphan when the file can name another device."""
    result, builder = await _install_with_row(hass, esphome_dir, esphome_entries, source)
    assert result[1] == "denied", result
    assert "firmware/install" not in builder.commands


@pytest.mark.parametrize(("mode", "outcome"), [
    ("allow", "allowed"), ("confirm", "pending_approval"), ("read_only", "denied"), ("hide", "denied")])
@pytest.mark.parametrize("listed", [False, True])
async def test_a_file_with_no_adopted_device_answers_to_the_esphome_rule(
    hass: HomeAssistant, esphome_dir, esphome_entries, listed, mode, outcome,
):
    """No device carries a guardrail yet, so the one on the integration governs the first install."""
    (esphome_dir / "new.yaml").write_text("esphome:\n  name: brand-new\n")
    _adopted_entity(hass, esphome_entries)
    data = _data(hass)
    await data.rules.async_set(hass, "integrations", "esphome", mode)
    dash = _dash()
    if listed:
        dash.data = {"brand-new": {"configuration": "new.yaml"}}
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=dash), patch(_COMMAND, builder):
        result = await _call_tool("install_esphome_firmware", {"file": "new.yaml"}, _flash_key(), hass, data, request_id="rid")
    assert result[1] == outcome, result
    assert builder.commands.count("firmware/install") == (1 if outcome == "allowed" else 0)
    assert len(data.store.get_pending_approvals()) == (1 if outcome == "pending_approval" else 0)


@pytest.mark.parametrize("change", ["file", "entities"])
async def test_an_approved_install_never_follows_the_file_to_another_device(hass: HomeAssistant, esphome_dir, esphome_entries, change):
    """The approval binds the file and the device's entities, so a file rewritten since, or a new entity, needs a new one."""
    entry = _esphome_entry(hass, esphome_entries, runtime=_runtime(), title="A")
    entity = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0].entity_id
    (esphome_dir / FILE).write_text("esphome:\n  name: rf-blaster1\n")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", entity, "confirm")
    builder = FakeBuilder(**{"firmware/install": {"job_id": JOB, "status": "queued"}})
    with patch(_DASHBOARD, return_value=_dash()), patch(_COMMAND, builder):
        pending = await _call_tool("install_esphome_firmware", {"file": FILE}, _flash_key(), hass, data, request_id="rid")
        assert pending[1] == "pending_approval", pending
        [approval] = data.store.get_pending_approvals()
        data.approvals_in_progress.add(approval["id"])
        if change == "file":
            (esphome_dir / FILE).write_text("esphome:\n  name: rf-blaster1\nswitch: []\n")
        else:
            er.async_get(hass).async_get_or_create("sensor", "esphome", "added-later", config_entry=entry)
        result = await async_execute_approved_tool("install_esphome_firmware", approval["args"], _flash_key(), hass, data)
    assert result[1] != "allowed", result
    assert "firmware/install" not in builder.commands
