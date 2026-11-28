"""The device a request speaks for, as a hint for native target matching and the area prompt.

An MCP client names its device with the Home-Assistant-Device-Id header or the
io.home-assistant/device_id request metadata, as Core's MCP server reads them; Home
Assistant's conversation ingress names it for Assist and the voice agent. The value comes
from the client, so it is never authority: it counts only for a device the access key can
read, and it only chooses among targets the key could already reach. Any other value reads as
no device, so no answer shows whether a device exists.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, NamedTuple

from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import floor_registry as fr

from .access_key_store import AccessKeyRecord
from .const import INTENT_PREFERENCE_KEY, MCP_DEVICE_ID_MAX_CHARS, MCP_DEVICE_ID_META
from .device_semantics import device_registry_snapshot
from .policy_engine import Permission, resolve_device_registry_access
from .request_authority import requested_device

_DEVICE_ID = re.compile(rf"[A-Za-z0-9_-]{{1,{MCP_DEVICE_ID_MAX_CHARS}}}")


class DeviceArea(NamedTuple):
    """The area, and its floor when it has one, of a device the access key can read."""

    area_id: str
    area_name: str
    floor_id: str | None
    floor_name: str | None


def shaped_device_id(value: object) -> str | None:
    """Return a device ID in the shape Core's IDs take, or None for anything else."""
    if isinstance(value, str) and _DEVICE_ID.fullmatch(value):
        return value
    return None


@contextmanager
def speaking_for(device_id: object) -> Iterator[None]:
    """Name the requesting device for an internal surface's turn, as a client's header does."""
    token = requested_device.set(shaped_device_id(device_id))
    try:
        yield
    finally:
        requested_device.reset(token)


def message_device_id(params: object) -> str | None:
    """The device one message names: its request metadata when the key is there, even null,
    otherwise the request's header, as Core's MCP server decides."""
    meta = params.get("_meta") if isinstance(params, dict) else None
    if isinstance(meta, dict) and MCP_DEVICE_ID_META in meta:
        return shaped_device_id(meta[MCP_DEVICE_ID_META])
    return shaped_device_id(requested_device.get())


def readable_device_id(hass: HomeAssistant, access_key: AccessKeyRecord, device_id: object) -> str | None:
    """Return the device ID when this key can read that device; an unknown, hidden or
    malformed one gives None."""
    device_id = shaped_device_id(device_id)
    if device_id is None:
        return None
    if resolve_device_registry_access(device_id, access_key, hass) not in (Permission.READ, Permission.WRITE):
        return None
    return device_id


def device_area(hass: HomeAssistant, access_key: AccessKeyRecord, device_id: object) -> DeviceArea | None:
    """Return the effective area of a device this key can read, or None.

    An unknown, hidden or malformed device, and one with no area, all give None.
    """
    device_id = readable_device_id(hass, access_key, device_id)
    if device_id is None:
        return None
    area_id = device_registry_snapshot(hass).effective_area_id(device_id)
    area = ar.async_get(hass).async_get_area(area_id) if area_id else None
    if area is None:
        return None
    floor = fr.async_get(hass).async_get_floor(area.floor_id) if area.floor_id else None
    return DeviceArea(area.id, area.name, floor.floor_id if floor else None, floor.name if floor else None)


def area_prompt_line(area: DeviceArea | None) -> str | None:
    """Core's line telling the model which area generic commands target, or None."""
    if area is None:
        return None
    where = f"{area.area_name} (floor {area.floor_name})" if area.floor_name else area.area_name
    return f"You are in area {where} and all generic commands like 'turn on the lights' should target this area."


def with_intent_preference(args: dict[str, Any], area: DeviceArea | None) -> dict[str, Any]:
    """Bind the device's area into a native tool's arguments; without an area they are unchanged."""
    if area is None:
        return args
    return {**args, INTENT_PREFERENCE_KEY: {"area_id": area.area_id, "floor_id": area.floor_id}}


def stored_intent_preference(args: object) -> tuple[str | None, str | None] | None:
    """Read a bound preference back as (area_id, floor_id); a wrong shape is no preference."""
    bound = args.get(INTENT_PREFERENCE_KEY) if isinstance(args, dict) else None
    if not isinstance(bound, dict):
        return None
    area_id, floor_id = bound.get("area_id"), bound.get("floor_id")
    if not isinstance(area_id, str) or not area_id or not (floor_id is None or isinstance(floor_id, str)):
        return None
    return area_id, floor_id
