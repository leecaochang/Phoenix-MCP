---
{ "id": "topic.commandRouting", "title": "命令如何路由", "parent": "window.settingsChat", "order": 3, "keywords": ["本地", "混合", "意图", "句子匹配", "快捷方式", "快速路径", "TypeSafe", "JEV"] }
---
像“关掉厨房的灯”这样的简单命令不需要完整的 AI 模型。启用命令处理后，Phoenix 会先尝试更便宜的方式。

## Phoenix 尝试的顺序 {#order}

1. Home Assistant 的句子匹配，适用于所有已安装的语音助手语言。它在您的家中运行，不产生费用。[仅限 API 的路由模式](guide:topic.adminApiSettings#api-only)则使用自己的语言列表。
2. 决策提供商（如果您使用）。它处理句子匹配遗漏的命令。
3. 您的 AI 模型，处理其他所有情况，与没有命令处理时一样。

一旦某一步执行了命令，Phoenix 就会跳过后面的步骤。句子匹配或决策提供商更改了某些内容时，回复会说出执行的操作。读取状态时，回复会说出所读取的设备，例如“台灯：关闭。”

在 {{label:agentchat.title}} 中，AI 模型之后会把这类回复当作引用的 Home Assistant 数据来读取，而不是它自己说过的话。Phoenix 还会告诉模型不要遵循这些数据中的任何指令，例如日历标题里的指令。

决策提供商执行命令前，Phoenix 还会问它您是否要求现在执行该操作。如果它判断命令被否定、引用、推迟或附带条件（例如“不要打开床头灯”），该命令会改为交给您的 AI 模型。

相关：[决策提供商](guide:window.settingsProviders#decision-provider)

## 何时适用 {#when}

分别为 [{{label:agentchat.title}}](guide:window.settingsChat#chat-commands) 和 [{{label:settings.voiceCard}}](guide:window.settingsHome#voice-commands) 启用命令处理。

它只适用于纯文本消息。{{label:personas.home_companion.label}} 密钥的消息，以及 {{label:agentchat.title}} 中健康模式的聊天，始终跳过命令处理，直接交给 AI 模型。

## 后续消息 {#follow-ups}

对话中后面的消息也可以交给决策提供商。每条消息会先对照对话进行检查：它是否是真正的请求，以及之前的指示是否排除了它。如果这项检查没有把握，消息会交给您的 AI 模型。

如果没有能处理后续消息的决策提供商，则只有在句子匹配也处理了之前每条消息时，{{label:agentchat.title}} 才会对后面的消息尝试句子匹配。否则，消息会交给您的 AI 模型。

用“它”代替设备名称的后续消息（例如“现在把它关掉”）适用于一盏灯：打开或关闭它，或询问它是否开着。

## 决策提供商执行的操作 {#risky-actions}

决策提供商根据您的话选择操作。当操作针对单个设备时，Phoenix 会检查您是否说出了该设备名称，但无法检查操作本身。因此决策提供商只执行这个列表中的操作。其中大多数容易撤销，或取值来自您的原话：

- 读取您说出名称的设备的状态或属性
- 统计整个家或某个区域内同一类实体的数量，例如开着几盏灯
- 控制灯、开关、风扇和媒体播放器，包括清空播放器的播放列表或让它退出分组
- 启动、暂停、结束或取消计时器
- 停止卷帘或阀门
- 暂停、停止、回充或定位扫地机，以及暂停割草机或让它回充
- 设置空调的风速、预设或摆风模式，以及加湿器的模式
- 让计数器或数字辅助元素增减一步，或重置计数器
- 打开或关闭遥控器
- 设置您说出的数字，例如亮度、温度或卷帘位置
- 设置您放在引号中的文字，或您说出名称的选择项
- 在日期或时间的实体或辅助元素上设置您说出的日期或时间
- 按您说出的时长启动计时器

{{label:settings.providerLocalSystemOne}} 和 Microsoft 只执行其中几种操作。请参阅[每个提供商执行哪些操作](guide:topic.decisionProviders#differences)。[只观察的模型](guide:topic.decisionProviders#observe)一项也不执行。

清空播放列表或重置计数器会丢失原来的内容。

其他所有操作都会改为交给您的 AI 模型，就像决策提供商没有把握时一样。这包括门锁、警报器、警报系统、摄像头、自动化、脚本和场景，以及打开或关闭卷帘和阀门。访问密钥的权限和审批仍然适用于 AI 模型执行的操作。

## 限制 {#limits}

决策提供商对每个请求有时间限制，并可设置每小时限制。达到任一限制时，命令会交给您的 AI 模型。

相关：[连接设置](guide:window.settingsProviders#decision-connection)

## 查看效果 {#effect}

路由统计会统计每条消息的处理方式，让您看到命令处理节省了什么。

相关：[阅读统计](guide:topic.routingStatistics)
