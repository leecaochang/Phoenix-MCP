---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "evidence": ["details", "battery chart", "days left", "dashed line"], "judgement": ["verdict", "probably fine", "needs attention", "overrule", "reason"], "actions": ["ask", "ignore", "check again", "open", "review", "remove", "suggested areas"]}, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx"]}
---
This window shows one finding: what's wrong, since when, and what to do about it.

Related: [Maintenance Checks](guide:topic.healthChecks), [Radio Network Checks](guide:topic.healthRadio), [The Security Checkup](guide:topic.healthSecurity)

## Evidence {#evidence}

Depending on the problem, you see the devices behind a failed integration, a log excerpt, or the versions of a pending update.

A battery finding charts the level over the last 90 days, with a dashed line where its trend reaches the level set in [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds). To see the level on a given day, hover over the chart, or focus it and use the arrow keys.

## The review {#judgement}

You see the [review](guide:window.healthSummary#review)'s verdict and, when the model gave one, its reason. If the review changed the severity, you also see the severity the scan's rules gave. The review names any cause the finding shares with others, and it never judges a security finding.

If you disagree with the review, select **{{label:health.markFine}}** or **{{label:health.markReal}}**. Your verdict replaces the review's for every administrator, and **{{label:health.markReal}}** also puts back the rules' severity. It lasts as long as the finding does, and while it stands, the model doesn't review the finding again.

A finding keeps one administrator's verdict, whoever set it last. To go back to the review's verdict, select **{{label:health.useReviewerVerdict}}**, which removes that verdict even if another administrator set it.

## Actions {#actions}

- Select **{{label:health.askAgent}}** to have the Health agent propose a fix for your approval. If Phoenix has no fix, the button reads **{{label:health.askExplain}}** instead. For a device MESA prohibits, the agent can't see the finding, so fix it yourself.
- To fix the item yourself, select **{{label:health.openInHa}}**.
- After you fix something yourself, select **{{label:health.checkAgain}}** to scan this finding's section again. It needs your Health access.
- After you queue a fix, **{{label:health.reviewApproval}}** opens its request in {{label:shell.tabApprovals}}.
- **{{label:health.removeOne}}** deletes an entity its integration no longer provides, or an unused helper or script, once you approve. Phoenix can't bring back a removed left-over entity. For a group of left-over entities, **{{label:health.removeAllName}}** removes them all in one approval.
- For devices with no area, **{{label:health.setSuggestedAreasName}}** moves each one into the one area its name suggests, all in one approval. If a name suggests no area or several, set that device's area yourself, or ask the agent.
- **{{label:health.ignore}}** hides the finding for every administrator for as long as you choose. **{{label:health.ignoreUntilChanged}}** brings it back if the problem changes, and **{{label:health.ignoreAlways}}** keeps it hidden until you show it again in [{{label:health.ignoredTitle}}](guide:window.healthIgnored).

After an approved fix runs, Phoenix checks the finding again and shows {{label:health.statusFixed}} only when the problem is gone. After a firmware update, Phoenix waits up to 10 minutes for the device to come back on the new version.
