---
{ "id": "window.attention", "title": "{{label:attention.title}}", "parent": "topic.windows", "order": 22, "keywords": ["unknown outcome", "interrupted", "blocked writes", "review"], "sectionKeywords": { "actions": ["check a previous action", "unknown", "calendar"], "review": ["mark reviewed", "show in audit log", "blocked", "write refused"], "problems": ["MESA could not start", "calendar history"], "window": ["show needs attention", "close"] }, "covers": ["frontend_src/components/AttentionPanel.tsx", "frontend_src/shell/Shell.tsx", "custom_components/phoenix_mcp/admin/changes.py", "custom_components/phoenix_mcp/agent_recovery.py"] }
---
This window lists issues Phoenix can't settle by itself. It appears over the workspace while there's something to check, and goes away when the list is empty. It checks for new items every 15 seconds.

## Actions with an unknown outcome {#actions}

An action appears here if it reached Home Assistant, but Phoenix never learned whether it worked. This happens when a conversation is cut off, an external app disconnects during a change, or Home Assistant restarts mid-action. It also happens when {{label:shell.agentChat}} makes a change Phoenix can't confirm.

Each item shows the access key, the tool, and when the action started. A calendar change with an unknown outcome is listed the same way.

Until you review it, that access key can't make any more changes. Apps that connect with it can still use read tools. However, {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, and {{label:settings.aiTaskCard}} refuse every request that needs the AI model, even a question.

The window doesn't list a change you rejected, or one that Phoenix refused before writing anything. If an app disconnects while it waits for your approval, the request isn't listed here but stays in {{label:shell.tabApprovals}}.

While one of a key's changes is running, Phoenix refuses other changes from that key, but reads continue.

## Reviewing an action {#review}

Check in Home Assistant whether the action happened. For an agent's action, **{{label:attention.showInAudit}}** opens the {{label:shell.tabAudit}} at that request.

Then select **{{label:attention.continue}}**, select **{{label:attention.checked}}**, and confirm. Phoenix doesn't repeat or undo the action. The key can make changes again, and the audit log records your review.

## Problems that need a fix {#problems}

- {{label:attention.mesaTitle}}: Phoenix pauses protected changes while MESA is on. Check the Home Assistant log, and if it says the profile storage is corrupt, [follow the recovery steps](guide:topic.mesaCoverage#storage). Then reload Phoenix from **Settings** > **Devices & services**.
- {{label:attention.mesa_renameTitle}}: the profile still applies. To save it under the new ID, check the Home Assistant log for a storage error. Then reload Phoenix from **Settings** > **Devices & services**.
- {{label:attention.calendar_storageTitle}}: check the Home Assistant log for storage errors. Phoenix pauses calendar changes until it can read its saved calendar history again.
- {{label:attention.audit_storageTitle}}: recent audit entries exist only in memory, so a restart would lose them. Before you restart, check the Home Assistant log for a disk or storage error and fix it.

These go away by themselves once the problem is fixed.

## Closing the window {#window}

After you close the window, it stays hidden in this workspace until a new item arrives. **{{label:workspace.showAttention}}** in **{{label:workspace.options}}** brings it back. So do **{{label:workspace.restoreOriginal}}** and **{{label:workspace.restorePanelDefaults}}**. On a phone, close it from its title bar.
