"""The guardrails on integration lifecycle actions, judged through every entity the entry holds.

A config entry's actions (rename, reload, enable, disable, remove, reconfigure, a subentry change,
a repair fix) are judged against the rule of each of its entities, at whatever level that rule is
set. The fixture places one entity on a device in an area under an integration, all in real
registries, so each level can be the one that decides.
"""

from __future__ import annotations

import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_integration, mock_platform

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.integrations import _config_entry_action_decision

# Most specific first, as the rules are read.
LEVELS = ("entities", "devices", "areas", "integrations", "domains")
ACTIONS = ("rename", "reload", "enable", "disable", "remove", "config_entry.reconfigure",
           "config_subentry.create", "config_subentry.reconfigure", "repair.fix")


def _access_key(env: dict, *, cap: str = "allow") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="integration-rules", access_key_hash="x", created_at=utcnow(), created_by="test",
        cap_integration_write=cap,
        permissions=PermissionTree(
            devices={env["device_id"]: PermissionNode(state="GREEN")},
            domains={"sensor": PermissionNode(state="GREEN")},
        ),
    )


def _data(hass: HomeAssistant) -> PhoenixData:
    """Phoenix's runtime with empty rules and an approval queue kept in memory."""
    store = MagicMock(spec=AccessKeyStore)
    pending: list = []
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings()
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass)
    hass.data[DOMAIN] = data
    return data


@pytest.fixture
def env(hass: HomeAssistant) -> dict:
    entry = MockConfigEntry(domain="matrix_integration", entry_id="matrix-entry", title="Rules matrix integration")
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Rules matrix area")
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, "matrix-device")}, name="Rules matrix device",
    )
    devices.async_update_device(device.id, area_id=area.id)
    entity = er.async_get(hass).async_get_or_create(
        "sensor", entry.domain, "matrix-entity", config_entry=entry, device_id=device.id,
        suggested_object_id="matrix_entity",
    )
    hass.states.async_set(entity.entity_id, "1")
    return {"entry": entry, "entry_id": entry.entry_id, "entity_id": entity.entity_id, "device_id": device.id,
            "keys": {"entities": entity.entity_id, "devices": device.id, "areas": area.id,
                     "integrations": entry.domain, "domains": "sensor"}}


async def _set(hass: HomeAssistant, data: PhoenixData, env: dict, level: str, mode: str) -> None:
    await data.rules.async_set(hass, level, env["keys"][level], mode)


def _decision(data: PhoenixData, env: dict, hass: HomeAssistant, action: str):
    result = _config_entry_action_decision(data, _access_key(env), hass, env["entry"], actions=[action])
    assert not isinstance(result, tuple)
    return result


@pytest.mark.parametrize("mode", ["read_only", "hide"])
@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("action", ACTIONS)
async def test_read_only_and_hide_at_any_level_refuse_every_action(hass: HomeAssistant, env, level, mode, action):
    """A refusing rule on any level an entity of the entry answers to refuses the entry's action."""
    data = _data(hass)
    await _set(hass, data, env, level, mode)
    decision = _decision(data, env, hass, action)
    assert decision.decision == "deny"
    assert decision.blocked
    rule = decision.entities[0]["effective_rule"]
    assert (rule["action"], rule["rule"], rule["level"]) == (f"config_entry.{action}", mode, level)


@pytest.mark.parametrize("level", LEVELS)
@pytest.mark.parametrize("action", ACTIONS)
async def test_confirm_at_any_level_asks(hass: HomeAssistant, env, level, action):
    """A Confirm rule on any level makes the entry's action ask."""
    data = _data(hass)
    await _set(hass, data, env, level, "confirm")
    decision = _decision(data, env, hass, action)
    assert decision.decision == "confirm"
    assert decision.entities[0]["effective_rule"]["level"] == level


@pytest.mark.parametrize(("specific", "general"), [
    (LEVELS[i], LEVELS[j]) for i in range(len(LEVELS)) for j in range(i + 1, len(LEVELS))
])
@pytest.mark.parametrize("specific_mode", ["allow", "read_only"])
async def test_the_most_specific_level_decides_in_either_direction(hass: HomeAssistant, env, specific, general, specific_mode):
    """The more specific rule wins whether it is the stricter or the looser one."""
    data = _data(hass)
    await _set(hass, data, env, specific, specific_mode)
    await _set(hass, data, env, general, "allow" if specific_mode == "read_only" else "read_only")
    decision = _decision(data, env, hass, "reload")
    assert decision.decision == ("deny" if specific_mode == "read_only" else "allow")
    assert decision.entities[0]["effective_rule"]["level"] == specific


@pytest.mark.parametrize("level", LEVELS)
async def test_each_confirm_level_creates_one_approval(hass: HomeAssistant, env, level):
    """remove_integration under a Confirm rule queues one approval that names where the rule is set."""
    data = _data(hass)
    await _set(hass, data, env, level, "confirm")
    _content, outcome, _ = await _call_tool("remove_integration", {"entry_id": env["entry_id"]}, _access_key(env), hass, data)
    assert outcome == "pending_approval", _content
    [approval] = data.store.get_pending_approvals()
    rules = approval["diff"]["preview"]["rules"]
    assert rules["decision"] == "confirm"
    assert rules["entities"][0]["effective_rule"]["level"] == level
    assert hass.config_entries.async_get_entry(env["entry_id"]) is not None


@pytest.mark.parametrize("mode", ["read_only", "hide"])
async def test_a_refused_entry_is_not_disabled(hass: HomeAssistant, env, mode):
    """set_integration_enabled leaves an entry with a Read-only or hidden entity as it is."""
    data = _data(hass)
    await _set(hass, data, env, "entities", mode)
    _content, outcome, _ = await _call_tool(
        "set_integration_enabled", {"entry_id": env["entry_id"], "enabled": False}, _access_key(env), hass, data)
    assert outcome in {"denied", "not_found"}, _content
    assert hass.config_entries.async_get_entry(env["entry_id"]).disabled_by is None
    assert data.store.get_pending_approvals() == []


@pytest.mark.parametrize(("mode", "decision"), [(None, "allow"), ("confirm", "deny"), ("read_only", "deny")])
async def test_an_entry_with_no_entity_answers_to_its_integration_rule(hass: HomeAssistant, mode, decision):
    """With no entity to carry a rule, the integration's own rule decides, and anything but Allow refuses."""
    entry = MockConfigEntry(domain="bare_integration", entry_id="bare-entry")
    entry.add_to_hass(hass)
    data = _data(hass)
    await data.rules.async_set(hass, "domains", "lock", "read_only")
    if mode is not None:
        await data.rules.async_set(hass, "integrations", "bare_integration", mode)
    key = AccessKeyRecord(id="k", name="k", access_key_hash="x", created_at=utcnow(), created_by="t",
                          cap_integration_write="allow", pass_through=True)
    result = _config_entry_action_decision(data, key, hass, entry, actions=["reload"])
    assert result.decision == decision


@pytest.mark.parametrize("mode", ["confirm", "read_only", "hide"])
async def test_a_device_guardrail_holds_for_an_entry_whose_devices_have_no_entity(hass: HomeAssistant, mode):
    """The rule on a device decides for an entry that owns devices and no entity."""
    entry = MockConfigEntry(domain="bare_integration", entry_id="bare-entry")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={(entry.domain, "bare-device")}, name="Bare device")
    data = _data(hass)
    key = AccessKeyRecord(id="k", name="k", access_key_hash="x", created_at=utcnow(), created_by="t",
                          cap_integration_write="allow", pass_through=True)
    assert _config_entry_action_decision(data, key, hass, entry, actions=["reload"]).decision == "allow"
    await data.rules.async_set(hass, "devices", device.id, mode)
    assert _config_entry_action_decision(data, key, hass, entry, actions=["reload"]).decision == "deny"


@pytest.mark.parametrize("race", ("permission", "membership", "entry_state", "rules"))
async def test_an_approved_reload_revalidates_every_race(hass: HomeAssistant, env, race, monkeypatch):
    """A change to the key, the entry's entities, its state or a rule after approval refuses the replay."""
    data = _data(hass)
    for level in LEVELS:
        await _set(hass, data, env, level, "confirm")
    _content, outcome, _ = await _call_tool(
        "reload_integration", {"entry_id": env["entry_id"]}, _access_key(env, cap="confirm"), hass, data)
    assert outcome == "pending_approval"
    [approval] = data.store.get_pending_approvals()

    execution_key = _access_key(env)
    expected = "denied"
    if race == "permission":
        execution_key.permissions.devices[env["device_id"]] = PermissionNode(state="RED")
        expected = "not_found"
    elif race == "rules":
        # A Read-only entity takes the key's write on the entry with it, so the entry answers as unknown.
        await _set(hass, data, env, "entities", "read_only")
        expected = "not_found"
    elif race == "membership":
        joined = er.async_get(hass).async_get_or_create(
            "sensor", env["entry"].domain, "joined-after-approval", config_entry=env["entry"],
            device_id=env["device_id"],
        )
        hass.states.async_set(joined.entity_id, "2")
    elif race == "entry_state":
        object.__setattr__(env["entry"], "state", ConfigEntryState.SETUP_ERROR)

    # The entry's integration, so a reload Home Assistant ran would unload and set it up again.
    reloads: list[str] = []

    async def _setup_entry(_hass: HomeAssistant, entry):
        reloads.append(f"setup:{entry.entry_id}")
        return True

    async def _unload_entry(_hass: HomeAssistant, entry):
        reloads.append(f"unload:{entry.entry_id}")
        return True

    mock_integration(hass, MockModule(env["entry"].domain, async_setup_entry=_setup_entry,
                                      async_unload_entry=_unload_entry))
    mock_platform(hass, f"{env['entry'].domain}.config_flow", None)
    monkeypatch.setitem(config_entries.HANDLERS, env["entry"].domain,
                        type("MatrixFlow", (config_entries.ConfigFlow,), {}))
    data.approvals_in_progress.add(approval["id"])
    content, outcome, _ = await async_execute_approved_tool(
        approval["tool_name"], approval["args"], execution_key, hass, data)
    assert outcome == expected, content
    assert reloads == []
    if race not in ("permission", "rules"):
        assert "changed after approval" in content["content"][0]["text"]
