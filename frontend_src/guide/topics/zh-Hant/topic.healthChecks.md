---
{"id": "topic.healthChecks", "title": "維護檢查", "parent": "workspace.health", "order": 10, "keywords": ["發現類型", "檢查"], "sectionKeywords": {"integration-failed": ["設定失敗", "未載入", "重新安裝", "檔案遺失"], "host": ["記憶體", "處理器", "CPU", "溫度", "System Monitor", "交換空間", "磁碟壽命", "eMMC", "NVMe"], "backups": ["備份", "自動備份", "網路共用資料夾", "Home Assistant Cloud", "快照"], "updates": ["版本資訊", "未讀取", "外部查詢", "OSV", "漏洞", "不相容變更", "破壞性更新", "修補版本", "已移除存放庫", "HACS"], "broken-references": ["失效的參照", "缺少的實體", "自訂卡片", "群組", "移除缺少的成員"], "control-paths": ["原因", "自動化", "衝突", "相互抵銷", "控制路徑", "重複"], "ha-repairs": ["國家", "貨幣", "單位系統", "英制"] , "tidy-ups": ["整理", "沒有區域", "沒有實體", "空裝置", "裝置類別", "未使用的輔助項目", "未使用的腳本", "主題"], "automations": ["自動化", "觸發條件", "條件", "日落", "排程"], "batteries": ["電池", "虛線", "耗電", "耗盡電量"], "slow-start": ["啟動時間", "啟動緩慢", "設定時間", "重新啟動"], "database": ["資料庫", "Recorder", "資料庫大小", "儲存空間", "列", "停止記錄", "排除"], "reported-problems": ["問題感測器", "煙霧", "一氧化碳", "瓦斯", "漏水", "水", "拆動", "卡住", "門鎖", "警報", "警報器", "掃地機", "割草機", "開啟", "關閉"]}}
---
大多數發現會說明哪裡出了問題以及如何修復。本頁中的發現需要更多背景資訊，你才能據以處理。

## {{label:health.sectionUpdates}} {#updates}

掃描時，無論是否設定了決策帳戶，Phoenix 都會向 Home Assistant 取得最多 20 個待處理更新的版本資訊。Home Assistant 可能會從更新的來源（例如 GitHub）下載這些資訊。

設定了[決策帳戶](guide:window.settingsProviders#decision-provider)時，Phoenix 會把版本資訊傳送給它，並把可能造成破壞的更新列為「{{label:health.severityHigh}}」。如果 Phoenix 無法讀取某個更新的版本資訊（例如{{label:health.sectionOutside}}關閉時的 Home Assistant Core），該發現會說明這一點。請在安裝更新前自行閱讀版本資訊。

開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) 後，Phoenix 會讀取 Home Assistant 網站上 Home Assistant Core 的版本資訊，並列出影響你使用的整合的不相容變更。如果找到任何不相容變更，該更新會列為「{{label:health.severityHigh}}」。你正在執行的版本的修補版本只包含錯誤修正，因此 Phoenix 不會為它列出不相容變更。

開啟{{label:health.sectionOutside}}後，Phoenix 還會檢查自訂整合所用的套件是否有已知漏洞，並指出修正它們的版本。

如果其中某個套件是已知的惡意軟體，該發現的等級為{{label:health.severityHigh}}，並把惡意軟體公告列在最前面。更新該套件沒有用。請依照發現中的步驟操作，最後一步是變更 Home Assistant 保存的密碼和權杖。

同樣的外部查詢還會對照 HACS 已移除存放庫清單，檢查你手動安裝的自訂整合。Marketplace 已經會檢查它自己安裝的內容。Phoenix 透過資訊清單中的 GitHub 連結找到每個整合的存放庫。如果某個整合沒有 GitHub 連結，掃描會把它列為{{label:health.coverageNotCheckedLabel}}。

## {{label:health.sectionRepairs}} {#ha-repairs}

Phoenix 會列出 Home Assistant 在**設定**中顯示的修復項，措辭與之相同。

在 [Phoenix MCP Pro](guide:topic.pro) 中，其中三項有會等待你核准的修復：

- 未設定國家：**{{label:health.setCountry}}** 會根據你的時區填入國家。
- 貨幣已停用：**{{label:health.setCurrency}}** 會改用你所在國家的貨幣。
- `configuration.yaml` 中的英制單位系統：**{{label:health.useUsCustomary}}** 會取代它。Home Assistant 已經把英制轉換為美國慣用單位，所以你看到的內容不會變化。

只有在有一個明確的值時，Pro 才會修復這些項目。如果時區是 UTC 之類，或所在國家有多種貨幣，請自行變更設定。

## {{label:health.sectionReferences}} {#broken-references}

如果自動化、儀表板卡片或其他任何東西指向已不存在的實體，該發現會列出缺少的實體。若是儀表板，它還會顯示每個實體所在的位置：檢視、區段、卡片以及卡片中的項目。

對於每個缺少的實體，[審核](guide:topic.healthReview)會建議現在發揮相同作用的實體，或說明無法確定。它在 ID 與舊 ID 有相同詞語的同類或相關類型的實體中選擇，例如為 `switch.garden_pump` 選出 `switch.garden_pump_zb`。

如果 Phoenix 無法讀取健康模型的審核結果，則改由決策帳戶選出實體，但僅限最嚴重的 30 個發現。

沒有審核時，該發現只會建議保留舊 ID 中每個詞、只多出 `zb` 或數字之類詞語的實體。如果有多個符合，或沒有任何一個符合，代理會詢問你要使用哪一個。

Phoenix 無法確定自訂卡片中的參照是否失效，因為自訂卡片的欄位不一定是實體 ID。

### YAML 修復 {{pro}} {#yaml-repairs}

**{{label:health.removeMissingMembers}}** 還能修復寫在 YAML 中的群組。你核准後，Phoenix 會從該群組中移除缺少的實體，並重新載入群組。Pro 還能修復 `configuration.yaml` 所包含檔案中的自動化、腳本或場景裡失效的參照。

## {{label:health.sectionControl}} {#control-paths}

[審閱](guide:topic.healthReview#automations)發現同一裝置上的多個自動化相互抵銷，或在同一時間彼此重複時，會出現這個發現。它會讀取這些自動化驅動每個裝置的方式：直接控制、透過場景或腳本，或依區域、樓層、標籤或裝置。

例如一個自動化在日落時開燈、另一個在日落時關同一盞燈，它們就屬於衝突。一個時間開、另一個時間關屬於正常。

你自己從儀表板或用語音執行的場景和腳本也會計入。如果某個自動化在不久後反覆撤銷其中之一，例如每隔幾分鐘或有人移動時，就屬於衝突。在固定就寢時間關閉裝置的自動化則不算。

在 {{label:health.evidenceDrivers}} 下，這個發現會列出相關的自動化、場景和腳本。

審閱會說明每一項做什麼、何時執行。選擇一個名稱即可在 Home Assistant 中開啟它，並在那裡修正問題。

## {{label:health.sectionTidy}} {#tidy-ups}

每個整理類發現都會寫明修復它的那一項變更。

如果裝置沒有區域，Home Assistant 會把它排除在區域命令、卡片和語音請求之外。代理會把它移到名稱所暗示的區域，或詢問你要使用哪個區域。

如果裝置沒有任何實體（連已停用的實體也沒有），它在 Home Assistant 中就不起作用。這通常是移除或重新配對裝置後留下的。Phoenix 會略過集線器、帶有子裝置的裝置，以及整合未在執行的裝置。如果該裝置的整合可以移除裝置，請選擇 **{{label:health.removeOne}}** 並核准請求。

如果適用於該裝置的護欄不是{{label:rules.modeAllow}}，請改為在 Home Assistant 中移除裝置。沒有實體的裝置無法等待你的核准，因此護欄會拒絕移除。

如果感測器有單位但沒有裝置類別，Home Assistant 就無法以其他單位顯示它的數值。代理會設定該單位允許的裝置類別之一，其他內容都不會變更。

你建立的輔助項目或腳本，在以下各項都成立時，算作未使用：

- 它已建立超過 30 天
- Home Assistant 中沒有任何東西參照它
- Assist 無法使用它
- 它在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 設定的天數內沒有變更或執行

如果歷史記錄比這更短，Phoenix 會查看到歷史記錄所及之處，但至少需要一週的歷史記錄。

要移除未使用的輔助項目或腳本，請選擇 **{{label:health.removeOne}}** 並核准該請求。如果 Home Assistant 之外有東西在使用它，請改為選擇 **{{label:health.ignore}}**。

如果預設主題或預設深色主題已不存在，Home Assistant 會改用內建的主題。你核准後，**{{label:health.useDefaultTheme}}** 會把 Home Assistant 的主題設為預設主題，或清除深色主題設定。

## {{label:health.sectionAutomations}} {#automations}

如果自動化在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 所設的天數內都沒有執行，只有當它的觸發條件無法解釋這一點時才會回報。

如果每個觸發條件都是正常運作且仍在回報的感測器，自動化只是在等待，Phoenix 不會回報它。很少打開的門上的門磁就是一個例子。

Home Assistant 只有在條件符合時才會把自動化標記為已觸發。因此，如果觸發條件依排程執行（例如日落或固定時間），而條件每次都讓自動化停下，這個自動化也是在等待。在日落時檢查門是否開著的自動化就是一個例子。

如果某個觸發感測器無法使用，自動化就無法執行，該發現會指出這個感測器。

如果自動化失敗是因為它執行的腳本失敗，發現會指出該腳本，並連結到腳本自己的發現。請修復腳本，而不是自動化。在其中任一發現上選擇 **{{label:health.toolAsk}}**，健康檢查智慧體都可以為該腳本提出修復。

## 無法啟動的整合 {#integration-failed}

Phoenix 會回報無法完成設定的整合。大多數會提供一個修復，在你核准後重新載入該整合。對於需要你重新登入的整合，發現會請你在 Home Assistant 中重新登入。

如果 Home Assistant 找不到或無法讀取整合的檔案，重新載入無濟於事。在 [Phoenix MCP Pro](guide:topic.pro) 中，**{{label:health.reinstallIntegration}}** 會重新下載已安裝的版本，但只適用於由 Marketplace 安裝的整合。選擇它並核准該修復。隨後{{label:agentchat.title}}會提供一次重新啟動。Home Assistant 重新啟動時會載入重新安裝的檔案。

## 啟動緩慢 {#slow-start}

Home Assistant 啟動時，會為每個整合的設定計時。如果某個整合自身的設定用了 20 秒或更久（不計等待其他整合的時間），Phoenix 會回報它。Phoenix 最多回報五個整合，最慢的在前；發現評為{{label:health.severityLow}}，達到 60 秒或更久則為{{label:health.severityMedium}}。

發現會寫明用時最長的整合條目。如果是自訂整合，還會寫明該整合的版本。如果該整合記錄了警告或錯誤，發現會包含這些日誌，以便審查說明它為什麼慢。

## {{label:health.sectionDatabase}} {#database}

如果某個實體每天向 Home Assistant 的資料庫寫入 1,000 列或更多（按[{{label:health.setDatabaseWindow}}](guide:window.settingsHealth#thresholds)內的日平均值計算），Phoenix 會回報它。

在 Home Assistant 2026.12 或更新版本中，如果某個實體的歷史紀錄佔用 50 MB 或更多，且至少佔資料庫的 5%，Phoenix 還會給出大小方面的發現。大小發現評為{{label:health.severityLow}}，達到 20% 或更多則為{{label:health.severityMedium}}。

要修復這兩種發現，請讓 Recorder 不再記錄該實體。在 [Phoenix MCP Pro](guide:topic.pro) 中，你核准後，**{{label:health.stopRecording}}** 會把該實體加入 Recorder 的排除實體，Home Assistant 重新啟動後便停止記錄。

Phoenix 還會在 Home Assistant 預設的 SQLite 資料庫超過 1,000 MB 加上每個實體 2.5 MB 時報告它。該發現會顯示 Recorder 保留多少天的歷史記錄。

在 [Phoenix MCP Pro](guide:topic.pro) 中，你核准後，**{{label:health.shortenHistory}}** 會把它設回 10 天。只有當 YAML 設定的天數超過 Home Assistant 預設的 10 天時才會提供此修復。Home Assistant 重新啟動後，會在第一次每晚清理時刪除較早的歷史記錄。

掃描請求時，Home Assistant 會測量每個實體佔用的空間，並將這些大小保留一小時。如果這些大小沒能及時得出，該次掃描沒有大小方面的發現。這一小時內的下一次掃描會使用它們。

在 MySQL 和 MariaDB 上，大小是近似值。如果資料庫無法回報資料表大小，Phoenix 不會給出大小方面的發現。

## 備份 {#backups}

Phoenix 會讀取 Home Assistant 的備份設定和備份清單，包括網路共用資料夾或雲端中的備份。

如果備份過舊或沒有備份，該發現會說明自動備份是尚未設定、已關閉還是已停止執行，以及該怎麼做。當最新備份所在的位置無法存取時（例如網路磁碟離線），它也會告訴你。

如果所有備份都留在 Home Assistant 伺服器上，另一個「低」級發現會建議將它們存放在其他位置。Phoenix 看不到在 Home Assistant 之外產生的備份，例如 NAS 或虛擬機器快照。

## {{label:health.sectionSystem}} {#host}

Phoenix 會讀取 System Monitor 整合過去一週的長期統計。它檢查記憶體使用率、處理器使用率、處理器溫度，以及記憶體、處理器或磁碟拖慢工作的時長。

System Monitor 的記憶體、處理器、負載、溫度和壓力感測器預設關閉，請開啟它們以啟用這些檢查。沒有這些統計時，Phoenix 只檢查檢查期間記憶體是否幾乎已滿。

Phoenix 對每個條件分別統計一週中的小時數。某個條件累計達到至少 24 小時就會回報，處理器過熱則為 6 小時：

- 記憶體幾乎已滿：使用率達到 90% 或更高，或記憶體讓所有工作停頓至少一小時的 10%。如果 95% 或更高持續 24 小時，該發現的等級為{{label:health.severityHigh}}。
- 處理器繁忙：使用率達到 90% 或更高、15 分鐘負載達到核心數的兩倍或更高，或處理器有一半時間讓工作等待。
- 處理器過熱：80 °C 或更高，至少 6 小時。
- 磁碟緩慢：磁碟讓所有工作停頓至少一小時的 10%。

記憶體或處理器的發現還會列出檢查時使用記憶體最多的應用程式。

在 Home Assistant OS 上，如果系統磁碟是 eMMC 或 NVMe，Phoenix 還會檢查它已用掉多少額定壽命。達到 80% 或更高時，該發現的等級為{{label:health.severityMedium}}；達到 100% 時為{{label:health.severityHigh}}。

System Monitor 監視的其他磁碟（例如 `/media` 或 `/share`）也會檢查。使用率達到 90% 或更高時，該發現的等級為{{label:health.severityMedium}}；達到 95% 時為{{label:health.severityHigh}}。

如果透過 NUT 或 APC UPS Daemon 設定的 UPS 正在使用電池供電，或要求更換電池，Phoenix 會回報。

如果 System Monitor 統計某個行程開啟的檔案數，Phoenix 會回報在一週內持續增加的數量。

## {{label:health.sectionBatteries}} {#batteries}

電池的圖表上有一條虛線，將電池的趨勢延伸到[{{label:health.setBatteryEmpty}}](guide:window.settingsHealth#thresholds)中設定的電量。如果電池開始更快耗電，虛線只依最近一週的讀數繪製。

會充電再放電的電池沒有虛線。以大幅階梯方式回報的電池，只有在電量從未上升時才有虛線。

## {{label:health.sectionProblems}} {#reported-problems}

Phoenix 會回報正在偵測到煙霧、一氧化碳、瓦斯、水、拆動、不安全情況或其他問題的感測器。它也會回報卡住的門鎖、已觸發的警報面板、仍在鳴響的警報器，以及出錯的掃地機或割草機。

有些狀態感測器（例如網路儲存裝置的安全狀態）會列出自己的檢查項目。如果正在回報問題的感測器列出了未通過的檢查項目，發現會在 **{{label:health.evidenceFailingParts}}** 下顯示它們。

如果感測器回報的是不安全情況或其他問題，**{{label:health.sectionTodo}}** 會讓你去裝置本身的 App 或設定中查看，而不是去感測器附近查找。

如果門鎖、窗簾、閥門、警報面板、掃地機或割草機的一次變化超過一小時還沒完成，就算作卡住。例如，它可能仍在開啟、關閉、上鎖、設防或返回充電座。

每個發現都會根據 Home Assistant 的歷史記錄說明該狀態持續了多久。對於 Recorder 不記錄的實體，時間從它最近一次變化算起，而 Home Assistant 重新啟動會重設這個時間。

Phoenix 也會檢查護欄隱藏的裝置，但智慧體看不到它們的發現。

Phoenix 只在你開始掃描時檢查這些狀態，所以它不是警報系統。要在煙霧或漏水發生時立即得知，請使用自動化或警報。

相關：[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
