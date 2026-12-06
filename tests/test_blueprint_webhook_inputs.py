"""A blueprint input that becomes a webhook ID is masked by get_yaml_config, as webhook_id itself is.

The automation stores the input under the blueprint's own name, so only the blueprint says which
input is the webhook ID (`webhook_id: !input hook`). Its other inputs stay readable. A blueprint that
cannot be read, or whose path no file can have, masks every input of the automations using it, and
the reply says why. A script blueprint has no trigger, so its inputs stay readable. Inputs given
through YAML merge keys are found where the merged mapping puts them.
"""

from __future__ import annotations

import json
import textwrap
import uuid
from unittest.mock import MagicMock

import pytest
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord, PermissionTree
from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery
from custom_components.phoenix_mcp.tool_dispatch import _call_tool

HOOK_BLUEPRINT = """
blueprint:
  name: Hook
  domain: automation
  input:
    hook: {name: Hook}
    light: {name: Light}
triggers:
  - trigger: webhook
    allowed_methods: [POST]
    webhook_id: !input hook
actions:
  - action: light.toggle
    target: !input light
"""
SCRIPT_BLUEPRINT = """
blueprint:
  name: Say
  domain: script
  input:
    words: {name: Words}
sequence:
  - action: notify.notify
    data: {message: !input words}
"""
AUTOMATIONS = """
- id: garage
  alias: Garage
  use_blueprint:
    path: me/hook.yaml
    input:
      hook: garage-door-9f3k
      light: {entity_id: light.porch}
- id: gone
  alias: Gone
  use_blueprint:
    path: me/missing.yaml
    input:
      anything: back-door-77aa
- id: say
  alias: Say
  use_blueprint:
    path: me/say.yaml
    input:
      words: hello there
- id: plain
  alias: Plain
  triggers: [{trigger: webhook, webhook_id: plain-hook-1}]
"""


def _access_key() -> AccessKeyRecord:
    return AccessKeyRecord(id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(),
                           created_by="u", permissions=PermissionTree(), cap_yaml_edit="allow")


def _data():
    value = MagicMock()
    value.config_recovery = ConfigurationRecovery()
    return value


@pytest.fixture
def config_dir(isolated_config_dir):
    for domain, name, text in (("automation", "hook.yaml", HOOK_BLUEPRINT), ("script", "say.yaml", SCRIPT_BLUEPRINT)):
        folder = isolated_config_dir / "blueprints" / domain / "me"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(textwrap.dedent(text), encoding="utf-8")
    (isolated_config_dir / "automations.yaml").write_text(textwrap.dedent(AUTOMATIONS), encoding="utf-8")
    return isolated_config_dir


async def _read(hass, **args) -> dict:
    result, outcome, _ = await _call_tool("get_yaml_config", {"file": "automations.yaml", **args},
                                          _access_key(), hass, _data())
    assert outcome == "allowed", result
    return json.loads(result["content"][0]["text"])


async def test_the_whole_file_masks_the_webhook_input_and_keeps_the_rest(hass, config_dir):
    body = await _read(hass)
    content = body["content"]
    for hidden in ("garage-door-9f3k", "back-door-77aa", "plain-hook-1"):
        assert hidden not in content
    for kept in ("light.porch", "hello there", "me/hook.yaml"):
        assert kept in content
    assert "me/missing.yaml" in body["note"]


async def test_a_key_read_masks_the_same_inputs(hass, config_dir):
    (config_dir / "configuration.yaml").write_text(
        "automation:\n" + textwrap.indent(textwrap.dedent(AUTOMATIONS), "  "), encoding="utf-8")
    result, outcome, _ = await _call_tool("get_yaml_config", {"file": "configuration.yaml", "key": "automation"},
                                          _access_key(), hass, _data())
    content = json.loads(result["content"][0]["text"])["content"]
    assert outcome == "allowed"
    assert "garage-door-9f3k" not in content and "back-door-77aa" not in content
    assert "light.porch" in content and "hello there" in content


async def test_a_file_without_blueprints_reads_as_before(hass, isolated_config_dir):
    (isolated_config_dir / "automations.yaml").write_text("- id: a\n  alias: A\n", encoding="utf-8")
    body = await _read(hass)
    assert "note" not in body and "alias: A" in body["content"]


MERGED = {
    "merge_under_input": "- id: a\n  use_blueprint:\n    path: me/hook.yaml\n    input:\n      <<: {hook: HOOKID-1}\n",
    "merge_around_use_blueprint": "- id: a\n  use_blueprint:\n    <<: {path: me/hook.yaml, input: {hook: HOOKID-1}}\n",
    "merge_of_anchor": "- id: a\n  use_blueprint:\n    path: me/hook.yaml\n    input:\n      <<: &h {hook: HOOKID-1}\n",
    "merge_of_a_list": ("- id: a\n  use_blueprint:\n    path: me/hook.yaml\n    input:\n"
                        "      <<: [{light: {entity_id: light.porch}}, {hook: HOOKID-1}]\n"),
    "merged_automation": "- <<: {use_blueprint: {path: me/hook.yaml, input: {hook: HOOKID-1}}}\n  id: a\n",
}


@pytest.mark.parametrize("name", sorted(MERGED))
async def test_a_webhook_input_reached_through_a_merge_key_is_masked(hass, config_dir, name):
    (config_dir / "automations.yaml").write_text(MERGED[name], encoding="utf-8")
    content = (await _read(hass))["content"]
    assert "HOOKID-1" not in content
    assert "me/hook.yaml" in content


async def test_a_blueprint_path_with_a_nul_masks_every_input_and_says_so(hass, config_dir):
    (config_dir / "automations.yaml").write_text(
        '- id: a\n  use_blueprint:\n    path: "me/ho\\0ok.yaml"\n    input: {hook: HOOKID-2, light: porch-light}\n',
        encoding="utf-8")
    body = await _read(hass)
    assert "HOOKID-2" not in body["content"] and "porch-light" not in body["content"]
    assert "note" in body
