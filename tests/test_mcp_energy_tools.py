"""The Energy dashboard tools: get_energy_config and edit_energy_config.

The Energy dashboard is the one place Home Assistant records that a statistic has
a ROLE (grid / solar / battery / gas / water / individual device), in
.storage/energy where no other Phoenix MCP read reaches. Removing an integration
therefore orphans an Energy source silently.

The READ tests pin what makes it safe: it is scoped to the access key (energy/get_prefs
runs as admin, so an unscoped passthrough would leak every statistic on the
instance), and a never-configured instance is an answer rather than an error.

The WRITE tests pin the property the design rests on: energy/save_prefs
FULL-REPLACES each top-level key it receives, so only a key the operation changed
may be sent. Sending any other would put every entry under it at the mercy of
whatever the tool reconstructed. The other load-bearing pair is the addressing
asymmetry: a statistic being WRITTEN must resolve for the access key, while one used
to ADDRESS an existing entry must not have to, because a dead entry is addressed
by the very id that stopped resolving, and refusing it would make the broken
entries the only ones unfixable.
"""

from __future__ import annotations

import json
from typing import Any
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import REDACTION_SENTINEL
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.tool_common import UncertainOutcome
from custom_components.phoenix_mcp.tools.energy import async_restore_energy_prefs
from custom_components.phoenix_mcp.ws_dispatch import (
    ALLOWED_WS_COMMANDS, WsCommandNotDispatchedError, WsDispatchError, validate_ws_payload,
)

# Patched AT the call site in tools.energy, never at ws_dispatch where it is
# defined: the module imported the name at import time, so a mutation applied to
# the definition would not be seen here and the test would pass against the real
# dispatcher (or fail for the wrong reason).
_WS = "custom_components.phoenix_mcp.tools.energy.async_ws_command"


@pytest.fixture(autouse=True)
def core_energy_commands(hass: HomeAssistant) -> None:
    """Register Core's own Energy commands, whose save schema checks every planned write.

    The patched dispatcher still fakes storage; the schema each plan is judged by
    is the installed Core's, never a copy.
    """
    from homeassistant.components.energy import websocket_api as energy_ws

    energy_ws.async_setup(hass)


def _data() -> PhoenixData:
    return PhoenixData(
        store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore(),
    )


def _json_error(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _access_key(**caps) -> AccessKeyRecord:
    caps.setdefault("cap_config_read", "allow")
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u",
        permissions=PermissionTree(domains={"sensor": PermissionNode(state="GREEN")}),
        **caps,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _text(content: dict) -> str:
    return content["content"][0]["text"]


# The stored form Core returns: supported HA migrates the legacy flow_from/flow_to
# grid on load and its save schema refuses that shape.
PREFS = {
    "energy_sources": [
        {
            "type": "grid",
            "stat_energy_from": "sensor.grid_import", "stat_energy_to": "sensor.grid_export",
            "stat_cost": None, "entity_energy_price": None, "number_energy_price": None,
            "stat_compensation": None, "entity_energy_price_export": None,
            "number_energy_price_export": None, "cost_adjustment_day": 0.0,
        },
        {"type": "solar", "stat_energy_from": "sensor.solar_production"},
    ],
    "device_consumption": [
        {"stat_consumption": "sensor.washer_energy", "name": "Washer"},
    ],
}


async def _call(hass: HomeAssistant, access_key: AccessKeyRecord) -> tuple[dict, str, str]:
    return await _call_tool("get_energy_config", {}, access_key, hass, _data(), "req-1", None)


async def test_returns_sources_devices_and_referenced_entities(hass: HomeAssistant) -> None:
    """The happy path returns the prefs verbatim plus a flat entity roll-up."""
    for entity_id in (
        "sensor.grid_import", "sensor.grid_export",
        "sensor.solar_production", "sensor.washer_energy",
    ):
        hass.states.async_set(entity_id, "1.0")

    with patch(_WS, AsyncMock(return_value=PREFS)):
        content, outcome, resource = await _call(hass, _access_key())

    assert outcome == "allowed"
    assert resource == "get_energy_config"
    body = _json(content)
    assert body["configured"] is True
    assert body["energy_sources"] == PREFS["energy_sources"]
    assert body["device_consumption"] == PREFS["device_consumption"]
    # Collected by walking the structure, so nested flow_from/flow_to entries are
    # found without this test naming the keys they live under.
    assert body["referenced_entities"] == [
        "sensor.grid_export", "sensor.grid_import",
        "sensor.solar_production", "sensor.washer_energy",
    ]


async def test_water_key_absent_upstream_is_still_emitted(hass: HomeAssistant) -> None:
    """device_consumption_water is NotRequired in HA; the response always has it."""
    with patch(_WS, AsyncMock(return_value=PREFS)):
        content, _, _ = await _call(hass, _access_key())

    assert _json(content)["device_consumption_water"] == []


@pytest.mark.parametrize(
    "message",
    [
        # A fresh instance: HA answers ERR_NOT_FOUND rather than empty lists.
        "not_found: No prefs",
        # The energy component is not set up, so ws_dispatch refuses before any
        # handler lookup: there is no Energy dashboard to depend on.
        "WebSocket command not available: energy/get_prefs",
    ],
)
async def test_no_energy_configuration_is_not_an_error(
    hass: HomeAssistant, message: str
) -> None:
    """Both "there is nothing configured" paths are an ANSWER, not a failed read.

    Surfacing either as a tool error would tell an agent the check did not run,
    when in fact it ran and found no dependency, which is exactly what a caller
    about to remove an integration needs to know.
    """
    with patch(_WS, AsyncMock(side_effect=WsDispatchError(message))):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    body = _json(content)
    assert body["configured"] is False
    assert body["energy_sources"] == []
    assert body["device_consumption"] == []
    assert body["device_consumption_water"] == []
    assert body["referenced_entities"] == []


async def test_out_of_scope_entities_are_redacted_and_not_rolled_up(hass: HomeAssistant) -> None:
    """The read runs as admin, so scoping is Phoenix's job, not HA's.

    The denied statistic must be redacted in the source entry AND absent from
    referenced_entities; naming it in the roll-up would hand back the very id the
    redaction removed one field earlier.
    """
    hass.states.async_set("sensor.solar_production", "1.0")
    hass.states.async_set("switch.secret_meter", "on")
    prefs = {
        "energy_sources": [
            {"type": "solar", "stat_energy_from": "sensor.solar_production"},
            # A switch: the access key's tree grants sensor only, so this resolves to
            # NO_ACCESS. sensor.ghost_meter is absent from states and registry,
            # so it is NOT_FOUND. Both redact identically, so the redaction is not
            # an existence oracle.
            {"type": "battery", "stat_energy_from": "switch.secret_meter"},
        ],
        "device_consumption": [{"stat_consumption": "sensor.ghost_meter"}],
    }

    with patch(_WS, AsyncMock(return_value=prefs)):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    body = _json(content)
    assert body["energy_sources"][1]["stat_energy_from"] == REDACTION_SENTINEL
    assert body["device_consumption"][0]["stat_consumption"] == REDACTION_SENTINEL
    assert body["referenced_entities"] == ["sensor.solar_production"]


async def test_external_statistic_is_not_reported_as_an_entity(hass: HomeAssistant) -> None:
    """An external statistic id ("domain:name") is not an entity: a key that reads its
    integration sees it as written, and it is never listed as a referenced entity."""
    prefs = {
        "energy_sources": [{"type": "gas", "stat_energy_from": "my_integration:gas_total"}],
        "device_consumption": [],
    }
    with patch(_WS, AsyncMock(return_value=prefs)):
        content, _, _ = await _call(hass, _access_key(pass_through=True))

    body = _json(content)
    assert body["energy_sources"][0]["stat_energy_from"] == "my_integration:gas_total"
    assert body["referenced_entities"] == []


async def test_an_external_statistic_the_key_cannot_read_is_never_named(hass: HomeAssistant) -> None:
    """It reads as get_statistics reads it: by the integration that feeds it."""
    prefs = {
        "energy_sources": [{"type": "grid", "stat_energy_from": "utility:grid_import", "stat_cost": "utility:cost"}],
        "device_consumption": [],
    }
    report = {"energy_sources": [[{"type": "statistics_not_defined", "affected_entities": []}]],
              "device_consumption": [], "device_consumption_water": []}
    ws, _ = _bus(prefs, validate=report)
    with patch(_WS, ws):
        content, outcome, _ = await _call(hass, _access_key())
    assert outcome == "allowed"
    body = _json(content)
    assert "utility:" not in json.dumps(body), body
    assert body["energy_sources"][0]["stat_energy_from"] == REDACTION_SENTINEL


async def test_an_issue_label_never_names_an_entity_the_key_cannot_read(hass: HomeAssistant) -> None:
    hass.states.async_set("sensor.washer_energy", "1.0")
    hass.states.async_set("switch.secret_plug", "on")
    prefs = {"energy_sources": [],
             "device_consumption": [{"stat_consumption": "sensor.washer_energy", "name": "Washer on switch.secret_plug"}],
             "device_consumption_water": []}
    report = {"energy_sources": [], "device_consumption": [[{"type": "entity_unexpected_unit_energy",
                                                             "affected_entities": []}]],
              "device_consumption_water": []}
    ws, _ = _bus(prefs, validate=report)
    with patch(_WS, ws):
        content, outcome, _ = await _call(hass, _access_key())
    assert outcome == "allowed"
    assert "switch.secret_plug" not in _text(content)
    assert _json(content)["issues"][0]["label"] == "Washer on <redacted-entity>"


async def test_dispatch_failure_is_invalid_request_not_denied(hass: HomeAssistant) -> None:
    """A broken read is an internal failure, never a policy decision.

    Filing it as `denied` would corrupt the one audit signal an operator reads to
    see what the permission rules actually stopped.
    """
    with patch(_WS, AsyncMock(side_effect=WsDispatchError("timed out"))):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "invalid_request"
    assert content.get("isError") is True


def _failing_save(error: Exception | None, *, unreadable_after: bool = False):
    """A dispatcher answering the read and failing the save, or the read that follows it."""
    prefs = json.loads(json.dumps(PREFS))
    saved = False

    async def dispatch(_hass, command, payload=None, **kw):
        nonlocal saved
        if command == "energy/get_prefs":
            if saved and unreadable_after:
                raise WsDispatchError("timed out")
            return json.loads(json.dumps(prefs))
        if command == "energy/validate":
            return {"energy_sources": [], "device_consumption": []}
        saved = True
        if error is not None:
            raise error
        return {}

    return AsyncMock(side_effect=dispatch)


def _energy_states(hass: HomeAssistant) -> None:
    for entity_id in ("sensor.grid_import", "sensor.grid_export", "sensor.solar_production",
                      "sensor.washer_energy", "sensor.washer_two"):
        hass.states.async_set(entity_id, "1.0", {"unit_of_measurement": "kWh"})


async def _edit_with(hass: HomeAssistant, dispatch: AsyncMock, data: PhoenixData) -> tuple[dict, str, str]:
    _energy_states(hass)
    with patch(_WS, dispatch):
        return await _call_tool(
            "edit_energy_config",
            {"operation": "replace_statistic", "target": {"kind": "statistic", "id": "sensor.washer_energy"},
             "changes": {"new_statistic": "sensor.washer_two"}},
            _access_key(cap_energy_write="allow"), hass, data, "req-1", None,
        )


@pytest.mark.parametrize(("error", "unreadable"), [(WsDispatchError("timed out"), False), (None, True)],
                         ids=["save_result_lost", "readback_lost"])
async def test_an_energy_save_with_no_known_outcome_is_uncertain(hass: HomeAssistant, error, unreadable) -> None:
    data = _data()
    content, outcome, _ = await _edit_with(hass, _failing_save(error, unreadable_after=unreadable), data)
    assert isinstance(content, UncertainOutcome) and outcome == "invalid_request", content
    assert _json_error(content)["status"] == "unknown"
    assert [record["phase"] for record in data.config_recovery.records()] == ["unknown"]


async def test_an_energy_save_core_refused_is_a_plain_failure(hass: HomeAssistant) -> None:
    data = _data()
    content, outcome, _ = await _edit_with(hass, _failing_save(WsCommandNotDispatchedError("invalid")), data)
    assert outcome == "invalid_request" and not isinstance(content, UncertainOutcome), content
    assert [record["phase"] for record in data.config_recovery.records()] == ["not_applied"]


async def test_an_energy_record_lost_after_dispatch_is_uncertain(hass: HomeAssistant) -> None:
    data = _data()
    real = data.config_recovery.mark

    async def mark(rid, phase, **observed):
        if phase != "dispatching":
            raise RuntimeError("storage full")
        await real(rid, phase, **observed)

    with patch.object(data.config_recovery, "mark", mark):
        content, _, _ = await _edit_with(hass, _failing_save(None), data)
    assert isinstance(content, UncertainOutcome), content


@pytest.mark.parametrize(("error", "unreadable", "phase", "uncertain"), [
    (WsDispatchError("timed out"), False, "unknown", True),
    (None, True, "unknown", True),
    (WsCommandNotDispatchedError("invalid"), False, "not_applied", False),
], ids=["save_result_lost", "readback_lost", "refused"])
async def test_a_version_restore_of_energy_closes_by_what_is_known(
    hass: HomeAssistant, error, unreadable, phase, uncertain,
) -> None:
    data = _data()
    _energy_states(hass)
    with patch(_WS, _failing_save(error, unreadable_after=unreadable)):
        content, outcome, _ = await async_restore_energy_prefs(
            {"energy_sources": [], "device_consumption": []}, _access_key(cap_energy_write="allow"), hass, data)
    assert outcome == "invalid_request" and isinstance(content, UncertainOutcome) is uncertain, content
    assert [record["phase"] for record in data.config_recovery.records()] == [phase]


async def test_unexpected_shape_degrades_instead_of_returning_a_bare_value(
    hass: HomeAssistant,
) -> None:
    """A non-mapping result must not reach the caller as the response body."""
    with patch(_WS, AsyncMock(return_value=["not", "a", "mapping"])):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    body = _json(content)
    assert body["configured"] is False
    assert body["energy_sources"] == []


async def test_denied_capability_is_forbidden_and_echoes_nothing(hass: HomeAssistant) -> None:
    """A denied access key gets the uniform message and no detail about the instance."""
    called = AsyncMock(return_value=PREFS)
    with patch(_WS, called):
        content, outcome, _ = await _call(hass, _access_key(cap_config_read="deny"))

    assert outcome == "denied"
    assert _text(content).startswith("Forbidden")
    # The gate runs before the dispatch, so a denied read never touches HA.
    assert called.await_count == 0


def test_exactly_the_four_energy_commands_are_dispatchable() -> None:
    """energy/info and energy/fossil_energy_consumption stay off the allowlist.

    Neither earns its place: info lists the cost sensors HA auto-creates, which
    search_entities already finds, and fossil_energy_consumption is a statistics
    query get_statistics covers. Pinned because adding a neighbouring command is a
    one-line change nothing else would catch.
    """
    energy = {c for c in ALLOWED_WS_COMMANDS if c.startswith("energy/")}
    assert energy == {
        "energy/get_prefs", "energy/save_prefs", "energy/validate", "energy/solar_forecast",
    }


# ---------------------------------------------------------------------------
# edit_energy_config
# ---------------------------------------------------------------------------


def _writer(prefs: dict):
    """A patched async_ws_command that reads `prefs` and records what was saved.

    Returns (mock, saved) where saved collects each save_prefs payload. A save
    stores what Core's schema makes of it, as Core does, so a readback matches. The
    reader hands back a DEEP COPY so a test can prove the tool built its result from its
    own mutation rather than from a shared object it happened to edit in place.
    """
    prefs = json.loads(json.dumps(prefs))
    saved: list[dict] = []

    async def dispatch(hass, command, payload, **kw):
        if command == "energy/get_prefs":
            return json.loads(json.dumps(prefs))
        if command == "energy/validate":
            return {"energy_sources": [], "device_consumption": []}
        assert command == "energy/save_prefs", command
        saved.append(payload)
        prefs.update(json.loads(json.dumps(validate_ws_payload(hass, command, payload))))
        return json.loads(json.dumps(prefs))

    return AsyncMock(side_effect=dispatch), saved


async def _edit(hass: HomeAssistant, access_key: AccessKeyRecord, **args) -> tuple[dict, str, str]:
    op = args.pop("op")
    if "source_type" in args:
        target = {"kind": "source", "source_type": args.pop("source_type")}
    elif "device_name" in args:
        target = {"kind": "device_name", "name": args.pop("device_name")}
    else:
        target = {"kind": "statistic", "id": args.pop("statistic")}
    return await _call_tool(
        "edit_energy_config", {"operation": op, "target": target, "changes": args},
        access_key, hass, _data(), "req-1", None,
    )


def _seed_states(hass: HomeAssistant, *entity_ids: str) -> None:
    for entity_id in entity_ids:
        hass.states.async_set(entity_id, "1.0")


LIVE = {
    "energy_sources": [
        {"type": "grid", "cost_adjustment_day": 0.0,
         "stat_energy_from": "sensor.grid_import", "stat_energy_to": None},
        {"type": "solar", "stat_energy_from": "sensor.solar_production"},
    ],
    "device_consumption": [
        {"stat_consumption": "sensor.washer_energy", "name": "Washing Machine"},
        {"stat_consumption": "sensor.dead_meter", "name": "Treadmill"},
    ],
    "device_consumption_water": [],
}


async def test_replace_statistic_repoints_and_leaves_everything_else_alone(
    hass: HomeAssistant,
) -> None:
    """The migration case: one entry moves, the rest of the config is untouched."""
    _seed_states(hass, "sensor.washer_energy", "sensor.new_washer_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, resource = await _edit(
            hass, _access_key(cap_energy_write="allow"),
            op="replace_statistic",
            statistic="sensor.washer_energy",
            new_statistic="sensor.new_washer_energy",
        )

    assert outcome == "allowed"
    assert resource == "energy:preferences"
    # ONLY the key that changed is sent. energy_sources is absent, so HA's
    # full-replace semantics never touch it.
    assert len(saved) == 1
    assert set(saved[0]) == {"device_consumption"}
    assert saved[0]["device_consumption"] == [
        {"stat_consumption": "sensor.new_washer_energy", "name": "Washing Machine"},
        {"stat_consumption": "sensor.dead_meter", "name": "Treadmill"},
    ]


async def test_replace_statistic_addressed_by_device_name(hass: HomeAssistant) -> None:
    """A dead entry is addressable by NAME, which is the only handle it has left.

    Its statistic does not resolve, so the read showed it as the sentinel and the
    caller has no id to send. Without name addressing the broken entries this tool
    exists to fix would be the ones it could not touch.
    """
    _seed_states(hass, "sensor.treadmill_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"),
            op="replace_statistic", device_name="Treadmill",
            new_statistic="sensor.treadmill_energy",
        )

    assert outcome == "allowed"
    assert saved[0]["device_consumption"][1] == {
        "stat_consumption": "sensor.treadmill_energy", "name": "Treadmill",
    }


async def test_replace_statistic_hits_every_occurrence(hass: HomeAssistant) -> None:
    """A statistic used in a source AND a device entry moves in both places.

    Fixing only one would leave the other pointing at an integration that is about
    to be removed, which is the failure the whole migration is trying to avoid.
    """
    _seed_states(hass, "sensor.solar_production", "sensor.new_solar")
    prefs = {
        "energy_sources": [{"type": "solar", "stat_energy_from": "sensor.solar_production"}],
        "device_consumption": [{"stat_consumption": "sensor.solar_production", "name": "Array"}],
    }
    ws, saved = _writer(prefs)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.solar_production", new_statistic="sensor.new_solar",
        )

    assert outcome == "allowed"
    assert set(saved[0]) == {"energy_sources", "device_consumption"}
    assert saved[0]["energy_sources"][0]["stat_energy_from"] == "sensor.new_solar"
    assert saved[0]["device_consumption"][0]["stat_consumption"] == "sensor.new_solar"


async def test_add_and_remove_device(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.dryer_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"),
            op="add_device", statistic="sensor.dryer_energy", name="Dryer",
        )
    assert outcome == "allowed"
    assert isinstance(_json(content).get("recovery_id"), str)
    assert saved[0]["device_consumption"][-1] == {"stat_consumption": "sensor.dryer_energy", "name": "Dryer"}

    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_device", device_name="Treadmill",
        )
    assert outcome == "allowed"
    assert [e["name"] for e in saved[0]["device_consumption"]] == ["Washing Machine"]


async def test_add_device_refuses_a_duplicate(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.washer_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="add_device", statistic="sensor.washer_energy",
        )
    assert outcome == "invalid_request"
    assert "already tracked" in _text(content)
    assert saved == []


async def test_set_source_updates_an_existing_source(hass: HomeAssistant) -> None:
    """Wiring grid export: the field is set, the import meter is not disturbed."""
    _seed_states(hass, "sensor.grid_export")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="grid", stat_energy_to="sensor.grid_export",
        )
    assert outcome == "allowed"
    grid = saved[0]["energy_sources"][0]
    assert grid["stat_energy_to"] == "sensor.grid_export"
    assert grid["stat_energy_from"] == "sensor.grid_import"
    assert set(saved[0]) == {"energy_sources"}


async def test_set_source_creates_a_missing_source(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.batt_out", "sensor.batt_in")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="battery",
            stat_energy_from="sensor.batt_out", stat_energy_to="sensor.batt_in",
        )
    assert outcome == "allowed"
    assert saved[0]["energy_sources"][-1] == {
        "type": "battery", "stat_energy_from": "sensor.batt_out", "stat_energy_to": "sensor.batt_in",
    }


async def test_set_source_creation_refuses_without_the_required_fields(hass: HomeAssistant) -> None:
    """HA marks these vol.Required, so a partial create would fail at the schema.

    Refusing here names the missing field; letting it through would surface HA's
    message about a key the caller never saw.
    """
    _seed_states(hass, "sensor.batt_out")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="battery", stat_energy_from="sensor.batt_out",
        )
    assert outcome == "invalid_request"
    assert "stat_energy_to" in _text(content)
    assert saved == []


async def test_set_source_refuses_a_field_the_type_does_not_accept(hass: HomeAssistant) -> None:
    """Mirrored from HA's per-type schema: solar has no export meter."""
    _seed_states(hass, "sensor.x")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="solar", stat_energy_to="sensor.x",
        )
    assert outcome == "invalid_request"
    assert "does not take stat_energy_to" in _text(content)
    assert saved == []


async def test_written_statistic_must_resolve_but_addressed_one_need_not(
    hass: HomeAssistant,
) -> None:
    """The asymmetry that makes broken entries fixable.

    sensor.dead_meter resolves to NOT_FOUND, and it is the ADDRESS of the entry
    being repaired, so it must be accepted. A ghost as the NEW value would create
    a fresh dangling reference and is refused.
    """
    _seed_states(hass, "sensor.treadmill_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.dead_meter", new_statistic="sensor.treadmill_energy",
        )
    assert outcome == "allowed"

    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.washer_energy", new_statistic="sensor.never_existed",
        )
    assert outcome == "invalid_request"
    assert "not an entity this access key can use" in _text(content)
    assert saved == []


async def test_external_statistic_is_accepted_as_a_written_value(hass: HomeAssistant) -> None:
    """An external statistic is not an entity and never resolves; refusing it would
    make every externally-fed Energy dashboard unmanageable."""
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.washer_energy", new_statistic="my_integration:washer",
        )
    assert outcome == "allowed"
    assert saved[0]["device_consumption"][0]["stat_consumption"] == "my_integration:washer"


async def test_sentinel_in_an_argument_is_refused(hass: HomeAssistant) -> None:
    """A redacted placeholder is never written back as configuration: it names nothing."""
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic=REDACTION_SENTINEL, new_statistic="sensor.washer_energy",
        )
    assert outcome == "invalid_request"
    assert "device_name" in _text(content)
    assert saved == []


async def test_a_no_op_change_is_refused_rather_than_written(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.washer_energy")
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.washer_energy", new_statistic="sensor.washer_energy",
        )
    assert outcome == "invalid_request"
    assert saved == []


async def test_unknown_address_is_refused(hass: HomeAssistant) -> None:
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_device", device_name="Nothing Like This",
        )
    assert outcome == "invalid_request"
    assert "get_energy_config" in _text(content)
    assert saved == []


async def test_denied_capability_forbids_and_never_dispatches(hass: HomeAssistant) -> None:
    """A denied access key learns nothing about its own payload's validity."""
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(), op="replace_statistic",
            statistic="sensor.washer_energy", new_statistic="sensor.anything",
        )
    assert outcome == "denied"
    assert ws.await_count == 0
    assert saved == []


async def test_energy_restore_uses_owned_snapshot_and_verifies_readback(hass: HomeAssistant) -> None:
    """Energy restore writes the exact chosen snapshot and retains both sides."""
    from custom_components.phoenix_mcp.tools.energy import (
        _energy_recovery_snapshot, restore_energy_configuration,
    )

    access_key = _access_key(cap_energy_write="allow")
    desired = {**PREFS, "device_consumption_water": []}
    for entity_id in (
        "sensor.grid_import", "sensor.grid_export", "sensor.solar_production",
        "sensor.washer_energy",
    ):
        hass.states.async_set(entity_id, "1.0")
    current = {"energy_sources": [], "device_consumption": [], "device_consumption_water": []}

    async def dispatch(_hass, command, payload):
        nonlocal current
        if command == "energy/get_prefs":
            return json.loads(json.dumps(current))
        assert command == "energy/save_prefs"
        # Core stores what its save schema makes of the payload, as the real manager does.
        current = {**current, **json.loads(json.dumps(validate_ws_payload(_hass, command, payload)))}
        return {}

    runtime = _data()
    snapshot = _energy_recovery_snapshot(desired)
    with patch(_WS, AsyncMock(side_effect=dispatch)):
        content, outcome, resource = await restore_energy_configuration(
            snapshot, access_key, hass, runtime,
        )

    body = _json(content)
    assert outcome == "allowed"
    assert resource == "restore_configuration"
    assert body["status"] == "verified"
    # The stored form of the snapshot: Core 2026.12 drops the grid's cost_adjustment_day.
    assert current == validate_ws_payload(hass, "energy/save_prefs", desired)
    record = runtime.config_recovery.get(body["recovery_id"])
    assert record["phase"] == "verified"
    assert record["before"]["preferences"] == {key: [] for key in ("energy_sources", "device_consumption", "device_consumption_water")}
    assert record["source"] == _energy_recovery_snapshot(current)


async def test_agent_restore_receipt_accepts_energy_owned_record(hass: HomeAssistant) -> None:
    """The MCP receipt selects the Energy adapter and remains owner scoped."""
    from custom_components.phoenix_mcp.tools.energy import _energy_recovery_snapshot

    access_key = _access_key(cap_energy_write="allow")
    prefs = json.loads(json.dumps(PREFS))
    for entity_id in (
        "sensor.grid_import", "sensor.grid_export", "sensor.solar_production",
        "sensor.washer_energy",
    ):
        hass.states.async_set(entity_id, "1.0")
    snapshot = _energy_recovery_snapshot(prefs)
    runtime = _data()
    rid = await runtime.config_recovery.begin(
        "energy:preferences", "edit_energy_config", access_key.id, snapshot,
    )
    await runtime.config_recovery.mark(rid, "verified")
    runtime.config_recovery.leave(rid)

    current = {"energy_sources": [], "device_consumption": [], "device_consumption_water": []}
    with patch(_WS, AsyncMock(return_value=current)):
        content, outcome, _ = await _call_tool(
            "restore_configuration", {"recovery_id": rid, "side": "before"},
            access_key, hass, runtime, "req-restore", None,
        )

    body = _json(content)
    assert outcome == "allowed"
    assert body["status"] == "needs_confirmation"
    assert body["recovery_id"] == rid
    assert body["side"] == "before"
    assert "target_fingerprint" in body
    assert json.loads(body["diff"]["before"]) == current
    assert json.loads(body["diff"]["after"]) == prefs


def test_energy_recovery_adapter_preserves_legacy_optional_water_key() -> None:
    """Older HA preferences without the optional water key remain restorable."""
    from custom_components.phoenix_mcp.tools.energy import (
        _energy_recovery_snapshot, validate_energy_recovery_snapshot,
    )

    snapshot = _energy_recovery_snapshot({"energy_sources": [], "device_consumption": []})
    assert validate_energy_recovery_snapshot(snapshot) == {
        "energy_sources": [], "device_consumption": [],
    }


def test_structural_verification_refuses_an_over_broad_change() -> None:
    """The backstop for HA's full-replace write.

    Exercised directly because no current op can produce this: it is what would
    catch a future _apply_op bug BEFORE the operator's other entries are gone,
    rather than after.
    """
    from custom_components.phoenix_mcp.tools.energy import _OpError, _verify_structure

    before = {"energy_sources": [{}, {}], "device_consumption": [{}, {}], "device_consumption_water": []}
    lost_a_device = {"energy_sources": [{}, {}], "device_consumption": [{}], "device_consumption_water": []}
    with pytest.raises(_OpError, match="beyond what"):
        _verify_structure(before, lost_a_device, "replace_statistic")
    # The op that is ALLOWED to lose one passes the same input.
    _verify_structure(before, lost_a_device, "remove_device")


# ---------------------------------------------------------------------------
# Health check, the two later ops, tariff fields, and the forecast read
# ---------------------------------------------------------------------------


def _bus(prefs: dict, *, validate: dict | None = None, forecast: dict | None = None):
    """A patched async_ws_command answering every energy command.

    Returns (mock, saved). Unlike _writer this also serves energy/validate and
    energy/solar_forecast, so a read that folds in the health check can be
    exercised end to end.
    """
    prefs = json.loads(json.dumps(prefs))
    saved: list[dict] = []

    async def dispatch(hass, command, payload, **kw):
        if command == "energy/get_prefs":
            return json.loads(json.dumps(prefs))
        if command == "energy/validate":
            if validate is None:
                raise WsDispatchError("not available")
            return validate
        if command == "energy/solar_forecast":
            return {} if forecast is None else forecast
        assert command == "energy/save_prefs", command
        saved.append(payload)
        prefs.update(json.loads(json.dumps(validate_ws_payload(hass, command, payload))))
        return json.loads(json.dumps(prefs))

    return AsyncMock(side_effect=dispatch), saved


async def test_health_check_labels_each_issue_with_the_entry_it_is_about(
    hass: HomeAssistant,
) -> None:
    """HA reports issues as arrays positionally parallel to the prefs lists.

    Unreadable on its own, so each is paired back with the thing the operator
    recognises: a device's own label, a source's type.
    """
    hass.states.async_set("sensor.grid_import", "1.0")
    report = {
        "energy_sources": [[{"type": "statistics_not_defined",
                             "affected_entities": [["sensor.grid_import", None]]}], []],
        "device_consumption": [
            [],
            [{"type": "entity_not_defined", "affected_entities": [["sensor.dead_meter", None]]}],
        ],
        "device_consumption_water": [],
    }
    ws, _ = _bus(LIVE, validate=report)
    with patch(_WS, ws):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    issues = _json(content)["issues"]
    assert [(i["where"], i["label"], i["type"]) for i in issues] == [
        ("energy_sources", "grid", "statistics_not_defined"),
        ("device_consumption", "Treadmill", "entity_not_defined"),
    ]


async def test_health_check_normalises_sets_and_tuples_before_redacting(
    hass: HomeAssistant,
) -> None:
    """HA's affected_entities is a SET of TUPLES, and both shapes fail silently.

    json.dumps cannot serialize a set at all, and filter_service_response walks
    dicts, lists and strings only, so a tuple falls straight through its recursion
    and would hand back an entity id the access key cannot resolve. Normalising first is
    what puts those ids somewhere the redactor actually looks.
    """
    hass.states.async_set("switch.secret_meter", "on")
    report = {
        "energy_sources": [
            [{"type": "entity_not_defined",
              "affected_entities": {("switch.secret_meter", None)}}],
            [],
        ],
        "device_consumption": [],
        "device_consumption_water": [],
    }
    ws, _ = _bus(LIVE, validate=report)
    with patch(_WS, ws):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    affected = _json(content)["issues"][0]["affected_entities"]
    # A list of lists, not a stringified set, and the out-of-scope id is gone.
    assert affected == [[REDACTION_SENTINEL, None]]


async def test_health_check_reports_null_when_it_could_not_run(hass: HomeAssistant) -> None:
    """"Nothing is wrong" and "nobody checked" must not look the same.

    A caller deciding whether it is safe to delete something reads this field; an
    empty list would say the check passed when it never ran.
    """
    ws, _ = _bus(LIVE, validate=None)  # energy/validate raises
    with patch(_WS, ws):
        content, outcome, _ = await _call(hass, _access_key())

    assert outcome == "allowed"
    assert _json(content)["issues"] is None


async def test_rename_device(hass: HomeAssistant) -> None:
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"),
            op="rename_device", device_name="Washing Machine", name="Washer",
        )
    assert outcome == "allowed"
    assert saved[0]["device_consumption"][0] == {
        "stat_consumption": "sensor.washer_energy", "name": "Washer",
    }
    # The statistic is untouched: this renames a label, nothing else.
    assert set(saved[0]) == {"device_consumption"}


async def test_rename_device_to_the_same_name_is_refused(hass: HomeAssistant) -> None:
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"),
            op="rename_device", device_name="Treadmill", name="Treadmill",
        )
    assert outcome == "invalid_request"
    assert saved == []


async def test_remove_source(hass: HomeAssistant) -> None:
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_source", source_type="solar",
        )
    assert outcome == "allowed"
    assert [s["type"] for s in saved[0]["energy_sources"]] == ["grid"]
    assert set(saved[0]) == {"energy_sources"}


def _per_direction_battery(**overrides: Any) -> dict:
    """A battery measured per direction, as Core 2026.12 stores one, with LIVE's other sources."""
    battery = {"type": "battery", "stat_energy_from_grid": "sensor.battery_in",
               "stat_energy_to_home": "sensor.battery_out", **overrides}
    return {**LIVE, "energy_sources": [*LIVE["energy_sources"], battery]}


@pytest.mark.parametrize("hidden", [
    {"stat_energy_to_home": "switch.secret_meter"},
    {"stat_energy_from_grid": "switch.secret_meter"},
    {"power_config": {"stat_rate_from_grid": "switch.secret_meter", "stat_rate_to_home": "sensor.battery_power"}},
    {"stat_soc": "switch.secret_meter"},
], ids=["discharge", "charge", "power", "charge_level"])
@pytest.mark.parametrize("op", ["remove_source", "set_source"])
async def test_a_battery_counting_a_statistic_out_of_scope_is_left_alone(
    hass: HomeAssistant, hidden: dict, op: str,
) -> None:
    """A per-direction battery is guarded like one measured in total, nested power sensors included."""
    _seed_states(hass, "sensor.battery_in", "sensor.battery_out")
    hass.states.async_set("switch.secret_meter", "on")
    ws, saved = _bus(_per_direction_battery(**hidden))
    changes = {"stat_energy_from": "sensor.battery_out", "stat_energy_to": "sensor.battery_in"} if op == "set_source" else {}
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op=op, source_type="battery", **changes,
        )
    assert outcome == "invalid_request"
    assert "cannot use" in _text(content)
    assert saved == []


async def test_a_battery_measured_per_direction_in_scope_can_be_removed(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.battery_in", "sensor.battery_out")
    ws, saved = _bus(_per_direction_battery())
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_source", source_type="battery",
        )
    assert outcome == "allowed"
    assert [s["type"] for s in saved[0]["energy_sources"]] == ["grid", "solar"]


async def test_remove_source_refuses_when_the_type_is_ambiguous(hass: HomeAssistant) -> None:
    """HA allows several sources of a type (multiple grid connections, batteries).

    Removing "the first one" would be a coin flip on which of the operator's meters
    stops being counted, so this refuses rather than guessing.
    """
    prefs = {
        "energy_sources": [
            {"type": "grid", "cost_adjustment_day": 0.0, "stat_energy_from": "sensor.grid_a"},
            {"type": "grid", "cost_adjustment_day": 0.0, "stat_energy_from": "sensor.grid_b"},
        ],
        "device_consumption": [],
    }
    ws, saved = _bus(prefs)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_source", source_type="grid",
        )
    assert outcome == "invalid_request"
    assert "ambiguous" in _text(content)
    assert saved == []


async def test_remove_source_that_does_not_exist_is_refused(hass: HomeAssistant) -> None:
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="remove_source", source_type="water",
        )
    assert outcome == "invalid_request"
    assert "no water source" in _text(content)
    assert saved == []


async def test_tariff_from_sensor_fields(hass: HomeAssistant) -> None:
    """A time-of-use tariff names a sensor instead of a fixed number."""
    hass.states.async_set("sensor.tariff_now", "5.1")
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="grid",
            entity_energy_price="sensor.tariff_now",
        )
    assert outcome == "allowed"
    assert saved[0]["energy_sources"][0]["entity_energy_price"] == "sensor.tariff_now"


async def test_an_explicit_null_clears_a_field(hass: HomeAssistant) -> None:
    """Clearing a price is a real edit.

    Skipping a null would silently turn "unset this" into a no-op the caller has no
    way to notice, which is worse than refusing it.
    """
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="grid", number_energy_price=None,
        )
    assert outcome == "allowed"
    assert saved[0]["energy_sources"][0]["number_energy_price"] is None


async def test_cost_statistic_is_scope_checked_like_any_other_written_statistic(
    hass: HomeAssistant,
) -> None:
    hass.states.async_set("switch.not_mine", "on")
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="grid", stat_cost="switch.not_mine",
        )
    assert outcome == "invalid_request"
    assert "stat_cost" in _text(content)
    assert saved == []


async def test_price_fields_are_refused_on_a_type_that_has_none(hass: HomeAssistant) -> None:
    """Solar and battery carry no cost fields in HA's schema."""
    hass.states.async_set("sensor.tariff_now", "5.1")
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="battery", entity_energy_price="sensor.tariff_now",
        )
    assert outcome == "invalid_request"
    assert "does not take entity_energy_price" in _text(content)
    assert saved == []


async def test_solar_forecast_read(hass: HomeAssistant) -> None:
    ws, _ = _bus(LIVE, forecast={"entry_abc": {"wh_hours": {"2026-08-03T12:00:00+00:00": 400}}})
    with patch(_WS, ws):
        content, outcome, resource = await _call_tool(
            "get_solar_forecast", {}, _access_key(), hass, _data(), "req-1", None,
        )
    assert outcome == "allowed"
    assert resource == "get_solar_forecast"
    body = _json(content)
    assert body["configured"] is True
    assert body["forecasts"]["entry_abc"]["wh_hours"] == {"2026-08-03T12:00:00+00:00": 400}


async def test_solar_forecast_without_a_forecast_integration_is_empty_not_an_error(
    hass: HomeAssistant,
) -> None:
    """No solar source names a forecast entry, so HA answers {}. That is an answer."""
    ws, _ = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _call_tool(
            "get_solar_forecast", {}, _access_key(), hass, _data(), "req-1", None,
        )
    assert outcome == "allowed"
    body = _json(content)
    assert body["configured"] is False
    assert body["forecasts"] == {}


async def test_solar_forecast_denied_capability(hass: HomeAssistant) -> None:
    ws, _ = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _call_tool(
            "get_solar_forecast", {}, _access_key(cap_config_read="deny"), hass, _data(), "req-1", None,
        )
    assert outcome == "denied"
    assert _text(content).startswith("Forbidden")


# ---------------------------------------------------------------------------
# HA's cross-field source rules, mirrored so a doomed write never reaches an admin
# ---------------------------------------------------------------------------


async def test_both_price_shapes_at_once_is_refused_before_the_gate(
    hass: HomeAssistant,
) -> None:
    """A request carrying both price shapes must not become a pending approval.

    Per-field validation cannot see it, so without a combined check the call would
    pass every check, wait for an admin, and only then hit HA's
    _grid_ensure_single_price_export. A confirm-gated write must not spend a
    human's attention on a write that was never going to land.
    """
    hass.states.async_set("sensor.tariff_now", "5.1")
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="grid",
            number_energy_price_export=1.5, entity_energy_price_export="sensor.tariff_now",
        )
    assert outcome == "invalid_request"
    assert "either an entity or a fixed number for export price" in _text(content)
    assert saved == []


async def test_a_price_added_to_an_existing_number_price_is_refused(
    hass: HomeAssistant,
) -> None:
    """The rule reads the MERGED source, not the caller's fields alone.

    The stored grid source already has number_energy_price 4.2, so supplying only
    the entity price still produces a source carrying both. Checking the caller's arguments in
    isolation would wave this through.
    """
    hass.states.async_set("sensor.tariff_now", "5.1")
    prefs = json.loads(json.dumps(LIVE))
    prefs["energy_sources"][0]["number_energy_price"] = 4.2
    ws, saved = _bus(prefs)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="grid",
            entity_energy_price="sensor.tariff_now",
        )
    assert outcome == "invalid_request"
    assert "import price" in _text(content)
    assert saved == []


async def test_clearing_the_other_price_first_makes_the_write_land(
    hass: HomeAssistant,
) -> None:
    """The refusal above names the fix, and the fix works in one call."""
    hass.states.async_set("sensor.tariff_now", "5.1")
    prefs = json.loads(json.dumps(LIVE))
    prefs["energy_sources"][0]["number_energy_price"] = 4.2
    ws, saved = _bus(prefs)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="grid",
            entity_energy_price="sensor.tariff_now", number_energy_price=None,
        )
    assert outcome == "allowed"
    grid = saved[0]["energy_sources"][0]
    assert grid["entity_energy_price"] == "sensor.tariff_now"
    assert grid["number_energy_price"] is None


async def test_price_on_an_external_statistic_is_refused(hass: HomeAssistant) -> None:
    """HA cannot derive cost for an external statistic; it wants a cost stat."""
    prefs = {
        "energy_sources": [{"type": "gas", "stat_energy_from": "my_integration:gas_total"}],
        "device_consumption": [],
    }
    ws, saved = _bus(prefs)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="gas", number_energy_price=2.0,
        )
    assert outcome == "invalid_request"
    assert "external statistic" in _text(content)
    assert saved == []


async def test_a_cost_stat_makes_the_external_statistic_rule_stand_down(
    hass: HomeAssistant,
) -> None:
    """HA skips that rule when a cost statistic is already set, and so does this.

    Mirroring only the refusal and not its exemption would forbid a configuration
    HA accepts, which is worse than not mirroring it at all.
    """
    prefs = {
        "energy_sources": [{
            "type": "gas",
            "stat_energy_from": "my_integration:gas_total",
            "stat_cost": "my_integration:gas_cost",
        }],
        "device_consumption": [],
    }
    ws, saved = _bus(prefs)
    with patch(_WS, ws):
        _, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source",
            source_type="gas", number_energy_price=2.0,
        )
    assert outcome == "allowed"
    assert saved[0]["energy_sources"][0]["number_energy_price"] == 2.0


async def test_clearing_every_grid_meter_is_refused(hass: HomeAssistant) -> None:
    """A grid source with no meter at all is rejected by HA and here."""
    ws, saved = _bus(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="set_source", source_type="grid",
            stat_energy_from=None, stat_energy_to=None,
        )
    assert outcome == "invalid_request"
    assert "at least one" in _text(content)
    assert saved == []


async def test_every_write_records_a_restorable_version(hass: HomeAssistant) -> None:
    """A version record is what makes an Energy write undoable.

    Every write must record one: it is the only rollback path for the one
    destructive API in this module, and the Changes tab lists writes from these
    records.
    """
    _seed_states(hass, "sensor.dryer_energy")
    data = _data()
    ws, saved = _writer(LIVE)
    with patch(_WS, ws):
        content, outcome, _ = await _call_tool(
            "edit_energy_config",
                {"operation": "add_device", "target": {"kind": "statistic", "id": "sensor.dryer_energy"}, "changes": {"name": "Dryer"}},
            _access_key(cap_energy_write="allow"), hass, data, "req-1", None,
        )
    assert outcome == "allowed" and json.loads(content["content"][0]["text"])["verified"] is True
    records = data.versions.list_for("energy", "preferences")
    assert len(records) == 1
    rec = records[0]
    assert rec.resource_type == "energy"
    assert rec.resource_id == "preferences"
    assert rec.alias == "Energy dashboard"
    # before/after must be the whole preferences, since the restore path writes
    # the snapshot back wholesale.
    assert rec.before["device_consumption"] == LIVE["device_consumption"]
    assert rec.after["device_consumption"][-1]["name"] == "Dryer"


async def test_the_approval_diff_carries_structured_preview_rows(hass: HomeAssistant) -> None:
    """The panel renders the configuration, not a reparse of diff.before/after.

    Those go through _truncate, and a truncated JSON string does not parse, so the
    rows are passed structured instead.
    """
    from custom_components.phoenix_mcp.tools.energy import _build_diff_edit_energy_config

    _seed_states(hass, "sensor.washer_energy", "sensor.grid_import", "sensor.solar_production")
    with patch(_WS, _bus(LIVE)[0]):
        diff = await _build_diff_edit_energy_config(
            {"op": "rename_device", "device_name": "Washing Machine", "name": "Washer"},
            _access_key(cap_energy_write="allow"), hass,
        )

    energy = diff["preview"]["energy"]
    assert [s["type"] for s in energy["before"]["sources"]] == ["grid", "solar"]
    # The grid meter list is ordered import then export, so the panel does not
    # need to know HA's field names to render them the right way round.
    assert energy["before"]["sources"][0]["meters"] == [["stat_energy_from", "sensor.grid_import"]]
    assert energy["before"]["devices"][0] == {
        "name": "Washing Machine", "statistic": "sensor.washer_energy", "water": False,
    }
    assert energy["after"]["devices"][0]["name"] == "Washer"
    # Same statistic on both sides: the panel pairs by statistic, so this renders
    # as one substitution rather than a removal plus an unrelated addition.
    assert energy["after"]["devices"][0]["statistic"] == "sensor.washer_energy"


async def test_preview_rows_are_scoped_like_every_other_read(hass: HomeAssistant) -> None:
    """An approval is opened by an admin, but the rows are built from an ACCESS_KEY read.

    Leaving them unscoped would disclose a statistic the access key cannot resolve
    through a surface that exists only to describe that access key's own request.
    """
    from custom_components.phoenix_mcp.tools.energy import _preview_rows

    hass.states.async_set("switch.secret_meter", "on")
    prefs = {
        "energy_sources": [{"type": "battery", "stat_energy_from": "switch.secret_meter"}],
        "device_consumption": [],
    }
    rows = _preview_rows(prefs, _access_key(), hass)
    assert rows["sources"][0]["meters"] == [["stat_energy_from", REDACTION_SENTINEL]]


async def test_preview_rows_show_a_battery_measured_per_direction(hass: HomeAssistant) -> None:
    """Review shows the meters a per-direction battery counts, not an empty row."""
    from custom_components.phoenix_mcp.tools.energy import _preview_rows

    _seed_states(hass, "sensor.battery_in", "sensor.battery_out")
    hass.states.async_set("switch.secret_meter", "on")
    prefs = _per_direction_battery(stat_energy_to_grid="switch.secret_meter")
    rows = _preview_rows(prefs, _access_key(), hass)
    assert rows["sources"][2]["meters"] == [
        ["stat_energy_to_home", "sensor.battery_out"],
        ["stat_energy_to_grid", REDACTION_SENTINEL],
        ["stat_energy_from_grid", "sensor.battery_in"],
    ]


async def test_a_write_reports_home_assistants_validation_of_the_saved_setup(hass: HomeAssistant) -> None:
    _seed_states(hass, "sensor.washer_energy", "sensor.new_washer_energy")
    ws, _ = _writer(LIVE)
    base = ws.side_effect

    async def with_issue(h, command, payload, **kw):
        if command == "energy/validate":
            return {"energy_sources": [], "device_consumption": [
                [{"type": "entity_unexpected_unit_energy", "affected_entities": [["sensor.new_washer_energy", "W"]]}], []]}
        return await base(h, command, payload, **kw)

    with patch(_WS, AsyncMock(side_effect=with_issue)):
        content, outcome, _ = await _edit(
            hass, _access_key(cap_energy_write="allow"), op="replace_statistic",
            statistic="sensor.washer_energy", new_statistic="sensor.new_washer_energy")
    assert outcome == "allowed"
    issues = json.loads(content["content"][0]["text"])["issues"]
    assert issues and issues[0]["type"] == "entity_unexpected_unit_energy"
