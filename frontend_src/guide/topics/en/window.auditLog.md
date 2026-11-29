---
{ "id": "window.auditLog", "title": "{{label:shell.tabAudit}}", "parent": "workspace.logs", "order": 1, "keywords": ["audit", "requests", "history"], "sectionKeywords": { "list": ["columns", "sort", "load more", "MESA advisory", "source"], "filters": ["outcome", "access key", "time", "method", "resource", "request ID", "search"], "updates": ["pause", "refresh", "live"], "attention": ["needs attention", "show in audit log"] }, "covers": ["frontend_src/views/AuditView.tsx", "frontend_src/components/AuditEntry.tsx", "frontend_src/utils/audit_source.ts", "frontend_src/ui/table/ConfigTable.tsx", "custom_components/phoenix_mcp/admin/logs.py"] }
---
This window lists the actions agents and administrators took through Phoenix, newest first.

Related: [What the Logs Record](guide:topic.logRecords)

## The list {#list}

Select an entry to read it in [{{label:workspace.logDetails}}](guide:window.logDetails). Use the Up and Down Arrow keys to move through the list.

- {{label:audit.rowAccess}} says whether the key used its permissions or [pass-through](guide:topic.passThrough).
- {{label:audit.rowMesa}} shows {{label:mesa.modeAdvisory}} when MESA warned the agent but let the action run.
- {{label:audit.rowIp}} is the caller's IP address, or the Phoenix feature that made the call, such as {{label:agentchat.title}}.
- {{label:audit.colAccessKey}} shows the key's current name, even after it's renamed.

The log loads 100 entries at a time. Select **{{label:common.loadMore}}** for more. Sorting by anything other than newest first sorts only the entries loaded so far.

Sort, move, and hide columns from the column header's menu, and drag a header's edge to resize one.

## {{label:logs.filters}} {#filters}

Narrow the list by **{{label:audit.rowOutcome}}**, **{{label:audit.colAccessKey}}**, and time, and by text in **{{label:audit.rowMethod}}**, **{{label:audit.rowResource}}**, and **{{label:audit.rowIp}}**. **{{label:audit.rowRequestId}}** finds one exact request, such as one from {{label:conversations.title}}. A time window such as the past 5 minutes moves on as the log updates.

Hiding the filters stops them from applying until you show them again. When both logs are open, one **{{label:logs.filters}}** button shows the filters for both logs.

## Live updates {#updates}

While the window is shown and unfolded, new entries appear every 5 seconds. To read without new entries moving the list, select **{{label:logs.pauseUpdates}}**. While updates are paused, select **{{label:common.refresh}}** to load the newest entries once.

## From {{label:attention.title}} {#attention}

**{{label:attention.showInAudit}}** in {{label:attention.title}} opens this log filtered to that one request.
