---
{ "id": "window.agentChat", "title": "{{label:agentchat.title}}", "parent": "workspace.my", "order": 5, "keywords": ["chat", "agent", "assistant", "conversation", "Shift+A"], "sectionKeywords": { "opening": ["open", "shortcut", "Shift+A", "every page", "pop out"], "window": ["minimize", "maximize", "move", "resize", "dock", "close"], "options": ["verbose", "timestamps", "footer", "text size"], "connection": ["access key", "provider", "model", "thinking", "temperature", "account", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM"], "conversation": ["send", "stop", "steps", "working", "copy", "tokens", "usage"], "check-in": ["paused", "continue", "steps before check-in"], "memory-warning": ["long message", "context", "cut off", "send anyway", "new chat", "memory"], "images": ["attach", "image", "photo", "paste", "picture"], "approvals": ["approve", "reject", "review", "waiting"], "clear": ["clear chat history", "/clear", "new conversation"], "health": ["Health Checkup", "Health mode", "Ask the agent"], "privacy": ["stored", "browser", "sent to the provider", "history"] }, "covers": ["frontend_src/components/AgentCliWindow.tsx", "frontend_src/inject/agentchat.ts", "frontend_src/utils/agentcli_state.ts", "frontend_src/utils/chat_attachments.ts", "custom_components/phoenix_mcp/agent_chat.py", "custom_components/phoenix_mcp/agent_turn.py", "custom_components/phoenix_mcp/agent_dispatch.py", "custom_components/phoenix_mcp/agent_chat_views.py", "custom_components/phoenix_mcp/llm/", "custom_components/phoenix_mcp/provider_constants.py", "frontend_src/inject/AgentChatWindow.tsx", "frontend_src/utils/agentchat_review.ts", "frontend_src/utils/dialog_presence.ts", "frontend_src/utils/agentchat_shortcut.ts", "frontend_src/utils/chat_notice.ts", "frontend_src/utils/health_bridge.ts"] }
---
Talk to an AI agent about your home. Only administrators can use {{label:agentchat.title}}. The agent acts through one of your access keys, so it can do only what that key allows. Phoenix checks and logs its actions the same way it does any other agent's.

Related: [{{label:settings.agentcliCard}} settings](guide:window.settingsChat), [{{label:workspace.aiProviders}}](guide:window.settingsProviders)

## Opening {{label:agentchat.title}} {#opening}

Once you have an access key and an AI provider account, the toolbar shows **{{label:shell.agentChat}}**. Select it to open the chat. With keyboard shortcuts turned on in your Home Assistant profile, Shift+A also opens and closes it, unless you're typing in a field.

With {{label:settings.agentcliGlobalLabel}} on (the default), {{label:agentchat.title}} stays open as you move around Home Assistant. With it off, {{label:agentchat.title}} opens only in the Phoenix panel. In that case, leaving the panel ends a reply in progress.

If floating {{label:agentchat.title}} can't load, for example while Home Assistant restarts, it shows why. Select **{{label:conversations.retry}}** to load it again.

While the kill switch is on, {{label:agentchat.title}} closes, and you can't open it. A reply in progress also stops if you sign out, or if your account is removed, disabled, or no longer an administrator. Deleting or editing the AI provider account that the reply uses stops it too.

## The window {#window}

Drag the window by its title bar and resize it from any edge. An edge near a side of the screen snaps to that side. **{{label:agentchat.minimize}}** shrinks the window to a small bar you can move, and **{{label:agentchat.maximize}}** fills the screen.

While a Phoenix dialog is open, such as a sign-in to approve, floating {{label:agentchat.title}} hides so it can't cover the dialog. It comes back when the dialog closes, with the conversation as it was.

**{{label:agentchat.popOut}}** moves {{label:agentchat.title}} to a browser window of its own, and the conversation carries on there. On a phone, {{label:agentchat.title}} opens full screen.

On a computer, you can also dock {{label:agentchat.title}} in [{{label:workspace.myWorkspace}}](guide:workspace.my#chat).

Closing {{label:agentchat.title}} doesn't clear the conversation.

## {{label:agentchat.options}} {#options}

The menu button in the title bar:

- **{{label:agentchat.connection}}** shows the [connection fields](guide:#connection).
- **{{label:agentchat.verbose}}** adds each tool call, its result, and any reasoning the model shares. Enable it to see how the agent reached a reply. Off by default.
- **{{label:agentchat.showTimestamps}}** shows when each message was sent, which helps when you check a long chat against your logs. Off by default.
- **{{label:agentchat.showFooter}}** shows the bar under the message box, with the text-size buttons and token use. Disable it to give the conversation more room. On by default.
- **{{label:agentchat.decreaseTextSize}}** and **{{label:agentchat.increaseTextSize}}** change the size of the conversation's text.

These choices are kept in this browser.

## {{label:agentchat.connection}} {#connection}

The line under the title shows the access key, provider, and model in use. Select its triangle to change them.

- **{{label:agentchat.accessKey}}**: the agent can do only what this key's permissions and capabilities allow, and guardrails apply as usual.
- **{{label:agentchat.provider}}**: the AI provider account that runs the agent.
- **{{label:agentchat.model}}**: the model to use, from that account's list. Models that can't use tools are grayed out.
- **{{label:agentchat.thinking}}** and **{{label:agentchat.temperature}}**: these appear only when the model supports them. {{label:agentchat.thinking}} starts at the model's own level. {{label:agentchat.levelOff}} is available only for a model that allows it. For the provider's default, leave **{{label:agentchat.temperature}}** empty.

For some providers, Phoenix learns a model's thinking levels only by checking its options. If you select a model that was never checked, Phoenix [checks it](guide:window.settingsProviders#check-options) once.

Changing the access key or provider starts a new conversation. While a reply is running, you can't change the key, provider, or model.

## Talking to the agent {#conversation}

Press Enter to send, or Shift+Enter for a new line. While the agent works, the status line shows what it's doing and how long it has waited for the provider. **{{label:agentchat.stop}}** ends the reply and puts your message back in the box. An action that already started keeps running, so check the result before you send the message again.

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

When an action needs your approval, a card appears in the conversation. Select **{{label:agentchat.approve}}** or **{{label:agentchat.modifyReject}}** to answer it. To see the full change first, select **{{label:agentchat.review}}**, which opens it in {{label:shell.tabApprovals}}.

To modify, select **{{label:agentchat.modifyReject}}**, type what you want changed in the message box, then select **{{label:agentchat.modify}}** or press Enter. The agent reads your message and proposes again. To reject, select **{{label:agentchat.modifyReject}}**, leave the box empty, and select **{{label:common.confirm}}**.

If only one request is waiting, you can type without selecting **{{label:agentchat.modifyReject}}** first. If more than one is waiting, select **{{label:agentchat.modifyReject}}** on the request you want to answer.

A fix the agent queued in [Health mode](guide:topic.healthAgentChat#answers) has **{{label:agentchat.modifyReject}}** too. After you decide, the agent replies in the chat and reads any change you asked for.

For other requests the agent isn't waiting on, the card shows **{{label:agentchat.reject}}**. Select it to reject the request straight away. These include a command that Phoenix runs without your AI model, a {{label:personas.home_companion.label}} request, and a fix that {{label:settings.healthLabel}} queued without the agent.

If the action needs a value you enter, such as a password, the card has no **{{label:agentchat.approve}}**. Select **{{label:agentchat.review}}** and approve it there.

The agent waits up to 15 minutes for your decision. Approving in {{label:shell.tabApprovals}} or from a notification updates the card too. If you stop the reply, close {{label:agentchat.title}}, or reload the page, Phoenix cancels actions that are still waiting.

Related: [How an approval works](guide:topic.approvalLifecycle)

## {{label:agentchat.clearHistory}} {#clear}

Starts a new conversation straight away, without asking. Typing `/clear` does the same. The {{label:conversations.title}} keeps what it already recorded.

## {{label:settings.healthLabel}} {#health}

Select **{{label:health.toolAsk}}** in the [Health workspace](guide:workspace.health) to hand its findings to the Health agent. In Health mode, the connection line shows {{label:agentchat.healthCheckup}} with the account and model the agent uses.

When you're done with the checkup, select **{{label:agentchat.healthLeave}}**. The chat goes back to its own access key, account, and model, and starts a new conversation.

Related: [Health Mode in {{label:agentchat.title}}](guide:topic.healthAgentChat)

## What's kept, and where {#privacy}

Each browser keeps one conversation for each Home Assistant user, and your tabs share it. Phoenix keeps no copy on the server, except in the {{label:conversations.title}} when that's on.

Related: [Where {{label:agentchat.title}} Keeps Conversations](guide:topic.agentChatStorage), [Hidden pages](guide:topic.agentChatStorage#hidden-page), [What leaves your home](guide:topic.security#leaves-home)
