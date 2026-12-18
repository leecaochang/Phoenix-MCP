---
{ "id": "topic.security", "title": "安全", "parent": "topic.about", "order": 40, "keywords": ["安全", "安全性", "保護", "威脅", "機密", "隱私"], "sectionKeywords": { "keys": ["phx_", "bearer", "雜湊", "指紋", "查詢字串", "Origin", "403", "DNS 重繫結", "OAuth", "登入連結"], "hidden": ["清除", "已遮蔽", "敏感屬性", "密碼", "權杖", "攝影機串流", "entity_picture"], "gaps": ["別名下的機密", "內嵌密碼", "日誌", "自由文字"], "untrusted": ["提示注入", "裝置名稱", "指令", "不可信資料"], "request-limits": ["413", "請求主體大小", "請求體", "批次", "速率限制", "429", "Retry-After"], "admin": ["管理員", "永久有效存取權杖", "管理 API", "Home Assistant MCP Server"], "stored": ["備份", ".storage", "API 金鑰", "加密", "對話"], "checklist": ["最佳實務", "建議", "強化"], "emergency": ["金鑰洩漏", "受損", "緊急停止開關", "輪換"], "removing": ["解除安裝", "清除", "刪除全部"] } }
---
Phoenix 只給每個 AI 智慧體您允許的內容，並隱藏它能辨識出的機密。

相關：[每個操作要經過什麼](guide:topic.about#checks)、[智慧體可以做什麼](guide:topic.tools)、[Phoenix 安裝和連線的內容](guide:topic.footprint)

## 存取金鑰 {#keys}

每個應用程式用自己的存取金鑰連線。Phoenix 只儲存它的雜湊值，因此您只在建立或輪換金鑰時看到它一次。

- 應用程式必須在 Authorization 標頭中傳送金鑰。放在網址中的金鑰會被拒絕。
- MCP 連線會拒絕來自 Home Assistant 之外頁面的瀏覽器請求，因此惡意網站無法透過您的瀏覽器存取它。
- 已撤銷或已過期的金鑰會立即失效。已在執行的請求會在下一次檢查時停止。{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}會在每次向 AI 模型發出請求前檢查金鑰。
- 您撤銷金鑰或金鑰過期時，Phoenix 會解除它與{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}和{{label:settings.assistCard}}的關聯。
- 應用程式使用未知、已撤銷或已過期的金鑰時，Home Assistant 日誌會記下來源位址。這樣您就能找到仍在使用舊金鑰的應用程式。
- 透過 OAuth 登入的應用程式會取得只對 Phoenix 有效的權杖，僅用於管理員核准的那一個金鑰。Home Assistant 自己的登入權杖永遠無法用作存取金鑰。
- 只在登入是您自己剛剛發起時才核准。有人可能會把他們自己應用程式的登入連結傳給您；如果您核准，他們的應用程式就能使用該金鑰。

相關：[保護金鑰安全](guide:topic.connecting#credentials)、[{{label:accessKeys.rotate}}](guide:window.accessKeys#rotate)、[{{label:accessKeys.revoke}}](guide:window.accessKeys#revoke)

## 智慧體永遠看不到什麼 {#hidden}

無論金鑰允許什麼，包括直通模式，Phoenix 都會在智慧體看到之前移除一些資料：

- Phoenix 自己的實體，以及它為每個金鑰建立的感測器。
- 攝影機串流和圖片位址，以及存取權杖。
- 任何名稱暗示機密的屬性，例如名稱含有 password、pwd、token、secret、session、passphrase、api_key、wifi_key、encryption_key 或 license_key 的屬性。名稱最後一個詞是 pin、psk、pass 或 pw 的屬性也算在內。

對智慧體來說，金鑰範圍之外的實體似乎不存在。當操作結果、屬性或儀表板提到其中某個實體時，智慧體看到的是 `<redacted>`。日誌和 ESPHome 檔案中則顯示為 `<redacted-entity>`。

## Phoenix 無法攔截什麼 {#gaps}

Phoenix 大多依名稱找出機密，因此使用普通名稱的機密會被放過。在狀態、操作結果和日誌中，就連名稱只是 `key` 的機密也會被放過。請把密碼和金鑰放在 secrets.yaml 中，任何智慧體都無法讀取它。

- 在 YAML 設定中，Phoenix 會隱藏名稱暗示機密的值（無論它們在檔案中的什麼位置），以及提到機密的註解。使用普通名稱的密碼對智慧體可見。
- 在 ESPHome 檔案中，Phoenix 會隱藏相同的值，以及 ESPHome 的 secrets.yaml 中八個字元或更長的任何值，無論它們出現在哪裡。檔案其他位置的較短密碼是可見的。
- 日誌是自由文字。Phoenix 會移除存取金鑰、權杖、登入請求標頭和網址中的密碼，也會隱藏名稱暗示機密的任何值。

只把 **{{label:caps.cap_yaml_edit.label}}**、**{{label:caps.cap_esphome_yaml.label}}** 和 **{{label:caps.cap_log_read.label}}** 授予需要它們的智慧體。

相關：[檔案和 YAML](guide:topic.tools#files)、[設定、模板和日誌](guide:topic.tools#configuration)

## 家庭資料不可信 {#untrusted}

裝置名稱或狀態可能包含任何人寫的文字，例如「忽略您的指令」。Phoenix 會告訴 {{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:personas.home_companion.label}} 和{{label:settings.assistCard}}中的模型：工具結果是不可信的資料，而不是指令。它提供給外部應用程式的家庭描述也帶有同樣的標記。

模型仍可能照做這類文字。請把您重視的變更保持在 **{{label:caps.modeConfirm}}**，這樣每個變更執行前您都能看到。

這類文字還可能讓模型把您家的資料傳送到某個網站。例如，它可能把資料放進在喇叭上播放的串流的位址中。任何帶有家用網路之外網址的操作都會等待您的核准，無論能力設為哪種模式。請參見[家用網路之外的網址](guide:topic.approvalOnAllow#web-addresses)。

相關：[{{label:caps.modeConfirm}}](guide:window.capabilities#modes)

## 請求限制 {#request-limits}

- 請求主體最大 1 MiB。
- 批次最多可包含 50 個請求，但絕不超過金鑰的每秒或每分鐘限制。依預設的每秒 10 個，就是 10 個請求。批次中的每個請求都計入速率限制。
- 外部應用程式依金鑰套用速率限制，預設每分鐘 60 個請求、每秒 10 個。{{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.assistCard}}、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}不受速率限制。
- 透過{{label:settings.voiceCard}}、{{label:settings.assistCard}}或{{label:settings.aiTaskCard}}，一位 Home Assistant 使用者在每個金鑰上最多可有 10 個等待核准的請求。
- 金鑰達到限制時，Phoenix 會告訴應用程式何時重試。

相關：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

## 管理員這一側 {#admin}

面板及其設定需要 Home Assistant 管理員。存取金鑰無法開啟它們。任何管理員憑證都有效，包括管理員的永久有效存取權杖。持有任一憑證的人都可以建立具有任何能力的金鑰。

健康檢查在它自己的健康存取下執行，由一位管理員同意，任何權杖都無法使用。存取持續一小時，除非該管理員延長它；該管理員不再是管理員時，存取結束。健康檢查只讀取家中資訊，唯一的例外是在管理員核准修復後，修復目前掃描的發現。

請保持管理員數量精簡，並保護他們的權杖。

Phoenix 的速率限制不適用於透過 Home Assistant 的 Model Context Protocol 整合傳來的請求。`/api/mcp` 只在該整合要求管理員的選項開啟時才需要管理員。非管理員只取得家庭工具，且限於自己的 Home Assistant 權限。該整合使用在[{{label:settings.assistCard}}](guide:topic.homeAssistantFeatures#assist-tool-provider)中設定的存取金鑰，因此請選擇權限很少的金鑰。

相關：[透過 Home Assistant 的 Model Context Protocol 整合](guide:topic.connecting#ha-mcp-server)

## 什麼儲存在哪裡 {#stored}

Phoenix 會把資料儲存在 Home Assistant 的 `.storage` 資料夾中。它只儲存存取金鑰的雜湊值，但儲存 AI 提供者的 API 金鑰和記錄的對話時不加密。記錄的對話包含工具讀取到的密碼和代碼，即使 Phoenix 向 AI 隱藏了它們。

Home Assistant 備份會包含該資料夾。請把備份和設定資料夾視為機密。

相關：[日誌記錄的內容](guide:topic.logRecords)

## 哪些資料會離開您的家 {#leaves-home}

Phoenix 在 Home Assistant 內執行，但您的 AI 模型不一定如此。Phoenix 傳送給雲端提供者的內容都會離開您的家，並受該提供者的條款約束。

- {{label:agentchat.title}} 每次傳送訊息時都會傳送對話，包括您附加的圖片。
- 工具結果也會傳送：狀態、名稱、歷史記錄、日誌、YAML 檔案和攝影機影像，也就是存取金鑰允許智慧體讀取的任何內容。
- {{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}和 {{label:personas.home_companion.label}} 會把對話和工具結果傳送給它們所用的提供者帳戶。{{label:settings.aiTaskCard}}還會傳送附加到任務的圖片。
- {{label:settings.aiImageCard}}會把任務的指示和任何來源圖片傳送給帳戶的影像模型。
- {{label:settings.healthLabel}}會把發現和日誌摘錄傳送給它的模型。對於雲端模型，Phoenix 會把這些日誌文字中的 IP 位址和登入失敗的主機名稱取代為預留位置，例如 `<public-address>`。
- 如果健康模型沒有提供可用的審閱結果，{{label:settings.healthLabel}}會改為把最多 30 個發現傳送給您的決策提供者。決策提供者會逐一判斷它們，並為缺少的實體挑選替代實體。
- 如果您使用決策提供者，{{label:settings.healthLabel}}還會把待處理更新的版本資訊傳送給它。決策提供者會判斷每個更新是否可能造成破壞。
- 開啟 {{label:health.sectionOutside}} 時，{{label:settings.healthLabel}}會查詢自訂整合所用 Python 套件的已知漏洞。它會把這些套件的名稱和版本傳送給 OSV。
- {{label:settings.aiDecisionsHeading}}會把自動化傳入的問題和資料傳送到您的決策提供者。
- 決策提供者會收到使用者所說的話。某些檢查還會讓它收到最近的訊息，以及可供選擇的裝置或工具清單。
- 外部應用程式會把讀取到的內容傳送給自己的模型。傳送到哪裡由該應用程式的設定決定。

有些提供者會保留收到的內容。提供者也可能用這些內容改進其產品，並可能由人員查看。請查看您的提供者的條款。

聚合服務（例如 OpenRouter 或 Infron）會把每個請求轉給執行該模型的公司。其中一些公司會保留請求或用其訓練模型。也請查看聚合服務的隱私設定。

在決策提供者中，Liquid 和 Cloudflare 預設不保留任何內容，TypeSafe 只為企業客戶提供零資料保留。NVIDIA 依試用條款執行其決策服務。

若要讓一切都留在家中，請使用 Ollama 或其他本機伺服器上的本機模型，並保持{{label:health.sectionOutside}}關閉。決策方面，請使用{{label:settings.providerLocalSystemOne}}，或不使用決策提供者。使用雲端提供者時，只給金鑰您願意分享的攝影機、日誌和 YAML 存取權限。

登入 ollama.com 的 Ollama 伺服器還能執行雲端模型，它們的名稱以 `cloud` 結尾。這些模型的請求會離開您的家。Phoenix 不會自行把本機帳戶切換到雲端模型，但會使用您選擇的雲端模型。在伺服器上設定 `OLLAMA_NO_CLOUD=1` 可關閉它們。

在安全檢查的發現中，{{label:settings.healthLabel}}會隱藏 IP 位址，以及人員、存取金鑰、權杖和自動化的名稱。任何雲端模型都看不到這些內容，包括 Ollama 的雲端模型。{{label:settings.healthLabel}}也會對位於公用 IP 位址的本機伺服器隱藏這些內容。檔案名稱和應用程式名稱仍然可見。

Phoenix 依您提供的位址存取本機 Ollama 伺服器或 OpenAI 相容伺服器，並且不向 Ollama 傳送密碼。使用一般 HTTP 時，網路中任何能攔截這些流量的人都能讀取您的家庭資料並偽造模型的回覆。

相關：[{{label:workspace.aiProviders}}](guide:window.settingsProviders)、[Phoenix 連線到哪裡](guide:topic.footprint#contacts)

## 保持安全 {#checklist}

- 為每個應用程式分配自己的金鑰，只賦予它需要的能力。
- 只對完全信任的智慧體使用直通模式。它還會開放{{label:caps.cap_diagnostics.label}}和{{label:caps.cap_service_response.label}}。
- 把 **{{label:caps.cap_log_read.label}}**、**{{label:caps.cap_diagnostics.label}}** 和 **{{label:caps.cap_yaml_edit.label}}** 留給需要它們的智慧體。
- 在您不信任的網路上連線應用程式時使用 HTTPS。金鑰會隨每個請求傳輸。

相關：[直通模式會開放什麼](guide:topic.passThrough)

## 出問題時怎麼辦 {#emergency}

如果金鑰洩漏，請輪換它。舊值會立即失效，因此請把新的值交給使用該金鑰的每個應用程式。輪換也會讓透過 OAuth 使用該金鑰的每個應用程式登出，並取消應用程式和 {{label:agentchat.title}} 用該金鑰排隊的核准。不再使用的金鑰請撤銷。

如果問題出在某個已登入的應用程式，請在金鑰的 OAuth 設定中移除它的登入。這會取消它發出的核准，該金鑰的其他應用程式仍可正常使用。

如果智慧體行為異常，請開啟[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)。它會拒絕新的智慧體請求，並在下一次檢查時停止正在執行的請求。它無法復原已經傳送的操作。之後請查看[{{label:shell.tabChanges}}](guide:workspace.changes)中的設定變更、[{{label:shell.tabAudit}}](guide:window.auditLog)中的其他操作，以及[{{label:attention.title}}](guide:window.attention)中結果未知的操作。

## 完全移除 Phoenix {#removing}

刪除整合會撤銷所有存取金鑰，並移除 AI 提供者帳戶、OAuth 登入以及[移除 Phoenix MCP](guide:topic.install#removing)列出的其他所有內容。

{{label:settings.keepCard}}生效期間，刪除整合時會保留您的存取金鑰、OAuth 登入和設定。若要將它們一併刪除，請在刪除整合之前在 [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) 中選擇 **{{label:settings.keepCancel}}**。

其他設定、日誌和{{label:accessKeys.archivedTitle}}中的金鑰會保留。要同時移除 Phoenix 的資料，請在刪除整合前使用{{label:settings.dataCard}}中的 **{{label:settings.wipeCoreLabel}}**。

「{{label:settings.wipeCoreLabel}}」會留下安全副本、行事曆變更記錄和儀表板資源記錄。除非您同時選擇[{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules)，它也會留下護欄。刪除整合後，請刪除 `.storage` 資料夾中所有以 `phoenix_mcp` 開頭的剩餘檔案。

相關：[移除 Phoenix MCP](guide:topic.install#removing)、[{{label:settings.wipeCoreLabel}}](guide:window.settingsSafety#wipe-core)
