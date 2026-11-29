---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["健康", "檢查", "掃描", "模型", "門檻值", "類別", "安全", "安全檢查"], "sectionKeywords": { "health": ["關閉", "健康工作區"], "health-model": ["帳戶", "模型", "提供者", "健康檢查智慧體", "摘要", "審閱"], "thresholds": ["電池", "離線", "閒置", "資料庫"], "sections": ["關閉某個類別", "外部查詢", "OSV"], "places": ["常用登入地點", "忘記", "登入位址"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
開啟或關閉健康檢查，並選擇它使用的模型、門檻值和要掃描的類別。所有管理員共用這些設定，對門檻值和類別的變更從下一次掃描開始生效。

## {{label:settings.healthEnableLabel}} {#health}

顯示[健康工作區](guide:workspace.health)。預設開啟。

關閉後會隱藏該工作區，停止正在執行的掃描，並結束每位管理員的健康檢查存取。上次的報告、被忽略的發現和這些設定會保留，供你再次開啟時使用。

## {{label:health.securityEnableLabel}} {#security}

讓每次掃描都包含[安全檢查](guide:topic.healthSecurity#checks)。預設開啟。

它檢查誰能登入 Home Assistant、從哪裡登入，以及能如何連到它。它還會檢查你的應用程式，以及取代 Home Assistant 部分功能的自訂整合。對於寫在檔案中的秘密，該發現會顯示它的位置，但絕不顯示值。

在 **{{label:health.setSections}}** 的 **{{label:health.securityTitle}}** 下開啟或關閉它的各個類別。關閉此開關會略過這些類別，並隱藏{{label:health.placesTitle}}。

AI 模型可以解釋這些發現，但從不審閱它們，也不會把它們加入掃描摘要。雲端的 AI 模型看到的版本隱藏了名稱和位址，家中伺服器上的模型則看到原樣。

## 模型 {#health-model}

在 **{{label:health.setAccount}}** 中選擇 AI 帳戶。健康檢查智慧體在 Agent Chat 中使用它，Phoenix 也用它[審閱](guide:window.healthSummary#review)並總結每次掃描。**{{label:health.setAccountChat}}**（預設）跟隨 Agent Chat 使用的帳戶和模型。選擇其他帳戶時，請在 **{{label:health.setModel}}** 中選擇它的模型。

審閱會在每次請求中傳送許多發現，並要求為每一個發現給出判斷。請選擇能處理長請求和長回答的模型。

## 門檻值 {#thresholds}

**{{label:health.sectionBatteries}}** 下：

- **{{label:health.setBatteryHigh}}**：1 至 365（預設 14）
- **{{label:health.setBatteryMedium}}**：1 至 730（預設 60）
- **{{label:health.setBatteryEmpty}}**：0 至 50（預設 10）

**{{label:health.setChecksTitle}}** 下：

- **{{label:health.setOfflineGrace}}**：5 至 10080（預設 60）。電池裝置在兩次回報之間會休眠，因此時間延長為四倍。
- **{{label:health.setAutomationIdle}}**：自動化、腳本或輔助項目[未使用](guide:topic.healthChecks#tidy-ups)達到這麼久時，掃描會回報它。0 至 3650（預設 90）。設為 0 即關閉此檢查。
- **{{label:health.setDatabaseWindow}}**：如果某個實體在這段時間內平均每天向 Home Assistant 的[資料庫](guide:topic.healthChecks#database)寫入 1,000 列或更多，掃描會回報它。**{{label:health.setDatabaseWindowDay}}**（預設）或 **{{label:health.setDatabaseWindowWeek}}**。

## 類別 {#sections}

要在每次掃描中略過某個類別，請在 **{{label:health.setSections}}** 中關閉它的開關。{{label:health.coverage}} 隨後會將它顯示為「{{label:health.coverageOff}}」。

除了你的 AI 帳戶之外，{{label:health.sectionOutside}} 是健康檢查中唯一由 Phoenix 自己聯絡家外服務的類別。它預設關閉。它把自訂整合所用套件的名稱和版本傳送給 OSV（一個公開的已知漏洞資料庫）。

它還會讀取 Home Assistant 網站上的版本資訊，查看更新是否會破壞你使用的整合。為了檢查你手動安裝的自訂整合，它會從 GitHub 下載 HACS 已移除存放庫清單。兩者都不傳送任何關於你家的資訊。

另有兩個類別會向 Home Assistant 取得它可能從家外取得的資訊。對於「{{label:health.sectionUpdates}}」，Phoenix 會取得每個待處理更新的版本資訊，Home Assistant 可能會從 GitHub 或更新的發布者那裡下載。對於「{{label:health.sectionSystem}}」，Phoenix 會取得你的備份清單，Home Assistant 會讀取每個備份位置（例如 Home Assistant Cloud）來產生該清單。

當 {{label:health.sectionOutside}} 和安全檢查都開啟時，Phoenix 最多每月下載一次 DB-IP 的免費位置資料，而且只在掃描或 {{label:health.placesTitle}} 清單有位址需要查詢時才下載。它在家中的這份副本裡查詢這些位址，因此沒有任何位址離開你的網路。

## {{label:health.placesTitle}} {#places}

開啟安全檢查後，Phoenix 會記住每位使用者登入時使用的公用位址，並在 90 天未看到某個位址被使用後忘記它。首次掃描記下正在使用的位址之後，安全檢查會把來自其他任何公用位址的登入回報為新地點。

要變更清單順序，請選擇某個欄標題。

開啟 {{label:health.sectionOutside}} 後，每個位址都會顯示所在國家和網路提供者。選擇 **{{label:health.placesForget}}** 刪除一個位址，並在它詢問時確認。如果某個工作階段仍在使用已忘記的位址，下一次掃描會把它回報為新地點。

**{{label:health.placesForgetAll}}** 刪除所有位址，下一次掃描會重新學習它們而不回報任何位址。忘記不需要核准，因為它只改變 Phoenix 自己的紀錄。

[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)開啟時，你無法查看或忘記這些位址。
