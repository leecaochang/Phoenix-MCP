"""Newest-first history pages are exact and complete, using only lower-bounded Recorder reads.

The page fetcher below reproduces state_changes_during_period's query contract
from Home Assistant's source: rows strictly after start and strictly before end,
ascending, with the SQL limit applied to that ascending order. The tool itself
pages through Home Assistant's real Recorder.
"""

from __future__ import annotations

import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
from pytest_homeassistant.components.recorder.common import async_wait_recording_done

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.recorder_queries import newest_page
from tests.recorder_rows import instant, page_rows

BASE = datetime(2026, 1, 1, tzinfo=timezone.utc)


@pytest.fixture
def mock_recorder_before_hass(async_test_recorder) -> None:
    """Start the recorder database before the hass fixture, as HA's own recorder tests do."""


def _rows(count: int, seed: int) -> list[datetime]:
    rng = random.Random(seed)
    return sorted({BASE + timedelta(seconds=rng.randint(0, 86_000)) for _ in range(count)})


def _fetcher(stamps: list[datetime], probes: list[int]):
    async def fetch(after, before, limit):
        probes.append(limit)
        selected = [stamp for stamp in stamps if after < stamp < before]
        return selected[:limit] if limit else selected
    return fetch


async def test_newest_page_returns_exactly_the_newest_rows():
    stamps = _rows(500, 7)
    for limit in (1, 7, 100, 499, 500, 900):
        probes: list[int] = []
        rows, has_more = await newest_page(_fetcher(stamps, probes), BASE - timedelta(seconds=1), BASE + timedelta(days=2), limit)
        assert rows == stamps[-limit:] if limit < len(stamps) else rows == stamps
        assert has_more == (limit < len(stamps))
        assert all(probe == limit + 1 for probe in probes) and len(probes) <= 42


async def test_tool_pages_backward_through_every_change_once(recorder_mock, hass: HomeAssistant):
    stamps = _rows(230, 11)
    # Each stamp is a real change, recorded by Home Assistant's Recorder at that time.
    for number, stamp in enumerate(stamps):
        hass.states.async_set("light.kitchen", "on" if number % 2 else "off", {}, timestamp=stamp.timestamp())
    await async_wait_recording_done(hass)
    key = AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                          permissions=PermissionTree(domains={"light": PermissionNode(state="GREEN")}))
    seen: list[str] = []
    args = {"entity_id": "light.kitchen", "start_time": (BASE - timedelta(seconds=1)).isoformat(),
            "end_time": (BASE + timedelta(days=1)).isoformat(), "order": "newest_first", "limit": 50}
    while True:
        result, outcome, _ = await _call_tool("get_history", args, key, hass, MagicMock())
        assert outcome == "allowed", result
        body = json.loads(result["content"][0]["text"])
        page = [instant(row["when"]) for row in page_rows(body)]
        assert page == sorted(page, reverse=True)
        seen += page
        if not body["has_more"]:
            break
        args = {**args, "cursor": body["next_cursor"]}
    assert seen == list(reversed(stamps))
