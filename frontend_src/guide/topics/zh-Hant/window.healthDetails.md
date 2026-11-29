---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["證據", "電池圖表", "修復"], "sectionKeywords": { "step": ["上一筆", "下一筆", "記錄"], "evidence": ["詳細資訊", "電池圖表", "剩餘天數", "虛線", "圖表", "讀數", "離線", "每小時狀態"], "judgement": ["判斷", "可能正常", "需要處理", "推翻", "理由"], "actions": ["工具列", "跟進", "詢問", "忽略", "重新檢查", "開啟", "審閱", "移除", "建議的區域", "分組"] } }
---
這個視窗顯示單一發現：哪裡出了問題、從何時開始，以及該怎麼處理。

左側顯示發現涉及的對象、判斷、問題，以及「{{label:health.sectionTodo}}」和「{{label:health.sectionWhy}}」兩個部分。「{{label:health.sectionEvidence}}」部分在右側；視窗較窄時，它會移到其餘內容下方。

要讓一側更寬，拖曳兩側之間的分隔線，或聚焦分隔線後按左右方向鍵。每一側至少保留四分之一寬度。工作區會為每個發現保留分隔線的位置，直到你選擇 **{{label:workspace.restoreOriginal}}**，它會把分隔線放回中間。

對於包含多個發現的列，視窗會在證據的位置列出這些發現。選擇某個發現的名稱即可開啟它。

相關：[維護檢查](guide:topic.healthChecks)、[無線網路檢查](guide:topic.healthRadio)、[安全檢查](guide:topic.healthSecurity)

## 證據 {#evidence}

依問題而定，你會看到一段日誌摘錄、待處理更新的版本和發行說明，或整合失敗的原因及其背後的裝置。如果 Home Assistant 有翻譯，原因會用你的語言顯示。如果 Home Assistant 指明了它的某個修復所屬的整合，你也會看到該整合。

日誌摘錄、當機詳情和修復文字會完整顯示，包括檔案路徑。智慧體和 AI 模型拿到的是一份副本，Phoenix 會把其中每個路徑替換為 `<redacted-path>` 之類的預留位置。

回報問題（例如故障或錯誤）的裝置，很少會說得更多。它的發現會顯示所屬整合以及該裝置的其他讀數，這些讀數往往能說明原因。

對於當機，你會看到 Home Assistant 何時當機以及當機發生在其程式碼的哪個位置。Home Assistant 會一直保留當機報告，直到你刪除它們，所以在你刪除之前，舊的當機會一直是一項發現。

選擇實體 ID 可在 Home Assistant 中開啟其設定，選擇其複製按鈕可複製它。日誌摘錄中提到的裝置會開啟其裝置頁面。

電池發現會繪製過去 90 天的電量圖表，並以一條虛線標出其趨勢到達 [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds) 中設定之電量的位置。

其他一些發現也有圖表：

- 讀數卡住或超出常見範圍時，圖表會顯示感測器過去 14 天的讀數。對於超出範圍的讀數，圖表還會標出這類感測器常見範圍的最低值和最高值。
- 斷線和離線裝置會顯示過去 14 天，每天一列。裝置每次離線都有一個標記，因此每晚同一時間的斷線會上下對齊。
- 對於斷線，發現只統計掃描前 7 天內持續 30 分鐘或更短的斷線，圖表會醒目顯示這些斷線。
- 塞滿資料庫的實體會以圖表顯示它在過去 7 天每小時記錄了多少筆狀態。

要查看某個點的數值，請將滑鼠停在圖表上，或聚焦圖表後使用方向鍵。要一次查看所有數值，請選擇 **{{label:health.chartTable}}**。

## 審閱 {#judgement}

如果[審閱](guide:window.healthSummary#review)判斷該發現確有問題，頂部一列會顯示「{{label:health.verdictReal}}」。如果審閱改變了嚴重程度，你看到的就是審閱給出的嚴重程度。

判斷為「{{label:health.verdictExpected}}」時，它會取代嚴重程度；判斷為「{{label:health.verdictUnsure}}」時，它會顯示在嚴重程度旁邊。如果審閱提供了理由，「{{label:health.sectionWhy}}」部分會顯示它。

對於許多問題，「{{label:health.sectionWhy}}」部分還會說明它們通常由什麼引起，或者為什麼重要。判斷為「{{label:health.verdictExpected}}」時，它會省略這部分，只顯示審閱給出的理由。

審閱從不判斷安全發現。

如果判斷為「{{label:health.verdictExpected}}」，「{{label:health.sectionTodo}}」部分會說明目前無需操作，並給出問題持續發生時應採取的步驟。

審閱也可能指出幾個發現共有的原因。在[摘要](guide:window.healthSummary#review)中，該原因會作為標題，列在它所解釋的那組發現上方。只有當審閱沒有給該發現單獨的理由時，「{{label:health.sectionWhy}}」部分才會顯示這個共同原因。

審閱可能會出錯。如果它把真正的問題判斷為「{{label:health.verdictExpected}}」，請選擇 **{{label:health.markReal}}**，這也會恢復規則給出的嚴重程度。如果它標記的是你家中正常的情況，請選擇 **{{label:health.markFine}}**。只有判斷為「{{label:health.verdictExpected}}」時，工具列才會顯示 **{{label:health.markReal}}**；其他判斷都顯示 **{{label:health.markFine}}**。

你的判斷會為所有管理員取代審閱的判斷，並在該發現存在期間一直有效。只要你的判斷還在，之後的審閱都會略過這個發現。

一個發現只保留一位管理員的判斷，以最後設定的人為準。如果你同意審閱的結果，請選擇 **{{label:health.useReviewerVerdict}}**，移除該判斷並重新顯示審閱的判斷。只有發現帶有管理員判斷時，這個按鈕才會出現。

## 在發現之間切換 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 會依 **{{label:health.findings}}** 目前顯示的順序移動，包括展開的分組中的各列。

## 操作 {#actions}

視窗頂端的工具列顯示適用於這個發現的操作。對於包含多個發現的一列，其操作會一次套用到所有這些發現。

- 選擇 **{{label:health.toolAsk}}**，讓健康檢查智慧體提出修復方案供你核准；如果 Phoenix 沒有修復方式，則由它解釋該發現。對於 MESA 禁止的裝置，代理看不到該發現，請自行修復。
- 要自行修復，請選擇 **{{label:health.toolOpenInHa}}**。對於 Phoenix 自己的存取金鑰，**{{label:health.viewAccessKey}}** 會在{{label:shell.tabAccessKeys}}中開啟該金鑰。
- 自行修復後，選擇 **{{label:health.checkAgain}}** 再次掃描此發現所在的類別。如果健康檢查存取已關閉，它會先請你開啟。
- 修復加入佇列後，**{{label:health.reviewApproval}}** 會在{{label:shell.tabApprovals}}中開啟該請求。
- 你核准後，**{{label:health.removeOne}}** 會刪除整合已不再提供的實體，或未使用的輔助項目或腳本。Phoenix 無法復原已移除的遺留實體。**{{label:health.removeAllName}}** 會移除一組遺留實體，每 500 個使用一次核准。
- 對於沒有區域的裝置，**{{label:health.setSuggestedAreasName}}** 依名稱把裝置移到對應區域，每 100 個一次核准。名稱未指出區域或指出多個區域時，請自行設定區域，或詢問代理。
- **{{label:health.ignore}}** 會在你選擇的期間內為每位管理員隱藏該發現。**{{label:health.ignoreUntilChanged}}** 會在問題有所變化時讓它回來，**{{label:health.ignoreAlways}}** 則讓它保持隱藏，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中再次顯示它。

緊急停止開關開啟時，{{label:health.toolAsk}}、{{label:health.checkAgain}}和各項修復都無法使用，但你仍然可以忽略發現和變更判斷。更新的版本資訊也不會顯示。

已核准的修復執行後，Phoenix 會再次檢查該發現，只有問題消失後才顯示「{{label:health.statusFixed}}」。韌體更新後，Phoenix 最多等待 10 分鐘，讓裝置以新版本重新上線。
