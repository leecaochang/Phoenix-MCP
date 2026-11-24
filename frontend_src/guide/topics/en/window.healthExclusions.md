---
{ "id": "window.healthExclusions", "title": "{{label:health.exclusionsTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["skip", "exclude", "area", "label", "integration"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
What every scan skips. Select what to exclude by: areas, labels, integrations, devices, or entities. Then turn on each item the scan should skip.

An exclusion covers whatever is in it when the scan runs. If you later add a device to an excluded area, or give it an excluded label, the scan skips it too.
