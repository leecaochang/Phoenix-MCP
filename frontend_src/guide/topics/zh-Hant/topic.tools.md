---
{"id": "topic.tools", "title": "智慧體可以做什麼", "parent": "topic.about", "order": 30, "keywords": ["工具", "工具清單", "MCP 工具", "智慧體可以做什麼", "tools/list"], "sectionKeywords": {"rules": ["拒絕存取", "隱藏工具", "宣告全部工具", "結果大小"], "reading": ["get_state", "get_history", "get_statistics", "search_statistics", "get_entity_image", "get_calendar_events", "get_todo_items", "GetLiveContext", "GetDateTime", "歷史", "統計", "攝影機"], "controlling": ["HassTurnOn", "HassTurnOff", "HassLightSet", "HassFanSetSpeed", "HassClimateSetTemperature", "HassSetPosition", "HassStopMoving", "HassMediaPause", "HassMediaSearchAndPlay", "HassSetVolume", "HassVacuumStart", "HassCancelAllTimers", "HassBroadcast", "原生工具", "門鎖", "捲簾", "HassMediaNext", "HassMediaPrevious", "HassMediaUnpause", "HassMediaPlayerMute", "HassMediaPlayerUnmute", "HassSetVolumeRelative", "HassVacuumCleanArea", "HassVacuumReturnToBase"], "actions": ["call_service", "dry_run_service", "服務", "操作", "重新載入", "重新啟動", "回應資料", "附件", "media-source"], "lists": ["set_todo_item", "create_calendar_event", "update_calendar_event", "delete_calendar_event", "get_calendar_write", "待辦", "行事曆"], "waiting": ["watch_entity", "等待狀態"], "testing": ["test_trigger", "test_condition", "測試自動化", "觸發", "判斷式", "條件"], "home-companion": ["home_request", "家庭請求"], "automations": ["list_automations", "get_automation", "create_automation", "edit_automation", "delete_automation", "list_scripts", "get_script", "create_script", "edit_script", "delete_script", "create_blueprint", "edit_blueprint", "delete_blueprint", "藍圖", "間接控制", "套件", "packages"], "scenes": ["list_scenes", "get_scene", "create_scene", "edit_scene", "delete_scene"], "helpers": ["list_helpers", "create_helper", "edit_helper", "delete_helper", "get_helper_settings", "set_helper_settings", "input_boolean", "計數器", "計時器", "區域", "模板輔助項目"], "dashboards": ["list_dashboards", "create_dashboard", "edit_dashboard", "delete_dashboard", "get_dashboard_config", "set_dashboard_config", "卡片", "儀表板"], "restore": ["還原", "回執", "回復"], "guardrails": ["護欄", "規則", "rule_note", "確認", "唯讀", "隱藏"], "configuration": ["設定", "模板", "日誌", "能源"], "diagnostics": ["搜尋", "登錄檔", "追蹤", "診斷"], "files": ["write_file", "set_yaml_config", "patch_yaml_config", "檔案", "YAML", "www", "themes"], "esphome": ["ESPHome", "韌體"], "system": ["整合", "登錄檔", "無線電", "備份", "重新啟動", "通知", "fix_repair", "set_integration_subentry", "repair_statistic", "統計資料", "子項目", "修復", "Matter", "set_core_config", "時區", "住家位置", "單位系統", "reinstall_integration", "重新安裝"], "introspection": ["自己的請求", "稽核條目"], "household": ["語音", "Assist", "AI 任務", "資料生成", "非管理員"]}}
---
智慧體透過工具工作。[工具參考](guide:topic.toolReference)列出每個工具的參數和呼叫範例。

每個金鑰上的兩個設定限定智慧體能做什麼。[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)決定它可以做哪類事情。[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定它可以對哪些實體做。

## 能力如何生效 {#rules}

- 如果工具的能力為 {{label:caps.modeDeny}}，Phoenix 不會把它提供給智慧體。Phoenix 會在執行前拒絕對它的呼叫。
- **{{label:accessKeys.announceAllLabel}}** 仍會列出所有工具，用於疑難排解。智慧體仍然無法使用隱藏的工具。
- {{label:caps.modeConfirm}}會暫緩變更以等待您的核准。使用同一能力的讀取會直接執行。
- 列出許多實體的結果會在約 64 KB 時停止。

直通模式允許大多數讀取能力，而無需設定它們。每個會變更內容的能力都保留自己的設定。

相關：[拒絕存取、允許和確認](guide:window.capabilities#modes)、[直通模式會開放什麼](guide:topic.passThrough)

## 讀取家庭資訊 {#reading}

智慧體可以讀取目前狀態、歷史、統計、行事曆、待辦清單以及整個家庭的摘要。它們只能看到權限樹允許它們讀取的實體。敏感屬性一律會被移除。

大多數讀取不需要能力，因此只由權限樹決定智慧體能讀取什麼。攝影機和影像實體的影像需要 {{label:caps.cap_camera_read.label}}。搜尋統計需要 {{label:caps.cap_search.label}}，用搜尋篩選條件為歷史或統計挑選實體也需要。

- 歷史和統計每頁最多 1,000 列。狀態變化和統計以一張精簡的表格交給智慧體，使用您家的時區，時間精確到秒，統計值至少保留四位有效數字。
- 有些統計不屬於任何實體，例如公用事業整合匯入的用電量和費用。如果權限樹允許智慧體讀取匯入這些統計的整合，智慧體就能讀取它們。
- 一次行事曆讀取最多涵蓋 31 天和 500 個事件。
- 智慧體可以要求每邊最多 2048 像素的攝影機影像，或不指定尺寸以取得攝影機本身的尺寸。
- 影像實體的影像總是保持其本身的尺寸。Phoenix 會拒絕超過 4 MiB 的任何影像。
- 屬性值摘要最多涵蓋 7 天。

允許它的能力：[{{label:caps.cap_camera_read.label}}](guide:window.capabilities#camera-read)、[{{label:caps.cap_search.label}}](guide:window.capabilities#search)

本群組每個工具及其參數：[工具參考](guide:topic.tools-reading)

## 控制裝置 {#controlling}

智慧體可以開啟和關閉裝置，設定燈、風扇、溫控裝置、捲簾和音量，控制媒體播放器和掃地機器人，並取消計時器。這些命令與助理使用的命令相同。每個目標都需要權限樹中的{{label:perms.levelWrite}}權限。

助理和{{label:settings.voiceCard}}會告訴 Phoenix 是哪個裝置聽到了請求，例如語音衛星。外部應用程式也可以指明自己的裝置。

如果金鑰能讀取該裝置，而命令使用的名稱由兩個實體共用，命令會作用於該裝置所在分區中的那個實體。Phoenix 也會把這個分區告訴智慧體。

相關：[智慧體端點](guide:topic.agentEndpoints#device)

門鎖、警報、捲簾和閥門還需要{{label:caps.cap_physical_control.label}}。任何會作用到它們的其他操作也需要，例如整合自帶的開鎖操作；`zwave_js.set_value` 這類原始裝置命令無論指向哪個實體都需要。

設為{{label:caps.modeConfirm}}時，包含其中一項的命令會等待您的核准。設為{{label:caps.modeDeny}}時，智慧體無法控制它們。

原始 Z-Wave 或 ISY 命令作用於整個裝置。智慧體需要對裝置能操作的一切（例如門鎖、燈和開關）有{{label:perms.levelWrite}}權限，護欄也會檢查裝置的每個實體。Phoenix 會拒絕啟用 `broadcast` 的 Z-Wave 多點傳送，因為它會到達網路中的每個裝置。

透過語音助理衛星播報訊息，或在其上發起對話，需要{{label:caps.cap_broadcast.label}}。護欄也會檢查每個命令。

允許它的能力：[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)、[{{label:caps.cap_broadcast.label}}](guide:window.capabilities#broadcast)

相關：[適用哪條護欄](guide:window.guardrails#which-rule)

本群組每個工具及其參數：[工具參考](guide:topic.tools-controlling)

## 執行任意操作 {#actions}

智慧體還可以在擁有{{label:perms.levelWrite}}權限的目標上執行 Home Assistant 操作，並先預覽結果。目標必須是該操作適用的對象，因此對開關執行 `light.turn_on` 會被拒絕。`homeassistant.turn_on`、`turn_off`、`toggle` 和 `update_entity` 適用於任何域的實體。少數操作需要更多條件：

- 重新啟動或停止 Home Assistant 需要{{label:caps.cap_restart.label}}。安裝 ESPHome 以外的任何更新也需要它。每次更新都必須先經您核准，Phoenix 才會安裝。
- 重新載入自動化、腳本、場景、輔助項目或核心設定需要{{label:caps.cap_yaml_edit.label}}。護欄不檢查這些重新載入，也不檢查 Home Assistant 的重新啟動或停止。
- 操作傳回的資料需要{{label:caps.cap_service_response.label}}。沒有它，大多數操作仍會執行，但不傳回資料。只傳回資料的操作（例如 `weather.get_forecasts`）會被拒絕。
- 傳送訊息的通知操作需要{{label:caps.cap_notify.label}}。整合自帶的、透過通知實體傳送訊息的操作也需要。舊版通知操作只能透過 `send_notification` 執行。除手機的以外，每個舊版通知操作都需要您核准。
- 公告播放需要{{label:caps.cap_broadcast.label}}：`assist_satellite.announce`、`start_conversation`、`ask_question`、`music_assistant.play_announcement`、帶 `announce` 的 `media_player.play_media` 和 `tts.speak`。
- `tts.speak` 還需要對其指定的每個喇叭有{{label:perms.levelWrite}}權限。
- 公告播放以外的播放只需要{{label:perms.levelWrite}}權限。播放[家用網路之外的網址](guide:topic.approvalOnAllow#web-addresses)一律會等待您的核准。
- 操作資料中以 `media-source://camera/<entity_id>` 或 `media-source://image/<entity_id>` 指定的攝影機或影像，需要 {{label:caps.cap_camera_read.label}} 和對它的{{label:perms.levelRead}}權限，與任何影像讀取相同。
- 儲存攝影機圖片或短片的操作（例如 `camera.snapshot` 或 `blink.save_video`）需要 {{label:caps.cap_camera_read.label}}，與任何影像讀取相同。
- Phoenix 會拒絕把檔案儲存到 `www` 的操作，因為任何能存取 Home Assistant 的人都能開啟那裡的檔案。它也會拒絕取代現有檔案的操作。
- 讀取檔案的操作（例如 `telegram_bot.send_photo`）只能使用 Home Assistant 允許的資料夾中的檔案。Phoenix 對每個金鑰都拒絕 `androidtv.download`。
- 以 `media-source://` ID 指定的 Nest、UniFi Protect、Reolink、motionEye 或 Netatmo 錄影，需要 {{label:caps.cap_camera_read.label}} 和對該整合每部攝影機的{{label:perms.levelRead}}權限。如果金鑰無法讀取其中任何一部攝影機，Phoenix 會拒絕該整合的所有錄影。
- Google Photos、Immich、iCloud、Synology Photos、System Bridge、Xbox和上傳的影像需要 {{label:caps.cap_camera_read.label}}，直通模式下也是如此。此清單未列出的媒體來源（例如 Frigate）同樣需要。只在您願意分享所有項目時授予。
- 以下媒體來源不需要額外權限：金鑰自己用{{label:settings.aiTaskCard}}產生的影像、本機媒體、電台、文字轉語音、Jellyfin 和 DLNA 伺服器。
- 智慧體透過可以瀏覽的播放器上的 `media_player.browse_media` 瀏覽媒體，例如電台。它需要對該播放器有{{label:perms.levelWrite}}權限，並需要{{label:caps.cap_service_response.label}}。清單會略去媒體來源規則不允許該金鑰使用的項目。
- {{label:settings.aiTaskCard}}的附件只能是攝影機、影像實體，或同一金鑰自上次重新啟動以來用 `ai_task.generate_image` 產生的圖片。
- ESPHome 裝置操作需要對裝置能操作的一切擁有{{label:perms.levelWrite}}權限，例如它的開關、按鈕和門鎖。護欄必須在裝置的每個實體上允許它們。
- 當目標是腳本時，`homeassistant.turn_on`、`turn_off` 和 `toggle` 不接受資料。請使用 `script.turn_on` 傳遞腳本的輸入。
- 搜尋或列出 Music Assistant 音樂庫需要{{label:caps.cap_service_response.label}}，以及某個 Music Assistant 實體（例如喇叭）上的{{label:perms.levelRead}}權限。這些操作不會播放任何內容，所以護欄也不檢查它們。
- 護欄必須在裝置的每個實體上允許 `update.install`。在 ESPHome 裝置上，`update.install` 需要的是{{label:caps.cap_esphome_flash.label}}，而不是{{label:caps.cap_restart.label}}。
- 在腳本或自動化的輸入中指定的實體需要與目標相同的存取權限，護欄也會檢查它。只要金鑰或護欄拒絕其中任何一個，就不會執行。
- 任何形如實體 ID 或 32 字元登錄檔 ID 的輸入都算作指定了實體。
- 選擇裝置、分區、樓層或分類的輸入會被拒絕。`all` 也會被拒絕，除非腳本把該輸入宣告為一般資料。智慧體會改為逐一指定實體。

沒有唯一 ID 的實體（例如 YAML 燈或沒有 `id` 的自動化）不能作為目標。Home Assistant 不為它保留登錄檔條目，因此 Phoenix 會對所有金鑰拒絕該操作，並告訴智慧體原因。

需要多個能力的操作遵循最嚴格的設定。{{label:caps.modeDeny}}會拒絕它，{{label:caps.modeConfirm}}會讓它等待您的核准。

有些操作（例如 `shell_command`、`rest_command` 或 `python_script`）未宣告目標。無論智慧體指定什麼目標，即使是該操作所屬域的實體，這些操作對每個金鑰都會被拒絕，包括直通金鑰。

除重新啟動、重新載入、讀取 Music Assistant 音樂庫和 ESPHome 裝置操作外，未指定任何目標的呼叫也會被拒絕。

自訂操作由 Home Assistant 在其實體上執行，或其註冊的結構描述列出 `entity_id` 時，算作已宣告目標。

行事曆變更、`homeassistant.reload_config_entry` 和 `todo.remove_completed_items` 同樣會被拒絕，因為它們有自己的工具。

操作在 30 秒後仍在執行時，Phoenix 會把它回報為可能未完成。即使應用程式中斷連線或回覆停止，操作仍會繼續執行，但有兩個例外。如果 30 秒內沒有開始播放任何內容，Phoenix 會取消 `media_player.play_media`；分步進行的音量變更，Phoenix 也會取消其餘步驟。

如果 Home Assistant 表示操作失敗，Phoenix 會告訴智慧體在重試前先檢查結果。除自動化、腳本和場景外，Phoenix 還會轉告 Home Assistant 提供的失敗原因。

允許它的能力：[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)、[{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)、[{{label:caps.cap_service_response.label}}](guide:window.capabilities#service-response)、[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)、[{{label:caps.cap_search.label}}](guide:window.capabilities#search)（用於預覽）

本群組每個工具及其參數：[工具參考](guide:topic.tools-actions)

## 清單和行事曆 {#lists}

智慧體可以新增、變更和移除待辦事項，也可以清除已完成的事項，這只需要清單上的{{label:perms.levelWrite}}權限。移除事項是永久性的：Phoenix 不保留副本，因此[無法還原](guide:topic.configurationHistory#not-recorded)。結果會列出移除了哪些事項。如果事項文字仍帶有讀取時留下的 `<redacted>` 標記，Phoenix 會拒絕它。

如果您核准透過 Phoenix 待辦工具請求的移除，Phoenix 會先重新讀取清單。在請求等待期間發生變化的事項會保留，結果會說明是哪些。如果原始 `todo.remove_item` 操作指定的任一事項在等待期間發生變化，該操作會被拒絕。

建立、變更或刪除行事曆事件還需要{{label:caps.cap_calendar_write.label}}。護欄會檢查待辦和行事曆變更。每次行事曆變更都會留下回執，智慧體之後可以查看。

允許它的能力：[{{label:caps.cap_calendar_write.label}}](guide:window.capabilities#calendar-write)

本群組每個工具及其參數：[工具參考](guide:topic.tools-lists)

## 等待變化 {#waiting}

智慧體最多可以等待 30 秒，讓實體發生變化或達到某個狀態，以確認操作生效。等待結束時，Phoenix 會再次檢查金鑰是否仍然有效，以及能否讀取該實體。

允許它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)

本群組每個工具及其參數：[工具參考](guide:topic.tools-waiting)

## 測試觸發和判斷式 {#testing}

儲存自動化之前，智慧體可以檢查觸發是否會啟動（最多等待 30 秒），或判斷式目前是否成立。測試不會儲存任何內容，觸發在測試後即被移除。

觸發或判斷式涉及的每個實體都必須是金鑰可讀取的。這包括其模板中的實體，以及所指定裝置、分區、樓層或分類下的每個實體。裝置觸發則包括該裝置的每個實體。沒有任何內容的裝置、分區、樓層或分類會像不存在一樣被拒絕。

判斷式中的模板與{{label:caps.cap_template_render.label}}在同一個個別受限程序中執行，作用於金鑰可讀取狀態的副本。模板必須直接指定實體，例如 `states('sensor.x')`。

若要讓智慧體測試使用模板的觸發，請把 {{label:caps.cap_automation_write.label}} 設為 {{label:caps.modeAllow}}。測試期間 Home Assistant 會自己在每次變化時執行這些模板，不經審核。Phoenix 會先在那個個別程序中試執行它們。如果該能力不是 {{label:caps.modeAllow}}，智慧體可以改為把模板當作判斷式來測試。

智慧體可以測試狀態、數值狀態、時間、時間模式、太陽、區域、模板和裝置觸發。它也可以測試 Home Assistant 的啟動和關閉，以及 `light.turned_on` 這樣的實體觸發。Phoenix 會拒絕其他所有類型，包括事件、MQTT、Webhook 和對話觸發。

允許它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)。模板觸發還需要 [{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write) 設為 {{label:caps.modeAllow}}

本群組每個工具及其參數：[工具參考](guide:topic.tools-testing)

## {{label:personas.home_companion.label}} {#home-companion}

[{{label:personas.home_companion.label}}](guide:window.persona#home-companion)金鑰只提供一個工具。應用程式傳送一個一般請求，例如「關掉樓下的燈」。Phoenix 會用一個 AI 模型執行、檢查結果並回報。

- 它控制燈、風扇、開關、開關輔助項目、溫控裝置、捲簾、閥門、媒體播放器、掃地機器人、加濕器和計時器。
- 它讀取二元感測器、天氣、行事曆、太陽，以及溫度、濕度、光照、功率、電能和電池感測器，但無法變更它們。
- 門鎖、警報和攝影機不在它的範圍內。
- 每個金鑰一次處理一個請求。一個請求最多呼叫八次工具（查詢也計算在內），最多用時 2 分鐘。
- 直通模式和 {{label:accessKeys.announceAllLabel}} 一律停用。

在 {{label:agentchat.title}} 中，{{label:personas.home_companion.label}} 使用聊天的模型。其他所有場合使用{{label:settings.voiceCard}}的提供者和模型。

相關：[語音智慧體](guide:topic.homeAssistantFeatures#voice-agent)

本群組每個工具及其參數：[工具參考](guide:topic.tools-home-companion)

## 自動化和腳本 {#automations}

智慧體可以讀取、建立、編輯和刪除 Home Assistant 自帶編輯器管理的自動化和腳本。設為{{label:caps.modeConfirm}}時，核准會顯示新設定，或編輯前後的內容。每次變更都記錄在[{{label:shell.tabChanges}}](guide:topic.configurationHistory)中。

自動化以 Home Assistant 身分執行，而不是智慧體，因此[{{label:accessKeys.permissionsTree}}](guide:window.permissions)不會限制它做什麼。能編寫自動化或腳本的智慧體因而可以間接控制裝置。

智慧體儲存或啟動自動化時，[護欄](guide:window.guardrails#which-rule)會生效，但由自動化本身的觸發來執行時不會。若要審核每次變更，請把該能力設為{{label:caps.modeConfirm}}。

- Phoenix 只變更 Home Assistant 編輯器管理的自動化和腳本，在 YAML 中其他地方手動撰寫的會被拒絕。
- 在 [Phoenix MCP Pro](guide:topic.pro) 中，擁有{{label:caps.cap_yaml_write.label}}的金鑰還可以變更 `configuration.yaml` 所引入檔案中的自動化、腳本和場景。直接寫在 `configuration.yaml` 中的項目需要使用 YAML 工具，套件中的項目仍然唯讀。
- 智慧體可以讀取和搜尋套件（package）中的自動化、腳本和場景。讀取時會列出它所在的套件和檔案，方便您在那裡編輯。
- 新建的自動化或腳本不能使用套件中已有的 id。
- 列出它們需要{{label:caps.cap_registry_read.label}}，並且只顯示金鑰可以讀取其實體的那些。
- 藍圖需要{{label:caps.cap_blueprint_write.label}}，以及藍圖所屬類型（自動化或腳本）的能力。[智慧體儲存藍圖時，護欄不會生效](guide:window.guardrails#which-rule)。
- 智慧體檢查或儲存自動化或腳本時，如果某個模板觸發或模板判斷式其實不需要模板，Phoenix 會告訴它。Phoenix 會保留模板原樣。

允許它的能力：[{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write)、[{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

本群組每個工具及其參數：[工具參考](guide:topic.tools-automations)

## 場景 {#scenes}

智慧體可以讀取、建立、編輯和刪除 Home Assistant 場景編輯器中的場景。場景中的每個實體都需要權限樹中的{{label:perms.levelWrite}}權限，即使只是讀取場景。任何實體上的{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}護欄也會阻止該場景。其中某個實體上的{{label:rules.modeConfirm}}護欄，則不會讓變更等待核准。

編輯或刪除場景也遵循[場景自身的護欄](guide:window.guardrails#which-rule)。如果該護欄為{{label:rules.modeConfirm}}，變更會等待您的核准。如果為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，Phoenix 會拒絕變更。

場景中的群組也需要{{label:perms.levelWrite}}權限。如果金鑰被拒絕存取群組的某個成員，或 Phoenix 無法讀取成員，群組就不符合要求。

建立或編輯包含門鎖、警報、捲簾或閥門的場景（直接包含或透過群組包含）還需要{{label:caps.cap_physical_control.label}}。設為{{label:caps.modeDeny}}時，變更會被拒絕。設為{{label:caps.modeConfirm}}時，它會等待您的核准，並把它們列為 `physical_entities`。

允許它的能力：[{{label:caps.cap_scene_write.label}}](guide:window.capabilities#scene-write)、[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)

本群組每個工具及其參數：[工具參考](guide:topic.tools-scenes)

## 輔助項目 {#helpers}

智慧體可以建立、編輯和刪除輔助項目。包括開關、數字、文字、清單、日期、按鈕、計數器、計時器、排程、區域、NFC 標籤和人員。它們還可以管理透過整合設定的輔助項目，例如模板，並變更其設定。

智慧體可以查詢 Phoenix 能在您的 Home Assistant 上建立哪些輔助項目類型。該清單沿用 Home Assistant 中「建立輔助項目」對話方塊的清單，但不包括 Phoenix 無法設定的類型，例如 One-Time Password (OTP)。

- 護欄會檢查輔助項目變更。如果該輔助項目的護欄為{{label:rules.modeConfirm}}，即使{{label:caps.cap_helper_write.label}}為{{label:caps.modeAllow}}，變更也需要核准。
- 若要變更區域、NFC 標籤或人員，金鑰需要在權限樹中對它有{{label:perms.levelWrite}}權限。人員所關聯的每個裝置追蹤器也需要。若要建立，則需要整個域的{{label:perms.levelWrite}}權限。
- 若要透過整合建立輔助項目或變更其設定，金鑰需要對設定中指定的每個實體有{{label:perms.levelWrite}}權限。
- 其他類型的變更僅受能力和護欄限制。
- 刪除模板輔助項目還需要{{label:caps.cap_integration_write.label}}，以及對該輔助項目擁有的每個實體的{{label:perms.levelWrite}}權限。
- 在 YAML 中定義的輔助項目無法變更。

讀取或變更透過整合設定的輔助項目的設定，需要對它擁有的每個實體有{{label:perms.levelRead}}權限。否則該輔助項目看起來就像不存在。不擁有任何實體的輔助項目也一樣，除非金鑰是直通金鑰，而且沒有任何護欄設為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}。

提到對金鑰隱藏內容的設定顯示為 `<redacted>`，智慧體不能把它傳回。憑證也這樣顯示。提到隱藏實體或 Phoenix 無法檢查的模板本文會被整個隱藏，對直通金鑰也一樣。

允許它的能力：[{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write)、[{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)

本群組每個工具及其參數：[工具參考](guide:topic.tools-helpers)

## 儀表板 {#dashboards}

智慧體可以列出、建立、編輯和刪除儀表板，讀取和搜尋其佈局，變更卡片並列出已安裝的自訂卡片。所有這些都需要{{label:caps.cap_lovelace_write.label}}，包括讀取。

- 權限樹和護欄不限制儀表板變更。金鑰無法讀取的實體會顯示為 `<redacted>`，已不存在的實體也一樣。Phoenix 會拒絕仍包含此類標記的變更。
- 若要修復損壞的卡片，智慧體可以列出儀表板參照但已不存在的實體。
- 無法顯示的佈局會被拒絕，對 YAML 模式儀表板的變更也會被拒絕。
- 刪除儀表板前會先儲存其佈局，以便還原。
- 自訂卡片清單來自開啟過面板的瀏覽器，最多每 10 分鐘重新整理一次。

資源，即每個儀表板載入的 JavaScript 和 CSS，需要{{label:caps.cap_dashboard_resources.label}}。

允許它的能力：[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)、[{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

本群組每個工具及其參數：[工具參考](guide:topic.tools-dashboards)

## 還原變更 {#restore}

智慧體可以復原自己之前對模板輔助項目、藍圖、能源設定、儀表板或儀表板資源所做的變更。還原遵循涵蓋該項目的能力的核准設定。智慧體只能看到自己的記錄。

允許它的能力：以下任一項：[{{label:caps.cap_helper_write.label}}](guide:window.capabilities#helper-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)、[{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write)、[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)、[{{label:caps.cap_dashboard_resources.label}}](guide:window.capabilities#dashboard-resources)

相關：[還原可以放回什麼](guide:topic.configurationHistory#restore)

本群組每個工具及其參數：[工具參考](guide:topic.tools-restore)

## 護欄 {#guardrails}

[護欄](guide:workspace.guardrails)適用於每個智慧體，無論其金鑰允許什麼。`search_entities`、`describe_entity` 和 `find_available_actions` 結果中的 `rule` 欄位寫出實體的護欄：`confirm` 或 `read_only`。設為{{label:rules.modeAllow}}的實體沒有 `rule`，被護欄隱藏的實體永遠不會出現。

相關：[適用哪條護欄](guide:window.guardrails#which-rule)

## 設定、模板和日誌 {#configuration}

- {{label:caps.cap_config_read.label}}涵蓋 Home Assistant 的基本設定、能源設定、太陽能預測和藍圖。
- {{label:caps.cap_energy_write.label}}會變更能源設定的一部分。它不能為某一類型新增第二個來源，也會拒絕變更已有多個來源的類型。
- {{label:caps.cap_template_render.label}}會在個別受限程序中算繪模板。它作用於金鑰可讀取狀態的副本，最長 10 秒。
- {{label:caps.cap_log_read.label}}涵蓋警告和錯誤、日誌簿和通知。故障日誌和擷取的偵錯記錄還需要{{label:caps.cap_diagnostics.label}}。
- {{label:caps.cap_log_control.label}}會變更整合的日誌量，例如啟用偵錯日誌。變更可以在 5 到 120 分鐘後結束、持續到下次或再下一次重新啟動，或一直保留到清除。

預設情況下，只有調高某個整合日誌等級的金鑰才能讀取該整合的偵錯記錄，而且只能讀取變更之後寫下的記錄。等級調回、Home Assistant 重新啟動或您撤銷該金鑰時，擷取即停止。

在 Phoenix 之外變更該整合的日誌等級（即使改為相同等級）時，擷取也會停止。除非在 Phoenix MCP Pro 中啟用了[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，否則您自己啟用的偵錯日誌，智慧體讀取不到。讀取這些記錄還需要把{{label:caps.cap_debug_read.label}}設為{{label:caps.modeAllow}}。

在日誌和日誌簿文字中，例如觸發自動化的原因，金鑰無法讀取的實體 ID 顯示為 `<redacted-entity>`。

需要 Home Assistant 本身的模板函式，例如分區或裝置查詢，不會傳回任何內容。

在 Home Assistant 檢查新建或變更的自動化、腳本或模板輔助項目之前，Phoenix 會在個別程序中試執行其中的模板。對智慧體驗證的設定也同樣如此。為保護 Home Assistant，執行太久或使該程序停止的模板會被拒絕。

只有變更新增的模板才會試執行，已儲存的模板不會再次試執行。如果該程序一直忙於其他請求，智慧體會被要求重試，而且不會做任何變更。

允許它的能力：[{{label:caps.cap_config_read.label}}](guide:window.capabilities#config-read)、[{{label:caps.cap_energy_write.label}}](guide:window.capabilities#energy-write)、[{{label:caps.cap_template_render.label}}](guide:window.capabilities#template-render)、[{{label:caps.cap_log_read.label}}](guide:window.capabilities#log-read)、[{{label:caps.cap_log_control.label}}](guide:window.capabilities#log-control)

本群組每個工具及其參數：[工具參考](guide:topic.tools-configuration)

## 探索和診斷 {#diagnostics}

這些工具只讀取。

- {{label:caps.cap_search.label}}會搜尋和描述實體、分區及其關聯方式，比較實體在兩個時間點的狀態或兩個實體，並找出可用的操作。它也會在金鑰可讀取的範圍內找出指向已不存在實體的參照。
- {{label:caps.cap_registry_read.label}}會列出分區、樓層、區域、裝置、分類、自動化、腳本、場景和輔助項目。
- {{label:caps.cap_traces.label}}會讀取自動化的執行方式。用到金鑰無法讀取的實體的步驟（包括經由變數）不顯示任何值。設定以及 webhook 啟動的執行所記錄的內容還需要 {{label:caps.cap_automation_write.label}} 或 {{label:caps.cap_script_write.label}}。
- {{label:caps.cap_diagnostics.label}}會檢查 Home Assistant 的設定並讀取系統健康狀況、修復項、已安裝的應用程式、無線網路和 ESPHome 總覽。

如果{{label:caps.cap_yaml_edit.label}}為{{label:caps.modeAllow}}或{{label:caps.modeConfirm}}，設定檢查還會指出檔案和行號。

允許它的能力：[{{label:caps.cap_search.label}}](guide:window.capabilities#search)、[{{label:caps.cap_registry_read.label}}](guide:window.capabilities#registry-read)、[{{label:caps.cap_traces.label}}](guide:window.capabilities#traces)、[{{label:caps.cap_diagnostics.label}}](guide:window.capabilities#diagnostics)

本群組每個工具及其參數：[工具參考](guide:topic.tools-diagnostics)

## 檔案和 YAML {#files}

{{label:caps.cap_filesystem.label}}讓智慧體讀取 www、themes 和 custom_templates 資料夾中的文字檔案，每個最大 1 MiB。資料夾清單分頁傳回，預設每頁 500 項，最多 1,000 項。

寫入檔案需要 Phoenix MCP Pro。{{label:caps.cap_file_write.label}} 讓智慧體用 `write_file` 建立檔案，或取代它已讀取的檔案。寫入取代檔案時，{{label:shell.tabChanges}}會保留舊內容，上限為 100,000 位元組。

Phoenix 拒絕寫入看起來像密碼或金鑰的文字。不要在 www 中放置私密內容，因為任何能存取 Home Assistant 的人都可以開啟那裡的檔案。

`write_file` 拒絕在 YAML 檔案或 `configuration.yaml` 載入的任何其他檔案中加入 `!secret` 之類的標籤。參照機密的主題會把它的值傳送給每個登入的人。

{{label:caps.cap_yaml_edit.label}}讓智慧體讀取您的 YAML 檔案，名稱中含有 secret 的檔案、esphome 資料夾和隱藏檔案除外。檔名可以使用任何語言，但含有控制字元或改變文字方向的隱藏標記的檔名會被拒絕。

名稱暗示機密的值，以及提到機密的註解，會顯示為 `<redacted>`。Phoenix 也會遮蔽警報面板和門鎖的代碼，以及密碼模式文字欄位的初始值。在命令中，它會遮蔽密碼，例如 curl 的 `-u` 之後或 `Authorization` 標頭中的密碼。使用普通名稱的密碼仍然可見。

權限樹不適用於 YAML 檔案，因此智慧體能看到檔案中提到的每個實體，即使是金鑰無法讀取的實體。

有 YAML 錯誤的檔案不會顯示，智慧體只會得到需要修復的行號。

寫入 YAML 設定需要 Phoenix MCP Pro、{{label:caps.cap_yaml_write.label}}和{{label:caps.cap_yaml_edit.label}}。`set_yaml_config` 取代整個檔案。`patch_yaml_config` 變更一個鍵或清單項目，檔案的其餘部分（包括註解）維持原樣。

若要變更現有檔案，這兩個工具都需要讀取該檔案時得到的 `content_hash`。{{label:shell.tabChanges}}會保留先前的版本，上限為 100,000 位元組。

Phoenix 拒絕變更[受保護的設定](guide:window.capabilities#yaml-write)，例如登入、套件和 YAML 儀表板。它也會拒絕仍包含被遮蔽值的整個檔案寫入，因此寫入絕不會用 `<redacted>` 取代真實密碼。

對自動化、腳本或場景的變更會接受與自動化、腳本和場景工具相同的能力、範圍和核准檢查。[某些 YAML 變更](guide:topic.approvalOnAllow#yaml)一律會等待您的核准，例如新的 `shell_command` 條目或住家位置。

允許它的能力：[{{label:caps.cap_filesystem.label}}](guide:window.capabilities#filesystem)、[{{label:caps.cap_yaml_edit.label}}](guide:window.capabilities#yaml-edit)

本群組每個工具及其參數：[工具參考](guide:topic.tools-files)

## ESPHome {#esphome}

智慧體可以讀取和搜尋 ESPHome 裝置設定。Phoenix 會遮蔽密碼、金鑰、警報面板和門鎖的代碼、每個請求標頭的值、網址中的憑證，以及提到它們的註解。使用 ESPHome Device Builder 應用程式時，智慧體還可以驗證、編譯、讀取裝置日誌、分析記憶體並檢查連線。

secrets.yaml 中八個或更多字元的值，無論出現在哪裡，Phoenix 都會遮蔽，即使在網址或註解中。較短的值只有作為密碼或金鑰的值時才會被遮蔽。

金鑰無法讀取的實體 ID 顯示為 `<redacted-entity>`，在檔案中以及 Device Builder 的輸出和日誌中都是如此。任何智慧體都不能讀取或安裝名稱含 secret 的檔案。

密碼或金鑰直接或經由其他替換變數使用的替換變數也會被遮蔽，無論用在檔案本身還是它引入的本機套件中。如果 Phoenix 無法讀取某個套件（例如遠端套件），在它讀取到的內容中沒有任何地方參照的替換變數都會被遮蔽。

Phoenix 依檔名、檔案宣告的裝置名稱，以及任何 `use_address` 或靜態 IP 確定檔案所屬的裝置。僅限部分裝置的金鑰只能讀取這些裝置的檔案。宣告了自己的名稱、沒有 `use_address` 且不符合任何裝置的檔案只受能力限制。

檔案可以從套件取得設定，例如用 Device Builder 模板建立的檔案。Phoenix 會對照 Device Builder 驗證後的完整設定檢查這樣的檔案。Phoenix 根據該設定最終的名稱和位址判斷裝置。

如果 Phoenix 仍無法判斷檔案所屬的裝置（例如共用套件或已刪除的檔案），金鑰必須能存取每個 ESPHome 裝置。

變更裝置檔案需要 Phoenix MCP Pro、{{label:caps.cap_esphome_write.label}}和{{label:caps.cap_esphome_yaml.label}}。這些變更透過 Device Builder 進行。`set_esphome_yaml` 取代裝置檔案，並放回 `get_esphome_yaml` 顯示為 `<redacted>` 的值。`delete_esphome_yaml` 封存檔案。要復原封存，請在 Device Builder 中取消封存該檔案。

`rename_esphome_device` 重新命名裝置並安裝使用新名稱的韌體，因此它還需要{{label:caps.cap_esphome_flash.label}}，以及對裝置能操作的一切的{{label:perms.levelWrite}}權限。如果新舊名稱得到相同的檔案名稱，則只會變更檔案。在您從該檔案安裝韌體之前，裝置會保留舊名稱。

{{label:caps.cap_esphome_write.label}} 也涵蓋 Device Builder 本身編輯器能做的事。`add_esphome_component` 新增元件，`set_esphome_automation` 和 `delete_esphome_automation` 變更自動化。`restore_esphome_version` 從 Device Builder 的歷史中放回較早的版本。這些工具都不會安裝韌體：在您安裝新的組建之前，裝置會繼續執行目前的韌體。

如果變更會新增來自檔案之外的程式碼，或新增裝置在 Home Assistant 中執行的操作，它[一律會等待您的核准](guide:topic.approvalOnAllow#esphome)。

`create_esphome_device` 建立新的裝置檔案。如果已有採用的裝置使用這個名稱，金鑰需要對該裝置有{{label:perms.levelWrite}}權限。

`set_esphome_secret` 在 ESPHome 的 `secrets.yaml` 中新增一個值，或取代一個值。智慧體只提供名稱，值由您在核准時輸入。因此即使該能力設為{{label:caps.modeAllow}}，請求也一律會等待您處理。

編譯、清理、記憶體分析和停止工作都需要裝置上的{{label:perms.levelWrite}}權限。安裝韌體需要{{label:caps.cap_esphome_flash.label}}、{{label:caps.cap_esphome_yaml.label}}以及對裝置能操作的一切的{{label:perms.levelWrite}}權限。護欄也會檢查韌體安裝。

允許它的能力：[{{label:caps.cap_esphome_yaml.label}}](guide:window.capabilities#esphome-yaml)、[{{label:caps.cap_esphome_flash.label}}](guide:window.capabilities#esphome-flash)

本群組每個工具及其參數：[工具參考](guide:topic.tools-esphome)

## 整合、裝置和系統 {#system}

- {{label:caps.cap_integration_write.label}}會重新命名整合及其子項目（例如 AI 整合的對話助理）。它還會啟用和停用整合、重新載入或移除整合，並移除裝置。
- {{label:caps.cap_integration_reconfigure.label}}會變更整合的設定並執行修復項的修復，也會新增子項目（例如 AI 整合的對話助理）並變更其設定。
- 子項目設定和修復一律會等待您的核准。對話助理的設定決定它獲得哪些工具。修復執行的是整合自身的程式碼。
- 有些修復和子項目包含由 Home Assistant 自行執行的步驟，例如遷移。Phoenix 最多等待該步驟 2 分鐘。屆時仍在執行的步驟會繼續執行，Phoenix 會回報變更尚未完成。
- Phoenix 無法執行需要開啟登入頁面的步驟，請在 Home Assistant 中完成該步驟。
- 在請求進行變更之前，智慧體可以開啟重新設定、子項目或修復的第一個表單，無需您的核准。Phoenix 不會提交該表單。
- 在該表單中，智慧體能看到欄位、欄位標籤、清單選項的名稱和按鈕文字，但看不到已儲存的設定。
- 如果 Home Assistant 中止了重新設定、子項目或修復，智慧體會收到 Home Assistant 的訊息，例如「Device is already configured」。建立輔助項目或變更其設定時也一樣。
- 在 Phoenix MCP Pro 中，`set_core_config` 可以變更住家位置及其名稱、時區、國家、貨幣、語言或單位系統。它需要{{label:caps.cap_core_config.label}}，每次變更都會等待您的核准。
- {{label:workspace.review}}會向您顯示舊值和新值，但此工具永遠不會把已儲存的位置告訴智慧體。
- 在 Phoenix MCP Pro 中，`reinstall_integration` 從 Marketplace 重新下載整合已安裝的版本。當整合因檔案遺失或無法讀取而無法啟動時使用它。
- 重新安裝只適用於由 Marketplace 安裝的整合。它需要{{label:caps.cap_restart.label}}，並且一律會等待您的核准。Home Assistant 會在下次重新啟動時載入重新安裝的檔案。
- {{label:caps.cap_registry_write.label}}會重新命名實體和裝置，並變更實體 ID、分區、樓層、分類、類別，以及感測器顯示的單位和小數位數。`recorder.purge_entities` 也需要它，因為該操作會刪除歷史記錄。
- {{label:caps.cap_statistics_write.label}}會調整統計資料的總和，去除計量表更換或重設後留下的尖峰。如果 Home Assistant 回報某個統計資料有問題，它也會刪除該統計資料，或為它改用實體的新單位。
- 有了{{label:caps.cap_registry_write.label}}，一個請求最多可隱藏、顯示、啟用、停用 500 個實體或變更其分類和類別。需要核准時一次核准即涵蓋全部。Phoenix 逐一檢查實體，無法變更其中之一不影響其餘。
- {{label:caps.cap_radio_write.label}}會變更 Zigbee 網路，啟用 Zigbee2MQTT 的離線回報，以及變更哪個 Thread 網路是首選網路。變更群組、綁定和裝置屬性還需要{{label:caps.cap_physical_control.label}}。護欄會檢查對 Zigbee 裝置的變更。
- 掃描 Zigbee、Matter 或 Z-Wave 網路以更新網路圖，需要同時具備{{label:caps.cap_radio_write.label}}和{{label:caps.cap_diagnostics.label}}。
- {{label:caps.cap_radio_write.label}}還會重新探訪 Matter 或 Z-Wave 裝置，重建 Z-Wave 裝置的路由，以及移除失效的 Z-Wave 裝置。護欄也會檢查這些變更。
- 變更無線電裝置的選項、綁定或群組，重新探訪或移除該裝置，都需要對裝置能操作的一切擁有{{label:perms.levelWrite}}權限。這包括它的設定實體，以及在 Home Assistant 中被停用的任何實體。
- 沒有實體的 Zigbee 裝置遵循該裝置、其主裝置、其分區或其整合的護欄。除{{label:rules.modeAllow}}之外的任何護欄都會拒絕該變更，因為沒有實體，變更就無法等待您的核准。
- {{label:caps.cap_backup.label}}會建立和列出備份，但無法還原備份。
- {{label:caps.cap_restart.label}}會重新啟動或停止 Home Assistant，並安裝 ESPHome 以外的更新。每次更新都會等待您的核准。Phoenix 會告知智慧體不要自行重試重新啟動。
- {{label:caps.cap_notify.label}}會傳送通知，無論是透過自己的工具還是執行通知操作。

Phoenix 最多等待 45 秒讓備份完成。如果耗時更長，備份會繼續執行。

備份會存到 Home Assistant 備份設定中的位置，或智慧體選擇的其他位置，但絕不會傳到 Home Assistant Cloud。

沒有備份加密金鑰時，備份不會加密，其中包含的 secrets.yaml 副本也不會加密。如果某個位置設定為以不加密方式儲存備份，即使有金鑰，備份存到那裡時也不會加密。

允許它的能力：[{{label:caps.cap_integration_write.label}}](guide:window.capabilities#integration-write)、[{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure)、[{{label:caps.cap_registry_write.label}}](guide:window.capabilities#registry-write)、[{{label:caps.cap_statistics_write.label}}](guide:window.capabilities#statistics-write)、[{{label:caps.cap_radio_write.label}}](guide:window.capabilities#radio-write)、[{{label:caps.cap_backup.label}}](guide:window.capabilities#backup)、[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)、[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)

本群組每個工具及其參數：[工具參考](guide:topic.tools-system)

## 金鑰自身的狀態 {#introspection}

每個金鑰都可以檢查自己的核准請求，並等待其中最多 50 個，最長 30 秒。它還可以讀取自己的能力摘要和稽核條目。這些不需要能力。來自其他金鑰的請求看起來就像不存在。

本群組每個工具及其參數：[工具參考](guide:topic.tools-introspection)

## 在{{label:settings.voiceCard}}、助理和 {{label:settings.aiTaskCard}}中 {#household}

家庭中的任何人都可以對助理或{{label:settings.voiceCard}}說話。對於不是 Home Assistant 管理員的人，金鑰最多保留五項能力。它們是{{label:caps.cap_search.label}}、{{label:caps.cap_registry_read.label}}、{{label:caps.cap_physical_control.label}}、{{label:caps.cap_broadcast.label}}和{{label:caps.cap_service_response.label}}。其餘都算作{{label:caps.modeDeny}}。

核准和稽核工具也會被隱藏，Home Assistant 僅限管理員的操作會被拒絕。Home Assistant 無法辨識的說話者也會被同樣對待。{{label:settings.aiTaskCard}}也以同樣方式執行，除非 Home Assistant 指明發起任務的人是管理員。

相關：[語音智慧體、資料生成或助理工具提供者](guide:topic.homeAssistantFeatures)、[助理和{{label:settings.voiceCard}}](guide:topic.permissionResolution#household)
