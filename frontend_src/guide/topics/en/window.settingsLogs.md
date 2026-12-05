---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["logging", "record"], "sectionKeywords": { "audit-log": ["audit"], "log-max-entries": ["retention"], "conversation-log": ["history", "retention"], "privacy": ["redact"], "log-client-ip": ["IP address"], "notifications": ["notification", "alert"], "debug-capture-all": ["debug", "integration logs", "Pro"] }, "covers": ["frontend_src/components/LoggingSettings.tsx", "frontend_src/components/ConversationSettings.tsx", "frontend_src/components/NotificationSettings.tsx"] }
---
Choose what Phoenix records, how long it keeps it, and when Home Assistant notifies you. This window also opens from **{{label:logs.logSettings}}** in the {{label:workspace.logs}} workspace.

## {{label:shell.tabAudit}} {#audit-log}

Phoenix records what agents do through it and what administrators change, along with each outcome.

Related: [What the logs record](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

The main switch for both logs. Turning it off stops new entries and grays out the other logging settings. On by default.

Phoenix's sensors keep counting, and notifications still arrive.

### {{label:settings.logAllowedLabel}} {#log-allowed}

Records requests that were carried out. On by default.

### {{label:settings.logDeniedLabel}} {#log-denied}

Records refused, malformed, and unsupported requests, plus requests naming something that doesn't exist. This includes requests that MESA blocks. On by default.

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

Records requests turned away because a key sent too many. On by default.

These three switches affect new entries only. Existing entries stay.

While **{{label:settings.logEnableLabel}}** is on, Phoenix always records requests waiting for approval, your approval decisions, and interrupted requests that might have changed something.

A key's first 30 malformed, unsupported, or rate-limited requests in a minute each get an entry. Any more in that minute share one entry, which counts them in its payload.

Requests refused by permissions or MESA, and those naming something that doesn't exist, never share an entry. Changes that might have run don't share one either.

### {{label:settings.flushIntervalLabel}} {#log-flush}

How often Phoenix saves the audit log to disk: every 5, 10, 15 (default), 30, or 60 minutes, or never. Phoenix also saves it when Home Assistant stops or Phoenix reloads.

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

How many entries the audit log keeps: 100, 1,000, 5,000, or 10,000 (default). Lowering it removes the oldest entries straight away. The copy on disk shrinks at the next save.

Phoenix keeps approval decisions and results, and administrator entries, in a separate list of the same size. Agents' requests never push them out. A request waiting for approval, and its expiry, stay with the key's other requests.

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** keeps a record of what agents say and do. It covers {{label:agentchat.title}} and voice conversations, {{label:settings.aiTaskCard}}, and the tool calls of MCP clients, Assist, and {{label:personas.home_companion.label}}. Review the recordings in the {{label:workspace.logs}} workspace. Off by default. Turning it off keeps what was already recorded.

Recording works only while [{{label:settings.logEnableLabel}}](guide:#log-enable) is on.

Three limits control how much is kept. Each one saves automatically after you change it. When the log goes over a limit, Phoenix removes the oldest conversations first.

### {{label:conversations.limit.entries}} {#conversation-entries}

How many conversations to keep: 1 to 2,000 (default 100).

### {{label:conversations.limit.days}} {#conversation-days}

How many days to keep a conversation: 1 to 365 (default 7).

### {{label:conversations.limit.mb}} {#conversation-size}

How much space the log can use: 1 to 250 MB (default 25). Below the three limits, Phoenix shows how much space the log uses now. A large log takes longer to load when Home Assistant starts, and can use about twice its size in memory.

## {{label:settings.privacySection}} {#privacy}

Choose what the logs show about your home and the people using Phoenix.

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

When off, the audit log's {{label:audit.rowResource}} column shows [redacted], and {{label:conversations.title}} leaves out what was said and done. On by default.

The audit log's payload then keeps only the names of a tool call's arguments, not their values. Other payload text, such as an approval's reason, can still name an entity. The next time Phoenix starts, it removes conversation content already recorded.

### {{label:settings.logClientIpLabel}} {#log-client-ip}

When it's off, both logs hide the caller's IP address. On by default. An address written into a tool call's arguments stays in the audit payload. {{label:agentchat.title}}, voice, Assist, {{label:settings.aiTaskCard}}, {{label:personas.home_companion.label}}, and the {{label:settings.healthLabel}} still show by name.

## {{label:settings.debugCaptureSection}} {#debug-capture}

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}
Keeps the info and debug log records of every integration, including debug logging you turn on yourself. Available only in [Phoenix MCP Pro](guide:topic.pro). Off by default.

Agents can read these records only when [{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read) is set to {{label:caps.modeAllow}}. Phoenix removes passwords and other secrets from each record. A key sees records only for the integrations it can access.

Debug logs can still reveal other clients' requests and devices. Allow it only for keys you trust to see that.

This setting keeps the newest 1,000 records of its own, separate from the records a key keeps after turning up an integration's logging. A busy integration can't push those records out. Turning this setting off deletes the records that only it kept.

## {{label:settings.haNotifications}} {#notifications}

Phoenix can send Home Assistant notifications, which appear in the Home Assistant sidebar.

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

Sends a notification with a link to each request waiting for your approval. It goes away once you decide. On by default. The {{label:shell.tabApprovals}} count on the toolbar shows either way.

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

Notifies you when an access key sends requests faster than its limit allows. Off by default. Each key has one notification, updated at most once a minute.
