---
{ "id": "window.persona", "title": "{{label:accessKeys.cardPersona}}", "parent": "workspace.accessKeys", "order": 2, "keywords": ["角色", "預置能力", "模板"], "sectionKeywords": { "pro": ["Pro", "升級"], "home-companion": ["家庭", "家人"], "esphome": ["韌體"], "maintenance": ["備份"] } }
---
角色會一次設定金鑰的所有能力，以配合某類智慧體。選擇一個角色，您的選擇會立即生效。如有需要，在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中調整個別能力。

角色決定智慧體可以使用哪些工具，而不是它可以存取哪些裝置。後者由[{{label:accessKeys.permissionsTree}}](guide:window.permissions)決定。唯一的例外是 {{label:personas.home_companion.label}}。

大多數裝置控制與角色無關。除 {{label:personas.home_companion.label}} 外，使用任何角色時，智慧體都可以控制您在權限樹中設為 {{label:perms.letterGreen}} 的內容。

門鎖、警報控制面板、捲簾和閥門還需要[{{label:caps.cap_physical_control.label}}](guide:window.capabilities#physical-control)。原始 Z-Wave 和 ISY 命令，以及對 Zigbee 群組、綁定和裝置屬性的變更也需要。

## {{label:personas.read_only.label}} {#read-only}

尋找實體和分區，算繪模板，並讀取設定、系統日誌、登錄檔、自動化追蹤和診斷。它還會取得操作傳回的資料。它不變更任何設定，但仍可控制您在權限樹中設為 {{label:perms.letterGreen}} 的內容，需要{{label:caps.cap_physical_control.label}}的內容除外。

## {{label:personas.voice_assistant.label}} {#voice-assistant}

尋找實體和分區，算繪模板，並讀取設定和登錄檔。它還會取得操作傳回的資料，並可以播報訊息。通知以及任何需要{{label:caps.cap_physical_control.label}}的操作都要等待您核准。

## {{label:personas.dashboard_designer.label}} {#dashboard-designer}

尋找實體和分區，算繪模板，並管理儀表板。它還會讀取設定、登錄檔，以及主題和卡片檔案。對能源儀表板和儀表板資源的變更需要您的核准。

## {{label:personas.maintenance.label}} {#maintenance}

尋找實體和分區，算繪模板，並讀取設定、系統日誌、登錄檔、自動化追蹤和診斷。它還會取得操作傳回的資料並建立備份。重新啟動、實體登錄檔變更、統計資料修復和無線電裝置管理需要您的核准。

## {{label:personas.automation_builder.label}} {#automation-builder}

讀取{{label:personas.read_only.label}}能讀取的內容，並管理自動化、腳本、藍圖、場景、輔助項目和行事曆事件。它還可以播報訊息，但通知、重新啟動以及任何需要{{label:caps.cap_physical_control.label}}的操作都要等待您核准。

## {{label:personas.power_user.label}} {#power-user}

包含{{label:personas.automation_builder.label}}的所有內容。經您核准後，它還可以變更整合、儀表板、實體登錄檔、能源儀表板和儀表板資源。重新啟動、統計資料修復、無線電裝置管理和備份也需要核准。

## {{label:personas.home_admin.label}} {#home-admin}

包含{{label:personas.power_user.label}}的所有內容。它也會讀取主題和卡片檔案、ESPHome 裝置 YAML 以及您的 YAML 設定，但重新載入 YAML 設定需要您的核准。它不能查看攝影機影像、變更整合日誌等級或安裝 ESPHome 韌體。

## {{label:personas.new_user.label}} {#new-user}

尋找實體和分區，算繪模板，並讀取設定和登錄檔。它還會取得操作傳回的資料，任何需要{{label:caps.cap_physical_control.label}}的操作都要等待您核准。設定精靈從這個角色開始。

## {{label:personas.esphome.label}} {#esphome}

尋找實體和分區，並讀取設定、系統日誌、登錄檔、診斷和 ESPHome 裝置 YAML。它還會取得操作傳回的資料。其他現成的角色都不能安裝韌體，而且每次安裝都需要您的核准。

## {{label:personas.home_companion.label}} {#home-companion}

用於供家人使用的助理。智慧體只取得一個工具，把請求轉交給 Phoenix 呼叫的模型。無論權限樹授予什麼，該角色都只能存取家用裝置。任何需要{{label:caps.cap_physical_control.label}}的操作都要等待您核准。

它可以控制燈、風扇、開關、開關輔助項目、溫控裝置、捲簾和閥門。它也可以控制媒體播放器、掃地機器人、加濕器和計時器。

它可以讀取二元感測器、天氣、行事曆和太陽，以及溫度、濕度、照度、功率、能源和電池感測器。即使設為 {{label:perms.letterGreen}}，它也不能變更這些。其他內容它都無法存取，因此權限樹在那裡顯示{{label:perms.stateNoAccess}}。

在 {{label:agentchat.title}} 中，此角色使用那裡選擇的帳戶。在其他所有場合，它使用{{label:settings.voiceCard}}的帳戶和模型。它不能使用{{label:accessKeys.passThroughMode}}或{{label:accessKeys.announceAllLabel}}，因此選擇它時，Phoenix 會停用兩者並告知您。如果您變更某項能力，角色仍是 {{label:personas.home_companion.label}}。

## Phoenix MCP Pro 中的角色 {{pro}} {#pro}

在 [Phoenix MCP Pro](guide:topic.pro) 中，有五個角色還包含 Pro 能力。這些能力都設為{{label:caps.modeConfirm}}，因此變更會等待您的核准：

- {{label:personas.home_admin.label}}：{{label:caps.cap_yaml_write.label}}、{{label:caps.cap_file_write.label}}、{{label:caps.cap_esphome_write.label}}和{{label:caps.cap_core_config.label}}
- {{label:personas.automation_builder.label}}和{{label:personas.power_user.label}}：{{label:caps.cap_yaml_write.label}}
- {{label:personas.dashboard_designer.label}}：{{label:caps.cap_file_write.label}}
- {{label:personas.esphome.label}}：{{label:caps.cap_esphome_write.label}}

在 Pro 中為金鑰選擇這些角色之一時，金鑰會獲得該角色的 Pro 能力。沒有角色包含{{label:caps.cap_debug_read.label}}。

## {{label:personas.custom.label}} {#custom}

能力的任意組合。除 {{label:personas.home_companion.label}} 外，變更任何角色的單一能力後，角色會變為{{label:personas.custom.label}}，或變為設定現在符合的角色。

如果切換離開時角色是{{label:personas.custom.label}}，且您尚未重新載入頁面，再次選擇{{label:personas.custom.label}}，金鑰就會恢復先前的自訂設定。
