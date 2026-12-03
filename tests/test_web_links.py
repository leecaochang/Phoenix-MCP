"""Links from integrations are offered only when a browser reads the destination the text shows.

Release pages and documentation links are refused when a name before the host, a backslash, a
control character or an escaped host could send the browser elsewhere. App pages rest on Home
Assistant's own check of a device's configuration URL.
"""

from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.health import core_changes
from custom_components.phoenix_mcp.tools.service import update_reviews
from custom_components.phoenix_mcp.web_links import web_link

REFUSED = [
    "https://www.home-assistant.io@evil.example/", "https://@evil.example/", "https://user:pw@evil.example/",
    "https://evil.example\\@www.home-assistant.io/", "https:\\\\evil.example/", "https://exa\tmple.com/",
    "https://example.com/\n", "https://%65vil.example/", "https://exa mple.com/", "https://[::1/",
    "https://example.com:port/", "https:///path", "https:example.com", "//example.com/", "/local/a",
    "javascript:alert(1)", "data:text/html,x", "ftp://example.com/", "", None, 5,
]


@pytest.mark.parametrize("url", REFUSED)
def test_a_link_that_could_go_elsewhere_is_refused(url):
    assert web_link(url, schemes=("https", "http")) is None


def test_plain_web_addresses_are_kept_unchanged():
    url = "https://github.com/example/project/releases/tag/v1.0?x=a@b#notes"
    assert web_link(url) == url
    assert web_link("http://192.0.2.4:8080/notes", schemes=("https", "http")) == "http://192.0.2.4:8080/notes"
    assert web_link("http://example.com/") is None
    assert core_changes._docs_url(url) == url
    assert core_changes._docs_url("https://www.home-assistant.io@evil.example/") is None


@pytest.mark.parametrize(("release_url", "shown"), [
    ("https://example.com/2.0", True), ("http://example.com/2.0", True),
    ("https://example.com@evil.example/2.0", False), ("javascript:alert(1)", False),
])
async def test_an_update_review_offers_only_a_plain_release_link(hass: HomeAssistant, release_url, shown):
    hass.states.async_set("update.addon", "on", {"release_url": release_url, "release_summary": "Fixes"})
    [row] = await update_reviews(hass, ["update.addon"])
    assert row.get("url") == (release_url if shown else None)


@pytest.mark.parametrize(("href", "notes"), [
    ("https://example.com/2.0", "[Release Notes](https://example.com/2.0)"),
    ("https://github.com@evil.example/phish", "Release Notes"),
    ("https://evil.example\\@github.com/", "Release Notes"),
    ("https://%65vil.example/", "Release Notes"),
    ("https://github.com&#64;evil.example/", "Release Notes"),
])
async def test_a_link_in_html_release_notes_becomes_a_link_only_when_plain(hass: HomeAssistant, href, notes):
    """A link Phoenix makes from an HTML anchor in the notes passes the same check as the release link;
    a refused one keeps its words and loses its address."""
    hass.states.async_set("update.addon", "on", {"release_summary": f'<a href="{href}">Release Notes</a>'})
    [row] = await update_reviews(hass, ["update.addon"])
    assert row["notes"] == notes


@pytest.mark.parametrize("configured", ["homeassistant://\\evil.example", "homeassistant:////evil.example"])
async def test_home_assistant_refuses_an_app_page_that_would_name_another_site(hass: HomeAssistant, configured):
    """The app page link is built from a device's configuration URL, so Core's refusal is what
    keeps it on Home Assistant."""
    entry = MockConfigEntry(domain="hassio")
    entry.add_to_hass(hass)
    with pytest.raises(ValueError):
        dr.async_get(hass).async_get_or_create(config_entry_id=entry.entry_id, identifiers={("hassio", "demo")},
                                               configuration_url=configured)
