"""The review's model-written text in the reader's language.

The review models write in the language of the panel that started the scan. Translating into
another panel language takes a few calls run together; a translation that loses a number, an
entity ID or a name its source holds is dropped for the source, and the result is kept with the
scan, so asking again makes no call. Translating needs the administrator's Health access.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.core import HomeAssistant
import pytest

from custom_components.phoenix_mcp.admin import health as admin_health
from custom_components.phoenix_mcp.admin.health import PhoenixAdminHealthReportView, PhoenixAdminHealthTranslateView
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.catalog_text import load_catalogs
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import translate, triage
from custom_components.phoenix_mcp.health.language import scan_language, write_in
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.store import HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from tests.runtime_fixtures import make_admin_request


def _scan(**over: object) -> dict:
    findings = [
        {"ref": "hf_a", "name": "Front Door ZB", "section": "batteries", "problem": "battery_low",
         "triage": {"verdict": "real", "reason": "Front Door ZB is at 20% and needs charging soon."}},
        {"ref": "hf_b", "name": "Porch", "triage": {"verdict": "real", "reason": "sensor.porch_motion stopped at 02:42."}},
        # A folded group shares one reason: it is sent once.
        {"ref": "hf_c", "name": "Porch", "triage": {"verdict": "real", "reason": "sensor.porch_motion stopped at 02:42."}},
        {"ref": "hf_d", "name": "Hall"},
    ]
    scan = {"id": "s1", "findings": findings,
            "triage": {"by": "model", "causes": [{"refs": ["hf_b", "hf_c"], "cause": "The coordinator restarted at 02:42."}]},
            "summary": {"text": "x", "items": {"high": [{"text": "Charge Front Door ZB.", "refs": ["hf_a"]}]}}}
    return scan | over


def test_the_review_writes_in_the_scans_language_and_older_scans_wrote_english():
    assert scan_language({}) == "en" and scan_language({"language": "xx"}) == "en"
    assert write_in({}) == "" and write_in({"language": "en"}) == ""
    assert "Simplified Chinese" in write_in({"language": "zh-Hans"})
    # Names are Home Assistant's, not prose: the review keeps them as written.
    assert "untranslated" in write_in({"language": "zh-Hans"})


async def test_each_review_prompt_asks_for_the_scans_language(hass: HomeAssistant):
    systems: list[str] = []

    async def turn(*_a, **kw):
        systems.append(kw["system"])
        return SimpleNamespace(text=json.dumps({"verdicts": [{"id": "f1", "verdict": "real"}]}))

    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind="anthropic"))
    data = SimpleNamespace(health_store=SimpleNamespace(verdicts={}))
    scan = {"language": "ja", "findings": [{"ref": "hf_a", "section": "devices", "problem": "device_offline",
                                            "severity": "medium", "name": "Hall", "params": {}}]}
    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=store)), \
         patch.object(triage, "build_provider", return_value=object()), \
         patch.object(triage, "_headless_call_seconds", return_value=30), \
         patch.object(triage, "_run_headless_turn", turn):
        await triage.triage_with_model(hass, data, object(), "acct", None, scan)
    assert "in Japanese" in systems[0]


def test_every_distinct_model_text_is_sent_once():
    assert translate.written_texts(_scan()) == [
        "Front Door ZB is at 20% and needs charging soon.", "sensor.porch_motion stopped at 02:42.",
        "The coordinator restarted at 02:42.", "Charge Front Door ZB."]
    # A summary kept as plain text goes paragraph by paragraph.
    plain = _scan(summary={"text": "One.\n\nTwo."}, triage={})
    assert translate.written_texts(plain)[-2:] == ["One.", "Two."]


def test_a_translation_must_keep_every_number_entity_id_and_name():
    names = ["Front Door ZB"]
    source = "Front Door ZB is at 20% since 02:42; sensor.front_door_battery reads 2.5 V."
    assert translate.faithful(source, "Front Door ZB 自 02:42 起为 20%；sensor.front_door_battery 读数 2,5 V。", names)
    # A month the language writes as a number is an added number, which is allowed.
    assert translate.faithful("Offline since 26 November.", "自 11月26日 起离线。", names)
    # A month written as a number may become a name; the day and time may not be lost.
    month = "多个设备在 11 月 22 日 14:51 一起离线。"
    assert translate.faithful(month, "Several devices went offline together on November 22 at 14:51.", names)
    assert translate.faithful("기기가 11월 22일에 꺼졌습니다.", "The device went off on November 22.", names)
    assert not translate.faithful(month, "Several devices went offline together on November 23 at 14:51.", names)
    assert not translate.faithful(month, "Several devices went offline together on November 22.", names)
    # A duration in months is not a month: "3 个月" keeps its 3.
    assert not translate.faithful("已离线 3 个月。", "Offline for months.", names)
    assert not translate.faithful("12 个设备在 3 月离线。", "Devices went offline in March.", names)
    assert not translate.faithful(source, "Front Door ZB 自 02:42 起为 30%；sensor.front_door_battery 读数 2,5 V。", names)
    assert not translate.faithful(source, "Front Door ZB 自 02:42 起为 20%；传感器读数 2,5 V。", names)
    assert not translate.faithful(source, "前门 ZB 自 02:42 起为 20%；sensor.front_door_battery 读数 2,5 V。", names)
    # Abbreviations, decimals and versions are not entity IDs.
    assert translate.faithful("e.g. v6.1.1 at 2.5 V.", "例如 v6.1.1，2,5 V。", names)
    # Full-width digits count as the same digits.
    assert translate.faithful("At 20%.", "２０％。", names)


def test_the_texts_split_into_parts_in_order_and_none_lost():
    texts = [f"text {index} " * (index + 1) for index in range(10)]
    parts = translate._parts(texts, 3)
    assert len(parts) == 3 and [text for part in parts for text in part] == texts
    assert translate._parts(["one"], 3) == [["one"]]


def test_the_glossary_uses_home_assistants_own_terms():
    load_catalogs()
    assert "Integration = 集成" in translate.glossary("zh-Hans")
    assert translate.glossary("en") == "none"


async def test_parts_run_together_and_a_translation_that_fails_its_check_shows_as_written(hass: HomeAssistant):
    load_catalogs()
    seeds: list[dict] = []

    async def turn(*_a, **kw):
        ids = json.loads(kw["seed"])
        seeds.append(ids)
        out = {}
        for row_id, text in ids.items():
            # The model changes one number: that one is dropped.
            out[row_id] = "ZH " + text.replace("20%", "30%")
        return SimpleNamespace(text=json.dumps(out, ensure_ascii=False))

    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(model="m1", kind="anthropic"))
    with patch.object(translate, "_get_secret_store", AsyncMock(return_value=store)), \
         patch.object(translate, "build_provider", return_value=object()), \
         patch.object(translate, "_headless_call_seconds", return_value=30), \
         patch.object(translate, "_run_headless_turn", turn):
        result = await translate.translate_scan(hass, MagicMock(), object(), "acct", None, _scan(), "zh-Hans")
    assert len(seeds) == 3
    assert result["model"] == "m1" and (result["total"], result["kept"]) == (4, 3)
    assert "Front Door ZB is at 20% and needs charging soon." not in result["texts"]
    assert result["texts"]["Charge Front Door ZB."] == "ZH Charge Front Door ZB."


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.ready = True
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


def _request(body: dict) -> MagicMock:
    return make_admin_request(body=json.dumps(body).encode())


async def test_translating_needs_health_access_and_is_kept_for_the_report(hass: HomeAssistant, health):
    health.health_store.add_scan(_scan(language="en"))
    view = PhoenixAdminHealthTranslateView()
    view.hass = hass
    refused = await view.post(_request({"language": "zh-Hans"}))
    assert refused.status == 409 and "healthNoGrant" in refused.text

    result = {"model": "m1", "texts": {"Charge Front Door ZB.": "为 Front Door ZB 充电。"}, "total": 4, "kept": 1}
    call = AsyncMock(return_value=result)
    with patch.object(health.health, "grant_for", return_value=object()), \
         patch.object(admin_health, "health_model", AsyncMock(return_value=("acct", None))), \
         patch.object(admin_health, "translate_scan", call):
        done = await view.post(_request({"language": "zh-Hans"}))
        # Asked again, or for the language it was written in, no model call is made.
        again = await view.post(_request({"language": "zh-Hans"}))
        same = await view.post(_request({"language": "en"}))
    assert done.status == again.status == same.status == 200
    assert call.await_count == 1 and call.await_args.args[-1] == "zh-Hans"
    assert json.loads(again.text)["translation"] == result and json.loads(same.text)["translation"] is None
    assert health.health_store.last_scan["translations"]["zh-Hans"] == result

    report_view = PhoenixAdminHealthReportView()
    report_view.hass = hass
    request = make_admin_request()
    request.query = {"language": "zh-Hans"}
    with patch.object(admin_health, "chat_accounts", AsyncMock(return_value=1)):
        body = json.loads((await report_view.get(request)).text)
    assert body["translation"] == result and body["scan"]["language"] == "en"


async def test_a_failed_translation_says_so_and_keeps_nothing(hass: HomeAssistant, health):
    health.health_store.add_scan(_scan())
    view = PhoenixAdminHealthTranslateView()
    view.hass = hass
    with patch.object(health.health, "grant_for", return_value=object()), \
         patch.object(admin_health, "health_model", AsyncMock(return_value=("acct", None))), \
         patch.object(admin_health, "translate_scan",
                      AsyncMock(side_effect=admin_health.HealthModelError("provider", "429"))):
        failed = await view.post(_request({"language": "de"}))
    assert failed.status == 503 and "healthTranslateFailed" in failed.text
    assert "translations" not in health.health_store.last_scan
