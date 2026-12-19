---
{"id": "topic.healthChecks", "title": "維護檢查", "parent": "workspace.health", "order": 10, "keywords": ["發現類型", "檢查"], "sectionKeywords": {"integration-failed": ["設定失敗", "未載入", "重新安裝", "檔案遺失"], "host": ["記憶體", "處理器", "CPU", "溫度", "System Monitor", "交換空間", "磁碟壽命", "eMMC", "NVMe"], "backups": ["備份", "自動備份", "網路共用資料夾", "Home Assistant Cloud", "快照"], "updates": ["版本資訊", "未讀取", "外部查詢", "OSV", "漏洞", "不相容變更", "破壞性更新", "修補版本", "已移除存放庫", "HACS"], "broken-references": ["失效的參照", "缺少的實體", "自訂卡片", "群組", "移除缺少的成員"], "control-paths": ["原因", "自動化", "衝突", "相互抵銷", "控制路徑", "重複"], "ha-repairs": ["國家", "貨幣", "單位系統", "英制"] , "tidy-ups": ["整理", "沒有分區", "沒有實體", "空裝置", "裝置類別", "未使用的輔助項目", "未使用的腳本", "主題", "語音", "助理", "別名", "同名", "重複名稱"], "automations": ["自動化", "觸發", "判斷式", "日落", "排程"], "batteries": ["電池", "虛線", "耗電", "耗盡電量"], "slow-start": ["啟動時間", "啟動緩慢", "設定時間", "重新啟動"], "database": ["資料庫", "記錄器", "Recorder", "資料庫大小", "儲存空間", "列", "停止記錄", "排除"], "offline-devices": ["離線", "無法使用", "集線器", "REST", "命令列", "無裝置"], "reported-problems": ["問題感測器", "煙霧", "一氧化碳", "瓦斯", "漏水", "水", "拆動", "卡住", "門鎖", "警報", "警報器", "掃地機器人", "割草機", "開啟", "關閉"]}}
---
大多數發現會說明哪裡出了問題以及如何修復。本頁中的發現需要更多背景資訊，您才能據以處理。

## {{label:health.sectionUpdates}} {#updates}

掃描時，無論是否設定了決策提供者，Phoenix 都會向 Home Assistant 取得最多 20 個待處理更新的版本資訊。Home Assistant 可能會從更新的來源（例如 GitHub）下載這些資訊。

設定了[決策提供者](guide:window.settingsProviders#decision-provider)時，Phoenix 會把版本資訊傳送給它，並把可能造成破壞的更新列為「{{label:health.severityHigh}}」。

如果 Phoenix 無法讀取某個更新的版本資訊，該發現會說明這一點。{{label:health.sectionOutside}}關閉時，Home Assistant Core 就是這種情況。請在安裝更新前自行閱讀版本資訊。

開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) 後，Phoenix 會讀取 Home Assistant 網站上 Home Assistant Core 的版本資訊，並列出影響您使用的整合的不相容變更。如果找到任何不相容變更，該更新會列為「{{label:health.severityHigh}}」。您正在執行的版本的修補版本只包含錯誤修正，因此 Phoenix 不會為它列出不相容變更。

開啟{{label:health.sectionOutside}}後，Phoenix 還會檢查自訂整合所用的套件及其引入的套件是否有已知漏洞。該發現會指出修正它們的版本。

只有當 Home Assistant 可從家庭外部存取，且攻擊者能透過網路利用該漏洞時，漏洞才列為{{label:health.severityHigh}}。否則列為{{label:health.severityMedium}}，並由該發現說明原因。

如果 Home Assistant Core 落後最新版本 4 個月或以上，其更新列為{{label:health.severityMedium}}。落後 6 個月時列為{{label:health.severityHigh}}。如果沒有更新實體提供 Core 的更新（例如在容器安裝中），Phoenix 會依今天的日期計算月數。

如果其中某個套件是已知的惡意軟體，該發現的等級為{{label:health.severityHigh}}，並把惡意軟體公告列在最前面。更新該套件沒有用。請依照發現中的步驟操作，最後一步是變更 Home Assistant 保存的密碼和權杖。

同樣的外部查詢還會對照 HACS 已移除存放庫清單，檢查您手動安裝的自訂整合。Marketplace 已經會檢查它自己安裝的內容。Phoenix 透過資訊清單中的 GitHub 連結找到每個整合的存放庫。如果某個整合沒有 GitHub 連結，掃描會把它列為{{label:health.coverageNotCheckedLabel}}。

## {{label:health.sectionRepairs}} {#ha-repairs}

Phoenix 會列出 Home Assistant 在**設定**中顯示的修復項，措辭與之相同。它會略去其他健康檢查整合提出的修復項，並自行檢查這些問題。如果另一項發現已經涵蓋某個修復項（例如自動備份失敗），Phoenix 不會再列出該修復項。

要求重新啟動 Home Assistant 的修復項列為{{label:health.severityLow}}，等待重新開機的主機也是如此。一天後兩者都列為{{label:health.severityMedium}}。如果您在 Home Assistant 中延後了主機重新開機，Phoenix 不會回報它。

在 [Phoenix MCP Pro](guide:topic.pro) 中，其中三項有會等待您核准的修復：

- 未設定國家：**{{label:health.setCountry}}** 會根據您的時區填入國家。
- 貨幣已停用：**{{label:health.setCurrency}}** 會改用您所在國家的貨幣。
- `configuration.yaml` 中的英制單位系統：**{{label:health.useUsCustomary}}** 會取代它。Home Assistant 已經把英制轉換為美國慣用單位，所以您看到的內容不會變化。

只有在有一個明確的值時，Pro 才會修復這些項目。如果時區是 UTC 之類，或所在國家有多種貨幣，請自行變更設定。

## {{label:health.sectionReferences}} {#broken-references}

如果自動化、儀表板卡片或其他任何東西指向已不存在的實體，該發現會列出缺少的實體。若是儀表板，它還會顯示每個實體所在的位置：檢視、區塊、卡片以及卡片中的項目。如果 Home Assistant 有移除記錄，發現項會顯示每個實體的移除時間。

對於每個缺少的實體，[審閱](guide:topic.healthReview)會建議現在發揮相同作用的實體，或說明無法確定。它在 ID 與舊 ID 有相同詞語的同類或相關類型的實體中選擇，例如為 `switch.garden_pump` 選出 `switch.garden_pump_zb`。

如果 Phoenix 無法讀取健康模型的審閱，則改由[決策提供者](guide:window.settingsProviders#decision-provider)選出實體，但僅限最嚴重的 30 個發現。

如果兩者都沒有給出答案，該發現只會建議非常接近的實體，也就是保留舊 ID 中的每個詞，只多出 `zb` 之類的詞或一個數字。如果有多個符合，或沒有任何一個符合，智慧體會詢問您要使用哪一個。

Phoenix 無法確定自訂卡片中的參照是否失效，因為自訂卡片的欄位不一定是實體 ID。

在自動化和腳本中，Phoenix 還會回報：

- 已不存在的裝置、分區、樓層和分類。
- Home Assistant 中沒有的動作，除非其整合未能啟動。
- 動作中指定的、已不存在的整合條目，例如重新載入整合的動作。
- 動作不適用或不支援的實體。
- 自動化中沒有任何觸發使用的觸發 ID。
- Home Assistant 已依整合拆分為多個裝置的裝置 ID。這些 ID 目前仍可使用，因此該發現列為{{label:health.severityLow}}。
- 等待已拆分裝置舊 ID 的事件觸發。它們永遠不會觸發，因此該發現列為{{label:health.severityHigh}}。
- 等待已不存在的使用者帳戶的事件觸發。
- 實體不可能處於的狀態，例如開關的 `On`，或選擇器中沒有的選項。Phoenix 只檢查狀態集合固定的實體，因此不判斷感測器的數值。
- 實體沒有的屬性。只有當實體的歷史紀錄顯示至少兩種不同狀態，且其中都沒有該屬性時，Phoenix 才會回報。

模板輔助項目和 YAML 中的模板實體也會接受同樣的實體、裝置、分區、樓層、分類和動作檢查。

實體 ID 以模板寫成時，只有當模板總是得出同一個 ID（例如 `{{ 'light.' ~ 'porch' }}`）時，Phoenix 才會檢查它。Phoenix 不檢查依賴狀態或變數的模板。

如果狀態類別為 `total_increasing` 的模板感測器把缺少的來源算作 0（例如使用 `float(0)`），Phoenix 會回報它。來源恢復後，Home Assistant 會把全部總量再次加到您的能源統計中。請為該感測器設定可用性模板，例如 `{{ has_value('sensor.meter') }}`。

在模板中，Phoenix 還會回報不存在的函式，例如把 `states()` 寫成 `state()`。在不是由藍圖建立的自動化中，Phoenix 還會回報沒有任何地方設定值的名稱，例如沒有加引號的 `off`。Phoenix 不會回報你用 `is defined` 檢查過或給了 `default` 的名稱。

在儀表板上，Phoenix 會回報：

- 已不存在的裝置、分區、樓層、分類和使用者帳戶。
- 指向該儀表板上已不存在的檢視的連結。
- Home Assistant 中沒有的動作。
- 未安裝的主題。
- 含有大寫字母的實體 ID。
- 內建圖示集中沒有的 `mdi:` 圖示。

在自訂卡片中，Phoenix 只檢查點擊、長按和雙擊動作。

在自動化、腳本和儀表板之外，Phoenix 還會回報：

- 使用已移除的語音或對話引擎的語音助理。
- 使用已移除的感測器或預測的能源儀表板。
- 檔案已不存在，或從兩個位址載入同一張卡片的儀表板資源。
- 追蹤已移除的裝置追蹤器的人員。
- 監視已移除的實體或使用已移除的通知動作的警報。
- 傳送到已移除的通知動作的通知群組。
- 讀取已移除實體的 YAML 輔助項目。
- 溫度或濕度感測器已被移除的分區。
- 針對已移除實體的 `customize:` 項目。
- 使用了內建圖示集中沒有的 `mdi:` 圖示的實體、分區、樓層、分類和腳本。

請在**設定** > **儀表板** > **資源**中移除儀表板資源，或在 Phoenix MCP Pro 中使用 [{{label:health.removeResource}}](#yaml-repairs)。

儀表板上的發現也可以由智慧體修正。它可以把失效的參照改為存在的分區、裝置、檢視、動作、主題或圖示。

它可以把含大寫字母的實體 ID 改為小寫。它也可以從清單中移除已刪除的使用者，或移除目標已不存在的主題、圖示或連結。它從不刪除卡片、檢視或區段。

Phoenix 也會檢查您在 YAML 中設定的儀表板。智慧體無法變更這些檔案，因此發現項會指出需要手動修改的檔案。

智慧體透過模板輔助項目本身的設定修正它。

對於圖示不存在的實體，請選擇 **{{label:health.clearIcon}}**。分區、樓層或分類的圖示請在 Home Assistant 中它們的設定裡變更。

### YAML 修復 {{pro}} {#yaml-repairs}

刪除實體後，可用 **{{label:health.removeEntries}}** 清理 `customize:`。**{{label:health.removeMissingMembers}}** 也可以修正仍列出已不存在通知動作的通知群組。兩者都編輯 `configuration.yaml`，或 `configuration.yaml` 為這些設定包含的那個檔案。在你核准之前，兩者都不會執行。

如果警報仍列出你已刪除的通知動作，請使用 **{{label:health.removeMissingNotifiers}}**。Home Assistant 會在重新啟動後套用此變更。{{label:agentchat.title}} 會提供重新啟動。

如果警報的所有通知動作都已不存在，Phoenix 不會提供 **{{label:health.removeMissingNotifiers}}**。請在 YAML 中編輯該警報，指定新的通知動作。

如果在 YAML 中設定的最小/最大值或群組輔助項目仍列出已刪除的實體，請使用 **{{label:health.removeMissingSources}}**。如果輔助項目讀取的所有實體都已不存在，請改為選擇替代項。

如果警報監看的實體已不存在，請選擇 **{{label:health.chooseReplacement}}**。在 YAML 中設定的輔助項目（例如導數或公用事業儀表）讀取的實體已不存在時也一樣。

從清單中選擇一個實體。清單顯示同類型的實體，名稱最接近的排在前面。然後選擇 **{{label:health.replace}}** 並核准變更。智慧體不能做這個選擇。

Home Assistant 無法重新載入某些輔助項目，例如公用事業儀表。它會在重新啟動後套用變更，{{label:agentchat.title}}會提供重新啟動。

一次替換只處理一個缺少的實體。如果該輔助項目還讀取另一個已不存在的實體，請重新執行檢查，再選擇它的替代項。

**{{label:health.removeMissingMembers}}** 還能修復寫在 YAML 中的群組。您核准後，Phoenix 會從該群組中移除缺少的實體，並重新載入群組。Pro 還能修復 `configuration.yaml` 所引入檔案中的自動化、腳本或場景裡失效的參照。

在 Pro 中，智慧體還能修復 YAML `template:` 項目中設定實體狀態和屬性的模板裡的錯誤或失效引用。該項目必須位於 `configuration.yaml` 中，或位於它為模板引入的那一個檔案中。智慧體只變更發現項指出位置上的文字。您核准後，Phoenix 會重新載入模板。

如果項目引用的實體、裝置、分區、樓層或分類已不存在，請選擇 **{{label:health.chooseReplacement}}**，再選擇要改用的內容。核准前請檢查您的選擇：如果項目中的動作使用它，該動作此後會控制您選擇的內容。

如果裝置觸發條件、條件或動作引用的裝置已不存在，請手動編輯它。它的類型和選項屬於舊裝置，因此 Phoenix 不提供替代項目。

**{{label:health.removeResource}}** 會移除檔案已不存在的儀表板資源。當兩個資源載入同一張卡片時，它會移除其中一個，保留由 Marketplace 負責更新的那一個。

## {{label:health.sectionControl}} {#control-paths}

[審閱](guide:topic.healthReview#automations)發現同一裝置上的多個自動化相互抵銷，或在同一時間彼此重複時，會回報這個發現。Phoenix 會追查每個自動化控制該裝置的途徑：直接控制、透過場景或腳本，或依分區、樓層、分類或裝置。

例如一個自動化在日落時開燈、另一個在日落時關同一盞燈，它們就屬於衝突。一個時間開、另一個時間關屬於正常。

您自己從儀表板或用語音執行的場景和腳本也會計入。如果某個自動化在不久後反覆抵銷其中之一，例如每隔幾分鐘或有人移動時，就屬於衝突。在固定就寢時間關閉裝置的自動化則不算。

Phoenix 還會檢查過去 10 天的歷史記錄，找出互相復原變更的自動化，也就是一個自動化的變更在 10 分鐘內被另一個自動化復原。如果這種情況至少發生 10 次且仍在繼續，該發現會列出每次變更由哪個自動化做出、由哪個復原，以及次數。

如果審閱判斷其中一個自動化是有意打斷另一個，例如讓燈閃爍的警報，該發現會歸入「{{label:health.verdictExpected}}」。審閱不會回報普通的搭配，例如感應燈和隨後把它關掉的自動化。

在 {{label:health.evidenceDrivers}} 下，這個發現會列出相關的自動化、場景和腳本。審閱會說明每一項做什麼、何時執行。選擇一個名稱即可在 Home Assistant 中開啟它，並在那裡修正問題。

## {{label:health.sectionTemplates}} {#templates}

Phoenix 會讀取自動化、腳本和模板輔助項目中的模板，但不會執行它們。它會回報 Home Assistant 接受且不報錯的三種錯誤：

- 把狀態當作數字。狀態一律是文字，因此把 `states('sensor.temperature')` 與 `20` 比較永遠不為真。請先用 `| float(0)` 轉換。
- 永遠不為真的模板條件。只有模板傳回 `true` 時，Home Assistant 才認為模板條件為真。`true` 以外的純文字、放在引號中的模板，或傳回 `on` 的模板一律為假。
- 觸發不能使用的函式。觸發變數和部分觸發欄位不能使用 `states()`、`now()` 等函式。在那裡使用會導致錯誤。

對於在 Home Assistant 中編輯的自動化或腳本，選擇 **{{label:health.toolAsk}}**，智慧體會提出修正方案。

## {{label:health.sectionTidy}} {#tidy-ups}

每個整理類發現都會寫明修復它的那一項變更。

如果裝置沒有分區，Home Assistant 會把它排除在分區命令、卡片和語音請求之外。智慧體會把它移到名稱所暗示的分區，或詢問您要使用哪個分區。

如果裝置沒有任何實體（連已停用的實體也沒有），它在 Home Assistant 中就不起作用。這通常是移除或重新配對裝置後留下的。如果該裝置的整合可以移除裝置，請選擇 **{{label:health.removeOne}}** 並核准請求。

Phoenix 會略過集線器、帶有子裝置的裝置，以及整合未在執行的裝置。如果某個整合條目只有一個裝置且沒有任何實體，Phoenix 也會略過該裝置。有些整合只提供動作。

如果適用於該裝置的護欄不是{{label:rules.modeAllow}}，請改為在 Home Assistant 中移除裝置。沒有實體的裝置無法等待您的核准，因此護欄會拒絕移除。

如果感測器有單位但沒有裝置類別，Home Assistant 就無法以其他單位顯示它的數值。智慧體會設定該單位允許的裝置類別之一，其他內容都不會變更。

如果您向助理公開的實體共用一個名稱或別名，使用該名稱的語音命令可能會失敗。Phoenix 會回報在同一分區內或都沒有分區的同名實體。實體的類型無關緊要，因此一盞燈和一個感測器同名也算。

Phoenix 不會回報不同分區的同名實體，因為助理會選擇與您的語音裝置位於同一分區的實體。它也不會回報同一裝置的同名感測器，例如電池電量和低電量警告。

只有當您有語音裝置，或在過去 30 天內使用過助理時，才會執行此檢查。

您建立的輔助項目或腳本，在以下各項都成立時，算作未使用：

- 它已建立超過 30 天
- Home Assistant 中沒有任何東西參照它
- 助理無法使用它
- 它在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 設定的天數內沒有變更或執行

如果歷史記錄比這更短，Phoenix 會查看到歷史記錄所及之處，但至少需要一週的歷史記錄。

輔助項目的天數是 Phoenix 能回看的範圍，所以發現寫的是「至少」這麼多天。從未執行過的腳本也寫「至少」。執行過的腳本則計算距上次執行的天數。

如果腳本或輔助項目已經不存在，但 Home Assistant 仍列出它的實體，Phoenix 會改為回報遺留實體。**{{label:health.removeOne}}** 只刪除該實體。

要移除未使用的輔助項目或腳本，請選擇 **{{label:health.removeOne}}** 並核准該請求。如果 Home Assistant 之外有東西在使用它，請改為選擇 **{{label:health.ignore}}**。

Phoenix 還會回報這些未使用的項目：

- 沒有任何內容設定的自訂整合。
- 沒有自動化或腳本使用的藍圖。
- 沒有裝置或實體的分區。
- 沒有分區的樓層。
- 沒有任何對象帶有的分類。

它會略過 YAML 檔案參照的項目，以及最近兩週內建立或變更的項目。對於分區、樓層或分類，它也會略過儀表板或整合設定中提到的項目。

分區、樓層或分類只有在用其 ID 指向它時才算被提及。只是用到同一個詞的名稱或註解不算，例如名為「洗衣完成」的自動化。它也會略過另一個自訂整合在自身設定過程中安裝的整合。

Home Assistant 內建的範例藍圖如果沒有被使用，也會被回報，發現會註明它是範例。

要移除未使用的藍圖、分區、樓層或分類，請選擇 **{{label:health.removeOne}}** 並核准請求。Phoenix 在刪除前會再次確認沒有任何東西使用它，並為藍圖保留一份可還原的副本。

如果未使用的自訂整合是由 Marketplace 或 HACS 安裝的，請在那裡解除安裝它。如果是您手動安裝的，請從 `custom_components` 中刪除它的資料夾。

Phoenix MCP Pro 可以替您刪除該資料夾：選擇 **{{label:health.removeOne}}** 並核准請求。Phoenix 不會保留該資料夾的副本，因此請確認您可以重新安裝該整合，或已有備份。

如果預設主題或預設深色主題已不存在，Home Assistant 會改用內建的主題。您核准後，**{{label:health.useDefaultTheme}}** 會把 Home Assistant 的主題設為預設主題，或清除深色主題設定。

## {{label:health.sectionAutomations}} {#automations}

如果自動化在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 所設的天數內都沒有執行，只有在它的觸發無法解釋原因時，Phoenix 才會回報它。

如果每個觸發都是正常運作且仍在回報的感測器，自動化只是在等待，Phoenix 不會回報它。裝在很少打開的門上的門窗感測器就是一個例子。

Home Assistant 只有在判斷式成立時才會把自動化標記為已觸發。因此，如果觸發依排程啟動（例如日落或固定時間），而判斷式每次都讓自動化停下，這個自動化也是在等待。例如，自動化可能在日落時檢查是否有門沒關。

如果某個觸發感測器無法使用，該觸發就無法啟動，發現會指出這個感測器。

如果自動化從未執行過，無論它的觸發是什麼，只要建立超過 30 天，Phoenix 就會回報它。把 **{{label:health.setAutomationIdle}}** 設為 0 也不會停止這項回報。

如果 Home Assistant 不知道某個自動化是何時建立的，Phoenix 仍會回報它，但發現不寫它存在了多久。

Phoenix 會回報過去一週內以錯誤結束的自動化或腳本。只有之後沒有正常完成的執行時，Phoenix 才會計入該錯誤。已經恢復的自動化或腳本不會被回報。

如果自動化失敗是因為它執行的腳本失敗，發現會指出該腳本，並連結到腳本自己的發現。請修復腳本，而不是自動化。在其中任一發現上選擇 **{{label:health.toolAsk}}**，健康檢查智慧體都可以為該腳本提出修復。

## 無法啟動的整合 {#integration-failed}

Phoenix 會回報無法啟動的整合。大多數會提供一個修復，在您核准後重新載入該整合。對於需要您重新登入的整合，發現會請您在 Home Assistant 中重新登入。

如果 Home Assistant 找不到或無法讀取整合的檔案，重新載入無濟於事。在 [Phoenix MCP Pro](guide:topic.pro) 中，**{{label:health.reinstallIntegration}}** 會重新下載已安裝的版本，但只適用於由 Marketplace 安裝的整合。選擇它並核准該修復。隨後 {{label:agentchat.title}} 會提議重新啟動，Home Assistant 會在重新啟動時載入重新安裝的檔案。

## 啟動緩慢 {#slow-start}

Home Assistant 啟動時，會為每個整合的設定過程計時。如果某個整合自身的設定用了 20 秒或更久（不計等待其他整合的時間），Phoenix 會回報它。Phoenix 最多回報五個整合，最慢的在前；發現評為{{label:health.severityLow}}，達到 60 秒或更久則為{{label:health.severityMedium}}。

發現會寫明用時最長的整合條目。如果是自訂整合，還會寫明該整合的版本。如果該整合記錄了警告或錯誤，發現會包含這些日誌，以便審閱說明它為什麼慢。

## {{label:health.sectionDatabase}} {#database}

如果某個實體每天向 Home Assistant 的資料庫寫入 1,000 列或更多（按[{{label:health.setDatabaseWindow}}](guide:window.settingsHealth#thresholds)內的日平均值計算），Phoenix 會回報它。

在 Home Assistant 2026.12 或更新版本中，如果某個實體的歷史記錄佔用 50 MB 或更多，且至少佔資料庫的 5%，Phoenix 還會給出大小方面的發現。大小發現評為{{label:health.severityLow}}，達到 20% 或更多則為{{label:health.severityMedium}}。

要修復這兩種發現，請讓記錄器不再記錄該實體。在 [Phoenix MCP Pro](guide:topic.pro) 中，您核准後，**{{label:health.stopRecording}}** 會把該實體加入記錄器的排除實體，Home Assistant 重新啟動後便停止記錄。

只要檔案中有密碼或金鑰（即使寫在註解中），Phoenix MCP Pro 就無法進行這些修復，因為它不會為這樣的檔案保留復原副本。此時發現會指出需要刪除的那一行。

Phoenix 還會在 Home Assistant 預設的 SQLite 資料庫超過 1,000 MB 加上每個實體 2.5 MB 時回報它。該發現會顯示記錄器保留多少天的歷史記錄。

在 [Phoenix MCP Pro](guide:topic.pro) 中，您核准後，**{{label:health.shortenHistory}}** 會把它設回 10 天。只有當 YAML 設定的天數超過 Home Assistant 預設的 10 天時才會提供此修復。Home Assistant 重新啟動後，會在第一次每晚清理時刪除較早的歷史記錄。

掃描請求時，Home Assistant 會測量每個實體佔用的空間，並將這些大小保留一小時。如果這些大小沒能及時得出，該次掃描沒有大小方面的發現。這一小時內的下一次掃描會使用它們。

在 MySQL 和 MariaDB 上，大小是近似值。如果資料庫無法回報資料表大小，Phoenix 不會給出大小方面的發現。

## 能源 {#energy}

如果你在使用能源儀表板，Phoenix 會列出量測能量、但未新增到儀表板的裝置。它會顯示每個裝置在過去一週量測到的電量。一週內沒有量測到電量的裝置不會出現。功耗表和其他對另一個感測器進行累計的感測器不算作單獨的裝置，因此 Phoenix 也會略過它們。

當發現只列出一個裝置時，選擇 **{{label:health.addToEnergy}}** 即可把它作為個別裝置新增到能源儀表板。列出多個裝置時，請讓智慧體新增。太陽能或電池的計量表應作為能源來源新增到能源設定中。

Phoenix 還會列出即使在最安靜的時段也至少消耗 5 W 的裝置。對於每個裝置，Phoenix 找出過去七個完整日中每一天最低的小時平均值，並顯示其中的中間值。它只使用至少有 20 小時紀錄的日子，並且需要三天這樣的紀錄。

其中有些裝置需要一直開著，例如冰箱或路由器。另一些可能處於待機狀態，可以用排程或智慧插座關掉。

## 備份 {#backups}

Phoenix 會讀取 Home Assistant 的備份設定和備份清單，包括網路共用資料夾或雲端中的備份。只包含應用程式的備份不算在內，例如 Home Assistant 更新應用程式前建立的備份。

如果備份過舊或沒有備份，該發現會說明自動備份是尚未設定、已關閉還是已停止執行，以及該怎麼做。當最新備份所在的位置無法存取時（例如網路磁碟離線），它也會告訴您。

如果自動備份有存放位置，請選擇 **{{label:health.backUpNow}}** 並核准請求。Phoenix 會依您的 Home Assistant 備份設定建立備份。

如果所有備份都留在 Home Assistant 伺服器上，另一個「{{label:health.severityLow}}」級發現會建議將它們存放在其他位置。Phoenix 看不到在 Home Assistant 之外產生的備份，例如 NAS 或虛擬機器快照。

Home Assistant 會先把每個備份寫入自己的磁碟，即使之後會把它複製到別處。如果最新的備份比可用磁碟空間還大，下一次備份就會失敗，您會看到一個「{{label:health.severityHigh}}」級發現。

如果自動備份依排程執行，但不包含您的歷史記錄或任何應用程式，每種情況都會有一項「{{label:health.severityLow}}」級發現。如果歷史記錄儲存在 Home Assistant 之外的資料庫中（例如 MariaDB），Phoenix 不會回報，因為 Home Assistant 無法備份它。

## {{label:health.sectionSystem}} {#host}

Phoenix 會讀取 System Monitor 整合過去一週的長期統計。它檢查記憶體使用率、處理器使用率、處理器溫度，以及記憶體、處理器或磁碟拖慢工作的時長。

System Monitor 的記憶體、處理器、負載、溫度和壓力感測器預設關閉，請開啟它們以啟用這些檢查。沒有這些統計時，Phoenix 會在健康檢查期間查看記憶體是否幾乎已滿，以及最近五分鐘內，記憶體或磁碟拖慢工作的時間是否至少佔 10%。

Phoenix 對下列每種狀況分別統計一週中的小時數。某種狀況累計達到至少 24 小時就會回報，處理器過熱則為 6 小時：

- 記憶體幾乎已滿：使用率達到 90% 或更高，或記憶體在一小時內至少有 10% 的時間讓所有工作停頓。如果 95% 或更高持續 24 小時，該發現的等級為{{label:health.severityHigh}}。
- 處理器繁忙：使用率達到 90% 或更高、15 分鐘負載達到核心數的兩倍或更高，或處理器有一半時間讓工作等待。
- 處理器過熱：80 °C 或更高，至少 6 小時。
- 磁碟緩慢：磁碟在一小時內至少有 10% 的時間讓所有工作停頓。

記憶體的發現會列出檢查期間使用記憶體最多的應用程式。處理器繁忙的發現會列出使用處理器最多的應用程式。

在 Home Assistant OS 上，如果系統磁碟是 eMMC 或 NVMe，Phoenix 還會檢查它已用掉多少額定壽命。達到 80% 或更高時，該發現的等級為{{label:health.severityMedium}}；達到 100% 時為{{label:health.severityHigh}}。

System Monitor 監視的其他磁碟（例如 `/media` 或 `/share`）也會檢查。使用率達到 90% 或更高時，該發現的等級為{{label:health.severityMedium}}；達到 95% 時為{{label:health.severityHigh}}。

Phoenix 會回報存放設定的磁碟空間不足。可用空間低於 10% 或 5 GB 時，發現的等級為{{label:health.severityMedium}}；低於 5% 或 2 GB 時為{{label:health.severityHigh}}。該發現會說明資料庫有多大，以及這個磁碟上的備份占用了多少空間。

如果 System Monitor 中這個磁碟的可用空間感測器已開啟，Phoenix 還會檢查該感測器最近 30 天的資料。如果依這個速度磁碟會在 60 天內寫滿，您會看到一個說明何時寫滿的發現。如果在 14 天內寫滿，等級為{{label:health.severityMedium}}。

如果透過 NUT 或 APC UPS Daemon 設定的 UPS 正在使用電池供電，或要求更換電池，Phoenix 會回報。

如果 System Monitor 統計某個行程開啟的檔案數，Phoenix 會回報在一週內持續增加的數量。

## {{label:health.sectionBatteries}} {#batteries}

Phoenix 不會將家用儲能電池回報為電量低，因為它每天都會放電。能源儀表板使用的電池，或帶有儲存電量感測器的電池，都算作家用儲能電池。同時回報儲存電量和位置的汽車，電量低時仍會有一項發現。

電池的圖表上有一條虛線，將電池的趨勢延伸到[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)中設定的電量。如果電池開始更快耗電，虛線只依最近一週的讀數繪製。

會充電再放電的電池沒有虛線。以大幅階梯方式回報的電池，只有在電量從未上升時才有虛線。

相關：[發現圖表](guide:topic.healthCharts#battery)

## {{label:health.sectionDevices}} {#offline-devices}

當裝置的所有實體無法使用的時間超過[{{label:health.setOfflineGrace}}](guide:window.settingsHealth#thresholds)時，Phoenix 會回報該裝置。帶電池的裝置回報得較少，因此時限是四倍。

如果集線器離線，它的發現還會列出透過它連線的離線裝置。如果某個整合的所有裝置都離線，您會看到該整合的一個發現。

離線裝置的發現會列出用到它的地方：已開啟的自動化、腳本、場景、群組、儀表板、整合、YAML 檔案和 Assist。如果沒有任何地方用到這個裝置，該發現的等級會降低一級。保障安全的裝置（例如煙霧警報器或門鎖）會保留原來的等級。

如果 Phoenix 無法讀取所有可能用到該裝置的地方，發現會說明無法判斷，並保留原來的等級。

有些實體不屬於任何裝置，例如 REST 或命令列感測器。Phoenix 會在這類實體無法使用達一週後回報它。它會略過輔助項目，因為輔助項目讀取的實體無法使用時，它自己通常也無法使用。

按鈕、事件、場景和手機在一切正常時也常常無法使用，因此 Phoenix 不會將它們回報為離線。

## {{label:health.sectionProblems}} {#reported-problems}

Phoenix 會回報正在偵測到煙霧、一氧化碳、瓦斯、水、拆動、不安全情況或其他問題的感測器。它也會回報卡住的門鎖、已觸發的警報面板、仍在鳴響的警報器，以及出錯的掃地機器人或割草機。

有些狀態感測器（例如網路儲存裝置的安全狀態）會列出自己的檢查項目。如果正在回報問題的感測器列出了未通過的檢查項目，發現會在 **{{label:health.evidenceFailingParts}}** 下顯示它們。

如果感測器回報的是不安全情況或其他問題，**{{label:health.sectionTodo}}** 會讓您去裝置本身的 App 或設定中查看，而不是去感測器附近尋找。

如果門鎖、捲簾、閥門、警報面板、掃地機器人或割草機的一次變化超過一小時還沒完成，就算作卡住。例如，它可能仍在開啟、關閉、上鎖、設防或返回充電座。

每個發現都會根據 Home Assistant 最多 14 天的歷史記錄說明該狀態持續了多久。Home Assistant 預設保留 10 天。如果該狀態或裝置的離線時間開始於歷史記錄之前，發現會寫「至少」這麼多天。

對於記錄器不記錄的實體，時間從它最近一次變化算起，而 Home Assistant 重新啟動會重設這個時間。

Phoenix 也會檢查護欄隱藏的裝置，但智慧體看不到它們的發現。

Phoenix 只在您開始掃描時檢查這些狀態，所以它不是警報系統。要在煙霧或漏水發生時立即得知，請使用自動化或警報。

相關：[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
