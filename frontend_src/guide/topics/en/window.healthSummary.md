---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["grant", "consent", "scan"], "sectionKeywords": { "access": ["one hour", "extend", "end", "consent", "re-open"], "scan": ["cancel", "progress", "rescan", "scan failed", "percent", "rate limited"], "results": ["summary", "notable findings", "tiles", "coverage", "what was sent", "sent to the AI model"], "language": ["translate", "show original", "written in"], "review": ["probably fine", "verdict", "shared cause", "causes behind several findings", "decision model", "reviewing model"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/health_bridge.ts", "frontend_src/components/HealthSubjectIcon.tsx", "frontend_src/utils/brands.ts", "frontend_src/utils/health_translation.ts", "custom_components/phoenix_mcp/health/translate.py", "custom_components/phoenix_mcp/health/language.py"] }
---
This window shows your Health access, the scan, and a short summary of what the last scan found.

## Health access {#access}

The Health agent needs Health access to read the home and propose fixes. If Health access is off, a scan, **{{label:health.toolAsk}}**, or anything else that needs it opens a dialog first. The dialog shows what Health access allows. When you agree, Phoenix starts Health access and does what you asked.

While Health access is on, anything that needs it goes ahead without the dialog. **{{label:health.toolAsk}}** opens {{label:shell.agentChat}} and asks the Health agent about the finding.

The agent can fix only findings of the current scan, using each finding's own fix, and every fix waits for your approval.

The Security Checkup reads users, sign-in sessions, tokens, and Phoenix's own keys. To keep them out of the scan, turn it off in [{{label:settings.healthLabel}}](guide:window.settingsHealth#security). The {{label:health.sectionTidy}} category still reads your YAML files to find helpers and scripts that nothing uses.

Health access lasts one hour. While it runs, **{{label:health.accessExtend}}** on the toolbar adds an hour, up to eight hours after you agreed. **{{label:health.accessEnd}}** ends it. After it ends, **{{label:health.accessReopen}}** starts it again for an hour without a new scan.

A fix needs at least 2 minutes of Health access left, and a slow fix needs more. If you approve one with less time left, Phoenix cancels it instead of running it.

Your Health access works only for you, so other administrators start their own. A Home Assistant restart doesn't end it, but if you stop being an administrator, your access ends early. When it ends, Phoenix cancels its fixes still waiting for approval.

While the [{{label:settings.killSwitchCard}}](guide:topic.killSwitch) is on, you can't scan, re-open or extend Health access, use **{{label:health.toolAsk}}**, check a finding again, or queue a fix. Turning the switch on stops a running scan and ends all Health access.

## The scan {#scan}

To run the first scan, select **{{label:health.scanStart}}**. Every scan needs an AI model. If you have no AI provider account, the window asks you to add one instead. To scan again, select **{{label:health.rescan}}** on the toolbar.

A scan checks the whole home, category by category, and shows each category's progress below a beating heart. Select the heart to cancel the scan. One scan runs at a time for the whole home.

While the Health model reviews the findings, the heart shows {{label:health.analyzing}} and how far along the review is. Phoenix estimates it from how long the same model took last time. The review often takes a few minutes, and much longer on a model server at home.

Only a scan that finishes replaces the results. If you cancel the scan, the AI model fails, or your Health access ends, the previous results come back and {{label:health.scanFailedLabel}} says why. Cancelling or a model failure also ends your Health access. Phoenix tries a model request once more after a temporary failure, such as a rate limit.

The scan only reads, and each category has up to 90 seconds to finish.

## Results {#results}

The tiles show how many open findings have each severity, and how many are {{label:health.verdictExpected}}. Select a tile to show only those findings in {{label:health.findings}}, and select it again to show them all.

Under {{label:health.summaryHeading}}, the Health model lists the {{label:health.severityHigh}} and {{label:health.severityMedium}} problems that matter most. Then it lists up to five {{label:health.noteworthy}} things to do. Icons show what each item is about, such as an integration's logo or an automation. The last item says how many problems from the previous scan are gone.

Open **{{label:health.coverage}}** to see how many items the scan checked in each category. A category shown as {{label:health.coverageOff}} or {{label:health.coverageSkipped}} wasn't checked this time and has no findings. A category shown as {{label:health.coverageTimedOut}} keeps its previous findings, each marked {{label:health.statusNotScanned}}.

A category shown as {{label:health.coverageFailed}} hit an error and has no findings this time.

Open **{{label:health.sentTitle}}** to see exactly what Phoenix sent to the AI model. The part under {{label:health.sentSummary}} has problem types, counts, names, and the review's one-line reasons, but no evidence or log excerpts. A name or a reason might include an entity ID.

The part under {{label:health.sentReview}} has names, areas, evidence, and log excerpts, with each email address replaced by "[email]". Phoenix never sends findings about devices MESA prohibits.

For a cloud model, Phoenix replaces the IP addresses and failed sign-in host names in log excerpts with placeholders such as `<public-address>`.

**{{label:health.clearResults}}** removes the last scan's results for every administrator, but keeps ignored findings, exclusions, and settings. Phoenix cancels fixes still waiting for approval, and until the next scan the Health agent has no findings to fix. That scan marks no finding {{label:health.statusNew}}, because it has nothing to compare with.

## Review {#review}

After the scan, the Health model reviews the findings. Choose that model in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model). If its account is gone, the review uses {{label:shell.agentChat}}'s model. The scan's rules only see that a reading is impossible for a room, but the model can tell that it comes from an oven.

For each finding, the model gives a one-line reason and a verdict: {{label:health.verdictReal}}, {{label:health.verdictExpected}} for this home, or {{label:health.verdictUnsure}}. It can also raise or lower a severity.

When many findings are of one kind, the model reviews them together from a few examples, the way {{label:health.findings}} folds them. It always reviews {{label:health.severityHigh}} findings and findings about safety devices, such as smoke sensors and locks, one by one.

If the list is long, Phoenix sends it in up to four requests at once. Findings that don't fit stay unreviewed, and the window says how many.

When one cause explains several findings, the model names it under {{label:health.causesTitle}}. For example, a network drive goes offline and takes its backups and drive sensors with it. Open the count below a cause to list the findings it covers. Select a name to open that item's page in Home Assistant, or its copy button to copy the ID.

If Phoenix can't read the Health model's review, the [decision provider](guide:window.settingsProviders#decision-provider) gives verdicts without reasons for up to 30 findings, the most severe first. If there's no decision provider either, the scan's rules alone rank the findings, and the window says so.

The review also reports automations that work against or repeat each other. They appear as [{{label:health.sectionControl}} findings](guide:topic.healthChecks#control-paths). If Phoenix can't read the model's answer, {{label:health.coverage}} shows {{label:health.sectionControl}} as {{label:health.coverageSkipped}}.

## Language {#language}

The Health model writes the review's reasons, causes, and summary in the language the panel shows when the scan starts. It keeps the names of devices, automations, and other items as Home Assistant shows them.

If you later show the panel in another language, this window says which language the review is in. To read the review in the panel's language, select **Translate into** on the toolbar.

Translating needs Health access and sends the review's text to the Health model. Phoenix checks that each translated note keeps the original's numbers, entity IDs, and item names. A note that fails the check stays as written, and the window says how many did.

Until the next scan, everyone who views the review in that language sees the same translation. Select **{{label:health.showOriginal}}** on the toolbar to show the text as written. Select it again to show the translation.
