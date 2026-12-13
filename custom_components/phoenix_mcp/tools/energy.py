"""Energy dashboard tools: get_energy_config, get_solar_forecast, edit_energy_config.

Reads need cap_config_read; edit_energy_config needs cap_energy_write. The preferences are reachable
only through energy/get_prefs, which runs as the resolved admin and names every statistic, so
results pass through filter_service_response.

The write is addressed, never wholesale. energy/save_prefs full-replaces each top-level key, so
composing one from a redacted read would delete what the read hid. edit_energy_config takes one
operation, re-reads the preferences unredacted in the executor, applies it, checks the result, and
sends only changed top-level keys.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any
import copy
import json
import logging
import math

from homeassistant.core import HomeAssistant, valid_entity_id
from homeassistant.util.dt import utcnow

from ..const import CAP_DENY, REDACTION_SENTINEL
from ..data import PhoenixData
from ..tool_contracts import normalize_tool_args
from ..helpers import content_hash, log_internal_failure
from ..tool_input import str_arg
from ..catalog_text import (
    diff_summary_fields as _summary, version_summary_fields as _version_summary,
)
from ..capability import effective_cap
from ..redaction import redact_inaccessible_entity_ids_in_text
from ..policy_engine import Permission, filter_service_response, resolve, resolve_registry_access, resolve_statistic_read
from ..access_key_store import AccessKeyRecord
from ..tool_common import (
    _CAP_FORBIDDEN_MESSAGE,
    _check_authority_before_dispatch,
    _gate,
    _record_version,
    _recovery_failure,
    _tool_error,
    _tool_success,
    _tool_uncertain,
    _truncate,
    redaction_sentinel_path,
)
from ..config_recovery import ConfigurationRecoveryError, safe_snapshot
from ..recorder_queries import parse_recorder_window, read_statistic_window
from ..request_authority import AuthorityChangedError, check_request_authority, write_boundary
from ..ws_dispatch import WsCommandNotDispatchedError, WsDispatchError, async_ws_command, validate_ws_payload
from ..component_guard import ComponentNotLoaded, imported_module, require_component

_LOGGER = logging.getLogger(__name__)


# The top-level keys of HA's EnergyPreferences. device_consumption_water and, from Core
# 2026.12, device_consumption_gas are NotRequired upstream, so an instance configured before
# they existed returns fewer keys; every one of them is emitted here so a caller never has to
# distinguish "no water devices" from "this HA is too old to have the key".
_PREFS_KEYS = ("energy_sources", "device_consumption", "device_consumption_water", "device_consumption_gas")

# The two dispatch failures that both mean "there is no Energy configuration to
# look at", which is an ANSWER (configured: false) rather than a failed read.
# Reporting either as a tool error would tell an agent checking for a dependency
# that the check itself did not run, which is the opposite of what happened.
#
#   not_found      energy/get_prefs answers ERR_NOT_FOUND "No prefs" on an
#                  instance whose Energy dashboard was never set up, rather than
#                  returning empty lists. ws_dispatch formats a handler error as
#                  "<code>: <message>", so the code is what is matched.
#   not available  the energy component is not set up, so the command is not in
#                  hass.data["websocket_api"] and ws_dispatch refuses before any
#                  handler lookup. An HA without the component has no Energy
#                  dashboard for anything to depend on.
#
# Substring matching is deliberate but narrow: both strings are ws_dispatch's own
# formatting, one function away, not HA's. Any OTHER failure still surfaces.
_NO_CONFIG_ERRORS = ("not_found", "not available")


def _default_prefs() -> dict[str, Any]:
    """Return the empty preferences of a never-configured instance, as HA's EnergyManager does."""
    # Callers pair it with configured=False, so "never set up" differs from "set up, then everything
    # removed". Core's own default, so a first save reads back with exactly the keys this Core keeps.
    try:
        manager = imported_module("homeassistant.components.energy.data").EnergyManager
    except ComponentNotLoaded:
        # Without the Energy integration nothing can be saved; these are the keys every Core keeps.
        return {key: [] for key in _PREFS_KEYS[:3]}
    return copy.deepcopy(dict(manager.default_preferences()))


def _referenced_entities(prefs: Any, _depth: int = 0) -> list[str]:
    """Collect every entity id the preferences reference, sorted and deduplicated.

    Call on redacted preferences only: the sentinel is skipped, so an unresolvable entity is absent.
    External statistics ("domain:name") are not collected.
    """
    # The walk covers the whole structure because keys differ per source type and HA adds to them; a
    # name list would go stale and report no dependency where one exists.
    if _depth > 10:
        return []
    if isinstance(prefs, str):
        if prefs != REDACTION_SENTINEL and valid_entity_id(prefs):
            return [prefs]
        return []
    if isinstance(prefs, dict):
        found: list[str] = []
        for value in prefs.values():
            found.extend(_referenced_entities(value, _depth + 1))
        return found
    if isinstance(prefs, list):
        found = []
        for item in prefs:
            found.extend(_referenced_entities(item, _depth + 1))
        return found
    return []


async def _tool_get_energy_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read the Energy dashboard preferences (cap_config_read)."""
    if effective_cap(access_key, "cap_config_read") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_energy_config"

    configured = True
    try:
        prefs = await async_ws_command(hass, "energy/get_prefs", {})
    except WsDispatchError as err:
        message = str(err).lower()
        if any(marker in message for marker in _NO_CONFIG_ERRORS):
            prefs, configured = _default_prefs(), False
        else:
            _LOGGER.exception("get_energy_config: energy/get_prefs failed")
            return (
                _tool_error("Could not read the Energy dashboard configuration."),
                "invalid_request",
                "get_energy_config",
            )

    if not isinstance(prefs, dict):
        # Defensive: HA has always sent a mapping here, but a shape change would
        # otherwise reach filter_service_response and be returned as a bare value.
        _LOGGER.warning("get_energy_config: unexpected prefs type %s", type(prefs).__name__)
        prefs, configured = _default_prefs(), False

    window = None
    if any(args.get(key) for key in ("start_time", "end_time")):
        try:
            window = parse_recorder_window(
                {key: args[key] for key in ("start_time", "end_time") if args.get(key)},
                default_range=timedelta(hours=24))
        except ValueError as err:
            return _tool_error(str(err)), "invalid_request", "get_energy_config"

    body = _scoped_body(prefs, configured, access_key, hass)
    # Included on every read rather than behind a flag: a caller asking what the
    # dashboard depends on needs to know which dependencies are ALREADY dead.
    body["issues"] = await _energy_issues(prefs, access_key, hass) if configured else []
    if window is not None:
        body["usage"] = await _energy_usage(body, window.start, min(window.end, utcnow()), access_key, hass)
    return _tool_success(json.dumps(body, default=str)), "allowed", "get_energy_config"


# What each meter of a source measures, as the Energy dashboard counts it.
_SOURCE_METERS: dict[Any, dict[str, str]] = {
    "grid": {"stat_energy_from": "imported", "stat_energy_to": "exported"},
    "solar": {"stat_energy_from": "produced"},
    # Measured in total, or from Core 2026.12 per direction, from the battery's point of view.
    "battery": {"stat_energy_from": "discharged", "stat_energy_to": "charged",
                "stat_energy_to_home": "discharged", "stat_energy_to_grid": "discharged",
                "stat_energy_from_grid": "charged", "stat_energy_from_solar": "charged"},
    "gas": {"stat_energy_from": "used"},
    "water": {"stat_energy_from": "used"},
}


async def _energy_usage(
    body: dict, start: datetime, end: datetime, access_key: AccessKeyRecord, hass: HomeAssistant,
) -> dict[str, Any]:
    """How much each configured source and device measured over [start, end).

    Only entities the key can read are read; the rest are named in not_read. Home use is imported,
    produced and discharged minus exported and charged, when all read in one unit.
    """
    require_component(hass, "recorder")
    # Local: optional component, imported only when this path runs.
    from homeassistant.components.recorder import get_instance

    instance = get_instance(hass)
    not_read: list[str] = []

    async def change(statistic: Any) -> tuple[float | None, str | None]:
        if (not isinstance(statistic, str) or statistic == REDACTION_SENTINEL
                or resolve_statistic_read(statistic, access_key, hass) not in (Permission.READ, Permission.WRITE)):
            if isinstance(statistic, str) and REDACTION_SENTINEL not in statistic:
                not_read.append(statistic)
            return None, None
        found = await instance.async_add_executor_job(
            read_statistic_window, hass, start, end, statistic, {"change"})
        if found is None or "change" not in found[0]:
            not_read.append(statistic)
            return None, None
        return round(found[0]["change"], 4), found[1]

    sources: list[dict[str, Any]] = []
    for source in body.get("energy_sources") or []:
        if not isinstance(source, dict):
            continue
        for field, measured in _SOURCE_METERS.get(source.get("type"), {}).items():
            if source.get(field):
                value, unit = await change(source[field])
                if value is not None:
                    sources.append({"type": source["type"], "measured": measured, "statistic": source[field],
                                    "change": value, "unit": unit})
    devices: list[dict[str, Any]] = []
    for key in _DEVICE_KEYS:
        for entry in body.get(key) or []:
            if isinstance(entry, dict) and entry.get("stat_consumption"):
                value, unit = await change(entry["stat_consumption"])
                if value is not None:
                    state = hass.states.get(entry["stat_consumption"])
                    devices.append({"name": entry.get("name") or (state.name if state is not None else None),
                                    "statistic": entry["stat_consumption"], "water": key.endswith("_water"),
                                    "gas": key.endswith("_gas"),
                                    "change": value, "unit": unit})
    check_request_authority()
    usage: dict[str, Any] = {"range": {"start": start.isoformat(), "end": end.isoformat()},
                             "sources": sources, "devices": sorted(devices, key=lambda d: -d["change"])}
    # Per meter, since a home may have several sources of one type (two solar arrays).
    electric = [row for row in sources if row["type"] in ("grid", "solar", "battery")]
    needed = [source[field] for source in body.get("energy_sources") or []
              if isinstance(source, dict) and source.get("type") in ("grid", "solar", "battery")
              for field in _SOURCE_METERS[source["type"]] if source.get(field)]
    units = {row["unit"] for row in electric}
    if needed and len(electric) == len(needed) and len(units) == 1:
        sign = {"imported": 1, "produced": 1, "discharged": 1, "exported": -1, "charged": -1}
        usage["electricity_used"] = {
            "value": round(sum(sign[row["measured"]] * row["change"] for row in electric), 4),
            "unit": units.pop(),
        }
    if not_read:
        usage["not_read"] = not_read
    return usage


async def _tool_get_solar_forecast(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> tuple[dict, str, str]:
    """MCP tool: read solar production forecasts (cap_config_read).

    Empty without a solar source naming a forecast config entry, which is an answer, not an error.
    Values name no entities, but the result is filtered rather than trusted.
    """
    if effective_cap(access_key, "cap_config_read") == CAP_DENY:
        return _tool_error("Forbidden."), "denied", "get_solar_forecast"
    try:
        forecast = await async_ws_command(hass, "energy/solar_forecast", {})
    except WsDispatchError as err:
        if any(marker in str(err).lower() for marker in _NO_CONFIG_ERRORS):
            forecast = {}
        else:
            _LOGGER.exception("get_solar_forecast: energy/solar_forecast failed")
            return (
                _tool_error("Could not read the solar forecast."),
                "invalid_request",
                "get_solar_forecast",
            )
    if not isinstance(forecast, dict):
        forecast = {}
    body = {
        "configured": bool(forecast),
        "forecasts": filter_service_response(_plain(forecast), access_key, hass),
    }
    return _tool_success(json.dumps(body, default=str)), "allowed", "get_solar_forecast"


def _scope_statistics_and_names(value: Any, access_key: AccessKeyRecord, hass: HomeAssistant, _depth: int = 0) -> Any:
    """Filtered preferences with each external statistic (a ``stat_`` field's ``domain:name``) the key
    cannot read as the sentinel, and entity ids it cannot read inside a name replaced."""
    if _depth > 10:
        return value
    if isinstance(value, list):
        return [_scope_statistics_and_names(item, access_key, hass, _depth + 1) for item in value]
    if not isinstance(value, dict):
        return value
    out: dict[str, Any] = {}
    for key, item in value.items():
        if (isinstance(key, str) and key.startswith("stat_") and isinstance(item, str) and ":" in item
                and resolve_statistic_read(item, access_key, hass) not in (Permission.READ, Permission.WRITE)):
            out[key] = REDACTION_SENTINEL
        elif key == "name" and isinstance(item, str):
            out[key] = redact_inaccessible_entity_ids_in_text(item, access_key, hass)
        else:
            out[key] = _scope_statistics_and_names(item, access_key, hass, _depth + 1)
    return out


def _scoped_body(prefs: dict, configured: bool, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """The access-key-scoped response body. Shared by the read and the write's result."""
    scoped = _scope_statistics_and_names(filter_service_response(prefs, access_key, hass), access_key, hass)
    return {
        "configured": configured,
        **{key: scoped.get(key) or [] for key in _PREFS_KEYS},
        "referenced_entities": sorted(set(_referenced_entities(scoped))),
    }


def _plain(value: Any) -> Any:
    """Recursively turn sets and tuples into lists.

    HA's ValidationIssue holds `affected_entities` as a set of tuples, and filter_service_response
    walks only dicts, lists and strings, so a tuple would leak hidden entity ids.
    """
    if isinstance(value, dict):
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return sorted((_plain(v) for v in value), key=repr)
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    return value


def _entry_label(key: str, index: int, prefs: dict) -> str:
    """Name the configuration entry an issue is about, in the operator's terms.

    HA reports issues in arrays parallel to the preferences lists; this pairs each with a device's
    label or the source's type.
    """
    entries = prefs.get(key) or []
    entry = entries[index] if index < len(entries) else None
    if not isinstance(entry, dict):
        return f"{key}[{index}]"
    if key == "energy_sources":
        return str(entry.get("name") or entry.get("type") or f"{key}[{index}]")
    return str(entry.get("name") or entry.get("stat_consumption") or f"{key}[{index}]")


async def _energy_issues(
    prefs: dict, access_key: AccessKeyRecord, hass: HomeAssistant
) -> list[dict] | None:
    """Flatten energy/validate into one scoped, labelled list of problems.

    None means validation could not run, so "nothing is wrong" and "nobody checked" differ.
    Best-effort: a validation failure degrades this field, not the config read.
    """
    try:
        report = await async_ws_command(hass, "energy/validate", {})
    except WsDispatchError:
        _LOGGER.debug("energy/validate unavailable; reporting issues as unknown", exc_info=True)
        return None
    if not isinstance(report, dict):
        return None
    # Labelled from the scoped preferences, so a label names nothing the key cannot read.
    prefs = _scoped_body(prefs, True, access_key, hass)
    issues: list[dict] = []
    for key in _PREFS_KEYS:
        for index, per_entry in enumerate(report.get(key) or []):
            for issue in per_entry or []:
                if not isinstance(issue, dict):
                    continue
                issues.append({
                    "where": key,
                    "index": index,
                    "label": _entry_label(key, index, prefs),
                    "type": issue.get("type"),
                    "affected_entities": _plain(issue.get("affected_entities") or []),
                })
    # Scoped last, over plain containers, so an issue naming an entity this access key
    # cannot resolve reports the redaction sentinel rather than the id.
    return filter_service_response(issues, access_key, hass)


# ---------------------------------------------------------------------------
# edit_energy_config (cap_energy_write)
# ---------------------------------------------------------------------------

_OPS = ("replace_statistic", "add_device", "remove_device", "rename_device", "set_source", "remove_source")
_SOURCE_TYPES = ("grid", "solar", "battery", "gas", "water")

# The fields this tool will write per source type, mirrored from HA's own
# *_SOURCE_SCHEMA in components/energy/data.py. Deliberately a SUBSET: stat_rate,
# power_config, stat_soc and config_entry_solar_forecast are omitted because they
# are set up by HA's own flows and a hand-written value is more likely to break a
# working source than to fix one. A field absent here is refused by name, so a
# caller learns the field is not writable rather than having it silently dropped.
# HA-VERSION-SENSITIVE: re-verify the schemas on upgrades.
#
# The price fields come in two shapes and both are offered, because a tariff is
# either fixed or it is not: number_* is a constant, entity_energy_price* names a
# sensor publishing the current rate (time-of-use), and stat_cost / stat_compensation
# name an already-existing cost statistic instead of letting HA derive one. Which
# combinations are valid (one price shape, no price on an external statistic, a
# grid keeping a meter) is Core's save schema's call, checked by _plan_save.
_SOURCE_FIELDS: dict[str, tuple[str, ...]] = {
    "grid": (
        "stat_energy_from", "stat_energy_to",
        "stat_cost", "entity_energy_price", "number_energy_price",
        "stat_compensation", "entity_energy_price_export", "number_energy_price_export",
    ),
    "solar": ("stat_energy_from",),
    "battery": ("stat_energy_from", "stat_energy_to"),
    "gas": ("stat_energy_from", "stat_cost", "entity_energy_price", "number_energy_price"),
    "water": ("stat_energy_from", "stat_cost", "entity_energy_price", "number_energy_price"),
}

# Every writable field across all types, so an unknown-field refusal can name what
# the caller sent instead of only what the type accepts. Derived, never a copy.
_ALL_SOURCE_FIELDS = frozenset(f for fields in _SOURCE_FIELDS.values() for f in fields)

# Fields naming a statistic or an entity rather than holding a number. Only these
# are checked against the access key's scope, and only when being WRITTEN.
_STATISTIC_FIELDS = frozenset({
    "stat_energy_from", "stat_energy_to", "stat_cost", "stat_compensation",
    "entity_energy_price", "entity_energy_price_export",
})


# Nesting a source's settings may reach (power_config is one level); deeper is not Core's shape.
_MAX_SOURCE_DEPTH = 4


class _OpError(Exception):
    """An operation that cannot be applied to the current preferences."""


def _is_external_statistic(value: str) -> bool:
    """Whether a statistic id belongs to an external source ("domain:name")."""
    # External statistics are not entities, so they must not be refused for failing the permission
    # tree.
    return ":" in value


# The prefs keys holding device_consumption entries. All are searched when
# addressing or replacing, so a water or gas device is reachable; add_device writes to
# the electricity list, which is what "individual device" means on the dashboard.
_DEVICE_KEYS = ("device_consumption", "device_consumption_water", "device_consumption_gas")


def _hidden_statistic(value: Any, access_key: AccessKeyRecord, hass: HomeAssistant) -> bool:
    """Whether a statistic belongs to something this key may not see; one whose entity is gone does not."""
    if not isinstance(value, str) or not value:
        return False
    if _is_external_statistic(value):
        return resolve_statistic_read(value, access_key, hass) is not Permission.READ and bool(
            hass.config_entries.async_entries(value.split(":", 1)[0]))
    return resolve_registry_access(value, access_key, hass) in (Permission.NO_ACCESS, Permission.DENY)


def _source_references(node: Any, depth: int = 0) -> Iterator[Any]:
    """Every value a source holds under a statistic or entity key, nested power settings included.

    Core names each such key ``stat_*`` or ``entity_*``, so a battery measured per direction and
    its power sensors are covered without a list that a new Core field would outgrow.
    """
    if depth > _MAX_SOURCE_DEPTH or not isinstance(node, dict):
        return
    for key, value in node.items():
        if isinstance(value, dict):
            yield from _source_references(value, depth + 1)
        elif isinstance(key, str) and key.startswith(("stat_", "entity_")):
            yield value


def _check_source_statistics(source: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> None:
    """Refuse to change or remove a source that counts a statistic this key may not see. Raises _OpError."""
    if any(_hidden_statistic(value, access_key, hass) for value in _source_references(source)):
        raise _OpError(
            f"This {source.get('type')} source uses a statistic this access key cannot use. "
            "Change it in the Energy dashboard UI.")


def _find_device(
    prefs: dict, statistic: str, device_name: str, access_key: AccessKeyRecord, hass: HomeAssistant,
) -> tuple[str, int]:
    """Locate one device entry by statistic id or display name.

    Raises _OpError when nothing or several match. The name is the only handle for a device whose
    redacted id the caller cannot see, the common case for a dead entry. An entry of an entity the key
    may not see reads as no match.
    """
    hits = [
        (key, index)
        for key in _DEVICE_KEYS
        for index, entry in enumerate(prefs.get(key) or [])
        if isinstance(entry, dict)
        and not _hidden_statistic(entry.get("stat_consumption"), access_key, hass)
        and (
            (statistic and entry.get("stat_consumption") == statistic)
            or (device_name and str(entry.get("name") or "").strip().lower() == device_name.lower())
        )
    ]
    if not hits:
        addressed = statistic or device_name
        raise _OpError(f"No Energy device entry matches {addressed!r}. Call get_energy_config to see the current entries.")
    if len(hits) > 1:
        raise _OpError(
            f"{len(hits)} Energy device entries match {(statistic or device_name)!r}. "
            "Address the one you mean by its statistic id."
        )
    return hits[0]


def _replace_everywhere(prefs: dict, old: str, new: str) -> int:
    """Point every occurrence of one statistic id at another. Returns the count.

    Walks the whole structure: a statistic can appear in several places, and a partial migration
    leaves the rest on a departing integration. Labels are never statistics.
    """
    changed = 0

    def walk(node: Any, depth: int) -> None:
        nonlocal changed
        if depth > 10:
            return
        if isinstance(node, dict):
            items: list[tuple[Any, Any]] = [(k, v) for k, v in node.items() if k not in ("name", "type")]
        elif isinstance(node, list):
            items = list(enumerate(node))
        else:
            return
        for key, value in items:
            if value == old:
                node[key] = new
                changed += 1
            else:
                walk(value, depth + 1)

    walk(prefs, 0)
    return changed


def _new_source(source_type: str) -> dict:
    """A minimal valid source of one type, ready for the caller's fields."""
    # cost_adjustment_day is HA's only required field on a grid source and means nothing to a
    # caller, so it is supplied rather than asked for.
    source: dict[str, Any] = {"type": source_type}
    if source_type == "grid":
        source["cost_adjustment_day"] = 0.0
    return source


def _check_writable_statistic(value: Any, field: str, access_key: AccessKeyRecord, hass: HomeAssistant) -> str:
    """Validate one statistic id the caller wants written into the preferences.

    Never applied to a value that addresses an existing entry: a dead entry is addressed by the id
    that no longer resolves, and refusing it would make it unfixable.
    """
    statistic = str_arg(value).strip()
    if not statistic:
        raise _OpError(f"{field} must be an entity id or an external statistic id.")
    if _is_external_statistic(statistic):
        return statistic
    if not valid_entity_id(statistic):
        raise _OpError(f"{field}: {statistic!r} is not a valid entity id or external statistic id.")
    if resolve(statistic, access_key, hass) in (Permission.NO_ACCESS, Permission.DENY, Permission.NOT_FOUND):
        # Byte-identical for out-of-scope and nonexistent, so the refusal is not an
        # existence oracle. Naming the field is safe: it is the caller's own argument.
        raise _OpError(
            f"{field}: {statistic!r} is not an entity this access key can use. "
            "Check the entity id with search_entities."
        )
    return statistic


def _source_fields_arg(args: dict, source_type: str, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """The caller's source fields, validated against the type's own schema.

    An explicit null is kept: clearing a price or cost statistic is a real edit, not a no-op.
    """
    supplied = {field: args[field] for field in _SOURCE_FIELDS[source_type] if field in args}
    unknown = [f for f in _ALL_SOURCE_FIELDS if f in args and f not in _SOURCE_FIELDS[source_type]]
    if unknown:
        raise _OpError(
            f"A {source_type} source does not take {', '.join(sorted(unknown))}. "
            f"It accepts: {', '.join(_SOURCE_FIELDS[source_type])}."
        )
    if not supplied:
        raise _OpError(
            f"set_source needs at least one field to set. A {source_type} source accepts: "
            f"{', '.join(_SOURCE_FIELDS[source_type])}."
        )
    out: dict[str, Any] = {}
    for field, value in supplied.items():
        if value is None:
            out[field] = None
            continue
        if field in _STATISTIC_FIELDS:
            out[field] = _check_writable_statistic(value, field, access_key, hass)
            continue
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _OpError(f"{field} must be a number or null.")
        try:
            out[field] = float(value)
            if not math.isfinite(out[field]):
                raise _OpError(f"{field} must be a finite number or null.")
        except (TypeError, ValueError, OverflowError):
            raise _OpError(f"{field} must be a number or null.") from None
    return out


def _apply_op(prefs: dict, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> tuple[dict, dict]:
    """Apply one addressed operation to a copy of prefs.

    Returns (new_prefs, summary), with the fields the diff and version templates render. Raises
    _OpError with a caller-facing message; the caller maps it to invalid_request.
    """
    op = str_arg(args.get("op")).strip().lower()
    if op not in _OPS:
        raise _OpError(f"op must be one of: {', '.join(_OPS)}.")
    new = copy.deepcopy(prefs)
    statistic = str_arg(args.get("statistic")).strip()
    device_name = str_arg(args.get("device_name")).strip()

    if op == "replace_statistic":
        new_statistic = _check_writable_statistic(args.get("new_statistic"), "new_statistic", access_key, hass)
        old = statistic
        label = device_name or statistic
        if not old:
            if not device_name:
                raise _OpError("replace_statistic needs either statistic or device_name to say what to repoint.")
            key, index = _find_device(new, "", device_name, access_key, hass)
            old = str_arg(new[key][index].get("stat_consumption")).strip()
            label = str(new[key][index].get("name") or device_name)
            if not old:
                raise _OpError(f"The Energy device entry {device_name!r} has no statistic to replace.")
        if old == new_statistic:
            raise _OpError(f"{new_statistic} is already what {label!r} points at.")
        if _hidden_statistic(old, access_key, hass) or _replace_everywhere(new, old, new_statistic) == 0:
            raise _OpError(f"{old!r} is not referenced anywhere in the Energy configuration.")
        return new, {"op": op, "label": label, "old_statistic": old, "new_statistic": new_statistic}

    if op == "add_device":
        new_statistic = _check_writable_statistic(args.get("statistic"), "statistic", access_key, hass)
        for key in _DEVICE_KEYS:
            for entry in new.get(key) or []:
                if isinstance(entry, dict) and entry.get("stat_consumption") == new_statistic:
                    raise _OpError(f"{new_statistic} is already tracked as an individual device.")
        name = str_arg(args.get("name")).strip()
        added: dict[str, Any] = {"stat_consumption": new_statistic}
        if name:
            added["name"] = name
        new.setdefault("device_consumption", []).append(added)
        return new, {"op": op, "label": name or new_statistic, "new_statistic": new_statistic}

    if op == "remove_device":
        if not statistic and not device_name:
            raise _OpError("remove_device needs either statistic or device_name to say what to remove.")
        key, index = _find_device(new, statistic, device_name, access_key, hass)
        removed = new[key].pop(index)
        return new, {
            "op": op,
            "label": str(removed.get("name") or removed.get("stat_consumption") or device_name or statistic),
            "old_statistic": str(removed.get("stat_consumption") or ""),
        }

    if op == "rename_device":
        if not statistic and not device_name:
            raise _OpError("rename_device needs either statistic or device_name to say which entry to rename.")
        name = str_arg(args.get("name")).strip()
        if not name:
            raise _OpError("rename_device needs a name.")
        key, index = _find_device(new, statistic, device_name, access_key, hass)
        entry = new[key][index]
        previous = str(entry.get("name") or entry.get("stat_consumption") or "")
        if previous == name:
            raise _OpError(f"That entry is already called {name!r}.")
        entry["name"] = name
        return new, {"op": op, "label": name, "old_label": previous}

    if op == "remove_source":
        source_type = str_arg(args.get("source_type")).strip().lower()
        if source_type not in _SOURCE_TYPES:
            raise _OpError(f"source_type must be one of: {', '.join(_SOURCE_TYPES)}.")
        sources = new.get("energy_sources") or []
        matches = [i for i, s in enumerate(sources) if isinstance(s, dict) and s.get("type") == source_type]
        if not matches:
            raise _OpError(f"There is no {source_type} source to remove.")
        if len(matches) > 1:
            # HA allows several of a type (multiple grid connections, several
            # batteries). Removing "the first one" would be a coin flip on which of
            # the operator's meters stops being counted, so refuse and say so.
            raise _OpError(
                f"There are {len(matches)} {source_type} sources. Removing one by type would be "
                "ambiguous; remove it in the Energy dashboard UI."
            )
        _check_source_statistics(sources[matches[0]], access_key, hass)
        removed = sources.pop(matches[0])
        return new, {
            "op": op,
            "source_type": source_type,
            "label": source_type,
            "old_statistic": str(removed.get("stat_energy_from") or ""),
        }

    source_type = str_arg(args.get("source_type")).strip().lower()
    if source_type not in _SOURCE_TYPES:
        raise _OpError(f"source_type must be one of: {', '.join(_SOURCE_TYPES)}.")
    fields = _source_fields_arg(args, source_type, access_key, hass)
    sources = new.setdefault("energy_sources", [])
    same_type = [s for s in sources if isinstance(s, dict) and s.get("type") == source_type]
    if len(same_type) > 1:
        # Same reasoning as remove_source: updating "the first one" would silently
        # stop counting whichever of the operator's meters it happened to be.
        raise _OpError(
            f"There are {len(same_type)} {source_type} sources. Updating one by type would be "
            "ambiguous; change it in the Energy dashboard UI."
        )
    existing = same_type[0] if same_type else None
    if existing is None:
        source = _new_source(source_type)
        source.update(fields)
        sources.append(source)
        action = "create"
    else:
        _check_source_statistics(existing, access_key, hass)
        # The merged source, not the caller's fields alone, is what Core's schema
        # judges: an update supplying only a price meets the meter already there.
        existing.update(fields)
        source = existing
        action = "update"
    if source_type == "battery":
        _check_battery_total(source)
    return new, {
        "op": f"set_source.{action}",
        "source_type": source_type,
        "fields": ", ".join(sorted(fields)),
        "label": source_type,
    }


def _check_battery_total(source: dict) -> None:
    """Name the missing meter of a battery measured in total. Raises _OpError.

    Core 2026.12 reports a half-set total only by its group name, and a battery measured per
    direction (set up in Home Assistant) has no total meters to name.
    """
    try:
        directions = getattr(imported_module("homeassistant.components.energy.const"), "BATTERY_DIRECTIONS", ())
    except ComponentNotLoaded:
        directions = ()
    if any(energy_key in source for energy_key, _ in directions):
        return
    total = ("stat_energy_from", "stat_energy_to")
    missing = [field for field in total if not source.get(field)]
    if len(missing) == 1:
        raise _OpError(
            f"A battery needs both stat_energy_from (discharge) and stat_energy_to (charge); {missing[0]} is missing."
        )


def _verify_structure(before: dict, after: dict, op: str) -> None:
    """Refuse a result that changed more than the operation is allowed to change.

    The backstop for HA's full-replace semantics, catching an _apply_op bug before it reaches the
    wire. Counts suffice: every op has an exact effect on list lengths.
    """
    def counts(prefs: dict) -> tuple[int, int]:
        return len(prefs.get("energy_sources") or []), sum(len(prefs.get(key) or []) for key in _DEVICE_KEYS)

    sources_before, devices_before = counts(before)
    sources_after, devices_after = counts(after)

    if op in ("replace_statistic", "set_source.update", "rename_device"):
        allowed = sources_after == sources_before and devices_after == devices_before
    elif op == "set_source.create":
        allowed = sources_after == sources_before + 1 and devices_after == devices_before
    elif op == "add_device":
        allowed = sources_after == sources_before and devices_after == devices_before + 1
    elif op == "remove_device":
        allowed = sources_after == sources_before and devices_after == devices_before - 1
    elif op == "remove_source":
        allowed = sources_after == sources_before - 1 and devices_after == devices_before
    else:  # pragma: no cover - _apply_op already rejected an unknown op
        allowed = False
    if not allowed:
        raise _OpError(
            "Refusing to write: the change would alter the Energy configuration beyond "
            f"what '{op}' should touch "
            f"({sources_before} sources / {devices_before} devices before, "
            f"{sources_after} / {devices_after} after)."
        )


def _core_refusal(err: Exception, access_key: AccessKeyRecord, hass: HomeAssistant) -> str:
    """Core's reason for refusing an Energy save, without entity ids the key cannot read."""
    return redact_inaccessible_entity_ids_in_text(
        f"Home Assistant refuses this Energy configuration: {err}", access_key, hass)


def _plan_save(
    before: dict, args: dict, access_key: AccessKeyRecord, hass: HomeAssistant,
) -> tuple[dict, dict, dict]:
    """Apply one operation and check it against Core's own save schema. Raises _OpError.

    Returns (summary, payload, expected): the changed top-level keys and the preferences Core will
    hold once its schema normalizes them.
    """
    # Core's schema is the only validator of field combinations, so no approval exists for a save
    # Core would refuse.
    after, summary = _apply_op(before, args, access_key, hass)
    _verify_structure(before, after, summary["op"])
    payload = {key: after[key] for key in _PREFS_KEYS if key in after and after.get(key) != before.get(key)}
    if not payload:
        raise _OpError("That change would leave the Energy configuration unchanged.")
    try:
        normalized = validate_ws_payload(hass, "energy/save_prefs", payload)
    except WsCommandNotDispatchedError as err:
        raise _OpError(_core_refusal(err, access_key, hass)) from None
    # EnergyManager.async_update replaces exactly the keys it receives.
    return summary, payload, {**before, **normalized}


async def _read_prefs_raw(hass: HomeAssistant) -> dict:
    """The current preferences, unredacted, defaulting when nothing is configured.

    This is a write's base, so an entry the key cannot resolve survives as its real id, never the
    sentinel.
    """
    try:
        prefs = await async_ws_command(hass, "energy/get_prefs", {})
    except WsDispatchError as err:
        if any(marker in str(err).lower() for marker in _NO_CONFIG_ERRORS):
            return _default_prefs()
        raise
    return prefs if isinstance(prefs, dict) else _default_prefs()


def _sentinel_refusal(args: dict) -> str | None:
    """Refuse a caller-supplied value carrying the redaction placeholder.

    Only the caller's arguments can introduce one, because no stored configuration is resent through
    this tool.
    """
    for field in ("statistic", "new_statistic", "name", "device_name", "stat_energy_from", "stat_energy_to"):
        if field in args and redaction_sentinel_path(args[field]) is not None:
            return (
                f"{field} contains the redaction placeholder {REDACTION_SENTINEL!r}. That placeholder is "
                "what a read substitutes for an entity this access key cannot resolve, so it names nothing. "
                "Address the entry by device_name instead, or send the real entity id."
            )
    return None


def _preview_rows(prefs: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """A compact, scoped view of the preferences for the panel's visual preview.

    Structured rows, since a truncated JSON string does not parse. Scoped through
    filter_service_response, so an unresolvable statistic previews as the sentinel.
    """
    scoped = filter_service_response(prefs, access_key, hass)
    sources = []
    for source in scoped.get("energy_sources") or []:
        if not isinstance(source, dict):
            continue
        sources.append({
            "type": source.get("type"),
            "name": source.get("name"),
            # Ordered pairs rather than a dict so the panel renders import before
            # export without needing to know the field names itself.
            "meters": [
                [field, source[field]]
                for field in _SOURCE_METERS.get(source.get("type"), {})
                if source.get(field)
            ],
            "price": source.get("number_energy_price") if source.get("number_energy_price") is not None
                     else source.get("entity_energy_price"),
        })
    devices = []
    for key in _DEVICE_KEYS:
        for entry in scoped.get(key) or []:
            if isinstance(entry, dict):
                devices.append({
                    "name": entry.get("name"),
                    "statistic": entry.get("stat_consumption"),
                    "water": key.endswith("_water"),
                })
    return {"sources": sources, "devices": devices}


async def _build_diff_edit_energy_config(args: dict, access_key: AccessKeyRecord, hass: HomeAssistant) -> dict:
    """Approval diff for one Energy edit, in the operator's terms.

    Best-effort and never raises: the precheck has already validated, and a diff
    that failed to build must not turn an allowed call into an error.
    """
    diff: dict[str, Any] = {
        "kind": "config_diff",
        "target": {"type": "energy", "id": "preferences", "label": "Energy dashboard"},
    }
    try:
        before = await _read_prefs_raw(hass)
        summary, _payload, after = _plan_save(before, args, access_key, hass)
        diff.update(_summary(f"edit_energy_config.{summary['op']}", **{
            k: v for k, v in summary.items() if k != "op"
        }))
        diff["before"] = _truncate(json.dumps(filter_service_response(before, access_key, hass), indent=2, default=str))
        diff["after"] = _truncate(json.dumps(filter_service_response(after, access_key, hass), indent=2, default=str))
        diff["preview"] = {
            **{k: v for k, v in summary.items() if k != "op"},
            "energy": {"before": _preview_rows(before, access_key, hass), "after": _preview_rows(after, access_key, hass)},
        }
    except Exception:  # diagnostic only
        for field, value in _summary("edit_energy_config.fallback").items():
            diff.setdefault(field, value)
    return diff


async def _tool_edit_energy_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
    request_id: str = "", client_ip: str | None = None,
) -> tuple[dict, str, str]:
    """MCP tool: change one addressed part of the Energy dashboard (Confirm-gated).

    Never takes a preferences blob. Validated against current preferences after the cap-deny check
    and before any approval, and again at apply time.
    """
    tool = "edit_energy_config"
    if effective_cap(access_key, "cap_energy_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    args, error = normalize_tool_args(tool, args)
    if error:
        return _tool_error(error), "invalid_request", tool
    refusal = _sentinel_refusal(args)
    if refusal is not None:
        return _tool_error(refusal), "invalid_request", tool
    try:
        before = await _read_prefs_raw(hass)
        _plan_save(before, args, access_key, hass)
    except _OpError as err:
        return _tool_error(str(err)), "invalid_request", tool
    except WsDispatchError:
        _LOGGER.exception("edit_energy_config: could not read the current preferences")
        return _tool_error("Could not read the Energy dashboard configuration."), "invalid_request", tool

    blocked = await _gate(
        "cap_energy_write", access_key, hass, data,
        tool_name=tool, args=args, request_id=request_id,
        client_ip=client_ip, diff=lambda: _build_diff_edit_energy_config(args, access_key, hass),
    )
    if blocked is not None:
        return blocked
    return await _execute_edit_energy_config(args, access_key, hass, data)


@write_boundary
async def _execute_edit_energy_config(
    args: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Side-effect path for edit_energy_config. Assumes the capability is satisfied."""
    tool = "edit_energy_config"
    if effective_cap(access_key, "cap_energy_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    try:
        before = await _read_prefs_raw(hass)
        summary, payload, after = _plan_save(before, args, access_key, hass)
    except _OpError as err:
        return _tool_error(str(err)), "invalid_request", tool
    except WsDispatchError:
        _LOGGER.exception("edit_energy_config: could not read the current preferences")
        return _tool_error("Could not read the Energy dashboard configuration."), "invalid_request", tool

    sent = None
    try:
        recovery = data.config_recovery
        resource = "energy:preferences"
        async with recovery.resource(resource):
            # Persist the exact raw preferences before dispatch. This is an
            # Energy-owned snapshot, independent of the redacted agent view.
            before_snapshot = _energy_recovery_snapshot(before)
            rid = await recovery.begin(resource, tool, access_key.id, before_snapshot,
                expected=_energy_recovery_snapshot(after))
            try:
                await recovery.mark(rid, "dispatching")
                await _check_authority_before_dispatch(recovery, rid)
                current = await _read_prefs_raw(hass)
                if current != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("Energy preferences changed while preparing the safety copy; nothing was dispatched."), "invalid_request", tool
                sent = rid
                # Send ONLY top-level keys changed by the addressed operation;
                # `after` is what Core's schema makes of them.
                try:
                    await async_ws_command(hass, "energy/save_prefs", payload)
                except WsDispatchError as err:
                    _LOGGER.exception("edit_energy_config: energy/save_prefs failed")
                    refused = isinstance(err, WsCommandNotDispatchedError)
                    await recovery.mark(rid, "not_applied" if refused else "unknown", error="save_rejected")
                    if refused:
                        return _tool_error(_core_refusal(err, access_key, hass)), "invalid_request", tool
                    return _tool_uncertain({
                        "status": "unknown", "saved": False, "recovery_id": rid, "retry_safe": False,
                        "message": redact_inaccessible_entity_ids_in_text(
                            f"The Energy save outcome is unknown: {err} Inspect configuration recovery before retrying.",
                            access_key, hass),
                    }), "invalid_request", "energy:preferences"
                try:
                    observed = await _read_prefs_raw(hass)
                    if observed == after:
                        source_snapshot = _energy_recovery_snapshot(observed)
                        await recovery.mark(rid, "verified", observed_hash=content_hash(observed))
                        record = recovery.get(rid)
                        if record is not None:
                            # The record's source side is persisted by the family
                            # adapter only after readback confirms the committed value.
                            await recovery.set_source(rid, source_snapshot)
                    else:
                        await recovery.mark(rid, "partial", observed_hash=content_hash(observed))
                        return _tool_uncertain({
                            "status": "partial", "saved": False, "recovery_id": rid,
                            "message": "Energy preferences were submitted but readback differs; inspect configuration recovery before retrying.",
                            **_scoped_body(observed, True, access_key, hass),
                        }), "invalid_request", "energy:preferences"
                except Exception as exc:  # a committed write with failed readback is uncertain
                    log_internal_failure(_LOGGER, "energy_read_back", exc)
                    await recovery.mark(rid, "unknown", readback="unavailable")
                    return _tool_uncertain({
                        "status": "unknown", "saved": False, "recovery_id": rid, "retry_safe": False,
                        "message": "Energy preferences were submitted, but readback is incomplete; inspect configuration recovery before retrying.",
                    }), "invalid_request", "energy:preferences"
            finally:
                recovery.leave(rid)
    except AuthorityChangedError:
        raise
    except Exception as err:  # never claim a saved Energy write without its record
        _LOGGER.exception("edit_energy_config recovery persistence failed")
        return _recovery_failure(
            err, sent, lost="Could not verify the Energy configuration change; inspect configuration recovery before retrying.",
            unsent="The recovery record could not be saved, so nothing was changed."), "invalid_request", tool

    await _record_version(
        data, access_key, resource_type="energy", resource_id="preferences",
        action="edit", before=before, after=after, alias="Energy dashboard",
        summary=_version_summary(
            "energy.sources",
            count=len(after.get("energy_sources") or []),
            devices=sum(len(after.get(key) or []) for key in _DEVICE_KEYS),
        ),
    )
    # The preferences are read back before this point; a mismatch returns status partial instead.
    body = {
        "saved": True, "verified": True, "recovery_id": rid,
        **{k: v for k, v in summary.items()}, **_scoped_body(after, True, access_key, hass),
        # Home Assistant's own check of the saved setup, e.g. a statistic with
        # the wrong unit; null means it could not run, not that all is well.
        "issues": await _energy_issues(after, access_key, hass),
    }
    return _tool_success(json.dumps(body, default=str)), "allowed", "energy:preferences"


def _energy_recovery_snapshot(prefs: dict[str, Any]) -> dict[str, Any]:
    """Serialize one raw Energy preferences snapshot without redaction loss."""
    if (not isinstance(prefs, dict)
            or any(not isinstance(prefs.get(key), list) for key in _PREFS_KEYS[:2])
            or any(key in prefs and not isinstance(prefs[key], list) for key in _PREFS_KEYS)):
        raise ConfigurationRecoveryError("A complete Energy recovery snapshot is unavailable; nothing was dispatched.")
    return safe_snapshot({
        "snapshot_type": "energy_preferences",
        "schema": 1,
        "resource_id": "preferences",
        "preferences": {key: copy.deepcopy(prefs[key]) for key in _PREFS_KEYS if key in prefs},
    }) or {}


def validate_energy_recovery_snapshot(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Validate the Energy adapter envelope and return its complete preferences."""
    safe_snapshot(snapshot)
    prefs = snapshot.get("preferences") if isinstance(snapshot, dict) else None
    if (snapshot.get("snapshot_type") != "energy_preferences"
            or snapshot.get("schema") != 1
            or snapshot.get("resource_id") != "preferences"
            or not isinstance(prefs, dict)
            or not set(_PREFS_KEYS[:2]).issubset(prefs)
            or set(prefs) - set(_PREFS_KEYS)
            or any(not isinstance(prefs.get(key), list) for key in prefs)):
        raise ConfigurationRecoveryError("Unsupported or incomplete Energy recovery snapshot.")
    return prefs


def validate_energy_recovery_scope(
    snapshot: dict[str, Any], access_key: AccessKeyRecord, hass: HomeAssistant,
) -> None:
    """Refuse restores whose entity references exceed the access key's current scope.

    Only an existing entity can be out of scope: a dead statistic, which undoing a repair often
    names, exists for no key.
    """
    prefs = validate_energy_recovery_snapshot(snapshot)
    for entity_id in _referenced_entities(prefs):
        if resolve(entity_id, access_key, hass) == Permission.NOT_FOUND:
            continue
        try:
            _check_writable_statistic(entity_id, "recovery", access_key, hass)
        except _OpError:
            raise ConfigurationRecoveryError(
                "The Energy snapshot references an entity outside this access key's current scope."
            ) from None


async def energy_recovery_target(hass: HomeAssistant) -> dict[str, Any]:
    """Capture the live target used by restore receipts and approval binding."""
    prefs = await _read_prefs_raw(hass)
    return _energy_recovery_snapshot(prefs)


def energy_recovery_diff(before: dict[str, Any], after: dict[str, Any], side: str,
                         access_key: AccessKeyRecord, hass: HomeAssistant) -> dict[str, Any]:
    """Build a scoped, family-specific restore diff for Energy preferences."""
    old_prefs = before.get("preferences", {}) if isinstance(before, dict) else {}
    new_prefs = after["preferences"]
    return {
        "kind": "config_diff",
        **_summary("restore.energy"),
        "target": {"type": "energy", "id": "preferences", "label": "Energy dashboard"},
        "before": json.dumps(filter_service_response(old_prefs, access_key, hass), indent=2, sort_keys=True, default=str),
        "after": json.dumps(filter_service_response(new_prefs, access_key, hass), indent=2, sort_keys=True, default=str),
        "preview": {"side": side, "energy": {
            "before": _scoped_body(old_prefs, True, access_key, hass),
            "after": _scoped_body(new_prefs, True, access_key, hass),
        }},
    }


async def restore_energy_configuration(snapshot: dict[str, Any], access_key: AccessKeyRecord,
                                       hass: HomeAssistant, data: PhoenixData) -> tuple[dict, str, str]:
    """Restore one Energy snapshot, recording and verifying the whole transaction."""
    tool = "restore_configuration"
    if effective_cap(access_key, "cap_energy_write") == CAP_DENY:
        return _tool_error(_CAP_FORBIDDEN_MESSAGE), "denied", tool
    try:
        wanted = validate_energy_recovery_snapshot(snapshot)
        validate_energy_recovery_scope(snapshot, access_key, hass)
        recovery = data.config_recovery
        resource = "energy:preferences"
        async with recovery.resource(resource):
            before = await _read_prefs_raw(hass)
            before_snapshot = _energy_recovery_snapshot(before)
            try:
                expected = {**before, **validate_ws_payload(hass, "energy/save_prefs", wanted)}
            except WsCommandNotDispatchedError as err:
                return _tool_error(_core_refusal(err, access_key, hass)), "invalid_request", tool
            rid = await recovery.begin(resource, tool, access_key.id, before_snapshot, source=snapshot,
                                       expected=_energy_recovery_snapshot(expected))
            try:
                await recovery.mark(rid, "dispatching")
                check_request_authority()
                if await _read_prefs_raw(hass) != before:
                    await recovery.mark(rid, "not_applied")
                    return _tool_error("Energy preferences changed before restore dispatch; nothing was applied."), "invalid_request", tool
                await async_ws_command(hass, "energy/save_prefs", wanted)
                observed = await _read_prefs_raw(hass)
                if observed != expected:
                    await recovery.mark(rid, "partial", observed_hash=content_hash(observed))
                    return _tool_uncertain({
                        "status": "partial", "recovery_id": rid,
                        "message": "Energy restore was submitted but readback differs; do not retry automatically.",
                    }), "invalid_request", tool
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed))
                await recovery.set_source(rid, _energy_recovery_snapshot(observed))
                await _record_version(
                    data, access_key, resource_type="energy", resource_id="preferences",
                    action="edit", before=before, after=observed, alias="Energy dashboard",
                    summary=_version_summary(
                        "energy.sources", count=len(observed.get("energy_sources") or []),
                        devices=sum(len(observed.get(key) or []) for key in _DEVICE_KEYS),
                    ),
                )
                return _tool_success(json.dumps({
                    "status": "verified", "recovery_id": rid,
                    **_scoped_body(observed, True, access_key, hass),
                }, default=str)), "allowed", tool
            except WsDispatchError as err:
                await recovery.mark(rid, "unknown", error="save_or_readback_failed")
                return _tool_uncertain({
                    "status": "unknown", "recovery_id": rid,
                    "message": f"Energy restore outcome is unknown ({err}); inspect before any retry.",
                }), "invalid_request", tool
            except BaseException:
                # Cancellation after dispatch deliberately leaves dispatching as
                # the durable uncertain state. Never infer that it did not apply.
                raise
            finally:
                recovery.leave(rid)
    except ConfigurationRecoveryError as err:
        return _tool_error(str(err)), "invalid_request", tool


async def async_restore_energy_prefs(
    snapshot: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData
) -> tuple[dict, str, str]:
    """Restore a whole Energy preferences snapshot (admin version rollback only).

    The one wholesale write, since reproducing the snapshot is the operation; a YAML version restore
    is likewise exempt. Reached only from async_restore_version, never from a tool.
    """
    tool = "edit_energy_config"
    if not isinstance(snapshot, dict):
        return _tool_error("This version is not a restorable Energy configuration."), "invalid_request", tool
    payload = {key: snapshot[key] for key in _PREFS_KEYS if isinstance(snapshot.get(key), list)}
    if not payload:
        return _tool_error("This version holds no Energy configuration to restore."), "invalid_request", tool
    recovery = data.config_recovery
    resource = "energy:preferences"
    try:
        async with recovery.resource(resource):
            before = await _read_prefs_raw(hass)
            # The stored form Core's schema makes of the snapshot (an older version
            # may predate its defaults), checked before anything is recorded.
            expected = {**before, **validate_ws_payload(hass, "energy/save_prefs", payload)}
            # A durable pre-image is taken before the wholesale save, so even an
            # administrator's rollback can itself be rolled back.
            rid = await recovery.begin(resource, "energy_version_restore", access_key.id,
                                       _energy_recovery_snapshot(before),
                                       expected=_energy_recovery_snapshot(expected))
            try:
                await recovery.mark(rid, "dispatching")
                try:
                    await async_ws_command(hass, "energy/save_prefs", payload)
                except WsCommandNotDispatchedError as err:
                    await recovery.mark(rid, "not_applied", error="save_rejected")
                    return _tool_error(f"Home Assistant rejected the Energy configuration: {err}"), "invalid_request", tool
                observed = await _read_prefs_raw(hass)
                if observed != expected:
                    await recovery.mark(rid, "partial", observed_hash=content_hash(observed))
                    # Not a restore, so no version: report it as the edit path does.
                    return _tool_uncertain({
                        "status": "partial", "saved": False, "recovery_id": rid,
                        "message": "Energy preferences were submitted, but the readback differs from the chosen "
                                   "version; inspect configuration recovery before retrying.",
                        **_scoped_body(observed, True, access_key, hass),
                    }), "invalid_request", "energy:preferences"
                await recovery.mark(rid, "verified", observed_hash=content_hash(observed))
                await recovery.set_source(rid, _energy_recovery_snapshot(observed))
            except WsDispatchError as err:
                _LOGGER.exception("restore energy preferences failed")
                await recovery.mark(rid, "unknown", error="save_or_readback_failed")
                return _tool_uncertain({
                    "status": "unknown", "saved": False, "recovery_id": rid, "retry_safe": False,
                    "message": redact_inaccessible_entity_ids_in_text(
                        f"The Energy restore outcome is unknown: {err} Inspect configuration recovery before retrying.",
                        access_key, hass),
                }), "invalid_request", "energy:preferences"
            finally:
                recovery.leave(rid)
    except ConfigurationRecoveryError as err:
        return _tool_error(f"Energy configuration was not restored: {err}"), "invalid_request", tool
    except WsDispatchError as err:
        _LOGGER.exception("restore energy preferences failed")
        return _tool_error(f"Home Assistant rejected the Energy configuration: {err}"), "invalid_request", tool
    await _record_version(
        data, access_key, resource_type="energy", resource_id="preferences",
        action="edit", before=before, after=observed, alias="Energy dashboard",
        summary=_version_summary(
            "energy.sources",
            count=len(observed.get("energy_sources") or []),
            devices=sum(len(observed.get(key) or []) for key in _DEVICE_KEYS),
        ),
    )
    return (
        _tool_success(json.dumps({"saved": True, **_scoped_body(observed, True, access_key, hass)}, default=str)),
        "allowed",
        "energy:preferences",
    )
