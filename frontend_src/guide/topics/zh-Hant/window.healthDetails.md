---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["依據", "電池圖表", "修復"], "sectionKeywords": { "step": ["上一筆", "下一筆", "記錄"], "evidence": ["詳細資訊", "圖表", "日誌摘錄", "當機"], "judgement": ["判斷", "可能正常", "需要處理", "推翻"], "actions": ["工具列", "跟進", "詢問", "忽略", "重新檢查", "開啟", "審閱", "移除", "建議的分區", "分組"] } }
---
這個視窗顯示單一發現：哪裡出了問題、從何時開始，以及該怎麼處理。

左側顯示發現涉及的對象、判斷、問題，以及「{{label:health.sectionTodo}}」和「{{label:health.sectionWhy}}」兩個部分。「{{label:health.sectionEvidence}}」部分在右側；視窗較窄時，它會移到其餘內容下方。

要讓一側更寬，拖曳兩側之間的分隔線，或聚焦分隔線後按左右方向鍵。每一側至少保留四分之一寬度。工作區會為每個發現保留分隔線的位置，直到您選擇 **{{label:workspace.restoreOriginal}}**，它會把分隔線放回中間。

對於包含多個發現的列，視窗會在依據的位置列出這些發現。選擇某個發現的名稱即可開啟它。

相關：[維護檢查](guide:topic.healthChecks)、[無線網路檢查](guide:topic.healthRadio)、[安全檢查](guide:topic.healthSecurity)

## 依據 {#evidence}

依問題而定，您會看到一段日誌摘錄、待處理更新的版本和版本資訊，或整合失敗的原因及其背後的裝置。如果 Home Assistant 有翻譯，原因會用您的語言顯示。如果 Home Assistant 指明了它的某個修復項所屬的整合，您也會看到該整合。

日誌摘錄、當機詳情和修復項文字會完整顯示，包括檔案路徑。智慧體和 AI 模型拿到的是一份副本，Phoenix 會把其中每個路徑取代為 `<redacted-path>` 之類的預留位置。

回報問題（例如故障或錯誤）的裝置，很少會說得更多。它的發現會顯示所屬整合以及該裝置的其他讀數，這些讀數往往能說明原因。

對於當機，您會看到 Home Assistant 何時當機以及當機發生在其程式碼的哪個位置。Home Assistant 會一直保留當機報告，直到您刪除它們，所以在您刪除之前，舊的當機會一直是一項發現。

選擇實體 ID 可在 Home Assistant 中開啟其設定，選擇其複製按鈕可複製它。選擇日誌摘錄中提到的裝置，可開啟其裝置頁面。

有些發現帶有圖表，例如電池發現或讀數卡住的發現。要查看某個點的數值，請將滑鼠停在圖表上，或聚焦圖表後使用方向鍵。要一次查看所有數值，請選擇 **{{label:health.chartTable}}**。

相關：[發現圖表](guide:topic.healthCharts)

## 審閱 {#judgement}

如果[審閱](guide:topic.healthReview#verdicts)判斷了該發現，頂部一列會顯示它的判斷，「{{label:health.sectionWhy}}」部分會顯示它提供的理由。

審閱可能會出錯。如果它把真正的問題判斷為「{{label:health.verdictExpected}}」，請選擇 **{{label:health.markReal}}**，這也會讓嚴重程度恢復為規則給出的值。如果它標記的是您家中正常的情況，請選擇 **{{label:health.markFine}}**。只有判斷為「{{label:health.verdictExpected}}」時，工具列才會顯示 **{{label:health.markReal}}**。其他判斷都顯示 **{{label:health.markFine}}**。

如果您同意審閱的結果，請選擇 **{{label:health.useReviewerVerdict}}**，移除管理員的判斷並重新顯示審閱的判斷。審閱會略過帶有管理員判斷的發現。如果設有該判斷期間執行過掃描，該發現在下次審閱之前不會顯示任何判斷。只有發現帶有管理員判斷時，這個按鈕才會出現。

相關：[發現的判斷](guide:topic.healthVerdicts)

## 在發現之間切換 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 會依 **{{label:health.findings}}** 目前顯示的順序移動，包括展開的分組中的各列。

## 操作 {#actions}

工具列顯示適用於這個發現的操作。對於包含多個發現的一列，其操作會一次套用到所有這些發現。

- 選擇 **{{label:health.toolAsk}}**，讓健康檢查智慧體提出修復方案供您核准。如果 Phoenix 沒有修復方式，智慧體會改為解釋該發現。護欄隱藏的裝置，智慧體看不到，請自行修復其發現。
- 對於某些單一發現，工具列會顯示該修復自己的按鈕（例如 **{{label:health.rebuildRoutes}}**），而不是 **{{label:health.toolAsk}}**。選擇它即可把修復加入佇列。
- 當修復需要替換缺少的對象時，請選擇 **{{label:health.chooseReplacement}}**，選擇要改用的實體，再選擇 **{{label:health.replace}}** 將修復加入佇列。
- 要自行修復，請選擇 **{{label:health.toolOpenInHa}}**。如果發現與 Phoenix 自己的存取金鑰有關，請改為選擇 **{{label:health.viewAccessKey}}**，並在{{label:shell.tabAccessKeys}}中修正該金鑰。
- 自行修復後，選擇 **{{label:health.checkAgain}}** 再次掃描此發現所在的類別。如果健康存取已關閉，Phoenix 會先請您開啟。
- 修復加入佇列後，**{{label:health.reviewApproval}}** 會在{{label:shell.tabApprovals}}中開啟該請求。
- 您核准後，**{{label:health.removeOne}}** 會刪除未使用的輔助項目或腳本、沒有實體的裝置，或其整合已不再提供的遺留實體。Phoenix 無法找回已移除的裝置或遺留實體。
- 在 Phoenix MCP Pro 中，**{{label:health.removeOne}}** 還會刪除您手動安裝且未使用的自訂整合。Phoenix 無法找回它。
- **{{label:health.removeAllName}}** 會刪除一組遺留實體，每 500 個使用一次核准。
- 對於沒有分區的裝置，**{{label:health.setSuggestedAreasName}}** 會把每個裝置移到其名稱暗示的分區，每 100 個使用一次核准。如果名稱沒有暗示分區，或暗示多個，請自行設定，或詢問智慧體。
- **{{label:health.ignore}}** 會在您選擇的期間內為每位管理員隱藏該發現。**{{label:health.ignoreUntilChanged}}** 會在問題有所變化時讓它回來，**{{label:health.ignoreAlways}}** 則讓它保持隱藏，直到您在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中再次顯示它。

用修復自己的按鈕把修復加入佇列時，{{label:agentchat.title}} 會直接開啟該修復，不會詢問模型。請在那裡核准或拒絕它，就像處理 **{{label:health.toolAsk}}** 得到的修復一樣。如果您離開聊天，該修復仍會等待。如果 Phoenix 無法將修復加入佇列（例如護欄拒絕它），{{label:agentchat.title}} 會告訴您原因。

緊急停止開關開啟時，{{label:health.toolAsk}}、{{label:health.checkAgain}}和各項修復都無法使用，但您仍然可以忽略發現和變更判斷。更新的版本資訊也不會顯示。

已核准的修復執行後，Phoenix 會再次檢查該發現，只有問題消失後才顯示「{{label:health.statusFixed}}」。韌體更新後，Phoenix 最多等待 10 分鐘，讓裝置以新版本重新上線。
