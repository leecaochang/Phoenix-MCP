"""States and attributes an entity can never have, named by automations and scripts.

A state is judged only where its set is closed; an attribute only when the entity has not held it,
now or in a recorded history that shows it in two states at least. Real Core and a real recorder.
"""

from __future__ import annotations

from datetime import timedelta
import os
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
import yaml

from custom_components.phoenix_mcp.health import value_checks
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


def _ctx(hass: HomeAssistant, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), {}, prohibited, utcnow() + timedelta(seconds=1))
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return ctx


def _automations(hass: HomeAssistant, automations: list[dict]) -> None:
    with open(os.path.join(hass.config.config_dir, "automations.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump(automations, handle)
    for config in automations:
        hass.states.async_set(f"automation.{config['id']}", "on", {"id": config["id"]})


def test_state_spots_read_triggers_and_conditions_as_core_does():
    config = {"triggers": [{"trigger": "state", "entity_id": ["Light.Porch"], "to": True, "from": ["off", "{{ x }}"]},
                           {"trigger": "numeric_state", "entity_id": "sensor.t", "attribute": "temp", "above": 1}],
              "conditions": [{"condition": "state", "entity_id": "lock.door", "state": "Locked", "enabled": False}],
              "actions": [{"action": "x.y", "data": {"entity_id": "light.a", "to": "on"}}]}
    assert list(value_checks.state_spots(config)) == [
        ("config.triggers[0].to", "light.porch", None, "True"),
        ("config.triggers[0].from[0]", "light.porch", None, "off"),
        ("config.triggers[1].attribute", "sensor.t", "temp", None)]


async def test_a_state_never_taken_and_an_attribute_never_held(recorder_mock, hass: HomeAssistant):
    assert await async_setup_component(hass, "input_select", {"input_select": {"mode": {"options": ["Home", "Away"]}}})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"guest": {}}})
    await hass.async_block_till_done()
    hass.states.async_set("light.porch", "on", {"brightness": 200})
    hass.states.async_set("light.porch", "off", {})
    hass.states.async_set("light.shed", "off", {})
    hass.states.async_set("sensor.outside", "12", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.outside", "13", {"unit_of_measurement": "°C"})
    await async_wait_recording_done(hass)
    _automations(hass, [{"id": "a1", "alias": "Evening", "triggers": [
        {"trigger": "state", "entity_id": "input_select.mode", "to": ["Away", "Holiday"]},
        {"trigger": "state", "entity_id": "input_boolean.guest", "to": True, "from": "unavailable"},
        {"trigger": "state", "entity_id": "sensor.outside", "to": "20"},
        {"trigger": "state", "entity_id": "light.porch", "attribute": "brightness"},
        {"trigger": "state", "entity_id": "light.shed", "attribute": "brightness"},
        {"trigger": "numeric_state", "entity_id": "sensor.outside", "attribute": "humidity", "above": 50},
        {"trigger": "state", "entity_id": "light.gone", "to": "On"}]}])
    found = {f.problem: f for f in await value_checks.value_findings(_ctx(hass))}
    assert sorted(found) == ["attribute_unknown", "state_value_impossible"]
    # A sensor's states are open; "unavailable" is always possible; a gone entity is another finding's.
    assert found["state_value_impossible"].evidence["refs"] == [
        {"path": "config.triggers[0].to[1]", "kind": "state", "entity": "input_select.mode", "id": "Holiday"},
        {"path": "config.triggers[1].to", "kind": "state", "entity": "input_boolean.guest", "id": "True"}]
    # The porch light held brightness while on; the shed light never changed, so nothing is proved.
    assert found["attribute_unknown"].evidence["refs"] == [
        {"path": "config.triggers[5].attribute", "kind": "attribute", "entity": "sensor.outside", "id": "humidity"}]
    assert all(f.severity == "medium" and f.object_id == "a1" for f in found.values())


async def test_a_hidden_entity_and_a_switched_off_automation_are_left_alone(recorder_mock, hass: HomeAssistant):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"guest": {}}})
    await hass.async_block_till_done()
    _automations(hass, [{"id": "a1", "alias": "Guest", "triggers": [
        {"trigger": "state", "entity_id": "input_boolean.guest", "to": "yes"}]}])
    assert await value_checks.value_findings(_ctx(hass, frozenset({"input_boolean.guest"}))) == []
    hass.states.async_set("automation.a1", "off", {"id": "a1"})
    assert await value_checks.value_findings(_ctx(hass)) == []
