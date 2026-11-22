---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["problems", "list", "severity"], "sectionKeywords": { "list": ["severity", "high", "medium", "low", "grouped", "probably fine"], "filters": ["search", "section"], "ask": ["agent", "fix", "select"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
Every problem the last scan found, most serious first. Choose one to see it in [{{label:health.detailsTitle}}](guide:window.healthDetails).

## The list {#list}

Severity follows how soon something breaks and what it affects, not a raw number. A battery that empties within two weeks is High, even at 40%, while a battery at 15% that barely drops is Low.

When more than eight findings share a kind, such as many statistics with the same problem, they fold into one row. Choose the row to see them all.

Findings the [review](guide:window.healthSummary#review) judged normal for this home, such as decorations unplugged out of season, fold into one **{{label:health.verdictExpected}}** row at the end. They stay listed, but leave the counts and the toolbar badge. Choose the row to see each one with its reason.

Problems that share a cause are one finding. When a hub or an integration is down, its finding lists the devices behind it, instead of one finding per device.

## Filters {#filters}

Show one section or severity, or search by name, problem or area. Ignored findings leave the list; see them in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

The toolbar also opens [{{label:health.ignoredTitle}}](guide:window.healthIgnored), [{{label:health.exclusionsTitle}}](guide:window.healthExclusions) and the [{{label:settings.healthLabel}}](guide:window.settingsHealth) settings over the workspace.

## Asking the agent {#ask}

Select **{{label:health.selectMany}}**, tick the findings, then send them to the Health agent in Agent Chat. The agent reads each finding, explains it, and proposes the fixes it can. Each fix waits for your approval in [{{label:shell.tabApprovals}}](guide:workspace.approvals), where fixes proposed together form [one plan](guide:window.review#health-plan).
