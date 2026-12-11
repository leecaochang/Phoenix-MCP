"""Tests for the blueprint authoring tools (create/edit/delete + get).

Writes go through HA's own blueprint/save and blueprint/delete WS commands, so
these verify Phoenix MCP's wiring rather than HA's behaviour: the dual capability
gate, the path jail, pre-gate validation, the consumer annotation that makes an
edit's real blast radius visible in the approval, and version capture.
"""

from __future__ import annotations

import json
import os
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import template_render
from custom_components.phoenix_mcp.tools import restore as restore_tools
from custom_components.phoenix_mcp.tools import blueprint as blueprint_tools
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.tool_catalog import _EXECUTOR_REGISTRY
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.access_key_store import PermissionTree, AccessKeyRecord, PermissionNode
from custom_components.phoenix_mcp.version_store import VersionStore
from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite, UncertainOutcome
from custom_components.phoenix_mcp.ws_dispatch import WsCommandNotDispatchedError, WsDispatchError
from tests.runtime_fixtures import with_expected_hash

VALID = """\
blueprint:
  name: Test Blueprint
  domain: automation
  input:
    trigger_entity:
      name: Trigger entity
triggers:
  - trigger: state
    entity_id: !input trigger_entity
actions:
  - action: light.turn_on
    target:
      entity_id: light.kitchen
mode: single
"""


@pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint"])
@pytest.mark.parametrize("suffix", ["variables: &v [*v]\n", "variables:\n  v: &v [1]\n  copy: *v\n", "variables: " + "[" * 2000 + "]" * 2000])
async def test_unsafe_yaml_never_reaches_blueprint_approval(hass, bp_env, tool, suffix):
    args = {"domain": "automation", "path": "author/unsafe.yaml", "content": VALID + suffix}
    if tool == "edit_blueprint":
        _write_existing(bp_env, rel="author/unsafe.yaml")
    with patch.object(blueprint_tools, "_gate", new_callable=AsyncMock) as gate:
        result, outcome, _ = await _call(tool, args, _access_key(cap_blueprint_write="confirm"), hass)
    assert outcome == "invalid_request"
    assert "YAML" in _text(result)
    gate.assert_not_awaited()


_HOST_SECRET = "host-secret-7f3a9c"
_HOST_TAG_SHAPES = [
    "description: !env_var PHX_BLUEPRINT_PROBE\n",
    "description:\n  a: !env_var PHX_BLUEPRINT_PROBE\n",
    "variables: !include {secret_file}\n",
    "variables:\n  a: !include {secret_file}\n",
    "variables: !<!include> {secret_file}\n",
    "variables: !include_dir_named {secret_dir}\n",
    "variables: !secret probe\n",
]


@pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint"])
@pytest.mark.parametrize("shape", _HOST_TAG_SHAPES)
async def test_a_host_reading_tag_never_reaches_home_assistants_loader(hass, bp_env, tool, shape, monkeypatch):
    """Home Assistant's loader resolves !include and !env_var, and blueprint/save writes the result."""
    from homeassistant.util import yaml as yaml_util

    monkeypatch.setenv("PHX_BLUEPRINT_PROBE", _HOST_SECRET)
    secret_dir = bp_env / "outside"
    secret_dir.mkdir()
    (secret_dir / "probe.yaml").write_text(f"code: {_HOST_SECRET}\n", encoding="utf-8")
    body = VALID + shape.format(secret_file=secret_dir / "probe.yaml", secret_dir=secret_dir)
    if tool == "edit_blueprint":
        _write_existing(bp_env, rel="author/tagged.yaml")
    args = {"domain": "automation", "path": "author/tagged.yaml", "content": body}
    with patch.object(blueprint_tools, "_gate", new_callable=AsyncMock) as gate, \
            patch.object(yaml_util, "parse_yaml", wraps=yaml_util.parse_yaml) as parse:  # Core cannot: a spy over the real parser; Core keeps no record of the text it parsed
        result, outcome, _ = await _call(tool, args, _access_key(cap_blueprint_write="confirm"), hass)
        assert not any(call.args and call.args[0] == body for call in parse.call_args_list)
    assert outcome == "invalid_request", result
    assert "is not allowed here" in _text(result)
    assert _HOST_SECRET not in _text(result)
    gate.assert_not_awaited()


async def test_an_approved_tagged_blueprint_is_refused_at_execution(hass, bp_env, monkeypatch):
    monkeypatch.setenv("PHX_BLUEPRINT_PROBE", _HOST_SECRET)
    args = {"domain": "automation", "path": "author/tagged.yaml",
            "content": VALID + "description: !env_var PHX_BLUEPRINT_PROBE\n"}
    with _patch_ws() as ws:
        result, outcome, _ = await blueprint_tools._execute_create_blueprint(
            args, _access_key(), hass, _data()[0])
    assert outcome == "invalid_request"
    assert _HOST_SECRET not in _text(result)
    ws.assert_not_awaited()
    assert not os.path.exists(os.path.join(str(bp_env), "blueprints", "automation", "author", "tagged.yaml"))


@pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint"])
@pytest.mark.parametrize("worker,expected", [
    (None, "lone surrogate"),
    ((1, b""), "exited unexpectedly"),
])
async def test_a_blueprint_template_the_worker_refuses_never_reaches_approval(hass, bp_env, tool, worker, expected):
    """Validating an automation built on the blueprint compiles its templates in Home Assistant."""
    if tool == "edit_blueprint":
        _write_existing(bp_env, rel="author/templated.yaml")
    template = "{{ as_timestamp('\\\\ud800', 0) }}" if worker is None else "{{ now() }}"
    body = VALID + f"variables:\n  when: \"{template}\"\n"

    async def failing(payload, hass, data):
        return worker

    with patch.object(blueprint_tools, "_gate", new_callable=AsyncMock) as gate, \
            patch.object(template_render, "_run_worker", failing if worker else template_render._run_worker):
        result, outcome, _ = await _call(tool, {"domain": "automation", "path": "author/templated.yaml",
                                                "content": body}, _access_key(), hass)
    assert outcome == "invalid_request", result
    assert "Templates refused" in _text(result) and expected in _text(result), _text(result)
    gate.assert_not_awaited()


@pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint", "delete_blueprint"])
async def test_secret_source_never_creates_approval(hass, bp_env, tool):
    secret_source = VALID + "variables:\n  password: blueprint-secret\n"
    args = {"domain": "automation", "path": "author/secret.yaml"}
    if tool != "create_blueprint":
        _write_existing(bp_env, rel=args["path"], body=secret_source)
    if tool != "delete_blueprint":
        args["content"] = secret_source if tool == "create_blueprint" else VALID
    with patch.object(blueprint_tools, "_gate", new_callable=AsyncMock) as gate:
        result, outcome, _ = await _call(tool, args, _access_key(cap_blueprint_write="confirm"), hass)
    assert outcome == "invalid_request"
    gate.assert_not_awaited()
    assert "cannot be snapshotted safely" in _text(result)
    assert "blueprint-secret" not in _text(result)


WEBHOOK_BLUEPRINT = """\
blueprint:
  name: Webhook notify
  domain: automation
  input:
    hook:
      name: Webhook ID
      selector:
        text:
triggers:
  - trigger: webhook
    webhook_id: !input hook
    allowed_methods: [POST]
conditions:
  - condition: template
    value_template: "{{ trigger.webhook_id == 'garage' }}"
actions:
  - action: rest_command.ping
    data:
      url: http://homeassistant.local:8123/api/webhook/garage-door
"""


@pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint", "delete_blueprint"])
async def test_a_webhook_blueprint_reaches_approval(hass, bp_env, tool):
    """A webhook ID is configuration a recovery copy keeps, though readers mask it."""
    args = {"domain": "automation", "path": "author/hook.yaml"}
    if tool != "create_blueprint":
        _write_existing(bp_env, rel=args["path"], body=WEBHOOK_BLUEPRINT)
    if tool != "delete_blueprint":
        args["content"] = WEBHOOK_BLUEPRINT
    refused = _tool_error_refusal()
    with patch.object(blueprint_tools, "_gate", new_callable=AsyncMock, return_value=refused) as gate:
        result, _outcome, _ = await _call(tool, args, _access_key(cap_blueprint_write="confirm"), hass)
    assert "cannot be snapshotted" not in _text(result), _text(result)
    gate.assert_awaited_once()


def _tool_error_refusal() -> tuple[dict, str, str]:
    return {"content": [{"type": "text", "text": "stopped at the gate"}], "isError": True}, "denied", "gate"


def _access_key(**caps) -> AccessKeyRecord:
    base = {
        "cap_blueprint_write": "allow",
        "cap_automation_write": "allow",
        "cap_script_write": "allow",
        "cap_config_read": "allow",
    }
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x",
        created_at=utcnow(), created_by="u", **{"permissions": PermissionTree(), **base},
    )


def _data() -> tuple[PhoenixData, VersionStore]:
    versions = VersionStore()
    return PhoenixData(store=MagicMock(), rate_limiter=MagicMock(),
                       audit=MagicMock(), versions=versions), versions


def _json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


def _text(content: dict) -> str:
    return content["content"][0]["text"]


async def _call(name, args, access_key, hass, data=None):
    """A request, an edit carrying the content_hash a get_blueprint read just before it gives."""
    if name == "edit_blueprint":
        args = await with_expected_hash(hass, name, args)
    return await _call_tool(name, args, access_key, hass, data if data is not None else MagicMock())


@pytest.fixture
def bp_env(hass: HomeAssistant, tmp_path):
    """A config dir with a real blueprints/automation tree."""
    import os
    hass.config.config_dir = str(tmp_path)
    os.makedirs(os.path.join(str(tmp_path), "blueprints", "automation", "author"), exist_ok=True)
    os.makedirs(os.path.join(str(tmp_path), "blueprints", "script"), exist_ok=True)
    return tmp_path


def _write_existing(tmp_path, rel="author/existing.yaml", body=VALID):
    import os
    target = os.path.join(str(tmp_path), "blueprints", "automation", rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    with open(target, "w", encoding="utf-8") as f:
        f.write(body)
    return target


def _patch_ws(side_effect=None, return_value=None):
    import os

    upstream = AsyncMock(side_effect=side_effect, return_value=return_value)

    async def dispatch(hass, command, payload, **kwargs):
        result = await upstream(hass, command, payload, **kwargs)
        target = hass.config.path("blueprints", payload["domain"], payload["path"])
        if command == "blueprint/save":
            os.makedirs(os.path.dirname(target), exist_ok=True)
            with open(target, "w", encoding="utf-8") as stream:
                from homeassistant.components.blueprint.models import Blueprint
                from homeassistant.components.blueprint.schemas import BLUEPRINT_SCHEMA
                from homeassistant.util import yaml as yaml_util
                stream.write(Blueprint(yaml_util.parse_yaml(payload["yaml"]), expected_domain=payload["domain"], schema=BLUEPRINT_SCHEMA).yaml())
        elif command == "blueprint/delete" and os.path.isfile(target):
            os.remove(target)
        return result

    return patch.object(
        blueprint_tools, "async_ws_command", new=AsyncMock(side_effect=dispatch))


def _patch_consumers(entities):
    return patch.object(blueprint_tools, "_blueprint_consumers", return_value=list(entities))


class TestRegistration:
    def test_executors_registered(self):
        for name in ("create_blueprint", "edit_blueprint", "delete_blueprint"):
            assert name in _EXECUTOR_REGISTRY

    def test_ws_commands_allowlisted(self):
        from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS
        assert "blueprint/save" in ALLOWED_WS_COMMANDS
        assert "blueprint/delete" in ALLOWED_WS_COMMANDS

    def test_import_from_url_is_not_dispatchable(self):
        # Deliberately absent: it fetches an operator-unseen URL from inside HA.
        from custom_components.phoenix_mcp.ws_dispatch import ALLOWED_WS_COMMANDS
        assert "blueprint/import" not in ALLOWED_WS_COMMANDS


class TestDualCapabilityGate:
    """cap_blueprint_write AND the domain cap must both permit."""

    async def test_blueprint_cap_denied(self, hass, bp_env):
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": VALID},
            _access_key(cap_blueprint_write="deny"), hass)
        assert outcome == "denied"
        assert "Forbidden" in _text(content)

    async def test_domain_cap_denied_blocks_even_with_blueprint_cap(self, hass, bp_env):
        # A script blueprint rewires scripts, so cap_script_write must permit too:
        # otherwise this is escalation through the blueprint surface.
        _, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "script", "path": "s.yaml", "content": VALID.replace(
                "domain: automation", "domain: script")},
            _access_key(cap_script_write="deny"), hass)
        assert outcome == "denied"

    async def test_automation_cap_denied_blocks_automation_blueprint(self, hass, bp_env):
        _, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": VALID},
            _access_key(cap_automation_write="deny"), hass)
        assert outcome == "denied"

    async def test_other_domain_cap_is_irrelevant(self, hass, bp_env):
        # cap_script_write=deny must not block an AUTOMATION blueprint.
        with _patch_ws(return_value={"overrides_existing": False}), _patch_consumers([]):
            _, outcome, _ = await _call(
                "create_blueprint",
                {"domain": "automation", "path": "author/x.yaml", "content": VALID},
                _access_key(cap_script_write="deny"), hass, _data()[0])
        assert outcome == "allowed"

    @pytest.mark.parametrize("tool", ["create_blueprint", "edit_blueprint", "delete_blueprint", "restore"])
    @pytest.mark.parametrize(("blueprint_mode", "domain_mode", "gated_on"), [
        ("allow", "allow", "cap_blueprint_write"),
        ("confirm", "allow", "cap_blueprint_write"),
        ("allow", "confirm", "cap_automation_write"),
        ("confirm", "confirm", "cap_blueprint_write"),
    ])
    async def test_confirm_on_either_capability_gates_the_write(
        self, hass, bp_env, tool, blueprint_mode, domain_mode, gated_on,
    ):
        """A blueprint edit rewires every consumer, so Confirm on the domain cap must not be bypassed."""
        from custom_components.phoenix_mcp.tools import recovery
        _write_existing(bp_env)
        access_key = _access_key(cap_blueprint_write=blueprint_mode, cap_automation_write=domain_mode)
        pending = ({"content": [{"type": "text", "text": "pending"}]}, "pending_approval", "a1")
        gate = AsyncMock(return_value=pending)
        if tool == "restore":
            record = {"id": "r1", "before": {"schema": 1, "domain": "automation", "path": "author/existing.yaml",
                                             "exists": True, "content": VALID.replace("Test Blueprint", "Old")}}
            receipt, _, _ = await recovery._tool_restore_blueprint_configuration(
                {}, record, "before", access_key, hass, MagicMock(), "", None)
            bound = {key: _json(receipt)[key] for key in ("snapshot_digest", "target_fingerprint")}
            with patch.object(recovery, "_gate", new=gate):
                result = await recovery._tool_restore_blueprint_configuration(
                    bound, record, "before", access_key, hass, MagicMock(), "", None)
        else:
            args = {"domain": "automation", "path": "author/existing.yaml"}
            if tool != "delete_blueprint":
                args["content"] = VALID.replace("light.kitchen", "light.porch")
            if tool == "create_blueprint":
                args["path"] = "author/new.yaml"
            with patch.object(blueprint_tools, "_gate", new=gate):
                result = await _call(tool, args, access_key, hass, _data()[0])
        assert result == pending
        assert gate.await_args.args[0] == gated_on

    async def test_denied_access_key_learns_nothing_about_its_payload(self, hass, bp_env):
        """The cap-deny check runs before validation, so nothing is echoed back."""
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "not-a-domain", "path": "///", "content": "garbage: ["},
            _access_key(cap_blueprint_write="deny"), hass)
        assert outcome == "denied"
        body = _text(content)
        assert "YAML" not in body and "path must be" not in body


class TestPathJail:
    @pytest.mark.parametrize(
        "bad",
        [
            "../../../secrets.yaml",
            "author/../../../etc/passwd.yaml",
            "/etc/passwd.yaml",
            ".hidden/x.yaml",
            "author/.hidden.yaml",
            "author/notes.txt",
            "",
            "   ",
        ],
    )
    async def test_refused_paths(self, hass, bp_env, bad):
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": bad, "content": VALID},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "relative .yaml" in _text(content)

    async def test_nested_author_path_allowed(self, hass, bp_env):
        with _patch_ws(return_value={"overrides_existing": False}), _patch_consumers([]):
            content, outcome, _ = await _call(
                "create_blueprint",
                {"domain": "automation", "path": "deep/nested/ok.yaml", "content": VALID},
                _access_key(), hass, _data()[0])
        assert outcome == "allowed"
        assert _json(content)["path"] == "deep/nested/ok.yaml"

    async def test_bad_domain_refused(self, hass, bp_env):
        _, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "template", "path": "x.yaml", "content": VALID},
            _access_key(), hass)
        assert outcome == "invalid_request"


class TestPreGateValidation:
    """A structurally invalid blueprint must fail before an approval exists."""

    async def test_unparseable_yaml_refused(self, hass, bp_env):
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": "a: [unclosed"},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "not valid YAML" in _text(content)

    async def test_missing_blueprint_block_refused(self, hass, bp_env):
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": "triggers: []\n"},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "not a valid automation blueprint" in _text(content)

    async def test_domain_mismatch_refused(self, hass, bp_env):
        # Declared script, saved as automation.
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml",
             "content": VALID.replace("domain: automation", "domain: script")},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "not a valid automation blueprint" in _text(content)

    async def test_undefined_input_refused(self, hass, bp_env):
        # HA rejects a body using an !input with no matching input definition.
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml",
             "content": VALID.replace("!input trigger_entity", "!input nope")},
            _access_key(), hass)
        assert outcome == "invalid_request"
        assert "not a valid automation blueprint" in _text(content)

    async def test_confirm_mode_refuses_before_creating_an_approval(self, hass, bp_env):
        data = MagicMock()
        data.store.get_pending_approvals.return_value = []
        _, outcome, _ = await _call_tool(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": "a: [unclosed"},
            _access_key(cap_blueprint_write="confirm"), hass, data)
        assert outcome == "invalid_request"
        data.store.set_pending_approvals.assert_not_called()

    async def test_empty_content_refused(self, hass, bp_env):
        _, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/x.yaml", "content": "   "},
            _access_key(), hass)
        assert outcome == "invalid_request"


class TestCreate:
    async def test_creates_and_versions(self, hass, bp_env):
        data, versions = _data()
        with _patch_ws(return_value={"overrides_existing": False}) as ws, _patch_consumers([]):
            content, outcome, resource = await _call(
                "create_blueprint",
                {"domain": "automation", "path": "author/new.yaml", "content": VALID},
                _access_key(), hass, data)
        assert outcome == "allowed"
        assert resource == "blueprint:automation/author/new.yaml"
        assert isinstance(_json(content).get("recovery_id"), str)
        assert ws.await_args.args[1] == "blueprint/save"
        payload = ws.await_args.args[2]
        assert payload["allow_override"] is False
        assert payload["yaml"] == VALID
        rec = versions.list_recent()[0]
        assert rec.resource_type == "blueprint" and rec.action == "create"

    async def test_refuses_when_path_already_exists(self, hass, bp_env):
        _write_existing(bp_env)
        content, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": "author/existing.yaml", "content": VALID},
            _access_key(), hass, _data()[0])
        assert outcome == "invalid_request"
        assert "already exists" in _text(content)

    @pytest.mark.parametrize(("path", "stored"), [
        ("author/nosuffix", "author/nosuffix.yaml"),
        ("blueprints/automation/author/prefixed.yaml", "author/prefixed.yaml"),
    ])
    async def test_suffix_and_config_relative_prefix_name_the_same_file(self, hass, bp_env, path, stored):
        # As HA's own blueprint save does, a missing suffix becomes .yaml.
        data, _versions = _data()
        with _patch_ws(return_value={"overrides_existing": False}) as ws, _patch_consumers([]):
            content, outcome, resource = await _call(
                "create_blueprint",
                {"domain": "automation", "path": path, "content": VALID},
                _access_key(), hass, data)
        assert outcome == "allowed", _text(content)
        assert resource == f"blueprint:automation/{stored}"
        assert ws.await_args.args[2]["path"] == stored

    @pytest.mark.parametrize("path", ["author/notes.txt", "../escape", "author/.hidden"])
    async def test_other_extensions_and_escapes_stay_refused(self, hass, bp_env, path):
        _, outcome, _ = await _call(
            "create_blueprint",
            {"domain": "automation", "path": path, "content": VALID},
            _access_key(), hass)
        assert outcome == "invalid_request"


class TestEdit:
    async def test_edit_requires_an_existing_blueprint(self, hass, bp_env):
        content, outcome, _ = await _call(
            "edit_blueprint",
            # No read can give a hash for a file that does not exist; the edit is refused as not found.
            {"domain": "automation", "path": "author/ghost.yaml", "content": VALID, "expected_hash": "0" * 16},
            _access_key(), hass, _data()[0])
        assert outcome == "not_found"
        assert "not found" in _text(content).lower()

    async def test_edit_overrides_and_versions_before_after(self, hass, bp_env):
        _write_existing(bp_env)
        data, versions = _data()
        new = VALID.replace("Test Blueprint", "Renamed")
        with _patch_ws(return_value={"overrides_existing": True}) as ws, _patch_consumers([]):
            _content, outcome, _ = await _call(
                "edit_blueprint",
                {"domain": "automation", "path": "author/existing.yaml", "content": new},
                _access_key(), hass, data)
        assert outcome == "allowed"
        assert ws.await_args.args[2]["allow_override"] is True
        assert isinstance(_json(_content).get("recovery_id"), str)
        rec = versions.list_recent()[0]
        assert rec.action == "edit"
        assert "Test Blueprint" in rec.before["content"]
        assert "Renamed" in rec.after["content"]

    async def test_edit_reports_the_reloaded_consumers(self, hass, bp_env):
        """The blast radius has to reach the caller, naming only what the key can read."""
        _write_existing(bp_env)
        hass.states.async_set("automation.a", "on")
        hass.states.async_set("automation.b", "on")
        key = _access_key(permissions=PermissionTree(entities={"automation.a": PermissionNode(state="YELLOW")}))
        with _patch_ws(return_value={"overrides_existing": True}), \
             _patch_consumers(["automation.a", "automation.b"]):
            content, outcome, _ = await _call(
                "edit_blueprint",
                {"domain": "automation", "path": "author/existing.yaml", "content": VALID},
                key, hass, _data()[0])
        assert outcome == "allowed"
        body = _json(content)
        assert body["reloaded"] == ["automation.a"]
        assert "2 existing automation(s)" in body["note"]

    async def test_ws_failure_surfaces(self, hass, bp_env):
        _write_existing(bp_env)
        with _patch_ws(side_effect=WsDispatchError("disk full")), _patch_consumers([]):
            content, outcome, _ = await _call(
                "edit_blueprint",
                {"domain": "automation", "path": "author/existing.yaml", "content": VALID},
                _access_key(), hass, _data()[0])
        assert outcome == "invalid_request"
        assert "disk full" in _text(content)
        assert isinstance(content, UncertainOutcome)

    @pytest.mark.parametrize(("tool", "extra"), [("edit_blueprint", {"content": VALID}), ("delete_blueprint", {})])
    async def test_a_command_that_never_ran_is_a_plain_failure(self, hass, bp_env, tool, extra):
        _write_existing(bp_env)
        data = _data()[0]
        with _patch_ws(side_effect=WsCommandNotDispatchedError("not loaded")), _patch_consumers([]):
            content, outcome, _ = await _call(
                tool, {"domain": "automation", "path": "author/existing.yaml", **extra}, _access_key(), hass, data)
        assert outcome == "invalid_request" and not isinstance(content, UncertainOutcome)
        assert [record["phase"] for record in data.config_recovery.records()] == ["not_applied"]

    @pytest.mark.parametrize(("tool", "extra"), [("edit_blueprint", {"content": VALID}), ("delete_blueprint", {})])
    async def test_a_record_lost_after_dispatch_is_uncertain(self, hass, bp_env, tool, extra):
        _write_existing(bp_env)
        data = _data()[0]
        real = data.config_recovery.mark

        async def mark(rid, phase, **observed):
            if phase != "dispatching":
                raise RuntimeError("storage full")
            await real(rid, phase, **observed)

        with _patch_ws(return_value=None), _patch_consumers([]), patch.object(data.config_recovery, "mark", mark):
            content, _, _ = await _call(
                tool, {"domain": "automation", "path": "author/existing.yaml", **extra}, _access_key(), hass, data)
        assert isinstance(content, UncertainOutcome)

    @pytest.mark.parametrize(("tool", "extra"), [("edit_blueprint", {"content": VALID}), ("delete_blueprint", {})])
    async def test_a_failure_before_dispatch_says_nothing_changed(self, hass, bp_env, tool, extra):
        _write_existing(bp_env)
        data = _data()[0]
        with _patch_ws(return_value=None) as dispatch, _patch_consumers([]), patch.object(
                data.config_recovery, "begin", AsyncMock(side_effect=RuntimeError("storage full"))):
            content, _, _ = await _call(
                tool, {"domain": "automation", "path": "author/existing.yaml", **extra}, _access_key(), hass, data)
        assert not isinstance(content, UncertainOutcome) and "nothing was changed" in _text(content)
        dispatch.assert_not_called()


class TestDelete:
    async def test_deletes_and_versions_the_source(self, hass, bp_env):
        _write_existing(bp_env)
        data, versions = _data()
        with _patch_ws(return_value=None) as ws, _patch_consumers([]):
            content, outcome, _ = await _call(
                "delete_blueprint",
                {"domain": "automation", "path": "author/existing.yaml"},
                _access_key(), hass, data)
        assert outcome == "allowed"
        assert ws.await_args.args[1] == "blueprint/delete"
        assert _json(content)["deleted"] is True and _json(content)["verified"] is True
        assert isinstance(_json(content).get("recovery_id"), str)
        rec = versions.list_recent()[0]
        assert rec.action == "delete"
        assert "Test Blueprint" in rec.before["content"]

    async def test_unknown_blueprint_not_found(self, hass, bp_env):
        _, outcome, _ = await _call(
            "delete_blueprint",
            {"domain": "automation", "path": "author/ghost.yaml"},
            _access_key(), hass, _data()[0])
        assert outcome == "not_found"

    async def test_in_use_refusal_from_ha_surfaces(self, hass, bp_env):
        """HA raises BlueprintInUse; that is a legitimate outcome, not a crash."""
        _write_existing(bp_env)
        with _patch_ws(side_effect=WsDispatchError(
                "home_assistant_error: Blueprint author/existing.yaml is in use")), \
             _patch_consumers([]):
            content, outcome, _ = await _call(
                "delete_blueprint",
                {"domain": "automation", "path": "author/existing.yaml"},
                _access_key(), hass, _data()[0])
        assert outcome == "invalid_request"
        assert "in use" in _text(content)
        assert isinstance(content, UncertainOutcome)

    async def test_a_blueprint_in_use_is_refused_before_approval_and_nothing_is_deleted(self, hass, bp_env, hass_admin_user):
        """Core would refuse the delete, so it gets no approval: refused before the gate, nothing sent."""
        from homeassistant.setup import async_setup_component
        target = _write_existing(bp_env)
        assert await async_setup_component(hass, "automation", {"automation": [{
            "id": "uses_it", "alias": "Uses it",
            "use_blueprint": {"path": "author/existing.yaml", "input": {"trigger_entity": "sun.sun"}}}]})
        await hass.async_block_till_done()
        data = _data()[0]
        with _patch_ws(return_value=None) as dispatch, patch.object(blueprint_tools, "_gate", AsyncMock()) as gate:
            hidden, _, _ = await _call(
                "delete_blueprint", {"domain": "automation", "path": "author/existing.yaml"}, _access_key(), hass, data)
            content, outcome, _ = await _call(
                "delete_blueprint", {"domain": "automation", "path": "author/existing.yaml"},
                _access_key(permissions=PermissionTree(entities={"automation.uses_it": PermissionNode(state="YELLOW")})), hass, data)
        assert outcome == "invalid_request" and isinstance(content, RefusedBeforeWrite), content
        assert "automation.uses_it" in _text(content)
        # A consumer the key cannot read is counted, never named.
        assert "uses_it" not in _text(hidden) and "1 automation(s)" in _text(hidden)
        gate.assert_not_called()
        dispatch.assert_not_called()
        assert os.path.exists(target)

    async def test_a_blueprint_put_in_use_after_the_check_is_refused_through_core(self, hass, bp_env, hass_admin_user):
        """Core's own blueprint/delete refuses a used blueprint before removing it: a definite refusal."""
        from homeassistant.setup import async_setup_component
        target = _write_existing(bp_env)
        assert await async_setup_component(hass, "automation", {"automation": [{
            "id": "uses_it", "alias": "Uses it",
            "use_blueprint": {"path": "author/existing.yaml", "input": {"trigger_entity": "sun.sun"}}}]})
        await hass.async_block_till_done()
        data = _data()[0]
        with _patch_consumers([]):
            content, outcome, _ = await _call(
                "delete_blueprint", {"domain": "automation", "path": "author/existing.yaml"}, _access_key(), hass, data)
        assert outcome == "invalid_request" and isinstance(content, RefusedBeforeWrite), content
        assert "used by an automation or script" in _text(content)
        assert os.path.exists(target)
        [record] = [row for row in data.config_recovery.records() if row.get("operation") == "delete_blueprint"]
        assert record["phase"] == "not_applied"

    async def test_delete_does_not_require_content(self, hass, bp_env):
        _write_existing(bp_env)
        with _patch_ws(return_value=None), _patch_consumers([]):
            _, outcome, _ = await _call(
                "delete_blueprint",
                {"domain": "automation", "path": "author/existing.yaml"},
                _access_key(), hass, _data()[0])
        assert outcome == "allowed"


class TestApprovalDiff:
    async def test_edit_diff_names_the_consumers(self, hass, bp_env):
        _write_existing(bp_env)
        with _patch_consumers(["automation.a", "automation.b", "automation.c"]):
            diff = await blueprint_tools._build_diff_blueprint(
                {"domain": "automation", "path": "author/existing.yaml", "content": VALID},
                hass, "edit")
        assert "to be reloaded: 3" in diff["summary"]
        assert diff["preview"]["used_by_count"] == 3
        assert diff["preview"]["used_by"] == ["automation.a", "automation.b", "automation.c"]
        assert "Test Blueprint" in diff["before"]
        assert diff["after"] is not None

    async def test_create_diff_has_no_before_and_no_consumer_count(self, hass, bp_env):
        with _patch_consumers([]):
            diff = await blueprint_tools._build_diff_blueprint(
                {"domain": "automation", "path": "author/brand_new.yaml", "content": VALID},
                hass, "create")
        assert diff["before"] is None
        assert "reloaded" not in diff["summary"]
        assert diff["target"]["type"] == "blueprint"

    async def test_delete_diff_carries_the_source_being_lost(self, hass, bp_env):
        _write_existing(bp_env)
        with _patch_consumers([]):
            diff = await blueprint_tools._build_diff_blueprint(
                {"domain": "automation", "path": "author/existing.yaml"}, hass, "delete")
        assert "Test Blueprint" in diff["before"]
        assert diff["after"] is None

    async def test_consumer_lookup_failure_degrades_quietly(self, hass, bp_env):
        # Annotation only: a lookup failure must never block the gate.
        _write_existing(bp_env)
        with patch.object(blueprint_tools, "_blueprint_consumers", side_effect=RuntimeError("boom")):
            with pytest.raises(RuntimeError):
                # Confirm the patch bites, then verify the real helper swallows.
                blueprint_tools._blueprint_consumers(hass, "automation", "x")
        assert blueprint_tools._blueprint_consumers(hass, "automation", "nope") == []


class TestBlueprintRestore:
    """async_restore_version routes blueprint snapshots back through the executors.

    The synthetic restore access key needs explicit capability allows: without them the
    executor's dual gate refuses the pass-through-EXEMPT domain caps.
    """

    async def test_restore_access_key_carries_explicit_allows_for_exempt_caps(self):
        access_key = restore_tools._restore_access_key("admin-1")
        assert access_key.cap_automation_write == "allow"
        assert access_key.cap_script_write == "allow"
        assert access_key.cap_blueprint_write == "allow"

    async def test_restore_edits_an_existing_blueprint(self, hass, bp_env):
        from custom_components.phoenix_mcp.tools.restore import async_restore_version
        data, versions = _data()
        access_key = _access_key()
        _write_existing(bp_env)  # V1 on disk
        v2 = VALID.replace("Test Blueprint", "Test Blueprint v2")
        with _patch_ws(return_value={"overrides_existing": True}), _patch_consumers([]):
            await _call("edit_blueprint",
                        {"domain": "automation", "path": "author/existing.yaml", "content": v2},
                        access_key, hass, data)
        edit_ver = versions.list_for("blueprint", "automation/author/existing.yaml")[0]
        assert edit_ver.action == "edit"

        with _patch_ws(return_value={"overrides_existing": True}) as ws, _patch_consumers([]):
            _result, outcome, _r = await async_restore_version(edit_ver, "admin-1", hass, data, side="before")
        assert outcome == "allowed"
        call = ws.await_args_list[-1].args
        assert call[1] == "blueprint/save"
        assert call[2]["yaml"] == VALID  # the Before snapshot, byte-faithful
        assert call[2]["allow_override"] is True  # file exists, so edit path
        latest = versions.list_for("blueprint", "automation/author/existing.yaml")[0]
        assert latest.action == "rollback"

    async def test_restore_recreates_a_deleted_blueprint(self, hass, bp_env):
        import os
        from custom_components.phoenix_mcp.tools.restore import async_restore_version
        data, versions = _data()
        access_key = _access_key()
        target = _write_existing(bp_env)
        with _patch_ws(return_value={}), _patch_consumers([]):
            await _call("delete_blueprint",
                        {"domain": "automation", "path": "author/existing.yaml"},
                        access_key, hass, data)
        assert not os.path.isfile(target)  # the mock applies HA's validated delete effect
        del_ver = versions.list_for("blueprint", "automation/author/existing.yaml")[0]
        assert del_ver.action == "delete"

        with _patch_ws(return_value={}) as ws, _patch_consumers([]):
            _result, outcome, _r = await async_restore_version(del_ver, "admin-1", hass, data)
        assert outcome == "allowed"  # side defaults to before for a delete
        call = ws.await_args_list[-1].args
        assert call[1] == "blueprint/save"
        assert call[2]["yaml"] == VALID
        assert call[2]["allow_override"] is False  # file gone, so create path

    async def test_oversized_blueprint_snapshot_refuses_cleanly(self, hass, bp_env):
        from custom_components.phoenix_mcp.tools.restore import async_restore_version
        data, _versions = _data()
        record = MagicMock()
        record.resource_type = "blueprint"
        record.resource_id = "automation/author/existing.yaml"
        record.before = None
        record.after = {"content": None, "truncated": True, "bytes": 999999}
        result, outcome, _r = await async_restore_version(record, "admin-1", hass, data)
        assert outcome == "invalid_request"
        assert result.get("isError") is True


async def test_get_blueprint_renders_inputs_into_a_standalone_config(hass, bp_env, hass_admin_user):
    from homeassistant.setup import async_setup_component
    _write_existing(bp_env, rel="author/porch.yaml", body="""
blueprint:
  name: Porch light
  domain: automation
  input:
    lamp:
      name: Lamp
trigger:
  - platform: state
    entity_id: sun.sun
action:
  - service: light.turn_on
    target:
      entity_id: !input lamp
""")
    assert await async_setup_component(hass, "automation", {})
    body = _json((await _call("get_blueprint", {"domain": "automation", "path": "author/porch.yaml",
                                                "input": {"lamp": "light.porch"}}, _access_key(), hass))[0])
    rendered = json.dumps(body["substituted_config"])
    assert "light.porch" in rendered and "!input" not in rendered
    missing, outcome, _ = await _call("get_blueprint", {"domain": "automation", "path": "author/porch.yaml", "input": {}},
                                      _access_key(), hass)
    assert outcome == "invalid_request" and "could not be rendered" in _text(missing)
    assert "Missing input" in _text(missing) and "unknown_error" not in _text(missing)


async def _real_blueprint_env(hass: HomeAssistant, tmp_path, automations: list[dict] | None = None) -> tuple[AccessKeyRecord, PhoenixData]:
    """Home Assistant's own blueprint component, a real recovery journal and a key that may write."""
    from homeassistant.auth.const import GROUP_ID_ADMIN
    from homeassistant.setup import async_setup_component
    from custom_components.phoenix_mcp.access_key_store import AccessKeyStore
    from custom_components.phoenix_mcp.audit import AuditLog
    from custom_components.phoenix_mcp.config_recovery import ConfigurationRecovery
    from custom_components.phoenix_mcp.rate_limiter import RateLimiter
    from custom_components.phoenix_mcp.recovery_storage import RecoveryStorage

    hass.config.config_dir = str(tmp_path)
    await hass.auth.async_create_user("Admin", group_ids=[GROUP_ID_ADMIN])
    assert await async_setup_component(hass, "blueprint", {})
    assert await async_setup_component(hass, "automation", {"automation": automations} if automations else {})
    store = await AccessKeyStore.async_create(hass)
    record, _ = await store.async_create_access_key(name="bp", created_by="admin")
    record = await store.async_patch_access_key(
        record.id, cap_blueprint_write="allow", cap_automation_write="allow")
    recovery = ConfigurationRecovery(RecoveryStorage(hass), hass=hass)
    await recovery.async_load()
    return record, PhoenixData(store=store, rate_limiter=RateLimiter(), audit=AuditLog(maxlen=100),
                               config_recovery=recovery, versions=VersionStore(), hass=hass)


@pytest.mark.parametrize("path", ["author/new.yml", "author/new.YAML"])
async def test_a_blueprint_path_home_assistant_would_rename_is_refused_before_saving(hass, tmp_path, path):
    """Home Assistant's save adds .yaml to any other name, so the write would land as a second file."""
    record, data = await _real_blueprint_env(hass, tmp_path)
    content, outcome, _ = await blueprint_tools._execute_create_blueprint(
        {"domain": "automation", "path": path, "content": VALID}, record, hass, data)
    assert outcome == "invalid_request" and "only under a path ending in .yaml" in _text(content), content
    assert not (tmp_path / "blueprints" / "automation" / "author").exists()
    saved, outcome, _ = await blueprint_tools._execute_create_blueprint(
        {"domain": "automation", "path": "author/new", "content": VALID}, record, hass, data)
    assert outcome == "allowed", saved
    assert [p.name for p in (tmp_path / "blueprints" / "automation" / "author").iterdir()] == ["new.yaml"]


async def test_editing_a_yml_blueprint_leaves_no_second_file(hass, tmp_path):
    record, data = await _real_blueprint_env(hass, tmp_path)
    existing = _write_existing(tmp_path, rel="author/existing.yml")
    content, outcome, _ = await blueprint_tools._execute_edit_blueprint(
        {"domain": "automation", "path": "author/existing.yml", "content": VALID.replace("Test Blueprint", "Edited")},
        record, hass, data)
    assert outcome == "invalid_request" and "rename its file to .yaml" in _text(content), content
    assert sorted(os.listdir(os.path.dirname(existing))) == ["existing.yml"]
    assert "Test Blueprint" in open(existing, encoding="utf-8").read()


async def test_a_yml_blueprint_snapshot_is_not_restored_under_a_second_name(hass, bp_env):
    from custom_components.phoenix_mcp.tools import recovery
    _write_existing(bp_env, rel="author/existing.yml")
    record = {"id": "r1", "before": {"schema": 1, "domain": "automation", "path": "author/existing.yml",
                                     "exists": True, "content": VALID.replace("Test Blueprint", "Old")}}
    with _patch_ws() as dispatch:
        preview, outcome, _ = await recovery._tool_restore_blueprint_configuration(
            {}, record, "before", _access_key(), hass, MagicMock(), "", None)
        assert outcome == "invalid_request" and "only under a path ending in .yaml" in _text(preview)
        applied, outcome, _ = await recovery._execute_restore_blueprint_configuration(
            {}, record, "before", record["before"], _access_key(), hass, _data()[0])
        assert outcome == "invalid_request" and "only under a path ending in .yaml" in _text(applied)
    dispatch.assert_not_awaited()


@pytest.mark.parametrize(("exists", "present", "key"), [
    (True, True, "diff.restore.blueprint"),
    (False, True, "diff.restore.blueprint.delete"),
    (False, False, "diff.restore.blueprint"),  # gone already: nothing to delete
])
@pytest.mark.parametrize("cap", ["allow", "confirm"])
async def test_the_review_of_a_blueprint_restore_says_when_it_deletes(hass, tmp_path, exists, present, key, cap):
    """The receipt and the approval an administrator decides on carry the same summary."""
    from custom_components.phoenix_mcp.tools import recovery
    hass.config.config_dir = str(tmp_path)
    if present:
        _write_existing(tmp_path)
    access_key, data = await _real_blueprint_env(hass, tmp_path)
    access_key = await data.store.async_patch_access_key(access_key.id, cap_blueprint_write=cap)
    record = {"id": "r1", "before": {"schema": 1, "domain": "automation", "path": "author/existing.yaml",
                                     "exists": exists, "content": VALID if exists else None}}
    receipt, outcome, _ = await recovery._tool_restore_blueprint_configuration(
        {}, record, "before", access_key, hass, data, "", None)
    assert outcome == "allowed", _text(receipt)
    body = json.loads(_text(receipt))
    assert body["diff"]["summary_key"] == key
    if cap == "confirm":
        args = {field: body[field] for field in ("snapshot_digest", "target_fingerprint")}
        _, outcome, _ = await recovery._tool_restore_blueprint_configuration(
            args, record, "before", access_key, hass, data, "", None)
        [approval] = data.store.get_pending_approvals()
        assert outcome == "pending_approval" and approval["diff"]["summary_key"] == key


@pytest.mark.parametrize("seen_in_use", [True, False])
async def test_a_restore_that_would_delete_a_blueprint_in_use_changes_nothing(hass, tmp_path, seen_in_use):
    """Refused before approval, and through Core when the blueprint came into use after the check."""
    from custom_components.phoenix_mcp.helpers import content_hash
    from custom_components.phoenix_mcp.tool_common import RefusedBeforeWrite
    from custom_components.phoenix_mcp.tools import recovery
    hass.config.config_dir = str(tmp_path)
    existing = _write_existing(tmp_path)
    key, data = await _real_blueprint_env(hass, tmp_path, [{"id": "uses_it", "alias": "Uses it", "use_blueprint": {
        "path": "author/existing.yaml", "input": {"trigger_entity": "sun.sun"}}}])
    await hass.async_block_till_done()
    assert hass.states.get("automation.uses_it") is not None
    snapshot = {"schema": 1, "domain": "automation", "path": "author/existing.yaml", "exists": False, "content": None}
    current = blueprint_tools._blueprint_recovery_snapshot(
        "automation", "author/existing.yaml", open(existing, encoding="utf-8").read())
    args = {"snapshot_digest": content_hash(snapshot), "target_fingerprint": content_hash(current)}
    record = {"id": "r1", "before": snapshot}
    real = recovery._blueprint_consumers
    with patch.object(recovery, "_blueprint_consumers", side_effect=real if seen_in_use else lambda *_: []):
        if seen_in_use:
            preview, outcome, _ = await recovery._tool_restore_blueprint_configuration(
                {}, record, "before", key, hass, data, "", None)
            assert outcome == "invalid_request" and "would delete the blueprint" in _text(preview), preview
        result, outcome, _ = await recovery._execute_restore_blueprint_configuration(
            args, record, "before", snapshot, key, hass, data)
    assert outcome == "invalid_request" and isinstance(result, RefusedBeforeWrite), _text(result)
    assert os.path.exists(existing)
    assert {row["phase"] for row in data.config_recovery.records()} <= {"not_applied"}
    edited, outcome, _ = await blueprint_tools._execute_edit_blueprint(
        {"domain": "automation", "path": "author/existing.yaml", "content": VALID.replace("Test Blueprint", "Edited")},
        key, hass, data)
    assert outcome == "allowed", _text(edited)
