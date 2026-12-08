"""Admin views for global rules: list them, set or remove one, clear all, and read an entity's rule."""

from __future__ import annotations

from aiohttp import web
from homeassistant.core import HomeAssistant

from ..const import DOMAIN, RULE_LEVELS, RULE_MODES
from ..data import PhoenixData
from ..rules import RulesSaveError, RulesUnreadableError
from ..view_base import PhoenixView, _err
from .audit_payload import changes, deleted
from .common import _DOMAIN_RE, _ENTITY_RE, _audit_admin, _ok, _read_body, _validate_node_id, require_admin

# The id each level's route segment names, checked before anything is stored.
_LEVEL_ID_CHECK = {"entities": "entities", "devices": "devices", "areas": "areas",
                   "integrations": "domains", "domains": "domains"}


def _rules_body(hass: HomeAssistant) -> dict:
    rules = hass.data[DOMAIN].rules
    return {"rules": rules.admin_table(hass), "unreadable": rules.unreadable}


def _key_error(level: str, key: str, rid: str) -> web.Response | None:
    """Refuse an unknown level or a malformed id for it."""
    if level not in RULE_LEVELS:
        return _err("invalid_request", "Unknown rule level.", 400, rid, key="ruleLevelInvalid")
    if level == "integrations" and not _DOMAIN_RE.match(key):
        return _err("invalid_request", "Invalid integration name.", 400, rid, key="integrationNameInvalid")
    if level == "entities" and not _ENTITY_RE.match(key.lower()):
        return _err("invalid_request", "Invalid entity ID format.", 400, rid, key="badEntityId")
    return _validate_node_id(_LEVEL_ID_CHECK[level], key if level != "entities" else key.lower(), rid)


def _change_refused(err: Exception, rid: str) -> web.Response:
    if isinstance(err, RulesUnreadableError):
        return _err("service_unavailable", str(err), 503, rid, key="rulesUnreadable")
    return _err("service_unavailable", "The rule could not be saved, so the previous rules still apply.",
                503, rid, key="rulesSaveFailed")


class PhoenixAdminRulesView(PhoenixView):
    """GET /api/phoenix-mcp/admin/rules - every rule; DELETE removes them all."""

    url = "/api/phoenix-mcp/admin/rules"
    name = "api:phoenix-mcp:admin:rules"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        return _ok(_rules_body(self.hass), request_id=request["phoenix_mcp_rid"])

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
        if (refused := _key_error(level, key, rid)) is not None:
            return refused
        body = await _read_body(request, rid)
        if isinstance(body, web.Response):
            return body
        mode = body.get("mode")
        if mode not in RULE_MODES:
            return _err("invalid_request", "Choose Allow, Confirm, Read-Only or Hide.", 400, rid, key="ruleModeInvalid")
        return await self._change(request, rid, level, key, mode)

    @require_admin
    async def delete(self, request: web.Request, level: str, key: str) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        if (refused := _key_error(level, key, rid)) is not None:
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
    """GET /api/phoenix-mcp/admin/rules-effective?entity_id=... - the rule that governs one entity."""

    url = "/api/phoenix-mcp/admin/rules-effective"
    name = "api:phoenix-mcp:admin:rules-effective"
    requires_auth = True

    @require_admin
    async def get(self, request: web.Request) -> web.Response:
        rid = request["phoenix_mcp_rid"]
        entity_id = request.query.get("entity_id", "").lower()
        if not _ENTITY_RE.match(entity_id):
            return _err("invalid_request", "Invalid entity ID format.", 400, rid, key="badEntityId")
        data: PhoenixData = self.hass.data[DOMAIN]
        rule = data.rules.effective(self.hass, entity_id)
        return _ok({"entity_id": entity_id, "mode": rule.mode, "level": rule.level, "key": rule.key},
                   request_id=rid)
