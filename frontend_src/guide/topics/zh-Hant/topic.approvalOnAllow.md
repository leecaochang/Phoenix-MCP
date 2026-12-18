---
{ "id": "topic.approvalOnAllow", "title": "哪些變更一律需要核准", "parent": "window.capabilities", "order": 1, "keywords": ["核准", "審核", "允許", "一律確認", "等待"], "sectionKeywords": { "automations": ["藍圖", "模板化操作", "主機", "攝影機快照", "腳本"], "dashboards": ["自訂卡片", "模板", "Lovelace", "圖片", "data 連結"], "updates": ["版本資訊", "更新", "安裝"], "notify": ["舊版通知", "通知"], "integrations": ["子項目", "修復"], "yaml": ["shell_command", "command_line", "rest_command", "panel_custom", "住家位置", "核心設定", "Pro"], "esphome": ["external_components", "裝置檔案", "程式庫", "遠端套件", "includes", "Pro"], "web-addresses": ["URL", "網址", "串流", "play_media", "媒體 ID", "連結", "電台"] } }
---
能力設為{{label:caps.modeAllow}}時，智慧體使用它的工具時不會先詢問您。本頁列出的變更即使設為{{label:caps.modeAllow}}，仍會在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待您決定。

相關：[{{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}}](guide:window.capabilities#modes)、[核准如何運作](guide:topic.approvalLifecycle)

## 自動化、腳本和藍圖 {#automations}

即使設為{{label:caps.modeAllow}}，對自動化、腳本或藍圖的變更只要新增以下任一項，就需要您的核准：

- 模板化的操作名稱
- 重新啟動、停止或更新
- 變更住家位置或預設日誌等級
- 在 Home Assistant 主機上儲存檔案的操作，例如攝影機快照、Blink 短片，或者 Downloader 或 Telegram 下載
- 變更 Local File 攝影機所顯示的檔案
- shell 命令、Python 腳本、Pyscript、REST 命令或 Supervisor 操作

對自動化或腳本的變更，如果新增以下任一項，也需要您的核准：

- 藍圖
- 目標為模板或 `all` 的操作
- Phoenix 讀不到的步驟，例如位於被引入檔案中的步驟

智慧體儲存藍圖時，Phoenix 不會檢查這三項，也不會套用[護欄](guide:window.guardrails#which-rule)。等到智慧體儲存以該藍圖建立的自動化或腳本時，Phoenix 才會兩者都做。

相關：[{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write)、[{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

## 家用網路之外的網址 {#web-addresses}

任何帶有家用網路之外網址的操作都會等待您的核准，即使設為{{label:caps.modeAllow}}或啟用直通模式也一樣。無論是喇叭、語音助理、整合還是瀏覽器取得該網址，網址中寫入的任何內容都會隨之送出。例如，以下操作需要核准：

- 在喇叭上播放來自網站的串流
- 傳送帶有網站連結或圖片的訊息或行事曆事件
- 要求依網址而不是依名稱播放媒體

網址指向以下任一項時，就算在家中：

- 家用網路上的 IP 位址
- 不含點的主機名稱，或以 `.local`、`.home.arpa` 或 `.internal` 結尾的主機名稱
- Home Assistant 自己的內部或外部網址

播放 Music Assistant 項目或來自媒體來源（例如 Home Assistant 的 Radio Browser）的內容不需要核准，因為這些 ID 不是網址。

智慧體儲存的自動化、腳本、場景或藍圖如果新增了這樣的網址，也同樣如此。放在接受網址位置的模板（例如串流的媒體 ID）也需要核准。變更前就已存在的網址不計入。核准請求會列出家用網路之外的每個網站。

## 儀表板 {#dashboards}

卡片會以開啟儀表板的人的權限執行。因此，即使設為{{label:caps.modeAllow}}，變更只要做了以下任一項，就會等待您的核准：

- 新增模板
- 新增或變更自訂卡片
- 新增來自其他網站的圖片或連結
- 新增指令碼連結或 data 連結，但只存放一張內嵌 PNG、JPEG、GIF 或 WebP 圖片的卡片設定除外

如果智慧體還原先前的佈局並帶回此類卡片，還原也會等待您的核准。把僅限管理員的儀表板設為所有人可見也是如此。

儀表板上已有且未變更的自訂卡片不算在內。不含以上內容的內建卡片遵循您設定的模式。

相關：[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)

## 更新 {#updates}

即使[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)設為{{label:caps.modeAllow}}，每次更新也都需要您的核准。

核准請求會像 Home Assistant 的安裝對話方塊一樣，顯示該更新的版本資訊或其連結。在 Home Assistant 2026.12 或更新版本中，它還會顯示整合要求在安裝前完成的步驟，例如喚醒處於休眠的電池裝置。

版本資訊連結旁會註明它開啟的網站。只有一般網頁位址，Phoenix 才會顯示為連結。

## 舊版通知操作 {#notify}

即使[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)設為{{label:caps.modeAllow}}，手機以外的舊版通知操作也一律需要您的核准。這類操作沒有實體，可能會把訊息傳給某個命令或網址。

## 整合設定 {#integrations}

使用[{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure)時，子項目設定和修復一律需要您的核准，即使設為{{label:caps.modeAllow}}也一樣。

## YAML 檔案 {{pro}} {#yaml}

使用[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)時，變更只要新增[自動化兩份清單](guide:#automations)中的任一項或[家用網路之外的網址](guide:#web-addresses)，就需要您的核准，即使設為{{label:caps.modeAllow}}也一樣。新增或編輯以下任一項的變更也是如此：

- `shell_command`、`command_line`、`rest_command`、`python_script`、`pyscript`、`hassio` 或 `panel_custom` 條目，這些條目會執行程式碼或傳送請求
- 住家的名稱、位置、時區、國家、貨幣、語言或單位，或者它的內部或外部網址
- 會把您的家分享給其他系統的整合，例如 `homekit`、`google_assistant`、`prometheus`、`mqtt_statestream` 或 `emulated_hue`
- 記錄器的資料庫位址 `db_url`
- 依域或模式選擇實體的篩選條件，但記錄器、歷史和日誌簿的除外
- Phoenix 無法讀出其中實體的模板
- 資料庫查詢
- 透過 `!secret` 指定的實體

## ESPHome 裝置檔案 {{pro}} {#esphome}

使用[{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)時，變更只要在裝置檔案中新增以下任一項，就需要您的核准，即使設為{{label:caps.modeAllow}}也一樣：

- 來自檔案之外的程式碼，例如外部元件、遠端套件、程式庫、引入的原始碼檔案，或 `dashboard_import` 位址
- 組建框架的來源、版本或元件，或 PlatformIO 選項
- 用於裝置網頁的指令碼
- 裝置在 Home Assistant 中執行的操作
- Phoenix 無法從檔案中判斷名稱或實體的選項

在 ESPHome 的 `secrets.yaml` 中儲存值也一律需要您的核准，因為該值由您在核准時輸入。
