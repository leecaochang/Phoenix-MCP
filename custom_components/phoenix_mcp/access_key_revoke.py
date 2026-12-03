"""Revoking an access key, with everything revocation takes.

The admin delete and the Health checkup's approved security repair both revoke through here, so
neither can skip a step: the archive, the surfaces bound to the key, its queued approvals, sign-ins,
leases, rate state, the bus event and its sensors.
"""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from .access_key_store import access_key_name_slug
from .approvals import (
    REASON_REVOKED, async_cancel_approvals_for_access_key, audit_closed_approvals, dismiss_approval_notification,
    fire_approval_resolved_event,
)
from .data import PhoenixData
from .helpers import cancel_expiry_timer, dismiss_rate_limit_notification
from .mesa import release_access_key_leases
from .oauth_flow import async_end_sign_ins
from .voice_agent import async_remove_assist_pipeline

_LOGGER = logging.getLogger(__name__)


async def async_revoke_access_key(
    hass: HomeAssistant, data: PhoenixData, access_key_id: str, *, revoked_by: str,
) -> str | None:
    """Revoke an access key with everything revocation takes: archive it, clear the surfaces bound
    to it, close its queued approvals, end its sign-ins and leases, fire the bus event and remove its
    sensors. Returns its name, or None when no such key is active. The admin delete and the Health
    checkup's approved repair share it.
    """
    # Settings reference validation uses this lock before the access-key-store
    # lock. Revoke follows the same order and clears dependent references in
    # the archival transaction, so a settings PATCH cannot bind an access key in
    # the gap between validation and persistence.
    async with data.settings_update_lock:
        async with data.store.async_lock:
            access_key = data.store.get_access_key_by_id(access_key_id)
            if access_key is None:
                return None

            access_key_name = access_key.name
            now = utcnow()

            await data.store.async_archive_access_key(access_key_id, revoked=True, revoked_at=now)
            cancel_expiry_timer(data, access_key_id)
            # If this access key was the Assist binding, the voice agent's access key or
            # the AI Task access key, clear it in the same transaction as archival.
            _s = data.store.get_settings()
            _patch: dict[str, Any] = {}
            if _s.assist_bound_access_key_id == access_key_id:
                _patch["assist_bound_access_key_id"] = None
            if _s.voice_agent_access_key_id == access_key_id:
                _patch["voice_agent_access_key_id"] = None
            if _s.ai_task_access_key_id == access_key_id:
                _patch["ai_task_access_key_id"] = None
            if _s.ai_image_access_key_id == access_key_id:
                _patch["ai_image_access_key_id"] = None
            if _s.ai_task_decisions_access_key_id == access_key_id:
                _patch["ai_task_decisions_access_key_id"] = None
                _patch["ai_task_decisions_enabled"] = False
            if _patch:
                await data.store.async_patch_settings(**_patch)
            # A revoked access key's queued approvals must not linger as approvable
            # entries. Live claims are skipped; a stale marker is closed as
            # interrupted so access key cleanup preserves its uncertainty.
            changed_approvals = await async_cancel_approvals_for_access_key(
                data.store, access_key_id, REASON_REVOKED,
                skip_ids=data.approvals_in_progress,
            )
    for approval in changed_approvals:
        dismiss_approval_notification(hass, approval.id)
        fire_approval_resolved_event(hass, approval)
    audit_closed_approvals(data.audit, data.store.get_settings(), changed_approvals)

    # Advisory leases the access key still held. Outside the store lock: they are
    # in-memory and unrelated to stored state.
    release_access_key_leases(data, access_key_id)

    if data.async_sync_voice_agent is not None:
        data.async_sync_voice_agent()

    if "voice_agent_access_key_id" in _patch:
        # The voice agent lost its access key and is unregistered; remove any
        # Phoenix-created Assist pipeline so a broken assistant is not left behind.
        await async_remove_assist_pipeline(hass, data)

    if data.async_sync_ai_task is not None and any(
            key in _patch for key in ("ai_task_access_key_id", "ai_task_decisions_access_key_id",
                                      "ai_image_access_key_id")):
        # A surface lost its access key and is not fully configured; remove its
        # entity from HA (and the picker).
        data.async_sync_ai_task()

    data.rate_limiter.destroy(access_key_id)
    data.rate_limit_notified.pop(access_key_id, None)
    dismiss_rate_limit_notification(hass, access_key_id)
    data.access_key_counters.pop(access_key_id, None)
    data.stale_tools_advised.pop(access_key_id, None)
    await async_end_sign_ins(data, access_key_id)

    hass.bus.async_fire("phoenix_mcp_access_key_revoked", {
        "access_key_id": access_key_id,
        "access_key_name": access_key_name,
        "revoked_by": revoked_by,
        "timestamp": now.isoformat(),
    })

    slug = access_key_name_slug(access_key_name)
    if data.async_on_access_key_archived:
        try:
            await data.async_on_access_key_archived(slug)
        except Exception:
            _LOGGER.warning("Sensor removal failed for access key %s; entity registry may have ghost entries", access_key_id, exc_info=True)
    return access_key_name
