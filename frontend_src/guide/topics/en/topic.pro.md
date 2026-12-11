---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "edition", "Marketplace", "YAML", "files", "upgrade"], "sectionKeywords": { "adds": ["write files", "capability", "core configuration", "Health repair", "badge", "debug logs", "upgrade", "persona", "right away"], "switch": ["install", "Add from link", "GitHub link", "uninstall", "repair"], "back": ["downgrade", "Marketplace edition"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro is the edition of Phoenix MCP you add to the Marketplace from its GitHub link. It adds tools the Marketplace edition doesn't have, such as writing files and changing YAML configuration and ESPHome device files. Access keys, permissions, guardrails, and approvals work the same way in both editions.

## What Pro adds {#adds}

Each Pro tool needs a Pro capability, except `reinstall_integration`, which needs [{{label:caps.cap_restart.label}}](guide:window.capabilities#restart). Pass-through never allows a Pro tool. A key that uses [a persona with Pro capabilities](guide:window.persona#pro) gets them, each set to {{label:caps.modeConfirm}}. Every other Pro capability stays at {{label:caps.modeDeny}} until you change it in [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities).

Each of these Pro capabilities covers one kind of change:

- [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write): text files such as custom cards, themes, and templates
- [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write): your YAML configuration
- [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write): ESPHome device files, including renaming a device
- [{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config): the home location, time zone, country, currency, language, and unit system

In Pro, Health can repair findings that need a YAML edit, such as [excluding a noisy entity from the Recorder](guide:topic.healthChecks#database) or [removing trusted networks](guide:topic.healthSecurity#repairs). It can also fix automations, scripts, and scenes in files that `configuration.yaml` includes. Each repair waits for your approval.

Pro also keeps an [{{label:agentchat.title}}](guide:topic.agentChatStorage#keep-connected) reply running while its page is hidden. This and the Health repairs work without a setting or a capability.

For debug logs from every integration except Phoenix MCP, enable [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) and set {{label:caps.cap_debug_read.label}} to {{label:caps.modeAllow}} for each key that reads them.

A {{label:guide.proBadge}} badge in the Guide marks the sections that only Pro has.

## Switching to Pro {#switch}

Home Assistant can't have both editions installed. You can uninstall Phoenix MCP in the Marketplace only after you delete its integration.

Deleting the integration revokes your access keys and removes your AI provider accounts. It also clears the settings for the {{label:settings.healthLabel}}, {{label:settings.voiceCard}}, Assist, AI tasks, and decision provider. Guardrails, other settings, logs, and change history stay, and Pro uses them. [Removing Phoenix MCP](guide:topic.install#removing) lists everything that goes.

1. Go to **Settings** > **Devices & services**, open Phoenix MCP, and delete it.
2. In the Marketplace, uninstall Phoenix MCP.
3. In the Marketplace, open the **Add from link** tab. In the **GitHub link** field, enter `https://github.com/leecaochang/Phoenix-MCP-Pro` and select **Add**.
4. If Home Assistant asks you to connect GitHub, connect it and select **Add** again. If it asks for the **Type**, select **Integration**.
5. Install Phoenix MCP Pro, then restart Home Assistant.
6. Go to **Settings** > **Devices & services** and add Phoenix MCP.
7. Add your AI provider accounts again, and create a new access key for each app.

[{{label:settings.about}}](guide:window.settingsGeneral#about) shows which edition is running.

If you copy Pro's files over Phoenix MCP by hand, the Marketplace still lists Phoenix MCP, and its next update replaces Pro. Home Assistant shows a repair for this. To clear it, follow steps 1 to 7.

## Going back {#back}

Delete the integration, uninstall Phoenix MCP Pro in the Marketplace, and install Phoenix MCP. Then restart Home Assistant, add the integration, and set up your accounts and keys again.

Keys in the Marketplace edition can't have Pro capabilities.
