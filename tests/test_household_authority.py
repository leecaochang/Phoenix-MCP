"""Exercise HA household identity at dispatch, waits and saved approval execution."""
from __future__ import annotations

import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp.test_utils import make_mocked_request
import pytest
from homeassistant.auth.const import GROUP_ID_READ_ONLY, GROUP_ID_USER
from homeassistant.components.http.const import KEY_HASS_USER
from homeassistant.core import Context
from homeassistant.helpers import llm
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.service import async_register_admin_service, async_set_service_schema
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import ai_task, assist_api, tool_dispatch, voice_agent
from custom_components.phoenix_mcp.tools import logs as logs_tools
from custom_components.phoenix_mcp.tools import service as service_tools
from custom_components.phoenix_mcp.admin.approvals import _approve_approval
from custom_components.phoenix_mcp.approvals import async_create_pending_approval, get_approval
from custom_components.phoenix_mcp.approval_targets import bind_targets
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import CAPABILITY_NAMES, CONFIRM_ONLY_CAPS, DOMAIN, HOUSEHOLD_CAPABILITIES
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.capability import effective_cap
from custom_components.phoenix_mcp.household_authority import household_authority, household_scope
from custom_components.phoenix_mcp.policy_engine import Permission, resolve, resolve_registry_access
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.request_authority import AuthorityChangedError, check_request_authority
from custom_components.phoenix_mcp.access_key_store import PermissionNode, AccessKeyStore
from tests.runtime_fixtures import patch_readers, assist_result_parts


async def _environment(hass):
    store = AccessKeyStore(hass, AsyncMock())
    access_key, _ = await store.async_create_access_key("household", "admin", rate_limit_requests=0)
    access_key.pass_through = True
    for cap in CAPABILITY_NAMES:
        setattr(access_key, cap, "allow")
    # Exercise household authority with an explicit supported MESA mode; an
    # unavailable advisory runtime would otherwise refuse every service call.
    await store.async_patch_settings(mesa_mode="off")
    data = PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog())
    hass.data[DOMAIN] = data
    return data, access_key


def _context(user_id):
    return llm.LLMContext(platform="conversation", context=Context(user_id=user_id),
                          language="en", assistant="conversation", device_id=None)


@pytest.mark.parametrize("identity", ["admin", "user", "unknown"])
@pytest.mark.parametrize("pass_through", [False, True])
async def test_household_caps_intersect_access_key_even_in_pass_through(hass, hass_admin_user, identity, pass_through):
    assert HOUSEHOLD_CAPABILITIES == {
        "cap_search", "cap_physical_control", "cap_broadcast", "cap_service_response", "cap_registry_read",
    }
    _, access_key = await _environment(hass)
    access_key.pass_through = pass_through
    user = hass_admin_user if identity == "admin" else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    context = Context(user_id=user.id) if identity != "unknown" else None
    async with household_scope(hass, context):
        for cap in CAPABILITY_NAMES:
            permitted = identity == "admin" or cap in HOUSEHOLD_CAPABILITIES
            allowed = "confirm" if cap in CONFIRM_ONLY_CAPS else "allow"
            assert effective_cap(access_key, cap) == (allowed if permitted else "deny"), cap
        access_key.cap_physical_control = "confirm"
        assert effective_cap(access_key, "cap_physical_control") == "confirm"
    assert household_authority.get() is None


@pytest.mark.parametrize("resolver", [resolve, resolve_registry_access])
@pytest.mark.parametrize("group,expected", [(GROUP_ID_USER, Permission.WRITE), (GROUP_ID_READ_ONLY, Permission.READ), (None, Permission.NO_ACCESS)])
async def test_user_entity_permissions_intersect_phoenix_grants(hass, hass_admin_user, resolver, group, expected):
    _, access_key = await _environment(hass)
    user = await hass.auth.async_create_user("member", group_ids=[group] if group else [])
    assert not user.is_admin
    hass.states.async_set("light.household", "off")
    async with household_scope(hass, Context(user_id=user.id)):
        assert resolver("LIGHT.Household", access_key, hass) == expected


@pytest.mark.parametrize("identity", ["admin", "user", "unknown"])
async def test_assist_gate_and_audit_use_requesting_user(hass, hass_admin_user, identity):
    data, access_key = await _environment(hass)
    user = hass_admin_user if identity == "admin" else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    # Assist builds tools only for the bound access key.
    await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id)
    tool = assist_api.PhoenixAssistTool("get_logs", "", {}, access_key.id)
    downstream = AsyncMock(return_value=({"content": [{"type": "text", "text": "private-log-fixture"}]}, "allowed", "get_logs"))
    # Keep the owning capability gate, replace only the admin-only backend read.
    with patch.object(logs_tools, "_tool_log_query", downstream):
        result, error = assist_result_parts(await tool.async_call(
            hass, llm.ToolInput(tool_name="get_logs", tool_args={}), _context(user.id if identity != "unknown" else None)))
    if identity == "admin":
        assert "private-log-fixture" in json.dumps(result)
        # The recorded call reads once for the agent, and once more for the Conversation Log's operator copy.
        assert downstream.await_count in (1, 2)
    else:
        assert "private-log-fixture" not in json.dumps(result)
        assert result.get("error")
        assert error is not False
        downstream.assert_not_awaited()
    row = data.audit.query()[-1]
    assert row.ha_user_id == (user.id if identity != "unknown" else None)
    assert row.client_ip == "assist"


async def test_assist_listing_withholds_admin_tools_for_regular_user(hass, hass_admin_user):
    data, access_key = await _environment(hass)
    await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    api = assist_api.PhoenixAssistAPI(hass, data)
    member = await api.async_get_api_instance(_context(user.id))
    admin = await api.async_get_api_instance(_context(hass_admin_user.id))
    member_names = {t.name for t in member.tools}
    assert {"get_state", "call_service"} <= member_names
    assert "get_logs" not in member_names and "get_config" not in member_names
    assert "get_logs" in {t.name for t in admin.tools}


@pytest.mark.parametrize("identity", ["admin", "user", "unknown"])
@pytest.mark.parametrize("announce_all", [False, True])
async def test_shared_access_key_history_requires_household_admin(hass, hass_admin_user, identity, announce_all):
    data, access_key = await _environment(hass)
    access_key.announce_all_tools = announce_all
    await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id)
    user = hass_admin_user if identity == "admin" else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    context = _context(user.id if identity != "unknown" else None)
    data.audit.record(request_id="private", access_key_id=access_key.id, access_key_name=access_key.name,
                      method="edit_blueprint", resource="blueprint:private-path", outcome="allowed", client_ip="external",
                      settings=data.store.get_settings())
    record = await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
        tool_name="restart_ha", cap_name="cap_restart", args={}, diff={}, request_id="external", client_ip="external")
    api = await assist_api.PhoenixAssistAPI(hass, data).async_get_api_instance(context)
    restricted = {"get_audit_summary", "get_approval_status", "wait_for_approval"}
    assert restricted.intersection(tool.name for tool in api.tools) == (restricted if identity == "admin" else set())
    for name, args in (("get_audit_summary", {}), ("get_approval_status", {}),
                       ("get_approval_status", {"approval_id": record.id}),
                       ("wait_for_approval", {"approval_ids": ["missing"]})):
        tool = assist_api.PhoenixAssistTool(name, "", {}, access_key.id)
        result, error = assist_result_parts(
            await tool.async_call(hass, llm.ToolInput(tool_name=name, tool_args=args), context))
        if identity != "admin":
            assert result == {"error": "Forbidden."}
            assert error is not False
        elif name == "get_audit_summary":
            assert "private-path" in json.dumps(result)
        elif name == "get_approval_status":
            assert record.id in json.dumps(result)


@pytest.mark.parametrize("unavailable", ["removed_user", "inactive_user", "kill_switch"])
async def test_assist_unavailable_turn_has_no_tools_and_an_accurate_prompt(hass, hass_admin_user, unavailable):
    data, access_key = await _environment(hass)
    await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    if unavailable == "removed_user":
        await hass.auth.async_remove_user(user)
    elif unavailable == "inactive_user":
        await hass.auth.async_deactivate_user(user)
    else:
        await data.store.async_patch_settings(kill_switch=True)
    instance = await assist_api.PhoenixAssistAPI(hass, data).async_get_api_instance(_context(user.id))
    assert instance.tools == []
    assert "currently bound" not in instance.api_prompt
    assert ("disabled" if unavailable == "kill_switch" else "user is no longer available") in instance.api_prompt


@pytest.mark.parametrize("change", ["remove", "deactivate", "demote"])
async def test_household_identity_change_during_wait_stops_disclosure(hass, hass_admin_user, change):
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    async with household_scope(hass, Context(user_id=user.id)) as authority:
        if change == "remove":
            await hass.auth.async_remove_user(user)
        elif change == "deactivate":
            await hass.auth.async_deactivate_user(user)
        else:
            await hass.auth.async_update_user(user, group_ids=[GROUP_ID_READ_ONLY])
        await hass.async_block_till_done()
        with pytest.raises(AuthorityChangedError):
            check_request_authority()
    with pytest.raises(AuthorityChangedError):
        authority.check()


async def test_deleted_id_never_degrades_to_unknown_satellite_authority(hass):
    async with household_scope(hass, Context(user_id="missing-user")):
        with pytest.raises(AuthorityChangedError):
            check_request_authority()


async def test_approval_rechecks_original_user_after_admin_accepts(hass, hass_admin_user):
    data, access_key = await _environment(hass)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    entity = er.async_get(hass).async_get_or_create("light", "test", "household")
    hass.states.async_set(entity.entity_id, "off")
    effects = []
    async def service(call):
        effects.append(call)
    hass.services.async_register("light", "turn_on", service)
    async with household_scope(hass, Context(user_id=user.id)):
        record = await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="call_service", cap_name="cap_physical_control",
            args=bind_targets({"domain": "light", "service": "turn_on", "entity_id": entity.entity_id}, [entity.entity_id], hass),
            diff={}, request_id="origin", client_ip="assist")
    assert get_approval(data.store, record.id).ha_user_id == user.id
    await hass.auth.async_update_user(user, group_ids=[GROUP_ID_READ_ONLY])
    await hass.async_block_till_done()
    request = make_mocked_request("POST", "/approve")
    request[KEY_HASS_USER] = hass_admin_user
    request["phoenix_mcp_rid"] = "accept"
    response = await _approve_approval(hass, request, record.id)
    assert response.status == 200
    assert effects == []
    assert get_approval(data.store, record.id).status == "failed"


@pytest.mark.parametrize("identity", ["admin", "user", "unknown", "bearer"])
@pytest.mark.parametrize("admin_only", [False, True])
@pytest.mark.parametrize("pass_through", [False, True])
async def test_service_authority_uses_native_admin_registration(
    hass, hass_admin_user, identity, admin_only, pass_through,
):
    data, access_key = await _environment(hass)
    access_key.pass_through = pass_through
    entity = er.async_get(hass).async_get_or_create("light", "test", "household")
    access_key.permissions.entities[entity.entity_id] = PermissionNode(state="GREEN")
    hass.states.async_set(entity.entity_id, "off")
    effects = []
    async def service(call):
        effects.append(call.context.user_id)
    register = async_register_admin_service if admin_only else hass.services.async_register
    if admin_only:
        register(hass, "light", "household_effect", service, schema=None)
    else:
        register("light", "household_effect", service)
    async_set_service_schema(hass, "light", "household_effect", {"target": {"entity": {"domain": "light"}}})
    user = hass_admin_user if identity == "admin" else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    args = {"service": {"domain": "light", "name": "household_effect"},
            "targets": [{"kind": "entity", "ids": [entity.entity_id]}]}
    if identity == "bearer":
        result, outcome, _ = await service_tools._tool_call_service(args, access_key, hass, data)
    else:
        await data.store.async_patch_settings(assist_bound_access_key_id=access_key.id)
        tool = assist_api.PhoenixAssistTool("call_service", "", {}, access_key.id)
        result, _error = assist_result_parts(await tool.async_call(
            hass, llm.ToolInput(tool_name="call_service", tool_args=args),
            _context(user.id if identity != "unknown" else None)))
        outcome = data.audit.query()[-1].outcome
    permitted = not admin_only or identity in {"admin", "bearer"}
    assert outcome == ("allowed" if permitted else "denied"), result
    assert effects == ([user.id if identity in {"admin", "user"} else None] if permitted else [])


@pytest.mark.parametrize("native_tool,domain,service_name", [
    ("turn", "light", "turn_on"),
    ("volume", "media_player", "volume_set"),
    ("timers", "timer", "cancel"),
    ("broadcast", "assist_satellite", "announce"),
])
@pytest.mark.parametrize("identity,admin_only", [("user", False), ("unknown", True)])
async def test_native_actions_preserve_household_service_authority(
    hass, native_tool, domain, service_name, identity, admin_only,
):
    from custom_components.phoenix_mcp.const import ANNOUNCE_BIT
    from custom_components.phoenix_mcp.tools import native

    data, access_key = await _environment(hass)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    entity = er.async_get(hass).async_get_or_create(domain, "test", "household", original_name="Household")
    hass.states.async_set(entity.entity_id, "off", {
        "friendly_name": "Household", "volume_level": 0.2, "supported_features": ANNOUNCE_BIT,
    })
    effects = []
    async def service(call):
        effects.append(call.context)
    if admin_only:
        async_register_admin_service(hass, domain, service_name, service, schema=None)
    else:
        hass.services.async_register(domain, service_name, service)
    context = Context(user_id=user.id if identity == "user" else None)
    async with household_scope(hass, context):
        if native_tool == "turn":
            result, outcome, _ = await native._tool_intent_action(
                "HassTurnOn", domain, service_name, {}, [entity.entity_id], hass, access_key)
        elif native_tool == "volume":
            result, outcome, _ = await native._tool_hass_set_volume_relative(
                {"name": "Household", "volume_step": 10}, access_key, hass, data)
        elif native_tool == "timers":
            result, outcome, _ = await native._tool_hass_cancel_all_timers({}, access_key, hass)
        else:
            result, outcome, _ = await native._tool_hass_broadcast({"message": "hello"}, access_key, hass)
    assert outcome == ("denied" if admin_only else "allowed"), result
    assert effects == ([] if admin_only else [context])


@pytest.mark.parametrize("native_tool", [False, True])
async def test_service_registration_change_after_gate_cannot_gain_system_authority(hass, native_tool):
    from custom_components.phoenix_mcp.tools import native

    data, access_key = await _environment(hass)
    entity = er.async_get(hass).async_get_or_create("light", "test", "household")
    hass.states.async_set(entity.entity_id, "off")
    effects = []
    async def service(call):
        effects.append(call)
    hass.services.async_register("light", "turn_on", service)
    module = native if native_tool else service_tools
    gate_name = "_rule_gate_native" if native_tool else "async_apply_rules_to_call"
    original_gate = getattr(module, gate_name)
    async def gate(*args, **kwargs):
        result = await original_gate(*args, **kwargs)
        async_register_admin_service(hass, "light", "turn_on", service, schema=None)
        return result
    async with household_scope(hass, Context()):
        with patch.object(module, gate_name, side_effect=gate):
            if native_tool:
                result, outcome, _ = await native._tool_intent_action(
                    "HassTurnOn", "light", "turn_on", {}, [entity.entity_id], hass, access_key)
            else:
                result, outcome, _ = await service_tools._execute_call_service(
                    {"domain": "light", "service": "turn_on", "entity_id": entity.entity_id}, access_key, hass, data)
    assert outcome == "denied", result
    assert effects == []


@pytest.mark.parametrize("change", ["remove", "deactivate"])
async def test_inactive_household_approval_is_a_known_refusal(hass, hass_admin_user, change, caplog):
    from custom_components.phoenix_mcp.approvals import async_prune_terminal_approvals
    from custom_components.phoenix_mcp.const import APPROVAL_PAYLOAD_RETENTION_SECONDS

    data, access_key = await _environment(hass)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    async with household_scope(hass, Context(user_id=user.id)):
        record = await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="call_service", cap_name="cap_physical_control", args={"private": "marker"},
            diff={}, request_id="origin", client_ip="assist")
    if change == "remove":
        await hass.auth.async_remove_user(user)
    else:
        await hass.auth.async_deactivate_user(user)
    request = make_mocked_request("POST", "/approve")
    request[KEY_HASS_USER] = hass_admin_user
    request["phoenix_mcp_rid"] = "accept"
    with patch("custom_components.phoenix_mcp.admin.approvals.async_execute_approved_tool", AsyncMock()) as execute:
        response = await _approve_approval(hass, request, record.id)
    execute.assert_not_awaited()
    assert response.status == 200
    saved = get_approval(data.store, record.id)
    assert saved.status == "failed"
    assert saved.closure_reason == "execution_failed"
    assert saved.execution_started_at is None
    assert saved.result["refused_before_write"] is True  # an Agent Chat turn can continue
    assert saved.result["outcome"] == "denied"
    assert "No action was dispatched" in response.text
    assert "may have" not in response.text
    assert "Approval execution failed" not in caplog.text
    assert record.id not in data.approvals_in_progress
    later = utcnow() + timedelta(seconds=APPROVAL_PAYLOAD_RETENTION_SECONDS + 1)
    with patch("custom_components.phoenix_mcp.approvals.utcnow", return_value=later):
        await async_prune_terminal_approvals(data.store)
    assert get_approval(data.store, record.id).args == {}


@pytest.mark.parametrize("identity", ["admin", "user", "unknown"])
async def test_approval_keeps_original_identity_at_native_admin_service(hass, hass_admin_user, identity):
    data, access_key = await _environment(hass)
    user = hass_admin_user if identity == "admin" else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    entity = er.async_get(hass).async_get_or_create("light", "test", "household")
    hass.states.async_set(entity.entity_id, "off")
    effects = []
    async def service(call):
        effects.append(call.context.user_id)
    async_register_admin_service(hass, "light", "turn_on", service, schema=None)
    async with household_scope(hass, Context(user_id=user.id if identity != "unknown" else None)):
        record = await async_create_pending_approval(data.store, access_key_id=access_key.id, access_key_name=access_key.name,
            tool_name="call_service", cap_name="cap_physical_control",
            args=bind_targets({"domain": "light", "service": "turn_on", "entity_id": entity.entity_id}, [entity.entity_id], hass),
            diff={}, request_id="origin", client_ip="assist")
    request = make_mocked_request("POST", "/approve")
    request[KEY_HASS_USER] = hass_admin_user
    request["phoenix_mcp_rid"] = "accept"
    response = await _approve_approval(hass, request, record.id)
    assert response.status == 200
    assert effects == ([user.id] if identity == "admin" else []), response.text
    assert get_approval(data.store, record.id).status == ("approved" if identity == "admin" else "failed")


@pytest.mark.parametrize("ingress", ["voice", "ai_task"])
async def test_owned_provider_loop_keeps_household_restriction(hass, hass_admin_user, ingress):
    data, access_key = await _environment(hass)
    user = await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    await data.store.async_patch_settings(voice_agent_enabled=True, voice_agent_access_key_id=access_key.id,
        voice_agent_provider_id="provider", voice_agent_model="model", ai_task_enabled=True,
        ai_task_access_key_id=access_key.id, ai_task_provider_id="provider", ai_task_model="model")
    cfg = SimpleNamespace(model="model")
    secret_store = MagicMock()
    secret_store.resolve.return_value = cfg
    async def run(*args, **kwargs):
        response, _, _, outcome = await tool_dispatch._dispatch_mcp("tools/call", "tool", {"name": "get_logs", "arguments": {}}, access_key, hass, data, ingress, "")
        assert outcome == "denied"
        assert response["result"]["isError"]
        assert household_authority.get().user_id == (user.id if ingress == "voice" else None)
        return "denied"
    module = voice_agent if ingress == "voice" else ai_task
    loop = "async_run_voice_turn" if ingress == "voice" else "async_run_ai_task"
    with patch_readers("custom_components.phoenix_mcp.llm.accounts._get_secret_store", AsyncMock(return_value=secret_store)), \
         patch_readers("custom_components.phoenix_mcp.llm.factory.build_provider", return_value=MagicMock()), \
         patch("custom_components.phoenix_mcp."+("voice_agent." if ingress == "voice" else "ai_task.")+loop, side_effect=run), \
         patch.object(module, "async_get_clientsession", return_value=MagicMock()):
        if ingress == "voice":
            assert await module.async_voice_answer(hass, data, "read logs", context=Context(user_id=user.id)) == "denied"
        else:
            assert await module.async_generate_ai_task_data(hass, data, "read logs", None) == "denied"


@pytest.mark.parametrize("admin", [False, True])
async def test_conversation_agent_carries_real_ha_context_into_household_scope(hass, hass_admin_user, admin):
    from homeassistant.components.conversation import ConversationInput

    data, access_key = await _environment(hass)
    user = hass_admin_user if admin else await hass.auth.async_create_user("member", group_ids=[GROUP_ID_USER])
    seen = []

    async def answer(*args, **kwargs):
        authority = household_authority.get()
        seen.append((authority.user_id, effective_cap(access_key, "cap_log_read")))
        return "Ready"

    user_input = ConversationInput(text="Read", context=Context(user_id=user.id),
        conversation_id=None, device_id=None, satellite_id=None, language="en", agent_id=DOMAIN)
    with patch.object(voice_agent, "_async_voice_answer", answer):
        await voice_agent.PhoenixConversationAgent(hass, data).async_process(user_input)
    assert seen == [(user.id, "allow" if admin else "deny")]
    assert household_authority.get() is None


async def test_ai_task_reads_the_requesting_user_from_its_own_chat_session(hass, hass_admin_user):
    """The session is local to the call, unlike the context slot overlapping tasks share."""
    from dataclasses import fields

    from homeassistant.helpers import chat_session

    from custom_components.phoenix_mcp.ai_task import _task_user_id

    assert _task_user_id() is None
    if "user_id" not in {field.name for field in fields(chat_session.ChatSession)}:
        # Releases before this field name no user, which the reader treats as household.
        token = chat_session.current_session.set(chat_session.ChatSession("conversation"))
        try:
            assert _task_user_id() is None
        finally:
            chat_session.current_session.reset(token)
        return
    session = chat_session.ChatSession("conversation", user_id=hass_admin_user.id)
    token = chat_session.current_session.set(session)
    try:
        assert _task_user_id() == hass_admin_user.id
    finally:
        chat_session.current_session.reset(token)
    token = chat_session.current_session.set(chat_session.ChatSession("automation"))
    try:
        assert _task_user_id() is None
    finally:
        chat_session.current_session.reset(token)


async def test_ai_task_intersects_the_key_with_the_requesting_user(hass, hass_read_only_user):
    from custom_components.phoenix_mcp import ai_task
    from custom_components.phoenix_mcp.household_authority import household_authority

    seen = []

    async def generate(*_args, **_kwargs):
        seen.append(household_authority.get().user)
        return "ok"

    with patch.object(ai_task, "_async_generate_ai_task_data", side_effect=generate):
        data = SimpleNamespace(conversations=None, store=MagicMock())
        assert await ai_task.async_generate_ai_task_data(
            hass, data, "read", None, user_id=hass_read_only_user.id) == "ok"
        assert await ai_task.async_generate_ai_task_data(hass, data, "read", None) == "ok"
    assert seen[0].id == hass_read_only_user.id and seen[1] is None
