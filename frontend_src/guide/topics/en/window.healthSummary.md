---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["grant", "consent", "scan"], "sectionKeywords": { "access": ["one hour", "extend", "end", "consent"], "scan": ["cancel", "progress"], "results": ["summary", "coverage", "what was sent"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "frontend_src/utils/health_bridge.ts"] }
---
Your Health access, the scan, and a short account of what the last scan found.

## Health access {#access}

The Health agent needs Health access to read the home and propose fixes. Select **{{label:health.accessStart}}** and agree to what it allows:

- It reads every device and entity, except those MESA prohibits.
- It changes something only to fix a problem the scan found, and only after you approve that change.
- It lasts one hour. **{{label:health.accessExtend}}** adds an hour, up to eight hours from when you agreed, and **{{label:health.accessEnd}}** stops it.

Access is yours alone. Other administrators start their own. It ends when you stop being an administrator, and it survives a Home Assistant restart until its time is up. When it ends, any of its changes still waiting for approval are cancelled.

## The scan {#scan}

**{{label:health.scanStart}}** checks the whole home, section by section, and shows each section's progress. **{{label:health.scanCancel}}** stops it. Sections that finished keep their new results, and the rest keep the previous ones. One scan runs at a time for the whole home.

The scan only reads. It takes a few seconds on most homes.

## Results {#results}

The counts show how many findings of each severity are open. If you use Agent Chat with an AI model, it writes a short summary after the scan. **{{label:health.whatWasSent}}** shows exactly what the model received: problem types, counts and names, never entity IDs or log text.

The coverage list shows what each section checked, and which sections were turned off, ran out of time or were skipped.
