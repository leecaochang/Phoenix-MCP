"""Config-file read tools: the scoped filesystem jail and YAML configuration reads.

`cap_filesystem` covers only www/, themes/ and custom_templates/; `_resolve_fs_path` realpaths and
requires containment, so symlinks and traversal cannot escape. `cap_yaml_edit` reads
configuration.yaml and YAML files inside the configuration directory, never secrets.yaml, hidden
directories or ESPHome device files. A YAML read walks the composed file to mask credentials, and
a file that does not parse is refused. Nothing here writes: YAML configuration belongs to the
operator.
"""

from __future__ import annotations

from typing import Any
from functools import partial
import json
import logging
import hashlib
import hmac
import os
import secrets

from homeassistant.core import HomeAssistant

from ..const import CAP_DENY, FILESYSTEM_ALLOWED_DIRS, LIST_FILES_DEFAULT_LIMIT, LIST_FILES_MAX_LIMIT
from ..tool_contracts import handler_arguments
from ..helpers import content_hash
from ..tool_input import str_arg
from ..capability import effective_cap
from ..blueprint_inputs import webhook_input_paths
from ..conversation_log import offer_operator_copy
from ..esphome_yaml import config_credential_key, folded_path_parts, links_to_secrets_yaml, mask_yaml_text, masked_yaml_data
from ..tool_common import _read_text_capped, _tool_error, _tool_success, _usable_path_arg, fitted_offset_page, offset_page
from ..access_key_store import AccessKeyRecord
from .. import yaml_includes

_LOGGER = logging.getLogger(__name__)


_CONFIG_YAML = "configuration.yaml"
_FILE_HASH_KEY = secrets.token_bytes(32)


# ---------------------------------------------------------------------------
# Scoped filesystem (cap_filesystem): www/ themes/ custom_templates/
# ---------------------------------------------------------------------------


def _resolve_fs_path(hass: HomeAssistant, path: Any) -> str | None:
    """Resolve a path to a realpath strictly inside an allowed config dir, or None.

    realpath collapses '..' before the containment check, so traversal out of the
    allowlist is refused (returns None). An allowed dir that is itself a link may lead
    outside the config dir, but never back into it beyond the allowed dirs.
    """
    if _usable_path_arg(path) is None:
        return None
    config_dir = os.path.realpath(hass.config.config_dir)
    candidate = os.path.realpath(os.path.join(config_dir, path))

    def within(base: str) -> bool:
        return candidate == base or candidate.startswith(base + os.sep)

    # A top-level link such as www -> .storage would otherwise open the whole store.
    if within(config_dir) and not any(within(os.path.join(config_dir, allowed)) for allowed in FILESYSTEM_ALLOWED_DIRS):
        return None
    for allowed in FILESYSTEM_ALLOWED_DIRS:
        if within(os.path.realpath(os.path.join(config_dir, allowed))):
            return candidate
    return None


def _links_to_private_file(target: str, config_dir: str) -> bool:
    """Whether a file is secrets.yaml or a .storage file under another name, by identity. Executor only.

    A hard link has no other path to resolve to. A comparison that fails counts as a match.
    """
    if links_to_secrets_yaml(target, config_dir):
        return True
    try:
        status = os.stat(target)
        if status.st_nlink < 2:
            return False
        with os.scandir(os.path.join(config_dir, ".storage")) as entries:
            return any(os.path.samestat(status, entry.stat()) for entry in entries)
    except FileNotFoundError:
        return False
    except OSError:
        return True


def _listdir_page(target: str, args: dict) -> tuple[list[dict], dict] | str:
    """One page of a directory, probing only that page's entries; a string is a bad page argument."""
    paged = offset_page(sorted(os.listdir(target)), args, default_limit=LIST_FILES_DEFAULT_LIMIT, max_limit=LIST_FILES_MAX_LIMIT)
    if isinstance(paged, str):
        return paged
    names, envelope = paged
    return [{"name": name, "is_dir": os.path.isdir(os.path.join(target, name))} for name in names], envelope


async def _tool_list_files(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list files in an allowed config directory."""
    if effective_cap(access_key, "cap_filesystem") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "list_files"
    args, error = handler_arguments("list_files", args)
    if error:
        return _tool_error(error), "invalid_request", "list_files"
    path = str_arg(args.get("path"))
    if not path:
        return _tool_success(json.dumps({"directories": list(FILESYSTEM_ALLOWED_DIRS)})), "allowed", "list_files"
    target = await hass.async_add_executor_job(_resolve_fs_path, hass, path)
    if target is None or not await hass.async_add_executor_job(os.path.isdir, target):
        return _tool_error("Directory not found."), "not_found", path
    paged = await hass.async_add_executor_job(_listdir_page, target, args)
    if isinstance(paged, str):
        return _tool_error(paged), "invalid_request", path
    entries, envelope = paged
    body = fitted_offset_page(entries, envelope, lambda rows, env: {"path": path, **env, "entries": rows})
    return _tool_success(json.dumps(body, default=str)), "allowed", path


async def _tool_read_file(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read a UTF-8 text file from an allowed config directory."""
    if effective_cap(access_key, "cap_filesystem") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "read_file"
    args, error = handler_arguments("read_file", args)
    if error:
        return _tool_error(error), "invalid_request", "read_file"
    path = str_arg(args.get("path"))
    target = await hass.async_add_executor_job(_resolve_fs_path, hass, path)
    if target is None or not await hass.async_add_executor_job(os.path.isfile, target):
        return _tool_error("File not found."), "not_found", path
    if await hass.async_add_executor_job(_links_to_private_file, target, hass.config.config_dir):
        return _tool_error("File not found."), "not_found", path
    try:
        content = await hass.async_add_executor_job(_read_text_capped, target)
    except UnicodeDecodeError:
        # A ValueError too, so it is caught first: a binary file is not oversized.
        return _tool_error("File is not UTF-8 text, so it cannot be read."), "invalid_request", path
    except ValueError:
        return _tool_error("File exceeds the maximum readable size."), "invalid_request", path
    except OSError:
        _LOGGER.exception("read_file failed for %s", path)
        return _tool_error("Failed to read file."), "invalid_request", path
    return _tool_success(json.dumps({
        "path": path, "content": content, "content_hash": content_hash(content),
    }, default=str)), "allowed", path


# ---------------------------------------------------------------------------
# YAML configuration reads (cap_yaml_edit)
# ---------------------------------------------------------------------------


_YAML_READ_REFUSED = (
    "Only .yaml and .yml files inside the Home Assistant configuration directory can "
    "be read; files named like secrets, the esphome directory, and hidden directories are excluded. "
    "Use get_esphome_yaml for ESPHome device configuration."
)


def _yaml_read_path_ok(rel: str) -> bool:
    """Structural rules for a readable YAML path, applied to a config-relative path.

    Run against BOTH the caller's argument and the realpath-resolved result, so a
    symlink cannot rename its way past the extension or secrets.yaml rule.
    """
    parts = folded_path_parts(rel.replace(os.sep, "/"))
    if not parts:
        return False
    if any(p.startswith(".") for p in parts):
        return False  # .storage, .cloud, and any other hidden directory
    if parts[0] == "esphome":
        return False  # dedicated tool applies entity scope and credential masking
    name = parts[-1]
    return "secret" not in name and name.endswith((".yaml", ".yml"))


def _resolve_yaml_read_path(hass: HomeAssistant, file_arg: Any) -> tuple[str, str] | None:
    """Resolve a get_yaml_config file argument to (realpath, config-relative path).

    Returns None when the path is refused. Containment is checked on the realpath so
    '..' and symlinks cannot escape the configuration directory.
    """
    # A blank value means "not set" (models routinely send "" for an omitted
    # optional string), so it reads configuration.yaml rather than erroring.
    if file_arg is None or (isinstance(file_arg, str) and not file_arg.strip()):
        rel_arg = _CONFIG_YAML
    elif _usable_path_arg(file_arg) is not None:
        rel_arg = file_arg.strip()
    else:
        return None
    if os.path.isabs(rel_arg) or not _yaml_read_path_ok(rel_arg):
        return None
    config_dir = os.path.realpath(hass.config.config_dir)
    candidate = os.path.realpath(os.path.join(config_dir, rel_arg))
    if candidate != config_dir and not candidate.startswith(config_dir + os.sep):
        return None
    rel = os.path.relpath(candidate, config_dir)
    if not _yaml_read_path_ok(rel) or (os.path.isfile(candidate) and links_to_secrets_yaml(candidate, config_dir)):
        return None
    return candidate, rel


def _file_change_hash(text: str) -> str:
    """A per-process keyed change detector over a file's raw text; Pro's YAML writes take it as expected_hash."""
    # The file may hold what the read redacts, and a plain hash would confirm a guessed secret. The
    # value is comparable between two reads and differs after a restart.
    return hmac.new(_FILE_HASH_KEY, text.encode("utf-8"), hashlib.sha256).hexdigest()


def _fragment_text(fragment: Any) -> str:
    """Dump one YAML fragment for display, without the marker PyYAML adds after a bare scalar."""
    text = yaml_includes.dump_tagged(fragment)
    if text.endswith("\n...\n"):
        text = text[: -len("...\n")]
    return text


def _yaml_fragment(text: str, key: str, extra_secret_path: Any = None, *, masked: bool = True) -> tuple[bool, Any]:
    """Walk a dotted key path through the document, masked unless ``masked`` is False. Returns (found, value).

    Raises yaml_includes.YamlParseError when the document does not parse.
    """
    node = masked_yaml_data(text, extra_secret_path) if masked else yaml_includes.load_tagged_lenient(text)
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return False, None
        node = node[part]
    return True, node


async def _tool_get_yaml_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read a YAML config file, or one key inside it."""
    if effective_cap(access_key, "cap_yaml_edit") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_yaml_config"
    args, error = handler_arguments("get_yaml_config", args)
    if error:
        return _tool_error(error), "invalid_request", "get_yaml_config"
    resolved = await hass.async_add_executor_job(_resolve_yaml_read_path, hass, args.get("file"))
    if resolved is None:
        return _tool_error(_YAML_READ_REFUSED), "invalid_request", "get_yaml_config"
    path, rel = resolved
    key = args.get("key")
    if key is not None and (not isinstance(key, str) or not key.strip()):
        return _tool_error("key must be a non-empty string."), "invalid_request", "get_yaml_config"
    if not await hass.async_add_executor_job(os.path.isfile, path):
        # An absent file reads as empty content rather than an error, with the
        # same shape as the present-file case.
        body: dict[str, Any] = {
            "path": rel, "exists": False, "content": "", "content_hash": _file_change_hash(""),
        }
        if key is not None:
            body["key_found"] = False
        return _tool_success(json.dumps(body)), "allowed", "get_yaml_config"
    try:
        content = await hass.async_add_executor_job(_read_text_capped, path)
    except UnicodeDecodeError:
        return _tool_error(f"{rel} is not UTF-8 text, so it cannot be read."), "invalid_request", "get_yaml_config"
    except ValueError:
        return _tool_error(f"{rel} exceeds the maximum readable size."), "invalid_request", "get_yaml_config"
    except OSError:
        _LOGGER.exception("get_yaml_config failed to read %s", rel)
        return _tool_error(f"Failed to read {rel}."), "invalid_request", "get_yaml_config"
    # The hash covers the WHOLE file even when a fragment is returned, so it tells a
    # caller whether the file changed between two reads.
    body = {"path": rel, "exists": True, "content": "", "content_hash": _file_change_hash(content)}
    try:
        # A blueprint input that becomes a webhook ID is masked like webhook_id itself.
        webhook_inputs, unread = await hass.async_add_executor_job(
            webhook_input_paths, hass.config.config_dir, content)
        if key is None:
            body["content"] = await hass.async_add_executor_job(mask_yaml_text, content, webhook_inputs)
        else:
            found, fragment = await hass.async_add_executor_job(_yaml_fragment, content, key.strip(), webhook_inputs)
    except yaml_includes.YamlParseError as err:
        return (
            _tool_error(f"{rel} is not valid YAML, so its credentials cannot be masked: {err}"),
            "invalid_request", "get_yaml_config",
        )
    if unread:
        body["note"] = (
            f"Blueprint {', '.join(unread)} could not be read, so every input of the automations using it is "
            "redacted: an input may be a webhook ID.")
    if key is not None:
        body["key_found"] = found
        if any(config_credential_key(part) for part in key.strip().split(".")):
            # The fragment is the bare value, with no key left for the text to reveal it by.
            body["content"] = "<redacted>" if found else ""
        else:
            body["content"] = _fragment_text(fragment) if found else ""
        if (
            isinstance(fragment, yaml_includes.TaggedValue)
            and fragment.tag in yaml_includes.INCLUDE_TAGS
        ):
            # The key's real body lives in another file; name it so the agent can
            # read that file rather than concluding the key is empty.
            body["defined_via_include"] = fragment.value
    # The file as written, for the administrator's Conversation Log; the model gets the masked text.
    seen = dict(body)
    seen.pop("note", None)
    if key is None:
        seen["content"] = content
    elif found:
        _found, raw = await hass.async_add_executor_job(partial(_yaml_fragment, content, key.strip(), masked=False))
        seen["content"] = _fragment_text(raw)
    offer_operator_copy(_tool_success(json.dumps(seen, default=str)))
    return _tool_success(json.dumps(body, default=str)), "allowed", "get_yaml_config"
