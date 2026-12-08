---
{ "id": "window.logDetails", "title": "{{label:workspace.logDetails}}", "parent": "workspace.logs", "order": 3, "keywords": ["entry", "record", "payload", "transcript"], "sectionKeywords": { "step": ["previous", "next", "view conversation", "request ID"], "audit-entry": ["payload", "request ID", "arguments"], "conversation": ["turns", "copy", "raw data", "technical details", "tool result"] }, "covers": ["frontend_src/shell/logDetails.tsx", "frontend_src/components/AuditEntry.tsx", "frontend_src/components/ConversationRecord.tsx", "frontend_src/components/DetailParts.tsx"] }
---
This window shows the whole record you selected in the [{{label:shell.tabAudit}}](guide:window.auditLog) or the [{{label:conversations.title}}](guide:window.conversationLog).

## Stepping through records {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through the log in the order it shows now. They also reach entries that arrive later, and follow the log when you sort it again.

When an audit entry's request is part of a conversation, **{{label:audit.viewConversation}}** appears next to these buttons. Select it to open the conversation in this window. If the [{{label:conversations.title}}](guide:window.conversationLog) has already loaded that conversation's row, Phoenix also highlights the row there.

## An audit entry {#audit-entry}

You see the entry's fields, including its {{label:audit.rowRequestId}}. A tool call also shows its {{label:audit.rowPayload}}: the tool's name and arguments, with passwords, tokens, keys, and alarm or lock codes hidden. Long payloads are cut short. Select **{{label:conversations.copy}}** in the {{label:audit.rowPayload}} box to copy the payload as it was saved.

For your own changes in the panel, the {{label:audit.rowPayload}} shows [what you changed](guide:topic.logRecords#admin-entries).

If you renamed the access key after the entry was recorded, its earlier name shows in parentheses after the current one.

A request from an app that signed in with OAuth shows {{label:audit.rowOAuthApp}}: the name the app gave itself, then the address it signed in through. Phoenix checks only the address, so trust that part.

A request made by one of Phoenix's AI models shows its {{label:conversations.providerLabel}} and {{label:conversations.modelLabel}}. These requests come from {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, {{label:personas.home_companion.label}}, and the decision provider. If the request waited for approval, the entries that record the outcome name the same model.

## A conversation {#conversation}

The heading sums up the conversation: where it came from, when, and how many turns, tool calls, and changes it holds. Its turns follow, oldest first, 25 at a time.

Each turn shows what was asked, each tool call with its result, changes with their before and after, and the reply. Long text is folded. **{{label:conversations.copy}}** copies a block of text.

**{{label:conversations.details}}** and **{{label:conversations.technical}}** show the record in a readable layout. A crash dump or log message keeps its line breaks there. In either view, **{{label:conversations.copy}}** copies the record as it was saved.
