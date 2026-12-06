"""A provider receipt's Text Sent holds the user's own words: never Phoenix's notes, never less than they typed.

The closing round's instruction and the turn's time note are Phoenix's, so they are left out
whether joined to the user's text, added as their own block, or sent as their own message. A
marker the user typed, followed by more text, keeps the whole message.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.agent_turn import _FINAL_ROUND_SYSTEM, _agentcli_time_context, _with_final_note, _with_time_context
from custom_components.phoenix_mcp.const import TIME_CONTEXT_LEAD
from custom_components.phoenix_mcp.routing.routing_statistics import _user_text

FINAL = _FINAL_ROUND_SYSTEM.strip()


def test_the_closing_instruction_sent_as_its_own_message_is_not_the_users():
    messages = [{"role": "user", "content": "turn on the light"},
                {"role": "assistant", "content": None, "tool_calls": []},
                {"role": "tool", "content": "done"}]
    last = _with_final_note(messages)[-1]
    assert last["content"] == FINAL
    assert _user_text(last, FINAL) is None


def test_the_closing_instruction_joined_to_the_users_text_is_left_out(hass: HomeAssistant):
    note = _agentcli_time_context(hass)
    for user in ({"role": "user", "content": "turn on the light"},
                 {"role": "user", "content": [{"type": "text", "text": "turn on the light"}]}):
        stamped = _with_final_note(_with_time_context([user], 0, note))[-1]
        assert _user_text(stamped, FINAL) == "turn on the light"


def test_a_marker_the_user_typed_keeps_the_rest_of_the_message(hass: HomeAssistant):
    typed = f"open the door{TIME_CONTEXT_LEAD}x] then unlock the safe"
    assert _user_text({"role": "user", "content": typed}) == typed
    stamped = _with_time_context([{"role": "user", "content": typed}], 0, _agentcli_time_context(hass))[0]
    assert _user_text(stamped) == typed
    opening = TIME_CONTEXT_LEAD.lstrip("\n") + "x] and the rest"
    assert _user_text({"role": "user", "content": opening}) == opening


def test_the_users_own_text_matching_the_closing_instruction_stays_without_a_closing_round():
    assert _user_text({"role": "user", "content": FINAL}) == FINAL
