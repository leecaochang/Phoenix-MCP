---
{ "id": "topic.logRecords", "title": "What the Logs Record", "parent": "workspace.logs", "order": 10, "keywords": ["audit", "history", "retention", "privacy", "redaction"], "sectionKeywords": { "audit-entries": ["tool call", "admin", "approval", "MESA"], "admin-entries": ["old value", "new value", "changed", "omitted", "created", "deleted"], "not-audited": ["missing", "401", "unauthorized"], "outcomes": ["allowed", "denied", "rate limited", "pending approval", "invalid request", "not found", "not implemented", "cancelled", "outcome unknown"], "audit-keeping": ["retention", "storage", "disk", "wipe"], "conversation-sources": ["agent chat", "voice", "AI Task", "data generation", "image generation", "Assist", "MCP client", "Home Companion", "Health Checkup"], "conversation-contents": ["tool result", "provider", "model", "secrets", "codes"], "conversation-keeping": ["retention", "storage", "limits"], "linked": ["request ID", "approval ID"] }, "covers": ["custom_components/phoenix_mcp/audit.py", "custom_components/phoenix_mcp/admin/audit_payload.py", "custom_components/phoenix_mcp/conversation_log.py", "custom_components/phoenix_mcp/mesa_audit.py", "custom_components/phoenix_mcp/provider_error_text.py", "custom_components/phoenix_mcp/const.py"] }
---
Phoenix keeps two logs. The audit log is a short record of actions and their outcomes. When the {{label:conversations.title}} is on, it keeps what agents said and did.

## What makes an audit entry {#audit-entries}

- Agent actions: each tool call from an MCP client, {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, Assist, {{label:settings.aiTaskCard}}, or {{label:personas.home_companion.label}}. The entry holds the tool's name and arguments, never its result.
- Phoenix's AI models: entries for actions from {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:personas.home_companion.label}}, or the decision provider also name the provider and model that asked. See both names in [{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry).
- Other MCP requests: listing tools, starting and ending a session, and requests a key wasn't allowed to make. If an app disconnects during a change, an entry named `request/cancelled` records it.
- Evaluate actions: each `ai_task/evaluate` call and refusal, under the access key that {{label:settings.aiDecisionsHeading}} uses. A refusal's entry gives the reason, but no entry holds the questions or data.
- Image generation: each `ai_task/generate_image` task and refusal, under the access key that {{label:settings.aiImageCard}} uses. Each entry names the cameras and images the task sent, but holds neither the instructions nor the picture.
- Pictures for {{label:settings.aiTaskCard}}: an `ai_task/generate_data` entry names the cameras and images a task sends to its provider, or that Phoenix refuses to send. The entry doesn't hold them.
- MESA blocks: an extra entry for each entity MESA refused. These need the `mesa_core.audit` logger at its default level, INFO. If you raise its level in Home Assistant's logger settings, these entries stop, but MESA still blocks.
- OAuth sign-ins: each sign-in an app completes, and each refused code or token that belongs to a key. In [{{label:workspace.logDetails}}](guide:window.logDetails#audit-entry), entries for a signed-in app's requests also name the app.
- Health Checkup: a `health/scan` entry for each scan, and a `health/check` entry each time **{{label:health.checkAgain}}** runs a section that is on. Both count findings and items checked, but name no entity. Tool calls the scan makes get their own entries.
- Approvals: each request queued for approval, and what happened to it: approved, carried out, rejected, cancelled, or failed. The entry for a cancellation gives the reason, such as a rotated key or a removed sign-in.
- Your changes in the panel: access keys, permissions, settings, MESA profiles, restores, wipes, Health scans, and other administrator actions. Each names the administrator, not an access key, and shows [what you changed](guide:#admin-entries).

## What your changes show {#admin-entries}

The payload of an entry for your own change depends on what you did:

- An entry for a change lists each value that changed, with its old and new value, and leaves out the rest. For a list, it shows what you added and removed.
- Something you create or delete shows its ID and name, so the entry still names it after it's gone.
- An action, such as rotating a key, starting a scan, or approving a sign-in, shows what it acted on and the choices you made.
- A large change, such as a whole permission tree, shows as many changes as fit in the entry and counts the rest in `omitted`.

These entries never include a key's secret, a provider's API key, or a sign-in code.

Phoenix records a settings change even when that change turns off the audit log.

## What isn't recorded {#not-audited}

Phoenix doesn't record:

- Requests without a valid access key
- Requests while Phoenix is starting or stopped by the kill switch
- Chat or voice turns that call no tool
- Most panel reads
- A token an app renews for a sign-in it already has
- Entries your [logging settings](guide:window.settingsLogs#audit-log) turn off

Turn on the [{{label:conversations.title}}](guide:window.settingsLogs#conversation-log) to see the conversations themselves.

## Outcomes {#outcomes}

- {{label:audit.outcomeAllowed}}: carried out.
- {{label:audit.outcomeDenied}}: permissions or MESA refused the request, or its approval expired, failed, or was rejected or cancelled.
- {{label:audit.outcomePendingApproval}}: waiting for your approval in [{{label:shell.tabApprovals}}](guide:workspace.approvals).
- {{label:audit.outcomeRateLimited}}: the key sent too many requests. If that's expected, raise its limit in [{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting).
- {{label:audit.outcomeInvalidRequest}}, {{label:audit.outcomeNotFound}}, and {{label:audit.outcomeNotImplemented}}: the request was malformed, named something that doesn't exist, or asked for something Phoenix doesn't do. A change Phoenix couldn't confirm is also {{label:audit.outcomeInvalidRequest}}, even though it might have landed. Check it in Home Assistant.
- {{label:audit.outcomeCancelled}} and {{label:audit.outcomeUnknown}}: the app left, or lost its permission, before the request finished. {{label:audit.outcomeCancelled}} means nothing reached your home. {{label:audit.outcomeUnknown}} means the change might have run, so check it in Home Assistant.

Choose which outcomes Phoenix records in the [audit log settings](guide:window.settingsLogs#audit-log).

## How long audit entries are kept {#audit-keeping}

The audit log keeps the newest 10,000 entries by default. It saves them to disk every 15 minutes and when Home Assistant stops. Change both in [{{label:workspace.logsNotifications}}](guide:window.settingsLogs#log-max-entries).

Phoenix stores approval decisions, approval results, and your changes in the panel separately, and keeps up to the same number of them. Requests from agents never push them out. A request waiting for approval, and its expiry, stay with the agent's other requests.

For each key, only the first 30 malformed, unsupported, or rate-limited requests in a minute get their own entry. The others in that minute share one entry, which counts them by outcome. Permission refusals, requests that name something missing, and changes that might have run are never grouped this way.

The panel has no button that clears only the audit log, and removing Phoenix keeps it. To clear it, wipe Phoenix's data with **{{label:settings.wipeCoreLabel}}** selected in [{{label:workspace.safety}}](guide:window.settingsSafety#wipe-core).

## What the Conversation Log records {#conversation-sources}

- {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, and {{label:settings.aiTaskCard}}: each turn, with your words, the reply, and every tool call.
- {{label:settings.aiImageCard}}: each task's instructions, the cameras and images it sent, the prompt the model rewrote, and the picture's type and size.
- MCP clients, Assist, and {{label:personas.home_companion.label}}: each tool call and its result. Phoenix doesn't see what anyone typed there, so the log has no prompt.
- {{label:conversations.source.health}}: each time a checkup asks a model, what Phoenix sent and the model's answer. The checkup's own tool calls appear only in the audit log.

Soon after an image task finishes, its entry links to the saved picture. The entry shows a small preview and the picture's location in the Home Assistant Media panel. If you delete the picture, the preview shows it as removed.

Work done inside a turn, such as an approved action carried out later, joins that turn. Agent Chat turns in one chat are grouped together.

## What a conversation holds {#conversation-contents}

A conversation holds each tool call and its result, changes with their state before and after, approvals, errors, and the route a request took. Entries from {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and {{label:conversations.source.health}} also name the AI provider and model.

A tool result is recorded as the AI received it. If the access key behind the call can't read an entity, the result shows `<redacted-entity>` in its place. An approval is recorded as {{label:shell.tabApprovals}} shows it, with every entity named. With [{{label:settings.logEntityIdsLabel}}](guide:window.settingsLogs#log-entity-ids) off, Phoenix doesn't record conversation content.

Some tools hide values from the AI. Examples are passwords in YAML configuration, secrets in log lines, file paths in a crash log, and the webhook ID of an automation run. When a tool hides a value, the entry keeps both versions. **{{label:conversations.details}}** shows the result as the tool read it. **{{label:conversations.agentCopy}}** shows what the AI received.

Only administrators can open this log. It keeps passwords and alarm or lock codes as written. Before saving, Phoenix hides what signs someone in, such as Phoenix access keys, access tokens, sign-in headers, API keys for AI providers, and private keys. With [{{label:settings.logClientIpLabel}}](guide:window.settingsLogs#log-client-ip) off, it also hides IP addresses.

Phoenix notes that an image or file was included but doesn't store it. It also leaves out the instructions it gives the AI, so a request to the AI provider shows only your message. Token usage appears in the routing statistics, not in this log.

## How long conversations are kept {#conversation-keeping}

By default, Phoenix keeps the newest 100 conversations, up to 25 MB, for up to 7 days. Change the limits in [{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log). An entry that's too large keeps its outcome but drops some detail.

Phoenix saves new conversations about every 30 seconds. A crash or power loss might lose the last 30 seconds.

Clear the log with **{{label:conversations.clear}}** in the {{label:conversations.title}} window. A core data wipe clears it too.

## Finding the same request in both logs {#linked}

Both logs use the same request ID for a tool call and the same ID for an approval. The same goes for {{label:settings.aiImageCard}} tasks, Evaluate actions, and the pictures a {{label:settings.aiTaskCard}} task sends. Filter the audit log by **{{label:audit.rowRequestId}}** or **{{label:audit.rowResource}}**, or search the {{label:conversations.title}} for the ID.

When Phoenix carries out an approval, it logs it under the ID of the request that asked for it. It does the same for one it cancels, unless the cancellation happens as you try to approve it. Approval entries also hold the approval's ID, even when entity names are hidden.
