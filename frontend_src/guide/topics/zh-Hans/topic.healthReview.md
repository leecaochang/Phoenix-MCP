---
{ "id": "topic.healthReview", "title": "健康检查审阅如何运作", "parent": "workspace.health", "order": 8, "keywords": ["审阅", "分诊", "健康模型", "审阅模型"], "sectionKeywords": { "verdicts": ["判断", "可能正常", "理由", "严重程度", "安全设备"], "long-lists": ["未审阅", "长列表", "四个请求"], "fallback": ["决策提供商", "决策模型", "30 个发现", "只按扫描规则"], "automations": ["自动化", "相互抵消", "相互重复", "已跳过"] } }
---
每次扫描结束后，健康模型会审阅这些发现。扫描规则只能看出某个读数对房间来说不可能，但模型能看出它来自烤箱。

相关：[审阅](guide:window.healthSummary#review)、[{{label:settings.healthLabel}}模型](guide:window.settingsHealth#health-model)

## 判断 {#verdicts}

对每个发现，模型会给出一句理由和一个判断：“{{label:health.verdictReal}}”、对这个家来说“{{label:health.verdictExpected}}”，或“{{label:health.verdictUnsure}}”。它也可以调高或调低严重程度。

同一类的发现很多时，模型会根据几个示例一起审阅，就像“{{label:health.findings}}”窗口折叠它们一样。“{{label:health.severityHigh}}”发现，以及有关安全设备（例如烟雾传感器和门锁）的发现，它总是逐个审阅。

## 长列表 {#long-lists}

列表很长时，Phoenix 会最多分成四个请求发送。托管提供商会同时收到这些请求，本地服务器则逐个收到。放不下的发现保持未审阅，窗口会显示有多少个。

## 审阅失败时 {#fallback}

如果 AI 提供商返回错误，[扫描会停止](guide:window.healthSummary#scan)，您之前的结果会保留。

如果 Phoenix 无法读取健康模型的审阅，[决策提供商](guide:window.settingsProviders#decision-provider)会为最多 30 个发现给出不带理由的判断，最严重的优先。如果也没有决策提供商，就只按扫描规则排序，窗口会说明这一点。

## 相互抵消的自动化 {#automations}

审阅还会把相互抵消或相互重复的自动化报告为[“{{label:health.sectionControl}}”发现](guide:topic.healthChecks#control-paths)。如果 Phoenix 无法读取模型的回答，“{{label:health.coverage}}”会把“{{label:health.sectionControl}}”显示为“{{label:health.coverageSkipped}}”。
