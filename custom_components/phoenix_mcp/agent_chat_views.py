"""HTTP views for Agent Chat and provider accounts."""

from __future__ import annotations

import asyncio
import dataclasses
from datetime import datetime, timedelta
import ipaddress
import json
import logging
import math
import re
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import urlparse

from aiohttp import ClientError, web
from homeassistant.auth import EVENT_USER_REMOVED, EVENT_USER_UPDATED
from homeassistant.components.http.const import KEY_HASS_REFRESH_TOKEN_ID, KEY_HASS_USER
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.util.dt import utcnow

from .access_key_store import is_health
from .admin import audit_payload as audit_row
from .admin.common import _audit_admin, _ok, _read_body, _unknown_fields, require_admin
from .view_base import _err
from .agent_chat import async_run_agent_turn
from .agent_turn import (
    _ATTACHMENT_BUDGET_CHARS, _chat_attachments, _image_payload_chars, _without_history_images,
)
from .const import (
    DOMAIN,
    HEALTH_CONVERSATION_STYLE,
    HEALTH_DETAIL_LEVEL,
    HEALTH_KEY_PREFIX,
    MAX_REQUEST_BODY_BYTES,
)
from .data import PhoenixData
from .helpers import get_client_ip
from .catalog_text import LocalizedReason
from .home_companion import is_companion
from .net_guard import ip_is_blocked
from .routing.routing_tables import (
    DECISION_AZURE_API_PATH, DECISION_CLOUDFLARE_ACCOUNT_ID, DECISION_FIXED_MODELS, DECISION_KEYLESS_LIST_KINDS,
    DECISION_THRESHOLD_MAX,
    DECISION_THRESHOLD_MIN,
)
from .llm.accounts import (
    _catalog_of, _default_base_url, _default_model, _get_secret_store, _provider_catalog,
    DuplicateProviderError, PROVIDER_DEFINITIONS, provider_purpose, ProviderConfig,
)
from .llm.base import AGENT_CHAT_HEARTBEAT_SECONDS, ProbeConfigError
from .llm.factory import build_provider
from .llm.image_generation import async_list_image_models
from .llm.probes import _effort_probe_body, async_probe_capabilities, async_probe_vision
from .provider_constants import (
    AGENT_CHAT_AZURE_API_PATH, AGENT_CHAT_AZURE_HOST_SUFFIXES, AGENT_CHAT_CLIENT_IP, AGENT_CHAT_LOCAL_SERVER_KINDS, AGENT_CHAT_PROBE_SENTINEL, AGENT_CHAT_REQUEST_BODY_BYTES,
    PROVIDER_API_KEY_MAX_LENGTH,
    AGENT_CHAT_TOOL_LOADING_MODES,
)
from .routing.decision_history import without_thinking
from .routing.decision_provider import decision_error_reason, DecisionProvider
from .routing.decision_types import DecisionError
from .view_base import PhoenixView
from .voice_agent import async_remove_assist_pipeline
from .time_text import parse_datetime


_LOGGER = logging.getLogger(__name__)

# What a model change on a provider account records: the model and whether it is chosen or automatic.
_ACCOUNT_MODEL_FIELDS = ("model", "model_mode")
# What an audit row keeps of a provider account: the panel's listing, which never holds a key.
_ACCOUNT_ROW_FIELDS = frozenset({
    "id", "kind", "name", "model", "model_mode", "base_url", "endpoint_id", "tool_loading", "decision_threshold",
})


def _account_row(store: Any, instance_id: str) -> dict[str, Any]:
    """A provider account as its audit row records it, or just its id when it is not listed."""
    listed = next((item for item in store.list_instances() if item.get("id") == instance_id), None)
    return {k: v for k, v in listed.items() if k in _ACCOUNT_ROW_FIELDS} if listed else {"id": instance_id}


def _account_target(row: dict[str, Any]) -> dict[str, Any]:
    """The account an audit row is about: id, kind and the name the panel shows."""
    return {k: row.get(k) for k in ("id", "kind", "name")}


# --------------------------------------------------------------------------- #
# HTTP views
# --------------------------------------------------------------------------- #

class PhoenixAgentCliChatView(PhoenixView):
    """POST /api/phoenix-mcp/agentcli/chat - the streaming agent turn (admin, SSE)."""

    url = "/api/phoenix-mcp/agentcli/chat"
    name = "api:phoenix-mcp:agentcli:chat"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        # Room for base64 images; everything else keeps the ordinary cap below.
        body = await _read_body(request, rid, limit=AGENT_CHAT_REQUEST_BODY_BYTES)
        if isinstance(body, web.Response):
            return body
        attachments = body.pop("attachments", None)
        history_images = _image_payload_chars(body.get("messages"))
        if (history_images > _ATTACHMENT_BUDGET_CHARS
                or len(json.dumps(body).encode()) - history_images > MAX_REQUEST_BODY_BYTES):
            return _err("request_too_large", "Request body too large.", 413, rid, key="bodyTooLarge")
        data = self.hass.data.get(DOMAIN)
        if data is None:
            return _err(
                "not_found", "Phoenix MCP is not set up.", 404, rid,
                key="setupMissing",
            )

        # Agent Chat bypasses async_get_authenticated_access_key (it is admin-authed, not
        # bearer-authed), so it must enforce the same invariants that gate every
        # MCP request: shutdown, the runtime kill switch, and access key validity.
        settings = data.store.get_settings()
        if data.shutting_down:
            return _err("service_unavailable", "Home Assistant is shutting down.", 503, rid, key="serviceStopping")
        if not data.ready:
            return _err("service_unavailable", "Phoenix MCP setup is not complete.", 503, rid, key="setupIncomplete")
        if settings.kill_switch:
            return _err(
                "service_unavailable", "Phoenix MCP is disabled (kill switch).", 503, rid,
                key="serviceDisabled",
            )

        access_key_id = str(body.get("access_key_id") or "")
        access_key = (data.store.get_access_key_by_id(access_key_id, include_internal=True)
                      if access_key_id.startswith(HEALTH_KEY_PREFIX) else data.store.get_access_key_by_id(access_key_id))
        # A Health grant answers only its own administrator, and to anyone else exactly as
        # an unknown key does. A request sent in Health mode answers every other key that
        # way too, so a Health turn never runs on an ordinary key; any health_mode value
        # but false, null or a zero (which equals False) counts as Health mode.
        health_mode = body.get("health_mode") not in (None, False)
        if access_key is not None and (
            access_key.created_by != request[KEY_HASS_USER].id if is_health(access_key) else health_mode
        ):
            access_key = None
        if access_key is None:
            return _err(
                "not_found", "Access key not found.", 404, rid,
                key="accessKeyNotFound",
            )
        if is_health(access_key) and not settings.health_enabled:
            # Turning Health off ends its grants in the background; no Health turn starts meanwhile.
            return _err("conflict", "Health Checkup is disabled in Settings.", 409, rid, key="healthDisabled")
        if not access_key.is_valid():
            return _err(
                "invalid_request", "This access key is revoked or expired.", 400, rid,
                key="accessKeyInactive",
            )

        instance_id = str(body.get("instance_id") or "")
        store = await _get_secret_store(self.hass)
        cfg = store.resolve(instance_id, body.get("model") or None)
        if cfg is None:
            return _err(
                "not_found", "Provider account is not configured.", 404, rid,
                key="providerNotConfigured",
            )
        if not cfg.model:
            return _err(
                "invalid_request", "No model selected for this provider.", 400, rid,
                key="providerModelMissing",
            )

        images = _chat_attachments(attachments, rid)
        if isinstance(images, web.Response):
            return images
        if images:
            if body.get("continue") is True:
                # Continue adds no message to carry them.
                return _err("invalid_request", "Images can only be attached to a new message.", 400, rid,
                            key="attachmentsContinue")
            if is_companion(access_key):
                # Home Companion delegates only the text command.
                return _err("invalid_request",
                            "Home Companion takes text commands only, so images cannot be attached.", 400, rid,
                            key="attachmentsCompanion")
            if cfg.vision is False:
                # Declared or learned. Unknown support is sent, and a refusal
                # teaches Phoenix (see _refused_option).
                return _err("invalid_request", "This model does not accept images.", 400, rid,
                            key="attachmentsVisionUnsupported")

        provider = build_provider(cfg)
        messages = body.get("messages")
        if not isinstance(messages, list):
            messages = []
        if cfg.vision is False:
            _without_history_images(messages)
        if body.get("continue") is True:
            # Resume a turn that paused at the round-cap checkpoint: no new user
            # message is appended; the model continues from the tool results the
            # prior turn left behind. Requires an existing conversation.
            if not messages:
                return _err(
                    "invalid_request", "Nothing to continue.", 400, rid,
                    key="nothingToContinue",
                )
        else:
            # A finished turn's tool-loop thinking blocks are no longer needed.
            messages = without_thinking(messages)
            user_text = str(body.get("user") or "")
            if not user_text.strip() and not images:
                return _err(
                    "invalid_request", "Empty message.", 400, rid,
                    key="emptyMessage",
                )
            message = ({"role": "user", "content": user_text} if not images
                       else provider.user_message(user_text if user_text.strip() else "", images))
            messages = [*messages, message]
        options = body.get("options") if isinstance(body.get("options"), dict) else {}

        session = async_get_clientsession(self.hass)
        try:
            base_url = str(request.url.origin())
        except ValueError:  # A Host header that does not form a URL.
            return _err("invalid_request", "Invalid Host header.", 400, rid, key="invalidHostHeader")
        client_ip = AGENT_CHAT_CLIENT_IP or get_client_ip(request)

        resp = web.StreamResponse(
            status=200,
            headers={
                "Content-Type": "text/event-stream",
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "X-Phoenix-Request-ID": rid,
            },
        )
        await resp.prepare(request)
        cancel = asyncio.Event()

        async def emit(name: str, payload: dict) -> None:
            # Learn from a refusal the provider returned during REAL work. This is the
            # backstop under the declared and probed answers: it costs nothing
            # extra, it is ground truth rather than an inference, and it covers
            # the providers that publish nothing and validate nothing, which
            # neither of the other two mechanisms can reach.
            refused = payload.get("refused") if name == "error" else None
            if name == "error" and payload.get("status") in (404, 410):
                # "Model not found" is how a provider says a model was retired; OpenCode and
                # Cloudflare answer 410 for a deprecated one.
                # Re-read the catalogue so the next turn resolves to its successor.
                self.hass.async_create_task(async_refresh_catalog(self.hass, instance_id))
            if refused and cfg.model:
                await store.record_refusal(instance_id, cfg.model, refused, utcnow().isoformat())
            frame = f"event: {name}\ndata: {json.dumps(payload, default=str)}\n\n"
            try:
                await resp.write(frame.encode("utf-8"))
            except (ConnectionResetError, ClientError, RuntimeError):
                cancel.set()

        async def _heartbeat() -> None:
            # Send an SSE comment periodically so an idle intermediary (reverse
            # proxy, Nabu Casa, a backgrounded tab) does not drop the streaming
            # connection during a quiet stretch, e.g. while the model is thinking
            # or an approval is pending. Comment frames carry no data: line, so the
            # panel's parser ignores them. A failed write means the client is gone.
            try:
                while not cancel.is_set():
                    await asyncio.sleep(AGENT_CHAT_HEARTBEAT_SECONDS)
                    try:
                        await resp.write(b": keepalive\n\n")
                    except (ConnectionResetError, ClientError, RuntimeError):
                        cancel.set()
                        return
            except asyncio.CancelledError:
                pass

        # Health mode explains repairs plainly, never in the chat's chosen character voice.
        health = is_health(access_key)
        heartbeat = self.hass.loop.create_task(_heartbeat())
        unwatch = _watch_administrator(
            self.hass, request[KEY_HASS_USER].id, request.get(KEY_HASS_REFRESH_TOKEN_ID), cancel)
        try:
            await emit("ready", {"provider": cfg.kind, "model": cfg.model, "access_key_id": access_key_id})
            await async_run_agent_turn(
                hass=self.hass, data=data, access_key=access_key, provider=provider,
                session=session, messages=messages, options=options or {},
                log_conversation_id=body.get("log_conversation_id"),
                client_ip=client_ip, base_url=base_url, emit=emit, cancel=cancel,
                max_iterations=settings.agentcli_max_iterations,
                conversation_style=HEALTH_CONVERSATION_STYLE if health else settings.agentcli_conversation_style,
                detail_level=HEALTH_DETAIL_LEVEL if health else settings.agentcli_detail_level,
                home_focused=settings.agentcli_home_focused,
                routing_language=body.get("language") if body.get("continue") is not True else None,
                account=(instance_id, body.get("model") or None),
                turn_started_at=_continued_turn_start(body),
            )
        except Exception:  # never leak internals to the client
            _LOGGER.exception("agentCLI turn failed")
            await emit("error", {"code": "internal", "message": "Internal error."})
        finally:
            heartbeat.cancel()
            unwatch()
            try:
                await resp.write_eof()
            except (ConnectionResetError, ClientError, RuntimeError):
                pass
        return cast(web.Response, resp)


def _watch_administrator(
    hass: HomeAssistant, user_id: str, refresh_token_id: str | None, cancel: asyncio.Event,
) -> Callable[[], None]:
    """Cancel a turn once the administrator who started it is removed, deactivated or demoted,
    or the session it was started from is revoked.

    Admission checked that user once; a turn can outlive that by many rounds and approval waits.
    Returns the function that stops watching.
    """
    async def recheck() -> None:
        user = await hass.auth.async_get_user(user_id)
        if user is None or not user.is_active or not user.is_admin:
            cancel.set()

    @callback
    def changed(event: Event) -> None:
        if event.data.get("user_id") == user_id:
            hass.async_create_task(recheck(), eager_start=True)

    removers = [hass.bus.async_listen(name, changed) for name in (EVENT_USER_UPDATED, EVENT_USER_REMOVED)]
    if refresh_token_id is not None:
        # Deactivating a user revokes its sessions without a user event.
        removers.append(hass.auth.async_register_revoke_token_callback(refresh_token_id, cancel.set))

    def stop() -> None:
        for remove in removers:
            remove()
    return stop


def _continued_turn_start(body: dict) -> datetime | None:
    """The paused turn's own start a continue sends back, or None to start the clock now.

    Only a timezone-aware time that is not in the future is kept; anything else falls back to
    now, which costs the replayed reasoning on providers that bind it to the earlier messages.
    """
    raw = body.get("turn_started_at")
    if body.get("continue") is not True or not isinstance(raw, str) or len(raw) > 64:
        return None
    try:
        started = parse_datetime(raw)
    except ValueError:
        return None
    if started is None or started.tzinfo is None or started > utcnow():
        return None
    return started


async def _validate_base_url(
    url: str, *, allow_private: bool = True,
) -> ProbeConfigError | None:
    """Check URL shape and resolved addresses at setup time.

    Ollama may use private HTTP; others need HTTPS. Not a connection-time SSRF guarantee: it
    cannot pin future DNS, and redirects are the provider adapter's.
    """
    try:
        parts = urlparse(url)
    except ValueError:
        return ProbeConfigError("Enter a valid server URL.", "providerUrlInvalid")
    schemes = ("http", "https") if allow_private else ("https",)
    if parts.scheme not in schemes:
        if allow_private:
            return ProbeConfigError(
                "The server URL must start with http:// or https://.",
                "providerUrlScheme",
            )
        return ProbeConfigError(
            "The provider URL must start with https://.",
            "providerRemoteUrlScheme",
        )
    if not parts.hostname:
        return ProbeConfigError(
            "Enter a valid server URL including a host.", "providerUrlHostRequired",
        )
    if parts.username or parts.password:
        return ProbeConfigError(
            "The server URL must not contain embedded credentials.",
            "providerUrlCredentialsForbidden",
        )
    if parts.fragment:
        return ProbeConfigError(
            "The server URL must not contain a '#' fragment.",
            "providerUrlFragmentForbidden",
        )
    try:
        port = parts.port
    except ValueError:
        port = 0
    if port == 0 or parts.query:
        # Request paths are appended to the address, so a query would end up in the middle of them.
        return ProbeConfigError("Enter a valid server URL.", "providerUrlInvalid")
    try:
        literal = ipaddress.ip_address(parts.hostname)
    except ValueError:
        literal = None
    if literal is not None:
        if ip_is_blocked(literal, allow_private=allow_private):
            if allow_private:
                return ProbeConfigError(
                    "The server URL must not point at a link-local or metadata address.",
                    "providerUrlAddressForbidden",
                )
            return ProbeConfigError(
                "The provider URL must not point at a private, loopback, "
                "link-local, multicast, or reserved address.",
                "providerRemoteUrlAddressForbidden",
            )
        return None
    # A hostname: resolve it and reject if ANY address is link-local/metadata.
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(parts.hostname, None)
    except (OSError, ValueError):
        # Home Assistant's client answers .local names over mDNS itself, so a local server
        # can be reachable under a name the system resolver does not know.
        if allow_private:
            return None
        return ProbeConfigError(
            "The provider URL could not be resolved, so its address could not be checked.",
            "providerRemoteUrlResolutionFailed",
        )
    usable = False
    scoped = False
    for info in infos:
        try:
            address = str(info[4][0])
            ip = ipaddress.ip_address(address.split("%", 1)[0])
            scope = info[4][3] if len(info[4]) > 3 else 0
        except (ValueError, IndexError):
            continue
        # A scoped link-local answer is how mDNS names a host's interface, not its endpoint.
        if allow_private and ip.version == 6 and ip.is_link_local and ("%" in address or scope):
            scoped = True
            continue
        usable = True
        if ip_is_blocked(ip, allow_private=allow_private):
            if allow_private:
                return ProbeConfigError(
                    "The server URL resolves to a link-local or metadata address.",
                    "providerUrlResolutionForbidden",
                )
            return ProbeConfigError(
                "The provider URL resolves to a private, loopback, link-local, "
                "multicast, or reserved address.",
                "providerRemoteUrlResolutionForbidden",
            )
    if scoped and not usable:
        return ProbeConfigError(
            "The server URL resolves to a link-local or metadata address.",
            "providerUrlResolutionForbidden",
        )
    return None


def _azure_api_url(url: str, path: str = AGENT_CHAT_AZURE_API_PATH) -> str:
    """The API address at `path` of the Azure resource `url` names, or "" when it names none.

    Any address of the resource is accepted, including the Foundry project address and the v1 API
    itself; only an HTTPS Azure AI host is, so the key never reaches another host.
    """
    try:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        port = parsed.port
    except ValueError:
        return ""
    if parsed.scheme != "https" or port not in (None, 443) or parsed.username or parsed.password:
        return ""
    suffix = next((suffix for suffix in AGENT_CHAT_AZURE_HOST_SUFFIXES if host.endswith(suffix)), None)
    resource = host[:-len(suffix)] if suffix else ""
    if not resource or not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,62}[a-z0-9])?", resource):
        return ""
    return f"https://{host}{path}"


async def _probe_config(kind: str, body: dict) -> ProviderConfig | ProbeConfigError:
    """Build a throwaway config or a localized setup error contract."""
    definition = PROVIDER_DEFINITIONS.get(kind)
    if definition is None:
        return ProbeConfigError("Unknown provider.", "providerUnknown")
    api_key: str | None = None
    if any(field.id == "api_key" for field in definition.fields):
        raw_key = body.get("api_key", "")
        if (not isinstance(raw_key, str) or len(raw_key) > PROVIDER_API_KEY_MAX_LENGTH
                or any(ord(char) < 32 or ord(char) == 127 for char in raw_key)):
            return ProbeConfigError("This is not a valid API key.", "providerApiKeyInvalid")
        api_key = raw_key.strip()
        if not api_key and any(field.id == "api_key" and field.required for field in definition.fields):
            return ProbeConfigError("Enter your API key.", "providerApiKeyRequired")

    endpoint_id: str | None = None
    if definition.endpoints:
        endpoint_id = str(body.get("endpoint_id") or definition.endpoints[0].value)
        if endpoint_id not in {choice.value for choice in definition.endpoints}:
            return ProbeConfigError(
                "Choose a region, site, route, or plan from the list.", "providerEndpointInvalid",
            )

    if any(field.id == "account_id" for field in definition.fields):
        # The account id is the only part of the address the operator supplies.
        account_id = body.get("account_id", "")
        account_id = account_id.strip().lower() if isinstance(account_id, str) else ""
        if not re.fullmatch(DECISION_CLOUDFLARE_ACCOUNT_ID, account_id):
            return ProbeConfigError("Enter your 32-character account ID.", "providerAccountIdInvalid")
        base_url = definition.base_url.format(account_id=account_id)
    elif any(field.id == "base_url" for field in definition.fields):
        base_url = str(body.get("base_url") or "").strip().rstrip("/")
        if not base_url:
            if kind == "ollama":
                return ProbeConfigError(
                    "Enter the Ollama server URL.", "ollamaUrlRequired",
                )
            if kind in ("local_openai", "local_decision"):
                return ProbeConfigError("Enter the server URL.", "providerServerUrlRequired")
            return ProbeConfigError(
                "Enter the provider base URL.", "providerBaseUrlRequired",
            )
        if kind in ("azure", "azure_decision"):
            base_url = _azure_api_url(base_url, DECISION_AZURE_API_PATH if kind == "azure_decision" else AGENT_CHAT_AZURE_API_PATH)
            if not base_url:
                return ProbeConfigError(
                    "Enter your Azure endpoint: an https address ending in .services.ai.azure.com, "
                    ".openai.azure.com, or .cognitiveservices.azure.com.",
                    "providerAzureEndpointInvalid",
                )
        err = await _validate_base_url(base_url, allow_private=kind in AGENT_CHAT_LOCAL_SERVER_KINDS)
        if err:
            return err
        if kind in ("local_openai", "local_decision") and not urlparse(base_url).path:
            # Every server these kinds name serves its paths under /v1, so a bare address means it.
            base_url = f"{base_url}/v1"
    else:
        base_url = _default_base_url(kind, endpoint_id)
    model = str(body.get("model") or "").strip()
    if definition.purpose == "decision" and len(model) > 200:
        return ProbeConfigError("Choose a model returned by this provider.", "providerModelNotListed")
    return ProviderConfig(kind=kind, model=model or _default_model(kind),
                          base_url=base_url.rstrip("/"), api_key=api_key,
                          endpoint_id=endpoint_id)


def _stored_setup_config(cfg: ProviderConfig, model: str = "") -> dict[str, Any]:
    """Return only the setup values this provider persists, never fixed URLs."""
    definition = PROVIDER_DEFINITIONS[cfg.kind]
    out: dict[str, Any] = {}
    if any(field.id == "api_key" for field in definition.fields):
        out["api_key"] = cfg.api_key
    if any(field.id in ("base_url", "account_id") for field in definition.fields):
        out["base_url"] = cfg.base_url
    if cfg.endpoint_id:
        out["endpoint_id"] = cfg.endpoint_id
    if model:
        out["model"] = model
    return out


def _build_setup_provider(cfg: ProviderConfig):
    if provider_purpose(cfg.kind) == "decision":
        return DecisionProvider(cfg, PROVIDER_DEFINITIONS[cfg.kind].adapter)
    return build_provider(cfg)


async def _checked_decision_models(provider, session, model: object, rid: str) -> tuple[list[str], web.Response | None]:
    """Require a real advertised model before persisting a decision account."""

    if not isinstance(model, str) or not model.strip():
        return [], _err("invalid_request", "A model is required.", 400, rid, key="providerModelRequired")
    if len(model) > 200:
        return [], _err("invalid_request", "Choose a model returned by this provider.", 400, rid,
                       key="providerModelNotListed")
    try:
        models = provider.selectable(await provider.list_models(session))
    except DecisionError as error:
        reason = decision_error_reason(str(error))
        return [], _err("invalid_request", "Could not load decision provider models.", 400, rid,
                       key=reason.key, params=reason.params or None)
    if model.strip() not in models:
        return [], _err("invalid_request", "Choose a model returned by this provider.", 400, rid,
                       key="providerModelNotListed")
    return models, None


async def _learn_local_choice_limit(store, instance_id: str, cfg: ProviderConfig, session) -> None:
    """Record how many choices a local server's newly chosen model accepts; best effort.

    Without it the fallback format applies, which splits large catalogs into groups.
    """
    try:
        provider = DecisionProvider(cfg, PROVIDER_DEFINITIONS[cfg.kind].adapter)
        capabilities = await provider.list_model_capabilities(session, [cfg.model])
    except DecisionError:
        return
    await store.set_capabilities(instance_id, capabilities, utcnow().isoformat())


class PhoenixAgentCliProvidersView(PhoenixView):
    """GET (list accounts) / POST (create an account) for agentCLI providers."""

    url = "/api/phoenix-mcp/admin/agentcli/providers"
    name = "api:phoenix-mcp:admin:agentcli:providers"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        store = await _get_secret_store(self.hass)
        purpose = request.query.get("purpose", "conversation")
        return _ok({
            "instances": [i for i in store.list_instances() if provider_purpose(i["kind"]) == purpose],
            "provider_types": _provider_catalog(purpose),
        }, request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        kind = str(body.get("kind") or "")
        if kind not in PROVIDER_DEFINITIONS:
            return _err(
                "invalid_request", "Unknown provider.", 400, rid,
                key="providerUnknown",
            )

        probe = await _probe_config(kind, body)
        if isinstance(probe, ProbeConfigError):
            return _err(
                "invalid_request", probe.message, 400, rid,
                key=probe.key, params=probe.params,
            )

        model = str(body.get("model") or "").strip()
        cfg = _stored_setup_config(probe, model)

        store = await _get_secret_store(self.hass)
        if store.has_duplicate(kind, cfg):
            return _err(
                "already_exists", str(DuplicateProviderError()), 409, rid,
                key="providerAlreadyConfigured",
            )

        session = async_get_clientsession(self.hass)
        provider = _build_setup_provider(probe)
        decision_models = None
        if provider_purpose(kind) == "decision":
            decision_models, error = await _checked_decision_models(provider, session, body.get("model"), rid)
            if error is not None:
                return error
            if kind == "local_decision" or kind in DECISION_FIXED_MODELS or kind in DECISION_KEYLESS_LIST_KINDS:
                # A listed model may still not answer decisions, and a fixed list proves no key:
                # one question proves the account decides.
                ok, reason = await provider.validate(session)
                if not ok:
                    return _err("invalid_request", f"Connection failed: {reason}", 400, rid,
                                key=reason.key, params=reason.params or None)
        else:
            ok, reason = await provider.validate(session)
            if not ok:
                if isinstance(reason, LocalizedReason):
                    return _err("invalid_request", f"Connection failed: {reason}", 400, rid,
                                key=reason.key, params=reason.params or None)
                return _err(
                    "invalid_request", f"Connection failed: {reason}", 400, rid,
                    key="providerConnectionFailed", params={"detail": reason},
                )

        try:
            instance_id = await store.add(kind, cfg)
        except DuplicateProviderError as err:
            return _err(
                "already_exists", str(err), 409, rid,
                key="providerAlreadyConfigured",
            )
        if self.hass.data.get(DOMAIN) is not None:
            # The account as the panel lists it, which never holds its key.
            _audit_admin(self.hass, request, rid, f"provider:{instance_id}", audit_row.created(**_account_row(store, instance_id)))
        # Initial setup must establish the same declared model capabilities as
        # the explicit Refresh models action. This is metadata-only (no model
        # completion calls), but it may be one /api/show request per model for
        # Ollama. The account is already valid and stored, so a transient
        # catalogue failure must not turn a successful setup into a failure.
        try:
            models = decision_models if decision_models is not None else await provider.list_models(session)
            capabilities = await provider.list_model_capabilities(session, models)
            checked_at = utcnow().isoformat()
            await store.set_capabilities(instance_id, capabilities, checked_at)
            if provider_purpose(kind) == "conversation":
                await store.set_catalog(
                    instance_id, models, provider.model_created, checked_at,
                    [m for m in models if (capabilities.get(m) or {}).get("tools") is not False]
                    if capabilities else None,
                    getattr(provider, "model_remote", ()), server=getattr(provider, "server_name", None),
                )
        except Exception:  # capability discovery is best effort
            _LOGGER.debug("Initial Agent Chat capability discovery failed", exc_info=True)
        created = next((i for i in store.list_instances() if i["id"] == instance_id), None)
        return _ok({"instance": created}, status=201, request_id=rid)


class PhoenixAgentCliProviderView(PhoenixView):
    """PATCH/DELETE /api/phoenix-mcp/admin/agentcli/providers/{instance_id} - change the default model or remove one account."""

    url = "/api/phoenix-mcp/admin/agentcli/providers/{instance_id}"
    name = "api:phoenix-mcp:admin:agentcli:provider"
    requires_auth = True

    @require_admin
    async def patch(self, request: web.Request, instance_id: str) -> web.Response:
        """Change this account's default model.

        Conversational accounts permit unlisted model IDs for custom deployments.
        Decision accounts require a current advertised model, including API writes.
        """
        rid = request.get("phoenix_mcp_rid", "")
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        if (refused := _unknown_fields(body, {"model", "auto", "tool_loading", "decision_threshold"}, rid)) is not None:
            return refused
        if "decision_threshold" in body:
            if set(body) != {"decision_threshold"}:
                return _err("invalid_request", "Send decision_threshold on its own.", 400, rid,
                            key="decisionThresholdAlone")
            return await self._set_decision_threshold(request, rid, instance_id, body["decision_threshold"])
        if "tool_loading" in body:
            response = await self._set_tool_loading(request, rid, instance_id, body.get("tool_loading"))
            if response is not None or not set(body) - {"tool_loading"}:
                return response or _ok({"instance": {"id": instance_id, "tool_loading": body["tool_loading"]}},
                                       request_id=rid)
        auto = body.get("auto")
        if auto is not None and not isinstance(auto, bool):
            return _err("invalid_request", "auto must be a boolean (true or false).", 400, rid,
                        key="booleanRequired", params={"field": "auto"})
        model = str(body.get("model") or "").strip()
        if auto is True and model:
            return _err("invalid_request", "Send either a model or auto, not both.", 400, rid,
                        key="providerModelOrAuto")
        if not model and auto is not True:
            return _err(
                "invalid_request", "A model is required.", 400, rid,
                key="providerModelRequired",
            )
        store = await _get_secret_store(self.hass)
        record = store.get(instance_id)
        before = _account_row(store, instance_id)
        if auto is True and record and provider_purpose(record.get("kind", "")) == "decision":
            # Decision accounts are qualified against exact model ids.
            return _err("invalid_request", "Decision accounts need an explicit model.", 400, rid,
                        key="decisionModelRequired")
        if record and provider_purpose(record.get("kind", "")) == "decision":
            cfg = store.resolve(instance_id, purpose="decision")
            if cfg is None:
                return _err("not_found", "Provider account not found.", 404, rid,
                            key="providerAccountNotFound")
            _, error = await _checked_decision_models(
                _build_setup_provider(cfg), async_get_clientsession(self.hass), body.get("model"), rid,
            )
            if error is not None:
                return error
            data: PhoenixData = self.hass.data[DOMAIN]
            async with data.settings_update_lock:
                if store.get(instance_id) != record:
                    return _err("conflict", "Provider account changed. Reload and try again.", 409, rid,
                                key="providerAccountChanged")
                if store.has_duplicate(record["kind"], {**record, "model": model}, exclude=instance_id):
                    return _err("already_exists", str(DuplicateProviderError()), 409, rid,
                                key="providerAlreadyConfigured")
                if not await store.set_model(instance_id, model):
                    return _err("not_found", "Provider account not found.", 404, rid,
                                key="providerAccountNotFound")
            if cfg.kind == "local_decision":
                await _learn_local_choice_limit(store, instance_id, dataclasses.replace(cfg, model=model),
                                                async_get_clientsession(self.hass))
        elif not await store.set_model(instance_id, model):
            return _err(
                "not_found", "Provider account not found.", 404, rid,
                key="providerAccountNotFound",
            )
        if self.hass.data.get(DOMAIN) is not None:
            _audit_admin(self.hass, request, rid, f"provider:{instance_id}", audit_row.changes(
                before, _account_row(store, instance_id), _ACCOUNT_MODEL_FIELDS, target=_account_target(before)))
        if auto is True:
            # Show the operator the model automatic mode resolves to right now.
            await async_refresh_catalog(self.hass, instance_id, force=True)
        current = next((i for i in store.list_instances() if i["id"] == instance_id), None)
        return _ok({"instance": {
            "id": instance_id, "model": (current or {}).get("model", model),
            "model_mode": "auto" if auto is True else "fixed",
        }}, request_id=rid)

    async def _set_decision_threshold(self, request: web.Request, rid: str, instance_id: str,
                                      value: object) -> web.Response:
        """Store a decision account's bar, a number from the minimum to the maximum in hundredths.

        None clears it, so the account follows its model's measured bar or the general default again.
        """
        if value is not None and (not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value)
                or not DECISION_THRESHOLD_MIN <= value <= DECISION_THRESHOLD_MAX
                or round(value, 2) != value):
            return _err("invalid_request",
                        f"decision_threshold must be a number from {DECISION_THRESHOLD_MIN:.2f} to {DECISION_THRESHOLD_MAX:.2f}.",
                        400, rid, key="decisionThresholdInvalid",
                        params={"min": f"{DECISION_THRESHOLD_MIN:.2f}", "max": f"{DECISION_THRESHOLD_MAX:.2f}"})
        store = await _get_secret_store(self.hass)
        record = store.get(instance_id)
        if record is None:
            return _err("not_found", "Provider account not found.", 404, rid, key="providerAccountNotFound")
        before = _account_row(store, instance_id)
        if not await store.set_decision_threshold(instance_id, None if value is None else float(value)):
            return _err("invalid_request", "Only decision accounts have a threshold.", 400, rid,
                        key="decisionThresholdConversation")
        if self.hass.data.get(DOMAIN) is not None:
            _audit_admin(self.hass, request, rid, f"provider:{instance_id}", audit_row.changes(
                before, _account_row(store, instance_id), ("decision_threshold",), target=_account_target(before)))
        current = next((item for item in store.list_instances() if item["id"] == instance_id), {})
        return _ok({"instance": {"id": instance_id, "decision_threshold": current.get("decision_threshold"),
                                 "decision_threshold_source": current.get("decision_threshold_source")}}, request_id=rid)

    async def _set_tool_loading(self, request: web.Request, rid: str, instance_id: str, mode: object) -> web.Response | None:
        """Store a conversation account's tool-loading setting; the refusal, or None once saved."""
        if mode not in AGENT_CHAT_TOOL_LOADING_MODES:
            choices = ", ".join(AGENT_CHAT_TOOL_LOADING_MODES)
            return _err("invalid_request", f"tool_loading must be one of: {choices}.", 400, rid,
                        key="toolLoadingInvalid", params={"choices": choices})
        store = await _get_secret_store(self.hass)
        record = store.get(instance_id)
        if record is not None and provider_purpose(record.get("kind", "")) == "decision":
            return _err("invalid_request", "Decision accounts declare no tools.", 400, rid,
                        key="toolLoadingDecision")
        before = _account_row(store, instance_id)
        if record is None or not await store.set_tool_loading(instance_id, str(mode)):
            return _err("not_found", "Provider account not found.", 404, rid, key="providerAccountNotFound")
        if self.hass.data.get(DOMAIN) is not None:
            _audit_admin(self.hass, request, rid, f"provider:{instance_id}", audit_row.changes(
                before, _account_row(store, instance_id), ("tool_loading",), target=_account_target(before)))
        return None

    @require_admin
    async def delete(self, request: web.Request, instance_id: str) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        store = await _get_secret_store(self.hass)
        data = self.hass.data.get(DOMAIN)
        if data is None:
            await store.delete(instance_id)
            return _ok({"deleted": instance_id}, request_id=rid)

        # Settings PATCH validates provider references under this same lock. Delete
        # the provider and clear every dependent reference in one transaction so a
        # validated PATCH cannot persist the ID after it disappears.
        async with data.settings_update_lock:
            gone = _account_target(_account_row(store, instance_id))
            await store.delete(instance_id)
            async with data.store.async_lock:
                settings = data.store.get_settings()
                voice_removed = settings.voice_agent_provider_id == instance_id
                ai_task_removed = settings.ai_task_provider_id == instance_id
                ai_image_removed = settings.ai_image_provider_id == instance_id
                decision_removed = False
                patchable: dict[str, Any] = {}
                if settings.decision_provider_default_id == instance_id:
                    # One decision account must stay selected while any exists, so
                    # the default passes to a remaining account. Using it is a
                    # separate switch, which stays off (see below).
                    remaining = [
                        i["id"] for i in store.list_instances()
                        if provider_purpose(i["kind"]) == "decision"
                    ]
                    patchable["decision_provider_default_id"] = remaining[0] if remaining else None
                if settings.decision_provider_id == instance_id:
                    data.decision_shadow.cancel()
                    decision_removed = True
                    patchable.update(decision_provider_id=None, decision_shadow_enabled=False,
                                     ai_task_decisions_enabled=False,
                                     agentcli_tool_routing_mode="off", voice_agent_tool_routing_mode="off", ai_task_tool_routing_mode="off")
                    for key in ("voice_agent_routing_mode", "agentcli_routing_mode"):
                        if getattr(settings, key) == "hybrid":
                            # As a settings change does, a routing mode turned off ends Chat shadow.
                            patchable.update({key: "off", "agentcli_routing_shadow_enabled": False})
                if voice_removed:
                    patchable.update(
                        voice_agent_provider_id=None,
                        voice_agent_model=None,
                    )
                if ai_task_removed:
                    patchable.update(
                        ai_task_provider_id=None,
                        ai_task_model=None,
                    )
                if ai_image_removed:
                    patchable.update(ai_image_provider_id=None, ai_image_model=None)
                if patchable:
                    await data.store.async_patch_settings(**patchable)

            if voice_removed:
                if data.async_sync_voice_agent is not None:
                    data.async_sync_voice_agent()
                # The voice agent lost its provider and is unregistered;
                # remove any Phoenix-created Assist pipeline as well.
                await async_remove_assist_pipeline(self.hass, data)
            if (ai_task_removed or ai_image_removed or decision_removed) and data.async_sync_ai_task is not None:
                # A surface is not fully configured; remove its entity
                # from Home Assistant and its picker.
                data.async_sync_ai_task()
        _audit_admin(self.hass, request, rid, f"provider:{instance_id}", audit_row.deleted(
            **gone, settings_cleared=sorted(patchable)))
        return _ok({"deleted": instance_id}, request_id=rid)


class PhoenixAgentCliModelsView(PhoenixView):
    """GET /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models - available models."""

    url = "/api/phoenix-mcp/admin/agentcli/providers/{instance_id}/models"
    name = "api:phoenix-mcp:admin:agentcli:models"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request, instance_id: str) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        store = await _get_secret_store(self.hass)
        cfg = store.resolve(instance_id, purpose=provider_purpose((store.get(instance_id) or {}).get("kind", "")))
        if cfg is None:
            return _err(
                "not_found", "Provider account is not configured.", 404, rid,
                key="providerNotConfigured",
            )
        session = async_get_clientsession(self.hass)
        if request.query.get("purpose") == "image":
            # Image models are listed apart: a chat catalogue holds none, and image models chat with no one.
            return _ok({"models": await async_list_image_models(session, cfg)}, request_id=rid)
        try:
            provider = _build_setup_provider(cfg)
            models = await provider.list_models(session)
            if isinstance(provider, DecisionProvider):
                models = provider.selectable(models)
        except DecisionError as error:
            # The server may have answered and refused, or still be loading a model: say which.
            reason = decision_error_reason(str(error))
            return _err("invalid_request", str(reason), 400, rid, key=reason.key, params=reason.params or None)
        return _ok({"models": models}, request_id=rid)


_CATALOG_REFRESH_MIN_GAP = timedelta(seconds=60)


async def async_refresh_catalog(hass: HomeAssistant, instance_id: str, *, force: bool = False) -> bool:
    """Re-read one account's model catalogue and capabilities; True when one was recorded.

    Runs on a timer, on account changes and after "model not found", with a per-account
    minimum gap unless forced.
    """
    store = await _get_secret_store(hass)
    cfg = store.resolve(instance_id)
    if cfg is None:
        return False
    attempts: dict[str, datetime] = hass.data.setdefault("_phoenix_catalog_attempts", {})
    now = utcnow()
    if not force and (last := attempts.get(instance_id)) and now - last < _CATALOG_REFRESH_MIN_GAP:
        return False
    attempts[instance_id] = now
    # Listing with the configured model blanked: a provider that cannot answer
    # falls back to "the configured model", which must not be recorded as the
    # whole catalogue.
    provider = build_provider(dataclasses.replace(cfg, model=""))
    session = async_get_clientsession(hass)
    try:
        models = await provider.list_models(session)
        previous = (store.get(instance_id) or {}).get("catalog") or {}
        changed = sorted(models) != sorted(previous.get("models") or [])
        definition = PROVIDER_DEFINITIONS[cfg.kind]
        # Ollama declares capabilities per model (one request each), so it is
        # re-read only when its library actually changed.
        capabilities = (
            await provider.list_model_capabilities(session, models)
            if models and (definition.ollama is None or changed) else None
        )
    except Exception:  # catalogue refresh is best effort
        _LOGGER.debug("Provider catalogue refresh failed", exc_info=True)
        return False
    checked_at = utcnow().isoformat()
    eligible = None
    if capabilities:
        # A model that declares it cannot call tools is no use to Agent Chat, so
        # automatic mode never lands on one (an undeclared capability stays eligible).
        eligible = [m for m in models if (capabilities.get(m) or {}).get("tools") is not False]
        await store.set_capabilities(instance_id, capabilities, checked_at)
    return await store.set_catalog(instance_id, models, provider.model_created, checked_at, eligible,
                                   getattr(provider, "model_remote", ()), server=getattr(provider, "server_name", None))


async def async_refresh_all_catalogs(hass: HomeAssistant) -> None:
    """Re-read the catalogues that are due, as the hourly job.

    Never-read accounts always go, as automatic mode needs a catalogue. Others go only with
    periodic checks on and past the period, measured from the stored read time.
    """
    data = hass.data.get(DOMAIN)
    settings = data.store.get_settings() if data is not None else None
    enabled = settings.provider_catalog_refresh_enabled if settings is not None else True
    hours = settings.provider_catalog_refresh_hours if settings is not None else 24
    store = await _get_secret_store(hass)
    now = utcnow()
    for inst in store.list_instances():
        if provider_purpose(inst["kind"]) != "conversation":
            continue
        checked = parse_datetime(inst["models_checked_at"]) if inst.get("models_checked_at") else None
        due = checked is None or (enabled and now - checked >= timedelta(hours=hours))
        if due:
            await async_refresh_catalog(hass, inst["id"], force=True)


class PhoenixAgentCliRefreshView(PhoenixView):
    """POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh.

    Re-reads one account's models and declared capabilities, and stores both. Separate from
    the GET endpoint, as Ollama's capabilities cost one request per model. Spends no
    completion tokens.
    """

    url = "/api/phoenix-mcp/admin/agentcli/providers/{instance_id}/refresh"
    name = "api:phoenix-mcp:admin:agentcli:refresh"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, instance_id: str) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        store = await _get_secret_store(self.hass)
        cfg = store.resolve(instance_id, purpose=provider_purpose((store.get(instance_id) or {}).get("kind", "")))
        if cfg is None:
            return _err(
                "not_found", "Provider account is not configured.", 404, rid,
                key="providerNotConfigured",
            )
        session = async_get_clientsession(self.hass)
        provider = _build_setup_provider(cfg)
        try:
            models = await provider.list_models(session)
            capabilities = await provider.list_model_capabilities(session, models)
        except DecisionError as error:
            reason = decision_error_reason(str(error))
            return _err("invalid_request", str(reason), 400, rid, key=reason.key, params=reason.params or None)
        checked_at = utcnow().isoformat()
        if not await store.set_capabilities(instance_id, capabilities, checked_at):
            return _err(
                "not_found", "Provider account not found.", 404, rid,
                key="providerAccountNotFound",
            )
        if provider_purpose(cfg.kind) == "conversation":
            await store.set_catalog(
                instance_id, models, getattr(provider, "model_created", {}), checked_at,
                [m for m in models if (capabilities.get(m) or {}).get("tools") is not False]
                if capabilities else None,
                getattr(provider, "model_remote", ()), server=getattr(provider, "server_name", None),
            )
        if self.hass.data.get(DOMAIN) is not None:
            _audit_admin(self.hass, request, rid, f"provider_refresh:{instance_id}", audit_row.action(
                "refresh_models", _account_target(_account_row(store, instance_id)), models=len(models)))
        # `declared` tells the panel whether this provider reports capabilities at
        # all, so it can say "this provider does not publish them" instead of
        # showing an empty result that reads like a failed refresh.
        return _ok({
            "models": models,
            "capabilities": capabilities,
            "declared": bool(capabilities),
            "checked_at": checked_at,
        }, request_id=rid)


class PhoenixAgentCliProbeCapsView(PhoenixView):
    """POST /api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe.

    Sends very short completions to learn what the selected model accepts. Separate from
    /refresh because this spends the operator's credit, so it has its own consent. Only that
    model is probed: the account's own, or one the body names from the account's listed models,
    which Agent Chat sends when its dropdown picks a model never checked.
    """

    url = "/api/phoenix-mcp/admin/agentcli/providers/{instance_id}/probe"
    name = "api:phoenix-mcp:admin:agentcli:probecaps"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request, instance_id: str) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        # The check spends the account's credit, so a misspelled "model" never checks the account's own.
        if (refused := _unknown_fields(body, {"model"}, rid)) is not None:
            return refused
        store = await _get_secret_store(self.hass)
        stored = store.get(instance_id) or {}
        named = body.get("model")
        if named is not None and (
                not isinstance(named, str)
                or (named != stored.get("model") and named not in (_catalog_of(stored).get("models") or []))):
            # Only a model the provider listed for this account: the check spends the account's credit.
            return _err(
                "invalid_request", "Choose a model returned by this provider.", 400, rid,
                key="providerModelNotListed",
            )
        cfg = store.resolve(instance_id, named or None)
        if cfg is None:
            return _err(
                "not_found", "Provider account is not configured.", 404, rid,
                key="providerNotConfigured",
            )
        if not cfg.model:
            return _err(
                "invalid_request", "Choose a model for this account first.", 400, rid,
                key="providerChooseModel",
            )
        session = async_get_clientsession(self.hass)
        existing = dict(stored.get("capabilities") or {})
        probed, calls, answered = await async_probe_capabilities(session, cfg, existing.get(cfg.model))
        thinking_checked = cfg.kind == "local_openai" and "thinking" not in (existing.get(cfg.model) or {})
        # Image support is checked only when nothing has said what it is: a
        # provider's own declaration, or a refusal learned in conversation.
        vision_checked = answered and cfg.vision is None
        if vision_checked:
            vision = await async_probe_vision(session, cfg)
            calls += 1
            if vision is not None:
                probed["vision"] = vision

        # Merged over what the provider DECLARED rather than replacing it: the two
        # answer different questions (declared says what exists, probed says what
        # this endpoint accepts) and a probe that established nothing must leave
        # the declared answer standing.
        merged = {**(existing.get(cfg.model) or {}), **probed}
        existing[cfg.model] = merged
        checked_at = utcnow().isoformat()
        if not await store.set_capabilities(instance_id, existing, checked_at):
            return _err(
                "not_found", "Provider account not found.", 404, rid,
                key="providerAccountNotFound",
            )
        if self.hass.data.get(DOMAIN) is not None:
            _audit_admin(self.hass, request, rid, f"provider_probe:{instance_id}", audit_row.action(
                "probe_capabilities", _account_target(_account_row(store, instance_id)), model=cfg.model,
                capabilities=probed))
        return _ok({
            "model": cfg.model,
            "probed": probed,
            "calls": calls,
            "checked_at": checked_at,
            # Whether this backend has an effort control to ask about AT ALL.
            # Without it the panel cannot tell "asked, and the provider ignores
            # unknown options" from "there was nothing here to ask" (a backend
            # whose thinking control is a boolean flag).
            "effort_checkable": _effort_probe_body(cfg.kind, AGENT_CHAT_PROBE_SENTINEL) is not None,
            # A local model's thinking, when the check looked: "switch" when an off method stopped it,
            # "always" when it kept thinking, "none" when it did not visibly think. None when not checked.
            "thinking": (("switch" if probed.get("thinking_off") else "always") if "thinking_off" in probed
                         else "none" if thinking_checked and answered else None),
            # False when the provider declined every question (no credit, a bad
            # key, unreachable). Reporting that as a finding about the model
            # would blame the provider for an account problem.
            "answered": answered,
            # Whether the image check ran; probed.vision says what it found.
            "vision_checked": vision_checked,
        }, request_id=rid)


class PhoenixAgentCliProbeView(PhoenixView):
    """POST /api/phoenix-mcp/admin/agentcli/probe.

    Validate a submitted credential/base URL and list the provider's models
    WITHOUT storing anything, so the Settings form can populate a model dropdown
    before the operator commits (and can cancel with no side effect).
    """

    url = "/api/phoenix-mcp/admin/agentcli/probe"
    name = "api:phoenix-mcp:admin:agentcli:probe"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request.get("phoenix_mcp_rid", "")
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        kind = str(body.get("kind") or "")
        if kind not in PROVIDER_DEFINITIONS:
            return _err(
                "invalid_request", "Unknown provider.", 400, rid,
                key="providerUnknown",
            )

        probe = await _probe_config(kind, body)
        if isinstance(probe, ProbeConfigError):
            return _ok(probe.payload(), request_id=rid)
        cfg = _stored_setup_config(probe)
        store = await _get_secret_store(self.hass)
        if store.has_duplicate(kind, cfg):
            return _err(
                "already_exists", str(DuplicateProviderError()), 409, rid,
                key="providerAlreadyConfigured",
            )
        session = async_get_clientsession(self.hass)
        provider = _build_setup_provider(probe)
        ok, reason = await provider.validate(session)
        if not ok:
            if isinstance(reason, LocalizedReason):
                return _ok(ProbeConfigError(reason, reason.key, reason.params or None).payload(), request_id=rid)
            if reason:
                return _ok(
                    {
                        "ok": False,
                        "error": reason,
                        "message_passthrough": True,
                        "models": [],
                    },
                    request_id=rid,
                )
            return _ok(
                ProbeConfigError(
                    "Connection failed.", "providerConnectionFailedNoDetail",
                ).payload(),
                request_id=rid,
            )
        try:
            models = await provider.list_models(session)
        except DecisionError:
            return _ok(
                ProbeConfigError("Connection failed.", "providerConnectionFailedNoDetail").payload(),
                request_id=rid,
            )
        return _ok({"ok": True, "models": models}, request_id=rid)


# Admin config/models views are kill-switch-immune (like the rest of the admin
# API); the streaming chat view is agent activity and is registered through the
# kill-switch-gated route set in __init__.py.
ALL_AGENT_CHAT_ADMIN_VIEWS: list[type[PhoenixView]] = [
    PhoenixAgentCliProvidersView,
    PhoenixAgentCliProviderView,
    PhoenixAgentCliModelsView,
    PhoenixAgentCliRefreshView,
    PhoenixAgentCliProbeCapsView,
    PhoenixAgentCliProbeView,
]
ALL_AGENT_CHAT_CHAT_VIEWS: list[type[PhoenixView]] = [
    PhoenixAgentCliChatView,
]
