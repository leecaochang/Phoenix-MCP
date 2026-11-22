---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["health", "checkup", "scan", "model", "thresholds", "sections"], "sectionKeywords": { "health": ["turn off", "Health workspace"], "health-model": ["account", "model", "provider", "Health agent", "summary", "review"], "thresholds": ["battery", "offline", "idle", "database"], "sections": ["turn off a section"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
Turn the Health checkup on or off, choose the model it uses, and set the thresholds it ranks by. Every administrator shares these settings. A change applies from the next scan.

## {{label:settings.healthLabel}} {#health}

Shows the [Health workspace](guide:workspace.health). On by default.

Turning it off hides the workspace, stops a running scan, and ends every administrator's Health access. The last report, ignored findings, and these settings stay for when you turn it on again.

## The model {#health-model}

**{{label:health.setAccount}}** and **{{label:health.setModel}}** choose the AI account the Health agent uses in Agent Chat, and the one that [reviews](guide:window.healthSummary#review) and summarizes each scan. **{{label:health.setAccountChat}}**, the default, uses whatever account and model Agent Chat is set to.

Choose an account with enough capacity for long answers: the agent reads many findings at once.

## Thresholds {#thresholds}

- Battery High: empty within 1 to 365 days (default 14).
- Battery Medium: empty within 1 to 730 days (default 60).
- Battery empty level: 0 to 50% (default 10).
- Offline: 5 to 10080 minutes (default 60). Battery devices get four times longer, as they sleep between reports.
- Automation idle: 0 to 3650 days (default 90). Set to 0 to turn the check off.
- Database noise: 1 day (default) or 7 days.

## Sections {#sections}

Turn off a section to skip it in every scan. It shows as turned off in the coverage list.
