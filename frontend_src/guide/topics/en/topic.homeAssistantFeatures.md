---
{ "id": "topic.homeAssistantFeatures", "title": "Voice Agent, Data Generation, or Assist Tool Provider", "parent": "window.settingsHome", "order": 2, "keywords": ["conversation agent", "LLM API", "AI tools", "Control Home Assistant", "Device control", "which model"], "sectionKeywords": { "time-limits": ["timeout", "time out", "slow", "local server"] }, "covers": ["custom_components/phoenix_mcp/voice_agent.py", "custom_components/phoenix_mcp/conversation.py", "custom_components/phoenix_mcp/ai_task.py", "custom_components/phoenix_mcp/assist_api.py", "custom_components/phoenix_mcp/assist_gemini.py"] }
---
Phoenix can work with Home Assistant's AI features in three ways. The difference is whose model answers, and what the access key controls.

## {{label:settings.voiceCard}} {#voice-agent}

Phoenix answers Home Assistant conversations itself, with your account and model. What it can do is limited by its access key, and by the permissions of the person speaking.

If you want Phoenix's own model and tools behind voice and Assist, use the {{label:settings.voiceCard}}.

A reply stops at 8,000 characters and says it was cut. Assist shows the same text.

In the {{label:settings.voiceCard}} and {{label:settings.aiTaskCard}}, a model reply that asks for more than 64 actions runs none of them.

## {{label:settings.aiTaskCard}} {#ai-task}

Phoenix runs Home Assistant's data generation tasks for automations and scripts, with your account and model. It acts for the household, within its access key. If Home Assistant says who started a task, the task has only that person's rights.

That person needs control of the Phoenix MCP Data Generation entity, even when the task names no entity. An automation that no person started doesn't need that control.

Phoenix can also use your decision provider to answer Home Assistant's Evaluate action for automations and scripts.

Related: [Decisions](guide:window.settingsHome#ai-decisions)

## Time limits {#time-limits}

The {{label:settings.voiceCard}} waits up to 30 seconds for the model to start answering. A local Ollama or OpenAI-compatible server gets up to 15 minutes to start answering, because it might need to load the model first. After that, the {{label:settings.voiceCard}} waits up to 3 minutes for anything new.

Each {{label:settings.voiceCard}} reply can take up to 10 minutes, or up to an hour on a local server. The whole answer, with all its steps, has the same limit.

If the {{label:settings.aiTaskCard}} model sends nothing new for 3 minutes, the task fails. It also fails if one reply, or the whole task with all its steps, takes over 10 minutes. On a local Ollama or OpenAI-compatible server, that limit is an hour, and the model has up to 15 minutes to start answering.

If the {{label:settings.aiImageCard}} model sends no picture within 5 minutes, the task fails.

## {{label:settings.assistCard}} {#assist-tool-provider}

Another integration's model answers, and Phoenix only lends it tools. The bound access key decides which tools that model gets, and the Home Assistant user who asked limits them further. Phoenix runs no model here, and uses none of your credit.

To let a conversation agent you already use reach your home through Phoenix's controls, use the {{label:settings.assistCard}}.

In that agent's **AI tools** setting, select **Phoenix MCP (scoped)** and nothing else.

Home Assistant's own **Device control** and **Home Assistant** options don't pass through Phoenix. If you select them as well, they give the model tools that bypass the key, approvals, guardrails, and the audit log. The **Home Assistant** option reaches the most: every entity and action, templates, logs, and configuration.

Home Assistant can't pass a picture from a camera or image entity to the agent's model. Phoenix tells the model that the picture never reached it.

If the key can run `ai_task.generate_data` on an AI Task entity that takes attachments, Phoenix also suggests that action to the agent's model. For Phoenix to suggest it, the key also needs [{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response) set to **{{label:caps.modeAllow}}**.

The AI Task entity's model describes the picture, so the picture goes to that model's provider. Phoenix asks the agent's model to tell the person that another model wrote the description.

A conversation keeps the tools it started with, so a tool you add needs a new conversation. If you change the key's guidance or permissions, the change reaches the model with its next tool call. If the model calls a tool it has lost, Phoenix refuses it straight away.

Related: [{{label:workspace.homeAssistant}}](guide:window.settingsHome)
