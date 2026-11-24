---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["證據", "電池圖表", "修復"], "sectionKeywords": { "evidence": ["詳細資訊", "電池圖表", "剩餘天數", "虛線"], "judgement": ["判斷", "可能正常", "需要處理", "推翻", "理由"], "actions": ["詢問", "忽略", "重新檢查", "開啟", "審閱", "移除", "建議的區域"] } }
---
這個視窗顯示單一發現：哪裡出了問題、從何時開始，以及該怎麼處理。

相關：[維護檢查](guide:topic.healthChecks)、[無線網路檢查](guide:topic.healthRadio)、[安全檢查](guide:topic.healthSecurity)

## 證據 {#evidence}

依問題而定，你會看到失敗整合背後的裝置、一段日誌摘錄，或待處理更新的版本。

電池發現會繪製過去 90 天的電量圖表，並以一條虛線標出其趨勢到達 [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds) 中設定之電量的位置。要查看某一天的電量，請將滑鼠停在圖表上，或聚焦圖表後使用方向鍵。

## 審閱 {#judgement}

你會看到[審閱](guide:window.healthSummary#review)的判斷，以及模型提供的理由（如果有）。審閱改變了嚴重程度時，你也會看到掃描規則給出的嚴重程度。如果這個發現與其他發現有共同原因，審閱會寫明，而且它從不判斷安全發現。

如果你不同意審閱，請選擇 **{{label:health.markFine}}** 或 **{{label:health.markReal}}**。你的判斷會為所有管理員取代審閱的判斷，**{{label:health.markReal}}** 還會恢復規則給出的嚴重程度。你的判斷在該發現存在期間一直有效，其間模型不會再審閱這個發現。

一個發現只保留一位管理員的判斷，以最後設定的人為準。要恢復審閱的判斷，請選擇 **{{label:health.useReviewerVerdict}}**，即使該判斷是另一位管理員設定的，也會被移除。

## 操作 {#actions}

- 選擇 **{{label:health.askAgent}}**，讓健康檢查智慧體提出修復方案供你核准。如果 Phoenix 沒有修復方式，按鈕會改為 **{{label:health.askExplain}}**。對於 MESA 禁止的裝置，代理看不到該發現，請自行修復。
- 要自行修復該項目，請選擇 **{{label:health.openInHa}}**。
- 自行修復後，選擇 **{{label:health.checkAgain}}** 再次掃描此發現所在的部分。這需要你的健康檢查存取。
- 修復加入佇列後，**{{label:health.reviewApproval}}** 會在{{label:shell.tabApprovals}}中開啟該請求。
- 你核准後，**{{label:health.removeOne}}** 會刪除整合已不再提供的實體，或未使用的輔助項目或腳本。Phoenix 無法復原已移除的遺留實體。對於一組遺留實體，**{{label:health.removeAllName}}** 會以一次核准把它們全部移除。
- 對於沒有區域的裝置，**{{label:health.setSuggestedAreasName}}** 會以一次核准，把每個裝置移到其名稱所指的那一個區域。如果名稱沒有指出區域或指出多個區域，請自行設定該裝置的區域，或詢問代理。
- **{{label:health.ignore}}** 會在你選擇的期間內為每位管理員隱藏該發現。**{{label:health.ignoreUntilChanged}}** 會在問題有所變化時讓它回來，**{{label:health.ignoreAlways}}** 則讓它保持隱藏，直到你在 [{{label:health.ignoredTitle}}](guide:window.healthIgnored) 中再次顯示它。

已核准的修復執行後，Phoenix 會再次檢查該發現，只有問題消失後才顯示「{{label:health.statusFixed}}」。韌體更新後，Phoenix 最多等待 10 分鐘，讓裝置以新版本重新上線。
