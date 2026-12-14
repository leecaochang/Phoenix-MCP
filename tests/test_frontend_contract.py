"""Frontend/backend contract drift guard for the admin access key response.

The frontend's AccessKeyRecord type (frontend_src/types.ts) is hand-mirrored from the
Python AccessKeyRecord serializer, so they could drift silently. This test pins the
serialized key set against a shared committed fixture
(tests/contract/access_key_record_keys.json); the matching frontend test asserts the
TS type covers the same keys.

If AccessKeyRecord.to_dict gains or loses a field, this test fails. To resolve:
  1. regenerate tests/contract/access_key_record_keys.json from the serializer, and
  2. update frontend_src/types.ts + contract.test.ts to match.
"""

from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord

_CONTRACT = os.path.join(os.path.dirname(__file__), "contract", "access_key_record_keys.json")


def _sample_access_key() -> AccessKeyRecord:
    # pass_through=True emits the conditional use_assist_exposure field, giving
    # the full superset of serialized keys.
    return AccessKeyRecord(
        id="x", name="n", access_key_hash="h",
        created_at=datetime.now(timezone.utc), created_by="u", pass_through=True,
    )


def test_access_key_record_serializer_matches_contract_fixture():
    from custom_components.phoenix_mcp.edition import EDITION_CAPABILITY_NAMES

    # An edition's capabilities serialize beside the core ones; the fixture pins the core shape.
    live_keys = sorted(set(_sample_access_key().to_dict()) - set(EDITION_CAPABILITY_NAMES))
    with open(_CONTRACT, encoding="utf-8") as f:
        expected = sorted(json.load(f)["access_key_record_keys"])
    assert live_keys == expected, (
        "AccessKeyRecord.to_dict shape drifted from the frontend contract fixture. "
        "Regenerate tests/contract/access_key_record_keys.json and update "
        "frontend_src/types.ts + contract.test.ts."
    )


_VERSION_CONTRACT = os.path.join(
    os.path.dirname(__file__), "contract", "version_resource_types.json")
# Matches the keyword literal, never the `resource_type == "x"` comparisons in
# async_restore_version (a quote must follow the `=` immediately).
_VERSION_TYPE_RE = re.compile(r'resource_type=["\']([a-z_]+)["\']')


def _backend_version_resource_types() -> set[str]:
    """Every resource_type _record_version is actually called with.

    Read from source rather than a hand-kept list, across the whole package (call
    sites live in many modules). A call site passing a variable instead of a
    literal is invisible here; the count floor below is the backstop.
    """
    import ast
    import pathlib


    from custom_components.phoenix_mcp import const

    package = pathlib.Path(const.__file__).parent
    found: set[str] = set()
    for path in package.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        found |= set(_VERSION_TYPE_RE.findall(source))
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.keyword) and node.arg == "resource_type" and isinstance(node.value, ast.IfExp):
                for branch in (node.value.body, node.value.orelse):
                    if isinstance(branch, ast.Constant) and isinstance(branch.value, str):
                        found.add(branch.value)
    return found


def test_version_resource_types_match_the_frontend_contract():
    """The TS VersionResourceType union must cover every recorded resource type.

    A type recorded by _record_version but absent from the union is mistyped at
    every use, and the same omission in ApprovalDiff.kind routes those approvals
    to the wrong renderer. Neither fails anywhere else.
    """
    with open(_VERSION_CONTRACT, encoding="utf-8") as f:
        expected = set(json.load(f)["version_resource_types"])
    live = _backend_version_resource_types()
    assert live == expected, (
        "The resource types recorded by the backend drifted from the frontend "
        "contract fixture. Update tests/contract/version_resource_types.json, "
        "the VersionResourceType union in frontend_src/types.ts, and the map in "
        "frontend_src/__tests__/contract.test.ts. If the new type's version "
        "payload is the raw {content, bytes} blob, also add it to "
        "RAW_CONTENT_TYPES in frontend_src/views/ChangesView.tsx."
    )


def test_versioned_resource_types_accepts_every_recorded_type():
    """VersionStore.record RAISES on a type absent from VERSIONED_RESOURCE_TYPES.

    _record_version swallows that deliberately (history capture must never break
    the write it records), so a type missing from the const set silently loses
    its ENTIRE rollback path while every write still reports success. The
    frontend fixture check cannot see this because the two sets are maintained
    separately.
    """
    from custom_components.phoenix_mcp.const import VERSIONED_RESOURCE_TYPES

    recorded = _backend_version_resource_types()
    missing = sorted(recorded - VERSIONED_RESOURCE_TYPES)
    assert missing == [], (
        f"_record_version records {missing} but const.VERSIONED_RESOURCE_TYPES "
        "rejects them, so their version history is silently dropped."
    )


def test_version_resource_type_scan_still_finds_the_call_sites():
    # Guards the guard: if _record_version is refactored to pass the type
    # positionally or via a variable, the regex silently returns fewer types and
    # the assertions above would pass while checking almost nothing.
    assert len(_backend_version_resource_types()) >= 10


_PROVIDER_CONTRACT = os.path.join(
    os.path.dirname(__file__), "contract", "agentcli_provider_kinds.json")


def test_agentcli_provider_kinds_match_the_frontend_contract():
    """The frontend provider-kind union covers both AGENT_CHAT_PROVIDERS and DECISION_PROVIDERS.

    Eligibility for conversation is enforced separately by the registry, account
    resolver and catalog filtering, not by this transport union.
    """
    from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_PROVIDERS
    from custom_components.phoenix_mcp.routing.routing_tables import DECISION_PROVIDERS

    with open(_PROVIDER_CONTRACT, encoding="utf-8") as f:
        expected = set(json.load(f)["agentcli_provider_kinds"])
    assert set(AGENT_CHAT_PROVIDERS | DECISION_PROVIDERS) == expected, (
        "provider_constants.AGENT_CHAT_PROVIDERS drifted from the frontend contract fixture. "
        "Update tests/contract/agentcli_provider_kinds.json, the "
        "AgentCliProviderKind union and KINDS table in the frontend, and add the "
        "kind's endpoint defaults to llm.accounts._KINDS."
    )


def test_contract_fixture_covers_every_capability():
    # The cap_* fields are the most drift-prone (each new capability touches both
    # sides), so the fixture must carry the full canonical capability set.
    from custom_components.phoenix_mcp.const import CAPABILITY_NAMES

    with open(_CONTRACT, encoding="utf-8") as f:
        keys = set(json.load(f)["access_key_record_keys"])
    assert set(CAPABILITY_NAMES) <= keys


_CAP_MATRIX = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "frontend_src", "components", "CapabilityMatrix.tsx",
)

# One entry of the frontend CAPS table. The fields always appear in this order,
# which is what makes a regex sufficient here.
_CAP_ENTRY_RE = re.compile(
    r'key:\s*"(?P<key>cap_\w+)",\s*'
    r'labelKey:\s*"[^"]*",\s*'
    r'descriptionKey:\s*"[^"]*",\s*'
    r'tier:\s*"(?P<tier>\w+)",\s*'
    r'confirmAvailable:\s*(?P<confirm>true|false),'
)


def _frontend_caps() -> dict[str, tuple[str, bool]]:
    """The panel's own tier / confirm-availability table, read from source."""
    with open(_CAP_MATRIX, encoding="utf-8") as f:
        return {
            m.group("key"): (m.group("tier"), m.group("confirm") == "true")
            for m in _CAP_ENTRY_RE.finditer(f.read())
        }


def test_capability_tier_scan_still_finds_the_frontend_table():
    """Guards the two tests below from passing vacuously if CAPS is reformatted."""
    from custom_components.phoenix_mcp.const import CAPABILITY_NAMES

    found = _frontend_caps()
    assert len(found) == len(CAPABILITY_NAMES), (
        f"parsed {len(found)} entries out of CapabilityMatrix.tsx but there are "
        f"{len(CAPABILITY_NAMES)} capabilities; the CAPS table shape changed and "
        "_CAP_ENTRY_RE no longer matches it."
    )


def test_capability_tiers_match_the_frontend_table():
    """CAPABILITY_TIERS is hand-mirrored into the panel; only this test compares them.

    The backend never reads the tier itself, so a capability filed under the
    wrong tier is invisible server-side and shows up only as a control sitting
    in the wrong group in the UI.
    """
    from custom_components.phoenix_mcp.const import CAPABILITY_NAMES, CAPABILITY_TIERS

    found = _frontend_caps()
    assert set(found) == set(CAPABILITY_NAMES), (
        "the panel's CAPS table and const.CAPABILITY_NAMES disagree on which "
        "capabilities exist. A capability missing from CAPS has no control in "
        "the UI; one only in CAPS renders a control the backend ignores."
    )
    drifted = {k: (v[0], CAPABILITY_TIERS[k]) for k, v in found.items() if v[0] != CAPABILITY_TIERS[k]}
    assert not drifted, (
        f"tier drift between CapabilityMatrix.tsx and const.CAPABILITY_TIERS "
        f"(panel, backend): {drifted}"
    )


def test_confirm_availability_matches_the_frontend_table():
    """A cap the panel offers Confirm for that the backend refuses is a dead-end control.

    The backend rejects a confirm mode for anything outside
    CONFIRM_AVAILABLE_CAPS, so the two disagreeing means either an admin gets an
    error from a control the UI offered, or a gateable capability silently has
    no Confirm option.
    """
    from custom_components.phoenix_mcp.const import CONFIRM_AVAILABLE_CAPS

    found = _frontend_caps()
    drifted = {
        k: (v[1], k in CONFIRM_AVAILABLE_CAPS)
        for k, v in found.items()
        if v[1] != (k in CONFIRM_AVAILABLE_CAPS)
    }
    assert not drifted, (
        f"confirmAvailable drift between CapabilityMatrix.tsx and "
        f"const.CONFIRM_AVAILABLE_CAPS (panel, backend): {drifted}"
    )


_RULE_CONTRACT = os.path.join(os.path.dirname(__file__), "contract", "rule_levels.json")


def test_rule_levels_and_modes_match_the_frontend_contract():
    """The guardrail levels and modes are mirrored into the panel's types, tree, and injector.

    The matching frontend test pins the TS unions and label maps against this fixture.
    """
    from custom_components.phoenix_mcp.const import RULE_LEVELS, RULE_MODES

    with open(_RULE_CONTRACT, encoding="utf-8") as f:
        expected = json.load(f)
    assert list(RULE_LEVELS) == expected["rule_levels"]
    assert sorted(RULE_MODES) == sorted(expected["rule_modes"])


def test_every_rule_level_has_admin_endpoints():
    """Each level is reachable through PUT and DELETE /admin/rules/{level}/{key}."""
    from custom_components.phoenix_mcp.admin.registry import ALL_ADMIN_VIEWS

    urls = {v.url for v in ALL_ADMIN_VIEWS}
    assert "/api/phoenix-mcp/admin/rules" in urls
    assert "/api/phoenix-mcp/admin/rules/{level}/{key}" in urls
    assert "/api/phoenix-mcp/admin/rules-effective" in urls


def _direct_fix_rows() -> set[str]:
    """The fix kinds HealthView.tsx has a button for: its DIRECT_FIXES table, and CHOOSE_FIXES for the fixes
    whose replacement the administrator picks there."""
    path = os.path.join(os.path.dirname(__file__), "..", "frontend_src", "views", "HealthView.tsx")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    rows: set[str] = set()
    for name in ("const DIRECT_FIXES", "const CHOOSE_FIXES"):
        table = source[source.index(name):]
        rows |= set(re.findall(r"^  (\w+): \{", table[:table.index("\n};")], re.M))
    return rows


def test_every_fix_health_queues_itself_has_a_button():
    """A fix with nothing to choose shows no button at all without its DIRECT_FIXES row.

    The table is the same in both editions: an edition with repairs of its own uses every row, and
    the other leaves only such repairs unused.
    """
    from custom_components.phoenix_mcp.edition import EDITION
    from custom_components.phoenix_mcp.health.fixes import FIX_KINDS

    rows = _direct_fix_rows()
    direct = {kind.name for kind in FIX_KINDS.values() if kind.direct is not None or kind.built}
    assert direct - rows == set(), "fixes without a button"
    unused = rows - direct
    if EDITION.health_repair_actions:
        assert unused == set(), "buttons without a fix"
    else:
        assert {name for name in unused if not name.startswith("security_")} == set(), "buttons without a fix"


def test_every_internal_source_has_a_name_in_the_logs_window():
    """A source of Phoenix's own that the panel cannot name shows as its stored slug, like an address."""
    from custom_components.phoenix_mcp.audit import _INTERNAL_SOURCES

    path = os.path.join(os.path.dirname(__file__), "..", "frontend_src", "utils", "audit_source.ts")
    with open(path, encoding="utf-8") as f:
        source = f.read()
    table = source[source.index("const SOURCE_LABEL_KEYS"):]
    assert set(re.findall(r"^  (\w+): \"", table[:table.index("\n};")], re.M)) == set(_INTERNAL_SOURCES)
