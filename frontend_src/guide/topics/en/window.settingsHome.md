---
{ "id": "window.settingsHome", "title": "{{label:workspace.homeAssistant}}", "parent": "workspace.settings", "order": 3, "keywords": ["voice", "Assist", "assistant"], "sectionKeywords": { "ai-decisions": ["evaluate", "ai_task.evaluate"], "voice-agent": ["conversation agent", "pipeline"], "voice-assistant": ["pipeline"], "ai-task": ["generate data"], "assist-tool-provider": ["LLM API", "AI tools", "Control Home Assistant"] }, "covers": ["frontend_src/components/VoiceAgentSettings.tsx", "frontend_src/components/AiTaskSettings.tsx", "frontend_src/utils/access_key_list.ts", "frontend_src/components/AiTaskDecisionsSection.tsx", "custom_components/phoenix_mcp/routing/decision_evaluation.py", "frontend_src/components/AssistBridgeSettings.tsx"] }
---
Connect Phoenix to Home Assistant's own AI features. Each tab sets up one feature. In each one, an access key decides what Phoenix can do.

- {{label:settings.voiceCard}}: Phoenix answers Home Assistant's voice and Assist conversations, using your account and model.
- {{label:settings.aiTaskCard}}: Phoenix runs Home Assistant's AI Task actions, using your account and model.
- {{label:settings.assistCard}}: another integration's model uses Phoenix's tools. Phoenix runs no model of its own.

Related: [Which one to use](guide:topic.homeAssistantFeatures)

## {{label:settings.voiceCard}} {#voice-agent}

Makes Phoenix a Home Assistant conversation agent: an entity named Phoenix MCP. The entity exists only while **{{label:settings.voiceEnableLabel}}** is on and the access key, account, and model are all set.

If you turn off the agent or clear the access key, account, or model, Phoenix removes the entity. You lose any changes you made to it in Home Assistant.

### {{label:settings.voiceEnableLabel}} {#voice-enable}

Turns the agent on. Off by default. Turning it off also removes the Assist assistant Phoenix created. To keep the agent and remove only the assistant, turn off **{{label:settings.voiceAssistSetup}}** instead.

While the {{label:settings.killSwitchCard}} is on, Phoenix keeps the agent, but it only replies that it's unavailable.

### {{label:settings.voiceAssistSetup}} {#voice-assistant}

Creates an Assist assistant named Phoenix MCP that uses this agent and Home Assistant's default speech-to-text and text-to-speech. This switch is available once the agent is fully set up.

Turning it off removes the assistant. Home Assistant always keeps at least one assistant. If Phoenix's assistant is the only one, it stays, but Phoenix stops managing it.

If you clear the access key, account, or model, or revoke the key, Phoenix also removes its assistant. If it's the only assistant, Home Assistant keeps it, and Phoenix tells you. After you add another assistant, remove this one in Home Assistant.

### {{label:settings.voicePreferredLabel}} {#voice-preferred}

Makes Phoenix's assistant the one Home Assistant uses by default. Turning it off hands that role to the first assistant in Home Assistant's list, which might not be the one you used before.

### {{label:settings.accessKey}} {#voice-access-key}

The access key that decides what the agent can do. The list shows only active keys and updates when you create or revoke a key. If the selected key is revoked or expires, Phoenix clears the selection.

Selecting another key, or turning the agent off, also stops a conversation still running with the old key.

With a {{label:personas.home_companion.label}} key, the companion handles conversations, and Phoenix hides {{label:routing.enableVoice}}.

### {{label:settings.providerAccount}} {#voice-provider}

The account whose model answers. Decision provider accounts aren't listed. Add an account in [{{label:workspace.aiProviders}}](guide:window.settingsProviders) first.

If you delete or edit the account while the agent is answering, the agent stops and says the model could not answer.

### {{label:settings.model}} {#voice-model}

The model that answers. Select the account first. If the provider retires the model, Phoenix switches to its [successor](guide:window.settingsProviders#change-model).

The agent waits up to 30 seconds for the model to start answering, except on a local Ollama or OpenAI-compatible server. After that, it waits up to 3 minutes for anything new. Each reply can take up to 10 minutes, or up to an hour on a local server. The whole answer, with all its steps, has the same limit.

### {{label:routing.enableVoice}} {#voice-commands}

Carries out simple commands without your AI model, as in Agent Chat. Off by default.

Related: [How a command is routed](guide:topic.commandRouting)

### {{label:settings.conversationStyle}} {#voice-style}

How replies sound, with the same choices as [Agent Chat](guide:window.settingsChat#chat-style). Default: {{label:settings.styleDirect}}.

With {{label:settings.styleExplanatory}}, every spoken reply ends with an explanation, so replies take longer to hear.

### {{label:settings.detailLevel}} {#voice-detail}

Sets how detailed replies are, with the same choices as [{{label:shell.agentChat}}](guide:window.settingsChat#chat-detail). Default: {{label:settings.detailConcise}}.

### {{label:settings.homeFocused}} {#voice-home-focused}

Asks the model to stick to your home and decline other subjects, as in [{{label:shell.agentChat}}](guide:window.settingsChat#chat-home-focused). Off by default. Don't rely on it for security, since the model can ignore it.

### {{label:routingStats.title}} {#voice-statistics}

**{{label:routingStats.show}}** opens a window that counts how voice commands were handled.

Related: [Reading the statistics](guide:topic.routingStatistics)

## {{label:settings.aiTaskCard}} {#ai-task}

Gives Home Assistant an AI Task entity named Phoenix MCP AI Task, which automations and scripts use to generate text or data. It acts for the household, within its access key. If Home Assistant says who started a task, the task has only that person's rights.

### {{label:settings.aiTaskEnableLabel}} {#ai-task-enable}

Turns the entity on. Off by default. The entity exists only while the access key, account, and model are all set.

If you clear any of them, Phoenix removes the entity, and any changes you made to it in Home Assistant are lost.

### {{label:settings.aiTaskDefaultLabel}} {#ai-task-default}

Makes Phoenix's entity the default AI Task in Home Assistant. This replaces any current default straight away, without asking. {{label:help.title}} shows which one it replaces.

Turning it off leaves Home Assistant with no default. The previous default isn't restored.

### {{label:settings.accessKey}} {#ai-task-access-key}

The access key that decides what AI Task can do. It works the same as the [Voice Agent's](guide:#voice-access-key).

### {{label:settings.providerAccount}} {#ai-task-provider}

The account whose model runs the tasks. If you delete or edit the account while a task is running, the task stops and fails.

### {{label:settings.model}} {#ai-task-model}

The model that runs the tasks.

If one reply from the model takes over 10 minutes, the task fails. On a local Ollama or OpenAI-compatible server, that limit is an hour. If the model sends nothing new for 3 minutes, the task also fails. The whole task, with all its steps, has to finish within 10 minutes, or within an hour on a local server.

### {{label:settings.conversationStyle}} {#ai-task-style}

How text results sound, with the same choices as [Agent Chat](guide:window.settingsChat#chat-style). Default: {{label:settings.styleDirect}}.

With {{label:settings.styleExplanatory}}, the explanation becomes part of the result. Automations that use the text get it too.

### {{label:settings.detailLevel}} {#ai-task-detail}

How much text results say. Default: {{label:settings.detailBalanced}}. Tasks that ask for structured data use their own format instead.

## {{label:settings.aiDecisionsHeading}} {#ai-decisions}

Gives Home Assistant a second entity, Phoenix MCP Decisions, for the Evaluate action. Automations and scripts use it to ask yes-or-no, choice, and rating questions about text or data they pass in. Your decision provider answers, and each answer comes with probabilities.

After each answer, the entity's `answering_model` attribute names the model that gave it, such as `jev-1.13.0`. An automation that compares probabilities with a threshold can check it, since `jev-latest` moves to each new JEV release.

You'll find these settings at the end of the {{label:settings.aiTaskCard}} tab. They appear only on Home Assistant 2026.11 or later, and only while a decision provider is in use. To add or choose one, go to [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider).

Phoenix sends the questions and the data passed in to your decision provider, and each request counts toward your [request limit](guide:window.settingsProviders#decision-request-limit). An automation that acts on an answer runs as Home Assistant, outside Phoenix's checks.

A person who starts an Evaluate action needs control of the Decisions entity, even when the action names no entity. An automation no person started doesn't. Each call and refusal goes in the [audit log](guide:topic.logRecords#audit-entries).

### {{label:settings.aiDecisionsEnableLabel}} {#ai-decisions-enable}

Turns the entity on. Off by default. The entity exists only while this is on and an access key is chosen.

Revoking the access key or removing the decision provider turns this off and removes the entity. Any changes you made to it in Home Assistant are lost.

### {{label:settings.aiDecisionsDefaultLabel}} {#ai-decisions-default}

Makes this entity the default in Home Assistant for Evaluate actions that name no entity. It replaces any current default straight away. Turning it off leaves Home Assistant with no default.

### {{label:settings.accessKey}} {#ai-decisions-access-key}

The access key that lets Evaluate actions run. It's separate from the AI Task's key. It must be active and have {{label:caps.cap_service_response.label}} set to {{label:caps.modeAllow}}. A pass-through key counts as having that setting, unless the capability is set to {{label:caps.modeConfirm}}.

Entity permissions and MESA don't apply here: the action has no target entity and changes nothing.

### {{label:routingStats.aiTaskTitle}} {#ai-decisions-statistics}

**{{label:routingStats.aiTaskShow}}** opens the Evaluate counts in their own window. [Evaluate](guide:topic.routingStatistics#evaluate) explains what each count means.

## {{label:settings.assistCard}} {#assist-tool-provider}

Lends Phoenix's tools to a model that runs elsewhere, such as a conversation agent whose AI tools setting is Phoenix MCP (scoped). Don't select any other API there. Otherwise, the model gets tools outside Phoenix's checks. Phoenix runs no model of its own here.

### {{label:settings.assistBoundAccessKey}} {#assist-access-key}

The access key whose tools the other model gets. With **{{label:settings.assistNotBound}}** (default), the model gets no tools. The same happens while the {{label:settings.killSwitchCard}} is on.

Changing the key refuses tool calls from earlier turns, so a conversation can't keep the old key's rights. Home Assistant's MCP Server uses the same key, without the key's rate limit.

Related: [Through Home Assistant's MCP Server](guide:topic.connecting#ha-mcp-server)
