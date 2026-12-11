---
{ "id": "topic.healthReview", "title": "How the Health Review Works", "parent": "workspace.health", "order": 8, "keywords": ["review", "triage", "Health model", "reviewing model"], "sectionKeywords": { "verdicts": ["verdict", "probably fine", "reason", "severity", "safety devices"], "long-lists": ["not reviewed", "long list", "four requests"], "fallback": ["decision provider", "decision model", "30 findings", "rules alone"], "automations": ["automations", "work against each other", "repeat each other", "skipped"] } }
---
After each scan, the Health model reviews the findings. The scan's rules only see that a reading is impossible for a room, but the model can tell that it comes from an oven.

Related: [Review](guide:window.healthSummary#review), [{{label:settings.healthLabel}} model](guide:window.settingsHealth#health-model)

## Verdicts {#verdicts}

For each finding, the model gives a one-line reason and a verdict: {{label:health.verdictReal}}, {{label:health.verdictExpected}} for this home, or {{label:health.verdictUnsure}}. It can also raise or lower a severity.

When many findings are of one kind, the model reviews them together from a few examples, the way {{label:health.findings}} folds them. It always reviews {{label:health.severityHigh}} findings and findings about safety devices, such as smoke sensors and locks, one by one.

## Long lists {#long-lists}

If the list is long, Phoenix sends it in up to four requests. A hosted provider gets them at once, and a local server gets them one after another. Findings that don't fit stay unreviewed, and the window says how many.

## When the review fails {#fallback}

If the AI provider returns an error, [the scan stops](guide:window.healthSummary#scan) and your previous results stay.

If Phoenix can't read the Health model's review, the [decision provider](guide:window.settingsProviders#decision-provider) gives verdicts without reasons for up to 30 findings, the most severe first. If there's no decision provider either, the scan's rules alone rank the findings, and the window says so.

## Automations that work against each other {#automations}

The review also reports automations that work against or repeat each other. They appear as [{{label:health.sectionControl}} findings](guide:topic.healthChecks#control-paths). If Phoenix can't read the model's answer, {{label:health.coverage}} shows {{label:health.sectionControl}} as {{label:health.coverageSkipped}}.
