---
{ "id": "window.accessKeys", "title": "{{label:shell.tabAccessKeys}}", "parent": "workspace.accessKeys", "order": 1, "keywords": ["访问密钥", "令牌", "Bearer", "机密"], "sectionKeywords": { "create-key": ["新密钥", "添加密钥"], "key-expiry": ["过期", "有效期"], "rotate": ["新机密", "泄露", "丢失密钥"], "revoke": ["禁用", "移除密钥", "删除密钥"], "reconnect": ["工具已更改"] } }
---
您的访问密钥。选择一个密钥，即可在其他窗口中显示其设置。在选择密钥之前，只显示此列表。

## 列表 {#key-list}

每行显示密钥的名称、模式和状态，以及创建、最后更改、过期和最后使用的时间。已吊销和已过期的密钥会移到[{{label:accessKeys.archivedTitle}}](guide:window.archivedAccessKeys)。

在列表上方的筛选框中输入，可按名称或状态查找密钥。您可以排序、移动、调整大小和隐藏列。Phoenix 会把布局随工作区排列一起保存，归属于您的 Home Assistant 用户。

{{label:accessKeys.colMode}} 列显示 {{label:accessKeys.scoped}}，跳过权限树的密钥则显示 {{label:accessKeys.passThrough}}。

{{label:accessKeys.colConnection}} 列在应用发送密钥时显示 {{label:accessKeys.connKey}}，在应用还可以用 OAuth 登录时显示 {{label:accessKeys.connOAuth}}。对于 {{label:accessKeys.connOAuth}}，该列还会显示有多少个应用已登录。

相关：[直通模式会开放什么](guide:topic.passThrough)

## {{label:accessKeys.createAccessKey}} {#create-key}

工具栏上的 **{{label:accessKeys.createAccessKey}}** 会在列表上方打开一个简短表单。再次选择它会关闭表单。

### {{label:accessKeys.nameLabel}} {#key-name}

3 到 32 个字母、数字、下划线或连字符。每个名称必须唯一，忽略大小写，连字符与下划线视为相同。名称会出现在审计日志和审批中，因此请说明哪个智能体使用该密钥。

### {{label:accessKeys.expiryLabel}} {#key-expiry}

{{label:accessKeys.expiryNone}}（默认），或若干分钟、小时、天或周。密钥过期时，Phoenix 会将其归档。密钥创建后无法更改有效期。

### 速率限制 {#key-rate-limits}

限制外部应用使用此密钥发送请求的速度。{{label:agentchat.title}}、{{label:settings.voiceCard}}、语音助手和{{label:settings.aiTaskCard}}不受限制。

可以保留默认值（**{{label:accessKeys.rateRequestsShort}}** 60，**{{label:accessKeys.rateBurstShort}}** 10），也可以自行输入。把 **{{label:accessKeys.rateBurstShort}}** 设为 0 可禁用突发限制，把 **{{label:accessKeys.rateRequestsShort}}** 设为 0 可同时禁用两个限制。两者之后都可以更改。

相关：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### {{label:accessKeys.passThroughMode}} {#key-pass-through}

无论权限树如何设置，都让密钥可以访问所有实体，但 Phoenix 自身的实体和受[护栏](guide:workspace.guardrails)限制的实体除外。只对您完全信任的智能体使用。默认关闭。创建密钥前，请启用 **{{label:accessKeys.createPtUnderstand}}**。

相关：[直通模式会开放什么](guide:topic.passThrough)

### {{label:oauth.switchLabel}} {#key-oauth}

为无法发送访问密钥的应用（例如 ChatGPT 或 Claude）启用它。该应用改为登录，并使用此密钥。默认关闭。如需稍后启用，请使用[{{label:workspace.keySettings}}](guide:window.keySettings#oauth-sign-in)。

### 创建密钥之后 {#key-created}

Phoenix 会询问您将如何使用新密钥：

- **{{label:accessKeys.postCreateConnectTitle}}**：您的应用的设置步骤，已填入密钥。
- **{{label:accessKeys.postCreateChatTitle}}**：打开{{label:shell.tabSettings}}，以便在{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}或语音助手中使用该密钥。不会显示密钥的值。
- **{{label:accessKeys.postCreateShowTitle}}**：密钥的值，供复制。

在关闭此对话框前复制密钥。Phoenix 只存储它的哈希，无法再次显示。如果丢失，请轮换密钥。

## {{label:workspace.keyActions}} {#key-actions}

工具栏上的 **{{label:workspace.keyActions}}** 会作用于所选密钥。除 {{label:workspace.rename}} 外，每个操作都会在列表上方要求您确认。

### {{label:workspace.rename}} {#rename}

把密钥名称变成文本框。按 Enter 保存，或按 Esc 取消。您也可以双击名称。通常的名称规则适用。

### {{label:accessKeys.rotate}} {#rotate}

为密钥提供新的机密值并显示它。密钥会保留其权限和历史。旧值会立即失效，因此请更新使用它的每个应用。同一对话框中的 **{{label:accessKeys.helpConnect}}** 会显示每个应用使用新值的设置。

轮换后，通过 OAuth 使用该密钥的每个应用都必须重新登录。轮换还会取消应用和{{label:agentchat.title}}用该密钥排队的审批，因为持有旧值的人可能发出了这些请求。来自{{label:settings.voiceCard}}、语音助手和{{label:settings.aiTaskCard}}的审批会保留。

### {{label:accessKeys.enablePtLabel}} {#enable-pass-through}

让密钥跳过权限树。权限树会被保留：在 {{label:accessKeys.permissionsTree}} 窗口中选择 **{{label:accessKeys.switchToScoped}}** 可重新启用它。{{label:personas.home_companion.label}} 密钥不能使用直通模式。

相关：[直通模式会开放什么](guide:topic.passThrough)

### {{label:accessKeys.revoke}} {#revoke}

永久结束密钥。Phoenix 会拒绝它的请求，并取消它等待中的审批。Phoenix 还会将其从{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}和{{label:settings.assistCard}}中移除，并移到 {{label:accessKeys.archivedTitle}}。此操作无法撤销。适用于您不再需要的密钥。如果密钥泄露，请改为轮换它。

## 重新连接智能体 {#reconnect}

当您更改密钥可以使用的工具时，列表上方的横幅会要求您重新连接其智能体。有些应用只在连接时读取工具列表。横幅只对使用过的密钥显示。

关闭横幅只会隐藏它。请重新连接智能体，让它获得新的工具列表。

在权限树中首次给密钥{{label:perms.levelWrite}}权限，或移除其最后一个{{label:perms.levelWrite}}权限，也会更改其工具并显示横幅。
