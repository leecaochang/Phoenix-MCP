"""Tool-level loading in the loader and in both agent loops: when it applies, and how it declares.

The loader only declares definitions the access key's catalog already holds,
so the properties that matter are that nothing is dropped silently, that an
undeclared call never reaches the dispatcher, that eviction never takes a
tool from the round that loaded it, and that the account setting, the size
threshold and the provider's cap decide together whether a turn loads at all.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.phoenix_mcp import agent_chat, agent_turn
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.agent_recovery import AgentRecovery
from custom_components.phoenix_mcp.provider_constants import (
    AGENT_CHAT_LOAD_TOOLS_NAME, AGENT_CHAT_TOOL_LOADING_MIN_BYTES,
)
from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.tool_loading import (
    ToolLoader, ToolSearch, catalog_bytes, history_tool_calls, without_tool_search,
)
from tests.runtime_fixtures import patch_readers


def _tool(name: str, required: tuple[str, ...] = ()) -> dict:
    return {"name": name, "description": f"Does {name}. More detail follows.",
            "inputSchema": {"type": "object", "properties": {key: {"type": "string"} for key in required},
                            "required": list(required)}}


def _catalog(starting: int = 10, esphome: int = 4, dashboards: int = 3) -> list[dict]:
    """Generic starting tools plus tools the name fragments place in two deferred groups."""
    return ([_tool(f"plain_{i}") for i in range(starting)]
            + [_tool(f"esphome_tool_{i}", ("file",)) for i in range(esphome)]
            + [_tool(f"dashboard_tool_{i}") for i in range(dashboards)])


def _load(loader: ToolLoader, **arguments) -> tuple[dict, bool]:
    text, is_error = loader.load(arguments)
    return json.loads(text) if text.startswith("{") else {"text": text}, is_error


def test_no_loader_within_the_cap_or_without_deferrable_tools():
    assert ToolLoader.plan(_catalog(), 17) is None
    assert ToolLoader.plan(_catalog(), None) is None
    assert ToolLoader.plan([_tool(f"plain_{i}") for i in range(20)], 10) is None


def test_the_first_round_declares_the_starting_set_and_the_loader():
    loader = ToolLoader.plan(_catalog(), 14)
    names = [tool["name"] for tool in loader.round_tools()]
    assert names[0] == AGENT_CHAT_LOAD_TOOLS_NAME and len(names) == 11 and loader.capacity == 3
    assert loader.groups == {"esphome": [f"esphome_tool_{i}" for i in range(4)],
                             "dashboards": [f"dashboard_tool_{i}" for i in range(3)]}
    directory = loader.directory()
    assert all(f"- {name}: Does {name}." in directory for name in loader.deferred)
    assert "does not apply to the tools listed here" in directory


def test_names_load_what_exists_and_report_the_rest():
    loader = ToolLoader.plan(_catalog(), 14)
    loader.round_tools()
    body, is_error = _load(loader, names=["esphome_tool_0", "plain_1", "made_up"])
    assert not is_error
    assert body["loaded"] == ["esphome_tool_0"]
    assert body["required_arguments"] == {"esphome_tool_0": ["file"]}
    assert body["already_available"] == ["plain_1"] and body["unknown"] == ["made_up"]
    # The tool is callable only from the next round, when it is declared.
    assert loader.blocked("esphome_tool_0") is not None
    assert "esphome_tool_0" in [tool["name"] for tool in loader.round_tools()]
    assert loader.blocked("esphome_tool_0") is None


def test_a_group_that_does_not_fit_is_refused_whole():
    loader = ToolLoader.plan(_catalog(), 14)
    loader.round_tools()
    body, is_error = _load(loader, groups=["esphome"])
    assert is_error and body["groups_not_loaded"] == ["esphome"] and "loaded" not in body
    body, is_error = _load(loader, groups=["dashboards"])
    assert not is_error and body["loaded"] == [f"dashboard_tool_{i}" for i in range(3)]


def test_the_older_single_group_argument_still_loads():
    loader = ToolLoader.plan(_catalog(), 14)
    loader.round_tools()
    body, is_error = _load(loader, group="dashboards")
    assert not is_error and body["loaded"] == [f"dashboard_tool_{i}" for i in range(3)]


def test_a_round_never_evicts_what_it_loaded_but_the_next_round_can():
    loader = ToolLoader.plan(_catalog(), 14)
    loader.round_tools()
    _load(loader, names=["esphome_tool_0", "esphome_tool_1", "esphome_tool_2"])
    body, is_error = _load(loader, names=["esphome_tool_3"])
    assert is_error and body["not_loaded"] == ["esphome_tool_3"]
    loader.round_tools()
    loader.use("esphome_tool_0")
    body, _ = _load(loader, names=["esphome_tool_3"])
    # esphome_tool_0 was used last, so the least recently used one goes instead.
    assert body["loaded"] == ["esphome_tool_3"] and body["unloaded"] == ["esphome_tool_1"]


@pytest.mark.parametrize("arguments", [{}, {"names": "esphome_tool_0"}, {"names": [1]}, {"group": "zigbee"},
                                       {"groups": ["zigbee"]}, {"groups": "esphome"}, {"groups": []},
                                       {"names": ["esphome_tool_0"], "extra": True}, "esphome_tool_0"])
def test_malformed_load_requests_load_nothing(arguments):
    loader = ToolLoader.plan(_catalog(), 14)
    loader.round_tools()
    text, is_error = loader.load(arguments)
    assert is_error and "Nothing was loaded" in text
    assert [tool["name"] for tool in loader.round_tools()][-1] == "plain_9"



def _big(tool: dict) -> dict:
    """A tool with a description long enough that a catalog of ~150 passes the automatic threshold."""
    return {**tool, "description": tool["description"] + " " + "x" * 700}


def _large_catalog() -> list[dict]:
    return [_big(tool) for tool in _catalog(120, 20, 3)]


def test_automatic_loads_from_the_size_threshold_and_never_below_it():
    small, large = _catalog(120, 20, 3), _large_catalog()
    assert catalog_bytes(small) < AGENT_CHAT_TOOL_LOADING_MIN_BYTES <= catalog_bytes(large)
    assert ToolLoader.plan(small, None) is None
    loader = ToolLoader.plan(large, None)
    # Without a cap nothing is evicted and every group loads whole.
    assert loader is not None and loader.capacity is None
    loader.round_tools()
    body, is_error = _load(loader, groups=["esphome", "dashboards"])
    assert not is_error and len(body["loaded"]) == 23 and "unloaded" not in body


def test_the_account_setting_decides_below_the_cap_and_the_cap_decides_above_it():
    small, large = _catalog(), _large_catalog()
    assert ToolLoader.plan(small, None, mode="always") is not None
    assert ToolLoader.plan(large, None, mode="never") is None
    assert ToolLoader.plan(large, None, exempt=True) is None
    # Past the cap the complete catalog would be refused, so it loads whatever the setting.
    assert ToolLoader.plan(large, 128, mode="never") is not None
    assert ToolLoader.plan(large, 128, exempt=True) is not None


def test_voice_declares_device_control_from_the_start():
    catalog = _large_catalog() + [_big(_tool("intent__HassTurnOn")), _big(_tool("light__HassLightSet"))]
    voice = ToolLoader.plan(catalog, None, surface="voice")
    chat = ToolLoader.plan(catalog, None, surface="chat")
    assert "device_control" not in voice.groups and "intent__HassTurnOn" in [t["name"] for t in voice.round_tools()]
    assert chat.groups["device_control"] == ["intent__HassTurnOn", "light__HassLightSet"]


def test_core_tools_are_never_deferred():
    catalog = _large_catalog() + [_big(_tool("call_service")), _big(_tool("get_state"))]
    loader = ToolLoader.plan(catalog, None)
    assert {"call_service", "get_state"} <= {t["name"] for t in loader.starting} and not loader.deferred & {"call_service"}


def test_history_calls_are_read_from_both_provider_formats():
    messages = [
        {"role": "user", "content": "hi"},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "load_tools",
                                           "input": {"names": ["esphome_tool_0"]}}]},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "2", "type": "function", "function": {"name": "dashboard_tool_1", "arguments": "{}"}},
            {"id": "3", "type": "function", "function": {"name": "esphome_tool_2", "arguments": "not json"}}]},
    ]
    assert history_tool_calls(messages) == [("load_tools", {"names": ["esphome_tool_0"]}),
                                            ("dashboard_tool_1", {}), ("esphome_tool_2", None)]


def test_a_follow_up_keeps_what_the_conversation_loaded_or_used():
    loader = ToolLoader.plan(_large_catalog(), None)
    loader.restore([
        {"role": "assistant", "content": [{"type": "tool_use", "id": "1", "name": "load_tools",
                                           "input": {"groups": ["dashboards"]}}]},
        {"role": "assistant", "content": [{"type": "tool_use", "id": "2", "name": "esphome_tool_3", "input": {}},
                                          {"type": "tool_use", "id": "3", "name": "plain_1", "input": {}}]},
    ])
    declared = [t["name"] for t in loader.round_tools()]
    assert declared[-4:] == ["dashboard_tool_0", "dashboard_tool_1", "dashboard_tool_2", "esphome_tool_3"]
    assert loader.blocked("esphome_tool_3") is None and loader.blocked("esphome_tool_0") is not None


def test_restoring_under_a_cap_keeps_the_newest_that_fit():
    loader = ToolLoader.plan(_catalog(), 14)
    loader.restore([{"role": "assistant", "content": [
        {"type": "tool_use", "id": str(i), "name": f"esphome_tool_{i}", "input": {}} for i in range(4)]}])
    assert [t["name"] for t in loader.round_tools()][-3:] == ["esphome_tool_1", "esphome_tool_2", "esphome_tool_3"]


def test_restoring_under_a_cap_keeps_a_tool_called_again_late_in_the_conversation():
    loader = ToolLoader.plan(_catalog(), 13)
    assert loader.capacity == 2
    loader.restore([{"role": "assistant", "content": [
        {"type": "tool_use", "id": str(i), "name": name, "input": {}}
        for i, name in enumerate(["esphome_tool_0", "esphome_tool_1", "esphome_tool_2", "esphome_tool_0"])]}])
    assert [t["name"] for t in loader.round_tools()][-2:] == ["esphome_tool_2", "esphome_tool_0"]


def test_groups_in_one_load_share_the_room_left():
    loader = ToolLoader.plan(_catalog(), 15)
    assert loader.capacity == 4
    loader.round_tools()
    body, is_error = _load(loader, groups=["dashboards", "esphome"])
    assert not is_error
    assert body["loaded"] == [f"dashboard_tool_{i}" for i in range(3)]
    assert body["groups_not_loaded"] == ["esphome"] and "not_loaded" not in body

    loader = ToolLoader.plan(_catalog(), 15)
    loader.round_tools()
    body, _ = _load(loader, names=["esphome_tool_0", "esphome_tool_1"], groups=["dashboards"])
    assert body["loaded"] == ["esphome_tool_0", "esphome_tool_1"] and body["groups_not_loaded"] == ["dashboards"]


class _Scripted:
    """A provider replaying scripted rounds and recording what each request declared."""

    # A provider that caps the tools array, so a large catalog is declared in parts.
    kind = "groq"

    def __init__(self, turns: list[list[dict]]) -> None:
        self.turns, self.i = turns, 0
        self.declared: list[list[str]] = []
        self.system_prompts: list[str] = []

    def format_tools(self, tools):
        return tools

    def append_assistant(self, messages, msg):
        messages.append(msg)

    def append_tool_results(self, messages, results):
        messages.append({"role": "user", "tool_results": results})

    async def stream_turn(self, session, *, system_prompt, messages, tools, options):
        self.declared.append([tool["name"] for tool in tools])
        self.system_prompts.append(system_prompt)
        turn = self.turns[self.i]
        self.i += 1
        for event in turn:
            yield event


def _call(call_id: str, name: str, arguments: dict) -> dict:
    return {"type": llm_base.EV_TOOL, "id": call_id, "name": name, "input": arguments}


def _done(stop_reason: str) -> dict:
    return {"type": llm_base.EV_DONE, "stop_reason": stop_reason, "assistant_msg": {"role": "assistant", "content": []}}


def _script() -> list[list[dict]]:
    # Round 1 loads a tool and, in the same response, calls a deferred tool it
    # never declared. Round 2 calls the loaded tool. Round 3 answers.
    return [
        [_call("a", AGENT_CHAT_LOAD_TOOLS_NAME, {"names": ["esphome_tool_0"]}),
         _call("b", "esphome_tool_1", {"file": "x.yaml"}), _done("tool_use")],
        [_call("c", "esphome_tool_0", {"file": "x.yaml"}), _done("tool_use")],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ]


def _data() -> MagicMock:
    data = MagicMock()
    data.agent_recovery = AgentRecovery()
    data.shutting_down = False
    data.store.get_settings.return_value = GlobalSettings()
    live = MagicMock(id="tid")
    live.is_valid.return_value = True
    data.store.get_access_key_by_id.return_value = live
    return data


def _assert_loading_turn(provider: _Scripted, dispatch: AsyncMock, results: list[dict]) -> None:
    starting = [f"plain_{i}" for i in range(120)]
    assert provider.declared[0] == [AGENT_CHAT_LOAD_TOOLS_NAME, *starting]
    assert provider.declared[1] == [AGENT_CHAT_LOAD_TOOLS_NAME, *starting, "esphome_tool_0"]
    assert all(len(names) <= 128 for names in provider.declared)
    assert "[esphome]" in provider.system_prompts[0] and "- esphome_tool_1:" in provider.system_prompts[0]
    # Only the declared, loaded tool reached the dispatcher.
    assert [call.args[2]["name"] for call in dispatch.await_args_list] == ["esphome_tool_0"]
    first = results[0]
    assert [r["tool_use_id"] for r in first] == ["a", "b"]
    assert json.loads(first[0]["result_text"])["loaded"] == ["esphome_tool_0"] and not first[0]["is_error"]
    assert first[1]["is_error"] and "is not loaded" in first[1]["result_text"]


@pytest.mark.asyncio
async def test_agent_chat_declares_in_parts_and_never_dispatches_an_undeclared_call(hass):
    provider = _Scripted(_script())
    dispatch = AsyncMock(return_value=({"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))
    events: list = []

    async def emit(name, payload):
        events.append((name, payload))

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(120, 20, 3)), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        messages = await agent_chat.async_run_agent_turn(
            hass=hass, data=_data(), access_key=MagicMock(), provider=provider, session=MagicMock(), messages=[],
            options={}, client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event())

    _assert_loading_turn(provider, dispatch, [m["tool_results"] for m in messages if "tool_results" in m])
    shown = [payload["name"] for name, payload in events if name == "tool_result"]
    assert shown == [AGENT_CHAT_LOAD_TOOLS_NAME, "esphome_tool_1", "esphome_tool_0"]
    assert not [payload for name, payload in events if name == "error"]


@pytest.mark.asyncio
async def test_the_headless_loop_loads_the_same_way(hass):
    provider = _Scripted(_script())
    dispatch = AsyncMock(return_value=({"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))
    data = _data()
    access_key = data.store.get_access_key_by_id.return_value
    captured: list[list[dict]] = []
    original = provider.append_tool_results

    def append(messages, results):
        captured.append(results)
        original(messages, results)

    provider.append_tool_results = append
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(120, 20, 3)), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        result = await agent_turn._run_headless_turn(hass, data, access_key, provider, None, "http://h",
                                                   system="s", seed="build it", client_ip="voice", max_iterations=4)

    assert result.outcome == agent_turn.TURN_OK and result.text == "Done."
    _assert_loading_turn(provider, dispatch, captured)


@pytest.mark.asyncio
async def test_a_small_catalog_without_a_cap_keeps_the_complete_catalog(hass):
    provider = _Scripted([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
    provider.kind = "deepseek"
    data = _data()
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(120, 20, 3)):
        await agent_turn._run_headless_turn(hass, data, data.store.get_access_key_by_id.return_value, provider, None,
                                          "http://h", system="s", seed="hi", client_ip="voice", max_iterations=2)
    assert len(provider.declared[0]) == 143 and AGENT_CHAT_LOAD_TOOLS_NAME not in provider.declared[0]
    assert "Deferred tools" not in provider.system_prompts[0]


@pytest.mark.asyncio
async def test_an_uncapped_provider_loads_a_large_catalog_unless_the_account_says_never(hass):
    data = _data()
    declared: dict[str, list[str]] = {}
    for mode in ("auto", "never"):
        provider = _Scripted([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
        provider.kind, provider.cfg = "deepseek", MagicMock(tool_loading=mode)
        with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_large_catalog()):
            await agent_turn._run_headless_turn(hass, data, data.store.get_access_key_by_id.return_value, provider, None,
                                              "http://h", system="s", seed="hi", client_ip="voice", max_iterations=2)
        declared[mode] = provider.declared[0]
        assert ("Tools not loaded yet" in provider.system_prompts[0]) is (mode == "auto")
    assert declared["auto"] == [AGENT_CHAT_LOAD_TOOLS_NAME, *(f"plain_{i}" for i in range(120))]
    assert len(declared["never"]) == 143


@pytest.mark.asyncio
async def test_home_companion_keeps_its_complete_catalog(hass):
    data = _data()
    access_key = data.store.get_access_key_by_id.return_value
    access_key.persona = "home_companion"
    provider = _Scripted([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
    provider.kind, provider.cfg = "deepseek", MagicMock(tool_loading="always")
    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_large_catalog()):
        await agent_turn._run_headless_turn(hass, data, access_key, provider, None, "http://h", system="s", seed="hi",
                                          client_ip="voice", max_iterations=2)
    assert AGENT_CHAT_LOAD_TOOLS_NAME not in provider.declared[0]


@pytest.mark.asyncio
async def test_agent_chat_carries_loaded_tools_into_the_next_message(hass):
    provider = _Scripted([[_call("c", "esphome_tool_0", {"file": "x.yaml"}), _done("tool_use")],
                          [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")]])
    provider.kind, provider.cfg = "deepseek", MagicMock(tool_loading="always")
    dispatch = AsyncMock(return_value=({"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))
    history = [{"role": "user", "content": "first"},
               {"role": "assistant", "content": [{"type": "tool_use", "id": "a", "name": AGENT_CHAT_LOAD_TOOLS_NAME,
                                                  "input": {"names": ["esphome_tool_0"]}}]},
               {"role": "user", "content": "compile it"}]

    async def emit(name, payload):
        return None

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(10, 4, 3)), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        await agent_chat.async_run_agent_turn(
            hass=hass, data=_data(), access_key=MagicMock(), provider=provider, session=MagicMock(), messages=history,
            options={}, client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event())

    assert provider.declared[0][-1] == "esphome_tool_0"
    assert [call.args[2]["name"] for call in dispatch.await_args_list] == ["esphome_tool_0"]


# --- Anthropic's tool search -------------------------------------------------------------------


def _claude(model: str = "claude-sonnet-5-5", mode: str = "auto"):
    return MagicMock(kind="claude", cfg=MagicMock(model=model, tool_loading=mode))


def test_tool_search_is_for_supported_claude_models_at_any_size():
    small = _catalog()
    assert ToolSearch.plan(small, "claude", "claude-sonnet-5-5") is not None
    assert ToolSearch.plan(small, "claude", "claude-haiku-5-5") is not None
    assert ToolSearch.plan(small, "claude", "claude-opus-4-8") is not None
    assert ToolSearch.plan(small, "claude", "claude-haiku-4-5-20251001") is None
    assert ToolSearch.plan(small, "minimax", "claude-sonnet-5-5") is None
    assert ToolSearch.plan(small, "deepseek", "deepseek-flash") is None
    assert ToolSearch.plan(small, "claude", "claude-sonnet-5-5", mode="never") is None
    assert ToolSearch.plan(small, "claude", "claude-sonnet-5-5", exempt=True) is None


def test_tool_search_declares_everything_once_with_deferred_tools_marked():
    catalog = _catalog(3, 2, 1) + [_tool("intent__HassTurnOn")]
    search = ToolSearch.plan(catalog, "claude", "claude-sonnet-5-5")
    formatted = [{"name": t["name"], "description": "d", "input_schema": {}} for t in catalog]
    declared = search.request_tools(formatted)
    assert declared[0] == {"type": "tool_search_tool_bm25_20251119", "name": "tool_search_tool_bm25"}
    deferred = {t["name"] for t in declared[1:] if t.get("defer_loading")}
    assert deferred == {"esphome_tool_0", "esphome_tool_1", "dashboard_tool_0", "intent__HassTurnOn"}
    assert {t["name"] for t in declared[1:]} == {t["name"] for t in catalog}
    note = search.note()
    assert "tool search" in note and "esphome (" in note and "dashboards (" in note and "device control (" in note


def test_voice_keeps_device_control_out_of_tool_search():
    catalog = _catalog(3, 2, 1) + [_tool("intent__HassTurnOn")]
    search = ToolSearch.plan(catalog, "claude", "claude-sonnet-5-5", surface="voice")
    assert "intent__HassTurnOn" not in search.deferred and "device_control" not in search.groups


def test_search_blocks_are_stripped_for_a_turn_without_tool_search():
    history = [{"role": "user", "content": "hi"},
               {"role": "assistant", "content": [
                   {"type": "server_tool_use", "id": "s", "name": "tool_search_tool_bm25", "input": {}},
                   {"type": "tool_search_tool_result", "tool_use_id": "s", "content": {}},
                   {"type": "text", "text": "Done."}]}]
    stripped = without_tool_search(history)
    assert stripped[1]["content"] == [{"type": "text", "text": "Done."}] and stripped[0] is history[0]
    assert len(history[1]["content"]) == 3


@pytest.mark.asyncio
async def test_agent_chat_on_claude_sends_the_same_searchable_catalog_every_round(hass):
    provider = _Scripted([
        [_call("a", "esphome_tool_0", {"file": "x.yaml"}),
         {"type": llm_base.EV_DONE, "stop_reason": "tool_use", "assistant_msg": {"role": "assistant", "content": [
             {"type": "server_tool_use", "id": "s", "name": "tool_search_tool_bm25", "input": {"query": "esphome"}}]}}],
        [{"type": llm_base.EV_DONE, "stop_reason": "pause_turn", "assistant_msg": {"role": "assistant", "content": [
            {"type": "server_tool_use", "id": "s2", "name": "tool_search_tool_bm25", "input": {}}]}}],
        [{"type": llm_base.EV_TEXT, "text": "Done."}, _done("end_turn")],
    ])
    provider.kind, provider.cfg = "claude", MagicMock(model="claude-sonnet-5-5", tool_loading="auto")
    dispatch = AsyncMock(return_value=({"result": {"content": [{"type": "text", "text": "ok"}]}}, "m", "r", "allowed"))

    async def emit(name, payload):
        return None

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(10, 4, 3)), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._dispatch_mcp", dispatch):
        await agent_chat.async_run_agent_turn(
            hass=hass, data=_data(), access_key=MagicMock(), provider=provider, session=MagicMock(), messages=[],
            options={}, client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event())

    # Three rounds: the tool round, the paused search the loop sent back, and the answer.
    assert len(provider.declared) == 3 and provider.declared[0] == provider.declared[1] == provider.declared[2]
    assert provider.declared[0][0] == "tool_search_tool_bm25" and AGENT_CHAT_LOAD_TOOLS_NAME not in provider.declared[0]
    assert "available through tool search" in provider.system_prompts[0]
    assert [call.args[2]["name"] for call in dispatch.await_args_list] == ["esphome_tool_0"]


@pytest.mark.asyncio
async def test_agent_chat_strips_search_blocks_when_the_turn_does_not_search(hass):
    seen: list = []
    provider = _Scripted([[{"type": llm_base.EV_TEXT, "text": "Hi."}, _done("end_turn")]])
    provider.kind, provider.cfg = "deepseek", MagicMock(tool_loading="auto")
    original = provider.stream_turn

    async def recording(session, *, system_prompt, messages, tools, options):
        seen.append(messages)
        async for event in original(session, system_prompt=system_prompt, messages=messages, tools=tools, options=options):
            yield event

    provider.stream_turn = recording
    history = [{"role": "user", "content": "first"},
               {"role": "assistant", "content": [
                   {"type": "server_tool_use", "id": "s", "name": "tool_search_tool_bm25", "input": {}},
                   {"type": "text", "text": "Answer."}]},
               {"role": "user", "content": "next"}]

    async def emit(name, payload):
        return None

    with patch_readers("custom_components.phoenix_mcp.tool_catalog.build_mcp_tool_list", return_value=_catalog(10, 4, 3)), \
            patch_readers("custom_components.phoenix_mcp.tool_dispatch._build_instructions", return_value="sys"):
        await agent_chat.async_run_agent_turn(
            hass=hass, data=_data(), access_key=MagicMock(), provider=provider, session=MagicMock(), messages=history,
            options={}, client_ip="agentcli", base_url="http://h", emit=emit, cancel=asyncio.Event())

    sent = seen[0][1]["content"]
    assert sent == [{"type": "text", "text": "Answer."}]
