---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "edition", "Marketplace", "YAML", "files", "upgrade"], "sectionKeywords": { "adds": ["write files", "capability"], "switch": ["install", "custom repository", "uninstall"], "back": ["downgrade", "Marketplace edition"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro is the edition of Phoenix MCP you install from its own repository instead of the Marketplace. It adds tools the Marketplace doesn't allow, such as writing files and changing YAML configuration. Access keys, permissions, MESA, and approvals work the same way in both editions.

## What Pro adds {#adds}

Each Pro tool needs its own capability, and every Pro capability starts at {{label:caps.modeDeny}} on every key. No persona allows one, and pass-through doesn't either.

With [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write), an agent can create and replace text files for custom cards, themes, and templates. With [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write), it can change your YAML configuration.

## Switching to Pro {#switch}

Pro replaces the Marketplace edition, so you can't install both. Your access keys, settings, and history stay.

1. In the Marketplace, uninstall Phoenix MCP. Don't delete the integration in **Settings** > **Devices & services**.
2. In the Marketplace, add `https://github.com/leecaochang/Phoenix-MCP-Pro` as a custom repository with the type **Integration**.
3. Install Phoenix MCP Pro, then restart Home Assistant.

[{{label:settings.about}}](guide:window.settingsGeneral#about) shows which edition is running.

## Going back {#back}

Uninstall Phoenix MCP Pro in the Marketplace, install Phoenix MCP, and restart Home Assistant. The Marketplace edition removes any grants of Pro capabilities. If you switch to Pro again, they're {{label:caps.modeDeny}}.
