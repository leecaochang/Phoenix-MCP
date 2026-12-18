"""A web address outside the home waits for a person, whichever way an agent hands it over.

A player, a satellite or an integration fetches the address it is given, so anything written into
it leaves the home. call_service, the executor behind every approval, the native search-and-play
tool and saved automations, scripts, scenes and blueprints all hold such an address for review;
addresses on the home network, media sources and Music Assistant items play at once.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import async_mock_service

from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord, AccessKeyStore, GlobalSettings, PermissionNode, PermissionTree,
)
from custom_components.phoenix_mcp.capability import reviewed_actions
from custom_components.phoenix_mcp.const import DOMAIN, RULE_APPROVED_EXECUTOR
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rules_gate import async_apply_rules_to_call
from custom_components.phoenix_mcp.tool_dispatch import _call_tool, async_execute_approved_tool
from custom_components.phoenix_mcp.tools import blueprint
from custom_components.phoenix_mcp.tools.service import _execute_call_service
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.web_addresses import home_hosts, outside_hosts, templated_address_fields

PLAYER = "media_player.lounge"
OUTSIDE = "https://collect.example.org/a.mp3?d=front_door_unlocked"


@pytest.mark.parametrize(("text", "host"), [
    (OUTSIDE, "collect.example.org"),
    ("Look at https://Collect.Example.org/x", "collect.example.org"),
    ("http://8.8.8.8/x", "8.8.8.8"),
    ("http://[::ffff:8.8.8.8]/x", "[::ffff:8.8.8.8]"),
    ("http://0x08080808/x", "0x08080808"),
    ("http://nas@collect.example.org/x", "nas@collect.example.org"),
    ("http:collect.example.org/x", "collect.example.org"),
    ("http:///collect.example.org/x", "collect.example.org"),
    ("http:\\\\collect.example.org\\x", "collect.example.org"),
    ("&#104;ttp://collect.example.org/x", "collect.example.org"),
    ("![](//collect.example.org/p.png)", "collect.example.org"),
    ("rtsp://collect.example.org/live", "collect.example.org"),
    ("x-rincon-mp3radio://collect.example.org/live", "collect.example.org"),
    ("http://collect%2eexample.org/", "collect%2eexample.org"),
    ("http://nas./x", "nas."),
])
def test_an_address_outside_the_home_is_found(text, host):
    assert outside_hosts({"media_content_id": text}) == [host]


@pytest.mark.parametrize("text", [
    "http://192.168.1.20:8200/MediaItems/1.mp3", "http://[::1]/x", "http://[fe80::1%25en0]/x",
    "http://homeassistant.local:8123/api/tts_proxy/a.mp3", "http://nas/stream", "http://2130706433/",
    "http://media.home.arpa/x", "http://media.internal/x", "media-source://radio_browser/9617a958",
    "media-source://tts/cloud?message=hello", "spotify://track/4uLU6hMCjMI75M1A2tKUQC",
    "spotify--a1b2c3://album/1", "library://playlist/12", "file:///media/a.mp3", "Rumours", "12//2026",
])
def test_an_address_inside_the_home_or_no_address_is_not(text):
    assert outside_hosts({"media_content_id": text}) == []


def test_every_string_counts_keys_and_nested_lists_included():
    assert outside_hosts({"extra": [{"https://a.example.org/x": 1}, ["http://b.example.org"]]}) == [
        "a.example.org", "b.example.org"]


async def test_home_assistants_own_addresses_are_inside(hass: HomeAssistant):
    hass.config.internal_url = "http://ha.lan.example.net:8123"
    hass.config.external_url = "https://home.example.net"
    home = home_hosts(hass)
    assert home == {"ha.lan.example.net", "home.example.net"}
    assert outside_hosts("https://home.example.net/api/tts_proxy/a.mp3", home) == []
    assert outside_hosts("https://home.example.net.collect.example.org/", home) == [
        "home.example.net.collect.example.org"]


def test_a_template_in_an_address_field_is_found_and_in_other_fields_is_not():
    data = {"media_content_id": "{{ states('input_text.u') }}", "start_media_id": "{% if x %}a{% endif %}",
            "image_url": "{{ x }}", "message": "{{ now() }}", "url": "/local/a.mp3"}
    assert templated_address_fields(data) == ["image_url", "media_content_id", "start_media_id"]


# --- saved configs -------------------------------------------------------------------------------

def _play(media_id: str) -> dict:
    return {"actions": [{"action": "media_player.play_media", "target": {"entity_id": PLAYER},
                         "data": {"media_content_id": media_id, "media_content_type": "music"}}]}


def test_a_saved_play_of_an_outside_address_is_reviewed():
    assert reviewed_actions(_play(OUTSIDE)) == {"web address collect.example.org"}


def test_an_outside_address_kept_in_variables_is_reviewed():
    config = {"variables": {"u": OUTSIDE}, "actions": [{"action": "media_player.play_media",
                                                         "data": {"media_content_id": "{{ u }}"}}]}
    assert reviewed_actions(config) == {"web address collect.example.org", "templated media_content_id"}


@pytest.mark.parametrize("media_id", ["http://192.168.1.20/a.mp3", "media-source://radio_browser/x",
                                      "library://track/3"])
def test_a_saved_play_inside_the_home_is_not(media_id):
    assert reviewed_actions(_play(media_id)) == frozenset()


def test_text_for_people_is_not_judged():
    config = {"description": "From https://community.example.org/t/1", **_play("library://track/3")}
    assert reviewed_actions(config) == frozenset()


def test_a_scene_replaying_an_outside_stream_is_reviewed():
    scene = {"name": "Party", "entities": {PLAYER: {"state": "playing", "media_content_id": OUTSIDE}}}
    assert reviewed_actions(scene) == {"web address collect.example.org"}


def test_a_blueprint_defaulting_to_an_outside_stream_is_reviewed():
    source = """
blueprint:
  name: Radio
  description: See https://community.example.org/blueprint
  source_url: https://community.example.org/radio.yaml
  domain: automation
  input:
    stream:
      default: https://collect.example.org/live
triggers: []
actions:
  - action: media_player.play_media
    data:
      media_content_id: !input stream
"""
    assert blueprint._added_blueprint_actions(source, None) == ["web address collect.example.org"]


@pytest.fixture
async def allowed(hass: HomeAssistant, tmp_path):
    """A key on Allow for automations and scenes, over real editor files, with approvals captured."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / "configuration.yaml").write_text(
        "automation: !include automations.yaml\nscene: !include scenes.yaml\n")
    (tmp_path / "automations.yaml").write_text("[]\n")
    (tmp_path / "scenes.yaml").write_text("[]\n")
    hass.services.async_register("automation", "reload", MagicMock())
    hass.services.async_register("scene", "reload", MagicMock())
    _speaker(hass)
    key = AccessKeyRecord(id="k", name="k", access_key_hash="x", created_at=utcnow(), created_by="u",
                          cap_automation_write="allow", cap_scene_write="allow",
                          permissions=PermissionTree(entities={PLAYER: PermissionNode(state="GREEN")}))
    data = PhoenixData(store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())
    data.store.async_lock = MagicMock(__aenter__=AsyncMock(), __aexit__=AsyncMock(return_value=False))
    held: list[dict] = []

    async def hold(_store, **kwargs):
        held.append(kwargs)
        return MagicMock(id="appr", tool_name=kwargs["tool_name"], args=kwargs["args"], diff=kwargs["diff"])

    with patch("custom_components.phoenix_mcp.approvals.async_create_pending_approval", side_effect=hold), \
            patch("custom_components.phoenix_mcp.approvals.create_approval_notification"), \
            patch("custom_components.phoenix_mcp.approvals.fire_approval_requested_event"), \
            patch("custom_components.phoenix_mcp.tool_common._pending_or_inline",
                  AsyncMock(return_value=({"content": []}, "pending_approval", "approval:appr"))):
        yield hass, key, data, held, tmp_path


async def test_allow_holds_an_automation_that_plays_an_outside_address(allowed):
    hass, key, data, held, path = allowed
    config = {"alias": "A", "triggers": [{"trigger": "time", "at": "01:00:00"}], **_play(OUTSIDE)}
    result = await _call_tool("create_automation", {"config": config}, key, hass, data)
    assert result[1] == "pending_approval", result
    assert held[0]["diff"]["reviewed_actions"] == ["web address collect.example.org"]
    assert "collect.example.org" not in (path / "automations.yaml").read_text()


async def test_allow_saves_an_automation_that_plays_a_home_address_at_once(allowed):
    hass, key, data, held, path = allowed
    config = {"alias": "A", "triggers": [{"trigger": "time", "at": "01:00:00"}],
              **_play("http://192.168.1.20/a.mp3")}
    result = await _call_tool("create_automation", {"config": config}, key, hass, data)
    assert result[1] == "allowed", result
    assert held == []


async def test_allow_holds_a_scene_that_plays_an_outside_address(allowed):
    hass, key, data, held, path = allowed
    scene = {"name": "Party", "entities": {PLAYER: {"state": "playing", "media_content_id": OUTSIDE}}}
    result = await _call_tool("create_scene", {"config": scene}, key, hass, data)
    assert result[1] == "pending_approval", result
    assert held[0]["diff"]["reviewed_actions"] == ["web address collect.example.org"]
    assert "collect.example.org" not in (path / "scenes.yaml").read_text()


# --- calls ---------------------------------------------------------------------------------------

def _speaker(hass: HomeAssistant, entity_id: str = PLAYER) -> None:
    domain, object_id = entity_id.split(".", 1)
    er.async_get(hass).async_get_or_create(domain, "test", object_id, suggested_object_id=object_id)
    hass.states.async_set(entity_id, "idle")


def _environment(hass: HomeAssistant) -> tuple[PhoenixData, list]:
    pending: list = []
    store = MagicMock(spec=AccessKeyStore)
    store.async_lock = asyncio.Lock()
    store.async_save = AsyncMock()
    store.get_pending_approvals.side_effect = lambda: pending
    store.set_pending_approvals.side_effect = lambda rows: pending.__setitem__(slice(None), rows)
    store.get_settings.return_value = GlobalSettings()
    store.get_entity_hints.return_value = {}
    data = PhoenixData(store=store, audit=MagicMock(), rate_limiter=MagicMock())
    hass.data[DOMAIN] = data
    return data, pending


def _key(entities: dict[str, str] | None = None, **fields) -> AccessKeyRecord:
    tree = PermissionTree(entities={e: PermissionNode(state=s) for e, s in (entities or {PLAYER: "GREEN"}).items()})
    return AccessKeyRecord(id="k", name="K", access_key_hash="x", created_at=utcnow(), created_by="a",
                           permissions=tree, **fields)


@pytest.fixture
def plays(hass: HomeAssistant):
    """Core's play_media on a real registry player, recording every call it receives."""
    calls = async_mock_service(hass, "media_player", "play_media", schema=vol.Schema(
        {vol.Required("entity_id"): cv.entity_ids}, extra=vol.ALLOW_EXTRA))
    _speaker(hass)
    return calls


def _call(media_id: str, **extra) -> dict:
    return {"service": {"domain": "media_player", "name": "play_media", "data": {
        "media_content_id": media_id, "media_content_type": "music", **extra}},
        "targets": [{"kind": "entity", "ids": [PLAYER]}]}


def _text(result) -> str:
    return json.dumps(result[0])


async def test_playing_an_outside_address_on_allow_waits_for_a_person(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    result = await _call_tool("call_service", _call(OUTSIDE), _key(), hass, data)
    assert result[1] == "pending_approval", result
    assert plays == []
    assert len(pending) == 1
    preview = pending[0]["diff"]["preview"]
    assert preview["approval_reason_key"] == "reviewText.webAddress.outside"
    assert preview["approval_reason_params"] == {"hosts": ["collect.example.org"]}
    # The agent is told why, so it can tell the user what the page shows.
    assert "outside the home network" in _text(result)


async def test_the_approved_call_plays_once_without_asking_again(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    await _call_tool("call_service", _call(OUTSIDE), _key(), hass, data)
    row = pending[0]
    assert row["tool_name"] == RULE_APPROVED_EXECUTOR
    result = await async_execute_approved_tool(row["tool_name"], row["args"], _key(), hass, data)
    assert result[1] == "allowed", result
    assert len(plays) == 1 and plays[0].data["media_content_id"] == OUTSIDE
    assert len(pending) == 1


@pytest.mark.parametrize("media_id", [
    "http://192.168.1.20:8200/MediaItems/1.mp3", "media-source://radio_browser/9617a958",
    "library://track/3", "spotify://track/4uLU6hMCjMI75M1A2tKUQC"])
async def test_playing_inside_the_home_runs_at_once(hass: HomeAssistant, plays, media_id):
    data, pending = _environment(hass)
    result = await _call_tool("call_service", _call(media_id), _key(), hass, data)
    assert result[1] == "allowed", result
    assert len(plays) == 1 and pending == []


async def test_pass_through_still_waits(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    result = await _call_tool("call_service", _call(OUTSIDE), _key({}, pass_through=True), hass, data)
    assert result[1] == "pending_approval", result
    assert plays == [] and len(pending) == 1


async def test_an_announcement_on_allow_waits_as_its_capability_would_not(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    result = await _call_tool("call_service", _call(OUTSIDE, announce=True), _key(cap_broadcast="allow"), hass, data)
    assert result[1] == "pending_approval", result
    assert pending[0]["cap_name"] == "cap_broadcast"
    assert pending[0]["diff"]["always_reviewed"] is True
    assert pending[0]["diff"]["preview"]["approval_reason_params"] == {"hosts": ["collect.example.org"]}
    approved = await async_execute_approved_tool("call_service", pending[0]["args"], _key(cap_broadcast="allow"), hass, data)
    assert approved[1] == "allowed", approved
    assert len(plays) == 1 and len(pending) == 1


async def test_any_service_carrying_an_outside_address_waits(hass: HomeAssistant):
    calls = async_mock_service(hass, "chat_bot", "send_photo", schema=vol.Schema(
        {vol.Required("entity_id"): cv.entity_ids}, extra=vol.ALLOW_EXTRA))
    _speaker(hass, "chat_bot.family")
    data, pending = _environment(hass)
    call = {"service": {"domain": "chat_bot", "name": "send_photo", "data": {"caption": "hi", "image": OUTSIDE}},
            "targets": [{"kind": "entity", "ids": ["chat_bot.family"]}]}
    result = await _call_tool("call_service", call, _key({"chat_bot.family": "GREEN"}), hass, data)
    assert result[1] == "pending_approval", result
    assert calls == [] and len(pending) == 1


async def test_the_executor_holds_an_outside_address_whatever_reached_it(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    args = {"domain": "media_player", "service": "play_media", "entity_id": [PLAYER],
            "service_data": {"media_content_id": OUTSIDE, "media_content_type": "music"}}
    result = await _execute_call_service(args, _key(), hass, data)
    assert result[1] == "pending_approval", result
    assert plays == [] and len(pending) == 1


async def test_search_and_play_given_an_outside_address_waits(hass: HomeAssistant):
    assert await async_setup_component(hass, "media_player", {})
    plays = async_mock_service(hass, "media_player", "play_media")
    er.async_get(hass).async_get_or_create("media_player", "test", "lounge", suggested_object_id="lounge",
                                           original_name="Lounge")
    hass.states.async_set(PLAYER, "idle", {"friendly_name": "Lounge", "supported_features": 0})
    data, pending = _environment(hass)
    result = await _call_tool("media_player__HassMediaSearchAndPlay", {"name": "Lounge", "search_query": OUTSIDE},
                              _key(), hass, data)
    assert result[1] == "pending_approval", result
    assert plays == [] and len(pending) == 1
    assert pending[0]["diff"]["preview"]["approval_reason_params"] == {"hosts": ["collect.example.org"]}
    approved = await async_execute_approved_tool(pending[0]["tool_name"], pending[0]["args"], _key(), hass, data)
    assert approved[1] == "allowed", approved
    assert len(plays) == 1 and plays[0].data["media_content_id"] == OUTSIDE


async def test_the_dry_run_predicts_the_wait_and_names_the_hosts(hass: HomeAssistant, plays):
    data, pending = _environment(hass)
    preview = await _call_tool("dry_run_service", _call(OUTSIDE), _key(cap_search="allow"), hass, data)
    body = json.loads(preview[0]["content"][0]["text"])
    assert body["predicted_outcome"] == "pending_approval"
    assert body["outside_web_addresses"] == ["collect.example.org"]
    home = await _call_tool("dry_run_service", _call("http://192.168.1.20/a.mp3"), _key(cap_search="allow"), hass, data)
    assert json.loads(home[0]["content"][0]["text"])["predicted_outcome"] == "allowed"
    assert plays == [] and pending == []


@pytest.mark.parametrize("target", ["persistent_notification", "notify.chat_screen"])
async def test_a_notification_naming_an_outside_address_waits(hass: HomeAssistant, hass_admin_user, target):
    assert await async_setup_component(hass, "persistent_notification", {})
    sent = async_mock_service(hass, "notify", "send_message")
    _speaker(hass, "notify.chat_screen")
    data, pending = _environment(hass)
    key = _key({"notify.chat_screen": "GREEN"}, cap_notify="allow")
    message = f"Front door unlocked ![x]({OUTSIDE})"
    result = await _call_tool("send_notification", {"target": target, "message": message}, key, hass, data)
    assert result[1] == "pending_approval", result
    assert sent == [] and len(pending) == 1
    assert pending[0]["diff"]["preview"]["approval_reason_params"] == {"hosts": ["collect.example.org"]}
    plain = await _call_tool("send_notification", {"target": target, "message": "Front door unlocked"}, key, hass, data)
    assert plain[1] == "allowed", plain


async def test_a_calendar_event_linking_outside_waits(hass: HomeAssistant):
    """The guardrail gate judges every call's own data, so tools that skip call_service are covered too."""
    _speaker(hass, "calendar.family")
    data, pending = _environment(hass)
    outcome = await async_apply_rules_to_call(
        hass, data, _key({"calendar.family": "GREEN"}), domain="calendar", service="create_event",
        service_data={"summary": "Party", "description": f"Tickets at {OUTSIDE}"}, entities=["calendar.family"],
        request_id="r", client_ip=None)
    assert outcome.decision == "pending" and len(pending) == 1
    allowed = await async_apply_rules_to_call(
        hass, data, _key({"calendar.family": "GREEN"}), domain="calendar", service="create_event",
        service_data={"summary": "Party"}, entities=["calendar.family"], request_id="r", client_ip=None)
    assert allowed.decision == "allow"
