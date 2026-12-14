---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["problems", "list", "severity"], "sectionKeywords": { "list": ["severity", "high", "medium", "low", "grouped", "expand", "probably fine"], "load-more": ["more rows", "100"], "filters": ["search", "category"], "ask": ["agent", "fix", "group"], "export": ["CSV", "spreadsheet", "Excel", "download", "save"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/csv.ts"] }
---
This window lists the problems the last scan found, most serious first. Select one to see it in [{{label:health.detailsTitle}}](guide:window.healthDetails).

## The list {#list}

Severity depends on how soon something breaks and what it affects. With the default [thresholds](guide:window.settingsHealth#thresholds), a battery that empties within two weeks is {{label:health.severityHigh}}, even at 40%. A battery at 15% that barely drops is {{label:health.severityLow}}.

When more than eight findings report the same problem, such as statistics whose entity is no longer recorded, they fold into one row. Select the row to act on all of them together, or expand it to see each finding separately.

Findings the [review](guide:topic.healthReview#verdicts) judged normal for this home, such as decorations unplugged out of season, fold into one **{{label:health.verdictExpected}}** row at the end. They stay in the list, but the severity counts and the toolbar badge leave them out. Expand the row and select a finding to see its reason.

When a hub or an integration is down, one finding covers it and lists the devices behind it.

## {{label:common.loadMore}} {#load-more}

The list shows 100 rows at a time, and a row that folds several findings counts as one. Select **{{label:common.loadMore}}** to show the next 100. Sorting and **{{label:health.exportFindings}}** still cover every finding, including those not shown yet.

## Filters {#filters}

Filter by category, severity, or kind, or show only the {{label:health.verdictExpected}} findings. Search by name, problem, area, or the ID of a missing entity. A search for a removed light's ID finds every automation and dashboard that still uses it. Ignored findings leave the list and appear in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

Open [{{label:health.ignoredTitle}}](guide:window.healthIgnored), [{{label:health.scopeTitle}}](guide:window.healthScope), and the [{{label:settings.healthLabel}}](guide:window.settingsHealth) settings from the toolbar. Once you ignore a finding, the toolbar shows {{label:health.ignoredTitle}}.

## {{label:health.exportFindings}} {#export}

Saves the list as a file. To choose which findings go in, filter the list first.

Use **{{label:health.exportReport}}** when you ask for help in public, for example in a forum post. Phoenix replaces names, areas, and entity IDs with stand-ins and leaves out Security Checkup findings.

**{{label:health.exportCsv}}** saves one row for every listed finding, even when the list folds several into one row.

The file lists the most serious findings first and the {{label:health.verdictExpected}} ones last. Its columns are {{label:health.exportColId}}, {{label:health.colItem}}, {{label:health.colSection}}, {{label:health.colSeverity}}, {{label:health.exportColVerdict}}, {{label:health.exportColSince}}, {{label:health.colProblem}}, {{label:health.exportColAction}}, {{label:health.colArea}}, and {{label:health.colStatus}}. The file leaves out the evidence that [{{label:health.detailsTitle}}](guide:window.healthDetails) shows.

If the list shows Security Checkup findings, Phoenix asks whether to put them in the file. If you plan to share the file, select **{{label:health.exportExclude}}**.

Excel opens the file directly. If your Home Assistant number format uses a decimal comma, as in German or French, the file puts semicolons between columns, as Excel expects.

## Asking the agent {#ask}

To have the Health agent look at a finding, select it, then select **{{label:health.toolAsk}}** in [{{label:health.detailsTitle}}](guide:window.healthDetails#actions). For a row of several findings of one kind, the agent gets all of them at once.

{{label:shell.agentChat}} opens and sends the findings to the Health agent, which explains each one and proposes a fix where there is one. Each fix waits for your approval in [{{label:shell.tabApprovals}}](guide:workspace.approvals), where fixes proposed together form [one plan](guide:window.review#health-plan).
