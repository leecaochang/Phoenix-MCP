---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "step": ["previous", "next", "record"], "evidence": ["details", "chart", "log excerpt", "crash"], "judgement": ["verdict", "probably fine", "needs attention", "overrule"], "actions": ["toolbar", "follow up", "ask", "ignore", "check again", "open", "review", "remove", "suggested areas", "group"]}, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx", "frontend_src/components/HealthHistoryChart.tsx", "frontend_src/components/EvidenceGrid.tsx", "frontend_src/utils/health_duration.ts", "frontend_src/utils/health_names.ts"]}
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

Some findings have a chart, such as a battery finding or a stuck reading. To see a point's values, hover over a chart, or focus it and use the arrow keys. To read every value at once, select **{{label:health.chartTable}}**.

Related: [Finding charts](guide:topic.healthCharts)

## The review {#judgement}

If the [review](guide:topic.healthReview#verdicts) judged the finding, the top row shows its verdict, and the {{label:health.sectionWhy}} section shows any reason it gave.

The review can be wrong. If it called a real problem {{label:health.verdictExpected}}, select **{{label:health.markReal}}**, which also puts back the severity the rules gave. If it flagged something that's normal in your home, select **{{label:health.markFine}}**. The toolbar shows **{{label:health.markReal}}** only while the verdict is {{label:health.verdictExpected}}, and **{{label:health.markFine}}** for any other verdict.

If you agree with the review, select **{{label:health.useReviewerVerdict}}** to remove the administrator's verdict and show the review's verdict again. Reviews skip a finding that has an administrator's verdict. If a scan ran while that verdict was set, the finding shows no verdict until the next review. The button appears only while a finding has an administrator's verdict.

Related: [Verdicts on a finding](guide:topic.healthVerdicts)

## Stepping through findings {#step}

**{{label:workspace.previousRecord}}** and **{{label:workspace.nextRecord}}** move through {{label:health.findings}} in the order it shows now, including the rows of an expanded group.

## Actions {#actions}

The toolbar shows the actions that apply to this finding. For a row of several findings, its actions apply to all of them at once.

- Select **{{label:health.toolAsk}}** to have the Health agent propose a fix for your approval. If Phoenix has no fix, the agent explains the finding instead. If a guardrail hides a device, the agent can't see it, so fix that finding yourself.
- For some single findings, the toolbar shows the fix's own button, such as **{{label:health.rebuildRoutes}}**, instead of **{{label:health.toolAsk}}**. Select it to queue the fix.
- When a fix needs a replacement for something that's missing, select **{{label:health.chooseReplacement}}**, select the entity to use instead, and select **{{label:health.replace}}** to queue the fix.
- To fix it yourself, select **{{label:health.toolOpenInHa}}**. For a finding about one of Phoenix's own access keys, select **{{label:health.viewAccessKey}}** instead and fix the key in {{label:shell.tabAccessKeys}}.
- After you fix something yourself, select **{{label:health.checkAgain}}** to scan this finding's category again. If Health access is off, Phoenix asks you to start it first.
- After you queue a fix, **{{label:health.reviewApproval}}** opens its request in {{label:shell.tabApprovals}}.
- After you approve, **{{label:health.removeOne}}** deletes an unused helper or script, a device with no entities, or a leftover entity its integration no longer provides. Phoenix can't bring back a removed device or leftover entity.
- In Phoenix MCP Pro, **{{label:health.removeOne}}** also deletes an unused custom integration that you installed by hand. Phoenix can't bring it back.
- **{{label:health.removeAllName}}** deletes a group of leftover entities, with one approval per 500.
- For devices with no area, **{{label:health.setSuggestedAreasName}}** moves each device into the area its name suggests, with one approval per 100 devices. If a name suggests no area or several, set that device's area yourself, or ask the agent.
- **{{label:health.ignore}}** hides the finding from every administrator for as long as you choose. **{{label:health.ignoreUntilChanged}}** brings it back if the problem changes, and **{{label:health.ignoreAlways}}** keeps it hidden until you show it again in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

When you queue a fix with its own button, {{label:agentchat.title}} opens on it without asking a model. Approve or reject it there, as you would a fix from **{{label:health.toolAsk}}**. If you leave the chat, the fix keeps waiting. If Phoenix can't queue the fix, for example because a guardrail refuses it, {{label:agentchat.title}} tells you why.

While the kill switch is on, {{label:health.toolAsk}}, {{label:health.checkAgain}}, and the fixes are unavailable, and an update's release notes don't show. You can still ignore findings and change verdicts.

After an approved fix runs, Phoenix checks the finding again and shows {{label:health.statusFixed}} only when the problem is gone. After a firmware update, Phoenix waits up to 10 minutes for the device to come back on the new version.
