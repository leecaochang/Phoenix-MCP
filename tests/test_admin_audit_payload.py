"""What an administrator write records in its audit row.

Covers the payload builders, a structural guard that every administrator audit call carries a
payload, and the rows the access key, permission, entity-hint, settings, history, assistant and
AI Task default endpoints write, read back from a real AuditLog over a real AccessKeyStore.
"""

from __future__ import annotations

import ast
import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.phoenix_mcp.admin.access_keys import (
    PhoenixAdminAccessKeyPresetsView, PhoenixAdminAccessKeyPresetView, PhoenixAdminAccessKeyRotateView,
    PhoenixAdminAccessKeysView, PhoenixAdminAccessKeyView,
)
from custom_components.phoenix_mcp.admin.audit_payload import action, changes, created, deleted
from custom_components.phoenix_mcp.admin.permissions import (
    PhoenixAdminEntityHintView, PhoenixAdminPermissionEntityView, PhoenixAdminPermissionsView,
)
from custom_components.phoenix_mcp.audit import MAX_AUDIT_PAYLOAD_BYTES, AuditLog
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.const import ACCESS_KEY_PREFIX
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter

from tests.runtime_fixtures import prepare_admin_hass

_PACKAGE = Path(__file__).resolve().parents[1] / "custom_components" / "phoenix_mcp"
# Administrator write handlers that record no row of their own, and why.
_UNAUDITED_WRITES = {
    # Each resolves through the approval helpers, whose rows carry the approval and its arguments.
    ("approvals.py", "PhoenixAdminApprovalView", "delete"),
    ("approvals.py", "PhoenixAdminApprovalApproveView", "post"),
    ("approvals.py", "PhoenixAdminApprovalRejectView", "post"),
    # A Health re-check or fix runs as the administrator's Health grant, which records the tool call.
    ("health.py", "PhoenixAdminHealthCheckView", "post"),
    ("health.py", "PhoenixAdminHealthFixView", "post"),
    ("health.py", "PhoenixAdminHealthGroupFixView", "post"),
    ("health.py", "PhoenixAdminHealthRestartView", "post"),
    # Reads that use POST for their body: nothing changes.
    ("settings.py", "PhoenixAdminCommandPreviewView", "post"),
    ("agent_chat_views.py", "PhoenixAgentCliProbeView", "post"),
    # Agent Chat turns are recorded as the chat's own tool calls.
    ("agent_chat_views.py", "PhoenixAgentCliChatView", "post"),
}


def _admin_modules() -> list[Path]:
    return sorted((_PACKAGE / "admin").glob("*.py")) + [_PACKAGE / "agent_chat_views.py"]


def _calls(tree: ast.AST) -> list[ast.Call]:
    return [node for node in ast.walk(tree) if isinstance(node, ast.Call)]


def _called_name(call: ast.Call) -> str:
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else ""


# ---- payload builders ----

def test_changes_keeps_only_values_that_changed():
    assert changes({"a": 1, "b": 2}, {"a": 1, "b": 3}) == {"changed": {"b": {"from": 2, "to": 3}}}
    assert changes({"a": 1}, {"a": 1}) == {"changed": {}}
    assert changes({"a": 1, "b": 2}, {"a": 5, "b": 3}, ("b",)) == {"changed": {"b": {"from": 2, "to": 3}}}


def test_changes_nests_like_the_object_and_shows_added_and_removed_entries():
    before = {"entities": {"light.porch": {"state": "GREEN", "hint": None}}}
    after = {"entities": {"lock.door": {"state": "RED", "hint": None}}}
    assert changes(before, after) == {"changed": {"entities": {
        "light.porch": {"state": {"from": "GREEN", "to": None}},
        "lock.door": {"state": {"from": None, "to": "RED"}},
    }}}


def test_changes_reads_a_list_of_plain_values_as_a_set():
    assert changes({"areas": ["a", "b"]}, {"areas": ["b", "c"]}) == {
        "changed": {"areas": {"added": ["c"], "removed": ["a"]}}}
    # The same members in another order is still a change, shown whole.
    assert changes({"order": [1, 2]}, {"order": [2, 1]}) == {"changed": {"order": {"from": [1, 2], "to": [2, 1]}}}


def test_a_change_too_large_for_a_row_keeps_whole_entries_and_counts_the_rest():
    after = {"entities": {f"light.lamp_{i:03d}": {"state": "GREEN"} for i in range(300)}}
    payload = changes({"entities": {}}, after, target={"id": "k"})
    kept = payload["changed"]["entities"]
    assert payload["omitted"] == 300 - len(kept) > 0
    log = AuditLog()
    log.record(request_id="r", access_key_id="admin", access_key_name="admin:u", method="PUT", resource="/x",
               outcome="allowed", client_ip="", settings=GlobalSettings(), payload=payload)
    [row] = log.query()
    assert len(row.payload) <= MAX_AUDIT_PAYLOAD_BYTES
    assert json.loads(row.payload) == payload


def test_long_values_are_shortened_before_they_are_measured():
    payload = created(name="x" * 5000, members=list(range(500)))
    assert len(payload["created"]["name"]) < 300
    assert payload["created"]["members"][-1] == "+450 more"
    assert action("rotate", {"id": "k", "name": "n"}, approvals_cancelled=2) == {
        "action": "rotate", "target": {"id": "k", "name": "n"}, "approvals_cancelled": 2}
    assert deleted(id="k", name="n") == {"deleted": {"id": "k", "name": "n"}}


# ---- every administrator write carries a payload ----

def test_every_admin_audit_call_carries_a_payload():
    missing = []
    for path in _admin_modules():
        for call in _calls(ast.parse(path.read_text())):
            name = _called_name(call)
            keywords = {k.arg: k.value for k in call.keywords}
            if name == "_audit_admin":
                payload = keywords.get("payload", call.args[4] if len(call.args) > 4 else None)
            elif name == "record" and ast.unparse(call.func).endswith("audit.record") and "admin" in ast.unparse(
                    keywords.get("access_key_id", ast.Constant(""))):
                payload = keywords.get("payload")
            else:
                continue
            if payload is None or (isinstance(payload, ast.Constant) and payload.value is None):
                missing.append(f"{path.name}:{call.lineno}")
    assert not missing, f"admin audit rows without a payload: {missing}"


def test_every_admin_write_handler_records_a_row_or_says_why_not():
    """A write handler audits in its body or in a same-module function or method it calls."""
    unaudited = []
    for path in _admin_modules():
        tree = ast.parse(path.read_text())
        functions = {node.name: node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}

        def audits(node: ast.AST, seen: set[str]) -> bool:
            for call in _calls(node):
                name = _called_name(call)
                if name in ("_audit_admin", "record") and "audit" in ast.unparse(call.func) + name:
                    return True
                if name in functions and name not in seen:
                    if audits(functions[name], seen | {name}):
                        return True
            return False

        for cls in (node for node in tree.body if isinstance(node, ast.ClassDef)):
            for method in cls.body:
                if not isinstance(method, ast.AsyncFunctionDef) or method.name not in ("post", "put", "patch", "delete"):
                    continue
                if not any("require_admin" in ast.unparse(d) for d in method.decorator_list):
                    continue
                if (path.name, cls.name, method.name) in _UNAUDITED_WRITES:
                    continue
                if not audits(method, {method.name}):
                    unaudited.append(f"{path.name}:{cls.name}.{method.name}")
    assert not unaudited, f"admin writes with no audit row: {unaudited}"


def test_the_unaudited_list_names_only_handlers_that_exist():
    found = set()
    for path in _admin_modules():
        for cls in (node for node in ast.parse(path.read_text()).body if isinstance(node, ast.ClassDef)):
            found |= {(path.name, cls.name, m.name) for m in cls.body if isinstance(m, ast.AsyncFunctionDef)}
    assert _UNAUDITED_WRITES <= found, _UNAUDITED_WRITES - found


# ---- rows the endpoints write ----

def _request(body: dict | None, method: str, path: str) -> MagicMock:
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    raw = json.dumps(body).encode() if body is not None else b""
    user = MagicMock(is_admin=True, id="admin-user-id")
    request = MagicMock()
    request.query = {}
    request.headers = {}
    request.content_length = len(raw)
    request.content = MagicMock()
    request.content.read = AsyncMock(return_value=raw)
    request.__getitem__ = MagicMock(side_effect=lambda k: user if k == KEY_HASS_USER else "rid")
    request.get = MagicMock(side_effect=lambda k, default=None: {KEY_HASS_USER: user, KEY_AUTHENTICATED: True}.get(k, default))
    request.method = method
    request.path = path
    request.remote = "127.0.0.1"
    return request


@pytest.fixture
async def env(hass, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=MagicMock(spec=RateLimiter), audit=AuditLog())
    return prepare_admin_hass(hass, data), data


async def _call(hass, view_cls, method: str, body: dict | None = None, path: str = "/x", **route):
    view = view_cls()
    view.hass = hass
    return await getattr(view, method)(_request(body, method.upper(), path), **route)


def _row(data: PhoenixData) -> dict:
    rows = data.audit.query(limit=1)
    assert rows, "no audit row"
    return json.loads(rows[0].payload)


async def _new_key(hass, data, name: str = "kitchen-tablet") -> str:
    resp = await _call(hass, PhoenixAdminAccessKeysView, "post", {"name": name, "rate_limit_requests": 30})
    assert resp.status == 201, resp.text
    return json.loads(resp.text)["id"]


async def test_access_key_creation_names_the_key_and_never_records_its_secret(env):
    hass, data = env
    resp = await _call(hass, PhoenixAdminAccessKeysView, "post", {"name": "kitchen-tablet", "rate_limit_requests": 30})
    body = json.loads(resp.text)
    row = data.audit.query(limit=1)[0]
    assert body["access_key"].startswith(ACCESS_KEY_PREFIX)
    assert body["access_key"] not in row.payload and ACCESS_KEY_PREFIX not in row.payload
    created_row = json.loads(row.payload)["created"]
    assert created_row["id"] == body["id"] and created_row["name"] == "kitchen-tablet"
    assert created_row["rate_limit_requests"] == 30 and created_row["pass_through"] is False


async def test_access_key_rotation_names_the_key_and_never_records_the_new_secret(env):
    hass, data = env
    key_id = await _new_key(hass, data)
    resp = await _call(hass, PhoenixAdminAccessKeyRotateView, "post", access_key_id=key_id)
    assert resp.status == 200
    row = data.audit.query(limit=1)[0]
    assert json.loads(resp.text)["access_key"] not in row.payload and ACCESS_KEY_PREFIX not in row.payload
    assert json.loads(row.payload) == {"action": "rotate", "target": {"id": key_id, "name": "kitchen-tablet"},
                                       "approvals_cancelled": 0}


async def test_access_key_edit_records_each_changed_field(env):
    hass, data = env
    key_id = await _new_key(hass, data)
    resp = await _call(hass, PhoenixAdminAccessKeyView, "patch",
                       {"name": "hall-tablet", "rate_limit_requests": 30, "cap_backup": "allow"}, access_key_id=key_id)
    assert resp.status == 200, resp.text
    row = _row(data)
    assert row["target"] == {"id": key_id, "name": "hall-tablet"}
    assert row["changed"]["name"] == {"from": "kitchen-tablet", "to": "hall-tablet"}
    assert row["changed"]["cap_backup"]["to"] == "allow"
    # Sent but unchanged, so not recorded.
    assert "rate_limit_requests" not in row["changed"]


async def test_preset_create_rename_and_delete_name_the_preset(env):
    hass, data = env
    await data.store.async_patch_settings(access_key_presets_enabled=True)
    key_id = await _new_key(hass, data)
    assert (await _call(hass, PhoenixAdminAccessKeyPresetsView, "post", {"name": "Away"}, access_key_id=key_id)).status == 201
    made = _row(data)["created"]
    assert made["name"] == "Away" and made["key"]["id"] == key_id
    # A new preset becomes the active one, and the active one cannot be deleted.
    assert (await _call(hass, PhoenixAdminAccessKeyPresetsView, "post", {"name": "Home"}, access_key_id=key_id)).status == 201
    await _call(hass, PhoenixAdminAccessKeyPresetView, "patch", {"name": "Holiday"},
                access_key_id=key_id, preset_id=made["id"])
    assert _row(data)["changed"] == {"name": {"from": "Away", "to": "Holiday"}}
    resp = await _call(hass, PhoenixAdminAccessKeyPresetView, "delete", access_key_id=key_id, preset_id=made["id"])
    assert resp.status == 200, resp.text
    assert _row(data)["deleted"]["name"] == "Holiday"


async def test_permission_tree_replacement_records_changed_nodes(env):
    hass, data = env
    key_id = await _new_key(hass, data)
    tree = {"domains": {"light": {"state": "GREEN"}}, "devices": {}, "entities": {"lock.door": {"state": "RED"}}}
    resp = await _call(hass, PhoenixAdminPermissionsView, "put", tree, access_key_id=key_id)
    assert resp.status == 200, resp.text
    assert _row(data)["changed"] == {
        "domains": {"light": {"state": {"from": None, "to": "GREEN"}}},
        "entities": {"lock.door": {"state": {"from": None, "to": "RED"}}},
    }


async def test_permission_node_edit_records_its_node_and_hides_entity_ids_when_names_are_off(env):
    hass, data = env
    key_id = await _new_key(hass, data)
    await _call(hass, PhoenixAdminPermissionEntityView, "patch", {"state": "YELLOW", "hint": "Porch"},
                access_key_id=key_id, node_id="light.porch")
    assert _row(data)["changed"] == {"entities": {"light.porch": {
        "state": {"from": None, "to": "YELLOW"}, "hint": {"from": None, "to": "Porch"}}}}
    await data.store.async_patch_settings(log_entity_names=False)
    await _call(hass, PhoenixAdminPermissionEntityView, "patch", {"state": "RED"},
                access_key_id=key_id, node_id="light.porch")
    row = data.audit.query(limit=1)[0]
    assert "light.porch" not in row.payload
    assert json.loads(row.payload)["changed"] == {"entities": "[redacted]"}


async def test_entity_hint_records_old_and_new_hint(env):
    hass, data = env
    await _call(hass, PhoenixAdminEntityHintView, "put", {"hint": "Front door"}, entity_id="lock.front")
    assert _row(data) == {"entity_id": "lock.front", "changed": {"hint": {"from": None, "to": "Front door"}}}
    await _call(hass, PhoenixAdminEntityHintView, "put", {"hint": None}, entity_id="lock.front")
    assert _row(data)["changed"] == {"hint": {"from": "Front door", "to": None}}


# ---- settings, history and access key actions ----

async def test_resets_clears_and_harvests_record_their_action(env):
    from custom_components.phoenix_mcp.admin.logs import PhoenixAdminConversationsView
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminCardCatalogView, PhoenixAdminRoutingStatisticsView

    hass, data = env
    resp = await _call(hass, PhoenixAdminRoutingStatisticsView, "delete", {"surface": "voice", "confirm": True})
    assert resp.status == 200, resp.text
    assert _row(data) == {"action": "reset_statistics", "surface": "voice"}
    assert (await _call(hass, PhoenixAdminConversationsView, "delete", {"confirm": True})).status == 200
    assert _row(data) == {"action": "clear_conversations"}
    resp = await _call(hass, PhoenixAdminCardCatalogView, "post", {
        "entries": [{"type": "mushroom-light-card"}, {"type": "mushroom-fan-card"}], "resource_count": 1,
        "failed_imports": [{"url": "/local/broken.js", "error": "404"}]})
    assert resp.status == 200, resp.text
    assert _row(data) == {"action": "harvest_cards", "cards": 2, "failed_imports": 1}


async def test_a_wipe_records_the_scopes_it_cleared(env):
    from custom_components.phoenix_mcp.admin.settings import PhoenixAdminWipeView

    hass, data = env
    await _new_key(hass, data)
    resp = await _call(hass, PhoenixAdminWipeView, "delete",
                       {"confirm": "WIPE", "wipe_core": True, "wipe_providers": False, "wipe_rules": False})
    assert resp.status == 204, resp.text
    assert data.store.list_access_keys() == []
    assert _row(data) == {"action": "wipe", "core": True, "providers": False, "rules": False}


async def test_revoking_and_deleting_an_archived_key_name_the_key(env):
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminArchivedAccessKeyView

    hass, data = env
    key_id = await _new_key(hass, data)
    assert (await _call(hass, PhoenixAdminAccessKeyView, "delete", access_key_id=key_id)).status == 204
    assert _row(data) == {"deleted": {"id": key_id, "name": "kitchen-tablet"}}
    assert (await _call(hass, PhoenixAdminArchivedAccessKeyView, "delete", access_key_id=key_id)).status == 204
    assert _row(data) == {"deleted": {"id": key_id, "name": "kitchen-tablet", "archived": True}}


async def test_applying_a_preset_records_the_preset_and_the_permissions_it_changed(env):
    from custom_components.phoenix_mcp.admin.access_keys import PhoenixAdminAccessKeyPresetApplyView

    hass, data = env
    await data.store.async_patch_settings(access_key_presets_enabled=True)
    key_id = await _new_key(hass, data)
    await _call(hass, PhoenixAdminAccessKeyPresetsView, "post", {"name": "Away"}, access_key_id=key_id)
    away = _row(data)["created"]["id"]
    await _call(hass, PhoenixAdminPermissionEntityView, "patch", {"state": "RED"},
                access_key_id=key_id, node_id="lock.door")
    resp = await _call(hass, PhoenixAdminAccessKeyPresetsView, "post", {"name": "Home"}, access_key_id=key_id)
    assert resp.status == 201, resp.text
    # Home holds lock.door RED; switching back to Away takes it out again.
    resp = await _call(hass, PhoenixAdminAccessKeyPresetApplyView, "post", {}, access_key_id=key_id, preset_id=away)
    assert resp.status == 200, resp.text
    row = _row(data)
    assert row["action"] == "apply_preset"
    assert row["target"] == {"id": key_id, "name": "kitchen-tablet"}
    assert row["preset"] == {"id": away, "name": "Away"}
    assert row["changed"]["permissions"]["entities"] == {"lock.door": {"state": {"from": "RED", "to": None}}}


async def test_bulk_select_records_the_selector_and_the_nodes_it_set(env):
    from homeassistant.helpers import area_registry as ar, entity_registry as er

    from custom_components.phoenix_mcp.admin.permissions import PhoenixAdminPermissionBulkSelectView

    hass, data = env
    area = ar.async_get(hass).async_create("Hall")
    entry = er.async_get(hass).async_get_or_create("light", "demo", "hall-1", suggested_object_id="hall")
    er.async_get(hass).async_update_entity(entry.entity_id, area_id=area.id)
    key_id = await _new_key(hass, data)
    resp = await _call(hass, PhoenixAdminPermissionBulkSelectView, "post",
                       {"selector_type": "area", "selector_id": area.id, "state": "GREEN"}, access_key_id=key_id)
    assert resp.status == 200, resp.text
    row = _row(data)
    assert row["target"] == {"id": key_id, "name": "kitchen-tablet"}
    assert row["selector"] == {"type": "area", "id": area.id}
    assert row["changed"]["entities"] == {entry.entity_id: {"state": {"from": None, "to": "GREEN"}}}


async def test_the_phoenix_assistant_and_its_preference_record_what_changed(env):
    from homeassistant.components.assist_pipeline.pipeline import _async_resolve_default_pipeline_settings
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.phoenix_mcp import voice_agent
    from custom_components.phoenix_mcp.admin.settings import (
        PhoenixAdminVoiceAgentPipelineView, PhoenixAdminVoiceAgentPreferredView,
    )
    from custom_components.phoenix_mcp.const import DOMAIN

    hass, data = env
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "assist_pipeline", {})
    MockConfigEntry(domain=DOMAIN, title="Phoenix MCP").add_to_hass(hass)
    store = voice_agent._pipeline_store(hass)
    pipeline = await store.async_create_item(_async_resolve_default_pipeline_settings(hass, pipeline_name="Phoenix MCP"))
    await data.store.async_patch_settings(
        voice_agent_enabled=True, voice_agent_access_key_id="k", voice_agent_provider_id="p", voice_agent_model="m",
        voice_agent_pipeline_id=pipeline.id)

    # The assistant already exists, so this makes it preferred and names it.
    assert (await _call(hass, PhoenixAdminVoiceAgentPipelineView, "post", {})).status == 200
    assert _row(data) == {"created": {"id": pipeline.id, "name": "Phoenix MCP", "preferred": True}}
    assert (await _call(hass, PhoenixAdminVoiceAgentPreferredView, "delete")).status == 200
    assert _row(data) == {"pipeline_id": pipeline.id, "changed": {"preferred": {"from": True, "to": False}}}
    assert (await _call(hass, PhoenixAdminVoiceAgentPreferredView, "post", {})).status == 200
    assert _row(data) == {"pipeline_id": pipeline.id, "changed": {"preferred": {"from": False, "to": True}}}
    assert (await _call(hass, PhoenixAdminVoiceAgentPipelineView, "delete")).status == 200
    assert _row(data) == {"deleted": {"id": pipeline.id, "kept": False}}


@pytest.mark.parametrize(("view_name", "suffix", "field", "status_name", "set_name"), [
    ("PhoenixAdminAiTaskPreferredView", "ai_task", "gen_data", "ai_task_preferred_status", "set_ai_task_preferred"),
    ("PhoenixAdminAiEvaluatePreferredView", "ai_evaluate", "evaluate", "ai_evaluate_preferred_status",
     "set_ai_evaluate_preferred"),
    ("PhoenixAdminAiImagePreferredView", "ai_image", "gen_image", "ai_image_preferred_status", "set_ai_image_preferred"),
])
async def test_an_ai_task_default_change_records_the_old_and_new_default(env, view_name, suffix, field, status_name,
                                                                         set_name):
    from unittest.mock import patch

    from homeassistant.components.ai_task.const import DATA_PREFERENCES
    from homeassistant.helpers import entity_registry as er
    from homeassistant.setup import async_setup_component
    from pytest_homeassistant.common import MockConfigEntry

    from custom_components.phoenix_mcp import ai_task
    from custom_components.phoenix_mcp.admin import settings
    from custom_components.phoenix_mcp.const import DOMAIN

    hass, data = env
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "ai_task", {})
    entry = MockConfigEntry(domain=DOMAIN, title="Phoenix MCP")
    entry.add_to_hass(hass)
    ours = er.async_get(hass).async_get_or_create("ai_task", DOMAIN, f"{entry.entry_id}_{suffix}").entity_id
    hass.states.async_set(ours, "unknown", {"friendly_name": "Phoenix MCP"})
    hass.states.async_set("ai_task.other", "unknown", {"friendly_name": "Other"})
    prefs = hass.data[DATA_PREFERENCES]
    prefs.async_set_preferences(**{f"{field}_entity_id": "ai_task.other"})

    def make_ours_default(hass, entry):
        # What the real setter does once Phoenix's entity is loaded, which needs a configured provider.
        prefs.async_set_preferences(**{f"{field}_entity_id": ours})
        return getattr(ai_task, status_name)(hass, entry)

    view = getattr(settings, view_name)
    with patch.object(settings, set_name, make_ours_default):
        assert (await _call(hass, view, "post")).status == 200
    assert _row(data) == {"changed": {f"{field}_entity_id": {"from": "ai_task.other", "to": ours},
                                      f"{field}_name": {"from": "Other", "to": "Phoenix MCP"}}}
    assert (await _call(hass, view, "delete")).status == 200
    assert _row(data) == {"changed": {f"{field}_entity_id": {"from": ours, "to": None},
                                      f"{field}_name": {"from": "Phoenix MCP", "to": None}}}
