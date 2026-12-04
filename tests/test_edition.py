"""The edition seam: what an edition may add, what the panel agrees on, and what a downgrade keeps."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from custom_components.phoenix_mcp import edition
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord
from custom_components.phoenix_mcp.admin.settings import PhoenixAdminInfoView
from custom_components.phoenix_mcp.capability import effective_cap, effective_caps
from custom_components.phoenix_mcp.const import CAP_ALLOW, CAP_DENY, GITHUB_URL, PRO_GITHUB_URL
from custom_components.phoenix_mcp.edition_types import (
    EDITION_MARKETPLACE, EDITION_PRO, EditionCapability, EditionSpec,
)
from tests.runtime_fixtures import make_admin_data, make_admin_hass, make_admin_request

ROOT = Path(__file__).resolve().parents[1]
PANEL_EDITION = ROOT / "frontend_src" / "edition" / "active.ts"


def _tool(name: str) -> dict:
    return {"name": name, "description": "x", "inputSchema": {"type": "object", "properties": {}}}


_HINTS = {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True, "openWorldHint": False}


@pytest.mark.parametrize("spec", [
    EditionSpec(name="enterprise"),
    EditionSpec(capabilities=(EditionCapability("cap_yaml_edit", "system"),)),
    EditionSpec(capabilities=(EditionCapability("yaml_write", "system"),)),
    EditionSpec(capabilities=(EditionCapability("cap_x", "read"),)),
    EditionSpec(capabilities=(EditionCapability("cap_x", "system"), EditionCapability("cap_x", "system"))),
    EditionSpec(tool_defs=(_tool("mesa_extra"),), tool_annotations={"mesa_extra": _HINTS}),
    EditionSpec(tool_defs=(_tool("extra"),)),
    EditionSpec(tool_annotations={"extra": _HINTS}),
])
def test_an_edition_can_only_add_well_formed_entries(spec):
    """A reused core name, a read-tier capability or a tool without hints is refused at import."""
    with pytest.raises(ValueError):
        edition._validated(spec)


def test_a_well_formed_edition_is_accepted():
    spec = EditionSpec(
        name=EDITION_PRO, capabilities=(EditionCapability("cap_x", "system", confirm_only=True),),
        tool_defs=(_tool("extra"),), tool_annotations={"extra": _HINTS},
    )
    assert edition._validated(spec) is spec


def test_the_panel_names_the_same_edition_and_capabilities():
    """The two active files are replaced together; a build that replaced one would disagree here."""
    source = PANEL_EDITION.read_text(encoding="utf-8")
    name = re.search(r'export const EDITION: EditionName = "(\w+)";', source)
    assert name is not None and name[1] == edition.EDITION_NAME
    panel_caps = re.findall(r'key:\s*"(cap_\w+)",\s*tier:\s*"(\w+)"(?:,\s*confirmOnly:\s*(true|false))?', source)
    assert {key: (tier, flag == "true") for key, tier, flag in panel_caps} == {
        c.name: (c.tier, c.confirm_only) for c in edition.EDITION.capabilities
    }


@pytest.mark.skipif(edition.EDITION_NAME != EDITION_MARKETPLACE, reason="Marketplace edition only")
def test_the_marketplace_edition_adds_nothing_and_ships_no_pro_package():
    assert edition.EDITION == EditionSpec()
    assert edition.ALL_CAPABILITY_NAMES == edition.CAPABILITY_NAMES
    assert not (ROOT / "custom_components" / "phoenix_mcp" / "pro").exists()
    assert not (ROOT / "frontend_src" / "pro").exists()


def _stored(**extra) -> dict:
    return {
        "id": "k1", "name": "key", "access_key_hash": "0" * 64, "created_at": "2026-01-01T00:00:00+00:00",
        "created_by": "u", **extra,
    }


def test_a_capability_of_another_edition_is_dropped_on_load():
    """A store written by another edition never grants here, and a save does not carry the grant on."""
    record = AccessKeyRecord.from_dict(_stored(cap_from_another_edition=CAP_ALLOW, pass_through=True))
    assert "cap_from_another_edition" not in record.caps_dict()
    assert "cap_from_another_edition" not in record.to_storage_dict()
    assert record.cap_mode("cap_from_another_edition") == CAP_DENY
    assert effective_cap(record, "cap_from_another_edition") == CAP_DENY
    with pytest.raises(ValueError):
        record.set_cap_mode("cap_from_another_edition", CAP_ALLOW)


def test_every_capability_this_build_knows_round_trips():
    record = AccessKeyRecord.from_dict(_stored(**dict.fromkeys(edition.ALL_CAPABILITY_NAMES, CAP_DENY)))
    assert set(record.caps_dict()) == set(edition.ALL_CAPABILITY_NAMES)
    assert set(effective_caps(record)) == set(edition.ALL_CAPABILITY_NAMES)
    assert AccessKeyRecord.from_dict(record.to_storage_dict()).caps_dict() == record.caps_dict()


@pytest.mark.parametrize("capability", edition.EDITION_CAPABILITY_NAMES or ["(none in this edition)"])
def test_an_edition_capability_is_never_opened_by_pass_through(capability):
    if capability not in edition.EDITION_CAPABILITY_NAMES:
        pytest.skip("this edition adds no capabilities")
    record = AccessKeyRecord.from_dict(_stored(pass_through=True))
    assert effective_cap(record, capability) == CAP_DENY


async def test_the_about_payload_names_the_edition_and_both_repositories():
    view = PhoenixAdminInfoView()
    view.hass = make_admin_hass(make_admin_data([]))
    response = await view.get(make_admin_request())
    payload = json.loads(response.body)
    payload = payload.get("data", payload)
    assert payload["edition"] == edition.EDITION_NAME
    assert payload["marketplace_url"] == GITHUB_URL
    assert payload["pro_url"] == PRO_GITHUB_URL
    assert payload["github_url"] == (PRO_GITHUB_URL if edition.EDITION_NAME == EDITION_PRO else GITHUB_URL)
