---
{ "id": "window.accessKeys", "title": "{{label:shell.tabAccessKeys}}", "parent": "workspace.accessKeys", "order": 1, "keywords": ["存取金鑰", "權杖", "bearer", "機密"], "sectionKeywords": { "create-key": ["新金鑰", "新增金鑰"], "key-expiry": ["過期", "有效期"], "rotate": ["新機密", "洩漏", "遺失金鑰"], "revoke": ["停用", "移除金鑰", "刪除金鑰"], "reconnect": ["工具已變更"] } }
---
您的存取金鑰。選擇一個金鑰，即可在其他視窗中顯示其設定。在選擇金鑰之前，只會顯示此清單。

## 清單 {#key-list}

每一列顯示金鑰的名稱、模式和狀態，以及建立、最後變更、過期和最後使用的時間。已撤銷和已過期的金鑰會移到[{{label:accessKeys.archivedTitle}}](guide:window.archivedAccessKeys)。

在清單上方的篩選框中輸入，可依名稱或狀態尋找金鑰。您可以排序、移動、調整大小和隱藏欄。Phoenix 會把佈局隨工作區排列一起儲存，歸屬於您的 Home Assistant 使用者。

{{label:accessKeys.colMode}} 欄會顯示 {{label:accessKeys.scoped}}，略過權限樹的金鑰則顯示 {{label:accessKeys.passThrough}}。

{{label:accessKeys.colConnection}} 欄在應用程式傳送金鑰時顯示 {{label:accessKeys.connKey}}，在應用程式也能以 OAuth 登入時顯示 {{label:accessKeys.connOAuth}}。對 {{label:accessKeys.connOAuth}}，該欄還會顯示有多少應用程式已登入。

相關：[直通模式會開放什麼](guide:topic.passThrough)

## {{label:accessKeys.createAccessKey}} {#create-key}

工具列上的 **{{label:accessKeys.createAccessKey}}** 會在清單上方開啟一個簡短表單。再次選擇它會關閉表單。

### {{label:accessKeys.nameLabel}} {#key-name}

3 到 32 個字母、數字、底線或連字號。每個名稱必須唯一，忽略大小寫，連字號與底線視為相同。名稱會出現在稽核日誌和核准中，因此請說明哪個智慧體使用該金鑰。

### {{label:accessKeys.expiryLabel}} {#key-expiry}

{{label:accessKeys.expiryNone}}（預設），或若干分鐘、小時、天或週。金鑰過期時，Phoenix 會將它封存。金鑰建立後無法變更有效期。

### 速率限制 {#key-rate-limits}

限制外部應用程式使用此金鑰傳送請求的速度。{{label:agentchat.title}}、{{label:settings.voiceCard}}、助理和{{label:settings.aiTaskCard}}不受限制。

可以保留預設值（**{{label:accessKeys.rateRequestsShort}}** 60，**{{label:accessKeys.rateBurstShort}}** 10），也可以自行輸入。把 **{{label:accessKeys.rateBurstShort}}** 設為 0 可停用突發限制，把 **{{label:accessKeys.rateRequestsShort}}** 設為 0 可同時停用兩個限制。兩者之後都可以變更。

相關：[{{label:accessKeys.cardRateLimiting}}](guide:window.keySettings#rate-limiting)

### {{label:accessKeys.passThroughMode}} {#key-pass-through}

無論權限樹如何設定，都讓金鑰可以存取所有實體，但 Phoenix 自身的實體和受[護欄](guide:workspace.guardrails)限制的實體除外。只對您完全信任的智慧體使用。預設為關閉。建立前請啟用 **{{label:accessKeys.createPtUnderstand}}**。

相關：[直通模式會開放什麼](guide:topic.passThrough)

### {{label:oauth.switchLabel}} {#key-oauth}

為無法傳送存取金鑰的應用程式（例如 ChatGPT 或 Claude）啟用它。該應用程式改為登入，並使用此金鑰。預設為關閉。如需稍後啟用，請使用[{{label:workspace.keySettings}}](guide:window.keySettings#oauth-sign-in)。

### 建立金鑰之後 {#key-created}

Phoenix 會詢問您將如何使用新金鑰：

- **{{label:accessKeys.postCreateConnectTitle}}**：您的應用程式的設定步驟，已填入金鑰。
- **{{label:accessKeys.postCreateChatTitle}}**：開啟{{label:shell.tabSettings}}，以便在 {{label:agentchat.title}}、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}或助理中使用該金鑰。不會顯示金鑰的值。
- **{{label:accessKeys.postCreateShowTitle}}**：金鑰的值，供複製。

在關閉此對話方塊前複製金鑰。Phoenix 只儲存它的雜湊，無法再次顯示。如果遺失，請輪換金鑰。

## {{label:workspace.keyActions}} {#key-actions}

工具列上的 **{{label:workspace.keyActions}}** 會作用於所選金鑰。除 {{label:workspace.rename}} 外，每個操作都會在清單上方要求您確認。

### {{label:workspace.rename}} {#rename}

把金鑰名稱變成文字方塊。按 Enter 儲存，或按 Esc 取消。您也可以按兩下名稱。一般名稱規則適用。

### {{label:accessKeys.rotate}} {#rotate}

為金鑰提供新的機密值並顯示它。金鑰會保留其權限和歷史。舊值會立即失效，因此請更新使用它的每個應用程式。同一對話方塊中的 **{{label:accessKeys.helpConnect}}** 會顯示每個應用程式使用新值的設定。

輪換後，透過 OAuth 使用該金鑰的每個應用程式都必須重新登入。輪換也會取消應用程式和 {{label:agentchat.title}} 用該金鑰排隊的核准，因為持有舊值的人可能發出了這些請求。來自{{label:settings.voiceCard}}、助理和{{label:settings.aiTaskCard}}的核准會保留。

### {{label:accessKeys.enablePtLabel}} {#enable-pass-through}

讓金鑰略過權限樹。權限樹會被保留：在 {{label:accessKeys.permissionsTree}} 視窗中選擇 **{{label:accessKeys.switchToScoped}}** 可重新啟用它。{{label:personas.home_companion.label}} 金鑰不能使用直通模式。

相關：[直通模式會開放什麼](guide:topic.passThrough)

### {{label:accessKeys.revoke}} {#revoke}

永久結束金鑰。Phoenix 會拒絕它的請求，並取消它等待中的核准。Phoenix 還會將它從{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}、{{label:settings.aiDecisionsHeading}}和{{label:settings.assistCard}}中移除，並移到 {{label:accessKeys.archivedTitle}}。此操作無法復原。適用於您不再需要的金鑰。如果金鑰外洩，請改為輪換它。

## 重新連線智慧體 {#reconnect}

當您變更金鑰可以使用的工具時，清單上方的橫幅會要求您重新連線其智慧體。有些應用程式只在連線時讀取工具清單。橫幅只對使用過的金鑰顯示。

關閉橫幅只會把它隱藏。請重新連線智慧體，讓它取得新的工具清單。

在權限樹中首次給金鑰{{label:perms.levelWrite}}權限，或移除其最後一個{{label:perms.levelWrite}}權限，也會變更其工具並顯示橫幅。
