---
{ "id": "topic.configurationHistory", "title": "{{label:shell.tabChanges}}記錄哪些內容", "parent": "workspace.changes", "order": 10, "keywords": ["歷史", "版本", "保留", "復原", "還原"], "sectionKeywords": { "restore": ["復原", "還原", "重建"], "not-recorded": ["缺少", "儀表板資源", "行事曆"], "recovery": ["安全副本", "restore_configuration"], "pro": ["Pro", "檔案", "YAML", "ESPHome", "configuration.yaml"] } }
---
智慧體的寫入成功後，Phoenix 會記錄一次變更，包含變更前後的項目。Phoenix 也會以相同方式記錄您在{{label:shell.tabApprovals}}中核准的變更。您拒絕的請求不會記錄任何內容。

## 記錄什麼 {#recorded}

- 自動化、腳本和場景
- 輔助項目，包括區域、NFC 標籤和人員，以及以整合為基礎的輔助項目的設定
- 儀表板佈局和能源儀表板
- 藍圖
- 實體和裝置登錄檔編輯、整合名稱和選項，以及對子項目的變更，例如 AI 智慧體的名稱或設定
- Zigbee 裝置的設定、綁定、回報和群組
- 分區、樓層、分類和類別
- 統計資料修復
- 從此面板進行的還原，記錄為回復

## 不記錄什麼 {#not-recorded}

在 Phoenix 之外、Home Assistant 本身所做的變更不會記錄。針對裝置的操作、行事曆事件、待辦事項、儀表板清單或儀表板資源也不會記錄。

已移除的待辦事項無法找回，因此核准移除時請核對這些事項。

有些記錄無法還原，只顯示發生了什麼，例如 Zigbee 變更，或者移除裝置或整合。

## 保留多久 {#retention}

Phoenix 會保留每個項目最新的 20 次變更，重新啟動後仍在，沒有時間限制。如果 Phoenix 無法儲存某筆記錄（例如磁碟已滿），智慧體的回覆會提醒您。重新啟動後，這筆記錄可能會遺失。要清除所有記錄，請使用[{{label:settings.dataCard}}](guide:window.settingsSafety#wipe-core)中的 **{{label:settings.wipeCoreLabel}}**。

記錄會儲存設定當時的樣子，因此還原可以把它放回去。只有管理員可以看到它們。

## 還原可以放回什麼 {#restore}

- 自動化、腳本、場景、輔助項目和藍圖：Phoenix 會放回所選版本，或以原始 ID 重新建立已刪除的項目。以整合為基礎的輔助項目刪除後，只有模板輔助項目能找回。
- 儀表板：Phoenix 會放回佈局，但不會重新建立已刪除的儀表板。
- 實體和裝置：它們的名稱、分區、分類及類似的登錄檔詳細資料。已刪除的實體無法重新建立。
- 分區、樓層、分類和類別：僅在同一項目仍然存在時。
- 能源儀表板：其完整設定。
- 統計資料：總和或單位會被改回。如果目前沒有統計資料使用它的 ID，已刪除的統計資料會從其安全副本還原。

還原輔助項目通常會整體取代它，因此那次變更之後新增的欄位會被移除。使用了 `!secret`、`!include` 或類似標籤的自動化、腳本或場景無法還原。超過 100,000 位元組的藍圖也無法還原。

## 安全副本 {#recovery}

在某些寫入之前，Phoenix 還會保留一份安全副本，與{{label:shell.tabChanges}}分開。這類寫入包括變更儀表板、儀表板資源、藍圖、輔助項目、能源儀表板或統計資料。如果寫入可能未完成，Phoenix 會在{{label:shell.tabApprovals}}中詢問是否放回副本。**{{label:settings.wipeCoreLabel}}** 會保留安全副本。

如果安全副本是在儀表板、儀表板資源或藍圖存在之前建立的，放回它就會刪除該項目。審核會說明這一點，Phoenix 也會先保留該項目的安全副本，包括儀表板的檢視。

如果變更的安全副本會含有機密，或儀表板佈局巢狀超過 100 層，Phoenix 會拒絕該變更。對於儀表板，傳給智慧體的訊息會指出佈局中的位置。`max_tokens` 或 `session` 標籤等普通卡片設定不算機密。

Phoenix 每 30 秒以及啟動時檢查未完成的寫入。它最多保留 256 份安全副本，每份最大 1 MiB。已處理的副本保留 30 天，每個項目最多 20 份。

## Pro 中的檔案和 YAML {{pro}} {#pro}

Phoenix MCP Pro 還會記錄對 `www`、`themes` 和 `custom_templates` 資料夾中文字檔案的寫入、對 YAML 設定的寫入，以及對 ESPHome 裝置檔案的寫入。像其他記錄一樣，從{{label:shell.tabChanges}}中還原它們，但超過 100,000 位元組的檔案除外。

Pro 在寫入文字檔案或 YAML 設定之前，還會保留一份安全副本。

如果您切換回 Marketplace 發行版，{{label:shell.tabChanges}}會把這些記錄保留為僅供檢視的歷史。從記錄中複製您需要的文字，然後手動套用。
