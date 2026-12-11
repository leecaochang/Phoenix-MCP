"""Files on the Home Assistant host that a service call names.

Home Assistant opens them as itself, whatever the key may do with files. A call may not name a file
in www/, which is served without a sign-in and holds the code dashboards run, nor one that exists,
as nothing keeps a copy. The value decides, for every service, so an action nobody listed is
judged too. Actions that only read a file are the closed exception: they may name any file in the
folders Home Assistant allows.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterator, Mapping
from typing import Any

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from ..access_key_store import AccessKeyRecord
from ..capability import effective_cap
from ..const import CAP_ALLOW, HOST_FILE_IGNORED_FIELDS, HOST_FILE_READ_FIELDS, HOST_FILE_REFUSED_SERVICES, PICTURE_FILE_SERVICES
from ..tool_common import _CAP_FORBIDDEN_MESSAGE
from .camera import picture_read_denied

PICTURE_FILE_READ_REFUSAL = (
    "This action saves a camera or image picture to a file, so it needs camera image access to "
    "every target, as get_entity_image does. No action was dispatched."
)
SERVED_FILE_REFUSAL = (
    "This action names a file in www/, which Home Assistant serves to anyone who can reach it, "
    "without a sign-in. Choose a file outside www/. No action was dispatched."
)
EXISTING_FILE_REFUSAL = (
    "This action names a file that already exists, which it might replace. Choose a file name that "
    "is not in use. No action was dispatched."
)
UNLISTED_FILE_REFUSAL = (
    "This action reads a file outside the folders Home Assistant allows (allowlist_external_dirs). "
    "Choose a file in one of them. No action was dispatched."
)
DEVICE_FILE_REFUSAL = (
    "This action copies a file from the device to the Home Assistant host, and Phoenix cannot check "
    "what is in it. A person can run it in Home Assistant under Developer tools > Actions. No action "
    "was dispatched."
)

# A field named like this holds a file or folder even when its value is a bare name.
_FILE_FIELD = re.compile(r"(?:^|_)(?:file|filename|filepath|path|dir|directory|subdir|folder)(?:_|$)", re.IGNORECASE)
# The services of these domains are Core's own, and none opens a file outside a field named like one.
# Their free values, such as the text of a helper, often look like a path and are not.
_CORE_VALUE_DOMAINS = frozenset(Platform) | {
    "automation", "group", "homeassistant", "input_select", "input_text", "scene", "script",
}
_PATH_MAX = 4096


def _named_files(domain: str, service: str, service_data: object) -> Iterator[tuple[str, str]]:
    """Yield (field, value) for every string in a call's data that can name a file on the host."""
    by_value = domain not in _CORE_VALUE_DOMAINS
    ignored = HOST_FILE_IGNORED_FIELDS.get(f"{domain}/{service}", ())
    pending: list[tuple[str, Any, bool]] = [("", service_data, False)]
    while pending:
        field, node, file_field = pending.pop()
        if isinstance(node, Mapping):
            pending.extend((str(key), value, file_field or bool(_FILE_FIELD.search(str(key))))
                           for key, value in node.items() if key not in ignored)
        elif isinstance(node, (list, tuple, set, frozenset)):
            pending.extend((field, item, file_field) for item in node)
        elif (isinstance(node, str) and 0 < len(node) <= _PATH_MAX and "\0" not in node
                and (file_field or (by_value and "/" in node))):
            yield field, node


def _within(path: str, directory: str) -> bool:
    """Whether path is directory or lies under it, judged by the file system, not by spelling."""
    if not os.path.isdir(directory):
        return False
    current = path
    while True:
        try:
            if os.path.samefile(current, directory):
                return True
        except OSError:
            pass
        parent = os.path.dirname(current)
        if parent == current:
            return False
        current = parent


def _file_problem(hass: HomeAssistant, files: list[tuple[str, str]], reads: frozenset[str]) -> str | None:
    """The refusal for a call that names these files, or None. Runs in the executor.

    Resolved as Home Assistant opens them, links followed. Anything at a name, a dangling link
    included, is a file the call would replace; a folder is not.
    """
    for field, name in files:
        if field in reads:
            if not hass.config.is_allowed_path(name):
                return UNLISTED_FILE_REFUSAL
            continue
        resolved = os.path.realpath(name)
        if _within(resolved, os.path.join(hass.config.config_dir, "www")):
            return SERVED_FILE_REFUSAL
        if (os.path.lexists(name) or os.path.lexists(resolved)) and not os.path.isdir(resolved):
            return EXISTING_FILE_REFUSAL
    return None


async def host_file_refusal(
    domain: str, service: str, service_data: object, targets: list[str], access_key: AccessKeyRecord,
    hass: HomeAssistant,
) -> tuple[str, str] | None:
    """Return (message, outcome) when a call would open a host file the key may not have opened.

    A saved snapshot, clip or recording is a picture read that ends in a file, so it also needs
    cap_camera_read and the read check of get_entity_image on every target.
    """
    service_key = f"{domain}/{service}"
    if service_key in HOST_FILE_REFUSED_SERVICES:
        return DEVICE_FILE_REFUSAL, "denied"
    if service_key in PICTURE_FILE_SERVICES:
        if effective_cap(access_key, "cap_camera_read") != CAP_ALLOW:
            return _CAP_FORBIDDEN_MESSAGE, "denied"
        if any(picture_read_denied(target, access_key, hass) is not None for target in targets):
            return PICTURE_FILE_READ_REFUSAL, "denied"
    files = list(_named_files(domain, service, service_data))
    if not files:
        return None
    reads = HOST_FILE_READ_FIELDS.get(service_key, frozenset())
    problem = await hass.async_add_executor_job(_file_problem, hass, files, reads)
    return (problem, "denied") if problem else None
