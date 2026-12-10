"""Isolated template rendering: worker lifecycle, resource limits, scoped snapshots, diagnostics."""

from __future__ import annotations

import asyncio
import json
import sys
from contextlib import contextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.util import dt as dt_util
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp import template_render
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.template_limits import TEMPLATE_WORKER_CONCURRENCY
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.access_key_store import AccessKeyRecord


@contextmanager
def _worker_in_process(template_worker):
    """Run the template worker in this process: OS limits left alone, Core's default time zone put back."""
    zone = dt_util.get_default_time_zone()
    try:
        with patch.object(template_worker.resource, 'setrlimit'):
            yield
    finally:
        dt_util.set_default_time_zone(zone)


# These tests drive the real subprocess seam, not the shared in-process worker.
REAL_TEMPLATE_WORKER = True


@pytest.fixture(autouse=True)
def _scripted_processes_answer_whole(monkeypatch):
    """A MagicMock process scripts its whole answer as communicate(); a real one uses the bounded exchange."""
    real = template_render._exchange

    async def exchange(process, encoded):
        return await (process.communicate(encoded) if isinstance(process, MagicMock) else real(process, encoded))

    monkeypatch.setattr(template_render, "_exchange", exchange)


def _env():
    access_key = AccessKeyRecord(id='template', name='template', access_key_hash='hash', created_at=utcnow(), created_by='admin', pass_through=True)
    return access_key, PhoenixData(store=MagicMock(), rate_limiter=RateLimiter(), audit=AuditLog())


@pytest.mark.parametrize('cancel', [False, True])
async def test_worker_is_killed_and_reaped_on_timeout_or_cancel(hass, cancel):
    access_key, data = _env()
    started = asyncio.Event()
    process = MagicMock(returncode=None)
    async def communicate(payload):
        started.set()
        await asyncio.Future()
    process.communicate = communicate
    process.wait = AsyncMock()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)), patch.object(template_render, 'TEMPLATE_WORKER_TIMEOUT_SECONDS', 0.01):
        task = asyncio.create_task(template_render.async_render_template_for_access_key('ok', access_key, hass, data))
        await started.wait()
        if cancel:
            task.cancel()
        with pytest.raises(asyncio.CancelledError if cancel else template_render.TemplateRenderError):
            await task
    process.kill.assert_called_once()
    process.wait.assert_awaited_once()
    assert data.template_slots._value == TEMPLATE_WORKER_CONCURRENCY


async def test_worker_receives_scrubbed_snapshot_only(hass):
    access_key, data = _env()
    hass.states.async_set('sensor.visible', '42', {'access_token': 'never-copy', 'unit_of_measurement': 'C'})
    process = MagicMock(returncode=0)
    process.communicate = AsyncMock(return_value=(b'42', b''))
    process.wait = AsyncMock()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)):
        assert await template_render.async_render_template_for_access_key("{{ states('sensor.visible') }}", access_key, hass, data) == '42'
    payload = json.loads(process.communicate.call_args.args[0])
    assert set(payload) == {'template', 'states', 'time_zone'}
    assert 'never-copy' not in json.dumps(payload)
    assert payload['states'][0]['state'] == '42'
    process.kill.assert_not_called()


async def test_saturated_worker_limit_refuses_before_spawn(hass):
    access_key, data = _env()
    for _ in range(TEMPLATE_WORKER_CONCURRENCY):
        await data.template_slots.acquire()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock()) as spawn:
        with pytest.raises(ValueError, match='capacity'):
            await template_render.async_render_template_for_access_key('ok', access_key, hass, data)
    spawn.assert_not_called()


@pytest.mark.skipif(sys.platform != 'linux', reason='HA production OS resource limits require Linux')
@pytest.mark.parametrize('template,expected', [
    ("{{ 1 + 1 }}", '2'),
    ("{{ 'x' * 1000000000 }}", None),
    ('{% for a in range(10000) %}{% for b in range(10000) %}{% set n = 1 %}{% endfor %}{% endfor %}ok', None),
])
async def test_real_worker_budgets_leave_event_loop_responsive(hass, template, expected, monkeypatch):
    monkeypatch.setenv("PYTHONMALLOC", "mimalloc")
    access_key, data = _env()
    task = asyncio.create_task(template_render.async_render_template_for_access_key(template, access_key, hass, data))
    heartbeats = 0
    while not task.done():
        await asyncio.sleep(0.01)
        heartbeats += 1
    assert heartbeats > 0
    if expected is None:
        with pytest.raises((ValueError, TimeoutError)):
            await task
    else:
        assert await task == expected


async def test_worker_inherits_runtime_dependency_paths(hass, monkeypatch):
    access_key, data = _env()
    monkeypatch.setenv('PYTHONMALLOC', 'mimalloc')
    monkeypatch.setenv('SUPERVISOR_TOKEN', 'never-inherited')
    monkeypatch.setenv('LC_ALL', 'C.UTF-8')
    monkeypatch.setattr(sys, 'path', [*sys.path, '/runtime/integration-dependencies'])
    process = MagicMock(returncode=0)
    process.communicate = AsyncMock(return_value=(b'42', b''))
    process.wait = AsyncMock()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)) as spawn:
        assert await template_render.async_render_template_for_access_key('{{ 6 * 7 }}', access_key, hass, data) == '42'
    assert '/runtime/integration-dependencies' in spawn.call_args.kwargs['env']['PYTHONPATH']
    assert spawn.call_args.kwargs['env']['PYTHONMALLOC'] == 'pymalloc'
    assert 'SUPERVISOR_TOKEN' not in spawn.call_args.kwargs['env']
    assert spawn.call_args.kwargs['env']['LC_ALL'] == 'C.UTF-8'
    assert template_render.os.environ['PYTHONMALLOC'] == 'mimalloc'


async def test_worker_startup_failure_has_safe_diagnostic(hass, caplog):
    access_key, data = _env()
    process = MagicMock(returncode=70)
    process.communicate = AsyncMock(return_value=(b'', b'ModuleNotFoundError module=example_dependency\n'))
    process.wait = AsyncMock()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)):
        with pytest.raises(template_render.TemplateRenderError, match='could not start'):
            await template_render.async_render_template_for_access_key('private-template-value', access_key, hass, data)
    assert 'module=example_dependency' in caplog.text
    assert 'private-template-value' not in caplog.text
    process.wait.assert_awaited_once()


def test_snapshot_preserves_all_template_metadata_without_user_identity(monkeypatch):
    from datetime import datetime, timezone
    from io import BytesIO, StringIO
    from types import SimpleNamespace
    from homeassistant.core import Context, State
    from custom_components.phoenix_mcp import template_worker
    from custom_components.phoenix_mcp.template_sandbox import ScrubbedState, render_template_snapshot

    original = ScrubbedState(State(
        entity_id='sensor.metadata', state='42',
        attributes={'unit_of_measurement': 'C', 'access_token': 'never-copy'},
        last_changed=datetime(2026, 1, 2, 1, tzinfo=timezone.utc),
        last_updated=datetime(2026, 1, 2, 2, tzinfo=timezone.utc),
        last_reported=datetime(2026, 1, 2, 3, tzinfo=timezone.utc),
        context=Context(id='context-id', parent_id='parent-id', user_id='never-copy'),
    ))
    encoded = json.dumps(original.as_dict())
    restored = ScrubbedState.from_dict(json.loads(encoded))
    assert 'never-copy' not in encoded
    assert restored.last_changed == original.last_changed
    assert restored.last_updated == original.last_updated
    assert restored.last_reported == original.last_reported
    assert restored.context == original.context
    assert restored.context.user_id is None
    template = (
        '{{ states.sensor.metadata.last_changed.isoformat() }}|'
        '{{ states.sensor.metadata.last_updated.isoformat() }}|'
        '{{ states.sensor.metadata.last_reported.isoformat() }}|'
        '{{ states.sensor.metadata.context.id }}|'
        '{{ states.sensor.metadata.context.parent_id }}|'
        '{{ states.sensor.metadata.context.user_id }}'
    )
    expected = render_template_snapshot(template, {original.entity_id: original})
    assert render_template_snapshot(template, {original.entity_id: restored}) == expected
    payload = json.dumps({'template': template, 'states': [original.as_dict()], 'time_zone': 'UTC'}).encode()
    output = StringIO()
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=BytesIO(payload)))
    monkeypatch.setattr(sys, 'stdout', output)
    # Exercise the actual worker's decode/reconstruction/render path in-process;
    # OS resource enforcement is covered separately by the Linux-only tests.
    with _worker_in_process(template_worker):
        template_worker.main()
    assert output.getvalue() == expected


@pytest.mark.parametrize('returncode,payload,expected', [
    (65, b'{"kind":"division","line":2}', 'Line 2: {{ 1 / 0 }}'),
    (65, b'{"kind":"syntax","message":"unexpected end","line":2}', 'syntax error: unexpected end'),
    (65, b'not-json-secret', 'Template worker failed'),
    (-9, b'secret', 'exited unexpectedly'),
    (1, b'secret', 'exited unexpectedly'),
    (-24, b'', 'CPU budget'),
])
async def test_parent_classifies_worker_failures(hass, returncode, payload, expected):
    import signal
    if returncode == -24:
        returncode = -signal.SIGXCPU
    access_key, data = _env()
    process = MagicMock(returncode=returncode)
    process.communicate = AsyncMock(return_value=(payload, b'private-stderr'))
    process.wait = AsyncMock()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)):
        with pytest.raises(template_render.TemplateRenderError) as failure:
            await template_render.async_render_template_for_access_key('first\n{{ 1 / 0 }}', access_key, hass, data)
    assert expected in str(failure.value)
    assert 'secret' not in str(failure.value)
    assert 'private-stderr' not in str(failure.value)
    process.wait.assert_awaited_once()


async def test_spawn_failure_is_safe_and_releases_capacity(hass):
    access_key, data = _env()
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(side_effect=OSError('private-path'))):
        with pytest.raises(template_render.TemplateRenderError, match='could not start') as failure:
            await template_render.async_render_template_for_access_key('ok', access_key, hass, data)
    assert 'private-path' not in str(failure.value)
    assert data.template_slots._value == TEMPLATE_WORKER_CONCURRENCY


@pytest.mark.parametrize('change', ['policy', 'revoke', 'kill', 'unload'])
async def test_diagnostics_recheck_real_authority_after_worker_wait(hass, change):
    from custom_components.phoenix_mcp.const import DOMAIN
    from custom_components.phoenix_mcp.request_authority import (
        AuthorityChangedError, RequestAuthority, policy_version, request_authority,
    )
    access_key, data = _env()
    data.ready = True
    hass.data[DOMAIN] = data
    data.store.get_access_key_by_hash.return_value = access_key
    data.store.get_settings.return_value.kill_switch = False
    process = MagicMock(returncode=65)
    async def communicate(payload):
        if change == 'policy':
            access_key.settings_version += 1
        elif change == 'revoke':
            data.store.get_access_key_by_hash.return_value = None
        elif change == 'kill':
            data.store.get_settings.return_value.kill_switch = True
        else:
            data.shutting_down = True
        return b'{"kind":"syntax","message":"never-disclose","line":1}', b''
    process.communicate = communicate
    process.wait = AsyncMock()
    authority_reset = request_authority.set(RequestAuthority(hass, data, access_key.id, access_key.access_key_hash))
    policy_reset = policy_version.set(access_key.settings_version)
    try:
        with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)):
            from custom_components.phoenix_mcp.tools.system import _tool_render_template
            with pytest.raises(AuthorityChangedError):
                await _tool_render_template({'template': 'private-input'}, access_key, hass, data)
    finally:
        request_authority.reset(authority_reset)
        policy_version.reset(policy_reset)
    process.wait.assert_awaited_once()


@pytest.mark.parametrize('template,kind,line', [
    ('first\n{{ 1 + }}', 'syntax', 2),
    ('\n{{ 1 / 0 }}', 'division', 2),
    ('{{ missing.foo }}', 'undefined', 1),
    ('{{ "x" * 300000 }}', 'output', None),
])
def test_worker_serializes_real_failures_without_tracebacks(monkeypatch, caplog, template, kind, line):
    import logging
    from io import BytesIO, StringIO
    from types import SimpleNamespace
    from custom_components.phoenix_mcp import template_worker
    payload = json.dumps({'template': template, 'states': [], 'time_zone': 'UTC'}).encode()
    output = StringIO()
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(sys, 'stdin', SimpleNamespace(buffer=BytesIO(payload)))
    monkeypatch.setattr(sys, 'stdout', output)
    previous_logging_disable = logging.root.manager.disable
    with _worker_in_process(template_worker):
        with pytest.raises(SystemExit) as exit_info:
            template_worker.main()
    assert exit_info.value.code == 65
    detail = json.loads(output.getvalue())
    assert detail['kind'] == kind
    assert detail['line'] == line
    assert 'Traceback' not in output.getvalue()
    assert not caplog.records
    assert logging.root.manager.disable == previous_logging_disable


async def test_error_response_uses_only_scoped_snapshot(hass, monkeypatch):
    from io import BytesIO, StringIO
    from types import SimpleNamespace
    from custom_components.phoenix_mcp import template_worker
    from custom_components.phoenix_mcp.tools.system import _tool_render_template
    from custom_components.phoenix_mcp.access_key_store import PermissionNode, PermissionTree

    access_key, data = _env()
    access_key.pass_through = False
    access_key.cap_template_render = 'allow'
    access_key.permissions = PermissionTree(entities={'sensor.allowed': PermissionNode(state='YELLOW')})
    hass.states.async_set('sensor.allowed', 'private-visible-value', {'access_token': 'private-credential'})
    hass.states.async_set('sensor.hidden', 'private-hidden-value')
    snapshots = []
    async def spawn(*args, **kwargs):
        process = MagicMock(returncode=None)
        process.wait = AsyncMock()
        async def communicate(payload):
            snapshots.append(json.loads(payload))
            output = StringIO()
            with monkeypatch.context() as worker_patch:
                worker_patch.setattr(sys, 'path', list(sys.path))
                worker_patch.setattr(sys, 'stdin', SimpleNamespace(buffer=BytesIO(payload)))
                worker_patch.setattr(sys, 'stdout', output)
                with _worker_in_process(template_worker):
                    try:
                        template_worker.main()
                    except SystemExit as exc:
                        process.returncode = exc.code
                    else:
                        process.returncode = 0
            return output.getvalue().encode(), b''
        process.communicate = communicate
        return process
    with patch.object(template_render.asyncio, 'create_subprocess_exec', spawn):
        arguments = {'template': "{{ states('sensor.hidden') | int }}"}
        hidden, outcome, _ = await _tool_render_template(arguments, access_key, hass, data)
        hass.states.async_remove('sensor.hidden')
        missing, _, _ = await _tool_render_template(arguments, access_key, hass, data)
        visible, _, _ = await _tool_render_template({'template': "{{ states('sensor.allowed') | int }}"}, access_key, hass, data)
    assert hidden == missing
    assert outcome == 'invalid_request' and hidden['isError']
    assert 'Line 1:' in hidden['content'][0]['text']
    assert 'private-' not in json.dumps([hidden, visible])
    assert 'private-hidden-value' not in json.dumps(snapshots)
    assert 'private-credential' not in json.dumps(snapshots)
    assert snapshots[0]['states'][0]['state'] == 'private-visible-value'


async def test_capability_denial_precedes_diagnostics(hass):
    from custom_components.phoenix_mcp.tools.system import _tool_render_template
    access_key, data = _env()
    access_key.pass_through = False
    access_key.cap_template_render = 'deny'
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock()) as spawn:
        result, outcome, _ = await _tool_render_template({'template': '{{ invalid + }}'}, access_key, hass, data)
    assert outcome == 'denied'
    assert result['isError'] and result['content'][0]['text'] == 'Forbidden.'
    spawn.assert_not_called()


async def test_authority_change_during_reaping_suppresses_diagnostics(hass):
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError
    access_key, data = _env()
    process = MagicMock(returncode=65)
    process.communicate = AsyncMock(return_value=(b'{"kind":"division","line":1}', b''))
    authority_changed = False
    async def wait():
        nonlocal authority_changed
        authority_changed = True
    def check():
        if authority_changed:
            raise AuthorityChangedError('Permissions changed.')
    process.wait = wait
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)), patch.object(template_render, 'check_request_authority', check):
        with pytest.raises(AuthorityChangedError):
            await template_render.async_render_template_for_access_key('{{ 1 / 0 }}', access_key, hass, data)


@pytest.mark.skipif(sys.platform != 'linux', reason='HA production OS resource limits require Linux')
async def test_real_worker_returns_template_location(hass):
    access_key, data = _env()
    with pytest.raises(template_render.TemplateRenderError, match='Line 2:'):
        await template_render.async_render_template_for_access_key('\n{{ 1 / 0 }}', access_key, hass, data)


def test_coverage_records_disposable_worker_without_importing_it_in_parent(tmp_path):
    """Coverage measurement records the disposable worker child and its fail-closed OS startup."""
    import os
    from pathlib import Path
    import subprocess

    # The newest upstream test stack does not install coverage.py; the coverage
    # run in tests.yml does, so this check still runs where coverage is measured.
    CoverageData = pytest.importorskip('coverage').CoverageData

    root = Path(__file__).resolve().parents[1]
    worker = root / 'custom_components/phoenix_mcp/template_worker.py'
    config = tmp_path / 'coverage.toml'
    config.write_text(
        '[tool.coverage.run]\npatch = ["subprocess"]\n'
        f'data_file = "{tmp_path / ".coverage"}"\n'
        f'source = ["{worker.parent}"]\n'
    )
    probe = tmp_path / 'parent.py'
    probe.write_text(
        'import json, subprocess, sys\n'
        'result = subprocess.run([sys.executable, sys.argv[1]], '
        'input=json.dumps({"template": "{{ 6 * 7 }}", "states": [], '
        '"time_zone": "UTC"}), capture_output=True, text=True, timeout=15)\n'
        'print(json.dumps({"code": result.returncode, "output": result.stdout, '
        '"diagnostic": result.stderr}))\n'
    )
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(('COVERAGE_', 'COV_CORE_'))}
    env.update(PYTHONPATH=os.pathsep.join(sys.path), PYTHONMALLOC='pymalloc')
    result = subprocess.run(
        [sys.executable, '-m', 'coverage', 'run', f'--rcfile={config}',
         str(probe), str(worker)],
        env=env, capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    reply = json.loads(result.stdout)
    if sys.platform == 'linux':
        assert reply == {'code': 0, 'output': '42', 'diagnostic': ''}
    else:
        assert reply['code'] in (0, 70), reply
        if reply['code'] == 70:
            assert reply['output'] == ''
            assert reply['diagnostic'].startswith(('resource_limits:', 'imports:'))
    measured = set()
    for path in tmp_path.glob('.coverage.*'):
        data = CoverageData(basename=str(path))
        data.read()
        measured.update(data.lines(str(worker)) or [])
    source_lines = worker.read_text(encoding='utf-8').splitlines()

    def _line_of(statement: str) -> int:
        # Located by content so a docstring or comment edit cannot shift the target.
        matches = [n for n, line in enumerate(source_lines, start=1) if line.strip() == statement]
        assert len(matches) == 1, statement
        return matches[0]

    # These lines run only in the disposable child, never in the parent probe.
    child_only = {
        _line_of('phase = "resource_limits"'),
        _line_of('limits = runpy.run_path(str(Path(__file__).with_name("template_limits.py")))'),
        _line_of('resource.setrlimit(resource.RLIMIT_CPU, (startup_seconds, startup_seconds))'),
        _line_of('main()'),
    }
    assert child_only <= measured


async def test_a_key_revoked_before_the_spawn_starts_no_worker(hass):
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError
    access_key, data = _env()

    def revoked():
        raise AuthorityChangedError('Permissions changed.')

    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock()) as spawn, \
            patch.object(template_render, 'check_request_authority', revoked):
        with pytest.raises(AuthorityChangedError):
            await template_render.async_render_template_for_access_key('{{ 1 }}', access_key, hass, data)
    spawn.assert_not_called()
    assert data.template_slots._value == TEMPLATE_WORKER_CONCURRENCY


async def test_a_key_revoked_during_the_render_gets_no_output(hass):
    from custom_components.phoenix_mcp.request_authority import AuthorityChangedError
    access_key, data = _env()
    process = MagicMock(returncode=0)
    process.communicate = AsyncMock(return_value=(b'secret-output', b''))
    process.wait = AsyncMock()
    calls = 0

    def check():
        nonlocal calls
        calls += 1
        if calls == 2:
            raise AuthorityChangedError('Permissions changed.')

    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock(return_value=process)), \
            patch.object(template_render, 'check_request_authority', check):
        with pytest.raises(AuthorityChangedError):
            await template_render.async_render_template_for_access_key('{{ 1 }}', access_key, hass, data)
    process.wait.assert_awaited_once()
    # Before the spawn, after the exchange, and again after the worker is reaped.
    assert calls == 3


async def test_a_snapshot_over_the_input_cap_starts_no_worker(hass):
    access_key, data = _env()
    for n in range(20):
        hass.states.async_set(f'sensor.bulk_{n}', 'x' * 200)
    with patch.object(template_render.asyncio, 'create_subprocess_exec', AsyncMock()) as spawn, \
            patch.object(template_render, 'TEMPLATE_WORKER_INPUT_BYTES', 2048):
        with pytest.raises(template_render.TemplateRenderError, match='too large'):
            await template_render.async_render_template_for_access_key('ok', access_key, hass, data)
    spawn.assert_not_called()


async def test_renders_gathered_by_a_batch_share_one_real_worker_process(hass):
    access_key, data = _env()
    hass.states.async_set("sensor.visible", "42")
    spawned = []
    real_spawn = asyncio.create_subprocess_exec

    async def counting(*args, **kwargs):
        spawned.append(args)
        return await real_spawn(*args, **kwargs)

    batch = template_render.TemplateBatch(3)

    async def render(template: str):
        template_render.template_batch.set(batch)
        try:
            return await template_render.async_render_template_for_access_key(template, access_key, hass, data)
        except template_render.TemplateRenderError as exc:
            return exc

    with patch.object(template_render.asyncio, "create_subprocess_exec", counting):
        outcomes = await asyncio.gather(render("{{ states('sensor.visible') }}"), render("{{ 1 + }}"), render("{{ 'x' * 3 }}"))
    assert len(spawned) == 1
    assert outcomes[0] == "42" and outcomes[2] == "xxx"
    assert isinstance(outcomes[1], template_render.TemplateRenderError)


async def test_a_cancelled_batch_returns_only_after_its_worker_is_reaped(hass):
    """When every caller of a batch run is cancelled, the worker is killed, reaped and its slot freed first."""
    access_key, data = _env()
    started = asyncio.Event()
    process = MagicMock(returncode=None)

    async def communicate(payload):
        started.set()
        await asyncio.Future()

    async def wait():
        await asyncio.sleep(0.05)
        process.returncode = -9

    process.communicate = communicate
    process.wait = AsyncMock(side_effect=wait)
    batch = template_render.TemplateBatch(2)

    async def render(template: str):
        template_render.template_batch.set(batch)
        return await template_render.async_render_template_for_access_key(template, access_key, hass, data)

    with patch.object(template_render.asyncio, "create_subprocess_exec", AsyncMock(return_value=process)):
        tasks = [asyncio.create_task(render("{{ 1 }}")), asyncio.create_task(render("{{ 2 }}"))]
        await started.wait()
        for task in tasks:
            task.cancel()
        for task in tasks:
            with pytest.raises(asyncio.CancelledError):
                await task
    process.kill.assert_called_once()
    process.wait.assert_awaited_once()
    assert data.template_slots._value == TEMPLATE_WORKER_CONCURRENCY


async def test_renders_cancelled_before_their_batch_runs_leave_no_timer(hass):
    access_key, data = _env()
    batch = template_render.TemplateBatch(3)

    async def render(template: str):
        template_render.template_batch.set(batch)
        return await template_render.async_render_template_for_access_key(template, access_key, hass, data)

    with patch.object(template_render.asyncio, "create_subprocess_exec", AsyncMock()) as spawn:
        tasks = [asyncio.create_task(render("{{ 1 }}")), asyncio.create_task(render("{{ 2 }}"))]
        await asyncio.sleep(0)
        assert batch._timer is not None
        for task in tasks:
            task.cancel()
        for task in tasks:
            with pytest.raises(asyncio.CancelledError):
                await task
    assert batch._timer is None and not batch._waiting
    spawn.assert_not_called()


async def test_one_worker_run_returns_only_so_much_text(hass):
    """Each template stays under its own cap; their sum is what Home Assistant would have to hold."""
    _, data = _env()
    payload = {"mode": "evaluate", "renders": [{"template": "{{ 'x' * 100000 }}", "state": None}] * 64,
               "variables": {}, "time_zone": "UTC", "states": []}
    with pytest.raises(template_render.TemplateRenderError, match="too much text together"):
        await template_render._run_worker(payload, hass, data)
    payload["renders"] = payload["renders"][:8]
    code, stdout = await template_render._run_worker(payload, hass, data)
    assert code == 0 and [len(row["output"]) for row in json.loads(stdout)["results"]] == [100000] * 8
    assert data.template_slots._value == TEMPLATE_WORKER_CONCURRENCY
