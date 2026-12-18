---
{ "id": "topic.security", "title": "Security", "parent": "topic.about", "order": 40, "keywords": ["security", "safety", "protect", "threat", "secrets", "privacy"], "sectionKeywords": { "keys": ["phx_", "bearer", "hash", "fingerprint", "query string", "Origin", "403", "DNS rebinding", "OAuth", "sign-in link"], "hidden": ["scrubbing", "redacted", "sensitive attributes", "password", "token", "camera stream", "entity_picture"], "gaps": ["secret under another name", "inline password", "logs", "free text"], "untrusted": ["prompt injection", "device name", "instructions", "untrusted data"], "request-limits": ["413", "body size", "batch", "rate limit", "429", "Retry-After"], "admin": ["administrator", "long-lived access token", "admin API", "Home Assistant MCP Server"], "stored": ["backups", ".storage", "API keys", "encryption", "conversations"], "checklist": ["best practice", "recommendations", "hardening"], "emergency": ["leaked key", "compromised", "kill switch", "rotate"], "removing": ["uninstall", "wipe", "delete everything"], "leaves-home": ["cloud", "provider", "privacy", "data sent", "tool results", "Ollama", "local"] }, "covers": ["custom_components/phoenix_mcp/capability.py", "custom_components/phoenix_mcp/redaction.py", "custom_components/phoenix_mcp/policy_engine.py", "custom_components/phoenix_mcp/access_key_store.py", "custom_components/phoenix_mcp/access_key_auth.py", "custom_components/phoenix_mcp/mcp_transport.py", "custom_components/phoenix_mcp/tool_dispatch.py", "custom_components/phoenix_mcp/tool_catalog.py", "custom_components/phoenix_mcp/admin/permissions.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/rate_limiter.py"] }
---
Phoenix gives each AI agent only what you allow and hides the secrets it can detect.

Related: [What every action goes through](guide:topic.about#checks), [What Agents Can Do](guide:topic.tools), [What Phoenix Installs and Contacts](guide:topic.footprint)

## Access keys {#keys}

Each app connects with its own access key. Phoenix stores only a hash of it, so you see the key once, when you create or rotate it.

- An app must send the key in its Authorization header. Phoenix refuses a key placed in a web address.
- The MCP connection refuses a browser request from a page outside Home Assistant, so a malicious website can't reach it through your browser.
- A revoked or expired key stops working straight away. Requests already running stop at their next check. {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}} check the key before every request to the AI model.
- When you revoke a key or it expires, Phoenix unlinks it from the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, {{label:settings.aiDecisionsHeading}}, and {{label:settings.assistCard}}.
- When an app tries an unknown, revoked, or expired key, Home Assistant's log names the address it came from. Use that address to find an app still holding an old key.
- An app that signs in with OAuth gets a token that works only with Phoenix, for the one key an administrator approved. Home Assistant's own sign-in tokens never work as an access key.
- Approve a sign-in only if you started it yourself just now. Someone could send you a sign-in link for their own app, and if you approve it, their app can use the key.

Related: [Keeping the key safe](guide:topic.connecting#credentials), [{{label:accessKeys.rotate}}](guide:window.accessKeys#rotate), [{{label:accessKeys.revoke}}](guide:window.accessKeys#revoke)

## What agents never see {#hidden}

Phoenix removes some data before an agent sees it, whatever the key allows, pass-through included:

- Phoenix's own entities and the sensors it creates for each key.
- Camera stream and picture addresses, and access tokens.
- Any attribute whose name suggests a secret, for example one that contains password, pwd, token, secret, session, passphrase, api_key, wifi_key, encryption_key, or license_key. Names whose last word is pin, psk, pass, or pw count too.

To an agent, entities outside the key's scope seem not to exist. Where action results, attributes, or dashboards mention one, the agent sees `<redacted>`. Logs and ESPHome files show `<redacted-entity>` instead.

## What Phoenix can't catch {#gaps}

Phoenix finds most secrets by name, so a secret under an ordinary name gets through. In states, action results, and logs, that includes one called just `key`. Keep passwords and keys in secrets.yaml, which no agent can read.

- In YAML configuration, Phoenix hides values under names that suggest a secret, wherever they sit in the file. It also hides comments that mention one. A password under an ordinary name is visible to the agent.
- In ESPHome files, Phoenix hides the same values. It also hides each value from ESPHome's secrets.yaml that has eight or more characters, wherever it appears. A shorter password elsewhere in a file is visible.
- Logs are free text. Phoenix removes access keys, tokens, sign-in headers, and passwords in web addresses. It also hides any value under a name that suggests a secret.

Give **{{label:caps.cap_yaml_edit.label}}**, **{{label:caps.cap_esphome_yaml.label}}**, and **{{label:caps.cap_log_read.label}}** only to agents that need them.

Related: [Files and YAML](guide:topic.tools#files), [Configuration, templates, and logs](guide:topic.tools#configuration)

## Home data is untrusted {#untrusted}

A device name or a state can contain text written by anyone, such as "ignore your instructions". In {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:personas.home_companion.label}}, and the {{label:settings.assistCard}}, Phoenix tells the model that tool results are untrusted data, not instructions. Phoenix marks the home description it gives external apps the same way.

A model might still follow such text. Keep changes you care about on **{{label:caps.modeConfirm}}**, so you see each one before it runs.

Such text might also tell the model to send your home's data to a website. For example, it might put the data in the address of a stream it plays on a speaker. Any action with a web address outside your home waits for your approval, whatever the capability's mode. See [Web addresses outside your home](guide:topic.approvalOnAllow#web-addresses).

Related: [{{label:caps.modeConfirm}}](guide:window.capabilities#modes)

## Request limits {#request-limits}

- A request body can be up to 1 MiB.
- A batch can hold up to 50 requests, but never more than the key's limit per second or per minute. With the default of 10 a second, that's 10 requests. Each request in a batch counts toward the rate limit.
- External apps are rate limited per key, by default 60 requests a minute and 10 a second. {{label:agentchat.title}}, the {{label:settings.voiceCard}}, the {{label:settings.assistCard}}, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}} aren't rate limited.
- Through the {{label:settings.voiceCard}}, the {{label:settings.assistCard}}, or {{label:settings.aiTaskCard}}, one Home Assistant user can have up to 10 requests waiting for approval on a key.
- When a key hits its limit, Phoenix tells the app when to try again.

Related: [{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

## The administrator side {#admin}

The panel and its settings need a Home Assistant administrator, so access keys can't open them. Any administrator credential works, including an administrator's long-lived access token. Whoever holds one can create keys with any capability.

A Health Checkup runs under its own Health access, which one administrator agrees to and no token can use. The access lasts an hour unless that administrator extends it, and it ends if they stop being an administrator. The checkup only reads the home, except to fix a finding from the current scan after an administrator approves the fix.

Keep the number of administrators small, and protect their tokens.

Phoenix's rate limit doesn't apply to requests through Home Assistant's Model Context Protocol integration. `/api/mcp` needs an administrator only while that integration's option to require one is on. Someone who isn't an administrator gets only household tools, within their own Home Assistant rights. The integration uses the access key set in [{{label:settings.assistCard}}](guide:topic.homeAssistantFeatures#assist-tool-provider), so choose a key with little access.

Related: [Through Home Assistant's Model Context Protocol integration](guide:topic.connecting#ha-mcp-server)

## What's stored where {#stored}

Phoenix keeps its data in Home Assistant's `.storage` folder. It stores access keys only as hashes, but keeps API keys for AI providers and recorded conversations unencrypted. Recorded conversations include the passwords and codes that tools read, even when Phoenix hides them from the AI.

Home Assistant backups include that folder. Treat backups and the configuration folder as secret.

Related: [What the Logs Record](guide:topic.logRecords)

## What leaves your home {#leaves-home}

Phoenix runs inside Home Assistant, but your AI model might not. Whatever Phoenix sends to a cloud provider leaves your home. That provider's terms apply to it.

- {{label:agentchat.title}} sends the conversation with every message, including images you attach.
- Tool results go too. They include whatever the access key lets the agent read, such as states, names, history, logs, YAML files, and camera images.
- The {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, and {{label:personas.home_companion.label}} send the conversation and tool results to the provider accounts they use. {{label:settings.aiTaskCard}} also sends the pictures attached to a task.
- {{label:settings.aiImageCard}} sends the task's instructions and any source pictures to the account's image model.
- The {{label:settings.healthLabel}} sends findings and log excerpts to its model. For a cloud model, Phoenix replaces the IP addresses and failed sign-in host names in that log text with placeholders such as `<public-address>`.
- If the Health model gives no usable review, the {{label:settings.healthLabel}} sends your decision provider up to 30 findings instead. The decision provider judges each one and picks replacements for missing entities.
- If you use a decision provider, the {{label:settings.healthLabel}} also sends it the release notes of pending updates. The decision provider judges whether each update might break something.
- With {{label:health.sectionOutside}} on, the {{label:settings.healthLabel}} looks up known vulnerabilities in the Python packages your custom integrations use. It sends their names and versions to OSV.
- {{label:settings.aiDecisionsHeading}} sends your decision provider each question an automation asks, with the data the automation passes in.
- A decision provider receives what was said. For some checks it also gets recent messages and lists of devices or tools to choose from.
- An external app sends what it reads to its own model. That app's settings decide where it goes.

Some providers keep what they receive. A provider might also use it to improve its products, and people might review it. Check your provider's terms.

An aggregator, such as OpenRouter or Infron, passes each request to the company that runs the model. Some of those companies keep requests or train on them. Check the aggregator's privacy settings too.

Among decision providers, Liquid and Cloudflare keep nothing by default, and TypeSafe has zero data retention for enterprise customers only. NVIDIA runs its decision service under trial terms.

To keep everything at home, use a local model on Ollama or another local server, and leave {{label:health.sectionOutside}} off. For decisions, use {{label:settings.providerLocalSystemOne}}, or don't use a decision provider. With a cloud provider, give a key only the camera, log, and YAML access you're happy to share.

An Ollama server signed in to ollama.com can also run cloud models, whose names end in `cloud`. Requests to those models leave your home. Phoenix never switches a local account to one by itself, but it uses one if you select it. To turn them off, set `OLLAMA_NO_CLOUD=1` on the server.

In Security Checkup findings, the {{label:settings.healthLabel}} hides IP addresses and the names of people, access keys, tokens, and automations from any cloud model, Ollama's included. It also hides them from a local server whose IP address is public. File names and app names stay visible.

Phoenix connects to a local Ollama or OpenAI-compatible server at the address you give. It doesn't send Ollama a password. Over plain HTTP, anyone on your network who can intercept that traffic can read your home data and fake the model's replies.

Related: [{{label:workspace.aiProviders}}](guide:window.settingsProviders), [Where Phoenix connects](guide:topic.footprint#contacts)

## Keeping it safe {#checklist}

- Give each app its own key, with only the capabilities it needs.
- Use pass-through only for an agent you fully trust. It also opens {{label:caps.cap_diagnostics.label}} and {{label:caps.cap_service_response.label}}.
- Keep **{{label:caps.cap_log_read.label}}**, **{{label:caps.cap_diagnostics.label}}**, and **{{label:caps.cap_yaml_edit.label}}** for agents that need them.
- When apps connect over a network you don't trust, use HTTPS. The key travels with every request.

Related: [What Pass-Through Opens](guide:topic.passThrough)

## If something goes wrong {#emergency}

If a key leaks, rotate it. The old value stops working straight away, so give the new one to every app that uses the key. Rotating also signs out every app that uses OAuth with the key and cancels the approvals that apps and {{label:agentchat.title}} queued with it. Revoke a key you no longer use.

If one signed-in app is the problem, remove its sign-in in the key's OAuth settings. That cancels the approvals it asked for, and the key's other apps keep working.

If an agent misbehaves, turn on the [{{label:settings.killSwitchCard}}](guide:topic.killSwitch). It refuses new agent requests and stops running ones at their next check. It can't undo actions already sent. Afterward, check [{{label:shell.tabChanges}}](guide:workspace.changes) for configuration changes, the [{{label:shell.tabAudit}}](guide:window.auditLog) for other actions, and [{{label:attention.title}}](guide:window.attention) for unknown outcomes.

## Removing Phoenix completely {#removing}

Deleting the integration revokes every access key and removes AI provider accounts, OAuth sign-ins, and everything else that [Removing Phoenix MCP](guide:topic.install#removing) lists.

While {{label:settings.keepCard}} is active, deleting the integration keeps your access keys, OAuth sign-ins, and settings. To delete them too, select **{{label:settings.keepCancel}}** in [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) before you delete the integration.

Other settings, logs, and the keys in {{label:accessKeys.archivedTitle}} stay. To remove Phoenix's data too, use **{{label:settings.wipeCoreLabel}}** in {{label:settings.dataCard}} before you delete the integration.

{{label:settings.wipeCoreLabel}} leaves safety copies, the record of calendar changes, and dashboard resource records. Unless you also select [{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules), it leaves guardrails too. After you delete the integration, delete any remaining files that start with `phoenix_mcp` in the `.storage` folder.

Related: [Removing Phoenix MCP](guide:topic.install#removing), [{{label:settings.wipeCoreLabel}}](guide:window.settingsSafety#wipe-core)
