"""Blueprint tools: list, read, and the create/edit/delete authoring surface.

Reads gate on cap_config_read. Writes need both cap_blueprint_write and the domain cap, because a
blueprint edit reloads every automation or script built from it while those configs stay
byte-identical; for the same reason the approval diff names the consumer entities. Writes use HA's
blueprint/save and blueprint/delete commands, which refuse deleting a blueprint in use. Phoenix
validates first with the same BLUEPRINT_SCHEMA and refuses a delete while the blueprint is in use,
so a doomed write gets no approval. This module
never imports the dispatcher.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any

from homeassistant.components.blueprint.errors import BlueprintInUse
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import (
    CAP_CONFIRM,
    CAP_DENY,
    MAX_DIFF_INLINE_BYTES,
    MAX_FILE_BYTES,
    MAX_PREVIEW_ENTITY_IDS,
)
from ..data import PhoenixData
from ..catalog_text import diff_summary_fields as _summary
from ..capability import effective_cap, reviewed_actions
from ..web_addresses import home_hosts
from ..helpers import log_fail_open
from ..helpers import content_hash
from ..redaction import redact_secrets_in_text
from ..config_recovery import ConfigurationRecoveryError, safe_snapshot
from ..request_authority import AuthorityChangedError, write_boundary
from ..access_key_store import AccessKeyRecord
from ..policy_engine import Permission, resolve_read
from ..authoring_validation import async_template_refusal
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE,
    _bind_reviewed,
    _cas_conflict,
    _gate,
    _missing_expected_hash,
    _noting_reviewed_actions,
    _read_text_capped,
    _record_version,
    _check_authority_before_dispatch,
    _recovery_failure,
    _reviewed_conflict,
    _tool_error,
    _tool_refused_before_write,
    _tool_success,
    _tool_uncertain,
    _truncate,
    _usable_path_arg,
    _version_content_payload,
)
from ..ws_dispatch import WsCommandNotDispatchedError, WsDispatchError, async_ws_command
from ..yaml_includes import refuse_tags, YamlParseError
from ..component_guard import ComponentNotLoaded, require_component

_LOGGER = logging.getLogger(__name__)


async def _domain_blueprints(hass: HomeAssistant, domain: str) -> dict:
    """Return {path: Blueprint | Exception} for a blueprint domain; raises if it cannot be read.

    HA stores a blueprint that failed to parse as its own exception, so callers must check each
    value.
    """
    if domain == "automation":
        require_component(hass, "automation")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.automation import async_get_blueprints as _get_bp
    else:
        require_component(hass, "script")
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.script import async_get_blueprints as _get_bp
    return await _get_bp(hass).async_get_blueprints()


async def _tool_list_blueprints(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list automation/script blueprints and their inputs (cap_config_read)."""
    if effective_cap(access_key, "cap_config_read") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "list_blueprints"
    domain_arg = str(args.get("domain") or "").strip().lower()
    domains = [domain_arg] if domain_arg in ("automation", "script") else ["automation", "script"]
    out: list[dict] = []
    # An unreadable domain or a blueprint that fails to parse must not vanish, or a
    # short list looks complete; each is reported in warnings and the listing still
    # succeeds.
    warnings: list[str] = []
    for dom in domains:
        try:
            blueprints = await _domain_blueprints(hass, dom)
        except Exception:  # a missing/again-failing domain yields no blueprints
            _LOGGER.debug("list_blueprints failed for domain %s", dom, exc_info=True)
            warnings.append(f"Failed to read {dom} blueprints; none are listed for that domain.")
            continue
        failed = 0
        for path, bp in sorted(blueprints.items()):
            if isinstance(bp, Exception):
                failed += 1  # a blueprint that failed to load is stored as its exception
                continue
            out.append(_blueprint_meta(dom, path, bp))
        if failed:
            warnings.append(f"{failed} {dom} blueprint(s) failed to load and were omitted.")
    body: dict[str, Any] = {"count": len(out), "blueprints": out}
    if warnings:
        body["warnings"] = warnings
    return _tool_success(json.dumps(body, default=str)), "allowed", "list_blueprints"


_BLUEPRINT_DOMAINS = ("automation", "script")

# The domain cap that must ALSO permit a blueprint write, per domain. Without it, a
# access key holding cap_blueprint_write but cap_script_write=deny could edit a script
# blueprint and rewire scripts it cannot write directly.
_BLUEPRINT_DOMAIN_CAPS = {
    "automation": "cap_automation_write",
    "script": "cap_script_write",
}

_BLUEPRINT_PATH_REFUSED = (
    "path must be a relative .yaml or .yml path inside the blueprint domain "
    "folder, e.g. 'my_author/my_blueprint.yaml'."
)
# Home Assistant's blueprint/save appends .yaml to any path not ending in exactly ".yaml",
# and lists only *.yaml files, so a .yml or .YAML target would land as a second file.
_BLUEPRINT_SAVE_NAME_REFUSED = (
    "Home Assistant saves a blueprint only under a path ending in .yaml (lower case) and adds "
    ".yaml to any other name, so this path would leave a second file. Use a .yaml path; to "
    "change a .yml blueprint, rename its file to .yaml first."
)


def _blueprint_save_name_error(rel: str) -> str | None:
    """The refusal for a path Home Assistant's blueprint/save would write under another name."""
    return None if rel.endswith(".yaml") else _BLUEPRINT_SAVE_NAME_REFUSED


def _resolve_blueprint_path(hass: HomeAssistant, domain: str, path: Any) -> tuple[str, str] | None:
    """Resolve a blueprint path to (realpath, config-relative path), or None.

    A real jail, since a create names a file that does not exist yet: relative only, .yaml/.yml, no
    dot-segments, realpath under <config>/blueprints/<domain>/.
    """
    # A name without an extension gets .yaml, as HA's own save adds it, and a leading
    # blueprints/<domain>/ names the same folder.
    if _usable_path_arg(path) is None:
        return None
    rel = path.strip().replace(os.sep, "/")
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or os.path.isabs(rel):
        return None
    if any(p.startswith(".") for p in parts):
        return None
    if [p.lower() for p in parts[:2]] == ["blueprints", domain] and len(parts) > 2:
        parts = parts[2:]
    if "." not in parts[-1]:
        parts[-1] += ".yaml"
    if not parts[-1].lower().endswith((".yaml", ".yml")):
        return None
    base = os.path.realpath(os.path.join(hass.config.config_dir, "blueprints", domain))
    candidate = os.path.realpath(os.path.join(base, *parts))
    if not candidate.startswith(base + os.sep):
        return None
    return candidate, "/".join(parts)


def _blueprint_consumers(hass: HomeAssistant, domain: str, path: str) -> list[str]:
    """Entity ids whose config comes from this blueprint, best-effort (empty on failure).

    Overwriting a blueprint reloads every consumer without changing their own
    configs, so the approval diff names them.
    """
    try:
        if domain == "automation":
            require_component(hass, "automation")
            # Local: optional component, imported only when this path runs.
            from homeassistant.components.automation import (
                automations_with_blueprint as _with_bp,
            )
        else:
            require_component(hass, "script")
            # Local: optional component, imported only when this path runs.
            from homeassistant.components.script import (
                scripts_with_blueprint as _with_bp,
            )
        return list(_with_bp(hass, path))
    except ComponentNotLoaded:  # annotation only; never block the gate
        return []
    except Exception as exc:
        log_fail_open(_LOGGER, "the approval diff does not name a blueprint's consumers", exc)
        return []


def _readable_consumers(consumers: list[str], access_key: AccessKeyRecord, hass: HomeAssistant) -> list[str]:
    return [entity_id for entity_id in consumers
            if resolve_read(entity_id, access_key, hass) in (Permission.READ, Permission.WRITE)]


def _named_consumers(consumers: list[str], domain: str, access_key: AccessKeyRecord, hass: HomeAssistant) -> str:
    """What uses a blueprint, naming only what the key can read and counting the rest."""
    readable = _readable_consumers(consumers, access_key, hass)[:MAX_PREVIEW_ENTITY_IDS]
    rest = len(consumers) - len(readable)
    if not readable:
        return f"{rest} {domain}(s)"
    return ", ".join(readable) + (f" and {rest} more" if rest else "")


# The one tag caller blueprint source may carry. Home Assistant's loader resolves !include and
# !env_var against the host and blueprint/save writes the resolved values into the file.
_BLUEPRINT_TAGS = frozenset({"!input"})


def _parse_blueprint_yaml(content: str) -> Any:
    """Blueprint source parsed by Home Assistant's loader once every tag but !input is refused.

    Raises YamlParseError for bad syntax, anchors or a refused tag, and HomeAssistantError
    when Home Assistant's loader refuses the text.
    """
    # Local: not part of the recorded Home Assistant import floor.
    from homeassistant.util import yaml as yaml_util

    refuse_tags(content, _BLUEPRINT_TAGS)
    return yaml_util.parse_yaml(content)


def _validate_blueprint_source(domain: str, content: str) -> str | None:
    """Validate blueprint YAML the way HA's own save path will. Error text or None.

    Side-effect-free, so it runs pre-gate. Mirrors blueprint/save, including the generic
    BLUEPRINT_SCHEMA for every domain, the declared-domain check and !input definitions.
    """
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.blueprint.models import Blueprint
    from homeassistant.components.blueprint.schemas import (
        BLUEPRINT_SCHEMA,
    )

    try:
        data = _parse_blueprint_yaml(content)
    except (HomeAssistantError, YamlParseError, RecursionError) as err:
        return f"content is not valid YAML: {err}"
    if not isinstance(data, dict):
        return "content must be a YAML mapping with a top-level 'blueprint' key."
    try:
        Blueprint(data, expected_domain=domain, schema=BLUEPRINT_SCHEMA)
    except HomeAssistantError as err:  # InvalidBlueprint and friends
        return f"not a valid {domain} blueprint: {err}"
    except Exception as err:  # never leak an unexpected type
        _LOGGER.debug("blueprint validation error", exc_info=True)
        return f"blueprint validation failed: {err}"
    return None


def _parsed_blueprint(content: str) -> Any:
    """Blueprint source as parsed YAML, or None when it does not parse or carries a refused tag."""
    try:
        return _parse_blueprint_yaml(content)
    except (HomeAssistantError, YamlParseError, RecursionError):
        return None


async def _blueprint_template_refusal(
    hass: HomeAssistant, content: str, data: PhoenixData, tool_name: str, current: str | None = None,
) -> tuple[dict, str, str] | None:
    """Refuse blueprint templates the template worker cannot compile and trial-render in time.

    Home Assistant compiles them when an automation or script built on the blueprint is
    validated, which create and edit of those do before any approval exists. Templates the
    ``current`` source already holds are not checked again.
    """
    parsed = await hass.async_add_executor_job(_parsed_blueprint, content)
    stored = await hass.async_add_executor_job(_parsed_blueprint, current) if current is not None else None
    if refusal := await async_template_refusal(parsed, hass, data, stored):
        return _tool_error(refusal), "invalid_request", tool_name
    return None


def _blueprint_meta(domain: str, path: str, bp: Any) -> dict:
    """The list_blueprints row shape, so both tools report a blueprint identically."""
    meta = bp.metadata or {}
    return {
        "domain": domain,
        "path": path,
        "name": meta.get("name") or path,
        "description": meta.get("description"),
        "input": meta.get("input"),
        "source_url": meta.get("source_url"),
    }


async def _tool_get_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read one blueprint's raw YAML source (cap_config_read)."""
    if effective_cap(access_key, "cap_config_read") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_blueprint"
    domain = str(args.get("domain") or "").strip().lower()
    if domain not in ("automation", "script"):
        return _tool_error("domain must be 'automation' or 'script'."), "invalid_request", "get_blueprint"
    path = str(args.get("path") or "").strip()
    if not path:
        return _tool_error("Missing required argument: path"), "invalid_request", "get_blueprint"
    try:
        blueprints = await _domain_blueprints(hass, domain)
    except Exception:  # the domain could not be read at all
        _LOGGER.debug("get_blueprint failed to list domain %s", domain, exc_info=True)
        return _tool_error("Failed to read blueprints."), "invalid_request", "get_blueprint"
    bp = blueprints.get(path)
    if bp is None:
        # The jail: only a path HA itself enumerated is ever joined onto the
        # blueprints directory, so traversal cannot be expressed here at all.
        return _tool_error("Blueprint not found."), "not_found", "get_blueprint"
    if isinstance(bp, Exception):
        return _tool_error("Blueprint failed to load."), "invalid_request", "get_blueprint"
    target = hass.config.path("blueprints", domain, path)
    try:
        content = await hass.async_add_executor_job(_read_text_capped, target)
    except ValueError:
        return _tool_error("Blueprint file exceeds the maximum readable size."), "invalid_request", "get_blueprint"
    except OSError:
        return _tool_error("Failed to read blueprint file."), "invalid_request", "get_blueprint"
    # Raw file text, not bp.data: the parsed form holds HA Input placeholder
    # objects that do not serialize, and the source is what an author needs to see.
    # Over the same text edit_blueprint compares with, so it can refuse an edit of a changed file.
    body = {**_blueprint_meta(domain, path, bp), "content": content, "content_hash": content_hash(content)}
    if "input" in args:
        inputs = args.get("input")
        if not isinstance(inputs, dict):
            return _tool_error("input must be an object of blueprint input values."), "invalid_request", "get_blueprint"
        try:
            rendered = await async_ws_command(hass, "blueprint/substitute", {"domain": domain, "path": path, "input": inputs})
        except WsDispatchError as exc:
            # Drop HA's error code; the message names the missing or invalid input.
            reason = re.sub(r"^[a-z_]+: ", "", str(exc))
            return _tool_error(f"The blueprint could not be rendered with these inputs: {reason}"), "invalid_request", "get_blueprint"
        body["substituted_config"] = rendered.get("substituted_config") if isinstance(rendered, dict) else None
    return _tool_success(json.dumps(body, default=str)), "allowed", "get_blueprint"


async def _blueprint_write_precheck(
    args: dict, hass: HomeAssistant, tool_name: str, *, needs_content: bool
) -> tuple[tuple[dict, str, str] | None, str, str]:
    """Pre-gate validation for a blueprint write, run after the cap-deny checks.

    Returns (refusal_response | None, realpath, config-relative path); the first is a complete tool
    response, so callers can `return pre`.
    """
    # Running after the deny checks means a denied access key learns nothing about its own payload.
    def _refuse(message: str) -> tuple[tuple[dict, str, str], str, str]:
        return (_tool_error(message), "invalid_request", tool_name), "", ""

    domain = str(args.get("domain") or "").strip().lower()
    if domain not in _BLUEPRINT_DOMAINS:
        return _refuse("domain must be 'automation' or 'script'.")
    resolved = await hass.async_add_executor_job(_resolve_blueprint_path, hass, domain, args.get("path"))
    if resolved is None:
        return _refuse(_BLUEPRINT_PATH_REFUSED)
    target, rel = resolved
    if needs_content:
        if (name_error := _blueprint_save_name_error(rel)) is not None:
            return _refuse(name_error)
        content = args.get("content")
        if not isinstance(content, str) or not content.strip():
            return _refuse("content must be a non-empty string.")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            return _refuse("Content exceeds the maximum file size.")
        problem = await hass.async_add_executor_job(_validate_blueprint_source, domain, content)
        if problem is not None:
            return _refuse(problem)
    return None, target, rel


def _blueprint_denied(access_key: AccessKeyRecord, args: dict, tool_name: str) -> tuple[dict, str, str] | None:
    """Uniform Forbidden when either key of the blueprint dual gate denies."""
    if effective_cap(access_key, "cap_blueprint_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    domain = str(args.get("domain") or "").strip().lower()
    domain_cap = _BLUEPRINT_DOMAIN_CAPS.get(domain)
    if domain_cap is not None and effective_cap(access_key, domain_cap) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    return None


def _blueprint_gate_cap(access_key: AccessKeyRecord, domain: Any) -> str:
    """The capability whose mode gates a blueprint write: Confirm on either key wins.

    A blueprint edit changes every config built on it, so the domain's Confirm applies too.
    _blueprint_denied handles Deny earlier.
    """
    domain_cap = _BLUEPRINT_DOMAIN_CAPS.get(str(domain or "").strip().lower())
    if (effective_cap(access_key, "cap_blueprint_write") != CAP_CONFIRM
            and domain_cap is not None and effective_cap(access_key, domain_cap) == CAP_CONFIRM):
        return domain_cap
    return "cap_blueprint_write"


def _added_blueprint_actions(content: str, current: str | None, home: frozenset[str] = frozenset()) -> list[str]:
    """What this source adds that needs a person's review: every config built on it runs it."""
    def actions(source: str | None) -> frozenset[str]:
        if source is None:
            return frozenset()
        try:
            return reviewed_actions(_parse_blueprint_yaml(source), home)
        except (HomeAssistantError, YamlParseError, RecursionError):
            return frozenset()
    return sorted(actions(content) - actions(current))


async def _read_blueprint_source(hass: HomeAssistant, target: str) -> str | None:
    """Current blueprint file text, or None when absent or unreadable."""
    if not await hass.async_add_executor_job(os.path.isfile, target):
        return None
    try:
        return await hass.async_add_executor_job(_read_text_capped, target)
    except (OSError, ValueError):
        return None


def _canonical_blueprint_source(domain: str, content: str) -> str:
    """Return the source HA's blueprint/save command will persist."""
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.blueprint.models import Blueprint
    from homeassistant.components.blueprint.schemas import BLUEPRINT_SCHEMA

    try:
        parsed = _parse_blueprint_yaml(content)
    except (YamlParseError, RecursionError) as err:
        raise ConfigurationRecoveryError("Blueprint source is not safe YAML.") from err
    if not isinstance(parsed, dict):
        raise ConfigurationRecoveryError("Blueprint source must be a YAML mapping.")
    return Blueprint(parsed, expected_domain=domain, schema=BLUEPRINT_SCHEMA).yaml()


def _blueprint_recovery_snapshot(domain: str, rel: str, content: str | None) -> dict:
    """Capture exact blueprint source only when textual secret scrubbing is lossless."""
    if content is not None and redact_secrets_in_text(content, reader=False) != content:
        raise ConfigurationRecoveryError("Blueprint source contains secret-shaped content and cannot be snapshotted safely.")
    return safe_snapshot({
        "snapshot_type": "blueprint_source", "schema": 1,
        "domain": domain, "path": rel,
        "exists": content is not None, "content": content,
    }) or {}


async def _blueprint_recovery_precheck(
    hass: HomeAssistant, target: str, domain: str, rel: str,
    content: str | None, tool: str,
) -> tuple[dict, str, str] | None:
    """Refuse inadmissible existing or intended source before approval."""
    domain = domain.strip().lower()
    before = await _read_blueprint_source(hass, target)
    if before is None and await hass.async_add_executor_job(os.path.isfile, target):
        return _tool_error("The existing blueprint cannot be read completely for recovery."), "invalid_request", tool
    try:
        _blueprint_recovery_snapshot(domain, rel, before)
        expected = await hass.async_add_executor_job(_canonical_blueprint_source, domain, content) if content is not None else None
        _blueprint_recovery_snapshot(domain, rel, expected)
    except ConfigurationRecoveryError as err:
        return _tool_error(f"{err} Approval cannot override this check; nothing was dispatched."), "invalid_request", tool
    return None


async def _build_diff_blueprint(
    args: dict, hass: HomeAssistant, op: str, *, reviewed: str | None = None
) -> dict:
    """Approval diff for a blueprint write; `reviewed` is the source its approval is bound to.

    For an edit or delete the consumer list is the point: a small YAML diff can
    rewire every automation or script built from the blueprint.
    """
    domain = str(args.get("domain") or "").strip().lower()
    resolved = await hass.async_add_executor_job(_resolve_blueprint_path, hass, domain, args.get("path"))
    rel = resolved[1] if resolved else str(args.get("path") or "")
    before = reviewed
    if before is None and resolved:
        before = await _read_blueprint_source(hass, resolved[0])
    content = args.get("content") if isinstance(args.get("content"), str) else None
    consumers = await hass.async_add_executor_job(
        _blueprint_consumers, hass, domain, rel) if rel else []
    fields = (
        _summary(f"blueprint.{op}.consumers", domain=domain, rel=rel, count=len(consumers))
        if consumers and op != "create"
        else _summary(f"blueprint.{op}", domain=domain, rel=rel)
    )
    return {
        "kind": "yaml_diff",
        **fields,
        "target": {"type": "blueprint", "id": f"{domain}/{rel}", "label": rel},
        "before": _truncate(before, max_chars=MAX_DIFF_INLINE_BYTES) if before else None,
        "after": _truncate(content, max_chars=MAX_DIFF_INLINE_BYTES) if content else None,
        "preview": {
            "domain": domain,
            "path": rel,
            "used_by": consumers[:MAX_PREVIEW_ENTITY_IDS],
            "used_by_count": len(consumers),
        },
    }


async def _tool_create_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: create a new blueprint (Confirm-gated)."""
    denied = _blueprint_denied(access_key, args, "create_blueprint")
    if denied is not None:
        return denied
    pre, target, rel = await _blueprint_write_precheck(
        args, hass, "create_blueprint", needs_content=True)
    if pre is not None:
        return pre
    pre = await _blueprint_template_refusal(hass, args["content"], data, "create_blueprint")
    if pre is not None:
        return pre
    pre = await _blueprint_recovery_precheck(hass, target, args["domain"], rel, args["content"], "create_blueprint")
    if pre is not None:
        return pre
    actions = await hass.async_add_executor_job(_added_blueprint_actions, args["content"], None, home_hosts(hass))
    blocked = await _gate(
        _blueprint_gate_cap(access_key, args.get("domain")), access_key, hass, data,
        tool_name="create_blueprint", args=args, request_id=request_id,
        client_ip=client_ip, diff=_noting_reviewed_actions(lambda: _build_diff_blueprint(args, hass, "create"), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_create_blueprint(args, access_key, hass, data)


async def _tool_edit_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: replace an existing blueprint's source (Confirm-gated)."""
    denied = _blueprint_denied(access_key, args, "edit_blueprint")
    if denied is not None:
        return denied
    if missing := _missing_expected_hash(args, "edit_blueprint", "get_blueprint"):
        return missing
    pre, target, rel = await _blueprint_write_precheck(
        args, hass, "edit_blueprint", needs_content=True)
    if pre is not None:
        return pre
    current = await _read_blueprint_source(hass, target)
    if current is None:
        return _tool_error("Blueprint not found."), "not_found", "edit_blueprint"
    if stale := _cas_conflict(args["expected_hash"], current, "edit_blueprint"):
        return stale
    pre = await _blueprint_template_refusal(hass, args["content"], data, "edit_blueprint", current)
    if pre is not None:
        return pre
    pre = await _blueprint_recovery_precheck(hass, target, args["domain"], rel, args["content"], "edit_blueprint")
    if pre is not None:
        return pre
    actions = await hass.async_add_executor_job(_added_blueprint_actions, args["content"], current, home_hosts(hass))
    args = _bind_reviewed(args, current)
    blocked = await _gate(
        _blueprint_gate_cap(access_key, args.get("domain")), access_key, hass, data,
        tool_name="edit_blueprint", args=args, request_id=request_id,
        client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_blueprint(args, hass, "edit", reviewed=current), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_blueprint(args, access_key, hass, data)


async def _tool_delete_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: delete a blueprint (Confirm-gated)."""
    denied = _blueprint_denied(access_key, args, "delete_blueprint")
    if denied is not None:
        return denied
    pre, target, rel = await _blueprint_write_precheck(
        args, hass, "delete_blueprint", needs_content=False)
    if pre is not None:
        return pre
    current = await _read_blueprint_source(hass, target)
    if current is None:
        return _tool_error("Blueprint not found."), "not_found", "delete_blueprint"
    pre = await _blueprint_recovery_precheck(hass, target, args["domain"], rel, None, "delete_blueprint")
    if pre is not None:
        return pre
    # Core refuses to delete a blueprint in use, so such a delete gets no approval. One put in use
    # after this check is still refused by Core at the write, below.
    consumers = await hass.async_add_executor_job(_blueprint_consumers, hass, args["domain"], rel)
    if consumers:
        return _tool_refused_before_write(
            f"This blueprint is used by {_named_consumers(consumers, args['domain'], access_key, hass)}, and Home Assistant refuses to delete a blueprint in "
            "use, so nothing was deleted. Remove or change those first."), "invalid_request", "delete_blueprint"
    args = _bind_reviewed(args, current)
    blocked = await _gate(
        _blueprint_gate_cap(access_key, args.get("domain")), access_key, hass, data,
        tool_name="delete_blueprint", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_blueprint(args, hass, "delete", reviewed=current),
    )
    if blocked is not None:
        return blocked
    return await _execute_delete_blueprint(args, access_key, hass, data)


async def _save_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    *, tool_name: str, allow_override: bool,
) -> tuple[dict, str, str]:
    """Shared apply path for create/edit: HA's blueprint/save does the real work."""
    denied = _blueprint_denied(access_key, args, tool_name)
    if denied is not None:
        return denied
    pre, target, rel = await _blueprint_write_precheck(
        args, hass, tool_name, needs_content=True)
    if pre is not None:
        return pre
    domain = str(args.get("domain") or "").strip().lower()
    content = args["content"]
    expected_source = await hass.async_add_executor_job(_canonical_blueprint_source, domain, content)
    before = await _read_blueprint_source(hass, target)
    if allow_override and before is None:
        return _tool_error("Blueprint not found."), "not_found", tool_name
    if not allow_override and before is not None:
        return _tool_error(
            "A blueprint already exists at that path; use edit_blueprint to replace it."
        ), "invalid_request", tool_name
    # A restore sends no expected_hash; a request's is compared again here, after any approval wait.
    stale = (_reviewed_conflict(args, before, tool_name)
             or _cas_conflict(args.get("expected_hash"), before, tool_name)) if allow_override else None
    if stale is not None:
        return stale
    consumers = await hass.async_add_executor_job(_blueprint_consumers, hass, domain, rel)
    resource = f"blueprint:{domain}/{rel}"
    recovery = data.config_recovery
    sent = None
    try:
        before_snapshot = _blueprint_recovery_snapshot(domain, rel, before)
        async with recovery.resource(resource):
            rid = await recovery.begin(resource, tool_name, access_key.id, before_snapshot,
                expected=_blueprint_recovery_snapshot(domain, rel, expected_source))
            try:
                await recovery.mark(rid, "dispatching")
                if await _read_blueprint_source(hass, target) != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("The blueprint changed while preparing its recovery snapshot; nothing was dispatched."), "invalid_request", tool_name
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                try:
                    result = await async_ws_command(hass, "blueprint/save", {
                        "domain": domain, "path": rel, "yaml": content,
                        "allow_override": allow_override,
                    })
                except WsCommandNotDispatchedError as exc:
                    await recovery.mark(rid, "not_applied", error="save_rejected")
                    return _tool_error(f"Failed to save blueprint: {exc}"), "invalid_request", tool_name
                except WsDispatchError as exc:
                    await recovery.mark(rid, "unknown", error="save_rejected")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": f"Blueprint save outcome is unknown: {exc}",
                    }), "invalid_request", resource
                observed = await _read_blueprint_source(hass, target)
                if observed != expected_source:
                    await recovery.mark(rid, "partial", observed_hash=content_hash(observed or ""))
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Blueprint save landed but readback differs; do not retry automatically.",
                    }), "invalid_request", resource
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed or ""))
                await recovery.set_source(rid, _blueprint_recovery_snapshot(domain, rel, observed))
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # retain the dispatch record when readback is incomplete
        _LOGGER.exception("blueprint recovery transaction failed for %s", resource)
        return _recovery_failure(
            exc, sent, lost="Blueprint save outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", tool_name
    await _record_version(
        data, access_key, resource_type="blueprint", resource_id=f"{domain}/{rel}",
        action="edit" if before is not None else "create",
        before=_version_content_payload(before) if before is not None else None,
        after=_version_content_payload(observed),
        alias=rel,
    )
    body = {
        "domain": domain,
        "path": rel,
        "saved": True,
        # The source is read back before this point; a mismatch returns status partial instead.
        "verified": True,
        "overrides_existing": bool((result or {}).get("overrides_existing")) if isinstance(result, dict) else before is not None,
        "recovery_id": rid,
    }
    if consumers:
        body["reloaded"] = _readable_consumers(consumers, access_key, hass)
        body["note"] = (
            f"{len(consumers)} existing {domain}(s) built from this blueprint were "
            "reloaded and now run the new version."
        )
    return _tool_success(json.dumps(body, default=str)), "allowed", f"blueprint:{domain}/{rel}"


@write_boundary
async def _execute_create_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    return await _save_blueprint(
        args, access_key, hass, data, tool_name="create_blueprint", allow_override=False)


@write_boundary
async def _execute_edit_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    return await _save_blueprint(
        args, access_key, hass, data, tool_name="edit_blueprint", allow_override=True)


@write_boundary
async def _execute_delete_blueprint(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    denied = _blueprint_denied(access_key, args, "delete_blueprint")
    if denied is not None:
        return denied
    pre, target, rel = await _blueprint_write_precheck(
        args, hass, "delete_blueprint", needs_content=False)
    if pre is not None:
        return pre
    domain = str(args.get("domain") or "").strip().lower()
    before = await _read_blueprint_source(hass, target)
    if before is None:
        return _tool_error("Blueprint not found."), "not_found", "delete_blueprint"
    stale = _reviewed_conflict(args, before, "delete_blueprint")
    if stale is not None:
        return stale
    resource = f"blueprint:{domain}/{rel}"
    recovery = data.config_recovery
    sent = None
    try:
        before_snapshot = _blueprint_recovery_snapshot(domain, rel, before)
        async with recovery.resource(resource):
            rid = await recovery.begin(resource, "delete_blueprint", access_key.id, before_snapshot,
                expected=_blueprint_recovery_snapshot(domain, rel, None))
            try:
                await recovery.mark(rid, "dispatching")
                if await _read_blueprint_source(hass, target) != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("The blueprint changed while preparing its recovery snapshot; nothing was dispatched."), "invalid_request", "delete_blueprint"
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                try:
                    await async_ws_command(hass, "blueprint/delete", {"domain": domain, "path": rel})
                except WsCommandNotDispatchedError as exc:
                    await recovery.mark(rid, "not_applied", error="delete_rejected")
                    return _tool_error(f"Failed to delete blueprint: {exc}"), "invalid_request", "delete_blueprint"
                except WsDispatchError as exc:
                    if isinstance(exc.__cause__, BlueprintInUse):
                        # Core checks use before it removes the file, so nothing was deleted.
                        await recovery.mark(rid, "not_applied", error="blueprint_in_use")
                        return _tool_refused_before_write(
                            "This blueprint is used by an automation or script, so nothing was deleted. "
                            "Remove or change those first."), "invalid_request", "delete_blueprint"
                    await recovery.mark(rid, "unknown", error="delete_rejected")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": f"Blueprint delete outcome is unknown: {exc}",
                    }), "invalid_request", resource
                if await _read_blueprint_source(hass, target) is not None:
                    await recovery.mark(rid, "partial", observed="blueprint_still_exists")
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Blueprint delete was submitted but the file remains; do not retry automatically.",
                    }), "invalid_request", resource
                await recovery.mark(rid, "verified", observed="blueprint_absent")
                await recovery.set_source(rid, _blueprint_recovery_snapshot(domain, rel, None))
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # keep incomplete outcomes recoverable
        _LOGGER.exception("blueprint deletion recovery failed for %s", resource)
        return _recovery_failure(
            exc, sent, lost="Blueprint delete outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", "delete_blueprint"
    await _record_version(
        data, access_key, resource_type="blueprint", resource_id=f"{domain}/{rel}",
        action="delete", before=_version_content_payload(before), after=None, alias=rel,
    )
    return _tool_success(json.dumps({
        "domain": domain, "path": rel, "deleted": True, "verified": True, "recovery_id": rid,
    }, default=str)), "allowed", f"blueprint:{domain}/{rel}"
