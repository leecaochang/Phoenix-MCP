"""Guards on how the suite and the source are written, read off the AST.

Shared test code lives in conftest.py or a helper module, because a test module that
imports another one loads every fixture and side effect of it. A parameter named `hass`
is annotated and does not name Any, because mypy checks Home Assistant API use only
through that annotation; `object` and a parameter under another name are not detected.
A test runs on real Home Assistant Core where it can, so an unbound stand-in for `hass`,
a call to a helper that builds one, a patch of Core (a `homeassistant.` path, an
attribute of `hass`, a name the test imports from Home Assistant, or a Core module
reached through a Phoenix module) or a module's LOADED_COMPONENTS fails. A patch Core
cannot replace, such as an injected failure, says why on its line with
`# Core cannot: <reason>`. Core's
`HomeAssistant` and `Config` take any attribute, so a test that writes one onto `hass` or
`hass.config` must name an attribute they have.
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
# A patch whose line carries this names why Core cannot run the case.
_CORE_CANNOT = "# Core cannot:"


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
    if isinstance(first, ast.Call) and _call_name(first) == "type" and first.args:
        first = first.args[0]  # patch.object(type(hass.services), ...) patches the class
    elif isinstance(first, ast.Call):
        first = first.func  # patch.object(_camera_module(), ...): judged by the function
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


def _imports_core_module(node: ast.AST | None) -> bool:
    """An `importlib.import_module("homeassistant...")` call."""
    return (isinstance(node, ast.Call) and _call_name(node) == "import_module" and bool(node.args)
            and isinstance(node.args[0], ast.Constant) and str(node.args[0].value).split(".")[0] == "homeassistant")


def _core_imports(tree: ast.Module) -> set[str]:
    """Names this module binds to something imported from Home Assistant, including a
    module loaded with importlib and a function that returns one."""
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and _imports_core_module(node.value):
            names |= {_dotted(t) for t in node.targets}
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and any(
                isinstance(r, ast.Return) and _imports_core_module(r.value) for r in ast.walk(node)):
            names.add(node.name)
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "homeassistant":
            names |= {alias.asname or alias.name for alias in node.names}
        elif isinstance(node, ast.Import):
            names |= {alias.asname or alias.name.split(".")[0] for alias in node.names
                      if alias.name.split(".")[0] == "homeassistant"}
    return names


def _phoenix_core_imports() -> dict[str, set[str]]:
    """Per Phoenix module (dotted), the names it imports from Home Assistant."""
    found = {}
    for path in PACKAGE.rglob("*.py"):
        if "mesa_core" in path.parts:
            continue
        dotted = ".".join(path.relative_to(TESTS.parent).with_suffix("").parts).removesuffix(".__init__")
        found[dotted] = _core_imports(ast.parse(path.read_text(encoding="utf-8")))
    return found


def _patches_core(target: str, test_core: set[str], phoenix: dict[str, set[str]]) -> bool:
    """Whether a patch target replaces something of Home Assistant's for every caller."""
    parts = target.split(".")
    if parts[0] in ("homeassistant", "hass") or parts[0] in test_core:
        return True
    for end in range(len(parts) - 1, 1, -1):
        names = phoenix.get(".".join(parts[:end]))
        if names is not None:
            # An attribute of a Core module or class the Phoenix module imported; the
            # Phoenix module's own reference (one part further) is a seam and stays allowed.
            return len(parts) - end >= 2 and parts[end] in names
    return False


def _phoenix_hass_positions() -> dict[str, set[int]]:
    """Per Phoenix function or method name, the positional indexes at which it takes `hass`
    (a method's index leaves out self)."""
    found: dict[str, set[int]] = {}
    for path in PACKAGE.rglob("*.py"):
        if "mesa_core" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        methods = {id(fn) for cls in ast.walk(tree) if isinstance(cls, ast.ClassDef)
                   for fn in cls.body if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            names = [arg.arg for arg in (*fn.args.posonlyargs, *fn.args.args)]
            if id(fn) in methods and names[:1] in (["self"], ["cls"]):
                names = names[1:]
            if "hass" in names:
                found.setdefault(fn.name, set()).add(names.index("hass"))
    return found


def _local_core_objects(fn: ast.AST, test_core: set[str]) -> set[str]:
    """Names a function binds to a Core object: a Core call's result or something read off `hass`."""
    found = set()
    for node in ast.walk(fn):
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            value = node.value
            root = _dotted(value.func if isinstance(value, ast.Call) else value).split(".")[0]
            if isinstance(value, ast.Subscript):
                root = _dotted(value.value).split(".")[0]
            if root == "hass" or (isinstance(value, ast.Call) and root in test_core):
                found.add(node.targets[0].id)
    return found


def _core_mocks(source: str, shared: frozenset[str] = frozenset(),
                phoenix: dict[str, set[str]] | None = None,
                hass_positions: dict[str, set[int]] | None = None) -> list[int]:
    """Lines that stand in for `hass` with an unbound mock (assigned, passed as `hass=`, or
    passed where a Phoenix function takes `hass`), call a helper that builds one (defined here
    or one of `shared`, imported from a helper module), patch Core (also through a local
    variable holding a Core object), or claim loaded components through LOADED_COMPONENTS.
    A patch marked `# Core cannot:` is left out."""
    tree = ast.parse(source)
    source_lines = source.splitlines()
    test_core = _core_imports(tree)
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
        elif isinstance(node, ast.Assign) and any(_dotted(t) == "LOADED_COMPONENTS" for t in node.targets):
            lines.append(node.lineno)
        elif isinstance(node, ast.keyword) and (node.arg or "").endswith("hass") and _unbound_mock(node.value):
            lines.append(node.value.lineno)
        elif (isinstance(node, ast.Call) and (target := _patch_target(node))
              and _patches_core(target, test_core, phoenix or {})
              and not any(_CORE_CANNOT in line for line in source_lines[node.lineno - 1:node.end_lineno])):
            lines.append(node.lineno)
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        fakes = {t.id for n in ast.walk(fn) if isinstance(n, ast.Assign) and _unbound_mock(n.value)
                 for t in n.targets if isinstance(t, ast.Name)}
        core_locals = _local_core_objects(fn, test_core)
        for call in (n for n in ast.walk(fn) if isinstance(n, ast.Call)):
            for index in (hass_positions or {}).get(_call_name(call), ()):
                arg = call.args[index] if index < len(call.args) else None
                if _unbound_mock(arg) or (isinstance(arg, ast.Name) and arg.id in fakes):
                    lines.append(call.lineno)
            if (_call_name(call) in ("object", "setattr") and len(call.args) > 1
                    and isinstance(call.args[0], ast.Name) and call.args[0].id in core_locals
                    and not any(_CORE_CANNOT in line for line in source_lines[call.lineno - 1:call.end_lineno])):
                lines.append(call.lineno)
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
    phoenix = {"custom_components.phoenix_mcp.tools.logs": {"loader", "callback"}}
    assert _core_mocks(
        "from homeassistant.core import ServiceRegistry\n"
        "hass = MagicMock()\n"
        "hass.services.async_call = AsyncMock(side_effect=f)\n"
        "build(hass=SimpleNamespace())\n"
        "def _make_hass():\n    return MagicMock()\n"
        "patch('homeassistant.components.recorder.get_instance')\n"
        "patch.object(ServiceRegistry, 'async_call')\n"
        "patch.object(hass.config_entries, 'async_remove')\n"
        "patch('custom_components.phoenix_mcp.tools.logs.loader.async_get_integration')\n"
        "LOADED_COMPONENTS = ('recorder',)\n"
        "patch('homeassistant.x', side_effect=OSError)  # Core cannot: a full disk\n"
        "patch('custom_components.phoenix_mcp.tools.logs.utcnow')\n"
        "patch('custom_components.phoenix_mcp.tools.logs.callback')\n"
        "hass = MagicMock(spec_set=HomeAssistant)\n"
        "store = MagicMock()\n"
        "patch.object(store, 'async_save')\n", phoenix=phoenix) == [2, 3, 4, 6, 7, 8, 9, 10, 11]
    assert _core_mocks(
        "camera = importlib.import_module('homeassistant.components.camera')\n"
        "def _image():\n    return importlib.import_module('homeassistant.components.image')\n"
        "patch.object(camera, 'async_get_image')\n"
        "patch.object(_image(), 'async_get_image')\n"
        "patch.object(type(hass.services), 'async_call')\n"
        "patch.object(_store(), 'async_save')\n") == [4, 5, 6]
    assert _core_mocks(
        "from homeassistant.helpers import entity_registry as er\n"
        "def test_a():\n"
        "    fake = MagicMock()\n"
        "    resolve('light.x', key, fake)\n"
        "    resolve('light.x', key, MagicMock())\n"
        "    resolve('light.x', key, hass)\n"
        "    registry = er.async_get(hass)\n"
        "    patch.object(registry, 'async_update_entity')\n"
        "    states = hass.states\n"
        "    monkeypatch.setattr(states, 'get', f)\n"
        "    store = make_store()\n"
        "    patch.object(store, 'async_save')\n"
        "    patch.object(registry, 'async_remove')  # Core cannot: a write that raises\n",
        hass_positions={"resolve": {2}}) == [4, 5, 8, 10]
    assert _core_mocks(
        "from tests.runtime_fixtures import make_mcp_hass as _make_hass\n"
        "def _hass_and_data():\n    hass = MagicMock()\n    return hass, 1\n"
        "def _real(hass):\n    return hass\n"
        "a = _make_hass(d)\nb = _hass_and_data()\nc = _real(h)\n", frozenset({"make_mcp_hass"})) == [3, 7, 8]
    assert "loader" in _phoenix_core_imports()["custom_components.phoenix_mcp.tools.logs"]
    assert _hass_factories(ast.parse("def make_x(d):\n    hass = MagicMock()\n    return hass\n")) == {"make_x"}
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


def test_no_home_assistant_mock_where_core_can_run():
    """No unbound `hass` stand-in, fake-`hass` helper, LOADED_COMPONENTS or unmarked Core patch."""
    shared = frozenset(_shared_hass_factories())
    phoenix = _phoenix_core_imports()
    positions = _phoenix_hass_positions()
    assert positions.get("resolve_read") == {2}, "the Phoenix signature scan broke"
    paths = [*sorted(TESTS.glob("test_*.py")), *(TESTS / name for name in _SHARED_HELPERS)]
    assert len(paths) > 300, "the test listing broke"
    found = {
        path.name: lines for path in paths
        if (lines := _core_mocks(path.read_text(encoding="utf-8"), shared, phoenix, positions))
    }
    assert not found, f"run these on real Core, or mark a patch Core cannot replace with {_CORE_CANNOT!r}: {found}"


async def test_tests_write_only_attributes_core_has(hass: HomeAssistant):
    """`hass.config.version = ...` passed on a real Config; Config has no `version`."""
    assert not _core_has(hass, "config.version")
    assert _core_has(hass, "config.config_dir") and _core_has(hass, "http")
    written = set().union(*(_hass_writes(ast.parse(path.read_text(encoding="utf-8")))
                           for path in TESTS.glob("test_*.py")))
    assert len(written) > 5, "the scan broke"
    assert sorted(name for name in written if not _core_has(hass, name)) == []
