---
{ "id": "window.agentChat", "title": "{{label:agentchat.title}}", "parent": "workspace.my", "order": 5, "keywords": ["聊天", "智能体", "助手", "对话", "Shift+A"], "sectionKeywords": { "opening": ["打开", "快捷键", "Shift+A", "每个页面", "弹出"], "window": ["最小化", "最大化", "移动", "调整大小", "停靠", "关闭"], "options": ["详细", "时间戳", "页脚", "文字大小"], "connection": ["访问密钥", "提供商", "模型", "思考", "温度", "账户", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通义千问", "千问", "阿里云百炼", "百炼", "智谱", "月之暗面", "腾讯云", "小米", "谷歌"], "conversation": ["发送", "停止", "步骤", "处理中", "复制", "Token", "用量"], "memory-warning": ["长消息", "上下文", "截断", "仍然发送", "新聊天", "记忆"], "check-in": ["暂停", "继续", "询问前的工具轮次"], "images": ["附加", "图像", "照片", "粘贴", "图片"], "approvals": ["批准", "拒绝", "审核", "等待"], "health": ["健康检查", "健康模式", "询问智能体"], "clear": ["清除聊天记录", "/clear", "新对话"], "privacy": ["存储", "浏览器", "发送给提供商", "历史"] } }
---
与 AI 智能体谈论您的家。只有管理员可以使用 {{label:agentchat.title}}，智能体通过您的某个访问密钥行动，因此只能做该密钥允许的事。Phoenix 检查和记录它的操作，方式与对其他智能体的操作相同。

相关：[{{label:settings.agentcliCard}} 设置](guide:window.settingsChat)、[{{label:workspace.aiProviders}}](guide:window.settingsProviders)

## 打开 {{label:agentchat.title}} {#opening}

选择工具栏上的 **{{label:shell.agentChat}}**。在您有一个访问密钥和一个 AI 提供商账户后，它会出现。Shift+A 也可以打开和关闭它，除非您正在字段中输入。它需要您的 Home Assistant 个人资料中启用键盘快捷键。

{{label:settings.agentcliGlobalLabel}} 启用时（默认），您在 Home Assistant 中移动时 {{label:agentchat.title}} 会保持打开。禁用时，{{label:agentchat.title}} 只在 Phoenix 面板中打开。这种情况下，离开面板会结束正在进行的回复。

如果浮动聊天无法加载，例如 Home Assistant 正在重启时，它会说明原因。选择 **{{label:conversations.retry}}** 可重新加载。

紧急停止开关开启时，{{label:agentchat.title}} 会关闭且无法打开。当您退出登录，或您的账户被删除、停用或不再是管理员时，正在运行的请求也会停止。当您删除或编辑它使用的 AI 提供商账户时，请求也会停止。

## 窗口 {#window}

拖动标题栏可移动它，从任意边缘可调整大小。靠近屏幕边缘时，边缘会吸附。**{{label:agentchat.minimize}}**会把它缩成可移动的小条，**{{label:agentchat.maximize}}**会填满屏幕。

当 Phoenix 对话框打开时（例如需要批准的登录），浮动的 {{label:agentchat.title}} 会暂时离开屏幕，以免遮住对话框。对话框关闭后它会回来，对话保持原样。

**{{label:agentchat.popOut}}** 会把 {{label:agentchat.title}} 移到它自己的浏览器窗口，对话会在那里继续。在手机上，{{label:agentchat.title}} 会全屏打开。

在电脑上，您还可以把 {{label:agentchat.title}} 停靠到[{{label:workspace.myWorkspace}}](guide:workspace.my#chat)。

关闭 {{label:agentchat.title}} 不会清除对话。

## {{label:agentchat.options}} {#options}

标题栏中的菜单按钮：

- **{{label:agentchat.connection}}** 显示[连接字段](guide:#connection)。
- **{{label:agentchat.verbose}}** 显示智能体调用的每个工具、其结果，以及模型分享的推理过程，让您看到它如何得出回复。默认关闭。
- **{{label:agentchat.showTimestamps}}** 显示每条消息的发送时间，便于将长对话与日志核对。默认关闭。
- **{{label:agentchat.showFooter}}** 显示消息框下方带有文字大小按钮和 Token 用量的栏。禁用它可为对话腾出更多空间。默认开启。
- **{{label:agentchat.decreaseTextSize}}** 和 **{{label:agentchat.increaseTextSize}}** 更改对话文字的大小。

这些选择会保存在此浏览器中。

## {{label:agentchat.connection}} {#connection}

标题下方的行显示正在使用的访问密钥、提供商和模型。选择其三角形可更改它们。

- **{{label:agentchat.accessKey}}**：智能体只能做此密钥的权限和能力允许的事，护栏照常适用。
- **{{label:agentchat.provider}}**：运行智能体的 AI 提供商账户。
- **{{label:agentchat.model}}**：要使用的模型，来自该账户的列表。无法使用工具的模型会灰显。
- **{{label:agentchat.thinking}}** 和 **{{label:agentchat.temperature}}**：仅在模型提供它们时显示。{{label:agentchat.thinking}}从模型自己的默认级别开始。只有模型能停止思考时才提供{{label:agentchat.levelOff}}。**{{label:agentchat.temperature}}**留空表示使用提供商的默认值。

有些提供商要在检查模型选项后才知道它的思考级别，因此选择从未检查过的模型时，会[检查](guide:window.settingsProviders#check-options)一次。

更改访问密钥或提供商会开始新对话。回复运行期间，您无法更改密钥、提供商或模型。

## 与智能体交谈 {#conversation}

按 Enter 发送，按 Shift+Enter 换行。智能体工作时，状态行会显示它在做什么，以及它等待提供商了多久。**{{label:agentchat.stop}}** 会结束回复，并把您的消息放回输入框。已经开始的操作会继续运行，因此请先检查结果，再重新发送消息。

如果模型在一次回复中要求超过 64 个操作，这些操作都不会运行，回复也会停止。

如果回复期间连接中断，灰色提示会告诉您。如果尚未收到任何内容，您的消息会放回输入框。否则不会放回，因为智能体可能已经执行了操作。

如果提供商返回速率限制错误并告知何时重试，{{label:agentchat.title}} 会等待并重试，最长一分钟。状态行会显示正在重试，**{{label:agentchat.stop}}** 仍然可用。{{label:personas.home_companion.label}} 角色和{{label:settings.voiceCard}}不会等待：它们会说明已达到提供商的速率限制，您可以一分钟后再试。

用消息的复制按钮复制它。页脚显示此对话使用的 Token，以及上一次请求占用了模型上下文的多大比例。

## 暂停确认 {#check-in}

在没有您输入的若干步骤后，智能体会暂停并询问是否继续。一个步骤是一次对模型的请求加上它请求的工具。选择 **{{label:agentchat.continue}}** 让它继续。

批准或拒绝操作会重置计数。在[{{label:settings.agentcliStepsLabel}}](guide:window.settingsChat#chat-steps)中设置数量。

## 长消息 {#memory-warning}

当发送一条消息会把您较早的消息挤出[{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory)时，Phoenix 会先询问，并说明模型将看不到多少条消息。

- **{{label:agentchat.sendAnyway}}** 发送消息。最早的消息仍留在屏幕上，但模型不再看到它们。
- **{{label:agentchat.sendInNewChat}}** 清除当前对话，并把这条消息作为新对话的第一条发送。
- **{{label:agentchat.editMessage}}** 关闭警告，以便您缩短消息。修改消息也会关闭它。

对话慢慢超出上限时不会询问。会有一条通知告诉您一次，最早的消息已不再发送。

## 图像 {#images}

粘贴图像、把图像拖到窗口上，或选择**{{label:agentchat.attachImage}}**。每条消息最多四张。Phoenix 会在发送前缩小大照片。缩小后，单张图像最大 2 MiB，一条消息的图像总计最大 4 MiB。

{{label:personas.home_companion.label}} 密钥无法发送图像，也无法发送给只读取文本的模型。重新加载后不会保留图像，因此智能体之后无法再次看到它们。

## 聊天中的审批 {#approvals}

操作需要您的审批时，对话中会出现一张卡片。选择 **{{label:agentchat.approve}}** 或 **{{label:agentchat.modifyReject}}** 作答。要先查看完整更改，请选择 **{{label:agentchat.review}}**，它会在{{label:shell.tabApprovals}}中打开。

要修改时，选择 **{{label:agentchat.modifyReject}}**，在消息框中输入您想改什么，然后选择 **{{label:agentchat.modify}}** 或按 Enter。智能体会读取您的消息并重新提议。要拒绝时，选择 **{{label:agentchat.modifyReject}}**，让框保持为空，然后选择 **{{label:common.confirm}}**。

如果只有一个请求在等待，不必先选择 **{{label:agentchat.modifyReject}}** 即可输入。如果有多个请求在等待，请在您要回答的请求上选择 **{{label:agentchat.modifyReject}}**。

智能体在[健康模式](guide:topic.healthAgentChat#answers)中排队的修复也有 **{{label:agentchat.modifyReject}}**。您做出决定后，智能体会在聊天中回复，并读取您要求的更改。

对于智能体没有在等待的其他请求，卡片会显示 **{{label:agentchat.reject}}**。选择它会立即拒绝该请求。这类请求包括 Phoenix 不经您的 AI 模型执行的命令、{{label:personas.home_companion.label}} 请求，以及{{label:settings.healthLabel}}未经智能体排队的修复。

如果操作需要您输入一个值，例如密码，卡片上没有 **{{label:agentchat.approve}}**。选择 **{{label:agentchat.review}}**，在那里批准。

智能体最多等待 15 分钟。在{{label:shell.tabApprovals}}中或从通知中批准也会更新卡片。停止、关闭 {{label:agentchat.title}} 或重新加载会取消仍在等待的操作。

相关：[审批如何运作](guide:topic.approvalLifecycle)

## {{label:agentchat.clearHistory}} {#clear}

立即开始新对话，不会先询问您。输入 `/clear` 也会如此。{{label:conversations.title}}会保留已记录的内容。

## {{label:settings.healthLabel}} {#health}

在[健康工作区](guide:workspace.health)中选择 **{{label:health.toolAsk}}**，即可把其中的发现交给健康检查智能体。健康模式下，连接行会显示 {{label:agentchat.healthCheckup}}，以及智能体使用的账户和模型。

完成健康检查后，请选择 **{{label:agentchat.healthLeave}}**。聊天会回到它自己的访问密钥、账户和模型，并开始新的对话。

相关：[{{label:agentchat.title}} 的健康模式](guide:topic.healthAgentChat)

## 保留什么，以及在哪里 {#privacy}

每个 Home Assistant 用户在每个浏览器中有一个对话，各标签页共用它。除非{{label:conversations.title}}启用，否则 Phoenix 不在服务器上保留副本。

相关：[{{label:agentchat.title}} 在哪里保存对话](guide:topic.agentChatStorage)、[隐藏的页面](guide:topic.agentChatStorage#hidden-page)、[哪些数据会离开您的家](guide:topic.security#leaves-home)
