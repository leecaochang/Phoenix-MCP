
# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


**English** | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)


![Phoenix MCP at work](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP works differently from other Home Assistant MCP servers. Instead of starting with full access, it starts with none. You create an access key for each task, and the key can reach only the tools and entities you choose. To an agent, an entity it can't reach looks the same as one that doesn't exist.

An extra safety layer, [MESA](https://github.com/leecaochang/mesa-core), can make an entity confirm-only or off-limits whatever an access key allows. Agents never need a long-lived access token (LLAT), which would give them your full account access.

- Changes can be previewed and approved first, and most can be undone.
- Designed to minimize tool calls, so complex queries finish faster.
- Manage ESPHome, Zigbee, Matter, Z-Wave, and Music Assistant devices.
- Every operation is logged by default, and logs are presented in an easy-to-follow conversational format.
- Add your provider's API key and chat with your home inside Home Assistant. No external app needed.
- Connect your apps with OAuth sign-in or an access key. Phoenix shows the exact setup command for Claude Code, Codex, Cursor, and others.
- A decision provider lets a cloud or local model carry out simple commands, so your main AI model is used less.
- Plug into Home Assistant's own Voice Agent, data generation, image generation, Assist tool provider, and decision provider features, so they gain Phoenix's full security framework with the model of your choice.
- Perform a comprehensive Home Assistant health audit with the assistance of your AI model, and Phoenix will guide you to manage repairs yourself or via an agent.

Phoenix MCP runs entirely inside Home Assistant, with no separate service to deploy. It works with 26 API providers, including local servers such as Ollama, llama.cpp, and vLLM, and the panel is available in 16 languages.

A guided setup takes you from install to a working agent within minutes. Behind it are 184 tools for reading, controlling, and authoring your configuration. The panel uses a familiar windowed interface. Full documentation is built in.

## Screenshots

![Access Keys window with the Permissions Tree](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

In **Access Keys**, each agent gets its own key. Choose a **Persona**, then use the **Permissions Tree** to decide what it can reach, down to an individual entity.

![Approval request with a dashboard card preview](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

In **Approvals**, you preview a dashboard card before it is added. Here an agent asked to add one, and nothing changes until you choose **Approve**.

![Agent Chat open over a dashboard](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** is available everywhere within Home Assistant. Here it builds a card, then waits for your approval before it changes anything.

![Health Checkup scans your system for issues and helps you repair them](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**Health** asks your AI model, local or cloud, to review your installation and suggest improvements.

## Documentation

An interactive guide is built in: open the **Phoenix MCP** panel and choose **Guide** from the **Help** menu. It explains every window and setting, permissions, capabilities, and security. As you work, the Guide follows what you have selected, and is fully searchable.

<!-- ha-marketplace:exclude-start -->

## Requirements

- Home Assistant 2026.7.0 or later.

## Installation

Select this button to open Phoenix MCP in your Home Assistant:

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

Or install it yourself.

**Home Assistant 2026.11 or later**

1. Go to **Settings > Marketplace**, select **Browse**, and search for `Phoenix MCP`.
2. Open Phoenix MCP and select **Install**. Restart Home Assistant only if it asks you to.

**Home Assistant 2026.7 to 2026.10**

1. Open HACS and search for `Phoenix MCP`.
2. Open Phoenix MCP and select **Download**.
3. Restart Home Assistant.

**Manual installation**

1. Copy the `custom_components/phoenix_mcp` folder into the `custom_components` folder of your Home Assistant configuration directory.
2. Restart Home Assistant.
<!-- ha-marketplace:exclude-end -->

## Getting Started

After installation, select this button to add Phoenix MCP to Home Assistant:

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

Or go to **Settings > Devices & services > Add integration** and search for **Phoenix MCP**. Complete the one-step setup, then open the **Phoenix MCP** panel in your sidebar and choose **Set Up an Agent**. A wizard walks you through creating an access key, choosing what it can do, and connecting Agent Chat or an external app.

## Issues and Feedback

Report issues at [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues).

<!-- ha-marketplace:exclude-start -->
## Future Support Notice

Phoenix MCP v2.3.0 is the last version that supports Home Assistant 2026.7 to 2026.10. The next version of Phoenix will require Home Assistant 2026.11.0 or later.

- **On Home Assistant 2026.11 or later:** you do not need to do anything.
- **On Home Assistant 2026.7 to 2026.10:** you can keep running 2.3.x, but to keep getting Phoenix MCP updates and security fixes, update Home Assistant to 2026.11 or later.
<!-- ha-marketplace:exclude-end -->
