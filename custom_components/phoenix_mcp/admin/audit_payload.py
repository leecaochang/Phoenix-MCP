"""What an administrator write records in its audit row: the change, the target, or the action.

An edit records the values that changed as ``{"changed": {...}}``, nested like the object it
edits, with each changed value as ``{"from", "to"}``, or, for a list of plain values, as
``{"added", "removed"}``. A create names what it made, a delete what it removed, and an action
its target and inputs. A change too large for one row keeps the whole entries that fit and
counts the rest in ``omitted``, measured as the audit log stores it, so the row stays valid JSON.
Values are compared whole and shortened only for display; a changed text shows the part where
it first differs.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import json
from typing import Any

from ..audit import MAX_AUDIT_PAYLOAD_BYTES, stored_payload_size

# Room left under the row cap for the "omitted" count and for what hiding entity IDs adds
# when Log entity IDs is off; what the scrubber adds is measured.
_ROW_BUDGET = MAX_AUDIT_PAYLOAD_BYTES - 256
# A longer text value or list is shortened before it is measured, so one value cannot use the row.
_TEXT_CHARS = 200
_LIST_ITEMS = 50
_SHORTENED = "..."
# Characters kept before the first difference when a long text changed past its shown part.
_LEAD_CHARS = 40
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
    old_value = None if before is _MISSING else before
    new_value = None if after is _MISSING else after
    if _canonical(old_value) != _canonical(new_value):
        yield path, _leaf(old_value, new_value)


def _plain(value: Any) -> Any:
    """A JSON-able copy of a value, a set in sorted order, nothing shortened."""
    if isinstance(value, Mapping):
        return {str(k): _plain(v) for k, v in value.items()}
    if isinstance(value, (set, frozenset)):
        return [_plain(v) for v in sorted(value, key=str)]
    if isinstance(value, (list, tuple)):
        return [_plain(v) for v in value]
    if value is None or isinstance(value, (str, bool, int, float)):
        return value
    return str(value)


def _canonical(value: Any) -> str:
    """A whole value as text that tells apart what ``==`` does not, such as False and 0."""
    return json.dumps(_plain(value), sort_keys=True)


def _first_difference(old: str, new: str) -> int:
    """Index of the first character where two texts differ, or the shorter one's length."""
    return next((index for index, (a, b) in enumerate(zip(old, new)) if a != b), min(len(old), len(new)))


def _from(text: str, start: int) -> str:
    """A text shortened from ``start``, marked when it does not begin there."""
    return (_SHORTENED if start else "") + _short(text[start:])


def _members(value: Any) -> list | None:
    """A list's members when every one is a plain value, so the list reads as a set; else None."""
    if value is None or value is _MISSING:
        return []
    if isinstance(value, (list, tuple)) and all(
            item is None or isinstance(item, (str, int, float, bool)) for item in value):
        return list(value)
    return None


def _leaf(before: Any, after: Any) -> dict[str, Any]:
    """A changed value as ``{"from", "to"}``, or a list of plain values as what it gained and lost.

    A long text whose shortened forms match is shown from shortly before its first difference;
    any other value whose shortened forms match is marked ``differs_past_shown``.
    """
    old_members, new_members = _members(before), _members(after)
    old_names, new_names = set(map(str, old_members or ())), set(map(str, new_members or ()))
    if old_members is not None and new_members is not None and old_names != new_names:
        added = [item for item in new_members if str(item) not in old_names]
        removed = [item for item in old_members if str(item) not in new_names]
        return {"added": _short(added), "removed": _short(removed)}
    old, new = _short(before), _short(after)
    if _canonical(old) != _canonical(new):
        return {"from": old, "to": new}
    if isinstance(before, str) and isinstance(after, str):
        start = max(0, _first_difference(before, after) - _LEAD_CHARS)
        return {"from": _from(before, start), "to": _from(after, start)}
    return {"from": old, "to": new, "differs_past_shown": True}


def _place(tree: dict, path: tuple[str, ...], leaf: dict) -> None:
    for key in path[:-1]:
        tree = tree.setdefault(key, {})
    tree[path[-1]] = leaf


def changes(before: Mapping[str, Any], after: Mapping[str, Any], fields: Iterable[str] | None = None,
            **extra: Any) -> dict[str, Any]:
    """``{"changed": ...}`` for the values that differ between two objects, plus ``extra``.

    ``fields`` limits the comparison to those top-level names. Entries past the row budget, as
    the audit log stores them after scrubbing, are left out and counted in ``omitted``.
    """
    names = sorted(set(before) | set(after), key=str) if fields is None else sorted(fields)
    shown = _short(extra)
    found = [entry for name in names
             for entry in _leaves(before.get(name, _MISSING), after.get(name, _MISSING), (name,))]
    size = stored_payload_size({**shown, "changed": {}})
    kept = 0
    for path, leaf in found:
        alone: dict[str, Any] = {}
        _place(alone, path, leaf)
        size += stored_payload_size(alone)
        if size > _ROW_BUDGET:
            break
        kept += 1
    # Each entry was measured alone; a scrub that reads its neighbours can still add to the whole.
    while True:
        payload: dict[str, Any] = {**shown, "changed": {}}
        for path, leaf in found[:kept]:
            _place(payload["changed"], path, leaf)
        if len(found) > kept:
            payload["omitted"] = len(found) - kept
        if not kept or stored_payload_size(payload) <= _ROW_BUDGET:
            return payload
        kept -= 1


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
