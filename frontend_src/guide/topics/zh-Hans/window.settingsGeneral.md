---
{ "id": "window.settingsGeneral", "title": "{{label:workspace.general}}", "parent": "workspace.settings", "order": 7, "sectionKeywords": { "hide-empty-my": ["工具栏", "我的工作区", "空"], "language": ["翻译", "区域设置"], "theme": ["深色模式", "浅色模式"], "color-theme": ["颜色", "调色板", "外观", "Spartan", "Wayfinding", "Framed", "Mist", "Office", "Aubergine", "Autumn"], "presets": ["预设"], "inject": ["护栏按钮", "菱形", "星形"], "about": ["版本", "发行版", "Pro"] } }
---
选择面板的语言和主题，启用或禁用可选功能，并查看您的版本。

## {{label:settings.languageLabel}} {#language}

面板的语言。**{{label:settings.languageAuto}}** 使用您的 Home Assistant 个人资料语言；如果 Phoenix 不支持该语言，则使用英文。每种语言都以自己的名称列出。

此选择仅对当前浏览器有效，并会立即更改面板和 {{label:agentchat.title}}。

## {{label:settings.themeLabel}} {#theme}

在浅色和深色之间切换面板、指南和 {{label:agentchat.title}}。可选{{label:settings.themeLight}}、{{label:settings.themeDark}}或{{label:settings.themeAuto}}（默认）；{{label:settings.themeAuto}}跟随 Home Assistant 的深色模式。此选择仅对当前浏览器有效。

## {{label:settings.colorThemeLabel}} {#color-theme}

立即更改整个面板、指南和 {{label:agentchat.title}} 的颜色。每种配色主题都有浅色和深色版本，由 {{label:settings.themeLabel}} 决定您看到哪一个。此选择仅对当前浏览器有效。

- **{{label:settings.colorTheme.office}}**：蓝色工具栏带和白色窗口，类似桌面办公套件。
- **{{label:settings.colorTheme.mist}}**：整体柔和的蓝色，配蓝色按钮和选中效果。
- **{{label:settings.colorTheme.framed}}**：窗口有彩色边框和标题栏，您正在使用的窗口边框更醒目。
- **{{label:settings.colorTheme.aubergine}}**：深梅色工具栏带配梅色按钮，类似流行的团队聊天应用。
- **{{label:settings.colorTheme.spartan}}**（默认）：黑白配色，只在有意义的地方使用颜色。
- **{{label:settings.colorTheme.autumn}}**：锈褐色工具栏带衬着暖色纸面，配棕褐色窗口标题栏和焦橙色按钮。
- **{{label:settings.colorTheme.wayfinding}}**：类似 {{label:settings.colorTheme.spartan}}，但每个工作区在其工具栏按钮、工具和窗口图标上有自己的颜色。

状态颜色在每个主题中都保持含义：绿色表示允许，红色表示拒绝访问，琥珀色表示等待您。在 {{label:settings.colorTheme.mist}} 和 {{label:settings.colorTheme.office}} 中，{{label:perms.levelRead}}权限显示为紫色，因为蓝色已经是它们的按钮颜色。

除 {{label:settings.colorTheme.spartan}} 外的每个主题还会为三个角色着色：{{label:personas.home_companion.label}}为金色，{{label:personas.new_user.label}}为绿色，{{label:personas.custom.label}}为蓝色。

## {{label:settings.presetsLabel}} {#presets}

预设会保存访问密钥的整套设置，让您可以在不同设置之间切换密钥。启用预设会给每个密钥一个起始预设，并在{{label:shell.tabAccessKeys}}中显示{{label:accessKeys.cardPresets}}窗口。默认关闭。

每个密钥最多可以保存 8 个预设。禁用预设会隐藏它们，但不会删除它们。

相关：[访问密钥](guide:workspace.accessKeys)

## {{label:settings.injectLabel}} {#inject}

向 Home Assistant 自己的页面添加护栏按钮。包括实体、自动化、脚本、场景、辅助元素和人员列表，以及设备、区域和集成页面。只有管理员能看到它们。默认关闭。

按钮是一个四角星，和侧边栏中的 Phoenix 图标一样。项目没有自己的护栏时，它只显示轮廓；有自己的护栏时，它以该护栏的颜色填充。

选择它会打开一个列出五种护栏的小窗口。对于实体或设备，窗口中有一行说明{{label:rules.modeInherit}}会应用什么。

更改会在页面下次完整加载时生效。如果按钮在某个页面上失败，它们会禁用直到页面重新加载，但设置仍保持开启。

相关：[{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:settings.hideEmptyMyLabel}} {#hide-empty-my}

在您向 **{{label:workspace.myWorkspace}}** 添加窗口之前，工具栏上不显示它的按钮。在窗口菜单中使用 **{{label:workspace.addToMy}}** 添加一个窗口，按钮就会回来。{{label:workspace.myWorkspace}}显示在屏幕上时，按钮会保留。每个使用面板的人都有自己的{{label:workspace.myWorkspace}}。默认关闭。

## {{label:settings.about}} {#about}

显示您的发行版、Phoenix 版本、面板构建版本，以及 Phoenix 支持的最旧 Home Assistant 版本。选择发行版名称可打开它的存储库。Marketplace 发行版还会链接到 Phoenix MCP Pro。

Phoenix MCP 有两个发行版：Marketplace 发行版和 [Phoenix MCP Pro](guide:topic.pro)。Pro 增加了 Marketplace 发行版不允许的工具，例如写入文件和更改 YAML 配置。要安装 Pro，请在 Marketplace 中使用 **从链接添加** 并输入 Pro 的 GitHub 链接。[切换到 Pro](guide:topic.pro#switch)中有具体步骤。
