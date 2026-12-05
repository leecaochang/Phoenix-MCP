"""Official-flow driver tests for generic integration reconfiguration."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
import voluptuous as vol

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState, ConfigFlow
from homeassistant import data_entry_flow
from homeassistant.data_entry_flow import FlowResultType, section
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_integration, mock_platform

from custom_components.phoenix_mcp.tools import integration_reconfigure as subject

PROBE = "reconfigure_probe"


@pytest.fixture
def entry(hass):
    """A real config entry, loaded, as Home Assistant holds it during a reconfigure."""
    entry = MockConfigEntry(domain=PROBE, entry_id="entry-1", state=ConfigEntryState.LOADED)
    entry.add_to_hass(hass)
    yield entry
    # Leave nothing for teardown to unload: the probe integration never set up.
    entry.mock_state(hass, ConfigEntryState.NOT_LOADED)


@pytest.fixture
def drive(hass, monkeypatch, caplog):
    """Register a real reconfigure flow for the entry's integration that answers with the given results."""
    mock_integration(hass, MockModule(PROBE, partial_manifest={"config_flow": True}), built_in=False)
    mock_platform(hass, f"{PROBE}.config_flow", None)
    caplog.set_level(logging.DEBUG, logger=subject.__name__)

    def start(results, *, configure_hook=None):
        script = _Script(results, configure_hook)
        script.log = caplog
        flow = type("_ScriptedFlow", (_ScriptedFlow,), {"script": script})
        monkeypatch.setitem(config_entries.HANDLERS, PROBE, flow)
        return hass, script

    return start


def _commit(hass, entry) -> None:
    """Accept a change the way Home Assistant does, which moves the entry's modified_at."""
    revision = entry.data.get("revision", 0) + 1
    hass.config_entries.async_update_entry(entry, data={**entry.data, "revision": revision})


def _no_flow_left(hass) -> bool:
    """No reconfigure flow is still open in Home Assistant's flow manager."""
    return hass.config_entries.flow.async_progress() == []


class _Script:
    """The results a scripted flow answers with, and what reached it."""

    def __init__(self, results, configure_hook) -> None:
        self.results = list(results)
        self.configure_hook = configure_hook
        self.inputs: list[dict] = []
        self.context: dict | None = None
        self.log: pytest.LogCaptureFixture | None = None

    def abort_attempts(self) -> int:
        """How often Phoenix tried to abort a flow Home Assistant had already closed."""
        return self.log.text.count("Could not abort reconfigure flow")


class _ScriptedFlow(ConfigFlow):
    """A real config flow whose every step answers with the next scripted result."""

    VERSION = 1
    script: _Script

    async def async_step_reconfigure(self, user_input=None):
        self.script.context = dict(self.context)
        return self._answer()

    def __getattr__(self, name: str):
        # Home Assistant calls async_step_<step_id> for a form or a menu choice.
        if not name.startswith("async_step_"):
            raise AttributeError(name)
        step = name.removeprefix("async_step_")

        async def _step(user_input=None):
            return await self._continue(step, user_input)

        return _step

    async def async_step_user(self, user_input=None):
        # ConfigFlow's own user step would shadow the scripted one.
        return await self._continue("user", user_input)

    async def _continue(self, step: str, user_input) -> Any:
        # A form step gets the input as Home Assistant validated it; a menu choice opens its step without input.
        self.script.inputs.append({"next_step_id": step} if user_input is None else user_input)
        if self.script.configure_hook is not None:
            self.script.configure_hook(len(self.script.inputs), self.script.inputs[-1])
        return self._answer()

    def _answer(self) -> Any:
        result = self.script.results.pop(0)
        if isinstance(result, Exception):
            raise result
        kind = result["type"]
        if kind is FlowResultType.FORM:
            return self.async_show_form(
                step_id=result["step_id"], data_schema=result["data_schema"], errors=result["errors"])
        if kind is FlowResultType.MENU:
            return self.async_show_menu(step_id="menu", menu_options=result["menu_options"])
        if kind is FlowResultType.ABORT:
            return self.async_abort(reason=result["reason"])
        if kind is FlowResultType.EXTERNAL_STEP:
            return self.async_external_step(step_id="external", url="https://example.invalid/auth")
        if kind is FlowResultType.EXTERNAL_STEP_DONE:
            return self.async_external_step_done(next_step_id="finish")
        if kind is FlowResultType.SHOW_PROGRESS:
            self._waiting = self.hass.async_create_task(asyncio.Event().wait())
            return self.async_show_progress(step_id="progress", progress_action="wait", progress_task=self._waiting)
        if kind is FlowResultType.SHOW_PROGRESS_DONE:
            return self.async_show_progress_done(next_step_id="finish")
        raise AssertionError(f"no scripted answer for {kind}")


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

    defaults_applied: list[str] = []

    def port_default() -> int:
        defaults_applied.append("port")
        return 8123

    hass, manager = drive([
            _form({
                vol.Required("host"): str,
                vol.Required("port", default=port_default): int,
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
    # Phoenix leaves the port out and Home Assistant fills in the form's own default.
    assert manager.inputs == [
        {"host": "ha.local", "port": 8123, "username": "stored-user"},
        {"host": "ha.local"},
    ]
    assert defaults_applied == ["port"]


@pytest.mark.asyncio
async def test_optional_null_is_omitted_only_without_a_schema_default(hass, entry, drive):
    form = _form({
        vol.Optional("clearable"): str,
        # The integration accepts a cleared value, so Home Assistant's validation lets None through.
        vol.Optional("defaulted", default="keep"): vol.Maybe(str),
    })
    def commit(_call, _payload):
        _commit(hass, entry)
        entry.mock_state(hass, ConfigEntryState.LOADED)

    hass, manager = drive([form, _success()], configure_hook=commit)
    result = await subject.async_run_reconfigure_flow(
        hass, entry, {"clearable": None, "defaulted": None}, []
    )

    assert result.status == subject.STATUS_VERIFIED
    assert manager.inputs == [{"defaulted": None}]
    assert {key: manager.context[key] for key in ("source", "entry_id")} == {"source": "reconfigure", "entry_id": "entry-1"}
    assert manager.abort_attempts() == 0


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
    assert manager.inputs == [{
        "host": "stored-host",
        "advanced_settings": {
            "port": 9161,
            "community": "stored-community",
        },
    }]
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
    assert manager.inputs == [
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
    assert _no_flow_left(hass)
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
    assert _no_flow_left(hass)


@pytest.mark.asyncio
async def test_missing_and_invalid_menu_choices_abort_without_apply(hass, entry, drive):
    menu = {"type": FlowResultType.MENU, "menu_options": ["local", "cloud"]}
    hass, manager = drive([menu])
    missing = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert missing.status == subject.STATUS_ABORTED
    assert missing.details["menu_choice_index"] == 0
    assert _no_flow_left(hass)

    hass, manager = drive([menu])
    invalid = await subject.async_run_reconfigure_flow(hass, entry, {}, ["other"])
    assert invalid.status == subject.STATUS_ABORTED
    assert invalid.details["menu_options"] == ["local", "cloud"]
    assert _no_flow_left(hass)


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
    assert _no_flow_left(hass)

    hass, manager = drive([_form({}), RuntimeError("boom")])
    failed = await subject.async_run_reconfigure_flow(hass, entry, {}, [])
    assert failed.status == subject.STATUS_APPLY_FAILED
    assert failed.applied is False
    assert _no_flow_left(hass)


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
    assert _no_flow_left(hass)
