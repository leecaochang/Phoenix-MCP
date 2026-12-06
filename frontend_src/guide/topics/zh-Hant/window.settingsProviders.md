---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API 金鑰", "模型", "LLM", "帳戶", "額度", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["新帳戶", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通義千問", "千問", "阿里雲百煉", "百煉", "智譜", "月之暗面", "騰訊雲", "小米", "離線", "本機模型", "價格", "計費"], "decision-threshold": ["threshold", "confidence", "probability", "0.90"], "decision-provider": ["TypeSafe", "JEV", "快速路徑", "OpenCode", "System One", "Gemini Decision", "GPT Luna Decision", "Cloudflare", "Workers AI", "Clef", "Clef Flash", "帳戶 ID", "谷歌", "OpenAI Decisions", "gpt-6-luna", "Local / System One", "llama.cpp", "OLLAMA_KEEP_ALIVE", "本機 / System One"], "tool-loading": ["load_tools", "延遲載入", "工具搜尋", "token", "工具太多", "上下文"] } }
---
新增 Phoenix 使用的 AI 帳戶。每個帳戶需要 API 金鑰，或者對於本機模型，需要伺服器位址。

{{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}各使用其中一個帳戶，並搭配你選擇的模型。它們會把對話和工具結果傳送給該提供者。{{label:settings.aiImageCard}}也使用一個帳戶，搭配其影像模型。它只把任務的指示和任何來源圖片傳送給提供者。

相關：[哪些資料會離開你的家](guide:topic.security#leaves-home)

## 帳戶 {#provider-accounts}

列出每個帳戶及其提供者和預設模型。選擇一個帳戶以顯示其選項，再次選擇則隱藏它們。

如果帳戶有問題，例如提供者不再提供某個模型，其選項中會顯示警告。

### {{label:settings.accountChangeModel}} {#change-model}

從提供者提供的模型中選擇。無法使用工具的模型會顯示為灰色，因為 Phoenix 需要工具來執行操作。

**{{label:settings.agentcliModelAuto}}** 使用適合代理工作的目前模型，略過預覽版和已宣布停用的模型。如果你自己選擇模型，Phoenix 會一直保留它，直到提供者停用它。

之後會切換到提供者指定的後續模型。沒有的話，切換到同系列中最新的模型，再沒有就切換到同一檔次中最新的模型，例如另一個 Haiku 模型。

如果都沒有，Phoenix 會保留已停用的模型並顯示警告，請另選一個模型。

名稱以 `:free` 結尾的模型只會切換到另一個免費模型。在本機 Ollama 伺服器上，Phoenix 只在同一系列內切換，**{{label:settings.agentcliModelAuto}}** 也從不選擇雲端模型。

Google 仍列出一些較舊的 Gemini 模型，但由較新的模型代為回答，並依較新模型的價格計費。帳戶選項和模型清單會寫出實際回答的模型。**{{label:settings.agentcliModelAuto}}** 會略過這些模型。

當 **{{label:settings.agentcliVerifyOptions}}** 開啟時，儲存時還會檢查模型支援哪些選項。這會消耗少量 API 額度。

### {{label:settings.accountRefreshModels}} {#refresh-models}

重新載入提供者的模型清單。這不消耗 token。在本機 Ollama 伺服器上，Phoenix 會逐個詢問每個模型。

### {{label:settings.accountCheckOptions}} {#check-options}

透過傳送幾個非常簡短的請求，查明模型支援哪些思考層級以及是否能讀取影像。

這會消耗少量額度，因此 Phoenix 會先詢問。將指標懸停在按鈕上可查看上次執行的時間。

Microsoft Azure、Amazon Bedrock、Infron、NVIDIA NIM、OpenCode 和 Tencent Cloud TokenHub 的模型在檢測之前不顯示思考層級。在 Agent Chat 的下拉選單中選擇這樣的模型時，Agent Chat 會直接檢測一次，不再詢問。

### 移除帳戶 {#remove-account}

移除帳戶會刪除其儲存的金鑰。你需要先就地確認。

如果語音智慧體、{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}使用了該帳戶，它們會失去它，Phoenix 會移除為它們建立的 Assist 助理和實體。如果該助理是唯一的一個，Home Assistant 會保留它。

相關：[語音智慧體](guide:window.settingsHome#voice-agent)、[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

決定 Agent Chat、語音智慧體和{{label:settings.aiTaskCard}}如何把存取金鑰的工具交給此帳戶的模型。

**{{label:settings.toolLoadingAuto}}**（預設）只傳送一小組常用工具，其餘工具依群組列出。請求需要時，模型會載入更多工具。存取金鑰的工具數量多或體積大，或工具數超過提供者能接受的數量時，Phoenix 才這樣做；否則會一次傳送所有工具。

分批載入讓每個請求傳送的 token 少得多，結果相同。請求需要尚未載入的工具時，會多一步。語音智慧體一開始就帶有裝置控制工具，因此語音命令不用等這一步。

**{{label:settings.toolLoadingAlways}}** 無論工具多少都分批載入。**{{label:settings.toolLoadingNever}}** 一律傳送全部工具，但[只接受 128 個工具的提供者](guide:topic.aiProviders#tool-limits)除外。

分批載入工具不會給模型更多權限，Phoenix 照常檢查每次呼叫。{{label:personas.home_companion.label}} 金鑰不受{{label:settings.toolLoadingLabel}}設定影響。

## 新增帳戶 {#provider-add}

1. 選擇工具列上的 **{{label:settings.addAccount}}** 以顯示提供者。
2. 選擇一個提供者並填寫其欄位。選擇 **{{label:settings.showSecret}}** 可檢查你貼上的 API 金鑰。
3. 選擇 **{{label:settings.agentcliValidate}}**。這會向提供者核實詳細資料，但暫時不儲存任何內容。
4. 選擇一個模型，或保留 **{{label:settings.agentcliModelAuto}}**，然後選擇 **{{label:settings.agentcliDone}}**。

如果驗證後變更了欄位，請再次驗證。Phoenix 會在儲存帳戶前再檢查一次詳細資料。

大多數提供者只需要 API 金鑰，有些還會詢問區域、方案、位址或帳戶 ID。有些方案和免費方案無法搭配 Phoenix 使用。

相關：[AI 提供者要求](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix 會按排程重新讀取每個 AI 帳戶的模型清單。這能讓清單保持最新，使 **{{label:settings.agentcliModelAuto}}** 可以切換到更新的模型。

### {{label:settings.providerChecksLabel}} {#provider-checks}

重新讀取早於 **{{label:settings.providerChecksHoursLabel}}** 所設期間的模型清單。這不消耗 token。預設為開啟。

關閉時，Phoenix 仍會在需要時讀取清單：新帳戶、提供者回報缺少模型，以及你切換到 **{{label:settings.agentcliModelAuto}}** 時。

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

模型清單超過這段時間後，Phoenix 會重新讀取它：6 到 720 小時（預設 24）。時間越短，越早發現新模型。

## {{label:routing.providerSection}} {#decision-provider}

決策提供者是一個小型快速模型，負責執行簡單命令，這樣你的主 AI 模型就不必處理。它節省完整模型輪次的費用和等待時間。

它與 **{{label:routing.enableChat}}** 和 **{{label:routing.enableVoice}}** 搭配使用。Phoenix 會先嘗試 Home Assistant 自己的句子比對，決策提供者處理句子比對遺漏的命令。

從以下決策提供者中選擇：

- Cloudflare / Clef：Workers AI 上的 Clef 或 Clef Flash，使用你的 Cloudflare 帳戶 ID 和 API 權杖。
- Google / Gemini Decision：Google 的 Gemini Decision 模型，使用 Gemini API 金鑰。
- {{label:settings.providerLocalSystemOne}}：你自己伺服器上的決策模型，例如 Ollama 或 llama.cpp。Ollama 請設定 `OLLAMA_KEEP_ALIVE` 保持模型載入，並把 `num_ctx` 調到 `16384`。`d3` 的 `num_batch` 也一樣。
- Microsoft / Decision：Azure AI Foundry 中的 Microsoft-Decision-1，使用資源的端點和金鑰。
- OpenAI / Decisions：OpenAI 的 gpt-6-luna 決策模型，使用 OpenAI API 金鑰。
- OpenCode / System One：JEV、Gemini Decision 或 GPT Luna Decision，使用 OpenCode Console API 金鑰。
- TypeSafe / JEV：TypeSafe 的 JEV 模型，使用 TypeSafe API 金鑰。其 jev-preview 模型只觀察，從不執行命令。

新增一個帳戶並選擇其模型。同一時間只能使用一個決策提供者。每個帳戶的名稱旁會顯示其模型。一台本機伺服器可以有多個帳戶，每個模型一個。

決策帳戶與同一家公司的任何 AI 提供者帳戶彼此獨立。如果你已經在 AI 提供者中使用該金鑰，也必須在此再次新增。

除 Microsoft / Decision 外，所有決策提供者也會處理依賴對話內容的後續訊息。使用 {{label:settings.providerLocalSystemOne}} 時，只有 clef 模型會處理。參見[後續訊息](guide:topic.commandRouting#follow-ups)。{{label:settings.providerLocalSystemOne}} 和 Microsoft / Decision 還會把帶數值的命令（例如亮度）交給你的 AI 模型。

若要使用它，請選擇其帳戶。選擇 **{{label:routing.noProvider}}** 可停止使用它；命令隨後只依賴句子比對。

選擇帳戶會顯示其選項，可變更模型、設定閾值或移除它。再次選擇則隱藏這些選項。

移除正在使用的帳戶後，Phoenix 就沒有決策提供者。命令會退回句子比對，{{label:settings.aiDecisionsHeading}}會關閉。

決策提供者也可以為自動化和腳本回答 Home Assistant 的「評估」動作，請參閱[{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions)。

健康檢查也會用它讀取待處理更新的版本資訊。如果沒有健康模型，或該模型沒有提供可用的審核結果，決策提供者會改為判斷健康檢查的發現。這些請求同樣計入[每小時決策請求上限](guide:#decision-request-limit)。

相關：[命令如何路由](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

決策提供者只有在至少達到這個確定程度時才執行命令，否則會把命令交給你的主 AI 模型。範圍 0.70 到 1.00（預設 0.90）。每個帳戶各自保存門檻，選擇帳戶即可顯示。

閾值越低，決策提供者自己處理的命令越多，轉給你的主 AI 模型的命令越少。這也可能讓更多錯誤通過，具體取決於模型。

決策提供者會先對照對話檢查後續訊息：這則訊息是否是真正的請求、之前的指示是否排除了它，以及「它」指的是什麼。無論閾值是多少，這項檢查始終至少需要 0.90。

決策提供者選擇裝置和操作時，仍然使用該閾值。

## {{label:routing.connectionSettings}} {#decision-connection}

這些限制在使用決策提供者時適用。

### {{label:routing.decisionBudget}} {#decision-timeout}

Phoenix 等待決策提供者的時間，從 250 到 30,000 毫秒（預設 5,000）。如果提示逾時，請求會照常交給你的主 AI 模型。

### {{label:routing.requestLimit}} {#decision-request-limit}

Phoenix 每小時可以傳送的最大決策請求數。設為 0（預設）表示不限制。每次使用決策提供者都會增加計數，包括失敗的請求。

達到限制後，命令會交給你的主 AI 模型，直到該小時結束。
