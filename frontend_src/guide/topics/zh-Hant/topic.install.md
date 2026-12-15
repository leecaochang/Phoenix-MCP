---
{ "id": "topic.install", "title": "安裝 Phoenix MCP", "parent": "topic.about", "order": 10, "keywords": ["安裝", "設定", "HACS", "Marketplace", "需求"], "sectionKeywords": { "requirements": ["版本", "最低"], "marketplace": ["瀏覽", "搜尋", "預設商店", "HACS"], "manual": ["custom_components", "複製"], "setup": ["增加整合", "新增整合", "裝置與服務"], "panel": ["側邊欄", "管理員"], "language": ["翻譯", "16 種語言"], "removing": ["解除安裝", "刪除", "移除整合"] } }
---
Phoenix MCP 是一個 Home Assistant 整合。安裝它、新增一次，它的面板就會出現在側邊欄中。

## 需求 {#requirements}

Home Assistant 2026.11.0 或更新版本。Phoenix 不需要安裝其他東西。

## 透過 Marketplace 安裝 {#marketplace}

前往設定中的 Marketplace，選擇「瀏覽」，然後搜尋 `Phoenix MCP`。選擇 Phoenix MCP，然後選擇「安裝」。如果 Home Assistant 需要重新啟動，Marketplace 會告訴您。

## 手動安裝 {#manual}

把 `phoenix_mcp` 資料夾複製到 Home Assistant 的 `custom_components` 資料夾，然後重新啟動 Home Assistant。在較舊的 Home Assistant 上，Phoenix 不會啟動，Home Assistant 日誌會說明它需要哪個版本。

## 新增整合 {#setup}

在 Home Assistant 中，前往 **設定** > **裝置與服務** > **增加整合**，然後選擇 **Phoenix MCP**。沒有需要填寫的內容。它只能新增一次。

## 面板 {#panel}

**Phoenix MCP** 只會出現在管理員的側邊欄中。其他所有內容都在那裡設定，首先是存取金鑰。

每個存取金鑰在 Home Assistant 中還會有一個裝置，其感測器會顯示狀態、請求、拒絕、速率限制命中、上次使用和過期時間。智慧體看不到這些感測器。

## 語言 {#language}

面板支援 16 種語言。預設會跟隨您的 Home Assistant 個人資料；可在[{{label:settings.languageLabel}}](guide:window.settingsGeneral#language)中選擇其他語言。此選擇僅適用於目前的瀏覽器。指南會在頁面有翻譯時以您的語言顯示，其餘頁面則以英文顯示。

## 移除 Phoenix MCP {#removing}

刪除整合會撤銷所有存取金鑰、取消等待核准的請求，並清除所有 AI 提供者帳戶及其 API 金鑰。它也會解除 Phoenix 與助理、{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}、{{label:settings.aiImageCard}}和決策提供者的關聯。智慧體限時調高的日誌等級會立即恢復。

刪除整合也會移除所有 OAuth 登入，以及安全檢查下載的位置資料。{{label:settings.healthLabel}}會失去它的設定、結果、排除項目、已忽略的發現和{{label:health.placesTitle}}。

其他所有內容都會保留在 Home Assistant 的儲存空間中。這包括稽核日誌、{{label:conversations.title}}、護欄、變更歷史、安全副本，以及緊急停止開關等其他設定。如果您再次新增 Phoenix，它會沿用這些內容，已撤銷的金鑰會出現在{{label:accessKeys.archivedTitle}}中。

若要在[更換發行版](guide:topic.pro#change-editions)時保留金鑰、帳戶和設定，請先選擇 **{{label:settings.keepSubmit}}**。

要同時移除 Phoenix 的資料，請在刪除整合前使用[{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core)中的 **{{label:settings.wipeCoreLabel}}**。[有少量內容會保留](guide:topic.security#removing)，包括安全副本。
