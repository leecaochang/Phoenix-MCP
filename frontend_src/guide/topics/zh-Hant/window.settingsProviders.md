---
{ "id": "window.settingsProviders", "title": "{{label:workspace.aiProviders}}", "parent": "workspace.settings", "order": 1, "keywords": ["API 金鑰", "模型", "LLM", "帳戶", "額度", "TypeSafe", "JEV", "Clef", "Gemini Decision"], "sectionKeywords": { "provider-add": ["新帳戶", "Anthropic", "Claude", "DeepSeek", "OpenAI", "ChatGPT", "GPT", "Gemini", "Google", "Grok", "xAI", "Groq", "Kimi", "Moonshot", "Meta", "Muse", "MiniMax", "Mistral AI", "NVIDIA NIM", "Xiaomi MiMo", "Tencent Cloud TokenHub", "OpenCode", "Ollama", "OpenAI-Compatible", "llama.cpp", "Bionic", "LM Studio", "vLLM", "LocalAI", "OpenRouter", "Infron", "Together AI", "Cerebras", "Cloudflare Workers AI", "Amazon Bedrock", "Bedrock", "AWS", "Microsoft Azure", "Azure", "Azure AI Foundry", "Foundry", "Azure OpenAI", "Workers AI", "Fireworks AI", "Alibaba Cloud Model Studio", "Qwen", "DashScope", "Z.ai", "Zhipu", "GLM", "深度求索", "通義千問", "千問", "阿里雲百煉", "百煉", "智譜", "月之暗面", "騰訊雲", "小米", "離線", "本機模型", "價格", "計費"], "decision-threshold": ["threshold", "confidence", "probability", "0.90"], "decision-provider": ["TypeSafe", "JEV", "快速路徑", "OpenCode", "Cloudflare"], "tool-loading": ["load_tools", "延遲載入", "工具搜尋", "Token", "工具太多", "上下文"] } }
---
新增 Phoenix 使用的 AI 提供者帳戶。每個帳戶需要 API 金鑰，或者對於本機模型，需要伺服器位址。

{{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}各使用其中一個帳戶，並搭配您選擇的模型。它們會把對話和工具結果傳送給該提供者。{{label:settings.aiImageCard}}也使用一個帳戶，搭配其影像模型。它只把任務的指示和任何來源圖片傳送給提供者。

{{label:settings.healthLabel}}也使用一個帳戶，並把它的發現傳送給該提供者審閱。

相關：[哪些資料會離開您的家](guide:topic.security#leaves-home)

## 帳戶 {#provider-accounts}

列出每個帳戶及其提供者和預設模型。選擇一個帳戶以顯示其選項，再次選擇則隱藏它們。

如果帳戶有問題，例如提供者不再提供某個模型，其選項中會顯示警告。

### {{label:settings.accountChangeModel}} {#change-model}

從提供者提供的模型中選擇。無法使用工具的模型會顯示為灰色，因為 Phoenix 需要工具來執行操作。

**{{label:settings.agentcliModelAuto}}** 使用適合智慧體工作的目前模型。如果您自己選擇模型，Phoenix 會一直保留它，直到提供者停用它，然後切換到替代模型。如果沒有替代模型，Phoenix 會保留已停用的模型並顯示警告。請另選一個模型。

當 **{{label:settings.agentcliVerifyOptions}}** 啟用時，儲存時還會檢查模型支援哪些選項。這可能會消耗少量 API 額度。

相關：[Phoenix 如何選擇模型](guide:topic.modelChoice)

### {{label:settings.accountRefreshModels}} {#refresh-models}

重新載入提供者的模型清單。這不消耗 Token。在本機 Ollama 伺服器上，Phoenix 還會分別詢問每個模型的資訊。

### {{label:settings.accountCheckOptions}} {#check-options}

透過傳送幾個非常簡短的請求，查明模型支援哪些思考級別以及是否能讀取影像。

這可能會消耗少量 API 額度，因此 Phoenix 會先詢問。將指標懸停在按鈕上可查看上次執行的時間。

Microsoft Azure、Amazon Bedrock、Infron、NVIDIA NIM、OpenCode 和 Tencent Cloud TokenHub 的模型在檢測之前不顯示思考級別。在 {{label:shell.agentChat}} 的下拉選單中選擇這樣的模型時，{{label:shell.agentChat}} 會直接檢測一次，不再詢問。

### 移除帳戶 {#remove-account}

移除帳戶會刪除其儲存的金鑰。您需要先就地確認。

如果{{label:settings.voiceCard}}、{{label:settings.aiTaskCard}}或{{label:settings.aiImageCard}}使用了該帳戶，它們會失去它。Phoenix 也會移除為它們建立的語音助理和實體。如果該語音助理是唯一的一個，Home Assistant 會保留它。

相關：[{{label:settings.voiceCard}}](guide:window.settingsHome#voice-agent)、[{{label:settings.aiTaskCard}}](guide:window.settingsHome#ai-task)、[{{label:settings.aiImageCard}}](guide:window.settingsHome#ai-image)

### {{label:settings.toolLoadingLabel}} {#tool-loading}

設定 {{label:shell.agentChat}}、{{label:settings.voiceCard}}和{{label:settings.aiTaskCard}}是一次全部還是分批把存取金鑰的工具傳送給此帳戶的模型。

**{{label:settings.toolLoadingAuto}}**（預設）在存取金鑰的工具數量多或體積大，或工具數超過提供者能接受的數量時，分批載入工具。否則，Phoenix 會一次傳送所有工具。

**{{label:settings.toolLoadingAlways}}** 無論工具多少都分批載入。**{{label:settings.toolLoadingNever}}** 每次都傳送全部工具，除非金鑰的工具超過[提供者能接受的數量](guide:topic.aiProviders#tool-limits)。

{{label:personas.home_companion.label}} 金鑰不受{{label:settings.toolLoadingLabel}}設定影響。

相關：[分批載入工具](guide:topic.toolLoading)

## 新增帳戶 {#provider-add}

1. 選擇工具列上的 **{{label:settings.addAccount}}** 以顯示提供者。
2. 選擇一個提供者並填寫其欄位。選擇 **{{label:settings.showSecret}}** 可檢查您貼上的 API 金鑰。
3. 選擇 **{{label:settings.agentcliValidate}}**。這會向提供者核實詳細資料，但暫時不儲存任何內容。
4. 選擇一個模型，或保留 **{{label:settings.agentcliModelAuto}}**，然後選擇 **{{label:settings.agentcliDone}}**。

如果驗證後變更了欄位，請再次驗證。Phoenix 會在儲存帳戶前再檢查一次詳細資料。

大多數提供者只需要 API 金鑰，有些還會詢問區域、方案、位址或帳戶 ID。有些方案和免費方案無法搭配 Phoenix 使用。

相關：[AI 提供者要求](guide:topic.aiProviders)

## {{label:settings.catalogChecks}} {#catalog-checks}

Phoenix 會依排程重新讀取每個 AI 提供者帳戶的模型清單。這能讓清單保持最新，使 **{{label:settings.agentcliModelAuto}}** 可以切換到更新的模型。

### {{label:settings.providerChecksLabel}} {#provider-checks}

重新讀取早於 **{{label:settings.providerChecksHoursLabel}}** 所設期間的模型清單。這不消耗 Token。預設為開啟。

停用時，Phoenix 仍會在需要時讀取清單：新帳戶、提供者回報缺少模型，以及您切換到 **{{label:settings.agentcliModelAuto}}** 時。

### {{label:settings.providerChecksHoursLabel}} {#provider-checks-hours}

模型清單超過這段時間後，Phoenix 會重新讀取它：6 到 720 小時（預設 24）。時間越短，越早發現新模型。

## {{label:routing.providerSection}} {#decision-provider}

決策提供者是一個小型快速模型，負責執行簡單命令，這樣您的主 AI 模型就不必處理。它節省完整模型輪次的費用和等待時間。

它與 **{{label:routing.enableChat}}** 和 **{{label:routing.enableVoice}}** 搭配使用。Phoenix 會先嘗試 Home Assistant 自己的句子比對，決策提供者處理句子比對遺漏的命令。

決策提供者來自 Cloudflare、Google、Liquid、Microsoft、NVIDIA、OpenAI、OpenCode、OpenRouter、Perplexity 和 TypeSafe，也可以在您自己的伺服器上執行。[選擇決策提供者](guide:topic.decisionProviders)列出了每個提供者及其所需資訊。

為每個要使用的提供者新增一個帳戶。如果執行本機伺服器，請為每個模型各新增一個帳戶。Phoenix 同一時間只使用一個決策提供者。

決策帳戶與同一家公司的任何 AI 提供者帳戶彼此獨立。如果您已經在 AI 提供者中使用該金鑰，也必須在此再次新增。

若要使用決策提供者，請在 **{{label:routing.providerSection}}** 頂部的清單中選擇其帳戶。新增帳戶後，Phoenix 也會立即選擇它。若只想依靠句子比對，請選擇 **{{label:routing.noProvider}}**。

表格列出每個帳戶及其模型。選取某個帳戶所在的列，即可變更其模型、設定其臨界值或移除它。再次選取該列則隱藏這些選項。

移除正在使用的帳戶後，Phoenix 就沒有決策提供者。命令會退回句子比對，{{label:settings.aiDecisionsHeading}}會停用。

決策提供者也可以為自動化和腳本回答 Home Assistant 的「評估」操作，請參閱[{{label:settings.aiDecisionsHeading}}](guide:window.settingsHome#ai-decisions)。

健康檢查也會用它讀取待處理更新的版本資訊。如果沒有健康模型，或該模型沒有提供可用的審閱結果，決策提供者會改為判斷健康檢查的發現。這些請求同樣計入[每小時決策請求上限](guide:#decision-request-limit)。

相關：[命令如何路由](guide:topic.commandRouting)

### {{label:routing.decisionThreshold}} {#decision-threshold}

決策提供者只有在至少達到這個確定程度時才執行命令，否則會把命令交給您的主 AI 模型。範圍 0.70 到 1.00。每個帳戶各自保存臨界值，選擇帳戶即可顯示。

在您設定之前，臨界值隨帳戶的模型而定。Phoenix 測試過的模型從適合它的值開始，無論由哪個提供者提供。其他模型從 0.90 開始，帳戶選項中會註明尚未測試。

臨界值越低，決策提供者自己處理的命令越多，轉給您的主 AI 模型的命令越少。這也可能讓更多錯誤通過，具體取決於模型。

決策提供者會對照對話檢查後續命令。無論臨界值是多少，這項檢查一律至少需要 0.90，但決策提供者選擇裝置和操作時，仍然使用該臨界值。

## {{label:routing.connectionSettings}} {#decision-connection}

這些限制在使用決策提供者時適用。

### {{label:routing.decisionBudget}} {#decision-timeout}

Phoenix 等待決策提供者的時間，從 250 到 30,000 毫秒（預設 5,000）。如果提示逾時，請求會照常交給您的主 AI 模型。本機伺服器如果要先載入模型，所需時間可能超過預設值，請求就會逾時。

### {{label:routing.requestLimit}} {#decision-request-limit}

Phoenix 每小時可以傳送的最大決策請求數。設為 0（預設）表示不限制。每次使用決策提供者都會增加計數，包括失敗的請求。

達到限制後，命令會交給您的主 AI 模型，直到該小時結束。
