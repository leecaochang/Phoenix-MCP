"""The wide debug capture: every integration's INFO/DEBUG records, for keys an edition lets read them.

Marketplace offers no such capture: its setting is refused and never returned, and the
capture never covers more than the integrations a key raised. The handler's wide mode and
get_logs' read gate are checked here against a stand-in edition; Pro's own tests cover the
real one end to end.
"""

from __future__ import annotations

from collections import deque
import json
import logging
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import capability, edition
from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.admin.settings import PhoenixAdminSettingsView
from custom_components.phoenix_mcp.debug_capture import (
    WIDE_OWNER, async_attach_debug_capture, async_detach_debug_capture, async_set_debug_capture_all,
    async_update_debug_capture,
)
from custom_components.phoenix_mcp.edition_types import EDITION_PRO, EditionCapability, EditionSpec
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import logs
from tests.runtime_fixtures import make_admin_data, make_admin_request, prepare_admin_hass

RAISER = str(uuid.uuid4())
READER = str(uuid.uuid4())
_NAMES = ("homeassistant.components.hue", "homeassistant.components.light", "homeassistant.components.mqtt",
          "homeassistant.components.zha",
          "custom_components.phoenix_mcp", "custom_components.phoenix_mcp.tools")
_NAMESPACES = ("homeassistant.components", "custom_components")
_STAND_IN = EditionSpec(name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system"),), debug_wide_read_cap="cap_x")

marketplace_only = pytest.mark.skipif(edition.EDITION.debug_wide_read_cap is not None,
                                      reason="an edition without the wide capture")


@pytest.fixture
def capture(hass):
    handler = async_attach_debug_capture(hass)
    loggers = [logging.getLogger(name) for name in _NAMES]
    levels = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.DEBUG)
    yield handler
    for logger, level in zip(loggers, levels):
        logger.setLevel(level)
    async_detach_debug_capture(hass)


@pytest.fixture
def stand_in_edition(monkeypatch):
    """An edition whose cap_x reads the wide capture, as get_logs and effective_cap see it."""
    monkeypatch.setattr(logs, "EDITION", _STAND_IN)
    monkeypatch.setattr(capability, "EDITION_CAPABILITY_NAMES", ("cap_x",))


def _key(key_id: str = READER, *, wide: str = "deny", **caps) -> AccessKeyRecord:
    return AccessKeyRecord(id=key_id, name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}),
                           edition_caps={"cap_x": wide},
                           **{"cap_log_read": "allow", "cap_diagnostics": "allow", **caps})


async def _read(hass, key, **args):
    result, outcome, _ = await _call_tool("get_logs", {"source": "integration_debug", **args}, key, hass, MagicMock())
    return outcome, json.loads(result["content"][0]["text"]) if outcome == "allowed" else result["content"][0]["text"]


def _rows(handler, logger_name: str):
    return [row for row in handler.kept() if row[3] == logger_name]


async def test_a_raised_integration_is_kept_once_while_the_namespace_captures_too(hass, capture):
    """Propagation hands the record to the integration's logger and its namespace's: one row, both owners."""
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.hue").debug("one record")
    logging.getLogger("homeassistant.components.hue.light").info("a child logger's record")
    assert [row[6] for row in _rows(capture, "homeassistant.components.hue")] == [frozenset({RAISER, WIDE_OWNER})]
    assert [row[6] for row in _rows(capture, "homeassistant.components.hue.light")] == [frozenset({RAISER, WIDE_OWNER})]


async def test_the_wide_capture_keeps_unraised_integrations_but_never_phoenix_or_warnings(hass, capture):
    async_set_debug_capture_all(hass, True)
    assert all(capture in logging.getLogger(name).handlers for name in _NAMESPACES)
    light = logging.getLogger("homeassistant.components.light")
    light.debug("nobody raised me")
    light.warning("the system log has me")
    light.error("and me")
    logging.getLogger("custom_components.phoenix_mcp").debug("phoenix itself")
    logging.getLogger("custom_components.phoenix_mcp.tools").info("phoenix's tools")
    logging.getLogger("homeassistant.components").debug("the namespace's own record names no integration")
    assert [(row[2], row[3], row[6]) for row in capture.kept()] == [
        ("DEBUG", "homeassistant.components.light", frozenset({WIDE_OWNER}))]


async def test_turning_the_wide_capture_off_drops_what_only_it_kept_and_stops(hass, capture):
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.light").debug("wide only")
    logging.getLogger("homeassistant.components.hue").debug("raised and wide")
    async_set_debug_capture_all(hass, False)
    assert not any(capture in logging.getLogger(name).handlers for name in _NAMESPACES)
    assert [(row[3], row[6]) for row in capture.kept()] == [("homeassistant.components.hue", frozenset({RAISER}))]
    logging.getLogger("homeassistant.components.light").debug("after it ended")
    assert _rows(capture, "homeassistant.components.light") == []


async def test_lowering_a_raised_level_keeps_the_wide_captures_claim(hass, capture):
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.hue").debug("raised and wide")
    async_update_debug_capture(hass, "hue", "WARNING")
    assert [row[6] for row in capture.kept()] == [frozenset({WIDE_OWNER})]
    assert capture.retained_for(RAISER) == 0


async def test_no_owner_argument_reads_as_the_wide_owner(hass, capture):
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.light").debug("wide only")
    assert capture.newest({"light"}, None, WIDE_OWNER) == []
    assert capture.retained_for(WIDE_OWNER) == 0
    async_update_debug_capture(hass, "light", "DEBUG", WIDE_OWNER)
    assert "light" not in capture.domains


async def test_a_key_allowed_to_read_all_debug_logs_reads_them_scrubbed_and_scoped(hass, capture, stand_in_edition):
    er.async_get(hass).async_get_or_create("light", "mqtt", "bulb", suggested_object_id="bulb")
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.mqtt").debug(
        "polling 192.168.1.40 with token=s3cr3t for light.bulb and lock.vault")
    logging.getLogger("homeassistant.components.zha").debug("zha is outside this key's scope")
    outcome, body = await _read(hass, _key(wide="allow"))
    assert outcome == "allowed"
    assert [entry["integration"] for entry in body["entries"]] == ["mqtt"]
    message = body["entries"][0]["message"]
    assert "light.bulb" in message
    for secret in ("192.168.1.40", "s3cr3t", "lock.vault"):
        assert secret not in message
    # The count says nothing about integrations the key cannot see.
    assert body["source"]["retained"] == 1
    assert body["source"]["capturing_all"] is True and body["source"]["capturing_all_since"]
    assert "read all debug logs" in body["source"]["note"]
    _, searched = await _read(hass, _key(wide="allow"), search="s3cr3t")
    assert searched["entries"] == []


@pytest.mark.parametrize("key", [
    _key(wide="deny"),
    # A log read cannot wait for approval, so Confirm reads nothing.
    _key(wide="confirm"),
    # Pass-through never opens an edition capability.
    _key(wide="deny", pass_through=True),
], ids=["deny", "confirm", "pass_through"])
async def test_a_key_without_allow_never_reads_the_wide_records(hass, capture, stand_in_edition, key):
    er.async_get(hass).async_get_or_create("light", "mqtt", "bulb", suggested_object_id="bulb")
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.mqtt").debug("wide only, in this key's scope")
    outcome, body = await _read(hass, key)
    assert outcome == "allowed" and body["entries"] == [] and body["source"]["retained"] == 0
    # The same key at Allow reads it: the refusal above is the capability's.
    _, allowed = await _read(hass, _key(wide="allow", pass_through=key.pass_through))
    assert [entry["message"] for entry in allowed["entries"]] == ["wide only, in this key's scope"]
    assert "Other access keys cannot read the records of this access key's raises" in body["source"]["note"]


async def test_a_raising_key_still_reads_its_own_records_while_everything_is_captured(hass, capture, stand_in_edition):
    er.async_get(hass).async_get_or_create("light", "hue", "bulb", suggested_object_id="bulb")
    er.async_get(hass).async_get_or_create("light", "mqtt", "lamp", suggested_object_id="lamp")
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.hue").debug("my raise")
    logging.getLogger("homeassistant.components.mqtt").debug("not my raise")
    _, body = await _read(hass, _key(RAISER))
    assert [entry["message"] for entry in body["entries"]] == ["my raise"]
    _, wide = await _read(hass, _key(wide="allow"))
    assert [entry["message"] for entry in wide["entries"]] == ["not my raise", "my raise"]


async def test_the_raise_warning_names_the_wide_readers_only_while_everything_is_captured(hass, capture):
    assert "Only this access key can read" in logs._log_control_warnings("DEBUG", logs._capturing_all(hass))[2]
    async_set_debug_capture_all(hass, True)
    assert "keys allowed to read all debug logs" in logs._log_control_warnings("DEBUG", logs._capturing_all(hass))[2]


@marketplace_only
def test_the_setting_does_not_exist_without_the_capability():
    assert "debug_capture_all" not in GlobalSettings().to_dict()
    assert GlobalSettings.from_dict({"debug_capture_all": True}).debug_capture_all is False


@marketplace_only
async def test_the_admin_api_refuses_the_setting_without_the_capability(hass):
    data = make_admin_data()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    request = make_admin_request(body=json.dumps({"debug_capture_all": True}).encode())
    response = await view.patch(request)
    assert response.status == 400
    assert json.loads(response.text)["message_key"] == "adminError.unknownFields"
    data.store.async_patch_settings.assert_not_called()
    got = await view.get(make_admin_request())
    assert "debug_capture_all" not in json.loads(got.text)


@marketplace_only
async def test_marketplace_setup_never_captures_wide_and_never_reads_wide_records(hass, capture):
    """Even a stored true from another edition leaves the namespaces alone, and a wide record stays unread."""
    from custom_components.phoenix_mcp import _async_attach_diagnostics

    data = make_admin_data()
    data.store.get_settings.return_value = GlobalSettings.from_dict({"debug_capture_all": True})
    await _async_attach_diagnostics(hass, data)
    assert not capture.capturing_all
    assert not any(capture in logging.getLogger(name).handlers for name in _NAMESPACES)
    # Forced on behind the setting's back, the read gate still holds without an edition capability.
    er.async_get(hass).async_get_or_create("light", "mqtt", "bulb", suggested_object_id="bulb")
    capture.start_wide()
    logging.getLogger("homeassistant.components.mqtt").debug("wide only, in this key's scope")
    assert [row[6] for row in capture.kept()] == [frozenset({WIDE_OWNER})]
    outcome, body = await _read(hass, _key(wide="allow"))
    assert outcome == "allowed" and body["entries"] == [] and "capturing_all" not in body["source"]


async def test_a_flood_from_every_integration_never_pushes_out_a_keys_own_records(hass, capture, monkeypatch):
    """The wide capture keeps its own ring: filling it leaves the raised integration's records in place."""
    monkeypatch.setattr(capture, "records", deque(maxlen=5))
    monkeypatch.setattr(capture, "wide_records", deque(maxlen=5))
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.hue").debug("the key's record")
    for number in range(20):
        logging.getLogger("homeassistant.components.light").debug("flood %s", number)
    assert [row[4] for row in capture.newest({"hue"}, None, RAISER)] == ["the key's record"]
    assert len(capture.wide_records) == 5 and capture.retained_for(RAISER) == 1


async def test_a_record_both_keep_is_read_once_with_both_owners(hass, capture):
    async_update_debug_capture(hass, "hue", "DEBUG", RAISER)
    async_set_debug_capture_all(hass, True)
    logging.getLogger("homeassistant.components.hue").debug("both")
    assert len(capture.records) == 1 and len(capture.wide_records) == 1
    assert [row[6] for row in capture.kept()] == [frozenset({RAISER, WIDE_OWNER})]
    assert len(capture.newest({"hue"}, None, RAISER, wide=True)) == 1
