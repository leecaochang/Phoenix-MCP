---
{ "id": "topic.healthSecurity", "title": "安全檢查", "parent": "workspace.health", "order": 12, "keywords": ["安全", "安全檢查"], "sectionKeywords": { "checks": ["登入失敗", "封鎖", "多重身分驗證", "管理員", "存取權杖", "新使用者", "受信任網路", "信任代理伺服器", "Webhook", "未加密 HTTP", "運作時間監控", "secrets.yaml", "YAML 中的密碼", "直通模式", "OAuth", "MESA 關閉"], "sign-in-places": ["位置", "國家", "網路擁有者", "DB-IP", "新地點", "資料中心", "VPN", "Tailscale", "代理伺服器", "通道", "轉送標頭", "反向代理", "X-Forwarded-For", "忘記地點"], "repairs": ["撤銷金鑰", "刪除登入", "刪除權杖", "開啟 MESA", "僅限本機", "修復"] } }
---
開啟[安全檢查](guide:window.settingsHealth#security)後，每次掃描還會檢查誰能登入 Home Assistant、從哪裡登入，以及能如何連到它。代理可以解釋安全發現，但[審閱](guide:window.healthSummary#review)從不為安全發現給出判斷。

## 檢查的內容 {#checks}

- {{label:health.sectionSignin}}：登入失敗及其位址，以及多次登入失敗後未封鎖位址。它還回報未使用多重身分驗證的管理員、超過三位管理員，以及來自新公用位址的登入。
- {{label:health.sectionAccess}}：90 天未使用或從家庭網路外使用的長期存取權杖。它還回報自上次掃描以來新增的使用者和管理員、最近 30 天新增的整合，以及頻繁的重新啟動。
- {{label:health.sectionExposure}}：透過受信任網路登入、範圍過寬的信任代理伺服器，以及對網際網路開放的 Webhook 觸發器。它還回報使用未加密 HTTP 的外部位址和缺少外部運作時間監控。
- {{label:health.sectionSecrets}}：直接寫在 YAML 檔案中的密碼、金鑰和權杖，以及包含使用者名稱和密碼的網址。該發現顯示檔案、行號和鍵名，從不顯示值。
- {{label:health.sectionPhoenix}}：90 天未使用的 Phoenix 金鑰和 OAuth 登入、沒有到期日期的直通模式金鑰，以及關閉的 MESA。

## 登入地點 {#sign-in-places}

第一次掃描會學習每位使用者從哪裡登入而不回報，並把這些公用位址保存為該使用者的常用登入地點。此後，Phoenix 會把來自其他任何公用位址的登入回報一次為新地點，該位址隨後也成為常用地點。

如果你不認識某個新地點，請選擇 **{{label:health.placesForgetPlace}}**。之後只要掃描發現有工作階段使用它，Phoenix 就會再次回報。

開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) 後，每個公用位址會顯示所在國家和網路擁有者。Phoenix 從不查詢你家庭網路內或 Tailscale 網路中的位址。

新的登入地點，或從家庭網路外使用的權杖，在以下任一情況下會列為「{{label:health.severityHigh}}」：

- 它位於你家所在國家以外的國家，而且沒有任何常用登入地點位於該國家。
- 它位於所有常用登入地點都未使用過的資料中心、雲端或 VPN 網路。

如果登入經由代理伺服器應用程式（例如通道）到達 Home Assistant，Home Assistant 可能只看到代理伺服器的位址。這時 Phoenix 無法判斷任何人是從哪裡登入的。

要解決這個問題，請前往 **設定** > **系統** > **網路** > **HTTP 伺服器**。在 **反向代理** 下開啟 **信任 X-Forwarded-For**，並把代理伺服器的位址加入 **信任代理伺服器**。在較舊的 Home Assistant 版本中，請在 YAML 設定的 `http:` 下設定 `use_x_forwarded_for` 和 `trusted_proxies`。

## 修復 {#repairs}

部分安全發現帶有修復，修復會等待你的核准：

- **{{label:health.revokeKey}}**：用於未使用的 Phoenix 存取金鑰
- **{{label:health.removeSignIn}}**：用於未使用的 OAuth 登入
- **{{label:health.deleteToken}}**：用於未使用的長期存取權杖
- **{{label:health.turnOnMesa}}**：用於 MESA 關閉時
- **{{label:health.makeLocalOnly}}**：用於對網際網路開放的 Webhook 觸發器

修復執行前，Phoenix 會再次確認該金鑰、登入或權杖仍未被使用。Assist、語音智慧體、AI 任務或 Decisions 實體使用的金鑰永遠不會得到修復。

沒有到期日期的直通模式金鑰沒有修復，因為金鑰建立後就無法變更到期日期。請建立一個帶到期日期的新金鑰，把應用程式改用新金鑰，然後撤銷舊金鑰。
