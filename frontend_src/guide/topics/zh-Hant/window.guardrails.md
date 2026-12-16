---
{ "id": "window.guardrails", "title": "{{label:workspace.guardrails}}", "parent": "workspace.guardrails", "order": 1, "keywords": ["護欄", "全域規則", "繼承", "允許", "確認", "唯讀", "隱藏"], "sectionKeywords": { "rules": ["繼承", "允許", "確認", "唯讀", "隱藏", "I A C R H"], "which-rule": ["最具體", "域", "分區", "整合", "裝置", "實體"], "group-by": ["篩選", "群組", "域", "分區", "整合"], "search": ["篩選"], "tree": ["列", "繼承自"], "unreadable": ["規則檔案", "修復"] }, "covers": ["frontend_src/views/GuardrailsView.tsx", "frontend_src/components/RuleSelector.tsx", "custom_components/phoenix_mcp/rules.py", "custom_components/phoenix_mcp/rules_gate.py", "custom_components/phoenix_mcp/stored_steps.py"] }
---
設定每個智慧體能對域、分區、整合、裝置或實體做什麼。每次變更都會立即儲存，並適用於每把存取金鑰，包括直通金鑰。

## 護欄 {#rules}

每一列有五個按鈕：

- **{{label:rules.modeInherit}}**：沒有自己的護欄。這一列沿用較不具體的護欄，如[哪條護欄適用](guide:#which-rule)所述。
- **{{label:rules.modeAllow}}**：智慧體可以變更它，即使較不具體的護欄更嚴格也一樣。智慧體能否存取它，仍由存取金鑰決定。
- **{{label:rules.modeConfirm}}**：對它下的命令會在[{{label:shell.tabApprovals}}](guide:workspace.approvals)中等待，直到您核准。刪除它、啟用或停用它，或變更其實體 ID，也會等待。變更實體的名稱、圖示或分類則不必等待。
- **{{label:rules.modeReadOnly}}**：智慧體可以讀取它，但不能變更它。
- **{{label:rules.modeHide}}**：智慧體看不到它，也不能變更它。它不會出現在搜尋或清單中，智慧體也無法讀取攝影機的影像。

再選一次目前啟用的按鈕，就會回到{{label:rules.modeInherit}}。拖曳跨越多列，可一次設定多列。

用鍵盤時，一列的按鈕算一個 Tab 停駐點。用方向鍵在按鈕間移動，按 Enter 或空白鍵設定目前所在的按鈕。

## 哪條護欄適用 {#which-rule}

實體沿用為它設定的最具體的護欄。Phoenix 依下列順序尋找，找到第一條護欄就停止：

1. 該實體。
2. 它的裝置，然後是該裝置所屬的主裝置。
3. 它的分區。沒有自己分區的實體使用其裝置的分區。
4. 提供它的整合。
5. 它的域，例如 light 或 lock。

每一層都沒有護欄的實體，一律允許。

Home Assistant 的「變更開關類別」輔助項目可以改變開關的類型。它可以變成燈、風扇、門鎖、捲簾、警報器或閥門，原來的開關仍會保留。如果新實體的護欄更嚴格，開關也會沿用它。如需例外，請為開關本身設定護欄。

會控制其他實體的實體，也受那些實體的護欄約束。例如，隱藏某個開關後，智慧體就不能使用會開啟它的模板風扇。這適用於：

- 群組，以及由開關轉換而成的實體
- 模板實體、通用恆溫器、通用恆濕器和通用媒體播放器
- 控制開關的 YAML 燈，以及 Flux 開關
- 會執行操作的 Wake on LAN 開關和 Panasonic Viera 電視
- Home Assistant 透過紅外線或無線電發射器實體控制的裝置

如果仍想讓智慧體使用其中某一項，請為它設定{{label:rules.modeAllow}}。這對群組或由開關轉換而成的實體無效，請改為變更其所控制對象的護欄。

智慧體啟動場景、腳本或自動化時，Phoenix 會檢查該項目本身的護欄，以及它的步驟所操作對象的護欄。這些步驟啟動的腳本和場景也會檢查。

其中任何一個設為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，Phoenix 就拒絕啟動。任何一個設為{{label:rules.modeConfirm}}，或 Phoenix 讀不到步驟時，啟動會等待您核准。

變更或刪除場景、腳本或自動化時，適用它本身的護欄。如果場景包含設為{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}的實體，Phoenix 也會拒絕變更或刪除該場景。

智慧體儲存腳本或自動化時，Phoenix 會以同樣的方式檢查這次變更在步驟中新增的內容。

如果目標是模板或 `all`，Home Assistant 要到操作執行時才確定目標，Phoenix 無法檢查。儲存新增或變更這類操作的腳本或自動化時，需要您的核准。智慧體之後啟動該腳本或自動化時，Phoenix 不會檢查這個目標。

由觸發或排程執行自動化時，沒有智慧體參與，因此護欄不適用。

智慧體儲存藍圖時，護欄同樣不適用。等到智慧體儲存或啟動以該藍圖建立的自動化或腳本時，Phoenix 才會檢查藍圖的步驟。編輯藍圖後，已在使用它的自動化會由自身的觸發執行新步驟，不經過這項檢查。若要審核每次編輯，請將[{{label:caps.cap_blueprint_write.label}}](guide:window.capabilities#blueprint-write)設為{{label:caps.modeConfirm}}。

例如，把「車庫」分區設為{{label:rules.modeConfirm}}，把車庫燈設為{{label:rules.modeAllow}}。這樣智慧體對車庫裡除了那盞燈以外的所有東西，都需要您的核准。

把實體或裝置移到另一個分區，可能會改變它的護欄。如果移動會讓實體得到較寬鬆的護欄，Phoenix 會對這次移動套用該實體目前的護欄。智慧體無法把燈移出{{label:rules.modeReadOnly}}分區，把燈移出{{label:rules.modeConfirm}}分區則需要您的核准。

如果您重新命名實體，它的護欄會跟著它。如果您刪除實體後以相同實體 ID 重新加入，它的護欄會套用到新的實體。如果它的 ID 變了，請重新設定護欄。[安全檢查](guide:topic.healthSecurity#checks)會回報不再適用於任何內容的護欄。

智慧體透過沒有實體的操作傳送通知時，例如手機的通知操作，適用 notify 域的護欄。

只要有任何護欄是{{label:rules.modeReadOnly}}或{{label:rules.modeHide}}，直通金鑰就無法建立分區、樓層、分類或類別。它也無法變更沒有實體的整合、裝置、分區或樓層，以及沒有任何東西使用的分類或類別。

Phoenix 會對照裝置的每個實體，把對裝置的變更視為整體來檢查，例如重新命名它或變更 Zigbee 設定。如果裝置沒有實體，對它的變更無法等待核准，所以除了{{label:rules.modeAllow}}以外，任何護欄下 Phoenix 都會拒絕。

## {{label:selectBy.menu}} {#group-by}

用 **{{label:selectBy.menu}}** 依域、分區或整合為清單分組。每個群組列設定該域、分區或整合的護欄，其裝置和實體列在下方。要只看一個群組，請在 **{{label:selectBy.menu}}** 旁的清單中選擇它。**{{label:selectBy.reset}}**會重新依域分組，並顯示所有群組。

依域分組時，裝置會出現在它有實體的每個域之下，只顯示該域的實體。沒有分區或整合的實體會列在 **{{label:rules.noArea}}** 或 **{{label:rules.noIntegration}}** 之下。這些群組沒有自己的護欄。

如果某個域、分區或整合設有護欄，但清單中沒有它的裝置或實體，它仍有自己的一列。用這一列變更或移除該護欄。

## 尋找項目 {#search}

在篩選框中輸入文字，依名稱或 ID 找出群組、裝置或實體。比對不分大小寫和重音，也忽略空格、句點、底線和連字號。篩選只改變顯示的內容。

## 清單 {#tree}

選擇群組或裝置，顯示其中的內容。每個名稱後的文字顯示適用於該列的護欄。沒有自己護欄的列會寫出護欄來自何處，例如：「確認」，繼承自域 lock。

同樣的列也可以從 Home Assistant 自己的頁面設定。請參閱[{{label:settings.injectLabel}}](guide:window.settingsGeneral#inject)。

## Phoenix 無法讀取護欄時 {#unreadable}

如果 Phoenix 無法讀取護欄檔案，它會在清單上方顯示橫幅，並在[{{label:attention.title}}](guide:window.attention)中列出一項。在您修復檔案之前，每個實體都會對智慧體保持隱藏，這段期間您也無法變更護欄。請查看 Home Assistant 日誌找出原因。要從沒有任何護欄重新開始，請使用[{{label:settings.wipeRulesLabel}}](guide:window.settingsSafety#wipe-rules)。

相關：[權限如何判定](guide:topic.permissionResolution)、[規則端點](guide:topic.adminApiRules)
