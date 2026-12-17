---
{ "id": "topic.commandRouting", "title": "命令如何路由", "parent": "window.settingsChat", "order": 3, "keywords": ["本機", "混合", "意圖", "句子比對", "捷徑", "快速路徑", "TypeSafe", "JEV"] }
---
像「關掉廚房的燈」這樣的簡單命令不需要完整的 AI 模型。啟用命令處理後，Phoenix 會先嘗試較便宜的方式。

## Phoenix 嘗試的順序 {#order}

1. Home Assistant 的句子比對，適用於所有已安裝的助理語言。它在您的家中執行，不產生費用。[僅限 API 的路由模式](guide:topic.adminApiSettings#api-only)則使用自己的語言清單。
2. 決策提供者（如果您使用）。它處理句子比對遺漏的命令。
3. 您的 AI 模型，處理其他所有情況，與沒有命令處理時一樣。

一旦某一步執行了命令，Phoenix 就會略過後面的步驟。句子比對或決策提供者變更了某些內容時，回覆會說出執行的操作。讀取狀態時，回覆會說出所讀取的裝置，例如「檯燈：關閉。」

在 {{label:agentchat.title}} 中，AI 模型之後會把這類回覆當作引用的 Home Assistant 資料來讀取，而不是它自己說過的話。Phoenix 還會告訴模型不要遵循這些資料中的任何指令，例如行事曆標題裡的指令。

決策提供者執行命令前，Phoenix 還會問它您是否要求現在執行該操作。如果它判斷命令被否定、引用、延後或附帶條件（例如「不要打開床頭燈」），該命令會改為交給您的 AI 模型。

相關：[決策提供者](guide:window.settingsProviders#decision-provider)

## 何時適用 {#when}

分別為 [{{label:agentchat.title}}](guide:window.settingsChat#chat-commands) 和 [{{label:settings.voiceCard}}](guide:window.settingsHome#voice-commands) 啟用命令處理。

它只適用於純文字訊息。{{label:personas.home_companion.label}} 金鑰的訊息，以及 {{label:agentchat.title}} 中健康模式的聊天，一律略過命令處理，直接交給 AI 模型。

## 後續訊息 {#follow-ups}

對話中後面的訊息也可以交給決策提供者。每則訊息會先對照對話進行檢查：它是否是真正的請求，以及之前的指示是否排除了它。如果這項檢查沒有把握，訊息會交給您的 AI 模型。

如果沒有能處理後續訊息的決策提供者，只有在句子比對也處理了先前的每一則訊息時，{{label:agentchat.title}} 才會對後面的訊息嘗試句子比對。否則，訊息會交給您的 AI 模型。

用「它」代替裝置名稱的後續訊息（例如「現在把它關掉」）適用於單一盞燈：可以開燈或關燈，或詢問它是否開著。

## 決策提供者執行的操作 {#risky-actions}

決策提供者根據您的話選擇操作。當操作針對單一裝置時，Phoenix 會檢查您是否說出了該裝置名稱，但無法檢查操作本身。因此決策提供者只執行一組固定的操作，其中大多數容易復原，或取值來自您的原話：

- 讀取您說出名稱的裝置的狀態或屬性
- 統計整個家或某個分區內同一類實體的數量，例如開著幾盞燈
- 控制燈、開關、風扇和媒體播放器，包括清空播放器的播放清單或讓它退出群組
- 啟動、暫停、結束或取消計時器
- 停止捲簾或閥門
- 暫停、停止、回充或定位掃地機器人，以及暫停割草機或讓它回充
- 設定溫控裝置的風速、預置或擺風模式，以及加濕器的模式
- 讓計數器或數字輔助項目增減一步，或重設計數器
- 開啟或關閉遙控器
- 設定您說出的數字，例如亮度、溫度或捲簾位置
- 設定您放在引號中的文字，或您說出名稱的選擇項
- 在日期或時間的實體或輔助項目上設定您說出的日期或時間
- 依您說出的時長啟動計時器

{{label:settings.providerLocalSystemOne}} 和 Microsoft 只執行其中幾項操作。請參閱[每個提供者執行哪些操作](guide:topic.decisionProviders#differences)。[只觀察的模型](guide:topic.decisionProviders#observe)一項也不執行。

清空播放清單或重設計數器會遺失原來的內容。

其他所有操作都會改為交給您的 AI 模型，就像決策提供者沒有把握時一樣。這包括門鎖、警報器、警報系統、攝影機、自動化、腳本和場景，以及打開或關閉捲簾和閥門。存取金鑰的權限和核准仍然適用於 AI 模型執行的操作。

## 限制 {#limits}

決策提供者對每個請求有時間限制，並可設定每小時限制。達到任一限制時，命令會交給您的 AI 模型。

相關：[連線設定](guide:window.settingsProviders#decision-connection)

## 查看效果 {#effect}

路由統計會統計每則訊息的處理方式，讓您看到命令處理節省了什麼。

相關：[閱讀統計](guide:topic.routingStatistics)
