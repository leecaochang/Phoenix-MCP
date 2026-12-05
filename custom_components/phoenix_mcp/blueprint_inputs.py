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
        path = os.path.realpath(os.path.join(folder, rel))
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


def webhook_input_paths(config_dir: str, text: str) -> tuple[Callable[[tuple[str, ...]], bool] | None, list[str]]:
    """A path test for the blueprint inputs of a YAML file that hold a webhook ID, and the blueprints not read.

    Returns (None, []) when the file uses no blueprint with such an input. Raises YamlParseError when
    the text does not parse, as the masking it feeds does.
    """
    if "use_blueprint" not in text:
        return None, []
    masked: dict[tuple[str, ...], frozenset[str] | None] = {}
    unreadable: set[str] = set()
    for path, value in scalar_paths(text):
        if path[-2:] != ("use_blueprint", "path") or not isinstance(value, str) or not value.strip():
            continue
        names = _blueprint_webhook_inputs(config_dir, value.strip())
        if names is None:
            unreadable.add(value.strip())
        if names is None or names:
            masked[path[:-1] + ("input",)] = names
    if not masked:
        return None, sorted(unreadable)

    def secret(path: tuple[str, ...]) -> bool:
        for prefix, names in masked.items():
            size = len(prefix)
            if len(path) > size and path[:size] == prefix and (names is None or path[size] in names):
                return True
        return False

    return secret, sorted(unreadable)
