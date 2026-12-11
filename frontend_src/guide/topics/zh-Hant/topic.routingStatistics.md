---
{ "id": "topic.routingStatistics", "title": "閱讀路由統計", "parent": "window.settingsChat", "order": 2, "keywords": ["計數", "百分比", "Token", "用量", "重設"] }
---
路由統計顯示 Phoenix 有多少次在沒有使用您的 AI 模型的情況下處理了訊息，以及決策提供者和您的 AI 模型使用了多少 Token。{{label:agentchat.title}}、{{label:settings.voiceCard}}和「評估」操作分別計數。

## 總體數字 {#headline}

頂端的百分比是由句子比對或決策提供者處理的訊息所佔比例。它越高，您需要付費讓 AI 模型處理的訊息就越少。

## 計數 {#counts}

每則訊息依其結束方式計數。「{{label:routingStats.provider}}」這一列是例外，因為它會統計任何時候使用過您的 AI 模型的每則訊息。

如果句子比對詢問您指的是哪個裝置，Phoenix 會計入您的回答，而不是引出這個問題的訊息。

- {{label:routingStats.local}}：由 Home Assistant 的句子比對完成。
- {{label:routingStats.decision}}：由 Phoenix 透過決策提供者完成。
- {{label:routingStats.provider}}：您的 AI 模型參與過，無論之後發生了什麼。
- {{label:routingStats.pending}}：回覆表明該請求正在等待您的核准。您做出決定後，計數不會改變。
- {{label:routingStats.failed}} 和 {{label:routingStats.cancelled}}：未完成的訊息。

使用過您的 AI 模型之後失敗、被取消，或結束時仍在等待核准的訊息會計入兩列。因此各列之和可能超過訊息總數。

## 評估 {#evaluate}

{{label:routingStats.aiTaskWindow}}視窗統計[{{label:settings.aiDecisionsHeading}}實體](guide:window.settingsHome#ai-decisions)處理的「評估」操作，不包括資料生成。頂部數字是「評估」操作的次數。

- {{label:routingStats.evaluated}}：決策提供者給出了回答。
- {{label:routingStats.refused}}：{{label:settings.aiDecisionsHeading}}實體拒絕了這次操作，例如發起者對該實體沒有控制權限，或已達到決策請求上限。
- {{label:routingStats.failed}} 和 {{label:routingStats.cancelled}}：未完成的操作。

{{label:routingStats.aiTaskWindow}}視窗只顯示決策 Token。

## Token {#tokens}

Token 列彙總決策提供者和您的 AI 模型回報的用量。提供者不一定會回報用量。沒有回報的請求會計入總數下方。

## 重新整理和重設 {#refresh-and-reset}

**{{label:common.refresh}}** 會載入最新計數。**{{label:routingStats.reset}}** 會在您確認後把此視窗的計數歸零。重設後，仍在處理中的訊息不會被計入。

計數在重新啟動後仍會保留。在[{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core)中刪除核心資料會清除它們。
