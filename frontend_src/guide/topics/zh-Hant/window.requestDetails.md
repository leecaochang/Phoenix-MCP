---
{ "id": "window.requestDetails", "title": "{{label:workspace.requestDetails}}", "parent": "workspace.approvals", "order": 3, "keywords": ["參數", "原始", "結果", "錯誤"] }
---
{{label:workspace.review}} 中所選請求的技術記錄。它隨工作區在 {{label:workspace.review}} 下方開啟；如果關閉了它，可從 **{{label:workspace.options}}** 重新開啟。

每個部分都可以摺疊，並會為您選擇的下一個請求保持摺疊或展開狀態。

## {{label:approvals.colRequest}} {#request}

顯示請求的存取金鑰、工具、能力和狀態，以及請求發出的時間、過期或決定的時間。如果請求由透過 OAuth 登入的應用程式發出，也會顯示該應用程式。已決定的請求還會顯示結束原因。

## {{label:approvals.detailTabArgs}} {#raw-args}

智慧體傳送的參數。Phoenix 只會隱藏用來登入的內容（例如存取權杖和 API 金鑰），以及它自己的內部參數。預設為摺疊。

## {{label:approvals.detailTabResult}} {#result}

已決定請求的操作傳回內容，包括任何錯誤。

## 一小時之後 {#pruned}

請求決定一小時後，Phoenix 會清除其參數、變更和結果。操作被中斷的請求會把這些內容保留七天。已清除的請求仍保留在歷史中，並顯示其最終狀態。{{label:workspace.review}} 不再顯示其變更，{{label:approvals.detailTabArgs}}和{{label:approvals.detailTabResult}}為空。
