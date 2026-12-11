---
{ "id": "topic.modelChoice", "title": "Phoenix 如何選擇模型", "parent": "window.settingsProviders", "order": 11, "keywords": ["模型", "最新模型", "已停用模型", "已棄用模型", "後續模型"], "sectionKeywords": { "automatic": ["預覽版", "Gemini", "較新的模型"], "retired": ["停用", "後續模型", "免費模型", "Ollama", "Haiku", "警告"] } }
---
每個 AI 提供者帳戶使用 **{{label:settings.agentcliModelAuto}}**，或您透過[{{label:settings.accountChangeModel}}](guide:window.settingsProviders#change-model)選擇的模型。

## {{label:settings.agentcliModelAuto}} {#automatic}

使用適合智慧體工作的目前模型。它優先選擇穩定版而非預覽版，並略過已宣布停用的模型。

Google 仍列出一些較舊的 Gemini 模型，但由較新的模型代為回答，並依較新模型的價格計費。帳戶選項和模型清單會寫出實際回答的模型。**{{label:settings.agentcliModelAuto}}** 會略過那些較舊的模型。

Phoenix 會依排程重新讀取每個帳戶的模型清單，因此 **{{label:settings.agentcliModelAuto}}** 可以切換到更新的模型。

相關：[{{label:settings.catalogChecks}}](guide:window.settingsProviders#catalog-checks)

## 提供者停用模型時 {#retired}

如果您自己選擇模型，Phoenix 會一直保留它，直到提供者停用它。之後會切換到提供者指定的後續模型。沒有的話，切換到同系列中最新的模型，再沒有就切換到同一等級中最新的模型，例如另一個 Haiku 模型。

如果都沒有，Phoenix 會保留已停用的模型並顯示警告。請另選一個模型。

名稱以 `:free` 結尾的模型只會切換到另一個免費模型。在本機 Ollama 伺服器上，Phoenix 只在同一系列內切換，**{{label:settings.agentcliModelAuto}}** 也從不選擇雲端模型。
