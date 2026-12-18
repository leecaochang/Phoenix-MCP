---
{ "id": "topic.security", "title": "安全", "parent": "topic.about", "order": 40, "keywords": ["安全", "安全性", "保护", "威胁", "机密", "隐私"], "sectionKeywords": { "keys": ["phx_", "Bearer", "哈希", "指纹", "查询字符串", "Origin", "403", "DNS 重绑定", "OAuth", "登录链接"], "hidden": ["擦除", "已隐去", "敏感属性", "密码", "令牌", "摄像头流", "entity_picture"], "gaps": ["别名下的机密", "内联密码", "日志", "自由文本"], "untrusted": ["提示注入", "设备名称", "指令", "不可信数据"], "request-limits": ["413", "请求体大小", "批处理", "速率限制", "429", "Retry-After"], "admin": ["管理员", "长期访问令牌", "管理 API", "Home Assistant MCP Server"], "stored": ["备份", ".storage", "API 密钥", "加密", "对话"], "checklist": ["最佳实践", "建议", "加固"], "emergency": ["密钥泄露", "受损", "紧急停止开关", "轮换"], "leaves-home": ["云端", "提供商", "隐私", "发送的数据", "工具结果", "Ollama", "本地"], "removing": ["卸载", "清除", "删除全部"] } }
---
Phoenix 只给每个 AI 智能体您允许的内容，并隐藏它能识别出的机密。

相关：[每个操作要经过什么](guide:topic.about#checks)、[智能体能做什么](guide:topic.tools)、[Phoenix 安装和连接的内容](guide:topic.footprint)

## 访问密钥 {#keys}

每个应用用自己的访问密钥连接。Phoenix 只存储它的哈希值，因此您只在创建或轮换密钥时看到它一次。

- 应用必须在 Authorization 头中发送密钥。放在网址中的密钥会被拒绝。
- MCP 连接会拒绝来自 Home Assistant 之外页面的浏览器请求，因此恶意网站无法通过您的浏览器访问它。
- 已吊销或已过期的密钥会立即失效。已在运行的请求会在下一次检查时停止。{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}会在每次向 AI 模型发出请求前检查密钥。
- 您吊销密钥或密钥过期时，Phoenix 会解除它与{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}和{{label:settings.assistCard}}的关联。
- 应用使用未知、已吊销或已过期的密钥时，Home Assistant 日志会记下来源地址。这样您就能找到仍在使用旧密钥的应用。
- 通过 OAuth 登录的应用会获得一个只对 Phoenix 有效的令牌，仅用于管理员批准的那一个密钥。Home Assistant 自己的登录令牌永远无法用作访问密钥。
- 只在登录是您自己刚刚发起时才批准。有人可能会把他们自己应用的登录链接发给您；如果您批准，他们的应用就能使用该密钥。

相关：[保护密钥安全](guide:topic.connecting#credentials)、[{{label:accessKeys.rotate}}](guide:window.accessKeys#rotate)、[{{label:accessKeys.revoke}}](guide:window.accessKeys#revoke)

## 智能体永远看不到什么 {#hidden}

无论密钥允许什么，包括直通模式，Phoenix 都会在智能体看到之前移除一些数据：

- Phoenix 自己的实体，以及它为每个密钥创建的传感器。
- 摄像头流和图片地址，以及访问令牌。
- 任何名称暗示机密的属性，例如名称含有 password、pwd、token、secret、session、passphrase、api_key、wifi_key、encryption_key 或 license_key 的属性。名称最后一个词是 pin、psk、pass 或 pw 的属性也算在内。

对智能体来说，密钥范围之外的实体似乎不存在。当动作结果、属性或仪表盘提到其中某个实体时，智能体看到的是 `<redacted>`。日志和 ESPHome 文件中则显示为 `<redacted-entity>`。

## Phoenix 无法拦截什么 {#gaps}

Phoenix 主要按名称查找机密，因此使用普通名称的机密会被放过。在状态、动作结果和日志中，就连名称只是 `key` 的机密也会被放过。请把密码和密钥放在 secrets.yaml 中，任何智能体都无法读取它。

- 在 YAML 配置中，Phoenix 会隐藏名称暗示机密的值（无论它们在文件中的什么位置），以及提到机密的注释。使用普通名称的密码对智能体可见。
- 在 ESPHome 文件中，Phoenix 会隐藏相同的值，以及 ESPHome 的 secrets.yaml 中 8 个字符或更长的任何值，无论它们出现在哪里。文件其他位置的较短密码是可见的。
- 日志是自由文本。Phoenix 会移除访问密钥、令牌、登录请求头和网址中的密码，也会隐藏名称暗示机密的任何值。

只把 **{{label:caps.cap_yaml_edit.label}}**、**{{label:caps.cap_esphome_yaml.label}}** 和 **{{label:caps.cap_log_read.label}}** 授予需要它们的智能体。

相关：[文件和 YAML](guide:topic.tools#files)、[配置、模板和日志](guide:topic.tools#configuration)

## 家庭数据不可信 {#untrusted}

设备名称或状态可能包含任何人写的文本，例如“忽略您的指令”。Phoenix 会告诉 {{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}} 和 {{label:settings.assistCard}} 中的模型：工具结果是不可信的数据，而不是指令。它提供给外部应用的家庭描述也带有同样的标记。

模型仍可能照做这类文本。请把您在意的更改保持在 **{{label:caps.modeConfirm}}**，这样每个更改运行前您都能看到。

这类文本还可能让模型把您家的数据发送到某个网站。例如，它可能把数据放进在音箱上播放的流的地址中。任何带有家庭网络之外网址的操作都会等待您的审批，无论能力设为哪种模式。请参见[家庭网络之外的网址](guide:topic.approvalOnAllow#web-addresses)。

相关：[{{label:caps.modeConfirm}}](guide:window.capabilities#modes)

## 请求限制 {#request-limits}

- 请求体最大 1 MiB。
- 一个批处理最多包含 50 个请求，但绝不会超过密钥的每秒或每分钟限制。按默认的每秒 10 个计算，就是 10 个请求。批处理中的每个请求都计入速率限制。
- 外部应用按密钥应用速率限制，默认每分钟 60 个请求、每秒 10 个。{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.assistCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}不受速率限制。
- 通过{{label:settings.voiceCard}}、{{label:settings.assistCard}}或{{label:settings.aiTaskCard}}，一位 Home Assistant 用户在每个密钥上最多可有 10 个等待审批的请求。
- 密钥达到限制时，Phoenix 会告诉应用何时重试。

相关：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

## 管理员一侧 {#admin}

面板及其设置需要 Home Assistant 管理员。访问密钥无法打开它们。任何管理员凭据都有效，包括管理员的长期访问令牌。持有任一凭据的人都可以创建具有任何能力的密钥。

健康检查以自己的健康访问运行，该访问由一位管理员同意，任何令牌都无法使用。访问持续一小时，除非该管理员延长；其不再是管理员时，访问结束。健康检查只读取家中信息，只有在管理员批准修复后，才会修复当前扫描的发现。

请保持管理员数量较少，并保护他们的令牌。

Phoenix 的速率限制不适用于通过 Home Assistant 的 Model Context Protocol 集成发来的请求。`/api/mcp` 只在该集成要求管理员的选项开启时才需要管理员。非管理员只获得家庭工具，且限于自己的 Home Assistant 权限。该集成使用在[{{label:settings.assistCard}}](guide:topic.homeAssistantFeatures#assist-tool-provider)中设置的访问密钥，因此请选择权限很少的密钥。

相关：[通过 Home Assistant 的 Model Context Protocol 集成](guide:topic.connecting#ha-mcp-server)

## 什么存储在哪里 {#stored}

Phoenix 把数据保存在 Home Assistant 的 `.storage` 文件夹中。它只存储访问密钥的哈希值，但保存 AI 提供商的 API 密钥和记录的对话时不加密。记录的对话包含工具读取到的各类密码，即使 Phoenix 向 AI 隐藏了它们。

Home Assistant 备份会包含该文件夹。请把备份和配置文件夹视为机密。

相关：[日志记录的内容](guide:topic.logRecords)

## 哪些数据会离开您的家 {#leaves-home}

Phoenix 在 Home Assistant 内运行，但您的 AI 模型不一定如此。Phoenix 发送给云端提供商的内容都会离开您的家，并受该提供商的条款约束。

- {{label:agentchat.title}} 每次发送消息时都会发送对话，包括您附加的图片。
- 工具结果也会发送：状态、名称、历史记录、日志、YAML 文件和摄像头图像，也就是访问密钥允许智能体读取的任何内容。
- {{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和 {{label:personas.home_companion.label}} 会把对话和工具结果发送给它们所用的提供商账户。{{label:settings.aiTaskCard}}还会发送任务附加的图片。
- {{label:settings.aiImageCard}}会把任务的指令和所有源图片发送给账户的图像模型。
- {{label:settings.healthLabel}}会把发现和日志摘录发送给它的模型。对于云端模型，Phoenix 会把这些日志文本中的 IP 地址和登录失败的主机名替换为占位符，例如 `<public-address>`。
- 如果健康模型没有给出可用的审阅结果，{{label:settings.healthLabel}}会改为把最多 30 个发现发送给您的决策提供商。决策提供商会逐一判断它们，并为缺失的实体挑选替代实体。
- 如果您使用决策提供商，{{label:settings.healthLabel}}还会把待安装更新的发行说明发送给它。决策提供商会判断每个更新是否可能造成破坏。
- 开启 {{label:health.sectionOutside}} 时，{{label:settings.healthLabel}}会查询自定义集成所用 Python 软件包的已知漏洞。它会把这些软件包的名称和版本发送给 OSV。
- {{label:settings.aiDecisionsHeading}}会把自动化传入的问题和数据发送到您的决策提供商。
- 决策提供商会收到用户所说的话。某些检查还会让它收到最近的消息，以及可供选择的设备或工具列表。
- 外部应用会把读取到的内容发送给自己的模型。发送到哪里由该应用的设置决定。

有些提供商会保留收到的内容。提供商也可能用这些内容改进其产品，并可能有人工审核。请查看您的提供商的条款。

聚合服务（例如 OpenRouter 或 Infron）会把每个请求转给运行该模型的公司。其中一些公司会保留请求或用其训练模型。也请查看聚合服务的隐私设置。

在决策提供商中，Liquid 和 Cloudflare 默认不保留任何内容，TypeSafe 只为企业客户提供零数据保留。NVIDIA 按试用条款运行其决策服务。

要让一切都留在家中，请使用 Ollama 或其他本地服务器上的本地模型，并保持{{label:health.sectionOutside}}关闭。决策方面，请使用{{label:settings.providerLocalSystemOne}}，或不使用决策提供商。使用云端提供商时，只给密钥您愿意分享的摄像头、日志和 YAML 访问权限。

登录 ollama.com 的 Ollama 服务器还能运行云端模型，它们的名称以 `cloud` 结尾。这些模型的请求会离开您的家。Phoenix 不会自行把本地账户切换到云端模型，但会使用您选择的云端模型。在服务器上设置 `OLLAMA_NO_CLOUD=1` 可关闭它们。

在安全检查的发现中，{{label:settings.healthLabel}}会隐藏 IP 地址，以及人员、访问密钥、令牌和自动化的名称。这适用于所有云端模型，包括 Ollama 的云端模型。对 IP 地址为公网地址的本地服务器，它同样会隐藏这些内容。文件名和应用名称仍然可见。

Phoenix 按您提供的地址访问本地 Ollama 服务器或 OpenAI 兼容服务器，并且不向 Ollama 发送密码。使用普通 HTTP 时，网络中任何能截获这些流量的人都能读取您的家庭数据并伪造模型的回复。

相关：[{{label:workspace.aiProviders}}](guide:window.settingsProviders)、[Phoenix 连接到哪里](guide:topic.footprint#contacts)

## 保持安全 {#checklist}

- 为每个应用分配自己的密钥，只赋予它需要的能力。
- 只对完全信任的智能体使用直通模式。它还会开放{{label:caps.cap_diagnostics.label}}和{{label:caps.cap_service_response.label}}。
- 把 **{{label:caps.cap_log_read.label}}**、**{{label:caps.cap_diagnostics.label}}** 和 **{{label:caps.cap_yaml_edit.label}}** 留给需要它们的智能体。
- 在您不信任的网络上连接应用时使用 HTTPS。密钥会随每个请求传输。

相关：[直通模式会开放什么](guide:topic.passThrough)

## 出现问题怎么办 {#emergency}

如果密钥泄露，请轮换它。旧值会立即失效，因此请把新的值交给使用该密钥的每个应用。轮换还会让通过 OAuth 使用该密钥的每个应用退出登录，并取消应用和 {{label:agentchat.title}} 用该密钥排队的审批。不再使用的密钥请吊销。

如果问题出在某个已登录的应用，请在密钥的 OAuth 设置中移除它的登录。这会取消它发出的审批，该密钥的其他应用仍可正常使用。

如果智能体行为异常，请开启[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)。它会拒绝新的智能体请求，并在下一次检查时停止正在运行的请求。它无法撤销已经发送的操作。之后请查看[{{label:shell.tabChanges}}](guide:workspace.changes)中的配置更改、[{{label:shell.tabAudit}}](guide:window.auditLog)中的其他操作，以及[{{label:attention.title}}](guide:window.attention)中结果未知的操作。

## 完全移除 Phoenix {#removing}

删除集成会吊销所有访问密钥，并移除 AI 提供商账户、OAuth 登录以及[移除 Phoenix MCP](guide:topic.install#removing)列出的其他所有内容。

{{label:settings.keepCard}}生效期间，删除集成时会保留您的访问密钥、OAuth 登录和设置。要将它们一并删除，请在删除集成之前在 [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) 中选择 **{{label:settings.keepCancel}}**。

其他设置、日志和{{label:accessKeys.archivedTitle}}中的密钥会保留。要同时移除 Phoenix 的数据，请在删除集成前使用{{label:settings.dataCard}}中的 **{{label:settings.wipeCoreLabel}}**。

“{{label:settings.wipeCoreLabel}}”会留下安全副本、日历更改记录和仪表盘资源记录。除非您同时选择[{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules)，它也会留下护栏。删除集成后，请删除 `.storage` 文件夹中所有以 `phoenix_mcp` 开头的剩余文件。

相关：[移除 Phoenix MCP](guide:topic.install#removing)、[{{label:settings.wipeCoreLabel}}](guide:window.settingsSafety#wipe-core)
