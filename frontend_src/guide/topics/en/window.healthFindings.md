---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["problems", "list", "severity"], "sectionKeywords": { "list": ["severity", "high", "medium", "low", "grouped", "probably fine"], "filters": ["search", "section"], "ask": ["agent", "fix", "select"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
Every problem the last scan found, most serious first. Select one to see it in [{{label:health.detailsTitle}}](guide:window.healthDetails).

## The list {#list}

Severity depends on how soon something breaks and what it affects. With the default [thresholds](guide:window.settingsHealth#thresholds), a battery that empties within two weeks is {{label:health.severityHigh}}, even at 40%. A battery at 15% that barely drops is {{label:health.severityLow}}.

When more than eight findings report the same problem, for example many statistics, they fold into one row. Select the row to see them all.

Findings the [review](guide:window.healthSummary#review) judged normal for this home, such as decorations unplugged out of season, fold into one **{{label:health.verdictExpected}}** row at the end. They stay in the list, but the severity counts and the toolbar badge leave them out. Select the row to see each one with its reason.

Problems that share a cause are one finding. When a hub or an integration is down, its finding lists the devices behind it.

## Filters {#filters}

Show one section or severity, or search by name, problem, or area. Ignored findings leave the list and appear in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

Open [{{label:health.ignoredTitle}}](guide:window.healthIgnored), [{{label:health.exclusionsTitle}}](guide:window.healthExclusions), and the [{{label:settings.healthLabel}}](guide:window.settingsHealth) settings from the toolbar. Once you ignore a finding, the toolbar shows {{label:health.ignoredTitle}}.

## Asking the agent {#ask}

To ask about several findings at once, show check boxes with **{{label:health.selectMany}}** and select the findings you want. Then select **{{label:health.askSelectedName}}**.

{{label:shell.agentChat}} opens and sends the selected findings to the Health agent. The agent explains each finding and proposes a fix for any finding that has one. Each fix waits for your approval in [{{label:shell.tabApprovals}}](guide:workspace.approvals), where fixes proposed together form [one plan](guide:window.review#health-plan).
