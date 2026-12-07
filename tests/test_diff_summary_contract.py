"""Pin the approval-diff summary templates against the panel catalog.

The summary an admin reads before approving is the confirm gate's safety
property. Python produces it and the panel renders it, so the two must be the
same sentence. These tests are cheap and pure (no hass, no builders invoked) and
check the contract between catalog_templates.DIFF_SUMMARY_TEMPLATES, the generated en.json
entries, and the keys the builders name. When one fails, regenerate the catalog
from the const templates (scripts/gen_diff_catalog.py) rather than editing
en.json.
"""

from __future__ import annotations

import ast
import json
import pathlib
import re
import string

from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.edition_types import PRO_SUMMARY_KEYS
from custom_components.phoenix_mcp.catalog_templates import (
    APPROVAL_SUMMARY_TEMPLATES, APPROVAL_SUMMARY_UI, DIFF_SUMMARY_TEMPLATES, VERSION_SUMMARY_TEMPLATES,
)
from custom_components.phoenix_mcp.catalog_text import diff_summary_fields, version_summary_fields
from custom_components.phoenix_mcp.const import VERSIONED_RESOURCE_TYPES
from custom_components.phoenix_mcp.tools.lovelace import _CARD_OP_VERSION_KEYS

# Both summary surfaces share one contract; only the namespace differs.
NAMESPACES = [
    ("diff", DIFF_SUMMARY_TEMPLATES, diff_summary_fields),
    ("version", VERSION_SUMMARY_TEMPLATES, version_summary_fields),
]
ALL_TEMPLATES = {**DIFF_SUMMARY_TEMPLATES, **VERSION_SUMMARY_TEMPLATES}

REPO = pathlib.Path(__file__).resolve().parent.parent
CATALOG = REPO / "custom_components" / "phoenix_mcp" / "catalogs" / "en.json"
# Every module in the package, not a hand-listed set: a summary call moving to
# another module would silently empty the scan and report every template it
# names as an orphan. The vendored mesa_core is excluded (its own catalog).
SOURCES = sorted(
    p for p in (REPO / "custom_components" / "phoenix_mcp").rglob("*.py")
    if "mesa_core" not in p.parts
)


def _catalog_diff_section() -> dict[str, str]:
    return json.loads(CATALOG.read_text())["panel"]["diff"]


def test_catalog_matches_templates_exactly() -> None:
    """Both generated sections match the const templates; drift means a hand edit to en.json.

    Regenerate with scripts/gen_diff_catalog.py rather than editing en.json.
    """
    panel = json.loads(CATALOG.read_text())["panel"]
    for section, templates, _ in NAMESPACES:
        assert panel[section] == dict(sorted(templates.items())), section


def test_every_diff_summary_has_friendly_title_and_body() -> None:
    """Summary is total, and never asks for data the persisted diff lacks."""
    for key, diff_template in DIFF_SUMMARY_TEMPLATES.items():
        available = {
            field for _, field, _, _ in string.Formatter().parse(diff_template)
            if field is not None
        }
        for part in ("title", "body"):
            friendly_key = f"{key}.{part}"
            assert friendly_key in APPROVAL_SUMMARY_TEMPLATES
            required = {
                field for _, field, _, _ in string.Formatter().parse(
                    APPROVAL_SUMMARY_TEMPLATES[friendly_key]
                ) if field is not None
            }
            assert required <= available, friendly_key

    panel = json.loads(CATALOG.read_text())["panel"]
    for key, template in APPROVAL_SUMMARY_TEMPLATES.items():
        assert panel["approvalSummary"][key] == template


def test_placeholders_are_plain_names() -> None:
    """Placeholders are plain names, the only form the panel's interpolation understands.

    Positional or attribute-style fields ({0}, {a.b}) format fine in Python but
    render as literal text in the panel.
    """
    for key, template in ALL_TEMPLATES.items():
        fields = [f for _, f, _, _ in string.Formatter().parse(template) if f is not None]
        assert fields == [f for f in fields if f.isidentifier()], f"{key}: {fields}"


def test_no_disallowed_characters() -> None:
    """Templates contain no em dashes, en dashes or arrows."""
    for key, template in ALL_TEMPLATES.items():
        assert not re.search(r"[—–→]", template), key


def _keys_named_in_source() -> set[str]:
    """Every literal key passed as the first argument of a summary call.

    Parsed rather than grepped because the key is often a conditional
    (`_summary("call_service.mesa" if mesa_note else "call_service", ...)`), which
    a regex anchored on the opening paren would only see the first branch of.
    """
    def literals(node: ast.AST):
        # Do not descend into an f-string: its fragments ("blueprint.",
        # ".consumers") are not keys, and the key it builds is covered by the
        # computed-prefix list in test_every_template_is_reachable.
        if isinstance(node, ast.JoinedStr):
            return
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            yield node.value
            return
        for child in ast.iter_child_nodes(node):
            yield from literals(child)

    found: set[str] = set()
    for path in SOURCES:
        for node in ast.walk(ast.parse(path.read_text())):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            if not isinstance(node.func, ast.Name):
                continue
            if node.func.id not in (
                "_summary", "diff_summary_fields",
                "_version_summary", "version_summary_fields",
            ):
                continue
            found.update(literals(node.args[0]))
    return found


def test_every_key_named_in_source_exists() -> None:
    """A builder naming a key that no template defines would raise at gate time.

    diff_summary_fields raises KeyError by design instead of degrading to a blank
    summary, so the test catches it before an approval card does.
    """
    assert sorted(_keys_named_in_source() - set(ALL_TEMPLATES)) == []


def test_every_template_is_reachable() -> None:
    """No orphan templates.

    Keys assembled at runtime (f"blueprint.{op}", f"hass_turn.{verb}",
    f"patch.{op}" and similar) have no literal to match, so the prefix list below
    covers them and doubles as the record of which keys are computed.
    """
    computed_prefixes = (
        "location.", "blueprint.", "dashboard.", "dashboard_card.", "dashboard_resource.", "hass_turn.",
        "patch_dashboard.", "patch.", "edit_energy_config.",
        "entity.", "device.", "label.", "category.", "statistic.",
        "zigbee_binding.devices.", "zigbee_group.named.", "security_fix.theme_reset.",
    )
    # Pro's templates live here too, so the Marketplace build carries them without a caller.
    named = _keys_named_in_source() | set(_CARD_OP_VERSION_KEYS.values()) | PRO_SUMMARY_KEYS
    orphans = [
        key for key in ALL_TEMPLATES
        if key not in named and not key.startswith(computed_prefixes)
    ]
    assert orphans == []


def test_helper_reproduces_the_template() -> None:
    """diff_summary_fields formats the template and reports the same key."""
    fields = diff_summary_fields("edit_automation", automation_id="abc")
    assert fields == {
        "summary": "Edit automation 'abc'",
        "summary_key": "diff.edit_automation",
        "summary_params": {"automation_id": "abc"},
    }


def test_every_template_formats_with_its_own_placeholders() -> None:
    """Every template survives a real format() call.

    A stray literal brace makes str.format raise, which would otherwise surface
    only when that particular approval is created.
    """
    for namespace, templates, builder in NAMESPACES:
        for key, template in templates.items():
            fields = {f for _, f, _, _ in string.Formatter().parse(template) if f}
            rendered = builder(key, **{f: f"<{f}>" for f in fields})
            assert rendered["summary_key"] == f"{namespace}.{key}"
            for f in fields:
                assert f"<{f}>" in rendered["summary"], f"{key} dropped {f}"


# Delete summaries whose item can come back, with the Changes resource type that holds
# it, or None where a safety copy or the Device Builder's own history brings it back.
_RESTORABLE_DELETES: dict[str, tuple[str, ...] | None] = {
    "delete_automation": ("automation",),
    "delete_script": ("script",),
    "delete_scene": ("scene",),
    "delete_helper": ("helper",),
    "blueprint.delete": ("blueprint",),
    "blueprint.delete.consumers": ("blueprint",),
    "dashboard_card.delete": ("dashboard",),
    "dashboard_card.delete.section": ("dashboard",),
    "dashboard.delete": None,
    "dashboard_resource.delete": None,
    "esphome_automation.delete": None,
    "esphome_automation.delete.device": None,
}
# Deletes nothing brings back automatically.
_UNRESTORABLE_DELETES = {
    "delete_calendar_event", "delete_entity", "delete_entity.bulk", "category.delete", "label.delete",
    "location.delete", "zigbee_group.named.delete", "security_fix.delete_token",
}
# The panel shows these for delete_automation, delete_script, delete_scene and delete_helper.
_NAMED_DELETE_BODIES = ("named.resource.deleteBody", "named.resource.deleteUnnamedBody")


def test_restorable_delete_bodies_never_call_the_delete_permanent() -> None:
    """An approver reads the body before deciding; it must not contradict Changes.

    Every delete summary is classified, so a new one has to decide which side it is on.
    """
    deletes = {key for key in DIFF_SUMMARY_TEMPLATES if "delete" in key}
    assert deletes == set(_RESTORABLE_DELETES) | _UNRESTORABLE_DELETES
    assert not set(_RESTORABLE_DELETES) & _UNRESTORABLE_DELETES
    bodies = {key: APPROVAL_SUMMARY_TEMPLATES[f"{key}.body"] for key in _RESTORABLE_DELETES}
    bodies.update({key: APPROVAL_SUMMARY_UI[key] for key in _NAMED_DELETE_BODIES})
    for key, types in _RESTORABLE_DELETES.items():
        assert types is None or set(types) <= VERSIONED_RESOURCE_TYPES, key
    for key, text in bodies.items():
        body = text.lower()
        assert "permanently" not in body, key
        assert "cannot be undone" not in body, key


def test_version_summary_builds_the_changes_line() -> None:
    """The Changes tab's one-liner, end to end."""
    assert version_summary_fields("cards.was", count=25, before=24) == {
        "summary": "cards: 25 (was 24)",
        "summary_key": "version.cards.was",
        "summary_params": {"count": 25, "before": 24},
    }


def test_admin_error_keys_exist_in_the_catalog() -> None:
    """Every key an _err call names has a panel entry.

    _err is lenient (no key means the panel shows the English), so a typo'd key
    would not raise anywhere and would silently stop localizing.
    """
    admin = sorted((REPO / "custom_components" / "phoenix_mcp" / "admin").glob("*.py"))
    named = {key for path in admin for key in re.findall(r'_err\([^\n]*?key="(\w+)"', path.read_text())}
    catalog = json.loads(CATALOG.read_text())["panel"]["adminError"]
    assert named, "no _err call names a key; the migration was reverted?"
    assert sorted(named - set(catalog)) == []


def test_notification_templates_match_the_catalog() -> None:
    """The notification section is generated too, and HA renders it directly."""
    from custom_components.phoenix_mcp.catalog_templates import NOTIFICATION_TEMPLATES

    stored = json.loads(CATALOG.read_text())["notification"]
    assert stored == dict(sorted(NOTIFICATION_TEMPLATES.items()))


def test_notification_text_falls_back_to_english(hass: HomeAssistant) -> None:
    """An unknown language, or a missing key, still produces the English."""
    from custom_components.phoenix_mcp.catalog_text import notification_text

    hass.config.language = "xx-NOPE"
    assert notification_text(hass, "rate_limit.title") == "Phoenix MCP Alert"
    assert "hit its rate limit" in notification_text(
        hass, "rate_limit.message", access_key="daily"
    )


def test_mesa_suggestion_templates_match_the_catalog() -> None:
    """Generated like the diff sections; drift means someone hand-edited en.json."""
    from custom_components.phoenix_mcp.catalog_templates import (
        MESA_SUGGESTION_PHRASES, MESA_SUGGESTION_TEMPLATES,
    )

    stored = json.loads(CATALOG.read_text())["panel"]["mesaSuggestion"]
    expected = {**MESA_SUGGESTION_TEMPLATES, **MESA_SUGGESTION_PHRASES}
    assert stored == dict(sorted(expected.items()))


def test_every_suggestion_sub_phrase_has_a_catalog_entry() -> None:
    """Every spliced sub-phrase has its own catalog entry.

    The panel resolves noun_key / concern_key / baseline_key against the same
    section; a clause with no entry keeps its English text inside the translated
    sentence.
    """
    from custom_components.phoenix_mcp.const import MESA_SUGGEST_RISKY_DOMAINS
    from custom_components.phoenix_mcp.catalog_templates import (
        MESA_SUGGESTION_PHRASES, MESA_SUGGESTION_TEMPLATES,
    )

    for domain in MESA_SUGGEST_RISKY_DOMAINS:
        assert f"concern.{domain}" in MESA_SUGGESTION_PHRASES, domain
    for noun in ("automation", "script", "scene"):
        assert f"noun.{noun}" in MESA_SUGGESTION_PHRASES, noun
    assert "baseline_note" in MESA_SUGGESTION_PHRASES

    # Every {placeholder} a template uses is either supplied at build time or is
    # one of these sub-phrases; nothing may be left unresolved.
    supplied = {"noun", "count", "shown", "domain", "concern", "baseline_note", "extra"}
    for key, template in MESA_SUGGESTION_TEMPLATES.items():
        fields = {f for _, f, _, _ in string.Formatter().parse(template) if f}
        assert fields <= supplied, f"{key}: unresolvable {sorted(fields - supplied)}"


def test_suggestion_reason_reproduces_from_key_and_params() -> None:
    """The stored English and the key/params render the same sentence.

    The panel re-renders from the key, so a divergence would show an operator
    something other than what the record holds.
    """
    from custom_components.phoenix_mcp.catalog_templates import MESA_SUGGESTION_TEMPLATES
    from custom_components.phoenix_mcp.mesa_suggestions import _reason

    text, key, params = _reason(
        "naked_risky.domain", count=3, domain="lock", concern="is risky",
        baseline_note="", concern_key="concern.lock", baseline_key="",
    )
    plain = {k: v for k, v in params.items() if not k.endswith("_key")}
    assert text == MESA_SUGGESTION_TEMPLATES[key].format(**plain)
    assert "concern.lock" == params["concern_key"]
