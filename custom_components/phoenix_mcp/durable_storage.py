"""Propagate HA storage failures before acknowledging critical write barriers."""

import asyncio
from collections.abc import Coroutine, Mapping, Sequence
from typing import Any

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util.file import WriteError
from homeassistant.util.json import SerializationError


class DurableStorageError(OSError):
    """A critical record was not confirmed written; no new effect may be dispatched."""


class MesaSaveError(DurableStorageError):
    """A MESA profile change was not written, and was withdrawn from memory."""


async def save_through_cancellation(save: Coroutine[Any, Any, None]) -> None:
    """Run ``save`` to its end even when the caller is cancelled, then raise CancelledError.

    An exception from ``save`` wins, so a caller rolls memory back on Exception only: a
    CancelledError arrives after the write landed.
    """
    transaction = asyncio.create_task(save)
    cancelled = False
    while not transaction.done():
        try:
            await asyncio.shield(transaction)
        except asyncio.CancelledError:
            cancelled = True
    transaction.result()
    if cancelled:
        raise asyncio.CancelledError


class DurableStore[T: Mapping[str, Any] | Sequence[Any]](Store[T]):
    """Use HA's writer while preventing its log-only error handling for barriers.

    HA 2026.7+ catches WriteError and SerializationError above _async_write_data.
    Translate those failures at that seam so callers retain their recovery state.
    A deferred shutdown save or read-only store cannot acknowledge a durable claim.
    The file is private (owner-only) unless the caller passes ``private=False``.
    """

    def __init__(self, hass: HomeAssistant, version: int, key: str, private: bool = True, **kwargs: Any) -> None:
        # HA writes a store readable by every local account unless it is private, and these
        # hold key hashes, queued approvals, policy and provider accounts.
        super().__init__(hass, version, key, private, **kwargs)

    async def async_save(self, data: T) -> None:
        if self._read_only or self.hass.state is CoreState.stopping:
            raise DurableStorageError("Critical storage is unavailable for an immediate write.")
        await super().async_save(data)

    async def _async_write_data(self, data: dict) -> None:
        try:
            await super()._async_write_data(data)
        except (WriteError, SerializationError):
            # Store's outer handler must not turn a failed barrier into success.
            raise DurableStorageError("Critical storage could not be written.") from None


class ReportingStore[T: Mapping[str, Any] | Sequence[Any]](DurableStore[T]):
    """Tell the caller about a failed write of data that can be saved again.

    Such data is not a barrier, so a save during shutdown keeps HA's deferral to
    the final write instead of being refused.
    """

    async def async_save(self, data: T) -> None:
        if self.hass.state is CoreState.stopping:
            await Store.async_save(self, data)
            return
        await super().async_save(data)
