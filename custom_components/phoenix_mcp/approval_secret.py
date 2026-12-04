"""A value a person types when approving one request, handed to that execution and kept nowhere.

A request whose diff carries ``approver_input`` (``{"name": <what the value is for>}``) cannot run
until the approving administrator supplies the value in the single-approval endpoint. The value
travels only in a context variable around that one executor call: it is never written to the
approval record, the audit log, the conversation log or a response, and a batch approval cannot
supply it. The Marketplace edition queues no such request; an edition's tool may.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

# Not a credential-shaped name, so the approval store's scrub keeps the marker (is_sensitive_key).
SECRET_INPUT_KEY = "approver_input"
SECRET_VALUE_FIELD = "secret_value"
MAX_SECRET_VALUE_LENGTH = 4096

_SUPPLIED: ContextVar[str | None] = ContextVar("phoenix_mcp_approval_secret_value", default=None)


def needs_secret_value(diff: Any) -> bool:
    """Whether an approval's diff asks the approver for a value."""
    return isinstance(diff, dict) and isinstance(diff.get(SECRET_INPUT_KEY), dict)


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
