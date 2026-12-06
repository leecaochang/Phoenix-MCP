"""Access-key-scoped mesa_* MCP tools.

The priority is the no-enumeration-oracle guarantee: query counts, get, and explain
are all filtered to the access key's permission scope, and an out-of-scope entity is
byte-identical to a nonexistent one.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, callback
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import (
    _moment_example_config,
    _numeric_threshold_example,
    async_setup_mesa,
)
from custom_components.phoenix_mcp.mesa_core import ControlMode, MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.mesa_tools import (
    authored_restrictions,
    async_call_mesa_tool,
    mesa_tool_defs,
)
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord


def _access_key(*, cap_config_read="allow", pass_through=False, domains=None) -> AccessKeyRecord:
    return AccessKeyRecord(
        id="tok",
        name="scoped",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="admin",
        persona="read_only",
        cap_config_read=cap_config_read,
        pass_through=pass_through,
        permissions=PermissionTree(
            domains={k: PermissionNode(state=v) for k, v in (domains or {}).items()},
        ),
    )


async def _data_with_profiles(hass: HomeAssistant) -> PhoenixData:
    runtime = await async_setup_mesa(hass, "advisory")
    for eid in ("light.a", "switch.b"):
        runtime.store.set(
            eid,
            SemanticProfile.from_dict(
                eid,
                {"semantic_profile": {"semantic_tags": ["lighting.ambient"]}},
                default_origin=MetadataOrigin.USER,
            ),
        )
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(),
                   mesa=runtime)
    return data


@pytest.fixture
def env(hass: HomeAssistant):
    hass.states.async_set("light.a", "on", {})
    hass.states.async_set("switch.b", "off", {})
    # In scope (light GREEN) and existing, but no MESA profile: exercises
    # mesa-core's own not_found path through the scoped store.
    hass.states.async_set("light.unprofiled", "on", {})
    return hass


async def _call(tool, args, access_key, hass, data):
    result, outcome, resource = await async_call_mesa_tool(tool, args, access_key, hass, data, "sess")
    text = result["content"][0]["text"]
    return json.loads(text), outcome, result.get("isError", False)


@pytest.mark.asyncio
async def test_query_returns_only_in_scope_entities(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})  # lights only; switch is out of scope
    payload, outcome, _ = await _call("mesa_query_profiles", {}, access_key, env, data)
    ids = [r["entity_id"] for r in payload["results"]]
    assert ids == ["light.a"]
    assert payload["total_matched"] == 1  # count is scope-relative, no oracle


@pytest.mark.asyncio
async def test_get_out_of_scope_is_identical_to_nonexistent(env):
    # switch.b exists and has a profile but is out of scope for this access key. Its
    # response must be byte-identical to mesa-core's genuine not_found envelope,
    # so the access key cannot tell the entity exists or carries a profile.
    from custom_components.phoenix_mcp.mesa_tools import _not_found_envelope

    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})

    out_of_scope, hidden_outcome, hidden_error = await _call(
        "mesa_get_profile", {"entity_id": "switch.b"}, access_key, env, data)
    # An in-scope but unprofiled entity hits mesa-core's own not_found path.
    in_scope_missing, missing_outcome, missing_error = await _call(
        "mesa_get_profile", {"entity_id": "light.unprofiled"}, access_key, env, data)

    assert out_of_scope == _not_found_envelope("switch.b")
    assert in_scope_missing == _not_found_envelope("light.unprofiled")
    # Both are flagged as errors, so the flag tells the two apart no more than the body does.
    assert hidden_error is missing_error is True and hidden_outcome == missing_outcome == "not_found"


@pytest.mark.asyncio
async def test_explain_out_of_scope_is_not_found(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, _ = await _call("mesa_explain_profile", {"entity_id": "switch.b"}, access_key, env, data)
    assert payload["error"] == "not_found"
    assert outcome == "not_found"


@pytest.mark.asyncio
async def test_get_in_scope_returns_profile(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call("mesa_get_profile", {"entity_id": "light.a"}, access_key, env, data)
    assert outcome == "allowed"
    assert is_error is False
    assert payload["entity_id"] == "light.a"


@pytest.mark.asyncio
async def test_cap_deny_forbids(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(cap_config_read="deny", domains={"light": "GREEN"})
    result, outcome, resource = await async_call_mesa_tool(
        "mesa_query_profiles", {}, access_key, env, data, "sess"
    )
    assert outcome == "denied"
    assert result["isError"] is True


@pytest.mark.asyncio
async def test_pass_through_sees_all_non_phoenix(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(pass_through=True)
    payload, _, _ = await _call("mesa_query_profiles", {}, access_key, env, data)
    ids = sorted(r["entity_id"] for r in payload["results"])
    assert ids == ["light.a", "switch.b"]


@pytest.mark.asyncio
async def test_caller_context_reports_access_key_identity(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, _, _ = await _call("mesa_get_caller_context", {}, access_key, env, data)
    assert payload["caller_id"] == "tok"
    assert payload["roles"] == ["read_only"]


def test_mesa_tool_defs_carry_cap():
    defs = mesa_tool_defs()
    assert {d["name"] for d in defs} == {
        "mesa_query_profiles", "mesa_get_profile",
        "mesa_explain_profile", "mesa_get_caller_context",
        "mesa_request_lease", "mesa_release_lease",
    }
    assert all(d["cap"] == "cap_config_read" for d in defs)
    assert all("inputSchema" in d for d in defs)


# ---- authored_restrictions (get_overview MESA summary) -----------------------


async def _runtime_with_modes(hass: HomeAssistant):
    runtime = await async_setup_mesa(hass, "enforced")
    profiles = {
        "lock.gun_safe": ("prohibited", "Never operate the gun safe."),
        "switch.sump_pump": ("read_only", "Observe only; never switch off."),
        "light.dimmer": ("confirm", "Ask before changing."),
        "fan.patio": ("autonomous", "Free to control."),
    }
    for eid, (mode, reason) in profiles.items():
        runtime.store.set(
            eid,
            SemanticProfile.from_dict(
                eid,
                {"semantic_profile": {"operational_boundaries": {
                    "control_mode": mode, "control_reason": reason}}},
                default_origin=MetadataOrigin.USER,
            ),
        )
    return runtime


@pytest.mark.asyncio
async def test_authored_restrictions_lists_only_authored_restrictive(hass: HomeAssistant):
    for eid in ("lock.gun_safe", "switch.sump_pump", "light.dimmer", "fan.patio"):
        hass.states.async_set(eid, "on", {})
    runtime = await _runtime_with_modes(hass)
    access_key = _access_key(domains={"lock": "GREEN", "switch": "GREEN", "light": "GREEN", "fan": "GREEN"})

    summary = authored_restrictions(runtime, access_key, hass)

    # Counts cover every authored profile; the list is only the hard restrictions.
    assert summary["authored_profile_count"] == 4
    assert summary["by_control_mode"] == {
        "autonomous": 1, "confirm": 1, "prohibited": 1, "read_only": 1}
    restricted = {e["entity_id"]: e for e in summary["restricted_entities"]}
    assert set(restricted) == {"lock.gun_safe", "switch.sump_pump"}  # not confirm/autonomous
    assert restricted["lock.gun_safe"]["control_mode"] == "prohibited"
    assert restricted["lock.gun_safe"]["reason"] == "Never operate the gun safe."


@pytest.mark.asyncio
async def test_authored_restrictions_is_scope_relative(hass: HomeAssistant):
    for eid in ("lock.gun_safe", "switch.sump_pump"):
        hass.states.async_set(eid, "on", {})
    runtime = await _runtime_with_modes(hass)
    access_key = _access_key(domains={"lock": "GREEN"})  # switch.sump_pump out of scope

    summary = authored_restrictions(runtime, access_key, hass)

    assert {e["entity_id"] for e in summary["restricted_entities"]} == {"lock.gun_safe"}
    assert "read_only" not in summary["by_control_mode"]  # hidden entity not even counted


@pytest.mark.asyncio
async def test_authored_restrictions_empty_without_authored_profiles(hass: HomeAssistant):
    hass.states.async_set("light.a", "on", {})
    runtime = await async_setup_mesa(hass, "enforced")  # no entity profiles authored
    access_key = _access_key(domains={"light": "GREEN"})

    summary = authored_restrictions(runtime, access_key, hass)

    # Baseline-derived modes are never counted; only authored profiles appear.
    assert summary["authored_profile_count"] == 0
    assert summary["restricted_entities"] == []


# ---------------------------------------------------------------------------
# Semantic moments (HA purpose-specific triggers)
# ---------------------------------------------------------------------------


def _patch_semantic_schema_lookups(
    monkeypatch, *, trigger_schemas=None, condition_schemas=None,
    trigger_error=None, condition_error=None,
):
    """Patch the schema-enrichment lookups async_semantic_moments makes.

    They back the per-moment "schema" field and are separate from the id lookups
    (async_get_triggers/conditions_for_target).
    """

    async def _triggers(hass):
        if trigger_error:
            raise trigger_error
        return trigger_schemas or {}

    async def _conditions(hass):
        if condition_error:
            raise condition_error
        return condition_schemas or {}

    monkeypatch.setattr(
        "custom_components.phoenix_mcp.mesa.async_get_all_trigger_descriptions", _triggers,
    )
    monkeypatch.setattr(
        "custom_components.phoenix_mcp.mesa.async_get_all_condition_descriptions", _conditions,
    )


@pytest.fixture
async def real_light(env):
    """light.a as a real light entity, so Core's trigger and condition lookups know its integration."""
    from homeassistant.components.light import DATA_COMPONENT, ColorMode, LightEntity
    from homeassistant.setup import async_setup_component

    class _Light(LightEntity):
        """An on/off light added straight to Core's light component."""

        _attr_color_mode = ColorMode.ONOFF
        _attr_supported_color_modes = {ColorMode.ONOFF}
        _attr_is_on = True

    assert await async_setup_component(env, "homeassistant", {})
    assert await async_setup_component(env, "light", {})
    env.states.async_remove("light.a")
    light = _Light()
    light.entity_id = "light.a"
    await env.data[DATA_COMPONENT].async_add_entities([light])
    await env.async_block_till_done()
    return env


async def _core_moments(hass) -> tuple[list[str], list[str]]:
    """Core's own trigger and condition ids for light.a, sorted as the tool lists them."""
    from homeassistant.components.websocket_api.automation import (
        async_get_conditions_for_target,
        async_get_triggers_for_target,
    )

    target = {"entity_id": "light.a"}
    return (sorted(await async_get_triggers_for_target(hass, target, False)),
            sorted(await async_get_conditions_for_target(hass, target, False)))


def _count_moment_lookups(monkeypatch) -> list[str]:
    """Record each entity Phoenix asks Core's semantic-moment lookup about."""
    from custom_components.phoenix_mcp import mesa_tools

    asked: list[str] = []
    original = mesa_tools.async_semantic_moments

    async def counted(hass, entity_id):
        asked.append(entity_id)
        return await original(hass, entity_id)

    monkeypatch.setattr(mesa_tools, "async_semantic_moments", counted)
    return asked


@pytest.mark.asyncio
async def test_get_profile_includes_semantic_moments(real_light, monkeypatch):
    """include_semantic_moments=True returns the live HA vocabulary, tagged by kind.

    Each moment's schema (target/fields) is attached when HA has one.
    """
    env = real_light
    triggers, conditions = await _core_moments(env)
    assert "light.turned_on" in triggers and "light.is_on" in conditions
    # Only light.turned_on has a schema in this fake registry, to prove the
    # per-id lookup is independent (the others omit "schema").
    _patch_semantic_schema_lookups(
        monkeypatch,
        trigger_schemas={"light.turned_on": {"target": {"entity": {"domain": "light"}}}},
    )
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call(
        "mesa_get_profile",
        {"entity_id": "light.a", "include_semantic_moments": True},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    turned_on = {"id": "light.turned_on", "kind": "trigger",
                 "schema": {"target": {"entity": {"domain": "light"}}}}
    assert payload["semantic_moments"] == [
        *(turned_on if key == "light.turned_on" else {"id": key, "kind": "trigger"} for key in triggers),
        *({"id": key, "kind": "condition"} for key in conditions),
    ]


@pytest.mark.asyncio
@pytest.mark.fail_open("a failed schema lookup")
async def test_get_profile_semantic_moments_schema_lookup_failure_keeps_ids(real_light, monkeypatch):
    """A failure fetching schemas is independent of the id fetch succeeding:
    the moments still come back, just without a "schema" key on any of them."""
    env = real_light
    triggers, conditions = await _core_moments(env)
    _patch_semantic_schema_lookups(
        monkeypatch, trigger_error=RuntimeError("HA refactored the schema cache"),
    )
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call(
        "mesa_get_profile",
        {"entity_id": "light.a", "include_semantic_moments": True},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    assert payload["semantic_moments"] == [
        *({"id": key, "kind": "trigger"} for key in triggers),
        *({"id": key, "kind": "condition"} for key in conditions),
    ]


@pytest.mark.asyncio
async def test_get_profile_semantic_moments_flag_off_no_lookup(env, monkeypatch):
    """Without the flag the HA lookup never runs and the key is absent."""

    asked = _count_moment_lookups(monkeypatch)
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, _, _ = await _call(
        "mesa_get_profile", {"entity_id": "light.a"}, access_key, env, data,
    )
    assert "semantic_moments" not in payload
    assert asked == []


# The numeric_threshold selector has two shapes: temperature carries the unit as a
# selector-level list, percentage carries it as a string inside the number spec.
_TEMP_THRESHOLD_SCHEMA = {
    "fields": {
        "threshold": {
            "required": True,
            "selector": {
                "numeric_threshold": {
                    "mode": "crossed",
                    "number": {"mode": "box", "step": 1.0},
                    "unit_of_measurement": ["°C", "°F"],
                }
            },
        },
        "behavior": {"selector": {"automation_behavior": {"mode": "trigger"}}},
    }
}
_VOLUME_THRESHOLD_SCHEMA = {
    "fields": {
        "threshold": {
            "required": True,
            "selector": {
                "numeric_threshold": {
                    "mode": "crossed",
                    "number": {"min": 0.0, "max": 100.0, "unit_of_measurement": "%"},
                }
            },
        }
    }
}


def test_numeric_threshold_example_temperature_unit_from_list():
    # Unit is a selector-level list, so take the first; with no min/max the number
    # is the placeholder 20.
    assert _numeric_threshold_example(
        _TEMP_THRESHOLD_SCHEMA["fields"]["threshold"]["selector"]["numeric_threshold"]
    ) == {"type": "above", "value": {"number": 20, "unit_of_measurement": "°C"}}


def test_numeric_threshold_example_percent_unit_from_number_and_midpoint():
    # Unit is a string inside number; min/max present gives the midpoint number.
    assert _numeric_threshold_example(
        _VOLUME_THRESHOLD_SCHEMA["fields"]["threshold"]["selector"]["numeric_threshold"]
    ) == {"type": "above", "value": {"number": 50, "unit_of_measurement": "%"}}


def test_moment_example_config_builds_valid_shape_for_numeric_threshold_trigger():
    example = _moment_example_config(
        "climate.target_temperature_crossed_threshold",
        "trigger",
        "climate.home_office_ac",
        _TEMP_THRESHOLD_SCHEMA,
    )
    # The config shape HA accepts: options.threshold.{type, value:{...}}, NOT a bare
    # threshold value, which the selector schema misleadingly suggests.
    assert example == {
        "trigger": "climate.target_temperature_crossed_threshold",
        "target": {"entity_id": "climate.home_office_ac"},
        "options": {
            "threshold": {"type": "above", "value": {"number": 20, "unit_of_measurement": "°C"}}
        },
    }


def test_moment_example_config_condition_uses_condition_key():
    # A condition moment serializes identically but under a "condition" key; the
    # is_* conditions are above/below threshold checks, not exact-equality, so they
    # take a type too.
    example = _moment_example_config(
        "media_player.is_volume",
        "condition",
        "media_player.living_room_tv",
        _VOLUME_THRESHOLD_SCHEMA,
    )
    assert example == {
        "condition": "media_player.is_volume",
        "target": {"entity_id": "media_player.living_room_tv"},
        "options": {
            "threshold": {"type": "above", "value": {"number": 50, "unit_of_measurement": "%"}}
        },
    }


def test_moment_example_config_omitted_when_no_serializable_field():
    # A simple state trigger (no numeric_threshold field) gets no example rather
    # than a guessed one - the fields all have defaults or unknown selectors.
    schema = {"fields": {"behavior": {"selector": {"automation_behavior": {"mode": "trigger"}}}}}
    assert _moment_example_config("lock.jammed", "trigger", "lock.smart_lock", schema) is None
    assert _moment_example_config("lock.jammed", "trigger", "lock.smart_lock", {}) is None


@pytest.mark.asyncio
@pytest.mark.fail_open("a failed semantic moments read")
async def test_get_profile_semantic_moments_degrades_on_ha_failure(env, monkeypatch):
    """An HA-side failure omits the field; the profile response still succeeds."""

    async def _boom(hass, target, expand_group):
        raise RuntimeError("HA refactored the trigger API again")

    monkeypatch.setattr(  # Core cannot: its trigger lookup raises only when Core itself breaks
        "homeassistant.components.websocket_api.automation.async_get_triggers_for_target",
        _boom,
    )
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call(
        "mesa_get_profile",
        {"entity_id": "light.a", "include_semantic_moments": True},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    assert "semantic_moments" not in payload
    assert payload["semantic_profile"]["semantic_tags"] == ["lighting.ambient"]


@pytest.mark.asyncio
async def test_get_profile_semantic_moments_skips_lookup_when_out_of_scope(env, monkeypatch):
    """An out-of-scope entity never reaches the HA trigger/condition lookup.

    async_call_mesa_tool's visibility check runs before the semantic-moments lookup
    so an out-of-scope or ghost entity never pays for (or leaks through) the HA
    call. A call counter is used, not a raising mock: async_semantic_moments catches
    every exception broadly (degrading to None), so a raising mock would be
    swallowed and the test would pass even if the ordering regressed.
    """
    calls = _count_moment_lookups(monkeypatch)
    from custom_components.phoenix_mcp.mesa_tools import _not_found_envelope

    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})  # switch.b is out of scope

    payload, outcome, _ = await _call(
        "mesa_get_profile",
        {"entity_id": "switch.b", "include_semantic_moments": True},
        access_key, env, data,
    )
    assert outcome == "not_found"
    assert payload == _not_found_envelope("switch.b")
    assert calls == []


@pytest.mark.asyncio
async def test_get_profile_semantic_moments_empty_result_is_present_not_omitted(env, monkeypatch):
    """A real lookup that finds nothing is distinct from a lookup that failed.

    mesa-core only omits the field when the callback returns None; an empty
    list (a successful lookup, entity just has no purpose-specific triggers or
    conditions) must still appear as semantic_moments: [].
    """

    # light.a is a bare state here: no integration provides it, so Core finds no
    # trigger or condition for it. Core's schema lookups still run unconditionally.
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call(
        "mesa_get_profile",
        {"entity_id": "light.a", "include_semantic_moments": True},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    assert payload["semantic_moments"] == []


# ---------------------------------------------------------------------------
# Advisory lease tools
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_lease_request_release_round_trip_across_calls(env):
    """An access key can release its own lease in a LATER stateless call.

    Leases key on the access key, not the transport session, so a release made in a
    different request still matches.
    """
    events = []
    env.bus.async_listen("phoenix_mcp_mesa_lease_expired", callback(lambda e: events.append(e.data)))

    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})

    granted, outcome, is_error = await _call(
        "mesa_request_lease",
        {"entities": ["light.a"], "duration_seconds": 10},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    assert granted["granted"] is True
    assert granted["entities_granted"] == ["light.a"]

    released, outcome, is_error = await _call(
        "mesa_release_lease", {"lease_id": granted["lease_id"]}, access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    assert released["released"] is True
    assert released["entities"] == ["light.a"]

    # The early release surfaced on the HA bus via the thread-safe bridge.
    await env.async_block_till_done()
    assert any(e.get("reason") == "early_release" for e in events)


@pytest.mark.asyncio
async def test_lease_request_scope_filters_silently(env):
    """Out-of-scope entities are dropped before mesa-core ever sees them."""
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})  # switch.b is out of scope

    granted, outcome, is_error = await _call(
        "mesa_request_lease",
        {"entities": ["light.a", "switch.b", "light.ghost"], "duration_seconds": 5},
        access_key, env, data,
    )
    assert outcome == "allowed" and not is_error
    # Only the in-scope WRITE entity was leased; the dropped ids appear in
    # neither list, indistinguishable between out-of-scope and nonexistent.
    assert granted["entities_granted"] == ["light.a"]
    assert "switch.b" not in granted.get("entities_denied", [])
    assert "light.ghost" not in granted.get("entities_denied", [])


@pytest.mark.asyncio
async def test_lease_request_all_out_of_scope_is_generic_forbidden(env):
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "YELLOW"})  # READ only: no lease

    result, outcome, resource = await async_call_mesa_tool(
        "mesa_request_lease",
        {"entities": ["light.a", "switch.b"], "duration_seconds": 5},
        access_key, env, data, "sess",
    )
    assert outcome == "denied"
    assert result["isError"] is True
    assert result["content"][0]["text"] == "Forbidden."


@pytest.mark.asyncio
async def test_lease_cross_access_key_isolation(env):
    """Another access key can neither release nor see a holder's lease."""
    data = await _data_with_profiles(env)
    holder = _access_key(domains={"light": "GREEN"})
    other = _access_key(domains={"light": "GREEN"})
    other.id = "tok-other"

    granted, _, _ = await _call(
        "mesa_request_lease",
        {"entities": ["light.a"], "duration_seconds": 10},
        holder, env, data,
    )
    assert granted["granted"] is True

    stolen, _, _ = await _call(
        "mesa_release_lease", {"lease_id": granted["lease_id"]}, other, env, data,
    )
    assert stolen["error"] == "lease_not_found"

    # The other access key's own request on the leased entity is denied by the
    # existing-holder-wins rule, without naming the holder.
    blocked, _, _ = await _call(
        "mesa_request_lease",
        {"entities": ["light.a"], "duration_seconds": 5},
        other, env, data,
    )
    assert blocked["granted"] is False
    assert "light.a" in blocked["entities_denied"]


# --- retrieval payload shape ------------------------------------------------


@pytest.mark.asyncio
async def test_component_type_is_derived_from_the_entity_domain(env):
    """An automation, a helper and a person are not reported as plain entities.

    The field is agent-facing; a hardcoded "entity" for every row would leave an
    agent unable to tell an orchestrator from the thing it orchestrates.
    """
    for eid in ("automation.morning", "input_boolean.guest", "person.sam", "light.a"):
        env.states.async_set(eid, "on", {})
    runtime = await async_setup_mesa(env, "advisory")
    for eid in ("automation.morning", "input_boolean.guest", "person.sam", "light.a"):
        runtime.store.set(
            eid,
            SemanticProfile.from_dict(
                eid, {"semantic_profile": {"semantic_tags": []}},
                default_origin=MetadataOrigin.USER,
            ),
        )
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=runtime)
    access_key = _access_key(pass_through=True)

    seen = {}
    for eid in ("automation.morning", "input_boolean.guest", "person.sam", "light.a"):
        payload, _, _ = await _call("mesa_get_profile", {"entity_id": eid}, access_key, env, data)
        seen[eid] = payload["component_type"]

    assert seen == {
        "automation.morning": "automation",
        "input_boolean.guest": "helper",
        "person.sam": "person",
        "light.a": "entity",
    }


# --- integration capability hints -------------------------------------------


def _integration_hint_profile(mode: str) -> SemanticProfile:
    """A vendor sidecar declaring only a capability hint, no operational boundary.

    Shaped like a real shipped sidecar: an inferred profile must carry its
    confidence and generation time, so a fixture without them is rejected before
    it can be stored.
    """
    return SemanticProfile.from_dict(
        "demo",
        {
            "semantic_profile": {
                "capability_semantics": {"control_mode": mode},
                "metadata_origin": {"source": "developer"},
            }
        },
        default_origin=MetadataOrigin.DEVELOPER,
    )


@pytest.mark.asyncio
async def test_integration_capability_hint_tightens_an_entity_with_no_profile(env):
    """A vendor sidecar's declared capability participates in resolution.

    It contributes only where the same profile declares no operational control_mode
    of its own, and it enters as an ordinary most-restrictive-wins candidate, so it
    can tighten an entity and can never loosen one.
    """
    runtime = await async_setup_mesa(env, "advisory")
    runtime.store.set_integration_profile("demo", _integration_hint_profile("read_only"))

    with patch.object(runtime.store, "get_entity_integration", lambda _eid: "demo"):
        effective = runtime.resolver.resolve("light.a")

    assert effective.operational_boundaries.control_mode is ControlMode.READ_ONLY


@pytest.mark.asyncio
async def test_a_restrictive_hint_defeats_an_operator_loosening_override(env):
    """A sidecar's restrictive hint can override an operator's loosening.

    A read_only or prohibited hint populates the never-loosened branch, so an
    operator's deliberate entity-scope loosening override is ignored. It still fails
    closed, and a resolution warning names it, which is the only signal an operator
    gets that their decision did not take effect.
    """
    runtime = await async_setup_mesa(env, "advisory")
    runtime.store.set_integration_profile("demo", _integration_hint_profile("read_only"))
    runtime.store.set(
        "light.a",
        SemanticProfile.from_dict(
            "light.a",
            {
                "semantic_profile": {
                    "operational_boundaries": {
                        "control_mode": "autonomous",
                        "override_control_mode": True,
                        "control_reason": "operator accepts the risk",
                    }
                }
            },
            default_origin=MetadataOrigin.USER,
        ),
    )

    runtime.store.get_entity_integration = lambda _eid: "demo"
    explanation = runtime.resolver.explain("light.a")

    assert explanation.effective_profile.operational_boundaries.control_mode is ControlMode.READ_ONLY
    assert any("cannot loosen" in w for w in explanation.warnings), explanation.warnings


# --- device layer under access key scoping ---------------------------------------


@pytest.mark.asyncio
async def test_device_layer_applies_through_the_scoped_store(env):
    """A device profile reaches an in-scope entity through the scoped view.

    The scoped store filters which ENTITIES a caller may address, never which
    layers contribute to one. Dropping a layer could only relax policy, since
    every layer tightens, so the store method and the host callback have to be
    present together: wiring the callback without the method makes resolution
    call a store that cannot answer.
    """
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa_tools import ScopedProfileStore

    device = er.async_get(env).async_get_or_create(
        "light", "demo", "uid_scoped", suggested_object_id="scoped"
    )
    runtime = await async_setup_mesa(env, "advisory")
    scoped = ScopedProfileStore(runtime.store, _access_key(domains={"light": "GREEN"}), env)

    # Both halves of the pairing are present.
    assert scoped.get_entity_device is runtime.store.get_entity_device
    assert scoped.get_device_profile("nonexistent-device") is None

    runtime.store.set_device_profile(
        "dev-1",
        SemanticProfile.from_dict(
            "dev-1",
            {"semantic_profile": {"operational_boundaries": {"control_mode": "read_only"}}},
            default_origin=MetadataOrigin.USER,
        ),
    )
    assert scoped.get_device_profile("dev-1") is not None
    assert device.entity_id  # the registry entry exists for the scoped read above


def test_scoped_store_exposes_no_scope_enumeration():
    """Enumeration is the confidentiality surface, not resolution.

    A caller already receives the merged effective profile for entities it can
    see, so the device layer's contribution discloses nothing new. What would
    leak is EXISTENCE: the key listings name devices, areas and integrations a
    caller may have no entity access to, so none of them is exposed here.
    """
    from custom_components.phoenix_mcp.mesa_tools import ScopedProfileStore

    for name in ("device_keys", "area_keys", "integration_keys", "domain_keys"):
        assert not hasattr(ScopedProfileStore, name), (
            f"{name} would let an access key enumerate objects it has no entity access to"
        )


def test_scoped_store_forwards_every_host_callback_the_resolver_reads():
    """Every scoped MESA read resolves through mesa-core's InheritanceResolver.

    The resolver reads its host callbacks as store attributes, so a callback the
    scoped view does not forward fails every scoped query at the first entity
    that reaches it, while unscoped paths keep working. The list is derived from
    the resolver itself, so a callback added by a mesa-core upgrade is covered.
    """
    from custom_components.phoenix_mcp.mesa_core.inheritance import InheritanceResolver
    from custom_components.phoenix_mcp.mesa_tools import ScopedProfileStore

    callbacks = [
        name for name, member in vars(InheritanceResolver).items()
        if isinstance(member, property) and name.startswith("get_")
    ]
    assert "get_device_parent" in callbacks, callbacks
    missing = [name for name in callbacks if not isinstance(vars(ScopedProfileStore).get(name), property)]
    assert missing == []


# --- profile freshness ------------------------------------------------------


@pytest.mark.asyncio
async def test_validity_context_entity_set_is_complete_and_reusable(env):
    """The two shapes that fail silently rather than loudly.

    A one-shot iterable is drained by the first row read, after which every later
    row sees an empty set and reports real entities as removed. An incomplete set
    has the same effect for whatever it omits, and neither source alone is
    complete: the registry omits entities with no unique ID, the state machine
    omits disabled ones.
    """
    from collections.abc import Collection

    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa_tools import _build_validity_context

    registry = er.async_get(env)
    registered = registry.async_get_or_create(
        "light", "demo", "uid_reg", suggested_object_id="registered"
    ).entity_id
    # A state with no registry entry: the union's other half.
    env.states.async_set("light.stateful_only", "on", {})

    context_for = _build_validity_context(env)
    first = context_for("light.a")["known_entity_ids"]
    second = context_for("light.a")["known_entity_ids"]

    assert isinstance(first, Collection) and not isinstance(first, str)
    assert registered in first
    assert "light.stateful_only" in first
    # Reusable: reading it once must not empty it for the next entity.
    assert list(first) and list(first)
    assert set(first) == set(second)


@pytest.mark.asyncio
async def test_validity_context_omits_a_version_it_cannot_know(env):
    """A core integration has no manifest version, so the key is left out.

    Home Assistant requires ``version`` only for custom integrations. Filling the
    gap with a stand-in would either never match, invalidating every such profile,
    or always match, invalidating none; absent means the trigger is not evaluated.
    """
    from custom_components.phoenix_mcp.mesa_tools import _build_validity_context

    context = _build_validity_context(env)("light.a")
    assert "integration_version" not in context
    assert context["ha_version"]


@pytest.mark.asyncio
async def test_an_invalidated_profile_reports_stale_rather_than_current(env):
    """The end-to-end point of the callback.

    A profile naming an entity that has since left the registry is invalidated by
    its own declaration. Without the host context those triggers are parsed and
    stored but never evaluated, so the profile reports itself current forever.
    """
    runtime = await async_setup_mesa(env, "advisory")
    runtime.store.set(
        "light.a",
        SemanticProfile.from_dict(
            "light.a",
            {
                "semantic_profile": {
                    "semantic_tags": ["lighting.ambient"],
                    "profile_valid_for": {"invalidated_by_entities": ["light.long_gone"]},
                    "metadata_origin": {
                        "source": "inferred_ai",
                        "confidence": 0.9,
                        "generated_at": utcnow().isoformat(),
                    },
                }
            },
            default_origin=MetadataOrigin.INFERRED_AI,
        ),
    )
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(),
                       mesa=runtime)
    access_key = _access_key(pass_through=True)

    payload, _, _ = await _call("mesa_get_profile", {"entity_id": "light.a"}, access_key, env, data)

    assert payload["staleness_status"] == "stale"
    assert any("light.long_gone" in w for w in payload.get("warnings", [])), payload


# --- lease teardown on revocation -------------------------------------------


@pytest.mark.asyncio
async def test_revoking_a_access_key_releases_the_leases_it_held(env):
    """A dead access key stops holding entities other access keys want.

    Bookkeeping, not safety: the access key's next call is refused by authentication
    regardless, and mesa-core drops the lease on its own within the duration cap.
    This only shortens the window in which another access key is told an entity is
    busy on behalf of an access key that no longer exists. Driven through the admin
    revoke handler, so it fails if that path stops releasing.
    """
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyView
    from custom_components.phoenix_mcp.const import DOMAIN

    runtime = await async_setup_mesa(env, "advisory")
    store = await AccessKeyStore.async_create(env)
    record, _raw = await store.async_create_access_key("holder", "admin")
    holder = _access_key(domains={"light": "GREEN"})
    holder.id = record.id
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), mesa=runtime)
    env.data[DOMAIN] = data

    granted, _, _ = await _call(
        "mesa_request_lease",
        {"entities": ["light.a"], "duration_seconds": 30},
        holder, env, data,
    )
    assert granted["granted"] is True

    user = MagicMock(is_admin=True, id="admin")
    state = {KEY_HASS_USER: user, KEY_AUTHENTICATED: True}
    request = MagicMock(method="DELETE", path="/api/phoenix-mcp/admin/access-keys/tok", remote="127.0.0.1")
    request.get = MagicMock(side_effect=lambda key, default=None: state.get(key, default))
    request.__getitem__ = MagicMock(side_effect=lambda key: state[key])
    request.__setitem__ = MagicMock(side_effect=lambda key, value: state.__setitem__(key, value))
    view = PhoenixAdminAccessKeyView()
    view.hass = env
    response = await view.delete(request, access_key_id=holder.id)
    assert response.status in (200, 204)

    # Another access key can now take the entity the revoked one was holding.
    other = _access_key(domains={"light": "GREEN"})
    other.id = "tok-other"
    retaken, _, _ = await _call(
        "mesa_request_lease",
        {"entities": ["light.a"], "duration_seconds": 30},
        other, env, data,
    )
    assert retaken["granted"] is True


async def _hidden_automation_env(env, *, level: str = "critical"):
    """A lease on a visible light, inside a protected automation the key cannot see."""
    from homeassistant.helpers import entity_registry as er

    runtime = await async_setup_mesa(env, "advisory")
    automation = er.async_get(env).async_get_or_create(
        "automation", "automation", "guard", suggested_object_id="secret_guard"
    ).entity_id
    env.states.async_set(automation, "on")
    runtime.store.set(automation, SemanticProfile.from_dict(automation, {"semantic_profile": {
        "cooperative_priority": {"level": level},
        "environmental_dependencies": {"trigger_entities": ["light.a"]},
    }}, default_origin=MetadataOrigin.USER))
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), mesa=runtime)
    return data, automation


@pytest.mark.asyncio
@pytest.mark.parametrize("level", ["critical", "protected"])
async def test_a_lease_response_names_no_automation_the_key_cannot_read(env, level):
    data, automation = await _hidden_automation_env(env, level=level)
    payload, _outcome, _error = await _call(
        "mesa_request_lease", {"entities": ["light.a"], "duration_seconds": 5},
        _access_key(domains={"light": "GREEN"}), env, data,
    )
    assert automation not in json.dumps(payload)
    assert "secret_guard" not in json.dumps(payload)


@pytest.mark.asyncio
async def test_a_lease_response_keeps_an_automation_the_key_can_read(env):
    data, automation = await _hidden_automation_env(env)
    payload, _outcome, _error = await _call(
        "mesa_request_lease", {"entities": ["light.a"], "duration_seconds": 5},
        _access_key(domains={"light": "GREEN", "automation": "YELLOW"}), env, data,
    )
    assert automation in json.dumps(payload)


@pytest.fixture
def strip_env(hass: HomeAssistant):
    """A main device with one outlet part and one hub-connected dependent."""
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    entry = MockConfigEntry(domain="test_integration", entry_id="strip")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    strip = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "strip")}, name="Strip",
    )
    outlet = devices.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "outlet")},
        name="Outlet",
        parent_device_id=strip.id,
    )
    dependent = devices.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "dependent")},
        name="Dependent",
        via_device_id=strip.id,
    )
    entities = {}
    for name, device in (("outlet", outlet), ("dependent", dependent)):
        entity = er.async_get(hass).async_get_or_create(
            "switch", "test_integration", f"{name}-switch",
            config_entry=entry, device_id=device.id, suggested_object_id=name,
        )
        hass.states.async_set(entity.entity_id, "on")
        entities[name] = entity.entity_id
    return {"strip": strip.id, "outlet": outlet.id, **entities}


def _mode_profile(key: str, mode: str) -> SemanticProfile:
    return SemanticProfile.from_dict(
        key,
        {"semantic_profile": {"operational_boundaries": {"control_mode": mode}}},
        default_origin=MetadataOrigin.USER,
    )


@pytest.mark.asyncio
async def test_main_device_profile_governs_its_parts_not_hub_dependents(hass, strip_env):
    runtime = await async_setup_mesa(hass, "enforced")
    runtime.store.set_device_profile(strip_env["strip"], _mode_profile(strip_env["strip"], "prohibited"))

    assert runtime.store.get_effective(
        "switch.outlet"
    ).operational_boundaries.control_mode == ControlMode.PROHIBITED
    assert runtime.store.get_effective(
        "switch.dependent"
    ).operational_boundaries.control_mode != ControlMode.PROHIBITED

    # The child device's own confirm cannot loosen the parent's prohibition.
    runtime.store.set_device_profile(strip_env["outlet"], _mode_profile(strip_env["outlet"], "confirm"))
    assert runtime.store.get_effective(
        "switch.outlet"
    ).operational_boundaries.control_mode == ControlMode.PROHIBITED


@pytest.mark.asyncio
async def test_scoped_tools_explain_and_query_the_parent_device_level(hass, strip_env):
    from custom_components.phoenix_mcp.mesa_tools import ScopedProfileStore

    runtime = await async_setup_mesa(hass, "advisory")
    runtime.store.set_device_profile(strip_env["strip"], _mode_profile(strip_env["strip"], "read_only"))
    runtime.store.set(
        "switch.outlet",
        SemanticProfile.from_dict(
            "switch.outlet",
            {"semantic_profile": {"semantic_tags": ["power.outlet"]}},
            default_origin=MetadataOrigin.USER,
        ),
    )
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), mesa=runtime)
    access_key = _access_key(domains={"switch": "GREEN"})
    scoped = ScopedProfileStore(runtime.store, access_key, hass)
    assert scoped.get_device_parent is runtime.store.get_device_parent

    explained, outcome, _ = await _call(
        "mesa_explain_profile", {"entity_id": "switch.outlet"}, access_key, hass, data
    )
    assert outcome == "allowed"
    assert "parent_device" in json.dumps(explained)

    queried, outcome, _ = await _call(
        "mesa_query_profiles", {"devices": [strip_env["strip"]]}, access_key, hass, data
    )
    assert outcome == "allowed"
    assert [row["entity_id"] for row in queried["results"]] == ["switch.outlet"]


@pytest.mark.asyncio
async def test_a_denied_capability_gets_the_shared_capability_text(env):
    # The same refusal every other tool gives, so an agent knows what would change it.
    from custom_components.phoenix_mcp.tool_dispatch import _call_tool
    from custom_components.phoenix_mcp.tool_common import _CAP_FORBIDDEN_MESSAGE

    data = await _data_with_profiles(env)
    access_key = _access_key(cap_config_read="deny", domains={"light": "GREEN"})
    result, outcome, _ = await _call_tool("mesa_get_profile", {"entity_id": "light.a"}, access_key, env, data)
    assert outcome == "denied" and result["content"][0]["text"] == _CAP_FORBIDDEN_MESSAGE


@pytest.mark.asyncio
async def test_a_mesa_core_refusal_is_an_error_with_its_real_outcome(env):
    # mesa-core answers in a success-shaped body; the agent and the audit log must still see a refusal.
    data = await _data_with_profiles(env)
    access_key = _access_key(domains={"light": "GREEN"})
    payload, outcome, is_error = await _call("mesa_query_profiles", {"cursor": "not-a-cursor"}, access_key, env, data)
    assert payload["error"] == "invalid_cursor" and is_error is True and outcome == "invalid_request"
    payload, outcome, is_error = await _call("mesa_release_lease", {"lease_id": "nope"}, access_key, env, data)
    assert payload["error"] == "lease_not_found" and is_error is True and outcome == "not_found"


