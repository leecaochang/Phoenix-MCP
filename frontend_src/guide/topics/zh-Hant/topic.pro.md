---
{ "id": "topic.pro", "title": "Phoenix MCP Pro", "parent": "topic.about", "order": 15, "keywords": ["Pro", "發行版", "Marketplace", "YAML", "檔案", "升級"], "sectionKeywords": { "after": ["升級", "角色", "立即生效"], "adds": ["寫入檔案", "能力", "核心設定", "健康檢查修復", "徽章", "偵錯日誌"], "switch": ["安裝", "從連結新增", "GitHub 連結", "解除安裝", "修復項"], "back": ["降級", "Marketplace 發行版"] }, "covers": ["frontend_src/edition/pro_names.ts"] }
---
Phoenix MCP Pro 是 Phoenix MCP 的一個發行版，透過 GitHub 連結新增到 Marketplace 後安裝。它增加了 Marketplace 發行版不允許的工具，例如寫入檔案以及變更 YAML 設定和 ESPHome 裝置檔案。存取金鑰、權限、MESA 和核准在兩個發行版中的運作方式相同。

## Pro 增加了什麼 {#adds}

每個 Pro 工具都需要自己的能力，該能力從{{label:caps.modeDeny}}開始，除非金鑰的角色包含它。直通模式從不允許 Pro 能力。

[{{label:caps.cap_file_write.label}}](guide:window.capabilities#file-write)用於自訂卡片、主題和範本等文字檔案。[{{label:caps.cap_yaml_write.label}}](guide:window.capabilities#yaml-write)用於你的 YAML 設定，[{{label:caps.cap_esphome_write.label}}](guide:window.capabilities#esphome-write)用於 ESPHome 裝置檔案，包括重新命名裝置。[{{label:caps.cap_core_config.label}}](guide:window.capabilities#core-config)用於住家位置、時區和單位。

在 Pro 中，健康檢查可以修復需要編輯 YAML 的發現，例如[從 Recorder 中排除寫入過多的實體](guide:topic.healthChecks#database)或[移除受信任網路](guide:topic.healthSecurity#repairs)。每項修復都會等待你的核准。

Pro 還會在頁面隱藏時讓 [Agent Chat 的回覆繼續進行](guide:window.agentChat#privacy)。Pro 還可以為你允許讀取日誌的存取金鑰[擷取每個整合的偵錯日誌](guide:window.settingsLogs#debug-capture-all)。

指南中的 {{label:guide.proBadge}} 徽章標出只有 Pro 才有的部分。

## 切換之後 {#after}

Home Assistant 重新啟動後，Pro 的以下部分會立即生效：

- 健康檢查可以修復需要編輯 YAML 的發現，包括 `configuration.yaml` 所包含檔案中的自動化、腳本和場景。
- {{label:agentchat.title}}在頁面隱藏時會讓回覆繼續進行。
- 使用[帶有 Pro 能力的角色](guide:window.persona#pro)的金鑰會獲得這些能力，每項都設為{{label:caps.modeConfirm}}。

其他每項 Pro 能力都保持{{label:caps.modeDeny}}，直到你在[{{label:accessKeys.cardCapabilities}}](guide:window.capabilities)中變更它。

要取得每個整合的偵錯日誌，請開啟[{{label:settings.debugCaptureAllLabel}}](guide:window.settingsLogs#debug-capture-all)，並給金鑰{{label:caps.cap_debug_read.label}}。

## 切換到 Pro {#switch}

Pro 會取代 Marketplace 發行版，因此不能同時安裝兩者。你的存取金鑰、設定和歷史記錄都會保留。

1. 在 Marketplace 中解除安裝 Phoenix MCP。不要在 **設定** > **裝置與服務** 中刪除整合。
2. 在 Marketplace 中開啟 **從連結新增** 分頁。在 **GitHub 連結** 欄位中輸入 `https://github.com/leecaochang/Phoenix-MCP-Pro`，然後選擇 **新增**。如果 Home Assistant 要求選擇 **類型**，請選擇 **整合**。
3. 安裝 Phoenix MCP Pro，然後重新啟動 Home Assistant。

[{{label:settings.about}}](guide:window.settingsGeneral#about)會顯示正在執行的發行版。

如果你沒有先解除安裝 Phoenix MCP 就安裝了 Pro，Home Assistant 會顯示一個修復項。Marketplace 仍會列出 Marketplace 發行版，它的下一次更新會取代 Pro。若要解決這個修復項，請完成第 1 到 3 步。

## 切換回去 {#back}

在 Marketplace 中解除安裝 Phoenix MCP Pro，安裝 Phoenix MCP，然後重新啟動 Home Assistant。Phoenix MCP 啟動時會從你的金鑰中移除所有 Pro 能力。如果你再次切換到 Pro，仍在使用[帶有 Pro 能力的角色](guide:window.persona#pro)的金鑰會獲得該角色的 Pro 能力，設為{{label:caps.modeConfirm}}。其他每項 Pro 能力都是{{label:caps.modeDeny}}。
