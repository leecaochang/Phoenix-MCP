---
{ "id": "window.healthIgnored", "title": "{{label:health.ignoredTitle}}", "parent": "workspace.health", "order": 4, "keywords": ["hidden", "ignore"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
This window lists the findings you or another administrator ignored, and how long each stays hidden. Select **{{label:health.unignore}}** to put one back in the list.

A finding you ignored with {{label:health.ignoreUntilChanged}} comes back by itself when the problem changes, such as a battery finding whose severity rises. A new estimate of how long the battery lasts isn't a change by itself.

A problem that only lasts longer isn't a change unless its severity rises. For example, an offline device goes from {{label:health.severityMedium}} to {{label:health.severityHigh}} after a day, so its finding comes back once.

If a different entity goes missing, that's a change, even when the number of missing entities stays the same.
