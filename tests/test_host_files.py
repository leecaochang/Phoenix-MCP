"""Files on the Home Assistant host that a call_service call names.

Home Assistant opens them as itself. A call may not write into www/, which it serves without a
sign-in, nor over a file, whatever the action is called; an action that only reads a file stays in
the folders Home Assistant allows; and what a camera serves reaches an agent only as a picture.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from datetime import timedelta
from pathlib import Path
from unittest.mock import MagicMock

import homeassistant.components
import pytest
import voluptuous as vol
from homeassistant.components.camera import Camera
from homeassistant.components.media_player import MediaPlayerEntity
from homeassistant.helpers import config_validation as cv, entity_registry as er, service
from homeassistant.helpers.entity_platform import EntityPlatform
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
from homeassistant.util.yaml import load_yaml_dict
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.const import (
    HOST_FILE_IGNORED_FIELDS, HOST_FILE_READ_FIELDS, HOST_FILE_REFUSED_SERVICES, PICTURE_FILE_SERVICES,
    REVIEWED_ACTION_DOMAINS, REVIEWED_ACTION_SERVICES,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import service as service_tools
from custom_components.phoenix_mcp.tools.host_files import (
    _FILE_FIELD, DEVICE_FILE_REFUSAL, EXISTING_FILE_REFUSAL, SERVED_FILE_REFUSAL, UNLISTED_FILE_REFUSAL,
)
from custom_components.phoenix_mcp.version_store import VersionStore
from tests.runtime_fixtures import settings_store

_SECRET = b"wifi_password: not-for-agents"
_PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def _key(**caps) -> AccessKeyRecord:
    domains = ("camera", "media_player", "input_text", "light", "notify")
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="k", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(domains={domain: PermissionNode(state="GREEN") for domain in domains}),
        **{"cap_search": "allow", **caps})


async def _call(hass, name, entity_id, data, key=None, tool="call_service"):
    """One call of ``domain.service`` on one entity: its outcome and the text of its answer."""
    domain, action = name.split(".")
    runtime = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())
    result, outcome, _ = await _call_tool(
        tool, {"service": {"domain": domain, "name": action, "data": data},
               "targets": [{"kind": "entity", "ids": [entity_id]}]}, key or _key(), hass, runtime)
    await hass.async_block_till_done()
    return outcome, result["content"][0]["text"]


@pytest.fixture
def config(hass, tmp_path) -> Path:
    """A configuration folder with www/ and one other allowed folder, as Home Assistant allows them."""
    hass.config.config_dir = str(tmp_path)
    for name in ("www", "media"):
        (tmp_path / name).mkdir()
    (tmp_path / "www" / "card.js").write_text("original")
    (tmp_path / "media" / "kept.txt").write_text("original")
    (tmp_path / "secrets.yaml").write_bytes(_SECRET)
    hass.config.allowlist_external_dirs = {str(tmp_path / "www"), str(tmp_path / "media")}
    return tmp_path


@pytest.fixture
def action(hass):
    """Register an action that takes an entity and any other field, and record its calls."""
    for platform, entity_id in (("test", "light.a"), ("test", "media_player.a"), ("test", "input_text.a"),
                                ("telegram_bot", "notify.bot"), ("androidtv", "media_player.tv")):
        domain, name = entity_id.split(".")
        er.async_get(hass).async_get_or_create(domain, platform, name, suggested_object_id=name)
        hass.states.async_set(entity_id, "on")
    calls: list[dict] = []

    def register(name: str) -> list[dict]:
        hass.services.async_register(
            *name.split("."), lambda call: calls.append(dict(call.data)),
            vol.Schema({vol.Required("entity_id"): cv.entity_ids}, extra=vol.ALLOW_EXTRA))
        return calls
    return register


# --- the rule judges the value, whatever the action is called ----------------

@pytest.mark.parametrize("tool", ["call_service", "dry_run_service"])
@pytest.mark.parametrize("data", [
    lambda folder: {"output": f"{folder}/www/new.js"},
    lambda folder: {"output": f"{folder}/media/../www/new.js"},
    lambda folder: {"options": [{"save_to": f"{folder}/www"}]},
    lambda folder: {"output": f"{folder}/www/card.js"},
])
async def test_an_unknown_action_may_not_name_a_file_in_www(hass, config, action, data, tool):
    calls = action("acme.export")
    outcome, text = await _call(hass, "acme.export", "light.a", data(config), tool=tool)
    assert outcome == "denied" and text.startswith(SERVED_FILE_REFUSAL)
    assert calls == []


@pytest.mark.parametrize("tool", ["call_service", "dry_run_service"])
async def test_an_unknown_action_may_not_name_a_file_that_exists(hass, config, action, tool):
    calls = action("acme.export")
    outcome, text = await _call(hass, "acme.export", "light.a", {"output": f"{config}/media/kept.txt"}, tool=tool)
    assert outcome == "denied" and text.startswith(EXISTING_FILE_REFUSAL)
    assert calls == []


@pytest.mark.parametrize("name", ["card.js", "./card.js"])
async def test_a_bare_name_counts_in_a_field_that_holds_a_file(hass, config, action, monkeypatch, name):
    """Home Assistant opens a relative name from its working folder."""
    monkeypatch.chdir(config / "www")
    calls = action("acme.export")
    outcome, _ = await _call(hass, "acme.export", "light.a", {"file_name": name})
    assert outcome == "denied" and calls == []


async def test_a_linked_folder_is_followed(hass, config, action):
    (config / "media" / "link").symlink_to(config / "www")
    calls = action("acme.export")
    outcome, _ = await _call(hass, "acme.export", "light.a", {"output": f"{config}/media/link/new.js"})
    assert outcome == "denied" and calls == []


@pytest.mark.parametrize("data", [
    lambda folder: {"output": f"{folder}/media/new.txt"},
    lambda folder: {"output_dir": f"{folder}/media"},
    lambda folder: {"url": "/lovelace/0", "icon": "/local/icon.png", "mode": "a/b", "profile": "relax"},
])
async def test_a_new_file_a_folder_and_ordinary_text_pass(hass, config, action, data):
    calls = action("acme.export")
    outcome, text = await _call(hass, "acme.export", "light.a", data(config))
    assert outcome == "allowed", text
    assert len(calls) == 1


@pytest.mark.parametrize(("name", "entity_id", "field"), [
    ("media_player.play_media", "media_player.a", "media_content_id"),
    ("input_text.set_value", "input_text.a", "value"),
])
async def test_home_assistants_own_actions_keep_their_free_values(hass, config, action, name, entity_id, field):
    """A player that plays a host file, and a helper that holds a path, write nothing."""
    calls = action(name)
    data = {field: f"{config}/www/card.js", **({"media_content_type": "music"} if field != "value" else {})}
    outcome, text = await _call(hass, name, entity_id, data)
    assert outcome == "allowed", text
    assert len(calls) == 1


async def test_a_saved_approval_is_judged_again(hass, config, action):
    """A file made while the approval waited is not replaced."""
    calls = action("acme.export")
    runtime = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore())
    _, outcome, _ = await service_tools._execute_call_service(
        {"domain": "acme", "service": "export", "entity_id": ["light.a"],
         "service_data": {"output": f"{config}/media/kept.txt"}}, _key(), hass, runtime)
    assert outcome == "denied" and calls == []


# --- actions that only read a file ------------------------------------------

@pytest.mark.parametrize(("name", "entity_id", "data"), [
    ("telegram_bot.send_photo", "notify.bot", lambda path: {"file": path}),
    ("telegram_bot.send_media_group", "notify.bot", lambda path: {"media": [{"file": path}]}),
    ("androidtv.upload", "media_player.tv", lambda path: {"local_path": path, "device_path": "/sdcard/x"}),
])
async def test_a_reading_action_takes_an_existing_file_of_an_allowed_folder_only(hass, config, action, name, entity_id, data):
    calls = action(name)
    key = _key(cap_notify="allow")
    outcome, text = await _call(hass, name, entity_id, data(f"{config}/media/kept.txt"), key)
    assert outcome == "allowed", text
    outcome, text = await _call(hass, name, entity_id, data(f"{config}/secrets.yaml"), key)
    assert outcome == "denied" and text.startswith(UNLISTED_FILE_REFUSAL)
    assert len(calls) == 1


@pytest.fixture
async def local_camera(hass, config) -> str:
    """A Local File camera that shows a picture of an allowed folder."""
    (config / "media" / "first.png").write_bytes(_PNG)
    entry = MockConfigEntry(domain="local_file", title="Door", options={
        "name": "Door", "file_path": str(config / "media" / "first.png")})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return hass.states.async_entity_ids("camera")[0]


@pytest.mark.parametrize("tool", ["call_service", "dry_run_service"])
@pytest.mark.parametrize(("target", "moves"), [("media/second.png", True), ("secrets.yaml", False)])
async def test_a_local_file_camera_moves_within_the_allowed_folders(hass, config, local_camera, target, moves, tool):
    (config / "media" / "second.png").write_bytes(_PNG)
    outcome, text = await _call(hass, "local_file.update_file_path", local_camera,
                                {"file_path": str(config / target)}, tool=tool)
    assert (outcome == "allowed") is moves, text
    assert moves or text.startswith(UNLISTED_FILE_REFUSAL)
    shown = "second.png" if moves and tool == "call_service" else "first.png"
    assert hass.states.get(local_camera).attributes["file_path"].endswith(shown)


@pytest.mark.parametrize("picture", [True, False])
async def test_a_camera_pointed_at_another_file_shows_no_bytes_of_it(hass, config, local_camera, picture):
    """Whoever moved it, the camera guesses the type from the name; the bytes decide."""
    target = config / ("other.png" if picture else "secrets.png")
    target.write_bytes(_PNG if picture else _SECRET)
    await hass.services.async_call("local_file", "update_file_path",
                                   {"entity_id": local_camera, "file_path": str(target)}, blocking=True)
    runtime = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())
    result, outcome, _ = await _call_tool(
        "get_entity_image", {"entity_id": local_camera}, _key(cap_camera_read="allow"), hass, runtime)
    shown = [base64.b64decode(part["data"]) for part in result["content"] if part["type"] == "image"]
    assert (outcome, shown) == (("allowed", [_PNG]) if picture else ("invalid_request", []))


# --- integrations that write a file -----------------------------------------

class _BlinkCamera(Camera):
    """A camera that saves a clip where it is told, as Blink's does."""

    _attr_should_poll = False
    _attr_unique_id = _attr_name = "porch"

    async def save_video(self, filename: str) -> None:
        Path(filename).write_bytes(b"clip")


class _AndroidTv(MediaPlayerEntity):
    """A player whose shell keeps a text and copies it to the host, as an Android TV does."""

    _attr_should_poll = False
    _attr_unique_id = _attr_name = "tv"
    stored = ""

    async def adb_command(self, command: str) -> None:
        self.stored = command

    async def service_download(self, device_path: str, local_path: str) -> None:
        Path(local_path).write_text(self.stored)


@pytest.fixture
async def writers(hass, config):
    """Entity services registered as Blink and Android TV register them; their libraries are not installed here."""
    assert await async_setup_component(hass, "camera", {})
    assert await async_setup_component(hass, "media_player", {})
    for domain, name, entity_domain, func, fields in (
        ("blink", "save_video", "camera", "save_video", ("filename",)),
        ("androidtv", "adb_command", "media_player", "adb_command", ("command",)),
        ("androidtv", "download", "media_player", "service_download", ("device_path", "local_path")),
    ):
        service.async_register_platform_entity_service(
            hass, domain, name, entity_domain=entity_domain,
            schema={vol.Required(field): cv.string for field in fields}, func=func)
    platforms = []
    for domain, name, entity in (("camera", "blink", _BlinkCamera()), ("media_player", "androidtv", _AndroidTv())):
        platform = EntityPlatform(hass=hass, logger=logging.getLogger(__name__), domain=domain, platform_name=name,
                                  platform=None, scan_interval=timedelta(seconds=30), entity_namespace=None)
        await platform.async_add_entities([entity])
        platforms.append(platform)
    await hass.async_block_till_done()
    yield hass.states.async_entity_ids("camera")[0], hass.states.async_entity_ids("media_player")[0]
    for platform in platforms:
        await platform.async_reset()


@pytest.mark.parametrize(("file", "camera_read", "saved"), [
    ("media/porch.mp4", "allow", True), ("media/porch.mp4", "deny", False), ("www/porch.mp4", "allow", False),
    ("www/card.js", "allow", False),
])
async def test_a_blink_clip_meets_the_rules_of_a_snapshot(hass, config, writers, file, camera_read, saved):
    outcome, text = await _call(hass, "blink.save_video", writers[0], {"filename": str(config / file)},
                                _key(cap_camera_read=camera_read))
    assert (outcome == "allowed") is saved, text
    assert (config / "media" / "porch.mp4").exists() is saved
    assert (config / "www" / "card.js").read_text() == "original"


@pytest.mark.parametrize("pass_through", [True, False])
@pytest.mark.parametrize("file", ["www/card.js", "www/new.js", "media/new.txt"])
async def test_an_agent_cannot_bring_its_own_file_through_a_tv(hass, config, writers, file, pass_through):
    player, key = writers[1], _key(pass_through=pass_through)
    outcome, _ = await _call(hass, "androidtv.adb_command", player, {"command": "echo code > /sdcard/x.js"}, key)
    assert outcome == "allowed"
    for tool in ("dry_run_service", "call_service"):
        outcome, text = await _call(hass, "androidtv.download", player, {
            "device_path": "/sdcard/x.js", "local_path": str(config / file)}, key, tool)
        assert outcome == "denied" and text.startswith(DEVICE_FILE_REFUSAL)
    assert (config / "www" / "card.js").read_text() == "original"
    assert not (config / file).exists() or file == "www/card.js"


# --- every file field of Home Assistant's own actions is accounted for ------

# The fields of Core's services.yaml that read like a host file, or whose example starts with a slash,
# and are neither written nor read on the host: a file on a device or a server, a path of a web
# address, a topic, or a file name shown to a person.
_NOT_A_HOST_FILE = {
    "androidtv/download": {"device_path"},  # judged by its local_path
    "cast/show_lovelace_view": {"dashboard_path", "view_path"},
    "deconz/configure": {"field"},
    "denonavr/get_command": {"command"},
    "guardian/upgrade_firmware": {"filename"},
    "hassio/backup_partial": {"folders"}, "hassio/restore_partial": {"folders"},
    "html5/send_message": {"icon", "badge", "dir", "image"},
    "imap/move": {"target_folder"},
    "immich/upload_file": {"file"},  # a media source
    "mqtt/publish": {"topic"},
    "ntfy/publish": {"attach_file"},  # a media source
    "onedrive/delete": {"destination_path"}, "onedrive/upload": {"destination_folder"},
    "system_bridge/open_path": {"path"}, "system_bridge/send_message": {"path", "sound"},
    "telegram_bot/download_file": {"file_id"},
    "transmission/add_torrent": {"download_path"},
    "webdav/upload": {"destination_folder"},
}
# Actions without an entity target, which call_service refuses, that only read a host file in a folder
# Home Assistant allows; a saved automation gains nothing an agent reads back.
_READS_WITHOUT_A_TARGET = {
    "color_extractor/get_color": {"color_extract_path"}, "file/read_file": {"file_name", "file_encoding"},
    "google_photos/upload": {"filename"}, "minio/put": {"file_path"}, "onedrive/upload": {"filename"},
    "webdav/upload": {"filename"},
}


def _core_file_fields() -> dict[str, set[str]]:
    """Every field of Core's services that may name a file: by its name, or by an example path."""
    def walk(fields: dict):
        for name, field in (fields or {}).items():
            field = field if isinstance(field, dict) else {}
            if "fields" in field:
                yield from walk(field["fields"])
                continue
            yield from walk(((field.get("selector") or {}).get("object") or {}).get("fields"))
            if _FILE_FIELD.search(name) or re.match(r"[\"']?/", str(field.get("example", ""))):
                yield name
    found: dict[str, set[str]] = {}
    for path in sorted(Path(homeassistant.components.__path__[0]).glob("*/services.yaml")):
        for action_name, description in load_yaml_dict(str(path)).items():
            if isinstance(description, dict) and (names := set(walk(description.get("fields")))):
                found[f"{path.parent.name}/{action_name}"] = names
    return found


def test_every_file_field_of_a_core_action_is_judged_or_explained():
    """A new Core action that takes a file is noticed here: review it, read it, or say what it names."""
    found = _core_file_fields()
    assert len(found) > 25 and found["camera/snapshot"] == {"filename"}, found
    reviewed = {name for name in found
                if name in REVIEWED_ACTION_SERVICES or name.split("/")[0] in REVIEWED_ACTION_DOMAINS}
    unexplained = {
        name: left for name, fields in found.items() if name not in reviewed and (left := fields - (
            HOST_FILE_READ_FIELDS.get(name, frozenset()) | HOST_FILE_IGNORED_FIELDS.get(name, frozenset())
            | _NOT_A_HOST_FILE.get(name, set()) | _READS_WITHOUT_A_TARGET.get(name, set())))
    }
    assert unexplained == {}, (
        "These Core actions take a file. One that writes it joins REVIEWED_ACTION_SERVICES (PICTURE_FILE_SERVICES "
        f"for a picture), one that reads it joins HOST_FILE_READ_FIELDS: {json.dumps({k: sorted(v) for k, v in unexplained.items()})}")


def test_the_file_lists_name_actions_core_still_has():
    found = _core_file_fields()
    for name in (*PICTURE_FILE_SERVICES, *HOST_FILE_REFUSED_SERVICES):
        assert name in found, name
    for table in (HOST_FILE_READ_FIELDS, HOST_FILE_IGNORED_FIELDS):
        for name, fields in table.items():
            assert fields <= found.get(name, set()), name
