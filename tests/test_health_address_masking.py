"""A Health model outside the home reads log text with its addresses as labels.

Home Assistant logs each failed sign-in with the host and address it came from. For a Health grant
whose acting model is a hosted one, log reads, fault dumps, finding reads and the review's payloads
replace every IP address and that host with a label. A model on a server at home, an ordinary key,
and the scan itself (no acting model) read the text unchanged.
"""

from __future__ import annotations

from datetime import timedelta
import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

from aiohttp import web
from aiohttp.test_utils import make_mocked_request
from homeassistant.components.http import ban
from homeassistant.core import HomeAssistant
from homeassistant.helpers.http import KEY_HASS
from homeassistant.util.dt import utcnow
import pytest

from custom_components.phoenix_mcp.access_key_store import HealthGrantKey
from custom_components.phoenix_mcp.fault_log import _scrub_block
from custom_components.phoenix_mcp.health import triage
from custom_components.phoenix_mcp.health.agent import run_get_finding
from custom_components.phoenix_mcp.health.sections import _excerpt
from custom_components.phoenix_mcp.health.triage import triage_batches
from custom_components.phoenix_mcp.log_read import collect_log_entries, masks_addresses
from custom_components.phoenix_mcp.redaction import mask_addresses
from custom_components.phoenix_mcp.request_authority import acting_model, acting_model_outside_home, note_acting_model
from tests.log_fixtures import attach_log_store, make_log_entry, make_log_store
from tests.runtime_fixtures import make_active_access_key

OUTSIDE = "81.2.69.160"
HOME = "192.168.1.20"


async def _ban_line(hass: HomeAssistant, caplog: pytest.LogCaptureFixture, address: str, host: str) -> str:
    """The warning Home Assistant's own ban middleware logs for one failed sign-in."""
    app = web.Application()
    app[KEY_HASS] = hass
    transport = MagicMock()
    transport.get_extra_info.side_effect = lambda name, default=None: (address, 50000) if name == "peername" else default
    request = make_mocked_request("POST", "/auth/token", headers={"user-agent": "Mozilla/5.0"}, app=app,
                                  transport=transport)
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger=ban.__name__), \
            patch.object(ban, "gethostbyaddr", return_value=(host, [], [])):  # Core cannot: the host name is a reverse DNS lookup outside the test process
        await ban.process_wrong_login(request)
    return next(record.getMessage() for record in caplog.records if record.name == ban.__name__)


def _grant() -> HealthGrantKey:
    return HealthGrantKey(id="health_x", name="Health checkup", access_key_hash="h", created_at=utcnow(),
                          created_by="admin", expires_at=utcnow() + timedelta(hours=1), cap_log_read="allow")


def _as(kind: str | None):
    """Run the block as if this provider kind's model were acting, or none."""
    class Scope:
        def __enter__(self):
            self.marker = acting_model.set((kind, "m") if kind else None)

        def __exit__(self, *_exc):
            acting_model.reset(self.marker)
    return Scope()


async def test_home_assistants_failed_sign_in_line_reads_as_labels(hass: HomeAssistant, caplog):
    line = await _ban_line(hass, caplog, OUTSIDE, "host.example.net")
    assert OUTSIDE in line and "host.example.net" in line
    masked = mask_addresses(line)
    assert "invalid authentication from <public-host> (<public-address>)." in masked
    assert OUTSIDE not in masked and "host.example.net" not in masked
    home = mask_addresses(await _ban_line(hass, caplog, HOME, "laptop.lan"))
    assert "from <local-host> (<local-address>)." in home and "laptop.lan" not in home


@pytest.mark.parametrize(("text", "expected"), [
    (f"connect to {OUTSIDE}:8123 failed", "connect to <public-address>:8123 failed"),
    ("from 10.0.0.5, retrying", "from <local-address>, retrying"),
    ("peer 2a00:1450:4001:82a::200e said no", "peer <public-address> said no"),
    ("peer fe80::1%eth0 said no", "peer <local-address> said no"),
    ("[::1]:8123 refused", "[<local-address>]:8123 refused"),
    (f"mapped ::ffff:{OUTSIDE}", "mapped ::ffff:<public-address>"),
])
def test_every_address_form_becomes_a_label(text, expected):
    assert mask_addresses(text) == expected


@pytest.mark.parametrize("text", [
    "at 12:30:45 the bridge dropped", "device aa:bb:cc:dd:ee:ff left", "firmware version 1.2.3.4 is old",
    "firmware v4.8.0.1 is old", "std::vector overflow", "1.2.3.4.5 is an OID", "999.1.1.1 is not an address",
])
def test_times_macs_versions_and_lookalikes_stay(text):
    assert mask_addresses(text) == text


async def test_a_health_grant_reads_logs_masked_only_for_a_model_outside_home(hass: HomeAssistant, caplog):
    line = await _ban_line(hass, caplog, OUTSIDE, "host.example.net")
    await attach_log_store(hass, make_log_store([make_log_entry(name=ban.__name__, message=line, level=logging.WARNING)]))

    def read(key, search=None):
        page = collect_log_entries(hass, "WARNING", None, None, search, None, None, None, None, 50, None, access_key=key)
        return " ".join(message for entry in page.entries for message in entry["messages"])

    grant, ordinary = _grant(), make_active_access_key()
    ordinary.cap_log_read = "allow"
    with _as("anthropic"):
        assert "<public-address>" in read(grant) and OUTSIDE not in read(grant)
        # Search sees the masked text too, so it cannot confirm a guessed address.
        assert read(grant, search=OUTSIDE) == ""
        assert OUTSIDE in read(ordinary)
    with _as("ollama"):
        assert OUTSIDE in read(grant)
    with _as(None):
        # The scan itself reads with no acting model; its stored report keeps the address.
        assert OUTSIDE in read(grant)


def test_a_fault_dump_read_for_a_hosted_model_is_masked(hass: HomeAssistant):
    block = f"Traceback: connection to {OUTSIDE} reset\n"
    grant = _grant()
    with _as("openai"):
        assert OUTSIDE not in _scrub_block(block, grant, hass) and "<public-address>" in _scrub_block(block, grant, hass)
    with _as("local_openai"):
        assert OUTSIDE in _scrub_block(block, grant, hass)


async def test_the_agent_reads_a_log_finding_masked_unless_its_model_runs_at_home(hass: HomeAssistant, caplog):
    line = await _ban_line(hass, caplog, OUTSIDE, "host.example.net")
    finding = {"ref": "hf_l", "section": "logs", "problem": "log_warnings", "object_kind": "logger",
               "object_id": "http", "name": "http", "evidence": {"samples": [line]}}
    # A slow integration's own log lines, in another section, are read the same way.
    slow = {"ref": "hf_s", "section": "integrations", "problem": "integration_slow_start", "object_kind": "integration",
            "object_id": "http", "name": "HTTP", "evidence": {"samples": [line]}}
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [finding, slow]}))
    for ref in ("hf_l", "hf_s"):
        for kind, present, absent in (("anthropic", "<public-address>", OUTSIDE), ("ollama", OUTSIDE, "<public-address>")):
            with _as(kind):
                content, outcome, _ = await run_get_finding({"ref": ref}, object(), object(), data)
            text = content["content"][0]["text"]
            assert outcome == "allowed" and present in text and absent not in text, (ref, kind, text)


async def test_the_review_payload_masks_log_lines_for_a_model_outside_home(hass: HomeAssistant, caplog):
    line = await _ban_line(hass, caplog, OUTSIDE, "host.example.net")
    scan = {"finished_at": "2026-11-27T08:00:00+00:00",
            "home_events": {"log_events": [{"logger": ban.__name__, "level": "WARNING", "message": line}]},
            "findings": [
                {"ref": "hf_l", "section": "logs", "problem": "log_warnings", "severity": "low", "object_kind": "logger",
                 "object_id": "http", "name": "http", "evidence": {"samples": [line]}},
                {"ref": "hf_d", "section": "devices", "problem": "device_offline", "severity": "low",
                 "object_kind": "device", "object_id": "d1", "name": "Bridge", "evidence": {"host": OUTSIDE}},
                # A slow integration carries its own log lines in another section.
                {"ref": "hf_s", "section": "integrations", "problem": "integration_slow_start", "severity": "low",
                 "object_kind": "integration", "object_id": "http", "name": "HTTP", "evidence": {"samples": [line]}},
            ]}
    outside = str(triage_batches(hass, scan, {}, outside=True))
    at_home = str(triage_batches(hass, scan, {}, outside=False))
    assert "host.example.net" not in outside and outside.count("<public-address>") == 3
    # Only log lines are masked: a device's own address is evidence about the device.
    assert outside.count(OUTSIDE) == 1
    assert at_home.count(OUTSIDE) == 4 and "<public-address>" not in at_home


def test_an_excerpt_never_cuts_an_address_in_half():
    text = "x" * 190 + f" from {OUTSIDE} and more"
    cut = _excerpt(text, 200)
    # A plain cut would end in "81.2", part of an address no pattern recognises any more.
    assert cut == "x" * 190 + " from"
    assert _excerpt("short", 200) == "short"
    assert _excerpt("y" * 250, 200) == "y" * 200


@pytest.mark.parametrize("model", ["gpt-oss:120b-cloud", "glm-4.6:cloud"])
async def test_an_ollama_cloud_model_reads_findings_and_logs_as_labels(hass: HomeAssistant, model):
    """A local Ollama server runs a model with the cloud tag on ollama.com, so it reads what a hosted one does."""
    signin = {"ref": "hf_n", "section": "signin", "problem": "signin_new_place", "object_kind": "user",
              "object_id": "u1", "name": "Ann", "evidence": {"address": OUTSIDE}}
    log = {"ref": "hf_l", "section": "logs", "problem": "failed_login", "object_kind": "system", "object_id": "auth",
           "name": "Failed sign-in", "evidence": {"samples": [
               f"Login attempt or request with invalid authentication from host.example.net ({OUTSIDE})."]}}
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [signin, log]}))
    marker = acting_model.set(("ollama", model))
    try:
        assert acting_model_outside_home() and masks_addresses(_grant())
        texts = [(await run_get_finding({"ref": ref}, object(), object(), data))[0]["content"][0]["text"]
                 for ref in ("hf_n", "hf_l")]
    finally:
        acting_model.reset(marker)
    assert all(OUTSIDE not in text for text in texts), texts
    assert "Ann" not in texts[0] and "host.example.net" not in texts[1], texts


@pytest.mark.parametrize(("base_url", "outside"), [
    ("http://81.2.69.160:11434", True), ("http://192.168.1.20:11434", False), ("http://ollama.local:11434", False),
])
def test_a_local_server_at_a_public_address_is_outside_the_home(base_url, outside):
    """The account's address decides as much as its kind: a public address is not a server at home."""
    marker = acting_model.set(None)
    try:
        note_acting_model(SimpleNamespace(kind="ollama", model="llama3", base_url=base_url))
        assert acting_model_outside_home() is outside and masks_addresses(_grant()) is outside
    finally:
        acting_model.reset(marker)


async def test_the_review_of_an_ollama_cloud_model_sends_log_lines_as_labels(hass: HomeAssistant):
    scan = {"finished_at": "2026-12-03T00:00:00+00:00", "home_events": [], "findings": [{
        "ref": "hf_l", "section": "logs", "problem": "failed_login", "severity": "medium", "object_kind": "system",
        "object_id": "auth", "name": "Failed sign-in", "evidence": {"samples": [
            f"Login attempt or request with invalid authentication from host.example.net ({OUTSIDE})."]}}]}
    data = SimpleNamespace(health_store=SimpleNamespace(verdicts={}))
    store = SimpleNamespace(resolve=lambda *_a, **_kw: SimpleNamespace(
        kind="ollama", model="gpt-oss:120b-cloud", base_url="http://127.0.0.1:11434"))
    seeds: list[str] = []

    async def turn(*_args, **kwargs):
        seeds.append(kwargs["seed"])
        return SimpleNamespace(outcome="ok", review_urls=[], text=json.dumps(
            {"verdicts": [{"id": "f1", "verdict": "real", "severity": "medium", "reason": "Check it."}], "causes": []}))

    with patch.object(triage, "_get_secret_store", AsyncMock(return_value=store)), \
            patch.object(triage, "build_provider", return_value=SimpleNamespace(kind="ollama")), \
            patch.object(triage, "_headless_call_seconds", return_value=30), \
            patch.object(triage, "_run_headless_turn", turn):
        assert await triage.triage_with_model(hass, data, object(), "acct", "gpt-oss:120b-cloud", scan)
    assert seeds and OUTSIDE not in seeds[0] and "host.example.net" not in seeds[0], seeds
