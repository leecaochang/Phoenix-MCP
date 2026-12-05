"""build_safe_config: the cap_config_read-safe view of hass.config.

The MCP get_config tool must not hand a cap_config_read access key precise home
coordinates, internal or external URLs, or host filesystem paths. It returns an
allowlisted subset with Phoenix MCP's own components stripped.
"""

from __future__ import annotations

from homeassistant.const import __version__ as HA_VERSION
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.redaction import build_safe_config


def _configure(hass: HomeAssistant) -> HomeAssistant:
    """Give the real hass.config the sensitive values and the components the checks need."""
    config = hass.config
    config.latitude, config.longitude, config.elevation, config.radius = 37.1234, -122.5678, 5, 100
    config.internal_url = "http://10.0.0.5:8123"
    config.external_url = "https://home.duckdns.org"
    config.allowlist_external_dirs = {"/media"}
    config.allowlist_external_urls = {"https://x"}
    config.media_dirs = {"local": "/media"}
    config.location_name = "Home"
    config.time_zone = "America/Los_Angeles"
    config.currency, config.country, config.language = "USD", "US", "en"
    config.config_source = "storage"
    for component in ("light", "phoenix_mcp", "phoenix_mcp.sensor", "automation"):
        config.components.add(component)
    return hass


async def test_drops_sensitive_fields(hass: HomeAssistant):
    raw = _configure(hass).config.as_dict()
    safe = build_safe_config(hass)
    for k in (
        "latitude", "longitude", "elevation", "radius",
        "internal_url", "external_url", "config_dir",
        "allowlist_external_dirs", "allowlist_external_urls", "media_dirs",
    ):
        assert k not in safe
    assert {"latitude", "internal_url", "external_url", "config_dir"} <= set(raw)


async def test_keeps_agent_useful_fields(hass: HomeAssistant):
    safe = build_safe_config(_configure(hass))
    assert safe["location_name"] == "Home"
    assert safe["time_zone"] == "America/Los_Angeles"
    assert safe["version"] == HA_VERSION
    assert safe["unit_system"] == hass.config.units.as_dict()
    assert safe["config_source"] == "storage"


async def test_strips_phoenix_components(hass: HomeAssistant):
    safe = build_safe_config(_configure(hass))
    assert "phoenix_mcp" not in safe["components"]
    assert "phoenix_mcp.sensor" not in safe["components"]
    assert "light" in safe["components"]
    assert "automation" in safe["components"]


async def test_allowlist_excludes_unknown_keys(hass: HomeAssistant):
    """Keys Core emits that the allowlist does not name are left out, a legacy path alias among them."""
    raw = _configure(hass).config.as_dict()
    safe = build_safe_config(hass)
    unlisted = {"whitelist_external_dirs", "logging", "debug"}
    assert unlisted <= set(raw)
    assert not unlisted & set(safe)
