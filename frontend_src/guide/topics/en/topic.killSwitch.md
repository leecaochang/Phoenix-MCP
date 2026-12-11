---
{ "id": "topic.killSwitch", "title": "What the Kill Switch Stops", "parent": "window.settingsSafety", "order": 1, "keywords": ["emergency", "stop", "disable", "503", "panic"], "covers": ["frontend_src/components/KillSwitch.tsx", "custom_components/phoenix_mcp/helpers.py", "custom_components/phoenix_mcp/request_authority.py"] }
---
The kill switch cuts off every way an AI can reach your home through Phoenix. It doesn't undo actions that already happened.

## What stops {#stops}

- External apps connected over MCP are refused. Requests already running stop at their next check.
- {{label:agentchat.title}} closes, and you can't open it again while the switch is on.
- A turn already running in {{label:agentchat.title}}, the {{label:settings.voiceCard}}, or {{label:settings.aiTaskCard}} sends nothing more to its AI model. If a reply is still arriving for the {{label:settings.voiceCard}} or {{label:settings.aiTaskCard}}, it stops within a second.
- The {{label:settings.voiceCard}} only replies that it's unavailable.
- The Phoenix MCP Data Generation, Phoenix MCP Image Generation, and Phoenix MCP Decisions entities become unavailable.
- The {{label:settings.assistCard}} returns no tools.
- Approving a waiting request cancels it instead. A configuration recovery review is the exception: it still runs.
- Phoenix pauses apps signed in with OAuth and blocks new sign-ins. Once you turn the switch off, approved sign-ins work again.
- Phoenix drops open sign-in periods and sign-ins waiting for approval. After you turn the switch off, an app that was signing in must start again.
- Phoenix cancels a running Health scan, ends all Health access, and cancels the Health fixes still waiting for approval.
- In the {{label:settings.healthLabel}}, you can't start a scan, start or extend Health access, use **{{label:health.toolAsk}}**, check a finding again, translate the review, or queue a fix. Update release notes don't show. You can still see and forget {{label:health.placesTitle}}.
- The {{label:settings.healthLabel}} doesn't look anything up online, and your decision provider doesn't review pending updates.

## What keeps working {#keeps}

This panel keeps working, so you can review what happened and turn the switch off again. You can still restore a change in {{label:shell.tabChanges}}, change guardrails, and see or remove the apps signed in to a key. {{label:settings.injectLabel}} keep working too.

In the Health workspace, you can still read the last results, ignore findings, change [{{label:health.scopeTitle}}](guide:window.healthScope) and the Health settings, and clear the results.

## After a restart {#restart}

If the switch is on when Home Assistant starts, external apps and {{label:agentchat.title}} work again as soon as you turn it off, without another restart.

Related: [Emergency kill switch](guide:window.settingsSafety#kill-switch)
