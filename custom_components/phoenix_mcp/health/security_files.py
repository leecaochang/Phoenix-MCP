"""Security Checkup, configuration files: secrets written straight into YAML, outside monitors, and
files anyone can download from the www folder.

A secret is found by Home Assistant's own key names for credentials (password, api_key, token and
the like) holding a literal value instead of a !secret or !env_var reference, and by URLs that
carry a user name and password. Nothing is guessed from how a value looks. The same read notes
whether the files mention an outside uptime monitor. Home Assistant serves the www folder at
/local/ without signing in, so a configuration copy, database, backup, log or key there, or a text
file holding a credential, can be downloaded by anyone who can reach it. The same walk lists, by
folder, the files there that are not dashboard code and that nothing links to, such as an
integration's camera snapshots. Runs in the executor and reports where a secret sits, never its
value.
"""

from __future__ import annotations

from bisect import insort
from collections.abc import Collection
from dataclasses import dataclass, field
import os
import re
import stat
from urllib.parse import unquote

from ..redaction import redact_secrets_in_text
from ..yaml_includes import is_secrets_file

# Home Assistant's own configuration key names for credentials (homeassistant.const). Its "pin"
# and "code" are left out: other YAML uses them for GPIO pins and country or language codes.
SECRET_KEYS = frozenset({"password", "api_key", "api_token", "access_token", "token", "client_secret"})
# Folders under the configuration folder that hold no Home Assistant YAML of its own: storage,
# other programs' files (ESPHome devices, Zigbee2MQTT), code, downloads and media.
SKIPPED_FOLDERS = frozenset({
    "esphome", "zigbee2mqtt", "custom_components", "deps", "www", "tts", "node_modules", "blueprints",
    "backups", "media", "image",
})
# Services outside the home that watch whether Home Assistant is up, by the address it calls or
# the name it is set up under.
MONITOR_HINTS = ("hc-ping.com", "healthchecks.io", "uptimerobot", "uptime-kuma", "uptime_kuma", "betteruptime",
                 "betterstack", "cronitor", "statuscake", "deadmanssnitch", "nosnch.in")
MAX_FILES = 1000
MAX_FILE_BYTES = 1_000_000
MAX_SPOTS = 20
# The www folder's own copy of HACS frontend downloads: card code, never a user's files.
WWW_SKIPPED_FOLDERS = frozenset({"community"})
# Files that should never be downloadable: configuration, databases, backups, logs and keys.
WWW_SENSITIVE_SUFFIXES = (
    ".yaml", ".yml", ".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm", ".sql", ".tar", ".tgz", ".tar.gz",
    ".zip", ".7z", ".bak", ".backup", ".log", ".pem", ".key", ".p12", ".pfx", ".env",
)
WWW_SENSITIVE_PREFIXES = ("id_rsa", "id_ecdsa", "id_ed25519", ".env")
# Text a person writes or exports, read for credentials. Card code (JavaScript, CSS) is left out:
# its words for form fields would read as written-in passwords.
WWW_TEXT_SUFFIXES = (".json", ".txt", ".ini", ".conf", ".cfg", ".csv", ".xml", ".html", ".htm", ".md")
# What the frontend loads as code. A folder holding any of it is a card or a theme someone put
# there on purpose, with its images.
WWW_CODE_SUFFIXES = frozenset({".js", ".mjs", ".cjs", ".css", ".map"})
# Files straight in the www folder, as their own group. No folder can have this name.
WWW_ROOT = "."
# Files named per folder: enough to tell what they are.
MAX_UNUSED_SHOWN = 10

# Each pattern reads a line in time proportional to its length, so no line, however long, holds
# the scan: a scheme starts only where a word does, and a value is trimmed outside the pattern.
_KEY_LINE = re.compile(r"""^\s*(?:-\s+)?["']?([A-Za-z_][\w-]*)["']?\s*:(.*)$""")
_INLINE_PAIR = re.compile(r"""[{,]\s*["']?([A-Za-z_][\w-]*)["']?\s*:([^,{}]*)""")
_URL_CREDENTIALS = re.compile(r"""(?<![A-Za-z0-9+.-])[A-Za-z][A-Za-z0-9+.-]*://[^\s/@:'"{}]+:[^\s/@'"{}]+@""")
# Where a comment starts: whitespace, then #.
_COMMENT = re.compile(r"\s#")


@dataclass
class FileSecrets:
    """Where one file writes secrets: line numbers with the key name, and lines with a URL login."""

    path: str
    keys: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)
    # The same lines as written, value included, for the administrator's panel only.
    key_lines: list[str] = field(default_factory=list)
    url_lines: list[str] = field(default_factory=list)
    # How many there are in all, since a scan keeps only the first MAX_SPOTS of each list.
    key_total: int = 0
    url_total: int = 0
    # Lines whose comment holds a credential: often a setting switched off, the value still in plain text.
    comments: list[str] = field(default_factory=list)
    comment_lines: list[str] = field(default_factory=list)
    comment_total: int = 0


@dataclass
class ConfigFiles:
    """What the configuration files show: secrets by file, a monitor mentioned, files left unread."""

    secrets: list[FileSecrets] = field(default_factory=list)
    monitor: bool = False
    checked: int = 0
    not_checked: int = 0


@dataclass
class WwwFiles:
    """Files in the www folder anyone can download, by their /local/ address, and the files read."""

    files: list[str] = field(default_factory=list)
    # Every such file; ``files`` names the first MAX_SPOTS of them.
    total: int = 0
    checked: int = 0
    not_checked: int = 0
    # Files that are not code and that nothing links to, by top-level folder (WWW_ROOT for files
    # straight in www). Empty when the caller did not ask.
    unused: dict[str, UnusedFiles] = field(default_factory=dict)
    # Files that are not code and that something links to, but no dashboard or theme: what an
    # integration, entity or automation reads, such as a camera's snapshot. By folder, as ``unused``.
    not_shown: dict[str, UnusedFiles] = field(default_factory=dict)


@dataclass
class UnusedFiles:
    """The unused files in one www folder: how many, and the first few by /local/ address."""

    count: int = 0
    first: list[str] = field(default_factory=list)

    def add(self, address: str) -> None:
        """Count a file, and keep it while it is among the first by name."""
        self.count += 1
        if len(self.first) < MAX_UNUSED_SHOWN or address < self.first[-1]:
            insort(self.first, address)
            del self.first[MAX_UNUSED_SHOWN:]


def _literal(value: str) -> bool:
    """Whether a YAML value written after a key is a literal, not a reference, template or block."""
    value = value.strip()
    if not value.startswith(("'", '"')) and (comment := _COMMENT.search(value)) is not None:
        value = value[:comment.start()].strip()
    # A JSON value ends in the comma before the next key.
    value = value.removesuffix(",").strip()
    if value in ("", "''", '""', "~", "null", "|", ">", "|-", ">-"):
        return False
    return not value.startswith(("!", "{{", "{%", "&", "*", "'{{", '"{{'))


def _scan_text(text: str, spots: FileSecrets) -> bool:
    """Record a file's literal secrets and URL logins; return whether it mentions a monitor."""
    monitor = False
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if not stripped:
            continue
        if stripped.startswith("#"):
            # Commented out, but the value is still in the file and in every backup of it.
            if redact_secrets_in_text(stripped, reader=False) != stripped:
                spots.comments.append(str(number))
                spots.comment_lines.append(f"{number} {stripped}")
            continue
        lowered = line.lower()
        if not monitor and any(hint in lowered for hint in MONITOR_HINTS):
            monitor = True
        match = _KEY_LINE.match(line)
        if match and match.group(1).lower() in SECRET_KEYS and _literal(match.group(2).strip()):
            spots.keys.append(f"{number} {match.group(1)}")
            spots.key_lines.append(f"{number} {line.strip()}")
        elif "{" in line or "," in line:
            # A mapping written on one line holds its keys after a brace or a comma.
            inline = next((pair.group(1) for pair in _INLINE_PAIR.finditer(line)
                           if pair.group(1).lower() in SECRET_KEYS and _literal(pair.group(2).strip())), None)
            if inline is not None:
                spots.keys.append(f"{number} {inline}")
                spots.key_lines.append(f"{number} {line.strip()}")
        if "!secret" not in line and _URL_CREDENTIALS.search(line):
            spots.urls.append(str(number))
            spots.url_lines.append(f"{number} {line.strip()}")
    return monitor


def _read_text(path: str) -> str | None:
    """A regular file's text, up to MAX_FILE_BYTES; None for a link, a device, a pipe or a larger file.

    The file is opened without following a link and without waiting on a pipe, then checked through
    the open handle, so nothing outside the folder and nothing endless is read.
    """
    handle = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(handle, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
            return None
        raw = stream.read(MAX_FILE_BYTES + 1)
    return None if len(raw) > MAX_FILE_BYTES else raw.decode("utf-8", "replace")


def scan_config_files(config_dir: str) -> ConfigFiles:
    """Every YAML file under the configuration folder, outside storage, secrets.yaml and other
    programs' folders, read for written-in secrets and monitor mentions. A link, a special file or
    a file over MAX_FILE_BYTES counts as not checked."""
    found = ConfigFiles()
    for root, dirs, files in os.walk(config_dir, topdown=True):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d.lower() not in SKIPPED_FOLDERS)
        for name in sorted(files):
            if name.startswith(".") or not name.lower().endswith((".yaml", ".yml")):
                continue
            path = os.path.join(root, name)
            if found.checked >= MAX_FILES:
                found.not_checked += 1
                continue
            try:
                if is_secrets_file(path):
                    continue
                text = _read_text(path)
            except OSError:
                text = None
            if text is None:
                found.not_checked += 1
                continue
            found.checked += 1
            spots = FileSecrets(os.path.relpath(path, config_dir))
            found.monitor = _scan_text(text, spots) or found.monitor
            if spots.keys or spots.urls or spots.comments:
                spots.key_total, spots.url_total = len(spots.keys), len(spots.urls)
                spots.comment_total = len(spots.comments)
                spots.keys, spots.urls = spots.keys[:MAX_SPOTS], spots.urls[:MAX_SPOTS]
                spots.key_lines, spots.url_lines = spots.key_lines[:MAX_SPOTS], spots.url_lines[:MAX_SPOTS]
                spots.comments, spots.comment_lines = spots.comments[:MAX_SPOTS], spots.comment_lines[:MAX_SPOTS]
                found.secrets.append(spots)
    return found


def _www_sensitive(path: str, name: str) -> bool | None:
    """Whether a www file should not be downloadable: by its kind, or by a credential written in it.
    None when a text file could not be read (``_read_text``)."""
    lowered = name.lower()
    if lowered.endswith(WWW_SENSITIVE_SUFFIXES) or lowered.startswith(WWW_SENSITIVE_PREFIXES):
        return True
    if not lowered.endswith(WWW_TEXT_SUFFIXES):
        return False
    text = _read_text(path)
    if text is None:
        return None
    spots = FileSecrets(path)
    _scan_text(text, spots)
    return bool(spots.keys or spots.urls)


def scan_www(config_dir: str, links: str | None = None, folders_in_use: Collection[str] = (),
             shown: str | None = None) -> WwwFiles:
    """Files under the www folder that Home Assistant serves to anyone at /local/.

    With ``links``, every text that dashboards, themes, states, automations, scripts and config
    entries hold that mentions /local/, joined, it also groups the files that nothing links to by
    their top-level folder. With ``shown``, the texts of dashboards and themes alone, it groups the
    files the other texts link to but no dashboard or theme shows. A folder that holds code is a card or theme and is left out whole, as
    are ``folders_in_use``, where a template builds the file name. A file already reported as
    sensitive is not listed again.
    """
    found = WwwFiles()
    www = os.path.join(config_dir, "www")
    coded: set[str] = set()
    for root, dirs, files in os.walk(www, topdown=True):
        top = root == www
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and not (top and d.lower() in WWW_SKIPPED_FOLDERS))
        if top and links is not None:
            dirs[:] = [d for d in dirs if d not in folders_in_use]
        for name in sorted(files):
            path = os.path.join(root, name)
            relative = os.path.relpath(path, www).replace(os.sep, "/")
            address = "/local/" + relative
            folder = WWW_ROOT if top else relative.split("/", 1)[0]
            sensitive = False
            if found.checked >= MAX_FILES:
                found.not_checked += 1
            else:
                try:
                    read = _www_sensitive(path, name)
                except OSError:
                    read = None
                if read is None:
                    found.not_checked += 1
                else:
                    sensitive = read
                    found.checked += 1
            if sensitive:
                found.total += 1
                if len(found.files) < MAX_SPOTS:
                    found.files.append(address)
            if links is None or name.startswith(".") or folder in coded:
                continue
            if os.path.splitext(name)[1].lower() in WWW_CODE_SUFFIXES:
                # A file straight in www says nothing about its neighbours; one in a folder makes the
                # whole folder a card or a theme.
                if not top:
                    coded.add(folder)
                    found.unused.pop(folder, None)
                    found.not_shown.pop(folder, None)
                continue
            if sensitive:
                continue
            if address not in links:
                found.unused.setdefault(folder, UnusedFiles()).add(address)
            elif shown is not None and address not in shown:
                found.not_shown.setdefault(folder, UnusedFiles()).add(address)
    return found


def local_links(texts: Collection[str]) -> str:
    """The texts that mention /local/, as written and URL-decoded, joined for ``scan_www``."""
    return "\n".join({*texts, *(unquote(text) for text in texts)})
