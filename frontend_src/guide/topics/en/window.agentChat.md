---
{ "id": "window.agentChat", "title": "{{label:agentchat.title}}", "parent": "workspace.my", "order": 5, "keywords": ["chat", "agent", "assistant", "conversation", "Shift+A"], "sectionKeywords": { "opening": ["open", "shortcut", "Shift+A", "every page", "pop out"], "window": ["minimize", "maximize", "move", "resize", "dock", "close"], "options": ["verbose", "timestamps", "footer", "text size"], "connection": ["access key", "provider", "model", "thinking", "temperature", "account", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM"], "conversation": ["send", "stop", "steps", "working", "copy", "tokens", "usage"], "check-in": ["paused", "continue", "steps before check-in"], "memory-warning": ["long message", "context", "cut off", "send anyway", "new chat", "memory"], "images": ["attach", "image", "photo", "paste", "picture"], "approvals": ["approve", "reject", "review", "waiting"], "clear": ["clear chat history", "/clear", "new conversation"], "health": ["Health Checkup", "Health mode", "Ask the agent"], "privacy": ["stored", "browser", "sent to the provider", "history"] }, "covers": ["frontend_src/components/AgentCliWindow.tsx", "frontend_src/inject/agentchat.ts", "frontend_src/utils/agentcli_state.ts", "frontend_src/utils/chat_attachments.ts", "custom_components/phoenix_mcp/agent_chat.py", "custom_components/phoenix_mcp/agent_turn.py", "custom_components/phoenix_mcp/agent_dispatch.py", "custom_components/phoenix_mcp/agent_chat_views.py", "custom_components/phoenix_mcp/llm/", "custom_components/phoenix_mcp/provider_constants.py", "frontend_src/inject/AgentChatWindow.tsx", "frontend_src/utils/agentchat_review.ts", "frontend_src/utils/dialog_presence.ts", "frontend_src/utils/agentchat_shortcut.ts", "frontend_src/utils/chat_notice.ts", "frontend_src/utils/health_bridge.ts"] }
---
Talk to an AI agent about your home. Only administrators can use {{label:agentchat.title}}. The agent acts through one of your access keys, so it can do only what that key allows. Phoenix checks and logs its actions the same way it does any other agent's.

Related: [{{label:settings.agentcliCard}} settings](guide:window.settingsChat), [{{label:workspace.aiProviders}}](guide:window.settingsProviders)

## Opening Agent Chat {#opening}

Once you have an access key and an AI provider account, the toolbar shows **{{label:shell.agentChat}}**. Select it to open the chat. With keyboard shortcuts turned on in your Home Assistant profile, Shift+A also opens and closes it, unless you're typing in a field.

With {{label:settings.agentcliGlobalLabel}} on (the default), {{label:agentchat.title}} stays open as you move around Home Assistant. With it off, {{label:agentchat.title}} opens only in the Phoenix panel. In that case, leaving the panel ends a reply in progress.

If floating {{label:agentchat.title}} can't load, for example while Home Assistant restarts, it shows why. Select **{{label:conversations.retry}}** to load it again.

While the kill switch is on, {{label:agentchat.title}} closes, and you can't open it. A reply in progress also stops if you sign out, or if your account is removed, turned off, or no longer an administrator. Deleting or editing the AI provider account that the reply uses stops it too.

## The window {#window}

Drag the window by its title bar and resize it from any edge. An edge near a side of the screen snaps to that side. **{{label:agentchat.minimize}}** shrinks the window to a small bar you can move, and **{{label:agentchat.maximize}}** fills the screen.

While a Phoenix dialog is open, such as a sign-in to approve, floating {{label:agentchat.title}} hides so it can't cover the dialog. It comes back when the dialog closes, with the conversation as it was.

**{{label:agentchat.popOut}}** moves {{label:agentchat.title}} to a browser window of its own, and the conversation carries on there. On a phone, {{label:agentchat.title}} opens full screen.

If you prefer, dock {{label:agentchat.title}} in [{{label:workspace.myWorkspace}}](guide:workspace.my#chat) on a computer. Closing {{label:agentchat.title}} doesn't clear the conversation.

## {{label:agentchat.options}} {#options}

The menu button in the title bar:

- **{{label:agentchat.connection}}** shows the [connection fields](guide:#connection).
- **{{label:agentchat.verbose}}** adds each tool call, its result, and any reasoning the model shares. Turn it on to see how the agent reached a reply. Off by default.
- **{{label:agentchat.showTimestamps}}** shows when each message was sent, which helps when you check a long chat against your logs. Off by default.
- **{{label:agentchat.showFooter}}** shows the bar under the message box, with the text-size buttons and token use. Turn it off to give the conversation more room. On by default.
- **{{label:agentchat.decreaseTextSize}}** and **{{label:agentchat.increaseTextSize}}** change the size of the conversation's text.

These choices are kept in this browser.

## {{label:agentchat.connection}} {#connection}

The line under the title shows the access key, provider, and model in use. Select its triangle to change them.

- **{{label:agentchat.accessKey}}**: the agent can do only what this key's permissions and capabilities allow, and MESA applies as usual.
- **{{label:agentchat.provider}}**: the AI provider account that runs the agent.
- **{{label:agentchat.model}}**: the model to use, from that account's list.
- **{{label:agentchat.thinking}}** and **{{label:agentchat.temperature}}**: these appear only when the model supports them. {{label:agentchat.thinking}} starts at the model's own level, and you can choose {{label:agentchat.levelOff}} only if the model can turn thinking off. For the provider's default, leave **{{label:agentchat.temperature}}** empty.

For some providers, Phoenix learns a model's thinking levels only by checking its options. If you select a model that was never checked, Phoenix [checks it](guide:window.settingsProviders#check-options) once.

Changing the access key or provider starts a new conversation. While a reply is running, you can't change the key, provider, or model.

## Talking to the agent {#conversation}

Press Enter to send, or Shift+Enter for a new line. While the agent works, the status line shows what it's doing and how long it has waited for the provider. **{{label:agentchat.stop}}** ends the reply and puts your message back in the box.

If the model asks for more than 64 actions in one reply, none of them run and the reply stops.

If the connection drops during a reply, a gray notice tells you. If nothing had arrived yet, your message goes back in the box. Otherwise, your message doesn't go back, because the agent might already have acted.

If the provider returns a rate-limit error with a retry time, {{label:agentchat.title}} waits and retries for up to a minute. The status line shows that it's retrying, and **{{label:agentchat.stop}}** still works. The {{label:personas.home_companion.label}} persona and the {{label:settings.voiceCard}} don't wait. They report the rate limit instead, so try again after a minute.

Copy a message with its copy button. The footer shows the tokens used in this conversation, and how much of the model's context the last request took.

## Pausing to check in {#check-in}

After a number of steps without your input, the agent pauses and asks whether to continue. A step is one request to the model plus the tools it asked for. Select **{{label:agentchat.continue}}** to let it go on.

Approving or rejecting an action resets the count. Set the number in [{{label:settings.agentcliStepsLabel}}](guide:window.settingsChat#chat-steps).

## Long messages {#memory-warning}

When sending a message would push your earlier messages out of [{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory), Phoenix asks first and says how many the model would stop seeing.

- **{{label:agentchat.sendAnyway}}** sends it. The earliest messages stay on screen, but the model no longer sees them.
- **{{label:agentchat.sendInNewChat}}** clears this conversation and sends the message as the first of a new one.
- **{{label:agentchat.editMessage}}** closes the warning so you can shorten the message. Changing the message closes it too.

A conversation that grows slowly past the limit doesn't ask. A notice tells you once that the oldest messages are no longer sent.

## Images {#images}

Paste an image, drop it on the window, or select **{{label:agentchat.attachImage}}**. Each message takes up to four images, and Phoenix shrinks large photos before sending them. After shrinking, each image can be up to 2 MiB, and all the images in one message up to 4 MiB.

You can't send images with a {{label:personas.home_companion.label}} key, or to a model that only reads text. Phoenix doesn't keep images after a reload, so the agent can't see them again.

## Approvals in the chat {#approvals}

When an action needs your approval, a card appears in the conversation. Select **{{label:agentchat.approve}}** or **{{label:agentchat.reject}}**, or **{{label:agentchat.review}}** to see the full change first in {{label:shell.tabApprovals}}.

If the action needs a value you enter, such as a password, the card has no **{{label:agentchat.approve}}**. Select **{{label:agentchat.review}}** and approve it there.

The agent waits up to 15 minutes for your decision. Approving in {{label:shell.tabApprovals}} or from a notification updates the card too. If you stop the reply, close {{label:agentchat.title}}, or reload the page, Phoenix cancels actions that are still waiting.

Related: [How an approval works](guide:topic.approvalLifecycle)

## {{label:agentchat.clearHistory}} {#clear}

Starts a new conversation straight away, without asking. Typing `/clear` does the same. The {{label:conversations.title}} keeps what it already recorded.

## {{label:settings.healthLabel}} {#health}

Select **{{label:health.toolAsk}}** in the [Health workspace](guide:workspace.health) to hand its findings to the Health agent. {{label:agentchat.title}} starts a new conversation each time. The agent uses your [Health access](guide:window.healthSummary#access) instead of the chosen access key, and the model set in [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model).

In Health mode, the connection line shows {{label:agentchat.healthCheckup}} with the account and model the agent uses. If you change the account or model in the connection fields, the [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) settings change too.

When you're done with the checkup, select **{{label:agentchat.healthLeave}}**. The chat goes back to its own access key, account, and model, and starts a new conversation. Phoenix cancels any fixes still waiting for your decision, because no agent is left to reply to it. Leaving doesn't end your Health access.

Until you leave or your Health access ends, the chat stays in Health mode and keeps its conversation, even if you reload the page. When the access ends or is replaced, the chat returns to normal and starts a new conversation.

After a reload, or a change from another tab, {{label:agentchat.title}} checks your access and the Health account and model before it sends anything. If it can't check them, it keeps the conversation and tells you nothing was sent.

In Health mode the agent explains in plain words. It uses the {{label:settings.styleDirect}} style and {{label:settings.detailBalanced}} detail, whatever you chose in [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style).

In Health mode the agent doesn't wait for most fixes. It queues the fixes from one answer together as [one plan](guide:window.review#health-plan). The fixes keep waiting in {{label:shell.tabApprovals}} until you decide on them or leave Health mode. A fix that never joins a plan, such as a firmware update, works like any other [approval in the chat](guide:#approvals).

When you approve or reject a queued fix, the agent replies to your decision in the chat.

## What's kept, and where {#privacy}

Each browser keeps one conversation for each Home Assistant user, so it's still there after a reload, and your tabs share it. With each message, Phoenix sends the provider the newest messages within [{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory), along with tool results. Phoenix keeps no copy on the server, except in the {{label:conversations.title}} when that's on.

If two tabs run a reply at the same moment, the one that finishes last is the one kept. While another tab is running a reply, this tab says so above the message box.

Phoenix deletes a conversation after 30 days without use, and when you delete core data in this browser. Other browsers keep theirs.

While {{label:settings.agentcliGlobalLabel}} or {{label:settings.injectLabel}} is on, Phoenix also deletes it when someone who isn't an administrator signs in on this browser. With both off, Phoenix doesn't load for that person, so the conversation stays.

Home Assistant closes the connection of a page left hidden for 5 minutes. This cuts off a running reply. For long replies, keep the page in view, or turn off **Suspend background connections** in your Home Assistant profile. When Agent Chat is popped out, the main page behind it counts too.

In [Phoenix MCP Pro](guide:topic.pro), Phoenix turns that option off while a reply runs and back on when the reply ends. If the page crashes, Phoenix turns the option back on about 3 minutes later, once you open another Home Assistant page.

A reply can still be cut off if the main page was already hidden when you sent the message.

Related: [What leaves your home](guide:topic.security#leaves-home)
