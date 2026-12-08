"""Thread for agents: get_radio_network shows it, set_thread_preferred_network picks the preferred one.

Both read Home Assistant's own Thread store and never return a network key or a border router's
addresses. Changing the preferred network needs cap_radio_write, goes through Home Assistant's own
Thread command, names the network it replaces in its approval, and is checked again when the
approval runs. A Health finding with no preferred network is fixed with this tool, on one of the
stored networks it names; with only one stored, the panel queues it without the agent.
"""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
import uuid

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.health import manager as manager_module
from custom_components.phoenix_mcp.health.fixes import health_call_refusal, matching_bindings
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.context import Coverage
from tests.runtime_fixtures import THREAD_NETWORK_KEY as _KEY, settings_store, thread_router as _router, thread_tlv as _tlv

HOME, GUEST = "0123456789abcdef", "1111222233334444"


def _key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}), **caps)


class _Approvals:
    """Pending approvals kept in memory, as the access key store keeps them."""

    def __init__(self) -> None:
        self._p: list = []
        self.async_lock = asyncio.Lock()
        self.async_save = AsyncMock()

    def get_pending_approvals(self) -> list:
        return self._p

    def set_pending_approvals(self, value: list) -> None:
        self._p = value

    def get_settings(self):
        return SimpleNamespace(notify_on_approval=True)


def _data() -> PhoenixData:
    return PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())


def _appr_data() -> tuple[PhoenixData, _Approvals]:
    store = _Approvals()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock()), store


def _text(result: tuple) -> str:
    return result[0]["content"][0]["text"]


def _body(result: tuple) -> dict:
    return json.loads(_text(result))


def _ctx(hass: HomeAssistant):
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, now=utcnow(), excluded_integration=lambda domain: False, states=lambda: iter(()),
                           cover=lambda name: covers.setdefault(name, Coverage()), covers=covers)


@pytest.fixture
async def thread_home(hass: HomeAssistant, hass_admin_user) -> dict[str, str]:
    """Two stored Thread networks, none preferred, with Home Assistant's own Thread commands."""
    from homeassistant.components.thread import dataset_store
    from homeassistant.components.thread.websocket_api import async_setup as setup_thread_commands

    hass.config.components.update({"thread", "zeroconf"})
    setup_thread_commands(hass)
    for name, xpan in (("MyHome", HOME), ("Guest", GUEST)):
        await dataset_store.async_add_dataset(hass, "test", _tlv(name, xpan))
    store = await dataset_store.async_get_store(hass)
    return {entry.extended_pan_id: entry.id for entry in store.datasets.values()}


async def _preferred(hass: HomeAssistant) -> str | None:
    from homeassistant.components.thread import dataset_store

    store = await dataset_store.async_get_store(hass)
    entry = store.async_get(store.preferred_dataset) if store.preferred_dataset else None
    return entry.extended_pan_id if entry else None


def _heard(*routers):
    return (patch("homeassistant.components.thread.discovery.async_read_zeroconf_cache", autospec=True, return_value=list(routers)),  # Core cannot: border routers are heard over mDNS on the host network
            patch("homeassistant.components.zeroconf.async_get_async_instance", autospec=True))  # Core cannot: the mDNS instance binds the host network


async def test_get_radio_network_shows_thread_without_keys_or_addresses(hass: HomeAssistant, thread_home):
    cache, instance = _heard(_router("Apple TV", HOME, "01"), _router("Nest Hub", "9999888877776666", "02", vendor="Google"))
    with cache, instance:
        res = await _call_tool("get_radio_network", {}, _key(cap_diagnostics="allow"), hass, _data())
    body = _body(res)
    thread = next(network for network in body["networks"] if network["protocol"] == "thread")
    assert [(n["network_name"], n["extended_pan_id"], n["preferred"], n["border_routers"]) for n in thread["networks"]] == [
        ("Guest", GUEST, False, []), ("MyHome", HOME, False, [{"name": "Apple TV", "vendor": "Apple"}])]
    assert thread["heard_without_credentials"] == [
        {"network_name": "MyHome", "extended_pan_id": "9999888877776666", "border_routers": [{"name": "Nest Hub", "vendor": "Google"}]}]
    assert body["absent"] == ["zigbee", "matter", "zwave"]
    text = _text(res)
    assert _KEY not in text and "192.0.2.1" not in text and '"tlv"' not in text


async def test_a_confirm_key_queues_one_approval_naming_both_networks_then_it_runs(hass: HomeAssistant, thread_home):
    data, store = _appr_data()
    key = _key(cap_radio_write="confirm")
    from homeassistant.components.thread import dataset_store

    (await dataset_store.async_get_store(hass)).preferred_dataset = thread_home[GUEST]
    res = await _call_tool("set_thread_preferred_network", {"extended_pan_id": HOME.upper()}, key, hass, data, "rid", "1.2.3.4")
    assert res[1] == "pending_approval" and await _preferred(hass) == GUEST
    approval = store._p[0]
    assert approval["tool_name"] == "set_thread_preferred_network" and approval["cap_name"] == "cap_radio_write"
    assert approval["diff"]["summary_key"] == "diff.thread_preferred.network"
    assert approval["diff"]["summary_params"] == {"network": "MyHome"}
    assert approval["diff"]["preview"]["replaces"] == "Guest"

    out = await async_execute_approved_tool("set_thread_preferred_network", approval["args"], key, hass, data)
    assert out[1] == "allowed", _text(out)
    assert _body(out) == {
        "success": True, "network_name": "MyHome", "extended_pan_id": HOME, "preferred": True, "previous": "Guest"}
    assert await _preferred(hass) == HOME
    # Run again, it is refused: the network is preferred already, and nothing changes.
    again = await async_execute_approved_tool("set_thread_preferred_network", approval["args"], key, hass, data)
    assert again[1] == "invalid_request" and "already" in _text(again)


@pytest.mark.parametrize(("args", "message"), [
    ({}, "Missing required argument"), ({"extended_pan_id": "xyz"}, "16 hex digit"),
    ({"extended_pan_id": "ffffffffffffffff"}, "no stored Thread network"),
])
async def test_a_bad_or_unknown_network_is_refused_before_any_approval(hass: HomeAssistant, thread_home, args, message):
    data, store = _appr_data()
    res = await _call_tool("set_thread_preferred_network", args, _key(cap_radio_write="confirm"), hass, data)
    assert res[1] == "invalid_request" and message in _text(res) and store._p == []


async def test_a_denied_key_learns_nothing_and_changes_nothing(hass: HomeAssistant, thread_home):
    res = await _call_tool("set_thread_preferred_network", {"extended_pan_id": "ffffffffffffffff"},
                           _key(cap_radio_write="deny"), hass, _data())
    assert res[1] == "denied" and "stored" not in _text(res) and await _preferred(hass) is None


async def test_an_approval_rechecks_the_capability_when_it_runs(hass: HomeAssistant, thread_home):
    data, _store = _appr_data()
    key = _key(cap_radio_write="deny")
    out = await async_execute_approved_tool("set_thread_preferred_network", {"extended_pan_id": HOME}, key, hass, data)
    assert out[1] == "denied" and await _preferred(hass) is None


def _no_preferred(choices: list[str]) -> dict:
    return {"ref": "hf_t", "section": "radio", "problem": "thread_no_preferred", "name": "Thread",
            "fix": {"kind": "thread_preferred", "tool": "set_thread_preferred_network", "target": "thread", "choices": choices}}


def test_health_may_prefer_only_a_network_its_finding_names():
    scope = build_scope([_no_preferred([GUEST, HOME])], frozenset(), object())
    for xpan in (HOME, HOME.upper(), GUEST):
        assert health_call_refusal(scope, "set_thread_preferred_network", {"extended_pan_id": xpan}) is None, xpan
        assert [item.ref for item in matching_bindings(scope, "set_thread_preferred_network", {"extended_pan_id": xpan})] == ["hf_t"]
    for refused in ({"extended_pan_id": "ffffffffffffffff"}, {}):
        assert health_call_refusal(scope, "set_thread_preferred_network", refused), refused
    assert health_call_refusal(build_scope([], frozenset(), object()), "set_thread_preferred_network", {"extended_pan_id": HOME})


async def test_the_panel_queues_the_one_stored_network_and_leaves_a_choice_to_the_agent():
    store = HealthStore()
    store.scans = [{"findings": [_no_preferred([HOME]), {**_no_preferred([GUEST, HOME]), "ref": "hf_two"}]}]
    owner = SimpleNamespace(store=store, hass=object(), data=SimpleNamespace(store=SimpleNamespace(get_pending_approvals=list)), grant_for=lambda user: object(),
                            _refuse_when_stopped=lambda: None, _queue_locks={})
    dispatch = AsyncMock(return_value=({}, "tools/call", "approval:set_thread_preferred_network:appr_9", "pending_approval"))
    with patch.object(manager_module, "_dispatch_mcp", dispatch):
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_t") == ("pending_approval", "appr_9")
        assert dispatch.await_args.args[2] == {"name": "set_thread_preferred_network", "arguments": {"extended_pan_id": HOME}}
        assert await HealthManager.async_queue_fix(owner, "admin", "hf_two") is None
    assert dispatch.await_count == 1


async def test_a_scan_offers_the_stored_networks_as_the_choices(hass: HomeAssistant, thread_home):
    from custom_components.phoenix_mcp.health import mesh

    cache, instance = _heard()
    with cache, instance:
        found = await mesh.mesh(_ctx(hass), {})
    fix = next(f for f in found if f.problem == "thread_no_preferred").fix
    assert fix == {"kind": "thread_preferred", "tool": "set_thread_preferred_network", "target": "thread",
                   "choices": sorted([GUEST, HOME])}
