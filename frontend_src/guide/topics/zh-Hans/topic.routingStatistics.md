---
{ "id": "topic.routingStatistics", "title": "阅读路由统计", "parent": "window.settingsChat", "order": 2, "keywords": ["计数", "百分比", "token", "用量", "重置"] }
---
路由统计显示 Phoenix 有多少次在没有使用你的 AI 模型的情况下处理了消息，以及决策提供商和你的 AI 模型使用了多少 token。Agent Chat、语音智能体和“评估”操作分别计数。

## 总体数字 {#headline}

顶部的百分比是由句子匹配或决策提供商处理的消息占比。它越高，你需要付费让 AI 模型处理的消息就越少。

## 计数 {#counts}

每条消息按其结束方式计数。“{{label:routingStats.provider}}”这一行是例外，因为它会统计任何时候使用过你的 AI 模型的每条消息。

- {{label:routingStats.local}}：由 Home Assistant 的句子匹配完成。
- {{label:routingStats.decision}}：由 Phoenix 通过决策提供商完成。
- {{label:routingStats.provider}}：你的 AI 模型参与过，无论之后发生了什么。
- {{label:routingStats.pending}}：回复表明该请求正在等待你的审批。你做出决定后，计数不会改变。
- {{label:routingStats.failed}} 和 {{label:routingStats.cancelled}}：未完成的消息。

使用过你的 AI 模型之后失败、被取消，或结束时仍在等待审批的消息会计入两行。因此各行之和可能超过消息总数。

## 评估 {#evaluate}

{{label:routingStats.aiTaskWindow}}窗口统计[{{label:settings.aiDecisionsHeading}}实体](guide:window.settingsHome#ai-decisions)处理的“评估”操作，不包括数据生成。顶部数字是“评估”操作的次数。

- {{label:routingStats.evaluated}}：决策提供商给出了回答。
- {{label:routingStats.refused}}：{{label:settings.aiDecisionsHeading}}实体拒绝了这次操作，例如发起者对该实体没有控制权限，或已达到决策请求上限。
- {{label:routingStats.failed}} 和 {{label:routingStats.cancelled}}：未完成的操作。

{{label:routingStats.aiTaskWindow}}窗口只显示决策 token。

## Token {#tokens}

Token 行汇总决策提供商和你的 AI 模型报告的用量。提供商并不总是报告用量。没有报告的请求会计入总数下方。

## 刷新和重置 {#refresh-and-reset}

**{{label:common.refresh}}** 会加载最新计数。**{{label:routingStats.reset}}** 会在你确认后把这个窗口的计数归零。重置后，仍在处理中的消息不会被计入。

计数在重启后仍会保留。在[{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core)中删除核心数据会清除它们。
