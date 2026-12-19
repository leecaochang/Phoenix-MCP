---
{ "id": "topic.healthAgentChat", "title": "Health Mode in {{label:agentchat.title}}", "parent": "workspace.health", "order": 9, "keywords": ["Health mode", "Health agent", "Ask the agent", "chat"], "sectionKeywords": { "connection": ["account", "model", "Health model", "connection line"], "leaving": ["leave", "reload", "cancel fixes", "new conversation"], "answers": ["plan", "queued fixes", "style", "detail", "approve", "reject"] } }
---
Select **{{label:health.toolAsk}}** in the [Health workspace](guide:workspace.health) to hand findings to the Health agent. {{label:agentchat.title}} starts a new conversation each time. Instead of the chosen access key, the agent uses your [Health access](guide:window.healthSummary#access), with the model set in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model).

Related: [{{label:agentchat.title}}](guide:window.agentChat#health)

## The connection in Health mode {#connection}

In Health mode, the connection line shows {{label:agentchat.healthCheckup}} with the account and model the agent uses. If you change the account or model in the connection fields, the [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) settings change too.

## Leaving Health mode {#leaving}

If you select **{{label:agentchat.healthLeave}}**, or a new **{{label:health.toolAsk}}** replaces the conversation, Phoenix cancels the agent's fixes that still wait for your decision. If Phoenix can't cancel one, the chat says so, and the fix keeps waiting in {{label:shell.tabApprovals}}. Leaving doesn't end your Health access.

Until you leave or your Health access ends, the chat stays in Health mode and keeps its conversation, even if you reload the page. When the access ends or is replaced, the chat returns to normal and starts a new conversation.

After a reload or a change in another tab, {{label:agentchat.title}} checks your Health access, account, and model before it sends anything. If it can't check them, it keeps the conversation and tells you nothing was sent.

## How the agent answers {#answers}

In Health mode, the agent explains in plain words. It uses the {{label:settings.styleDirect}} style and {{label:settings.detailBalanced}} detail, whatever you chose in [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style).

In Health mode, the agent doesn't wait for your decision on most fixes. It queues the fixes from one answer as [one plan](guide:window.review#health-plan). The fixes keep waiting in {{label:shell.tabApprovals}} until you decide on them or leave Health mode. A fix that never joins a plan, such as a firmware update, works like any other [approval in the chat](guide:window.agentChat#approvals).

When you approve or reject a queued fix, the agent replies to your decision in the chat. To ask for a change instead, select **{{label:agentchat.modifyReject}}** on the fix's card and follow [Approvals in the chat](guide:window.agentChat#approvals).
