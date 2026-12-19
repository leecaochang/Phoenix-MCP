---
{ "id": "topic.healthSecurity", "title": "安全檢查", "parent": "workspace.health", "order": 12, "keywords": ["安全", "安全檢查"], "sectionKeywords": { "checks": ["登入失敗", "封鎖", "多重身分驗證", "管理員", "存取權杖", "新使用者", "受信任網路", "信任代理伺服器", "Webhook", "未加密 HTTP", "運作時間監控", "secrets.yaml", "YAML 中的密碼", "直通模式", "OAuth", "應用程式", "附加元件", "保護模式", "Docker API", "AppArmor", "連接埠", "自訂整合", "取代", "WebSocket 命令", "中介軟體", "登入提供者", "已移除", "Marketplace", "HACS", "警報"], "sign-in-places": ["位置", "國家", "網路擁有者", "DB-IP", "新地點", "資料中心", "VPN", "Tailscale", "代理伺服器", "通道", "轉送標頭", "反向代理", "X-Forwarded-For", "忘記地點"], "repairs": ["撤銷金鑰", "刪除登入", "刪除權杖", "僅限本機", "開啟保護", "修復", "移除受信任網路", "移到機密", "移除位址", "Pro"] } }
---
開啟[安全檢查](guide:window.settingsHealth#security)後，每次掃描還會檢查誰能登入 Home Assistant、從哪裡登入，以及能如何連到它。智慧體可以解釋安全發現，但[審閱](guide:topic.healthReview#verdicts)從不為安全發現給出判斷。

## 檢查的內容 {#checks}

- {{label:health.sectionSignin}}：登入失敗及其位址，以及從不因多次登入失敗而封鎖位址的設定。它還回報未使用多重身分驗證的管理員、超過三位管理員，以及來自新公用位址的登入。
- {{label:health.sectionAccess}}：90 天未使用或從家庭網路外使用的永久有效存取權杖。它還回報新使用者、新管理員、最近 30 天新增的整合，以及頻繁的重新啟動。
- {{label:health.sectionExposure}}：透過受信任網路登入、範圍過寬的信任代理伺服器，以及對網際網路開放的 Webhook 觸發。它還回報使用未加密 HTTP 的外部位址，以及未發現外部運作時間監控的情況。
- 語音助理，歸在{{label:health.sectionExposure}}下回報：助理可以存取的門鎖、警報面板、門、車庫門、大門、攝影機和警報器。
- {{label:health.sectionSecrets}}：包含使用者名稱和密碼的網址，以及寫在 YAML 檔案中的密碼、金鑰和權杖（包括已註解掉的行）。
- {{label:health.sectionPhoenix}}：90 天未使用的 Phoenix 金鑰和 OAuth 登入，以及沒有到期日期的直通模式金鑰。它還會回報針對已不存在的實體、裝置或分區的護欄。
- {{label:health.sectionApps}}：關閉了保護模式或 AppArmor 的應用程式，以及能管理 Supervisor 和其他應用程式的應用程式。它還回報在家庭網路上開放、但不使用 Home Assistant 登入的應用程式連接埠。
- {{label:health.sectionCoreChanges}}：取代內建整合或回應 Home Assistant 本身 WebSocket 命令的自訂整合。它還回報新增登入方式、取代登入程式碼，或能看到 Home Assistant 網頁伺服器每個請求的自訂整合。
- {{label:health.sectionNotices}}：Marketplace 已從其商店移除的整合、儀表板卡片和主題，以及 Home Assistant 關於您所用整合的警報。

「{{label:health.sectionCoreChanges}}」還會回報自訂整合新增的內容：

- 無需 Home Assistant 登入即可使用的網址和 Webhook。
- 代替您能讀到的原始檔執行的程式碼，例如沒有原始檔的編譯檔。
- 從 git 儲存庫或網址而不是 Python 套件索引安裝的套件。

Phoenix 也會回報自己的網址，合為一筆低嚴重性發現。它會說明每個網址由什麼保護：Phoenix 存取金鑰、您對 OAuth 登入的核准，或者無需保護，因為該網址只說明如何連線。Phoenix 無法辨識為自己的網址，會得到與其他整合的網址相同的發現。

{{label:health.sectionSignin}}還會檢查壁掛面板、平板電腦，以及 MQTT 整合登入 Mosquitto 應用程式所用的帳戶。凡是以管理員，或可從家庭網路外登入的使用者身分登入的，都會回報。

Webhook 發現會顯示 Webhook ID，機密發現會原樣顯示每一行。智慧體看不到 Webhook ID 或這些行，只能看到行號和鍵名。審閱不會收到任何安全發現。

{{label:health.sectionExposure}}還會檢查 `www` 資料夾，因為任何人無需登入就能下載其中的檔案。它會回報其中的高風險檔案，例如設定檔、資料庫、備份和金鑰。

它還會回報 `www` 資料夾中 Home Assistant 裡沒有任何內容使用的檔案，例如舊圖片，每個資料夾一項發現。

它還會回報由整合、實體或自動化使用、但沒有儀表板顯示的 `www` 檔案，例如自動化儲存的快照。這些檔案正在使用，但任何人仍然可以下載它們，因此每個資料夾一項{{label:health.severityLow}}發現。

如果整台機器重新啟動過（例如停電後），{{label:health.sectionAccess}}中該次重新啟動的項目會顯示「{{label:health.runHostRestarted}}」。

Home Assistant 2026.12 及更新版本會記錄永久有效存取權杖的每次使用。在更早的版本中，Phoenix 無法判斷權杖是否未使用或曾從家庭網路外使用。它將這些權杖計為{{label:health.coverageNotCheckedLabel}}。

{{label:health.sectionCoreChanges}}還會回報從其他網站載入程式碼的儀表板資源、在 `configuration.yaml` 中設定的額外前端模組和自訂面板。這些程式碼能做檢視該頁面的人能做的任何事。

如果位址沒有指定固定版本，或使用一般 HTTP，即使家裡沒有人更動，程式碼也可能改變。這樣的發現等級為{{label:health.severityMedium}}；位址透過 HTTPS 指定了固定版本的，等級為{{label:health.severityLow}}。發現中顯示的位址不含任何使用者名稱、密碼或查詢字串。

語音助理的發現會列出能存取該實體的每個助理：Assist、透過 Home Assistant Cloud 的 Alexa 或 Google Assistant，或 HomeKit 橋接器。只有在您的 Home Assistant Cloud 訂閱有效且該助理已開啟時，Alexa 和 Google Assistant 才算在內。

如果您希望某個助理能存取該實體，請選擇 **{{label:health.ignore}}**。如果您選擇 **{{label:health.ignoreUntilChanged}}**，當另一個助理能存取它時，這個發現會再次出現。

Phoenix 只在您的整合和設定檔中尋找運作時間監控。如果您使用的監控服務在兩處都沒有出現，請在有關運作時間監控的發現上選擇 **{{label:health.ignore}}**。

## 應用程式和自訂整合 {#apps}

關閉保護模式後，要求完全硬體存取、Docker API 或主機程序的應用程式就能使用它們，因此該發現列為「{{label:health.severityHigh}}」。如果應用程式沒有要求其中任何一項，該發現列為「{{label:health.severityLow}}」，因為之後的更新可能會加上它們。

沒有 Supervisor 的安裝沒有應用程式，因此掃描會略過「{{label:health.sectionApps}}」。

如果自訂整合取代了內建整合，該發現會連結到內建整合的頁面。它還會說明兩者是否有共同的程式碼擁有者，讓您判斷它們是否屬於同一個專案。

只要取代它的整合還安裝著，Home Assistant 對內建整合的修正就不會送達您這裡。要保留這個取代，請在[{{label:health.scopeTitle}}](guide:window.healthScope)中為它選擇 **{{label:health.scopeExcluded}}**。之後每次掃描都會略過該整合及其包含的所有內容。

作者不再維護某個存放庫，或它違反商店規則時，商店會將其移除。它仍然安裝著，但不再取得修正，因此該發現列為「{{label:health.severityMedium}}」，並附上商店的理由。

如果 Marketplace 把某個存放庫標記為嚴重，Marketplace 會解除安裝它。該存放庫的發現列為「{{label:health.severityHigh}}」，請檢查是否有內容用到它。

安全檢查開啟時，商店移除和警報會顯示在「{{label:health.sectionNotices}}」下，而不是「{{label:health.sectionRepairs}}」下。

## 登入地點 {#sign-in-places}

第一次掃描會學習每位使用者從哪裡登入而不回報，並把這些公用位址保存為該使用者的常用登入地點。此後，Phoenix 會把來自其他任何公用位址的登入回報一次為新地點，該位址隨後也成為常用地點。

如果您不認識某個新地點，請選擇 **{{label:health.placesForgetPlace}}**。下一次掃描如果發現有工作階段使用該位址，就會再次回報它。

開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) 後，每個公用位址會顯示所在國家和網路擁有者。Phoenix 從不查詢您家庭網路內或 Tailscale 網路中的位址。IP 地理位置資料由 [DB-IP](https://db-ip.com) 提供。

新的登入地點，或從家庭網路外使用的權杖，在以下任一情況下會列為「{{label:health.severityHigh}}」：

- 它位於您家所在國家以外的國家，而且沒有任何常用登入地點位於該國家。
- 它位於所有常用登入地點都未使用過的資料中心、雲端或 VPN 網路。

兩種情況都需要開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections)，因為它們使用 DB-IP 位置資料。

如果登入經由代理伺服器應用程式（例如通道）到達 Home Assistant，Home Assistant 可能只看到代理伺服器的位址。這時 Phoenix 無法判斷任何人是從哪裡登入的。

要解決這個問題，請前往 **設定** > **系統** > **網路** > **HTTP 伺服器**。在 **反向代理** 下開啟 **信任 X-Forwarded-For**，並把代理伺服器的位址加入 **信任代理伺服器**。在較舊的 Home Assistant 版本中，請在 YAML 設定的 `http:` 下設定 `use_x_forwarded_for` 和 `trusted_proxies`。

## 修復 {#repairs}

部分安全發現帶有修復，修復會等待您的核准：

- **{{label:health.revokeKey}}**：用於未使用的 Phoenix 存取金鑰
- **{{label:health.removeSignIn}}**：用於未使用的 OAuth 登入
- **{{label:health.deleteToken}}**：用於未使用的永久有效存取權杖
- **{{label:health.makeLocalOnly}}**：用於對網際網路開放的 Webhook 觸發
- **{{label:health.protectApp}}**：用於關閉了保護模式的應用程式

如果應用程式正在執行，**{{label:health.protectApp}}** 會重新啟動它，因為 Supervisor 在應用程式啟動時才套用保護模式。

[Phoenix MCP Pro](guide:topic.pro) 新增了三項會變更您的 YAML 設定的修復：

- **{{label:health.removeTrustedNetworks}}**：用於透過受信任網路登入
- **{{label:health.moveToSecrets}}**：用於寫在 YAML 檔案中的密碼或金鑰
- **{{label:health.removeAddress}}**：用於在您的 YAML 設定中從其他網站載入的程式碼

在 Pro 中，**{{label:health.makeLocalOnly}}** 也適用於 `configuration.yaml` 所引入檔案中的自動化。

**{{label:health.removeTrustedNetworks}}** 和 **{{label:health.removeAddress}}** 在 Home Assistant 重新啟動後生效。移除受信任網路後，這些網路上的裝置需要用密碼登入。**{{label:health.moveToSecrets}}** 無法從{{label:shell.tabChanges}}還原，因為 Phoenix 從不保留這些值的副本。

修復執行前，Phoenix 會再次確認其發現仍然成立，如果不再成立，就略過這次修復。

Phoenix 從不為助理、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}或{{label:settings.aiDecisionsHeading}}實體使用的金鑰提供修復。

沒有到期日期的直通模式金鑰沒有修復，因為金鑰建立後就無法變更到期日期。請改為建立一個帶到期日期的新金鑰，並把它交給使用舊金鑰的用戶端。然後撤銷舊金鑰。

護欄的發現同樣沒有修復。如果該項目有了新 ID，請在[{{label:shell.tabGuardrails}}](guide:workspace.guardrails)中重新為它設定護欄，然後移除舊的護欄。
