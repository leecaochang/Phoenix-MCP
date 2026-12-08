"""Media browse and search answers as plain data, holding only what the access key may reach.

media_player.browse_media and media_player.search_media answer with Home Assistant's
BrowseMedia and SearchMedia objects. Each listed item carries a media-source ID the key could
play next, so an item is kept only when the same media-source check that gates a call naming
that ID lets it through. Thumbnails are left out, as their URLs can carry an access token.
"""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant

from ..access_key_store import AccessKeyRecord
from ..const import MEDIA_LISTING_ITEMS_MAX
from ..data import PhoenixData
from .camera import media_read_refusal

_ITEM_FIELDS = ("title", "media_class", "media_content_type", "media_content_id", "can_play", "can_expand",
                "can_search")


def media_listing_response(
    response: Any, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData,
) -> Any:
    """A service response with each BrowseMedia or SearchMedia value made plain data; anything else as it was."""
    if not isinstance(response, dict) or "media_player" not in hass.config.components:
        return response
    # Local: optional component, imported only when it is loaded.
    from homeassistant.components.media_player import BrowseMedia, SearchMedia

    out: dict[Any, Any] = {}
    for key, value in response.items():
        if isinstance(value, BrowseMedia):
            out[key] = _browsed(value, access_key, hass, data)
        elif isinstance(value, SearchMedia):
            items, more = _items(value.result, access_key, hass, data)
            out[key] = {"result": items, **({"more": more} if more else {})}
        else:
            out[key] = value
    return out


def _reachable(item: Any, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData) -> bool:
    """Whether a call naming this item's ID would pass the media-source check."""
    content_id = getattr(item, "media_content_id", None)
    return media_read_refusal("media_player", {"media_content_id": content_id}, access_key, hass, data) is None


def _fields(item: Any) -> dict[str, Any]:
    return {name: getattr(item, name, None) for name in _ITEM_FIELDS}


def _items(children: Any, access_key: AccessKeyRecord, hass: HomeAssistant,
           data: PhoenixData) -> tuple[list[dict[str, Any]], int]:
    """The reachable items, at most MEDIA_LISTING_ITEMS_MAX, and how many reachable ones were cut.

    An unreachable item is left out without a count, so the answer says nothing of what is hidden.
    """
    reachable = [child for child in children or () if _reachable(child, access_key, hass, data)]
    return [_fields(child) for child in reachable[:MEDIA_LISTING_ITEMS_MAX]], max(0, len(reachable) - MEDIA_LISTING_ITEMS_MAX)


def _browsed(media: Any, access_key: AccessKeyRecord, hass: HomeAssistant, data: PhoenixData) -> dict[str, Any]:
    """One browsed folder: its own fields and its reachable children.

    The folder itself was named by the call, which the same check already let through.
    """
    children, more = _items(media.children, access_key, hass, data)
    body = {**_fields(media), "children": children}
    if more:
        body["more"] = more
    return body
