"""How long a problem has lasted, and the details a crash or a problem sensor carries.

A restart resets an entity's last_changed, so a problem sensor's time comes from its recorded
run of "on"; a crash names its error, when the newest dump was written and the crashing
thread's frames; a problem sensor names its integration and its device's other readings, never
an excluded one; a growing age is not a change that wakes an "ignore until it changes", and a
different list of missing entities is. The first-seen times stay bounded when saved.
"""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health import store as store_module
from custom_components.phoenix_mcp.health.findings import Finding
from custom_components.phoenix_mcp.health.store import HealthStore


def test_a_reported_state_holds_since_its_run_began_not_since_the_last_restart():
    now = utcnow()
    at = [now - timedelta(days=days) for days in (6, 5, 2, 1)]
    restart = now - timedelta(minutes=10)
    rows = [(at[0], "off"), (at[1], "on"), (at[2], "on"), (at[3], "unavailable"), (restart, "on")]
    # The restart's own "on" row and a spell it could not be read do not break the run.
    assert sections._state_since(rows, "on", restart) == at[1]
    # With no recorded history it is the live state's own time.
    assert sections._state_since([], "on", restart) == restart
    # A run that began after an "off" starts at that run.
    assert sections._state_since([(at[0], "on"), (at[1], "off"), (at[2], "on")], "on", restart) == at[2]
    # Any state, not only "on": a lock jammed since day 5, which locked fine before.
    jammed = [(at[0], "locked"), (at[1], "jammed"), (at[3], "unknown"), (restart, "jammed")]
    assert sections._state_since(jammed, "jammed", restart) == at[1]
    # Another state between two runs ends the older one.
    assert sections._state_since([(at[0], "opening"), (at[1], "open"), (at[2], "opening")], "opening", restart) == at[2]


def _fault(text: str, written=None, total=1) -> dict:
    source = {"written": written.isoformat()} if written is not None else {}
    return {"crash_recorded": True, "total": total, "source": source, "entries": [{"text": text}]}


_DUMP = (
    "Fatal Python error: Segmentation fault\n\n"
    "Thread <thread> [SyncWorker_8] (most recent call first):\n"
    '  File "concurrent/futures/thread.py", line 116 in _worker\n\n'
    "Current thread <thread> [python3] (most recent call first):\n"
    '  File "homeassistant/util/dt.py", line 234 in parse_datetime\n'
    '  File "homeassistant/util/dt.py", line 171 in as_timestamp\n\n'
    "Current thread's C stack trace (most recent call first):\n"
    "  <cannot get C stack on this system>\n"
)


def test_a_crash_names_its_error_its_time_and_where_it_crashed():
    now = utcnow()
    ctx = SimpleNamespace(now=now)
    recent = sections._crash(ctx, _fault(_DUMP, now - timedelta(hours=3), total=2))
    assert recent.params["error"] == "Segmentation fault" and recent.params["count"] == 2
    assert recent.params["written"] == (now - timedelta(hours=3)).isoformat()
    assert recent.evidence["frames"] == ['File "homeassistant/util/dt.py", line 234 in parse_datetime',
                                         'File "homeassistant/util/dt.py", line 171 in as_timestamp']
    assert recent.severity == "high" and recent.manual == "delete_crash_log"
    # Home Assistant keeps old dumps until the file is deleted: one over a week old is Medium.
    assert sections._crash(ctx, _fault(_DUMP, now - timedelta(days=14))).severity == "medium"
    # A dump the reader could not parse still reports the crash, without invented details.
    bare = sections._crash(ctx, {"crash_recorded": True, "entries": []})
    assert bare.severity == "high" and bare.params == {"error": None, "count": 1} and bare.evidence == {}


def test_a_growing_age_does_not_change_the_fingerprint_but_a_new_severity_does():
    def sealed(severity: str, **params) -> str:
        return Finding("devices", "device_offline", severity, "device", "dev1", "Hub", params=params).seal().fingerprint

    assert sealed("medium", hours=2) == sealed("medium", hours=40)
    assert sealed("low", days=3, latest="1.1") == sealed("low", days=90, latest="1.1")
    assert sealed("medium", hours=2) != sealed("high", hours=2)
    assert sealed("low", days=3, latest="1.1") != sealed("low", days=3, latest="1.2")


def test_a_different_missing_entity_is_a_change_even_at_the_same_count():
    def sealed(missing: list[str], severity: str = "medium") -> str:
        return Finding("references", "references_broken", severity, "automation", "a1", "Lights",
                       params={"count": len(missing)}, evidence={"missing_entities": missing}).seal().fingerprint

    assert sealed(["light.old"]) == sealed(["light.old"])
    assert sealed(["light.old"]) != sealed(["light.other"])
    # A finding without the list seals as before, so other ignores stay as they were.
    plain = Finding("devices", "device_offline", "medium", "device", "dev1", "Hub", params={"x": 1}).seal().fingerprint
    assert plain == Finding("devices", "device_offline", "medium", "device", "dev1", "Hub", params={"x": 1},
                            evidence={"entities": ["light.a"]}).seal().fingerprint


async def test_an_update_offered_today_carries_its_age_in_hours(hass):
    """A version first seen 20 minutes ago is 0 whole days old; its exact age lets the panel say minutes."""
    from unittest.mock import MagicMock

    from custom_components.phoenix_mcp.health.context import ScanContext
    from custom_components.phoenix_mcp.health.store import HealthSettings

    now = utcnow()
    hass.states.async_set("update.core_firmware", "on", {"latest_version": "v3.4.6", "installed_version": "v3.4.5",
                                                          "title": "Core firmware"})
    store = SimpleNamespace(first_seen={"update.core_firmware|v3.4.6": (now - timedelta(minutes=20)).isoformat()})
    ctx = ScanContext(hass, SimpleNamespace(health_store=store), MagicMock(), HealthSettings(), {}, frozenset(), now)
    ctx.states = lambda domain=None: [hass.states.get("update.core_firmware")]
    [finding] = await sections.updates(ctx)
    assert finding.params["days"] == 0 and abs(finding.params["hours"] - 1 / 3) < 0.01


def test_a_battery_empty_within_a_day_carries_its_hours():
    assert sections._empty_in(0.25) == {"days": 0, "hours": 6.0}
    assert sections._empty_in(9.6) == {"days": 10, "hours": 230.4}


def test_first_seen_times_stay_bounded_between_restarts():
    # A scan adds keys as it goes; saving keeps the newest ones, the same rule loading applies.
    store = HealthStore()
    limit = store_module._MAX_REVIEWS
    store.first_seen = {f"entry|{index}|setup_error": "2026-01-01T00:00:00+00:00" for index in range(limit + 20)}
    saved = store._payload()["first_seen"]
    assert len(saved) == limit and "entry|19|setup_error" not in saved and f"entry|{limit + 19}|setup_error" in saved
    assert store.first_seen == saved
