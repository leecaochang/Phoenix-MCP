---
{ "id": "window.healthExclusions", "title": "{{label:health.exclusionsTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["skip", "exclude", "area", "label", "integration"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
Choose what every scan skips. Select **{{label:health.excludeAll}}** to list areas, labels, integrations, devices, and entities together, so one search finds any of them. To list one kind, select it instead. Then turn on each item the scan should skip.

An exclusion covers whatever is in it when the scan runs. If you later add a device to an excluded area, or give it an excluded label, the scan skips it too.
