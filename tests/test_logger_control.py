"""Scoped integration logger inspection, control, and restoration contracts."""

from __future__ import annotations

import json
import inspect
import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.logger.helpers import DATA_LOGGER, LoggerDomainConfig
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.logger_control import (
    LOGGER_CONTROL_STORAGE_KEY,
    IntegrationOverride,
    LoggerCompatibilityAdapter,
    LoggerControlUnavailable,
    LoggerOverrideManager,
    async_get_logger_override_manager,
)
from custom_components.phoenix_mcp.debug_capture import DEBUG_CAPTURE_RUNTIME_KEY, DebugCapture
from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
from tests.runtime_fixtures import make_mcp_data as _make_data, prepare_mcp_hass, make_mcp_access_key as _make_access_key


async def _call(hass: HomeAssistant, args, *, tool="set_integration_log_level", access_key=None, data=None):
    access_key = access_key or _make_access_key(cap_log_read="allow", cap_log_control="allow")[0]
    data = data or _make_data(access_key)
    await prepare_mcp_hass(hass, data, components=())
    response, _method, _resource, outcome = await _dispatch_mcp(
        "tools/call", 7, {"name": tool, "arguments": args}, access_key, hass, data,
        "127.0.0.1", base_url="http://homeassistant.local",
    )
    text = response["result"]["content"][0]["text"]
    try:
        body = json.loads(text)
    except json.JSONDecodeError:
        body = text
    return body, response["result"], outcome



@pytest.fixture
async def logger(hass: HomeAssistant, hass_storage, hass_admin_user) -> LoggerDomainConfig:
    """Home Assistant's logger, set up for real, with an admin to run its commands."""
    assert await async_setup_component(hass, "logger", {})
    return hass.data[DATA_LOGGER]


async def _timed(hass: HomeAssistant, desired: IntegrationOverride) -> LoggerOverrideManager:
    """Set a 10-minute override on `demo` through the process's one manager."""
    manager = await async_get_logger_override_manager(hass)
    await manager.async_set(
        domain="demo", desired=desired, prior=manager.adapter.get_override("demo"),
        loggers=await manager.adapter.declared_loggers("demo"), owner_access_key_id="k",
        duration_minutes=10,
    )
    return manager

@pytest.mark.asyncio
async def test_capabilities_are_checked_before_arguments(hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="deny", cap_log_control="allow")[0]
    body, result, outcome = await _call(hass, {"integration": "SECRET.MARKER"}, access_key=access_key)
    assert outcome == "denied"
    assert result["isError"] is True
    assert body.startswith("Forbidden:")
    assert "MARKER" not in body


@pytest.mark.asyncio
@pytest.mark.parametrize("args", [
    {"integration": "mqtt", "level": "TRACE", "persistence": "none"},
    {"integration": "mqtt", "level": "NOTSET", "persistence": "once"},
    {"integration": "mqtt", "level": "INFO", "persistence": "once", "duration_minutes": 5},
    {"integration": "mqtt", "level": "INFO", "persistence": "none", "duration_minutes": True},
    {"integration": "mqtt", "level": "INFO", "persistence": "none", "duration_minutes": 121},
])
async def test_invalid_shapes_fail_before_logger_access(args, hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="allow", cap_log_control="allow")[0]
    data = _make_data(access_key)
    data.logger_control = MagicMock()
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains") as visible:
        _body, result, outcome = await _call(hass, args, access_key=access_key, data=data)
    assert outcome == "invalid_request"
    assert result["isError"] is True
    visible.assert_not_called()


@pytest.mark.asyncio
async def test_noop_skips_approval_when_setting_matches(hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="allow", cap_log_control="confirm")[0]
    data = _make_data(access_key)
    manager = MagicMock()
    manager.adapter.declared_loggers = AsyncMock(return_value={"homeassistant.components.mqtt"})
    manager.adapter.get_override.return_value = IntegrationOverride("WARNING", "none")
    manager.active.return_value = None
    data.logger_control = manager
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains", return_value={"mqtt"}), patch(
        "custom_components.phoenix_mcp.tools.logs.loader.async_get_integration", new=AsyncMock()
    ), patch("custom_components.phoenix_mcp.tools.logs._gate", new=AsyncMock()) as gate:
        body, _result, outcome = await _call(hass,
            {"integration": "mqtt", "level": "WARNING", "persistence": "none"},
            access_key=access_key, data=data,
        )
    assert outcome == "allowed"
    assert body["changed"] is False
    gate.assert_not_awaited()


def _same_level_manager(level: str = "DEBUG") -> MagicMock:
    manager = MagicMock()
    manager.adapter.declared_loggers = AsyncMock(return_value={"homeassistant.components.mqtt"})
    manager.adapter.get_override.return_value = IntegrationOverride(level, "permanent")
    manager.adapter.effective_levels.return_value = {"homeassistant.components.mqtt": level}
    manager.async_set = AsyncMock()
    manager.active.return_value = None
    return manager


@pytest.mark.asyncio
@pytest.mark.parametrize("capturing", [False, True])
async def test_an_unchanged_debug_level_is_a_fresh_raise_only_while_not_captured(capturing, hass: HomeAssistant):
    """After a restart a lasting DEBUG override outlives the in-memory capture.

    Asking for the same level again resumes the capture, so it is gated like any raise;
    with the capture already running it stays a no-op.
    """
    access_key = _make_access_key(cap_log_read="allow", cap_log_control="confirm")[0]
    data = _make_data(access_key)
    data.logger_control = _same_level_manager()
    await prepare_mcp_hass(hass, data, components=())
    capture = DebugCapture()
    hass.data[DEBUG_CAPTURE_RUNTIME_KEY] = capture
    if capturing:
        capture.start("mqtt", access_key.id)
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains", return_value={"mqtt"}), patch(
        "custom_components.phoenix_mcp.tools.logs.loader.async_get_integration", new=AsyncMock()
    ), patch("custom_components.phoenix_mcp.tools.logs._gate", new=AsyncMock(return_value=None)) as gate:
        body, _result, outcome = await _call(
            hass, {"integration": "mqtt", "level": "DEBUG", "persistence": "permanent"},
            access_key=access_key, data=data,
        )
    capture.stop_all()
    assert outcome == "allowed"
    if capturing:
        assert body["changed"] is False
        gate.assert_not_awaited()
    else:
        gate.assert_awaited_once()
        assert body["changed"] is False and body["capturing_debug_records"] is True


def test_the_approval_says_an_unchanged_level_resumes_the_capture():
    from custom_components.phoenix_mcp.tools.logs import _build_diff_set_integration_log_level

    same = IntegrationOverride("DEBUG", "permanent")
    diff = _build_diff_set_integration_log_level("mqtt", same, same, {"homeassistant.components.mqtt"}, None)
    assert any("captures this integration's INFO and DEBUG records again" in w for w in diff["preview"]["warnings"])
    raised = _build_diff_set_integration_log_level("mqtt", None, same, {"homeassistant.components.mqtt"}, None)
    assert not any("again" in w for w in raised["preview"]["warnings"])


@pytest.mark.asyncio
async def test_set_uses_integration_logger_set_and_returns_verbose_warnings(hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="allow", cap_log_control="allow")[0]
    data = _make_data(access_key)
    manager = MagicMock()
    manager.adapter.declared_loggers = AsyncMock(return_value={"custom_components.demo", "homeassistant.components.demo"})
    manager.adapter.get_override.side_effect = [
        None, None, IntegrationOverride("DEBUG", "none")
    ]
    manager.adapter.effective_levels.return_value = {
        "custom_components.demo": "DEBUG", "homeassistant.components.demo": "DEBUG"
    }
    manager.async_set = AsyncMock()
    manager.active.return_value = None
    data.logger_control = manager
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains", return_value={"demo"}), patch(
        "custom_components.phoenix_mcp.tools.logs.loader.async_get_integration", new=AsyncMock()
    ):
        body, _result, outcome = await _call(hass,
            {"integration": "demo", "level": "DEBUG", "persistence": "none"},
            access_key=access_key, data=data,
        )
    assert outcome == "allowed"
    assert body["affected_loggers"] == ["custom_components.demo", "homeassistant.components.demo"]
    assert len(body["warnings"]) == 3 and "Only this access key can read" in body["warnings"][2]
    manager.async_set.assert_awaited_once()


@pytest.mark.asyncio
async def test_list_reports_source_and_only_scoped_domains(hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="allow")[0]
    data = _make_data(access_key)
    manager = MagicMock()
    manager.adapter.source_status.return_value = {"status": "available"}
    manager.adapter.declared_loggers = AsyncMock(return_value={"homeassistant.components.demo"})
    manager.adapter.get_override.return_value = IntegrationOverride("WARNING", "once")
    manager.adapter.effective_levels.return_value = {"homeassistant.components.demo": "WARNING"}
    manager.active.return_value = None
    data.logger_control = manager
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains", return_value={"demo"}):
        body, _result, outcome = await _call(hass,
            {}, tool="list_integration_log_levels", access_key=access_key, data=data
        )
    assert outcome == "allowed"
    assert body["source"] == {
        "status": "available", "timed_restoration": "available"
    }
    assert [row["integration"] for row in body["integrations"]] == ["demo"]
    assert body["integrations"][0]["override"]["setting"] == {
        "level": "WARNING", "persistence": "once"
    }


async def test_private_logger_state_shape_fails_closed(hass: HomeAssistant, logger: LoggerDomainConfig):
    """A changed private shape is planted on the real logger: Core never produces one."""
    logger.settings._stored_config = {"unexpected": {}}
    adapter = LoggerCompatibilityAdapter(hass)
    assert adapter.source_status()["status"] == "degraded"
    with pytest.raises(LoggerControlUnavailable):
        adapter.get_override("mqtt")


async def test_adapter_writes_only_through_integration_aware_command(hass: HomeAssistant, logger: LoggerDomainConfig):
    adapter = LoggerCompatibilityAdapter(hass)
    await adapter.apply("demo", IntegrationOverride("WARNING", "none"))
    assert adapter.get_override("demo") == IntegrationOverride("WARNING", "none")
    assert str(logger.settings._stored_config["logs"]["demo"].type) == "integration"
    assert logging.getLogger("homeassistant.components.demo").level == logging.WARNING


async def test_timed_expiry_never_overwrites_a_superseding_change(hass: HomeAssistant, logger: LoggerDomainConfig):
    manager = await _timed(hass, IntegrationOverride("WARNING", "none"))
    superseding = IntegrationOverride("ERROR", "permanent")
    await manager.adapter.apply("demo", superseding)
    await manager.async_expire("demo")
    assert manager.adapter.get_override("demo") == superseding
    assert "demo" not in manager.records


def test_installed_logger_compatibility_surface_still_has_required_state():
    from homeassistant.components.logger.helpers import (
        LoggerSettings, LoggerSetting, get_integration_loggers,
    )
    assert {"level", "persistence", "type"} <= LoggerSetting.__annotations__.keys()
    source = inspect.getsource(LoggerSettings)
    assert '_stored_config[STORAGE_LOG_KEY]' in source
    assert "async def async_update" in source
    assert "get_integration_loggers" in inspect.getsource(get_integration_loggers)
    from homeassistant.components.logger.websocket_api import handle_integration_log_level
    schema = handle_integration_log_level._ws_schema
    if hasattr(schema, "schema"):
        schema = schema.schema
    assert {"integration", "level", "persistence"} <= set(schema)
    command_source = inspect.getsource(handle_integration_log_level.__wrapped__)
    assert "async_get_integration" in command_source
    assert "LogSettingsType.INTEGRATION" in command_source


async def test_timed_expiry_restores_exact_baseline_when_still_current(hass: HomeAssistant, logger: LoggerDomainConfig):
    prior = IntegrationOverride("ERROR", "permanent")
    await LoggerCompatibilityAdapter(hass).apply("demo", prior)
    manager = await _timed(hass, IntegrationOverride("WARNING", "none"))
    await manager.async_expire("demo")
    assert manager.adapter.get_override("demo") == prior
    assert "demo" not in manager.records


async def test_replacing_timed_override_preserves_original_baseline(hass: HomeAssistant, logger: LoggerDomainConfig):
    original = IntegrationOverride("ERROR", "permanent")
    await LoggerCompatibilityAdapter(hass).apply("demo", original)
    manager = await _timed(hass, IntegrationOverride("WARNING", "none"))
    manager = await _timed(hass, IntegrationOverride("INFO", "none"))
    assert manager.records["demo"].prior == original
    await manager.async_remove()


async def test_storage_failure_disables_timers_without_blocking_initialization(hass: HomeAssistant, logger: LoggerDomainConfig):
    manager = LoggerOverrideManager(hass)
    with patch.object(manager._store, "async_load", side_effect=OSError("disk unavailable")):
        await manager.async_initialize()
    assert manager.storage_available is False
    with pytest.raises(LoggerControlUnavailable):
        await manager.async_set(
            domain="demo", desired=IntegrationOverride("WARNING", "none"),
            prior=None, loggers={"homeassistant.components.demo"},
            owner_access_key_id="access_key", duration_minutes=5,
        )
    assert manager.adapter.get_override("demo") is None


async def test_empty_timed_override_store_is_silent(hass: HomeAssistant, hass_storage, caplog):
    hass_storage[LOGGER_CONTROL_STORAGE_KEY] = {"version": 1, "key": LOGGER_CONTROL_STORAGE_KEY,
                                                "data": {"overrides": {}}}
    await LoggerOverrideManager(hass).async_initialize()
    assert "Discarding stale Phoenix" not in caplog.text
    assert hass_storage[LOGGER_CONTROL_STORAGE_KEY]["data"] == {"overrides": {}}


async def test_active_timed_override_store_warns_before_discarding(hass: HomeAssistant, hass_storage, caplog):
    hass_storage[LOGGER_CONTROL_STORAGE_KEY] = {"version": 1, "key": LOGGER_CONTROL_STORAGE_KEY,
                                                "data": {"overrides": {"demo": {"level": "DEBUG"}}}}
    await LoggerOverrideManager(hass).async_initialize()
    assert "Discarding stale Phoenix" in caplog.text
    assert hass_storage[LOGGER_CONTROL_STORAGE_KEY]["data"] == {"overrides": {}}


@pytest.mark.asyncio
async def test_approval_execution_rejects_logger_context_race(hass: HomeAssistant):
    access_key = _make_access_key(cap_log_read="allow", cap_log_control="allow")[0]
    data = _make_data(access_key)
    manager = MagicMock()
    manager.adapter.declared_loggers = AsyncMock(side_effect=[
        {"homeassistant.components.demo"},
        {"homeassistant.components.demo", "custom_components.demo"},
    ])
    manager.adapter.get_override.return_value = None
    manager.async_set = AsyncMock()
    data.logger_control = manager
    with patch("custom_components.phoenix_mcp.tools.logs._visible_logger_domains", return_value={"demo"}), patch(
        "custom_components.phoenix_mcp.tools.logs.loader.async_get_integration", new=AsyncMock()
    ):
        body, result, outcome = await _call(hass,
            {"integration": "demo", "level": "WARNING", "persistence": "none"},
            access_key=access_key, data=data,
        )
    assert outcome == "denied"
    assert result["isError"] is True
    assert "changed after approval" in body
    manager.async_set.assert_not_awaited()


async def test_a_wipe_restores_each_override_on_the_real_logger_and_forgets_it(hass, hass_storage, hass_admin_user):
    """Nothing Phoenix owns survives a wipe, so HA's own setting must already be back."""
    assert await async_setup_component(hass, "logger", {})
    manager = await async_get_logger_override_manager(hass)
    prior = manager.adapter.get_override("demo")
    await manager.async_set(domain="demo", desired=IntegrationOverride("DEBUG", "none"), prior=prior,
                            loggers=await manager.adapter.declared_loggers("demo"), owner_access_key_id="k",
                            duration_minutes=30)
    assert manager.adapter.get_override("demo") == IntegrationOverride("DEBUG", "none")
    assert manager.active("demo") is not None

    await manager.async_restore_all()

    assert manager.adapter.get_override("demo") in (prior, IntegrationOverride("NOTSET", "none"))
    assert manager.active("demo") is None
    assert hass_storage[LOGGER_CONTROL_STORAGE_KEY]["data"] == {"overrides": {}}
