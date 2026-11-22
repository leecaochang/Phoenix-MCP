---
{ "id": "window.healthSettings", "title": "{{label:health.settingsTitle}}", "parent": "workspace.health", "order": 5, "keywords": ["thresholds", "sections"], "sectionKeywords": { "thresholds": ["battery", "offline", "idle", "database"], "sections": ["turn off"] }, "covers": ["frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx"] }
---
The thresholds the scan ranks by, shared by every administrator. A change applies from the next scan.

## Thresholds {#thresholds}

- Battery High: empty within 1 to 365 days (default 14).
- Battery Medium: empty within 1 to 730 days (default 60).
- Battery empty level: 0 to 50% (default 10).
- Offline: 5 to 10080 minutes (default 60). Battery devices get four times longer, as they sleep between reports.
- Automation idle: 0 to 3650 days (default 90). Set to 0 to turn the check off.
- Database noise: 1 day (default) or 7 days.

## Sections {#sections}

Turn off a section to skip it in every scan. It shows as turned off in the coverage list.
