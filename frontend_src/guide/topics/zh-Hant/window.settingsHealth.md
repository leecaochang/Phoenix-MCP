---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["健康", "檢查", "掃描", "模型", "門檻值", "部分"], "sectionKeywords": { "health": ["關閉", "健康工作區"], "health-model": ["帳戶", "模型", "提供者", "健康代理", "摘要", "審閱"], "thresholds": ["電池", "離線", "閒置", "資料庫"], "sections": ["關閉某個部分"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
開啟或關閉健康檢查，選擇它使用的模型，並設定它排序所用的門檻值。所有管理員共用這些設定。變更從下一次掃描開始生效。

## {{label:settings.healthEnableLabel}} {#health}

顯示[健康工作區](guide:workspace.health)。預設開啟。

關閉後會隱藏該工作區，停止正在執行的掃描，並結束每位管理員的健康存取權限。上次的報告、被忽略的發現和這些設定會保留，供你再次開啟時使用。

## {{label:health.securityEnableLabel}} {#security}

讓每次掃描都包含安全檢查。它檢查誰能從哪裡登入 Home Assistant、有什麼變化，以及它能透過什麼方式存取。它還會找出寫在檔案中的秘密，並檢查 Phoenix 本身的存取。預設開啟。它的部分列在 **{{label:health.setSections}}** 中的 **{{label:health.securityTitle}}** 下。

它的發現只做解釋，從不由 AI 模型判斷。雲端的 AI 模型看到的版本隱藏了名稱和位址；家中伺服器上的模型看到原樣。

## 模型 {#health-model}

**{{label:health.setAccount}}** 和 **{{label:health.setModel}}** 選擇健康代理在 Agent Chat 中使用的 AI 帳戶，以及[審閱](guide:window.healthSummary#review)並總結每次掃描的帳戶。預設的 **{{label:health.setAccountChat}}** 使用 Agent Chat 目前設定的帳戶和模型。

請選擇能處理長回答的帳戶：代理會一次讀取許多發現。

## 門檻值 {#thresholds}

**{{label:health.sectionBatteries}}** 下：

- **{{label:health.setBatteryHigh}}**：1 至 365（預設 14）。
- **{{label:health.setBatteryMedium}}**：1 至 730（預設 60）。
- **{{label:health.setBatteryEmpty}}**：0 至 50（預設 10）。

**{{label:health.setChecksTitle}}** 下：

- **{{label:health.setOfflineGrace}}**：5 至 10080（預設 60）。電池裝置在兩次回報之間會休眠，因此時間延長為四倍。
- **{{label:health.setAutomationIdle}}**：0 至 3650（預設 90）。設為 0 即關閉此檢查。
- **{{label:health.setDatabaseWindow}}**：1 天（預設）或 7 天。

## 部分 {#sections}

展開 **{{label:health.setSections}}** 即可看到每個部分的開關。關閉某個部分後，每次掃描都會略過它。它在涵蓋範圍清單中顯示為已關閉。

**{{label:health.sectionOutside}}** 是唯一會聯絡家外服務的部分，因此在你開啟之前保持關閉。它把自訂整合所用套件的名稱和版本傳送給 OSV（一個公開的已知漏洞資料庫）。它還會從 Home Assistant 網站讀取版本資訊，不傳送任何關於你家的資訊。

開啟安全檢查時，它還會每月下載一次 DB-IP 的免費位置資料。登入位址在家中查詢，因此沒有任何位址離開你的網路。

## {{label:health.placesTitle}} {#places}

開啟安全檢查後，這裡列出每位使用者最近 90 天登入過的公用位址。來自其他公用位址的登入會被回報為新地點。

**{{label:health.placesForget}}** 刪除一個位址，**{{label:health.placesForgetUser}}** 刪除一位使用者的全部位址。來自已忘記位址的登入會在下一次檢查時再次被回報。**{{label:health.placesForgetAll}}** 刪除所有位址，下一次檢查會重新學習它們而不回報。只會改變 Phoenix 自己的紀錄，因此不需要核准。
