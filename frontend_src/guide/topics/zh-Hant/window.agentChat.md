---
{ "id": "window.agentChat", "title": "{{label:agentchat.title}}", "parent": "workspace.my", "order": 5, "keywords": ["聊天", "智慧體", "助理", "對話", "Shift+A"], "sectionKeywords": { "opening": ["開啟", "快速鍵", "Shift+A", "每個頁面", "彈出"], "window": ["最小化", "最大化", "移動", "調整大小", "停駐", "關閉"], "options": ["詳細", "時間戳記", "頁尾", "文字大小"], "connection": ["存取金鑰", "提供者", "模型", "思考", "溫度", "帳戶", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通義千問", "千問", "阿里雲百煉", "百煉", "智譜", "月之暗面", "騰訊雲", "小米"], "conversation": ["傳送", "停止", "步驟", "處理中", "複製", "token", "用量"], "memory-warning": ["長訊息", "上下文", "截斷", "仍要傳送", "新聊天", "記憶"], "check-in": ["暫停", "繼續", "簽到前步驟"], "images": ["附加", "影像", "照片", "貼上", "圖片"], "approvals": ["核准", "拒絕", "審核", "等待"], "health": ["健康檢查", "健康模式", "詢問代理"], "clear": ["清除聊天記錄", "/clear", "新對話"], "privacy": ["儲存", "瀏覽器", "傳送給提供者", "歷史"] } }
---
與 AI 智慧體談論你的家。只有管理員可以使用 {{label:agentchat.title}}，智慧體會透過你的某個存取金鑰行動，因此只能做該金鑰允許的事。Phoenix 檢查和記錄它的操作，方式與對其他智慧體的操作相同。

相關：[{{label:settings.agentcliCard}} 設定](guide:window.settingsChat)、[{{label:workspace.aiProviders}}](guide:window.settingsProviders)

## 開啟 Agent Chat {#opening}

選擇工具列上的 **{{label:shell.agentChat}}**。在你有一個存取金鑰和一個 AI 提供者帳戶後，它會出現。Shift+A 也可以開啟和關閉它，除非你正在欄位中輸入。它需要你的 Home Assistant 個人資料中開啟鍵盤快速鍵。

{{label:settings.agentcliGlobalLabel}} 開啟時（預設），你在 Home Assistant 中移動時 {{label:agentchat.title}} 會保持開啟。關閉時，{{label:agentchat.title}} 只在 Phoenix 面板中開啟。這種情況下，離開面板會結束正在進行的回覆。

如果浮動聊天無法載入，例如 Home Assistant 正在重新啟動時，它會說明原因。選擇 **{{label:conversations.retry}}** 可重新載入。

緊急停止開關開啟時，{{label:agentchat.title}} 會關閉且無法開啟。當你登出，或你的帳戶被刪除、停用或不再是管理員時，正在執行的請求也會停止。當你刪除或編輯它使用的 AI 提供者帳戶時，請求也會停止。

## 視窗 {#window}

拖曳標題列可移動它，從任意邊緣可調整大小。靠近螢幕邊緣時，邊緣會貼齊。**{{label:agentchat.minimize}}**會將它縮成可移動的小列，**{{label:agentchat.maximize}}**會填滿螢幕。

當 Phoenix 對話框開啟時（例如需要核准的登入），浮動的 {{label:agentchat.title}} 會暫時離開螢幕，以免遮住對話框。對話框關閉後它會回來，對話保持原樣。

**{{label:agentchat.popOut}}** 會把 {{label:agentchat.title}} 移到它自己的瀏覽器視窗，對話會在那裡繼續。在手機上，{{label:agentchat.title}} 會全螢幕開啟。

在電腦上，你還可以把 {{label:agentchat.title}} 停駐到[{{label:workspace.myWorkspace}}](guide:workspace.my#chat)。關閉 {{label:agentchat.title}} 不會清除對話。

## {{label:agentchat.options}} {#options}

標題列中的選單按鈕：

- **{{label:agentchat.connection}}** 顯示[連線欄位](guide:#connection)。
- **{{label:agentchat.verbose}}** 顯示智慧體呼叫的每個工具、其結果，以及模型分享的推理過程，讓你看到它如何得出回覆。預設為關閉。
- **{{label:agentchat.showTimestamps}}** 顯示每則訊息的傳送時間，方便將長對話與日誌核對。預設為關閉。
- **{{label:agentchat.showFooter}}** 顯示訊息框下方帶有文字大小按鈕和 token 用量的列。關閉它可為對話騰出更多空間。預設為開啟。
- **{{label:agentchat.decreaseTextSize}}** 和 **{{label:agentchat.increaseTextSize}}** 變更對話文字的大小。

這些選擇會儲存在此瀏覽器中。

## {{label:agentchat.connection}} {#connection}

標題下方的列顯示正在使用的存取金鑰、提供者和模型。選擇其三角形可變更它們。

- **{{label:agentchat.accessKey}}**：智慧體只能做此金鑰的權限和能力允許的事，MESA 照常適用。
- **{{label:agentchat.provider}}**：執行智慧體的 AI 提供者帳戶。
- **{{label:agentchat.model}}**：要使用的模型，來自該帳戶的清單。
- **{{label:agentchat.thinking}}** 和 **{{label:agentchat.temperature}}**：僅在模型提供它們時顯示。{{label:agentchat.thinking}}從模型自己的預設級別開始。只有模型能停止思考時才提供{{label:agentchat.levelOff}}。**{{label:agentchat.temperature}}**留空表示使用提供者的預設值。

有些提供者要在檢查模型選項後才知道它的思考級別，因此選擇從未檢查過的模型時，會[檢查](guide:window.settingsProviders#check-options)一次。

變更存取金鑰或提供者會開始新對話。回覆執行期間，你無法變更金鑰、提供者或模型。

## 與智慧體交談 {#conversation}

按 Enter 傳送，按 Shift+Enter 換行。智慧體工作時，狀態列會顯示它在做什麼，以及它等待提供者了多久。**{{label:agentchat.stop}}** 會結束回覆，並把你的訊息放回輸入方塊。

如果模型在一次回覆中要求超過 64 個操作，這些操作都不會執行，回覆也會停止。

如果回覆期間連線中斷，灰色提示會告訴你。如果尚未收到任何內容，你的訊息會放回輸入方塊。否則不會放回，因為智慧體可能已經執行了操作。

如果提供者傳回速率限制錯誤並告知何時重試，{{label:agentchat.title}} 會等待並重試，最長一分鐘。狀態列會顯示正在重試，**{{label:agentchat.stop}}** 仍然可用。{{label:personas.home_companion.label}} 角色和{{label:settings.voiceCard}}不會等待：它們會說明已達到提供者的速率限制，你可以一分鐘後再試。

用訊息的複製按鈕複製它。頁尾顯示此對話使用的 token，以及上一次請求占用了模型上下文的多大比例。

## 暫停確認 {#check-in}

在沒有你輸入的若干步驟後，智慧體會暫停並詢問是否繼續。一個步驟是一次對模型的請求加上它要求的工具。選擇 **{{label:agentchat.continue}}** 讓它繼續。

核准或拒絕操作會重設計數。在[{{label:settings.agentcliStepsLabel}}](guide:window.settingsChat#chat-steps)中設定數量。

## 長訊息 {#memory-warning}

當傳送一則訊息會把你較早的訊息擠出[{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory)時，Phoenix 會先詢問，並說明模型將看不到多少則訊息。

- **{{label:agentchat.sendAnyway}}** 傳送訊息。最早的訊息仍留在畫面上，但模型不再看到它們。
- **{{label:agentchat.sendInNewChat}}** 清除目前對話，並把這則訊息作為新對話的第一則傳送。
- **{{label:agentchat.editMessage}}** 關閉警告，以便你縮短訊息。修改訊息也會關閉它。

對話慢慢超出上限時不會詢問。會有一則通知告訴你一次，最早的訊息已不再傳送。

## 影像 {#images}

貼上影像、把影像拖到視窗上，或選擇**{{label:agentchat.attachImage}}**。每則訊息最多四張。Phoenix 會在傳送前縮小大照片。縮小後，單張影像最大 2 MiB，一則訊息的影像總計最大 4 MiB。

{{label:personas.home_companion.label}} 金鑰無法傳送影像，也無法傳送給只讀取文字的模型。重新載入後不會保留影像，因此智慧體之後無法再次看到它們。

## 聊天中的核准 {#approvals}

操作需要你的核准時，對話中會出現一張卡片。選擇 **{{label:agentchat.approve}}** 或 **{{label:agentchat.reject}}**，或選擇 **{{label:agentchat.review}}** 先在{{label:shell.tabApprovals}}中查看完整變更。

如果操作需要你輸入一個值，例如密碼，卡片上沒有 **{{label:agentchat.approve}}**。選擇 **{{label:agentchat.review}}**，在那裡核准。

智慧體最多等待 15 分鐘。在{{label:shell.tabApprovals}}中或從通知核准也會更新卡片。停止、關閉 {{label:agentchat.title}} 或重新載入會取消仍在等待的操作。

相關：[核准如何運作](guide:topic.approvalLifecycle)

## {{label:agentchat.clearHistory}} {#clear}

立即開始新對話，無需詢問。輸入 `/clear` 也會如此。{{label:conversations.title}}會保留已記錄的內容。

## {{label:settings.healthLabel}} {#health}

在[健康工作區](guide:workspace.health)中選擇 **{{label:health.toolAsk}}**，即可把其中的發現交給 {{label:agentchat.title}} 中的健康檢查智慧體，每次都會開始新的對話。它使用你的[健康檢查存取](guide:window.healthSummary#access)而不是所選的存取金鑰，並使用[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model)中設定的模型。

健康模式下，連線列會顯示 {{label:agentchat.healthCheckup}}，以及智慧體使用的帳戶和模型。如果你在連線欄位中變更帳戶或模型，[{{label:settings.healthLabel}}](guide:window.settingsHealth#health-model) 設定也會隨之變更。

完成健康檢查後，請選擇 **{{label:agentchat.healthLeave}}**。聊天會回到它自己的存取金鑰、帳戶和模型，並開始新的對話。Phoenix 會取消仍在等待你決定的修復，因為已沒有智慧體能回應你的決定。離開不會結束你的健康檢查存取。

在你離開或健康檢查存取結束之前重新載入頁面，聊天會保持健康模式和原來的對話。存取結束或被取代後，聊天會返回一般模式並開始新的對話。

重新載入頁面後，或其他分頁做出變更後，{{label:agentchat.title}} 會先核對你的存取以及健康檢查帳戶和模型，然後才傳送內容。如果無法核對，它會保留對話，並告訴你什麼都沒有傳送。

在健康模式下，代理會用平實的語言說明。它使用{{label:settings.styleDirect}}風格和{{label:settings.detailBalanced}}詳細程度，不受你在 [{{label:settings.agentcliCard}}](guide:window.settingsChat#chat-style) 中的選擇影響。

在健康模式下，代理不會等待大多數修復。它把一次回答中提出的修復一起排隊，組成[一個計畫](guide:window.review#health-plan)。它們會在{{label:shell.tabApprovals}}中等待，直到你作出決定或離開健康模式。不會加入計畫的修復（例如韌體更新），與其他[聊天中的核准](guide:#approvals)運作方式相同。

你核准或拒絕已排隊的修復後，智慧體會在聊天中回覆你的決定。

## 保留什麼，以及在哪裡 {#privacy}

每個 Home Assistant 使用者在每個瀏覽器中有一個對話，儲存在此瀏覽器中，因此重新載入後仍會存在。各分頁共用它。最新的訊息（在[{{label:settings.agentcliMemoryLabel}}](guide:window.settingsChat#chat-memory)範圍內）和工具結果會隨每則訊息傳送給提供者。除非{{label:conversations.title}}開啟，否則 Phoenix 不在伺服器上保留副本。

如果兩個分頁同時執行回覆，保留最後完成的那個。另一個分頁執行回覆時，此分頁會在訊息框上方提示。

對話連續 30 天未使用後，或你在此瀏覽器中刪除核心資料時，Phoenix 會將其刪除。其他瀏覽器會保留各自的對話。

{{label:settings.agentcliGlobalLabel}} 或 {{label:settings.injectLabel}} 開啟時，如果非管理員在此瀏覽器中登入，Phoenix 也會刪除它。兩者都關閉時，Phoenix 不會為此人載入，對話會保留。

頁面隱藏 5 分鐘後，Home Assistant 會關閉它的連線，進行中的回覆也會中斷。如需長時間回覆，請讓頁面保持可見，或在 Home Assistant 個人資料中關閉 **暫停後台連線**。Agent Chat 彈出時，它後面的主頁面同樣如此。

在 [Phoenix MCP Pro](guide:topic.pro) 中，回覆進行期間 Phoenix 會關閉該選項，回覆結束後再重新開啟。如果頁面當機，Phoenix 會在大約 3 分鐘後、你開啟另一個 Home Assistant 頁面時重新開啟該選項。

如果你傳送訊息時主頁面已經隱藏，回覆仍可能中斷。

相關：[哪些資料會離開你的家](guide:topic.security#leaves-home)
