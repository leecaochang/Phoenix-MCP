"""Fix kinds: the one table that says which tool may fix which kind of finding, and on what.

The Health grant's write tools, its call checks and its approval binding all derive from
this table, so a new kind of fix is one entry and its target reader. A target is read from
a call's normalized arguments; a call whose target no open finding names is never queued.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
import json
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any

import yaml

from ..const import (
    CAP_ALLOW, CAP_CONFIRM, CAP_DENY, CAPABILITY_NAMES, DELETE_ENTITY_MAX_BATCH, HEALTH_READ_TOOLS,
    HEALTH_SECURITY_FIX_TOOL, SET_DEVICE_MAX_BATCH,
)
from ..edition import EDITION
from ..tool_contracts import normalize_tool_args
from .scope import FixBinding, HealthScope
from .tidy import device_area_confined, device_class_confined, icon_confined
from .webhook_fix import webhook_fix_confined

# Private arguments the server adds to a Health approval; a caller may never send them.
HEALTH_FINDING_ARG = "_health_findings"

_OTHER_SELECTORS = ("device_id", "area_id", "floor_id", "label_id")


def _string(args: Mapping[str, Any], key: str) -> str | None:
    value = args.get(key)
    return value if isinstance(value, str) and value else None


def _update_install_target(args: Mapping[str, Any]) -> str | None:
    """The one update entity an ``update.install`` call names, with no version pin."""
    if args.get("domain") != "update" or args.get("service") != "install":
        return None
    if any(args.get(key) for key in _OTHER_SELECTORS):
        return None
    data = args.get("service_data") or {}
    if not isinstance(data, Mapping) or any(key in data for key in ("version", "entity_id", *_OTHER_SELECTORS)):
        return None
    ids = args.get("entity_id")
    if isinstance(ids, str):
        ids = [ids]
    if not isinstance(ids, list) or len(ids) != 1 or not isinstance(ids[0], str):
        return None
    return ids[0].lower()


def _patch_arguments(arguments: Mapping[str, Any]) -> Mapping[str, Any]:
    """A patch_dashboard call in its normalized shape (url_path, changes with op).

    Dispatch sees what the caller sent, while the approval and its execution see the handler's
    normalized arguments, which do not normalize a second time.
    """
    normalized, error = normalize_tool_args("patch_dashboard", dict(arguments))
    return arguments if error else normalized


def _dashboard_target(args: Mapping[str, Any]) -> str | None:
    """The dashboard a normalized patch names; an omitted url_path is the default dashboard."""
    url_path = args.get("url_path")
    if url_path is None:
        return "lovelace"
    return url_path if isinstance(url_path, str) and url_path else None


# A list element under these keys is a card, view or section, never one reference.
_STRUCTURAL_LISTS = frozenset({"cards", "views", "sections"})
# Keys a fix may drop at a listed path: without them the card shows its default theme or icon, or opens nothing.
_REMOVABLE_KEYS = frozenset({"theme", "icon", "navigation_path", "back_path"})
# The one field of a list item that names something: removing that item drops just the reference.
_ITEM_FIELDS = ("entity", "user")


def _in_original_layout(path: list[Any], removed: Mapping[tuple[Any, ...], list[int]]) -> list[Any]:
    """A change's path in the layout before the patch, given the items earlier changes removed.

    Each change addresses the layout the ones before it left, so an index past a removed item
    names the item after it in the original list.
    """
    out: list[Any] = []
    for step in path:
        if isinstance(step, int) and not isinstance(step, bool):
            for gone in sorted(removed.get(tuple(out), ())):
                if gone <= step:
                    step += 1
        out.append(step)
    return out


def _is_reference(value: Any) -> bool:
    """Whether a value only names entities: an ID, a list of IDs, or a list item with its own name and icon."""
    if isinstance(value, str):
        return True
    if isinstance(value, list):
        return all(isinstance(item, str) for item in value)
    return (isinstance(value, Mapping) and isinstance(value.get("entity"), str)
            and all(key in ("entity", "name", "icon") and isinstance(item, str) for key, item in value.items()))


def dashboard_changes_confined(paths: tuple[str, ...], args: Mapping[str, Any]) -> bool:
    """Whether every change of a normalized patch repoints a listed path, removes one reference list
    item, or drops a listed theme, icon or link.

    A fix may repoint a broken reference, drop it from a list (of entities, users), or drop a theme,
    icon or navigation link that names nothing; it never adds new content, never removes a card, view
    or section, and never touches anything else. Changes are judged in order, each where it lands
    once the removals before it have shifted its list.
    """
    allowed = []
    for raw in paths:
        try:
            path = json.loads(raw)
        except ValueError:
            continue
        if isinstance(path, list):
            allowed.append(path)
    changes = args.get("changes")
    if not allowed or not isinstance(changes, list) or not changes:
        return False
    removed: dict[tuple[Any, ...], list[int]] = {}
    for change in changes:
        if not isinstance(change, Mapping) or not isinstance(change.get("path"), list):
            return False
        path, kind = _in_original_layout(change["path"], removed), change.get("op")
        if kind == "set" and path in allowed and _is_reference(change.get("value")):
            continue
        if kind == "remove" and path and isinstance(path[-1], int) and len(path) >= 2 \
                and path[-2] not in _STRUCTURAL_LISTS \
                and any(path == item or (item[:-1] == path and item[-1] in _ITEM_FIELDS) for item in allowed):
            removed.setdefault(tuple(path[:-1]), []).append(path[-1])
            continue
        if kind == "remove" and path in allowed and isinstance(path[-1], str) and path[-1] in _REMOVABLE_KEYS:
            continue
        return False
    return True


def _single(args: Mapping[str, Any], key: str) -> str | None:
    """One named object, never a batch: a fix changes exactly the object its finding names."""
    if args.get("entity_ids") is not None:
        return None
    return _string(args, key)


Batch = list[tuple[str, Mapping[str, Any]]]


def _entity_batch(args: Mapping[str, Any]) -> Batch | None:
    """Each entity a batch removal names, or None for a call that names one entity_id."""
    ids = args.get("entity_ids")
    if ids is None:
        return None
    return [(item, {"entity_id": item}) for item in ids if isinstance(item, str) and item] if isinstance(ids, list) else []


def _device_batch(args: Mapping[str, Any]) -> Batch | None:
    """Each device a set_device batch names, with its own change in the flat shape one call takes."""
    items = args.get("devices")
    if items is None:
        return None
    out: Batch = []
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, Mapping) or not isinstance(item.get("device_id"), str):
            return []
        normalized, error = normalize_tool_args("set_device", dict(item))
        if error:
            return []
        out.append((item["device_id"], normalized))
    return out


def _chunks(items: list[Any], size: int) -> list[list[Any]]:
    return [items[start:start + size] for start in range(0, len(items), size)]


def _remove_group(fixes: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Left-overs removed in as few approvals as the batch limit allows."""
    return [{"entity_ids": [str(fix["target"]) for fix in chunk]} for chunk in _chunks(fixes, DELETE_ENTITY_MAX_BATCH)]


def _area_group(fixes: list[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each device into its one suggested area, in as few approvals as the batch limit allows."""
    return [{"devices": [{"device_id": str(fix["target"]), "changes": {"area_id": str(fix["suggested"])}} for fix in chunk]}
            for chunk in _chunks(fixes, SET_DEVICE_MAX_BATCH)]


# A YAML template entry's own fields, as patch_yaml_config addresses them.
_YAML_PATCH_KEYS = frozenset({"file", "address", "change", "expected_hash"})


def yaml_template_target(args: Mapping[str, Any]) -> str:
    """The file a patch_yaml_config call writes: configuration.yaml unless it names another."""
    return _string(args, "file") or "configuration.yaml"


def yaml_template_confined(choices: tuple[str, ...], args: Mapping[str, Any]) -> bool:
    """One plain text value set at a spot the finding names in its YAML template entry: never a new key,
    a list, a mapping, a tag or anything removed, so a fix repoints a reference or rewrites a template's
    text and never adds an action."""
    if {key for key in args if not (isinstance(key, str) and key.startswith("_"))} - _YAML_PATCH_KEYS:
        return False
    address, change = args.get("address"), args.get("change")
    if not isinstance(address, Mapping) or address.get("kind") != "path" or not isinstance(address.get("value"), list):
        return False
    if not isinstance(change, Mapping) or change.get("kind") != "set" or not isinstance(change.get("content"), str):
        return False
    if json.dumps(address["value"]) not in choices:
        return False
    try:
        value = yaml.safe_load(change["content"])
    except yaml.YAMLError:  # a tag such as !secret or !include, or text that is not YAML
        return False
    return isinstance(value, str) and bool(value.strip())


# Security Checkup repairs through the Health-only tool: each action changes one object its finding names.
CORE_SECURITY_ACTIONS = ("revoke_key", "revoke_oauth", "delete_token", "app_protect", "theme_reset",
                         "area_remove", "floor_remove", "label_remove")
if set(EDITION.health_repair_actions) & set(CORE_SECURITY_ACTIONS):
    raise ValueError("edition Health repair actions reuse a core action")
# The edition's repairs (a YAML edit Health could only describe in the core) join them as actions.
SECURITY_ACTIONS = (*CORE_SECURITY_ACTIONS, *EDITION.health_repair_actions)


def security_fix(action: str, target: str) -> dict[str, str]:
    """The ``fix`` a security finding carries for one repair action."""
    return {"kind": f"security_{action}", "tool": HEALTH_SECURITY_FIX_TOOL, "target": f"{action}:{target}"}


def _security_target(action: str) -> Callable[[Mapping[str, Any]], str | None]:
    """The binding target of a call making this action: the action and its object together."""
    def target(args: Mapping[str, Any]) -> str | None:
        value = args.get("target")
        return f"{action}:{value}" if args.get("action") == action and isinstance(value, str) and value else None
    return target


def security_call(fix: Mapping[str, Any]) -> dict[str, Any] | None:
    """A security repair's whole call from its finding's fix: there is nothing to choose."""
    action, _, target = str(fix.get("target") or "").partition(":")
    return {"action": action, "target": target} if action in SECURITY_ACTIONS and target else None


def resolve_security_call(scope: HealthScope, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """A repair call naming its finding's ref as the target, with the object that open finding names.

    Agents get the ref, since the object itself can be an address or a name the masking hid. Any other
    target, or a ref whose finding has another action, stays as it is and is judged as written.
    """
    ref = arguments.get("target")
    bound = scope.binding(ref) if isinstance(ref, str) else None
    if bound is None or bound.tool != HEALTH_SECURITY_FIX_TOOL:
        return dict(arguments)
    action, _, target = bound.target.partition(":")
    return {**arguments, "target": target} if arguments.get("action") == action else dict(arguments)


@dataclass(frozen=True)
class FixKind:
    """One kind of fix: its tool, where its target is read from, whether it may join a plan, and
    what else a call must keep to (given the binding's allowed values and the normalized call)."""

    name: str
    tool: str
    target: Callable[[Mapping[str, Any]], str | None]
    plan: bool = True
    confine: Callable[[tuple[str, ...], Mapping[str, Any]], bool] | None = None
    # The whole call from the finding's fix, for a fix with nothing to choose: the panel queues it
    # for approval without asking the agent. None from it means this one has a choice to make.
    direct: Callable[[Mapping[str, Any]], dict[str, Any] | None] | None = None
    # Like ``direct``, for a call the manager builds from what the home holds now (a stored
    # automation); the builders sit in health/manager.py, which may read the home.
    built: bool = False
    # Every object a batch call names, with its own part of the call; each needs an open finding of
    # this kind, and each part must keep to ``confine`` as a single call would.
    batch: Callable[[Mapping[str, Any]], Batch | None] | None = None
    # The calls that fix a whole group of these findings at once, from their fixes, and which
    # findings such a group may take.
    group: Callable[[list[Mapping[str, Any]]], list[dict[str, Any]]] | None = None
    groupable: Callable[[Mapping[str, Any]], bool] = lambda fix: True


FIX_KINDS: Mapping[str, FixKind] = MappingProxyType({kind.name: kind for kind in (
    FixKind("update_install", "call_service", _update_install_target),
    # A firmware install can leave a device unreachable, so it never shares an approval.
    FixKind("firmware_install", "call_service", _update_install_target, plan=False),
    FixKind("reload_integration", "reload_integration", lambda args: _string(args, "entry_id")),
    FixKind("fix_repair", "fix_repair", lambda args: _string(args, "repair_ref")),
    # Only the operation the finding names: clearing an issue or relabelling a unit, never a sum change.
    FixKind("repair_statistic", "repair_statistic", lambda args: _string(args, "statistic_id"),
            confine=lambda operations, args: args.get("operation") in operations),
    FixKind("edit_automation", "edit_automation", lambda args: _string(args, "automation_id")),
    FixKind("edit_script", "edit_script", lambda args: _string(args, "script_id")),
    FixKind("edit_scene", "edit_scene", lambda args: _string(args, "scene_id")),
    FixKind("patch_dashboard", "patch_dashboard", _dashboard_target),
    FixKind("restart", "restart_ha", lambda args: "homeassistant", plan=False),
    # A backup made now, where and as Home Assistant's backup settings say: no name or location of its own.
    FixKind("backup_create", "create_backup", lambda args: "backup", plan=False,
            confine=lambda _choices, args: not {key for key in args if not key.startswith("_")},
            direct=lambda fix: {}),
    # Tidy-ups: a device's area, or a sensor's device class from those its unit allows; nothing else.
    FixKind("device_area", "set_device", lambda args: _single(args, "device_id"), confine=device_area_confined,
            batch=_device_batch, group=_area_group, groupable=lambda fix: bool(fix.get("suggested"))),
    FixKind("entity_device_class", "set_entity", lambda args: _single(args, "entity_id"), confine=device_class_confined),
    # An icon the frontend does not draw: cleared, so the entity shows its own, or set to another.
    FixKind("entity_icon", "set_entity", lambda args: _single(args, "entity_id"), confine=icon_confined,
            direct=lambda fix: {"entity_id": fix["target"], "changes": {"icon": None}}),
    # Mapping the Zigbee mesh slows it for up to two minutes, so it waits for an administrator and
    # runs alone; its map is kept for the next scans to judge.
    FixKind("zigbee_map", "scan_radio_network",
            lambda args: _string(args, "backend") if args.get("network") == "zigbee" else None, plan=False,
            direct=lambda fix: {"network": "zigbee", "backend": fix["target"]}),
    # Refreshing the Matter map asks every device again, so it waits for an administrator and runs
    # alone; the Matter server keeps the map it makes, and the next scan reads it from there.
    FixKind("matter_map", "scan_radio_network", lambda args: "matter" if args.get("network") == "matter" else None,
            plan=False, direct=lambda fix: {"network": "matter"}),
    # Z-Wave fixes for one device each, after an administrator approves; each runs alone.
    FixKind("zwave_routes", "rebuild_zwave_routes", lambda args: _string(args, "device_id"), plan=False,
            direct=lambda fix: {"device_id": fix["target"]}),
    FixKind("zwave_reinterview", "reinterview_radio_device", lambda args: _string(args, "device_id"), plan=False,
            direct=lambda fix: {"device_id": fix["target"]}),
    FixKind("zwave_remove_failed", "remove_zwave_failed_node", lambda args: _string(args, "device_id"), plan=False,
            direct=lambda fix: {"device_id": fix["target"]}),
    # A helper or script nothing uses: removed, one at a time, after an administrator approves.
    FixKind("unused_script", "delete_script", lambda args: (_string(args, "script_id") or "").removeprefix("script.") or None,
            plan=False,
            direct=lambda fix: {"script_id": fix["target"]}),
    FixKind("unused_helper", "delete_helper", lambda args: _string(args, "helper_id"), plan=False,
            confine=lambda choices, args: args.get("helper_type") in choices,
            direct=lambda fix: {"helper_type": (fix.get("choices") or [""])[0], "helper_id": fix["target"]}),
    # Zigbee2MQTT not reporting offline devices: turned on, then Zigbee2MQTT restarts, so it runs alone.
    FixKind("zigbee_availability", "enable_zigbee_availability", lambda args: "z2m", plan=False,
            direct=lambda fix: {}),
    # No preferred Thread network: one of the stored ones becomes it; with one stored, nothing to choose.
    FixKind("thread_preferred", "set_thread_preferred_network",
            lambda args: "thread" if _string(args, "extended_pan_id") else None, plan=False,
            confine=lambda choices, args: str(args.get("extended_pan_id") or "").lower() in choices,
            direct=lambda fix: {"extended_pan_id": fix["choices"][0]} if len(fix.get("choices") or []) == 1 else None),
    # An entity its integration no longer provides: its registry entry is removed, one or many at once.
    FixKind("entity_remove", "delete_entity", lambda args: _single(args, "entity_id"),
            direct=lambda fix: {"entity_id": fix["target"]}, batch=_entity_batch, group=_remove_group),
    # A device with no entity: its one integration removes it, after an administrator approves. The tool
    # binds the owner it resolved as config_entry_id, and refuses one that does not own the device.
    FixKind("device_remove", "remove_device", lambda args: _string(args, "device_id"), plan=False,
            confine=lambda _choices, args: {key for key in args if not key.startswith("_")} <= {"device_id", "config_entry_id"},
            direct=lambda fix: {"device_id": fix["target"]}),
    # A Template helper's references: its options edited through the helper's own settings flow.
    FixKind("edit_template_helper", "edit_helper", lambda args: _string(args, "helper_id"),
            confine=lambda choices, args: args.get("helper_type") in choices),
    # A device that measures energy, added to the Energy dashboard as an individual device: only one the
    # finding lists, with at most a name of its own.
    FixKind("energy_add_device", "edit_energy_config",
            lambda args: "energy" if args.get("operation", args.get("op")) == "add_device" else None,
            confine=lambda choices, args: args.get("op") == "add_device" and args.get("statistic") in choices
            and {key for key in args if not key.startswith("_")} <= {"op", "statistic", "name"},
            direct=lambda fix: {"operation": "add_device", "target": {"kind": "statistic", "id": fix["choices"][0]},
                                "changes": {}} if len(fix.get("choices") or []) == 1 else None),
    # A blueprint nothing uses, removed with a copy to restore; Core refuses while anything uses it.
    FixKind("unused_blueprint", "delete_blueprint",
            lambda args: f"{args['domain']}/{args['path']}" if isinstance(args.get("domain"), str)
            and isinstance(args.get("path"), str) else None, plan=False,
            confine=lambda _choices, args: {key for key in args if not key.startswith("_")} <= {"domain", "path"},
            direct=lambda fix: dict(zip(("domain", "path"), str(fix["target"]).split("/", 1)))),
    # A YAML template entry's broken reference or template text (Pro, which offers it on findings in
    # configuration.yaml or the one file template loads): one text value at a spot the finding names.
    # Pro's patch_yaml_config reloads templates after a Health grant's approved patch.
    FixKind("edit_yaml_template", "patch_yaml_config", yaml_template_target, plan=False, confine=yaml_template_confined),
    # A webhook trigger open to the internet: local_only turned on in the stored automation, nothing else.
    FixKind("webhook_local_only", "edit_automation", lambda args: _string(args, "automation_id"), plan=False,
            built=True, confine=webhook_fix_confined),
    # Security repairs through the Health-only tool, one object each, after an administrator approves.
    *(FixKind(f"security_{action}", HEALTH_SECURITY_FIX_TOOL, _security_target(action), plan=False,
              direct=security_call) for action in SECURITY_ACTIONS),
)})


def manual_step(finding: Mapping[str, Any]) -> str | None:
    """The step by hand a finding shows when this edition has no fix for it: its own, or the one a fix
    from another edition replaced when the scan stored it."""
    fix = finding.get("fix")
    if isinstance(fix, Mapping) and fix.get("kind") not in FIX_KINDS:
        return finding.get("manual") or fix.get("manual")
    return finding.get("manual")


HEALTH_FIX_TOOLS = frozenset(kind.tool for kind in FIX_KINDS.values())

# The grant reads freely and every fix capability waits for an administrator. update.install needs
# cap_restart or, for ESPHome firmware, cap_esphome_flash; reloading an integration needs
# cap_integration_write, whose other tools the allowlist refuses.
_HEALTH_ALLOW = frozenset({
    "cap_config_read", "cap_search", "cap_registry_read", "cap_log_read", "cap_traces", "cap_diagnostics",
    "cap_template_render", "cap_yaml_edit",
})
_HEALTH_CONFIRM = frozenset({
    "cap_automation_write", "cap_script_write", "cap_scene_write", "cap_lovelace_write", "cap_statistics_write",
    "cap_integration_reconfigure", "cap_integration_write", "cap_restart", "cap_esphome_flash", "cap_registry_write",
    "cap_radio_write", "cap_helper_write", "cap_backup", "cap_energy_write", "cap_blueprint_write",
})
HEALTH_CAPS: Mapping[str, str] = MappingProxyType({
    name: CAP_ALLOW if name in _HEALTH_ALLOW else CAP_CONFIRM if name in _HEALTH_CONFIRM else CAP_DENY
    for name in CAPABILITY_NAMES
})
if not (_HEALTH_ALLOW | _HEALTH_CONFIRM) <= set(CAPABILITY_NAMES):
    raise ValueError("Health capabilities name an unknown capability")
# Everything a Health grant may call; every other tool is refused before its handler runs.
HEALTH_TOOLS = HEALTH_READ_TOOLS | HEALTH_FIX_TOOLS


# The read whose content_hash each Health fix tool that replaces stored content needs.
_HASH_SOURCES: Mapping[str, str] = MappingProxyType({
    "edit_automation": "get_automation", "edit_script": "get_script", "edit_scene": "get_scene",
    "patch_dashboard": "a get_dashboard_config search of that dashboard",
    "patch_yaml_config": "get_yaml_config of that file",
})


def health_call_refusal(scope: HealthScope, tool: str, arguments: Mapping[str, Any]) -> str | None:
    """Why a Health grant may not make this call, or None when it may."""
    if tool not in HEALTH_TOOLS:
        return "A Health checkup cannot use this tool."
    if any(isinstance(key, str) and key.startswith("_health") for key in arguments):
        return "Health finding bindings are server-owned."
    expected = arguments.get("expected_hash")
    if tool in _HASH_SOURCES and not (isinstance(expected, str) and expected.strip()):
        # Named here: without it the call matches no finding, which would hide the real omission.
        return (f"expected_hash is required: pass the content_hash from {_HASH_SOURCES[tool]}, so the fix "
                "cannot overwrite a change made since that read.")
    if tool in HEALTH_FIX_TOOLS and not matching_bindings(scope, tool, arguments):
        return ("A Health checkup can only change something to fix an open finding from the current scan, "
                "using that finding's own fix.")
    return None


def _public(arguments: Mapping[str, Any]) -> dict[str, Any]:
    """A call's own arguments, without the private keys an approval adds (target bindings, guardrail
    fingerprints). The approved executor rechecks with them attached, and the tool contracts refuse
    any key they do not define; a caller's own _health keys are refused before this."""
    return {key: value for key, value in arguments.items() if not (isinstance(key, str) and key.startswith("_"))}


def call_target(tool: str, arguments: Mapping[str, Any]) -> str | None:
    """The object a fix-tool call would change, read as the tool's handler reads it."""
    arguments = _public(arguments)
    args: Mapping[str, Any] = arguments
    if tool in ("call_service", "set_device", "set_entity"):
        normalized, error = normalize_tool_args(tool, dict(arguments))
        if error:
            return None
        args = normalized
    elif tool == "patch_dashboard":
        args = _patch_arguments(arguments)
    for kind in FIX_KINDS.values():
        if kind.tool == tool and (target := kind.target(args)) is not None:
            return target
    return None


def _batch_bindings(scope: HealthScope, tool: str, arguments: Mapping[str, Any]) -> tuple[FixBinding, ...] | None:
    """For a call naming several objects: every one's open finding, or nothing when any has none.

    None when no fix kind of this tool reads a batch from these arguments.
    """
    for kind in FIX_KINDS.values():
        if kind.tool != tool or kind.batch is None or (parts := kind.batch(arguments)) is None:
            continue
        found: list[FixBinding] = []
        for target, part in parts:
            bound = tuple(item for item in scope.bindings_for(tool, target) if item.kind == kind.name
                          and (kind.confine is None or kind.confine(item.paths, part)))
            if not bound:
                return ()
            found.extend(item for item in bound if item not in found)
        return tuple(found) if parts else ()
    return None


def matching_bindings(scope: HealthScope, tool: str, arguments: Mapping[str, Any]) -> tuple[FixBinding, ...]:
    """Open findings this call would fix; empty when it fixes none. A batch call fixes only when
    every object it names has an open finding."""
    arguments = _public(arguments)
    if tool == HEALTH_SECURITY_FIX_TOOL:
        arguments = resolve_security_call(scope, arguments)
    if (batch := _batch_bindings(scope, tool, arguments)) is not None:
        return batch
    target = call_target(tool, arguments)
    if target is None:
        return ()
    if tool == "restart_ha":
        return tuple(item for item in scope.bindings if item.tool == "restart_ha") if scope.restart_pending else ()
    found = scope.bindings_for(tool, target)
    if tool == "patch_dashboard":
        patch = _patch_arguments(arguments)
        found = tuple(item for item in found if dashboard_changes_confined(item.paths, patch))
    confined = [kind for kind in FIX_KINDS.values() if kind.tool == tool and kind.confine is not None]
    if confined:
        normalized, error = normalize_tool_args(tool, dict(arguments))
        if error:
            return ()
        # A kind with no confine keeps its target only (edit_automation beside the webhook fix).
        found = tuple(item for item in found
                      if (kind := FIX_KINDS.get(item.kind)) is not None
                      and (kind.confine is None or kind.confine(item.paths, normalized)))
    return found
