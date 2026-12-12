---
{ "id": "topic.approvalLifecycle", "title": "How an Approval Works", "parent": "workspace.approvals", "order": 10, "keywords": ["confirm", "lifecycle", "expire", "pending_approval", "wait_for_approval"], "sectionKeywords": { "agent": ["inline wait", "wait_for_approval", "voice", "assist"], "expiry": ["expire", "expired", "timeout", "one hour"], "history": ["retention", "kept"] }, "covers": ["custom_components/phoenix_mcp/approvals.py", "custom_components/phoenix_mcp/tool_common.py", "custom_components/phoenix_mcp/admin/approvals.py", "custom_components/phoenix_mcp/const.py", "custom_components/phoenix_mcp/approval_targets.py", "custom_components/phoenix_mcp/catalog_templates.py"] }
---
Phoenix holds a request that needs approval until you decide or the request expires. It also tells the agent the request's status.

## What waits for you {#held}

A capability set to {{label:caps.modeConfirm}} holds the changes it covers. Reads covered by the same capability run straight away.

A [guardrail](guide:workspace.guardrails) set to {{label:rules.modeConfirm}} holds commands to that item, and changes such as deleting it. If a capability holds the same request, one approval covers both. If a change has no entity to tie an approval to, the guardrail refuses it. Configuration recovery also asks in {{label:shell.tabApprovals}} before it puts back a [safety copy](guide:topic.configurationHistory#recovery).

Related: [Deny, Allow, and Confirm](guide:window.capabilities#modes)

## What the agent is told {#agent}

- External apps hear straight away that the request is waiting, and can ask for the outcome later. With an [inline approval wait](guide:window.keySettings#inline-wait), the app waits up to that long for your decision first.
- {{label:agentchat.title}} waits up to 15 minutes for your decision on a change its AI model makes. If no decision comes by then, or the chat ends first, Phoenix cancels the request.
- {{label:agentchat.title}} doesn't wait for your decision on a [simple command](guide:topic.commandRouting) that Phoenix carries out without your AI model, or on a {{label:personas.home_companion.label}} request. Instead, it shows the request and ends its reply. The request waits in {{label:shell.tabApprovals}}.
- In Health mode, {{label:agentchat.title}} doesn't wait for your decision on a fix that joins a [Health plan](guide:window.review#health-plan). The plan waits in {{label:shell.tabApprovals}}.
- The {{label:settings.voiceCard}}, Assist, and {{label:settings.aiTaskCard}} don't wait. Instead, they report that the change is waiting for approval and carry on. If you approve it later, it still runs.
- When a request waits, Phoenix also tells the agent the action, the reason for approval, and which kinds of detail {{label:workspace.review}} lists. The agent never gets the details themselves, such as which automations use the target.

## How long a request waits {#expiry}

A pending request expires after one hour. After that, {{label:workspace.review}} shows only **{{label:approvals.rejectExpired}}**, which closes the request as expired. Phoenix also closes it on its own within five minutes.

Each access key can have up to 100 pending requests at once. One Home Assistant user can have up to 10 of them through the {{label:settings.voiceCard}}, Assist, or {{label:settings.aiTaskCard}}. If that user repeats a pending request, Phoenix doesn't add another. Identical requests from an app or {{label:agentchat.title}} stay separate.

## What happens when you approve {#approve}

Phoenix checks the request again before running it:

- An expired request closes as expired.
- If the access key was revoked or has expired, Phoenix cancels the request.
- If you rotated the key after an app or {{label:agentchat.title}} made the request, Phoenix cancels it.
- If the request came from an app whose sign-in has ended, Phoenix cancels it.
- If its capability is now {{label:caps.modeDeny}}, the request fails without running.
- If the kill switch is on, Phoenix cancels the request, unless it's a configuration recovery review.

If the request passes these checks, Phoenix records your decision and checks each action's targets, permissions, and guardrails again before it runs anything. If the targeted devices have changed since the request, Phoenix refuses it, and the agent must ask again.

If what you reviewed has changed since, Phoenix refuses the change the same way. This applies, for example, to editing or deleting an automation, script, scene, or blueprint, and to editing a dashboard. Someone might have edited the item in Home Assistant, or another approval might have moved a dashboard's cards. Phoenix overwrites nothing, and the agent must ask again.

A request can reach more than it names, such as a raw command that works on a whole device. It lists the rest as `also_reaches`, and those entities count as targets.

## How it can end {#outcomes}

- Approved: it ran, and its result is saved.
- Failed: it was refused at the last check, or the action returned an error. You can't approve it again.
- Interrupted: it stopped while running, or Phoenix couldn't confirm the result, so it might have partly applied. Check the result yourself.

If Phoenix can't record your decision, or can't find the action to run, nothing runs and the request stays pending to approve again.

## Rejecting {#reject}

If you ask for a modification, the agent receives your message and proposes again. The request you asked to modify then shows as {{label:approvals.statusModification}}. If you reject the request, Phoenix tells the agent to ask you how to continue. If you reject a configuration recovery, your current configuration stays as it is.

## What ends a request early {#cancelled}

Restarting Home Assistant or deleting core data cancels every pending request. Reloading Phoenix doesn't cancel them. An approved action that's already running carries on, as it does when you reload or close the page. If you revoke a key or it expires, Phoenix cancels its pending requests.

Rotating a key signs out every app that uses OAuth with it. It also cancels the requests that apps and {{label:agentchat.title}} made with the key, but not those from the {{label:settings.voiceCard}}, Assist, or {{label:settings.aiTaskCard}}.

Removing an app's sign-in, or disabling OAuth sign-in for the key, cancels that app's requests. This includes one the app is still waiting on. A sign-in that ends because the app signed out or a token was used twice does the same. Requests sent with the access key itself stay.

Phoenix cancels {{label:settings.healthLabel}} requests when the Health access behind them ends, or when you disable {{label:settings.healthLabel}}. It also cancels a request when a later scan no longer finds the problem that request would fix.

If you approve a {{label:settings.healthLabel}} request with less than two minutes of Health access left, Phoenix cancels it and runs nothing. Mapping a Zigbee or Matter network, or reloading an integration, needs seven minutes left, and enabling Zigbee2MQTT's offline reporting needs five. A Z-Wave fix, a device re-interview, or a fix from Repairs needs four.

## Notifications {#notify}

With **{{label:settings.notifyApprovalLabel}}** on, each request raises a Home Assistant notification that links to it. The notification goes away once the request is decided.

Related: [Home Assistant notifications](guide:window.settingsLogs#notify-approval)

## History {#history}

Phoenix keeps decided requests for seven days, up to the newest 500, and clears their arguments, change, and result about an hour after the decision. Interrupted requests stay in the list so you can check what happened. Phoenix clears the same details from them after seven days.
