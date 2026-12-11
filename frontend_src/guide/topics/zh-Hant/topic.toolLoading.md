---
{ "id": "topic.toolLoading", "title": "分批載入工具", "parent": "window.settingsProviders", "order": 12, "keywords": ["load_tools", "延遲載入", "工具搜尋", "Token", "工具太多", "上下文"], "sectionKeywords": { "parts": ["常用工具", "工具群組"], "effect": ["費用", "多一步", "權限"] } }
---
[{{label:settings.toolLoadingLabel}}](guide:window.settingsProviders#tool-loading)決定 Phoenix 何時把存取金鑰的工具分批交給帳戶的模型，而不是一次全部傳送。

## 模型得到什麼 {#parts}

Phoenix 只傳送一小組常用工具，其餘工具依群組列出。請求需要時，模型會載入更多工具。

有些提供者每個請求最多只接受 128 個工具，Phoenix 對另外幾個提供者也採用同樣的上限。對所有這些提供者，只要金鑰的工具超過 128 個，無論如何設定，Phoenix 都會分批載入工具。

相關：[工具上限](guide:topic.aiProviders#tool-limits)

## 帶來的變化 {#effect}

分批載入讓每個請求傳送的 Token 更少。請求需要尚未載入的工具時，會多一步。如果金鑰的工具沒有超出提供者的上限，{{label:settings.voiceCard}}一開始就帶有裝置控制工具，因此語音命令不用等這一步。

分批載入工具不會給模型更多權限，Phoenix 照常檢查每次呼叫。
