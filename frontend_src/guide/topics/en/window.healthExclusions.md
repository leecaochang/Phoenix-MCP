---
{ "id": "window.healthExclusions", "title": "{{label:health.exclusionsTitle}}", "parent": "workspace.health", "order": 6, "keywords": ["skip", "exclude", "area", "label", "integration"], "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
What every scan skips. Choose areas, labels, integrations, devices or entities, then turn on each one to skip.

A rule follows current membership. A device you later add to an excluded area, or give an excluded label, is skipped too. The coverage list counts what was skipped.
