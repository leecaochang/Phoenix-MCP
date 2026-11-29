"""Release notes of a pending update, as the Health panel shows them beside the update's finding.

Read live for the administrator's panel only, never stored in the finding agents read. A maker that
writes its notes in HTML keeps its lists, headings and links as the Markdown the panel renders.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from aiohttp.test_utils import make_mocked_request
from homeassistant.components import update as update_component
from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
from homeassistant.core import HomeAssistant
from homeassistant.setup import async_setup_component

from custom_components.phoenix_mcp.admin import health as admin_health
from custom_components.phoenix_mcp.const import DOMAIN
from custom_components.phoenix_mcp.tools import service

SMLIGHT_STYLE = ('<h3>v3.4.6 &amp; earlier</h3> <ul class="dot"> <li><a href="https://example.com/log#v3.4.5" '
                 'target="_blank">v3.4.5.dev0</a></li> <li>Fix <b>Wi-Fi</b></li> </ul><p>Stable<br>build</p>'
                 '<a href="javascript:alert(1)">not a link</a>')


class _Coordinator(update_component.UpdateEntity):
    """An update entity whose notes come as HTML, the way some makers write them."""

    _attr_supported_features = (update_component.UpdateEntityFeature.INSTALL
                                | update_component.UpdateEntityFeature.RELEASE_NOTES)
    _attr_name = "Core firmware"
    _attr_unique_id = "core"
    _attr_installed_version = "v3.4.5"
    _attr_latest_version = "v3.4.6"

    def release_notes(self) -> str | None:
        return "### Core Firmware\n\n" + SMLIGHT_STYLE


def test_html_notes_keep_their_lists_headings_and_links_as_markdown():
    assert service._plain_notes(SMLIGHT_STYLE) == (
        "### v3.4.6 & earlier\n\n- [v3.4.5.dev0](https://example.com/log#v3.4.5)\n- Fix Wi-Fi\n\nStable\nbuild\n\nnot a link")
    # Markdown notes are left as they are.
    assert service._plain_notes("## Fixes\n\n* One") == "## Fixes\n\n* One"


async def _get(hass: HomeAssistant, user, ref: str):
    view = admin_health.PhoenixAdminHealthNotesView()
    view.hass = hass
    request = make_mocked_request("GET", f"/api/phoenix-mcp/admin/health/findings/{ref}/notes")
    request[KEY_AUTHENTICATED] = True
    request[KEY_HASS_USER] = user
    return await view.get(request, ref=ref)


async def test_the_approval_reads_notes_a_core_before_2026_12_answers_as_text(hass: HomeAssistant, hass_admin_user):
    """Core before 2026.12 answers update/release_notes with the notes alone, not an object."""
    assert await async_setup_component(hass, "update", {})
    entity = _Coordinator()
    await hass.data["entity_components"]["update"].async_add_entities([entity])
    await hass.async_block_till_done()
    [row] = await service.update_reviews(hass, [entity.entity_id])
    assert row["notes"].startswith("### Core Firmware")


async def test_the_health_panel_reads_an_update_finding_s_notes_live(hass: HomeAssistant, hass_admin_user, hass_read_only_user):
    assert await async_setup_component(hass, "update", {})
    entity = _Coordinator()
    await hass.data["entity_components"]["update"].async_add_entities([entity])
    await hass.async_block_till_done()
    findings = [{"ref": "u1", "section": "updates", "object_id": entity.entity_id},
                {"ref": "b1", "section": "batteries", "object_id": "sensor.remote_battery"}]
    settings = SimpleNamespace(kill_switch=False)
    hass.data[DOMAIN] = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": findings}),
                                        store=SimpleNamespace(get_settings=lambda: settings))

    body = json.loads((await _get(hass, hass_admin_user, "u1")).body)
    assert body["notes"].startswith("### Core Firmware\n\n### v3.4.6 & earlier\n\n- [v3.4.5.dev0]")
    # Only updates have notes; a finding that is gone is not found; the panel is for administrators.
    assert "notes" not in json.loads((await _get(hass, hass_admin_user, "b1")).body)
    assert (await _get(hass, hass_admin_user, "gone")).status == 404
    assert (await _get(hass, hass_read_only_user, "u1")).status == 403
