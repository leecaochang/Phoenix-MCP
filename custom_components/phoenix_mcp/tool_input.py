"""Bounded JSON admission and validation of Phoenix-owned nested objects."""

from __future__ import annotations

from contextvars import ContextVar
import math
import json
import re
from typing import Any, TypeVar

from .const import (
    MAX_REQUEST_BODY_BYTES, TOOL_INPUT_MAX_DEPTH, TOOL_INPUT_MAX_NODES, TARGET_SELECTOR_KEYS,
)
from .tool_defs import _ENTITY_TOOL_DEFS, _NATIVE_TOOL_DEFS, _SYSTEM_TOOL_DEFS


_SCHEMAS = {definition["name"]: definition["inputSchema"]
            for definition in (*_ENTITY_TOOL_DEFS, *_SYSTEM_TOOL_DEFS)}
_PUBLIC_SCHEMAS = {**_SCHEMAS, **{definition["name"]: definition["inputSchema"]
                                  for definition in _NATIVE_TOOL_DEFS}}
_CONTAINER_TYPES = ("object", "array")
_INVALID_TEXT = "Tool arguments must be valid Unicode text."
_NATIVE_TOOLS = frozenset(definition["name"] for definition in _NATIVE_TOOL_DEFS)
_INTEGER_TEXT = re.compile(r"-?\d+")
_NUMBER_TEXT = re.compile(r"-?\d+(\.\d+)?")
_IDENTIFIER = re.compile(r"[\w.-]+")
_STATE_VALUES = frozenset({"in_state", "not_in_state"})


# How one call's arguments were read when they arrived in an older or Home
# Assistant shape that names one request unambiguously: the call runs, and the
# result says how it was read so the next call can send the current shape.
# Collected per tools/call by _call_tool; None outside one.
_argument_notes: ContextVar[list[str] | None] = ContextVar("phoenix_mcp_argument_notes", default=None)


def note_argument_adjustment(text: str) -> None:
    """Record one reading of the current call's arguments for its result."""
    notes = _argument_notes.get()
    if notes is not None and text not in notes:
        notes.append(text)


_Outcome = TypeVar("_Outcome", bound=str)


def with_argument_notes(result: tuple[dict, _Outcome, str], notes: list[str]) -> tuple[dict, _Outcome, str]:
    """Attach the call's argument readings to its result, a JSON object's field or a text line."""
    if not notes:
        return result
    content, outcome, resource = result
    items = list(content.get("content") or [])
    first = items[0].get("text") if items and isinstance(items[0], dict) else None
    try:
        body = json.loads(first) if isinstance(first, str) and first.startswith("{") else None
    except ValueError:
        body = None
    if isinstance(body, dict):
        body["arguments_adjusted"] = notes
        items[0] = {**items[0], "text": json.dumps(body, default=str)}
    else:
        items.append({"type": "text", "text": "Arguments adjusted: " + " ".join(notes)})
    # Keep a server-owned result type (refused before write, outcome unknown): a plain
    # copy would turn a refusal that wrote nothing into a barrier.
    return type(content)({**content, "content": items}), outcome, resource


def _reject_non_finite(_value: str) -> None:
    """Reject NaN and Infinity as a json.loads parse_constant hook; they defeat range checks."""
    raise ValueError("Non-finite JSON numbers are not allowed.")


def _parse_finite_float(value: str) -> float:
    """Reject exponent overflow as well as literal non-finite constants."""
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Non-finite JSON numbers are not allowed.")
    return result


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Build a JSON object, refusing a key that appears twice in it."""
    built = dict(pairs)
    if len(built) != len(pairs):
        raise ValueError("Repeated JSON object keys are not allowed.")
    return built


def parse_json_body(body: bytes, *, unique_keys: bool = False) -> Any:
    """Parse one HTTP body: strict UTF-8 without a BOM, finite numbers, no lone surrogate.

    Raises ValueError or RecursionError; with ``unique_keys`` also for an object that repeats
    a key, which other readers of the same body may resolve differently. A surrogate escape
    parses, then fails the encode, since every later serialization of the value would.
    """
    parsed = json.loads(
        body.decode("utf-8"), parse_constant=_reject_non_finite, parse_float=_parse_finite_float,
        object_pairs_hook=_unique_object if unique_keys else None,
    )
    json.dumps(parsed, ensure_ascii=False).encode("utf-8")
    return parsed


def decode_container_strings(tool: str, arguments: dict) -> dict:
    """Accept an object or array argument that a client sent as JSON text.

    Only for a top-level parameter that cannot be a string, and only when it parses to a
    declared container type. The caller re-applies the admission bounds to the result.
    """
    properties = _PUBLIC_SCHEMAS.get(tool, {}).get("properties", {})
    decoded_arguments: dict | None = None
    for name, value in arguments.items():
        schema = properties.get(name)
        if not isinstance(value, str) or not isinstance(schema, dict):
            continue
        kinds = schema.get("type")
        kinds = [kinds] if isinstance(kinds, str) else kinds
        if not isinstance(kinds, list):
            items = _list_text(name, schema, value)
            if items is not None:
                decoded_arguments = decoded_arguments if decoded_arguments is not None else dict(arguments)
                decoded_arguments[name] = items
                note_argument_adjustment(f"Read {name} text as a list of {len(items)}; send a JSON array next time.")
            continue
        if "string" in kinds:
            continue
        wanted = [kind for kind in kinds if kind in _CONTAINER_TYPES]
        text = value.strip()
        if not wanted or not text.startswith(("{", "[")):
            continue
        try:
            decoded = json.loads(text)
        except (ValueError, RecursionError):
            continue
        if any(_matches_type(decoded, kind) for kind in wanted):
            decoded_arguments = decoded_arguments if decoded_arguments is not None else dict(arguments)
            decoded_arguments[name] = decoded
    return arguments if decoded_arguments is None else decoded_arguments


def _list_text(name: str, schema: dict, value: str) -> list[str] | None:
    """Return the list in text sent for a field taking one string or a list of them.

    Takes JSON array text and bracketed bare identifiers; a state reads only JSON. Commas
    split entity IDs alone, so a state of "1,234" stays as sent.
    """
    if not any(isinstance(choice, dict) and choice.get("type") == "array" for choice in schema.get("oneOf") or ()):
        return None
    text = value.strip()
    if text.startswith("["):
        try:
            decoded = json.loads(text)
        except (ValueError, RecursionError):
            items = [item.strip() for item in text[1:-1].split(",")] if text.endswith("]") else []
            if name in _STATE_VALUES or not items or not all(_IDENTIFIER.fullmatch(item) for item in items):
                return None
            return items
        return decoded if isinstance(decoded, list) and decoded and all(isinstance(i, str) for i in decoded) else None
    if name in ("entity_id", "entity_ids") and "," in text:
        ids = [item.strip() for item in text.split(",") if item.strip()]
        return ids or None
    return None


def _serialized_size(text: str) -> int:
    """A string's size as JSON in UTF-8. Raises UnicodeEncodeError on a lone surrogate."""
    return len(json.dumps(text, ensure_ascii=False).encode("utf-8"))


def tool_arguments_error(arguments: object) -> str | None:
    """Bound tool arguments, on every route, before internal calls and persisted executors.
    Holds size, depth, JSON shape, finite numbers and valid Unicode, returning the refusal or
    None. A lone surrogate would break later serialization of a state or registry. Depth also
    terminates cycles.
    """
    if not isinstance(arguments, dict):
        return "Tool arguments must be an object."
    pending: list[tuple[object, int]] = [(arguments, 0)]
    nodes, payload_bytes = 0, 0
    while pending:
        item, depth = pending.pop()
        nodes += 1
        if depth > TOOL_INPUT_MAX_DEPTH or nodes > TOOL_INPUT_MAX_NODES:
            return "Tool arguments exceed the nesting or item limit."
        if isinstance(item, (dict, list)):
            if len(item) + len(pending) + nodes > TOOL_INPUT_MAX_NODES:
                return "Tool arguments exceed the nesting or item limit."
            payload_bytes += 2 + max(0, len(item) - 1)
            if isinstance(item, dict):
                payload_bytes += len(item)
                if any(not isinstance(key, str) for key in item):
                    return "Tool argument object keys must be strings."
                for key in item:
                    if len(key) > MAX_REQUEST_BODY_BYTES:
                        return "Tool arguments exceed the size limit."
                    try:
                        payload_bytes += _serialized_size(key)
                    except UnicodeEncodeError:
                        return _INVALID_TEXT
                    if payload_bytes > MAX_REQUEST_BODY_BYTES:
                        return "Tool arguments exceed the size limit."
                pending.extend((value, depth + 1) for value in item.values())
            else:
                pending.extend((value, depth + 1) for value in item)
        elif isinstance(item, str):
            if len(item) > MAX_REQUEST_BODY_BYTES:
                return "Tool arguments exceed the size limit."
            try:
                payload_bytes += _serialized_size(item)
            except UnicodeEncodeError:
                return _INVALID_TEXT
        elif isinstance(item, (int, float)) and not isinstance(item, bool):
            try:
                if not math.isfinite(item):
                    return "Non-finite numbers are not allowed."
            except OverflowError:
                return "Tool argument numbers exceed the supported range."
            payload_bytes += len(str(item))
        elif item is not None and not isinstance(item, bool):
            return "Tool arguments must contain JSON values."
        else:
            payload_bytes += 4 if item is None or item is True else 5
        if payload_bytes > MAX_REQUEST_BODY_BYTES:
            return "Tool arguments exceed the size limit."
    return None


def _matches_type(value: Any, kind: str) -> bool:
    return {
        "null": value is None,
        "object": isinstance(value, dict),
        "array": isinstance(value, list),
        "string": isinstance(value, str),
        "boolean": isinstance(value, bool),
        # JSON Schema counts a whole-valued float as an integer, as Assist's engine does.
        "integer": (isinstance(value, int) and not isinstance(value, bool))
        or (isinstance(value, float) and value.is_integer()),
        "number": isinstance(value, (int, float)) and not isinstance(value, bool),
    }.get(kind, False)


_SCALAR_TYPES = frozenset({"string", "integer", "number", "boolean", "null"})


def _kinds(schema: dict) -> list[str]:
    kinds = schema.get("type")
    return [kinds] if isinstance(kinds, str) else list(kinds) if isinstance(kinds, list) else []


def _whole_integers(value: Any, schema: Any) -> Any:
    """Turn whole-valued floats into ints wherever the schema allows an integer but no other number."""
    if not isinstance(schema, dict):
        return value
    kinds = _kinds(schema)
    if isinstance(value, float) and value.is_integer() and "integer" in kinds and "number" not in kinds:
        return int(value)
    if isinstance(value, dict) and isinstance(schema.get("properties"), dict):
        properties = schema["properties"]
        changed = {key: _whole_integers(item, properties.get(key)) for key, item in value.items()}
        return changed if any(changed[key] is not value[key] for key in value) else value
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        changed_items = [_whole_integers(item, schema["items"]) for item in value]
        return changed_items if any(new is not old for new, old in zip(changed_items, value)) else value
    return value


def _native_shape(value: Any, schema: dict) -> Any:
    """Take the shapes HA's native tools accept: "light" for ["light"], "50" for 50.

    Mirrors cv.ensure_list and vol.Coerce. A string is never read as absent.
    """
    if not isinstance(value, str):
        return value
    kinds, text = _kinds(schema), value.strip()
    items = schema.get("items")
    if "array" in kinds and text and isinstance(items, dict) and _kinds(items) == ["string"]:
        return [value]
    read = _number_from_text(text, kinds)
    return value if read is None else read


def _number_from_text(text: str, kinds: list[str]) -> int | float | None:
    """Return the number ``text`` spells for a field of these kinds, or None.

    Magnitudes JSON admission refuses stay as text for the type check, which names the field.
    """
    try:
        if "integer" in kinds and _INTEGER_TEXT.fullmatch(text):
            read: int | float = int(text)
        elif "number" in kinds and _NUMBER_TEXT.fullmatch(text):
            read = float(text)
        else:
            return None
        return read if math.isfinite(read) else None
    except (ValueError, OverflowError):
        return None


def _scalar_error(name: str, value: Any, schema: dict, kinds: list[str]) -> str | None:
    """Name the schema field and its rule, never the value."""
    if value is None:
        return None if "null" in kinds else f"{name} must not be null."
    if not any(_matches_type(value, kind) for kind in kinds if kind != "null"):
        wanted = {"string": "a string", "integer": "an integer", "number": "a number", "boolean": "true or false"}
        return f"{name} must be {' or '.join(wanted.get(kind, kind) for kind in kinds if kind != 'null')}."
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{name} must be at least {schema['minimum']}."
        if "maximum" in schema and value > schema["maximum"]:
            return f"{name} must be at most {schema['maximum']}."
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            return f"{name} must be greater than {schema['exclusiveMinimum']}."
        if "exclusiveMaximum" in schema and value >= schema["exclusiveMaximum"]:
            return f"{name} must be less than {schema['exclusiveMaximum']}."
    if isinstance(value, str):
        if len(value) < schema.get("minLength", 0):
            return f"{name} must be at least {schema['minLength']} characters."
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            return f"{name} must be at most {schema['maxLength']} characters."
        if isinstance(schema.get("pattern"), str) and re.search(schema["pattern"], value) is None:
            return f"{name} has an invalid format."
    return None


def _scalar_text(name: str, value: Any, schema: dict) -> Any:
    """A number or boolean sent as its canonical text, for a field that takes no text.

    Some clients send every argument as a string. "10", "2.5" and "true" are
    the value they spell; any other text stays for the type check to refuse.
    """
    kinds = _kinds(schema)
    if not isinstance(value, str) or "string" in kinds:
        return value
    text = value.strip()
    read: Any = _number_from_text(text, kinds)
    if read is None:
        read = text.lower() == "true" if "boolean" in kinds and text.lower() in ("true", "false") else value
    if read is not value:
        note_argument_adjustment(f"Read {name} text {json.dumps(value[:40])} as {json.dumps(read)}.")
    return read


def _enum_case(name: str, value: Any, schema: dict) -> Any:
    """The schema's own spelling of an enum value sent in another case.

    Some handlers fold case and others do not, so "Day" worked for one tool and
    was refused by the next; one rule here makes them agree.
    """
    allowed = schema.get("enum")
    if not isinstance(value, str) or not isinstance(allowed, list) or value in allowed:
        return value
    matches = [item for item in allowed if isinstance(item, str) and item.casefold() == value.strip().casefold()]
    if len(matches) != 1:
        return value
    note_argument_adjustment(f"Read {name} {json.dumps(value[:40])} as {json.dumps(matches[0])}.")
    return matches[0]


# Empty on a read means "not given", except for a compare-and-swap token. An
# empty object can be the request itself (select {} with in_state scans every
# entity, input {} renders a blueprint without inputs), so it is kept.
_MEANINGFUL_EMPTY = frozenset({"expected_hash"})
# Page and wait sizes a read clamps to its maximum instead of refusing.
_CLAMPED = frozenset({"limit", "timeout"})


def scalar_arguments(tool: str, arguments: dict, *, read_only: bool = False) -> tuple[dict, str | None]:
    """Hold top-level arguments to the advertised schema; return (arguments, refusal).
    Refuses missing required values and bad scalars; enums, null and unions stay with
    handlers. Writes stay strict, while reads accept canonical text, empty placeholders and
    capped limits, noted.
    """
    schema = _PUBLIC_SCHEMAS.get(tool)
    if schema is None:
        return arguments, None
    properties = schema.get("properties", {})
    required = schema.get("required", [])
    for name in required:
        if name not in arguments:
            if name == "expected_hash":
                return arguments, ("Missing required argument: expected_hash. Pass the content_hash from your "
                                   "latest read of what this call replaces.")
            return arguments, f"Missing required argument: {name}."
    result = dict(arguments)
    for name, value in arguments.items():
        field = properties.get(name)
        if not isinstance(field, dict) or any(key in field for key in ("anyOf", "oneOf", "allOf")):
            continue
        kinds = _kinds(field)
        if (read_only and value in (None, "", []) and name not in required
                and name not in _MEANINGFUL_EMPTY):
            del result[name]
            note_argument_adjustment(f"Read empty {name} as not given.")
            continue
        if value is None:
            # What null means stays the handler's call: for some fields it is
            # absence, for a safety token such as expected_hash it must refuse.
            continue
        if tool in _NATIVE_TOOLS:
            value = _native_shape(value, field)
        elif read_only:
            value = _enum_case(name, _scalar_text(name, value, field), field)
        converted = _whole_integers(value, field)
        if (read_only and name in _CLAMPED and isinstance(converted, (int, float)) and not isinstance(converted, bool)
                and "maximum" in field and converted > field["maximum"]):
            note_argument_adjustment(f"{name} {converted} is above its maximum, so {field['maximum']} was used.")
            converted = field["maximum"]
        if kinds and set(kinds) <= _SCALAR_TYPES and (error := _scalar_error(name, converted, field, kinds)):
            return arguments, error
        result[name] = converted
    return (arguments if result == arguments and all(result[k] is arguments[k] for k in result) else result), None


def _schema_error(value: Any, schema: dict, path: str) -> str | None:
    """Validate only the small schema vocabulary used by owned control objects.

    A refusal names the field and what it takes (the schema's own types, values
    and keys), never the caller's value, so the next call can be right.
    """
    choices = schema.get("oneOf")
    if choices and not any(_schema_error(value, choice, path) is None for choice in choices):
        choice_kinds = [str(choice.get("type")) for choice in choices if isinstance(choice, dict) and choice.get("type")]
        return (f"{path} must be {' or '.join(dict.fromkeys(choice_kinds))}." if choice_kinds
                else f"{path} has an invalid type or value.")
    kinds = schema.get("type")
    if isinstance(kinds, str):
        kinds = [kinds]
    if kinds and not any(_matches_type(value, kind) for kind in kinds):
        return f"{path} must be {' or '.join(kinds)}."
    if "enum" in schema and value not in schema["enum"]:
        allowed = schema["enum"]
        return (f"{path} must be one of: {', '.join(str(item) for item in allowed)}." if len(allowed) <= 24
                else f"{path} must be one of the supported values.")
    if isinstance(value, dict):
        properties = schema.get("properties", {})
        extra = schema.get("additionalProperties", True)
        unknown = [key for key in value if key not in properties]
        if extra is False and unknown:
            named = json.dumps(str(unknown[0])[:60], ensure_ascii=True)
            return f"{path} contains unsupported fields ({named}); it takes {', '.join(sorted(properties))}."
        missing = [key for key in schema.get("required", []) if key not in value]
        if missing:
            return f"{path} is missing a required field: {', '.join(missing)}."
        if len(value) < schema.get("minProperties", 0):
            return f"{path} must be a non-empty object."
        for key, item in value.items():
            child = properties.get(key, extra if isinstance(extra, dict) else {})
            if child:
                error = _schema_error(item, child, f"{path}.{key}" if key in properties else path)
                if error:
                    return error
    elif isinstance(value, list):
        if not schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", TOOL_INPUT_MAX_NODES):
            return f"{path} must have {schema.get('minItems', 0)} to {schema.get('maxItems', TOOL_INPUT_MAX_NODES)} items."
        if schema.get("uniqueItems") and any(item in value[:index] for index, item in enumerate(value)):
            return f"{path} must not contain duplicate items."
        for index, item in enumerate(value):
            error = _schema_error(item, schema.get("items", {}), f"{path}[{index}]")
            if error:
                return error
    elif isinstance(value, str):
        if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", MAX_REQUEST_BODY_BYTES):
            return f"{path} has an invalid length."
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", -math.inf) or value > schema.get("maximum", math.inf):
            bounds = [f"at least {schema['minimum']}"] if "minimum" in schema else []
            bounds += [f"at most {schema['maximum']}"] if "maximum" in schema else []
            return f"{path} must be {' and '.join(bounds)}."
    return None


def nested_argument_error(tool: str, arguments: dict) -> str | None:
    """Reject closed nested shape mistakes without rejecting outer extra keys.

    Open HA configuration and service-data dictionaries keep their native
    validators. Call after the owning capability's denial check.
    """
    for name, schema in _SCHEMAS.get(tool, {}).get("properties", {}).items():
        if name not in arguments or schema.get("type") not in ("object", "array"):
            continue
        error = _schema_error(arguments[name], schema, name)
        if error:
            return error
    for name in ("projection", "scope", "lookup", "target", "address", "change"):
        if name not in _SCHEMAS.get(tool, {}).get("properties", {}):
            continue
        value = arguments.get(name)
        if not isinstance(value, dict):
            continue
        kind = value.get("kind")
        allowed: set[str] | None = None
        if name == "projection":
            allowed = {"kind", "fields"} if kind == "fields" else {"kind"}
        elif name == "target" and tool == "get_logbook":
            allowed = {"kind", "id"} if kind == "context" else {"kind", "entity_ids", "device_ids"}
        elif name == "target" and tool == "edit_energy_config":
            allowed = {"kind", {"statistic": "id", "device_name": "name", "source": "source_type"}[str(kind)]}
        elif name == "change" and kind == "remove":
            allowed = {"kind"}
        if allowed is not None and set(value) - allowed:
            return f"{name} contains fields incompatible with its kind."
    if tool in {"call_service", "dry_run_service"}:
        for target in arguments.get("targets", []):
            if target["kind"] == "all" and "ids" in target:
                return "targets with kind all must omit ids."
    if tool == "edit_energy_config" and isinstance(arguments.get("changes"), dict):
        operation = arguments.get("operation")
        changes = arguments["changes"]
        if operation in ("remove_device", "remove_source") and changes:
            return "changes must be empty for a removal."
        allowed_changes: set[str] | None = None
        if operation in ("add_device", "rename_device"):
            allowed_changes = {"name"}
        elif operation == "replace_statistic":
            allowed_changes = {"new_statistic"}
        elif operation == "set_source":
            allowed_changes = set(_SCHEMAS[tool]["properties"]["changes"]["properties"]) - {"name", "new_statistic"}
        if allowed_changes is not None and set(changes) - allowed_changes:
            return "changes contains fields incompatible with the operation."
    return None


# Tool argument coercion
def dict_arg(value: object) -> dict:
    """Return value if it is a dict, else {}; never coerce."""
    return value if isinstance(value, dict) else {}


def sanitize_service_data(value: object) -> dict[str, Any]:
    """Return a new dict of caller-supplied service data without HA target selectors.
    The copy also snapshots the data, so a caller cannot swap the target across an await.
    """
    if not isinstance(value, dict):
        return {}
    return {k: v for k, v in value.items() if k not in TARGET_SELECTOR_KEYS}


def str_arg(value: object, default: str = "") -> str:
    """Return value if it is a string, else default; never coerce."""
    return value if isinstance(value, str) else default


def str_list_arg(value: object) -> list[str]:
    """Return a string or list-of-strings argument as a list; never coerce or split.

    Non-string members are dropped. Tools taking comma-joined text split it themselves.
    """
    if isinstance(value, str):
        return [value]
    if isinstance(value, (list, tuple)):
        return [v for v in value if isinstance(v, str)]
    return []
