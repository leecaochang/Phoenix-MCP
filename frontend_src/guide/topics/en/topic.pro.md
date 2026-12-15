---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "edition", "Marketplace", "YAML", "files", "upgrade"], "sectionKeywords": { "adds": ["write files", "capability", "core configuration", "Health repair", "badge", "debug logs", "upgrade", "persona", "right away"], "change-editions": ["change edition", "switch", "keep settings"], "keep-settings": ["keep", "KEEP", "keys", "accounts"], "switch": ["install", "Add from link", "GitHub link", "uninstall", "repair"], "back": ["downgrade", "Marketplace edition"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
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

## Changing Phoenix Editions {#change-editions}

Home Assistant can't have both editions installed. You can uninstall one in the Marketplace only after you delete the Phoenix MCP integration. Deleting it normally [removes your access keys, AI provider accounts, and many settings](guide:topic.install#removing).

To keep them, select **{{label:settings.keepSubmit}}** in [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) before you start. You then have a day to delete the integration and add Phoenix again.

### What {{label:settings.keepCard}} keeps {#keep-settings}

- Access keys and OAuth sign-ins, so your apps stay connected.
- Settings for the {{label:settings.healthLabel}}, {{label:settings.voiceCard}}, Assist, AI tasks, and decision provider.
- AI provider accounts and their API keys, unless you disable **{{label:settings.keepProvidersLabel}}** first. Without an account, the voice assistant and AI tasks stop until you add one.

The voice assistant, the AI task entities, and each key's sensors come back with the same names and entity IDs. While Phoenix is gone, the voice assistant stays in Home Assistant's list but doesn't answer.

When you delete the integration, Phoenix cancels requests that are waiting for approval and ends Health access.

What Phoenix keeps stays on Home Assistant's disk and in its backups until you add Phoenix again. That includes API keys in plain text. If you add Phoenix again after the day ends, it first deletes what it kept.

If you don't plan to add Phoenix again, don't use **{{label:settings.keepSubmit}}**, because what it keeps stays on the disk.

### From the Marketplace edition to Pro {#switch}

1. In Phoenix, go to {{label:shell.tabSettings}} > {{label:workspace.safety}}, open {{label:settings.keepCard}}, and select **{{label:settings.keepSubmit}}**. Enter `KEEP` to confirm.
2. Go to **Settings** > **Devices & services**, open Phoenix MCP, and delete it. If Home Assistant asks whether to uninstall it too, select **Uninstall** and skip step 3.
3. In the Marketplace, uninstall Phoenix MCP.
4. In the Marketplace, open the **Add from link** tab. In the **GitHub link** field, enter `https://github.com/leecaochang/Phoenix-MCP-Pro` and select **Add**.
5. If Home Assistant asks you to connect GitHub, connect it and select **Add** again. If it asks for the **Type**, select **Integration**.
6. Install Phoenix MCP Pro, then restart Home Assistant.
7. Go to **Settings** > **Devices & services** and add Phoenix MCP.

When Home Assistant asks in step 2, the choice between **Uninstall** and **Keep** affects only Phoenix's program files. Neither choice changes what {{label:settings.keepCard}} keeps.

[{{label:settings.about}}](guide:window.settingsGeneral#about) shows which edition is running.

If you copy Pro's files over Phoenix MCP by hand, the Marketplace still lists Phoenix MCP, and its next update replaces Pro. Home Assistant shows a repair for this. To clear it, follow steps 1 to 7.

### From Pro to the Marketplace edition {#back}

1. Select **{{label:settings.keepSubmit}}** and confirm, as in step 1 of [From the Marketplace edition to Pro](guide:#switch).
2. Go to **Settings** > **Devices & services**, open Phoenix MCP, and delete it. If Home Assistant asks whether to uninstall it too, select **Uninstall**.
3. In the Marketplace, if Phoenix MCP Pro is still installed, uninstall it. Then install Phoenix MCP.
4. Restart Home Assistant.
5. Go to **Settings** > **Devices & services** and add Phoenix MCP.

Keys in the Marketplace edition can't have Pro capabilities. If you go back to Pro later, a key that uses a persona gets its Pro capabilities again. Set them again on every other key, and enable {{label:settings.debugCaptureAllLabel}} again if you used it.
