---
{ "id": "topic.mesaRules", "title": "MESA 如何決定", "parent": "workspace.mesa", "order": 10, "keywords": ["MESA", "策略", "安全", "繼承", "優先順序"], "sectionKeywords": { "levels": ["繼承", "主裝置", "父裝置", "範圍"], "combining": ["最嚴格", "衝突", "放寬", "覆蓋"], "baseline": ["預設", "無策略", "內建", "部署預設設定"], "modes": ["建議", "強制執行", "關閉", "警告", "阻止"], "privacy": ["受限", "敏感", "拒絕存取"] } }
---
在存取金鑰允許之後，MESA 會檢查智慧體對裝置採取的每個操作。策略描述對其涵蓋範圍要有多謹慎。

MESA 是一項開放規範。Phoenix 內建了它的參考實作 mesa-core，你可以在 [GitHub](https://github.com/leecaochang/mesa-core) 上查看。

相關：[MESA 涵蓋和保留什麼](guide:topic.mesaCoverage)

## 層級 {#levels}

策略按以下層級涵蓋對象。智慧體對實體執行操作時，MESA 會收集所有涵蓋它的策略，最具體的在前：

- **{{label:mesa.scopeLabelEntity}}**：實體本身。
- **{{label:mesa.scopeLabelDevice}}**：實體所屬的裝置，包括該裝置之後取得的實體。它也涵蓋該裝置在 Home Assistant 中被停用的實體。
- **{{label:mesa.scopeLabelParentDevice}}**：對於屬於更大裝置一部分的裝置，使用更大裝置的策略。裝置連線所經過的集線器不算。
- **{{label:mesa.scopeLabelArea}}**：實體所在的分區，否則是其裝置所在的分區。
- **{{label:mesa.scopeLabelIntegration}}**：建立該實體的整合，例如 hue。
- **{{label:mesa.scopeLabelDomain}}**：同一類型的所有實體，例如所有門鎖。

在{{label:workspace.profileEditor}}中為這些層級新增策略。對於{{label:mesa.scopeLabelParentDevice}}，請改為給較大的裝置新增{{label:mesa.scopeLabelDevice}}策略，它的組成部分會沿用該策略。

## 策略如何組合 {#combining}

MESA 依欄位組合策略，而不是依策略整體組合。

- {{label:mesa.fieldControlMode}}：任一層級設定的最嚴格模式勝出。除非透過實體覆蓋，具體策略不能放寬更廣泛的策略。如果門鎖域為{{label:mesa.modeProhibited}}，設為{{label:mesa.modeAutonomous}}的門鎖仍為{{label:mesa.modeProhibited}}。
- {{label:mesa.fieldPrivacyLevel}}：最嚴格的層級勝出，方式相同。
- {{label:mesa.fieldTriggersAutomations}}：只要任一層級設為{{label:mesa.trigLikely}}，就以它為準，只有匯入的實體覆蓋可以解除。否則最具體的層級勝出。
- 其他所有項目：最具體的層級勝出。

對於{{label:mesa.fieldTriggersAutomations}}和其他所有項目，先看值由誰設定。由人或裝置製造商寫入的值，或經人確認的值，優先於未經確認的值，例如 AI 的推測。

放寬控制模式的唯一方式是附書面原因的實體覆蓋，它可以將{{label:mesa.modeConfirm}}改為{{label:mesa.modeAutonomous}}，但絕不會放寬{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}。{{label:workspace.profileEditor}}無法設定它。它只能透過匯入出現。

相關：[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)

## 內建基線 {#baseline}

沒有任何策略涵蓋的實體會遵循內建基線：燈為{{label:mesa.modeAutonomous}}，門鎖和警報控制面板為{{label:mesa.modeProhibited}}，其他所有為{{label:mesa.modeConfirm}}。

策略會改變這一點：

- 設定控制模式的策略會替換基線，即使更寬鬆。門鎖上的{{label:mesa.modeConfirm}}策略會讓門鎖變為{{label:mesa.modeConfirm}}，而不是{{label:mesa.modeProhibited}}。
- 只有實體、裝置或域策略可以放寬{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}基線。分區、主裝置或整合策略只能讓它更嚴格，因此{{label:mesa.modeAutonomous}}分區中的門鎖仍為{{label:mesa.modeProhibited}}。
- 未設定控制模式的策略會保留基線，但原本{{label:mesa.modeAutonomous}}的都會變為{{label:mesa.modeConfirm}}。燈上的僅標籤策略會讓該燈需要確認。

因此，針對門鎖的{{label:mesa.modeAutonomous}}域策略會讓每把門鎖變為{{label:mesa.modeAutonomous}}，除非有更嚴格的策略涵蓋它。在依賴某個策略之前，請在[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)中檢查它的效果。

部署預設設定可以為沒有策略的實體替換內建基線。它們來自匯入的存檔。{{label:workspace.profileEditor}}無法編輯它們。

## 整合自帶的策略 {#integration-profiles}

自訂整合可以在其資料夾中附帶自己的策略，即 `mesa_profile.json` 檔案。Phoenix MCP 每次啟動時都會把該檔案新增為這個整合的策略，不會先詢問你。

這樣的策略可以放寬基線，但{{label:mesa.modeProhibited}}或{{label:mesa.modeReadOnly}}基線除外。例如，如果某個整合的檔案設定了{{label:mesa.modeAutonomous}}，它的開關會變為{{label:mesa.modeAutonomous}}，但它的門鎖仍為{{label:mesa.modeProhibited}}。在[{{label:mesa.effectiveResolution}}](guide:window.mesaEditor#effective-resolution)中，這些值的{{label:mesa.colOrigin}}顯示為 {{label:mesa.originDeveloper}}。

若要覆寫它，請為該整合儲存你自己的策略。之後 Phoenix MCP 會保留你的策略，並略過該整合的檔案。

## 操作違反規則時會發生什麼 {#modes}

MESA 的行為取決於[{{label:workspace.safety}}](guide:window.settingsSafety#mesa-mode)中的 **{{label:settings.mesaModeLabel}}**，以及策略自身的 **{{label:mesa.fieldEnforcement}}**。

- **{{label:settings.mesaModeOff}}**：MESA 允許一切。
- **{{label:settings.mesaModeAdvisory}}**（預設）：{{label:mesa.modeProhibited}}操作和違反的限制只會警告智慧體，{{label:mesa.modeConfirm}}操作無需核准即可執行。{{label:mesa.modeReadOnly}}實體和隱私拒絕存取仍會阻止。
- **{{label:settings.mesaModeEnforced}}**：MESA 會阻止{{label:mesa.modeProhibited}}和{{label:mesa.modeReadOnly}}操作以及違反的限制。{{label:mesa.modeConfirm}}操作會等待你的核准。

相關：[核准如何運作](guide:topic.approvalLifecycle)

設為{{label:mesa.modeEnforced}}的策略，在設定為{{label:settings.mesaModeAdvisory}}時仍會強制執行，但設定為{{label:settings.mesaModeOff}}時不會。

當一個操作針對多個實體時，MESA 會去掉被阻止的實體，操作在其餘實體上執行。警告或阻止會連同原因一起告知智慧體。

群組的情況不同。如果 MESA 阻止了其中一個成員，就會阻止整個群組；如果某個成員需要確認，整個群組都會等待你的核准。Switch as X 實體也一樣，透過它背後的開關判斷。

## 隱私 {#privacy}

如果{{label:mesa.modeAutonomous}}實體的隱私級別是{{label:mesa.privRestricted}}，MESA 會把它視為{{label:mesa.modeConfirm}}。人員始終至少為{{label:mesa.privSensitive}}。

匯入的策略還可以拒絕對某些角色的存取。在除{{label:settings.mesaModeOff}}之外的每種模式下，這種拒絕存取都會阻止操作，也會阻止讀取攝影機和影像實體的圖片。
