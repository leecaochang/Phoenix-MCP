"""Entity ID patterns in Health's exclusions: kept only in entity ID shape, matched against the whole ID."""

from __future__ import annotations

from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings, _exclusions


def test_only_entity_id_patterns_with_a_wildcard_are_kept():
    stored = _exclusions({"patterns": ["sensor.docker_*", "light.?itchen", "sensor.docker_*", "sensor.plain",
                                       "*", "Sensor.Docker_*", "sensor.a b*", "../*", "sensor." + "x" * 120 + "*", 5]})
    assert stored["patterns"] == ["light.?itchen", "sensor.docker_*"]
    assert _exclusions({})["patterns"] == []


async def test_a_pattern_matches_the_whole_entity_id(hass: HomeAssistant):
    hass.states.async_set("sensor.docker_cpu", "3")
    hass.states.async_set("sensor.my_docker_cpu", "3")
    hass.states.async_set("binary_sensor.docker_up", "on")
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), _exclusions({"patterns": ["sensor.docker_*"]}),
                      frozenset(), utcnow())
    assert ctx.excluded_entity("sensor.docker_cpu")
    assert not ctx.excluded_entity("sensor.my_docker_cpu") and not ctx.excluded_entity("binary_sensor.docker_up")
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    assert [state.entity_id for state in ctx.states("sensor")] == ["sensor.my_docker_cpu"]
