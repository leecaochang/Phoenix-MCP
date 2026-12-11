"""Current authority for an admitted MCP request across asynchronous waits."""

from __future__ import annotations

from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime
import functools
from typing import TYPE_CHECKING, Any, Awaitable, Callable, TypeVar

from homeassistant.util.dt import utcnow

from .const import DOMAIN, HEALTH_KEY_PREFIX
from .model_selection import model_runs_at_home

if TYPE_CHECKING:
    from .household_authority import HouseholdAuthority
    from homeassistant.core import HomeAssistant
    from .data import PhoenixData
    from .audit import Outcome
    from .access_key_store import AccessKeyRecord


class AuthorityChangedError(PermissionError):
    """The request's credential, runtime, or policy changed after it was admitted."""

    receipt: tuple[Outcome, str] | None = None
    not_dispatched: bool = False


class PolicyChangedError(AuthorityChangedError):
    """An admitted operation needs current permissions, not a new credential."""


@dataclass
class DispatchProgress:
    """Evidence only for handlers with every execution boundary instrumented.

    ``_dispatch_mcp`` holds one for the whole request; it starts untracked, so a request
    that never reached ``_call_tool_checked`` is no evidence of anything.
    """

    tracked: bool
    started: bool = False
    # Entities this request already reported as refused by a guardrail: one event each.
    rule_refusals: set[str] = field(default_factory=set)


dispatch_progress: ContextVar[DispatchProgress | None] = ContextVar("phoenix_dispatch_progress", default=None)


def mark_dispatch_started() -> None:
    """Latch before an external effect; later refusals cannot erase prior effects."""
    if (progress := dispatch_progress.get()) is not None:
        progress.started = True


_Executor = TypeVar("_Executor", bound=Callable[..., Awaitable[Any]])


def write_boundary(executor: _Executor) -> _Executor:
    """Mark dispatch started on entering an executor, where a tool's effects begin.

    Handlers only check and gate (an approval replays the executor alone), so a handler
    error before its executor provably changed nothing.
    """
    @functools.wraps(executor)
    async def marked(*args: Any, **kwargs: Any) -> Any:
        mark_dispatch_started()
        return await executor(*args, **kwargs)

    marked.phoenix_write_boundary = True  # type: ignore[attr-defined]
    return marked  # type: ignore[return-value]


@dataclass(frozen=True)
class RequestAuthority:
    """Capture credential identity without retaining a raw bearer secret."""

    hass: HomeAssistant
    data: PhoenixData
    access_key_id: str
    access_key_hash: str
    # Set when an OAuth sign-in presented the key: removing that sign-in, switching
    # OAuth off or rotating the key then ends the request like a revoked key.
    oauth_grant_id: str | None = None
    # When the OAuth access token that presented the key stops being accepted. Its hour is
    # routine, not a revocation, and a client cannot hand a running request a new token, so
    # it is checked only at admission and before each dispatch, never while one runs.
    oauth_token_until: datetime | None = None

    def check_token_hour(self) -> None:
        """Refuse admission or a new dispatch once the presenting OAuth access token has ended."""
        if self.oauth_token_until is not None and utcnow() >= self.oauth_token_until:
            raise AuthorityChangedError("Unauthorized.")

    def admit(self) -> AccessKeyRecord:
        """The current key for a request being admitted, refused once its token has ended."""
        self.check_token_hour()
        return self.current_access_key()

    def current_access_key(self) -> AccessKeyRecord:
        data = self.data
        if (self.hass.data.get(DOMAIN) is not data or not data.ready
                or data.shutting_down or data.store.get_settings().kill_switch):
            raise AuthorityChangedError("Service unavailable.")
        access_key = data.store.get_access_key_by_hash(self.access_key_hash)
        if access_key is None and self.access_key_id.startswith(HEALTH_KEY_PREFIX):
            access_key = data.store.get_access_key_by_hash(self.access_key_hash, include_internal=True)
        if access_key is None or access_key.id != self.access_key_id or not access_key.is_valid():
            raise AuthorityChangedError("Unauthorized.")
        if self.oauth_grant_id is not None and not data.oauth_grants.is_live(self.oauth_grant_id, access_key):
            raise AuthorityChangedError("Unauthorized.")
        return access_key


request_authority: ContextVar[RequestAuthority | None] = ContextVar("phoenix_request_authority", default=None)
policy_version: ContextVar[int | None] = ContextVar("phoenix_request_policy_version", default=None)


dispatch_request_id: ContextVar[str] = ContextVar("phoenix_dispatch_request_id", default="")
dispatch_client_ip: ContextVar[str | None] = ContextVar("phoenix_dispatch_client_ip", default=None)
# The device a request names, unchecked: a client hint that device_hint scopes before any use.
requested_device: ContextVar[str | None] = ContextVar("phoenix_requested_device", default=None)
# The (area_id, floor_id) native target matching prefers, taken from a checked requested device.
intent_preferences: ContextVar[tuple[str | None, str | None] | None] = ContextVar(
    "phoenix_intent_preferences", default=None)

execution_guard: ContextVar[Callable[[], None] | None] = ContextVar("phoenix_execution_guard", default=None)


def check_request_authority() -> None:
    """Refuse further dispatch or disclosure when authority changed during a wait.

    Checks the household authority, the execution guard, the access key and runtime
    state, then the permission policy version captured at admission.
    """

    household = household_authority.get()
    if household is not None:
        household.check()
    guard = execution_guard.get()
    if guard is not None:
        guard()
    authority = request_authority.get()
    if authority is None:
        return
    access_key = authority.current_access_key()
    version = policy_version.get()
    if version is not None and not access_key.accepts_policy_version(version):
        raise PolicyChangedError("Permissions changed. Retry with current permissions.")


household_authority: ContextVar[HouseholdAuthority | None] = ContextVar(
    "phoenix_household_authority", default=None,
)


# The provider kind and model of the Phoenix AI turn making requests, for its audit rows.
acting_model: ContextVar[tuple[str, str] | None] = ContextVar("phoenix_acting_model", default=None)
# The acting model's server address and whether the server reported the model as running
# elsewhere, which decide with its kind and name whether it runs at home.
_acting_server: ContextVar[tuple[str | None, bool]] = ContextVar("phoenix_acting_server", default=(None, False))

_Turn = TypeVar("_Turn", bound=Callable[..., Awaitable[Any]])


def note_acting_model(config: Any) -> None:
    """Name the provider account's kind and model as the acting model, or none when either is missing."""
    kind, model = getattr(config, "kind", None), getattr(config, "model", None)
    base_url = getattr(config, "base_url", None)
    acting_model.set((kind, model) if isinstance(kind, str) and kind and isinstance(model, str) and model else None)
    _acting_server.set((base_url if isinstance(base_url, str) else None, getattr(config, "remote", False) is True))


def acting_model_at_home() -> bool:
    """Whether a model is acting and runs on a server in the home (`model_runs_at_home`)."""
    model = acting_model.get()
    base_url, remote = _acting_server.get()
    return model is not None and model_runs_at_home(model[0], model[1], base_url, remote)


def acting_model_outside_home() -> bool:
    """Whether a model is acting and does not run on a server in the home."""
    return acting_model.get() is not None and not acting_model_at_home()


def acting_model_scope(run: _Turn) -> _Turn:
    """Restore the caller's acting model when this turn ends, so a model never outlives its turn."""
    @functools.wraps(run)
    async def scoped(*args: Any, **kwargs: Any) -> Any:
        token = acting_model.set(acting_model.get())
        server = _acting_server.set(_acting_server.get())
        try:
            return await run(*args, **kwargs)
        finally:
            _acting_server.reset(server)
            acting_model.reset(token)

    return scoped  # type: ignore[return-value]


# Set while async_execute_approved_tool runs an admin-approved action, so the guardrail
# gate treats that approval as the human confirmation it asks for (Confirm entities
# proceed, Read-only and hidden ones are still refused). Without it, an action gated
# by BOTH a confirm-mode capability and a Confirm guardrail would need two sequential
# approvals: approving the capability gate re-runs the call, which would then queue a
# second, separate approval for the action the admin just reviewed.
# asyncio-safe: scoped to the approving request's task.
_approved_exec_ctx: ContextVar[bool] = ContextVar("phoenix_mcp_approved_exec", default=False)
