"""set_entity's sensor unit and display precision, written as the entity settings dialog writes them."""

from __future__ import annotations

import json
import uuid
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.sensor import DATA_COMPONENT, SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import UnitOfPower, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from tests.runtime_fixtures import mesa_off_store

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.const import SENSOR_DISPLAY_PRECISION_MAX
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools.restore import async_restore_version
from custom_components.phoenix_mcp.version_store import VersionStore

_GATE = "custom_components.phoenix_mcp.tools.registry._gate"


class _Reading(SensorEntity):
    """A sensor the real SensorEntity converts, so a test sees what Home Assistant shows."""

    _attr_should_poll = False

    def __init__(self, key: str, device_class: str | None, unit: str | None, value: float) -> None:
        self._attr_unique_id = key
        self._attr_name = key
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        self._attr_native_value = value
        self._attr_state_class = SensorStateClass.MEASUREMENT if unit else None


@pytest.fixture
async def sensors(hass: HomeAssistant) -> dict[str, str]:
    """Real sensors: convertible temperature and power, and three that cannot convert."""
    assert await async_setup_component(hass, "sensor", {})
    readings = {
        "temperature": _Reading("temperature", SensorDeviceClass.TEMPERATURE, UnitOfTemperature.CELSIUS, 21.456),
        "power": _Reading("power", SensorDeviceClass.POWER, UnitOfPower.WATT, 1500.0),
        "power_two": _Reading("power_two", SensorDeviceClass.POWER, UnitOfPower.WATT, 250.0),
        "plain": _Reading("plain", None, None, 3.0),
        "battery": _Reading("battery", SensorDeviceClass.BATTERY, "%", 80.0),
        "odd_power": _Reading("odd_power", SensorDeviceClass.POWER, "horsepower", 2.0),
    }
    await hass.data[DATA_COMPONENT].async_add_entities(list(readings.values()))
    await hass.async_block_till_done()
    return {key: reading.entity_id for key, reading in readings.items()}


@pytest.fixture
def light(hass: HomeAssistant) -> str:
    entry = MockConfigEntry(domain="test_integration", entry_id="lights")
    entry.add_to_hass(hass)
    entity = er.async_get(hass).async_get_or_create(
        "light", "test_integration", "lamp", config_entry=entry, suggested_object_id="lamp",
    )
    hass.states.async_set(entity.entity_id, "off")
    return entity.entity_id


def _data() -> PhoenixData:
    return PhoenixData(store=mesa_off_store(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())


def _key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="sensor-options", access_key_hash="x", created_at=utcnow(),
        created_by="test", cap_registry_write=caps.pop("cap_registry_write", "allow"),
        permissions=PermissionTree(domains={
            "sensor": PermissionNode(state="GREEN"), "light": PermissionNode(state="GREEN"),
        }),
        **caps,
    )


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _sensor_options(hass: HomeAssistant, entity_id: str) -> dict:
    """The unit and precision overrides stored; the sensor keeps keys of its own there too."""
    options = er.async_get(hass).async_get(entity_id).options.get("sensor") or {}
    return {key: value for key, value in options.items() if key in ("unit_of_measurement", "display_precision")}


async def _set(hass: HomeAssistant, data: PhoenixData, entity_id: str, changes: dict, key=None):
    return await _call_tool("set_entity", {"entity_id": entity_id, "changes": changes}, key or _key(), hass, data)


async def test_a_unit_and_precision_change_what_home_assistant_shows(hass: HomeAssistant, sensors):
    temperature = sensors["temperature"]
    registry = er.async_get(hass)
    # Keys the sensor writes for itself must survive, as the entity settings dialog keeps them.
    registry.async_update_entity_options(temperature, "sensor", {"own_key": "kept"})
    data = _data()

    content, outcome, _ = await _set(
        hass, data, temperature, {"unit_of_measurement": UnitOfTemperature.FAHRENHEIT, "display_precision": 1},
    )
    await hass.async_block_till_done()

    assert outcome == "allowed", content
    options = registry.async_get(temperature).options["sensor"]
    assert options["own_key"] == "kept"
    assert _sensor_options(hass, temperature) == {"unit_of_measurement": "°F", "display_precision": 1}
    state = hass.states.get(temperature)
    assert state.attributes["unit_of_measurement"] == "°F"
    assert float(state.state) == pytest.approx(70.6208)
    body = _body(content)
    updated = body["updated"]
    assert updated["unit_of_measurement"] == "°F" and updated["display_precision"] == 1
    assert "Long-term statistics keep the unit" in body["statistics_note"]
    record = data.versions.list_for("entity", temperature)[0]
    assert record.before["unit_of_measurement"] is None and record.before["display_precision"] is None
    assert record.after["unit_of_measurement"] == "°F" and record.after["display_precision"] == 1


async def test_null_restores_the_default_and_drops_empty_options(hass: HomeAssistant, sensors):
    power = sensors["power"]
    data = _data()
    await _set(hass, data, power, {"unit_of_measurement": "kW", "display_precision": 3})
    await hass.async_block_till_done()
    assert hass.states.get(power).attributes["unit_of_measurement"] == "kW"

    content, outcome, _ = await _set(hass, data, power, {"unit_of_measurement": None, "display_precision": None})
    await hass.async_block_till_done()

    assert outcome == "allowed", content
    assert _sensor_options(hass, power) == {}
    state = hass.states.get(power)
    assert state.attributes["unit_of_measurement"] == "W" and float(state.state) == 1500.0


async def test_restore_brings_back_the_previous_unit(hass: HomeAssistant, sensors):
    power = sensors["power"]
    data = _data()
    await _set(hass, data, power, {"unit_of_measurement": "kW"})
    await _set(hass, data, power, {"unit_of_measurement": "MW", "display_precision": 4})
    await hass.async_block_till_done()
    latest = data.versions.list_for("entity", power)[0]

    _result, outcome, _ = await async_restore_version(latest, "admin-1", hass, data, side="before")
    await hass.async_block_till_done()

    assert outcome == "allowed", _result
    assert _sensor_options(hass, power) == {"unit_of_measurement": "kW"}
    assert hass.states.get(power).attributes["unit_of_measurement"] == "kW"


@pytest.mark.parametrize(
    ("sensor", "unit", "message"),
    [
        ("plain", "kW", "has no device class from its integration"),
        ("battery", "%", "cannot convert the unit of battery sensors"),
        ("odd_power", "kW", "reports its readings in horsepower, which Home Assistant cannot convert"),
        ("temperature", "kWh", "cannot show kWh. Allowed units: K, °C, °F."),
        ("temperature", "", "unit_of_measurement must be a unit"),
        ("temperature", 5, "unit_of_measurement must be string or null"),
    ],
    ids=["no_device_class", "no_converter", "incompatible_native_unit", "unit_of_another_class",
         "empty_unit", "number_as_unit"],
)
async def test_a_unit_the_sensor_would_ignore_is_refused(hass: HomeAssistant, sensors, sensor, unit, message):
    entity_id = sensors[sensor]
    content, outcome, _ = await _set(hass, _data(), entity_id, {"unit_of_measurement": unit})

    assert outcome == "invalid_request" and content.get("isError")
    assert message in content["content"][0]["text"]
    assert _sensor_options(hass, entity_id) == {}


async def test_a_device_class_override_does_not_make_a_unit_convertible(hass: HomeAssistant, sensors):
    plain = sensors["plain"]
    er.async_get(hass).async_update_entity(plain, device_class=SensorDeviceClass.POWER)
    content, outcome, _ = await _set(hass, _data(), plain, {"unit_of_measurement": "kW"})
    assert outcome == "invalid_request"
    assert "A device_class override does not change that." in content["content"][0]["text"]


async def test_a_sensor_without_a_state_is_judged_by_its_registry_unit(hass: HomeAssistant, sensors):
    power = sensors["power"]
    hass.states.async_remove(power)
    content, outcome, _ = await _set(hass, _data(), power, {"unit_of_measurement": "kW"})
    assert outcome == "allowed", content
    assert _sensor_options(hass, power) == {"unit_of_measurement": "kW"}


async def test_a_stored_unit_sent_again_is_not_judged_again(hass: HomeAssistant, sensors):
    odd = sensors["odd_power"]
    er.async_get(hass).async_update_entity_options(odd, "sensor", {"unit_of_measurement": "kW"})
    content, outcome, _ = await _set(hass, _data(), odd, {"unit_of_measurement": "kW", "display_precision": 0})
    assert outcome == "allowed", content
    assert _sensor_options(hass, odd) == {"unit_of_measurement": "kW", "display_precision": 0}
    # The unit did not change, so there is nothing to say about statistics.
    assert "statistics_note" not in _body(content)


@pytest.mark.parametrize(
    "precision", [-1, SENSOR_DISPLAY_PRECISION_MAX + 1, 1.5, True, "2"],
    ids=["negative", "above_dialog", "fraction", "boolean", "string"],
)
async def test_a_bad_precision_is_refused(hass: HomeAssistant, sensors, precision):
    temperature = sensors["temperature"]
    content, outcome, _ = await _set(hass, _data(), temperature, {"display_precision": precision})
    assert outcome == "invalid_request"
    # The published schema refuses these first; the tool's own check guards approvals and restores.
    assert "display_precision must be" in content["content"][0]["text"]
    assert _sensor_options(hass, temperature) == {}


@pytest.mark.parametrize("changes", [{"unit_of_measurement": "kW"}, {"display_precision": 1}])
async def test_only_sensors_take_a_unit_or_precision(hass: HomeAssistant, light, changes):
    content, outcome, _ = await _set(hass, _data(), light, changes)
    assert outcome == "invalid_request"
    assert "Only sensors have a unit and display precision" in content["content"][0]["text"]
    assert er.async_get(hass).async_get(light).options.get("sensor") is None


async def test_read_access_cannot_change_a_unit(hass: HomeAssistant, sensors):
    power = sensors["power"]
    key = _key()
    key.permissions = PermissionTree(domains={"sensor": PermissionNode(state="YELLOW")})
    content, outcome, _ = await _set(hass, _data(), power, {"unit_of_measurement": "kW"}, key)
    assert outcome == "denied" and "Read-only access" in content["content"][0]["text"]
    assert _sensor_options(hass, power) == {}


async def test_the_approval_preview_shows_unit_and_precision_before_and_after(hass: HomeAssistant, sensors):
    temperature = sensors["temperature"]
    captured: dict = {}

    async def gate(cap, key, hass_, data, **kwargs):
        captured.update(await kwargs["diff"]())
        return {"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "set_entity"

    with patch(_GATE, side_effect=gate):
        _content, outcome, _ = await _set(
            hass, _data(), temperature, {"unit_of_measurement": "K", "display_precision": 2},
            _key(cap_registry_write="confirm"),
        )

    assert outcome == "pending_approval"
    assert captured["preview"]["unit_of_measurement"] == {"before": None, "after": "K"}
    assert captured["preview"]["display_precision"] == {"before": None, "after": 2}
    assert "unit_of_measurement" in captured["summary"] and "display_precision" in captured["summary"]
    assert _sensor_options(hass, temperature) == {}


async def test_a_batch_converts_the_sensors_that_can_and_refuses_the_rest(hass: HomeAssistant, sensors):
    power, power_two, temperature = sensors["power"], sensors["power_two"], sensors["temperature"]
    data = _data()

    content, outcome, resource = await _call_tool(
        "set_entity",
        {"entity_ids": [power, power_two, temperature], "changes": {"unit_of_measurement": "kW", "display_precision": 2}},
        _key(), hass, data,
    )
    await hass.async_block_till_done()

    assert outcome == "allowed" and resource == "entities:2", content
    assert "Long-term statistics keep the unit" in _body(content)["statistics_note"]
    rows = _body(content)["entities"]
    assert rows[:2] == [
        {"entity_id": power, "changed": {"unit_of_measurement": "kW", "display_precision": 2}},
        {"entity_id": power_two, "changed": {"unit_of_measurement": "kW", "display_precision": 2}},
    ]
    assert rows[2]["entity_id"] == temperature and "cannot show kW" in rows[2]["refused"]
    assert hass.states.get(power_two).attributes["unit_of_measurement"] == "kW"
    assert float(hass.states.get(power_two).state) == 0.25
    assert _sensor_options(hass, temperature) == {}


async def test_a_batch_preview_shows_each_sensor_before_and_after(hass: HomeAssistant, sensors):
    power, power_two = sensors["power"], sensors["power_two"]
    er.async_get(hass).async_update_entity_options(power, "sensor", {"display_precision": 1})
    captured: dict = {}

    async def gate(cap, key, hass_, data, **kwargs):
        captured.update(await kwargs["diff"]())
        return {"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "set_entity"

    with patch(_GATE, side_effect=gate):
        await _call_tool(
            "set_entity", {"entity_ids": [power, power_two], "changes": {"display_precision": 0}},
            _key(cap_registry_write="confirm"), hass, _data(),
        )

    rows = {row["entity_id"]: row for row in captured["preview"]["entities"]}
    assert rows[power]["display_precision"] == {"before": 1, "after": 0}
    assert rows[power_two]["display_precision"] == {"before": None, "after": 0}
    assert "display_precision" in captured["summary"]


async def test_a_batch_refuses_a_bad_precision_once(hass: HomeAssistant, sensors):
    content, outcome, _ = await _call_tool(
        "set_entity", {"entity_ids": [sensors["power"], sensors["power_two"]], "changes": {"display_precision": -2}},
        _key(), hass, _data(),
    )
    assert outcome == "invalid_request" and content.get("isError")
    text = content["content"][0]["text"]
    assert text.count("display_precision must be") == 1
    assert sensors["power"] not in text


async def test_describe_entity_reports_a_sensors_overrides(hass: HomeAssistant, sensors):
    power = sensors["power"]
    er.async_get(hass).async_update_entity_options(power, "sensor", {"unit_of_measurement": "kW"})
    content, outcome, _ = await _call_tool(
        "describe_entity", {"entity_id": power}, _key(cap_search="allow"), hass, _data(),
    )
    assert outcome == "allowed", content
    registry = _body(content)["registry"]
    assert registry["unit_of_measurement"] == "kW" and registry["display_precision"] is None
