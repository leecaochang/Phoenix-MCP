"""fix_repair and set_integration_subentry run Core's own flows, only after an administrator approves.

Both are bound at approval time to what was reviewed: the issue or subentry, and the integration's
registry context. Each needs complete write scope over the integration, and an Allow capability
still queues an approval, since a fix runs integration code and a subentry can give an AI agent
Home Assistant's tools. With inspect, each shows its flow's first step without an approval and
closes the flow, under the same checks and without revealing stored configuration.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from pathlib import Path
from types import ModuleType
from unittest.mock import AsyncMock, MagicMock, patch

import homeassistant
import pytest
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.components.repairs import RepairsFlow, repairs_flow_manager
from homeassistant import data_entry_flow
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers import selector
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import (
    MockConfigEntry, MockModule, mock_config_flow, mock_integration, mock_platform,
)

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.const import (
    DOMAIN, FLOW_PROGRESS_WAIT_SECONDS, HEALTH_EXECUTION_MARGINS, HEALTH_GRANT_EXECUTION_MARGIN_SECONDS,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.request_authority import AuthorityChangedError, _approved_exec_ctx, execution_guard
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.discovery import _repair_ref
from custom_components.phoenix_mcp.tools.flow_driver import describe_step
from custom_components.phoenix_mcp.tools.helper import _with_field_help
from custom_components.phoenix_mcp.tools.integrations import _ConfigEntryActionDecision
from custom_components.phoenix_mcp.tools.integration_subentry import _execute_set_integration_subentry
from custom_components.phoenix_mcp.tools.repair_fix import _execute_fix_repair

FIX, SUB = "fixable_thing", "agent_host"


def _text(content: dict) -> str:
    return content["content"][0]["text"]


async def _data(hass) -> tuple[PhoenixData, list]:
    pending: list = []
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_settings.return_value = GlobalSettings(mesa_mode="off")
    store.list_access_keys.return_value = []
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), hass=hass,
                       mesa=await async_setup_mesa(hass, "off"))
    hass.data[DOMAIN] = data
    return data, pending


def _owned(hass, domain: str) -> tuple[MockConfigEntry, str]:
    """A config entry owning one device with one entity, the scope a key must write."""
    entry = MockConfigEntry(domain=domain, title=f"{domain} home", entry_id=f"{domain}-entry")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={(domain, "box")})
    _DEVICES[:] = [device]
    entity = er.async_get(hass).async_get_or_create(
        "sensor", domain, "probe", config_entry=entry, device_id=device.id, suggested_object_id=f"{domain}_probe")
    hass.states.async_set(entity.entity_id, "1")
    return entry, entity.entity_id


_DEVICES: list = []


def _key(entity_id: str, *, cap: str = "allow", state: str = "GREEN") -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="fixer", access_key_hash="k", created_at=utcnow(), created_by="t",
        cap_integration_reconfigure=cap,
        permissions=PermissionTree(entities={entity_id: PermissionNode(state=state)},
                                   domains={"sensor": PermissionNode(state=state)},
                                   devices={device.id: PermissionNode(state=state)
                                            for device in _DEVICES}),
    )


async def _approve(hass, data, pending, key) -> tuple[dict, str]:
    assert len(pending) == 1, pending
    row = pending[0]
    result, outcome, _ = await async_execute_approved_tool(row["tool_name"], row["args"], key, hass, data)
    return result, outcome


# Repairs: a real RepairsFlow asking one question, created by the integration's repairs platform.
class _AnswerFlow(RepairsFlow):
    answers: list = []

    async def async_step_init(self, user_input=None):
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            _AnswerFlow.answers.append(user_input)
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({vol.Required("keep"): bool}),
                                    description_placeholders={"part": "belt", "shop": "the garage"})


class _DoneFlow(RepairsFlow):
    """A fix flow that finishes on its first step, as one for an already resolved issue can."""

    async def async_step_init(self, user_input=None):
        return self.async_create_entry(data={})


class _ProgressFlow(RepairsFlow):
    """A fix flow that runs a task with a progress step, then asks to confirm, as a migration does."""

    gate: asyncio.Event
    tasks: list = []

    def __init__(self) -> None:
        self.task: asyncio.Task | None = None

    async def async_step_init(self, user_input=None):
        if self.task is None:
            self.task = self.hass.async_create_task(_ProgressFlow.gate.wait())
            _ProgressFlow.tasks.append(self.task)
        if not self.task.done():
            return self.async_show_progress(step_id="init", progress_action="migrate", progress_task=self.task)
        return self.async_show_progress_done(next_step_id="confirm")

    async def async_step_confirm(self, user_input=None):
        if user_input is not None:
            _AnswerFlow.answers.append(user_input)
            return self.async_create_entry(data={})
        return self.async_show_form(step_id="confirm", data_schema=vol.Schema({vol.Required("keep"): bool}))


class _BrowserFlow(RepairsFlow):
    """A fix flow that sends the user to an external sign-in page."""

    async def async_step_init(self, user_input=None):
        return self.async_external_step(step_id="init", url="https://example.invalid/sign-in")


class _AbortFlow(RepairsFlow):
    """A fix flow that ends with an abort, as one for an issue another fix already handled does."""

    reason = "gone_away"

    async def async_step_init(self, user_input=None):
        return self.async_abort(reason=self.reason, description_placeholders={"part": "belt"})


def _aborting(reason: str) -> type[RepairsFlow]:
    return type(f"_Abort_{reason}", (_AbortFlow,), {"reason": reason})


_FLOWS = {"stale": _DoneFlow, "migrate": _ProgressFlow, "signin": _BrowserFlow,
          "gone": _aborting("gone_away"), "busy": _aborting("already_in_progress"), "odd": _aborting("odd_reason")}


@pytest.fixture
async def repair_home(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    mock_integration(hass, MockModule(FIX))
    platform = ModuleType(f"{FIX}.repairs")

    async def async_create_fix_flow(hass_, issue_id, data):
        return _FLOWS.get(issue_id, _AnswerFlow)()

    platform.async_create_fix_flow = async_create_fix_flow  # type: ignore[attr-defined]
    mock_platform(hass, f"{FIX}.repairs", platform)
    assert await async_setup_component(hass, "repairs", {})
    assert await async_setup_component(hass, FIX, {})
    entry, entity_id = _owned(hass, FIX)
    ir.async_create_issue(hass, FIX, "worn", is_fixable=True, severity=ir.IssueSeverity.WARNING,
                          translation_key="worn", data={"part": "belt"})
    _AnswerFlow.answers = []
    _ProgressFlow.gate, _ProgressFlow.tasks = asyncio.Event(), []
    return entry, entity_id


async def test_an_allowed_fix_still_waits_for_approval_then_runs_once(hass, repair_home):
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    ref = _repair_ref(key, FIX, "worn")
    content, outcome, _ = await _call_tool("fix_repair", {"repair_ref": ref, "config": {"keep": True}}, key, hass, data)
    assert outcome == "pending_approval", content
    assert _AnswerFlow.answers == []
    assert pending[0]["diff"]["summary"].startswith("Fix repair")
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "allowed", result
    assert json.loads(_text(result))["status"] == "fixed"
    assert _AnswerFlow.answers == [{"keep": True}]
    assert ir.async_get(hass).async_get_issue(FIX, "worn") is None


async def test_a_fix_without_approval_never_runs(hass, repair_home):
    """The executor refuses its exact saved arguments unless an approval is running it."""
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn"), "config": {"keep": True}}, key, hass, data)
    content, outcome, _ = await _execute_fix_repair(pending[0]["args"], key, hass, data)
    assert outcome == "denied", content
    assert _AnswerFlow.answers == []


@pytest.mark.parametrize(("cap", "state", "expected"), [("deny", "GREEN", "denied"), ("allow", "YELLOW", "not_found")])
async def test_capability_and_complete_write_scope_are_required(hass, repair_home, cap, state, expected):
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id, cap=cap, state=state)
    content, outcome, _ = await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn")}, key, hass, data)
    assert outcome == expected, content
    assert pending == []


async def test_an_issue_from_an_integration_without_a_config_entry_is_refused(hass, repair_home):
    _entry, entity_id = repair_home
    ir.async_create_issue(hass, "yaml_only", "old", is_fixable=True, severity=ir.IssueSeverity.WARNING, translation_key="old")
    data, pending = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, "yaml_only", "old")}, key, hass, data)
    assert outcome == "denied", content
    assert "Home Assistant itself" in _text(content) and pending == []


async def test_an_issue_that_changed_after_approval_is_not_fixed(hass, repair_home):
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn"), "config": {"keep": True}}, key, hass, data)
    ir.async_create_issue(hass, FIX, "worn", is_fixable=True, severity=ir.IssueSeverity.WARNING,
                          translation_key="worn", data={"part": "chain"})
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "denied", result
    assert _AnswerFlow.answers == []


def _issue(hass, issue_id: str) -> None:
    ir.async_create_issue(hass, FIX, issue_id, is_fixable=True, severity=ir.IssueSeverity.WARNING, translation_key=issue_id)


async def test_a_fix_waits_for_its_progress_step_then_answers_the_next_form(hass, repair_home):
    _entry, entity_id = repair_home
    _issue(hass, "migrate")
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "migrate"), "config": {"keep": False}}, key, hass, data)
    hass.loop.call_later(0.2, _ProgressFlow.gate.set)
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "allowed", result
    assert json.loads(_text(result))["status"] == "fixed"
    assert _AnswerFlow.answers == [{"keep": False}]
    assert ir.async_get(hass).async_get_issue(FIX, "migrate") is None


async def test_a_progress_step_still_running_at_the_deadline_is_left_running(hass, repair_home):
    """Never reported as success, and never closed: closing the flow would cancel the integration's task."""
    _entry, entity_id = repair_home
    _issue(hass, "migrate")
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "migrate"), "config": {"keep": True}}, key, hass, data)
    with patch("custom_components.phoenix_mcp.tools.flow_driver.FLOW_PROGRESS_WAIT_SECONDS", 0.1):
        result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "invalid_request", result
    body = json.loads(_text(result))
    assert (body["status"], body["retry_safe"], body["issue_resolved"]) == ("still_running", False, False)
    assert body["details"]["progress_action"] == "migrate"
    assert not _ProgressFlow.tasks[0].cancelled() and _open_flows(hass) == 1
    assert _AnswerFlow.answers == []
    _ProgressFlow.gate.set()
    await hass.async_block_till_done()


async def test_authority_lost_during_a_progress_wait_stops_the_flow(hass, repair_home):
    """After the wait, current authority is checked before the flow is asked for its next step."""
    _entry, entity_id = repair_home
    _issue(hass, "migrate")
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "migrate"), "config": {"keep": True}}, key, hass, data)

    def revoked() -> None:
        raise AuthorityChangedError("Unauthorized.")

    approved, guard = _approved_exec_ctx.set(True), execution_guard.set(revoked)
    try:
        hass.loop.call_later(0.1, _ProgressFlow.gate.set)
        with pytest.raises(AuthorityChangedError):
            await _execute_fix_repair(pending[0]["args"], key, hass, data)
    finally:
        execution_guard.reset(guard)
        _approved_exec_ctx.reset(approved)
    assert _AnswerFlow.answers == [] and _open_flows(hass) == 0
    assert ir.async_get(hass).async_get_issue(FIX, "migrate") is not None


async def test_a_browser_step_is_still_refused_with_the_repairs_page(hass, repair_home):
    _entry, entity_id = repair_home
    _issue(hass, "signin")
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, "signin")}, key, hass, data)
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "invalid_request", result
    body = json.loads(_text(result))
    assert (body["status"], body["frontend_path"]) == ("not_started", "/config/repairs")
    assert body["details"]["step_type"] == "external" and _open_flows(hass) == 0


def test_a_health_fix_keeps_grant_time_for_its_progress_wait():
    assert HEALTH_EXECUTION_MARGINS["fix_repair"] >= FLOW_PROGRESS_WAIT_SECONDS + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS


async def test_a_reload_fix_never_starts_without_time_for_a_whole_setup():
    """A reload runs the integration's setup again, which Core lets take its full slow-setup wait; with less Health
    access left than that wait plus the usual margin, the approved fix is cancelled instead of run."""
    from datetime import timedelta
    from types import SimpleNamespace

    from homeassistant.setup import SLOW_SETUP_MAX_WAIT

    from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
    from custom_components.phoenix_mcp.admin import approvals as admin_approvals
    from custom_components.phoenix_mcp.approvals import REASON_HEALTH_GRANT_ENDING

    assert HEALTH_EXECUTION_MARGINS["reload_integration"] >= SLOW_SETUP_MAX_WAIT + HEALTH_GRANT_EXECUTION_MARGIN_SECONDS
    key = HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(),
                         created_by="admin", expires_at=utcnow() + timedelta(minutes=5))
    record = SimpleNamespace(tool_name="reload_integration")
    attempt = SimpleNamespace(data=SimpleNamespace(store=object()), approval_id="ap_1", user=SimpleNamespace(id="admin"),
                              record=record, recovery_request=False, rid="r1")
    closed = AsyncMock(return_value=record)
    with patch.object(admin_approvals, "async_update_approval_status", closed):
        result = await admin_approvals._close_without_authority(attempt, key)
    assert result is not None and closed.await_args.kwargs["closure_reason"] == REASON_HEALTH_GRANT_ENDING


@pytest.mark.parametrize("ref", ["repair_0000", "not-a-ref"])
async def test_an_unknown_reference_is_refused(hass, repair_home, ref):
    _entry, entity_id = repair_home
    data, _ = await _data(hass)
    _content, outcome, _ = await _call_tool("fix_repair", {"repair_ref": ref}, _key(entity_id), hass, data)
    assert outcome in ("not_found", "invalid_request")


# Subentries: a real ConfigSubentryFlow offering an agent with a prompt and tool access.
class _AgentFlow(config_entries.ConfigSubentryFlow):
    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="Agent", data=user_input)
        return self.async_show_form(step_id="user", data_schema=vol.Schema({
            vol.Required("prompt"): str,
            vol.Optional("llm_hass_api"): selector.SelectSelector(
                selector.SelectSelectorConfig(options=["assist"], multiple=True))}))

    async def async_step_reconfigure(self, user_input=None):
        subentry = self._get_reconfigure_subentry()
        if user_input is not None:
            return self.async_update_and_abort(self._get_entry(), subentry, data={**subentry.data, **user_input})
        return self.async_show_form(step_id="reconfigure", data_schema=vol.Schema({vol.Required("prompt"): str}))


class _HostFlow(config_entries.ConfigFlow):
    VERSION = 1

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            return self.async_update_reload_and_abort(entry, data={**entry.data, **user_input})
        schema = vol.Schema({vol.Required("host"): str, vol.Optional("port", default=8080): int})
        return self.async_show_form(step_id="reconfigure", data_schema=self.add_suggested_values_to_schema(schema, entry.data),
                                    description_placeholders={"host": entry.data.get("host", ""), "name": "Box",
                                                              "site": f"the {entry.data.get('site', '')} rack"})

    @classmethod
    def async_get_supported_subentry_types(cls, config_entry):
        return {"agent": _AgentFlow}


@pytest.fixture
async def agent_home(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    mock_integration(hass, MockModule(SUB))
    mock_platform(hass, f"{SUB}.config_flow", None)
    entry, entity_id = _owned(hass, SUB)
    with mock_config_flow(SUB, _HostFlow):
        yield entry, entity_id


async def test_adding_an_agent_waits_for_approval_and_shows_its_tools(hass, agent_home):
    entry, entity_id = agent_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    args = {"entry_id": entry.entry_id, "subentry_type": "agent",
            "config": {"prompt": "Be brief", "llm_hass_api": ["assist"]}}
    content, outcome, _ = await _call_tool("set_integration_subentry", args, key, hass, data)
    assert outcome == "pending_approval", content
    assert not entry.subentries
    assert pending[0]["diff"]["preview"]["agent_tools"] == ["assist"]
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "allowed", result
    [created] = entry.subentries.values()
    assert dict(created.data) == {"prompt": "Be brief", "llm_hass_api": ["assist"]}
    assert json.loads(_text(result))["subentry_id"] == created.subentry_id


async def test_reconfiguring_an_agent_is_bound_to_its_reviewed_settings(hass, agent_home):
    entry, entity_id = agent_home
    subentry = config_entries.ConfigSubentry(data={"prompt": "Old", "api_key": "s3cret"}, subentry_type="agent",
                                             title="Agent", unique_id=None)
    hass.config_entries.async_add_subentry(entry, subentry)
    data, pending = await _data(hass)
    key = _key(entity_id)
    args = {"entry_id": entry.entry_id, "subentry_id": subentry.subentry_id, "config": {"prompt": "New"}}
    await _call_tool("set_integration_subentry", args, key, hass, data)
    assert "s3cret" not in json.dumps(pending[0]["diff"])
    hass.config_entries.async_update_subentry(entry, subentry, data={"prompt": "Changed meanwhile"})
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "denied", result
    assert entry.subentries[subentry.subentry_id].data["prompt"] == "Changed meanwhile"
    pending.clear()
    await _call_tool("set_integration_subentry", args, key, hass, data)
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "allowed", result
    assert entry.subentries[subentry.subentry_id].data["prompt"] == "New"


async def test_an_offered_type_is_required_and_scope_is_complete(hass, agent_home):
    entry, entity_id = agent_home
    data, pending = await _data(hass)
    content, outcome, _ = await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_type": "camera", "config": {}}, _key(entity_id), hass, data)
    assert outcome == "invalid_request" and "Offered: agent" in _text(content)
    content, outcome, _ = await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_type": "agent", "config": {}}, _key(entity_id, state="YELLOW"), hass, data)
    assert outcome == "not_found" and pending == []


async def test_list_integrations_names_subentries(hass, agent_home):
    entry, entity_id = agent_home
    hass.config_entries.async_add_subentry(entry, config_entries.ConfigSubentry(
        data={"prompt": "x"}, subentry_type="agent", title="Kitchen agent", unique_id=None))
    data, _ = await _data(hass)
    key = _key(entity_id)
    key.cap_integration_write = "allow"
    content, outcome, _ = await _call_tool("list_integrations", {}, key, hass, data)
    assert outcome == "allowed", content
    [row] = [row for row in json.loads(_text(content))["integrations"] if row["entry_id"] == entry.entry_id]
    assert [(sub["subentry_type"], sub["title"]) for sub in row["subentries"]] == [("agent", "Kitchen agent")]


async def test_list_integrations_names_the_subentry_types_a_key_may_add(hass, agent_home):
    entry, entity_id = agent_home
    data, _ = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool("list_integrations", {}, key, hass, data)
    assert outcome == "allowed", content
    [row] = [row for row in json.loads(_text(content))["integrations"] if row["entry_id"] == entry.entry_id]
    assert row["supported_subentry_types"] == [{"subentry_type": "agent", "supports_reconfigure": True}]


@pytest.mark.parametrize(("state", "write_cap", "reconfigure_cap"), [
    ("YELLOW", "allow", "allow"),  # read-only scope: set_integration_subentry would refuse
    ("GREEN", "allow", "deny"),  # no reconfigure capability: listed for integration writes only
])
async def test_list_integrations_names_no_subentry_types_a_key_cannot_use(hass, agent_home, state, write_cap, reconfigure_cap):
    entry, entity_id = agent_home
    data, _ = await _data(hass)
    key = _key(entity_id, cap=reconfigure_cap, state=state)
    key.cap_integration_write = write_cap
    content, outcome, _ = await _call_tool("list_integrations", {}, key, hass, data)
    assert outcome == "allowed", content
    [row] = [row for row in json.loads(_text(content))["integrations"] if row["entry_id"] == entry.entry_id]
    assert "supported_subentry_types" not in row


async def test_list_integrations_names_only_subentries_the_key_sees_something_of(hass, agent_home):
    """A subentry title can name a device out of scope, or be a notification topic."""
    entry, entity_id = agent_home
    lobby = config_entries.ConfigSubentry(data={}, subentry_type="agent", title="Lobby Thermometer", unique_id=None)
    safe = config_entries.ConfigSubentry(data={}, subentry_type="agent", title="Master Bedroom Safe", unique_id=None)
    hass.config_entries.async_add_subentry(entry, lobby)
    hass.config_entries.async_add_subentry(entry, safe)
    registry = er.async_get(hass)
    registry.async_get_or_create("sensor", SUB, "lobby", config_entry=entry,
                                 config_subentry_id=lobby.subentry_id, suggested_object_id="lobby_temp")
    hidden = registry.async_get_or_create("lock", SUB, "safe", config_entry=entry,
                                          config_subentry_id=safe.subentry_id, suggested_object_id="safe")
    data, _ = await _data(hass)
    key = _key(entity_id)
    key.cap_integration_write = "allow"
    content, outcome, _ = await _call_tool("list_integrations", {}, key, hass, data)
    assert outcome == "allowed", content
    [row] = [row for row in json.loads(_text(content))["integrations"] if row["entry_id"] == entry.entry_id]
    assert [sub["title"] for sub in row["subentries"]] == ["Lobby Thermometer"]
    assert row["subentries_withheld"] == 1 and "Master Bedroom Safe" not in _text(content)
    hass.states.async_set(hidden.entity_id, "locked")
    whole = _key(entity_id)
    whole.cap_integration_write = "allow"
    whole.permissions.domains["lock"] = PermissionNode(state="GREEN")
    content, _, _ = await _call_tool("list_integrations", {}, whole, hass, data)
    [row] = [row for row in json.loads(_text(content))["integrations"] if row["entry_id"] == entry.entry_id]
    assert sorted(sub["title"] for sub in row["subentries"]) == ["Lobby Thermometer", "Master Bedroom Safe"]
    assert "subentries_withheld" not in row


async def test_a_readable_device_names_its_subentry_without_a_core_deprecation(hass, agent_home, caplog, monkeypatch):
    """A device bound to a subentry names it; Core logs no deprecation, and removing the old field changes nothing.

    Core deprecated DeviceEntry.config_entries_subentries for removal in 2027.10; deleting it is that release.
    Releases before 2026.9 have that field alone, so there only the first half applies.
    """
    import logging

    from custom_components.phoenix_mcp.tools.integrations import _readable_subentries

    entry, _ = agent_home
    lobby = config_entries.ConfigSubentry(data={}, subentry_type="agent", title="Lobby Thermometer", unique_id=None)
    safe = config_entries.ConfigSubentry(data={}, subentry_type="agent", title="Master Bedroom Safe", unique_id=None)
    hass.config_entries.async_add_subentry(entry, lobby)
    hass.config_entries.async_add_subentry(entry, safe)
    devices = dr.async_get(hass)
    device = devices.async_get_or_create(
        config_entry_id=entry.entry_id, config_subentry_id=lobby.subentry_id, identifiers={(SUB, "lobby")})
    devices.async_get_or_create(
        config_entry_id=entry.entry_id, config_subentry_id=safe.subentry_id, identifiers={(SUB, "safe")})

    def titles() -> list[str]:
        found = _readable_subentries(hass, entry.entry_id, dict(entry.subentries), set(), {device.id}, False)
        return [item.title for item in found]

    caplog.set_level(logging.WARNING)
    assert titles() == ["Lobby Thermometer"]
    assert "deprecated" not in caplog.text.lower()
    if hasattr(device, "config_subentry_id"):
        for owner in type(device).__mro__:
            if "config_entries_subentries" in vars(owner):
                monkeypatch.delattr(owner, "config_entries_subentries")
        assert not hasattr(device, "config_entries_subentries")
        assert titles() == ["Lobby Thermometer"]


async def test_a_subentry_change_without_approval_never_runs(hass, agent_home):
    entry, entity_id = agent_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_type": "agent", "config": {"prompt": "x"}}, key, hass, data)
    content, outcome, _ = await _execute_set_integration_subentry(pending[0]["args"], key, hass, data)
    assert outcome == "denied", content
    assert not entry.subentries


# Inspect: the first step only, with Home Assistant's own strings, and nothing stored shown.
_STRINGS = {
    "config": {
        f"component.{SUB}.config.step.reconfigure.title": "Reconnect {name}",
        f"component.{SUB}.config.step.reconfigure.description": "It is at {host} in {site}.",
        f"component.{SUB}.config.step.reconfigure.data.host": "Host",
        f"component.{SUB}.config.step.reconfigure.data_description.host": "Where {name} listens.",
    },
    "config_subentries": {
        f"component.{SUB}.config_subentries.agent.create_entry.default": "The agent is ready.",
        f"component.{SUB}.config_subentries.agent.step.user.title": "New agent",
        f"component.{SUB}.config_subentries.agent.step.user.data.prompt": "Instructions",
        f"component.{SUB}.config_subentries.agent.step.reconfigure.data.prompt": "Instructions",
    },
    "issues": {
        f"component.{FIX}.issues.worn.fix_flow.step.confirm.title": "Replace the {part}",
        f"component.{FIX}.issues.worn.fix_flow.step.confirm.description": "Order it from {shop}.",
        f"component.{FIX}.issues.worn.fix_flow.step.confirm.data.keep": "Keep the old one",
        f"component.{FIX}.issues.gone.fix_flow.abort.gone_away": "The {part} was already replaced.",
        f"component.{FIX}.issues.stale.fix_flow.create_entry.default": "Nothing was left to fix.",
    },
}


@pytest.fixture
def strings():
    async def translations(hass_, language, category, domains):
        return _STRINGS.get(category, {})

    with patch("custom_components.phoenix_mcp.tools.flow_driver.async_get_translations", side_effect=translations):
        yield


def _open_flows(hass) -> int:
    managers = (hass.config_entries.flow, hass.config_entries.subentries, repairs_flow_manager(hass))
    return sum(len(manager.async_progress()) for manager in managers if manager is not None)


async def test_inspecting_a_reconfigure_shows_the_form_and_no_stored_value(hass, agent_home, strings):
    entry, entity_id = agent_home
    hass.config_entries.async_update_entry(entry, data={"host": "10.0.0.7", "token": "s3cret", "site": "North Wing"})
    assert await async_setup_component(hass, "repairs", {})
    data, pending = await _data(hass)
    content, outcome, _ = await _call_tool(
        "reconfigure_integration", {"entry_id": entry.entry_id, "inspect": True}, _key(entity_id), hass, data)
    assert outcome == "allowed", content
    body = json.loads(_text(content))
    step = body["step"]
    # The host and a placeholder containing the stored site name are both withheld.
    assert (step["step_id"], step["title"], step["description"]) == (
        "reconfigure", "Reconnect Box", "It is at <redacted> in <redacted>.")
    host = next(field for field in step["schema"] if field["name"] == "host")
    assert (host["label"], host["help"]) == ("Host", "Where Box listens.")
    # The form's stored suggestion, its static default and the placeholder naming the stored host stay out.
    assert not {"10.0.0.7", "s3cret", "8080"} & set(json.dumps(body).replace('"', " ").split())
    assert not any(value in json.dumps(body) for value in ("10.0.0.7", "s3cret", "North Wing"))
    assert pending == [] and _open_flows(hass) == 0
    assert dict(entry.data) == {"host": "10.0.0.7", "token": "s3cret", "site": "North Wing"}


async def test_inspecting_a_subentry_shows_its_first_step_and_closes_it(hass, agent_home, strings):
    entry, entity_id = agent_home
    assert await async_setup_component(hass, "repairs", {})
    subentry = config_entries.ConfigSubentry(data={"prompt": "Old secret plan", "api_key": "s3cret"},
                                             subentry_type="agent", title="Agent", unique_id=None)
    hass.config_entries.async_add_subentry(entry, subentry)
    data, pending = await _data(hass)
    key = _key(entity_id)
    added, outcome, _ = await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_type": "agent", "inspect": True}, key, hass, data)
    assert outcome == "allowed", added
    step = json.loads(_text(added))["step"]
    assert (step["title"], [field.get("label") for field in step["schema"]]) == ("New agent", ["Instructions", None])
    changed, outcome, _ = await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_id": subentry.subentry_id, "inspect": True}, key, hass, data)
    assert outcome == "allowed", changed
    assert "Old secret plan" not in _text(changed) and "s3cret" not in _text(changed)
    assert pending == [] and _open_flows(hass) == 0 and len(entry.subentries) == 1


async def test_inspecting_a_repair_answers_nothing_and_leaves_the_issue(hass, repair_home, strings):
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool(
        "fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn"), "inspect": True}, key, hass, data)
    assert outcome == "allowed", content
    step = json.loads(_text(content))["step"]
    # The issue's own data ("belt") is withheld; the other placeholder is the flow's text.
    assert (step["step_id"], step["title"], step["description"]) == ("confirm", "Replace the <redacted>", "Order it from the garage.")
    assert step["schema"][0]["label"] == "Keep the old one"
    assert _AnswerFlow.answers == [] and pending == [] and _open_flows(hass) == 0
    assert ir.async_get(hass).async_get_issue(FIX, "worn") is not None


async def test_a_first_step_that_finishes_the_flow_is_reported_as_such(hass, repair_home, strings):
    _entry, entity_id = repair_home
    ir.async_create_issue(hass, FIX, "stale", is_fixable=True, severity=ir.IssueSeverity.WARNING, translation_key="stale")
    data, _pending = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool(
        "fix_repair", {"repair_ref": _repair_ref(key, FIX, "stale"), "inspect": True}, key, hass, data)
    assert outcome == "invalid_request", content
    body = json.loads(_text(content))
    assert (body["status"], body["may_have_changed"]) == ("flow_ended_at_first_step", True)
    assert _open_flows(hass) == 0


@pytest.mark.parametrize(("cap", "state", "expected"), [("deny", "GREEN", "denied"), ("allow", "YELLOW", "not_found")])
async def test_inspect_needs_the_capability_and_complete_write_scope(hass, repair_home, agent_home, strings, cap, state, expected):
    repair_entry, repair_entity = repair_home
    agent_entry, _agent_entity = agent_home
    data, _ = await _data(hass)
    key = _key(repair_entity, cap=cap, state=state)
    for name, args in (("fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn")}),
                       ("set_integration_subentry", {"entry_id": agent_entry.entry_id, "subentry_type": "agent"}),
                       ("reconfigure_integration", {"entry_id": agent_entry.entry_id})):
        content, outcome, _ = await _call_tool(name, {**args, "inspect": True}, key, hass, data)
        assert outcome in (expected, "not_found"), (name, content)
    assert _AnswerFlow.answers == [] and _open_flows(hass) == 0


async def test_a_mesa_deny_refuses_inspect_before_any_flow_opens(hass, repair_home, strings):
    _entry, entity_id = repair_home
    data, _ = await _data(hass)
    key = _key(entity_id)
    deny = _ConfigEntryActionDecision("deny", ["repair.fix"], [], [], "f" * 64, [])
    with patch("custom_components.phoenix_mcp.tools.repair_fix._config_entry_action_decision", return_value=deny):
        content, outcome, _ = await _call_tool(
            "fix_repair", {"repair_ref": _repair_ref(key, FIX, "worn"), "inspect": True}, key, hass, data)
    assert outcome == "denied", content
    assert _AnswerFlow.answers == [] and _open_flows(hass) == 0


@pytest.mark.parametrize("extra", [{"config": {"keep": True}}, {"menu_choices": ["confirm"]}, {"inspect": "yes"}])
async def test_inspect_takes_no_answers(hass, repair_home, extra):
    _entry, entity_id = repair_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    args = {"repair_ref": _repair_ref(key, FIX, "worn"), "inspect": True, **extra}
    content, outcome, _ = await _call_tool("fix_repair", args, key, hass, data)
    assert outcome == "invalid_request", content
    assert _AnswerFlow.answers == [] and pending == []


def test_a_menu_step_lists_each_option_with_its_label():
    strings = {"component.x.config.step.pick.menu_options.fast": "Fast setup for {name}"}
    body = describe_step({"type": FlowResultType.MENU, "step_id": "pick", "menu_options": ["fast", "slow"]},
                         strings, "component.x.config.", {"name": "Box"})
    assert body["menu_options"] == [{"option": "fast", "label": "Fast setup for Box"}, {"option": "slow"}]


async def test_helper_help_fills_placeholders_and_names_error_codes(hass, strings):
    _STRINGS["config"].update({
        "component.helpy.config.step.user.description": "Pick a source for {what}.",
        "component.helpy.config.step.user.data_description.source": "The {what} to follow.",
        "component.helpy.config.error.not_numeric": "{what} must be numeric.",
    })
    schema = [{"name": "source"}]
    description, messages, _submit = await _with_field_help(
        hass, "helpy", "config", "user", schema, {"what": "sensor"}, {"source": "not_numeric", "base": "unknown_code"})
    assert description == "Pick a source for sensor."
    assert schema[0]["help"] == "The sensor to follow."
    assert messages == {"source": "sensor must be numeric."}


def test_a_form_section_takes_its_own_title_and_its_fields_their_labels():
    strings = {"component.x.config.step.edit.sections.advanced.name": "Advanced settings",
               "component.x.config.step.edit.sections.advanced.data.timeout": "Timeout"}
    result = {"type": FlowResultType.FORM, "step_id": "edit", "data_schema": vol.Schema({
        vol.Required("advanced"): data_entry_flow.section(vol.Schema({vol.Optional("timeout", default=5): int}))})}
    [section] = describe_step(result, strings, "component.x.config.", {})["schema"]
    assert (section["label"], section["schema"][0]["label"]) == ("Advanced settings", "Timeout")
    assert "default" not in json.dumps(section)



# Flow endings, option labels and submit labels, read as Home Assistant's dialog shows them.
@pytest.mark.parametrize(("issue_id", "expected"), [
    ("gone", "The belt was already replaced."),
    ("busy", "common"),
    ("odd", None),
    ("stale", "Nothing was left to fix."),
])
async def test_a_flow_ending_at_its_first_step_gives_its_text(hass, repair_home, strings, issue_id, expected):
    _entry, entity_id = repair_home
    ir.async_create_issue(hass, FIX, issue_id, is_fixable=True, severity=ir.IssueSeverity.WARNING, translation_key=issue_id)
    data, _pending = await _data(hass)
    key = _key(entity_id)
    content, _outcome, _ = await _call_tool(
        "fix_repair", {"repair_ref": _repair_ref(key, FIX, issue_id), "inspect": True}, key, hass, data)
    body = json.loads(_text(content))
    assert body["status"] == "flow_ended_at_first_step"
    if expected == "common":
        # Home Assistant's own common abort text, which its releases reword.
        source = json.loads((Path(homeassistant.__file__).parent / "strings.json").read_text(encoding="utf-8"))
        expected = source["common"]["config_flow"]["abort"]["already_in_progress"]
    assert body.get("flow_text") == expected


@pytest.mark.parametrize(("issue_id", "expected"), [("gone", "The belt was already replaced."), ("odd", None)])
async def test_an_approved_fix_that_aborts_gives_its_text(hass, repair_home, strings, issue_id, expected):
    _entry, entity_id = repair_home
    ir.async_create_issue(hass, FIX, issue_id, is_fixable=True, severity=ir.IssueSeverity.WARNING, translation_key=issue_id)
    data, pending = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool("fix_repair", {"repair_ref": _repair_ref(key, FIX, issue_id)}, key, hass, data)
    assert outcome == "pending_approval", content
    result, outcome = await _approve(hass, data, pending, key)
    body = json.loads(_text(result))
    assert outcome == "invalid_request" and body["details"]["flow_reason"] == ("gone_away" if issue_id == "gone" else "odd_reason")
    assert body.get("flow_text") == expected


async def test_an_added_subentry_gives_its_create_entry_text(hass, agent_home, strings):
    entry, entity_id = agent_home
    data, pending = await _data(hass)
    key = _key(entity_id)
    content, outcome, _ = await _call_tool("set_integration_subentry", {
        "entry_id": entry.entry_id, "subentry_type": "agent", "config": {"prompt": "Be brief"}}, key, hass, data)
    assert outcome == "pending_approval", content
    result, outcome = await _approve(hass, data, pending, key)
    assert outcome == "allowed", result
    assert json.loads(_text(result))["flow_text"] == "The agent is ready."


async def test_a_reconfigure_gives_home_assistants_common_success_text(hass, agent_home, strings):
    entry, entity_id = agent_home
    hass.config_entries.async_update_entry(entry, data={"host": "10.0.0.7"})
    data, _pending = await _data(hass)
    key = _key(entity_id)
    result, outcome, _ = await _call_tool(
        "reconfigure_integration", {"entry_id": entry.entry_id, "config": {"host": "10.0.0.8"}}, key, hass, data)
    body = json.loads(_text(result))
    assert body["applied"] is True, body
    assert body["flow_text"] == "Reconfiguration was successful"


def test_a_select_field_takes_its_option_labels_and_a_form_its_submit_label():
    strings = {"component.x.selector.speed.options.fast": "Fast lane",
               "component.x.config.step.edit.submit": "Save {name}",
               "component.y.selector.speed.options.slow": "Another integration's label"}
    result = {"type": FlowResultType.FORM, "step_id": "edit", "data_schema": vol.Schema({
        vol.Required("speed"): selector.SelectSelector(selector.SelectSelectorConfig(
            options=["fast", "slow"], translation_key="speed")),
        vol.Optional("plain"): selector.SelectSelector(selector.SelectSelectorConfig(options=["fast"]))})}
    body = describe_step(result, strings, "component.x.config.", {"name": "Box"})
    speed, plain = body["schema"]
    assert speed["option_labels"] == {"fast": "Fast lane"}
    assert "option_labels" not in plain
    assert body["submit_label"] == "Save Box"
    assert "submit_label" not in describe_step({**result, "step_id": "other"}, strings, "component.x.config.", {})


@pytest.mark.parametrize(("result", "expected"), [
    ({"type": FlowResultType.CREATE_ENTRY, "description": "linked"}, "Linked to Box."),
    ({"type": FlowResultType.CREATE_ENTRY}, "Added."),
    ({"type": FlowResultType.ABORT, "reason": "single_instance_allowed"},
     "Already configured. Only a single configuration is possible."),
    ({"type": FlowResultType.ABORT, "reason": None}, None),
    ({"type": FlowResultType.FORM, "step_id": "user"}, None),
])
async def test_a_helper_refusal_and_an_ending_read_home_assistants_text(hass, strings, result, expected):
    from custom_components.phoenix_mcp.tools.flow_driver import async_ending_text

    _STRINGS["config"].update({"component.helpy.config.create_entry.linked": "Linked to {name}.",
                               "component.helpy.config.create_entry.default": "Added."})
    text = await async_ending_text(hass, {**result, "description_placeholders": {"name": "Box"}}, "helpy", "config",
                                   "component.helpy.config.", set(), str)
    assert text == expected
