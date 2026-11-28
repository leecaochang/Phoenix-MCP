---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "step": ["previous", "next", "record"], "evidence": ["details", "battery chart", "days left", "dashed line", "chart", "readings", "offline", "states per hour"], "judgement": ["verdict", "probably fine", "needs attention", "overrule", "reason"], "actions": ["toolbar", "ask", "ignore", "check again", "open", "review", "remove", "suggested areas", "group"]}, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx", "frontend_src/components/HealthHistoryChart.tsx", "frontend_src/components/EvidenceGrid.tsx", "frontend_src/utils/health_duration.ts"]}
---
This window shows one finding: what's wrong, since when, and what to do about it.

Related: [Maintenance Checks](guide:topic.healthChecks), [Radio Network Checks](guide:topic.healthRadio), [The Security Checkup](guide:topic.healthSecurity)

## Evidence {#evidence}

Depending on the problem, you see a log excerpt or a pending update's versions and release notes. For a failed integration, you see why it failed and the devices behind it. If Home Assistant has a translation, the reason is in your language. If Home Assistant names the integration behind one of its repairs, you see that too.

If a problem's cause or risk isn't obvious, the finding also explains why it usually happens or why it matters.

A problem sensor rarely says what's wrong. Its finding shows the integration and the device's other readings, which often explain the problem.

For a crash, you see when Home Assistant crashed and where in its code. Home Assistant doesn't delete crash reports itself, so an old crash stays a finding until you delete its report.

Select **{{label:health.evidenceDetails}}** to see the readings and settings behind the finding, such as link quality or a sign-in ban threshold.

Select an entity ID to open its settings in Home Assistant, or select its copy button to copy it. Select a device named in a log excerpt to open its device page.

A battery finding charts the battery level over the last 90 days, with a dashed line that extends its trend to the level set in [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds).

Some other findings have a chart too:

- For a stuck or impossible reading, the chart shows the sensor's readings over the last 14 days. For an impossible reading, the chart also marks the lowest and highest values possible for that kind of sensor.
- For drop-outs and an offline device, the chart shows the last 14 days, one row a day. A mark shows each time the device was offline, so drop-outs at the same time each night line up.
- For an entity that fills the database, the chart shows how many states it recorded in each hour of the last 7 days.

To see a point's values, hover over a chart, or focus it and use the arrow keys. To read every value at once, select **{{label:health.chartTable}}**.

## The review {#judgement}

You see the verdict from the [review](guide:window.healthSummary#review), and its reason when the model gave one. If the review changed the severity, the top of the window shows the review's severity. The review never judges a security finding.

If the finding shares a cause with others, you see that cause instead of the reason. In the [summary](guide:window.healthSummary#review), the cause heads the group of findings it explains.

If you disagree with the review, select **{{label:health.markFine}}** or **{{label:health.markReal}}**. Your verdict replaces the review's for every administrator, and **{{label:health.markReal}}** also puts back the rules' severity. It lasts as long as the finding does, and while it stands, the model doesn't review the finding again.

A finding keeps one administrator's verdict, whoever set it last. To go back to the review's verdict, select **{{label:health.useReviewerVerdict}}**, which removes that verdict even if another administrator set it.

## Stepping through findings {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through {{label:health.findings}} in the order it shows now, including the rows of an expanded group.

## Actions {#actions}

The toolbar at the top of the window shows the actions that apply to this finding. For a row of several findings, its actions apply to all of them at once.

- Select **{{label:health.toolAsk}}** to have the Health agent propose a fix for your approval, or explain the finding when Phoenix has no fix. For a device MESA prohibits, the agent can't see the finding, so fix it yourself.
- To fix it yourself, select **{{label:health.toolOpenInHa}}**. For a finding about one of Phoenix's own access keys, select **{{label:health.viewAccessKey}}** instead and fix the key in {{label:shell.tabAccessKeys}}.
- After you fix something yourself, select **{{label:health.checkAgain}}** to scan this finding's category again. It needs your Health access.
- After you queue a fix, **{{label:health.reviewApproval}}** opens its request in {{label:shell.tabApprovals}}.
- **{{label:health.removeOne}}** deletes an entity its integration no longer provides, or an unused helper or script, once you approve. Phoenix can't bring back a removed left-over entity. For a group of left-over entities, **{{label:health.removeAllName}}** removes them all in one approval.
- For devices with no area, **{{label:health.setSuggestedAreasName}}** moves each device into the area its name suggests, with one approval for all of them. If a name suggests no area or several, set that device's area yourself, or ask the agent.
- **{{label:health.ignore}}** hides the finding from every administrator for as long as you choose. **{{label:health.ignoreUntilChanged}}** brings it back if the problem changes, and **{{label:health.ignoreAlways}}** keeps it hidden until you show it again in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

After an approved fix runs, Phoenix checks the finding again and shows {{label:health.statusFixed}} only when the problem is gone. After a firmware update, Phoenix waits up to 10 minutes for the device to come back on the new version.
