---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "發行版", "Marketplace", "YAML", "檔案", "升級"], "sectionKeywords": { "adds": ["寫入檔案", "能力", "核心設定", "健康檢查修復", "徽章", "偵錯日誌", "升級", "角色", "立即生效"], "change-editions": ["更換發行版"], "keep-settings": ["KEEP", "保留"], "switch": ["安裝", "從連結新增", "GitHub 連結", "解除安裝", "修復項"], "back": ["降級", "Marketplace 發行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro 是 Phoenix MCP 的一個發行版，透過 GitHub 連結新增到 Marketplace 後安裝。它增加了 Marketplace 發行版沒有的工具，例如寫入檔案以及變更 YAML 設定和 ESPHome 裝置檔案。存取金鑰、權限、護欄和核准在兩個發行版中的運作方式相同。

## Pro 增加了什麼 {#adds}

每個 Pro 工具都需要一項 Pro 能力，但 `reinstall_integration` 例外，它需要[{{label:caps.cap_restart.label}}](guide:window.capabilities#restart)。直通模式從不允許 Pro 工具。使用[帶有 Pro 能力的角色](guide:window.persona#pro)的金鑰會獲得這些能力，每項都設為{{label:caps.modeConfirm}}。其他每項 Pro 能力都保持{{label:caps.modeDeny}}，直到您在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中變更它。

以下每項 Pro 能力各涵蓋一類變更：

- [{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write)：自訂卡片、主題和模板等文字檔案
- [{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)：您的 YAML 設定
- [{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)：ESPHome 裝置檔案，包括重新命名裝置
- [{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config)：住家位置、時區、國家、貨幣、語言和單位系統

在 Pro 中，健康檢查可以修復需要編輯 YAML 的發現，例如[從記錄器中排除寫入過多的實體](guide:topic.healthChecks#database)或[移除受信任網路](guide:topic.healthSecurity#repairs)。它還可以修復 `configuration.yaml` 所引入檔案中的自動化、腳本和場景。每項修復都會等待您的核准。

Pro 還會在頁面隱藏時讓 [{{label:agentchat.title}}](guide:topic.agentChatStorage#keep-connected) 的回覆繼續進行。這一點和健康檢查修復都不需要任何設定或能力即可運作。

要取得除 Phoenix MCP 以外每個整合的偵錯日誌，請啟用[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，並為每個讀取這些日誌的金鑰把{{label:caps.cap_debug_read.label}}設為{{label:caps.modeAllow}}。

指南中的 {{label:guide.proBadge}} 徽章標出只有 Pro 才有的部分。

## 更換 Phoenix 發行版 {#change-editions}

Home Assistant 不能同時安裝兩個發行版。您只有在刪除 Phoenix MCP 整合後，才能在 Marketplace 中解除安裝其中一個。通常，刪除整合會[移除您的存取金鑰、AI 提供者帳戶和許多設定](guide:topic.install#removing)。

若要保留它們，請在開始之前到 [{{label:workspace.safety}}](guide:window.settingsSafety#keep-settings) 中選擇 **{{label:settings.keepSubmit}}**。之後您有一天時間刪除整合並重新新增 Phoenix。

### {{label:settings.keepCard}}會保留什麼 {#keep-settings}

- 存取金鑰和 OAuth 登入，因此您的應用程式會保持連線。
- {{label:settings.healthLabel}}、{{label:settings.voiceCard}}、助理、AI 任務和決策提供者的設定。
- AI 提供者帳戶及其 API 金鑰，除非您先關閉 **{{label:settings.keepProvidersLabel}}**。沒有帳戶時，語音助理和 AI 任務會停止，直到您新增一個帳戶。

語音助理、AI 任務實體和每個金鑰的感測器都會以相同的名稱和實體 ID 恢復。在 Phoenix 移除期間，語音助理仍在 Home Assistant 的清單中，但不會回答。

刪除整合時，Phoenix 會取消等待核准的請求，並結束健康存取。

Phoenix 保留的內容會留在 Home Assistant 的磁碟和備份中，直到您重新新增 Phoenix，其中包括明文 API 金鑰。如果您在這一天結束後才重新新增 Phoenix，它會先刪除保留的內容。

如果您不打算重新新增 Phoenix，請不要使用 **{{label:settings.keepSubmit}}**，因為它保留的內容會留在磁碟上。

### 從 Marketplace 發行版換到 Pro {#switch}

1. 在 Phoenix 中前往{{label:shell.tabSettings}} > {{label:workspace.safety}}，開啟{{label:settings.keepCard}}，然後選擇 **{{label:settings.keepSubmit}}**。輸入 `KEEP` 以確認。
2. 前往 **設定** > **裝置與服務**，開啟 Phoenix MCP 並將其刪除。如果 Home Assistant 詢問是否也要解除安裝，請選擇 **移除**，並略過第 3 步。
3. 在 Marketplace 中解除安裝 Phoenix MCP。
4. 在 Marketplace 中開啟 **從連結新增** 分頁。在 **GitHub 連結** 欄位中輸入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然後選擇 **新增**。
5. 如果 Home Assistant 要求您連線 GitHub，請完成連線並再次選擇 **新增**。如果它要求選擇 **類型**，請選擇 **整合**。
6. 安裝 Phoenix MCP Pro，然後重新啟動 Home Assistant。
7. 前往 **設定** > **裝置與服務**，新增 Phoenix MCP。

第 2 步中的 **移除** 和 **保留** 針對的是 Phoenix 的程式檔案，都不會改變{{label:settings.keepCard}}所保留的內容。

[{{label:settings.about}}](guide:window.settingsGeneral#about)會顯示正在執行的發行版。

如果您手動用 Pro 的檔案覆蓋 Phoenix MCP，Marketplace 仍會列出 Phoenix MCP，它的下一次更新會取代 Pro。這時 Home Assistant 會顯示一個修復項。若要解決這個修復項，請完成第 1 到 7 步。

### 從 Pro 換到 Marketplace 發行版 {#back}

1. 選擇 **{{label:settings.keepSubmit}}** 並確認，方法與[從 Marketplace 發行版換到 Pro](guide:#switch)的第 1 步相同。
2. 前往**設定** > **裝置與服務**，開啟 Phoenix MCP 並將其刪除。如果 Home Assistant 詢問是否也要解除安裝，請選擇 **移除**。
3. 在 Marketplace 中，如果 Phoenix MCP Pro 仍已安裝，請將其解除安裝，然後安裝 Phoenix MCP。
4. 重新啟動 Home Assistant。
5. 前往**設定** > **裝置與服務**，新增 Phoenix MCP。

Marketplace 發行版沒有 Pro 能力，因此它的金鑰無法擁有這些能力。如果以後換回 Pro，使用角色的金鑰會重新取得 Pro 能力，其他金鑰需要重新設定。如果用過{{label:settings.debugCaptureAllLabel}}，也要重新啟用。
