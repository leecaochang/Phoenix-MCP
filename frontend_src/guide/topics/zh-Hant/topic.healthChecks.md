---
{ "id": "topic.healthChecks", "title": "維護檢查", "parent": "workspace.health", "order": 10, "keywords": ["發現類型", "檢查"], "sectionKeywords": { "updates": ["版本資訊", "未讀取", "外部查詢", "OSV", "漏洞", "不相容變更", "破壞性更新", "修補版本"], "broken-references": ["失效的參照", "缺少的實體", "自訂卡片"], "control-paths": ["驅動來源", "自動化", "衝突", "相互抵銷"], "tidy-ups": ["整理", "沒有區域", "裝置類別", "未使用的輔助項目", "未使用的腳本"], "batteries": ["電池", "虛線", "耗電", "耗盡電量"] } }
---
大多數發現會說明哪裡出了問題以及如何修復。有關更新、失效的參照、控制路徑、整理和電池的發現，需要更多背景資訊，你才能據以處理。

## {{label:health.sectionUpdates}} {#updates}

設定了[決策帳戶](guide:window.settingsProviders#decision-provider)時，Phoenix 會讀取待處理更新的版本資訊，並把可能造成破壞的更新列為「{{label:health.severityHigh}}」。如果 Phoenix 無法讀取某個更新的版本資訊（例如{{label:health.sectionOutside}}關閉時的 Home Assistant Core），該發現會說明這一點。請在安裝更新前自行閱讀版本資訊。

開啟 [{{label:health.sectionOutside}}](guide:window.settingsHealth#sections) 後，Phoenix 會讀取 Home Assistant 網站上 Home Assistant Core 的版本資訊，並列出影響你使用的整合的不相容變更。如果找到任何不相容變更，該更新會列為「{{label:health.severityHigh}}」。你正在執行的版本的修補版本只包含錯誤修正，因此 Phoenix 不會為它列出不相容變更。

開啟{{label:health.sectionOutside}}後，Phoenix 還會檢查自訂整合所用的套件是否有已知漏洞，並指出修正它們的版本。

## {{label:health.sectionReferences}} {#broken-references}

如果自動化、儀表板卡片或其他任何東西指向已不存在的實體，該發現會列出缺少的實體。它也會列出仍存在的相似實體，若是儀表板，還會列出卡片路徑。如果有多個相似實體符合，或沒有任何一個符合，代理會詢問你要使用哪一個。

Phoenix 無法確定自訂卡片中的參照是否失效，因為自訂卡片的欄位不一定是實體 ID。

## {{label:health.sectionControl}} {#control-paths}

驅動同一實體的多個自動化相互抵銷或彼此重複時，會出現這個發現。它會列出驅動該實體的每個自動化，以及你自行執行時會驅動它的場景和腳本。

對於每一項，該發現會顯示它做什麼、何時執行，以及它經過的任何場景、腳本或目標。請在這些自動化、場景或腳本中修正問題。

## {{label:health.sectionTidy}} {#tidy-ups}

每個整理類發現都會寫明修復它的那一項變更。

如果裝置沒有區域，Home Assistant 會把它排除在區域命令、卡片和語音請求之外。代理會把它移到名稱所暗示的區域，或詢問你要使用哪個區域。

如果感測器有單位但沒有裝置類別，Home Assistant 就無法以其他單位顯示它的數值。代理會設定該單位允許的裝置類別之一，其他內容都不會變更。

你建立的輔助項目或腳本，在以下各項都成立時，算作未使用：

- 它已建立超過 30 天
- Home Assistant 中沒有任何東西參照它
- Assist 無法使用它
- 它在 [{{label:health.setAutomationIdle}}](guide:window.settingsHealth#thresholds) 設定的天數內沒有變更或執行

如果歷史記錄比這更短，Phoenix 會查看到歷史記錄所及之處，但至少需要一週的歷史記錄。

要移除未使用的輔助項目或腳本，請選擇 **{{label:health.removeOne}}** 並核准該請求。如果 Home Assistant 之外有東西在使用它，請改為選擇 **{{label:health.ignore}}**。

## {{label:health.sectionBatteries}} {#batteries}

如果電池開始更快耗電，其圖表上的虛線只依最近一週的讀數繪製。

會充電再放電的電池沒有虛線。以大幅階梯方式回報的電池，只有在電量從未上升時才有虛線。

相關：[{{label:health.detailsTitle}}](guide:window.healthDetails#evidence)
