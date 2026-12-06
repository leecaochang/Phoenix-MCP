"""What an administrator write records in its audit row: the change, the target, or the action.

An edit records the values that changed as ``{"changed": {...}}``, nested like the object it
edits, with each changed value as ``{"from", "to"}``, or, for a list of plain values, as
``{"added", "removed"}``. A create names what it made, a delete what it removed, and an action
its target and inputs. A change too large for one row keeps the whole entries that fit and
counts the rest in ``omitted``, so the row stays valid JSON.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import json
from typing import Any

from ..audit import MAX_AUDIT_PAYLOAD_BYTES

# Room left under the row cap for what the audit scrubber adds (its markers can be longer
# than a short value they replace) and for the "omitted" count.
_ROW_BUDGET = MAX_AUDIT_PAYLOAD_BYTES - 256
# A longer text value or list is shortened before it is measured, so one value cannot use the row.
_TEXT_CHARS = 200
_LIST_ITEMS = 50
_SHORTENED = "..."
_MISSING = object()


def _short(value: Any) -> Any:
    """A JSON-able copy of a value with every long string shortened."""
    if isinstance(value, str):
        return value if len(value) <= _TEXT_CHARS else value[:_TEXT_CHARS] + _SHORTENED
    if isinstance(value, Mapping):
        return {str(k): _short(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set, frozenset)):
        items = sorted(value, key=str) if isinstance(value, (set, frozenset)) else list(value)
        kept = [_short(v) for v in items[:_LIST_ITEMS]]
        return kept + [f"+{len(items) - _LIST_ITEMS} more"] if len(items) > _LIST_ITEMS else kept
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return str(value)


def _leaves(before: Any, after: Any, path: tuple[str, ...]) -> Iterable[tuple[tuple[str, ...], dict[str, Any]]]:
    """Each changed value as (path, leaf), the leaf from ``_leaf``.

    Mappings are followed key by key, also against a side that is absent or None, so an added
    or removed entry shows as its own values; any other value is compared whole.
    """
    def nested(value: Any) -> bool:
        return isinstance(value, Mapping) or value is None or value is _MISSING

    if (isinstance(before, Mapping) or isinstance(after, Mapping)) and nested(before) and nested(after):
        old = before if isinstance(before, Mapping) else {}
        new = after if isinstance(after, Mapping) else {}
        for key in sorted({*old, *new}, key=str):
            yield from _leaves(old.get(key, _MISSING), new.get(key, _MISSING), (*path, str(key)))
        return
    old_value = None if before is _MISSING else _short(before)
    new_value = None if after is _MISSING else _short(after)
    if old_value != new_value:
        yield path, _leaf(old_value, new_value, before, after)


def _members(value: Any) -> list | None:
    """A list's members when every one is a plain value, so the list reads as a set; else None."""
    if value is None or value is _MISSING:
        return []
    if isinstance(value, (list, tuple)) and all(
            item is None or isinstance(item, (str, int, float, bool)) for item in value):
        return list(value)
    return None


def _leaf(old: Any, new: Any, before: Any, after: Any) -> dict[str, Any]:
    """A changed value as ``{"from", "to"}``, or a list of plain values as what it gained and lost."""
    old_members, new_members = _members(before), _members(after)
    if old_members is not None and new_members is not None and set(map(str, old_members)) != set(map(str, new_members)):
        added = [_short(item) for item in new_members if item not in old_members]
        removed = [_short(item) for item in old_members if item not in new_members]
        return {"added": added, "removed": removed}
    return {"from": old, "to": new}


def _place(tree: dict, path: tuple[str, ...], leaf: dict) -> None:
    for key in path[:-1]:
        tree = tree.setdefault(key, {})
    tree[path[-1]] = leaf


def changes(before: Mapping[str, Any], after: Mapping[str, Any], fields: Iterable[str] | None = None,
            **extra: Any) -> dict[str, Any]:
    """``{"changed": ...}`` for the values that differ between two objects, plus ``extra``.

    ``fields`` limits the comparison to those top-level names. Entries past the row budget are
    left out and counted in ``omitted``.
    """
    names = sorted(set(before) | set(after), key=str) if fields is None else sorted(fields)
    payload: dict[str, Any] = {**_short(extra), "changed": {}}
    size = len(json.dumps(payload, default=str))
    omitted = 0
    for name in names:
        for path, leaf in _leaves(before.get(name, _MISSING), after.get(name, _MISSING), (name,)):
            cost = len(json.dumps({"/".join(path): leaf}, default=str))
            if omitted or size + cost > _ROW_BUDGET:
                omitted += 1
                continue
            _place(payload["changed"], path, leaf)
            size += cost
    if omitted:
        payload["omitted"] = omitted
    return payload


def fields_of(obj: Any, names: Iterable[str]) -> dict[str, Any]:
    """The named attributes of an object (or keys of a mapping) as a plain dict."""
    if isinstance(obj, Mapping):
        return {name: obj.get(name) for name in names}
    return {name: getattr(obj, name, None) for name in names}


def target_of(obj: Any) -> dict[str, Any]:
    """What a row is about, by the id and name of an object that has both."""
    return {"id": getattr(obj, "id", None), "name": getattr(obj, "name", None)}


def created(**target: Any) -> dict[str, Any]:
    """``{"created": target}``: what a create made, by its id, name and key inputs."""
    return {"created": _short(target)}


def deleted(**target: Any) -> dict[str, Any]:
    """``{"deleted": target}``: what a delete removed, named so the row outlives it."""
    return {"deleted": _short(target)}


def action(name: str, target: Mapping[str, Any] | None = None, **inputs: Any) -> dict[str, Any]:
    """``{"action": name, "target": ..., **inputs}``: an action, what it acted on and its inputs."""
    payload: dict[str, Any] = {"action": name}
    if target is not None:
        payload["target"] = _short(dict(target))
    payload.update(_short(inputs))
    return payload
