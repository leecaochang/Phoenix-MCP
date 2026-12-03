"""Control, previews and redaction honor the pass-through Assist-exposure filter.

A pass-through access key with use_assist_exposure reaches only entities exposed
to Assist, for actions as for reads, as HA's own Assist does. Each check runs the
same request with the filter off as well, so a refusal is the filter and not a
broken fixture. The exposure lookup writes HA records on first sight and is
loop-only: worker threads take no scope decision, which a static guard pins.
"""

from __future__ import annotations

import ast
import collections
import logging
import pathlib
import threading
from unittest.mock import AsyncMock, patch

from homeassistant.components.homeassistant.exposed_entities import DATA_EXPOSED_ENTITIES, async_expose_entity

from custom_components.phoenix_mcp import policy_engine
from custom_components.phoenix_mcp.redaction import redact_inaccessible_entity_ids_in_text
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.policy_engine import Permission, resolve
from tests.runtime_fixtures import exposure_body as _body, exposure_data as _data, exposure_key as _key


def _turn_on(target: dict) -> dict:
    return {"service": {"domain": "light", "name": "turn_on"}, "targets": [target]}


async def test_call_service_never_acts_on_an_unexposed_entity(home, related):
    _, _, shown, hidden = related
    calls = AsyncMock()
    home.services.async_register("light", "turn_on", calls)
    result, outcome, _ = await _call_tool("call_service", _turn_on({"kind": "entity", "ids": [hidden]}), _key(), home, _data())
    assert outcome == "denied" and calls.await_count == 0, result
    _, outcome, _ = await _call_tool("call_service", _turn_on({"kind": "entity", "ids": [hidden]}), _key(filtered=False), home, _data())
    assert outcome == "allowed" and calls.await_count == 1


async def test_call_service_by_area_acts_and_reports_only_exposed(home, related):
    area, _, shown, hidden = related
    calls = AsyncMock()
    home.services.async_register("light", "turn_on", calls)
    result = await _call_tool("call_service", _turn_on({"kind": "area", "ids": [area.id]}), _key(), home, _data())
    assert result[1] == "allowed", result
    assert calls.await_args.args[0].data["entity_id"] == [shown]
    assert [row["entity_id"] for row in _body(result)["targets"]["states_after_call"]] == [shown]
    result = await _call_tool("call_service", _turn_on({"kind": "area", "ids": [area.id]}), _key(filtered=False), home, _data())
    assert sorted(calls.await_args.args[0].data["entity_id"]) == sorted([shown, hidden])


async def test_dry_run_service_reveals_no_unexposed_target(home, related):
    _, _, shown, hidden = related
    args = {"service": {"domain": "light", "name": "turn_on"}, "targets": [{"kind": "entity", "ids": [shown, hidden]}]}
    body = _body(await _call_tool("dry_run_service", args, _key(), home, _data()))
    assert body["resolved_entities"] == [shown]
    body = _body(await _call_tool("dry_run_service", args, _key(filtered=False), home, _data()))
    assert sorted(body["resolved_entities"]) == sorted([shown, hidden])


def _registry_key(*, filtered: bool = True):
    key = _key(filtered=filtered)
    for cap in ("cap_registry_read", "cap_registry_write", "cap_integration_write", "cap_statistics_write"):
        setattr(key, cap, "allow")
    return key


def _registry_data():
    from unittest.mock import MagicMock

    from custom_components.phoenix_mcp.data import PhoenixData
    from custom_components.phoenix_mcp.version_store import VersionStore
    from tests.runtime_fixtures import mesa_off_store

    return PhoenixData(store=mesa_off_store(), rate_limiter=MagicMock(), audit=MagicMock(), mesa=None,
                       versions=VersionStore())


def _unexposed_device(hass):
    """An integration whose one device carries one unexposed light, plus an empty area and a label."""
    from homeassistant.helpers import area_registry as ar
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import label_registry as lr
    from pytest_homeassistant.common import MockConfigEntry

    area = ar.async_get(hass).async_create("Vault")
    label = lr.async_get(hass).async_create("Secret")
    entry = MockConfigEntry(domain="test", title="Vault integration", data={})
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("test", "vault")})
    light = er.async_get(hass).async_get_or_create("light", "test", "vault", device_id=device.id, config_entry=entry)
    hass.states.async_set(light.entity_id, "off")
    async_expose_entity(hass, "conversation", light.entity_id, False)
    return area, label, entry, device


async def test_registry_writes_never_reach_an_object_the_filter_hides(home):
    """Device, integration, label, location and orphan-statistic writes stop at the Assist filter.

    The unfiltered key reaches the same device and integration, so the refusal is the filter.
    """
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    area, label, entry, device = _unexposed_device(home)
    data = _registry_data()

    async def outcome(tool, args, *, filtered=True):
        return (await _call_tool(tool, args, _registry_key(filtered=filtered), home, data))[1]

    relabel = {"device_id": device.id, "changes": {"add_labels": [label.label_id]}}
    assert await outcome("set_device", relabel) == "denied"
    assert await outcome("set_integration", {"entry_id": entry.entry_id, "title": "Renamed"}) in ("denied", "not_found")
    assert await outcome("set_label_or_category",
                         {"kind": "label", "operation": "create", "changes": {"name": "New"}}) == "denied"
    assert await outcome("set_area_or_floor",
                         {"kind": "area", "operation": "delete", "location_id": area.id}) == "denied"
    recorder = MagicMock()
    recorder.async_add_executor_job = AsyncMock(return_value=SimpleNamespace(
        metadata={"unit_of_measurement": "W", "has_mean": False, "has_sum": True, "source": "recorder"},
        issues=({"type": "units_changed", "data": {}},), anchor_sum=None, rows=[]))
    with patch("custom_components.phoenix_mcp.tools.statistics_repair.require_component"), \
            patch("homeassistant.components.recorder.get_instance", return_value=recorder), \
            patch("homeassistant.components.recorder.statistics.async_clear_statistics", create=True):
        assert await outcome("repair_statistic", {"operation": "clear", "statistic_id": "sensor.gone"}) == "not_found"

    assert await outcome("set_device", relabel, filtered=False) == "allowed"
    assert await outcome("set_integration", {"entry_id": entry.entry_id, "title": "Renamed"}, filtered=False) == "allowed"


async def test_a_device_with_every_entity_exposed_stays_writable_under_the_filter(home):
    _, label, _, device = _unexposed_device(home)
    from homeassistant.helpers import entity_registry as er

    for item in er.async_entries_for_device(er.async_get(home), device.id):
        async_expose_entity(home, "conversation", item.entity_id, True)
    relabel = {"device_id": device.id, "changes": {"add_labels": [label.label_id]}}
    result = await _call_tool("set_device", relabel, _registry_key(), home, _registry_data())
    assert result[1] == "allowed", result


async def test_list_labels_shows_only_labels_on_exposed_holders(home):
    from homeassistant.helpers import entity_registry as er
    from homeassistant.helpers import label_registry as lr

    _, held, _, device = _unexposed_device(home)
    [light] = er.async_entries_for_device(er.async_get(home), device.id)
    er.async_get(home).async_update_entity(light.entity_id, labels={held.label_id})
    lr.async_get(home).async_create("Unused")

    async def names(filtered):
        result = await _call_tool("list_labels", {}, _registry_key(filtered=filtered), home, _data())
        assert result[1] == "allowed", result
        return {row["name"] for row in _body(result)["labels"]}

    assert await names(True) == set()
    assert await names(False) == {"Secret", "Unused"}


async def test_describe_entity_writable_follows_household_control(home, related):
    """A household caller who may only read an entity is not told it is writable."""
    _, _, shown, _ = related

    class _ReadOnlyHousehold:
        def entity_access(self, _entity_id):
            return True, False

    with patch("custom_components.phoenix_mcp.policy_engine.household_authority") as current:
        current.get.return_value = _ReadOnlyHousehold()
        body = _body(await _call_tool("describe_entity", {"entity_id": shown}, _key(filtered=False), home, _data()))
    assert body["writable"] is False


_RAW_PASS_THROUGH_ALLOWED = {
    # The key reporting its own setting back to itself.
    ("system.py", "_tool_get_capability_summary"),
}


def test_no_tool_lets_the_raw_pass_through_flag_decide_scope():
    """Tools ask full_pass_through or a resolver; the raw flag skips the Assist filter and household limits."""
    root = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "phoenix_mcp" / "tools"
    found = set()
    for path in root.glob("*.py"):
        tree = ast.parse(path.read_text())
        for function in (n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))):
            if any(isinstance(n, ast.Attribute) and n.attr == "pass_through" and isinstance(n.ctx, ast.Load)
                   for n in ast.walk(function)):
                found.add((path.name, function.name))
    assert found - _RAW_PASS_THROUGH_ALLOWED == set()
    assert _RAW_PASS_THROUGH_ALLOWED <= found, "an allowance outlived its read"


async def test_an_unexposed_automation_is_not_a_visible_consumer(home, related):
    _, automation, shown, _ = related
    async_expose_entity(home, "conversation", automation, False)
    scope = {"scope": {"kind": "entity", "id": shown}}
    assert _body(await _call_tool("get_relationships", scope, _key(), home, _data()))["consumers"] == []
    consumers = _body(await _call_tool("get_relationships", scope, _key(filtered=False), home, _data()))["consumers"]
    assert [c["kind"] for c in consumers] == ["automation"]


async def test_text_redaction_hides_unexposed_ids(home, related):
    _, _, shown, hidden = related
    text = f"{shown} and {hidden}"
    assert redact_inaccessible_entity_ids_in_text(text, _key(), home) == f"{shown} and <redacted-entity>"
    assert redact_inaccessible_entity_ids_in_text(text, _key(filtered=False), home) == text


async def test_off_loop_exposure_check_fails_closed_without_recording(home, related, caplog):
    _, _, shown, _ = related
    policy_engine._off_loop_reported = False
    assert resolve(shown, _key(), home) == Permission.WRITE
    before = dict(home.data[DATA_EXPOSED_ENTITIES].entities)
    result: list = []
    worker = threading.Thread(target=lambda: result.append(resolve(shown, _key(), home)))
    with caplog.at_level(logging.ERROR):
        worker.start()
        worker.join()
    assert result == [Permission.NO_ACCESS]
    assert "off the event loop" in caplog.text
    assert dict(home.data[DATA_EXPOSED_ENTITIES].entities) == before


async def test_esphome_listing_decides_scope_on_the_loop(home):
    from custom_components.phoenix_mcp.tools import esphome
    loop_thread = threading.get_ident()
    seen: list[int] = []

    def in_scope(*_args, **_kwargs):
        seen.append(threading.get_ident())
        return True

    with patch.object(esphome, "_esphome_files", return_value=[{"file": "a.yaml", "bytes": 1, "device": None}]), \
            patch.object(esphome, "_esphome_file_in_scope", side_effect=in_scope):
        rows = await esphome._esphome_listing(home, _key())
    assert rows and seen == [loop_thread]


_SCOPE_DECISIONS = {
    "resolve", "resolve_read", "resolve_registry_access", "_resolve_access_key_access", "_assist_exposed",
    "assist_expose_check", "filter_entities_for_access_key", "build_permitted_states",
    "resolve_service_targets", "resolve_intent_entities", "filter_service_response",
    "redact_inaccessible_entity_ids_in_text", "visible_entity_ids", "_esphome_file_in_scope",
}
_GENERIC = {"get", "read", "record", "result", "done", "event", "text", "start", "items", "values", "keys",
            "update", "pop", "append", "add", "load", "save", "run", "call", "write", "close", "check"}


def test_no_worker_thread_takes_a_scope_decision():
    """Executor jobs must not reach a scope decision; the exposure lookup is loop-only."""
    root = pathlib.Path(__file__).resolve().parent.parent / "custom_components" / "phoenix_mcp"
    trees = [ast.parse(path.read_text()) for path in root.rglob("*.py") if "mesa_core" not in path.parts]
    defined = collections.Counter(node.name for tree in trees for node in ast.walk(tree)
                                  if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)))

    def callee(func: ast.expr) -> str | None:
        name = func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else None
        if name in _GENERIC or (isinstance(func, ast.Attribute) and defined.get(name) != 1):
            return None
        return name

    calls: dict[str, set[str]] = collections.defaultdict(set)
    jobs: list[str] = []
    for tree in trees:
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for call in (sub for sub in ast.walk(node) if isinstance(sub, ast.Call)):
                if name := callee(call.func):
                    calls[node.name].add(name)
                if getattr(call.func, "attr", getattr(call.func, "id", None)) in ("async_add_executor_job", "to_thread"):
                    target = call.args[0] if call.args else None
                    inner = [c.func for c in ast.walk(target) if isinstance(c, ast.Call)] if isinstance(target, (ast.Lambda, ast.Call)) else [target]
                    jobs.extend(n for f in inner if f is not None and (n := callee(f)))

    def path_to_decision(name: str, seen: tuple = ()) -> list[str] | None:
        if name in _SCOPE_DECISIONS:
            return [name]
        if name in seen or not defined.get(name):
            return None
        for child in sorted(calls.get(name, ())):
            if found := path_to_decision(child, (*seen, name)):
                return [name, *found]
        return None

    offenders = [path for job in sorted(set(jobs)) if (path := path_to_decision(job))]
    assert not offenders, offenders
