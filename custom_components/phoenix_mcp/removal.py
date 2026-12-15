"""Removing Phoenix MCP: what goes with its config entry, and the one-time choice to keep it.

Removal retires every credential and unlinks what used it. For a switch between editions, which Home
Assistant allows only after the entry is gone, an administrator can choose Keep Settings: the next removal
within KEEP_SETTINGS_WINDOW then keeps keys, sign-ins, settings and, when asked, provider accounts. Waiting
approvals and Health access end either way.

The choice is a file of its own. A removal that keeps marks it first, so the next setup knows; if that mark
cannot be saved, everything is retired, since nothing could end what was kept. No code runs between removal
and the next setup, so a setup whose entry was made after the window retires what was kept before it is used.
That is judged by the entry's own creation time, never the clock at a later restart.

The voice and AI Task entities carry the entry's id in their unique ids, and a new entry has another. A
removal that keeps gives them ids without it, under which Home Assistant remembers a removed entity with its
name, area and voice exposure; the next setup takes them back and gives them the new entry's.
"""

from __future__ import annotations

import contextlib
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
import logging
import shutil
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from .access_key_store import AccessKeyStore
from .ai_task import AI_TASK_SUFFIXES, clear_ai_evaluate_preferred, clear_ai_image_preferred, clear_ai_task_preferred
from .approvals import (
    REASON_INTEGRATION_REMOVED, async_cancel_approvals_for_access_key, audit_closed_approvals,
    dismiss_approval_notification, fire_approval_resolved_event,
)
from .audit import AuditLog
from .const import (
    AUDIT_STORAGE_KEY, AUDIT_STORAGE_VERSION, DOMAIN, HEALTH_STORAGE_KEY, KEEP_SETTINGS_STORAGE_KEY,
    KEEP_SETTINGS_STORAGE_VERSION, KEEP_SETTINGS_WINDOW, OAUTH_GRANTS_STORAGE_KEY, OAUTH_GRANTS_STORAGE_VERSION,
)
from .content_hash_key import async_load_content_hash_key, async_remove_content_hash_key
from .data import DurableState
from .durable_storage import DurableStore, ReportingStore
from .health.store import HealthStore
from .helpers import dismiss_rate_limit_notification
from .llm.accounts import async_wipe_agentcli_secrets
from .logger_control import async_remove_logger_overrides
from .routing.routing_tables import TOOL_ROUTING_SETTINGS
from .time_text import parse_datetime
from .voice_agent import VOICE_ENTITY_SUFFIX, async_remove_assist_pipeline

_LOGGER = logging.getLogger(__name__)

# (entity domain, unique id suffix) of each entity whose unique id starts with the config entry's id.
_ENTRY_ENTITIES = (("conversation", VOICE_ENTITY_SUFFIX), *(("ai_task", suffix) for suffix in AI_TASK_SUFFIXES))


# The choice ---------------------------------------------------------------------------------

@dataclass(frozen=True)
class KeepChoice:
    """An administrator's choice to keep settings at the next removal. ``kept`` once a removal has used it."""

    chosen_at: datetime
    providers: bool
    kept: bool = False

    @property
    def expires_at(self) -> datetime:
        return self.chosen_at + KEEP_SETTINGS_WINDOW

    def active(self) -> bool:
        """Whether a removal now would keep settings. A choice from the future, after a clock change, would not."""
        return not self.kept and self.chosen_at <= utcnow() <= self.expires_at


def _store(hass: HomeAssistant) -> DurableStore[dict[str, Any]]:
    return DurableStore(hass, KEEP_SETTINGS_STORAGE_VERSION, KEEP_SETTINGS_STORAGE_KEY, atomic_writes=True)


async def async_keep_choice(hass: HomeAssistant) -> KeepChoice | None:
    """The saved choice, used or not, or None without one. An unreadable file reads as no choice."""
    try:
        raw = await _store(hass).async_load()
    except Exception:  # removal then retires everything, and setup starts with what is there
        _LOGGER.exception("Phoenix MCP: could not read the Keep Settings choice")
        return None
    if not isinstance(raw, dict):
        return None
    chosen_at = parse_datetime(raw["chosen_at"]) if isinstance(raw.get("chosen_at"), str) else None
    if chosen_at is None or chosen_at.tzinfo is None:
        return None
    return KeepChoice(chosen_at, raw.get("providers") is True, raw.get("kept") is True)


async def _async_save(hass: HomeAssistant, choice: KeepChoice) -> None:
    await _store(hass).async_save({"chosen_at": choice.chosen_at.isoformat(), "providers": choice.providers,
                                   "kept": choice.kept})


async def async_choose_keep(hass: HomeAssistant, *, providers: bool) -> KeepChoice:
    """Choose to keep settings at the next removal, from now. Raises DurableStorageError when it is not saved."""
    choice = KeepChoice(utcnow(), providers)
    await _async_save(hass, choice)
    return choice


async def async_forget_choice(hass: HomeAssistant) -> None:
    """Drop the choice, so the next removal retires everything."""
    await _store(hass).async_remove()


# Removal and the setup after it ---------------------------------------------------------------

@contextlib.contextmanager
def _step(what: str) -> Iterator[None]:
    """Run one step of a removal; its failure is logged and never stops the next step."""
    try:
        yield
    except Exception:  # removal retires credentials regardless
        _LOGGER.exception("Phoenix MCP: could not %s during removal", what)


async def async_remove(hass: HomeAssistant, entry: ConfigEntry, state: DurableState | None) -> None:
    """Retire everything, or keep it when an administrator chose to within the last day. Never raises.

    ``state`` is this process's storage, or None for an entry that never set up in it."""
    choice = await async_keep_choice(hass)
    if choice is not None and choice.active():
        try:
            await _async_save(hass, KeepChoice(choice.chosen_at, choice.providers, kept=True))
        except Exception:  # nothing could end what it kept, so it keeps nothing
            _LOGGER.exception("Phoenix MCP: could not save that settings are kept, so they are removed")
        else:
            await _async_keep(hass, entry, state, providers=choice.providers)
            return
    await _async_retire(hass, entry, state)
    with _step("forget the Keep Settings choice"):
        await async_forget_choice(hass)


async def async_finish_removal(hass: HomeAssistant, entry: ConfigEntry, state: DurableState) -> None:
    """Finish a removal that kept settings, before this setup uses them: take its entities back, and retire
    everything when the entry was made after the choice ended.

    Raises when the used choice cannot be deleted before that: a later setup would retire keys made since."""
    choice = await async_keep_choice(hass)
    if choice is None or choice.active():
        return
    if choice.kept:
        with _step("take back the voice and AI Task entities"):
            _take_back_entities(hass, entry)
        if entry.created_at > choice.expires_at:
            _LOGGER.warning("Phoenix MCP was added more than a day after Keep Settings was chosen, so the access "
                            "keys, sign-ins and settings it kept are removed")
            await async_forget_choice(hass)
            await _async_retire(hass, entry, state)
            await async_load_content_hash_key(hass)
            return
    with _step("forget the Keep Settings choice"):
        await async_forget_choice(hass)


def _entry_free_id(suffix: str) -> str:
    return f"kept_{suffix}"


def _set_entities_aside(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Give each entity named by the entry's id one without it, before Home Assistant removes the entity."""
    registry = er.async_get(hass)
    for domain, suffix in _ENTRY_ENTITIES:
        if (entity_id := registry.async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{suffix}")) is not None:
            registry.async_update_entity(entity_id, new_unique_id=_entry_free_id(suffix))


def _take_back_entities(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Restore each entity set aside, under this entry's id. One this entry already has stays as it is."""
    registry = er.async_get(hass)
    for domain, suffix in _ENTRY_ENTITIES:
        kept, own = _entry_free_id(suffix), f"{entry.entry_id}_{suffix}"
        if registry.async_get_entity_id(domain, DOMAIN, own) is not None:
            continue
        if registry.async_get_entity_id(domain, DOMAIN, kept) is None \
                and (domain, DOMAIN, kept) not in registry.deleted_entities:
            continue
        entity = registry.async_get_or_create(domain, DOMAIN, kept, config_entry=entry)
        registry.async_update_entity(entity.entity_id, new_unique_id=own)


@dataclass
class _PipelineOwner:
    """The part of PhoenixData pipeline removal needs, after unload discarded it."""

    store: AccessKeyStore


def provider_reset(settings: Any) -> dict[str, Any]:
    """The settings to change once every provider account is gone: each one that names an account."""
    patch: dict[str, Any] = {}
    if settings.voice_agent_provider_id:
        patch.update(voice_agent_provider_id=None, voice_agent_model=None)
    if settings.ai_task_provider_id:
        patch.update(ai_task_provider_id=None, ai_task_model=None)
    if settings.ai_image_provider_id:
        patch.update(ai_image_provider_id=None, ai_image_model=None)
    if settings.decision_provider_id:
        patch.update(decision_provider_id=None, decision_shadow_enabled=False, ai_task_decisions_enabled=False,
                     **{key: "off" for key in TOOL_ROUTING_SETTINGS.values()})
        for key in ("voice_agent_routing_mode", "agentcli_routing_mode"):
            if getattr(settings, key) == "hybrid":
                # As a settings change does, a routing mode turned off ends Chat shadow.
                patch.update({key: "off", "agentcli_routing_shadow_enabled": False})
    if settings.decision_provider_default_id:
        patch["decision_provider_default_id"] = None
    return patch


async def _async_clear_caches(hass: HomeAssistant) -> None:
    """End what must not outlive the entry either way: timed logger levels and the downloaded location data."""
    with _step("end timed logger overrides"):
        await async_remove_logger_overrides(hass)
    with _step("remove the cache folder"):
        # It holds only downloaded location data; a new setup downloads it again.
        await hass.async_add_executor_job(shutil.rmtree, hass.config.cache_path(DOMAIN), True)


async def _async_open_keys(hass: HomeAssistant, state: DurableState | None) -> AccessKeyStore | None:
    store: AccessKeyStore | None = state.store if state is not None else None
    with _step("read the access keys"):
        store = store or await AccessKeyStore.async_create(hass)
    return store


async def _async_cancel_approvals(store: AccessKeyStore) -> list:
    """Cancel every unclaimed approval, whoever queued it: a key, a Health grant or recovery. Caller holds the lock."""
    changed: list = []
    for queued_by in dict.fromkeys(row.get("access_key_id") for row in store.get_pending_approvals()):
        if isinstance(queued_by, str):
            with _step("cancel an approval"):
                changed.extend(await async_cancel_approvals_for_access_key(
                    store, queued_by, reason=REASON_INTEGRATION_REMOVED))
    return changed


async def _async_announce(hass: HomeAssistant, state: DurableState | None, store: AccessKeyStore, changed: list,
                          key_ids: list[str]) -> None:
    """Clear the notifications of cancelled approvals and of these keys, and log the closures."""
    for record in changed:
        dismiss_approval_notification(hass, record.id)
        fire_approval_resolved_event(hass, record)
    for access_key_id in key_ids:
        dismiss_rate_limit_notification(hass, access_key_id)
    if changed:
        # Removal keeps the audit log, so the closures are written to it and saved now.
        with _step("save the audit log"):
            audit = state.audit if state is not None else AuditLog(
                store=ReportingStore(hass, AUDIT_STORAGE_VERSION, AUDIT_STORAGE_KEY, private=True),
                maxlen=store.get_settings().audit_log_maxlen)
            if state is None:
                await audit.async_load()
            audit_closed_approvals(audit, store.get_settings(), changed)
            await audit.async_save()


async def _async_keep(hass: HomeAssistant, entry: ConfigEntry, state: DurableState | None, *, providers: bool) -> None:
    """End approvals and Health access, set the entities aside, and erase the provider accounts unless kept."""
    if not providers:
        # Credentials in a file of their own go first, as when everything is retired.
        with _step("remove the provider accounts"):
            await async_wipe_agentcli_secrets(hass)
    await _async_clear_caches(hass)
    with _step("set the voice and AI Task entities aside"):
        _set_entities_aside(hass, entry)
    with _step("end Health access"):
        health = state.health if state is not None else HealthStore(
            DurableStore(hass, 1, HEALTH_STORAGE_KEY, private=True, atomic_writes=True))
        if state is None:
            await health.async_load()
        await health.async_end_grants()
    if (store := await _async_open_keys(hass, state)) is None:
        return
    if not providers:
        if store.get_settings().voice_agent_provider_id:
            with _step("remove the Assist pipeline"):
                await async_remove_assist_pipeline(hass, _PipelineOwner(store))
        if patch := provider_reset(store.get_settings()):
            with _step("reset the settings that name an account"):
                async with store.async_lock:
                    await store.async_patch_settings(**patch)
    key_ids = [key.id for key in (*store.list_access_keys(), *store.list_internal_keys())]
    async with store.async_lock:
        changed = await _async_cancel_approvals(store)
        for grant in store.list_internal_keys():
            store.pop_internal_key(grant.id)
    await _async_announce(hass, state, store, changed, key_ids)


async def _async_retire(hass: HomeAssistant, entry: ConfigEntry, state: DurableState | None) -> None:
    """Delete every credential and unlink what used it, keeping configuration and recovery evidence.

    Home Assistant asks once and forgets the entry whatever happens here, so every step stands alone: one
    that fails is logged and the rest still run. Credentials kept in files of their own go first."""
    with _step("remove the provider accounts"):
        await async_wipe_agentcli_secrets(hass)
    with _step("remove the OAuth sign-in file"):
        # Every key is retired below, so no sign-in can be used; the file goes with them.
        if state is not None:
            await state.oauth_grants.async_clear()
        else:
            await DurableStore(hass, OAUTH_GRANTS_STORAGE_VERSION, OAUTH_GRANTS_STORAGE_KEY,
                               private=True).async_remove()
    with _step("remove the content hash key"):
        await async_remove_content_hash_key(hass)
    await _async_clear_caches(hass)
    with _step("clear an AI Task default"):
        # HA removes the registry entries after this returns and leaves its preferences
        # alone, so this is the last point at which Phoenix's entity can be recognized.
        clear_ai_task_preferred(hass, entry)
        clear_ai_evaluate_preferred(hass, entry)
        clear_ai_image_preferred(hass, entry)
    if state is None:
        with _step("clear Health grants"):
            # Grants, findings and learned sign-in places an earlier process saved.
            await DurableStore(hass, 1, HEALTH_STORAGE_KEY).async_remove()
    if (store := await _async_open_keys(hass, state)) is None:
        return  # a main store this version cannot read is left for the one that can
    with _step("remove the Assist pipeline"):
        await async_remove_assist_pipeline(hass, _PipelineOwner(store))
    # Each step below covers an entry that never set up in this process too.
    retired = [key.id for key in (*store.list_access_keys(), *store.list_internal_keys())]
    async with store.async_lock:
        changed = await _async_cancel_approvals(store)
        for access_key in store.list_access_keys():
            with _step("retire an access key"):
                await store.async_archive_access_key(access_key.id, revoked=True)
        with _step("reset the settings that name a key or an account"):
            await store.async_patch_settings(assist_bound_access_key_id=None,
                voice_agent_enabled=False, voice_agent_access_key_id=None,
                voice_agent_provider_id=None, voice_agent_model=None, ai_task_enabled=False, ai_task_access_key_id=None,
                ai_task_provider_id=None, ai_task_model=None, ai_task_decisions_enabled=False,
                ai_task_decisions_access_key_id=None, ai_image_enabled=False, ai_image_access_key_id=None,
                ai_image_provider_id=None, ai_image_model=None, decision_provider_id=None,
                decision_provider_default_id=None)
    await _async_announce(hass, state, store, changed, retired)
    if state is not None:
        with _step("clear Health grants"):
            for grant in store.list_internal_keys():
                store.pop_internal_key(grant.id)
            await state.health.async_wipe()
