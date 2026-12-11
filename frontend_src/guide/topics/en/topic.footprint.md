---
{ "id": "topic.footprint", "title": "What Phoenix Installs and Contacts", "parent": "topic.security", "order": 10, "keywords": ["inventory", "footprint", "dependencies", "supply chain", "outbound", "firewall"], "sectionKeywords": { "code": ["PyPI", "Python packages", "Babel", "maxminddb", "MaxMind", "requirements"], "contacts": ["internet", "outbound", "hosts", "telemetry", "usage reports", "OSV", "DB-IP"], "health-reads": ["sign-in", "long-lived access token", "secrets", "YAML"], "shared-process": ["compromised package", "malicious package", "trust"] }, "covers": ["custom_components/phoenix_mcp/manifest.json", "custom_components/phoenix_mcp/health/outside.py", "custom_components/phoenix_mcp/health/geo.py", "custom_components/phoenix_mcp/oauth_client_metadata.py"] }
---
Phoenix needs two Python packages and connects to only a few places. Review those packages. If you limit outbound traffic, allow those places through your firewall.

Related: [What leaves your home](guide:topic.security#leaves-home), [What's stored where](guide:topic.security#stored)

## The code you install {#code}

You install Phoenix from its GitHub repository, through the [Marketplace](guide:topic.install#marketplace).

Phoenix uses these Python packages from PyPI:

- Babel writes numbers in your language when Phoenix reports a state. In [Phoenix MCP Pro](guide:topic.pro), it also finds the country and currency that Health's repairs set.
- maxminddb, MaxMind's open-source reader for location databases, finds the country and network of the IP address a sign-in came from. Phoenix loads it only when the [Security Checkup](guide:topic.healthSecurity) looks up an address.

Home Assistant OS and Home Assistant Container already include Babel for Home Assistant's own integrations. Phoenix uses that copy when it's new enough. Otherwise, or on other installations, Home Assistant installs it for Phoenix.

Home Assistant installs maxminddb only for Phoenix, at the exact version Phoenix requires. A new maxminddb release reaches you only with a Phoenix update.

If {{label:settings.agentcliGlobalLabel}} (for {{label:shell.agentChat}}) or {{label:settings.injectLabel}} is on, Home Assistant loads a Phoenix script on every page for everyone who signs in. For someone who isn't an administrator, the script shows nothing and deletes any {{label:shell.agentChat}} conversation left in that browser.

Phoenix itself never downloads code. When you approve an update to an integration from the Marketplace, or a reinstall in [Phoenix MCP Pro](guide:topic.pro), the Marketplace downloads that integration. The files that Phoenix downloads hold only data, such as the Security Checkup's location data. Phoenix reads that data and never runs it.

## Where Phoenix connects {#contacts}

Phoenix has no server of its own, sends no usage reports, and doesn't check for updates. Home Assistant tells you about new versions through the Marketplace.

While it runs, Phoenix connects only to these places:

- The AI provider of each account you add, at that provider's addresses.
- The ESPHome Device Builder that the ESPHome integration uses, on your network.
- The web address an app names for itself when it signs in with OAuth. After an administrator opens the sign-in request, Phoenix reads the app's name there. Phoenix connects only to a public address, never to one inside your network.

The {{label:health.sectionOutside}} setting of the {{label:settings.healthLabel}} is off by default. While it's on, Phoenix also connects to these places:

- `www.home-assistant.io` for Home Assistant's release notes.
- `raw.githubusercontent.com` for the HACS list of removed repositories.
- `api.osv.dev` for known vulnerabilities. Phoenix sends it the names and versions of the Python packages your custom integrations use.
- `download.db-ip.com` for location data, when a Security Checkup scan or the {{label:health.placesTitle}} list has addresses to look up. Phoenix downloads the data at most once a month. If a download fails, Phoenix tries again the next day.

Each {{label:settings.healthLabel}} scan also reads the release notes of pending updates other than Home Assistant Core, even while {{label:health.sectionOutside}} is off. It doesn't read them again for a version your decision provider has already judged. The notes come from Home Assistant's update entities. Some of those download them first, as the Marketplace's entities do from GitHub.

Installing or updating Phoenix also needs GitHub, and PyPI for its packages.

Related: [Health sections](guide:window.settingsHealth#sections)

## What the Security Checkup reads {#health-reads}

The Security Checkup reads more than any agent can: Home Assistant's users, sign-in records, the records of its long-lived access tokens, and YAML files. It shows an administrator each line a secret is written on. The agent learns only where the secret sits, never its value.

Only administrators see the findings, and no access key you create can read them. When the Health agent runs on a cloud AI model, Phoenix hides IP addresses and the names of people, access keys, tokens, and automations from the model. File names and app names stay visible.

Related: [{{label:health.securityEnableLabel}}](guide:window.settingsHealth#security), [The administrator side](guide:topic.security#admin)

## Integrations share one process {#shared-process}

Every integration and Python package runs inside Home Assistant's own process, and so do Phoenix and its two packages. Any of them can read what Home Assistant can, including tokens and secrets.yaml.

- Install only integrations you trust, and only the ones you need.
- To check your custom integrations' Python packages for known vulnerabilities, enable **{{label:health.sectionOutside}}** in the {{label:settings.healthLabel}}. If you'd rather keep it off, enable it for a scan now and then.
