---
{ "id": "topic.healthSecurity", "title": "The Security Checkup", "parent": "workspace.health", "order": 12, "keywords": ["security", "Security Checkup"], "sectionKeywords": { "checks": ["failed sign-in", "bans", "multi-factor", "administrators", "access token", "new user", "trusted networks", "trusted proxies", "webhook", "plain HTTP", "uptime monitor", "secrets.yaml", "password in YAML", "pass-through", "OAuth", "app", "add-on", "protection mode", "Docker API", "AppArmor", "port", "custom integration", "override", "websocket command", "middleware", "sign-in provider", "removed", "Marketplace", "HACS", "alert"], "sign-in-places": ["location", "country", "network owner", "DB-IP", "new place", "data center", "VPN", "Tailscale", "proxy", "tunnel", "forwarded headers", "reverse proxy", "X-Forwarded-For", "forget place"], "repairs": ["revoke key", "remove sign-in", "delete token", "make local only", "turn protection on", "repair", "remove trusted networks", "move to secrets", "remove address", "Pro"] } }
---
With the [Security Checkup](guide:window.settingsHealth#security) on, each scan also checks who can sign in to Home Assistant, from where, and how it can be reached. The agent can explain a security finding, but the [review](guide:topic.healthReview#verdicts) never gives one a verdict.

## What it checks {#checks}

- {{label:health.sectionSignin}}: failed sign-ins and their addresses, settings that never ban an address for repeated failures, administrators without multi-factor authentication, more than three administrators, and sign-ins from new public addresses.
- {{label:health.sectionAccess}}: long-lived access tokens unused for 90 days or used from outside your home network. New users, new administrators, integrations added in the last 30 days, and frequent restarts show up here too.
- {{label:health.sectionExposure}}: sign-in through trusted networks, a trusted proxy range wider than needed, and webhook triggers open to the internet. It also reports plain HTTP on the outside address and no sign of an outside uptime monitor.
- Voice assistants, reported under {{label:health.sectionExposure}}: locks, alarm panels, doors, garage doors, gates, cameras, and sirens that an assistant can reach.
- {{label:health.sectionSecrets}}: web addresses that contain a user name and password, and passwords, keys, and tokens written into YAML files, including commented-out lines.
- {{label:health.sectionPhoenix}}: Phoenix's own keys and OAuth sign-ins unused for 90 days, and pass-through keys with no expiry date. It also reports guardrails on an entity, device, or area that no longer exists.
- {{label:health.sectionApps}}: apps with protection mode or AppArmor off, and apps that can manage the Supervisor and other apps. The scan also reports app ports that are open on your home network and don't use Home Assistant's sign-in.
- {{label:health.sectionCoreChanges}}: custom integrations that replace a built-in integration or answer Home Assistant's own WebSocket commands. It also reports those that add a way to sign in, replace sign-in code, or see every request to Home Assistant's web server.
- {{label:health.sectionNotices}}: integrations, dashboard cards, and themes that the Marketplace removed from its store, and Home Assistant's alerts about integrations you use.

{{label:health.sectionCoreChanges}} also reports what custom integrations add:

- Web addresses and webhooks that work without Home Assistant's sign-in.
- Code that runs in place of the source files you can read, such as a compiled file with no source.
- Packages installed from a git repository or a web address instead of the Python package index.

Phoenix also reports its own web addresses, in one Low finding. It says what guards each address: a Phoenix access key, your approval of an OAuth sign-in, or nothing when the address only shows how to connect. An address that Phoenix doesn't recognize as its own gets the same finding as any other integration's address.

{{label:health.sectionSignin}} also checks wall panels, tablets, and the MQTT integration's sign-in to the Mosquitto app. It reports any that sign in as an administrator, or as a user who can sign in from outside your home network.

A webhook finding shows the webhook ID, and a secrets finding shows each line as written. The agent doesn't see the webhook ID or the lines, only the line numbers and key names. The review gets no security findings.

{{label:health.sectionExposure}} also checks the `www` folder, because anyone can download its files without signing in. It reports risky files there, such as configuration files, databases, backups, and keys.

Phoenix also reports `www` files that nothing in Home Assistant uses, such as old pictures, in one finding per folder.

If an integration, entity, or automation uses a `www` file but no dashboard shows it, anyone can still download it. An example is a snapshot that an automation saves. You get one {{label:health.severityLow}} finding per folder.

If the whole machine restarted, such as after a power outage, the entry for that restart under {{label:health.sectionAccess}} shows {{label:health.runHostRestarted}}.

Home Assistant 2026.12 and later record each use of a long-lived access token. On earlier versions, Phoenix can't tell whether a token is unused or used from outside your home network. It counts these tokens as {{label:health.coverageNotCheckedLabel}}.

{{label:health.sectionCoreChanges}} also reports dashboard resources, extra frontend modules set in `configuration.yaml`, and custom panels that load code from another site. That code can do anything the person viewing the page can do.

If the address doesn't name a fixed version, or uses plain HTTP, the code can change without anyone at home touching it. That finding ranks {{label:health.severityMedium}}, and one whose address names a fixed version over HTTPS ranks {{label:health.severityLow}}. The finding shows the address without any user name, password, or query string.

A voice assistant finding names each assistant that reaches the entity: Assist, Alexa or Google Assistant through Home Assistant Cloud, or a HomeKit bridge. Alexa and Google Assistant count only while your Home Assistant Cloud subscription is active and that assistant is turned on.

If you want an assistant to reach the entity, select **{{label:health.ignore}}**. If you ignore it **{{label:health.ignoreUntilChanged}}**, the finding comes back when a different assistant can reach it.

Phoenix looks for an uptime monitor only among your integrations and configuration files. If you use a monitoring service that appears in neither, select **{{label:health.ignore}}** on the finding about an uptime monitor.

## Apps and custom integrations {#apps}

With protection mode off, an app can use whichever of these it asks for: full hardware access, the Docker API, and the host's processes. If it asks for any of them, the finding ranks {{label:health.severityHigh}}. If the app asks for none of them, the finding ranks {{label:health.severityLow}}, because an update can add them later.

Installations without the Supervisor have no apps, so the scan skips {{label:health.sectionApps}}.

If a custom integration replaces a built-in one, the finding links to the built-in integration's page. It also says whether the two share a code owner, which tells you whether it's the same project.

While the replacement is installed, Home Assistant's fixes for the built-in integration no longer reach you. To keep the replacement, select **{{label:health.scopeExcluded}}** for it in [{{label:health.scopeTitle}}](guide:window.healthScope). Every scan then skips the integration and everything in it.

A store removes a repository when its author stops maintaining it or when the repository breaks the store's rules. The finding gives the store's reason and ranks {{label:health.severityMedium}}, because your copy stays installed but gets no more fixes.

If the Marketplace marks a repository as critical, the Marketplace uninstalls it. The finding for that repository ranks {{label:health.severityHigh}}, so check whether anything used it.

While the Security Checkup is on, store removals and alerts show under {{label:health.sectionNotices}} instead of {{label:health.sectionRepairs}}.

## Sign-in places {#sign-in-places}

The first scan learns where each user signs in from without reporting it, and keeps those public addresses as that user's usual sign-in places. After that, Phoenix reports a sign-in from any other public address as a new place once, and it becomes a usual place too.

If you don't recognize a new place, select **{{label:health.placesForgetPlace}}**. The next scan that finds a session using that address reports it again.

With [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) on, each public address shows its country and network owner. Phoenix never looks up addresses inside your home network or a Tailscale network. IP geolocation by [DB-IP](https://db-ip.com).

A new sign-in place, or a token used from outside your home network, ranks {{label:health.severityHigh}} in either of these cases:

- It's in a country other than your home's, and none of the usual sign-in places is in that country.
- It's on a data center, cloud, or VPN network that none of the usual sign-in places uses.

Both cases need [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) on, because they use DB-IP location data.

If sign-ins reach Home Assistant through a proxy app, such as a tunnel, Home Assistant might see only the proxy's address. In that case, Phoenix can't tell where anyone signs in from.

To fix that, go to **Settings** > **System** > **Network** > **HTTP server**. Under **Reverse proxy**, turn on **Trust X-Forwarded-For** and add the proxy's address to **Trusted proxies**. On older Home Assistant releases, set `use_x_forwarded_for` and `trusted_proxies` under `http:` in your YAML configuration.

## Repairs {#repairs}

Some security findings have a repair, which waits for your approval:

- **{{label:health.revokeKey}}** for an unused Phoenix access key
- **{{label:health.removeSignIn}}** for an unused OAuth sign-in
- **{{label:health.deleteToken}}** for an unused long-lived access token
- **{{label:health.makeLocalOnly}}** for a webhook trigger open to the internet
- **{{label:health.protectApp}}** for an app with protection mode off

If the app is running, **{{label:health.protectApp}}** restarts it, because the Supervisor applies protection mode when an app starts.

[Phoenix MCP Pro](guide:topic.pro) adds three repairs that change your YAML configuration:

- **{{label:health.removeTrustedNetworks}}** for sign-in through trusted networks
- **{{label:health.moveToSecrets}}** for a password or key written into a YAML file
- **{{label:health.removeAddress}}** for code loaded from another site in your YAML configuration

In Pro, **{{label:health.makeLocalOnly}}** also works for an automation in a file that `configuration.yaml` includes.

**{{label:health.removeTrustedNetworks}}** and **{{label:health.removeAddress}}** take effect after Home Assistant restarts. After you remove trusted networks, devices on those networks sign in with a password. **{{label:health.moveToSecrets}}** can't be restored from {{label:shell.tabChanges}}, because Phoenix never keeps a copy of the values.

Before a repair runs, Phoenix checks again that its finding still applies and skips the repair if it no longer does.

Phoenix never offers a repair for a key that Assist, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, or the {{label:settings.aiDecisionsHeading}} entity uses.

A pass-through key with no expiry date has no repair, because you can't change a key's expiry date after you create it. Instead, create a new key with an expiry date and give it to the client that used the old one. Then revoke the old key.

A guardrail finding has no repair either. If the item has a new ID, set its guardrail again in [{{label:shell.tabGuardrails}}](guide:workspace.guardrails), then remove the old guardrail.
