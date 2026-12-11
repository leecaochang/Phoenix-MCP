---
{ "id": "window.accessKeys", "title": "{{label:shell.tabAccessKeys}}", "parent": "workspace.accessKeys", "order": 1, "keywords": ["access key", "token", "bearer", "secret"], "sectionKeywords": { "create-key": ["new key", "add key"], "key-expiry": ["expire", "expiration"], "rotate": ["new secret", "leaked", "lost key"], "revoke": ["disable", "remove key", "delete key"], "reconnect": ["tools changed"] }, "covers": ["frontend_src/views/AccessKeyList.tsx", "frontend_src/components/AccessKeyCreate.tsx", "frontend_src/components/AccessKeyStatus.tsx", "frontend_src/views/AccessKeyDetail.tsx"] }
---
This window lists your access keys. Select one to show its settings in the other windows. Until you do, you see only this list.

## The list {#key-list}

Each row shows the key's name, mode, status, and expiry, and when it was created, last changed, and last used. Revoked and expired keys move to [{{label:accessKeys.archivedTitle}}](guide:window.archivedAccessKeys).

To find a key, enter its name or status in the filter box above the list. Sort, move, resize, and hide columns. Phoenix saves the layout with the workspace arrangement, for your Home Assistant user.

The {{label:accessKeys.colMode}} column shows {{label:accessKeys.scoped}}, or {{label:accessKeys.passThrough}} for a key that skips the permissions tree.

The {{label:accessKeys.colConnection}} column shows {{label:accessKeys.connKey}} when apps send the key, and {{label:accessKeys.connOAuth}} when apps can also sign in with OAuth. For {{label:accessKeys.connOAuth}}, the column also shows how many apps are signed in.

Related: [What pass-through opens](guide:topic.passThrough)

## {{label:accessKeys.createAccessKey}} {#create-key}

Opens a short form above the list. Select it again on the toolbar to close the form.

### {{label:accessKeys.nameLabel}} {#key-name}

3 to 32 letters, digits, underscores, or hyphens. Each name must be unique, ignoring case, and a hyphen counts the same as an underscore. The name appears in the audit log and in approvals, so say which agent uses the key.

### {{label:accessKeys.expiryLabel}} {#key-expiry}

{{label:accessKeys.expiryNone}} (default), or a number of minutes, hours, days, or weeks. When the key expires, Phoenix archives it. You can't change the expiry after the key is created.

### Rate limits {#key-rate-limits}

Limits how fast an external app can send requests with this key. {{label:agentchat.title}}, the {{label:settings.voiceCard}}, Assist, and {{label:settings.aiTaskCard}} aren't limited.

Keep the defaults of 60 for **{{label:accessKeys.rateRequestsShort}}** and 10 for **{{label:accessKeys.rateBurstShort}}**, or enter your own. Set **{{label:accessKeys.rateBurstShort}}** to 0 to disable the burst limit, or **{{label:accessKeys.rateRequestsShort}}** to 0 to disable both. You can change both later.

Related: [{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### {{label:accessKeys.passThroughMode}} {#key-pass-through}

Gives the key access to every entity except Phoenix's own and those that [guardrails](guide:workspace.guardrails) restrict, whatever the permissions tree says. Use it only for an agent you fully trust. Off by default. Before you create the key, turn on **{{label:accessKeys.createPtUnderstand}}**.

Related: [What pass-through opens](guide:topic.passThrough)

### {{label:oauth.switchLabel}} {#key-oauth}

Enable it for an app that can't send an access key, such as ChatGPT or Claude. The app signs in instead and uses this key. Off by default. To enable it later, use [{{label:workspace.keySettings}}](guide:window.keySettings#oauth-sign-in).

### After you create the key {#key-created}

Phoenix asks how you'll use the new key:

- **{{label:accessKeys.postCreateConnectTitle}}**: setup steps for your app, with the key filled in.
- **{{label:accessKeys.postCreateChatTitle}}**: opens {{label:shell.tabSettings}} so you can use the key with {{label:agentchat.title}}, the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, or Assist. The key's value isn't shown.
- **{{label:accessKeys.postCreateShowTitle}}**: the key's value, to copy.

Copy the key before you close this dialog. Phoenix stores only a hash of it and can't show it again. If you lose it, rotate the key.

## {{label:workspace.keyActions}} {#key-actions}

Opens from the toolbar and acts on the selected key. Every action except {{label:workspace.rename}} asks you to confirm, above the list.

### {{label:workspace.rename}} {#rename}

Turns the key's name into a text box, as double-clicking the name does. Press Enter to save or Esc to cancel. The usual name rules apply.

### {{label:accessKeys.rotate}} {#rotate}

Gives the key a new secret value and shows it. The key keeps its permissions and history. The old value stops working straight away, so update every app that uses it. **{{label:accessKeys.helpConnect}}** in the same dialog shows each app's setup with the new value.

After a rotation, every app that uses OAuth with the key must sign in again. Rotating also cancels the approvals that apps and {{label:agentchat.title}} queued with the key, because whoever held the old value might have asked for them. Approvals from the {{label:settings.voiceCard}}, Assist, and {{label:settings.aiTaskCard}} stay.

### {{label:accessKeys.enablePtLabel}} {#enable-pass-through}

Makes the key skip the permissions tree. Phoenix keeps the tree. To use it again, select **{{label:accessKeys.switchToScoped}}** in the {{label:accessKeys.permissionsTree}} window. {{label:personas.home_companion.label}} keys can't use pass-through.

Related: [What pass-through opens](guide:topic.passThrough)

### {{label:accessKeys.revoke}} {#revoke}

Ends the key for good. Use it for a key you no longer need, because you can't undo it. If a key leaked, rotate it instead. Phoenix refuses the key's requests, cancels its waiting approvals, and moves it to {{label:accessKeys.archivedTitle}}. It also removes the key from the {{label:settings.voiceCard}}, {{label:settings.aiTaskCard}}, {{label:settings.aiImageCard}}, {{label:settings.aiDecisionsHeading}}, and {{label:settings.assistCard}}.

## Reconnecting an agent {#reconnect}

When you change which tools a key can use, a banner above the list asks you to reconnect its agent. Some apps only read their list of tools when they connect. The banner appears only for keys that have been used.

Dismissing the banner only hides it. Reconnect the agent to give it the new tool list.

Giving a key its first {{label:perms.levelWrite}} in the permissions tree, or removing its last one, also changes its tools and shows the banner.
