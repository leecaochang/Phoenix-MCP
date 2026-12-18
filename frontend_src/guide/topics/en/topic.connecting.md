---
{"id": "topic.connecting", "title": "Connecting External Apps", "parent": "topic.about", "order": 20, "keywords": ["MCP client", "connect", "setup", "external agent", "remote"], "sectionKeywords": {"methods": ["OAuth", "access key", "which method", "header"], "commands": ["Claude Code", "Gemini CLI", "Antigravity", "Codex", "Grok Build", "Cursor", "DeepSeek Harness", "snippet", "command"], "credentials": ["secret", "leak", "protect", "bearer"], "several-keys": ["profiles", "more than one key", "server name"], "connection": ["URL", "endpoint", "Streamable HTTP", "SSE", "protocol", "session"], "reconnect": ["tools changed", "refresh tools"], "primer": ["instructions", "notes", "skill", "SKILL.md"], "oauth": ["OAuth", "ChatGPT", "Claude", "custom connector", "phone app", "hosted", "sign in"], "oauth-approve": ["approve", "deny", "sign-in request", "consent"], "ha-mcp-server": ["Home Assistant MCP Server", "/api/mcp", "Home Assistant API", "Device control"], "problems": ["401", "403", "429", "503", "unauthorized", "forbidden", "troubleshooting"], "remote": ["remote access", "Nabu Casa", "outside the home", "away from home", "VPN", "Tailscale", "reverse proxy", "https"]}, "covers": ["frontend_src/components/ConnectInstructions.tsx", "frontend_src/wizard_helpers.ts", "custom_components/phoenix_mcp/mcp_transport.py", "custom_components/phoenix_mcp/helpers.py", "custom_components/phoenix_mcp/skill_view.py", "custom_components/phoenix_mcp/assist_api.py", "frontend_src/components/OAuthRequestDialog.tsx", "custom_components/phoenix_mcp/net_guard.py"]}
---
An external app, such as a coding assistant or a desktop chat app, connects to Phoenix with one access key. The app's own model does the thinking. Phoenix decides what it can do. Apps that take only a server address [sign in with OAuth](guide:#oauth) instead of sending the key.

## Two ways to connect {#methods}

The connect instructions start with a choice:

- **{{label:wizard.methodKey}}**: the app sends the access key with every request. Use it for coding assistants and other apps that let you set a header.
- **{{label:wizard.methodOAuth}}**: the app needs only the address, and you approve its sign-in in Phoenix. Use it for ChatGPT on the web, and for Claude on the web, desktop, and phone. You don't copy any secret.

If the key already allows OAuth sign-in, the instructions open on **{{label:wizard.methodOAuth}}**. Each method lists only the apps that support it.

## Getting the setup commands {#commands}

Phoenix shows the exact command or configuration for Claude Code, Gemini CLI, Antigravity CLI, Codex, Grok Build (formerly Cursor), and DeepSeek Harness. A general one covers any other MCP app. Claude Code is on the Claude tab, and Codex on the ChatGPT tab.

Codex ends a tool call at its own time limit, which can cut off a long ESPHome build or a wait for approval. The configuration file Phoenix shows raises that limit to 330 seconds. If you use the command or the app settings, add `tool_timeout_sec = 330` yourself, as the instructions say.

Under **{{label:wizard.methodOAuth}}**, Phoenix shows sign-in steps for Claude, ChatGPT, and VS Code. The Claude tab covers Claude Code too, and the ChatGPT tab covers the ChatGPT desktop app and the Codex CLI.

The instructions appear in three places:

- The **{{label:wizard.stepConnect}}** step of [{{label:accessKeys.setUpAgent}}](guide:wizard.connect)
- **{{label:accessKeys.postCreateConnectTitle}}**, right after you create a key
- **{{label:accessKeys.helpConnect}}**, after you rotate a key

The commands contain the key itself, which Phoenix shows only once. To see them again for an existing key, rotate it and update the app.

Each app's tab links to that app's own setup guide. After you set up an app, restart or reload it.

## Keeping the key safe {#credentials}

The access key works like a password for everything its permissions allow. Phoenix stores only a hash, so it can't show the key again.

Keep it out of shared files and chat logs. The setup commands for Claude Code, Gemini CLI, and Codex put the key on the command line. If others can read your shell history, clear it. If the key leaks, [rotate](guide:window.accessKeys#rotate) it: the old value stops working straight away.

## Using several keys {#several-keys}

Give each app or task its own key, with only the permissions it needs. Each key gets its own server name in the app, such as `phx-home`, so one app can hold several keys side by side.

Renaming a key keeps it working, but new setup commands use the new name.

## The connection {#connection}

Apps connect to your Home Assistant address followed by `/api/phoenix-mcp` and send the key as a bearer token. The setup commands use the URL your browser uses. If the app reaches Home Assistant another way, change the URL there.

Phoenix speaks MCP over Streamable HTTP. Older app settings that use the SSE transport won't connect. Long actions keep the connection alive with a message every 15 seconds.

## Apps that sign in with OAuth {#oauth}

ChatGPT can't send an access key, so it signs in with only a server address. Claude can send the key in a connector's request header, but signing in saves you copying a secret. Phoenix runs its own sign-in, separate from Home Assistant's.

1. In the connect instructions, select **{{label:wizard.methodOAuth}}**, or open the key's [{{label:workspace.keySettings}}](guide:window.keySettings#oauth-sign-in). Enable **{{label:oauth.switchLabel}}**.
2. Select your app's tab and follow its steps. The steps for every app use the address Phoenix shows. Leave any client ID and secret empty.
3. The app opens Home Assistant in your browser. Sign in as an administrator, then approve the request in Phoenix.

Claude, ChatGPT, and VS Code can sign in this way, including Claude Code and the Codex CLI 0.148 or later. Antigravity, Grok Build, Gemini CLI, and DeepSeek Harness can't. Give them the key instead.

VS Code's Local chat takes at most 128 tools in one request. If your key offers more, turn off some Phoenix tools in VS Code's tools picker.

The app then uses the key you approved it for, with the key's permissions, capabilities, approvals, and rate limit. Its requests show in the audit log under that key.

The app must reach Home Assistant over HTTPS from the internet, at the address Phoenix shows. A home network or VPN address won't work for hosted apps. If you use a reverse proxy or tunnel, set Home Assistant to trust it. Home Assistant then knows that requests arrived over HTTPS. Phoenix never allows sign-in over plain HTTP.

The app must discover the sign-in from the server address itself, as current MCP apps do. An app that supports only the older 2025-03-26 sign-in ends up at Home Assistant's own sign-in, and Phoenix refuses the token it gets there.

### Approving a sign-in {#oauth-approve}

First, the dialog shows the website that identifies the app, with the app's full ID address under it. Phoenix reads the app's description from that website. The dialog also shows the name the app gives itself and where it returns to. Check that these details match the app you're connecting.

From the list, select the key for the app. The list shows only keys that have OAuth on and a sign-in period open. Then select **{{label:oauth.approve}}**. Your browser returns to the app, which is now connected.

Select **{{label:oauth.deny}}** for a sign-in you didn't start. Phoenix refuses apps it can't verify. It fetches an app's description only from public internet addresses.

Only a Home Assistant administrator can approve a sign-in. The app gets the key's permissions, not the administrator's.

The dialog counts down the key's sign-in period. Only its buttons close it, because you can't bring back a dismissed request. If the countdown ends, start again from the app.

## Connecting from outside your home {#remote}

Phoenix has no remote service of its own. An app outside your home reaches Phoenix the way your browser does, through your Nabu Casa address, your own domain, or a VPN such as Tailscale. Change the URL in the setup commands to that address, followed by `/api/phoenix-mcp`.

Outside your home, use an HTTPS address, because the key travels with every request. A reverse proxy must pass the Authorization header through, allow long responses, and forward the original host and HTTPS scheme. Hosted apps connect from their provider's servers, so a home network or VPN address won't work for them.

## When the tools change {#reconnect}

Some apps read the list of tools only when they connect. After you change a key's capabilities or permissions, reconnect the app to see the new list.

Phoenix also warns the agent on its next call. If its tools changed, Phoenix tells it to ask you to reconnect. If only the actions that need approval changed, Phoenix tells it that its tools are the same.

Related: [Reconnecting an agent](guide:window.accessKeys#reconnect)

## What the agent is told {#primer}

When an app connects, Phoenix sends it short instructions for working safely. They cover how approvals and dry runs work, which actions need your approval, and the key's notes. A {{label:personas.home_companion.label}} key gets a shorter fixed version.

Phoenix also has a longer guide, the Phoenix MCP skill, which contains nothing about your home. Apps that support MCP skills, such as Claude and Claude Code, get it through the connection, trimmed to the tools the key can use. For other apps, or when the skill doesn't appear, see {{label:wizard.skillSectionTitle}} in the [connect instructions](guide:#commands) to install the whole guide.

Related: [Skill over MCP](guide:topic.agentEndpoints#skill-mcp)

## Through Home Assistant's Model Context Protocol integration {#ha-mcp-server}

Apps that sign in to Home Assistant itself can also reach Phoenix's tools through Home Assistant's Model Context Protocol integration. Those apps use the key bound to [{{label:settings.assistCard}}](guide:topic.homeAssistantFeatures#assist-tool-provider). For most apps, [OAuth sign-in](guide:#oauth) is simpler and limits each app to the key you approve for it.

Use `/api/mcp/phoenix_mcp`, which needs an administrator's sign-in.

`/api/mcp` follows the **Require an administrator account** option of the Model Context Protocol integration. It's on for new entries and off for older ones. While it's off, anyone signed in to Home Assistant can use `/api/mcp`. Someone who isn't an administrator gets only household tools, within their own Home Assistant rights.

On both routes, the key's rate limit doesn't apply, and the audit log shows the calls as Assist. The app gets Phoenix's instructions only if it asks for them.

If you use `/api/mcp`, check that integration's options. A new entry has **Expose all AI tools** turned on, so the app gets every set of AI tools in Home Assistant, including Phoenix's. Turn off **Expose all AI tools** and select **Phoenix MCP (scoped)** under **AI tools**.

The **Read-only** option limits an app on `/api/mcp` to tools marked read-only. The key's capabilities still apply. Home Assistant ignores these options on `/api/mcp/phoenix_mcp`, so there only the key's settings limit an app.

Only administrators can use the Home Assistant set of AI tools. It reaches any entity or action, templates, logs, and configuration. To keep an app within Phoenix's checks, select only **Phoenix MCP (scoped)**.

If you switch an app from the Home Assistant set of AI tools to Phoenix's, it sees Phoenix's tool names instead of Home Assistant's. Phoenix has no tools for setting up integrations or reading the full log.

On `/api/mcp`, tools from Home Assistant's other sets of AI tools don't pass through Phoenix. The key, approvals, guardrails, and the audit log don't cover them. When two sets use the same tool name, Home Assistant adds a prefix such as `phoenix-mcp__`.

## When it doesn't connect {#problems}

- "Unauthorized" (401): the key is wrong, revoked, or expired, or was sent in the URL instead of the Authorization header. For an app that signed in, the sign-in ended: approve it again.
- "Forbidden" (403): a web page tried to connect from another site. Desktop and command-line apps aren't affected.
- "Too many requests" (429): the key hit its rate limit, or has too many connections open at once. Wait, then try again from the app.
- "Unavailable" (503): the kill switch is on, or Phoenix is still starting.
