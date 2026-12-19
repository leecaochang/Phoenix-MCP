---
{ "id": "window.settingsHome", "title": "{{label:workspace.homeAssistant}}", "parent": "workspace.settings", "order": 3, "keywords": ["voice", "Assist", "assistant"], "sectionKeywords": { "ai-decisions": ["evaluate", "ai_task.evaluate"], "voice-agent": ["conversation agent", "pipeline"], "voice-assistant": ["pipeline"], "ai-task": ["generate data", "ai_task.generate_data", "AI Task"], "ai-task-pictures": ["attachments", "picture", "camera", "snapshot", "vision"], "ai-image": ["generate image", "ai_task.generate_image", "picture", "image model", "OpenAI", "Gemini", "Grok", "OpenRouter"], "assist-tool-provider": ["LLM API", "AI tools", "Control Home Assistant"] }, "covers": ["frontend_src/components/VoiceAgentSettings.tsx", "frontend_src/components/AiTaskSettings.tsx", "frontend_src/components/AiImageSettings.tsx", "frontend_src/utils/access_key_list.ts", "frontend_src/components/AiTaskDecisionsSection.tsx", "custom_components/phoenix_mcp/routing/decision_evaluation.py", "frontend_src/components/AssistBridgeSettings.tsx"] }
---
Connect Phoenix to Home Assistant's own AI features. Each tab sets up one feature. In each one, an access key decides what Phoenix can do.

- {{label:settings.voiceCard}}: Phoenix answers Home Assistant's voice and Assist conversations, using your account and model.
- {{label:settings.aiTaskCard}}: Phoenix runs Home Assistant's data generation tasks, using your account and model.
- {{label:settings.aiImageCard}}: Phoenix makes pictures for Home Assistant's image generation tasks, using your account's image model.
- {{label:settings.aiDecisionsHeading}}: automations and scripts ask yes-or-no, choice, and rating questions, and your decision provider answers.
- {{label:settings.assistCard}}: another integration's model uses Phoenix's tools. Phoenix runs no model of its own.

Related: [Which one to use](guide:topic.homeAssistantFeatures)

## {{label:settings.voiceCard}} {#voice-agent}

Makes Phoenix a Home Assistant conversation agent: an entity named Phoenix MCP. The entity exists only while the {{label:settings.voiceCard}} is enabled and you've set the access key, account, and model.

If you disable the agent or clear the access key, account, or model, Phoenix removes the entity. You lose any changes you made to it in Home Assistant.

If Phoenix asks which device you meant, or your AI model's reply ends with a question, a voice satellite keeps listening, so you answer without the wake word. If a request waits for approval, the satellite doesn't keep listening.

### {{label:settings.voiceEnableLabel}} {#voice-enable}

Adds the agent to Home Assistant. Off by default. Disabling it also removes the voice assistant Phoenix created, unless it's Home Assistant's only one. To keep the agent and remove only the assistant, disable **{{label:settings.voiceAssistSetup}}** instead.

While the {{label:settings.killSwitchCard}} is on, Phoenix keeps the agent, but it only replies that it's unavailable.

### {{label:settings.voiceAssistSetup}} {#voice-assistant}

Creates a voice assistant named Phoenix MCP that uses this agent and Home Assistant's default speech-to-text and text-to-speech. This switch is available once the agent is fully set up.

Disabling it removes the assistant. Home Assistant always keeps at least one assistant. If Phoenix's assistant is the only one, it stays, but Phoenix stops managing it.

If you clear the access key, account, or model, Phoenix also removes its assistant. Revoking the key does the same. If that assistant is the only one, Home Assistant keeps it, and Phoenix shows no notice. After you add another assistant, remove this one in Home Assistant.

### {{label:settings.voicePreferredLabel}} {#voice-preferred}

Makes Phoenix's assistant the one Home Assistant uses by default. Disabling it hands that role to the first assistant in Home Assistant's list, which might not be the one you used before.

### {{label:settings.accessKey}} {#voice-access-key}

The access key that decides what the agent can do. The list shows only active keys and updates when you create or revoke a key. If the selected key is revoked or expires, Phoenix clears the selection.

Selecting another key, or disabling the agent, also stops a conversation still running with the old key.

With a {{label:personas.home_companion.label}} key, the companion handles conversations, and Phoenix hides {{label:routing.enableVoice}}.

### {{label:settings.providerAccount}} {#voice-provider}

The account whose model answers. Decision provider accounts aren't listed. Add an account in [{{label:workspace.aiProviders}}](guide:window.settingsProviders) first.

If you delete or edit the account while the agent is answering, the agent stops and says the model could not answer.

### {{label:settings.model}} {#voice-model}

The model that answers. Select the account first. If the provider retires the model, Phoenix switches to its [successor](guide:window.settingsProviders#change-model), if there is one.

Related: [Time limits](guide:topic.homeAssistantFeatures#time-limits)

### {{label:routing.enableVoice}} {#voice-commands}

Carries out simple commands without your AI model, as in {{label:agentchat.title}}. Off by default.

Related: [How a command is routed](guide:topic.commandRouting)

### {{label:settings.conversationStyle}} {#voice-style}

How replies sound, with the same choices as [{{label:agentchat.title}}](guide:window.settingsChat#chat-style). Default: {{label:settings.styleDirect}}.

With {{label:settings.styleExplanatory}}, every spoken reply ends with an explanation, so replies take longer to hear.

### {{label:settings.detailLevel}} {#voice-detail}

Sets how detailed replies are, with the same choices as [{{label:shell.agentChat}}](guide:window.settingsChat#chat-detail). Default: {{label:settings.detailConcise}}.

### {{label:settings.homeFocused}} {#voice-home-focused}

Asks the model to stick to your home and decline other subjects, as in [{{label:shell.agentChat}}](guide:window.settingsChat#chat-home-focused). Off by default. Don't rely on it for security, since the model can ignore it.

### {{label:routingStats.title}} {#voice-statistics}

**{{label:routingStats.show}}** opens a window that counts how voice commands were handled.

Related: [Reading the statistics](guide:topic.routingStatistics)

## {{label:settings.aiTaskCard}} {#ai-task}

Gives Home Assistant an entity named Phoenix MCP Data Generation, which automations and scripts use to generate text or data. Home Assistant lists it under **Data generation tasks**. It acts for the household, within its access key. If Home Assistant says who started a task, the task has only that person's rights.

### {{label:settings.aiTaskEnableLabel}} {#ai-task-enable}

Adds the entity to Home Assistant. Off by default. The entity exists only while the access key, account, and model are all set.

If you clear any of them, Phoenix removes the entity, and any changes you made to it in Home Assistant are lost.

### {{label:settings.aiTaskDefaultLabel}} {#ai-task-default}

Makes Phoenix's entity Home Assistant's default for data generation tasks. This replaces any current default straight away, without asking. Phoenix shows a message that names the default it replaced.

Disabling it leaves Home Assistant with no default. The previous default isn't restored.

### {{label:settings.accessKey}} {#ai-task-access-key}

The access key that decides what these tasks can do and which pictures they can use. It works the same as the [{{label:settings.voiceCard}} key](guide:#voice-access-key).

### {{label:settings.providerAccount}} {#ai-task-provider}

The account whose model runs the tasks. If you delete or edit the account while a task is running, the task stops and fails.

### {{label:settings.model}} {#ai-task-model}

The model that runs the tasks.

Related: [Time limits](guide:topic.homeAssistantFeatures#time-limits)

### {{label:settings.conversationStyle}} {#ai-task-style}

How text results sound, with the same choices as [{{label:agentchat.title}}](guide:window.settingsChat#chat-style). Default: {{label:settings.styleDirect}}.

With {{label:settings.styleExplanatory}}, the explanation becomes part of the result. Automations that use the text get it too.

### {{label:settings.detailLevel}} {#ai-task-detail}

How much text results say. Default: {{label:settings.detailBalanced}}. Tasks that ask for structured data use their own format instead.

### Pictures {#ai-task-pictures}

A task can include pictures, such as a camera snapshot, once Phoenix knows the [model](guide:#ai-task-model) can see images. [{{label:settings.accountCheckOptions}}](guide:window.settingsProviders#check-options) finds that out. Until then, Home Assistant refuses a task with pictures.

Each picture must be a camera or image entity the access key can read, with {{label:caps.cap_camera_read.label}} set to {{label:caps.modeAllow}}. A picture the same key recently made with `ai_task.generate_image` works too.

Related: [Pictures a task sends](guide:topic.homeAssistantPictures#source-pictures)

## {{label:settings.aiImageCard}} {#ai-image}

Gives Home Assistant an entity named Phoenix MCP Image Generation, which automations and scripts use to make pictures. Home Assistant lists it under **Image generation tasks** and saves each picture in its media.

The task sends your instructions and any source pictures to the account's image model, which returns one picture.

Related: [Image generation tasks](guide:topic.homeAssistantPictures#image-tasks)

### {{label:settings.aiImageEnableLabel}} {#ai-image-enable}

Adds the entity to Home Assistant. Off by default. The entity exists only while the access key, account, and model are all set.

If you clear any of them, or revoke the key, Phoenix removes the entity, and any changes you made to it in Home Assistant are lost. While the {{label:settings.killSwitchCard}} is on, the entity is unavailable.

### {{label:settings.aiImageDefaultLabel}} {#ai-image-default}

Makes Phoenix's entity Home Assistant's default for image generation tasks. This replaces any current default straight away. Disabling it leaves Home Assistant with no default.

### {{label:settings.accessKey}} {#ai-image-access-key}

The key whose permissions image tasks use, including the cameras and images they can send as source pictures. If you revoke the key or it expires, image tasks stop.

### {{label:settings.providerAccount}} {#ai-image-provider}

An OpenAI, Google Gemini, xAI Grok, Meta, MiniMax, Qwen, OpenCode Console, or OpenRouter account. Phoenix calls that provider's image API, and the provider bills you for the pictures it makes. If you delete or edit the account while the model is making a picture, the task fails.

The list leaves out accounts on endpoints with no image API.

Related: [Image providers and models](guide:topic.homeAssistantPictures#image-models)

### {{label:settings.model}} {#ai-image-model}

The model that makes the pictures, from the account's own list.

Related: [Image providers and models](guide:topic.homeAssistantPictures#image-models), [Time limits](guide:topic.homeAssistantFeatures#time-limits)

## {{label:settings.aiDecisionsHeading}} {#ai-decisions}

Gives Home Assistant an entity named Phoenix MCP Decisions, for the Evaluate action. Automations and scripts use it to ask yes-or-no, choice, and rating questions about text or data they pass in. Your decision provider answers, and each answer comes with probabilities.

After each answer, the entity's `answering_model` attribute names the model that gave it, such as `jev-1.14.0`. An automation that compares probabilities with a threshold can check it, since `jev-latest` moves to each new JEV release.

These settings need a decision provider. To add or choose one, go to [{{label:workspace.aiProviders}}](guide:window.settingsProviders#decision-provider).

Phoenix sends the questions and the data passed in to your decision provider, and each request counts toward your [request limit](guide:window.settingsProviders#decision-request-limit). An automation that acts on an answer runs as Home Assistant, outside Phoenix's checks.

A person who starts an Evaluate action needs control of the Decisions entity, even when the action names no entity. An automation no person started doesn't. Each call and refusal goes in the [audit log](guide:topic.logRecords#audit-entries).

### {{label:settings.aiDecisionsEnableLabel}} {#ai-decisions-enable}

Adds the entity to Home Assistant. Off by default. The entity exists only while this is on and an access key is chosen.

Revoking the access key or removing the decision provider disables this and removes the entity. Any changes you made to it in Home Assistant are lost.

### {{label:settings.aiDecisionsDefaultLabel}} {#ai-decisions-default}

Makes this entity the default in Home Assistant for Evaluate actions that name no entity. It replaces any current default straight away. Disabling it leaves Home Assistant with no default.

### {{label:settings.accessKey}} {#ai-decisions-access-key}

The access key that lets Evaluate actions run. It's separate from the {{label:settings.aiTaskCard}} key. It must be active and have {{label:caps.cap_service_response.label}} set to {{label:caps.modeAllow}}. A pass-through key counts as having that setting.

This key's entity permissions don't apply to Evaluate actions, and neither do guardrails, because the action reads and changes nothing in your home.

### {{label:routingStats.aiTaskTitle}} {#ai-decisions-statistics}

**{{label:routingStats.aiTaskShow}}** opens the Evaluate counts in their own window. [Evaluate](guide:topic.routingStatistics#evaluate) explains what each count means.

## {{label:settings.assistCard}} {#assist-tool-provider}

Lends Phoenix's tools to a model that runs elsewhere, such as a conversation agent whose **AI tools** setting is **Phoenix MCP (scoped)**. Don't select another option there, or the model gets tools outside Phoenix's checks. Phoenix runs no model of its own here.

### {{label:settings.assistBoundAccessKey}} {#assist-access-key}

The access key whose tools the other model gets. With **{{label:settings.assistNotBound}}** (default), the model gets no tools. The same happens while the {{label:settings.killSwitchCard}} is on.

If you change the key, Phoenix refuses tool calls from earlier turns, so a conversation can't keep the old key's rights.

Home Assistant's Model Context Protocol integration also uses this key, but the key's rate limit doesn't apply to that integration.

Related: [Through Home Assistant's Model Context Protocol integration](guide:topic.connecting#ha-mcp-server)
