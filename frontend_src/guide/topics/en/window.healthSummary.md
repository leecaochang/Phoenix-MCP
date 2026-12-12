---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["grant", "consent", "scan"], "sectionKeywords": { "access": ["one hour", "extend", "end", "consent", "re-open"], "scan": ["cancel", "progress", "rescan", "scan failed", "percent", "rate limited"], "results": ["summary", "notable findings", "tiles", "coverage", "what was sent", "sent to the AI model"], "language": ["translate", "show original", "written in"], "review": ["shared cause", "causes behind several findings", "reviewing model", "not reviewed"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/health_bridge.ts", "frontend_src/components/HealthSubjectIcon.tsx", "frontend_src/utils/brands.ts", "frontend_src/utils/health_translation.ts", "custom_components/phoenix_mcp/health/translate.py", "custom_components/phoenix_mcp/health/language.py"] }
---
This window shows your Health access, the scan, and a short summary of what the last scan found.

## Health access {#access}

The Health agent needs Health access to read the home and propose fixes. If Health access is off, a scan, **{{label:health.toolAsk}}**, or anything else that needs it opens a dialog first. The dialog shows what Health access allows. When you agree, Phoenix starts Health access and does what you asked.

While Health access is on, anything that needs it goes ahead without the dialog. **{{label:health.toolAsk}}** opens {{label:shell.agentChat}} and asks the Health agent about the finding.

If Health access ends in less than five minutes, **{{label:health.toolAsk}}** opens the dialog first, so the agent isn't cut off while it answers. When you agree, Phoenix extends Health access by an hour, or starts it again if it has reached eight hours.

Health access lasts one hour. While it's on, **{{label:health.accessExtend}}** on the toolbar adds an hour, up to eight hours after you agreed, and **{{label:health.accessEnd}}** ends it. After it ends, **{{label:health.accessReopen}}** starts it again for an hour without a new scan.

Related: [How Health Access Works](guide:topic.healthAccess)

## The scan {#scan}

To run the first scan, select **{{label:health.scanStart}}**. Every scan needs an AI model. If you have no AI provider account, the window asks you to add one instead. To scan again, select **{{label:health.rescan}}** on the toolbar.

A scan checks the whole home, category by category, and shows each category's progress below a beating heart. Select the heart to cancel the scan. One scan runs at a time for the whole home.

While the Health model reviews the findings, the heart shows {{label:health.analyzing}} and how far along the review is. The review often takes a few minutes, and much longer on a model server at home.

Only a scan that finishes replaces the results. If you cancel the scan, the AI model fails, or your Health access ends, the previous results come back and {{label:health.scanFailedLabel}} says why. Cancelling or a model failure also ends your Health access. Phoenix tries a model request once more after a temporary failure, such as a rate limit.

The scan only reads, and each category has up to 90 seconds to finish.

## Results {#results}

The tiles show how many open findings have each severity, and how many are {{label:health.verdictExpected}}. Select a tile to show only those findings in {{label:health.findings}}, and select it again to show them all.

Under {{label:health.summaryHeading}}, the Health model lists the {{label:health.severityHigh}} and {{label:health.severityMedium}} problems that matter most. Then it lists up to five {{label:health.noteworthy}} things to do. Icons show what each item is about, such as an integration's logo or an automation. The last item says how many problems from the previous scan are gone.

Open **{{label:health.coverage}}** to see how many items the scan checked in each category. {{label:health.coverageOff}} and {{label:health.coverageSkipped}} mean that the scan didn't check the category this time, so it has no findings. {{label:health.coverageTimedOut}} means that the category keeps its previous findings, each marked {{label:health.statusNotScanned}}. {{label:health.coverageFailed}} means that it hit an error and has no findings this time.

Open **{{label:health.sentTitle}}** to see exactly what Phoenix sent to the AI model. The part under {{label:health.sentSummary}} has problem types, counts, names, and the review's one-line reasons, but no evidence or log excerpts. A name or a reason might include an entity ID.

The part under {{label:health.sentReview}} has names, areas, evidence, and log excerpts, with each email address replaced by "[email]". It also has recent events that might explain a problem, such as when Home Assistant started, automations that restart or reload part of it, and problems in its log. Phoenix never sends findings about devices a guardrail hides.

For a cloud model, Phoenix replaces the IP addresses and failed sign-in host names in log excerpts with placeholders such as `<public-address>`.

**{{label:health.clearResults}}** removes the last scan's results and every administrator's verdicts, but keeps ignored findings, exclusions, and settings. Phoenix cancels fixes still waiting for approval. Until the next scan, the Health agent has no findings to fix, and that scan marks no finding {{label:health.statusNew}}, because it has nothing to compare with.

## Review {#review}

After the scan, the Health model reviews the findings. Choose that model in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model). If its account is gone, the review uses {{label:shell.agentChat}}'s model.

When one cause explains several findings, the model names it under {{label:health.causesTitle}}. For example, a network drive goes offline and takes its backups and drive sensors with it. Open the count below a cause to list the findings it covers. Select a name to open that item's page in Home Assistant, or its copy button to copy the ID.

If some findings weren't reviewed, the window says how many. If no model reviewed them, the window says that the scan's rules alone ranked the findings.

Related: [How the Health Review Works](guide:topic.healthReview)

## Language {#language}

The Health model writes the review's reasons, causes, and summary in the language the panel shows when the scan starts. It keeps the names of devices, automations, and other items as Home Assistant shows them.

If you later show the panel in another language, this window says which language the review is in. To read the review in the panel's language, select **Translate into** on the toolbar.

Translating needs Health access and sends the review's text to the Health model. Phoenix checks that each translated note keeps the original's numbers, entity IDs, and item names. A note that fails the check stays as written, and the window says how many did.

Until the next scan, everyone who views the review in that language sees the same translation. Select **{{label:health.showOriginal}}** on the toolbar to show the text as written. Select it again to show the translation.
