---
{ "id": "topic.agentChatStorage", "title": "{{label:agentchat.title}} 在哪裡保存對話", "parent": "workspace.my", "order": 11, "keywords": ["隱私", "儲存", "瀏覽器", "本機儲存", "分頁", "傳送給提供者", "歷史"], "sectionKeywords": { "deleted": ["30 天", "刪除", "核心資料", "登入", "非管理員"], "hidden-page": ["隱藏", "後台", "暫停後台連線", "5 分鐘", "中斷", "彈出"], "keep-connected": ["Pro", "當機", "3 分鐘", "長時間回覆"] } }
---
每個 Home Assistant 使用者在每個瀏覽器中有一個對話，儲存在此瀏覽器中，因此重新載入後仍會存在。各分頁共用它。最新的訊息（在[{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory)範圍內）和工具結果會隨每則訊息傳送給提供者。除非{{label:conversations.title}}開啟，否則 Phoenix 不在伺服器上保留副本。

如果兩個分頁同時執行回覆，保留最後完成的那個。另一個分頁執行回覆時，此分頁會在訊息框上方提示。

相關：[{{label:agentchat.title}}](guide:window.agentChat#privacy)、[哪些資料會離開您的家](guide:topic.security#leaves-home)

## Phoenix 何時刪除對話 {#deleted}

對話連續 30 天未使用後，或您在此瀏覽器中刪除核心資料時，Phoenix 會將其刪除。其他瀏覽器會保留各自的對話。

{{label:settings.agentcliGlobalLabel}} 或 {{label:settings.injectLabel}} 開啟時，如果非管理員在此瀏覽器中登入，Phoenix 也會刪除它。兩者都關閉時，Phoenix 不會為此人載入，對話會保留。

## 隱藏的頁面 {#hidden-page}

頁面隱藏 5 分鐘後，Home Assistant 會關閉它的連線，進行中的回覆也會中斷。如需長時間回覆，請讓頁面保持可見，或在 Home Assistant 個人資料中關閉 **暫停後台連線**。{{label:agentchat.title}} 彈出時，它後面的主頁面同樣如此。

### 保持回覆連線 {{pro}} {#keep-connected}

回覆進行期間，Phoenix MCP Pro 會關閉「暫停後台連線」，因此您在回覆期間隱藏的頁面會保持連線。回覆結束後，Phoenix 會重新開啟該選項。如果頁面當機，該選項會一直保持關閉，直到 Phoenix 在此瀏覽器中再次載入，而且至少會關閉 3 分鐘。

如果您傳送訊息時主頁面已經隱藏，回覆仍可能中斷。
