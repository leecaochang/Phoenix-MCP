---
{ "id": "window.settingsHealth", "title": "{{label:settings.healthLabel}}", "parent": "workspace.settings", "order": 6, "keywords": ["健康", "檢查", "掃描", "模型", "臨界值", "類別", "安全", "安全檢查"], "sectionKeywords": { "health": ["關閉", "健康工作區"], "health-model": ["帳戶", "模型", "提供者", "健康檢查智慧體", "摘要", "審閱"], "thresholds": ["電池", "離線", "閒置", "資料庫"], "sections": ["關閉某個類別", "外部查詢", "OSV"], "places": ["常用登入地點", "忘記", "登入位址"] }, "covers": ["frontend_src/views/SettingsWindows.tsx", "frontend_src/views/HealthView.tsx", "frontend_src/shell/health.tsx", "custom_components/phoenix_mcp/health/store.py"] }
---
啟用或停用{{label:settings.healthLabel}}，並選擇它使用的模型、臨界值和要掃描的類別。所有管理員共用這些設定，對臨界值和類別的變更從下一次掃描開始生效。

## {{label:settings.healthEnableLabel}} {#health}

顯示[健康工作區](guide:workspace.health)。預設開啟。

停用後會隱藏該工作區，停止正在執行的掃描，並結束每位管理員的健康存取。上次的報告、被忽略的發現和這些設定會保留，供您再次啟用時使用。

## {{label:health.securityEnableLabel}} {#security}

讓每次掃描都包含[安全檢查](guide:topic.healthSecurity#checks)。預設開啟。

它檢查誰能登入 Home Assistant、從哪裡登入，以及能如何連到它。它還會檢查您的應用程式，以及取代 Home Assistant 部分功能的自訂整合。

如果機密寫在檔案中，該發現會向您顯示原樣寫出的那一行。智慧體只看到機密的位置，絕不看到它的值。

在 **{{label:health.setSections}}** 的 **{{label:health.securityTitle}}** 下啟用或停用它的各個類別。停用此開關會略過這些類別，並隱藏{{label:health.placesTitle}}。

AI 模型可以解釋這些發現，但從不審閱它們，也不會把它們加入掃描摘要。

雲端的 AI 模型看不到 IP 位址，也看不到人員、存取金鑰、權杖和自動化的名稱，但能看到檔案名稱和應用程式名稱。家中伺服器上的模型也能看到 IP 位址和這些名稱。

## 模型 {#health-model}

在 **{{label:health.setAccount}}** 中選擇 AI 提供者帳戶。健康檢查智慧體在 {{label:shell.agentChat}} 中使用它，Phoenix 也用它[審閱](guide:topic.healthReview)並總結每次掃描。**{{label:health.setAccountChat}}**（預設）跟隨 {{label:shell.agentChat}} 使用的帳戶和模型。選擇其他帳戶時，請在 **{{label:health.setModel}}** 中選擇它的模型。

審閱會在每次請求中傳送許多發現，並要求為每個發現或每組相似的發現給出判斷。請選擇能處理長請求和長回答的模型。

## 臨界值 {#thresholds}

**{{label:health.sectionBatteries}}** 下：

- **{{label:health.setBatteryHigh}}**：1 至 365（預設 14）
- **{{label:health.setBatteryMedium}}**：1 至 730（預設 60）
- **{{label:health.setBatteryEmpty}}**：0 至 50（預設 10）

**{{label:health.setChecksTitle}}** 下：

- **{{label:health.setOfflineGrace}}**：5 至 10,080（預設 60）。電池裝置在兩次回報之間會休眠，因此時間延長為四倍。
- **{{label:health.setAutomationIdle}}**：自動化、腳本或輔助項目[未使用](guide:topic.healthChecks#tidy-ups)達到這麼久時，掃描會回報它。0 至 3,650（預設 90）。設為 0 即停用此檢查。
- **{{label:health.setDatabaseWindow}}**：如果某個實體在這段時間內平均每天向 Home Assistant 的[資料庫](guide:topic.healthChecks#database)寫入 1,000 列或更多，掃描會回報它。**{{label:health.setDatabaseWindowDay}}**（預設）或 **{{label:health.setDatabaseWindowWeek}}**。

## 類別 {#sections}

要在每次掃描中略過某個類別，請在 **{{label:health.setSections}}** 中關閉它的開關。{{label:health.coverage}} 隨後會將它顯示為「{{label:health.coverageOff}}」。

除了呼叫您的 AI 提供者帳戶之外，掃描只在 {{label:health.sectionOutside}} 類別中聯絡家外的服務，該類別預設關閉。該類別把自訂整合所用套件的名稱和版本傳送給 OSV（一個公開的已知漏洞資料庫）。

它還會讀取 Home Assistant 網站上的版本資訊，查看更新是否會破壞您使用的整合。為了檢查您手動安裝的自訂整合，它會從 GitHub 下載 HACS 已移除存放庫清單。這兩個請求都不傳送任何關於您家的資訊。

另有兩個類別會向 Home Assistant 取得它可能從家外取得的資訊。對於「{{label:health.sectionUpdates}}」，Phoenix 會取得每個待處理更新的版本資訊，Home Assistant 可能會從 GitHub 或更新的發布者那裡下載。對於「{{label:health.sectionSystem}}」，Phoenix 會取得您的備份清單，Home Assistant 會讀取每個備份位置（例如 Home Assistant Cloud）來產生該清單。

當 {{label:health.sectionOutside}} 和安全檢查都啟用時，Phoenix 最多每月下載一次 DB-IP 的位置資料。如果下載失敗，Phoenix 會在隔天重試。它只在掃描或 {{label:health.placesTitle}} 清單有位址需要查詢時才下載。

它在家中的這份副本裡查詢這些位址，因此沒有任何位址離開您的網路。

相關：[Phoenix 安裝和連線的內容](guide:topic.footprint#contacts)

## {{label:health.placesTitle}} {#places}

啟用安全檢查後，Phoenix 會記住每位使用者登入時使用的公用位址，並在 90 天未看到某個位址被使用後忘記它。首次掃描記下正在使用的位址之後，安全檢查會把來自其他任何公用位址的登入回報為新地點。

要變更清單順序，請選擇某個欄標題。啟用 {{label:health.sectionOutside}} 後，每個位址都會顯示所在國家和網路擁有者。選擇 **{{label:health.placesForget}}** 刪除一個位址，並在它詢問時確認。如果某個工作階段仍在使用已忘記的位址，下一次掃描會把它回報為新地點。

**{{label:health.placesForgetAll}}** 刪除所有位址，下一次掃描會重新學習它們而不回報任何位址。忘記不需要核准，因為它只改變 Phoenix 自己的記錄。
