---
{ "id": "topic.approvalLifecycle", "title": "核准如何運作", "parent": "workspace.approvals", "order": 10, "keywords": ["確認", "生命週期", "過期", "pending_approval", "wait_for_approval"], "sectionKeywords": { "agent": ["同步等待核准", "wait_for_approval", "語音", "assist"], "expiry": ["過期", "逾時", "一小時"], "history": ["保留", "保留期"] } }
---
Phoenix 會暫緩需要核准的請求，直到您做出決定或請求過期。它也會告訴智慧體請求的狀態。

## 什麼在等您 {#held}

設為{{label:caps.modeConfirm}}的能力會暫緩它涵蓋的變更。同一能力涵蓋的讀取會直接執行。

設為{{label:rules.modeConfirm}}的[護欄](guide:workspace.guardrails)會暫緩對該項的命令，以及刪除它之類的變更。如果某項能力也暫緩同一個請求，一次核准即可涵蓋兩者。如果某項變更沒有可供核准對應的實體，護欄會拒絕它。設定復原在放回[安全副本](guide:topic.configurationHistory#recovery)之前也會在{{label:shell.tabApprovals}}中詢問。

相關：[拒絕存取、允許和確認](guide:window.capabilities#modes)

## 智慧體會被告知什麼 {#agent}

- 外部應用程式會立即得知請求正在等待，之後可以詢問結果。使用[同步等待核准](guide:window.keySettings#inline-wait)時，應用程式會先等待您的決定，最長等到所設的時間。
- 對於其 AI 模型做出的變更，{{label:agentchat.title}} 最多等待 15 分鐘以取得您的決定。如果時間到仍無決定，或聊天先結束，請求會取消。
- 對於 Phoenix 不使用您的 AI 模型就執行的[簡單命令](guide:topic.commandRouting)，或 {{label:personas.home_companion.label}} 請求，{{label:agentchat.title}} 不會等待您的決定。它會顯示該請求（請求在{{label:shell.tabApprovals}}中等待），然後結束回覆。
- 在健康模式下，對於加入[健康檢查計畫](guide:window.review#health-plan)的修復，{{label:agentchat.title}} 不會等待您的決定。該計畫在{{label:shell.tabApprovals}}中等待。
- {{label:settings.voiceCard}}、助理和 {{label:settings.aiTaskCard}}不會等待：它們會回報變更正在等待核准，然後繼續。之後核准仍會執行它。
- 請求等待時，Phoenix 也會告訴智慧體操作、需要核准的原因，以及{{label:workspace.review}}視窗列出哪些類別的詳細資料。智慧體不會得知詳細資料本身，例如哪些自動化使用該目標。

## 請求等待多久 {#expiry}

待處理的請求會在一小時後過期。過期後，{{label:workspace.review}}只提供**{{label:approvals.rejectExpired}}**，它會把請求以已過期狀態關閉。Phoenix 也會在五分鐘內自行關閉該請求。

每個存取金鑰最多可同時有 100 個待處理請求。其中，一位 Home Assistant 使用者透過{{label:settings.voiceCard}}、助理或 {{label:settings.aiTaskCard}}最多可有 10 個。如果該使用者再次提出已在等待的相同請求，Phoenix 不會新增請求。來自應用程式或 {{label:agentchat.title}} 的兩個相同請求則會分開保留。

## 您核准後會發生什麼 {#approve}

Phoenix 會在執行前再次檢查請求：

- 已過期的請求會以已過期狀態關閉。
- 如果存取金鑰已撤銷或已過期，請求會取消。
- 如果應用程式或 {{label:agentchat.title}} 發出請求之後金鑰已輪換，請求會取消。
- 如果請求來自登入已結束的應用程式，請求會取消。
- 如果其能力現在為{{label:caps.modeDeny}}，請求會在未執行的情況下失敗。
- 如果緊急停止開關已開啟，Phoenix 會取消請求，設定復原審核除外。

這些檢查通過後，Phoenix 會記錄您的決定，並在執行任何內容之前再次檢查每個操作的目標、權限和護欄。如果目標裝置自請求以來已有變化，Phoenix 會拒絕請求，智慧體必須重新提出。

如果您審核的內容此後已有變更，Phoenix 也會同樣拒絕該變更。例如，編輯或刪除自動化、腳本、場景或藍圖，以及編輯儀表板時，都是如此。

可能有人在 Home Assistant 中編輯了它，或另一項核准移動了儀表板的卡片。Phoenix 不會覆寫任何內容，智慧體必須重新提出。

請求可能到達比它指定的更多內容，例如作用於整個裝置的原始命令。其餘實體列為 `also_reaches`，並算作目標。

## 它可能如何結束 {#outcomes}

- 已核准：它已執行，結果已儲存。
- 失敗：它在最後一次檢查時被拒絕，或操作傳回錯誤。您無法再次核准它。
- 已中斷：它在執行時停止，或 Phoenix 無法確認結果，因此可能已部分生效。請自行檢查結果。

如果 Phoenix 無法記錄您的決定，或找不到要執行的操作，就不會執行任何內容，請求會保持待處理，以便再次核准。

## 拒絕 {#reject}

如果您要求修改，智慧體會收到您的訊息並重新提議。您要求修改的請求隨後顯示為 {{label:approvals.statusModification}}。如果您拒絕請求，Phoenix 會讓智慧體詢問您如何繼續。如果您拒絕設定復原，目前設定保持不變。

## 什麼會提前結束請求 {#cancelled}

重新啟動 Home Assistant 或刪除核心資料會取消所有待處理的請求。重新載入 Phoenix 則不會，已在執行的已核准操作也會繼續，重新載入或關閉頁面時也一樣。撤銷存取金鑰或金鑰過期時，Phoenix 會取消該金鑰的待處理請求。

輪換金鑰會讓透過 OAuth 使用它的每個應用程式登出。它也會取消應用程式和 {{label:agentchat.title}} 用該金鑰發出的請求，但不會取消來自{{label:settings.voiceCard}}、助理或 {{label:settings.aiTaskCard}}的請求。

移除某個應用程式的登入，或為該金鑰停用 OAuth 登入，會取消該應用程式發出的請求，包括應用程式仍在等待的請求。應用程式自行登出，或某個權杖被使用兩次而結束登入時，也是如此。直接用存取金鑰發出的請求會保留。

健康存取結束或您停用{{label:settings.healthLabel}}時，Phoenix 會取消{{label:settings.healthLabel}}的請求。之後的掃描不再發現請求要修復的問題時，也會取消它們。

如果您在健康存取剩餘不足兩分鐘時核准{{label:settings.healthLabel}}請求，Phoenix 會取消它且不執行任何操作。繪製 Zigbee 或 Matter 網路圖或重新載入整合需要剩餘七分鐘，啟用 Zigbee2MQTT 的離線回報需要剩餘五分鐘。Z-Wave 修復、重新探訪裝置或來自「{{label:health.sectionRepairs}}」的修復需要剩餘四分鐘。
## 通知 {#notify}

啟用 **{{label:settings.notifyApprovalLabel}}** 後，每個請求都會產生一則連結到它的 Home Assistant 通知，請求決定後通知會消失。

相關：[Home Assistant 通知](guide:window.settingsLogs#notify-approval)

## 歷史 {#history}

已決定的請求保留七天，最多保留最新的 500 個。它們的參數、變更和結果會在決定後約一小時清除。已中斷的請求會留在清單中，讓您可以查看發生了什麼，但其參數、變更和結果也會在七天後清除。
