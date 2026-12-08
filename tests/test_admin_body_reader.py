"""The admin views' JSON body reader: strict JSON, streamed bodies, stalled clients and its size bound."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest

from custom_components.phoenix_mcp.admin.common import _read_body
from custom_components.phoenix_mcp.const import ADMIN_BODY_READ_TIMEOUT_SECONDS
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_REQUEST_BODY_BYTES


class _ChunkedContent:
    """Small request-body fake that behaves like a streaming aiohttp reader."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def read(self, _limit: int) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)

    def at_eof(self) -> bool:
        return not self._chunks


async def test_admin_json_body_reader_drains_partial_stream() -> None:
    """A body that arrives in several chunks is read whole."""
    payload = {"rules": {"domains": {"lock": "confirm"}}, "notes": "x" * 64, "on_conflict": "skip"}
    raw = json.dumps(payload).encode()
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw[:17], raw[17:73], raw[73:]])

    assert await _read_body(request, "rid") == payload


@pytest.mark.parametrize("raw", [
    b'{"notes": "x\\ud800"}',
    b'{"x\\ud800": 1}',
    b'{"list": [{"deep": "\\udc00"}]}',
    b'\xef\xbb\xbf{"notes": "bom"}',
    '{"notes": "hello"}'.encode("utf-16"),
    '{"notes": "hello"}'.encode("utf-16-le"),
    b'{"notes": "\xff"}',
    b'{"number": NaN}',
    b'{"number": 1e999}',
])
async def test_a_body_outside_strict_json_is_the_ordinary_bad_json_refusal(raw):
    """Lone surrogates, byte-order marks, other encodings and non-finite numbers are bad JSON."""
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw])

    response = await _read_body(request, "rid")

    assert response.status == 400
    assert json.loads(response.text)["message_key"] == "adminError.badJson"


async def test_a_paired_surrogate_escape_is_one_character():
    """An escaped surrogate pair decodes to the one character it encodes."""
    raw = b'{"notes": "\\ud83d\\ude00 caf\xc3\xa9"}'
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw])

    assert await _read_body(request, "rid") == {"notes": "\U0001f600 caf\u00e9"}


class _StalledContent(_ChunkedContent):
    """A body whose client stops sending after its chunks."""

    async def read(self, limit: int) -> bytes:
        if not self._chunks:
            await asyncio.Event().wait()
        return await super().read(limit)

    def at_eof(self) -> bool:
        return False


async def test_a_body_that_stops_arriving_is_the_ordinary_unreadable_refusal():
    """A client that stops sending is refused once the read times out."""
    request = MagicMock()
    request.content_length = None
    request.content = _StalledContent([b"{"])

    with patch("custom_components.phoenix_mcp.admin.common.ADMIN_BODY_READ_TIMEOUT_SECONDS", 0.01):
        async with asyncio.timeout(5):
            response = await _read_body(request, "rid")

    assert response.status == 400
    assert json.loads(response.text)["message_key"] == "adminError.bodyUnreadable"


def test_the_admin_body_bound_leaves_room_for_a_full_chat_upload():
    """A largest chat body fits at about half a megabit, a slow home upload."""
    assert AGENT_CHAT_REQUEST_BODY_BYTES * 8 / ADMIN_BODY_READ_TIMEOUT_SECONDS <= 500_000
