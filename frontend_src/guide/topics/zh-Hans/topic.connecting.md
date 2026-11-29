---
{"id": "topic.connecting", "title": "连接外部应用", "parent": "topic.about", "order": 20, "keywords": ["MCP 客户端", "连接", "设置", "外部智能体"], "sectionKeywords": {"methods": ["OAuth", "访问密钥", "哪种方式", "标头"], "commands": ["Claude Code", "Gemini CLI", "Antigravity", "Codex", "Cursor", "DeepSeek Harness", "代码片段", "命令"], "credentials": ["机密", "泄露", "保护", "Bearer"], "several-keys": ["多个配置", "多个密钥", "服务器名称"], "connection": ["URL", "端点", "Streamable HTTP", "SSE", "协议", "会话"], "reconnect": ["工具已更改", "刷新工具"], "primer": ["指令", "备注", "技能", "SKILL.md"], "oauth": ["OAuth", "ChatGPT", "Claude", "自定义连接器", "手机应用", "托管", "登录"], "oauth-approve": ["批准", "拒绝", "登录请求", "同意"], "ha-mcp-server": ["Home Assistant MCP Server", "/api/mcp", "Home Assistant API", "设备控制"], "problems": ["401", "403", "429", "503", "未授权", "禁止", "排查"], "remote": ["远程访问", "Nabu Casa", "外出", "VPN", "Tailscale", "反向代理", "https"]}}
---
外部应用，例如编码助手或桌面聊天应用，使用一个访问密钥连接到 Phoenix。应用自己的模型负责思考，Phoenix 决定它可以做什么。只接受服务器地址的应用会改为[通过 OAuth 登录](guide:#oauth)，而不发送密钥。

## 两种连接方式 {#methods}

连接说明以一个选择开始：

- **{{label:wizard.methodKey}}**：应用在每个请求中都发送访问密钥。适用于编码助手和其他允许你设置标头的应用。
- **{{label:wizard.methodOAuth}}**：应用只接受一个地址，并通过 Home Assistant 登录。适用于 ChatGPT、Claude 及其手机应用。不会复制任何机密内容。

如果密钥已经允许 OAuth 登录，说明会直接打开 **{{label:wizard.methodOAuth}}**。每种方式只列出支持它的应用。

## 获取设置命令 {#commands}

Phoenix 会显示 Claude Code、Gemini CLI、Antigravity CLI、Codex、Cursor 和 DeepSeek Harness 的确切命令或配置，并为其他 MCP 应用提供一个通用版本。Claude Code 位于 Claude 选项卡，Codex 位于 ChatGPT 选项卡。

Codex 的设置还会把工具超时提高到 330 秒，这样较长的 ESPHome 构建或审批等待不会被中断。

在 **{{label:wizard.methodOAuth}}** 下，Phoenix 会显示 Claude、ChatGPT 和 VS Code 的登录步骤。Claude 选项卡也涵盖 Claude Code，ChatGPT 选项卡涵盖 ChatGPT 桌面应用和 Codex CLI。

这些说明出现在三个位置：

- [{{label:accessKeys.setUpAgent}}](guide:wizard.connect) 的 **{{label:wizard.stepConnect}}** 步骤
- **{{label:accessKeys.postCreateConnectTitle}}**，就在你创建密钥之后
- **{{label:accessKeys.helpConnect}}**，在你轮换密钥之后

命令中包含密钥本身，Phoenix 只显示一次。要为现有密钥再次查看这些命令，请轮换该密钥并更新应用。

每个应用的选项卡都会链接到该应用自己的设置指南。之后请重启或重新加载应用。

## 保护密钥安全 {#credentials}

访问密钥就像密码，可用于其权限允许的一切。Phoenix 只存储它的哈希值，因此无法再次显示它。

不要把它放在共享文件和聊天记录中。Claude Code、Gemini CLI 和 Codex 的设置命令会把密钥放在命令行上。如果别人能读取你的 shell 历史记录，请清除它。如果泄露了，请[轮换](guide:window.accessKeys#rotate)密钥：旧值会立即失效。

## 使用多个密钥 {#several-keys}

为每个应用或任务分配自己的密钥，只赋予它需要的权限。每个密钥在应用中都有自己的服务器名称，例如 `phx-home`，因此一个应用可以同时持有多个密钥。

重命名密钥不会影响它继续工作，但新的设置命令会使用新名称。

## 连接 {#connection}

应用连接到你的 Home Assistant 地址加 `/api/phoenix-mcp`，并把密钥作为 Bearer 令牌发送。设置命令中的 URL 是你的浏览器使用的地址；如果应用通过其他方式访问 Home Assistant，请在那里修改。

Phoenix 通过 Streamable HTTP 使用 MCP。使用 SSE 传输的旧应用设置无法连接。耗时较长的操作会每 15 秒发送一条消息来保持连接。

## 通过 OAuth 登录的应用 {#oauth}

ChatGPT、Claude 及其手机应用无法发送访问密钥。它们只接受服务器地址，并改为登录。为此，Phoenix 运行自己的登录流程，与 Home Assistant 的登录分开。

1. 在连接说明中选择 **{{label:wizard.methodOAuth}}**，或打开密钥的[{{label:workspace.keySettings}}](guide:window.keySettings#oauth-sign-in)。开启 **{{label:oauth.switchLabel}}**。
2. 选择你的应用的选项卡，并按其中的步骤操作。每个应用都使用 Phoenix 显示的地址。如有客户端 ID 和机密，请留空。
3. 应用会在你的浏览器中打开 Home Assistant。以管理员身份登录，然后在 Phoenix 中批准该请求。

Claude、ChatGPT 和 VS Code 可以通过这种方式登录，包括 Claude Code 和 Codex CLI 0.148 或更高版本。Antigravity、Cursor、Gemini CLI 和 DeepSeek Harness 不能；请改为给它们密钥。

VS Code 每个请求最多接受 128 个工具。权限较多的密钥可能提供更多工具，因此请在 VS Code 的工具选择器中关闭部分 Phoenix 工具。

之后，应用会使用你为它批准的密钥，并遵循该密钥的权限、能力、审批和速率限制。它的请求会以该密钥的名义显示在审计日志中。

应用必须能从互联网通过 HTTPS 访问 Home Assistant，地址就是 Phoenix 显示的那个。家庭网络或 VPN 地址对托管应用无效。在反向代理或隧道之后，Home Assistant 必须信任该代理，才能知道请求是通过 HTTPS 到达的；纯 HTTP 永远不会提供登录。

应用必须能从服务器地址本身找到登录方式（受保护资源元数据，RFC 9728），当前的 MCP 应用都是这样做的。只支持较早 2025-03-26 登录方式的应用会进入 Home Assistant 自己的登录，Phoenix 会拒绝由此得到的凭据。

### 批准登录 {#oauth-approve}

Phoenix 会先显示经过核对、用于识别该应用的网站，下方是应用的完整 ID 地址。对话框还会显示应用自报的名称和它返回到哪里。请检查这些是否与你正在连接的应用一致。

从列表中选择应用获得的密钥，列表只显示开启了 OAuth 且登录窗口期正在开放的密钥。然后选择 **{{label:oauth.approve}}**，你的浏览器会回到应用，应用随即完成连接。

对于不是你发起的登录，请选择 **{{label:oauth.deny}}**。Phoenix 会拒绝它无法验证的应用，并且只从公共互联网地址获取应用的描述。

只有 Home Assistant 管理员可以批准登录，应用获得该密钥的权限，而不是管理员的权限。

对话框会倒计时显示该密钥的登录窗口期，并且只能通过它的按钮关闭，因为被关掉的请求无法找回。如果时间到了，请从应用重新开始。

## 从家庭网络外连接 {#remote}

Phoenix 没有自己的远程服务。家庭网络外的应用会像浏览器一样访问它：通过你的 Nabu Casa 地址、你自己的域名，或 Tailscale 等 VPN。把设置命令中的 URL 改为该地址，后面加上 `/api/phoenix-mcp`。

在家庭网络外请使用 HTTPS 地址，因为密钥会随每个请求发送。反向代理必须传递 Authorization 标头、允许长时间响应，并转发原始主机和 HTTPS 协议。托管应用从其提供商的服务器连接，因此家庭网络或 VPN 地址对它们无效。

## 工具发生变化时 {#reconnect}

有些应用只在连接时读取工具列表。在你更改密钥的能力或权限后，请重新连接应用以查看新列表。

Phoenix 也会在智能体下次调用时提醒它。如果它的工具已更改，Phoenix 会让它请你重新连接。如果只是需要审批的操作变了，Phoenix 会告诉它工具没有变化。

相关：[重新连接智能体](guide:window.accessKeys#reconnect)

## 智能体会收到什么 {#primer}

应用连接时，Phoenix 会向它发送简短的安全工作说明：审批和试运行如何运作、哪些操作需要你的审批，以及密钥的备注。Home Companion 密钥会收到一个更短的固定版本。

Phoenix 还有一个较长的指南，即 Phoenix MCP 技能，其中不包含关于你家的任何信息。支持 MCP 技能的应用（例如 Claude 和 Claude Code）会通过连接获得它，内容裁剪到该密钥可以使用的工具。

对于其他应用，或者技能没有出现时，请查看[连接说明](guide:#commands)中的 {{label:wizard.skillSectionTitle}}，安装完整的指南。

相关：[通过 MCP 获取技能](guide:topic.agentEndpoints#skill-mcp)

## 通过 Home Assistant 的 Model Context Protocol 集成 {#ha-mcp-server}

登录 Home Assistant 本身的应用也可以通过 Home Assistant 的 Model Context Protocol 集成访问 Phoenix 的工具。这些应用使用绑定到 [Assist 工具提供商](guide:topic.homeAssistantFeatures#assist-tool-provider)的密钥。对大多数应用来说，[OAuth 登录](guide:#oauth)更简单，并把每个应用限定在你为它批准的密钥上。在 2026.11 之前，该集成叫 Model Context Protocol Server。

从 2026.8 起，请使用 `/api/mcp/phoenix_mcp`，它需要管理员登录。Home Assistant 2026.7 没有这个地址，因此请在该版本上使用 `/api/mcp`。

从 2026.10 起，`/api/mcp` 地址遵循该集成的 **Require an administrator account** 选项。新条目会开启它，较早的条目会保持关闭。2026.10 之前没有这个选项，因此任何登录 Home Assistant 的人都可以使用 `/api/mcp`。非管理员只能使用家庭工具，并受他们自己的 Home Assistant 权限限制。

在这条路径上，密钥的速率限制不适用，审计日志会把调用显示为 Assist，应用只有主动请求时才会收到 Phoenix 的说明。

从 2026.10 起，如果你使用 `/api/mcp`，请检查该集成的选项。新条目默认开启 **Expose all AI tools**，因此应用会获得 Home Assistant 中的每一组 AI 工具，包括 Phoenix 的工具。请关闭 **Expose all AI tools**，并在 **AI tools** 下选择 **Phoenix MCP (scoped)**。

在 2026.10 中，这两个选项分别叫 **Expose all LLM APIs** 和 **Control Home Assistant**。

从 2026.11 起，**Read-only** 选项把 `/api/mcp` 上的应用限制为只能使用标记为只读的工具。密钥的能力设置依然适用。Home Assistant 在 `/api/mcp/phoenix_mcp` 上会忽略这些选项，因此在那里只有密钥的设置会限制应用。

“Home Assistant”这组 AI 工具是 2026.11 为管理员新增的，能触及一切：任何实体或操作、模板、日志和配置。若要让应用保持在 Phoenix 的检查之内，只选择 **Phoenix MCP (scoped)**。

如果你把应用从“Home Assistant”这组 AI 工具切换到 Phoenix 的工具组，它看到的是 Phoenix 的工具名称，而不是 Home Assistant 的。Phoenix 没有设置集成或读取完整日志的工具。

在这条路径上，Home Assistant 其他 AI 工具组中的工具不经过 Phoenix，因此密钥、审批、MESA 和审计日志都不覆盖它们。当两个工具组提供同名工具时，Home Assistant 会添加前缀，例如 `phoenix-mcp__`。

## 无法连接时 {#problems}

- “未授权”(401)：密钥错误、已吊销或已过期，或者被放在 URL 中而不是 Authorization 头中。对于已登录的应用，登录已结束：请重新批准。
- “禁止”(403)：某个网页试图从其他站点连接。桌面应用和命令行应用不受影响。
- “请求过多”(429)：密钥达到速率限制，或同时打开的连接过多。请稍等，然后从应用重试。
- “不可用”(503)：紧急停止开关已开启，或 Phoenix 仍在启动。
