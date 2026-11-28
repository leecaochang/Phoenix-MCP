---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["證據", "電池圖表", "修復"], "sectionKeywords": { "step": ["上一筆", "下一筆", "記錄"], "evidence": ["詳細資訊", "電池圖表", "剩餘天數", "虛線", "圖表", "讀數", "離線", "每小時狀態"], "judgement": ["判斷", "可能正常", "需要處理", "推翻", "理由"], "actions": ["工具列", "詢問", "忽略", "重新檢查", "開啟", "審閱", "移除", "建議的區域", "分組"] } }
---
這個視窗顯示單一發現：哪裡出了問題、從何時開始，以及該怎麼處理。

相關：[維護檢查](guide:topic.healthChecks)、[無線網路檢查](guide:topic.healthRadio)、[安全檢查](guide:topic.healthSecurity)

## 證據 {#evidence}

依問題而定，你會看到一段日誌摘錄、待處理更新的版本和發行說明，或整合失敗的原因及其背後的裝置。如果 Home Assistant 有翻譯，原因會用你的語言顯示。如果 Home Assistant 指明了它的某個修復所屬的整合，你也會看到該整合。

如果問題的原因或風險不明顯，發現還會說明它通常為什麼發生，或者為什麼重要。

回報問題的感測器很少說明問題是什麼。它的發現會顯示所屬整合以及該裝置的其他讀數，這些讀數往往能說明原因。

對於當機，你會看到 Home Assistant 何時當機以及當機發生在其程式碼的哪個位置。Home Assistant 會一直保留當機報告，直到你刪除它們，所以在你刪除之前，舊的當機會一直是一項發現。

該發現背後的讀數和設定值（例如連結品質或登入封鎖門檻）收在 **{{label:health.evidenceDetails}}** 下，選擇它才會顯示。

選擇實體 ID 可在 Home Assistant 中開啟其設定，選擇其複製按鈕可複製它。日誌摘錄中提到的裝置會開啟其裝置頁面。

電池發現會繪製過去 90 天的電量圖表，並以一條虛線標出其趨勢到達 [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds) 中設定之電量的位置。

其他一些發現也有圖表：

- 讀數卡住或不可能的讀數會以圖表顯示感測器過去 14 天的讀數。對於不可能的讀數，圖表還會標出這類感測器可能的最低值和最高值。
- 斷線和離線裝置會顯示過去 14 天，每天一列。裝置每次離線都有一個標記，因此每晚同一時間的斷線會上下對齊。
- 塞滿資料庫的實體會以圖表顯示它在過去 7 天每小時記錄了多少筆狀態。

要查看某個點的數值，請將滑鼠停在圖表上，或聚焦圖表後使用方向鍵。要一次查看所有數值，請選擇 **{{label:health.chartTable}}**。

## 審閱 {#judgement}

你會看到[審閱](guide:window.healthSummary#review)的判斷，以及模型提供的理由（如果有）。審閱改變了嚴重程度時，視窗頂部顯示的就是審閱給出的嚴重程度。審閱從不判斷安全發現。

如果這個發現與其他發現有共同原因，你會看到該原因而不是理由。在[摘要](guide:window.healthSummary#review)中，該原因會作為標題，列在它所解釋的那組發現上方。

如果你不同意審閱，請選擇 **{{label:health.markFine}}** 或 **{{label:health.markReal}}**。你的判斷會為所有管理員取代審閱的判斷，**{{label:health.markReal}}** 還會恢復規則給出的嚴重程度。你的判斷在該發現存在期間一直有效，其間模型不會再審閱這個發現。

一個發現只保留一位管理員的判斷，以最後設定的人為準。要恢復審閱的判斷，請選擇 **{{label:health.useReviewerVerdict}}**，即使該判斷是另一位管理員設定的，也會被移除。

## 在發現之間切換 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 會依 **{{label:health.findings}}** 目前顯示的順序移動，包括展開的分組中的各列。

## 操作 {#actions}

視窗頂端的工具列顯示適用於這個發現的操作。對於包含多個發現的一列，其操作會一次套用到所有這些發現。

- 選擇 **{{label:health.toolAsk}}**，讓健康檢查智慧體提出修復方案供你核准；如果 Phoenix 沒有修復方式，則由它解釋該發現。對於 MESA 禁止的裝置，代理看不到該發現，請自行修復。
- 要自行修復，請選擇 **{{label:health.toolOpenInHa}}**。對於 Phoenix 自己的存取金鑰，**{{label:health.viewAccessKey}}** 會在{{label:shell.tabAccessKeys}}中開啟該金鑰。
- 自行修復後，選擇 **{{label:health.checkAgain}}** 再次掃描此發現所在的類別。這需要你的健康檢查存取。
- 修復加入佇列後，**{{label:health.reviewApproval}}** 會在{{label:shell.tabApprovals}}中開啟該請求。
- 你核准後，**{{label:health.removeOne}}** 會刪除整合已不再提供的實體，或未使用的輔助項目或腳本。Phoenix 無法復原已移除的遺留實體。對於一組遺留實體，**{{label:health.removeAllName}}** 會以一次核准把它們全部移除。
- 對於沒有區域的裝置，**{{label:health.setSuggestedAreasName}}** 會以一次核准，把每個裝置移到其名稱所指的那一個區域。如果名稱沒有指出區域或指出多個區域，請自行設定該裝置的區域，或詢問代理。
- **{{label:health.ignore}}** 會在你選擇的期間內為每位管理員隱藏該發現。**{{label:health.ignoreUntilChanged}}** 會在問題有所變化時讓它回來，**{{label:health.ignoreAlways}}** 則讓它保持隱藏，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中再次顯示它。

已核准的修復執行後，Phoenix 會再次檢查該發現，只有問題消失後才顯示「{{label:health.statusFixed}}」。韌體更新後，Phoenix 最多等待 10 分鐘，讓裝置以新版本重新上線。
