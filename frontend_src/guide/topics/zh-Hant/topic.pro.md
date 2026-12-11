---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "發行版", "Marketplace", "YAML", "檔案", "升級"], "sectionKeywords": { "adds": ["寫入檔案", "能力", "核心設定", "健康檢查修復", "徽章", "偵錯日誌", "升級", "角色", "立即生效"], "switch": ["安裝", "從連結新增", "GitHub 連結", "解除安裝", "修復項"], "back": ["降級", "Marketplace 發行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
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

## 切換到 Pro {#switch}

Home Assistant 不能同時安裝兩個發行版，而且只有在您刪除 Phoenix MCP 整合之後，Marketplace 才會解除安裝它。

刪除整合會撤銷您的存取金鑰，並移除您的 AI 提供者帳戶。它也會清除{{label:settings.healthLabel}}、{{label:settings.voiceCard}}、助理、AI 任務和決策提供者的設定。護欄、其他設定、日誌和變更歷史會保留，Pro 會繼續使用它們。[移除 Phoenix MCP](guide:topic.install#removing)列出了會被刪除的所有內容。

1. 前往 **設定** > **裝置與服務**，開啟 Phoenix MCP 並將其刪除。
2. 在 Marketplace 中解除安裝 Phoenix MCP。
3. 在 Marketplace 中開啟 **從連結新增** 分頁。在 **GitHub 連結** 欄位中輸入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然後選擇 **新增**。
4. 如果 Home Assistant 要求您連線 GitHub，請完成連線並再次選擇 **新增**。如果它要求選擇 **類型**，請選擇 **整合**。
5. 安裝 Phoenix MCP Pro，然後重新啟動 Home Assistant。
6. 前往 **設定** > **裝置與服務**，新增 Phoenix MCP。
7. 重新新增您的 AI 提供者帳戶，並為每個應用程式建立新的存取金鑰。

[{{label:settings.about}}](guide:window.settingsGeneral#about)會顯示正在執行的發行版。

如果您手動用 Pro 的檔案覆蓋 Phoenix MCP，Marketplace 仍會列出 Phoenix MCP，它的下一次更新會取代 Pro。這時 Home Assistant 會顯示一個修復項。若要解決這個修復項，請完成第 1 到 7 步。

## 切換回去 {#back}

刪除整合，在 Marketplace 中解除安裝 Phoenix MCP Pro，然後安裝 Phoenix MCP。接著重新啟動 Home Assistant，新增整合，並重新設定您的帳戶和金鑰。

Marketplace 發行版沒有 Pro 能力，因此它的金鑰無法擁有這些能力。
