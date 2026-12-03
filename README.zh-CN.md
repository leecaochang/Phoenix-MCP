# Phoenix MCP

[![HACS](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hacs.yml)
[![Hassfest](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/hassfest.yml)
[![Tests](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml/badge.svg)](https://github.com/leecaochang/Phoenix-MCP/actions/workflows/tests.yml)
[![HACS Default](https://img.shields.io/badge/HACS-Default-41BDF5.svg)](https://hacs.xyz)
[![Home Assistant](https://img.shields.io/badge/Home%20Assistant-2026.7%2B-41BDF5?logo=home-assistant&logoColor=white)](https://www.home-assistant.io)


[English](README.md) | [Español](README.es.md) | [Français](README.fr.md) | [Italiano](README.it.md) | [Deutsch](README.de.md) | [Nederlands](README.nl.md) | [Polski](README.pl.md) | **简体中文** | [繁體中文](README.zh-Hant.md) | [日本語](README.ja.md) | [한국어](README.ko.md) | [Русский](README.ru.md) | [Svenska](README.sv.md) | [Dansk](README.da.md) | [Norsk Bokmål](README.nb.md) | [Suomi](README.fi.md)

![Phoenix MCP 实际运行效果](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/00-phoenix-at-work.gif)

Phoenix MCP 与其他适用于 Home Assistant 的 MCP 服务器不同。它不是一开始就拥有完全访问权限，而是一开始没有任何访问权限。您为每项任务创建一个访问密钥，该密钥只能访问您选择的工具和实体。对智能体来说，它无法访问的实体看起来与不存在的实体没有区别。

额外的安全层（[MESA](https://github.com/leecaochang/mesa-core)）可以让实体必须经您确认才能操作，或完全禁止操作，无论访问密钥允许什么。智能体永远不需要长期访问令牌（LLAT），因为它会让智能体获得您账户的完全访问权限。

- 更改可以先预览并批准，大多数还可以撤销。
- 经过专门设计，尽量减少工具调用，因此复杂的查询完成得更快。
- 管理 ESPHome、Zigbee、Matter、Z-Wave 和 Music Assistant 设备。
- 默认记录每一次操作，日志以易于理解的对话形式呈现。
- 添加您的提供商的 API 密钥，即可在 Home Assistant 内与您的家聊天，无需外部应用。
- 通过 OAuth 登录或访问密钥连接您的应用。Phoenix 会显示适用于 Claude Code、Codex、Cursor 等的确切设置命令。
- 决策提供商让云端或本地模型执行简单的命令，从而减少对主 AI 模型的使用。
- 接入 Home Assistant 自带的语音智能体、数据生成、图像生成、Assist 工具提供商和决策提供商功能，让它们借助您所选的模型获得 Phoenix 完整的安全框架。
- 借助您的 AI 模型对 Home Assistant 进行全面的健康检查，Phoenix 会引导您自己或通过智能体完成修复。

Phoenix MCP 完全在 Home Assistant 内运行，无需部署单独的服务。它支持 26 个 API 提供商，包括 Ollama、llama.cpp 和 vLLM 等本地服务器，面板提供 16 种语言。

引导式设置让您在几分钟内从安装到获得可用的智能体。其背后是 184 个用于读取、控制和编写您的配置的工具。面板采用熟悉的窗口式界面。完整文档已内置。

<!-- readme-i18n:locale-only:start -->

Phoenix MCP 脱胎于一个被弃置的开源项目，它的名字也由此而来。我最初只是把界面翻译成中文，后来又修复了大量 bug。目前项目的运行状态非常良好。

需要说明的是，我在开发中借助了大语言模型（LLM）。我目前的职业是高级软件工程师，所有由 LLM 生成的代码都经过我本人的人工审阅和冒烟测试。

使用手册已全部翻译成简体中文，可以在面板的**帮助**菜单中选择**指南**查看。

我打算长期维护这个项目，也有不少新功能的构想。欢迎提交新的想法或 issue，我会尽快回复。

<!-- readme-i18n:locale-only:end -->

## 屏幕截图

![访问密钥窗口和权限树](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/01-access-keys.png)

在**访问密钥**中，每个智能体都有自己的密钥。选择一个**角色**，然后在**权限树**中决定它能访问什么，可以细化到单个实体。

![审批请求和仪表盘卡片预览](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/02-approvals.png)

在**审批**中，您会在仪表盘卡片添加之前看到它的预览。这里智能体请求添加一张卡片，在您选择**批准**之前不会发生任何变更。

![在仪表盘上方打开的 Agent Chat](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/03-agent-chat.png)

**Agent Chat** 在 Home Assistant 中随处可用。这里它创建了一张卡片，并在做出任何更改之前等待您的批准。

![健康检查会扫描您的系统以发现问题，并帮助您修复](https://raw.githubusercontent.com/leecaochang/Phoenix-MCP/main/screenshots/04-health.png)

**健康检查**会请您的 AI 模型（本地或云端）审查您的安装并提出改进建议。

## 文档

内置了交互式指南：打开 **Phoenix MCP** 面板，从**帮助**菜单中选择**指南**。它介绍每个窗口和设置、权限、功能和安全。您工作时，指南会跟随您的选择，并且支持完整搜索。

<!-- ha-marketplace:exclude-start -->

## 要求

- Home Assistant 2026.7.0 或更高版本。

## 安装

选择此按钮，在您的 Home Assistant 中打开 Phoenix MCP：

[![Open Phoenix MCP in your Home Assistant](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=leecaochang&repository=Phoenix-MCP&category=integration)

或者自行安装。

**Home Assistant 2026.11 或更高版本**

1. 前往 **设置 > 市场**，选择 **浏览**，然后搜索 `Phoenix MCP`。
2. 打开 Phoenix MCP，选择 **安装**。仅在 Home Assistant 要求时才需要重新启动。

**Home Assistant 2026.7 至 2026.10**

1. 打开 HACS，搜索 `Phoenix MCP`。
2. 打开 Phoenix MCP，选择 **下载**。
3. 重新启动 Home Assistant。

**手动安装**

1. 将 `custom_components/phoenix_mcp` 文件夹复制到 Home Assistant 配置目录下的 `custom_components` 文件夹中。
2. 重新启动 Home Assistant。
<!-- ha-marketplace:exclude-end -->

## 开始使用

安装完成后，选择此按钮将 Phoenix MCP 添加到 Home Assistant：

[![Add Phoenix MCP to your Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=phoenix_mcp)

或者前往**设置 > 设备与服务 > 添加集成**，搜索 **Phoenix MCP**。完成这个单步骤设置，然后打开侧边栏中的 **Phoenix MCP** 面板并选择**设置智能体**。向导会引导您创建访问密钥、选择它可以做什么，并连接 Agent Chat 或外部应用。

## 问题与反馈

请在 [github.com/leecaochang/Phoenix-MCP/issues](https://github.com/leecaochang/Phoenix-MCP/issues) 报告问题。

<!-- ha-marketplace:exclude-start -->
## 未来支持说明

Phoenix MCP v2.3.0 是最后一个支持 Home Assistant 2026.7 至 2026.10 的版本。下一个 Phoenix 版本将要求 Home Assistant 2026.11.0 或更高版本。

- **在 Home Assistant 2026.11 或更高版本上：** 您无需执行任何操作。
- **在 Home Assistant 2026.7 至 2026.10 上：** 您可以继续使用 2.3.x，但要继续获得 Phoenix MCP 的更新和安全修复，请将 Home Assistant 更新到 2026.11 或更高版本。
<!-- ha-marketplace:exclude-end -->
