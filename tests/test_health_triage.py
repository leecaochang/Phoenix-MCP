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
    payload, ids = triage.triage_payload(hass, scan, {"overruled": {"verdict": "real"}})
    text = json.dumps(payload)
    assert ids == {"f1": "high", "f2": "low"}
    assert [row["severity"] for row in payload["findings"]] == ["high", "low"]
    assert payload["findings"][0]["evidence"] == {"samples": ["Invalid token for [email]"]}
    assert "example.com" not in text and "example.org" not in text
    for left_out in ("Prohibited lock", "Carried", "Fixed one", "Overruled"):
        assert left_out not in text


def test_a_finding_past_the_budget_is_left_out_whole(hass: HomeAssistant):
    scan = {"findings": [_finding(str(index), name="x" * 60) for index in range(5)]}
    one = len(json.dumps(triage._row(hass, scan["findings"][0], "f1")))
    with patch.object(triage, "MAX_TRIAGE_CHARS", len(triage.TRIAGE_SYSTEM) + 2 * one + 5):
        payload, ids = triage.triage_payload(hass, scan, {})
    assert len(payload["findings"]) == 2 and len(ids) == 2
    assert all(row["name"] == "x" * 60 for row in payload["findings"])


def test_entity_findings_carry_their_kind_of_device(hass: HomeAssistant):
    hass.states.async_set("sensor.oven_probe", "250", {"device_class": "temperature", "unit_of_measurement": "°C"})
    row = triage._row(hass, _finding("a", object_kind="entity", object_id="sensor.oven_probe"), "f1")
    assert row["object"] == {"domain": "sensor", "state": "250", "device_class": "temperature",
                             "unit_of_measurement": "°C"}


def test_only_the_requested_json_about_sent_findings_counts():
    ids = {"f1": "hf_a", "f2": "hf_b", "f3": "hf_c"}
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
    data.store.get_settings.return_value = SimpleNamespace(decision_provider_id=None)
    secrets = MagicMock()
    secrets.resolve.return_value = SimpleNamespace(model="m1")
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


async def test_without_a_chat_model_the_decision_account_gives_verdicts_alone(hass: HomeAssistant):
    data = MagicMock()
    data.health_store = HealthStore()
    data.store.get_settings.return_value = SimpleNamespace(
        decision_provider_id="dec", decision_request_budget=0, decision_timeout_ms=5000)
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
    ids = {"f1": "hf_a", "f2": "hf_b"}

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
