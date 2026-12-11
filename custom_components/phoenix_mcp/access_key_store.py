"""Access key, archive, global-settings and pending-approval storage for Phoenix MCP.

Access keys are stored only as SHA-256 hashes and compared in constant time.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import logging
import secrets
import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, TypeGuard, cast

from homeassistant.core import CoreState, HomeAssistant
from homeassistant.helpers.json import json_bytes, json_fragment
from homeassistant.helpers.storage import Store
from homeassistant.util.json import json_loads_object
from homeassistant.util.dt import utcnow

from .access_key_schema import normalize_access_key_root
from .debug_capture import async_forget_debug_capture_owner
from .durable_storage import DurableStorageError, DurableStore
from .const import (
    AUDIT_FLUSH_INTERVALS, AUDIT_LOG_MAXLENS, CONVERSATION_LOG_DEFAULTS, CONVERSATION_LOG_LIMITS,
    CONVERSATION_STYLES, CONVERSATION_STYLE_DIRECT, DETAIL_LEVELS, DETAIL_LEVEL_BALANCED,
    DETAIL_LEVEL_CONCISE, CAP_ALLOW, CAP_CONFIRM, CAP_DENY, CAP_MODES, CAPABILITY_NAMES,
    CAP_GRANT_TRANSITIONS, DEFAULT_PRESET_NAME,
    DEFAULT_CONFIRM_INLINE_WAIT_SECONDS, ACCESS_KEY_MUTABLE_FIELDS, DEFAULT_RATE_LIMIT_BURST,
    DEFAULT_RATE_LIMIT_REQUESTS, ACCESS_KEY_NOTES_MAX_LENGTH, MAX_CONFIRM_INLINE_WAIT_SECONDS,
    MIN_CONFIRM_INLINE_WAIT_SECONDS, MAX_PRESETS_PER_ACCESS_KEY,
    PERSONA_CUSTOM, PERSONA_HOME_COMPANION, PERSONA_NAMES, STORAGE_KEY, STORAGE_VERSION,
    ACCESS_KEY_HEX_LENGTH, ACCESS_KEY_PREFIX,
)
from .edition import (
    ALL_CAPABILITY_NAMES, ALL_CONFIRM_AVAILABLE_CAPS, ALL_CONFIRM_ONLY_CAPS, EDITION, EDITION_CAPABILITY_NAMES,
)
from .health.scope import EMPTY_SCOPE, HealthScope
from .personas import PERSONA_DEFINITIONS, detect_persona, persona_edition_caps
from .provider_constants import (
    AGENT_CHAT_MAX_ITERATIONS, AGENT_CHAT_MAX_ITERATIONS_MAX, AGENT_CHAT_MAX_ITERATIONS_MIN,
    AGENT_CHAT_MEMORY_CHARS_DEFAULT, PROVIDER_CATALOG_REFRESH_HOURS_DEFAULT,
    PROVIDER_CATALOG_REFRESH_HOURS_MAX, PROVIDER_CATALOG_REFRESH_HOURS_MIN, AGENT_CHAT_MEMORY_CHARS_MAX,
    AGENT_CHAT_MEMORY_CHARS_MIN,
)
from .routing.routing_tables import (
    COMMAND_ROUTING_MODES, COMMAND_ROUTING_LANGUAGES, COMMAND_ROUTING_DEFAULT_LANGUAGES,
    CHAT_COMMAND_ROUTING_MODES, TOOL_ROUTING_MODES, COMMAND_ROUTING_TIMEOUT_DEFAULT_MS,
    DECISION_TIMEOUT_DEFAULT_MS, DECISION_TIMEOUT_MIN_MS, DECISION_TIMEOUT_MAX_MS,
    DECISION_REQUEST_BUDGET_MAX, COMMAND_ROUTING_TIMEOUT_MIN_MS, COMMAND_ROUTING_TIMEOUT_MAX_MS,
)
from .const import APPROVAL_REASON_FORMAT_INCOMPATIBLE
from .time_text import parse_datetime

_LOGGER = logging.getLogger(__name__)

VALID_NODE_STATES = frozenset({"GREY", "YELLOW", "GREEN", "RED"})
# Passed as a node's hint to keep the one it has: painting a node changes its
# state and must not delete a hint set elsewhere.
KEEP_HINT: Any = object()


def _require_dt(value: str | None, field: str) -> datetime:
    """Parse a required stored datetime, raising ValueError so the load skips the record."""
    parsed = _parse_dt(value)
    if parsed is None:
        raise ValueError(f"unparseable {field}: {value!r}")
    return parsed


def _parse_dt(value: str | None) -> datetime | None:
    if value is None:
        return None
    parsed = parse_datetime(value)
    if parsed is not None and parsed.tzinfo is None:
        # Phoenix MCP always writes UTC-aware values; a naive one means hand-edited
        # or legacy storage. Assume UTC so expiry comparisons never mix naive and
        # aware datetimes (that TypeError would abort integration setup).
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _clamp_inline_wait(value: Any) -> int:
    """Coerce confirm_inline_wait_seconds to 0 (off) or an int in [MIN, MAX].

    A non-numeric or non-positive value means off; a positive one is clamped.
    """
    try:
        seconds = int(value)
    except (TypeError, ValueError):
        return 0
    if seconds <= 0:
        return 0
    return max(MIN_CONFIRM_INLINE_WAIT_SECONDS, min(seconds, MAX_CONFIRM_INLINE_WAIT_SECONDS))


def _adopt_edition_persona_caps(records: Iterable[AccessKeyRecord]) -> bool:
    """Give each key and preset still on a named persona the edition capabilities that persona grants; True if any changed.

    Only one whose core capabilities still match its persona and whose edition capabilities are
    all Deny: coming from the Marketplace edition, or on a persona the edition has extended
    since. Custom, Home Companion and edition capabilities set by hand stay as they are, and one
    marked ``edition_caps_declined`` reads Custom, since it lacks what the persona grants. A
    changed key's tool list changes, so its connected clients are told.
    """
    changed = False
    for record in records:
        if (granted := _edition_caps_to_adopt(record.persona, record.caps_dict())) is not None:
            if record.edition_caps_declined:
                record.persona = PERSONA_CUSTOM
            else:
                for cap, mode in granted.items():
                    record.set_cap_mode(cap, mode)
                record.settings_version += 1
            changed = True
        for preset in record.presets:
            if (granted := _edition_caps_to_adopt(preset.persona, preset.caps)) is not None:
                if preset.edition_caps_declined:
                    preset.persona = PERSONA_CUSTOM
                else:
                    preset.caps.update(granted)
                changed = True
    return changed


def _edition_caps_to_adopt(persona: str, caps: Mapping[str, str]) -> dict[str, str] | None:
    """The edition capabilities a persona grants to settings that match it and hold none, else None."""
    core = PERSONA_DEFINITIONS.get(persona) if persona != PERSONA_HOME_COMPANION else None
    if core is None or not EDITION.persona_caps.get(persona):
        return None
    if (any(caps.get(cap) != mode for cap, mode in core.items())
            or any(caps.get(cap, CAP_DENY) != CAP_DENY for cap in EDITION_CAPABILITY_NAMES)):
        return None
    return persona_edition_caps(persona)


def _declines_edition_caps(data: dict, caps: dict) -> bool:
    """Whether stored settings were Custom under another edition, whose capabilities this build drops.

    Dropping them can make the rest match a persona, so the label alone must not hand them back.
    """
    return _load_bool(data.get("edition_caps_declined")) or (
        data.get("persona", PERSONA_CUSTOM) == PERSONA_CUSTOM
        and any(isinstance(name, str) and name.startswith("cap_") and name not in ALL_CAPABILITY_NAMES for name in caps))


def _holds_unknown_capability(value: Any, _depth: int = 0) -> bool:
    """Whether a stored record, its presets included, names a capability this build does not know.

    Such a capability is never read, but it stays in the file until the next save: an edition
    switched back before that save would find the grant as it was. Loading saves at once instead.
    """
    if _depth > 8:
        return False
    if isinstance(value, dict):
        return any(
            (isinstance(key, str) and key.startswith("cap_") and key not in ALL_CAPABILITY_NAMES)
            or _holds_unknown_capability(item, _depth + 1)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_holds_unknown_capability(item, _depth + 1) for item in value)
    return False


def _load_rate(value: Any, default: int) -> int:
    """Coerce a stored rate-limit field to an int in [0, 100000].

    Out-of-range values fall back to the default, since clamping a negative to 0 disables
    limiting.
    """
    if isinstance(value, bool):
        return default
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    if 0 <= parsed <= 100_000:
        return parsed
    return default


def _load_bool(value: object) -> bool:
    """Load a stored access-widening flag fail-closed: only real True is True."""
    return value is True


def _load_generation(value: object) -> int:
    """Load a stored OAuth generation; anything but a non-negative int reads as 0.

    A sign-in issued under another generation is dead, so a corrupt value can only end
    sign-ins, never revive one.
    """
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return value
    return 0


@dataclass
class PermissionNode:
    """Permission state for one node in the hierarchy (domain, device, or entity).

    state is one of GREY (inherit), YELLOW (read), GREEN (write), RED (deny).
    hint is an optional human-readable label used in the context endpoint.
    """

    state: str = "GREY"
    hint: str | None = None

    def to_dict(self) -> dict:
        return {"state": self.state, "hint": self.hint}

    @classmethod
    def from_dict(cls, data: dict) -> PermissionNode:
        state = data.get("state", "GREY")
        if state not in VALID_NODE_STATES:
            raise ValueError(f"Invalid permission node state: {state!r}")
        return cls(state=state, hint=data.get("hint"))


def _grants_no_more(node: PermissionNode | None, than: PermissionNode | None) -> bool:
    """Whether a node is sure to grant no more than another; no node inherits, like GREY.

    What GREY inherits is unknown here, so of the rest only RED is below it for certain.
    """
    if node is None:
        return False
    other = than.state if than is not None else "GREY"
    return node.state in ("RED", other) or other == "GREEN"


@dataclass
class PermissionTree:
    """Three-level permission hierarchy: domains, devices, and entities.

    Each level is a dict keyed by the relevant ID. Nodes with state GREY are
    omitted from storage, their absence implying inheritance, unless they keep
    a hint: a hint describes the item for agents whatever its state.
    """

    domains: dict[str, PermissionNode] = field(default_factory=dict)
    devices: dict[str, PermissionNode] = field(default_factory=dict)
    entities: dict[str, PermissionNode] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "domains": {k: v.to_dict() for k, v in self.domains.items()},
            "devices": {k: v.to_dict() for k, v in self.devices.items()},
            "entities": {k: v.to_dict() for k, v in self.entities.items()},
        }

    @classmethod
    def from_dict(cls, data: dict) -> PermissionTree:
        return cls(
            domains={k: PermissionNode.from_dict(v) for k, v in data.get("domains", {}).items()},
            devices={k: PermissionNode.from_dict(v) for k, v in data.get("devices", {}).items()},
            entities={k: PermissionNode.from_dict(v) for k, v in data.get("entities", {}).items()},
        )


def _stored_cap_mode(cap_name: str, value: Any) -> str:
    """Return a stored capability mode, read leniently.

    An unknown value is deny. Confirm on a capability that no longer offers it reads as allow,
    and allow on a confirm-only capability reads as confirm.
    """
    if value not in CAP_MODES:
        return CAP_DENY
    if value == CAP_ALLOW and cap_name in ALL_CONFIRM_ONLY_CAPS:
        return CAP_CONFIRM
    if value == CAP_CONFIRM and cap_name not in ALL_CONFIRM_AVAILABLE_CAPS:
        return CAP_ALLOW
    return value


@dataclass
class AccessKeyPreset:
    """A named snapshot of an access key's full settings (the workspace model).

    Holds caps, persona, permission tree, rate limits, pass_through, use_assist_exposure,
    announce_all_tools and confirm_inline_wait_seconds. Applying a preset re-derives ordinary
    personas from the caps.
    """

    id: str
    name: str
    created_at: datetime
    caps: dict[str, str]
    persona: str
    permissions: PermissionTree
    pass_through: bool
    use_assist_exposure: bool
    announce_all_tools: bool
    confirm_inline_wait_seconds: int
    rate_limit_requests: int
    rate_limit_burst: int
    # As on the key it was taken from.
    edition_caps_declined: bool = False

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "caps": dict(self.caps),
            "persona": self.persona,
            "permissions": self.permissions.to_dict(),
            "pass_through": self.pass_through,
            "use_assist_exposure": self.use_assist_exposure,
            "announce_all_tools": self.announce_all_tools,
            "confirm_inline_wait_seconds": self.confirm_inline_wait_seconds,
            "rate_limit_requests": self.rate_limit_requests,
            "rate_limit_burst": self.rate_limit_burst,
        }

    def to_storage_dict(self) -> dict:
        """The preset as stored: to_dict() plus bookkeeping the admin API never shows."""
        return {**self.to_dict(), **({"edition_caps_declined": True} if self.edition_caps_declined else {})}

    @classmethod
    def from_dict(cls, data: dict) -> AccessKeyPreset:
        caps: dict[str, str] = {}
        raw_caps = data.get("caps") or {}
        # A capability of another edition is dropped, so it starts at Deny if that edition returns.
        for cap_name in ALL_CAPABILITY_NAMES:
            caps[cap_name] = _stored_cap_mode(cap_name, raw_caps.get(cap_name))
        persona = data.get("persona", PERSONA_CUSTOM)
        if persona not in PERSONA_NAMES:
            persona = PERSONA_CUSTOM
        return cls(
            id=data["id"],
            name=data["name"],
            created_at=_parse_dt(data.get("created_at")) or utcnow(),
            caps=caps,
            persona=persona,
            permissions=PermissionTree.from_dict(data.get("permissions", {})),
            pass_through=_load_bool(data.get("pass_through")),
            use_assist_exposure=_load_bool(data.get("use_assist_exposure")),
            announce_all_tools=_load_bool(data.get("announce_all_tools")),
            confirm_inline_wait_seconds=_clamp_inline_wait(data.get("confirm_inline_wait_seconds", DEFAULT_CONFIRM_INLINE_WAIT_SECONDS)),
            rate_limit_requests=_load_rate(data.get("rate_limit_requests", DEFAULT_RATE_LIMIT_REQUESTS), DEFAULT_RATE_LIMIT_REQUESTS),
            rate_limit_burst=_load_rate(data.get("rate_limit_burst", DEFAULT_RATE_LIMIT_BURST), DEFAULT_RATE_LIMIT_BURST),
            edition_caps_declined=_declines_edition_caps(data, raw_caps),
        )


def snapshot_preset(access_key: AccessKeyRecord, name: str, preset_id: str | None = None) -> AccessKeyPreset:
    """Build a preset from an access key's CURRENT live settings (deep-copied tree)."""
    return AccessKeyPreset(
        id=preset_id or str(uuid.uuid4()),
        name=name,
        created_at=utcnow(),
        caps=access_key.caps_dict(),
        persona=access_key.persona,
        permissions=PermissionTree.from_dict(access_key.permissions.to_dict()),
        pass_through=access_key.pass_through,
        use_assist_exposure=access_key.use_assist_exposure,
        announce_all_tools=access_key.announce_all_tools,
        confirm_inline_wait_seconds=access_key.confirm_inline_wait_seconds,
        rate_limit_requests=access_key.rate_limit_requests,
        rate_limit_burst=access_key.rate_limit_burst,
        edition_caps_declined=access_key.edition_caps_declined,
    )


@dataclass
class AccessKeyRecord:
    """Active Phoenix MCP access key with its configuration and permission tree.

    Capability flags are tri-state strings ("deny" / "allow" / "confirm").
    "confirm" routes the request through the admin-approval gate; only caps
    in edition.ALL_CONFIRM_AVAILABLE_CAPS may be set to "confirm".
    """

    id: str
    name: str
    access_key_hash: str
    created_at: datetime
    created_by: str
    expires_at: datetime | None = None
    revoked: bool = False
    last_used_at: datetime | None = None
    updated_at: datetime | None = None
    pass_through: bool = False
    use_assist_exposure: bool = False
    # When False (default), the MCP tools/list is gated to the tools this access key
    # can actually use (its caps and write scope). True announces the full tool
    # surface (diagnostic / opt-out). Not a capability: a presentation toggle.
    announce_all_tools: bool = False
    # Seconds a confirm-gated call holds its response open for an admin decision
    # before falling back to the immediate pending_approval reply. 0 is off (the
    # unattended-agent mode); a positive value is clamped to
    # [MIN, MAX]_CONFIRM_INLINE_WAIT_SECONDS. The product default is OFF:
    # async_create_access_key and from_dict both use DEFAULT_CONFIRM_INLINE_WAIT_SECONDS,
    # and a directly constructed record also defaults to 0.
    confirm_inline_wait_seconds: int = 0
    rate_limit_requests: int = DEFAULT_RATE_LIMIT_REQUESTS
    rate_limit_burst: int = DEFAULT_RATE_LIMIT_BURST
    cap_automation_write: str = CAP_DENY
    cap_script_write: str = CAP_DENY
    # Authoring blueprints is separable from authoring automations: one blueprint
    # edit reloads every automation using it. The capability defaults to deny.
    cap_blueprint_write: str = CAP_DENY
    cap_config_read: str = CAP_DENY
    cap_template_render: str = CAP_DENY
    cap_restart: str = CAP_DENY
    cap_physical_control: str = CAP_DENY
    cap_service_response: str = CAP_DENY
    cap_broadcast: str = CAP_DENY
    cap_notify: str = CAP_DENY
    cap_log_read: str = CAP_DENY
    # Process-wide logger changes are deliberately separate from diagnostics.
    cap_log_control: str = CAP_DENY
    cap_search: str = CAP_DENY
    # Camera images are privacy-sensitive and require an explicit grant even
    # for pass-through access keys. Stored records default to deny via CAPABILITY_NAMES.
    cap_camera_read: str = CAP_DENY
    cap_registry_read: str = CAP_DENY
    cap_traces: str = CAP_DENY
    cap_diagnostics: str = CAP_DENY
    cap_scene_write: str = CAP_DENY
    cap_helper_write: str = CAP_DENY
    cap_calendar_write: str = CAP_DENY
    cap_integration_write: str = CAP_DENY
    # Reconfigure flows may replace credentials and network endpoints, so they
    # remain isolated from safe config-entry metadata lifecycle controls.
    cap_integration_reconfigure: str = CAP_DENY
    cap_lovelace_write: str = CAP_DENY
    cap_registry_write: str = CAP_DENY
    cap_radio_write: str = CAP_DENY
    cap_energy_write: str = CAP_DENY
    cap_statistics_write: str = CAP_DENY
    cap_dashboard_resources: str = CAP_DENY
    cap_backup: str = CAP_DENY
    cap_filesystem: str = CAP_DENY
    cap_yaml_edit: str = CAP_DENY
    # ESPHome device YAML under config/esphome, in its own jail. Deliberately
    # DISJOINT from cap_filesystem (whose allowed dirs are www/themes/
    # custom_templates): device YAML embeds C++ lambdas and, in practice, inline
    # credentials, so it must not become reachable by widening a filesystem grant.
    cap_esphome_yaml: str = CAP_DENY
    cap_esphome_flash: str = CAP_DENY
    # The active edition's capabilities (edition.EDITION_CAPABILITY_NAMES), stored flat beside the
    # core ones; read and written only through cap_mode and set_cap_mode.
    edition_caps: dict[str, str] = field(default_factory=dict)
    persona: str = PERSONA_CUSTOM
    # Storage only: the key was Custom under another edition, so a persona label its remaining
    # capabilities come to match never brings that edition's grants. Choosing a persona clears it.
    edition_caps_declined: bool = False
    # Administrator notes: advisory prose for the agents using this access key.
    # Key-level like the name, so presets never carry or replace them.
    notes: str | None = None
    # OAuth sign-in: key-level like notes, so presets never carry it. A sign-in is
    # valid only while its key's oauth_generation equals the one it was issued
    # under; rotation and switching OAuth off advance it (storage only).
    oauth_enabled: bool = False
    oauth_generation: int = 0
    permissions: PermissionTree = field(default_factory=PermissionTree)
    # Settings presets (the workspace model): active_preset_id is sticky.
    # Manual edits never clear it; they are the active preset's unsaved state,
    # absorbed back into it when the admin switches presets.
    presets: list[AccessKeyPreset] = field(default_factory=list)
    active_preset_id: str | None = None
    # Staleness tracking for the in-band "tool list changed" advisory (storage
    # only, not in to_dict): settings_version bumps on any settings/caps/
    # permissions change; tools_list_version echoes it at the access key's last
    # tools/list call. Stale iff settings_version > tools_list_version.
    settings_version: int = 1
    # Runtime proof of consecutive capability-only grants. Never restored from disk.
    capability_grant_base: int | None = None
    capability_grant_version: int | None = None
    tools_list_version: int = 1
    # The tool-catalog fingerprint this access key last saw at tools/list: the second
    # staleness axis. settings_version catches the OPERATOR changing the access key;
    # this catches the CODE changing (a deploy) under a client that already
    # fetched its schemas. Empty means never recorded and is deliberately NOT
    # treated as stale: access_key_store cannot import tool_catalog to learn the current
    # fingerprint (the dependency runs the other way), and guessing a baseline
    # would advise every such access key once for nothing. The first tools/list
    # records it.
    tools_catalog_fingerprint: str = ""
    # Notes staleness for external clients (storage only, not in to_dict):
    # notes_version advances on every notes change; notes_delivered_version echoes
    # it when instructions or the one-time change notice deliver the notes.
    notes_version: int = 0
    notes_delivered_version: int = 0

    def cap_mode(self, cap_name: str) -> str:
        """Return the stored mode of a core or edition capability; Deny for one this build lacks."""
        if cap_name in EDITION_CAPABILITY_NAMES:
            return self.edition_caps.get(cap_name, CAP_DENY)
        return cast(str, getattr(self, cap_name, CAP_DENY)) if cap_name in CAPABILITY_NAMES else CAP_DENY

    def set_cap_mode(self, cap_name: str, mode: str) -> None:
        """Store the mode of a core or edition capability; refuses a name this build lacks."""
        if cap_name in EDITION_CAPABILITY_NAMES:
            self.edition_caps[cap_name] = mode
        elif cap_name in CAPABILITY_NAMES:
            setattr(self, cap_name, mode)
        else:
            raise ValueError(f"Unknown capability: {cap_name!r}")

    def caps_dict(self) -> dict[str, str]:
        """Return the mapping of each capability name, core then edition, to its mode."""
        return {name: self.cap_mode(name) for name in ALL_CAPABILITY_NAMES}

    def accepts_policy_version(self, version: int) -> bool:
        """Return whether work admitted under policy ``version`` may still proceed.

        True when unchanged, or when every change since was a capability-only grant.
        """
        return version == self.settings_version or (
            self.capability_grant_base is not None
            and self.capability_grant_version == self.settings_version
            and self.capability_grant_base <= version < self.settings_version
        )

    def to_dict(self) -> dict:
        d = {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "created_by": self.created_by,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "revoked": self.revoked,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "pass_through": self.pass_through,
            **({"use_assist_exposure": self.use_assist_exposure} if self.pass_through else {}),
            "announce_all_tools": self.announce_all_tools,
            "confirm_inline_wait_seconds": self.confirm_inline_wait_seconds,
            "rate_limit_requests": self.rate_limit_requests,
            "rate_limit_burst": self.rate_limit_burst,
            "persona": self.persona,
            "notes": self.notes,
            "oauth_enabled": self.oauth_enabled,
            "permissions": self.permissions.to_dict(),
            "presets": [p.to_dict() for p in self.presets],
            "active_preset_id": self.active_preset_id,
        }
        d.update(self.caps_dict())
        return d

    def to_storage_dict(self) -> dict:
        d = self.to_dict()
        d["access_key_hash"] = self.access_key_hash
        d["presets"] = [p.to_storage_dict() for p in self.presets]
        # use_assist_exposure is only meaningful for pass_through access keys.
        # to_dict() already conditionally includes it; storage mirrors that behavior
        # so scoped access keys do not accumulate a stale field over their lifetime.
        if self.pass_through:
            d["use_assist_exposure"] = self.use_assist_exposure
        # Staleness counters are internal bookkeeping, kept out of the admin JSON.
        d["settings_version"] = self.settings_version
        d["tools_list_version"] = self.tools_list_version
        d["tools_catalog_fingerprint"] = self.tools_catalog_fingerprint
        d["notes_version"] = self.notes_version
        d["notes_delivered_version"] = self.notes_delivered_version
        d["oauth_generation"] = self.oauth_generation
        if self.edition_caps_declined:
            d["edition_caps_declined"] = True
        return d

    @classmethod
    def from_dict(cls, data: dict) -> AccessKeyRecord:
        cap_kwargs: dict[str, str] = {}
        for cap_name in CAPABILITY_NAMES:
            cap_kwargs[cap_name] = _stored_cap_mode(cap_name, data.get(cap_name))
        persona = data.get("persona", PERSONA_CUSTOM)
        if persona not in PERSONA_NAMES:
            persona = PERSONA_CUSTOM
        # Presets parse leniently: a corrupt preset is dropped with a warning,
        # never at the cost of the whole access key record.
        presets: list[AccessKeyPreset] = []
        for p in data.get("presets") or []:
            try:
                presets.append(AccessKeyPreset.from_dict(p))
            except Exception as exc:  # any unparseable preset is dropped, never the access key
                _LOGGER.warning(
                    "Dropping corrupt preset %r on access key %r: %s",
                    p.get("id", "?") if isinstance(p, dict) else "?",
                    data.get("id", "?"), exc,
                )
        active_preset_id = data.get("active_preset_id")
        if active_preset_id is not None and not any(p.id == active_preset_id for p in presets):
            active_preset_id = None
        settings_version = int(data.get("settings_version", 1))
        notes_version = int(data.get("notes_version", 0))
        permissions_raw = data.get("permissions")
        if not isinstance(permissions_raw, dict):
            # Fail closed: a corrupt (non-object) permission tree loads as an
            # empty tree, which grants nothing.
            permissions_raw = {}
        return cls(
            id=data["id"],
            name=data["name"],
            access_key_hash=data["access_key_hash"],
            created_at=_require_dt(data["created_at"], "created_at"),
            created_by=data["created_by"],
            expires_at=_require_dt(data["expires_at"], "expires_at") if data.get("expires_at") is not None else None,
            revoked=data.get("revoked", False),
            last_used_at=_parse_dt(data.get("last_used_at")),
            pass_through=_load_bool(data.get("pass_through")),
            use_assist_exposure=_load_bool(data.get("use_assist_exposure")),
            announce_all_tools=_load_bool(data.get("announce_all_tools")),
            confirm_inline_wait_seconds=_clamp_inline_wait(data.get("confirm_inline_wait_seconds", DEFAULT_CONFIRM_INLINE_WAIT_SECONDS)),
            rate_limit_requests=_load_rate(data.get("rate_limit_requests", DEFAULT_RATE_LIMIT_REQUESTS), DEFAULT_RATE_LIMIT_REQUESTS),
            rate_limit_burst=_load_rate(data.get("rate_limit_burst", DEFAULT_RATE_LIMIT_BURST), DEFAULT_RATE_LIMIT_BURST),
            persona=persona,
            edition_caps_declined=_declines_edition_caps(data, data),
            notes=_load_notes(data.get("notes"), data.get("id", "?")),
            oauth_enabled=_load_bool(data.get("oauth_enabled")),
            oauth_generation=_load_generation(data.get("oauth_generation")),
            updated_at=_parse_dt(data.get("updated_at")),
            permissions=PermissionTree.from_dict(permissions_raw),
            presets=presets,
            active_preset_id=active_preset_id,
            settings_version=settings_version,
            capability_grant_base=None,
            capability_grant_version=None,
            # Records written before this field existed default to "not stale",
            # so an upgrade never fires a spurious advisory.
            tools_list_version=int(data.get("tools_list_version", settings_version)),
            tools_catalog_fingerprint=str(data.get("tools_catalog_fingerprint", "") or ""),
            notes_version=notes_version,
            # Like tools_list_version: a record without it is not stale.
            notes_delivered_version=int(data.get("notes_delivered_version", notes_version)),
            # Another edition's capabilities are not read, so they start at Deny if it returns.
            edition_caps={name: _stored_cap_mode(name, data.get(name)) for name in EDITION_CAPABILITY_NAMES},
            **cap_kwargs,
        )

    def is_expired(self) -> bool:
        if self.expires_at is None:
            return False
        return utcnow() >= self.expires_at

    def is_valid(self) -> bool:
        return not self.revoked and not self.is_expired()


@dataclass
class HealthGrantKey(AccessKeyRecord):
    """An administrator's Health checkup grant: in memory only, never listed, never presented.

    Its hash belongs to a secret discarded at creation, so no bearer token matches it, and
    public lookups never return it. ``health_scope`` is replaced whole on each scan.
    """

    health_scope: HealthScope = EMPTY_SCOPE
    # Security Checkup repairs wait for an administrator; every other key lacks it, so it is Deny there.
    cap_security_repair: str = CAP_CONFIRM


def is_health(access_key: object) -> TypeGuard[HealthGrantKey]:
    """Whether a key is a Health grant; survives ``dataclasses.replace`` copies."""
    return isinstance(access_key, HealthGrantKey)


@dataclass
class ArchivedAccessKeyRecord:
    """Archived snapshot of a revoked or expired access key. Retained for audit purposes.

    Only audit-trail fields are retained. pass_through, capability flags,
    rate limit parameters, and permission tree are NOT stored in archived records.
    """

    id: str
    name: str
    access_key_hash: str
    created_at: datetime
    created_by: str
    revoked_at: datetime
    revoked: bool = False
    expires_at: datetime | None = None
    last_used_at: datetime | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "created_by": self.created_by,
            "revoked_at": self.revoked_at.isoformat() if self.revoked_at else None,
            "revoked": self.revoked,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
        }

    def to_storage_dict(self) -> dict:
        d = self.to_dict()
        d["access_key_hash"] = self.access_key_hash
        return d

    @classmethod
    def from_dict(cls, data: dict) -> ArchivedAccessKeyRecord:
        return cls(
            id=data["id"],
            name=data["name"],
            access_key_hash=data["access_key_hash"],
            created_at=_require_dt(data["created_at"], "created_at"),
            created_by=data["created_by"],
            revoked_at=_require_dt(data["revoked_at"], "revoked_at"),
            revoked=data.get("revoked", False),
            expires_at=_parse_dt(data.get("expires_at")),
            last_used_at=_parse_dt(data.get("last_used_at")),
            # pass_through and other privilege fields are intentionally not loaded
            # even if present in storage; archives never carry them.
        )


def _clamp_int(value: Any, valid: set[int] | frozenset[int], default: int) -> int:
    try:
        converted = int(value)
    except (TypeError, ValueError):
        return default
    return converted if converted in valid else default


def _clamp_range(value: Any, lo: int, hi: int, default: int) -> int:
    """Coerce value to an int clamped to [lo, hi]; default on non-numeric input."""
    try:
        converted = int(value)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, converted))


def _coerce_opt_str(value: object) -> str | None:
    """Return a non-empty string or None (for optional string settings)."""
    return value if isinstance(value, str) and value else None


class NotesError(ValueError):
    """Administrator notes broke one rule, named by `reason`: type, characters or length."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def _hidden_character(char: str) -> bool:
    """Control, bidirectional-override and tag characters, which can hide text from a reviewer."""
    code = ord(char)
    return ((code < 0x20 and char not in "\n\t") or 0x7F <= code <= 0x9F
            or 0x202A <= code <= 0x202E or 0x2066 <= code <= 0x2069
            or 0xE0000 <= code <= 0xE007F)


def normalize_notes(value: object) -> str | None:
    """Return administrator notes in stored form, or None when there are none.

    Normalizes to LF and trims. Raises NotesError for a non-string, a hidden character, or
    more than ACCESS_KEY_NOTES_MAX_LENGTH characters.
    """
    if value is None:
        return None
    if not isinstance(value, str):
        raise NotesError("type")
    text = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if any(_hidden_character(char) for char in text):
        raise NotesError("characters")
    if len(text) > ACCESS_KEY_NOTES_MAX_LENGTH:
        raise NotesError("length")
    return text or None


def _load_notes(value: object, access_key_id: object) -> str | None:
    """Stored notes that no longer validate are dropped with a warning, never the access key."""
    try:
        return normalize_notes(value)
    except NotesError as exc:
        _LOGGER.warning("Dropping invalid notes on access key %r: %s", access_key_id, exc.reason)
        return None


def _closed_choice(value: object, valid: frozenset[str], default: str) -> str:
    """Load one server-owned enum, preserving a safe default on old/corrupt storage."""
    return value if isinstance(value, str) and value in valid else default


def valid_command_routing_languages(value: object) -> bool:
    """A closed, duplicate-free language selection; an empty list pauses routing."""
    return (isinstance(value, list) and len(value) <= len(COMMAND_ROUTING_LANGUAGES)
            and all(isinstance(item, str) and item in COMMAND_ROUTING_LANGUAGES for item in value)
            and len(set(value)) == len(value))


@dataclass
class GlobalSettings:
    """Integration-wide settings persisted to storage."""

    kill_switch: bool = False
    disable_all_logging: bool = False
    log_allowed: bool = True
    log_denied: bool = True
    log_rate_limited: bool = True
    log_entity_names: bool = True
    log_client_ip: bool = True
    notify_on_rate_limit: bool = False
    notify_on_approval: bool = True
    audit_flush_interval: int = 15
    conversation_log_enabled: bool = False
    conversation_log_max_entries: int = CONVERSATION_LOG_DEFAULTS["conversation_log_max_entries"]
    conversation_log_max_days: int = CONVERSATION_LOG_DEFAULTS["conversation_log_max_days"]
    conversation_log_max_mb: int = CONVERSATION_LOG_DEFAULTS["conversation_log_max_mb"]
    audit_log_maxlen: int = 10000
    # Admin-only convenience: a guardrail button on Home Assistant's own entity, device, area
    # and integration pages. Default off because it patches the HA frontend's pages, which
    # can change across HA updates.
    rule_buttons_enabled: bool = False
    # Panel only: leave My Workspace off the toolbar while the viewer has added no window to it.
    hide_empty_my_workspace: bool = False
    # Access key settings presets: default off. Enabling seeds every access key
    # with a "Default preset" from its current state.
    access_key_presets_enabled: bool = False
    # Agent Chat memory bound in request characters; 0 sends no earlier turns.
    agentcli_memory_chars: int = AGENT_CHAT_MEMORY_CHARS_DEFAULT
    # agentCLI per-turn tool-round cap. In the chat this is the "continue?"
    # checkpoint cadence (not a hard stop); clamped to [MIN, MAX].
    agentcli_max_iterations: int = AGENT_CHAT_MAX_ITERATIONS
    # Agent Chat window visibility: True (default) = float over the whole HA UI
    # via the global inject module (still opened only from the Phoenix MCP panel button,
    # falling back to panel-only if injection is unsupported); False = Phoenix MCP panel only.
    agentcli_global: bool = True
    # Health Checkup: the workspace, /health and Health grants. Off ends every grant.
    health_enabled: bool = True
    agentcli_conversation_style: str = CONVERSATION_STYLE_DIRECT
    agentcli_detail_level: str = DETAIL_LEVEL_CONCISE
    agentcli_home_focused: bool = False
    agentcli_routing_shadow_enabled: bool = False
    agentcli_routing_mode: str = "off"
    # Assist bridge: the id of the access key whose scoped tool surface HA's native
    # Assist/voice pipeline resolves against (assist_api.py). None = unbound (the
    # registered llm.API offers zero tools). Cleared on revoke/expiry of that access key.
    assist_bound_access_key_id: str | None = None
    # Phoenix MCP voice agent (voice_agent.py): Phoenix MCP registered as HA's own conversation
    # agent, running its own model loop. Independent of the llm.API bridge above.
    # When enabled it needs an access key (scope), an Agent Chat provider account, and a model.
    voice_agent_routing_mode: str = "off"
    command_routing_languages: list[str] = field(default_factory=lambda: list(COMMAND_ROUTING_DEFAULT_LANGUAGES))
    command_routing_timeout_ms: int = COMMAND_ROUTING_TIMEOUT_DEFAULT_MS
    agentcli_tool_routing_mode: str = "off"
    voice_agent_tool_routing_mode: str = "off"
    ai_task_tool_routing_mode: str = "off"
    # The decision provider in USE (None means none is used) and the account that
    # is selected as the default. The default survives the toggle: turning the
    # decision provider off clears `decision_provider_id`, never the default.
    decision_provider_id: str | None = None
    decision_provider_default_id: str | None = None
    # Periodic re-read of each provider's model list (see model_selection.py).
    provider_catalog_refresh_enabled: bool = True
    provider_catalog_refresh_hours: int = PROVIDER_CATALOG_REFRESH_HOURS_DEFAULT
    decision_shadow_enabled: bool = False
    ai_task_decisions_enabled: bool = False
    ai_task_decisions_access_key_id: str | None = None
    decision_timeout_ms: int = DECISION_TIMEOUT_DEFAULT_MS
    decision_request_budget: int = 0
    voice_agent_enabled: bool = False
    voice_agent_access_key_id: str | None = None
    voice_agent_provider_id: str | None = None
    voice_agent_model: str | None = None
    voice_agent_conversation_style: str = CONVERSATION_STYLE_DIRECT
    voice_agent_detail_level: str = DETAIL_LEVEL_CONCISE
    voice_agent_home_focused: bool = False
    # Id of the Assist pipeline Phoenix MCP created for the voice agent via the one-click
    # setup (voice_agent.async_create_assist_pipeline). None when the operator set
    # up Assist manually or has not run the helper. Tracked so Phoenix MCP can remove that
    # pipeline again on teardown (disable / revoke / provider delete / wipe).
    voice_agent_pipeline_id: str | None = None
    # Phoenix MCP Data Generation entity (ai_task.py): Phoenix MCP registered as an HA AITaskEntity
    # running its own model loop for ai_task.generate_data. Independent of the voice agent
    # and the bridge; when enabled it needs an access key (scope), an Agent Chat provider
    # account, and a model.
    ai_task_enabled: bool = False
    ai_task_access_key_id: str | None = None
    ai_task_provider_id: str | None = None
    ai_task_model: str | None = None
    ai_task_conversation_style: str = CONVERSATION_STYLE_DIRECT
    ai_task_detail_level: str = DETAIL_LEVEL_BALANCED
    # Phoenix MCP Image Generation entity (ai_task.py) for ai_task.generate_image: an access key
    # whose revocation, expiry and picture scope bind it, an account with an image API, a model.
    ai_image_enabled: bool = False
    ai_image_access_key_id: str | None = None
    ai_image_provider_id: str | None = None
    ai_image_model: str | None = None
    # Keep every integration's INFO and DEBUG records for keys allowed to read them (debug_capture.py).
    # Off by default; exists only in an edition that names the capability that reads them, so in any
    # other it is never stored, returned or applied.
    debug_capture_all: bool = False

    def to_dict(self) -> dict:
        body = {
            "kill_switch": self.kill_switch,
            "disable_all_logging": self.disable_all_logging,
            "log_allowed": self.log_allowed,
            "log_denied": self.log_denied,
            "log_rate_limited": self.log_rate_limited,
            "log_entity_names": self.log_entity_names,
            "log_client_ip": self.log_client_ip,
            "notify_on_rate_limit": self.notify_on_rate_limit,
            "notify_on_approval": self.notify_on_approval,
            "audit_flush_interval": self.audit_flush_interval,
            "conversation_log_enabled": self.conversation_log_enabled,
            "conversation_log_max_entries": self.conversation_log_max_entries,
            "conversation_log_max_days": self.conversation_log_max_days,
            "conversation_log_max_mb": self.conversation_log_max_mb,
            "audit_log_maxlen": self.audit_log_maxlen,
            "rule_buttons_enabled": self.rule_buttons_enabled,
            "hide_empty_my_workspace": self.hide_empty_my_workspace,
            "access_key_presets_enabled": self.access_key_presets_enabled,
            "agentcli_memory_chars": self.agentcli_memory_chars,
            "agentcli_max_iterations": self.agentcli_max_iterations,
            "agentcli_global": self.agentcli_global,
            "health_enabled": self.health_enabled,
            "agentcli_conversation_style": self.agentcli_conversation_style,
            "agentcli_detail_level": self.agentcli_detail_level,
            "agentcli_home_focused": self.agentcli_home_focused,
            "agentcli_routing_shadow_enabled": self.agentcli_routing_shadow_enabled,
            "agentcli_routing_mode": self.agentcli_routing_mode,
            "assist_bound_access_key_id": self.assist_bound_access_key_id,
            "voice_agent_routing_mode": self.voice_agent_routing_mode,
            "command_routing_languages": list(self.command_routing_languages),
            "command_routing_timeout_ms": self.command_routing_timeout_ms,
            "agentcli_tool_routing_mode": self.agentcli_tool_routing_mode,
            "voice_agent_tool_routing_mode": self.voice_agent_tool_routing_mode,
            "ai_task_tool_routing_mode": self.ai_task_tool_routing_mode,
            "decision_provider_id": self.decision_provider_id,
            "decision_provider_default_id": self.decision_provider_default_id,
            "provider_catalog_refresh_enabled": self.provider_catalog_refresh_enabled,
            "provider_catalog_refresh_hours": self.provider_catalog_refresh_hours,
            "decision_shadow_enabled": self.decision_shadow_enabled,
            "ai_task_decisions_enabled": self.ai_task_decisions_enabled,
            "ai_task_decisions_access_key_id": self.ai_task_decisions_access_key_id,
            "decision_timeout_ms": self.decision_timeout_ms,
            "decision_request_budget": self.decision_request_budget,
            "voice_agent_enabled": self.voice_agent_enabled,
            "voice_agent_access_key_id": self.voice_agent_access_key_id,
            "voice_agent_provider_id": self.voice_agent_provider_id,
            "voice_agent_model": self.voice_agent_model,
            "voice_agent_conversation_style": self.voice_agent_conversation_style,
            "voice_agent_detail_level": self.voice_agent_detail_level,
            "voice_agent_home_focused": self.voice_agent_home_focused,
            "voice_agent_pipeline_id": self.voice_agent_pipeline_id,
            "ai_task_enabled": self.ai_task_enabled,
            "ai_task_access_key_id": self.ai_task_access_key_id,
            "ai_task_provider_id": self.ai_task_provider_id,
            "ai_task_model": self.ai_task_model,
            "ai_task_conversation_style": self.ai_task_conversation_style,
            "ai_task_detail_level": self.ai_task_detail_level,
            "ai_image_enabled": self.ai_image_enabled,
            "ai_image_access_key_id": self.ai_image_access_key_id,
            "ai_image_provider_id": self.ai_image_provider_id,
            "ai_image_model": self.ai_image_model,
        }
        if EDITION.debug_wide_read_cap is not None:
            body["debug_capture_all"] = self.debug_capture_all
        return body

    @classmethod
    def from_dict(cls, data: dict) -> GlobalSettings:
        languages = data.get("command_routing_languages", list(COMMAND_ROUTING_DEFAULT_LANGUAGES))
        return cls(
            kill_switch=bool(data.get("kill_switch", False)),
            disable_all_logging=bool(data.get("disable_all_logging", False)),
            log_allowed=bool(data.get("log_allowed", True)),
            log_denied=bool(data.get("log_denied", True)),
            log_rate_limited=bool(data.get("log_rate_limited", True)),
            log_entity_names=bool(data.get("log_entity_names", True)),
            log_client_ip=bool(data.get("log_client_ip", True)),
            notify_on_rate_limit=bool(data.get("notify_on_rate_limit", False)),
            notify_on_approval=bool(data.get("notify_on_approval", True)),
            audit_flush_interval=_clamp_int(data.get("audit_flush_interval"), AUDIT_FLUSH_INTERVALS, 15),
            conversation_log_enabled=data.get("conversation_log_enabled") is True,
            conversation_log_max_entries=_clamp_range(data.get("conversation_log_max_entries"), *CONVERSATION_LOG_LIMITS["conversation_log_max_entries"], CONVERSATION_LOG_DEFAULTS["conversation_log_max_entries"]),
            conversation_log_max_days=_clamp_range(data.get("conversation_log_max_days"), *CONVERSATION_LOG_LIMITS["conversation_log_max_days"], CONVERSATION_LOG_DEFAULTS["conversation_log_max_days"]),
            conversation_log_max_mb=_clamp_range(data.get("conversation_log_max_mb"), *CONVERSATION_LOG_LIMITS["conversation_log_max_mb"], CONVERSATION_LOG_DEFAULTS["conversation_log_max_mb"]),
            audit_log_maxlen=_clamp_int(data.get("audit_log_maxlen"), AUDIT_LOG_MAXLENS, 10000),
            rule_buttons_enabled=bool(data.get("rule_buttons_enabled", False)),
            hide_empty_my_workspace=bool(data.get("hide_empty_my_workspace", False)),
            access_key_presets_enabled=bool(data.get("access_key_presets_enabled", False)),
            agentcli_memory_chars=_clamp_range(
                data.get("agentcli_memory_chars", AGENT_CHAT_MEMORY_CHARS_DEFAULT),
                AGENT_CHAT_MEMORY_CHARS_MIN, AGENT_CHAT_MEMORY_CHARS_MAX, AGENT_CHAT_MEMORY_CHARS_DEFAULT,
            ),
            agentcli_max_iterations=_clamp_range(
                data.get("agentcli_max_iterations", AGENT_CHAT_MAX_ITERATIONS),
                AGENT_CHAT_MAX_ITERATIONS_MIN, AGENT_CHAT_MAX_ITERATIONS_MAX, AGENT_CHAT_MAX_ITERATIONS,
            ),
            agentcli_global=bool(data.get("agentcli_global", True)),
            health_enabled=data.get("health_enabled", True) is not False,
            agentcli_conversation_style=_closed_choice(
                data.get("agentcli_conversation_style"), CONVERSATION_STYLES,
                CONVERSATION_STYLE_DIRECT,
            ),
            agentcli_detail_level=_closed_choice(
                data.get("agentcli_detail_level"), DETAIL_LEVELS, DETAIL_LEVEL_CONCISE,
            ),
            agentcli_home_focused=bool(data.get("agentcli_home_focused", False)),
            agentcli_routing_shadow_enabled=data.get("agentcli_routing_shadow_enabled") is True,
            agentcli_routing_mode=_closed_choice(data.get("agentcli_routing_mode"), CHAT_COMMAND_ROUTING_MODES, "off"),
            assist_bound_access_key_id=_coerce_opt_str(data.get("assist_bound_access_key_id")),
            agentcli_tool_routing_mode=_closed_choice(data.get("agentcli_tool_routing_mode"), TOOL_ROUTING_MODES, "off"),
            voice_agent_tool_routing_mode=_closed_choice(data.get("voice_agent_tool_routing_mode"), TOOL_ROUTING_MODES, "off"),
            ai_task_tool_routing_mode=_closed_choice(data.get("ai_task_tool_routing_mode"), TOOL_ROUTING_MODES, "off"),
            decision_provider_id=data.get("decision_provider_id") if isinstance(data.get("decision_provider_id"), str) else None,
            # Older stores had only the active id; it was also the selection.
            decision_provider_default_id=(
                data.get("decision_provider_default_id") if isinstance(data.get("decision_provider_default_id"), str) and data.get("decision_provider_default_id")
                else data.get("decision_provider_id") if isinstance(data.get("decision_provider_id"), str) and data.get("decision_provider_id")
                else None
            ),
            provider_catalog_refresh_enabled=data.get("provider_catalog_refresh_enabled", True) is not False,
            provider_catalog_refresh_hours=_clamp_range(
                data.get("provider_catalog_refresh_hours", PROVIDER_CATALOG_REFRESH_HOURS_DEFAULT),
                PROVIDER_CATALOG_REFRESH_HOURS_MIN, PROVIDER_CATALOG_REFRESH_HOURS_MAX,
                PROVIDER_CATALOG_REFRESH_HOURS_DEFAULT,
            ),
            decision_shadow_enabled=data.get("decision_shadow_enabled") is True,
            ai_task_decisions_enabled=data.get("ai_task_decisions_enabled") is True,
            ai_task_decisions_access_key_id=_coerce_opt_str(data.get("ai_task_decisions_access_key_id")),
            decision_timeout_ms=_clamp_range(data.get("decision_timeout_ms", DECISION_TIMEOUT_DEFAULT_MS),
                                            DECISION_TIMEOUT_MIN_MS, DECISION_TIMEOUT_MAX_MS, DECISION_TIMEOUT_DEFAULT_MS),
            decision_request_budget=_clamp_range(data.get('decision_request_budget', 0), 0, DECISION_REQUEST_BUDGET_MAX, 0),
            voice_agent_routing_mode=_closed_choice(
                data.get("voice_agent_routing_mode"), COMMAND_ROUTING_MODES, "off",
            ),
            command_routing_languages=list(languages) if valid_command_routing_languages(languages) else [],
            command_routing_timeout_ms=_clamp_range(
                data.get("command_routing_timeout_ms", COMMAND_ROUTING_TIMEOUT_DEFAULT_MS),
                COMMAND_ROUTING_TIMEOUT_MIN_MS, COMMAND_ROUTING_TIMEOUT_MAX_MS,
                COMMAND_ROUTING_TIMEOUT_DEFAULT_MS,
            ),
            voice_agent_enabled=bool(data.get("voice_agent_enabled", False)),
            voice_agent_access_key_id=_coerce_opt_str(data.get("voice_agent_access_key_id")),
            voice_agent_provider_id=_coerce_opt_str(data.get("voice_agent_provider_id")),
            voice_agent_model=_coerce_opt_str(data.get("voice_agent_model")),
            voice_agent_conversation_style=_closed_choice(
                data.get("voice_agent_conversation_style"), CONVERSATION_STYLES,
                CONVERSATION_STYLE_DIRECT,
            ),
            voice_agent_detail_level=_closed_choice(
                data.get("voice_agent_detail_level"), DETAIL_LEVELS, DETAIL_LEVEL_CONCISE,
            ),
            voice_agent_home_focused=bool(data.get("voice_agent_home_focused", False)),
            voice_agent_pipeline_id=_coerce_opt_str(data.get("voice_agent_pipeline_id")),
            ai_task_enabled=bool(data.get("ai_task_enabled", False)),
            ai_task_access_key_id=_coerce_opt_str(data.get("ai_task_access_key_id")),
            ai_task_provider_id=_coerce_opt_str(data.get("ai_task_provider_id")),
            ai_task_model=_coerce_opt_str(data.get("ai_task_model")),
            ai_task_conversation_style=_closed_choice(
                data.get("ai_task_conversation_style"), CONVERSATION_STYLES,
                CONVERSATION_STYLE_DIRECT,
            ),
            ai_task_detail_level=_closed_choice(
                data.get("ai_task_detail_level"), DETAIL_LEVELS, DETAIL_LEVEL_BALANCED,
            ),
            ai_image_enabled=data.get("ai_image_enabled") is True,
            ai_image_access_key_id=_coerce_opt_str(data.get("ai_image_access_key_id")),
            ai_image_provider_id=_coerce_opt_str(data.get("ai_image_provider_id")),
            ai_image_model=_coerce_opt_str(data.get("ai_image_model")),
            debug_capture_all=EDITION.debug_wide_read_cap is not None and data.get("debug_capture_all") is True,
        )


class _PhoenixStore(DurableStore[dict]):
    """Migrate released storage without replaying pending actions.

    Versions 2 and 3 cancel incompatible unstarted approvals, version 4 changes credential
    fields only, and version 6 renames rejected_reason to closure_reason.
    """

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: dict
    ) -> dict:
        if old_major_version == STORAGE_VERSION:
            return old_data
        if old_major_version not in (2, 3, 4, 5):
            raise ValueError(f"Unsupported Phoenix storage version: {old_major_version}")
        raw, _ = _normalize_storage_root(old_data)
        for approval in raw.get("pending_approvals", []):
            if (isinstance(approval, dict) and approval.get("status") == "pending"
                    and old_major_version in (2, 3) and not approval.get("execution_started_at")):
                approval["status"] = "cancelled"
                approval["resolved_at"] = utcnow().isoformat()
                approval["closure_reason"] = APPROVAL_REASON_FORMAT_INCOMPATIBLE
        raw["version"] = STORAGE_VERSION
        return raw


class PresetLimitError(ValueError):
    """The access key already holds the most presets it may have."""


class PresetNameTakenError(ValueError):
    """Another preset on the access key already uses the name."""


class AccessKeyStore:
    """Manages persistent storage and in-memory state for Phoenix MCP access keys."""

    def __init__(self, hass: HomeAssistant, store: Store) -> None:
        self._hass = hass
        self._store = store
        self._usage_version = 0
        self._saved_usage_version = 0
        self._access_keys: dict[str, AccessKeyRecord] = {}
        # Health grants: never persisted here, listed, archived or matched by a public lookup.
        self._internal_keys: dict[str, HealthGrantKey] = {}
        self._archived: dict[str, ArchivedAccessKeyRecord] = {}
        self._pending_approvals: list[dict] = []
        self._settings: GlobalSettings = GlobalSettings()
        # Global per-entity hints (entity_id to hint text), surfaced to every access key
        # in the context endpoint. Distinct from per-access-key permission-node hints.
        self._entity_hints: dict[str, str] = {}
        # What storage is known to hold, serialized, for undoing a change whose save failed.
        self._durable: bytes | None = None
        self._durable_records: dict[str, AccessKeyRecord] = {}
        # Writes land one at a time in submission order; the sequence number
        # tells a failed write whether a newer one is queued behind it.
        self._write_lock = asyncio.Lock()
        self._save_seq = 0
        self.async_lock: asyncio.Lock = asyncio.Lock()

    @classmethod
    async def async_create(cls, hass: HomeAssistant) -> AccessKeyStore:
        """Create an AccessKeyStore and load persisted data from HA storage."""
        store: Store[dict] = _PhoenixStore(hass, STORAGE_VERSION, STORAGE_KEY, atomic_writes=True)
        instance = cls(hass, store)
        await instance.async_load()
        return instance

    async def async_load(self) -> None:
        """Load current access key and settings data from the HA storage file."""
        raw = await self._store.async_load()
        raw, normalized = _normalize_storage_root(raw)

        access_keys: dict[str, AccessKeyRecord] = {}
        for r in raw.get("access_keys", []):
            try:
                record = AccessKeyRecord.from_dict(r)
                access_keys[record.id] = record
            except Exception as exc:  # any unparseable record is skipped; one bad record must never abort setup
                _LOGGER.warning(
                    "Skipping corrupt access key record %r: %s",
                    r.get("id", "?") if isinstance(r, dict) else "?", exc,
                )
        self._access_keys = access_keys
        adopted = _adopt_edition_persona_caps(access_keys.values())

        archived: dict[str, ArchivedAccessKeyRecord] = {}
        for r in raw.get("archived_access_keys", []):
            try:
                archived_record = ArchivedAccessKeyRecord.from_dict(r)
                archived[archived_record.id] = archived_record
            except Exception as exc:  # any unparseable record is skipped; one bad record must never abort setup
                _LOGGER.warning(
                    "Skipping corrupt archived access key record %r: %s",
                    r.get("id", "?") if isinstance(r, dict) else "?", exc,
                )
        self._archived = archived

        self._settings = GlobalSettings.from_dict(raw.get("settings", {}))
        # The collection is normalized to a list above, but its MEMBERS are not:
        # a non-dict entry (string/int), or one whose ID or status is no text, would
        # crash the startup expiry sweep, which reads both of every member. Discard them.
        raw_approvals = raw.get("pending_approvals", [])
        self._pending_approvals = [a for a in raw_approvals if isinstance(a, dict)
                                   and isinstance(a.get("id"), str) and isinstance(a.get("status", ""), str)]
        approvals_cleaned = len(self._pending_approvals) != len(raw_approvals)
        self._entity_hints = {
            str(k): str(v) for k, v in (raw.get("entity_hints") or {}).items()
        }

        self._durable = json_bytes(self._payload())
        self._durable_records = dict(self._access_keys)
        # Another edition's capabilities are dropped from the file now, not at some later save.
        stored_settings = raw.get("settings")
        foreign = _holds_unknown_capability(raw.get("access_keys")) or _holds_unknown_capability(
            raw.get("archived_access_keys")) or (
            # A setting only the other edition offers: kept, it would come back on at the switch.
            EDITION.debug_wide_read_cap is None and isinstance(stored_settings, dict) and "debug_capture_all" in stored_settings)
        if normalized or approvals_cleaned or adopted or foreign:
            # Persist the cleaned form so a one-time corruption does not have to
            # be re-normalized on every load, and a persona adoption happens once.
            await self.async_save()

    def _payload(self) -> dict:
        return {
            "version": STORAGE_VERSION,
            "access_keys": [t.to_storage_dict() for t in self._access_keys.values()],
            "archived_access_keys": [a.to_storage_dict() for a in self._archived.values()],
            "pending_approvals": self._pending_approvals,
            "settings": self._settings.to_dict(),
            "entity_hints": self._entity_hints,
        }

    async def async_save(self) -> None:
        """Persist the in-memory state to HA storage, in submission order.

        A store-owned task writes one copy at a time. A cancelled caller still waits for its
        write to settle, so its lock keeps covering the write.
        """
        self._save_seq += 1
        # Serialized now, so the write holds this moment's state whatever changes before it
        # lands. Store serializes on the loop anyway, and one orjson pass costs a fraction
        # of a deep copy of every queued approval's arguments.
        write = asyncio.get_running_loop().create_task(self._async_write(
            json_bytes(self._payload()), self._save_seq, self._usage_version,
        ))
        cancelled = False
        while not write.done():
            try:
                await asyncio.wait({write})
            except asyncio.CancelledError:
                cancelled = True
        if cancelled:
            if not write.cancelled():
                write.exception()  # its outcome is applied by the write itself
            raise asyncio.CancelledError
        await write

    async def _async_write(self, payload: bytes, seq: int, usage_version: int) -> None:
        """Write one submitted state and apply its outcome to memory.
        When the newest write fails, memory returns to the last durable state before raising,
        so a refused change is not left in force. An older failure defers to the queued newer
        write.
        """
        async with self._write_lock:
            try:
                await self._store.async_save(cast(dict, json_fragment(payload)))
            except DurableStorageError:
                if seq == self._save_seq and self._durable is not None:
                    self._restore(self._durable)
                raise
            self._durable = payload
            self._durable_records = dict(self._access_keys)
            self._saved_usage_version = usage_version

    def _restore(self, durable: bytes) -> None:
        """Return memory to a durable payload, keeping live record objects.

        Request authority holds record references, so a record regains its last object,
        updated in place.
        """
        payload = cast(dict[str, Any], json_loads_object(durable))  # fresh containers, shared with nothing
        saved = {r["id"]: AccessKeyRecord.from_dict(r) for r in payload["access_keys"]}
        restored: dict[str, AccessKeyRecord] = {}
        for access_key_id, record in saved.items():
            live = self._access_keys.get(access_key_id) or self._durable_records.get(access_key_id)
            if live is None:
                live = record
            else:
                live.__dict__.update(record.__dict__)
            restored[access_key_id] = live
        self._access_keys = restored
        self._archived = {
            r["id"]: ArchivedAccessKeyRecord.from_dict(r) for r in payload["archived_access_keys"]
        }
        self._settings.__dict__.update(GlobalSettings.from_dict(payload["settings"]).__dict__)
        self._pending_approvals[:] = payload["pending_approvals"]
        self._entity_hints.clear()
        self._entity_hints.update(payload["entity_hints"])

    def get_pending_approvals(self) -> list[dict]:
        """Return the pending-approvals array. Mutations require async_lock."""
        return self._pending_approvals

    def set_pending_approvals(self, approvals: list[dict]) -> None:
        """Replace the pending-approvals array in memory. Caller must save."""
        self._pending_approvals = approvals

    async def async_create_access_key(
        self,
        name: str,
        created_by: str,
        expires_at: datetime | None = None,
        pass_through: bool = False,
        use_assist_exposure: bool = False,
        rate_limit_requests: int = DEFAULT_RATE_LIMIT_REQUESTS,
        rate_limit_burst: int = DEFAULT_RATE_LIMIT_BURST,
        oauth_enabled: bool = False,
    ) -> tuple[AccessKeyRecord, str]:
        """Generate a new access key, store it, and return (record, raw_access_key).

        The raw_access_key value is returned exactly once and never stored. Callers
        must pass it to the client immediately and discard it.
        """
        raw_access_key = ACCESS_KEY_PREFIX + secrets.token_hex(ACCESS_KEY_HEX_LENGTH // 2)
        access_key_hash = hashlib.sha256(raw_access_key.encode()).hexdigest()
        now = utcnow()
        record = AccessKeyRecord(
            id=str(uuid.uuid4()),
            name=name,
            access_key_hash=access_key_hash,
            created_at=now,
            created_by=created_by,
            expires_at=expires_at,
            pass_through=pass_through,
            use_assist_exposure=use_assist_exposure if pass_through else False,
            confirm_inline_wait_seconds=DEFAULT_CONFIRM_INLINE_WAIT_SECONDS,
            rate_limit_requests=rate_limit_requests,
            rate_limit_burst=rate_limit_burst if rate_limit_requests > 0 else 0,
            oauth_enabled=oauth_enabled is True,
            updated_at=now,
        )
        # While presets are enabled, every access key carries an active preset from
        # birth (workspace model), same as the seed that ran at enable time.
        if self._settings.access_key_presets_enabled:
            preset = snapshot_preset(record, DEFAULT_PRESET_NAME)
            record.presets.append(preset)
            record.active_preset_id = preset.id
        self._access_keys[record.id] = record
        await self.async_save()
        return record, raw_access_key

    def get_access_key_by_id(self, access_key_id: str, *, include_internal: bool = False) -> AccessKeyRecord | None:
        """Find a key by id; Health grants only for the few callers that pass ``include_internal``."""
        found = self._access_keys.get(access_key_id)
        if found is None and include_internal and isinstance(access_key_id, str):
            return self._internal_keys.get(access_key_id)
        return found

    def get_access_key_by_hash(self, access_key_hash: str, *, include_internal: bool = False) -> AccessKeyRecord | None:
        """Find an access key by `hmac.compare_digest` over SHA-256 hashes, never `==`."""
        keys: list[AccessKeyRecord] = list(self._access_keys.values())
        if include_internal:
            keys.extend(self._internal_keys.values())
        for access_key in keys:
            if hmac_compare(access_key.access_key_hash, access_key_hash):
                return access_key
        return None

    def put_internal_key(self, access_key: HealthGrantKey) -> None:
        """Hold a Health grant in memory, replacing any with the same id."""
        self._internal_keys[access_key.id] = access_key

    def pop_internal_key(self, access_key_id: str) -> HealthGrantKey | None:
        """Remove a Health grant from memory and return it."""
        return self._internal_keys.pop(access_key_id, None)

    def list_internal_keys(self) -> list[HealthGrantKey]:
        return list(self._internal_keys.values())

    def list_access_keys(self) -> list[AccessKeyRecord]:
        return list(self._access_keys.values())

    def list_archived(self) -> list[ArchivedAccessKeyRecord]:
        return list(self._archived.values())

    def name_slug_exists(self, name: str, exclude_access_key_id: str | None = None) -> bool:
        """Return True if an access key with an equivalent slug already exists.

        exclude_access_key_id skips that access key, so a rename can keep (or re-case) its
        own name without colliding with itself.
        """
        slug = access_key_name_slug(name)
        return any(
            access_key_name_slug(t.name) == slug
            for tid, t in self._access_keys.items()
            if tid != exclude_access_key_id
        )

    async def async_archive_access_key(
        self,
        access_key_id: str,
        revoked: bool,
        revoked_at: datetime | None = None,
    ) -> ArchivedAccessKeyRecord | None:
        """Move an access key from the active list to the archive and persist.

        Returns None if the access_key_id is not found.
        """
        access_key = self._access_keys.pop(access_key_id, None)
        if access_key is None:
            return None
        # Debug records it raised are readable by it alone, so they end with it.
        async_forget_debug_capture_owner(self._hass, access_key_id)
        archived = ArchivedAccessKeyRecord(
            id=access_key.id,
            name=access_key.name,
            access_key_hash=access_key.access_key_hash,
            created_at=access_key.created_at,
            created_by=access_key.created_by,
            revoked_at=revoked_at or utcnow(),
            revoked=revoked,
            expires_at=access_key.expires_at,
            last_used_at=access_key.last_used_at,
        )
        self._archived[archived.id] = archived
        await self.async_save()
        return archived

    async def async_patch_access_key(
        self,
        access_key_id: str,
        **kwargs,
    ) -> AccessKeyRecord | None:
        """Update capability and rate-limit fields and persist; None if the key is absent.
        Callers hold self.async_lock. Zero requests forces burst to 0; cap changes re-derive
        the persona. settings_version moves except for rename, inline-wait or notes; notes
        move notes_version.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        cap_fields = set(ALL_CAPABILITY_NAMES)
        grant_only = bool(kwargs) and access_key.persona != PERSONA_HOME_COMPANION and all(
            key in cap_fields and (
                value == access_key.cap_mode(key)
                or (access_key.cap_mode(key), value) in CAP_GRANT_TRANSITIONS
            ) and not (access_key.pass_through and access_key.cap_mode(key) == "deny" and value == "confirm")
            for key, value in kwargs.items()
        )
        cap_changed = False
        for key, value in kwargs.items():
            if key in cap_fields:
                if value not in CAP_MODES:
                    raise ValueError(
                        f"Invalid capability mode for {key!r}: {value!r}"
                    )
                if value == "confirm" and key not in ALL_CONFIRM_AVAILABLE_CAPS:
                    raise ValueError(
                        f"Capability {key!r} does not support 'confirm' mode"
                    )
                if value == CAP_ALLOW and key in ALL_CONFIRM_ONLY_CAPS:
                    raise ValueError(
                        f"Capability {key!r} does not support 'allow' mode"
                    )
                access_key.set_cap_mode(key, value)
                cap_changed = True
            elif key in ACCESS_KEY_MUTABLE_FIELDS:
                if key == "persona" and value not in PERSONA_NAMES:
                    raise ValueError(f"Unknown persona: {value!r}")
                if key == "confirm_inline_wait_seconds":
                    value = _clamp_inline_wait(value)
                if key == "notes":
                    value = normalize_notes(value)
                    if value != access_key.notes:
                        access_key.notes_version += 1
                if key == "oauth_enabled":
                    value = value is True
                    if access_key.oauth_enabled and not value:
                        # Switching OAuth off ends every sign-in of this key in the same save.
                        access_key.oauth_generation += 1
                setattr(access_key, key, value)
        if access_key.persona == PERSONA_HOME_COMPANION:
            access_key.pass_through = False
            access_key.announce_all_tools = False
        if access_key.rate_limit_requests == 0:
            access_key.rate_limit_burst = 0
        # Re-derive the persona from the resulting cap set so the label stays
        # honest: tweaking any cap drops the access key to "custom" (or to a different
        # matching persona).
        # Custom named in the same change is the operator's choice and stands, even
        # when a preset happens to match its settings.
        if cap_changed and kwargs.get("persona") != "custom" and access_key.persona != PERSONA_HOME_COMPANION:
            access_key.persona = detect_persona(access_key.caps_dict())
        if kwargs.get("persona", PERSONA_CUSTOM) != PERSONA_CUSTOM:
            access_key.edition_caps_declined = False
        # Anything beyond a bare rename or an inline-wait tweak changes what the
        # connected agent may see or do, so advance the staleness counter (drives
        # the in-band advisory). confirm_inline_wait_seconds changes neither the
        # tool list nor the caps, so like name it must not fire a spurious advisory.
        # Notes are advisory prose, never authority, so they must not invalidate
        # admitted work either.
        # OAuth sign-in is another way to present the key, not authority: bearer work
        # admitted on the same key stays valid when it changes.
        non_invalidating = {"name", "confirm_inline_wait_seconds", "notes", "oauth_enabled"}
        if cap_changed or any(k not in non_invalidating for k in kwargs):
            previous_version = access_key.settings_version
            access_key.settings_version += 1
            if grant_only:
                if access_key.capability_grant_version != previous_version:
                    access_key.capability_grant_base = previous_version
                access_key.capability_grant_version = access_key.settings_version
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    async def async_set_permissions(
        self,
        access_key_id: str,
        permissions: PermissionTree,
    ) -> AccessKeyRecord | None:
        """Replace the entire permission tree for an access key and persist."""
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        access_key.permissions = permissions
        access_key.settings_version += 1
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    async def async_patch_permission_node(
        self,
        access_key_id: str,
        node_type: str,
        node_id: str,
        state: str,
        hint: str | None = KEEP_HINT,
    ) -> AccessKeyRecord | None:
        """Set or clear a single permission node and persist.

        Omitting ``hint`` keeps the node's hint; None or "" clears it. A GREY node stays
        stored only while it holds a hint.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        if node_type not in ("domains", "devices", "entities"):
            return None
        collection = getattr(access_key.permissions, node_type, None)
        if collection is None:
            return None
        existing = collection.get(node_id)
        kept = (existing.hint if existing else None) if hint is KEEP_HINT else (hint or None)
        if state == "GREY" and not kept:
            collection.pop(node_id, None)
        else:
            collection[node_id] = PermissionNode(state=state, hint=kept)
        access_key.settings_version += 1
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    def _preset_name_taken(self, access_key: AccessKeyRecord, name: str, exclude_id: str | None = None) -> bool:
        lowered = name.lower()
        return any(p.name.lower() == lowered for p in access_key.presets if p.id != exclude_id)

    async def async_add_preset(self, access_key_id: str, name: str) -> AccessKeyRecord | None:
        """Snapshot the key's current settings as a new active preset; None if the key is absent.

        Callers hold self.async_lock. Unsaved changes move into the new preset. Raises
        ValueError on a duplicate name or at the per-key cap.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        if len(access_key.presets) >= MAX_PRESETS_PER_ACCESS_KEY:
            raise PresetLimitError(f"An access key can have at most {MAX_PRESETS_PER_ACCESS_KEY} presets")
        if self._preset_name_taken(access_key, name):
            raise PresetNameTakenError(f"A preset named {name!r} already exists on this access key")
        preset = snapshot_preset(access_key, name)
        access_key.presets.append(preset)
        access_key.active_preset_id = preset.id
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    async def async_rename_preset(self, access_key_id: str, preset_id: str, name: str) -> AccessKeyRecord | None:
        """Rename a preset. Callers must hold self.async_lock.

        Raises LookupError for an unknown preset and ValueError for a duplicate
        name. Returns None if the access key is missing.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        preset = next((p for p in access_key.presets if p.id == preset_id), None)
        if preset is None:
            raise LookupError(f"No preset {preset_id!r} on this access key")
        if self._preset_name_taken(access_key, name, exclude_id=preset_id):
            raise ValueError(f"A preset named {name!r} already exists on this access key")
        preset.name = name
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    async def async_delete_preset(self, access_key_id: str, preset_id: str) -> AccessKeyRecord | None:
        """Delete a preset; None if the key is absent. Callers hold self.async_lock.

        Raises LookupError for an unknown preset and ValueError for the active one.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        preset = next((p for p in access_key.presets if p.id == preset_id), None)
        if preset is None:
            raise LookupError(f"No preset {preset_id!r} on this access key")
        if preset_id == access_key.active_preset_id:
            raise ValueError("The active preset cannot be deleted; switch to another preset first")
        access_key.presets.remove(preset)
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key

    async def async_sync_preset(self, access_key_id: str, preset_id: str) -> AccessKeyRecord | None:
        """Overwrite a preset's payload from the key's live settings; None if the key is absent.

        Callers hold self.async_lock. Keeps id, name and created_at, leaves settings_version
        alone, and raises LookupError for an unknown preset.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        for i, preset in enumerate(access_key.presets):
            if preset.id == preset_id:
                synced = snapshot_preset(access_key, preset.name, preset_id=preset.id)
                synced.created_at = preset.created_at
                access_key.presets[i] = synced
                await self.async_save()
                return access_key
        raise LookupError(f"No preset {preset_id!r} on this access key")

    async def async_seed_default_presets(self) -> int:
        """Seed an active "Default preset" on every key with none; return how many.

        Callers hold self.async_lock. Idempotent.
        """
        seeded = 0
        for access_key in self._access_keys.values():
            if access_key.presets:
                continue
            preset = snapshot_preset(access_key, DEFAULT_PRESET_NAME)
            access_key.presets.append(preset)
            access_key.active_preset_id = preset.id
            seeded += 1
        if seeded:
            await self.async_save()
        return seeded

    def update_last_used(self, access_key_id: str, timestamp: datetime) -> None:
        """Record a last-used timestamp in memory only, for the periodic and shutdown flush."""
        access_key = self._access_keys.get(access_key_id)
        if access_key is not None and access_key.last_used_at != timestamp:
            access_key.last_used_at = timestamp
            self._usage_version += 1

    async def async_flush_last_used(self) -> None:
        """Persist changed telemetry without rewriting a clean access key store.

        During shutdown the write barrier refuses every save, so usage goes to HA's final
        write.
        """
        async with self.async_lock:
            if self._usage_version == self._saved_usage_version:
                return
            if self._hass.state is CoreState.stopping:
                await Store.async_save(self._store, cast(dict, json_fragment(json_bytes(self._payload()))))
                self._saved_usage_version = self._usage_version
                return
            await self.async_save()

    async def async_delete_archived(self, access_key_id: str) -> bool:
        """Permanently delete an archived access key record. Returns False if not found."""
        async with self.async_lock:
            if access_key_id not in self._archived:
                return False
            del self._archived[access_key_id]
            await self.async_save()
        return True

    async def async_rotate_access_key(self, access_key_id: str) -> tuple[AccessKeyRecord, str] | None:
        """Replace the key hash and persist; return (record, raw_key), or None if absent.

        The raw key is returned exactly once and never stored.
        """
        access_key = self._access_keys.get(access_key_id)
        if access_key is None:
            return None
        raw_access_key = ACCESS_KEY_PREFIX + secrets.token_hex(ACCESS_KEY_HEX_LENGTH // 2)
        access_key.access_key_hash = hashlib.sha256(raw_access_key.encode()).hexdigest()
        # Rotation ends the key's OAuth sign-ins in the same save as the new secret.
        access_key.oauth_generation += 1
        access_key.updated_at = utcnow()
        await self.async_save()
        return access_key, raw_access_key

    def get_settings(self) -> GlobalSettings:
        return self._settings

    def get_entity_hints(self) -> dict[str, str]:
        """Return the global entity-hint map (entity_id to hint). Mutate via async_set_entity_hint."""
        return self._entity_hints

    async def async_set_entity_hint(self, entity_id: str, hint: str | None) -> None:
        """Set or clear the global hint for an entity, then persist. Falsy hint clears it."""
        if hint:
            self._entity_hints[entity_id] = hint
        else:
            self._entity_hints.pop(entity_id, None)
        await self.async_save()

    async def async_rename_entity(self, old_entity_id: str, new_entity_id: str) -> bool:
        """Carry an entity's permission nodes and global hint over a rename; return if any changed.

        Caller holds async_lock. A rename never widens: the entity keeps the node it had unless
        one already at the new ID grants no more, which then stays and the old one shows as
        missing. With no node to carry, a leftover grant at the new ID goes, as it was never
        given to this entity. A hint already at the new ID is kept.
        """
        changed = False
        for access_key in self._access_keys.values():
            nodes = access_key.permissions.entities
            carried, leftover = nodes.get(old_entity_id), nodes.get(new_entity_id)
            if (carried is None and leftover is None) or _grants_no_more(leftover, carried):
                continue
            if carried is None:
                del nodes[new_entity_id]
            else:
                nodes[new_entity_id] = nodes.pop(old_entity_id)
            access_key.settings_version += 1
            access_key.updated_at = utcnow()
            changed = True
        if old_entity_id in self._entity_hints and new_entity_id not in self._entity_hints:
            self._entity_hints[new_entity_id] = self._entity_hints.pop(old_entity_id)
            changed = True
        if changed:
            await self.async_save()
        return changed

    async def async_patch_settings(self, **kwargs) -> GlobalSettings:
        """Update GlobalSettings fields by name, through from_dict's coercion, and persist."""
        self._settings = GlobalSettings.from_dict({**self._settings.to_dict(), **kwargs})
        await self.async_save()
        return self._settings

    async def async_wipe(self) -> None:
        """Clear keys, archives, approvals, hints and settings, then persist.

        Pending approvals go too, as they would orphan. The admin handler captures them first.
        """
        self._access_keys.clear()
        self._internal_keys.clear()
        self._archived.clear()
        self._pending_approvals = []
        self._settings = GlobalSettings()
        self._entity_hints = {}
        await self.async_save()


def access_key_name_slug(name: str) -> str:
    """Normalize an access key name to a slug (lowercase, hyphens to underscores)."""
    return name.lower().replace("-", "_")


def hmac_compare(stored_hash: str, presented_hash: str) -> bool:
    """Constant-time comparison of two SHA-256 hex digests; a damaged stored one matches nothing."""
    # compare_digest raises on anything but ASCII text, and one damaged record must not fail every lookup.
    if not isinstance(stored_hash, str) or not stored_hash.isascii() or not presented_hash.isascii():
        return False
    return hmac.compare_digest(stored_hash, presented_hash)


# Every top-level storage collection and the container type it must be. A wrong
# type here (hand-edited or corrupted storage) would otherwise crash loading or
# parsing before the per-record loops can skip an individual bad entry.
_STORAGE_COLLECTIONS: dict[str, type] = {
    "access_keys": list,
    "archived_access_keys": list,
    "pending_approvals": list,
    "settings": dict,
    "entity_hints": dict,
}


def _normalize_storage_root(raw: object) -> tuple[dict, bool]:
    """Coerce the storage root and each top-level collection to its expected type.

    Returns the normalized dict and whether anything was replaced. A wrong-typed root or
    collection becomes empty; bad entries inside a correct one fall to the per-record loops.
    """
    if raw is None:
        # No stored file yet (fresh install); nothing to heal.
        return {}, False
    if not isinstance(raw, dict):
        # Any non-object root, including a falsy one ([], "", 0), is corrupt;
        # reset and heal it. (None is handled above so a fresh install never
        # triggers a spurious save.)
        _LOGGER.warning(
            "Phoenix MCP storage root is %s, not an object; ignoring it", type(raw).__name__,
        )
        return {}, True

    raw, changed = normalize_access_key_root(raw)
    for key, expected in _STORAGE_COLLECTIONS.items():
        if key in raw and not isinstance(raw[key], expected):
            _LOGGER.warning(
                "Phoenix MCP storage key %r is %s, not %s; resetting it",
                key, type(raw[key]).__name__, expected.__name__,
            )
            raw[key] = expected()
            changed = True
    return raw, changed
