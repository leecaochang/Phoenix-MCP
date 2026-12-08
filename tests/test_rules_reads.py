"""Hide makes an entity indistinguishable from one that does not exist, for every key and grant.

The read tools answer a hidden entity exactly as they answer a missing one, so the answer leaks
neither its existence nor its state. Discovery shows a Confirm or Read-only rule so an agent can
plan, and never shows anything for a hidden entity. A Health grant is held to the rules at the
moment it reads, whatever its stored scan says: it cannot read a hidden entity or write a
Read-only one.
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN, DURABLE_STATE_KEY
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.scope import HealthScope
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.policy_engine import (
    Permission, resolve, resolve_config_entry_registry_access, resolve_config_entry_registry_write,
    resolve_statistic_read,
)
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.rules import GlobalRules
from custom_components.phoenix_mcp.rules_gate import evaluate_service_entities
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from tests.runtime_fixtures import settings_store


def _key(*, pass_through: bool = False) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="reader", access_key_hash="x", created_at=utcnow(), created_by="t",
        pass_through=pass_through, cap_search="allow", cap_registry_read="allow", cap_camera_read="allow",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN")
                                            for domain in ("light", "camera", "lock")}),
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    data = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


def _text(result) -> str:
    return result[0]["content"][0]["text"]


def _seen(result, entity_id: str, stand_in: str) -> str:
    """What the agent receives from a read, with the asked-for id replaced, to compare two answers."""
    return json.dumps(result[0], sort_keys=True).replace(entity_id, stand_in)


_READS = [
    ("get_state", lambda entity_id: {"entity_id": entity_id}),
    ("describe_entity", lambda entity_id: {"entity_id": entity_id}),
    ("find_available_actions", lambda entity_id: {"entity_id": entity_id}),
    ("get_history", lambda entity_id: {"entity_id": entity_id}),
]


@pytest.mark.parametrize("pass_through", [False, True])
@pytest.mark.parametrize(("tool", "args"), _READS, ids=[name for name, _ in _READS])
async def test_a_hidden_entity_answers_like_a_missing_one(hass: HomeAssistant, tool, args, pass_through):
    """The read of a hidden light is byte-identical to the read of a light that never existed."""
    er.async_get(hass).async_get_or_create("light", "demo", "secret", suggested_object_id="secret")
    hass.states.async_set("light.secret", "on", {"friendly_name": "Secret lamp"})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.secret", "hide")
    key = _key(pass_through=pass_through)

    hidden = await _call_tool(tool, args("light.secret"), key, hass, data, request_id="rid")
    missing = await _call_tool(tool, args("light.nothing"), key, hass, data, request_id="rid")

    assert _seen(hidden, "light.secret", "light.x") == _seen(missing, "light.nothing", "light.x")
    assert "Forbidden" not in _text(hidden)
    assert "Secret lamp" not in _text(hidden)


@pytest.mark.parametrize("pass_through", [False, True])
async def test_search_lists_no_hidden_entity(hass: HomeAssistant, pass_through):
    """A hidden entity never appears in a search, whatever matches it."""
    for name in ("secret", "open"):
        er.async_get(hass).async_get_or_create("light", "demo", name, suggested_object_id=name)
        hass.states.async_set(f"light.{name}", "on", {"friendly_name": f"{name.title()} lamp"})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.secret", "hide")

    result = await _call_tool("search_entities", {"query": "lamp"}, _key(pass_through=pass_through), hass, data,
                              request_id="rid")

    assert result[1] == "allowed"
    assert "light.open" in _text(result)
    assert "light.secret" not in _text(result) and "Secret lamp" not in _text(result)


async def test_a_hidden_camera_picture_answers_like_a_missing_camera(hass: HomeAssistant):
    """get_entity_image of a hidden camera answers as it does for a camera that does not exist."""
    hass.states.async_set("camera.secret", "idle", {"friendly_name": "Secret camera"})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "camera.secret", "hide")
    key = _key()

    hidden = await _call_tool("get_entity_image", {"entity_id": "camera.secret"}, key, hass, data, request_id="rid")
    missing = await _call_tool("get_entity_image", {"entity_id": "camera.nothing"}, key, hass, data, request_id="rid")

    assert _seen(hidden, "camera.secret", "camera.x") == _seen(missing, "camera.nothing", "camera.x")
    assert "Forbidden" not in _text(hidden)


@pytest.mark.parametrize("mode", ["confirm", "read_only"])
async def test_discovery_shows_a_confirm_or_read_only_rule(hass: HomeAssistant, mode):
    """describe_entity and the search row say which rule holds the entity, so an agent can plan."""
    er.async_get(hass).async_get_or_create("lock", "demo", "front", suggested_object_id="front")
    hass.states.async_set("lock.front", "locked", {"friendly_name": "Front lock"})
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "lock.front", mode)
    key = _key()

    described = json.loads(_text(await _call_tool("describe_entity", {"entity_id": "lock.front"}, key, hass, data,
                                                   request_id="rid")))
    assert described["rule"] == mode
    assert described["rule_note"]
    found = json.loads(_text(await _call_tool("search_entities", {"query": "front"}, key, hass, data, request_id="rid")))
    assert mode in json.dumps(found)


async def test_discovery_shows_no_rule_for_an_unruled_entity(hass: HomeAssistant):
    """An entity under no rule carries no rule field."""
    er.async_get(hass).async_get_or_create("lock", "demo", "front", suggested_object_id="front")
    hass.states.async_set("lock.front", "locked")
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "light", "confirm")
    described = json.loads(_text(await _call_tool("describe_entity", {"entity_id": "lock.front"}, _key(), hass, data,
                                                  request_id="rid")))
    assert "rule" not in described and "rule_note" not in described


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_pass_through_key_is_held_to_the_rules(hass: HomeAssistant, mode):
    """A pass-through key reads a Read-only entity but cannot write it, and cannot see a hidden one."""
    hass.states.async_set("lock.front", "locked")
    data = _data(hass)
    key = _key(pass_through=True)
    assert resolve("lock.front", key, hass) == Permission.WRITE
    await data.rules.async_set(hass, "entities", "lock.front", mode)
    assert resolve("lock.front", key, hass) == (Permission.READ if mode == "read_only" else Permission.NO_ACCESS)


# --- Health grants ------------------------------------------------------------------


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


async def _grant(hass: HomeAssistant, data: PhoenixData):
    user = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    return await data.health.async_start(user.id)


async def test_an_entity_hidden_after_the_scan_is_unreadable_to_the_grant(hass: HomeAssistant, health):
    """A rule set after the stored scan applies to the grant's next read."""
    hass.states.async_set("switch.vault_power", "on")
    health.health_store.add_scan({"id": "s1", "findings": [], "coverage": {}, "prohibited": []})
    key = await _grant(hass, health)
    assert resolve("switch.vault_power", key, hass) == Permission.READ
    await health.rules.async_set(hass, "entities", "switch.vault_power", "hide")
    assert resolve("switch.vault_power", key, hass) == Permission.NO_ACCESS


async def test_a_grant_started_before_any_scan_cannot_read_a_hidden_entity(hass: HomeAssistant, health):
    """With no stored scan the grant's snapshot is empty, yet Hide still holds."""
    hass.states.async_set("switch.vault_power", "on")
    hass.states.async_set("light.hall", "on")
    await health.rules.async_set(hass, "entities", "switch.vault_power", "hide")
    key = await _grant(hass, health)
    assert resolve("switch.vault_power", key, hass) == Permission.NO_ACCESS
    assert resolve("light.hall", key, hass) == Permission.READ


async def test_clear_scan_results_keeps_a_hidden_entity_unreadable(hass: HomeAssistant, health):
    """Clear Scan Results drops the scan's snapshot, not the rule's current answer."""
    hass.states.async_set("switch.vault_power", "on")
    await health.rules.async_set(hass, "entities", "switch.vault_power", "hide")
    health.health_store.add_scan({"id": "s1", "findings": [], "coverage": {}, "prohibited": ["switch.vault_power"]})
    key = await _grant(hass, health)
    assert resolve("switch.vault_power", key, hass) in (Permission.DENY, Permission.NO_ACCESS)
    assert await health.health.async_clear_results()
    assert resolve("switch.vault_power", key, hass) == Permission.NO_ACCESS


async def test_a_grant_cannot_write_a_read_only_entity_its_fix_would_change(hass: HomeAssistant, health):
    """A fix's write reach is capped to read once the entity is Read-only."""
    hass.states.async_set("switch.vault_power", "on")
    key = await _grant(hass, health)
    key.health_scope = HealthScope(write_entities=frozenset({"switch.vault_power"}))
    assert resolve("switch.vault_power", key, hass) == Permission.WRITE
    await health.rules.async_set(hass, "entities", "switch.vault_power", "read_only")
    assert resolve("switch.vault_power", key, hass) == Permission.READ


async def test_a_config_entry_with_a_hidden_entity_is_denied_to_the_grant(hass: HomeAssistant, health):
    """An integration entry owning an entity hidden now is refused as a whole."""
    entry = MockConfigEntry(domain="demo_power", title="Power")
    entry.add_to_hass(hass)
    switch = er.async_get(hass).async_get_or_create("switch", "demo_power", "vault", config_entry=entry)
    hass.states.async_set(switch.entity_id, "on")
    key = await _grant(hass, health)
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.READ
    await health.rules.async_set(hass, "entities", switch.entity_id, "hide")
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) in (Permission.DENY, Permission.NO_ACCESS)


async def test_a_read_only_entity_caps_a_health_repair_of_its_config_entry(hass: HomeAssistant, health):
    """An entry an open fix may write drops to READ while one of its entities is Read-only."""
    import dataclasses

    entry = MockConfigEntry(domain="demo_power", title="Power")
    entry.add_to_hass(hass)
    switch = er.async_get(hass).async_get_or_create("switch", "demo_power", "vault", config_entry=entry)
    hass.states.async_set(switch.entity_id, "on")
    key = await _grant(hass, health)
    key = dataclasses.replace(key, health_scope=dataclasses.replace(
        key.health_scope, write_entries=frozenset({entry.entry_id})))
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.WRITE
    await health.rules.async_set(hass, "domains", "switch", "read_only")
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.READ
    await health.rules.async_set(hass, "domains", "switch", "hide")
    assert resolve_config_entry_registry_write(entry.entry_id, key, hass) == Permission.DENY


async def test_a_running_request_keeps_its_guardrails_when_the_entry_unloads(hass: HomeAssistant):
    """Unload pops the runtime, but the process-wide state keeps the rules a running request is judged by."""
    lamp = er.async_get(hass).async_get_or_create("light", "hub", "lamp").entity_id
    hass.states.async_set(lamp, "on")
    rules = GlobalRules()
    rules._rules["entities"][lamp] = "hide"
    rules._restricts = True
    data = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock(), hass=hass, rules=rules)
    hass.data[DOMAIN] = data
    hass.data[DURABLE_STATE_KEY] = SimpleNamespace(rules=rules)
    key = _key(pass_through=True)
    assert resolve(lamp, key, hass) == Permission.NO_ACCESS
    hass.data.pop(DOMAIN)
    assert resolve(lamp, key, hass) == Permission.NO_ACCESS
    assert evaluate_service_entities(hass, key, [lamp]).blocked


def _passthrough() -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="reader", access_key_hash="x", created_at=utcnow(),
                           created_by="t", pass_through=True, cap_search="allow", cap_registry_read="allow",
                           cap_integration_write="allow")


async def test_the_json_context_of_a_pass_through_key_follows_the_guardrails(hass: HomeAssistant):
    """Hide drops the entity from the document and Read-only stops it claiming READ/WRITE."""
    from custom_components.phoenix_mcp.tool_dispatch import _build_context_json

    for name in ("secret", "open", "front"):
        domain = "lock" if name == "front" else "light"
        er.async_get(hass).async_get_or_create(domain, "demo", name, suggested_object_id=name)
        hass.states.async_set(f"{domain}.{name}", "on")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.secret", "hide")
    await data.rules.async_set(hass, "entities", "lock.front", "read_only")
    rows = {row["entity_id"]: row["permission"] for row in _build_context_json(_passthrough(), hass)["entities"]}
    assert rows == {"light.open": "READ/WRITE", "lock.front": "READ"}


async def test_an_unreadable_rules_file_empties_the_json_context_of_a_pass_through_key(hass: HomeAssistant):
    from custom_components.phoenix_mcp.tool_dispatch import _build_context_json

    er.async_get(hass).async_get_or_create("light", "demo", "open", suggested_object_id="open")
    hass.states.async_set("light.open", "on")
    data = _data(hass)
    data.rules.unreadable = "unreadable"
    data.rules._restricts = True
    assert _build_context_json(_passthrough(), hass)["entities"] == []


async def test_a_pass_through_key_does_not_see_an_integration_a_guardrail_hides(hass: HomeAssistant):
    """The config entry list, external statistics and integration logs judge the entry like a scoped key."""
    from custom_components.phoenix_mcp.tools.logs import _visible_logger_domains

    entry = MockConfigEntry(domain="canint", title="Canint Hub")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("sensor", "canint", "one", suggested_object_id="one", config_entry=entry)
    hass.states.async_set("sensor.one", "1")
    data = _data(hass)
    key = _passthrough()
    shown = await _call_tool("list_integrations", {}, key, hass, data, request_id="rid")
    assert "Canint Hub" in _text(shown)
    assert resolve_statistic_read("canint:total", key, hass) == Permission.READ
    assert "canint" in _visible_logger_domains(key, hass)

    await data.rules.async_set(hass, "integrations", "canint", "hide")
    hidden = await _call_tool("list_integrations", {}, key, hass, data, request_id="rid")
    assert "Canint Hub" not in _text(hidden)
    assert resolve_statistic_read("canint:total", key, hass) == Permission.NOT_FOUND
    assert "canint" not in _visible_logger_domains(key, hass)


async def test_a_hidden_integration_hides_an_entry_that_owns_nothing_from_a_pass_through_key(hass: HomeAssistant):
    entry = MockConfigEntry(domain="bare", title="Bare Hub")
    entry.add_to_hass(hass)
    data = _data(hass)
    key = _passthrough()
    assert resolve_config_entry_registry_access(entry.entry_id, key, hass) == Permission.WRITE
    await data.rules.async_set(hass, "integrations", "bare", "hide")
    assert resolve_config_entry_registry_access(entry.entry_id, key, hass) == Permission.NO_ACCESS
    await data.rules.async_set(hass, "integrations", "bare", "read_only")
    assert resolve_config_entry_registry_access(entry.entry_id, key, hass) == Permission.READ
    await data.rules.async_set(hass, "integrations", "bare", None)
    data.rules.unreadable = "unreadable"
    data.rules._restricts = True
    assert resolve_config_entry_registry_access(entry.entry_id, key, hass) == Permission.NO_ACCESS


_STORED_AUTOMATION = (
    "- id: aut1\n  alias: Night\n  triggers:\n  - trigger: state\n    entity_id: light.secret\n"
    "  actions:\n  - action: light.turn_off\n    target:\n      entity_id: light.secret\n"
)
_STORED_SCRIPT = "night:\n  alias: Night\n  sequence:\n  - action: light.turn_off\n    target:\n      entity_id: light.secret\n"


@pytest.mark.parametrize("pass_through", [False, True], ids=["scoped", "pass-through"])
async def test_a_stored_script_or_automation_is_read_as_written_even_when_it_names_a_hidden_entity(
        hass: HomeAssistant, tmp_path, pass_through):
    """Reading a stored config needs its own authoring capability and returns it as written.

    The exemption is deliberate: the key can write that config, so it is not hidden from it. What
    keeps a guardrail from being undone is the check on what a saved config may call, when it is saved.
    """
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text("script: !include scripts.yaml\nautomation: !include automations.yaml\n")
    (tmp_path / "automations.yaml").write_text(_STORED_AUTOMATION)
    (tmp_path / "scripts.yaml").write_text(_STORED_SCRIPT)
    er.async_get(hass).async_get_or_create("light", "demo", "secret", suggested_object_id="secret")
    hass.states.async_set("light.secret", "on")
    data = _data(hass)
    await data.rules.async_set(hass, "entities", "light.secret", "hide")
    key = _passthrough() if pass_through else _key()
    key.cap_automation_write = key.cap_script_write = "allow"
    automation = _text(await _call_tool("get_automation", {"automation_id": "aut1"}, key, hass, data, request_id="rid"))
    script = _text(await _call_tool("get_script", {"script_id": "night"}, key, hass, data, request_id="rid"))
    assert automation.count("light.secret") == 2 and script.count("light.secret") == 1
