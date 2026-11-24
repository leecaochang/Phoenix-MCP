---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["grant", "consent", "scan"], "sectionKeywords": { "access": ["one hour", "extend", "end", "consent"], "scan": ["cancel", "progress"], "results": ["summary", "coverage", "what was sent", "sent to the AI model"], "review": ["probably fine", "verdict", "shared cause", "causes behind several findings", "decision model", "reviewing model", "control paths", "conflict", "redundant"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/health_bridge.ts"] }
---
Your Health access, the scan, and a short account of what the last scan found.

## Health access {#access}

The Health agent needs Health access to read the home and propose fixes. When your access is off, **{{label:health.scanStart}}** and **{{label:health.askAgent}}** first ask you to start it with **{{label:health.consentAgree}}**.

The agent can fix only findings of the current scan, using each finding's own fix, and every fix waits for your approval. To keep the scan away from users, sign-in sessions, tokens, YAML files, and Phoenix's own keys, turn off the Security Checkup in [{{label:settings.healthLabel}}](guide:window.settingsHealth#security).

Health access lasts one hour. **{{label:health.accessExtend}}** adds an hour, up to eight hours from when you agreed, and **{{label:health.accessEnd}}** stops it. If you approve a fix too close to the end, Phoenix cancels it instead of running it.

Only you can use your Health access, and other administrators start their own. It ends early if you stop being an administrator, but a Home Assistant restart doesn't end it. When it ends, Phoenix cancels its fixes still waiting for approval.

## The scan {#scan}

**{{label:health.scanStart}}** checks the whole home, section by section, and shows each section's progress. **{{label:health.scanCancel}}** stops it. Sections that finished keep their new results, and the rest keep the previous ones. One scan runs at a time for the whole home.

While the Health model reviews the findings, the window shows {{label:health.analyzing}}. Then the results replace the progress.

The scan only reads. Each section has up to 90 seconds to finish.

## Results {#results}

The counts show how many open findings have each severity, and how many are {{label:health.verdictExpected}}. After the scan, the Health model writes a short summary, which appears under {{label:health.summaryHeading}}, below the counts.

Open **{{label:health.coverage}}** to see how many items each section checked. A section that's {{label:health.coverageOff}} or {{label:health.coverageSkipped}} found nothing this time. One that {{label:health.coverageTimedOut}} keeps its previous findings, marked {{label:health.statusNotScanned}}.

Open **{{label:health.sentTitle}}** to see exactly what Phoenix sent to the AI model. The part under {{label:health.sentSummary}} has problem types, counts, and names, but never entity IDs or log text. The part under {{label:health.sentReview}} has names, areas, evidence, and log excerpts, with each email address replaced by "[email]". Phoenix never sends findings about devices MESA prohibits.

**{{label:health.clearResults}}** removes the last scan's results for every administrator, but keeps ignored findings, exclusions, and settings. Phoenix cancels fixes still waiting for approval, and until the next scan the Health agent has no findings to fix. That scan marks no finding {{label:health.statusNew}}, because it has nothing to compare with.

## Review {#review}

After the scan, the Health model reviews the findings. Choose that model in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model). The scan's rules only see that a reading is impossible for a room, but the model can tell that it comes from an oven.

For each finding, the model gives a one-line reason and a verdict: {{label:health.verdictReal}}, {{label:health.verdictExpected}} for this home, or {{label:health.verdictUnsure}}. It can also raise or lower a severity.

When many findings are of one kind, the model reviews them together from a few examples, the way {{label:health.findings}} folds them. It always reviews {{label:health.severityHigh}} findings and findings about safety devices, such as smoke sensors and locks, one by one.

If the list is long, Phoenix sends it in up to four requests at once. Findings that don't fit stay unreviewed, and the window says how many.

When one cause explains several findings, the model names it under {{label:health.causesTitle}}. For example, a network drive went offline and took its backups and drive sensors with it. Open the count below a cause to list the findings it covers.

If neither [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) nor {{label:shell.agentChat}} has an AI model, the [decision provider](guide:window.settingsProviders#decision-provider) gives verdicts without reasons. If there's no decision provider either, the scan's rules alone rank the findings, and the window says so.

The review also reads how your automations drive each device: directly, through a scene or script, or by area, floor, label, or device.

It reports a {{label:health.sectionControl}} finding when automations work against each other on one device, or repeat each other at the same time. For example, automations that turn one light on and off at sunset conflict, but turning it on at one time and off at another is normal. Without an AI model, {{label:health.coverage}} shows this section as {{label:health.coverageSkipped}}.

Scenes and scripts you run yourself, from a dashboard or by voice, count too. If an automation keeps undoing one of them soon after, for example every few minutes or on motion, that's a conflict. An automation that turns its devices off at a fixed bedtime isn't.
