---
{ "id": "window.capabilities", "title": "{{label:accessKeys.cardCapabilities}}", "parent": "workspace.accessKeys", "order": 3, "keywords": ["工具", "權限", "核准", "拒絕存取", "允許", "確認"], "sectionKeywords": { "esphome-write": ["ESPHome", "密鑰", "Pro"], "core-config": ["時區", "住家位置", "單位", "國家", "Pro"], "debug-read": ["偵錯日誌", "整合日誌", "Pro"], "yaml-write": ["YAML", "Pro"], "file-write": ["www", "Pro"], "modes": ["核准", "佇列"], "physical-control": ["門鎖", "警報", "捲簾", "閥門", "車庫門"], "restart": ["重新啟動"], "backup": ["快照"], "camera-read": ["影像", "快照"], "filesystem": ["www", "themes", "檔案"], "lovelace-write": ["Lovelace", "儀表板"], "statistics-write": ["統計資料", "電錶", "能源尖峰"], "dashboard-resources": ["自訂卡片", "JavaScript"], "yaml-edit": ["configuration.yaml", "重新載入"], "esphome-flash": ["韌體", "OTA"], "registry-write": ["重新命名實體", "實體 ID"], "radio-write": ["Zigbee", "ZHA"], "log-control": ["偵錯日誌"] } }
---
能力決定金鑰可以使用哪些工具。每項能力可設為{{label:caps.modeDeny}}、{{label:caps.modeAllow}}或{{label:caps.modeConfirm}}。新金鑰的每項能力都從{{label:caps.modeDeny}}開始。

能力決定智慧體可以做哪類事情。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定它可以對哪些裝置和實體做。

## {{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}} {#modes}

- **{{label:caps.modeDeny}}**：智慧體不能使用這些工具。它們不會提供給智慧體，除非開啟了{{label:accessKeys.announceAllLabel}}。
- **{{label:caps.modeAllow}}**：智慧體可以自由使用它們。
- **{{label:caps.modeConfirm}}**：變更會在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待你決定。使用同一能力的讀取會直接執行。

{{label:caps.tierRead}}和{{label:caps.tierEveryday}}只能設為{{label:caps.modeDeny}}或{{label:caps.modeAllow}}。它們的{{label:caps.modeConfirm}}按鈕會顯示為灰色。

變更會立即生效。放寬能力會讓智慧體繼續。收緊能力會拒絕智慧體已在進行的請求。你核准請求時，Phoenix 會再次檢查能力。如果現在為{{label:caps.modeDeny}}，請求會失敗。

相關：[{{label:accessKeys.inlineWaitLabel}}](guide:window.keySettings#inline-wait)、[直通模式會開放什麼](guide:topic.passThrough)

## {{label:caps.tierRead}} {#reads}

### {{label:caps.cap_config_read.label}} {#config-read}

讀取 Home Assistant 的設定（例如版本和單位制），以及能源設定、太陽能預測、藍圖和 MESA 策略。讀取到的設定不包含精確座標、網址和檔案路徑。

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

這些訊息由 Home Assistant 和整合寫入。Phoenix 會隱藏金鑰無法讀取的實體 ID。訊息仍可能用文字提到某個裝置或實體，例如「Front Door Lock is unavailable」。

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

讀取系統健康狀況、修復項、設定檢查、無線網路和 ESPHome 概覽，並校驗自動化和腳本。搭配 {{label:caps.cap_log_read.label}}，它還會讀取故障日誌、擷取的偵錯記錄和 Phoenix 自己的診斷。直通模式允許它。

與[日誌訊息](guide:#log-read)一樣，修復項和故障日誌也可能提到金鑰無法讀取的裝置或實體。

{{tools:cap_diagnostics}}

### {{label:caps.cap_filesystem.label}} {#filesystem}

讀取 www、themes 和 custom_templates 資料夾中的文字檔案，例如自訂卡片的程式碼或主題。對於處理儀表板或範本的智慧體，請設為{{label:caps.modeAllow}}。直通模式不允許它。

{{tools:cap_filesystem}}

## {{label:caps.tierEveryday}} {#everyday}

### {{label:caps.cap_broadcast.label}} {#broadcast}

透過 Assist 衛星裝置廣播訊息、在其上發起對話，並在喇叭上播放公告和語音文字。金鑰還需要對喇叭有 {{label:perms.letterGreen}}。一般播放只需要 {{label:perms.letterGreen}}。直通模式允許它。

{{tools:cap_broadcast}}

### {{label:caps.cap_service_response.label}} {#service-response}

傳回操作回應的資料。沒有它，大多數操作仍會執行，但不傳回資料。Phoenix 會拒絕只傳回資料的操作，例如天氣預報和 Music Assistant 音樂庫搜尋。直通模式允許它。

{{tools:cap_service_response}}

### {{label:caps.cap_esphome_yaml.label}} {#esphome-yaml}

讀取和搜尋 ESPHome 裝置設定。搭配 ESPHome Device Builder，它還可以校驗、編譯和檢查裝置。安裝韌體還需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。直通模式不允許它。

{{tools:cap_esphome_yaml}}

## {{label:caps.tierConfigWrite}} {#config-changes}

直通模式從不變更這些能力；每項都保留自己的設定。

### {{label:caps.cap_automation_write.label}} {#automation-write}

讀取、建立、編輯和刪除自動化。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)不限制它們，因此自動化可以操作金鑰無法存取的實體。

有些新增項目一律需要您核准，即使設為{{label:caps.modeAllow}}也一樣。它們是藍圖、範本化的動作名稱、重新啟動或更新，以及變更住家位置或預設日誌層級。把攝影機或影像的快照或攝影機錄影儲存為檔案，以及執行程式碼或觸及主機的呼叫，也是如此。

{{tools:cap_automation_write}}

### {{label:caps.cap_script_write.label}} {#script-write}

讀取、建立、編輯和刪除腳本。和自動化一樣，腳本可以操作金鑰無法存取的實體，並適用相同的核准規則。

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

### {{label:caps.cap_physical_control.label}} {#physical-control}

控制門鎖、警報控制面板、捲簾和閥門，無論透過它們自身的操作，還是其他會作用到它們的操作。`zwave_js.set_value` 這類原始裝置命令始終需要它，裝置上有這些實體時，其 ESPHome 操作也需要。

智慧體還需要在{{label:accessKeys.permissionsTree}}中對它們有 {{label:perms.letterGreen}}。原始命令或 ESPHome 操作需要對其裝置能操作的一切擁有 {{label:perms.letterGreen}}，包括按鈕。變更 Zigbee 裝置的無線電工具也需要{{label:caps.cap_physical_control.label}}。

建立或編輯包含這些實體的場景也需要此能力。

{{tools:cap_physical_control}}

### {{label:caps.cap_notify.label}} {#notify}

透過自己的工具、通知操作或其他透過通知實體傳送訊息的操作傳送通知。手機以外的舊版通知操作一律需要您核准，即使設為{{label:caps.modeAllow}}也一樣。

{{tools:cap_notify}}

### {{label:caps.cap_restart.label}} {#restart}

重新啟動或停止 Home Assistant 並安裝更新，但 ESPHome 韌體更新除外，它需要[{{label:caps.cap_esphome_flash.label}}](guide:#esphome-flash)。每次更新都需要您核准，即使設為{{label:caps.modeAllow}}也一樣。

核准請求會像 Home Assistant 的安裝對話框一樣，顯示該更新的版本資訊或其連結。在 Home Assistant 2026.12 或更新版本中，核准還會顯示整合要求在安裝前完成的步驟，例如喚醒處於休眠的電池裝置。

版本資訊連結旁會註明它開啟的網站。Phoenix 會省略任何不是一般網頁位址的內容，包括帶有使用者名稱的位址。

{{tools:cap_restart}}

### {{label:caps.cap_log_control.label}} {#log-control}

變更某個整合寫入日誌的詳細程度，對整個 Home Assistant 生效。詳細日誌會佔用磁碟空間，還可能記錄敏感資料。

變更可以持續到下次重新啟動、保留過一次重新啟動，或一直保留到有人清除它。持續到下次重新啟動的變更還可以設 5 到 120 分鐘的時限，時間到後 Phoenix 會恢復原先的級別。

此能力還需要 {{label:caps.cap_log_read.label}}。沒有角色允許它。

{{tools:cap_log_control}}

### {{label:caps.cap_integration_write.label}} {#integration-write}

重新命名整合及其子項目（例如 AI 代理），並變更其選項。還會啟用和停用整合、重新載入和移除整合，並移除裝置。

變更整合時，金鑰需要對該整合擁有的所有內容有 {{label:perms.letterGreen}}，移除裝置時則需要對該裝置有 {{label:perms.letterGreen}}。請仔細核對每一次移除。{{label:shell.tabChanges}}可以還原已移除的範本輔助項目，但無法還原其他移除。

{{tools:cap_integration_write}}

### {{label:caps.cap_integration_reconfigure.label}} {#integration-reconfigure}

重新設定整合並修復其修復項。還會新增子項目（例如 AI 代理）並變更其設定。子項目設定和修復始終需要你的核准，即使設為{{label:caps.modeAllow}}也是如此。

{{tools:cap_integration_reconfigure}}

### {{label:caps.cap_lovelace_write.label}} {#lovelace-write}

讀取和變更儀表板。沒有它，智慧體也無法讀取儀表板。

卡片會以開啟儀表板的人的權限執行。因此，有些變更即使設為{{label:caps.modeAllow}}也會等待你的核准。

這些變更會新增範本，或新增、變更任何自訂卡片。新增來自其他網站的圖片或連結，或新增指令碼連結、data 連結的變更也一樣。完整存放在卡片某個設定中的 PNG、JPEG、GIF 或 WebP 圖片除外。智慧體還原先前的佈局並帶回此類卡片時也是如此。

把僅限管理員的儀表板設為所有人可見，也會等待你的核准。

儀表板上已有且未變更的自訂卡片不算在內。不含以上內容的內建卡片遵循你設定的模式。

Phoenix 會先試執行儀表板變更中的新範本。如果某個範本當機、耗時過長或超出限制，Phoenix 會拒絕該變更。

{{tools:cap_lovelace_write}}

### {{label:caps.cap_registry_write.label}} {#registry-write}

重新命名實體，變更其分區、裝置、分類和類別，並刪除它們。它還可以編輯裝置，並管理分區、樓層、分類和類別。實體的 ID 可以在其域內變更。使用 `recorder.purge_entities` 清除實體的歷史記錄也需要此能力。

{{tools:cap_registry_write}}

### {{label:caps.cap_radio_write.label}} {#radio-write}

管理 Zigbee、Thread、Matter 和 Z-Wave 網路及其裝置。掃描網路還需要 {{label:caps.cap_diagnostics.label}}；變更裝置、綁定和群組還需要 {{label:caps.cap_physical_control.label}}。

{{tools:cap_radio_write}}

### {{label:caps.cap_energy_write.label}} {#energy-write}

變更能源儀表板的電網、太陽能、電池、瓦斯和水來源、它們的價格，以及個別裝置。智慧體一次變更一項，它新增的實體必須是金鑰可以讀取的。可在{{label:shell.tabChanges}}中還原先前的設定。

{{tools:cap_energy_write}}

### {{label:caps.cap_statistics_write.label}} {#statistics-write}

修復 Recorder 統計資料，也就是能源儀表板和歷史圖表讀取的資料。電錶更換或重設後，代理可以調整總和。當 Home Assistant 回報某項統計資料有問題時，代理還可以刪除它，或讓它改用實體的新單位。實體已不存在的統計資料需要直通存取金鑰。

任何修復都可以在{{label:shell.tabChanges}}中還原。Phoenix 會把已刪除統計資料的每小時數值作為安全副本保留，最長 30 天。

{{tools:cap_statistics_write}}

### {{label:caps.cap_esphome_flash.label}} {#esphome-flash}

透過 ESPHome Device Builder 在 ESPHome 裝置上安裝韌體。它還需要 {{label:caps.cap_esphome_yaml.label}}。只有{{label:personas.esphome.label}}角色允許它，並且需要你的核准。ESPHome 裝置上的 `update.install` 也需要此能力，而不是{{label:caps.cap_restart.label}}。

{{tools:cap_esphome_flash}}

### {{label:caps.cap_yaml_edit.label}} {#yaml-edit}

讀取 Home Assistant 的 YAML 設定檔並執行其重新載入操作。它還會為設定檢查新增檔案和行號。

{{tools:cap_yaml_edit}}

### {{label:caps.cap_file_write.label}} {{pro}} {#file-write}
在 www、themes 和 custom_templates 資料夾中建立和取代文字檔案。它僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。www 中的檔案無需登入即可開啟，因此寫在那裡的指令碼會在任何載入它的瀏覽器中執行。[部分角色](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。直通模式從不允許它。

Phoenix 拒絕在 YAML 檔案或 `configuration.yaml` 載入的任何其他檔案中加入 `!secret` 之類的標籤。引用機密的主題會把它的值傳送給每個登入的人。

{{tools:cap_file_write}}

### {{label:caps.cap_yaml_write.label}} {{pro}} {#yaml-write}
重寫 YAML 檔案，或變更其中的一個鍵。它僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。智慧體還需要{{label:caps.cap_yaml_edit.label}}，因為它會先讀取檔案再變更。Phoenix 拒絕變更登入、HTTP、packages、前端模組和儀表板資源設定。[部分角色](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。直通模式從不允許它。

對自動化、腳本或場景的變更還需要相應的能力：{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}。它會接受與自動化、腳本和場景工具相同的檢查。只要{{label:caps.cap_yaml_write.label}}或該能力為{{label:caps.modeConfirm}}，變更就會等待你的核准。

新增[{{label:caps.cap_automation_write.label}}](guide:#automation-write)下清單中任何內容的變更都需要你的核准，即使設為{{label:caps.modeAllow}}也一樣。新增或變更 shell 命令、命令列或 REST 命令也需要你的核准，因為它會從 Home Assistant 主機執行命令或傳送請求。

有了這項能力，自動化、腳本和場景工具還可以變更 `configuration.yaml` 所包含檔案中的自動化、腳本和場景。如果{{label:caps.cap_yaml_write.label}}為{{label:caps.modeConfirm}}，即使{{label:caps.cap_automation_write.label}}、{{label:caps.cap_script_write.label}}或{{label:caps.cap_scene_write.label}}為{{label:caps.modeAllow}}，每項此類變更也會等待你的核准。

套件中或直接寫在 `configuration.yaml` 中的項目仍然唯讀。你核准後，健康檢查的修復也可以變更 `configuration.yaml` 所包含檔案中的自動化、腳本和場景。

{{tools:cap_yaml_write}}

### {{label:caps.cap_esphome_write.label}} {{pro}} {#esphome-write}
透過 Device Builder 編輯、建立、還原、封存和重新命名 ESPHome 裝置檔案。它還會在 ESPHome 的 `secrets.yaml` 中儲存值。它僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。每個工具還需要{{label:caps.cap_esphome_yaml.label}}。重新命名裝置還需要{{label:caps.cap_esphome_flash.label}}，因為它會安裝韌體。[部分角色](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。直通模式從不允許它。

{{tools:cap_esphome_write}}

### {{label:caps.cap_core_config.label}} {{pro}} {#core-config}
變更 Home Assistant 的住家位置、時區、國家、貨幣、語言和單位系統。它僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供。每次變更都需要您核准，因此不能設為{{label:caps.modeAllow}}。[部分角色](guide:window.persona#pro)將它設為{{label:caps.modeConfirm}}。直通模式從不允許它。

「審核」會向您顯示舊值和新值。智慧體永遠看不到已儲存的位置，但仍然可以設定新的位置。

{{tools:cap_core_config}}

### {{label:caps.cap_debug_read.label}} {{pro}} {#debug-read}
讓智慧體讀取[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)開啟期間收集的記錄。它僅在 [Phoenix MCP Pro](guide:topic.pro) 中提供，智慧體還需要{{label:caps.cap_log_read.label}}和{{label:caps.cap_diagnostics.label}}。

日誌讀取無法等待你的核准，因此{{label:caps.modeConfirm}}的效果與{{label:caps.modeDeny}}相同。沒有任何角色允許它，直通模式也不允許。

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

[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定它們能觸及哪些實體。會做出變更的工具，只有在權限樹給金鑰某處「寫入」權限時才會提供。

有些呼叫仍需要一項能力，例如鎖門需要{{label:caps.cap_physical_control.label}}。

{{tools:none}}
