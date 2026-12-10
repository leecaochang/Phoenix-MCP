---
{ "id": "window.capabilities", "title": "{{label:accessKeys.cardCapabilities}}", "parent": "workspace.accessKeys", "order": 3, "keywords": ["工具", "權限", "核准", "拒絕存取", "允許", "確認"], "sectionKeywords": { "esphome-write": ["ESPHome", "密鑰", "Pro"], "core-config": ["時區", "住家位置", "單位", "國家", "Pro"], "debug-read": ["偵錯日誌", "整合日誌", "Pro"], "yaml-write": ["YAML", "Pro"], "file-write": ["www", "Pro"], "modes": ["核准", "佇列"], "physical-control": ["門鎖", "警報", "捲簾", "閥門", "車庫門"], "restart": ["重新啟動"], "backup": ["快照"], "camera-read": ["影像", "快照"], "filesystem": ["www", "themes", "檔案"], "lovelace-write": ["Lovelace", "儀表板"], "statistics-write": ["統計資料", "電錶", "能源尖峰"], "dashboard-resources": ["自訂卡片", "JavaScript"], "yaml-edit": ["configuration.yaml", "重新載入"], "esphome-flash": ["韌體", "OTA"], "registry-write": ["重新命名實體", "實體 ID"], "radio-write": ["Zigbee", "ZHA"], "log-control": ["偵錯日誌"] } }
---
能力決定金鑰可以使用哪些工具。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定這些工具可以作用於哪些裝置和實體。

Phoenix 依風險把能力分組放在各個分頁中，從{{label:caps.tierRead}}到{{label:caps.tierIrreversible}}。

每項能力可設為{{label:caps.modeDeny}}、{{label:caps.modeAllow}}或{{label:caps.modeConfirm}}。用{{label:accessKeys.createAccessKey}}建立的金鑰，每項能力都從{{label:caps.modeDeny}}開始。設定精靈建立的金鑰從你在精靈中選擇的角色開始。

## {{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}} {#modes}

- **{{label:caps.modeDeny}}**：智慧體不能使用這些工具。它們不會提供給智慧體，除非啟用了{{label:accessKeys.announceAllLabel}}。
- **{{label:caps.modeAllow}}**：智慧體可以自由使用它們。
- **{{label:caps.modeConfirm}}**：變更會在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待你決定。使用同一能力的讀取會直接執行。

{{label:caps.tierRead}}和{{label:caps.tierEveryday}}只能設為{{label:caps.modeDeny}}或{{label:caps.modeAllow}}。它們的{{label:caps.modeConfirm}}按鈕會顯示為灰色。

變更會立即生效。放寬能力會讓智慧體繼續。收緊能力會拒絕智慧體已在進行的請求。你核准請求時，Phoenix 會再次檢查能力。如果現在為{{label:caps.modeDeny}}，請求會失敗。

有些變更即使設為{{label:caps.modeAllow}}也會等待你的核准，例如新增自訂卡片的儀表板變更。

相關：[哪些變更一律需要核准](guide:topic.approvalOnAllow)、[{{label:accessKeys.inlineWaitLabel}}](guide:window.keySettings#inline-wait)、[直通模式會開放什麼](guide:topic.passThrough)

## {{label:caps.tierRead}} {#reads}

### {{label:caps.cap_config_read.label}} {#config-read}

讀取 Home Assistant 的設定（例如版本和單位制），以及能源設定、太陽能預測和藍圖。讀取到的設定不包含精確座標、網址和檔案路徑。

智慧體還可以等待實體發生變化、查看 Assist 如何理解一句話，以及測試觸發器或條件。這些功能只涉及金鑰可以讀取的實體。直通模式允許它。

{{tools:cap_config_read}}

### {{label:caps.cap_camera_read.label}} {#camera-read}

從金鑰可存取的攝影機和影像實體取得靜態影像，例如掃地機地圖或門鈴快照。沒有角色允許它，直通模式也不允許。

以媒體來源使用攝影機、影像實體或攝影機錄影的操作也需要它。例如附加到{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}任務的圖片。使用私人相片、檔案或擷取畫面庫的操作同樣需要它。

{{tools:cap_camera_read}}

### {{label:caps.cap_template_render.label}} {#template-render}

渲染 Home Assistant 範本，讓智慧體可以計算數值，或在使用範本前先試一試。範本只能讀取金鑰可以讀取的實體，`area_entities()` 這類函式不傳回任何內容。直通模式允許它。

{{tools:cap_template_render}}

### {{label:caps.cap_log_read.label}} {#log-read}

讀取系統日誌、日誌簿、通知和整合日誌級別。直通模式不允許它。

Phoenix 會隱藏金鑰無法讀取的實體 ID。訊息仍可能用文字提到某個裝置或實體，例如「Front Door Lock is unavailable」。

{{tools:cap_log_read}}

### {{label:caps.cap_search.label}} {#search}

在金鑰可存取的範圍內搜尋並描述實體、分區、關係和可用操作，包括試運作。每個角色和直通模式都允許它。

{{tools:cap_search}}

### {{label:caps.cap_registry_read.label}} {#registry-read}

列出分區、樓層、區域、裝置、自動化、腳本、場景、輔助項目和分類，智慧體由此查到它們的名稱和 ID。每個角色和直通模式都允許它。

{{tools:cap_registry_read}}

### {{label:caps.cap_traces.label}} {#traces}

讀取自動化和腳本的執行追蹤，智慧體要靠它查明某次執行為什麼失敗或沒有執行。它只涵蓋金鑰可以讀取的自動化和腳本，並隱藏金鑰無法讀取的任何實體的值。直通模式允許它。

{{tools:cap_traces}}

### {{label:caps.cap_diagnostics.label}} {#diagnostics}

讀取系統健康狀況、修復項、設定檢查、無線網路和 ESPHome 概覽，並校驗自動化和腳本。搭配 {{label:caps.cap_log_read.label}}，它還會讀取故障日誌、Phoenix 自己的診斷，以及該金鑰調高過日誌級別的整合的偵錯記錄。直通模式允許它。

與[日誌訊息](guide:#log-read)一樣，修復項和故障日誌也可能提到金鑰無法讀取的裝置或實體。

{{tools:cap_diagnostics}}

### {{label:caps.cap_filesystem.label}} {#filesystem}

讀取 www、themes 和 custom_templates 資料夾中的文字檔案，例如自訂卡片的程式碼或主題。對於處理儀表板或範本的智慧體，請設為{{label:caps.modeAllow}}。讀取回傳的是檔案原文，因此它可以寫出金鑰看不到的實體。直通模式不允許它。

{{tools:cap_filesystem}}

## {{label:caps.tierEveryday}} {#everyday}

### {{label:caps.cap_broadcast.label}} {#broadcast}

透過 Assist 衛星裝置廣播訊息、在其上發起對話，並在喇叭上播放公告和語音文字。金鑰還需要對喇叭有 {{label:perms.letterGreen}}。一般播放只需要這一點。直通模式允許它。

{{tools:cap_broadcast}}

### {{label:caps.cap_service_response.label}} {#service-response}

傳回操作回應的資料。沒有它，Phoenix 會拒絕只傳回資料的操作，例如天氣預報和 Music Assistant 音樂庫搜尋。其他操作仍會執行，但不傳回資料。直通模式允許它。

{{tools:cap_service_response}}

### {{label:caps.cap_esphome_yaml.label}} {#esphome-yaml}

讀取和搜尋 ESPHome 裝置設定。搭配 ESPHome Device Builder，它還可以校驗、編譯和檢查裝置。安裝韌體還需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。直通模式不允許它。

{{tools:cap_esphome_yaml}}

## {{label:caps.tierConfigWrite}} {#config-changes}

直通模式不允許其中任何一項，因此每項都保留你設定的模式。

### {{label:caps.cap_automation_write.label}} {#automation-write}

讀取、建立、編輯和刪除自動化。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)不限制它們，因此自動化可以操作金鑰無法存取的實體。

智慧體儲存或啟動自動化時，[護欄](guide:window.guardrails#which-rule)仍然適用：對設為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的實體的呼叫會被拒絕，對設為{{label:rules.modeConfirm}}的實體的呼叫要等你核准。讀取回傳的是自動化原文，因此它可以寫出金鑰看不到的實體。

即使設為{{label:caps.modeAllow}}，[有些新增項目也需要你的核准](guide:topic.approvalOnAllow#automations)，例如藍圖，或在主機上執行程式碼的呼叫。

{{tools:cap_automation_write}}

### {{label:caps.cap_script_write.label}} {#script-write}

讀取、建立、編輯和刪除腳本。和自動化一樣，腳本可以操作金鑰無法存取的實體。智慧體儲存腳本時同樣適用這些護欄，讀取回傳的是腳本原文。即使設為{{label:caps.modeAllow}}，[有些新增項目也需要你的核准](guide:topic.approvalOnAllow#automations)。

{{tools:cap_script_write}}

### {{label:caps.cap_blueprint_write.label}} {#blueprint-write}

建立、編輯和刪除藍圖。要寫入藍圖，金鑰還需要依藍圖類型擁有{{label:caps.cap_automation_write.label}}或{{label:caps.cap_script_write.label}}。如果該能力或{{label:caps.cap_blueprint_write.label}}為{{label:caps.modeDeny}}，Phoenix 就會拒絕寫入。任一為{{label:caps.modeConfirm}}，寫入就會等待你的核准。

自動化的核准規則同樣適用於此。Phoenix 會拒絕藍圖中除 `!input` 以外的 YAML 標籤，例如 `!include` 或 `!env_var`，因為它們會讀取主機上的檔案和環境變數。

{{tools:cap_blueprint_write}}

### {{label:caps.cap_scene_write.label}} {#scene-write}

讀取、建立、編輯和刪除場景。金鑰需要對場景中的每個實體有 {{label:perms.letterGreen}}。已不存在的實體不計算在內，因此編輯可以將其刪除。

{{tools:cap_scene_write}}

### {{label:caps.cap_helper_write.label}} {#helper-write}

建立、編輯和刪除輔助項目（例如輸入類輔助項目、計時器、區域和範本輔助項目），並變更其設定。{{label:accessKeys.permissionsTree}}不限制智慧體編輯或刪除哪些輸入類、計數器、計時器或排程輔助項目。

區域、標籤和人員需要 {{label:perms.letterGreen}}，輔助項目設定中使用的每個實體也一樣。刪除範本輔助項目還需要{{label:caps.cap_integration_write.label}}。

{{tools:cap_helper_write}}

### {{label:caps.cap_calendar_write.label}} {#calendar-write}

在金鑰擁有 {{label:perms.letterGreen}} 的行事曆上建立、變更和刪除事件，前提是該行事曆所屬的整合支援。已刪除的事件無法復原。

{{tools:cap_calendar_write}}

## {{label:caps.tierSystem}} {#system}

直通模式不允許其中任何一項，因此每項都保留你設定的模式。

### {{label:caps.cap_physical_control.label}} {#physical-control}

控制門鎖、警報控制面板、捲簾和閥門，無論透過它們自身的操作，還是其他會作用到它們的操作。`zwave_js.set_value` 這類原始裝置命令始終需要它，裝置上有這些實體時，其 ESPHome 操作也需要。

你在 Home Assistant 中變成門鎖、捲簾或閥門的開關也需要它。變成燈、風扇或警報器的開關則不需要。

智慧體還需要在{{label:accessKeys.permissionsTree}}中對它們有 {{label:perms.letterGreen}}。原始命令或 ESPHome 操作需要對其裝置能操作的一切擁有 {{label:perms.letterGreen}}，包括按鈕。變更 Zigbee 裝置的無線電工具也需要{{label:caps.cap_physical_control.label}}。

建立或編輯包含門鎖、警報控制面板、捲簾或閥門的場景也需要此能力。

{{tools:cap_physical_control}}

### {{label:caps.cap_notify.label}} {#notify}

透過自己的工具、通知操作或其他透過通知實體傳送訊息的操作傳送通知。手機以外的[舊版通知操作](guide:topic.approvalOnAllow#notify)一律需要你的核准，即使設為{{label:caps.modeAllow}}也一樣。

{{tools:cap_notify}}

### {{label:caps.cap_restart.label}} {#restart}

重新啟動或停止 Home Assistant 並安裝更新，但 ESPHome 韌體更新除外，它需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。[每次更新都需要你的核准](guide:topic.approvalOnAllow#updates)，即使設為{{label:caps.modeAllow}}也一樣。

有了 Pro，它還允許重新安裝由 Marketplace 安裝的整合。每次重新安裝都需要你的核准，即使設為{{label:caps.modeAllow}}也一樣。

{{tools:cap_restart}}

### {{label:caps.cap_log_control.label}} {#log-control}

變更某個整合寫入日誌的詳細程度，對整個 Home Assistant 生效。詳細日誌會佔用磁碟空間，還可能記錄敏感資料。

變更可以持續到下次重新啟動、保留過一次重新啟動，或一直保留到有人清除它。持續到下次重新啟動的變更還可以設 5 到 120 分鐘的時限。時限結束時，Phoenix 會恢復原先的級別。

此能力還需要 {{label:caps.cap_log_read.label}}。沒有角色允許它。

{{tools:cap_log_control}}

### {{label:caps.cap_integration_write.label}} {#integration-write}

重新命名整合及其子項目（例如 AI 代理），並變更其選項。還會啟用和停用整合、重新載入和移除整合，並移除裝置。

變更整合時，金鑰需要對該整合擁有的所有內容有 {{label:perms.letterGreen}}，移除裝置時則需要對該裝置有 {{label:perms.letterGreen}}。{{label:shell.tabChanges}}可以還原已移除的範本輔助項目。其他移除都無法還原。

{{tools:cap_integration_write}}

### {{label:caps.cap_integration_reconfigure.label}} {#integration-reconfigure}

重新設定整合並修復其修復項。還會新增子項目（例如 AI 代理）並變更其設定。[子項目設定和修復](guide:topic.approvalOnAllow#integrations)始終需要你的核准，即使設為{{label:caps.modeAllow}}也是如此。

{{tools:cap_integration_reconfigure}}

### {{label:caps.cap_lovelace_write.label}} {#lovelace-write}

讀取和變更儀表板。沒有它，智慧體也無法讀取儀表板。

卡片會以開啟儀表板的人的權限執行。因此，即使設為{{label:caps.modeAllow}}，[有些儀表板變更也會等待你的核准](guide:topic.approvalOnAllow#dashboards)，例如新增範本或自訂卡片的變更。

Phoenix 會先測試儀表板變更中的新範本。如果某個範本耗時過長或超出限制，或者測試本身失敗，Phoenix 會拒絕該變更。

{{tools:cap_lovelace_write}}

### {{label:caps.cap_registry_write.label}} {#registry-write}

重新命名和刪除實體，並變更其分區、裝置類別、分類和類別。它還可以編輯裝置，並管理分區、樓層、分類和類別。實體的 ID 可以在其域內變更。使用 `recorder.purge_entities` 清除實體的歷史記錄也需要此能力。

{{tools:cap_registry_write}}

### {{label:caps.cap_radio_write.label}} {#radio-write}

管理 Zigbee、Thread、Matter 和 Z-Wave 網路及其裝置。掃描網路還需要 {{label:caps.cap_diagnostics.label}}；變更裝置、綁定和群組還需要 {{label:caps.cap_physical_control.label}}。

{{tools:cap_radio_write}}

### {{label:caps.cap_energy_write.label}} {#energy-write}

變更能源儀表板的電網、太陽能、電池、瓦斯和水來源、它們的價格，以及個別裝置。智慧體一次變更一項，它新增的實體必須是金鑰可以讀取的。可在{{label:shell.tabChanges}}中還原先前的設定。

{{tools:cap_energy_write}}

### {{label:caps.cap_statistics_write.label}} {#statistics-write}

修復 Recorder 統計資料，也就是能源儀表板和歷史圖表讀取的資料。電錶更換或重設後，代理可以調整總和。當 Home Assistant 回報某項統計資料有問題時，代理還可以刪除它，或讓它改用實體的新單位。實體已不存在的統計資料需要直通存取金鑰。

任何修復都可以在{{label:shell.tabChanges}}中還原。Phoenix 會為已刪除統計資料的每小時資料保留安全副本，最長 30 天。

{{tools:cap_statistics_write}}

### {{label:caps.cap_esphome_flash.label}} {#esphome-flash}

透過 ESPHome Device Builder 在 ESPHome 裝置上安裝韌體。它還需要 {{label:caps.cap_esphome_yaml.label}}。只有{{label:personas.esphome.label}}角色允許它，並且需要你的核准。ESPHome 裝置上的 `update.install` 也需要此能力，而不是{{label:caps.cap_restart.label}}。

{{tools:cap_esphome_flash}}

### {{label:caps.cap_yaml_edit.label}} {#yaml-edit}

讀取 Home Assistant 的 YAML 設定檔並執行其重新載入操作。它還會為設定檢查新增檔案和行號。讀取回傳的是檔案原文（憑證已隱藏），因此它可以寫出金鑰看不到的實體。

{{tools:cap_yaml_edit}}

### {{label:caps.cap_file_write.label}} {{pro}} {#file-write}

在 www、themes 和 custom_templates 資料夾中建立和取代文字檔案。www 中的檔案無需登入即可開啟，寫在那裡的指令碼會在任何載入它的瀏覽器中執行。[{{label:personas.home_admin.label}}和{{label:personas.dashboard_designer.label}}](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。

對於這些資料夾中由 `configuration.yaml` 載入的檔案，除主題外，Phoenix 一律拒絕變更。若要變更這類檔案，智慧體需要{{label:caps.cap_yaml_write.label}}。

Phoenix 也會拒絕在 YAML 檔案中加入 `!secret` 之類標籤的寫入。引用機密的主題會把它的值傳送給每個登入的人。

{{tools:cap_file_write}}

### {{label:caps.cap_yaml_write.label}} {{pro}} {#yaml-write}

重寫 YAML 檔案，或變更其中的一個鍵。智慧體還需要{{label:caps.cap_yaml_edit.label}}，因為它會先讀取檔案再變更。[{{label:personas.automation_builder.label}}、{{label:personas.power_user.label}}和{{label:personas.home_admin.label}}](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。

Phoenix 拒絕變更以下設定：

- 登入和多重要素驗證設定
- packages
- 動作可以讀寫的資料夾，以及媒體資料夾
- 額外的前端模組
- YAML 儀表板及其資源
- `http:` 下的代理、跨來源和 IP 封鎖設定

對自動化、腳本或場景的變更還需要相應的能力：{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}。意圖腳本需要{{label:caps.cap_script_write.label}}，會執行動作的範本需要{{label:caps.cap_automation_write.label}}。它會接受與自動化、腳本和場景工具相同的檢查。只要{{label:caps.cap_yaml_write.label}}或該能力為{{label:caps.modeConfirm}}，變更就會等待你的核准。

即使設為{{label:caps.modeAllow}}，[有些 YAML 變更也需要你的核准](guide:topic.approvalOnAllow#yaml)，例如新增 shell 命令。

有了這項能力，自動化、腳本和場景工具還可以變更 `configuration.yaml` 所包含檔案中的項目。如果{{label:caps.cap_yaml_write.label}}為{{label:caps.modeConfirm}}，即使{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}為{{label:caps.modeAllow}}，每項此類變更也會等待你的核准。套件中或直接寫在 `configuration.yaml` 中的項目仍然唯讀。

你核准後，{{label:settings.healthLabel}}的修復也可以變更這些檔案中的項目。

{{tools:cap_yaml_write}}

### {{label:caps.cap_esphome_write.label}} {{pro}} {#esphome-write}

透過 Device Builder 編輯、建立、還原、封存和重新命名 ESPHome 裝置檔案，並在 ESPHome 的 `secrets.yaml` 中儲存值。它還需要{{label:caps.cap_esphome_yaml.label}}，重新命名裝置還需要{{label:caps.cap_esphome_flash.label}}，因為它會安裝韌體。[{{label:personas.esphome.label}}和{{label:personas.home_admin.label}}](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。

無論設為哪種模式，儲存機密都一律等待你的核准，因為值由你在核准時輸入。智慧體永遠看不到它。被取代的值無法還原。

{{tools:cap_esphome_write}}

### {{label:caps.cap_core_config.label}} {{pro}} {#core-config}

變更 Home Assistant 的住家位置、時區、國家、貨幣、語言和單位系統。每次變更都需要你的核准，因此不能設為{{label:caps.modeAllow}}。只有[{{label:personas.home_admin.label}}](guide:window.persona#pro)角色將它設為{{label:caps.modeConfirm}}。

{{label:workspace.review}}會向你顯示舊值和新值。智慧體永遠看不到已儲存的位置，但仍然可以設定新的位置。Phoenix 不保留較早的版本，因此{{label:shell.tabChanges}}無法撤回變更。

{{tools:cap_core_config}}

### {{label:caps.cap_debug_read.label}} {{pro}} {#debug-read}

讀取[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)在該設定啟用期間收集的記錄。智慧體還需要{{label:caps.cap_log_read.label}}和{{label:caps.cap_diagnostics.label}}。

日誌讀取無法等待你的核准，因此{{label:caps.modeConfirm}}的效果與{{label:caps.modeDeny}}相同。沒有任何角色允許它。

{{tools:cap_debug_read}}

## {{label:caps.tierIrreversible}} {#high-risk}

### {{label:caps.cap_backup.label}} {#backup}

列出備份並建立新備份，備份內容和加密方式沿用 Home Assistant 的備份設定。智慧體無法還原備份，請在 Home Assistant 中還原。

{{tools:cap_backup}}

### {{label:caps.cap_dashboard_resources.label}} {#dashboard-resources}

新增、變更和移除儀表板資源，即儀表板載入的 JavaScript 和 CSS 檔案，包括自訂卡片。每次變更都需要您核准，因此沒有{{label:caps.modeAllow}}選項。檔案必須來自 `/local/` 或 `/hacsfiles/`，而且 Phoenix 只變更和移除它自己新增的資源。

每個開啟儀表板的瀏覽器都會以該使用者的 Home Assistant 存取權限執行這些 JavaScript 檔案。管理員的瀏覽器開啟 Phoenix MCP 面板時也會執行其中的 JavaScript 模組，面板由此讀取它們新增的自訂卡片。

{{tools:cap_dashboard_resources}}

## 不需要能力的工具 {#no-capability}

[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定它們能觸及哪些實體。會做出變更的工具，只有在權限樹於至少一個域、裝置或實體上給金鑰 {{label:perms.letterGreen}} 時，Phoenix 才會提供。直通存取金鑰，或啟用了{{label:accessKeys.announceAllLabel}}的金鑰，一律會取得這些工具。

有些呼叫仍需要一項能力，例如鎖門需要{{label:caps.cap_physical_control.label}}。

{{tools:none}}
