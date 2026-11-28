---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["health", "checkup", "scan", "model", "thresholds", "categories", "security", "Security Checkup"], "sectionKeywords": { "health": ["turn off", "Health workspace"], "health-model": ["account", "model", "provider", "Health agent", "summary", "review"], "thresholds": ["battery", "offline", "idle", "database"], "sections": ["turn off a category", "outside lookups", "OSV"], "places": ["usual sign-in places", "forget", "sign-in address"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
Turn the Health Checkup on or off and choose its model, its thresholds, and the categories it scans. Every administrator shares these settings. Changes to thresholds and categories apply from the next scan.

## {{label:settings.healthEnableLabel}} {#health}

Shows the [Health workspace](guide:workspace.health). On by default.

Turning it off hides the workspace, stops a running scan, and ends every administrator's Health access. The last report, ignored findings, and these settings stay for when you turn it on again.

## {{label:health.securityEnableLabel}} {#security}

Adds the [Security Checkup](guide:topic.healthSecurity#checks) to every scan. It checks who can sign in to Home Assistant, from where, and how it can be reached. It also checks your apps and custom integrations that replace parts of Home Assistant. For a secret written into a file, the finding shows where it is but never the value. On by default.

Turn its categories on or off under {{label:health.securityTitle}} in **{{label:health.setSections}}**. Turning this switch off skips those categories and hides {{label:health.placesTitle}}.

The AI model can explain these findings, but it never reviews them or adds them to the scan summary. An AI model in the cloud sees them with names and addresses hidden, while a model on a server at home sees them as they are.

## The model {#health-model}

Select the AI account in **{{label:health.setAccount}}**. The Health agent uses it in Agent Chat, and Phoenix uses it to [review](guide:window.healthSummary#review) and summarize each scan. **{{label:health.setAccountChat}}** (default) follows the account and model that Agent Chat uses. With any other account, select its model in **{{label:health.setModel}}**.

The review sends many findings in each request and asks for a verdict on every one. Select a model that handles long requests and long answers.

## Thresholds {#thresholds}

Under {{label:health.sectionBatteries}}:

- **{{label:health.setBatteryHigh}}**: 1 to 365 (default 14)
- **{{label:health.setBatteryMedium}}**: 1 to 730 (default 60)
- **{{label:health.setBatteryEmpty}}**: 0 to 50 (default 10)

Under {{label:health.setChecksTitle}}:

- **{{label:health.setOfflineGrace}}**: 5 to 10,080 (default 60). Battery devices get four times as long, because they sleep between reports.
- **{{label:health.setAutomationIdle}}**: a scan reports an automation, script, or helper that goes [unused](guide:topic.healthChecks#tidy-ups) this long. 0 to 3,650 (default 90). Set to 0 to turn the check off.
- **{{label:health.setDatabaseWindow}}**: a scan reports an entity that writes an average of 1,000 or more rows a day to Home Assistant's [database](guide:topic.healthChecks#database) over this period. **{{label:health.setDatabaseWindowDay}}** (default) or **{{label:health.setDatabaseWindowWeek}}**.

## Categories {#sections}

To skip a category in every scan, turn off its switch in **{{label:health.setSections}}**. {{label:health.coverage}} then shows it as {{label:health.coverageOff}}.

Apart from your AI accounts, **{{label:health.sectionOutside}}** is the only category where Phoenix itself contacts services outside your home. It's off by default. It sends the names and versions of the packages your custom integrations use to OSV, a public database of known vulnerabilities.

It also reads the release notes on the Home Assistant website to see whether an update breaks an integration you use. To check the custom integrations you installed by hand, it downloads the HACS list of removed repositories from GitHub. Neither sends anything about your home.

Two other categories ask Home Assistant for information it might fetch from outside your home. For {{label:health.sectionUpdates}}, Phoenix asks for each pending update's release notes, which Home Assistant might download from GitHub or the update's maker. For {{label:health.sectionSystem}}, Phoenix asks for your list of backups, which Home Assistant builds by reading each backup location, such as Home Assistant Cloud.

If the Security Checkup is on too, Phoenix downloads DB-IP's free location data at most once a month. It downloads only when a scan or the {{label:health.placesTitle}} list has addresses to look up. Phoenix looks up each address in its local copy of that data, so no address leaves your network.

## {{label:health.placesTitle}} {#places}

With the Security Checkup on, Phoenix remembers the public addresses each user signs in from, and forgets an address after 90 days without seeing it in use. The Security Checkup reports a sign-in from any other public address as a new place.

The list is sorted by user, each user's newest address first, until you select a column header to sort by it. With **{{label:health.sectionOutside}}** on, each address shows its country and provider. Select **{{label:health.placesForget}}** to remove one address, and confirm when it asks. If a session still uses a forgotten address, the next scan reports it as a new place.

**{{label:health.placesForgetAll}}** removes every address, and the next scan learns them again without reporting any. Forgetting needs no approval, because it changes only Phoenix's own record.
