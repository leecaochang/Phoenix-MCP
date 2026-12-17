"""A radio is judged by its integration's config entry, not by its loaded component.

Home Assistant keeps a component loaded after its entry is disabled or unloaded, until it restarts.
Each radio is tried disabled, ignored, retrying, failed and loaded, with the component loaded
throughout, on the network read, the device read, the network map and Health's mesh checks.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.config_entries import SOURCE_IGNORE, ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp import matter_radio, radio, radio_entry
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import mesh
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from tests.runtime_fixtures import load_radio, settings_store, with_health_reads

# Each integration with the protocol it reports, the identifier of one of its devices and its map's arguments.
RADIOS = {
    "zha": ("zigbee", ("zha", "00:0d:6f:00:0a:90:00:11"), {"network": "zigbee", "backend": "zha"}),
    "mqtt": ("zigbee", ("mqtt", "zigbee2mqtt_0x00124b0000000001"), {"network": "zigbee", "backend": "z2m"}),
    "zwave_js": ("zwave", ("zwave_js", "3245146787-5"), {"network": "zwave"}),
    "matter": ("matter", ("matter", "deviceid_0000000000000001-0000000000000005-MatterNodeDevice"), {"network": "matter"}),
}
UNLOADED = {
    ConfigEntryState.SETUP_RETRY: "keeps retrying",
    ConfigEntryState.SETUP_ERROR: "(state: setup_error)",
    ConfigEntryState.NOT_LOADED: "(state: not_loaded)",
    ConfigEntryState.SETUP_IN_PROGRESS: "still starting",
}


@pytest.fixture(params=RADIOS)
def home(request, hass: HomeAssistant, monkeypatch) -> SimpleNamespace:
    """One radio with a running integration and one plug; every read of a radio is recorded."""
    domain = request.param
    protocol, identifier, scan = RADIOS[domain]
    entry = MockConfigEntry(domain=domain)
    entry.add_to_hass(hass)
    load_radio(hass, domain)
    devices = dr.async_get(hass)
    if domain == "mqtt":
        devices.async_get_or_create(config_entry_id=entry.entry_id, name="Bridge",
                                    identifiers={("mqtt", "zigbee2mqtt_bridge_0x00124b00ffffffff")})
    device = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={identifier}, name="Plug")
    row = er.async_get(hass).async_get_or_create("switch", domain, "plug", device_id=device.id, config_entry=entry)
    hass.states.async_set(row.entity_id, "on")
    sent: list[str] = []

    def recorder(result):
        async def send(_hass, name, *_args, **_kwargs):
            sent.append(name)
            return result
        return send

    monkeypatch.setattr(radio, "async_ws_command", recorder({}))
    monkeypatch.setattr(matter_radio, "async_ws_command", recorder({}))
    monkeypatch.setattr(radio, "async_z2m_retained", recorder({}))
    monkeypatch.setattr(radio, "zha_cached_topology", lambda *_args: sent.append("zha") or {"nodes": [], "links": []})
    monkeypatch.setattr(radio, "zha_backup_times", lambda _hass: [utcnow()])
    return SimpleNamespace(domain=domain, protocol=protocol, scan=scan, entry=entry, device=device, sent=sent)


def _key(**caps: str) -> AccessKeyRecord:
    return AccessKeyRecord(
        id="radio", name="Radio", access_key_hash="x", created_at=utcnow(), created_by="test",
        permissions=PermissionTree(domains={"switch": PermissionNode(state="GREEN")}),
        **{"cap_diagnostics": "allow", "cap_radio_write": "confirm", **caps})


def _data() -> PhoenixData:
    return PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())


async def _call(hass: HomeAssistant, tool: str, args: dict) -> tuple[str, str]:
    result = await _call_tool(tool, args, _key(), hass, _data())
    return result[0]["content"][0]["text"], result[1]


async def _health(hass: HomeAssistant) -> tuple[list, Coverage]:
    covers: dict[str, Coverage] = {}
    entities, devices = er.async_get(hass), dr.async_get(hass)

    def device_of(entity_id: str):
        row = entities.async_get(entity_id)
        return devices.async_get(row.device_id) if row is not None and row.device_id else None

    ctx = with_health_reads(SimpleNamespace(
        hass=hass, now=utcnow(), device_of=device_of, excluded_integration=lambda _domain: False,
        states=lambda: hass.states.async_all(), device_name=lambda device: device.name,
        cover=lambda name: covers.setdefault(name, Coverage())))
    return await mesh.mesh(ctx, {}), covers["radio"]


async def _networks(hass: HomeAssistant) -> dict:
    text, outcome = await _call(hass, "get_radio_network", {})
    assert outcome == "allowed"
    return json.loads(text)


async def test_a_loaded_radio_is_read(hass: HomeAssistant, home):
    """The control: with its entry loaded, the radio answers and nothing calls it unavailable."""
    assert radio_entry.problem(hass, home.domain) is None
    networks = await _networks(hass)
    assert home.protocol not in networks["absent"]
    assert not any("integration" in str(row.get("error")) for row in networks["networks"])
    if home.domain != "zwave_js":  # its network is read from objects, not by a command
        assert home.sent
    _found, cover = await _health(hass)
    assert cover.status == "scanned" and cover.checked > 0


@pytest.mark.parametrize("state", UNLOADED)
async def test_an_unloaded_radio_names_its_state_and_is_never_asked(hass: HomeAssistant, home, state):
    home.entry.mock_state(hass, state)
    try:
        (row,) = (await _networks(hass))["networks"]
        assert row["protocol"] == home.protocol and UNLOADED[state] in row["error"]
        assert set(row) <= {"protocol", "backend", "error"}
        for tool, args in (("get_radio_device", {"device_id": home.device.id}),
                           ("reinterview_radio_device", {"device_id": home.device.id}),
                           ("scan_radio_network", home.scan)):
            text, outcome = await _call(hass, tool, args)
            assert outcome == "invalid_request" and UNLOADED[state] in text, tool
        found, cover = await _health(hass)
        assert found == [] and cover.checked == 0 and cover.not_checked == 1
        assert home.sent == []
    finally:
        home.entry.mock_state(hass, ConfigEntryState.LOADED)


async def test_a_disabled_radio_is_no_radio(hass: HomeAssistant, home):
    await hass.config_entries.async_set_disabled_by(home.entry.entry_id, ConfigEntryDisabler.USER)
    assert home.domain in hass.config.components
    networks = await _networks(hass)
    assert networks["networks"] == [] and home.protocol in networks["absent"]
    text, outcome = await _call(hass, "scan_radio_network", home.scan)
    assert outcome == "invalid_request" and "available" in text
    assert "is disabled in Home Assistant" in str(radio_entry.problem(hass, home.domain))
    found, cover = await _health(hass)
    assert found == [] and (cover.status, cover.reason) == ("skipped", "no_radio")
    assert home.sent == []


@pytest.mark.parametrize("domain", RADIOS)
async def test_an_ignored_discovery_is_no_radio(hass: HomeAssistant, domain):
    MockConfigEntry(domain=domain, source=SOURCE_IGNORE).add_to_hass(hass)
    assert not radio_entry.present(hass, domain)
    assert "not set up" in str(radio_entry.problem(hass, domain))


async def test_a_second_z_wave_entry_that_is_down_is_named_beside_the_first(hass: HomeAssistant):
    """Z-Wave JS allows several networks: one that is down must not vanish behind one that is up."""
    load_radio(hass, "zwave_js")
    down = MockConfigEntry(domain="zwave_js", state=ConfigEntryState.SETUP_RETRY)
    down.add_to_hass(hass)
    rows = (await _networks(hass))["networks"]
    assert [row["protocol"] for row in rows] == ["zwave", "zwave"]
    assert "error" not in rows[0] and rows[1]["error"] == radio_entry.RETRYING["zwave_js"]
