---
{ "id": "topic.agentChatStorage", "title": "{{label:agentchat.title}} 在哪里保存对话", "parent": "workspace.my", "order": 11, "keywords": ["隐私", "存储", "浏览器", "本地存储", "标签页", "发送给提供商", "历史"], "sectionKeywords": { "deleted": ["30 天", "删除", "核心数据", "登录", "非管理员"], "hidden-page": ["隐藏", "后台", "暂停后台连接", "5 分钟", "中断", "弹出"], "keep-connected": ["Pro", "崩溃", "3 分钟", "长时间回复"] } }
---
每个 Home Assistant 用户在每个浏览器中有一个对话，保存在此浏览器中，因此重新加载后仍会存在。各标签页共用它。最新的消息（在[{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory)范围内）和工具结果会随每条消息发送给提供商。除非{{label:conversations.title}}开启，否则 Phoenix 不在服务器上保留副本。

如果两个标签页同时运行回复，保留最后完成的那个。另一个标签页运行回复时，此标签页会在消息框上方提示。

相关：[{{label:agentchat.title}}](guide:window.agentChat#privacy)、[哪些数据会离开您的家](guide:topic.security#leaves-home)

## Phoenix 何时删除对话 {#deleted}

对话连续 30 天未使用后，或您在此浏览器中删除核心数据时，Phoenix 会将其删除。其他浏览器会保留各自的对话。

{{label:settings.agentcliGlobalLabel}} 或 {{label:settings.injectLabel}} 开启时，如果非管理员在此浏览器中登录，Phoenix 也会删除它。两者都关闭时，Phoenix 不会为此人加载，对话会保留。

## 隐藏的页面 {#hidden-page}

页面隐藏 5 分钟后，Home Assistant 会关闭它的连接，正在进行的回复也会中断。如需长时间回复，请让页面保持可见，或在 Home Assistant 个人资料中关闭 **暂停后台连接**。{{label:agentchat.title}} 弹出时，它后面的主页面同样如此。

### 保持回复连接 {{pro}} {#keep-connected}

回复进行期间，Phoenix MCP Pro 会关闭“暂停后台连接”，因此您在回复期间隐藏的页面会保持连接。回复结束后，Phoenix 会重新打开该选项。如果页面崩溃，该选项会一直关闭，直到 Phoenix 在此浏览器中再次加载，并且至少会关闭 3 分钟。

如果您发送消息时主页面已经隐藏，回复仍可能中断。
