"""Security Checkup repairs: the Health-only tool behind them, and the webhook fix's call.

``fix_security_finding`` exists only for a Health grant, as ``get_health_finding`` does: no other
access key sees or reaches it. Each action changes exactly the object its open finding names, and
only after an administrator approves: revoke a Phoenix access key or OAuth sign-in nobody used for
90 days, delete a Home Assistant long-lived access token nobody used for 90 days, turn MESA on in
Advisory mode, or turn an app's protection mode back on (restarting the app if it runs, since the
Supervisor applies protection when the app starts). Every action checks again when it runs that its
finding still holds, so an approval granted after the key was used, or MESA was turned on, changes
nothing.

A webhook trigger open to the internet is fixed through ``edit_automation`` (health/webhook_fix.py).
"""

from __future__ import annotations

from datetime import timedelta
import json
from typing import Any, cast

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from ..access_key_revoke import async_revoke_access_key
from ..access_key_store import AccessKeyRecord
from ..audit import Outcome
from ..approvals import REASON_OAUTH_SIGN_IN_REMOVED, async_cancel_sign_in_approvals
from ..catalog_text import diff_summary_fields as _summary
from ..const import (
    HEALTH_SECURITY_FIX_CAP, HEALTH_SECURITY_FIX_TOOL, MESA_MODE_ADVISORY, MESA_MODE_OFF,
)
from ..data import PhoenixData
from ..request_authority import write_boundary
from ..tool_common import (
    APPROVAL_REVIEWED_HASH_KEY, _bind_reviewed, _gate, _reviewed_conflict, _tool_error, _tool_success,
)
from ..edition import HEALTH_REPAIRS
from ..edition_types import HealthRepairFailed
from .apps import supervisor_client
from .fixes import SECURITY_ACTIONS
from .theme import missing_themes, reset_call

# A key, sign-in or token unused this long may be removed (security.PHOENIX_IDLE_DAYS and
# security.TOKEN_IDLE_DAYS say the same; the action checks it again when it runs).
IDLE_DAYS = 90
_LONG_LIVED = "long_lived_access_token"


def _idle(last: Any, created: Any, now: Any) -> bool:
    start = last or created
    return start is not None and now - start >= timedelta(days=IDLE_DAYS)


def _bound_surface(data: PhoenixData, access_key_id: str) -> bool:
    """Whether Assist, the voice agent or AI Task uses this key: revoking it would turn them off."""
    settings = data.store.get_settings()
    return access_key_id in {settings.assist_bound_access_key_id, settings.voice_agent_access_key_id,
                             settings.ai_task_access_key_id, settings.ai_task_decisions_access_key_id,
                             settings.ai_image_access_key_id}


def revocable_key(data: PhoenixData, key: AccessKeyRecord, now: Any) -> bool:
    """A key the repair may revoke: valid, idle, and no household surface bound to it."""
    return key.is_valid() and _idle(key.last_used_at, key.created_at, now) and not _bound_surface(data, key.id)


async def _token(hass: HomeAssistant, token_id: str) -> Any:
    token = hass.auth.async_get_refresh_token(token_id)
    return token if token is not None and token.token_type == _LONG_LIVED else None


async def _app(hass: HomeAssistant, slug: str) -> Any:
    """The app's current security settings from the Supervisor, or None when there is no such app."""
    client = supervisor_client(hass)
    if client is None:
        return None
    try:
        return await client.addons.addon_info(slug)
    except Exception:  # gone or unreachable: the repair no longer applies
        return None


async def _current(action: str, target: str, hass: HomeAssistant, data: PhoenixData) -> tuple[Any, str | None]:
    """What the action would change now, or why it no longer applies."""
    now = utcnow()
    if action == "revoke_key":
        key = data.store.get_access_key_by_id(target)
        if key is None or not revocable_key(data, key, now):
            return None, "This access key is gone, was used lately, or is in use by Assist, voice or AI Task."
        return key, None
    if action == "revoke_oauth":
        grant = data.oauth_grants.get(target)
        key = data.store.get_access_key_by_id(grant.access_key_id) if grant is not None else None
        if grant is None or not grant.is_live(key) or not _idle(grant.last_used_at, grant.created_at, now):
            return None, "This sign-in is gone or was used lately."
        return (grant, key), None
    if action == "delete_token":
        token = await _token(hass, target)
        if token is None or not _idle(token.last_used_at, token.created_at, now):
            return None, "This long-lived access token is gone or was used lately."
        return token, None
    if action == "mesa_on":
        if target != "mesa" or data.store.get_settings().mesa_mode != MESA_MODE_OFF:
            return None, "MESA is already on."
        return target, None
    if action == "app_protect":
        app = await _app(hass, target)
        if app is None or app.protected:
            return None, "This app is gone or its protection mode is already on."
        return app, None
    if action == "theme_reset":
        name = (await missing_themes(hass)).get(target)
        if name is None:
            return None, "This default theme exists again, or Home Assistant's own theme is already set."
        return (target, name), None
    if (repair := HEALTH_REPAIRS.get(action)) is not None:
        return await repair.current(target, hass, data)
    return None, "Unknown action."


def _diff(action: str, subject: Any) -> dict[str, Any]:
    """What Review shows: the action, the object, and what follows from it."""
    if (repair := HEALTH_REPAIRS.get(action)) is not None:
        return repair.diff(subject)
    if action == "revoke_key":
        return {"kind": "system_action", **_summary("security_fix.revoke_key", name=subject.name),
                "target": {"type": "access_key", "id": subject.id, "label": subject.name},
                "preview": {"last_used": subject.last_used_at.isoformat() if subject.last_used_at else None}}
    if action == "revoke_oauth":
        grant, key = subject
        return {"kind": "system_action", **_summary("security_fix.revoke_oauth", name=grant.client_name or "?"),
                "target": {"type": "oauth_sign_in", "id": grant.id, "label": grant.client_name or "?"},
                "preview": {"access_key": key.name if key else None, "host": grant.redirect_host,
                            "last_used": grant.last_used_at.isoformat() if grant.last_used_at else None}}
    if action == "delete_token":
        return {"kind": "system_action", **_summary("security_fix.delete_token", name=subject.client_name or "?"),
                "target": {"type": "ha_token", "id": subject.id, "label": subject.client_name or "?"},
                "preview": {"user": subject.user.name,
                            "last_used": subject.last_used_at.isoformat() if subject.last_used_at else None}}
    if action == "theme_reset":
        mode, name = subject
        return {"kind": "system_action", **_summary(f"security_fix.theme_reset.{mode}", name=name),
                "target": {"type": "theme", "id": mode, "label": name},
                "preview": {"mode": mode, "missing_theme": name}}
    if action == "app_protect":
        return {"kind": "system_action", **_summary("security_fix.app_protect", name=subject.name or subject.slug),
                "target": {"type": "app", "id": subject.slug, "label": subject.name or subject.slug},
                "preview": {"protected": True, "restarts": _running(subject)}}
    return {"kind": "system_action", **_summary("security_fix.mesa_on"),
            "target": {"type": "system", "id": "mesa", "label": "MESA"},
            "preview": {"mesa_mode": MESA_MODE_ADVISORY}}


def _running(app: Any) -> bool:
    return str(getattr(app.state, "value", app.state)) in ("started", "startup")


def _arguments(arguments: Any) -> tuple[str, str] | None:
    # The server binds an edition repair to what its Review showed; a caller's value is replaced.
    if not isinstance(arguments, dict) or set(arguments) - {"action", "target", APPROVAL_REVIEWED_HASH_KEY}:
        return None
    action, target = arguments.get("action"), arguments.get("target")
    if action not in SECURITY_ACTIONS or not isinstance(target, str) or not target or len(target) > 128:
        return None
    return action, target


async def run_security_fix(arguments: dict, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
                           request_id: str = "", client_ip: str | None = None) -> tuple[dict, Outcome, str]:
    """Queue one repair for an administrator's approval; refused when it no longer applies."""
    parsed = _arguments(arguments)
    if parsed is None:
        return _tool_error(f"action must be one of {', '.join(SECURITY_ACTIONS)}, with the finding's target."
                           ), "invalid_request", HEALTH_SECURITY_FIX_TOOL
    action, target = parsed
    subject, refusal = await _current(action, target, hass, data)
    if refusal is not None:
        return _tool_error(refusal), "denied", HEALTH_SECURITY_FIX_TOOL
    args: dict[str, Any] = {"action": action, "target": target}
    if (repair := HEALTH_REPAIRS.get(action)) is not None and repair.reviewed is not None:
        args = _bind_reviewed(args, repair.reviewed(subject))
    blocked = await _gate(HEALTH_SECURITY_FIX_CAP, access_key, hass, data, tool_name=HEALTH_SECURITY_FIX_TOOL,
                          args=args, request_id=request_id, client_ip=client_ip,
                          diff=lambda: _diff(action, subject), review=True)
    if blocked is not None:
        return blocked[0], cast(Outcome, blocked[1]), blocked[2]
    # The capability is Confirm for a Health grant and Deny for every other key, so nothing reaches here.
    return _tool_error("This repair needs an administrator's approval."), "denied", HEALTH_SECURITY_FIX_TOOL


@write_boundary
async def execute_security_fix(arguments: dict, access_key: AccessKeyRecord, hass: HomeAssistant,
                               data: PhoenixData) -> tuple[dict, str, str]:
    """Carry out an approved repair, after checking again that it still applies."""
    parsed = _arguments(arguments)
    if parsed is None:
        return _tool_error("Invalid repair."), "invalid_request", HEALTH_SECURITY_FIX_TOOL
    action, target = parsed
    subject, refusal = await _current(action, target, hass, data)
    if refusal is not None:
        return _tool_error(refusal), "denied", HEALTH_SECURITY_FIX_TOOL
    # The agent gets the result back and may run on a cloud model, which read these names as labels:
    # a key, sign-in or token is named here by the target the finding gave it.
    if action == "revoke_key":
        name = await async_revoke_access_key(hass, data, target, revoked_by=access_key.created_by)
        if name is None:
            return _tool_error("This access key is gone."), "denied", HEALTH_SECURITY_FIX_TOOL
        done: dict[str, Any] = {"revoked_access_key": target}
    elif action == "revoke_oauth":
        grant, key = subject
        await data.oauth_grants.async_remove(grant.id)
        await async_cancel_sign_in_approvals(hass, data, key.id, REASON_OAUTH_SIGN_IN_REMOVED, sign_in_id=grant.id)
        done = {"removed_sign_in": target}
    elif action == "delete_token":
        hass.auth.async_remove_refresh_token(subject)
        done = {"deleted_token": target}
    elif action == "theme_reset":
        await hass.services.async_call("frontend", "set_theme", reset_call(target), blocking=True)
        done = {"theme_reset": target}
    elif (repair := HEALTH_REPAIRS.get(action)) is not None:
        if repair.reviewed is not None and (
                stale := _reviewed_conflict(arguments, repair.reviewed(subject), HEALTH_SECURITY_FIX_TOOL)):
            return stale
        try:
            done = await repair.execute(subject, target, access_key, hass, data)
        except HealthRepairFailed as failed:
            return failed.result
    elif action == "app_protect":
        # Local: the Supervisor client library matters only where the Supervisor runs.
        from aiohasupervisor.models import AddonsSecurityOptions
        client = supervisor_client(hass)
        if client is None:
            return _tool_error("This installation has no Supervisor."), "denied", HEALTH_SECURITY_FIX_TOOL
        await client.addons.set_addon_security(subject.slug, AddonsSecurityOptions(protected=True))
        done = {"protected_app": subject.name or subject.slug, "restarted": False}
        if _running(subject):
            # The Supervisor sets an app's powers when it starts, so protection holds only after a restart.
            try:
                await client.addons.restart_addon(subject.slug)
                done["restarted"] = True
            except Exception:  # protection is saved; it applies at the app's next start
                done["restart_failed"] = True
    else:
        async with data.settings_update_lock:
            async with data.store.async_lock:
                if data.store.get_settings().mesa_mode != MESA_MODE_OFF:
                    return _tool_error("MESA is already on."), "denied", HEALTH_SECURITY_FIX_TOOL
                updated = await data.store.async_patch_settings(mesa_mode=MESA_MODE_ADVISORY)
        if data.mesa is not None:
            data.mesa.set_mode(updated.mesa_mode)
        done = {"mesa_mode": MESA_MODE_ADVISORY}
    return _tool_success(json.dumps(done)), "allowed", HEALTH_SECURITY_FIX_TOOL
