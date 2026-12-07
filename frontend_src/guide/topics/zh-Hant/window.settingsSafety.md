---
{ "id": "window.settingsSafety", "title": "{{label:workspace.safety}}", "parent": "workspace.settings", "order": 4, "sectionKeywords": { "kill-switch": ["緊急", "停止", "停用"], "mesa-mode": ["MESA", "建議", "強制", "執行"], "data-management": ["清除", "刪除", "重設", "擦除"] } }
---
在緊急情況下停止 Phoenix，選擇 MESA 保護裝置的嚴格程度，並刪除 Phoenix 的資料。

## {{label:settings.killSwitchCard}} {#kill-switch}

**{{label:settings.killSwitchDisableLabel}}** 會立即切斷 AI 透過 Phoenix 接觸你家的所有途徑，無需確認。關閉它以恢復存取。不需要重新啟動。

開啟時，工具列上的警告按鈕會引導你回到此開關。

相關：[緊急停止開關會停止什麼](guide:topic.killSwitch)

## {{label:settings.mesaModeLabel}} {#mesa-mode}

當操作違反策略規則時，Phoenix 的裝置安全層 MESA 會做什麼。預設：{{label:settings.mesaModeAdvisory}}。

- {{label:settings.mesaModeOff}}：MESA 不做任何檢查。每個存取金鑰的權限和能力仍然適用。
- {{label:settings.mesaModeAdvisory}}：大多數規則只會警告。隱私規則、唯讀裝置和設為強制的策略仍會阻止。
- {{label:settings.mesaModeEnforced}}：禁止的操作會被阻止，需要確認的操作會等待你的核准。

在任何層級都沒有 MESA 策略的裝置會遵循內建基線：燈被允許，門鎖和警報控制面板被禁止，其他所有都需要核准。匯入的部署預設設定會替換該基線。在依賴 {{label:settings.mesaModeEnforced}} 之前，請先新增策略。

相關：[MESA](guide:workspace.mesa)

## {{label:settings.dataCard}} {#data-management}

刪除 Phoenix 的資料。選擇要刪除的資料，然後選擇 **{{label:settings.wipeSubmit}}**。接著輸入 `WIPE` 確認。之後頁面會重新載入。

清除無法復原。如果清除包含 **{{label:settings.wipeCoreLabel}}**，有已核准請求仍在執行時，Phoenix 會拒絕它。

### {{label:settings.wipeCoreLabel}} {#wipe-core}

刪除所有存取金鑰、待處理核准和實體提示，並把所有設定重設為預設值。這也會關閉緊急停止開關。

它還會刪除稽核日誌、{{label:conversations.title}}、變更歷史、路由統計和速率限制計數。它還會移除 Phoenix 建立的語音助理，除非它是 Home Assistant 唯一的助理。{{label:agentchat.title}}對話也會被刪除，但僅限此瀏覽器。

它會讓每個透過 OAuth 使用 Phoenix 的應用程式登出，停止正在執行的健康檢查掃描，並清空{{label:attention.title}}。健康檢查會失去它的設定、結果、排除項目、已忽略的發現和{{label:health.placesTitle}}。每小時決策請求上限的計數會重設，智慧體限時調高的日誌層級會立即恢復。

它會保留安全副本、行事曆變更記錄、儀表板資源記錄，以及安全檢查下載的位置資料。要移除它們，請參閱[完全移除 Phoenix](guide:topic.security#removing)。

### {{label:settings.wipeProvidersLabel}} {#wipe-providers}

刪除所有 AI 和決策提供者帳戶及其金鑰。{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和命令路由會失去帳戶，{{label:settings.aiDecisionsHeading}}也會關閉。Phoenix 也會移除它建立的語音助理，除非它是 Home Assistant 唯一的助理。

### {{label:settings.wipeMesaLabel}} {#wipe-mesa}

刪除所有層級的每條 MESA 策略，以及你忽略的建議。預設為關閉。
