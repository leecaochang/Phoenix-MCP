"""The Health store: settings, exclusions, ignores, update-review memory, the last scans and live grants.

One file rewritten whole from memory under one lock. Every part loads leniently, so a damaged
part is dropped alone and never blocks setup.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field, fields
import logging
import re
from typing import Any

from ..durable_storage import DurableStore

_LOGGER = logging.getLogger(__name__)

SECTIONS = (
    "devices", "silent", "system", "problems", "batteries", "updates", "integrations",
    "repairs", "statistics", "automations", "references", "templates", "control", "tidy", "radio", "logs", "database",
    "signin", "access", "exposure", "secrets", "phoenix", "apps", "core_changes", "notices", "outside",
)
# The Security Checkup's sections, run only while it is switched on, and kept from the reviewing
# model: they name users, sign-in addresses and tokens.
SECURITY_SECTIONS = frozenset({"signin", "access", "exposure", "secrets", "phoenix", "apps", "core_changes", "notices"})
# Sections a new install starts with switched off.
# Outside lookups ask services outside the home, so an administrator turns them on.
_SECTIONS_OFF_BY_DEFAULT: frozenset[str] = frozenset({"outside"})
IGNORE_MODES = frozenset({"until_changed", "seven_days", "always"})
EXCLUSION_KINDS = ("areas", "labels", "integrations", "devices", "entities", "patterns")
# An entity ID pattern: a domain and object ID in entity ID letters with at least one * or ? wildcard.
ENTITY_PATTERN = re.compile(r"(?=[^?*]*[?*])[a-z0-9_*?]+\.[a-z0-9_*?]+")
_MAX_PATTERN_CHARS = 100
_MAX_IGNORES = 2000
_MAX_EXCLUSIONS = 2000
_MAX_REVIEWS = 500
_KEPT_SCANS = 2
_MAX_MAP_NODES = 256
_MAX_MAP_LINKS = 1024
_MAX_USERS = 200
_MAX_PLACES = 100
_MAX_REVIEW_MODELS = 20


def _clamp(value: Any, low: int, high: int, default: int) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) and low <= value <= high else default


@dataclass
class HealthSettings:
    """Thresholds and section switches every administrator shares."""

    battery_high_days: int = 14
    battery_medium_days: int = 60
    battery_empty_level: int = 10
    offline_grace_minutes: int = 60
    automation_idle_days: int = 90  # 0 turns the idle check off
    database_window_days: int = 1
    sections: dict[str, bool] = field(default_factory=lambda: {name: name not in _SECTIONS_OFF_BY_DEFAULT
                                                               for name in SECTIONS})
    # The Security Checkup: its sections run only while this is on.
    security_enabled: bool = True
    # The Health agent's provider account and model, for the agent, the scan summary and model
    # judgement; empty means the Agent Chat account and model the administrator is using.
    instance_id: str = ""
    model: str = ""

    @classmethod
    def from_dict(cls, raw: object) -> HealthSettings:
        data = raw if isinstance(raw, Mapping) else {}
        default = cls()
        sections = data.get("sections")
        return cls(
            battery_high_days=_clamp(data.get("battery_high_days"), 1, 365, default.battery_high_days),
            battery_medium_days=_clamp(data.get("battery_medium_days"), 1, 730, default.battery_medium_days),
            battery_empty_level=_clamp(data.get("battery_empty_level"), 0, 50, default.battery_empty_level),
            offline_grace_minutes=_clamp(data.get("offline_grace_minutes"), 5, 10080, default.offline_grace_minutes),
            automation_idle_days=_clamp(data.get("automation_idle_days"), 0, 3650, default.automation_idle_days),
            database_window_days=7 if data.get("database_window_days") == 7 else default.database_window_days,
            # Only a stored true turns on a section that starts off, and only a stored false turns one off.
            sections={name: ((sections[name] is True) if name in _SECTIONS_OFF_BY_DEFAULT else sections[name] is not False)
                      if isinstance(sections, Mapping) and name in sections else name not in _SECTIONS_OFF_BY_DEFAULT
                      for name in SECTIONS},
            security_enabled=data.get("security_enabled", True) is not False,
            instance_id=_text(data.get("instance_id")),
            model=_text(data.get("model")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def section_on(settings: HealthSettings, name: str) -> bool:
    """Whether a section runs: its own switch, and the Security Checkup's switch for its sections."""
    return bool(settings.sections.get(name, True)) and (name not in SECURITY_SECTIONS or settings.security_enabled)


def _text(value: object) -> str:
    return value.strip()[:200] if isinstance(value, str) else ""


def _string_list(value: object, limit: int) -> list[str]:
    return [item for item in value if isinstance(item, str) and item][:limit] if isinstance(value, list) else []


def _exclusions(raw: object) -> dict[str, list[str]]:
    """Each kind's ids, deduplicated and sorted; a pattern that is not an entity ID pattern is dropped."""
    data = raw if isinstance(raw, Mapping) else {}
    out = {kind: sorted(set(_string_list(data.get(kind), _MAX_EXCLUSIONS))) for kind in EXCLUSION_KINDS}
    out["patterns"] = [item for item in out["patterns"]
                       if len(item) <= _MAX_PATTERN_CHARS and ENTITY_PATTERN.fullmatch(item)]
    return out


def _ignores(raw: object) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in raw if isinstance(raw, list) else []:
        if (isinstance(item, Mapping) and isinstance(item.get("ref"), str)
                and item.get("mode") in IGNORE_MODES and len(out) < _MAX_IGNORES):
            out[item["ref"]] = {key: item.get(key) for key in ("ref", "mode", "fingerprint", "by", "at", "until")}
    return out


def _verdicts(raw: object) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for item in raw if isinstance(raw, list) else []:
        if (isinstance(item, Mapping) and isinstance(item.get("ref"), str)
                and item.get("verdict") in ("expected", "real") and len(out) < _MAX_IGNORES):
            out[item["ref"]] = {key: item.get(key) for key in ("ref", "verdict", "by", "at")}
    return out


def _mapping(raw: object, limit: int) -> dict[str, Any]:
    if not isinstance(raw, Mapping):
        return {}
    return {key: value for key, value in list(raw.items())[:limit] if isinstance(key, str)}


def _mesh_maps(raw: object) -> dict[str, dict[str, Any]]:
    """Kept Zigbee maps by backend: when taken, nodes and links as the approved scan projected them."""
    out: dict[str, dict[str, Any]] = {}
    for backend, item in (raw.items() if isinstance(raw, Mapping) else ()):
        if (backend in ("z2m", "zha") and isinstance(item, Mapping) and isinstance(item.get("at"), str)
                and isinstance(item.get("nodes"), list) and isinstance(item.get("links"), list)):
            out[backend] = {"at": item["at"], "nodes": [node for node in item["nodes"] if isinstance(node, dict)][:_MAX_MAP_NODES],
                            "links": [link for link in item["links"] if isinstance(link, dict)][:_MAX_MAP_LINKS],
                            "partial": item.get("partial") is True}
    return out


def _signin_places(raw: object) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for user_id, places in _mapping(raw, _MAX_USERS).items():
        if isinstance(places, Mapping):
            out[str(user_id)] = {str(address): str(seen) for address, seen in list(places.items())[:_MAX_PLACES]
                                 if isinstance(seen, str)}
    return out


def _failure(raw: object) -> dict[str, str] | None:
    if isinstance(raw, Mapping) and isinstance(raw.get("reason"), str) and isinstance(raw.get("at"), str):
        detail = raw.get("detail")
        return {"reason": raw["reason"][:40], "at": raw["at"][:40],
                **({"detail": detail[:300]} if isinstance(detail, str) and detail else {})}
    return None


def _grants(raw: object) -> list[dict[str, Any]]:
    keep = ("id", "access_key_hash", "created_by", "created_at", "consented_at", "expires_at")
    return [{key: item[key] for key in keep} for item in raw if isinstance(item, Mapping)
            and all(isinstance(item.get(key), str) for key in keep)] if isinstance(raw, list) else []


class HealthStore:
    """In-memory Health state saved whole; a None store keeps it in memory only."""

    def __init__(self, store: DurableStore | None = None) -> None:
        self._store = store
        self.lock = asyncio.Lock()
        # How many times the record was wiped in this process, so work started before a wipe writes nothing back.
        self.wipes = 0
        self.settings = HealthSettings()
        self.exclusions: dict[str, list[str]] = _exclusions(None)
        self.ignores: dict[str, dict[str, Any]] = {}
        # An administrator's verdict over the model's, by finding ref, kept while the finding lasts.
        self.verdicts: dict[str, dict[str, Any]] = {}
        # Release-note scores by "entity_id|version", and first-seen-pending times by the same key.
        self.update_reviews: dict[str, Any] = {}
        # Backward-incompatible changes of Core release posts read by the outside lookups, by series.
        self.release_changes: dict[str, Any] = {}
        # The month of the location databases kept in the cache folder, and when a download was last tried.
        self.geo: dict[str, Any] = {}
        self.first_seen: dict[str, str] = {}
        self.scans: list[dict[str, Any]] = []
        # Why the newest scan did not finish, and when: kept until a scan finishes or results are cleared.
        self.failure: dict[str, str] | None = None
        # How long the last finished model review took, by "account|model", to say how far a running one is.
        self.review_seconds: dict[str, float] = {}
        self.grants: list[dict[str, Any]] = []
        # The Zigbee map an approved topology scan returned, by backend, judged until it is old.
        self.mesh_maps: dict[str, dict[str, Any]] = {}
        # Public addresses each user signed in from, with when each was last seen; kept 90 days.
        self.signin_places: dict[str, dict[str, str]] = {}
        # Whether a checkup has already learned the sign-in places; after it, any new one is reported.
        self.signin_learned = False
        # The users and administrators the last Security Checkup saw, to tell what changed since.
        self.security_users: dict[str, dict[str, Any]] = {}
        # Findings an approved fix changed in a way only a restart loads (a reinstalled integration), and the
        # administrator whose access re-checks them once Home Assistant has started again: {user_id, refs}.
        self.recheck_after_restart: dict[str, Any] = {}

    async def async_load(self) -> None:
        if self._store is None:
            return
        try:
            raw = await self._store.async_load()
        except Exception:  # an unreadable record must not block setup
            _LOGGER.exception("Could not load the Health record; starting without it")
            return
        data = raw if isinstance(raw, Mapping) else {}
        self.settings = HealthSettings.from_dict(data.get("settings"))
        self.exclusions = _exclusions(data.get("exclusions"))
        self.ignores = _ignores(data.get("ignores"))
        self.verdicts = _verdicts(data.get("verdicts"))
        self.update_reviews = _mapping(data.get("update_reviews"), _MAX_REVIEWS)
        self.release_changes = {key: value for key, value in _mapping(data.get("release_changes"), 24).items()
                                if isinstance(value, list)}
        self.geo = {key: value for key, value in _mapping(data.get("geo"), 4).items()
                    if key in ("month", "tried") and isinstance(value, str)}
        # The newest are kept: a scan adds each key at the end, and keeping the oldest would start every
        # newer one over at each restart once there are more than the limit.
        seen = data.get("first_seen")
        newest = dict(list(seen.items())[-_MAX_REVIEWS:]) if isinstance(seen, Mapping) else {}
        self.first_seen = {key: value for key, value in newest.items() if isinstance(key, str) and isinstance(value, str)}
        scans = data.get("scans")
        self.scans = [scan for scan in scans if isinstance(scan, dict)][-_KEPT_SCANS:] if isinstance(scans, list) else []
        self.failure = _failure(data.get("failure"))
        self.review_seconds = {key: float(value) for key, value in _mapping(data.get("review_seconds"), _MAX_REVIEW_MODELS).items()
                               if isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value < 86400}
        self.grants = _grants(data.get("grants"))
        self.mesh_maps = _mesh_maps(data.get("mesh_maps"))
        self.signin_places = _signin_places(data.get("signin_places"))
        self.signin_learned = data.get("signin_learned") is True
        self.security_users = {key: value for key, value in _mapping(data.get("security_users"), _MAX_USERS).items()
                               if isinstance(value, dict)}
        recheck = data.get("recheck_after_restart")
        refs = recheck.get("refs") if isinstance(recheck, Mapping) else None
        self.recheck_after_restart = ({"user_id": recheck["user_id"], "refs": [ref for ref in refs if isinstance(ref, str)][:_MAX_REVIEWS]}
                                      if isinstance(recheck, Mapping) and isinstance(refs, list) and isinstance(recheck.get("user_id"), str) else {})

    def _payload(self) -> dict[str, Any]:
        """The saved record; trims ``first_seen`` to the newest entries, as loading does, so it stays bounded between restarts."""
        if len(self.first_seen) > _MAX_REVIEWS:
            self.first_seen = dict(list(self.first_seen.items())[-_MAX_REVIEWS:])
        return {
            "settings": self.settings.to_dict(),
            "exclusions": self.exclusions,
            "ignores": list(self.ignores.values()),
            "verdicts": list(self.verdicts.values()),
            "update_reviews": self.update_reviews,
            "release_changes": self.release_changes,
            "geo": self.geo,
            "first_seen": self.first_seen,
            "scans": self.scans[-_KEPT_SCANS:],
            "failure": self.failure,
            "review_seconds": self.review_seconds,
            "grants": self.grants,
            "mesh_maps": self.mesh_maps,
            "signin_places": self.signin_places,
            "signin_learned": self.signin_learned,
            "security_users": self.security_users,
            "recheck_after_restart": self.recheck_after_restart,
        }

    async def async_save(self) -> None:
        """Persist everything. Caller holds ``lock``."""
        if self._store is not None:
            await self._store.async_save(self._payload())

    def save_at_final_write(self) -> None:
        """Persist everything at Home Assistant's final write, for a note no durable claim rests on.

        A Health record is a write barrier, so ``async_save`` is refused while Home Assistant
        stops. Caller holds ``lock``.
        """
        if self._store is not None:
            payload = self._payload()
            self._store.async_delay_save(lambda: payload)

    def add_scan(self, scan: dict[str, Any]) -> None:
        self.scans = [*self.scans, scan][-_KEPT_SCANS:]
        self.failure = None
        refs = {item.get("ref") for item in scan.get("findings", [])}
        self.verdicts = {ref: item for ref, item in self.verdicts.items() if ref in refs}

    @property
    def last_scan(self) -> dict[str, Any] | None:
        return self.scans[-1] if self.scans else None

    def keep_mesh_map(self, backend: str, taken: str, topology: Mapping[str, Any]) -> bool:
        """Keep the map an approved scan returned; False when it is not a map. Caller holds ``lock``."""
        kept = _mesh_maps({backend: {"at": taken, "nodes": topology.get("nodes"), "links": topology.get("links"),
                                     "partial": topology.get("partial")}})
        if backend not in kept:
            return False
        self.mesh_maps[backend] = kept[backend]
        return True

    def set_exclusions(self, raw: object) -> None:
        self.exclusions = _exclusions(raw)

    def forget_places(self, user_id: str | None = None, address: str | None = None) -> int:
        """Forget remembered sign-in places: one address of a user, all of a user's, or everyone's.

        A forgotten address is reported again at the next checkup while a session still uses it.
        Forgetting everyone's also restarts learning, so the next checkup learns the places again
        instead of reporting every session. Returns how many addresses were forgotten.
        """
        if user_id is None:
            count = sum(len(places) for places in self.signin_places.values())
            self.signin_places, self.signin_learned = {}, False
            return count
        places = self.signin_places.get(user_id) or {}
        if address is None:
            self.signin_places.pop(user_id, None)
            return len(places)
        return 1 if places.pop(address, None) is not None else 0

    async def async_end_grants(self) -> None:
        """End every administrator's Health access, and the re-check it would run; everything else stays."""
        async with self.lock:
            self.grants, self.recheck_after_restart = [], {}
            await self.async_save()

    async def async_wipe(self) -> None:
        async with self.lock:
            self.wipes += 1
            fresh = HealthStore()
            for item in fields(HealthSettings):
                setattr(self.settings, item.name, getattr(fresh.settings, item.name))
            self.exclusions, self.ignores, self.verdicts = fresh.exclusions, {}, {}
            self.update_reviews, self.first_seen, self.scans, self.grants = {}, {}, [], []
            self.failure = None
            self.release_changes, self.geo = {}, {}
            self.mesh_maps, self.signin_places, self.security_users = {}, {}, {}
            self.signin_learned = False
            self.recheck_after_restart = {}
            await self.async_save()
