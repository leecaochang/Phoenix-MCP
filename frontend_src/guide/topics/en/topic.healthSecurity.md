---
{ "id": "topic.healthSecurity", "title": "The Security Checkup", "parent": "workspace.health", "order": 12, "keywords": ["security", "Security Checkup"], "sectionKeywords": { "checks": ["failed sign-in", "bans", "multi-factor", "administrators", "access token", "new user", "trusted networks", "trusted proxies", "webhook", "plain HTTP", "uptime monitor", "secrets.yaml", "password in YAML", "pass-through", "OAuth", "MESA off"], "sign-in-places": ["location", "country", "network owner", "DB-IP", "new place", "data center", "VPN", "Tailscale", "proxy", "tunnel", "forwarded headers", "reverse proxy", "X-Forwarded-For", "forget place"], "repairs": ["revoke key", "remove sign-in", "delete token", "turn MESA on", "make local only", "repair"] } }
---
With the [Security Checkup](guide:window.settingsHealth#security) on, each scan also checks who can sign in to Home Assistant, from where, and how it can be reached. The agent can explain a security finding, but the [review](guide:window.healthSummary#review) never gives one a verdict.

## What it checks {#checks}

- {{label:health.sectionSignin}}: failed sign-ins and their addresses, no address ban after repeated failed sign-ins, administrators without multi-factor authentication, more than three administrators, and sign-ins from a new public address.
- {{label:health.sectionAccess}}: long-lived access tokens unused for 90 days or used from outside your home network. It also reports users and administrators added since the last scan, integrations added in the last 30 days, and frequent restarts.
- {{label:health.sectionExposure}}: sign-in through trusted networks, a trusted proxy range wider than a proxy needs, and webhook triggers open to the internet. It also reports an outside address on plain HTTP and a missing outside uptime monitor.
- {{label:health.sectionSecrets}}: passwords, keys, and tokens written straight into YAML files, and web addresses that contain a user name and password. The finding shows the file, the line, and the key name, never the value.
- {{label:health.sectionPhoenix}}: Phoenix's own keys and OAuth sign-ins unused for 90 days, pass-through keys with no expiry date, and MESA turned off.

## Sign-in places {#sign-in-places}

The first scan learns where each user signs in from without reporting it, and keeps those public addresses as that user's usual sign-in places. After that, Phoenix reports a sign-in from any other public address as a new place once, and it becomes a usual place too.

If you don't recognize a new place, select **{{label:health.placesForgetPlace}}**. Phoenix reports it again whenever a scan finds a session that uses it.

With [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) on, each public address shows its country and network owner. Phoenix never looks up addresses inside your home network or a Tailscale network.

A new sign-in place, or a token used from outside your home network, ranks {{label:health.severityHigh}} in either of these cases:

- It's in a country other than your home's, and none of the usual sign-in places is in that country.
- It's on a data center, cloud, or VPN network that none of the usual sign-in places uses.

If sign-ins reach Home Assistant through a proxy app, such as a tunnel, Home Assistant might see only the proxy's address. In that case, Phoenix can't tell where anyone signs in from.

To fix that, go to **Settings** > **System** > **Network** > **HTTP server**. Under **Reverse proxy**, turn on **Trust X-Forwarded-For** and add the proxy's address to **Trusted proxies**. On older Home Assistant releases, set `use_x_forwarded_for` and `trusted_proxies` under `http:` in your YAML configuration.

## Repairs {#repairs}

Some security findings have a repair, which waits for your approval:

- **{{label:health.revokeKey}}** for an unused Phoenix access key
- **{{label:health.removeSignIn}}** for an unused OAuth sign-in
- **{{label:health.deleteToken}}** for an unused long-lived access token
- **{{label:health.turnOnMesa}}** when MESA is off
- **{{label:health.makeLocalOnly}}** for a webhook trigger open to the internet

Before a repair runs, Phoenix checks again that the key, sign-in, or token is still unused. A key that Assist, the Voice Agent, AI Task, or the Decisions entity uses never gets a repair.

A pass-through key with no expiry date has no repair, because a key's expiry can't change after you create it. Create a new key with an expiry date, move the app to it, and revoke the old one.
