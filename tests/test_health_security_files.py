"""Security Checkup, configuration files: how the secrets scan reads what is in the folder.

A line is read in time proportional to its length, so one long line written into the folder holds
no worker thread, and written-in secrets are still found. Only regular files are read: a link (which
could lead out of the folder or to an endless device), a pipe and a file over the size cap count as
not checked, in the YAML scan and in the www folder alike.
"""

from __future__ import annotations

import os
import time

import pytest

from custom_components.phoenix_mcp.health import security_files
from custom_components.phoenix_mcp.health.security_files import FileSecrets, scan_config_files, scan_www


@pytest.mark.parametrize("line", ["a" * 40_000, "password: x" + " " * 40_000 + "y", "key: x" + " " * 40_000 + "y"])
def test_one_long_line_is_read_in_well_under_a_second(line):
    started = time.perf_counter()
    security_files._scan_text(line + "\n", FileSecrets("x.yaml"))
    assert time.perf_counter() - started < 1.0


def test_written_in_secrets_are_still_found_and_references_are_not():
    spots = FileSecrets("x.yaml")
    security_files._scan_text("\n".join([
        "password: hunter2   # the router",
        "api_key: !secret router_key",
        'token: "abc # not a comment"',
        "client_secret:   ",
        "url: https://user:pa55@example.com/feed",
        "url2: https://example.com/feed",
        "word9http://user:pa55@example.com",
    ]), spots)
    assert spots.keys == ["1 password", "3 token"]
    assert spots.urls == ["5", "7"]


def test_a_credential_left_in_a_comment_is_found_and_an_ordinary_comment_is_not():
    """Commented out, a password is still in the file and in every backup of it."""
    spots = FileSecrets("configuration.yaml")
    security_files._scan_text("\n".join([
        "# turn the porch light on at 7",
        "#  client_secret: GOCSPX-abcdEFGHijklMNOPqrstUVWX12",
        "#device_tracker:",
        "#  username: admin",
        "#  password: hunter2",
        "#  api_key: !secret router_key",
        "light: []",
    ]), spots)
    assert spots.comments == ["2", "5"] and spots.keys == [] and spots.urls == []
    # The panel's copy keeps the line as written; the agent reads only the line numbers.
    assert spots.comment_lines[1] == "5 #  password: hunter2"


def _config(tmp_path, body: str = "password: hunter2\n") -> str:
    (tmp_path / "configuration.yaml").write_text("homeassistant:\n")
    (tmp_path / "written.yaml").write_text(body)
    return str(tmp_path)


def test_a_link_out_of_the_folder_is_not_read(tmp_path):
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (outside / "keys.yaml").write_text("password: hunter2\n")
    config = tmp_path / "config"
    config.mkdir()
    (config / "linked.yaml").symlink_to(outside / "keys.yaml")
    found = scan_config_files(_config(config, "name: x\n"))
    assert found.secrets == [] and (found.checked, found.not_checked) == (2, 1)


def test_a_file_with_many_secrets_lists_the_first_and_counts_them_all(tmp_path):
    (tmp_path / "many.yaml").write_text("password: hunter2\n" * 25 + "url: http://user:pa55@example.com\n" * 3)
    many = next(spots for spots in scan_config_files(str(tmp_path)).secrets if spots.path == "many.yaml")
    assert len(many.keys) == len(many.key_lines) == security_files.MAX_SPOTS < many.key_total == 25
    assert (len(many.urls), many.url_total) == (3, 3)


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="no named pipes here")
def test_a_pipe_is_not_read_and_counts_as_not_checked(tmp_path):
    os.mkfifo(tmp_path / "pipe.yaml")
    found = scan_config_files(_config(tmp_path))
    assert [spots.path for spots in found.secrets] == ["written.yaml"]
    assert (found.checked, found.not_checked) == (2, 1)


def test_a_file_over_the_size_cap_counts_as_not_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(security_files, "MAX_FILE_BYTES", 100)
    (tmp_path / "large.yaml").write_text("password: hunter2\n" * 20)
    found = scan_config_files(_config(tmp_path))
    assert [spots.path for spots in found.secrets] == ["written.yaml"]
    assert (found.checked, found.not_checked) == (2, 1)


def test_a_www_text_file_over_the_size_cap_is_not_counted_as_checked(tmp_path, monkeypatch):
    monkeypatch.setattr(security_files, "MAX_FILE_BYTES", 100)
    www = tmp_path / "www"
    www.mkdir()
    (www / "notes.txt").write_text("password: hunter2\n" * 20)
    (www / "small.txt").write_text("password: hunter2\n")
    found = scan_www(str(tmp_path))
    assert found.files == ["/local/small.txt"] and (found.checked, found.not_checked) == (1, 1)
