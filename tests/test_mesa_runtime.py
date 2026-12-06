"""MESA runtime startup tasks and host callbacks.

Covers sidecar developer-profile import (with the user-source skip), the
CallerContext mapping, TriggerValidator wiring, expand_target, orphan refresh, the
solar-elevation callback and the device inheritance layer.
"""

from __future__ import annotations

import json
import os
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.device_semantics import device_registry_snapshot, effective_entity_area_id
from custom_components.phoenix_mcp.mesa import (
    _build_get_entity_area,
    async_import_sidecar_profiles,
    async_refresh_trigger_issues,
    async_setup_mesa,
    build_caller_context,
    build_expand_target,
    evaluate_service_entities,
)
from custom_components.phoenix_mcp.mesa_core import MetadataOrigin, SemanticProfile
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord
from homeassistant.util.dt import utcnow


def _write_sidecar(hass: HomeAssistant, domain: str, body: dict) -> None:
    base = hass.config.path("custom_components", domain)
    os.makedirs(base, exist_ok=True)
    with open(os.path.join(base, "mesa_profile.json"), "w", encoding="utf-8") as fh:
        json.dump(body, fh)


def _access_key(persona: str = "voice_assistant") -> AccessKeyRecord:
    return AccessKeyRecord(
        id="tok-1",
        name="my_access_key",
        access_key_hash="x",
        created_at=utcnow(),
        created_by="admin",
        persona=persona,
        permissions=PermissionTree(),
    )


def test_mesa_area_callback_uses_child_device_effective_area(
    hass: HomeAssistant,
) -> None:
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    config_entry = MockConfigEntry(domain="test_integration", entry_id="mesa-child")
    config_entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("MESA child area")
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=config_entry.entry_id,
        identifiers={(config_entry.domain, "mesa-parent")},
    )
    registry.async_update_device(parent.id, area_id=area.id)
    child = registry.async_get_or_create_child(
        config_entry_id=config_entry.entry_id,
        identifiers={(config_entry.domain, "mesa-child")},
        parent_device_id=parent.id,
    )
    entity = er.async_get(hass).async_get_or_create(
        "switch",
        config_entry.domain,
        "mesa-child-switch",
        config_entry=config_entry,
        device_id=child.id,
    )

    assert _build_get_entity_area(hass)(entity.entity_id) == area.id


@pytest.mark.asyncio
async def test_sidecar_import_loads_developer_profile(hass: HomeAssistant):
    _write_sidecar(
        hass,
        "my_integration",
        {"semantic_profile": {"semantic_tags": ["climate.heating"]}},
    )
    runtime = await async_setup_mesa(hass, "advisory")
    count = await async_import_sidecar_profiles(hass, runtime)
    assert count == 1
    # Sidecars import as integration-scope profiles keyed by the component name.
    integration_profile = runtime.store.get_integration_profile("my_integration")
    assert integration_profile is not None
    # Sidecar without metadata_origin is stamped developer.
    assert integration_profile.metadata.source is MetadataOrigin.DEVELOPER


@pytest.mark.asyncio
async def test_sidecar_import_skips_user_authored_integration(hass: HomeAssistant):
    _write_sidecar(
        hass,
        "my_integration",
        {"semantic_profile": {"semantic_tags": ["climate.heating"]}},
    )
    runtime = await async_setup_mesa(hass, "advisory")
    # Operator already authored an integration profile: import must not clobber it.
    user_profile = SemanticProfile.from_dict(
        "my_integration",
        {"semantic_profile": {"semantic_tags": ["operator.custom"]}},
        default_origin=MetadataOrigin.USER,
    )
    runtime.store.set_integration_profile("my_integration", user_profile)

    count = await async_import_sidecar_profiles(hass, runtime)
    assert count == 0
    kept = runtime.store.get_integration_profile("my_integration")
    assert kept.semantic_tags == ["operator.custom"]


@pytest.mark.asyncio
async def test_get_entity_integration_maps_to_platform(hass: HomeAssistant):
    """The host callback maps an entity to the integration (platform) that made it."""
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa import _build_get_entity_integration

    entry = er.async_get(hass).async_get_or_create(
        "light", "hue", "uid_x", suggested_object_id="hue_lamp"
    )
    get_integration = _build_get_entity_integration(hass)
    assert get_integration(entry.entity_id) == "hue"
    assert get_integration("light.nonexistent") is None


@pytest.mark.asyncio
async def test_integration_profile_resolves_for_its_entities(hass: HomeAssistant):
    """An integration profile governs the entities that integration created.

    This holds even when those entities live under a different entity domain, where
    a domain profile keyed by the component name would not apply.
    """
    from homeassistant.helpers import entity_registry as er

    entry = er.async_get(hass).async_get_or_create(
        "switch", "yale_access_bluetooth", "uid_lock", suggested_object_id="front"
    )
    runtime = await async_setup_mesa(hass, "advisory")
    runtime.store.set_integration_profile(
        "yale_access_bluetooth",
        SemanticProfile.from_dict(
            "yale_access_bluetooth",
            {"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}},
        ),
    )
    assert runtime.resolver.has_profile(entry.entity_id)


@pytest.mark.asyncio
async def test_trigger_validator_flags_none_declared_entity(hass: HomeAssistant):
    runtime = await async_setup_mesa(hass, "advisory")
    # default_origin=USER mirrors what the admin profile API stamps on an
    # operator-authored profile. It matters here: an unconfirmed profile of
    # untrusted origin cannot assert triggers_automations: none on a helper domain
    # (mesa-core reads it as `likely`), so a source-less fixture would resolve away
    # the very declaration under test.
    runtime.store.set(
        "input_boolean.guest_mode",
        SemanticProfile.from_dict(
            "input_boolean.guest_mode",
            {
                "semantic_profile": {
                    "operational_boundaries": {"triggers_automations": "none"},
                }
            },
            default_origin=MetadataOrigin.USER,
        ),
    )
    # Author an automation that references the entity in a trigger.
    automations = hass.config.path("automations.yaml")
    with open(automations, "w", encoding="utf-8") as fh:
        fh.write(
            "- id: a1\n"
            "  trigger:\n"
            "    - platform: state\n"
            "      entity_id: input_boolean.guest_mode\n"
            "  action: []\n"
        )

    await async_refresh_trigger_issues(hass, runtime)
    assert any(
        issue.entity_id == "input_boolean.guest_mode" for issue in runtime.trigger_issues
    )


@pytest.mark.asyncio
async def test_trigger_validator_flags_entity_inheriting_none_from_domain(
    hass: HomeAssistant,
):
    """An entity inheriting none from a domain profile is still flagged.

    It has no profile of its own and is absent from the store's key set, so this
    works only because the host passes the entity registry as candidates.
    """
    runtime = await async_setup_mesa(hass, "advisory")
    runtime.store.set_domain_profile(
        "binary_sensor",
        SemanticProfile.from_dict(
            "binary_sensor",
            {
                "semantic_profile": {
                    "operational_boundaries": {"triggers_automations": "none"},
                }
            },
            default_origin=MetadataOrigin.USER,
        ),
    )
    hass.states.async_set("binary_sensor.porch_motion", "off")
    automations = hass.config.path("automations.yaml")
    with open(automations, "w", encoding="utf-8") as fh:
        fh.write(
            "- id: a2\n"
            "  trigger:\n"
            "    - platform: state\n"
            "      entity_id: binary_sensor.porch_motion\n"
            "  action: []\n"
        )

    await async_refresh_trigger_issues(hass, runtime)
    assert any(
        issue.entity_id == "binary_sensor.porch_motion"
        for issue in runtime.trigger_issues
    )


def _registry_env(hass: HomeAssistant):
    """A device with two entities, in an area on a floor, plus label wiring.

    Returns (device, entity_on_device, second_entity, area, floor_id, label_id)
    for the expand_target tests.
    """
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import floor_registry as fr
    from homeassistant.helpers import label_registry as lr
    from pytest_homeassistant.common import MockConfigEntry

    entry = MockConfigEntry(domain="test_integration", entry_id="exp1")
    entry.add_to_hass(hass)
    dev_reg = dr.async_get(hass)
    ent_reg = er.async_get(hass)
    area = ar.async_get(hass).async_create("Server Room")
    floor = fr.async_get(hass).async_create("Upstairs")
    ar.async_get(hass).async_update(area.id, floor_id=floor.floor_id)
    label = lr.async_get(hass).async_create("Holiday")

    device = dev_reg.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("test_integration", "dev1")})
    dev_reg.async_update_device(device.id, area_id=area.id)
    on_device = ent_reg.async_get_or_create(
        "light", "test_integration", "u1", config_entry=entry,
        suggested_object_id="rack", device_id=device.id)
    second = ent_reg.async_get_or_create(
        "sensor", "test_integration", "u2", config_entry=entry,
        suggested_object_id="rack_temp", device_id=device.id, original_name="Rack temperature")
    return device, on_device, second, area, floor.floor_id, label.label_id


@pytest.mark.asyncio
async def test_expand_target_resolves_device_area_floor_label(hass: HomeAssistant):
    from homeassistant.helpers import entity_registry as er

    device, on_device, second, area, floor_id, label_id = _registry_env(hass)
    ent_reg = er.async_get(hass)
    expand = build_expand_target(hass)

    # device_id: every enabled entity of the device.
    assert set(expand("device_id", device.id)) == {on_device.entity_id, second.entity_id}

    # area_id: entities of devices in the area count, UNLESS the entity is
    # assigned its own (different) area; a directly-assigned entity counts too.
    ar.async_get(hass).async_create("Somewhere else")  # Core refuses an area it does not have
    ent_reg.async_update_entity(second.entity_id, area_id="somewhere_else")
    direct = ent_reg.async_get_or_create(
        "switch", "test_integration", "u3", suggested_object_id="rack_plug")
    ent_reg.async_update_entity(direct.entity_id, area_id=area.id)
    assert set(expand("area_id", area.id)) == {on_device.entity_id, direct.entity_id}

    # floor_id covers the areas on the floor.
    assert set(expand("floor_id", floor_id)) == {on_device.entity_id, direct.entity_id}

    # label_id: labeled entities plus entities of labeled devices.
    from homeassistant.helpers import device_registry as dr
    ent_reg.async_update_entity(direct.entity_id, labels={label_id})
    dr.async_get(hass).async_update_device(device.id, labels={label_id})
    assert set(expand("label_id", label_id)) == {
        direct.entity_id, on_device.entity_id, second.entity_id}

    # Disabled entities never expand (they produce no state or events).
    ent_reg.async_update_entity(
        on_device.entity_id, disabled_by=er.RegistryEntryDisabler.USER)
    assert on_device.entity_id not in expand("device_id", device.id)

    # Unknown refs and kinds resolve to nothing, never raise.
    assert expand("device_id", "nope") == []
    assert expand("area_id", "nope") == []
    assert expand("floor_id", "nope") == []
    assert expand("label_id", "nope") == []
    assert expand("service_id", "whatever") == []


@pytest.mark.asyncio
async def test_registry_walks_from_a_worker_thread_run_on_the_event_loop(hass: HomeAssistant):
    # mesa-core calls these from its worker threads; Home Assistant changes its
    # registries on the loop, so a walk from another thread can meet a registry
    # mid-change ("dictionary changed size during iteration").
    import threading
    from unittest.mock import patch

    from custom_components.phoenix_mcp import mesa as mesa_mod

    device, on_device, second, area, _floor_id, _label_id = _registry_env(hass)
    get_area, expand = _build_get_entity_area(hass), build_expand_target(hass)
    walked_on: list[int] = []
    real_snapshot = mesa_mod.device_registry_snapshot

    def recording_snapshot(*args):
        walked_on.append(threading.get_ident())
        return real_snapshot(*args)

    with patch.object(mesa_mod, "device_registry_snapshot", recording_snapshot):
        area_id = await hass.async_add_executor_job(get_area, on_device.entity_id)
        expanded = await hass.async_add_executor_job(expand, "device_id", device.id)
        # On the loop itself the callbacks run directly.
        assert get_area(on_device.entity_id) == area.id

    assert area_id == area.id
    assert set(expanded) == {on_device.entity_id, second.entity_id}
    assert walked_on and set(walked_on) == {hass.loop_thread_id}


@pytest.mark.asyncio
async def test_trigger_validator_flags_none_entity_behind_device_trigger(
    hass: HomeAssistant,
):
    """An entity declared triggers_automations none is flagged as stale.

    The automation references it ONLY through a device trigger (no entity_id
    anywhere in the config), which is the core expand_target case.
    """
    device, on_device, _second, _area, _floor, _label = _registry_env(hass)
    runtime = await async_setup_mesa(hass, "advisory")
    runtime.store.set(
        on_device.entity_id,
        SemanticProfile.from_dict(
            on_device.entity_id,
            {
                "semantic_profile": {
                    "operational_boundaries": {"triggers_automations": "none"},
                }
            },
            default_origin=MetadataOrigin.USER,
        ),
    )
    automations = hass.config.path("automations.yaml")
    with open(automations, "w", encoding="utf-8") as fh:
        fh.write(
            "- id: a_dev\n"
            "  trigger:\n"
            "    - platform: device\n"
            f"      device_id: {device.id}\n"
            "      domain: light\n"
            "      type: turned_on\n"
            "  action: []\n"
        )

    await async_refresh_trigger_issues(hass, runtime)
    assert any(
        issue.entity_id == on_device.entity_id and issue.role == "trigger"
        for issue in runtime.trigger_issues
    )


@pytest.mark.asyncio
@pytest.mark.fail_open("a registry failure expanding a device target")
async def test_trigger_validator_reports_a_target_it_could_not_expand(hass: HomeAssistant):
    """A registry failure while expanding a device target marks the automation uninspectable.

    An empty expansion would read as an automation touching nothing and hide the protected
    entities its target covers; the informational callers keep their empty answer.
    """
    device, _on_device, _second, _area, _floor, _label = _registry_env(hass)
    runtime = await async_setup_mesa(hass, "advisory")
    with open(hass.config.path("automations.yaml"), "w", encoding="utf-8") as fh:
        fh.write(
            "- id: a_dev\n"
            "  trigger: []\n"
            "  action:\n"
            "    - action: light.turn_on\n"
            f"      target: {{device_id: {device.id}}}\n"
        )

    with patch(  # Core cannot: a registry read that raises
        "homeassistant.helpers.entity_registry.async_entries_for_device",
        autospec=True, side_effect=RuntimeError("registry unavailable"),
    ):
        await async_refresh_trigger_issues(hass, runtime)
        assert build_expand_target(hass)("device_id", device.id) == []

    assert [(issue.automation_id, issue.severity) for issue in runtime.trigger_issues] == [("a_dev", "error")]


@pytest.mark.asyncio
async def test_refresh_orphans_covers_entity_area_integration(hass: HomeAssistant):
    """refresh_orphans flags entity, area, and integration profiles whose target is
    gone.

    Live ones are left alone. Phoenix MCP computes these host-side so every list
    holds bare keys rather than mesa-core's reserved scoped keys.
    """
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa import refresh_orphans

    # A live entity from the "hue" integration in a live area.
    area = ar.async_get(hass).async_create("Real Area")
    entry = er.async_get(hass).async_get_or_create(
        "light", "hue", "uid_live", suggested_object_id="live"
    )

    runtime = await async_setup_mesa(hass, "advisory")

    def _profile(key: str) -> SemanticProfile:
        return SemanticProfile.from_dict(
            key, {"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}
        )

    # Live targets must NOT be flagged.
    runtime.store.set(entry.entity_id, _profile(entry.entity_id))
    runtime.store.set_area_profile(area.id, _profile(area.id))
    runtime.store.set_integration_profile("hue", _profile("hue"))
    # Dead targets must be flagged.
    runtime.store.set("light.ghost", _profile("light.ghost"))
    runtime.store.set_area_profile("ghost_area", _profile("ghost_area"))
    runtime.store.set_integration_profile("removed_integration", _profile("removed_integration"))

    refresh_orphans(hass, runtime)

    assert runtime.orphans == ["light.ghost"]
    assert runtime.orphan_areas == ["ghost_area"]
    assert runtime.orphan_integrations == ["removed_integration"]


@pytest.mark.asyncio
async def test_async_wipe_clears_all_profiles_and_caches(hass: HomeAssistant):
    """MesaRuntime.async_wipe empties every profile level and the cached lists."""
    runtime = await async_setup_mesa(hass, "advisory")

    def _profile(key: str) -> SemanticProfile:
        return SemanticProfile.from_dict(
            key, {"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}
        )

    runtime.store.set("light.kitchen", _profile("light.kitchen"))
    runtime.store.set_domain_profile("lock", _profile("lock"))
    runtime.store.set_area_profile("kitchen", _profile("kitchen"))
    runtime.store.set_integration_profile("hue", _profile("hue"))
    runtime.dismissed_suggestions.add("some-suggestion")
    runtime.orphans = ["light.ghost"]
    runtime.suggestions = ["s1"]
    assert runtime.backend.list_keys()  # something is stored

    async with runtime.lock:
        await runtime.async_wipe()

    assert runtime.backend.list_keys() == []
    assert runtime.store.get("light.kitchen") is None
    assert runtime.store.get_domain_profile("lock") is None
    assert runtime.store.get_area_profile("kitchen") is None
    assert runtime.store.get_integration_profile("hue") is None
    assert runtime.dismissed_suggestions == set()
    assert runtime.orphans == [] and runtime.suggestions == []


def test_build_caller_context_maps_access_key():
    ctx = build_caller_context(_access_key("automation_builder"), session_id="sess-9")
    assert ctx.caller_id == "tok-1"
    assert ctx.display_name == "my_access_key"
    assert ctx.roles == ["automation_builder"]
    assert ctx.is_authenticated is True
    assert ctx.session_id == "sess-9"


@pytest.mark.asyncio
async def test_solar_elevation_callback_wired_and_matches_astral(hass: HomeAssistant):
    """The enforcer's temporal evaluator gets a working get_solar_elevation.

    The value is oracle-checked against an astral Location built from Home Assistant's
    configuration, so the test holds for any test-harness lat/long, not a hardcoded expectation.
    """
    from datetime import datetime, timezone

    from astral import LocationInfo
    from astral.location import Location

    runtime = await async_setup_mesa(hass, "advisory")
    callback = runtime.enforcer.temporal.get_solar_elevation
    assert callback is not None

    config = hass.config
    location = Location(LocationInfo("", "", str(config.time_zone), config.latitude, config.longitude))
    at = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)
    assert callback(at) == pytest.approx(float(location.solar_elevation(at, config.elevation)))
    naive = datetime(2026, 6, 21, 9, 30)
    assert callback(naive) == pytest.approx(float(location.solar_elevation(naive, config.elevation)))


@pytest.mark.asyncio
async def test_solar_elevation_uses_no_core_function_marked_for_removal(
    hass: HomeAssistant, caplog, monkeypatch,
):
    """The elevation needs no deprecated Core helper: nothing is logged, and it survives the helper's removal.

    Core deprecated helpers.sun.get_astral_location for removal in 2027.7; deleting it here is that release.
    """
    import logging
    from datetime import datetime, timezone

    from homeassistant.helpers import sun as sun_mod

    from custom_components.phoenix_mcp.mesa import _build_get_solar_elevation

    at = datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)
    caplog.set_level(logging.WARNING)
    assert _build_get_solar_elevation(hass)(at) is not None
    assert "deprecated" not in caplog.text.lower()

    monkeypatch.delattr(sun_mod, "get_astral_location", raising=False)
    assert _build_get_solar_elevation(hass)(at) is not None


@pytest.mark.asyncio
async def test_solar_elevation_callback_fails_closed(hass: HomeAssistant, monkeypatch, caplog):
    """Any astral failure returns None (mesa-core treats it as unevaluable) and is logged once, at debug."""
    import logging
    from datetime import datetime, timezone

    from custom_components.phoenix_mcp.mesa import _build_get_solar_elevation

    def _boom(_hass):
        raise RuntimeError("no location")

    monkeypatch.setattr("custom_components.phoenix_mcp.mesa.sun_mod.get_astral_observer", _boom)  # Core cannot: a location lookup that raises
    callback = _build_get_solar_elevation(hass)
    with caplog.at_level(logging.DEBUG, logger="custom_components.phoenix_mcp.mesa"):
        assert callback(datetime(2026, 6, 21, 12, 0, tzinfo=timezone.utc)) is None
        assert callback(datetime(2026, 6, 21, 13, 0, tzinfo=timezone.utc)) is None
    records = [r for r in caplog.records if "sun's elevation" in r.getMessage()]
    assert len(records) == 1 and records[0].levelno == logging.DEBUG


# --- device inheritance level -----------------------------------------------


def _make_device(hass: HomeAssistant, name: str = "Front Door Lock"):
    """A device registry entry with a config entry to hang entities on."""
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers import device_registry as dr

    entry = ConfigEntry(
        version=1, minor_version=1, domain="demo", title="demo", data={}, source="user",
        options={}, unique_id=None, discovery_keys={}, subentries_data=(),
    )
    hass.config_entries._entries[entry.entry_id] = entry
    return dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("demo", name)},
        name=name,
    )


@pytest.mark.asyncio
async def test_get_entity_device_maps_to_the_owning_device(hass: HomeAssistant):
    """The callback answers with the owning device unconditionally.

    Unlike the device read inside the area callback, which fires only when the
    entity has no area of its own, the owning device is the answer whether or not
    the entity is separately placed.
    """
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa import _build_get_entity_device

    device = _make_device(hass)
    entry = er.async_get(hass).async_get_or_create(
        "lock", "demo", "uid_lock", device_id=device.id, suggested_object_id="front",
        original_name="Front lock",
    )
    ar.async_get(hass).async_create("Hallway")  # Core refuses an area it does not have
    er.async_get(hass).async_update_entity(entry.entity_id, area_id="hallway")

    get_device = _build_get_entity_device(hass)
    assert get_device(entry.entity_id) == device.id
    assert get_device("lock.nonexistent") is None


@pytest.mark.asyncio
async def test_one_device_profile_governs_every_entity_the_device_owns(hass: HomeAssistant):
    """The point of the layer: author once, cover the whole physical device.

    Per-entity profiles can express the same policy only by being written for
    each entity, and cannot cover an entity the device grows later.
    """
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa_core import ControlMode

    device = _make_device(hass)
    registry = er.async_get(hass)
    owned = [
        registry.async_get_or_create(
            domain, "demo", f"uid_{domain}", device_id=device.id,
            suggested_object_id="front",
        ).entity_id
        for domain in ("lock", "sensor", "binary_sensor")
    ]

    runtime = await async_setup_mesa(hass, "advisory")
    runtime.store.set_device_profile(
        device.id,
        SemanticProfile.from_dict(
            device.id,
            {"semantic_profile": {"operational_boundaries": {"control_mode": "read_only"}}},
            default_origin=MetadataOrigin.USER,
        ),
    )

    for entity_id in owned:
        effective = runtime.resolver.resolve(entity_id)
        assert effective.operational_boundaries.control_mode is ControlMode.READ_ONLY, entity_id

    # An entity the device does not own is untouched by it.
    other = registry.async_get_or_create(
        "light", "demo", "uid_elsewhere", suggested_object_id="hall"
    ).entity_id
    assert runtime.resolver.resolve(other).operational_boundaries.control_mode is not ControlMode.READ_ONLY


@pytest.mark.asyncio
async def test_device_layer_tightens_and_scope_only_breaks_ties(hass: HomeAssistant):
    """The device layer composes by restrictiveness, not by scope.

    Device sits between entity and area in scope rank, but on control_mode the most
    restrictive declared value wins and scope only breaks a tie between equally
    restrictive ones. So a device profile is not "overridden" by a more permissive
    entity profile; layers only tighten, which is the same property that makes
    hiding one from a caller unsafe.
    """
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.mesa_core import ControlMode

    device = _make_device(hass)
    entry = er.async_get(hass).async_get_or_create(
        "lock", "demo", "uid_rank", device_id=device.id, suggested_object_id="rank",
        original_name="Rank lock",
    )
    ar.async_get(hass).async_create("Hallway")  # Core refuses an area it does not have
    er.async_get(hass).async_update_entity(entry.entity_id, area_id="hallway")
    runtime = await async_setup_mesa(hass, "advisory")

    def _profile(key: str, mode: str) -> SemanticProfile:
        return SemanticProfile.from_dict(
            key,
            {"semantic_profile": {"operational_boundaries": {"control_mode": mode}}},
            default_origin=MetadataOrigin.USER,
        )

    # The device tightens the area's confirm to read_only.
    runtime.store.set_area_profile("hallway", _profile("hallway", "confirm"))
    runtime.store.set_device_profile(device.id, _profile(device.id, "read_only"))
    assert runtime.resolver.resolve(entry.entity_id).operational_boundaries.control_mode is (
        ControlMode.READ_ONLY
    )

    # A MORE PERMISSIVE entity profile does not win, because it is not a scope
    # contest: read_only outranks confirm regardless of which layer declared it.
    runtime.store.set(entry.entity_id, _profile(entry.entity_id, "confirm"))
    assert runtime.resolver.resolve(entry.entity_id).operational_boundaries.control_mode is (
        ControlMode.READ_ONLY
    )

    # Scope decides only when the values are equally restrictive, and then the
    # more specific layer is credited.
    runtime.store.set(entry.entity_id, _profile(entry.entity_id, "read_only"))
    explanation = runtime.resolver.explain(entry.entity_id)
    control = next(
        f for f in explanation.explanation
        if f.field_path == "operational_boundaries.control_mode"
    )
    assert control.provided_by_level == "entity"


@pytest.mark.asyncio
async def test_the_enforcer_resolves_over_the_unfiltered_store(hass: HomeAssistant):
    """Enforcement must never see a per-access-key view of the profile store.

    Every inheritance layer only tightens, so a store that hides layers yields a
    MORE permissive effective profile than the operator authored, and nothing in
    a resolution marks a layer as missing: a scoped resolution is
    indistinguishable from a deployment that genuinely has no such profile.
    Backing the enforcer with a scoped view would therefore convert reduced
    visibility into reduced policy. Scoping belongs to the retrieval tools, which
    filter which ENTITIES a caller may address, never which layers apply to one.
    """
    from custom_components.phoenix_mcp.mesa_tools import ScopedProfileStore

    runtime = await async_setup_mesa(hass, "enforced")

    assert runtime.enforcer.store is runtime.store
    assert runtime.enforcer.resolver.store is runtime.store
    assert not isinstance(runtime.enforcer.store, ScopedProfileStore)
    assert not isinstance(runtime.enforcer.resolver.store, ScopedProfileStore)


# --- calendar time windows -------------------------------------------------------


def _calendar_window(runtime, entity_id="light.c", calendar="calendar.holiday", *, negate=False):
    condition = {"type": "calendar_entity", "calendar_entity": calendar}
    if negate:
        condition["negate"] = True
    runtime.store.set(entity_id, SemanticProfile.from_dict(entity_id, {"semantic_profile": {"operational_boundaries": {
        "control_mode": "autonomous",
        "temporal_constraints": [{"id": "hol", "condition": condition, "effect": {"control_mode": "read_only"},
                                  "human_reason": "only on holidays"}],
    }}}, default_origin=MetadataOrigin.USER))


def _calendar_verdict(runtime):
    key = AccessKeyRecord(id="k", name="k", access_key_hash="x", created_at=utcnow(), created_by="t",
                          permissions=PermissionTree())
    return evaluate_service_entities(
        runtime, "advisory", key, ["light.c"], domain="light", service="turn_on", service_data={}, session_id="s",
    )


@pytest.mark.parametrize(("state", "active"), [
    ("on", True), ("off", False), ("unavailable", True), ("unknown", True), (None, True),
])
async def test_a_calendar_window_follows_the_calendar_and_fails_closed(hass, state, active):
    runtime = await async_setup_mesa(hass, "advisory")
    _calendar_window(runtime)
    if state is not None:
        hass.states.async_set("calendar.holiday", state)
    verdict = _calendar_verdict(runtime)
    assert bool(verdict.blocked) is active, verdict


async def test_a_negated_calendar_window_inverts_only_a_known_state(hass):
    runtime = await async_setup_mesa(hass, "advisory")
    _calendar_window(runtime, negate=True)
    hass.states.async_set("calendar.holiday", "off")
    assert _calendar_verdict(runtime).blocked
    hass.states.async_set("calendar.holiday", "on")
    assert not _calendar_verdict(runtime).blocked
    hass.states.async_set("calendar.holiday", "unavailable")
    assert _calendar_verdict(runtime).blocked


# --- area lookup -----------------------------------------------------------------


async def test_an_area_lookup_takes_no_registry_snapshot(hass):
    """The lookup runs once per resolved entity, so it must not walk every device."""
    entry = MockConfigEntry(domain="test", entry_id="area-lookup")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "a")})
    area = ar.async_get(hass).async_create("Kitchen")
    dr.async_get(hass).async_update_device(device.id, area_id=area.id)
    entity = er.async_get(hass).async_get_or_create("light", "test", "a", config_entry=entry, device_id=device.id)
    with patch("custom_components.phoenix_mcp.device_semantics.device_registry_snapshot_from_registry",
               side_effect=AssertionError("walked the device registry")):
        assert _build_get_entity_area(hass)(entity.entity_id) == area.id


async def test_area_lookup_matches_the_snapshot_for_every_shape(hass):
    entry = MockConfigEntry(domain="test", entry_id="area-parity")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    rooms = ar.async_get(hass)
    kitchen, hall = rooms.async_create("Kitchen").id, rooms.async_create("Hall").id
    main = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "main")})
    devices.async_update_device(main.id, area_id=kitchen)
    bare = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "bare")})
    registry = er.async_get(hass)
    entities = [
        registry.async_get_or_create("light", "test", "own", config_entry=entry, device_id=main.id),
        registry.async_get_or_create("light", "test", "via", config_entry=entry, device_id=main.id),
        registry.async_get_or_create("light", "test", "none", config_entry=entry, device_id=bare.id),
        registry.async_get_or_create("light", "test", "free", config_entry=entry),
    ]
    registry.async_update_entity(entities[0].entity_id, name="Own", area_id=hall)
    if hasattr(devices, "async_get_or_create_child"):
        part = devices.async_get_or_create_child(
            config_entry_id=entry.entry_id, identifiers={("test", "part")}, parent_device_id=main.id)
        entities.append(registry.async_get_or_create("light", "test", "part", config_entry=entry, device_id=part.id))
    lookup = _build_get_entity_area(hass)
    snapshot = device_registry_snapshot(hass)
    for entity in entities:
        expected = effective_entity_area_id(registry.async_get(entity.entity_id), snapshot)
        assert lookup(entity.entity_id) == expected
    assert lookup("light.ghost") is None
