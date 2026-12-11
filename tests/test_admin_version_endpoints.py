"""Tests for the admin version-history HTTP endpoints."""

from __future__ import annotations

import json
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER
from homeassistant.setup import async_setup_component
from homeassistant.util.dt import utcnow

from custom_components.phoenix_mcp.access_key_store import GlobalSettings
from custom_components.phoenix_mcp.edition import EDITION
from custom_components.phoenix_mcp.admin.changes import (
    PhoenixAdminVersionRestoreView, PhoenixAdminVersionsView, PhoenixAdminVersionView,
)
from custom_components.phoenix_mcp.const import VERSION_STORAGE_VERSION
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.version_store import VersionRecord, VersionStore
from custom_components.phoenix_mcp.ws_dispatch import async_save_lovelace_config
from tests.runtime_fixtures import patch_readers, prepare_admin_hass


def _data() -> PhoenixData:
    return PhoenixData(
        store=MagicMock(), rate_limiter=MagicMock(), audit=MagicMock(), versions=VersionStore(),
    )


def _request(query: dict | None = None) -> MagicMock:
    user = MagicMock()
    user.is_admin = True
    user.id = "admin-user"
    state = {KEY_HASS_USER: user, KEY_AUTHENTICATED: True, "phoenix_mcp_rid": "test-rid"}
    req = MagicMock()
    req.query = query or {}
    req.__getitem__ = MagicMock(side_effect=lambda k: state.get(k))
    req.get = MagicMock(side_effect=lambda k, d=None: state.get(k, d))
    return req


def _body(resp) -> dict:
    return json.loads(resp.body)


async def _seed(data: PhoenixData):
    """Create then edit one automation; return the edit record."""
    await data.versions.record(
        resource_type="automation", resource_id="aid1", action="create",
        before=None, after={"alias": "A"}, alias="A", access_key_name="agent")
    return await data.versions.record(
        resource_type="automation", resource_id="aid1", action="edit",
        before={"alias": "A"}, after={"alias": "B"}, alias="B", access_key_name="agent")


DEVICE_YAML = (
    'esphome:\n  name: dev\n'
    'api:\n  encryption:\n    key: "REALKEY123456="\n'
    'ota:\n  - platform: esphome\n    password: "Kx9fQ2mVb7"\n'
)


async def _seed_esphome(data: PhoenixData, before: str | None, after: str | None):
    """Device YAML history as an upgraded install holds it: loaded from storage, never recorded anew."""
    stored = VersionRecord(
        id=uuid.uuid4().hex, resource_type="esphome_yaml", resource_id="dev.yaml",
        alias="dev.yaml", action="edit",
        before=None if before is None else {"content": before},
        after=None if after is None else {"content": after},
        access_key_id=None, access_key_name="agent", request_id=None,
        approved_by_user_id=None, timestamp=utcnow().isoformat(),
    )
    store = MagicMock()
    store.async_load = AsyncMock(return_value={
        "version": VERSION_STORAGE_VERSION, "versions": [stored.to_dict()]})
    store.async_save = AsyncMock()
    data.versions = VersionStore(store)
    await data.versions.async_load()
    return data.versions.get(stored.id)


class TestVersionDetailEsphome:
    """Version detail serves ESPHome history as written.

    Only an administrator opens Changes and no agent reads a stored version, so the device
    file's credentials show as they are; the stored record stays as it was loaded.
    """

    @pytest.mark.asyncio
    async def test_credentials_show_as_written_on_both_sides(self, hass):
        data = _data()
        rec = await _seed_esphome(data, DEVICE_YAML, DEVICE_YAML.replace("Kx9fQ2mVb7", "Zz1yTt8wQq"))
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, data)
        with patch_readers("custom_components.phoenix_mcp.tools.esphome._read_esphome_secrets",
                   return_value=(set(), set())):
            body = _body(await view.get(_request(), version_id=rec.id))

        for side in ("before", "after"):
            assert "REALKEY123456=" in body[side]["content"]
        assert "Kx9fQ2mVb7" in body["before"]["content"]
        assert "Zz1yTt8wQq" in body["after"]["content"]
        # Everything that is not a credential still reads normally.
        assert "name: dev" in body["after"]["content"]

    @pytest.mark.asyncio
    async def test_the_stored_snapshot_is_left_raw(self, hass):
        data = _data()
        rec = await _seed_esphome(data, DEVICE_YAML, DEVICE_YAML)
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, data)
        with patch_readers("custom_components.phoenix_mcp.tools.esphome._read_esphome_secrets",
                   return_value=(set(), set())):
            await view.get(_request(), version_id=rec.id)

        assert data.versions.get(rec.id).after["content"] == DEVICE_YAML

    @pytest.mark.asyncio
    async def test_unparseable_content_shows_as_written(self, hass):
        # Nothing is masked, so a file that does not parse needs no special case.
        data = _data()
        rec = await _seed_esphome(data, None, "api:\n  key: [unclosed\n")
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, data)
        with patch_readers("custom_components.phoenix_mcp.tools.esphome._read_esphome_secrets",
                   return_value=(set(), set())):
            body = _body(await view.get(_request(), version_id=rec.id))

        assert body["after"]["content"] == "api:\n  key: [unclosed\n"

    @pytest.mark.asyncio
    async def test_other_resource_types_are_untouched(self, hass):
        data = _data()
        rec = await _seed(data)
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, data)
        body = _body(await view.get(_request(), version_id=rec.id))

        assert body["after"] == {"alias": "B"}


class TestVersionRestoreErrorDetail:
    """The restore endpoint relays the executor's own refusal reason.

    A fixed string would hide a precise, actionable failure, and this admin-only
    surface sits behind an HA session, so there is no caller to keep in the dark.
    """

    @staticmethod
    def _post_request() -> MagicMock:
        req = _request()
        req.content_length = 0
        req.content = MagicMock()
        req.content.read = AsyncMock(side_effect=[b"", b""])
        return req

    @pytest.mark.asyncio
    async def test_the_executors_own_reason_is_relayed(self, hass):
        data = _data()
        rec = await _seed(data)
        view = PhoenixAdminVersionRestoreView()
        view.hass = prepare_admin_hass(hass, data)

        failure = ({"content": [{"type": "text", "text": (
                        "This automation is defined in hand-written YAML (packages/lights.yaml).")}],
                    "isError": True}, "invalid_request", "automation:aid1")
        with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version",
                   AsyncMock(return_value=failure)):
            resp = await view.post(self._post_request(), version_id=rec.id)

        assert resp.status == 400
        assert "packages/lights.yaml" in _body(resp)["message"]

    @pytest.mark.asyncio
    @pytest.mark.skipif("esphome_yaml" in EDITION.versioned_resource_types, reason="the edition restores device YAML")
    async def test_a_device_yaml_version_is_refused_with_its_reason(self, hass):
        # Device YAML history is readable for copying by hand; the real restore path
        # refuses it, and the endpoint shows that reason instead of a generic failure.
        data = _data()
        rec = await _seed_esphome(data, DEVICE_YAML, DEVICE_YAML.replace("Kx9fQ2mVb7", "Zz1yTt8wQq"))
        view = PhoenixAdminVersionRestoreView()
        view.hass = prepare_admin_hass(hass, data)

        resp = await view.post(self._post_request(), version_id=rec.id)

        assert resp.status == 400
        assert _body(resp)["message"].startswith(
            "This version holds configuration file text, which Phoenix does not write back."
        )
        assert [v.id for v in data.versions.list_for("esphome_yaml", "dev.yaml")] == [rec.id]


class TestVersionsList:
    @pytest.mark.asyncio
    async def test_lists_newest_first_as_summaries(self, hass):
        data = _data()
        await _seed(data)
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, data)
        resp = await view.get(_request({"resource_type": "automation", "resource_id": "aid1"}))
        assert resp.status == 200
        body = _body(resp)
        assert body["total"] == 2
        assert [v["action"] for v in body["versions"]] == ["edit", "create"]
        first = body["versions"][0]
        # summary omits the full configs but flags their presence
        assert "before" not in first and "after" not in first
        assert first["has_before"] is True and first["has_after"] is True
        assert first["alias"] == "B"

    @pytest.mark.asyncio
    async def test_missing_params_returns_400(self, hass):
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, _data())
        resp = await view.get(_request({"resource_type": "automation"}))
        assert resp.status == 400

    @pytest.mark.asyncio
    async def test_unknown_resource_returns_empty(self, hass):
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, _data())
        resp = await view.get(_request({"resource_type": "automation", "resource_id": "nope"}))
        assert resp.status == 200
        assert _body(resp)["total"] == 0

    @pytest.mark.asyncio
    async def test_recent_feed_when_no_params(self, hass):
        data = _data()
        await _seed(data)  # two automation versions
        await data.versions.record(
            resource_type="script", resource_id="s1", action="create",
            before=None, after={"alias": "S"}, alias="S", access_key_name="agent")
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, data)
        resp = await view.get(_request())  # neither param: global recent feed
        assert resp.status == 200
        body = _body(resp)
        assert body["total"] == 3
        assert body["resource_type"] is None
        assert body["versions"][0]["resource_type"] == "script"  # newest first

    @pytest.mark.asyncio
    async def test_recent_feed_total_reflects_full_count_not_just_the_page(self, hass):
        """total is the true count across all resources, not len(page).

        Otherwise the panel's Load More button could never appear.
        """
        data = _data()
        await _seed(data)  # two automation versions
        await data.versions.record(
            resource_type="script", resource_id="s1", action="create",
            before=None, after={"alias": "S"}, alias="S", access_key_name="agent")
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, data)
        resp = await view.get(_request({"limit": "1"}))
        assert resp.status == 200
        body = _body(resp)
        assert len(body["versions"]) == 1
        assert body["total"] == 3

    @pytest.mark.asyncio
    async def test_recent_feed_offset_pages_through(self, hass):
        data = _data()
        await _seed(data)  # two automation versions
        await data.versions.record(
            resource_type="script", resource_id="s1", action="create",
            before=None, after={"alias": "S"}, alias="S", access_key_name="agent")
        view = PhoenixAdminVersionsView()
        view.hass = prepare_admin_hass(hass, data)
        page1 = _body(await view.get(_request({"limit": "1", "offset": "0"})))
        page2 = _body(await view.get(_request({"limit": "1", "offset": "1"})))
        assert page1["versions"][0]["resource_type"] == "script"
        assert page2["versions"][0]["action"] == "edit"


class TestVersionDetail:
    @pytest.mark.asyncio
    async def test_returns_full_before_after(self, hass):
        data = _data()
        rec = await _seed(data)
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, data)
        resp = await view.get(_request(), version_id=rec.id)
        assert resp.status == 200
        body = _body(resp)
        assert body["id"] == rec.id
        assert body["before"] == {"alias": "A"}
        assert body["after"] == {"alias": "B"}

    @pytest.mark.asyncio
    async def test_not_found_returns_404(self, hass):
        view = PhoenixAdminVersionView()
        view.hass = prepare_admin_hass(hass, _data())
        resp = await view.get(_request(), version_id="does-not-exist")
        assert resp.status == 404


async def test_restore_audit_keeps_admin_actor_and_opaque_source_identity(hass):
    from custom_components.phoenix_mcp.audit import AuditLog
    from custom_components.phoenix_mcp.access_key_store import GlobalSettings

    data = _data()
    data.audit = AuditLog()
    data.store.get_settings.return_value = GlobalSettings(log_allowed=True)
    record = await data.versions.record(
        resource_type="automation", resource_id="fixture", action="edit",
        before={"alias": "Before"}, after={"alias": "After"},
        access_key_id="source-identity", access_key_name="source",
    )
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    req = _request()
    req.content_length = 0
    req.content.read = AsyncMock(side_effect=[b"", b""])
    result = ({"content": [{"type": "text", "text": "restored"}]}, "allowed", "fixture")
    with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", AsyncMock(return_value=result)):
        response = await view.post(req, version_id=record.id)
    assert response.status == 200
    entry = data.audit.query(limit=1)[0].to_dict()
    assert entry["access_key_id"] == "admin"
    assert entry["ha_user_id"] == "admin-user"
    assert entry["originating_access_key_id"] == "source-identity"
    assert json.loads(entry["payload"]) == {"action": "restore", "target": {
        "id": record.id, "resource_type": "automation", "resource_id": "fixture"}, "side": None}


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "expected"), [("partial", 409), ("unknown", 409), ("verified", 200)])
async def test_a_restore_whose_readback_is_unverified_is_not_reported_as_restored(hass, status, expected):
    """Executors report a dispatched restore with a mismatched readback as a successful tool result."""
    data = _data()
    rec = await _seed(data)
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    req = _request()
    req.content_length = 0
    req.content = MagicMock()
    req.content.read = AsyncMock(side_effect=[b"", b""])
    body = {"status": status, "recovery_id": "r1", "message": "readback differs; do not retry automatically."}
    result = ({"content": [{"type": "text", "text": json.dumps(body)}]}, "allowed", "energy:preferences")
    with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", AsyncMock(return_value=result)):
        resp = await view.post(req, version_id=rec.id)
    assert resp.status == expected
    if expected == 409:
        assert _body(resp)["message_key"] == "adminError.restoreUnverified"
        assert "restored" not in _body(resp)
    else:
        assert _body(resp)["restored"] is True


def _restore_request(body: bytes = b"") -> MagicMock:
    req = _request()
    req.content_length = len(body)
    req.content = MagicMock()
    req.content.read = AsyncMock(side_effect=[body, b""])
    return req


@pytest.mark.asyncio
async def test_a_recreated_helper_whose_readback_differs_is_unverified_not_raw_json(hass):
    """The helper recreate reports a mismatch as an error result; the panel gets restoreUnverified."""
    data = _data()
    rec = await _seed(data)
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    partial = json.dumps({"status": "partial", "recovery_id": "r1", "replacement_helper_id": "h1", "retry_safe": False})
    for text in (partial, "Helper restoration was not verified. Inspect configuration recovery before retrying."):
        result = ({"content": [{"type": "text", "text": text}], "isError": True}, "invalid_request", "helper:x")
        with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", AsyncMock(return_value=result)):
            resp = await view.post(_restore_request(), version_id=rec.id)
        assert resp.status == 409
        assert _body(resp)["message_key"] == "adminError.restoreUnverified"


async def test_a_recovery_refusal_in_plain_text_is_translated_too(hass, hass_admin_user):
    """A dashboard restore answers in plain text, where a helper's answers in JSON."""
    assert await async_setup_component(hass, "lovelace", {"lovelace": {}})
    data = _data()
    data.store.get_settings.return_value = GlobalSettings()
    layout = {"views": [{"title": "Home"}]}
    await async_save_lovelace_config(hass, None, layout)
    rec = await data.versions.record(
        resource_type="dashboard", resource_id="lovelace", action="edit", before={"views": []}, after=layout)
    rid = await data.config_recovery.begin("dashboard_layout:lovelace", "set_dashboard_config", "agent", None)
    await data.config_recovery.mark(rid, "unknown")
    data.config_recovery.leave(rid)
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    resp = await view.post(_restore_request(b'{"side": "before"}'), version_id=rec.id)
    assert resp.status == 400
    assert _body(resp)["message_key"] == "adminError.recoveryResolveInApprovals"


async def test_other_plain_text_stays_the_tools_own_report(hass):
    data = _data()
    rec = await _seed(data)
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    result = ({"content": [{"type": "text", "text": "Automation not found."}], "isError": True}, "not_found", "x")
    with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", AsyncMock(return_value=result)):
        resp = await view.post(_restore_request(), version_id=rec.id)
    assert _body(resp)["message_key"] == "adminError.restoreToolReported"


@pytest.mark.asyncio
async def test_restore_refuses_when_the_item_changed_after_it_was_chosen(hass):
    """The stale check holds on the server too, not only in the panel."""
    data = _data()
    rec = await _seed(data)
    view = PhoenixAdminVersionRestoreView()
    view.hass = prepare_admin_hass(hass, data)
    restore = AsyncMock(return_value=({"content": [{"type": "text", "text": "restored"}]}, "allowed", "automation:aid1"))
    with patch("custom_components.phoenix_mcp.admin.changes.async_restore_version", restore):
        # The newest change the caller saw was the create, but the edit came after it.
        older = data.versions.list_for("automation", "aid1")[1].id
        stale = await view.post(_restore_request(json.dumps({"side": "before", "expected_latest_id": older}).encode()), version_id=rec.id)
        assert stale.status == 409
        assert _body(stale)["error"] == "stale_version"
        assert _body(stale)["message_key"] == "adminError.restoreStale"
        restore.assert_not_awaited()
        bad = await view.post(_restore_request(b'{"expected_latest_id": 5}'), version_id=rec.id)
        assert bad.status == 400
        fresh = await view.post(_restore_request(json.dumps({"side": "before", "expected_latest_id": rec.id}).encode()), version_id=rec.id)
        assert fresh.status == 200
        restore.assert_awaited_once()


@pytest.mark.asyncio
async def test_restore_refusals_name_the_sides_restore_would_refuse(hass):
    """Changes is told up front which sides the server refuses, and why."""
    from homeassistant.helpers import entity_registry as er
    from custom_components.phoenix_mcp.tools.restore import restore_refusal

    store = VersionStore()
    tagged = await store.record(resource_type="automation", resource_id="a", action="edit",
                                before={"alias": "A", "action": "!secret x"}, after={"alias": "A"})
    audit = await store.record(resource_type="device", resource_id="d", action="edit",
                               before={"restorable": False}, after={"name": "D"})
    template = await store.record(resource_type="config_entry", resource_id="e", action="edit",
                                  before={"snapshot_type": "template_helper", "ha_version": "1900.1.0"}, after=None)
    gone = await store.record(resource_type="entity", resource_id="light.gone", action="edit",
                              before={"entity_id": "light.gone"}, after={"entity_id": "light.gone2"})
    kept = er.async_get(hass).async_get_or_create("light", "test", "kept", suggested_object_id="kept")
    present = await store.record(resource_type="entity", resource_id=kept.entity_id, action="edit",
                                 before={"entity_id": kept.entity_id}, after={"entity_id": kept.entity_id})

    assert [restore_refusal(tagged, s, hass) for s in ("before", "after")] == ["yaml_tags", None]
    assert [restore_refusal(audit, s, hass) for s in ("before", "after")] == ["audit_only", None]
    assert [restore_refusal(template, s, hass) for s in ("before", "after")] == ["template_incompatible", None]
    assert restore_refusal(gone, "before", hass) == "entity_missing"
    assert restore_refusal(present, "before", hass) is None


@pytest.mark.asyncio
async def test_a_dashboard_version_names_the_active_content_restore_would_add(hass):
    """The administrator reviews the restore, so the read warns instead of asking for an approval."""
    data = _data()
    template = {"type": "markdown", "content": "{{ states('lock.front') }}"}
    plain = {"views": [{"cards": [{"type": "markdown", "content": "Plain"}]}]}
    rec = await data.versions.record(
        resource_type="dashboard", resource_id="lovelace", action="edit",
        before={"views": [{"cards": [template, {"type": "custom:button-card"}]}]}, after=plain)
    view = PhoenixAdminVersionView()
    view.hass = prepare_admin_hass(hass, data)
    with patch_readers("custom_components.phoenix_mcp.tools.restore.async_get_lovelace_config",
                       AsyncMock(return_value=plain)) as read:
        body = _body(await view.get(_request(), version_id=rec.id))
    read.assert_awaited_once_with(view.hass, None, storage_only=True)
    assert body["restore_active_content"] == {"before": ["custom:button-card", "{{ }}"], "after": []}
    # Content the current layout already holds adds no reach.
    with patch_readers("custom_components.phoenix_mcp.tools.restore.async_get_lovelace_config",
                       AsyncMock(return_value=rec.before)):
        body = _body(await view.get(_request(), version_id=rec.id))
    assert body["restore_active_content"] == {"before": [], "after": []}


async def test_other_versions_carry_no_active_content_warning(hass):
    data = _data()
    rec = await _seed(data)
    view = PhoenixAdminVersionView()
    view.hass = prepare_admin_hass(hass, data)
    assert "restore_active_content" not in _body(await view.get(_request(), version_id=rec.id))


async def test_a_version_reads_with_its_restore_refusals(hass):
    data = _data()
    await data.versions.record(resource_type="automation", resource_id="a", action="create",
                               before=None, after={"alias": "A"})
    rec = await data.versions.record(resource_type="automation", resource_id="a", action="edit",
                                     before={"alias": "A", "action": "!include x.yaml"}, after={"alias": "B"})
    view = PhoenixAdminVersionView()
    view.hass = prepare_admin_hass(hass, data)
    body = _body(await view.get(_request(), version_id=rec.id))
    assert body["restore_refusals"] == {"before": "yaml_tags", "after": None}
