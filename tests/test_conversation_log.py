"""Conversation privacy, isolation, retention and real dispatch integration."""

import asyncio
from copy import deepcopy
from datetime import timedelta
import json
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import conversation_log as history
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import CONVERSATION_LOG_MAX_DEPTH, CONVERSATION_LOG_SCAN_BYTES, DOMAIN, HEALTH_CLIENT_IP, TIME_CONTEXT_LEAD
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.access_key_store import GlobalSettings, AccessKeyRecord, AccessKeyStore


@pytest.fixture
def conversation_data(hass):
    access_key = AccessKeyRecord(id="test-id", name="test-client", access_key_hash="hash", created_at=utcnow(),
                        created_by="test-admin", pass_through=True)
    store = MagicMock(spec=AccessKeyStore)
    store.get_settings.return_value = GlobalSettings(conversation_log_enabled=True)
    store.get_access_key_by_id.return_value = access_key
    store.get_access_key_by_hash.return_value = access_key
    store.get_pending_approvals.return_value = []
    store.get_entity_hints.return_value = {}
    data = PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog(), hass=hass)
    hass.data[DOMAIN] = data
    yield data, access_key
    if data.sensor_flush_cancel is not None:
        data.sensor_flush_cancel()


def only(log):
    rows = log.query()["entries"]
    assert len(rows) == 1
    return log.detail(rows[0]["id"])


@pytest.mark.parametrize("value,secret", [
    ({"nested": {"password": "canary-one"}}, "canary-one"),
    ('{"api_key":"canary-two"}', "canary-two"),
    ("My password is canary-three", "canary-three"),
    ("Authorization: Bearer canary-four", "canary-four"),
    ({"https://canary-five:password@example.test/?token=canary-six": "ok"}, "canary-five"),
    ("sk-proj-abcdefghijklmnopqrstuvwx", "abcdefghijklmnopqrstuvwx"),
    ("private_key: -----BEGIN PRIVATE KEY-----\ncanary-seven\n-----END PRIVATE KEY-----", "canary-seven"),
])
def test_secret_redaction_including_keys_and_free_text(value, secret):
    result = history.sanitized(value, max_bytes=100000)
    assert secret not in json.dumps(result)


def test_media_and_private_fields_are_not_retained():
    result = history.sanitized({"image": {"type": "image", "mimeType": "image/png", "data": "canary-image"},
                                "text": "![a](data:image/png;base64,canary-binary)",
                                "_authority": "canary-authority"}, max_bytes=100000)
    assert "canary" not in json.dumps(result)
    assert result["image"]["mime_type"] == "image/png"


@pytest.mark.parametrize("domain", ["lock", ["light", "lock"], ["alarm_control_panel"]])
def test_an_alarm_or_lock_domain_guards_codes_beside_and_below_it(domain):
    result = history.sanitized({"domain": domain, "code": "canary-one", "data": {"code": "canary-two"}}, max_bytes=100000)
    assert "canary" not in json.dumps(result)
    assert result["domain"] == domain


@pytest.mark.parametrize("domain", [["binary_sensor", "sensor"], {"include": ["light"]}, [], None])
def test_any_domain_shape_is_kept_instead_of_dropping_the_event(domain):
    # Tools filter by a list of domains; an unhashable value once ended
    # sanitization and dropped the whole tool call from the log.
    args = {"domain": domain, "stale_hours": 168, "code": "E42"}
    assert history.sanitized({"name": "search_entities", "arguments": args}, max_bytes=100000)["arguments"] == args


def test_json_shaped_values_never_fail_sanitization():
    # Any value a provider's JSON can carry either sanitizes or hits the byte
    # budget; nothing else may raise and silently drop the event.
    import random
    keys = ["domain", "service", "action", "type", "code", "data", "service_data", "mimeType", "blob", "_x", "text"]
    words = ["lock", "alarm_control_panel", "lock.unlock", "image", "light", "code: 1234", "Bearer abc", ""]

    def value(depth, rng):
        roll = rng.random()
        if depth > 3 or roll < 0.4:
            return rng.choice([rng.choice(words), rng.randint(-3, 3), 0.5, True, None])
        if roll < 0.7:
            return [value(depth + 1, rng) for _ in range(rng.randint(0, 3))]
        return {rng.choice(keys): value(depth + 1, rng) for _ in range(rng.randint(0, 4))}

    rng = random.Random(7)
    for _ in range(3000):
        try:
            history.sanitized({"arguments": value(0, rng)}, max_bytes=100000)
        except ValueError as error:
            assert str(error) == "payload budget"


def test_bounds_fail_closed_and_original_is_not_mutated():
    value = {"password": "secret", "items": ["ok"]}
    original = deepcopy(value)
    history.sanitized(value, max_bytes=10000)
    assert value == original
    with pytest.raises(ValueError):
        history.sanitized({"value": "x" * 1000}, max_bytes=100)
    cycle = []
    cycle.append(cycle)
    with pytest.raises(ValueError):
        history.sanitized(cycle, max_bytes=10000)


def test_recording_opt_in_and_all_logging_switch():
    log = history.ConversationLog()
    settings = GlobalSettings()
    log.configure(settings)
    log.begin("mcp", prompt="not retained")
    assert not log.query()["entries"]
    settings.conversation_log_enabled = True
    settings.disable_all_logging = True
    log.configure(settings)
    log.begin("mcp", prompt="not retained either")
    assert not log.query()["entries"]


@pytest.mark.asyncio
async def test_real_external_dispatch_keeps_full_result_and_denials(hass, conversation_data):
    data, access_key = conversation_data
    text = "ordinary " * 2000
    hass.states.async_set("sensor.conversation_test", "ok", {"description": text})
    result = await _dispatch_mcp("tools/call", 1, {"name": "get_state", "arguments": {"entity_id": "sensor.conversation_test", "projection": {"kind": "full"}}},
                                 access_key, hass, data, "127.0.0.1", "")
    entry = only(data.conversations)
    assert result[3] == "allowed", result
    assert entry["prompt"] is None and entry["response"] is None
    assert entry["coverage"] == "tool_exchange"
    assert entry["events"][1]["payload"] == result[0]
    assert text in json.dumps(entry)
    access_key.pass_through = False
    result = await _dispatch_mcp("tools/call", 2, {"name": "get_state", "arguments": {"entity_id": "sensor.conversation_test", "projection": {"kind": "full"}}},
                                 access_key, hass, data, "127.0.0.1", "")
    assert result[3] == "denied"
    denied = data.conversations.detail(data.conversations.query()["entries"][0]["id"])
    assert denied["execution_status"] == "denied"


@pytest.mark.asyncio
async def test_health_checkup_tool_calls_are_not_conversations(hass, conversation_data):
    """A Health scan's own tool call has no model, prompt or reply, so it is never logged as an
    external client's exchange; the same call from a client still is."""
    data, access_key = conversation_data
    hass.states.async_set("sensor.conversation_test", "ok")
    params = {"name": "get_state", "arguments": {"entity_id": "sensor.conversation_test"}}
    result = await _dispatch_mcp("tools/call", 1, params, access_key, hass, data, HEALTH_CLIENT_IP, "")
    assert result[3] == "allowed", result
    assert data.conversations.query()["entries"] == []
    await _dispatch_mcp("tools/call", 2, params, access_key, hass, data, "127.0.0.1", "")
    assert only(data.conversations)["source"] == "mcp"


@pytest.mark.asyncio
async def test_concurrent_owned_turns_never_mix_same_access_key(hass, conversation_data):
    data, access_key = conversation_data
    hass.states.async_set("sensor.conversation_test", "on")

    @history.recorded_turn("test", "prompt")
    async def turn(data, prompt):
        await asyncio.sleep(0)
        await _dispatch_mcp("tools/call", 1, {"name": "get_state", "arguments": {"entity_id": "sensor.conversation_test", "projection": {"kind": "full"}}},
                            access_key, hass, data, "agentcli", "")
        return prompt + " reply"

    await asyncio.gather(turn(data, "first"), turn(data, "second"))
    assert len(data.conversations.query()["entries"]) == 2
    for summary in data.conversations.query()["entries"]:
        entry = data.conversations.detail(summary["id"])
        assert entry["response"] == entry["prompt"] + " reply"
        assert entry["coverage"] == "full_turn"
        assert entry["tool_count"] == 1


@pytest.mark.asyncio
async def test_nested_delegation_no_duplicate_entry(conversation_data):
    data, _ = conversation_data

    @history.recorded_turn("nested", "prompt")
    async def inner(data, prompt):
        return prompt

    @history.recorded_turn("voice", "prompt", transform=lambda s, _call: s.upper())
    async def outer(data, prompt):
        return await inner(data, prompt)

    assert await outer(data, "hello") == "hello"
    entry = only(data.conversations)
    assert entry["source"] == "voice" and entry["response"] == "HELLO"


@pytest.mark.asyncio
@pytest.mark.parametrize("language,joined", [("de", " Ich musste abbrechen"), ("zh-Hans", "我不得不提前停下。")])
async def test_a_cut_voice_reply_is_recorded_as_it_was_spoken(hass, conversation_data, language, joined):
    """The log keeps what the speaker heard: its language's marker, joined as that language joins sentences."""
    from custom_components.phoenix_mcp import voice_agent
    from custom_components.phoenix_mcp.const import VOICE_MAX_SPOKEN_CHARS

    data, _ = conversation_data
    reply = "word " * (VOICE_MAX_SPOKEN_CHARS // 5 + 100)
    with patch.object(voice_agent, "_async_voice_answer", AsyncMock(return_value=reply)):
        assert await voice_agent.async_voice_answer(hass, data, "hi", language=language) == reply
    recorded = only(data.conversations)["response"]
    spoken = voice_agent._speakable(reply, language)
    assert joined in spoken and "I had to stop" not in spoken
    assert recorded == spoken


@pytest.mark.asyncio
async def test_stream_fragments_scrubbed_together_and_reasoning_excluded(conversation_data):
    data, access_key = conversation_data

    @history.recorded_chat
    async def chat(**kwargs):
        emit = kwargs["emit"]
        # A Phoenix key split across fragments is still masked: the log scrubs the joined text.
        for fragment in ["My password is canary-stream, key phx_", "a" * 30, "a" * 34, "\nDone"]:
            await emit("assistant_delta", {"text": fragment})
        await emit("thinking_delta", {"text": "private thought"})
        await emit("error", {"code": "provider_error", "message": "Unavailable"})

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Hello"}], emit=AsyncMock())
    entry = only(data.conversations)
    # The operator reads what was said; only what signs someone in is masked.
    assert "canary-stream" in entry["response"] and "phx_" + "a" * 64 not in json.dumps(entry)
    assert "<redacted>" in entry["response"]
    assert "private thought" not in json.dumps(entry)
    assert "Done" in entry["response"]
    assert entry["response_status"] == "failed"
    assert entry["coverage"] == "partial_conversation"


@pytest.mark.asyncio
async def test_clear_and_disable_invalidate_running_handles(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice", prompt="before")
    await log.async_clear()
    log.finish(handle, response="late")
    assert not log.query()["entries"]
    handle = log.begin("voice", prompt="second")
    settings = data.store.get_settings()
    settings.conversation_log_enabled = False
    log.configure(settings)
    settings.conversation_log_enabled = True
    log.configure(settings)
    log.finish(handle, response="late")
    entry = only(log)
    assert entry["response"] is None and entry["status"] == "interrupted"


@pytest.mark.asyncio
async def test_enable_during_disabled_turn_does_not_backfill(hass, conversation_data):
    data, access_key = conversation_data
    settings = data.store.get_settings()
    settings.conversation_log_enabled = False

    @history.recorded_turn("voice", "prompt")
    async def turn(data, prompt):
        settings.conversation_log_enabled = True
        await _dispatch_mcp("tools/call", 1, {"name": "get_state", "arguments": {"entity_id": "sensor.unavailable"}},
                            access_key, hass, data, "voice", "")
        return "end"

    await turn(data, "unrecorded")
    assert not data.conversations.query()["entries"]


def test_a_multi_domain_tool_call_keeps_its_name_and_arguments(conversation_data):
    data, _ = conversation_data
    data.store.get_settings().log_entity_names = True
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="which sensors are quiet?")
    args = {"stale_hours": 168, "domain": ["binary_sensor", "sensor"], "limit": 200}
    log.event(handle, "tool_call", {"name": "search_entities", "arguments": args, "request_id": "r"})
    entry = only(log)
    call = next(event for event in entry["events"] if event["kind"] == "tool_call")
    assert call["payload"]["name"] == "search_entities" and call["payload"]["arguments"] == args
    assert "omission" not in call and "sanitization" not in entry["omissions"]
    assert entry["first_tool"] == "search_entities"


def test_privacy_and_sanitizer_failure_never_keep_raw(conversation_data, monkeypatch, caplog):
    data, _ = conversation_data
    settings = data.store.get_settings()
    settings.log_entity_names = False
    log = history.recorder(data)
    handle = log.begin("voice", prompt="hidden entity")
    log.finish(handle, response="also hidden")
    entry = only(log)
    assert entry["prompt"] is None and entry["response"] is None
    assert entry["omissions"] == ["privacy"]
    settings.log_entity_names = True
    monkeypatch.setattr(history, "sanitized", MagicMock(side_effect=RuntimeError("secret")))
    log.event(handle, "error", "canary")
    assert "canary" not in json.dumps(only(log))
    # A sanitizer defect is reported with where it happened, never with the data.
    assert "phase=conversation_log_sanitize type=RuntimeError" in caplog.text
    assert "secret" not in caplog.text and "canary" not in caplog.text


@pytest.mark.asyncio
async def test_retention_and_restart_interrupts_unfinished(conversation_data):
    data, _ = conversation_data
    settings = data.store.get_settings()
    settings.conversation_log_max_entries = 2
    persisted = SimpleNamespace(async_save=AsyncMock(), async_load=AsyncMock())
    log = history.ConversationLog(persisted)
    log.configure(settings)
    old = log.begin("voice", prompt="old")
    log.begin("voice", prompt="middle")
    latest = log.begin("voice", prompt="latest")
    assert log.detail(old[1]) is None
    log.event(latest, "tool_call", {"name": "get_state"})
    await log.async_save()
    persisted.async_load.return_value = persisted.async_save.call_args.args[0]
    restored = history.ConversationLog(persisted)
    restored.configure(settings)
    await restored.async_load()
    entry = restored.detail(latest[1])
    assert entry["status"] == "interrupted" and entry["execution_status"] == "unknown"
    settings.conversation_log_max_days = 1
    for raw in persisted.async_load.return_value["entries"]:
        raw["started_at"] = (utcnow() - timedelta(days=2)).isoformat()
    await restored.async_load()
    assert not restored.query()["entries"]


def test_large_payload_limit_preserves_completion(conversation_data):
    data, _ = conversation_data
    data.store.get_settings().conversation_log_max_mb = 1
    log = history.recorder(data)
    handle = log.begin("voice", prompt="hello")
    log.event(handle, "tool_result", "a" * 1_000_001, outcome="allowed")
    log.finish(handle, response="done")
    entry = only(log)
    assert entry["status"] == "completed"
    assert "size_limit" in entry["omissions"]
    assert log.query()["bytes"] <= 1_000_000


@pytest.mark.asyncio
async def test_delayed_approval_survives_restart_but_not_clear(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice", prompt="change")
    approval = SimpleNamespace(id="approval-one", tool_name="set_state", status="pending", diff={"password": "canary"}, result=None, closure_reason=None)
    context = history._current.set(handle)
    try:
        log.approval(approval)
    finally:
        history._current.reset(context)
    log.finish(handle, response="Queued")
    persisted = SimpleNamespace(async_save=AsyncMock(), async_load=AsyncMock())
    log._store = persisted
    await log.async_save()
    persisted.async_load.return_value = persisted.async_save.call_args.args[0]
    log = history.ConversationLog(persisted)
    log.configure(data.store.get_settings())
    await log.async_load()
    approval.status = "approved"
    approval.result = {"outcome": "allowed", "result": "saved"}
    log.approval(approval, resolved=True)
    entry = only(log)
    assert entry["execution_status"] == "allowed"
    assert [event["kind"] for event in entry["events"]] == ["approval_requested", "approval_resolved"]
    # The approval's diff reaches the operator as Review showed it, through a restart.
    assert "canary" in json.dumps(entry["events"][0])
    await log.async_clear()
    log.approval(approval, resolved=True)
    assert not log.query()["entries"]


def test_an_approval_keeps_whole_mesa_text_and_a_tool_result_keeps_what_the_model_received(conversation_data):
    """Approvals are logged as the administrator reviews them; a tool result as the agent read it."""
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agent_chat", prompt="clear it")
    warning = "sensor.meter: this action is marked 'confirm' by MESA; proceeding because MESA is in advisory mode."
    sent = "<redacted-entity>: this action is marked 'confirm' by MESA"
    approval = SimpleNamespace(
        id="approval-one", tool_name="repair_statistic", status="approved", closure_reason=None,
        diff={"summary": "Delete the statistics of sensor.meter", "preview": {"mesa": {"warnings": [warning]}}},
        result={"tool_result": {"content": [{"type": "text", "text": sent}]}, "outcome": "allowed"})
    context = history._current.set(handle)
    try:
        log.event(handle, "tool_result", {"content": [{"type": "text", "text": sent}]}, outcome="allowed")
        log.approval(approval)
        log.approval(approval, resolved=True)
    finally:
        history._current.reset(context)
    events = {event["kind"]: event["payload"] for event in only(log)["events"]}
    assert events["approval_requested"]["diff"]["preview"]["mesa"]["warnings"] == [warning]
    assert events["approval_resolved"]["result"]["tool_result"]["content"][0]["text"] == sent
    assert events["tool_result"]["content"][0]["text"] == sent


def test_a_card_drawing_stays_with_the_request_and_out_of_the_log(conversation_data):
    """Review keeps the whole cards to draw; the log keeps the diff that says what changed, and the request is untouched."""
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agent_chat", prompt="repair the card")
    cards = [{"path": ["views", 0, "cards", 0], "before": {"type": "entities"}, "after": {"type": "entities", "title": "x"}}]
    approval = SimpleNamespace(
        id="approval-one", tool_name="patch_dashboard", status="pending", closure_reason=None, result=None,
        diff={"before": "old", "after": "new", "preview": {"url_path": "home", "cards": cards}})
    context = history._current.set(handle)
    try:
        log.approval(approval)
    finally:
        history._current.reset(context)
    (event,) = only(log)["events"]
    assert event["payload"]["diff"] == {"before": "old", "after": "new", "preview": {"url_path": "home"}}
    assert approval.diff["preview"]["cards"] == cards


@pytest.mark.asyncio
async def test_storage_failure_is_reported_without_raw_exception(conversation_data, caplog):
    data, _ = conversation_data
    persisted = SimpleNamespace(async_save=AsyncMock(side_effect=OSError("secret-exception")))
    log = history.ConversationLog(persisted)
    log.configure(data.store.get_settings())
    log.begin("voice", prompt="hello")
    await log.async_save()
    assert not log.query()["available"]
    assert "secret-exception" not in caplog.text
    persisted.async_save.side_effect = None
    await log.async_save()
    assert log.query()["available"]


@pytest.mark.asyncio
async def test_cleared_approval_scope_cannot_create_fresh_exchange(hass, conversation_data):
    data, access_key = conversation_data
    log = history.recorder(data)
    await log.async_clear()
    with log.approval_scope("deleted-approval"):
        await _dispatch_mcp("tools/call", 1, {"name": "get_state", "arguments": {"entity_id": "sensor.missing"}},
                            access_key, hass, data, "assist", "")
    assert not log.query()["entries"]


@pytest.mark.parametrize(("status", "reason", "modified"), [
    ("rejected", "Use an entities card instead.", True),
    ("rejected", None, False),
    ("rejected", "left_out_of_plan", False),
    ("cancelled", "agent_chat_ended", False),
])
def test_a_rejection_with_the_operators_words_is_recorded_as_a_modification(conversation_data, status, reason, modified):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("mcp")
    approval = SimpleNamespace(id="asked", tool_name="set_state", status="pending", diff=None, result=None, closure_reason=None)
    context = history._current.set(handle)
    try:
        log.approval(approval)
    finally:
        history._current.reset(context)
    approval.status, approval.closure_reason = status, reason
    log.approval(approval, resolved=True)
    asked, decided = only(log)["events"]
    assert "modification" not in asked
    assert decided.get("modification", False) is modified


def test_approval_does_not_resume_capture_after_disable(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("mcp")
    approval = SimpleNamespace(id="old", tool_name="set_state", status="pending", diff=None, result=None, closure_reason=None)
    ctx = history._current.set(handle)
    try:
        log.approval(approval)
    finally:
        history._current.reset(ctx)
    log.finish(handle)
    settings = data.store.get_settings()
    settings.conversation_log_enabled = False
    log.configure(settings)
    settings.conversation_log_enabled = True
    log.configure(settings)
    approval.status = "approved"
    log.approval(approval, resolved=True)
    assert len(only(log)["events"]) == 1


@pytest.mark.asyncio
async def test_restart_skips_bad_rows_preserves_safe_identity(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice", prompt="retained", metadata={"token_id": "safe-id", "token_name": "Client"})
    log.finish(handle, response="done")
    entry = only(log)
    persisted = SimpleNamespace(async_load=AsyncMock(return_value={"entries": [{"bad": object()}, entry, {**entry, "id": "bad", "events": [None]}]}))
    restored = history.ConversationLog(persisted)
    restored.configure(data.store.get_settings())
    await restored.async_load()
    assert only(restored)["metadata"]["access_key_id"] == "safe-id"
    assert restored.query()["bytes"] == log.query()["bytes"]


def test_inline_resolution_is_not_overwritten_by_pending_receipt(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice")
    ctx = history._current.set(handle)
    tool = history._tool.set("operation")
    approval = SimpleNamespace(id="inline", tool_name="set_state", status="pending", diff=None, result=None, closure_reason=None)
    try:
        log.event(handle, "tool_call", {"name": "set_state"})
        log.approval(approval)
        approval.status = "approved"
        approval.result = {"outcome": "allowed"}
        log.approval(approval, resolved=True)
        log.event(handle, "tool_result", {}, outcome="pending_approval")
        log.finish(handle)
    finally:
        history._tool.reset(tool)
        history._current.reset(ctx)
    assert only(log)["execution_status"] == "allowed"


@pytest.mark.asyncio
async def test_changed_configuration_remains_visible_after_response_failure(conversation_data):
    from custom_components.phoenix_mcp.tool_common import _record_version
    data, access_key = conversation_data
    data.versions.record = AsyncMock()

    @history.recorded_chat
    async def chat(**kwargs):
        handle = history._current.get()
        data.conversations.event(handle, "tool_call", {"name": "update_script"})
        await _record_version(data, access_key, resource_type="script", resource_id="smoke", action="update",
                              before={"text": "password: canary-before\nold"}, after={"text": "password: canary-after\nnew"})
        data.conversations.event(handle, "tool_result", {"success": True}, outcome="allowed")
        await kwargs["emit"]("error", {"code": "provider_error", "message": "Unavailable"})

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Change the script"}], emit=AsyncMock())
    entry = only(data.conversations)
    assert entry["change_count"] == 1 and entry["execution_status"] == "allowed"
    assert entry["status"] == "failed" and entry["response_status"] == "failed"
    change = next(e["payload"] for e in entry["events"] if e["kind"] == "change")
    assert change["before"]["text"].endswith("old") and change["after"]["text"].endswith("new")
    assert "canary-before" in json.dumps(entry) and "canary-after" in json.dumps(entry)


@pytest.mark.asyncio
async def test_a_malformed_call_handed_back_is_not_an_uncertain_execution(conversation_data):
    """The call never ran, so its notice must not make the turn's execution read unknown."""
    data, access_key = conversation_data

    @history.recorded_chat
    async def chat(**kwargs):
        handle = history._current.get()
        await kwargs["emit"]("notice", {"code": "bad_tool_call_retry", "message": "Handed back."})
        data.conversations.event(handle, "tool_call", {"name": "get_state"})
        data.conversations.event(handle, "tool_result", {"success": True}, outcome="allowed")

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Read it"}], emit=AsyncMock())
    entry = only(data.conversations)
    assert entry["status"] == "completed" and entry["execution_status"] == "allowed"
    assert entry["uncertain_tools"] == []
    notice = next(e for e in entry["events"] if e["kind"] == "notice")
    assert notice["outcome"] == "invalid_request"


@pytest.mark.asyncio
async def test_uncertain_write_failure_preserves_transport_outcome(hass, conversation_data, monkeypatch):
    from custom_components.phoenix_mcp import tool_dispatch
    data, access_key = conversation_data
    monkeypatch.setattr(tool_dispatch, "_dispatch_mcp_authorized", AsyncMock(side_effect=OSError("synthetic write failure")))
    result = await _dispatch_mcp("tools/call", 1, {"name": "call_service", "arguments": {}},
                                 access_key, hass, data, "127.0.0.1", "")
    assert result[3] == "invalid_request"
    entry = only(data.conversations)
    assert entry["execution_status"] == "unknown"
    assert entry["events"][-1]["outcome"] == "invalid_request"


@pytest.mark.asyncio
async def test_continuation_does_not_mislabel_provider_tool_envelope_as_prompt(conversation_data):
    data, access_key = conversation_data

    @history.recorded_chat
    async def chat(**kwargs):
        await kwargs["emit"]("assistant_delta", {"text": "Continued response"})

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "provider-id", "content": "provider-only-envelope"},
    ]}], emit=AsyncMock())
    entry = only(data.conversations)
    assert entry["prompt"] is None and entry["coverage"] == "partial_conversation"
    assert "provider-only-envelope" not in json.dumps(entry)
    assert entry["response"] == "Continued response"


@pytest.mark.asyncio
async def test_selected_identity_is_sanitized_without_copying_provider_secrets(conversation_data):
    from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
    data, access_key = conversation_data
    cfg = ProviderConfig(kind="openai", model="selected-model", base_url="https://secret-host.invalid",
                         api_key="canary-provider-key")

    @history.recorded_chat
    async def chat(**kwargs):
        history.record_identity(access_key=SimpleNamespace(id="delegated-id", name="Other"),
                                config=ProviderConfig(kind="other", model="other-model", base_url=""))
        await kwargs["emit"]("assistant_delta", {"text": "Done"})

    await chat(data=data, access_key=access_key, provider=SimpleNamespace(cfg=cfg),
               messages=[{"role": "user", "content": "Hello"}], emit=AsyncMock())
    entry = only(data.conversations)
    assert entry["metadata"] == {"access_key_id": access_key.id, "access_key_name": access_key.name,
                                 "provider": "openai", "model": "selected-model"}
    assert "canary-provider-key" not in json.dumps(entry) and "secret-host" not in json.dumps(entry)
    store = AsyncMock()
    store.async_load.return_value = {"entries": [entry]}
    restored = history.ConversationLog(store)
    restored.configure(data.store.get_settings())
    await restored.async_load()
    assert only(restored)["metadata"] == entry["metadata"]
    handle = data.conversations.begin("ai_task")
    ctx = history._current.set(handle)
    try:
        history.record_identity(access_key=access_key, config=ProviderConfig(kind="custom", model="password=canary-model", base_url=""))
    finally:
        history._current.reset(ctx)
    assert "canary-model" in json.dumps(data.conversations.detail(handle[1]))


@pytest.mark.parametrize("value,secret", [
    ({"service": {"domain": "alarm_control_panel", "name": "alarm_disarm", "data": {"code": "4821"}}}, "4821"),
    ({"service_data": {"code": "entry-secret"}}, "entry-secret"),
    ({"pin": "4821", "psk": "4821", "encryption_key": "4821"}, "4821"),
    ('The code is 4821.', "4821"),
    ('service: alarm_control_panel.alarm_disarm\nservice_data:\n  code: "entry-secret"', "entry-secret"),
    ('{"service":{"domain":"alarm_control_panel","data":{"code":"entry-secret"}}}', "entry-secret"),
    ('https://example.test/?psk=entry-secret&code=4821', "entry-secret"),
])
def test_service_credentials_are_redacted_without_losing_error_codes(value, secret):
    assert secret not in json.dumps(history.sanitized(value, max_bytes=10000))
    assert history.sanitized({"code": "cancelled"}, max_bytes=10000) == {"code": "cancelled"}


@pytest.mark.parametrize("value,secret", [
    ("disarm with code 4321 please", "4321"),
    ("unlock the front door, pin 0000", "0000"),
    ("The keypad passcode 77 88", "77 88"),
])
def test_spoken_alarm_codes_are_redacted(value, secret):
    assert secret not in history.sanitized(value, max_bytes=10000)


def test_codes_away_from_alarm_words_stay_readable():
    for text in ("error code 404 from the API", "zip code 10001"):
        assert history.sanitized(text, max_bytes=10000) == text


def test_address_redaction_preserves_durations_and_ordinary_words():
    source = "Spin: 1200 rpm; delay: 00:05:00; at: 07:30:00; MAC aa:bb:cc:dd:ee:ff"
    assert history.sanitized(source, max_bytes=10000, hide_ip=True) == source
    for address in ("192.0.2.1", "2001:db8::1", "::1"):
        assert address not in history.sanitized(f"Address [{address}]", max_bytes=10000, hide_ip=True)


def test_oversize_result_preserves_later_denial_and_reply(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="Change two things")
    for tool_id, outcome, payload in [("one", "allowed", "x" * 2_000_000), ("two", "denied", "No access")]:
        ctx = history._tool.set(tool_id)
        try:
            log.event(handle, "tool_call", {"name": "call_service", "arguments": {}})
            log.event(handle, "tool_result", payload, outcome=outcome)
        finally:
            history._tool.reset(ctx)
    log.finish(handle, response="One change succeeded and one was denied.")
    entry = only(log)
    assert len(entry["events"]) == 4 and entry["events"][-1]["outcome"] == "denied"
    assert entry["execution_status"] == "partial"
    assert entry["response"] == "One change succeeded and one was denied."
    assert entry["events"][1]["omission"] == "size_limit"
    assert log.query(outcome="denied")["total"] == 1


def test_a_full_entry_drops_operator_copies_before_any_event(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="Read the configuration twenty times")
    seen = {"lines": ["wifi password hunter2 " * 20] * 120}
    for index in range(20):
        ctx = history._tool.set(f"read-{index}")
        try:
            log.event(handle, "tool_call", {"name": "get_yaml_config", "arguments": {}})
            log.event(handle, "tool_result", {"content": f"masked {index}"}, outcome="allowed",
                      operator={"index": index, **seen})
        finally:
            history._tool.reset(ctx)
    entry = only(log)
    assert entry["omitted_events"] == 0 and len(entry["events"]) == 40
    results = [event for event in entry["events"] if event["kind"] == "tool_result"]
    assert all(event["payload"] is not None for event in results)
    assert "operator_payload" not in results[0] and results[-1]["operator_payload"]["index"] == 19
    assert "size_limit" in entry["omissions"]
    assert history.json_size(entry) <= log.entry_budget


@pytest.mark.asyncio
async def test_event_limit_preserves_late_approval_after_reload(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="Change something")
    approval = SimpleNamespace(id="retained-approval", tool_name="set_state", status="pending", diff=None, result=None, closure_reason=None)
    context = history._current.set(handle)
    tool = history._tool.set("pending-call")
    try:
        log.event(handle, "tool_call", {"name": "set_state"})
        log.approval(approval)
        log.event(handle, "tool_result", {}, outcome="pending_approval")
        for _ in range(history.CONVERSATION_LOG_MAX_EVENTS + 1):
            log.event(handle, "routing", {"route": "provider"})
    finally:
        history._current.reset(context)
        history._tool.reset(tool)
    log.finish(handle, response="Awaiting approval")
    persisted = AsyncMock()
    persisted.async_load.return_value = {"entries": [only(log)]}
    restored = history.ConversationLog(persisted)
    restored.configure(data.store.get_settings())
    await restored.async_load()
    approval.status = "approved"
    approval.result = {"outcome": "allowed"}
    restored.approval(approval, resolved=True)
    entry = only(restored)
    assert entry["execution_status"] == "allowed"
    assert entry["omitted_events"] > 0
    assert len(entry["events"]) <= history.CONVERSATION_LOG_MAX_EVENTS
    assert restored.query()["bytes"] < restored.entry_budget


def test_content_search_and_multimodal_excerpt(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    prompt = 'Describe this\npicture with "quotes"'
    handle = log.begin("agentcli", prompt=[{"type": "text", "text": prompt}, {"type": "image", "data": "binary"}])
    log.event(handle, "tool_result", "Service failed", outcome="invalid_request")
    log.finish(handle, response="Unable to complete")
    assert log.query()["entries"][0]["excerpt"] == prompt
    assert log.query(search=prompt)["total"] == 1
    assert log.query(search="tool_count")["total"] == 0
    assert log.query(search="coverage")["total"] == 0
    assert log.query(outcome="failed")["total"] == 1
    cached = log._search[handle[1]]
    assert log.query(search=prompt)["total"] == 1
    assert log._search[handle[1]] is cached


def test_image_only_prompt_counts_its_attachment(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt=[{"type": "image", "data": "binary"}])
    log.finish(handle, response="A cat")
    row = log.query()["entries"][0]
    assert row["excerpt"] == "" and row["prompt_attachments"] == 1


@pytest.mark.asyncio
async def test_narration_keeps_its_place_before_tools(conversation_data):
    data, access_key = conversation_data

    @history.recorded_chat
    async def chat(**kwargs):
        await kwargs["emit"]("assistant_delta", {"text": "Let me check."})
        history.record_event(data, "tool_call", {"name": "get_state"})
        history.record_event(data, "tool_result", "on", outcome="allowed")
        await kwargs["emit"]("assistant_delta", {"text": "The light is on."})

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Is it on?"}], emit=AsyncMock())
    entry = only(data.conversations)
    assert [e["kind"] for e in entry["events"]] == ["assistant_text", "tool_call", "tool_result", "assistant_text"]
    assert entry["events"][0]["payload"] == "Let me check."
    assert entry["response"] == "The light is on."


@pytest.mark.asyncio
async def test_loaded_history_resanitizes_credentials_and_payload_ips(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice", prompt="hello")
    log.finish(handle, response="done")
    row = only(log)
    row["prompt"] = "The code is 4821. IP 192.0.2.1. Wait 00:05:00. Key phx_" + "b" * 64 + "."
    row["events"] = [{"kind": "tool_call", "timestamp": row["started_at"], "tool_id": "one", "payload": {"service_data": {"code": "4821"}}}]
    settings = data.store.get_settings()
    settings.log_client_ip = False
    persisted = AsyncMock()
    persisted.async_load.return_value = {"entries": [row]}
    restored = history.ConversationLog(persisted)
    restored.configure(settings)
    await restored.async_load()
    entry = only(restored)
    # The code is checked in the fields that carried it: the whole entry also holds
    # microsecond timestamps, where the same four digits appear by chance.
    # Loading keeps what the operator may read and still masks a sign-in credential and, with the
    # setting off, addresses.
    assert "4821" in entry["prompt"] and "4821" in json.dumps(entry["events"][0]["payload"])
    assert "phx_" + "b" * 64 not in entry["prompt"]
    assert "192.0.2.1" not in json.dumps(entry)
    assert "00:05:00" in entry["prompt"]
    assert entry["started_at"] == row["started_at"]


def test_one_entry_does_not_evict_other_history_and_size_accounting_is_exact(conversation_data):
    data, _ = conversation_data
    settings = data.store.get_settings()
    settings.conversation_log_max_mb = 1
    log = history.recorder(data)
    for _ in range(10):
        log.finish(log.begin("voice", prompt="retained"), response="done")
    handle = log.begin("mcp")
    for _ in range(20):
        log.event(handle, "tool_result", "x" * 100000, outcome="allowed")
    assert log.query()["total"] == 11
    entry = log.detail(handle[1])
    assert history.json_size(entry) <= log.entry_budget
    assert log._sizes[handle[1]] == history.json_size(entry)


@pytest.mark.asyncio
async def test_completion_saves_coalesce_but_clear_and_shutdown_flush(conversation_data, monkeypatch):
    data, _ = conversation_data
    persisted = AsyncMock()
    log = history.ConversationLog(persisted)
    log.configure(data.store.get_settings())
    monkeypatch.setattr(history.time, "monotonic", lambda: 1000)
    for _ in range(10):
        log.finish(log.begin("mcp"))
        await log.async_save(coalesced=True)
    assert persisted.async_save.await_count == 1
    await log.async_save()
    assert persisted.async_save.await_count == 2
    await log.async_clear()
    assert persisted.async_save.call_args.args[0] == {"entries": []}


@pytest.mark.asyncio
async def test_unavailable_local_voice_command_records_failure(hass, conversation_data):
    from custom_components.phoenix_mcp.routing.command_execution import _dispatch_command
    from custom_components.phoenix_mcp.routing.routing_statistics import local_result
    data, access_key = conversation_data
    authority = SimpleNamespace(current=lambda _hass: None)

    @history.recorded_turn("voice", "prompt")
    async def turn(data, prompt):
        reply = await _dispatch_command(hass, data, access_key, {}, authority, "", False)
        local_result(reply, "local")
        return reply.text

    await turn(data, "Turn on the light")
    entry = only(data.conversations)
    assert entry["status"] == "failed"
    assert entry["events"][0]["payload"]["outcome"] == "unauthorized"
    assert entry["response"]


@pytest.mark.parametrize("snapshot", [
    {"action": "alarm_control_panel.alarm_disarm", "data": {"code": "canary-alarm"}},
    {"service": "lock.unlock", "data": {"code": "canary-alarm"}},
    {"before": {"actions": [{"action": "lock.unlock", "data": {"code": "canary-alarm"}}]}},
])
def test_service_codes_in_configuration_snapshots(snapshot):
    assert "canary-alarm" not in json.dumps(history.sanitized(snapshot, max_bytes=10000))


def test_many_operations_remain_bounded_and_mixed(conversation_data):
    data, _ = conversation_data
    data.store.get_settings().conversation_log_max_mb = 1
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="p" * 100000)
    for index in range(history.CONVERSATION_LOG_MAX_OPERATIONS + 50):
        ctx = history._tool.set(f"operation-{index}")
        try:
            log.event(handle, "tool_call", {"name": "get_state"})
            log.event(handle, "tool_result", "done", outcome="allowed" if index % 2 else "denied")
        finally:
            history._tool.reset(ctx)
    log.finish(handle, response="r" * 100000)
    entry = only(log)
    assert entry["execution_status"] == "partial"
    assert len(entry["receipts"]) == history.CONVERSATION_LOG_MAX_OPERATIONS
    assert entry["omitted_events"] > 0
    assert log._sizes[handle[1]] == history.json_size(entry) < log.entry_budget


@pytest.mark.asyncio
async def test_sanitized_stream_overflow_cannot_reuse_earlier_narration(conversation_data, monkeypatch):
    data, access_key = conversation_data
    monkeypatch.setattr(history, "CONVERSATION_LOG_SCAN_BYTES", 500)

    @history.recorded_chat
    async def chat(**kwargs):
        await kwargs["emit"]("assistant_delta", {"text": "Let me check."})
        history.flush_assistant()
        await kwargs["emit"]("assistant_delta", {"text": "x" * 501})

    await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Hello"}], emit=AsyncMock())
    entry = only(data.conversations)
    assert entry["response"] is None
    assert entry["response_status"] == "size_limit"
    assert entry["field_omissions"]["response"] == "size_limit"


@pytest.mark.parametrize("raw", [
    '{"entity_id":"sensor.battery",}',
    '{"entity_id":"sensor.battery"',
    '{not json',
])
def test_rejected_argument_text_keeps_broken_syntax(raw):
    assert history._scrub_argument_text(raw, hide_ip=False) == raw


@pytest.mark.parametrize("raw", [
    '{"password":"canary secret with spaces',
    '{"pass\\u0077ord":"canary secret",}',
    '{"code":"canary code",}',
    '{"_private":"canary internals",}',
    '{"blob":"canary media",}',
    '{"message":"password is canary",}',
])
def test_rejected_argument_text_scrubs_complete_and_incomplete_secrets(raw):
    clean = history._scrub_argument_text(raw, hide_ip=False)
    assert "canary" not in clean
    assert "<redacted>" in clean


@pytest.mark.asyncio
@pytest.mark.parametrize("kind", ["chatgpt", "claude"])
@pytest.mark.parametrize("arguments,reason", [
    ('{"entity_id":"sensor.battery","password":"canary secret",}', "not valid JSON"),
    ('[]', "must be a JSON object"),
])
async def test_provider_rejected_calls_reach_history_not_client_diagnostics(conversation_data, kind, arguments, reason):
    from custom_components.phoenix_mcp import agent_turn
    from custom_components.phoenix_mcp.llm import accounts as llm_accounts
    from custom_components.phoenix_mcp.llm import provider_claude as llm_provider_claude
    from custom_components.phoenix_mcp.llm import provider_openai as llm_provider_openai
    data, access_key = conversation_data
    if kind == "claude":
        frames = [
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text"}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "Let me check."}},
            {"type": "content_block_stop", "index": 0},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "tool_use", "id": "call-one", "name": "get_state"}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "input_json_delta", "partial_json": arguments}},
            {"type": "content_block_stop", "index": 1},
            {"type": "message_delta", "delta": {"stop_reason": "tool_use"}},
            {"type": "message_stop"},
        ]
        provider = llm_provider_claude.ClaudeProvider(llm_accounts.ProviderConfig(kind, "model", "https://provider.invalid", "canary-key"))
    else:
        frames = [
            {"choices": [{"delta": {"content": "Let me check.", "reasoning_content": "canary thought"}}]},
            {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "call-one", "function": {"name": "get_state", "arguments": arguments}}]}}]},
            {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
        ]
        provider = llm_provider_openai.OpenAICompatProvider(llm_accounts.ProviderConfig(kind, "model", "https://provider.invalid", "canary-key"))
    body = "\n\n".join("data: " + json.dumps(frame) for frame in frames).encode()

    async def chunks(_size):
        for offset in range(0, len(body), 19):
            yield body[offset:offset + 19]

    response = MagicMock(status=200, headers={})
    response.content.iter_chunked = chunks
    response.__aenter__ = AsyncMock(return_value=response)
    session = MagicMock()
    session.post.return_value = response
    emit = AsyncMock()

    @history.recorded_chat
    async def chat(**kwargs):
        return await agent_turn._consume_model_stream(provider, session, system="canary system prompt", messages=[],
            tools=[], options={}, cancel=asyncio.Event(), emit=kwargs["emit"],
            usage_done_input=0, usage_done_output=0, context_tokens=0)

    result = await chat(data=data, access_key=access_key, messages=[{"role": "user", "content": "Graph the battery"}], emit=emit)
    assert not result.tool_calls
    entry = only(data.conversations)
    if reason == "not valid JSON":
        # Handed to the loop to return to the model. What it carries reaches the
        # model and the browser transcript, so none of the rejected text does.
        assert not result.errored and result.invalid_tools is not None
        assert "canary" not in json.dumps(result.invalid_tools["results"])
        replay = result.invalid_tools["assistant_msg"]
        assert "canary" not in json.dumps(replay.get("tool_calls") or replay["content"])
    else:
        assert result.errored and entry["status"] == "failed"
    assert entry["tool_count"] == 0 and entry["execution_status"] == "no_tools"
    rejection = next(e["payload"] for e in entry["events"] if isinstance(e["payload"], dict) and e["payload"].get("code") == "tool_call_rejected")
    assert reason in rejection["message"]
    assert rejection["name"] == "get_state" and rejection["call_id"] == "call-one"
    assert rejection["executed"] is False
    assert rejection["arguments"] == history.sanitized(arguments, max_bytes=10000)
    if reason == "not valid JSON":
        assert rejection["validation"]["line"] == 1 and rejection["validation"]["column"] > 1
    kinds = [e["kind"] for e in entry["events"]]
    assert kinds.index("assistant_text") < kinds.index("error")
    assert next(e["payload"] for e in entry["events"] if e["kind"] == "assistant_text") == "Let me check."
    assert "canary" not in json.dumps(entry)
    assert "arguments" not in json.dumps(emit.call_args_list, default=str)


@pytest.mark.asyncio
async def test_rejected_call_recording_obeys_privacy_limits_and_failures(conversation_data, monkeypatch):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("agentcli", prompt="test")
    context = history._current.set(handle)
    try:
        data.store.get_settings().log_entity_names = False
        history.record_rejected_tool("id", "get_state", 'secret content', reason="Invalid JSON.")
        assert log.entry(handle)["events"][-1]["payload"] is None
        data.store.get_settings().log_entity_names = True
        history.record_rejected_tool("id", "get_state", '{"entity_id":"\\q"}', reason="Invalid JSON.")
        payload = log.entry(handle)["events"][-1]["payload"]
        assert payload["arguments"] is None and payload["arguments_omission"]
        monkeypatch.setattr(history, "CONVERSATION_LOG_SCAN_BYTES", 50)
        history.record_rejected_tool("id", "get_state", 'x' * 100, reason="Invalid JSON.")
        assert "x" * 100 not in json.dumps(log.entry(handle))
        monkeypatch.setattr(log, "event", MagicMock(side_effect=RuntimeError("canary")))
        history.record_rejected_tool("id", "get_state", '{}', reason="Invalid JSON.")
        await log.async_clear()
        history.record_rejected_tool("id", "get_state", '{}', reason="Invalid JSON.")
        assert not log.query()["entries"]
    finally:
        history._current.reset(context)


def test_explicit_chat_groups_are_oldest_first_and_sessions_stay_separate(conversation_data):
    from uuid import uuid4
    data, access_key = conversation_data
    log = history.recorder(data)
    chat, other = str(uuid4()), str(uuid4())
    first = log.begin('agentcli', prompt='First request')
    log.bind_chat(first, chat, access_key, has_history=False)
    log.finish(first, response='First reply')
    standalone = log.begin('mcp')
    log.finish(standalone)
    second = log.begin('agentcli', prompt='Follow-up')
    log.bind_chat(second, chat, access_key, has_history=True)
    log.finish(second, response='Second reply')
    different = log.begin('agentcli', prompt='Different chat')
    log.bind_chat(different, other, access_key, has_history=False)
    log.finish(different, response='Other reply')
    rows = log.query(grouped=True)['entries']
    assert [row['id'] for row in rows] == [different[1], first[1], standalone[1]]
    assert [turn['id'] for turn in rows[1]['turns']] == [first[1], second[1]]
    assert 'events' not in rows[1]['turns'][0]
    assert log.query(grouped=True, search='Follow-up')['entries'][0]['turns'] == rows[1]['turns']
    assert log.query(grouped=True, limit=1, offset=1)['entries'][0]['id'] == first[1]
    reset = log.begin('agentcli', prompt='Reset with same client ID')
    log.bind_chat(reset, chat, access_key, has_history=False)
    assert log.query(grouped=True)['total'] == 4
    log._remove(first[1])
    old = next(row for row in log.query(grouped=True)['entries'] if row['id'] == first[1])
    assert old['history_missing'] and len(old['turns']) == 1


@pytest.mark.asyncio
async def test_chat_grouping_restart_privacy_and_clear(conversation_data):
    from uuid import uuid4
    data, access_key = conversation_data
    log = history.recorder(data)
    chat = str(uuid4())
    first = log.begin('agentcli', prompt='one')
    log.bind_chat(first, chat, access_key, has_history=False)
    log.finish(first, response='done')
    saved = deepcopy(list(log._entries.values()))
    log._store = SimpleNamespace(async_load=AsyncMock(return_value={'entries': saved}), async_save=AsyncMock())
    await log.async_load()
    follow = log.begin('agentcli', prompt='two')
    log.bind_chat(follow, chat, access_key, has_history=True)
    assert log.query(grouped=True)['total'] == 1
    await log.async_clear()
    log.bind_chat(follow, chat, access_key, has_history=True)
    assert log.query(grouped=True)['total'] == 0
    fresh = log.begin('agentcli', prompt='after clear')
    log.bind_chat(fresh, chat, access_key, has_history=True)
    assert log.query(grouped=True)['entries'][0]['history_missing']
    assert chat not in json.dumps(log.detail(fresh[1]))
    access_key.persona = 'home_companion'
    companion = log.begin('agentcli', prompt='stateless')
    log.bind_chat(companion, chat, access_key, has_history=True)
    assert 'thread_id' not in log.detail(companion[1])


@pytest.mark.asyncio
async def test_routing_receipt_completes_in_place_and_cannot_recreate_cleared_history(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('voice', prompt='check')
    ctx = history._current.set(handle)
    try:
        with history.routing_span('decision_provider', provider='test', model='test-model', observation_only=True) as receipt:
            receipt['reason'] = 'password=canary-secret'
        events = log.detail(handle[1])['events']
        assert len(events) == 1 and events[0]['payload']['result'] == 'completed'
        assert events[0]['finished_at']
        assert 'canary-secret' in json.dumps(events)
        with pytest.raises(asyncio.CancelledError):
            with history.routing_span('provider'):
                raise asyncio.CancelledError
        assert log.detail(handle[1])['events'][-1]['payload']['result'] == 'cancelled'
        with history.routing_span('provider'):
            await log.async_clear()
        assert log.query()['total'] == 0
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
async def test_nested_dispatch_records_parent_operation(conversation_data):
    data, access_key = conversation_data
    @history.recorded_exchange
    async def dispatch(method, rpc_id, params, access_key, hass, data, client_ip, base_url, request_id=None):
        if params['name'] == 'home_request':
            await dispatch(method, rpc_id, {'name': 'get_state'}, access_key, hass, data, client_ip, base_url)
        return {}, '', '', 'allowed'
    await dispatch('tools/call', 1, {'name': 'home_request'}, access_key, None, data, 'mcp', '')
    events = only(data.conversations)['events']
    assert events[0]['parent_tool_id'] is None
    assert events[1]['parent_tool_id'] == events[0]['tool_id']
    assert events[2]['tool_id'] == events[1]['tool_id']


@pytest.mark.asyncio
async def test_provider_receipts_explain_each_round_without_copying_envelopes(conversation_data):
    from custom_components.phoenix_mcp.routing.routing_statistics import provider_events
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='read it')
    ctx = history._current.set(handle)
    async def stream():
        yield {'type': 'thinking_delta', 'text': 'private-reasoning-canary'}
        yield {'type': 'text_delta', 'text': 'Checking.'}
        yield {'type': 'tool_use_complete', 'name': 'get_state', 'input': {'private': 'argument-canary'}}
        yield {'type': 'message_done', 'stop_reason': 'tool_use', 'assistant_msg': {'private': 'envelope-canary'}}
    try:
        note = TIME_CONTEXT_LEAD + 'Asia/Shanghai (UTC+08:00). The current local date and time at the start of this turn is note-canary.]'
        for messages in ([{'role': 'system', 'content': 'instruction-canary'}, {'role': 'user', 'content': 'prompt-canary' + note}],
                         [{'role': 'user', 'content': [{'type': 'text', 'text': 'first-canary'}, {'type': 'image', 'source': 'image-canary'},
                                                      {'type': 'input_text', 'text': 'second-canary'}, {'type': 'text', 'text': note.lstrip('\n')}]}],
                         [{'role': 'user', 'content': [{'type': 'image', 'source': 'image-canary'}, {'type': 'text', 'text': note.lstrip('\n')}]}],
                         [{'role': 'tool', 'content': 'result-canary'}],
                         [{'role': 'user', 'content': [{'type': 'tool_result', 'content': 'result-canary'}]}],
                         [{'role': 'user', 'content': [{'type': 'text', 'text': 'mixed-canary'}, {'type': 'tool_result', 'content': 'result-canary'}]}]):
            async for _ in provider_events(stream(), messages=messages, config=SimpleNamespace(kind='test', model='test-model')):
                pass
        events = log.detail(handle[1])['events']
        assert [e['payload']['purpose'] for e in events] == ['conversation', 'conversation', 'conversation', 'tool_results', 'tool_results', 'tool_results']
        assert all(e['payload']['text_characters'] == 9 and e['payload']['tool_call_count'] == 1 for e in events)
        assert all(e['payload']['result'] == 'completed' and e['payload']['stop_reason'] == 'tool_use' for e in events)
        # The user's own words are kept; images, tool results and everything else sent are not.
        assert [e['payload'].get('input') for e in events] == [
            {'text': 'prompt-canary'}, {'text': 'first-canary\n\nsecond-canary'}, None, None, None, None]
        dumped = json.dumps(events)
        for canary in ('instruction-canary', 'image-canary', 'note-canary', 'Phoenix note', 'result-canary', 'mixed-canary', 'private-reasoning-canary',
                       'argument-canary', 'envelope-canary'):
            assert canary not in dumped
        async def broken():
            yield {'type': 'text_delta', 'text': 'partial'}
        async for _ in provider_events(broken()):
            pass
        assert log.detail(handle[1])['events'][-1]['payload']['result'] == 'interrupted'
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
async def test_failed_provider_receipts_name_the_failure_and_the_provider_detail(conversation_data):
    """A provider failure is recorded as failed, not left reading "interrupted".

    The receipt is the only conversation-log evidence Voice and AI Task turns get,
    so it carries the adapter's already scrubbed provider sentence. A malformed
    tool-call round is a failed request too, without copying its envelopes.
    """
    from custom_components.phoenix_mcp.llm.base import EV_ERROR, EV_INVALID_TOOLS
    from custom_components.phoenix_mcp.routing.routing_statistics import provider_events
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='read it')
    ctx = history._current.set(handle)
    async def refused():
        yield {'type': EV_ERROR, 'status': 400, 'code': 'provider_rejected', 'retryable': False,
               'message': 'Provider request failed (HTTP 400).', 'provider_detail': 'input_schema does not support oneOf',
               'provider_code': 'invalid_request_error'}
    async def malformed():
        yield {'type': EV_INVALID_TOOLS, 'code': 'bad_tool_call', 'assistant_msg': {'private': 'envelope-canary'},
               'results': [{'result_text': 'argument-canary'}]}
    try:
        for stream in (refused, malformed):
            async for _ in provider_events(stream(), messages=[], config=SimpleNamespace(kind='claude', model='m')):
                pass
        first, second = (event['payload'] for event in log.detail(handle[1])['events'])
        assert first['result'] == 'failed' and first['reason'] == 'provider_rejected'
        assert first['http_status'] == 400
        assert first['provider_detail'] == 'input_schema does not support oneOf'
        assert first['provider_code'] == 'invalid_request_error'
        assert second['result'] == 'failed' and second['reason'] == 'bad_tool_call'
        assert 'canary' not in json.dumps(second)
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize('private', [False, True])
async def test_assist_records_actual_trimmed_input_under_privacy_controls(hass, conversation_data, monkeypatch, private):
    from custom_components.phoenix_mcp.routing import command_routing
    data, access_key = conversation_data
    data.store.get_settings().log_entity_names = not private
    recognize = AsyncMock(return_value=None)
    monkeypatch.setattr(command_routing, '_recognize_command', recognize)
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='test')
    ctx = history._current.set(handle)
    try:
        await command_routing.async_evaluate_command(hass, data, access_key, '  my password is canary-private  ', 'en')
        assert recognize.call_args.args[2] == 'my password is canary-private'
        events = log.detail(handle[1])['events']
        if private:
            assert 'canary-private' not in json.dumps(events)
            assert events[-1]['payload'] is None
        else:
            assert events[-1]['payload']['input'] == {'text': 'my password is canary-private', 'language': 'en'}
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
async def test_decision_input_is_sanitized_projection_of_actual_http_payload(conversation_data, socket_enabled):
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestServer
    from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='test')
    ctx = history._current.set(handle)
    received = []
    async def handler(request):
        received.append(await request.json())
        return web.json_response({'answers': {}})
    app = web.Application()
    app.router.add_post('/systemone', handler)
    payload = {'state': {'utterance': 'the code is 4821', 'language': 'en', 'targets': {'one': 'target-canary'},
                         'history': [{'role': 'assistant', 'reasoning_content': 'reasoning-canary'}]},
               'questions': {'target': {'instructions': 'instruction-canary'}}}
    try:
        async with TestServer(app) as server, ClientSession() as session:
            provider = DecisionProvider(ProviderConfig('typesafe', 'test-model', str(server.make_url('')).rstrip('/'), ''), 'systemone')
            await provider._request(session, 'POST', 'systemone', 1000, payload)
        assert received == [payload]
        event = log.detail(handle[1])['events'][-1]['payload']
        assert event['operation'] == 'target'
        assert event['input'] == {'text': 'the code is 4821', 'language': 'en', 'target_count': 1, 'history_messages': 1}
        assert event['response_received'] is True
        # A projection: the targets, instructions and reasoning are counted, not copied.
        assert not any(word in json.dumps(event) for word in ('target-canary', 'instruction-canary', 'reasoning-canary'))
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
@pytest.mark.parametrize('questions,operation', [
    ({'route', 'act'}, 'classify'), ({'catalog'}, 'classify'),
    ({'route', 'target', 'act'}, 'batch'), ({'route', 'summary_scope', 'summary', 'act'}, 'batch'),
])
async def test_decision_operation_names_a_count_request_without_a_target_as_batch(
        conversation_data, socket_enabled, questions, operation):
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestServer
    from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='test')
    ctx = history._current.set(handle)
    async def handler(request):
        return web.json_response({'answers': {}})
    app = web.Application()
    app.router.add_post('/systemone', handler)
    try:
        async with TestServer(app) as server, ClientSession() as session:
            provider = DecisionProvider(ProviderConfig('typesafe', 'test-model', str(server.make_url('')).rstrip('/'), ''), 'systemone')
            await provider._request(session, 'POST', 'systemone', 1000,
                                    {'state': {'utterance': 'how many fans are on'}, 'questions': dict.fromkeys(questions, {})})
        assert log.detail(handle[1])['events'][-1]['payload']['operation'] == operation
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
async def test_decision_refusal_keeps_status_and_provider_sentence_without_the_key(conversation_data, socket_enabled, caplog):
    """A refused decision request shows the operator why, in the conversation log and the Home Assistant log."""
    from aiohttp import ClientSession, web
    from aiohttp.test_utils import TestServer
    from custom_components.phoenix_mcp.llm.accounts import ProviderConfig
    from custom_components.phoenix_mcp.routing.decision_provider import DecisionProvider
    from custom_components.phoenix_mcp.routing.decision_types import DecisionError
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='test')
    ctx = history._current.set(handle)
    key = 'AIza-private-test-key'
    async def handler(request):
        return web.json_response({'error': {'code': 'invalid_request', 'message': (
            '* CreateDecisionRequest.questions[target].choice.criteria: must have between 2 and 255 options '
            f'(key {key})')}}, status=400)
    app = web.Application()
    app.router.add_post('/decisions', handler)
    try:
        # Another test's refusal of the same kind would turn this one's warning into a debug line.
        async with TestServer(app) as server, ClientSession() as session:
            provider = DecisionProvider(ProviderConfig('gemini_decision', 'gemini-decision-1',
                                                       str(server.make_url('')).rstrip('/'), key), 'gemini_decisions')
            with pytest.raises(DecisionError, match='^http_error$'), \
                    patch.dict('custom_components.phoenix_mcp.routing.decision_provider._refusal_warned', clear=True):
                await provider._request(session, 'POST', 'gemini_decisions', 1000,
                                        {'model': 'gemini-decision-1', 'state': {'utterance': 'command'}, 'questions': {}})
        event = log.detail(handle[1])['events'][-1]['payload']
        assert event['result'] == 'failed' and event['http_status'] == 400
        assert 'must have between 2 and 255 options' in event['provider_detail']
        assert key not in json.dumps(event) and key not in caplog.text
        assert 'Decision provider gemini_decision answered HTTP 400 (http_error)' in caplog.text
    finally:
        history._current.reset(ctx)


@pytest.mark.asyncio
async def test_context_review_records_why_no_decision_request_was_made(hass, conversation_data):
    from custom_components.phoenix_mcp.routing.decision_context import async_prepare_chat_context
    data, access_key = conversation_data
    log = history.recorder(data)
    handle = log.begin('agentcli', prompt='follow up')
    ctx = history._current.set(handle)
    try:
        result = await async_prepare_chat_context(hass, data, access_key, 'follow up', 'en', [],
                                                  {'proposal': None, 'reason': 'no_match'}, asyncio.Event())
        assert result['reason'] == 'invalid_context'
        assert log.detail(handle[1])['events'][-1]['payload'] == {
            'route': 'decision_result', 'stage': 'context', 'reason': 'invalid_context', 'executed': False}
    finally:
        history._current.reset(ctx)


@pytest.mark.parametrize("value", [
    {"access_key": "canary-access-key"},
    {"storage_access_key": "canary-access-key"},
    {"AccessKey": "canary-access-key"},
    {"access_key_value": "canary-access-key"},
    {"access_key_hash": "canary-access-key"},
    '{"access_key":"canary-access-key"}',
    "access key is canary-access-key",
    "access_key: |\n  canary-access-key",
    "https://example.test/?access_key=canary-access-key",
])
def test_access_key_secrets_remain_redacted(value):
    assert "canary-access-key" not in json.dumps(history.sanitized(value, max_bytes=10000))


def test_access_key_metadata_does_not_exempt_credential_values():
    value = {"access_key_name": "test-client", "access_key_id": "safe-id"}
    assert history.sanitized(value, max_bytes=10000) == value
    # Canonical metadata never makes a real credential or a legacy secret public.
    raw = "phx_" + "a" * 64
    result = history.sanitized({**value, "access_key_name": raw, "token_name": "canary-legacy"}, max_bytes=10000)
    assert raw not in json.dumps(result)
    assert "canary-legacy" not in json.dumps(result)


@pytest.mark.asyncio
async def test_access_key_name_survives_dispatch_recording_and_reload(hass, conversation_data):
    data, access_key = conversation_data
    result = await _dispatch_mcp("tools/call", 1, {"name": "get_capability_summary", "arguments": {}},
                                 access_key, hass, data, "127.0.0.1", "")
    body = json.loads(result[0]["result"]["content"][0]["text"])
    assert result[3] == "allowed"
    assert body["access_key_name"] == access_key.name
    assert "token_name" not in body
    entry = only(data.conversations)
    assert entry["metadata"]["access_key_name"] == access_key.name
    assert entry["metadata"]["access_key_id"] == access_key.id
    # The log may shorten a long summary; the name leads the body, so it survives the shortening.
    recorded = entry["events"][1]["payload"]["result"]["content"][0]["text"]
    assert recorded.startswith(json.dumps({"access_key_name": access_key.name})[:-1])
    # Re-sanitization on startup must retain the canonical identity too.
    saved = SimpleNamespace(async_load=AsyncMock(return_value={"entries": [entry]}))
    log = history.ConversationLog(saved)
    log.configure(data.store.get_settings())
    await log.async_load()
    loaded = only(log)
    assert loaded["metadata"]["access_key_name"] == access_key.name
    assert access_key.name in loaded["events"][1]["payload"]["result"]["content"][0]["text"]


def test_sanitizing_many_key_lines_stays_linear():
    """A line that looks like a YAML key must not rescan the whole text.

    The bound is generous for a slow machine: quadratic scanning takes minutes here.
    """
    started = time.monotonic()
    history.sanitized("key:\n" * 200_000, max_bytes=CONVERSATION_LOG_SCAN_BYTES)
    assert time.monotonic() - started < 5


@pytest.mark.parametrize("marker", ["service", "alarm_control_panel"])
def test_a_marker_anywhere_in_the_text_still_makes_a_code_block_a_secret(marker):
    text = "code: |\n  canary-block\nother: value\n" + "key:\n" * 3 + marker
    assert "canary-block" not in history.sanitized(text, max_bytes=100000)


def test_a_cut_string_is_scanned_as_service_context():
    block = "code: |\n  canary-block\n"
    assert "canary-block" not in history.sanitized(block + "x " * 200, max_bytes=100000, text_chars=200)
    assert "canary-block" in history.sanitized(block, max_bytes=100000)


async def test_loading_sanitizes_off_the_event_loop_and_publishes_on_it(conversation_data):
    import threading

    data, _ = conversation_data
    settings = data.store.get_settings()
    log = history.ConversationLog(SimpleNamespace(async_save=AsyncMock(), async_load=AsyncMock()))
    log.configure(settings)
    log.begin("voice", prompt="hello")
    await log.async_save()
    saved = log._store.async_save.call_args.args[0]
    log._store.async_load.return_value = deepcopy(saved)
    threads = []
    original = history.ConversationLog._load_rows

    def tracked(self, rows):
        threads.append(threading.current_thread())
        assert self is not restored
        original(self, rows)

    restored = history.ConversationLog(log._store)
    restored.configure(settings)
    history.ConversationLog._load_rows = tracked
    try:
        await restored.async_load()
    finally:
        history.ConversationLog._load_rows = original
    assert threads and threads[0] is not threading.current_thread()
    assert len(restored._entries) == 1 and restored._dirty


async def test_a_flush_copies_only_the_entries_that_changed(conversation_data, monkeypatch):
    data, _ = conversation_data
    log = history.ConversationLog(SimpleNamespace(async_save=AsyncMock(), async_load=AsyncMock()))
    log.configure(data.store.get_settings())
    quiet = log.begin("voice", prompt="quiet")
    busy = log.begin("voice", prompt="busy")
    await log.async_save()
    first = log._store.async_save.call_args.args[0]["entries"]
    log.event(busy, "tool_call", {"name": "get_state"})
    await log.async_save()
    second = log._store.async_save.call_args.args[0]["entries"]
    assert second[0] is first[0] and second[0]["id"] == quiet[1]
    assert second[1] is not first[1] and second[1]["tool_count"] == 1
    # Everything that changes an entry reaches the saved copy.
    assert second == [log.detail(quiet[1]), log.detail(busy[1])]


async def test_a_removed_entry_leaves_the_saved_copies(conversation_data):
    data, _ = conversation_data
    log = history.ConversationLog(SimpleNamespace(async_save=AsyncMock(), async_load=AsyncMock()))
    log.configure(data.store.get_settings())
    gone = log.begin("voice", prompt="gone")
    await log.async_save()
    log._remove(gone[1])
    await log.async_save()
    assert log._store.async_save.call_args.args[0]["entries"] == [] and not log._saved


def test_a_recorder_failure_names_its_cause(caplog):
    class Log:
        available = True

        @history.best_effort
        def record(self):
            raise RuntimeError("private text")

    Log().record()
    assert "type=RuntimeError" in caplog.text and "conversation_log_record" in caplog.text
    assert "private text" not in caplog.text


def test_a_recording_fault_stands_until_the_log_is_cleared():
    log = history.ConversationLog()
    log._settings = SimpleNamespace(log_entity_names=True, log_client_ip=False)
    with patch.object(history.ConversationLog, "entry", side_effect=RuntimeError):
        log.assign(("handle",), "prompt", "x")
    assert log.available is False
    log._save_failed = False
    assert log.available is False
    asyncio.run(log.async_clear())
    assert log.available is True


def test_a_failed_save_lasts_until_the_next_good_one():
    store = MagicMock()
    store.async_save = AsyncMock(side_effect=[OSError("disk"), None])
    log = history.ConversationLog(store)
    log._dirty = True
    asyncio.run(log.async_save())
    assert log.available is False
    log._dirty = True
    asyncio.run(log.async_save())
    assert log.available is True


def test_a_long_string_is_scanned_as_a_service_call_and_marked():
    tail = "x" * 300
    value = history.sanitized("code: abcd " + tail, max_bytes=10_000, text_chars=200)
    assert "abcd" not in value
    assert value.endswith("<text shortened>")
    assert len(value) < 260


@pytest.mark.parametrize("secret, probe", [
    ("phx_" + "ab12" * 16, "ab12ab12"),
    ("eyJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJhYmMifQ." + "S" * 40, "eyJpc3M"),
    ("sk-ant-api03-ABCDEFGHIJKLMNOPQRSTUVWXYZ", "ABCDEFGH"),
    ("https://user:pass-word-secret@example.test/", "pass-word"),
])
def test_a_token_across_the_scan_limit_does_not_survive_as_a_prefix(secret, probe):
    for pad in range(120, 200):
        value = history.sanitized("y " * (pad // 2) + secret + " tail", max_bytes=10_000, text_chars=200)
        assert probe not in value


def test_a_quoted_secret_across_the_scan_limit_is_hidden_to_the_cut():
    value = history.sanitized('{"password": "correct horse battery staple ' + "filler " * 100 + '"}',
                              max_bytes=10_000, text_chars=100)
    assert "horse" not in value and "filler" not in value


def test_a_cut_keeps_the_text_before_the_word_it_falls_in():
    assert history.clip_text("one two three", 9) == "one two "
    assert history.clip_text("one two three", 7) == "one "
    assert history.clip_text("short", 9) == "short"
    assert history.clip_text("opaque-word", 4) == ""


@pytest.mark.parametrize("limit", [0, -1, -5000])
def test_a_cut_with_nothing_left_keeps_nothing(limit):
    assert history.clip_text("y " * 1000, limit) == ""


def test_a_first_element_that_spends_the_budget_ends_the_list():
    value = history.sanitized(["x " * 500, "second", "third"], max_bytes=100_000, scan_chars=100)
    assert len(value) == 1


def test_a_key_as_long_as_the_budget_left_ends_the_object():
    # The object itself costs one, which leaves 99.
    assert history.sanitized({"k" * 99: "value", "later": "tail"}, max_bytes=100_000, scan_chars=100) == {}
    assert "k" * 98 in history.sanitized({"k" * 98: "v"}, max_bytes=100_000, scan_chars=100)


def test_empty_nodes_spend_the_budget_too():
    assert len(history.sanitized([[] for _ in range(1000)], max_bytes=100_000, scan_chars=100)) < 100


def test_a_value_past_the_depth_limit_is_hidden_rather_than_refused():
    deep: list = ["bottom"]
    for _ in range(CONVERSATION_LOG_MAX_DEPTH):
        deep = [deep]
    value = history.sanitized(deep, max_bytes=100_000, scan_chars=1000)
    assert history._REDACTED in str(value) and "bottom" not in str(value)


def test_a_shortened_string_counts_as_an_omission(conversation_data):
    data, _ = conversation_data
    log = history.recorder(data)
    handle = log.begin("voice", prompt="hello")
    log.event(handle, "tool_result", "x" * 200_000, outcome="allowed")
    log.finish(handle, response="done")
    assert "size_limit" in only(log)["omissions"]


async def test_a_lone_surrogate_in_a_streamed_reply_does_not_end_the_turn(conversation_data):
    data, _ = conversation_data
    access_key = SimpleNamespace(id="key", name="key")
    seen = []

    async def emit(name, payload):
        seen.append(payload.get("text"))

    @history.recorded_chat
    async def run(**kwargs):
        await kwargs["emit"]("assistant_delta", {"text": "ok "})
        await kwargs["emit"]("assistant_delta", {"text": "half \ud83d"})
        await kwargs["emit"]("assistant_delta", {"text": "\ude00 after"})
        return "done"

    result = await run(data=data, messages=[{"role": "user", "content": "hi"}], access_key=access_key,
                       emit=emit, provider=None)
    assert result == "done"
    assert seen == ["ok ", "half \ud83d", "\ude00 after"]
    assert only(history.recorder(data))["status"] == "completed"


def test_a_private_key_cut_by_the_scan_limit_stays_hidden():
    pem = "-----BEGIN PRIVATE KEY-----\n" + "A" * 400 + "\n-----END PRIVATE KEY-----"
    assert "AAAA" not in history.sanitized(pem, max_bytes=10_000, text_chars=100)


def test_a_short_string_is_left_as_it_was():
    assert history.sanitized("hello", max_bytes=100, text_chars=10) == "hello"
