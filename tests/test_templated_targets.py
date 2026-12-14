"""A templated entity_id names no entity, so reference reports leave it out; one that only joins fixed
strings always renders the same IDs, so it names them.

An automation or script whose target is a template is checked: the save warning, the
`referenced_entities` of validate_automation_or_script and the dangling references of
get_relationships report the plain IDs it names beside the template and nothing from inside the
template, also when a comma inside the template would cut a piece that reads as an ID. The
guardrail step reading keeps reading a templated call as it did.
"""

from __future__ import annotations

import json
from unittest.mock import patch

import pytest
import yaml
from homeassistant.helpers import entity_registry as er
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionNode, PermissionTree
from custom_components.phoenix_mcp.automation_refs import call_references, entity_ids_in
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.tools import discovery
from tests.runtime_fixtures import EXPOSURE_SHOWN as SHOWN, exposure_body as _body, exposure_data as _data, exposure_key as _key

# A variable and a list of three quoted IDs joined at run time: the second holds commas that once cut
# `'light.b'` out as an ID.
TEMPLATES = (
    "{{ tracking }}",
    "{{ ['light.a', 'light.b', 'light.c'] | join(',') }}",
)
GONE = "light.gone"


def _automation(target: object) -> dict:
    return {"alias": "Follow", "triggers": [{"trigger": "state", "entity_id": SHOWN}],
            "actions": [{"action": "light.turn_on", "target": {"entity_id": target}}]}


def _script(target: object) -> dict:
    return {"alias": "Follow", "sequence": [{"action": "light.turn_on", "target": {"entity_id": target}}]}


_CONFIGS = {"automation": _automation, "script": _script}


@pytest.mark.parametrize("template", TEMPLATES)
def test_a_template_names_no_entity(template):
    assert entity_ids_in(template) == set()
    assert entity_ids_in([template, " Light.Kitchen "]) == {"light.kitchen"}


def test_a_template_of_fixed_strings_names_what_it_always_renders():
    """Joining fixed strings has one result, which Home Assistant reads as the IDs it spells."""
    assert entity_ids_in("{{ 'light.' ~ 'gone_lamp' }}") == {"light.gone_lamp"}
    assert entity_ids_in("{{ 'light.a,light.b' }}") == {"light.a", "light.b"}
    assert entity_ids_in("{{ 'light.' ~ room }}") == set()
    assert entity_ids_in("{{ 'light.' + states('input_text.lamp') }}") == set()


def test_plain_ids_still_split_at_commas():
    assert entity_ids_in("light.a, light.b") == {"light.a", "light.b"}
    assert entity_ids_in(["light.a,light.b", 3, None]) == {"light.a", "light.b"}
    assert entity_ids_in({"entity_id": "light.a"}) == set()


@pytest.mark.parametrize("kind", ["automation", "script"])
@pytest.mark.parametrize("template", TEMPLATES)
async def test_validate_lists_no_templated_reference(home, kind, template):
    config = _CONFIGS[kind]([template, SHOWN])
    result = await _call_tool("validate_automation_or_script", {"type": kind, "config": config}, _key(), home, _data())
    assert result[1] == "allowed", result
    assert [row["entity_id"] for row in _body(result)["referenced_entities"]] == [SHOWN]


@pytest.mark.parametrize("kind", ["automation", "script"])
@pytest.mark.parametrize("template", TEMPLATES)
async def test_saving_a_templated_target_warns_of_nothing(home, kind, template):
    assert discovery.reference_warnings(home, _key(), kind, _CONFIGS[kind](template)) == []
    # The same check still names a plain ID that is gone.
    [warning] = discovery.reference_warnings(home, _key(), kind, _CONFIGS[kind]([template, GONE]))
    assert warning.endswith(f": {GONE}.")


def _reader() -> AccessKeyRecord:
    return AccessKeyRecord(id="read", name="read", access_key_hash="hash", created_by="admin", created_at=utcnow(),
        cap_search="allow", permissions=PermissionTree(domains={
            kind: PermissionNode(state="GREEN") for kind in ("light", "automation", "script")}))


async def test_a_templated_target_is_no_dangling_reference(home):
    automations = [{**_automation([template, GONE]), "id": f"follow_{number}"} for number, template in enumerate(TEMPLATES)]
    scripts = {f"follow_{number}": _script([template, GONE]) for number, template in enumerate(TEMPLATES)}
    registry = er.async_get(home)
    for domain in ("automation", "script"):
        for number in range(len(TEMPLATES)):
            entry = registry.async_get_or_create(domain, domain, f"follow_{number}", suggested_object_id=f"follow_{number}")
            home.states.async_set(entry.entity_id, "on")
    for filename, content in (("automations.yaml", automations), ("scripts.yaml", scripts)):
        with open(home.config.path(filename), "w") as file:
            yaml.safe_dump(content, file)
    with patch.object(discovery, "_relationship_graph_hits", return_value=(set(), [], False)):
        result = await discovery._tool_get_relationships({"scope": {"kind": "entity", "id": SHOWN}}, _reader(), home)
    assert result[1] == "allowed", result
    body = json.loads(result[0]["content"][0]["text"])
    assert [row["entity_id"] for row in body["dangling_references"]] == [GONE]


@pytest.mark.parametrize("template", TEMPLATES[1:])
def test_the_guardrail_reading_of_a_templated_call_is_unchanged(template):
    """Every piece of a templated target still reaches the guardrail step reading."""
    named, _targets, _values = call_references({"action": "light.turn_on", "target": {"entity_id": template}})
    assert {piece.strip().lower() for piece in template.split(",")} == named
