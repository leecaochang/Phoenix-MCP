"""repair_statistic against a real Recorder: adjust, clear and relabel, approval, scope, MESA and restore."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from datetime import datetime, timedelta
import json
import logging
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN, STATISTIC_REPAIR_BINDING
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools import statistics_repair
from custom_components.phoenix_mcp.tools.restore import async_restore_version

METER = "sensor.meter"
_GATE = "custom_components.phoenix_mcp.tools.statistics_repair._gate"
_KWH = {"unit_of_measurement": "kWh", "device_class": "energy", "state_class": "total_increasing"}


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


@pytest.fixture(autouse=True)
def quiet_sql_engine() -> Iterator[None]:
    logger = logging.getLogger("sqlalchemy.engine")
    level = logger.level
    logger.setLevel(logging.WARNING)
    yield
    logger.setLevel(level)


def _key(*, cap: str = "allow", state: str = "GREEN", pass_through: bool = False) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="stats", access_key_hash="x", created_at=dt_util.utcnow(), created_by="u",
        cap_statistics_write=cap, pass_through=pass_through,
        permissions=PermissionTree(domains={"sensor": PermissionNode(state=state)}))


async def _data(hass: HomeAssistant, mesa_mode: str = "off") -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode=mesa_mode)
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=await async_setup_mesa(hass, mesa_mode))
    hass.data[DOMAIN] = data
    return data


async def _meter(hass: HomeAssistant, attributes: dict | None = None, *, state: bool = True,
                 unit: str = "kWh", unit_class: str = "energy") -> datetime:
    """Four hourly rows for sensor.meter with sums 0, 10, 1000, 1010: a spike of 990 at the third hour."""
    from homeassistant.components.recorder.models import StatisticMeanType
    from homeassistant.components.recorder.statistics import async_import_statistics

    assert await async_setup_component(hass, "sensor", {})
    start = dt_util.utcnow().replace(minute=0, second=0, microsecond=0) - timedelta(hours=6)
    if state:
        hass.states.async_set(METER, "1", _KWH if attributes is None else attributes)
    async_import_statistics(hass, {
        "mean_type": StatisticMeanType.NONE, "has_sum": True, "name": None, "source": "recorder",
        "statistic_id": METER, "unit_class": unit_class, "unit_of_measurement": unit,
    }, [{"start": start + timedelta(hours=i), "state": value, "sum": value} for i, value in enumerate((0, 10, 1000, 1010))])
    await async_wait_recording_done(hass)
    return start


async def _sums(hass: HomeAssistant, start: datetime) -> list[float]:
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import statistics_during_period

    await async_wait_recording_done(hass)
    rows = await get_instance(hass).async_add_executor_job(
        statistics_during_period, hass, start, None, {METER}, "hour", None, {"sum"})
    return [row["sum"] for row in rows.get(METER, [])]


async def _call(hass, args, key=None, data=None):
    return await _call_tool("repair_statistic", args, key or _key(), hass, data or await _data(hass), "r", None)


def _body(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _adjust(start: datetime, hours: int = 2, amount: float = -990) -> dict:
    return {"statistic_id": METER, "operation": "adjust_sum",
            "start_time": (start + timedelta(hours=hours)).isoformat(), "adjustment": amount}


async def test_adjust_sum_removes_a_spike_and_records_history(recorder_mock, hass):
    start = await _meter(hass)
    data = await _data(hass)

    content, outcome, _ = await _call(hass, _adjust(start), data=data)

    body = _body(content)
    assert outcome == "allowed", body
    assert body["status"] == "verified" and body["sum"] == {"before": 1000, "after": 10}
    assert await _sums(hass, start) == [0, 10, 10, 20]
    record = data.versions.list_recent()[0]
    assert record.resource_type == "statistic" and record.action == "edit"
    assert record.before["sum"] == 1000 and record.after["sum"] == 10
    assert data.config_recovery.get(body["recovery_id"])["phase"] == "verified"


async def test_restoring_the_before_side_puts_the_sum_back(recorder_mock, hass, hass_admin_user):
    start = await _meter(hass)
    data = await _data(hass)
    await _call(hass, _adjust(start), data=data)

    record = data.versions.list_recent()[0]
    content, outcome, _ = await async_restore_version(record, hass_admin_user.id, hass, data, side="before")

    assert outcome == "allowed", content
    assert await _sums(hass, start) == [0, 10, 1000, 1010]
    assert data.versions.list_recent()[0].action == "rollback"


async def test_a_confirm_key_waits_and_a_changed_statistic_refuses_the_approval(recorder_mock, hass):
    start = await _meter(hass)
    data = await _data(hass)
    key = _key(cap="confirm")
    gate = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "a"))
    with patch(_GATE, gate):
        _content, outcome, _ = await _call(hass, _adjust(start), key, data)
    assert outcome == "pending_approval"
    saved = gate.await_args.kwargs["args"]
    preview = gate.await_args.kwargs["diff"]()["preview"]
    assert preview["sum"] == {"before": 1000, "after": 10} and preview["unit"] == "kWh"
    assert await _sums(hass, start) == [0, 10, 1000, 1010]

    # Someone fixes it in Home Assistant first: the reviewed sum no longer holds.
    from homeassistant.components.recorder import get_instance
    get_instance(hass).async_adjust_statistics(METER, start + timedelta(hours=2), -5, "kWh")
    await async_wait_recording_done(hass)
    content, outcome, _ = await async_execute_approved_tool("repair_statistic", saved, key, hass, data)
    assert outcome == "invalid_request" and "changed after this was reviewed" in content["content"][0]["text"]
    assert await _sums(hass, start) == [0, 10, 995, 1005]


async def test_an_approved_adjustment_applies(recorder_mock, hass):
    start = await _meter(hass)
    data = await _data(hass)
    key = _key(cap="confirm")
    gate = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "a"))
    with patch(_GATE, gate):
        await _call(hass, _adjust(start), key, data)
    saved = gate.await_args.kwargs["args"]
    assert isinstance(saved[STATISTIC_REPAIR_BINDING], str)

    content, outcome, _ = await async_execute_approved_tool("repair_statistic", saved, key, hass, data)

    assert outcome == "allowed", content
    assert await _sums(hass, start) == [0, 10, 10, 20]


async def test_an_unexpected_failure_after_dispatch_is_uncertain_and_logged(recorder_mock, hass, caplog):
    """The agent reads an unknown outcome; the log names the failure's type but never its text."""
    start = await _meter(hass)
    data = await _data(hass)
    caplog.set_level(logging.DEBUG, logger="custom_components.phoenix_mcp")
    with patch.object(statistics_repair, "_dispatch", AsyncMock(side_effect=RuntimeError("recorder exploded"))):
        content, _outcome, _ = await _call(hass, _adjust(start), data=data)
    assert _body(content)["status"] == "unknown"
    ours = [record.getMessage() for record in caplog.records if record.name.startswith("custom_components.phoenix_mcp")]
    assert any("RuntimeError" in line for line in ours), ours
    assert not any("recorder exploded" in line for line in ours)


async def test_clear_needs_an_issue_core_reports(recorder_mock, hass):
    start = await _meter(hass)
    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"})
    assert outcome == "invalid_request" and "reports no issue" in content["content"][0]["text"]
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_clear_saves_the_rows_and_restore_imports_them(recorder_mock, hass, hass_admin_user):
    """A meter whose state lost its state_class: Core reports state_class_removed, whose fix is deleting."""
    start = await _meter(hass, {"unit_of_measurement": "kWh", "device_class": "energy"})
    data = await _data(hass)

    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"}, data=data)

    body = _body(content)
    assert outcome == "allowed", body
    assert body["rows_saved"] == 4 and await _sums(hass, start) == []
    record = data.versions.list_recent()[0]
    assert record.action == "delete" and record.after is None and record.before["copy"] == body["recovery_id"]
    assert len(data.config_recovery.get(body["recovery_id"])["before"]["rows"]) == 4

    content, outcome, _ = await async_restore_version(record, hass_admin_user.id, hass, data, side="before")
    assert outcome == "allowed", content
    assert _body(content)["rows_imported"] == 4
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_a_copy_too_large_to_keep_refuses_the_delete(recorder_mock, hass):
    start = await _meter(hass, {"unit_of_measurement": "kWh", "device_class": "energy"})
    with patch.object(statistics_repair, "CONFIG_RECOVERY_MAX_BYTES", 100):
        content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"})
    assert outcome == "invalid_request" and "Developer Tools > Statistics" in content["content"][0]["text"]
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_set_unit_relabels_only_for_a_reported_unit_change_and_restores(recorder_mock, hass, hass_admin_user):
    start = await _meter(hass, {"unit_of_measurement": "W", "device_class": "power", "state_class": "measurement"})
    data = await _data(hass)

    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "set_unit"}, data=data)

    body = _body(content)
    assert outcome == "allowed", body
    assert body["unit_of_measurement"] == {"before": "kWh", "after": "W"}
    assert await _sums(hass, start) == [0, 10, 1000, 1010]
    record = data.versions.list_recent()[0]
    content, outcome, _ = await async_restore_version(record, hass_admin_user.id, hass, data, side="before")
    assert outcome == "allowed", content
    from homeassistant.components.recorder import get_instance
    from homeassistant.components.recorder.statistics import get_metadata
    meta = await get_instance(hass).async_add_executor_job(lambda: get_metadata(hass, statistic_ids={METER}))
    assert meta[METER][1]["unit_of_measurement"] == "kWh" and meta[METER][1]["unit_class"] == "energy"


async def test_set_unit_without_a_unit_issue_is_refused(recorder_mock, hass):
    await _meter(hass)
    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "set_unit"})
    assert outcome == "invalid_request" and "no unit change" in content["content"][0]["text"]


@pytest.mark.parametrize(("state", "outcome", "text"), [
    ("YELLOW", "denied", "Read-only access"),
    ("RED", "not_found", "Statistic not found."),
])
async def test_scope_needs_write_on_the_entity(recorder_mock, hass, state, outcome, text):
    start = await _meter(hass)
    content, got, _ = await _call(hass, _adjust(start), _key(state=state))
    assert got == outcome and text in content["content"][0]["text"]
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_an_orphaned_statistic_needs_a_pass_through_key(recorder_mock, hass):
    """No state and no registry entry: Core reports no_state, and no scope can name it."""
    start = await _meter(hass, state=False)

    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"})
    assert outcome == "not_found", content

    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"}, _key(pass_through=True))
    assert outcome == "allowed", content
    assert await _sums(hass, start) == []


async def test_a_disabled_entity_is_repaired_under_ordinary_scope(recorder_mock, hass):
    """A disabled entity has no state but keeps its registry entry, so WRITE on it decides."""
    start = await _meter(hass, state=False)
    entry = MockConfigEntry(domain="test")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "test", "meter", suggested_object_id="meter",
                                           config_entry=entry, disabled_by=er.RegistryEntryDisabler.USER)

    content, outcome, _ = await _call(hass, _adjust(start), _key(state="RED"))
    assert outcome == "not_found", content
    content, outcome, _ = await _call(hass, _adjust(start), _key())
    assert outcome == "allowed", content
    assert await _sums(hass, start) == [0, 10, 10, 20]


@pytest.mark.parametrize(("args", "text"), [
    ({"operation": "adjust_sum", "start_time": "2026-01-01T00:30:00+00:00", "adjustment": 1}, "start of an hour"),
    ({"operation": "adjust_sum", "start_time": "2020-01-01T00:00:00+00:00", "adjustment": 1}, "no hourly row"),
    ({"operation": "adjust_sum", "start_time": "2020-01-01T00:00:00+00:00", "adjustment": 0}, "must not be zero"),
    ({"operation": "clear", "adjustment": 5}, "applies only to adjust_sum"),
    ({"operation": "adjust_sum"}, "needs start_time and adjustment"),
])
async def test_malformed_repairs_are_refused_before_anything_changes(recorder_mock, hass, args, text):
    start = await _meter(hass)
    content, outcome, _ = await _call(hass, {"statistic_id": METER, **args})
    assert outcome == "invalid_request" and text in content["content"][0]["text"], content
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_an_adjustment_in_a_unit_core_cannot_convert_is_refused(recorder_mock, hass):
    start = await _meter(hass)
    content, outcome, _ = await _call(hass, {**_adjust(start), "unit": "W"})
    assert outcome == "invalid_request" and "unit must be kWh" in content["content"][0]["text"]


async def test_an_adjustment_in_a_convertible_unit_is_converted_by_core(recorder_mock, hass):
    start = await _meter(hass)
    content, outcome, _ = await _call(hass, {**_adjust(start, amount=-990000), "unit": "Wh"})
    assert outcome == "allowed", content
    assert await _sums(hass, start) == [0, 10, 10, 20]


def _profile(key: str, mode: str) -> SemanticProfile:
    return SemanticProfile.from_dict(
        key, {"semantic_profile": {"operational_boundaries": {"control_mode": mode, "control_reason": "Meter"}}},
        default_origin=MetadataOrigin.USER)


async def test_mesa_prohibited_blocks_and_confirm_asks(recorder_mock, hass):
    start = await _meter(hass)
    data = await _data(hass, "enforced")
    data.mesa.store.set(METER, _profile(METER, "prohibited"))
    content, outcome, _ = await _call(hass, _adjust(start), data=data)
    assert outcome == "denied" and "MESA blocked" in content["content"][0]["text"]

    data.mesa.store.set(METER, _profile(METER, "confirm"))
    create = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "a"))
    with patch("custom_components.phoenix_mcp.tools.statistics_repair._create_registry_mesa_approval", create):
        _content, outcome, _ = await _call(hass, _adjust(start), data=data)
    assert outcome == "pending_approval" and create.await_args.kwargs["cap_name"] == "cap_statistics_write"
    assert await _sums(hass, start) == [0, 10, 1000, 1010]


async def test_the_approval_page_names_a_stateless_statistic_mesa_warns_about(recorder_mock, hass):
    """A statistic with no state is no entity the key can read, so the agent's MESA text hides it;
    the administrator's approval page names it (reported from the Approvals workspace)."""
    await _meter(hass, state=False)
    data = await _data(hass, "advisory")
    data.mesa.store.set(METER, _profile(METER, "confirm"))
    gate = AsyncMock(return_value=({"content": [{"type": "text", "text": "{}"}]}, "pending_approval", "a"))
    with patch(_GATE, gate):
        _content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"},
                                           _key(cap="confirm", pass_through=True), data)
    assert outcome == "pending_approval"
    mesa = gate.await_args.kwargs["diff"]()["preview"]["mesa"]
    assert mesa["warnings"] == [f"{METER}: this action is marked 'confirm' by MESA; proceeding because MESA is in "
                                "advisory mode (it would require admin approval under enforced mode)."]
    assert "<redacted" not in json.dumps(mesa)


async def test_without_the_recorder_a_repair_is_refused_not_raised(hass):
    hass.states.async_set(METER, "1", _KWH)
    content, outcome, _ = await _call(hass, {"statistic_id": METER, "operation": "clear"})
    assert outcome == "invalid_request" and "Recorder is not running" in content["content"][0]["text"]


async def test_a_read_back_waits_for_a_recorder_still_running_the_repair(monkeypatch):
    """The Recorder's wait returns once its queue is empty, which it is while its thread still runs the
    job; one early read must not report the repair as partial."""
    from custom_components.phoenix_mcp.tools import statistics_repair as module

    reads = iter([(False, {"exists": True}), (False, {"exists": True}), (True, {"exists": False})])
    monkeypatch.setattr(module, "_observed", AsyncMock(side_effect=lambda *_: next(reads)))
    monkeypatch.setattr(module, "STATISTIC_REPAIR_CONFIRM_STEP_SECONDS", 0)
    assert await module._confirmed(object(), object(), None) == (True, {"exists": False})

    monkeypatch.setattr(module, "_observed", AsyncMock(return_value=(False, {"exists": True})))
    monkeypatch.setattr(module, "STATISTIC_REPAIR_CONFIRM_SECONDS", 0.05)
    monkeypatch.setattr(module, "STATISTIC_REPAIR_CONFIRM_STEP_SECONDS", 0.01)
    assert await module._confirmed(object(), object(), None) == (False, {"exists": True})
