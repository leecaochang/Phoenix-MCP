"""Admin views for global rules: list them, set or remove one, clear all, and read an entity's rule."""

from __future__ import annotations

from aiohttp import web
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.loader import async_get_integrations

from ..const import DOMAIN, RULE_LEVELS, RULE_MODES
from ..data import PhoenixData
from ..rules import EffectiveRule, GlobalRules, RulesSaveError, RulesUnreadableError
from ..view_base import PhoenixView, _err
from .audit_payload import changes, deleted
from .common import _DOMAIN_RE, _ENTITY_RE, _audit_admin, _ok, _read_body, _validate_node_id, require_admin

# The id each level's route segment names, checked before anything is stored.
_LEVEL_ID_CHECK = {"entities": "entities", "devices": "devices", "areas": "areas",
                   "integrations": "domains", "domains": "domains"}


def _rules_body(hass: HomeAssistant) -> dict:
    rules = hass.data[DOMAIN].rules
    return {"rules": rules.admin_table(hass), "unreadable": rules.unreadable}


async def _integration_names(hass: HomeAssistant) -> dict[str, str]:
    """The display name of every integration an entity belongs to or a rule names, for the rule list."""
    domains = {entry.platform for entry in er.async_get(hass).entities.values() if entry.platform != DOMAIN}
    domains |= {key for key in hass.data[DOMAIN].rules.admin_table(hass)["integrations"] if _DOMAIN_RE.match(key)}
    found = await async_get_integrations(hass, domains)
    return {domain: getattr(found.get(domain), "name", None) or domain for domain in sorted(domains)}


def _area_names(hass: HomeAssistant) -> dict[str, str]:
    """The name of every area, so a rule on an area with no listed entity still shows a name."""
    return {area.id: area.name for area in ar.async_get(hass).async_list_areas()}


def _key_error(level: str, key: str, rid: str, rules: GlobalRules) -> web.Response | None:
    """Refuse an unknown level or a malformed id for it.

    A rule kept for an entity that has left the registry is listed under its stored key, the
    entry id, which is no entity id; that key stays valid so the rule can still be changed or removed.
    """
    if level not in RULE_LEVELS:
        return _err("invalid_request", "Guardrails are set on a domain, integration, area, device, or entity.",
                    400, rid, key="ruleLevelInvalid")
    if level == "entities" and rules.own_rule(level, key.lower()) is not None:
        return None
    if level == "integrations" and not _DOMAIN_RE.match(key):
        return _err("invalid_request", "Invalid integration name.", 400, rid, key="integrationNameInvalid")
    if level == "entities" and not _ENTITY_RE.match(key.lower()):
        return _err("invalid_request", "Invalid entity ID format.", 400, rid, key="badEntityId")
    return _validate_node_id(_LEVEL_ID_CHECK[level], key if level != "entities" else key.lower(), rid)


def _rule_fields(rule: EffectiveRule) -> dict:
    return {"mode": rule.mode, "level": rule.level, "key": rule.key}


def _change_refused(err: Exception, rid: str) -> web.Response:
    if isinstance(err, RulesUnreadableError):
        return _err("service_unavailable", str(err), 503, rid, key="rulesUnreadable")
    return _err("service_unavailable", "The guardrails could not be saved, so the previous ones still apply.",
                503, rid, key="rulesSaveFailed")


class PhoenixAdminRulesView(PhoenixView):
    """GET /api/phoenix-mcp/admin/rules - every rule; DELETE removes them all."""

    url = "/api/phoenix-mcp/admin/rules"
    name = "api:phoenix-mcp:admin:rules"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        body = {**_rules_body(self.hass), "integration_names": await _integration_names(self.hass),
                "area_names": _area_names(self.hass)}
        return _ok(body, request_id=request["phoenix_mcp_rid"])

    @require_admin
    async def delete(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        try:
            prior = await data.rules.async_clear()
        except (RulesUnreadableError, RulesSaveError) as err:
            return _change_refused(err, rid)
        _audit_admin(self.hass, request, rid, request.path, deleted(
            rules=sum(len(level) for level in prior.values())))
        return _ok(_rules_body(self.hass), request_id=rid)


class PhoenixAdminRuleView(PhoenixView):
    """PUT/DELETE /api/phoenix-mcp/admin/rules/{level}/{key} - set or remove one rule."""

    url = "/api/phoenix-mcp/admin/rules/{level}/{key}"
    name = "api:phoenix-mcp:admin:rule"
    requires_auth = True

    @require_admin
    async def put(self, request: web.Request, level: str, key: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        if (refused := _key_error(level, key, rid, self.hass.data[DOMAIN].rules)) is not None:
            return refused
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        mode = body.get("mode")
        if not isinstance(mode, str) or mode not in RULE_MODES:
            return _err("invalid_request", "Choose Allow, Confirm, Read-Only, or Hide.", 400, rid, key="ruleModeInvalid")
        return await self._change(request, rid, level, key, mode)

    @require_admin
    async def delete(self, request: web.Request, level: str, key: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        if (refused := _key_error(level, key, rid, self.hass.data[DOMAIN].rules)) is not None:
            return refused
        return await self._change(request, rid, level, key, None)

    async def _change(self, request: web.Request, rid: str, level: str, key: str, mode: str | None) -> web.Response:
        data: PhoenixData = self.hass.data[DOMAIN]
        try:
            prior = await data.rules.async_set(self.hass, level, key, mode)
        except (RulesUnreadableError, RulesSaveError) as err:
            return _change_refused(err, rid)
        _audit_admin(self.hass, request, rid, request.path, changes(
            {"rule": prior}, {"rule": mode}, level=level, key=key))
        return _ok({"level": level, "key": key, "mode": mode}, request_id=rid)


class PhoenixAdminRuleEffectiveView(PhoenixView):
    """GET /api/phoenix-mcp/admin/rules-effective?entity_id=...|device_id=... - the rule that governs one."""

    url = "/api/phoenix-mcp/admin/rules-effective"
    name = "api:phoenix-mcp:admin:rules-effective"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        data: PhoenixData = self.hass.data[DOMAIN]
        if "device_id" in request.query:
            device_id = request.query["device_id"]
            if (refused := _validate_node_id("devices", device_id, rid)) is not None:
                return refused
            if dr.async_get(self.hass).async_get(device_id) is None:
                return _err("not_found", "Device not found.", 404, rid, key="deviceNotFound")
            rule = data.rules.effective_for_device(self.hass, device_id)
            above = data.rules.effective_for_device(self.hass, device_id, inherited=True)
            return _ok({"device_id": device_id, **_rule_fields(rule), "inherited": _rule_fields(above)},
                       request_id=rid)
        entity_id = request.query.get("entity_id", "").lower()
        if not _ENTITY_RE.match(entity_id):
            return _err("invalid_request", "Invalid entity ID format.", 400, rid, key="badEntityId")
        rule = data.rules.effective(self.hass, entity_id)
        above = data.rules.effective(self.hass, entity_id, inherited=True)
        return _ok({"entity_id": entity_id, **_rule_fields(rule), "inherited": _rule_fields(above)},
                   request_id=rid)
