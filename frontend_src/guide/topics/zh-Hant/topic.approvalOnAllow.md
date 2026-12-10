---
{ "id": "topic.approvalOnAllow", "title": "哪些變更一律需要核准", "parent": "window.capabilities", "order": 1, "keywords": ["核准", "審核", "允許", "一律確認", "等待"], "sectionKeywords": { "automations": ["藍圖", "範本化動作", "主機", "攝影機快照", "腳本"], "dashboards": ["自訂卡片", "範本", "Lovelace", "圖片", "data 連結"], "updates": ["版本資訊", "更新", "安裝"], "notify": ["舊版通知", "通知"], "integrations": ["子項目", "修復"], "yaml": ["shell_command", "command_line", "rest_command", "Pro"] } }
---
能力設為{{label:caps.modeAllow}}時，智慧體使用它的工具無需詢問。本頁列出的變更即使設為{{label:caps.modeAllow}}，仍會在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待你決定。

相關：[{{label:caps.modeDeny}}、{{label:caps.modeAllow}}和{{label:caps.modeConfirm}}](guide:window.capabilities#modes)、[核准如何運作](guide:topic.approvalLifecycle)

## 自動化、腳本和藍圖 {#automations}

即使設為{{label:caps.modeAllow}}，對自動化、腳本或藍圖的變更只要新增以下任一項，就需要你的核准：

- 藍圖
- 範本化的動作名稱
- 目標為範本或 `all` 的動作
- Phoenix 讀不到的步驟，例如位於被包含檔案中的步驟
- 重新啟動、停止或更新
- 變更住家位置或預設日誌層級
- 把攝影機快照、攝影機錄影或影像快照儲存為檔案
- shell 命令、Python 腳本、Pyscript、REST 命令或 Supervisor 操作

相關：[{{label:caps.cap_automation_write.label}}](guide:window.capabilities#automation-write)、[{{label:caps.cap_script_write.label}}](guide:window.capabilities#script-write)、[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)

## 儀表板 {#dashboards}

卡片會以開啟儀表板的人的權限執行。因此，即使設為{{label:caps.modeAllow}}，變更只要做了以下任一項，就會等待你的核准：

- 新增範本
- 新增或變更自訂卡片
- 新增來自其他網站的圖片或連結
- 新增指令碼連結或 data 連結，但只存放一張內嵌 PNG、JPEG、GIF 或 WebP 圖片的卡片設定除外

如果智慧體還原先前的佈局並帶回此類卡片，還原也會等待你的核准。把僅限管理員的儀表板設為所有人可見也是如此。

儀表板上已有且未變更的自訂卡片不算在內。不含以上內容的內建卡片遵循你設定的模式。

相關：[{{label:caps.cap_lovelace_write.label}}](guide:window.capabilities#lovelace-write)

## 更新 {#updates}

即使[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)設為{{label:caps.modeAllow}}，每次更新也都需要你的核准。

核准請求會像 Home Assistant 的安裝對話框一樣，顯示該更新的版本資訊或其連結。在 Home Assistant 2026.12 或更新版本中，它還會顯示整合要求在安裝前完成的步驟，例如喚醒處於休眠的電池裝置。

版本資訊連結旁會註明它開啟的網站。只有一般網頁位址，Phoenix 才會顯示為連結。

## 舊版通知操作 {#notify}

即使[{{label:caps.cap_notify.label}}](guide:window.capabilities#notify)設為{{label:caps.modeAllow}}，手機以外的舊版通知操作也一律需要你的核准。這類操作沒有實體，可能會把訊息傳給某個命令或網址。

## 整合設定 {#integrations}

使用[{{label:caps.cap_integration_reconfigure.label}}](guide:window.capabilities#integration-reconfigure)時，子項目設定和修復始終需要你的核准，即使設為{{label:caps.modeAllow}}也一樣。

## YAML 檔案 {{pro}} {#yaml}

使用[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)時，新增[自動化清單](guide:#automations)中任一項的變更需要你的核准，即使設為{{label:caps.modeAllow}}也一樣。新增或變更 shell 命令、命令列或 REST 命令也需要你的核准。它們會從 Home Assistant 主機執行命令或傳送請求。
