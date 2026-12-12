---
{ "id": "window.healthSummary", "title": "{{label:health.summaryTitle}}", "parent": "workspace.health", "order": 1, "keywords": ["授權", "同意", "掃描"], "sectionKeywords": { "access": ["一小時", "延長", "結束", "同意"], "scan": ["取消", "進度"], "results": ["摘要", "涵蓋範圍", "傳送的內容"], "review": ["共同原因", "多個發現背後的原因", "審閱模型", "未審閱"] } }
---
您的健康存取、掃描，以及上次掃描發現內容的簡短說明。

## 健康存取 {#access}

健康檢查智慧體需要健康存取才能讀取家中資訊並提出修復方案。如果健康存取已關閉，掃描、**{{label:health.toolAsk}}** 或其他需要它的操作會先開啟一個對話方塊，顯示健康存取允許做什麼。您同意後，Phoenix 會開始健康存取，然後執行您要求的操作。

健康存取開啟期間，所有需要它的操作都會直接進行，不顯示對話方塊。**{{label:health.toolAsk}}** 會開啟 {{label:shell.agentChat}}，請健康檢查智慧體查看這個發現。

如果健康存取將在五分鐘內結束，**{{label:health.toolAsk}}** 會先開啟對話方塊，以免智慧體回答到一半被中斷。您同意後，Phoenix 會將健康存取延長一小時；如果已達到八小時，則重新開啟。

健康存取持續一小時。健康存取開啟期間，工具列上的 **{{label:health.accessExtend}}** 會增加一小時，最多到您同意後的八小時。**{{label:health.accessEnd}}** 會結束它。存取結束後，**{{label:health.accessReopen}}** 會再開啟一小時，但不會重新掃描。

相關：[健康存取如何運作](guide:topic.healthAccess)

## 掃描 {#scan}

第一次掃描前，請選擇 **{{label:health.scanStart}}**。如果尚未設定 AI 提供者帳戶，視窗會改為請您新增一個，因為每次掃描都需要 AI 模型。之後，請選擇工具列上的 **{{label:health.rescan}}**。

掃描會依類別逐一檢查整個家，並在一顆跳動的心下方顯示每個類別的進度。選擇這顆心即可取消掃描。整個家同一時間只執行一次掃描。

健康模型審閱發現時，這顆心會顯示 **{{label:health.analyzing}}** 以及審閱的進度。審閱通常需要幾分鐘，在家中執行的模型伺服器上會久得多。

只有完成的掃描才會取代結果。如果您取消掃描、AI 模型呼叫失敗或健康存取結束，就會恢復先前的結果，「{{label:health.scanFailedLabel}}」會說明原因。取消或模型呼叫失敗也會結束您的健康存取。遇到暫時性故障（例如速率限制）時，Phoenix 會再嘗試一次模型請求。

掃描只讀取。每個類別最多有 90 秒完成。

## 結果 {#results}

磚塊顯示每種嚴重程度有多少未處理的發現，以及有多少是「{{label:health.verdictExpected}}」。選擇某個磚塊，可在 {{label:health.findings}} 中只顯示這些發現；再次選擇則顯示全部。

在 **{{label:health.summaryHeading}}** 下，健康模型會列出最重要的「{{label:health.severityHigh}}」和「{{label:health.severityMedium}}」問題，然後列出最多五項「{{label:health.noteworthy}}」要做的事。圖示顯示每一項涉及的內容，例如某個整合的標誌或某個自動化。最後一項說明上次掃描中有多少問題已經消失。

展開 **{{label:health.coverage}}** 可查看每個類別檢查了多少項目。「{{label:health.coverageOff}}」和「{{label:health.coverageSkipped}}」表示掃描這次沒有檢查該類別，因此沒有發現。「{{label:health.coverageTimedOut}}」表示該類別會保留先前的發現，每個都標示為「{{label:health.statusNotScanned}}」。「{{label:health.coverageFailed}}」表示該類別發生錯誤，這次沒有發現。

展開 **{{label:health.sentTitle}}** 可查看 Phoenix 傳送給 AI 模型的確切內容。**{{label:health.sentSummary}}** 下的部分包含問題類型、計數、名稱和審閱給出的一句話理由，但不包含依據或日誌摘錄。名稱或理由中可能含有實體 ID。

**{{label:health.sentReview}}** 下的部分包含名稱、分區、依據和日誌摘錄，每個電子郵件地址都取代為「[email]」。

它還包含可能說明問題原因的近期事件。例如 Home Assistant 何時啟動、哪些自動化會重新啟動或重新載入其中一部分，以及其日誌中的問題。Phoenix 從不傳送有關護欄隱藏之裝置的發現。

對於雲端模型，Phoenix 會把日誌摘錄中的 IP 位址和登入失敗的主機名稱取代為預留位置，例如 `<public-address>`。

**{{label:health.clearResults}}** 會移除上次掃描的結果和每位管理員的判斷，但保留已忽略的發現、排除項和設定。Phoenix 會取消仍在等待核准的修復。在下一次掃描之前，健康檢查智慧體沒有可修復的發現。由於沒有可比較的內容，下一次掃描不會把任何發現標示為「{{label:health.statusNew}}」。

## 審閱 {#review}

掃描結束後，健康模型會審閱這些發現。請在 [{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 中選擇該模型。如果它的帳戶已不存在，審閱會使用 {{label:shell.agentChat}} 的模型。

一個原因能解釋多個發現時，模型會在 **{{label:health.causesTitle}}** 下指出它。例如一台網路儲存離線後，它的備份和硬碟感測器也隨之出問題。展開原因下方的數量即可列出它涵蓋的發現。選擇某個名稱可開啟該項在 Home Assistant 中的頁面，選擇它的複製按鈕可複製其 ID。

如果有發現未被審閱，視窗會說明有多少個。如果沒有模型審閱這些發現，視窗會說明發現只依掃描規則排序。

相關：[健康檢查審閱如何運作](guide:topic.healthReview)

## 語言 {#language}

健康模型用掃描開始時面板顯示的語言寫審閱的原因、成因和摘要。裝置、自動化等項目的名稱保持 Home Assistant 顯示的樣子。

如果之後把面板切換到另一種語言，此視窗會說明審閱使用的語言。要用面板的語言閱讀審閱，請選擇工具列上的**翻譯為**。

翻譯需要健康存取，審閱的文字會傳送給健康模型。Phoenix 會核對每則譯文是否保留了原文的數字、實體 ID 和項目名稱。未通過核對的說明保持原來的語言，視窗會說明有幾則未通過。

在下次掃描前，所有用譯文語言閱讀審閱的人看到的是同一份譯文。選擇工具列上的 **{{label:health.showOriginal}}** 顯示原文。再選擇一次顯示譯文。
