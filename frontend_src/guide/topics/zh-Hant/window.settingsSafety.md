---
{ "id": "window.settingsSafety", "title": "{{label:workspace.safety}}", "parent": "workspace.settings", "order": 4, "sectionKeywords": { "kill-switch": ["緊急", "停止", "停用"], "data-management": ["清除", "刪除", "重設", "擦除"] } }
---
在緊急情況下停止 Phoenix、刪除它的資料，或在更換發行版時保留它的設定。

## {{label:settings.killSwitchCard}} {#kill-switch}

**{{label:settings.killSwitchDisableLabel}}** 會立即切斷 AI 透過 Phoenix 接觸您家的所有途徑，無需確認。關閉它以恢復存取。不需要重新啟動。

開啟時，工具列上的警告按鈕會引導您回到此開關。

相關：[緊急停止開關會停止什麼](guide:topic.killSwitch)

## {{label:settings.dataCard}} {#data-management}

刪除 Phoenix 的資料。選擇要刪除的資料，然後選擇 **{{label:settings.wipeSubmit}}**。接著輸入 `WIPE` 確認。之後頁面會重新載入。

清除無法復原。如果清除包含 **{{label:settings.wipeCoreLabel}}**，有已核准請求仍在執行時，Phoenix 會拒絕它。

### {{label:settings.wipeCoreLabel}} {#wipe-core}

刪除所有存取金鑰、待處理核准和實體提示，並把所有設定重設為預設值。此選項預設為開啟。它也會關閉緊急停止開關。

它還會刪除稽核日誌、{{label:conversations.title}}、變更歷史、路由統計和速率限制計數。它還會移除 Phoenix 建立的語音助理，除非它是 Home Assistant 唯一的助理。它也會刪除此瀏覽器中的 {{label:agentchat.title}} 對話，但不會刪除其他瀏覽器中的對話。

它會讓每個透過 OAuth 使用 Phoenix 的應用程式登出，停止正在執行的{{label:settings.healthLabel}}掃描，並清除{{label:attention.title}}中已中斷的智慧體操作。結果未知的行事曆變更仍會列在那裡。

{{label:settings.healthLabel}}會失去它的設定、結果、排除項目、已忽略的發現和{{label:health.placesTitle}}。每小時決策請求上限的計數會重設，智慧體限時調高的日誌等級也會立即恢復。

它會保留安全副本、行事曆變更記錄、儀表板資源記錄，以及安全檢查下載的位置資料。要移除它們，請參閱[完全移除 Phoenix](guide:topic.security#removing)。

### {{label:settings.wipeProvidersLabel}} {#wipe-providers}

刪除所有 AI 和決策提供者帳戶及其金鑰。{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和命令路由會失去帳戶，{{label:settings.aiDecisionsHeading}}也會停用。Phoenix 也會移除它建立的語音助理，除非它是 Home Assistant 唯一的助理。此選項預設為開啟。

### {{label:settings.wipeRulesLabel}} {#wipe-rules}

刪除所有層級的每條護欄。門鎖和警報控制面板的初始護欄不會回來，因此之後不會有任何護欄適用。它還會取代 Phoenix 無法讀取的護欄檔案。預設為關閉。

## {{label:settings.keepCard}} {#keep-settings}

更換發行版之前請選擇 **{{label:settings.keepSubmit}}**，這樣就不必重新設定 Phoenix。移除 Phoenix 時，它會保留您的存取金鑰、登入和設定。

輸入 `KEEP` 以確認。它適用於接下來一天內的一次移除，此視窗會顯示這一天何時結束。若要恢復為刪除存取金鑰、登入和設定，請選擇 **{{label:settings.keepCancel}}**。

{{label:settings.keepProvidersLabel}}會同時保留您的 AI 提供者帳戶及其 API 金鑰。預設開啟。選擇 **{{label:settings.keepSubmit}}** 之後無法變更，因此請先設定。

相關：[更換 Phoenix 發行版](guide:topic.pro#change-editions)
