---
{ "id": "window.keySettings", "title": "{{label:workspace.keySettings}}", "parent": "workspace.accessKeys", "order": 6, "sectionKeywords": { "guidance": ["notes", "instructions", "prompt"], "announce-all": ["tool list", "troubleshooting"], "inline-wait": ["approval", "timeout", "pending"], "assist-exposure": ["exposed", "pass-through"], "oauth-sign-in": ["OAuth", "ChatGPT", "Claude", "connector", "sign in", "phone app"], "oauth-allow-new": ["countdown", "window", "10 minutes", "stop"], "oauth-sign-ins": ["signed-in apps", "sign out", "remove app"], "rate-limiting": ["throttle", "requests per minute"] }, "covers": ["frontend_src/views/AccessKeyDetail.tsx", "frontend_src/components/AccessKeyNotes.tsx", "frontend_src/components/RateLimitConfig.tsx", "frontend_src/components/AccessKeyOAuth.tsx"] }
---
This window has three tabs of settings for the selected key. Use **{{label:accessKeys.cardGuidance}}** for notes to its agents and **{{label:accessKeys.tabOAuth}}** to let apps sign in with the key. **{{label:accessKeys.cardAgentBehavior}}** sets how its tools are offered, how long requests wait for approval, and its rate limits.

## {{label:accessKeys.cardGuidance}} {#guidance}

Adds your notes, such as room and device names or who uses the agent, to the instructions of every agent that uses this key. Enter up to 2,000 characters. Select **{{label:common.save}}** to keep your changes, or **{{label:accessKeys.notesDiscard}}** to drop them.

Guidance is advice. It never grants access, and an agent might ignore it. Agents and their model providers receive it, so never put passwords or other secrets here.

When you change it, connected agents get the new guidance with their next tool result. Phoenix hides entity IDs the key can't see, and removes text that looks like a secret.

## {{label:accessKeys.cardAgentBehavior}} {#agent-behavior}

### {{label:accessKeys.announceAllLabel}} {#announce-all}

Enable this only to troubleshoot why an agent can't find a tool. The agent then sees every Phoenix tool, which costs more tokens. It also causes failed calls, because Phoenix still refuses calls to tools this key can't use. Off by default.

### {{label:accessKeys.inlineWaitLabel}} {#inline-wait}

How long a request that needs approval waits for your decision before the app gets a "pending" answer: Off (default), or 30 to 180 seconds. With Off, the app hears straight away that the request is waiting in {{label:shell.tabApprovals}}.

This applies to external apps only, and not to {{label:personas.home_companion.label}} keys. {{label:shell.agentChat}} waits up to 15 minutes for your decision. The {{label:settings.voiceCard}}, Assist, and {{label:settings.aiTaskCard}} report that the change is waiting and carry on. If the key already has a request waiting, a new one from an external app doesn't wait.

### {{label:accessKeys.assistExposureLabel}} {#assist-exposure}

Limits a pass-through key to the entities exposed to Assist in Home Assistant. Off by default. It appears only for pass-through keys. Scoped keys use the {{label:accessKeys.permissionsTree}} instead.

## {{label:accessKeys.cardRateLimiting}} {#rate-limiting}

Rate limits apply to external apps only, so {{label:shell.agentChat}}, the {{label:settings.voiceCard}}, Assist, {{label:settings.aiTaskCard}}, and {{label:settings.aiImageCard}} are never limited. Each field saves when you leave it.

### {{label:accessKeys.rateRequestsLabel}} {#rate-requests}

The maximum requests the key can make in any minute. Set to 0 to disable rate limiting. New keys start at 60.

### {{label:accessKeys.rateBurstLabel}} {#rate-burst}

The maximum requests in any one second, starting at 10 for new keys. Set to 0 to remove the per-second limit.

This field is grayed out while {{label:accessKeys.rateRequestsShort}} is 0. The messages that confirm a new connection or close one count only toward the per-minute limit.

## {{label:accessKeys.tabOAuth}} {#oauth-sign-in}

Lets apps that take only a server address, such as ChatGPT, Claude, and their phone apps, use this key without you pasting it anywhere. Off by default. Agents that send the key keep working either way.

When you enable **{{label:oauth.switchLabel}}**, Phoenix shows the {{label:oauth.address}} field. Add a custom connector in the app with that address and leave any client ID empty. The app opens Home Assistant, where you approve the sign-in.

Apps need to reach Home Assistant over HTTPS from the internet. If Home Assistant has no HTTPS address, Phoenix says so and won't enable sign-in. If you opened Phoenix over plain HTTP, you can't enable OAuth sign-in either. Open Phoenix at the HTTPS address it links to, then set up and approve sign-ins there.

You can disable OAuth sign-in over plain HTTP too. Disabling it signs out every app that uses OAuth with this key, and so does rotating or revoking the key. The kill switch pauses signed-in apps until you turn it off.

Related: [Apps that sign in with OAuth](guide:topic.connecting#oauth)

### {{label:oauth.allowNew}} {#oauth-allow-new}

An app can start a sign-in only for 10 minutes after you allow it. The first 10 minutes start when you enable OAuth sign-in. A countdown shows the time left.

Approving a sign-in ends the period, and Phoenix shows which app signed in. Select **{{label:oauth.stopWindow}}** to end it early. Before you connect another app, or when an app asks you to sign in again, select **{{label:oauth.allowNew}}**. A sign-in link that arrives while no period is open does nothing.

### {{label:oauth.signInsTitle}} {#oauth-sign-ins}

Lists the apps approved for this key, where each one returns to, and when it was last used. An app stays signed in for as long as the key lasts. To sign out an app you no longer use, select **{{label:oauth.remove}}**, then **{{label:common.confirm}}**. Select anywhere else to cancel. A key can have up to 10 signed-in apps.

Deleting or disconnecting an app on its own side doesn't always tell Phoenix. Apps that do tell Phoenix leave this list, and the rest stay until you remove them here. The last-used time shows which ones have stopped.
