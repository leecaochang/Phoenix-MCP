"""A run that stops in a script is traced to that script: its finding names the script, and the Health
agent reads the script's own finding and fix beside it.

Runs real automations and scripts, so the links read are the ones Home Assistant records.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.json import JSONEncoder
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from tests.runtime_fixtures import run_buckets

from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import DOMAIN, HEALTH_FINDING_TOOL, RULE_HIDE
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.agent import health_instructions
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.fixes import health_call_refusal
from custom_components.phoenix_mcp.health.manager import HealthManager
from custom_components.phoenix_mcp.health.scan import build_scope
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

OUTER, MIDDLE, INNER = "automation.announce", "script.play_audio", "script.speak"


@pytest.fixture
async def health(hass: HomeAssistant, access_key_store):
    data = PhoenixData(store=access_key_store, rate_limiter=RateLimiter(), audit=MagicMock(spec=AuditLog), hass=hass)
    data.health_store = HealthStore()
    data.health = HealthManager(hass, data, data.health_store)
    hass.data[DOMAIN] = data
    yield data
    data.health.async_unload()


@pytest.fixture
async def key(hass, health):
    admin = await hass.auth.async_create_user("Admin", group_ids=["system-admin"])
    return await health.health.async_start(admin.id)


async def _run(hass: HomeAssistant, *, inner: list | None = None, outer: list | None = None) -> None:
    """Run an automation that calls a script that calls another, whose action raises."""
    async def broken(_call: ServiceCall) -> None:
        raise HomeAssistantError("failed to init decoder")

    hass.services.async_register("test", "broken", broken)
    assert await async_setup_component(hass, "script", {"script": {
        "play_audio": {"alias": "Play Audio", "sequence": [{"action": INNER}]},
        "speak": {"alias": "Speak", "sequence": inner or [{"action": "test.broken"}]}}})
    assert await async_setup_component(hass, "automation", {"automation": [{
        "id": "announce", "alias": "Announce", "triggers": [{"trigger": "event", "event_type": "go"}],
        "actions": outer or [{"action": MIDDLE}]}]})
    await hass.async_block_till_done()
    hass.bus.async_fire("go")
    await hass.async_block_till_done()


async def _findings(hass, health, key, prohibited=frozenset()) -> dict:
    ctx = ScanContext(hass, health, key, HealthSettings(), {}, prohibited, utcnow())
    return {f.object_id: f.seal().to_dict() for f in await sections.automations(ctx) if f.problem == "automation_failing"}


async def _read(hass, health, key, finding) -> dict:
    result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": finding["ref"]}, key, hass, health)
    assert outcome == "allowed"
    return json.loads(result["content"][0]["text"])


async def test_a_failure_is_followed_to_the_innermost_script(hass, health, key):
    await _run(hass)
    found = await _findings(hass, health, key)
    assert found[OUTER]["evidence"]["failed_in"] == found[MIDDLE]["evidence"]["failed_in"] == INNER
    assert "failed_in" not in found[INNER]["evidence"]


async def test_runs_restored_after_a_restart_are_followed(hass, health, key):
    from homeassistant.components.trace.const import DATA_TRACE
    from homeassistant.components.trace.models import RestoredTrace

    await _run(hass)
    for buckets in hass.data[DATA_TRACE].values():
        for held in run_buckets(buckets):
            for run_id, trace in list(held.items()):
                held[run_id] = RestoredTrace(json.loads(json.dumps(trace.as_dict(), cls=JSONEncoder)))
    assert (await _findings(hass, health, key))[OUTER]["evidence"]["failed_in"] == INNER


async def test_an_automation_that_fails_by_itself_names_no_script(hass, health, key):
    """The script it ran first finished; the step that failed is the automation's own."""
    await _run(hass, inner=[{"variables": {"done": True}}], outer=[{"action": MIDDLE}, {"action": "test.broken"}])
    found = await _findings(hass, health, key)
    assert list(found) == [OUTER] and "failed_in" not in found[OUTER]["evidence"]


async def test_a_hidden_script_is_never_named(hass, health, key):
    await _run(hass)
    found = await _findings(hass, health, key, prohibited=frozenset({INNER}))
    assert found[OUTER]["evidence"]["failed_in"] == MIDDLE
    found = await _findings(hass, health, key, prohibited=frozenset({MIDDLE}))
    assert "failed_in" not in found[OUTER]["evidence"]


async def test_the_agent_reads_the_scripts_own_finding_and_may_use_its_fix(hass, health, key):
    await _run(hass)
    found = await _findings(hass, health, key)
    health.health_store.add_scan({"findings": list(found.values())})
    key.health_scope = build_scope(list(found.values()), frozenset(), key)

    body = await _read(hass, health, key, found[OUTER])
    [related] = body["related"]
    assert (related["relation"], related["ref"], related["object_id"]) == ("cause", found[INNER]["ref"], INNER)
    assert related["fix"] == {"tool": "edit_script", "target": "speak", "open": True}
    edit = {"script_id": related["fix"]["target"], "config": {}, "expected_hash": "h"}
    assert health_call_refusal(key.health_scope, related["fix"]["tool"], edit) is None

    back = await _read(hass, health, key, found[INNER])
    assert {(item["relation"], item["object_id"]) for item in back["related"]} == {("affected", OUTER), ("affected", MIDDLE)}
    assert "not only the one you were asked about" in health_instructions()


async def test_an_ignored_script_finding_is_named_with_its_fix_closed(hass, health, key):
    await _run(hass)
    found = await _findings(hass, health, key)
    health.health_store.add_scan({"findings": list(found.values())})
    key.health_scope = build_scope([item for item in found.values() if item["object_id"] != INNER], frozenset(), key)
    [related] = (await _read(hass, health, key, found[OUTER]))["related"]
    assert related["fix"]["open"] is False


async def test_a_script_hidden_after_the_scan_leaves_the_answer(hass, health, key):
    await _run(hass)
    found = await _findings(hass, health, key)
    health.health_store.add_scan({"findings": list(found.values())})
    await health.rules.async_set(hass, "entities", INNER, RULE_HIDE)
    body = await _read(hass, health, key, found[OUTER])
    assert INNER not in json.dumps(body) and "related" not in body
    _result, outcome, _ = await _call_tool(HEALTH_FINDING_TOOL, {"ref": found[INNER]["ref"]}, key, hass, health)
    assert outcome == "not_found"


async def test_only_errors_since_the_last_clean_run_count(hass, health, key):
    """An automation that failed and then finished cleanly got over it: Home Assistant 2027.1 keeps the last
    errors apart from the good runs, so an old error would otherwise read as failing for a week."""
    broken = {"now": True}

    async def flaky(_call: ServiceCall) -> None:
        if broken["now"]:
            raise HomeAssistantError("device did not answer")

    hass.services.async_register("test", "flaky", flaky)
    assert await async_setup_component(hass, "automation", {"automation": [{
        "id": "porch", "alias": "Porch", "triggers": [{"trigger": "event", "event_type": "go"}],
        "actions": [{"action": "test.flaky"}]}]})
    await hass.async_block_till_done()

    async def fire() -> None:
        hass.bus.async_fire("go")
        await hass.async_block_till_done()

    await fire()
    assert (await _findings(hass, health, key))["automation.porch"]["params"]["count"] == 1
    broken["now"] = False
    await fire()
    assert "automation.porch" not in await _findings(hass, health, key)
    broken["now"] = True
    await fire()
    await fire()
    assert (await _findings(hass, health, key))["automation.porch"]["params"]["count"] == 2
