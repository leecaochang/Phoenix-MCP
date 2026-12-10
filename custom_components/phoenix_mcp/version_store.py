"""Configuration version history store.

Immutable before and after snapshots of agent-driven changes to ``ALL_VERSIONED_RESOURCE_TYPES``,
with admin-only rollback, captured once at the executor. Stored in ``phoenix_mcp_versions``,
keeping the newest ``MAX_VERSIONS_PER_RESOURCE`` per resource. Records stay raw, as a rollback
must round-trip the exact config.
"""

from __future__ import annotations

import copy
import logging
import uuid
from dataclasses import asdict, dataclass

from homeassistant.helpers.storage import Store
from homeassistant.util.dt import utcnow

from .durable_storage import DurableStorageError
from .edition import ALL_VERSIONED_RESOURCE_TYPES

from .access_key_schema import normalize_access_key_fields
from .const import (
    MAX_VERSIONS_PER_RESOURCE,
    VERSION_STORAGE_VERSION,
)

_LOGGER = logging.getLogger(__name__)

VALID_ACTIONS = frozenset({"create", "edit", "delete", "rollback"})


@dataclass
class VersionRecord:
    """One immutable snapshot of a configuration change.

    ``before`` is None for a create; ``after`` is None for a delete. Configs are
    held raw so a rollback can re-apply the exact payload.
    """

    id: str
    resource_type: str
    resource_id: str
    alias: str | None
    action: str
    before: dict | None
    after: dict | None
    access_key_id: str | None
    access_key_name: str | None
    request_id: str | None
    approved_by_user_id: str | None
    timestamp: str
    # One-line description of what changed (e.g. "25 cards (was 24)" or
    # "changed: name, area_id"), computed at capture time. None shows no summary.
    summary: str | None = None
    # Catalog key + params that produced `summary`, so the Changes tab can render
    # it in the operator's language. The English summary stays authoritative and
    # is what a record without a key shows.
    summary_key: str | None = None
    summary_params: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "VersionRecord":

        raw = normalize_access_key_fields(raw)
        return cls(
            id=raw["id"],
            resource_type=raw["resource_type"],
            resource_id=raw["resource_id"],
            alias=raw.get("alias"),
            action=raw["action"],
            before=raw.get("before"),
            after=raw.get("after"),
            access_key_id=raw.get("access_key_id"),
            access_key_name=raw.get("access_key_name"),
            request_id=raw.get("request_id"),
            approved_by_user_id=raw.get("approved_by_user_id"),
            timestamp=raw["timestamp"],
            summary=raw.get("summary"),
            summary_key=raw.get("summary_key"),
            summary_params=raw.get("summary_params"),
        )


class VersionStore:
    """In-memory version history with optional persistence to an HA Store.

    With a Store, every mutation is persisted immediately (config changes are
    low-frequency, so there is no flush cycle); without one, history is in memory
    only.
    """

    def __init__(self, store: Store | None = None) -> None:
        self._versions: list[VersionRecord] = []
        self._store = store

    async def record(
        self,
        *,
        resource_type: str,
        resource_id: str,
        action: str,
        before: dict | None,
        after: dict | None,
        alias: str | None = None,
        access_key_id: str | None = None,
        access_key_name: str | None = None,
        request_id: str | None = None,
        approved_by_user_id: str | None = None,
        summary: str | None = None,
        summary_key: str | None = None,
        summary_params: dict | None = None,
        persist: bool = True,
    ) -> VersionRecord:
        """Append a version record, evict beyond the per-resource cap, and persist.

        Returns the created record. Raises ValueError for an unknown resource type
        or action so a miswired call site fails loudly rather than storing junk.
        ``persist=False`` leaves the save to a caller recording several at once.
        """
        if resource_type not in ALL_VERSIONED_RESOURCE_TYPES:
            raise ValueError(f"unknown resource_type: {resource_type!r}")
        if action not in VALID_ACTIONS:
            raise ValueError(f"unknown action: {action!r}")
        record = VersionRecord(
            id=uuid.uuid4().hex,
            resource_type=resource_type,
            resource_id=resource_id,
            alias=alias,
            action=action,
            # Deep-copy so a later mutation of the caller's config cannot
            # rewrite stored history: snapshots are immutable.
            before=copy.deepcopy(before),
            after=copy.deepcopy(after),
            access_key_id=access_key_id,
            access_key_name=access_key_name,
            request_id=request_id,
            approved_by_user_id=approved_by_user_id,
            timestamp=utcnow().isoformat(),
            summary=summary,
            summary_key=summary_key,
            summary_params=summary_params,
        )
        self._versions.append(record)
        self._evict(resource_type, resource_id)
        if persist:
            await self.async_save()
        return record

    def _evict(self, resource_type: str, resource_id: str) -> None:
        """Drop the oldest records for one resource beyond the retention cap.

        The cap is per resource, so a busy resource cannot evict another's history.
        """
        matching = [
            i for i, r in enumerate(self._versions)
            if r.resource_type == resource_type and r.resource_id == resource_id
        ]
        overflow = len(matching) - MAX_VERSIONS_PER_RESOURCE
        if overflow <= 0:
            return
        # matching is in insertion (oldest-first) order; drop the oldest overflow.
        drop = set(matching[:overflow])
        self._versions = [r for i, r in enumerate(self._versions) if i not in drop]

    async def async_rename_resource(self, resource_type: str, old_id: str, new_id: str) -> int:
        """Move one resource's records to its new id, so a rename keeps one history.

        Records the item had under its old id join any already under the new id,
        and the retention cap applies to the joined history. Returns how many moved.
        """
        moved = 0
        for r in self._versions:
            if r.resource_type == resource_type and r.resource_id == old_id:
                r.resource_id = new_id
                moved += 1
        if moved:
            self._evict(resource_type, new_id)
            try:
                await self.async_save()
            except DurableStorageError:
                # The move stays in memory; the next save writes it.
                _LOGGER.error("Version history for renamed %s %s could not be saved", resource_type, new_id)
        return moved

    def list_for(self, resource_type: str, resource_id: str) -> list[VersionRecord]:
        """Return one resource's versions, newest first."""
        return [
            r for r in reversed(self._versions)
            if r.resource_type == resource_type and r.resource_id == resource_id
        ]

    def list_recent(self, limit: int = 50, offset: int = 0) -> list[VersionRecord]:
        """Return the most recent versions across all resources, newest first."""
        recent = list(reversed(self._versions))
        return recent[offset:offset + limit] if limit >= 0 else recent[offset:]

    def count_recent(self) -> int:
        """Return the total number of records across all resources."""
        return len(self._versions)

    def get(self, version_id: str) -> VersionRecord | None:
        """Return a single record by id, or None if no record has that id."""
        return next((r for r in self._versions if r.id == version_id), None)

    async def async_save(self) -> None:
        """Persist the full history. No-op when no store is configured.

        Raises DurableStorageError when the store could not write it, so a write can say so.
        """
        if self._store is None:
            return
        await self._store.async_save({
            "version": VERSION_STORAGE_VERSION,
            "versions": [r.to_dict() for r in self._versions],
        })

    async def async_load(self) -> None:
        """Populate the history from storage. No-op when no store is configured.

        A storage-version mismatch or a file of the wrong shape discards the on-disk
        history; individual corrupt records are skipped with a warning.
        """
        if self._store is None:
            return
        raw = await self._store.async_load()
        if not raw:
            return
        if not isinstance(raw, dict) or not isinstance(raw.get("versions", []), list):
            _LOGGER.warning("Version storage has the wrong shape; discarding on-disk history")
            return
        raw_version = raw.get("version")
        if raw_version != VERSION_STORAGE_VERSION:
            _LOGGER.warning(
                "Version storage version mismatch (got %s, expected %s); discarding on-disk history",
                raw_version, VERSION_STORAGE_VERSION,
            )
            return
        for r in raw.get("versions", []):
            try:
                self._versions.append(VersionRecord.from_dict(r))
            except (KeyError, TypeError, ValueError) as exc:
                _LOGGER.warning("Skipping corrupt version record: %s", exc)

    async def async_wipe(self) -> None:
        """Clear all history from memory and write an empty snapshot to disk."""
        self._versions.clear()
        if self._store is None:
            return
        try:
            await self._store.async_save({
                "version": VERSION_STORAGE_VERSION,
                "versions": [],
            })
        except DurableStorageError:
            # The file still holds the history, so the caller must not report it gone.
            _LOGGER.error("The cleared version history could not be saved")
            raise

    def __len__(self) -> int:
        return len(self._versions)
