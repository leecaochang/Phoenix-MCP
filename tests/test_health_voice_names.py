"""Entities Assist cannot tell apart by name, checked against what Assist itself answers."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.components import conversation
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_mock_service

from custom_components.phoenix_mcp.health import voice_names
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthSettings


def _ctx(hass: HomeAssistant, excluded: dict | None = None, prohibited: frozenset[str] = frozenset()) -> ScanContext:
    key = MagicMock()
    key.health_scope = HealthScope()
    ctx = ScanContext(hass, MagicMock(), key, HealthSettings(), excluded or {}, prohibited, utcnow())
    ctx.readable = lambda entity_id: True  # type: ignore[method-assign]
    return ctx


@pytest.fixture
async def home(hass: HomeAssistant) -> HomeAssistant:
    """A home with Assist, a kitchen and a hall, and a voice device in the kitchen."""
    assert await async_setup_component(hass, "homeassistant", {}) and await async_setup_component(hass, "conversation", {})
    for domain in ("light", "switch", "homeassistant"):
        async_mock_service(hass, domain, "turn_on")
    for name in ("Kitchen", "Hall"):
        ar.async_get(hass).async_create(name)
    entry = MockConfigEntry(domain="hub", entry_id="hub")
    entry.add_to_hass(hass)
    devices = dr.async_get(hass)
    speaker = devices.async_get_or_create(config_entry_id="hub", identifiers={("hub", "speaker")})
    devices.async_update_device(speaker.id, area_id="kitchen")
    hass.states.async_set("assist_satellite.kitchen", "idle")
    async_expose_entity(hass, "conversation", "assist_satellite.kitchen", False)
    return hass


def _entity(hass: HomeAssistant, entity_id: str, name: str, area: str | None, *, exposed: bool = True,
            aliases: list[str] | None = None) -> str:
    domain, object_id = entity_id.split(".")
    registry = er.async_get(hass)
    registry.async_get_or_create(domain, "hub", object_id, suggested_object_id=object_id, original_name=name)
    registry.async_update_entity(entity_id, area_id=area, **({"aliases": [er.COMPUTED_NAME, *aliases]} if aliases else {}))
    hass.states.async_set(entity_id, "off", {"friendly_name": name})
    async_expose_entity(hass, "conversation", entity_id, exposed)
    return entity_id


async def _say(hass: HomeAssistant, text: str) -> bool:
    """Whether Assist carries a command out, spoken to the kitchen's voice device."""
    [speaker] = dr.async_entries_for_config_entry(dr.async_get(hass), "hub")
    result = await conversation.async_converse(hass, text, None, Context(), device_id=speaker.id, language="en")
    return result.response.response_type.value == "action_done"


@pytest.mark.parametrize(("other", "areas", "shared"), [
    ("light.b", ("kitchen", "kitchen"), True),
    # The kind of entity makes no difference to Assist.
    ("switch.b", ("kitchen", "kitchen"), True),
    ("sensor.b", ("kitchen", "kitchen"), True),
    ("light.b", (None, None), True),
    # The speaker's area tells them apart.
    ("light.b", ("kitchen", "hall"), False),
    ("sensor.b", ("kitchen", None), False),
])
async def test_a_shared_name_is_reported_exactly_when_assist_fails_on_it(home: HomeAssistant, other, areas, shared):
    _entity(home, "light.a", "Zebra Lamp", areas[0])
    _entity(home, other, "zebra lamp", areas[1])
    found = await voice_names.shared_names(_ctx(home))
    assert bool(found) is shared
    assert await _say(home, "turn on zebra lamp") is not shared
    if shared:
        [finding] = found
        assert (finding.problem, finding.severity, finding.name, finding.manual) == (
            "voice_name_shared", "medium", "Zebra Lamp", "voice_rename")
        assert finding.evidence["entities"] == sorted(["light.a", other]) and finding.params == {"count": 2}
        assert finding.area == ("Kitchen" if areas[0] else None)


async def test_an_alias_counts_as_a_name_and_the_same_pair_is_one_finding(home: HomeAssistant):
    _entity(home, "light.a", "Reading Lamp", "kitchen", aliases=["zebra", "quagga"])
    _entity(home, "light.b", "Zebra", "kitchen", aliases=["Quagga"])
    [finding] = await voice_names.shared_names(_ctx(home))
    assert finding.evidence["entities"] == ["light.a", "light.b"]


async def test_only_what_assist_hears_counts_and_sensors_alone_rank_low(home: HomeAssistant):
    _entity(home, "light.a", "Zebra", "kitchen")
    _entity(home, "light.b", "Zebra", "kitchen", exposed=False)
    assert await voice_names.shared_names(_ctx(home)) == []
    _entity(home, "sensor.c", "Okapi", "kitchen")
    _entity(home, "sensor.d", "Okapi", "kitchen")
    [finding] = await voice_names.shared_names(_ctx(home))
    assert (finding.name, finding.severity) == ("Okapi", "low")
    assert await voice_names.shared_names(_ctx(home, prohibited=frozenset({"sensor.d"}))) == []
    assert await voice_names.shared_names(_ctx(home, {"entities": ["sensor.d"]})) == []


async def test_readings_of_one_device_are_left_out_but_not_what_it_controls(home: HomeAssistant):
    """A battery's level and its low warning share the name their integration gave them."""
    registry, [speaker] = er.async_get(home), dr.async_entries_for_config_entry(dr.async_get(home), "hub")
    for entity_id in ("sensor.battery", "binary_sensor.battery"):
        registry.async_update_entity(_entity(home, entity_id, "Lock Battery", None), device_id=speaker.id)
    assert await voice_names.shared_names(_ctx(home)) == []
    registry.async_update_entity(_entity(home, "switch.battery", "Lock Battery", None), device_id=speaker.id)
    [finding] = await voice_names.shared_names(_ctx(home))
    assert finding.params == {"count": 3} and finding.severity == "medium"


@pytest.mark.parametrize(("state", "told"), [("unknown", False), (40, False), (2, True)])
async def test_a_home_that_does_not_use_voice_is_not_told(home: HomeAssistant, state, told):
    home.states.async_remove("assist_satellite.kitchen")
    _entity(home, "light.a", "Zebra", "kitchen")
    _entity(home, "light.b", "Zebra", "kitchen")
    last = state if isinstance(state, str) else (utcnow() - timedelta(days=state)).isoformat()
    for agent in home.states.async_entity_ids("conversation"):
        home.states.async_set(agent, last)
    assert bool(await voice_names.shared_names(_ctx(home))) is told
