"""Tests for the MESA profile admin HTTP endpoints."""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.phoenix_mcp.admin.mesa import (
    PhoenixAdminMesaAreasView, PhoenixAdminMesaAreaView, PhoenixAdminMesaDefaultsView,
    PhoenixAdminMesaDevicesView, PhoenixAdminMesaDeviceOptionsView, PhoenixAdminMesaDeviceView,
    PhoenixAdminMesaDomainsView, PhoenixAdminMesaDomainView, PhoenixAdminMesaIntegrationsView,
    PhoenixAdminMesaIntegrationView, PhoenixAdminMesaIntegrationOptionsView, PhoenixAdminMesaIssuesView,
    PhoenixAdminMesaOrphansClearView, PhoenixAdminMesaProfilesView, PhoenixAdminMesaProfileView,
    PhoenixAdminMesaVocabularyView,
)
from custom_components.phoenix_mcp.admin.common import _read_body
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import ADMIN_BODY_READ_TIMEOUT_SECONDS, DOMAIN
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.mesa import async_setup_mesa
from custom_components.phoenix_mcp.provider_constants import AGENT_CHAT_REQUEST_BODY_BYTES
from custom_components.phoenix_mcp.rate_limiter import RateLimiter
from custom_components.phoenix_mcp.access_key_store import GlobalSettings, AccessKeyStore
from tests.runtime_fixtures import mesa_admin_request as _admin_request


async def _setup(hass: HomeAssistant, mesa_mode: str = "advisory") -> PhoenixData:
    runtime = await async_setup_mesa(hass, mesa_mode)
    store = MagicMock(spec=AccessKeyStore)
    store.get_settings = MagicMock(return_value=GlobalSettings(mesa_mode=mesa_mode))
    audit = MagicMock(spec=AuditLog)
    audit.record = MagicMock()
    data = PhoenixData(
        store=store, rate_limiter=MagicMock(spec=RateLimiter),
        audit=audit, mesa=runtime,
    )
    hass.data[DOMAIN] = data
    return data


def _body(resp) -> dict:
    return json.loads(resp.text)


class _ChunkedContent:
    """Small request-body fake that behaves like a streaming aiohttp reader."""

    def __init__(self, chunks: list[bytes]) -> None:
        self._chunks = chunks

    async def read(self, _limit: int) -> bytes:
        if not self._chunks:
            return b""
        return self._chunks.pop(0)

    def at_eof(self) -> bool:
        return not self._chunks


@pytest.mark.asyncio
async def test_admin_json_body_reader_drains_partial_stream() -> None:
    payload = {
        "archive": {
            "mesa_export": {
                "format_version": "1.0",
                "entities": {
                    "light.kitchen": {
                        "semantic_profile": {
                            "operational_boundaries": {"control_mode": "confirm"}
                        }
                    }
                },
            }
        },
        "on_conflict": "skip",
    }
    raw = json.dumps(payload).encode()
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw[:17], raw[17:73], raw[73:]])

    assert await _read_body(request, "rid") == payload


@pytest.mark.parametrize("raw", [
    b'{"notes": "x\\ud800"}',
    b'{"x\\ud800": 1}',
    b'{"list": [{"deep": "\\udc00"}]}',
    b'\xef\xbb\xbf{"notes": "bom"}',
    '{"notes": "hello"}'.encode("utf-16"),
    '{"notes": "hello"}'.encode("utf-16-le"),
    b'{"notes": "\xff"}',
    b'{"number": NaN}',
    b'{"number": 1e999}',
])
async def test_a_body_outside_strict_json_is_the_ordinary_bad_json_refusal(raw):
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw])

    response = await _read_body(request, "rid")

    assert response.status == 400
    assert json.loads(response.text)["message_key"] == "adminError.badJson"


async def test_a_paired_surrogate_escape_is_one_character():
    raw = b'{"notes": "\\ud83d\\ude00 caf\xc3\xa9"}'
    request = MagicMock()
    request.content_length = len(raw)
    request.content = _ChunkedContent([raw])

    assert await _read_body(request, "rid") == {"notes": "\U0001f600 caf\u00e9"}


class _StalledContent(_ChunkedContent):
    """A body whose client stops sending after its chunks."""

    async def read(self, limit: int) -> bytes:
        if not self._chunks:
            await asyncio.Event().wait()
        return await super().read(limit)

    def at_eof(self) -> bool:
        return False


@pytest.mark.asyncio
async def test_a_body_that_stops_arriving_is_the_ordinary_unreadable_refusal():
    request = MagicMock()
    request.content_length = None
    request.content = _StalledContent([b"{"])

    with patch("custom_components.phoenix_mcp.admin.common.ADMIN_BODY_READ_TIMEOUT_SECONDS", 0.01):
        async with asyncio.timeout(5):
            response = await _read_body(request, "rid")

    assert response.status == 400
    assert json.loads(response.text)["message_key"] == "adminError.bodyUnreadable"


def test_the_admin_body_bound_leaves_room_for_a_full_chat_upload():
    """A largest chat body fits at about half a megabit, a slow home upload."""
    assert AGENT_CHAT_REQUEST_BODY_BYTES * 8 / ADMIN_BODY_READ_TIMEOUT_SECONDS <= 500_000


@pytest.mark.asyncio
async def test_put_then_get_profile(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass

    put_body = json.dumps({
        "semantic_profile": {
            "semantic_tags": ["lighting.ambient"],
            "operational_boundaries": {"control_mode": "autonomous"},
        }
    }).encode()
    resp = await view.put(_admin_request(body=put_body), entity_id="light.kitchen")
    assert resp.status == 200
    assert _body(resp)["entity_id"] == "light.kitchen"

    get_resp = await view.get(_admin_request(), entity_id="light.kitchen")
    out = _body(get_resp)
    assert out["stored"] is not None
    assert out["effective"]["semantic_profile"]["operational_boundaries"]["control_mode"] == "autonomous"
    assert "explanation" in out


@pytest.mark.asyncio
async def test_put_invalid_profile_rejected(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    # control_mode 'yolo' is not a valid enum value.
    bad = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "yolo"}}}).encode()
    resp = await view.put(_admin_request(body=bad), entity_id="light.kitchen")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_put_rejects_noncanonical_tag(hass: HomeAssistant):
    # Canonical-only tag entry is enforced server-side (not just in the UI):
    # a malformed/non-namespaced tag is rejected by mesa-core validation.
    await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    bad = json.dumps({"semantic_profile": {"semantic_tags": ["notdotted"]}}).encode()
    resp = await view.put(_admin_request(body=bad), entity_id="light.kitchen")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_put_stamps_user_origin(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    put_body = json.dumps({"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}).encode()
    await view.put(_admin_request(body=put_body), entity_id="light.kitchen")
    stored = data.mesa.store.get("light.kitchen")
    assert stored.metadata.source.value == "user"


@pytest.mark.asyncio
async def test_delete_profile(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    put_body = json.dumps({"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}).encode()
    await view.put(_admin_request(body=put_body), entity_id="light.kitchen")
    resp = await view.delete(_admin_request(), entity_id="light.kitchen")
    assert resp.status == 200
    assert data.mesa.store.get("light.kitchen") is None


@pytest.mark.asyncio
async def test_list_profiles(hass: HomeAssistant):
    await _setup(hass)
    view_one = PhoenixAdminMesaProfileView()
    view_one.hass = hass
    for eid in ("light.a", "light.b"):
        body = json.dumps({"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}).encode()
        await view_one.put(_admin_request(body=body), entity_id=eid)

    view = PhoenixAdminMesaProfilesView()
    view.hass = hass
    resp = await view.get(_admin_request())
    out = _body(resp)
    assert out["total_matched"] == 2
    assert {p["entity_id"] for p in out["profiles"]} == {"light.a", "light.b"}


@pytest.mark.asyncio
async def test_list_domain_profiles(hass: HomeAssistant):
    await _setup(hass)
    one = PhoenixAdminMesaDomainView()
    one.hass = hass
    for domain in ("lock", "cover"):
        body = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}}).encode()
        await one.put(_admin_request(body=body), domain=domain)

    view = PhoenixAdminMesaDomainsView()
    view.hass = hass
    out = _body(await view.get(_admin_request()))
    assert {d["domain"] for d in out["domains"]} == {"lock", "cover"}
    assert all("document" in d for d in out["domains"])


@pytest.mark.asyncio
async def test_list_area_profiles_empty(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaAreasView()
    view.hass = hass
    out = _body(await view.get(_admin_request()))
    assert out["areas"] == []


@pytest.mark.asyncio
async def test_list_area_profiles(hass: HomeAssistant):
    await _setup(hass)
    one = PhoenixAdminMesaAreaView()
    one.hass = hass
    body = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "read_only"}}}).encode()
    await one.put(_admin_request(body=body), area_id="bedroom")

    view = PhoenixAdminMesaAreasView()
    view.hass = hass
    out = _body(await view.get(_admin_request()))
    assert [a["area_id"] for a in out["areas"]] == ["bedroom"]


@pytest.mark.asyncio
async def test_vocabulary_returns_canonical_tags(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaVocabularyView()
    view.hass = hass
    out = _body(await view.get(_admin_request()))
    assert "lighting.ambient" in out["canonical_tags"]
    assert "security.camera" in out["canonical_tags"]
    assert "lighting" in out["canonical_roots"]
    # Sorted for stable autocomplete ordering.
    assert out["canonical_tags"] == sorted(out["canonical_tags"])


@pytest.mark.asyncio
async def test_defaults_round_trip(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaDefaultsView()
    view.hass = hass
    body = json.dumps({"deployment_defaults": {"default_control_mode": "confirm"}}).encode()
    put_resp = await view.put(_admin_request(body=body))
    assert put_resp.status == 200

    get_resp = await view.get(_admin_request())
    out = _body(get_resp)
    assert out["deployment_defaults"]["deployment_defaults"]["default_control_mode"] == "confirm"


@pytest.mark.asyncio
@pytest.mark.parametrize("defaults", [
    {"bogus": 1},
    {"triggers_automations_domains": "light"},
    {"domain_overrides": {"light": "confirm"}},
])
async def test_defaults_put_rejected_by_mesa_core_is_a_400(hass: HomeAssistant, defaults):
    """Defaults mesa-core refuses answer 400 deploymentDefaultsInvalid and leave the stored defaults unchanged."""
    data = await _setup(hass)
    view = PhoenixAdminMesaDefaultsView()
    view.hass = hass
    valid = json.dumps({"deployment_defaults": {"default_control_mode": "confirm"}}).encode()
    assert (await view.put(_admin_request(body=valid))).status == 200
    before = data.mesa.store.get_deployment_defaults()
    assert before is not None

    resp = await view.put(_admin_request(body=json.dumps({"deployment_defaults": defaults}).encode()))

    assert resp.status == 400, resp.text
    assert _body(resp)["message_key"] == "adminError.deploymentDefaultsInvalid"
    assert data.mesa.store.get_deployment_defaults() == before


@pytest.mark.asyncio
@pytest.mark.parametrize("entity_id", ["Light.Kitchen", "not-an-id", "light.kitchen\n"])
@pytest.mark.parametrize("method", ["get", "delete"])
async def test_profile_read_and_delete_refuse_a_noncanonical_entity_id(hass: HomeAssistant, entity_id, method):
    """Reading or deleting a profile by a non-canonical entity ID answers 400 badEntityId and touches no profile."""
    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    put_body = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}}).encode()
    assert (await view.put(_admin_request(body=put_body), entity_id="light.kitchen")).status == 200

    resp = await getattr(view, method)(_admin_request(), entity_id=entity_id)

    assert resp.status == 400, resp.text
    assert _body(resp)["message_key"] == "adminError.badEntityId"
    assert data.mesa.store.get("light.kitchen") is not None


@pytest.mark.asyncio
async def test_issues_endpoint_refresh(hass: HomeAssistant):
    await _setup(hass)
    # Profile declares triggers_automations: none, but an automation references it.
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    pbody = json.dumps({
        "semantic_profile": {"operational_boundaries": {"triggers_automations": "none"}}
    }).encode()
    await view.put(_admin_request(body=pbody), entity_id="input_boolean.guest_mode")

    with open(hass.config.path("automations.yaml"), "w", encoding="utf-8") as fh:
        fh.write(
            "- id: a1\n  trigger:\n    - platform: state\n"
            "      entity_id: input_boolean.guest_mode\n  action: []\n"
        )

    issues_view = PhoenixAdminMesaIssuesView()
    issues_view.hass = hass
    resp = await issues_view.get(_admin_request(query={"refresh": "1"}))
    out = _body(resp)
    assert any(i["entity_id"] == "input_boolean.guest_mode" for i in out["issues"])
    # Area and integration orphan lists are always present in the response shape.
    assert out["orphan_areas"] == []
    assert out["orphan_integrations"] == []


@pytest.mark.asyncio
async def test_endpoints_503_when_mesa_unavailable(hass: HomeAssistant):
    data = await _setup(hass)
    data.mesa = None
    view = PhoenixAdminMesaProfilesView()
    view.hass = hass
    resp = await view.get(_admin_request())
    assert resp.status == 503


@pytest.mark.asyncio
async def test_domain_profile_crud(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaDomainView()
    view.hass = hass

    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}
    }).encode()
    put_resp = await view.put(_admin_request(body=body), domain="lock")
    assert put_resp.status == 200
    assert data.mesa.store.get_domain_profile("lock") is not None

    get_resp = await view.get(_admin_request(), domain="lock")
    assert _body(get_resp)["stored"] is not None

    del_resp = await view.delete(_admin_request(), domain="lock")
    assert del_resp.status == 200
    assert data.mesa.store.get_domain_profile("lock") is None


@pytest.mark.asyncio
async def test_integration_profile_crud(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaIntegrationView()
    view.hass = hass

    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}
    }).encode()
    put_resp = await view.put(_admin_request(body=body), integration="hue")
    assert put_resp.status == 200
    assert data.mesa.store.get_integration_profile("hue") is not None

    get_resp = await view.get(_admin_request(), integration="hue")
    assert _body(get_resp)["stored"] is not None

    list_view = PhoenixAdminMesaIntegrationsView()
    list_view.hass = hass
    list_resp = await list_view.get(_admin_request())
    assert {i["integration"] for i in _body(list_resp)["integrations"]} == {"hue"}

    del_resp = await view.delete(_admin_request(), integration="hue")
    assert del_resp.status == 200
    assert data.mesa.store.get_integration_profile("hue") is None


@pytest.mark.asyncio
async def test_integration_options_lists_platforms_with_entities(hass: HomeAssistant):
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    reg.async_get_or_create("light", "hue", "u1", suggested_object_id="a")
    reg.async_get_or_create("sensor", "hue", "u2", suggested_object_id="b")  # same platform, so deduped
    reg.async_get_or_create("lock", "yale_access_bluetooth", "u3", suggested_object_id="c")
    await _setup(hass)

    view = PhoenixAdminMesaIntegrationOptionsView()
    view.hass = hass
    resp = await view.get(_admin_request())
    opts = _body(resp)["integrations"]
    assert {o["id"] for o in opts} == {"hue", "yale_access_bluetooth"}
    # Every option carries a label (friendly title, or the component id as fallback).
    assert all(o.get("name") for o in opts)


@pytest.mark.asyncio
async def test_integration_put_rejects_invalid_name(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaIntegrationView()
    view.hass = hass
    body = json.dumps({"semantic_profile": {}}).encode()
    resp = await view.put(_admin_request(body=body), integration="Not An Integration")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_domain_put_rejects_invalid_domain_name(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaDomainView()
    view.hass = hass
    body = json.dumps({"semantic_profile": {}}).encode()
    resp = await view.put(_admin_request(body=body), domain="Not A Domain")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_area_profile_crud(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaAreaView()
    view.hass = hass

    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}
    }).encode()
    put_resp = await view.put(_admin_request(body=body), area_id="bedroom")
    assert put_resp.status == 200
    assert data.mesa.store.get_area_profile("bedroom") is not None

    del_resp = await view.delete(_admin_request(), area_id="bedroom")
    assert del_resp.status == 200
    assert data.mesa.store.get_area_profile("bedroom") is None


@pytest.mark.asyncio
async def test_domain_delete_changes_entity_provenance(hass: HomeAssistant):
    # Deleting a domain profile falls entities back to the next inheritance level;
    # explain reflects the new provenance. Covers the wide-blast-radius case.
    data = await _setup(hass)
    domain_view = PhoenixAdminMesaDomainView()
    domain_view.hass = hass
    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}
    }).encode()
    await domain_view.put(_admin_request(body=body), domain="light")

    # An unprofiled light inherits confirm from the domain profile.
    before = data.mesa.store.get_effective("light.somewhere")
    assert before.operational_boundaries.control_mode.value == "confirm"

    await domain_view.delete(_admin_request(), domain="light")
    after = data.mesa.store.get_effective("light.somewhere")
    # Falls back to the built-in light baseline (autonomous).
    assert after.operational_boundaries.control_mode.value == "autonomous"


@pytest.mark.asyncio
async def test_orphans_clear_deletes_all_orphan_profiles(hass: HomeAssistant):
    data = await _setup(hass)
    runtime = data.mesa
    body = json.dumps(
        {"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}}
    ).encode()

    # Seed one orphan of each kind: a stored profile whose target does not exist.
    ev = PhoenixAdminMesaProfileView()
    ev.hass = hass
    av = PhoenixAdminMesaAreaView()
    av.hass = hass
    iv = PhoenixAdminMesaIntegrationView()
    iv.hass = hass
    await ev.put(_admin_request(body=body), entity_id="input_boolean.ghost_clear")
    await av.put(_admin_request(body=body), area_id="ghost_area_clear")
    await iv.put(_admin_request(body=body), integration="ghost_integration_clear")

    assert runtime.store.get("input_boolean.ghost_clear") is not None
    assert runtime.store.get_area_profile("ghost_area_clear") is not None
    assert runtime.store.get_integration_profile("ghost_integration_clear") is not None

    clear = PhoenixAdminMesaOrphansClearView()
    clear.hass = hass
    resp = await clear.post(_admin_request())
    assert resp.status == 200
    out = _body(resp)
    assert out["count"] == 3
    assert "input_boolean.ghost_clear" in out["deleted"]["entities"]
    assert "ghost_area_clear" in out["deleted"]["areas"]
    assert "ghost_integration_clear" in out["deleted"]["integrations"]

    # Profiles are gone and the orphan lists are empty.
    assert runtime.store.get("input_boolean.ghost_clear") is None
    assert runtime.store.get_area_profile("ghost_area_clear") is None
    assert runtime.store.get_integration_profile("ghost_integration_clear") is None
    assert list(runtime.orphans) == []
    assert list(runtime.orphan_areas) == []
    assert list(runtime.orphan_integrations) == []


@pytest.mark.asyncio
async def test_orphans_clear_no_orphans_returns_zero(hass: HomeAssistant):
    await _setup(hass)
    clear = PhoenixAdminMesaOrphansClearView()
    clear.hass = hass
    resp = await clear.post(_admin_request())
    assert resp.status == 200
    out = _body(resp)
    assert out["count"] == 0
    assert out["deleted"] == {"entities": [], "devices": [], "areas": [], "integrations": []}


@pytest.mark.asyncio
async def test_orphans_clear_503_when_mesa_unavailable(hass: HomeAssistant):
    data = await _setup(hass)
    data.mesa = None
    clear = PhoenixAdminMesaOrphansClearView()
    clear.hass = hass
    resp = await clear.post(_admin_request())
    assert resp.status == 503


# ---------------------------------------------------------------------------
# Profile suggestions (issues extension + dismiss/restore endpoints)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_issues_response_carries_suggestion_keys(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaIssuesView()
    view.hass = hass

    resp = await view.get(_admin_request())
    out = _body(resp)
    assert out["suggestions"] == []
    assert out["dismissed_suggestions"] == []


@pytest.mark.asyncio
async def test_issues_refresh_computes_suggestions(hass: HomeAssistant):
    await _setup(hass)
    hass.states.async_set("lock.front", "locked")
    view = PhoenixAdminMesaIssuesView()
    view.hass = hass

    resp = await view.get(_admin_request(query={"refresh": "1"}))
    out = _body(resp)
    keys = [s["key"] for s in out["suggestions"]]
    assert "naked_risky:entity:lock.front" in keys
    row = next(s for s in out["suggestions"] if s["key"] == "naked_risky:entity:lock.front")
    assert row["suggested_mode"] == "prohibited"
    assert row["scope"] == "entity"


@pytest.mark.asyncio
async def test_dismiss_and_restore_suggestion(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaSuggestionDismissView, PhoenixAdminMesaSuggestionRestoreView,
    )

    data = await _setup(hass)
    hass.states.async_set("lock.front", "locked")
    dismiss = PhoenixAdminMesaSuggestionDismissView()
    dismiss.hass = hass
    restore = PhoenixAdminMesaSuggestionRestoreView()
    restore.hass = hass
    key = "naked_risky:entity:lock.front"

    body = json.dumps({"key": key}).encode()
    resp = await dismiss.post(_admin_request(body=body))
    assert resp.status == 200
    out = _body(resp)
    assert out["dismissed"] == key
    assert key not in [s["key"] for s in out["suggestions"]]
    assert out["dismissed_suggestions"] == [key]
    # Persisted: a fresh runtime from the same store still has the dismissal.
    reloaded = await async_setup_mesa(hass, "advisory")
    assert reloaded.dismissed_suggestions == {key}

    resp = await restore.post(_admin_request(body=json.dumps({"key": key}).encode()))
    assert resp.status == 200
    out = _body(resp)
    assert out["restored"] == key
    assert key in [s["key"] for s in out["suggestions"]]
    assert out["dismissed_suggestions"] == []
    assert data.mesa.dismissed_suggestions == set()


@pytest.mark.asyncio
async def test_restore_all_clears_every_dismissal(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaSuggestionDismissView, PhoenixAdminMesaSuggestionRestoreView,
    )

    await _setup(hass)
    hass.states.async_set("lock.front", "locked")
    hass.states.async_set("valve.main", "closed")
    dismiss = PhoenixAdminMesaSuggestionDismissView()
    dismiss.hass = hass
    for key in ("naked_risky:entity:lock.front", "naked_risky:entity:valve.main"):
        resp = await dismiss.post(_admin_request(body=json.dumps({"key": key}).encode()))
        assert resp.status == 200

    restore = PhoenixAdminMesaSuggestionRestoreView()
    restore.hass = hass
    resp = await restore.post(_admin_request(body=json.dumps({"all": True}).encode()))
    out = _body(resp)
    assert out["restored"] == 2
    assert out["dismissed_suggestions"] == []
    assert len(out["suggestions"]) == 2


@pytest.mark.asyncio
async def test_dismiss_validation_errors(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaSuggestionDismissView

    await _setup(hass)
    view = PhoenixAdminMesaSuggestionDismissView()
    view.hass = hass

    resp = await view.post(_admin_request(body=b"{}"))
    assert resp.status == 400

    resp = await view.post(_admin_request(body=json.dumps({"key": "ghost:entity:x"}).encode()))
    assert resp.status == 404


@pytest.mark.asyncio
async def test_restore_validation_errors(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaSuggestionRestoreView

    await _setup(hass)
    view = PhoenixAdminMesaSuggestionRestoreView()
    view.hass = hass

    resp = await view.post(_admin_request(body=b"{}"))
    assert resp.status == 400

    resp = await view.post(_admin_request(body=json.dumps({"key": "never:dismissed:x"}).encode()))
    assert resp.status == 404


@pytest.mark.asyncio
async def test_suggestion_endpoints_503_without_mesa(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaSuggestionDismissView, PhoenixAdminMesaSuggestionRestoreView,
    )

    data = await _setup(hass)
    data.mesa = None
    for cls in (PhoenixAdminMesaSuggestionDismissView, PhoenixAdminMesaSuggestionRestoreView):
        view = cls()
        view.hass = hass
        resp = await view.post(_admin_request(body=json.dumps({"key": "x"}).encode()))
        assert resp.status == 503


@pytest.mark.asyncio
async def test_suggestions_only_refresh_does_not_touch_orphans(hass: HomeAssistant):
    """The Suggestions card's Rescan does not touch the orphans banner.

    ?refresh=suggestions must not recompute the separate orphans/issues banner;
    only the full ?refresh=1 does.
    """
    data = await _setup(hass)
    hass.states.async_set("lock.front", "locked")
    # Simulate a stale cached orphan list (as if computed earlier at startup),
    # deliberately NOT what a live recompute would currently find.
    data.mesa.orphans = ["light.long_gone"]
    view = PhoenixAdminMesaIssuesView()
    view.hass = hass

    resp = await view.get(_admin_request(query={"refresh": "suggestions"}))
    out = _body(resp)
    assert out["orphans"] == ["light.long_gone"]  # untouched
    assert "naked_risky:entity:lock.front" in [s["key"] for s in out["suggestions"]]  # recomputed

    # A full refresh, by contrast, does recompute the orphan list for real.
    resp = await view.get(_admin_request(query={"refresh": "1"}))
    out = _body(resp)
    assert out["orphans"] != ["light.long_gone"]


# ---------------------------------------------------------------------------
# Profile export / import (mesa-core 1.2 portability)
# ---------------------------------------------------------------------------


def _profile_body(mode: str = "confirm") -> bytes:
    return json.dumps(
        {"semantic_profile": {"operational_boundaries": {"control_mode": mode}}}
    ).encode()


async def _seed_profiles(hass: HomeAssistant) -> None:
    ev = PhoenixAdminMesaProfileView()
    ev.hass = hass
    dv = PhoenixAdminMesaDomainView()
    dv.hass = hass
    await ev.put(_admin_request(body=_profile_body()), entity_id="light.kitchen")
    await dv.put(_admin_request(body=_profile_body("prohibited")), domain="lock")


@pytest.mark.asyncio
async def test_export_returns_archive_of_stored_profiles(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaExportView

    await _setup(hass)
    await _seed_profiles(hass)

    view = PhoenixAdminMesaExportView()
    view.hass = hass
    resp = await view.get(_admin_request())
    assert resp.status == 200
    archive = _body(resp)
    inner = archive["mesa_export"]
    # Pinned against the library's own current format rather than a literal.
    # Export writes the newest format and an older reader refuses it outright,
    # so the version is the library's to choose; this asserts that Phoenix MCP
    # passes it through rather than stamping one of its own. A vendored-version
    # pin catches an unintended change of that format.
    from custom_components.phoenix_mcp.mesa_core.portability import ARCHIVE_FORMAT_VERSION

    assert inner["format_version"] == ARCHIVE_FORMAT_VERSION
    assert "light.kitchen" in inner["entities"]
    assert "lock" in inner["domains"]


@pytest.mark.asyncio
async def test_import_lands_new_profiles(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaExportView, PhoenixAdminMesaImportView,
    )

    data = await _setup(hass)
    await _seed_profiles(hass)
    export_view = PhoenixAdminMesaExportView()
    export_view.hass = hass
    archive = _body(await export_view.get(_admin_request()))

    # Wipe the store, then import the archive back.
    runtime = data.mesa
    for key in list(runtime.backend.list_keys()):
        runtime.backend.delete(key)
    assert runtime.store.get("light.kitchen") is None

    view = PhoenixAdminMesaImportView()
    view.hass = hass
    resp = await view.post(_admin_request(body=json.dumps({"archive": archive}).encode()))
    assert resp.status == 200
    out = _body(resp)
    assert out["imported"] == 2
    assert out["overwritten"] == 0
    assert out["invalid"] == {}
    assert runtime.store.get("light.kitchen") is not None
    assert runtime.store.get_domain_profile("lock") is not None


@pytest.mark.asyncio
async def test_import_skip_leaves_existing_untouched(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaExportView, PhoenixAdminMesaImportView,
    )

    data = await _setup(hass)
    await _seed_profiles(hass)
    export_view = PhoenixAdminMesaExportView()
    export_view.hass = hass
    archive = _body(await export_view.get(_admin_request()))

    # Change the local profile after the export so a re-import would differ.
    ev = PhoenixAdminMesaProfileView()
    ev.hass = hass
    await ev.put(_admin_request(body=_profile_body("read_only")), entity_id="light.kitchen")

    view = PhoenixAdminMesaImportView()
    view.hass = hass
    # on_conflict omitted: defaults to skip.
    resp = await view.post(_admin_request(body=json.dumps({"archive": archive}).encode()))
    out = _body(resp)
    assert out["imported"] == 0
    assert sorted(out["skipped_existing"]) == ["domains:lock", "entities:light.kitchen"]

    runtime = data.mesa
    stored = runtime.store.get("light.kitchen")
    cm = stored.operational_boundaries.control_mode
    assert getattr(cm, "value", cm) == "read_only"  # local edit survived


@pytest.mark.asyncio
async def test_import_overwrite_replaces_existing(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaExportView, PhoenixAdminMesaImportView,
    )

    data = await _setup(hass)
    await _seed_profiles(hass)
    export_view = PhoenixAdminMesaExportView()
    export_view.hass = hass
    archive = _body(await export_view.get(_admin_request()))

    ev = PhoenixAdminMesaProfileView()
    ev.hass = hass
    await ev.put(_admin_request(body=_profile_body("read_only")), entity_id="light.kitchen")

    view = PhoenixAdminMesaImportView()
    view.hass = hass
    resp = await view.post(
        _admin_request(body=json.dumps({"archive": archive, "on_conflict": "overwrite"}).encode())
    )
    out = _body(resp)
    assert out["overwritten"] == 2
    assert out["imported"] == 0

    runtime = data.mesa
    stored = runtime.store.get("light.kitchen")
    cm = stored.operational_boundaries.control_mode
    assert getattr(cm, "value", cm) == "confirm"  # archive won


@pytest.mark.asyncio
async def test_import_validation_errors(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaImportView

    await _setup(hass)
    view = PhoenixAdminMesaImportView()
    view.hass = hass

    # Missing archive.
    resp = await view.post(_admin_request(body=json.dumps({}).encode()))
    assert resp.status == 400

    # Invalid on_conflict value ("error" mode deliberately not exposed).
    resp = await view.post(
        _admin_request(body=json.dumps({"archive": {}, "on_conflict": "error"}).encode())
    )
    assert resp.status == 400

    # Not a mesa_export archive.
    resp = await view.post(
        _admin_request(body=json.dumps({"archive": {"nope": 1}}).encode())
    )
    assert resp.status == 400
    assert _body(resp)["error"] == "invalid_request"


@pytest.mark.asyncio
async def test_import_quarantines_invalid_documents(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaImportView

    data = await _setup(hass)
    archive = {
        "mesa_export": {
            "format_version": "1.0",
            "entities": {
                "light.good": {"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}},
                "light.bad": {"semantic_profile": {"operational_boundaries": {"control_mode": "warp_speed"}}},
            },
        }
    }
    view = PhoenixAdminMesaImportView()
    view.hass = hass
    resp = await view.post(_admin_request(body=json.dumps({"archive": archive}).encode()))
    assert resp.status == 200
    out = _body(resp)
    assert out["imported"] == 1
    assert list(out["invalid"]) == ["entities:light.bad"]

    runtime = data.mesa
    assert runtime.store.get("light.good") is not None
    assert runtime.store.get("light.bad") is None


@pytest.mark.asyncio
async def test_export_import_503_when_mesa_unavailable(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaExportView, PhoenixAdminMesaImportView,
    )

    data = await _setup(hass)
    data.mesa = None
    ev = PhoenixAdminMesaExportView()
    ev.hass = hass
    assert (await ev.get(_admin_request())).status == 503
    iv = PhoenixAdminMesaImportView()
    iv.hass = hass
    assert (await iv.post(_admin_request(body=b"{}"))).status == 503


@pytest.mark.asyncio
async def test_import_succeeds_even_if_post_import_rescan_fails(hass: HomeAssistant, monkeypatch):
    """A crashing post-import rescan does not fail the import.

    The import itself (validate, write, save) has completed when the best-effort
    refresh_orphans/refresh_suggestions rescan runs, so a scan error must degrade
    rather than surface as a client-visible failure.
    """
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaImportView

    data = await _setup(hass)

    scan = MagicMock(side_effect=RuntimeError("simulated scan failure"))
    monkeypatch.setattr("custom_components.phoenix_mcp.admin.mesa.refresh_suggestions", scan)

    archive = {
        "mesa_export": {
            "format_version": "1.0",
            "entities": {
                "light.good": {"semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}},
            },
        }
    }
    view = PhoenixAdminMesaImportView()
    view.hass = hass
    resp = await view.post(_admin_request(body=json.dumps({"archive": archive}).encode()))
    assert resp.status == 200
    out = _body(resp)
    assert out["imported"] == 1
    scan.assert_called_once()

    runtime = data.mesa
    assert runtime.store.get("light.good") is not None


@pytest.mark.asyncio
async def test_device_profile_crud(hass: HomeAssistant):
    data = await _setup(hass)
    view = PhoenixAdminMesaDeviceView()
    view.hass = hass

    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "read_only"}}
    }).encode()
    put_resp = await view.put(_admin_request(body=body), device_id="dev-abc123")
    assert put_resp.status == 200
    assert data.mesa.store.get_device_profile("dev-abc123") is not None

    get_resp = await view.get(_admin_request(), device_id="dev-abc123")
    assert _body(get_resp)["stored"] is not None

    del_resp = await view.delete(_admin_request(), device_id="dev-abc123")
    assert del_resp.status == 200
    assert data.mesa.store.get_device_profile("dev-abc123") is None


@pytest.mark.asyncio
async def test_device_profile_put_rejects_invalid_document(hass: HomeAssistant):
    await _setup(hass)
    view = PhoenixAdminMesaDeviceView()
    view.hass = hass
    bad = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "yolo"}}
    }).encode()
    resp = await view.put(_admin_request(body=bad), device_id="dev-abc123")
    assert resp.status == 400


@pytest.mark.asyncio
async def test_devices_list_returns_stored_device_profiles(hass: HomeAssistant):
    await _setup(hass)
    one = PhoenixAdminMesaDeviceView()
    one.hass = hass
    body = json.dumps({
        "semantic_profile": {"operational_boundaries": {"control_mode": "confirm"}}
    }).encode()
    for device_id in ("dev-b", "dev-a"):
        await one.put(_admin_request(body=body), device_id=device_id)

    view = PhoenixAdminMesaDevicesView()
    view.hass = hass
    out = _body(await view.get(_admin_request()))
    assert [d["device_id"] for d in out["devices"]] == ["dev-a", "dev-b"]


@pytest.mark.asyncio
async def test_device_options_report_the_operator_facing_name(hass: HomeAssistant):
    """A device picker option carries the operator-facing name.

    A device registry id is opaque, unlike an area id. A rename by the operator
    (name_by_user) outranks the integration's own name, matching what HA displays.
    """
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.helpers import device_registry as dr

    await _setup(hass)
    entry = ConfigEntry(
        version=1, minor_version=1, domain="demo", title="demo", data={}, source="user",
        options={}, unique_id=None, discovery_keys={}, subentries_data=(),
    )
    hass.config_entries._entries[entry.entry_id] = entry
    registry = dr.async_get(hass)
    plain = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("demo", "plain")}, name="Zigbee Lock",
    )
    renamed = registry.async_get_or_create(
        config_entry_id=entry.entry_id, identifiers={("demo", "renamed")}, name="Vendor Name",
    )
    registry.async_update_device(renamed.id, name_by_user="Front Door")

    view = PhoenixAdminMesaDeviceOptionsView()
    view.hass = hass
    options = {d["id"]: d["name"] for d in _body(await view.get(_admin_request()))["devices"]}
    assert options[plain.id] == "Zigbee Lock"
    assert options[renamed.id] == "Front Door"


@pytest.mark.asyncio
async def test_put_stamps_the_current_schema_version(hass: HomeAssistant):
    """A profile written through the panel is stamped with the current schema_version.

    mesa-core reads an absent schema_version as 1.0, which is right for a file found
    on disk and wrong for a document just produced, so the write boundary migrates
    it. Migration is the only operation allowed to set the label: mesa-core never
    stamps on save.
    """
    from custom_components.phoenix_mcp.mesa_core.migration import CURRENT_SCHEMA_VERSION

    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    # No schema_version, which is exactly what the panel sends.
    put_body = json.dumps({"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}).encode()

    await view.put(_admin_request(body=put_body), entity_id="light.kitchen")

    stored = data.mesa.store.get("light.kitchen")
    assert stored.to_dict()["semantic_profile"]["schema_version"] == CURRENT_SCHEMA_VERSION


@pytest.mark.asyncio
async def test_every_scope_stamps_the_version_not_just_entities(hass: HomeAssistant):
    """Domain, area, integration and device writes stamp the schema version.

    Each scope is a separate handler, and an unstamped document still resolves
    identically, so a missed handler would go unnoticed.
    """
    from custom_components.phoenix_mcp.mesa_core.migration import CURRENT_SCHEMA_VERSION

    data = await _setup(hass)
    body = json.dumps({"semantic_profile": {"semantic_tags": ["lighting.ambient"]}}).encode()

    domain_view = PhoenixAdminMesaDomainView(); domain_view.hass = hass
    await domain_view.put(_admin_request(body=body), domain="light")
    area_view = PhoenixAdminMesaAreaView(); area_view.hass = hass
    await area_view.put(_admin_request(body=body), area_id="kitchen")
    integ_view = PhoenixAdminMesaIntegrationView(); integ_view.hass = hass
    await integ_view.put(_admin_request(body=body), integration="hue")
    device_view = PhoenixAdminMesaDeviceView(); device_view.hass = hass
    await device_view.put(_admin_request(body=body), device_id="abc123")

    store = data.mesa.store
    for stored in (
        store.get_domain_profile("light"),
        store.get_area_profile("kitchen"),
        store.get_integration_profile("hue"),
        store.get_device_profile("abc123"),
    ):
        assert stored is not None
        assert stored.to_dict()["semantic_profile"]["schema_version"] == CURRENT_SCHEMA_VERSION


@pytest.mark.asyncio
async def test_a_bare_semantic_profile_body_is_stamped_too(hass: HomeAssistant):
    """A bare semantic-profile body is stamped too.

    from_dict accepts two body shapes; a body without a `semantic_profile` key is
    the semantic profile itself.
    """
    from custom_components.phoenix_mcp.mesa_core.migration import CURRENT_SCHEMA_VERSION

    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    bare = json.dumps({"semantic_tags": ["lighting.ambient"]}).encode()

    await view.put(_admin_request(body=bare), entity_id="light.kitchen")

    stored = data.mesa.store.get("light.kitchen")
    assert stored.to_dict()["semantic_profile"]["schema_version"] == CURRENT_SCHEMA_VERSION


@pytest.mark.asyncio
async def test_an_unparseable_version_does_not_become_a_500(hass: HomeAssistant):
    """An unparseable schema_version reaches the validator instead of a 500.

    migrate_profile raises on a version it cannot parse, so migration at the write
    boundary fails soft and the caller gets the validation response.
    """
    await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    body = json.dumps({"semantic_profile": {"schema_version": "not-a-version"}}).encode()

    resp = await view.put(_admin_request(body=body), entity_id="light.kitchen")

    assert resp.status in (200, 400), "must be answered, never raised"


@pytest.mark.parametrize("view_type,key_name,key,getter", [
    (PhoenixAdminMesaProfileView, "entity_id", "light.create_only", "get"),
    (PhoenixAdminMesaDomainView, "domain", "light", "get_domain_profile"),
    (PhoenixAdminMesaAreaView, "area_id", "bedroom", "get_area_profile"),
    (PhoenixAdminMesaDeviceView, "device_id", "a" * 32, "get_device_profile"),
    (PhoenixAdminMesaIntegrationView, "integration", "light", "get_integration_profile"),
])
async def test_create_only_profiles_preserve_existing_and_allow_explicit_edit(hass, view_type, key_name, key, getter):
    data = await _setup(hass)
    view = view_type()
    view.hass = hass
    original = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "read_only"}}}).encode()
    replacement = json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": "autonomous"}}}).encode()
    create = _admin_request(body=original)
    create.headers = {"If-None-Match": "*"}
    assert (await view.put(create, **{key_name: key})).status == 200
    before = getattr(data.mesa.store, getter)(key).to_dict()
    repeated = _admin_request(body=replacement)
    repeated.headers = {"If-None-Match": "*"}
    response = await view.put(repeated, **{key_name: key})
    assert response.status == 412
    assert _body(response)["message_key"] == "adminError.mesaProfileExists"
    assert getattr(data.mesa.store, getter)(key).to_dict() == before
    edit = _admin_request(body=replacement)
    edit.headers = {}
    assert (await view.put(edit, **{key_name: key})).status == 200
    assert getattr(data.mesa.store, getter)(key).to_dict() != before


async def test_concurrent_create_only_profile_requests_have_one_winner(hass):
    import asyncio
    data = await _setup(hass)
    view = PhoenixAdminMesaProfileView()
    view.hass = hass
    requests = []
    for mode in ("read_only", "prohibited"):
        request = _admin_request(body=json.dumps({"semantic_profile": {"operational_boundaries": {"control_mode": mode}}}).encode())
        request.headers = {"If-None-Match": "*"}
        requests.append(request)
    responses = await asyncio.gather(*(view.put(request, entity_id="light.create_only") for request in requests))
    assert sorted(response.status for response in responses) == [200, 412]
    winner = next(response for response in responses if response.status == 200)
    assert data.mesa.store.get("light.create_only").to_dict() == _body(winner)["stored"]


# ---- audit rows ----

async def _audited(hass: HomeAssistant) -> PhoenixData:
    """MESA set up with a real audit log, so a test reads back the row a write records."""
    data = await _setup(hass)
    data.audit = AuditLog()
    return data


def _row(data: PhoenixData) -> dict:
    rows = data.audit.query(limit=1)
    assert rows, "no audit row"
    return json.loads(rows[0].payload)


def _mode_change(old: str | None, new: str) -> dict:
    return {"control_mode": {"from": old, "to": new}}


@pytest.mark.parametrize(("view_cls", "id_field", "identifier"), [
    (PhoenixAdminMesaDomainView, "domain", "lock"),
    (PhoenixAdminMesaDeviceView, "device_id", "dev-abc123"),
    (PhoenixAdminMesaAreaView, "area_id", "kitchen"),
    (PhoenixAdminMesaIntegrationView, "integration", "hue"),
    (PhoenixAdminMesaProfileView, "entity_id", "light.kitchen"),
])
async def test_profile_writes_record_the_changed_values_and_deletes_name_the_profile(
        hass: HomeAssistant, view_cls, id_field, identifier):
    data = await _audited(hass)
    view = view_cls()
    view.hass = hass
    route = {id_field: identifier}

    assert (await view.put(_admin_request(body=_profile_body("confirm")), **route)).status == 200
    row = _row(data)
    assert row[id_field] == identifier
    assert row["changed"]["semantic_profile"]["operational_boundaries"] == _mode_change(None, "confirm")

    assert (await view.put(_admin_request(body=_profile_body("read_only")), **route)).status == 200
    row = _row(data)
    # Only the mode moved: the schema stamp and what the store adds (a domain's inheritance
    # scope) are the same on both stored versions, so neither is recorded.
    assert row["changed"] == {"semantic_profile": {
        "operational_boundaries": _mode_change("confirm", "read_only")}}

    assert (await view.delete(_admin_request(), **route)).status == 200
    assert _row(data) == {"deleted": {id_field: identifier, "existed": True}}
    assert (await view.delete(_admin_request(), **route)).status == 200
    assert _row(data) == {"deleted": {id_field: identifier, "existed": False}}


async def test_deployment_defaults_record_the_changed_default(hass: HomeAssistant):
    data = await _audited(hass)
    view = PhoenixAdminMesaDefaultsView()
    view.hass = hass
    for mode in ("confirm", "read_only"):
        body = json.dumps({"deployment_defaults": {"default_control_mode": mode}}).encode()
        assert (await view.put(_admin_request(body=body))).status == 200
    assert _row(data) == {"changed": {"deployment_defaults": {
        "default_control_mode": {"from": "confirm", "to": "read_only"}}}}


async def test_orphan_clear_names_the_profiles_it_removed(hass: HomeAssistant):
    data = await _audited(hass)
    area = PhoenixAdminMesaAreaView()
    area.hass = hass
    await area.put(_admin_request(body=_profile_body()), area_id="ghost_area")
    clear = PhoenixAdminMesaOrphansClearView()
    clear.hass = hass
    assert (await clear.post(_admin_request())).status == 200
    assert _row(data) == {"action": "clear_orphans", "deleted": {
        "entities": [], "devices": [], "areas": ["ghost_area"], "integrations": []}}


async def test_export_counts_profiles_and_import_records_the_profiles_it_changed(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import PhoenixAdminMesaExportView, PhoenixAdminMesaImportView

    data = await _audited(hass)
    await _seed_profiles(hass)
    export_view = PhoenixAdminMesaExportView()
    export_view.hass = hass
    archive = _body(await export_view.get(_admin_request()))
    row = _row(data)
    assert row["action"] == "export"
    assert row["profiles"]["entities"] == 1 and row["profiles"]["domains"] == 1
    # The archive's own metadata is not counted as profiles.
    assert not {"format_version", "exported_at", "mesa_core_version", "deployment_defaults"} & set(row["profiles"])
    assert isinstance(row["deployment_defaults"], bool)

    entity = PhoenixAdminMesaProfileView()
    entity.hass = hass
    await entity.put(_admin_request(body=_profile_body("read_only")), entity_id="light.kitchen")
    view = PhoenixAdminMesaImportView()
    view.hass = hass
    resp = await view.post(_admin_request(body=json.dumps({"archive": archive, "on_conflict": "overwrite"}).encode()))
    assert resp.status == 200, resp.text
    row = _row(data)
    assert {k: row[k] for k in ("action", "on_conflict", "imported", "overwritten", "skipped", "invalid")} == {
        "action": "import", "on_conflict": "overwrite", "imported": 0, "overwritten": 2, "skipped": 0, "invalid": 0}
    # Only the entity differed from the archive; the domain profile came back unchanged.
    assert row["changed"] == {"entities": {"light.kitchen": {"semantic_profile": {
        "operational_boundaries": _mode_change("read_only", "confirm")}}}}


async def test_suggestion_dismiss_and_restore_name_the_suggestion(hass: HomeAssistant):
    from custom_components.phoenix_mcp.admin.mesa import (
        PhoenixAdminMesaSuggestionDismissView, PhoenixAdminMesaSuggestionRestoreView,
    )

    data = await _audited(hass)
    hass.states.async_set("lock.front", "locked")
    hass.states.async_set("valve.main", "closed")
    dismiss = PhoenixAdminMesaSuggestionDismissView()
    dismiss.hass = hass
    restore = PhoenixAdminMesaSuggestionRestoreView()
    restore.hass = hass
    key = "naked_risky:entity:lock.front"

    assert (await dismiss.post(_admin_request(body=json.dumps({"key": key}).encode()))).status == 200
    assert _row(data) == {"action": "dismiss_suggestion", "key": key}
    assert (await restore.post(_admin_request(body=json.dumps({"key": key}).encode()))).status == 200
    assert _row(data) == {"action": "restore_suggestion", "key": key}

    for each in (key, "naked_risky:entity:valve.main"):
        assert (await dismiss.post(_admin_request(body=json.dumps({"key": each}).encode()))).status == 200
    assert (await restore.post(_admin_request(body=json.dumps({"all": True}).encode()))).status == 200
    assert _row(data) == {"action": "restore_suggestion", "all": True, "count": 2}
