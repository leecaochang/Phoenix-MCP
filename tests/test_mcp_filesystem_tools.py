"""Tests for the scoped filesystem MCP tools (list_files, read_file).

Both gate on cap_filesystem, a read capability. Access is confined to www/,
themes/ and custom_templates/ under the config dir. A path spelled outside them is
refused with the folders, and with get_yaml_config named when the key holds it and
the path is a YAML file or directory; the answer is the same whether or not the file
exists. Symlinks that leave the allowlist from inside it, and hard links to private
files, read as not found.
"""

from __future__ import annotations

import json
import os
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.const import MAX_FILE_BYTES
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord


def _access_key(**caps) -> AccessKeyRecord:
    base = {"cap_filesystem": "allow"}
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x",
        created_at=utcnow(), created_by="u", permissions=PermissionTree(), **base,
    )


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def _call(name, args, access_key, hass):
    return await _call_tool(name, args, access_key, hass, _data())


def _data():
    value = MagicMock()
    value.config_recovery = ConfigurationRecovery()
    return value


@pytest.fixture
def fs_env(hass: HomeAssistant):
    www = os.path.join(hass.config.config_dir, "www")
    os.makedirs(www, exist_ok=True)
    with open(os.path.join(www, "hello.txt"), "w", encoding="utf-8") as f:
        f.write("hi there")
    # A secret outside the allowlist, to prove traversal is refused.
    with open(os.path.join(hass.config.config_dir, "secrets.yaml"), "w", encoding="utf-8") as f:
        f.write("token: supersecret")
    return hass


class TestReadFile:
    async def test_deny(self, hass, fs_env):
        _, outcome, _ = await _call("read_file", {"path": "www/hello.txt"}, _access_key(cap_filesystem="deny"), hass)
        assert outcome == "denied"

    async def test_read(self, hass, fs_env):
        content, outcome, _ = await _call("read_file", {"path": "www/hello.txt"}, _access_key(), hass)
        assert outcome == "allowed"
        assert _json(content)["content"] == "hi there"

    async def test_read_reports_content_hash(self, hass, fs_env):
        content, _, _ = await _call("read_file", {"path": "www/hello.txt"}, _access_key(), hass)
        assert _json(content)["content_hash"] == content_hash("hi there")

    async def test_traversal_refused(self, hass, fs_env):
        content, outcome, _ = await _call("read_file", {"path": "www/../secrets.yaml"}, _access_key(), hass)
        assert outcome == "invalid_request"
        assert "supersecret" not in str(content)

    @pytest.mark.parametrize("path, file", [
        ("configuration.yaml", "configuration.yaml"),
        ("packages/kitchen.yaml", "packages/kitchen.yaml"),
        ("www/../template.yml", "template.yml"),
    ])
    async def test_a_yaml_file_outside_the_folders_names_get_yaml_config(self, hass, fs_env, path, file):
        """The same answer whether or not the file is there, naming the file to pass."""
        answers = set()
        for present in (False, True):
            if present:
                os.makedirs(os.path.dirname(hass.config.path(file)), exist_ok=True)
                with open(hass.config.path(file), "w", encoding="utf-8") as f:
                    f.write("sensor: []\n")
            content, outcome, _ = await _call("read_file", {"path": path}, _access_key(cap_yaml_edit="allow"), hass)
            assert outcome == "invalid_request"
            answers.add(content["content"][0]["text"])
        (text,) = answers
        assert "www/, themes/, custom_templates/" in text
        assert f"get_yaml_config with file {file!r}" in text
        assert "sensor" not in text

    async def test_an_absolute_path_is_told_its_relative_form(self, hass, fs_env):
        path = os.path.join(hass.config.config_dir, "configuration.yaml")
        content, _, _ = await _call("read_file", {"path": path}, _access_key(cap_yaml_edit="allow"), hass)
        assert "get_yaml_config with file 'configuration.yaml'" in content["content"][0]["text"]

    @pytest.mark.parametrize("path, caps", [
        ("configuration.yaml", {"cap_yaml_edit": "deny"}),
        ("configuration.yaml", {}),
        ("secrets.yaml", {"cap_yaml_edit": "allow"}),
        ("esphome/porch.yaml", {"cap_yaml_edit": "allow"}),
        (".storage/core.yaml", {"cap_yaml_edit": "allow"}),
        ("notes.txt", {"cap_yaml_edit": "allow"}),
        ("../outside.yaml", {"cap_yaml_edit": "allow"}),
    ])
    async def test_get_yaml_config_is_named_only_where_it_would_read(self, hass, fs_env, path, caps):
        """Not for a key without it, a name it refuses, or a path out of the configuration directory."""
        content, outcome, _ = await _call("read_file", {"path": path}, _access_key(**caps), hass)
        text = content["content"][0]["text"]
        assert outcome == "invalid_request"
        assert "www/, themes/, custom_templates/" in text
        assert "get_yaml_config" not in text
        assert "supersecret" not in text

    async def test_a_missing_file_inside_the_folders_is_not_found(self, hass, fs_env):
        content, outcome, _ = await _call("read_file", {"path": "www/site.yaml"}, _access_key(cap_yaml_edit="allow"), hass)
        assert outcome == "not_found"
        assert content["content"][0]["text"] == "File not found."

    async def test_missing(self, hass, fs_env):
        _, outcome, _ = await _call("read_file", {"path": "www/nope.txt"}, _access_key(), hass)
        assert outcome == "not_found"

    async def test_oversized_file_is_refused_without_its_content(self, hass, fs_env):
        path = hass.config.path("www/large.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("x" * (MAX_FILE_BYTES + 1))
        content, outcome, _ = await _call("read_file", {"path": "www/large.txt"}, _access_key(), hass)
        assert outcome == "invalid_request"
        text = content["content"][0]["text"]
        assert "maximum readable size" in text
        assert "xxx" not in text
        # The same file at the cap reads in full.
        with open(path, "w", encoding="utf-8") as f:
            f.write("x" * MAX_FILE_BYTES)
        content, outcome, _ = await _call("read_file", {"path": "www/large.txt"}, _access_key(), hass)
        assert outcome == "allowed"
        assert len(_json(content)["content"]) == MAX_FILE_BYTES

    async def test_non_utf8_file_is_refused_as_not_text(self, hass, fs_env):
        """A file that is not UTF-8 is refused as not text, not as oversized, and none of it is returned."""
        with open(hass.config.path("www/binary.bin"), "wb") as f:
            f.write(b"\xff\xfe\x00")
        content, outcome, _ = await _call("read_file", {"path": "www/binary.bin"}, _access_key(), hass)
        assert outcome == "invalid_request"
        text = content["content"][0]["text"]
        assert "is not UTF-8 text" in text
        assert "maximum readable size" not in text


class TestListFiles:
    async def test_root_lists_allowed_dirs(self, hass, fs_env):
        content, outcome, _ = await _call("list_files", {}, _access_key(), hass)
        assert outcome == "allowed"
        assert _json(content)["directories"] == ["www", "themes", "custom_templates"]

    async def test_list_dir(self, hass, fs_env):
        content, outcome, _ = await _call("list_files", {"path": "www"}, _access_key(), hass)
        assert outcome == "allowed"
        names = [e["name"] for e in _json(content)["entries"]]
        assert "hello.txt" in names

    async def test_a_large_directory_is_paged_within_one_result(self, hass, fs_env):
        """Every entry stays reachable, and no reply outgrows what the Conversation Log keeps whole."""
        from custom_components.phoenix_mcp.tool_common import stored_result_bytes
        from custom_components.phoenix_mcp.const import TOOL_RESULT_MAX_BYTES

        for index in range(3000):
            open(hass.config.path(f"www/{'snapshot' * 25}{index:05d}.jpg"), "w").close()
        seen, offset = [], 0
        while True:
            content, outcome, _ = await _call("list_files", {"path": "www", "offset": offset, "limit": 1000}, _access_key(), hass)
            assert outcome == "allowed"
            body = _json(content)
            assert stored_result_bytes(body) <= TOOL_RESULT_MAX_BYTES
            seen += [entry["name"] for entry in body["entries"]]
            if not body["has_more"]:
                break
            offset = body["next_offset"]
        assert len(seen) == len(set(seen)) == body["total"] == 3001

    async def test_list_page_arguments_are_checked(self, hass, fs_env):
        content, outcome, _ = await _call("list_files", {"path": "www", "limit": 2, "offset": 1}, _access_key(), hass)
        assert outcome == "allowed" and _json(content)["offset"] == 1
        content, outcome, _ = await _call("list_files", {"path": "www", "limit": 0}, _access_key(), hass)
        assert outcome == "invalid_request"

    @pytest.mark.parametrize("path", ["www/missing", "www/hello.txt"])
    async def test_an_absent_directory_is_not_found(self, hass, fs_env, path):
        content, outcome, _ = await _call("list_files", {"path": path}, _access_key(), hass)
        assert outcome == "not_found"
        assert "secrets.yaml" not in str(content)

    @pytest.mark.parametrize("path", ["www/..", "../", "packages"])
    async def test_a_directory_outside_the_folders_is_refused_with_them(self, hass, fs_env, path):
        content, outcome, _ = await _call("list_files", {"path": path}, _access_key(), hass)
        text = content["content"][0]["text"]
        assert outcome == "invalid_request"
        assert "www/, themes/, custom_templates/" in text
        assert "secrets.yaml" not in text and "get_yaml_config" not in text

    async def test_an_included_directory_names_get_yaml_config(self, hass, fs_env):
        """Whether or not the directory is there."""
        answers = set()
        for present in (False, True):
            if present:
                os.makedirs(hass.config.path("packages"))
            content, outcome, _ = await _call("list_files", {"path": "packages"}, _access_key(cap_yaml_edit="allow"), hass)
            assert outcome == "invalid_request"
            answers.add(content["content"][0]["text"])
        (text,) = answers
        assert "get_yaml_config with file 'packages' lists the YAML files in it" in text

    @pytest.mark.parametrize("path", ["www/..", "esphome", ".storage"])
    async def test_get_yaml_config_is_not_named_for_a_directory_it_refuses(self, hass, fs_env, path):
        content, _, _ = await _call("list_files", {"path": path}, _access_key(cap_yaml_edit="allow"), hass)
        assert "get_yaml_config" not in content["content"][0]["text"]

    async def test_deny(self, hass, fs_env):
        _, outcome, _ = await _call("list_files", {"path": "www"}, _access_key(cap_filesystem="deny"), hass)
        assert outcome == "denied"


@pytest.mark.parametrize("name,args", [
    ("read_file", {"path": "www/escape/secret.txt"}),
    ("list_files", {"path": "www/escape"}),
])
async def test_symlink_below_allowed_root_cannot_escape_config_jail(hass, fs_env, tmp_path, name, args):
    outside = tmp_path.parent / f"outside-{uuid.uuid4().hex}"
    outside.mkdir()
    path = outside / "secret.txt"
    path.write_text("outside-secret")
    os.symlink(outside, hass.config.path("www/escape"), target_is_directory=True)
    try:
        result, outcome, _ = await _call(name, args, _access_key(), hass)
        assert outcome != "allowed"
        assert "outside-secret" not in str(result)
        assert path.read_text() == "outside-secret"
    finally:
        path.unlink()
        outside.rmdir()


@pytest.mark.parametrize(("target", "path"), [(".storage", "www/phoenix_mcp"), (".", "www/secrets.yaml")])
async def test_a_linked_allowed_dir_cannot_lead_back_into_the_config_dir(hass, target, path):
    """www itself may be a link, but not to .storage or the config dir around it."""
    storage = hass.config.path(".storage")
    os.makedirs(storage, exist_ok=True)
    with open(os.path.join(storage, "phoenix_mcp"), "w", encoding="utf-8") as f:
        f.write("key hashes")
    with open(hass.config.path("secrets.yaml"), "w", encoding="utf-8") as f:
        f.write("token: supersecret")
    os.symlink(os.path.realpath(hass.config.path(target)), hass.config.path("www"), target_is_directory=True)
    for name, args in (("read_file", {"path": path}), ("list_files", {"path": "www"})):
        result, outcome, _ = await _call(name, args, _access_key(), hass)
        assert outcome == "not_found", name
        assert "key hashes" not in str(result) and "supersecret" not in str(result)


async def test_a_linked_allowed_dir_outside_the_config_dir_stays_readable(hass, tmp_path):
    shared = tmp_path.parent / f"shared-www-{uuid.uuid4().hex}"
    shared.mkdir()
    (shared / "page.html").write_text("shared page")
    os.symlink(shared, hass.config.path("www"), target_is_directory=True)
    try:
        result, outcome, _ = await _call("read_file", {"path": "www/page.html"}, _access_key(), hass)
        assert outcome == "allowed"
        assert "shared page" in str(result)
    finally:
        (shared / "page.html").unlink()
        shared.rmdir()


@pytest.mark.parametrize("path", ["www2/private.txt", "www/../www2/private.txt"])
async def test_config_sibling_with_allowed_prefix_is_outside_jail(hass, fs_env, path):
    from pathlib import Path

    sibling = Path(hass.config.path("www2"))
    sibling.mkdir()
    (sibling / "private.txt").write_text("private fixture")
    result, outcome, _ = await _call("read_file", {"path": path}, _access_key(), hass)
    assert outcome == "invalid_request"
    assert "private fixture" not in str(result)
    _, allowed, _ = await _call("read_file", {"path": "www/hello.txt"}, _access_key(), hass)
    assert allowed == "allowed"


async def test_read_file_refuses_a_hard_link_to_a_private_file(hass: HomeAssistant, tmp_path):
    """A hard link resolves to itself, so the file's identity decides, not its path."""
    hass.config.config_dir = str(tmp_path)
    for folder in ("www", ".storage"):
        (tmp_path / folder).mkdir()
    (tmp_path / "secrets.yaml").write_text("api_password: hunter2\n")
    (tmp_path / ".storage" / "auth").write_text("{}")
    (tmp_path / "www" / "own.txt").write_text("mine")
    os.link(tmp_path / "www" / "own.txt", tmp_path / "www" / "own2.txt")
    os.link(tmp_path / "secrets.yaml", tmp_path / "www" / "s.txt")
    os.link(tmp_path / ".storage" / "auth", tmp_path / "www" / "a.txt")
    for name, outcome in (("www/s.txt", "not_found"), ("www/a.txt", "not_found"), ("www/own2.txt", "allowed")):
        assert (await _call("read_file", {"path": name}, _access_key(), hass))[1] == outcome, name
