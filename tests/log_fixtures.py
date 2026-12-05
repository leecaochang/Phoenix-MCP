"""Real Home Assistant system-log fixtures shared by Phoenix tests."""

from __future__ import annotations

import logging
import re

from homeassistant.components.system_log import DOMAIN as SYSTEM_LOG, DedupStore, LogEntry
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component


def make_log_entry(
    *,
    name: str = "homeassistant.components.light",
    message: str = "it broke",
    level: int = logging.ERROR,
    created: float = 1_700_000_000.0,
    pathname: str = "/config/custom_components/example/__init__.py",
    lineno: int = 17,
) -> LogEntry:
    """Build an entry through Home Assistant's installed LogEntry constructor."""
    record = logging.LogRecord(
        name=name,
        level=level,
        pathname=pathname,
        lineno=lineno,
        msg=message,
        args=(),
        exc_info=None,
    )
    record.created = created
    return LogEntry(record, re.compile(r"$^"), figure_out_source=False)


def make_log_store(entries: list[LogEntry], *, capacity: int = 50) -> DedupStore:
    """Add real entries through Home Assistant's installed deduplication store."""
    store = DedupStore(maxlen=capacity)
    for entry in entries:
        store.add_entry(entry)
    return store


async def attach_log_store(hass: HomeAssistant, store: DedupStore) -> None:
    """Set up Home Assistant's system_log holding `store`, with config_dir at /config.

    Core's background work (the blueprint copy automation starts) finishes first, so it
    never writes under the /config the log entries name.
    """
    if SYSTEM_LOG not in hass.config.components:
        assert await async_setup_component(hass, SYSTEM_LOG, {})
    await hass.async_block_till_done(wait_background_tasks=True)
    hass.data[SYSTEM_LOG].records = store
    hass.config.config_dir = "/config"
