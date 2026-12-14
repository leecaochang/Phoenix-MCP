---
{ "id": "window.healthFindings", "title": "{{label:health.findings}}", "parent": "workspace.health", "order": 2, "keywords": ["問題", "清單", "嚴重程度"], "sectionKeywords": {"export": ["CSV", "試算表", "Excel", "下載", "儲存"],  "list": ["嚴重程度", "高", "中", "低", "分組", "展開"], "load-more": ["更多列", "100"], "filters": ["搜尋", "類別"], "ask": ["智慧體", "修復", "選擇"] } }
---
此視窗列出上次掃描發現的問題，最嚴重的排在最前。選擇一個即可在 [{{label:health.detailsTitle}}](guide:window.healthDetails) 中查看。

## 清單 {#list}

嚴重程度取決於問題多快會造成故障以及影響範圍。使用預設的[臨界值](guide:window.settingsHealth#thresholds)時，兩週內耗盡的電池即使在 40% 也是{{label:health.severityHigh}}。電量 15% 但幾乎不下降的電池是{{label:health.severityLow}}。

當超過八個發現回報同一個問題時，例如實體已不再記錄的統計資料，它們會合併為一列。選擇該列即可一次對它們全部執行操作，或展開該列，讓每個發現各佔一列顯示。

被[審閱](guide:topic.healthReview#verdicts)判斷為對這個家來說正常的發現（例如過季後拔掉的裝飾燈）會合併為末尾的一列 **{{label:health.verdictExpected}}**。它們仍留在清單中，但嚴重程度計數和工具列徽章不計入它們。展開該列並選擇一個發現，即可查看其理由。

當集線器或整合停止運作時，會由一個發現涵蓋，並列出其背後的裝置。

## {{label:common.loadMore}} {#load-more}

清單每次顯示 100 列，一列摺疊多個發現時只算一列。選擇 **{{label:common.loadMore}}** 可再顯示 100 列。排序和 **{{label:health.exportFindings}}** 仍涵蓋所有發現，包括尚未顯示的。

## 篩選 {#filters}

可依類別、嚴重程度或種類篩選，或只顯示「{{label:health.verdictExpected}}」的發現。可依名稱、問題、分區或缺少實體的 ID 搜尋。搜尋已移除燈具的 ID，會找到仍在使用它的所有自動化和儀表板。被忽略的發現會離開清單，並出現在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中。

從工具列開啟 [{{label:health.ignoredTitle}}](guide:window.healthIgnored)、[{{label:health.scopeTitle}}](guide:window.healthScope) 和 [{{label:settings.healthLabel}}](guide:window.settingsHealth) 設定。您忽略某個發現後，工具列會顯示 {{label:health.ignoredTitle}}。

## {{label:health.exportFindings}} {#export}

把清單儲存為檔案。要選擇放入哪些發現，請先篩選清單。

公開求助時（例如在論壇發文），請使用 **{{label:health.exportReport}}**。Phoenix 會把名稱、分區和實體 ID 替換為替代名稱，並省略 Security Checkup 的發現。

**{{label:health.exportCsv}}** 會為列出的每個發現儲存一列，即使清單把多個發現摺疊成一列。

檔案把最嚴重的發現排在最前，「{{label:health.verdictExpected}}」的發現排在最後。各欄為{{label:health.exportColId}}、{{label:health.colItem}}、{{label:health.colSection}}、{{label:health.colSeverity}}、{{label:health.exportColVerdict}}、{{label:health.exportColSince}}、{{label:health.colProblem}}、{{label:health.exportColAction}}、{{label:health.colArea}}和{{label:health.colStatus}}。檔案不包含[{{label:health.detailsTitle}}](guide:window.healthDetails)中顯示的依據。

如果清單中有安全檢查的發現，Phoenix 會詢問是否把它們放入檔案。如果您打算分享檔案，請選擇「{{label:health.exportExclude}}」。

Excel 可以直接開啟該檔案。如果您的 Home Assistant 數字格式使用小數逗號（例如德文或法文），檔案會依照 Excel 的要求用分號分隔各欄。

## 詢問智慧體 {#ask}

要讓健康檢查智慧體查看某個發現，請先選擇它，然後在 [{{label:health.detailsTitle}}](guide:window.healthDetails#actions) 中選擇 **{{label:health.toolAsk}}**。對於包含多個同類發現的列，智慧體會一次收到全部發現。

{{label:shell.agentChat}} 會開啟，並把這些發現傳送給健康檢查智慧體。智慧體會解釋每個發現，並為有修復方案的發現提出修復。每項修復都在 [{{label:shell.tabApprovals}}](guide:workspace.approvals) 中等待您的核准，一起提出的修復會組成[一個計畫](guide:window.review#health-plan)。
