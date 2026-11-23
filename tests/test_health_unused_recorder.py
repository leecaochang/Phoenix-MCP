"""Unused helpers need a real Recorder answer: how many different values a helper held in a window.

A restart writes the same state again, and unknown or unavailable are nobody's doing, so neither
counts as a change; a second real value does.
"""

from __future__ import annotations

from datetime import timedelta

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
from pytest_homeassistant.components.recorder.common import async_wait_recording_done
import pytest

from custom_components.phoenix_mcp.recorder_queries import count_distinct_states


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


async def test_a_restart_writing_the_same_value_is_not_a_change(recorder_mock, hass: HomeAssistant):
    now = utcnow()

    def at(days: float) -> float:
        return (now - timedelta(days=days)).timestamp()

    hass.states.async_set("input_boolean.idle", "off", timestamp=at(5))
    hass.states.async_set("input_boolean.idle", "off", force_update=True, timestamp=at(2))
    hass.states.async_set("input_boolean.idle", "unavailable", timestamp=at(1.5))
    hass.states.async_set("input_boolean.used", "off", timestamp=at(5))
    hass.states.async_set("input_boolean.used", "on", timestamp=at(3))
    await async_wait_recording_done(hass)
    from homeassistant.components.recorder import get_instance

    counts = await get_instance(hass).async_add_executor_job(
        count_distinct_states, hass, ["input_boolean.idle", "input_boolean.used", "input_boolean.none"], now - timedelta(days=10))
    assert counts == {"input_boolean.idle": 1, "input_boolean.used": 2}
