"""Repair issues in Home Assistant's own words, for get_repairs and the Health Repairs section.

Built on Home Assistant's real `homeassistant` issue translations: a title and description with
placeholders, and an issue that explains itself only in its repair flow's first step. Placeholders
are filled from the already scrubbed values only, so a hidden entity stays hidden in the sentence;
markdown links keep their text; descriptions are bounded. The Health report shows repair findings in
the reader's language and keeps the stored finding English.
"""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
import pytest

from custom_components.phoenix_mcp import repair_text
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.health import sections
from custom_components.phoenix_mcp.health.context import Coverage
from custom_components.phoenix_mcp.health.store import HealthSettings, HealthStore
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from homeassistant.util.dt import utcnow
from tests.runtime_fixtures import settings_store


def _key(**overrides) -> AccessKeyRecord:
    tree = PermissionTree(domains={"light": PermissionNode(state="GREEN")},
                          entities={"light.secret": PermissionNode(state="RED")})
    return AccessKeyRecord(id="k", name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
                           permissions=tree, cap_diagnostics="allow", **overrides)


async def _repairs(hass: HomeAssistant, args: dict | None = None) -> dict:
    data = PhoenixData(store=settings_store(), rate_limiter=MagicMock(), audit=MagicMock())
    result, outcome, _ = await _call_tool("get_repairs", args or {}, _key(), hass, data, "rid", "1.2.3.4")
    assert outcome == "allowed"
    return json.loads(result["content"][0]["text"])


def _yaml_issue(hass: HomeAssistant, title: str = "Garden Hub") -> None:
    ir.async_create_issue(hass, "homeassistant", "deprecated_yaml_garden", is_fixable=False,
                          severity=ir.IssueSeverity.WARNING, translation_key="deprecated_yaml",
                          translation_placeholders={"integration_title": title, "domain": "garden_hub"})


async def test_get_repairs_gives_home_assistant_s_title_and_description(hass: HomeAssistant):
    _yaml_issue(hass)
    issue = (await _repairs(hass))["issues"][0]
    assert issue["title"] == "The Garden Hub YAML configuration is being removed"
    assert issue["description"].startswith("Configuring Garden Hub using YAML is being removed.")
    assert issue["translation_key"] == "deprecated_yaml" and issue["repair_ref"].startswith("repair_")


async def test_a_hidden_entity_in_a_placeholder_stays_hidden_in_the_sentence(hass: HomeAssistant):
    hass.states.async_set("light.secret", "on")
    _yaml_issue(hass, title="light.secret")
    issue = (await _repairs(hass))["issues"][0]
    assert "light.secret" not in json.dumps(issue)
    assert "<redacted>" in issue["title"]


async def test_an_issue_explained_only_in_its_repair_flow_uses_that_text(hass: HomeAssistant):
    ir.async_create_issue(hass, "homeassistant", "missing_garden", is_fixable=True, severity=ir.IssueSeverity.ERROR,
                          translation_key="integration_not_found", translation_placeholders={"domain": "garden_hub"})
    issue = (await _repairs(hass))["issues"][0]
    assert "title" in issue
    assert issue["description"].startswith("The integration `garden_hub` could not be found.")


async def test_an_issue_without_translations_keeps_its_own_fields(hass: HomeAssistant):
    ir.async_create_issue(hass, "garden_hub", "odd", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="no_such_string")
    issue = (await _repairs(hass))["issues"][0]
    assert "title" not in issue and "description" not in issue
    assert issue["translation_key"] == "no_such_string"


def test_links_keep_their_text_and_descriptions_are_bounded():
    strings = {"component.demo.issues.k.title": "Title {name}",
               "component.demo.issues.k.description": "See [the guide]({url}) now. " + "x" * 2000}
    title, description = repair_text.issue_text(strings, "demo", "k", {"name": "A", "url": "<redacted-url>"})
    assert title == "Title A"
    assert description.startswith("See the guide now.") and "<redacted-url>" not in description
    assert len(description) == repair_text.ISSUE_DESCRIPTION_MAX and description.endswith("...")
    assert repair_text.issue_text(strings, "demo", None, {}) == (None, None)


@pytest.mark.parametrize(("value", "valid"), [("de", True), ("zh-Hans", True), ("pt-BR", True),
                                              ("es-419", True), ("zh-Hans-CN", True), ("sr-Latn-RS", True),
                                              ("de-DE-x-evil", False), ("de-DE-CH-AT", False), ("de\n", False),
                                              ("../etc", False), ("", False), (None, False), ("x" * 20, False)])
def test_only_language_codes_reach_the_translation_loader(value, valid):
    assert (repair_text.valid_language(value) is not None) is valid


def _ctx(hass: HomeAssistant) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, now=utcnow(), key=_key(), data=SimpleNamespace(health_store=HealthStore()), settings=HealthSettings(),
                           cover=lambda name: covers.setdefault(name, Coverage()), excluded_integration=lambda domain: False,
                           hidden_integration=lambda _domain: False, hidden_entry=lambda _entry: False, shared={})


async def test_health_names_a_repair_by_its_title_and_shows_its_description(hass: HomeAssistant):
    _yaml_issue(hass)
    finding = (await sections.repairs(_ctx(hass)))[0]
    assert finding.name == "The Garden Hub YAML configuration is being removed"
    assert finding.evidence["description"].startswith("Configuring Garden Hub")
    assert finding.params["translation_key"] == "deprecated_yaml"


async def test_the_panel_shows_the_live_repair_whole_and_in_the_readers_language(hass: HomeAssistant):
    """The panel gets Home Assistant's own placeholders, unclipped; the stored finding keeps its scrubbed copy."""
    folder = "/config/www/snapshots"
    ir.async_create_issue(hass, "garden_hub", "www_ghost", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="www_ghost", translation_placeholders={"folder": folder})
    stored = {"section": "repairs", "object_id": "garden_hub.www_ghost", "name": "Files anyone can download: <redacted-path>/",
              "params": {"domain": "garden_hub", "translation_key": "www_ghost", "placeholders": {"folder": "<redacted-path>"}},
              "evidence": {"description": "The folder <redacted-path> holds..."}}
    long_text = "The folder `{folder}` holds files. " + "Anyone can download them. " * 40
    english = {"component.garden_hub.issues.www_ghost.title": "Files anyone can download: {folder}/",
               "component.garden_hub.issues.www_ghost.description": long_text}
    german = {"component.garden_hub.issues.www_ghost.title": "Dateien zum Herunterladen: {folder}/",
              "component.garden_hub.issues.www_ghost.description": "Der Ordner `{folder}` enthält Dateien."}

    async def strings(_hass, language, domains):
        assert list(domains) == ["garden_hub"]
        return {"en": english, "de": german}.get(language, {})

    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(repair_text, "async_issue_strings", strings)
        shown = await repair_text.async_panel_repair_text(hass, [stored, {"section": "devices", "name": "x"}], "en")
        german_shown = await repair_text.async_panel_repair_text(hass, [stored], "de")
        french_shown = await repair_text.async_panel_repair_text(hass, [stored], "fr")
    assert shown[0]["name"] == f"Files anyone can download: {folder}/"
    assert shown[0]["agent_name"] == "Files anyone can download: <redacted-path>/"
    assert shown[0]["evidence"]["description"] == long_text.strip().replace("{folder}", folder)
    assert len(shown[0]["evidence"]["description"]) > repair_text.ISSUE_DESCRIPTION_MAX
    assert german_shown[0]["evidence"]["description"] == f"Der Ordner `{folder}` enthält Dateien."
    assert french_shown[0]["name"] == f"Files anyone can download: {folder}/"
    assert shown[1] == {"section": "devices", "name": "x"}
    # The stored finding, which agents and the review model read, is untouched.
    assert stored["name"] == "Files anyone can download: <redacted-path>/"
    assert stored["evidence"]["description"] == "The folder <redacted-path> holds..."
    # A repair that has since closed keeps the stored text.
    ir.async_delete_issue(hass, "garden_hub", "www_ghost")
    assert (await repair_text.async_panel_repair_text(hass, [stored], "en"))[0] is stored


async def test_after_a_restart_the_panel_shows_the_whole_text_kept_at_scan_time(hass: HomeAssistant):
    """Home Assistant restores an issue inactive and without placeholders until its integration raises it again:
    the panel then shows the whole text the scan kept, never the scrubbed copy agents read."""
    folder = "/config/www/audio/"
    ir.async_create_issue(hass, "garden_hub", "www_ghost", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="www_ghost", translation_placeholders={"folder": folder})
    long_text = "The folder `{folder}` holds files. " + "Anyone can download them. " * 40
    english = {"component.garden_hub.issues.www_ghost.title": "Files anyone can download: {folder}",
               "component.garden_hub.issues.www_ghost.description": long_text}

    async def strings(_hass, _language, _domains):
        return english

    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(sections, "async_issue_strings", strings)
        finding = (await sections.repairs(_ctx(hass)))[0]
    stored = finding.seal().to_dict()
    # The stored finding is scrubbed and bounded; the panel's copy is whole.
    assert stored["name"] == "Files anyone can download: <redacted-path>/"
    assert len(stored["evidence"]["description"]) <= repair_text.ISSUE_DESCRIPTION_MAX
    assert stored["panel"] == {"name": f"Files anyone can download: {folder}",
                               "description": long_text.strip().replace("{folder}", folder)}

    # As Home Assistant restores it from storage at startup.
    registry = ir.async_get(hass)
    restored = dataclasses.replace(registry.issues[("garden_hub", "www_ghost")], active=False, translation_placeholders=None)
    registry.issues[("garden_hub", "www_ghost")] = restored
    shown = (await repair_text.async_panel_repair_text(hass, [stored], "en"))[0]
    assert shown["name"] == f"Files anyone can download: {folder}"
    assert shown["agent_name"] == "Files anyone can download: <redacted-path>/"
    assert shown["evidence"]["description"] == stored["panel"]["description"]
    assert "panel" not in shown and "panel" in stored


async def test_the_agent_never_reads_the_panels_whole_repair_text():
    from custom_components.phoenix_mcp.health.agent import run_get_finding

    finding = {"ref": "hf_r", "section": "repairs", "problem": "repair_open", "object_kind": "repair",
               "object_id": "garden_hub.www_ghost", "name": "Files anyone can download: <redacted-path>/",
               "panel": {"name": "Files anyone can download: /config/www/audio/"}}
    data = SimpleNamespace(health_store=SimpleNamespace(last_scan={"findings": [finding]}))
    content, outcome, _ = await run_get_finding({"ref": "hf_r"}, object(), object(), data)
    text = content["content"][0]["text"]
    assert outcome == "allowed" and "/config/www" not in text and "panel" not in json.loads(text)


async def test_the_panel_names_a_repairs_actions_live_and_after_a_restart(hass: HomeAssistant):
    """An action in a repair's text has an entity ID's shape: the panel learns it is an action from the
    placeholder that holds it, from the live issue or, once Home Assistant restores the issue without its
    placeholders, from the copy the scan kept."""
    placeholders = {"name": "Fans", "entity_id": "automation.fans", "service": "pyscript.rf_transmit_code",
                    "edit": "/config/automation/edit/1"}
    ir.async_create_issue(hass, "automation", "automation.fans_pyscript.rf_transmit_code", is_fixable=True,
                          severity=ir.IssueSeverity.ERROR, translation_key="service_not_found",
                          translation_placeholders=placeholders)
    # Home Assistant's own text for this repair, from its automation integration.
    english = {"component.automation.issues.service_not_found.title": "{name} uses an unknown action",
               "component.automation.issues.service_not_found.fix_flow.step.confirm.description":
                   "The automation \"{name}\" (`{entity_id}`) has an unknown action: `{service}`.\n\n"
                   "To fix this error, [edit the automation]({edit}) and remove this action."}

    async def strings(_hass, _language, _domains):
        return english

    with pytest.MonkeyPatch.context() as patcher:
        patcher.setattr(sections, "async_issue_strings", strings)
        patcher.setattr(repair_text, "async_issue_strings", strings)
        stored = (await sections.repairs(_ctx(hass)))[0].seal().to_dict()
        assert stored["panel"]["actions"] == ["pyscript.rf_transmit_code"]
        live = (await repair_text.async_panel_repair_text(hass, [stored], "en"))[0]
        assert live["repair_actions"] == ["pyscript.rf_transmit_code"]
        assert "`pyscript.rf_transmit_code`" in live["evidence"]["description"]
        registry = ir.async_get(hass)
        key = ("automation", "automation.fans_pyscript.rf_transmit_code")
        registry.issues[key] = dataclasses.replace(registry.issues[key], active=False, translation_placeholders=None)
        restored = (await repair_text.async_panel_repair_text(hass, [stored], "en"))[0]
    assert restored["repair_actions"] == ["pyscript.rf_transmit_code"]
    # Only the panel's copy names them; the stored finding that agents read carries no such field.
    assert "repair_actions" not in stored
    assert repair_text.repair_actions({"entity_id": "light.a", "action": " script.b ", "other_service": 3}) == ["script.b"]


async def test_another_health_scanners_repairs_are_never_reported(hass: HomeAssistant):
    """Spook and HAGHS repairs are second-hand reports: Health leaves them out and reports from the source."""
    for domain in ("spook", "haghs"):
        ir.async_create_issue(hass, domain, "unused_files", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                              translation_key="unused_files")
    _yaml_issue(hass)
    ctx = _ctx(hass)
    findings = await sections.repairs(ctx)
    assert [finding.params["domain"] for finding in findings] == ["homeassistant"]
    assert ctx.cover("repairs").checked == 1


async def test_a_repair_a_section_already_reported_is_one_finding(hass: HomeAssistant):
    """A failed automatic backup the system section reported is left out of the repairs, not counted twice."""
    ir.async_create_issue(hass, "backup", "automatic_backup_failed", is_fixable=False, severity=ir.IssueSeverity.WARNING,
                          translation_key="automatic_backup_failed_create")
    ctx = _ctx(hass)
    assert [finding.params["domain"] for finding in await sections.repairs(ctx)] == ["backup"]
    sections._claim_repair(ctx, "backup", "automatic_backup_failed")
    assert await sections.repairs(ctx) == []
