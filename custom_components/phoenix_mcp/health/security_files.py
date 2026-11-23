"""Security Checkup, configuration files: secrets written straight into YAML, and outside monitors.

A secret is found by Home Assistant's own key names for credentials (password, api_key, token and
the like) holding a literal value instead of a !secret or !env_var reference, and by URLs that
carry a user name and password. Nothing is guessed from how a value looks. The same read notes
whether the files mention an outside uptime monitor. Runs in the executor and reports where a
secret sits, never its value.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import re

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

_KEY_LINE = re.compile(r"""^\s*(?:-\s+)?["']?([A-Za-z_][\w-]*)["']?\s*:\s*(.*?)\s*$""")
_URL_CREDENTIALS = re.compile(r"""[A-Za-z][A-Za-z0-9+.-]*://[^\s/@:'"{}]+:[^\s/@'"{}]+@""")
_COMMENT = re.compile(r"\s+#.*$")


@dataclass
class FileSecrets:
    """Where one file writes secrets: line numbers with the key name, and lines with a URL login."""

    path: str
    keys: list[str] = field(default_factory=list)
    urls: list[str] = field(default_factory=list)


@dataclass
class ConfigFiles:
    """What the configuration files show: secrets by file, a monitor mentioned, files left unread."""

    secrets: list[FileSecrets] = field(default_factory=list)
    monitor: bool = False
    checked: int = 0
    not_checked: int = 0


def _literal(value: str) -> bool:
    """Whether a YAML value written after a key is a literal, not a reference, template or block."""
    value = _COMMENT.sub("", value).strip() if not value.startswith(("'", '"')) else value.strip()
    if value in ("", "''", '""', "~", "null", "|", ">", "|-", ">-"):
        return False
    return not value.startswith(("!", "{{", "{%", "&", "*", "'{{", '"{{'))


def _scan_text(text: str, spots: FileSecrets) -> bool:
    """Record a file's literal secrets and URL logins; return whether it mentions a monitor."""
    monitor = False
    for number, line in enumerate(text.splitlines(), start=1):
        stripped = line.lstrip()
        if not stripped or stripped.startswith("#"):
            continue
        lowered = line.lower()
        if not monitor and any(hint in lowered for hint in MONITOR_HINTS):
            monitor = True
        match = _KEY_LINE.match(line)
        if match and match.group(1).lower() in SECRET_KEYS and _literal(match.group(2)):
            spots.keys.append(f"{number} {match.group(1)}")
        if "!secret" not in line and _URL_CREDENTIALS.search(line):
            spots.urls.append(str(number))
    return monitor


def scan_config_files(config_dir: str) -> ConfigFiles:
    """Every YAML file under the configuration folder, outside storage, secrets.yaml and other
    programs' folders, read for written-in secrets and monitor mentions."""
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
                if is_secrets_file(path) or os.path.getsize(path) > MAX_FILE_BYTES:
                    continue
                with open(path, encoding="utf-8", errors="replace") as handle:
                    text = handle.read()
            except OSError:
                found.not_checked += 1
                continue
            found.checked += 1
            spots = FileSecrets(os.path.relpath(path, config_dir))
            found.monitor = _scan_text(text, spots) or found.monitor
            if spots.keys or spots.urls:
                spots.keys, spots.urls = spots.keys[:MAX_SPOTS], spots.urls[:MAX_SPOTS]
                found.secrets.append(spots)
    return found
