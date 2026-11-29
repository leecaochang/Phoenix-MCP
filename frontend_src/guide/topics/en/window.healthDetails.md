---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "step": ["previous", "next", "record"], "evidence": ["details", "battery chart", "days left", "dashed line", "chart", "readings", "offline", "states per hour"], "judgement": ["verdict", "probably fine", "needs attention", "overrule", "reason"], "actions": ["toolbar", "follow up", "ask", "ignore", "check again", "open", "review", "remove", "suggested areas", "group"]}, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx", "frontend_src/components/HealthHistoryChart.tsx", "frontend_src/components/EvidenceGrid.tsx", "frontend_src/utils/health_duration.ts"]}
---
This window shows one finding: what's wrong, since when, and what to do about it.

On the left, you see what the finding is about, its verdict, the problem, and the {{label:health.sectionTodo}} and {{label:health.sectionWhy}} sections. The {{label:health.sectionEvidence}} section is on the right, or below the rest in a narrow window.

To give one side more room, drag the line between the two sides, or focus it and press Left or Right. Neither side gets less than a quarter. The workspace keeps the line where you leave it for every finding until you select **{{label:workspace.restoreOriginal}}**, which puts it back in the middle.

For a row of several findings, the window lists them in place of the evidence. Select a finding's name to open it.

Related: [Maintenance Checks](guide:topic.healthChecks), [Radio Network Checks](guide:topic.healthRadio), [The Security Checkup](guide:topic.healthSecurity)

## Evidence {#evidence}

Depending on the problem, you see a log excerpt or a pending update's versions and release notes. For a failed integration, you see why it failed and the devices behind it. If Home Assistant has a translation, the reason is in your language. If Home Assistant names the integration behind one of its repairs, you see that too.

Log excerpts, crash details, and repair text show in full, file paths included. Agents and the AI model get a copy in which Phoenix replaces each path with a placeholder such as `<redacted-path>`.

A device that reports a problem, such as a fault or an error, rarely says more than that. Its finding shows the integration and the device's other readings, which often explain the problem.

For a crash, you see when Home Assistant crashed and where in its code. Home Assistant doesn't delete crash reports itself, so an old crash stays a finding until you delete its report.

Select an entity ID to open its settings in Home Assistant, or select its copy button to copy it. Select a device named in a log excerpt to open its device page.

A battery finding charts the battery level over the last 90 days, with a dashed line that extends its trend to the level set in [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds).

Some other findings have a chart too:

- For a stuck reading, or one outside the usual range, the chart shows the sensor's last 14 days. For one outside the range, it also marks the range's lowest and highest values for that kind of sensor.
- For a device that drops out or goes offline, the chart shows its last 14 days, one row a day. The chart marks each time the device was offline, so drop-outs at the same time each night line up.
- For drop-outs, the finding counts only those of 30 minutes or less in the 7 days before the scan, and the chart highlights them.
- For an entity that fills the database, the chart shows how many states it recorded in each hour of the last 7 days.

To see a point's values, hover over a chart, or focus it and use the arrow keys. To read every value at once, select **{{label:health.chartTable}}**.

## The review {#judgement}

If the [review](guide:window.healthSummary#review) judged the finding real, {{label:health.verdictReal}} shows in the top row. If the review changed the severity, you see the new one. A {{label:health.verdictExpected}} verdict replaces the severity, but an {{label:health.verdictUnsure}} verdict shows next to the severity. If the review gave a reason, the {{label:health.sectionWhy}} section shows it.

For many problems, the {{label:health.sectionWhy}} section also says what usually causes them or why they matter. For a {{label:health.verdictExpected}} verdict, it leaves that out and shows only the review's reason.

The review never judges a security finding.

If the verdict is {{label:health.verdictExpected}}, the {{label:health.sectionTodo}} section says there's nothing to do now and gives the step to take if the problem keeps happening.

The review can also name a cause that several findings share. In the [summary](guide:window.healthSummary#review), that cause heads the group of findings it explains. In the {{label:health.sectionWhy}} section, you see it only when the review gave the finding no reason of its own.

The review can be wrong. If it called a real problem {{label:health.verdictExpected}}, select **{{label:health.markReal}}**, which also puts back the severity the rules gave. If it flagged something that's normal in your home, select **{{label:health.markFine}}**. The toolbar shows **{{label:health.markReal}}** only while the verdict is {{label:health.verdictExpected}}, and **{{label:health.markFine}}** for any other verdict.

Your verdict replaces the review's for every administrator and lasts as long as the finding does. Later reviews skip the finding while your verdict stands.

A finding keeps one administrator's verdict, whoever set it last. If you agree with the review, select **{{label:health.useReviewerVerdict}}** to remove that verdict and show the review's verdict again. The button appears only while a finding has an administrator verdict.

## Stepping through findings {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through {{label:health.findings}} in the order it shows now, including the rows of an expanded group.

## Actions {#actions}

The toolbar at the top of the window shows the actions that apply to this finding. For a row of several findings, its actions apply to all of them at once.

- Select **{{label:health.toolAsk}}** to have the Health agent propose a fix for your approval. When Phoenix has no fix, the agent explains the finding instead. If MESA prohibits a device, the agent can't see its finding, so fix it yourself.
- To fix it yourself, select **{{label:health.toolOpenInHa}}**. For a finding about one of Phoenix's own access keys, select **{{label:health.viewAccessKey}}** instead and fix the key in {{label:shell.tabAccessKeys}}.
- After you fix something yourself, select **{{label:health.checkAgain}}** to scan this finding's category again. If Health access is off, Phoenix asks you to start it first.
- After you queue a fix, **{{label:health.reviewApproval}}** opens its request in {{label:shell.tabApprovals}}.
- After you approve, **{{label:health.removeOne}}** deletes an unused helper or script, or a leftover entity its integration no longer provides. Phoenix can't bring back a removed leftover entity. **{{label:health.removeAllName}}** deletes a group of leftover entities, with one approval per 500.
- For devices with no area, **{{label:health.setSuggestedAreasName}}** moves each device into the area its name suggests, with one approval per 100 devices. If a name suggests no area or several, set that device's area yourself, or ask the agent.
- **{{label:health.ignore}}** hides the finding from every administrator for as long as you choose. **{{label:health.ignoreUntilChanged}}** brings it back if the problem changes, and **{{label:health.ignoreAlways}}** keeps it hidden until you show it again in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

While the kill switch is on, {{label:health.toolAsk}}, {{label:health.checkAgain}}, and the fixes are unavailable, and an update's release notes don't show. You can still ignore findings and change verdicts.

After an approved fix runs, Phoenix checks the finding again and shows {{label:health.statusFixed}} only when the problem is gone. After a firmware update, Phoenix waits up to 10 minutes for the device to come back on the new version.
