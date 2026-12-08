---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "edition", "Marketplace", "YAML", "files", "upgrade"], "sectionKeywords": { "adds": ["write files", "capability", "core configuration", "Health repair", "badge", "debug logs", "upgrade", "persona", "right away"], "switch": ["install", "Add from link", "GitHub link", "uninstall", "repair"], "back": ["downgrade", "Marketplace edition"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro is the edition of Phoenix MCP you add to the Marketplace from its GitHub link. It adds tools the Marketplace edition doesn't have, such as writing files and changing YAML configuration and ESPHome device files. Access keys, permissions, guardrails, and approvals work the same way in both editions.

## What Pro adds {#adds}

Each Pro tool needs a Pro capability, except `reinstall_integration`, which needs [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart). Pass-through never allows a Pro tool. After you switch and Home Assistant restarts, keys that use [a persona with Pro capabilities](guide:window.persona#pro) get them, each set to {{label:caps.modeConfirm}}. Every other Pro capability stays at {{label:caps.modeDeny}} until you change it in [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities).

Each of these Pro capabilities covers one kind of change:

- [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write): text files such as custom cards, themes, and templates
- [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write): your YAML configuration
- [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write): ESPHome device files, including renaming a device
- [{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config): the home location, time zone, country, currency, language, and unit system

In Pro, Health can repair findings that need a YAML edit, such as [excluding a noisy entity from the Recorder](guide:topic.healthChecks#database) or [removing trusted networks](guide:topic.healthSecurity#repairs). It can also fix automations, scripts, and scenes in files that `configuration.yaml` includes. Each repair waits for your approval.

Pro also keeps an [{{label:agentchat.title}}](guide:topic.agentChatStorage#keep-connected) reply running while its page is hidden. This and the Health repairs work after the restart, with no setup.

For debug logs from every integration except Phoenix MCP, turn on [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) and set {{label:caps.cap_debug_read.label}} to {{label:caps.modeAllow}} for each key that reads them.

A {{label:guide.proBadge}} badge in the Guide marks the sections that only Pro has.

## Switching to Pro {#switch}

Pro replaces the Marketplace edition, so you can't install both. Your access keys, settings, and history stay.

1. In the Marketplace, uninstall Phoenix MCP. Don't delete the integration in **Settings** > **Devices & services**.
2. In the Marketplace, open the **Add from link** tab. In the **GitHub link** field, enter `https://github.com/leecaochang/Phoenix-MCP-Pro` and select **Add**. If Home Assistant asks for the **Type**, select **Integration**.
3. Install Phoenix MCP Pro, then restart Home Assistant.

[{{label:settings.about}}](guide:window.settingsGeneral#about) shows which edition is running.

If you install Pro without uninstalling Phoenix MCP first, Home Assistant shows a repair. The Marketplace still lists Phoenix MCP as installed, and its next update replaces Pro. To clear the repair, follow steps 1 to 3.

## Going back {#back}

Uninstall Phoenix MCP Pro in the Marketplace, install Phoenix MCP, and restart Home Assistant. When Home Assistant starts, Phoenix MCP removes every Pro capability from your keys. If you switch to Pro again, keys that still use [a persona with Pro capabilities](guide:window.persona#pro) get that persona's Pro capabilities set to {{label:caps.modeConfirm}}. Every other Pro capability is set to {{label:caps.modeDeny}}.
