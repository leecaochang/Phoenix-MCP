---
{ "id": "topic.healthCharts", "title": "發現圖表", "parent": "window.healthDetails", "order": 10, "keywords": ["圖表", "曲線", "歷史"], "sectionKeywords": { "battery": ["電池圖表", "剩餘天數", "虛線", "趨勢"], "other": ["讀數卡住", "讀數", "離線", "斷線", "每小時狀態", "資料庫"] } }
---
[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)中的一些發現，在「{{label:health.sectionEvidence}}」部分帶有圖表。

## 電池 {#battery}

電池發現會繪製過去 90 天的電量圖表，並以一條虛線標出其趨勢到達 [{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds) 中設定之電量的位置。

## 其他發現 {#other}

- 讀數卡住或超出常見範圍時，圖表會顯示感測器過去 14 天的讀數。對於超出範圍的讀數，圖表還會標出這類感測器常見範圍的最低值和最高值。
- 斷線和離線裝置會顯示最多過去 14 天，每天一列。裝置每次離線都有一個標記，因此每晚同一時間的斷線會上下對齊。
- 對於斷線，發現只統計掃描前 7 天內持續 30 分鐘或更短的斷線，圖表會醒目顯示這些斷線。
- 塞滿資料庫的實體會以圖表顯示它在過去 7 天每小時記錄了多少筆狀態。

如果裝置的歷史記錄更短，圖表會從其歷史記錄開始的地方開始。如果那時裝置已經離線，圖表無法知道它何時離線。圖表會說裝置在其歷史記錄涵蓋的全部天數裡都處於離線狀態，它顯示的離線時長是最少的可能時長。
