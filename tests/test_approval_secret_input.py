"""Tests for the approver-typed value marker: what asks for a value, and what may be queued.

A request asks the approving administrator for a value only when its diff's ``approver_input``
is an object with a string ``name``; the panel applies the same test. The name labels a password
field in Review, so a request whose marker is not an identifier is refused before it is queued.
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from custom_components.phoenix_mcp.approval_secret import approver_input_error, needs_secret_value
from custom_components.phoenix_mcp.approvals import async_create_pending_approval


class _Store:
    """The part of the access key store that queuing an approval touches."""

    def __init__(self) -> None:
        self.pending: list[dict] = []
        self.async_save = AsyncMock()

    def get_pending_approvals(self) -> list[dict]:
        return self.pending

    def set_pending_approvals(self, value: list[dict]) -> None:
        self.pending = value


@pytest.mark.parametrize(("diff", "asks"), [
    ({"approver_input": {"name": "wifi_password"}}, True),
    ({"approver_input": {"name": ""}}, True),
    ({"approver_input": {}}, False),
    ({"approver_input": {"name": 7}}, False),
    ({"approver_input": ["name"]}, False),
    ({"approver_input": "wifi_password"}, False),
    ({"kind": "system_action"}, False),
    (["approver_input"], False),
    (None, False),
])
def test_only_an_object_with_a_string_name_asks_for_a_value(diff, asks):
    assert needs_secret_value(diff) is asks


@pytest.mark.parametrize("marker", [
    {"name": "wifi_password"}, {"name": "_x"}, {"name": "A" * 64}, {"name": "api_key", "extra": 1},
])
def test_an_identifier_name_is_accepted(marker):
    assert approver_input_error({"approver_input": marker}) is None


@pytest.mark.parametrize("marker", [
    {"name": ""}, {"name": "9lives"}, {"name": "A" * 65}, {"name": "type your password here"},
    {"name": "wifi\npassword"}, {"name": "wifi_password\n"}, {"name": 3}, {}, ["name"], "wifi_password", None,
])
def test_anything_else_is_refused(marker):
    assert approver_input_error({"approver_input": marker}) is not None


def test_a_diff_without_the_marker_needs_no_check():
    assert approver_input_error({"kind": "system_action"}) is None
    assert approver_input_error(None) is None


async def _queue(store: _Store, diff: dict):
    return await async_create_pending_approval(
        store, access_key_id="t1", access_key_name="alice", tool_name="restart_ha",
        cap_name="cap_restart", args={}, diff=diff, request_id="rid-1",
    )


@pytest.mark.asyncio
async def test_a_malformed_marker_is_refused_before_it_is_queued():
    store = _Store()
    with pytest.raises(ValueError, match="approver_input"):
        await _queue(store, {"kind": "system_action", "approver_input": {"name": "Enter the admin password"}})
    assert store.pending == []
    store.async_save.assert_not_awaited()


@pytest.mark.asyncio
async def test_a_well_formed_marker_is_queued_and_still_asks():
    store = _Store()
    record = await _queue(store, {"kind": "system_action", "approver_input": {"name": "wifi_password"}})
    assert needs_secret_value(record.diff)
    assert store.pending[0]["diff"]["approver_input"] == {"name": "wifi_password"}
