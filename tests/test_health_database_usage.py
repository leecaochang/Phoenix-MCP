"""Health's database check reads Core 2026.12's database usage report and names the largest entities.

A report Core still keeps is read as it is; with none, the scan asks Core to compute one and waits
a bounded time. Only entities the Health grant reads are named, MESA Prohibited and excluded ones
never, and an entity that already writes too many rows carries its size on that finding. An engine
that reports no table sizes, an older Core without the report, and a migration give no finding.
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError, WsDispatchError
from tests.runtime_fixtures import with_health_reads

MB = 1024**2


def _row(entity_id: str | None, megabytes: float, attributes: float = 0.0, states: int = 1000) -> dict[str, Any]:
    """One entity's row as Core's report gives it."""
    return {"entity_id": entity_id, "states": states, "states_bytes": int((megabytes - attributes) * MB),
            "attributes_bytes": int(attributes * MB)}


def _usage(*rows: dict[str, Any], total_megabytes: float = 1000) -> dict[str, Any]:
    return {"generated_at": "2026-12-01T08:00:00+00:00", "duration": 3.2, "total_bytes": int(total_megabytes * MB),
            "free_bytes": 0, "wal_bytes": 0, "tables": [], "entities": list(rows), "statistics": []}


def _ctx(hass: HomeAssistant, *, unreadable: frozenset[str] = frozenset(), excluded: frozenset[str] = frozenset(),
         prohibited: frozenset[str] = frozenset()) -> SimpleNamespace:
    return SimpleNamespace(hass=hass, prohibited=prohibited, excluded_entity=lambda entity_id: entity_id in excluded,
                           readable=lambda entity_id: entity_id not in unreadable, area_name=lambda _entity_id: None)


def _heavy(hass: HomeAssistant, usage: dict[str, Any] | None, chatty: dict[str, Finding] | None = None, **ctx: Any):
    return {f.object_id: f for f in sections._heavy_entities(_ctx(hass, **ctx), usage, chatty or {})}


async def test_the_largest_entities_are_named_with_their_share(hass: HomeAssistant):
    hass.states.async_set("sensor.power_meter", "1", {"friendly_name": "Power meter"})
    found = _heavy(hass, _usage(_row("sensor.power_meter", 250, attributes=200, states=4000),
                                _row("sensor.weather", 60), _row("sensor.small", 40), _row("light.lamp", 1)))
    assert list(found) == ["sensor.power_meter", "sensor.weather"]
    meter = found["sensor.power_meter"]
    assert meter.problem == "entity_heavy" and meter.severity == "medium" and meter.name == "Power meter"
    assert meter.params == {"megabytes": 250, "percent": 25}
    assert meter.evidence == {"states": 4000, "attributes_megabytes": 200.0}
    assert meter.manual == "yaml_edit"
    assert found["sensor.weather"].severity == "low"


async def test_a_small_database_names_nothing_below_the_size_floor(hass: HomeAssistant):
    """Half of a small database is still too little to act on."""
    assert _heavy(hass, _usage(_row("sensor.weather", 40), total_megabytes=80)) == {}


async def test_hidden_prohibited_excluded_and_unknown_rows_are_never_named(hass: HomeAssistant):
    for entity_id in ("sensor.vault", "lock.front", "sensor.garage"):
        hass.states.async_set(entity_id, "1")
    found = _heavy(hass, _usage(_row("sensor.vault", 300), _row("lock.front", 300), _row("sensor.garage", 300),
                                _row(None, 300), _row("sensor.removed", 300)),
                   unreadable=frozenset({"sensor.vault"}), prohibited=frozenset({"lock.front"}),
                   excluded=frozenset({"sensor.garage"}))
    # An entity Home Assistant no longer has is named, as the chatty check names it.
    assert list(found) == ["sensor.removed"]


async def test_a_chatty_entity_carries_its_size_instead_of_a_second_finding(hass: HomeAssistant):
    chatty = Finding("database", "entity_chatty", "low", "entity", "sensor.power_meter", "Power meter",
                     params={"per_day": 5000, "keeps_statistics": True})
    assert _heavy(hass, _usage(_row("sensor.power_meter", 250)), {"sensor.power_meter": chatty}) == {}
    assert chatty.params == {"per_day": 5000, "keeps_statistics": True, "megabytes": 250, "percent": 25}
    assert chatty.evidence["states"] == 1000


async def test_an_engine_without_table_sizes_or_no_report_names_nothing(hass: HomeAssistant):
    sizeless = {"entity_id": "sensor.weather", "states": 9000, "states_bytes": None, "attributes_bytes": None}
    assert _heavy(hass, _usage(sizeless)) == {}
    assert _heavy(hass, None) == {}
    assert _heavy(hass, _usage(_row("sensor.weather", 300), total_megabytes=0)) == {}


@pytest.fixture
def ws() -> list[dict[str, Any]]:
    """Record each database usage request the check makes."""
    return []


async def test_a_kept_report_is_read_without_computing_another(hass: HomeAssistant, ws):
    async def command(_hass, kind, payload):
        ws.append(payload)
        return _usage()

    with patch.object(sections, "async_ws_command", side_effect=command):
        assert (await sections._database_usage(SimpleNamespace(hass=hass)))["total_bytes"]
    assert ws == [{}]


async def test_without_a_kept_report_core_computes_one(hass: HomeAssistant, ws):
    async def command(_hass, kind, payload):
        ws.append(payload)
        return _usage() if payload.get("refresh") else None

    with patch.object(sections, "async_ws_command", side_effect=command):
        assert await sections._database_usage(SimpleNamespace(hass=hass)) is not None
    assert ws == [{}, {"refresh": True}]


async def test_a_report_that_takes_too_long_or_cannot_run_is_not_checked_and_one_core_lacks_is_no_gap(hass: HomeAssistant):
    async def slow(_hass, kind, payload):
        if payload.get("refresh"):
            await asyncio.sleep(5)
        return None

    async def migrating(_hass, kind, payload):
        raise WsDispatchError("not while a migration runs")

    async def missing(_hass, kind, payload):
        raise WsCommandNotDispatchedError("unknown command")

    for command, gaps in ((slow, 1), (migrating, 1), (missing, 0)):
        cover = Coverage()
        ctx = with_health_reads(SimpleNamespace(hass=hass, cover=lambda _name, cover=cover: cover))
        with patch.object(sections, "async_ws_command", side_effect=command), \
             patch.object(sections, "HEALTH_DATABASE_USAGE_SECONDS", 0.05):
            assert await sections._database_usage(ctx) is None
        assert (cover.not_checked, ctx.read_everything("database")) == (gaps, not gaps)


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


async def test_cores_own_report_reaches_the_check(recorder_mock, hass: HomeAssistant, hass_admin_user):
    """On a Core with the report, the check reads Core's real answer, entity rows included."""
    from pytest_homeassistant.components.recorder.common import async_wait_recording_done

    pytest.importorskip("homeassistant.components.recorder.database_usage", reason="Core has the report from 2026.12")
    assert await async_setup_component(hass, "recorder", {})
    hass.states.async_set("sensor.weather", "1", {"forecast": "x" * 2000})
    await async_wait_recording_done(hass)
    usage = await sections._database_usage(SimpleNamespace(hass=hass))
    assert usage is not None and usage["total_bytes"] > 0
    assert any(row["entity_id"] == "sensor.weather" for row in usage["entities"])
