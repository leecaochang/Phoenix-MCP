---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "edition", "Marketplace", "YAML", "files", "upgrade"], "sectionKeywords": { "after": ["upgrade", "persona", "right away"], "adds": ["write files", "capability", "core configuration", "Health repair", "badge", "debug logs"], "switch": ["install", "Add from link", "GitHub link", "uninstall", "repair"], "back": ["downgrade", "Marketplace edition"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro is the edition of Phoenix MCP you add to the Marketplace from its GitHub link. It adds tools the Marketplace edition doesn't allow, such as writing files and changing YAML configuration and ESPHome device files. Access keys, permissions, MESA, and approvals work the same way in both editions.

## What Pro adds {#adds}

Each Pro tool needs its own capability, which starts at {{label:caps.modeDeny}} unless the key's persona includes it. Pass-through never allows one.

Use [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write) for text files such as custom cards, themes, and templates. Use [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write) for your YAML configuration and [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write) for ESPHome device files, including renaming a device. [{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config) is for the home location, time zone, and units.

In Pro, Health can repair findings that need a YAML edit, such as [excluding a noisy entity from the Recorder](guide:topic.healthChecks#database) or [removing trusted networks](guide:topic.healthSecurity#repairs). Each repair waits for your approval.

Pro also keeps an [Agent Chat reply running](guide:window.agentChat#privacy) while its page is hidden. Pro can also [capture debug logs from every integration](guide:window.settingsLogs#debug-capture-all) for the access keys you allow to read them.

A {{label:guide.proBadge}} badge in the Guide marks the sections that only Pro has.

## After you switch {#after}

After Home Assistant restarts, these parts of Pro work straight away:

- Health can repair findings that need a YAML edit, including automations, scripts, and scenes in files that `configuration.yaml` includes.
- {{label:agentchat.title}} keeps a reply running while its page is hidden.
- Keys that use [a persona with Pro capabilities](guide:window.persona#pro) get them, each set to {{label:caps.modeConfirm}}.

Every other Pro capability stays at {{label:caps.modeDeny}} until you change it in [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities).

For debug logs from every integration, turn on [{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all) and give a key {{label:caps.cap_debug_read.label}}.

## Switching to Pro {#switch}

Pro replaces the Marketplace edition, so you can't install both. Your access keys, settings, and history stay.

1. In the Marketplace, uninstall Phoenix MCP. Don't delete the integration in **Settings** > **Devices & services**.
2. In the Marketplace, open the **Add from link** tab. In the **GitHub link** field, enter `https://github.com/leecaochang/Phoenix-MCP-Pro` and select **Add**. If Home Assistant asks for the **Type**, select **Integration**.
3. Install Phoenix MCP Pro, then restart Home Assistant.

[{{label:settings.about}}](guide:window.settingsGeneral#about) shows which edition is running.

If you install Pro without uninstalling Phoenix MCP first, Home Assistant shows a repair. The Marketplace still lists the Marketplace edition, and its next update replaces Pro. To fix the repair, do steps 1 to 3.

## Going back {#back}

Uninstall Phoenix MCP Pro in the Marketplace, install Phoenix MCP, and restart Home Assistant. When Home Assistant starts, Phoenix MCP removes every Pro capability from your keys. If you switch to Pro again, keys that still use [a persona with Pro capabilities](guide:window.persona#pro) get that persona's Pro capabilities set to {{label:caps.modeConfirm}}. Every other Pro capability is set to {{label:caps.modeDeny}}.
