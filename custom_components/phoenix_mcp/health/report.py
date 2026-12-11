"""The report the panel shows: the last scan with ignores applied and New or Resolved marked.

New and Resolved come only from sections checked in both scans, so a cancelled or turned-off
section never makes its findings look resolved.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from ..time_text import parse_datetime
from .fixes import FIX_KINDS, manual_step
from .language import scan_language
from .store import HealthStore
from .triage import effective

_CHECKED = "scanned"


def is_ignored(finding: dict[str, Any], ignore: dict[str, Any] | None, now: datetime) -> bool:
    """Whether an administrator's ignore still hides the finding: always, until its end date, or until it changes."""
    if ignore is None:
        return False
    mode = ignore.get("mode")
    if mode == "always":
        return True
    if mode == "seven_days":
        until = parse_datetime(str(ignore.get("until") or ""))
        return until is not None and until > now
    return ignore.get("fingerprint") == finding.get("fingerprint")


def _checked_sections(scan: dict[str, Any] | None) -> set[str]:
    return {name for name, cover in ((scan or {}).get("coverage") or {}).items() if cover.get("status") == _CHECKED}


def build_report(store: HealthStore, now: datetime) -> dict[str, Any]:
    """The last scan as the panel shows it; a home never scanned gives an empty report."""
    scan = store.last_scan
    if scan is None:
        return {"scan": None, "findings": [], "resolved": [], "failure": store.failure,
                "settings": store.settings.to_dict()}
    previous = store.scans[-2] if len(store.scans) > 1 else None
    both = _checked_sections(scan) & _checked_sections(previous)
    before = {item.get("ref"): item for item in (previous or {}).get("findings", [])}
    findings = []
    high = 0
    for item in scan.get("findings", []):
        ignore = store.ignores.get(str(item.get("ref")))
        row = {key: value for key, value in item.items() if key != "fingerprint"}
        row["ignored"] = is_ignored(item, ignore, now)
        if ignore is not None:
            row["ignore"] = {key: ignore.get(key) for key in ("mode", "by", "at", "until")}
        row["new"] = previous is not None and item.get("section") in both and item.get("ref") not in before
        if isinstance(row.get("fix"), dict) and row["fix"].get("kind") not in FIX_KINDS:
            # A repair the edition that scanned had and this one does not.
            row["fix"], row["manual"] = None, manual_step(item)
        row["fixable"] = bool(row.get("fix")) and not item.get("agent_hidden")
        override = store.verdicts.get(str(item.get("ref")))
        verdict, severity = effective(item, override)
        row["severity"] = severity
        if severity != item.get("severity"):
            row["rule_severity"] = item.get("severity")
        if verdict is not None:
            row["verdict"] = verdict
            row["verdict_by"] = "admin" if override is not None else (scan.get("triage") or {}).get("by")
        if (not row["ignored"] and severity == "high" and verdict != "expected"
                and item.get("status") != "fixed"):
            high += 1
        findings.append(row)
    now_refs = {item.get("ref") for item in scan.get("findings", [])}
    # A resolved finding by the name the panel showed for it, which a repair or notice keeps whole.
    resolved = [{"ref": ref, "section": item.get("section"), "name": (item.get("panel") or {}).get("name") or item.get("name"),
                 "problem": item.get("problem")}
                for ref, item in before.items() if item.get("section") in both and ref not in now_refs]
    header = {key: scan.get(key) for key in ("id", "started_at", "finished_at", "started_by", "cancelled",
                                              "coverage", "excluded", "triage", "control_review")}
    header["language"] = scan_language(scan)
    summary = scan.get("summary")
    return {"scan": header, "summary": summary, "findings": findings, "resolved": resolved, "high": high,
            "failure": store.failure, "settings": store.settings.to_dict()}
