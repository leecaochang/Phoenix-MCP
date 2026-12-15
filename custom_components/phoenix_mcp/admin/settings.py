"""Admin settings views: global settings, routing diagnostics, surface preferences and the wipe."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from aiohttp import web
from homeassistant.core import HomeAssistant

from ..access_key_store import access_key_name_slug, valid_command_routing_languages
from ..ai_task import (
    AiTaskSetupError, ai_evaluate_preferred_status, ai_image_preferred_status,
    ai_task_preferred_status, ai_task_supported, clear_ai_evaluate_preferred, clear_ai_image_preferred,
    clear_ai_task_preferred, set_ai_evaluate_preferred, set_ai_image_preferred, set_ai_task_preferred,
)
from ..approvals import (
    REASON_KILL_SWITCH, REASON_WIPED, collect_pending_approvals_for_wipe, dismiss_approval_notification,
    fire_approval_resolved_event,
)
from ..assist_api import assist_api_supported, async_register_assist_api
from ..catalog_text import LocalizedReason, panel_catalog
from ..debug_capture import async_set_debug_capture_all
from ..edition import EDITION, EDITION_NAME
from ..edition_types import EDITION_PRO
from ..const import (
    AUDIT_FLUSH_INTERVALS, AUDIT_LOG_MAXLENS, CONVERSATION_LOG_LIMITS, CONVERSATION_STYLES,
    DETAIL_LEVELS, DOMAIN, GITHUB_URL, PRO_GITHUB_URL, HOME_COMPANION_CONTROL_DOMAINS, HOME_COMPANION_READ_DOMAINS,
    HOME_COMPANION_SENSOR_CLASSES, MAX_SEARCH_QUERY_LEN, MIN_HA_VERSION, PHOENIX_VERSION,
)
from ..conversation_log import recorder
from ..data import PhoenixData
from ..durable_storage import DurableStorageError
from ..helpers import cancel_expiry_timer
from ..llm.image_generation import image_generation_supported
from ..llm.accounts import (
    _get_secret_store, async_wipe_agentcli_secrets, loaded_decision_account, provider_purpose,
)
from ..locales import canonical_language
from ..panel import async_sync_agentchat_inject, async_sync_rule_buttons
from ..provider_constants import (
    AGENT_CHAT_MAX_ITERATIONS_MAX, AGENT_CHAT_MAX_ITERATIONS_MIN, AGENT_CHAT_MEMORY_CHARS_MAX,
    AGENT_CHAT_MEMORY_CHARS_MIN, PROVIDER_CATALOG_REFRESH_HOURS_MAX, PROVIDER_CATALOG_REFRESH_HOURS_MIN,
)
from ..routing.command_routing import RoutingAuthority, async_evaluate_command, routing_language
from ..routing.decision_batch import async_preview_batch
from ..routing.decision_context import async_preview_context
from ..removal import KeepChoice, async_choose_keep, async_forget_choice, async_keep_choice, provider_reset
from ..rules import RulesSaveError
from ..routing.decision_history import context_history
from ..routing.decision_reference import async_preview_reference
from ..routing.decision_shadow import async_preview_decision
from ..routing.routing_tables import (
    CHAT_COMMAND_ROUTING_MODES, COMMAND_ROUTING_MODES, COMMAND_ROUTING_TIMEOUT_MAX_MS,
    COMMAND_ROUTING_TIMEOUT_MIN_MS, DECISION_REQUEST_BUDGET_MAX, DECISION_TIMEOUT_MAX_MS,
    DECISION_TIMEOUT_MIN_MS, ROUTING_STATISTICS_SURFACES, TOOL_ROUTING_MODES, TOOL_ROUTING_SETTINGS,
)
from ..routing.tool_routing import qualified_languages
from ..tool_catalog import tool_catalog_counts
from ..tools.esphome import esphome_availability
from ..view_base import PhoenixView, _err
from ..voice_agent import (
    VoicePipelineError, assist_pipeline_preferred, assist_pipeline_supported,
    async_create_assist_pipeline, async_remove_assist_pipeline, async_set_assist_pipeline_preferred,
)
from ..ws_dispatch import async_lovelace_resources
from .audit_payload import action, changes, created, deleted, fields_of
from .common import (
    _audit_admin, _in_menu, _ok, _read_body, _unknown_fields, require_admin, require_admin_before_ready,
)

_LOGGER = logging.getLogger(__name__)
# What an AI Task default change records: Home Assistant's default entity and its name.
_AI_TASK_DEFAULT = ("gen_data_entity_id", "gen_data_name")
_AI_EVALUATE_DEFAULT = ("evaluate_entity_id", "evaluate_name")
_AI_IMAGE_DEFAULT = ("gen_image_entity_id", "gen_image_name")


class PhoenixAdminInfoView(PhoenixView):
    """GET /api/phoenix-mcp/admin/info - integration metadata."""

    url = "/api/phoenix-mcp/admin/info"
    name = "api:phoenix-mcp:admin:info"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        return _ok({
            "version": PHOENIX_VERSION,
            "min_ha_version": MIN_HA_VERSION,
            "edition": EDITION_NAME,
            # This build's repository, then both editions' for the About links.
            "github_url": PRO_GITHUB_URL if EDITION_NAME == EDITION_PRO else GITHUB_URL,
            "marketplace_url": GITHUB_URL,
            "pro_url": PRO_GITHUB_URL,
            "tool_count": tool_catalog_counts(),
            # What a Home Companion key can reach whatever the permission tree says,
            # so the tree and Permissions Summary can show what the resolver allows.
            "home_companion_reach": {
                "control_domains": sorted(HOME_COMPANION_CONTROL_DOMAINS),
                "read_domains": sorted(HOME_COMPANION_READ_DOMAINS),
                "sensor_classes": sorted(HOME_COMPANION_SENSOR_CLASSES),
            },
        }, request_id=request["phoenix_mcp_rid"])


class PhoenixAdminCatalogView(PhoenixView):
    """GET /api/phoenix-mcp/admin/catalog/{language} - the panel's string catalog.

    Served here because hassfest closes translations/ to HA's categories. Admin-only and
    kill-switch immune, so a panel can still render while turning the switch back off.
    """

    url = "/api/phoenix-mcp/admin/catalog/{language}"
    name = "api:phoenix-mcp:admin:catalog"
    requires_auth = True

    @require_admin_before_ready
    async def get(self, request: web.Request, language: str) -> web.Response:
        resources = await self.hass.async_add_executor_job(panel_catalog, language)
        if not resources:
            return _err(
                "not_found", "Catalog not found.", 404,
                request_id=request["phoenix_mcp_rid"],
                key="catalogNotFound",
            )
        return _ok(
            {"language": canonical_language(language), "resources": resources},
            request_id=request["phoenix_mcp_rid"],
        )


def _settings_response(settings, hass: HomeAssistant) -> dict:
    """Return the settings dict plus computed, non-persisted capability flags.

    ``assist_api_supported`` drives the Assist bind toggle. The esphome_* flags report what
    exists on the system; tool announcement ignores ``esphome_builder_live``.
    """


    body = settings.to_dict()
    cfg = loaded_decision_account(hass, settings.decision_provider_id) if hass and settings.decision_provider_id else None
    body["tool_routing_qualified_languages"] = qualified_languages(cfg)
    body["assist_api_supported"] = assist_api_supported()
    body["voice_agent_pipeline_supported"] = assist_pipeline_supported()
    body["voice_agent_pipeline_preferred"] = (
        assist_pipeline_preferred(hass, settings.voice_agent_pipeline_id) if hass else False
    )
    body["ai_task_supported"] = ai_task_supported()
    esphome = esphome_availability(hass)
    body["esphome_integration"] = esphome.integration
    body["esphome_builder"] = esphome.builder
    body["esphome_builder_live"] = esphome.builder_live
    return body


# ---------------------------------------------------------------------------
# Settings PATCH: the writable surface, its validation, and its side effects.
#
# The flow: filter to what is writable, validate/coerce it, apply it under the
# store lock, then run the side effects keyed on which settings actually moved.
# The sets below live at module level, not as handler locals, so they are also
# the readable statement of what this endpoint will accept.
# ---------------------------------------------------------------------------
_BOOL_SETTINGS = frozenset({
    "kill_switch", "disable_all_logging", "log_allowed", "log_denied",
    "log_rate_limited", "log_entity_names", "log_client_ip", "notify_on_rate_limit",
    "notify_on_approval", "rule_buttons_enabled", "hide_empty_my_workspace", "access_key_presets_enabled",
    "agentcli_global", "agentcli_home_focused", "voice_agent_enabled",
    "voice_agent_home_focused", "ai_task_enabled", "ai_task_decisions_enabled", "decision_shadow_enabled",
    "ai_image_enabled",
    "agentcli_routing_shadow_enabled", "conversation_log_enabled",
    "provider_catalog_refresh_enabled", "health_enabled",
}) | (
    # Only an edition that offers the wide debug capture has its switch; any other refuses it as unknown.
    frozenset({"debug_capture_all"}) if EDITION.debug_wide_read_cap is not None else frozenset()
)

_CONVERSATION_STYLE_SETTINGS = frozenset({
    "agentcli_conversation_style", "voice_agent_conversation_style",
    "ai_task_conversation_style",
})

_DETAIL_LEVEL_SETTINGS = frozenset({
    "agentcli_detail_level", "voice_agent_detail_level", "ai_task_detail_level",
})

# Nullable string settings: None/"" clears, anything else must be a string.
# The access key and provider ones are additionally checked against live records
# below, so the panel cannot point a surface at a dead access key or provider.
_NULLABLE_STRING_SETTINGS = (
    "voice_agent_access_key_id", "voice_agent_provider_id", "voice_agent_model",
    "ai_task_access_key_id", "ai_task_provider_id", "ai_task_model", "ai_task_decisions_access_key_id",
    "ai_image_access_key_id", "ai_image_provider_id", "ai_image_model",
    "decision_provider_id", "decision_provider_default_id",
)

# (access key setting, provider setting) pairs validated against live records.
_SURFACE_ACCESS_KEY_PROVIDER_PAIRS = (
    ("voice_agent_access_key_id", "voice_agent_provider_id"),
    ("ai_task_access_key_id", "ai_task_provider_id"),
    ("ai_image_access_key_id", "ai_image_provider_id"),
)

_PATCHABLE_SETTINGS = _BOOL_SETTINGS | set(CONVERSATION_LOG_LIMITS) | {
    *TOOL_ROUTING_SETTINGS.values(),
    "voice_agent_routing_mode", "agentcli_routing_mode", "command_routing_languages", "command_routing_timeout_ms", "decision_timeout_ms", "decision_request_budget",
    "audit_flush_interval", "audit_log_maxlen",
    "agentcli_memory_chars", "agentcli_max_iterations", "assist_bound_access_key_id",
    "provider_catalog_refresh_hours",
    *_NULLABLE_STRING_SETTINGS,
} | _CONVERSATION_STYLE_SETTINGS | _DETAIL_LEVEL_SETTINGS


def _coerce_int_setting(
    patchable: dict,
    key: str,
    rid: str,
    *,
    allowed: frozenset[int] | None = None,
    bounds: tuple[int, int] | None = None,
) -> web.Response | None:
    """Coerce one integer setting in place. Returns an error response or None.

    The panel posts strings, so int() is deliberate. ``allowed`` rejects values off a fixed
    menu; ``bounds`` clamps limits to the nearest sane value.
    """
    try:
        value = int(patchable[key])
    except (TypeError, ValueError):
        return _err(
            "invalid_request", f"{key} must be an integer.", 400, rid,
            key="integerRequired", params={"field": key},
        )
    if allowed is not None and value not in allowed:
        return _err(
            "invalid_request", f"{key} must be one of: {sorted(allowed)}.",
            400, rid, key="valueAllowed",
            params={"field": key, "values": ", ".join(str(v) for v in sorted(allowed))},
        )
    if bounds is not None:
        value = max(bounds[0], min(bounds[1], value))
    patchable[key] = value
    return None


async def _validated_settings_patch(
    body: dict, data: PhoenixData, hass: HomeAssistant, rid: str
) -> tuple[dict, web.Response | None]:
    """Filter a PATCH body to the writable settings and validate them.

    Returns (patchable, None), or ({}, error_response) on the first rejection. Never writes.
    """
    if (refused := _unknown_fields(body, _PATCHABLE_SETTINGS, rid)) is not None:
        return {}, refused

    patchable = {k: v for k, v in body.items() if k in _PATCHABLE_SETTINGS}

    for key in _BOOL_SETTINGS & patchable.keys():
        if not isinstance(patchable[key], bool):
            return {}, _err(
                "invalid_request", f"{key!r} must be a boolean (true or false).",
                400, rid, key="booleanRequired", params={"field": key},
            )



    for key in _CONVERSATION_STYLE_SETTINGS & patchable.keys():
        if not isinstance(patchable[key], str) or patchable[key] not in CONVERSATION_STYLES:
            return {}, _err(
                "invalid_request", f"{key} must be one of: {sorted(CONVERSATION_STYLES)}.",
                400, rid, key="valueAllowed",
                params={"field": key, "values": ", ".join(sorted(CONVERSATION_STYLES))},
            )
    for key in _DETAIL_LEVEL_SETTINGS & patchable.keys():
        if not isinstance(patchable[key], str) or patchable[key] not in DETAIL_LEVELS:
            return {}, _err(
                "invalid_request", f"{key} must be one of: {sorted(DETAIL_LEVELS)}.",
                400, rid, key="valueAllowed",
                params={"field": key, "values": ", ".join(sorted(DETAIL_LEVELS))},
            )

    for key, modes in (("voice_agent_routing_mode", COMMAND_ROUTING_MODES),
                       ("agentcli_routing_mode", CHAT_COMMAND_ROUTING_MODES),
                       *((key, TOOL_ROUTING_MODES) for key in TOOL_ROUTING_SETTINGS.values())):
        if key in patchable and (not isinstance(patchable[key], str) or patchable[key] not in modes):
            return {}, _err(
                "invalid_request", "Unsupported command routing mode.", 400, rid,
                key="valueAllowed", params={"field": key, "values": ", ".join(sorted(modes))},
            )
    if "command_routing_languages" in patchable and not valid_command_routing_languages(patchable["command_routing_languages"]):
        return {}, _err("invalid_request", "Invalid command routing languages.", 400, rid,
                        key="routingLanguagesInvalid")
    if "command_routing_timeout_ms" in patchable:
        value = patchable["command_routing_timeout_ms"]
        if (type(value) is not int or not
                COMMAND_ROUTING_TIMEOUT_MIN_MS <= value <= COMMAND_ROUTING_TIMEOUT_MAX_MS):
            return {}, _err(
                "invalid_request", "Invalid recognition time budget.", 400, rid,
                key="conversationLimitInvalid", params={"field": "command_routing_timeout_ms",
                "min": COMMAND_ROUTING_TIMEOUT_MIN_MS, "max": COMMAND_ROUTING_TIMEOUT_MAX_MS},
            )

    if "decision_timeout_ms" in patchable:
        value = patchable["decision_timeout_ms"]
        if type(value) is not int or not DECISION_TIMEOUT_MIN_MS <= value <= DECISION_TIMEOUT_MAX_MS:
            return {}, _err("invalid_request", "Invalid decision time budget.", 400, rid, key="conversationLimitInvalid",
                            params={"field": "decision_timeout_ms", "min": DECISION_TIMEOUT_MIN_MS, "max": DECISION_TIMEOUT_MAX_MS})

    if 'decision_request_budget' in patchable:
        value = patchable['decision_request_budget']
        if type(value) is not int or not 0 <= value <= DECISION_REQUEST_BUDGET_MAX:
            return {}, _err('invalid_request', 'Invalid decision request limit.', 400, rid, key='conversationLimitInvalid',
                            params={'field': 'decision_request_budget', 'min': 0, 'max': DECISION_REQUEST_BUDGET_MAX})

    for key, (lo, hi) in CONVERSATION_LOG_LIMITS.items():
        if key in patchable and (type(patchable[key]) is not int or not lo <= patchable[key] <= hi):
            return {}, _err("invalid_request", "Invalid conversation retention limit.", 400, rid,
                            key="conversationLimitInvalid", params={"field": key, "min": lo, "max": hi})

    int_checks = (
        ("audit_flush_interval", {"allowed": AUDIT_FLUSH_INTERVALS}),
        ("audit_log_maxlen", {"allowed": AUDIT_LOG_MAXLENS}),
        ("agentcli_memory_chars",
         {"bounds": (AGENT_CHAT_MEMORY_CHARS_MIN, AGENT_CHAT_MEMORY_CHARS_MAX)}),
        ("agentcli_max_iterations",
         {"bounds": (AGENT_CHAT_MAX_ITERATIONS_MIN, AGENT_CHAT_MAX_ITERATIONS_MAX)}),
        ("provider_catalog_refresh_hours",
         {"bounds": (PROVIDER_CATALOG_REFRESH_HOURS_MIN, PROVIDER_CATALOG_REFRESH_HOURS_MAX)}),
    )
    for key, kwargs in int_checks:
        if key in patchable:
            err = _coerce_int_setting(patchable, key, rid, **kwargs)
            if err is not None:
                return {}, err

    if "assist_bound_access_key_id" in patchable:
        # None/"" unbinds; a string must reference a currently active access key, so
        # the panel cannot bind Assist to a revoked/expired/ghost id.
        val = patchable["assist_bound_access_key_id"]
        if val in (None, ""):
            patchable["assist_bound_access_key_id"] = None
        elif not isinstance(val, str):
            return {}, _err(
                "invalid_request", "assist_bound_access_key_id must be an access key id string or null.",
                400, rid, key="accessKeyIdOrNull", params={"field": "assist_bound_access_key_id"},
            )
        else:
            bound = data.store.get_access_key_by_id(val)
            if bound is None or not bound.is_valid():
                return {}, _err(
                    "invalid_request", "assist_bound_access_key_id must reference an active access key.",
                    400, rid, key="activeAccessKeyRequired",
                )

    # Voice-agent and AI-Task string fields: each is None/"" (clear) or must
    # reference a live target, so the panel cannot point either surface at a dead
    # access key or provider. Both runtime surfaces still degrade gracefully if the set
    # is incomplete.
    for vkey in _NULLABLE_STRING_SETTINGS:
        if vkey not in patchable:
            continue
        if patchable[vkey] in (None, ""):
            patchable[vkey] = None
        elif not isinstance(patchable[vkey], str):
            return {}, _err(
                "invalid_request", f"{vkey} must be a string or null.", 400, rid,
                key="stringOrNull", params={"field": vkey},
            )

    provider_store = None
    for tkey, pkey in _SURFACE_ACCESS_KEY_PROVIDER_PAIRS:
        if patchable.get(tkey):
            vtok = data.store.get_access_key_by_id(patchable[tkey])
            if vtok is None or not vtok.is_valid():
                return {}, _err(
                    "invalid_request", f"{tkey} must reference an active access key.",
                    400, rid, key="activeAccessKeyRequired",
                )
        if patchable.get(pkey):
            if provider_store is None:
                provider_store = await _get_secret_store(hass)
            record = provider_store.get(patchable[pkey])
            if not isinstance(record, dict) or provider_purpose(record.get("kind", "")) != "conversation":
                return {}, _err(
                    "invalid_request", f"{pkey} must reference a configured provider account.",
                    400, rid, key="configuredProviderRequired", params={"field": pkey},
                )
            if pkey == "ai_image_provider_id" and not image_generation_supported(
                    record.get("kind", ""), record.get("endpoint_id")):
                return {}, _err(
                    "invalid_request",
                    "Choose a provider account that can generate images.",
                    400, rid, key="imageProviderRequired",
                )

    for decision_key in ("decision_provider_id", "decision_provider_default_id"):
        if patchable.get(decision_key):
            provider_store = await _get_secret_store(hass)
            if provider_store.resolve(patchable[decision_key], purpose="decision") is None:
                return {}, _err("invalid_request", "Choose a decision provider account.", 400, rid,
                                key="configuredProviderRequired", params={"field": decision_key})
    # The selected default and the account in use move together: using an account
    # selects it, and re-selecting while one is in use switches the one in use.
    # Turning the provider off (decision_provider_id null) keeps the selection.
    current = data.store.get_settings()
    if patchable.get("decision_provider_id") and "decision_provider_default_id" not in patchable:
        patchable["decision_provider_default_id"] = patchable["decision_provider_id"]
    elif (patchable.get("decision_provider_default_id") and "decision_provider_id" not in patchable
            and current.decision_provider_id):
        patchable["decision_provider_id"] = patchable["decision_provider_default_id"]
    if patchable.get("ai_task_decisions_access_key_id"):
        bound = data.store.get_access_key_by_id(patchable["ai_task_decisions_access_key_id"])
        if bound is None or not bound.is_valid():
            return {}, _err(
                "invalid_request", "ai_task_decisions_access_key_id must reference an active access key.",
                400, rid, key="activeAccessKeyRequired",
            )
    if (patchable.get("decision_shadow_enabled") or patchable.get("ai_task_decisions_enabled")
            or patchable.get("voice_agent_routing_mode") == "hybrid"
            or patchable.get("agentcli_routing_mode") == "hybrid"
            or any(patchable.get(key) in ("observe", "advise") for key in TOOL_ROUTING_SETTINGS.values())):
        account = patchable.get("decision_provider_id", data.store.get_settings().decision_provider_id)
        provider_store = await _get_secret_store(hass)
        if not account or provider_store.resolve(account, purpose="decision") is None:
            return {}, _err("invalid_request", "Choose a decision provider account.", 400, rid,
                            key="decisionProviderRequired")
    if any(patchable.get(key) == "advise" for key in TOOL_ROUTING_SETTINGS.values()):
        provider_store = await _get_secret_store(hass)
        account = patchable.get("decision_provider_id", data.store.get_settings().decision_provider_id)
        if not qualified_languages(provider_store.resolve(account or "", purpose="decision")):
            return {}, _err("invalid_request", "Tool routing advice isn't available for this decision model.",
                            400, rid, key="toolRoutingUnqualified")
    if "decision_provider_id" in patchable and patchable["decision_provider_id"] is None:
        patchable["decision_shadow_enabled"] = False
        patchable["ai_task_decisions_enabled"] = False
        patchable.update({key: "off" for key in TOOL_ROUTING_SETTINGS.values()})
        for key in ("voice_agent_routing_mode", "agentcli_routing_mode"):
            if getattr(data.store.get_settings(), key) == "hybrid":
                patchable.setdefault(key, "off")
    if any(patchable.get(key) in ("auto", "off")
           for key in ("voice_agent_routing_mode", "agentcli_routing_mode")):
        patchable.update(decision_shadow_enabled=False, agentcli_routing_shadow_enabled=False)
    return patchable, None


async def _apply_settings_side_effects(
    hass: HomeAssistant,
    data: PhoenixData,
    patchable: dict,
    updated: Any,
    old_kill_switch: bool,
) -> bool:
    """Run the live re-syncs a settings change implies, in order.

    Keyed on what moved. Returns whether a torn-down voice assistant is still in Home
    Assistant. A runtime retired by a reload during the request changes nothing live: the
    saved settings reach its successor, whose registrations its closures would undo.
    """
    voice_assistant_kept = False
    recorder(data)
    await data.conversations.async_save()
    if hass.data.get(DOMAIN) is not data or data.shutting_down:
        return voice_assistant_kept

    if "audit_log_maxlen" in patchable:
        data.audit.resize(patchable["audit_log_maxlen"])

    if "audit_flush_interval" in patchable and data.reschedule_audit_flush is not None:
        data.reschedule_audit_flush()

    if "kill_switch" in patchable and updated.kill_switch and not old_kill_switch:
        # Nothing begun before the kill switch may finish after it: open sign-in windows,
        # parked requests and unredeemed codes go. Approved sign-ins stay, paused.
        data.oauth.clear()
        if data.health is not None:
            # As Health turned off: a running scan stops and every grant ends. In the
            # background, because ending a grant takes the settings lock still held here.
            hass.async_create_background_task(
                data.health.async_disable(REASON_KILL_SWITCH, "access_ended"), "phoenix_mcp_health_kill_switch")

    if "kill_switch" in patchable and old_kill_switch and not updated.kill_switch:
        # Kill switch just deactivated: re-register routes if not already registered.
        if not data.routes_registered and data.async_register_routes:
            await data.async_register_routes()
            data.routes_registered = True

    if "kill_switch" in patchable:
        # Keep the selected API available with zero tools while agent work is disabled.
        async_register_assist_api(hass, data)

    # Re-sync the Phoenix MCP voice conversation agent when its config or the kill switch
    # changed; the closure reads current settings and registers/unregisters to match.
    voice_touched = any(k.startswith("voice_agent_") for k in patchable)
    if data.async_sync_voice_agent is not None and ("kill_switch" in patchable or voice_touched):
        data.async_sync_voice_agent()

    # If a voice-agent config change left it not fully configured (disabled, or a
    # access key/provider/model cleared), tear down any Phoenix-created Assist pipeline so a
    # broken assistant is not left pointing at the unregistered agent. The kill
    # switch is intentionally excluded (it keeps the agent registered-but-declining,
    # so its pipeline stays valid). No-op when nothing is tracked. Must run AFTER the
    # re-sync above, which is what unregisters the agent.
    if voice_touched:
        now = data.store.get_settings()
        fully = bool(
            now.voice_agent_enabled and now.voice_agent_access_key_id
            and now.voice_agent_provider_id and now.voice_agent_model
        )
        if not fully and now.voice_agent_pipeline_id is not None:
            voice_assistant_kept = await async_remove_assist_pipeline(hass, data)

    # Add/remove Phoenix's AI Task entities to match their config (each exists only while
    # fully configured), so each appears in Home Assistant's pickers only when usable.
    if data.async_sync_ai_task is not None and hass.data.get(DOMAIN) is data and (
        "kill_switch" in patchable or "decision_provider_id" in patchable
        or any(k.startswith(("ai_task_", "ai_image_")) for k in patchable)
    ):
        data.async_sync_ai_task()

    if "rule_buttons_enabled" in patchable:
        # Add or remove the in-context guardrail buttons. Takes effect on the
        # next full HA page load (already-open tabs are unaffected).
        await async_sync_rule_buttons(hass)

    if "agentcli_global" in patchable:
        # Add/remove the global Agent Chat window module. Takes effect on the
        # next full HA page load (already-open tabs are unaffected).
        await async_sync_agentchat_inject(hass)

    if "debug_capture_all" in patchable:
        # Off drops the records only the wide capture kept.
        async_set_debug_capture_all(hass, EDITION.debug_wide_read_cap is not None and updated.debug_capture_all)

    if "health_enabled" in patchable and not data.store.get_settings().health_enabled and data.health is not None:
        # Off stops a running scan and ends every grant; the report and settings stay. Ending a
        # grant takes the settings lock this request still holds, so it runs once that is released.
        hass.async_create_background_task(data.health.async_disable(), "phoenix_mcp_health_disable")

    return voice_assistant_kept


class PhoenixAdminRoutingStatisticsView(PhoenixView):
    """Aggregate Phoenix-owned turn statistics, available only to administrators."""

    url = "/api/phoenix-mcp/admin/command-routing/statistics"
    name = "api:phoenix-mcp:admin:command-routing:statistics"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        data = self.hass.data[DOMAIN]
        return _ok(data.routing_statistics.summary(), request_id=request["phoenix_mcp_rid"])

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        if set(body) != {"surface", "confirm"} or not _in_menu(body.get("surface"), ROUTING_STATISTICS_SURFACES) or body.get("confirm") is not True:
            return _err("invalid_request", "Choose Voice, Chat, or Evaluate and confirm the statistics reset.", 400, rid, key="routingStatisticsResetInvalid")
        data = self.hass.data[DOMAIN]
        await data.routing_statistics.async_reset(body["surface"])
        _audit_admin(self.hass, request, rid, request.path, action("reset_statistics", surface=body["surface"]))
        return _ok(data.routing_statistics.summary(), request_id=rid)


class PhoenixAdminCommandPreviewView(PhoenixView):
    """Admin-only inert recognition preview; not an MCP tool."""

    url = "/api/phoenix-mcp/admin/command-routing/preview"
    name = "api:phoenix-mcp:admin:command-routing:preview"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        data: PhoenixData = self.hass.data[DOMAIN]
        return _ok({**data.command_routing.summary(), "decision_shadow": data.decision_shadow.summary(),
                    'request_budget': data.decision_budget.summary(data.store.get_settings().decision_request_budget)},
                   request_id=request["phoenix_mcp_rid"])

    @require_admin
    async def post(self, request: web.Request) -> web.Response:

        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        sentence = body.get("sentence")
        access_key_id = body.get("access_key_id")
        if (set(body) - {"access_key_id", "sentence", "language", "decision", "targets", "messages", "batch", "numeric", "references"}
                or not isinstance(sentence, str) or not sentence.strip()
                or len(sentence) > MAX_SEARCH_QUERY_LEN
                or not isinstance(access_key_id, str)
                or routing_language(body.get("language", "en"), preview=True) is None
                or type(body.get("decision", False)) is not bool
                or type(body.get("references", False)) is not bool
                or (body.get("references") and "messages" not in body)
                or type(body.get("batch", False)) is not bool
                or type(body.get("numeric", False)) is not bool or (body.get("numeric") and not body.get("batch"))
                or (body.get("batch") and (not body.get("decision") or not body.get("targets") or "messages" in body))
                or type(body.get("targets", False)) is not bool or (body.get("targets") and not body.get("decision"))
                or ("messages" in body and (not body.get("decision") or body.get("targets")
                                            or context_history(body["messages"], structured=True) is None))):
            return _err("invalid_request", "Invalid command preview request.", 400, rid,
                        key="routingPreviewInvalid")
        access_key = data.store.get_access_key_by_id(access_key_id)
        if access_key is None or not access_key.is_valid():
            return _err("invalid_request", "Select an active access key.", 400, rid,
                        key="activeAccessKeyRequired")
        authority = RoutingAuthority.capture(data, access_key)
        language = body.get("language", "en")
        result = await async_evaluate_command(self.hass, data, access_key, sentence, language, preview=True)
        if "messages" in body:
            reviewer = async_preview_context
            if body.get("references"):
                reviewer = async_preview_reference
            result["context_review"] = await reviewer(
                self.hass, data, access_key, sentence, language, body["messages"], result)
            if result["context_review"]["reason"] in ("context_changed", "authority_changed"):
                result.update(route="provider", reason=result["context_review"]["reason"], proposal=None)
        elif body.get("batch"):
            result["batch_review"] = await async_preview_batch(self.hass, data, access_key, sentence, language, result,
                                                             numeric_preview=body.get("numeric", False))
            if result["batch_review"]["reason"] in ("targets_changed", "authority_changed"):
                result.update(route="provider", reason=result["batch_review"]["reason"], proposal=None)
        elif body.get("decision"):
            result["decision_shadow"] = await async_preview_decision(
                self.hass, data, access_key, sentence, language, result, targets=body.get("targets", False), ingress="preview")
        if authority.current(self.hass) is None:
            result = {"route": "provider", "reason": "authority_changed", "proposal": None,
                      "executed": False, "elapsed_ms": result["elapsed_ms"]}
        return _ok({**result, "voice_observations": data.command_routing.summary(),
                    "decision_observations": data.decision_shadow.summary()}, request_id=rid)


class PhoenixAdminSettingsView(PhoenixView):
    """GET/PATCH /api/phoenix-mcp/admin/settings - read or update global integration settings."""

    url = "/api/phoenix-mcp/admin/settings"
    name = "api:phoenix-mcp:admin:settings"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        data: PhoenixData = self.hass.data[DOMAIN]
        return _ok(_settings_response(data.store.get_settings(), self.hass), request_id=request["phoenix_mcp_rid"])

    @require_admin
    async def patch(self, request: web.Request) -> web.Response:

        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]

        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body

        # Keep persistence and live reconciliation in one request-order critical
        # section. Reference validation belongs here too: access key archival and
        # provider deletion participate in this lock, so a target proved live
        # here cannot disappear before the settings write.
        async with data.settings_update_lock:
            patchable, invalid = await _validated_settings_patch(
                body, data, self.hass, rid
            )
            if invalid is not None:
                return invalid

            async with data.store.async_lock:
                data.decision_shadow.cancel()
                settings_before = data.store.get_settings()
                old_kill_switch = data.store.get_settings().kill_switch
                old_presets_enabled = data.store.get_settings().access_key_presets_enabled
                updated = await data.store.async_patch_settings(**patchable)
                if updated.access_key_presets_enabled and not old_presets_enabled:
                    # Feature just enabled: every access key gets a "Default preset" from
                    # its current state (workspace model). Idempotent on re-enables.
                    seeded = await data.store.async_seed_default_presets()
                    if seeded:
                        _LOGGER.info("Access key presets enabled; seeded a default preset on %d access key(s)", seeded)

            voice_assistant_kept = await _apply_settings_side_effects(
                self.hass, data, patchable, updated, old_kill_switch,
            )

        # The change that turns logging off is recorded under the settings it
        # replaced, so the log says when it went quiet.
        logging_on = not updated.disable_all_logging and updated.log_allowed
        _audit_admin(self.hass, request, rid, request.path,
                     changes(fields_of(settings_before, patchable), fields_of(updated, patchable)),
                     settings=updated if logging_on else settings_before)
        body = _settings_response(updated, self.hass)
        if voice_assistant_kept:
            body["voice_agent_pipeline_kept"] = True
        return _ok(body, request_id=rid)


class PhoenixAdminVoiceAgentPipelineView(PhoenixView):
    """POST/DELETE /api/phoenix-mcp/admin/voice_agent/pipeline - one-click Assist setup.

    POST creates an Assist pipeline pointed at Phoenix MCP's conversation agent (optionally
    the preferred assistant) so the operator does not have to wire it up by hand;
    DELETE removes the Phoenix-created pipeline again. Admin session auth only.
    """

    url = "/api/phoenix-mcp/admin/voice_agent/pipeline"
    name = "api:phoenix-mcp:admin:voice_agent:pipeline"
    requires_auth = True

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]

        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        preferred = body.get("preferred", True)
        if not isinstance(preferred, bool):
            return _err(
                "invalid_request", "preferred must be a boolean.", 400, rid,
                key="booleanRequired", params={"field": "preferred"},
            )

        entries = self.hass.config_entries.async_entries(DOMAIN)
        if not entries:
            return _err(
                "not_found", "Phoenix MCP is not set up.", 404, rid,
                key="setupMissing",
            )

        try:
            async with data.settings_update_lock:
                result = await async_create_assist_pipeline(
                    self.hass, entries[0], data, preferred=preferred
                )
        except VoicePipelineError as err:
            _LOGGER.warning("Assist pipeline setup failed", exc_info=True)
            # Each cause carries its own message key; an unexpected one keeps the general message.
            reason = err.args[0] if err.args and isinstance(err.args[0], LocalizedReason) else LocalizedReason(
                str(err) or "Could not create the Phoenix MCP Assist pipeline.", "assistPipelineFailed")
            return _err("invalid_request", str(reason), 400, rid, key=reason.key)
        _audit_admin(self.hass, request, rid, "voice_agent_pipeline", created(
            id=result.get("pipeline_id"), name=result.get("name"), preferred=result.get("preferred")))
        return _ok(result, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        async with data.settings_update_lock:
            pipeline_id = data.store.get_settings().voice_agent_pipeline_id
            kept = await async_remove_assist_pipeline(self.hass, data)
        _audit_admin(self.hass, request, rid, "voice_agent_pipeline", deleted(id=pipeline_id, kept=kept))
        # kept: Home Assistant still has the pipeline (its only one, or deletion failed).
        return _ok({"ok": True, "kept": kept}, request_id=rid)


class PhoenixAdminVoiceAgentPreferredView(PhoenixView):
    """POST/DELETE /api/phoenix-mcp/admin/voice_agent/pipeline/preferred.

    POST makes the Phoenix-created Assist pipeline preferred; DELETE stops that but keeps it.
    Admin session auth only.
    """

    url = "/api/phoenix-mcp/admin/voice_agent/pipeline/preferred"
    name = "api:phoenix-mcp:admin:voice_agent:pipeline:preferred"
    requires_auth = True

    async def _change(self, request: web.Request, preferred: bool) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        try:
            async with data.settings_update_lock:
                was = assist_pipeline_preferred(self.hass, data.store.get_settings().voice_agent_pipeline_id)
                result = await async_set_assist_pipeline_preferred(self.hass, data, preferred=preferred)
        except VoicePipelineError as err:
            _LOGGER.warning("Assist pipeline preference change failed", exc_info=True)
            # Each cause carries its own message key; an unexpected one keeps the general message.
            reason = err.args[0] if err.args and isinstance(err.args[0], LocalizedReason) else LocalizedReason(
                str(err) or "Could not change the preferred assistant. Check the Home Assistant log, then try again.",
                "assistantPreferredFailed")
            return _err("invalid_request", str(reason), 400, rid, key=reason.key)
        _audit_admin(self.hass, request, rid, "voice_agent_pipeline", changes(
            {"preferred": was}, {"preferred": result.get("preferred")}, pipeline_id=result.get("pipeline_id")))
        return _ok(result, request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        return await self._change(request, True)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        return await self._change(request, False)


class PhoenixAdminAiTaskPreferredView(PhoenixView):
    """GET/POST/DELETE /api/phoenix-mcp/admin/ai_task/preferred - the default data generation entity.

    POST makes Phoenix's entity HA's default, overwriting any prior one; DELETE clears it if
    it is Phoenix's; GET reports the state, so the panel can warn first. Admin session auth
    only.
    """

    url = "/api/phoenix-mcp/admin/ai_task/preferred"
    name = "api:phoenix-mcp:admin:ai_task:preferred"
    requires_auth = True

    def _entry(self) -> Any:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries else None

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return _err(
                "not_found", "Phoenix MCP is not set up.", 404, rid,
                key="setupMissing",
            )
        return _ok(ai_task_preferred_status(self.hass, entry), request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return _err(
                "not_found", "Phoenix MCP is not set up.", 404, rid,
                key="setupMissing",
            )
        try:
            before = ai_task_preferred_status(self.hass, entry)
            result = set_ai_task_preferred(self.hass, entry)
            _audit_admin(self.hass, request, rid, "ai_task_preferred", changes(before, result, _AI_TASK_DEFAULT))
            return _ok(result, request_id=rid)
        except AiTaskSetupError as err:
            _LOGGER.warning("Data Generation default setup failed", exc_info=True)
            # Each cause carries its own message key; an unexpected one keeps the general message.
            reason = err.args[0] if err.args and isinstance(err.args[0], LocalizedReason) else LocalizedReason(
                str(err) or "Could not make Phoenix MCP Data Generation the default. Check the Home Assistant log, then try again.",
                "aiTaskPreferredFailed")
            return _err("invalid_request", str(reason), 400, rid, key=reason.key)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return _err(
                "not_found", "Phoenix MCP is not set up.", 404, rid,
                key="setupMissing",
            )
        before = ai_task_preferred_status(self.hass, entry)
        result = clear_ai_task_preferred(self.hass, entry)
        _audit_admin(self.hass, request, rid, "ai_task_preferred", changes(before, result, _AI_TASK_DEFAULT))
        return _ok(result, request_id=rid)


class PhoenixAdminAiEvaluatePreferredView(PhoenixView):
    """GET/POST/DELETE /api/phoenix-mcp/admin/ai_task/evaluate_preferred - the default Decisions entity.

    POST makes Phoenix's entity HA's default, overwriting any prior one; DELETE clears it if
    it is Phoenix's; GET reports the state. Admin session auth only.
    """

    url = "/api/phoenix-mcp/admin/ai_task/evaluate_preferred"
    name = "api:phoenix-mcp:admin:ai_task:evaluate_preferred"
    requires_auth = True

    def _entry(self) -> Any:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries else None

    def _missing(self, rid: str) -> web.Response:
        return _err("not_found", "Phoenix MCP is not set up.", 404, rid, key="setupMissing")

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        return _ok(ai_evaluate_preferred_status(self.hass, entry), request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        before = ai_evaluate_preferred_status(self.hass, entry)
        try:
            result = set_ai_evaluate_preferred(self.hass, entry)
        except AiTaskSetupError as err:
            reason = err.args[0]
            return _err("invalid_request", str(reason), 400, rid, key=reason.key)
        _audit_admin(self.hass, request, rid, "ai_evaluate_preferred", changes(before, result, _AI_EVALUATE_DEFAULT))
        return _ok(result, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        before = ai_evaluate_preferred_status(self.hass, entry)
        result = clear_ai_evaluate_preferred(self.hass, entry)
        _audit_admin(self.hass, request, rid, "ai_evaluate_preferred", changes(before, result, _AI_EVALUATE_DEFAULT))
        return _ok(result, request_id=rid)


class PhoenixAdminAiImagePreferredView(PhoenixView):
    """GET/POST/DELETE /api/phoenix-mcp/admin/ai_task/image_preferred - the default image generation entity.

    POST makes Phoenix's entity HA's default, overwriting any prior one; DELETE clears it if
    it is Phoenix's; GET reports the state. Admin session auth only.
    """

    url = "/api/phoenix-mcp/admin/ai_task/image_preferred"
    name = "api:phoenix-mcp:admin:ai_task:image_preferred"
    requires_auth = True

    def _entry(self) -> Any:
        entries = self.hass.config_entries.async_entries(DOMAIN)
        return entries[0] if entries else None

    def _missing(self, rid: str) -> web.Response:
        return _err("not_found", "Phoenix MCP is not set up.", 404, rid, key="setupMissing")

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        return _ok(ai_image_preferred_status(self.hass, entry), request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        before = ai_image_preferred_status(self.hass, entry)
        try:
            result = set_ai_image_preferred(self.hass, entry)
        except AiTaskSetupError as err:
            reason = err.args[0]
            return _err("invalid_request", str(reason), 400, rid, key=reason.key)
        _audit_admin(self.hass, request, rid, "ai_image_preferred", changes(before, result, _AI_IMAGE_DEFAULT))
        return _ok(result, request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entry = self._entry()
        if entry is None:
            return self._missing(rid)
        before = ai_image_preferred_status(self.hass, entry)
        result = clear_ai_image_preferred(self.hass, entry)
        _audit_admin(self.hass, request, rid, "ai_image_preferred", changes(before, result, _AI_IMAGE_DEFAULT))
        return _ok(result, request_id=rid)


def _wipe_flag(value: Any, default: bool) -> bool:
    """Coerce a wipe-scope flag: honor a real bool, else fall back to default."""
    return value if isinstance(value, bool) else default


@contextmanager
def _wipe_step(what: str, failed: list[str]) -> Iterator[None]:
    """Run one step of a wipe; its failure is logged and added to ``failed``, and the next step still runs."""
    try:
        yield
    except Exception:  # the answer reports it
        _LOGGER.exception("Phoenix MCP: the wipe could not delete %s", what)
        failed.append(what)


class PhoenixAdminWipeView(PhoenixView):
    """DELETE /api/phoenix-mcp/admin/wipe - selectively wipe Phoenix MCP data.

    Body flags (all optional): wipe_core (access keys/audit/versions/settings,
    default True), wipe_providers (Agent Chat provider keys, default True),
    wipe_rules (the guardrails, default False).
    """

    url = "/api/phoenix-mcp/admin/wipe"
    name = "api:phoenix-mcp:admin:wipe"
    requires_auth = True

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body

        if body.get("confirm") != "WIPE":
            return _err(
                "invalid_request", 'confirm must be "WIPE".', 400, rid,
                key="wipeConfirmationRequired",
            )

        hass = self.hass
        data: PhoenixData = hass.data[DOMAIN]

        # Selective scope. A non-boolean value (garbage) falls back to the
        # default, which for a destructive op means the safe direction: the two
        # credential-bearing scopes default on, the guardrails (authored safety policy)
        # defaults off, matching the panel's checkbox defaults.
        wipe_core = _wipe_flag(body.get("wipe_core"), True)
        wipe_providers = _wipe_flag(body.get("wipe_providers"), True)
        wipe_rules = _wipe_flag(body.get("wipe_rules"), False)

        # Each step stands alone, so one that fails leaves the rest of what was asked still done.
        core_failed: list[str] = []
        providers_failed: list[str] = []
        if wipe_core:

            # Settings PATCH validates access key references under this lock and then
            # takes the store lock. Core wipe must use the same order so it cannot
            # remove every access key between validation and settings persistence.
            async with data.settings_update_lock:
                async with data.store.async_lock:
                    if data.approvals_in_progress:
                        return _err(
                            "conflict",
                            "An approval is still executing. Wait for it to finish before wiping core data.",
                            409, rid, key="approvalWipeInProgress",
                        )
                    interrupted = any(
                        entry.get("status") == "pending" and entry.get("execution_started_at")
                        for entry in data.store.get_pending_approvals()
                    )
                    if interrupted:
                        return _err(
                            "conflict",
                            "An approval execution may already have applied. Check its result before wiping core data.",
                            409, rid, key="approvalWipeExecutionUncertain",
                        )
                    data.core_wipe_in_progress = True

                try:
                    # Logger restoration records live outside hass.data[DOMAIN]
                    # so a Phoenix reload cannot strand a timed logger restoration.
                    if data.logger_control is not None:
                        with _wipe_step("logger overrides", core_failed):
                            await data.logger_control.async_restore_all()

                    # Pipeline creation uses this same lock through HA creation
                    # and id persistence. Remove it before resetting settings.
                    with _wipe_step("the Assist pipeline", core_failed):
                        await async_remove_assist_pipeline(hass, data)

                    async with data.store.async_lock:
                        data.rate_limiter.destroy_all()
                        data.rate_limit_notified.clear()
                        data.access_key_counters.clear()
                        data.stale_tools_advised.clear()
                        data.command_routing.clarifications.clear()
                        data.command_routing.chat_history.clear()
                        if data.health is not None and data.health.scan_task is not None:
                            data.health.scan_task.cancel()
                        data.oauth.clear()
                        # The card catalog is a regenerable cache the panel re-harvests; a wipe
                        # still leaves no file behind. Health grants end with the keys.
                        for what, wipe in (
                            ("the decision budget", data.decision_budget.async_wipe),
                            ("routing statistics", data.routing_statistics.async_wipe),
                            ("the audit log", data.audit.async_wipe),
                            ("conversations", data.conversations.async_clear),
                            ("change history", data.versions.async_wipe),
                            ("recovery records", lambda: data.agent_recovery.async_wipe(hass)),
                            ("the card catalog", data.card_catalog.async_clear),
                            ("Health", data.health_store.async_wipe),
                            ("OAuth sign-ins", data.oauth_grants.async_clear),
                            ("the Keep Settings choice", lambda: async_forget_choice(hass)),
                        ):
                            with _wipe_step(what, core_failed):
                                await wipe()

                        for _tid in list(data.expiry_timers):
                            cancel_expiry_timer(data, _tid)

                        # Capture pending approvals BEFORE the wipe clears them, so
                        # their notifications can be dismissed and resolved events
                        # fired after releasing the lock.
                        wiped_approvals = collect_pending_approvals_for_wipe(
                            data.store, REASON_WIPED,
                        )
                        active_slugs = [access_key_name_slug(t.name) for t in data.store.list_access_keys()]
                        settings_before = data.store.get_settings()
                        with _wipe_step(keys := "access keys and settings", core_failed):
                            await data.store.async_wipe()
                        if keys in core_failed:
                            # The keys and their approvals still stand, so nothing is announced as gone.
                            wiped_approvals, active_slugs = [], []
                finally:
                    data.core_wipe_in_progress = False

            for approval in wiped_approvals:
                dismiss_approval_notification(hass, approval.id)
                fire_approval_resolved_event(hass, approval)

            if not data.routes_registered and data.async_register_routes:
                await data.async_register_routes()
                data.routes_registered = True

            # Sensor removal runs after the lock is released. A concurrent access key creation
            # with the same slug as a just-wiped access key could have its sensors removed here.
            # This race is accepted: wipe is a destructive admin operation and should not
            # be run concurrently with access key creation.
            if data.async_on_access_key_archived:
                await asyncio.gather(
                    *[data.async_on_access_key_archived(slug) for slug in active_slugs],
                    return_exceptions=True,
                )
            # Clear unconditionally: if any sensor removal above failed and left stale
            # entries in access_key_id_sensors, they would cause async_write_ha_state() to
            # be called for access key IDs that no longer exist. Since the wipe removes all
            # access keys, there are no valid sensors left regardless.
            if keys not in core_failed:
                data.access_key_id_sensors.clear()

            # Every setting is back at its default. Apply each one that moved the way a
            # settings change would, so what runs matches what Settings shows. This re-syncs the Voice Agent and AI Task (no longer
            # configured), the Assist API after a kill switch, the audit log size and
            # save timer, and the in-context modules.
            settings_after = data.store.get_settings()
            reset = {
                key: value for key, value in settings_after.to_dict().items()
                if getattr(settings_before, key, value) != value
            }
            if reset:
                with _wipe_step("the reset settings", core_failed):
                    await _apply_settings_side_effects(hass, data, reset, settings_after, settings_before.kill_switch)

        if wipe_providers:
            # Provider-only wipe is a supported scope, so it must clear the
            # dependent settings just like deleting the referenced account.
            # Serialize the provider removal and settings cleanup against PATCH
            # validation to prevent a freshly validated dead reference.
            with _wipe_step("provider accounts", providers_failed):
                async with data.settings_update_lock:
                    await async_wipe_agentcli_secrets(hass)
                    async with data.store.async_lock:
                        settings = data.store.get_settings()
                        voice_provider_removed = bool(settings.voice_agent_provider_id)
                        ai_task_provider_removed = bool(settings.ai_task_provider_id)
                        ai_image_provider_removed = bool(settings.ai_image_provider_id)
                        decision_removed = bool(settings.decision_provider_id)
                        provider_patch = provider_reset(settings)
                        if provider_patch:
                            await data.store.async_patch_settings(**provider_patch)

                    if voice_provider_removed:
                        if data.async_sync_voice_agent is not None:
                            data.async_sync_voice_agent()
                        await async_remove_assist_pipeline(hass, data)
                    if (ai_task_provider_removed or ai_image_provider_removed or decision_removed) \
                            and data.async_sync_ai_task is not None:
                        data.async_sync_ai_task()

        rules_unsaved: RulesSaveError | None = None
        if wipe_rules:
            # Also the way back from an unreadable rules file.
            try:
                await data.rules.async_reset()
            except RulesSaveError as err:
                rules_unsaved = err

        # What was wiped is logged even when the rules could not be, which the answer then says.
        if wipe_core or wipe_providers or rules_unsaved is None:
            _audit_admin(hass, request, rid, request.path,
                         action("wipe", core=wipe_core and not core_failed,
                                providers=wipe_providers and not providers_failed,
                                rules=wipe_rules and rules_unsaved is None))
        if core_failed or providers_failed:
            return _err(
                "internal_error",
                "Some of the selected data could not be deleted. Check the Home Assistant log, then wipe again.",
                500, rid, key="wipeIncomplete",
            )
        if rules_unsaved is not None:
            raise rules_unsaved

        return web.Response(status=204, headers={"X-Phoenix-Request-ID": rid})


def _keep_state(choice: KeepChoice | None) -> dict[str, Any]:
    active = choice if choice is not None and choice.active() else None
    return {"active": active is not None, "providers": active.providers if active else None,
            "expires_at": active.expires_at.isoformat() if active else None}


class PhoenixAdminKeepSettingsView(PhoenixView):
    """GET, POST or DELETE /api/phoenix-mcp/admin/keep_settings - the one-time choice to keep settings.

    POST {confirm: "KEEP", providers: bool} makes the next removal within a day keep keys, sign-ins and
    settings, and provider accounts when ``providers`` is true (removal.py); DELETE takes it back.
    """

    url = "/api/phoenix-mcp/admin/keep_settings"
    name = "api:phoenix-mcp:admin:keep_settings"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        return _ok(_keep_state(await async_keep_choice(self.hass)), request_id=request["phoenix_mcp_rid"])

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        if body.get("confirm") != "KEEP":
            return _err("invalid_request", 'confirm must be "KEEP".', 400, rid, key="keepConfirmationRequired")
        providers = body.get("providers")
        if not isinstance(providers, bool):
            return _err("invalid_request", "providers must be true or false.", 400, rid, key="keepProvidersInvalid")
        try:
            choice = await async_choose_keep(self.hass, providers=providers)
        except DurableStorageError:
            return _err("internal_error", "The choice could not be saved, so removal would still delete everything.",
                        500, rid, key="keepNotSaved")
        _audit_admin(self.hass, request, rid, request.path, action("keep_settings", providers=providers))
        return _ok(_keep_state(choice), request_id=rid)

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        await async_forget_choice(self.hass)
        _audit_admin(self.hass, request, rid, request.path, action("keep_settings_cancelled"))
        return _ok(_keep_state(None), request_id=rid)


class PhoenixAdminCardCatalogView(PhoenixView):
    """GET/POST /api/phoenix-mcp/admin/card_catalog - the dashboard card catalog.

    POST is the panel harvester; card_catalog sanitizes the third-party payload and this view
    bounds it. GET reports harvested_at as None when no browser has reported, never "no
    cards".
    """

    url = "/api/phoenix-mcp/admin/card_catalog"
    name = "api:phoenix-mcp:admin:card_catalog"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        catalog = data.card_catalog.catalog
        return _ok({
            "harvested": catalog.harvested,
            **data.card_catalog.as_dict(),
        }, request_id=rid)

    @require_admin
    async def post(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        if not isinstance(body.get("entries"), list):
            return _err(
                "invalid_request", "entries must be a list.", 400, rid,
                key="entriesListRequired",
            )

        resources = await async_lovelace_resources(self.hass)
        catalog = await data.card_catalog.async_replace(
            entries=body.get("entries"),
            resource_count=body.get("resource_count"),
            failed_imports=body.get("failed_imports"),
            resources=resources.items if resources is not None else None,
        )
        _audit_admin(self.hass, request, rid, request.path, action(
            "harvest_cards", cards=len(catalog.entries), failed_imports=len(catalog.failed_imports)))
        return _ok({
            "harvested": catalog.harvested,
            "harvested_at": catalog.harvested_at,
            "cards": len(catalog.entries),
            "available": sum(1 for e in catalog.entries if e.available),
            "failed_imports": len(catalog.failed_imports),
        }, request_id=rid)
