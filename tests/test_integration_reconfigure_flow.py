"""Official-flow driver tests for generic integration reconfiguration."""

from __future__ import annotations


import pytest
import voluptuous as vol

from homeassistant.config_entries import ConfigEntryState
from homeassistant import data_entry_flow
from homeassistant.data_entry_flow import FlowResultType, section
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.tools import integration_reconfigure as subject


@pytest.fixture
def entry(hass):
    """A real config entry, loaded, as Home Assistant holds it during a reconfigure."""
    entry = MockConfigEntry(domain="demo", entry_id="entry-1", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    yield entry
    # Leave nothing for teardown to unload: the demo integration never set up.
    entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


@pytest.fixture
def drive(hass, monkeypatch):
    """Script the flow Home Assistant runs for the entry; the entry and registry stay real."""

    def start(results, *, configure_hook=None):
        manager = _FlowManager(results, configure_hook=configure_hook)
        monkeypatch.setattr(hass.config_entries, "flow", manager)
        return hass, manager

    return start


def _commit(hass, entry) -> None:
    """Accept a change the way Home Assistant does, which moves the entry's modified_at."""
    revision = entry.data.get("revision", 0) + 1
    hass.config_entries.async_update_entry(entry, data={**entry.data, "revision": revision})


class _FlowManager:
    def __init__(self, results, *, configure_hook=None) -> None:
        self.results = list(results)
        self.configure_hook = configure_hook
        self.inputs = []
        self.aborted = []
        self.init_context = None

    async def async_init(self, domain, *, context):
        self.init_context = (domain, context)
        first = dict(self.results.pop(0))
        first.setdefault("flow_id", "flow-1")
        return first

    async def async_configure(self, flow_id, user_input):
        self.inputs.append((flow_id, user_input))
        if self.configure_hook is not None:
            self.configure_hook(len(self.inputs), user_input)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        result = dict(result)
        result.setdefault("flow_id", flow_id)
        return result

    def async_abort(self, flow_id):
        self.aborted.append(flow_id)


def _form(schema, *, errors=None, step_id="user"):
    return {
        "type": FlowResultType.FORM,
        "step_id": step_id,
        "data_schema": vol.Schema(schema),
        "errors": errors or {},
    }


def _success():
    return {
        "type": FlowResultType.ABORT,
        "reason": subject.RECONFIGURE_SUCCESS_REASON,
    }


def _conditional_form():
    """A form from HA's own markers, with fields shown only on a condition."""
    return _form({
        vol.Required("mode"): str,
        data_entry_flow.Required("host", visible={"field": "mode", "value": "remote"}): str,
        vol.Required("nested"): section(vol.Schema({
            data_entry_flow.Optional("port", visible={"field": "extra", "value": True}): int,
        })),
    })


def test_conditional_fields_reach_the_agent_as_they_reach_the_frontend():
    form = _conditional_form()
    public = {field["name"]: field for field in subject._public_schema(form)}
    assert public["host"]["visible"] == data_entry_flow.Required(
        "host", visible={"field": "mode", "value": "remote"}).visible
    assert "visible" not in public["mode"]
    assert public["nested"]["schema"][0]["visible"]


def test_a_conditional_required_field_is_left_for_ha_to_judge():
    form = _conditional_form()
    payload, missing = subject._form_payload(form, {"mode": "local"}, set())
    assert missing == []
    assert payload == {"mode": "local", "nested": {}}
    # An unconditional required field is still reported.
    assert subject._form_payload(form, {}, set())[1] == ["mode"]


@pytest.mark.asyncio
async def test_forms_reuse_repeated_fields_and_leave_static_defaults_to_ha(hass, entry, drive):

    def commit(call, _payload):
        if call == 2:
            _commit(hass, entry)
            entry.mock_state(hass, ConfigEntryState.UNLOAD_IN_PROGRESS)
            entry.mock_state(hass, ConfigEntryState.LOADED)

    hass, manager = drive([
            _form({
                vol.Required("host"): str,
                vol.Required("port", default=8123): int,
                vol.Required(
                    "username", description={"suggested_value": "stored-user"}
                ): str,
            }),
            _form({vol.Required("host"): str, vol.Optional("name"): str}, step_id="again"),
            _success(),
        ],
        configure_hook=commit,
    )
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {"host": "ha.local"}, []
    )
    assert result.status == subject.STATUS_VERIFIED
    assert manager.inputs == [
        ("flow-1", {"host": "ha.local", "username": "stored-user"}),
        ("flow-1", {"host": "ha.local"}),
    ]


@pytest.mark.asyncio
async def test_optional_null_is_omitted_only_without_a_schema_default(hass, entry, drive):
    form = _form({
        vol.Optional("clearable"): str,
        vol.Optional("defaulted", default="keep"): str,
    })
    def commit(_call, _payload):
        _commit(hass, entry)
        entry.mock_state(hass, ConfigEntryState.LOADED)

    hass, manager = drive([form, _success()], configure_hook=commit)
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {"clearable": None, "defaulted": None}, []
    )

    assert result.status == subject.STATUS_VERIFIED
    assert manager.inputs == [("flow-1", {"defaulted": None})]
    assert manager.init_context[1] == {"source": "reconfigure", "entry_id": "entry-1"}
    assert not manager.aborted


@pytest.mark.asyncio
async def test_expandable_sections_use_flat_fields_and_hide_nested_fallbacks(hass, entry, drive):

    def commit(_call, _payload):
        _commit(hass, entry)
        entry.mock_state(hass, ConfigEntryState.LOADED)

    form = _form({
        vol.Required(
            "host", description={"suggested_value": "stored-host"}
        ): str,
        vol.Required(
            "advanced_settings",
            description={
                "suggested_value": {"port": 9161, "community": "stored-community"}
            },
        ): section(
            vol.Schema({
                vol.Required("port", default=161): int,
                vol.Required("community", default="public"): str,
            }),
            {"collapsed": True},
        ),
    })
    hass, manager = drive([form, _success()], configure_hook=commit)
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])

    assert result.status == subject.STATUS_VERIFIED
    assert manager.inputs == [("flow-1", {
        "host": "stored-host",
        "advanced_settings": {
            "port": 9161,
            "community": "stored-community",
        },
    })]
    public_schema = subject._public_schema(form)
    assert public_schema is not None
    rendered = repr(public_schema)
    assert "stored-host" not in rendered
    assert "stored-community" not in rendered
    assert "public" not in rendered
    assert "9161" not in rendered
    nested = public_schema[1]["schema"]
    assert nested[1]["name"] == "community"
    assert nested[1]["sensitive"] is True


@pytest.mark.asyncio
async def test_menu_choices_are_consumed_in_order(hass, entry, drive):

    def commit(call, _payload):
        if call == 3:
            _commit(hass, entry)
            entry.mock_state(hass, ConfigEntryState.LOADED)

    menu = {"type": FlowResultType.MENU, "menu_options": ["local", "cloud"]}
    hass, manager = drive([menu, menu, _form({}), _success()],
        configure_hook=commit,
    )
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {}, ["local", "cloud"]
    )
    assert result.status == subject.STATUS_VERIFIED
    assert [payload for _, payload in manager.inputs] == [
        {"next_step_id": "local"},
        {"next_step_id": "cloud"},
        {},
    ]


@pytest.mark.asyncio
async def test_validation_errors_return_redacted_schema_and_abort(hass, entry, drive):
    first = _form(
        {
            vol.Required(
                "password", description={"suggested_value": "stored-secret"}
            ): str,
            vol.Optional("host", default="stored-host"): str,
        }
    )
    rejected = _form(
        {vol.Required("password"): str}, errors={"password": "invalid_auth"}
    )
    hass, manager = drive([first, rejected])
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {"password": "new-secret"}, []
    )
    assert result.status == subject.STATUS_ABORTED
    assert result.details["validation_errors"] == {"password": "invalid_auth"}
    assert result.details["schema"][0]["sensitive"] is True
    rendered = repr(result.details)
    assert "stored-secret" not in rendered
    assert "stored-host" not in rendered
    assert manager.aborted == ["flow-1"]
    assert len(manager.inputs) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "unsupported",
    [FlowResultType.EXTERNAL_STEP, FlowResultType.EXTERNAL_STEP_DONE,
     FlowResultType.SHOW_PROGRESS, FlowResultType.SHOW_PROGRESS_DONE],
)
async def test_unsupported_steps_are_exact_and_cleaned_up(hass, entry, drive, unsupported):
    hass, manager = drive([{"type": unsupported}])
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_ABORTED
    assert "Browser/OAuth" in result.reason
    assert result.details["step_type"] == unsupported.value
    assert manager.aborted == ["flow-1"]


@pytest.mark.asyncio
async def test_missing_and_invalid_menu_choices_abort_without_apply(hass, entry, drive):
    menu = {"type": FlowResultType.MENU, "menu_options": ["local", "cloud"]}
    hass, manager = drive([menu])
    missing = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert missing.status == subject.STATUS_ABORTED
    assert missing.details["menu_choice_index"] == 0
    assert manager.aborted == ["flow-1"]

    hass, manager = drive([menu])
    invalid = await subject.async_run_reconfigure_flow(hass, entry, {}, ["other"])
    assert invalid.status == subject.STATUS_ABORTED
    assert invalid.details["menu_options"] == ["local", "cloud"]
    assert manager.aborted == ["flow-1"]


@pytest.mark.asyncio
async def test_success_with_unused_values_is_applied_but_incomplete(hass, entry, drive, monkeypatch):
    monkeypatch.setattr(subject, "RELOAD_VERIFY_TIMEOUT", 0.001)

    def commit(_call, _payload):
        _commit(hass, entry)

    hass, _manager = drive([_form({vol.Required("host"): str}), _success()], configure_hook=commit
    )
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {"host": "ha.local", "unused": 1}, ["unused-menu"]
    )
    assert result.status == subject.STATUS_INCOMPLETE
    assert result.applied is True
    assert result.details["unused_config_fields"] == ["unused"]
    assert result.details["unused_menu_choices"] == ["unused-menu"]


@pytest.mark.asyncio
async def test_success_without_attributable_reload_is_unverified(hass, entry, drive, monkeypatch):
    monkeypatch.setattr(subject, "RELOAD_VERIFY_TIMEOUT", 0.001)
    hass, _manager = drive([_form({}), _success()])
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_UNVERIFIED
    assert result.applied is True


@pytest.mark.asyncio
async def test_foreign_precommit_transition_is_not_attributed(hass, entry, drive, monkeypatch):
    monkeypatch.setattr(subject, "RELOAD_VERIFY_TIMEOUT", 0.001)

    def foreign_then_commit(_call, _payload):
        entry.mock_state(hass, ConfigEntryState.LOADED)  # still on the old boundary
        _commit(hass, entry)

    hass, _manager = drive([_form({}), _success()], configure_hook=foreign_then_commit
    )
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_UNVERIFIED
    assert result.details["reload_verified"] is False


@pytest.mark.asyncio
async def test_setup_failure_is_an_applied_but_unverified_result(hass, entry, drive):

    def fail_setup(_call, _payload):
        _commit(hass, entry)
        entry.mock_state(hass, ConfigEntryState.SETUP_ERROR)

    hass, _manager = drive([_form({}), _success()], configure_hook=fail_setup
    )
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_UNVERIFIED
    assert result.applied is True
    assert result.details["reload_verified"] is False


@pytest.mark.asyncio
async def test_abort_and_apply_failures_remain_non_applied(hass, entry, drive):
    hass, manager = drive([_form({}), {"type": FlowResultType.ABORT, "reason": "already_configured"}],
    )
    aborted = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert aborted.status == subject.STATUS_ABORTED
    assert aborted.applied is False
    assert manager.aborted == ["flow-1"]

    hass, manager = drive([_form({}), RuntimeError("boom")])
    failed = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert failed.status == subject.STATUS_APPLY_FAILED
    assert failed.applied is False
    assert manager.aborted == ["flow-1"]


@pytest.mark.asyncio
async def test_exception_after_modified_at_is_applied_and_never_safe_to_retry(hass, entry, drive):

    def mutate(_call, _payload):
        _commit(hass, entry)

    hass, _manager = drive([_form({}), RuntimeError("ambiguous")], configure_hook=mutate
    )
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_UNVERIFIED
    assert result.applied is True


@pytest.mark.asyncio
async def test_step_budget_aborts_the_correct_manager(hass, entry, drive, monkeypatch):
    monkeypatch.setattr(subject, "FLOW_STEP_BUDGET", 3)
    forms = [_form({}, step_id=str(index)) for index in range(4)]
    hass, manager = drive(forms)
    result = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert result.status == subject.STATUS_ABORTED
    assert result.details["step_budget"] == 3
    assert len(manager.inputs) == 3
    assert manager.aborted == ["flow-1"]
