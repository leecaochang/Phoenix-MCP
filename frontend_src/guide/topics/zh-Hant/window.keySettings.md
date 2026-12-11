---
{ "id": "window.keySettings", "title": "{{label:workspace.keySettings}}", "parent": "workspace.accessKeys", "order": 6, "sectionKeywords": { "guidance": ["備註", "指令", "提示"], "announce-all": ["工具清單", "疑難排解"], "inline-wait": ["核准", "逾時", "待處理"], "assist-exposure": ["公開", "直通模式"], "oauth-sign-in": ["OAuth", "ChatGPT", "Claude", "連接器", "登入", "手機應用程式"], "oauth-allow-new": ["倒數計時", "登入時段", "10 分鐘", "停止"], "oauth-sign-ins": ["已登入的應用程式", "登出", "移除應用程式"], "rate-limiting": ["速率限制", "每分鐘請求數"] } }
---
所選金鑰的更多設定，分布在三個分頁上。**{{label:accessKeys.cardGuidance}}** 保存給其智慧體的備註。**{{label:accessKeys.cardAgentBehavior}}** 設定其工具如何提供、請求等待核准多久，以及速率限制。**{{label:accessKeys.tabOAuth}}** 讓應用程式用此金鑰登入。

## {{label:accessKeys.cardGuidance}} {#guidance}

Phoenix 會把這些備註新增到使用此金鑰的每個智慧體的指令中，例如房間和裝置的名稱，或誰使用該智慧體。最多 2,000 個字元。選擇 **{{label:common.save}}** 以保留它們，或選擇 **{{label:accessKeys.notesDiscard}}**。

指引只是建議。它絕不授予存取權限，智慧體可能忽略它。智慧體及其模型提供者會收到它，因此絕不要在這裡填寫密碼或其他機密。

當您變更它時，已連線的智慧體會在下一次工具結果中收到新指引。Phoenix 會隱藏金鑰無法看到的實體 ID，並移除看起來像機密的文字。

## {{label:accessKeys.cardAgentBehavior}} {#agent-behavior}

### {{label:accessKeys.announceAllLabel}} {#announce-all}

只有在疑難排解智慧體為何找不到某個工具時，才啟用此項。啟用後智慧體會看到所有 Phoenix 工具，這會耗用更多 Token，並導致呼叫失敗，因為對此金鑰無法使用的工具的呼叫仍會被拒絕。預設為關閉。

### {{label:accessKeys.inlineWaitLabel}} {#inline-wait}

需要核准的請求在應用程式收到「待處理」回覆之前，等待您決定的時間：關閉（預設），或 30 到 180 秒。關閉時，應用程式會立即得知請求正在{{label:shell.tabApprovals}}中等待。

這僅適用於外部應用程式，不適用於 {{label:personas.home_companion.label}} 金鑰。{{label:shell.agentChat}} 最多等待您的決定 15 分鐘。{{label:settings.voiceCard}}、助理和{{label:settings.aiTaskCard}}會回報變更正在等待核准，然後繼續。如果金鑰已有請求在等待，來自外部應用程式的新請求不會等待。

### {{label:accessKeys.assistExposureLabel}} {#assist-exposure}

把直通金鑰限制為 Home Assistant 中向助理公開的實體。預設為關閉。它只對直通金鑰顯示；限定範圍的金鑰改用{{label:accessKeys.permissionsTree}}。

## {{label:accessKeys.cardRateLimiting}} {#rate-limiting}

速率限制僅適用於外部應用程式，因此 {{label:shell.agentChat}}、{{label:settings.voiceCard}}、助理、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}從不受限制。每個欄位在您離開時儲存。

### {{label:accessKeys.rateRequestsLabel}} {#rate-requests}

金鑰在任意一分鐘內可以發出的最大請求數。設為 0 可停用速率限制。新金鑰從 60 開始。

### {{label:accessKeys.rateBurstLabel}} {#rate-burst}

任意一秒內的最大請求數，新金鑰從 10 開始。設為 0 表示不限制每秒請求數。

{{label:accessKeys.rateRequestsShort}}為 0 時，此欄位顯示為灰色。確認新連線或關閉連線的訊息只計入每分鐘限制。

## {{label:accessKeys.tabOAuth}} {#oauth-sign-in}

讓只接受伺服器位址的應用程式（例如 ChatGPT、Claude 及其手機應用程式）使用此金鑰，而不需要您把金鑰貼到任何地方。預設為關閉。傳送金鑰的智慧體無論如何都會繼續運作。

當您啟用 **{{label:oauth.switchLabel}}** 時，Phoenix 會顯示「{{label:oauth.address}}」。在應用程式中用該位址新增自訂連接器，用戶端 ID 留空。應用程式會開啟 Home Assistant，您在那裡核准此次登入。

應用程式需要能從網際網路透過 HTTPS 存取 Home Assistant。如果 Home Assistant 沒有 HTTPS 位址，Phoenix 會說明這一點，並且不會啟用登入。如果您透過未加密的 HTTP 開啟了 Phoenix，也無法啟用 OAuth 登入。請使用 Phoenix 連結的 HTTPS 位址開啟它，再到那裡設定和核准登入。

透過未加密的 HTTP 仍可停用 OAuth 登入。停用它會讓透過 OAuth 使用此金鑰的每個應用程式登出，輪換或撤銷金鑰也一樣。緊急停止開關會暫停已登入的應用程式，直到您關閉該開關。

相關：[透過 OAuth 登入的應用程式](guide:topic.connecting#oauth)

### {{label:oauth.allowNew}} {#oauth-allow-new}

應用程式只能在您允許後的 10 分鐘內發起登入。啟用 OAuth 登入時，就會開始第一個 10 分鐘。倒數計時會顯示剩餘時間。

核准一次登入會結束登入時段，Phoenix 會顯示哪個應用程式已登入。選擇 **{{label:oauth.stopWindow}}** 可提前結束它。在連線另一個應用程式之前，或當應用程式要求您重新登入時，請選擇 **{{label:oauth.allowNew}}**。在沒有開放登入時段時送達的登入連結不會有作用。

### {{label:oauth.signInsTitle}} {#oauth-sign-ins}

為此金鑰核准的應用程式，以及各自的返回位址和最後使用時間。已登入的應用程式會在金鑰有效期間保持登入。選擇 **{{label:oauth.remove}}**，再選擇 **{{label:common.confirm}}**，即可登出您不再使用的應用程式；選擇其他地方會取消。一個金鑰最多可有 10 個已登入的應用程式。

在應用程式自己那端刪除它或中斷連線，並不一定會通知 Phoenix。有通知 Phoenix 的應用程式會離開此清單，其餘的會一直留在這裡，直到您移除它們。最後使用時間能看出哪些應用程式已經停止使用。
