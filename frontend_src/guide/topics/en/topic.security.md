---
{ "id": "topic.security", "title": "Security", "parent": "topic.about", "order": 40, "keywords": ["security", "safety", "protect", "threat", "secrets", "privacy"], "sectionKeywords": { "keys": ["phx_", "bearer", "hash", "fingerprint", "query string", "Origin", "403", "DNS rebinding", "OAuth", "sign-in link"], "hidden": ["scrubbing", "redacted", "sensitive attributes", "password", "token", "camera stream", "entity_picture"], "gaps": ["secret under another name", "inline password", "logs", "free text"], "untrusted": ["prompt injection", "device name", "instructions", "untrusted data"], "request-limits": ["413", "body size", "batch", "rate limit", "429", "Retry-After"], "admin": ["administrator", "long-lived access token", "admin API", "Home Assistant MCP Server"], "stored": ["backups", ".storage", "API keys", "encryption", "conversations"], "checklist": ["best practice", "recommendations", "hardening"], "emergency": ["leaked key", "compromised", "kill switch", "rotate"], "removing": ["uninstall", "wipe", "delete everything"], "leaves-home": ["cloud", "provider", "privacy", "data sent", "tool results", "Ollama", "local"] }, "covers": ["custom_components/phoenix_mcp/capability.py", "custom_components/phoenix_mcp/redaction.py", "custom_components/phoenix_mcp/policy_engine.py", "custom_components/phoenix_mcp/access_key_store.py", "custom_components/phoenix_mcp/access_key_auth.py", "custom_components/phoenix_mcp/mcp_transport.py", "custom_components/phoenix_mcp/tool_dispatch.py", "custom_components/phoenix_mcp/tool_catalog.py", "custom_components/phoenix_mcp/admin/permissions.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/rate_limiter.py"] }
---
Phoenix gives each AI agent only what you allow and hides the secrets it can detect.

Related: [What every action goes through](guide:topic.about#checks), [What Agents Can Do](guide:topic.tools), [What Phoenix Installs and Contacts](guide:topic.footprint)

## Access keys {#keys}

Each app connects with its own access key. Phoenix stores only a hash of it, so you see the key once, when you create or rotate it.

- An app must send the key in its Authorization header. A key placed in a web address is refused.
- The MCP connection refuses a browser request from a page outside Home Assistant, so a malicious website can't reach it through your browser.
- A revoked or expired key stops working straight away. Requests already running stop at their next check. Agent Chat, the Voice Agent, and AI Task check before every request to the AI model.
- When an app tries an unknown, revoked, or expired key, Home Assistant's log names the address it came from. Use it to find an app still holding an old key.
- An app that signs in with OAuth gets a token that works only with Phoenix, for the one key an administrator approved. Home Assistant's own sign-in tokens never work as an access key.
- Approve a sign-in only when you started it yourself just now. Someone could send you a sign-in link for their own app. If you approve it, they get the key.

Related: [Keeping the key safe](guide:topic.connecting#credentials), [{{label:accessKeys.rotate}}](guide:window.accessKeys#rotate), [{{label:accessKeys.revoke}}](guide:window.accessKeys#revoke)

## What agents never see {#hidden}

Phoenix removes some data before an agent sees it, whatever the key allows, pass-through included:

- Phoenix's own entities and the sensors it creates for each key.
- Camera stream and picture addresses, and access tokens.
- Any attribute whose name suggests a secret. That means a name containing password, pwd, token, secret, session, passphrase, api_key, wifi_key, encryption_key, or license_key. It also means a name ending in pin, psk, or pass.

Entities outside the key's scope look as if they don't exist. In action results, attributes, logs, and dashboards they show as `<redacted>`. ESPHome files show `<redacted-entity>` instead.

## What Phoenix can't catch {#gaps}

Removing secrets works by name, so a secret under an ordinary name gets through, even one called just `key`. Keep passwords and keys in secrets.yaml, which no agent can read.

- In YAML configuration, Phoenix hides values under names that suggest a secret, wherever they sit in the file. It also hides comments that mention one. A password under an ordinary name is visible to the agent.
- ESPHome files hide the same values, and any value of 8 or more characters from ESPHome's secrets.yaml, wherever it appears. A shorter password elsewhere in a file is visible.
- Logs are free text. Phoenix removes access keys, tokens, sign-in headers, and passwords in web addresses. It also hides any value under a name that suggests a secret, as it does in YAML configuration.

Give these capabilities only to agents that need them.

Related: [Files and YAML](guide:topic.tools#files), [Configuration, templates, and logs](guide:topic.tools#configuration)

## Home data is untrusted {#untrusted}

A device name or a state can contain text written by anyone, such as "ignore your instructions". Phoenix tells the model in Agent Chat, the Voice Agent, AI Task, and Home Companion that tool results are untrusted data, not instructions. The home description it gives external apps carries the same label.

A model might still follow such text. Keep changes you care about on **{{label:caps.modeConfirm}}**, so you see each one before it runs.

Related: [{{label:caps.modeConfirm}}](guide:window.capabilities#modes)

## Request limits {#request-limits}

- A request body can be up to 1 MiB, and a batch up to 50 requests. Each request in a batch counts toward the rate limit.
- External apps are rate limited per key, by default 60 requests a minute and 10 a second. Agent Chat, the Voice Agent, Assist, and AI Task aren't.
- Through the Voice Agent, Assist, or AI Task, one Home Assistant user can have up to 10 requests waiting for approval on a key.
- A key over its limit is told when to try again.

Related: [{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

## The administrator side {#admin}

The panel and its settings need a Home Assistant administrator. Access keys can't open them. Any administrator credential works, including an administrator's long-lived access token. Such a credential can create keys with any capability.

A Health Checkup runs under its own Health access, which one administrator agrees to and no token can use. The access lasts an hour unless that administrator extends it, and it ends if they stop being an administrator. The checkup only reads the home, except to fix a finding from the current scan after an administrator approves the fix.

Keep the number of administrators small, and protect their tokens. Home Assistant's MCP Server reaches Phoenix without Phoenix's rate limit. Whether it needs an administrator depends on Home Assistant's version and that integration's options. Someone who isn't an administrator gets only household tools, within their own Home Assistant rights. Bind a narrow key to it.

Related: [Through Home Assistant's MCP Server](guide:topic.connecting#ha-mcp-server)

## What's stored where {#stored}

Phoenix keeps its data in Home Assistant's storage folder. Access keys are stored only as hashes. API keys for AI providers and recorded conversations are kept there as they are, not encrypted.

Home Assistant backups include that folder. Treat backups and the configuration folder as secret.

Related: [What the Logs Record](guide:topic.logRecords)

## What leaves your home {#leaves-home}

Phoenix runs inside Home Assistant, but your AI model might not. Whatever Phoenix sends to a cloud provider leaves your home. That provider's terms apply to it.

- Agent Chat sends the conversation with every message, including images you attach.
- Tool results go too: states, names, history, logs, YAML files, and camera images, whatever the access key lets the agent read.
- The Voice Agent, AI Task, and Home Companion send the same kinds of data to their accounts.
- The {{label:settings.healthLabel}} sends findings and log excerpts to its model. For a cloud model, Phoenix replaces the IP addresses and failed sign-in host names in that log text with placeholders such as `<public-address>`.
- If the Health model gives no usable review, the {{label:settings.healthLabel}} sends your decision provider up to 30 findings instead. The decision provider judges each one and picks replacements for missing entities.
- If you use a decision provider, the {{label:settings.healthLabel}} also sends it the release notes of pending updates. The decision provider judges whether each update might break something.
- With **{{label:health.sectionOutside}}** on, the {{label:settings.healthLabel}} looks up known vulnerabilities in the Python packages your custom integrations use. It sends their names and versions to OSV.
- Decisions sends the questions and data an automation passes in to your decision provider.
- A decision provider receives what was said. For some checks it also gets recent messages and lists of devices or tools to choose from.
- An external app sends what it reads to its own model. That app's settings decide where it goes.

Some providers keep what they receive. For a paid Gemini project created since October 26, 2026, Google stores requests for 55 days by default. On Gemini's free tier, Google can use what you send to improve its products, and people might review it.

To keep everything at home, use a local model on Ollama or another local server. For decisions, use Local / System One or no decision provider. With a cloud provider, give a key only the camera, log, and YAML access you're happy to share.

An Ollama server signed in to ollama.com can also run cloud models, whose names end in `cloud`. Their requests leave your home. Phoenix never switches a local account to one by itself, but uses one you pick. Set `OLLAMA_NO_CLOUD=1` on the server to turn them off.

Phoenix reaches a local Ollama server over plain HTTP, without a password, and a local OpenAI-compatible server at the address you give. Over plain HTTP, anyone on your network who can intercept that traffic can read the home data and write the model's replies.

Related: [{{label:workspace.aiProviders}}](guide:window.settingsProviders), [Where Phoenix connects](guide:topic.footprint#contacts)

## Keeping it safe {#checklist}

- Give each app its own key, with only the capabilities it needs.
- Use pass-through only for an agent you fully trust. It also opens {{label:caps.cap_diagnostics.label}} and {{label:caps.cap_service_response.label}}.
- Keep **{{label:caps.cap_log_read.label}}**, **{{label:caps.cap_diagnostics.label}}**, and **{{label:caps.cap_yaml_edit.label}}** for agents that need them.
- When a key used by the Voice Agent, AI Task, Decisions, or Assist expires, Phoenix unlinks it from them.
- When apps connect over a network you don't trust, use HTTPS. The key travels with every request.

Related: [What Pass-Through Opens](guide:topic.passThrough)

## If something goes wrong {#emergency}

If a key leaks, rotate it. The old value stops working straight away, so give the new one to every app that uses the key. Rotating also signs out every app that uses OAuth with the key and cancels the approvals that apps and Agent Chat queued with it. Revoke a key you no longer use.

If one signed-in app is the problem, remove its sign-in in the key's OAuth settings. That cancels the approvals it asked for, and the key's other apps keep working.

If an agent misbehaves, turn on the [{{label:settings.killSwitchCard}}](guide:topic.killSwitch). It refuses new agent work and stops running requests at their next check. It can't undo actions already sent, so check [{{label:attention.title}}](guide:window.attention) afterwards.

## Removing Phoenix completely {#removing}

Deleting the integration revokes the keys and erases every AI provider account. Assist, the Voice Agent, AI Task, and the decision provider lose their link to Phoenix. Any log level that an agent raised for a set time goes back straight away.

Deleting the integration also removes every OAuth sign-in and the location data the Security Checkup downloaded. The Health Checkup loses its settings, results, exclusions, ignored findings, and {{label:health.placesTitle}}.

Other settings, logs, and the keys in {{label:accessKeys.archivedTitle}} stay. To remove Phoenix's data too, use **{{label:settings.wipeCoreLabel}}** in {{label:settings.dataCard}} before you delete the integration.

That leaves safety copies, the calendar change journal, dashboard resource records, and, unless you choose [{{label:settings.wipeMesaLabel}}](guide:window.settingsSafety#wipe-mesa), MESA profiles. After you delete the integration, delete any remaining files that start with `phoenix_mcp` in the `.storage` folder.

Related: [Removing Phoenix MCP](guide:topic.install#removing), [{{label:settings.wipeCoreLabel}}](guide:window.settingsSafety#wipe-core)
