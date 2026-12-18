---
{ "id": "window.review", "title": "{{label:workspace.review}}", "parent": "workspace.approvals", "order": 2, "keywords": ["差異", "比較", "決定"], "sectionKeywords": { "health-plan": ["計畫", "健康檢查", "多項修復"], "value": ["密碼", "機密", "輸入值"], "reject": ["原因", "拒絕請求"], "change": ["變更前", "變更後", "預覽", "程式碼編輯器", "並排", "使用方", "關聯", "刪除"] } }
---
準確顯示所選請求會變更什麼，並讓您做出決定。已決定的請求會保留在{{label:workspace.review}}中，並顯示其結果。

## 剩餘時間 {#context}

標題上方顯示提出請求的存取金鑰。標題下方的方塊顯示請求的狀態；對於待處理請求，還顯示過期前的剩餘時間以及核准後會發生什麼。請求處理後，方塊中說明請求的結果。

已過期的請求無法核准，因此只提供 **{{label:approvals.rejectExpired}}**，它會把請求以已過期狀態關閉。Phoenix 也會在五分鐘內自行關閉該請求。

## {{label:approvals.approve}} {#approve}

立即執行請求，不再詢問。Phoenix 會先檢查它是否仍被允許：金鑰以及請求背後的登入必須仍然有效，其能力不能設為{{label:caps.modeDeny}}，緊急停止開關必須關閉。如果某項檢查未通過，請求會在未執行的情況下關閉。

如果操作失敗，請求會以失敗結束，您也無法再次核准它。如果您仍然想要該變更，請讓智慧體重試。

對裝置的操作無法復原。若要復原大多數設定變更，請從[{{label:shell.tabChanges}}](guide:topic.configurationHistory#restore)還原較早的版本。

相關：[您核准後會發生什麼](guide:topic.approvalLifecycle#approve)

### 需要輸入值的請求 {{pro}} {#value}

有些請求需要一個智慧體永遠看不到的值，例如密碼。在框中輸入它，然後選擇 **{{label:approvals.approve}}**。Phoenix 不會保留這個值，因此新的請求會再次要求輸入。

需要輸入值的請求只能在此視窗中單獨核准。您不能把它加入批次操作，也不能從 [{{label:agentchat.title}}](guide:window.agentChat#approvals) 核准它。

## {{label:approvals.reject}} {#reject}

請智慧體修改請求，或拒絕它。{{label:approvals.approve}}和{{label:approvals.reject}}按鈕的位置會開啟一個訊息框。

- 要修改時，輸入您想改什麼，然後選擇 **{{label:approvals.modify}}**。智慧體會讀取您的訊息並重新提議。您要求修改的請求隨後顯示為 {{label:approvals.statusModification}}。
- 要拒絕時，讓方塊保持空白，然後選擇 **{{label:approvals.confirmReject}}**。Phoenix 會讓智慧體詢問您如何繼續。

無論修改還是拒絕，請求都不會執行。在方塊中按 Enter 與選擇 **{{label:approvals.modify}}** 或 **{{label:approvals.confirmReject}}** 效果相同。要退出，請選擇 **{{label:common.cancel}}**。對於已過期的請求，按鈕為 **{{label:approvals.rejectExpired}}**，會立即關閉該請求。

如果智慧體在同一則{{label:agentchat.title}}回覆中重新提議，此視窗會顯示新請求。為此需要開啟著{{label:shell.tabApprovals}}，並將{{label:approvals.show}}設為{{label:approvals.tabPending}}或{{label:approvals.scopeAll}}。如果您先選取了其他請求，此視窗會停留在該請求上。

## 健康檢查計畫 {#health-plan}

當健康檢查智慧體在一次回答中提出多項修復時，{{label:workspace.review}}在左側顯示所選的修復，在右側顯示整個計畫。拖曳分隔線，可以給任一側更多空間。視窗較窄時，計畫顯示在修復下方。

關閉不需要的修復旁邊的開關，然後選擇計畫頂部的 **{{label:approvals.planApproveName}}**。保持開啟的修復會逐一執行，其中一項失敗不會阻止其餘各項。已關閉的修復會以「{{label:approvals.planLeftOut}}」為理由被拒絕。

有些修復從不加入計畫，例如韌體更新或重新啟動。每一項都作為單獨的請求等待。

## 變更 {#change}

變更的顯示方式取決於請求做什麼：

- 設定和 YAML：{{label:common.before}} 和 {{label:common.after}} 並排顯示。在 **{{label:changes.lineViewShort}}** 和 **{{label:changes.codeEditorShort}}** 之間切換，或把兩側上下堆疊。在 Pro 中，{{label:common.after}}還會顯示 YAML 變更新載入的每個檔案。
- 儀表板、卡片和能源儀表板：**{{label:common.diff}}** 或 **{{label:common.preview}}**。**{{label:common.preview}}** 會以您的權限執行卡片，但您無法點選卡片。請求會以您上次選擇的檢視開啟，首次為 **{{label:common.preview}}**。
- 變更一張卡片，即使它在其他卡片的深處：**{{label:common.preview}}** 會繪製整張外層卡片，並提供 **{{label:common.before}}** 和 **{{label:common.after}}**。
- 變更多張卡片：在一排按鈕中選擇要查看的卡片。如果預覽遺漏了任何變更，會有說明提示，**{{label:common.diff}}** 會顯示這些變更。
- 對裝置的操作：操作、其目標，以及護欄允許、暫緩或拒絕的內容。如果操作包含[家用網路之外的網址](guide:topic.approvalOnAllow#web-addresses)，{{label:workspace.review}}會在操作詳細資料上方列出該網站。
- 刪除、重新命名、輔助項目、整合等系統操作：需要核准的原因，以及會發生什麼。{{label:workspace.review}}還會列出哪些東西使用該項目，以及提及它的 Phoenix 設定。展開 **{{label:approvals.previewAllDetails}}** 查看全部。
- 對多個實體做同一項登錄檔變更：每個實體的變更前後，以及暫緩它的任何護欄的判斷。核准時，Phoenix 會再次檢查每個實體，跳過不再通過的實體。
- 刪除待辦事項：每個事項及其狀態，並提示刪除後無法復原。

護欄檢查過的請求會把判斷摺疊成一列，例如 **{{label:approvals.rulesFold}}: {{label:approvals.rulesAllowed}}**。展開即可查看原因。

儀表板變更送到您這裡之前，Phoenix 會測試其中的新模板。如果某個模板執行太久或超出限制，或者測試本身失敗，Phoenix 會拒絕該變更。

預覽不會繪製含 Jinja 模板的卡片，也不會繪製使用儀表板模板的 button-card、apexcharts-card、decluttering-card 或 streamline-card。這些卡片都以文字顯示其設定。

Phoenix 會在此瀏覽器中記住您的選擇：{{label:changes.codeEditorShort}} 還是 {{label:changes.lineViewShort}}、兩側是否上下堆疊，以及 {{label:common.diff}} 還是 {{label:common.preview}}。{{label:shell.tabChanges}}使用相同的選擇。

## 在請求間切換 {#step}

**{{label:workspace.previousRecord}}** 和 **{{label:workspace.nextRecord}}** 可在不離開{{label:workspace.review}}的情況下在清單中移動。
