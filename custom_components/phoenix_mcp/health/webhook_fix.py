"""The call that closes a webhook trigger open to the internet: ``local_only`` turned on, nothing else.

Readers mask the webhook ID, so an agent's copy of the automation could not be written back. The
Health manager builds this edit_automation call from the stored entry instead, when the panel's
button queues the fix for an administrator's approval.
"""

from __future__ import annotations

import json
from typing import Any

from homeassistant.core import HomeAssistant

from .. import yaml_includes
from ..helpers import content_hash


async def webhook_local_only_call(hass: HomeAssistant, fix_record: Any) -> dict[str, Any] | None:
    """The edit_automation call that turns on local_only in the automation's webhook triggers and
    changes nothing else, built from its stored entry and bound to its content_hash; None when it
    cannot be read or holds none."""
    automation_id = str((fix_record or {}).get("target") or "")
    if not automation_id:
        return None
    config = await hass.async_add_executor_job(
        yaml_includes.read_entry, hass.config.config_dir, "automation", automation_id)
    if not isinstance(config, dict):
        return None
    # The hash of the entry read here, so the approved edit is refused if it changes before then.
    expected_hash = content_hash(config)
    config = json.loads(json.dumps(config))
    key = "triggers" if "triggers" in config else "trigger"
    raw = config.get(key)
    triggers = raw if isinstance(raw, list) else [raw]
    changed = False
    for trigger in triggers:
        if isinstance(trigger, dict) and trigger.get("trigger", trigger.get("platform")) == "webhook" \
                and trigger.get("local_only") is False:
            trigger["local_only"] = True
            changed = True
    if not changed:
        return None
    config.pop("id", None)
    return {"automation_id": automation_id, "config": config, "expected_hash": expected_hash}
