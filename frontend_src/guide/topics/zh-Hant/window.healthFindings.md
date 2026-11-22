---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["問題", "清單", "嚴重程度"], "sectionKeywords": { "list": ["嚴重程度", "高", "中", "低", "分組"], "filters": ["搜尋", "部分"], "ask": ["代理", "修復", "選擇"] } }
---
上次掃描發現的每個問題，最嚴重的排在最前。選擇一個即可在 [{{label:health.detailsTitle}}](guide:window.healthDetails) 中查看。

## 清單 {#list}

嚴重程度取決於問題多快會造成故障以及影響範圍，而不是單純的數值。兩週內耗盡的電池即使在 40% 也是高，而電量 15% 但幾乎不下降的電池是低。

當同一類型的發現超過八個時，例如許多統計資料有相同的問題，它們會合併為一列。選擇該列即可查看全部。

被[審閱](guide:window.healthSummary#review)判斷為對這個家來說正常的發現（例如過季後拔掉的裝飾燈）會合併為末尾的一列 **{{label:health.verdictExpected}}**。它們仍會列出，但不計入計數和工具列徽章。選擇該列即可查看每一個及其理由。

原因相同的問題合併為一個發現。當集線器或整合停止運作時，它的發現會列出其背後的裝置，而不是每個裝置一個發現。

## 篩選 {#filters}

只顯示一個部分或一種嚴重程度，或依名稱、問題或區域搜尋。被忽略的發現會離開清單；可在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中查看。

工具列還可以在工作區上方開啟 [{{label:health.ignoredTitle}}](guide:window.healthIgnored)、[{{label:health.exclusionsTitle}}](guide:window.healthExclusions) 和 [{{label:settings.healthLabel}}](guide:window.settingsHealth) 設定。

## 詢問代理 {#ask}

選擇 **{{label:health.selectMany}}**，勾選發現，然後將它們傳送給 Agent Chat 中的健康代理。代理讀取每個發現，加以解釋，並提出它能做的修復。每項修復都在 [{{label:shell.tabApprovals}}](guide:workspace.approvals) 中等待你的核准，一起提出的修復會組成[一個計畫](guide:window.review#health-plan)。
