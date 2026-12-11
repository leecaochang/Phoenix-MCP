"""Run a Home Assistant action that outlives the request waiting for it.

Ending the wait must not end the action: a script cut halfway leaves the gate open that its next
step would have closed. Home Assistant's REST API protects its calls the same way. The task is one of
Home Assistant's background tasks, so Home Assistant cancels it when it stops; unloading Phoenix
leaves it running, because the action belongs to the home.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# How long a cancelled call may take to unwind before the answer goes out without it.
_STOP_SECONDS = 5

STILL_RUNNING = ("Home Assistant was still running the action when the wait ended. It continues, so its effects may "
                 "still be in progress. Check the result before sending it again.")


class CallStillRunning(Exception):
    """The wait ended before the action did. ``stopped`` says the action was cancelled with it."""

    def __init__(self, stopped: bool) -> None:
        super().__init__("The action outlived the wait for it.")
        self.stopped = stopped


async def async_call_action(
    hass: HomeAssistant, domain: str, service: str, service_data: dict[str, Any], *,
    timeout: float, return_response: bool = False, stop_if: Callable[[], bool] | None = None,
    **service_context: Any,
) -> Any:
    """Call a service and wait up to ``timeout``; raises what the call raises, or CallStillRunning.

    A wait that ends early, by the timeout or because the caller was cancelled, leaves the action
    running, unless ``stop_if`` answers True then. A later failure is logged.
    """
    task: asyncio.Task[Any] = hass.async_create_background_task(
        hass.services.async_call(
            domain, service, service_data, blocking=True, return_response=return_response, **service_context),
        f"phoenix_mcp action {domain}.{service}",
    )
    try:
        if not task.done():
            # Unlike asyncio.timeout and a plain await, wait() leaves the task alone when it ends.
            await asyncio.wait({task}, timeout=timeout)
    except asyncio.CancelledError:
        _leave(task, domain, service, stop_if)
        raise
    if task.done():
        return task.result()
    stopped = _leave(task, domain, service, stop_if)
    if stopped:
        await asyncio.wait({task}, timeout=_STOP_SECONDS)
    raise CallStillRunning(stopped)


def _leave(
    task: asyncio.Task[Any], domain: str, service: str, stop_if: Callable[[], bool] | None,
) -> bool:
    """Stop waiting for the task, cancelling it only when ``stop_if`` says so; returns whether it did."""
    def report(done: asyncio.Task[Any]) -> None:
        if not done.cancelled() and (error := done.exception()) is not None:
            _LOGGER.error("%s.%s failed after Phoenix stopped waiting for it", domain, service, exc_info=error)

    task.add_done_callback(report)
    if stop_if is None or not stop_if():
        return False
    task.cancel()
    return True
