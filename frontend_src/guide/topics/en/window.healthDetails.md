---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["evidence", "battery chart", "fix"], "sectionKeywords": { "evidence": ["broken reference", "missing entity", "battery", "chart", "days left", "driven by", "automations", "tidy-up", "no area", "device class"], "actions": ["ask", "ignore", "check again", "open"], "judgement": ["verdict", "probably fine", "needs attention", "overrule", "reason"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/components/HealthChart.tsx"] }
---
One finding: what is wrong, since when, and what you can do about it.

## Evidence {#evidence}

The details depend on the problem: the devices behind a failed integration, a log excerpt, or the versions of a pending update.

A broken reference lists the entities that no longer exist, similar entities that do, and, for a dashboard, the card paths. A reference inside a custom card is only possibly broken, since its fields need not be entity ids. The agent asks you before it picks a replacement that isn't clear.

A control path finding lists each automation that drives the device, what it does, through which scene, script or target, and when it runs. Fix it in the automations themselves.

A tidy-up names the one change that fixes it. A device with no area is left out of area commands, cards and voice requests; the agent sets its area from the areas its name suggests, or asks you.

A sensor with a unit but no device class gets no long-term graphs; the agent sets one of the classes its unit allows. Nothing else about the device or sensor changes.

A battery shows its level over the last 90 days and a dashed line where its trend reaches the empty level. When a battery starts draining faster, the line follows its last week.

Hover over the chart, or focus it and use the arrow keys, to read one day. A battery that reports in large steps, or charges and drains, gets no projection.

## The review {#judgement}

The [review](guide:window.healthSummary#review)'s verdict and its reason. When the review changed the severity, the rules' severity shows beside it. A cause the finding shares with others is named too.

**{{label:health.markFine}}** and **{{label:health.markReal}}** set your own verdict, for every administrator; **{{label:health.markReal}}** also puts back the rules' severity. **{{label:health.useReviewerVerdict}}** removes your verdict. Yours lasts while the finding does, and the model does not review that finding again meanwhile.

## Actions {#actions}

- **{{label:health.askAgent}}** sends the finding to the Health agent, which proposes its fix. When the finding has no fix in Phoenix, it is **{{label:health.askExplain}}** instead.
- **{{label:health.openInHa}}** opens the item in Home Assistant.
- **{{label:health.checkAgain}}** scans this finding's section again. It needs your Health access.
- **{{label:health.ignore}}** hides the finding for every administrator: until it changes, for 7 days, or until you show it again.

A finding about a device MESA prohibits stays out of the agent's reach. Fix it yourself.

After an approved fix runs, Phoenix checks the finding again. It shows **{{label:health.statusFixed}}** only when the problem is gone. A firmware update is watched for up to 10 minutes while the device restarts.
