"""The call that closes a webhook trigger open to the internet: ``local_only`` turned on, nothing else.

Readers mask the webhook ID, so an agent's copy of the automation could not be written back. The
Health manager builds this edit_automation call from the stored entry instead, when the panel's
button queues the fix for an administrator's approval.
"""

from __future__ import annotations

from collections.abc import Mapping
import hmac
from itertools import combinations
import json
from typing import Any

from homeassistant.core import HomeAssistant

from .. import yaml_includes
from ..helpers import content_hash

# Webhook triggers a call may have turned on, tried in every combination to find the stored entry;
# an automation with more open webhooks than this is fixed in Home Assistant instead.
_MAX_TURNED_ON = 8


def _webhook_triggers(config: dict[str, Any]) -> list[Any]:
    """The trigger objects of an automation config, in the one list the call edits in place."""
    raw = config.get("triggers" if "triggers" in config else "trigger")
    return raw if isinstance(raw, list) else [raw]


def _is_webhook(trigger: Any) -> bool:
    return isinstance(trigger, dict) and trigger.get("trigger", trigger.get("platform")) == "webhook"


def webhook_fix_confined(_paths: tuple[str, ...], args: Mapping[str, Any]) -> bool:
    """Whether an edit_automation call is one webhook_local_only_call builds: the entry whose
    content_hash it carries, with local_only turned on in open webhook triggers and nothing else.
    Any other config is refused, so the finding authorizes only that change.
    """
    automation_id, config, expected = args.get("automation_id"), args.get("config"), args.get("expected_hash")
    if not (isinstance(automation_id, str) and isinstance(config, dict) and isinstance(expected, str)) \
            or "id" in config:
        return False
    turned = [index for index, trigger in enumerate(_webhook_triggers(config))
              if _is_webhook(trigger) and trigger.get("local_only") is True]
    if not turned or len(turned) > _MAX_TURNED_ON:
        return False
    for size in range(1, len(turned) + 1):
        for chosen in combinations(turned, size):
            stored = json.loads(json.dumps(config))
            triggers = _webhook_triggers(stored)
            for index in chosen:
                triggers[index]["local_only"] = False
            stored["id"] = automation_id
            if hmac.compare_digest(content_hash(stored), expected):
                return True
    return False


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
    changed = False
    for trigger in _webhook_triggers(config):
        if _is_webhook(trigger) and trigger.get("local_only") is False:
            trigger["local_only"] = True
            changed = True
    if not changed:
        return None
    config.pop("id", None)
    return {"automation_id": automation_id, "config": config, "expected_hash": expected_hash}
