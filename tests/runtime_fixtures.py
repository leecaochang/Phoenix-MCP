"""Helpers shared between test modules: harness objects, sample data and result shapes.

Test modules never import from each other. Anything two of them need lives here
or, when it is a pytest fixture, in conftest.py.
"""

import asyncio
from contextlib import contextmanager
import importlib
import sys
import hashlib
import json
import re
import secrets
import time
import uuid
from collections.abc import Awaitable, Callable
from types import SimpleNamespace
from typing import Any
from unittest.mock import DEFAULT, AsyncMock, MagicMock, patch

from aiohttp import web
from homeassistant.components.homeassistant.exposed_entities import async_expose_entity
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er, translation
from homeassistant.util.dt import utcnow
from pytest_homeassistant.common import MockConfigEntry, MockModule, mock_integration
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMockResponse

from custom_components.phoenix_mcp import mcp_transport, tool_defs
from custom_components.phoenix_mcp.rules import GlobalRules
from custom_components.phoenix_mcp.catalog_text import voice_text
from custom_components.phoenix_mcp.access_key_store import (
    AccessKeyRecord,
    AccessKeyStore,
    GlobalSettings,
    PermissionNode,
    PermissionTree,
)
from custom_components.phoenix_mcp.audit import AuditLog
from custom_components.phoenix_mcp.const import (
    ACCESS_KEY_PREFIX, DOMAIN, MCP_LEGACY_PROTOCOL_VERSION_PREFERRED,
)
from custom_components.phoenix_mcp.esphome_constants import (
    ESPHOME_BUILDER_VERIFIED_VERSION, ESPHOME_COMPILER_VERIFIED_VERSION,
)
from custom_components.phoenix_mcp.data import PhoenixData
from custom_components.phoenix_mcp.esphome_builder import BuilderResult
from custom_components.phoenix_mcp.helpers import content_hash
from custom_components.phoenix_mcp.tools import authoring as _authoring, blueprint as _blueprint, lovelace as _lovelace
from custom_components.phoenix_mcp.mcp_transport import PhoenixMcpView
from custom_components.phoenix_mcp.tool_dispatch import _call_tool
from custom_components.phoenix_mcp.rate_limiter import RateLimiter, RateLimitResult


def load_radio(hass: HomeAssistant, *domains: str) -> None:
    """Make each radio integration look running: component loaded, and its entry (added when missing) too.

    The integration is a stand-in that only unloads, which Home Assistant does to a loaded entry when it stops.
    """
    for domain in domains:
        mock_integration(hass, MockModule(domain, async_unload_entry=AsyncMock(return_value=None)))
        hass.config.components.add(domain)
        entries = hass.config_entries.async_entries(domain)
        if not entries:
            entries = [MockConfigEntry(domain=domain)]
            entries[0].add_to_hass(hass)
        for entry in entries:
            entry.mock_state(hass, ConfigEntryState.LOADED)


@contextmanager
def patch_readers(target: str, new: Any = DEFAULT, **kwargs: Any):
    """Patch a shared function in its home module and every module that imported it.

    Provider accounts and clients are read by each ingress, and one turn crosses
    several of them, so a single binding cannot stand in for the service.
    """
    module_name, _, name = target.rpartition(".")
    original = getattr(importlib.import_module(module_name), name)
    home = patch(target, new, **kwargs)
    mock = home.start()
    copies = [patch.object(module, name, mock) for module_name, module in list(sys.modules.items())
              if module_name.startswith("custom_components.phoenix_mcp") and module is not None
              and getattr(module, name, None) is original]
    for copy in copies:
        copy.start()
    try:
        yield mock
    finally:
        for copy in copies:
            copy.stop()
        home.stop()



def settings_store() -> MagicMock:
    """AccessKeyStore mock whose settings are all at their defaults."""
    store = MagicMock(spec=AccessKeyStore)
    store.get_settings.return_value = GlobalSettings()
    return store


def assist_result_parts(result):
    """Split a Phoenix Assist tool result (llm.ToolResult) into its JSON object and error flag."""
    from homeassistant.helpers import llm

    assert isinstance(result, llm.ToolResult)
    return result.data, result.error


def raw_access_key() -> str:
    return ACCESS_KEY_PREFIX + secrets.token_hex(32)


def make_mcp_access_key(
    pass_through: bool = False,
    cap_restart: str = "deny",
    cap_config_read: str = "deny",
    cap_template_render: str = "deny",
    cap_automation_write: str = "deny",
    cap_script_write: str = "deny",
    cap_log_read: str = "deny",
    cap_log_control: str = "deny",
    rate_limit_requests: int = 60,
    rate_limit_burst: int = 10,
    revoked: bool = False,
    permissions: PermissionTree | None = None,
) -> tuple[AccessKeyRecord, str]:
    from homeassistant.util.dt import utcnow

    raw = raw_access_key()
    access_key_hash = hashlib.sha256(raw.encode()).hexdigest()
    record = AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="test-access-key",
        access_key_hash=access_key_hash,
        created_at=utcnow(),
        created_by="user1",
        pass_through=pass_through,
        cap_restart=cap_restart,
        cap_config_read=cap_config_read,
        cap_template_render=cap_template_render,
        cap_automation_write=cap_automation_write,
        cap_script_write=cap_script_write,
        cap_log_read=cap_log_read,
        cap_log_control=cap_log_control,
        rate_limit_requests=rate_limit_requests,
        rate_limit_burst=rate_limit_burst,
        revoked=revoked,
        permissions=permissions or PermissionTree(),
    )
    return record, raw


def make_mcp_data(access_key: AccessKeyRecord | None = None) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    if access_key is not None:
        store.get_access_key_by_hash.return_value = access_key
    else:
        store.get_access_key_by_hash.return_value = None
    store.get_settings.return_value = MagicMock(
        kill_switch=False,
        disable_all_logging=False,
        log_allowed=True,
        log_denied=True,
        log_rate_limited=True,
        log_entity_names=True,
        log_client_ip=True,
        notify_on_rate_limit=False,
    )
    store.update_last_used = MagicMock()
    store.get_entity_hints.return_value = {}

    rate_limiter = MagicMock(spec=RateLimiter)
    rate_limiter.check.return_value = RateLimitResult(
        allowed=True,
        rate_limiting_enabled=True,
        limit=60,
        remaining=59,
        reset=9999999999,
        retry_after=0,
    )

    audit = MagicMock(spec=AuditLog)
    audit.record = MagicMock()

    data = PhoenixData(
        store=store,
        rate_limiter=rate_limiter,
        audit=audit,
        rate_limit_notified={},
    )
    if access_key is not None:
        data.mcp_sessions[LEGACY_TEST_SESSION] = {
            "access_key_id": access_key.id, "initialized": True,
            "last_seen": time.monotonic(), "protocol_version": MCP_LEGACY_PROTOCOL_VERSION_PREFERRED,
        }
    return data


LEGACY_TEST_SESSION = "fixture-session"


class SessionMcpView(PhoenixMcpView):
    """Post on the fixture's initialized legacy session, as a client does after its handshake.

    Requests pass through the real session gate. A request that names a session
    of its own, or a fixture with no session seeded, is left as it is.
    """

    async def post(self, request):
        read = request.headers.get
        if LEGACY_TEST_SESSION in self.hass.data[DOMAIN].mcp_sessions and not read("Mcp-Session-Id"):
            request.headers.get = lambda key, default="": (
                LEGACY_TEST_SESSION if key == "Mcp-Session-Id" else read(key, default))
        return await super().post(request)


def sent_call(domain: str, service: str, service_data: dict) -> dict:
    """The `service_calls` record of a blocking service call that asked for no response."""
    return {"domain": domain, "service": service, "service_data": service_data,
            "blocking": True, "return_response": False}


def fail_service(hass: HomeAssistant, domain: str, service: str, error: BaseException) -> None:
    """Register a real handler whose call raises ``error``, as a failing device would."""
    async def failing(call):
        raise error
    hass.services.async_register(domain, service, failing)


async def prepare_mcp_hass(
    hass: HomeAssistant, data: PhoenixData, components: tuple[str, ...] = ("automation", "calendar", "script"),
) -> HomeAssistant:
    """Real Core for the MCP tools: Phoenix's data in place and the components they need set up."""
    from homeassistant.setup import async_setup_component

    hass.data[DOMAIN] = data
    for domain in components:
        assert await async_setup_component(hass, domain, {})
    return hass


def make_active_access_key(name: str = "test-access-key", pass_through: bool = False) -> AccessKeyRecord:
    from homeassistant.util.dt import utcnow

    raw = ACCESS_KEY_PREFIX + secrets.token_hex(32)
    access_key_hash = hashlib.sha256(raw.encode()).hexdigest()
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name=name,
        access_key_hash=access_key_hash,
        created_at=utcnow(),
        created_by="user1",
        pass_through=pass_through,
    )


def make_admin_data(access_keys: list[AccessKeyRecord] | None = None) -> PhoenixData:
    store = MagicMock(spec=AccessKeyStore)
    store.list_access_keys.return_value = access_keys or []
    store.list_archived.return_value = []
    store.get_settings.return_value = GlobalSettings()
    store.get_entity_hints.return_value = {}
    store.get_pending_approvals.return_value = []
    store.async_lock = asyncio.Lock()

    rate_limiter = MagicMock(spec=RateLimiter)
    audit = MagicMock(spec=AuditLog)
    audit.query.return_value = []
    audit.count.return_value = 0

    return PhoenixData(
        store=store,
        rate_limiter=rate_limiter,
        audit=audit,
    )


def make_admin_request(is_admin: bool = True, body: bytes = b"", authenticated: bool = True) -> MagicMock:
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    user = MagicMock()
    user.is_admin = is_admin
    user.id = "admin-user-id"

    def _get(k, default=None):
        if k == KEY_HASS_USER:
            return user
        if k == KEY_AUTHENTICATED:
            return authenticated
        return default

    request = MagicMock()
    request.query = {}
    request.read = AsyncMock(return_value=body)
    request.content_length = len(body)
    request.content = MagicMock()
    request.content.read = AsyncMock(return_value=body)
    request.__getitem__ = MagicMock(side_effect=lambda k: user if k == KEY_HASS_USER else None)
    request.get = MagicMock(side_effect=_get)
    return request


def prepare_admin_hass(hass: HomeAssistant, data: PhoenixData) -> HomeAssistant:
    """Real Core for the admin views: Phoenix's data in place."""
    hass.data[DOMAIN] = data
    return hass


def admin_request(body: bytes = b"", query: dict | None = None) -> MagicMock:
    from homeassistant.components.http.const import KEY_AUTHENTICATED, KEY_HASS_USER

    user = MagicMock()
    user.is_admin = True
    user.id = "admin-user"
    state: dict = {KEY_HASS_USER: user, KEY_AUTHENTICATED: True, "phoenix_mcp_rid": "rid"}

    def _get(k, default=None):
        if k == KEY_HASS_USER:
            return user
        if k == KEY_AUTHENTICATED:
            return True
        return default

    request = MagicMock()
    request.method = "GET"
    request.path = "/api/phoenix-mcp/admin/rules"
    request.remote = "127.0.0.1"
    request.query = query or {}
    request.content_length = len(body)
    request.content = MagicMock()
    request.content.read = AsyncMock(return_value=body)
    request.__getitem__ = MagicMock(side_effect=lambda k: state.get(k))
    request.__setitem__ = MagicMock(side_effect=lambda k, v: state.__setitem__(k, v))
    request.get = MagicMock(side_effect=_get)
    return request


def esphome_access_key(permissions: PermissionTree | None = None, **caps) -> AccessKeyRecord:
    tree = permissions or PermissionTree(domains={"sensor": PermissionNode(state="GREEN")})
    base = {"cap_diagnostics": "allow"}
    base.update(caps)
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x",
        created_at=utcnow(), created_by="u", permissions=tree, **base,
    )


def esphome_json(content: dict) -> dict:
    return json.loads(content["content"][0]["text"])


async def esphome_call(name, args, access_key, hass):
    if name in {"call_service", "dry_run_service"} and isinstance(args.get("service"), str):
        args = {"service": {"domain": args.pop("domain"), "name": args.pop("service"), "data": args.pop("service_data", {})}, **args}
    return await _call_tool(name, args, access_key, hass, MagicMock())


def esphome_device_info(**overrides):
    """aioesphomeapi's own DeviceInfo, as the ESPHome integration holds it."""
    from aioesphomeapi import DeviceInfo

    base = {
        "name": "rf-blaster1",
        "friendly_name": "RF Blaster 1",
        "esphome_version": "2026.6.0",
        "compilation_time": "Jul 1 2026, 10:00:00",
        "manufacturer": "espressif",
        "model": "esp32dev",
        "has_deep_sleep": False,
        "webserver_port": 0,
        "uses_password": False,
        "api_encryption_supported": True,
        "mac_address": "AA:BB:CC:DD:EE:FF",
        "bluetooth_mac_address": "AA:BB:CC:DD:EE:00",
    }
    base.update(overrides)
    return DeviceInfo(**base)


def esphome_runtime(device_info=None, **overrides):
    base = {
        "available": True,
        "expected_disconnect": False,
        "device_info": device_info if device_info is not None else esphome_device_info(),
        "bluetooth_device": None,
        "services": {},
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def esphome_entry(
    hass, entries, *, entity_ids=("sensor.rf_blaster1_rssi",), runtime=None,
    state=ConfigEntryState.LOADED, title="RF Blaster1", data=None,
):
    """Register real registry entities and append the esphome entry the tool will see."""
    backing = MockConfigEntry(domain="esphome", title=title)
    backing.add_to_hass(hass)
    registry = er.async_get(hass)
    for eid in entity_ids:
        domain, object_id = eid.split(".", 1)
        registry.async_get_or_create(
            domain, "esphome", f"unique-{object_id}",
            config_entry=backing, suggested_object_id=object_id,
        )

    # A real entry object, never added to hass, so teardown does not unload a LOADED esphome entry.
    fake = MockConfigEntry(domain="esphome", title=title, entry_id=backing.entry_id, state=state, data=data or {})
    if runtime is not None:
        fake.runtime_data = runtime
    entries.append(fake)
    return fake


DEVICE_YAML = '''esphome:
  name: rf-blaster1

# Enable Home Assistant API
api:
  encryption:
    key: "REALAPIKEY123456="

ota:
  - platform: esphome
    password: "realotapassword"

wifi:
  ssid: !secret wifi_ssid
  password: !secret wifi_password

uart:
  baud_rate: 9600
'''


SECRETS_YAML = 'wifi_ssid: MyHomeNetwork\nwifi_password: housepassword1\n'


def esphome_yaml_access_key(**caps) -> AccessKeyRecord:
    base = {"cap_esphome_yaml": "allow"}
    base.update(caps)
    return esphome_access_key(**base)


FIRMWARE_FILE = "rf-blaster1.yaml"


FIRMWARE_JOB = "abc123def456"


def firmware_dash():
    return SimpleNamespace(url="http://127.0.0.1:6052", data={}, last_update_success=True)


class FakeBuilder:
    """Scripts async_builder_command per command name and records every call made."""

    def __init__(self, **by_command):
        self.by_command = by_command
        self.calls: list[tuple[str, dict]] = []

    async def __call__(self, hass, url, command, args, **kw):
        self.calls.append((command, args))
        reply = self.by_command.get(command, {})
        if isinstance(reply, Exception):
            raise reply
        if callable(reply):
            reply = reply(args)
        return reply if isinstance(reply, BuilderResult) else BuilderResult(result=reply)

    @property
    def commands(self) -> list[str]:
        return [c for c, _ in self.calls]

    def args_for(self, command: str) -> dict:
        return next(a for c, a in self.calls if c == command)


EXPOSURE_SHOWN = "light.kitchen"


EXPOSURE_HIDDEN = "light.porch"


def exposure_key(*, filtered: bool = True) -> AccessKeyRecord:
    return AccessKeyRecord(
        id=str(uuid.uuid4()), name="t", access_key_hash="x", created_at=utcnow(), created_by="u",
        permissions=PermissionTree(), pass_through=True, use_assist_exposure=filtered,
        cap_search="allow", cap_config_read="allow", cap_log_read="allow", cap_camera_read="allow", cap_diagnostics="allow",
    )


def exposure_data() -> PhoenixData:
    store = MagicMock()
    store.get_settings.return_value = SimpleNamespace()
    return PhoenixData(store=store, rate_limiter=MagicMock(), audit=MagicMock())


def expose_to_assist(hass, shown: str, hidden: str) -> None:
    async_expose_entity(hass, "conversation", shown, True)
    async_expose_entity(hass, "conversation", hidden, False)


def exposure_body(result: tuple) -> dict:
    return json.loads(result[0]["content"][0]["text"])


class FakeStream:
    """Captures what the view writes to a prepared StreamResponse."""

    def __init__(self, fail_writes: bool = False) -> None:
        self.frames: list[bytes] = []
        self.prepared = False
        self.eof = False
        self.fail_writes = fail_writes
        self.status = 200
        self.headers: dict[str, str] = {}

    async def prepare(self, _request):
        self.prepared = True

    async def write(self, data: bytes) -> None:
        if self.fail_writes:
            raise ConnectionResetError("client gone")
        self.frames.append(data)

    async def write_eof(self) -> None:
        self.eof = True

    # --- helpers the assertions use -------------------------------------
    @property
    def text(self) -> str:
        return b"".join(self.frames).decode()

    def messages(self) -> list[dict]:
        out = []
        for frame in self.text.split("\n\n"):
            for line in frame.splitlines():
                if line.startswith("data: "):
                    out.append(json.loads(line[len("data: "):]))
        return out

    def keepalives(self) -> int:
        return self.text.count(": keepalive")


def stream_patch(stream: FakeStream):
    def _factory(*_a, status=200, headers=None, **_kw):
        stream.status = status
        stream.headers = dict(headers or {})
        return stream
    return patch.object(mcp_transport.web, "StreamResponse", side_effect=_factory)


def make_sse_request(
    body: dict | list,
    accept: str,
    raw_access_key: str,
    extra_headers: dict[str, str] | None = None,
) -> MagicMock:
    payload = json.dumps(body).encode()
    req = MagicMock()
    req.method = "POST"
    req.remote = "127.0.0.1"
    headers = {"Authorization": f"Bearer {raw_access_key}", "Accept": accept}
    headers.update(extra_headers or {})
    req.headers = MagicMock()
    req.headers.get = MagicMock(side_effect=lambda k, default="": headers.get(k, default))
    req.content_length = len(payload)
    chunks = [payload, b""]
    req.content = MagicMock()
    req.content.read = AsyncMock(side_effect=lambda *_a: chunks.pop(0) if chunks else b"")
    req.content.at_eof = lambda: not chunks
    req.url = MagicMock()
    req.url.origin.return_value = "http://homeassistant.local"
    req.query = {}
    return req


def sse_view(hass) -> SessionMcpView:
    view = SessionMcpView()
    view.hass = hass
    return view


def static_tool_defs() -> list[dict]:
    return [
        *tool_defs._ENTITY_TOOL_DEFS,
        *tool_defs._NATIVE_TOOL_DEFS,
        *tool_defs._SYSTEM_TOOL_DEFS,
    ]


def all_tool_defs() -> list[dict]:
    return static_tool_defs()


def make_assist_access_key(*, announce_all: bool = False, cap_config_read: str = "allow") -> AccessKeyRecord:
    from homeassistant.util.dt import utcnow

    raw = ACCESS_KEY_PREFIX + secrets.token_hex(32)
    return AccessKeyRecord(
        id=str(uuid.uuid4()),
        name="voice-access-key",
        access_key_hash=hashlib.sha256(raw.encode()).hexdigest(),
        created_at=utcnow(),
        created_by="admin",
        cap_config_read=cap_config_read,
        announce_all_tools=announce_all,
        permissions=PermissionTree(),
    )


def make_assist_data(access_key: AccessKeyRecord | None, *, kill_switch: bool = False, bound_id=None) -> SimpleNamespace:
    settings = GlobalSettings(kill_switch=kill_switch, assist_bound_access_key_id=bound_id)
    store = MagicMock()
    store.get_settings.return_value = settings
    store.get_access_key_by_id.side_effect = lambda tid: access_key if (access_key and tid == access_key.id) else None
    return SimpleNamespace(
        store=store,
        rules=GlobalRules(),
        ready=True,
        shutting_down=False,
        assist_api_unregister=None,
    )


def assist_ctx(user_id=None):
    from homeassistant.core import Context
    return SimpleNamespace(platform="conversation", context=Context(user_id=user_id), language="en", assistant="conversation", device_id=None)


def assist_tool_input(args):
    return SimpleNamespace(id="ti-1", tool_name="t", tool_args=args, external=False)


# Announces the VERIFIED version by default, so ordinary tests model a verified
# deployment and no version note is appended to their errors.
SERVER_INFO = {
    "server_version": ESPHOME_BUILDER_VERIFIED_VERSION,
    "esphome_version": ESPHOME_COMPILER_VERIFIED_VERSION,
    "port": 6052,
    "ha_addon": True,
    "ha_ingress": False,
    "requires_auth": False,
}


class FakeDeviceBuilder:
    """A scriptable stand-in for the add-on's /ws endpoint."""

    def __init__(self, *, requires_auth=False, replies=None, hang=False, keep_open=False):
        self.requires_auth = requires_auth
        # Each entry is either a frame dict or a list of frames to send in order.
        self.replies = replies or {}
        self.hang = hang
        # keep_open models an open-ended builder_stream like devices/logs: frames are
        # sent, then the socket stays up and no result frame ever arrives.
        self.keep_open = keep_open
        self.received: list[dict] = []
        # Overridable per test to exercise the unverified-version path.
        self.server_version = SERVER_INFO["server_version"]

    async def handler(self, request):
        ws = web.WebSocketResponse()
        await ws.prepare(request)
        await ws.send_str(json.dumps({
            **SERVER_INFO,
            "server_version": self.server_version,
            "requires_auth": self.requires_auth,
        }))
        if self.hang:
            await asyncio.sleep(30)
            return ws
        async for msg in ws:
            frame = json.loads(msg.data)
            self.received.append(frame)
            reply = self.replies.get(frame["command"], {"message_id": "1", "result": {}})
            for out in reply if isinstance(reply, list) else [reply]:
                await ws.send_str(json.dumps(out))
            if self.keep_open:
                # Stay readable so the client's own builder_stream-stop frame is recorded
                # rather than lost when the socket is torn down.
                continue
            await ws.close()
            break
        return ws

    def app(self):
        app = web.Application()
        app.router.add_get("/ws", self.handler)
        return app


def builder_stream(*outputs, success=True, code=0):
    frames = [{"message_id": "1", "event": "output", "data": o} for o in outputs]
    frames.append({
        "message_id": "1",
        "event": "result",
        "data": {"success": success, "code": code},
    })
    return frames


class DecisionWire:
    """A System One endpoint at the aiohttp boundary, so `_request` and its guard run for real.

    Replies choose `picks[question]` where it is a valid answer, else `none`, else the
    first criterion. `before_send[n]` runs while the budget reservation of the n-th
    POST awaits, the last yield before that request's guard. `after_reply[n]` runs
    while the n-th POST is in flight, as a change between two questions would. `reply`
    replaces the whole response body and `status` fails the request.
    """

    def __init__(self, mock: Any) -> None:
        self.posts: list[dict] = []
        self.gets: list[str] = []
        self.picks: dict[str, str] = {}
        self.model = "jev-1.13.0"
        self.reply: dict | None = None
        self.status = 200
        self.before_send: dict[int, Callable[[], Awaitable[None]]] = {}
        self.after_reply: dict[int, Callable[[], Awaitable[None]]] = {}
        self._reservations = 0
        mock.post(re.compile("/systemone$"), side_effect=self._post)
        mock.get(re.compile("/models$"), side_effect=self._get)

    def budget_gate(self) -> SimpleNamespace:
        """Stand in for the request budget: every POST reserves through it first."""
        async def reserve(_limit: int) -> None:
            self._reservations += 1
            action = self.before_send.get(self._reservations)
            if action is not None:
                await action()
        return SimpleNamespace(reserve=reserve)

    def _answer(self, question: str, spec: dict) -> dict:
        if spec["type"] == "noul":
            return {"type": "noul", "noul": 0.75}
        if spec["type"] == "score":
            levels = {str(level): float(level == 0) for level in range(len(spec["criteria"]))}
            return {"type": "score", "score": 0, "confidence": 1, "probabilities": levels,
                    "legend": {str(level): text for level, text in enumerate(spec["criteria"])}}
        wanted = self.picks.get(question)
        criteria = list(spec["criteria"])
        selected = next(key for key in (wanted, "none", criteria[0]) if key in criteria)
        return {"type": "choice", "choice": selected, "confidence": 1,
                "probabilities": {key: float(key == selected) for key in criteria}}

    async def _post(self, _method: str, url: Any, payload: dict) -> AiohttpClientMockResponse:
        self.posts.append(payload)
        action = self.after_reply.get(len(self.posts))
        if action is not None:
            await action()
        if self.status != 200:
            return AiohttpClientMockResponse("post", url, status=self.status, json={})
        body = self.reply if self.reply is not None else {"model": self.model, "answers": {
            question: self._answer(question, spec) for question, spec in payload["questions"].items()}}
        return AiohttpClientMockResponse("post", url, json=body)

    async def _get(self, _method: str, url: Any, _payload: Any) -> AiohttpClientMockResponse:
        self.gets.append(str(url))
        return AiohttpClientMockResponse("get", url, json={"models": [{"name": "jev-latest"}]})


SCHEMA_MARKER = "PHXTORTURE"


def schema_placeholder(name: str, schema: dict):
    """Build a recursively valid seed so one hostile field reaches its own boundary."""
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    for choice_key in ("oneOf", "anyOf"):
        choices = schema.get(choice_key)
        if choices and not schema.get("type") and not schema.get("properties"):
            return schema_placeholder(name, choices[0])
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((item for item in kind if item != "null"), kind[0])
    if kind == "object":
        properties = schema.get("properties", {}) or {}
        required = set(schema.get("required", []) or [])
        if schema.get("anyOf"):
            required.update(schema["anyOf"][0].get("required", []) or [])
        for clause in schema.get("allOf", []) or []:
            options = clause.get("anyOf", []) or []
            if options:
                required.update(options[0].get("required", []) or [])
            required.update(clause.get("required", []) or [])
        minimum = int(schema.get("minProperties", 0) or 0)
        if len(required) < minimum:
            required.update(list(properties)[:minimum])
        seed = {
            field: schema_placeholder(field, properties.get(field, {}))
            for field in properties
            if field in required
        }
        if {"domain", "name"} <= set(seed):
            # A service name has one spelling, so the seed must use it to get past the contract.
            seed = {**seed, "domain": seed["domain"].lower(), "name": seed["name"].lower()}
        return seed
    if kind == "array":
        count = max(0, int(schema.get("minItems", 0) or 0))
        return [schema_placeholder(name, schema.get("items", {})) for _ in range(count)]
    if kind == "boolean":
        return False
    if kind in ("integer", "number"):
        value = schema.get("minimum", 1)
        exclusive = schema.get("exclusiveMinimum")
        if isinstance(exclusive, (int, float)) and not isinstance(exclusive, bool):
            value = max(value, exclusive + 1)
        maximum = schema.get("maximum")
        if isinstance(maximum, (int, float)):
            value = min(value, maximum)
        return int(value) if kind == "integer" else value
    if name == "entity_id":
        return "light.phx_ghost"
    if name.endswith("_id"):
        return "phx_ghost_id"
    value = "light.phx_ghost" if name == "entity_id" else f"{SCHEMA_MARKER}_value"
    minimum = int(schema.get("minLength", 0) or 0)
    if len(value) < minimum:
        value += "x" * (minimum - len(value))
    maximum = schema.get("maxLength")
    return value[:maximum] if isinstance(maximum, int) else value


def schema_baseline(tool_def: dict) -> dict:
    """Derive valid arguments from a schema, with a semantic fixture where it omits a cross-field rule."""
    if tool_def["name"] == "edit_energy_config":
        return {
            "operation": "remove_device",
            "target": {"kind": "statistic", "id": "sensor.phx_ghost"},
            "changes": {},
        }
    schema = tool_def.get("inputSchema", {}) or {}
    if tool_def["name"] == "set_device":
        # One device with its changes, or a devices batch: the single form is the baseline.
        schema = {**schema, "properties": {key: value for key, value in schema["properties"].items() if key != "devices"},
                  "required": ["device_id", "changes"]}
    return schema_placeholder("arguments", schema)


async def allow_cold_intent_loading(monkeypatch, store) -> None:
    """Give command recognition a minute, kept through later settings patches.

    A cold intent load on a slow CI runner can outlast the 5 s the setting allows. Every settings
    patch reads all fields back through from_dict, which would clamp a value set directly, so the
    bound is raised for the test and the value is set through a patch.
    """
    timeout_ms = 60000
    monkeypatch.setattr(
        "custom_components.phoenix_mcp.access_key_store.COMMAND_ROUTING_TIMEOUT_MAX_MS", timeout_ms)
    await store.async_patch_settings(command_routing_timeout_ms=timeout_ms)


def qualify_test_decision_model(monkeypatch) -> None:
    """Treat the fixtures' `test-model` at TypeSafe's endpoint as a revision qualified for sequential execution.

    The real registry admits only reviewed JEV revisions there; these fixtures stand for such a
    revision so the routing tests keep exercising execution, while the refusal of unqualified
    revisions has tests of its own.
    """
    from types import MappingProxyType

    from custom_components.phoenix_mcp.routing import decision_provider
    from custom_components.phoenix_mcp.routing.routing_tables import DECISION_TYPESAFE_BASE_URL

    monkeypatch.setattr(decision_provider, "DECISION_SEQUENTIAL_EXECUTION_MODELS", MappingProxyType({
        **decision_provider.DECISION_SEQUENTIAL_EXECUTION_MODELS,
        ("typesafe", DECISION_TYPESAFE_BASE_URL, "test-model"): frozenset({"test-model"}),
    }))


async def decision_write_reply(hass, domain: str, service: str, *, matched: bool, language: str = "en") -> str:
    """The reply after a routed write, local or decision-chosen: HA's translated name of the service that ran."""
    labels = await translation.async_get_translations(hass, language, "services", {domain})
    operation = labels[f"component.{domain}.services.{service}.name"]
    return voice_text(language, "local_operation_matched" if matched else "local_operation_unconfirmed",
                      operation=operation)


# Thread ----------------------------------------------------------------------------------------

THREAD_NETWORK_KEY = "00112233445566778899aabbccddeeff"


def thread_tlv(name: str, xpan: str, channel: int = 15) -> str:
    """An active Thread dataset as border routers hand it over, network key included."""
    def item(kind: int, value: bytes) -> str:
        return f"{kind:02x}{len(value):02x}{value.hex()}"
    return (item(14, (1).to_bytes(8, "big")) + item(0, bytes([0, 0, channel])) + item(2, bytes.fromhex(xpan))
            + item(3, name.encode()) + item(5, bytes.fromhex(THREAD_NETWORK_KEY)) + item(1, bytes.fromhex("1234")))


def thread_router(name: str, xpan: str, address: str, *, vendor: str = "Apple", unconfigured: bool | None = None):
    from homeassistant.components.thread.discovery import ThreadRouterDiscoveryData

    return ThreadRouterDiscoveryData(
        instance_name=name, addresses=["192.0.2.1"], border_agent_id=None, brand=None, extended_address=address,
        extended_pan_id=xpan, model_name="BorderRouter", network_name="MyHome", server=None, thread_version="1.4.0",
        unconfigured=unconfigured, vendor_name=vendor)


# Stored-content hashes -------------------------------------------------------------------------

_ENTRY_ID_KEYS = {"edit_automation": ("automation", "automation_id"), "edit_script": ("script", "script_id"),
                  "edit_scene": ("scene", "scene_id")}
_LAYOUT_TOOLS = frozenset({"set_dashboard_config", "add_dashboard_card", "edit_dashboard_card",
                           "delete_dashboard_card", "patch_dashboard"})


async def current_content_hash(hass, tool: str, args: dict) -> str | None:
    """The content_hash an agent's read of the stored target would return now, None when nothing is stored.

    Reads through the module attributes the handlers call, so a test's patch of a reader applies.
    """
    if tool in _ENTRY_ID_KEYS:
        domain, key = _ENTRY_ID_KEYS[tool]
        entry_id = str(args.get(key) or "").strip()
        if "." in entry_id:
            entry_id = str(_authoring._with_stored_id(hass, {key: entry_id}, domain).get(key) or "")
        current = await _authoring._read_config_entry(hass, domain, entry_id)
        return None if current is None else content_hash(current)
    if tool in _LAYOUT_TOOLS:
        target = args.get("target")
        url_path = (target.get("url_path") if isinstance(target, dict) else None) or args.get("url_path") or None
        try:
            current = await _lovelace.async_get_lovelace_config(hass, url_path, storage_only=True)
        except Exception:  # noqa: BLE001 - an unreadable or absent dashboard has no hash to send
            return None
        return None if current is None else content_hash(current)
    if tool == "edit_blueprint":
        resolved = await hass.async_add_executor_job(
            _blueprint._resolve_blueprint_path, hass, str(args.get("domain") or "").strip().lower(), args.get("path"))
        source = None if resolved is None else await _blueprint._read_blueprint_source(hass, resolved[0])
        return None if source is None else content_hash(source)
    raise ValueError(f"{tool} takes no expected_hash")


async def with_expected_hash(hass, tool: str, args: dict) -> dict:
    """``args`` with the expected_hash of the agent's latest read, for a test that is not about the hash.

    A test that sets expected_hash itself, or a target with nothing stored, keeps its own arguments.
    """
    if "expected_hash" in args:
        return args
    expected = await current_content_hash(hass, tool, args)
    return args if expected is None else {**args, "expected_hash": expected}


def with_health_reads(ctx: SimpleNamespace) -> SimpleNamespace:
    """A stand-in scan context that records a failed read as the real one does."""
    from custom_components.phoenix_mcp.health.context import ScanContext

    if not hasattr(ctx, "shared"):
        ctx.shared = {}
    ctx.could_not_check = lambda section, count=1: ScanContext.could_not_check(ctx, section, count)
    ctx.read_everything = lambda section: ScanContext.read_everything(ctx, section)
    return ctx


def trace_buckets(runs: list | None = None, not_triggered: list | None = None) -> Any:
    """A real TraceBuckets in the shape the installed Home Assistant stores: one ``runs`` and one
    ``not_triggered`` bucket up to 2026.12, a bucket per way a run ended from 2027.1 (an errored run
    under ``error``, the rest under ``finished``)."""
    from homeassistant.components.trace import models
    from homeassistant.util.limited_size_dict import LimitedSizeDict

    def bucket(traces: list) -> LimitedSizeDict:
        held: LimitedSizeDict = LimitedSizeDict(size_limit=10)
        held.update({trace.run_id: trace for trace in traces})
        return held

    runs, not_triggered = list(runs or []), list(not_triggered or [])
    if "runs" in models.TraceBuckets.__dataclass_fields__:
        return models.TraceBuckets(runs=bucket(runs), not_triggered=bucket(not_triggered))  # type: ignore[call-arg]
    failed = [trace for trace in runs if "error" in trace.as_short_dict()]
    sorted_by = {"error": failed, "finished": [trace for trace in runs if trace not in failed],
                 "not_triggered": not_triggered}
    return models.TraceBuckets(buckets={key: bucket(sorted_by.get(key, []))  # type: ignore[call-arg]
                                        for key in models.TRACE_BUCKET_KEYS})


def run_buckets(buckets: Any) -> list:
    """The dicts of a TraceBuckets that hold runs, in either shape, to replace a trace in place."""
    if hasattr(buckets, "buckets"):
        return [held for key, held in buckets.buckets.items() if key != "not_triggered"]
    return [buckets.runs]
