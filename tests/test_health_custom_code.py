"""What custom integrations add beyond their visible code, and custom code nothing uses.

Open web addresses and webhooks are read from Core's running web server and webhook table; code
that is not its source from file names and the 16-byte header of a compiled module; unused custom
integrations and blueprints from the folders, the config entries and the YAML.
"""

from __future__ import annotations

from datetime import timedelta
import importlib.util
import os
from pathlib import Path
import shutil
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from aiohttp import web
from homeassistant.components import webhook
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar, entity_registry as er, floor_registry as fr, label_registry as lr
from homeassistant.helpers.http import HomeAssistantView
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.phoenix_mcp.health import custom_code
from custom_components.phoenix_mcp.health.context import Coverage, ScanContext
from custom_components.phoenix_mcp.health.store import HealthSettings


class _GardenStatus(HomeAssistantView):
    url = "/api/garden/status"
    name = "api:garden:status"
    requires_auth = False
    cors_allowed = True

    async def get(self, request: web.Request) -> web.Response:
        return web.Response(text="ok")


class _GardenSettings(HomeAssistantView):
    url = "/api/garden/settings"
    name = "api:garden:settings"

    async def get(self, request: web.Request) -> web.Response:
        return web.Response(text="ok")


def _pyc(path: Path, flags: int) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(importlib.util.MAGIC_NUMBER + flags.to_bytes(4, "little") + b"\0" * 8 + b"code")


def test_code_that_is_not_its_source(tmp_path):
    folder = tmp_path / "garden"
    (folder / "__pycache__").mkdir(parents=True)
    for name in ("__init__.py", "sensor.py", "light.py", "native.py"):
        (folder / name).write_text("")
    _pyc(folder / "secret.pyc", 0)  # outside the cache, with no source: Python runs it as it is
    _pyc(folder / "__pycache__" / "sensor.cpython-314.pyc", 0b01)  # never compared with its source
    _pyc(folder / "__pycache__" / "light.cpython-314.pyc", 0b11)  # compared: fine
    _pyc(folder / "__pycache__" / "gone.cpython-314.pyc", 0)  # a leftover Python never imports
    (folder / "native.cpython-314-darwin.so").write_bytes(b"\x7fELF")
    (folder / "helper.so").write_bytes(b"\x7fELF")  # native with no source of its name: not standing in
    found, complete = custom_code.hidden_code(str(folder))
    assert complete
    assert found == {"sourceless": ["secret.pyc"], "unchecked": [os.path.join("__pycache__", "sensor.cpython-314.pyc")],
                     "native": ["native.cpython-314-darwin.so"]}


def test_requirements_from_outside_the_index():
    manifest = {"requirements": ["aiogarden==1.2", "git+https://example.com/garden.git", "pump @ https://x/pump.whl",
                                 "--extra-index-url https://x", "valve>=2"]}
    assert custom_code.direct_requirements(manifest) == [
        "git+https://example.com/garden.git", "pump @ https://x/pump.whl", "--extra-index-url https://x"]
    assert custom_code.direct_requirements({}) == []


async def test_views_served_without_sign_in_or_open_to_other_sites(hass: HomeAssistant):
    assert await async_setup_component(hass, "http", {})
    hass.http.register_view(_GardenStatus())
    hass.http.register_view(_GardenSettings())
    owner = {_GardenStatus: "garden", _GardenSettings: "garden"}
    found = custom_code.open_views(hass, owner.get)
    assert found == {"garden": {"no_sign_in": ["/api/garden/status"], "cors": ["/api/garden/status"]}}


def _phoenix_routes(*extra: str) -> dict[str, dict[str, list[str]]]:
    """Open views as the router reports them for Phoenix: every own address, plus any ``extra``."""
    own = sorted(set().union(*custom_code.phoenix_doors().values()))
    return {"phoenix_mcp": {"no_sign_in": sorted([*own, *extra]),
                            "cors": [path for path in own if "oauth" in path and "authorize" not in path]}}


async def _findings_for(hass: HomeAssistant, tmp_path: Path, routes: dict, *, outside: bool) -> list:
    answers = iter([routes, {}])
    custom = {"phoenix_mcp": SimpleNamespace(manifest={"name": "Phoenix MCP"}, file_path=tmp_path)}
    ctx = SimpleNamespace(hass=hass, could_not_check=lambda section, count=1: None)
    return await custom_code.security_findings(ctx, custom, lambda _cls: None, lambda _read: next(answers),
                                               set(), outside)


@pytest.mark.parametrize("outside", [False, True])
async def test_phoenixs_own_addresses_read_as_its_doors_with_their_risks(hass: HomeAssistant, tmp_path, outside):
    """Phoenix's own addresses are one Low finding, grouped by what guards each, whatever the reach."""
    [found] = await _findings_for(hass, tmp_path, _phoenix_routes(), outside=outside)
    assert (found.problem, found.severity, found.manual) == ("phoenix_open_view", "low", "phoenix_doors")
    assert found.evidence["access_key"] == ["/api/phoenix-mcp", "/api/phoenix-mcp/", "/api/phoenix-mcp/context"]
    assert found.evidence["app_sign_in"] == ["/api/phoenix-mcp/oauth/authorize", "/api/phoenix-mcp/oauth/revoke",
                                             "/api/phoenix-mcp/oauth/token"]
    assert "/api/phoenix-mcp/skill" in found.evidence["public_info"]
    assert found.params == {"count": 11}


def test_every_address_phoenix_serves_without_sign_in_is_one_of_its_doors():
    """A new open Phoenix address needs a group in phoenix_doors, so the finding can say what guards it."""
    import importlib
    import pkgutil

    import custom_components.phoenix_mcp as package
    from custom_components.phoenix_mcp.view_base import PhoenixView

    for module in pkgutil.walk_packages(package.__path__, package.__name__ + "."):
        importlib.import_module(module.name)

    def subclasses(cls: type) -> set[type]:
        return {sub for direct in cls.__subclasses__() for sub in (direct, *subclasses(direct))}

    open_paths = {url for view in subclasses(PhoenixView) if not view.requires_auth
                  for url in (view.url, *getattr(view, "extra_urls", []))}
    assert open_paths == set().union(*custom_code.phoenix_doors().values())


async def test_an_address_phoenix_does_not_know_reads_as_any_integrations(hass: HomeAssistant, tmp_path):
    """One address beyond Phoenix's own doors and the finding is the generic one, at its usual severity."""
    [found] = await _findings_for(hass, tmp_path, _phoenix_routes("/api/phoenix-mcp/debug"), outside=True)
    assert (found.problem, found.severity, found.manual) == ("integration_open_view", "medium", "review_integration_change")
    assert "/api/phoenix-mcp/debug" in found.evidence["no_sign_in"]


async def test_webhooks_a_custom_integration_opens_to_the_internet(hass: HomeAssistant):
    assert await async_setup_component(hass, "webhook", {})

    async def handler(*_args):
        return None

    webhook.async_register(hass, "garden", "Garden", "open-one", handler, local_only=False)
    webhook.async_register(hass, "garden", "Garden", "home-only", handler, local_only=True)
    webhook.async_register(hass, "mobile_app", "Phone", "phone", handler, local_only=False)
    assert custom_code.open_webhooks(hass, ["garden"]) == {"garden": 1}


def _ctx(hass: HomeAssistant) -> SimpleNamespace:
    covers: dict[str, Coverage] = {}
    return SimpleNamespace(hass=hass, now=utcnow(), cover=lambda name: covers.setdefault(name, Coverage()),
                           covers=covers, excluded_integration=lambda domain: False,
                           could_not_check=lambda section, count=1: None)


def _age(path: Path, days: int) -> None:
    stamp = time.time() - days * 86400
    for root, _dirs, files in os.walk(path):
        for name in files:
            os.utime(os.path.join(root, name), (stamp, stamp))
    os.utime(path, (stamp, stamp))


async def test_custom_integrations_nothing_sets_up(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    folders = {}
    for domain in ("old_pump", "yaml_pump", "new_pump"):
        folders[domain] = tmp_path / "custom_components" / domain
        folders[domain].mkdir(parents=True)
        (folders[domain] / "__init__.py").write_text("")
    (tmp_path / "configuration.yaml").write_text("yaml_pump:\n  port: 1\n")
    _age(folders["old_pump"], 40)
    _age(folders["yaml_pump"], 40)
    custom = {domain: SimpleNamespace(file_path=path, manifest={"name": domain.replace("_", " ").title()})
              for domain, path in folders.items()}
    found = await custom_code.unused_integrations(_ctx(hass), custom)
    assert [(f.problem, f.object_id, f.manual) for f in found] == [("integration_unused", "old_pump", "remove_unused_integration")]
    # How long its files have gone unchanged, never read as how long it has been unused.
    assert found[0].params["unchanged_days"] >= 40 and "days" not in found[0].params


async def test_a_removal_checks_again_that_nothing_uses_the_integration(hass: HomeAssistant, tmp_path):
    """One loaded, set up, named in YAML, changed lately or already deleted is not offered for removal."""
    hass.config.config_dir = str(tmp_path)
    folder = tmp_path / "custom_components" / "old_pump"
    folder.mkdir(parents=True)
    (folder / "__init__.py").write_text("")
    _age(folder, 40)
    custom = {"old_pump": SimpleNamespace(file_path=folder, manifest={"name": "Old Pump"})}

    async def unused():
        return await custom_code.async_unused_integration(hass, custom, "old_pump", utcnow())

    assert await unused() is custom["old_pump"]
    assert await custom_code.async_unused_integration(hass, custom, "other", utcnow()) is None
    (tmp_path / "configuration.yaml").write_text("old_pump:\n  port: 1\n")
    assert await unused() is None
    (tmp_path / "configuration.yaml").write_text("")
    hass.config.components.add("old_pump")
    assert await unused() is None
    hass.config.components.remove("old_pump")
    entry = MockConfigEntry(domain="old_pump")
    entry.add_to_hass(hass)
    assert await unused() is None
    await hass.config_entries.async_remove(entry.entry_id)
    assert await unused() is custom["old_pump"]
    _age(folder, 1)
    assert await unused() is None
    shutil.rmtree(folder)
    assert await unused() is None
    # Home Assistant lists the deleted folder until it restarts; the finding is gone all the same.
    assert await custom_code.unused_integrations(_ctx(hass), custom) == []


async def test_a_part_another_custom_integration_links_in_is_not_reported(hass: HomeAssistant, tmp_path):
    """An integration can link optional helpers of its own into custom_components and put them back
    at each start; removing the link would not stay removed, and the helper is part of that integration."""
    hass.config.config_dir = str(tmp_path)
    base = tmp_path / "custom_components"
    helper = base / "ghost" / "integrations" / "ghost_calibration"
    helper.mkdir(parents=True)
    (helper / "__init__.py").write_text("")
    (base / "ghost_calibration").symlink_to(helper)
    alone = base / "old_pump"
    alone.mkdir()
    (alone / "__init__.py").write_text("")
    for folder in (helper, alone):
        _age(folder, 40)
    custom = {"ghost_calibration": SimpleNamespace(file_path=base / "ghost_calibration", manifest={"name": "Calibration"}),
              "ghost": SimpleNamespace(file_path=base / "ghost", manifest={"name": "Ghost"}),
              "old_pump": SimpleNamespace(file_path=alone, manifest={"name": "Old Pump"})}
    hass.config.components.add("ghost")
    found = await custom_code.unused_integrations(_ctx(hass), custom)
    assert [f.object_id for f in found] == ["old_pump"]


async def test_blueprints_nothing_uses(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    base = tmp_path / "blueprints" / "automation"
    for path in ("garden/water.yaml", "garden/used.yaml", "homeassistant/motion_light.yaml"):
        (base / path).parent.mkdir(parents=True, exist_ok=True)
        (base / path).write_text("blueprint: {}\n")
    _age(tmp_path / "blueprints", 60)
    (tmp_path / "automations.yaml").write_text(
        "- id: a1\n  alias: Use it\n  use_blueprint:\n    path: garden/used.yaml\n    input: {}\n")
    (tmp_path / "configuration.yaml").write_text("automation: !include automations.yaml\n")
    found = await custom_code.unused_blueprints(_ctx(hass))
    # Core's own examples are reported too, said to be examples.
    assert sorted((f.problem, f.object_id, f.name, f.severity, f.params.get("example")) for f in found) == [
        ("blueprint_unused", "automation/garden/water.yaml", "garden/water.yaml", "low", None),
        ("blueprint_unused", "automation/homeassistant/motion_light.yaml", "homeassistant/motion_light.yaml", "low", True)]


@pytest.mark.parametrize("flags", [0, 0b10])
def test_a_plain_or_checked_compiled_module_with_its_source_is_fine(tmp_path, flags):
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "pump.py").write_text("")
    _pyc(tmp_path / "__pycache__" / "pump.cpython-314.pyc", flags)
    assert custom_code.hidden_code(str(tmp_path)) == ({"sourceless": [], "unchecked": [], "native": []}, True)


async def test_areas_floors_and_labels_nothing_uses(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    attic = fr.async_get(hass).async_create("Attic")
    fr.async_get(hass).async_create("Loft")
    kitchen = ar.async_get(hass).async_create("Kitchen", floor_id=attic.floor_id)
    ar.async_get(hass).async_create("Old Porch")
    ar.async_get(hass).async_create("Pantry")
    seasonal = lr.async_get(hass).async_create("Seasonal")
    lr.async_get(hass).async_create("Spare")
    used = lr.async_get(hass).async_create("Used")
    entity = er.async_get(hass).async_get_or_create("light", "demo", "lamp")
    er.async_get(hass).async_update_entity(entity.entity_id, area_id=kitchen.id, labels={used.label_id})
    # An automation names the pantry and the seasonal label, so they are in use; a light whose ID only
    # contains a word of the porch's (old_porch inside light.old_porch_lamp) names nothing.
    (tmp_path / "automations.yaml").write_text(f"- id: a1\n  actions:\n    - action: light.turn_on\n"
                                               f"      target: {{area_id: pantry, label_id: {seasonal.label_id}}}\n"
                                               f"    - action: light.turn_on\n      target: {{entity_id: light.old_porch_lamp}}\n")
    later = utcnow() + timedelta(days=20)
    ctx = ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {"areas": [], "labels": []}, frozenset(), later)
    found = sorted((f.problem, f.name) for f in await custom_code._unused_registry(ctx))
    assert found == [("area_unused", "Old Porch"), ("floor_unused", "Loft"), ("label_unused", "Spare")]
    # Made today, they may still be waiting to be filled.
    assert await custom_code._unused_registry(ScanContext(hass, MagicMock(), MagicMock(), HealthSettings(), {}, frozenset(), utcnow())) == []
