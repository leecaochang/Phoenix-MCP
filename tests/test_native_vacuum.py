"""The three native vacuum tools.

HassVacuumStart and HassVacuumReturnToBase are ordinary domain-locked action tools.
HassVacuumCleanArea is not: its `area` names the room to CLEAN and is passed to the
service as cleaning_area_id, so feeding it to entity resolution the way every other
native tool feeds `area` would both target the wrong entities and quietly widen the
call.

The feature filter is the other load-bearing piece. HA's vacuum intents set
required_features, so a vacuum that cannot perform the operation is never targeted;
without the mirror the service would be called anyway and the tool would report
success for a vacuum that ignored it.

Patches target tools.native directly, never another module's copy: a
monkeypatch on a re-export fails silently and leaves these assertions passing.
"""

from __future__ import annotations

import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers import area_registry as ar
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import (
    VACUUM_CLEAN_AREA_BIT,
    VACUUM_RETURN_HOME_BIT,
    VACUUM_START_BIT,
)
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.tools.native import (
    _areas_matching,
    _tool_hass_vacuum_clean_area,
    _tool_hass_vacuum_return_to_base,
    _tool_hass_vacuum_start,
    _vacuum_supports,
)

NATIVE = "custom_components.phoenix_mcp.tools.native"


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
        created_by="u", permissions=PermissionTree(),
    )


def _features(hass, features: dict[str, object]) -> None:
    """Give each vacuum state the given supported_features."""
    for entity_id, value in features.items():
        hass.states.async_set(entity_id, "docked", {"supported_features": value})


def _area(hass, area_id: str, name: str, aliases: tuple[str, ...] = ()) -> ar.AreaEntry:
    """A real area whose id differs from its name, as a renamed area's does."""
    registry = ar.async_get(hass)
    created = registry.async_create(area_id)
    assert created.id == area_id
    return registry.async_update(area_id, name=name, aliases=set(aliases))


# ---------------------------------------------------------------------------
# Feature filtering
# ---------------------------------------------------------------------------


async def test_vacuums_supporting_keeps_only_capable_entities(hass):
    _features(hass, {
        "vacuum.capable": VACUUM_START_BIT | VACUUM_RETURN_HOME_BIT,
        "vacuum.dock_only": VACUUM_RETURN_HOME_BIT,
    })
    entities = ["vacuum.capable", "vacuum.dock_only"]
    assert [item for item in entities if _vacuum_supports(item, hass, VACUUM_START_BIT)] == ["vacuum.capable"]
    assert all(_vacuum_supports(item, hass, VACUUM_RETURN_HOME_BIT) for item in entities)


async def test_vacuums_supporting_drops_unknown_and_malformed_states(hass):
    # A missing state and a non-int supported_features both mean "cannot prove it
    # supports this", and the filter must fail closed rather than pass it through
    # to a service call that would error.
    _features(hass, {"vacuum.weird": "8192"})
    assert not any(_vacuum_supports(item, hass, VACUUM_START_BIT) for item in ("vacuum.weird", "vacuum.ghost"))


# ---------------------------------------------------------------------------
# Start / return to base
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("handler", "service", "bit"),
    [
        (_tool_hass_vacuum_start, "start", VACUUM_START_BIT),
        (_tool_hass_vacuum_return_to_base, "return_to_base", VACUUM_RETURN_HOME_BIT),
    ],
)
async def test_vacuum_action_pins_domain_and_filters_by_feature(hass, handler, service, bit):
    _features(hass, {"vacuum.able": bit, "vacuum.unable": 0})
    resolve = MagicMock(return_value=["vacuum.able", "vacuum.unable"])
    action = AsyncMock(return_value=({}, "allowed", "x"))
    with patch(f"{NATIVE}.resolve_intent_entities", resolve), \
            patch(f"{NATIVE}._tool_intent_action", action):
        await handler({"area": "Kitchen"}, _access_key(), hass)

    # An area-only call is pinned to vacuum and must not resolve every writable
    # entity in that area. Wrong explicit domains are refused by the selector tests
    # at the public dispatcher boundary.
    assert resolve.call_args.kwargs["domains"] == ["vacuum"]
    assert resolve.call_args.kwargs["area"] == "Kitchen"
    called_domain, called_service, service_data, entities = action.call_args.args[1:5]
    assert (called_domain, called_service) == ("vacuum", service)
    assert service_data == {}
    assert entities == ["vacuum.able"]


# ---------------------------------------------------------------------------
# Clean area
# ---------------------------------------------------------------------------


async def test_clean_area_requires_an_area(hass):
    _resp, outcome, _res = await _tool_hass_vacuum_clean_area({}, _access_key(), hass)
    assert outcome == "invalid_request"


async def test_clean_area_refuses_an_unmatched_area_without_saying_so(hass):
    # Same refusal an unmatched entity gets. Answering differently would tell a
    # access key that cannot list areas whether a given area exists.
    _area(hass, "kitchen", "Kitchen")
    resp, outcome, _res = await _tool_hass_vacuum_clean_area(
        {"area": "Nowhere"}, _access_key(), hass)
    assert outcome == "denied"
    assert "No accessible entities matched your request." in str(resp)


async def test_clean_area_passes_the_area_as_service_data_not_as_a_selector(hass):
    """`area` is service data, not an entity selector.

    It must reach the service as cleaning_area_id and must NOT reach entity
    resolution: passing it as a selector would target only vacuums registered to
    that area (the vacuum may live elsewhere and drive there) and would drag in
    whatever else the area holds.
    """
    _features(hass, {"vacuum.rosie": VACUUM_CLEAN_AREA_BIT})
    resolve = MagicMock(return_value=["vacuum.rosie"])
    action = AsyncMock(return_value=({}, "allowed", "x"))
    _area(hass, "study_id", "Study")
    with patch(f"{NATIVE}.resolve_intent_entities", resolve), \
            patch(f"{NATIVE}._tool_intent_action", action):
        await _tool_hass_vacuum_clean_area(
            {"area": "study", "name": "Rosie"}, _access_key(), hass)

    assert resolve.call_args.kwargs.get("area") is None, "area must not scope entity resolution"
    assert resolve.call_args.kwargs["domains"] == ["vacuum"]
    assert resolve.call_args.kwargs["name"] == "Rosie"
    service_data = action.call_args.args[3]
    assert service_data == {"cleaning_area_id": ["study_id"]}


async def test_clean_area_filters_to_vacuums_that_support_it(hass):
    _features(hass, {
        "vacuum.rosie": VACUUM_CLEAN_AREA_BIT,
        "vacuum.basic": VACUUM_START_BIT,
    })
    resolve = MagicMock(return_value=["vacuum.rosie", "vacuum.basic"])
    action = AsyncMock(return_value=({}, "allowed", "x"))
    _area(hass, "study_id", "Study")
    with patch(f"{NATIVE}.resolve_intent_entities", resolve), \
            patch(f"{NATIVE}._tool_intent_action", action):
        await _tool_hass_vacuum_clean_area({"area": "Study"}, _access_key(), hass)
    assert action.call_args.args[4] == ["vacuum.rosie"]


async def test_clean_area_rejects_a_wrong_shaped_area(hass):
    # str_arg degrades a list to absent rather than stringifying it, so this is
    # the missing-argument path and not a lookup for the literal "['Study']".
    _resp, outcome, _res = await _tool_hass_vacuum_clean_area(
        {"area": ["Study"]}, _access_key(), hass)
    assert outcome == "invalid_request"


# ---------------------------------------------------------------------------
# Area matching
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("query", ["Study", "study", "  STUDY  ", "study_id", "den"])
async def test_areas_matching_accepts_name_id_and_alias_case_insensitively(hass, query):
    _area(hass, "study_id", "Study", aliases=("Den",))
    assert [a.id for a in _areas_matching(hass, query)] == ["study_id"]


async def test_areas_matching_is_exact_not_substring(hass):
    # A substring match would send a vacuum to the wrong room on a near miss.
    _area(hass, "study_id", "Study")
    assert _areas_matching(hass, "stud") == []
    assert _areas_matching(hass, "") == []
