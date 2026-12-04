"""The active edition: the Marketplace edition, which adds nothing to the core catalog.

The Phoenix MCP Pro build replaces this one file. Keep it import-light: tool definitions and
capability tables read it at import.
"""

from __future__ import annotations

from .edition_types import EditionSpec

EDITION_SPEC = EditionSpec()
