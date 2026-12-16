"""Global rules: the file, the order levels are read in, and the admin views that change them.

Lookups run against Home Assistant's real entity, device and area registries, so the chain
(entity, device, main parent, area, integration, domain) is the one Core reports.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry, mock_registry

from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
from custom_components.phoenix_mcp.admin.rules import (
    PhoenixAdminRuleEffectiveView, PhoenixAdminRulesView, PhoenixAdminRuleView,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN, RULES_STORAGE_KEY
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.durable_storage import DurableStorageError
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.rules import (
    GlobalRules, RulesSaveError, RulesUnreadableError, async_load_rules,
)
from tests.runtime_fixtures import admin_request as _admin_request


class _FakeStore:
    """A rules file in memory whose next save can be made to fail."""

    path = "/config/.storage/phoenix_mcp_rules"

    def __init__(self, raw: Any = None) -> None:
        self.raw = raw
        self.fail = False
        self.saves: list[dict] = []

    async def async_load(self) -> Any:
        return self.raw

    async def async_save(self, data: dict) -> None:
        if self.fail:
            raise DurableStorageError("disk full")
        self.saves.append(data)
        self.raw = data


def _home(hass: HomeAssistant) -> SimpleNamespace:
    """A hub with a main device and a child part, a living room, and four entities."""
    entry = MockConfigEntry(domain="hub", entry_id="hub-entry")
    entry.add_to_hass(hass)
    living = ar.async_get(hass).async_create("Living Room")
    devices = dr.async_get(hass)
    main = devices.async_get_or_create(config_entry_id=entry.entry_id, identifiers={("hub", "main")}, name="Main")
    devices.async_update_device(main.id, area_id=living.id)
    part = devices.async_get_or_create_child(
        config_entry_id=entry.entry_id, identifiers={("hub", "part")}, parent_device_id=main.id, name="Part")
    entities = er.async_get(hass)
    lamp = entities.async_get_or_create("light", "hub", "lamp", device_id=part.id, config_entry=entry)
    fan = entities.async_get_or_create("fan", "hub", "fan", config_entry=entry)
    lock = entities.async_get_or_create("lock", "other", "door")
    return SimpleNamespace(entry=entry, area=living.id, main=main.id, part=part.id,
                           lamp=lamp.entity_id, fan=fan.entity_id, lock=lock.entity_id)


async def _rules(raw: Any = None) -> tuple[GlobalRules, _FakeStore]:
    store = _FakeStore(raw)
    return GlobalRules(store), store  # type: ignore[arg-type]


# -- the file -----------------------------------------------------------------


async def test_a_missing_file_starts_the_starter_rules_and_writes_them(hass: HomeAssistant) -> None:
    """Locks and alarm panels start on Confirm, and the file is written at once."""
    rules, store = await _rules()
    await rules.async_load(hass)
    assert rules.own_rule("domains", "lock") == "confirm"
    assert rules.own_rule("domains", "alarm_control_panel") == "confirm"
    assert store.saves == [{"rules": {"entities": {}, "devices": {}, "areas": {}, "integrations": {},
                                      "domains": {"lock": "confirm", "alarm_control_panel": "confirm"}}, "entity_ids": {}}]


async def test_starter_rules_apply_even_when_their_first_save_fails(hass: HomeAssistant) -> None:
    """A disk that refuses the first write still leaves the starter rules in force."""
    rules, store = await _rules()
    store.fail = True
    await rules.async_load(hass)
    assert rules.unreadable is None
    assert rules.own_rule("domains", "lock") == "confirm"


async def test_a_saved_file_loads_as_written_and_starter_rules_stay_removed(hass: HomeAssistant) -> None:
    """An owner who removed the starter rules does not get them back."""
    rules, store = await _rules({"rules": {"domains": {}, "areas": {"garage": "hide"}}})
    await rules.async_load(hass)
    assert rules.own_rule("domains", "lock") is None
    assert rules.own_rule("areas", "garage") == "hide"
    assert store.saves == []


@pytest.mark.parametrize("raw", [
    {"profiles": {}},
    {"rules": []},
    {"rules": {"rooms": {}}},
    {"rules": {"domains": {"lock": "prohibited"}}},
    {"rules": {"domains": {"": "hide"}}},
])
async def test_a_file_phoenix_did_not_write_hides_every_entity(hass: HomeAssistant, raw: Any) -> None:
    """An unreadable file never falls back to no rules: everything is hidden and changes are refused.

    Read-only would show agents what the lost file hid, such as a camera's pictures.
    """
    rules, _store = await _rules(raw)
    await rules.async_load(hass)
    assert rules.unreadable
    effective = rules.effective(hass, "light.anything")
    assert (effective.mode, effective.level) == ("hide", "unreadable")
    assert rules.has_rules()
    with pytest.raises(RulesUnreadableError):
        await rules.async_set(hass, "domains", "light", "allow")
    with pytest.raises(RulesUnreadableError):
        await rules.async_clear()


@pytest.mark.parametrize("text", [
    "[]",
    '"text"',
    json.dumps({"key": RULES_STORAGE_KEY, "data": {"rules": {}}}),
    json.dumps({"version": 1, "minor_version": 1, "key": RULES_STORAGE_KEY}),
    json.dumps({"version": 99, "minor_version": 1, "key": RULES_STORAGE_KEY, "data": {"rules": {}}}),
], ids=["list root", "string root", "no version", "no data", "newer version"])
async def test_a_file_the_storage_layer_rejects_hides_every_entity_and_setup_goes_on(
        hass: HomeAssistant, tmp_path: Any, text: str) -> None:
    """Home Assistant checks the storage envelope before Phoenix sees the rules, and raises for these."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / ".storage").mkdir()
    (tmp_path / ".storage" / RULES_STORAGE_KEY).write_text(text)
    rules = await async_load_rules(hass)
    assert rules.unreadable
    assert rules.restricts()
    effective = rules.effective(hass, "light.anything")
    assert (effective.mode, effective.level) == ("hide", "unreadable")
    with pytest.raises(RulesUnreadableError):
        await rules.async_set(hass, "domains", "light", "allow")
    await rules.async_reset()
    assert rules.unreadable is None


async def test_a_corrupt_copy_without_a_file_is_unreadable_not_empty(hass: HomeAssistant) -> None:
    """Home Assistant moved a corrupt file aside: the copy must be dealt with before rules start over."""
    rules, store = await _rules(None)
    with patch("custom_components.phoenix_mcp.rules._corrupt_copies", return_value=[store.path + ".corrupt.1"]):
        await rules.async_load(hass)
    assert rules.unreadable and ".corrupt.1" in rules.unreadable
    assert store.saves == []


async def test_the_real_store_round_trips_through_home_assistant(hass: HomeAssistant, hass_storage: dict) -> None:
    """The file Phoenix writes is the one it reads back."""
    rules = await async_load_rules(hass)
    await rules.async_set(hass, "areas", "garage", "hide")
    assert hass_storage[RULES_STORAGE_KEY]["data"]["rules"]["areas"] == {"garage": "hide"}
    again = await async_load_rules(hass)
    assert again.own_rule("areas", "garage") == "hide"
    assert again.own_rule("domains", "lock") == "confirm"


async def test_a_failed_save_changes_nothing(hass: HomeAssistant) -> None:
    """Memory keeps the rules on disk when the write fails."""
    rules, store = await _rules({"rules": {"domains": {"light": "confirm"}}})
    await rules.async_load(hass)
    store.fail = True
    with pytest.raises(RulesSaveError):
        await rules.async_set(hass, "domains", "light", "hide")
    with pytest.raises(RulesSaveError):
        await rules.async_clear()
    assert rules.own_rule("domains", "light") == "confirm"


async def test_setting_a_rule_returns_the_one_it_replaced_and_skips_a_needless_write(hass: HomeAssistant) -> None:
    """Setting the same rule again writes nothing."""
    rules, store = await _rules({"rules": {}})
    await rules.async_load(hass)
    assert await rules.async_set(hass, "domains", "light", "confirm") is None
    assert await rules.async_set(hass, "domains", "light", "confirm") == "confirm"
    assert await rules.async_set(hass, "domains", "light", None) == "confirm"
    assert len(store.saves) == 2
    with pytest.raises(ValueError):
        await rules.async_set(hass, "rooms", "x", "hide")
    with pytest.raises(ValueError):
        await rules.async_set(hass, "domains", "light", "prohibited")


# -- which rule governs an entity --------------------------------------------


async def test_no_rule_anywhere_reads_as_allow(hass: HomeAssistant) -> None:
    """An entity with nothing on its chain is Allow, from no level."""
    home = _home(hass)
    rules, _ = await _rules({"rules": {}})
    await rules.async_load(hass)
    effective = rules.effective(hass, home.lamp)
    assert (effective.mode, effective.level, effective.key) == ("allow", None, None)


async def test_the_most_specific_level_decides_from_entity_to_domain(hass: HomeAssistant) -> None:
    """Each level, removed in turn from the most specific, hands the decision to the next one."""
    home = _home(hass)
    rules, _ = await _rules({"rules": {}})
    await rules.async_load(hass)
    chain = [
        ("entities", home.lamp, "hide"),
        ("devices", home.part, "read_only"),
        ("devices", home.main, "confirm"),
        ("areas", home.area, "hide"),
        ("integrations", "hub", "read_only"),
        ("domains", "light", "confirm"),
    ]
    for level, key, mode in chain:
        await rules.async_set(hass, level, key, mode)
    for level, key, mode in chain:
        effective = rules.effective(hass, home.lamp)
        assert (effective.level, effective.key, effective.mode) == (level, key, mode)
        await rules.async_set(hass, level, key, None)
    assert rules.effective(hass, home.lamp).mode == "allow"


async def test_allow_exempts_one_item_from_a_stricter_rule_above_it(hass: HomeAssistant) -> None:
    """An Allow on a device lifts a Hide on its area for that device only."""
    home = _home(hass)
    rules, _ = await _rules({"rules": {}})
    await rules.async_load(hass)
    await rules.async_set(hass, "areas", home.area, "hide")
    await rules.async_set(hass, "devices", home.main, "allow")
    assert rules.effective(hass, home.lamp).mode == "allow"
    assert rules.effective(hass, home.fan).mode == "allow"
    entities = er.async_get(hass)
    entities.async_update_entity(home.fan, area_id=home.area)
    assert rules.effective(hass, home.fan).mode == "hide"


async def test_an_entity_area_wins_over_its_device_area(hass: HomeAssistant) -> None:
    """An entity placed in its own area follows that area, not the device's."""
    home = _home(hass)
    kitchen = ar.async_get(hass).async_create("Kitchen").id
    rules, _ = await _rules({"rules": {}})
    await rules.async_load(hass)
    await rules.async_set(hass, "areas", home.area, "hide")
    await rules.async_set(hass, "areas", kitchen, "confirm")
    assert rules.effective(hass, home.lamp).key == home.area
    # Core lets only an entity with a name of its own sit in its own area.
    er.async_get(hass).async_update_entity(home.lamp, name="Lamp", area_id=kitchen)
    assert (rules.effective(hass, home.lamp).key, rules.effective(hass, home.lamp).mode) == (kitchen, "confirm")


async def test_an_entity_rule_follows_a_rename(hass: HomeAssistant) -> None:
    """Entity rules are stored by registry entry, so a new entity ID keeps the rule."""
    home = _home(hass)
    rules, store = await _rules({"rules": {}})
    await rules.async_load(hass)
    await rules.async_set(hass, "entities", home.lamp, "hide")
    entry_id = er.async_get(hass).async_get(home.lamp).id
    assert store.saves[-1]["rules"]["entities"] == {entry_id: "hide"}
    er.async_get(hass).async_update_entity(home.lamp, new_entity_id="light.renamed")
    assert rules.effective(hass, "light.renamed").mode == "hide"
    assert rules.effective(hass, "LIGHT.RENAMED").key == "light.renamed"
    assert rules.admin_table(hass)["entities"] == {"light.renamed": "hide"}


async def test_an_entity_without_a_registry_entry_is_ruled_by_its_entity_id(hass: HomeAssistant) -> None:
    """A state-only entity has no device, area or integration, so only its own and its domain's rules apply."""
    hass.states.async_set("sensor.state_only", "1")
    rules, _ = await _rules({"rules": {"domains": {"sensor": "confirm"}}})
    await rules.async_load(hass)
    assert rules.effective(hass, "sensor.state_only").mode == "confirm"
    await rules.async_set(hass, "entities", "sensor.state_only", "allow")
    assert rules.effective(hass, "sensor.state_only").mode == "allow"


async def test_has_rules_reports_a_mode_only_where_one_is_set(hass: HomeAssistant) -> None:
    """The question asked before hiding anything: is there any Hide rule at all."""
    rules, _ = await _rules({"rules": {"domains": {"lock": "confirm"}}})
    await rules.async_load(hass)
    assert rules.has_rules() and rules.has_rules("confirm")
    assert not rules.has_rules("hide")


# -- admin views --------------------------------------------------------------


async def _admin(hass: HomeAssistant) -> PhoenixData:
    rules, _store = await _rules({"rules": {"domains": {"lock": "confirm"}}})
    await rules.async_load(hass)
    audit = MagicMock(spec=AuditLog)
    data = PhoenixData(store=MagicMock(spec=AccessKeyStore), rate_limiter=MagicMock(spec=RateLimiter),
                       audit=audit, rules=rules, hass=hass)
    hass.data[DOMAIN] = data
    return data


def _view(cls: type, hass: HomeAssistant) -> Any:
    view = cls()
    view.hass = hass
    return view


async def test_admin_sets_lists_and_removes_a_rule_with_an_audit_row_each(hass: HomeAssistant) -> None:
    """PUT and DELETE change one rule; each records what changed."""
    home = _home(hass)
    data = await _admin(hass)
    rule = _view(PhoenixAdminRuleView, hass)
    resp = await rule.put(_admin_request(json.dumps({"mode": "hide"}).encode()), level="entities", key=home.lamp)
    assert resp.status == 200
    listed = json.loads((await _view(PhoenixAdminRulesView, hass).get(_admin_request())).text)
    assert listed == {"rules": {"entities": {home.lamp: "hide"}, "devices": {}, "areas": {}, "integrations": {},
                                "domains": {"lock": "confirm"}}, "unreadable": None,
                      "integration_names": {"hub": "hub", "other": "other"},
                      "area_names": {home.area: "Living Room"}}
    resp = await rule.delete(_admin_request(), level="entities", key=home.lamp)
    assert resp.status == 200
    assert data.rules.effective(hass, home.lamp).mode == "allow"
    payloads = [call.kwargs.get("payload") for call in data.audit.record.call_args_list]
    assert payloads == [{"changed": {"rule": {"from": None, "to": "hide"}}, "level": "entities", "key": home.lamp},
                        {"changed": {"rule": {"from": "hide", "to": None}}, "level": "entities", "key": home.lamp}]


async def test_admin_names_an_area_and_an_integration_a_rule_holds_though_no_entity_belongs_to_them(
        hass: HomeAssistant) -> None:
    """The window can show such a rule by name, not by its id."""
    data = await _admin(hass)
    attic = ar.async_get(hass).async_create("Attic").id
    await data.rules.async_set(hass, "areas", attic, "hide")
    await data.rules.async_set(hass, "integrations", "unused_hub", "read_only")
    listed = json.loads((await _view(PhoenixAdminRulesView, hass).get(_admin_request())).text)
    assert listed["area_names"][attic] == "Attic"
    assert "unused_hub" in listed["integration_names"]


@pytest.mark.parametrize(("level", "key", "body", "error"), [
    ("rooms", "kitchen", {"mode": "hide"}, "ruleLevelInvalid"),
    ("domains", "Light", {"mode": "hide"}, "badDomain"),
    ("integrations", "bad name", {"mode": "hide"}, "integrationNameInvalid"),
    ("entities", "not-an-entity", {"mode": "hide"}, "badEntityId"),
    ("domains", "light", {"mode": "prohibited"}, "ruleModeInvalid"),
    ("domains", "light", {}, "ruleModeInvalid"),
    ("domains", "light", {"mode": ["hide"]}, "ruleModeInvalid"),
    ("domains", "light", {"mode": {"a": 1}}, "ruleModeInvalid"),
])
async def test_admin_refuses_an_unknown_level_id_or_mode(hass: HomeAssistant, level: str, key: str,
                                                         body: dict, error: str) -> None:
    """Nothing malformed reaches the file."""
    data = await _admin(hass)
    resp = await _view(PhoenixAdminRuleView, hass).put(_admin_request(json.dumps(body).encode()), level=level, key=key)
    assert resp.status == 400
    assert json.loads(resp.text)["message_key"] == f"adminError.{error}"
    assert data.rules.admin_table(hass)["domains"] == {"lock": "confirm"}


async def test_admin_clear_removes_every_rule(hass: HomeAssistant) -> None:
    """DELETE on the collection leaves no rule, starter rules included."""
    data = await _admin(hass)
    resp = await _view(PhoenixAdminRulesView, hass).delete(_admin_request())
    assert resp.status == 200
    assert not data.rules.has_rules()
    assert data.audit.record.call_args.kwargs["payload"] == {"deleted": {"rules": 1}}


async def test_admin_changes_are_refused_while_the_file_is_unreadable(hass: HomeAssistant) -> None:
    """The refusal names why, and nothing is written."""
    data = await _admin(hass)
    data.rules.unreadable = "The rules file at x has an invalid shape."
    resp = await _view(PhoenixAdminRuleView, hass).put(
        _admin_request(json.dumps({"mode": "allow"}).encode()), level="domains", key="lock")
    assert resp.status == 503
    assert json.loads(resp.text)["message_key"] == "adminError.rulesUnreadable"
    resp = await _view(PhoenixAdminRulesView, hass).delete(_admin_request())
    assert json.loads(resp.text)["message_key"] == "adminError.rulesUnreadable"


async def test_admin_reports_the_rule_that_governs_an_entity_and_where_it_comes_from(hass: HomeAssistant) -> None:
    """The effective view names the level and key that decided."""
    home = _home(hass)
    await _admin(hass)
    view = _view(PhoenixAdminRuleEffectiveView, hass)
    body = json.loads((await view.get(_admin_request(query={"entity_id": home.lock}))).text)
    assert body == {"entity_id": home.lock, "mode": "confirm", "level": "domains", "key": "lock",
                    "inherited": {"mode": "confirm", "level": "domains", "key": "lock"}}
    resp = await view.get(_admin_request(query={"entity_id": "nope"}))
    assert resp.status == 400


# -- rules set before an entity had a registry entry --------------------------


async def test_a_rule_set_on_a_bare_entity_id_still_applies_once_the_entity_is_registered(
        hass: HomeAssistant) -> None:
    """A Hide set on a state-only entity is not lost when its integration registers it later."""
    rules, _ = await _rules({"rules": {"entities": {"light.late": "hide"}}})
    await rules.async_load(hass)
    assert rules.effective(hass, "light.late").mode == "hide"
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("light", "hub", "late", suggested_object_id="late", config_entry=entry)
    assert rules.effective(hass, "light.late").mode == "hide"
    assert rules.admin_table(hass)["entities"] == {"light.late": "hide"}


async def test_changing_that_rule_moves_it_under_the_registry_entry(hass: HomeAssistant) -> None:
    """Setting or removing the rule through the entity ID also clears the bare-ID copy."""
    rules, store = await _rules({"rules": {"entities": {"light.late": "hide"}}})
    await rules.async_load(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    registered = er.async_get(hass).async_get_or_create("light", "hub", "late", suggested_object_id="late",
                                                         config_entry=entry)
    assert await rules.async_set(hass, "entities", "light.late", "confirm") == "hide"
    assert store.saves[-1]["rules"]["entities"] == {registered.id: "confirm"}
    assert await rules.async_set(hass, "entities", "light.late", None) == "confirm"
    assert rules.effective(hass, "light.late").mode == "allow"


async def test_a_rule_set_before_the_entity_existed_survives_its_rename(hass: HomeAssistant) -> None:
    """Rebinding moves a bare entity ID rule under the registry id, which then follows a rename."""
    rules, store = await _rules({"rules": {"entities": {"light.late": "hide"}}})
    await rules.async_load(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    late = registry.async_get_or_create("light", "hub", "late", suggested_object_id="late", config_entry=entry)
    await rules.async_rebind(hass)
    assert store.saves[-1]["rules"]["entities"] == {late.id: "hide"}
    registry.async_update_entity(late.entity_id, new_entity_id="light.renamed")
    assert rules.effective(hass, "light.renamed").mode == "hide"


async def test_a_rule_follows_the_entity_id_when_the_entity_is_removed_and_made_again(hass: HomeAssistant) -> None:
    """A helper deleted and created again with the same name gets a new registry id but keeps its Hide."""
    rules, store = await _rules({"rules": {}})
    await rules.async_load(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    first = registry.async_get_or_create("input_boolean", "hub", "first", suggested_object_id="probe", config_entry=entry)
    await rules.async_set(hass, "entities", first.entity_id, "hide")
    registry.async_remove(first.entity_id)
    await rules.async_rebind(hass)
    assert store.saves[-1]["rules"]["entities"] == {"input_boolean.probe": "hide"}
    assert rules.effective(hass, "input_boolean.probe").mode == "hide"
    second = registry.async_get_or_create("input_boolean", "hub", "second", suggested_object_id="probe",
                                          config_entry=entry)
    assert second.id != first.id
    await rules.async_rebind(hass)
    assert store.saves[-1]["rules"]["entities"] == {second.id: "hide"}
    assert rules.effective(hass, "input_boolean.probe").mode == "hide"
    assert rules.rebinds(hass) == {}


async def _ruled_lock(hass: HomeAssistant, store: _FakeStore, object_id: str = "front") -> er.RegistryEntry:
    """A registered lock with a Hide of its own, saved to ``store`` as Phoenix writes it."""
    rules = GlobalRules(store)  # type: ignore[arg-type]
    await rules.async_load(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    lock = er.async_get(hass).async_get_or_create("lock", "hub", object_id, suggested_object_id=object_id, config_entry=entry)
    await rules.async_set(hass, "entities", lock.entity_id, "hide")
    return lock


def _lose_registry(hass: HomeAssistant) -> er.EntityRegistry:
    """What Home Assistant does with a corrupt registry file: an empty registry, with no record of removals."""
    mock_registry(hass)
    return er.async_get(hass)


async def test_a_rule_outlives_a_registry_that_was_lost_and_started_again(hass: HomeAssistant) -> None:
    """Every entity gets a new entry id and nothing records the old ones; the saved entity ID finds it."""
    store = _FakeStore({"rules": {}})
    first = await _ruled_lock(hass, store)
    assert store.raw["entity_ids"] == {first.id: "lock.front"}
    registry = _lose_registry(hass)
    assert registry.async_get(first.id) is None and not registry.deleted_entities
    # Phoenix starts before the lock's integration has registered it again.
    rules = GlobalRules(store)  # type: ignore[arg-type]
    await rules.async_load(hass)
    await rules.async_rebind(hass)
    assert rules.effective(hass, "lock.front").mode == "hide"
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    second = registry.async_get_or_create("lock", "hub", "front", suggested_object_id="front", config_entry=entry)
    assert second.id != first.id and rules.effective(hass, "lock.front").mode == "hide"
    await rules.async_rebind(hass)
    assert store.raw == {"rules": {**store.raw["rules"], "entities": {second.id: "hide"}}, "entity_ids": {second.id: "lock.front"}}
    assert not rules.unsettled(hass)


async def test_a_lost_registry_moves_the_rule_straight_to_the_entity_registered_again(hass: HomeAssistant) -> None:
    """The lock is back before Phoenix starts, and a failed save still leaves the rule in force."""
    store = _FakeStore({"rules": {}})
    first = await _ruled_lock(hass, store)
    registry = _lose_registry(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    second = registry.async_get_or_create("lock", "hub", "front", suggested_object_id="front", config_entry=entry)
    rules = GlobalRules(store)  # type: ignore[arg-type]
    await rules.async_load(hass)
    store.fail = True
    await rules.async_rebind(hass)
    assert rules.effective(hass, "lock.front").mode == "hide"
    assert store.raw["entity_ids"] == {first.id: "lock.front"}
    store.fail = False
    again = GlobalRules(store)  # type: ignore[arg-type]
    await again.async_load(hass)
    await again.async_rebind(hass)
    assert store.raw["rules"]["entities"] == {second.id: "hide"}


async def test_a_file_from_before_entity_ids_were_saved_gains_them(hass: HomeAssistant) -> None:
    """The first start on an existing file writes them, and a rename keeps them current."""
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    lamp = registry.async_get_or_create("light", "hub", "lamp", suggested_object_id="lamp", config_entry=entry)
    rules, store = await _rules({"rules": {"entities": {lamp.id: "hide", "0" * 32: "confirm"}}})
    await rules.async_load(hass)
    await rules.async_rebind(hass)
    assert store.raw["entity_ids"] == {lamp.id: "light.lamp"}
    registry.async_update_entity("light.lamp", new_entity_id="light.desk")
    assert rules.unsettled(hass)
    await rules.async_rebind(hass)
    assert store.raw["entity_ids"] == {lamp.id: "light.desk"}


async def test_restrictions_on_things_that_are_gone_are_listed(hass: HomeAssistant) -> None:
    """An entity, device or area that is gone counts; what exists, an Allow, and a domain do not."""
    home = _home(hass)
    hass.states.async_set("light.yaml_only", "on")
    rules, _ = await _rules({"rules": {
        "entities": {home.lamp: "hide", "light.yaml_only": "hide", "lock.gone": "hide", "0" * 32: "confirm", "light.freed": "allow"},
        "devices": {home.main: "confirm", "old_device": "read_only"},
        "areas": {home.area: "hide", "old_room": "hide"},
        "integrations": {"not_installed": "hide"}, "domains": {"siren": "confirm"}}})
    await rules.async_load(hass)
    assert rules.unmatched(hass) == [("entities", "lock.gone", "hide"), ("entities", "0" * 32, "confirm"),
                                     ("devices", "old_device", "read_only"), ("areas", "old_room", "hide")]


async def test_a_move_between_keys_keeps_the_stricter_rule(hass: HomeAssistant) -> None:
    rules, store = await _rules({"rules": {"entities": {"light.late": "hide"}}})
    await rules.async_load(hass)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    late = er.async_get(hass).async_get_or_create("light", "hub", "late", suggested_object_id="late", config_entry=entry)
    rules._rules["entities"][late.id] = "confirm"
    await rules.async_rebind(hass)
    assert store.saves[-1]["rules"]["entities"] == {late.id: "hide"}


async def test_registry_events_move_the_rules_of_entities_created_or_removed(hass: HomeAssistant) -> None:
    """The listener Phoenix keeps on the entity registry rebinds without anyone asking."""
    from custom_components.phoenix_mcp import _listen_for_registry_changes

    rules, store = await _rules({"rules": {"entities": {"light.late": "hide"}}})
    await rules.async_load(hass)
    data = SimpleNamespace(rules=rules, entity_tree_cache_valid=True, store=MagicMock(), versions=MagicMock())
    config_entry = MockConfigEntry(domain=DOMAIN)
    config_entry.add_to_hass(hass)
    _listen_for_registry_changes(hass, config_entry, data)
    entry = MockConfigEntry(domain="hub")
    entry.add_to_hass(hass)
    late = er.async_get(hass).async_get_or_create("light", "hub", "late", suggested_object_id="late", config_entry=entry)
    await hass.async_block_till_done()
    assert store.saves[-1]["rules"]["entities"] == {late.id: "hide"}


async def test_retrying_an_unreadable_file_keeps_everything_hidden_until_the_repaired_file_is_in(
        hass: HomeAssistant) -> None:
    """The retry reads into a fresh owner, so no moment passes with no rule at all."""
    rules, store = await _rules({"rules": "broken"})
    await rules.async_load(hass)
    assert rules.unreadable is not None
    store.raw = {"rules": {"domains": {"lock": "confirm"}}}
    seen = []
    original = store.async_load

    async def watching_load():
        seen.append(rules.effective(hass, "light.any").mode)
        return await original()

    store.async_load = watching_load
    await rules.async_retry_load(hass)
    assert seen == ["hide"]
    assert rules.unreadable is None
    assert rules.effective(hass, "light.any").mode == "allow"
    assert rules.effective(hass, "lock.door").mode == "confirm"


async def test_admin_changes_and_removes_a_rule_whose_entity_left_the_registry(hass: HomeAssistant) -> None:
    """The list names such a rule by its stored entry id; that key is accepted, a malformed one is not."""
    home = _home(hass)
    data = await _admin(hass)
    await data.rules.async_set(hass, "entities", home.lamp, "hide")
    entry_id = er.async_get(hass).async_get(home.lamp).id
    er.async_get(hass).async_remove(home.lamp)
    listed = json.loads((await _view(PhoenixAdminRulesView, hass).get(_admin_request())).text)
    assert listed["rules"]["entities"] == {entry_id: "hide"}
    rule = _view(PhoenixAdminRuleView, hass)
    resp = await rule.put(_admin_request(json.dumps({"mode": "read_only"}).encode()), level="entities", key=entry_id)
    assert resp.status == 200
    assert data.rules.own_rule("entities", entry_id) == "read_only"
    resp = await rule.delete(_admin_request(), level="entities", key=entry_id)
    assert resp.status == 200
    assert data.rules.own_rule("entities", entry_id) is None
    resp = await rule.delete(_admin_request(), level="entities", key="0123456789abcdef0123456789abcdef")
    assert json.loads(resp.text)["message_key"] == "adminError.badEntityId"


@pytest.mark.parametrize("mode", [["hide"], {"a": 1}, None, 3])
async def test_a_mode_that_is_no_text_hides_every_entity_and_setup_goes_on(hass, hass_storage, mode):
    hass_storage[RULES_STORAGE_KEY] = {"version": 1, "minor_version": 1, "key": RULES_STORAGE_KEY,
                                       "data": {"rules": {"domains": {"light": mode}}}}
    rules = await async_load_rules(hass)
    assert rules.unreadable is not None
