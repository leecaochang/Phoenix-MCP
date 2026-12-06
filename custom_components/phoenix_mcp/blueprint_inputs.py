"""Blueprint inputs that hold a webhook ID, so a YAML reader can mask them as it masks webhook_id.

An automation made from a blueprint stores its inputs by the names the blueprint gives them
(`use_blueprint: {path: ..., input: {hook: garage-door}}`), so a key name cannot say which one
is a webhook ID. The blueprint can: a webhook trigger's `webhook_id: !input hook` passes the input
through unchanged, since webhook_id takes no template. Each blueprint an automation names is read
once per call; when it cannot be read, every input of the automations using it is masked, failing
closed, and the caller says so. Executor only: it reads files.
"""

from __future__ import annotations

from collections.abc import Callable
import os
from typing import Any

from .esphome_yaml import scalar_paths
from .yaml_includes import YAML_READ_ERRORS, SecretsFileError, TaggedValue, load_tagged

# Blueprint folders by the domain a use_blueprint path resolves in; only an automation has triggers.
_BLUEPRINT_DIRS = ("automation", "script")
_INPUT_TAG = "!input"
_MERGE_KEY = "<<"
_NOTHING: frozenset[str] = frozenset()


def _webhook_inputs(node: Any, found: set[str]) -> None:
    """Collect the names of inputs passed straight to a webhook_id anywhere in a blueprint."""
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "webhook_id" and isinstance(value, TaggedValue) and value.tag == _INPUT_TAG:
                found.add(value.value.strip())
            else:
                _webhook_inputs(value, found)
    elif isinstance(node, list):
        for item in node:
            _webhook_inputs(item, found)


def _blueprint_webhook_inputs(config_dir: str, rel: str) -> frozenset[str] | None:
    """The inputs of a blueprint that become a webhook ID; None when the blueprint cannot be read."""
    root = os.path.realpath(os.path.join(config_dir, "blueprints"))
    for domain in _BLUEPRINT_DIRS:
        folder = os.path.join(root, domain)
        try:
            path = os.path.realpath(os.path.join(folder, rel))
        except ValueError:  # a NUL in the name: no file has it, so the blueprint counts as unreadable
            return None
        if os.path.commonpath([path, folder]) != folder or not os.path.isfile(path):
            continue
        if domain != "automation":
            return _NOTHING
        try:
            document = load_tagged(path)
        except (OSError, SecretsFileError, *YAML_READ_ERRORS):
            return None
        found: set[str] = set()
        _webhook_inputs(document, found)
        return frozenset(found)
    return None


def _without_merges(path: tuple[str, ...]) -> tuple[str, ...]:
    """A scalar's path with YAML merge keys left out, as the merged mapping reads.

    `<<: {hook: X}` and `<<: [*a, *b]` add a merge step (and a list index) that the merged
    mapping does not have.
    """
    out: list[str] = []
    after_merge = False
    for segment in path:
        if segment == _MERGE_KEY:
            after_merge = True
            continue
        if after_merge and segment.startswith("[") and segment.endswith("]"):
            after_merge = False
            continue
        after_merge = False
        out.append(segment)
    return tuple(out)


def webhook_input_paths(config_dir: str, text: str) -> tuple[Callable[[tuple[str, ...]], bool] | None, list[str]]:
    """A path test for the blueprint inputs of a YAML file that hold a webhook ID, and the blueprints not read.

    Returns (None, []) when the file uses no blueprint with such an input. Raises YamlParseError when
    the text does not parse, as the masking it feeds does.
    """
    if "use_blueprint" not in text:
        return None, []
    masked: dict[tuple[str, ...], frozenset[str] | None] = {}
    unreadable: set[str] = set()
    for raw, value in scalar_paths(text):
        path = _without_merges(raw)
        if path[-2:] != ("use_blueprint", "path") or not isinstance(value, str) or not value.strip():
            continue
        names = _blueprint_webhook_inputs(config_dir, value.strip())
        if names is None:
            unreadable.add(value.strip())
        if names is None or names:
            masked[path[:-1] + ("input",)] = names
    if not masked:
        return None, sorted(unreadable)

    def secret(raw: tuple[str, ...]) -> bool:
        path = _without_merges(raw)
        for prefix, names in masked.items():
            size = len(prefix)
            if len(path) > size and path[:size] == prefix and (names is None or path[size] in names):
                return True
        return False

    return secret, sorted(unreadable)
