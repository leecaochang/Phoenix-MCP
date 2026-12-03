"""Whether MESA prohibits an entity for a Health grant, asked each time the grant reads it.

A scan keeps the Prohibited entities it saw for its own filtering, but a grant outlives its scan:
a profile changed since, a tightening that depends on the time of day, a grant started before
any scan or a report cleared since would otherwise let it read an entity MESA prohibits now.
"""

from __future__ import annotations

from homeassistant.core import HomeAssistant

from ..access_key_store import AccessKeyRecord
from ..const import DOMAIN, MESA_MODE_OFF
from ..mesa import entity_control_mode


def mesa_prohibits(hass: HomeAssistant, key: AccessKeyRecord, entity_id: str) -> bool:
    """Whether MESA's current policy for this grant makes the entity Prohibited.

    False while MESA is off or has no runtime, as for the scan's own snapshot.
    """
    data = hass.data.get(DOMAIN)
    runtime = getattr(data, "mesa", None)
    if data is None or runtime is None or data.store.get_settings().mesa_mode == MESA_MODE_OFF:
        return False
    return entity_control_mode(runtime, key, entity_id) == "prohibited"
