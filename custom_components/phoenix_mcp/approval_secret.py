"""A value a person types when approving one request, handed to that execution and kept nowhere.

A request whose diff carries ``approver_input`` (``{"name": <what the value is for>}``) cannot run
until the approving administrator supplies the value in the single-approval endpoint. The value
travels only in a context variable around that one executor call: it is never written to the
approval record, the audit log, the conversation log or a response, and a batch approval cannot
supply it. The Marketplace edition queues no such request; an edition's tool may.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

# Not a credential-shaped name, so the approval store's scrub keeps the marker (is_sensitive_key).
SECRET_INPUT_KEY = "approver_input"
SECRET_VALUE_FIELD = "secret_value"
MAX_SECRET_VALUE_LENGTH = 4096
# The name labels a password field in Review, so it is an identifier, never free text.
_INPUT_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")

_SUPPLIED: ContextVar[str | None] = ContextVar("phoenix_mcp_approval_secret_value", default=None)


def needs_secret_value(diff: Any) -> bool:
    """Whether an approval's diff asks the approver for a value: an object with a string ``name``.

    The panel's Review and Agent Chat apply the same test, so a request never asks for a value
    one of them cannot offer a field for.
    """
    if not isinstance(diff, dict):
        return False
    marker = diff.get(SECRET_INPUT_KEY)
    return isinstance(marker, dict) and isinstance(marker.get("name"), str)


def approver_input_error(diff: Any) -> str | None:
    """Why a diff's ``approver_input`` cannot be queued; None when it is absent or well formed.

    A present marker must be an object whose ``name`` is an identifier of at most 64 characters.
    """
    if not isinstance(diff, dict) or SECRET_INPUT_KEY not in diff:
        return None
    marker = diff[SECRET_INPUT_KEY]
    if not isinstance(marker, dict):
        return f"{SECRET_INPUT_KEY} must be an object"
    name = marker.get("name")
    if not isinstance(name, str) or not _INPUT_NAME.fullmatch(name):
        return f"{SECRET_INPUT_KEY}.name must be an identifier of at most 64 characters"
    return None


SECRET_VALUE_MISSING = "missing"
SECRET_VALUE_TOO_LONG = "too_long"
SECRET_VALUE_CONTROL = "control"


def secret_value_error(value: Any) -> str | None:
    """Why a supplied value cannot be used, as one of the SECRET_VALUE_* codes; None when it can."""
    if not isinstance(value, str) or not value:
        return SECRET_VALUE_MISSING
    if len(value) > MAX_SECRET_VALUE_LENGTH:
        return SECRET_VALUE_TOO_LONG
    if any(ord(char) < 32 or ord(char) == 127 for char in value):
        return SECRET_VALUE_CONTROL
    return None


@contextmanager
def supplied_secret_value(value: str | None) -> Iterator[None]:
    """Make the approver's value visible to the executor this block runs, and to nothing after it."""
    token = _SUPPLIED.set(value)
    try:
        yield
    finally:
        _SUPPLIED.reset(token)


def approval_secret_value() -> str | None:
    """The value the approving administrator typed for the request now executing, or None."""
    return _SUPPLIED.get()
