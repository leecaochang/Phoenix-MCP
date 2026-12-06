"""Shared test fixtures for Phoenix MCP integration tests."""

from __future__ import annotations

import contextvars
import importlib
import logging
import os
import re
from unittest.mock import AsyncMock, patch

import pytest

importlib.import_module("custom_components.phoenix_mcp")
# Entry setup registers the tool handlers; a test that calls dispatch directly has no setup.
importlib.import_module("custom_components.phoenix_mcp.tool_registration")


def pytest_addoption(parser):
    parser.addoption("--crash-tests", action="store_true",
                     help="also run the tests that end a child interpreter on purpose (always on in CI)")


def pytest_collection_modifyitems(config, items):
    """Skip crashes_interpreter tests outside CI unless --crash-tests asks for them.

    Each one ends a child Python in C, which on a desktop leaves a crash report and a dialog.
    """
    if config.getoption("--crash-tests") or os.environ.get("CI"):
        return
    skip = pytest.mark.skip(reason="ends a child interpreter; run with --crash-tests or in CI")
    for item in items:
        if "crashes_interpreter" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True, scope="session")
def loaded_catalogs():
    """Entry setup loads the string catalogs; tests that render text without setup need them too."""
    from custom_components.phoenix_mcp.catalog_text import load_catalogs

    load_catalogs()


@pytest.fixture(autouse=True)
async def cleanup_mesa_policy_workers(hass):
    """Shut down mesa-core policy workers after each test.

    Unit tests call its async API outside integration setup, so nothing else stops them.
    """
    from custom_components.phoenix_mcp.mesa_core import ashutdown_policy_workers

    yield
    await ashutdown_policy_workers()


@pytest.fixture(autouse=True)
def inprocess_template_worker(request, monkeypatch):
    """Run template worker requests in this process with the worker's own request code.

    The real worker costs a second of startup per call and its memory limit needs Linux, so
    only modules that set REAL_TEMPLATE_WORKER spawn it. Slots, spawn and authority checks are
    skipped here; those modules cover them.
    """
    if getattr(request.module, "REAL_TEMPLATE_WORKER", False):
        return
    from custom_components.phoenix_mcp import template_limits, template_render, template_worker

    limits = {name: value for name, value in vars(template_limits).items() if name.isupper()}

    async def run(payload: dict, hass, data) -> tuple[int, bytes]:
        code, output = template_worker.run_payload(template_render.encoded_payload(payload), limits)
        return code, output.encode()

    monkeypatch.setattr(template_render, "_run_worker", run)


@pytest.fixture(autouse=True)
def forget_unsettled_ws_commands():
    """A test's still-running HA command must not block review in the next test.

    The tracking set is process-wide by design; each test has its own loop.
    """
    from custom_components.phoenix_mcp import ws_dispatch

    yield
    ws_dispatch._UNSETTLED.clear()


class _CoreDeprecationReports(logging.Handler):
    """Keeps the warnings in which Home Assistant reports Phoenix calling something it will remove."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.reports: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        text = record.getMessage()
        lowered = text.lower()
        if "phoenix_mcp" in lowered and ("deprecat" in lowered or "will stop working" in lowered):
            self.reports.append(text)


@pytest.fixture(autouse=True)
def no_core_deprecation_names_phoenix():
    """Fail a test during which Home Assistant reports Phoenix using a Core API marked for removal.

    Core names the calling integration when it reports a deprecated function, property or constant;
    such a call breaks in a later release, so it must be replaced while both forms exist.
    """
    reports = _CoreDeprecationReports()
    root = logging.getLogger()
    root.addHandler(reports)
    try:
        yield
    finally:
        root.removeHandler(reports)
    if reports.reports:
        pytest.fail("Home Assistant reported a deprecated call from Phoenix: " + reports.reports[0][:600])


@pytest.fixture
def custom_sentence_recognition(monkeypatch):
    """Mark a real HA match with the metadata used for custom sentence precedence."""
    from custom_components.phoenix_mcp.routing import command_routing

    recognize = command_routing.async_recognize

    async def custom(*args, **kwargs):
        result = await recognize(*args, **kwargs)
        assert result is not None
        result.intent_metadata = {**(result.intent_metadata or {}), "hass_custom_sentence": True}
        return result

    monkeypatch.setattr(command_routing, "async_recognize", custom)


@pytest.fixture
def immediate_authoring_observation(monkeypatch):
    """Skip the authoring registration wait.

    No-op reload tests do not sleep, and observation still runs for real.
    """
    from custom_components.phoenix_mcp import entity_registration

    monkeypatch.setattr(entity_registration, "AUTHORING_REGISTRATION_TIMEOUT_SECONDS", 0)


@pytest.fixture
def immediate_command_observation(monkeypatch):
    """Observe real state without wall-clock waits in dispatch contract tests."""
    from custom_components.phoenix_mcp.routing import command_verification

    monkeypatch.setattr(command_verification, "COMMAND_VERIFICATION_WAIT_SECONDS", 0)


@pytest.fixture(autouse=True)
def isolated_config_dir(hass, tmp_path):
    """Give each test its own config dir, so files a test lays out never leak between tests."""
    hass.config.config_dir = str(tmp_path)
    return tmp_path


class _FailOpenRecords(logging.Handler):
    """Collects Phoenix's fail-open warnings; its own handler, so caplog.clear() keeps them."""

    def __init__(self, marker: str) -> None:
        super().__init__(level=logging.DEBUG)
        self.marker = marker
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage().startswith(self.marker):
            self.messages.append(record.getMessage())


# Words a fail_open reason needs at the least.
_FAIL_OPEN_REASON_WORDS = 3


@pytest.fixture(autouse=True)
def _no_unexpected_fail_open(request):
    """Fail a test in which Phoenix fell back from a failed Home Assistant read, unless the
    test function itself is marked `fail_open("what the test makes fail")`: a fallback the
    test did not cause means its model of Home Assistant is wrong somewhere, which the
    default would otherwise hide. A module or class mark would exempt tests that never
    asked for it, so it is refused; a marked test must log the fallback it names."""
    from custom_components.phoenix_mcp import helpers

    own = [mark for mark in request.node.own_markers if mark.name == "fail_open"]
    if request.node.get_closest_marker("fail_open") and not own:
        pytest.fail("mark the test function itself with fail_open, not its module or class")
    reason = own[0].args[0] if own and own[0].args else ""
    if own and (not isinstance(reason, str) or len(re.findall(r"\w+", reason)) < _FAIL_OPEN_REASON_WORDS):
        pytest.fail('fail_open needs a reason: @pytest.mark.fail_open("what the test makes fail")')
    helpers._fail_open_warned.clear()  # each test sees a site's first warning
    records = _FailOpenRecords(helpers.FAIL_OPEN_MARKER)
    root = logging.getLogger()
    root.addHandler(records)
    try:
        yield
    finally:
        root.removeHandler(records)
    if own:
        assert records.messages, f"marked fail_open ({reason}) but Phoenix logged no fallback"
        return
    assert not records.messages, f"Phoenix fell back from a failed Home Assistant read: {records.messages}"


# Domains whose real services a test may reach; each sets up with an empty config.
SERVICE_DOMAINS = (
    "homeassistant", "light", "switch", "fan", "lock", "cover", "climate", "media_player", "vacuum", "valve",
    "humidifier", "water_heater", "siren", "alarm_control_panel", "remote", "lawn_mower", "button", "number",
    "select", "scene", "script", "automation", "input_boolean", "notify", "todo", "camera", "text", "update",
    "event", "weather", "time", "date", "datetime",
    "counter", "input_button", "input_datetime", "input_number", "input_select", "input_text", "timer",
)
_CALL_FLAGS: contextvars.ContextVar[dict | None] = contextvars.ContextVar("phoenix_test_call_flags", default=None)


@pytest.fixture
async def service_calls(hass):
    """Every service call Core runs, with Core's real services for SERVICE_DOMAINS set up.

    Each record is the call_service event's domain, service and service_data, plus the
    caller's `blocking` and `return_response`. A call to a service nobody registered is
    recorded too, with `not_found: True`, before Core raises ServiceNotFound, so a test
    asserting no call cannot pass only because the service was missing.
    """
    from homeassistant.const import EVENT_CALL_SERVICE
    from homeassistant.core import ServiceRegistry, callback
    from homeassistant.exceptions import ServiceNotFound
    from homeassistant.setup import async_setup_component

    for domain in SERVICE_DOMAINS:
        assert await async_setup_component(hass, domain, {})
    calls: list[dict] = []
    real_call = ServiceRegistry.async_call

    async def recorded_call(self, domain, service, service_data=None, blocking=False, context=None,
                            target=None, return_response=False):
        flags = {"blocking": blocking, "return_response": return_response}
        token = _CALL_FLAGS.set(flags)
        try:
            return await real_call(self, domain, service, service_data, blocking, context, target, return_response)
        except ServiceNotFound:
            calls.append({"domain": domain, "service": service, "service_data": dict(service_data or {}),
                          **flags, "not_found": True})
            raise
        finally:
            _CALL_FLAGS.reset(token)

    @callback
    def _record(event) -> None:
        calls.append({**event.data, **(_CALL_FLAGS.get() or {})})

    hass.bus.async_listen(EVENT_CALL_SERVICE, _record)
    with patch.object(ServiceRegistry, "async_call", recorded_call):  # Core cannot: it records no call's blocking or return_response, nor a call to a missing service
        yield calls


@pytest.fixture
def esphome_entries(hass):
    """Esphome config entries at the point the tool enumerates them.

    The entries are real entry objects kept out of hass: a LOADED esphome entry added to hass
    would be unloaded at teardown, and the real integration cannot load without a device. Only
    the enumeration is faked: the entity registry rows stay real, because registry-based
    scoping is the security-critical half and must not be mocked.
    """
    entries: list = []
    real_async_entries = hass.config_entries.async_entries
    real_async_get_entry = hass.config_entries.async_get_entry

    def _async_entries(domain=None, **kwargs):
        if domain == "esphome":
            return list(entries)
        return real_async_entries(domain, **kwargs)

    def _async_get_entry(entry_id):
        # Must agree with _async_entries: code reaching an entry by id (via an
        # entity's config_entry_id) has to see the same object as code that
        # enumerates the domain, or scoping and dispatch disagree.
        for entry in entries:
            if entry.entry_id == entry_id:
                return entry
        return real_async_get_entry(entry_id)

    with (
        patch.object(hass.config_entries, "async_entries", _async_entries),  # Core cannot: load esphome with no device
        patch.object(hass.config_entries, "async_get_entry", _async_get_entry),  # Core cannot: load esphome with no device
    ):
        yield entries


@pytest.fixture
def esphome_dir(hass, tmp_path):
    """A realistic config/esphome directory, including the excluded entries."""
    from tests.runtime_fixtures import DEVICE_YAML, SECRETS_YAML

    root = tmp_path / "esphome"
    root.mkdir()
    (root / "rf-blaster1.yaml").write_text(DEVICE_YAML)
    (root / "secrets.yaml").write_text(SECRETS_YAML)
    (root / ".device-builder.json").write_text("{}")
    archive = root / "archive"
    archive.mkdir()
    (archive / "old-device.yaml").write_text("esphome:\n  name: old\n")
    return root


@pytest.fixture
async def home(hass):
    """A started Core with one entity exposed to Assist and one kept from it."""
    from homeassistant.setup import async_setup_component

    from tests.runtime_fixtures import EXPOSURE_HIDDEN, EXPOSURE_SHOWN, expose_to_assist

    assert await async_setup_component(hass, "homeassistant", {})
    for entity_id in (EXPOSURE_SHOWN, EXPOSURE_HIDDEN):
        hass.states.async_set(entity_id, "on", {"brightness": 10, "friendly_name": entity_id})
    expose_to_assist(hass, EXPOSURE_SHOWN, EXPOSURE_HIDDEN)
    return hass


@pytest.fixture
def related(home):
    """Two registered lights in one area and an exposed automation that targets both."""
    import os

    import yaml
    from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import entity_registry as er

    from tests.runtime_fixtures import expose_to_assist

    registry = er.async_get(home)
    area = ar.async_get(home).async_create("Kitchen")
    lights = []
    for object_id in ("counter", "pantry"):
        entry = registry.async_get_or_create("light", "test", object_id, suggested_object_id=object_id)
        registry.async_update_entity(entry.entity_id, area_id=area.id)
        home.states.async_set(entry.entity_id, "on")
        lights.append(entry.entity_id)
    shown, hidden = lights
    automation = registry.async_get_or_create("automation", "test", "auto1", suggested_object_id="evening")
    home.states.async_set(automation.entity_id, "on")
    expose_to_assist(home, shown, hidden)
    async_expose_entity(home, "conversation", automation.entity_id, True)
    with open(os.path.join(home.config.config_dir, "automations.yaml"), "w", encoding="utf-8") as handle:
        yaml.safe_dump([{
            "id": "auto1", "alias": "Evening",
            "trigger": [{"platform": "state", "entity_id": shown}],
            "action": [{"service": "light.turn_on", "target": {"entity_id": [shown, hidden]}}],
        }], handle)
    return area, automation.entity_id, shown, hidden


@pytest.fixture
def decision_wire(aioclient_mock):
    """Answer the decision provider below `_request`, so its guard and parsing are real."""
    from tests.runtime_fixtures import DecisionWire

    return DecisionWire(aioclient_mock)


@pytest.fixture
def mock_store_data():
    return {
        "version": 1,
        "access_keys": [],
        "archived_access_keys": [],
        "settings": {},
    }


@pytest.fixture
def mock_store(mock_store_data):
    store = AsyncMock()
    store.async_load = AsyncMock(return_value=mock_store_data)
    store.async_save = AsyncMock()
    return store


@pytest.fixture
async def access_key_store(hass, mock_store):
    from custom_components.phoenix_mcp.access_key_store import AccessKeyStore

    with patch(
        "custom_components.phoenix_mcp.access_key_store._PhoenixStore",
        return_value=mock_store,
    ):
        instance = await AccessKeyStore.async_create(hass)
    return instance


@pytest.fixture(params=['openai', 'reasoning', 'anthropic', 'text_blocks'])
def provider_context_history(request):
    """Completed tool-exchange history in each provider's wire format.

    Built through the real adapters for openai, reasoning, anthropic and text_blocks.
    """
    import json
    from custom_components.phoenix_mcp.llm.provider_claude import ClaudeProvider
    from custom_components.phoenix_mcp.llm.provider_openai import OpenAICompatProvider
    from custom_components.phoenix_mcp.llm.accounts import ProviderConfig

    style = request.param
    history = [{'role': 'user', 'content': 'List the available lights; do not change anything.'}]
    if style == 'text_blocks':
        history.append({'role': 'assistant', 'content': [{'type': 'text', 'text': 'I can list lights.'}]})
        return history
    provider = (ClaudeProvider(ProviderConfig('claude', 'test', '')) if style == 'anthropic'
                else OpenAICompatProvider(ProviderConfig('chatgpt', 'test', '')))
    calls = [('call_a', 'list_entities', {'domain': 'light'}), ('call_b', 'get_datetime', {})]
    if style == 'anthropic':
        assistant = {'role': 'assistant', 'content': [{'type': 'text', 'text': 'Checking the available information.'},
            *[{'type': 'tool_use', 'id': ident, 'name': name, 'input': args} for ident, name, args in calls]]}
    else:
        assistant = {'role': 'assistant', 'content': '', 'tool_calls': [
            {'id': ident, 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}
            for ident, name, args in calls]}
        if style == 'reasoning': assistant['reasoning_content'] = 'Only inspect state; do not change devices.'
    provider.append_assistant(history, assistant)
    provider.append_tool_results(history, [
        {'tool_use_id': ident, 'tool_name': name, 'result_text': '{"status":"ok"}', 'is_error': False}
        for ident, name, _ in calls])
    provider.append_assistant(history, {'role': 'assistant', 'content': (
        [{'type': 'text', 'text': 'The read-only checks are complete.'}] if style == 'anthropic'
        else 'The read-only checks are complete.')})
    return history


@pytest.fixture
def phoenix_ai_task_platform(hass, enable_custom_integrations):
    """Return (platform, entry) wired to HA's real AI Task component."""
    import logging
    from datetime import timedelta

    from homeassistant.components.ai_task.const import DATA_COMPONENT
    from homeassistant.helpers.entity_component import EntityComponent
    from homeassistant.helpers.entity_platform import EntityPlatform
    from pytest_homeassistant.common import MockConfigEntry

    domain = "phoenix_mcp"
    entry = MockConfigEntry(domain=domain)
    entry.add_to_hass(hass)
    hass.data[DATA_COMPONENT] = EntityComponent(logging.getLogger(__name__), "ai_task", hass)
    platform = EntityPlatform(
        hass=hass, logger=logging.getLogger(__name__), domain="ai_task",
        platform_name=domain, platform=None, scan_interval=timedelta(seconds=60),
        entity_namespace=None,
    )
    platform.config_entry = entry
    return platform, entry


