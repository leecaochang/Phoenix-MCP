"""Tests for Phoenix MCP admin views."""

from __future__ import annotations

import asyncio
import inspect
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch


import pytest
from homeassistant.const import MATCH_ALL
from homeassistant.core import HomeAssistant, callback
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.admin.settings import (
    PhoenixAdminCommandPreviewView, PhoenixAdminSettingsView, PhoenixAdminVoiceAgentPipelineView,
    PhoenixAdminVoiceAgentPreferredView, PhoenixAdminAiTaskPreferredView, PhoenixAdminWipeView, _wipe_flag,
)
from custom_components.phoenix_mcp.admin.logs import PhoenixAdminAuditView, PhoenixAdminAccessKeyAuditView
from custom_components.phoenix_mcp.admin.permissions import (
    PhoenixAdminEntityTreeView, PhoenixAdminPermissionDomainView, PhoenixAdminPermissionBulkSelectView,
    PhoenixAdminPermissionIntegrationOptionsView, PhoenixAdminPermissionsView, _build_entity_tree,
    _build_resolution_path, _bulk_permission_selection,
)
from custom_components.phoenix_mcp.admin.access_keys import (
    PhoenixAdminAccessKeyStatsView, PhoenixAdminAccessKeysView, PhoenixAdminAccessKeyView,
)
from custom_components.phoenix_mcp.admin.registry import ALL_ADMIN_VIEWS
from custom_components.phoenix_mcp.durable_storage import DurableStorageError
from custom_components.phoenix_mcp.const import (
    DOMAIN, MAX_CONFIRM_INLINE_WAIT_SECONDS, MIN_CONFIRM_INLINE_WAIT_SECONDS,
)
from custom_components.phoenix_mcp.provider_constants import (
    AGENT_CHAT_MAX_ITERATIONS_MAX, AGENT_CHAT_MAX_ITERATIONS_MIN, AGENT_CHAT_MEMORY_CHARS_MAX,
    AGENT_CHAT_MEMORY_CHARS_MIN,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rules import GlobalRules
from custom_components.phoenix_mcp.access_key_store import (
    KEEP_HINT,
    GlobalSettings,
    PermissionNode,
    AccessKeyRecord,
)
from tests.runtime_fixtures import patch_readers, make_active_access_key as _make_active_access_key, make_admin_data as _make_data, prepare_admin_hass, make_admin_request as _make_admin_request


def _add_phoenix_entry(hass: HomeAssistant) -> MockConfigEntry:
    """Phoenix's own config entry on the real hass, as the Assist and AI Task routes look it up."""
    entry = MockConfigEntry(domain=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    return entry


def _phoenix_events(hass: HomeAssistant) -> list[tuple[str, dict]]:
    """Phoenix's events on the real bus from now on, as (type, data)."""
    fired: list[tuple[str, dict]] = []

    @callback
    def _record(event) -> None:
        if event.event_type.startswith(DOMAIN):
            fired.append((event.event_type, dict(event.data)))

    hass.bus.async_listen(MATCH_ALL, _record)
    return fired


@pytest.mark.asyncio
async def test_unauthenticated_rejected_from_access_keys_list(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    request = _make_admin_request(authenticated=False)
    resp = await view.get(request)

    assert resp.status == 401
    body = json.loads(resp.text)
    assert body["error"] == "unauthorized"


@pytest.mark.asyncio
async def test_non_admin_rejected_from_access_keys_list(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    request = _make_admin_request(is_admin=False)
    resp = await view.get(request)

    assert resp.status == 403
    body = json.loads(resp.text)
    assert body["error"] == "forbidden"


@pytest.mark.asyncio
async def test_admin_can_list_access_keys(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    request = _make_admin_request()
    resp = await view.get(request)

    assert resp.status == 200
    body = json.loads(resp.text)
    assert len(body) == 1
    assert body[0]["id"] == access_key.id
    assert "access_key_hash" not in body[0]
    assert "access_key" not in body[0]


@pytest.mark.asyncio
async def test_create_access_key_returns_raw_access_key_once(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    access_key = _make_active_access_key()
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(access_key, "phx_rawaccesskey123"))

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "my-access-key"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.post(request)

    assert resp.status == 201
    result = json.loads(resp.text)
    assert result["access_key"] == "phx_rawaccesskey123"
    assert result["id"] == access_key.id


@pytest.mark.asyncio
async def test_create_access_key_naive_expires_at_normalized_to_aware(hass):
    """A timezone-less expires_at must never be persisted naive.

    A naive datetime poisons the stored record: every later comparison against
    aware UTC raises TypeError, and the startup expiry sweep runs during
    async_setup_entry, so one bad record aborts the whole integration.
    """
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    access_key = _make_active_access_key()
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(access_key, "phx_rawaccesskey123"))

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "my-access-key", "expires_at": "2030-01-01T12:00:00"}).encode()
    resp = await view.post(_make_admin_request(body=body))

    assert resp.status == 201
    stored = data.store.async_create_access_key.call_args.kwargs["expires_at"]
    assert stored is not None
    assert stored.tzinfo is not None

    # An offset-aware value is normalized to UTC, preserving the instant.
    data.store.async_create_access_key.reset_mock()
    body = json.dumps({"name": "my-access-key", "expires_at": "2030-01-01T12:00:00+02:00"}).encode()
    resp = await view.post(_make_admin_request(body=body))
    assert resp.status == 201
    stored = data.store.async_create_access_key.call_args.kwargs["expires_at"]
    assert stored.isoformat() == "2030-01-01T10:00:00+00:00"


@pytest.mark.asyncio
async def test_create_access_key_refuses_an_expiry_that_has_passed(hass):
    """A key that is already expired would be archived on first use."""
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock()
    view = PhoenixAdminAccessKeysView()
    view.hass = hass
    body = json.dumps({"name": "my-access-key", "expires_at": "2020-01-01T00:00:00+00:00"}).encode()
    resp = await view.post(_make_admin_request(body=body))
    assert resp.status == 400
    assert json.loads(resp.text)["message_key"] == "adminError.expiresInPast"
    data.store.async_create_access_key.assert_not_called()


@pytest.mark.asyncio
async def test_create_access_key_non_string_expires_at_rejected(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock()

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    for garbage in (12345, ["2030-01-01T12:00:00Z"], {"at": "2030"}, None):
        body = json.dumps({"name": "my-access-key", "expires_at": garbage}).encode()
        resp = await view.post(_make_admin_request(body=body))
        assert resp.status == 400
        assert json.loads(resp.text)["error"] == "invalid_request"
    data.store.async_create_access_key.assert_not_called()


@pytest.mark.asyncio
async def test_create_access_key_refuses_a_field_it_does_not_read(hass):
    """A misspelt setting answers 400 instead of creating a key without it."""
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(_make_active_access_key(), "phx_raw"))
    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "my-access-key", "rate_limit": 100, "persona": "home_admin"}).encode()
    resp = await view.post(_make_admin_request(body=body))

    assert resp.status == 400
    parsed = json.loads(resp.text)
    assert parsed["message_key"] == "adminError.unknownFields"
    assert parsed["message_params"] == {"fields": "persona, rate_limit"}
    data.store.async_create_access_key.assert_not_awaited()


@pytest.mark.asyncio
async def test_create_access_key_invalid_name_rejected(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "bad name!"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.post(request)

    assert resp.status == 400
    body_parsed = json.loads(resp.text)
    assert body_parsed["error"] == "invalid_request"


@pytest.mark.asyncio
async def test_create_access_key_slug_collision_rejected(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = True

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "my-access-key"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.post(request)

    assert resp.status == 409


@pytest.mark.asyncio
async def test_create_pass_through_requires_confirmation(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = False

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "pt-access-key", "pass_through": True}).encode()
    request = _make_admin_request(body=body)
    resp = await view.post(request)

    assert resp.status == 400
    body_parsed = json.loads(resp.text)
    assert "confirm_pass_through" in body_parsed["message"]


@pytest.mark.asyncio
async def test_create_pass_through_with_confirmation_succeeds(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    access_key = _make_active_access_key(pass_through=True)
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(access_key, "phx_rawaccesskey"))

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    body = json.dumps({"name": "pt-access-key", "pass_through": True, "confirm_pass_through": True}).encode()
    request = _make_admin_request(body=body)
    resp = await view.post(request)

    assert resp.status == 201


@pytest.mark.asyncio
async def test_create_non_boolean_pass_through_rejected(hass):
    # bool("false") is True: a string must not enable pass-through. Require a
    # real JSON boolean, and require confirm_pass_through to be exactly true.
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock()

    view = PhoenixAdminAccessKeysView()
    view.hass = hass

    for body_dict in (
        {"name": "pt", "pass_through": "false"},
        {"name": "pt", "pass_through": "true", "confirm_pass_through": True},
        {"name": "pt", "pass_through": 1, "confirm_pass_through": True},
        {"name": "pt", "pass_through": True, "confirm_pass_through": "true"},
        {"name": "pt", "pass_through": True, "use_assist_exposure": "yes"},
    ):
        resp = await view.post(_make_admin_request(body=json.dumps(body_dict).encode()))
        assert resp.status == 400, body_dict
    data.store.async_create_access_key.assert_not_called()


@pytest.mark.asyncio
async def test_patch_non_boolean_pass_through_rejected(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    for body_dict in (
        {"pass_through": "false"},
        {"pass_through": "true", "confirm_pass_through": True},
        {"use_assist_exposure": "true"},
    ):
        request = _make_admin_request(body=json.dumps(body_dict).encode())
        resp = await view.patch(request, access_key_id=access_key.id)
        assert resp.status == 400, body_dict
    data.store.async_patch_access_key.assert_not_called()


@pytest.mark.asyncio
async def test_patch_access_key_rename_succeeds(hass):
    access_key = _make_active_access_key(name="old-name")
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.name_slug_exists.return_value = False
    renamed = _make_active_access_key(name="new-name")
    renamed.id = access_key.id
    data.store.async_patch_access_key = AsyncMock(return_value=renamed)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"name": "new-name"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 200
    data.store.async_patch_access_key.assert_awaited_once()
    assert data.store.async_patch_access_key.call_args.kwargs.get("name") == "new-name"


@pytest.mark.asyncio
async def test_patch_access_key_rename_clash_rejected(hass):
    access_key = _make_active_access_key(name="old-name")
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.name_slug_exists.return_value = True  # another access key already uses it
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"name": "taken-name"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 400


@pytest.mark.asyncio
async def test_patch_access_key_rename_invalid_name_rejected(hass):
    access_key = _make_active_access_key(name="old-name")
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.name_slug_exists.return_value = False
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"name": "no"}).encode()  # too short for ACCESS_KEY_NAME_REGEX
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 400


@pytest.mark.asyncio
@pytest.mark.parametrize("name,status", [("abc\n", 400), ("abc", 201)])
async def test_create_access_key_name_must_match_whole_pattern(hass, name, status):
    """A create name with a trailing newline is refused; the same name without it is accepted."""
    data = _make_data()
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(_make_active_access_key(), "phx_raw"))
    view = PhoenixAdminAccessKeysView()
    view.hass = prepare_admin_hass(hass, data)

    resp = await view.post(_make_admin_request(body=json.dumps({"name": name}).encode()))

    assert resp.status == status, resp.text
    if status == 400:
        body = json.loads(resp.text)
        assert body["message_key"] == "adminError.accessKeyNameLengthPattern"
        assert body["message_params"] == {"min": 3, "max": 32}
        data.store.async_create_access_key.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("name,status", [("new-name\n", 400), ("new-name", 200)])
async def test_patch_access_key_rename_must_match_whole_pattern(hass, name, status):
    """A rename with a trailing newline is refused; the same name without it is accepted."""
    access_key = _make_active_access_key(name="old-name")
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.name_slug_exists.return_value = False
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)

    resp = await view.patch(_make_admin_request(body=json.dumps({"name": name}).encode()), access_key_id=access_key.id)

    assert resp.status == status, resp.text
    if status == 400:
        data.store.async_patch_access_key.assert_not_called()


@pytest.mark.asyncio
async def test_create_access_key_without_rate_fields_takes_the_shared_defaults(hass):
    """A create that names no rate limits stores the shared default request and burst limits."""
    from custom_components.phoenix_mcp.admin import access_keys

    data = _make_data()
    data.store.name_slug_exists.return_value = False
    data.store.async_create_access_key = AsyncMock(return_value=(_make_active_access_key(), "phx_raw"))
    view = PhoenixAdminAccessKeysView()
    view.hass = prepare_admin_hass(hass, data)

    # Values unlike any literal, so the limits provably come from the defaults.
    with patch.object(access_keys, "DEFAULT_RATE_LIMIT_REQUESTS", 41), \
            patch.object(access_keys, "DEFAULT_RATE_LIMIT_BURST", 7):
        resp = await view.post(_make_admin_request(body=json.dumps({"name": "my-access-key"}).encode()))

    assert resp.status == 201, resp.text
    kwargs = data.store.async_create_access_key.call_args.kwargs
    assert (kwargs["rate_limit_requests"], kwargs["rate_limit_burst"]) == (41, 7)


@pytest.mark.parametrize("node_type,node_id", [("domains", "light\n"), ("entities", "light.kitchen\n")])
def test_node_id_with_a_trailing_newline_is_refused(node_type, node_id):
    """A domain or entity ID followed by a newline fails the format check; without it, it passes."""
    from custom_components.phoenix_mcp.admin.common import _validate_node_id

    refused = _validate_node_id(node_type, node_id, "rid")
    assert refused is not None and refused.status == 400
    expected = "adminError.badDomain" if node_type == "domains" else "adminError.badEntityId"
    assert json.loads(refused.text)["message_key"] == expected
    assert _validate_node_id(node_type, node_id.rstrip("\n"), "rid") is None


@pytest.mark.asyncio
async def test_patch_access_key_rejects_expires_at_field(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"expires_at": "2030-01-01T00:00:00Z"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 400


@pytest.mark.asyncio
async def test_patch_access_key_pass_through_requires_confirm(hass):
    access_key = _make_active_access_key(pass_through=False)
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"pass_through": True}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 400
    body_parsed = json.loads(resp.text)
    assert "confirm_pass_through" in body_parsed["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"pass_through": True, "confirm_pass_through": True},
    {"announce_all_tools": True},
    {"persona": "home_companion", "announce_all_tools": True},
])
async def test_patch_refuses_what_a_home_companion_key_never_uses(hass, body):
    """The store would turn these off and report success; the route says no instead."""
    access_key = _make_active_access_key()
    if "persona" not in body:
        access_key.persona = "home_companion"
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)

    resp = await view.patch(_make_admin_request(body=json.dumps(body).encode()), access_key_id=access_key.id)

    assert resp.status == 400
    assert json.loads(resp.text)["message_key"] == "adminError.companionSettingRefused"
    data.store.async_patch_access_key.assert_not_awaited()


@pytest.mark.asyncio
async def test_choosing_home_companion_alone_is_accepted(hass):
    access_key = _make_active_access_key(pass_through=True)
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.patch(_make_admin_request(body=b'{"persona": "home_companion"}'), access_key_id=access_key.id)
    assert resp.status == 200


@pytest.mark.asyncio
async def test_patch_access_key_pass_through_already_enabled_no_confirm_needed(hass):
    access_key = _make_active_access_key(pass_through=True)
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"pass_through": True}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id)

    assert resp.status == 200
    # Assert the actual patch payload, not just the status: re-affirming pass_through
    # on an already-enabled access key must patch exactly {"pass_through": True} and must
    # NOT smuggle in a confirm_pass_through escape hatch or any other field.
    data.store.async_patch_access_key.assert_awaited_once()
    assert data.store.async_patch_access_key.await_args.args[0] == access_key.id
    assert data.store.async_patch_access_key.await_args.kwargs == {"pass_through": True}


@pytest.mark.asyncio
async def test_patch_access_key_announce_all_tools_accepted(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"announce_all_tools": True}).encode()
    resp = await view.patch(_make_admin_request(body=body), access_key_id=access_key.id)

    assert resp.status == 200
    assert data.store.async_patch_access_key.call_args.kwargs["announce_all_tools"] is True


@pytest.mark.asyncio
async def test_patch_access_key_announce_all_tools_rejects_non_bool(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"announce_all_tools": "yes"}).encode()
    resp = await view.patch(_make_admin_request(body=body), access_key_id=access_key.id)

    assert resp.status == 400


@pytest.mark.asyncio
async def test_patch_access_key_inline_wait_accepted(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    # In-range durations and 0 (disable, the unattended-agent mode) all pass.
    for good in (30, 60, 180, 0):
        body = json.dumps({"confirm_inline_wait_seconds": good}).encode()
        resp = await view.patch(_make_admin_request(body=body), access_key_id=access_key.id)
        assert resp.status == 200, good
        assert data.store.async_patch_access_key.call_args.kwargs["confirm_inline_wait_seconds"] == good


@pytest.mark.asyncio
async def test_patch_access_key_inline_wait_rejects_out_of_range(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    # Below the floor (but nonzero), above the ceiling, non-int, and bool all fail.
    for bad in (29, 181, -1, "60", True):
        body = json.dumps({"confirm_inline_wait_seconds": bad}).encode()
        resp = await view.patch(_make_admin_request(body=body), access_key_id=access_key.id)
        assert resp.status == 400, bad


@pytest.mark.asyncio
async def test_patch_uses_async_lock(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    lock_acquired = []
    original_acquire = data.store.async_lock.acquire

    async def tracking_acquire():
        lock_acquired.append(True)
        return await original_acquire()

    data.store.async_lock.acquire = tracking_acquire

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"cap_restart": "allow"}).encode()
    request = _make_admin_request(body=body)
    await view.patch(request, access_key_id=access_key.id)

    assert len(lock_acquired) == 1


@pytest.mark.asyncio
async def test_delete_access_key_fires_revoked_event(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    hass = prepare_admin_hass(hass, data)
    fired = _phoenix_events(hass)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    request = _make_admin_request()
    resp = await view.delete(request, access_key_id=access_key.id)
    await hass.async_block_till_done()

    assert resp.status == 204
    assert len(fired) == 1
    event_type, payload = fired[0]
    assert event_type == "phoenix_mcp_access_key_revoked"
    assert payload["access_key_id"] == access_key.id
    assert payload["revoked_by"] == "admin-user-id"


@pytest.mark.asyncio
async def test_delete_access_key_cancels_pending_approvals(hass):
    """Revoking an access key cancels its queued approvals, dismisses their
    notifications, and fires phoenix_mcp_approval_resolved; other access keys' approvals
    and mid-execution approvals are untouched."""
    from homeassistant.util.dt import utcnow as _utcnow

    access_key = _make_active_access_key()
    data = _make_data([access_key])
    now_iso = _utcnow().isoformat()

    def _entry(appr_id: str, access_key_id: str) -> dict:
        return {
            "id": appr_id, "access_key_id": access_key_id, "access_key_name": "t",
            "tool_name": "restart_ha", "cap_name": "cap_restart",
            "args": {}, "diff": {}, "status": "pending",
            "created_at": now_iso, "expires_at": now_iso, "request_id": "r",
        }

    pending = [
        _entry("appr_mine", access_key.id),
        _entry("appr_other", "other-access-key"),
        _entry("appr_running", access_key.id),
    ]
    data.store.get_pending_approvals.return_value = pending
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    data.approvals_in_progress.add("appr_running")
    hass = prepare_admin_hass(hass, data)
    fired = _phoenix_events(hass)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.access_key_revoke.dismiss_approval_notification"
    ) as dismiss:
        resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)
    await hass.async_block_till_done()

    assert resp.status == 204
    by_id = {e["id"]: e for e in pending}
    assert by_id["appr_mine"]["status"] == "cancelled"
    assert by_id["appr_mine"]["closure_reason"] == "access_key_revoked"
    assert by_id["appr_other"]["status"] == "pending"
    assert by_id["appr_running"]["status"] == "pending"
    dismiss.assert_called_once_with(hass, "appr_mine")
    resolved = [payload for event_type, payload in fired if event_type == "phoenix_mcp_approval_resolved"]
    assert [p["approval_id"] for p in resolved] == ["appr_mine"]
    assert resolved[0]["closure_reason"] == "access_key_revoked"
    rows = [c.kwargs for c in data.audit.record.call_args_list if c.kwargs.get("method") == "approval/cancelled"]
    assert [(r["method"], r["request_id"], r["payload"]) for r in rows] == [
        ("approval/cancelled", "r", {"approval_id": "appr_mine", "reason": "access_key_revoked"})]


@pytest.mark.asyncio
async def test_delete_access_key_destroys_rate_limiter_state(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    request = _make_admin_request()
    await view.delete(request, access_key_id=access_key.id)

    data.rate_limiter.destroy.assert_called_once_with(access_key.id)


@pytest.mark.asyncio
async def test_delete_access_key_cleans_access_key_counters(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    data.access_key_counters[access_key.id] = {"request_count": 10, "denied_count": 1, "rate_limit_hits": 0}
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    request = _make_admin_request()
    await view.delete(request, access_key_id=access_key.id)

    assert access_key.id not in data.access_key_counters


@pytest.mark.asyncio
async def test_delete_access_key_cancels_its_expiry_timer(hass):
    """A revoked key's expiry timer is cancelled and dropped; another key's stays armed."""
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    cancel_mine, cancel_other = MagicMock(), MagicMock()
    data.expiry_timers.update({access_key.id: cancel_mine, "other-access-key": cancel_other})
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)

    assert resp.status == 204
    cancel_mine.assert_called_once_with()
    cancel_other.assert_not_called()
    assert set(data.expiry_timers) == {"other-access-key"}


@pytest.mark.asyncio
async def test_delete_nonexistent_access_key_returns_404(hass):
    data = _make_data()
    data.store.get_access_key_by_id = MagicMock(return_value=None)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    request = _make_admin_request()
    resp = await view.delete(request, access_key_id="nonexistent-id")

    assert resp.status == 404


@pytest.mark.asyncio
async def test_permission_domain_patch_valid_state(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_permission_node = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminPermissionDomainView()
    view.hass = hass

    body = json.dumps({"state": "GREEN"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id, node_id="light")

    assert resp.status == 200
    data.store.async_patch_permission_node.assert_called_once_with(
        access_key.id, "domains", "light", "GREEN", KEEP_HINT
    )


@pytest.mark.asyncio
async def test_permission_patch_invalid_state_rejected(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminPermissionDomainView()
    view.hass = hass

    body = json.dumps({"state": "PURPLE"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id, node_id="light")

    assert resp.status == 400


@pytest.mark.asyncio
@pytest.mark.parametrize(("section", "node", "key"), [
    ("domains", "light", "adminError.permissionStateInvalidDomain"),
    ("devices", "0123456789abcdef0123456789abcdef", "adminError.permissionStateInvalidDevice"),
    ("entities", "light.kitchen", "adminError.permissionStateInvalidEntity"),
])
async def test_permission_tree_put_invalid_state_key_names_the_node_type(hass, section, node, key):
    """An invalid node state answers a message key per node type, with no node-type word in the params."""
    from custom_components.phoenix_mcp.access_key_store import VALID_NODE_STATES

    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_set_permissions = AsyncMock(return_value=access_key)
    view = PhoenixAdminPermissionsView()
    view.hass = prepare_admin_hass(hass, data)

    body = json.dumps({section: {node: {"state": "PURPLE"}}}).encode()
    resp = await view.put(_make_admin_request(body=body), access_key_id=access_key.id)

    assert resp.status == 400
    payload = json.loads(resp.text)
    assert payload["message_key"] == key
    assert payload["message_params"] == {
        "state": "PURPLE", "node": node, "states": ", ".join(sorted(VALID_NODE_STATES)),
    }
    data.store.async_set_permissions.assert_not_called()


@pytest.mark.asyncio
async def test_permission_patch_grey_removes_node(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_permission_node = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminPermissionDomainView()
    view.hass = hass

    body = json.dumps({"state": "GREY"}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request, access_key_id=access_key.id, node_id="light")

    assert resp.status == 200
    data.store.async_patch_permission_node.assert_called_once_with(
        access_key.id, "domains", "light", "GREY", KEEP_HINT
    )


@pytest.mark.asyncio
async def test_permission_patch_with_hint(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_permission_node = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminPermissionDomainView()
    view.hass = hass

    body = json.dumps({"state": "YELLOW", "hint": "Living room lights only"}).encode()
    request = _make_admin_request(body=body)
    await view.patch(request, access_key_id=access_key.id, node_id="light")

    data.store.async_patch_permission_node.assert_called_once_with(
        access_key.id, "domains", "light", "YELLOW", "Living room lights only"
    )


@pytest.mark.asyncio
async def test_integration_permission_options_use_exact_entry_and_warn_shared_device(hass):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id.return_value = access_key
    hass.data[DOMAIN] = data
    first = MockConfigEntry(domain="test_integration", title="Kitchen", entry_id="entry-a")
    second = MockConfigEntry(domain="other_integration", title="Kitchen", entry_id="entry-b")
    first.add_to_hass(hass)
    second.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=first.entry_id,
        identifiers={("test_integration", "shared")},
        name="Shared",
    )
    # HA 2026.9 stages multi-owner updates as a move because its registry model
    # became single-owner; emulate the 2025.2 composite shape directly.
    updated_device = device
    if hasattr(updated_device, "_pending_move"):
        object.__setattr__(updated_device, "_pending_move", None)
        object.__setattr__(updated_device, "_composite_subentries", {
            first.entry_id: {None}, second.entry_id: {None},
        })
    else:
        object.__setattr__(updated_device, "config_entries", {first.entry_id, second.entry_id})
        object.__setattr__(updated_device, "config_entries_subentries", {
            first.entry_id: {None}, second.entry_id: {None},
        })
    assert second.entry_id in updated_device.config_entries
    live = er.async_get(hass).async_get_or_create(
        "sensor", "test_integration", "live-a", config_entry=first
    )
    disabled = er.async_get(hass).async_get_or_create(
        "sensor", "test_integration", "disabled-a", config_entry=first,
        disabled_by=er.RegistryEntryDisabler.USER,
    )
    hass.states.async_set(live.entity_id, "1")

    view = PhoenixAdminPermissionIntegrationOptionsView()
    view.hass = hass
    response = await view.get(_make_admin_request(), access_key_id=access_key.id)

    payload = json.loads(response.text)
    option = next(item for item in payload["integrations"] if item["entry_id"] == first.entry_id)
    assert option["domain"] == "test_integration"
    assert option["title"] == "Kitchen"
    assert option["device_count"] == 1
    assert option["deviceless_entity_count"] == 1
    assert option["registry_only_deviceless_count"] == 1
    assert option["required_domain_ids"] == ["sensor"]
    assert option["shared_device_count"] == 1
    # Members are listed for the panel's filter: owned devices and live deviceless entities only.
    assert option["device_ids"] == [device.id]
    assert option["entity_ids"] == [live.entity_id]
    assert disabled.entity_id not in json.dumps(option)


@pytest.mark.asyncio
async def test_integration_bulk_selection_is_one_atomic_write_and_preserves_children(hass):
    from homeassistant.helpers import device_registry as dr, entity_registry as er

    access_key = _make_active_access_key()
    access_key.permissions.entities["light.preserved_child"] = PermissionNode(state="RED")
    data = _make_data([access_key])
    data.store.get_access_key_by_id.return_value = access_key

    async def _save(_access_key_id, permissions):
        access_key.permissions = permissions
        return access_key

    data.store.async_set_permissions = AsyncMock(side_effect=_save)
    hass.data[DOMAIN] = data
    entry = MockConfigEntry(domain="test_integration", title="Target", entry_id="entry-target")
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("test_integration", "target")},
        name="Target",
    )
    live = er.async_get(hass).async_get_or_create(
        "sensor", "test_integration", "deviceless-target", config_entry=entry
    )
    er.async_get(hass).async_get_or_create(
        "light", "test_integration", "preserved_child",
        config_entry=entry, device_id=device.id,
        suggested_object_id="preserved_child",
    )
    hass.states.async_set(live.entity_id, "1")

    view = PhoenixAdminPermissionBulkSelectView()
    view.hass = hass
    request = _make_admin_request(body=json.dumps({
        "selector_type": "integration",
        "selector_id": entry.entry_id,
        "state": "GREEN",
    }).encode())
    response = await view.post(request, access_key_id=access_key.id)

    assert response.status == 200
    data.store.async_set_permissions.assert_awaited_once()
    assert access_key.permissions.devices[device.id].state == "GREEN"
    assert access_key.permissions.entities[live.entity_id].state == "GREEN"
    assert access_key.permissions.entities["light.preserved_child"].state == "RED"
    summary = json.loads(response.text)["summary"]
    assert summary["device_count"] == 1
    assert summary["entity_count"] == 1


@pytest.mark.asyncio
async def test_area_bulk_selection_includes_child_device_inherited_area(hass):
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    entry = MockConfigEntry(domain="test_integration", entry_id="child-bulk")
    entry.add_to_hass(hass)
    area = ar.async_get(hass).async_create("Child bulk area")
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "bulk-parent")},
    )
    registry.async_update_device(parent.id, area_id=area.id)
    child = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "bulk-child")},
        parent_device_id=parent.id,
    )
    entity = er.async_get(hass).async_get_or_create(
        "light",
        entry.domain,
        "bulk-child-light",
        config_entry=entry,
        device_id=child.id,
    )
    hass.states.async_set(entity.entity_id, "on")

    selection = _bulk_permission_selection(hass, "area", area.id)

    assert selection is not None
    assert selection["entity_ids"] == [entity.entity_id]


@pytest.mark.asyncio
async def test_tree_and_resolution_path_show_child_device_parent(hass):
    from types import SimpleNamespace

    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er

    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    entry = MockConfigEntry(domain="test_integration", entry_id="child-tree")
    entry.add_to_hass(hass)
    registry = dr.async_get(hass)
    parent = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "tree-parent")},
        name="Strip",
    )
    child = registry.async_get_or_create_child(
        config_entry_id=entry.entry_id,
        identifiers={(entry.domain, "tree-child")},
        name="Outlet",
        parent_device_id=parent.id,
    )
    entity = er.async_get(hass).async_get_or_create(
        "switch", entry.domain, "tree-child-switch", config_entry=entry, device_id=child.id
    )
    hass.states.async_set(entity.entity_id, "on")

    tree = _build_entity_tree(hass)
    assert tree["switch"]["devices"][child.id]["parent_device_id"] == parent.id
    parent_row = tree["switch"]["devices"][parent.id]
    assert parent_row["entities"] == []
    assert parent_row["parent_device_id"] is None
    assert parent_row["name"] == "Strip"
    assert all(parent.id not in domain["devices"] for key, domain in tree.items() if key != "switch")

    access_key = SimpleNamespace(permissions=PermissionTree(
        devices={parent.id: PermissionNode(state="RED")}
    ))
    path = _build_resolution_path(entity.entity_id, access_key, hass)
    assert [step["level"] for step in path] == [
        "global", "domain:switch", "device:Strip", "device:Outlet", f"entity:{entity.entity_id}",
    ]
    assert path[2]["state"] == "RED"


@pytest.mark.asyncio
async def test_settings_patch_uses_async_lock(hass):
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(return_value=GlobalSettings())
    hass = prepare_admin_hass(hass, data)

    lock_acquired = []
    original_acquire = data.store.async_lock.acquire

    async def tracking_acquire():
        lock_acquired.append(True)
        return await original_acquire()

    data.store.async_lock.acquire = tracking_acquire

    view = PhoenixAdminSettingsView()
    view.hass = hass

    body = json.dumps({"notify_on_rate_limit": True}).encode()
    request = _make_admin_request(body=body)
    await view.patch(request)

    assert len(lock_acquired) == 1


@pytest.mark.asyncio
async def test_settings_patch_serializes_persistence_with_live_reconciliation(hass):
    data = _make_data()
    current = GlobalSettings(kill_switch=True)
    data.store.get_settings.side_effect = lambda: current

    async def patch_settings(**kwargs):
        nonlocal current
        current = GlobalSettings.from_dict({**current.to_dict(), **kwargs})
        return current

    data.store.async_patch_settings = AsyncMock(side_effect=patch_settings)
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminSettingsView()
    view.hass = hass
    first_effect_started = asyncio.Event()
    release_first_effect = asyncio.Event()
    effect_values: list[bool] = []

    async def reconcile(_hass, _data, _patchable, updated, _old_kill_switch):
        effect_values.append(updated.kill_switch)
        if len(effect_values) == 1:
            first_effect_started.set()
            await release_first_effect.wait()

    with patch(
        "custom_components.phoenix_mcp.admin.settings._apply_settings_side_effects",
        side_effect=reconcile,
    ):
        first = asyncio.create_task(view.patch(_make_admin_request(
            body=json.dumps({"kill_switch": False}).encode()
        )))
        await first_effect_started.wait()
        second = asyncio.create_task(view.patch(_make_admin_request(
            body=json.dumps({"kill_switch": True}).encode()
        )))
        await asyncio.sleep(0)

        assert data.store.async_patch_settings.await_count == 1
        release_first_effect.set()
        first_response, second_response = await asyncio.gather(first, second)

    assert first_response.status == 200
    assert second_response.status == 200
    assert effect_values == [False, True]
    assert current.kill_switch is True


@pytest.mark.asyncio
async def test_access_key_revoke_before_settings_validation_rejects_dead_reference(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    active = {access_key.id: access_key}
    current = GlobalSettings()
    data.store.get_access_key_by_id.side_effect = active.get
    data.store.get_settings.side_effect = lambda: current
    data.store.async_patch_settings = AsyncMock()
    archive_started = asyncio.Event()
    release_archive = asyncio.Event()

    async def archive(access_key_id, **_kwargs):
        archived = active.pop(access_key_id, None)
        archive_started.set()
        await release_archive.wait()
        return archived

    data.store.async_archive_access_key = AsyncMock(side_effect=archive)
    hass = prepare_admin_hass(hass, data)
    access_key_view = PhoenixAdminAccessKeyView()
    access_key_view.hass = hass
    settings_view = PhoenixAdminSettingsView()
    settings_view.hass = hass

    revoke = asyncio.create_task(access_key_view.delete(
        _make_admin_request(), access_key_id=access_key.id
    ))
    await archive_started.wait()
    bind = asyncio.create_task(settings_view.patch(_make_admin_request(
        body=json.dumps({"voice_agent_access_key_id": access_key.id}).encode()
    )))
    await asyncio.sleep(0)
    assert not bind.done()

    release_archive.set()
    revoke_response, bind_response = await asyncio.gather(revoke, bind)

    assert revoke_response.status == 204
    assert bind_response.status == 400
    data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
async def test_settings_bind_before_access_key_revoke_finishes_cleared(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    active = {access_key.id: access_key}
    current = GlobalSettings()
    data.store.get_access_key_by_id.side_effect = active.get
    data.store.get_settings.side_effect = lambda: current
    binding_persisted = asyncio.Event()
    release_binding = asyncio.Event()

    async def patch_settings(**kwargs):
        nonlocal current
        current = GlobalSettings.from_dict({**current.to_dict(), **kwargs})
        if kwargs.get("voice_agent_access_key_id") == access_key.id:
            binding_persisted.set()
            await release_binding.wait()
        return current

    async def archive(access_key_id, **_kwargs):
        return active.pop(access_key_id, None)

    data.store.async_patch_settings = AsyncMock(side_effect=patch_settings)
    data.store.async_archive_access_key = AsyncMock(side_effect=archive)
    hass = prepare_admin_hass(hass, data)
    access_key_view = PhoenixAdminAccessKeyView()
    access_key_view.hass = hass
    settings_view = PhoenixAdminSettingsView()
    settings_view.hass = hass

    bind = asyncio.create_task(settings_view.patch(_make_admin_request(
        body=json.dumps({"voice_agent_access_key_id": access_key.id}).encode()
    )))
    await binding_persisted.wait()
    revoke = asyncio.create_task(access_key_view.delete(
        _make_admin_request(), access_key_id=access_key.id
    ))
    await asyncio.sleep(0)
    assert not revoke.done()

    release_binding.set()
    bind_response, revoke_response = await asyncio.gather(bind, revoke)

    assert bind_response.status == 200
    assert revoke_response.status == 204
    assert current.voice_agent_access_key_id is None


@pytest.mark.asyncio
async def test_provider_delete_before_settings_validation_rejects_dead_reference(hass):
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliProviderView

    data = _make_data()
    current = GlobalSettings()
    data.store.get_settings.side_effect = lambda: current
    data.store.async_patch_settings = AsyncMock()
    provider_present = True
    delete_started = asyncio.Event()
    release_delete = asyncio.Event()
    secret_store = MagicMock()
    secret_store.get.side_effect = lambda _instance_id: {"kind": "claude"} if provider_present else None

    async def delete_provider(_instance_id):
        nonlocal provider_present
        provider_present = False
        delete_started.set()
        await release_delete.wait()

    secret_store.delete = AsyncMock(side_effect=delete_provider)
    hass = prepare_admin_hass(hass, data)
    provider_view = PhoenixAgentCliProviderView()
    provider_view.hass = hass
    settings_view = PhoenixAdminSettingsView()
    settings_view.hass = hass

    with patch_readers(
        "custom_components.phoenix_mcp.llm.accounts._get_secret_store",
        AsyncMock(return_value=secret_store),
    ):
        delete = asyncio.create_task(provider_view.delete(
            _make_admin_request(), instance_id="pid"
        ))
        await delete_started.wait()
        bind = asyncio.create_task(settings_view.patch(_make_admin_request(
            body=json.dumps({"voice_agent_provider_id": "pid"}).encode()
        )))
        await asyncio.sleep(0)
        assert not bind.done()

        release_delete.set()
        delete_response, bind_response = await asyncio.gather(delete, bind)

    assert delete_response.status == 200
    assert bind_response.status == 400
    data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
async def test_settings_bind_before_provider_delete_finishes_cleared(hass):
    from custom_components.phoenix_mcp.agent_chat_views import PhoenixAgentCliProviderView

    data = _make_data()
    current = GlobalSettings()
    data.store.get_settings.side_effect = lambda: current
    provider_present = True
    binding_persisted = asyncio.Event()
    release_binding = asyncio.Event()
    secret_store = MagicMock()
    secret_store.get.side_effect = lambda _instance_id: {"kind": "claude"} if provider_present else None

    async def patch_settings(**kwargs):
        nonlocal current
        current = GlobalSettings.from_dict({**current.to_dict(), **kwargs})
        if kwargs.get("voice_agent_provider_id") == "pid":
            binding_persisted.set()
            await release_binding.wait()
        return current

    async def delete_provider(_instance_id):
        nonlocal provider_present
        provider_present = False

    data.store.async_patch_settings = AsyncMock(side_effect=patch_settings)
    secret_store.delete = AsyncMock(side_effect=delete_provider)
    hass = prepare_admin_hass(hass, data)
    provider_view = PhoenixAgentCliProviderView()
    provider_view.hass = hass
    settings_view = PhoenixAdminSettingsView()
    settings_view.hass = hass

    with (
        patch_readers(
            "custom_components.phoenix_mcp.llm.accounts._get_secret_store",
            AsyncMock(return_value=secret_store),
        ),
        patch_readers(
            "custom_components.phoenix_mcp.voice_agent.async_remove_assist_pipeline",
            new_callable=AsyncMock,
        ),
    ):
        bind = asyncio.create_task(settings_view.patch(_make_admin_request(
            body=json.dumps({"voice_agent_provider_id": "pid"}).encode()
        )))
        await binding_persisted.wait()
        delete = asyncio.create_task(provider_view.delete(
            _make_admin_request(), instance_id="pid"
        ))
        await asyncio.sleep(0)
        secret_store.delete.assert_not_awaited()

        release_binding.set()
        bind_response, delete_response = await asyncio.gather(bind, delete)

    assert bind_response.status == 200
    assert delete_response.status == 200
    assert current.voice_agent_provider_id is None
    assert current.voice_agent_model is None


@pytest.mark.asyncio
async def test_settings_patch_rejects_unknown_fields_atomically(hass):
    data = _make_data()
    settings = GlobalSettings()
    data.store.async_patch_settings = AsyncMock(return_value=settings)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    body = json.dumps({"notify_on_rate_limit": True, "unknown_field": 1}).encode()
    request = _make_admin_request(body=body)
    resp = await view.patch(request)

    assert resp.status == 400
    assert json.loads(resp.text)["message_params"] == {"fields": "unknown_field"}
    data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
async def test_access_key_patch_rejects_unknown_fields_atomically(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminAccessKeyView()
    view.hass = hass

    body = json.dumps({"cap_restart": "allow", "cap_restert": "allow"}).encode()
    resp = await view.patch(_make_admin_request(body=body), access_key_id=access_key.id)

    assert resp.status == 400
    assert json.loads(resp.text)["message_params"] == {"fields": "cap_restert"}
    data.store.async_patch_access_key.assert_not_awaited()


@pytest.mark.asyncio
async def test_settings_patch_agentcli_memory_chars_persists_and_clamps(hass):
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(return_value=GlobalSettings())
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    # A normal value reaches async_patch_settings.
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_memory_chars": 250}).encode()))
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs["agentcli_memory_chars"] == 250

    # Over-range is clamped to the maximum, not rejected.
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_memory_chars": 9999999}).encode()))
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs["agentcli_memory_chars"] == 960_000

    # A non-integer is rejected.
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_memory_chars": "lots"}).encode()))
    assert resp.status == 400


@pytest.mark.asyncio
async def test_settings_patch_agentcli_max_iterations_persists_and_clamps(hass):
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(return_value=GlobalSettings())
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_max_iterations": 40}).encode()))
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs["agentcli_max_iterations"] == 40

    # Over-range clamps to the max (100), under-range to the min (3).
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_max_iterations": 9999}).encode()))
    assert data.store.async_patch_settings.call_args.kwargs["agentcli_max_iterations"] == 100
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_max_iterations": 1}).encode()))
    assert data.store.async_patch_settings.call_args.kwargs["agentcli_max_iterations"] == 3

    # A non-integer is rejected.
    resp = await view.patch(_make_admin_request(body=json.dumps({"agentcli_max_iterations": "many"}).encode()))
    assert resp.status == 400


@pytest.mark.asyncio
async def test_settings_patch_conversation_behavior_validates_closed_enums(hass):
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(return_value=GlobalSettings())
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminSettingsView()
    view.hass = hass

    valid = {
        "agentcli_conversation_style": "warm",
        "agentcli_detail_level": "detailed",
        "agentcli_home_focused": True,
        "voice_agent_conversation_style": "calm_guide",
        "voice_agent_detail_level": "balanced",
        "voice_agent_home_focused": True,
        "ai_task_conversation_style": "technical",
        "ai_task_detail_level": "concise",
    }
    resp = await view.patch(_make_admin_request(body=json.dumps(valid).encode()))
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs == valid

    for body in (
        {"agentcli_conversation_style": "chatty"},
        {"ai_task_conversation_style": ["warm"]},
        {"voice_agent_detail_level": "maximum"},
        {"agentcli_home_focused": "yes"},
    ):
        data.store.async_patch_settings.reset_mock()
        resp = await view.patch(_make_admin_request(body=json.dumps(body).encode()))
        assert resp.status == 400
        data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
async def test_settings_patch_hide_empty_my_workspace(hass):
    """The Hide empty My Workspace switch saves a boolean, is off by default, and survives storage."""
    assert GlobalSettings().hide_empty_my_workspace is False
    assert GlobalSettings.from_dict({}).hide_empty_my_workspace is False
    stored = GlobalSettings(hide_empty_my_workspace=True).to_dict()
    assert stored["hide_empty_my_workspace"] is True
    assert GlobalSettings.from_dict(stored).hide_empty_my_workspace is True

    data = _make_data()
    data.store.async_patch_settings = AsyncMock(
        return_value=GlobalSettings(hide_empty_my_workspace=True)
    )
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminSettingsView()
    view.hass = hass

    resp = await view.patch(_make_admin_request(body=json.dumps({"hide_empty_my_workspace": True}).encode()))
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs == {"hide_empty_my_workspace": True}
    assert json.loads(resp.body)["hide_empty_my_workspace"] is True

    data.store.async_patch_settings.reset_mock()
    resp = await view.patch(_make_admin_request(body=json.dumps({"hide_empty_my_workspace": "yes"}).encode()))
    assert resp.status == 400
    data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
async def test_settings_patch_rule_buttons_enables_and_syncs(hass):
    """Turning the guardrail buttons on saves the setting and syncs the page module."""
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(
        return_value=GlobalSettings(rule_buttons_enabled=True)
    )
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    body = json.dumps({"rule_buttons_enabled": True}).encode()
    with patch("custom_components.phoenix_mcp.admin.settings.async_sync_rule_buttons", new=AsyncMock()) as sync:
        resp = await view.patch(_make_admin_request(body=body))

    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs["rule_buttons_enabled"] is True
    sync.assert_awaited_once_with(hass)


@pytest.mark.asyncio
async def test_settings_patch_flush_interval_reschedules_timer(hass):
    """Changing audit_flush_interval re-registers the periodic flush immediately.

    It must not take effect only after the pending interval elapses.
    """
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(
        return_value=GlobalSettings(audit_flush_interval=5)
    )
    data.reschedule_audit_flush = MagicMock()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    body = json.dumps({"audit_flush_interval": 5}).encode()
    resp = await view.patch(_make_admin_request(body=body))

    assert resp.status == 200
    data.reschedule_audit_flush.assert_called_once_with()


@pytest.mark.asyncio
async def test_settings_patch_rule_buttons_non_bool_rejected(hass):
    """A non-boolean guardrail-button setting is refused before anything is saved."""
    data = _make_data()
    data.store.async_patch_settings = AsyncMock(return_value=GlobalSettings())
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminSettingsView()
    view.hass = hass

    body = json.dumps({"rule_buttons_enabled": "yes"}).encode()
    resp = await view.patch(_make_admin_request(body=body))

    assert resp.status == 400
    data.store.async_patch_settings.assert_not_called()


@pytest.mark.asyncio
async def test_access_key_stats_returns_zero_counters_for_new_access_key(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyStatsView()
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyStatsView as V
    view = V()
    view.hass = hass

    request = _make_admin_request()
    resp = await view.get(request, access_key_id=access_key.id)

    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["request_count"] == 0
    assert body["denied_count"] == 0
    assert body["rate_limit_hits"] == 0


@pytest.mark.asyncio
async def test_access_key_stats_reflects_live_counters(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.access_key_counters[access_key.id] = {"request_count": 42, "denied_count": 5, "rate_limit_hits": 2}
    hass = prepare_admin_hass(hass, data)

    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyStatsView
    view = PhoenixAdminAccessKeyStatsView()
    view.hass = hass

    request = _make_admin_request()
    resp = await view.get(request, access_key_id=access_key.id)

    body = json.loads(resp.text)
    assert body["request_count"] == 42
    assert body["denied_count"] == 5
    assert body["rate_limit_hits"] == 2


def _connection_view():
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyConnectionView
    return PhoenixAdminAccessKeyConnectionView()


@pytest.mark.asyncio
async def test_access_key_connection_no_session_zero_counters(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)
    view = _connection_view()
    view.hass = hass

    resp = await view.get(_make_admin_request(), access_key_id=access_key.id)
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body == {"last_used_at": None, "request_count": 0}


@pytest.mark.asyncio
async def test_access_key_connection_reports_request_count(hass):
    # Streamable HTTP clients are stateless; request_count is the "connected" signal.
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.access_key_counters[access_key.id] = {"request_count": 3, "denied_count": 0, "rate_limit_hits": 0}
    hass = prepare_admin_hass(hass, data)
    view = _connection_view()
    view.hass = hass

    resp = await view.get(_make_admin_request(), access_key_id=access_key.id)
    body = json.loads(resp.text)
    assert body["request_count"] == 3


@pytest.mark.asyncio
async def test_access_key_connection_reports_last_used_iso(hass):
    from homeassistant.util.dt import utcnow
    access_key = _make_active_access_key()
    access_key.last_used_at = utcnow()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)
    view = _connection_view()
    view.hass = hass

    resp = await view.get(_make_admin_request(), access_key_id=access_key.id)
    body = json.loads(resp.text)
    assert body["last_used_at"] == access_key.last_used_at.isoformat()


@pytest.mark.asyncio
async def test_access_key_connection_404_for_unknown_access_key(hass):
    data = _make_data([])
    data.store.get_access_key_by_id = MagicMock(return_value=None)
    hass = prepare_admin_hass(hass, data)
    view = _connection_view()
    view.hass = hass

    resp = await view.get(_make_admin_request(), access_key_id="nope")
    assert resp.status == 404


@pytest.mark.asyncio
async def test_access_key_connection_requires_admin(hass):
    access_key = _make_active_access_key()
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)
    view = _connection_view()
    view.hass = hass

    resp = await view.get(_make_admin_request(is_admin=False), access_key_id=access_key.id)
    assert resp.status == 403


@pytest.mark.asyncio
async def test_audit_log_query_paginates(hass):
    data = _make_data()
    access_key = _make_active_access_key()
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAccessKeyAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {"limit": "50", "offset": "10"}
    await view.get(request, access_key_id=access_key.id)

    data.audit.query.assert_called_once_with(
        access_key_id=access_key.id,
        outcome=None,
        client_ip=None,
        limit=50,
        offset=10,
    )


@pytest.mark.asyncio
async def test_global_audit_query_all_access_keys(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {}
    await view.get(request)

    data.audit.count.assert_called_once_with(
        access_key_id=None,
        outcome=None,
        client_ip=None,
        method=None,
        resource=None,
        request_id=None,
        since=None,
    )
    data.audit.query.assert_called_once_with(
        access_key_id=None,
        outcome=None,
        client_ip=None,
        method=None,
        resource=None,
        request_id=None,
        since=None,
        limit=100,
        offset=0,
    )


@pytest.mark.asyncio
async def test_global_audit_response_has_entries_and_total(hass):
    data = _make_data()
    data.audit.count.return_value = 42
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {}
    resp = await view.get(request)

    body = json.loads(resp.text)
    assert body["entries"] == []
    assert body["total"] == 42


@pytest.mark.asyncio
async def test_global_audit_forwards_method_resource_since(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {"method": "create_automation", "resource": "appr_", "request_id": "req-1",
                     "since": "2026-01-01T00:00:00+00:00"}
    await view.get(request)

    data.audit.query.assert_called_once_with(
        access_key_id=None,
        outcome=None,
        client_ip=None,
        method="create_automation",
        resource="appr_",
        request_id="req-1",
        since=datetime(2026, 1, 1, tzinfo=timezone.utc),
        limit=100,
        offset=0,
    )


@pytest.mark.asyncio
async def test_global_audit_invalid_since_returns_400(hass):
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {"since": "not-a-timestamp"}
    resp = await view.get(request)

    assert resp.status == 400
    data.audit.query.assert_not_called()


@pytest.mark.asyncio
async def test_global_audit_naive_since_normalized_to_aware(hass):
    # Audit entry timestamps are aware UTC; forwarding a naive since would
    # raise TypeError inside the filter and 500 the query.
    data = _make_data()
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminAuditView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {"since": "2026-01-01T00:00:00"}
    resp = await view.get(request)

    assert resp.status == 200
    forwarded = data.audit.query.call_args.kwargs["since"]
    assert forwarded is not None
    assert forwarded.tzinfo is not None


async def test_entity_tree_lists_entities_without_a_registry_entry(hass):
    """A YAML entity without a unique_id is grantable on its own."""
    hass.states.async_set("sensor.yaml_only", "21", {"friendly_name": "Hall temperature"})
    tree = _build_entity_tree(hass)
    assert "sensor.yaml_only" in tree["sensor"]["deviceless_entities"]
    assert tree["sensor"]["entity_details"]["sensor.yaml_only"]["friendly_name"] == "Hall temperature"


@pytest.mark.asyncio
async def test_entity_tree_uses_cache(hass):
    data = _make_data()
    cached_tree = {"light": {"devices": {}, "deviceless_entities": [], "entity_details": {}}}
    data.entity_tree_cache = cached_tree
    data.entity_tree_cache_valid = True
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminEntityTreeView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {}

    with patch("custom_components.phoenix_mcp.admin.permissions._build_entity_tree") as mock_build:
        resp = await view.get(request)

    mock_build.assert_not_called()
    assert resp.status == 200
    body = json.loads(resp.text)
    assert "light" in body


@pytest.mark.asyncio
async def test_entity_tree_rebuilds_when_invalid(hass):
    data = _make_data()
    data.entity_tree_cache = None
    data.entity_tree_cache_valid = False
    fresh_tree = {"switch": {}}
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminEntityTreeView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {}

    with patch("custom_components.phoenix_mcp.admin.permissions._build_entity_tree", new=MagicMock(return_value=fresh_tree)):
        resp = await view.get(request)

    assert resp.status == 200
    assert data.entity_tree_cache_valid is True


@pytest.mark.asyncio
async def test_entity_tree_force_reload_bypasses_cache(hass):
    data = _make_data()
    data.entity_tree_cache = {"light": {}}
    data.entity_tree_cache_valid = True
    fresh = {"sensor": {}}
    hass = prepare_admin_hass(hass, data)

    view = PhoenixAdminEntityTreeView()
    view.hass = hass

    request = _make_admin_request()
    request.query = {"force_reload": "1"}

    with patch("custom_components.phoenix_mcp.admin.permissions._build_entity_tree", new=MagicMock(return_value=fresh)):
        resp = await view.get(request)

    assert resp.status == 200
    body = json.loads(resp.text)
    assert "sensor" in body


def test_all_admin_views_exported():
    assert len(ALL_ADMIN_VIEWS) == 75


def test_archived_views_before_access_key_view():
    from custom_components.phoenix_mcp.admin.access_keys import (
        PhoenixAdminArchivedAccessKeysView, PhoenixAdminArchivedAccessKeyView, PhoenixAdminAccessKeyView,
    )
    archived_idx = ALL_ADMIN_VIEWS.index(PhoenixAdminArchivedAccessKeysView)
    archived_single_idx = ALL_ADMIN_VIEWS.index(PhoenixAdminArchivedAccessKeyView)
    access_key_idx = ALL_ADMIN_VIEWS.index(PhoenixAdminAccessKeyView)
    assert archived_idx < access_key_idx
    assert archived_single_idx < access_key_idx


# --- global entity hints ---

def _entity_hints_view():
    from custom_components.phoenix_mcp.admin.permissions import PhoenixAdminEntityHintsView
    return PhoenixAdminEntityHintsView()


def _entity_hint_view():
    from custom_components.phoenix_mcp.admin.permissions import PhoenixAdminEntityHintView
    return PhoenixAdminEntityHintView()


@pytest.mark.asyncio
async def test_set_global_entity_hint(hass):
    data = _make_data()
    data.store.async_set_entity_hint = AsyncMock()
    data.store.get_entity_hints.return_value = {"light.x": "note"}
    view = _entity_hint_view()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"hint": "note"}).encode()
    resp = await view.put(_make_admin_request(body=body), entity_id="light.x")
    assert resp.status == 200
    data.store.async_set_entity_hint.assert_awaited_once_with("light.x", "note")
    assert json.loads(resp.text)["entity_hints"] == {"light.x": "note"}


@pytest.mark.asyncio
async def test_clear_global_entity_hint(hass):
    data = _make_data()
    data.store.async_set_entity_hint = AsyncMock()
    view = _entity_hint_view()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"hint": "   "}).encode()
    resp = await view.put(_make_admin_request(body=body), entity_id="light.x")
    assert resp.status == 200
    data.store.async_set_entity_hint.assert_awaited_once_with("light.x", None)


@pytest.mark.asyncio
async def test_set_global_entity_hint_invalid_entity_id(hass):
    data = _make_data()
    view = _entity_hint_view()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"hint": "x"}).encode()
    resp = await view.put(_make_admin_request(body=body), entity_id="not-an-entity")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_set_global_entity_hint_too_long(hass):
    data = _make_data()
    view = _entity_hint_view()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"hint": "z" * 201}).encode()
    resp = await view.put(_make_admin_request(body=body), entity_id="light.x")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_get_global_entity_hints(hass):
    data = _make_data()
    data.store.get_entity_hints.return_value = {"light.x": "note"}
    view = _entity_hints_view()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.get(_make_admin_request())
    assert resp.status == 200
    assert json.loads(resp.text)["entity_hints"] == {"light.x": "note"}


_ADMIN_HTTP_METHODS = ("get", "post", "put", "patch", "delete")


def _admin_view_handlers() -> list[tuple[type, str]]:
    """(view_class, method_name) for every HTTP handler across ALL_ADMIN_VIEWS.

    Every one must reject unauthenticated and non-admin requests via @require_admin,
    regardless of the path parameters its route declares: the decorator checks auth
    before the wrapped method (and its path kwargs) ever run.
    """
    handlers = []
    from custom_components.phoenix_mcp.agent_chat_views import (
        ALL_AGENT_CHAT_ADMIN_VIEWS,
        ALL_AGENT_CHAT_CHAT_VIEWS,
    )
    for view_cls in ALL_ADMIN_VIEWS + ALL_AGENT_CHAT_ADMIN_VIEWS + ALL_AGENT_CHAT_CHAT_VIEWS:
        for name in _ADMIN_HTTP_METHODS:
            fn = getattr(view_cls, name, None)
            if fn is not None and inspect.iscoroutinefunction(fn):
                handlers.append((view_cls, name))
    return handlers


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "view_cls, method_name",
    _admin_view_handlers(),
    ids=lambda v: v.__name__ if isinstance(v, type) else v,
)
async def test_admin_handler_rejects_unauthenticated_and_non_admin(hass, view_cls, method_name):
    """Every admin HTTP handler is guarded by @require_admin.

    Calls each handler with no path kwargs; @require_admin returns before the
    wrapped method (and any path params it needs) ever runs, so this works
    uniformly across the whole admin surface without per-route fixtures. A handler
    missing the decorator would hit the real method body and raise (e.g. a missing
    positional path argument) rather than return 401/403, which fails just as loudly.
    """
    data = _make_data()
    hass = prepare_admin_hass(hass, data)
    view = view_cls()
    view.hass = hass
    handler = getattr(view, method_name)

    resp = await handler(_make_admin_request(authenticated=False))
    assert resp.status == 401, f"{view_cls.__name__}.{method_name} did not reject an unauthenticated request"
    assert json.loads(resp.text)["error"] == "unauthorized"

    resp = await handler(_make_admin_request(is_admin=False))
    assert resp.status == 403, f"{view_cls.__name__}.{method_name} did not reject a non-admin request"
    assert json.loads(resp.text)["error"] == "forbidden"


# --------------------------------------------------------------------------- #
# Selective wipe (Data Management)
# --------------------------------------------------------------------------- #


def _make_wipe_data(access_keys: list[AccessKeyRecord] | None = None) -> PhoenixData:
    """PhoenixData with the async wipe collaborators stubbed so the core path runs."""
    data = _make_data(access_keys)
    data.store.async_wipe = AsyncMock()
    data.audit.async_wipe = AsyncMock()
    data.versions = MagicMock()
    data.versions.async_wipe = AsyncMock()
    data.rate_limiter.destroy_all = MagicMock()
    return data


def _wipe_body(**flags) -> bytes:
    return json.dumps({"confirm": "WIPE", **flags}).encode()


def test_wipe_flag_coercion():
    # Real bools honored; anything else falls back to the default.
    assert _wipe_flag(True, False) is True
    assert _wipe_flag(False, True) is False
    assert _wipe_flag(None, True) is True          # key absent
    assert _wipe_flag("false", True) is True       # garbage: default
    assert _wipe_flag(1, False) is False           # non-bool: default


@pytest.mark.asyncio
async def test_wipe_requires_confirm_access_key(hass):
    data = _make_wipe_data()
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    request = _make_admin_request(body=json.dumps({"confirm": "nope"}).encode())
    resp = await view.delete(request)

    assert resp.status == 400
    data.store.async_wipe.assert_not_called()


@pytest.mark.asyncio
async def test_wipe_defaults_hit_core_and_providers_but_not_rules(hass):
    """A wipe with no flags clears core data and provider keys and keeps the guardrails."""
    data = _make_wipe_data()
    await data.rules.async_set(hass, "domains", "light", "read_only")
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets",
        new=AsyncMock(),
    ) as wipe_secrets:
        resp = await view.delete(_make_admin_request(body=_wipe_body()))

    assert resp.status == 204
    data.store.async_wipe.assert_awaited_once()
    wipe_secrets.assert_awaited_once()
    assert data.rules.own_rule("domains", "light") == "read_only"


@pytest.mark.asyncio
async def test_wipe_core_applies_every_reset_setting_live(hass):
    """A core wipe resets every setting; each one that moved takes effect as a settings change makes it.

    Before this, the audit size, save timer, in-context modules and the Assist API
    after a kill switch kept their old state until a reload.
    """
    data = _make_wipe_data()
    data.store.get_settings.return_value = GlobalSettings(
        audit_log_maxlen=1000, audit_flush_interval=60,
        rule_buttons_enabled=True, agentcli_global=False, kill_switch=True,
    )

    async def reset() -> None:
        data.store.get_settings.return_value = GlobalSettings()
    data.store.async_wipe = AsyncMock(side_effect=reset)
    data.reschedule_audit_flush = MagicMock()
    data.routes_registered = True
    data.async_sync_voice_agent = MagicMock()
    data.async_sync_ai_task = MagicMock()
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.admin.settings.async_sync_rule_buttons", new=AsyncMock()) as inject, \
            patch("custom_components.phoenix_mcp.admin.settings.async_sync_agentchat_inject", new=AsyncMock()) as chat, \
            patch("custom_components.phoenix_mcp.admin.settings.async_register_assist_api") as assist:
        resp = await view.delete(_make_admin_request(body=_wipe_body(wipe_providers=False)))

    assert resp.status == 204
    defaults = GlobalSettings()
    data.audit.resize.assert_called_once_with(defaults.audit_log_maxlen)
    data.reschedule_audit_flush.assert_called_once()
    inject.assert_awaited_once()
    chat.assert_awaited_once()
    assist.assert_called_once()
    data.async_sync_voice_agent.assert_called()
    data.async_sync_ai_task.assert_called()


@pytest.mark.asyncio
async def test_wipe_core_leaves_unchanged_settings_alone(hass):
    """Settings already at their defaults run nothing, as an unrelated settings change would not."""
    data = _make_wipe_data()
    data.reschedule_audit_flush = MagicMock()
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.admin.settings.async_sync_rule_buttons", new=AsyncMock()) as inject:
        resp = await view.delete(_make_admin_request(body=_wipe_body(wipe_providers=False)))

    assert resp.status == 204
    data.audit.resize.assert_not_called()
    data.reschedule_audit_flush.assert_not_called()
    inject.assert_not_called()


@pytest.mark.asyncio
async def test_wipe_core_tears_down_pending_approvals(hass):
    data = _make_wipe_data()
    data.command_routing.clarifications.remember('conversation', 'binding', {'sentence': 'private'})
    chat = [{'role': 'user', 'content': 'turn on the desk lamp'}, {'role': 'assistant', 'content': 'Command sent.'}]
    data.command_routing.chat_history.remember(chat, ['binding'])
    data.command_routing.chat_history.remember_subject(chat, ['binding'], {'intent': 'HassTurnOn', 'entity_ids': ['light.desk']})
    await data.decision_budget.reserve(1)
    # One pending approval (must be dismissed) + one already-terminal (must be
    # ignored). Only "pending" gets a notification dismiss + resolved event.
    data.store.get_pending_approvals = MagicMock(return_value=[
        {"id": "ap-pending", "access_key_id": "gone", "tool_name": "call_service",
         "status": "pending", "created_at": "2026-07-10T00:00:00+00:00",
         "expires_at": "2026-07-10T01:00:00+00:00"},
        {"id": "ap-old", "access_key_id": "gone", "tool_name": "call_service",
         "status": "approved", "created_at": "2026-07-10T00:00:00+00:00",
         "expires_at": "2026-07-10T01:00:00+00:00"},
    ])
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.admin.settings.dismiss_approval_notification") as dismiss, \
         patch("custom_components.phoenix_mcp.admin.settings.fire_approval_resolved_event") as fire, \
         patch("custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets", new=AsyncMock()):
        resp = await view.delete(_make_admin_request(body=_wipe_body()))

    assert resp.status == 204
    dismiss.assert_called_once_with(hass, "ap-pending")
    assert fire.call_count == 1
    assert fire.call_args[0][1].id == "ap-pending"
    assert fire.call_args[0][1].status == "cancelled"
    assert data.approvals_in_progress == set()
    assert data.command_routing.clarifications.consume('conversation', 'binding') is None
    assert data.command_routing.chat_history.subject(chat, ['binding']) is None
    assert not data.command_routing.chat_history.consume(chat, ['binding'])
    assert data.decision_budget.summary(1)['used'] == 0


@pytest.mark.asyncio
async def test_wipe_core_refuses_while_an_approval_executor_is_running(hass):
    data = _make_wipe_data()
    data.approvals_in_progress.add("ap-inflight")
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    response = await view.delete(_make_admin_request(body=_wipe_body()))

    assert response.status == 409
    data.store.async_wipe.assert_not_awaited()
    assert data.approvals_in_progress == {"ap-inflight"}
    assert data.core_wipe_in_progress is False


@pytest.mark.asyncio
async def test_wipe_core_preserves_a_pending_interrupted_approval(hass):
    data = _make_wipe_data()
    data.store.get_pending_approvals.return_value = [
        {
            "id": "ap-interrupted",
            "status": "pending",
            "execution_started_at": "2026-09-25T00:00:00+00:00",
        },
    ]
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    response = await view.delete(_make_admin_request(body=_wipe_body()))

    assert response.status == 409
    data.store.async_wipe.assert_not_awaited()
    assert data.core_wipe_in_progress is False


@pytest.mark.asyncio
async def test_wipe_providers_only_leaves_approvals_untouched(hass):
    data = _make_wipe_data()
    data.store.get_pending_approvals = MagicMock(return_value=[
        {"id": "ap1", "access_key_id": "gone", "tool_name": "call_service",
         "status": "pending", "created_at": "2026-07-10T00:00:00+00:00",
         "expires_at": "2026-07-10T01:00:00+00:00"},
    ])
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch("custom_components.phoenix_mcp.admin.settings.dismiss_approval_notification") as dismiss, \
         patch("custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets", new=AsyncMock()):
        resp = await view.delete(
            _make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=True))
        )

    assert resp.status == 204
    # wipe_core off: the approval teardown never runs.
    dismiss.assert_not_called()


@pytest.mark.asyncio
async def test_wipe_providers_only_skips_core_store(hass):
    data = _make_wipe_data()
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets",
        new=AsyncMock(),
    ) as wipe_secrets:
        resp = await view.delete(
            _make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=True))
        )

    assert resp.status == 204
    data.store.async_wipe.assert_not_called()
    wipe_secrets.assert_awaited_once()


@pytest.mark.asyncio
async def test_wipe_providers_only_clears_dependent_settings(hass):
    data = _make_wipe_data()
    data.store.get_settings.return_value = GlobalSettings(
        voice_agent_provider_id="voice-provider",
        voice_agent_model="voice-model",
        ai_task_provider_id="task-provider",
        ai_task_model="task-model",
        decision_provider_id="decision-provider", decision_shadow_enabled=True,
        agentcli_tool_routing_mode="observe", voice_agent_tool_routing_mode="observe", ai_task_tool_routing_mode="observe",
        voice_agent_routing_mode="hybrid", agentcli_routing_mode="hybrid",
    )
    data.async_sync_voice_agent = MagicMock()
    data.async_sync_ai_task = MagicMock()
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets",
        new=AsyncMock(),
    ), patch(
        "custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline",
        new=AsyncMock(),
    ) as remove_pipeline:
        resp = await view.delete(
            _make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=True))
        )

    assert resp.status == 204
    data.store.async_patch_settings.assert_awaited_once_with(
        voice_agent_provider_id=None,
        voice_agent_model=None,
        ai_task_provider_id=None,
        ai_task_model=None,
        decision_provider_id=None, decision_shadow_enabled=False, ai_task_decisions_enabled=False,
        agentcli_tool_routing_mode="off", voice_agent_tool_routing_mode="off", ai_task_tool_routing_mode="off",
        voice_agent_routing_mode="off", agentcli_routing_mode="off", agentcli_routing_shadow_enabled=False,
    )
    data.async_sync_voice_agent.assert_called_once_with()
    data.async_sync_ai_task.assert_called_once_with()
    remove_pipeline.assert_awaited_once_with(hass, data)


@pytest.mark.asyncio
async def test_wipe_rules_flag_clears_rules_and_can_spare_others(hass):
    """wipe_rules alone removes every guardrail and leaves core data and provider keys."""
    data = _make_wipe_data()
    await data.rules.async_set(hass, "domains", "light", "read_only")
    await data.rules.async_set(hass, "entities", "lock.front", "confirm")
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets",
        new=AsyncMock(),
    ) as wipe_secrets:
        resp = await view.delete(
            _make_admin_request(
                body=_wipe_body(wipe_core=False, wipe_providers=False, wipe_rules=True)
            )
        )

    assert resp.status == 204
    assert not data.rules.has_rules()
    data.store.async_wipe.assert_not_called()
    wipe_secrets.assert_not_called()


@pytest.mark.asyncio
async def test_wipe_rules_repairs_an_unreadable_rules_file(hass):
    """wipe_rules writes an empty rules file, which lifts the unreadable state."""
    data = _make_wipe_data()
    data.rules.unreadable = "The rules file is corrupt."
    hass = prepare_admin_hass(hass, data)
    view = PhoenixAdminWipeView()
    view.hass = hass

    resp = await view.delete(
        _make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=False, wipe_rules=True))
    )

    assert resp.status == 204
    assert data.rules.unreadable is None
    assert not data.rules.has_rules()


@pytest.mark.asyncio
async def test_wipe_rules_reports_a_failed_write(hass):
    """A rules wipe that cannot be saved answers 503 and keeps the rules in force."""
    data = _make_wipe_data()
    rules_store = MagicMock()
    rules_store.async_save = AsyncMock()
    data.rules = GlobalRules(rules_store)
    await data.rules.async_set(hass, "domains", "light", "read_only")
    rules_store.async_save.side_effect = DurableStorageError("full")
    view = PhoenixAdminWipeView()
    view.hass = prepare_admin_hass(hass, data)

    resp = await view.delete(
        _make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=False, wipe_rules=True))
    )

    assert resp.status == 503
    assert json.loads(resp.text)["message_key"] == "adminError.rulesSaveFailed"
    assert data.rules.own_rule("domains", "light") == "read_only"


@pytest.mark.asyncio
async def test_wipe_whose_rules_cannot_be_saved_still_logs_what_it_wiped(hass):
    """A wipe of core data and rules whose rules write fails keeps its audit row and says the rules stay."""
    data = _make_wipe_data()
    rules_store = MagicMock()
    rules_store.async_save = AsyncMock()
    data.rules = GlobalRules(rules_store)
    await data.rules.async_set(hass, "domains", "light", "read_only")
    rules_store.async_save.side_effect = DurableStorageError("full")
    view = PhoenixAdminWipeView()
    view.hass = prepare_admin_hass(hass, data)
    rows = []
    with patch("custom_components.phoenix_mcp.admin.settings._audit_admin",
               side_effect=lambda *args, **kwargs: rows.append(args[-1])):
        resp = await view.delete(
            _make_admin_request(body=_wipe_body(wipe_core=True, wipe_providers=False, wipe_rules=True)))
    assert resp.status == 503
    assert len(rows) == 1
    assert data.rules.own_rule("domains", "light") == "read_only"


# ---------------------------------------------------------------------------
# Assist bridge: binding via settings PATCH + teardown on revoke
# ---------------------------------------------------------------------------

def _settings_data(access_keys):
    """A _make_data whose settings are a mutable GlobalSettings holder."""
    data = _make_data(access_keys)
    holder = {"s": GlobalSettings()}
    data.store.get_settings.side_effect = lambda: holder["s"]

    async def _patch(**kw):
        holder["s"] = GlobalSettings.from_dict({**holder["s"].to_dict(), **kw})
        return holder["s"]

    data.store.async_patch_settings = AsyncMock(side_effect=_patch)
    data.store.async_seed_default_presets = AsyncMock(return_value=0)
    data.store.get_access_key_by_id = MagicMock(
        side_effect=lambda tid: next((t for t in access_keys if t.id == tid), None)
    )
    return data, holder


@pytest.mark.asyncio
async def test_settings_get_includes_assist_api_supported(hass):
    data = _make_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.get(_make_admin_request())
    assert resp.status == 200
    assert "assist_api_supported" in json.loads(resp.text)


@pytest.mark.asyncio
async def test_settings_get_includes_esphome_availability_flags(hass):
    """The panel greys out ESPHome controls from these, so all three must ride along."""
    data = _make_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    with patch_readers(
        "custom_components.phoenix_mcp.tools.discovery.esphome_availability",
        return_value=SimpleNamespace(integration=True, builder=False, builder_live=False),
    ):
        resp = await view.get(_make_admin_request())
    assert resp.status == 200
    body = json.loads(resp.text)
    assert body["esphome_integration"] is True
    assert body["esphome_builder"] is False
    assert body["esphome_builder_live"] is False


@pytest.mark.asyncio
async def test_settings_patch_binds_active_access_key(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"assist_bound_access_key_id": access_key.id}).encode()
    resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 200
    assert holder["s"].assist_bound_access_key_id == access_key.id
    assert json.loads(resp.text)["assist_bound_access_key_id"] == access_key.id


@pytest.mark.asyncio
async def test_settings_patch_rejects_unknown_access_key(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"assist_bound_access_key_id": "does-not-exist"}).encode()
    resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 400
    assert json.loads(resp.text)["error"] == "invalid_request"


@pytest.mark.asyncio
async def test_settings_patch_null_unbinds(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(assist_bound_access_key_id=access_key.id)
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"assist_bound_access_key_id": None}).encode()
    resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 200
    assert holder["s"].assist_bound_access_key_id is None


@pytest.mark.asyncio
async def test_revoke_clears_assist_binding(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(assist_bound_access_key_id=access_key.id)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)
    assert resp.status == 204
    assert holder["s"].assist_bound_access_key_id is None


@pytest.mark.asyncio
async def test_revoke_clears_voice_agent_access_key_and_resyncs(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
                                 voice_agent_provider_id="p", voice_agent_model="m")
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    data.async_sync_voice_agent = MagicMock()
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)
    assert resp.status == 204
    assert holder["s"].voice_agent_access_key_id is None
    data.async_sync_voice_agent.assert_called_once()


# ---------------------------------------------------------------------------
# Voice agent: settings PATCH validation + live re-sync
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_settings_patch_voice_agent_config_resyncs(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    data.async_sync_voice_agent = MagicMock()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)

    provider_store = MagicMock()
    provider_store.get.return_value = {"kind": "claude"}
    body = json.dumps({
        "voice_agent_enabled": True, "voice_agent_access_key_id": access_key.id,
        "voice_agent_provider_id": "i1", "voice_agent_model": "m",
    }).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        resp = await view.patch(_make_admin_request(body=body))

    assert resp.status == 200
    assert holder["s"].voice_agent_enabled is True
    assert holder["s"].voice_agent_provider_id == "i1"
    data.async_sync_voice_agent.assert_called_once()


@pytest.mark.asyncio
async def test_settings_patch_voice_agent_rejects_inactive_access_key(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"voice_agent_access_key_id": "does-not-exist"}).encode()
    resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 400
    assert json.loads(resp.text)["error"] == "invalid_request"


@pytest.mark.asyncio
async def test_settings_patch_voice_agent_rejects_unknown_provider(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    provider_store = MagicMock()
    provider_store.get.return_value = None
    body = json.dumps({"voice_agent_provider_id": "gone"}).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 400
    assert json.loads(resp.text)["error"] == "invalid_request"


# ---------------------------------------------------------------------------
# Voice agent: one-click Assist pipeline endpoint + disable teardown
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_voice_pipeline_post_creates_and_defaults_preferred_true(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    created = AsyncMock(return_value={"pipeline_id": "pl1", "name": "Phoenix MCP", "preferred": True})
    with patch("custom_components.phoenix_mcp.admin.settings.async_create_assist_pipeline", created):
        resp = await view.post(_make_admin_request(body=b"{}"))
    assert resp.status == 200
    assert json.loads(resp.text)["pipeline_id"] == "pl1"
    # Body omits "preferred", which defaults to True.
    assert created.call_args.kwargs["preferred"] is True


@pytest.mark.asyncio
async def test_voice_pipeline_post_surfaces_config_error(hass):
    from custom_components.phoenix_mcp.voice_agent import VoicePipelineError

    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    boom = AsyncMock(side_effect=VoicePipelineError("Configure the Phoenix MCP voice agent first."))
    with patch("custom_components.phoenix_mcp.admin.settings.async_create_assist_pipeline", boom):
        resp = await view.post(_make_admin_request(body=b"{}"))
    assert resp.status == 400
    assert "Configure" in json.loads(resp.text)["message"]


@pytest.mark.asyncio
async def test_voice_pipeline_post_rejects_non_bool_preferred(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"preferred": "yes"}).encode()
    resp = await view.post(_make_admin_request(body=body))
    assert resp.status == 400


@pytest.mark.asyncio
async def test_voice_pipeline_delete_removes(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    remove = AsyncMock(return_value=False)
    with patch("custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline", remove):
        resp = await view.delete(_make_admin_request())
    assert resp.status == 200
    assert json.loads(resp.text)["kept"] is False
    remove.assert_awaited_once()


@pytest.mark.asyncio
async def test_voice_pipeline_delete_reports_kept_pipeline(hass):
    """Home Assistant's only assistant stays, and the response says so."""
    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    remove = AsyncMock(return_value=True)
    with patch("custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline", remove):
        resp = await view.delete(_make_admin_request())
    assert resp.status == 200
    assert json.loads(resp.text)["kept"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("kept", [True, False])
async def test_disabling_voice_reports_a_kept_assistant_in_the_save(hass, kept):
    """The save that turns the voice agent off says whether Home Assistant kept its only assistant.

    The panel reads this from the one save rather than removing the assistant
    first, which would leave Voice on without an assistant if the save failed.
    """
    data, holder = _settings_data([])
    holder["s"] = GlobalSettings.from_dict({**holder["s"].to_dict(), "voice_agent_enabled": True,
                                            "voice_agent_pipeline_id": "pl1"})
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    remove = AsyncMock(return_value=kept)
    with patch("custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline", remove):
        resp = await view.patch(_make_admin_request(body=json.dumps({"voice_agent_enabled": False}).encode()))
    assert resp.status == 200
    remove.assert_awaited_once()
    assert json.loads(resp.text).get("voice_agent_pipeline_kept") is (True if kept else None)


@pytest.mark.asyncio
async def test_voice_pipeline_create_serializes_with_disable_cleanup(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(
        voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id="p", voice_agent_model="m",
    )
    data.async_sync_voice_agent = MagicMock()
    hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    pipeline_ids: set[str] = set()
    create_entered = asyncio.Event()
    release_create = asyncio.Event()

    async def create_pipeline(*args, **kwargs):
        create_entered.set()
        await release_create.wait()
        pipeline_ids.add("pl-race")
        async with data.store.async_lock:
            await data.store.async_patch_settings(voice_agent_pipeline_id="pl-race")
        return {"pipeline_id": "pl-race", "name": "Phoenix MCP", "preferred": True}

    async def remove_pipeline(*args, **kwargs):
        pipeline_ids.discard(holder["s"].voice_agent_pipeline_id)
        async with data.store.async_lock:
            await data.store.async_patch_settings(voice_agent_pipeline_id=None)

    pipeline_view = PhoenixAdminVoiceAgentPipelineView()
    pipeline_view.hass = hass
    settings_view = PhoenixAdminSettingsView()
    settings_view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_create_assist_pipeline",
        side_effect=create_pipeline,
    ), patch(
        "custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline",
        side_effect=remove_pipeline,
    ):
        create_task = asyncio.create_task(
            pipeline_view.post(_make_admin_request(body=b"{}"))
        )
        await create_entered.wait()
        disable_task = asyncio.create_task(
            settings_view.patch(
                _make_admin_request(body=json.dumps({"voice_agent_enabled": False}).encode())
            )
        )
        await asyncio.sleep(0)
        assert not disable_task.done()
        release_create.set()
        create_response, disable_response = await asyncio.gather(
            create_task, disable_task
        )

    assert create_response.status == 200
    assert disable_response.status == 200
    assert holder["s"].voice_agent_enabled is False
    assert holder["s"].voice_agent_pipeline_id is None
    assert pipeline_ids == set()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "wipe_flags",
    [
        {"wipe_core": True, "wipe_providers": False},
        {"wipe_core": False, "wipe_providers": True},
    ],
    ids=["core", "providers"],
)
async def test_voice_pipeline_create_serializes_with_wipe_cleanup(hass, wipe_flags):
    access_key = _make_active_access_key()
    data = _make_wipe_data([access_key])
    holder = {"s": GlobalSettings(
        voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id="p", voice_agent_model="m",
    )}
    data.store.get_settings.side_effect = lambda: holder["s"]

    async def patch_settings(**changes):
        holder["s"] = GlobalSettings.from_dict({
            **holder["s"].to_dict(), **changes,
        })
        return holder["s"]

    async def wipe_store():
        holder["s"] = GlobalSettings()

    data.store.async_patch_settings = AsyncMock(side_effect=patch_settings)
    data.store.async_wipe = AsyncMock(side_effect=wipe_store)
    data.async_sync_voice_agent = MagicMock()
    data.async_sync_ai_task = MagicMock()
    hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    pipeline_ids: set[str] = set()
    create_entered = asyncio.Event()
    release_create = asyncio.Event()

    async def create_pipeline(*args, **kwargs):
        create_entered.set()
        await release_create.wait()
        pipeline_ids.add("pl-wipe-race")
        async with data.store.async_lock:
            await data.store.async_patch_settings(
                voice_agent_pipeline_id="pl-wipe-race"
            )
        return {
            "pipeline_id": "pl-wipe-race", "name": "Phoenix MCP",
            "preferred": True,
        }

    async def remove_pipeline(*args, **kwargs):
        pipeline_ids.discard(holder["s"].voice_agent_pipeline_id)
        async with data.store.async_lock:
            await data.store.async_patch_settings(voice_agent_pipeline_id=None)

    pipeline_view = PhoenixAdminVoiceAgentPipelineView()
    pipeline_view.hass = hass
    wipe_view = PhoenixAdminWipeView()
    wipe_view.hass = hass

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_create_assist_pipeline",
        side_effect=create_pipeline,
    ), patch(
        "custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline",
        side_effect=remove_pipeline,
    ), patch(
        "custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets",
        new=AsyncMock(),
    ):
        create_task = asyncio.create_task(
            pipeline_view.post(_make_admin_request(body=b"{}"))
        )
        await create_entered.wait()
        wipe_task = asyncio.create_task(wipe_view.delete(_make_admin_request(
            body=_wipe_body(wipe_rules=False, **wipe_flags)
        )))
        await asyncio.sleep(0)
        assert not wipe_task.done()
        release_create.set()
        create_response, wipe_response = await asyncio.gather(
            create_task, wipe_task
        )

    assert create_response.status == 200
    assert wipe_response.status == 204
    assert holder["s"].voice_agent_pipeline_id is None
    assert pipeline_ids == set()


@pytest.mark.asyncio
async def test_concurrent_voice_pipeline_posts_create_once(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(
        voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id="p", voice_agent_model="m",
    )
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    physical_creates = 0

    async def create_pipeline(*args, **kwargs):
        nonlocal physical_creates
        existing = holder["s"].voice_agent_pipeline_id
        if existing is None:
            physical_creates += 1
            await asyncio.sleep(0)
            existing = "pl-once"
            async with data.store.async_lock:
                await data.store.async_patch_settings(voice_agent_pipeline_id=existing)
        return {"pipeline_id": existing, "name": "Phoenix MCP", "preferred": True}

    with patch(
        "custom_components.phoenix_mcp.admin.settings.async_create_assist_pipeline",
        side_effect=create_pipeline,
    ):
        first, second = await asyncio.gather(
            view.post(_make_admin_request(body=b"{}")),
            view.post(_make_admin_request(body=b"{}")),
        )

    assert first.status == second.status == 200
    assert json.loads(first.text)["pipeline_id"] == "pl-once"
    assert json.loads(second.text)["pipeline_id"] == "pl-once"
    assert physical_creates == 1


@pytest.mark.asyncio
async def test_disabling_voice_agent_removes_tracked_pipeline(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(
        voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id="p", voice_agent_model="m", voice_agent_pipeline_id="pl1",
    )
    data.async_sync_voice_agent = MagicMock()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    remove = AsyncMock()
    body = json.dumps({"voice_agent_enabled": False}).encode()
    with patch("custom_components.phoenix_mcp.admin.settings.async_remove_assist_pipeline", remove):
        resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 200
    remove.assert_awaited_once()


# ---------------------------------------------------------------------------
# AI Task entity: settings PATCH validation + revoke teardown
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_settings_get_includes_ai_task_supported(hass):
    data = _make_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.get(_make_admin_request())
    assert "ai_task_supported" in json.loads(resp.text)


@pytest.mark.asyncio
async def test_settings_patch_ai_task_config(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    provider_store = MagicMock()
    provider_store.get.return_value = {"kind": "deepseek"}
    body = json.dumps({
        "ai_task_enabled": True, "ai_task_access_key_id": access_key.id,
        "ai_task_provider_id": "i1", "ai_task_model": "m",
    }).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 200
    assert holder["s"].ai_task_enabled is True
    assert holder["s"].ai_task_provider_id == "i1"


@pytest.mark.asyncio
async def test_settings_patch_ai_task_rejects_inactive_access_key(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    body = json.dumps({"ai_task_access_key_id": "does-not-exist"}).encode()
    resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 400
    assert json.loads(resp.text)["error"] == "invalid_request"


@pytest.mark.asyncio
async def test_settings_patch_ai_task_rejects_unknown_provider(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    provider_store = MagicMock()
    provider_store.get.return_value = None
    body = json.dumps({"ai_task_provider_id": "gone"}).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 400


@pytest.mark.asyncio
async def test_a_wipe_of_only_the_decision_provider_syncs_the_decisions_entity(hass):
    data = _make_wipe_data()
    data.store.get_settings.return_value = GlobalSettings(
        decision_provider_id="decision-provider", ai_task_decisions_enabled=True,
        ai_task_decisions_access_key_id="k",
    )
    data.async_sync_ai_task = MagicMock()
    view = PhoenixAdminWipeView()
    view.hass = prepare_admin_hass(hass, data)
    with patch("custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets", new=AsyncMock()):
        resp = await view.delete(_make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=True)))
    assert resp.status == 204
    data.async_sync_ai_task.assert_called_once_with()


@pytest.mark.asyncio
async def test_a_wipe_of_only_the_providers_clears_image_generation_and_syncs_its_entity(hass):
    """Deleting the accounts leaves no account behind Image Generation, as deleting that one account does."""
    data = _make_wipe_data()
    data.store.get_settings.return_value = GlobalSettings(ai_image_provider_id="image-provider", ai_image_model="image-model")
    data.async_sync_ai_task = MagicMock()
    view = PhoenixAdminWipeView()
    view.hass = prepare_admin_hass(hass, data)
    with patch("custom_components.phoenix_mcp.admin.settings.async_wipe_agentcli_secrets", new=AsyncMock()):
        resp = await view.delete(_make_admin_request(body=_wipe_body(wipe_core=False, wipe_providers=True)))
    assert resp.status == 204
    data.store.async_patch_settings.assert_awaited_once_with(ai_image_provider_id=None, ai_image_model=None)
    data.async_sync_ai_task.assert_called_once_with()


@pytest.mark.asyncio
async def test_settings_patch_decisions_needs_a_provider_and_a_live_key(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    data.async_sync_ai_task = MagicMock()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    provider_store = MagicMock()
    provider_store.resolve.return_value = None
    enable = json.dumps({"ai_task_decisions_enabled": True}).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        refused = await view.patch(_make_admin_request(body=enable))
    assert refused.status == 400
    assert json.loads(refused.text)["message_key"] == "adminError.decisionProviderRequired"

    ghost = json.dumps({"ai_task_decisions_access_key_id": "ghost"}).encode()
    resp = await view.patch(_make_admin_request(body=ghost))
    assert resp.status == 400
    assert json.loads(resp.text)["message_key"] == "adminError.activeAccessKeyRequired"

    provider_store.resolve.return_value = MagicMock()
    holder["s"] = GlobalSettings(decision_provider_id="a")
    body = json.dumps({"ai_task_decisions_enabled": True, "ai_task_decisions_access_key_id": access_key.id}).encode()
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=provider_store)):
        resp = await view.patch(_make_admin_request(body=body))
    assert resp.status == 200
    assert holder["s"].ai_task_decisions_enabled is True
    assert holder["s"].ai_task_decisions_access_key_id == access_key.id
    data.async_sync_ai_task.assert_called_once_with()


@pytest.mark.asyncio
async def test_turning_the_decision_provider_off_turns_decisions_off_and_syncs(hass):
    data, holder = _settings_data([])
    holder["s"] = GlobalSettings(decision_provider_id="a", ai_task_decisions_enabled=True,
                                 ai_task_decisions_access_key_id="k")
    data.async_sync_ai_task = MagicMock()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.patch(_make_admin_request(body=json.dumps({"decision_provider_id": None}).encode()))
    assert resp.status == 200
    assert holder["s"].ai_task_decisions_enabled is False
    data.async_sync_ai_task.assert_called_once_with()


@pytest.mark.asyncio
async def test_revoke_clears_the_decisions_access_key_and_syncs(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(decision_provider_id="a", ai_task_decisions_enabled=True,
                                 ai_task_decisions_access_key_id=access_key.id)
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    data.async_sync_ai_task = MagicMock()
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)
    assert resp.status == 204
    assert holder["s"].ai_task_decisions_access_key_id is None
    assert holder["s"].ai_task_decisions_enabled is False
    data.async_sync_ai_task.assert_called_once_with()


@pytest.mark.asyncio
async def test_evaluate_preferred_view_sets_clears_and_refuses(hass):
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminAiEvaluatePreferredView

    data = _make_data([])
    hass.data[DOMAIN] = data
    view = PhoenixAdminAiEvaluatePreferredView()
    view.hass = hass
    assert (await view.get(_make_admin_request())).status == 404
    MockConfigEntry(domain=DOMAIN).add_to_hass(hass)
    assert json.loads((await view.get(_make_admin_request())).text)["is_preferred"] is False
    refused = await view.post(_make_admin_request())
    assert refused.status == 400
    assert json.loads(refused.text)["message_key"] == "adminError.aiDecisionsNotConfigured"
    assert (await view.delete(_make_admin_request())).status == 200
    status = {"entity_id": "ai_task.d", "evaluate_entity_id": "ai_task.d", "evaluate_name": "D", "is_preferred": True}
    with patch("custom_components.phoenix_mcp.admin.settings.set_ai_evaluate_preferred", return_value=status):
        assert json.loads((await view.post(_make_admin_request())).text)["is_preferred"] is True


@pytest.mark.asyncio
async def test_revoke_clears_ai_task_access_key(hass):
    access_key = _make_active_access_key()
    data, holder = _settings_data([access_key])
    holder["s"] = GlobalSettings(
        ai_task_enabled=True, ai_task_access_key_id=access_key.id,
        ai_task_provider_id="p", ai_task_model="m",
    )
    data.store.async_archive_access_key = AsyncMock(return_value=MagicMock())
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.delete(_make_admin_request(), access_key_id=access_key.id)
    assert resp.status == 204
    assert holder["s"].ai_task_access_key_id is None


@pytest.mark.asyncio
async def test_ai_task_preferred_get_excludes_registry_only_entity(hass):
    from homeassistant.helpers import entity_registry as er

    data = _make_data([])
    hass.data[DOMAIN] = data
    entry = MockConfigEntry(domain=DOMAIN)
    entry.add_to_hass(hass)
    er.async_get(hass).async_get_or_create("ai_task", DOMAIN, f"{entry.entry_id}_ai_task")
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = hass
    resp = await view.get(_make_admin_request())
    assert resp.status == 200
    status = json.loads(resp.text)
    assert status["entity_id"] is None
    assert status["supported"] is False  # No preferences store set up yet.
    assert status["is_preferred"] is False


@pytest.mark.asyncio
async def test_ai_task_preferred_post_sets_default(hass):
    data = _make_data([])
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    status = {"supported": True, "entity_id": "ai_task.phoenix_mcp_ai_task", "is_preferred": True,
              "gen_data_entity_id": "ai_task.phoenix_mcp_ai_task", "gen_data_name": "Phoenix MCP AI Task"}
    with patch("custom_components.phoenix_mcp.admin.settings.set_ai_task_preferred", return_value=status):
        resp = await view.post(_make_admin_request())
    assert resp.status == 200
    assert json.loads(resp.text)["is_preferred"] is True


@pytest.mark.asyncio
async def test_ai_task_preferred_post_surfaces_setup_error(hass):
    from custom_components.phoenix_mcp.ai_task import AiTaskSetupError

    data = _make_data([])
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    with patch("custom_components.phoenix_mcp.admin.settings.set_ai_task_preferred",
               side_effect=AiTaskSetupError("Configure the Phoenix MCP AI Task first.")):
        resp = await view.post(_make_admin_request())
    assert resp.status == 400
    assert "Configure" in json.loads(resp.text)["message"]


@pytest.mark.asyncio
async def test_ai_task_preferred_delete_clears(hass):
    data = _make_data([])
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    status = {"supported": True, "entity_id": None, "is_preferred": False,
              "gen_data_entity_id": None, "gen_data_name": None}
    with patch("custom_components.phoenix_mcp.admin.settings.clear_ai_task_preferred", return_value=status):
        resp = await view.delete(_make_admin_request())
    assert resp.status == 200
    assert json.loads(resp.text)["is_preferred"] is False


# ---------------------------------------------------------------------------
# Settings PATCH validation: the exact status and message of each rejection
# branch. The panel surfaces the message verbatim, so these assert messages,
# not just status codes, which lets the validation be restructured without
# changing what an operator sees.
# ---------------------------------------------------------------------------


async def _settings_patch(hass, body: dict):
    view = PhoenixAdminSettingsView()
    view.hass = hass
    return await view.patch(_make_admin_request(body=json.dumps(body).encode()))


def _patchable_hass(hass):
    data, holder = _settings_data([])
    return prepare_admin_hass(hass, data), data, holder


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "fragment"),
    [
        ({"kill_switch": "yes"}, "must be a boolean"),
        ({"notify_on_approval": 1}, "must be a boolean"),
        ({"audit_flush_interval": "soon"}, "audit_flush_interval must be an integer"),
        ({"audit_flush_interval": 7}, "audit_flush_interval must be one of"),
        ({"audit_log_maxlen": "big"}, "audit_log_maxlen must be an integer"),
        ({"audit_log_maxlen": 250}, "audit_log_maxlen must be one of"),
        ({"agentcli_memory_chars": "many"}, "agentcli_memory_chars must be an integer"),
        ({"agentcli_max_iterations": "lots"}, "agentcli_max_iterations must be an integer"),
        ({"assist_bound_access_key_id": 42}, "must be an access key id string or null"),
        ({"assist_bound_access_key_id": "ghost"}, "must reference an active access key"),
        ({"voice_agent_access_key_id": 7}, "voice_agent_access_key_id must be a string or null"),
        ({"ai_task_model": []}, "ai_task_model must be a string or null"),
        ({"voice_agent_access_key_id": "ghost"}, "voice_agent_access_key_id must reference an active access key"),
        ({"ai_task_access_key_id": "ghost"}, "ai_task_access_key_id must reference an active access key"),
    ],
)
async def test_settings_patch_rejects_invalid_values(hass, payload, fragment):
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, payload)
    assert resp.status == 400, payload
    assert fragment in json.loads(resp.text)["message"], payload
    # A rejected patch must not reach the store at all.
    data.store.async_patch_settings.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("blank", [None, ""])
@pytest.mark.parametrize(
    "key",
    [
        "assist_bound_access_key_id", "voice_agent_access_key_id", "voice_agent_provider_id",
        "voice_agent_model", "ai_task_access_key_id", "ai_task_provider_id", "ai_task_model",
    ],
)
async def test_settings_patch_blank_string_clears_to_none(hass, key, blank):
    """None and "" both mean unbind/clear; the panel sends either."""
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, {key: blank})
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs[key] is None


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("key", "sent", "stored"),
    [
        ("agentcli_memory_chars", 9999999, AGENT_CHAT_MEMORY_CHARS_MAX),
        ("agentcli_memory_chars", -5, AGENT_CHAT_MEMORY_CHARS_MIN),
        ("agentcli_max_iterations", 999999, AGENT_CHAT_MAX_ITERATIONS_MAX),
        ("agentcli_max_iterations", 0, AGENT_CHAT_MAX_ITERATIONS_MIN),
    ],
)
async def test_settings_patch_clamps_rather_than_rejecting(hass, key, sent, stored):
    """The two agentcli limits clamp; the fixed-menu integers reject. Do not blur them."""
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, {key: sent})
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs[key] == stored


@pytest.mark.asyncio
async def test_settings_patch_accepts_a_numeric_string_for_int_settings(hass):
    """int() coercion is deliberate: the panel posts form values as strings."""
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, {"audit_log_maxlen": "1000"})
    assert resp.status == 200
    assert data.store.async_patch_settings.call_args.kwargs["audit_log_maxlen"] == 1000


@pytest.mark.asyncio
async def test_settings_patch_rejects_unknown_provider_account(hass):
    hass, data, _ = _patchable_hass(hass)
    with patch_readers(
        "custom_components.phoenix_mcp.llm.accounts._get_secret_store",
        new=AsyncMock(return_value=MagicMock(get=MagicMock(return_value=None))),
    ):
        resp = await _settings_patch(hass, {"voice_agent_provider_id": "nope"})
    assert resp.status == 400
    assert "must reference a configured provider account" in json.loads(resp.text)["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("kind", "endpoint", "status"), [
    ("claude", None, 400), ("deepseek", None, 400), ("chatgpt", None, 200), ("gemini", None, 200),
    ("grok", None, 200), ("openrouter", None, 200), ("meta", None, 200), ("qwen", None, 200),
    ("minimax", "global", 200), ("minimax", "china", 400), ("opencode", "console", 200), ("opencode", "zen", 400),
    ("grok", "us", 400), ("chatgpt", "eu", 200), ("chatgpt", "jp", 400)])
async def test_image_generation_takes_only_an_account_with_an_image_api(hass, kind, endpoint, status):
    hass, data, _ = _patchable_hass(hass)
    with patch_readers(
        "custom_components.phoenix_mcp.llm.accounts._get_secret_store",
        new=AsyncMock(return_value=MagicMock(get=MagicMock(return_value={"kind": kind, "endpoint_id": endpoint}))),
    ):
        resp = await _settings_patch(hass, {"ai_image_provider_id": "acct"})
    assert resp.status == status
    if status == 400:
        assert json.loads(resp.text)["message_key"] == "adminError.imageProviderRequired"
        data.store.async_patch_settings.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("field", ["command_routing_timeout_ms", "decision_timeout_ms", "decision_request_budget"])
@pytest.mark.parametrize("side", ["below", "above"])
async def test_settings_patch_out_of_range_limit_names_field_and_bounds(hass, field, side):
    """An out-of-range time budget or request limit answers conversationLimitInvalid with its field and bounds."""
    from custom_components.phoenix_mcp.routing.routing_tables import (
        COMMAND_ROUTING_TIMEOUT_MAX_MS, COMMAND_ROUTING_TIMEOUT_MIN_MS, DECISION_REQUEST_BUDGET_MAX,
        DECISION_TIMEOUT_MAX_MS, DECISION_TIMEOUT_MIN_MS,
    )

    bounds = {
        "command_routing_timeout_ms": (COMMAND_ROUTING_TIMEOUT_MIN_MS, COMMAND_ROUTING_TIMEOUT_MAX_MS),
        "decision_timeout_ms": (DECISION_TIMEOUT_MIN_MS, DECISION_TIMEOUT_MAX_MS),
        "decision_request_budget": (0, DECISION_REQUEST_BUDGET_MAX),
    }[field]
    value = bounds[0] - 1 if side == "below" else bounds[1] + 1
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, {field: value})
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.conversationLimitInvalid"
    assert body["message_params"] == {"field": field, "min": bounds[0], "max": bounds[1]}
    data.store.async_patch_settings.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("languages", ["en", ["xx"], ["en", "en"], [1]])
async def test_settings_patch_invalid_routing_languages_key(hass, languages):
    """An invalid command routing language selection answers routingLanguagesInvalid."""
    hass, data, _ = _patchable_hass(hass)
    resp = await _settings_patch(hass, {"command_routing_languages": languages})
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.routingLanguagesInvalid"
    data.store.async_patch_settings.assert_not_called()


@pytest.mark.asyncio
async def test_settings_patch_decision_feature_without_account_key(hass):
    """Turning on a decision feature with no decision account answers decisionProviderRequired."""
    hass, data, _ = _patchable_hass(hass)
    secret_store = MagicMock(resolve=MagicMock(return_value=None))
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", new=AsyncMock(return_value=secret_store)):
        resp = await _settings_patch(hass, {"decision_shadow_enabled": True})
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.decisionProviderRequired"
    assert "message_params" not in body
    data.store.async_patch_settings.assert_not_called()


@pytest.mark.asyncio
async def test_settings_patch_side_effects_fire_for_their_own_keys_only(hass):
    """Each side effect is keyed on its own setting; an unrelated patch is inert."""
    hass, data, _ = _patchable_hass(hass)
    data.audit.resize = MagicMock()
    data.reschedule_audit_flush = MagicMock()
    data.async_sync_voice_agent = MagicMock()
    data.async_sync_ai_task = MagicMock()

    resp = await _settings_patch(hass, {"log_allowed": True})
    assert resp.status == 200
    data.audit.resize.assert_not_called()
    data.reschedule_audit_flush.assert_not_called()
    data.async_sync_voice_agent.assert_not_called()
    data.async_sync_ai_task.assert_not_called()


@pytest.mark.asyncio
async def test_settings_patch_audit_side_effects_fire_for_their_keys(hass):
    hass, data, _ = _patchable_hass(hass)
    data.audit.resize = MagicMock()
    data.reschedule_audit_flush = MagicMock()

    resp = await _settings_patch(hass, {"audit_log_maxlen": 5000, "audit_flush_interval": 15})
    assert resp.status == 200
    data.audit.resize.assert_called_once_with(5000)
    data.reschedule_audit_flush.assert_called_once()


@pytest.mark.asyncio
@pytest.mark.parametrize("setting_patch", [
    {"disable_all_logging": True}, {"log_allowed": False}, {"kill_switch": True},
])
async def test_settings_patch_that_silences_logging_is_still_recorded(hass, setting_patch):
    """The change that turns logging off is the last thing the log should say."""
    from custom_components.phoenix_mcp.audit import AuditLog

    hass, data, holder = _patchable_hass(hass)
    data.audit = AuditLog()
    resp = await _settings_patch(hass, setting_patch)
    assert resp.status == 200
    [row] = data.audit.query(limit=5)
    [(name, value)] = setting_patch.items()
    assert json.loads(row.payload) == {"changed": {name: {"from": not value, "to": value}}}


@pytest.mark.asyncio
async def test_settings_patch_audit_row_shows_each_old_and_stored_value(hass):
    """The row carries each value that changed, as stored; a setting sent unchanged is left out."""
    from custom_components.phoenix_mcp.audit import AuditLog

    hass, data, holder = _patchable_hass(hass)
    data.audit = AuditLog()
    before = data.store.get_settings()
    resp = await _settings_patch(hass, {"agentcli_home_focused": not before.agentcli_home_focused,
                                        "agentcli_max_iterations": 7, "ai_task_model": None,
                                        "log_denied": before.log_denied})
    assert resp.status == 200
    after = data.store.get_settings()
    [row] = data.audit.query(limit=5)
    assert json.loads(row.payload) == {"changed": {
        "agentcli_home_focused": {"from": before.agentcli_home_focused, "to": after.agentcli_home_focused},
        "agentcli_max_iterations": {"from": before.agentcli_max_iterations, "to": after.agentcli_max_iterations},
    }}
    assert before.ai_task_model is None and after.ai_task_model is None
    assert after.agentcli_home_focused is not before.agentcli_home_focused
    assert after.agentcli_max_iterations == 7


@pytest.mark.asyncio
@pytest.mark.parametrize("setting_patch", [
    {"ai_task_enabled": True}, {"kill_switch": True}, {"kill_switch": False},
])
async def test_settings_patch_ai_task_sync_fires_on_config_and_kill_switch(hass, setting_patch):
    hass, data, _ = _patchable_hass(hass)
    data.async_sync_ai_task = MagicMock()
    resp = await _settings_patch(hass, setting_patch)
    assert resp.status == 200
    data.async_sync_ai_task.assert_called_once()


# ---------------------------------------------------------------------------
# Access key PATCH validation: the whole per-access-key surface (name, pass-through
# acknowledgment, every capability, the persona, the rate limits, the
# inline-confirm wait), message included.
#
# Its validation deliberately runs INSIDE the store lock: the name-uniqueness
# check reads store state the same critical section then writes, so it cannot
# be hoisted out.
# ---------------------------------------------------------------------------


def _access_key_patch_data(access_key):
    data = _make_data([access_key])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    data.store.name_slug_exists.return_value = False
    data.store.async_patch_access_key = AsyncMock(return_value=access_key)
    return data


async def _access_key_patch(hass, data, access_key_id, body: dict):
    view = PhoenixAdminAccessKeyView()
    view.hass = prepare_admin_hass(hass, data)
    # require_admin's wrapper forwards extras as keyword-only.
    return await view.patch(_make_admin_request(body=json.dumps(body).encode()), access_key_id=access_key_id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("payload", "status", "fragment"),
    [
        ({"expires_at": "2030-01-01"}, 400, "immutable"),
        ({"name": ""}, 400, "name is required"),
        ({"name": 5}, 400, "name is required"),
        ({"name": "no"}, 400, "3-32 characters"),
        ({"pass_through": "yes"}, 400, "pass_through must be a boolean"),
        ({"pass_through": True}, 400, "confirm_pass_through: true is required"),
        ({"pass_through": True, "confirm_pass_through": "true"}, 400, "confirm_pass_through: true is required"),
        ({"announce_all_tools": "yes"}, 400, "announce_all_tools must be a boolean"),
        ({"use_assist_exposure": "yes"}, 400, "use_assist_exposure must be a boolean"),
        ({"use_assist_exposure": True}, 400, "only valid for pass_through access keys"),
        ({"persona": "wizard"}, 400, "Unknown persona"),
        ({"cap_backup": "maybe"}, 400, "must be one of: deny, allow, confirm"),
        ({"confirm_inline_wait_seconds": 5}, 400, "must be 0 (off) or an integer from"),
        ({"confirm_inline_wait_seconds": True}, 400, "must be 0 (off) or an integer from"),
        ({"rate_limit_requests": "10"}, 400, "rate_limit_requests must be an integer"),
        ({"rate_limit_requests": True}, 400, "rate_limit_requests must be an integer"),
        ({"rate_limit_burst": -1}, 400, "rate_limit_burst must be non-negative"),
        ({"rate_limit_burst": 100_001}, 400, "must not exceed 100000"),
    ],
)
async def test_access_key_patch_rejects_invalid_values(hass, payload, status, fragment):
    access_key = _make_active_access_key(name="tok-a")
    data = _access_key_patch_data(access_key)
    resp = await _access_key_patch(hass, data, access_key.id, payload)
    assert resp.status == status, payload
    assert fragment in json.loads(resp.text)["message"], payload
    data.store.async_patch_access_key.assert_not_awaited()


@pytest.mark.asyncio
async def test_access_key_patch_unknown_access_key_is_404(hass):
    access_key = _make_active_access_key()
    data = _access_key_patch_data(access_key)
    data.store.get_access_key_by_id = MagicMock(return_value=None)
    resp = await _access_key_patch(hass, data, "ghost", {"name": "whatever"})
    assert resp.status == 404
    assert "Access key not found" in json.loads(resp.text)["message"]


@pytest.mark.asyncio
async def test_access_key_patch_confirm_mode_refused_for_a_cap_that_cannot_confirm(hass):
    """CONFIRM_AVAILABLE_CAPS is the allowlist; a cap outside it must refuse."""
    from custom_components.phoenix_mcp.const import CAPABILITY_NAMES, CONFIRM_AVAILABLE_CAPS

    non_confirmable = sorted(set(CAPABILITY_NAMES) - set(CONFIRM_AVAILABLE_CAPS))
    assert non_confirmable, "expected at least one non-confirmable capability"
    access_key = _make_active_access_key()
    data = _access_key_patch_data(access_key)
    resp = await _access_key_patch(hass, data, access_key.id, {non_confirmable[0]: "confirm"})
    assert resp.status == 400
    assert "does not support 'confirm' mode" in json.loads(resp.text)["message"]


@pytest.mark.asyncio
async def test_access_key_patch_allow_refused_for_a_confirm_only_cap(hass):
    """Allow would let an agent load code into every viewer's browser unreviewed."""
    access_key = _make_active_access_key()
    data = _access_key_patch_data(access_key)
    resp = await _access_key_patch(hass, data, access_key.id, {"cap_dashboard_resources": "allow"})
    assert resp.status == 400
    body = json.loads(resp.text)
    assert "does not support 'allow' mode" in body["message"]


@pytest.mark.asyncio
async def test_access_key_patch_use_assist_exposure_allowed_when_enabling_pass_through_together(hass):
    """The check reads the RESULTING pass_through, not just the stored one."""
    access_key = _make_active_access_key(pass_through=False)
    data = _access_key_patch_data(access_key)
    resp = await _access_key_patch(hass, data, access_key.id, {
        "pass_through": True, "confirm_pass_through": True, "use_assist_exposure": True,
    })
    assert resp.status == 200
    assert data.store.async_patch_access_key.call_args.kwargs["use_assist_exposure"] is True


@pytest.mark.asyncio
@pytest.mark.parametrize("wait", [0, MIN_CONFIRM_INLINE_WAIT_SECONDS, MAX_CONFIRM_INLINE_WAIT_SECONDS])
async def test_access_key_patch_accepts_valid_inline_wait(hass, wait):
    access_key = _make_active_access_key()
    data = _access_key_patch_data(access_key)
    resp = await _access_key_patch(hass, data, access_key.id, {"confirm_inline_wait_seconds": wait})
    assert resp.status == 200
    assert data.store.async_patch_access_key.call_args.kwargs["confirm_inline_wait_seconds"] == wait


@pytest.mark.asyncio
async def test_access_key_patch_rename_sensor_rebuild_failure_never_fails_the_patch(hass):
    """Following a rename onto the sensors is best-effort; it must not 500 the rename.

    It must also not go through the archive/create callbacks, which destroy the
    access key's entities and build new ones, changing every entity_id out from under
    whatever referred to them. The sensors are keyed on the access key id and updated in
    place.
    """
    access_key = _make_active_access_key(name="old-name")
    data = _access_key_patch_data(access_key)
    renamed = _make_active_access_key(name="new-name")
    renamed.id = access_key.id
    data.store.async_patch_access_key = AsyncMock(return_value=renamed)
    data.async_on_access_key_archived = AsyncMock()
    data.async_on_access_key_created = AsyncMock()

    with patch(
        "custom_components.phoenix_mcp.admin.access_keys.async_rename_access_key_sensors",
        AsyncMock(side_effect=RuntimeError("registry boom")),
    ) as rename:
        resp = await _access_key_patch(hass, data, access_key.id, {"name": "new-name"})

    assert resp.status == 200
    rename.assert_awaited_once()
    data.async_on_access_key_archived.assert_not_awaited()
    data.async_on_access_key_created.assert_not_awaited()


@pytest.mark.parametrize("authenticated,admin,status", [(False, True, 401), (True, False, 403)])
async def test_command_preview_requires_admin(hass, authenticated, admin, status):
    view = PhoenixAdminCommandPreviewView()
    view.hass = prepare_admin_hass(hass, _make_data())
    response = await view.post(_make_admin_request(is_admin=admin, authenticated=authenticated))
    assert response.status == status


@pytest.mark.parametrize("body", [
    {}, {"access_key_id": "t", "sentence": "x", "execute": True},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "prepare": True},
    {"access_key_id": [], "sentence": "x"}, {"access_key_id": "t", "sentence": " "},
    {"access_key_id": "t", "sentence": "x" * 513},
    {"access_key_id": "t", "sentence": "x", "language": "not-a-language"},
    {"access_key_id": "t", "sentence": "x", "references": True},
    {"access_key_id": "t", "sentence": "x", "decision": True, "references": True},
    {"access_key_id": "t", "sentence": "x", "references": 1},
    {"access_key_id": "t", "sentence": "x", "references": "true"},
    {"access_key_id": "t", "sentence": "x", "targets": True},
    {"access_key_id": "t", "sentence": "x", "batch": True},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "numeric": True},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "batch": True, "numeric": 1},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "batch": True, "numeric": "true"},
    {"access_key_id": "t", "sentence": "x", "decision": True, "batch": True},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "batch": "true"},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True, "batch": True,
     "messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": "true"},
    {"access_key_id": "t", "sentence": "x", "messages": []},
    {"access_key_id": "t", "sentence": "x", "decision": True, "messages": None},
    {"access_key_id": "t", "sentence": "x", "decision": True, "messages": [{"role": "user", "content": "x"}]},
    {"access_key_id": "t", "sentence": "x", "decision": True, "targets": True,
     "messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]},
    {"access_key_id": "t", "sentence": "x",
     "messages": [{"role": "user", "content": "x"}, {"role": "assistant", "content": "y"}]},
])
async def test_command_preview_rejects_bad_shapes(hass, body):
    view = PhoenixAdminCommandPreviewView()
    view.hass = prepare_admin_hass(hass, _make_data())
    response = await view.post(_make_admin_request(body=json.dumps(body).encode()))
    assert response.status == 400


async def test_command_preview_is_scoped_inert_and_does_not_record_voice_observation(hass, access_key_store):
    access_key, _ = await access_key_store.async_create_access_key("preview", "admin")
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView()
    view.hass = hass
    with patch("custom_components.phoenix_mcp.routing.command_routing.async_recognize", AsyncMock(return_value=None)) as recognize:
        response = await view.post(_make_admin_request(body=json.dumps({"access_key_id": access_key.id, "sentence": "hello"}).encode()))
    assert response.status == 200
    body = json.loads(response.text)
    assert body["executed"] is False
    assert body["voice_observations"]["observations"] == 0
    assert body["decision_observations"]["hybrid"] == {"evaluations": 0, "reasons": {}}
    assert body["proposal"] is None
    recognize.assert_awaited_once()
    assert access_key_store.get_pending_approvals() == []
    data.decision_shadow.observe_hybrid({"reason": "timeout"})
    summary = await view.get(_make_admin_request())
    assert json.loads(summary.text)["decision_shadow"]["hybrid"] == {
        "evaluations": 1, "reasons": {"timeout": 1},
    }


@pytest.mark.parametrize("change", [None, "context_changed", "authority_changed"])
@pytest.mark.parametrize("references", [False, True])
async def test_command_preview_context_opt_in_and_stale_disclosure(hass, access_key_store, change, references):
    access_key, _ = await access_key_store.async_create_access_key("preview_context", "admin")
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView()
    view.hass = hass
    history = [{"role": "user", "content": "private-history"}, {"role": "assistant", "content": "reply"}]
    local = {"reason": "supported", "proposal": {"intent": "HassTurnOn", "entity_ids": ["light.test"]},
             "executed": False, "elapsed_ms": 1}

    async def context(*args):
        assert args[5] == history and args[6] == local
        if change == "authority_changed":
            access_key.revoked = True
        return {"reason": change or "compatible", "decision": None, "executed": False}

    with (patch("custom_components.phoenix_mcp.admin.settings.async_evaluate_command", AsyncMock(return_value=local)),
          patch("custom_components.phoenix_mcp.admin.settings." + ("async_preview_reference" if references else
                "async_preview_context"), side_effect=context) as review,
          patch("custom_components.phoenix_mcp.admin.settings.async_preview_decision") as old_review):
        response = await view.post(_make_admin_request(body=json.dumps({
            "access_key_id": access_key.id, "sentence": "turn on Desk lamp", "decision": True, "messages": history, "references": references,
        }).encode()))
    assert response.status == 200
    review.assert_awaited_once()
    old_review.assert_not_called()
    body = json.loads(response.text)
    assert "private-history" not in response.text and body["executed"] is False
    assert body["voice_observations"]["observations"] == 0
    assert body["decision_observations"]["hybrid"]["evaluations"] == 0
    assert not access_key_store.get_pending_approvals()
    if change:
        assert body["reason"] == change and body["proposal"] is None
    if change == "authority_changed":
        assert "context_review" not in body and "light.test" not in response.text
    else:
        assert body["context_review"]["reason"] == (change or "compatible")


@pytest.mark.parametrize("change", [None, "targets_changed", "authority_changed"])
@pytest.mark.parametrize("numeric", [False, True])
async def test_command_preview_batch_is_explicit_inert_and_discards_stale_local_result(hass, access_key_store, change, numeric):
    access_key, _ = await access_key_store.async_create_access_key("preview_batch", "admin")
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView(); view.hass = hass
    local = {"reason": "supported", "proposal": {"intent": "HassTurnOn", "entity_ids": ["light.test"]},
             "executed": False, "elapsed_ms": 1}
    async def batch(*args, numeric_preview=False):
        assert args[-1] == local
        assert numeric_preview is numeric
        if change == "authority_changed": access_key.revoked = True
        return {"reason": change or "target_selected", "executed": False}
    with (patch("custom_components.phoenix_mcp.admin.settings.async_evaluate_command", AsyncMock(return_value=local)),
          patch("custom_components.phoenix_mcp.admin.settings.async_preview_batch", side_effect=batch) as review,
          patch("custom_components.phoenix_mcp.admin.settings.async_preview_decision") as old_review,
          patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp") as dispatch):
        response = await view.post(_make_admin_request(body=json.dumps({
            "access_key_id": access_key.id, "sentence": "turn on Desk lamp", "decision": True, "targets": True, "batch": True,
            **({"numeric": True} if numeric else {}),
        }).encode()))
    assert response.status == 200
    review.assert_awaited_once(); old_review.assert_not_called(); dispatch.assert_not_called()
    body = json.loads(response.text)
    assert body["executed"] is False and not data.store.get_pending_approvals()
    if change: assert body["proposal"] is None and body["reason"] == change
    if change == "authority_changed": assert "batch_review" not in body and "light.test" not in response.text


@pytest.mark.parametrize("patch_body,accepted", [
    ({"voice_agent_routing_mode": "local_shadow"}, True),
    ({"voice_agent_routing_mode": "local"}, True),
    ({"voice_agent_routing_mode": "off"}, True),
    ({"voice_agent_routing_mode": "hybrid"}, False),
    ({"voice_agent_routing_mode": []}, False),
    ({"command_routing_timeout_ms": 50}, True),
    ({"command_routing_timeout_ms": 5000}, True),
    ({"command_routing_timeout_ms": 49}, False),
    ({"command_routing_timeout_ms": 5001}, False),
    ({"command_routing_timeout_ms": True}, False),
    ({"command_routing_timeout_ms": 50.5}, False),
])
async def test_routing_settings_validation(hass, patch_body, accepted):
    from custom_components.phoenix_mcp.admin.settings import _validated_settings_patch
    data = _make_data()
    patchable, error = await _validated_settings_patch(patch_body, data, prepare_admin_hass(hass, data), "rid")
    assert (error is None) == accepted
    if accepted:
        expected = dict(patch_body)
        if patch_body.get("voice_agent_routing_mode") in ("off", "auto"):
            expected.update(decision_shadow_enabled=False, agentcli_routing_shadow_enabled=False)
        assert patchable == expected


@pytest.mark.parametrize("targets", [False, True])
async def test_command_preview_target_opt_in_and_authority_recheck(hass, access_key_store, targets):
    access_key, _ = await access_key_store.async_create_access_key("preview_targets", "admin")
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView()
    view.hass = hass
    async def decision(*args, **kwargs):
        assert kwargs["targets"] is targets
        access_key.revoked = True
        return {"reason": "observed", "target_selection": {"entity_id": "light.private"}}
    with (patch("custom_components.phoenix_mcp.routing.command_routing.async_recognize", AsyncMock(return_value=None)),
          patch("custom_components.phoenix_mcp.admin.settings.async_preview_decision", side_effect=decision) as compare):
        response = await view.post(_make_admin_request(body=json.dumps({
            "access_key_id": access_key.id, "sentence": "light up my desk", "decision": True, "targets": targets,
        }).encode()))
    compare.assert_awaited_once()
    body = json.loads(response.text)
    assert body["reason"] == "authority_changed"
    assert "decision_shadow" not in body and body["proposal"] is None
    assert "light.private" not in response.text


@pytest.mark.parametrize("language,ha_language", [("zh-Hans", "zh-CN"), ("es", "es"), ("fr", "fr")])
async def test_command_preview_passes_explicit_language_without_plan_authority(hass, access_key_store, language, ha_language):
    access_key, _ = await access_key_store.async_create_access_key("language_preview", "admin")
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView()
    view.hass = hass
    with (patch("custom_components.phoenix_mcp.routing.command_routing.async_recognize", AsyncMock(return_value=None)) as recognize,
          patch("custom_components.phoenix_mcp.admin.settings.async_preview_decision", AsyncMock(return_value={"reason": "observed"})) as decision):
        response = await view.post(_make_admin_request(body=json.dumps({
            "access_key_id": access_key.id, "sentence": "打开台灯", "language": language, "decision": True, "targets": True,
        }).encode()))
    assert response.status == 200
    recognize.assert_awaited_once_with(hass, "打开台灯", ha_language, strict=True)
    assert decision.call_args.args[4] == language
    assert decision.call_args.kwargs == {"targets": True, "ingress": "preview"}
    assert json.loads(response.text)["executed"] is False
    assert access_key_store.get_pending_approvals() == []


async def test_command_preview_accepts_complete_provider_history_only_with_opt_in(hass, access_key_store, provider_context_history):
    access_key, _ = await access_key_store.async_create_access_key('rich_preview', 'admin')
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(), audit=MagicMock())
    hass.data[DOMAIN] = data
    view = PhoenixAdminCommandPreviewView(); view.hass = hass
    body = {'access_key_id': access_key.id, 'sentence': 'turn on Desk lamp', 'messages': provider_context_history}
    local = {'reason': 'supported', 'proposal': {'intent': 'HassTurnOn', 'entity_ids': ['light.test']},
             'executed': False, 'elapsed_ms': 1}
    with (patch('custom_components.phoenix_mcp.admin.settings.async_evaluate_command', AsyncMock(return_value=local)),
          patch('custom_components.phoenix_mcp.admin.settings.async_preview_context',
                AsyncMock(return_value={'reason': 'compatible', 'executed': False, 'decision': None})) as review):
        refused = await view.post(_make_admin_request(body=json.dumps(body).encode()))
        assert refused.status == 400
        review.assert_not_called()
        response = await view.post(_make_admin_request(body=json.dumps({**body, 'decision': True}).encode()))
        assert response.status == 200 and json.loads(response.text)['executed'] is False
        assert review.await_args.args[5] == provider_context_history
        refused = await view.post(_make_admin_request(body=json.dumps({**body, 'decision': True,
            'messages': provider_context_history[:-1]}).encode()))
        assert refused.status == 400 and review.await_count == 1
    assert not access_key_store.get_pending_approvals()


@pytest.mark.parametrize('method', ['get', 'delete'])
@pytest.mark.parametrize('authenticated,admin,status', [(False, True, 401), (True, False, 403)])
async def test_routing_statistics_requires_admin(hass, method, authenticated, admin, status):
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminRoutingStatisticsView
    view = PhoenixAdminRoutingStatisticsView()
    view.hass = prepare_admin_hass(hass, _make_data())
    response = await getattr(view, method)(_make_admin_request(is_admin=admin, authenticated=authenticated))
    assert response.status == status


@pytest.mark.parametrize('body,status', [({},400), ({'surface':'chat','confirm':False},400),
    ({'surface':'external','confirm':True},400), ({'surface':'chat','confirm':True},200)])
async def test_routing_statistics_reset_is_explicit_and_surface_scoped(hass, body,status):
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminRoutingStatisticsView
    d = _make_data()
    d.routing_statistics.surfaces['voice']['outcomes']['local'] = 3
    d.routing_statistics.surfaces['chat']['outcomes']['local'] = 5
    view = PhoenixAdminRoutingStatisticsView(); view.hass = prepare_admin_hass(hass, d)
    response = await view.delete(_make_admin_request(body=json.dumps(body).encode()))
    assert response.status == status
    assert d.routing_statistics.summary()['voice']['outcomes']['local'] == 3
    assert d.routing_statistics.summary()['chat']['outcomes']['local'] == (0 if status == 200 else 5)


async def test_routing_statistics_reset_of_ai_task_leaves_voice_and_chat(hass):
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminRoutingStatisticsView
    d = _make_data()
    for surface, count in (("voice", 3), ("chat", 5), ("ai_task", 7)):
        d.routing_statistics.surfaces[surface]['outcomes']['decision'] = count
    view = PhoenixAdminRoutingStatisticsView(); view.hass = prepare_admin_hass(hass, d)
    response = await view.delete(_make_admin_request(body=json.dumps({'surface': 'ai_task', 'confirm': True}).encode()))
    assert response.status == 200
    summary = d.routing_statistics.summary()
    assert [summary[name]['outcomes']['decision'] for name in ('voice', 'chat', 'ai_task')] == [3, 5, 0]


@pytest.mark.parametrize(("view_type", "method"), [
    (PhoenixAdminVoiceAgentPipelineView, "post"),
    (PhoenixAdminAiTaskPreferredView, "get"),
    (PhoenixAdminAiTaskPreferredView, "post"),
    (PhoenixAdminAiTaskPreferredView, "delete"),
])
async def test_missing_integration_setup_returns_not_found(hass, view_type, method):
    data, _ = _settings_data([])
    view = view_type()
    view.hass = prepare_admin_hass(hass, data)
    response = await getattr(view, method)(_make_admin_request(body=b"{}"))
    assert response.status == 404
    assert json.loads(response.text)["error"] == "not_found"


@pytest.mark.asyncio
@pytest.mark.parametrize("admin,authenticated,status", [(False, True, 403), (True, False, 401)])
async def test_conversation_endpoints_require_ha_admin(hass, admin, authenticated, status):
    from custom_components.phoenix_mcp.admin.logs import (
        PhoenixAdminConversationsView, PhoenixAdminConversationView,
    )
    data = _make_data()
    for cls, method, kwargs in (
        (PhoenixAdminConversationsView, "get", {}),
        (PhoenixAdminConversationsView, "delete", {}),
        (PhoenixAdminConversationView, "get", {"entry_id": "missing"}),
    ):
        view = cls()
        view.hass = prepare_admin_hass(hass, data)
        response = await getattr(view, method)(_make_admin_request(admin, authenticated=authenticated), **kwargs)
        assert response.status == status


@pytest.mark.asyncio
async def test_conversation_admin_list_detail_clear(hass):
    from custom_components.phoenix_mcp.admin.logs import (
        PhoenixAdminConversationsView, PhoenixAdminConversationView,
    )
    from custom_components.phoenix_mcp.conversation_log import recorder
    data = _make_data()
    data.store.get_settings.return_value.conversation_log_enabled = True
    log = recorder(data)
    handle = log.begin("voice", prompt="A recorded request")
    log.finish(handle, response="A recorded response")
    view = PhoenixAdminConversationsView()
    view.hass = prepare_admin_hass(hass, data)
    response = await view.get(_make_admin_request())
    assert response.status == 200
    result = json.loads(response.text)
    assert result["total"] == 1
    assert "events" not in result["entries"][0]
    detail = PhoenixAdminConversationView()
    detail.hass = view.hass
    response = await detail.get(_make_admin_request(), entry_id=handle[1])
    assert json.loads(response.text)["response"] == "A recorded response"
    assert (await view.delete(_make_admin_request(body=b'{}'))).status == 400
    assert (await view.delete(_make_admin_request(body=b'{"confirm":true}'))).status == 200
    assert (await detail.get(_make_admin_request(), entry_id=handle[1])).status == 404


@pytest.mark.asyncio
@pytest.mark.parametrize("key,value", [("conversation_log_max_entries", 0), ("conversation_log_max_days", True),
                                        ("conversation_log_max_mb", 251), ("conversation_log_max_mb", 1.5)])
async def test_conversation_settings_reject_invalid_limits(hass, key, value):
    data = _make_data()
    view = PhoenixAdminSettingsView()
    view.hass = prepare_admin_hass(hass, data)
    response = await view.patch(_make_admin_request(body=json.dumps({key: value}).encode()))
    assert response.status == 400


@pytest.mark.asyncio
async def test_voice_preferred_post_sets_and_delete_clears(hass):
    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    change = AsyncMock(side_effect=lambda hass, data, preferred: {"pipeline_id": "pl1", "preferred": preferred})
    with patch("custom_components.phoenix_mcp.admin.settings.async_set_assist_pipeline_preferred", change):
        on = await view.post(_make_admin_request(body=b"{}"))
        off = await view.delete(_make_admin_request())
    assert (on.status, json.loads(on.text)["preferred"]) == (200, True)
    assert (off.status, json.loads(off.text)["preferred"]) == (200, False)
    assert [c.kwargs["preferred"] for c in change.call_args_list] == [True, False]


@pytest.mark.asyncio
async def test_voice_preferred_surfaces_why_it_could_not_change(hass):
    from custom_components.phoenix_mcp.voice_agent import VoicePipelineError

    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    boom = AsyncMock(side_effect=VoicePipelineError("The Phoenix MCP assistant is the only one."))
    with patch("custom_components.phoenix_mcp.admin.settings.async_set_assist_pipeline_preferred", boom):
        resp = await view.delete(_make_admin_request())
    body = json.loads(resp.text)
    assert resp.status == 400
    assert "only one" in body["message"]



def _voice_pipeline_store(*pipeline_ids: str) -> MagicMock:
    """An Assist pipeline collection holding these pipelines; the first is preferred."""
    store = MagicMock()
    store.data = {pid: SimpleNamespace(id=pid) for pid in pipeline_ids}
    store.async_get_preferred_item.return_value = pipeline_ids[0] if pipeline_ids else None
    return store


@pytest.mark.asyncio
async def test_voice_pipeline_post_not_configured_key(hass):
    """Creating the assistant before the voice agent is fully configured answers voiceAgentNotConfigured."""
    from custom_components.phoenix_mcp import voice_agent

    data, _ = _settings_data([])
    view = PhoenixAdminVoiceAgentPipelineView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    store = _voice_pipeline_store()
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        resp = await view.post(_make_admin_request(body=b"{}"))
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.voiceAgentNotConfigured"
    assert body["message"].startswith("Configure and enable the Phoenix MCP voice agent")
    store.async_create_item.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("tracked", "pipelines", "method", "key"), [
    (None, ("ha",), "post", "adminError.assistantSetupFirst"),
    ("gone", ("ha",), "post", "adminError.assistantSetupFirst"),
    ("pl1", ("pl1",), "delete", "adminError.assistantOnlyOneStaysPreferred"),
])
async def test_voice_preferred_refusal_keys(hass, tracked, pipelines, method, key):
    """The preferred-assistant route answers a message key per refusal cause."""
    from custom_components.phoenix_mcp import voice_agent

    data, holder = _settings_data([])
    holder["s"] = GlobalSettings(voice_agent_pipeline_id=tracked)
    view = PhoenixAdminVoiceAgentPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    store = _voice_pipeline_store(*pipelines)
    with patch.object(voice_agent, "_pipeline_store", return_value=store):
        resp = await getattr(view, method)(_make_admin_request(body=b"{}"))
    assert resp.status == 400
    assert json.loads(resp.text)["message_key"] == key
    store.async_set_preferred_item.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("view_cls", "target", "key"), [
    (PhoenixAdminVoiceAgentPipelineView, "async_create_assist_pipeline", "adminError.assistPipelineFailed"),
    (PhoenixAdminVoiceAgentPreferredView, "async_set_assist_pipeline_preferred", "adminError.assistantPreferredFailed"),
])
async def test_voice_routes_plain_pipeline_error_falls_back_to_route_key(hass, view_cls, target, key):
    """A VoicePipelineError with plain text keeps that text and answers the route's general key."""
    from custom_components.phoenix_mcp.voice_agent import VoicePipelineError

    data, _ = _settings_data([])
    view = view_cls()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    boom = AsyncMock(side_effect=VoicePipelineError("Something unexpected."))
    with patch(f"custom_components.phoenix_mcp.admin.settings.{target}", boom):
        resp = await view.post(_make_admin_request(body=b"{}"))
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == key
    assert body["message"] == "Something unexpected."


@pytest.mark.asyncio
async def test_ai_task_preferred_post_not_configured_key(hass):
    """Making an unloaded AI Task entity preferred answers aiTaskNotConfigured."""

    data = _make_data([])
    hass.data[DOMAIN] = data
    MockConfigEntry(domain=DOMAIN).add_to_hass(hass)
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = hass
    resp = await view.post(_make_admin_request())
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.aiTaskNotConfigured"
    assert body["message"].startswith("Set up and turn on Phoenix MCP Data Generation")


@pytest.mark.asyncio
async def test_ai_task_preferred_post_plain_setup_error_falls_back(hass):
    """An AiTaskSetupError with plain text keeps that text and answers aiTaskPreferredFailed."""
    from custom_components.phoenix_mcp.ai_task import AiTaskSetupError

    data = _make_data([])
    view = PhoenixAdminAiTaskPreferredView()
    view.hass = prepare_admin_hass(hass, data)
    _add_phoenix_entry(hass)
    with patch("custom_components.phoenix_mcp.admin.settings.set_ai_task_preferred",
               side_effect=AiTaskSetupError("Something unexpected.")):
        resp = await view.post(_make_admin_request())
    body = json.loads(resp.text)
    assert resp.status == 400
    assert body["message_key"] == "adminError.aiTaskPreferredFailed"
    assert body["message"] == "Something unexpected."


# --- the tools an access key is offered ---

def _key_with_caps(caps: dict[str, str], persona: str) -> AccessKeyRecord:
    access_key = _make_active_access_key(name=persona)
    for cap, mode in caps.items():
        setattr(access_key, cap, mode)
    access_key.persona = persona
    return access_key


async def _tools_body(hass, access_key: AccessKeyRecord | None, *, is_admin: bool = True, key_id: str = "missing"):
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyToolsView
    data = _make_data([access_key] if access_key else [])
    data.store.get_access_key_by_id = MagicMock(return_value=access_key)
    view = PhoenixAdminAccessKeyToolsView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.get(_make_admin_request(is_admin=is_admin), access_key_id=access_key.id if access_key else key_id)
    return resp, json.loads(resp.text), data


@pytest.mark.asyncio
async def test_access_key_tools_are_the_catalog_the_agent_is_offered(hass):
    from custom_components.phoenix_mcp.const import CAP_DENY, CAPABILITY_NAMES, PERSONA_POWER_USER
    from custom_components.phoenix_mcp.personas import get_persona_caps
    from custom_components.phoenix_mcp.tool_catalog import build_mcp_tool_list
    from custom_components.phoenix_mcp.tool_loading import catalog_bytes, tool_group
    counts = {}
    for persona, caps in (("custom", {cap: CAP_DENY for cap in CAPABILITY_NAMES}),
                          (PERSONA_POWER_USER, get_persona_caps(PERSONA_POWER_USER))):
        access_key = _key_with_caps(caps, persona)
        resp, body, data = await _tools_body(hass, access_key)
        catalog = build_mcp_tool_list(access_key, data)
        assert resp.status == 200 and body["persona"] == persona
        assert [tool["name"] for tool in body["tools"]] == [tool["name"] for tool in catalog]
        assert body["count"] == len(catalog) and body["catalog_bytes"] == catalog_bytes(catalog)
        assert all(tool["group"] == tool_group(tool["name"]) for tool in body["tools"])
        assert all(set(tool) == {"name", "read_only", "group"} for tool in body["tools"])
        counts[persona] = body["count"]
    # Denying every capability leaves only the reads that are always offered.
    assert 0 < counts["custom"] < counts[PERSONA_POWER_USER]
    denied = (await _tools_body(hass, _key_with_caps({cap: CAP_DENY for cap in CAPABILITY_NAMES}, "custom")))[1]
    assert all(tool["read_only"] for tool in denied["tools"])


@pytest.mark.asyncio
async def test_access_key_tools_refuse_an_unknown_key_and_a_non_admin(hass):
    resp, body, _ = await _tools_body(hass, None)
    assert resp.status == 404 and body["error"] == "not_found"
    resp, body, _ = await _tools_body(hass, _make_active_access_key(), is_admin=False)
    assert resp.status == 403 and body["error"] == "forbidden"
