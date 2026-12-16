"""The cards an approved dashboard change would alter, as Review draws them, and who may see them.

A card change keeps the whole top-level card before and after, wrapper and styles included, for the
reviewing administrator. The layout is stored and changed through Home Assistant's own lovelace
storage and the real Confirm gate, so the recorded cards are the ones a person would approve. The
administrator sees entities hidden from the access key; nothing the agent is told may name them.
"""

from __future__ import annotations

import asyncio
import copy
import json
import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from homeassistant.components import persistent_notification
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree
from custom_components.phoenix_mcp.agent_chat import async_run_agent_turn
from custom_components.phoenix_mcp.approvals import (
    STATUS_REJECTED, async_update_approval_status, fire_approval_resolved_event, get_approval,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import (
    DASHBOARD_PREVIEW_MAX_CARDS, DASHBOARD_PREVIEW_MAX_CHARS, DOMAIN,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.llm import base as llm_base
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_common import _review_outline
from custom_components.phoenix_mcp.tool_dispatch import _dispatch_mcp
from custom_components.phoenix_mcp.tools import lovelace
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_get_lovelace_config, async_save_lovelace_config
from tests.runtime_fixtures import with_expected_hash

MISSING, HIDDEN = "sensor.washer_gone", "sensor.hidden_meter"
WRAPPED = {
    "type": "custom:mod-card", "style": "ha-card { border: 2px solid teal; }",
    "card": {"type": "custom:vertical-stack-in-card", "title": "Utility", "cards": [
        {"type": "entities", "entities": [MISSING, HIDDEN, "light.utility"]}]},
}
PLAIN = {"type": "markdown", "content": "Hello"}
LAYOUT = {"views": [
    {"title": "Rooms", "path": "rooms", "badges": ["light.utility"], "cards": [PLAIN, WRAPPED]},
    {"title": "Grid", "header": {"card": {"type": "markdown", "content": "Top"}},
     "sections": [{"type": "grid", "cards": [{"type": "tile", "entity": "light.utility"}]}]},
]}
ROW = ["views", 0, "cards", 1, "card", "cards", 0, "entities", 0]


def _set(path, value):
    return {"path": path, "kind": "set", "value": value}


def _remove(path):
    return {"path": path, "kind": "remove"}


def _append(path, value):
    return {"path": path, "kind": "append", "value": value}


class Home:
    """A dashboard, a Confirm access key and the dispatcher an MCP client reaches."""

    def __init__(self, hass, data, access_key) -> None:
        self.hass, self.data, self.access_key = hass, data, access_key

    async def call(self, name, args):
        """(result text, outcome) of one tool call through the dispatcher."""
        response, _method, _resource, outcome = await _dispatch_mcp(
            "tools/call", 1, {"name": name, "arguments": args}, self.access_key, self.hass, self.data,
            "legacy", "http://example")
        return response["result"]["content"][0]["text"], outcome

    async def queue(self, name, args):
        """Queue a change for approval: (what the agent was told, the stored approval)."""
        text, outcome = await self.call(name, await with_expected_hash(self.hass, name, args))
        assert outcome == "pending_approval", text
        return text, get_approval(self.data.store, json.loads(text)["approval_id"])

    async def preview(self, *changes):
        """The stored preview of a patch."""
        _text, record = await self.queue("patch_dashboard", {"changes": copy.deepcopy(list(changes))})
        return record.diff["preview"]


@pytest.fixture
async def home(hass, access_key_store):
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    access_key, _raw = await access_key_store.async_create_access_key("cards", "admin", rate_limit_requests=0)
    access_key.cap_lovelace_write = "confirm"
    access_key.permissions = PermissionTree(domains={"light": PermissionNode(state="GREEN")})
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=AuditLog(), versions=VersionStore())
    hass.data[DOMAIN] = data
    hass.states.async_set("light.utility", "on")
    hass.states.async_set(HIDDEN, "5")
    await async_save_lovelace_config(hass, None, copy.deepcopy(LAYOUT))
    return Home(hass, data, access_key)


def _repaired():
    card = copy.deepcopy(WRAPPED)
    card["card"]["cards"][0]["entities"][0] = "light.utility"
    return card


class TestPatchedCards:
    async def test_a_nested_change_keeps_the_whole_card_around_it(self, home):
        preview = await home.preview(_set(ROW, "light.utility"))
        assert preview["cards"] == [{"path": "views[0].cards[1]", "before": WRAPPED, "after": _repaired()}]
        assert preview["card_drawing"] is True and "not_drawn" not in preview

    @pytest.mark.parametrize("card, drawn", [
        ({"type": "custom:button-card", "entity": "light.utility"}, True),
        ({"type": "custom:button-card", "template": []}, True),
        ({"type": "custom:other-card", "template": "room"}, True),
        ({"type": "custom:apexcharts-card", "series": []}, True),
        ({"type": "custom:apexcharts-card", "config_templates": "base"}, False),
        ({"type": "custom:decluttering-card", "template": "room"}, False),
        ({"type": "custom:streamline-card", "template": "room"}, False),
        ({"type": "custom:button-card", "template": "room"}, False),
        ({"type": "custom:button-card", "template": ["base", "room"]}, False),
        ({"type": "vertical-stack", "cards": [PLAIN, {"type": "custom:button-card", "template": "room"}]}, False),
    ])
    async def test_a_card_naming_a_dashboard_template_is_kept_but_not_drawn(self, home, card, drawn):
        preview = await home.preview(_append(["views", 0, "cards"], card))
        assert preview["cards"][0]["after"] == card
        assert ("card_drawing" in preview) is drawn

    def test_the_panel_names_the_same_template_cards(self):
        source = (Path(__file__).parents[1] / "frontend_src/components/DashboardPreview.tsx").read_text()
        listed = re.search(r"DASHBOARD_TEMPLATE_KEYS = new Map<unknown, string>\(\[(.*?)\]\);", source, re.S)
        assert dict(re.findall(r'\["([^"]+)", "([^"]+)"\]', listed[1])) == lovelace._DASHBOARD_TEMPLATE_KEYS

    async def test_several_changes_in_one_card_are_one_card(self, home):
        preview = await home.preview(_set(ROW, "light.utility"), _set(["views", 0, "cards", 1, "card", "title"], "Wash"))
        (card,) = preview["cards"]
        assert card["before"] == WRAPPED and card["after"]["card"]["title"] == "Wash"
        assert card["after"]["card"]["cards"][0]["entities"][0] == "light.utility"

    async def test_section_and_header_cards_count_as_top_level_cards(self, home):
        preview = await home.preview(
            _set(["views", 1, "sections", 0, "cards", 0, "name"], "Lamp"),
            _set(["views", 1, "header", "card", "content"], "Bottom"))
        assert [(card["path"], card["before"], card["after"]) for card in preview["cards"]] == [
            ("views[1].sections[0].cards[0]", {"type": "tile", "entity": "light.utility"},
             {"type": "tile", "entity": "light.utility", "name": "Lamp"}),
            ("views[1].header.card", {"type": "markdown", "content": "Top"}, {"type": "markdown", "content": "Bottom"})]

    async def test_a_removed_card_has_only_a_before_and_an_added_one_only_an_after(self, home):
        preview = await home.preview(_remove(["views", 0, "cards", 0]), _append(["views", 0, "cards"], {"type": "clock"}))
        assert preview["cards"] == [
            {"path": "views[0].cards[0]", "before": PLAIN, "after": None},
            {"path": "views[0].cards[1]", "before": None, "after": {"type": "clock"}}]

    async def test_a_card_is_followed_when_an_earlier_change_shifts_its_index(self, home):
        shifted = ["views", 0, "cards", 0, *ROW[4:]]
        preview = await home.preview(_remove(["views", 0, "cards", 0]), _set(shifted, "light.utility"))
        assert preview["cards"] == [
            {"path": "views[0].cards[0]", "before": PLAIN, "after": None},
            {"path": "views[0].cards[1]", "before": WRAPPED, "after": _repaired()}]

    async def test_a_card_is_followed_when_its_view_moves(self, home):
        preview = await home.preview(
            _remove(["views", 0]), _set(["views", 0, "sections", 0, "cards", 0, "name"], "Lamp"))
        assert [card["path"] for card in preview["cards"]] == ["views[1].sections[0].cards[0]"]
        assert preview["cards"][0]["before"] == {"type": "tile", "entity": "light.utility"}
        assert preview["not_drawn"] == 1

    async def test_a_replaced_card_keeps_what_it_replaced(self, home):
        preview = await home.preview(_set(["views", 0, "cards", 0], {"type": "clock"}),
                                     _set(["views", 0, "cards", 0, "title"], "Time"))
        assert preview["cards"] == [
            {"path": "views[0].cards[0]", "before": PLAIN, "after": {"type": "clock", "title": "Time"}}]

    @pytest.mark.parametrize("changes", [
        [_set(["views", 0, "title"], "Home")],
        [_set(["views", 0, "badges", 0], "light.other")],
        [_set(["views", 0, "cards"], [PLAIN])],
        [_set(["views", 0, "cards"], [PLAIN]), _set(["views", 0, "cards", 0, "content"], "Bye")],
        [_append(["views", 0, "cards"], PLAIN), _remove(["views", 0, "cards", 2])],
        [_set(["views", 0, "cards", 0, "content"], "Bye"), _remove(["views", 0])],
    ], ids=["view option", "badge", "card list", "card of a replaced list", "added then removed", "its view removed"])
    async def test_a_change_that_is_not_one_cards_stays_in_the_diff(self, home, changes):
        preview = await home.preview(*changes)
        assert "cards" not in preview and "card_drawing" not in preview and "not_drawn" not in preview
        assert len(preview["changes"]) == len(changes)

    async def test_a_card_stored_under_a_strategy_is_never_shown_so_never_drawn(self, home):
        layout = copy.deepcopy(LAYOUT)
        layout["views"][0]["strategy"] = {"type": "original-states"}
        await async_save_lovelace_config(home.hass, None, layout)
        assert "cards" not in await home.preview(_set(["views", 0, "cards", 0, "content"], "Bye"))

    async def test_a_mixed_patch_counts_what_it_does_not_draw(self, home):
        _text, record = await home.queue("patch_dashboard", {"changes": [
            _set(["views", 0, "title"], "Home"), _set(["views", 0, "cards", 0, "content"], "Bye")]})
        preview = record.diff["preview"]
        assert [card["path"] for card in preview["cards"]] == ["views[0].cards[0]"] and preview["not_drawn"] == 1
        assert "views[0].title" in record.diff["after"] and "Bye" in record.diff["after"]

    async def test_a_value_the_patch_then_edits_is_written_once(self, home):
        """Each reading of the request starts from the same request, so nothing is appended twice."""
        home.access_key.cap_lovelace_write = "allow"
        args = {"changes": [_append(["views", 0, "cards"], {"type": "entities", "entities": []}),
                            _append(["views", 0, "cards", 2, "entities"], "light.utility")]}
        text, outcome = await home.call("patch_dashboard", await with_expected_hash(home.hass, "patch_dashboard", args))
        assert outcome == "allowed", text
        stored = await async_get_lovelace_config(home.hass, None)
        assert stored["views"][0]["cards"][2] == {"type": "entities", "entities": ["light.utility"]}


class TestBounds:
    async def test_cards_past_the_count_are_left_to_the_diff_and_counted(self, home):
        cards = [{"type": "markdown", "content": str(index)} for index in range(DASHBOARD_PREVIEW_MAX_CARDS + 2)]
        await async_save_lovelace_config(home.hass, None, {"views": [{"cards": cards}]})
        preview = await home.preview(*[_set(["views", 0, "cards", index, "title"], "T") for index in range(len(cards))])
        assert len(preview["cards"]) == DASHBOARD_PREVIEW_MAX_CARDS and preview["not_drawn"] == 2

    async def test_a_card_past_the_size_is_left_out_alone(self, home):
        big = {"type": "markdown", "content": "x" * DASHBOARD_PREVIEW_MAX_CHARS}
        await async_save_lovelace_config(home.hass, None, {"views": [{"cards": [big, PLAIN]}]})
        preview = await home.preview(_set(["views", 0, "cards", 0, "title"], "T"), _set(["views", 0, "cards", 1, "title"], "T"))
        assert [card["path"] for card in preview["cards"]] == ["views[0].cards[1]"] and preview["not_drawn"] == 1
        alone = await home.preview(_set(["views", 0, "cards", 0, "title"], "T"))
        assert "cards" not in alone and "card_drawing" not in alone and alone["not_drawn"] == 1


CARD_OPS = [
    ("patch_dashboard", {"changes": [_set(ROW, "light.utility")]}, WRAPPED, _repaired()),
    ("edit_dashboard_card", {"view_index": 0, "card_index": 1, "card": PLAIN}, WRAPPED, PLAIN),
    ("delete_dashboard_card", {"view_index": 0, "card_index": 1}, WRAPPED, None),
]


class TestWhoSeesTheCards:
    @pytest.mark.parametrize("tool,args,before,after", CARD_OPS, ids=[row[0] for row in CARD_OPS])
    async def test_the_reviewer_sees_hidden_entities_and_the_agent_never_does(self, home, tool, args, before, after):
        events = []
        for kind in ("requested", "resolved"):
            home.hass.bus.async_listen(f"{DOMAIN}_approval_{kind}", lambda event: events.append(event.data))
        told, record = await home.queue(tool, copy.deepcopy(args))
        assert record.diff["preview"]["cards"] == [{"path": "views[0].cards[1]", "before": before, "after": after}]
        assert HIDDEN in json.dumps(record.diff["preview"]) and "<redacted>" not in json.dumps(record.diff)
        if tool != "patch_dashboard":
            assert HIDDEN in record.diff["before"]
        heard = [told, (await home.call("get_approval_status", {"approval_id": record.id}))[0],
                 (await home.call("wait_for_approval", {"approval_ids": [record.id], "timeout": 1}))[0]]
        rejected = await async_update_approval_status(
            home.data.store, record.id, status=STATUS_REJECTED, closure_reason="Not this one")
        fire_approval_resolved_event(home.hass, rejected)
        await home.hass.async_block_till_done()
        heard += [(await home.call("get_approval_status", {"approval_id": record.id}))[0],
                  (await home.call("wait_for_approval", {"approval_ids": [record.id], "timeout": 1}))[0]]
        notices = persistent_notification._async_get_or_create_notifications(home.hass)
        assert len(events) == 2 and notices
        for text in [*heard, json.dumps(events, default=str), json.dumps(notices, default=str)]:
            assert HIDDEN not in text and MISSING not in text and "mod-card" not in text

    async def test_an_agent_chat_turn_gives_the_model_none_of_it(self, home):
        sent: list[str] = []
        args = await with_expected_hash(home.hass, "patch_dashboard", {"changes": [_set(ROW, "light.utility")]})

        class Provider:
            """Proposes the repair, then ends the turn, keeping what the model was sent."""

            def format_tools(self, tools):
                return tools

            def append_assistant(self, messages, message):
                messages.append(message)

            def append_tool_results(self, messages, results):
                messages.append({"role": "user", "tool_results": results})

            async def stream_turn(self, session, *, system_prompt, messages, tools, options):
                sent.append(json.dumps(messages, default=str))
                if len(sent) == 1:
                    yield {"type": llm_base.EV_TOOL, "id": "t1", "name": "patch_dashboard", "input": args}
                yield {"type": llm_base.EV_DONE, "stop_reason": "tool_use" if len(sent) == 1 else "end_turn",
                       "assistant_msg": {"role": "assistant", "content": "ok"}}

        shown: list[dict] = []

        async def emit(name, payload):
            if name == "approval_required":
                shown.append(payload)
                rejected = await async_update_approval_status(
                    home.data.store, payload["approval_id"], status=STATUS_REJECTED, closure_reason="Not this one")
                fire_approval_resolved_event(home.hass, rejected)

        async with asyncio.timeout(10):
            messages = await async_run_agent_turn(
                hass=home.hass, data=home.data, access_key=home.access_key, provider=Provider(), session=MagicMock(),
                messages=[{"role": "user", "content": "Repair the card"}], options={}, client_ip="agentcli",
                base_url="http://example", emit=emit, cancel=asyncio.Event())
        assert HIDDEN in json.dumps(shown[0]["diff"])  # the administrator's own chat window
        assert len(sent) == 2 and "Not this one" in sent[1] and "review_showed" in sent[1]
        assert HIDDEN not in sent[1] and "mod-card" not in sent[1] and HIDDEN not in json.dumps(messages, default=str)

    async def test_only_a_sign_in_value_is_masked_in_the_preview(self, home):
        card = {"type": "custom:camera-card", "access_token": "c2lnbi1pbi12YWx1ZQ", "password": "porch", "entity": HIDDEN}
        await async_save_lovelace_config(home.hass, None, {"views": [{"cards": [card]}]})
        _text, record = await home.queue("patch_dashboard", {"changes": [_set(["views", 0, "cards", 0, "title"], "Cam")]})
        masked = {**card, "access_token": "<redacted>"}
        assert record.diff["preview"]["cards"] == [
            {"path": "views[0].cards[0]", "before": masked, "after": {**masked, "title": "Cam"}}]

    async def test_a_patched_sign_in_value_is_masked_on_its_own_too(self, home):
        old, new = "c2lnbi1pbi12YWx1ZQ", "bmV3LXNpZ24taW4"
        card = {"type": "custom:camera-card", "access_token": old, "name": "Porch"}
        await async_save_lovelace_config(home.hass, None, {"views": [{"cards": [card]}]})
        token = _set(["views", 0, "cards", 0, "access_token"], new)
        for changes in ([token], [token, _set(["views", 0, "cards", 0, "name"], "Door")]):
            _text, record = await home.queue("patch_dashboard", {"changes": changes})
            assert old not in json.dumps(record.diff) and new not in json.dumps(record.diff)
        assert "Porch" in record.diff["before"] and "Door" in record.diff["after"]


class TestWhatTheAgentHearsAboutTheReview:
    DRAWING = "a live drawing of each changed card, before and after"

    @pytest.mark.parametrize("tool,args,drawn", [
        ("patch_dashboard", {"changes": [_set(ROW, "light.utility")]}, True),
        ("add_dashboard_card", {"view_index": 0, "card": PLAIN}, True),
        ("delete_dashboard_card", {"view_index": 0, "card_index": 0}, True),
        ("add_dashboard_card", {"view_index": 0, "card": {"type": "markdown", "content": "{{ now() }}"}}, False),
        ("patch_dashboard", {"changes": [_set(["views", 0, "title"], "Home")]}, False),
    ], ids=["patched card", "added card", "deleted card", "template card", "view title"])
    async def test_a_drawing_is_promised_only_when_review_draws_one(self, home, tool, args, drawn):
        text, record = await home.queue(tool, copy.deepcopy(args))
        assert (self.DRAWING in json.loads(text)["review_shows"].get("also_shows", [])) is drawn
        assert (self.DRAWING in _review_outline(record, decided=True).get("also_shows", [])) is drawn


async def test_an_added_card_names_where_it_will_be(hass):
    layout = {"views": [{"sections": [{"cards": [PLAIN]}]}]}
    for position, path in ((None, "views[0].sections[0].cards[1]"), (0, "views[0].sections[0].cards[0]")):
        args = {"view_index": 0, "section_index": 0, "card": {"type": "clock"}}
        if position is not None:
            args["position"] = position
        diff = await lovelace._build_diff_dashboard_card(args, "add", hass, reviewed=layout)
        assert diff["preview"]["cards"] == [{"path": path, "before": None, "after": {"type": "clock"}}]
