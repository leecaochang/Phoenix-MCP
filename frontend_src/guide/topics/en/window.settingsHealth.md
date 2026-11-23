---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["health", "checkup", "scan", "model", "thresholds", "sections", "security", "security checkup"], "sectionKeywords": { "health": ["turn off", "Health workspace"], "health-model": ["account", "model", "provider", "Health agent", "summary", "review"], "thresholds": ["battery", "offline", "idle", "database"], "sections": ["turn off a section", "outside lookups", "OSV"], "places": ["usual sign-in places", "forget", "sign-in address"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
Turn the Health checkup on or off, choose the model it uses, and set the thresholds it ranks by. Every administrator shares these settings. A change applies from the next scan.

## {{label:settings.healthEnableLabel}} {#health}

Shows the [Health workspace](guide:workspace.health). On by default.

Turning it off hides the workspace, stops a running scan, and ends every administrator's Health access. The last report, ignored findings, and these settings stay for when you turn it on again.

## {{label:health.securityEnableLabel}} {#security}

Adds the Security Checkup to every scan. It checks who can sign in to Home Assistant and from where, what changed, and how it can be reached. It also finds secrets written into files and checks Phoenix's own access. On by default. Its sections are listed under **{{label:health.securityTitle}}** in **{{label:health.setSections}}**.

Its findings are only ever explained, never judged by the AI model. An AI model in the cloud sees them with names and addresses hidden; a model on a server at home sees them as they are.

## The model {#health-model}

**{{label:health.setAccount}}** and **{{label:health.setModel}}** choose the AI account the Health agent uses in Agent Chat, and the one that [reviews](guide:window.healthSummary#review) and summarizes each scan. **{{label:health.setAccountChat}}**, the default, uses whatever account and model Agent Chat is set to.

Choose an account with enough capacity for long answers: the agent reads many findings at once.

## Thresholds {#thresholds}

Under **{{label:health.sectionBatteries}}**:

- **{{label:health.setBatteryHigh}}**: 1 to 365 (default 14).
- **{{label:health.setBatteryMedium}}**: 1 to 730 (default 60).
- **{{label:health.setBatteryEmpty}}**: 0 to 50 (default 10).

Under **{{label:health.setChecksTitle}}**:

- **{{label:health.setOfflineGrace}}**: 5 to 10080 (default 60). Battery devices get four times longer, as they sleep between reports.
- **{{label:health.setAutomationIdle}}**: 0 to 3650 (default 90). 0 turns the check off.
- **{{label:health.setDatabaseWindow}}**: 1 day (default) or 7 days.

## Sections {#sections}

Open **{{label:health.setSections}}** to see a switch for each section. Turn one off to skip it in every scan. It shows as turned off in the coverage list.

**{{label:health.sectionOutside}}** is the only section that contacts services outside your home, so it is off until you turn it on. It sends the names and versions of the packages your custom integrations use to OSV, a public database of known vulnerabilities. It also reads Home Assistant's release notes from its website, sending nothing about your home.

With the Security Checkup on, it also downloads DB-IP's free location data once a month. Sign-in addresses are looked up in it at home, so no address leaves your network.

## {{label:health.placesTitle}} {#places}

With the Security Checkup on, this lists the public addresses each user signed in from in the last 90 days. A sign-in from any other public address is reported as a new place.

**{{label:health.placesForget}}** removes one address, and **{{label:health.placesForgetUser}}** removes all of one user's. A sign-in from a forgotten address is reported again at the next checkup. **{{label:health.placesForgetAll}}** removes every address, and the next checkup learns them again without reporting them. Only Phoenix's own record changes, so no approval is needed.
