"""Authoring tools: automation, script and scene CRUD over the YAML config store.

Each domain stores configs in a top-level YAML file a human may also edit, written under its own
asyncio.Lock that is released only once the worker writing the file has finished, even when the
request is cancelled. An edit request must carry an expected_hash (an admin restore runs without
one), checked before gating and again in the worker job that writes; an edit or delete also binds
the hash of the entry its review showed, and that job refuses it once the entry has changed. `yaml_includes` reads through every !include but
writes only HA's own editor file, refusing hand-written entries before any approval exists. A scene
naming an entity the key cannot write is refused, or a key could snapshot and restore entities
outside its scope. This module never imports the dispatcher.
"""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import json
import logging
import re
import threading
import uuid
from datetime import datetime
from functools import partial
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from traceback import format_exc, format_tb
from typing import Any, Literal, TypeVar

import voluptuous as vol

from homeassistant.components.automation.config import async_validate_config_item as _validate_automation_config
from homeassistant.components.homeassistant.scene import PLATFORM_SCHEMA as _SCENE_PLATFORM_SCHEMA
from homeassistant.components.script.config import async_validate_config_item as _validate_script_config
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.core import HomeAssistant
from homeassistant.core import Context, State

from ..authoring_validation import (
    CONFIG_ERRORS, async_template_refusal, async_validation_message, authoring_input_error, validation_message,
)
from ..const import APPROVAL_REVIEWED_HASH_KEY, CAP_DENY, DOMAIN, EDITOR_EMPTY_PLACEHOLDER_KEYS, TRACE_SCOPE_MAX_DEPTH
from ..template_scope import HelperScopeError, caller_template_strings, is_template, template_entities
from ..data import PhoenixData
from ..entity_registration import async_observe_registration
from ..helpers import log_fail_open
from ..helpers import content_hash
from ..tool_input import dict_arg, str_arg, str_list_arg
from ..catalog_text import diff_summary_fields as _summary, review_fields, review_text
from ..conversation_log import offer_operator_copy, operator_copy_wanted
from ..capability import effective_cap, reviewed_actions, strictest_capability
from ..web_addresses import home_hosts
from ..rules_gate import authored_guardrails, item_guardrail, report_refused_entities
from ..stored_steps import stored_item_entity
from ..log_read import _strict_phoenix_log_text
from ..redaction import instance_entity_domains, redact_inaccessible_entity_ids_in_text, service_not_entity
from ..time_text import parse_datetime
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE, _bind_reviewed, _cas_conflict, _gate, _missing_expected_hash, _noting_reviewed_actions,
    _record_version, _reviewed_conflict, _tool_error, _tool_refused_before_write, _tool_uncertain, _tool_success, _truncate,
    fitted_list, hand_written_review, longest_fitting,
)
from ..policy_engine import (
    Permission, filter_entities_for_access_key, group_member_denied, group_member_ids, resolve, resolve_read,
    is_credential_key, physical_gate_reached, scrub_sensitive_attributes,
)
from ..request_authority import AuthorityChangedError, check_request_authority, write_boundary
from ..access_key_store import AccessKeyRecord, is_health
from .. import yaml_includes
from .discovery import _registry_relationship_preview, async_config_warnings

_LOGGER = logging.getLogger(__name__)


_AUTOMATION_LOCK_KEY = f"{DOMAIN}_automation_lock"
_SCRIPT_LOCK_KEY = f"{DOMAIN}_script_lock"


async def _finish_entity_write(
    hass: HomeAssistant, access_key: AccessKeyRecord, *, domain: Literal["automation", "scene", "script"],
    storage_id: str, config: dict, tool_name: str,
) -> tuple[dict, str, str]:
    """Reload a saved, versioned write and report observation separately.

    Neither a failed reload nor a registration timeout undoes the committed configuration. Never
    retry a write or reload here; cancellation and authority failures stay at the dispatch boundary.
    """
    body: dict[str, Any] = {
        "write_success": True, f"{domain}_id": storage_id, "config": config,
        "reload_status": "completed",
    }
    if is_health(access_key):
        # A Health fix is built from the stored configuration, not by the agent, which may run on a cloud
        # model: a webhook ID in it is the administrator's alone.
        del body["config"]
    check_request_authority()
    try:
        await hass.services.async_call(domain, "reload", blocking=True)
    except AuthorityChangedError:
        raise
    except Exception as exc:
        check_request_authority()
        _LOGGER.error(
            "%s reload failed after configuration was saved: %s",
            tool_name, _strict_phoenix_log_text(format_exc(), access_key, hass),
        )
        body.update(
            reload_status="failed",
            registration={"status": "not_checked", "entity_id": None, "state_present": None},
            error=(
                _strict_phoenix_log_text(str(exc), access_key, hass)[:500]
                if isinstance(exc, HomeAssistantError)
                else "Internal reload error. Check HA logs for details."
            ),
            message="Configuration saved, but reload failed. Inspect the saved configuration and HA logs before retrying reload; do not repeat the create operation.",
            status="partial", retry_safe=False,
        )
        # The save landed, so an approval closes as interrupted, never as a write that did nothing.
        return _tool_uncertain(body), "invalid_request", tool_name

    try:
        body["registration"] = await async_observe_registration(hass, access_key, domain, storage_id)
    except AuthorityChangedError:
        raise
    except Exception:
        check_request_authority()
        _LOGGER.error(
            "%s registration observation failed: %s",
            tool_name, _strict_phoenix_log_text(format_exc(), access_key, hass),
        )
        body["registration"] = {"status": "observation_failed", "entity_id": None, "state_present": None}
    check_request_authority()
    if domain == "automation":
        # Automation results have always named the entity at the top level.
        body["entity_id"] = body["registration"]["entity_id"]
    if domain in ("automation", "script"):
        warnings = await async_config_warnings(hass, access_key, domain, config)
        check_request_authority()
        if warnings:
            body["warnings"] = warnings
    status = body["registration"]["status"]
    if status == "timed_out":
        body["message"] = "Configuration saved and reload completed. Entity registration or live state was not observed within the wait budget and access key scope. Retry a lookup, not the write."
    elif status == "disabled":
        body["message"] = "Configuration saved and reload completed. The registered entity is disabled."
    elif status == "observation_failed":
        body["message"] = "Configuration saved and reload completed, but entity observation failed. Check HA logs and retry a lookup, not the write."
    return _tool_success(json.dumps(body, indent=2, default=str)), "allowed", tool_name


def _get_automation_lock(hass: HomeAssistant) -> asyncio.Lock:
    if _AUTOMATION_LOCK_KEY not in hass.data:
        hass.data[_AUTOMATION_LOCK_KEY] = asyncio.Lock()
    return hass.data[_AUTOMATION_LOCK_KEY]


def _get_script_lock(hass: HomeAssistant) -> asyncio.Lock:
    if _SCRIPT_LOCK_KEY not in hass.data:
        hass.data[_SCRIPT_LOCK_KEY] = asyncio.Lock()
    return hass.data[_SCRIPT_LOCK_KEY]


_SCENE_LOCK_KEY = f"{DOMAIN}_scene_yaml_lock"


@contextlib.asynccontextmanager
async def authoring_file_locks(hass: HomeAssistant) -> AsyncIterator[None]:
    """Hold the automation, script and scene locks, always in this order, for a writer that may touch any of their files."""
    async with _get_automation_lock(hass), _get_script_lock(hass), _get_scene_lock(hass):
        yield


_T = TypeVar("_T")


# How long a cancelled request keeps its domain lock while its write finishes. A file write takes
# milliseconds; one still running after a minute is stalled (a hung network share), and Home
# Assistant's own final-write shutdown stage gives writes the same minute.
_CANCELLED_WRITE_WAIT_SECONDS = 60.0


async def _locked_write(lock: asyncio.Lock, work: Callable[[threading.Event], Awaitable[_T]]) -> _T:
    """Run work under lock to its end, even when the caller is cancelled meanwhile.

    A cancelled request keeps the lock until work finishes, at most _CANCELLED_WRITE_WAIT_SECONDS.
    Work still running then has its abandon flag set, so its worker replaces no file, and is
    cancelled before it records a version; the lock is released and the stall logged. The
    cancellation is raised either way; further cancellations do not shorten it.
    """
    abandoned = threading.Event()
    async with lock:
        task = asyncio.ensure_future(work(abandoned))
        try:
            return await asyncio.shield(task)
        except asyncio.CancelledError:
            if task.done():
                raise
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _CANCELLED_WRITE_WAIT_SECONDS
        while not task.done() and loop.time() < deadline:
            try:
                await asyncio.wait({task}, timeout=deadline - loop.time())
            except asyncio.CancelledError:
                pass
        if not task.done():
            # Its executor thread cannot be stopped: the flag keeps it from replacing the file unless
            # it is already inside the replace, and the job stops here, so it records no version.
            abandoned.set()
            task.cancel()
            _LOGGER.warning("A cancelled configuration write did not finish within %ss; its lock is released "
                            "and the write is abandoned", _CANCELLED_WRITE_WAIT_SECONDS)
        elif not task.cancelled() and task.exception() is not None:
            _LOGGER.debug("A write finished with an error after its request was cancelled", exc_info=task.exception())
        raise asyncio.CancelledError


def _in_request_context(job: Callable[[], _T]) -> Callable[[], _T]:
    """Bind a yaml_includes job to a copy of this request's context, which the executor does not carry.

    The edition's authoring hook reads the caller there (request_authority, approval, admin restore).
    """
    return partial(contextvars.copy_context().run, job)


def _raise_if_abandoned(abandoned: threading.Event) -> None:
    """Raise CancelledError when _locked_write gave up on this write. Call before recording a version."""
    if abandoned.is_set():
        raise asyncio.CancelledError


def _get_scene_lock(hass: HomeAssistant) -> asyncio.Lock:
    if _SCENE_LOCK_KEY not in hass.data:
        hass.data[_SCENE_LOCK_KEY] = asyncio.Lock()
    return hass.data[_SCENE_LOCK_KEY]


_SCRIPT_ID_RE = re.compile(r"^[a-z0-9_]+$")
_DELETE_EXPECTED_HASH = "_phoenix_delete_expected_hash"
_ENTRY_NOT_CAPTURED = object()


async def _read_config_entry(hass: HomeAssistant, domain: str, entry_id: str) -> Any:
    """Tag-encoded stored config for one automation/script/scene entry, or None."""
    # A !secret renders as the display string "!secret name" and is never resolved, so the result is
    # JSON-safe and hashable for the compare-and-swap guard.
    return await hass.async_add_executor_job(
        yaml_includes.read_entry, hass.config.config_dir, domain, entry_id,
    )


def _in_stored_order(new: Any, old: Any) -> Any:
    """`new` with each mapping's keys in `old`'s order where both have them, recursively.

    Key order means nothing to Home Assistant. Matching the stored order keeps an edit's review
    diff, and the change to the file, to the values that changed. Lists match item by item. An
    empty editor placeholder (`metadata: {}`) that `new` leaves out of a call to the same action is
    kept, since leaving it out changes nothing; any other key `new` lacks stays removed.
    """
    if isinstance(new, dict) and isinstance(old, dict):
        called = new.get("action", new.get("service"))
        same_call = called is not None and called == old.get("action", old.get("service"))
        ordered = {key: _in_stored_order(new[key], old[key]) if key in new else {} for key in old
                   if key in new or (same_call and key in EDITOR_EMPTY_PLACEHOLDER_KEYS and old[key] == {})}
        ordered.update((key, value) for key, value in new.items() if key not in ordered)
        return ordered
    if isinstance(new, list) and isinstance(old, list):
        return [_in_stored_order(item, old[i]) if i < len(old) else item for i, item in enumerate(new)]
    return new


def _edited_config(config: dict, current: Any, id_key: str | None, entry_id: str) -> dict:
    """The config an edit writes: the stored id under id_key, keys in the stored entry's order.

    The approval diff's after side and the write both come from here, so the review shows
    exactly what is written and nothing the agent did not change.
    """
    if id_key is not None:
        config = {**{k: v for k, v in config.items() if k != id_key}, id_key: entry_id}
    return _in_stored_order(config, current)


async def _added_reviewed_actions(
    hass: HomeAssistant, domain: str, entry_id: str | None, config: Any, *, current: Any = _ENTRY_NOT_CAPTURED,
) -> list[str]:
    """What this save adds that needs a person's review, whatever the capability's mode.

    What an entry already calls gives no new reach, so a small edit of it stays unreviewed. An
    entry that cannot be read counts as calling nothing; a passed current skips the read.
    """
    home = home_hosts(hass)
    if current is not _ENTRY_NOT_CAPTURED:
        return sorted(reviewed_actions(config, home) - reviewed_actions(current, home))
    current = None
    if entry_id:
        try:
            current = await _read_config_entry(hass, domain, entry_id)
        except Exception:  # noqa: BLE001 - an unreadable entry only costs a review
            _LOGGER.debug("Could not read %s %s", domain, entry_id, exc_info=True)
    return sorted(reviewed_actions(config, home) - reviewed_actions(current, home))


async def _authored_guardrails(
    hass: HomeAssistant, access_key: AccessKeyRecord, domain: str, entry_id: str | None, config: Any,
    *, current: Any = _ENTRY_NOT_CAPTURED,
) -> tuple[str | None, list[str]]:
    """(refusal, what needs a person's review) for what the steps this save adds reach.

    The stored entry is read unless the caller passes it as ``current``.
    """
    if current is _ENTRY_NOT_CAPTURED:
        current = None
        if entry_id:
            try:
                current = await _read_config_entry(hass, domain, entry_id)
            except Exception:  # noqa: BLE001 - an unreadable entry only means every call is judged
                _LOGGER.debug("Could not read %s %s", domain, entry_id, exc_info=True)
    return await authored_guardrails(hass, access_key, [(domain, config)], [(domain, current)])


def _own_guardrail(
    hass: HomeAssistant, access_key: AccessKeyRecord, domain: str, item_id: str,
) -> tuple[str | None, list[str]]:
    """(refusal, entities on Confirm) from the guardrail on the script, automation or scene itself."""
    return item_guardrail(hass, access_key, stored_item_entity(hass, domain, item_id))


async def _stored_entry(hass: HomeAssistant, domain: str, entry_id: Any, config: Any) -> Any:
    """The stored entry an edit replaces, or None when the ID is not a string or nothing is readable.

    Home Assistant already compiles its templates, so the template worker checks only new ones;
    nothing is read when ``config`` holds no template.
    """
    if not isinstance(entry_id, str) or not entry_id.strip() or not caller_template_strings(config):
        return None
    try:
        return await _read_config_entry(hass, domain, entry_id.strip())
    except Exception:  # noqa: BLE001 - an unreadable entry only means every template is checked
        _LOGGER.debug("Could not read %s %s", domain, entry_id, exc_info=True)
        return None


def _config_read_response(
    id_key: str, entry_id: str, config: Any, resource: str
) -> tuple[dict, str, str]:
    """Shared body for the config-read tools: config plus a content_hash usable as expected_hash."""
    return _tool_success(json.dumps({
        id_key: entry_id, "config": config, "content_hash": content_hash(config),
    }, indent=2, default=str)), "allowed", resource


# A package entry is read, never edited: writes reach only Home Assistant's editor files.
_PACKAGE_ENTRY_NOTE = (
    "This {domain} is defined in package '{package}' ({file}). Phoenix MCP edits only {domain}s in "
    "Home Assistant's editor file, so it cannot change this one; edit it in that file."
)


async def _package_read_response(
    hass: HomeAssistant, domain: str, id_key: str, entry_id: str, resource: str,
    admit: Callable[[Any], bool] = lambda _config: True,
) -> tuple[dict, str, str] | None:
    """The read answer for an entry defined in a package, marked not editable; None if there is none.

    ``admit`` lets a caller refuse the entry as it refuses an editor-file one. No content_hash is
    given, since no edit can use it.
    """
    entry = await hass.async_add_executor_job(
        yaml_includes.read_package_entry, hass.config.config_dir, domain, entry_id,
    )
    if entry is None or not admit(entry.config):
        return None
    return _tool_success(json.dumps({
        id_key: entry_id, "config": entry.config, "editable": False,
        "package": entry.package, "file": entry.file,
        "note": _PACKAGE_ENTRY_NOTE.format(domain=domain, package=entry.package, file=entry.file),
    }, indent=2, default=str)), "allowed", resource


async def _entry_cas_conflict(
    args: dict, hass: HomeAssistant, domain: str, entry_id: str, tool_name: str
) -> tuple[dict, str, str] | None:
    """CAS check for an automation/script/scene edit, against its stored config.

    Runs before gating and again in the executor, catching a stale edit and a change during
    approval. No expected_hash skips it.
    """
    expected = args.get("expected_hash")
    if not expected:
        return None
    current = await _read_config_entry(hass, domain, entry_id)
    return _cas_conflict(expected, current, tool_name)


async def _bind_delete_args(
    args: dict, hass: HomeAssistant, domain: str, entry_id: str
) -> tuple[dict, Any]:
    """Bind a delete request to the exact entry shown in its approval diff."""
    current = await _read_config_entry(hass, domain, entry_id)
    bound = dict(args)
    bound.pop(_DELETE_EXPECTED_HASH, None)
    if current is not None:
        bound[_DELETE_EXPECTED_HASH] = content_hash(current)
    return bound, current


async def _bind_edit_args(args: dict, hass: HomeAssistant, domain: str, entry_id: str) -> tuple[dict, Any]:
    """Bind an edit request to the exact entry shown as its approval diff's before side."""
    current = await _read_config_entry(hass, domain, entry_id) if entry_id else None
    return _bind_reviewed(args, current), current


def _review_checks(args: dict, tool_name: str) -> tuple[tuple[yaml_includes.HashCheck, ...], tuple[dict, str, str] | None]:
    """The hash checks an edit's write job compares, or the refusal of an approved edit left unbound.

    A caller's expected_hash and the hash its review bound are both compared with the entry the
    write job finds, the review first, so a change made while an approval waits is reported as such.
    """
    expected = args.get("expected_hash") or None
    checks: list[yaml_includes.HashCheck] = [(expected, yaml_includes.MSG_EXPECTED_HASH_STALE)]
    if APPROVAL_REVIEWED_HASH_KEY in args:
        reviewed = args[APPROVAL_REVIEWED_HASH_KEY]
        # A wrong-shaped binding can never match a hash, so it refuses.
        checks.insert(0, (reviewed if isinstance(reviewed, str) else "", yaml_includes.MSG_CHANGED_SINCE_REVIEW))
        return tuple(checks), None
    return tuple(checks), _reviewed_conflict(args, None, tool_name)


def _entry_op_error(op: yaml_includes.OpResult, tool_name: str) -> tuple[dict, str, str]:
    """Map a script or scene write refusal to the tool envelope."""
    outcome = "invalid_request" if op.error_kind in ("conflict", "io_error", "already_exists") else "denied"
    return _op_refusal(op), outcome, tool_name


def _delete_cas_conflict(
    args: dict, current: Any, tool_name: str
) -> tuple[dict, str, str] | None:
    """Reject unbound or stale delete approval replay."""
    expected = args.get(_DELETE_EXPECTED_HASH)
    if not isinstance(expected, str) or not expected:
        return (
            _tool_error(
                "This deletion was not bound to reviewed content. Re-read the "
                "configuration and request deletion again."
            ),
            "invalid_request",
            tool_name,
        )
    return _cas_conflict(expected, current, tool_name)


# Trigger fields that say when an automation runs; anything else (a webhook id is a
# credential) stays in get_automation.
_TRIGGER_SUMMARY_KEYS = ("at", "event", "offset", "hours", "minutes", "seconds", "entity_id",
                         "from", "to", "above", "below", "for", "event_type")
_AUTOMATION_QUERY_MATCHES = 3


def _automation_triggers(config: dict) -> list[dict]:
    """Each trigger's type and the fields that say when it fires."""
    raw = config.get("triggers", config.get("trigger")) or []
    summary = []
    for trigger in raw if isinstance(raw, list) else [raw]:
        if isinstance(trigger, dict):
            kind = trigger.get("trigger", trigger.get("platform"))
            summary.append({"trigger": kind, **{key: trigger[key] for key in _TRIGGER_SUMMARY_KEYS if key in trigger}})
    return summary


def _query_matches(config: Any, needle: str) -> list[dict]:
    """The first configuration values containing needle, with where they sit."""
    found: list[dict] = []

    def walk(node: Any, path: list) -> None:
        if len(found) >= _AUTOMATION_QUERY_MATCHES:
            return
        if isinstance(node, dict):
            for key, value in node.items():
                walk(value, [*path, key])
        elif isinstance(node, list):
            for index, value in enumerate(node):
                walk(value, [*path, index])
        elif needle in str(node).lower() or (path and needle in str(path[-1]).lower()):
            found.append({"path": path, "value": str(node)[:200]})

    walk(config, [])
    return found


async def _tool_list_automations(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list accessible automation.* entities with their editable id.

    With trigger or query it reads every configuration once, needing get_automation's capability. A
    blueprint automation is named rather than silently left out of a trigger search.
    """
    tool = "list_automations"
    if effective_cap(access_key, "cap_registry_read") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    raw_triggers, query = args.get("trigger"), args.get("query")
    if raw_triggers not in (None, "", []) and not isinstance(raw_triggers, str) and not (
            isinstance(raw_triggers, list) and all(isinstance(item, str) for item in raw_triggers)):
        return _tool_error("trigger must be a trigger type or a list of them."), "invalid_request", tool
    if query is not None and (not isinstance(query, str) or len(query) > 200):
        return _tool_error("query must be text of at most 200 characters."), "invalid_request", tool
    wanted = {item.strip().lower() for item in ([raw_triggers] if isinstance(raw_triggers, str) else raw_triggers or [])
              if item.strip()}
    needle = (query or "").strip().lower()
    searching = bool(wanted or needle)
    configs: dict[str, dict] = {}
    unreadable: list[str] = []
    if searching:
        if effective_cap(access_key, "cap_automation_write") == CAP_DENY:
            return _tool_error(
                "trigger and query read automation configurations, which this access key cannot do."
            ), "denied", tool
        found = await hass.async_add_executor_job(
            yaml_includes.read_all_entries, hass.config.config_dir, "automation")
        configs = {str(config.get("id")): config for config in found.entries
                   if isinstance(config, dict) and config.get("id") is not None}
        unreadable = list(found.unreadable)
    items: list[dict] = []
    blueprints: list[str] = []
    for e in filter_entities_for_access_key(hass.states.async_all(), access_key, hass):
        if not e["entity_id"].startswith("automation."):
            continue
        attrs = e.get("attributes", {})
        item = {
            "entity_id": e["entity_id"],
            "alias": attrs.get("friendly_name"),
            "automation_id": attrs.get("id"),
            "state": e.get("state"),
            # Which ran today, or not for a month, is then this one listing.
            "last_triggered": attrs.get("last_triggered"),
        }
        if searching:
            config = configs.get(str(attrs.get("id")))
            if config is None:
                continue
            if "use_blueprint" in config and wanted:
                blueprints.append(e["entity_id"])
                continue
            triggers = _automation_triggers(config)
            if wanted and not wanted & {str(trigger["trigger"]).lower() for trigger in triggers}:
                continue
            if needle and needle not in json.dumps(config, default=str).lower():
                continue
            item["triggers"] = triggers
            if needle:
                item["matches"] = _query_matches(config, needle)
        items.append(item)
    items.sort(key=lambda a: a["entity_id"])

    def build(count: int) -> dict:
        body: dict[str, Any] = {"count": count, "automations": items[:count]}
        if count < len(items):
            body["not_listed"] = [item["entity_id"] for item in items[count:]]
            body["warnings"] = ["The result is full: narrow trigger or query to list the rest."]
        if blueprints:
            body["blueprint_automations"] = blueprints
            body.setdefault("warnings", []).append(
                "blueprint_automations take their triggers from a blueprint; read them with get_automation.")
        if unreadable:
            body["not_searched"] = unreadable
        return body

    return _tool_success(json.dumps(longest_fitting(build, len(items)), default=str)), "allowed", tool


def _automation_not_found(
    hass: HomeAssistant, access_key: AccessKeyRecord, requested: str, automation_id: str
) -> str:
    """Why no stored configuration was found, said plainly for an automation the caller can see.

    A YAML automation without an id, or one defined inline in configuration.yaml, has no entry here. Only an entity
    this key can read is explained, so the text never confirms one it cannot.
    """
    if (requested.startswith("automation.") and hass.states.get(requested) is not None
            and resolve_read(requested, access_key, hass) in (Permission.READ, Permission.WRITE)):
        if automation_id == requested:
            return (f"{requested} is a YAML automation without an id:, so it has no stored configuration this "
                    "tool can read or edit. get_relationships still shows what it references; giving it an id: in "
                    "YAML makes it readable here.")
        return (f"{requested} has id '{automation_id}', but its configuration is not in the automation files or "
                "packages Phoenix reads (for example it is inline in configuration.yaml), so this tool cannot read "
                "or edit it.")
    return f"No automation found with id '{automation_id}'."


async def _tool_get_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read one automation's current stored config, with a content_hash."""
    requested = str(args.get("automation_id") or "").strip()
    args = _with_stored_id(hass, args, "automation")
    if effective_cap(access_key, "cap_automation_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "get_automation"
    automation_id = str(args.get("automation_id") or "").strip()
    if not automation_id:
        return _tool_error("automation_id is required."), "invalid_request", "get_automation"
    config = await _read_config_entry(hass, "automation", automation_id)
    if config is None:
        packaged = await _package_read_response(
            hass, "automation", "automation_id", automation_id, f"automation:{automation_id}")
        if packaged is not None:
            return packaged
        return (_tool_error(_automation_not_found(hass, access_key, requested, automation_id)), "not_found",
                f"automation:{automation_id}")
    return _config_read_response("automation_id", automation_id, config, f"automation:{automation_id}")


# The guidance an agent gets when its own config does not validate, one per
# authored domain. Agent-facing error text is deliberately English.
_AUTOMATION_INVALID_MESSAGE = validation_message("automation")
_SCRIPT_INVALID_MESSAGE = validation_message("script")


async def _config_validation_error(
    validator: Callable[[HomeAssistant, str, dict], Awaitable[Any]],
    hass: HomeAssistant,
    config_key: str,
    config: dict,
    *,
    tool_name: str,
    invalid_message: str,
) -> tuple[dict, str, str] | None:
    """Run an HA config validator; return an error triple, or None when the config validates.

    vol.Invalid, Core's ValidationErrors and HomeAssistantError are the caller's error, answered with bounded value-free
    guidance. Anything else is logged with a traceback and reported as internal.
    """
    # Calling HA drift or a Phoenix bug a validation failure would send the agent to rewrite a
    # config that was never the problem.
    domain = "automation" if "automation" in tool_name else "script"
    try:
        if await validator(hass, config_key, config) is None:
            return _tool_error(invalid_message), "invalid_request", tool_name
    except CONFIG_ERRORS as exc:
        # Names a trigger or condition key Core has not registered, with its closest matches.
        return _tool_error(await async_validation_message(hass, domain, config, exc)), "invalid_request", tool_name
    except HomeAssistantError:
        # Core raises this for a condition whose integration does not exist (a typo in its domain).
        return _tool_error(await async_validation_message(hass, domain, config)), "invalid_request", tool_name
    except Exception as exc:
        _LOGGER.error("%s config validation raised an unexpected error:\n%s", tool_name, "".join(format_tb(exc.__traceback__)))
        return _tool_error("Internal error validating this config."), "invalid_request", tool_name
    return None


def _automation_argument_error(args: dict, *, create: bool) -> str | None:
    """Reject malformed or conflicting identity inputs on every ingress."""
    findings = []
    aid = args.get("automation_id")
    if "automation_id" in args and (not isinstance(aid, str) or not aid.strip()):
        findings.append("automation_id must be a non-empty stored automation ID.")
    if not create and aid is None:
        findings.append("automation_id is required.")
    config = args.get("config")
    if error := authoring_input_error(args, "automation"):
        findings.append(error)
    if isinstance(config, dict) and "id" in config and (
        not isinstance(aid, str) or config["id"] != aid.strip()
    ):
        findings.append("config.id must match automation_id; omit config.id when creating a new automation.")
    expected = args.get("expected_hash")
    if "expected_hash" in args and (not isinstance(expected, str) or not expected):
        findings.append("expected_hash must be a non-empty content_hash from get_automation.")
    return " ".join(findings) if findings else None


def _op_refusal(op: yaml_includes.OpResult) -> dict:
    """Return a failed operation's tool error; yaml_includes reports every conflict before writing.
    """
    if op.error_kind == "conflict":
        return _tool_refused_before_write(op.error_text)
    return _tool_error(op.error_text)


def _automation_op_error(op: yaml_includes.OpResult, tool_name: str) -> tuple[dict, str, str]:
    """Map identity and storage refusals to the existing tool envelope."""
    outcome = "invalid_request" if op.error_kind in ("conflict", "io_error") else "denied"
    return _op_refusal(op), outcome, tool_name


def _admitted_after_review(op: yaml_includes.OpResult | None) -> bool:
    """Whether the authoring hook admits this change only after review; marks the call for review if so."""
    if op is None or op.error_kind != yaml_includes.HAND_WRITTEN_REVIEW:
        return False
    hand_written_review.set(True)
    return True


async def _editor_file_refusal(
    hass: HomeAssistant, domain: str, entry_id: str, tool_name: str, *, create: bool
) -> tuple[dict, str, str] | None:
    """Refuse, before any approval exists, a change Home Assistant's editor could not make.

    Only entries in the domain's editor file are written; anything defined in
    hand-written YAML stays the operator's, unless the edition's authoring hook admits it, at
    once or after review (hand_written_review, which sends the call to a person). The write
    itself checks again.
    """
    op = await hass.async_add_executor_job(_in_request_context(
        partial(yaml_includes.write_target_refusal, hass.config.config_dir, domain, entry_id, create=create)
    ))
    if _admitted_after_review(op):
        return None
    if op is None:
        return None
    outcome = "invalid_request" if op.error_kind == "io_error" else "denied"
    return _tool_error(op.error_text), outcome, tool_name


async def _automation_write_precheck(
    args: dict, hass: HomeAssistant, tool_name: str, *, require_id: bool, data: PhoenixData,
) -> tuple[dict, str, str] | None:
    """Pre-gate validation for automation writes; None means OK to proceed.

    Checks the config's new templates in the template worker, then automation_id presence and
    config schema, so a doomed request gets no pending approval. The executor re-validates at
    apply time.
    """
    stored = await _stored_entry(
        hass, "automation", args.get("automation_id"), args.get("config")) if require_id else None
    if refusal := await async_template_refusal(args.get("config"), hass, data, stored):
        return _tool_error(refusal), "invalid_request", tool_name
    error = _automation_argument_error(args, create=not require_id)
    if error:
        return _tool_error(error), "invalid_request", tool_name
    automation_id = (args.get("automation_id") or "").strip()
    config = args["config"]
    invalid = await _config_validation_error(
        _validate_automation_config, hass, automation_id or "phoenix_mcp_validate", config,
        tool_name=tool_name, invalid_message=_AUTOMATION_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid
    if automation_id:
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.automation_write, hass.config.config_dir, automation_id,
            config, not require_id, args.get("expected_hash"), True,
        )))
        if _admitted_after_review(op):
            return None
        if not op.ok:
            return _automation_op_error(op, tool_name)
        return None
    return await _editor_file_refusal(hass, "automation", "", tool_name, create=True)


async def _tool_create_automation(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: create a new UI automation by appending to automations.yaml."""
    if effective_cap(access_key, "cap_automation_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "create_automation"
    pre = await _automation_write_precheck(args, hass, "create_automation", require_id=False, data=data)
    if pre is not None:
        return pre
    actions = await _added_reviewed_actions(hass, "automation", None, args["config"])
    refusal, held = await _authored_guardrails(hass, access_key, "automation", None, args["config"], current=None)
    if refusal:
        return _tool_error(refusal), "denied", "create_automation"
    actions = sorted({*actions, *held})
    blocked = await _gate(
        "cap_automation_write", access_key, hass, data,
        tool_name="create_automation", args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_create_automation(args, access_key, hass), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_create_automation(args, access_key, hass, data)


@write_boundary
async def _execute_create_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    error = _automation_argument_error(args, create=True)
    if error:
        return _tool_error(error), "invalid_request", "create_automation"
    config = args.get("config")
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", "create_automation"
    if refusal := (await _authored_guardrails(hass, access_key, "automation", None, config, current=None))[0]:
        return _tool_error(refusal), "denied", "create_automation"

    # A restore of a deleted automation recreates it under its original id (passed
    # explicitly) so it returns in place and re-restoring is idempotent; a fresh
    # create mints a new id.
    automation_id = str(args.get("automation_id") or "").strip() or "phoenix_mcp_" + uuid.uuid4().hex[:16]
    config = {k: v for k, v in config.items() if k != "id"}
    config["id"] = automation_id

    # Validate config but write the original (not the validated result) to YAML.
    # HA's validator may return internal representations that don't round-trip
    # through YAML cleanly. HA's own automation UI follows the same pattern:
    # write the user's config and let automation.reload normalize it.
    invalid = await _config_validation_error(
        _validate_automation_config, hass, automation_id, config,
        tool_name="create_automation", invalid_message=_AUTOMATION_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid

    async def write(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.automation_write, hass.config.config_dir, automation_id,
            config, True, args.get("expected_hash"), False, not bool(args.get("automation_id")),
            abandoned=abandoned,
        )))
        if not op.ok:
            return _automation_op_error(op, "create_automation")
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type="automation", resource_id=automation_id,
            action="create", before=None, after=config, alias=config.get("alias"),
        )
        return None

    try:
        refused = await _locked_write(_get_automation_lock(hass), write)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("create_automation failed")
        return _tool_error("Failed to create automation. Check HA logs for details."), "invalid_request", "create_automation"
    if refused is not None:
        return refused
    return await _finish_entity_write(
        hass, access_key, domain="automation", storage_id=automation_id, config=config, tool_name="create_automation",
    )


async def _tool_edit_automation(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: replace the config of an existing UI automation."""
    args = _with_stored_id(hass, args, "automation")
    if effective_cap(access_key, "cap_automation_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "edit_automation"
    if missing := _missing_expected_hash(args, "edit_automation", "get_automation"):
        return missing
    pre = await _automation_write_precheck(args, hass, "edit_automation", require_id=True, data=data)
    if pre is not None:
        return pre
    args, current = await _bind_edit_args(args, hass, "automation", str(args.get("automation_id") or "").strip())
    actions = await _added_reviewed_actions(hass, "automation", None, args["config"], current=current)
    refusal, held = await _authored_guardrails(hass, access_key, "automation", None, args["config"], current=current)
    if refusal:
        return _tool_error(refusal), "denied", "edit_automation"
    refusal, own_held = _own_guardrail(hass, access_key, "automation", str(args.get("automation_id") or "").strip())
    if refusal:
        return _tool_error(refusal), "denied", "edit_automation"
    actions = sorted({*actions, *held, *own_held})
    blocked = await _gate(
        "cap_automation_write", access_key, hass, data,
        tool_name="edit_automation", args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(
            lambda: _build_diff_edit_automation(args, access_key, hass, reviewed=current), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_automation(args, access_key, hass, data)


@write_boundary
async def _execute_edit_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    error = _automation_argument_error(args, create=False)
    if error:
        return _tool_error(error), "invalid_request", "edit_automation"
    # The stored `id` key, not an entity_id.
    automation_id = args.get("automation_id", "").strip()
    if not automation_id:
        return _tool_error("automation_id is required."), "invalid_request", "edit_automation"

    config = args.get("config")
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", "edit_automation"
    if refusal := (await _authored_guardrails(hass, access_key, "automation", automation_id, config))[0] \
            or _own_guardrail(hass, access_key, "automation", automation_id)[0]:
        return _tool_error(refusal), "denied", "edit_automation"

    config = _edited_config(config, await _read_config_entry(hass, "automation", automation_id), "id", automation_id)
    checks, unbound = _review_checks(args, "edit_automation")
    if unbound is not None:
        return unbound

    invalid = await _config_validation_error(
        _validate_automation_config, hass, automation_id, config,
        tool_name="edit_automation", invalid_message=_AUTOMATION_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid

    async def write(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.automation_write, hass.config.config_dir, automation_id,
            config, False, args.get("expected_hash"), reviewed_hash=next(
                (value for value, message in checks if message == yaml_includes.MSG_CHANGED_SINCE_REVIEW), None),
            abandoned=abandoned,
        )))
        if not op.ok:
            return _automation_op_error(op, "edit_automation")
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type="automation", resource_id=automation_id,
            action="edit", before=op.before, after=config, alias=config.get("alias"),
        )
        return None

    try:
        refused = await _locked_write(_get_automation_lock(hass), write)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("edit_automation failed")
        return _tool_error("Failed to edit automation. Check HA logs for details."), "invalid_request", "edit_automation"
    if refused is not None:
        return refused
    return await _finish_entity_write(
        hass, access_key, domain="automation", storage_id=automation_id, config=config, tool_name="edit_automation",
    )


async def _tool_delete_automation(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: delete a UI automation."""
    requested = str_arg(args.get("automation_id")).strip()
    args = _with_stored_id(hass, args, "automation")
    if effective_cap(access_key, "cap_automation_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "delete_automation"
    automation_id = str_arg(args.get("automation_id")).strip()
    if not automation_id:
        return _tool_error("automation_id is required."), "invalid_request", "delete_automation"
    args, current = await _bind_delete_args(args, hass, "automation", automation_id)
    if current is None:
        return (_tool_error(_automation_not_found(hass, access_key, requested, automation_id)), "denied",
                "delete_automation")
    refused = await _editor_file_refusal(hass, "automation", automation_id, "delete_automation", create=False)
    if refused is not None:
        return refused
    refusal, own_held = _own_guardrail(hass, access_key, "automation", automation_id)
    if refusal:
        return _tool_error(refusal), "denied", "delete_automation"
    blocked = await _gate(
        "cap_automation_write", access_key, hass, data,
        tool_name="delete_automation", args=args, request_id=request_id,
        client_ip=client_ip, review=bool(own_held),
        diff=lambda: _build_diff_delete_automation(
            args, access_key, hass, reviewed=current
        ),
    )
    if blocked is not None:
        return blocked
    return await _execute_delete_automation(args, access_key, hass, data)


def _remove_registry_entry(hass: HomeAssistant, domain: str, item_id: str) -> None:
    """Drop a deleted automation's, script's or scene's registry entry, as HA's own delete does."""
    # A reload alone leaves it behind as a restored, unavailable entity.
    registry = er.async_get(hass)
    if entity_id := registry.async_get_entity_id(domain, "homeassistant" if domain == "scene" else domain, item_id):
        registry.async_remove(entity_id)


async def _finish_entity_delete(
    hass: HomeAssistant, access_key: AccessKeyRecord, *, domain: Literal["automation", "scene", "script"],
    item_id: str, tool_name: str,
) -> tuple[dict, str, str]:
    """Reload after a saved, versioned delete and report the reload separately.

    The entry has left its file and its version is recorded by this point, so a
    failed reload never reads as a failed delete.
    """
    check_request_authority()
    try:
        await hass.services.async_call(domain, "reload", blocking=True)
        check_request_authority()
        _remove_registry_entry(hass, domain, item_id)
    except AuthorityChangedError:
        raise
    except Exception as exc:
        check_request_authority()
        _LOGGER.error(
            "%s reload failed after the entry was removed: %s",
            tool_name, _strict_phoenix_log_text(format_exc(), access_key, hass),
        )
        return _tool_uncertain({
            "status": "partial", "deleted": True, f"{domain}_id": item_id, "verified": False,
            "retry_safe": False, "reload_status": "failed",
            "error": (
                _strict_phoenix_log_text(str(exc), access_key, hass)[:500]
                if isinstance(exc, HomeAssistantError)
                else "Internal reload error. Check HA logs for details."
            ),
            "message": (
                f"{domain.capitalize()} '{item_id}' was removed from its file and its version recorded, "
                "but reload failed. Inspect HA logs before retrying reload; do not repeat the delete."
            ),
        }), "invalid_request", tool_name
    return await _deletion_receipt(hass, domain, item_id, tool_name)


async def _locked_delete(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData, *,
    domain: Literal["automation", "scene", "script"], item_id: str, tool_name: str, label_key: str,
    in_scope: Callable[[Any], bool] | None = None, missing: str = "",
) -> tuple[dict, str, str] | None:
    """Remove one reviewed entry under its domain lock and record the version; None when removed.

    The entry must still hash to what the review bound, compared in the job that writes. in_scope
    refuses an entry the key may not change with the missing answer.
    """
    lock = {"automation": _get_automation_lock, "script": _get_script_lock, "scene": _get_scene_lock}[domain](hass)

    async def delete(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        current = await _read_config_entry(hass, domain, item_id)
        check_request_authority()
        stale = _delete_cas_conflict(args, current, tool_name)
        if stale is not None:
            return stale
        if in_scope is not None and not in_scope(current):
            return _tool_error(missing), "denied", tool_name
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.write_entry, hass.config.config_dir, domain, item_id, mode="delete",
            checks=((args[_DELETE_EXPECTED_HASH], yaml_includes.MSG_EXPECTED_HASH_STALE),), abandoned=abandoned,
        )))
        if not op.ok:
            return _entry_op_error(op, tool_name)
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type=domain, resource_id=item_id,
            action="delete", before=op.before, after=None,
            alias=op.before.get(label_key) if isinstance(op.before, dict) else None,
        )
        return None

    try:
        return await _locked_write(lock, delete)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("%s failed", tool_name)
        return _tool_error(f"Failed to delete {domain}. Check HA logs for details."), "invalid_request", tool_name


@write_boundary
async def _execute_delete_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    automation_id = args.get("automation_id", "").strip()
    if not automation_id:
        return _tool_error("automation_id is required."), "invalid_request", "delete_automation"
    if refusal := _own_guardrail(hass, access_key, "automation", automation_id)[0]:
        return _tool_error(refusal), "denied", "delete_automation"

    refused = await _locked_delete(args, access_key, hass, data, domain="automation", item_id=automation_id,
                                   tool_name="delete_automation", label_key="alias")
    if refused is not None:
        return refused
    return await _finish_entity_delete(
        hass, access_key, domain="automation", item_id=automation_id, tool_name="delete_automation",
    )


async def _tool_list_scripts(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list accessible script.* entities with their editable id."""
    if effective_cap(access_key, "cap_registry_read") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "list_scripts"
    items: list[dict] = []
    for e in filter_entities_for_access_key(hass.states.async_all(), access_key, hass):
        entity_id = e["entity_id"]
        if not entity_id.startswith("script."):
            continue
        entry = er.async_get(hass).async_get(entity_id)
        items.append({
            "entity_id": entity_id,
            "alias": e.get("attributes", {}).get("friendly_name"),
            "script_id": entry.unique_id if entry is not None and entry.platform == "script" else entity_id.split(".", 1)[1],
            "state": e.get("state"),
        })
    items.sort(key=lambda s: s["entity_id"])
    return _tool_success(json.dumps(fitted_list(items, "scripts"), default=str)), "allowed", "list_scripts"


async def _tool_get_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read one script's current stored config, with a content_hash."""
    args = _with_stored_id(hass, args, "script")
    if effective_cap(access_key, "cap_script_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "get_script"
    script_id = str(args.get("script_id") or "").strip()
    if not script_id:
        return _tool_error("script_id is required."), "invalid_request", "get_script"
    config = await _read_config_entry(hass, "script", script_id)
    if config is None:
        packaged = await _package_read_response(hass, "script", "script_id", script_id, f"script:{script_id}")
        if packaged is not None:
            return packaged
        return _tool_error(f"No script found with id '{script_id}'."), "not_found", f"script:{script_id}"
    return _config_read_response("script_id", script_id, config, f"script:{script_id}")


def _script_argument_error(args: dict) -> str | None:
    """Combine script identity and config errors without inventing IDs."""
    findings = []
    script_id = args.get("script_id")
    if not isinstance(script_id, str) or not script_id.strip():
        findings.append("script_id is required and must be a non-empty string.")
    elif not _SCRIPT_ID_RE.fullmatch(script_id.strip()):
        findings.append("script_id must contain only lowercase letters, digits, and underscores.")
    if error := authoring_input_error(args, "script"):
        findings.append(error)
    return " ".join(findings) if findings else None


async def _script_write_precheck(
    args: dict, hass: HomeAssistant, tool_name: str, data: PhoenixData,
) -> tuple[dict, str, str] | None:
    """Pre-gate validation for script writes; None means OK to proceed.

    Checks the config's new templates in the template worker, then script_id format and config
    schema, so a doomed request gets no pending approval. The executor re-validates at apply time.
    """
    stored = await _stored_entry(hass, "script", args.get("script_id"), args.get("config"))
    if refusal := await async_template_refusal(args.get("config"), hass, data, stored):
        return _tool_error(refusal), "invalid_request", tool_name
    if error := _script_argument_error(args):
        return _tool_error(error), "invalid_request", tool_name
    script_id = args["script_id"].strip()
    config = args["config"]
    invalid = await _config_validation_error(
        _validate_script_config, hass, script_id, config,
        tool_name=tool_name, invalid_message=_SCRIPT_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid
    return await _editor_file_refusal(hass, "script", script_id, tool_name, create=tool_name == "create_script")


async def _tool_create_script(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: create a new script in scripts.yaml."""
    if effective_cap(access_key, "cap_script_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "create_script"
    pre = await _script_write_precheck(args, hass, "create_script", data)
    if pre is not None:
        return pre
    actions = await _added_reviewed_actions(hass, "script", None, args["config"])
    refusal, held = await _authored_guardrails(hass, access_key, "script", None, args["config"], current=None)
    if refusal:
        return _tool_error(refusal), "denied", "create_script"
    actions = sorted({*actions, *held})
    blocked = await _gate(
        "cap_script_write", access_key, hass, data,
        tool_name="create_script", args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_create_script(args, access_key, hass), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_create_script(args, access_key, hass, data)


@write_boundary
async def _execute_create_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    if error := _script_argument_error(args):
        return _tool_error(error), "invalid_request", "create_script"
    script_id = args["script_id"].strip()
    config = args["config"]
    if refusal := (await _authored_guardrails(hass, access_key, "script", None, config, current=None))[0]:
        return _tool_error(refusal), "denied", "create_script"

    invalid = await _config_validation_error(
        _validate_script_config, hass, script_id, config,
        tool_name="create_script", invalid_message=_SCRIPT_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid

    async def write(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.write_entry, hass.config.config_dir, "script", script_id, mode="create", config=config,
            abandoned=abandoned,
        )))
        if not op.ok:
            return _entry_op_error(op, "create_script")
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type="script", resource_id=script_id,
            action="create", before=None, after=config, alias=config.get("alias"),
        )
        return None

    try:
        refused = await _locked_write(_get_script_lock(hass), write)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("create_script failed")
        return _tool_error("Failed to create script. Check HA logs for details."), "invalid_request", "create_script"
    if refused is not None:
        return refused
    return await _finish_entity_write(
        hass, access_key, domain="script", storage_id=script_id, config=config, tool_name="create_script",
    )


async def _tool_edit_script(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: replace the config of an existing script in scripts.yaml."""
    args = _with_stored_id(hass, args, "script")
    if effective_cap(access_key, "cap_script_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "edit_script"
    if missing := _missing_expected_hash(args, "edit_script", "get_script"):
        return missing
    pre = await _script_write_precheck(args, hass, "edit_script", data)
    if pre is not None:
        return pre
    stale = await _entry_cas_conflict(
        args, hass, "script", str(args.get("script_id") or "").strip(), "edit_script",
    )
    if stale is not None:
        return stale
    args, current = await _bind_edit_args(args, hass, "script", str(args.get("script_id") or "").strip())
    actions = await _added_reviewed_actions(hass, "script", None, args["config"], current=current)
    refusal, held = await _authored_guardrails(hass, access_key, "script", None, args["config"], current=current)
    if refusal:
        return _tool_error(refusal), "denied", "edit_script"
    refusal, own_held = _own_guardrail(hass, access_key, "script", str(args.get("script_id") or "").strip())
    if refusal:
        return _tool_error(refusal), "denied", "edit_script"
    actions = sorted({*actions, *held, *own_held})
    blocked = await _gate(
        "cap_script_write", access_key, hass, data,
        tool_name="edit_script", args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_edit_script(args, access_key, hass, reviewed=current), actions),
        review=bool(actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_script(args, access_key, hass, data)


@write_boundary
async def _execute_edit_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    if error := _script_argument_error(args):
        return _tool_error(error), "invalid_request", "edit_script"
    script_id = args["script_id"].strip()
    config = args["config"]
    if refusal := (await _authored_guardrails(hass, access_key, "script", script_id, config))[0] \
            or _own_guardrail(hass, access_key, "script", script_id)[0]:
        return _tool_error(refusal), "denied", "edit_script"
    config = _edited_config(config, await _read_config_entry(hass, "script", script_id), None, script_id)
    # Both hashes are compared in the job that writes, so a change made during the approval
    # window or by a concurrent writer is caught before the write lands.
    checks, unbound = _review_checks(args, "edit_script")
    if unbound is not None:
        return unbound

    invalid = await _config_validation_error(
        _validate_script_config, hass, script_id, config,
        tool_name="edit_script", invalid_message=_SCRIPT_INVALID_MESSAGE,
    )
    if invalid is not None:
        return invalid

    async def write(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.write_entry, hass.config.config_dir, "script", script_id,
            mode="edit", config=config, checks=checks, abandoned=abandoned,
        )))
        if not op.ok:
            return _entry_op_error(op, "edit_script")
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type="script", resource_id=script_id,
            action="edit", before=op.before, after=config, alias=config.get("alias"),
        )
        return None

    try:
        refused = await _locked_write(_get_script_lock(hass), write)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("edit_script failed")
        return _tool_error("Failed to edit script. Check HA logs for details."), "invalid_request", "edit_script"
    if refused is not None:
        return refused
    return await _finish_entity_write(
        hass, access_key, domain="script", storage_id=script_id, config=config, tool_name="edit_script",
    )


async def _tool_delete_script(
    args: dict,
    access_key: AccessKeyRecord,
    hass: HomeAssistant,
    data: PhoenixData,
    request_id: str = "",
    client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: delete a script from scripts.yaml."""
    args = _with_stored_id(hass, args, "script")
    if effective_cap(access_key, "cap_script_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "delete_script"
    script_id = str_arg(args.get("script_id")).strip()
    if not script_id:
        return _tool_error("script_id is required."), "invalid_request", "delete_script"
    if not _SCRIPT_ID_RE.match(script_id):
        return _tool_error("Invalid script ID format."), "invalid_request", "delete_script"
    args, current = await _bind_delete_args(args, hass, "script", script_id)
    if current is None:
        return _tool_error(f"No script found with id '{script_id}'."), "denied", "delete_script"
    refused = await _editor_file_refusal(hass, "script", script_id, "delete_script", create=False)
    if refused is not None:
        return refused
    refusal, own_held = _own_guardrail(hass, access_key, "script", script_id)
    if refusal:
        return _tool_error(refusal), "denied", "delete_script"
    blocked = await _gate(
        "cap_script_write", access_key, hass, data,
        tool_name="delete_script", args=args, request_id=request_id,
        client_ip=client_ip, review=bool(own_held),
        diff=lambda: _build_diff_delete_script(args, access_key, hass, reviewed=current),
    )
    if blocked is not None:
        return blocked
    return await _execute_delete_script(args, access_key, hass, data)


@write_boundary
async def _execute_delete_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    script_id = args.get("script_id", "").strip()
    if not script_id:
        return _tool_error("script_id is required."), "invalid_request", "delete_script"
    if refusal := _own_guardrail(hass, access_key, "script", script_id)[0]:
        return _tool_error(refusal), "denied", "delete_script"
    if not _SCRIPT_ID_RE.match(script_id):
        return _tool_error("Invalid script ID format."), "invalid_request", "delete_script"

    refused = await _locked_delete(args, access_key, hass, data, domain="script", item_id=script_id,
                                   tool_name="delete_script", label_key="alias")
    if refused is not None:
        return refused
    return await _finish_entity_delete(
        hass, access_key, domain="script", item_id=script_id, tool_name="delete_script",
    )


# HA-COUPLING POINT. hass.data[DATA_TRACE][key] is a TraceBuckets holding two
# separately size-limited dicts: `runs` (the automation actually fired) and
# `not_triggered` (a trigger evaluated a relevant change and did NOT fire), so
# the latter can never evict the former. Both accessors below also read the
# empty-dict default. Re-verify on HA upgrades.
#
# Not-triggered traces are deliberately INCLUDED: "why did it not run" is the
# usual reason to read traces at all, and each trace self-reports via a
# not_triggered field in as_short_dict(), so the caller can tell them apart.


_TRACE_ENTITY_ID_RE = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")


def _traces_for_automation(bucket: Any) -> list[Any]:
    """Every trace object stored for one automation; none for the empty-dict default."""
    all_traces = getattr(bucket, "all_traces", None)
    if callable(all_traces):
        return list(all_traces())
    return list(bucket.values())


def _trace_by_run_id(bucket: Any, run_id: str) -> Any | None:
    """One trace by run id. None when absent."""
    getter = getattr(bucket, "get", None)
    if callable(getter):  # the empty-dict default
        return getter(run_id)
    return bucket.runs.get(run_id) or bucket.not_triggered.get(run_id)


def _started(start: Any) -> float:
    """A run's start as a sort key: a live run holds a datetime, one restored after a restart holds text."""
    moment = start if isinstance(start, datetime) else parse_datetime(str(start or ""))
    return moment.timestamp() if moment is not None else 0.0


def _trace_summary(short: dict) -> dict:
    """Condense a trace short-dict to the fields that explain a run's outcome."""
    return {
        "run_id": short.get("run_id"),
        "state": short.get("state"),
        "script_execution": short.get("script_execution"),
        "last_step": short.get("last_step"),
        "error": short.get("error"),
        "timestamp": short.get("timestamp"),
    }


def _as_recorded(value: Any, depth: int = 0) -> Any:
    """A trace as Home Assistant recorded it, unscoped, for the administrator's Conversation Log alone."""
    if depth > TRACE_SCOPE_MAX_DEPTH:
        return "<redacted>"
    if isinstance(value, (State, Context)):
        value = value.as_dict()
    if isinstance(value, dict):
        return {key: _as_recorded(item, depth + 1) for key, item in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_as_recorded(item, depth + 1) for item in value]
    return value


def _scope_trace(value: Any, access_key: AccessKeyRecord, hass: HomeAssistant, depth: int = 0) -> Any:
    """Remove what a readable run recorded about entities this access key cannot read.

    A State-shaped value for an inaccessible entity is replaced whole; other inaccessible IDs are
    redacted, entries keyed by them dropped, and credential keys (a webhook ID too) keep no value.
    """


    # A trace holds live data: trigger variables carry whole State objects, results echo service
    # data, and errors and templates are free text. A State's attributes would still identify its
    # entity.
    def readable(entity_id: str) -> bool:
        return resolve(entity_id, access_key, hass) in (Permission.READ, Permission.WRITE)

    if depth > TRACE_SCOPE_MAX_DEPTH:
        return "<redacted>"
    if isinstance(value, State):
        value = scrub_sensitive_attributes(value, access_key, hass)
    elif isinstance(value, Context):
        value = value.as_dict()
    if isinstance(value, dict):
        entity_id = value.get("entity_id")
        if (isinstance(entity_id, str) and ("state" in value or "attributes" in value)
                and not readable(entity_id)):
            return "<redacted>"
        scoped: dict = {}
        for key, item in value.items():
            if isinstance(key, str) and _TRACE_ENTITY_ID_RE.fullmatch(key) and not readable(key):
                continue
            scoped[key] = "<redacted>" if is_credential_key(key) else _scope_trace(item, access_key, hass, depth + 1)
        return scoped
    if isinstance(value, (list, tuple, set, frozenset)):
        return [_scope_trace(item, access_key, hass, depth + 1) for item in value]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    text = value if isinstance(value, str) else str(value)
    if _TRACE_ENTITY_ID_RE.fullmatch(text):
        return text if readable(text) else "<redacted>"
    return redact_inaccessible_entity_ids_in_text(text, access_key, hass)


# Where a trace step path starts in the stored configuration, by the key's both spellings.
_TRACE_ROOTS = {"trigger": ("triggers", "trigger"), "condition": ("conditions", "condition"),
                "action": ("actions", "action"), "sequence": ("sequence",)}


def _trace_step_node(config: Any, path: str) -> Any:
    """The configuration a step path evaluated, or None when its root is unmapped.

    A path that goes below what the configuration spells out (condition/0/entity_id/0 over a
    single entity_id) maps to the deepest mapping or list it reached, which holds that part.
    """
    segments = path.split("/")
    if not isinstance(config, dict):
        return None
    node = next((config[key] for key in _TRACE_ROOTS.get(segments[0], ()) if key in config), None)
    reached = node
    for segment in segments[1:]:
        if node is None:
            return reached
        if isinstance(node, (dict, list)):
            reached = node
        if segment.isdecimal():
            index = int(segment)
            if isinstance(node, list):
                node = node[index] if index < len(node) else None
            elif not (isinstance(node, dict) and index == 0):
                return reached
        elif isinstance(node, dict):
            other = segment[:-1] if segment.endswith("s") else f"{segment}s"
            node = node.get(segment, node.get(other))
        else:
            return reached
    return node if node is not None else reached


# Variables Home Assistant gives every automation or script run, besides the ones it defines.
_TRACE_RUN_VARIABLES = frozenset({"trigger", "this", "context", "repeat", "wait"})


def _names_hidden_entity(
    node: Any, access_key: AccessKeyRecord, hass: HomeAssistant, depth: int = 0,
    data_names: frozenset[str] = _TRACE_RUN_VARIABLES,
) -> bool:
    """Whether configuration reaches an entity this key cannot read, or may.

    An entity ID in any case, a registry ID, a device ID with such an entity, an ID in text, and
    a template whose entities cannot be proven literal (``template_entities`` over ``data_names``)
    all count, so a step whose configuration computes its entity keeps no result.
    """
    if depth > TRACE_SCOPE_MAX_DEPTH:
        return True
    if isinstance(node, dict):
        return any(_names_hidden_entity(key, access_key, hass, depth + 1, data_names)
                   or _names_hidden_entity(item, access_key, hass, depth + 1, data_names)
                   for key, item in node.items())
    if isinstance(node, (list, tuple)):
        return any(_names_hidden_entity(item, access_key, hass, depth + 1, data_names) for item in node)
    if not isinstance(node, str):
        return False

    def readable(entity_id: str) -> bool:
        return resolve(entity_id, access_key, hass) in (Permission.READ, Permission.WRITE)

    if is_template(node):
        try:
            if not all(readable(entity_id) for entity_id in template_entities(node, data_names)):
                return True
        except HelperScopeError:
            return True
    text = node.strip().lower()
    if (entry := er.async_get(hass).async_get(text)) is not None:
        return not readable(entry.entity_id)
    if (device := dr.async_get(hass).async_get(node.strip())) is not None:
        return not all(readable(item.entity_id) for item in er.async_entries_for_device(
            er.async_get(hass), device.id, include_disabled_entities=True))
    return redact_inaccessible_entity_ids_in_text(
        text, access_key, hass, domains=instance_entity_domains(hass), keep=service_not_entity(hass)) != text


# Configuration keys that hold a mapping of variables (automation, trigger and step `variables`).
_TRACE_VARIABLE_BLOCKS = ("variables", "trigger_variables")
# A name as a template reads it: not an attribute (trigger.alarm) and not inside a word.
_TRACE_WORD_RE = re.compile(r"(?<![\w.])[A-Za-z_]\w*")


def _variable_definitions(node: Any, depth: int = 0) -> Iterator[tuple[str, Any]]:
    """Every variable a configuration defines, with what it is computed from.

    A `variables` mapping, a response variable (from its call) and `wait` (from its wait step).
    """
    if depth > TRACE_SCOPE_MAX_DEPTH:
        return
    if isinstance(node, dict):
        for block in _TRACE_VARIABLE_BLOCKS:
            if isinstance(node.get(block), dict):
                yield from ((name, value) for name, value in node[block].items() if isinstance(name, str))
        if isinstance(node.get("response_variable"), str):
            yield node["response_variable"], node
        if "wait_template" in node or "wait_for_trigger" in node:
            yield "wait", node
        for item in node.values():
            yield from _variable_definitions(item, depth + 1)
    elif isinstance(node, (list, tuple)):
        for item in node:
            yield from _variable_definitions(item, depth + 1)


def _uses_variable(node: Any, names: set[str], depth: int = 0) -> bool:
    """Whether any text in a configuration node names one of these variables as a word."""
    if not names or depth > TRACE_SCOPE_MAX_DEPTH:
        return bool(names)
    if isinstance(node, dict):
        return any(_uses_variable(key, names, depth + 1) or _uses_variable(item, names, depth + 1)
                   for key, item in node.items())
    if isinstance(node, (list, tuple)):
        return any(_uses_variable(item, names, depth + 1) for item in node)
    return isinstance(node, str) and any(word in names for word in _TRACE_WORD_RE.findall(node))


def _hidden_variables(
    config: Any, access_key: AccessKeyRecord, hass: HomeAssistant, data_names: frozenset[str],
) -> set[str]:
    """Variables computed from an entity this key cannot read, directly or through another variable.

    ``trigger`` is one when a trigger watches such an entity, since it carries that entity's states.
    """
    definitions = [(name, value, _names_hidden_entity(value, access_key, hass, data_names=data_names))
                   for name, value in _variable_definitions(config)]
    hidden = {name for name, _value, names_hidden in definitions if names_hidden}
    roots = config if isinstance(config, list) else [config]
    if any(isinstance(root, dict) and _names_hidden_entity(
            [root.get("triggers"), root.get("trigger")], access_key, hass, data_names=data_names) for root in roots):
        hidden.add("trigger")
    grown = True
    while grown:
        grown = False
        for name, value, _names_hidden in definitions:
            if name not in hidden and _uses_variable(value, hidden):
                hidden.add(name)
                grown = True
    return hidden


def _step_carries(step: Any, variables: set[str]) -> bool:
    """Whether a trace step changed one of these variables (an automation's own run in trigger/0)."""
    changed = step.get("changed_variables") if isinstance(step, dict) else None
    return isinstance(changed, dict) and any(name in variables for name in changed)


def _scoped_run_detail(detail: dict, domain: str, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """A run's detail without what the key may not learn from it; _scope_trace still follows.

    A step's result and changed variables go when the configuration it evaluated names an entity
    the key cannot read or a variable computed from one, when the step sets such a variable, or
    when that configuration cannot be located and any of it does. The stored configuration,
    blueprint inputs and the variables and step results of a webhook-triggered run need the
    authoring capability, since any of those may be computed from the request.
    """
    nested = detail.get("extended_dict")
    extended: dict = nested if isinstance(nested, dict) else detail
    webhook_run = _webhook_triggered(extended)
    config, inputs = extended.get("config"), extended.get("blueprint_inputs")
    data_names = _TRACE_RUN_VARIABLES | {name for name, _value in _variable_definitions([config, inputs])}
    tainted = _hidden_variables([config, inputs], access_key, hass, data_names)
    whole_hidden: bool | None = None
    trace: dict[str, Any] = {}
    for path, steps in (extended.get("trace") or {}).items():
        node = _trace_step_node(config, str(path))
        if node is None:
            if whole_hidden is None:
                whole_hidden = _names_hidden_entity(
                    [config, inputs], access_key, hass, data_names=data_names) or bool(tainted)
            hidden = whole_hidden
        else:
            hidden = (_names_hidden_entity(node, access_key, hass, data_names=data_names)
                      or _uses_variable(node, tainted))
        trace[path] = [
            {**step, **{key: "<redacted>" for key in ("result", "changed_variables") if key in step}}
            if (hidden or _step_carries(step, tainted)) and isinstance(step, dict) else step
            for step in (steps if isinstance(steps, list) else [])
        ]
    scoped = {**extended, "trace": trace}
    capability = "cap_automation_write" if domain == "automation" else "cap_script_write"
    if effective_cap(access_key, capability) == CAP_DENY:
        scoped.pop("config", None)
        scoped.pop("blueprint_inputs", None)
        if webhook_run:
            for path, steps in trace.items():
                trace[path] = [
                    {key: item for key, item in step.items() if key not in ("changed_variables", "result")}
                    if isinstance(step, dict) else step
                    for step in steps
                ]
        scoped["withheld"] = [
            f"The configuration, and the variables and step results of a webhook-triggered run, need {capability}."]
    return {**detail, "extended_dict": scoped} if extended is not detail else scoped


def _webhook_triggered(extended: dict) -> bool:
    """Whether a run was started by a webhook trigger, by its trigger step or its description."""
    if extended.get("trigger") == "webhook":
        return True
    traces = extended.get("trace")
    for steps in (traces.values() if isinstance(traces, dict) else ()):
        for step in (steps if isinstance(steps, list) else ()):
            variables = step.get("changed_variables") if isinstance(step, dict) else None
            trigger = variables.get("trigger") if isinstance(variables, dict) else None
            if isinstance(trigger, dict) and trigger.get("platform") == "webhook":
                return True
    return False


def _resolve_trace_target(raw: str, hass: HomeAssistant) -> tuple[str | None, str | None]:
    """Map an automation/script entity id, or an automation id, to (entity_id, trace key)."""
    registry = er.async_get(hass)
    if raw.startswith(("automation.", "script.")):
        entry = registry.async_get(raw)
        if entry is None or entry.unique_id is None:
            return None, None
        return entry.entity_id, f"{entry.domain}.{entry.unique_id}"
    for e in registry.entities.values():
        if e.domain == "automation" and e.unique_id == raw:
            return e.entity_id, f"automation.{raw}"
    return None, None


def _empty_trace_diagnosis(hass: HomeAssistant, entity_id: str) -> str:
    """Explain an empty trace list from facts the access key may already read."""
    state = hass.states.get(entity_id)
    if entity_id.startswith("automation.") and state is not None and state.state == "off":
        return "The automation is disabled, so it has not run since it was turned off."
    if state is not None and state.attributes.get("last_triggered") is None:
        kind = "automation" if entity_id.startswith("automation.") else "script"
        return f"The {kind} has never run. Wait for it to run, or run it once, to record a trace."
    return ("It has run before, but no trace of those runs is retained. Home Assistant keeps only "
            "the most recent runs, as many as the stored_traces trace option allows (default 5).")


def _run_error(short: dict, trace: Any) -> str | None:
    """The error a run recorded, as Home Assistant's trace view shows it.

    An exception is on the run itself; a stop with an error or an unevaluable check aborts with it
    on the last step. A false condition ends the same way without one.
    """
    if short.get("error") is not None:
        return str(short["error"])
    extended = getattr(trace, "as_extended_dict", None)
    if short.get("script_execution") != "aborted" or not callable(extended):
        return None
    detail = extended()
    steps = (detail.get("trace") or {}).get(detail.get("last_step")) or []
    error = steps[-1].get("error") if steps and isinstance(steps[-1], dict) else None
    return None if error is None else str(error)


# How many scripts deep a failed run is followed: each script it stopped in may have stopped in another.
_FAILED_IN_MAX_DEPTH = 10


def failed_in(hass: HomeAssistant, entity_id: str, run_id: str, shown: Callable[[str], bool]) -> str | None:
    """The script a failed run stopped in, followed to the innermost one, or None when it failed by itself.

    Home Assistant links the step that called a script to that script's own run. A link counts only on the
    step the run stopped at, and only to a run that recorded an error itself. The walk ends before a
    script ``shown`` refuses, so a hidden one is never named.
    """
    stored, registry = _loaded_traces(hass) or {}, er.async_get(hass)
    _entity, key = _resolve_trace_target(entity_id, hass)
    found, seen = None, {key}
    for _ in range(_FAILED_IN_MAX_DEPTH):
        trace = _trace_by_run_id(stored.get(key, {}), run_id)
        extended = getattr(trace, "as_extended_dict", None)
        detail = extended() if callable(extended) else {}
        steps = (detail.get("trace") or {}).get(detail.get("last_step")) or []
        child = steps[-1].get("child_id") if steps and isinstance(steps[-1], dict) else None
        if not isinstance(child, dict) or child.get("domain") != "script":
            break
        item_id, run_id = str(child.get("item_id")), str(child.get("run_id"))
        key = f"script.{item_id}"
        child_run = _trace_by_run_id(stored.get(key, {}), run_id)
        script = registry.async_get_entity_id("script", "script", item_id)
        if (key in seen or child_run is None or script is None or not shown(script)
                or _run_error(child_run.as_short_dict(), child_run) is None):
            break
        seen.add(key)
        found = script
    return found


def _trace_run(short: dict, error: str | None) -> dict:
    """One run in the overview: when it started, how it ended, and its error."""
    run = {
        "run_id": short.get("run_id"),
        "start": (short.get("timestamp") or {}).get("start"),
        "execution": short.get("script_execution"),
        "last_step": short.get("last_step"),
    }
    if error is not None:
        run["error"] = error
    return run


async def _restore_saved_traces(hass: HomeAssistant) -> None:
    """Load the traces Home Assistant saved before its last restart; idempotent.

    The trace component restores them only when traces are first listed through its own API.
    """
    if "trace" not in hass.config.components:
        return
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.trace.const import DATA_TRACE_STORE

    if DATA_TRACE_STORE in hass.data:
        # Local: optional component, imported only when this path runs.
        from homeassistant.components.trace.util import async_restore_traces

        await async_restore_traces(hass)


def _loaded_traces(hass: HomeAssistant) -> Any:
    """The trace component's retained runs by trace key, or None when it is not loaded."""
    if "trace" not in hass.config.components:
        return None
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.trace.const import DATA_TRACE

    return hass.data.get(DATA_TRACE)


def _trace_overview(access_key: AccessKeyRecord, hass: HomeAssistant) -> tuple[dict, str, str]:
    """Every readable automation and script with retained runs, in one call.

    Each row counts retained runs by ending and lists erroring ones; rows with errors come first.
    Not-triggered evaluations count apart. Runs past one result's limit are named in not_listed.
    """
    stored = _loaded_traces(hass)
    owners = {
        (entry.domain, entry.unique_id): entry.entity_id
        for entry in er.async_get(hass).entities.values()
        if entry.domain in ("automation", "script") and entry.unique_id is not None
    }
    rows: list[dict[str, Any]] = []
    for trace_key, bucket in (stored or {}).items():
        domain, _, item_id = str(trace_key).partition(".")
        entity_id = owners.get((domain, item_id))
        if entity_id is None or resolve(entity_id, access_key, hass) not in (Permission.READ, Permission.WRITE):
            continue
        traces = [(trace.as_short_dict(), trace) for trace in _traces_for_automation(bucket)]
        runs = sorted(((short, _run_error(short, trace)) for short, trace in traces if not short.get("not_triggered")),
                      key=lambda run: _started((run[0].get("timestamp") or {}).get("start")), reverse=True)
        skipped = len(traces) - len(runs)
        if not runs and not skipped:
            continue
        outcomes: dict[str, int] = {}
        for short, _error in runs:
            outcome = str(short.get("script_execution") or short.get("state") or "unknown")
            outcomes[outcome] = outcomes.get(outcome, 0) + 1
        row: dict[str, Any] = {"entity_id": entity_id, "runs": len(runs), "outcomes": outcomes}
        if runs:
            row["last"] = _trace_run(*runs[0])
        if errors := [_trace_run(short, error) for short, error in runs if error is not None]:
            row["errors"] = errors
        # The newest run that finished without an error: an error before it is one the item got over. From
        # 2027.1 Home Assistant keeps the last runs of each ending apart, so old errors outlive good runs.
        if (ok := next((short for short, error in runs if error is None and short.get("script_execution") == "finished"),
                       None)) is not None:
            row["last_ok"] = (ok.get("timestamp") or {}).get("start")
        if skipped:
            row["not_triggered"] = skipped
        rows.append(_scope_trace(row, access_key, hass))
    rows.sort(key=lambda row: _started((row.get("last") or {}).get("start")), reverse=True)
    rows.sort(key=lambda row: "errors" not in row)

    def build(count: int) -> dict:
        body: dict[str, Any] = {"count": count, "with_errors": sum("errors" in row for row in rows[:count]),
                                "items": rows[:count]}
        if count < len(rows):
            body["not_listed"] = [row["entity_id"] for row in rows[count:]]
            body["warnings"] = ["The result is full: read the not_listed ones by automation_id."]
        if stored is None:
            body["warnings"] = [*body.get("warnings", []),
                                "The trace component is not loaded; trace history is unavailable."]
        return body

    return _tool_success(json.dumps(longest_fitting(build, len(rows)), default=str)), "allowed", "get_automation_traces"


async def _tool_get_automation_traces(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: execution traces for an accessible automation or script, or an overview of all."""
    if effective_cap(access_key, "cap_traces") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_automation_traces"

    raw = str(args.get("automation_id") or args.get("entity_id") or "").strip()
    if not raw and args.get("run_id"):
        return _tool_error("run_id needs automation_id."), "invalid_request", "get_automation_traces"
    await _restore_saved_traces(hass)
    if not raw:
        return _trace_overview(access_key, hass)

    entity_id, trace_key = _resolve_trace_target(raw, hass)
    # Scope: nonexistent and inaccessible look identical (no oracle).
    if entity_id is None or trace_key is None or resolve(entity_id, access_key, hass) not in (Permission.READ, Permission.WRITE):
        return _tool_error("Automation or script not found."), "not_found", raw

    # A trace component that is not loaded would otherwise look like an automation that
    # never ran; it is reported as a warning.
    stored = _loaded_traces(hass)
    trace_loaded = stored is not None
    runs: Any = (stored or {}).get(trace_key, {})
    summary = bool(args.get("summary"))
    run_id = args.get("run_id")

    if run_id:
        trace = _trace_by_run_id(runs, run_id)
        if trace is None:
            return _tool_error("Trace run not found."), "not_found", raw
        run_body = (_trace_summary(trace.as_short_dict()) if summary
                    else _scoped_run_detail(trace.as_dict(), trace_key.split(".", 1)[0], access_key, hass))
        if operator_copy_wanted():
            seen = _trace_summary(trace.as_short_dict()) if summary else trace.as_dict()
            offer_operator_copy(_tool_success(json.dumps(_as_recorded(seen), default=str)))
        return _tool_success(json.dumps(_scope_trace(run_body, access_key, hass), default=str)), "allowed", entity_id

    items = sorted(
        (t.as_short_dict() for t in _traces_for_automation(runs)),
        key=lambda d: _started((d.get("timestamp") or {}).get("start")),
        reverse=True,
    )
    if summary:
        items = [_trace_summary(d) for d in items]
    domain, item_id = trace_key.split(".", 1)
    body: dict[str, Any] = {
        "domain": domain, f"{domain}_id": item_id, "entity_id": entity_id,
        "count": len(items), "traces": items,
    }
    if not trace_loaded:
        body["warnings"] = ["The trace component is not loaded; trace history is unavailable."]
    elif not items:
        body["diagnosis"] = _empty_trace_diagnosis(hass, entity_id)
    if operator_copy_wanted():
        offer_operator_copy(_tool_success(json.dumps(_as_recorded(body), default=str)))
    return _tool_success(json.dumps(_scope_trace(body, access_key, hass), default=str)), "allowed", entity_id


# ---------------------------------------------------------------------------
# Scene CRUD (cap_scene_write) - mirrors the automation/script YAML pattern
# ---------------------------------------------------------------------------


def _scene_member_entities(config: Any) -> list[str]:
    ents = config.get("entities") if isinstance(config, dict) else None
    return list(ents.keys()) if isinstance(ents, dict) else []


def _unwritable_scene_members(config: Any, access_key: AccessKeyRecord, hass: HomeAssistant) -> list[str]:
    """Scene member entities the access key cannot WRITE (the scene will actuate them).

    A group counts when it reaches a member RED for this key, or none can be read.
    """
    return sorted(
        e for e in _scene_member_entities(config)
        if resolve(e, access_key, hass) != Permission.WRITE or group_member_denied(e, access_key, hass)
    )


def _unowned_scene_members(config: Any, access_key: AccessKeyRecord, hass: HomeAssistant) -> list[str]:
    """Members of a STORED scene that stop this key owning it: unwritable ones, ghosts left out.

    A member that exists nowhere can be neither actuated nor revealed, and it is what an edit
    removing a broken reference takes out. A new configuration is still held to
    _unwritable_scene_members, so a ghost is never written back.
    """
    return [entity_id for entity_id in _unwritable_scene_members(config, access_key, hass)
            if resolve(entity_id, access_key, hass) != Permission.NOT_FOUND]


def _may_change_scene(current: Any, access_key: AccessKeyRecord, hass: HomeAssistant) -> bool:
    """Whether a write may change this stored scene; the owner is told of a member only a guardrail holds."""
    if current is None:
        return False
    unowned = _unowned_scene_members(current, access_key, hass)
    report_refused_entities(hass, access_key, unowned)
    return not unowned


def _scene_physical_members(config: Any, hass: HomeAssistant) -> list[str]:
    """Scene members the physical gate covers, looking through groups: activation will actuate them."""
    return sorted(
        member for member in _scene_member_entities(config)
        if physical_gate_reached("scene", "turn_on", [member, *(group_member_ids(member, hass) or ())], hass)
    )


def _scene_gate_capability(config: Any, access_key: AccessKeyRecord, hass: HomeAssistant) -> str:
    """Return the capability deciding this scene write; a scene that actuates hardware needs both."""
    physical = "cap_physical_control" if _scene_physical_members(config, hass) else None
    return strictest_capability(access_key, "cap_scene_write", physical) or "cap_scene_write"


def _valid_scene_config(config: Any) -> bool:
    return (
        isinstance(config, dict)
        and isinstance(config.get("name"), str) and config["name"].strip() != ""
        and isinstance(config.get("entities"), dict) and len(config["entities"]) > 0
    )


def _scene_schema_error(config: dict) -> str | None:
    """Home Assistant's own verdict on a scene entry, or None when it would load it.

    Reload drops an entry this schema refuses, so it is checked before approval and before writing.
    The stored id is Phoenix's to set, so a caller's value is not judged.
    """
    entry = {key: value for key, value in config.items() if key != "id"}
    try:
        _SCENE_PLATFORM_SCHEMA({"platform": "homeassistant", "states": [entry]})
    except vol.Invalid as exc:
        # The first two path parts are the platform wrapper built here.
        return validation_message("scene", exc, path_offset=2)
    return None


async def _tool_list_scenes(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list accessible scene.* entities with their editable scene id.

    entity_id keeps scenes including any of those entities. Only readable members are matched or
    listed, so a hidden member answers like an entity no scene uses.
    """
    if effective_cap(access_key, "cap_registry_read") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "list_scenes"
    wanted = {item.strip() for item in str_list_arg(args.get("entity_id")) if item.strip()}
    scenes: list[dict] = []
    for e in filter_entities_for_access_key(hass.states.async_all(), access_key, hass):
        if not e["entity_id"].startswith("scene."):
            continue
        attrs = e.get("attributes", {})
        row = {
            "entity_id": e["entity_id"],
            "name": attrs.get("friendly_name"),
            "scene_id": attrs.get("id"),
        }
        if wanted:
            members = [member for member in attrs.get("entity_id") or () if isinstance(member, str)
                       and resolve_read(member, access_key, hass) in (Permission.READ, Permission.WRITE)]
            if not wanted & set(members):
                continue
            row["members"] = members
        scenes.append(row)
    scenes.sort(key=lambda s: s["entity_id"])
    return _tool_success(json.dumps(fitted_list(scenes, "scenes"), default=str)), "allowed", "list_scenes"


async def _tool_get_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read one scene's current stored config, with a content_hash.

    A scene controlling entities this key cannot write is refused with the missing-scene message, so
    the scene id is not an existence oracle.
    """
    if effective_cap(access_key, "cap_scene_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "get_scene"
    scene_id = str(args.get("scene_id") or "").strip()
    if not scene_id:
        return _tool_error("scene_id is required."), "invalid_request", "get_scene"
    config = await _read_config_entry(hass, "scene", scene_id)
    if config is None:
        packaged = await _package_read_response(
            hass, "scene", "scene_id", scene_id, f"scene:{scene_id}",
            admit=lambda found: not _unowned_scene_members(found, access_key, hass))
        if packaged is not None:
            return packaged
    if config is None or _unowned_scene_members(config, access_key, hass):
        return _tool_error(
            f"No scene found with id '{scene_id}', or it controls entities outside your write scope."
        ), "denied", f"scene:{scene_id}"
    return _config_read_response("scene_id", scene_id, config, f"scene:{scene_id}")


async def _scene_write(
    config: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData, *, tool_name: str, scene_id: str,
    replace: bool, checks: tuple[yaml_includes.HashCheck, ...] = (),
) -> tuple[dict, str, str]:
    """Shared create/edit body: validate, scope-check members, write scenes.yaml, reload.

    An edit scope-checks the scene's current members and writes only while the scene still
    hashes to what was checked and to every hash in checks.
    """
    if not _valid_scene_config(config):
        return _tool_error("config must include a non-empty 'name' and a non-empty 'entities' map."), "invalid_request", tool_name
    if yaml_includes.contains_tag_strings(config):
        return _tool_error(yaml_includes.TAG_STRING_REFUSAL), "invalid_request", tool_name
    if (invalid := _scene_schema_error(config)) is not None:
        return _tool_error(invalid), "invalid_request", tool_name
    if effective_cap(access_key, _scene_gate_capability(config, access_key, hass)) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    bad = _unwritable_scene_members(config, access_key, hass)
    if bad:
        report_refused_entities(hass, access_key, bad)
        return _tool_error("Scene references entities this access key cannot write: " + ", ".join(bad)), "denied", tool_name

    config = {k: v for k, v in config.items() if k != "id"}
    config["id"] = scene_id
    if replace:
        config = _edited_config(config, await _read_config_entry(hass, "scene", scene_id), "id", scene_id)

    async def write(abandoned: threading.Event) -> tuple[dict, str, str] | None:
        check_request_authority()
        write_checks = checks
        if replace:
            # The key must already own the scene it replaces: every CURRENT member writable. A
            # missing scene and an out-of-scope one answer alike, so the id is no existence oracle.
            current = await _read_config_entry(hass, "scene", scene_id)
            if not _may_change_scene(current, access_key, hass):
                return _tool_error(f"No scene found with id '{scene_id}', or it controls entities outside your write scope."), "denied", tool_name
            write_checks = (*checks, (content_hash(current), yaml_includes.MSG_CHANGED_WHILE_WRITING))
        op = await hass.async_add_executor_job(_in_request_context(partial(
            yaml_includes.write_entry, hass.config.config_dir, "scene", scene_id,
            mode="edit" if replace else "create", config=config, checks=write_checks, abandoned=abandoned,
        )))
        if not op.ok:
            return _entry_op_error(op, tool_name)
        _raise_if_abandoned(abandoned)
        await _record_version(
            data, access_key, resource_type="scene", resource_id=scene_id,
            action="edit" if replace else "create",
            before=op.before if replace else None, after=config, alias=config.get("name"),
        )
        return None

    try:
        refused = await _locked_write(_get_scene_lock(hass), write)
    except AuthorityChangedError:
        raise
    except Exception:
        _LOGGER.exception("%s failed", tool_name)
        return _tool_error(f"Failed to {tool_name.replace('_', ' ')}. Check HA logs for details."), "invalid_request", tool_name
    if refused is not None:
        return refused
    return await _finish_entity_write(
        hass, access_key, domain="scene", storage_id=scene_id, config=config, tool_name=tool_name,
    )


def _scene_write_precheck(args: dict, tool_name: str, *, require_id: bool) -> tuple[dict, str, str] | None:
    """Pre-gate validation for scene writes; None means OK to proceed.

    Checks scene_id presence and config shape, so a doomed request gets no pending approval. The
    executor re-validates at apply time.
    """
    if require_id and not str(args.get("scene_id") or "").strip():
        return _tool_error("scene_id is required."), "invalid_request", tool_name
    config = args.get("config")
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", tool_name
    if not _valid_scene_config(config):
        return _tool_error("config must include a non-empty 'name' and a non-empty 'entities' map."), "invalid_request", tool_name
    if yaml_includes.contains_tag_strings(config):
        return _tool_error(yaml_includes.TAG_STRING_REFUSAL), "invalid_request", tool_name
    if (invalid := _scene_schema_error(config)) is not None:
        return _tool_error(invalid), "invalid_request", tool_name
    return None


async def _tool_create_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: create a scene (Confirm-gated)."""
    if effective_cap(access_key, "cap_scene_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "create_scene"
    pre = _scene_write_precheck(args, "create_scene", require_id=False)
    if pre is not None:
        return pre
    gate_cap = _scene_gate_capability(args.get("config"), access_key, hass)
    if effective_cap(access_key, gate_cap) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "create_scene"
    refused = await _editor_file_refusal(hass, "scene", "", "create_scene", create=True)
    if refused is not None:
        return refused
    # A media player's state in a scene plays its media ID when the scene is turned on.
    actions = await _added_reviewed_actions(hass, "scene", None, args.get("config"), current=None)
    blocked = await _gate(
        gate_cap, access_key, hass, data,
        tool_name="create_scene", args=args, request_id=request_id, review=bool(actions),
        client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_create_scene(args, access_key, hass), actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_create_scene(args, access_key, hass, data)


@write_boundary
async def _execute_create_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    config = args.get("config")
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", "create_scene"
    # Restore of a deleted scene recreates it under its original id; a fresh
    # create mints a new one.
    scene_id = str(args.get("scene_id") or "").strip() or "phoenix_mcp_" + uuid.uuid4().hex[:16]
    return await _scene_write(
        config, access_key, hass, data, tool_name="create_scene",
        scene_id=scene_id, replace=False,
    )


async def _tool_edit_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: edit a scene (Confirm-gated)."""
    if effective_cap(access_key, "cap_scene_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "edit_scene"
    if missing := _missing_expected_hash(args, "edit_scene", "get_scene"):
        return missing
    pre = _scene_write_precheck(args, "edit_scene", require_id=True)
    if pre is not None:
        return pre
    gate_cap = _scene_gate_capability(args.get("config"), access_key, hass)
    if effective_cap(access_key, gate_cap) == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "edit_scene"
    scene_id = str(args.get("scene_id") or "").strip()
    current = await _read_config_entry(hass, "scene", scene_id)
    # Only a scene this key may already edit is located, so the refusal is no
    # existence oracle; anything else meets the executor's not-found answer.
    if _may_change_scene(current, access_key, hass):
        refused = await _editor_file_refusal(hass, "scene", scene_id, "edit_scene", create=False)
        if refused is not None:
            return refused
    stale = _cas_conflict(args.get("expected_hash"), current, "edit_scene")
    if stale is not None:
        return stale
    args = _bind_reviewed(args, current)
    refusal, own_held = _own_guardrail(hass, access_key, "scene", scene_id)
    if refusal:
        return _tool_error(refusal), "denied", "edit_scene"
    actions = await _added_reviewed_actions(hass, "scene", scene_id, args.get("config"), current=current)
    blocked = await _gate(
        gate_cap, access_key, hass, data,
        tool_name="edit_scene", args=args, request_id=request_id, review=bool(own_held or actions),
        client_ip=client_ip,
        diff=_noting_reviewed_actions(lambda: _build_diff_edit_scene(args, access_key, hass, reviewed=current), actions),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_scene(args, access_key, hass, data)


@write_boundary
async def _execute_edit_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    scene_id = str(args.get("scene_id") or "").strip()
    config = args.get("config")
    if not scene_id:
        return _tool_error("scene_id is required."), "invalid_request", "edit_scene"
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", "edit_scene"
    if refusal := _own_guardrail(hass, access_key, "scene", scene_id)[0]:
        return _tool_error(refusal), "denied", "edit_scene"
    # Compared in the job that writes, so a change made during the approval window or by a
    # concurrent writer is caught before the write lands.
    checks, unbound = _review_checks(args, "edit_scene")
    if unbound is not None:
        return unbound
    return await _scene_write(config, access_key, hass, data, tool_name="edit_scene", scene_id=scene_id,
                              replace=True, checks=checks)


async def _tool_delete_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: delete a scene (Confirm-gated)."""
    if effective_cap(access_key, "cap_scene_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "delete_scene"
    scene_id = str_arg(args.get("scene_id")).strip()
    if not scene_id:
        return _tool_error("scene_id is required."), "invalid_request", "delete_scene"
    args, current = await _bind_delete_args(args, hass, "scene", scene_id)
    if not _may_change_scene(current, access_key, hass):
        return _tool_error(f"No scene found with id '{scene_id}', or it controls entities outside your write scope."), "denied", "delete_scene"
    refused = await _editor_file_refusal(hass, "scene", scene_id, "delete_scene", create=False)
    if refused is not None:
        return refused
    refusal, own_held = _own_guardrail(hass, access_key, "scene", scene_id)
    if refusal:
        return _tool_error(refusal), "denied", "delete_scene"
    blocked = await _gate(
        "cap_scene_write", access_key, hass, data,
        tool_name="delete_scene", args=args, request_id=request_id,
        client_ip=client_ip, review=bool(own_held),
        diff=lambda: _build_diff_delete_scene(args, access_key, hass, reviewed=current),
    )
    if blocked is not None:
        return blocked
    return await _execute_delete_scene(args, access_key, hass, data)


@write_boundary
async def _execute_delete_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    scene_id = str(args.get("scene_id") or "").strip()
    if not scene_id:
        return _tool_error("scene_id is required."), "invalid_request", "delete_scene"
    if refusal := _own_guardrail(hass, access_key, "scene", scene_id)[0]:
        return _tool_error(refusal), "denied", "delete_scene"
    # The access key may only delete a scene whose current members are all WRITE-accessible.
    # Missing and out-of-scope return the same error.
    refused = await _locked_delete(
        args, access_key, hass, data, domain="scene", item_id=scene_id, tool_name="delete_scene", label_key="name",
        in_scope=lambda current: _may_change_scene(current, access_key, hass),
        missing=f"No scene found with id '{scene_id}', or it controls entities outside your write scope.",
    )
    if refused is not None:
        return refused
    return await _finish_entity_delete(
        hass, access_key, domain="scene", item_id=scene_id, tool_name="delete_scene",
    )


def _build_diff_create_automation(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    config = dict_arg(args.get("config"))
    return {
        "kind": "config_diff",
        **_summary("create_automation", alias=config.get("alias", "<no alias>")),
        "target": {"type": "automation", "id": args.get("automation_id"), "label": config.get("alias")},
        "before": None,
        "after": _truncate(json.dumps(config, indent=2, default=str)),
        "preview": {"alias": config.get("alias"), "mode": config.get("mode"),
                    "target_semantics": "future_native_execution",
                    "target_membership": "may_change", "runtime_authority": "Home Assistant"},
    }


async def _deletion_receipt(hass: HomeAssistant, domain: str, item_id: str, tool_name: str) -> tuple[dict, str, str]:
    """Read a deletion back after the reload: no stored entry and no entity left.

    Anything left over is uncertain rather than a success, as the delete did not finish as reviewed.
    """
    stored = await _read_config_entry(hass, domain, item_id)
    remains = _authoring_entity_id(hass, domain, item_id) is not None
    if stored is None and not remains:
        return _tool_success(json.dumps({
            "deleted": True, f"{domain}_id": item_id, "verified": True,
            "message": f"{domain.capitalize()} '{item_id}' deleted successfully.",
        })), "allowed", tool_name
    return _tool_uncertain({
        "status": "partial", "deleted": stored is None, f"{domain}_id": item_id, "verified": False, "retry_safe": False,
        "message": (f"{domain.capitalize()} '{item_id}' was removed from its file, but "
                    + ("its configuration still reads back" if stored is not None else "its entity is still present")
                    + "; inspect it before retrying, and do not repeat the delete."),
    }), "invalid_request", tool_name


def _authoring_entity_id(hass: HomeAssistant, domain: str, entry_id: str) -> str | None:
    """The entity a stored automation, script or scene id currently owns."""
    if entity_id := er.async_get(hass).async_get_entity_id(domain, domain, entry_id):
        return entity_id
    for state in hass.states.async_all(domain):
        if str(state.attributes.get("id")) == entry_id or state.entity_id == f"{domain}.{entry_id}":
            return state.entity_id
    return None


def _with_stored_id(hass: HomeAssistant, args: dict, domain: str) -> dict:
    """Accept an automation or script entity_id where its stored id is expected.

    Resolved through the registry before any approval, so approvals and
    executors only ever see the stored id. Anything else passes through.
    """
    key = f"{domain}_id"
    raw = args.get(key)
    if isinstance(raw, str) and raw.strip().startswith(f"{domain}."):
        entry = er.async_get(hass).async_get(raw.strip())
        if entry is not None and entry.domain == domain and entry.platform == domain and entry.unique_id:
            return {**args, key: entry.unique_id}
    return args


def _authoring_entry_label(
    hass: HomeAssistant, domain: str, entry_id: str
) -> str | None:
    """Resolve a live friendly name for a stored authoring resource."""
    direct = hass.states.get(f"{domain}.{entry_id}")
    states = [direct] if direct is not None else hass.states.async_all(domain)
    for state in states:
        if state is None:
            continue
        stored_id = state.attributes.get("id")
        if state.entity_id != f"{domain}.{entry_id}" and str(stored_id) != entry_id:
            continue
        label = state.attributes.get("friendly_name")
        if isinstance(label, str) and label.strip():
            return label.strip()
    return None


async def _build_diff_edit_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    automation_id = (args.get("automation_id") or "").strip()
    current = await _diff_current(hass, "automation", automation_id, reviewed)
    config = _edited_config(dict_arg(args.get("config")), current, "id", automation_id)
    before = await _entry_before_json(hass, "automation", automation_id, current=current)
    return {
        "kind": "yaml_diff",
        **_summary("edit_automation", automation_id=automation_id),
        "target": {"type": "automation", "id": automation_id, "label": config.get("alias")},
        "before": before,
        "after": _truncate(json.dumps(config, indent=2, default=str)),
        "preview": {"alias": config.get("alias"), "mode": config.get("mode"),
                    "target_semantics": "future_native_execution",
                    "target_membership": "may_change", "runtime_authority": "Home Assistant"},
    }


async def _authoring_consumers(hass: HomeAssistant, domain: str, item_id: str) -> dict[str, Any]:
    """What still uses the entity a delete removes, for the approval card."""

    entity_id = _authoring_entity_id(hass, domain, item_id)
    if entity_id is None:
        return {"consumers": [], "consumer_count": 0, "searched": []}
    return await _registry_relationship_preview(hass, entity_id)


async def _build_diff_delete_automation(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    automation_id = str_arg(args.get("automation_id")).strip()
    before = await _entry_before_json(
        hass, "automation", automation_id, current=reviewed
    )
    label = _authoring_entry_label(hass, "automation", automation_id) or automation_id
    return {
        "kind": "system_action",
        **_summary("delete_automation", automation_id=automation_id),
        "target": {"type": "automation", "id": automation_id, "label": label},
        "before": before,
        "preview": {**review_fields(warning=review_text("delete.automation")),
                    "relationships": await _authoring_consumers(hass, "automation", automation_id)},
    }


def _yaml_entry(hass: HomeAssistant, domain: str, entry_id: str) -> dict | None:
    """Read one automation/script/scene entry's stored config, or None.

    Fail-quiet: an unreadable entry must not stop the approval for the requested write.
    """
    # This only feeds a diff's `before` side, and the executor re-reads and re-validates at apply
    # time.
    try:
        return yaml_includes.read_entry(hass.config.config_dir, domain, entry_id)
    except Exception as exc:  # diagnostic only
        log_fail_open(_LOGGER, f"the current {domain} configuration could not be read for the approval diff", exc)
        return None


async def _diff_current(hass: HomeAssistant, domain: str, entry_id: str, reviewed: Any) -> Any:
    """The stored entry an edit diff compares with: the reviewed one, else read now (None if unreadable)."""
    if reviewed is not _ENTRY_NOT_CAPTURED:
        return reviewed
    return await hass.async_add_executor_job(_yaml_entry, hass, domain, entry_id)


async def _entry_before_json(
    hass: HomeAssistant,
    domain: str,
    entry_id: str,
    *,
    wrap_key: str | None = None,
    current: Any = _ENTRY_NOT_CAPTURED,
) -> str | None:
    """Truncated JSON of an entry's current config for a diff's `before`, or None.

    wrap_key reproduces each domain's `after` shape, and a passed `current` skips the read.
    Fail-quiet throughout: a diff is advisory and must not stop the write being gated.
    """
    try:
        if current is _ENTRY_NOT_CAPTURED:
            current = await hass.async_add_executor_job(
                _yaml_entry, hass, domain, entry_id
            )
        if current is None:
            return None
        payload: Any = {wrap_key: current} if wrap_key is not None else current
        return _truncate(json.dumps(payload, indent=2, default=str))
    except Exception as exc:  # diagnostic only
        log_fail_open(_LOGGER, f"the approval diff of a {domain} has no before side", exc)
        return None


def _build_diff_create_scene(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    config = dict_arg(args.get("config"))
    members = _scene_member_entities(config)
    return {
        "kind": "config_diff",
        **_summary("create_scene", name=config.get("name", "<no name>")),
        "target": {"type": "scene", "id": None, "label": config.get("name")},
        "before": None,
        "after": _truncate(json.dumps(config, indent=2, default=str)),
        "preview": {"name": config.get("name"), "entities": members,
                    "unwritable_entities": _unwritable_scene_members(config, access_key, hass),
                    "physical_entities": _scene_physical_members(config, hass)},
    }


async def _build_diff_edit_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    scene_id = str(args.get("scene_id") or "").strip()
    current = await _diff_current(hass, "scene", scene_id, reviewed)
    config = _edited_config(dict_arg(args.get("config")), current, "id", scene_id)
    before = await _entry_before_json(hass, "scene", scene_id, current=current)
    return {
        "kind": "yaml_diff",
        **_summary("edit_scene", scene_id=scene_id),
        "target": {"type": "scene", "id": scene_id, "label": config.get("name")},
        "before": before,
        "after": _truncate(json.dumps(config, indent=2, default=str)),
        "preview": {"name": config.get("name"), "entities": _scene_member_entities(config),
                    "unwritable_entities": _unwritable_scene_members(config, access_key, hass),
                    "physical_entities": _scene_physical_members(config, hass)},
    }


async def _build_diff_delete_scene(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    scene_id = str(args.get("scene_id") or "").strip()
    before = await _entry_before_json(hass, "scene", scene_id, current=reviewed)
    label = _authoring_entry_label(hass, "scene", scene_id) or scene_id
    return {
        "kind": "system_action",
        **_summary("delete_scene", scene_id=scene_id),
        "target": {"type": "scene", "id": scene_id, "label": label},
        "before": before,
        "preview": {**review_fields(warning=review_text("delete.scene")),
                    "relationships": await _authoring_consumers(hass, "scene", scene_id)},
    }


def _build_diff_create_script(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    script_id = (args.get("script_id") or "").strip()
    config = dict_arg(args.get("config"))
    return {
        "kind": "config_diff",
        **_summary("create_script", script_id=script_id),
        "target": {"type": "script", "id": script_id, "label": config.get("alias")},
        "before": None,
        "after": _truncate(json.dumps({script_id: config}, indent=2, default=str)),
        "preview": {"alias": config.get("alias"), "mode": config.get("mode"),
                    "target_semantics": "future_native_execution",
                    "target_membership": "may_change", "runtime_authority": "Home Assistant"},
    }


async def _build_diff_edit_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    script_id = (args.get("script_id") or "").strip()
    current = await _diff_current(hass, "script", script_id, reviewed)
    config = _edited_config(dict_arg(args.get("config")), current, None, script_id)
    before = await _entry_before_json(hass, "script", script_id, wrap_key=script_id, current=current)
    return {
        "kind": "yaml_diff",
        **_summary("edit_script", script_id=script_id),
        "target": {"type": "script", "id": script_id, "label": config.get("alias")},
        "before": before,
        "after": _truncate(json.dumps({script_id: config}, indent=2, default=str)),
        "preview": {"alias": config.get("alias"), "mode": config.get("mode"),
                    "target_semantics": "future_native_execution",
                    "target_membership": "may_change", "runtime_authority": "Home Assistant"},
    }


async def _build_diff_delete_script(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, *, reviewed: Any = _ENTRY_NOT_CAPTURED
) -> dict:
    script_id = str_arg(args.get("script_id")).strip()
    before = await _entry_before_json(
        hass, "script", script_id, wrap_key=script_id, current=reviewed
    )
    label = _authoring_entry_label(hass, "script", script_id) or script_id
    return {
        "kind": "system_action",
        **_summary("delete_script", script_id=script_id),
        "target": {"type": "script", "id": script_id, "label": label},
        "before": before,
        "preview": {**review_fields(warning=review_text("delete.script")),
                    "relationships": await _authoring_consumers(hass, "script", script_id)},
    }
