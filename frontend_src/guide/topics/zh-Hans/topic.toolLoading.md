---
{ "id": "topic.toolLoading", "title": "分批加载工具", "parent": "window.settingsProviders", "order": 12, "keywords": ["load_tools", "延迟加载", "工具搜索", "Token", "工具太多", "上下文"], "sectionKeywords": { "parts": ["常用工具", "工具组"], "effect": ["费用", "多一步", "权限"] } }
---
[{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading)决定 Phoenix 何时把访问密钥的工具分批交给账户的模型，而不是一次全部发送。

## 模型得到什么 {#parts}

Phoenix 只发送一小组常用工具，其余工具按组列出。请求需要时，模型会加载更多工具。

有些提供商每个请求最多只接受 128 个工具，Phoenix 对另外几个提供商也采用同样的上限。对所有这些提供商，只要密钥的工具超过 128 个，无论如何设置，Phoenix 都会分批加载工具。

相关：[工具上限](guide:topic.aiProviders#tool-limits)

## 带来的变化 {#effect}

分批加载让每个请求发送的 Token 更少。请求需要尚未加载的工具时，会多一步。如果密钥的工具没有超出提供商的上限，{{label:settings.voiceCard}}一开始就带有设备控制工具，因此语音命令不用等这一步。

分批加载工具不会给模型更多权限，Phoenix 照常检查每次调用。
