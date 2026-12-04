---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授權", "同意", "掃描"], "sectionKeywords": { "access": ["一小時", "延長", "結束", "同意"], "scan": ["取消", "進度"], "results": ["摘要", "涵蓋範圍", "傳送的內容"], "review": ["可能正常", "判斷", "共同原因", "決策模型", "審閱模型"] } }
---
你的健康檢查存取、掃描，以及上次掃描發現內容的簡短說明。

## 健康檢查存取 {#access}

健康檢查智慧體需要健康檢查存取才能讀取家中資訊並提出修復方案。如果健康檢查存取已關閉，掃描、**{{label:health.toolAsk}}** 或其他需要它的操作會先開啟一個對話方塊，顯示健康檢查存取允許做什麼。

在對話方塊中同意後，Phoenix 會開始健康檢查存取，然後執行你要求的操作。

健康檢查存取開啟期間，所有需要它的操作都會直接進行，不顯示對話方塊。**{{label:health.toolAsk}}** 會開啟 {{label:shell.agentChat}}，請健康檢查智慧體查看這個發現。

代理只能修復目前掃描的發現，使用每個發現自己的修復方式，每項修復都等待你的核准。

安全檢查會讀取使用者、登入工作階段、權杖和 Phoenix 本身的金鑰。若不想讓掃描接觸這些內容，請在 [{{label:settings.healthLabel}}](guide:window.settingsHealth#security) 中關閉它。「{{label:health.sectionTidy}}」類別仍會讀取你的 YAML 檔案，以找出沒有任何地方使用的輔助項目和腳本。

健康檢查存取持續一小時。存取進行期間，工具列上的 **{{label:health.accessExtend}}** 會增加一小時，最多到你同意後的八小時。**{{label:health.accessEnd}}** 會結束它。存取結束後，**{{label:health.accessReopen}}** 會再開啟一小時，但不會重新掃描。

修復至少需要剩餘 2 分鐘的健康檢查存取，較慢的修復需要更多時間。如果你在剩餘時間更少時核准修復，Phoenix 會取消它而不執行。

只有你能使用你的健康檢查存取，其他管理員各自開始自己的存取。如果你不再是管理員，它會提前結束，但 Home Assistant 重新啟動不會結束它。存取結束時，Phoenix 會取消它仍在等待核准的修復。

[{{label:settings.killSwitchCard}}](guide:topic.killSwitch)開啟時，你無法掃描、重新開啟或延長健康檢查存取、使用 **{{label:health.toolAsk}}**、重新檢查發現或將修復排入核准佇列。開啟該開關會停止正在執行的掃描，並結束所有健康檢查存取。

## 掃描 {#scan}

第一次掃描前，請選擇 **{{label:health.scanStart}}**。如果尚未設定 AI 提供者帳戶，視窗會改為請你新增一個，因為每次掃描都需要 AI 模型。之後，請選擇工具列上的 **{{label:health.rescan}}**。

掃描會按類別逐一檢查整個家，並在一顆跳動的心下方顯示每個類別的進度。選擇這顆心即可取消掃描。整個家同一時間只執行一次掃描。

健康模型審閱發現時，這顆心會顯示 **{{label:health.analyzing}}** 以及審閱的進度。Phoenix 根據同一模型上次所用的時間來估算進度。審閱通常需要幾分鐘，在家中執行的模型伺服器上會久得多。

只有完成的掃描才會取代結果。如果你取消掃描、AI 模型呼叫失敗或健康檢查存取結束，先前的結果會恢復，「{{label:health.scanFailedLabel}}」會說明原因。取消或模型呼叫失敗也會結束你的健康檢查存取。遇到暫時性故障（例如速率限制）時，Phoenix 會再嘗試一次模型請求。

掃描只讀取。每個類別最多有 90 秒完成。

## 結果 {#results}

磚塊顯示每種嚴重程度有多少未處理的發現，以及有多少是「{{label:health.verdictExpected}}」。選擇某個磚塊，可在 {{label:health.findings}} 中只顯示這些發現；再次選擇則顯示全部。

在 **{{label:health.summaryHeading}}** 下，健康模型會列出最重要的「{{label:health.severityHigh}}」和「{{label:health.severityMedium}}」問題，然後列出最多五項「{{label:health.noteworthy}}」要做的事。圖示顯示每一項涉及的內容，例如某個整合的標誌或某個自動化。最後一項說明上次掃描中有多少問題已經消失。

展開 **{{label:health.coverage}}** 可查看每個類別檢查了多少項目。「{{label:health.coverageOff}}」或「{{label:health.coverageSkipped}}」的類別這次沒有檢查，也沒有發現。「{{label:health.coverageTimedOut}}」的類別會保留先前的發現，並標示為「{{label:health.statusNotScanned}}」。

「{{label:health.coverageFailed}}」的類別發生了錯誤，這次沒有發現。

展開 **{{label:health.sentTitle}}** 可查看 Phoenix 傳送給 AI 模型的確切內容。**{{label:health.sentSummary}}** 下的部分包含問題類型、計數、名稱和審閱給出的一句話理由，但不包含證據或日誌摘錄。名稱或理由中可能含有實體 ID。

**{{label:health.sentReview}}** 下的部分包含名稱、區域、證據和日誌摘錄，電子郵件地址都替換為「[email]」。Phoenix 從不傳送 MESA 禁止之裝置的發現。

對於雲端模型，Phoenix 會把日誌摘錄中的 IP 位址和登入失敗的主機名稱替換為預留位置，例如 `<public-address>`。

**{{label:health.clearResults}}** 會為所有管理員刪除上次掃描的結果，但保留已忽略的發現、排除項和設定。Phoenix 會取消仍在等待核准的修復，在下一次掃描之前，健康檢查智慧體沒有可修復的發現。由於沒有可比較的內容，下一次掃描不會把任何發現標示為「{{label:health.statusNew}}」。

## 審閱 {#review}

掃描結束後，健康模型會審閱這些發現。請在 [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 中選擇該模型。如果它的帳戶已不存在，審閱會使用 {{label:shell.agentChat}} 的模型。掃描規則只知道某個讀數對房間來說不可能，但模型能看出它來自烤箱。

模型會為每個發現提供一句理由和一個判斷：「{{label:health.verdictReal}}」、對這個家來說「{{label:health.verdictExpected}}」，或「{{label:health.verdictUnsure}}」。它也可以調高或調低嚴重程度。

同一類的大量發現，模型會根據幾個範例一起審閱，就像{{label:health.findings}}摺疊它們一樣。「{{label:health.severityHigh}}」嚴重程度的發現和安全裝置（例如煙霧感測器和門鎖）的發現，它一律逐一審閱。

清單很長時，Phoenix 最多同時分四次請求傳送。放不下的發現保持未審閱，視窗會說明有多少個。

一個原因能解釋多個發現時，模型會在 **{{label:health.causesTitle}}** 下指出它。例如一台網路儲存離線後，它的備份和硬碟感測器也隨之出問題。展開原因下方的數量即可列出它涵蓋的發現。選擇某個名稱可開啟該項在 Home Assistant 中的頁面，選擇它的複製按鈕可複製其 ID。

如果 Phoenix 無法讀取健康模型的審閱，[決策提供者](guide:window.settingsProviders#decision-provider)會為最多 30 個發現提供不附理由的判斷，最嚴重的優先。如果也沒有決策提供者，只按掃描規則排序發現，視窗會說明這一點。

審閱還會把相互抵銷或彼此重複的自動化回報為[「{{label:health.sectionControl}}」發現](guide:topic.healthChecks#control-paths)。如果 Phoenix 無法讀取模型的回答，{{label:health.coverage}}會把「{{label:health.sectionControl}}」顯示為「{{label:health.coverageSkipped}}」。

## 語言 {#language}

Health 模型用掃描開始時面板顯示的語言寫審閱的原因、成因和摘要。裝置、自動化等項目的名稱保持 Home Assistant 顯示的樣子。

如果之後把面板切換到另一種語言，此視窗會說明審閱使用的語言。要用面板的語言閱讀審閱，請選擇工具列上的**翻譯為**。

翻譯需要 Health 存取權限，審閱的文字會傳送給 Health 模型。Phoenix 會核對每則譯文是否保留了原文的數字、實體 ID 和項目名稱。未通過核對的說明保持原來的語言，視窗會說明有幾則未通過。

在下次掃描前，所有用譯文語言閱讀審閱的人看到的是同一份譯文。選擇工具列上的 **{{label:health.showOriginal}}** 顯示原文。再選擇一次顯示譯文。
