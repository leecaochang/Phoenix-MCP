"""The in-process WebSocket command dispatcher (ws_dispatch).

Covers the command allowlist, error wrapping, the HA compatibility probe and the
Lovelace helpers.
"""

from __future__ import annotations

import pytest
from homeassistant.setup import async_setup_component

import custom_components.phoenix_mcp.ws_dispatch as wd_module
from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError, WsDispatchError, async_ws_command, validate_ws_payload
from custom_components.phoenix_mcp.tools.helper import HELPER_TYPES


def test_storage_helper_domains_have_all_allowlisted_commands():
    """The helper catalog and privileged WS allowlist must move together."""
    assert set(wd_module._HELPER_DOMAINS) == HELPER_TYPES
    assert {
        f"{domain}/{operation}"
        for domain in HELPER_TYPES
        for operation in ("create", "update", "delete", "list")
    } <= wd_module.ALLOWED_WS_COMMANDS


async def test_create_input_boolean_in_process(hass, hass_admin_user):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})

    result = await async_ws_command(hass, "input_boolean/create", {"name": "Phoenix MCP Test"})
    assert result["name"] == "Phoenix MCP Test"
    assert "id" in result

    await hass.async_block_till_done()
    ids = [s.entity_id for s in hass.states.async_all() if s.entity_id.startswith("input_boolean.")]
    assert ids, "the created input_boolean should appear as an entity"


async def test_delete_input_boolean_in_process(hass, hass_admin_user):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    created = await async_ws_command(hass, "input_boolean/create", {"name": "Temp"})
    await hass.async_block_till_done()

    await async_ws_command(hass, "input_boolean/delete", {"input_boolean_id": created["id"]})
    await hass.async_block_till_done()
    # The deleted helper is gone as an entity.
    ids = [s.entity_id for s in hass.states.async_all() if s.entity_id.startswith("input_boolean.")]
    assert not ids, "the deleted input_boolean should no longer appear as an entity"


async def test_unknown_command_raises(hass):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    with pytest.raises(WsDispatchError):
        await async_ws_command(hass, "nonexistent/command", {})


async def test_command_not_on_allowlist_rejected(hass, hass_admin_user):
    # A real, registered HA command that Phoenix MCP never dispatches must still be
    # refused by the allowlist guard, before any handler lookup or execution.
    # (input_boolean/list is allowlisted for version-history capture, so a freshly
    # registered throwaway command stands in for "registered but blocked".)
    from homeassistant.components import websocket_api

    @websocket_api.websocket_command({"type": "phx_test/registered_but_blocked"})
    def _handler(hass, connection, msg):
        connection.send_result(msg["id"])

    websocket_api.async_register_command(hass, _handler)
    with pytest.raises(WsDispatchError, match="not allowed"):
        await async_ws_command(hass, "phx_test/registered_but_blocked", {})


async def test_invalid_payload_raises(hass, hass_admin_user):
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    # input_boolean/create requires a name; omitting it should fail schema validation.
    with pytest.raises(WsCommandNotDispatchedError):
        await async_ws_command(hass, "input_boolean/create", {})


async def test_handler_side_error_wrapped(hass, hass_admin_user):
    # Deleting a nonexistent item makes the handler fail; that must surface as a
    # clean WsDispatchError, not a raw HA exception.
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    with pytest.raises(WsDispatchError):
        await async_ws_command(hass, "input_boolean/delete", {"input_boolean_id": "missing"})


async def test_result_via_send_message_bytes_is_captured(hass, hass_admin_user, monkeypatch):
    # Some handlers (notably logbook/get_events) deliver their result through
    # connection.send_message with a pre-serialized JSON result message, not via
    # send_result. _CapturingConnection must capture that too, or the dispatch
    # times out.
    import json

    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components import websocket_api
    from homeassistant.components.websocket_api import messages

    @websocket_api.websocket_command({"type": "phx_test/send_message_result"})
    @websocket_api.async_response
    async def _handler(hass, connection, msg):
        payload = json.dumps(messages.result_message(msg["id"], {"ok": True})).encode()
        connection.send_message(payload)

    websocket_api.async_register_command(hass, _handler)
    monkeypatch.setattr(
        wd, "ALLOWED_WS_COMMANDS", wd.ALLOWED_WS_COMMANDS | {"phx_test/send_message_result"}
    )

    result = await wd.async_ws_command(hass, "phx_test/send_message_result", {})
    assert result == {"ok": True}


async def test_zha_reads_are_allowlisted():
    from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS

    assert "zha/device" in ALLOWED_WS_COMMANDS
    # remove_zigbee_device reads the device list back; without it a ZHA removal never confirms.
    assert "zha/devices" in ALLOWED_WS_COMMANDS
    assert "zha/network/settings" in ALLOWED_WS_COMMANDS


async def test_only_integration_aware_logger_control_is_allowlisted():
    from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS

    assert "logger/integration_log_level" in ALLOWED_WS_COMMANDS
    assert "logger/set_level" not in ALLOWED_WS_COMMANDS


async def test_search_related_is_allowlisted_and_matches_home_assistant(hass, hass_admin_user):
    """The relationship graph is a real HA command with a stable result shape."""
    from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS

    hass.states.async_set("light.kitchen", "off")
    assert await async_setup_component(hass, "automation", {
        "automation": [{
            "id": "graph-contract",
            "alias": "Graph contract",
            "trigger": [{"platform": "state", "entity_id": "light.kitchen"}],
            "action": [],
        }],
    })
    await hass.async_block_till_done()

    assert "search/related" in ALLOWED_WS_COMMANDS
    assert await async_setup_component(hass, "search", {"search": {}})

    result = await async_ws_command(
        hass,
        "search/related",
        {"item_type": "entity", "item_id": "light.kitchen"},
    )
    assert isinstance(result, dict)
    assert result["automation"] == {"automation.graph_contract"}


async def test_zha_leaky_write_commands_are_not_allowlisted():
    # zha/devices/permit enables process-wide ZHA debug logging and parks its
    # cleanup in connection.subscriptions; zha/devices/reconfigure parks a
    # dispatcher listener the same way and never calls send_result;
    # zha/topology/update never calls send_result. A synthetic capturing
    # connection can release none of that, so these must never be dispatched
    # (permit/remove go through zha services, reconfigure through
    # async_zha_reconfigure_device).
    from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS

    assert "zha/devices/permit" not in ALLOWED_WS_COMMANDS
    assert "zha/devices/reconfigure" not in ALLOWED_WS_COMMANDS
    assert "zha/topology/update" not in ALLOWED_WS_COMMANDS


async def test_zha_reconfigure_unavailable_without_zha(hass):
    # With zigpy/zha not importable, the import seam inside
    # async_zha_reconfigure_device must degrade to a clean WsDispatchError.
    from custom_components.phoenix_mcp.ws_dispatch import async_zha_reconfigure_device

    with pytest.raises(WsDispatchError, match="ZHA is not available"):
        await async_zha_reconfigure_device(hass, "00:11:22:33:44:55:66:77")


async def test_zha_reconfigure_dispatches_task_via_gateway(hass, monkeypatch):
    # With the gateway seam faked, the reconfigure starts the reinterview task
    # for a known device and raises not_found for an unknown one.
    import sys
    import types

    import custom_components.phoenix_mcp.ws_dispatch as wd

    hass.config.components.add("zha")

    class _Device:
        ieee = "eui:known"

    class _Gateway:
        def __init__(self):
            self.reinterviewed = []

        def get_device(self, ieee):
            return _Device() if str(ieee) == "eui:00:11" else None

        async def async_reinterview_device(self, ieee):
            self.reinterviewed.append(str(ieee))

    gateway = _Gateway()
    zha_helpers = types.ModuleType("homeassistant.components.zha.helpers")
    zha_helpers.get_zha_gateway = lambda hass: gateway
    zha_pkg = types.ModuleType("homeassistant.components.zha")
    zha_pkg.helpers = zha_helpers
    monkeypatch.setitem(sys.modules, "homeassistant.components.zha", zha_pkg)  # Core cannot: ZHA is not in the test venv
    monkeypatch.setitem(sys.modules, "homeassistant.components.zha.helpers", zha_helpers)  # Core cannot: ZHA is not in the test venv

    class _EUI64(str):
        @classmethod
        def convert(cls, value):
            return cls(f"eui:{value}")

    zigpy_types = types.ModuleType("zigpy.types")
    zigpy_types.EUI64 = _EUI64
    zigpy_pkg = types.ModuleType("zigpy")
    zigpy_pkg.types = zigpy_types
    monkeypatch.setitem(sys.modules, "zigpy", zigpy_pkg)
    monkeypatch.setitem(sys.modules, "zigpy.types", zigpy_types)

    await wd.async_zha_reconfigure_device(hass, "00:11")
    await hass.async_block_till_done()
    assert gateway.reinterviewed == ["eui:known"]

    with pytest.raises(WsDispatchError, match="not_found"):
        await wd.async_zha_reconfigure_device(hass, "99:99")


async def test_compat_probe_passes_on_current_ha(hass):
    from custom_components.phoenix_mcp.ws_dispatch import check_ws_dispatch_compat

    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    assert check_ws_dispatch_compat(hass) is None


async def test_compat_probe_reports_unsupported_required_param(hass, monkeypatch):
    # Drift detection: a NEW required constructor param Phoenix MCP cannot supply
    # would break every dispatch, so the probe must report it.
    import custom_components.phoenix_mcp.ws_dispatch as wd

    class _Extra:
        def __init__(self, logger, hass, send_message, user, refresh_token, remote, mystery):
            ...

        def send_result(self): ...
        def send_error(self): ...
        def async_handle_exception(self): ...

    monkeypatch.setattr(wd, "ActiveConnection", _Extra)
    reason = wd.check_ws_dispatch_compat(hass)
    assert reason is not None and "mystery" in reason


async def test_compat_probe_tolerates_added_param_we_supply(hass, monkeypatch):
    # A new param Phoenix MCP does know how to supply (like `remote`) is not flagged.
    import custom_components.phoenix_mcp.ws_dispatch as wd

    class _WithRemote:
        def __init__(self, logger, hass, send_message, user, refresh_token, remote):
            ...

        def send_result(self): ...
        def send_error(self): ...
        def async_handle_exception(self): ...

    monkeypatch.setattr(wd, "ActiveConnection", _WithRemote)
    assert wd.check_ws_dispatch_compat(hass) is None


async def test_compat_probe_reports_unsupported_required_kwonly_param(hass, monkeypatch):
    # A required KEYWORD-ONLY constructor param Phoenix MCP cannot supply fails
    # construction per call exactly like a positional one, so the probe must flag
    # it too (requiredness is not derived from positional args and __defaults__
    # alone).
    import custom_components.phoenix_mcp.ws_dispatch as wd

    class _KwOnlyRequired:
        def __init__(self, logger, hass, send_message, user, refresh_token, *, mystery_kw):
            ...

        def send_result(self): ...
        def send_error(self): ...
        def async_handle_exception(self): ...

    monkeypatch.setattr(wd, "ActiveConnection", _KwOnlyRequired)
    reason = wd.check_ws_dispatch_compat(hass)
    assert reason is not None and "mystery_kw" in reason


async def test_compat_probe_tolerates_kwonly_param_with_default_or_supplied(hass, monkeypatch):
    # A kwonly param with a default needs nothing from Phoenix MCP; a required kwonly
    # param Phoenix MCP already supplies (e.g. remote) is satisfied at construction.
    # Neither is drift.
    import custom_components.phoenix_mcp.ws_dispatch as wd

    class _KwOnlyBenign:
        def __init__(self, logger, hass, send_message, user, refresh_token, *, remote, extra=None):
            ...

        def send_result(self): ...
        def send_error(self): ...
        def async_handle_exception(self): ...

    monkeypatch.setattr(wd, "ActiveConnection", _KwOnlyBenign)
    assert wd.check_ws_dispatch_compat(hass) is None


async def test_compat_probe_never_raises_on_introspection_failure(hass, monkeypatch):
    # On Python 3.14, inspect.signature(ActiveConnection.__init__) can raise
    # NameError while evaluating a TYPE_CHECKING-only annotation. The advisory
    # probe must degrade to a string, never raise, or setup aborts.
    import custom_components.phoenix_mcp.ws_dispatch as wd

    class _BadCode:
        co_argcount = 1
        co_kwonlyargcount = 0

        @property
        def co_varnames(self):
            raise NameError("WebSocketAdapter")

    class _Init:
        __code__ = _BadCode()

    class _Pathological:
        __init__ = _Init()

        def send_result(self): ...
        def send_error(self): ...
        def async_handle_exception(self): ...

    monkeypatch.setattr(wd, "ActiveConnection", _Pathological)
    reason = wd.check_ws_dispatch_compat(hass)
    assert isinstance(reason, str)


# ---------------------------------------------------------------------------
# The probe also has to cover the CALL async_ws_command makes, not just the
# connection object it builds: the registry entry unpacking as (handler, schema)
# and the handler taking (hass, connection, msg). Neither is visible to the
# constructor/method checks above, so an arity change would report "compatible"
# at startup and then fail every dispatch at runtime.
# ---------------------------------------------------------------------------


async def test_compat_probe_reports_registry_entry_shape_change(hass, monkeypatch):
    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components.websocket_api import const as ws_const

    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    # A 3-tuple would blow up the `handler, schema = handlers[command]` unpack.
    registry = dict(hass.data[ws_const.DOMAIN])
    registry["input_boolean/create"] = (lambda h, c, m: None, None, "extra")
    monkeypatch.setitem(hass.data, ws_const.DOMAIN, registry)
    reason = wd.check_ws_dispatch_compat(hass)
    assert reason is not None and "handler, schema" in reason


async def test_compat_probe_reports_handler_arity_change(hass, monkeypatch):
    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components.websocket_api import const as ws_const

    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})

    def _four_args(hass_, connection, msg, surprise):
        ...

    registry = dict(hass.data[ws_const.DOMAIN])
    # Every allowlisted command is replaced: the probe samples the first one it
    # finds, so patching a single entry could be skipped over.
    for cmd in list(registry):
        if cmd in wd.ALLOWED_WS_COMMANDS:
            registry[cmd] = (_four_args, None)
    monkeypatch.setitem(hass.data, ws_const.DOMAIN, registry)
    reason = wd.check_ws_dispatch_compat(hass)
    assert reason is not None and "positional" in reason


async def test_compat_probe_tolerates_decorated_varargs_handler(hass, monkeypatch):
    # A handler wrapped by a decorator forwards *args and reveals nothing about the
    # real arity, so it must not be reported as drift.
    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components.websocket_api import const as ws_const

    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})

    def _wrapper(*args, **kwargs):
        ...

    registry = dict(hass.data[ws_const.DOMAIN])
    for cmd in list(registry):
        if cmd in wd.ALLOWED_WS_COMMANDS:
            registry[cmd] = (_wrapper, None)
    monkeypatch.setitem(hass.data, ws_const.DOMAIN, registry)
    assert wd.check_ws_dispatch_compat(hass) is None


async def test_compat_probe_quiet_when_nothing_registered_yet(hass):
    # websocket_api can register after Phoenix MCP sets up. Nothing to sample is
    # not drift, so the probe must stay silent rather than guess.
    import custom_components.phoenix_mcp.ws_dispatch as wd

    assert wd._handler_contract_error({}) is None


# ---------------------------------------------------------------------------
# Lovelace helpers: "not loaded" and "unknown dashboard" are different failures.
#
# They must not collapse into one None, or an unreadable lovelace looks like a
# missing dashboard and the write paths treat it as "nothing to preserve".
# ---------------------------------------------------------------------------


def test_dashboard_not_found_is_a_ws_dispatch_error():
    assert issubclass(wd_module.WsDashboardNotFoundError, WsDispatchError)


async def test_lovelace_not_loaded_raises(hass):
    # lovelace is not set up in this hass, so LOVELACE_DATA is absent.
    with pytest.raises(WsDispatchError) as exc:
        wd_module._lovelace_dashboard(hass, None)
    assert "not loaded" in str(exc.value)
    assert not isinstance(exc.value, wd_module.WsDashboardNotFoundError)


async def test_unknown_dashboard_raises_not_found(hass):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    with pytest.raises(wd_module.WsDashboardNotFoundError):
        await wd_module.async_get_lovelace_config(hass, "no-such-dashboard")


async def test_known_dashboard_with_no_stored_config_returns_none(hass):
    # Distinct from both errors: the dashboard exists but is auto-generated.
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    assert await wd_module.async_get_lovelace_config(hass, None) is None


async def test_save_to_unknown_dashboard_raises_not_found(hass):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    with pytest.raises(wd_module.WsDashboardNotFoundError):
        await wd_module.async_save_lovelace_config(hass, "no-such-dashboard", {"views": []})


async def test_lovelace_save_preserves_authority_refusal(hass, monkeypatch):
    from unittest.mock import AsyncMock, Mock
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError

    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    config = wd_module._lovelace_dashboard(hass, None)
    save = AsyncMock()
    monkeypatch.setattr(config, "async_save", save)
    refusal = AuthorityChangedError("Unauthorized.")
    monkeypatch.setattr(wd_module, "check_request_authority", Mock(side_effect=refusal))

    with pytest.raises(AuthorityChangedError) as exc:
        await wd_module.async_save_lovelace_config(hass, None, {"views": []})
    assert exc.value is refusal
    save.assert_not_awaited()


async def test_authority_lost_during_the_admin_lookup_runs_no_handler(hass, hass_admin_user, monkeypatch):
    """The last authority check sits after the admin-user await and before HA's handler."""
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError, execution_guard
    from homeassistant.components import websocket_api

    ran: list[str] = []
    revoked = False

    @websocket_api.websocket_command({"type": "phx_test/authority_gap"})
    def _handler(hass, connection, msg):
        ran.append("handler")
        connection.send_result(msg["id"])

    websocket_api.async_register_command(hass, _handler)
    monkeypatch.setattr(wd_module, "ALLOWED_WS_COMMANDS", wd_module.ALLOWED_WS_COMMANDS | {"phx_test/authority_gap"})
    real_lookup = wd_module._resolve_admin_user

    async def lookup_then_revoke(hass):
        nonlocal revoked
        user = await real_lookup(hass)
        revoked = True
        return user

    def guard():
        if revoked:
            raise AuthorityChangedError("Unauthorized.")

    monkeypatch.setattr(wd_module, "_resolve_admin_user", lookup_then_revoke)
    token = execution_guard.set(guard)
    try:
        with pytest.raises(AuthorityChangedError):
            await async_ws_command(hass, "phx_test/authority_gap", {})
    finally:
        execution_guard.reset(token)
    assert revoked and ran == []

    assert await async_ws_command(hass, "phx_test/authority_gap", {}) is None
    assert ran == ["handler"]


async def test_lovelace_save_wraps_storage_failure(hass, monkeypatch):
    from unittest.mock import AsyncMock

    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    config = wd_module._lovelace_dashboard(hass, None)
    failure = OSError("storage unavailable")
    monkeypatch.setattr(config, "async_save", AsyncMock(side_effect=failure))
    with pytest.raises(WsDispatchError, match="failed to save") as exc:
        await wd_module.async_save_lovelace_config(hass, None, {"views": []})
    assert exc.value.__cause__ is failure


@pytest.mark.parametrize("field,value", (("id", 99), ("type", "input_boolean/delete"), ("type", "input_boolean/create")))
async def test_request_control_fields_refuse_before_handler(hass, hass_admin_user, field, value):
    """Even matching request fields are not HA configuration fields."""
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {}})
    before = await async_ws_command(hass, "input_boolean/list", {})
    with pytest.raises(WsCommandNotDispatchedError, match="request fields"):
        await async_ws_command(hass, "input_boolean/create", {"name": "Must not exist", field: value})
    assert await async_ws_command(hass, "input_boolean/list", {}) == before


async def test_timeout_reports_an_unknown_outcome_because_the_handler_keeps_running(
    hass, hass_admin_user, monkeypatch
):
    """HA's async_response runs the handler as its own task; a timeout does not stop it.

    The error must therefore not read as a definite failure that invites a retry.
    """
    import asyncio

    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components import websocket_api

    release = asyncio.Event()
    effects: list[str] = []

    @websocket_api.websocket_command({"type": "phx_test/slow_write"})
    @websocket_api.async_response
    async def _handler(hass, connection, msg):
        await release.wait()
        effects.append("written")
        connection.send_result(msg["id"], {"ok": True})

    websocket_api.async_register_command(hass, _handler)
    monkeypatch.setattr(wd, "ALLOWED_WS_COMMANDS", wd.ALLOWED_WS_COMMANDS | {"phx_test/slow_write"})

    with pytest.raises(WsDispatchError, match="may still complete it") as exc_info:
        await wd.async_ws_command(hass, "phx_test/slow_write", {}, timeout=0.01)
    assert not isinstance(exc_info.value, WsCommandNotDispatchedError)
    assert isinstance(exc_info.value, wd.WsCommandTimedOutError)
    assert wd.ws_commands_unsettled()

    # A recovery record cannot be reviewed while the handler may still write:
    # a newer write admitted after review would be overwritten by this one.
    from homeassistant.helpers.storage import Store
    from custom_components.phoenix_mcp.config_recovery import (
        ConfigurationRecovery, ConfigurationRecoveryError,
    )
    recovery = ConfigurationRecovery(Store(hass, 1, "ws-unsettled-recovery"))
    rid = await recovery.begin("dashboard:test", "update", "access_key", {})
    recovery.leave(rid)
    with pytest.raises(ConfigurationRecoveryError, match="still running"):
        await recovery.reviewed(rid, "admin")

    release.set()
    await hass.async_block_till_done()
    assert effects == ["written"]
    await asyncio.sleep(0)  # the future's done callback runs on the next tick
    assert not wd.ws_commands_unsettled()


async def test_cancelled_caller_still_tracks_the_running_command(hass, hass_admin_user, monkeypatch):
    import asyncio

    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components import websocket_api

    release = asyncio.Event()

    @websocket_api.websocket_command({"type": "phx_test/slow_cancel"})
    @websocket_api.async_response
    async def _handler(hass, connection, msg):
        await release.wait()
        connection.send_error(msg["id"], "late_failure", "failed after the caller left")

    websocket_api.async_register_command(hass, _handler)
    monkeypatch.setattr(wd, "ALLOWED_WS_COMMANDS", wd.ALLOWED_WS_COMMANDS | {"phx_test/slow_cancel"})

    caller = hass.async_create_task(wd.async_ws_command(hass, "phx_test/slow_cancel", {}))
    await asyncio.sleep(0)
    await asyncio.sleep(0)
    caller.cancel()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert wd.ws_commands_unsettled()
    release.set()
    await hass.async_block_till_done()
    await asyncio.sleep(0)
    assert not wd.ws_commands_unsettled()


async def test_cancellation_after_an_error_receipt_retrieves_it(hass, hass_admin_user, monkeypatch):
    """HA's error can arrive just before the caller is cancelled; nobody reads it
    then, and asyncio would log it as a never-retrieved exception."""
    import asyncio

    import custom_components.phoenix_mcp.ws_dispatch as wd
    from homeassistant.components import websocket_api

    release = asyncio.Event()
    receipts: list[asyncio.Future] = []
    caller: asyncio.Task | None = None

    @websocket_api.websocket_command({"type": "phx_test/fail_then_cancel"})
    @websocket_api.async_response
    async def _handler(hass, connection, msg):
        receipts.append(connection.result_future)
        await release.wait()
        connection.send_error(msg["id"], "failed", "terminal failure before cancellation")
        caller.cancel()

    websocket_api.async_register_command(hass, _handler)
    monkeypatch.setattr(wd, "ALLOWED_WS_COMMANDS", wd.ALLOWED_WS_COMMANDS | {"phx_test/fail_then_cancel"})

    caller = hass.async_create_task(wd.async_ws_command(hass, "phx_test/fail_then_cancel", {}))
    await asyncio.sleep(0)
    release.set()
    with pytest.raises(asyncio.CancelledError):
        await caller
    assert receipts[0].done() and not wd.ws_commands_unsettled()
    assert not receipts[0]._log_traceback, "the error receipt was left unretrieved"


def _user(name: str, *, admin: bool = True, **fields):
    from homeassistant.auth import models as auth_models
    from homeassistant.auth.const import GROUP_ID_ADMIN
    from pytest_homeassistant.common import MockUser

    groups = [auth_models.Group(name="Administrators", policy={}, id=GROUP_ID_ADMIN)] if admin else []
    return MockUser(name=name, groups=groups, **fields)


async def test_admin_commands_run_as_an_active_human_administrator(hass):
    """An inactive or system-generated administrator listed first is passed over."""
    inactive, system, active = (
        _user("inactive", is_active=False), _user("system", system_generated=True), _user("active"))
    for user in (inactive, system, _user("plain", admin=False), active):
        user.add_to_hass(hass)
    assert await wd_module._resolve_admin_user(hass) is active
    owner = _user("owner", is_owner=True).add_to_hass(hass)
    assert await wd_module._resolve_admin_user(hass) is owner


async def test_admin_commands_refuse_without_an_active_human_administrator(hass):
    for user in (_user("inactive", is_active=False), _user("system", system_generated=True), _user("plain", admin=False)):
        user.add_to_hass(hass)
    with pytest.raises(WsDispatchError, match="No active admin"):
        await wd_module._resolve_admin_user(hass)


@pytest.mark.parametrize("options", [{}, [[]], {"a": 1}])
async def test_a_core_validator_that_raises_its_own_error_is_a_refusal(hass, hass_admin_user, options):
    """input_select refuses some options with HomeAssistantError, not vol.Invalid; nothing ran either way."""
    assert await async_setup_component(hass, "input_select", {"input_select": {}})
    with pytest.raises(WsCommandNotDispatchedError):
        await async_ws_command(hass, "input_select/create", {"name": "X", "options": options})
    with pytest.raises(WsCommandNotDispatchedError):
        validate_ws_payload(hass, "input_select/create", {"name": "X", "options": options})
