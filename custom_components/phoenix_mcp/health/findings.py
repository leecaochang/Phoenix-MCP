"""One finding: a ranked, fixable-or-manual problem about one object, as stored and served.

A finding's ``ref`` is a keyed hash of where it was found and what it is about, so it stays
the same across scans while the problem lasts and cannot be guessed. Its ``fingerprint``
changes when the problem changes, which is what "ignore until it changes" compares.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
from typing import Any

from ..helpers import keyed_hash

SEVERITIES = ("high", "medium", "low")
# Why a finding has no fix in Phoenix. Codes, so a later fix kind can claim exactly its rows.
MANUAL_REASONS = frozenset({
    "device_visit", "replace_battery", "charge_battery", "charge_or_replace_battery", "yaml_edit", "sign_in", "remove_in_ha", "free_space",
    "open_in_ha", "battery_too_low_for_firmware", "no_fix", "check_backups", "zigbee2mqtt_setting",
    "check_zigbee2mqtt", "backup_set_up", "backup_turn_on", "backup_check_schedule", "backup_see_failure",
    "backup_location_offline", "backup_store_elsewhere", "delete_crash_log",
    "screen_own_user", "mqtt_own_user", "move_www_files", "move_unused_www_files",
    "check_for_alarm", "check_for_smoke", "check_for_gas", "check_tamper", "clear_jam", "check_alarm_panel", "turn_off_siren", "clear_device_error",
    "check_reported_parts",
})
# Counts that grow by themselves are not a change "ignore until it changes" wakes for: how long a
# problem has lasted, and the files an integration keeps adding to a www folder.
_AGE_PARAMS = frozenset({"hours", "days", "file_count"})
# Evidence that is what the problem is about, not a reading of it: a different list is a different problem.
_IDENTITY_EVIDENCE = ("missing_entities", "failing_parts")
# Below this many hours a duration reads in hours, from it in whole days, as the panel writes it.
DAYS_FROM_HOURS = 72


def duration_words(hours: float) -> str:
    """How long, in the words the panel uses: minutes under an hour (at least one), hours under 72, then whole days."""
    if hours < 1:
        count, unit = max(1, int(hours * 60)), "minute"
    elif hours < DAYS_FROM_HOURS:
        count, unit = int(hours), "hour"
    else:
        count, unit = int(hours // 24), "day"
    return f"{count} {unit}{'' if count == 1 else 's'}"


def model_params(params: dict[str, Any]) -> dict[str, Any]:
    """A finding's params for a model to read: ``hours`` becomes ``duration`` in words, so a reason
    never says "239 hours", and the whole ``days`` beside it goes, since it says the same less exactly."""
    hours = params.get("hours")
    if isinstance(hours, bool) or not isinstance(hours, (int, float)):
        return dict(params)
    out = {key: value for key, value in params.items() if key not in ("hours", "days")}
    out["duration"] = duration_words(hours)
    return out


@dataclass
class Finding:
    """A problem found by one section; JSON-shaped so the scan stores it as it is."""

    section: str
    problem: str
    severity: str
    object_kind: str
    object_id: str
    name: str
    params: dict[str, Any] = field(default_factory=dict)
    area: str | None = None
    since: str | None = None
    evidence: dict[str, Any] = field(default_factory=dict)
    fix: dict[str, Any] | None = None
    manual: str | None = None
    # Never handed to the agent or the model: MESA Prohibited objects.
    agent_hidden: bool = False
    affects: list[str] = field(default_factory=list)
    # The device id of each name in ``affects``, in the same order, so the panel can link each one.
    affects_ids: list[str] = field(default_factory=list)
    # Text as Home Assistant holds it, for the administrator's panel only: ``name``, a ``description``, and
    # ``evidence`` fields whose stored copy is scrubbed (a repair's or notice's paths, hidden entities and
    # secrets). Never handed to the agent or a model, which read ``name`` and ``evidence``, scrubbed and bounded.
    panel: dict[str, Any] = field(default_factory=dict)
    ref: str = ""
    fingerprint: str = ""

    def seal(self) -> Finding:
        """Fill ``ref`` and ``fingerprint`` once the finding is complete."""
        identity = f"{self.section}\0{self.object_kind}\0{self.object_id}\0{self.problem}".encode()
        self.ref = "hf_" + keyed_hash(identity)[:20]
        params = {key: value for key, value in self.params.items() if key not in _AGE_PARAMS}
        named = {key: self.evidence[key] for key in _IDENTITY_EVIDENCE if key in self.evidence}
        change = json.dumps([self.severity, params, self.fix and self.fix.get("target"), *([named] if named else [])],
                            sort_keys=True, default=str).encode()
        self.fingerprint = keyed_hash(change)[:16]
        return self

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
