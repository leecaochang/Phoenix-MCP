---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["grant", "consent", "scan"], "sectionKeywords": { "access": ["one hour", "extend", "end", "consent"], "scan": ["cancel", "progress"], "results": ["summary", "coverage", "what was sent", "sent to the AI model"], "review": ["probably fine", "verdict", "shared cause", "causes behind several findings", "decision model", "reviewing model", "control paths", "conflict", "redundant"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/health_bridge.ts"] }
---
Your Health access, the scan, and a short account of what the last scan found.

## Health access {#access}

The Health agent needs Health access to read the home and propose fixes. The first **{{label:health.scanStart}}** or **{{label:health.askAgent}}** asks you to agree to what it allows:

- It reads every device and entity, except those MESA prohibits.
- With the Security Checkup on, it also reads Home Assistant's users, sign-in sessions, tokens and YAML files, and Phoenix's own keys.
- It changes something only to fix a problem the scan found, and only after you approve that change.
- It lasts one hour. **{{label:health.accessExtend}}** adds an hour, up to eight hours from when you agreed, and **{{label:health.accessEnd}}** stops it.

Access is yours alone. Other administrators start their own. It ends when you stop being an administrator, and it survives a Home Assistant restart until its time is up. When it ends, any of its changes still waiting for approval are cancelled.

## The scan {#scan}

**{{label:health.scanStart}}** checks the whole home, section by section, and shows each section's progress. **{{label:health.scanCancel}}** stops it. Sections that finished keep their new results, and the rest keep the previous ones. One scan runs at a time for the whole home.

Each section shows a coloured mark while it waits, scans and finishes. **{{label:health.analyzing}}** follows while the Health model reviews the findings, then the results take the place of the progress.

The scan only reads. It takes a few seconds on most homes.

## Results {#results}

The counts show how many findings of each severity are open, and how many were judged probably fine. The Health model writes a short summary after the scan, shown first under **{{label:health.summaryHeading}}**.

**{{label:health.coverage}}** opens to show what each section checked, and which sections were turned off, ran out of time or were skipped.

**{{label:health.sentTitle}}** opens to show exactly what Phoenix sent to the AI provider. **{{label:health.sentSummary}}** holds problem types, counts and names, never entity IDs or log text. **{{label:health.sentReview}}** holds names with email addresses replaced, areas, evidence and log excerpts.

**{{label:health.clearResults}}** removes the last scan's results for every administrator. Ignored findings, exclusions and settings stay, and fixes still waiting for approval are cancelled.

## Review {#review}

After the scan, the Health model set in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) reviews the findings. The rules know that a reading is impossible for a room; the model can tell it comes from an oven.

For each finding it decides whether the finding needs attention, is probably fine for this home, or can't be told, and gives a one-line reason. It can also raise or lower a severity.

Many findings of one kind are reviewed together, from a few examples, the way the Findings window folds them. High findings and safety devices, such as smoke sensors and locks, are always reviewed one by one. A long list is reviewed in up to four calls made at the same time; anything past that is counted as not reviewed.

Under **{{label:health.causesTitle}}** it names one cause that explains several findings, such as a network drive that went offline and took its backups and drive sensors with it. Open the count below a cause to list the findings it covers. Findings about devices MESA prohibits are never sent.

Without an AI model in Agent Chat or Settings, a decision model account gives verdicts without reasons. Without either, the scan's rules alone rank the findings, and this window says so.

The review also reads how your automations drive each device: directly, through a scene or script, or by area, floor, label or device.

It reports a **{{label:health.sectionControl}}** finding when automations work against each other on one device, or repeat each other at the same time. One light turned on and off at sunset is a conflict. On at one time and off at another is normal. Without an AI model, coverage shows this section as skipped.

Scenes and scripts you run yourself, from a dashboard or by voice, count too. An automation that keeps undoing one soon after, such as every few minutes or on motion, is a conflict. A fixed bedtime off is not.
