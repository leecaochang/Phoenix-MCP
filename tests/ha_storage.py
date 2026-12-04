"""Home Assistant's real storage writer, `_FileStoreIO`, for tests that need the filesystem.

This module is imported during collection, so it captures the real class before the
test package's fixtures swap in their in-memory stand-in.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from unittest.mock import patch

from homeassistant.helpers import storage
from homeassistant.helpers.storage import Store

_REAL_IO = storage._FileStoreIO

# The class and method holding the final write, which takes (owner, mode, data).
WRITER = _REAL_IO
WRITE = "_write"
real_writer = getattr(WRITER, WRITE)


@contextmanager
def real_storage() -> Iterator[None]:
    """Run stores created inside this block against the real filesystem."""
    with patch.object(storage, "_FileStoreIO", _REAL_IO):
        yield


def key_of(owner) -> str:
    """The storage key behind the writer's owner, the store's I/O object."""
    return owner._key


def write_prepared(store: Store, mode: str, data: str) -> None:
    """Call the final write of this store directly, in the executor."""
    getattr(store._io, WRITE)(mode, data)
