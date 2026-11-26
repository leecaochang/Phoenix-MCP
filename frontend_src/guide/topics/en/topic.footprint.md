---
{ "id": "topic.footprint", "title": "What Phoenix Installs and Contacts", "parent": "topic.security", "order": 10, "keywords": ["inventory", "footprint", "dependencies", "supply chain", "outbound", "firewall"], "sectionKeywords": { "code": ["PyPI", "Python packages", "Babel", "jsonschema", "maxminddb", "MaxMind", "requirements"], "contacts": ["internet", "outbound", "hosts", "telemetry", "usage reports", "OSV", "DB-IP"], "health-reads": ["sign-in", "long-lived access token", "secrets", "YAML"], "shared-process": ["compromised package", "malicious package", "trust"] }, "covers": ["custom_components/phoenix_mcp/manifest.json", "custom_components/phoenix_mcp/health/outside.py", "custom_components/phoenix_mcp/health/geo.py", "custom_components/phoenix_mcp/oauth_client_metadata.py"] }
---
Phoenix needs three Python packages and connects to only a few places. Review those packages. If you limit outbound traffic, allow those places through your firewall.

Related: [What leaves your home](guide:topic.security#leaves-home), [What's stored where](guide:topic.security#stored)

## The code you install {#code}

You install Phoenix from its GitHub repository, through the [Marketplace](guide:topic.install#marketplace) or [HACS](guide:topic.install#hacs). MESA, the safety layer Phoenix uses to check changes, ships inside Phoenix.

Phoenix uses these Python packages from PyPI:

- Babel writes numbers in your language when Phoenix reports a state.
- jsonschema checks the details of tool calls that arrive through Assist. It does this only on Home Assistant releases before 2026.9.
- maxminddb, MaxMind's open-source reader for location databases, finds the country and network of the IP address a sign-in came from. Phoenix loads it only when the [Security Checkup](guide:topic.healthSecurity) looks up an address.

Home Assistant OS and Home Assistant Container already include Babel and jsonschema for Home Assistant's own integrations. Phoenix uses those copies when they're new enough. Otherwise, or on other installations, Home Assistant installs them for Phoenix.

Home Assistant installs maxminddb only for Phoenix, at the exact version Phoenix requires. A new maxminddb release reaches you only with a Phoenix update.

Phoenix itself never downloads code. The only files it downloads hold data, such as the Security Checkup's location data, which Phoenix reads and never runs.

## Where Phoenix connects {#contacts}

Phoenix has no server of its own, sends no usage reports, and doesn't check for updates. Home Assistant and HACS tell you about new versions.

While it runs, Phoenix connects only to these places:

- The AI provider of each account you add, at that provider's addresses.
- The ESPHome Device Builder that the ESPHome integration uses, on your network.
- The web address an app names for itself when it signs in with OAuth. After an administrator opens the sign-in request, Phoenix reads the app's name there. Phoenix connects only to a public address, never to one inside your network.
- `www.home-assistant.io` for Home Assistant's release notes, `api.osv.dev` for known vulnerabilities, and `raw.githubusercontent.com` for the HACS list of removed repositories, only while **{{label:health.sectionOutside}}** is on in the Health Checkup. It's off by default.
- `download.db-ip.com`, when the Security Checkup and **{{label:health.sectionOutside}}** are both on. Phoenix downloads the location data at most once a month. If a download fails, it tries again the next day.

Installing or updating Phoenix also needs GitHub, and PyPI for its packages.

Related: [Health sections](guide:window.settingsHealth#sections)

## What the Security Checkup reads {#health-reads}

The Security Checkup reads more than any agent can: Home Assistant's users, sign-in records, the records of its long-lived access tokens, and YAML files. It reports where a secret sits, never its value.

Only administrators see the findings, and no access key you create can read them. When the Health agent runs on an AI model in the cloud, it sees these findings with names and IP addresses hidden.

Related: [{{label:health.securityEnableLabel}}](guide:window.settingsHealth#security), [The administrator side](guide:topic.security#admin)

## Integrations share one process {#shared-process}

Every integration and every Python package runs inside Home Assistant's own process, Phoenix and its three packages included. Any of them can read what Home Assistant can, including tokens and secrets.yaml.

- Install only integrations you trust, and only the ones you need.
- To check the packages your custom integrations use against known vulnerabilities, turn on **{{label:health.sectionOutside}}** in the Health Checkup. If you'd rather keep it off, turn it on for a scan now and then.
