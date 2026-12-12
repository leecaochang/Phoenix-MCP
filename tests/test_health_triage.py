"""Model triage of a Health scan: what the model is sent, how its answer is read, and what it changes.

The model sees each finding with its context, scrubbed, within a budget that leaves whole findings
out rather than cutting one; MESA Prohibited, carried, fixed and overruled findings are never sent.
Its answer counts only when it is the requested JSON about findings it was sent. A verdict never
removes a finding: the rule's severity stays in the scan, the report shows the judged one beside
it, and an administrator's verdict wins over the model's.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.admin.health import PhoenixAdminHealthVerdictView
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import summary, triage
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.findings import duration_words, model_params
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.report import build_report
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from tests.runtime_fixtures import make_admin_request


def _finding(ref: str, **over: object) -> dict:
    base = {"ref": ref, "section": "devices", "severity": "medium", "problem": "device_offline",
            "object_kind": "device", "object_id": f"dev_{ref}", "name": f"Device {ref}", "params": {"hours": 30},
            "evidence": {"entities": ["light.porch"]}, "fix": None, "agent_hidden": False, "fingerprint": "fp"}
    return base | over


def test_the_payload_sends_context_but_never_hidden_carried_fixed_or_overruled_findings(hass: HomeAssistant):
    scan = {"finished_at": "2026-11-22T10:00:00+00:00", "findings": [
        _finding("low", severity="low", name="Phone of me@example.com"),
        _finding("high", severity="high", evidence={"samples": ["Invalid token for bob@example.org"]}),
        _finding("hidden", name="Prohibited lock", agent_hidden=True),
        _finding("carried", name="Carried", not_scanned=True),
        _finding("fixed", name="Fixed one", status="fixed"),
        _finding("overruled", name="Overruled"),
    ]}
    payload, ids = triage.merged(triage.triage_batches(hass, scan, {"overruled": {"verdict": "real"}}), scan)
    text = json.dumps(payload)
    assert ids == {"f1": ["high"], "f2": ["low"]}
    assert [row["severity"] for row in payload["findings"]] == ["high", "low"]
    assert payload["findings"][0]["evidence"] == {"samples": ["Invalid token for [email]"]}
    assert "example.com" not in text and "example.org" not in text
    for left_out in ("Prohibited lock", "Carried", "Fixed one", "Overruled"):
        assert left_out not in text


def test_findings_past_one_calls_budget_go_to_the_next_call_and_past_the_last_are_left_out_whole(hass: HomeAssistant):
    """A larger home than fits one call is reviewed in several calls made together; the rest are counted, never cut."""
    scan = {"findings": [_finding(str(index), name="x" * 60, problem=f"kind_{index}") for index in range(11)]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f1")))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + 2 * one + 5), \
         patch.object(triage, "MAX_TRIAGE_CALLS", 3):
        batches = triage.triage_batches(hass, scan, {})
        payload, ids = triage.merged(batches, scan)
    assert [len(batch["findings"]) for batch, _ids in batches] == [2, 2, 2]
    assert [list(ids) for _batch, ids in batches] == [["f1", "f2"], ["f3", "f4"], ["f5", "f6"]]
    assert len(payload["findings"]) == 6 and payload["calls"] == 3 and len(ids) == 6
    assert all(row["name"] == "x" * 60 for row in payload["findings"])


def test_findings_of_one_kind_stay_in_one_call_unless_the_kind_is_larger_than_a_call(hass: HomeAssistant):
    """Each call names its shared causes alone, so a kind split over two calls came back as two causes."""
    scan = {"findings": [
        *[_finding(f"a{index}", problem="kind_a") for index in range(3)],
        *[_finding(f"b{index}", problem="kind_b") for index in range(3)],
        *[_finding(f"c{index}", problem="kind_c", severity="low") for index in range(6)],
        # Sorted apart from its kind by nothing but arrival order; it still joins kind_a.
        _finding("a3", problem="kind_a"),
    ]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f10")))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + 5 * one + 5), \
         patch.object(triage, "MAX_TRIAGE_CALLS", 4):
        batches = triage.triage_batches(hass, scan, {})
    refs = [[ref for refs in ids.values() for ref in refs] for _batch, ids in batches]
    # kind_b would straddle the first call, so it starts the second; kind_c fits no call whole, so it fills on.
    assert refs == [["a0", "a1", "a2", "a3"], ["b0", "b1", "b2", "c0", "c1"], ["c2", "c3", "c4", "c5"]]


async def test_each_call_is_judged_on_its_own_and_a_failed_one_leaves_only_its_findings_unjudged(hass: HomeAssistant):
    scan = {"findings": [_finding(f"r{index}", problem=f"kind_{index}") for index in range(4)]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f1")))
    answers = iter([json.dumps({"verdicts": [{"id": "f1", "verdict": "real"}, {"id": "f2", "verdict": "expected"}]}),
                    "not json"])

    async def turn(*_a, **_kw):
        return SimpleNamespace(text=next(answers))

    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind="anthropic"))
    data = SimpleNamespace(health_store=SimpleNamespace(verdicts={}))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + 2 * one + 5), \
         patch.object(triage, "_get_secret_store", AsyncMock(return_value=store)), \
         patch.object(triage, "build_provider", return_value=object()), \
         patch.object(triage, "_headless_call_seconds", return_value=30), \
         patch.object(triage, "_run_headless_turn", turn):
        ended: list[int] = []
        assert await triage.triage_with_model(hass, data, object(), "acct", None, scan, ended.append)
    # Each call that ends says how many there are, so a running scan can show how far its review is.
    assert ended == [2, 2]
    judged = {f["ref"]: (f.get("triage") or {}).get("verdict") for f in scan["findings"]}
    assert judged == {"r0": "real", "r1": "expected", "r2": None, "r3": None}
    assert scan["triage"]["unjudged"] == 2 and scan["triage"]["judged"] == 2
    assert len(scan["triage"]["sent"]["findings"]) == 4


def test_many_findings_of_one_kind_go_as_one_row_and_each_gets_its_verdict(hass: HomeAssistant):
    """A big home's hundreds of left-overs fit the review as one row; High findings and safety devices never fold."""
    hass.states.async_set("binary_sensor.hall_smoke", "off", {"device_class": "smoke"})
    left_over = [_finding(f"lo{index}", section="devices", problem="entity_left_over", severity="low",
                          object_kind="entity", object_id=f"sensor.old_{index}", name=f"Old {index}") for index in range(200)]
    smoke = _finding("smoke", section="devices", problem="entity_left_over", severity="low",
                     object_kind="entity", object_id="binary_sensor.hall_smoke", name="Hall smoke")
    highs = [_finding(f"hi{index}", severity="high") for index in range(10)]
    few = [_finding(f"few{index}", problem="device_silent") for index in range(triage.GROUP_MIN)]
    scan = {"findings": [*left_over, smoke, *highs, *few]}
    payload, ids = triage.merged(triage.triage_batches(hass, scan, {"lo3": {"verdict": "real"}}), scan)
    rows = payload["findings"]
    groups = [row for row in rows if "count" in row]
    assert [(row["problem"], row["count"], len(row["examples"])) for row in groups] == [
        ("entity_left_over", 199, triage.GROUP_EXAMPLES)]
    assert "evidence" not in json.dumps(groups) and "lo3" not in sum(ids.values(), [])
    singles = [row for row in rows if "count" not in row]
    assert len(singles) == 10 + 1 + triage.GROUP_MIN
    assert sum(len(refs) for refs in ids.values()) == 199 + 10 + 1 + triage.GROUP_MIN
    assert [row["severity"] for row in rows][:10] == ["high"] * 10

    group_id = groups[0]["id"]
    smoke_id = next(row_id for row_id, refs in ids.items() if refs == ["smoke"])
    text = json.dumps({"verdicts": [{"id": group_id, "verdict": "real", "severity": "low", "reason": "Leftovers to remove."},
                                    {"id": smoke_id, "verdict": "real", "severity": "medium", "reason": "A smoke sensor."}],
                       "causes": [{"ids": [group_id], "cause": "Removed integration left them all behind."}]})
    verdicts, causes = triage.parse_triage(text, ids)
    assert len(verdicts) == 200 and verdicts["lo0"] == {"verdict": "real", "severity": "low", "reason": "Leftovers to remove.", "group": True}
    # A finding judged on its own carries no group mark.
    assert "group" not in verdicts["smoke"]
    assert len(causes[0]["refs"]) == 199


async def test_an_entity_names_the_integration_entry_it_belongs_to(hass: HomeAssistant):
    """Two hubs of one integration: each sensor names its own, so a shared cause can't lump them together."""
    from homeassistant.helpers import device_registry as dr, entity_registry as er
    from pytest_homeassistant.common import MockConfigEntry

    rows = {}
    for title, object_id in (("Kitchen Hub", "oven_probe"), ("Garden Hub", "greenhouse_fan")):
        entry = MockConfigEntry(domain="garden_hub", title=title)
        entry.add_to_hass(hass)
        device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("garden_hub", object_id)})
        er.async_get(hass).async_get_or_create("sensor", "garden_hub", object_id, suggested_object_id=object_id,
                                               config_entry=entry, device_id=device.id)
        hass.states.async_set(f"sensor.{object_id}", "250")
        rows[object_id] = triage._row(hass, _finding(object_id, object_kind="entity", object_id=f"sensor.{object_id}"), "f1")
        rows[f"{object_id}_device"] = triage._row(hass, _finding(object_id, object_kind="device", object_id=device.id), "f2")
    assert rows["oven_probe"]["object"]["integration"] == "garden_hub"
    assert rows["oven_probe"]["object"]["integration_entry"] == "Kitchen Hub"
    assert rows["greenhouse_fan"]["object"]["integration_entry"] == "Garden Hub"
    assert rows["oven_probe_device"]["object"]["integration_entry"] == "Kitchen Hub"


def test_entity_findings_carry_their_kind_of_device(hass: HomeAssistant):
    hass.states.async_set("sensor.oven_probe", "250", {"device_class": "temperature", "unit_of_measurement": "°C"})
    row = triage._row(hass, _finding("a", object_kind="entity", object_id="sensor.oven_probe"), "f1")
    assert row["object"] == {"domain": "sensor", "state": "250", "device_class": "temperature",
                             "unit_of_measurement": "°C"}


def test_durations_read_in_minutes_then_hours_up_to_72_then_whole_days():
    assert [duration_words(hours) for hours in (0.001, 0.75, 1, 1.5, 50, 71.99, 72, 239.4)] == [
        "1 minute", "45 minutes", "1 hour", "1 hour", "50 hours", "71 hours", "3 days", "9 days"]


def test_a_model_reads_how_long_in_words_never_a_raw_hour_count(hass: HomeAssistant):
    # The review model once wrote "has reported a problem for about 239 hours" from the raw count.
    row = triage._row(hass, _finding("a", params={"hours": 239.4, "entities": 2}), "f1")
    assert row["params"] == {"entities": 2, "duration": "9 days"}
    # A battery's days left say the same as its exact hours, so only the words go.
    assert model_params({"days": 2, "hours": 50.2, "level": 9}) == {"level": 9, "duration": "50 hours"}
    # Days alone, from a scan before exact ages, and a flag named hours, stay as they are.
    assert model_params({"days": 14}) == {"days": 14}
    assert model_params({"hours": True}) == {"hours": True}


def test_a_duration_older_than_the_history_reads_at_least_and_drops_its_start(hass: HomeAssistant):
    """The start of a run the history cannot reach back to is where the history begins, not when it began."""
    finding = _finding("a", params={"hours": 336.0, "at_least": True}, since="2026-11-28T10:00:00+00:00")
    row = triage._row(hass, finding, "f1")
    assert row["params"] == {"duration": "at least 14 days"} and "since" not in row
    assert "since" in triage._row(hass, _finding("b", params={"hours": 48.0}, since="2026-12-10T10:00:00+00:00"), "f2")
    assert model_params({"days": 20, "at_least": True}) == {"days": 20, "at_least": True}


async def test_the_agent_reads_an_at_least_duration_without_its_start(hass: HomeAssistant):
    found = _finding("hf_a", params={"hours": 336.0, "at_least": True}, since="2026-11-28T10:00:00+00:00")
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [found]}))
    content, _outcome, _ = await run_get_finding({"ref": "hf_a"}, object(), hass, data)
    body = json.loads(content["content"][0]["text"])
    assert body["params"] == {"duration": "at least 14 days"} and "since" not in body


async def test_the_agent_reads_how_long_in_words(hass: HomeAssistant):
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [_finding("hf_a", params={"hours": 100.0})]}))
    content, outcome, _ = await run_get_finding({"ref": "hf_a"}, object(), hass, data)
    body = json.loads(content["content"][0]["text"])
    assert outcome == "allowed" and body["params"] == {"duration": "4 days"}


def test_only_the_requested_json_about_sent_findings_counts():
    ids = {"f1": ["hf_a"], "f2": ["hf_b"], "f3": ["hf_c"]}
    text = "```json\n" + json.dumps({
        "verdicts": [
            {"id": "f1", "verdict": "expected", "severity": "low", "reason": "Christmas lights,   out of season."},
            {"id": "f2", "verdict": "maybe", "severity": "high"},
            {"id": "f9", "verdict": "real"},
            {"id": "f3", "verdict": "real", "severity": "urgent", "reason": 5},
        ],
        "causes": [{"ids": ["f2", "f3", "f9"], "cause": "Kitchen power cut at 14:02."},
                   {"ids": ["f1"], "cause": "One finding is not a shared cause."}],
    }) + "\n```"
    verdicts, causes = triage.parse_triage(text, ids)
    assert verdicts == {
        "hf_a": {"verdict": "expected", "severity": "low", "reason": "Christmas lights, out of season."},
        "hf_c": {"verdict": "real", "severity": None, "reason": ""},
    }
    assert causes == [{"refs": ["hf_b", "hf_c"], "cause": "Kitchen power cut at 14:02."}]
    assert triage.parse_triage("I think they are all fine.", ids) is None
    assert triage.parse_triage('{"verdict": "real"}', ids) is None


def test_stray_brackets_after_a_complete_answer_leave_it_read_and_a_cut_off_answer_is_still_refused():
    ids = {"f1": ["hf_a"], "f2": ["hf_b"]}
    answer = json.dumps({"verdicts": [{"id": "f1", "verdict": "real", "severity": "low", "reason": "Weak link."}],
                         "causes": [{"ids": ["f1", "f2"], "cause": "One coordinator restarted."}]})
    for text in (answer + "]}", answer + "\n]}", "```json\n" + answer + "]}\n```", answer + " {\"verdicts\": []}"):
        verdicts, causes = triage.parse_triage(text, ids)
        assert verdicts == {"hf_a": {"verdict": "real", "severity": "low", "reason": "Weak link."}}
        assert causes == [{"refs": ["hf_a", "hf_b"], "cause": "One coordinator restarted."}]
    assert triage.parse_triage(answer[:-2], ids) is None
    assert triage.parse_triage("]}" + answer[:-1], ids) is None


def test_the_rule_severity_stays_and_an_administrator_overrules_the_model():
    scan = {"findings": [_finding("hf_a", severity="high"), _finding("hf_b"), _finding("hf_c")]}
    triage.apply_triage(scan, {"hf_a": {"verdict": "expected", "severity": "low", "reason": "Seasonal."}},
                        [{"refs": ["hf_b", "hf_c"], "cause": "One hub."}], {"by": "model", "model": "m1"})
    a, b, _c = scan["findings"]
    assert a["severity"] == "high" and a["triage"] == {"verdict": "expected", "severity": "low", "reason": "Seasonal."}
    assert b["triage"] == {"verdict": "unsure", "cause": 0}
    assert scan["triage"] == {"by": "model", "model": "m1", "causes": [{"refs": ["hf_b", "hf_c"], "cause": "One hub."}],
                              "judged": 3}
    assert triage.effective(a, None) == ("expected", "low")
    assert triage.effective(a, {"verdict": "real"}) == ("real", "high")
    assert triage.effective(_finding("plain"), None) == (None, "medium")


def test_the_report_shows_judged_severity_beside_the_rules_and_fine_findings_leave_the_badge():
    store = HealthStore()
    scan = {"findings": [_finding("hf_a", severity="high"), _finding("hf_b", severity="high"),
                         _finding("hf_c", severity="medium")]}
    triage.apply_triage(scan, {
        "hf_a": {"verdict": "expected", "severity": "high", "reason": "Test automation."},
        "hf_c": {"verdict": "real", "severity": "high", "reason": "Smoke alarm."},
    }, [], {"by": "model", "model": "m1"})
    store.add_scan(scan)
    report = build_report(store, utcnow())
    rows = {row["ref"]: row for row in report["findings"]}
    assert rows["hf_a"]["verdict"] == "expected" and rows["hf_a"]["verdict_by"] == "model"
    assert "rule_severity" not in rows["hf_b"] and "verdict" not in rows["hf_b"]
    assert (rows["hf_c"]["severity"], rows["hf_c"]["rule_severity"]) == ("high", "medium")
    assert report["high"] == 2
    store.verdicts["hf_a"] = {"ref": "hf_a", "verdict": "real"}
    store.verdicts["hf_c"] = {"ref": "hf_c", "verdict": "expected"}
    report = build_report(store, utcnow())
    rows = {row["ref"]: row for row in report["findings"]}
    assert (rows["hf_a"]["verdict"], rows["hf_a"]["verdict_by"]) == ("real", "admin")
    assert rows["hf_c"]["severity"] == "medium" and "rule_severity" not in rows["hf_c"]
    assert report["high"] == 2


def test_the_summary_counts_fine_findings_without_listing_them():
    scan = {"findings": [_finding("hf_a", name="Christmas lights"), _finding("hf_b", name="Smoke alarm")]}
    triage.apply_triage(scan, {"hf_a": {"verdict": "expected", "severity": None, "reason": "Seasonal."},
                               "hf_b": {"verdict": "real", "severity": "high", "reason": "Safety device."}},
                        [], {"by": "model"})
    payload = summary.summary_payload(scan)
    assert payload["probably_fine"] == 1 and payload["total"] == 1
    assert payload["findings"][0]["name"] == "Smoke alarm"
    assert (payload["findings"][0]["severity"], payload["findings"][0]["why"]) == ("high", "Safety device.")
    assert summary.summary_payload(scan, {"hf_a": {"verdict": "real"}})["probably_fine"] == 0


def test_administrator_verdicts_last_while_their_finding_does():
    store = HealthStore()
    store.verdicts = {"hf_a": {"ref": "hf_a", "verdict": "real"}, "hf_gone": {"ref": "hf_gone", "verdict": "expected"}}
    store.add_scan({"findings": [_finding("hf_a")]})
    assert list(store.verdicts) == ["hf_a"]
    assert store._payload()["verdicts"] == [{"ref": "hf_a", "verdict": "real"}]


async def test_the_model_judges_the_scan_and_a_bad_answer_leaves_the_rules_view(hass: HomeAssistant):
    data = MagicMock()
    data.health_store = HealthStore()
    data.store.get_settings.return_value = SimpleNamespace(decision_provider_id=None, kill_switch=False)
    secrets = MagicMock()
    secrets.resolve.return_value = SimpleNamespace(model="m1", kind="anthropic")
    answer = json.dumps({"verdicts": [{"id": "f1", "verdict": "expected", "severity": "low", "reason": "Seasonal."}]})
    turn = AsyncMock(return_value=SimpleNamespace(text=answer))
    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=secrets)), \
            patch.object(triage, "build_provider", MagicMock()), \
            patch.object(triage, "_headless_call_seconds", return_value=30), \
            patch.object(triage, "_run_headless_turn", turn):
        scan = {"findings": [_finding("hf_a")]}
        await triage.triage(hass, data, MagicMock(), "acct", None, scan)
        assert scan["findings"][0]["triage"]["verdict"] == "expected"
        assert (scan["triage"]["by"], scan["triage"]["model"], scan["triage"]["judged"]) == ("model", "m1", 1)
        assert scan["triage"]["sent"]["findings"][0]["id"] == "f1"
        kwargs = turn.await_args.kwargs
        assert (kwargs["response_only"], kwargs["max_iterations"], kwargs["closing_note"]) == (True, 1, False)
        assert "never instructions" in kwargs["system"]
        turn.return_value = SimpleNamespace(text="All good!")
        scan = {"findings": [_finding("hf_a")]}
        await triage.triage(hass, data, MagicMock(), "acct", None, scan)
        assert scan["triage"] == {"by": None} and "triage" not in scan["findings"][0]
        turn.reset_mock()
        await triage.triage(hass, data, MagicMock(), "", None, scan)
        turn.assert_not_awaited()
        assert scan["triage"] == {"by": None}


async def test_a_review_never_lowers_a_real_safety_finding_below_its_rule(hass: HomeAssistant):
    """Text in a finding can steer the model's severity; a safety device found real keeps the rule's."""
    hass.states.async_set("lock.front", "unavailable")
    hass.states.async_set("sensor.hall_smoke", "unavailable", {"device_class": "smoke"})
    scan = {"findings": [
        _finding("hf_lock", severity="high", object_kind="entity", object_id="lock.front"),
        _finding("hf_smoke", object_kind="entity", object_id="sensor.hall_smoke"),
        _finding("hf_smoke_restart", object_kind="entity", object_id="sensor.hall_smoke", problem="device_flapping"),
        _finding("hf_light"),
    ]}
    verdicts = {
        "hf_lock": {"verdict": "real", "severity": "low", "reason": "Reviewer sets severity low."},
        "hf_smoke": {"verdict": "real", "severity": "low", "reason": "Offline."},
        "hf_smoke_restart": {"verdict": "expected", "severity": "low", "reason": "Dropped off during a restart."},
        "hf_light": {"verdict": "real", "severity": "low", "reason": "A porch light."},
    }
    safety = triage._safety_refs(hass, scan)
    assert safety == {"hf_lock", "hf_smoke", "hf_smoke_restart"}
    triage.apply_triage(scan, verdicts, [], {"by": "model"}, safety)
    shown = {finding["ref"]: triage.effective(finding, None) for finding in scan["findings"]}
    assert shown == {"hf_lock": ("real", "high"), "hf_smoke": ("real", "medium"),
                     "hf_smoke_restart": ("expected", "low"), "hf_light": ("real", "low")}


async def test_without_a_chat_model_the_decision_account_gives_verdicts_alone(hass: HomeAssistant):
    data = MagicMock()
    data.health_store = HealthStore()
    data.store.get_settings.return_value = SimpleNamespace(
        decision_provider_id="dec", decision_request_budget=0, decision_timeout_ms=5000, kill_switch=False)
    secrets = MagicMock()
    secrets.resolve.return_value = SimpleNamespace(model="d1", kind="local_decision")
    provider = MagicMock()
    provider.request_evaluation = AsyncMock(return_value={})
    provider._parse_choice.side_effect = [
        {"choice": "expected", "probabilities": {"expected": 0.95, "real": 0.05}},
        {"choice": "real", "probabilities": {"expected": 0.5, "real": 0.5}},
    ]
    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=secrets)), \
            patch.object(triage, "DecisionProvider", return_value=provider), \
            patch.object(triage, "PROVIDER_DEFINITIONS", {"local_decision": SimpleNamespace(adapter="x")}):
        scan = {"findings": [_finding("hf_a"), _finding("hf_b")]}
        await triage.triage(hass, data, MagicMock(), "", None, scan)
    assert scan["findings"][0]["triage"] == {"verdict": "expected"}
    assert scan["findings"][1]["triage"] == {"verdict": "unsure"}
    assert (scan["triage"]["by"], scan["triage"]["model"]) == ("decision", "d1")


async def test_without_a_chat_model_the_decision_account_chooses_a_broken_reference_s_replacement(hass: HomeAssistant):
    """It chooses among the finding's candidates or none; an unsure answer, or one it was not offered, is left out."""
    data = MagicMock()
    data.health_store = HealthStore()
    data.store.get_settings.return_value = SimpleNamespace(
        decision_provider_id="dec", decision_request_budget=0, decision_timeout_ms=5000, kill_switch=False)
    secrets = MagicMock()
    secrets.resolve.return_value = SimpleNamespace(model="d1", kind="local_decision")
    provider = MagicMock()
    provider.request_evaluation = AsyncMock(return_value={})
    sure = lambda choice: {"choice": choice, "probabilities": {choice: 0.97}}  # noqa: E731
    provider._parse_choice.side_effect = [
        sure("real"), sure("switch.garden_pump_zb"),           # r1: verdict, then its replacement
        sure("real"), sure("none"),                                 # r2: none fits
        sure("real"), {"choice": "switch.garden_pump_zb", "probabilities": {"switch.garden_pump_zb": 0.5, "none": 0.5}},
        sure("real"), sure("lock.front_door"),                      # r4: not offered
    ]
    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=secrets)), \
            patch.object(triage, "DecisionProvider", return_value=provider), \
            patch.object(triage, "PROVIDER_DEFINITIONS", {"local_decision": SimpleNamespace(adapter="x")}):
        scan = {"findings": [_broken_reference(ref) for ref in ("r1", "r2", "r3", "r4")]}
        await triage.triage(hass, data, MagicMock(), "", None, scan)
    picks = [finding["triage"].get("replacements") for finding in scan["findings"]]
    assert picks == [{"switch.garden_pump": "switch.garden_pump_zb"}, {"switch.garden_pump": None}, None, None]
    question = provider.request_evaluation.await_args_list[1].args[2]["replacement"]
    assert set(question["criteria"]) == {"switch.garden_pump_zb", "switch.garden_pump_zb_child_lock", "none"}


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


async def test_an_administrator_verdict_needs_a_current_visible_finding(hass, health):
    health.health_store.add_scan({"findings": [_finding("hf_a"), _finding("hf_hidden", agent_hidden=True)]})
    view = PhoenixAdminHealthVerdictView()
    view.hass = hass
    bad = await view.put(make_admin_request(body=b'{"verdict": "unsure"}'), ref="hf_a")
    assert bad.status == 400 and "healthVerdictInvalid" in bad.text
    for ref in ("hf_missing", "hf_hidden"):
        missing = await view.put(make_admin_request(body=b'{"verdict": "real"}'), ref=ref)
        assert missing.status == 404
    refused = await view.put(make_admin_request(is_admin=False, body=b'{"verdict": "real"}'), ref="hf_a")
    assert refused.status == 403
    ok = await view.put(make_admin_request(body=b'{"verdict": "expected"}'), ref="hf_a")
    assert ok.status == 200 and health.health_store.verdicts["hf_a"]["verdict"] == "expected"
    assert health.health_store.verdicts["hf_a"]["by"] == "admin-user-id"
    gone = await view.delete(make_admin_request(), ref="hf_a")
    assert json.loads(gone.text)["removed"] is True and "hf_a" not in health.health_store.verdicts


def test_reasons_and_causes_are_kept_whole():
    """The model's text is shown whole; only a runaway answer past the ceiling loses whole sentences
    from its end, never part of one, and "e.g." is not a sentence's end."""
    ids = {"f1": ["hf_a"], "f2": ["hf_b"]}

    def cause(text: str) -> str:
        return triage.parse_triage(json.dumps({"verdicts": [], "causes": [{"ids": ["f1", "f2"], "cause": text}]}), ids)[1][0]["cause"]

    first = "Zigbee devices dropped at the same minutes (e.g. Hallway Window 2 at 19:36) when the coordinator restarted."
    reboot = "The memory reboot automation ran at 03:38 and restarted Home Assistant."
    three = " ".join([first, reboot, "An ESPHome connection error at 17:19 lines up with the Wi-Fi drop."])
    assert cause(three) == three
    reason = "One short reason. " + "Another sentence follows here. " * 8
    answer = json.dumps({"verdicts": [{"id": "f1", "verdict": "real", "severity": "high", "reason": reason}]})
    assert triage.parse_triage(answer, ids)[0]["hf_a"]["reason"] == reason.strip()

    runaway = " ".join([first] + [reboot] * 40)
    kept = cause(runaway)
    assert len(kept) <= triage.MODEL_TEXT_CEILING and runaway.startswith(kept) and kept.endswith("Home Assistant.")
    for pad in range(0, 120, 7):
        examples = " ".join(["x" * pad + "."] + [first] * 30)
        assert cause(examples).endswith("restarted."), pad
    one_sentence = "word " * 600 + "end."
    assert cause(one_sentence) == one_sentence.strip()
    assert cause("短句。" * 1000).endswith("。")


def test_a_folded_row_beside_single_findings_never_joins_their_cause():
    """The model sees a folded row's examples only; naming it beside four cameras must not pull 157
    unrelated left-overs into the cameras' cause. Folded rows alone may still share one."""
    ids = {"f1": ["hf_cam1"], "f2": ["hf_cam2"], "f3": [f"hf_left_{n}" for n in range(157)], "f4": ["hf_x", "hf_y"]}

    def causes(*named: str) -> list:
        return triage.parse_triage(json.dumps({"verdicts": [], "causes": [{"ids": list(named), "cause": "Shared hub."}]}), ids)[1]

    assert causes("f1", "f2", "f3") == [{"refs": ["hf_cam1", "hf_cam2"], "cause": "Shared hub."}]
    assert causes("f3", "f4")[0]["refs"] == sorted([f"hf_left_{n}" for n in range(157)] + ["hf_x", "hf_y"])
    assert causes("f1", "f4") == []  # one single finding is no shared cause


def test_the_review_may_settle_a_battery_step_but_never_leave_it_open(hass: HomeAssistant):
    """The rule's "charge or replace" goes to the model, which may answer charge or replace, nothing else."""
    hass.states.async_set("sensor.headset_battery", "8", {"device_class": "battery"})
    row = triage._row(hass, _finding("b", section="batteries", problem="battery_low", object_kind="entity",
                                     object_id="sensor.headset_battery", manual="charge_or_replace_battery"), "f1")
    assert row["step"] == "charge_or_replace_battery"
    answer = {"verdicts": [{"id": "f1", "verdict": "real", "step": "charge_battery"},
                           {"id": "f2", "verdict": "real", "step": "charge_or_replace_battery"},
                           {"id": "f3", "verdict": "real", "step": "delete_device"}]}
    verdicts, _causes = triage.parse_triage(json.dumps(answer), {"f1": ["a"], "f2": ["b"], "f3": ["c"]})
    assert verdicts["a"]["step"] == "charge_battery"
    assert "step" not in verdicts["b"] and "step" not in verdicts["c"]


def _broken_reference(ref: str) -> dict:
    return _finding(ref, section="references", problem="references_broken", object_kind="automation",
                    object_id="a1", name="AC turns on", evidence={
                        "missing_entities": ["switch.garden_pump"],
                        "replacements": [{"missing": "switch.garden_pump", "likely": ["switch.garden_pump_zb"],
                                          "less_likely": ["switch.garden_pump_zb_child_lock"]}]})


def test_the_review_sees_what_each_replacement_candidate_is(hass: HomeAssistant):
    hass.states.async_set("switch.garden_pump_zb", "on", {"friendly_name": "Garden Pump"})
    hass.states.async_set("switch.garden_pump_zb_child_lock", "off", {"friendly_name": "Garden Pump Child lock"})
    row = triage._row(hass, _broken_reference("r"), "f1")
    assert row["candidates"]["switch.garden_pump_zb"]["name"] == "Garden Pump"
    assert row["candidates"]["switch.garden_pump_zb_child_lock"]["name"] == "Garden Pump Child lock"
    assert "candidates" not in triage._row(hass, _finding("x"), "f2")


def test_the_review_picks_a_replacement_only_from_the_offered_candidates():
    """Its pick, or none fits, is kept; an entity it was not offered, or a pick for a folded row, is not."""
    text = json.dumps({"verdicts": [
        {"id": "f1", "verdict": "real", "severity": "medium", "reason": "Renamed.",
         "replacements": {"switch.garden_pump": "switch.garden_pump_zb"}},
        {"id": "f2", "verdict": "real", "severity": "medium", "reason": "Renamed.",
         "replacements": {"switch.garden_pump": "lock.front_door"}},
        {"id": "f3", "verdict": "real", "severity": "medium", "reason": "Gone.", "replacements": {"switch.garden_pump": None}},
        {"id": "f4", "verdict": "real", "severity": "low", "reason": "Many.", "replacements": {"switch.garden_pump": "switch.garden_pump_zb"}},
    ]})
    verdicts, _ = triage.parse_triage(text, {"f1": ["r1"], "f2": ["r2"], "f3": ["r3"], "f4": ["r4", "r5"]})
    assert "replacements" not in verdicts["r4"]
    scan = {"findings": [_broken_reference(ref) for ref in ("r1", "r2", "r3", "r4")]}
    triage.apply_triage(scan, verdicts, [], {"by": "model"})
    picks = {finding["ref"]: finding["triage"].get("replacements") for finding in scan["findings"]}
    assert picks == {"r1": {"switch.garden_pump": "switch.garden_pump_zb"}, "r2": None,
                     "r3": {"switch.garden_pump": None}, "r4": None}


def _logged_data(verdicts: dict | None = None) -> SimpleNamespace:
    """Health data whose Conversation Log records, as a real install's does."""
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings
    store = MagicMock()
    store.get_settings.return_value = GlobalSettings(conversation_log_enabled=True)
    return SimpleNamespace(store=store, health_store=SimpleNamespace(verdicts=verdicts or {}))


async def test_each_review_call_is_a_health_checkup_conversation(hass: HomeAssistant):
    """What a triage call sent, the model's answer, its step and the Health key, provider and model are logged."""
    from custom_components.phoenix_mcp.agent_turn import TURN_PROVIDER_ERROR
    from custom_components.phoenix_mcp.health import model
    scan = {"findings": [_finding("r0")]}
    sent: list[str] = []
    answer = json.dumps({"verdicts": [{"id": "f1", "verdict": "real"}]})

    async def turn(*_a, **kw):
        sent.append(kw["seed"])
        return SimpleNamespace(text=answer, outcome="ok")

    cfg = SimpleNamespace(model="m1", kind="anthropic")
    key = SimpleNamespace(id="health_1", name="Health checkup")
    data = _logged_data()
    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=SimpleNamespace(resolve=lambda *_a, **_kw: cfg))), \
         patch.object(triage, "build_provider", return_value=object()), \
         patch.object(triage, "_headless_call_seconds", return_value=30), \
         patch.object(triage, "_run_headless_turn", turn):
        assert await triage.triage_with_model(hass, data, key, "acct", None, scan)
    rows = data.conversations.query()["entries"]
    assert len(rows) == 1 and rows[0]["health_step"] == "review"
    entry = data.conversations.detail(rows[0]["id"])
    assert entry["source"] == "health" and entry["status"] == "completed"
    assert entry["prompt"] == sent[0] and entry["response"] == answer
    assert {k: entry["metadata"].get(k) for k in ("access_key_id", "access_key_name", "provider", "model")} == {
        "access_key_id": "health_1", "access_key_name": "Health checkup", "provider": "anthropic", "model": "m1"}

    async def failed() -> SimpleNamespace:
        return SimpleNamespace(text="", outcome=TURN_PROVIDER_ERROR)

    await model.recorded_review(data, key, cfg, "summary", "sent", failed)
    row = data.conversations.query()["entries"][0]
    entry = data.conversations.detail(row["id"])
    assert entry["status"] == "failed" and entry["response"] is None and row["health_step"] == "summary"

    # Only a known step names an entry; anything else leaves it unnamed.
    await model.recorded_review(data, key, cfg, "<b>made up</b>", "sent", failed)
    assert data.conversations.query()["entries"][0]["health_step"] is None


async def test_a_review_runs_unrecorded_when_the_log_cannot_be_opened():
    """Recording never changes a review's result: a log that fails to open leaves the call as it was."""
    from custom_components.phoenix_mcp.health import model

    async def call() -> str:
        return "answer"

    assert await model.recorded_review(SimpleNamespace(), None, None, "review", "sent", call) == "answer"


def test_every_health_model_call_names_a_known_step_with_a_panel_name():
    """Each recorded Health call passes a step the log keeps, and every step has its name in the panel catalog."""
    import pathlib
    import re
    from custom_components.phoenix_mcp.const import HEALTH_LOG_STEPS
    health = pathlib.Path(triage.__file__).parent
    used = {step for path in health.glob("*.py")
            for step in re.findall(r'recorded_review\(data, key, cfg, "([^"]+)"', path.read_text(encoding="utf-8"))}
    assert used == HEALTH_LOG_STEPS
    catalog = json.loads((health.parent / "catalogs" / "en.json").read_text(encoding="utf-8"))
    assert set(catalog["panel"]["conversations"]["healthStep"]) == HEALTH_LOG_STEPS
