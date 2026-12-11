---
{ "id": "topic.modelChoice", "title": "Phoenix 如何选择模型", "parent": "window.settingsProviders", "order": 11, "keywords": ["模型", "最新模型", "已停用模型", "已弃用模型", "后续模型"], "sectionKeywords": { "automatic": ["预览版", "Gemini", "较新的模型"], "retired": ["停用", "后续模型", "免费模型", "Ollama", "Haiku", "警告"] } }
---
每个 AI 提供商账户使用 **{{label:settings.agentcliModelAuto}}**，或您通过[{{label:settings.accountChangeModel}}](guide:window.settingsProviders#change-model)选择的模型。

## {{label:settings.agentcliModelAuto}} {#automatic}

使用适合智能体工作的当前模型。它优先选择稳定版而不是预览版，并跳过已宣布停用的模型。

Google 仍列出一些较旧的 Gemini 模型，但由较新的模型代为回答，并按较新模型的价格计费。账户选项和模型列表会写出实际回答的模型。**{{label:settings.agentcliModelAuto}}** 会跳过那些较旧的模型。

Phoenix 会按计划重新读取每个账户的模型列表，因此 **{{label:settings.agentcliModelAuto}}** 可以切换到更新的模型。

相关：[{{label:settings.catalogChecks}}](guide:window.settingsProviders#catalog-checks)

## 提供商停用模型时 {#retired}

如果您自己选择模型，Phoenix 会一直保留它，直到提供商停用它。之后会切换到提供商指定的后续模型。没有的话，切换到同系列中最新的模型，再没有就切换到同一档次中最新的模型，例如另一个 Haiku 模型。

如果都没有，Phoenix 会保留已停用的模型并显示警告。请另选一个模型。

名称以 `:free` 结尾的模型只会切换到另一个免费模型。在本地 Ollama 服务器上，Phoenix 只在同一系列内切换，**{{label:settings.agentcliModelAuto}}** 也从不选择云端模型。
