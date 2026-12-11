---
{ "id": "topic.healthReview", "title": "健康檢查審閱如何運作", "parent": "workspace.health", "order": 8, "keywords": ["審閱", "分類", "健康模型", "審閱模型"], "sectionKeywords": { "verdicts": ["判斷", "可能正常", "理由", "嚴重程度", "安全裝置"], "long-lists": ["未審閱", "長清單", "四次請求"], "fallback": ["決策提供者", "決策模型", "30 個發現", "只依掃描規則"], "automations": ["自動化", "相互抵銷", "彼此重複", "已略過"] } }
---
每次掃描結束後，健康模型會審閱這些發現。掃描規則只知道某個讀數對房間來說不可能，但模型能看出它來自烤箱。

相關：[審閱](guide:window.healthSummary#review)、[{{label:settings.healthLabel}}模型](guide:window.settingsHealth#health-model)

## 判斷 {#verdicts}

模型會為每個發現提供一句理由和一個判斷：「{{label:health.verdictReal}}」、對這個家來說「{{label:health.verdictExpected}}」，或「{{label:health.verdictUnsure}}」。它也可以調高或調低嚴重程度。

同一類的大量發現，模型會根據幾個範例一起審閱，就像{{label:health.findings}}摺疊它們一樣。「{{label:health.severityHigh}}」嚴重程度的發現和安全裝置（例如煙霧感測器和門鎖）的發現，它一律逐一審閱。

## 長清單 {#long-lists}

清單很長時，Phoenix 最多分四次請求傳送。託管提供者會同時收到這些請求，本機伺服器則逐一收到。放不下的發現保持未審閱，視窗會說明有多少個。

## 審閱失敗時 {#fallback}

如果 AI 提供者傳回錯誤，[掃描會停止](guide:window.healthSummary#scan)，您先前的結果會保留。

如果 Phoenix 無法讀取健康模型的審閱，[決策提供者](guide:window.settingsProviders#decision-provider)會為最多 30 個發現提供不附理由的判斷，最嚴重的優先。如果也沒有決策提供者，就只依掃描規則排序發現，視窗會說明這一點。

## 相互抵銷的自動化 {#automations}

審閱還會把相互抵銷或彼此重複的自動化回報為[「{{label:health.sectionControl}}」發現](guide:topic.healthChecks#control-paths)。如果 Phoenix 無法讀取模型的回答，{{label:health.coverage}}會把「{{label:health.sectionControl}}」顯示為「{{label:health.coverageSkipped}}」。
