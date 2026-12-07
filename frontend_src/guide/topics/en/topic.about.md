---
{ "id": "topic.about", "title": "About Phoenix MCP", "order": 1, "keywords": ["introduction", "overview", "what is", "getting started", "MCP"], "sectionKeywords": { "ways": ["agent chat", "external app", "Claude", "ChatGPT", "client"], "checks": ["capabilities", "permissions", "MESA", "approvals", "layers"], "token": ["long-lived access token", "LLAT", "token"], "start": ["wizard", "set up an agent", "first steps"] }, "covers": ["custom_components/phoenix_mcp/catalog_text.py", "custom_components/phoenix_mcp/tool_dispatch.py", "custom_components/phoenix_mcp/mcp_transport.py", "custom_components/phoenix_mcp/tool_defs.py"] }
---
Phoenix MCP lets AI agents work with your Home Assistant, safely. Each agent gets its own access key, and you decide what that key can see and do.

## Three ways to use it {#ways}

- {{label:agentchat.title}}: chat with an AI model right inside Home Assistant. Add an account with an AI provider, and Phoenix runs the agent for you.
- An external app: connect an MCP client, such as a desktop assistant or a coding tool, with an access key. The app's own model does the thinking.
- Home Assistant's own assistants: Phoenix can answer as a voice agent, run {{label:settings.aiTaskCard}} and {{label:settings.aiImageCard}} tasks, or lend its tools to another assistant.

Whichever you use, the same checks apply. The audit log records what each agent does, except what your [logging settings](guide:window.settingsLogs#audit-log) leave out.

Related: [{{label:agentchat.title}}](guide:window.agentChat), [Connecting External Apps](guide:topic.connecting), [Voice Agent, Data Generation, or Assist Tool Provider](guide:topic.homeAssistantFeatures)

## The checks {#checks}

1. Capabilities: the kinds of things the key can do, such as control devices or edit automations. Each is {{label:caps.modeDeny}}, {{label:caps.modeAllow}}, or {{label:caps.modeConfirm}}.
2. Permissions: which areas, devices, and entities the key can see and change.
3. MESA: for each device, whether agents can act on it, must ask you first, or must leave it alone. By default it mostly warns. [{{label:settings.mesaModeEnforced}}](guide:window.settingsSafety#mesa-mode) blocks prohibited actions and holds some for approval, though MESA [doesn't cover every action](guide:topic.mesaCoverage#coverage).
4. Approvals: a change under a capability set to {{label:caps.modeConfirm}}, or one MESA holds for you, waits until you approve it.

Related: [What Agents Can Do](guide:topic.tools), [Security](guide:topic.security), [Running Phoenix](guide:topic.running), [Admin API](guide:topic.adminApi), [{{label:accessKeys.cardCapabilities}}](guide:window.capabilities), [How a permission is decided](guide:topic.permissionResolution), [How MESA Decides](guide:topic.mesaRules), [How an approval works](guide:topic.approvalLifecycle)

## Why not a long-lived access token {#token}

A Home Assistant long-lived access token has your user's full access across all of Home Assistant's interfaces. Anything holding it can do what you can.

An access key works only with Phoenix. It has its own permissions, an optional expiry, and a rate limit, and you can revoke it without touching your own login. Phoenix's connection for apps doesn't accept Home Assistant tokens.

## Where to start {#start}

In the {{label:shell.tabAccessKeys}} workspace, select **{{label:accessKeys.setUpAgent}}**. The setup walks you through creating a key, setting its permissions, connecting {{label:agentchat.title}} or an external app, and testing the connection.

Related: [How your agent connects](guide:wizard.choose), [Installing Phoenix MCP](guide:topic.install)
