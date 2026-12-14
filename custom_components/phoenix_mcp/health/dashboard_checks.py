"""Dashboards that point at things that are gone, beyond missing entities: part of the ``references`` section.

Read from each stored dashboard as written: areas, devices, floors and labels that no longer exist, user
accounts that are gone, links to views a dashboard does not have, actions Home Assistant does not have,
theme names the frontend does not have, mdi icons it does not draw, and entity ids written with
capitals, which match no entity.
A custom card's own fields need not mean what a core card's do, so inside one only its tap, hold and
double tap actions are read. Templated values, strategy dashboards and auto-generated ones are skipped.
Also the reader's description of a dashboard path, which the entity check in sections.py shares.
"""

from __future__ import annotations

from collections.abc import Iterator
import json
import re
from typing import Any
from urllib.parse import unquote

from homeassistant.components.frontend import DATA_THEMES, DEFAULT_THEME, VALUE_NO_THEME
from homeassistant.core import HomeAssistant

from ..tools.discovery import _relationship_dashboards
from ..ws_dispatch import lovelace_yaml_file
from .context import ScanContext
from .findings import Finding
from .icons import async_mdi_names, unknown_icon

SECTION = "references"
MISSING_IDS = "references_missing_ids"
USER_MISSING = "references_missing_users"
ACTION_UNKNOWN = "action_unknown"
VIEW_MISSING = "dashboard_view_missing"
THEME_MISSING = "dashboard_theme_missing"
WRONG_CASE = "references_wrong_case"
ICON_MISSING = "icon_missing"
MAX_SPOTS = 10
_MAX_DEPTH = 32
_ID_KEYS = {"device_id": "device", "area_id": "area", "floor_id": "floor", "label_id": "label"}
# The frontend's own action types that call an action; ``service`` is the older name of ``perform_action``.
_CALL_ACTIONS = frozenset({"perform-action", "call-service"})
_NAVIGATION_KEYS = ("navigation_path", "back_path")
# Theme names the frontend reads as its own theme rather than one loaded from YAML.
_OWN_THEMES = frozenset({DEFAULT_THEME, VALUE_NO_THEME, "Backend-selected"})
# An entity id as Home Assistant writes it, once lowered: a domain, a dot and an object id.
_ENTITY_SHAPE = re.compile(r"[a-z_]+\.[a-z0-9_]+")


def _templated(value: Any) -> bool:
    return isinstance(value, str) and ("{{" in value or "{%" in value or "[[" in value)


def dashboard_path(path: list[Any]) -> str:
    """A card path as text: ``views[0].cards[2].entity``."""
    return "".join(f"[{step}]" if isinstance(step, int) else (f".{step}" if index else str(step))
                   for index, step in enumerate(path))


def _card_title(card: dict[str, Any]) -> str | None:
    for key in ("title", "name", "heading"):
        if isinstance(card.get(key), str) and card[key].strip():
            return card[key].strip()[:80]
    return None


def card_location(config: Any, url_path: str, path: list[Any]) -> dict[str, Any] | None:
    """Where a card path points, as a reader finds it: the view (and its address), the section, the
    outermost card with its type and title, and the entry in that card's list."""
    if not isinstance(config, dict):
        return None
    node: Any = config
    out: dict[str, Any] = {}
    steps = list(path)
    for index, step in enumerate(steps):
        parent_key = steps[index - 1] if index else None
        if isinstance(step, int):
            if not isinstance(node, list) or not 0 <= step < len(node):
                return out or None
            node = node[step]
            if not isinstance(node, dict):
                continue
            if parent_key == "views" and "view" not in out:
                out["view"] = node.get("title") if isinstance(node.get("title"), str) else None
                out["view_index"] = step
                view_path = node.get("path") if isinstance(node.get("path"), str) and node.get("path") else str(step)
                out["view_url"] = f"/{url_path}/{view_path}"
            elif parent_key == "sections" and "section_index" not in out:
                heading = next((card for card in node.get("cards") or [] if isinstance(card, dict)
                                and card.get("type") == "heading"), None)
                out["section_index"] = step
                out["section"] = _card_title(heading) if heading else _card_title(node)
            elif parent_key in ("cards", "badges", "card") and "card_type" not in out:
                out["card_index"] = step
                out["card_type"] = str(node.get("type") or "")[:60]
                out["card"] = _card_title(node)
            elif parent_key in ("entities", "rows", "chips", "items") and "card_type" in out and "row" not in out:
                out["row"] = step + 1
        elif isinstance(node, dict):
            node = node.get(step)
            if step == "card" and isinstance(node, dict) and "card_type" not in out:
                out["card_type"] = str(node.get("type") or "")[:60]
                out["card"] = _card_title(node)
        else:
            return out or None
    return out or None


def _custom(node: dict[str, Any]) -> bool:
    kind = node.get("type")
    return isinstance(kind, str) and kind.startswith("custom:")


def _literals(value: Any) -> Iterator[tuple[list[Any], str]]:
    """(index steps, value) for a literal string or each literal string of a list."""
    for index, item in enumerate(value if isinstance(value, list) else [value]):
        if isinstance(item, str) and item and not _templated(item):
            yield ([index] if isinstance(value, list) else []), item


def _action_spots(node: dict[str, Any], path: list[Any]) -> Iterator[tuple[list[Any], str, str]]:
    """What one frontend action names: the action it calls and the view it opens."""
    if node.get("action") in _CALL_ACTIONS:
        for key in ("perform_action", "service"):
            if isinstance(name := node.get(key), str) and name and not _templated(name):
                yield [*path, key], "action", name
                break
    elif node.get("action") == "navigate" and isinstance(target := node.get("navigation_path"), str):
        yield [*path, "navigation_path"], "view", target


def references(config: Any, path: list[Any] | None = None, depth: int = 0,
               custom: bool = False) -> Iterator[tuple[list[Any], str, str]]:
    """(path, kind, value) for each literal reference a dashboard holds that can be checked.

    Kinds: device, area, floor, label, user, action, view, theme, icon and entity (written as found, so
    its case can be judged). Inside a custom card only actions and their targets are read.
    """
    path = path or []
    if depth > _MAX_DEPTH:
        return
    if isinstance(config, list):
        for index, item in enumerate(config):
            yield from references(item, [*path, index], depth + 1, custom)
        return
    if not isinstance(config, dict):
        return
    custom = custom or _custom(config)
    is_action = config.get("action") in _CALL_ACTIONS or config.get("action") == "navigate"
    if is_action:
        yield from _action_spots(config, path)
        target = config.get("target")
        for key, kind in _ID_KEYS.items():
            if isinstance(target, dict):
                for steps, value in _literals(target.get(key)):
                    if value not in ("all", "none"):
                        yield [*path, "target", key, *steps], kind, value
        return
    if not custom:
        for key, kind in _ID_KEYS.items():
            for steps, value in _literals(config.get(key)):
                if value not in ("all", "none"):
                    yield [*path, key, *steps], kind, value
        if config.get("type") == "area" and isinstance(area := config.get("area"), str) and not _templated(area):
            yield [*path, "area"], "area", area
        for key in _NAVIGATION_KEYS:
            if isinstance(target := config.get(key), str):
                yield [*path, key], "view", target
        if isinstance(theme := config.get("theme"), str) and theme and not _templated(theme):
            yield [*path, "theme"], "theme", theme
        if isinstance(icon := config.get("icon"), str) and icon:
            yield [*path, "icon"], "icon", icon
        if config.get("condition") == "user":
            for steps, value in _literals(config.get("users")):
                yield [*path, "users", *steps], "user", value
        for key in ("visible", "exemptions"):
            for index, item in enumerate(listed if isinstance(listed := config.get(key), list) else []):
                if isinstance(item, dict) and isinstance(user := item.get("user"), str) and not _templated(user):
                    yield [*path, key, index, "user"], "user", user
        if isinstance(entity := config.get("entity"), str) and not _templated(entity):
            yield [*path, "entity"], "entity", entity
        for index, item in enumerate(rows if isinstance(rows := config.get("entities"), list) else []):
            if isinstance(item, str) and not _templated(item):
                yield [*path, "entities", index], "entity", item
    for key, value in config.items():
        if isinstance(value, (dict, list)):
            yield from references(value, [*path, key], depth + 1, custom)


def view_known(target: str, views: dict[str, set[str]]) -> bool | None:
    """Whether a navigation path opens a view that exists: None when it is not a dashboard view
    Phoenix can judge (another panel, a page anchor, a dashboard drawn by a strategy)."""
    if _templated(target) or not target.startswith("/"):
        return None
    address = re.split(r"[?#]", target, maxsplit=1)[0]
    steps = [unquote(step) for step in address.split("/") if step]
    if len(steps) < 2 or steps[0] not in views:
        return None
    return steps[1] in views[steps[0]]


def _view_names(config: dict[str, Any]) -> set[str] | None:
    """Each view's address in a dashboard, by path and by position; None for a strategy dashboard."""
    if "strategy" in config or not isinstance(config.get("views"), list):
        return None
    names: set[str] = set()
    for index, view in enumerate(config["views"]):
        names.add(str(index))
        if isinstance(view, dict) and isinstance(view.get("path"), str) and view["path"]:
            names.add(view["path"])
    return names


class _Known:
    """What a dashboard reference can name, read once per scan."""

    def __init__(self, ctx: ScanContext, registries: Any, views: dict[str, set[str]],
                 icons: frozenset[str] | None) -> None:
        self.ctx = ctx
        self.icons = icons
        self.registries = registries
        self.views = views
        themes = ctx.hass.data.get(DATA_THEMES)
        self.themes = set(themes) | _OWN_THEMES if isinstance(themes, dict) else None

    def exists(self, entity_id: str) -> bool:
        return self.ctx.hass.states.get(entity_id) is not None or self.ctx.entities.async_get(entity_id) is not None

    def spot(self, kind: str, value: str) -> tuple[str, dict[str, Any]] | None:
        """The problem and its spot for a reference that names nothing, else None."""
        hass: HomeAssistant = self.ctx.hass
        if kind in ("device", "area", "floor", "label"):
            if self.registries.missing(kind, value):
                return MISSING_IDS, {"kind": kind, "id": value}
        elif kind == "user":
            if value not in self.registries.user_ids:
                return USER_MISSING, {"kind": "user", "id": value}
        elif kind == "action":
            domain, _, service = value.partition(".")
            if service and not hass.services.has_service(domain, service) and not (
                    domain not in hass.config.components and hass.config_entries.async_entries(domain)):
                return ACTION_UNKNOWN, {"action": value}
        elif kind == "view":
            if view_known(value, self.views) is False:
                return VIEW_MISSING, {"kind": "view", "id": value}
        elif kind == "icon":
            if unknown_icon(value, self.icons):
                return ICON_MISSING, {"kind": "icon", "id": value}
        elif kind == "theme":
            if self.themes is not None and value not in self.themes:
                return THEME_MISSING, {"kind": "theme", "id": value}
        elif kind == "entity":
            # Core's own lookup lowers an id first, so it would find this one; the frontend's does not.
            lowered = value.lower()
            if (lowered != value and _ENTITY_SHAPE.fullmatch(lowered) and lowered not in self.ctx.prohibited
                    and self.exists(lowered)):
                return WRONG_CASE, {"kind": "case", "id": value, "entity": lowered}
        return None


async def dashboard_findings(ctx: ScanContext, registries: Any) -> list[Finding]:
    """One finding per dashboard and problem, listing each spot with where it sits on the dashboard."""
    dashboards, skipped = await _relationship_dashboards(ctx.hass)
    if skipped:
        ctx.could_not_check(SECTION, len(skipped))
    views = {url_path: names for url_path, _title, config in dashboards
             if (names := _view_names(config)) is not None}
    known = _Known(ctx, registries, views, await async_mdi_names(ctx.hass))
    findings: list[Finding] = []
    for url_path, title, config in dashboards:
        ctx.cover(SECTION).checked += 1
        found: dict[str, list[tuple[list[Any], dict[str, Any]]]] = {}
        for path, kind, value in references(config):
            if (result := known.spot(kind, value)) is not None:
                problem, spot = result
                found.setdefault(problem, []).append((path, {"path": dashboard_path(path), **spot}))
        name = str(title or url_path)
        for problem, spots in sorted(found.items()):
            shown = spots[:MAX_SPOTS]
            evidence: dict[str, Any] = {"refs": [spot for _path, spot in shown]}
            if locations := [place for path, _spot in shown if (place := card_location(config, url_path, path))]:
                evidence["card_locations"] = locations
            # The fix may change only the listed spots (health/fixes.py dashboard_changes_confined); patch_dashboard
            # writes only stored dashboards, so a YAML-mode one is its file's to change by hand.
            yaml_mode, yaml_file = lovelace_yaml_file(ctx.hass, None if url_path == "lovelace" else url_path)
            fix = None if yaml_mode else {"kind": "patch_dashboard", "tool": "patch_dashboard", "target": url_path,
                                          "paths": [json.dumps(path) for path, _spot in spots]}
            if yaml_file:
                evidence["file"] = yaml_file
            findings.append(Finding(SECTION, problem, "low", "dashboard", url_path, name,
                                    params={"count": len(spots)}, evidence=evidence, fix=fix,
                                    manual="yaml_edit" if yaml_mode else None))
    return findings
