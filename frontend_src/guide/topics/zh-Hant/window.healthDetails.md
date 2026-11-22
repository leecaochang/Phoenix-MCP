---
{ "id": "window.healthDetails", "title": "{{label:health.detailsTitle}}", "parent": "workspace.health", "order": 3, "keywords": ["證據", "電池圖表", "修復"], "sectionKeywords": { "evidence": ["失效的參照", "電池", "圖表", "剩餘天數", "控制來源", "自動化"], "actions": ["詢問", "忽略", "再次檢查", "開啟"], "judgement": ["判斷", "可能正常", "需要處理", "推翻", "理由"] } }
---
單一發現：哪裡出了問題、從何時開始，以及你可以採取的措施。

## 證據 {#evidence}

詳細資訊取決於問題：失敗整合背後的裝置、一段日誌摘錄，或待處理更新的版本。

失效的參照會列出已不存在的實體、仍存在的相似實體，以及儀表板中的卡片路徑。自訂卡片中的參照只是可能失效，因為其欄位不一定是實體 ID。如果替換對象不明確，代理會先詢問你再選擇。

控制路徑發現會列出驅動該裝置的每個自動化、它執行的操作、經過的場景、腳本或目標，以及執行時間。請在這些自動化中進行修復。

電池會顯示過去 90 天的電量，以及一條虛線，標出其趨勢到達耗盡電量的位置。當電池開始更快耗電時，虛線會依最近一週的趨勢繪製。

將滑鼠停在圖表上，或聚焦圖表後使用方向鍵，即可讀取某一天的數值。以大幅階梯方式回報、或會充電再放電的電池不顯示預測。

## 審閱 {#judgement}

[審閱](guide:window.healthSummary#review)的判斷及其理由。審閱改變了嚴重程度時，旁邊會顯示規則給出的嚴重程度。如果這個發現與其他發現有共同原因，也會寫明。

**{{label:health.markFine}}** 和 **{{label:health.markReal}}** 為所有管理員設定你自己的判斷；**{{label:health.markReal}}** 還會恢復規則給出的嚴重程度。**{{label:health.useReviewerVerdict}}** 移除你的判斷。你的判斷在該發現存在期間一直有效，其間模型不會再審閱這個發現。

## 操作 {#actions}

- **{{label:health.askAgent}}** 將該發現傳送給健康代理，由其提出修復方案。當 Phoenix 無法修復該發現時，此按鈕變為 **{{label:health.askExplain}}**。
- **{{label:health.openInHa}}** 在 Home Assistant 中開啟該項目。
- **{{label:health.checkAgain}}** 再次掃描此發現所在的部分。需要你的健康存取權限。
- **{{label:health.ignore}}** 為每位管理員隱藏該發現：直到它發生變化、7 天，或直到你再次顯示它。

關於 MESA 禁止之裝置的發現不會交給代理。請自行修復。

已核准的修復執行後，Phoenix 會再次檢查該發現。只有問題消失後才顯示 **{{label:health.statusFixed}}**。韌體更新在裝置重新啟動期間最多觀察 10 分鐘。
