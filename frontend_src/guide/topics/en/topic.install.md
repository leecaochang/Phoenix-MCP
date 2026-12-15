---
{ "id": "topic.install", "title": "Installing Phoenix MCP", "parent": "topic.about", "order": 10, "keywords": ["install", "setup", "HACS", "Marketplace", "requirements"], "sectionKeywords": { "requirements": ["version", "minimum"], "marketplace": ["browse", "search", "default store", "HACS"], "manual": ["custom_components", "copy"], "setup": ["add integration", "devices and services"], "panel": ["sidebar", "administrator"], "language": ["translation", "16 languages"], "removing": ["uninstall", "delete", "remove integration"] }, "covers": ["custom_components/phoenix_mcp/config_flow.py", "custom_components/phoenix_mcp/panel.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/__init__.py", "custom_components/phoenix_mcp/removal.py", "frontend_src/i18n/index.ts"] }
---
Phoenix MCP is a Home Assistant integration. Install it, add it once, and its panel appears in the sidebar.

## Requirements {#requirements}

Phoenix requires Home Assistant 2026.11.0 or newer. You don't need to install anything else.

## Installing from the Marketplace {#marketplace}

Go to **Settings** > **Marketplace**, select **Browse**, and search for `Phoenix MCP`. Select **Phoenix MCP**, then select **Install**. The Marketplace tells you if Home Assistant needs a restart.

## Installing by hand {#manual}

Copy the `phoenix_mcp` folder into your Home Assistant's `custom_components` folder, then restart Home Assistant. On an older Home Assistant, Phoenix doesn't start, and the Home Assistant log says which version it needs.

## Adding the integration {#setup}

In Home Assistant, go to **Settings** > **Devices & services** > **Add integration** and select **Phoenix MCP**. There's nothing to fill in. You can add it only once.

## The panel {#panel}

**Phoenix MCP** appears in the sidebar for administrators only. Set up everything else from there, starting with an access key.

Each access key also gets a device in Home Assistant, with sensors for its status, requests, refusals, rate limit hits, last use, and expiry. Agents can't see these sensors.

## Language {#language}

The panel supports 16 languages and follows your Home Assistant profile by default. To use another language in this browser, choose it in [{{label:settings.languageLabel}}](guide:window.settingsGeneral#language). If a page is translated, the Guide shows it in your language. Otherwise, it shows the page in English.

## Removing Phoenix MCP {#removing}

Deleting the integration revokes every access key, cancels requests waiting for approval, and erases every AI provider account and its API key. It also unlinks Phoenix from Assist, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and the decision provider. Any log level an agent raised for a set time returns to its earlier level straight away.

Deleting the integration also removes every OAuth sign-in and the location data the Security Checkup downloaded. The {{label:settings.healthLabel}} loses its settings, results, exclusions, ignored findings, and {{label:health.placesTitle}}.

Everything else stays in Home Assistant's storage, including the audit log, the {{label:conversations.title}}, guardrails, change history, safety copies, and your other settings, such as the kill switch. If you add Phoenix again, it picks them up, and the revoked keys appear in {{label:accessKeys.archivedTitle}}.

To keep your keys, accounts, and settings while you [change editions](guide:topic.pro#change-editions), select **{{label:settings.keepSubmit}}** first.

To remove Phoenix's data too, use **{{label:settings.wipeCoreLabel}}** in [{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core) before deleting the integration. [A few things stay](guide:topic.security#removing), including safety copies.
