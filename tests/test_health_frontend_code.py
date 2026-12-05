"""Security Checkup: code Home Assistant's pages load from another site.

Dashboard resources, extra frontend modules and custom panels are read from configuration only;
an address on another site is one finding, Medium unless https names a fixed version. A finding
keeps scheme, host and path, never credentials, a query string or a fragment.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.components.frontend import DATA_EXTRA_JS_URL_ES5, DATA_EXTRA_MODULE_URL, UrlManager
from homeassistant.components.panel_custom import async_register_panel
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.health import frontend_code, sections
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.ws_dispatch import LovelaceResources


def _ctx(hass: HomeAssistant) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, cover=lambda name: covers.setdefault(name, Coverage()), covers=covers)


@pytest.mark.parametrize(("url", "expected"), [
    ("/local/card.js", None),
    ("/hacsfiles/card-mod/card-mod.js", None),
    ("local/card.js", None),
    ("https://ha.example.org/local/card.js", None),
    ("https://cdn.jsdelivr.net/npm/card-mod@latest/card-mod.js",
     {"url": "https://cdn.jsdelivr.net/npm/card-mod@latest/card-mod.js", "host": "cdn.jsdelivr.net", "pinned": False}),
    ("https://cdn.jsdelivr.net/npm/card-mod@3.4.3/card-mod.js?v=1",
     {"url": "https://cdn.jsdelivr.net/npm/card-mod@3.4.3/card-mod.js", "host": "cdn.jsdelivr.net", "pinned": True}),
    ("https://github.com/o/r/releases/download/v1.2.0/card.js",
     {"url": "https://github.com/o/r/releases/download/v1.2.0/card.js", "host": "github.com", "pinned": True}),
    ("https://raw.githubusercontent.com/o/r/main/card.js",
     {"url": "https://raw.githubusercontent.com/o/r/main/card.js", "host": "raw.githubusercontent.com", "pinned": False}),
    ("https://raw.githubusercontent.com/o/r/" + "a" * 40 + "/card.js",
     {"url": "https://raw.githubusercontent.com/o/r/" + "a" * 40 + "/card.js", "host": "raw.githubusercontent.com",
      "pinned": True}),
    ("https://example.com/chart-4.4.1.min.js",
     {"url": "https://example.com/chart-4.4.1.min.js", "host": "example.com", "pinned": True}),
    ("http://example.com/chart-4.4.1.min.js",
     {"url": "http://example.com/chart-4.4.1.min.js", "host": "example.com", "pinned": False}),
    ("//cdn.example.com/x.js#frag", {"url": "https://cdn.example.com/x.js", "host": "cdn.example.com", "pinned": False}),
    ("https://user:hunter2@Cards.Example.com:8443/x.js?token=abc",
     {"url": "https://cards.example.com:8443/x.js", "host": "cards.example.com", "pinned": False}),
])
def test_an_address_on_another_site_keeps_only_scheme_host_and_path(url, expected):
    assert frontend_code.remote_address(url, {"ha.example.org"}) == expected


def test_a_broken_address_is_not_another_site():
    assert frontend_code.remote_address("https://[::1/x.js", set()) is None


async def _scan(hass: HomeAssistant, resources: LovelaceResources | None) -> tuple[list, dict]:
    ctx = _ctx(hass)
    with patch.object(frontend_code, "async_lovelace_resources", AsyncMock(return_value=resources)):
        found = await frontend_code.remote_code(ctx)
    return found, ctx.covers


async def test_resources_modules_and_panels_each_name_their_remote_code(hass: HomeAssistant):
    await hass.config.async_update(external_url="https://ha.example.org")
    hass.data[DATA_EXTRA_MODULE_URL] = UrlManager(lambda *_: None, [
        "https://unpkg.com/some-module@2.0.0/index.js", "/local/mine.js"])
    hass.data[DATA_EXTRA_JS_URL_ES5] = UrlManager(lambda *_: None, ["https://legacy.example.com/es5.js"])
    await async_register_panel(hass, "remote_panel", "remote-panel", module_url="https://panels.example.com/p.js?key=1")
    await async_register_panel(hass, "own_panel", "own-panel", module_url="/local/own.js")
    resources = LovelaceResources("storage", [
        {"id": "1", "type": "module", "url": "https://cdn.jsdelivr.net/npm/card-mod@latest/card-mod.js"},
        {"id": "2", "type": "module", "url": "https://cdn.jsdelivr.net/npm/mushroom@4.0.0/dist/mushroom.js"},
        {"id": "3", "type": "css", "url": "https://fonts.example.com/font.css"},
        {"id": "4", "type": "module", "url": "/hacsfiles/button-card/button-card.js"},
        {"id": "5", "type": "js", "url": "https://ha.example.org/local/served-here.js"},
    ])
    found, covers = await _scan(hass, resources)
    rows = {(f.params["source"], f.evidence["url"]): (f.severity, f.manual, f.name) for f in found}
    assert rows == {
        ("resource", "https://cdn.jsdelivr.net/npm/card-mod@latest/card-mod.js"):
            ("medium", "remote_code_resource", "cdn.jsdelivr.net/card-mod.js"),
        ("resource", "https://cdn.jsdelivr.net/npm/mushroom@4.0.0/dist/mushroom.js"):
            ("low", "remote_code_resource", "cdn.jsdelivr.net/mushroom.js"),
        ("module", "https://unpkg.com/some-module@2.0.0/index.js"): ("low", "remote_code_yaml", "unpkg.com/index.js"),
        ("module", "https://legacy.example.com/es5.js"): ("medium", "remote_code_yaml", "legacy.example.com/es5.js"),
        ("panel", "https://panels.example.com/p.js"): ("medium", "remote_code_yaml", "panels.example.com/p.js"),
    }
    assert {(f.section, f.problem, f.object_kind) for f in found} == {
        ("core_changes", "frontend_code_remote", "frontend_code")}
    assert "key=1" not in json.dumps([f.__dict__ for f in found], default=str)
    assert covers["core_changes"].checked >= 9 and covers["core_changes"].not_checked == 0


async def test_a_yaml_resource_is_fixed_in_yaml_and_its_secret_never_shown(hass: HomeAssistant):
    resources = LovelaceResources("yaml", [
        {"type": "module", "url": "https://user:s3cret@cards.example.com/c.js?token=t0ken"}])
    found, _ = await _scan(hass, resources)
    assert [(f.manual, f.evidence) for f in found] == [
        ("remote_code_yaml", {"url": "https://cards.example.com/c.js", "host": "cards.example.com"})]
    text = json.dumps([f.__dict__ for f in found], default=str)
    assert "s3cret" not in text and "t0ken" not in text and "user" not in text


async def test_unreadable_resources_are_not_checked_and_nothing_remote_is_no_finding(hass: HomeAssistant):
    found, covers = await _scan(hass, None)
    assert found == [] and covers["core_changes"].not_checked == 1
    found, covers = await _scan(hass, LovelaceResources("storage", [{"id": "1", "type": "module", "url": "/local/a.js"}]))
    assert found == [] and covers["core_changes"].not_checked == 0


async def test_the_same_address_twice_is_one_finding(hass: HomeAssistant):
    url = "https://cdn.example.com/a.js"
    found, _ = await _scan(hass, LovelaceResources("storage", [
        {"id": "1", "type": "module", "url": url}, {"id": "2", "type": "module", "url": url + "?v=2"}]))
    assert len(found) == 1


async def test_the_section_runs_it_without_any_custom_integration(hass: HomeAssistant):
    # Every custom integration Core loads (Phoenix itself here) is excluded, so none is left to check.
    skipped: list[str] = []
    ctx = SimpleNamespace(**_ctx(hass).__dict__, excluded_integration=lambda _d: True, skip_excluded=skipped.append)
    resources = LovelaceResources("storage", [{"id": "1", "type": "module", "url": "https://cdn.example.com/a.js"}])
    with patch.object(frontend_code, "async_lovelace_resources", AsyncMock(return_value=resources)):
        found = await sections.core_changes(ctx)
    assert [f.problem for f in found] == ["frontend_code_remote"]
    assert "integration:phoenix_mcp" in skipped
