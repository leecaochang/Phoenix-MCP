---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["health", "checkup", "scan", "model", "thresholds", "categories", "security", "Security Checkup"], "sectionKeywords": { "health": ["turn off", "disable", "Health workspace"], "health-model": ["account", "model", "provider", "Health agent", "summary", "review"], "thresholds": ["battery", "offline", "idle", "database"], "sections": ["turn off a category", "outside lookups", "OSV"], "places": ["usual sign-in places", "forget", "sign-in address"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
Enable or disable the {{label:settings.healthLabel}} and choose its model, its thresholds, and the categories it scans. Every administrator shares these settings. Changes to thresholds and categories apply from the next scan.

## {{label:settings.healthEnableLabel}} {#health}

Shows the [Health workspace](guide:workspace.health). On by default.

Disabling it hides the workspace, stops a running scan, and ends every administrator's Health access. The last report, ignored findings, and these settings stay for when you enable it again.

## {{label:health.securityEnableLabel}} {#security}

Adds the [Security Checkup](guide:topic.healthSecurity#checks) to every scan. On by default.

It checks who can sign in to Home Assistant, from where, and how Home Assistant can be reached. It also checks your apps and any custom integrations that replace parts of Home Assistant.

If a secret is written into a file, the finding shows you the line as written. The agent sees only where the secret is, never its value.

Enable or disable its categories under {{label:health.securityTitle}} in **{{label:health.setSections}}**. Disabling the Security Checkup skips those categories and hides {{label:health.placesTitle}}.

The AI model can explain these findings, but it never reviews them or adds them to the scan summary.

An AI model in the cloud sees these findings with IP addresses and the names of people, access keys, tokens, and automations removed. File names and app names stay visible. A model on a server at home sees the IP addresses and names too.

## The model {#health-model}

Select the AI provider account in **{{label:health.setAccount}}**. The Health agent uses it in {{label:shell.agentChat}}, and Phoenix uses it to [review](guide:topic.healthReview) and summarize each scan. **{{label:health.setAccountChat}}** (default) follows the account and model that {{label:shell.agentChat}} uses. With any other account, select its model in **{{label:health.setModel}}**.

The review sends many findings in each request and asks for a verdict on each finding or group of similar findings. Select a model that handles long requests and long answers.

## Thresholds {#thresholds}

Under {{label:health.sectionBatteries}}:

- **{{label:health.setBatteryHigh}}**: 1 to 365 (default 14)
- **{{label:health.setBatteryMedium}}**: 1 to 730 (default 60)
- **{{label:health.setBatteryEmpty}}**: 0 to 50 (default 10)

Under {{label:health.setChecksTitle}}:

- **{{label:health.setOfflineGrace}}**: 5 to 10,080 (default 60). Battery devices get four times as long, because they sleep between reports.
- **{{label:health.setAutomationIdle}}**: a scan reports an automation, script, or helper that goes [unused](guide:topic.healthChecks#tidy-ups) this long. 0 to 3,650 (default 90). Set to 0 to disable the check.
- **{{label:health.setDatabaseWindow}}**: a scan reports an entity that writes an average of 1,000 or more rows a day to Home Assistant's [database](guide:topic.healthChecks#database) over this period. **{{label:health.setDatabaseWindowDay}}** (default) or **{{label:health.setDatabaseWindowWeek}}**.

## Categories {#sections}

To skip a category in every scan, turn off its switch in **{{label:health.setSections}}**. {{label:health.coverage}} then shows it as {{label:health.coverageOff}}.

Apart from calls to your AI provider accounts, a scan contacts services outside your home only for the {{label:health.sectionOutside}} category, which is off by default. That category sends the names and versions of the packages your custom integrations use to OSV, a public database of known vulnerabilities.

It also reads the release notes on the Home Assistant website to see whether an update breaks an integration you use. To check the custom integrations you installed by hand, it downloads the HACS list of removed repositories from GitHub. Neither request sends anything about your home.

Two other categories ask Home Assistant for information it might fetch from outside your home. For {{label:health.sectionUpdates}}, Phoenix asks for each pending update's release notes, which Home Assistant might download from GitHub or the update's maker. For {{label:health.sectionSystem}}, Phoenix asks for your list of backups, which Home Assistant builds by reading each backup location, such as Home Assistant Cloud.

If both {{label:health.sectionOutside}} and the Security Checkup are on, Phoenix downloads DB-IP's location data at most once a month. The download starts only when a scan or the {{label:health.placesTitle}} list has addresses to look up. If it fails, Phoenix tries again the next day.

Phoenix looks up each address in the downloaded copy, so no address leaves your network.

Related: [What Phoenix Installs and Contacts](guide:topic.footprint#contacts)

## {{label:health.placesTitle}} {#places}

With the Security Checkup on, Phoenix remembers the public addresses each user signs in from. It forgets an address it hasn't seen in use for 90 days. After the first scan learns the addresses in use, the Security Checkup reports a sign-in from any other public address as a new place.

To change the order of the list, select a column header. With {{label:health.sectionOutside}} on, each address shows its country and network owner. To remove one address, select **{{label:health.placesForget}}** and confirm. If a session still uses that address, the next scan reports it as a new place.

**{{label:health.placesForgetAll}}** removes every address, and the next scan learns them again without reporting any. Forgetting needs no approval, because it changes only Phoenix's own record.
