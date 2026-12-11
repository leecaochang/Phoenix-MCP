---
{ "id": "window.conversationLog", "title": "{{label:conversations.title}}", "parent": "workspace.logs", "order": 2, "keywords": ["conversations", "chat history", "transcript"], "sectionKeywords": { "recording": ["record conversations", "turn on", "off", "enable"], "list": ["prompt", "turns", "tool calls", "changes", "load more"], "filters": ["search", "source", "outcome", "date"], "updates": ["pause", "refresh"], "clear": ["delete history", "erase"] }, "covers": ["frontend_src/views/ConversationsView.tsx", "frontend_src/ui/table/ConfigTable.tsx", "custom_components/phoenix_mcp/conversation_log.py", "custom_components/phoenix_mcp/admin/logs.py"] }
---
This window shows what agents said and did, newest first. Turns from one chat in {{label:shell.agentChat}} show as one conversation.

Related: [What the Logs Record](guide:topic.logRecords#conversation-sources)

## Enabling recording {#recording}

The log is empty until you enable **{{label:conversations.enable}}** in [{{label:workspace.logsNotifications}}](guide:window.settingsLogs#conversation-log). Select **{{label:logs.logSettings}}** on the toolbar to open that window over the logs. Recording is off by default.

## The list {#list}

Each row shows the first thing asked, the outcome, where it came from, and how many turns, tool calls, and changes it holds. Select a row to read it in [{{label:workspace.logDetails}}](guide:window.logDetails).

A row that shows a tool's name instead of a prompt is a tool call from an MCP client, Assist, or {{label:personas.home_companion.label}}. These clients don't send what the person said.

A {{label:conversations.source.health}} row shows the checkup step that asked the model, such as {{label:conversations.healthStep.summary}}. Open the row in {{label:workspace.logDetails}} to see what Phoenix sent to the model.

The list shows 25 conversations at a time. Select **{{label:common.loadMore}}** for more. Load all you need before you sort by another column, because sorting covers only the rows loaded so far.

## {{label:logs.filters}} {#filters}

Narrow the list by source, outcome, and date. The search looks through what was said, tool names and arguments, and the results the AI received. A match anywhere in a conversation shows the whole conversation.

Hiding the filters stops them from applying until you show them again.

## Live updates {#updates}

While the list is shown, it updates every 5 seconds, and so does an open conversation in {{label:workspace.logDetails}}. To stop the updates while you read, select **{{label:logs.pauseUpdates}}**. While updates are paused, select **{{label:common.refresh}}** to load the newest conversations once.

## {{label:conversations.clear}} {#clear}

Deletes every recorded conversation, including any the filters hide. Phoenix asks you to confirm first, and you can't undo the deletion. The audit log records it. A conversation in progress stops being recorded, and existing backups keep their copies.
