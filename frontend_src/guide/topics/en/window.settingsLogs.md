---
{ "id": "window.settingsLogs", "title": "{{label:workspace.logsNotifications}}", "parent": "workspace.settings", "order": 5, "keywords": ["logging", "record"], "sectionKeywords": { "audit-log": ["audit"], "log-max-entries": ["retention"], "conversation-log": ["history", "retention"], "privacy": ["redact"], "log-client-ip": ["IP address"], "notifications": ["notification", "alert"], "debug-capture-all": ["debug", "integration logs", "Pro"] }, "covers": ["frontend_src/components/LoggingSettings.tsx", "frontend_src/components/ConversationSettings.tsx", "frontend_src/components/NotificationSettings.tsx"] }
---
Choose what Phoenix records, how long it keeps it, and when Home Assistant notifies you. This window also opens from **{{label:logs.logSettings}}** in the {{label:workspace.logs}} workspace.

## {{label:shell.tabAudit}} {#audit-log}

Phoenix records what agents do through it and what administrators change, along with each outcome.

Related: [What the logs record](guide:topic.logRecords)

### {{label:settings.logEnableLabel}} {#log-enable}

The main switch for both logs. Disabling it stops new entries and grays out the other audit log settings, the {{label:conversations.title}} settings, {{label:settings.logEntityIdsLabel}}, and {{label:settings.logClientIpLabel}}. On by default.

Phoenix's sensors keep counting, and notifications still arrive.

### {{label:settings.logAllowedLabel}} {#log-allowed}

Records requests that were carried out. On by default.

### {{label:settings.logDeniedLabel}} {#log-denied}

Records refused, malformed, and unsupported requests, plus requests naming something that doesn't exist. This includes requests that a guardrail refuses. On by default.

### {{label:settings.logRateLimitedLabel}} {#log-rate-limited}

Records requests turned away because a key sent too many. On by default.

These three switches affect new entries only.

While logging is on, Phoenix always records requests waiting for approval, your approval decisions, and interrupted requests that might have changed something.

### {{label:settings.flushIntervalLabel}} {#log-flush}

How often Phoenix saves the audit log to disk: every 5, 10, 15 (default), 30, or 60 minutes, or never. Phoenix also saves it when Home Assistant stops or Phoenix reloads.

### {{label:settings.maxLogEntriesLabel}} {#log-max-entries}

How many entries the audit log keeps: 100, 1,000, 5,000, or 10,000 (default). Lowering it removes the oldest entries straight away. The copy on disk shrinks at the next save.

## {{label:conversations.title}} {#conversation-log}

**{{label:conversations.enable}}** keeps a record of what agents say and do. It covers {{label:agentchat.title}} and voice conversations, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, {{label:settings.aiDecisionsHeading}}, and what the {{label:settings.healthLabel}} asks a model. It also covers the tool calls of MCP clients, Assist, and {{label:personas.home_companion.label}}.

Review the recordings in the {{label:workspace.logs}} workspace. Off by default. Disabling it keeps what was already recorded.

Recording works only while [logging is on](guide:#log-enable).

Three limits control how much is kept. Each one saves automatically after you change it. When the log goes over a limit, Phoenix removes the oldest entries first.

### {{label:conversations.limit.entries}} {#conversation-entries}

How many entries to keep: 1 to 2,000 (default 100). Each turn of a chat is one entry, and so is each tool call from an MCP client or Assist.

### {{label:conversations.limit.days}} {#conversation-days}

How many days to keep an entry: 1 to 365 (default 7).

### {{label:conversations.limit.mb}} {#conversation-size}

How much space the log can use: 1 to 250 MB (default 25). Below the three limits, Phoenix shows how much space the log uses now. A large log takes longer to load when Home Assistant starts.

## {{label:settings.privacySection}} {#privacy}

Choose what the logs show about your home and the people using Phoenix.

### {{label:settings.logEntityIdsLabel}} {#log-entity-ids}

When it's off, the audit log's {{label:audit.rowResource}} column shows [redacted], and {{label:conversations.title}} leaves out what was said and done. On by default.

The audit log's payload then keeps only the names of a tool call's arguments, not their values. Other payload text, such as an approval's reason, can still name an entity. The next time Phoenix starts, it removes conversation content already recorded.

### {{label:settings.logClientIpLabel}} {#log-client-ip}

When it's off, the audit log hides the caller's IP address, and {{label:conversations.title}} hides every IP address it records. On by default. An address written into a tool call's arguments stays in the audit payload. {{label:agentchat.title}}, voice, Assist, {{label:settings.aiTaskCard}}, {{label:personas.home_companion.label}}, and the {{label:settings.healthLabel}} still show by name.

### {{label:settings.debugCaptureAllLabel}} {{pro}} {#debug-capture-all}

Keeps the info and debug log records of every integration except Phoenix MCP, including debug logging you enable yourself. Off by default.

Agents can read these records only when [{{label:caps.cap_debug_read.label}}](guide:window.capabilities#debug-read) is set to {{label:caps.modeAllow}}, and only for the integrations their key can access. Phoenix removes the passwords and other secrets it can detect from each record.

Debug logs can still reveal other clients' requests and devices. Set {{label:caps.cap_debug_read.label}} to {{label:caps.modeAllow}} only for keys you trust to see them.

This setting keeps its own newest 1,000 records. A key that raises an integration's log level keeps its records separately, so this setting never pushes them out. Disabling this setting deletes the records that only it kept.

## {{label:settings.haNotifications}} {#notifications}

Phoenix can send notifications that appear in the Home Assistant sidebar.

### {{label:settings.notifyApprovalLabel}} {#notify-approval}

Sends a notification with a link to each request waiting for your approval. It goes away once you decide. On by default. The {{label:shell.tabApprovals}} count on the toolbar shows either way.

### {{label:settings.notifyRateLimitLabel}} {#notify-rate-limit}

Notifies you when an access key sends requests faster than its limit allows. Off by default. Each key has one notification, updated at most once a minute.
