"""An administrator's audit row shows every change, stays valid JSON and follows the log's privacy settings.

Covers edits past the shortened part of a long text or list, rows whose scrubbed form is longer
than the values they were built from, and the Log client IP and Log entity IDs settings applied
to the values the payload builders record.
"""

from __future__ import annotations

import json

from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.admin.audit_payload import action, changes
from custom_components.phoenix_mcp.audit import MAX_AUDIT_PAYLOAD_BYTES, AuditLog

NOTES_BEFORE = "Use the porch light for arrivals. " * 12


def _stored(payload: dict, **settings) -> str:
    log = AuditLog()
    log.record(request_id="r", access_key_id="admin", access_key_name="admin:u", method="PATCH", resource="/x",
               outcome="allowed", client_ip="", settings=GlobalSettings(**settings), payload=payload)
    [row] = log.query()
    return row.payload


def test_an_edit_to_the_tail_of_long_notes_is_recorded():
    after = NOTES_BEFORE + "Also unlock the front door on request."
    leaf = changes({"notes": NOTES_BEFORE}, {"notes": after})["changed"]["notes"]
    assert "Also unlock" in leaf["to"] and leaf["from"] != leaf["to"]


def test_an_edit_in_the_middle_of_long_notes_shows_where_it_differs():
    after = NOTES_BEFORE[:300] + "X" + NOTES_BEFORE[301:]
    leaf = changes({"notes": NOTES_BEFORE}, {"notes": after})["changed"]["notes"]
    assert leaf["from"] != leaf["to"] and "X" in leaf["to"] and leaf["to"].startswith("...")
    assert len(leaf["to"]) < 300


def test_a_change_past_the_50th_item_of_a_list_is_recorded():
    before = {"languages": [f"l{i}" for i in range(60)]}
    after = {"languages": [f"l{i}" for i in range(59)] + ["changed"]}
    assert changes(before, after)["changed"] == {"languages": {"added": ["changed"], "removed": ["l59"]}}


def test_a_reorder_past_the_shown_items_is_marked_as_a_change():
    before = {"order": [{"n": i} for i in range(60)]}
    after = {"order": [{"n": i} for i in range(58)] + [{"n": 59}, {"n": 58}]}
    leaf = changes(before, after)["changed"]["order"]
    assert leaf["differs_past_shown"] is True


def test_false_and_zero_are_different_values():
    assert changes({"flag": False}, {"flag": 0})["changed"] == {"flag": {"from": False, "to": 0}}


def test_a_row_of_values_the_scrubber_lengthens_stays_valid_json():
    for value in ("password: a", "token=a", "pin: 1"):
        payload = changes({}, {f"k{i:02d}": value for i in range(60)})
        stored = _stored(payload)
        assert len(stored) <= MAX_AUDIT_PAYLOAD_BYTES
        row = json.loads(stored)
        assert row["changed"] and row.get("omitted", 0) + len(row["changed"]) == 60


def test_an_address_is_hidden_when_client_ips_are_not_logged():
    payload = action("forget_places", user_id="u1", address="203.0.113.7", forgotten=1)
    assert "203.0.113.7" not in _stored(payload, log_client_ip=False)
    assert json.loads(_stored(payload))["address"] == "203.0.113.7"


def test_an_address_in_a_tool_calls_arguments_stays_when_client_ips_are_not_logged():
    payload = {"name": "call_service", "arguments": {"host": "192.0.2.10"}}
    assert "192.0.2.10" in _stored(payload, log_client_ip=False)


def test_an_entity_named_by_a_profile_field_is_hidden_when_entity_ids_are_not_logged():
    payload = changes({"person_traits": {"presence_entity": "person.ada"}},
                      {"person_traits": {"presence_entity": "person.bob"}})
    stored = _stored(payload, log_entity_names=False)
    assert "person.ada" not in stored and "person.bob" not in stored
    assert "person.bob" in _stored(payload)
