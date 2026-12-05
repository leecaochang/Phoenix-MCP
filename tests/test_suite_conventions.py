"""Guards on how the suite and the source are written, read off the AST.

Shared test code lives in conftest.py or a helper module, because a test module that
imports another one loads every fixture and side effect of it. A parameter named `hass`
is annotated and does not name Any, because mypy checks Home Assistant API use only
through that annotation; `object` and a parameter under another name are not detected.
A test runs on real Home Assistant Core where it can, so a new unbound stand-in for
`hass`, a new call to a helper that builds one, or a new patch of a listed Core function
fails; the files that still hold some may only lower their count. Core's `HomeAssistant` and `Config` take any attribute, so a
test that writes one onto `hass` or `hass.config` must name an attribute they have.
"""

import ast
import pathlib
import re
import tomllib

import yaml
from homeassistant.core import HomeAssistant

TESTS = pathlib.Path(__file__).resolve().parent
# Helper modules whose fake `hass` builders count where a test calls them.
_SHARED_HELPERS = ("runtime_fixtures.py", "conftest.py")
PACKAGE = TESTS.parent / "custom_components" / "phoenix_mcp"

_MOCK_CALLS = {"MagicMock", "Mock", "AsyncMock", "NonCallableMagicMock", "NonCallableMock", "SimpleNamespace"}
# Core functions a test reaches for real: register a service, read the real
# notification or use recorder_mock instead of patching them.
_CORE_PATCHES = (
    "ServiceRegistry.async_call",
    "persistent_notification.async_create",
    "persistent_notification.async_dismiss",
    "recorder.get_instance",
)
# Unbound Core mocks still in a file. Lower a count when a test moves to real Core;
# never raise one or add a file.
_CORE_MOCK_ALLOWANCE = {
    "runtime_fixtures.py": 9,
    "test_admin_preset_endpoints.py": 15,
    "test_admin_validation_bounds.py": 11,
    "test_admin_version_endpoints.py": 19,
    "test_admin_view.py": 144,
    "test_agentcli.py": 5,
    "test_ai_task.py": 1,
    "test_approval_fault_injection.py": 1,
    "test_assist_exposure_control.py": 1,
    "test_assist_exposure_reads.py": 2,
    "test_config_reconciliation.py": 4,
    "test_debug_capture_all.py": 1,
    "test_edition.py": 1,
    "test_health_host.py": 1,
    "test_health_scan.py": 1,
    "test_health_security.py": 4,
    "test_health_unused.py": 2,
    "test_history_newest_first.py": 1,
    "test_init.py": 3,
    "test_log_diagnostics.py": 6,
    "test_logbook_diagnostics.py": 2,
    "test_malformed_selectors_never_widen.py": 1,
    "test_mcp_analysis_tools.py": 2,
    "test_mcp_diagnostics_tools.py": 2,
    "test_mcp_protocol.py": 1,
    "test_mcp_sse.py": 1,
    "test_mcp_tool_catalog.py": 4,
    "test_mesa_approvals.py": 4,
    "test_mesa_read_only_boundary.py": 1,
    "test_native_mesa_gate.py": 19,
    "test_native_relative_volume.py": 14,
    "test_native_selectors.py": 4,
    "test_native_vacuum.py": 6,
    "test_panel_catalog.py": 3,
    "test_runtime_lifecycle_real.py": 1,
    "test_safe_config.py": 5,
    "test_security_boundaries.py": 2,
    "test_sensor.py": 7,
    "test_skill_view.py": 1,
    "test_target_selector_bypass.py": 11,
    "test_truncation_contract.py": 2,
}


def _test_module_imports(tree: ast.Module) -> list[str]:
    """Names of test modules this tree imports, at any depth."""
    found = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            parts = node.module.split(".")
            if parts[0] == "tests" and len(parts) > 1 and parts[1].startswith("test_"):
                found.append(node.module)
            if parts == ["tests"]:
                found.extend(alias.name for alias in node.names if alias.name.startswith("test_"))
        elif isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names if alias.name.startswith("tests.test_"))
    return found


def _untyped_hass(tree: ast.Module) -> list[int]:
    """Lines of `hass` parameters that are unannotated or whose annotation names Any."""
    lines = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for arg in (*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs):
            if arg.arg != "hass":
                continue
            annotation = arg.annotation
            if annotation is None or "Any" in re.findall(r"\w+", ast.unparse(annotation)):
                lines.append(arg.lineno)
    return lines


def _call_name(node: ast.Call) -> str:
    func = node.func
    return func.id if isinstance(func, ast.Name) else func.attr if isinstance(func, ast.Attribute) else ""


def _dotted(node: ast.AST) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


def _unbound_mock(node: ast.AST | None) -> bool:
    """A mock or namespace that no installed class constrains."""
    return (isinstance(node, ast.Call) and _call_name(node) in _MOCK_CALLS and not node.args
            and not {kw.arg for kw in node.keywords} & {"spec", "spec_set"})


def _patch_target(node: ast.Call) -> str | None:
    """The dotted target of patch(), patch.object() or monkeypatch.setattr()."""
    if _call_name(node) not in ("patch", "object", "setattr") or not node.args:
        return None
    first = node.args[0]
    if isinstance(first, ast.Constant) and isinstance(first.value, str):
        return first.value
    if len(node.args) > 1 and isinstance(node.args[1], ast.Constant):
        return f"{_dotted(first)}.{node.args[1].value}"
    return None


def _hass_factories(tree: ast.Module) -> set[str]:
    """Functions that return an unbound stand-in for `hass`, alone or in a tuple."""
    found = set()
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        fakes = {_dotted(t) for n in ast.walk(fn) if isinstance(n, ast.Assign) and _unbound_mock(n.value)
                 for t in n.targets if _dotted(t).endswith("hass")}
        for ret in (r.value for r in ast.walk(fn) if isinstance(r, ast.Return) and r.value is not None):
            returned = ret.elts if isinstance(ret, ast.Tuple) else [ret]
            if (("hass" in fn.name and _unbound_mock(ret))
                    or any(isinstance(e, ast.Name) and e.id in fakes for e in returned)):
                found.add(fn.name)
    return found


def _shared_hass_factories() -> set[str]:
    return set().union(*(_hass_factories(ast.parse((TESTS / name).read_text(encoding="utf-8")))
                         for name in _SHARED_HELPERS))


def _core_mocks(tree: ast.Module, shared: frozenset[str] = frozenset()) -> list[int]:
    """Lines that stand in for `hass` with an unbound mock, call a helper that builds one
    (defined here or one of `shared`, imported from a helper module), or patch a listed
    Core function."""
    factories = _hass_factories(tree) | {
        alias.asname or alias.name for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
        for alias in node.names if alias.name in shared
    }
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _call_name(node) in factories:
            lines.append(node.lineno)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and "hass" in node.name:
            lines += [r.lineno for r in ast.walk(node) if isinstance(r, ast.Return) and _unbound_mock(r.value)]
        elif isinstance(node, ast.Assign) and _unbound_mock(node.value):
            if any((d := _dotted(t)).endswith("hass") or d.startswith("hass.") for t in node.targets):
                lines.append(node.lineno)
        elif isinstance(node, ast.keyword) and (node.arg or "").endswith("hass") and _unbound_mock(node.value):
            lines.append(node.value.lineno)
        elif isinstance(node, ast.Call) and (target := _patch_target(node)) and target.endswith(_CORE_PATCHES):
            lines.append(node.lineno)
    return sorted(set(lines))


def _hass_writes(tree: ast.Module) -> set[str]:
    """Attributes a test sets on `hass` or `hass.config`, as `name` or `config.name`."""
    names = set()

    def owner(node: ast.AST) -> str | None:
        dotted = _dotted(node)
        return {"hass": "", "hass.config": "config."}.get(dotted)

    for node in ast.walk(tree):
        if isinstance(node, (ast.Assign, ast.AugAssign, ast.AnnAssign)):
            for target in node.targets if isinstance(node, ast.Assign) else [node.target]:
                if isinstance(target, ast.Attribute) and (prefix := owner(target.value)) is not None:
                    names.add(prefix + target.attr)
        elif (isinstance(node, ast.Call) and _call_name(node) in ("object", "setattr") and len(node.args) > 1
              and isinstance(node.args[1], ast.Constant) and (prefix := owner(node.args[0])) is not None):
            names.add(prefix + str(node.args[1].value))
    return names


def _annotation_names(cls: type) -> set[str]:
    """Names a class annotates, without evaluating them (Python 3.14 defers annotations)."""
    try:
        import annotationlib
    except ImportError:  # Python 3.13
        return set(cls.__dict__.get("__annotations__", {}))
    return set(annotationlib.get_annotations(cls, format=annotationlib.Format.STRING))


def _core_has(hass: HomeAssistant, name: str) -> bool:
    """Whether real Core defines this attribute, set on the instance or declared on the class."""
    obj, attr = (hass.config, name.removeprefix("config.")) if name.startswith("config.") else (hass, name)
    declared = {key for cls in type(obj).__mro__ for key in _annotation_names(cls)}
    return hasattr(obj, attr) or attr in declared


def test_the_checks_recognise_what_they_refuse():
    assert _test_module_imports(ast.parse("from tests.test_x import y")) == ["tests.test_x"]
    assert _test_module_imports(ast.parse("def f():\n    from tests import test_x")) == ["test_x"]
    assert _test_module_imports(ast.parse("from tests.runtime_fixtures import y")) == []
    assert _untyped_hass(ast.parse("def f(hass: Any): ...\ndef g(hass): ...\ndef h(hass: HomeAssistant): ...")) == [1, 2]
    assert _untyped_hass(ast.parse(
        "def f(hass: typing.Any): ...\ndef g(hass: 'Any'): ...\ndef h(hass: Any | None): ...\n"
        "def i(hass: HomeAssistant | None): ...\ndef j(hass: 'HomeAssistant'): ...")) == [1, 2, 3]
    assert _core_mocks(ast.parse(
        "hass = MagicMock()\n"
        "hass.services.async_call = AsyncMock(side_effect=f)\n"
        "build(hass=SimpleNamespace())\n"
        "def _make_hass():\n    return MagicMock()\n"
        "patch('homeassistant.components.recorder.get_instance')\n"
        "patch.object(ServiceRegistry, 'async_call')\n"
        "monkeypatch.setattr('x.persistent_notification.async_create', f)\n"
        "hass = MagicMock(spec_set=HomeAssistant)\n"
        "store = MagicMock()\n"
        "patch.object(hass.config_entries, 'async_remove')\n")) == [1, 2, 3, 5, 6, 7, 8]
    assert _core_mocks(ast.parse(
        "from tests.runtime_fixtures import make_mcp_hass as _make_hass\n"
        "def _hass_and_data():\n    hass = MagicMock()\n    return hass, 1\n"
        "def _real(hass):\n    return hass\n"
        "a = _make_hass(d)\nb = _hass_and_data()\nc = _real(h)\n"), frozenset({"make_mcp_hass"})) == [3, 7, 8]
    assert {"make_mcp_hass", "make_admin_hass"} <= _shared_hass_factories()
    assert _hass_writes(ast.parse(
        "hass.config.version = '1'\nhass.data = {}\nhass.services.x = 1\n"
        "patch.object(hass.config, 'units')\nmonkeypatch.setattr(hass, 'loop', l)\nother.config.y = 1\n"
    )) == {"config.version", "data", "config.units", "loop"}


def test_no_test_module_imports_another():
    offenders = {
        path.name: imported for path in TESTS.rglob("*.py")
        if (imported := _test_module_imports(ast.parse(path.read_text(encoding="utf-8"))))
    }
    assert not offenders


def test_every_hass_parameter_is_typed():
    offenders = {
        str(path.relative_to(PACKAGE)): lines for path in PACKAGE.rglob("*.py")
        if "mesa_core" not in path.parts and (lines := _untyped_hass(ast.parse(path.read_text(encoding="utf-8"))))
    }
    assert not offenders


def test_every_ci_job_and_test_has_a_time_limit():
    """A hang fails on its own clock, at the test first and at the job otherwise."""
    root = TESTS.parent
    jobs = {
        f"{path.name}:{name}": job for path in (root / ".github" / "workflows").glob("*.yml")
        for name, job in yaml.safe_load(path.read_text(encoding="utf-8"))["jobs"].items()
    }
    assert len(jobs) >= 6, "the workflow listing broke"
    assert [name for name, job in jobs.items() if not job.get("timeout-minutes")] == []
    config = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    assert config["tool"]["pytest"]["ini_options"]["timeout"] > 0


def test_no_new_home_assistant_mock_where_core_can_run():
    """A file may only lower its count of unbound `hass` stand-ins and Core patches."""
    shared = frozenset(_shared_hass_factories())
    paths = [*sorted(TESTS.glob("test_*.py")), *(TESTS / name for name in _SHARED_HELPERS)]
    found = {
        path.name: len(lines) for path in paths
        if (lines := _core_mocks(ast.parse(path.read_text(encoding="utf-8")), shared))
    }
    raised = {name: (count, _CORE_MOCK_ALLOWANCE.get(name, 0)) for name, count in found.items()
              if count > _CORE_MOCK_ALLOWANCE.get(name, 0)}
    assert not raised, f"run these on real Core or bind the mock to its class (found, allowed): {raised}"
    lowered = {name: (found.get(name, 0), allowed) for name, allowed in _CORE_MOCK_ALLOWANCE.items()
               if found.get(name, 0) < allowed}
    assert not lowered, f"lower _CORE_MOCK_ALLOWANCE to match (found, allowed): {lowered}"


async def test_tests_write_only_attributes_core_has(hass: HomeAssistant):
    """`hass.config.version = ...` passed on a real Config; Config has no `version`."""
    assert not _core_has(hass, "config.version")
    assert _core_has(hass, "config.config_dir") and _core_has(hass, "http")
    written = set().union(*(_hass_writes(ast.parse(path.read_text(encoding="utf-8")))
                           for path in TESTS.glob("test_*.py")))
    assert len(written) > 5, "the scan broke"
    assert sorted(name for name in written if not _core_has(hass, name)) == []
