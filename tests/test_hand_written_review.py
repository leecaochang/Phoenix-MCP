"""A hand-written change an edition's authoring hook admits only after a person reviews it.

The hook answers HAND_WRITTEN_REVIEW. The authoring tools then send the change for approval even
with their capability at Allow, write it once approved, and leave the file alone on rejection or
when nobody approves. The review belongs to that one call: the next call runs as its capability
says.

The real authoring tools, Confirm gate and approved executor run against a temporary configuration
tree; only the edition's hook is a stand-in.
"""

from __future__ import annotations

import asyncio
import dataclasses
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import yaml
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import yaml_includes as yi
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionTree
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.request_authority import (
    RequestAuthority, _approved_exec_ctx, request_authority,
)
from custom_components.phoenix_mcp.tool_common import hand_written_review
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools.authoring import _execute_edit_script
from custom_components.phoenix_mcp.version_store import VersionStore

pytestmark = pytest.mark.usefixtures("immediate_authoring_observation")

LAYOUT = "script: !include my_scripts.yaml\n"
SCRIPTS = "hello:\n  alias: Hello\n  sequence: []\n"
REVIEW = "Changing hand-written script YAML needs a person's approval."


class _ReviewingHook:
    """Admits a hand-written entry once a person approved the call; before that asks for review."""

    def admit_hand_written(self, located, domain, config_dir, refusal):
        if _approved_exec_ctx.get():
            return None
        return yi.OpResult(ok=False, error_kind=yi.HAND_WRITTEN_REVIEW, message=REVIEW)

    def hand_written_create_target(self, layout, domain, refusal):
        return refusal


@pytest.fixture
def hook():
    with patch.object(yi, "EDITION", dataclasses.replace(yi.EDITION, authoring=_ReviewingHook())):
        yield


@pytest.fixture
def env(hass: HomeAssistant, tmp_path, hook):
    hass.config.config_dir = str(tmp_path)
    hass.services.async_register("script", "reload", lambda call: None)
    (tmp_path / "configuration.yaml").write_text(LAYOUT)
    (tmp_path / "my_scripts.yaml").write_text(SCRIPTS)
    (tmp_path / "scripts.yaml").write_text("{}\n")
    return tmp_path


def _key(**caps) -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash=uuid.uuid4().hex, created_at=utcnow(),
                           created_by="u", permissions=PermissionTree(domains={}), **caps)


def _admit(hass: HomeAssistant, key: AccessKeyRecord) -> tuple[PhoenixData, list]:
    """A runtime that knows the key and keeps pending approvals; this task admitted as the key."""
    pending: list = []
    store = MagicMock()
    store.get_access_key_by_hash.side_effect = lambda key_hash, **_: key if key_hash == key.access_key_hash else None
    store.get_settings.return_value.kill_switch = False
    store.get_settings.return_value.mesa_mode = "off"
    store.get_settings.return_value.notify_on_approval = False
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda approvals: pending.__setitem__(slice(None), approvals)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    data = PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore(), mesa=None)
    hass.data[DOMAIN] = data
    request_authority.set(RequestAuthority(hass, data, key.id, key.access_key_hash))
    return data, pending


def _edit(alias: str = "Approved") -> dict:
    return {"script_id": "hello", "config": {"alias": alias, "sequence": []},
            "expected_hash": content_hash({"alias": "Hello", "sequence": []})}


@pytest.mark.parametrize("tool", ["edit_script", "delete_script"])
async def test_an_allowed_change_is_sent_for_review_then_written(hass, env, tool):
    # Built when the test runs: the hash is keyed per run, so one computed at collection can go stale.
    args = _edit() if tool == "edit_script" else {"script_id": "hello"}
    key = _key(cap_script_write="allow")
    data, pending = _admit(hass, key)
    content, outcome, _ = await _call_tool(tool, dict(args), key, hass, data)
    assert outcome == "pending_approval", content
    assert (env / "my_scripts.yaml").read_text() == SCRIPTS
    _content, outcome, _ = await async_execute_approved_tool(tool, pending[0]["args"], key, hass, data)
    assert outcome == "allowed"
    written = yaml.safe_load((env / "my_scripts.yaml").read_text()) or {}
    assert written == ({} if tool == "delete_script" else {"hello": {"alias": "Approved", "sequence": []}})


async def test_without_an_approval_the_write_is_refused(hass, env):
    key = _key(cap_script_write="allow")
    data, _pending = _admit(hass, key)
    content, outcome, _ = await _execute_edit_script(_edit(), key, hass, data)
    assert outcome != "allowed" and REVIEW in content["content"][0]["text"]
    assert (env / "my_scripts.yaml").read_text() == SCRIPTS


async def test_the_review_belongs_to_one_call(hass, env):
    key = _key(cap_script_write="allow")
    data, pending = _admit(hass, key)
    await _call_tool("edit_script", _edit(), key, hass, data)
    assert len(pending) == 1
    assert hand_written_review.get() is False
    (env / "configuration.yaml").write_text("script: !include scripts.yaml\n")
    _content, outcome, _ = await _call_tool("create_script", {
        "script_id": "editor_one", "config": {"alias": "Editor", "sequence": []}}, key, hass, data)
    assert outcome == "allowed" and len(pending) == 1, (outcome, _content)


async def test_a_review_left_by_a_refused_call_does_not_reach_the_next(hass, env):
    key = _key(cap_script_write="allow")
    data, pending = _admit(hass, key)
    (env / "configuration.yaml").write_text("script: !include scripts.yaml\n")
    hand_written_review.set(True)
    _content, outcome, _ = await _call_tool("create_script", {
        "script_id": "editor_one", "config": {"alias": "Editor", "sequence": []}}, key, hass, data)
    assert outcome == "allowed" and pending == [], (outcome, _content)


def test_the_precheck_reports_the_hook_verdict(env):
    op = yi.write_target_refusal(str(env), "script", "hello", create=False)
    assert op is not None and op.error_kind == yi.HAND_WRITTEN_REVIEW


def test_without_a_hook_a_hand_written_entry_is_refused(tmp_path):
    (tmp_path / "configuration.yaml").write_text(LAYOUT)
    (tmp_path / "my_scripts.yaml").write_text(SCRIPTS)
    op = yi.write_target_refusal(str(tmp_path), "script", "hello", create=False)
    assert op is not None and op.error_kind == "refused"
