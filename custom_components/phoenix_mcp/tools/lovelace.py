"""Lovelace tools: dashboard CRUD, whole-layout writes and card-level edits.

Everything here rides cap_lovelace_write, including reads: a layout names entities and their
placement, the same information the writes edit. set_dashboard_config replaces a whole layout, while
card ops and patch_dashboard carry only the change, because resending a whole dashboard in one tool
call blows weaker providers' output limits. A request changing a stored layout must carry its
content_hash, checked pre-gate and when it writes without approval, and all bind what their review
showed, refused at apply time once changed: the whole layout for set_dashboard_config, only the
addressed card or path for card ops and patch_dashboard, so queued changes to other cards still apply.
A layout is active content: cards render templates, run custom card code and fetch URLs with each
viewer's authority, so a write adding any of that needs a person's review even under Allow (_active_content), and Jinja it
adds must first pass the template worker (_dashboard_template_refusal). This module never imports
the dispatcher.
"""

from __future__ import annotations

import copy
import html
import json
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any, TypeGuard

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er

from ..card_catalog import CardEntry, CatalogFreshness, assess_freshness
from ..const import (
    APPROVAL_REVIEWED_HASH_KEY,
    BUILTIN_CARD_TYPES,
    CAP_DENY,
    DASHBOARD_PREVIEW_MAX_CARDS,
    DASHBOARD_PREVIEW_MAX_CHARS,
    DASHBOARD_SCRUB_MAX_DEPTH,
    DASHBOARD_SEARCH_MAX_MATCHES,
    DASHBOARD_SEARCH_MAX_WARNINGS,
    LAYOUT_SHAPE_MAX_DEPTH,
    REDACTION_SENTINEL,
)
from ..data import PhoenixData
from ..tool_contracts import handler_arguments, normalize_tool_args
from ..tool_input import nested_argument_error
from ..helpers import log_fail_open
from ..helpers import content_hash, log_internal_failure
from ..tool_input import dict_arg, str_arg
from ..catalog_text import (
    diff_summary_fields as _summary, review_fields, review_text, version_summary_fields as _version_summary,
)
from ..capability import effective_cap
from ..redaction import instance_entity_domains, redact_inaccessible_entity_ids_in_text, scrub_sign_in_structure, signs_in
from .dashboard_search import Criteria, parse_criteria, search_layout
from ..policy_engine import Permission, filter_service_response, is_sensitive_key, resolve_registry_access
from ..access_key_store import AccessKeyRecord
from ..config_recovery import ConfigurationRecoveryError, safe_snapshot
from ..request_authority import AuthorityChangedError, _approved_exec_ctx, mark_dispatch_started, write_boundary
from ..template_render import TemplateRenderError, TemplateWorkerBusyError, async_check_caller_templates
from ..template_scope import is_template
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE,
    _bind_reviewed,
    _cas_conflict,
    _check_authority_before_dispatch,
    _gate,
    _missing_expected_hash,
    _noting_reviewed_actions,
    _record_version,
    _recovery_failure,
    _reviewed_conflict,
    _tool_error,
    _tool_refused_before_write,
    _tool_success,
    _tool_uncertain,
    _truncate,
    redaction_sentinel_path,
    resolve_json_path,
)
from ..ws_dispatch import (
    WsCommandNotDispatchedError,
    WsCommandRefusedError,
    WsDashboardNotFoundError,
    WsDispatchError,
    WsYamlDashboardError,
    async_get_lovelace_config,
    async_lovelace_resources,
    async_save_lovelace_config,
    async_ws_command,
)

_LOGGER = logging.getLogger(__name__)
# A diff builder given no reviewed layout reads the current one itself.
_UNREAD: Any = object()


def _dashboard_layout_snapshot(url_path: str | None, config: dict | None) -> dict:
    """Admit a complete dashboard layout snapshot without redaction loss."""
    if config is not None and not isinstance(config, dict):
        raise ConfigurationRecoveryError("A complete dashboard layout snapshot is unavailable.")
    return safe_snapshot({
        "snapshot_type": "dashboard_layout", "schema": 1,
        "resource_id": url_path or "lovelace", "url_path": url_path,
        "exists": config is not None, "config": config,
    }) or {}


def _addressed_by_row_id(before: dict, dashboard_id: str) -> tuple[str, dict]:
    """Core addresses a dashboard by its row id alone, though readers also know its url_path.

    Returns that id and the snapshot keyed by it, giving one dashboard one recovery resource.
    """
    row_id = (before.get("dashboard") or {}).get("id")
    if not isinstance(row_id, str) or not row_id:
        return dashboard_id, before
    return row_id, {**before, "resource_id": row_id}


async def _dashboard_registry_snapshot(hass: HomeAssistant, dashboard_id: str) -> dict:
    """Read one dashboard registry row as a complete, secret-safe snapshot."""
    dashboards = await async_ws_command(hass, "lovelace/dashboards/list", {})
    if not isinstance(dashboards, list):
        raise ConfigurationRecoveryError("A complete dashboard registry snapshot is unavailable.")
    matches = [row for row in dashboards if isinstance(row, dict)
               and dashboard_id in (row.get("id"), row.get("url_path"))]
    if len(matches) > 1:
        raise ConfigurationRecoveryError("Dashboard registry identity is ambiguous; nothing was dispatched.")
    row = matches[0] if matches else None
    return safe_snapshot({
        "snapshot_type": "dashboard_registry", "schema": 1,
        "resource_id": dashboard_id, "exists": row is not None, "dashboard": row,
    }) or {}


def dashboard_registry_refused(exc: WsDispatchError) -> bool:
    """Whether a dashboard registry command failed without changing anything."""
    # Core answers invalid_format only from checks run before storing, and not_found only from its
    # item lookup, so either is proof nothing changed; any other failure may have landed.
    return isinstance(exc, WsCommandNotDispatchedError) or (
        isinstance(exc, WsCommandRefusedError) and exc.code in ("invalid_format", "not_found"))


async def _recoverable_dashboard_registry_write(
    *, dashboard_id: str, before: dict, operation: str, command: str,
    payload: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
) -> tuple[dict, str, str]:
    """Persist, serialize, execute and read back a dashboard registry mutation."""
    recovery = data.config_recovery
    resource = f"dashboard_registry:{dashboard_id}"
    sent = None
    try:
        async with recovery.resource(resource):
            # Core pops allow_single_word on create and never stores it, so it is
            # an instruction, not a field the readback can show.
            expected_row = None if command.endswith("/delete") else {
                **(before.get("dashboard") or {}),
                **{k: v for k, v in payload.items() if k not in ("dashboard_id", "allow_single_word")},
            }
            rid = await recovery.begin(resource, operation, access_key.id, before, expected={
                **before, "exists": expected_row is not None, "dashboard": expected_row,
            })
            try:
                await recovery.mark(rid, "dispatching")
                if await _dashboard_registry_snapshot(hass, dashboard_id) != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("The dashboard registry changed while preparing its recovery snapshot; nothing was dispatched."), "invalid_request", operation
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                try:
                    result = await async_ws_command(hass, command, payload)
                except WsDispatchError as exc:
                    if dashboard_registry_refused(exc):
                        await recovery.mark(rid, "not_applied", error="command_rejected")
                        return _tool_error(f"Dashboard registry operation failed: {exc}"), "invalid_request", operation
                    await recovery.mark(rid, "unknown", error="command_rejected")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": f"Dashboard registry operation outcome is unknown: {exc}",
                    }), "invalid_request", f"dashboard:{dashboard_id}"
                try:
                    after = await _dashboard_registry_snapshot(hass, dashboard_id)
                except Exception as exc:  # dispatch may have landed
                    log_internal_failure(_LOGGER, "dashboard_registry_read_back", exc)
                    await recovery.mark(rid, "unknown")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid,
                        "message": "Dashboard registry operation outcome is unknown; inspect before retrying.",
                    }), "invalid_request", f"dashboard:{dashboard_id}"
                expected_exists = expected_row is not None
                observed_row = after.get("dashboard")
                if after.get("exists") is not expected_exists or (
                    expected_exists and (
                        not isinstance(observed_row, dict)
                        or any(observed_row.get(key) != value
                               for key, value in (expected_row or {}).items())
                    )
                ):
                    await recovery.mark(rid, "partial", observed=after)
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "dashboard": result,
                        "message": "Dashboard registry readback differs; do not retry automatically.",
                    }), "invalid_request", f"dashboard:{dashboard_id}"
                await recovery.mark(rid, "verified", observed_hash=content_hash(after))
                await recovery.set_source(rid, after)
                return _tool_success(json.dumps({
                    "status": "verified", "recovery_id": rid, "dashboard": result,
                }, default=str)), "allowed", f"dashboard:{dashboard_id}"
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # retain unresolved state on persistence errors
        return _recovery_failure(
            exc, sent, lost="Dashboard registry outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", operation


async def _recoverable_dashboard_save(
    *, url_path: str | None, before: dict | None, after: dict,
    access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    return_result: bool = False, recovery_id_out: dict[str, str] | None = None,
) -> tuple[dict, str, str] | None:
    """Persist and verify one dashboard-layout write under its resource lock."""
    resource_id = url_path or "lovelace"
    resource = f"dashboard_layout:{resource_id}"
    recovery = data.config_recovery
    sent = None
    try:
        before_snapshot = _dashboard_layout_snapshot(url_path, before)
        async with recovery.resource(resource):
            rid = await recovery.begin(resource, "dashboard_layout_write", access_key.id, before_snapshot,
                expected=_dashboard_layout_snapshot(url_path, after))
            if recovery_id_out is not None:
                recovery_id_out["recovery_id"] = rid
            try:
                await recovery.mark(rid, "dispatching")
                try:
                    current = await async_get_lovelace_config(hass, url_path, storage_only=True)
                except WsDashboardNotFoundError:
                    current = None
                except WsYamlDashboardError as exc:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error(_yaml_dashboard_message(url_path, exc.filename)), "invalid_request", "dashboard"
                if current != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("The dashboard layout changed while preparing its recovery snapshot; nothing was dispatched."), "invalid_request", "dashboard"
                await _check_authority_before_dispatch(recovery, rid)
                sent = rid
                mark_dispatch_started()
                try:
                    await async_save_lovelace_config(hass, url_path, after)
                except WsCommandNotDispatchedError as exc:
                    await recovery.mark(rid, "not_applied", error="save_rejected")
                    return _tool_error(f"Failed to save dashboard config: {exc}"), "invalid_request", "dashboard"
                except WsDispatchError as exc:
                    await recovery.mark(rid, "unknown", error="save_rejected")
                    return _tool_uncertain({
                        "status": "unknown", "recovery_id": rid, "retry_safe": False,
                        "message": f"Dashboard layout outcome is unknown: {exc}",
                    }), "invalid_request", f"dashboard:{resource_id}"
                try:
                    observed = await async_get_lovelace_config(hass, url_path, storage_only=True)
                except WsDashboardNotFoundError:
                    observed = None
                if observed != after:
                    await recovery.mark(rid, "partial", observed_hash=content_hash(observed or {}))
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Dashboard layout write landed but readback differs; do not retry automatically.",
                    }), "invalid_request", f"dashboard:{resource_id}"
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed))
                await recovery.set_source(rid, _dashboard_layout_snapshot(url_path, observed))
                if return_result:
                    return _tool_success(json.dumps({
                        "status": "verified", "recovery_id": rid,
                        "url_path": url_path, "content_hash": content_hash(observed),
                    })), "allowed", f"dashboard:{resource_id}"
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as exc:  # keep uncertain writes in the recovery store
        return _recovery_failure(
            exc, sent, lost="Dashboard layout outcome is uncertain; inspect configuration recovery before retrying.",
            unsent="The recovery snapshot could not be saved, so the dashboard was not changed."), "invalid_request", "dashboard"
    return None


async def _default_panel(hass: HomeAssistant) -> tuple[bool, Any]:
    """Home Assistant's system default panel as (read, panel); a failed read is (False, None)."""
    try:
        result = await async_ws_command(hass, "frontend/get_system_data", {"key": "core"})
    except WsDispatchError as exc:
        log_fail_open(_LOGGER, "the default dashboard was not reported", exc)
        return False, None
    if not isinstance(result, dict):
        return False, None
    value = result.get("value")
    return True, value.get("default_panel") if isinstance(value, dict) else None


async def _tool_list_dashboards(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: list Lovelace dashboards and name the one Home Assistant opens by default.

    default_dashboard is that dashboard's url_path, or null for the built-in Overview; it is absent
    when the default is unread or is a built-in page rather than a dashboard.
    """
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "list_dashboards"
    try:
        result = await async_ws_command(hass, "lovelace/dashboards/list", {})
    except WsDispatchError as exc:
        return _tool_error(f"Failed to list dashboards: {exc}"), "invalid_request", "list_dashboards"
    read, panel = await _default_panel(hass)
    body: dict[str, Any] = {"dashboards": result}
    stored = {row.get("url_path") for row in result if isinstance(row, dict)} if isinstance(result, list) else set()
    usable = read and (panel is None or isinstance(panel, str))
    if usable and panel in (None, "", "lovelace"):
        body["default_dashboard"] = None
        body["default_dashboard_note"] = (
            "Home Assistant opens the built-in Overview by default; omit url_path to address it.")
    elif usable and panel in stored:
        body["default_dashboard"] = panel
    return _tool_success(json.dumps(body, default=str)), "allowed", "list_dashboards"


_EXAMPLE_DOTTED_TEXT = re.compile(r"[a-z0-9_]+(?:\.[a-z0-9_]+)+")


def _scope_card_example(config: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """Keep example placeholders and prose while removing real inaccessible entities."""
    registry = er.async_get(hass)
    denied: dict[str, bool] = {}

    def scrub_match(match: re.Match) -> str:
        parts = match.group().split(".")
        hidden_parts: set[int] = set()
        for index in range(len(parts) - 1):
            eid = ".".join(parts[index:index + 2])
            if eid not in denied:
                known = hass.states.get(eid) is not None or registry.async_get(eid) is not None
                denied[eid] = known and resolve_registry_access(eid, access_key, hass) not in (Permission.READ, Permission.WRITE)
            if denied[eid]:
                hidden_parts.update((index, index + 1))
        return ".".join(REDACTION_SENTINEL if index in hidden_parts else part
                        for index, part in enumerate(parts)
                        if index not in hidden_parts or index - 1 not in hidden_parts)

    def scrub(value: Any, depth: int = 0) -> Any:
        if isinstance(value, str):
            # Consider each pair in states.domain.object.attributes, including overlaps.
            return _EXAMPLE_DOTTED_TEXT.sub(scrub_match, value)
        if isinstance(value, dict):
            if depth > 10:
                return {}
            return {key: REDACTION_SENTINEL if is_sensitive_key(key) else scrub(item, depth + 1)
                    for key, item in value.items() if not isinstance(key, str) or scrub(key) == key}
        if isinstance(value, list):
            return [] if depth > 10 else [scrub(item, depth + 1) for item in value]
        return value

    return scrub(config)


def _card_row(entry: CardEntry, *, detailed: bool, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """Project one catalog entry. Lean by default, with the example only on request.

    The lean row serves picking a card; the far larger stub config serves configuring one, and
    defaulting to it would spend a discovery call on unused cards.
    """
    row: dict[str, Any] = {
        "type": f"custom:{entry.type}",
        "name": entry.name,
        "description": entry.description,
    }
    if entry.documentation_url:
        row["documentation_url"] = entry.documentation_url
    # Emitted only when true to the caller's disadvantage, the advisory
    # pattern: an available card is the norm and saying so on every row is noise,
    # but an unavailable one must never be silently indistinguishable.
    if not entry.available:
        row["available"] = False
        row["note"] = "Registered but its element did not load; do not use it."
    if detailed:
        row["has_visual_editor"] = entry.has_visual_editor
        if entry.stub_config is not None:
            row["example_config"] = _scope_card_example(entry.stub_config, access_key, hass)
    return row


# Why a harvested catalog may have missed an installed card, in agent-facing words.
_FRESHNESS_TEXT = {
    "provenance_unknown": "its dashboard resources could not be compared with the current ones",
    "resources_changed": "dashboard resources changed after it ran",
    "failed_imports": "some dashboard resources failed to import during it",
}


async def _catalog_freshness(hass: HomeAssistant, data: PhoenixData) -> CatalogFreshness:
    """Judge the harvested catalog against the dashboard resources registered now."""
    resources = await async_lovelace_resources(hass)
    return assess_freshness(data.card_catalog.catalog, resources.items if resources is not None else None)


def _freshness_clause(freshness: CatalogFreshness) -> str:
    return "; ".join(_FRESHNESS_TEXT[reason] for reason in freshness.reasons)


def _freshness_fields(freshness: CatalogFreshness) -> dict[str, Any]:
    fields: dict[str, Any] = {"catalog_complete": freshness.complete}
    if not freshness.complete:
        fields["incomplete_reasons"] = list(freshness.reasons)
    return fields


async def _tool_list_dashboard_cards(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """MCP tool: list the custom dashboard cards installed on this instance.

    A pure read of the catalog the panel frontend harvests (see card_catalog.py), so it never blocks
    on a browser.
    """
    tool = "list_dashboard_cards"
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", tool

    catalog = data.card_catalog.catalog
    wanted = str_arg(args.get("type")).strip()
    detailed = bool(args.get("detailed"))

    # A bare built-in type is HA's own card, known without any harvest, so it must
    # never read as an unseen custom card. The custom: prefix asks for a custom
    # card of the same name.
    if wanted in BUILTIN_CARD_TYPES:
        return _tool_success(json.dumps({
            "found": True,
            "type": wanted,
            "state": "builtin",
            "notice": (
                "This is a built-in Home Assistant card type, always available. Write it "
                "without the custom: prefix."
            ),
        }, default=str)), "allowed", tool

    if not catalog.harvested:
        # NEVER report this as an empty catalog. An agent told the instance has
        # no custom cards will avoid every custom card on it, which is a worse
        # and less recoverable failure than admitting the catalog is not ready.
        return _tool_success(json.dumps({
            "harvested": False,
            "cards": [],
            "notice": (
                "The card catalog has not been harvested yet, so the installed custom "
                "cards are UNKNOWN (this is not the same as none being installed). Open "
                "the Phoenix MCP panel in a browser once to build it. Until then, prefer "
                "built-in Home Assistant card types."
            ),
        }, default=str)), "allowed", tool

    freshness = await _catalog_freshness(hass, data)
    if wanted:
        entry = data.card_catalog.get(wanted)
        if entry is None:
            # Card types are deployment metadata; examples are separately scoped.
            # Not seen is evidence of absence only as far as the harvest was
            # complete, so the notice says which of the two this answer is.
            if freshness.complete:
                notice = (
                    "The last card harvest did not see this card type and the dashboard "
                    "resources have not changed since, so it is most likely not installed. "
                    "Choose a listed or built-in card instead."
                )
            else:
                notice = (
                    "The last card harvest did not see this card type, but that harvest may "
                    f"be incomplete ({_freshness_clause(freshness)}), so it may still be "
                    "installed. Prefer a listed or built-in card unless the operator confirms "
                    "it; the catalog refreshes when an administrator next loads the Phoenix MCP "
                    "panel, at most once every ten minutes per browser."
                )
            return _tool_success(json.dumps({
                "harvested": True,
                "harvested_at": catalog.harvested_at,
                "found": False,
                "type": wanted,
                "state": "not_observed",
                **_freshness_fields(freshness),
                "notice": notice,
            }, default=str)), "allowed", tool
        return _tool_success(json.dumps({
            "harvested": True,
            "harvested_at": catalog.harvested_at,
            "found": True,
            "state": "available" if entry.available else "registered_not_loaded",
            **_freshness_fields(freshness),
            "card": _card_row(entry, detailed=True, access_key=access_key, hass=hass),
        }, default=str)), "allowed", tool

    rows = [_card_row(e, detailed=detailed, access_key=access_key, hass=hass) for e in catalog.entries]
    body: dict[str, Any] = {
        "harvested": True,
        "harvested_at": catalog.harvested_at,
        **_freshness_fields(freshness),
        "count": len(rows),
        "cards": rows,
    }
    notices: list[str] = []
    if not freshness.complete:
        notices.append(
            f"This catalog may be incomplete ({_freshness_clause(freshness)}), so a card "
            "missing from it may still be installed."
        )
    if not detailed:
        notices.append(
            "Built-in Home Assistant card types are always available in addition to these. "
            "Call this tool with a type to get that card's example config before authoring it."
        )
    if notices:
        body["notice"] = " ".join(notices)
    return _tool_success(json.dumps(body, default=str)), "allowed", tool


def _collect_card_types(node: Any, out: set[str]) -> None:
    """Walk a card or layout collecting every `custom:` type it names."""
    if isinstance(node, dict):
        value = node.get("type")
        if isinstance(value, str) and value.startswith("custom:"):
            out.add(value[len("custom:"):])
        for child in node.values():
            _collect_card_types(child, out)
    elif isinstance(node, list):
        for child in node:
            _collect_card_types(child, out)


async def _card_warnings(payload: Any, data: PhoenixData, hass: HomeAssistant) -> list[str]:
    """Advisory notes about custom cards this instance may not render; never a refusal.

    Each warning states how complete the harvest was. Silent when no harvest exists, so an empty
    list is not a validation.
    """
    # The catalog is a cache of what one browser could see, so failing closed would block a
    # legitimate card whenever it is cold, stale or partial, with no override. "Not seen" must not
    # read as "not installed" when resources changed or failed to import. With no harvest every
    # custom card would read as unknown, which trains the reader to ignore the field.
    catalog = data.card_catalog
    if not catalog.catalog.harvested:
        return []
    types: set[str] = set()
    _collect_card_types(payload, types)
    flagged = [(t, catalog.get(t)) for t in sorted(types)]
    flagged = [(t, entry) for t, entry in flagged if entry is None or not entry.available]
    if not flagged:
        return []
    freshness = await _catalog_freshness(hass, data)
    caveat = "" if freshness.complete else f" That harvest may be incomplete ({_freshness_clause(freshness)})."
    warnings: list[str] = []
    for card_type, entry in flagged:
        if entry is None and freshness.complete:
            warnings.append(
                f"'custom:{card_type}' was not seen by the last card harvest and the dashboard "
                f"resources have not changed since, so it is most likely not installed and would "
                f"render as an error. Call list_dashboard_cards to see what is available."
            )
        elif entry is None:
            warnings.append(
                f"'custom:{card_type}' was not seen by the last card harvest, so it may not be "
                f"installed and would then render as an error.{caveat} Call list_dashboard_cards "
                f"to see what is available."
            )
        else:
            warnings.append(
                f"'custom:{card_type}' registered with the card picker but its element did not "
                f"load during the last card harvest, so it will likely render as an error.{caveat}"
            )
    return warnings


# Text a card renders with the viewer's authority: Jinja ({{ }} and {% %}) and the JavaScript
# templates of button-card and its kin ([[[ ]]]).
_TEMPLATE_MARKERS = (("{{", "{{ }}"), ("{%", "{% %}"), ("[[[", "[[[ ]]]"))
# An absolute or protocol-relative URL, which a viewer's browser fetches or follows; a relative
# path stays on Home Assistant itself. javascript: (and vbscript:) runs where it is followed. A
# web scheme with no slashes (http:host) leaves the page when its scheme differs from the page's
# own. A data: URL carries its own page or file, so a frame runs what it holds; it is named only
# in a data URL's shape, a media type or none and then ";" or ",", so "Data: 5" stays text.
# Matched after _URL_SPELLING, as a browser reads a URL.
_ACTIVE_URL_RE = re.compile(
    # A scheme starts where no scheme character precedes it, which keeps the search linear.
    r"(?i)(?:(?<![a-z0-9+.-])[a-z][a-z0-9+.-]*:)?//(?:\[[0-9a-f:.%]+\]|[^\s/'\"<>()\[\]{}|\\^`]+)|\b(?:javascript|vbscript):"
    r"|\b(?:https?|wss?|ftp):(?!//)[^\s'\"<>]+"
    r"|\bdata:(?: *(?:application|audio|font|image|message|model|multipart|text|video)/[a-z0-9!#$&^_.+-]+ *)?[;,]")
# A browser drops tab, newline and the other C0 controls inside a URL and reads a backslash as a
# slash, so java<TAB>script: and /\host are javascript: and //host to it.
_URL_SPELLING = {**{code: None for code in range(32)}, ord("\\"): "/"}
# HTML character references, as in a link or image inside a card's Markdown or HTML, are decoded
# before matching. Leading zeros are dropped and a longer number than any character has stands
# for the replacement character, as a browser reads it: Python refuses to convert huge numbers.
_REFERENCE_ZEROS = re.compile(r"&#(?:0+(?=[0-9])|([xX])0+(?=[0-9a-fA-F]))")
_REFERENCE_OVERLONG = re.compile(r"&#(?:[xX][0-9a-fA-F]{9,}|[0-9]{9,});?")
_ACTIVE_CONTENT_SHOWN = 10
# A value that is one inline raster picture and nothing else: it can run no code. Only the whole
# value counts, so a data URL inside Markdown, HTML or CSS is still reviewed, as is SVG.
_RASTER_PICTURE_RE = re.compile(
    r"(?i)[ \t\r\n]*data:image/(?:png|jpeg|gif|webp);base64,[a-z0-9+/]*={0,2}[ \t\r\n]*")


def _url_text(text: str) -> str:
    """A string as a browser would read a URL written in it."""
    if "&" in text:
        text = _REFERENCE_ZEROS.sub(lambda match: "&#" + (match.group(1) or ""), text)
        text = html.unescape(_REFERENCE_OVERLONG.sub("�", text))
    return text.translate(_URL_SPELLING)


def _active_items(layout: Any) -> set[tuple[str, str]]:
    """Each (label, evidence) of active content in a layout or card; never recursive."""
    found: set[tuple[str, str]] = set()
    stack: list[Any] = [layout]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            card_type = node.get("type")
            # Any custom element may run code from its own configuration in the viewer's browser,
            # and no marker or name list shows which do; its whole configuration is the evidence.
            if isinstance(card_type, str) and card_type.startswith("custom:"):
                found.add((card_type, json.dumps(node, sort_keys=True, default=str)))
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        elif isinstance(node, str):
            for marker, label in _TEMPLATE_MARKERS:
                if marker in node:
                    found.add((label, node))
            if _RASTER_PICTURE_RE.fullmatch(node):
                continue
            for match in _ACTIVE_URL_RE.finditer(_url_text(node)):
                found.add((match.group(0)[:100], node))
    return found


def _active_content(written: Any, current: Any) -> list[str]:
    """What a layout write adds that renders with each viewer's authority, for review.

    Templates, custom cards and absolute URLs already in the stored layout give no new reach, so a
    write keeping them unchanged is not flagged; anything new or changed is.
    """
    added = _active_items(written) - _active_items(current)
    labels = sorted({label for label, _ in added})
    return labels[:_ACTIVE_CONTENT_SHOWN] + (["..."] if len(labels) > _ACTIVE_CONTENT_SHOWN else [])


def _jinja_strings(layout: Any) -> set[str]:
    """Every string in a layout, keys included, that holds a Jinja marker; never recursive."""
    found: set[str] = set()
    stack: list[Any] = [layout]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)
        elif is_template(node):
            found.add(node)
    return found


async def _dashboard_template_refusal(
    written: Any, current: Any, hass: HomeAssistant, data: PhoenixData, tool_name: str,
) -> tuple[dict, str, str] | None:
    """Refuse a layout write whose added Jinja fails the template worker check, before any approval.

    Only strings the stored layout does not already hold are checked. A refusal covers a lone
    surrogate, more strings than one worker request takes, a dead or timed-out worker, an exceeded
    limit and a slow compile; ``[[[ ]]]`` JavaScript alone is not Jinja and is not checked.
    """
    added = sorted(_jinja_strings(written) - _jinja_strings(current))
    try:
        await async_check_caller_templates(added, hass, data)
    except TemplateWorkerBusyError as err:
        return _tool_refused_before_write(str(err)), "invalid_request", tool_name
    except TemplateRenderError as err:
        return _tool_refused_before_write(
            f"Templates in this dashboard change were refused before any review: {err} Nothing was written."
        ), "invalid_request", tool_name
    return None


async def _tool_create_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: create a dashboard (Confirm-gated)."""
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "create_dashboard"
    if error := nested_argument_error("create_dashboard", args):
        return _tool_error(error), "invalid_request", "create_dashboard"
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name="create_dashboard", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_dashboard("Create", args, hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_create_dashboard(args, access_key, hass, data)


@write_boundary
async def _execute_create_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    if error := nested_argument_error("create_dashboard", args):
        return _tool_error(error), "invalid_request", "create_dashboard"
    config = args.get("config")
    if not isinstance(config, dict) or not config:
        return _tool_error("config must be a non-empty object (at least url_path and title)."), "invalid_request", "create_dashboard"
    url_path = str(config.get("url_path") or "").strip()
    if not url_path:
        return _tool_error("config.url_path is required for recoverable dashboard creation."), "invalid_request", "create_dashboard"
    try:
        before = await _dashboard_registry_snapshot(hass, url_path)
        if before.get("exists"):
            return _tool_error("A dashboard already uses this url_path."), "invalid_request", "create_dashboard"
    except (WsDispatchError, ConfigurationRecoveryError) as exc:
        return _tool_error(f"Could not capture dashboard registry snapshot: {exc}"), "invalid_request", "create_dashboard"
    return await _recoverable_dashboard_registry_write(
        dashboard_id=url_path, before=before, operation="dashboard_registry_create",
        command="lovelace/dashboards/create", payload=dict(config), access_key=access_key, hass=hass, data=data,
    )


async def _tool_edit_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: edit a dashboard (Confirm-gated)."""
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "edit_dashboard"
    args, error = handler_arguments("edit_dashboard", args)
    if error:
        return _tool_refused_before_write(error), "invalid_request", "edit_dashboard"
    if error := nested_argument_error("edit_dashboard", args):
        return _tool_error(error), "invalid_request", "edit_dashboard"
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name="edit_dashboard", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_dashboard("Edit", args, hass),
        review=await _opens_admin_dashboard(hass, args),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_dashboard(args, access_key, hass, data)


async def _opens_admin_dashboard(hass: HomeAssistant, args: dict) -> bool:
    """Whether an edit shows an administrator-only dashboard to everyone, an access decision.

    True as well when the current row cannot be read, so the edit goes to a person.
    """
    config = args.get("config")
    if not isinstance(config, dict) or "require_admin" not in config or config["require_admin"] is True:
        return False
    try:
        before = await _dashboard_registry_snapshot(hass, str(args.get("dashboard_id") or "").strip())
    except (WsDispatchError, ConfigurationRecoveryError):
        return True
    return bool((before.get("dashboard") or {}).get("require_admin"))


@write_boundary
async def _execute_edit_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    if error := nested_argument_error("edit_dashboard", args):
        return _tool_error(error), "invalid_request", "edit_dashboard"
    dashboard_id = str(args.get("dashboard_id") or "").strip()
    config = args.get("config")
    if not dashboard_id:
        return _tool_error("dashboard_id is required."), "invalid_request", "edit_dashboard"
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", "edit_dashboard"
    try:
        before = await _dashboard_registry_snapshot(hass, dashboard_id)
        if not before.get("exists"):
            return _tool_error("No dashboard found with that dashboard_id."), "invalid_request", "edit_dashboard"
    except (WsDispatchError, ConfigurationRecoveryError) as exc:
        return _tool_error(f"Could not capture dashboard registry snapshot: {exc}"), "invalid_request", "edit_dashboard"
    dashboard_id, before = _addressed_by_row_id(before, dashboard_id)
    return await _recoverable_dashboard_registry_write(
        dashboard_id=dashboard_id, before=before, operation="dashboard_registry_edit",
        command="lovelace/dashboards/update", payload={"dashboard_id": dashboard_id, **config},
        access_key=access_key, hass=hass, data=data,
    )


async def _tool_delete_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: delete a dashboard (Confirm-gated)."""
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "delete_dashboard"
    args, error = handler_arguments("delete_dashboard", args)
    if error:
        return _tool_refused_before_write(error), "invalid_request", "delete_dashboard"
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name="delete_dashboard", args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_dashboard("Delete", args, hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_delete_dashboard(args, access_key, hass, data)


@write_boundary
async def _execute_delete_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    dashboard_id = str(args.get("dashboard_id") or "").strip()
    if not dashboard_id:
        return _tool_error("dashboard_id is required."), "invalid_request", "delete_dashboard"
    try:
        before = await _dashboard_registry_snapshot(hass, dashboard_id)
        if not before.get("exists"):
            return _tool_error("No dashboard found with that dashboard_id."), "invalid_request", "delete_dashboard"
    except (WsDispatchError, ConfigurationRecoveryError) as exc:
        return _tool_error(f"Could not capture dashboard registry snapshot: {exc}"), "invalid_request", "delete_dashboard"
    dashboard_id, before = _addressed_by_row_id(before, dashboard_id)

    async def delete() -> tuple[dict, str, str]:
        return await _recoverable_dashboard_registry_write(
            dashboard_id=dashboard_id, before=before, operation="dashboard_registry_delete",
            command="lovelace/dashboards/delete", payload={"dashboard_id": dashboard_id},
            access_key=access_key, hass=hass, data=data,
        )

    return await capturing_layout_delete(
        (before.get("dashboard") or {}).get("url_path"), delete,
        access_key=access_key, hass=hass, data=data, tool_name="delete_dashboard",
    )


async def capturing_layout_delete(
    url_path: Any, delete: Callable[[], Awaitable[tuple[dict, str, str]]], *,
    access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData, tool_name: str,
) -> tuple[dict, str, str]:
    """Run a dashboard deletion after recording its stored layout as its own recovery copy.

    Home Assistant deletes the layout with the registry row, so the views and cards get a durable
    pre-image before anything is dispatched, or nothing is deleted. An auto-generated dashboard has
    none to lose. The result gains layout_recovery_id.
    """
    try:
        layout = await async_get_lovelace_config(hass, url_path, storage_only=True) if isinstance(url_path, str) else None
    except WsDashboardNotFoundError:
        layout = None
    except WsDispatchError as exc:
        return _tool_error(f"Could not capture the dashboard layout; nothing was deleted: {exc}"), "invalid_request", tool_name
    if layout is None:
        return await delete()
    recovery = data.config_recovery
    resource = f"dashboard_layout:{url_path}"
    try:
        async with recovery.resource(resource):
            layout_rid = await recovery.begin(
                resource, "dashboard_layout_delete", access_key.id, _dashboard_layout_snapshot(url_path, layout),
                expected=_dashboard_layout_snapshot(url_path, None))
            try:
                await recovery.mark(layout_rid, "dispatching")
                result = await delete()
                try:
                    remaining = await async_get_lovelace_config(hass, url_path, storage_only=True)
                except WsDashboardNotFoundError:
                    remaining = None
                if remaining is None:
                    await recovery.mark(layout_rid, "verified", observed_hash=content_hash({}))
                    await recovery.set_source(layout_rid, _dashboard_layout_snapshot(url_path, None))
                else:
                    await recovery.mark(layout_rid, "not_applied" if remaining == layout else "partial",
                                        observed_hash=content_hash(remaining))
            finally:
                recovery.leave(layout_rid)
    except ConfigurationRecoveryError as exc:
        return _tool_error(f"Could not capture the dashboard layout; nothing was deleted: {exc}"), "invalid_request", tool_name
    payload, outcome, resource_id = result
    try:
        body = json.loads(payload["content"][0]["text"])
    except (KeyError, IndexError, TypeError, ValueError):
        return result
    if isinstance(body, dict) and not payload.get("isError"):
        body["layout_recovery_id"] = layout_rid
        return _tool_success(json.dumps(body, default=str)), outcome, resource_id
    return result


def _no_stored_config_message(url_path: str | None) -> str:
    """Explain a dashboard with no stored config, naming the target.

    Omitting url_path addresses the built-in Overview, which is not the dashboard Home Assistant
    opens by default, so the message says so and names the call that finds that one.
    """
    if url_path is None:
        return (
            "The built-in Overview (no url_path was given) has no stored config (it is "
            "auto-generated). It is not necessarily the dashboard Home Assistant opens by default: "
            "call list_dashboards, which names that one as default_dashboard, and pass its "
            "url_path. Use set_dashboard_config only to store a layout for the Overview itself."
        )
    return (
        f"Dashboard {url_path!r} has no stored config (it is auto-generated). "
        "Use set_dashboard_config to store a layout first."
    )


def _scrub_layout(
    config: Any, access_key: AccessKeyRecord, hass: HomeAssistant, *,
    entity_domains: frozenset[str] | None = None,
) -> tuple[Any, list[dict]]:
    """A layout scrubbed to this key's scope, plus a warning per truncated subtree.

    A subtree past the dashboard depth bound becomes the placeholder every write path refuses. With
    entity_domains, hidden IDs inside strings are redacted too.
    """
    # Layouts nest far deeper than service responses, and a placeholder is never a silently empty
    # container. Tokens outside entity_domains, such as a button-card template's entity.state, are
    # not IDs and stay.
    truncated: list[list] = []
    scrubbed = filter_service_response(
        config, access_key, hass, max_depth=DASHBOARD_SCRUB_MAX_DEPTH, truncated=truncated,
    )

    def text(node: Any) -> Any:
        if isinstance(node, str):
            return redact_inaccessible_entity_ids_in_text(
                node, access_key, hass, sentinel=REDACTION_SENTINEL, domains=entity_domains)
        if isinstance(node, list):
            return [text(item) for item in node]
        if isinstance(node, dict):
            return {key: text(item) for key, item in node.items()}
        return node

    problem = f"is nested more than {DASHBOARD_SCRUB_MAX_DEPTH} levels deep, so it was replaced with {REDACTION_SENTINEL!r}"
    return (scrubbed if entity_domains is None else text(scrubbed)), [{"path": path, "problem": problem} for path in truncated]


def _yaml_dashboard_message(url_path: str | None, filename: str | None) -> str:
    """Why a YAML-mode layout is withheld, and where its unresolved source is."""
    name = "The default dashboard" if url_path is None else f"Dashboard {url_path!r}"
    source = f"its file {filename!r}" if filename else "its YAML file"
    return (
        f"{name} is YAML-mode. Home Assistant resolves !secret values when it loads one, so Phoenix "
        f"does not return its layout. Read {source} with get_yaml_config instead, which keeps !secret "
        "references unresolved; YAML-mode dashboards cannot be written through the dashboard tools."
    )


def _bounded_warnings(warnings: list[dict]) -> dict:
    """The first warnings and a count of the rest, or nothing when there are none."""
    if not warnings:
        return {}
    body: dict[str, Any] = {"warnings": warnings[:DASHBOARD_SEARCH_MAX_WARNINGS]}
    if len(warnings) > DASHBOARD_SEARCH_MAX_WARNINGS:
        body["more_warnings"] = len(warnings) - DASHBOARD_SEARCH_MAX_WARNINGS
    return body


async def _tool_get_dashboard_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read a dashboard's view/card layout or one part of it, or search its cards, scrubbed to scope."""
    tool = "get_dashboard_config"
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", tool
    args, error = handler_arguments(tool, args)
    if error:
        return _tool_error(error), "invalid_request", tool
    refusal = _url_path_refusal(args, tool)
    if refusal is not None:
        return refusal
    url_path = str(args.get("url_path") or "").strip() or None
    criteria, error = parse_criteria(args)
    if error:
        return _tool_error(error), "invalid_request", tool
    all_dashboards = args.get("all_dashboards")
    if all_dashboards is not None and not isinstance(all_dashboards, bool):
        return _tool_error("all_dashboards must be a boolean."), "invalid_request", tool
    if all_dashboards and url_path is not None:
        return _tool_error("Pass url_path to search one dashboard or all_dashboards to search every one, not both."), "invalid_request", tool
    if all_dashboards and criteria is None:
        return _tool_error(
            "all_dashboards searches every dashboard, so give at least one of query, entity_id, card_type, heading or view."
        ), "invalid_request", tool
    # An empty path, like a blank criterion, is one the model left out.
    path = None if args.get("path") == [] else args.get("path")
    if path is not None and criteria is not None:
        return _tool_error(
            "Pass path to read one part of the layout, or search criteria to find cards, not both."), "invalid_request", tool
    if criteria is not None:
        return await _search_dashboards(criteria, url_path, bool(all_dashboards), access_key, hass)
    try:
        config = await async_get_lovelace_config(hass, url_path, storage_only=True)
    except WsYamlDashboardError as exc:
        return _tool_error(_yaml_dashboard_message(url_path, exc.filename)), "invalid_request", tool
    except WsDispatchError as exc:
        return _tool_error(f"Could not read dashboard: {exc}"), "invalid_request", tool
    if config is None:
        return _tool_error(_no_stored_config_message(url_path)), "not_found", f"dashboard:{url_path or 'lovelace'}"
    redacted, warnings = _scrub_layout(config, access_key, hass, entity_domains=instance_entity_domains(hass))
    part: dict[str, Any] = {}
    if path is not None:
        # Resolved on the scrubbed layout, so a key hidden from this access key reads as missing.
        container, key, reason = resolve_json_path(redacted, path)
        if reason is None and isinstance(container, dict) and key not in container:
            reason = f"{_patch_path_label(path)} does not exist."
        if reason is not None:
            return _tool_error(reason), "invalid_request", tool
        part, redacted = {"path": path}, container[key]
        warnings = [warning for warning in warnings if warning["path"][:len(path)] == path]
    # content_hash is over the RAW (unredacted) config the executor re-reads, so
    # redaction of the returned config does not affect the optimistic-lock guard.
    return _tool_success(json.dumps({
        "url_path": url_path, **part, "config": redacted, "content_hash": content_hash(config),
        **_bounded_warnings(warnings),
    }, default=str)), "allowed", f"dashboard:{url_path or 'lovelace'}"


async def _search_dashboards(
    criteria: Criteria, url_path: str | None, all_dashboards: bool,
    access_key: AccessKeyRecord, hass: HomeAssistant,
) -> tuple[dict, str, str]:
    """Search one dashboard, or every stored one, without claiming coverage it lacks.

    One dashboard keeps the ordinary read's refusals. Across dashboards, each
    one that could not be searched is named in not_searched instead.
    """
    tool = "get_dashboard_config"
    targets: list[tuple[str | None, Any]] = [(url_path, None)]
    not_searched: list[dict] = []
    if all_dashboards:
        try:
            listed = await async_ws_command(hass, "lovelace/dashboards/list", {})
        except WsDispatchError as exc:
            listed = []
            not_searched.append({"reason": f"the dashboard list could not be read, so only the default dashboard was searched: {exc}"})
        targets += [(row["url_path"], row.get("title")) for row in listed if isinstance(listed, list)
                    and isinstance(row, dict) and isinstance(row.get("url_path"), str) and row["url_path"]]
    dashboards: list[dict] = []
    warnings: list[dict] = []
    total = returned = 0
    domains = instance_entity_domains(hass)
    for target, title in targets:
        try:
            config = await async_get_lovelace_config(hass, target, storage_only=True)
        except WsYamlDashboardError as exc:
            if not all_dashboards:
                return _tool_error(_yaml_dashboard_message(target, exc.filename)), "invalid_request", tool
            not_searched.append({"url_path": target, "reason": _yaml_dashboard_message(target, exc.filename)})
            continue
        except WsDispatchError as exc:
            if not all_dashboards:
                return _tool_error(f"Could not read dashboard: {exc}"), "invalid_request", tool
            not_searched.append({"url_path": target, "reason": f"could not be read: {exc}"})
            continue
        if config is None:
            if not all_dashboards:
                return _tool_error(_no_stored_config_message(target)), "not_found", f"dashboard:{target or 'lovelace'}"
            not_searched.append({"url_path": target, "reason": "auto-generated, so it stores no cards"})
            continue
        scrubbed, problems = _scrub_layout(config, access_key, hass, entity_domains=domains)
        matches, shape_problems = search_layout(scrubbed, criteria, domains)
        kept = matches[:max(DASHBOARD_SEARCH_MAX_MATCHES - returned, 0)]
        total += len(matches)
        returned += len(kept)
        entry: dict[str, Any] = {"url_path": target}
        if isinstance(title, str) and title:
            entry["title"] = title
        entry.update(content_hash=content_hash(config), match_count=len(matches), matches=kept)
        dashboards.append(entry)
        warnings += [{"url_path": target, **problem} if all_dashboards else problem
                     for problem in problems + shape_problems]
    body: dict[str, Any] = {}
    if not all_dashboards:
        body.update(url_path=url_path, content_hash=dashboards[0]["content_hash"])
    body.update(match_count=total, truncated=returned < total, dashboards=dashboards)
    if not_searched:
        body["not_searched"] = not_searched
    body.update(_bounded_warnings(warnings))
    return _tool_success(json.dumps(body, default=str)), "allowed", (
        "dashboards" if all_dashboards else f"dashboard:{url_path or 'lovelace'}"
    )


def _review_json(value: Any) -> str:
    """A layout part as the reviewing administrator reads it: as stored, masking only what signs someone in.

    No agent or model is given it. A credential no longer matches once encoded or cut, so it is masked first.
    """
    return _truncate(json.dumps(scrub_sign_in_structure(value), indent=2, default=str))


async def _build_diff_set_dashboard_config(args: dict, hass: HomeAssistant, *, reviewed: Any = _UNREAD) -> dict:
    config = dict_arg(args.get("config"))
    url_path = str(args.get("url_path") or "").strip() or None
    label = url_path or "(default dashboard)"
    views = config.get("views")
    before = None
    try:
        current = reviewed if reviewed is not _UNREAD else await async_get_lovelace_config(
            hass, url_path, storage_only=True)
        if current is not None:
            before = _review_json(current)
    except WsDashboardNotFoundError:
        pass  # a new dashboard has no before
    except WsYamlDashboardError:
        pass  # a YAML-mode layout carries resolved secrets; the tool refuses it before gating
    except Exception as exc:  # diagnostic only; the tool refused an unreadable one before gating
        log_fail_open(_LOGGER, "the approval diff of a dashboard has no before side", exc)
    return {
        "kind": "yaml_diff",
        **_summary("set_dashboard_config", label=label),
        "target": {"type": "dashboard", "id": url_path, "label": label},
        "before": before,
        "after": _review_json(config),
        "preview": {"url_path": url_path, "views": len(views) if isinstance(views, list) else None},
    }


def _url_path_refusal(args: dict, tool_name: str) -> tuple[dict, str, str] | None:
    """Refuse a non-string url_path rather than let it select the default dashboard."""
    value = args.get("url_path")
    if value is None or isinstance(value, str):
        return None
    return _tool_error("url_path must be a string; omit it only for the built-in Overview."), "invalid_request", tool_name


def _dashboard_write_precheck(args: dict, tool_name: str) -> tuple[dict, str, str] | None:
    """Pre-gate validation for dashboard writes; None means OK to proceed.

    Checks config is an object and refuses a lossy read's redaction placeholder. The executor
    re-validates both at apply time.
    """
    refusal = _url_path_refusal(args, tool_name)
    if refusal is not None:
        return refusal
    config = args.get("config")
    if not isinstance(config, dict):
        return _tool_error("config must be an object."), "invalid_request", tool_name
    if shape := _layout_shape_reason(config):
        return _tool_error(shape), "invalid_request", tool_name
    offender = redaction_sentinel_path(config)
    if offender is not None:
        where = _patch_path_label(offender) if offender else "config"
        return (
            _tool_error(
                f"config contains the redaction placeholder {REDACTION_SENTINEL!r} at {where}. "
                "get_dashboard_config substitutes that placeholder for an entity this access key "
                "cannot resolve, so writing the full layout back would replace real "
                "configuration with it. Use patch_dashboard for a single value, or the "
                "individual card tools for a card change whose payload contains no "
                "redaction placeholders."
            ),
            "invalid_request", tool_name,
        )
    return None


# Where an agent finds the content_hash a layout write needs.
_LAYOUT_HASH_SOURCE = "a get_dashboard_config search or read of this dashboard, or from your last write to it"


async def _tool_set_dashboard_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: replace a dashboard's view/card layout (Confirm-gated)."""
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", "set_dashboard_config"
    args, error = handler_arguments("set_dashboard_config", args)
    if error:
        return _tool_refused_before_write(error), "invalid_request", "set_dashboard_config"
    pre = _dashboard_write_precheck(args, "set_dashboard_config")
    if pre is not None:
        return pre
    url_path = str(args.get("url_path") or "").strip() or None
    try:
        current = await async_get_lovelace_config(hass, url_path, storage_only=True)
    except WsDashboardNotFoundError:
        current = None  # genuinely absent: any expected_hash conflicts
    except WsYamlDashboardError as exc:
        return _tool_error(_yaml_dashboard_message(url_path, exc.filename)), "invalid_request", "set_dashboard_config"
    except WsDispatchError as exc:
        # An unreadable lovelace must not be mistaken for an absent dashboard:
        # the CAS guard would pass against a phantom None, and the approval
        # would present the replacement as a new dashboard.
        return _tool_error(
            f"Could not read dashboard: {exc}"
        ), "invalid_request", "set_dashboard_config"
    # A dashboard's first stored layout has nothing to have read; any hash sent for it conflicts.
    if current is not None and (missing := _missing_expected_hash(args, "set_dashboard_config", _LAYOUT_HASH_SOURCE)):
        return missing
    if args.get("expected_hash"):
        conflict = _cas_conflict(args.get("expected_hash"), current, "set_dashboard_config")
        if conflict is not None:
            return conflict
    if refusal := await _dashboard_template_refusal(args.get("config"), current, hass, data, "set_dashboard_config"):
        return refusal
    args = _bind_reviewed(args, current)
    active = _active_content(args.get("config"), current)
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name="set_dashboard_config", args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(
            lambda: _build_diff_set_dashboard_config(args, hass, reviewed=current), active),
        review=bool(active),
    )
    if blocked is not None:
        return blocked
    return await _execute_set_dashboard_config(args, access_key, hass, data)


@write_boundary
async def _execute_set_dashboard_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    pre = _dashboard_write_precheck(args, "set_dashboard_config")
    if pre is not None:
        return pre
    config = dict_arg(args.get("config"))
    url_path = str(args.get("url_path") or "").strip() or None
    resource_id = url_path or "lovelace"
    try:
        before = await async_get_lovelace_config(hass, url_path, storage_only=True)
    except WsDashboardNotFoundError:
        before = None  # creating a dashboard config that does not exist yet
    except WsYamlDashboardError as exc:
        return _tool_error(_yaml_dashboard_message(url_path, exc.filename)), "invalid_request", "set_dashboard_config"
    except WsDispatchError as exc:
        # Not absence: writing now would record a phantom "create" and lose the
        # real prior layout from version history.
        return _tool_error(
            f"Could not read dashboard: {exc}"
        ), "invalid_request", "set_dashboard_config"
    # Optimistic-concurrency guard at apply time: catches a change made during the
    # read/approve window (an absent dashboard is None, so any expected_hash conflicts).
    conflict = (_reviewed_conflict(args, before, "set_dashboard_config")
                or _cas_conflict(args.get("expected_hash"), before, "set_dashboard_config"))
    if conflict is not None:
        return conflict
    recovery_receipt: dict[str, str] = {}
    recovery_result = await _recoverable_dashboard_save(
        url_path=url_path, before=before, after=config, access_key=access_key, hass=hass, data=data, recovery_id_out=recovery_receipt,
    )
    if recovery_result is not None:
        return recovery_result
    await _record_version(
        data, access_key, resource_type="dashboard", resource_id=resource_id,
        action="edit" if before is not None else "create",
        before=before, after=config, alias=url_path or "(default)",
    )
    # The saved layout is read back before this point; a mismatch returns status partial instead.
    body: dict[str, Any] = {"url_path": url_path, "saved": True, "verified": True,
                            "content_hash": content_hash(config), **recovery_receipt}
    warnings = await _card_warnings(config, data, hass)
    if warnings:
        body["warnings"] = warnings
    return _tool_success(json.dumps(body, default=str)), "allowed", f"dashboard:{resource_id}"


def _card_index_ok(value: Any) -> TypeGuard[int]:
    """TypeGuard for a real int index (bool subclasses int and must not pass)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _layout_shape_reason(config: Any) -> str | None:
    """Refuse a layout the dashboard frontend could not render.

    HA stores any shape, but the frontend iterates views, cards, sections and badges as lists, so an
    object there blanks the dashboard. Only the resulting layout is judged.
    """
    def cards_reason(cards: Any, where: str, depth: int) -> str | None:
        if not isinstance(cards, list):
            return f"{where} must be a list"
        for index, card in enumerate(cards):
            if depth < LAYOUT_SHAPE_MAX_DEPTH and isinstance(card, dict):
                if "cards" in card and (reason := cards_reason(card["cards"], f"{where}[{index}].cards", depth + 1)):
                    return reason
                if "card" in card and not isinstance(card["card"], dict):
                    return f"{where}[{index}].card must be an object"
        return None

    def reason() -> str | None:
        if not isinstance(config, dict) or "views" not in config:
            return None
        views = config["views"]
        if not isinstance(views, list):
            return "views must be a list"
        for vi, view in enumerate(views):
            if not isinstance(view, dict):
                return f"views[{vi}] must be an object"
            for key in ("sections", "badges"):
                if key in view and not isinstance(view[key], list):
                    return f"views[{vi}].{key} must be a list"
            if "cards" in view and (found := cards_reason(view["cards"], f"views[{vi}].cards", 0)):
                return found
            for si, section in enumerate(view.get("sections") or []):
                if not isinstance(section, dict):
                    return f"views[{vi}].sections[{si}] must be an object"
                if "cards" in section and (found := cards_reason(section["cards"], f"views[{vi}].sections[{si}].cards", 0)):
                    return found
        return None

    found = reason()
    return None if found is None else (
        f"The resulting dashboard would not render: {found}. Dashboards list their views, sections, "
        "badges and cards in arrays; nothing was written.")


def _card_shape_reason(card: Any) -> str | None:
    """Cheap structural check on an agent's card config, refusing the redaction placeholder."""
    # A card copied from a scrubbed read can carry the placeholder, and writing it would replace
    # real configuration.
    if not isinstance(card, dict) or not isinstance(card.get("type"), str) or not card["type"]:
        return "card must be an object with a non-empty type."
    return _placeholder_reason("card", redaction_sentinel_path(card))


def _placeholder_reason(name: str, offender: list | None) -> str | None:
    """Refuse a value carrying the placeholder a scrubbed dashboard read substitutes."""
    if offender is None:
        return None
    where = _patch_path_label(offender) if offender else name
    return (
        f"{name} contains the redaction placeholder {REDACTION_SENTINEL!r} at {where}. "
        "That placeholder is what a read substitutes for an entity this access key cannot "
        "resolve (out of scope, or one that no longer exists) or for content nested too deep "
        "to return, so writing it back would replace real configuration with the placeholder. "
        f"Send the intended {name} instead."
    )


def _resolve_dashboard_cards(
    config: dict, view_index: Any, section_index: Any
) -> tuple[list | None, str | None]:
    """Locate the cards list addressed by view_index (+ section_index).

    Returns (cards, None) or (None, reason). Callers pass a deep copy, because an absent cards list
    is created on the target, which is a mutation.
    """
    if "strategy" in config:
        return None, "This dashboard is strategy-generated; it has no editable card list."
    views = config.get("views")
    if not isinstance(views, list) or not views:
        return None, "This dashboard has no views."
    if not _card_index_ok(view_index) or not 0 <= view_index < len(views):
        return None, f"view_index must be an integer in 0..{len(views) - 1}."
    view = views[view_index]
    if not isinstance(view, dict):
        return None, "The target view is not a mapping."
    if "strategy" in view:
        return None, "The target view is strategy-generated; it has no editable card list."
    sections = view.get("sections")
    if isinstance(sections, list):
        if section_index is None:
            return None, f"View {view_index} uses sections; pass section_index (0..{len(sections) - 1})."
        if not _card_index_ok(section_index) or not 0 <= section_index < len(sections):
            return None, f"section_index must be an integer in 0..{len(sections) - 1}."
        section = sections[section_index]
        if not isinstance(section, dict):
            return None, "The target section is not a mapping."
        # The frontend replaces a strategy section's stored fields with the
        # generated config, so a card stored there would never show.
        if "strategy" in section:
            return None, "The target section is strategy-generated; it has no editable card list."
        cards = section.setdefault("cards", [])
    else:
        if section_index is not None:
            return None, f"View {view_index} has no sections; omit section_index."
        cards = view.setdefault("cards", [])
    if not isinstance(cards, list):
        return None, "The target view's cards entry is not a list."
    return cards, None


def _apply_dashboard_card_op(
    config: dict, op: str, args: dict
) -> tuple[dict | None, Any, str | None]:
    """Apply one card-level op ("add" | "edit" | "delete") to a copy of config.

    Returns (new_config, prior_card, None) or (None, None, reason); prior_card is what an edit or
    delete displaced. Never mutates the live lovelace object.
    """
    new_config = copy.deepcopy(config)
    cards, reason = _resolve_dashboard_cards(new_config, args.get("view_index"), args.get("section_index"))
    if cards is None:
        return None, None, reason
    if op == "add":
        card = args.get("card")
        reason = _card_shape_reason(card)
        if reason is not None:
            return None, None, reason
        position = args.get("position")
        if position is None:
            cards.append(card)
        else:
            if not _card_index_ok(position) or not 0 <= position <= len(cards):
                return None, None, f"position must be an integer in 0..{len(cards)}."
            cards.insert(position, card)
        if shape := _layout_shape_reason(new_config):
            return None, None, shape
        return new_config, None, None
    card_index = args.get("card_index")
    if not _card_index_ok(card_index) or not 0 <= card_index < len(cards):
        if not cards:
            return None, None, "The target card list is empty."
        return None, None, f"card_index must be an integer in 0..{len(cards) - 1}."
    prior = cards[card_index]
    if op == "edit":
        card = args.get("card")
        reason = _card_shape_reason(card)
        if reason is not None:
            return None, None, reason
        cards[card_index] = card
    else:
        cards.pop(card_index)
    if shape := _layout_shape_reason(new_config):
        return None, None, shape
    return new_config, prior, None


async def _dashboard_card_current(
    args: dict, hass: HomeAssistant, tool_name: str
) -> dict | tuple[dict, str, str]:
    """Read the target dashboard's current stored config for a card-level op.

    Returns the config dict, or the tool error tuple. An auto-generated dashboard steers to
    set_dashboard_config, and a stale expected_hash is refused, except in an approved run: that op
    is bound to what its review showed, so other cards changed meanwhile leave it valid. Used pre-gate
    and by executors.
    """
    refusal = _url_path_refusal(args, tool_name)
    if refusal is not None:
        return refusal
    url_path = str(args.get("url_path") or "").strip() or None
    try:
        current = await async_get_lovelace_config(hass, url_path, storage_only=True)
    except WsYamlDashboardError as exc:
        return _tool_error(_yaml_dashboard_message(url_path, exc.filename)), "invalid_request", tool_name
    except WsDispatchError as exc:
        return _tool_error(f"Could not read dashboard: {exc}"), "invalid_request", tool_name
    if not isinstance(current, dict):
        return (
            _tool_error(_no_stored_config_message(url_path)),
            "invalid_request", tool_name,
        )
    conflict = None if _approved_exec_ctx.get() else _cas_conflict(args.get("expected_hash"), current, tool_name)
    if conflict is not None:
        return conflict
    return current


def _reviewed_card_target(config: dict, op: str, args: dict, count: int | None = None) -> Any:
    """What a card op's review shows of the layout: the addressed card, or for an add its card list.

    An add with ``count`` takes only that many leading cards, so cards appended after the review do
    not count. None when the address no longer resolves or the list is shorter than ``count``.
    """
    cards, _ = _resolve_dashboard_cards(copy.deepcopy(config), args.get("view_index"), args.get("section_index"))
    if cards is None:
        return None
    if op == "add":
        if count is None:
            return {"cards": cards}
        return {"cards": cards[:count]} if count <= len(cards) else None
    index = args.get("card_index")
    return {"card": cards[index]} if _card_index_ok(index) and 0 <= index < len(cards) else None


# An add's binding is "<card count at review>:<hash of those cards>": the cards the review showed
# must still lead the list in the same order, while cards appended since leave it valid, so queued
# adds to one list do not refuse each other.
_ADD_BINDING_RE = re.compile(r"(\d{1,9}):(.+)", re.S)


def _bind_card_op(args: dict, config: dict, op: str) -> dict:
    """Return args bound to what the card op's review shows, replacing any caller-supplied value."""
    reviewed = _reviewed_card_target(config, op, args)
    bound = _bind_reviewed(args, reviewed)
    if op == "add" and isinstance(reviewed, dict):
        bound[APPROVAL_REVIEWED_HASH_KEY] = f"{len(reviewed['cards'])}:{bound[APPROVAL_REVIEWED_HASH_KEY]}"
    return bound


def _card_op_conflict(args: dict, config: dict, op: str, tool_name: str) -> tuple[dict, str, str] | None:
    """Refuse a card op whose reviewed card, or an add's reviewed leading cards, changed or moved."""
    bound = args.get(APPROVAL_REVIEWED_HASH_KEY)
    if op == "add" and isinstance(bound, str) and (match := _ADD_BINDING_RE.fullmatch(bound)):
        reviewed = _reviewed_card_target(config, op, args, int(match.group(1)))
        return _reviewed_conflict({**args, APPROVAL_REVIEWED_HASH_KEY: match.group(2)}, reviewed, tool_name)
    return _reviewed_conflict(args, _reviewed_card_target(config, op, args), tool_name)


# Version-summary key per card op, so the Changes tab's "added/edited/deleted"
# verb is translatable rather than an English word spliced in at record time.
_CARD_OP_VERSION_KEYS = {"add": "card.added", "edit": "card.edited", "delete": "card.deleted"}


# The custom cards that take templates from the dashboard, each with the option naming them. DashboardPreview.tsx keeps the same list.
_DASHBOARD_TEMPLATE_KEYS = {
    "custom:button-card": "template",
    "custom:apexcharts-card": "config_templates",
    "custom:decluttering-card": "template",
    "custom:streamline-card": "template",
}


def _reads_dashboard_template(node: Any) -> bool:
    """Whether a card is, or holds, one naming a template its dashboard stores, as the panel's preview decides."""
    if isinstance(node, list):
        return any(_reads_dashboard_template(item) for item in node)
    if not isinstance(node, dict):
        return False
    card_type = node.get("type")
    key = _DASHBOARD_TEMPLATE_KEYS.get(card_type) if isinstance(card_type, str) else None
    if key is not None and node.get(key):
        return True
    return any(_reads_dashboard_template(value) for value in node.values())


def _card_preview(cards: list[dict], other_changes: int = 0) -> dict:
    """What Review draws of a card change: the cards' path, before and after, masked as _review_json does.

    Each card also comes with its number of changes. Cards past the bounds are left to the diff;
    not_drawn counts the changes no kept card shows. card_drawing is present when Review can draw a
    card, which it never does for one holding Jinja or naming a dashboard template.
    """
    kept: list[dict] = []
    size = 0
    for card in cards:
        shown = scrub_sign_in_structure({key: card[key] for key in ("path", "before", "after")})
        size_with = size + len(json.dumps(shown, default=str))
        if len(kept) >= DASHBOARD_PREVIEW_MAX_CARDS or size_with > DASHBOARD_PREVIEW_MAX_CHARS:
            other_changes += card["changes"]
            continue
        size = size_with
        kept.append(shown)
    preview: dict[str, Any] = {"cards": kept} if kept else {}
    if cards and other_changes:
        preview["not_drawn"] = other_changes
    if any(isinstance(side, dict) and not is_template(json.dumps(side, default=str))
           and not _reads_dashboard_template(side)
           for card in kept for side in (card["before"], card["after"])):
        preview["card_drawing"] = True
    return preview


async def _build_diff_dashboard_card(args: dict, op: str, hass: HomeAssistant, *, reviewed: Any = _UNREAD) -> dict:
    url_path = str(args.get("url_path") or "").strip() or None
    label = url_path or "(default dashboard)"
    view_index = args.get("view_index")
    section_index = args.get("section_index")
    raw_card = args.get("card")
    # None, not {}: a delete op has no card, and the diff must show no `after`.
    card = raw_card if isinstance(raw_card, dict) else None
    prior = None
    index = args.get("card_index") if op != "add" else args.get("position")
    try:
        current = reviewed if reviewed is not _UNREAD else await async_get_lovelace_config(
            hass, url_path, storage_only=True)
        if isinstance(current, dict):
            _, prior, _ = _apply_dashboard_card_op(current, op, args)
            if op == "add" and index is None and (target := _reviewed_card_target(current, op, args)):
                index = len(target["cards"])
    except WsYamlDashboardError:
        pass  # a YAML-mode layout carries resolved secrets; the precheck refuses it
    except Exception as exc:  # diagnostic only; the precheck already validated
        log_fail_open(_LOGGER, "the approval diff of a dashboard card has no before side", exc)
    card_type = (card or {}).get("type") if op != "delete" else (prior or {}).get("type") if isinstance(prior, dict) else None
    _card_key = f"dashboard_card.{op}" + (".section" if section_index is not None else "")
    _card_params: dict[str, Any] = {"label": label, "view_index": view_index}
    if section_index is not None:
        _card_params["section_index"] = section_index
    if op == "add":
        _card_params["card_type"] = card_type or "card"
    else:
        _card_params["card_index"] = args.get("card_index")
    preview: dict[str, Any] = {"url_path": url_path, "view_index": view_index}
    if section_index is not None:
        preview["section_index"] = section_index
    if op == "add":
        preview["position"] = args.get("position") if args.get("position") is not None else "append"
    else:
        preview["card_index"] = args.get("card_index")
    if card_type:
        preview["card_type"] = card_type
    path = ["views", view_index, *(["sections", section_index] if section_index is not None else []), "cards", index]
    preview.update(_card_preview([{"path": _patch_path_label(path), "before": prior, "after": card, "changes": 1}]))
    return {
        "kind": "yaml_diff",
        **_summary(_card_key, **_card_params),
        "target": {"type": "dashboard", "id": url_path, "label": label},
        "before": _review_json(prior) if prior is not None else None,
        "after": _review_json(card) if card is not None else None,
        "preview": preview,
    }


async def _tool_dashboard_card(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None, *, op: str, tool_name: str,
) -> tuple[dict, str, str]:
    """MCP tool: add, edit or delete one dashboard card (Confirm-gated).

    The full op is validated pre-gate against the current layout; the executor re-reads and
    re-validates at apply time.
    """
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool_name
    args, error = handler_arguments(tool_name, args)
    if error:
        return _tool_refused_before_write(error), "invalid_request", tool_name
    if missing := _missing_expected_hash(args, tool_name, _LAYOUT_HASH_SOURCE):
        return missing
    current = await _dashboard_card_current(args, hass, tool_name)
    if isinstance(current, tuple):
        return current
    new_config, _, reason = _apply_dashboard_card_op(current, op, args)
    if reason is not None:
        return _tool_error(reason), "invalid_request", tool_name
    if refusal := await _dashboard_template_refusal(new_config, current, hass, data, tool_name):
        return refusal
    args = _bind_card_op(args, current, op)
    active = _active_content(new_config, current)
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name=tool_name, args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(
            lambda: _build_diff_dashboard_card(args, op, hass, reviewed=current), active),
        review=bool(active),
    )
    if blocked is not None:
        return blocked
    return await _execute_dashboard_card(args, op, tool_name, access_key, hass, data)


async def _execute_dashboard_card(
    args: dict, op: str, tool_name: str, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    current = await _dashboard_card_current(args, hass, tool_name)
    if isinstance(current, tuple):
        return current
    # The card the review showed must still sit at that index, and the cards an add's review showed
    # must still lead its list, or an approved op would act on a card nobody reviewed.
    stale = _card_op_conflict(args, current, op, tool_name)
    if stale is not None:
        return stale
    new_config, prior, reason = _apply_dashboard_card_op(current, op, args)
    if reason is not None or new_config is None:
        return _tool_error(reason or "Invalid card operation."), "invalid_request", tool_name
    url_path = str(args.get("url_path") or "").strip() or None
    resource_id = url_path or "lovelace"
    recovery_receipt: dict[str, str] = {}
    recovery_result = await _recoverable_dashboard_save(
        url_path=url_path, before=current, after=new_config, access_key=access_key, hass=hass, data=data, recovery_id_out=recovery_receipt,
    )
    if recovery_result is not None:
        return recovery_result
    # The version record's full layout snapshot cannot say WHICH card moved, so
    # the summary carries the op context for the Changes list.
    raw_card = args.get("card")
    # None, not {}: a delete op has no card, and the diff must show no `after`.
    card = raw_card if isinstance(raw_card, dict) else None
    # A delete can remove a junk entry that is not an object.
    card_type = (card or (prior if isinstance(prior, dict) else None) or {}).get("type")
    subject = card_type or "card"
    # The English `where` and `subject` are the stored record. The indices and
    # card type travel as their own params so the panel can rebuild the location
    # from the translated loc.* parts instead of showing this English.
    location: dict[str, Any] = {"view_index": args.get("view_index")}
    parts = [_version_summary("loc.view", index=args.get("view_index"))["summary"]]
    if args.get("section_index") is not None:
        location["section_index"] = args.get("section_index")
        parts.append(_version_summary("loc.section", index=args.get("section_index"))["summary"])
    if op != "add":
        location["card_index"] = args.get("card_index")
        parts.append(_version_summary("loc.card", index=args.get("card_index"))["summary"])
    if isinstance(card_type, str) and card_type:
        location["card_type"] = card_type
    await _record_version(
        data, access_key, resource_type="dashboard", resource_id=resource_id,
        action="edit", before=current, after=new_config, alias=url_path or "(default)",
        summary=_version_summary(
            _CARD_OP_VERSION_KEYS[op], subject=subject, where=", ".join(str(x) for x in parts),
            **location,
        ),
    )
    body: dict[str, Any] = {
        "url_path": url_path, "saved": True, "verified": True, **recovery_receipt, "op": op,
        "view_index": args.get("view_index"),
        # Unlike a whole-blob replace (which must be re-read and merged after a
        # conflict), a card op is structural, so the resulting layout's hash is
        # safe to hand back: the agent can chain further card ops on this
        # dashboard without another read.
        "content_hash": content_hash(new_config),
    }
    if args.get("section_index") is not None:
        body["section_index"] = args.get("section_index")
    # Emitted only when non-empty. A delete names no new card, so only add/edit can warn.
    warnings = await _card_warnings(args.get("card"), data, hass) if op in ("add", "edit") else []
    if warnings:
        body["warnings"] = warnings
    return _tool_success(json.dumps(body, default=str)), "allowed", f"dashboard:{resource_id}"


@write_boundary
async def _execute_add_dashboard_card(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    return await _execute_dashboard_card(args, "add", "add_dashboard_card", access_key, hass, data)


@write_boundary
async def _execute_edit_dashboard_card(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    return await _execute_dashboard_card(args, "edit", "edit_dashboard_card", access_key, hass, data)


@write_boundary
async def _execute_delete_dashboard_card(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    return await _execute_dashboard_card(args, "delete", "delete_dashboard_card", access_key, hass, data)


_PATCH_OPS = ("set", "append", "remove")


def _patch_path_label(path: Any) -> str:
    """Render a path as `views[0].badges[4].entity` for a human reading a diff."""
    if not isinstance(path, list) or not path:
        return "(no path)"
    out = ""
    for segment in path:
        if isinstance(segment, int) and not isinstance(segment, bool):
            out += f"[{segment}]"
        elif out:
            out += f".{segment}"
        else:
            out = str(segment)
    return out


def _patch_op_arg(args: dict) -> str:
    """The requested op, defaulting to set. Never raises on a wrong-shaped value."""
    op = str_arg(args.get("op")).strip().lower()
    return op if op in _PATCH_OPS else "set"


def _apply_one_patch(config: dict, change: dict) -> tuple[Any, str | None]:
    """Apply one path-addressed change in place; returns (prior_value, reason).

    prior_value is None for an append and for a set adding a mapping key. Only set may name a
    missing key. Never called on the live lovelace object.
    """
    op = _patch_op_arg(change)
    path = change.get("path")
    container, key, reason = resolve_json_path(config, path)
    if reason is not None:
        return None, reason
    if op != "set" and isinstance(container, dict) and key not in container:
        return None, f"{_patch_path_label(path)} does not exist."
    if op == "remove":
        prior = container[key]
        if isinstance(container, list):
            container.pop(key)
        else:
            del container[key]
        return prior, None
    if "value" not in change:
        return None, f"value is required for op '{op}'."
    # A copy: a later change may edit inside this value, which must leave the request itself unchanged.
    value = copy.deepcopy(change["value"])
    # The caller's own value is the ONLY thing that can introduce a sentinel here:
    # every other byte of the layout is untouched because it was never resent,
    # which is the entire reason this tool exists.
    if (reason := _placeholder_reason("value", redaction_sentinel_path(value))) is not None:
        return None, reason
    if op == "append":
        target = container[key]
        if not isinstance(target, list):
            return None, f"op 'append' requires the path to address a list; {_patch_path_label(path)} is not one."
        target.append(value)
        return None, None
    prior = container.get(key) if isinstance(container, dict) else container[key]
    container[key] = value
    return prior, None


def _apply_dashboard_patch(config: dict, args: dict) -> tuple[dict | None, list[Any], str | None]:
    """Apply every change, in order, to a copy of config, or none of them.

    Each path addresses the layout as left by the changes before it. Returns (new_config, priors,
    None) or (None, [], reason naming the failing change).
    """
    # Deep-copies first because async_get_lovelace_config can hand back the integration's live
    # object.
    changes = args.get("changes")
    if not isinstance(changes, list) or not changes:
        return None, [], "changes must list at least one change."
    new_config = copy.deepcopy(config)
    priors: list[Any] = []
    for index, change in enumerate(changes):
        prior, reason = _apply_one_patch(new_config, change if isinstance(change, dict) else {})
        if reason is not None:
            return None, [], f"changes[{index}]: {reason}" if len(changes) > 1 else reason
        priors.append(prior)
    if shape := _layout_shape_reason(new_config):
        return None, [], shape
    return new_config, priors, None


def _reviewed_patch_target(config: dict, args: dict) -> list | None:
    """What a patch's review shows of the layout: per change, its value and the list items it steps through.

    Each change is read on the layout as left by the changes before it. A change of one view or
    card leaves another's binding untouched, while a reorder or edit under any path changes it.
    None when a change no longer applies.
    """
    changes = args.get("changes")
    if not isinstance(changes, list) or not changes:
        return None
    layout = copy.deepcopy(config)
    witnesses: list[Any] = []
    for change in changes:
        change = change if isinstance(change, dict) else {}
        path = change.get("path")
        container, key, reason = resolve_json_path(layout, path)
        if reason is not None or not isinstance(path, list):
            return None
        node: Any = layout
        stepped: list[Any] = []
        for segment in path[:-1]:
            node = node[segment]
            if isinstance(segment, int):
                stepped.append(node)
        if isinstance(container, list) or key in container:
            witnesses.append({"value": container[key], "stepped": stepped})
        else:
            witnesses.append({"absent": True, "stepped": stepped})
        if _apply_one_patch(layout, change)[1] is not None:
            return None
    return witnesses


# Where a layout keeps its top-level cards, as the start of a patch path.
_CARD_SLOTS: tuple[tuple[Any, ...], ...] = (
    ("views", int, "cards", int), ("views", int, "header", "card"), ("views", int, "sections", int, "cards", int),
)


def _top_card_path(layout: dict, path: list) -> list | None:
    """The start of a patch path that addresses the top-level card it lies at or under, or None.

    A card stored in a view or section that a strategy generates is never shown, so it does not count.
    """
    for slot in _CARD_SLOTS:
        if len(path) < len(slot) or not all(
                isinstance(step, int) if want is int else step == want for step, want in zip(path, slot)):
            continue
        node: Any = layout
        for step in path[:len(slot) - 1]:
            if isinstance(node, dict) and "strategy" in node:
                return None
            node = node[step]
        return None if isinstance(node, dict) and "strategy" in node else path[:len(slot)]
    return None


def _top_cards(layout: dict) -> list[tuple[list, dict]]:
    """Every top-level card object of a layout with its path."""
    found: list[tuple[list, dict]] = []

    def add(cards: Any, at: list) -> None:
        found.extend(([*at, index], card) for index, card in enumerate(cards if isinstance(cards, list) else [])
                     if isinstance(card, dict))

    views = layout.get("views")
    for view_index, view in enumerate(views if isinstance(views, list) else []):
        if not isinstance(view, dict):
            continue
        at = ["views", view_index]
        add(view.get("cards"), [*at, "cards"])
        header = view.get("header")
        if isinstance(header, dict) and isinstance(header.get("card"), dict):
            found.append(([*at, "header", "card"], header["card"]))
        sections = view.get("sections")
        for index, section in enumerate(sections if isinstance(sections, list) else []):
            if isinstance(section, dict):
                add(section.get("cards"), [*at, "sections", index, "cards"])
    return found


def _patched_cards(config: dict, changes: list[dict]) -> tuple[list[dict], int]:
    """The top-level cards a valid patch changes, for _card_preview, and how many changes lie elsewhere.

    Each card is followed as an object, not by its index, which an earlier change can shift. Its path
    is where it is now, or where it will be when the patch adds it. A card inside a view or list the
    patch replaces as a whole belongs to that change, not to the cards.
    """
    layout = copy.deepcopy(config)
    stored = _top_cards(layout)
    rows: list[dict] = []
    elsewhere = 0
    for change in changes:
        path, op = change["path"], _patch_op_arg(change)
        container, key, _ = resolve_json_path(layout, path)
        if op == "append" and _top_card_path(layout, [*path, 0]) == [*path, 0]:
            _apply_one_patch(layout, change)
            rows.append({"path": None, "before": None, "card": container[key][-1], "changes": 1})
            continue
        top = _top_card_path(layout, path)
        if top is None:
            _apply_one_patch(layout, change)
            elsewhere += 1
            continue
        holder, slot, _ = resolve_json_path(layout, top)
        card = holder.get(slot) if isinstance(holder, dict) else holder[slot]
        row = next((row for row in rows if row["card"] is card), None) if isinstance(card, dict) else None
        if row is None:
            origin = next((at for at, known in stored if known is card), None)
            if isinstance(card, dict) and origin is None:
                _apply_one_patch(layout, change)
                elsewhere += 1
                continue
            row = {"path": origin or (top if card is not None else None), "before": copy.deepcopy(card), "changes": 0}
            rows.append(row)
        _apply_one_patch(layout, change)
        row["changes"] += 1
        if len(path) > len(top):
            row["card"] = card
        else:
            row["card"] = None if op == "remove" else holder[slot]
    placed = _top_cards(layout)
    cards: list[dict] = []
    for row in rows:
        after = row["card"]
        now_at = next((at for at, card in placed if card is after), None)
        if not any(isinstance(side, dict) for side in (row["before"], after)) or (after is not None and now_at is None):
            elsewhere += row["changes"]
            continue
        cards.append({"path": _patch_path_label(row["path"] or now_at), "before": row["before"], "after": after,
                      "changes": row["changes"]})
    return cards, elsewhere


def _patch_summary_fields(args: dict, label: str) -> dict:
    """One-change summaries keep their own wording; several are counted."""
    changes = args.get("changes") or []
    if len(changes) == 1:
        return _summary(f"patch_dashboard.{_patch_op_arg(changes[0])}", label=label,
                        path=_patch_path_label(changes[0].get("path")))
    return _summary("patch_dashboard.multi", label=label, count=len(changes))


async def _build_diff_patch_dashboard(args: dict, hass: HomeAssistant, *, reviewed: Any = _UNREAD) -> dict:
    url_path = str_arg(args.get("url_path")).strip() or None
    label = url_path or "(default dashboard)"
    changes = [change for change in args.get("changes") or [] if isinstance(change, dict)]
    priors: list[Any] = []
    drawn: dict[str, Any] = {}
    try:
        current = reviewed if reviewed is not _UNREAD else await async_get_lovelace_config(
            hass, url_path, storage_only=True)
        if isinstance(current, dict):
            patched, priors, _ = _apply_dashboard_patch(current, args)
            if patched is not None:
                drawn = _card_preview(*_patched_cards(current, changes))
    except WsYamlDashboardError:
        pass  # a YAML-mode layout carries resolved secrets; the precheck refuses it
    except Exception as exc:  # diagnostic only; the precheck already validated
        log_fail_open(_LOGGER, "the approval diff of a dashboard patch has no before side", exc)

    def masked(change: dict, value: Any) -> Any:
        # A value on its own has lost the key that says it signs someone in.
        path = change.get("path")
        return REDACTION_SENTINEL if any(signs_in(step, value) for step in path or [] if isinstance(step, str)) else value

    single = len(changes) == 1
    priors = [masked(change, prior) for change, prior in zip(changes, priors)]
    afters = [masked(change, change.get("value")) if _patch_op_arg(change) != "remove" and "value" in change else None
              for change in changes]
    before = (_review_json(priors[0]) if single and priors and priors[0] is not None
              else _review_json([{"path": _patch_path_label(c.get("path")), "before": b} for c, b in zip(changes, priors)])
              if not single and priors else None)
    after = (_review_json(afters[0]) if single and afters[0] is not None
             else _review_json([{"path": _patch_path_label(c.get("path")), "op": _patch_op_arg(c), "value": a}
                          for c, a in zip(changes, afters)]) if not single else None)
    return {
        "kind": "yaml_diff",
        **_patch_summary_fields(args, label),
        "target": {"type": "dashboard", "id": url_path, "label": label},
        "before": before,
        "after": after,
        "preview": {"url_path": url_path, "changes": [
            {"path": _patch_path_label(change.get("path")), "op": _patch_op_arg(change)} for change in changes], **drawn},
    }


async def _tool_patch_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: change one path-addressed value in a dashboard (Confirm-gated).

    Covers what card ops cannot address: view badges, view options, one card field. Validated before
    approval and re-validated at apply time.
    """
    # set_dashboard_config resends the whole layout, and a read of it redacts entities the key
    # cannot resolve, including ghosts, so a dashboard with dead references cannot be written back
    # without persisting placeholders. Patching never resends untouched bytes, so redaction stops
    # being a write barrier.
    tool = "patch_dashboard"
    if effective_cap(access_key, "cap_lovelace_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    args, error = normalize_tool_args(tool, args)
    if error:
        return _tool_error(error), "invalid_request", tool
    if missing := _missing_expected_hash(args, tool, _LAYOUT_HASH_SOURCE):
        return missing
    current = await _dashboard_card_current(args, hass, tool)
    if isinstance(current, tuple):
        return current
    new_config, _, reason = _apply_dashboard_patch(current, args)
    if reason is not None:
        return _tool_error(reason), "invalid_request", tool
    if refusal := await _dashboard_template_refusal(new_config, current, hass, data, tool):
        return refusal
    args = _bind_reviewed(args, _reviewed_patch_target(current, args))
    active = _active_content(new_config, current)
    blocked = await _gate(
        "cap_lovelace_write", access_key, hass, data,
        tool_name=tool, args=args, request_id=request_id, client_ip=client_ip,
        diff=_noting_reviewed_actions(
            lambda: _build_diff_patch_dashboard(args, hass, reviewed=current), active),
        review=bool(active),
    )
    if blocked is not None:
        return blocked
    return await _execute_patch_dashboard(args, access_key, hass, data)


@write_boundary
async def _execute_patch_dashboard(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    tool = "patch_dashboard"
    current = await _dashboard_card_current(args, hass, tool)
    if isinstance(current, tuple):
        return current
    # Each path must still address what the review showed: the same value, reached through the same
    # list items. Changes elsewhere in the dashboard, another view or card, leave it valid.
    stale = _reviewed_conflict(args, _reviewed_patch_target(current, args), tool)
    if stale is not None:
        return stale
    new_config, _, reason = _apply_dashboard_patch(current, args)
    if reason is not None or new_config is None:
        return _tool_error(reason or "Invalid patch operation."), "invalid_request", tool
    url_path = str_arg(args.get("url_path")).strip() or None
    resource_id = url_path or "lovelace"
    recovery_receipt: dict[str, str] = {}
    recovery_result = await _recoverable_dashboard_save(
        url_path=url_path, before=current, after=new_config, access_key=access_key, hass=hass, data=data, recovery_id_out=recovery_receipt,
    )
    if recovery_result is not None:
        return recovery_result
    changes = [change for change in args.get("changes") or [] if isinstance(change, dict)]
    applied = [{"op": _patch_op_arg(change), "path": _patch_path_label(change.get("path"))} for change in changes]
    summary = (_version_summary(f"patch.{applied[0]['op']}", subject=applied[0]["path"]) if len(applied) == 1
               else _version_summary("patch.multi", count=len(applied)))
    await _record_version(
        data, access_key, resource_type="dashboard", resource_id=resource_id,
        action="edit", before=current, after=new_config, alias=url_path or "(default)",
        summary=summary,
    )
    body: dict[str, Any] = {
        "url_path": url_path, "saved": True, "verified": True, **recovery_receipt, "changes": applied,
        # Structural like the card ops, so the resulting hash is safe to hand back
        # and the agent can chain further patches without another read.
        "content_hash": content_hash(new_config),
    }
    warnings = [warning for change in changes if _patch_op_arg(change) != "remove"
                for warning in await _card_warnings(change.get("value"), data, hass)]
    if warnings:
        body["warnings"] = list(dict.fromkeys(warnings))
    return _tool_success(json.dumps(body, default=str)), "allowed", f"dashboard:{resource_id}"


def _build_diff_dashboard(verb: str, args: dict, hass: HomeAssistant) -> dict:
    dashboard_id = str(args.get("dashboard_id") or "").strip()
    config = dict_arg(args.get("config"))
    label = config.get("title") or dashboard_id or config.get("url_path")
    kind = "config_diff" if verb == "Create" else ("yaml_diff" if verb == "Edit" else "system_action")
    diff: dict = {
        "kind": kind,
        **_summary(f"dashboard.{verb.lower()}", label=label),
        "target": {"type": "dashboard", "id": dashboard_id or None, "label": label},
        "preview": {"url_path": config.get("url_path"), "title": config.get("title")},
    }
    if verb != "Delete":
        diff["after"] = _truncate(json.dumps(config, indent=2, default=str))
    else:
        diff["preview"].update(review_fields(warning=review_text("delete.dashboard")))
    return diff
