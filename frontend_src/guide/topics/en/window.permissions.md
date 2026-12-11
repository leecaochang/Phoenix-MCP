---
{ "id": "window.permissions", "title": "{{label:accessKeys.permissionsTree}}", "parent": "workspace.accessKeys", "order": 4, "keywords": ["entities", "devices", "domains", "grant", "scope"], "sectionKeywords": { "states": ["read", "write", "deny", "N R W D"], "select-by": ["area", "label", "integration", "room"], "hints": ["entity hint", "note"], "clear-all": ["reset permissions"], "pass-through": ["scoped mode"], "guardrails": ["badge", "confirm", "read-only", "hide"] }, "covers": ["frontend_src/components/EntityTree.tsx", "frontend_src/components/PermissionSelector.tsx", "frontend_src/components/PassThroughNotice.tsx", "custom_components/phoenix_mcp/policy_engine.py", "frontend_src/utils/companion_reach.ts"] }
---
Decide which devices and entities the key can reach, and whether it can only read them or also control them. Unless you created it as a pass-through key, a new key reaches nothing until you grant something here.

## Setting access {#states}

Each row has four buttons:

- **{{label:perms.letterGrey}}**: no setting of its own. The row follows the level above it.
- **{{label:perms.letterYellow}}**: read only.
- **{{label:perms.letterGreen}}**: read and control.
- **{{label:perms.letterRed}}**: deny. It overrides every grant above and below it.

Each change saves straight away. Select the active button again to go back to {{label:perms.letterGrey}}. Drag across rows to set many at once.

With the keyboard, a row's four buttons are one Tab stop. Use the arrow keys to move between {{label:perms.letterGrey}}, {{label:perms.letterYellow}}, {{label:perms.letterGreen}}, and {{label:perms.letterRed}}. Press Enter or Space to set the one you're on. Moving alone changes nothing.

The word after each name shows the result: {{label:perms.stateWrite}}, {{label:perms.stateRead}}, {{label:perms.stateDeny}}, {{label:perms.stateNoAccess}}, or {{label:perms.stateNotFound}}.

A {{label:personas.home_companion.label}} key reaches only household devices, whatever you set. Binary sensors, weather, calendars, the sun, and temperature, humidity, light, power, energy, and battery sensors show {{label:perms.stateRead}}, even if you set {{label:perms.letterGreen}}. Other sensors and other kinds of device show {{label:perms.stateNoAccess}}. See [{{label:personas.home_companion.label}}](guide:window.persona#home-companion).

Related: [How a permission is decided](guide:topic.permissionResolution)

## The tree {#tree}

Domains are at the top, with their devices and entities below. Entities without a device are grouped under **{{label:perms.deviceless}}**. A device made of parts shows them nested beneath it.

A grant on a domain or device also covers entities added to it later. The {{label:perms.dynamicBadge}} badge marks such a grant. A "!" marks domains where {{label:perms.letterGreen}} reaches further than it looks, such as homeassistant, backup, automation, script, and scene.

A row marked {{label:perms.missingBadge}} holds a grant on an entity that Home Assistant no longer lists as enabled. {{label:perms.unmatchedDevicesTitle}}, at the end of the tree, lists grants on devices with no enabled entities, such as removed devices. Set them to {{label:perms.letterGrey}} to remove them.

The tree updates itself when entities, devices, areas, or labels change.

## Finding things {#search}

Enter text in the filter box to find a domain, device, or entity by name or ID. The match ignores case and accents, and also spaces, dots, underscores, and hyphens.

## {{label:selectBy.menu}} {#select-by}

Narrows the tree to one area, label, or integration. It changes only what you see and never grants anything. Select **{{label:selectBy.reset}}** to show everything again.

## Entity hints {#hints}

A hint tells agents something about one entity, such as which lamp it is. **{{label:perms.addHint}}** appears on entities set to {{label:perms.letterYellow}}, {{label:perms.letterGreen}}, or {{label:perms.letterRed}}. On an entity that has a hint, the button is **{{label:perms.editHint}}**, even at {{label:perms.letterGrey}}.

Choose whether the hint is for this key only or for all keys. Enter up to 200 characters, then select **{{label:common.save}}**. Saving empty text removes the hint. A key's own hint takes priority over one for all keys.

Hints are advice and never grant access. Agents and their model providers receive them, so never put secrets in a hint. Setting the entity back to {{label:perms.letterGrey}} keeps its hint, so agents that can still reach the entity receive it.

## Guardrails {#guardrails}

A small badge after a domain, device, or entity name shows the guardrail that applies to it, its own or an inherited one. Rows under {{label:rules.modeAllow}} show no badge. Guardrails apply to every key, whatever this tree allows.

Related: [{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:workspace.clearAllPermissions}} {#clear-all}

Removes every grant from this key after you confirm, so the key loses all entity access. It also deletes the key's own hints, but hints for all keys stay. You can't undo this.

## Pass-through keys {#pass-through}

A pass-through key doesn't use the tree. **{{label:accessKeys.switchToScoped}}** re-enables the tree for it, straight away.

Related: [What pass-through opens](guide:topic.passThrough)
