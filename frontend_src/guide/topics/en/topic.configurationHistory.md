---
{ "id": "topic.configurationHistory", "title": "What {{label:shell.tabChanges}} Records", "parent": "workspace.changes", "order": 10, "keywords": ["history", "versions", "retention", "undo", "recovery"], "sectionKeywords": { "restore": ["undo", "revert", "recreate"], "not-recorded": ["missing", "dashboard resources", "calendar"], "recovery": ["safety copy", "restore_configuration"], "pro": ["Pro", "file", "YAML", "ESPHome", "configuration.yaml"] }, "covers": ["custom_components/phoenix_mcp/version_store.py", "custom_components/phoenix_mcp/tool_common.py", "custom_components/phoenix_mcp/tools/restore.py", "custom_components/phoenix_mcp/config_recovery.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/config_reconciliation.py", "custom_components/phoenix_mcp/recovery_storage.py", "custom_components/phoenix_mcp/template_recovery.py", "custom_components/phoenix_mcp/template_snapshots.py"] }
---
After an agent's write succeeds, Phoenix records the change, with the item as it was before and after. It records changes you approve in {{label:shell.tabApprovals}} the same way, but nothing for requests you reject.

## What is recorded {#recorded}

- Automations, scripts, and scenes
- Helpers, including zones, tags, and people, and the settings of integration-based helpers
- Dashboard layouts and the Energy dashboard
- Blueprints
- Entity and device registry edits, integration names and options, and changes to subentries, such as an AI agent's name or settings
- Zigbee device settings, bindings, reporting, and groups
- Areas, floors, labels, and categories
- Statistics repairs
- Restores from this panel, as rollbacks

## What isn't recorded {#not-recorded}

Changes made outside Phoenix, in Home Assistant itself, aren't recorded. Neither are actions on devices, calendar events, to-do items, the dashboard list, or dashboard resources.

A removed to-do item can't be brought back. Before you approve a removal, check the items.

Some records only show what happened and can't be restored, such as a Zigbee change or the removal of a device or an integration.

## How long it's kept {#retention}

Phoenix keeps the 20 newest changes to each item through restarts, with no time limit. If Phoenix can't save a record, for example because the disk is full, the agent's reply warns you. After a restart, that record might be missing. To clear all records, use **{{label:settings.wipeCoreLabel}}** in [{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core).

Records hold the configuration as it was, so a restore can put it back. Only administrators can see them.

## What a restore can put back {#restore}

- Automations, scripts, scenes, helpers, and blueprints: Phoenix puts the chosen version back, or recreates a deleted item under its original ID. Of the integration-based helpers, only a deleted Template helper comes back.
- Dashboards: Phoenix puts the layout back but doesn't recreate a deleted dashboard.
- Entities and devices: their names, areas, labels, and similar registry details. A deleted entity can't be recreated.
- Areas, floors, labels, and categories: only while the same item still exists.
- The Energy dashboard: its whole configuration.
- Statistics: a sum or unit is put back. If no statistic now has its ID, a deleted statistic comes back from its safety copy.

A restore usually replaces the whole helper, which removes any fields added since the change. An automation, script, or scene that uses `!secret`, `!include`, or similar tags can't be restored. Neither can a blueprint over 100,000 bytes.

## Safety copies {#recovery}

Before some writes, such as changes to dashboards, dashboard resources, blueprints, helpers, the Energy dashboard, or statistics, Phoenix also saves a safety copy. It is separate from {{label:shell.tabChanges}}. If a write might not have finished, Phoenix asks in {{label:shell.tabApprovals}} whether to put the copy back. **{{label:settings.wipeCoreLabel}}** keeps the safety copies.

If a safety copy dates from before a dashboard, dashboard resource, or blueprint existed, restoring it deletes that item. The review says so, and Phoenix first saves a safety copy of the item, including a dashboard's views.

If a change's safety copy would hold a secret, or a dashboard layout is nested more than 100 levels deep, Phoenix refuses the change. For a dashboard, the agent's reply names the place in the layout. Ordinary card settings such as `max_tokens` or a `session` label don't count as secrets.

Phoenix checks unfinished writes every 30 seconds and at startup. It keeps up to 256 safety copies, each up to 1 MiB. Resolved copies are kept for 30 days, and at most 20 per item.

## Files and YAML in Pro {{pro}} {#pro}

Phoenix MCP Pro also records writes to text files in the `www`, `themes`, and `custom_templates` folders, to your YAML configuration, and to ESPHome device files. Restore them from {{label:shell.tabChanges}} like other records, except a file over 100,000 bytes. Before Pro writes a text file or your YAML configuration, it saves a safety copy.

If you switch back to the Marketplace edition, {{label:shell.tabChanges}} keeps these records as history only. Copy the text you need from a record and apply it by hand.
