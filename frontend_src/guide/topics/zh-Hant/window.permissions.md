---
{ "id": "window.permissions", "title": "{{label:accessKeys.permissionsTree}}", "parent": "workspace.accessKeys", "order": 4, "keywords": ["實體", "裝置", "域", "授權", "範圍"], "sectionKeywords": { "states": ["讀取", "寫入", "拒絕存取", "N R W D"], "select-by": ["分區", "分類", "整合", "房間"], "hints": ["實體提示", "備註"], "clear-all": ["重設權限"], "pass-through": ["限定範圍模式"], "guardrails": ["徽章", "確認", "唯讀", "隱藏"] } }
---
決定金鑰可以存取哪些裝置和實體，以及它只能讀取還是也可以控制。除非建立時就設為直通金鑰，否則新金鑰在您在權限樹中授予內容之前，無法存取任何東西。

## 設定存取權限 {#states}

每一列有四個按鈕：

- **{{label:perms.letterGrey}}**：沒有自己的設定。該列沿用上一層。
- **{{label:perms.letterYellow}}**：唯讀。
- **{{label:perms.letterGreen}}**：讀取並控制。
- **{{label:perms.letterRed}}**：拒絕存取。它會覆蓋其上和其下的所有授權。

每次變更都會立即儲存。再次選擇目前啟用的按鈕，可回到 {{label:perms.letterGrey}}。在多列上拖曳，可一次設定多項。

使用鍵盤時，每一列的四個按鈕只佔一個 Tab 位置。用方向鍵在 {{label:perms.letterGrey}}、{{label:perms.letterYellow}}、{{label:perms.letterGreen}} 和 {{label:perms.letterRed}} 之間移動，然後按 Enter 或空格設定目前所在的按鈕。僅移動不會變更任何內容。

每個名稱後的文字會顯示結果：{{label:perms.stateWrite}}、{{label:perms.stateRead}}、{{label:perms.stateDeny}}、{{label:perms.stateNoAccess}}或{{label:perms.stateNotFound}}。

無論您如何設定，{{label:personas.home_companion.label}} 金鑰都只能存取家用裝置。二元感測器、天氣、行事曆、太陽，以及溫度、濕度、光照、功率、電能和電池感測器，即使設為 {{label:perms.letterGreen}} 也顯示{{label:perms.stateRead}}。其他感測器和其他類型的裝置顯示{{label:perms.stateNoAccess}}。參見[{{label:personas.home_companion.label}}](guide:window.persona#home-companion)。

相關：[權限如何判定](guide:topic.permissionResolution)

## 權限樹 {#tree}

域位於頂端，其裝置和實體在下方。沒有裝置的實體會歸在 **{{label:perms.deviceless}}** 下，由部件組成的裝置會將它們巢狀顯示在下面。

對域或裝置的授權也會涵蓋之後新增給它的實體。{{label:perms.dynamicBadge}}徽章標記這類授權。「!」標記的是 {{label:perms.letterGreen}} 影響範圍比看起來更大的域，例如 homeassistant、backup、automation、script 和 scene。

標記為「{{label:perms.missingBadge}}」的列，是對不在 Home Assistant 已啟用實體清單中的實體的授權。權限樹末尾的「{{label:perms.unmatchedDevicesTitle}}」列出對沒有已啟用實體的裝置（例如已移除的裝置）的授權；把它們設為 {{label:perms.letterGrey}} 即可移除。

實體、裝置、分區或分類變更時，權限樹會自行更新。

## 尋找內容 {#search}

在篩選框中輸入，可依名稱或 ID 尋找域、裝置或實體。比對會忽略大小寫和重音符號，也會忽略空格、點、底線和連字號。

## {{label:selectBy.menu}} {#select-by}

把權限樹縮小到一個分區、分類或整合。它只改變您看到的內容；絕不會授予任何權限。選擇 **{{label:selectBy.reset}}** 可再次顯示所有內容。

## 實體提示 {#hints}

提示會告訴智慧體某個實體的情況，例如它是哪盞燈。**{{label:perms.addHint}}** 會出現在設為 {{label:perms.letterYellow}}、{{label:perms.letterGreen}} 或 {{label:perms.letterRed}} 的實體上。如果實體已有提示，按鈕會是 **{{label:perms.editHint}}**，即使它設為 {{label:perms.letterGrey}}。

選擇提示是僅用於此金鑰還是用於所有金鑰，輸入最多 200 個字元，然後選擇 **{{label:common.save}}**。儲存空文字會移除提示。金鑰自己的提示優先於適用於所有金鑰的提示。

提示只是建議，絕不授予存取權限。智慧體及其模型提供者會收到它們，因此絕不要在提示中填寫機密。把實體設回 {{label:perms.letterGrey}} 會保留它的提示，因此仍能存取該實體的智慧體還是會收到提示。

## 護欄 {#guardrails}

域、裝置或實體名稱後面的小徽章顯示適用於它的護欄，可能是它自己的，也可能是繼承的。處於{{label:rules.modeAllow}}的列不顯示徽章。護欄適用於每個金鑰，無論此樹允許什麼。

相關：[{{label:workspace.guardrails}}](guide:window.guardrails)

## {{label:workspace.clearAllPermissions}} {#clear-all}

在您確認後，移除此金鑰的所有授權，使金鑰失去對所有實體的存取權限。它還會刪除此金鑰自己的提示；適用於所有金鑰的提示會保留。此操作無法復原。

## 直通金鑰 {#pass-through}

直通金鑰不使用權限樹。**{{label:accessKeys.switchToScoped}}** 會立即為它重新啟用權限樹。

相關：[直通模式會開放什麼](guide:topic.passThrough)
