---
{ "id": "topic.mesaCoverage", "title": "MESA 涵蓋和保留什麼", "parent": "topic.mesaRules", "order": 10, "keywords": ["MESA", "涵蓋範圍", "重新命名", "匯入"], "sectionKeywords": { "coverage": ["讀取", "攝影機", "自動化", "直通模式"], "not-in-editor": ["宣告限制", "時間條件", "時間範圍", "存取角色", "僅匯入"], "renames": ["重新命名", "實體 ID", "孤立策略", "移動", "分區"], "storage": ["損壞", "還原", "503"] } }
---
無論來自哪個來源，MESA 都會檢查裝置操作和對你的設定所做的部分變更。重新命名實體時，它的策略會跟隨它，而策略的某些欄位只能透過匯入出現。

相關：[MESA 如何決定](guide:topic.mesaRules)

## MESA 涵蓋什麼 {#coverage}

MESA 對每個來源的處理都相同：MCP 用戶端、Agent Chat、語音智慧體、Assist、{{label:settings.aiTaskCard}}和{{label:settings.aiImageCard}}。它也適用於直通存取金鑰。

它會檢查：

- 裝置操作，無論智慧體使用哪種命令。
- 重新命名、啟用、停用和移除實體與裝置，以及把它們移出設有策略的分區，或移入會放寬它們的分區。
- 整合和輔助項目變更、分區和樓層。
- 行事曆和待辦事項變更，以及通知。
- Zigbee 裝置變更、原始 Z-Wave 和 ISY 命令、`update.install`、ESPHome 韌體安裝和 ESPHome 裝置操作。裝置及其子裝置的每個實體都必須通過檢查。
- 從 Phoenix 無法確定對應裝置的 ESPHome 檔案進行的安裝。只要已設定任何 ESPHome 裝置，MESA 就會在{{label:settings.mesaModeAdvisory}}下發出警告，在{{label:settings.mesaModeEnforced}}下拒絕安裝。

Phoenix 無法確定名稱來自套件或替換變數的檔案，以及 Device Builder 未列出的新檔案所屬的裝置。

它不會檢查：

- 對自動化、腳本、藍圖、場景、儀表板、儀表板資源、標籤、類別或能源設定的變更。
- 備份、重新啟動、YAML 重新載入和日誌層級。
- ESPHome 建置，以及向新裝置開放 Zigbee 網路。

MESA 不檢查狀態讀取，但會檢查對攝影機和影像實體圖片的讀取。自動化和腳本在 Home Assistant 內部執行，因此它們的操作不會被再次檢查。若要控制智慧體何時啟動自動化或腳本，請為它們設定自己的策略。

## 重新命名和移動 {#renames}

當你在 Home Assistant 中重新命名實體時，它的策略會立即跟隨。如果當時 Phoenix 沒有執行，策略會在 Phoenix 下次啟動或重新載入時跟隨。

如果新 ID 已有策略，Phoenix 會保留兩者。新 ID 採用兩者中較嚴格的控制模式、執行方式和隱私設定，以及兩者的全部限制和時間範圍。另一個策略顯示為孤立策略，供你檢視。智慧體的重新命名也一樣，MESA 會先檢查重新命名本身。

把對象移出設有策略的分區算作一次需要 MESA 檢查的變更，因為這次移動可能解除某條規則。只有當分區的策略會放寬對象的控制模式時，移入才算作變更，例如把開關移入{{label:mesa.modeAutonomous}}分區。

如果分區的策略會使設為{{label:mesa.modeEnforced}}的規則不再強制執行，移入也算作變更。MESA 按對象移動之前的控制模式檢查這次移動。

## MESA 無法讀取策略時 {#storage}

如果已儲存的策略已損壞，MESA 不會以空清單啟動。Phoenix 會拒絕 MESA 本應檢查的每項變更，[{{label:attention.title}}](guide:window.attention#problems)會告訴你。

Home Assistant 日誌會說明該怎麼做：放回日誌中指明的副本，或刪除它，從沒有策略的狀態開始。然後重新載入 Phoenix。

如果 Phoenix 無法儲存策略變更，它會復原變更並顯示錯誤，因此已儲存的規則繼續生效。重新命名是例外：策略仍跟隨重新命名後的實體，{{label:attention.title}}會一直提示你，直到儲存成功。

## {{label:workspace.profileEditor}}無法設定什麼 {#not-in-editor}

策略還可以包含只能透過匯入的存檔出現的欄位：

- 宣告限制，例如最高溫度
- 適用更嚴格規則的時間範圍
- 對某些角色的隱私拒絕存取
- 實體覆蓋

限制也涵蓋以其他方式傳送的相同請求。`homeassistant.turn_on` 算作實體自身的開啟操作，設定燈光亮度的每種方式都受亮度限制約束。

`fan.turn_on`、`fan.set_percentage` 和調速步進都算作同一個風扇百分比。恆溫器 `temperature` 上的限制也涵蓋 `target_temp_high` 和 `target_temp_low`，而這兩者任一上的限制也涵蓋 `temperature`。

未指定亮度就開燈時，按其預設燈光設定檔的亮度計算。沒有這樣的設定檔時，限制看不到燈光恢復到的亮度。

Phoenix 根據目前等級計算亮度步進或調速步進。如果無法讀取該等級（例如裝置無法使用），該設定上的任何限制都會拒絕此步進。

限制不會延伸到效果相似的其他操作。不傳送數值的命令（例如單純的開啟）會通過，除非限制規定拒絕此類命令。

時間範圍可以跟隨行事曆。它在行事曆為開啟狀態時適用，如果時間範圍設定了 `negate`，則在行事曆為關閉狀態時適用；在 Phoenix 無法讀取該行事曆時也適用。

在{{label:workspace.profileEditor}}中儲存策略，會用表單顯示的內容替換整個策略，因此會移除這些欄位。

相關：[{{label:mesa.importTitle}}](guide:window.mesaProfiles#import)
