---
{ "id": "window.settingsSafety", "title": "{{label:workspace.safety}}", "parent": "workspace.settings", "order": 4, "sectionKeywords": { "kill-switch": ["emergency", "stop", "disable"], "mesa-mode": ["MESA", "advisory", "enforced", "enforcement"], "data-management": ["wipe", "delete", "reset", "erase"] }, "covers": ["frontend_src/components/KillSwitch.tsx", "frontend_src/components/WipeConfirmModal.tsx"] }
---
Stop Phoenix in an emergency, choose how strictly MESA protects your devices, and delete Phoenix's data.

## {{label:settings.killSwitchCard}} {#kill-switch}

**{{label:settings.killSwitchDisableLabel}}** immediately cuts off every way an AI can reach your home through Phoenix, with no confirmation. Turn it off to restore access. No restart is needed.

While it's on, a warning button on the toolbar leads back to this switch.

Related: [What the kill switch stops](guide:topic.killSwitch)

## {{label:settings.mesaModeLabel}} {#mesa-mode}

What MESA, Phoenix's device safety layer, does when an action breaks a profile's rules. Default: {{label:settings.mesaModeAdvisory}}.

- {{label:settings.mesaModeOff}}: MESA checks nothing. Each access key's permissions and capabilities still apply.
- {{label:settings.mesaModeAdvisory}}: most rules only warn. Privacy rules, read-only devices, and profiles set to enforce still block.
- {{label:settings.mesaModeEnforced}}: forbidden actions are blocked, and actions that need confirmation wait for your approval.

Devices with no MESA profile at any level follow a built-in baseline. Lights are allowed, locks and alarm panels are forbidden, and everything else needs approval. Imported deployment defaults replace that baseline. Add profiles before you rely on {{label:settings.mesaModeEnforced}}.

Related: [MESA](guide:workspace.mesa)

## {{label:settings.dataCard}} {#data-management}

Deletes Phoenix's data. Select what to delete, select **{{label:settings.wipeSubmit}}**, and enter `WIPE` to confirm. The page reloads afterward.

You can't undo a wipe. If the wipe includes **{{label:settings.wipeCoreLabel}}**, Phoenix refuses it while an approved request is still running.

### {{label:settings.wipeCoreLabel}} {#wipe-core}

Deletes every access key, pending approval, and entity hint, and resets all settings to their defaults. This also turns off the kill switch.

It also deletes the audit log, {{label:conversations.title}}, change history, routing statistics, and rate-limit counts. It removes the voice assistant Phoenix created, unless it's Home Assistant's only assistant. The wipe also deletes this browser's {{label:agentchat.title}} conversations, but not those in other browsers.

It signs out every app that uses OAuth, stops a running Health Checkup scan, and clears {{label:attention.title}}. The Health Checkup loses its settings, results, exclusions, ignored findings, and {{label:health.placesTitle}}. The wipe also resets the count toward the hourly limit on decision requests. Any log level an agent raised for a set time also returns to its earlier level straight away.

It keeps safety copies, the calendar change journal, dashboard resource records, and the location data the Security Checkup downloaded. To remove those, see [Removing Phoenix completely](guide:topic.security#removing).

### {{label:settings.wipeProvidersLabel}} {#wipe-providers}

Deletes every AI and decision provider account and its key. The {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, and command routing lose their accounts, and {{label:settings.aiDecisionsHeading}} turns off. Phoenix also removes the voice assistant it created, unless it's Home Assistant's only assistant.

### {{label:settings.wipeMesaLabel}} {#wipe-mesa}

Deletes every MESA profile, at every level, and the suggestions you dismissed. Off by default.
