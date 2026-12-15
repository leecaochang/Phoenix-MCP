---
{ "id": "window.settingsSafety", "title": "{{label:workspace.safety}}", "parent": "workspace.settings", "order": 4, "sectionKeywords": { "kill-switch": ["emergency", "stop", "disable"], "data-management": ["wipe", "delete", "reset", "erase"], "keep-settings": ["keep", "change editions", "remove Phoenix"] }, "covers": ["frontend_src/components/KillSwitch.tsx", "frontend_src/components/WipeConfirmModal.tsx", "frontend_src/components/KeepSettings.tsx"] }
---
Stop Phoenix in an emergency, delete its data, or keep its settings while you change editions.

## {{label:settings.killSwitchCard}} {#kill-switch}

**{{label:settings.killSwitchDisableLabel}}** immediately cuts off every way an AI can reach your home through Phoenix, with no confirmation. Turn it off to restore access. No restart is needed.

While it's on, a warning button on the toolbar leads back to this switch.

Related: [What the kill switch stops](guide:topic.killSwitch)

## {{label:settings.dataCard}} {#data-management}

Deletes Phoenix's data. Select what to delete, select **{{label:settings.wipeSubmit}}**, and enter `WIPE` to confirm. The page reloads afterward.

You can't undo a wipe. If the wipe includes **{{label:settings.wipeCoreLabel}}**, Phoenix refuses it while an approved request is still running.

### {{label:settings.wipeCoreLabel}} {#wipe-core}

Deletes every access key, pending approval, and entity hint, and resets all settings to their defaults. This option is on by default. It also turns off the kill switch.

It also deletes the audit log, {{label:conversations.title}}, change history, routing statistics, and rate-limit counts. It removes the voice assistant Phoenix created, unless it's Home Assistant's only assistant. The wipe also deletes this browser's {{label:agentchat.title}} conversations, but not those in other browsers.

It signs out every app that uses OAuth, stops a running {{label:settings.healthLabel}} scan, and clears the interrupted agent actions in {{label:attention.title}}. Calendar changes with an unknown outcome stay listed there.

The {{label:settings.healthLabel}} loses its settings, results, exclusions, ignored findings, and {{label:health.placesTitle}}. The wipe also resets the count toward the hourly limit on decision requests. Any log level an agent raised for a set time also returns to its earlier level straight away.

It keeps safety copies, the calendar change journal, dashboard resource records, and the location data the Security Checkup downloaded. To remove those, see [Removing Phoenix completely](guide:topic.security#removing).

### {{label:settings.wipeProvidersLabel}} {#wipe-providers}

Deletes every AI and decision provider account and its key. The {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and command routing lose their accounts, and {{label:settings.aiDecisionsHeading}} is disabled. Phoenix also removes the voice assistant it created, unless it's Home Assistant's only assistant. This option is on by default.

### {{label:settings.wipeRulesLabel}} {#wipe-rules}

Deletes every guardrail, at every level. The starter guardrails for locks and alarm panels don't come back, so no guardrail applies afterward. It also replaces a guardrails file that Phoenix can't read. Off by default.

## {{label:settings.keepCard}} {#keep-settings}

Select **{{label:settings.keepSubmit}}** before you change editions, so you don't have to set Phoenix up again. When you remove Phoenix, it keeps your access keys, sign-ins, and settings.

Enter `KEEP` to confirm. It covers one removal within the next day. This window shows when that day ends. To go back to deleting your access keys, sign-ins, and settings, select **{{label:settings.keepCancel}}**.

{{label:settings.keepProvidersLabel}} keeps your AI provider accounts and their API keys too. On by default. You can't change it after you select **{{label:settings.keepSubmit}}**, so set it first.

Related: [Changing Phoenix Editions](guide:topic.pro#change-editions)
