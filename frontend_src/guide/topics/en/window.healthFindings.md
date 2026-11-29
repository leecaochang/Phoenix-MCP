---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["problems", "list", "severity"], "sectionKeywords": { "list": ["severity", "high", "medium", "low", "grouped", "expand", "probably fine"], "filters": ["search", "category"], "ask": ["agent", "fix", "group"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
This window lists the problems the last scan found, most serious first. Select one to see it in [{{label:health.detailsTitle}}](guide:window.healthDetails).

## The list {#list}

Severity depends on how soon something breaks and what it affects. With the default [thresholds](guide:window.settingsHealth#thresholds), a battery that empties within two weeks is {{label:health.severityHigh}}, even at 40%. A battery at 15% that barely drops is {{label:health.severityLow}}.

When more than eight findings report the same problem, such as statistics whose entity is no longer recorded, they fold into one row. Select the row to act on all of them together, or expand it to see each finding separately.

Findings the [review](guide:window.healthSummary#review) judged normal for this home, such as decorations unplugged out of season, fold into one **{{label:health.verdictExpected}}** row at the end. They stay in the list, but the severity counts and the toolbar badge leave them out. Expand the row and select a finding to see its reason.

Problems that share a cause are one finding. When a hub or an integration is down, its finding lists the devices behind it.

## Filters {#filters}

Show one category or severity, or search by name, problem, or area. Ignored findings leave the list and appear in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

Open [{{label:health.ignoredTitle}}](guide:window.healthIgnored), [{{label:health.scopeTitle}}](guide:window.healthScope), and the [{{label:settings.healthLabel}}](guide:window.settingsHealth) settings from the toolbar. Once you ignore a finding, the toolbar shows {{label:health.ignoredTitle}}.

## Asking the agent {#ask}

To have the Health agent look at a finding, select it, then select **{{label:health.toolAsk}}** in [{{label:health.detailsTitle}}](guide:window.healthDetails#actions). For a row of several findings of one kind, the agent gets all of them at once.

{{label:shell.agentChat}} opens and sends the findings to the Health agent, which explains each one and proposes a fix where there is one. Each fix waits for your approval in [{{label:shell.tabApprovals}}](guide:workspace.approvals), where fixes proposed together form [one plan](guide:window.review#health-plan).
