"""A log bucket whose lines name several integrations is filed under each of them.

Home Assistant's system log merges lines with the same logger, source line and root cause into one
bucket and keeps up to five distinct messages, so the setup failures of two integrations share one
bucket. Each integration named gets its own finding, counted by its own lines, and excluding one of
them leaves the other reported.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings

_MERGED = {"logger": "homeassistant.setup", "level": "ERROR", "occurrences": 3, "messages": [
    "Setup failed for custom integration 'uix': Integration not found.",
    "Setup failed for 'zha': Invalid config.",
    "Setup failed for custom integration 'uix': Integration not found again."]}


def _ctx(hass, exclusions=None) -> ScanContext:
    data = SimpleNamespace(health_store=SimpleNamespace(first_seen={}))
    return ScanContext(hass, data, MagicMock(), HealthSettings(), exclusions or {}, frozenset(), utcnow())


async def _logs(hass, ctx, buckets):
    async def call(_name, args):
        if args.get("source") == "fault_log":
            return {}
        return {"entries": buckets}
    return await sections.logs(ctx, call)


async def test_each_integration_of_a_merged_bucket_is_reported_with_its_own_lines(hass):
    findings = {f.object_id: f for f in await _logs(hass, _ctx(hass), [_MERGED])}
    assert set(findings) == {"uix", "zha"}
    assert findings["uix"].params["errors"] == 2 and findings["zha"].params["errors"] == 1
    assert findings["zha"].evidence["samples"] == ["Setup failed for 'zha': Invalid config."]


async def test_a_bucket_naming_one_integration_keeps_its_whole_count(hass):
    bucket = _MERGED | {"messages": _MERGED["messages"][:1], "occurrences": 7}
    findings = await _logs(hass, _ctx(hass), [bucket])
    assert [(f.object_id, f.params["errors"]) for f in findings] == [("uix", 7)]


async def test_excluding_the_first_integration_does_not_hide_the_second(hass):
    ctx = _ctx(hass, {"integrations": ["uix"]})
    findings = await _logs(hass, ctx, [_MERGED])
    assert [f.object_id for f in findings] == ["zha"]
    # The excluded integration's line does not reach the reviewer's home events either.
    assert [event["message"] for event in ctx.shared["log_events"]] == ["Setup failed for 'zha': Invalid config."]
