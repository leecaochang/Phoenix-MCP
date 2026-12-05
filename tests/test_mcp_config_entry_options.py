"""Tests for get_helper_settings / set_helper_settings.

The tool that finishes a migration: when the entity a helper was built on is
removed, the helper keeps existing and quietly produces nothing, and nothing
else on the surface can repoint it.

The boundary being defended is HELPER vs INTEGRATION. A helper's settings are
entity references and numbers, every one of which is checked against the access key's
tree; an integration's settings can carry a hostname and credentials, and
repointing one at a server the operator does not control is an exfiltration
route no scope check catches. So "is this a helper" is load-bearing, and it is
Home Assistant's OWN classification rather than a list maintained here.
"""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import probatio
import pytest
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import selector
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_integration, mock_platform
import voluptuous as vol

from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree, AccessKeyRecord
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.tools.helper import _build_diff_set_config_entry_options

def _access_key(**caps) -> AccessKeyRecord:
    base = {"cap_helper_write": "allow"}
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={
            "sensor": PermissionNode(state="GREEN"),
            # Readable but not writable: the case that separates the WRITE bar
            # from a READ one.
            "binary_sensor": PermissionNode(state="YELLOW"),
        }), **base,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _config_entry_entity(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    """The one registry entity a test's helper entry owns."""
    return er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0].entity_id


def _flow_data() -> MagicMock:
    """Runtime data for tests about the flow: MESA's profile holds no reason text."""
    data = MagicMock()
    data.mesa.resolver.explain.return_value.effective_profile.operational_boundaries.control_reason = None
    return data


async def _call(name, args, access_key, hass, data=None):
    name = {
        "get_config_entry_options": "get_helper_settings",
        "set_config_entry_options": "set_helper_settings",
    }.get(name, name)
    return await _call_tool(name, args, access_key, hass, data or _flow_data())


# The threshold helper as Home Assistant stores it: its flow demands one limit and keeps the other as None.
_STORED = {"entity_id": "sensor.kitchen", "hysteresis": 0.0, "lower": None, "upper": 25.0}


@pytest.fixture
async def helper_entry(hass: HomeAssistant):
    """Core's own threshold helper, set up for real: its options flow is the one a write drives."""
    hass.states.async_set("sensor.kitchen", "20", {})
    hass.states.async_set("sensor.other", "5", {})
    entry = MockConfigEntry(domain="threshold", entry_id="helper1", title="Kitchen threshold", options=dict(_STORED))
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert _config_entry_entity(hass, entry) == "binary_sensor.kitchen_threshold"
    return entry


def _no_flow_left(hass: HomeAssistant) -> bool:
    """No options or config flow is still open in Home Assistant's flow managers."""
    return hass.config_entries.options.async_progress() == [] and hass.config_entries.flow.async_progress() == []


_SCRIPTED = "scripted_helper"


class _ScriptedOptions(config_entries.OptionsFlow):
    """A real options flow: it shows the test's form, and answers a submission with the test's next step."""

    def __init__(self, form: probatio.Schema, then: dict | None) -> None:
        self._form = form
        self._then = then

    async def async_step_init(self, user_input=None):
        if user_input is None or self._then is None:
            return self.async_show_form(step_id="init", data_schema=self._form)
        return self.async_show_form(**self._then)

    async def async_step_second(self, user_input=None):
        return self.async_show_form(step_id="second")


@pytest.fixture
def scripted_helper(hass: HomeAssistant, monkeypatch):
    """A helper integration whose options flow is scripted, for steps no Core helper produces on demand."""
    mock_integration(hass, MockModule(_SCRIPTED, partial_manifest={"config_flow": True, "integration_type": "helper"}),
                     built_in=False)
    mock_platform(hass, f"{_SCRIPTED}.config_flow", None)

    def make(options: dict, form: probatio.Schema, then: dict | None = None) -> MockConfigEntry:
        class _Flow(config_entries.ConfigFlow):
            VERSION = 1

            @staticmethod
            @callback
            def async_get_options_flow(config_entry):
                return _ScriptedOptions(form, then)

        monkeypatch.setitem(config_entries.HANDLERS, _SCRIPTED, _Flow)
        entry = MockConfigEntry(domain=_SCRIPTED, entry_id="scripted1", title="Scripted", options=options)
        entry.add_to_hass(hass)
        owned = er.async_get(hass).async_get_or_create(
            "binary_sensor", _SCRIPTED, "scripted1", config_entry=entry, suggested_object_id="scripted")
        hass.states.async_set(owned.entity_id, "off", {})
        hass.states.async_set("sensor.kitchen", "20", {})
        hass.states.async_set("sensor.other", "5", {})
        return entry

    return make


def _entity_form() -> probatio.Schema:
    """A one-field settings form for a sensor source."""
    return probatio.Schema({probatio.Required("entity_id"): selector.EntitySelector(
        selector.EntitySelectorConfig(domain="sensor"))})


_TIME_OFF = "time_off"


def _time_off_flow(*, first: dict | None = None, answer: str | None = None, inputs: list | None = None,
                   reconfigure: bool = True) -> type[config_entries.ConfigFlow]:
    """A real config flow for a time_off helper, which no Core helper is: its settings live in data and
    change only through a reconfigure step. ``first`` replaces the first form, ``answer`` the reply to a
    submission."""

    class _Flow(config_entries.ConfigFlow):
        VERSION = 1

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        if user_input is None:
            if first is not None:
                return self.async_show_form(**first)
            # It STORES {"entities": [id]} and its form field is "entity", singular.
            current = (entry.data.get("entities") or [None])[0]
            return self.async_show_form(step_id="reconfigure", data_schema=probatio.Schema({
                probatio.Required("entity", description={"suggested_value": current}):
                    selector.EntitySelector(selector.EntitySelectorConfig(domain="sensor")),
            }))
        if inputs is not None:
            inputs.append(user_input)
        if answer == "already_configured":
            return self.async_abort(reason="already_configured")
        if answer == "second":
            return self.async_show_form(step_id="second")
        # Core's own success path: update the entry, then ABORT; there is no CREATE_ENTRY here.
        return self.async_update_reload_and_abort(entry, data={"entities": [user_input["entity"]]})

    async def async_step_second(self, user_input=None):
        return self.async_show_form(step_id="second")

    async def async_step_confirm(self, user_input=None):
        return self.async_show_form(step_id="confirm")

    if reconfigure:
        _Flow.async_step_reconfigure = async_step_reconfigure
        _Flow.async_step_second = async_step_second
        _Flow.async_step_confirm = async_step_confirm
    return _Flow


class TestRegistration:
    def test_executor_registered(self):
        assert "set_helper_settings" in _EXECUTOR_REGISTRY


class TestRead:
    async def test_deny_without_cap(self, hass, helper_entry):
        _, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "helper1"},
            _access_key(cap_helper_write="deny"), hass)
        assert outcome == "denied"

    async def test_returns_options_and_the_schema_ha_itself_uses(self, hass, helper_entry):
        content, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "helper1"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["settings"] == _STORED
        fields = {f["name"]: f for f in body["schema"]}
        assert fields["entity_id"]["required"] is True
        # The domains an entity field accepts come through, which is what lets an
        # agent pick a valid replacement without guessing.
        assert fields["entity_id"]["selector"]["entity"]["domain"] == ["sensor"]
        assert fields["hysteresis"]["default"] == 0.0
        # HA's own strings: the label where no data_description exists, and the
        # step text that explains how the limits combine.
        assert fields["entity_id"]["help"] == "Input sensor"
        assert "lower limit" in body["help"]

    async def test_editable_options_is_the_set_a_caller_sends_back(self, hass, helper_entry):
        """editable_settings is the intersection of stored settings and flow fields.

        A helper can STORE keys (entity_id, name) that its options flow does not
        declare, so "send the options back with your change applied" fails
        validation on the extras. Omitting them is correct and harmless because
        HA's schema flow merges over what is stored.
        """
        hass.config_entries.async_update_entry(helper_entry, options={**_STORED, "name": "Kitchen"})
        content, _, _ = await _call(
            "get_config_entry_options", {"entry_id": "helper1"}, _access_key(), hass)
        body = _json(content)
        assert "name" in body["settings"]           # stored...
        assert "name" not in body["editable_settings"]  # ...but the flow does not offer it
        assert body["editable_settings"] == _STORED

    async def test_the_schema_flow_is_always_closed(self, hass, helper_entry):
        """Reading the fields must not leave a half-finished dialog in the
        operator's UI: the flow lives in HA's manager, not in the request."""
        _, outcome, _ = await _call("get_config_entry_options", {"entry_id": "helper1"}, _access_key(), hass)
        assert outcome == "allowed"
        assert _no_flow_left(hass)

    async def test_an_integration_entry_is_refused(self, hass):
        MockConfigEntry(domain="hue", entry_id="hub1", title="Hue").add_to_hass(hass)
        content, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "hub1"}, _access_key(), hass)
        assert outcome == "not_found"
        assert "HELPER entries only" in content["content"][0]["text"]

    async def test_a_missing_entry_answers_identically_to_an_integration(self, hass):
        MockConfigEntry(domain="hue", entry_id="hub1", title="Hue").add_to_hass(hass)
        hub, _o1, _ = await _call("get_config_entry_options", {"entry_id": "hub1"}, _access_key(), hass)
        gone, _o2, _ = await _call("get_config_entry_options", {"entry_id": "nope"}, _access_key(), hass)
        # Whether an entry_id names a real integration is not disclosed.
        assert hub["content"][0]["text"] == gone["content"][0]["text"]


class TestWrite:
    async def test_templates_of_any_helper_are_checked_in_the_worker_first(self, hass, helper_entry):
        """A History stats settings form compiles templates too, not only a Template helper's."""
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.other",
                                                 "hysteresis": "{{ as_timestamp('\\ud800', 0) }}"}},
            _access_key(), hass)
        assert outcome == "invalid_request", content
        assert "Templates refused" in content["content"][0]["text"]
        assert "lone surrogate" in content["content"][0]["text"]
        assert dict(helper_entry.options) == _STORED
        assert _no_flow_left(hass)

    async def test_partial_options_update_preserves_untouched_current_fields(
        self, hass, helper_entry,
    ):
        hass.config_entries.async_update_entry(
            helper_entry, options={**helper_entry.options, "hysteresis": 2.5})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.other"}},
            _access_key(), hass)

        assert outcome == "allowed"
        # Core's threshold flow stores an unset limit as None.
        assert dict(helper_entry.options) == {
            "entity_id": "sensor.other",
            "hysteresis": 2.5,
            "upper": 25.0,
            "lower": None,
        }
        assert _json(content)["settings"] == dict(helper_entry.options)

    async def test_repointing_a_helper_at_a_new_source(self, hass, helper_entry):
        """The migration case: the original source is gone, point it elsewhere."""
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.other", "hysteresis": 1.0}},
            _access_key(), hass)
        assert outcome == "allowed"
        assert helper_entry.options["entity_id"] == "sensor.other"
        assert helper_entry.options["hysteresis"] == 1.0
        assert _json(content)["settings"]["entity_id"] == "sensor.other"

    async def test_deny_returns_forbidden_without_echoing_the_payload(self, hass, helper_entry):
        """The cap check runs before anything reads the arguments, so a denied access key learns nothing."""
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.nonsense"}},
            _access_key(cap_helper_write="deny"), hass)
        assert outcome == "denied"
        assert "nonsense" not in content["content"][0]["text"]

    async def test_an_out_of_scope_entity_is_refused(self, hass, helper_entry):
        """A helper exposes AND can actuate what it points at, so pointing one at
        an entity outside the tree would be a scope escape in both directions."""
        hass.states.async_set("lock.secret", "locked", {})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "lock.secret"}}, _access_key(), hass)
        assert outcome == "denied"
        assert "lock.secret" in content["content"][0]["text"]

    @pytest.mark.parametrize("spelling", ["entity_id", "upper", "comma_list", "registry_id"])
    async def test_every_spelling_ha_accepts_is_scope_checked(self, hass, helper_entry, spelling):
        """HA lowercases entity IDs, splits comma lists and resolves registry IDs, so each binds the entity."""
        entry = er.async_get(hass).async_get_or_create("lock", "test", "secret", suggested_object_id="secret")
        hass.states.async_set("lock.secret", "locked", {})
        hass.states.async_set("sensor.ok", "1", {})
        ref = {"entity_id": "lock.secret", "upper": "LOCK.SECRET",
               "comma_list": "sensor.ok, lock.secret", "registry_id": entry.id}[spelling]
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": ref}}, _access_key(), hass)
        assert outcome == "denied", content
        text = content["content"][0]["text"]
        assert (entry.id if spelling == "registry_id" else "lock.secret") in text
        assert "sensor.ok" not in text

    async def test_read_access_alone_is_not_enough(self, hass, helper_entry):
        """WRITE rather than READ, matching _unwritable_scene_members. A helper
        both exposes the entity it points at AND can actuate it (switch_as_x
        wraps a switch so the new entity turns the old one on), and nothing in
        the serialized schema says which a given field does."""
        hass.states.async_set("binary_sensor.readable", "off", {})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "binary_sensor.readable"}},
            _access_key(), hass)
        assert outcome == "denied"
        assert "binary_sensor.readable" in content["content"][0]["text"]

    async def test_a_source_key_is_never_assumed_by_name(self, hass, helper_entry):
        """Each helper names its source differently (entity_id, source,
        entity_ids), so the scope check matches the VALUE shape at any depth."""
        hass.states.async_set("lock.secret", "locked", {})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1",
             "settings": {"whatever_this_helper_calls_it": ["lock.secret"]}}, _access_key(), hass)
        assert outcome == "denied"
        assert "lock.secret" in content["content"][0]["text"]

    async def test_a_doomed_write_never_becomes_an_approval(self, hass, helper_entry):
        """A write that cannot succeed is refused before any approval is created."""
        data = _flow_data()
        data.store.get_pending_approvals.return_value = []
        _, outcome, _ = await _call(
            "set_config_entry_options", {"entry_id": "helper1", "settings": {}},
            _access_key(cap_helper_write="confirm"), hass, data)
        assert outcome == "invalid_request"
        data.store.set_pending_approvals.assert_not_called()

    async def test_a_stale_hash_is_refused(self, hass, helper_entry):
        _, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.other"},
             "expected_hash": "stale"}, _access_key(), hass)
        assert outcome == "invalid_request"

    async def test_a_multi_step_flow_is_refused_and_says_why(self, hass, scripted_helper):
        """One call cannot drive a flow that asks for another step, and a form
        coming back means nothing was applied."""
        entry = scripted_helper({"entity_id": "sensor.kitchen"}, _entity_form(), then={"step_id": "second"})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": entry.entry_id, "settings": {"entity_id": "sensor.other"}}, _access_key(), hass)
        assert outcome == "invalid_request"
        text = content["content"][0]["text"]
        assert "more than one" in text and "Nothing was changed" in text
        assert entry.options == {"entity_id": "sensor.kitchen"}

    async def test_flow_errors_are_relayed_not_swallowed(self, hass, helper_entry):
        # Without a limit, Core's threshold flow answers with its own form error.
        hass.config_entries.async_update_entry(
            helper_entry, options={"entity_id": "sensor.kitchen", "hysteresis": 0.0, "lower": None, "upper": None})
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "helper1", "settings": {"entity_id": "sensor.other"}}, _access_key(), hass)
        assert outcome == "invalid_request"
        assert "need_lower_upper" in content["content"][0]["text"]
        assert helper_entry.options["entity_id"] == "sensor.kitchen"
        assert _no_flow_left(hass)

    async def test_an_unfinished_flow_is_always_aborted(self, hass, scripted_helper):
        entry = scripted_helper({"entity_id": "sensor.kitchen"}, _entity_form(), then={"step_id": "second"})
        _, outcome, _ = await _call("set_config_entry_options",
                                    {"entry_id": entry.entry_id, "settings": {"entity_id": "sensor.other"}},
                                    _access_key(), hass)
        assert outcome == "invalid_request"
        assert _no_flow_left(hass)

    async def test_the_executor_revalidates_at_apply_time(self, hass, helper_entry):
        """The approve path re-runs the executor directly, and the entry, the
        access key's tree and the entities named can all move while it waits."""
        from custom_components.phoenix_mcp.tools.helper import _execute_set_config_entry_options

        args = {"entry_id": "helper1", "settings": {"entity_id": "lock.secret"}}
        hass.states.async_set("lock.secret", "locked", {})
        _c, outcome, _ = await _execute_set_config_entry_options(
            args, _access_key(), hass, _flow_data())
        assert outcome == "denied"
        # The flow was never driven.
        assert dict(helper_entry.options) == _STORED
        assert _no_flow_left(hass)

    async def test_the_change_is_recorded_as_a_restorable_version(
        self, hass, helper_entry, monkeypatch,
    ):
        captured = {}

        async def _capture(data, access_key, **kwargs):
            captured.update(kwargs)

        monkeypatch.setattr(
            "custom_components.phoenix_mcp.tools.helper._record_version", _capture)
        await _call("set_config_entry_options",
                    {"entry_id": "helper1", "settings": {"entity_id": "sensor.other"}},
                    _access_key(), hass)
        assert captured["resource_type"] == "config_entry"
        assert captured["resource_id"] == "helper1"
        assert captured["before"]["entity_id"] == "sensor.kitchen"
        assert captured["after"]["entity_id"] == "sensor.other"


class TestReconfigureMechanism:
    """Some helpers keep their config in entry.data and expose no options flow,
    so HA reconfigures them through the CONFIG flow with source=reconfigure.
    The two mechanisms are not interchangeable and the differences are the whole
    hazard: different manager, different store, and a different success signal.
    """

    @pytest.fixture
    def data_entry(self, hass, monkeypatch):
        """A helper whose settings live in data, with no options flow."""
        mock_integration(hass, MockModule(_TIME_OFF, partial_manifest={"config_flow": True, "integration_type": "helper"}),
                         built_in=False)
        mock_platform(hass, f"{_TIME_OFF}.config_flow", None)
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow())
        entry = MockConfigEntry(
            domain=_TIME_OFF, entry_id="data1", title="Pantry Light",
            data={"entities": ["sensor.kitchen"]}, options={},
        )
        entry.add_to_hass(hass)
        registry_entry = er.async_get(hass).async_get_or_create(
            "sensor",
            _TIME_OFF,
            "data1",
            config_entry=entry,
            suggested_object_id="pantry_light",
        )
        hass.states.async_set(registry_entry.entity_id, "off", {})
        hass.states.async_set("sensor.kitchen", "20", {})
        hass.states.async_set("sensor.other", "5", {})
        return entry

    async def test_the_read_reports_the_mechanism_and_reads_data(self, hass, data_entry):
        content, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "data1"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["mechanism"] == "reconfigure"
        # entry.data, not entry.options: an options flow would read the wrong store.
        assert body["settings"] == {"entities": ["sensor.kitchen"]}
        # Stored keys are not intersected with field names: this helper stores
        # "entities" (a list) while its form field is "entity" (one id), so that
        # would report {} for a helper that reconfigures fine. The form's shape is
        # the caller's business; the stored shape is the integration's.
        assert body["editable_settings"] == {"entity": "sensor.kitchen"}
        assert _no_flow_left(hass)

    async def test_a_successful_reconfigure_is_not_read_as_a_failure(self, hass, data_entry, monkeypatch):
        """An options flow signals success with CREATE_ENTRY; a reconfigure flow with
        ABORT + reason reconfigure_successful.

        A single "type != CREATE_ENTRY means nothing happened" test would report
        every successful reconfigure as a failure.
        """
        inputs: list[dict] = []
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(inputs=inputs))
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "data1", "settings": {"entity": "sensor.other"}},
            _access_key(), hass)
        assert outcome == "allowed"
        assert inputs == [{"entity": "sensor.other"}]
        assert data_entry.data == {"entities": ["sensor.other"]}
        assert _json(content)["settings"] == {"entities": ["sensor.other"]}

    async def test_an_abort_for_any_other_reason_is_still_a_refusal(self, hass, data_entry, monkeypatch):
        """Relaxing the success test for one abort reason must not relax it for
        every abort: already_configured means nothing was written."""
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(answer="already_configured"))
        content, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "data1", "settings": {"entity": "sensor.other"}},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "already_configured" in content["content"][0]["text"]
        assert data_entry.data == {"entities": ["sensor.kitchen"]}

    async def test_an_unfinished_reconfigure_aborts_on_the_right_manager(self, hass, data_entry, monkeypatch):
        """The two mechanisms have SEPARATE flow managers, so aborting on the
        options manager would silently leave a reconfigure flow open in the
        operator's UI."""
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(answer="second"))
        _, outcome, _ = await _call("set_config_entry_options",
                                    {"entry_id": "data1", "settings": {"entity": "sensor.other"}},
                                    _access_key(), hass)
        assert outcome == "invalid_request"
        assert _no_flow_left(hass)
        assert data_entry.data == {"entities": ["sensor.kitchen"]}

    async def test_scope_is_enforced_on_the_reconfigure_path_too(self, hass, data_entry):
        hass.states.async_set("lock.secret", "locked", {})
        _c, outcome, _ = await _call(
            "set_config_entry_options",
            {"entry_id": "data1", "settings": {"entity": "lock.secret"}}, _access_key(), hass)
        assert outcome == "denied"
        assert data_entry.data == {"entities": ["sensor.kitchen"]}

    async def test_an_undescribable_schema_does_not_claim_there_are_no_fields(self, hass, data_entry, monkeypatch):
        """An empty field list is a lie a caller acts on: it reads as "accepts
        nothing", and the caller cannot tell which settings it may edit.
        Say the form could not be described instead."""
        # A schema from another engine, which HA's schema serializer cannot convert.
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(
            first={"step_id": "reconfigure", "data_schema": vol.Schema({vol.Required("entities"): list})}))
        content, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "data1"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert "schema" not in body
        assert "editable_settings" not in body
        assert "could not be described" in body["note"]
        assert body["settings"] == {"entities": ["sensor.kitchen"]}
        assert _no_flow_left(hass)

    async def test_a_confirm_only_step_has_no_fields_rather_than_unknown_ones(self, hass, data_entry, monkeypatch):
        """A step with no schema genuinely accepts nothing, which is a different
        answer from a schema that could not be described, and the caller acts on
        them differently."""
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(first={"step_id": "confirm"}))
        content, _, _ = await _call(
            "get_config_entry_options", {"entry_id": "data1"}, _access_key(), hass)
        body = _json(content)
        assert body["schema"] == []
        assert body["editable_settings"] == {}
        assert "could not be described" not in body["note"]
        assert _no_flow_left(hass)

    async def test_a_helper_with_neither_flow_says_so(self, hass, data_entry, monkeypatch):
        monkeypatch.setitem(config_entries.HANDLERS, _TIME_OFF, _time_off_flow(reconfigure=False))
        content, outcome, _ = await _call(
            "get_config_entry_options", {"entry_id": "data1"}, _access_key(), hass)
        assert outcome == "allowed"
        body = _json(content)
        assert body["mechanism"] is None
        assert body["schema"] == []
        assert "no way to change its settings" in body["note"]


class TestScope:
    """What a key reads of a helper follows its tree, on the read and on what a write returns."""

    @staticmethod
    def _key(tree: PermissionTree, **caps) -> AccessKeyRecord:
        return AccessKeyRecord(
            id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
            permissions=tree, cap_helper_write="allow", **caps,
        )

    def _source_hidden(self) -> AccessKeyRecord:
        """Can read the helper's own entity, not the entity it watches."""
        return self._key(PermissionTree(domains={"binary_sensor": PermissionNode(state="GREEN")}))

    async def test_an_entry_owning_a_hidden_entity_reads_as_absent(self, hass, helper_entry):
        """Same outcome and same bytes as an entry that does not exist, for read and write."""
        key = self._key(PermissionTree(entities={"sensor.other": PermissionNode(state="GREEN")}))
        for name, extra in (
            ("get_helper_settings", {}),
            ("set_helper_settings", {"settings": {"hysteresis": 1.0}}),
        ):
            absent = await _call(name, {"entry_id": "no-such-entry", **extra}, key, hass)
            hidden = await _call(name, {"entry_id": "helper1", **extra}, key, hass)
            assert hidden[1] == "not_found"
            assert hidden[0] == absent[0]
        assert helper_entry.options["hysteresis"] == 0.0

    async def test_an_entry_owning_a_hidden_entity_creates_no_approval(self, hass, helper_entry):
        key = self._key(PermissionTree(entities={"sensor.other": PermissionNode(state="GREEN")}))
        with patch("custom_components.phoenix_mcp.tools.helper._helper_mesa_approval_gate", AsyncMock()) as gate:
            _, outcome, _ = await _call(
                "set_helper_settings", {"entry_id": "helper1", "settings": {"hysteresis": 1.0}}, key, hass)
        assert outcome == "not_found"
        gate.assert_not_awaited()

    async def test_one_hidden_entity_of_several_hides_the_entry(self, hass, helper_entry):
        second = er.async_get(hass).async_get_or_create(
            "lock", "threshold", "helper1-second", config_entry=helper_entry)
        hass.states.async_set(second.entity_id, "locked", {})
        _, outcome, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, _access_key(), hass)
        assert outcome == "not_found"

    async def test_a_red_owned_entity_hides_the_entry_despite_its_domain(self, hass, helper_entry):
        owned = _config_entry_entity(hass, helper_entry)
        key = _access_key()
        key.permissions.entities[owned] = PermissionNode(state="RED")
        _, outcome, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, key, hass)
        assert outcome == "not_found"

    async def test_an_entry_owning_nothing_is_absent_to_a_scoped_key_only(self, hass):
        entry = MockConfigEntry(domain="threshold", entry_id="bare", title="Bare", options={"hysteresis": 1.0})
        entry.add_to_hass(hass)
        _, outcome, _ = await _call("get_helper_settings", {"entry_id": "bare"}, _access_key(), hass)
        assert outcome == "not_found"
        key = self._key(PermissionTree(), pass_through=True)
        _, outcome, _ = await _call("get_helper_settings", {"entry_id": "bare"}, key, hass)
        assert outcome == "allowed"

    async def test_an_unexposed_owned_entity_hides_the_entry_from_a_pass_through_key(
        self, hass, helper_entry,
    ):
        key = self._key(PermissionTree(), pass_through=True, use_assist_exposure=True)
        with patch("custom_components.phoenix_mcp.policy_engine._assist_exposed", return_value=False):
            _, outcome, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, key, hass)
        assert outcome == "not_found"

    async def test_a_hidden_source_is_redacted_everywhere_it_appears(self, hass, helper_entry):
        content, outcome, _ = await _call(
            "get_helper_settings", {"entry_id": "helper1"}, self._source_hidden(), hass)
        assert outcome == "allowed"
        assert "sensor.kitchen" not in content["content"][0]["text"]
        body = _json(content)
        assert body["settings"]["entity_id"] == "<redacted>"
        assert body["settings"]["hysteresis"] == 0.0
        assert body["editable_settings"]["entity_id"] == "<redacted>"
        field = next(f for f in body["schema"] if f["name"] == "entity_id")
        assert field["description"]["suggested_value"] == "<redacted>"
        assert "leave that field out" in body["note"]

    @pytest.mark.parametrize("value", [
        "sensor.kitchen",
        "SENSOR.KITCHEN",
        "sensor.other, sensor.kitchen",
        "registry",
        "{{ states('sensor.kitchen') }}",
        "{{ states.sensor.kitchen.state }}",
        "{{ states | list }}",
        "watches sensor.kitchen today",
    ])
    async def test_every_spelling_of_a_hidden_entity_is_redacted(self, hass, helper_entry, value):
        """Each form HA reads as an entity, including a template no text pattern can see into."""
        registered = er.async_get(hass).async_get_or_create(
            "sensor", "test", "kitchen", suggested_object_id="kitchen")
        hass.states.async_set(registered.entity_id, "20", {})
        stored = registered.id if value == "registry" else value
        hass.config_entries.async_update_entry(helper_entry, options={"entity_id": stored})
        key = self._key(PermissionTree(
            domains={"binary_sensor": PermissionNode(state="GREEN")},
            entities={"sensor.other": PermissionNode(state="GREEN")},
        ))
        content, outcome, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, key, hass)
        assert outcome == "allowed"
        text = content["content"][0]["text"]
        assert stored not in text
        assert "kitchen" not in text.replace("Kitchen threshold", "").replace("kitchen_threshold", "")
        assert "<redacted>" in _json(content)["settings"]["entity_id"]

    @pytest.mark.parametrize("value", [
        "{{ states('binary_sensor.kitchen_threshold') }}",
        "{{ now().hour }}",
        "sensor.gone",
        "Plain words 1.5",
    ])
    async def test_what_the_key_may_see_stays_readable(self, hass, helper_entry, value):
        """A missing source stays named: repointing a helper needs the old ID."""
        hass.config_entries.async_update_entry(helper_entry, options={"entity_id": value})
        content, _, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, self._source_hidden(), hass)
        assert _json(content)["settings"]["entity_id"] == value

    async def test_a_sensitive_option_is_masked_in_settings_and_schema(self, hass, scripted_helper):
        # No Core helper keeps a credential, so a scripted helper's form offers one.
        entry = scripted_helper(
            {"entity_id": "sensor.kitchen", "hysteresis": 0.0, "api_key": "hunter2-secret",
             "nested": {"Password": "hunter2-secret"}, "url": "http://user:hunter2-secret@example.com/"},
            probatio.Schema({
                probatio.Required("api_key", default="hunter2-secret",
                                  description={"suggested_value": "hunter2-secret"}): selector.TextSelector(),
            }))
        content, outcome, _ = await _call("get_helper_settings", {"entry_id": entry.entry_id}, _access_key(), hass)
        assert outcome == "allowed"
        assert "hunter2" not in content["content"][0]["text"]
        body = _json(content)
        assert body["settings"]["api_key"] == "<redacted>"
        assert body["editable_settings"]["api_key"] == "<redacted>"

    async def test_a_write_returns_only_what_the_key_may_read(self, hass, helper_entry):
        content, outcome, _ = await _call(
            "set_helper_settings", {"entry_id": "helper1", "settings": {"hysteresis": 2.0}},
            self._source_hidden(), hass)
        assert outcome == "allowed", content
        assert "sensor.kitchen" not in content["content"][0]["text"]
        assert _json(content)["settings"]["entity_id"] == "<redacted>"

    async def test_a_redacted_value_cannot_be_written_back(self, hass, helper_entry):
        content, outcome, _ = await _call(
            "set_helper_settings",
            {"entry_id": "helper1", "settings": {"entity_id": "<redacted>", "hysteresis": 2.0}},
            self._source_hidden(), hass)
        assert outcome == "invalid_request"
        assert "Redacted settings" in content["content"][0]["text"]
        assert dict(helper_entry.options) == _STORED
        assert _no_flow_left(hass)

    async def test_the_hash_a_key_reads_is_the_one_a_write_accepts(self, hass, helper_entry):
        """It covers the redacted view, so it cannot confirm a guess at the hidden value."""
        key = self._source_hidden()
        read, _, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, key, hass)
        digest = _json(read)["content_hash"]
        assert digest != content_hash(dict(helper_entry.options))
        refused, outcome, _ = await _call(
            "set_helper_settings",
            {"entry_id": "helper1", "settings": {"hysteresis": 2.0},
             "expected_hash": content_hash(dict(helper_entry.options))}, key, hass)
        assert outcome != "allowed", refused
        written, outcome, _ = await _call(
            "set_helper_settings",
            {"entry_id": "helper1", "settings": {"hysteresis": 2.0}, "expected_hash": digest}, key, hass)
        assert outcome == "allowed", written

    async def test_authority_lost_while_an_approval_waits_refuses_at_execution(self, hass, helper_entry):
        key = _access_key()
        owned = _config_entry_entity(hass, helper_entry)
        key.permissions.entities[owned] = PermissionNode(state="RED")
        _, outcome, _ = await _EXECUTOR_REGISTRY["set_helper_settings"](
            {"entry_id": "helper1", "settings": {"hysteresis": 2.0}}, key, hass, _flow_data())
        assert outcome == "not_found"
        assert dict(helper_entry.options) == _STORED
        assert _no_flow_left(hass)

    async def test_a_full_scope_read_is_unchanged(self, hass, helper_entry):
        content, _, _ = await _call("get_helper_settings", {"entry_id": "helper1"}, _access_key(), hass)
        body = _json(content)
        assert body["content_hash"] == content_hash(dict(helper_entry.options))
        assert "redacted" not in body["note"]

    async def test_the_approval_card_masks_a_sensitive_option(self, hass, helper_entry):
        hass.config_entries.async_update_entry(
            helper_entry, options={"entity_id": "sensor.kitchen", "api_key": "hunter2-secret"})
        diff = await _build_diff_set_config_entry_options(
            {"entry_id": "helper1", "settings": {"api_key": "another-secret"}}, _access_key(), hass)
        assert "hunter2" not in diff["before"]
        assert "another-secret" not in diff["after"]


def test_schema_serializer_refuses_a_schema_from_another_engine():
    """Only Home Assistant's own engine, probatio, serializes a form."""
    from custom_components.phoenix_mcp.tool_common import serialize_ha_schema

    class GenuineVoluptuousSchema:  # its module is not probatio
        pass

    with pytest.raises(TypeError):
        serialize_ha_schema(GenuineVoluptuousSchema(), None)


def test_schema_serializer_uses_probatio_without_the_legacy_converter(monkeypatch):
    import sys

    probatio = pytest.importorskip("probatio")
    from custom_components.phoenix_mcp.tool_common import serialize_ha_schema

    monkeypatch.setitem(sys.modules, "voluptuous_serialize", None)
    current = probatio.Schema({probatio.Required("name"): str})
    assert serialize_ha_schema(current, None) == [{"type": "string", "name": "name", "required": True}]
